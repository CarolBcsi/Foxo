"""屏幕截图与窗口枚举（Windows）

内置防自捕获（WDA_EXCLUDEFROMCAPTURE）与无焦点鼠标穿透（WS_EX_TRANSPARENT | WS_EX_NOACTIVATE），
确保外部覆盖层既不会抢占游戏焦点、也不会被截屏二次捕获导致闪烁死循环。
"""

import ctypes
import threading
from ctypes import wintypes
import numpy as np
from mss import mss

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

# 线程局部 mss 实例，避免跨线程 GDI 冲突
_tls = threading.local()


def _get_mss():
    if not hasattr(_tls, 'mss'):
        _tls.mss = mss()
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


def is_window_valid(hwnd):
    """检查目标窗口是否仍存在且未最小化"""
    if not hwnd:
        return False
    try:
        if not user32.IsWindow(hwnd):
            return False
        if user32.IsIconic(hwnd):
            return False
        return True
    except Exception:
        return False


def get_window_rect(hwnd):
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)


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
    """降采样灰度图，用于帧间比较"""
    h, w = img.shape[:2]
    sh, sw = max(1, h // 64), max(1, w // 64)
    small = img[::sh, ::sw, :3].mean(axis=2)
    return small[:64, :64].astype(np.uint8)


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
