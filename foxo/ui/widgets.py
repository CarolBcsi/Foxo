"""Foxo 极简高端 UI 动效组件库（纯 QPainter 自绘 + 60fps 属性动画，零 Windows 透明残影）

视觉语言（Warm Porcelain & Soft Fox Ginger）：
  - 基底：温润暖瓷白 (#FFFFFF -> #FDFCFB -> #F6F3EF) + 暖石细描边 (#EAE6E1) + 柔和环境阴影
  - 主色：石墨深字 (#0F172A / #44403C) + 淡柔狐毛橙 (#DC7B45 / #E8925E / #B55E31)
  - 动效：所有按钮、切换器、滑块、卡片、导航与状态均由 QPropertyAnimation / QVariantAnimation 驱动
"""

import math
import os
from PySide6.QtCore import (
    Qt, QRect, QRectF, QPoint, QPointF, QSize, Signal, Property,
    QPropertyAnimation, QVariantAnimation, QEasingCurve,
)
from PySide6.QtGui import (
    QColor, QPainter, QPen, QBrush, QLinearGradient, QFont, QFontDatabase,
    QPainterPath, QPalette, QIcon,
)
from PySide6.QtWidgets import (
    QWidget, QFrame, QAbstractButton, QPushButton, QHBoxLayout, QVBoxLayout, QLabel,
    QSlider, QComboBox, QMenu, QWidgetAction, QSizePolicy,
    QDialog, QMessageBox, QScrollArea, QScrollBar, QLineEdit, QTextEdit,
    QTableWidget, QListWidget, QCheckBox, QRadioButton, QAbstractItemView,
)

from foxo.ui.motion import (
    current_motion_profile,
    make_ease_out,
    make_return_ease,
    make_spring_ease,
    make_press_ease,
    draw_animated_checkmark,
    animate_popup_fade_in,
    animate_window_open,
    is_headless_or_hidden,
)


UI_FONT_CANDIDATES = (
    'Noto Sans SC',
    'Source Han Sans SC',
    'Source Han Sans SC VF',
    'HarmonyOS Sans SC',
    'MiSans',
    'Alibaba PuHuiTi 3.0',
    'Sarasa UI SC',
    'LXGW WenKai',
    'PingFang SC',
    'Segoe UI',
)

MONO_FONT_CANDIDATES = (
    'Cascadia Mono',
    'JetBrains Mono',
    'Noto Sans Mono',
    'DejaVu Sans Mono',
    'Consolas',
)

_FONTS_INITIALIZED = False
_UI_FONT_FAMILY = 'Noto Sans SC'
_MONO_FONT_FAMILY = 'Consolas'


def init_ui_fonts():
    """加载内置免版权字体（assets/fonts）并解析最佳无版权纠纷字体家族"""
    global _FONTS_INITIALIZED, _UI_FONT_FAMILY, _MONO_FONT_FAMILY
    if _FONTS_INITIALIZED:
        return

    loaded_families = []
    try:
        from foxo.config import BUNDLE_DIR, APP_DIR
        font_dirs = [os.path.join(BUNDLE_DIR, 'assets', 'fonts')]
        app_fonts = os.path.join(APP_DIR, 'assets', 'fonts')
        if os.path.normcase(app_fonts) != os.path.normcase(font_dirs[0]):
            font_dirs.append(app_fonts)
        for fdir in font_dirs:
            if not os.path.isdir(fdir):
                continue
            for fname in sorted(os.listdir(fdir)):
                if fname.lower().endswith(('.ttf', '.otf', '.ttc')):
                    fid = QFontDatabase.addApplicationFont(os.path.join(fdir, fname))
                    if fid != -1:
                        for fam in QFontDatabase.applicationFontFamilies(fid):
                            if fam not in loaded_families:
                                loaded_families.append(fam)
    except Exception:
        pass

    available = set(QFontDatabase.families())
    resolved_ui = None
    for fam in loaded_families:
        if fam in available:
            resolved_ui = fam
            break
    if resolved_ui is None:
        for fam in UI_FONT_CANDIDATES:
            if fam in available:
                resolved_ui = fam
                break
    if resolved_ui:
        _UI_FONT_FAMILY = resolved_ui

    resolved_mono = None
    for fam in MONO_FONT_CANDIDATES:
        if fam in available:
            resolved_mono = fam
            break
    if resolved_mono:
        _MONO_FONT_FAMILY = resolved_mono

    _FONTS_INITIALIZED = True


def ui_font_family() -> str:
    if not _FONTS_INITIALIZED:
        init_ui_fonts()
    return _UI_FONT_FAMILY


def mono_font_family() -> str:
    if not _FONTS_INITIALIZED:
        init_ui_fonts()
    return _MONO_FONT_FAMILY


def ui_font_qss() -> str:
    primary = ui_font_family()
    ordered = [primary]
    for fam in UI_FONT_CANDIDATES:
        if fam not in ordered:
            ordered.append(fam)
    return ', '.join(f"'{fam}'" for fam in ordered[:6]) + ', sans-serif'


def ui_font(size: float = 10.0, weight=QFont.Medium) -> QFont:
    if weight == QFont.DemiBold:
        # Noto Sans SC 可变字体在 Windows 下缺省 600 字重，会退化为 Thin 极细体，统一归并到 Bold
        weight = QFont.Bold
    f = QFont(ui_font_family())
    f.setPointSizeF(float(size))
    f.setWeight(weight)
    f.setHintingPreference(QFont.PreferNoHinting)
    f.setStyleStrategy(QFont.PreferAntialias | QFont.NoSubpixelAntialias)
    return f


def mono_font(size: float = 9.0, weight=QFont.Bold) -> QFont:
    if weight == QFont.DemiBold:
        weight = QFont.Bold
    f = QFont(mono_font_family())
    f.setPointSizeF(float(size))
    f.setWeight(weight)
    f.setHintingPreference(QFont.PreferNoHinting)
    f.setStyleStrategy(QFont.PreferAntialias | QFont.NoSubpixelAntialias)
    return f


THEME = {
    'bg_top': '#FFFFFF',
    'bg_mid': '#FDFCFB',
    'bg_bot': '#F6F3EF',
    'bg_window': '#FAF8F5',
    'card_bg': '#FFFFFF',
    'surface_soft': '#F8F6F3',
    'surface_muted': '#F2EFEA',
    'border_light': '#EAE6E1',
    'border_ctrl': '#DDD7D0',
    'border_hover': '#F1C6A5',
    'border_neutral_hover': '#C8C0B7',
    'accent': '#DC7B45',
    'accent_light': '#E8925E',
    'accent_hover': '#ED9E6E',
    'accent_dark': '#B55E31',
    'accent_deep': '#944A24',
    'accent_soft': '#F1C6A5',
    'accent_bg': '#FDF5EE',
    'accent_bg_soft': '#FFFAF5',
    'accent_bg_pressed': '#F8E5D4',
    'accent_badge_border': '#F5D8C0',
    'text_primary': '#0F172A',
    'text_secondary': '#44403C',
    'text_muted': '#78716C',
    'text_subtle': '#A8A29E',
    'danger': '#D94B4B',
    'danger_light': '#E56363',
    'danger_bg': '#FDF2F2',
    'danger_border': '#F5C2C2',
    'success': '#10B981',
    'success_bg': '#ECFDF5',
    'success_border': '#A7F3D0',
    'warning': '#D97706',
}


_COMBO_VIEW_QSS = """
QAbstractItemView {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #DDD7D0;
    padding: 4px;
    selection-background-color: #FDF5EE;
    selection-color: #B55E31;
    outline: 0;
}
QAbstractItemView::item {
    padding: 6px 10px;
    min-height: 22px;
    color: #0F172A;
    background-color: #FFFFFF;
    border-radius: 6px;
}
QAbstractItemView::item:hover {
    background-color: #F8F6F3;
    color: #0F172A;
}
QAbstractItemView::item:selected {
    background-color: #FDF5EE;
    color: #B55E31;
}
"""


def build_light_palette() -> QPalette:
    """构建 Foxo 浅色主题调色板，避免 Windows 深色模式下 Fusion 回退到暗色文字/底色"""
    pal = QPalette()
    bg_window = QColor('#FAF8F5')
    bg_base = QColor('#FFFFFF')
    bg_alt = QColor('#F8F6F3')
    bg_btn = QColor('#F2EFEA')
    fg_text = QColor('#0F172A')
    fg_muted = QColor('#A8A29E')
    accent = QColor('#DC7B45')
    accent_dark = QColor('#B55E31')
    white = QColor('#FFFFFF')

    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        pal.setColor(group, QPalette.ColorRole.Window, bg_window)
        pal.setColor(group, QPalette.ColorRole.WindowText, fg_text)
        pal.setColor(group, QPalette.ColorRole.Base, bg_base)
        pal.setColor(group, QPalette.ColorRole.AlternateBase, bg_alt)
        pal.setColor(group, QPalette.ColorRole.ToolTipBase, bg_base)
        pal.setColor(group, QPalette.ColorRole.ToolTipText, fg_text)
        pal.setColor(group, QPalette.ColorRole.Text, fg_text)
        pal.setColor(group, QPalette.ColorRole.PlaceholderText, fg_muted)
        pal.setColor(group, QPalette.ColorRole.Button, bg_btn)
        pal.setColor(group, QPalette.ColorRole.ButtonText, fg_text)
        pal.setColor(group, QPalette.ColorRole.BrightText, white)
        pal.setColor(group, QPalette.ColorRole.Light, white)
        pal.setColor(group, QPalette.ColorRole.Midlight, bg_btn)
        pal.setColor(group, QPalette.ColorRole.Mid, QColor('#DDD7D0'))
        pal.setColor(group, QPalette.ColorRole.Dark, fg_muted)
        pal.setColor(group, QPalette.ColorRole.Shadow, QColor('#78716C'))
        pal.setColor(group, QPalette.ColorRole.Highlight, accent)
        pal.setColor(group, QPalette.ColorRole.HighlightedText, white)
        pal.setColor(group, QPalette.ColorRole.Link, accent)
        pal.setColor(group, QPalette.ColorRole.LinkVisited, accent_dark)

    disabled = QPalette.ColorGroup.Disabled
    pal.setColor(disabled, QPalette.ColorRole.Window, bg_window)
    pal.setColor(disabled, QPalette.ColorRole.WindowText, fg_muted)
    pal.setColor(disabled, QPalette.ColorRole.Base, bg_window)
    pal.setColor(disabled, QPalette.ColorRole.AlternateBase, bg_window)
    pal.setColor(disabled, QPalette.ColorRole.Text, fg_muted)
    pal.setColor(disabled, QPalette.ColorRole.PlaceholderText, fg_muted)
    pal.setColor(disabled, QPalette.ColorRole.Button, bg_btn)
    pal.setColor(disabled, QPalette.ColorRole.ButtonText, fg_muted)
    pal.setColor(disabled, QPalette.ColorRole.Highlight, QColor('#EAE6E1'))
    pal.setColor(disabled, QPalette.ColorRole.HighlightedText, QColor('#78716C'))
    return pal


def apply_light_theme(app):
    """强制 Qt 应用使用浅色主题与调色板，并应用免版权全局默认字体"""
    init_ui_fonts()
    try:
        hints = app.styleHints()
        if hasattr(hints, 'setColorScheme') and hasattr(Qt, 'ColorScheme'):
            hints.setColorScheme(Qt.ColorScheme.Light)
    except Exception:
        pass
    app.setPalette(build_light_palette())
    app.setFont(ui_font(10.0, QFont.Medium))


def style_combobox_popup(combo: QComboBox):
    """强制下拉框弹出容器、列表视图与 viewport 使用不透明浅色样式

    规避两个 Qt6/Windows 渲染坑：
    1. 祖先窗口设置 `QWidget { background: transparent; }` 会级联到
       QComboBoxPrivateContainer 和 viewport，导致弹出框背景黑底/深灰底。
    2. 系统深色模式下，弹出容器默认沿用深色 QPalette，导致深色文字与深灰底重合。
    """
    view = combo.view()
    if view is None:
        return
    view.setAutoFillBackground(True)
    view.setStyleSheet(_COMBO_VIEW_QSS)
    viewport = view.viewport()
    if viewport is not None:
        viewport.setAutoFillBackground(True)
        viewport.setStyleSheet('background-color: #FFFFFF; color: #0F172A;')
    container = view.parentWidget()
    if container is not None:
        container.setAutoFillBackground(True)
        container.setStyleSheet('QFrame { background-color: #FFFFFF; border: none; }')


class NoWheelSlider(QSlider):
    """防滚轮误触自绘高质感滑块（26px 完整高度，绝不裁切拇指与光晕）"""

    def __init__(self, orientation=Qt.Horizontal, parent=None):
        super().__init__(orientation, parent)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(26)
        self._hover_p = 0.0
        self._press_p = 0.0
        self._display_val = float(self.value())
        self._dragging = False

        self._anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

        self._press_anim = QPropertyAnimation(self, b'pressProgress', self)
        self._press_anim.setDuration(120)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._val_anim = QPropertyAnimation(self, b'displayValue', self)
        self._val_anim.setDuration(135)
        self._val_anim.setEasingCurve(QEasingCurve.OutQuart)

        self.valueChanged.connect(self._on_value_changed)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_pp(self):
        return self._press_p

    def _set_pp(self, v):
        self._press_p = float(v)
        self.update()

    pressProgress = Property(float, _get_pp, _set_pp)

    def _get_dv(self):
        return self._display_val

    def _set_dv(self, v):
        self._display_val = float(v)
        self.update()

    displayValue = Property(float, _get_dv, _set_dv)

    def _animate_press(self, target: float):
        profile = current_motion_profile()
        self._press_anim.stop()
        self._press_anim.setDuration(profile.press_ms if target > 0.5 else profile.return_ms)
        self._press_anim.setEasingCurve(make_press_ease() if target > 0.5 else make_return_ease())
        self._press_anim.setStartValue(self._press_p)
        self._press_anim.setEndValue(target)
        self._press_anim.start()

    def _on_value_changed(self, val):
        target = float(val)
        if self._dragging or self.isSliderDown() or not self.isVisible() or is_headless_or_hidden(self):
            self._val_anim.stop()
            self._display_val = target
            self.update()
            return
        self._val_anim.stop()
        self._val_anim.setDuration(135)
        self._val_anim.setEasingCurve(make_ease_out())
        self._val_anim.setStartValue(self._display_val)
        self._val_anim.setEndValue(target)
        self._val_anim.start()

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._anim.stop()
        self._anim.setDuration(profile.hover_ms)
        self._anim.setEasingCurve(make_ease_out())
        self._anim.setStartValue(self._hover_p)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._anim.stop()
        self._anim.setDuration(profile.return_ms)
        self._anim.setEasingCurve(make_ease_out())
        self._anim.setStartValue(self._hover_p)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(event)

    def wheelEvent(self, event):
        event.ignore()

    def _pos_to_val(self, x: float) -> int:
        pad = 9.0
        span = max(1.0, self.width() - 2.0 * pad)
        ratio = max(0.0, min(1.0, (x - pad) / span))
        val = self.minimum() + ratio * (self.maximum() - self.minimum())
        step = max(1, self.singleStep())
        snapped = round((val - self.minimum()) / step) * step + self.minimum()
        return max(self.minimum(), min(self.maximum(), int(snapped)))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            self._dragging = False
            self.setSliderDown(True)
            self._animate_press(1.0)
            self.setValue(self._pos_to_val(event.position().x()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton and self.isEnabled():
            self._dragging = True
            self.setValue(self._pos_to_val(event.position().x()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._dragging = False
            self.setSliderDown(False)
            self._animate_press(0.0)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        cy = h / 2.0
        pad = 9.0
        track_w = max(4.0, w - 2.0 * pad)
        span = max(1, self.maximum() - self.minimum())
        disp = max(float(self.minimum()), min(float(self.maximum()), self._display_val))
        ratio = max(0.0, min(1.0, (disp - self.minimum()) / float(span)))
        kx = pad + track_w * ratio

        # 底槽
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor('#EAE6E1')))
        p.drawRoundedRect(QRectF(pad, cy - 2.0, track_w, 4.0), 2.0, 2.0)

        # 柔狐橙进度条
        if kx > pad + 1.0:
            if self.isEnabled():
                lg = QLinearGradient(pad, 0, kx, 0)
                lg.setColorAt(0.0, QColor('#ED9E6E'))
                lg.setColorAt(1.0, QColor('#DC7B45'))
                p.setBrush(QBrush(lg))
            else:
                p.setBrush(QBrush(QColor('#F1C6A5')))
            p.drawRoundedRect(QRectF(pad, cy - 2.0, kx - pad, 4.0), 2.0, 2.0)

        # 悬停/按下双层柔和光晕
        glow_p = max(self._hover_p, self._press_p)
        if glow_p > 0.02 and self.isEnabled():
            outer_r = 10.5 + 2.2 * self._press_p
            p.setBrush(QBrush(QColor(220, 123, 69, int(22 * glow_p))))
            p.drawEllipse(QPointF(kx, cy), outer_r, outer_r)
            p.setBrush(QBrush(QColor(220, 123, 69, int(34 * glow_p))))
            p.drawEllipse(QPointF(kx, cy), 9.2 + 1.2 * self._press_p, 9.2 + 1.2 * self._press_p)

        # 拇指投影与纯白拇指
        thumb_r = 6.8 + 0.35 * self._hover_p + 0.85 * self._press_p
        p.setBrush(QBrush(QColor(24, 20, 18, int(30 + 14 * self._press_p))))
        p.drawEllipse(QPointF(kx, cy + 1.2), thumb_r, thumb_r)

        p.setBrush(QBrush(QColor('#FFFFFF')))
        ring_col = _lerp_color(QColor('#DC7B45'), QColor('#B55E31'), self._press_p)
        if not self.isEnabled():
            ring_col = QColor('#DDD7D0')
        p.setPen(QPen(ring_col, 2.2))
        p.drawEllipse(QPointF(kx, cy), thumb_r - 1.1, thumb_r - 1.1)
        p.end()


class NoWheelComboBox(QComboBox):
    """防滚轮误触下拉框：滚轮滚动页面时不意外切换选项，右侧自绘旋转矢量下拉箭头"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.ClickFocus)
        self._hover_p = 0.0
        self._popup_p = 0.0
        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(150)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._popup_anim = QPropertyAnimation(self, b'popupProgress', self)
        self._popup_anim.setDuration(170)
        self._popup_anim.setEasingCurve(QEasingCurve.OutQuart)
        style_combobox_popup(self)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_pp(self):
        return self._popup_p

    def _set_pp(self, v):
        self._popup_p = float(v)
        self.update()

    popupProgress = Property(float, _get_pp, _set_pp)

    def _animate_popup_arrow(self, target: float):
        self._popup_anim.stop()
        self._popup_anim.setDuration(170 if target > 0.5 else 145)
        self._popup_anim.setEasingCurve(make_ease_out())
        self._popup_anim.setStartValue(self._popup_p)
        self._popup_anim.setEndValue(target)
        self._popup_anim.start()

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.hover_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.return_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def showPopup(self):
        style_combobox_popup(self)
        self._animate_popup_arrow(1.0)
        super().showPopup()
        view = self.view()
        if view is not None:
            popup_win = view.window()
            if popup_win is not None and popup_win is not self.window():
                animate_popup_fade_in(popup_win, 140)

    def hidePopup(self):
        super().hidePopup()
        self._animate_popup_arrow(0.0)

    def wheelEvent(self, event):
        event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        cx = self.width() - 14.0
        cy = self.height() / 2.0
        highlight = max(self._hover_p, 1.0 if self.hasFocus() else 0.0, self._popup_p)
        col = _lerp_color(QColor('#78716C'), QColor('#DC7B45'), highlight) if self.isEnabled() else QColor('#A8A29E')
        p.save()
        p.translate(cx, cy)
        p.rotate(180.0 * self._popup_p)
        p.setPen(QPen(col, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(-4.0, -1.8)
        path.lineTo(0.0, 2.2)
        path.lineTo(4.0, -1.8)
        p.drawPath(path)
        p.restore()
        p.end()


def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(c1.red() + (c2.red() - c1.red()) * t),
        int(c1.green() + (c2.green() - c1.green()) * t),
        int(c1.blue() + (c2.blue() - c1.blue()) * t),
        int(c1.alpha() + (c2.alpha() - c1.alpha()) * t),
    )


class AnimatedToggleSwitch(QAbstractButton):
    """极简胶囊拨动开关（苹果式拇指弹性拉伸 + 柔和外光环）"""

    def __init__(self, checked=False, accent='#DC7B45', parent=None):
        super().__init__(parent)
        self._accent = QColor(accent)
        self._offset = 1.0 if checked else 0.0
        self._hover_p = 0.0
        self._press_p = 0.0

        self._anim = QPropertyAnimation(self, b'offset', self)
        self._anim.setDuration(210)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(150)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._press_anim = QPropertyAnimation(self, b'pressProgress', self)
        self._press_anim.setDuration(110)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

        self.setCheckable(True)
        self.setChecked(bool(checked))
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(40, 22)

        self.toggled.connect(self._on_toggled)

    def _get_offset(self):
        return self._offset

    def _set_offset(self, v):
        self._offset = float(v)
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_pp(self):
        return self._press_p

    def _set_pp(self, v):
        self._press_p = float(v)
        self.update()

    pressProgress = Property(float, _get_pp, _set_pp)

    def _on_toggled(self, checked):
        profile = current_motion_profile()
        self._anim.stop()
        self._anim.setDuration(profile.selection_ms)
        self._anim.setEasingCurve(make_spring_ease(0.75 if profile.uses_spring else 0.0))
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def setChecked(self, checked):
        super().setChecked(bool(checked))
        if self._anim.state() != QPropertyAnimation.Running:
            self._offset = 1.0 if checked else 0.0
            self.update()

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.hover_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.return_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            profile = current_motion_profile()
            self._press_anim.stop()
            self._press_anim.setDuration(profile.press_ms)
            self._press_anim.setEasingCurve(make_press_ease())
            self._press_anim.setStartValue(self._press_p)
            self._press_anim.setEndValue(1.0)
            self._press_anim.start()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        profile = current_motion_profile()
        self._press_anim.stop()
        self._press_anim.setDuration(profile.return_ms)
        self._press_anim.setEasingCurve(make_return_ease())
        self._press_anim.setStartValue(self._press_p)
        self._press_anim.setEndValue(0.0)
        self._press_anim.start()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        w, h = float(self.width()), float(self.height())
        r = h / 2.0
        clamped_off = max(0.0, min(1.0, self._offset))

        off_track = QColor('#DDD7D0') if self.isEnabled() else QColor('#EAE6E1')
        on_track = self._accent if self.isEnabled() else QColor('#F1C6A5')
        track_col = _lerp_color(off_track, on_track, clamped_off)
        if self._hover_p > 0.01 and self.isEnabled():
            track_col = _lerp_color(track_col, track_col.darker(105), self._hover_p)

        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(track_col))
        p.drawRoundedRect(QRectF(0, 0, w, h), r, r)

        if self._hover_p > 0.02 and self.isEnabled():
            ring = QColor(self._accent.red(), self._accent.green(), self._accent.blue(), int(46 * self._hover_p))
            p.setPen(QPen(ring, 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(0.7, 0.7, w - 1.4, h - 1.4), r - 0.5, r - 0.5)

        # 白色弹性胶囊滑块 + 细微投影
        margin = 3.0
        thumb_d = h - margin * 2.0
        motion_stretch = math.sin(clamped_off * math.pi) * 4.2
        press_stretch = self._press_p * 2.6
        thumb_w = min(w - margin * 2.0, thumb_d + max(motion_stretch, press_stretch))
        travel = max(0.0, w - thumb_w - margin * 2.0)
        x = margin + travel * self._offset
        x = max(margin - 0.8, min(w - margin - thumb_w + 0.8, x))
        tr_radius = thumb_d / 2.0

        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor(24, 20, 18, 30)))
        p.drawRoundedRect(QRectF(x, margin + 1.0, thumb_w, thumb_d), tr_radius, tr_radius)

        p.setBrush(QBrush(QColor('#FFFFFF')))
        p.drawRoundedRect(QRectF(x, margin, thumb_w, thumb_d), tr_radius, tr_radius)
        p.end()


class PulseStatusDot(QWidget):
    """运行状态呼吸灯：双层水波纹脉动 + 颜色平滑过渡"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(16, 16)
        self._active = False
        self._phase = 0.0
        self._color = QColor('#A8A29E')
        self._from_color = QColor('#A8A29E')
        self._target_color = QColor('#A8A29E')
        self._color_p = 1.0

        self._pulse = QVariantAnimation(self)
        self._pulse.setStartValue(0.0)
        self._pulse.setEndValue(1.0)
        self._pulse.setDuration(1650)
        self._pulse.setLoopCount(-1)
        self._pulse.valueChanged.connect(self._on_tick)

        self._color_anim = QVariantAnimation(self)
        self._color_anim.setStartValue(0.0)
        self._color_anim.setEndValue(1.0)
        self._color_anim.setDuration(240)
        self._color_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._color_anim.valueChanged.connect(self._on_color_tick)

    def _on_tick(self, val):
        self._phase = float(val)
        self.update()

    def _on_color_tick(self, val):
        self._color_p = float(val)
        self._color = _lerp_color(self._from_color, self._target_color, self._color_p)
        self.update()

    def set_state(self, active: bool, color: str = None):
        self._active = bool(active)
        new_col = QColor(color) if color else QColor('#10B981' if active else '#A8A29E')
        if new_col != self._target_color:
            self._from_color = QColor(self._color)
            self._target_color = new_col
            self._color_anim.stop()
            self._color_anim.start()
        if self._active:
            if self._pulse.state() != QVariantAnimation.Running:
                self._pulse.start()
        else:
            self._pulse.stop()
            self._phase = 0.0
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        if self._active:
            for offset, base_alpha in ((0.0, 108), (0.5, 76)):
                wave = (self._phase + offset) % 1.0
                halo_r = 3.8 + 4.1 * wave
                halo_col = QColor(self._color)
                halo_col.setAlpha(int(base_alpha * ((1.0 - wave) ** 1.35)))
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(halo_col))
                p.drawEllipse(QPointF(cx, cy), halo_r, halo_r)

        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(self._color))
        p.drawEllipse(QPointF(cx, cy), 3.8, 3.8)
        p.end()


class IconGhostButton(QPushButton):
    """极简无边框圆角图标按钮（亚像素微缩放 + 齿轮微弹性旋转）"""

    def __init__(self, kind='gear', tooltip='', parent=None):
        super().__init__(parent)
        self._kind = kind
        self._hover_p = 0.0
        self._press_p = 0.0
        self.setFixedSize(32, 32)
        self.setCursor(Qt.PointingHandCursor)
        if tooltip:
            self.setToolTip(tooltip)

        self._anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

        self._press_anim = QPropertyAnimation(self, b'pressProgress', self)
        self._press_anim.setDuration(120)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_pp(self):
        return self._press_p

    def _set_pp(self, v):
        self._press_p = float(v)
        self.update()

    pressProgress = Property(float, _get_pp, _set_pp)

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._anim.stop()
        self._anim.setDuration(profile.hover_ms)
        self._anim.setEasingCurve(make_spring_ease(0.7 if self._kind == 'gear' and profile.uses_spring else 0.0))
        self._anim.setStartValue(self._hover_p)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._anim.stop()
        self._anim.setDuration(profile.return_ms)
        self._anim.setEasingCurve(make_ease_out())
        self._anim.setStartValue(self._hover_p)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            profile = current_motion_profile()
            self._press_anim.stop()
            self._press_anim.setDuration(profile.press_ms)
            self._press_anim.setEasingCurve(make_press_ease())
            self._press_anim.setStartValue(self._press_p)
            self._press_anim.setEndValue(1.0)
            self._press_anim.start()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        profile = current_motion_profile()
        self._press_anim.stop()
        self._press_anim.setDuration(profile.return_ms)
        self._press_anim.setEasingCurve(make_return_ease())
        self._press_anim.setStartValue(self._press_p)
        self._press_anim.setEndValue(0.0)
        self._press_anim.start()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0
        profile = current_motion_profile()

        base_s = 1.0 + (profile.compact_hover_scale - 1.0) * self._hover_p
        s = base_s + (profile.compact_pressed_scale - base_s) * self._press_p
        p.save()
        p.translate(cx, cy)
        p.scale(s, s)
        p.translate(-cx, -cy)

        # 悬停胶囊底色
        if self._kind == 'close':
            bg = _lerp_color(QColor(255, 255, 255, 0), QColor('#FDF2F2'), max(self._hover_p, self._press_p))
            fg = _lerp_color(QColor('#78716C'), QColor('#D94B4B'), max(self._hover_p, self._press_p))
        else:
            bg = _lerp_color(QColor(255, 255, 255, 0), QColor('#F2EFEA'), max(self._hover_p, self._press_p))
            fg = _lerp_color(QColor('#78716C'), QColor('#0F172A'), max(self._hover_p, self._press_p))
        if self._press_p > 0.02:
            bg = _lerp_color(bg, bg.darker(105), self._press_p)

        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(bg))
        p.drawRoundedRect(QRectF(3.0, 3.0, w - 6.0, h - 6.0), 8.5, 8.5)

        pen = QPen(fg, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)

        if self._kind == 'gear':
            p.save()
            p.translate(cx, cy)
            p.rotate(60.0 * self._hover_p + 18.0 * self._press_p)
            # 极简 6 齿精密齿轮
            p.drawEllipse(QPointF(0, 0), 3.1, 3.1)
            p.drawEllipse(QPointF(0, 0), 6.2, 6.2)
            for i in range(6):
                ang = math.radians(i * 60)
                p.drawLine(
                    QPointF(math.cos(ang) * 6.2, math.sin(ang) * 6.2),
                    QPointF(math.cos(ang) * 8.4, math.sin(ang) * 8.4),
                )
            p.restore()
        elif self._kind == 'minimize':
            p.drawLine(QPointF(cx - 5.5, cy), QPointF(cx + 5.5, cy))
        elif self._kind == 'close':
            d = 4.6
            p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            p.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))
        p.restore()
        p.end()


class AnimatedModeCard(QFrame):
    """高质感自绘模式卡片：支持 vertical 双列卡与 horizontal 通栏宽卡，60fps 动效"""

    clicked = Signal(str)

    def __init__(self, mode_key, title, desc, layout_style='vertical', parent=None):
        super().__init__(parent)
        self.mode_key = mode_key
        self._title = title
        self._desc = desc
        self._layout_style = layout_style
        self._selected = False
        self._hover_p = 0.0
        self._select_p = 0.0
        self._press_p = 0.0

        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(88 if layout_style == 'horizontal' else 134)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(180)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._select_anim = QPropertyAnimation(self, b'selectProgress', self)
        self._select_anim.setDuration(240)
        self._select_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._press_anim = QPropertyAnimation(self, b'pressProgress', self)
        self._press_anim.setDuration(110)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_sp(self):
        return self._select_p

    def _set_sp(self, v):
        self._select_p = float(v)
        self.update()

    selectProgress = Property(float, _get_sp, _set_sp)

    def _get_pp(self):
        return self._press_p

    def _set_pp(self, v):
        self._press_p = float(v)
        self.update()

    pressProgress = Property(float, _get_pp, _set_pp)

    def set_selected(self, selected, animate=True):
        selected = bool(selected)
        if not animate:
            self._selected = selected
            self._select_anim.stop()
            self._select_p = 1.0 if selected else 0.0
            self.update()
            return
        if self._selected == selected and self._select_anim.state() != QPropertyAnimation.Running:
            self._select_p = 1.0 if selected else 0.0
            self.update()
            return
        profile = current_motion_profile()
        self._selected = selected
        self._select_anim.stop()
        self._select_anim.setDuration(profile.selection_ms)
        self._select_anim.setEasingCurve(make_ease_out())
        self._select_anim.setStartValue(self._select_p)
        self._select_anim.setEndValue(1.0 if selected else 0.0)
        self._select_anim.start()

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.hover_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.return_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            profile = current_motion_profile()
            self._press_anim.stop()
            self._press_anim.setDuration(profile.press_ms)
            self._press_anim.setEasingCurve(make_press_ease())
            self._press_anim.setStartValue(self._press_p)
            self._press_anim.setEndValue(1.0)
            self._press_anim.start()
            self.clicked.emit(self.mode_key)
            event.accept()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        profile = current_motion_profile()
        self._press_anim.stop()
        self._press_anim.setDuration(profile.return_ms)
        self._press_anim.setEasingCurve(make_ease_out())
        self._press_anim.setStartValue(self._press_p)
        self._press_anim.setEndValue(0.0)
        self._press_anim.start()
        super().mouseReleaseEvent(event)

    def _draw_icon(self, p: QPainter, cx: float, cy: float, color: QColor):
        pen = QPen(color, 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)

        if self.mode_key == 'fullscreen':
            # 极简宽屏显示器 + 底部底座
            p.drawRoundedRect(QRectF(cx - 12, cy - 9, 24, 15), 3.0, 3.0)
            p.drawLine(QPointF(cx - 5, cy + 9.5), QPointF(cx + 5, cy + 9.5))
            p.drawLine(QPointF(cx, cy + 6.0), QPointF(cx, cy + 9.5))
        elif self.mode_key == 'window':
            # 精致应用窗口 + 顶栏三圆点
            p.drawRoundedRect(QRectF(cx - 11.5, cy - 9.5, 23, 19), 3.5, 3.5)
            p.drawLine(QPointF(cx - 11.5, cy - 3.5), QPointF(cx + 11.5, cy - 3.5))
            p.setBrush(QBrush(color))
            p.setPen(Qt.NoPen)
            for dx in (-7.5, -4.0, -0.5):
                p.drawEllipse(QPointF(cx + dx, cy - 6.5), 1.1, 1.1)
        else:
            # 选区取景框（四角折线 + 内部细虚线）
            dash_pen = QPen(QColor(color.red(), color.green(), color.blue(), 130), 1.2, Qt.DashLine)
            p.setPen(dash_pen)
            p.drawRect(QRectF(cx - 9, cy - 8, 18, 16))
            p.setPen(pen)
            x1, y1, x2, y2, L = cx - 11, cy - 9.5, cx + 11, cy + 9.5, 5.0
            for seg in [
                (x1, y1, x1 + L, y1), (x1, y1, x1, y1 + L),
                (x2, y1, x2 - L, y1), (x2, y1, x2, y1 + L),
                (x1, y2, x1 + L, y2), (x1, y2, x1, y2 - L),
                (x2, y2, x2 - L, y2), (x2, y2, x2, y2 - L),
            ]:
                p.drawLine(QPointF(seg[0], seg[1]), QPointF(seg[2], seg[3]))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        w, h = float(self.width()), float(self.height())
        profile = current_motion_profile()
        press_p = max(0.0, self._press_p)
        scale = min(1.0, 1.0 + (profile.pressed_scale - 1.0) * press_p)
        lift = profile.hover_lift * self._hover_p + profile.press_offset * press_p

        p.save()
        p.translate(w / 2.0, h / 2.0)
        p.scale(scale, scale)
        p.translate(-w / 2.0, -h / 2.0)

        rect = QRectF(4.0, 4.5 + lift, w - 8.0, h - 9.0)

        # 悬停/选中柔和底部阴影
        sh_alpha = int(max(3.0, 9.0 + 14.0 * self._hover_p + 12.0 * self._select_p - 8.0 * press_p))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor(24, 20, 18, sh_alpha)))
        p.drawRoundedRect(rect.translated(0, 2.5 - 1.0 * press_p), 16, 16)

        # 卡片渐变背景（未选中纯白，选中淡柔狐腹暖杏渐变）
        bg_top = _lerp_color(QColor('#FFFFFF'), QColor('#FFFAF5'), self._select_p)
        bg_bot = _lerp_color(
            _lerp_color(QColor('#FFFFFF'), QColor('#F8F6F3'), self._hover_p),
            QColor('#FDF5EE'),
            self._select_p,
        )
        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        grad.setColorAt(0.0, bg_top)
        grad.setColorAt(1.0, bg_bot)

        border_col = _lerp_color(
            _lerp_color(QColor('#EAE6E1'), QColor('#F1C6A5'), self._hover_p),
            QColor('#DC7B45'),
            self._select_p,
        )
        border_w = 1.2 + 0.6 * self._select_p
        p.setBrush(QBrush(grad))
        p.setPen(QPen(border_col, border_w))
        p.drawRoundedRect(rect, 16, 16)

        pill_bg = _lerp_color(
            _lerp_color(QColor('#F2EFEA'), QColor('#E7E2DC'), self._hover_p),
            QColor('#DC7B45'),
            self._select_p,
        )
        icon_fg = _lerp_color(QColor('#44403C'), QColor('#FFFFFF'), self._select_p)
        title_col = _lerp_color(QColor('#0F172A'), QColor('#944A24'), self._select_p * 0.45)
        icon_scale = 1.0 + 0.06 * self._hover_p - 0.04 * press_p

        if self._layout_style == 'horizontal':
            icon_cx = rect.left() + 40
            icon_cy = rect.center().y()
            p.save()
            p.translate(icon_cx, icon_cy)
            p.scale(icon_scale, icon_scale)
            p.translate(-icon_cx, -icon_cy)
            pill = QRectF(icon_cx - 22, icon_cy - 22, 44, 44)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(pill_bg))
            p.drawRoundedRect(pill, 13, 13)
            self._draw_icon(p, icon_cx, icon_cy, icon_fg)
            p.restore()

            text_x = rect.left() + 76
            text_w = max(80.0, rect.width() - 124.0)
            p.setPen(QPen(title_col))
            p.setFont(ui_font(11.0, QFont.Bold))
            p.drawText(QRectF(text_x, rect.center().y() - 21, text_w, 24), Qt.AlignVCenter | Qt.AlignLeft, self._title)

            p.setPen(QPen(QColor('#78716C')))
            p.setFont(ui_font(9.5, QFont.Medium))
            p.drawText(QRectF(text_x, rect.center().y() + 2, text_w, 20), Qt.AlignVCenter | Qt.AlignLeft, self._desc)

            # 右侧选中指示圆环 + 渐进描边对勾
            chk_cx, chk_cy = rect.right() - 26, rect.center().y()
            chk_r = 9.0
            if self._select_p > 0.05:
                c_fill = _lerp_color(QColor('#FFFFFF'), QColor('#DC7B45'), self._select_p)
                p.setPen(QPen(_lerp_color(QColor('#DDD7D0'), QColor('#DC7B45'), self._select_p), 1.5))
                p.setBrush(QBrush(c_fill))
                p.drawEllipse(QPointF(chk_cx, chk_cy), chk_r, chk_r)
                tick_p = (self._select_p - 0.25) / 0.75
                if tick_p > 0.02:
                    draw_animated_checkmark(p, chk_cx, chk_cy, 1.0, tick_p, QColor(255, 255, 255, 255), 1.8)
            else:
                p.setPen(QPen(_lerp_color(QColor('#DDD7D0'), QColor('#F1C6A5'), self._hover_p), 1.5))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(chk_cx, chk_cy), chk_r, chk_r)
        else:
            # 垂直双列卡：右上角柔狐橙对勾徽标 + 居中 46x46 图标胶囊 + 居中标题描述
            if self._select_p > 0.05:
                chk_cx, chk_cy = rect.right() - 16, rect.top() + 16
                chk_r = 8.0 * min(1.0, self._select_p * 1.15)
                dot_c = QColor('#DC7B45')
                dot_c.setAlpha(int(255 * min(1.0, self._select_p * 1.3)))
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(dot_c))
                p.drawEllipse(QPointF(chk_cx, chk_cy), chk_r, chk_r)
                tick_p = (self._select_p - 0.28) / 0.72
                if tick_p > 0.02:
                    draw_animated_checkmark(p, chk_cx, chk_cy, 0.85, tick_p, QColor(255, 255, 255, 255), 1.7)

            icon_cx = rect.center().x()
            icon_cy = rect.top() + 38
            p.save()
            p.translate(icon_cx, icon_cy)
            p.scale(icon_scale, icon_scale)
            p.translate(-icon_cx, -icon_cy)
            pill = QRectF(icon_cx - 23, icon_cy - 23, 46, 46)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(pill_bg))
            p.drawRoundedRect(pill, 14, 14)

            self._draw_icon(p, icon_cx, icon_cy, icon_fg)
            p.restore()

            p.setPen(QPen(title_col))
            p.setFont(ui_font(11.0, QFont.Bold))
            p.drawText(QRectF(rect.left() + 8, rect.top() + 70, rect.width() - 16, 24), Qt.AlignCenter, self._title)

            p.setPen(QPen(QColor('#78716C')))
            p.setFont(ui_font(9.5, QFont.Medium))
            p.drawText(QRectF(rect.left() + 8, rect.top() + 95, rect.width() - 16, 20), Qt.AlignCenter, self._desc)
        p.restore()
        p.end()


class AnimatedNavButton(QFrame):
    """设置侧栏极简导航按钮（完整 5 图标 + 平滑选中/悬停微移与按压反馈）"""

    clicked = Signal()

    def __init__(self, icon_type, text, parent=None):
        super().__init__(parent)
        self._icon_type = icon_type
        self._text = text
        self._selected = False
        self._external_indicator = False
        self._hover_p = 0.0
        self._select_p = 0.0
        self._press_p = 0.0

        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(42)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(150)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._select_anim = QPropertyAnimation(self, b'selectProgress', self)
        self._select_anim.setDuration(200)
        self._select_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._press_anim = QPropertyAnimation(self, b'pressProgress', self)
        self._press_anim.setDuration(100)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

    def set_external_indicator(self, enabled: bool):
        self._external_indicator = bool(enabled)
        self.update()

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_sp(self):
        return self._select_p

    def _set_sp(self, v):
        self._select_p = float(v)
        self.update()

    selectProgress = Property(float, _get_sp, _set_sp)

    def _get_pp(self):
        return self._press_p

    def _set_pp(self, v):
        self._press_p = float(v)
        self.update()

    pressProgress = Property(float, _get_pp, _set_pp)

    def set_selected(self, selected, animate=True):
        self._selected = bool(selected)
        if not animate:
            self._select_anim.stop()
            self._select_p = 1.0 if self._selected else 0.0
            self.update()
            return
        profile = current_motion_profile()
        self._select_anim.stop()
        self._select_anim.setDuration(profile.selection_ms)
        self._select_anim.setEasingCurve(make_ease_out())
        self._select_anim.setStartValue(self._select_p)
        self._select_anim.setEndValue(1.0 if self._selected else 0.0)
        self._select_anim.start()

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.hover_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.return_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            profile = current_motion_profile()
            self._press_anim.stop()
            self._press_anim.setDuration(profile.press_ms)
            self._press_anim.setEasingCurve(make_press_ease())
            self._press_anim.setStartValue(self._press_p)
            self._press_anim.setEndValue(1.0)
            self._press_anim.start()
            self.clicked.emit()
            event.accept()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        profile = current_motion_profile()
        self._press_anim.stop()
        self._press_anim.setDuration(profile.return_ms)
        self._press_anim.setEasingCurve(make_return_ease())
        self._press_anim.setStartValue(self._press_p)
        self._press_anim.setEndValue(0.0)
        self._press_anim.start()
        super().mouseReleaseEvent(event)

    def _draw_icon(self, p: QPainter, cx: float, cy: float, color: QColor):
        pen = QPen(color, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)

        if self._icon_type == 'provider':
            # 星芒 / AI 节点图标
            path = QPainterPath()
            path.moveTo(cx, cy - 7)
            path.quadTo(cx, cy, cx + 7, cy)
            path.quadTo(cx, cy, cx, cy + 7)
            path.quadTo(cx, cy, cx - 7, cy)
            path.quadTo(cx, cy, cx, cy - 7)
            p.drawPath(path)
        elif self._icon_type == 'ui':
            # 图层叠加图标
            p.drawRoundedRect(QRectF(cx - 7, cy - 6.5, 14, 10), 2.5, 2.5)
            p.drawLine(QPointF(cx - 5, cy + 6.5), QPointF(cx + 5, cy + 6.5))
        elif self._icon_type == 'perf':
            # 极速闪电/仪表图标
            p.drawArc(QRectF(cx - 7, cy - 5, 14, 14), 20 * 16, 140 * 16)
            p.drawLine(QPointF(cx, cy + 2), QPointF(cx + 4.5, cy - 3.5))
        elif self._icon_type == 'about':
            # 圆形信息图标
            p.drawEllipse(QPointF(cx, cy), 6.8, 6.8)
            p.drawLine(QPointF(cx, cy - 0.5), QPointF(cx, cy + 3.4))
            p.setBrush(QBrush(color))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(cx, cy - 3.3), 1.0, 1.0)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
        else:
            # 滑块预设图标
            for dy, kx in ((-4.5, -2.5), (0.0, 3.0), (4.5, -1.0)):
                p.drawLine(QPointF(cx - 6.5, cy + dy), QPointF(cx + 6.5, cy + dy))
                p.setBrush(QBrush(color))
                p.drawEllipse(QPointF(cx + kx, cy + dy), 1.8, 1.8)
                p.setBrush(Qt.NoBrush)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())

        if self._external_indicator:
            hover_alpha = self._hover_p * max(0.0, 1.0 - self._select_p)
            if hover_alpha > 0.01:
                bg = QColor(242, 239, 234, int(235 * hover_alpha))
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(bg))
                p.drawRoundedRect(QRectF(0, 1, w, h - 2), 10, 10)
        else:
            bg = _lerp_color(
                _lerp_color(QColor(255, 255, 255, 0), QColor('#F2EFEA'), self._hover_p),
                QColor('#FDF5EE'),
                self._select_p,
            )
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(bg))
            p.drawRoundedRect(QRectF(0, 1, w, h - 2), 10, 10)

            # 左侧竖向微胶囊指示条
            if self._select_p > 0.05:
                bar_h = 18.0 * self._select_p
                ind_col = QColor('#DC7B45')
                ind_col.setAlpha(int(255 * self._select_p))
                p.setBrush(QBrush(ind_col))
                p.drawRoundedRect(QRectF(3, (h - bar_h) / 2.0, 3.0, bar_h), 1.5, 1.5)

        fg = _lerp_color(
            _lerp_color(QColor('#78716C'), QColor('#44403C'), self._hover_p),
            QColor('#B55E31'),
            self._select_p,
        )
        shift_x = 3.2 * self._hover_p * (1.0 - 0.3 * self._select_p) - 0.8 * self._press_p
        press_s = 1.0 - 0.02 * self._press_p
        p.save()
        p.translate(w / 2.0, h / 2.0)
        p.scale(press_s, press_s)
        p.translate(-w / 2.0, -h / 2.0)

        self._draw_icon(p, 22.0 + shift_x, h / 2.0, fg)

        p.setPen(QPen(fg))
        weight = QFont.Bold if self._select_p > 0.5 else QFont.Medium
        p.setFont(ui_font(10.2, weight))
        p.drawText(QRectF(38.0 + shift_x, 0, max(10.0, w - 44.0 - shift_x), h), Qt.AlignVCenter | Qt.AlignLeft, self._text)
        p.restore()
        p.end()


class AnimatedPrimaryButton(QPushButton):
    """60fps 自绘狐橙主 CTA 按钮（平滑按压缩放 + 悬停斜光扫掠 + 平滑主色/警戒色插值）"""

    def __init__(self, text='', variant='primary', radius=12, parent=None):
        super().__init__(text, parent)
        self._variant = variant
        self._radius = float(radius)
        self._hover_p = 0.0
        self._press_p = 0.0
        self._danger_p = 1.0 if variant == 'danger' else 0.0
        self._sheen_p = -1.0
        self.setCursor(Qt.PointingHandCursor)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(170)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._press_anim = QPropertyAnimation(self, b'pressProgress', self)
        self._press_anim.setDuration(105)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._danger_anim = QPropertyAnimation(self, b'dangerProgress', self)
        self._danger_anim.setDuration(240)
        self._danger_anim.setEasingCurve(QEasingCurve.OutQuart)

        self._sheen_anim = QPropertyAnimation(self, b'sheenProgress', self)
        self._sheen_anim.setDuration(360)
        self._sheen_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._sheen_anim.finished.connect(self._reset_sheen)

    def _reset_sheen(self):
        self._sheen_p = -1.0
        self.update()

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_pp(self):
        return self._press_p

    def _set_pp(self, v):
        self._press_p = float(v)
        self.update()

    pressProgress = Property(float, _get_pp, _set_pp)

    def _get_dp(self):
        return self._danger_p

    def _set_dp(self, v):
        self._danger_p = float(v)
        self.update()

    dangerProgress = Property(float, _get_dp, _set_dp)

    def _get_shp(self):
        return self._sheen_p

    def _set_shp(self, v):
        self._sheen_p = float(v)
        self.update()

    sheenProgress = Property(float, _get_shp, _set_shp)

    def set_variant(self, variant: str, animate=True):
        self._variant = variant
        target = 1.0 if variant == 'danger' else 0.0
        if not animate:
            self._danger_anim.stop()
            self._danger_p = target
            self.update()
            return
        self._danger_anim.stop()
        self._danger_anim.setDuration(current_motion_profile().selection_ms)
        self._danger_anim.setEasingCurve(make_ease_out())
        self._danger_anim.setStartValue(self._danger_p)
        self._danger_anim.setEndValue(target)
        self._danger_anim.start()

    def sizeHint(self):
        fm = self.fontMetrics()
        w = max(88, fm.horizontalAdvance(self.text().replace('&', '')) + 38)
        h = max(36, fm.height() + 18)
        return QSize(w, h)

    def minimumSizeHint(self):
        return self.sizeHint()

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.hover_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        if profile.enable_sheen and self.isEnabled() and self.isVisible() and not is_headless_or_hidden(self):
            self._sheen_anim.stop()
            self._sheen_anim.setStartValue(-0.2)
            self._sheen_anim.setEndValue(1.2)
            self._sheen_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.return_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            profile = current_motion_profile()
            self._press_anim.stop()
            self._press_anim.setDuration(profile.press_ms)
            self._press_anim.setEasingCurve(make_press_ease())
            self._press_anim.setStartValue(self._press_p)
            self._press_anim.setEndValue(1.0)
            self._press_anim.start()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        profile = current_motion_profile()
        self._press_anim.stop()
        self._press_anim.setDuration(profile.return_ms)
        self._press_anim.setEasingCurve(make_ease_out())
        self._press_anim.setStartValue(self._press_p)
        self._press_anim.setEndValue(0.0)
        self._press_anim.start()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        profile = current_motion_profile()

        press_p = max(0.0, self._press_p)
        scale = min(1.0, 1.0 + (profile.pressed_scale - 1.0) * press_p)
        lift = (profile.hover_lift * 0.55) * self._hover_p + profile.press_offset * press_p

        p.save()
        p.translate(w / 2.0, h / 2.0)
        p.scale(scale, scale)
        p.translate(-w / 2.0, -h / 2.0)

        rect = QRectF(2.5, 2.5 + lift, w - 5.0, h - 5.5)

        if not self.isEnabled():
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor('#DDD7D0')))
            p.drawRoundedRect(rect, self._radius, self._radius)
            p.setPen(QPen(QColor('#FFFFFF')))
            p.setFont(self.font())
            p.drawText(rect, Qt.AlignCenter, self.text())
            p.restore()
            p.end()
            return

        # 柔和狐毛橙 / 朱红投影（随按压渐弱）
        sh_alpha = int((38 + 26 * self._hover_p) * (1.0 - 0.65 * self._press_p))
        sh_col = _lerp_color(QColor(220, 123, 69, sh_alpha), QColor(217, 75, 75, sh_alpha), self._danger_p)
        if sh_alpha > 2:
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(sh_col))
            p.drawRoundedRect(rect.translated(0, 1.8 * (1.0 - 0.6 * self._press_p)), self._radius, self._radius)

        # 主渐变色插值 + 平滑按压变深
        p_left = _lerp_color(QColor('#E8925E'), QColor('#ED9E6E'), self._hover_p)
        p_right = _lerp_color(QColor('#DC7B45'), QColor('#E8925E'), self._hover_p)
        d_left = _lerp_color(QColor('#E56363'), QColor('#EC7D7D'), self._hover_p)
        d_right = _lerp_color(QColor('#D94B4B'), QColor('#E56363'), self._hover_p)

        c_left = _lerp_color(p_left, d_left, self._danger_p)
        c_right = _lerp_color(p_right, d_right, self._danger_p)
        press_target = _lerp_color(QColor('#B55E31'), QColor('#B83636'), self._danger_p)
        c_left = _lerp_color(c_left, press_target, self._press_p)
        c_right = _lerp_color(c_right, press_target, self._press_p)

        lg = QLinearGradient(rect.topLeft(), rect.topRight())
        lg.setColorAt(0.0, c_left)
        lg.setColorAt(1.0, c_right)

        border_col = _lerp_color(QColor('#DC7B45'), QColor('#D94B4B'), self._danger_p)
        p.setBrush(QBrush(lg))
        p.setPen(QPen(border_col, 1.0))
        p.drawRoundedRect(rect, self._radius, self._radius)

        # 悬停柔光斜向扫掠
        if -0.15 <= self._sheen_p <= 1.15:
            clip = QPainterPath()
            clip.addRoundedRect(rect, self._radius, self._radius)
            p.save()
            p.setClipPath(clip)
            band_w = max(28.0, rect.width() * 0.28)
            sx = rect.left() - band_w + (rect.width() + band_w * 2.0) * self._sheen_p
            sheen = QLinearGradient(sx, rect.top(), sx + band_w, rect.bottom())
            sheen.setColorAt(0.0, QColor(255, 255, 255, 0))
            sheen.setColorAt(0.5, QColor(255, 255, 255, 44))
            sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(sheen))
            p.drawRect(rect)
            p.restore()

        # 顶部细微高光
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 65), 1.0))
        p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), max(1.0, self._radius - 1.0), max(1.0, self._radius - 1.0))

        p.setPen(QPen(QColor('#FFFFFF')))
        p.setFont(self.font())
        p.drawText(rect, Qt.AlignCenter, self.text())
        p.restore()
        p.end()


class AnimatedSecondaryButton(QPushButton):
    """60fps 自绘次要按钮（支持 outline / chip / ghost / danger_ghost / accent_soft）"""

    def __init__(self, text='', variant='outline', radius=10, parent=None):
        super().__init__(text, parent)
        self._variant = variant
        self._radius = float(radius)
        self._active = False
        self._hover_p = 0.0
        self._active_p = 0.0
        self._press_p = 0.0
        self.setCursor(Qt.PointingHandCursor)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(150)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._active_anim = QPropertyAnimation(self, b'activeProgress', self)
        self._active_anim.setDuration(180)
        self._active_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._press_anim = QPropertyAnimation(self, b'pressProgress', self)
        self._press_anim.setDuration(105)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_ap(self):
        return self._active_p

    def _set_ap(self, v):
        self._active_p = float(v)
        self.update()

    activeProgress = Property(float, _get_ap, _set_ap)

    def _get_pp(self):
        return self._press_p

    def _set_pp(self, v):
        self._press_p = float(v)
        self.update()

    pressProgress = Property(float, _get_pp, _set_pp)

    def set_active(self, active: bool, animate=True):
        self._active = bool(active)
        target = 1.0 if self._active else 0.0
        if not animate:
            self._active_anim.stop()
            self._active_p = target
            self.update()
            return
        self._active_anim.stop()
        self._active_anim.setDuration(current_motion_profile().selection_ms)
        self._active_anim.setEasingCurve(make_ease_out())
        self._active_anim.setStartValue(self._active_p)
        self._active_anim.setEndValue(target)
        self._active_anim.start()

    def sizeHint(self):
        fm = self.fontMetrics()
        pad_x = 18 if self._variant == 'ghost' else (20 if self._variant == 'chip' else 30)
        w = max(54, fm.horizontalAdvance(self.text().replace('&', '')) + pad_x)
        h = max(26, fm.height() + 12)
        return QSize(w, h)

    def minimumSizeHint(self):
        return self.sizeHint()

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.hover_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.return_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            profile = current_motion_profile()
            self._press_anim.stop()
            self._press_anim.setDuration(profile.press_ms)
            self._press_anim.setEasingCurve(make_press_ease())
            self._press_anim.setStartValue(self._press_p)
            self._press_anim.setEndValue(1.0)
            self._press_anim.start()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        profile = current_motion_profile()
        self._press_anim.stop()
        self._press_anim.setDuration(profile.return_ms)
        self._press_anim.setEasingCurve(make_ease_out())
        self._press_anim.setStartValue(self._press_p)
        self._press_anim.setEndValue(0.0)
        self._press_anim.start()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        rect = QRectF(2.0, 2.0, max(1.0, w - 4.0), max(1.0, h - 4.0))

        if not self.isEnabled():
            p.setBrush(QBrush(QColor('#F8F6F3')))
            p.setPen(QPen(QColor('#EAE6E1'), 1.0))
            p.drawRoundedRect(rect, self._radius, self._radius)
            p.setPen(QPen(QColor('#A8A29E')))
            p.setFont(self.font())
            p.drawText(rect, Qt.AlignCenter, self.text())
            p.end()
            return

        profile = current_motion_profile()
        press_p = max(0.0, self._press_p)
        scale = min(1.0, 1.0 + (profile.pressed_scale - 1.0) * press_p)
        p.save()
        p.translate(w / 2.0, h / 2.0)
        p.scale(scale, scale)
        p.translate(-w / 2.0, -h / 2.0)

        v = self._variant
        if v == 'ghost':
            bg = _lerp_color(QColor(255, 255, 255, 0), QColor('#F2EFEA'), self._hover_p)
            bdr = QColor(0, 0, 0, 0)
            fg = _lerp_color(QColor('#78716C'), QColor('#0F172A'), self._hover_p)
        elif v == 'danger_ghost':
            bg = _lerp_color(QColor('#FDF2F2'), QColor('#FCE6E6'), self._hover_p)
            bdr = _lerp_color(QColor('#F5C2C2'), QColor('#EFA8A8'), self._hover_p)
            fg = _lerp_color(QColor('#D94B4B'), QColor('#B83636'), self._hover_p)
        elif v == 'accent_soft':
            bg = _lerp_color(QColor('#FDF5EE'), QColor('#F8E5D4'), self._hover_p)
            bdr = _lerp_color(QColor('#F5D8C0'), QColor('#F1C6A5'), self._hover_p)
            fg = QColor('#B55E31')
        elif v == 'chip':
            bg = _lerp_color(
                _lerp_color(QColor('#F8F6F3'), QColor('#FFFAF5'), self._hover_p),
                QColor('#FDF5EE'),
                self._active_p,
            )
            bdr = _lerp_color(
                _lerp_color(QColor('#EAE6E1'), QColor('#F1C6A5'), self._hover_p),
                QColor('#DC7B45'),
                self._active_p,
            )
            fg = _lerp_color(
                _lerp_color(QColor('#44403C'), QColor('#DC7B45'), self._hover_p),
                QColor('#B55E31'),
                self._active_p,
            )
        else:  # outline
            bg = _lerp_color(
                _lerp_color(QColor('#FFFFFF'), QColor('#FFFAF5'), self._hover_p),
                QColor('#FDF5EE'),
                self._active_p,
            )
            bdr = _lerp_color(
                _lerp_color(QColor('#DDD7D0'), QColor('#DC7B45'), self._hover_p),
                QColor('#DC7B45'),
                self._active_p,
            )
            fg = _lerp_color(
                _lerp_color(QColor('#44403C'), QColor('#DC7B45'), self._hover_p),
                QColor('#B55E31'),
                self._active_p,
            )

        if self._press_p > 0.01 and v != 'ghost':
            bg = _lerp_color(bg, bg.darker(105), self._press_p)

        p.setBrush(QBrush(bg))
        if bdr.alpha() > 0:
            p.setPen(QPen(bdr, 1.0))
        else:
            p.setPen(Qt.NoPen)
        p.drawRoundedRect(rect, self._radius, self._radius)

        p.setPen(QPen(fg))
        p.setFont(self.font())
        align = (Qt.AlignVCenter | Qt.AlignLeft) if v == 'ghost' else Qt.AlignCenter
        text_rect = rect.adjusted(8, 0, -8, 0) if v == 'ghost' else rect
        p.drawText(text_rect, align, self.text())
        p.restore()
        p.end()


class AnimatedSegmentedControl(QWidget):
    """macOS 风格滑动胶囊分段切换器（60fps 弹性滑块 + 悬停微亮提示）"""

    changed = Signal(str)

    def __init__(self, options, current_key=None, parent=None, height=44, font_size=10.0, radius=12.0):
        super().__init__(parent)
        self._options = list(options)
        self._keys = [k for k, _ in self._options]
        idx = self._keys.index(current_key) if current_key in self._keys else 0
        self._current_idx = idx
        self._thumb_pos = float(idx)
        self._hover_idx = -1
        self._hover_p = 0.0
        self._font_size = float(font_size)
        self._radius = float(radius)
        self._pad = 3.0 if height <= 34 else 4.0

        self.setFixedHeight(int(height))
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)

        self._anim = QPropertyAnimation(self, b'thumbPos', self)
        self._anim.setDuration(240)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

        self._hover_anim = QPropertyAnimation(self, b'hoverFade', self)
        self._hover_anim.setDuration(140)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_tp(self):
        return self._thumb_pos

    def _set_tp(self, v):
        self._thumb_pos = float(v)
        self.update()

    thumbPos = Property(float, _get_tp, _set_tp)

    def _get_hf(self):
        return self._hover_p

    def _set_hf(self, v):
        self._hover_p = float(v)
        self.update()

    hoverFade = Property(float, _get_hf, _set_hf)

    def current_key(self) -> str:
        if 0 <= self._current_idx < len(self._keys):
            return self._keys[self._current_idx]
        return ''

    def set_current(self, key: str, animate=True):
        if key not in self._keys:
            return
        idx = self._keys.index(key)
        self._current_idx = idx
        if not animate:
            self._anim.stop()
            self._thumb_pos = float(idx)
            self.update()
            return
        profile = current_motion_profile()
        self._anim.stop()
        self._anim.setDuration(profile.selection_ms)
        self._anim.setEasingCurve(make_spring_ease(0.7 if profile.uses_spring else 0.0))
        self._anim.setStartValue(self._thumb_pos)
        self._anim.setEndValue(float(idx))
        self._anim.start()

    def _index_at(self, x: float) -> int:
        n = max(1, len(self._options))
        seg_w = max(1.0, (self.width() - 2.0 * self._pad) / n)
        idx = int((x - self._pad) / seg_w)
        return max(0, min(n - 1, idx))

    def mouseMoveEvent(self, event):
        idx = self._index_at(event.position().x())
        if idx != self._hover_idx:
            self._hover_idx = idx
            self._hover_anim.stop()
            self._hover_anim.setStartValue(self._hover_p)
            self._hover_anim.setEndValue(1.0 if idx >= 0 else 0.0)
            self._hover_anim.start()
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._hover_idx = -1
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._options:
            idx = self._index_at(event.position().x())
            key = self._keys[idx]
            if idx != self._current_idx:
                self.set_current(key, animate=True)
                self.changed.emit(key)
            event.accept()
            return
        super().mousePressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        n = max(1, len(self._options))

        # 暖石底轨
        p.setPen(QPen(QColor('#EAE6E1'), 1.0))
        p.setBrush(QBrush(QColor('#F2EFEA')))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), self._radius, self._radius)

        pad = self._pad
        inner_r = max(4.0, self._radius - pad + 0.5)
        seg_w = (w - 2.0 * pad) / n

        # 悬停未选中项柔亮背板
        if self._hover_idx >= 0 and self._hover_idx != self._current_idx and self._hover_p > 0.02:
            hov_rect = QRectF(pad + self._hover_idx * seg_w + 1.0, pad + 1.0, max(4.0, seg_w - 2.0), h - 2.0 * pad - 2.0)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(255, 255, 255, int(110 * self._hover_p))))
            p.drawRoundedRect(hov_rect, max(3.0, inner_r - 1.0), max(3.0, inner_r - 1.0))

        # 运动中段轻微果冻拉伸
        travel_delta = abs(self._thumb_pos - round(self._thumb_pos))
        stretch_x = min(6.0, travel_delta * 10.0)
        thumb_x = max(pad - 1.0, min(w - pad - seg_w + 1.0, pad + seg_w * self._thumb_pos - stretch_x * 0.5))
        thumb_rect = QRectF(thumb_x, pad, seg_w + stretch_x, h - 2.0 * pad)

        # 滑块柔和投影
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor(24, 20, 18, 22)))
        p.drawRoundedRect(thumb_rect.translated(0, 1.0), inner_r, inner_r)

        # 纯白浮起滑块
        p.setBrush(QBrush(QColor('#FFFFFF')))
        p.setPen(QPen(QColor('#EAE6E1'), 1.0))
        p.drawRoundedRect(thumb_rect, inner_r, inner_r)

        # 各段文本
        for i, (_key, label) in enumerate(self._options):
            seg_rect = QRectF(pad + i * seg_w, pad, seg_w, h - 2.0 * pad)
            active_w = max(0.0, 1.0 - abs(self._thumb_pos - i))
            hover_w = self._hover_p if i == self._hover_idx else 0.0
            base_col = _lerp_color(QColor('#78716C'), QColor('#44403C'), hover_w)
            fg = _lerp_color(base_col, QColor('#B55E31'), active_w)
            p.setPen(QPen(fg))
            font = ui_font(self._font_size, QFont.Bold if active_w > 0.45 else QFont.Medium)
            p.setFont(font)
            p.drawText(seg_rect, Qt.AlignCenter, label)
        p.end()


class AnimatedPresetCard(QFrame):
    """高质感自绘预设卡片：60fps 悬停/按压/选中动效 + 矢量图标 + 推荐徽标 + 参数胶囊"""

    clicked = Signal(str)

    def __init__(self, preset_key, title, desc, detail='', recommended=False, parent=None):
        super().__init__(parent)
        self.preset_key = preset_key
        self._title = title
        self._desc = desc
        self._detail = detail
        self._recommended = recommended
        self._selected = False
        self._hover_p = 0.0
        self._select_p = 0.0
        self._press_p = 0.0

        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(96)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(170)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._select_anim = QPropertyAnimation(self, b'selectProgress', self)
        self._select_anim.setDuration(220)
        self._select_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._press_anim = QPropertyAnimation(self, b'pressProgress', self)
        self._press_anim.setDuration(105)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_sp(self):
        return self._select_p

    def _set_sp(self, v):
        self._select_p = float(v)
        self.update()

    selectProgress = Property(float, _get_sp, _set_sp)

    def _get_pp(self):
        return self._press_p

    def _set_pp(self, v):
        self._press_p = float(v)
        self.update()

    pressProgress = Property(float, _get_pp, _set_pp)

    def set_selected(self, selected: bool, animate=True):
        selected = bool(selected)
        if not animate:
            self._selected = selected
            self._select_anim.stop()
            self._select_p = 1.0 if selected else 0.0
            self.update()
            return
        profile = current_motion_profile()
        self._selected = selected
        self._select_anim.stop()
        self._select_anim.setDuration(profile.selection_ms)
        self._select_anim.setEasingCurve(make_ease_out())
        self._select_anim.setStartValue(self._select_p)
        self._select_anim.setEndValue(1.0 if selected else 0.0)
        self._select_anim.start()

    def is_selected(self) -> bool:
        return self._selected

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.hover_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.return_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            profile = current_motion_profile()
            self._press_anim.stop()
            self._press_anim.setDuration(profile.press_ms)
            self._press_anim.setEasingCurve(make_press_ease())
            self._press_anim.setStartValue(self._press_p)
            self._press_anim.setEndValue(1.0)
            self._press_anim.start()
            self.clicked.emit(self.preset_key)
            event.accept()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        profile = current_motion_profile()
        self._press_anim.stop()
        self._press_anim.setDuration(profile.return_ms)
        self._press_anim.setEasingCurve(make_ease_out())
        self._press_anim.setStartValue(self._press_p)
        self._press_anim.setEndValue(0.0)
        self._press_anim.start()
        super().mouseReleaseEvent(event)

    def _draw_icon(self, p: QPainter, cx: float, cy: float, color: QColor):
        pen = QPen(color, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        if self.preset_key == 'fast':
            # 极速闪电
            bolt = QPainterPath()
            bolt.moveTo(cx + 1.5, cy - 8.5)
            bolt.lineTo(cx - 5.5, cy + 0.8)
            bolt.lineTo(cx + 0.2, cy + 0.8)
            bolt.lineTo(cx - 1.5, cy + 8.5)
            bolt.lineTo(cx + 5.5, cy - 0.8)
            bolt.lineTo(cx - 0.2, cy - 0.8)
            bolt.closeSubpath()
            p.drawPath(bolt)
        elif self.preset_key == 'balanced':
            # 均衡四角星芒
            star = QPainterPath()
            star.moveTo(cx, cy - 8.5)
            star.quadTo(cx, cy, cx + 8.5, cy)
            star.quadTo(cx, cy, cx, cy + 8.5)
            star.quadTo(cx, cy, cx - 8.5, cy)
            star.quadTo(cx, cy, cx, cy - 8.5)
            p.drawPath(star)
        else:
            # 精细准星
            p.drawEllipse(QPointF(cx, cy), 7.0, 7.0)
            p.drawEllipse(QPointF(cx, cy), 2.3, 2.3)
            for dx1, dy1, dx2, dy2 in (
                (0, -9.5, 0, -5.2), (0, 5.2, 0, 9.5),
                (-9.5, 0, -5.2, 0), (5.2, 0, 9.5, 0),
            ):
                p.drawLine(QPointF(cx + dx1, cy + dy1), QPointF(cx + dx2, cy + dy2))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        profile = current_motion_profile()
        press_p = max(0.0, self._press_p)
        scale = min(1.0, 1.0 + (profile.pressed_scale - 1.0) * press_p)
        lift = profile.hover_lift * 0.7 * self._hover_p + profile.press_offset * press_p

        p.save()
        p.translate(w / 2.0, h / 2.0)
        p.scale(scale, scale)
        p.translate(-w / 2.0, -h / 2.0)

        rect = QRectF(4.0, 4.5 + lift, w - 8.0, h - 9.0)

        sh_alpha = int(max(2.0, 6.0 + 12.0 * self._hover_p + 10.0 * self._select_p - 7.0 * press_p))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor(24, 20, 18, sh_alpha)))
        p.drawRoundedRect(rect.translated(0, 2.0 - 0.8 * press_p), 14.0, 14.0)

        bg_top = _lerp_color(QColor('#FFFFFF'), QColor('#FFFAF5'), self._select_p)
        bg_bot = _lerp_color(
            _lerp_color(QColor('#FFFFFF'), QColor('#F8F6F3'), self._hover_p),
            QColor('#FDF5EE'),
            self._select_p,
        )
        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        grad.setColorAt(0.0, bg_top)
        grad.setColorAt(1.0, bg_bot)

        border_col = _lerp_color(
            _lerp_color(QColor('#EAE6E1'), QColor('#F1C6A5'), self._hover_p),
            QColor('#DC7B45'),
            self._select_p,
        )
        p.setBrush(QBrush(grad))
        p.setPen(QPen(border_col, 1.1 + 0.6 * self._select_p))
        p.drawRoundedRect(rect, 14.0, 14.0)

        # 左侧 42x42 图标胶囊
        icon_cx, icon_cy = rect.left() + 36.0, rect.center().y()
        icon_scale = 1.0 + 0.06 * self._hover_p - 0.04 * press_p
        p.save()
        p.translate(icon_cx, icon_cy)
        p.scale(icon_scale, icon_scale)
        p.translate(-icon_cx, -icon_cy)
        pill = QRectF(icon_cx - 21.0, icon_cy - 21.0, 42.0, 42.0)
        pill_bg = _lerp_color(
            _lerp_color(QColor('#F2EFEA'), QColor('#E7E2DC'), self._hover_p),
            QColor('#DC7B45'),
            self._select_p,
        )
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(pill_bg))
        p.drawRoundedRect(pill, 12.0, 12.0)
        self._draw_icon(p, icon_cx, icon_cy, _lerp_color(QColor('#44403C'), QColor('#FFFFFF'), self._select_p))
        p.restore()

        # 中部文字区
        tx = rect.left() + 72.0
        tw = max(120.0, rect.width() - 122.0)
        title_font = ui_font(11.0, QFont.Bold)
        p.setFont(title_font)
        title_col = _lerp_color(QColor('#0F172A'), QColor('#944A24'), self._select_p * 0.45)
        p.setPen(QPen(title_col))
        p.drawText(QRectF(tx, rect.top() + 11.0, tw, 24.0), Qt.AlignVCenter | Qt.AlignLeft, self._title)

        next_x = tx + p.fontMetrics().horizontalAdvance(self._title) + 8.0
        if self._recommended:
            badge_rect = QRectF(next_x, rect.top() + 13.0, 42.0, 20.0)
            p.setPen(QPen(QColor('#F5D8C0'), 1.0))
            p.setBrush(QBrush(QColor('#FDF5EE')))
            p.drawRoundedRect(badge_rect, 6.0, 6.0)
            p.setPen(QPen(QColor('#B55E31')))
            p.setFont(ui_font(8.5, QFont.Bold))
            p.drawText(badge_rect, Qt.AlignCenter, '推荐')
            next_x += 50.0

        if self._detail and next_x + 70.0 < rect.right() - 46.0:
            p.setFont(ui_font(8.5, QFont.Medium))
            det_w = min(p.fontMetrics().horizontalAdvance(self._detail) + 16.0, rect.right() - 48.0 - next_x)
            det_rect = QRectF(next_x, rect.top() + 13.0, det_w, 20.0)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(_lerp_color(QColor('#F2EFEA'), QColor('#F8E5D4'), self._select_p)))
            p.drawRoundedRect(det_rect, 6.0, 6.0)
            p.setPen(QPen(_lerp_color(QColor('#78716C'), QColor('#944A24'), self._select_p)))
            p.drawText(det_rect, Qt.AlignCenter, self._detail)

        p.setPen(QPen(QColor('#78716C')))
        p.setFont(ui_font(9.5, QFont.Medium))
        p.drawText(QRectF(tx, rect.top() + 40.0, tw, 36.0), Qt.AlignTop | Qt.AlignLeft | Qt.TextWordWrap, self._desc)

        # 右侧选中圆形勾选框 + 渐进描边对勾
        chk_cx, chk_cy = rect.right() - 26.0, rect.center().y()
        chk_r = 9.5
        if self._select_p > 0.05:
            p.setPen(QPen(_lerp_color(QColor('#DDD7D0'), QColor('#DC7B45'), self._select_p), 1.5))
            p.setBrush(QBrush(_lerp_color(QColor('#FFFFFF'), QColor('#DC7B45'), self._select_p)))
            p.drawEllipse(QPointF(chk_cx, chk_cy), chk_r, chk_r)
            tick_p = (self._select_p - 0.25) / 0.75
            if tick_p > 0.02:
                draw_animated_checkmark(p, chk_cx, chk_cy, 1.0, tick_p, QColor(255, 255, 255, 255), 1.9)
        else:
            p.setPen(QPen(_lerp_color(QColor('#DDD7D0'), QColor('#F1C6A5'), self._hover_p), 1.5))
            p.setBrush(QBrush(QColor('#FFFFFF')))
            p.drawEllipse(QPointF(chk_cx, chk_cy), chk_r, chk_r)
        p.restore()
        p.end()


class AnimatedCollapsibleBar(QAbstractButton):
    """自绘折叠触发栏：用于展开/收起预设表格，60fps 悬停、按压与箭头旋转动效"""

    def __init__(self, title: str = '', subtitle: str = '', badge: str = '', parent=None):
        super().__init__(parent)
        self._title = str(title or '')
        self._subtitle = str(subtitle or '')
        self._badge = str(badge or '')
        self._active = False
        self._expanded = False
        self._hover_p = 0.0
        self._expand_p = 0.0
        self._press_p = 0.0

        self.setFixedHeight(42)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.ClickFocus)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(150)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._expand_anim = QPropertyAnimation(self, b'expandProgress', self)
        self._expand_anim.setDuration(220)
        self._expand_anim.setEasingCurve(QEasingCurve.OutQuart)

        self._press_anim = QPropertyAnimation(self, b'pressProgress', self)
        self._press_anim.setDuration(105)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_ep(self):
        return self._expand_p

    def _set_ep(self, v):
        self._expand_p = float(v)
        self.update()

    expandProgress = Property(float, _get_ep, _set_ep)

    def _get_pp(self):
        return self._press_p

    def _set_pp(self, v):
        self._press_p = float(v)
        self.update()

    pressProgress = Property(float, _get_pp, _set_pp)

    def title_text(self) -> str:
        return self._title

    def set_content(self, title: str, subtitle: str = '', badge: str = '', active: bool = False):
        self._title = str(title or '')
        self._subtitle = str(subtitle or '')
        self._badge = str(badge or '')
        self._active = bool(active)
        self.update()

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, expanded: bool, animate: bool = True):
        expanded = bool(expanded)
        self._expanded = expanded
        target = 1.0 if expanded else 0.0
        if not animate:
            self._expand_anim.stop()
            self._expand_p = target
            self.update()
            return
        profile = current_motion_profile()
        self._expand_anim.stop()
        self._expand_anim.setDuration(profile.selection_ms)
        self._expand_anim.setEasingCurve(make_spring_ease(0.5 if profile.uses_spring else 0.0))
        self._expand_anim.setStartValue(self._expand_p)
        self._expand_anim.setEndValue(target)
        self._expand_anim.start()

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.hover_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.return_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            profile = current_motion_profile()
            self._press_anim.stop()
            self._press_anim.setDuration(profile.press_ms)
            self._press_anim.setEasingCurve(make_press_ease())
            self._press_anim.setStartValue(self._press_p)
            self._press_anim.setEndValue(1.0)
            self._press_anim.start()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        profile = current_motion_profile()
        self._press_anim.stop()
        self._press_anim.setDuration(profile.return_ms)
        self._press_anim.setEasingCurve(make_ease_out())
        self._press_anim.setStartValue(self._press_p)
        self._press_anim.setEndValue(0.0)
        self._press_anim.start()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        cy = h / 2.0
        profile = current_motion_profile()

        press_p = max(0.0, self._press_p)
        scale = min(1.0, 1.0 + (profile.pressed_scale - 1.0) * 0.65 * press_p)
        p.save()
        p.translate(w / 2.0, cy)
        p.scale(scale, scale)
        p.translate(-w / 2.0, -cy)

        rect = QRectF(2.0, 2.0, max(1.0, w - 4.0), max(1.0, h - 4.0))

        base_bg = _lerp_color(QColor('#FFFFFF'), QColor('#FDFCFB'), self._hover_p)
        bg_col = _lerp_color(base_bg, QColor('#FFFAF5'), self._expand_p)
        if press_p > 0.01:
            bg_col = _lerp_color(bg_col, bg_col.darker(103), press_p)
        border_col = _lerp_color(
            _lerp_color(QColor('#DDD7D0'), QColor('#F1C6A5'), self._hover_p),
            QColor('#DC7B45'),
            self._expand_p,
        )
        p.setBrush(QBrush(bg_col))
        p.setPen(QPen(border_col, 1.0 + 0.3 * self._expand_p))
        p.drawRoundedRect(rect, 10.0, 10.0)

        # 右侧矢量箭头与提示文案
        arrow_cx = w - 16.0
        arrow_col = _lerp_color(
            QColor('#78716C'),
            QColor('#DC7B45'),
            max(self._hover_p, self._expand_p),
        )
        if not self.isEnabled():
            arrow_col = QColor('#A8A29E')
        p.save()
        p.translate(arrow_cx, cy)
        p.rotate(180.0 * self._expand_p)
        p.setPen(QPen(arrow_col, 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        path.moveTo(-4.0, -1.8)
        path.lineTo(0.0, 2.2)
        path.lineTo(4.0, -1.8)
        p.drawPath(path)
        p.restore()

        right_reserved = arrow_cx - 14.0
        if self._badge:
            badge_font = ui_font(9.0, QFont.Medium)
            p.setFont(badge_font)
            badge_w = float(p.fontMetrics().horizontalAdvance(self._badge))
            badge_right = arrow_cx - 12.0
            badge_left = max(40.0, badge_right - badge_w - 4.0)
            badge_col = _lerp_color(QColor('#78716C'), QColor('#DC7B45'), self._expand_p)
            p.setPen(QPen(badge_col))
            p.drawText(
                QRectF(badge_left, 0.0, badge_right - badge_left, h),
                Qt.AlignRight | Qt.AlignVCenter,
                self._badge,
            )
            right_reserved = badge_left - 10.0

        # 左侧状态圆点（激活时带柔和狐橙光晕）
        if self._active:
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(220, 123, 69, 44)))
            p.drawEllipse(QPointF(16.0, cy), 6.2, 6.2)
        dot_col = QColor('#DC7B45') if self._active else QColor('#C8C0B7')
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(dot_col))
        p.drawEllipse(QPointF(16.0, cy), 3.5, 3.5)

        # 主标题 + 副标题（自适应省略号截断，不与右侧重叠）
        tx = 28.0
        max_title_w = max(20.0, right_reserved - tx)
        title_font = ui_font(10.0, QFont.Bold)
        p.setFont(title_font)
        p.setPen(QPen(QColor('#0F172A')))
        title_elided = p.fontMetrics().elidedText(self._title, Qt.ElideRight, int(max_title_w))
        title_w = float(p.fontMetrics().horizontalAdvance(title_elided))
        p.drawText(QRectF(tx, 0.0, max_title_w, h), Qt.AlignLeft | Qt.AlignVCenter, title_elided)

        if self._subtitle:
            sub_x = tx + title_w + 8.0
            avail_w = right_reserved - sub_x
            if avail_w > 16.0:
                sub_font = ui_font(9.5, QFont.Medium)
                p.setFont(sub_font)
                p.setPen(QPen(QColor('#78716C')))
                sub_elided = p.fontMetrics().elidedText(self._subtitle, Qt.ElideRight, int(avail_w))
                p.drawText(QRectF(sub_x, 0.0, avail_w, h), Qt.AlignLeft | Qt.AlignVCenter, sub_elided)

        p.restore()
        p.end()


class AnimatedSettingCard(QFrame):
    """设置页自绘暖瓷白卡片（60fps 悬停描边过渡 + 左侧柔狐橙微光指示条展开）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('settingCard')
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._hover_p = 0.0
        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(170)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.hover_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(1.0)
        self._hover_anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.return_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(0.0)
        self._hover_anim.start()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        rect = QRectF(1.5, 1.5, max(2.0, w - 3.0), max(2.0, h - 3.0))

        sh_col = QColor(24, 20, 18, int(5 + 8 * self._hover_p))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(sh_col))
        p.drawRoundedRect(rect.translated(0, 1.0), 14.0, 14.0)

        bg = _lerp_color(QColor('#FFFFFF'), QColor('#FFFEFC'), self._hover_p)
        bdr = _lerp_color(QColor('#EAE6E1'), QColor('#E8CFC0'), self._hover_p)
        p.setPen(QPen(bdr, 1.0))
        p.setBrush(QBrush(bg))
        p.drawRoundedRect(rect, 14.0, 14.0)

        # 悬停时左侧 3px 柔狐橙竖向指示条从中心纵向展开（致敬 CardControl）
        if self._hover_p > 0.02:
            bar_h = min(max(12.0, h * 0.34), 10.0 + 16.0 * self._hover_p)
            ind_col = QColor(220, 123, 69, int(195 * self._hover_p))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(ind_col))
            p.drawRoundedRect(QRectF(rect.left() + 4.0, (h - bar_h) / 2.0, 3.0, bar_h), 1.5, 1.5)
        p.end()


# ============================================================
# 托盘右键自绘圆角菜单：暖瓷白卡片 + 品牌状态头 + 矢量图标 + 快捷键胶囊
# ============================================================

_TRAY_STATUS_STYLES = {
    'idle': (
        QColor('#F3EFEA'), QColor('#E4DFD8'),
        QColor('#A8A29E'), QColor('#78716C'),
    ),
    'running': (
        QColor('#ECFDF5'), QColor('#A7F3D0'),
        QColor('#10B981'), QColor('#047857'),
    ),
    'hidden': (
        QColor('#FDF5EE'), QColor('#F5D8C0'),
        QColor('#DC7B45'), QColor('#B55E31'),
    ),
}


class _TrayMenuHeader(QWidget):
    """托盘菜单顶部品牌栏：左侧 Foxo 图标与标题，右侧实时运行状态胶囊"""

    def __init__(self, logo_icon=None, parent=None):
        super().__init__(parent)
        self._logo_icon = logo_icon
        self._status_kind = 'idle'
        self._status_text = '已停止'
        self.setFixedHeight(42)

    def set_status(self, kind: str, text: str):
        self._status_kind = kind if kind in _TRAY_STATUS_STYLES else 'idle'
        self._status_text = text or ''
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        w, h = float(self.width()), float(self.height())
        cy = h / 2.0

        # 左侧 Logo
        tx = 8.0
        if self._logo_icon is not None and not self._logo_icon.isNull():
            pix = self._logo_icon.pixmap(24, 24)
            if not pix.isNull():
                p.drawPixmap(QRect(8, int(cy - 12), 24, 24), pix)
                tx = 39.0

        # 品牌标题
        p.setFont(ui_font(11.0, QFont.Bold))
        p.setPen(QPen(QColor('#0F172A')))
        p.drawText(QRectF(tx, 0.0, 96.0, h), Qt.AlignLeft | Qt.AlignVCenter, 'Foxo')

        # 右侧状态胶囊
        bg_c, bd_c, dot_c, fg_c = _TRAY_STATUS_STYLES.get(
            self._status_kind, _TRAY_STATUS_STYLES['idle']
        )
        badge_font = ui_font(8.5, QFont.Bold)
        p.setFont(badge_font)
        tw = float(p.fontMetrics().horizontalAdvance(self._status_text))
        pill_w = max(62.0, tw + 26.0)
        pill_h = 24.0
        pill_x = w - pill_w - 6.0
        pill_y = cy - pill_h / 2.0
        pill_rect = QRectF(pill_x, pill_y, pill_w, pill_h)

        p.setPen(QPen(bd_c, 1.0))
        p.setBrush(QBrush(bg_c))
        p.drawRoundedRect(pill_rect, pill_h / 2.0, pill_h / 2.0)

        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(dot_c))
        p.drawEllipse(QPointF(pill_x + 10.0, cy), 3.0, 3.0)

        p.setPen(QPen(fg_c))
        p.drawText(
            QRectF(pill_x + 15.0, pill_y, pill_w - 20.0, pill_h),
            Qt.AlignCenter,
            self._status_text,
        )
        p.end()


class _TrayMenuDivider(QWidget):
    """托盘菜单横向极细分割线"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(9)

    def paintEvent(self, event):
        p = QPainter(self)
        y = int(self.height() // 2)
        p.setPen(QPen(QColor('#EFECE7'), 1.0))
        p.drawLine(8, y, max(8, self.width() - 8), y)
        p.end()


class _TrayMenuItem(QWidget):
    """托盘菜单单项（60fps 悬停渐变 + 图标微放 + 文案微移 + 快捷键键帽）"""

    def __init__(self, icon_kind: str, text: str, callback, shortcut: str = '',
                 tone: str = 'normal', menu=None, parent=None):
        super().__init__(parent)
        self._icon_kind = icon_kind
        self._text = text
        self._callback = callback
        self._shortcut = shortcut or ''
        self._tone = tone
        self._menu = menu
        self._hover_p = 0.0
        self._press_p = 0.0
        self._pressed = False
        self._kb_selected = False

        self.setFixedHeight(38)
        self.setCursor(Qt.PointingHandCursor)

        self._anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

        self._press_anim = QPropertyAnimation(self, b'pressProgress', self)
        self._press_anim.setDuration(95)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_pp(self):
        return self._press_p

    def _set_pp(self, v):
        self._press_p = float(v)
        self.update()

    pressProgress = Property(float, _get_pp, _set_pp)

    def configure(self, icon_kind=None, text=None, tone=None, enabled=None):
        if icon_kind is not None:
            self._icon_kind = icon_kind
        if text is not None:
            self._text = text
        if tone is not None:
            self._tone = tone
        if enabled is not None:
            self.setEnabled(bool(enabled))
            self.setCursor(Qt.PointingHandCursor if enabled else Qt.ArrowCursor)
            if not enabled:
                self.set_hover_immediate(0.0)
        self.update()

    def set_hover_immediate(self, val: float):
        self._anim.stop()
        self._press_anim.stop()
        self._pressed = False
        self._press_p = 0.0
        self._kb_selected = val > 0.5
        self._hover_p = max(0.0, min(1.0, float(val)))
        self.update()

    def _animate_hover(self, target: float):
        if not self.isEnabled():
            return
        profile = current_motion_profile()
        self._anim.stop()
        self._anim.setDuration(profile.hover_ms if target > 0.5 else profile.return_ms)
        self._anim.setEasingCurve(make_ease_out())
        self._anim.setStartValue(self._hover_p)
        self._anim.setEndValue(target)
        self._anim.start()

    def _animate_press(self, target: float):
        profile = current_motion_profile()
        self._press_anim.stop()
        self._press_anim.setDuration(profile.press_ms if target > 0.5 else profile.return_ms)
        self._press_anim.setEasingCurve(make_press_ease() if target > 0.5 else make_return_ease())
        self._press_anim.setStartValue(self._press_p)
        self._press_anim.setEndValue(target)
        self._press_anim.start()

    def enterEvent(self, event):
        if self._menu is not None:
            self._menu._clear_kb_selection(except_item=self)
        self._animate_hover(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._pressed = False
        self._kb_selected = False
        self._animate_hover(0.0)
        self._animate_press(0.0)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.isEnabled():
            self._pressed = True
            self._animate_press(1.0)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        was_pressed = self._pressed
        self._pressed = False
        self._animate_press(0.0)
        if was_pressed and event.button() == Qt.LeftButton and self.isEnabled():
            if self.rect().contains(event.position().toPoint()):
                cb = self._callback
                if self._menu is not None:
                    self._menu.close()
                if callable(cb):
                    cb()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _draw_icon(self, p: QPainter, cx: float, cy: float, col: QColor):
        p.save()
        p.setPen(QPen(col, 1.55, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        kind = self._icon_kind

        if kind == 'window':
            p.drawRoundedRect(QRectF(cx - 6.0, cy - 5.2, 12.0, 10.4), 2.2, 2.2)
            p.drawLine(QPointF(cx - 6.0, cy - 2.0), QPointF(cx + 6.0, cy - 2.0))
        elif kind == 'play':
            tri = QPainterPath()
            tri.moveTo(cx - 3.6, cy - 5.2)
            tri.lineTo(cx + 5.2, cy)
            tri.lineTo(cx - 3.6, cy + 5.2)
            tri.closeSubpath()
            p.setPen(QPen(col, 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(QBrush(col))
            p.drawPath(tri)
        elif kind == 'stop':
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(col))
            p.drawRoundedRect(QRectF(cx - 4.5, cy - 4.5, 9.0, 9.0), 2.2, 2.2)
        elif kind == 'eye' or kind == 'eye_off':
            eye = QPainterPath()
            eye.moveTo(cx - 6.6, cy)
            eye.quadTo(cx, cy - 5.4, cx + 6.6, cy)
            eye.quadTo(cx, cy + 5.4, cx - 6.6, cy)
            p.drawPath(eye)
            p.drawEllipse(QPointF(cx, cy), 2.0, 2.0)
            if kind == 'eye_off':
                p.drawLine(QPointF(cx - 5.5, cy - 5.0), QPointF(cx + 5.5, cy + 5.0))
        elif kind == 'refresh':
            arc_r = QRectF(cx - 5.4, cy - 5.4, 10.8, 10.8)
            p.drawArc(arc_r, 40 * 16, 290 * 16)
            arrow = QPainterPath()
            arrow.moveTo(cx + 2.4, cy - 5.5)
            arrow.lineTo(cx + 5.6, cy - 4.8)
            arrow.lineTo(cx + 4.8, cy - 1.5)
            p.drawPath(arrow)
        elif kind == 'quit':
            arc_r = QRectF(cx - 5.2, cy - 4.8, 10.4, 10.4)
            p.drawArc(arc_r, 128 * 16, 284 * 16)
            p.drawLine(QPointF(cx, cy - 6.2), QPointF(cx, cy - 0.5))

        p.restore()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        cy = rect.center().y()
        enabled = self.isEnabled()
        t = self._hover_p if enabled else 0.0
        pr = self._press_p if enabled else 0.0
        tone = self._tone

        # 背景高亮与边框
        if enabled and t > 0.01:
            if tone in ('danger', 'danger_active'):
                bg = QColor(253, 242, 242, int(255 * t))
                bd = QColor(245, 194, 194, int(220 * t)) if tone == 'danger_active' else QColor(245, 194, 194, int(140 * t))
            elif tone == 'accent':
                bg = QColor(251, 240, 230, int(255 * t))
                bd = QColor(241, 198, 165, int(220 * t))
            else:
                bg = QColor(253, 245, 238, int(255 * t))
                bd = QColor(245, 216, 192, int(150 * t))
            if pr > 0.01:
                bg = _lerp_color(bg, bg.darker(104), pr)
            p.setPen(QPen(bd, 1.0))
            p.setBrush(QBrush(bg))
            p.drawRoundedRect(rect, 8.0, 8.0)

        # 色彩计算
        if not enabled:
            icon_col = QColor('#C7C2BC')
            text_col = QColor('#A8A29E')
            bold = False
        elif tone == 'accent':
            icon_col = _lerp_color(QColor('#DC7B45'), QColor('#B55E31'), t)
            text_col = _lerp_color(QColor('#0F172A'), QColor('#B55E31'), t)
            bold = True
        elif tone == 'danger_active':
            icon_col = _lerp_color(QColor('#D94B4B'), QColor('#B83636'), t)
            text_col = _lerp_color(QColor('#B83636'), QColor('#992929'), t)
            bold = True
        elif tone == 'danger':
            icon_col = _lerp_color(QColor('#78716C'), QColor('#D94B4B'), t)
            text_col = _lerp_color(QColor('#44403C'), QColor('#D94B4B'), t)
            bold = False
        else:
            icon_col = _lerp_color(QColor('#57534E'), QColor('#DC7B45'), t)
            text_col = _lerp_color(QColor('#1C1917'), QColor('#B55E31'), t)
            bold = False

        # 左侧矢量图标（悬停微放大 + 按压回缩）
        icx = rect.left() + 18.0
        icon_scale = 1.0 + 0.08 * t - 0.05 * pr
        p.save()
        p.translate(icx, cy)
        p.scale(icon_scale, icon_scale)
        p.translate(-icx, -cy)
        self._draw_icon(p, icx, cy, icon_col)
        p.restore()

        # 右侧快捷键键帽
        text_right = rect.right() - 10.0
        if self._shortcut:
            sc_font = mono_font(8.5, QFont.Bold)
            p.setFont(sc_font)
            sc_w = max(30.0, float(p.fontMetrics().horizontalAdvance(self._shortcut)) + 14.0)
            sc_h = 22.0
            sc_x = rect.right() - sc_w - 8.0
            sc_y = cy - sc_h / 2.0
            sc_rect = QRectF(sc_x, sc_y, sc_w, sc_h)

            if not enabled:
                sc_bg = QColor('#F8F6F3')
                sc_bd = QColor('#EFECE7')
                sc_fg = QColor('#C7C2BC')
            elif tone in ('danger', 'danger_active'):
                sc_bg = _lerp_color(QColor('#F5F2EE'), QColor('#FCE6E6'), t)
                sc_bd = _lerp_color(QColor('#E5DFD8'), QColor('#EFA8A8'), t)
                sc_fg = _lerp_color(QColor('#78716C'), QColor('#D94B4B'), t)
            else:
                sc_bg = _lerp_color(QColor('#F5F2EE'), QColor('#F8E5D4'), t)
                sc_bd = _lerp_color(QColor('#E5DFD8'), QColor('#F1C6A5'), t)
                sc_fg = _lerp_color(QColor('#78716C'), QColor('#B55E31'), t)

            p.setPen(QPen(sc_bd, 1.0))
            p.setBrush(QBrush(sc_bg))
            p.drawRoundedRect(sc_rect, 5.0, 5.0)
            p.setPen(QPen(sc_fg))
            p.drawText(sc_rect, Qt.AlignCenter, self._shortcut)
            text_right = sc_x - 8.0

        # 菜单标题文本（悬停微右移）
        tx = rect.left() + 36.0 + 2.5 * t - 0.6 * pr
        p.setFont(ui_font(10.2, QFont.Bold if bold else QFont.Medium))
        p.setPen(QPen(text_col))
        p.drawText(
            QRectF(tx, rect.top(), max(20.0, text_right - tx), rect.height()),
            Qt.AlignLeft | Qt.AlignVCenter,
            self._text,
        )
        p.end()


class _TrayCardContainer(QWidget):
    """托盘菜单自绘卡片底座（柔和阴影 + 暖瓷白渐变 + 14px 圆角细描边）"""

    SHADOW_MARGIN = 12
    BORDER_RADIUS = 14
    CARD_WIDTH = 264

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setFixedWidth(self.CARD_WIDTH + self.SHADOW_MARGIN * 2)

        self.card_layout = QVBoxLayout(self)
        m = self.SHADOW_MARGIN + 6
        self.card_layout.setContentsMargins(m, m, m, m)
        self.card_layout.setSpacing(2)

    def sizeHint(self):
        self.card_layout.activate()
        return QSize(
            self.CARD_WIDTH + self.SHADOW_MARGIN * 2,
            self.card_layout.sizeHint().height(),
        )

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        w, h = self.width(), self.height()
        m = self.SHADOW_MARGIN
        r = self.BORDER_RADIUS

        # 先彻底清成透明，避免 Windows 分层窗口残留
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)

        card_rect = QRect(m, m, w - 2 * m, h - 2 * m)
        layers = [
            (10, 0.09),
            (8, 0.14),
            (6, 0.20),
            (4, 0.28),
            (2, 0.36),
            (1, 0.25),
        ]
        for expand, alpha in layers:
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(24, 20, 18, int(26 * alpha))))
            sr = card_rect.adjusted(-expand, -expand + 3, expand, expand + 3)
            p.drawRoundedRect(sr, r + expand * 0.45, r + expand * 0.45)

        lg = QLinearGradient(0, m, 0, h - m)
        lg.setColorAt(0.0, QColor('#FFFFFF'))
        lg.setColorAt(0.65, QColor('#FDFCFB'))
        lg.setColorAt(1.0, QColor('#F8F5F1'))
        p.setBrush(QBrush(lg))
        p.setPen(QPen(QColor('#E6E0D8'), 1.0))
        p.drawRoundedRect(QRectF(card_rect), float(r), float(r))
        p.end()


class FoxoTrayMenu(QMenu):
    """Foxo 系统托盘高定圆角右键菜单（继承 QMenu 以直接适配 QSystemTrayIcon.setContextMenu）"""

    def __init__(self, logo_icon=None, parent=None):
        super().__init__(parent)
        self.setObjectName('foxoTrayMenu')
        self.setFont(ui_font(10.0, QFont.Medium))
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setContentsMargins(0, 0, 0, 0)
        self.setStyleSheet(
            'QMenu#foxoTrayMenu { background: transparent; border: none; padding: 0px; margin: 0px; }'
        )

        self._card = _TrayCardContainer()
        self._header = _TrayMenuHeader(logo_icon=logo_icon)
        self._card.card_layout.addWidget(self._header)
        self._card.card_layout.addWidget(_TrayMenuDivider())

        self._items = []
        self._kb_index = -1

        self._wa = QWidgetAction(self)
        self._wa.setDefaultWidget(self._card)
        self.addAction(self._wa)
        self._sync_size()

    def _sync_size(self):
        self._card.card_layout.activate()
        sz = self._card.sizeHint()
        self._card.setFixedSize(sz)
        self.setFixedSize(sz)
        # 经 QAction.setIconText 触发 C++ sendDataChanged -> QMenu::actionEvent(ActionChanged)，
        # 强制刷新 QMenu 内部 actionRects 缓存，避免新增菜单项后高度被截断
        self._wa.setIconText(f'tray_{len(self._items)}_{sz.height()}')
        self.updateGeometry()

    def sizeHint(self):
        self._card.card_layout.activate()
        return self._card.sizeHint()

    def showEvent(self, event):
        self._sync_size()
        super().showEvent(event)
        animate_popup_fade_in(self, 145)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._card.setGeometry(self.rect())

    def set_status(self, kind: str, text: str):
        self._header.set_status(kind, text)

    def add_item(self, icon_kind: str, text: str, callback, shortcut: str = '',
                 tone: str = 'normal') -> _TrayMenuItem:
        item = _TrayMenuItem(
            icon_kind=icon_kind, text=text, callback=callback,
            shortcut=shortcut, tone=tone, menu=self,
        )
        self._items.append(item)
        self._card.card_layout.addWidget(item)
        self._sync_size()
        return item

    def add_divider(self):
        self._card.card_layout.addWidget(_TrayMenuDivider())
        self._sync_size()

    def _clear_kb_selection(self, except_item=None):
        self._kb_index = -1
        for it in self._items:
            if it is not except_item and it._kb_selected:
                it.set_hover_immediate(0.0)

    def reset_hover(self):
        self._kb_index = -1
        for it in self._items:
            it.set_hover_immediate(0.0)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(self.rect(), Qt.transparent)
        p.end()

    def hideEvent(self, event):
        self.reset_hover()
        super().hideEvent(event)

    def keyPressEvent(self, event):
        key = event.key()
        enabled_indices = [i for i, it in enumerate(self._items) if it.isEnabled()]
        if key == Qt.Key_Escape:
            self.close()
            event.accept()
            return
        if key in (Qt.Key_Up, Qt.Key_Down) and enabled_indices:
            step = 1 if key == Qt.Key_Down else -1
            if self._kb_index not in enabled_indices:
                next_idx = enabled_indices[0] if step > 0 else enabled_indices[-1]
            else:
                pos = enabled_indices.index(self._kb_index)
                next_idx = enabled_indices[(pos + step) % len(enabled_indices)]
            self._clear_kb_selection()
            self._kb_index = next_idx
            self._items[next_idx].set_hover_immediate(1.0)
            event.accept()
            return
        if key in (Qt.Key_Return, Qt.Key_Enter) and self._kb_index in enabled_indices:
            item = self._items[self._kb_index]
            cb = item._callback
            self.close()
            if callable(cb):
                cb()
            event.accept()
            return
        super().keyPressEvent(event)


# ============================================================
# 统一窗口框架、输入框/表格样式、圆角表格容器与消息对话框
# ============================================================

FOXO_INPUT_QSS = """
QLineEdit {
    padding: 7px 12px;
    border: 1px solid #DDD7D0;
    border-radius: 10px;
    background: #FFFFFF;
    color: #0F172A;
}
QLineEdit:hover {
    border-color: #C8C0B7;
    background: #FDFCFB;
}
QLineEdit:focus {
    border: 1.5px solid #DC7B45;
    background: #FFFFFF;
}
QTextEdit {
    padding: 8px 10px;
    border: 1px solid #DDD7D0;
    border-radius: 10px;
    background: #FAF8F5;
    color: #0F172A;
}
QTextEdit:hover {
    border-color: #C8C0B7;
}
QTextEdit:focus {
    border: 1.5px solid #DC7B45;
    background: #FFFFFF;
}
QComboBox {
    padding: 7px 30px 7px 12px;
    border: 1px solid #DDD7D0;
    border-radius: 10px;
    background: #FFFFFF;
    color: #0F172A;
}
QComboBox:hover {
    border-color: #C8C0B7;
    background: #FDFCFB;
}
QComboBox:focus {
    border: 1.5px solid #DC7B45;
    background: #FFFFFF;
}
QComboBox QLineEdit {
    padding: 0px;
    border: none;
    border-radius: 0px;
    background: transparent;
    color: #0F172A;
}
QComboBox QLineEdit:focus {
    border: none;
    background: transparent;
}
QComboBox::drop-down {
    border: none;
    width: 26px;
    background: transparent;
}
QComboBox::down-arrow {
    image: none;
    border: none;
    width: 0px;
    height: 0px;
}
QComboBox QAbstractItemView {
    background-color: #FFFFFF;
    color: #0F172A;
    border: 1px solid #DDD7D0;
    padding: 4px;
    selection-background-color: #FDF5EE;
    selection-color: #B55E31;
    outline: 0;
}
QComboBox QAbstractItemView QWidget {
    background-color: #FFFFFF;
    color: #0F172A;
}
"""

FOXO_TABLE_QSS = """
QTableWidget {
    border: none;
    border-radius: 0px;
    background-color: #FFFFFF;
    alternate-background-color: #FAF8F5;
    color: #0F172A;
    gridline-color: #F2EFEA;
    selection-background-color: #FDF5EE;
    selection-color: #B55E31;
    outline: 0;
}
QTableWidget::item {
    padding: 5px 10px;
    border-bottom: 1px solid #F5F2EE;
}
QTableWidget::item:hover {
    background-color: #FAF8F5;
}
QTableWidget::item:selected {
    background-color: #FDF5EE;
    color: #B55E31;
}
QHeaderView {
    background-color: #F8F6F3;
    border: none;
}
QHeaderView::section {
    background-color: #F8F6F3;
    color: #44403C;
    border: none;
    border-bottom: 1px solid #EAE6E1;
    border-right: 1px solid #F0ECE6;
    padding: 6px 10px;
    font-weight: bold;
}
QTableCornerButton::section {
    background-color: #F8F6F3;
    border: none;
}
QListWidget {
    border: none;
    border-radius: 0px;
    background-color: #FFFFFF;
    color: #0F172A;
    padding: 4px;
    outline: 0;
}
QListWidget::item {
    padding: 8px 10px;
    border-radius: 8px;
    color: #0F172A;
}
QListWidget::item:hover {
    background-color: #FAF8F5;
}
QListWidget::item:selected {
    background-color: #FDF5EE;
    color: #B55E31;
    font-weight: bold;
}
"""


class RoundedTableFrame(QFrame):
    """圆角浅色表格/列表外壳，隔离子控件直角并确保滚动条与圆角视觉和谐"""

    def __init__(self, inner_view: QWidget, parent=None, radius: int = 12):
        super().__init__(parent)
        self.view = inner_view
        self._radius = float(radius)
        self.setObjectName('roundedTableFrame')
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        if isinstance(inner_view, QFrame):
            inner_view.setFrameShape(QFrame.NoFrame)
        inner_view.setAutoFillBackground(True)
        if hasattr(inner_view, 'viewport') and inner_view.viewport() is not None:
            inner_view.viewport().setAutoFillBackground(True)
        if isinstance(inner_view, QTableWidget):
            hh = inner_view.horizontalHeader()
            if hh is not None:
                hh.setAutoFillBackground(True)
                if hh.viewport() is not None:
                    hh.viewport().setAutoFillBackground(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(0)
        lay.addWidget(inner_view)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        rect = QRectF(0.6, 0.6, max(2.0, w - 1.2), max(2.0, h - 1.2))
        p.setBrush(QBrush(QColor('#FFFFFF')))
        p.setPen(QPen(QColor('#EAE6E1'), 1.0))
        p.drawRoundedRect(rect, self._radius, self._radius)
        p.end()


class FoxoRoundedWindowFrame(QFrame):
    """Foxo 统一圆角环境投影容器（QPainter 自绘 + Clear 清屏，零 Windows 透明残影）"""

    SHADOW_MARGIN = 24
    BORDER_RADIUS = 22
    SHADOW_BLUR = 36
    SHADOW_OFFSET_Y = 8
    SHADOW_COLOR = QColor(24, 20, 18, 28)

    def __init__(self, parent=None, shadow_margin: int = None, border_radius: int = None):
        super().__init__(parent)
        self.SHADOW_MARGIN = self.__class__.SHADOW_MARGIN if shadow_margin is None else int(shadow_margin)
        self.BORDER_RADIUS = self.__class__.BORDER_RADIUS if border_radius is None else int(border_radius)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setObjectName('roundedShadowFrame')

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        w, h = self.width(), self.height()
        margin = self.SHADOW_MARGIN
        r = self.BORDER_RADIUS

        # Step 1: 彻底清屏（杜绝 Windows DWM 透明窗口残留）
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(self.rect(), QBrush(QColor(0, 0, 0, 0)))
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)

        # Step 2: 8 层柔和暖灰环境投影（按 margin 比例自适应，避免小边距窗口裁剪阴影底边）
        content_rect = QRect(margin, margin, max(2, w - 2 * margin), max(2, h - 2 * margin))
        scale = min(1.0, margin / 24.0) if margin > 0 else 0.0
        off_y = max(2, int(round(self.SHADOW_OFFSET_Y * scale))) if margin > 0 else 0
        max_ex = max(1, margin - off_y)
        layers = [
            (22, 0.08),
            (18, 0.12),
            (14, 0.17),
            (10, 0.22),
            (7,  0.28),
            (5,  0.34),
            (3,  0.36),
            (1,  0.24),
        ]
        sh_r, sh_g, sh_b = self.SHADOW_COLOR.red(), self.SHADOW_COLOR.green(), self.SHADOW_COLOR.blue()
        for expand, alpha in layers:
            ex = min(max_ex, max(1, int(round(expand * max_ex / 22.0))))
            alpha_int = int(self.SHADOW_COLOR.alpha() * alpha)
            col = QColor(sh_r, sh_g, sh_b, min(255, alpha_int))
            p.setBrush(QBrush(col))
            p.setPen(Qt.NoPen)
            shadow_rect = content_rect.adjusted(-ex, -ex + off_y, ex, ex + off_y)
            p.drawRoundedRect(shadow_rect, r + ex * 0.45, r + ex * 0.45)

        # Step 3: 温润暖瓷白背景 + 极细暖石外轮廓描边
        lg = QLinearGradient(0, margin, 0, h - margin)
        lg.setColorAt(0.0, QColor('#FFFFFF'))
        lg.setColorAt(0.5, QColor('#FDFCFB'))
        lg.setColorAt(1.0, QColor('#F6F3EF'))
        p.setBrush(QBrush(lg))
        p.setPen(QPen(QColor(120, 113, 108, 36), 1))
        p.drawRoundedRect(content_rect, r, r)

        # 内部微高光描边
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 220), 1))
        p.drawRoundedRect(content_rect.adjusted(1, 1, -1, -1), max(1, r - 1), max(1, r - 1))
        p.end()

    def get_content_margins(self):
        return self.SHADOW_MARGIN, self.SHADOW_MARGIN, self.SHADOW_MARGIN, self.SHADOW_MARGIN


def is_window_drag_target(window: QWidget, pos: QPoint, extra_excluded=()) -> bool:
    """判断点击位置是否允许拖拽无边框窗口，自动排除交互控件与列表/输入框"""
    child = window.childAt(pos)
    if child is None:
        return True
    excluded = (
        QAbstractButton,
        QComboBox,
        QCheckBox,
        QSlider,
        QLineEdit,
        QTextEdit,
        QRadioButton,
        QScrollArea,
        QScrollBar,
        QAbstractItemView,
        AnimatedModeCard,
        AnimatedPresetCard,
        AnimatedSegmentedControl,
        AnimatedToggleSwitch,
        AnimatedNavButton,
        AnimatedCollapsibleBar,
    ) + tuple(extra_excluded or ())
    cur = child
    while cur is not None and cur is not window:
        if isinstance(cur, excluded):
            return False
        cur = cur.parentWidget() if hasattr(cur, 'parentWidget') else None
    return True


def build_foxo_title_bar(
    title: str,
    subtitle: str = '',
    logo_icon: QIcon = None,
    on_close=None,
    extra_buttons=None,
    close_tooltip: str = '',
) -> QWidget:
    """构建统一的 Foxo 无边框窗口标题栏"""
    bar = QWidget()
    bar.setStyleSheet('background: transparent;')
    lay = QHBoxLayout(bar)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(10)

    if logo_icon is not None and not logo_icon.isNull():
        icon_size = 34 if subtitle else 28
        logo_lbl = QLabel()
        logo_lbl.setPixmap(logo_icon.pixmap(icon_size, icon_size))
        logo_lbl.setFixedSize(icon_size, icon_size)
        logo_lbl.setAlignment(Qt.AlignCenter)
        logo_lbl.setStyleSheet('background: transparent;')
        lay.addWidget(logo_lbl)
        bar.logo_label = logo_lbl
    else:
        bar.logo_label = None

    title_col = QVBoxLayout()
    title_col.setContentsMargins(0, 0, 0, 0)
    title_col.setSpacing(1)
    title_lbl = QLabel(title)
    title_lbl.setFont(ui_font(12.5, QFont.Bold))
    title_lbl.setStyleSheet('color: #0F172A; background: transparent;')
    title_col.addWidget(title_lbl)
    bar.title_label = title_lbl

    if subtitle:
        sub_lbl = QLabel(subtitle)
        sub_lbl.setFont(ui_font(9.2, QFont.Medium))
        sub_lbl.setStyleSheet('color: #78716C; background: transparent;')
        title_col.addWidget(sub_lbl)
        bar.subtitle_label = sub_lbl
    else:
        bar.subtitle_label = None

    lay.addLayout(title_col)
    lay.addStretch(1)

    if extra_buttons:
        btn_group = QHBoxLayout()
        btn_group.setSpacing(4)
        for btn in extra_buttons:
            btn_group.addWidget(btn)
        if on_close is not None:
            close_btn = IconGhostButton('close', close_tooltip)
            close_btn.clicked.connect(on_close)
            btn_group.addWidget(close_btn)
            bar.close_button = close_btn
        else:
            bar.close_button = None
        lay.addLayout(btn_group)
    elif on_close is not None:
        close_btn = IconGhostButton('close', close_tooltip)
        close_btn.clicked.connect(on_close)
        bar.close_button = close_btn
        lay.addWidget(close_btn)
    else:
        bar.close_button = None

    return bar


class _MessageBadge(QWidget):
    """自绘矢量提示图标徽章（替代系统 QMessageBox 原生图标，无 emoji）"""

    def __init__(self, icon_type, parent=None):
        super().__init__(parent)
        self._icon = icon_type
        self.setFixedSize(36, 36)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        if self._icon == QMessageBox.Critical:
            bg, bd, fg = QColor('#FDF2F2'), QColor('#F5C2C2'), QColor('#D94B4B')
        elif self._icon == QMessageBox.Warning:
            bg, bd, fg = QColor('#FEF7EC'), QColor('#F5D8C0'), QColor('#D97706')
        else:
            bg, bd, fg = QColor('#FDF5EE'), QColor('#F5D8C0'), QColor('#DC7B45')

        p.setBrush(QBrush(bg))
        p.setPen(QPen(bd, 1.2))
        p.drawEllipse(QPointF(cx, cy), 16.0, 16.0)

        p.setPen(QPen(fg, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        if self._icon == QMessageBox.Critical:
            d = 4.8
            p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            p.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))
        elif self._icon == QMessageBox.Warning:
            p.drawLine(QPointF(cx, cy - 6.0), QPointF(cx, cy + 1.5))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(fg))
            p.drawEllipse(QPointF(cx, cy + 5.6), 1.4, 1.4)
        elif self._icon == QMessageBox.Question:
            path = QPainterPath()
            path.moveTo(cx - 3.2, cy - 3.6)
            path.cubicTo(cx - 3.2, cy - 7.0, cx + 3.6, cy - 7.0, cx + 3.6, cy - 3.2)
            path.cubicTo(cx + 3.6, cy - 0.8, cx, cy - 0.5, cx, cy + 2.0)
            p.drawPath(path)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(fg))
            p.drawEllipse(QPointF(cx, cy + 5.8), 1.35, 1.35)
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(fg))
            p.drawEllipse(QPointF(cx, cy - 5.2), 1.4, 1.4)
            p.setPen(QPen(fg, 2.2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(cx, cy - 1.2), QPointF(cx, cy + 6.0))
        p.end()


class FoxoMessageDialog(QDialog):
    """Foxo 统一无边框圆角提示/确认框（匹配暖瓷白 + 柔狐橙视觉与 60fps 动效）"""

    def __init__(
        self,
        parent=None,
        icon=QMessageBox.Information,
        title: str = '',
        text: str = '',
        buttons=QMessageBox.Ok,
        default=QMessageBox.Ok,
    ):
        super().__init__(parent)
        self._icon = icon
        self._title_text = title or ''
        self._body_text = text or ''
        self._buttons_mask = buttons if buttons else QMessageBox.Ok
        self._default_button = default
        self._drag_pos = None
        self._first_show_animated = False
        self._button_map = {}

        if self._buttons_mask & QMessageBox.No:
            self._cancel_button = QMessageBox.No
        elif self._buttons_mask & QMessageBox.Cancel:
            self._cancel_button = QMessageBox.Cancel
        elif self._buttons_mask & QMessageBox.Close:
            self._cancel_button = QMessageBox.Close
        else:
            self._cancel_button = QMessageBox.Ok
        self._result_button = self._cancel_button

        self.setWindowTitle(self._title_text)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.setWindowModality(Qt.ApplicationModal)
        self.setFont(ui_font(10.0, QFont.Medium))

        self._build_ui()

    def _build_ui(self):
        from foxo.i18n import tr

        frame = FoxoRoundedWindowFrame(shadow_margin=18, border_radius=18)
        self._frame = frame
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(frame)

        sm = frame.SHADOW_MARGIN
        cl = QVBoxLayout(frame)
        cl.setContentsMargins(sm + 20, sm + 16, sm + 20, sm + 18)
        cl.setSpacing(14)

        # 顶部图标 + 标题 + 关闭按钮
        header = QHBoxLayout()
        header.setSpacing(12)
        badge = _MessageBadge(self._icon)
        header.addWidget(badge, 0, Qt.AlignVCenter)

        title_lbl = QLabel(self._title_text)
        title_lbl.setFont(ui_font(12.0, QFont.Bold))
        title_lbl.setStyleSheet('color: #0F172A; background: transparent;')
        title_lbl.setWordWrap(True)
        header.addWidget(title_lbl, 1, Qt.AlignVCenter)

        close_btn = IconGhostButton('close', tr('关闭'))
        close_btn.clicked.connect(self._on_cancel_close)
        header.addWidget(close_btn, 0, Qt.AlignTop)
        cl.addLayout(header)

        # 正文区（短文案直接排布，超长风控文案启用无边框平滑滚动）
        body_lbl = QLabel(self._body_text)
        body_lbl.setFont(ui_font(10.0, QFont.Medium))
        body_lbl.setStyleSheet('color: #44403C; background: transparent;')
        body_lbl.setWordWrap(True)
        body_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)

        text_rect = body_lbl.fontMetrics().boundingRect(
            0, 0, 410, 2000, Qt.TextWordWrap, self._body_text
        )
        content_w = max(290, min(420, text_rect.width() + 20))
        if text_rect.height() <= 300:
            body_lbl.setMinimumWidth(content_w)
            cl.addWidget(body_lbl)
        else:
            from foxo.ui.motion import attach_smooth_scroll
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setStyleSheet('QScrollArea { background: transparent; border: none; }')
            scroll.setMinimumWidth(content_w + 16)
            scroll.setFixedHeight(280)
            body_lbl.setContentsMargins(0, 0, 8, 0)
            scroll.setWidget(body_lbl)
            attach_smooth_scroll(scroll)
            cl.addWidget(scroll)

        # 底部操作按钮组
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        btn_specs = [
            (QMessageBox.Cancel, tr('取消'), 'secondary'),
            (QMessageBox.No, tr('否'), 'secondary'),
            (QMessageBox.Close, tr('关闭'), 'secondary'),
            (QMessageBox.Apply, tr('应用'), 'primary'),
            (QMessageBox.Save, tr('保存'), 'primary'),
            (QMessageBox.Ok, tr('确定'), 'primary'),
            (QMessageBox.Yes, tr('是'), 'primary'),
        ]
        is_danger_confirm = (
            self._icon in (QMessageBox.Warning, QMessageBox.Critical)
            and bool(self._buttons_mask & QMessageBox.Yes)
            and bool(self._buttons_mask & QMessageBox.No)
        )

        focus_btn = None
        for std_btn, label, role in btn_specs:
            if not (self._buttons_mask & std_btn):
                continue
            if role == 'primary':
                variant = 'danger' if (is_danger_confirm and std_btn == QMessageBox.Yes) else 'primary'
                btn = AnimatedPrimaryButton(label, variant=variant, radius=10)
                btn.setFont(ui_font(10.0, QFont.Bold))
            else:
                btn = AnimatedSecondaryButton(label, variant='outline', radius=10)
                btn.setFont(ui_font(10.0, QFont.Medium))
            btn.setFixedHeight(36)
            btn.setMinimumWidth(86)
            btn.clicked.connect(lambda _=False, sb=std_btn: self._on_button_clicked(sb))
            self._button_map[std_btn] = btn
            btn_row.addWidget(btn)
            if self._default_button == std_btn:
                focus_btn = btn

        cl.addLayout(btn_row)

        if focus_btn is None and self._button_map:
            focus_btn = list(self._button_map.values())[-1]
        if focus_btn is not None:
            focus_btn.setDefault(True)
            focus_btn.setFocus()

        self.adjustSize()
        self.setMinimumWidth(content_w + (sm + 20) * 2)

    def _on_button_clicked(self, std_btn):
        self._result_button = std_btn
        self.accept()

    def _on_cancel_close(self):
        self._result_button = self._cancel_button
        self.reject()

    def result_button(self):
        return self._result_button

    def exec(self):
        super().exec()
        return self._result_button

    def paintEvent(self, event):
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(self.rect(), QBrush(QColor(0, 0, 0, 0)))
        p.end()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._first_show_animated:
            self._first_show_animated = True
            animate_window_open(self, rise_px=8)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and is_window_drag_target(self, event.position().toPoint()):
            self._drag_pos = event.globalPosition() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton and self._drag_pos is not None:
            self.move((event.globalPosition() - self._drag_pos).toPoint())
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._on_cancel_close()
            event.accept()
            return
        super().keyPressEvent(event)


def show_foxo_message_box(
    parent,
    icon,
    title: str,
    text: str,
    buttons=QMessageBox.Ok,
    default=QMessageBox.Ok,
):
    """弹出统一样式的 Foxo 无边框圆角消息对话框，返回被点击的 QMessageBox.StandardButton"""
    dlg = FoxoMessageDialog(
        parent=parent,
        icon=icon,
        title=title,
        text=text,
        buttons=buttons,
        default=default,
    )
    if parent is not None and isinstance(parent, QWidget):
        try:
            anchor = parent.window() if parent.window() is not None else parent
            if parent.testAttribute(Qt.WA_DontShowOnScreen) or anchor.testAttribute(Qt.WA_DontShowOnScreen):
                dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
            pw = anchor.frameGeometry()
            dlg.adjustSize()
            dw = dlg.size()
            dlg.move(
                pw.center().x() - dw.width() // 2,
                pw.center().y() - dw.height() // 2,
            )
        except Exception:
            pass
    return dlg.exec()
