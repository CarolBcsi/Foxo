"""Foxo 极简高端 UI 动效组件库（纯 QPainter 自绘 + 60fps 属性动画，零 Windows 透明残影）

视觉语言（Flat Minimalist - Warm Cream & Amber Orange）：
  - 基底：纯平暖白画布 (#FFF4F0) + 柔和分层表面 (#F9ECE6 / #FDF8F5) + 极细边框 (#EADAD3 / #DECBC2)
  - 主色：暖墨黑字 (#1D1D1F / #57534E / #8A827C) + 克制暖橙强调 (#FF9500 / #C46A00)
  - 动效：所有按钮、切换器、滑块、卡片、导航与状态均由 QPropertyAnimation / QVariantAnimation 驱动
"""

import math
import os
import sys
from PySide6.QtCore import (
    Qt, QObject, QEvent, QTimer, QRect, QRectF, QPoint, QPointF, QSize, Signal, Property,
    QPropertyAnimation, QVariantAnimation, QParallelAnimationGroup, QAbstractAnimation, QEasingCurve,
)
from PySide6.QtGui import (
    QColor, QPainter, QPen, QBrush, QLinearGradient, QFont, QFontDatabase,
    QPainterPath, QPalette, QIcon, QGuiApplication,
)
from PySide6.QtWidgets import (
    QApplication, QWidget, QFrame, QAbstractButton, QPushButton, QHBoxLayout, QVBoxLayout, QLabel,
    QSlider, QComboBox, QMenu, QWidgetAction, QSizePolicy,
    QDialog, QMessageBox, QScrollArea, QScrollBar, QLineEdit, QTextEdit,
    QTableWidget, QListWidget, QCheckBox, QRadioButton, QAbstractItemView,
    QStyledItemDelegate, QStyle, QStyleOptionComboBox,
)

from foxo.ui.motion import (
    current_motion_profile,
    make_ease_out,
    make_return_ease,
    make_spring_ease,
    make_press_ease,
    make_close_ease,
    draw_animated_checkmark,
    animate_popup_fade_in,
    animate_window_open,
    attach_smooth_scroll,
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


_COMBO_VIEW_QSS = """
QAbstractItemView {
    background: transparent;
    color: #1D1D1F;
    border: none;
    padding: 0px;
    selection-background-color: transparent;
    selection-color: #C46A00;
    outline: 0;
}
QAbstractItemView::item {
    background: transparent;
    border: none;
    padding: 0px;
}
"""


class _FlatComboItemDelegate(QStyledItemDelegate):
    """极简扁平下拉选项与补全项自绘代理（无原生灰框、圆角胶囊高亮与右侧橙色对勾）"""

    ROW_HEIGHT = 34

    def __init__(self, parent=None, combo: QComboBox = None):
        super().__init__(parent)
        self._combo = combo

    def sizeHint(self, option, index):
        return QSize(max(120, option.rect.width()), self.ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        is_active = self._combo is not None and index.row() == self._combo.currentIndex()
        is_hl = bool(option.state & (QStyle.State_Selected | QStyle.State_MouseOver))

        row_rect = QRectF(option.rect).adjusted(4.0, 1.5, -4.0, -1.5)
        if is_active and is_hl:
            bg = QColor('#FAEBDD')
        elif is_active:
            bg = QColor('#F9EFE7')
        elif is_hl:
            bg = QColor('#F3E3DC')
        else:
            bg = None

        if bg is not None:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(bg))
            painter.drawRoundedRect(row_rect, 8.0, 8.0)

        if is_active:
            bar_rect = QRectF(row_rect.left() + 4.5, row_rect.center().y() - 7.0, 2.5, 14.0)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(QColor('#FF9500')))
            painter.drawRoundedRect(bar_rect, 1.25, 1.25)

        text = str(index.data(Qt.DisplayRole) or '')
        font = ui_font(9.6, QFont.Bold if is_active else QFont.Medium)
        painter.setFont(font)
        painter.setPen(QPen(QColor('#C46A00') if is_active else QColor('#1D1D1F')))

        left_pad = 13.0 if is_active else 10.0
        right_pad = 26.0 if self._combo is not None else 10.0
        text_left = row_rect.left() + left_pad
        avail_w = max(24, int(row_rect.right() - right_pad - text_left))
        elided = painter.fontMetrics().elidedText(text, Qt.ElideRight, avail_w)
        painter.drawText(
            QRectF(text_left, row_rect.top(), float(avail_w), row_rect.height()),
            Qt.AlignVCenter | Qt.AlignLeft,
            elided,
        )

        if is_active:
            cx = row_rect.right() - 14.0
            cy = row_rect.center().y()
            painter.setPen(QPen(QColor('#FF9500'), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            painter.drawLine(QPointF(cx - 4.0, cy + 0.3), QPointF(cx - 1.2, cy + 3.2))
            painter.drawLine(QPointF(cx - 1.2, cy + 3.2), QPointF(cx + 4.4, cy - 2.8))

        painter.restore()


class _FlatPopoverFrameFilter(QObject):
    """为 QComboBoxPrivateContainer / QCompleter 弹出浮层自绘圆角柔影卡片"""

    SHADOW_MARGIN = 6
    INNER_PAD = 4
    TOTAL_MARGIN = 10
    RADIUS = 12.0

    def __init__(self, target: QObject, combo: QComboBox = None, draw_shadow: bool = True):
        super().__init__(target)
        self._combo = combo
        self._draw_shadow = bool(draw_shadow)
        self._adjusting = False
        self._positioned_by_combo = False

    def eventFilter(self, obj, event):
        etype = event.type()
        if etype == QEvent.Paint:
            p = QPainter(obj)
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setCompositionMode(QPainter.CompositionMode_Clear)
            p.fillRect(obj.rect(), QBrush(QColor(0, 0, 0, 0)))
            p.setCompositionMode(QPainter.CompositionMode_SourceOver)

            w, h = float(obj.width()), float(obj.height())
            if self._draw_shadow:
                sm = float(self.SHADOW_MARGIN)
                content = QRectF(sm, sm, max(2.0, w - 2.0 * sm), max(2.0, h - 2.0 * sm))
                for ex, alpha in ((5.0, 5), (3.5, 9), (2.0, 14), (1.0, 18)):
                    p.setPen(Qt.NoPen)
                    p.setBrush(QBrush(QColor(29, 29, 31, alpha)))
                    p.drawRoundedRect(
                        content.adjusted(-ex, -ex + 1.5, ex, ex + 1.5),
                        self.RADIUS + ex * 0.4,
                        self.RADIUS + ex * 0.4,
                    )
            else:
                content = QRectF(0.6, 0.6, max(2.0, w - 1.2), max(2.0, h - 1.2))

            p.setBrush(QBrush(QColor('#FDF8F5')))
            p.setPen(QPen(QColor('#DECBC2'), 1.0))
            p.drawRoundedRect(content, self.RADIUS, self.RADIUS)

            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 130), 1.0))
            p.drawRoundedRect(content.adjusted(1.0, 1.0, -1.0, -1.0), max(1.0, self.RADIUS - 1.0), max(1.0, self.RADIUS - 1.0))
            p.end()
            return True
        if etype == QEvent.Show and self._combo is not None and not self._adjusting:
            if self._positioned_by_combo:
                self._positioned_by_combo = False
            else:
                self._adjusting = True
                try:
                    _position_combobox_popup(self._combo)
                finally:
                    self._adjusting = False
        return super().eventFilter(obj, event)


def _position_combobox_popup(combo: QComboBox):
    """按条目数量与最长文案精确对齐弹出浮层位置（距控件 4px 间隙、防溢出屏幕）"""
    view = combo.view()
    if view is None:
        return
    container = view.parentWidget()
    if container is None:
        return

    sm = _FlatPopoverFrameFilter.SHADOW_MARGIN
    tm = _FlatPopoverFrameFilter.TOTAL_MARGIN
    row_h = _FlatComboItemDelegate.ROW_HEIGHT

    count = max(1, combo.count())
    max_vis = max(1, min(count, combo.maxVisibleItems() or 10, 10))
    fm = combo.fontMetrics()
    try:
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(ui_font(9.6, QFont.Bold))
    except Exception:
        pass
    max_text_w = 0
    for i in range(min(combo.count(), 60)):
        tw = fm.horizontalAdvance(str(combo.itemText(i) or ''))
        if tw > max_text_w:
            max_text_w = tw
    card_w = max(max(120, combo.width()), min(440, max_text_w + 56))
    list_h = max_vis * row_h + 2
    popup_w = card_w + 2 * sm
    popup_h = list_h + 2 * tm

    top_left = combo.mapToGlobal(QPoint(0, 0))
    gx, gy = top_left.x(), top_left.y()
    x = gx - sm
    y = gy + combo.height() + 4 - sm

    screen = None
    try:
        screen = combo.screen() or QApplication.screenAt(top_left) or QApplication.primaryScreen()
    except Exception:
        screen = None
    if screen is not None:
        avail = screen.availableGeometry()
        if (y + popup_h - sm) > avail.bottom():
            above_y = gy - popup_h + sm - 4
            if (above_y + sm) >= avail.top() or (gy - avail.top()) > (avail.bottom() - (gy + combo.height())):
                y = max(avail.top() - sm + 4, above_y)
        min_x = avail.left() - sm + 4
        max_x = avail.right() - popup_w + sm - 4
        if max_x >= min_x:
            x = max(min_x, min(max_x, x))

    container.setGeometry(int(x), int(y), int(popup_w), int(popup_h))


def build_light_palette() -> QPalette:
    """构建 Foxo 浅色主题调色板，避免 Windows 深色模式下 Fusion 回退到暗色文字/底色"""
    pal = QPalette()
    bg_window = QColor('#FFF4F0')
    bg_base = QColor('#FDF8F5')
    bg_alt = QColor('#F9ECE6')
    bg_btn = QColor('#F3E3DC')
    fg_text = QColor('#1D1D1F')
    fg_muted = QColor('#8A827C')
    accent = QColor('#FF9500')
    accent_dark = QColor('#C46A00')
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
        pal.setColor(group, QPalette.ColorRole.Light, bg_base)
        pal.setColor(group, QPalette.ColorRole.Midlight, bg_btn)
        pal.setColor(group, QPalette.ColorRole.Mid, QColor('#DECBC2'))
        pal.setColor(group, QPalette.ColorRole.Dark, fg_muted)
        pal.setColor(group, QPalette.ColorRole.Shadow, QColor('#8A827C'))
        pal.setColor(group, QPalette.ColorRole.Highlight, accent)
        pal.setColor(group, QPalette.ColorRole.HighlightedText, white)
        pal.setColor(group, QPalette.ColorRole.Link, accent_dark)
        pal.setColor(group, QPalette.ColorRole.LinkVisited, QColor('#995200'))

    disabled = QPalette.ColorGroup.Disabled
    pal.setColor(disabled, QPalette.ColorRole.Window, bg_window)
    pal.setColor(disabled, QPalette.ColorRole.WindowText, fg_muted)
    pal.setColor(disabled, QPalette.ColorRole.Base, bg_window)
    pal.setColor(disabled, QPalette.ColorRole.AlternateBase, bg_window)
    pal.setColor(disabled, QPalette.ColorRole.Text, fg_muted)
    pal.setColor(disabled, QPalette.ColorRole.PlaceholderText, fg_muted)
    pal.setColor(disabled, QPalette.ColorRole.Button, bg_btn)
    pal.setColor(disabled, QPalette.ColorRole.ButtonText, fg_muted)
    pal.setColor(disabled, QPalette.ColorRole.Highlight, QColor('#EADAD3'))
    pal.setColor(disabled, QPalette.ColorRole.HighlightedText, QColor('#8A827C'))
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
    """将 QComboBox 弹出列表统一为扁平圆角卡片浮层（透明外壳 + 自绘代理 + 平滑滚动）"""
    try:
        opt = QStyleOptionComboBox()
        opt.initFrom(combo)
        if combo.style().styleHint(QStyle.SH_ComboBox_Popup, opt, combo) != 0:
            cur_qss = combo.styleSheet() or ''
            if 'combobox-popup' not in cur_qss:
                combo.setStyleSheet((cur_qss + '\nQComboBox { combobox-popup: 0; }').strip())
    except Exception:
        pass
    view = combo.view()
    if view is None:
        return
    if isinstance(view, QFrame):
        view.setFrameShape(QFrame.NoFrame)
    view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    view.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    view.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    view.setUniformItemSizes(True)
    view.setFocusPolicy(Qt.NoFocus)
    view.setMouseTracking(True)
    if not isinstance(view.itemDelegate(), _FlatComboItemDelegate):
        view.setItemDelegate(_FlatComboItemDelegate(view, combo=combo))
    attach_smooth_scroll(view)

    view.setAutoFillBackground(False)
    view.setStyleSheet(_COMBO_VIEW_QSS)
    viewport = view.viewport()
    if viewport is not None:
        viewport.setMouseTracking(True)
        viewport.setAutoFillBackground(False)
        viewport.setStyleSheet('background: transparent;')

    container = view.parentWidget()
    if container is not None:
        container.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        container.setAttribute(Qt.WA_TranslucentBackground, True)
        container.setAttribute(Qt.WA_NoSystemBackground, True)
        container.setAutoFillBackground(False)
        if isinstance(container, QFrame):
            container.setFrameShape(QFrame.NoFrame)
        container.setStyleSheet('QFrame { background: transparent; border: none; }')
        for ch in container.children():
            if isinstance(ch, QWidget) and ch.metaObject().className() == 'QComboBoxPrivateScroller':
                ch.hide()
                ch.setMaximumHeight(0)
        lay = container.layout()
        if lay is not None:
            tm = _FlatPopoverFrameFilter.TOTAL_MARGIN
            lay.setContentsMargins(tm, tm, tm, tm)
            lay.setSpacing(0)
        flt = getattr(container, '_foxo_popover_filter', None)
        if flt is None:
            flt = _FlatPopoverFrameFilter(container, combo=combo, draw_shadow=True)
            container.installEventFilter(flt)
            container._foxo_popover_filter = flt


def style_completer_popup(completer):
    """将 QCompleter 自动补全浮层统一为扁平圆角卡片 + 自绘代理 + 平滑滚动"""
    if completer is None:
        return
    popup = completer.popup()
    if popup is None:
        return
    popup.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    popup.setAttribute(Qt.WA_TranslucentBackground, True)
    popup.setAttribute(Qt.WA_NoSystemBackground, True)
    popup.setAutoFillBackground(False)
    if isinstance(popup, QFrame):
        popup.setFrameShape(QFrame.NoFrame)
    popup.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    popup.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
    popup.setUniformItemSizes(True)
    popup.setFocusPolicy(Qt.NoFocus)
    popup.setMouseTracking(True)
    if not isinstance(popup.itemDelegate(), _FlatComboItemDelegate):
        popup.setItemDelegate(_FlatComboItemDelegate(popup, combo=None))
    attach_smooth_scroll(popup)
    popup.setStyleSheet(
        'QAbstractItemView { background: transparent; border: none; padding: 5px; outline: 0; '
        'selection-background-color: transparent; selection-color: #C46A00; }'
        'QAbstractItemView::item { background: transparent; border: none; }'
    )
    vp = popup.viewport()
    if vp is not None:
        vp.setMouseTracking(True)
        vp.setAutoFillBackground(False)
        vp.setStyleSheet('background: transparent;')
    flt = getattr(popup, '_foxo_popover_filter', None)
    if flt is None:
        flt = _FlatPopoverFrameFilter(popup, combo=None, draw_shadow=False)
        popup.installEventFilter(flt)
        popup._foxo_popover_filter = flt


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
        p.setBrush(QBrush(QColor('#EDE0D9')))
        p.drawRoundedRect(QRectF(pad, cy - 2.0, track_w, 4.0), 2.0, 2.0)

        # 暖橙扁平进度条
        if kx > pad + 1.0:
            p.setBrush(QBrush(QColor('#FF9500') if self.isEnabled() else QColor('#FFC980')))
            p.drawRoundedRect(QRectF(pad, cy - 2.0, kx - pad, 4.0), 2.0, 2.0)

        # 悬停/按下极轻光晕
        glow_p = max(self._hover_p, self._press_p)
        if glow_p > 0.02 and self.isEnabled():
            outer_r = 10.5 + 2.0 * self._press_p
            p.setBrush(QBrush(QColor(255, 149, 0, int(24 * glow_p))))
            p.drawEllipse(QPointF(kx, cy), outer_r, outer_r)
            p.setBrush(QBrush(QColor(255, 149, 0, int(40 * glow_p))))
            p.drawEllipse(QPointF(kx, cy), 9.0 + 1.0 * self._press_p, 9.0 + 1.0 * self._press_p)

        # 拇指轻影与浅瓷拇指
        thumb_r = 6.8 + 0.35 * self._hover_p + 0.8 * self._press_p
        p.setBrush(QBrush(QColor(29, 29, 31, int(26 + 12 * self._press_p))))
        p.drawEllipse(QPointF(kx, cy + 1.0), thumb_r, thumb_r)

        p.setBrush(QBrush(QColor('#FFFDFC')))
        ring_col = _lerp_color(QColor('#DECBC2'), QColor('#FF9500'), max(self._hover_p * 0.7, self._press_p))
        if not self.isEnabled():
            ring_col = QColor('#EADAD3')
        p.setPen(QPen(ring_col, 1.8))
        p.drawEllipse(QPointF(kx, cy), thumb_r - 1.0, thumb_r - 1.0)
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
        view = self.view()
        container = view.parentWidget() if view is not None else None
        flt = getattr(container, '_foxo_popover_filter', None) if container is not None else None
        if flt is not None:
            flt._positioned_by_combo = True
        super().showPopup()
        if flt is not None:
            flt._positioned_by_combo = False
        _position_combobox_popup(self)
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
        col = _lerp_color(QColor('#57534E'), QColor('#C46A00'), highlight) if self.isEnabled() else QColor('#8A827C')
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
    """极简胶囊拨动开关（拇指弹性拉伸 + 纯平高亮轨）"""

    def __init__(self, checked=False, accent='#FF9500', parent=None):
        super().__init__(parent)
        self._accent = QColor(accent)
        self._offset = 1.0 if checked else 0.0
        self._hover_p = 0.0
        self._press_p = 0.0
        self._stretch_p = 0.0

        self._anim = QPropertyAnimation(self, b'offset', self)
        self._anim.setDuration(210)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(150)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._press_anim = QPropertyAnimation(self, b'pressProgress', self)
        self._press_anim.setDuration(85)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._stretch_anim = QPropertyAnimation(self, b'pressStretch', self)
        self._stretch_anim.setDuration(85)
        self._stretch_anim.setEasingCurve(QEasingCurve.OutCubic)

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

    def _get_ps(self):
        return self._stretch_p

    def _set_ps(self, v):
        self._stretch_p = float(v)
        self.update()

    pressStretch = Property(float, _get_ps, _set_ps)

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
            self._press_anim.setDuration(min(85, profile.press_ms))
            self._press_anim.setEasingCurve(make_press_ease())
            self._press_anim.setStartValue(self._press_p)
            self._press_anim.setEndValue(1.0)
            self._press_anim.start()

            self._stretch_anim.stop()
            self._stretch_anim.setDuration(85)
            self._stretch_anim.setEasingCurve(QEasingCurve.OutCubic)
            self._stretch_anim.setStartValue(self._stretch_p)
            self._stretch_anim.setEndValue(1.0)
            self._stretch_anim.start()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        self._press_anim.stop()
        self._press_anim.setDuration(180)
        self._press_anim.setEasingCurve(QEasingCurve.OutBack)
        self._press_anim.setStartValue(self._press_p)
        self._press_anim.setEndValue(0.0)
        self._press_anim.start()

        self._stretch_anim.stop()
        self._stretch_anim.setDuration(180)
        self._stretch_anim.setEasingCurve(QEasingCurve.OutBack)
        self._stretch_anim.setStartValue(self._stretch_p)
        self._stretch_anim.setEndValue(0.0)
        self._stretch_anim.start()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        w, h = float(self.width()), float(self.height())
        r = h / 2.0
        clamped_off = max(0.0, min(1.0, self._offset))

        off_track = QColor('#E2D2CA') if self.isEnabled() else QColor('#EADAD3')
        if self._hover_p > 0.01 and self.isEnabled():
            off_track = _lerp_color(off_track, QColor('#D7C4BA'), self._hover_p)
        on_track = self._accent if self.isEnabled() else QColor('#FFC980')
        if self._hover_p > 0.01 and self.isEnabled():
            on_track = _lerp_color(on_track, on_track.darker(104), self._hover_p)
        track_col = _lerp_color(off_track, on_track, clamped_off)

        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(track_col))
        p.drawRoundedRect(QRectF(0, 0, w, h), r, r)

        if self._hover_p > 0.02 and self.isEnabled():
            ring = QColor(self._accent.red(), self._accent.green(), self._accent.blue(), int(40 * self._hover_p))
            p.setPen(QPen(ring, 1.3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(0.65, 0.65, w - 1.3, h - 1.3), r - 0.5, r - 0.5)

        # iOS 风格弹性拉伸胶囊拇指（按压时朝目标方向展宽 +3.5px）
        margin = 3.0
        thumb_d = h - margin * 2.0
        motion_stretch = math.sin(clamped_off * math.pi) * 4.0
        press_stretch = max(self._press_p, self._stretch_p) * 3.5
        thumb_w = min(w - margin * 2.0, thumb_d + max(motion_stretch, press_stretch))
        travel = max(0.0, w - thumb_w - margin * 2.0)
        x = margin + travel * self._offset
        x = max(margin - 0.6, min(w - margin - thumb_w + 0.6, x))
        tr_radius = thumb_d / 2.0

        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor(29, 29, 31, 24)))
        p.drawRoundedRect(QRectF(x, margin + 0.9, thumb_w, thumb_d), tr_radius, tr_radius)

        p.setBrush(QBrush(QColor('#FFFDFC')))
        p.drawRoundedRect(QRectF(x, margin, thumb_w, thumb_d), tr_radius, tr_radius)
        p.end()


class PulseStatusDot(QWidget):
    """运行状态呼吸灯：双层水波纹脉动 + 颜色平滑过渡"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(16, 16)
        self._active = False
        self._phase = 0.0
        self._color = QColor('#B8AEA8')
        self._from_color = QColor('#B8AEA8')
        self._target_color = QColor('#B8AEA8')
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
        new_col = QColor(color) if color else QColor('#34C759' if active else '#B8AEA8')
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
        self._anim.setEasingCurve(make_spring_ease(0.7 if self._kind in ('gear', 'refresh') and profile.uses_spring else 0.0))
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
            bg = _lerp_color(QColor(255, 255, 255, 0), QColor('#FDECEB'), max(self._hover_p, self._press_p))
            fg = _lerp_color(QColor('#57534E'), QColor('#FF3B30'), max(self._hover_p, self._press_p))
        else:
            bg = _lerp_color(QColor(255, 255, 255, 0), QColor('#F3E3DC'), max(self._hover_p, self._press_p))
            fg = _lerp_color(QColor('#57534E'), QColor('#1D1D1F'), max(self._hover_p, self._press_p))
        if self._press_p > 0.02:
            bg = _lerp_color(bg, QColor('#EDE0D9') if self._kind != 'close' else QColor('#FAD8D6'), self._press_p)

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
        elif self._kind == 'refresh':
            p.save()
            p.translate(cx, cy)
            p.rotate(45.0 * self._hover_p + 120.0 * self._press_p)
            r = 5.8
            # 275 度顺时针圆弧，末端位于右上方 35°
            p.drawArc(QRectF(-r, -r, r * 2.0, r * 2.0), 310 * 16, -275 * 16)
            rad = math.radians(35.0)
            tip = QPointF(r * math.cos(rad), -r * math.sin(rad))
            # 顺时针切线反方向（指向弧线后方）
            back_ang = math.atan2(-math.cos(rad), -math.sin(rad))
            wing_len = 3.1
            for offset in (-0.65, 0.65):
                ang = back_ang + offset
                p.drawLine(
                    tip,
                    QPointF(tip.x() + wing_len * math.cos(ang), tip.y() + wing_len * math.sin(ang)),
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
        self.setFixedHeight(74 if layout_style == 'horizontal' else 134)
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
        press_p = max(0.0, self._press_p)
        scale = min(1.0, 1.0 - 0.012 * press_p)

        p.save()
        p.translate(w / 2.0, h / 2.0)
        p.scale(scale, scale)
        p.translate(-w / 2.0, -h / 2.0)

        rect = QRectF(3.0, 3.5, w - 6.0, h - 7.0)

        # 暖瓷扁平卡片表面：未选分组灰粉 #F9ECE6 -> 悬停 #F3E3DC -> 选中高亮浅瓷 #FDF8F5（零投影、零渐变）
        rest_or_hover = _lerp_color(QColor('#F9ECE6'), QColor('#F3E3DC'), self._hover_p)
        bg_col = _lerp_color(rest_or_hover, QColor('#FDF8F5'), self._select_p)
        if press_p > 0.01:
            bg_col = _lerp_color(bg_col, QColor('#EDE0D9'), press_p * 0.45)

        border_col = _lerp_color(
            _lerp_color(QColor('#EADAD3'), QColor('#DECBC2'), self._hover_p),
            QColor('#FF9500'),
            self._select_p,
        )
        border_w = 1.0 + 0.25 * self._select_p
        p.setBrush(QBrush(bg_col))
        p.setPen(QPen(border_col, border_w))
        p.drawRoundedRect(rect, 14.0, 14.0)

        pill_bg = _lerp_color(
            _lerp_color(QColor('#EDE0D9'), QColor('#E5D5CC'), self._hover_p),
            QColor('#FAEBDD'),
            self._select_p,
        )
        icon_fg = _lerp_color(
            _lerp_color(QColor('#57534E'), QColor('#1D1D1F'), self._hover_p),
            QColor('#FF9500'),
            self._select_p,
        )
        title_col = QColor('#1D1D1F')
        desc_col = QColor('#8A827C')
        icon_scale = 1.0 + 0.05 * self._hover_p - 0.03 * press_p

        if self._layout_style == 'horizontal':
            # 左侧 3px 暖橙指示胶囊（仅悬停/选中优雅浮现）
            ind_p = max(self._hover_p * 0.55, self._select_p)
            if ind_p > 0.02:
                bar_h = 26.0 * ind_p
                ind_col = QColor(255, 149, 0, int(245 * ind_p))
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(ind_col))
                p.drawRoundedRect(
                    QRectF(rect.left() + 6.0, rect.center().y() - bar_h / 2.0, 3.0, bar_h),
                    1.5, 1.5,
                )

            icon_cx = rect.left() + 36.0
            icon_cy = rect.center().y()
            p.save()
            p.translate(icon_cx, icon_cy)
            p.scale(icon_scale, icon_scale)
            p.translate(-icon_cx, -icon_cy)
            pill = QRectF(icon_cx - 19.0, icon_cy - 19.0, 38.0, 38.0)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(pill_bg))
            p.drawRoundedRect(pill, 10.0, 10.0)
            self._draw_icon(p, icon_cx, icon_cy, icon_fg)
            p.restore()

            text_x = rect.left() + 66.0
            text_w = max(80.0, rect.width() - 114.0)
            p.setPen(QPen(title_col))
            p.setFont(ui_font(10.8, QFont.Bold))
            p.drawText(QRectF(text_x, rect.center().y() - 20.0, text_w, 22.0), Qt.AlignVCenter | Qt.AlignLeft, self._title)

            p.setPen(QPen(desc_col))
            p.setFont(ui_font(9.2, QFont.Medium))
            p.drawText(QRectF(text_x, rect.center().y() + 2.0, text_w, 19.0), Qt.AlignVCenter | Qt.AlignLeft, self._desc)

            # 右侧极简圆环 + 渐进描边对勾
            chk_cx, chk_cy = rect.right() - 24.0, rect.center().y()
            chk_r = 9.0
            if self._select_p > 0.05:
                c_fill = _lerp_color(QColor('#FDF8F5'), QColor('#FF9500'), self._select_p)
                p.setPen(QPen(_lerp_color(QColor('#DECBC2'), QColor('#FF9500'), self._select_p), 1.5))
                p.setBrush(QBrush(c_fill))
                p.drawEllipse(QPointF(chk_cx, chk_cy), chk_r, chk_r)
                tick_p = (self._select_p - 0.25) / 0.75
                if tick_p > 0.02:
                    draw_animated_checkmark(p, chk_cx, chk_cy, 1.0, tick_p, QColor(255, 255, 255, 255), 1.9)
            else:
                p.setPen(QPen(_lerp_color(QColor('#DECBC2'), QColor('#CBB5AA'), self._hover_p), 1.5))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(chk_cx, chk_cy), chk_r, chk_r)
        else:
            # 垂直双列卡：右上角指示圆徽标 + 居中 46x46 图标胶囊 + 居中标题描述
            if self._select_p > 0.05:
                chk_cx, chk_cy = rect.right() - 16, rect.top() + 16
                chk_r = 8.0 * min(1.0, self._select_p * 1.15)
                dot_c = QColor('#FF9500')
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
            p.drawRoundedRect(pill, 13, 13)

            self._draw_icon(p, icon_cx, icon_cy, icon_fg)
            p.restore()

            p.setPen(QPen(title_col))
            p.setFont(ui_font(11.0, QFont.Bold))
            p.drawText(QRectF(rect.left() + 8, rect.top() + 70, rect.width() - 16, 24), Qt.AlignCenter, self._title)

            p.setPen(QPen(desc_col))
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
        elif self._icon_type == 'hotkeys':
            # 极简键盘图标
            p.drawRoundedRect(QRectF(cx - 8.0, cy - 5.2, 16.0, 10.4), 2.3, 2.3)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(color))
            for dx in (-4.5, -1.5, 1.5, 4.5):
                p.drawEllipse(QPointF(cx + dx, cy - 1.8), 0.9, 0.9)
            p.setPen(QPen(color, 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawLine(QPointF(cx - 4.0, cy + 2.0), QPointF(cx + 4.0, cy + 2.0))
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
                bg = QColor(243, 227, 220, int(235 * hover_alpha))
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(bg))
                p.drawRoundedRect(QRectF(0, 1, w, h - 2), 9, 9)
        else:
            bg = _lerp_color(
                _lerp_color(QColor(255, 255, 255, 0), QColor('#F3E3DC'), self._hover_p),
                QColor('#FDF8F5'),
                self._select_p,
            )
            p.setPen(QPen(QColor(234, 218, 211, int(255 * self._select_p)), 1.0) if self._select_p > 0.02 else Qt.NoPen)
            p.setBrush(QBrush(bg))
            p.drawRoundedRect(QRectF(0.5, 1.0, w - 1.0, h - 2.0), 9, 9)

            # 左侧竖向微胶囊指示条
            if self._select_p > 0.05:
                bar_h = 18.0 * self._select_p
                ind_col = QColor('#FF9500')
                ind_col.setAlpha(int(255 * self._select_p))
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(ind_col))
                p.drawRoundedRect(QRectF(4.0, (h - bar_h) / 2.0, 3.0, bar_h), 1.5, 1.5)

        icon_fg = _lerp_color(
            _lerp_color(QColor('#57534E'), QColor('#1D1D1F'), self._hover_p),
            QColor('#FF9500'),
            self._select_p,
        )
        txt_fg = _lerp_color(
            QColor('#57534E'),
            QColor('#1D1D1F'),
            max(self._hover_p, self._select_p),
        )
        shift_x = 3.0 * self._hover_p * (1.0 - 0.3 * self._select_p) - 0.8 * self._press_p
        press_s = 1.0 - 0.018 * self._press_p
        p.save()
        p.translate(w / 2.0, h / 2.0)
        p.scale(press_s, press_s)
        p.translate(-w / 2.0, -h / 2.0)

        self._draw_icon(p, 22.0 + shift_x, h / 2.0, icon_fg)

        p.setPen(QPen(txt_fg))
        weight = QFont.Bold if self._select_p > 0.45 else QFont.Medium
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
        w = max(88, fm.horizontalAdvance(self.text().replace('&', '')) + 40)
        h = max(36, fm.height() + 16)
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

        press_p = max(0.0, self._press_p)
        scale = min(1.0, 1.0 - 0.018 * press_p)

        p.save()
        p.translate(w / 2.0, h / 2.0)
        p.scale(scale, scale)
        p.translate(-w / 2.0, -h / 2.0)

        rect = QRectF(2.5, 2.5, w - 5.0, h - 5.0)

        if not self.isEnabled():
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor('#EDE0D9')))
            p.drawRoundedRect(rect, self._radius, self._radius)
            p.setPen(QPen(QColor('#A69D96')))
            p.setFont(self.font())
            p.drawText(rect, Qt.AlignCenter, self.text())
            p.restore()
            p.end()
            return

        # 极简扁平纯色填充（零投影、零渐变）：暖橙 #FF9500 / 警示红 #FF3B30
        p_fill = _lerp_color(QColor('#FF9500'), QColor('#F28B00'), self._hover_p)
        d_fill = _lerp_color(QColor('#FF3B30'), QColor('#E53228'), self._hover_p)
        fill_col = _lerp_color(p_fill, d_fill, self._danger_p)
        press_target = _lerp_color(QColor('#D97A00'), QColor('#CC2920'), self._danger_p)
        fill_col = _lerp_color(fill_col, press_target, press_p)

        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(fill_col))
        p.drawRoundedRect(rect, self._radius, self._radius)

        # 顶部极细微高光线，增添扁平层次质感
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 45), 1.0))
        p.drawRoundedRect(rect.adjusted(0.6, 0.6, -0.6, -0.6), max(1.0, self._radius - 0.6), max(1.0, self._radius - 0.6))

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
        pad_x = 26 if self._variant == 'ghost' else (24 if self._variant == 'chip' else 34)
        w = max(54, fm.horizontalAdvance(self.text().replace('&', '')) + pad_x)
        h = max(28, fm.height() + 12)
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
            p.setBrush(QBrush(QColor('#F9ECE6')))
            p.setPen(QPen(QColor('#EADAD3'), 1.0))
            p.drawRoundedRect(rect, self._radius, self._radius)
            p.setPen(QPen(QColor('#A69D96')))
            p.setFont(self.font())
            p.drawText(rect, Qt.AlignCenter, self.text())
            p.end()
            return

        press_p = max(0.0, self._press_p)
        scale = min(1.0, 1.0 - 0.015 * press_p)
        p.save()
        p.translate(w / 2.0, h / 2.0)
        p.scale(scale, scale)
        p.translate(-w / 2.0, -h / 2.0)

        v = self._variant
        if v == 'ghost':
            bg = _lerp_color(QColor(255, 255, 255, 0), QColor('#F3E3DC'), self._hover_p)
            if press_p > 0.01:
                bg = _lerp_color(bg, QColor('#EDE0D9'), press_p)
            bdr = QColor(0, 0, 0, 0)
            fg = _lerp_color(QColor('#57534E'), QColor('#1D1D1F'), max(self._hover_p, press_p))
        elif v == 'danger_ghost':
            bg = _lerp_color(QColor('#FDECEB'), QColor('#FAD8D6'), self._hover_p)
            bdr = _lerp_color(QColor('#F5B8B4'), QColor('#EE9B96'), self._hover_p)
            fg = _lerp_color(QColor('#D70015'), QColor('#B30012'), self._hover_p)
        elif v in ('accent_soft', 'accent_ghost'):
            bg = _lerp_color(QColor('#FAEBDD'), QColor('#F5DFC9'), self._hover_p)
            if press_p > 0.01:
                bg = _lerp_color(bg, QColor('#EED1B4'), press_p)
            bdr = _lerp_color(QColor('#F0C999'), QColor('#E5B67D'), self._hover_p)
            fg = QColor('#C46A00')
        elif v == 'chip':
            bg = _lerp_color(
                _lerp_color(QColor('#F9ECE6'), QColor('#F3E3DC'), self._hover_p),
                QColor('#FAEBDD'),
                self._active_p,
            )
            bdr = _lerp_color(
                _lerp_color(QColor('#DECBC2'), QColor('#CBB5AA'), self._hover_p),
                QColor('#FF9500'),
                self._active_p,
            )
            fg = _lerp_color(
                _lerp_color(QColor('#57534E'), QColor('#1D1D1F'), self._hover_p),
                QColor('#C46A00'),
                self._active_p,
            )
        else:  # outline
            bg = _lerp_color(
                _lerp_color(QColor('#F9ECE6'), QColor('#F3E3DC'), self._hover_p),
                QColor('#FAEBDD'),
                self._active_p,
            )
            if press_p > 0.01:
                bg = _lerp_color(bg, QColor('#EDE0D9'), press_p)
            bdr = _lerp_color(
                _lerp_color(QColor('#DECBC2'), QColor('#CBB5AA'), self._hover_p),
                QColor('#FF9500'),
                self._active_p,
            )
            fg = _lerp_color(
                QColor('#1D1D1F'),
                QColor('#C46A00'),
                self._active_p,
            )

        p.setBrush(QBrush(bg))
        if bdr.alpha() > 0:
            p.setPen(QPen(bdr, 1.0))
        else:
            p.setPen(Qt.NoPen)
        p.drawRoundedRect(rect, self._radius, self._radius)

        p.setPen(QPen(fg))
        p.setFont(self.font())
        label = self.text()
        if v == 'ghost':
            align = (Qt.AlignVCenter | Qt.AlignLeft) if label.startswith('←') else Qt.AlignCenter
            text_rect = rect.adjusted(6, 0, -6, 0)
        else:
            align = Qt.AlignCenter
            text_rect = rect
        p.drawText(text_rect, align, label)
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

        # 暖瓷扁平底轨
        p.setPen(QPen(QColor('#E3D3CB'), 1.0))
        p.setBrush(QBrush(QColor('#EDE0D9')))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), self._radius, self._radius)

        pad = self._pad
        inner_r = max(4.0, self._radius - pad + 0.5)
        seg_w = (w - 2.0 * pad) / n

        # 悬停未选中项柔亮背板
        if self._hover_idx >= 0 and self._hover_idx != self._current_idx and self._hover_p > 0.02:
            hov_rect = QRectF(pad + self._hover_idx * seg_w + 1.0, pad + 1.0, max(4.0, seg_w - 2.0), h - 2.0 * pad - 2.0)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(253, 248, 245, int(145 * self._hover_p))))
            p.drawRoundedRect(hov_rect, max(3.0, inner_r - 1.0), max(3.0, inner_r - 1.0))

        # 运动中段轻微果冻拉伸
        travel_delta = abs(self._thumb_pos - round(self._thumb_pos))
        stretch_x = min(6.0, travel_delta * 10.0)
        thumb_x = max(pad - 1.0, min(w - pad - seg_w + 1.0, pad + seg_w * self._thumb_pos - stretch_x * 0.5))
        thumb_rect = QRectF(thumb_x, pad, seg_w + stretch_x, h - 2.0 * pad)

        # 滑块极轻底边线
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor(29, 29, 31, 16)))
        p.drawRoundedRect(thumb_rect.translated(0, 1.0), inner_r, inner_r)

        # 暖白高亮浮起滑块 #FDF8F5 + 细边框
        p.setBrush(QBrush(QColor('#FDF8F5')))
        p.setPen(QPen(QColor('#E5D5CD'), 1.0))
        p.drawRoundedRect(thumb_rect, inner_r, inner_r)

        # 各段文本
        for i, (_key, label) in enumerate(self._options):
            seg_rect = QRectF(pad + i * seg_w, pad, seg_w, h - 2.0 * pad)
            active_w = max(0.0, 1.0 - abs(self._thumb_pos - i))
            hover_w = self._hover_p if i == self._hover_idx else 0.0
            base_col = _lerp_color(QColor('#57534E'), QColor('#1D1D1F'), hover_w)
            fg = _lerp_color(base_col, QColor('#1D1D1F'), active_w)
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

        rect = QRectF(3.0, 3.5, w - 6.0, h - 7.0)

        bg_col = _lerp_color(
            _lerp_color(QColor('#F9ECE6'), QColor('#F3E3DC'), self._hover_p),
            QColor('#FDF8F5'),
            self._select_p,
        )
        border_col = _lerp_color(
            _lerp_color(QColor('#EADAD3'), QColor('#DECBC2'), self._hover_p),
            QColor('#FF9500'),
            self._select_p,
        )
        p.setBrush(QBrush(bg_col))
        p.setPen(QPen(border_col, 1.0 + 0.25 * self._select_p))
        p.drawRoundedRect(rect, 14.0, 14.0)

        # 左侧 42x42 图标胶囊
        icon_cx, icon_cy = rect.left() + 36.0, rect.center().y()
        icon_scale = 1.0 + 0.05 * self._hover_p - 0.03 * press_p
        p.save()
        p.translate(icon_cx, icon_cy)
        p.scale(icon_scale, icon_scale)
        p.translate(-icon_cx, -icon_cy)
        pill = QRectF(icon_cx - 21.0, icon_cy - 21.0, 42.0, 42.0)
        pill_bg = _lerp_color(
            _lerp_color(QColor('#EDE0D9'), QColor('#E5D5CC'), self._hover_p),
            QColor('#FAEBDD'),
            self._select_p,
        )
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(pill_bg))
        p.drawRoundedRect(pill, 12.0, 12.0)
        self._draw_icon(p, icon_cx, icon_cy, _lerp_color(QColor('#57534E'), QColor('#FF9500'), self._select_p))
        p.restore()

        # 中部文字区
        tx = rect.left() + 72.0
        tw = max(120.0, rect.width() - 122.0)
        title_font = ui_font(11.0, QFont.Bold)
        p.setFont(title_font)
        p.setPen(QPen(QColor('#1D1D1F')))
        p.drawText(QRectF(tx, rect.top() + 11.0, tw, 24.0), Qt.AlignVCenter | Qt.AlignLeft, self._title)

        next_x = tx + p.fontMetrics().horizontalAdvance(self._title) + 8.0
        if self._recommended:
            badge_rect = QRectF(next_x, rect.top() + 13.0, 42.0, 20.0)
            p.setPen(QPen(QColor('#F0C999'), 1.0))
            p.setBrush(QBrush(QColor('#FAEBDD')))
            p.drawRoundedRect(badge_rect, 6.0, 6.0)
            p.setPen(QPen(QColor('#C46A00')))
            p.setFont(ui_font(8.5, QFont.Bold))
            p.drawText(badge_rect, Qt.AlignCenter, '推荐')
            next_x += 50.0

        if self._detail and next_x + 70.0 < rect.right() - 46.0:
            p.setFont(ui_font(8.5, QFont.Medium))
            det_w = min(p.fontMetrics().horizontalAdvance(self._detail) + 16.0, rect.right() - 48.0 - next_x)
            det_rect = QRectF(next_x, rect.top() + 13.0, det_w, 20.0)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(_lerp_color(QColor('#EDE0D9'), QColor('#FAEBDD'), self._select_p)))
            p.drawRoundedRect(det_rect, 6.0, 6.0)
            p.setPen(QPen(_lerp_color(QColor('#8A827C'), QColor('#C46A00'), self._select_p)))
            p.drawText(det_rect, Qt.AlignCenter, self._detail)

        p.setPen(QPen(QColor('#8A827C')))
        p.setFont(ui_font(9.5, QFont.Medium))
        p.drawText(QRectF(tx, rect.top() + 40.0, tw, 36.0), Qt.AlignTop | Qt.AlignLeft | Qt.TextWordWrap, self._desc)

        # 右侧选中圆形勾选框 + 渐进描边对勾
        chk_cx, chk_cy = rect.right() - 26.0, rect.center().y()
        chk_r = 9.5
        if self._select_p > 0.05:
            p.setPen(QPen(_lerp_color(QColor('#DECBC2'), QColor('#FF9500'), self._select_p), 1.5))
            p.setBrush(QBrush(_lerp_color(QColor('#FDF8F5'), QColor('#FF9500'), self._select_p)))
            p.drawEllipse(QPointF(chk_cx, chk_cy), chk_r, chk_r)
            tick_p = (self._select_p - 0.25) / 0.75
            if tick_p > 0.02:
                draw_animated_checkmark(p, chk_cx, chk_cy, 1.0, tick_p, QColor(255, 255, 255, 255), 1.9)
        else:
            p.setPen(QPen(_lerp_color(QColor('#DECBC2'), QColor('#CBB5AA'), self._hover_p), 1.5))
            p.setBrush(Qt.NoBrush)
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

        base_bg = _lerp_color(QColor('#F9ECE6'), QColor('#F3E3DC'), self._hover_p)
        bg_col = _lerp_color(base_bg, QColor('#FDF8F5'), self._expand_p)
        if press_p > 0.01:
            bg_col = _lerp_color(bg_col, QColor('#EDE0D9'), press_p * 0.5)
        border_col = _lerp_color(
            _lerp_color(QColor('#EADAD3'), QColor('#DECBC2'), self._hover_p),
            QColor('#FF9500'),
            self._expand_p,
        )
        p.setBrush(QBrush(bg_col))
        p.setPen(QPen(border_col, 1.0 + 0.2 * self._expand_p))
        p.drawRoundedRect(rect, 10.0, 10.0)

        # 右侧矢量箭头与提示文案
        arrow_cx = w - 16.0
        arrow_col = _lerp_color(
            QColor('#8A827C'),
            QColor('#C46A00'),
            max(self._hover_p, self._expand_p),
        )
        if not self.isEnabled():
            arrow_col = QColor('#A69D96')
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
            badge_col = _lerp_color(QColor('#8A827C'), QColor('#C46A00'), self._expand_p)
            p.setPen(QPen(badge_col))
            p.drawText(
                QRectF(badge_left, 0.0, badge_right - badge_left, h),
                Qt.AlignRight | Qt.AlignVCenter,
                self._badge,
            )
            right_reserved = badge_left - 10.0

        # 左侧状态圆点（激活时带轻柔光晕）
        if self._active:
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(255, 149, 0, 52)))
            p.drawEllipse(QPointF(16.0, cy), 6.0, 6.0)
        dot_col = QColor('#FF9500') if self._active else QColor('#CBB5AA')
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(dot_col))
        p.drawEllipse(QPointF(16.0, cy), 3.5, 3.5)

        # 主标题 + 副标题（自适应省略号截断，不与右侧重叠）
        tx = 28.0
        max_title_w = max(20.0, right_reserved - tx)
        title_font = ui_font(10.0, QFont.Bold)
        p.setFont(title_font)
        p.setPen(QPen(QColor('#1D1D1F')))
        title_elided = p.fontMetrics().elidedText(self._title, Qt.ElideRight, int(max_title_w))
        title_w = float(p.fontMetrics().horizontalAdvance(title_elided))
        p.drawText(QRectF(tx, 0.0, max_title_w, h), Qt.AlignLeft | Qt.AlignVCenter, title_elided)

        if self._subtitle:
            sub_x = tx + title_w + 8.0
            avail_w = right_reserved - sub_x
            if avail_w > 16.0:
                sub_font = ui_font(9.5, QFont.Medium)
                p.setFont(sub_font)
                p.setPen(QPen(QColor('#8A827C')))
                sub_elided = p.fontMetrics().elidedText(self._subtitle, Qt.ElideRight, int(avail_w))
                p.drawText(QRectF(sub_x, 0.0, avail_w, h), Qt.AlignLeft | Qt.AlignVCenter, sub_elided)

        p.restore()
        p.end()


class AnimatedSettingCard(QFrame):
    """自绘圆角白底设置卡片（默认无错位左侧漂浮指示条，按需显式开启）"""

    def __init__(self, parent=None, show_indicator: bool = False):
        super().__init__(parent)
        self.setObjectName('settingCard')
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._show_indicator = bool(show_indicator)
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
        rect = QRectF(1.0, 1.0, max(2.0, w - 2.0), max(2.0, h - 2.0))

        bg = _lerp_color(QColor('#F9ECE6'), QColor('#F5E7E0'), self._hover_p)
        bdr = _lerp_color(QColor('#EADAD3'), QColor('#DECBC2'), self._hover_p)
        p.setPen(QPen(bdr, 1.0))
        p.setBrush(QBrush(bg))
        p.drawRoundedRect(rect, 14.0, 14.0)

        if self._show_indicator and self._hover_p > 0.02:
            bar_h = min(22.0, max(12.0, 10.0 + 14.0 * self._hover_p))
            ind_col = QColor(255, 149, 0, int(210 * self._hover_p))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(ind_col))
            p.drawRoundedRect(QRectF(rect.left() + 4.0, (h - bar_h) / 2.0, 3.0, bar_h), 1.5, 1.5)
        p.end()


# ============================================================
# 托盘右键自绘圆角菜单：暖米白卡片 + 品牌状态头 + 矢量图标 + 快捷键胶囊
# ============================================================

_TRAY_STATUS_STYLES = {
    'idle': (
        QColor('#EDE0D9'), QColor('#DECBC2'),
        QColor('#8A827C'), QColor('#57534E'),
    ),
    'running': (
        QColor('#ECF7EE'), QColor('#B7E4C1'),
        QColor('#34C759'), QColor('#1F8E3D'),
    ),
    'hidden': (
        QColor('#FAEBDD'), QColor('#F0C999'),
        QColor('#FF9500'), QColor('#C46A00'),
    ),
}


class _TrayMenuHeader(QWidget):
    """托盘菜单顶部品牌栏：左侧 Foxo 图标与标题，右侧实时运行状态胶囊"""

    def __init__(self, logo_icon=None, on_click=None, menu=None, parent=None):
        super().__init__(parent)
        self._logo_icon = logo_icon
        self._on_click = on_click
        self._menu = menu
        self._hovered = False
        self._pressed = False
        self._status_kind = 'idle'
        self._status_text = '已停止'
        self.setFixedHeight(42)
        if callable(on_click):
            self.setCursor(Qt.PointingHandCursor)

    def set_status(self, kind: str, text: str):
        self._status_kind = kind if kind in _TRAY_STATUS_STYLES else 'idle'
        self._status_text = text or ''
        self.update()

    def enterEvent(self, event):
        if callable(self._on_click):
            self._hovered = True
            self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and callable(self._on_click):
            self._pressed = True
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        was_pressed = self._pressed
        self._pressed = False
        self.update()
        if was_pressed and event.button() == Qt.LeftButton and callable(self._on_click):
            if self.rect().contains(event.position().toPoint()):
                cb = self._on_click
                if self._menu is not None:
                    self._menu.close()
                cb()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        w, h = float(self.width()), float(self.height())
        cy = h / 2.0

        if callable(self._on_click) and (self._hovered or self._pressed):
            tint = QColor('#EDE0D9') if self._pressed else QColor('#F3E3DC')
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(tint))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0), 8.0, 8.0)

        # 左侧 Logo
        tx = 8.0
        if self._logo_icon is not None and not self._logo_icon.isNull():
            pix = self._logo_icon.pixmap(24, 24)
            if not pix.isNull():
                p.drawPixmap(QRect(8, int(cy - 12), 24, 24), pix)
                tx = 39.0

        # 品牌标题
        p.setFont(ui_font(11.0, QFont.Bold))
        p.setPen(QPen(QColor('#1D1D1F')))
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
        p.setPen(QPen(QColor('#EADAD3'), 1.0))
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

    def configure(self, icon_kind=None, text=None, tone=None, enabled=None, shortcut=None):
        if icon_kind is not None:
            self._icon_kind = icon_kind
        if text is not None:
            self._text = text
        if tone is not None:
            self._tone = tone
        if shortcut is not None:
            self._shortcut = shortcut or ''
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
        elif kind == 'window_hide':
            p.drawRoundedRect(QRectF(cx - 6.0, cy - 5.2, 12.0, 10.4), 2.2, 2.2)
            p.drawLine(QPointF(cx - 3.2, cy + 1.8), QPointF(cx + 3.2, cy + 1.8))
        elif kind == 'settings':
            p.drawEllipse(QPointF(cx, cy), 2.3, 2.3)
            p.drawEllipse(QPointF(cx, cy), 5.0, 5.0)
            for deg in range(0, 360, 45):
                rad = math.radians(deg)
                p.drawLine(
                    QPointF(cx + 5.0 * math.cos(rad), cy + 5.0 * math.sin(rad)),
                    QPointF(cx + 6.5 * math.cos(rad), cy + 6.5 * math.sin(rad)),
                )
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
        elif kind == 'hotkey':
            p.drawRoundedRect(QRectF(cx - 6.0, cy - 4.6, 12.0, 9.2), 2.2, 2.2)
            p.drawLine(QPointF(cx - 3.0, cy + 1.8), QPointF(cx + 3.0, cy + 1.8))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(col))
            p.drawEllipse(QPointF(cx - 2.6, cy - 1.5), 0.9, 0.9)
            p.drawEllipse(QPointF(cx, cy - 1.5), 0.9, 0.9)
            p.drawEllipse(QPointF(cx + 2.6, cy - 1.5), 0.9, 0.9)
        elif kind == 'clipboard':
            p.drawRoundedRect(QRectF(cx - 4.8, cy - 4.6, 9.6, 10.6), 1.8, 1.8)
            p.drawRoundedRect(QRectF(cx - 2.4, cy - 6.2, 4.8, 2.4), 1.0, 1.0)
            p.drawLine(QPointF(cx - 2.4, cy - 0.5), QPointF(cx + 2.4, cy - 0.5))
            p.drawLine(QPointF(cx - 2.4, cy + 2.5), QPointF(cx + 1.6, cy + 2.5))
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

        # 悬停中性平层洗色 + 左侧 3px 指示胶囊（对齐极简托盘交互）
        if enabled and t > 0.01:
            if tone in ('danger', 'danger_active'):
                bg = QColor(255, 59, 48, int(24 * t))
            else:
                bg = QColor(243, 227, 220, int(245 * t))
            if pr > 0.01:
                bg = _lerp_color(bg, QColor('#EDE0D9') if tone not in ('danger', 'danger_active') else QColor('#FAD8D6'), pr)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(bg))
            p.drawRoundedRect(rect, 8.0, 8.0)

        if enabled and t > 0.02:
            bar_h = 16.0 * (0.3 + 0.7 * t)
            ind_col = QColor('#FF3B30') if tone in ('danger', 'danger_active') else QColor('#FF9500')
            ind_col.setAlpha(int(255 * t))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(ind_col))
            p.drawRoundedRect(
                QRectF(rect.left() + 6.0, cy - bar_h / 2.0, 3.0, bar_h),
                1.5, 1.5,
            )

        # 色彩计算
        if not enabled:
            icon_col = QColor('#CBB5AA')
            text_col = QColor('#8A827C')
            bold = False
        elif tone == 'accent':
            icon_col = _lerp_color(QColor('#FF9500'), QColor('#C46A00'), t)
            text_col = QColor('#1D1D1F')
            bold = True
        elif tone == 'danger_active':
            icon_col = _lerp_color(QColor('#FF3B30'), QColor('#D70015'), t)
            text_col = _lerp_color(QColor('#D70015'), QColor('#B30012'), t)
            bold = True
        elif tone == 'danger':
            icon_col = _lerp_color(QColor('#8A827C'), QColor('#FF3B30'), t)
            text_col = _lerp_color(QColor('#57534E'), QColor('#D70015'), t)
            bold = False
        else:
            icon_col = _lerp_color(QColor('#57534E'), QColor('#FF9500'), t)
            text_col = QColor('#1D1D1F')
            bold = False

        # 左侧矢量图标（悬停同步右移 + 微放大 + 按压回缩）
        slide = 3.5 * t - 0.6 * pr
        icx = rect.left() + 23.0 + slide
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
                sc_bg = QColor('#F9ECE6')
                sc_bd = QColor('#EADAD3')
                sc_fg = QColor('#CBB5AA')
            elif tone in ('danger', 'danger_active'):
                sc_bg = _lerp_color(QColor('#EDE0D9'), QColor('#FDECEB'), t)
                sc_bd = _lerp_color(QColor('#DECBC2'), QColor('#F5B8B4'), t)
                sc_fg = _lerp_color(QColor('#57534E'), QColor('#D70015'), t)
            else:
                sc_bg = _lerp_color(QColor('#EDE0D9'), QColor('#FAEBDD'), t)
                sc_bd = _lerp_color(QColor('#DECBC2'), QColor('#F0C999'), t)
                sc_fg = _lerp_color(QColor('#57534E'), QColor('#C46A00'), t)

            p.setPen(QPen(sc_bd, 1.0))
            p.setBrush(QBrush(sc_bg))
            p.drawRoundedRect(sc_rect, 5.0, 5.0)
            p.setPen(QPen(sc_fg))
            p.drawText(sc_rect, Qt.AlignCenter, self._shortcut)
            text_right = sc_x - 8.0

        # 菜单标题文本（随图标同步右移）
        tx = rect.left() + 41.0 + slide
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
            p.setBrush(QBrush(QColor(29, 29, 31, int(22 * alpha))))
            sr = card_rect.adjusted(-expand, -expand + 3, expand, expand + 3)
            p.drawRoundedRect(sr, r + expand * 0.45, r + expand * 0.45)

        p.setBrush(QBrush(QColor('#FFF4F0')))
        p.setPen(QPen(QColor('#DECBC2'), 1.0))
        p.drawRoundedRect(QRectF(card_rect), float(r), float(r))
        p.end()


class FoxoTrayMenu(QMenu):
    """Foxo 系统托盘高定圆角右键菜单（继承 QMenu 以直接适配 QSystemTrayIcon.setContextMenu）"""

    def __init__(self, logo_icon=None, on_header_click=None, parent=None):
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
        self._header = _TrayMenuHeader(logo_icon=logo_icon, on_click=on_header_click, menu=self)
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
    border: 1px solid #DECBC2;
    border-radius: 8px;
    background: #F9ECE6;
    color: #1D1D1F;
}
QLineEdit:hover {
    border-color: #CBB5AA;
    background: #F3E3DC;
}
QLineEdit:focus {
    border: 1.5px solid #FF9500;
    background: #FDF8F5;
}
QTextEdit {
    padding: 8px 10px;
    border: 1px solid #DECBC2;
    border-radius: 8px;
    background: #F9ECE6;
    color: #1D1D1F;
}
QTextEdit:hover {
    border-color: #CBB5AA;
}
QTextEdit:focus {
    border: 1.5px solid #FF9500;
    background: #FDF8F5;
}
QComboBox {
    combobox-popup: 0;
    padding: 7px 30px 7px 12px;
    border: 1px solid #DECBC2;
    border-radius: 8px;
    background: #F9ECE6;
    color: #1D1D1F;
}
QComboBox:hover {
    border-color: #CBB5AA;
    background: #F3E3DC;
}
QComboBox:focus {
    border: 1.5px solid #FF9500;
    background: #FDF8F5;
}
QWidget#settingCard QLineEdit,
QWidget#settingCard QTextEdit,
QWidget#settingCard QComboBox {
    background: #FFF4F0;
}
QWidget#settingCard QLineEdit:focus,
QWidget#settingCard QTextEdit:focus,
QWidget#settingCard QComboBox:focus {
    background: #FDF8F5;
}
QComboBox QLineEdit {
    padding: 0px;
    border: none;
    border-radius: 0px;
    background: transparent;
    color: #1D1D1F;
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
    background: transparent;
    color: #1D1D1F;
    border: none;
    padding: 0px;
    selection-background-color: transparent;
    selection-color: #C46A00;
    outline: 0;
}
QComboBox QAbstractItemView QWidget {
    background: transparent;
    color: #1D1D1F;
}
"""

FOXO_TABLE_QSS = """
QTableWidget {
    border: none;
    border-radius: 0px;
    background-color: #F9ECE6;
    alternate-background-color: #F5E7E0;
    color: #1D1D1F;
    gridline-color: #EADAD3;
    selection-background-color: #FAEBDD;
    selection-color: #C46A00;
    outline: 0;
}
QTableWidget::item {
    padding: 5px 10px;
    border-bottom: 1px solid #EADAD3;
}
QTableWidget::item:hover {
    background-color: #F0DFD7;
}
QTableWidget::item:selected {
    background-color: #FAEBDD;
    color: #C46A00;
}
QHeaderView {
    background-color: #F3E4DC;
    border: none;
}
QHeaderView::section {
    background-color: #F3E4DC;
    color: #57534E;
    border: none;
    border-bottom: 1px solid #EADAD3;
    border-right: 1px solid #EADAD3;
    padding: 6px 10px;
    font-weight: bold;
}
QTableCornerButton::section {
    background-color: #F3E4DC;
    border: none;
}
QListWidget {
    border: none;
    border-radius: 0px;
    background-color: #F9ECE6;
    color: #1D1D1F;
    padding: 4px;
    outline: 0;
}
QListWidget::item {
    padding: 8px 10px;
    border-radius: 8px;
    color: #1D1D1F;
}
QListWidget::item:hover {
    background-color: #F3E3DC;
}
QListWidget::item:selected {
    background-color: #FAEBDD;
    color: #C46A00;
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
        p.setBrush(QBrush(QColor('#F9ECE6')))
        p.setPen(QPen(QColor('#EADAD3'), 1.0))
        p.drawRoundedRect(rect, self._radius, self._radius)
        p.end()


class _SearchClearButton(QPushButton):
    """搜索框右侧极简圆形清除按钮"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hover_p = 0.0
        self.setFixedSize(20, 20)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFlat(True)
        self.setStyleSheet('QPushButton { background: transparent; border: none; }')
        self._anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._anim.stop()
        self._anim.setDuration(max(0, profile.hover_ms))
        self._anim.setStartValue(self._hover_p)
        self._anim.setEndValue(1.0)
        self._anim.start()
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._anim.stop()
        self._anim.setDuration(max(0, profile.return_ms))
        self._anim.setStartValue(self._hover_p)
        self._anim.setEndValue(0.0)
        self._anim.start()
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        bg = _lerp_color(QColor(237, 224, 217, 150), QColor('#E5D5CC'), self._hover_p)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(bg))
        p.drawEllipse(QPointF(cx, cy), 8.5, 8.5)
        fg = _lerp_color(QColor('#8A827C'), QColor('#57534E'), self._hover_p)
        p.setPen(QPen(fg, 1.5, Qt.SolidLine, Qt.RoundCap))
        d = 2.8
        p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
        p.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))
        p.end()


class FoxoSearchBar(QWidget):
    """极简扁平搜索栏（矢量放大镜 + 焦点动画 + 一键清空）"""

    textChanged = Signal(str)
    returnPressed = Signal()

    def __init__(self, placeholder: str = '', parent=None):
        super().__init__(parent)
        self._hover_p = 0.0
        self._focus_p = 0.0
        self.setFixedHeight(38)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._focus_anim = QPropertyAnimation(self, b'focusProgress', self)
        self._focus_anim.setDuration(180)
        self._focus_anim.setEasingCurve(QEasingCurve.OutCubic)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(34, 4, 10, 4)
        lay.setSpacing(6)

        self.line_edit = QLineEdit(self)
        self.line_edit.setFont(ui_font(9.8, QFont.Medium))
        self.line_edit.setPlaceholderText(placeholder or '')
        self.line_edit.setFrame(False)
        self.line_edit.setStyleSheet(
            'QLineEdit { background: transparent; border: none; padding: 0px; '
            'color: #1D1D1F; selection-background-color: #FAEBDD; selection-color: #C46A00; }'
            'QLineEdit:focus { border: none; background: transparent; }'
        )
        self.line_edit.installEventFilter(self)
        self.line_edit.textChanged.connect(self._on_text_changed)
        self.line_edit.returnPressed.connect(self.returnPressed.emit)
        lay.addWidget(self.line_edit, 1)

        self._clear_btn = _SearchClearButton(self)
        self._clear_btn.setVisible(False)
        self._clear_btn.clicked.connect(self._on_clear_clicked)
        lay.addWidget(self._clear_btn, 0, Qt.AlignVCenter)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_fp(self):
        return self._focus_p

    def _set_fp(self, v):
        self._focus_p = float(v)
        self.update()

    focusProgress = Property(float, _get_fp, _set_fp)

    def _animate_prop(self, anim: QPropertyAnimation, cur: float, target: float, dur: int):
        anim.stop()
        if dur <= 0:
            anim.setDuration(0)
        else:
            anim.setDuration(dur)
        anim.setEasingCurve(make_ease_out())
        anim.setStartValue(cur)
        anim.setEndValue(target)
        anim.start()

    def _on_text_changed(self, text: str):
        self._clear_btn.setVisible(bool(text))
        self.textChanged.emit(text)

    def _on_clear_clicked(self):
        self.line_edit.clear()
        self.line_edit.setFocus()

    def text(self) -> str:
        return self.line_edit.text()

    def setText(self, s: str):
        self.line_edit.setText(s)

    def setPlaceholderText(self, s: str):
        self.line_edit.setPlaceholderText(s)

    def clear(self):
        self.line_edit.clear()

    def setFocus(self, reason=Qt.OtherFocusReason):
        self.line_edit.setFocus(reason)

    def enterEvent(self, event):
        profile = current_motion_profile()
        self._animate_prop(self._hover_anim, self._hover_p, 1.0, profile.hover_ms)
        super().enterEvent(event)

    def leaveEvent(self, event):
        profile = current_motion_profile()
        self._animate_prop(self._hover_anim, self._hover_p, 0.0, profile.return_ms)
        super().leaveEvent(event)

    def eventFilter(self, obj, event):
        if obj is self.line_edit:
            etype = event.type()
            profile = current_motion_profile()
            if etype == QEvent.FocusIn:
                self._animate_prop(self._focus_anim, self._focus_p, 1.0, profile.hover_ms)
            elif etype == QEvent.FocusOut:
                self._animate_prop(self._focus_anim, self._focus_p, 0.0, profile.return_ms)
        return super().eventFilter(obj, event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        bw = 1.0 + 0.5 * self._focus_p
        inset = bw / 2.0 + 0.2
        rect = QRectF(inset, inset, max(2.0, w - 2.0 * inset), max(2.0, h - 2.0 * inset))

        border = _lerp_color(QColor('#EADAD3'), QColor('#CBB5AA'), self._hover_p)
        border = _lerp_color(border, QColor('#FF9500'), self._focus_p)
        p.setBrush(QBrush(QColor('#FDF8F5')))
        p.setPen(QPen(border, bw))
        p.drawRoundedRect(rect, 10.0, 10.0)

        # 左侧矢量放大镜图标
        icon_col = _lerp_color(QColor('#8A827C'), QColor('#FF9500'), self._focus_p)
        p.setPen(QPen(icon_col, 1.6, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        lx, ly = 16.5, h / 2.0 - 0.5
        p.drawEllipse(QPointF(lx, ly), 4.6, 4.6)
        p.drawLine(QPointF(lx + 3.2, ly + 3.2), QPointF(lx + 6.4, ly + 6.4))
        p.end()


class FoxoRoundedWindowFrame(QFrame):
    """Foxo 统一圆角环境投影容器（QPainter 自绘 + Clear 清屏，零 Windows 透明残影）"""

    SHADOW_MARGIN = 24
    BORDER_RADIUS = 22
    SHADOW_BLUR = 36
    SHADOW_OFFSET_Y = 8
    SHADOW_COLOR = QColor(29, 29, 31, 22)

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

        # Step 3: 极净纯平画布背景 + 1px 细描边
        p.setBrush(QBrush(QColor('#FFF4F0')))
        p.setPen(QPen(QColor(186, 166, 156, 110), 1))
        p.drawRoundedRect(content_rect, r, r)

        # 极微内高光描边
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 115), 1))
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
        HotkeyCaptureButton,
        FoxoSearchBar,
        _RinoTopTabItem,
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
    title_lbl.setStyleSheet('color: #1D1D1F; background: transparent;')
    title_col.addWidget(title_lbl)
    bar.title_label = title_lbl

    if subtitle:
        sub_lbl = QLabel(subtitle)
        sub_lbl.setFont(ui_font(9.2, QFont.Medium))
        sub_lbl.setStyleSheet('color: #8A827C; background: transparent;')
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
            bg, bd, fg = QColor('#FDECEB'), QColor('#F5B8B4'), QColor('#FF3B30')
        elif self._icon == QMessageBox.Warning:
            bg, bd, fg = QColor('#FAEBDD'), QColor('#F0C999'), QColor('#FF9500')
        else:
            bg, bd, fg = QColor('#FAEBDD'), QColor('#F0C999'), QColor('#C46A00')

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
        title_lbl.setStyleSheet('color: #1D1D1F; background: transparent;')
        title_lbl.setWordWrap(True)
        header.addWidget(title_lbl, 1, Qt.AlignVCenter)

        close_btn = IconGhostButton('close', tr('关闭'))
        close_btn.clicked.connect(self._on_cancel_close)
        header.addWidget(close_btn, 0, Qt.AlignTop)
        cl.addLayout(header)

        # 正文区（短文案直接排布，超长风控文案启用无边框平滑滚动）
        body_lbl = QLabel(self._body_text)
        body_lbl.setFont(ui_font(10.0, QFont.Medium))
        body_lbl.setStyleSheet('color: #57534E; background: transparent;')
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


class _TooltipOptionCard(QFrame):
    """暖瓷扁平说明卡片（纯 QPainter 自绘，杜绝 QFrame QSS 继承边框并支持 60fps 激活/悬停过渡）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._active = False
        self._hovered = False
        self._active_p = 0.0
        self._hover_p = 0.0
        self.setFrameShape(QFrame.NoFrame)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._active_anim = QPropertyAnimation(self, b'activeProgress', self)
        self._active_anim.setDuration(180)
        self._active_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(150)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_ap(self):
        return self._active_p

    def _set_ap(self, v):
        self._active_p = float(v)
        self.update()

    activeProgress = Property(float, _get_ap, _set_ap)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def set_states(self, active: bool, hovered: bool, animate: bool = True):
        active_b = bool(active)
        hover_b = bool(hovered) and not active_b
        self._active = active_b
        self._hovered = hover_b
        ta = 1.0 if active_b else 0.0
        th = 1.0 if hover_b else 0.0

        profile = current_motion_profile()
        top = self.window()
        can_anim = (
            bool(animate)
            and self.isVisible()
            and top is not None
            and not is_headless_or_hidden(top)
            and profile.selection_ms > 0
        )
        if not can_anim:
            self._active_anim.stop()
            self._hover_anim.stop()
            self._active_p = ta
            self._hover_p = th
            self.update()
            return

        if abs(self._active_p - ta) > 0.005:
            self._active_anim.stop()
            self._active_anim.setDuration(profile.selection_ms)
            self._active_anim.setEasingCurve(make_ease_out())
            self._active_anim.setStartValue(self._active_p)
            self._active_anim.setEndValue(ta)
            self._active_anim.start()
        if abs(self._hover_p - th) > 0.005:
            self._hover_anim.stop()
            self._hover_anim.setDuration(profile.hover_ms if th > 0.5 else profile.return_ms)
            self._hover_anim.setEasingCurve(make_ease_out())
            self._hover_anim.setStartValue(self._hover_p)
            self._hover_anim.setEndValue(th)
            self._hover_anim.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        rect = QRectF(0.75, 0.75, max(2.0, w - 1.5), max(2.0, h - 1.5))

        bg = _lerp_color(QColor('#F9ECE6'), QColor('#F3E3DC'), self._hover_p)
        bg = _lerp_color(bg, QColor('#FDF8F5'), self._active_p)
        bd = _lerp_color(QColor('#EADAD3'), QColor('#FF9500'), self._active_p)
        bw = 1.0 + 0.25 * self._active_p

        p.setBrush(QBrush(bg))
        p.setPen(QPen(bd, bw))
        p.drawRoundedRect(rect, 10.0, 10.0)

        if self._active_p > 0.01:
            ind_col = QColor('#FF9500')
            ind_col.setAlpha(int(round(255 * self._active_p)))
            max_h = max(8.0, rect.height() - 16.0)
            ind_h = min(max_h, 14.0 + 10.0 * self._active_p)
            ind_rect = QRectF(
                rect.left() + 5.5,
                rect.center().y() - ind_h / 2.0,
                3.0,
                ind_h,
            )
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(ind_col))
            p.drawRoundedRect(ind_rect, 1.5, 1.5)

        p.end()


class FoxoTooltipPopup(QWidget):
    """Foxo 暖瓷扁平浮动说明卡片（QPainter 自绘透明圆角阴影，悬停展示模式详情）"""

    SHADOW_MARGIN = 10
    BORDER_RADIUS = 14
    CARD_WIDTH = 320

    def __init__(
        self,
        title: str,
        items,
        active_key: str = '',
        active_badge_text: str = '',
        parent=None,
    ):
        super().__init__(parent)
        self._title_text = str(title or '')
        self._items = [(str(k), str(t), str(d)) for k, t, d in (items or ())]
        self._active_key = str(active_key or '')
        self._hovered_key = ''
        self._active_badge_text = str(active_badge_text or '')
        self._item_widgets = {}

        self.setWindowFlags(
            Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFixedWidth(self.CARD_WIDTH + self.SHADOW_MARGIN * 2)

        self._build_ui()
        self._refresh_styles()

    def _build_ui(self):
        m = self.SHADOW_MARGIN
        root = QVBoxLayout(self)
        root.setContentsMargins(m + 14, m + 12, m + 14, m + 12)
        root.setSpacing(8)
        self._root_lay = root

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        header.setSpacing(8)

        self._title_lbl = QLabel(self._title_text)
        self._title_lbl.setFont(ui_font(10.0, QFont.Bold))
        self._title_lbl.setStyleSheet('color: #1D1D1F; background: transparent; border: none;')
        header.addWidget(self._title_lbl, 1, Qt.AlignVCenter)

        self._status_pill = QLabel('')
        self._status_pill.setFont(ui_font(8.3, QFont.Medium))
        self._status_pill.setStyleSheet(
            'background-color: #F3E3DC;'
            'color: #57534E;'
            'border: none;'
            'border-radius: 6px;'
            'padding: 2px 8px;'
        )
        header.addWidget(self._status_pill, 0, Qt.AlignVCenter)
        root.addLayout(header)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet('background: #EADAD3; border: none;')
        root.addWidget(sep)

        for key, item_title, desc in self._items:
            card = _TooltipOptionCard(self)
            card_lay = QVBoxLayout(card)
            card_lay.setContentsMargins(15, 10, 12, 10)
            card_lay.setSpacing(4)

            top_row = QHBoxLayout()
            top_row.setContentsMargins(0, 0, 0, 0)
            top_row.setSpacing(6)

            title_lbl = QLabel(item_title)
            title_lbl.setFont(ui_font(9.5, QFont.Bold))
            title_lbl.setStyleSheet('color: #1D1D1F; background: transparent; border: none;')
            top_row.addWidget(title_lbl, 1, Qt.AlignVCenter)

            badge_lbl = QLabel(self._active_badge_text)
            badge_lbl.setFont(ui_font(8.1, QFont.Bold))
            badge_lbl.setStyleSheet(
                'background-color: #FAEBDD;'
                'color: #C46A00;'
                'border: none;'
                'border-radius: 6px;'
                'padding: 2px 7px;'
            )
            top_row.addWidget(badge_lbl, 0, Qt.AlignVCenter)
            card_lay.addLayout(top_row)

            desc_lbl = QLabel(desc)
            desc_lbl.setWordWrap(True)
            desc_lbl.setFont(ui_font(8.7, QFont.Medium))
            desc_lbl.setStyleSheet('color: #57534E; background: transparent; border: none;')
            card_lay.addWidget(desc_lbl)

            root.addWidget(card)
            self._item_widgets[key] = (card, title_lbl, badge_lbl, desc_lbl, item_title, desc)

    def _refresh_styles(self):
        from foxo.i18n import tr
        active_title = ''
        for key, _title, _desc in self._items:
            if key == self._active_key:
                active_title = _title
                break
        if active_title:
            self._status_pill.setText(tr('当前：{mode}', mode=active_title))
            self._status_pill.show()
        else:
            self._status_pill.hide()

        for key, (card, title_lbl, badge_lbl, _desc_lbl, _t, _d) in self._item_widgets.items():
            is_active = (key == self._active_key)
            is_hovered = (not is_active) and (key == self._hovered_key)
            card.set_states(is_active, is_hovered, animate=self.isVisible())
            title_lbl.setStyleSheet('color: #1D1D1F; background: transparent; border: none;')
            badge_lbl.setVisible(is_active and bool(self._active_badge_text))

    def _sync_size(self):
        self._root_lay.activate()
        self.adjustSize()

    def active_key(self) -> str:
        return self._active_key

    def set_items(self, items):
        self._items = list(items or [])
        for key, item_title, desc in self._items:
            entry = self._item_widgets.get(key)
            if entry is None:
                continue
            card, title_lbl, badge_lbl, desc_lbl, _t, _d = entry
            title_lbl.setText(item_title)
            desc_lbl.setText(desc)
            self._item_widgets[key] = (card, title_lbl, badge_lbl, desc_lbl, item_title, desc)
        self._refresh_styles()
        self._sync_size()

    def set_active_key(self, key: str):
        key_s = str(key or '')
        if key_s == self._active_key:
            return
        self._active_key = key_s
        self._refresh_styles()
        self._sync_size()

    def set_hovered_key(self, key: str):
        key_s = str(key or '')
        if key_s == self._hovered_key:
            return
        self._hovered_key = key_s
        self._refresh_styles()

    def summary_text(self) -> str:
        parts = [self._title_text]
        for _k, title, desc in self._items:
            parts.append(f'{title}: {desc}')
        return '\n'.join(parts)

    def show_for_widget(self, anchor: QWidget):
        if anchor is None or not is_valid_qwidget(anchor):
            return
        win = anchor.window()
        headless = anchor.testAttribute(Qt.WA_DontShowOnScreen) or (
            win is not None and win.testAttribute(Qt.WA_DontShowOnScreen)
        )
        if headless:
            self.setAttribute(Qt.WA_DontShowOnScreen, True)

        self._sync_size()
        m = self.SHADOW_MARGIN
        anchor_tl = anchor.mapToGlobal(QPoint(0, 0))
        anchor_w = anchor.width()
        anchor_h = anchor.height()

        w = self.width()
        h = self.height()
        x = anchor_tl.x() + anchor_w - (w - m)
        y = anchor_tl.y() + anchor_h + 6 - m

        screen = QApplication.screenAt(anchor.mapToGlobal(anchor.rect().center()))
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            if y + h - m > avail.bottom() - 6:
                y = anchor_tl.y() - 6 - (h - m)
            min_x = avail.left() + 6 - m
            max_x = avail.right() - 6 - (w - m)
            x = max(min_x, min(max_x, x)) if max_x >= min_x else min_x
            min_y = avail.top() + 6 - m
            max_y = avail.bottom() - 6 - (h - m)
            y = max(min_y, min(max_y, y)) if max_y >= min_y else min_y

        self.move(int(x), int(y))
        self.show()
        self.raise_()
        animate_popup_fade_in(self, 130)

    def hide_popup(self):
        prev = getattr(self, '_popup_fade_anim', None)
        if prev is not None:
            try:
                prev.stop()
            except Exception:
                pass
            self._popup_fade_anim = None
        self.setWindowOpacity(1.0)
        self.hide()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        w, h = self.width(), self.height()
        m = self.SHADOW_MARGIN
        r = self.BORDER_RADIUS

        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)

        card_rect = QRect(m, m, max(2, w - 2 * m), max(2, h - 2 * m))
        layers = [
            (9, 0.08),
            (7, 0.13),
            (5, 0.19),
            (3, 0.27),
            (2, 0.34),
            (1, 0.22),
        ]
        for expand, alpha in layers:
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(29, 29, 31, int(20 * alpha))))
            sr = card_rect.adjusted(-expand, -expand + 2, expand, expand + 2)
            p.drawRoundedRect(sr, r + expand * 0.45, r + expand * 0.45)

        p.setBrush(QBrush(QColor('#FFF4F0')))
        p.setPen(QPen(QColor('#DECBC2'), 1.0))
        p.drawRoundedRect(QRectF(card_rect), float(r), float(r))

        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 130), 1.0))
        p.drawRoundedRect(QRectF(card_rect.adjusted(1, 1, -1, -1)), float(max(1, r - 1)), float(max(1, r - 1)))
        p.end()


def is_valid_qwidget(widget) -> bool:
    if widget is None:
        return False
    try:
        from shiboken6 import isValid
        return bool(isValid(widget))
    except ImportError:
        return True


class FoxoHoverTooltipController(QObject):
    """在悬停目标控件时延迟弹出自绘提示框，支持分段控件选项高亮同步"""

    def __init__(self, target: QWidget, popup: FoxoTooltipPopup, delay_ms: int = 160):
        super().__init__(target)
        self._target = target
        self._popup = popup
        self._delay_ms = max(0, int(delay_ms))
        self._win = None

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._show_now)

        target.installEventFilter(self)
        self._ensure_window_filter()

    def _ensure_window_filter(self):
        if not is_valid_qwidget(self._target):
            return
        win = self._target.window()
        if win is not None and win is not self._target and win is not self._win:
            if self._win is not None and is_valid_qwidget(self._win):
                try:
                    self._win.removeEventFilter(self)
                except Exception:
                    pass
            self._win = win
            self._win.installEventFilter(self)

    def _update_hovered_segment(self, x_pos: float):
        if hasattr(self._target, '_index_at') and hasattr(self._target, '_keys'):
            keys = self._target._keys
            if keys:
                idx = self._target._index_at(float(x_pos))
                if 0 <= idx < len(keys):
                    self._popup.set_hovered_key(keys[idx])

    def _show_now(self):
        if not is_valid_qwidget(self._target) or not is_valid_qwidget(self._popup):
            return
        if self._target.isVisible() and self._target.underMouse():
            self._popup.show_for_widget(self._target)

    def _hide_now(self):
        self._timer.stop()
        if is_valid_qwidget(self._popup):
            self._popup.set_hovered_key('')
            self._popup.hide_popup()

    def eventFilter(self, obj, event):
        etype = event.type()
        if obj is self._target:
            if etype == QEvent.Show:
                self._ensure_window_filter()
            elif etype == QEvent.Enter:
                self._ensure_window_filter()
                if hasattr(event, 'position'):
                    self._update_hovered_segment(event.position().x())
                if self._delay_ms <= 0:
                    self._popup.show_for_widget(self._target)
                else:
                    self._timer.start(self._delay_ms)
            elif etype == QEvent.MouseMove:
                if hasattr(event, 'position'):
                    self._update_hovered_segment(event.position().x())
            elif etype == QEvent.ToolTip:
                self._timer.stop()
                if not self._popup.isVisible():
                    self._popup.show_for_widget(self._target)
                return True
            elif etype in (QEvent.Leave, QEvent.Hide, QEvent.Destroy):
                self._hide_now()
        elif obj is self._win:
            if etype in (QEvent.Hide, QEvent.Close, QEvent.WindowDeactivate, QEvent.Move):
                self._hide_now()
        return super().eventFilter(obj, event)


def attach_hover_tooltip(
    target: QWidget,
    popup: FoxoTooltipPopup,
    delay_ms: int = 160,
) -> FoxoHoverTooltipController:
    """为控件绑定悬停浮动提示卡，并挂载生命周期引用避免 GC 回收"""
    ctrl = FoxoHoverTooltipController(target, popup, delay_ms=delay_ms)
    target._hover_tooltip_ctrl = ctrl
    return ctrl


class HotkeyCaptureButton(QPushButton):
    """60fps 自绘快捷键录入键帽按钮（点击录入、支持组合键、Esc 取消、失焦自动安全退出）"""

    hotkey_captured = Signal(str)
    recording_changed = Signal(bool)

    def __init__(self, hotkey: str = '', empty_text: str = '', prompt_text: str = '', parent=None):
        super().__init__(parent)
        from foxo.hotkey import normalize_hotkey

        self._hotkey = normalize_hotkey(hotkey) if hotkey else ''
        self._empty_text = empty_text
        self._prompt_text = prompt_text
        self._recording = False
        self._preview_mods = ''
        self._hover_p = 0.0
        self._record_p = 0.0
        self._pulse_p = 0.65

        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFixedSize(136, 32)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(140)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._record_anim = QPropertyAnimation(self, b'recordProgress', self)
        self._record_anim.setDuration(180)
        self._record_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._pulse_anim = QVariantAnimation(self)
        self._pulse_anim.setDuration(900)
        self._pulse_anim.setStartValue(0.0)
        self._pulse_anim.setEndValue(1.0)
        self._pulse_anim.setLoopCount(-1)
        self._pulse_anim.valueChanged.connect(self._on_pulse_tick)

        self.clicked.connect(self.start_recording)

    def _on_pulse_tick(self, val):
        # 在 0.35..1.0 之间平滑正弦脉动
        self._pulse_p = 0.35 + 0.65 * (0.5 - 0.5 * math.cos(float(val) * 2.0 * math.pi))
        self.update()

    def set_recording(self, recording: bool):
        if recording:
            self.start_recording()
        else:
            self.cancel_recording()

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _get_rp(self):
        return self._record_p

    def _set_rp(self, v):
        self._record_p = float(v)
        self.update()

    recordProgress = Property(float, _get_rp, _set_rp)

    def hotkey(self) -> str:
        return self._hotkey

    def set_hotkey(self, hotkey: str):
        from foxo.hotkey import normalize_hotkey

        self._hotkey = normalize_hotkey(hotkey) if hotkey else ''
        self.update()

    def is_recording(self) -> bool:
        return self._recording

    def _animate_record(self, target: float):
        profile = current_motion_profile()
        self._record_anim.stop()
        self._record_anim.setDuration(profile.selection_ms)
        self._record_anim.setEasingCurve(make_ease_out())
        self._record_anim.setStartValue(self._record_p)
        self._record_anim.setEndValue(float(target))
        self._record_anim.start()

    def start_recording(self):
        if self._recording:
            return
        self._recording = True
        self._preview_mods = ''
        self.setFocus(Qt.MouseFocusReason)
        self._animate_record(1.0)
        if self.isVisible() and not is_headless_or_hidden(self):
            self._pulse_anim.start()
        self.recording_changed.emit(True)
        self.update()

    def cancel_recording(self):
        if not self._recording:
            return
        self._recording = False
        self._preview_mods = ''
        self._pulse_anim.stop()
        self._pulse_p = 0.65
        self._animate_record(0.0)
        self.recording_changed.emit(False)
        self.update()

    @staticmethod
    def _format_modifier_preview(modifiers, extra_key=None) -> str:
        parts = []
        if (modifiers & Qt.ControlModifier) or extra_key == Qt.Key_Control:
            parts.append('Ctrl')
        if (modifiers & Qt.AltModifier) or extra_key in (Qt.Key_Alt, Qt.Key_AltGr):
            parts.append('Alt')
        if (modifiers & Qt.ShiftModifier) or extra_key == Qt.Key_Shift:
            parts.append('Shift')
        if (modifiers & Qt.MetaModifier) or extra_key in (Qt.Key_Meta, Qt.Key_Super_L, Qt.Key_Super_R):
            parts.append('Win')
        return (' + '.join(parts) + ' + ...') if parts else ''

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

    def keyPressEvent(self, event):
        if not self._recording:
            super().keyPressEvent(event)
            return
        event.accept()
        if event.isAutoRepeat():
            return
        key = event.key()
        if key == Qt.Key_Escape:
            self.cancel_recording()
            return
        mods = event.modifiers()
        if key in (
            Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_AltGr,
            Qt.Key_Meta, Qt.Key_Super_L, Qt.Key_Super_R,
        ):
            self._preview_mods = self._format_modifier_preview(mods, extra_key=key)
            self.update()
            return

        from foxo.hotkey import qt_key_event_to_hotkey

        native_vk = event.nativeVirtualKey() if hasattr(event, 'nativeVirtualKey') else 0
        spec = qt_key_event_to_hotkey(key, mods, native_vk=native_vk)
        if not spec:
            return

        self._recording = False
        self._preview_mods = ''
        self._hotkey = spec
        self._pulse_anim.stop()
        self._pulse_p = 0.65
        self._animate_record(0.0)
        self.recording_changed.emit(False)
        self.hotkey_captured.emit(spec)
        self.update()

    def keyReleaseEvent(self, event):
        if self._recording:
            event.accept()
            self._preview_mods = self._format_modifier_preview(event.modifiers())
            self.update()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):
        if self._recording:
            self.cancel_recording()
        super().focusOutEvent(event)

    def hideEvent(self, event):
        self._pulse_anim.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        from foxo.i18n import tr

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        w, h = float(self.width()), float(self.height())
        rect = QRectF(2.0, 2.0, max(2.0, w - 4.0), max(2.0, h - 4.0))

        rec_p = max(self._record_p, 1.0 if self._recording else 0.0)
        if rec_p > 0.05:
            pulse = self._pulse_p if self._recording else 1.0
            halo = QColor(255, 149, 0, int(68 * rec_p * pulse))
            p.setPen(QPen(halo, 2.0))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(rect.adjusted(-1.0, -1.0, 1.0, 1.0), 9.0, 9.0)

        if self._recording:
            bg = _lerp_color(QColor('#FAEBDD'), QColor('#FDF2E8'), self._pulse_p)
            bd = QColor('#FF9500')
            fg = QColor('#C46A00')
            bd_w = 1.5
            label = self._preview_mods or self._prompt_text or tr('请按下按键...')
            font = ui_font(9.2, QFont.Bold)
        elif self._hotkey:
            bg = _lerp_color(QColor('#FAEBDD'), QColor('#F5DFC9'), self._hover_p)
            bd = _lerp_color(QColor('#F0C999'), QColor('#FF9500'), self._hover_p)
            fg = QColor('#C46A00')
            bd_w = 1.0 + 0.3 * self._hover_p
            label = self._hotkey
            font = mono_font(9.5, QFont.Bold)
        else:
            bg = _lerp_color(QColor('#F9ECE6'), QColor('#F3E3DC'), self._hover_p)
            bd = _lerp_color(QColor('#DECBC2'), QColor('#CBB5AA'), self._hover_p)
            fg = _lerp_color(QColor('#8A827C'), QColor('#57534E'), self._hover_p)
            bd_w = 1.0
            label = self._empty_text or tr('未设置')
            font = ui_font(9.2, QFont.Medium)

        p.setBrush(QBrush(bg))
        p.setPen(QPen(bd, bd_w))
        p.drawRoundedRect(rect, 8.0, 8.0)

        p.setPen(QPen(fg))
        p.setFont(font)
        elided = p.fontMetrics().elidedText(label, Qt.ElideRight, int(rect.width() - 12.0))
        p.drawText(rect, Qt.AlignCenter, elided)
        p.end()


class _RinoTopTabItem(QAbstractButton):
    """顶部导航标签项（底部 3px 暖橙胶囊短线 60fps 弹性伸缩）"""

    def __init__(self, key: str, label: str, height: int = 44, font_size: float = 13.0, parent=None):
        super().__init__(parent)
        self.key = str(key)
        self._label = str(label or '')
        self._tab_h = int(height)
        self._font_size = float(font_size)
        self._selected = False
        self._hover_p = 0.0
        self._select_p = 0.0

        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setFixedHeight(self._tab_h)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._select_anim = QPropertyAnimation(self, b'selectProgress', self)
        self._select_anim.setDuration(200)
        self._select_anim.setEasingCurve(QEasingCurve.OutQuart)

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

    def set_selected(self, selected: bool, animate: bool = True):
        selected = bool(selected)
        self._selected = selected
        self.setChecked(selected)
        target = 1.0 if selected else 0.0
        if not animate or not self.isVisible() or is_headless_or_hidden(self):
            self._select_anim.stop()
            self._select_p = target
            self.update()
            return
        profile = current_motion_profile()
        self._select_anim.stop()
        self._select_anim.setDuration(profile.selection_ms)
        self._select_anim.setEasingCurve(make_ease_out())
        self._select_anim.setStartValue(self._select_p)
        self._select_anim.setEndValue(target)
        self._select_anim.start()

    def sizeHint(self):
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(ui_font(self._font_size, QFont.Bold))
        w = max(76, fm.horizontalAdvance(self._label) + 32)
        return QSize(w, self._tab_h)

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

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        w, h = float(self.width()), float(self.height())
        sp = max(0.0, min(1.0, self._select_p))
        hp = max(0.0, min(1.0, self._hover_p))

        # 悬停柔和中性胶囊背板（选中态隐藏悬停背板，保持极净扁平）
        if hp > 0.01 and sp < 0.8:
            hv_alpha = int(190 * hp * (1.0 - sp))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(243, 227, 220, hv_alpha)))
            p.drawRoundedRect(QRectF(4.0, 4.0, max(2.0, w - 8.0), max(2.0, h - 10.0)), 8.0, 8.0)

        fg = _lerp_color(
            _lerp_color(QColor('#8A827C'), QColor('#57534E'), hp),
            QColor('#1D1D1F'),
            sp,
        )
        font = ui_font(self._font_size, QFont.Bold if sp > 0.45 else QFont.Medium)
        p.setFont(font)
        p.setPen(QPen(fg))
        text_w = float(p.fontMetrics().horizontalAdvance(self._label))
        p.drawText(QRectF(0.0, 0.0, w, h - 5.0), Qt.AlignCenter, self._label)

        # 底部居中的 3px 暖橙圆角短线：未选隐藏，悬停 0.52，选中 1.0
        base_line_w = min(68.0, max(32.0, text_w + 8.0))
        scale_x = 0.52 * hp
        scale_x = scale_x + (1.0 - scale_x) * sp
        opacity = 0.45 * hp
        opacity = opacity + (1.0 - opacity) * sp

        line_w = base_line_w * scale_x
        if line_w >= 2.0 and opacity > 0.02:
            line_col = QColor(255, 149, 0, int(255 * opacity))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(line_col))
            p.drawRoundedRect(
                QRectF((w - line_w) / 2.0, h - 3.5, line_w, 3.0),
                1.5, 1.5,
            )
        p.end()


class RinoTopTabBar(QWidget):
    """Rino 风格单窗顶部标签导航栏（左侧标签组 + 右侧可挂载扩展区，留白处支持拖窗）"""

    changed = Signal(str)

    def __init__(self, tabs, current_key=None, height: int = 44, font_size: float = 13.0, parent=None):
        super().__init__(parent)
        self.setFixedHeight(int(height))
        self.setStyleSheet('background: transparent;')
        self._tabs = {}
        self._keys = []

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)
        self._root_layout = root

        for key, label in (tabs or ()):
            k = str(key)
            btn = _RinoTopTabItem(k, str(label), height=int(height), font_size=float(font_size), parent=self)
            btn.clicked.connect(lambda _checked=False, target=k: self._on_tab_clicked(target))
            self._tabs[k] = btn
            self._keys.append(k)
            root.addWidget(btn)

        root.addStretch(1)

        self.right_layout = QHBoxLayout()
        self.right_layout.setContentsMargins(0, 0, 0, 0)
        self.right_layout.setSpacing(8)
        root.addLayout(self.right_layout)

        initial = current_key if current_key in self._tabs else (self._keys[0] if self._keys else '')
        self._current_key = initial
        if initial:
            self.set_current(initial, animate=False)

    def _on_tab_clicked(self, key: str):
        if key == self._current_key:
            self._tabs[key].setChecked(True)
            return
        self.set_current(key, animate=True)
        self.changed.emit(key)

    def current_key(self) -> str:
        return self._current_key

    def tab_button(self, key: str):
        return self._tabs.get(str(key))

    def set_current(self, key: str, animate: bool = True):
        key_s = str(key or '')
        if key_s not in self._tabs:
            return
        self._current_key = key_s
        for k, btn in self._tabs.items():
            btn.set_selected(k == key_s, animate=animate)


class SectionDivider(QWidget):
    """Rino 风格去框化分节标题线（左侧标题 + 弹性细横线 + 右侧可选辅助控件）"""

    def __init__(self, title: str = '', right_widgets=None, parent=None):
        super().__init__(parent)
        self.setStyleSheet('background: transparent;')
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 2)
        lay.setSpacing(10)
        self._layout = lay

        self.title_label = QLabel(str(title or ''))
        self.title_label.setFont(ui_font(10.8, QFont.Bold))
        self.title_label.setStyleSheet('color: #1D1D1F; background: transparent;')
        lay.addWidget(self.title_label, 0, Qt.AlignVCenter)

        self.line = QFrame()
        self.line.setFixedHeight(1)
        self.line.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.line.setStyleSheet('background: #EADAD3; border: none;')
        lay.addWidget(self.line, 1, Qt.AlignVCenter)

        if right_widgets:
            for w in right_widgets:
                if w is not None:
                    lay.addWidget(w, 0, Qt.AlignVCenter)

    def text(self) -> str:
        return self.title_label.text()

    def setText(self, text: str):
        self.title_label.setText(str(text or ''))

    def add_right_widget(self, widget: QWidget):
        if widget is not None:
            self._layout.addWidget(widget, 0, Qt.AlignVCenter)


class _GamePackMenuRow(QAbstractButton):
    """顶栏当前游戏下拉浮层中的自绘词库包行（60fps 悬停洗色 + 左侧橙色指示条 + 矢量对勾）"""

    def __init__(self, pack_id: str, title: str, subtitle: str = '', selected: bool = False, parent=None):
        super().__init__(parent)
        self._pack_id = str(pack_id or 'none')
        self._title = str(title or '')
        self._subtitle = str(subtitle or '')
        self._selected = bool(selected)
        self._hover = 0.0
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(44 if self._subtitle else 36)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(140)
        self._hover_anim.setEasingCurve(make_ease_out())

    def getHoverProgress(self) -> float:
        return self._hover

    def setHoverProgress(self, v: float):
        self._hover = float(v)
        self.update()

    hoverProgress = Property(float, getHoverProgress, setHoverProgress)

    def pack_id(self) -> str:
        return self._pack_id

    def enterEvent(self, event):
        super().enterEvent(event)
        self._animate_hover(1.0)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._animate_hover(0.0)

    def _animate_hover(self, target: float):
        prof = current_motion_profile()
        if is_headless_or_hidden(self) or prof.hover_ms <= 0:
            self._hover_anim.stop()
            self._hover = target
            self.update()
            return
        self._hover_anim.stop()
        self._hover_anim.setDuration(prof.hover_ms)
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)

        base_bg = QColor('#FDF8F5') if self._selected else QColor('#FFF4F0')
        hover_bg = QColor('#F3E3DC')
        bg = _lerp_color(base_bg, hover_bg, self._hover * (0.45 if self._selected else 0.85))

        p.setBrush(QBrush(bg))
        if self._selected:
            p.setPen(QPen(QColor('#EADAD3'), 1.0))
        else:
            p.setPen(Qt.NoPen)
        p.drawRoundedRect(r, 9.0, 9.0)

        if self._selected:
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor('#FF9500')))
            bar_h = min(20.0, r.height() - 14.0)
            p.drawRoundedRect(QRectF(r.left() + 4.0, r.center().y() - bar_h / 2.0, 3.0, bar_h), 1.5, 1.5)

        left_x = int(r.left() + 14)
        right_pad = 30 if self._selected else 12
        avail_w = max(40, int(r.width()) - left_x - right_pad)

        title_font = ui_font(9.4, QFont.Bold if self._selected else QFont.Medium)
        p.setFont(title_font)
        p.setPen(QColor('#1D1D1F') if self._selected else QColor('#3C3836'))
        fm_t = p.fontMetrics()
        elided_title = fm_t.elidedText(self._title, Qt.ElideRight, avail_w)

        if self._subtitle:
            p.drawText(QRect(left_x, int(r.top()) + 5, avail_w, 18), Qt.AlignLeft | Qt.AlignVCenter, elided_title)
            sub_font = ui_font(8.1, QFont.Medium)
            p.setFont(sub_font)
            p.setPen(QColor('#8A827C'))
            fm_s = p.fontMetrics()
            elided_sub = fm_s.elidedText(self._subtitle, Qt.ElideRight, avail_w)
            p.drawText(QRect(left_x, int(r.top()) + 22, avail_w, 16), Qt.AlignLeft | Qt.AlignVCenter, elided_sub)
        else:
            p.drawText(QRect(left_x, int(r.top()), avail_w, int(r.height())), Qt.AlignLeft | Qt.AlignVCenter, elided_title)

        if self._selected:
            chk_cx = r.right() - 16.0
            chk_cy = r.center().y()
            draw_animated_checkmark(p, chk_cx, chk_cy, 0.92, 1.0, QColor('#FF9500'), 1.9)

        p.end()


class _GamePackCreateRow(QAbstractButton):
    """顶栏下拉底部的「创建专属游戏」固定动作行（自绘矢量加号 + 暖橙高亮）"""

    def __init__(self, label: str, parent=None):
        super().__init__(parent)
        self._label = str(label or '')
        self._hover = 0.0
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(38)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(140)
        self._hover_anim.setEasingCurve(make_ease_out())

    def getHoverProgress(self) -> float:
        return self._hover

    def setHoverProgress(self, v: float):
        self._hover = float(v)
        self.update()

    hoverProgress = Property(float, getHoverProgress, setHoverProgress)

    def text(self) -> str:
        return self._label

    def enterEvent(self, event):
        super().enterEvent(event)
        self._animate_hover(1.0)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._animate_hover(0.0)

    def _animate_hover(self, target: float):
        prof = current_motion_profile()
        if is_headless_or_hidden(self) or prof.hover_ms <= 0:
            self._hover_anim.stop()
            self._hover = target
            self.update()
            return
        self._hover_anim.stop()
        self._hover_anim.setDuration(prof.hover_ms)
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)

        bg = _lerp_color(QColor('#FFF4F0'), QColor('#FAEBDD'), self._hover)
        p.setBrush(QBrush(bg))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(r, 9.0, 9.0)

        cx = r.left() + 20.0
        cy = r.center().y()
        p.setBrush(QBrush(QColor('#FAEBDD')))
        p.setPen(QPen(QColor('#F0C999'), 1.0))
        p.drawEllipse(QPointF(cx, cy), 8.5, 8.5)

        p.setPen(QPen(QColor('#C46A00'), 1.7, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(cx - 4.0, cy), QPointF(cx + 4.0, cy))
        p.drawLine(QPointF(cx, cy - 4.0), QPointF(cx, cy + 4.0))

        p.setFont(ui_font(9.4, QFont.Bold))
        p.setPen(QColor('#C46A00'))
        text_rect = QRect(int(r.left() + 36), int(r.top()), max(40, int(r.width()) - 46), int(r.height()))
        p.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, self._label)
        p.end()


class _GamePackDropdownPopup(QWidget):
    """顶栏当前游戏选择下拉浮层（暖瓷圆角扁平卡 + 60fps 淡入）"""

    pack_selected = Signal(str)
    create_requested = Signal()
    closed = Signal()

    SHADOW_MARGIN = 8
    BORDER_RADIUS = 13
    POPUP_WIDTH = 264

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.setFixedWidth(self.POPUP_WIDTH + self.SHADOW_MARGIN * 2)

        self._rows = []
        self._create_row = None

        m = self.SHADOW_MARGIN
        root = QVBoxLayout(self)
        root.setContentsMargins(m + 8, m + 8, m + 8, m + 8)
        root.setSpacing(6)
        self._root_lay = root

        from foxo.i18n import tr
        hdr = QLabel(tr('选择当前游戏'))
        hdr.setFont(ui_font(8.6, QFont.Bold))
        hdr.setStyleSheet('color: #8A827C; background: transparent; padding: 2px 6px;')
        root.addWidget(hdr)
        self._hdr_lbl = hdr

        self._list_scroll = QScrollArea(self)
        self._list_scroll.setFrameShape(QFrame.NoFrame)
        self._list_scroll.setWidgetResizable(True)
        self._list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._list_scroll.setStyleSheet('QScrollArea { background: transparent; border: none; }')
        self._list_container = QWidget()
        self._list_container.setStyleSheet('background: transparent;')
        self._list_lay = QVBoxLayout(self._list_container)
        self._list_lay.setContentsMargins(0, 0, 0, 0)
        self._list_lay.setSpacing(3)
        self._list_scroll.setWidget(self._list_container)
        attach_smooth_scroll(self._list_scroll)
        root.addWidget(self._list_scroll)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet('background: #EADAD3; border: none;')
        root.addWidget(sep)

        self._create_row = _GamePackCreateRow(tr('创建专属游戏'), self)
        self._create_row.clicked.connect(self._on_create_clicked)
        root.addWidget(self._create_row)

    def populate(self, packs, active_id: str):
        from foxo.i18n import tr
        self._rows.clear()
        while self._list_lay.count():
            item = self._list_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()

        entries = list(packs or ())
        total_h = 0
        for pid, pname, nt, ne in entries:
            sub = tr('{nt} 术语 / {ne} 直替', nt=nt, ne=ne)
            row = _GamePackMenuRow(pid, pname, sub, selected=(pid == active_id), parent=self._list_container)
            row.clicked.connect(lambda _checked=False, target=pid: self._on_pick(target))
            self._list_lay.addWidget(row)
            self._rows.append(row)
            total_h += row.height() + 3

        none_row = _GamePackMenuRow(
            'none',
            tr('无（仅通用词典）'),
            tr('不启用游戏专属词库包'),
            selected=(active_id == 'none' or not active_id),
            parent=self._list_container,
        )
        none_row.clicked.connect(lambda _checked=False: self._on_pick('none'))
        self._list_lay.addWidget(none_row)
        self._rows.append(none_row)
        total_h += none_row.height()

        scroll_h = min(240, max(44, total_h + 2))
        self._list_scroll.setFixedHeight(scroll_h)
        self.adjustSize()

    def _on_pick(self, pack_id: str):
        self.hide()
        self.pack_selected.emit(pack_id)

    def _on_create_clicked(self):
        self.hide()
        self.create_requested.emit()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.closed.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(self.rect(), QBrush(QColor(0, 0, 0, 0)))
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)

        m = self.SHADOW_MARGIN
        card = QRectF(m, m, self.width() - 2 * m, self.height() - 2 * m)

        # 柔和多层暖调阴影
        for i, alpha in ((3, 10), (2, 16), (1, 22)):
            sr = card.adjusted(-i, -i + 1.5, i, i + 2.5)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(45, 32, 24, alpha)))
            p.drawRoundedRect(sr, self.BORDER_RADIUS + i, self.BORDER_RADIUS + i)

        p.setBrush(QBrush(QColor('#FFF4F0')))
        p.setPen(QPen(QColor('#DECBC2'), 1.0))
        p.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), self.BORDER_RADIUS, self.BORDER_RADIUS)
        p.end()


class GamePackDropdownButton(QAbstractButton):
    """顶栏右侧「选择当前游戏」扁平胶囊下拉按钮（含展开箭头旋转动效与自绘下拉浮层）"""

    pack_selected = Signal(str)
    create_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._packs = []
        self._active_id = 'none'
        self._display_label = ''
        self._variant = 'outline'
        self._hover = 0.0
        self._arrow_rot = 0.0
        self._popup_open = False
        self._popup = None

        self.setCursor(Qt.PointingHandCursor)
        self.setFont(ui_font(9.0, QFont.Medium))
        self.setFixedHeight(30)
        self.setMinimumWidth(116)
        self.setMaximumWidth(210)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(150)
        self._hover_anim.setEasingCurve(make_ease_out())

        self._arrow_anim = QPropertyAnimation(self, b'arrowRotation', self)
        self._arrow_anim.setDuration(180)
        self._arrow_anim.setEasingCurve(make_ease_out())

        self.clicked.connect(self.toggle_popup)
        self.set_packs([], 'none')

    def getHoverProgress(self) -> float:
        return self._hover

    def setHoverProgress(self, v: float):
        self._hover = float(v)
        self.update()

    hoverProgress = Property(float, getHoverProgress, setHoverProgress)

    def getArrowRotation(self) -> float:
        return self._arrow_rot

    def setArrowRotation(self, v: float):
        self._arrow_rot = float(v)
        self.update()

    arrowRotation = Property(float, getArrowRotation, setArrowRotation)

    @staticmethod
    def _short_pack_name(name: str) -> str:
        s = str(name or '').strip()
        if '(' in s and s.index('(') >= 2:
            s = s[:s.index('(')].strip()
        return s

    def set_packs(self, packs, active_id: str):
        from foxo.i18n import tr
        self._packs = list(packs or ())
        self._active_id = str(active_id or 'none')

        matched = None
        for pid, pname, nt, ne in self._packs:
            if pid == self._active_id:
                matched = (pid, pname, nt, ne)
                break

        if matched is not None:
            _pid, pname, nt, ne = matched
            self._display_label = self._short_pack_name(pname)
            self.setToolTip(tr('当前游戏：{name}（{nt} 术语 / {ne} 直替）', name=pname, nt=nt, ne=ne))
        else:
            self._active_id = 'none'
            self._display_label = tr('未选择游戏')
            self.setToolTip(tr('当前未启用游戏专属词库包，点击选择或创建专属游戏'))

        self.updateGeometry()
        self.update()

    def active_pack_id(self) -> str:
        return self._active_id

    def text(self) -> str:
        fm = self.fontMetrics()
        avail = max(40, self.width() - 42)
        if self.width() > 50:
            return fm.elidedText(self._display_label, Qt.ElideRight, avail)
        return self._display_label

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        tw = fm.horizontalAdvance(self._display_label)
        w = max(116, min(210, tw + 44))
        return QSize(w, 30)

    def _animate_hover(self, target: float):
        prof = current_motion_profile()
        if is_headless_or_hidden(self) or prof.hover_ms <= 0:
            self._hover_anim.stop()
            self._hover = target
            self.update()
            return
        self._hover_anim.stop()
        self._hover_anim.setDuration(prof.hover_ms)
        self._hover_anim.setStartValue(self._hover)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def _animate_arrow(self, deg: float):
        prof = current_motion_profile()
        if is_headless_or_hidden(self) or prof.selection_ms <= 0:
            self._arrow_anim.stop()
            self._arrow_rot = deg
            self.update()
            return
        self._arrow_anim.stop()
        self._arrow_anim.setDuration(prof.selection_ms)
        self._arrow_anim.setStartValue(self._arrow_rot)
        self._arrow_anim.setEndValue(deg)
        self._arrow_anim.start()

    def enterEvent(self, event):
        super().enterEvent(event)
        self._animate_hover(1.0)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._animate_hover(0.0)

    def toggle_popup(self):
        if self._popup_open and self._popup is not None and self._popup.isVisible():
            self.close_popup()
        else:
            self.open_popup()

    def open_popup(self):
        if self._popup is None:
            self._popup = _GamePackDropdownPopup(None)
            self._popup.pack_selected.connect(self._on_popup_pack_selected)
            self._popup.create_requested.connect(self._on_popup_create_requested)
            self._popup.closed.connect(self._on_popup_closed)

        self._popup.populate(self._packs, self._active_id)
        if is_headless_or_hidden(self):
            self._popup.setAttribute(Qt.WA_DontShowOnScreen, True)

        gpos = self.mapToGlobal(QPoint(self.width(), self.height()))
        m = self._popup.SHADOW_MARGIN
        px = gpos.x() - self._popup.width() + m
        py = gpos.y() - m + 4
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            px = max(avail.left() - m + 6, min(px, avail.right() - self._popup.width() + m - 6))
            if py + self._popup.height() - m > avail.bottom() - 6:
                py = self.mapToGlobal(QPoint(0, 0)).y() - self._popup.height() + m - 4
        self._popup.move(px, py)
        self._popup_open = True
        self._animate_arrow(180.0)
        self._popup.show()
        animate_popup_fade_in(self._popup)
        self.update()

    def close_popup(self):
        if self._popup is not None and self._popup.isVisible():
            self._popup.hide()
        self._popup_open = False
        self._animate_arrow(0.0)
        self.update()

    def _on_popup_closed(self):
        self._popup_open = False
        self._animate_arrow(0.0)
        self.update()

    def _on_popup_pack_selected(self, pack_id: str):
        self.pack_selected.emit(pack_id)

    def _on_popup_create_requested(self):
        self.create_requested.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75)

        if self._popup_open:
            bg = QColor('#FDF8F5')
            border = QColor('#FF9500')
            bw = 1.25
        else:
            bg = _lerp_color(QColor('#F9ECE6'), QColor('#F3E3DC'), self._hover)
            border = _lerp_color(QColor('#EADAD3'), QColor('#CBB5AA'), self._hover)
            bw = 1.0

        p.setBrush(QBrush(bg))
        p.setPen(QPen(border, bw))
        p.drawRoundedRect(r, 9.0, 9.0)

        # 左侧状态圆点
        dot_color = QColor('#FF9500') if self._active_id != 'none' else QColor('#8A827C')
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(dot_color))
        p.drawEllipse(QPointF(r.left() + 13.0, r.center().y()), 3.2, 3.2)

        # 中间游戏名称（自动省略）
        p.setFont(self.font())
        p.setPen(QColor('#1D1D1F'))
        text_rect = QRect(int(r.left() + 22), int(r.top()), max(24, int(r.width()) - 42), int(r.height()))
        fm = p.fontMetrics()
        elided = fm.elidedText(self._display_label, Qt.ElideRight, text_rect.width())
        p.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, elided)

        # 右侧旋转下拉箭头
        cx = r.right() - 12.5
        cy = r.center().y()
        p.save()
        p.translate(cx, cy)
        p.rotate(self._arrow_rot)
        p.setPen(QPen(QColor('#57534E'), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawLine(QPointF(-3.4, -1.6), QPointF(0.0, 1.8))
        p.drawLine(QPointF(0.0, 1.8), QPointF(3.4, -1.6))
        p.restore()
        p.end()


_TOAST_TONES = {
    'info': {
        'accent': '#FF9500',
        'progress': QColor(255, 149, 0, 145),
    },
    'success': {
        'accent': '#34C759',
        'progress': QColor(52, 199, 89, 155),
    },
    'warning': {
        'accent': '#FF9500',
        'progress': QColor(255, 149, 0, 165),
    },
    'error': {
        'accent': '#FF3B30',
        'progress': QColor(255, 59, 48, 165),
    },
}


class _ToastBadge(QWidget):
    """通知弹窗左侧图标徽章（品牌信息/运行态展示 Foxo 矢量标，警告/错误展示扁平语义徽章）"""

    def __init__(self, logo_icon: QIcon = None, parent=None):
        super().__init__(parent)
        self._logo_icon = logo_icon
        self._tone = 'info'
        self.setFixedSize(34, 34)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_logo_icon(self, logo_icon: QIcon):
        self._logo_icon = logo_icon
        self.update()

    def set_tone(self, tone: str):
        self._tone = tone if tone in _TOAST_TONES else 'info'
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0

        if self._tone in ('info', 'success'):
            drawn = False
            if self._logo_icon is not None and not self._logo_icon.isNull():
                pix = self._logo_icon.pixmap(32, 32)
                if not pix.isNull():
                    p.drawPixmap(QRect(1, 1, 32, 32), pix)
                    drawn = True
            if not drawn:
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(QColor('#FF9500')))
                p.drawRoundedRect(QRectF(1.0, 1.0, 32.0, 32.0), 8.5, 8.5)
                p.setPen(QPen(QColor('#FFF4F0')))
                p.setFont(ui_font(9.5, QFont.Bold))
                p.drawText(QRectF(1.0, 1.0, 32.0, 32.0), Qt.AlignCenter, 'FX')
            if self._tone == 'success':
                dot_c = QPointF(27.0, 27.0)
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(QColor('#FFF4F0')))
                p.drawEllipse(dot_c, 5.8, 5.8)
                p.setBrush(QBrush(QColor('#34C759')))
                p.drawEllipse(dot_c, 4.2, 4.2)
        elif self._tone == 'warning':
            p.setBrush(QBrush(QColor('#FAEBDD')))
            p.setPen(QPen(QColor('#F0C999'), 1.0))
            p.drawRoundedRect(QRectF(1.0, 1.0, 32.0, 32.0), 9.0, 9.0)
            p.setPen(QPen(QColor('#C46A00'), 2.2, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(cx, cy - 6.2), QPointF(cx, cy + 1.4))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor('#C46A00')))
            p.drawEllipse(QPointF(cx, cy + 5.6), 1.45, 1.45)
        else:
            p.setBrush(QBrush(QColor('#FDECEB')))
            p.setPen(QPen(QColor('#F5B8B4'), 1.0))
            p.drawRoundedRect(QRectF(1.0, 1.0, 32.0, 32.0), 9.0, 9.0)
            p.setPen(QPen(QColor('#FF3B30'), 2.1, Qt.SolidLine, Qt.RoundCap))
            d = 4.6
            p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            p.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))
        p.end()


class _ToastCloseButton(QAbstractButton):
    """通知弹窗右上角轻量关闭按钮"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hover_p = 0.0
        self.setFixedSize(24, 24)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(120)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _animate_hover(self, target: float):
        if is_headless_or_hidden(self):
            self._hover_anim.stop()
            self._hover_p = float(target)
            self.update()
            return
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(float(target))
        self._hover_anim.start()

    def enterEvent(self, event):
        self._animate_hover(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._animate_hover(0.0)
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        if self._hover_p > 0.01:
            bg = QColor('#F3E3DC')
            bg.setAlpha(int(round(255 * self._hover_p)))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(bg))
            p.drawEllipse(QPointF(cx, cy), 10.5, 10.5)
        fg = _lerp_color(QColor('#8A827C'), QColor('#1D1D1F'), self._hover_p)
        p.setPen(QPen(fg, 1.6, Qt.SolidLine, Qt.RoundCap))
        d = 3.8
        p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
        p.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))
        p.end()


class FoxoToastPopup(QWidget):
    """Foxo 自绘暖瓷扁平桌面浮动通知弹窗（无焦点不抢游戏、防截屏自捕获、悬停暂停倒计时）"""

    SHADOW_MARGIN = 14
    BORDER_RADIUS = 14
    CARD_WIDTH = 332
    SCREEN_MARGIN_X = 16
    SCREEN_MARGIN_Y = 16

    def __init__(self, logo_icon: QIcon = None, parent=None):
        super().__init__(parent)
        from foxo.i18n import tr

        self._logo_icon = logo_icon
        self._tone = 'info'
        self._title_text = ''
        self._body_text = ''
        self._duration_ms = 2600
        self._on_click = None
        self._hover_p = 0.0
        self._progress = 1.0
        self._hovered = False
        self._dismissing = False
        self._win32_configured = False
        self._target_pos = QPoint(0, 0)
        self._slide_anim = None
        self._progress_anim = None

        self.setObjectName('foxoToastPopup')
        self.setWindowFlags(
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setMouseTracking(True)
        self.setFixedWidth(self.CARD_WIDTH + self.SHADOW_MARGIN * 2)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(140)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        sm = self.SHADOW_MARGIN
        root = QHBoxLayout(self)
        root.setContentsMargins(sm + 18, sm + 13, sm + 12, sm + 16)
        root.setSpacing(12)

        self._badge = _ToastBadge(logo_icon=logo_icon, parent=self)
        root.addWidget(self._badge, 0, Qt.AlignVCenter)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(3)
        text_col.addStretch(1)

        self._title_lbl = QLabel('')
        self._title_lbl.setFont(ui_font(10.5, QFont.Bold))
        self._title_lbl.setStyleSheet('color: #1D1D1F; background: transparent;')
        self._title_lbl.setWordWrap(True)
        self._title_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        text_col.addWidget(self._title_lbl)

        self._body_lbl = QLabel('')
        self._body_lbl.setFont(ui_font(9.5, QFont.Medium))
        self._body_lbl.setStyleSheet('color: #57534E; background: transparent;')
        self._body_lbl.setWordWrap(True)
        self._body_lbl.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        text_col.addWidget(self._body_lbl)
        text_col.addStretch(1)

        root.addLayout(text_col, 1)

        self._close_btn = _ToastCloseButton(self)
        self._close_btn.setToolTip(tr('关闭通知'))
        self._close_btn.clicked.connect(lambda: self.dismiss(animate=True))
        root.addWidget(self._close_btn, 0, Qt.AlignTop)

    def _get_hp(self):
        return self._hover_p

    def _set_hp(self, v):
        self._hover_p = float(v)
        self.update()

    hoverProgress = Property(float, _get_hp, _set_hp)

    def _stop_slide_anim(self):
        if self._slide_anim is not None:
            try:
                self._slide_anim.stop()
            except Exception:
                pass
            self._slide_anim = None

    def _stop_progress_anim(self):
        if self._progress_anim is not None:
            try:
                self._progress_anim.stop()
            except Exception:
                pass
            self._progress_anim = None

    def _compute_target_pos(self) -> QPoint:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QPoint(0, 0)
        avail = screen.availableGeometry()
        tx = avail.right() - self.width() + self.SHADOW_MARGIN - self.SCREEN_MARGIN_X + 1
        ty = avail.bottom() - self.height() + self.SHADOW_MARGIN - self.SCREEN_MARGIN_Y + 1
        return QPoint(max(avail.left(), tx), max(avail.top(), ty))

    def show_toast(
        self,
        title: str,
        message: str = '',
        tone: str = 'info',
        duration_ms: int = 2600,
        on_click=None,
    ):
        from foxo.i18n import tr

        was_visible = self.isVisible() and not self._dismissing
        self._stop_slide_anim()
        self._stop_progress_anim()
        self._dismissing = False

        self._tone = tone if tone in _TOAST_TONES else 'info'
        self._title_text = str(title or '')
        self._body_text = str(message or '')
        self._duration_ms = max(0, int(duration_ms))
        self._on_click = on_click if callable(on_click) else None
        self._progress = 1.0

        self._badge.set_tone(self._tone)
        self._title_lbl.setText(self._title_text)
        self._body_lbl.setText(self._body_text)
        self._body_lbl.setVisible(bool(self._body_text))
        self._close_btn.setToolTip(tr('关闭通知'))
        self.setCursor(Qt.PointingHandCursor if self._on_click is not None else Qt.ArrowCursor)

        self.layout().activate()
        self.adjustSize()
        min_h = 64 + self.SHADOW_MARGIN * 2
        hint_h = max(min_h, self.sizeHint().height())
        self.setFixedHeight(hint_h)

        self._target_pos = self._compute_target_pos()
        headless = is_headless_or_hidden(self)

        if headless:
            self.move(self._target_pos)
            self.setWindowOpacity(1.0)
            self.show()
            self.update()
            return

        if not was_visible:
            start_pos = QPoint(self._target_pos.x(), self._target_pos.y() + 12)
            self.move(start_pos)
            self.setWindowOpacity(0.0)
            self.show()
            self.raise_()
        else:
            self.move(self._target_pos)
            self.setWindowOpacity(1.0)
            self.raise_()

        if sys.platform == 'win32' and not self._win32_configured:
            try:
                from foxo.capture import configure_non_activating_popup
                configure_non_activating_popup(self, exclude_from_capture=True)
                self._win32_configured = True
            except Exception:
                pass

        if not was_visible:
            profile = current_motion_profile()
            dur = max(120, profile.tab_ms - 40)
            group = QParallelAnimationGroup(self)
            fade = QPropertyAnimation(self, b'windowOpacity', group)
            fade.setDuration(dur)
            fade.setStartValue(0.0)
            fade.setEndValue(1.0)
            fade.setEasingCurve(make_ease_out())
            group.addAnimation(fade)

            move_anim = QPropertyAnimation(self, b'pos', group)
            move_anim.setDuration(dur + 20)
            move_anim.setStartValue(QPoint(self._target_pos.x(), self._target_pos.y() + 12))
            move_anim.setEndValue(self._target_pos)
            move_anim.setEasingCurve(make_ease_out())
            group.addAnimation(move_anim)

            def _enter_done():
                self.setWindowOpacity(1.0)
                self._slide_anim = None

            group.finished.connect(_enter_done)
            self._slide_anim = group
            group.start()

        if self._duration_ms > 0:
            prog = QVariantAnimation(self)
            prog.setDuration(self._duration_ms)
            prog.setStartValue(1.0)
            prog.setEndValue(0.0)
            prog.setEasingCurve(QEasingCurve.Linear)
            prog.valueChanged.connect(self._on_progress_changed)
            prog.finished.connect(self._on_auto_dismiss_timeout)
            self._progress_anim = prog
            prog.start()
            if self._hovered:
                prog.pause()

        self.update()

    def _on_progress_changed(self, value):
        self._progress = float(value)
        self.update()

    def _on_auto_dismiss_timeout(self):
        self._progress_anim = None
        self.dismiss(animate=True)

    def dismiss(self, animate: bool = True):
        self._stop_progress_anim()
        if not animate:
            self._stop_slide_anim()
            self._dismissing = False
            self.hide()
            self.setWindowOpacity(1.0)
            return
        if not self.isVisible() or self._dismissing:
            return
        if is_headless_or_hidden(self):
            self._stop_slide_anim()
            self._dismissing = False
            self.hide()
            self.setWindowOpacity(1.0)
            return

        self._stop_slide_anim()
        self._dismissing = True
        start_pos = self.pos()
        end_pos = QPoint(start_pos.x(), start_pos.y() + 8)

        group = QParallelAnimationGroup(self)
        fade = QPropertyAnimation(self, b'windowOpacity', group)
        fade.setDuration(140)
        fade.setStartValue(float(self.windowOpacity()))
        fade.setEndValue(0.0)
        fade.setEasingCurve(make_close_ease())
        group.addAnimation(fade)

        move_anim = QPropertyAnimation(self, b'pos', group)
        move_anim.setDuration(140)
        move_anim.setStartValue(start_pos)
        move_anim.setEndValue(end_pos)
        move_anim.setEasingCurve(make_close_ease())
        group.addAnimation(move_anim)

        def _exit_done():
            self._dismissing = False
            self._slide_anim = None
            self.hide()
            self.move(self._target_pos)
            self.setWindowOpacity(1.0)

        group.finished.connect(_exit_done)
        self._slide_anim = group
        group.start()

    def _animate_hover(self, target: float):
        if is_headless_or_hidden(self):
            self._hover_anim.stop()
            self._hover_p = float(target)
            self.update()
            return
        self._hover_anim.stop()
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(float(target))
        self._hover_anim.start()

    def enterEvent(self, event):
        self._hovered = True
        self._animate_hover(1.0)
        if self._progress_anim is not None and self._progress_anim.state() == QAbstractAnimation.Running:
            self._progress_anim.pause()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._animate_hover(0.0)
        if (
            not self._dismissing
            and self._progress_anim is not None
            and self._progress_anim.state() == QAbstractAnimation.Paused
        ):
            self._progress_anim.resume()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            cb = self._on_click
            self.dismiss(animate=True)
            if callable(cb):
                cb()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        w, h = self.width(), self.height()
        m = self.SHADOW_MARGIN
        r = self.BORDER_RADIUS

        # 清除透明底，防止 Windows 分层窗口残影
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
            p.setBrush(QBrush(QColor(29, 29, 31, int(24 * alpha))))
            sr = card_rect.adjusted(-expand, -expand + 3, expand, expand + 3)
            p.drawRoundedRect(sr, r + expand * 0.45, r + expand * 0.45)

        bg = _lerp_color(QColor('#FFF4F0'), QColor('#FDF8F5'), self._hover_p)
        bd = _lerp_color(QColor('#DECBC2'), QColor('#CBB5AA'), self._hover_p)
        p.setBrush(QBrush(bg))
        p.setPen(QPen(bd, 1.0))
        p.drawRoundedRect(QRectF(card_rect), float(r), float(r))

        tone_spec = _TOAST_TONES.get(self._tone, _TOAST_TONES['info'])
        accent = QColor(tone_spec['accent'])

        # 左侧圆角语义指示条
        ind_h = min(42.0, max(20.0, float(card_rect.height()) - 26.0))
        ind_rect = QRectF(
            float(card_rect.left()) + 6.0,
            float(card_rect.top()) + (float(card_rect.height()) - ind_h) / 2.0,
            3.0,
            ind_h,
        )
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(accent))
        p.drawRoundedRect(ind_rect, 1.5, 1.5)

        # 底部自动关闭细进度条
        if self._duration_ms > 0:
            track_w = max(20.0, float(card_rect.width()) - 28.0)
            track_rect = QRectF(
                float(card_rect.left()) + 14.0,
                float(card_rect.bottom()) - 6.0,
                track_w,
                2.2,
            )
            p.setBrush(QBrush(QColor(234, 218, 211, 150)))
            p.drawRoundedRect(track_rect, 1.1, 1.1)

            prog_ratio = max(0.0, min(1.0, float(self._progress)))
            if prog_ratio > 0.005:
                fill_rect = QRectF(
                    track_rect.left(),
                    track_rect.top(),
                    track_w * prog_ratio,
                    track_rect.height(),
                )
                p.setBrush(QBrush(tone_spec['progress']))
                p.drawRoundedRect(fill_rect, 1.1, 1.1)

        p.end()
