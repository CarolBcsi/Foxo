"""屏幕截图与窗口枚举（Windows）

内置防自捕获（WDA_EXCLUDEFROMCAPTURE）与无焦点鼠标穿透（WS_EX_TRANSPARENT | WS_EX_NOACTIVATE），
确保外部覆盖层既不会抢占游戏焦点、也不会被截屏二次捕获导致闪烁死循环。
"""

import ctypes
import os
import subprocess
import sys
import threading
from ctypes import wintypes
import numpy as np
import mss as _mss_mod

user32 = ctypes.windll.user32
try:
    _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
except Exception:
    _kernel32 = None

try:
    _advapi32 = ctypes.WinDLL('advapi32', use_last_error=True)
    _advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    _advapi32.OpenProcessToken.restype = wintypes.BOOL
    _advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _advapi32.GetTokenInformation.restype = wintypes.BOOL
except Exception:
    _advapi32 = None

try:
    _shell32 = ctypes.WinDLL('shell32', use_last_error=True)
    _shell32.ShellExecuteW.argtypes = [
        wintypes.HWND,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        ctypes.c_int,
    ]
    _shell32.ShellExecuteW.restype = wintypes.HINSTANCE
except Exception:
    _shell32 = None

# Win32 窗口扩展样式与防截屏常量
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_NOACTIVATE = 0x08000000

HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SWP_NOOWNERZORDER = 0x0200

WDA_NONE = 0x00000000
WDA_MONITOR = 0x00000001
WDA_EXCLUDEFROMCAPTURE = 0x00000011  # Windows 10 2004+ 原生截屏隐身

DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
GA_ROOT = 2
GA_ROOTOWNER = 3
GW_HWNDPREV = 3
GW_OWNER = 4
MONITOR_DEFAULTTONEAREST = 2
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION_CLASS = 20
ERROR_ACCESS_DENIED = 5

_NON_BLOCKING_FG_CLASSES = frozenset({
    'IME',
    'MSCTFIME UI',
    'CiceroUIWndFrame',
    'CiceroUIWndFrame-IME',
    'Shell_TrayWnd',
    'Shell_SecondaryTrayWnd',
    'NotifyIconOverflowWindow',
    'TaskListThumbnailWnd',
    'tooltips_class32',
})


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
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.IsZoomed.argtypes = [wintypes.HWND]
        user32.IsZoomed.restype = wintypes.BOOL
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongW.restype = ctypes.c_long
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        user32.SetWindowLongW.restype = ctypes.c_long
        user32.IsChild.argtypes = [wintypes.HWND, wintypes.HWND]
        user32.IsChild.restype = wintypes.BOOL
        user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
        user32.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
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
    sct = getattr(_tls, 'mss', None)
    if sct is None:
        mss_cls = getattr(_mss_mod, 'MSS', _mss_mod.mss)
        sct = mss_cls()
        _tls.mss = sct
    return sct


def close_thread_mss():
    """关闭并清理当前线程持有的 mss 实例，避免短命工作线程永久泄漏 Win32 GDI/DIB 句柄"""
    sct = getattr(_tls, 'mss', None)
    if sct is not None:
        _tls.mss = None
        try:
            close_fn = getattr(sct, 'close', None)
            if callable(close_fn):
                close_fn()
        except Exception:
            pass


_IGNORED_WINDOW_TITLES = {
    'Program Manager',
    'Windows 输入体验',
    'Windows Input Experience',
    'Microsoft Text Input Application',
    'Settings',
    'Foxo',
}


def _hwnd_to_int(hwnd):
    if isinstance(hwnd, ctypes.c_void_p):
        return int(hwnd.value or 0)
    return int(hwnd or 0)


def _get_window_pid(hwnd_int: int) -> int:
    if not hwnd_int:
        return 0
    fn = getattr(user32, 'GetWindowThreadProcessId', None)
    if fn is None:
        return 0
    try:
        pid = wintypes.DWORD(0)
        fn(wintypes.HWND(hwnd_int), ctypes.byref(pid))
        return int(pid.value or 0)
    except Exception:
        return 0


def _get_window_title(hwnd_int: int) -> str:
    if not hwnd_int:
        return ''
    len_fn = getattr(user32, 'GetWindowTextLengthW', None)
    txt_fn = getattr(user32, 'GetWindowTextW', None)
    if len_fn is None or txt_fn is None:
        return ''
    try:
        hwnd_arg = wintypes.HWND(hwnd_int)
        length = int(len_fn(hwnd_arg) or 0)
        if length <= 0:
            return ''
        buf = ctypes.create_unicode_buffer(length + 1)
        txt_fn(hwnd_arg, buf, length + 1)
        return buf.value.strip()
    except Exception:
        return ''


def _get_window_class(hwnd_int: int) -> str:
    if not hwnd_int:
        return ''
    fn = getattr(user32, 'GetClassNameW', None)
    if fn is None:
        return ''
    try:
        buf = ctypes.create_unicode_buffer(256)
        n = int(fn(wintypes.HWND(hwnd_int), buf, 256) or 0)
        return buf.value[:n] if n > 0 else ''
    except Exception:
        return ''


def _is_window_cloaked(hwnd_int: int) -> bool:
    if not hwnd_int or dwmapi is None:
        return False
    fn = getattr(dwmapi, 'DwmGetWindowAttribute', None)
    if fn is None:
        return False
    try:
        cloaked = wintypes.DWORD(0)
        hr = fn(
            wintypes.HWND(hwnd_int),
            DWMWA_CLOAKED,
            ctypes.byref(cloaked),
            ctypes.sizeof(cloaked),
        )
        return hr == 0 and bool(cloaked.value)
    except Exception:
        return False


def _is_non_blocking_system_or_overlay_window(hwnd_int: int) -> bool:
    """判断前景窗口是否为不可见、隐身、鼠标穿透/无焦点浮层、IME 候选框或系统托盘等非遮挡窗口"""
    if not hwnd_int:
        return False
    vis_fn = getattr(user32, 'IsWindowVisible', None)
    if vis_fn is not None:
        try:
            if not vis_fn(wintypes.HWND(hwnd_int)):
                return True
        except Exception:
            pass
    if _is_window_cloaked(hwnd_int):
        return True
    cls_name = _get_window_class(hwnd_int)
    if cls_name and cls_name in _NON_BLOCKING_FG_CLASSES:
        return True
    ex_fn = getattr(user32, 'GetWindowLongW', None)
    if ex_fn is not None:
        try:
            ex_style = int(ex_fn(wintypes.HWND(hwnd_int), GWL_EXSTYLE) or 0)
            if ex_style & (WS_EX_TRANSPARENT | WS_EX_NOACTIVATE):
                return True
            if (ex_style & WS_EX_TOOLWINDOW) and not (ex_style & WS_EX_APPWINDOW):
                return True
        except Exception:
            pass
    rect_fn = getattr(user32, 'GetWindowRect', None)
    if rect_fn is not None:
        try:
            rect = wintypes.RECT()
            if rect_fn(wintypes.HWND(hwnd_int), ctypes.byref(rect)):
                w = int(rect.right) - int(rect.left)
                h = int(rect.bottom) - int(rect.top)
                if w < 40 or h < 40:
                    return True
        except Exception:
            pass
    return False


def _is_window_unoccluded_by_others(target_int: int, allow_pids=None) -> bool:
    """沿 Z 序向上检查 target_int 是否未被其他应用的正常可见窗口明显遮挡"""
    get_win_fn = getattr(user32, 'GetWindow', None)
    if get_win_fn is None or not target_int:
        return False
    tx, ty, tw, th = get_window_rect(target_int)
    target_area = tw * th
    if tw <= 0 or th <= 0 or target_area <= 0:
        return False

    tx2, ty2 = tx + tw, ty + th
    vis_fn = getattr(user32, 'IsWindowVisible', None)
    iconic_fn = getattr(user32, 'IsIconic', None)
    allowed = {int(p) for p in (allow_pids or ()) if p}
    target_pid = _get_window_pid(target_int)
    if target_pid:
        allowed.add(target_pid)

    cur = target_int
    for _ in range(256):
        try:
            prev = get_win_fn(wintypes.HWND(cur), GW_HWNDPREV)
        except Exception:
            return False
        prev_int = _hwnd_to_int(prev)
        if not prev_int or prev_int == cur:
            break
        cur = prev_int
        if vis_fn is not None:
            try:
                if not vis_fn(wintypes.HWND(cur)):
                    continue
            except Exception:
                continue
        if iconic_fn is not None:
            try:
                if iconic_fn(wintypes.HWND(cur)):
                    continue
            except Exception:
                continue
        if _is_non_blocking_system_or_overlay_window(cur):
            continue
        cur_pid = _get_window_pid(cur)
        if cur_pid and cur_pid in allowed:
            continue
        cx, cy, cw, ch = get_window_rect(cur)
        if cw <= 0 or ch <= 0:
            continue
        ix = max(0, min(tx2, cx + cw) - max(tx, cx))
        iy = max(0, min(ty2, cy + ch) - max(ty, cy))
        if ix * iy >= 0.15 * target_area:
            return False
    return True


def enum_visible_windows():
    windows = []
    own_pid = os.getpid()
    ex_fn = getattr(user32, 'GetWindowLongW', None)

    def callback(hwnd, _):
        hwnd_int = _hwnd_to_int(hwnd)
        if not hwnd_int:
            return True
        if not user32.IsWindowVisible(wintypes.HWND(hwnd_int)):
            return True
        if user32.IsIconic(wintypes.HWND(hwnd_int)):
            return True
        if _get_window_pid(hwnd_int) == own_pid:
            return True
        if _is_window_cloaked(hwnd_int):
            return True
        if ex_fn is not None:
            try:
                ex_style = int(ex_fn(wintypes.HWND(hwnd_int), GWL_EXSTYLE) or 0)
                if (ex_style & WS_EX_TOOLWINDOW) and not (ex_style & WS_EX_APPWINDOW):
                    return True
            except Exception:
                pass
        length = user32.GetWindowTextLengthW(wintypes.HWND(hwnd_int))
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(wintypes.HWND(hwnd_int), buf, length + 1)
        title = buf.value.strip()
        if not title or title in _IGNORED_WINDOW_TITLES:
            return True
        # 过滤极小的不可见/辅助工具窗口
        _x, _y, w, h = get_window_rect(hwnd_int)
        if w < 160 or h < 100:
            return True
        windows.append((hwnd_int, title))
        return True

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(WNDENUMPROC(callback), 0)
    return windows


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
    """检查目标窗口（含同进程渲染/子窗、所属弹窗、IME/非遮挡系统浮层与无遮挡场景）是否位于前台"""
    if not hwnd or not is_window_valid(hwnd):
        return False
    try:
        target = _hwnd_to_int(hwnd)
        fg = user32.GetForegroundWindow()
        fg_int = _hwnd_to_int(fg) if fg else 0
        if fg_int == target:
            return True

        target_pid = _get_window_pid(target)
        own_pid = os.getpid()

        if fg_int:
            fg_hwnd = wintypes.HWND(fg_int)
            target_hwnd = wintypes.HWND(target)

            get_anc = getattr(user32, 'GetAncestor', None)
            if get_anc is not None:
                root = _hwnd_to_int(get_anc(fg_hwnd, GA_ROOT))
                if root == target:
                    return True
                root_owner = _hwnd_to_int(get_anc(fg_hwnd, GA_ROOTOWNER))
                if root_owner == target:
                    return True

            # 仅在真实 GetWindow 可用时检查目标窗口的拥有者（避免误用不区分参数的 GetAncestor mock）
            get_win = getattr(user32, 'GetWindow', None)
            if get_win is not None:
                target_owner = _hwnd_to_int(get_win(target_hwnd, GW_OWNER))
                if target_owner:
                    if target_owner == fg_int:
                        return True
                    fg_owner = _hwnd_to_int(get_win(fg_hwnd, GW_OWNER))
                    if fg_owner and fg_owner == target_owner:
                        return True

            is_child = getattr(user32, 'IsChild', None)
            if is_child is not None:
                if is_child(fg_hwnd, target_hwnd) or is_child(target_hwnd, fg_hwnd):
                    return True

            fg_pid = _get_window_pid(fg_int)
            if target_pid and fg_pid and fg_pid == target_pid:
                f_title = _get_window_title(fg_int)
                t_title = _get_window_title(target)
                if not f_title or (t_title and f_title == t_title):
                    return True
                if _is_non_blocking_system_or_overlay_window(fg_int):
                    return True
                if _is_window_unoccluded_by_others(target, allow_pids={own_pid}):
                    return True
                tx, ty, tw, th = get_window_rect(target)
                fx, fy, fw, fh = get_window_rect(fg_int)
                if (
                    tw > 0 and th > 0 and fw > 0 and fh > 0
                    and abs(tx - fx) <= 24 and abs(ty - fy) <= 24
                    and abs(tw - fw) <= 48 and abs(th - fh) <= 48
                ):
                    return True

            is_own_fg = bool(fg_pid and fg_pid == own_pid)
            if is_own_fg or _is_non_blocking_system_or_overlay_window(fg_int):
                allow = {target_pid} if is_own_fg else {target_pid, own_pid}
                return _is_window_unoccluded_by_others(target, allow_pids=allow)
            return False

        # GetForegroundWindow() 在独占全屏切换、UIPI 或安全焦点过渡瞬间可能返回 0，按 Z 序无遮挡兜底
        if getattr(user32, 'GetWindow', None) is not None:
            return _is_window_unoccluded_by_others(target, allow_pids={target_pid, own_pid})
        return False
    except Exception:
        return False


def is_process_elevated() -> bool:
    """检查当前 Foxo 进程是否以管理员权限运行"""
    try:
        if _shell32 is None:
            return False
        return bool(_shell32.IsUserAnAdmin())
    except Exception:
        return False


def is_window_process_elevated(hwnd) -> bool:
    """检查目标窗口所属进程是否以管理员（高完整性）权限运行"""
    hwnd_int = _hwnd_to_int(hwnd)
    pid = _get_window_pid(hwnd_int)
    if not pid:
        return False
    if pid == os.getpid():
        return is_process_elevated()
    if _kernel32 is None or _advapi32 is None:
        return False

    hproc = None
    htok = None
    try:
        ctypes.set_last_error(0)
        hproc = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, wintypes.DWORD(pid))
        if not hproc:
            err = int(ctypes.get_last_error() or 0)
            return err == ERROR_ACCESS_DENIED

        tok = wintypes.HANDLE()
        ctypes.set_last_error(0)
        if not _advapi32.OpenProcessToken(hproc, TOKEN_QUERY, ctypes.byref(tok)):
            err = int(ctypes.get_last_error() or 0)
            return err == ERROR_ACCESS_DENIED
        htok = tok

        elev = wintypes.DWORD(0)
        ret_len = wintypes.DWORD(0)
        ok = _advapi32.GetTokenInformation(
            htok,
            TOKEN_ELEVATION_CLASS,
            ctypes.byref(elev),
            ctypes.sizeof(elev),
            ctypes.byref(ret_len),
        )
        return bool(ok and elev.value != 0)
    except Exception:
        return False
    finally:
        try:
            if htok:
                _kernel32.CloseHandle(htok)
        except Exception:
            pass
        try:
            if hproc:
                _kernel32.CloseHandle(hproc)
        except Exception:
            pass


def relaunch_as_admin(extra_args=None) -> bool:
    """请求 UAC 提权以管理员身份重启 Foxo"""
    try:
        if _shell32 is None:
            return False
        exe = sys.executable
        tail_args = list(sys.argv[1:])
        if extra_args:
            for item in extra_args:
                arg_s = str(item)
                if arg_s and arg_s not in tail_args:
                    tail_args.append(arg_s)
        if getattr(sys, 'frozen', False):
            params = subprocess.list2cmdline(tail_args)
        else:
            params = subprocess.list2cmdline(['-m', 'foxo'] + tail_args)
        cwd = os.getcwd()
        ret = _shell32.ShellExecuteW(None, 'runas', exe, params, cwd, 1)
        return int(ret or 0) > 32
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
    set_exclude_from_capture(widget, bool(exclude_from_capture))


def configure_non_activating_popup(widget, exclude_from_capture=True):
    """配置浮动通知弹窗为不抢焦点、不在任务栏占位，且防截屏自捕获（允许鼠标悬停与点击）"""
    try:
        hwnd = int(widget.winId())
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        new_style = style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
    except Exception:
        pass
    if exclude_from_capture:
        set_exclude_from_capture(widget, True)


def raise_window_topmost(widget) -> bool:
    """将浮窗通过 Win32 SetWindowPos 强制提升至 HWND_TOPMOST 最顶层且不抢占焦点"""
    try:
        hwnd = int(widget.winId())
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if not (style & WS_EX_TOPMOST):
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_TOPMOST)
        flags = (
            SWP_NOMOVE
            | SWP_NOSIZE
            | SWP_NOACTIVATE
            | SWP_NOOWNERZORDER
            | SWP_FRAMECHANGED
            | SWP_SHOWWINDOW
        )
        return bool(
            user32.SetWindowPos(
                wintypes.HWND(hwnd),
                wintypes.HWND(HWND_TOPMOST),
                0,
                0,
                0,
                0,
                flags,
            )
        )
    except Exception:
        return False
