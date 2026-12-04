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
_dxgi_last_ok_region = None


def _reset_camera_locked():
    """在持锁状态下安全释放 DXGI 相机并进入冷却期，避免跨线程销毁或刷屏报错"""
    global _camera, _dxgi_cooldown_until, _warmed_up, _dxgi_last_ok_region
    cam = _camera
    _camera = None
    _warmed_up = False
    _dxgi_last_ok_region = None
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
    global _camera, _warmed_up, _dxgi_last_ok_region
    with _camera_lock:
        cam = _camera
        _camera = None
        _warmed_up = False
        _dxgi_last_ok_region = None
        if cam is not None:
            try:
                release_fn = getattr(cam, 'release', None)
                if callable(release_fn):
                    release_fn()
            except Exception:
                pass


def _get_camera():
    """全局单实例 DXGI 相机，避免多线程重复创建/跨线程销毁 COM 对象触发崩溃"""
    global _camera, _warmed_up, _dxgi_last_ok_region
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
                _dxgi_last_ok_region = None
            except Exception as e:
                print(f'[DXGI] 创建相机失败，将回退至 mss: {e}')
                _reset_camera_locked()
                return None
        return _camera


def warmup():
    """预热 DXGI 相机，避免首次截图返回 None（已预热后幂等返回，异常时静默回退 mss）"""
    global _warmed_up, _dxgi_last_ok_region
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
                frame = cam.grab()
            if frame is not None:
                _dxgi_last_ok_region = 'fullscreen'
            _warmed_up = True
        except Exception as e:
            print(f'[DXGI] 预热失败，将回退至 mss: {e}')
            _reset_camera_locked()


def is_available():
    return _DXCAM_AVAILABLE


def capture_fullscreen_dxgi_ex():
    """DXGI 全屏截图（区分静态无新帧与失败回退），返回 (status, frame)

    status:
      - 'ok': 成功抓取新帧
      - 'unchanged': DWM 未提交新帧（画面与上次成功抓帧完全一致）
      - 'fallback': DXGI 不可用或尚未建立首帧基准/发生异常，应回退 mss
    """
    global _dxgi_last_ok_region
    cam = _get_camera()
    if cam is None:
        return 'fallback', None
    with _camera_lock:
        try:
            frame = cam.grab()
            if frame is not None:
                _dxgi_last_ok_region = 'fullscreen'
                return 'ok', frame
            if _dxgi_last_ok_region == 'fullscreen':
                return 'unchanged', None
            return 'fallback', None
        except Exception as e:
            print(f'[DXGI] 全屏截图失败，回退至 mss: {e}')
            _reset_camera_locked()
            return 'fallback', None


def capture_fullscreen_dxgi():
    """DXGI 全屏截图，返回 RGB numpy 数组

    单次捕获，不重试。若返回 None 或发生异常，调用方直接回退到 mss。
    """
    status, frame = capture_fullscreen_dxgi_ex()
    return frame if status == 'ok' else None


def capture_region_dxgi_ex(x, y, w, h):
    """DXGI 区域截图（区分静态无新帧与失败回退），返回 (status, frame)"""
    global _dxgi_last_ok_region
    cam = _get_camera()
    if cam is None:
        return 'fallback', None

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

    # 若请求区域超出主屏 DXGI 范围（如副屏或最大化窗口负边框），直接返回 fallback 交由 mss 按原坐标捕获，
    # 避免静默裁剪起点导致截图原点与 offset_x/offset_y 不一致而产生整体偏移。
    if left < 0 or top < 0 or right > screen_w or bottom > screen_h:
        return 'fallback', None
    if right <= left or bottom <= top:
        return 'fallback', None

    is_full_monitor = (left == 0 and top == 0 and right == screen_w and bottom == screen_h)
    region = (left, top, right, bottom)
    region_key = 'fullscreen' if is_full_monitor else region
    with _camera_lock:
        try:
            frame = cam.grab() if is_full_monitor else cam.grab(region=region)
            if frame is not None:
                _dxgi_last_ok_region = region_key
                return 'ok', frame
            if _dxgi_last_ok_region == region_key:
                return 'unchanged', None
            return 'fallback', None
        except Exception as e:
            print(f'[DXGI] 区域截图失败，回退至 mss: {e}')
            _reset_camera_locked()
            return 'fallback', None


def capture_region_dxgi(x, y, w, h):
    """DXGI 区域截图（单次捕获，不重试）

    dxcam 的 region 参数是 (left, top, right, bottom) 格式。
    超出主屏边界时直接返回 None 交由 mss 按原坐标捕获，避免整体偏移。
    """
    status, frame = capture_region_dxgi_ex(x, y, w, h)
    return frame if status == 'ok' else None


def compute_dirty_rects(prev_frame, curr_frame, block_size=32, threshold=8):
    """计算两帧之间的脏矩形区域

    将画面分成 block_size×block_size 的网格（含底部与右侧余数边带），比较每个块的像素差异。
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
    gh = h // block_size
    gw = w // block_size
    if gh <= 0 or gw <= 0:
        return []
    h_crop = gh * block_size
    w_crop = gw * block_size
    has_bottom = h_crop < h
    has_right = w_crop < w
    gh_ext = gh + (1 if has_bottom else 0)
    gw_ext = gw + (1 if has_right else 0)

    dirty_mask = None
    if (prev_frame.dtype == np.uint8 and curr_frame.dtype == np.uint8
            and (prev_frame.ndim == 2 or prev_frame.shape[2] <= 4)):
        try:
            import cv2
            diff = cv2.absdiff(prev_frame, curr_frame)
            main_mad = cv2.resize(diff[:h_crop, :w_crop], (gw, gh), interpolation=cv2.INTER_AREA)
            main_dirty = (main_mad > threshold).any(axis=-1) if main_mad.ndim == 3 else (main_mad > threshold)
            if not has_bottom and not has_right:
                dirty_mask = main_dirty
            else:
                dirty_mask = np.zeros((gh_ext, gw_ext), dtype=bool)
                dirty_mask[:gh, :gw] = main_dirty
                if has_bottom:
                    bot_mad = cv2.resize(diff[h_crop:h, :w_crop], (gw, 1), interpolation=cv2.INTER_AREA)
                    bot_dirty = (bot_mad[0] > threshold).any(axis=-1) if bot_mad.ndim == 3 else (bot_mad[0] > threshold)
                    dirty_mask[gh, :gw] = bot_dirty
                if has_right:
                    right_mad = cv2.resize(diff[:h_crop, w_crop:w], (1, gh), interpolation=cv2.INTER_AREA)
                    right_dirty = (right_mad[:, 0] > threshold).any(axis=-1) if right_mad.ndim == 3 else (right_mad[:, 0] > threshold)
                    dirty_mask[:gh, gw] = right_dirty
                if has_bottom and has_right:
                    corner = diff[h_crop:h, w_crop:w]
                    c_mad = corner.mean(axis=(0, 1))
                    dirty_mask[gh, gw] = bool(np.any(c_mad > threshold))
        except Exception:
            dirty_mask = None

    if dirty_mask is None:
        # NumPy 向量化回退分支（同步覆盖主网格及底部/右侧余数边带）
        diff = np.abs(prev_frame.astype(np.int16) - curr_frame.astype(np.int16))
        main_mad = diff[:h_crop, :w_crop].reshape(gh, block_size, gw, block_size, -1).mean(axis=(1, 3))
        main_dirty = (main_mad > threshold).any(axis=-1)
        if not has_bottom and not has_right:
            dirty_mask = main_dirty
        else:
            dirty_mask = np.zeros((gh_ext, gw_ext), dtype=bool)
            dirty_mask[:gh, :gw] = main_dirty
            if has_bottom:
                bot_mad = diff[h_crop:h, :w_crop].reshape(h - h_crop, gw, block_size, -1).mean(axis=(0, 2))
                dirty_mask[gh, :gw] = (bot_mad > threshold).any(axis=-1)
            if has_right:
                right_mad = diff[:h_crop, w_crop:w].reshape(gh, block_size, w - w_crop, -1).mean(axis=(1, 2))
                dirty_mask[:gh, gw] = (right_mad > threshold).any(axis=-1)
            if has_bottom and has_right:
                c_mad = diff[h_crop:h, w_crop:w].reshape(-1, diff.shape[2] if diff.ndim == 3 else 1).mean(axis=0)
                dirty_mask[gh, gw] = bool((c_mad > threshold).any())

    ys, xs = np.nonzero(dirty_mask)
    if len(xs) == 0:
        return []
    if len(xs) > max(200, int(dirty_mask.size * 0.30)):
        # 变化面积过大，直接返回全屏
        return [(0, 0, w, h)]

    dirty_blocks = set(zip(xs.tolist(), ys.tolist()))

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
