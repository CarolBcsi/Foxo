"""Foxo 集中主题引擎：支持「浅暖杏 (soft_porcelain)」与「经典暖瓷 (classic)」即时无损切换"""

import re
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QWidget, QAbstractScrollArea

try:
    from shiboken6 import isValid as _qt_is_valid
except ImportError:
    def _qt_is_valid(obj):
        return obj is not None

from foxo.config import config, save_config


UI_THEME_CLASSIC = 'classic'
UI_THEME_SOFT = 'soft_porcelain'
UI_THEME_KEYS = (UI_THEME_SOFT, UI_THEME_CLASSIC)
DEFAULT_UI_THEME = UI_THEME_SOFT

_CLASSIC_THEME = {
    'bg_top': '#FFF4F0',
    'bg_mid': '#FFF4F0',
    'bg_bot': '#FFF4F0',
    'bg_window': '#FFF4F0',
    'card_bg': '#F9ECE6',
    'surface_elevated': '#FDF8F5',
    'surface_soft': '#F3E3DC',
    'surface_muted': '#EDE0D9',
    'border_light': '#EADAD3',
    'border_ctrl': '#DECBC2',
    'border_hover': '#FFC980',
    'border_neutral_hover': '#CBB5AA',
    'accent': '#FF9500',
    'accent_light': '#FFA933',
    'accent_hover': '#F28B00',
    'accent_pressed': '#D97A00',
    'accent_dark': '#C46A00',
    'accent_deep': '#995200',
    'accent_soft': '#FFC980',
    'accent_bg': '#FAEBDD',
    'accent_bg_soft': '#FDF2E8',
    'accent_bg_pressed': '#F5DFC9',
    'accent_badge_border': '#F0C999',
    'text_primary': '#1D1D1F',
    'text_secondary': '#57534E',
    'text_muted': '#8A827C',
    'text_subtle': '#A69D96',
    'danger': '#FF3B30',
    'danger_light': '#FF5A52',
    'danger_bg': '#FDECEB',
    'danger_border': '#F5B8B4',
    'success': '#34C759',
    'success_bg': '#ECF7EE',
    'success_border': '#B7E4C1',
    'warning': '#FF9500',
}

_CLASSIC_TO_SOFT_HEX = {
    '#FFF4F0': '#FFF8F2',
    '#FDF8F5': '#FFFDF9',
    '#F9ECE6': '#FFF0E2',
    '#F5E7E0': '#FFEBD8',
    '#F3E4DC': '#FFE7D1',
    '#F3E3DC': '#FFE7D1',
    '#F0DFD7': '#FDE4CD',
    '#EDE0D9': '#FCE2C9',
    '#E8D8D0': '#F9DBC0',
    '#E5D5CC': '#F4D7BC',
    '#E5D5CD': '#F4D7BC',
    '#E3D3CB': '#F2D2B4',
    '#E2D2CA': '#F6D5B8',
    '#D7C4BA': '#ECC39E',
    '#EADAD3': '#F7DEC8',
    '#DECBC2': '#F0CFAF',
    '#CBB5AA': '#E6BA90',
    '#FAEBDD': '#FFEAD4',
    '#F9EFE7': '#FFEEE0',
    '#FDF2E8': '#FFF3E6',
    '#F5DFC9': '#FFE0C2',
    '#EED1B4': '#F9D5B0',
    '#F0C999': '#F5CCA0',
}

_CLASSIC_RGB_TO_SOFT = {
    (255, 244, 240): (255, 248, 242),
    (243, 227, 220): (255, 231, 209),
    (237, 224, 217): (252, 226, 201),
    (234, 218, 211): (247, 222, 200),
    (253, 248, 245): (255, 253, 249),
    (186, 166, 156): (218, 186, 158),
}

_HEX_RE = re.compile(r'#[0-9A-Fa-f]{6}')

THEME = dict(_CLASSIC_THEME)
_ACTIVE_THEME_KEY = None


def _build_theme_dict(theme_key: str) -> dict:
    if theme_key == UI_THEME_CLASSIC:
        return dict(_CLASSIC_THEME)
    return {
        k: _CLASSIC_TO_SOFT_HEX.get(v.upper(), v)
        for k, v in _CLASSIC_THEME.items()
    }


def _sync_theme_dict(theme_key: str):
    global _ACTIVE_THEME_KEY
    if _ACTIVE_THEME_KEY == theme_key:
        return
    THEME.clear()
    THEME.update(_build_theme_dict(theme_key))
    _ACTIVE_THEME_KEY = theme_key


def get_ui_theme() -> str:
    raw = config.get('ui_theme', DEFAULT_UI_THEME)
    key = raw if raw in UI_THEME_KEYS else DEFAULT_UI_THEME
    _sync_theme_dict(key)
    return key


def thex(hex_str: str) -> str:
    if get_ui_theme() == UI_THEME_CLASSIC:
        return hex_str
    return _CLASSIC_TO_SOFT_HEX.get(str(hex_str).upper(), hex_str)


def tcol(color, alpha: int | None = None) -> QColor:
    if isinstance(color, str):
        qc = QColor(thex(color))
        if alpha is not None:
            qc.setAlpha(int(alpha))
        return qc
    if isinstance(color, (tuple, list)):
        r, g, b = int(color[0]), int(color[1]), int(color[2])
        if get_ui_theme() != UI_THEME_CLASSIC:
            r, g, b = _CLASSIC_RGB_TO_SOFT.get((r, g, b), (r, g, b))
        a = int(alpha) if alpha is not None else (int(color[3]) if len(color) > 3 else 255)
        return QColor(r, g, b, a)
    qc = QColor(color)
    if alpha is not None:
        qc.setAlpha(int(alpha))
    return qc


def tqss(qss: str) -> str:
    if not qss or get_ui_theme() == UI_THEME_CLASSIC:
        return qss
    return _HEX_RE.sub(lambda m: _CLASSIC_TO_SOFT_HEX.get(m.group(0).upper(), m.group(0)), qss)


def apply_theme_to_widget_tree(root: QWidget):
    if root is None or not _qt_is_valid(root):
        return
    widgets = [root]
    try:
        widgets.extend(root.findChildren(QWidget))
    except Exception:
        pass

    for w in widgets:
        if w is None or not _qt_is_valid(w):
            continue
        try:
            cur_qss = w.styleSheet() or ''
            raw_qss = w.property('_foxo_raw_qss')
            last_themed = w.property('_foxo_last_themed_qss')

            if raw_qss is None or cur_qss != (last_themed or ''):
                raw_qss = cur_qss
                w.setProperty('_foxo_raw_qss', raw_qss)

            target_qss = tqss(raw_qss) if raw_qss else ''
            if cur_qss != target_qss:
                w.setStyleSheet(target_qss)
            w.setProperty('_foxo_last_themed_qss', target_qss)
            w.update()
            if isinstance(w, QAbstractScrollArea):
                vp = w.viewport()
                if vp is not None and _qt_is_valid(vp):
                    vp.update()
        except Exception:
            pass


def apply_theme_to_all_windows():
    app = QApplication.instance()
    if app is None:
        return
    for w in list(app.topLevelWidgets()):
        if w is not None and _qt_is_valid(w):
            apply_theme_to_widget_tree(w)


def set_ui_theme(theme_key: str, persist: bool = True) -> str:
    key = theme_key if theme_key in UI_THEME_KEYS else DEFAULT_UI_THEME
    config['ui_theme'] = key
    if persist:
        save_config(config)
    _sync_theme_dict(key)
    app = QApplication.instance()
    if app is not None:
        try:
            from foxo.ui.widgets import build_light_palette
            app.setPalette(build_light_palette())
        except Exception:
            pass
        apply_theme_to_all_windows()
    return key


# 模块加载时立即按当前配置同步 THEME
get_ui_theme()
