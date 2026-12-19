"""Windows Graphics Capture (WGC) 窗口级独立抓取模块

用于开启「允许录屏（演示模式）」关闭覆盖层 WDA_EXCLUDEFROMCAPTURE 时，
仅抓取目标游戏窗口本体，从而在被 OBS 显示器采集录制时保持自动翻译零自捕获、零闪烁。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import threading
import time
import numpy as np

from foxo.capture import get_window_rect

try:
    import cv2
    _HAS_CV2 = True
except ImportError:
    cv2 = None
    _HAS_CV2 = False

try:
    from windows_capture import WindowsCapture
    _WGC_AVAILABLE = True
except ImportError:
    WindowsCapture = None
    _WGC_AVAILABLE = False

user32 = ctypes.windll.user32
try:
    dwmapi = getattr(ctypes.windll, 'dwmapi', None)
except Exception:
    dwmapi = None

DWMWA_EXTENDED_FRAME_BOUNDS = 9
GA_ROOT = 2
SM_CXSCREEN = 0
SM_CYSCREEN = 1

try:
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
except Exception:
    pass


def is_available() -> bool:
    return bool(_WGC_AVAILABLE)


def _hwnd_int(hwnd) -> int:
    if isinstance(hwnd, ctypes.c_void_p):
        return int(hwnd.value or 0)
    return int(hwnd or 0)


def _is_real_visible_window(hwnd_val: int) -> bool:
    if hwnd_val <= 0:
        return False
    try:
        hw = wintypes.HWND(hwnd_val)
        return bool(user32.IsWindow(hw)) and not bool(user32.IsIconic(hw))
    except Exception:
        return False


def _get_raw_rects(hwnd_val: int):
    """返回 [(left, top, width, height), ...]，依次包含 DWM 可见矩形与 GetWindowRect"""
    hw = wintypes.HWND(hwnd_val)
    rects = []
    if dwmapi is not None:
        r_dwm = wintypes.RECT()
        try:
            hr = dwmapi.DwmGetWindowAttribute(
                hw, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r_dwm), ctypes.sizeof(r_dwm)
            )
            if hr == 0 and r_dwm.right > r_dwm.left and r_dwm.bottom > r_dwm.top:
                rects.append((int(r_dwm.left), int(r_dwm.top), int(r_dwm.right - r_dwm.left), int(r_dwm.bottom - r_dwm.top)))
        except Exception:
            pass
    r_win = wintypes.RECT()
    try:
        if user32.GetWindowRect(hw, ctypes.byref(r_win)) and r_win.right > r_win.left and r_win.bottom > r_win.top:
            rects.append((int(r_win.left), int(r_win.top), int(r_win.right - r_win.left), int(r_win.bottom - r_win.top)))
    except Exception:
        pass
    return rects


def _bgra_to_rgb(bgra: np.ndarray) -> np.ndarray:
    channels = bgra.shape[2] if bgra.ndim == 3 else 0
    if _HAS_CV2 and cv2 is not None:
        if channels == 3:
            return cv2.cvtColor(bgra, cv2.COLOR_BGR2RGB)
        return cv2.cvtColor(bgra, cv2.COLOR_BGRA2RGB)
    if channels == 3:
        return np.ascontiguousarray(bgra[:, :, ::-1])
    return np.ascontiguousarray(bgra[:, :, 2::-1])


def _align_frame_to_rect(rgb: np.ndarray, hwnd_val: int, target_rect):
    """将 WGC 窗口帧对齐并裁剪到 target_rect (tx, ty, tw, th)"""
    if target_rect is None or rgb is None:
        return rgb
    tx, ty, tw, th = [int(v) for v in target_rect]
    if tw <= 0 or th <= 0:
        return None
    fh, fw = rgb.shape[:2]
    if fw == tw and fh == th:
        return rgb
    if fw < tw or fh < th:
        return None

    raw_rects = _get_raw_rects(hwnd_val)
    for bl, bt, bw, bh in raw_rects:
        if bw == fw and bh == fh:
            ox = tx - bl
            oy = ty - bt
            if 0 <= ox and 0 <= oy and (ox + tw) <= fw and (oy + th) <= fh:
                return np.ascontiguousarray(rgb[oy:oy + th, ox:ox + tw])

    for bl, bt, _bw, _bh in raw_rects:
        ox = tx - bl
        oy = ty - bt
        if 0 <= ox and 0 <= oy and (ox + tw) <= fw and (oy + th) <= fh:
            return np.ascontiguousarray(rgb[oy:oy + th, ox:ox + tw])

    return np.ascontiguousarray(rgb[:th, :tw])


class _WgcWindowSession:
    """单个目标 HWND 的 WGC 后台采集会话"""

    def __init__(self, hwnd: int):
        self.hwnd = int(hwnd)
        self._lock = threading.Lock()
        self._first_frame_event = threading.Event()
        self._latest_bgra = None
        self._seq = 0
        self._last_consumed_seq = 0
        self._closed = False
        self._control = None
        self._capture = None

    def start(self, timeout_sec: float = 1.2) -> bool:
        if not _WGC_AVAILABLE or WindowsCapture is None:
            return False

        cap = None
        try:
            cap = WindowsCapture(
                cursor_capture=False,
                draw_border=False,
                minimum_update_interval=50,
                window_hwnd=self.hwnd,
            )
        except Exception:
            try:
                cap = WindowsCapture(
                    cursor_capture=False,
                    draw_border=False,
                    window_hwnd=self.hwnd,
                )
            except Exception:
                return False

        session = self

        @cap.event
        def on_frame_arrived(frame, _capture_control):
            buf = getattr(frame, 'frame_buffer', None)
            if buf is None or getattr(buf, 'size', 0) == 0:
                return
            if buf.ndim != 3 or buf.shape[2] < 3:
                return
            copied = buf.copy()
            with session._lock:
                session._latest_bgra = copied
                session._seq += 1
            session._first_frame_event.set()

        @cap.event
        def on_closed():
            with session._lock:
                session._closed = True
            session._first_frame_event.set()

        try:
            self._capture = cap
            self._control = cap.start_free_threaded()
        except Exception:
            self._closed = True
            self._control = None
            return False

        self._first_frame_event.wait(timeout=timeout_sec)
        with self._lock:
            if self._latest_bgra is not None and not self._closed:
                return True
        self.stop()
        return False

    def is_alive(self) -> bool:
        with self._lock:
            if self._closed:
                return False
        ctrl = self._control
        if ctrl is not None:
            try:
                if ctrl.is_finished():
                    return False
            except Exception:
                pass
        return True

    def read_frame(self, allow_unchanged: bool = True):
        with self._lock:
            if self._closed or self._latest_bgra is None:
                return 'fallback', None
            if allow_unchanged and self._seq == self._last_consumed_seq:
                return 'unchanged', None
            bgra = self._latest_bgra
            self._last_consumed_seq = self._seq
        try:
            rgb = _bgra_to_rgb(bgra)
        except Exception:
            return 'fallback', None
        return 'ok', rgb

    def stop(self):
        with self._lock:
            self._closed = True
            ctrl = self._control
            self._control = None
            self._capture = None
            self._latest_bgra = None
        if ctrl is not None:
            try:
                ctrl.stop()
            except Exception:
                pass


_session_lock = threading.Lock()
_session: _WgcWindowSession | None = None
_session_gen = 0
_cooldown_map: dict[int, float] = {}
_COOLDOWN_SEC = 3.0


def _get_or_start_session(hwnd_val: int) -> _WgcWindowSession | None:
    global _session, _session_gen
    if not _WGC_AVAILABLE or not _is_real_visible_window(hwnd_val):
        return None

    now = time.monotonic()
    with _session_lock:
        if now < _cooldown_map.get(hwnd_val, 0.0):
            return None
        if _session is not None and _session.hwnd == hwnd_val and _session.is_alive():
            return _session
        old = _session
        _session = None
        _session_gen += 1
        my_gen = _session_gen

    if old is not None:
        old.stop()

    sess = _WgcWindowSession(hwnd_val)
    if not sess.start(timeout_sec=1.2):
        with _session_lock:
            _cooldown_map[hwnd_val] = time.monotonic() + _COOLDOWN_SEC
        return None

    stale_to_stop = None
    with _session_lock:
        if _session_gen != my_gen:
            # 启动期间发生了停止或新会话切换，放弃挂载并在锁外停止本会话
            stale_to_stop = sess
        else:
            stale_to_stop = _session
            _session = sess
            _cooldown_map.pop(hwnd_val, None)
    if stale_to_stop is not None:
        stale_to_stop.stop()
        if stale_to_stop is sess:
            return None
    return sess


def release_wgc_capture():
    """停止并释放全局 WGC 捕获会话"""
    global _session, _session_gen
    with _session_lock:
        _session_gen += 1
        old = _session
        _session = None
    if old is not None:
        old.stop()


def capture_window_wgc_ex(hwnd, target_rect=None, allow_unchanged=True):
    """通过 WGC 捕获指定窗口画面，返回 ('ok', rgb) / ('unchanged', None) / ('fallback', None)"""
    hwnd_val = _hwnd_int(hwnd)
    if not _WGC_AVAILABLE or not _is_real_visible_window(hwnd_val):
        return 'fallback', None

    sess = _get_or_start_session(hwnd_val)
    if sess is None:
        return 'fallback', None

    st, rgb = sess.read_frame(allow_unchanged=allow_unchanged)
    if st == 'unchanged':
        return 'unchanged', None
    if st != 'ok' or rgb is None:
        return 'fallback', None

    aligned = _align_frame_to_rect(rgb, hwnd_val, target_rect)
    if aligned is None:
        return 'fallback', None
    return 'ok', aligned


def capture_window_wgc(hwnd, target_rect=None):
    """通过 WGC 捕获指定窗口当前 RGB 画面（失败返回 None）"""
    st, img = capture_window_wgc_ex(hwnd, target_rect=target_rect, allow_unchanged=False)
    return img if st == 'ok' else None


def _get_foreground_external_root() -> int:
    try:
        fg = user32.GetForegroundWindow()
        if not fg:
            return 0
        root = user32.GetAncestor(fg, GA_ROOT) or fg
        root_int = _hwnd_int(root)
        if not _is_real_visible_window(root_int):
            return 0
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(wintypes.HWND(root_int), ctypes.byref(pid))
        if int(pid.value) == os.getpid():
            return 0
        return root_int
    except Exception:
        return 0


def capture_fullscreen_wgc_ex(allow_unchanged=True):
    """若前台为覆盖主屏的外部窗口（无边框全屏游戏），通过 WGC 独立捕获"""
    if not _WGC_AVAILABLE:
        return 'fallback', None
    fg_hwnd = _get_foreground_external_root()
    if not fg_hwnd:
        return 'fallback', None
    try:
        sw = int(user32.GetSystemMetrics(SM_CXSCREEN))
        sh = int(user32.GetSystemMetrics(SM_CYSCREEN))
    except Exception:
        return 'fallback', None
    if sw <= 0 or sh <= 0:
        return 'fallback', None
    wx, wy, ww, wh = get_window_rect(fg_hwnd)
    if abs(wx) <= 4 and abs(wy) <= 4 and abs(ww - sw) <= 8 and abs(wh - sh) <= 8:
        return capture_window_wgc_ex(fg_hwnd, (0, 0, sw, sh), allow_unchanged=allow_unchanged)
    return 'fallback', None


def capture_fullscreen_wgc():
    st, img = capture_fullscreen_wgc_ex(allow_unchanged=False)
    return img if st == 'ok' else None


def capture_region_wgc_ex(rx, ry, rw, rh, allow_unchanged=True):
    """若指定区域完全落在前台外部窗口内，通过 WGC 抓整窗后切片返回"""
    if not _WGC_AVAILABLE:
        return 'fallback', None
    rx, ry, rw, rh = int(rx), int(ry), int(rw), int(rh)
    if rw <= 0 or rh <= 0:
        return 'fallback', None
    fg_hwnd = _get_foreground_external_root()
    if not fg_hwnd:
        return 'fallback', None
    wx, wy, ww, wh = get_window_rect(fg_hwnd)
    if ww <= 0 or wh <= 0:
        return 'fallback', None
    if rx < wx or ry < wy or (rx + rw) > (wx + ww) or (ry + rh) > (wy + wh):
        return 'fallback', None

    st, img = capture_window_wgc_ex(fg_hwnd, (wx, wy, ww, wh), allow_unchanged=allow_unchanged)
    if st == 'unchanged':
        return 'unchanged', None
    if st != 'ok' or img is None:
        return 'fallback', None
    ox = rx - wx
    oy = ry - wy
    if oy + rh > img.shape[0] or ox + rw > img.shape[1]:
        return 'fallback', None
    return 'ok', np.ascontiguousarray(img[oy:oy + rh, ox:ox + rw])


def capture_region_wgc(rx, ry, rw, rh):
    st, img = capture_region_wgc_ex(rx, ry, rw, rh, allow_unchanged=False)
    return img if st == 'ok' else None
