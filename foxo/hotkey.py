"""Windows 全局系统级热键管理器（基于 RegisterHotKey，支持自定义热键与暂停/恢复录入）

即使游戏处于前台焦点（无边框窗口化 / 窗口化），按下热键依然可立即响应：
  - toggle_translate (默认 F6): 全局开始 / 停止自动翻译
  - toggle_overlay (默认 F7): 全局一键显示 / 隐藏覆盖层
  - force_refresh (默认 F8): 立即强制刷新当前画面翻译
  - manual_translate (默认 F9): 按键翻译（关闭自动翻译时激活，按一次仅译本页，再按一次关闭本页译文）
"""

import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Qt, Signal

from foxo.config import DEFAULT_HOTKEYS

user32 = ctypes.windll.user32

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

# Virtual-Key Codes（保留旧常量名以兼容既有引用）
VK_F6 = 0x75
VK_F7 = 0x76
VK_F8 = 0x77
VK_F9 = 0x78

HOTKEY_ID_TOGGLE_TRANSLATE = 9001
HOTKEY_ID_TOGGLE_OVERLAY = 9002
HOTKEY_ID_FORCE_REFRESH = 9003
HOTKEY_ID_MANUAL_TRANSLATE = 9004

HOTKEY_ACTIONS = (
    'toggle_translate',
    'toggle_overlay',
    'force_refresh',
    'manual_translate',
)

HOTKEY_IDS = {
    'toggle_translate': HOTKEY_ID_TOGGLE_TRANSLATE,
    'toggle_overlay': HOTKEY_ID_TOGGLE_OVERLAY,
    'force_refresh': HOTKEY_ID_FORCE_REFRESH,
    'manual_translate': HOTKEY_ID_MANUAL_TRANSLATE,
}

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
    """管理全局热键注册与 Qt 信号分发"""

    toggle_translate = Signal()
    toggle_overlay = Signal()
    force_refresh = Signal()
    manual_translate = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._registered_ids = []
        self._filter = None
        self._installed = False
        self._suspended = False
        self._active_bindings = dict(DEFAULT_HOTKEYS)
        self._status = {}

    def register_defaults(self, app, bindings=None):
        """安装事件过滤器并注册全部全局热键（支持传入自定义绑定映射）"""
        if not self._installed and app is not None:
            self._filter = _NativeHotkeyFilter(self._on_hotkey_id)
            app.installNativeEventFilter(self._filter)
            self._installed = True
        return self.apply_bindings(bindings if bindings is not None else DEFAULT_HOTKEYS, app=app)

    def _unregister_ids_only(self):
        for hk_id in self._registered_ids:
            try:
                user32.UnregisterHotKey(None, hk_id)
            except Exception:
                pass
        self._registered_ids.clear()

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
            ok = bool(user32.RegisterHotKey(None, hk_id, mods | MOD_NOREPEAT, vk))
            if ok:
                self._registered_ids.append(hk_id)
                status[action] = (True, '')
            else:
                status[action] = (False, 'occupied')
                print(f'[Hotkey] 注册全局热键 {canonical} 失败（可能已被其他程序占用）')

        self._active_bindings = resolved
        self._status = status
        return dict(status)

    def suspend(self):
        """临时注销系统热键（用于用户在设置页录入新按键时防误触）"""
        self._suspended = True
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
        self._unregister_ids_only()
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
        elif hk_id == HOTKEY_ID_MANUAL_TRANSLATE:
            self.manual_translate.emit()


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
