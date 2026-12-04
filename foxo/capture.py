"""屏幕截图与窗口枚举（Windows）

内置防自捕获（WDA_EXCLUDEFROMCAPTURE）与无焦点鼠标穿透（WS_EX_TRANSPARENT | WS_EX_NOACTIVATE），
确保外部覆盖层既不会抢占游戏焦点、也不会被截屏二次捕获导致闪烁死循环。
"""

import ctypes
import threading
from ctypes import wintypes
import numpy as np
import mss as _mss_mod

user32 = ctypes.windll.user32

# Win32 窗口扩展样式与防截屏常量
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

WDA_NONE = 0x00000000
WDA_MONITOR = 0x00000001
WDA_EXCLUDEFROMCAPTURE = 0x00000011  # Windows 10 2004+ 原生截屏隐身

DWMWA_EXTENDED_FRAME_BOUNDS = 9
GA_ROOT = 2
GA_ROOTOWNER = 3
MONITOR_DEFAULTTONEAREST = 2
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ('cbSize', wintypes.DWORD),
        ('rcMonitor', wintypes.RECT),
        ('rcWork', wintypes.RECT),
        ('dwFlags', wintypes.DWORD),
    ]


try:
    dwmapi = getattr(ctypes.windll, 'dwmapi', None)
except Exception:
    dwmapi = None


def _configure_win32_prototypes():
    """配置 Win64 安全的 ctypes 原型，避免 64 位句柄截断"""
    try:
        user32.IsWindow.argtypes = [wintypes.HWND]
        user32.IsWindow.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.IsZoomed.argtypes = [wintypes.HWND]
        user32.IsZoomed.restype = wintypes.BOOL
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
        user32.GetMonitorInfoW.restype = wintypes.BOOL
        user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        user32.GetSystemMetrics.restype = ctypes.c_int
        if dwmapi is not None:
            dwmapi.DwmGetWindowAttribute.argtypes = [
                wintypes.HWND,
                wintypes.DWORD,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
    except Exception:
        pass


_configure_win32_prototypes()

# 线程局部 mss 实例，避免跨线程 GDI 冲突
_tls = threading.local()


def _get_mss():
    if not hasattr(_tls, 'mss'):
        mss_cls = getattr(_mss_mod, 'MSS', _mss_mod.mss)
        _tls.mss = mss_cls()
    return _tls.mss


_IGNORED_WINDOW_TITLES = {
    'Program Manager',
    'Windows 输入体验',
    'Windows Input Experience',
    'Microsoft Text Input Application',
    'Settings',
    'Foxo',
}


def enum_visible_windows():
    windows = []

    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.IsIconic(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title or title in _IGNORED_WINDOW_TITLES:
            return True
        # 过滤极小的不可见/辅助工具窗口
        _x, _y, w, h = get_window_rect(hwnd)
        if w < 160 or h < 100:
            return True
        windows.append((hwnd, title))
        return True

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(WNDENUMPROC(callback), 0)
    return windows


def _hwnd_to_int(hwnd):
    if isinstance(hwnd, ctypes.c_void_p):
        return int(hwnd.value or 0)
    return int(hwnd or 0)


def is_window_valid(hwnd):
    """检查目标窗口是否仍存在且未最小化"""
    hwnd_int = _hwnd_to_int(hwnd)
    if not hwnd_int:
        return False
    try:
        hwnd_arg = wintypes.HWND(hwnd_int)
        if not user32.IsWindow(hwnd_arg):
            return False
        if user32.IsIconic(hwnd_arg):
            return False
        return True
    except Exception:
        return False


def is_window_foreground(hwnd):
    """检查目标窗口（或其拥有的子/弹窗所属根窗口）当前是否位于前台"""
    if not hwnd or not is_window_valid(hwnd):
        return False
    try:
        fg = user32.GetForegroundWindow()
        if not fg:
            return False
        target = _hwnd_to_int(hwnd)
        fg_int = _hwnd_to_int(fg)
        if fg_int == target:
            return True
        fg_hwnd = wintypes.HWND(fg_int)
        root = _hwnd_to_int(user32.GetAncestor(fg_hwnd, GA_ROOT))
        if root == target:
            return True
        root_owner = _hwnd_to_int(user32.GetAncestor(fg_hwnd, GA_ROOTOWNER))
        return root_owner == target
    except Exception:
        return False


def get_window_rect(hwnd):
    """获取窗口可见矩形 (x, y, w, h)，优先采用 DWM 可见边界并裁剪溢出隐形边框"""
    hwnd_int = _hwnd_to_int(hwnd)
    if not hwnd_int:
        return (0, 0, 0, 0)
    hwnd_arg = wintypes.HWND(hwnd_int)
    rect = wintypes.RECT()
    got_bounds = False

    if dwmapi is not None:
        try:
            hr = dwmapi.DwmGetWindowAttribute(
                hwnd_arg,
                DWMWA_EXTENDED_FRAME_BOUNDS,
                ctypes.byref(rect),
                ctypes.sizeof(rect),
            )
            if hr == 0 and rect.right > rect.left and rect.bottom > rect.top:
                got_bounds = True
        except Exception:
            got_bounds = False

    if not got_bounds:
        try:
            user32.GetWindowRect(hwnd_arg, ctypes.byref(rect))
        except Exception:
            return (0, 0, 0, 0)

    left, top, right, bottom = int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
    if right <= left or bottom <= top:
        return (left, top, max(0, right - left), max(0, bottom - top))

    clamped_to_monitor = False
    try:
        hmon = user32.MonitorFromWindow(hwnd_arg, MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                ml = int(mi.rcMonitor.left)
                mt = int(mi.rcMonitor.top)
                mr = int(mi.rcMonitor.right)
                mb = int(mi.rcMonitor.bottom)
                mw = max(0, mr - ml)
                mh = max(0, mb - mt)
                ix = max(0, min(right, mr) - max(left, ml))
                iy = max(0, min(bottom, mb) - max(top, mt))
                is_zoomed = bool(user32.IsZoomed(hwnd_arg))
                covers_monitor = (
                    mw > 0 and mh > 0
                    and (ix * iy) >= 0.95 * mw * mh
                    and (ml - left) <= 16
                    and (mt - top) <= 16
                    and (right - mr) <= 16
                    and (bottom - mb) <= 16
                )
                if is_zoomed or covers_monitor:
                    left = max(ml, left)
                    top = max(mt, top)
                    right = min(mr, right)
                    bottom = min(mb, bottom)
                    clamped_to_monitor = True
    except Exception:
        pass

    if not clamped_to_monitor:
        try:
            vx = int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN))
            vy = int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
            vw = int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
            vh = int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
            if vw > 0 and vh > 0:
                left = max(vx, left)
                top = max(vy, top)
                right = min(vx + vw, right)
                bottom = min(vy + vh, bottom)
        except Exception:
            pass

    return (left, top, max(0, right - left), max(0, bottom - top))


def capture_fullscreen():
    sct = _get_mss()
    monitor = sct.monitors[1]
    shot = sct.grab(monitor)
    arr = np.frombuffer(shot.bgra, dtype=np.uint8)
    arr = arr.reshape(shot.height, shot.width, 4)
    rgb = arr[:, :, :3][:, :, ::-1]
    return np.ascontiguousarray(rgb)


def capture_region(x, y, w, h):
    sct = _get_mss()
    region = {'left': int(x), 'top': int(y), 'width': int(w), 'height': int(h)}
    shot = sct.grab(region)
    arr = np.frombuffer(shot.bgra, dtype=np.uint8)
    arr = arr.reshape(shot.height, shot.width, 4)
    rgb = arr[:, :, :3][:, :, ::-1]
    return np.ascontiguousarray(rgb)


def frame_hash(img):
    """降采样灰度图（64x64 区域均值），完整覆盖底边与右侧边缘且消除细字抽样混叠"""
    if img is None or getattr(img, 'size', 0) == 0:
        return np.zeros((1, 1), dtype=np.uint8)
    h, w = img.shape[:2]
    if h <= 0 or w <= 0:
        return np.zeros((1, 1), dtype=np.uint8)
    try:
        import cv2
        src = img if img.dtype == np.uint8 else img.astype(np.uint8)
        if src.ndim >= 3 and src.shape[2] >= 3:
            small = cv2.resize(src[:, :, :3], (64, 64), interpolation=cv2.INTER_AREA)
            return cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
        if src.ndim == 2:
            return cv2.resize(src, (64, 64), interpolation=cv2.INTER_AREA)
    except Exception:
        pass
    ys = np.linspace(0, h - 1, min(64, h), dtype=int)
    xs = np.linspace(0, w - 1, min(64, w), dtype=int)
    sub = img[np.ix_(ys, xs)]
    if sub.ndim >= 3:
        return sub[:, :, :3].mean(axis=2).astype(np.uint8)
    return sub.astype(np.uint8)


def frame_hash_distance(h1, h2):
    """计算两帧的平均像素差异（MAD），返回差异值"""
    if h1.shape != h2.shape:
        return 9999
    return int(np.abs(h1.astype(np.int16) - h2.astype(np.int16)).mean())


def frame_hash_local_distance(h1, h2):
    """计算两帧 64x64 哈希图在 8x8 局部网格上的最大块 MAD，捕捉白底卡片局部文字变化"""
    if h1.shape != h2.shape:
        return 9999
    diff = np.abs(h1.astype(np.int16) - h2.astype(np.int16))
    h, w = diff.shape[:2]
    if h < 8 or w < 8:
        return int(diff.mean())
    gh, gw = h // 8, w // 8
    cropped = diff[:gh * 8, :gw * 8]
    block_mads = cropped.reshape(8, gh, 8, gw).mean(axis=(1, 3))
    return int(round(float(block_mads.max())))


def set_exclude_from_capture(widget, enabled=True):
    """设置窗口防自捕获（WDA_EXCLUDEFROMCAPTURE）

    开启后，系统截屏（DXGI / GDI / mss）将自动忽略本覆盖层窗口，
    用户肉眼可见译文，而 OCR 永远只看到底层干净的原文画面。
    """
    try:
        hwnd = int(widget.winId())
        affinity = WDA_EXCLUDEFROMCAPTURE if enabled else WDA_NONE
        ok = bool(user32.SetWindowDisplayAffinity(wintypes.HWND(hwnd), wintypes.DWORD(affinity)))
        if not ok and enabled:
            # 旧版 Win10 (<2004) 回退到 WDA_MONITOR
            ok = bool(user32.SetWindowDisplayAffinity(wintypes.HWND(hwnd), wintypes.DWORD(WDA_MONITOR)))
        return ok
    except Exception as e:
        print(f'[capture] SetWindowDisplayAffinity 失败: {e}')
        return False


def make_click_through(widget, exclude_from_capture=True):
    """配置窗口为鼠标穿透 + 不抢焦点 + 防截屏自捕获"""
    hwnd = int(widget.winId())
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    new_style = (
        style
        | WS_EX_LAYERED
        | WS_EX_TRANSPARENT
        | WS_EX_TOOLWINDOW
        | WS_EX_NOACTIVATE
    )
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
    if exclude_from_capture:
        set_exclude_from_capture(widget, True)
