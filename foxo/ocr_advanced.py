"""高级 OCR 引擎：多尺度识别 + 时空滤波

多尺度策略：
  1. 全屏低分辨率快速检测（只跑检测网络，不跑识别网络）
  2. 对每个文字区域裁剪后放大到高分辨率再识别
  3. 兼顾速度和小字体准确率

时空滤波：
  1. 连续 N 帧出现同一段文字才认为是"真文本"
  2. 过滤 OCR 抖动（偶尔误识别的单帧噪声）
"""

import re
import threading
import numpy as np
from collections import defaultdict

# 时空滤波状态（线程安全）
# key: 文本内容的归一化 hash，value: 连续出现次数
_temporal_lock = threading.Lock()
_text_frame_count = defaultdict(int)
_RE_NORM_STRIP = re.compile(r'[\s\.,;:!?。，；：！？\'"`]+')


def normalize_text(text):
    """归一化文本：去除空格、标点差异，用于时空滤波比较"""
    t = text.strip().lower()
    # 去除常见 OCR 抖动字符
    return _RE_NORM_STRIP.sub('', t)


def temporal_filter(texts, min_frames=2):
    """时空滤波：只保留连续 min_frames 帧出现的文本

    Args:
        texts: 本次 OCR 识别到的文本列表
        min_frames: 连续出现的最小帧数

    Returns:
        set - 确认稳定的文本集合
    """
    global _text_frame_count

    norm_pairs = []
    cur_texts = set()
    for t in texts:
        if t and t.strip():
            nt = normalize_text(t)
            norm_pairs.append((t, nt))
            cur_texts.add(nt)

    with _temporal_lock:
        # 更新计数：当前帧出现的文本计数 +1，未出现的衰减并清理归零条目
        new_counts = defaultdict(int)
        for norm_text in cur_texts:
            new_counts[norm_text] = _text_frame_count.get(norm_text, 0) + 1
        for norm_text, prev_cnt in list(_text_frame_count.items()):
            if norm_text not in cur_texts:
                decayed = prev_cnt - 1
                if decayed > 0:
                    new_counts[norm_text] = decayed

        _text_frame_count = new_counts

        confirmed = {
            t for t, nt in norm_pairs
            if new_counts.get(nt, 0) >= min_frames
        }

    return confirmed


def reset_temporal_filter():
    """重置时空滤波状态"""
    global _text_frame_count
    with _temporal_lock:
        _text_frame_count.clear()


def multi_scale_ocr(ocr_model, img, ocr_kwargs, detect_width=640, recog_scale=2.0):
    """多尺度 OCR — 真正的多尺度识别

    策略：
      1. 阶段一：按 detect_width 缩放快速检测与初识（捕获大部分文字并映射回原图坐标）
      2. 阶段二：对小字体框 (<25px) 从全分辨率原图裁剪后，尝试 2x/3x/4x 多档放大重识别
      3. 阶段三：对中等字体框 (25-50px) 低置信度，尝试 1.5x 放大重识别
      4. 每档放大重识别时，选取置信度最高的结果
      5. 坐标正确映射回原图

    Args:
        ocr_model: RapidOCR 实例
        img: 原始 RGB 图像
        ocr_kwargs: OCR 参数 (box_thresh, unclip_ratio, text_score)
        detect_width: 阶段一检测宽度上限（<=0 或 >= 原图宽度时不缩放）
        recog_scale: 未使用（保留接口兼容）

    Returns:
        list of (box, text, conf) - box 为原图坐标
    """
    import cv2

    h, w = img.shape[:2]

    if not img.flags['C_CONTIGUOUS']:
        img = np.ascontiguousarray(img)

    # 阶段一：按 detect_width 缩放跑检测与初识
    det_scale = 1.0
    det_w = int(detect_width or 0)
    if det_w > 0 and w > det_w:
        det_scale = float(det_w) / float(w)
        det_img = cv2.resize(
            img,
            (det_w, max(1, int(round(h * det_scale)))),
            interpolation=cv2.INTER_AREA,
        )
        if not det_img.flags['C_CONTIGUOUS']:
            det_img = np.ascontiguousarray(det_img)
    else:
        det_img = img

    result, _ = ocr_model(det_img, use_cls=False, **ocr_kwargs)
    if not result:
        return []

    final_results = []
    recheck_count = 0
    MAX_RECHECKS = 16  # 最多重识别 16 个框，避免性能退化

    for item in result:
        if not item or len(item) < 2:
            continue
        box, text = item[0], item[1]
        conf = item[2] if len(item) >= 3 else 1.0
        if det_scale != 1.0:
            inv = 1.0 / det_scale
            box = [[float(p[0]) * inv, float(p[1]) * inv] for p in box]

        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        box_h = max(ys) - min(ys)
        box_w = max(xs) - min(xs)

        # 阶段二：小字体 (<25px) 多档放大重识别
        is_small = box_h < 25 and box_h > 4 and box_w > 6
        is_low_conf = _to_float(conf) < 0.7
        is_empty = not text.strip()

        if is_small and (is_low_conf or is_empty) and recheck_count < MAX_RECHECKS:
            x1, y1 = int(min(xs)), int(min(ys))
            x2, y2 = int(max(xs)), int(max(ys))
            pad = max(3, int(box_h * 0.4))
            x1 = max(0, x1 - pad)
            y1 = max(0, y1 - pad)
            x2 = min(w, x2 + pad)
            y2 = min(h, y2 + pad)

            crop = img[y1:y2, x1:x2]
            if crop.size > 0:
                crop_h = y2 - y1
                crop_w = x2 - x1

                # 多档放大因子：从 2x 开始，逐步放大
                scales = []
                if crop_h < 12:
                    scales = [4.0, 3.0, 2.0]
                elif crop_h < 20:
                    scales = [3.0, 2.0]
                else:
                    scales = [2.0]

                best_text = text
                best_conf = _to_float(conf)

                for r_scale in scales:
                    rs_h = int(crop_h * r_scale)
                    rs_w = int(crop_w * r_scale)
                    if rs_h < 8 or rs_w < 8:
                        continue
                    resized = cv2.resize(crop, (rs_w, rs_h),
                                         interpolation=cv2.INTER_CUBIC)
                    if not resized.flags['C_CONTIGUOUS']:
                        resized = np.ascontiguousarray(resized)
                    re_result, _ = ocr_model(
                        resized, use_det=False, use_cls=False, use_rec=True, **ocr_kwargs
                    )
                    if re_result:
                        for r_item in re_result:
                            r_text, r_conf = _extract_rec_item(r_item)
                            if r_text and r_text.strip() and (not best_text.strip() or r_conf > best_conf):
                                best_text = r_text
                                best_conf = r_conf

                text = best_text
                conf = best_conf
                recheck_count += 1

        elif 25 <= box_h <= 50 and is_low_conf and recheck_count < MAX_RECHECKS:
            # 阶段三：中等字体低置信度，1.5x 放大重识别
            x1, y1 = int(min(xs)), int(min(ys))
            x2, y2 = int(max(xs)), int(max(ys))
            pad = max(2, int(box_h * 0.2))
            x1 = max(0, x1 - pad)
            y1 = max(0, y1 - pad)
            x2 = min(w, x2 + pad)
            y2 = min(h, y2 + pad)

            crop = img[y1:y2, x1:x2]
            if crop.size > 0:
                crop_h = y2 - y1
                crop_w = x2 - x1
                rs_h = int(crop_h * 1.5)
                rs_w = int(crop_w * 1.5)
                resized = cv2.resize(crop, (rs_w, rs_h),
                                     interpolation=cv2.INTER_CUBIC)
                if not resized.flags['C_CONTIGUOUS']:
                    resized = np.ascontiguousarray(resized)
                re_result, _ = ocr_model(
                    resized, use_det=False, use_cls=False, use_rec=True, **ocr_kwargs
                )
                if re_result:
                    best_r_text, best_r_conf = '', -1.0
                    for r_item in re_result:
                        r_text, r_conf = _extract_rec_item(r_item)
                        if r_text and r_text.strip() and r_conf > best_r_conf:
                            best_r_text, best_r_conf = r_text, r_conf
                    if best_r_text.strip() and (not text.strip() or best_r_conf > _to_float(conf)):
                        text = best_r_text
                        conf = best_r_conf
                    recheck_count += 1

        final_results.append((box, text, conf))

    return final_results


def _extract_rec_item(r_item):
    """兼容 RapidOCR rec-only 返回 ([text, conf]) 与完整返回 ([box, text, conf])"""
    if not r_item or len(r_item) < 2:
        return '', 0.0
    if len(r_item) == 2 and isinstance(r_item[0], str):
        return r_item[0], _to_float(r_item[1])
    return str(r_item[1] or ''), _to_float(r_item[2]) if len(r_item) >= 3 else 0.0


def _to_float(v, default=0.0):
    """安全转 float（OCR 返回的 conf 可能是字符串）"""
    try:
        return float(v)
    except (TypeError, ValueError):
        return default
