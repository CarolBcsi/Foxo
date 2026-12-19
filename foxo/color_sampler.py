"""原位 UI 底色采样与高对比文字色计算

通过采样 OCR 文本框四周 2~5px 环形边缘像素的中位数 RGB，
准确提取游戏按钮 / 面板底色，并按感知亮度自动匹配深色/浅色文字，
使覆盖译文自然融入游戏原生 UI（深色面板白字，浅色按钮黑字）。
"""

import numpy as np


def compute_luminance(rgb):
    """计算 RGB(0-255) 的感知亮度（Rec.601）"""
    r, g, b = rgb
    return 0.299 * r + 0.587 * g + 0.114 * b


def compute_wcag_luminance(rgb):
    """计算 sRGB(0-255) 的 WCAG 2.x 线性相对亮度 (0.0 ~ 1.0)"""
    def _lin(ch):
        c = max(0.0, min(1.0, float(ch) / 255.0))
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def sample_box_style(img_rgb, box):
    """采样文本框四周边缘底色并计算最佳文字/边框配色

    Args:
        img_rgb: 截图 RGB numpy 数组 (H, W, 3)
        box: 文本框四点坐标 [[x1,y1], [x2,y2], ...]

    Returns:
        dict: {
            'bg': (r, g, b),
            'fg': '#1a1f29' | '#f8fafc',
            'border': (r, g, b),
            'luminance': float,
        }
    """
    default_style = {
        'bg': (28, 34, 48),
        'fg': '#f8fafc',
        'border': (255, 255, 255),
        'luminance': 34.0,
    }
    if img_rgb is None or img_rgb.size == 0 or not box:
        return default_style

    h, w = img_rgb.shape[:2]
    xs = [p[0] for p in box]
    ys = [p[1] for p in box]
    x1 = max(0, min(w - 1, int(min(xs))))
    y1 = max(0, min(h - 1, int(min(ys))))
    x2 = max(x1 + 1, min(w, int(max(xs))))
    y2 = max(y1 + 1, min(h, int(max(ys))))

    # 在外扩 [outer_pad] 与内框之间采样环形边框像素（避开中间文字笔画）
    ring = max(2, min(6, int((y2 - y1) * 0.18)))
    ox1 = max(0, x1 - ring)
    oy1 = max(0, y1 - ring)
    ox2 = min(w, x2 + ring)
    oy2 = min(h, y2 + ring)

    strips = []
    if y1 > oy1:
        strips.append(img_rgb[oy1:y1, ox1:ox2, :3].reshape(-1, 3))
    if oy2 > y2:
        strips.append(img_rgb[y2:oy2, ox1:ox2, :3].reshape(-1, 3))
    if x1 > ox1:
        strips.append(img_rgb[y1:y2, ox1:x1, :3].reshape(-1, 3))
    if ox2 > x2:
        strips.append(img_rgb[y1:y2, x2:ox2, :3].reshape(-1, 3))

    if strips:
        pixels = np.concatenate(strips, axis=0)
    else:
        # 紧贴图像边缘时，回退采样框内像素
        pixels = img_rgb[y1:y2, x1:x2, :3].reshape(-1, 3)

    if pixels.size == 0:
        return default_style

    # 若外环通道内方差过大（如紧窄胶囊按钮溢出到反差背景），补采四角内边距像素并取更一致簇的中位数
    if pixels.shape[0] >= 4:
        outer_std = float(np.std(pixels, axis=0).mean())
        if outer_std > 48.0:
            cw = max(1, min(6, (x2 - x1) // 6))
            ch = max(1, min(4, (y2 - y1) // 4))
            corners = [
                img_rgb[y1:y1 + ch, x1:x1 + cw, :3].reshape(-1, 3),
                img_rgb[y1:y1 + ch, max(x1, x2 - cw):x2, :3].reshape(-1, 3),
                img_rgb[max(y1, y2 - ch):y2, x1:x1 + cw, :3].reshape(-1, 3),
                img_rgb[max(y1, y2 - ch):y2, max(x1, x2 - cw):x2, :3].reshape(-1, 3),
            ]
            inner_px = np.concatenate([c for c in corners if c.size > 0], axis=0)
            if inner_px.size > 0 and float(np.std(inner_px, axis=0).mean()) < outer_std:
                pixels = inner_px

    med = np.median(pixels, axis=0)
    r, g, b = int(med[0]), int(med[1]), int(med[2])
    lum = compute_luminance((r, g, b))
    wcag_lum = compute_wcag_luminance((r, g, b))

    if wcag_lum >= 0.28:
        # 浅色 UI 面板/按钮 → 深炭色文字 + 微深边框
        fg = '#1a1f29'
        border = (max(0, r - 35), max(0, g - 35), max(0, b - 35))
    else:
        # 深色 UI 面板/按钮 → 亮白色文字 + 微亮边框
        fg = '#f8fafc'
        border = (min(255, r + 45), min(255, g + 45), min(255, b + 45))

    return {
        'bg': (r, g, b),
        'fg': fg,
        'border': border,
        'luminance': round(lum, 1),
    }
