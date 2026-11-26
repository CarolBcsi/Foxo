"""DXGI Desktop Duplication 截图模块

基于 dxcam 实现，相比 mss 有 10-400 倍速度提升（热路径 0.1-6ms vs 25-40ms）。
支持全屏截图、区域截图、帧差检测（脏矩形增量）。
"""

import threading
import time
import numpy as np

try:
    import dxcam
    _DXCAM_AVAILABLE = True
except ImportError:
    _DXCAM_AVAILABLE = False

_camera = None
_camera_lock = threading.Lock()
_dxgi_cooldown_until = 0.0
_DXGI_COOLDOWN_SEC = 5.0
_warmed_up = False


def _reset_camera_locked():
    """在持锁状态下安全释放 DXGI 相机并进入冷却期，避免跨线程销毁或刷屏报错"""
    global _camera, _dxgi_cooldown_until, _warmed_up
    cam = _camera
    _camera = None
    _warmed_up = False
    _dxgi_cooldown_until = time.monotonic() + _DXGI_COOLDOWN_SEC
    if cam is not None:
        try:
            release_fn = getattr(cam, 'release', None)
            if callable(release_fn):
                release_fn()
        except Exception:
            pass


def release_camera():
    """退出时安全释放全局 DXGI 相机实例"""
    global _camera, _warmed_up
    with _camera_lock:
        cam = _camera
        _camera = None
        _warmed_up = False
        if cam is not None:
            try:
                release_fn = getattr(cam, 'release', None)
                if callable(release_fn):
                    release_fn()
            except Exception:
                pass


def _get_camera():
    """全局单实例 DXGI 相机，避免多线程重复创建/跨线程销毁 COM 对象触发崩溃"""
    global _camera, _warmed_up
    if not _DXCAM_AVAILABLE:
        return None
    if time.monotonic() < _dxgi_cooldown_until:
        return None
    with _camera_lock:
        if time.monotonic() < _dxgi_cooldown_until:
            return None
        if _camera is None:
            try:
                _camera = dxcam.create(output_color="RGB")
                _warmed_up = False
            except Exception as e:
                print(f'[DXGI] 创建相机失败，将回退至 mss: {e}')
                _reset_camera_locked()
                return None
        return _camera


def warmup():
    """预热 DXGI 相机，避免首次截图返回 None（已预热后幂等返回，异常时静默回退 mss）"""
    global _warmed_up
    if not _DXCAM_AVAILABLE:
        return
    if _warmed_up:
        return
    cam = _get_camera()
    if cam is None:
        return
    with _camera_lock:
        if _warmed_up:
            return
        try:
            frame = cam.grab()
            if frame is None:
                time.sleep(0.05)
                cam.grab()
            _warmed_up = True
        except Exception as e:
            print(f'[DXGI] 预热失败，将回退至 mss: {e}')
            _reset_camera_locked()


def is_available():
    return _DXCAM_AVAILABLE


def capture_fullscreen_dxgi():
    """DXGI 全屏截图，返回 RGB numpy 数组

    单次捕获，不重试。若返回 None 或发生异常，调用方直接回退到 mss。
    """
    cam = _get_camera()
    if cam is None:
        return None
    with _camera_lock:
        try:
            return cam.grab()
        except Exception as e:
            print(f'[DXGI] 全屏截图失败，回退至 mss: {e}')
            _reset_camera_locked()
            return None


def capture_region_dxgi(x, y, w, h):
    """DXGI 区域截图（单次捕获，不重试）

    dxcam 的 region 参数是 (left, top, right, bottom) 格式。
    超出主屏边界时直接返回 None 交由 mss 按原坐标捕获，避免整体偏移。
    """
    cam = _get_camera()
    if cam is None:
        return None

    try:
        screen_w, screen_h = cam.width, cam.height
    except (AttributeError, TypeError):
        import mss
        with mss.mss() as s:
            mon = s.monitors[0]
            screen_w, screen_h = mon['width'], mon['height']

    left = int(x)
    top = int(y)
    right = int(x + w)
    bottom = int(y + h)

    # 若请求区域超出主屏 DXGI 范围（如副屏或最大化窗口负边框），直接返回 None 交由 mss 按原坐标捕获，
    # 避免静默裁剪起点导致截图原点与 offset_x/offset_y 不一致而产生整体偏移。
    if left < 0 or top < 0 or right > screen_w or bottom > screen_h:
        return None
    if right <= left or bottom <= top:
        return None

    region = (left, top, right, bottom)
    with _camera_lock:
        try:
            return cam.grab(region=region)
        except Exception as e:
            print(f'[DXGI] 区域截图失败，回退至 mss: {e}')
            _reset_camera_locked()
            return None


def compute_dirty_rects(prev_frame, curr_frame, block_size=32, threshold=8):
    """计算两帧之间的脏矩形区域

    将画面分成 block_size×block_size 的网格，比较每个块的像素差异。
    返回变化的块合并后的矩形列表 [(x, y, w, h), ...]

    Args:
        prev_frame: 上一帧 RGB 图像
        curr_frame: 当前帧 RGB 图像
        block_size: 网格块大小（像素）
        threshold: MAD 阈值，超过则认为该块变化

    Returns:
        脏矩形列表，格式 [(x, y, w, h), ...]
    """
    if prev_frame is None or curr_frame is None:
        return []
    if prev_frame.shape != curr_frame.shape:
        return []

    h, w = curr_frame.shape[:2]
    # 裁剪到 block_size 的整数倍
    gh = h // block_size
    gw = w // block_size
    h_crop = gh * block_size
    w_crop = gw * block_size

    # 向量化计算所有 block 的 MAD
    prev_crop = prev_frame[:h_crop, :w_crop].astype(np.int16)
    curr_crop = curr_frame[:h_crop, :w_crop].astype(np.int16)
    diff = np.abs(prev_crop - curr_crop)

    # reshape 成 (gh, block_size, gw, block_size, channels) 然后求均值
    block_mad = diff.reshape(gh, block_size, gw, block_size, -1).mean(axis=(1, 3))

    # 标记脏块（block_mad 可能带通道维度，用 any 折叠）
    dirty_mask = (block_mad > threshold).any(axis=-1) if block_mad.ndim == 3 else (block_mad > threshold)
    dirty_blocks = set()
    for by in range(gh):
        for bx in range(gw):
            if dirty_mask[by, bx]:
                dirty_blocks.add((bx, by))

    if not dirty_blocks:
        return []

    # 合并相邻脏块为矩形（简单合并：取所有脏块的最小外接矩形）
    if len(dirty_blocks) > 200:
        # 太多脏块，直接返回全屏
        return [(0, 0, w, h)]

    # 连通分量合并
    visited = set()
    rects = []
    for block in dirty_blocks:
        if block in visited:
            continue
        # BFS 找连通区域
        queue = [block]
        min_bx, min_by = block
        max_bx, max_by = block
        while queue:
            bx, by = queue.pop()
            if (bx, by) in visited or (bx, by) not in dirty_blocks:
                continue
            visited.add((bx, by))
            min_bx = min(min_bx, bx)
            min_by = min(min_by, by)
            max_bx = max(max_bx, bx)
            max_by = max(max_by, by)
            # 检查四邻
            for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                nb = (bx + dx, by + dy)
                if nb in dirty_blocks and nb not in visited:
                    queue.append(nb)

        # 转换为像素坐标
        x0 = min_bx * block_size
        y0 = min_by * block_size
        x1 = min((max_bx + 1) * block_size, w)
        y1 = min((max_by + 1) * block_size, h)
        rects.append((x0, y0, x1 - x0, y1 - y0))

    return rects


def merge_rects(rects):
    """合并重叠或相邻的矩形（简化版：取外接矩形）"""
    if not rects:
        return []
    if len(rects) == 1:
        return rects

    xs = [r[0] for r in rects]
    ys = [r[1] for r in rects]
    x2s = [r[0] + r[2] for r in rects]
    y2s = [r[1] + r[3] for r in rects]

    return [(min(xs), min(ys), max(x2s) - min(xs), max(y2s) - min(ys))]


def merge_nearby_rects(rects, gap=80):
    """贪心合并相近的脏矩形

    策略：按 x 排序，若两矩形 x 方向间距 < gap 且 y 有重叠，则合并。
    多轮迭代直到无变化。避免对每个小脏区单独跑 OCR（开销过大）。
    """
    if not rects:
        return []
    rects = list(rects)
    changed = True
    while changed:
        changed = False
        # 按 x 排序
        rects.sort(key=lambda r: (r[0], r[1]))
        new_rects = []
        used = [False] * len(rects)
        for i, r1 in enumerate(rects):
            if used[i]:
                continue
            x1, y1, w1, h1 = r1
            x1r, y1r = x1 + w1, y1 + h1
            merged = r1
            for j in range(i + 1, len(rects)):
                if used[j]:
                    continue
                r2 = rects[j]
                x2, y2, w2, h2 = r2
                x2r, y2r = x2 + w2, y2 + h2
                # x 方向间距 < gap 且 y 方向有重叠
                x_gap = x2 - (merged[0] + merged[2])
                y_overlap = not (merged[1] + merged[3] < y2 or y2r < merged[1])
                if x_gap < gap and x_gap >= -min(merged[2], w2) and y_overlap:
                    # 合并
                    nx = min(merged[0], x2)
                    ny = min(merged[1], y2)
                    nxr = max(merged[0] + merged[2], x2 + w2)
                    nyr = max(merged[1] + merged[3], y2 + h2)
                    merged = (nx, ny, nxr - nx, nyr - ny)
                    used[j] = True
                    changed = True
            used[i] = True
            new_rects.append(merged)
        rects = new_rects
    return rects


def pad_rects(rects, pad=24, img_w=None, img_h=None):
    """为脏矩形增加外边距，防止文字行刚好落在网格边界上被截断"""
    padded = []
    for (x, y, w, h) in rects:
        nx = max(0, int(x - pad))
        ny = max(0, int(y - pad))
        nx2 = int(x + w + pad)
        ny2 = int(y + h + pad)
        if img_w is not None:
            nx2 = min(int(img_w), nx2)
        if img_h is not None:
            ny2 = min(int(img_h), ny2)
        nw = nx2 - nx
        nh = ny2 - ny
        if nw > 0 and nh > 0:
            padded.append((nx, ny, nw, nh))
    return padded
