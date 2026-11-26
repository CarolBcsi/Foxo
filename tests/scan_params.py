"""快速参数扫描 - 寻找最佳 (width, box_thresh) 组合"""
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import cv2
from tests.benchmark_ocr import create_test_image

def scan():
    from foxo.worker import _get_ocr

    ocr = _get_ocr()
    img_fullhd = create_test_image(1920, 1080)

    # 预热第一次（模型加载）
    ocr(np.zeros((240, 320, 3), dtype=np.uint8), box_thresh=0.7, unclip_ratio=1.6, text_score=0.55)

    configs = [
        # (max_width, box_thresh, unclip_ratio)
        (1152, 0.70, 1.6),
        (1152, 0.72, 1.5),
        (1088, 0.68, 1.6),
        (1088, 0.70, 1.5),
        (1024, 0.68, 1.6),
        (1024, 0.70, 1.5),
    ]

    print(f"{'宽度':<8}{'thresh':<10}{'unclip':<10}{'平均(s)':<10}{'最快(s)':<10}{'框数':<8}")
    print("-" * 60)

    best_avg = 999
    best_cfg = None

    for mw, bt, ur in configs:
        h, w = img_fullhd.shape[:2]
        scale = mw / w if w > mw else 1.0
        nw, nh = mw, int(h * scale)
        ocr_img = cv2.resize(img_fullhd, (nw, nh), interpolation=cv2.INTER_AREA)
        if not ocr_img.flags['C_CONTIGUOUS']:
            ocr_img = np.ascontiguousarray(ocr_img)

        times = []
        n_boxes = 0
        kwargs = dict(box_thresh=bt, unclip_ratio=ur, text_score=0.55)

        for i in range(4):  # 每组合跑 4 次
            t0 = time.time()
            result, _ = ocr(ocr_img, **kwargs)
            t1 = time.time()
            times.append(t1 - t0)
            if result:
                n_boxes = len(result)

        avg = sum(times) / len(times)
        best = min(times)
        print(f"{mw:<8}{bt:<10}{ur:<10}{avg:<10.2f}{best:<10.2f}{n_boxes:<8}")

        if avg < best_avg and n_boxes >= 24:  # 保证检测框数不会太少（识别率底线）
            best_avg = avg
            best_cfg = (mw, bt, ur, n_boxes)

    print("\n" + "=" * 60)
    if best_cfg:
        print(f"🏆 最优组合: max_width={best_cfg[0]}, box_thresh={best_cfg[1]}, unclip_ratio={best_cfg[2]}")
        print(f"   平均耗时: {best_avg:.2f}s, 检测框数: {best_cfg[3]}")
    print("=" * 60)


if __name__ == '__main__':
    scan()
