"""OCR 性能基准测试 - 验证从 7.3s 优化到 2-3s 的目标"""
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import cv2


def create_test_image(width=1920, height=1080):
    """创建模拟真实网页/游戏的测试图片（包含英文文本）"""
    img = np.ones((height, width, 3), dtype=np.uint8) * 245  # 浅灰背景

    # 用 OpenCV 画一些文本行，模拟真实网页
    texts = [
        "Welcome to the Game Translation Tool",
        "This is a benchmark test for OCR performance.",
        "We need to optimize from 7.3 seconds to under 3 seconds.",
        "The following parameters have been tuned for speed:",
        "  - Image resize: 1152px max width",
        "  - Detection threshold: box_thresh=0.68",
        "  - Unclip ratio: 1.6",
        "  - Text score filter: 0.55",
        "  - Classification disabled: use_cls=False",
        "Settings configuration panel:",
        "Source Language: English",
        "Target Language: Chinese (Simplified)",
        "Translation Provider: Google Free",
        "API Key: (not required)",
        "Press F6 to start/stop translation",
        "Press ESC to stop current translation",
        "System tray is available for quick access",
        "Translation progress shows in status bar",
        "Overlay displays translated text with blue background",
        "Game dictionary can be customized for terminology",
        "Region selection allows focusing on specific areas",
        "Window mode captures a specific application window",
        "Fullscreen mode captures the entire screen",
        "The OCR engine uses RapidOCR with ONNX Runtime",
        "Performance improvement target: 2.4x speedup",
        "Current test: measuring end-to-end OCR latency",
        "Thank you for using our translation software!",
        "End of benchmark test image content line 28",
        "Line 29 with additional sample text for detection",
        "Line 30 final line in the synthetic test image",
    ]

    font = cv2.FONT_HERSHEY_SIMPLEX
    y_pos = 60
    for i, text in enumerate(texts):
        font_scale = 0.75 if i % 3 == 0 else 0.6
        thickness = 2 if i % 3 == 0 else 1
        color = (30, 30, 30)
        cv2.putText(img, text, (60, y_pos), font, font_scale, color, thickness, cv2.LINE_AA)
        y_pos += 32

    # 添加一些装饰元素模拟真实 UI
    cv2.rectangle(img, (30, 30), (width - 30, height - 30), (200, 200, 220), 2)
    cv2.rectangle(img, (40, 40), (width - 40, 100), (74, 144, 226), -1)
    cv2.putText(img, "FOXO TRANSLATOR v1.0", (70, 80), font, 1.0, (255, 255, 255), 2, cv2.LINE_AA)

    return img


def benchmark_ocr(n_runs=5, warmup=True):
    """基准测试 OCR 性能"""
    from foxo.worker import _get_ocr, _ocr_kwargs

    print("=" * 60)
    print("  Foxo OCR 性能基准测试")
    print("=" * 60)

    ocr = _get_ocr()
    kwargs = _ocr_kwargs()
    print(f"\n[参数配置]")
    for k, v in kwargs.items():
        print(f"  {k}: {v}")
    print(f"  use_cls: False")
    print(f"  max_width: 1152px")

    # 创建测试图
    img_fullhd = create_test_image(1920, 1080)
    print(f"\n[测试图片] 1920x1080 (模拟 FullHD 屏幕)")

    # 预热
    if warmup:
        print("\n[阶段 1/3] 模型预热 (冷启动)...")
        t0 = time.time()
        ocr(img_fullhd[:480, :640], **kwargs)
        t1 = time.time()
        print(f"  冷启动预热: {t1 - t0:.2f}s")

    # 先 resize（模拟 worker.py 中的流程）
    max_width = 1088
    h, w = img_fullhd.shape[:2]
    scale = max_width / w if w > max_width else 1.0
    if scale != 1.0:
        new_w, new_h = max_width, int(h * scale)
        ocr_img = cv2.resize(img_fullhd, (new_w, new_h), interpolation=cv2.INTER_AREA)
    else:
        ocr_img = img_fullhd
    if not ocr_img.flags['C_CONTIGUOUS']:
        ocr_img = np.ascontiguousarray(ocr_img)
    print(f"  Resize 后尺寸: {ocr_img.shape[1]}x{ocr_img.shape[0]} (scale={scale:.3f})")

    # 正式测试
    print(f"\n[阶段 2/3] 正式测试 ({n_runs} 轮)...")
    times = []
    for i in range(n_runs):
        t_start = time.time()
        result, elapse = ocr(ocr_img, **kwargs)
        t_end = time.time()
        elapsed = t_end - t_start
        times.append(elapsed)
        n_boxes = len(result) if result else 0
        print(f"  第 {i+1}/{n_runs} 轮: {elapsed:.2f}s  检测框数: {n_boxes}")

    # 统计
    avg = sum(times) / len(times)
    best = min(times)
    worst = max(times)

    print(f"\n[阶段 3/3] 结果统计")
    print(f"  平均耗时: {avg:.2f}s")
    print(f"  最快耗时: {best:.2f}s")
    print(f"  最慢耗时: {worst:.2f}s")

    # 评估目标
    target = 3.0
    original = 7.3
    speedup = original / avg if avg > 0 else 0
    print(f"\n[目标评估]")
    print(f"  原始耗时: {original}s (用户反馈)")
    print(f"  优化目标: < {target}s (2x+ 加速)")
    print(f"  实际性能: {avg:.2f}s")
    print(f"  加速倍数: {speedup:.1f}x")

    if avg <= target:
        print(f"\n  ✓ 达标! 平均耗时 {avg:.2f}s ≤ {target}s 目标")
        if best <= 2.0:
            print(f"  ✓ 优秀! 最佳情况 {best:.2f}s ≤ 2s")
    else:
        print(f"\n  ✗ 未达标，需要进一步优化")
        print(f"  差距: {avg - target:.2f}s")
    print("=" * 60)

    return {
        'avg': avg, 'best': best, 'worst': worst,
        'speedup': speedup, 'passed': avg <= target
    }


if __name__ == '__main__':
    result = benchmark_ocr(n_runs=5)
    sys.exit(0 if result['passed'] else 1)
