"""Windows 全局系统级热键管理器（基于 RegisterHotKey）

即使游戏处于前台焦点（无边框窗口化 / 窗口化），按下热键依然可立即响应：
  - F6: 全局开始 / 停止翻译
  - F7: 全局一键显示 / 隐藏覆盖层（战斗跑图瞬间隐身，开菜单瞬间恢复）
  - F8: 立即强制刷新当前画面翻译
"""

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

user32 = ctypes.windll.user32

WM_HOTKEY = 0x0312
MOD_NOREPEAT = 0x4000

# Virtual-Key Codes
VK_F6 = 0x75
VK_F7 = 0x76
VK_F8 = 0x77

HOTKEY_ID_TOGGLE_TRANSLATE = 9001
HOTKEY_ID_TOGGLE_OVERLAY = 9002
HOTKEY_ID_FORCE_REFRESH = 9003


class _Win32MSG(ctypes.Structure):
    _fields_ = [
        ('hwnd', wintypes.HWND),
        ('message', wintypes.UINT),
        ('wParam', wintypes.WPARAM),
        ('lParam', wintypes.LPARAM),
        ('time', wintypes.DWORD),
        ('pt', wintypes.POINT),
    ]


class GlobalHotkeyManager(QObject):
    """管理全局热键注册与 Qt 信号分发"""

    toggle_translate = Signal()
    toggle_overlay = Signal()
    force_refresh = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._registered_ids = []
        self._filter = None
        self._installed = False

    def register_defaults(self, app):
        """注册默认全局热键 F6 / F7 / F8"""
        if self._installed:
            return
        self._filter = _NativeHotkeyFilter(self._on_hotkey_id)
        app.installNativeEventFilter(self._filter)
        self._installed = True

        bindings = [
            (HOTKEY_ID_TOGGLE_TRANSLATE, MOD_NOREPEAT, VK_F6, 'F6'),
            (HOTKEY_ID_TOGGLE_OVERLAY, MOD_NOREPEAT, VK_F7, 'F7'),
            (HOTKEY_ID_FORCE_REFRESH, MOD_NOREPEAT, VK_F8, 'F8'),
        ]
        for hk_id, mod, vk, name in bindings:
            ok = bool(user32.RegisterHotKey(None, hk_id, mod, vk))
            if ok:
                self._registered_ids.append(hk_id)
            else:
                print(f'[Hotkey] 注册全局热键 {name} 失败（可能已被其他程序占用）')

    def unregister_all(self, app=None):
        """注销所有已注册的全局热键"""
        for hk_id in self._registered_ids:
            try:
                user32.UnregisterHotKey(None, hk_id)
            except Exception:
                pass
        self._registered_ids.clear()
        if self._installed and self._filter is not None and app is not None:
            try:
                app.removeNativeEventFilter(self._filter)
            except Exception:
                pass
            self._installed = False

    def _on_hotkey_id(self, hk_id):
        if hk_id == HOTKEY_ID_TOGGLE_TRANSLATE:
            self.toggle_translate.emit()
        elif hk_id == HOTKEY_ID_TOGGLE_OVERLAY:
            self.toggle_overlay.emit()
        elif hk_id == HOTKEY_ID_FORCE_REFRESH:
            self.force_refresh.emit()


class _NativeHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, event_type, message):
        if event_type in (b'windows_generic_MSG', b'windows_dispatcher_MSG'):
            try:
                msg = _Win32MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    self._callback(int(msg.wParam))
                    return True, 0
            except Exception:
                pass
        return False, 0
