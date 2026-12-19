"""Windows 全局系统级热键管理器（基于 RegisterHotKey，支持自定义热键与暂停/恢复录入）

即使游戏处于前台焦点（无边框窗口化 / 窗口化），按下热键依然可立即响应：
  - toggle_translate (默认 F6): 全局开始 / 停止自动翻译
  - force_refresh (默认 F8): 立即强制刷新当前画面翻译
  - manual_translate (默认 F9): 按键翻译（关闭自动翻译时激活，按一次仅译本页，再按一次关闭本页译文）
  - clipboard_translate (默认 F10): 翻译剪贴板中文为日语并写回剪贴板
"""

import ctypes
import time
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import QApplication, QWidget

from foxo.config import DEFAULT_HOTKEYS

user32 = ctypes.windll.user32

try:
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
except Exception:
    pass

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LWIN = 0x5B
VK_RWIN = 0x5C

# Virtual-Key Codes（保留旧常量名以兼容既有引用）
VK_F6 = 0x75
VK_F8 = 0x77
VK_F9 = 0x78
VK_F10 = 0x79

HOTKEY_ID_TOGGLE_TRANSLATE = 9001
HOTKEY_ID_FORCE_REFRESH = 9003
HOTKEY_ID_MANUAL_TRANSLATE = 9004
HOTKEY_ID_CLIPBOARD_TRANSLATE = 9005

HOTKEY_ACTIONS = (
    'toggle_translate',
    'force_refresh',
    'manual_translate',
    'clipboard_translate',
)

HOTKEY_IDS = {
    'toggle_translate': HOTKEY_ID_TOGGLE_TRANSLATE,
    'force_refresh': HOTKEY_ID_FORCE_REFRESH,
    'manual_translate': HOTKEY_ID_MANUAL_TRANSLATE,
    'clipboard_translate': HOTKEY_ID_CLIPBOARD_TRANSLATE,
}
HOTKEY_ID_TO_ACTION = {v: k for k, v in HOTKEY_IDS.items()}

_MOD_SPEC = (
    ('Ctrl', MOD_CONTROL),
    ('Alt', MOD_ALT),
    ('Shift', MOD_SHIFT),
    ('Win', MOD_WIN),
)

_MOD_ALIASES = {
    'ctrl': ('Ctrl', MOD_CONTROL),
    'control': ('Ctrl', MOD_CONTROL),
    'alt': ('Alt', MOD_ALT),
    'shift': ('Shift', MOD_SHIFT),
    'win': ('Win', MOD_WIN),
    'meta': ('Win', MOD_WIN),
    'super': ('Win', MOD_WIN),
}

_CANONICAL_KEYS = {}
for _fn in range(1, 25):
    _CANONICAL_KEYS[f'F{_fn}'] = 0x6F + _fn
for _ch in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ':
    _CANONICAL_KEYS[_ch] = ord(_ch)
for _d in '0123456789':
    _CANONICAL_KEYS[_d] = ord(_d)
    _CANONICAL_KEYS[f'Num{_d}'] = 0x60 + int(_d)

_CANONICAL_KEYS.update({
    'Num*': 0x6A,
    'Num+': 0x6B,
    'Num-': 0x6D,
    'Num.': 0x6E,
    'Num/': 0x6F,
    'Space': 0x20,
    'Tab': 0x09,
    'Enter': 0x0D,
    'Backspace': 0x08,
    'Insert': 0x2D,
    'Delete': 0x2E,
    'Home': 0x24,
    'End': 0x23,
    'PageUp': 0x21,
    'PageDown': 0x22,
    'Up': 0x26,
    'Down': 0x28,
    'Left': 0x25,
    'Right': 0x27,
    'Pause': 0x13,
    'CapsLock': 0x14,
    'ScrollLock': 0x91,
    '`': 0xC0,
    '-': 0xBD,
    '=': 0xBB,
    '[': 0xDB,
    ']': 0xDD,
    '\\': 0xDC,
    ';': 0xBA,
    "'": 0xDE,
    ',': 0xBC,
    '.': 0xBE,
    '/': 0xBF,
})

_KEY_ALIASES = {k.lower(): k for k in _CANONICAL_KEYS}
_KEY_ALIASES.update({
    'return': 'Enter',
    'pgup': 'PageUp',
    'prior': 'PageUp',
    'pgdn': 'PageDown',
    'next': 'PageDown',
    'del': 'Delete',
    'ins': 'Insert',
    'bs': 'Backspace',
    'back': 'Backspace',
    'spacebar': 'Space',
    'grave': '`',
    'tilde': '`',
    '~': '`',
    'minus': '-',
    'equal': '=',
    'esc': '',
    'escape': '',
})
for _d in '0123456789':
    _KEY_ALIASES[f'numpad{_d}'] = f'Num{_d}'

_VK_TO_KEY_NAME = {vk: name for name, vk in _CANONICAL_KEYS.items()}

_QT_MODIFIER_KEYS = {
    Qt.Key_Control,
    Qt.Key_Shift,
    Qt.Key_Alt,
    Qt.Key_AltGr,
    Qt.Key_Meta,
    Qt.Key_Super_L,
    Qt.Key_Super_R,
    Qt.Key_unknown,
    0,
}

_QT_KEYPAD_TO_NAME = {
    Qt.Key_0: 'Num0',
    Qt.Key_1: 'Num1',
    Qt.Key_2: 'Num2',
    Qt.Key_3: 'Num3',
    Qt.Key_4: 'Num4',
    Qt.Key_5: 'Num5',
    Qt.Key_6: 'Num6',
    Qt.Key_7: 'Num7',
    Qt.Key_8: 'Num8',
    Qt.Key_9: 'Num9',
    Qt.Key_Asterisk: 'Num*',
    Qt.Key_Plus: 'Num+',
    Qt.Key_Minus: 'Num-',
    Qt.Key_Period: 'Num.',
    Qt.Key_Slash: 'Num/',
    Qt.Key_Enter: 'Enter',
    Qt.Key_Return: 'Enter',
}

_QT_KEY_TO_NAME = {
    **{getattr(Qt, f'Key_F{i}'): f'F{i}' for i in range(1, 25)},
    **{getattr(Qt, f'Key_{c}'): c for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'},
    **{getattr(Qt, f'Key_{d}'): d for d in '0123456789'},
    Qt.Key_Space: 'Space',
    Qt.Key_Tab: 'Tab',
    Qt.Key_Return: 'Enter',
    Qt.Key_Enter: 'Enter',
    Qt.Key_Backspace: 'Backspace',
    Qt.Key_Insert: 'Insert',
    Qt.Key_Delete: 'Delete',
    Qt.Key_Home: 'Home',
    Qt.Key_End: 'End',
    Qt.Key_PageUp: 'PageUp',
    Qt.Key_PageDown: 'PageDown',
    Qt.Key_Up: 'Up',
    Qt.Key_Down: 'Down',
    Qt.Key_Left: 'Left',
    Qt.Key_Right: 'Right',
    Qt.Key_Pause: 'Pause',
    Qt.Key_CapsLock: 'CapsLock',
    Qt.Key_ScrollLock: 'ScrollLock',
    Qt.Key_QuoteLeft: '`',
    Qt.Key_Minus: '-',
    Qt.Key_Equal: '=',
    Qt.Key_BracketLeft: '[',
    Qt.Key_BracketRight: ']',
    Qt.Key_Backslash: '\\',
    Qt.Key_Semicolon: ';',
    Qt.Key_Apostrophe: "'",
    Qt.Key_Comma: ',',
    Qt.Key_Period: '.',
    Qt.Key_Slash: '/',
}

_QT_SHIFTED_KEY_TO_NAME = {
    Qt.Key_AsciiTilde: '`',
    Qt.Key_Exclam: '1',
    Qt.Key_At: '2',
    Qt.Key_NumberSign: '3',
    Qt.Key_Dollar: '4',
    Qt.Key_Percent: '5',
    Qt.Key_AsciiCircum: '6',
    Qt.Key_Ampersand: '7',
    Qt.Key_Asterisk: '8',
    Qt.Key_ParenLeft: '9',
    Qt.Key_ParenRight: '0',
    Qt.Key_Underscore: '-',
    Qt.Key_Plus: '=',
    Qt.Key_BraceLeft: '[',
    Qt.Key_BraceRight: ']',
    Qt.Key_Bar: '\\',
    Qt.Key_Colon: ';',
    Qt.Key_QuoteDbl: "'",
    Qt.Key_Less: ',',
    Qt.Key_Greater: '.',
    Qt.Key_Question: '/',
}


def _mod_pressed(modifiers, qt_mod) -> bool:
    if modifiers is None:
        return False
    if isinstance(modifiers, int):
        val = qt_mod.value if hasattr(qt_mod, 'value') else int(qt_mod)
        return bool(modifiers & val)
    return bool(modifiers & qt_mod)


def parse_hotkey(spec: str):
    """解析快捷键字符串，返回 (mods, vk, canonical_name)；无效或空串返回 None"""
    if not isinstance(spec, str):
        return None
    s = spec.strip()
    if not s:
        return None

    parts = [p.strip() for p in s.split('+')]
    if len(parts) >= 2 and parts[-2].lower() == 'num' and parts[-1] == '':
        parts = parts[:-2] + ['Num+']
    if any(not p for p in parts):
        return None

    mods = 0
    key_token = parts[-1]
    for mod_part in parts[:-1]:
        mod_info = _MOD_ALIASES.get(mod_part.lower())
        if mod_info is None:
            return None
        mods |= mod_info[1]

    if key_token.lower() in _MOD_ALIASES:
        return None

    canon_key = _KEY_ALIASES.get(key_token.lower())
    if not canon_key or canon_key not in _CANONICAL_KEYS:
        return None

    vk = _CANONICAL_KEYS[canon_key]
    mod_names = [label for label, bit in _MOD_SPEC if mods & bit]
    canonical = '+'.join(mod_names + [canon_key])
    return mods, vk, canonical


def normalize_hotkey(spec: str) -> str:
    """将快捷键文本规范化为标准格式，无效或空返回空字符串"""
    parsed = parse_hotkey(spec)
    return parsed[2] if parsed is not None else ''


def qt_key_event_to_hotkey(key: int, modifiers, native_vk: int = 0):
    """将 Qt 按键事件转换为规范快捷键字符串；忽略纯修饰键与 Esc"""
    if key in _QT_MODIFIER_KEYS or key == Qt.Key_Escape:
        return None

    mods = []
    if _mod_pressed(modifiers, Qt.ControlModifier):
        mods.append('Ctrl')
    if _mod_pressed(modifiers, Qt.AltModifier):
        mods.append('Alt')
    if _mod_pressed(modifiers, Qt.ShiftModifier):
        mods.append('Shift')
    if _mod_pressed(modifiers, Qt.MetaModifier):
        mods.append('Win')

    key_name = None
    if _mod_pressed(modifiers, Qt.KeypadModifier) and key in _QT_KEYPAD_TO_NAME:
        key_name = _QT_KEYPAD_TO_NAME[key]
    elif native_vk and int(native_vk) in _VK_TO_KEY_NAME:
        key_name = _VK_TO_KEY_NAME[int(native_vk)]
    elif key in _QT_KEY_TO_NAME:
        key_name = _QT_KEY_TO_NAME[key]
    elif key in _QT_SHIFTED_KEY_TO_NAME:
        key_name = _QT_SHIFTED_KEY_TO_NAME[key]

    if not key_name:
        return None
    norm = normalize_hotkey('+'.join(mods + [key_name]))
    return norm or None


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
    """管理全局热键注册与 Qt 信号分发（专用隐藏 HWND + GetAsyncKeyState 轮询兜底）"""

    toggle_translate = Signal()
    force_refresh = Signal()
    manual_translate = Signal()
    clipboard_translate = Signal()

    _POLL_INTERVAL_MS = 35
    _DEDUP_WINDOW_SEC = 0.25

    def __init__(self, parent=None):
        super().__init__(parent)
        self._registered_ids = []
        self._filter = None
        self._installed = False
        self._suspended = False
        self._active_bindings = dict(DEFAULT_HOTKEYS)
        self._status = {}
        self._msg_widget = None
        self._msg_hwnd = None
        self._poll_timer = None
        self._poll_bindings = {}
        self._poll_pressed = {}
        self._last_emit_ts = {}
        self._last_emit_source = {}

    def _ensure_msg_hwnd(self):
        if self._msg_hwnd:
            return self._msg_hwnd
        app = QApplication.instance()
        if app is None:
            return None
        try:
            w = QWidget()
            w.setObjectName('foxo_hotkey_sink')
            self._msg_widget = w
            self._msg_hwnd = int(w.winId())
        except Exception:
            self._msg_widget = None
            self._msg_hwnd = None
        return self._msg_hwnd

    def register_defaults(self, app, bindings=None):
        """安装事件过滤器并注册全部全局热键（支持传入自定义绑定映射）"""
        if not self._installed and app is not None:
            self._filter = _NativeHotkeyFilter(self._on_hotkey_id)
            app.installNativeEventFilter(self._filter)
            self._installed = True
        return self.apply_bindings(bindings if bindings is not None else DEFAULT_HOTKEYS, app=app)

    def _unregister_ids_only(self):
        hwnd_arg = wintypes.HWND(self._msg_hwnd) if self._msg_hwnd else None
        for hk_id in self._registered_ids:
            try:
                user32.UnregisterHotKey(hwnd_arg, hk_id)
            except Exception:
                pass
        self._registered_ids.clear()

    def _is_vk_down(self, vk: int) -> bool:
        try:
            return bool(int(user32.GetAsyncKeyState(int(vk))) & 0x8000)
        except Exception:
            return False

    def _current_mods_mask(self) -> int:
        mods = 0
        if self._is_vk_down(VK_CONTROL):
            mods |= MOD_CONTROL
        if self._is_vk_down(VK_MENU):
            mods |= MOD_ALT
        if self._is_vk_down(VK_SHIFT):
            mods |= MOD_SHIFT
        if self._is_vk_down(VK_LWIN) or self._is_vk_down(VK_RWIN):
            mods |= MOD_WIN
        return mods

    def _seed_poll_state(self):
        """按当前物理按键状态初始化边沿状态，防止恢复或重绑时因松键/按住误触发"""
        self._poll_pressed.clear()
        if not self._poll_bindings:
            return
        cur_mods = self._current_mods_mask()
        for action, (mods, vk) in self._poll_bindings.items():
            self._poll_pressed[action] = bool(cur_mods == mods and self._is_vk_down(vk))

    def _sync_poll_timer(self):
        if self._suspended or not self._poll_bindings or QApplication.instance() is None:
            if self._poll_timer is not None and self._poll_timer.isActive():
                self._poll_timer.stop()
            return
        if self._poll_timer is None:
            self._poll_timer = QTimer(self)
            self._poll_timer.setInterval(self._POLL_INTERVAL_MS)
            self._poll_timer.timeout.connect(self._poll_async_hotkeys)
        self._seed_poll_state()
        if not self._poll_timer.isActive():
            self._poll_timer.start()

    def _poll_async_hotkeys(self):
        """被动检测 GetAsyncKeyState 边沿，兼容部分游戏屏蔽 WM_HOTKEY 的情况"""
        if self._suspended or not self._poll_bindings:
            return
        cur_mods = self._current_mods_mask()
        for action, (mods, vk) in list(self._poll_bindings.items()):
            down = bool(cur_mods == mods and self._is_vk_down(vk))
            was_down = bool(self._poll_pressed.get(action, False))
            self._poll_pressed[action] = down
            if down and not was_down:
                self._emit_action(action, source='poll')

    def apply_bindings(self, bindings: dict, app=None):
        """按映射重新注册全局热键，返回 {action: (ok, reason)}"""
        if not self._installed and app is not None:
            self._filter = _NativeHotkeyFilter(self._on_hotkey_id)
            app.installNativeEventFilter(self._filter)
            self._installed = True

        self._unregister_ids_only()
        src = bindings if isinstance(bindings, dict) else {}
        resolved = {}
        status = {}
        seen_combos = {}
        poll_bindings = {}
        hwnd_int = self._ensure_msg_hwnd()
        hwnd_arg = wintypes.HWND(hwnd_int) if hwnd_int else None

        for action in HOTKEY_ACTIONS:
            raw_val = src.get(action, DEFAULT_HOTKEYS.get(action, ''))
            raw_str = raw_val.strip() if isinstance(raw_val, str) else ''
            if not raw_str:
                resolved[action] = ''
                status[action] = (True, 'unbound')
                continue

            parsed = parse_hotkey(raw_str)
            if parsed is None:
                resolved[action] = ''
                status[action] = (False, 'invalid')
                continue

            mods, vk, canonical = parsed
            combo = (mods, vk)
            if combo in seen_combos:
                resolved[action] = canonical
                status[action] = (False, 'conflict')
                continue
            seen_combos[combo] = action
            resolved[action] = canonical

            if self._suspended:
                status[action] = (True, '')
                continue

            hk_id = HOTKEY_IDS[action]
            ok = bool(user32.RegisterHotKey(hwnd_arg, hk_id, mods | MOD_NOREPEAT, vk))
            if ok:
                self._registered_ids.append(hk_id)
                poll_bindings[action] = (mods, vk)
                status[action] = (True, '')
            else:
                status[action] = (False, 'occupied')
                print(f'[Hotkey] 注册全局热键 {canonical} 失败（可能已被其他程序占用）')

        self._active_bindings = resolved
        self._status = status
        if not self._suspended:
            self._poll_bindings = poll_bindings
        else:
            self._poll_bindings = {}
        self._sync_poll_timer()
        return dict(status)

    def suspend(self):
        """临时注销系统热键（用于用户在设置页录入新按键时防误触）"""
        self._suspended = True
        if self._poll_timer is not None and self._poll_timer.isActive():
            self._poll_timer.stop()
        self._poll_bindings = {}
        self._poll_pressed.clear()
        self._unregister_ids_only()

    def resume(self):
        """恢复之前生效的全局热键注册"""
        if not self._suspended:
            return
        self._suspended = False
        self.apply_bindings(self._active_bindings)

    def get_binding(self, action: str) -> str:
        return self._active_bindings.get(action, '')

    def get_status(self) -> dict:
        return dict(self._status)

    def unregister_all(self, app=None):
        """注销所有已注册的全局热键"""
        self._suspended = False
        if self._poll_timer is not None and self._poll_timer.isActive():
            self._poll_timer.stop()
        self._poll_bindings = {}
        self._poll_pressed.clear()
        self._unregister_ids_only()
        if self._installed and self._filter is not None and app is not None:
            try:
                app.removeNativeEventFilter(self._filter)
            except Exception:
                pass
            self._installed = False
        if self._msg_widget is not None:
            try:
                self._msg_widget.close()
                self._msg_widget.deleteLater()
            except Exception:
                pass
            self._msg_widget = None
            self._msg_hwnd = None

    def _emit_action(self, action: str, source: str = 'wm'):
        now = time.monotonic()
        last_ts = self._last_emit_ts.get(action, 0.0)
        last_src = self._last_emit_source.get(action, '')
        if source == 'poll':
            if (now - last_ts) < self._DEDUP_WINDOW_SEC:
                return
        elif source == 'wm':
            self._poll_pressed[action] = True
            if last_src == 'poll' and (now - last_ts) < self._DEDUP_WINDOW_SEC:
                return

        self._last_emit_ts[action] = now
        self._last_emit_source[action] = source
        if action == 'toggle_translate':
            self.toggle_translate.emit()
        elif action == 'force_refresh':
            self.force_refresh.emit()
        elif action == 'manual_translate':
            self.manual_translate.emit()
        elif action == 'clipboard_translate':
            self.clipboard_translate.emit()

    def _on_hotkey_id(self, hk_id):
        action = HOTKEY_ID_TO_ACTION.get(int(hk_id))
        if action:
            self._emit_action(action, source='wm')


class _NativeHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback):
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, event_type, message):
        if event_type in (b'windows_generic_MSG', b'windows_dispatcher_MSG'):
            try:
                msg = _Win32MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    hk_id = int(msg.wParam)
                    if hk_id in HOTKEY_ID_TO_ACTION:
                        self._callback(hk_id)
                        return True, 0
            except Exception:
                pass
        return False, 0
