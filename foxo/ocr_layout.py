"""OCR 几何排版、横栏拆框、段落合并、列对齐推断与跨帧锚定（纯计算无 UI / 线程状态）"""

import numpy as np

from foxo.config import config
from foxo.text_filter import (
    _LEADING_SPACE_PUNCT,
    _MID_JOIN_PUNCT,
    _RE_KEYCAP_NAME,
    _RE_KV_LINE,
    _RE_STAT_DELTA_LINE,
    _TRAILING_SPACE_PUNCT,
    _extract_digits,
    _normalize_ocr_text,
    _re_japanese_full,
    _re_kana_only,
    _re_kanji,
    _re_kata,
    _re_korean,
    _re_row_cont_start,
    _text_sim_and_matched,
    _text_sim_ratio,
)
from foxo.translation import lookup_glossary_fast


def _to_float(val, divisor, default):
    try:
        v = float(val)
    except (TypeError, ValueError):
        return default
    if v > 1:
        return v / divisor
    return v


def _box_rect(box):
    xs = [float(p[0]) for p in box]
    ys = [float(p[1]) for p in box]
    x1, x2 = min(xs), max(xs)
    y1, y2 = min(ys), max(ys)
    return x1, y1, x2, y2, max(1.0, x2 - x1), max(1.0, y2 - y1)


def _tighten_rapidocr_box(box):
    """收紧 RapidOCR DBNet unclip 过度外扩的四点框，使其贴近真实字形高度"""
    x1, y1, x2, y2, w, h = _box_rect(box)
    if h >= 16.0 and w > h * 1.1:
        trim_y = min(h * 0.13, 5.5)
        trim_x = min(h * 0.08, 4.0)
        if (x2 - 2.0 * trim_x >= x1 + 4.0) and (y2 - 2.0 * trim_y >= y1 + 8.0):
            nx1, nx2 = x1 + trim_x, x2 - trim_x
            ny1, ny2 = y1 + trim_y, y2 - trim_y
            return [[nx1, ny1], [nx2, ny1], [nx2, ny2], [nx1, ny2]]
    return box


def _split_dense_horizontal_box(box, text, conf, word_boxes, words, src_lang='ja'):
    """利用 CTC 字符级水平坐标与间距拆分被 DBNet 粘连的横向密集排列 UI 标签（如顶部工具栏）"""
    if not box or not text or not word_boxes or not words or len(word_boxes) != len(words):
        return [(box, text, conf, False, box)]
    x1, y1, x2, y2, w, h = _box_rect(box)
    if w < h * 2.5 or len(words) < 4:
        return [(box, text, conf, False, box)]
    if lookup_glossary_fast(str(text).strip(), allow_leading_strip=False) is not None:
        return [(box, text, conf, False, box)]

    tb = _tighten_rapidocr_box(box)
    _tx1, _ty1, _tx2, _ty2, _tw, tight_h = _box_rect(tb)

    tokens = []
    saw_space = False
    for ch, wb in zip(words, word_boxes):
        if not ch or str(ch).isspace():
            saw_space = True
            continue
        if not wb:
            continue
        wx1 = float(min(p[0] for p in wb))
        wx2 = float(max(p[0] for p in wb))
        tokens.append((str(ch), wx1, wx2, saw_space))
        saw_space = False

    if len(tokens) < 4:
        return [(box, text, conf, False, box)]

    cjk_ws = [
        wx2 - wx1
        for ch, wx1, wx2, _ in tokens
        if _re_japanese_full.match(ch) and (wx2 - wx1) >= 4.0
    ]
    char_w = float(np.median(cjk_ws)) if cjk_ws else max(8.0, tight_h * 0.85)
    gaps = [tokens[k][1] - tokens[k - 1][2] for k in range(1, len(tokens))]

    split_indices = set()
    for k in range(1, len(tokens)):
        c_left = tokens[k - 1][0]
        c_right = tokens[k][0]
        had_sp = tokens[k][3]
        gap = gaps[k - 1]
        both_cjk = bool(
            (_re_japanese_full.match(c_left) or _re_korean.match(c_left))
            and (_re_japanese_full.match(c_right) or _re_korean.match(c_right))
        )
        if c_left in _TRAILING_SPACE_PUNCT or c_right in _LEADING_SPACE_PUNCT:
            req_gap = max(tight_h * 1.35, char_w * 1.55)
        elif c_left in _MID_JOIN_PUNCT or c_right in _MID_JOIN_PUNCT:
            req_gap = max(tight_h * 1.40, char_w * 1.60)
        elif both_cjk:
            if had_sp:
                req_gap = max(4.0, tight_h * 0.42, char_w * 0.48)
            else:
                req_gap = max(8.0, tight_h * 0.62, char_w * 0.72)
        elif (k == len(tokens) - 1
              and len(c_right) == 1 and 'A' <= c_right <= 'Z'
              and (_re_japanese_full.match(c_left) or c_left in '）)]】」』')):
            # 行尾独立按键徽章（如 キボとスターリンク [G]）与日文标签存在明显间隔时直接剥离
            req_gap = (
                max(8.0, tight_h * 0.65, char_w * 0.75)
                if had_sp
                else max(10.0, tight_h * 0.80, char_w * 0.95)
            )
        else:
            req_gap = max(14.0, tight_h * 1.45, char_w * 1.65)
        if gap >= req_gap:
            split_indices.add(k)

    # 第二遍：已确认为多段密集工具栏行（>= 2 段）时，在词表命中或文字体系切换处切分紧邻按钮（如 イベント | 漫遊記）
    if len(split_indices) >= 1:
        intra_gaps = [
            gaps[k - 1]
            for k in range(1, len(tokens))
            if k not in split_indices and gaps[k - 1] >= 0
        ]
        med_intra = float(np.median(intra_gaps)) if intra_gaps else 1.0
        bounds = [0] + sorted(split_indices) + [len(tokens)]
        extra_splits = set()
        for bi in range(len(bounds) - 1):
            s0, s1 = bounds[bi], bounds[bi + 1]
            if s1 - s0 < 4:
                continue
            for k in range(s0 + 2, s1 - 1):
                c_left = tokens[k - 1][0]
                c_right = tokens[k][0]
                gap = gaps[k - 1]
                if not (_re_japanese_full.match(c_left) and _re_japanese_full.match(c_right)):
                    continue
                if (c_left in _TRAILING_SPACE_PUNCT or c_right in _LEADING_SPACE_PUNCT
                        or c_left in _MID_JOIN_PUNCT or c_right in _MID_JOIN_PUNCT):
                    continue
                if gap < max(5.5, char_w * 0.35, med_intra * 2.5 + 3.0):
                    continue
                left_t = ''.join(t[0] for t in tokens[s0:k])
                right_t = ''.join(t[0] for t in tokens[k:s1])
                left_gloss = lookup_glossary_fast(left_t, allow_leading_strip=False) is not None
                right_gloss = lookup_glossary_fast(right_t, allow_leading_strip=False) is not None
                has_gloss = left_gloss or right_gloss
                script_jump = (
                    (bool(_re_kata.match(c_left)) and bool(_re_kanji.match(c_right)))
                    or (bool(_re_kanji.match(c_left)) and bool(_re_kata.match(c_right)))
                )
                if len(split_indices) >= 2:
                    if has_gloss or script_jump:
                        extra_splits.add(k)
                elif (left_gloss and right_gloss) or (has_gloss and script_jump):
                    extra_splits.add(k)
        split_indices |= extra_splits

    if not split_indices:
        return [(box, text, conf, False, box)]

    def _is_valid_single(ch, gap_val, idx=None):
        if (idx is not None and idx == len(tokens) - 1 and idx > 0
                and len(ch) == 1 and 'A' <= ch <= 'Z'):
            prev_ch = tokens[idx - 1][0]
            if _re_japanese_full.match(prev_ch) or prev_ch in '）)]】」』':
                min_key_gap = max(8.0, tight_h * 0.65) if tokens[idx][3] else max(10.0, tight_h * 0.80)
                if gap_val >= min_key_gap:
                    return True
        return gap_val >= max(16.0, tight_h * 1.40) and not _re_kana_only.match(ch)

    changed = True
    while changed and split_indices:
        changed = False
        bounds = [0] + sorted(split_indices) + [len(tokens)]
        for bi in range(len(bounds) - 1):
            s0, s1 = bounds[bi], bounds[bi + 1]
            if s1 - s0 == 1:
                ch = tokens[s0][0]
                left_k = s0 if s0 in split_indices else None
                right_k = s1 if s1 in split_indices else None
                left_g = gaps[left_k - 1] if left_k is not None else 9999.0
                right_g = gaps[right_k - 1] if right_k is not None else 9999.0
                if not _is_valid_single(ch, min(left_g, right_g), idx=s0):
                    drop_k = (
                        left_k
                        if (left_k is not None and (right_k is None or left_g <= right_g))
                        else right_k
                    )
                    if drop_k is not None:
                        split_indices.discard(drop_k)
                        changed = True
                        break

    if not split_indices:
        return [(box, text, conf, False, box)]

    bounds = [0] + sorted(split_indices) + [len(tokens)]
    out = []
    for bi in range(len(bounds) - 1):
        s0, s1 = bounds[bi], bounds[bi + 1]
        seg_toks = tokens[s0:s1]
        seg_text = ''.join(t[0] for t in seg_toks)
        sx1 = seg_toks[0][1]
        sx2 = seg_toks[-1][2]
        pad_l = min(2.5, max(0.0, (sx1 - tokens[s0 - 1][2]) * 0.35)) if s0 > 0 else max(0.0, min(2.5, sx1 - x1))
        pad_r = min(2.5, max(0.0, (tokens[s1][1] - sx2) * 0.35)) if s1 < len(tokens) else max(0.0, min(2.5, x2 - sx2))
        crop_x1 = max(x1, (tokens[s0 - 1][2] + sx1) / 2.0) if s0 > 0 else x1
        crop_x2 = min(x2, (sx2 + tokens[s1][1]) / 2.0) if s1 < len(tokens) else x2
        if crop_x2 - crop_x1 < 4.0:
            crop_x1, crop_x2 = min(x1, sx1), max(x2, sx2)
        seg_box = [[sx1 - pad_l, y1], [sx2 + pad_r, y1], [sx2 + pad_r, y2], [sx1 - pad_l, y2]]
        crop_box = [[crop_x1, y1], [crop_x2, y1], [crop_x2, y2], [crop_x1, y2]]
        out.append((seg_box, seg_text, conf, True, crop_box))
    return out


def _match_prev_anchored_items(to_translate, prev_anchored, pos_tol=18.0, fuzzy_ratio=0.82):
    """在动态视频/3D 背景下按位置与归一化文本锚定复用上一帧结果（支持同行字幕抖动截断复用）"""
    if not to_translate or not prev_anchored:
        return False, {}

    prev_rects = {}
    for j, prev in enumerate(prev_anchored):
        if 'x1' in prev and 'w' in prev and 'h' in prev:
            px1, px2 = float(prev['x1']), float(prev['x2'])
            pw, ph = max(1.0, float(prev['w'])), max(1.0, float(prev['h']))
        elif prev.get('box'):
            px1, _py1, px2, _py2, pw, ph = _box_rect(prev['box'])
        else:
            px1 = float(prev['cx']) - 20.0
            px2 = float(prev['cx']) + 20.0
            pw, ph = 40.0, 24.0
        prev_rects[j] = (px1, px2, pw, ph, float(prev['cy']))

    # 若同一旧框同时与多个当前框横向重叠，说明上一帧发生了粘连合并、本帧已拆分，禁止子框盗用合并旧框
    overlap_counts = {}
    for box, _text in to_translate:
        x1, y1, x2, y2, w, _h = _box_rect(box)
        cy = (y1 + y2) / 2.0
        for j, (px1, px2, pw, ph, pcy) in prev_rects.items():
            x_ov = max(0.0, min(x2, px2) - max(x1, px1))
            if (abs(cy - pcy) <= max(pos_tol, ph * 0.90)
                    and (x_ov / max(1.0, min(w, pw))) >= 0.40):
                overlap_counts[j] = overlap_counts.get(j, 0) + 1
    split_prev_indices = {j for j, cnt in overlap_counts.items() if cnt >= 2}

    used_prev = set()
    matched_map = {}

    for i, (box, text) in enumerate(to_translate):
        x1, y1, x2, y2, w, h = _box_rect(box)
        cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        norm = _normalize_ocr_text(text)
        if not norm:
            continue
        cur_digits = _extract_digits(norm)

        best_j = None
        best_score = -1.0
        for j, prev in enumerate(prev_anchored):
            if j in used_prev:
                continue
            p_norm = prev.get('norm') or ''
            if not p_norm:
                continue

            px1, px2, pw, ph, pcy = prev_rects[j]
            near_center = abs(cx - float(prev['cx'])) <= pos_tol and abs(cy - float(prev['cy'])) <= pos_tol
            if j in split_prev_indices and (not near_center or w < pw * 0.70):
                continue

            x_ov = max(0.0, min(x2, px2) - max(x1, px1))
            same_row_overlap = (
                abs(cy - pcy) <= max(pos_tol, ph * 0.90)
                and (x_ov / max(1.0, min(w, pw))) >= 0.40
            )
            if not near_center and not same_row_overlap:
                continue

            prev_digits = _extract_digits(p_norm)
            if near_center and norm == p_norm:
                score = 2.0 - (abs(cx - float(prev['cx'])) + abs(cy - float(prev['cy']))) * 0.001
            elif near_center and len(norm) >= 4 and len(p_norm) >= 4:
                if cur_digits != prev_digits:
                    continue
                ratio, matched_chars = _text_sim_and_matched(norm, p_norm)
                one_char_jitter = (
                    abs(len(norm) - len(p_norm)) <= 1
                    and matched_chars >= max(len(norm), len(p_norm)) - 1
                )
                if ratio < fuzzy_ratio and not one_char_jitter:
                    continue
                score = max(ratio, 0.85 if one_char_jitter else ratio) - (
                    abs(cx - float(prev['cx'])) + abs(cy - float(prev['cy']))
                ) * 0.001
            elif (same_row_overlap or (
                abs(x1 - px1) <= max(20.0, ph * 1.2)
                and abs(cy - pcy) <= max(pos_tol, ph * 0.90)
            )) and min(len(norm), len(p_norm)) >= 6:
                if cur_digits and prev_digits and cur_digits != prev_digits:
                    continue
                ratio, matched_chars = _text_sim_and_matched(norm, p_norm)
                contain = matched_chars / float(min(len(norm), len(p_norm)))
                if cur_digits == prev_digits and ratio >= 0.78:
                    eff_sim = ratio
                # 仅在噪声截断或等长抖动时启用包含度复用；要求长度与宽度占比达标防子框盗用宽框
                elif (len(norm) <= len(p_norm) + 2
                      and len(norm) >= len(p_norm) * 0.60
                      and w >= pw * 0.55):
                    if ratio < 0.72 and contain < 0.72:
                        continue
                    eff_sim = max(ratio, contain)
                else:
                    if ratio < 0.85:
                        continue
                    eff_sim = ratio
                score = eff_sim * 0.95 - abs(cy - pcy) * 0.002
            else:
                continue

            if score > best_score:
                best_score = score
                best_j = j

        if best_j is not None:
            used_prev.add(best_j)
            matched_map[i] = prev_anchored[best_j]

    all_matched = (
        len(to_translate) == len(prev_anchored)
        and len(matched_map) == len(to_translate)
    )
    return all_matched, matched_map


def _select_keep_pending_boxes(to_translate, missed_indices, prev_anchored, offset_x=0, offset_y=0):
    """筛选确属原地微调/打字机续写的待重译框，切页换新文本时不保留旧页过期标签"""
    if not missed_indices or not prev_anchored:
        return []

    keep = []
    for idx in missed_indices:
        box, cur_text = to_translate[idx]
        x1, y1, x2, y2, w, h = _box_rect(box)
        cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        cur_norm = _normalize_ocr_text(cur_text)
        if not cur_norm:
            continue

        for prev in prev_anchored:
            p_norm = prev.get('norm') or ''
            if not p_norm:
                continue
            if 'x1' in prev and 'w' in prev and 'h' in prev:
                px1, px2 = float(prev['x1']), float(prev['x2'])
                py1, py2 = float(prev['y1']), float(prev['y2'])
                pw, ph = max(1.0, float(prev['w'])), max(1.0, float(prev['h']))
            elif prev.get('box'):
                px1, py1, px2, py2, pw, ph = _box_rect(prev['box'])
            else:
                continue

            iw = max(0.0, min(x2, px2) - max(x1, px1))
            ih = max(0.0, min(y2, py2) - max(y1, py1))
            same_slot = (
                (iw > 0.0 and ih > 0.0)
                or (abs(cy - (py1 + py2) / 2.0) <= max(20.0, ph * 0.9)
                    and abs(cx - (px1 + px2) / 2.0) <= max(40.0, max(w, pw) * 0.5))
            )
            if not same_slot:
                continue

            min_l = min(len(cur_norm), len(p_norm))
            related = (
                (min_l >= 3 and (cur_norm in p_norm or p_norm in cur_norm))
                or _text_sim_ratio(cur_norm, p_norm, cutoff=0.35) >= 0.35
            )
            if related:
                keep.append([[p[0] + offset_x, p[1] + offset_y] for p in box])
                break
    return keep


def _infer_box_alignments(to_translate):
    """根据同列邻近文本框的几何边线推断左对齐 / 居中 / 右对齐及共享中心线"""
    if not to_translate:
        return []

    metas = []
    for box, text in to_translate:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        x1, x2 = float(min(xs)), float(max(xs))
        y1, y2 = float(min(ys)), float(max(ys))
        w = max(1.0, x2 - x1)
        h = max(1.0, y2 - y1)
        cx = (x1 + x2) / 2.0
        cy = (y1 + y2) / 2.0
        is_multi = (h > 44.0 and len(text.strip()) > 14) or ('\n' in text)
        metas.append({
            'x1': x1, 'x2': x2, 'w': w, 'h': h,
            'cx': cx, 'cy': cy, 'is_multi': is_multi,
        })

    results = []
    n = len(metas)
    for i in range(n):
        mi = metas[i]
        if mi['is_multi']:
            results.append({'align': 'left', 'anchor_cx': None})
            continue

        center_cxs = []
        center_diff_w = 0
        left_total = 0
        left_diff = 0
        right_total = 0
        right_diff = 0
        for j in range(n):
            if i == j:
                continue
            mj = metas[j]
            if mj['is_multi']:
                continue
            max_h = max(mi['h'], mj['h'])
            if abs(mi['cy'] - mj['cy']) > max_h * 10.0:
                continue
            has_x_overlap = min(mi['x2'], mj['x2']) > max(mi['x1'], mj['x1'])
            if not (has_x_overlap or abs(mi['cx'] - mj['cx']) <= max(mi['w'], mj['w']) * 1.6):
                continue

            edge_tol = max(14.0, max_h * 0.55)
            dx1 = abs(mi['x1'] - mj['x1'])
            dx2 = abs(mi['x2'] - mj['x2'])
            dcx = abs(mi['cx'] - mj['cx'])
            if dcx <= max(16.0, max_h * 0.65):
                center_cxs.append(mj['cx'])
                if dx1 > 8.0 and dx2 > 8.0:
                    center_diff_w += 1
            if dx1 <= edge_tol:
                left_total += 1
                if dcx > 10.0:
                    left_diff += 1
            if dx2 <= edge_tol:
                right_total += 1
                if dcx > 10.0:
                    right_diff += 1

        if (left_diff >= 1
                and left_total >= len(center_cxs)
                and left_diff > center_diff_w
                and left_total >= right_total):
            results.append({'align': 'left', 'anchor_cx': None})
        elif (right_diff >= 1
                and right_total >= len(center_cxs)
                and right_diff > center_diff_w
                and right_total >= left_total):
            results.append({'align': 'right', 'anchor_cx': None})
        else:
            if center_cxs:
                vals = sorted([mi['cx']] + center_cxs)
                mid = len(vals) // 2
                snap_cx = vals[mid] if len(vals) % 2 == 1 else (vals[mid - 1] + vals[mid]) / 2.0
                anchor_cx = snap_cx if abs(mi['cx'] - snap_cx) <= 14.0 else mi['cx']
            else:
                anchor_cx = mi['cx']
            results.append({'align': 'center', 'anchor_cx': anchor_cx})

    return results


def _has_anchored_stroke_change(prev_frame, img, anchored_items):
    """检查已锚定文本框局部区域是否存在笔画像素变化，防止浅底细字消失被整块 MAD 阈值吞掉"""
    if prev_frame is None or img is None or not anchored_items:
        return False
    if prev_frame.shape != img.shape:
        return True
    h_img, w_img = img.shape[:2]
    for item in anchored_items:
        box = item.get('box')
        if not box:
            continue
        px1, py1, px2, py2, _pw, _ph = _box_rect(box)
        ix1 = max(0, int(px1) - 2)
        iy1 = max(0, int(py1) - 2)
        ix2 = min(w_img, int(px2) + 2)
        iy2 = min(h_img, int(py2) + 2)
        if ix2 <= ix1 or iy2 <= iy1:
            continue
        diff_patch = np.abs(
            img[iy1:iy2, ix1:ix2, :3].astype(np.int16)
            - prev_frame[iy1:iy2, ix1:ix2, :3].astype(np.int16)
        )
        if float((diff_patch.max(axis=-1) > 24).mean()) >= 0.03:
            return True
    return False


def _is_standalone_keycap_fragment(prev_row, cur_item, gap_x):
    """拦截紧贴日文 UI 标签右侧的独立快捷键徽章（如 [T]/[G]/[U]/[Z] 或误识为 2/0/1 的方框键帽）"""
    prev_t = prev_row['text'].strip()
    cur_t = cur_item['text'].strip()
    if len(prev_t) < 2 or not cur_t:
        return False
    last_ch = prev_t[-1]
    if not (_re_japanese_full.match(last_ch) or last_ch in '）)]】」』'):
        return False
    if not _re_japanese_full.search(prev_t):
        return False
    if _RE_KEYCAP_NAME.match(cur_t):
        return True
    cur_w = max(1.0, cur_item['x2'] - cur_item['x1'])
    cur_h = max(1.0, cur_item['h'])
    prev_h = max(1.0, prev_row['h'])
    min_h = min(cur_h, prev_h)
    if len(cur_t) == 1 and 'A' <= cur_t <= 'Z':
        return (
            gap_x >= max(3.0, min_h * 0.15)
            or cur_w >= min_h * 0.85
            or cur_h >= prev_h * 1.15
        )
    if len(cur_t) == 1 and cur_t.isdigit():
        # 方形/宽幅键帽框（如 [Z] 误识为 '2'），区别于行内细长数字
        return gap_x >= -2.0 and cur_w >= min_h * 0.90
    return False


def _merge_same_row_fragments(boxes_texts, src_lang='ja'):
    """将同一水平基线上被 DBNet 横向切碎的紧邻片段框合并成完整一行（不跨越双栏远距）"""
    if not boxes_texts or len(boxes_texts) <= 1:
        return list(boxes_texts or [])

    items = []
    for box, text in boxes_texts:
        t = str(text or '').strip()
        if not t or not box:
            continue
        x1, y1, x2, y2, w, h = _box_rect(box)
        items.append({
            'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
            'h': h, 'cy': (y1 + y2) / 2.0, 'text': t,
        })
    if len(items) <= 1:
        return list(boxes_texts)

    items.sort(key=lambda it: (it['x1'], it['cy']))
    rows = []
    for it in items:
        best_row = None
        best_score = None
        for r in rows:
            min_h = max(1.0, min(it['h'], r['h']))
            max_h = max(1.0, max(it['h'], r['h']))
            cy_diff = abs(it['cy'] - r['cy'])
            if cy_diff > min_h * 0.40:
                continue
            if abs(it['h'] - r['h']) / max_h > 0.40:
                continue
            gap_x = it['x1'] - r['x2']
            if gap_x < -min_h * 0.85 or gap_x > max_h * 0.50:
                continue
            if _is_standalone_keycap_fragment(r, it, gap_x):
                continue
            if gap_x >= max(3.0, max_h * 0.15):
                prev_t = r['text'].strip()
                cur_t = it['text'].strip()
                is_cont = bool(_re_row_cont_start.match(cur_t))
                if not is_cont:
                    if (len(prev_t) <= 6 and len(cur_t) <= 6
                            and (lookup_glossary_fast(prev_t, allow_leading_strip=False) is not None
                                 or lookup_glossary_fast(cur_t, allow_leading_strip=False) is not None)):
                        continue
                    # 两个相邻短 UI 按钮（2~4 字且非假名/标点续接）即使无词库包也不得跨空隙误合
                    if (gap_x >= max(3.5, max_h * 0.18)
                            and 2 <= len(prev_t) <= 4 and 2 <= len(cur_t) <= 4):
                        continue
            if gap_x > max_h * 0.25:
                prev_t = r['text'].strip()
                cur_t = it['text'].strip()
                is_cont = bool(_re_row_cont_start.match(cur_t))
                if not is_cont:
                    if len(prev_t) <= 6 and lookup_glossary_fast(prev_t, allow_leading_strip=False) is not None:
                        continue
                    if len(prev_t) <= 6 and len(cur_t) <= 6:
                        continue
                    if prev_t and prev_t[-1] in '。！？.!?」』】':
                        continue
                    if len(prev_t) < 8:
                        continue
                elif prev_t and prev_t[-1] in '。！？.!?」』】' and cur_t and cur_t[0] not in '。、，．！？!?,.;:：；)）]】%％(（':
                    continue
            cand = (cy_diff, abs(gap_x))
            if best_score is None or cand < best_score:
                best_score = cand
                best_row = r

        if best_row is not None:
            prev_t = best_row['text']
            cur_t = it['text']
            gap_x = it['x1'] - best_row['x2']
            if (prev_t and cur_t and gap_x > 1.0
                    and ord(prev_t[-1]) < 128 and prev_t[-1].isalnum()
                    and ord(cur_t[0]) < 128 and cur_t[0].isalnum()):
                best_row['text'] = prev_t + ' ' + cur_t
            else:
                best_row['text'] = prev_t + cur_t
            best_row['x1'] = min(best_row['x1'], it['x1'])
            best_row['y1'] = min(best_row['y1'], it['y1'])
            best_row['x2'] = max(best_row['x2'], it['x2'])
            best_row['y2'] = max(best_row['y2'], it['y2'])
            best_row['h'] = max(1.0, best_row['y2'] - best_row['y1'])
            best_row['cy'] = (best_row['y1'] + best_row['y2']) / 2.0
        else:
            rows.append(dict(it))

    rows.sort(key=lambda r: (r['y1'], r['x1']))
    return [
        ([[r['x1'], r['y1']], [r['x2'], r['y1']], [r['x2'], r['y2']], [r['x1'], r['y2']]], r['text'])
        for r in rows
    ]


def _merge_lines_into_paragraphs(boxes_texts):
    """将相邻多行文本合并为段落 - 支持日文/中文/英文自适应相对行距"""
    if len(boxes_texts) <= 1:
        return [(boxes_texts[0][0], boxes_texts[0][1], [0])] if boxes_texts else []

    lines = []
    for idx, (box, text) in enumerate(boxes_texts):
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        x1, y1 = min(xs), min(ys)
        x2, y2 = max(xs), max(ys)
        lines.append({
            'idx': idx,
            'box': box,
            'text': text,
            'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
            'h': max(1, y2 - y1),
            'w': max(1, x2 - x1),
        })

    rel_gap_max = _to_float(config.get('merge_rel_gap', 120), 100, 1.2)
    rel_gap_hard_cut = _to_float(config.get('merge_hard_cut_gap', 200), 100, 2.0)
    rel_indent_max = _to_float(config.get('merge_rel_indent', 150), 100, 1.5)
    size_diff_max = _to_float(config.get('merge_size_diff', 40), 100, 0.4)
    x_overlap_min = _to_float(config.get('merge_x_overlap', 45), 100, 0.45)

    def _is_standalone_kv_or_stat_line(text):
        """判断独立属性键值对或固定增益短行（如「所持数：0」「キボの満腹度+30」），禁止并入上下段"""
        t = (text or '').strip()
        if not t or len(t) > 28:
            return False
        return bool(_RE_KV_LINE.match(t) or _RE_STAT_DELTA_LINE.match(t))

    def _is_stacked_short_label_gap(prev_line, cur_line, gap_ratio):
        """拦截间距偏大的竖排短词条/技能槽位（如装备词条「累勢」「強襲」「貫撃」），避免误合并"""
        pt = prev_line['text'].strip()
        ct = cur_line['text'].strip()
        if not pt or not ct:
            return False
        if len(pt) <= 4 and len(ct) <= 4 and gap_ratio >= 0.50:
            return True
        if len(pt) <= 7 and len(ct) <= 7 and gap_ratio >= 0.65:
            return True
        return False

    def _ends_with_sentence(text):
        t = text.strip()
        return bool(t) and t[-1] in '.!?。！？；;…—」』'

    def _is_bullet_start(text):
        t = text.lstrip()
        return bool(t) and t[0] in '・•·●○◆◇■□▶▷►'

    def _is_short_tail_continuation(top, bot):
        """判定短尾行是否为紧邻上一行的自然换行续行（如「間：12秒)。」「る。」）"""
        if bot['w'] <= 0 or bot['w'] > top['w']:
            return False
        if len(top['text'].strip()) < 8:
            return False
        if _is_standalone_kv_or_stat_line(top['text']) or _is_standalone_kv_or_stat_line(bot['text']):
            return False
        if _ends_with_sentence(top['text']) or _is_bullet_start(bot['text']):
            return False
        h_avg = (top['h'] + bot['h']) / 2.0
        if h_avg <= 0:
            return False
        rel_gap = (bot['y1'] - top['y2']) / h_avg
        if not (-0.3 <= rel_gap <= min(rel_gap_max, 0.95)):
            return False
        if abs(bot['h'] - top['h']) / max(1.0, h_avg) > size_diff_max:
            return False
        if abs(bot['x1'] - top['x1']) / h_avg > rel_indent_max:
            return False
        overlap = max(0, min(top['x2'], bot['x2']) - max(top['x1'], bot['x1']))
        return (overlap / float(bot['w'])) >= 0.80

    # 垂直扫描并贪心挂接：避免跨列传递闭包将左右双栏合并打碎
    lines_sorted = sorted(lines, key=lambda l: (l['y1'], l['x1']))

    # 识别右对齐竖排 HUD / 快捷操作菜单列（右边线对齐但左边线参差，避免同列条目误合成一段）
    right_aligned_stack = set()
    n_lines = len(lines_sorted)
    if n_lines >= 3:
        for i in range(n_lines):
            li = lines_sorted[i]
            if _is_bullet_start(li['text']):
                continue
            cy_i = (li['y1'] + li['y2']) / 2.0
            r_same = 0
            r_jagged_left = 0
            l_same = 0
            for j in range(n_lines):
                if i == j:
                    continue
                lj = lines_sorted[j]
                if _is_bullet_start(lj['text']):
                    continue
                max_h = max(li['h'], lj['h'])
                h_avg_ij = (li['h'] + lj['h']) / 2.0
                if h_avg_ij <= 0 or abs(li['h'] - lj['h']) / max(1.0, h_avg_ij) > size_diff_max:
                    continue
                cy_j = (lj['y1'] + lj['y2']) / 2.0
                if abs(cy_i - cy_j) > max_h * 10.0:
                    continue
                if min(li['x2'], lj['x2']) <= max(li['x1'], lj['x1']):
                    continue
                if abs(li['x1'] - lj['x1']) <= max(12.0, max_h * 0.55):
                    l_same += 1
                if abs(li['x2'] - lj['x2']) <= max(12.0, max_h * 0.55):
                    r_same += 1
                    if abs(li['x1'] - lj['x1']) >= max(14.0, max_h * 0.65):
                        r_jagged_left += 1
            if r_same >= 2 and r_jagged_left >= 2 and r_jagged_left > l_same:
                right_aligned_stack.add(li['idx'])

    def _text_compatible(t1, t2):
        if not t1 or not t2:
            return True

        def script_type(t):
            if _re_japanese_full.search(t) or _re_korean.search(t):
                return 'cjk'
            if any(c.isalpha() and ord(c) < 128 for c in t):
                return 'en'
            if any(c.isdigit() for c in t):
                return 'num'
            return 'other'

        s1, s2 = script_type(t1), script_type(t2)
        if s1 == 'num' and s2 == 'num':
            return False
        if s1 == 'num' or s2 == 'num':
            num_t = t1 if s1 == 'num' else t2
            return len(num_t.strip()) <= 3
        if s1 != s2:
            shorter = t1 if len(t1) <= len(t2) else t2
            return len(shorter.strip()) <= 2
        return True

    def _starts_lowercase(text):
        t = text.lstrip()
        return bool(t) and 'a' <= t[0] <= 'z'

    def _x_overlap_ratio(li, lj):
        overlap_x1 = max(li['x1'], lj['x1'])
        overlap_x2 = min(li['x2'], lj['x2'])
        overlap = max(0, overlap_x2 - overlap_x1)
        wi, wj = li['w'], lj['w']
        if wi <= 0 or wj <= 0:
            return 0.0
        return min(overlap / wi, overlap / wj)

    groups = []
    for line in lines_sorted:
        best_group = None
        best_key = None
        line_bullet = _is_bullet_start(line['text'])
        line_lower = _starts_lowercase(line['text'])

        for grp in groups:
            prev = grp[-1]
            h_avg = (prev['h'] + line['h']) / 2.0
            if h_avg <= 0:
                continue
            line_gap = line['y1'] - prev['y2']
            rel_gap = line_gap / h_avg
            if rel_gap < -0.3 or rel_gap > rel_gap_max or rel_gap > rel_gap_hard_cut:
                continue
            size_diff = abs(line['h'] - prev['h']) / max(1.0, h_avg)
            if size_diff > size_diff_max:
                continue
            indent_diff = abs(line['x1'] - prev['x1'])
            rel_indent = indent_diff / h_avg
            if rel_indent > rel_indent_max:
                continue
            x_overlap = _x_overlap_ratio(prev, line)
            if not (x_overlap >= x_overlap_min or _is_short_tail_continuation(prev, line)):
                continue
            if line_bullet:
                continue
            if _is_standalone_kv_or_stat_line(prev['text']) or _is_standalone_kv_or_stat_line(line['text']):
                continue
            if _is_stacked_short_label_gap(prev, line, rel_gap):
                continue
            if _ends_with_sentence(prev['text']) and not line_lower:
                continue
            if prev['w'] <= line['w'] * 0.65 and (line['x1'] - prev['x1']) >= h_avg * 0.45:
                continue
            # 右对齐操作列表 / 非居中右缩进项保护（保留圆点悬挂缩进、居中双行标题与长首行缩进段落）
            if prev['idx'] in right_aligned_stack and line['idx'] in right_aligned_stack:
                continue
            dx1 = line['x1'] - prev['x1']
            dx2 = line['x2'] - prev['x2']
            right_edge_aligned = abs(dx2) <= max(10.0, h_avg * 0.45)
            prev_bullet = _is_bullet_start(prev['text'])
            if right_edge_aligned:
                if dx1 >= max(10.0, h_avg * 0.45) and not prev_bullet:
                    continue
                if (-dx1) >= max(9.0, h_avg * 0.40) and len(prev['text'].strip()) < 10:
                    continue
            elif not prev_bullet and dx1 >= max(10.0, h_avg * 0.55):
                cx_prev = (prev['x1'] + prev['x2']) / 2.0
                cx_line = (line['x1'] + line['x2']) / 2.0
                if abs(cx_line - cx_prev) > max(14.0, h_avg * 0.55):
                    continue
            if not _text_compatible(prev['text'], line['text']):
                continue

            cand_key = (abs(line_gap), -x_overlap, indent_diff)
            if best_key is None or cand_key < best_key:
                best_key = cand_key
                best_group = grp

        if best_group is not None:
            best_group.append(line)
        else:
            groups.append([line])

    result = []
    for group in groups:
        if len(group) == 1:
            l = group[0]
            result.append((l['box'], l['text'], [l['idx']]))
        else:
            x1 = min(l['x1'] for l in group)
            y1 = min(l['y1'] for l in group)
            y2 = max(l['y2'] for l in group)
            x2 = max(l['x2'] for l in group)
            merged_box = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
            parts = []
            for l in group:
                t = l['text'].strip()
                if not t:
                    continue
                if not parts:
                    parts.append(t)
                else:
                    prev_t = parts[-1]
                    # 仅 ASCII 字母/数字衔接时加空格，CJK 行直接拼接
                    if (prev_t and t
                            and ord(prev_t[-1]) < 128 and prev_t[-1].isalnum()
                            and ord(t[0]) < 128 and t[0].isalnum()):
                        parts.append(' ' + t)
                    else:
                        parts.append(t)
            merged_text = ''.join(parts)
            indices = [l['idx'] for l in group]
            result.append((merged_box, merged_text, indices))

    result.sort(key=lambda r: (r[0][0][1], r[0][0][0]))
    return result


def _box_intersects_rect(box, rect):
    """判断 OCR 框与脏矩形是否有交集（比单点中心检测更准确）"""
    rx, ry, rw, rh = rect
    xs = [p[0] for p in box]
    ys = [p[1] for p in box]
    bx1, bx2 = min(xs), max(xs)
    by1, by2 = min(ys), max(ys)
    return not (bx2 < rx or bx1 > rx + rw or by2 < ry or by1 > ry + rh)


def _expand_dirty_rects_for_boxes(rects, prev_ocr_results, img_w, img_h, margin=8):
    """将与旧文本框相交的脏矩形外扩至完整包住整个文本框，避免动画/草地擦边时拦腰切碎文字行"""
    if not rects or not prev_ocr_results:
        return list(rects or [])

    boxes = []
    for item in prev_ocr_results:
        if not item or len(item) < 2:
            continue
        box = item[0]
        if not box:
            continue
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        boxes.append((
            max(0, int(min(xs)) - margin),
            max(0, int(min(ys)) - margin),
            min(int(img_w), int(max(xs)) + margin),
            min(int(img_h), int(max(ys)) + margin),
        ))

    if not boxes:
        return list(rects)

    expanded = []
    for (rx, ry, rw, rh) in rects:
        x1, y1 = int(rx), int(ry)
        x2, y2 = int(rx + rw), int(ry + rh)
        changed = True
        while changed:
            changed = False
            for (bx1, by1, bx2, by2) in boxes:
                if bx2 < x1 or bx1 > x2 or by2 < y1 or by1 > y2:
                    continue
                nx1, ny1 = min(x1, bx1), min(y1, by1)
                nx2, ny2 = max(x2, bx2), max(y2, by2)
                if (nx1, ny1, nx2, ny2) != (x1, y1, x2, y2):
                    x1, y1, x2, y2 = nx1, ny1, nx2, ny2
                    changed = True
        expanded.append((x1, y1, max(1, x2 - x1), max(1, y2 - y1)))
    return expanded
