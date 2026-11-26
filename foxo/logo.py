"""Logo 加载与生成"""

import os
import math

from PySide6.QtCore import Qt, QRect, QRectF, QPointF
from PySide6.QtGui import (QFont, QIcon, QPixmap, QPainter, QPainterPath, QColor, QPen,
                         QBrush, QLinearGradient, QImage)

from foxo.config import PROJECT_ROOT


def render_logo_pixmap(size=256):
    """渲染 Foxo 透明底简约卡通线条狐狸耳朵图标"""
    target = max(1, int(size))
    render_size = max(target * 4, 512) if target <= 256 else target
    s = float(render_size)

    canvas = QPixmap(render_size, render_size)
    canvas.fill(Qt.transparent)

    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

    def pt(nx, ny):
        return QPointF(nx * s, ny * s)

    # 暖狐橙线性渐变画笔，在暖瓷白界面与浅/深色任务栏下均保持清晰辨识度
    stroke_grad = QLinearGradient(0.10 * s, 0.20 * s, 0.90 * s, 0.78 * s)
    stroke_grad.setColorAt(0.00, QColor('#EE904E'))
    stroke_grad.setColorAt(0.48, QColor('#DF773A'))
    stroke_grad.setColorAt(1.00, QColor('#C65D28'))
    stroke_brush = QBrush(stroke_grad)

    # 1. 主连续狐耳轮廓线条（外展锐角狐耳 + 颊侧耳根轻翘 + 柔和额顶弧线）
    outer_path = QPainterPath()
    outer_path.moveTo(pt(0.158, 0.724))
    # 左耳外侧：耳根轻收后顺势外展，流畅收束为利落尖狐耳
    outer_path.cubicTo(pt(0.168, 0.692), pt(0.134, 0.618), pt(0.110, 0.498))
    outer_path.cubicTo(pt(0.090, 0.386), pt(0.088, 0.272), pt(0.106, 0.212))
    # 左耳内侧：利落斜切汇入柔和额顶弧线
    outer_path.cubicTo(pt(0.212, 0.284), pt(0.312, 0.405), pt(0.380, 0.522))
    # 柔和额顶连线
    outer_path.cubicTo(pt(0.454, 0.488), pt(0.546, 0.488), pt(0.620, 0.522))
    # 右耳内侧（精确水平镜像）
    outer_path.cubicTo(pt(0.688, 0.405), pt(0.788, 0.284), pt(0.894, 0.212))
    # 右耳外侧（精确水平镜像）
    outer_path.cubicTo(pt(0.912, 0.272), pt(0.910, 0.386), pt(0.890, 0.498))
    outer_path.cubicTo(pt(0.866, 0.618), pt(0.832, 0.692), pt(0.842, 0.724))

    outer_pen = QPen(stroke_brush, s * 0.054, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setBrush(Qt.NoBrush)
    painter.setPen(outer_pen)
    painter.drawPath(outer_path)

    # 2. 低落位尖内耳轮廓：上方留足狐耳尖空间，小尺寸下仍清晰不糊
    inner_left = QPainterPath()
    inner_left.moveTo(pt(0.222, 0.616))
    inner_left.cubicTo(pt(0.190, 0.528), pt(0.180, 0.446), pt(0.194, 0.394))
    inner_left.cubicTo(pt(0.244, 0.434), pt(0.288, 0.492), pt(0.318, 0.558))

    inner_right = QPainterPath()
    inner_right.moveTo(pt(0.778, 0.616))
    inner_right.cubicTo(pt(0.810, 0.528), pt(0.820, 0.446), pt(0.806, 0.394))
    inner_right.cubicTo(pt(0.756, 0.434), pt(0.712, 0.492), pt(0.682, 0.558))

    inner_pen = QPen(stroke_brush, s * 0.041, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(inner_pen)
    painter.drawPath(inner_left)
    painter.drawPath(inner_right)

    painter.end()

    if render_size != target:
        return canvas.scaled(target, target, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return canvas


def generate_logo(size=64):
    """生成 Foxo 简约线条狐耳矢量图标（回退方案与默认矢量图标）"""
    icon = QIcon()
    sizes = [16, 24, 32, 48, 64, 128, 256]
    if size not in sizes:
        sizes.append(size)
    for s in sorted(set(sizes)):
        icon.addPixmap(render_logo_pixmap(s))
    return icon


def _trim_transparent(pixmap, alpha_thresh=5):
    """裁剪掉透明边缘，只保留有效内容区域

    alpha_thresh=5: 允许半透明的边缘像素（抗锯齿羽化）被保留，
    比之前的 10 更不激进，避免裁掉主体的羽化边缘。
    """
    img = pixmap.toImage()
    h, w = img.height(), img.width()
    bbox = None
    for y in range(h):
        for x in range(w):
            if img.pixelColor(x, y).alpha() > alpha_thresh:
                bbox = [x, y, x, y]
                break
        if bbox:
            break
    if not bbox:
        return pixmap
    for y in range(bbox[1], h):
        for x in range(w):
            if img.pixelColor(x, y).alpha() > alpha_thresh:
                if x < bbox[0]:
                    bbox[0] = x
                if x > bbox[2]:
                    bbox[2] = x
                if y > bbox[3]:
                    bbox[3] = y
    return pixmap.copy(bbox[0], bbox[1], bbox[2] - bbox[0] + 1, bbox[3] - bbox[1] + 1)


def _add_padding(pixmap, padding_ratio=0.10):
    """给裁剪后的主体四周加内边距（默认 10%），避免圆形/异形主体被紧贴边缘裁切

    padding_ratio: 内边距 / 长边
    """
    w, h = pixmap.width(), pixmap.height()
    if w == 0 or h == 0:
        return pixmap
    pad = int(max(w, h) * padding_ratio)
    new_w, new_h = w + 2 * pad, h + 2 * pad
    canvas = QPixmap(new_w, new_h)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    painter.drawPixmap(pad, pad, pixmap)
    painter.end()
    return canvas


def _remove_corner_background(pixmap, tolerance=30):
    """去除图片四角/边缘白色背景（Flood Fill 泛洪填充 + 边缘羽化 + 三重安全保护）

    专门处理「深色/浅色主体 + 白色圆角/白底」的 logo：
      1. 已有透明像素（alpha<255 占比 > 1%）→ 保留用户设计
      2. 检查四个角是否有白色 → 有则尝试去除（不再依赖四边中位数）
      3. Flood Fill 后若想删 > 60% 总面积 → 判定误删，放弃

    PySide6 兼容：使用 bytes() 读取 QImage 数据，避免 ptr.setsize() 崩溃。
    """
    from collections import deque
    import numpy as np

    w, h = pixmap.width(), pixmap.height()
    if w < 4 or h < 4:
        return pixmap

    # 1. 读入 numpy 数组（PySide6 兼容方式）
    img = pixmap.toImage().convertToFormat(QImage.Format_RGBA8888)
    bpl = img.bytesPerLine()
    # PySide6: img.bits() 返回 memoryview，用 bytes() 拷贝为 bytes
    raw_bytes = bytes(img.bits())
    raw = np.frombuffer(raw_bytes, dtype=np.uint8).reshape(h, bpl)
    arr = raw[:, :w * 4].reshape(h, w, 4).copy()

    # 安全门 1：已有透明像素占比 > 15% → 判定为用户设计的透明背景，保留
    #    （抗锯齿边缘通常占 2-8%，15% 阈值可区分"白底+抗锯齿"与"透明底设计"）
    if np.count_nonzero(arr[:, :, 3] < 255) / (w * h) > 0.15:
        return pixmap

    # 安全门 2：检查四个角的颜色是否有"白色/接近白"
    #    只要求"任一角落"任一通道 >= 210 即可，兼容深色主体 + 白色圆角 logo
    corners = [
        arr[0, 0, :3], arr[0, -1, :3],
        arr[-1, 0, :3], arr[-1, -1, :3],
    ]
    has_white_corner = any(
        c[0] >= 210 and c[1] >= 210 and c[2] >= 210
        for c in corners
    )
    if not has_white_corner:
        return pixmap  # 四个角都没有白色，不需要处理

    # 2. 从「所有边缘像素」取白度 ≥ 210 的像素作为种子 + 收集背景参考色
    #    兼容情况 A：整张白底（四边都是白）→ 大量种子
    #    兼容情况 B：深色主体 + 白色圆角 → 只有角落的种子
    bg_candidates = []
    seed_positions = []
    for x in range(w):
        for y in (0, h - 1):
            r, g, b = int(arr[y, x, 0]), int(arr[y, x, 1]), int(arr[y, x, 2])
            if r >= 210 and g >= 210 and b >= 210:
                seed_positions.append((x, y))
                bg_candidates.append([r, g, b])
    for y in range(h):
        for x in (0, w - 1):
            r, g, b = int(arr[y, x, 0]), int(arr[y, x, 1]), int(arr[y, x, 2])
            if r >= 210 and g >= 210 and b >= 210:
                seed_positions.append((x, y))
                bg_candidates.append([r, g, b])

    if not bg_candidates:
        return pixmap

    # 背景色 = 所有白色种子像素的中位数（更鲁棒）
    bg_r, bg_g, bg_b = map(int, np.median(bg_candidates, axis=0))

    # 3. Flood Fill：从白色种子向内泛洪
    visited = np.zeros((h, w), dtype=np.uint8)
    q = deque(seed_positions)

    tol_sq = tolerance * tolerance * 3
    while q:
        x, y = q.popleft()
        if 0 <= x < w and 0 <= y < h and not visited[y, x]:
            r, g, b = arr[y, x, :3].astype(int)
            if (r - bg_r) ** 2 + (g - bg_g) ** 2 + (b - bg_b) ** 2 <= tol_sq:
                visited[y, x] = 1
                q.extend([(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)])

    # 安全门 3：想删的像素 > 60% → 判定误删，放弃
    if np.count_nonzero(visited) / (w * h) > 0.60:
        return pixmap

    # 4. 边缘羽化抗锯齿
    try:
        from scipy import ndimage as _ndi
        fg = (visited == 0).astype(np.uint8)
        dist = _ndi.distance_transform_edt(fg)
        edge_mask = dist < 1.5
        edge_alpha = np.clip(dist / 1.5, 0.0, 1.0) * 255
        alpha_new = np.where(edge_mask, edge_alpha, arr[:, :, 3].astype(float))
        alpha_new[visited == 1] = 0
        arr[:, :, 3] = np.clip(alpha_new, 0, 255).astype(np.uint8)
    except Exception:
        arr[visited == 1, 3] = 0

    # 5. 写回 QImage（PySide6 兼容：用处理后的 bytes 重建 QImage）
    processed_bytes = arr.tobytes()
    new_img = QImage(processed_bytes, w, h, bpl, QImage.Format_RGBA8888)
    # copy() 确保底层数据安全（QImage 不接管外部数据所有权）
    return QPixmap.fromImage(new_img.copy())


def _round_corners(pixmap, radius_ratio=0.20):
    """对 pixmap 做圆角裁剪（兜底），确保四角为绝对透明

    radius_ratio: 圆角半径 / 短边
    """
    w, h = pixmap.width(), pixmap.height()
    if w < 2 or h < 2:
        return pixmap
    r = int(min(w, h) * radius_ratio)
    if r <= 0:
        return pixmap

    canvas = QPixmap(w, h)
    canvas.fill(Qt.transparent)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    painter.setBrush(QBrush(pixmap))
    painter.setPen(Qt.NoPen)
    painter.drawRoundedRect(0, 0, w, h, r, r)
    painter.end()
    return canvas


def load_logo_icon(size=64):
    """加载 Logo：优先使用 assets/logo.png，回退到代码生成

    为不同使用场景（任务栏、托盘、标题栏）预生成多尺寸 pixmap。
    关键处理：
      1. 去除四角背景色（适用于白底/纯色底图标）
      2. 在透明正方形画布上居中绘制，保证非正方形 logo 不出现白角
    """
    pixmap = _load_logo_pixmap_raw()
    if pixmap is None:
        return generate_logo(size)
    return _pixmap_to_icon(pixmap, include_padding=True)


def load_logo_icon_tight(size=64):
    """加载紧凑版 Logo：去除内部 padding，让主体填满容器

    用于标题栏徽标、设置面板侧栏等需要图标充满显示区域的场景。
    """
    pixmap = _load_logo_pixmap_raw()
    if pixmap is None:
        return generate_logo(size)
    return _pixmap_to_icon(pixmap, include_padding=False)


def _load_logo_pixmap_raw():
    """从 assets/logo.png 读取原始 pixmap 并做背景清理"""
    logo_paths = [
        os.path.join(PROJECT_ROOT, 'assets', 'logo.png'),
        os.path.join(PROJECT_ROOT, 'assets', 'logo.jpg'),
        os.path.join(PROJECT_ROOT, 'logo.png'),
    ]
    for logo_path in logo_paths:
        if os.path.exists(logo_path):
            try:
                pixmap = QPixmap(logo_path)
                if not pixmap.isNull():
                    # 1. 去除白边背景
                    pixmap = _remove_corner_background(pixmap, tolerance=30)
                    # 2. 裁剪透明边缘
                    pixmap = _trim_transparent(pixmap, alpha_thresh=5)
                    return pixmap
            except Exception as e:
                print(f'[Logo] 加载 {logo_path} 失败: {e}')
    return None


def _pixmap_to_icon(pixmap, include_padding=True):
    """将处理后的 pixmap 转为 QIcon

    include_padding=True: 加 3% 内边距（适合任务栏/托盘）
    include_padding=False: 无内边距，主体填满（适合标题栏徽标）
    """
    if include_padding:
        pixmap = _add_padding(pixmap, padding_ratio=0.03)

    icon = QIcon()
    for s in [16, 24, 32, 48, 64, 128, 256]:
        canvas = QPixmap(s, s)
        canvas.fill(Qt.transparent)
        scaled = pixmap.scaled(
            s, s, Qt.KeepAspectRatio,
            Qt.SmoothTransformation
        )
        dx = max(0, (s - scaled.width()) // 2)
        dy = max(0, (s - scaled.height()) // 2)

        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.drawPixmap(dx, dy, scaled)
        painter.end()
        icon.addPixmap(canvas)
    return icon
