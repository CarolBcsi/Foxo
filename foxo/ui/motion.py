"""Foxo 统一 60fps 动效引擎：档位配置、物理缓动曲线、平滑滚动、浮动指示器与级联入场"""

from dataclasses import dataclass
import math

from PySide6.QtCore import (
    Qt, QObject, QEvent, QTimer, QElapsedTimer, QRect, QRectF, QPoint, QPointF,
    Property, QEasingCurve, QPropertyAnimation, QVariantAnimation, QParallelAnimationGroup,
    QSequentialAnimationGroup, QPauseAnimation,
)
from PySide6.QtGui import (
    QColor, QPainter, QPen, QBrush, QLinearGradient, QPainterPath, QPixmap,
)
from PySide6.QtWidgets import (
    QWidget, QAbstractScrollArea, QAbstractItemView, QScrollBar, QTabWidget,
    QStackedWidget, QGraphicsOpacityEffect, QApplication, QComboBox, QMenu,
)

try:
    from shiboken6 import isValid as _qt_is_valid
except ImportError:
    def _qt_is_valid(obj):
        return obj is not None

from foxo.config import config, save_config
from foxo.ui.theme import tcol


@dataclass(frozen=True)
class MotionProfile:
    hover_scale: float
    pressed_scale: float
    hover_lift: float
    press_offset: float
    compact_hover_scale: float
    compact_pressed_scale: float
    hover_ms: int
    press_ms: int
    return_ms: int
    tab_ms: int
    selection_ms: int
    scroll_step_px: float
    scroll_smooth_rate: float
    cascade_stagger_ms: int
    cascade_item_ms: int
    uses_spring: bool
    spring_overshoot: float
    enable_sheen: bool


MOTION_PROFILES = {
    'performance': MotionProfile(
        hover_scale=1.0,
        pressed_scale=0.990,
        hover_lift=-0.5,
        press_offset=0.6,
        compact_hover_scale=1.03,
        compact_pressed_scale=0.92,
        hover_ms=110,
        press_ms=65,
        return_ms=130,
        tab_ms=180,
        selection_ms=160,
        scroll_step_px=72.0,
        scroll_smooth_rate=18.0,
        cascade_stagger_ms=10,
        cascade_item_ms=130,
        uses_spring=False,
        spring_overshoot=0.0,
        enable_sheen=False,
    ),
    'balanced': MotionProfile(
        hover_scale=1.0,
        pressed_scale=0.986,
        hover_lift=-1.0,
        press_offset=0.9,
        compact_hover_scale=1.055,
        compact_pressed_scale=0.88,
        hover_ms=160,
        press_ms=85,
        return_ms=200,
        tab_ms=250,
        selection_ms=220,
        scroll_step_px=96.0,
        scroll_smooth_rate=13.5,
        cascade_stagger_ms=18,
        cascade_item_ms=190,
        uses_spring=False,
        spring_overshoot=0.45,
        enable_sheen=True,
    ),
    'comfort': MotionProfile(
        hover_scale=1.0,
        pressed_scale=0.982,
        hover_lift=-1.5,
        press_offset=1.1,
        compact_hover_scale=1.07,
        compact_pressed_scale=0.85,
        hover_ms=200,
        press_ms=95,
        return_ms=260,
        tab_ms=300,
        selection_ms=280,
        scroll_step_px=112.0,
        scroll_smooth_rate=11.0,
        cascade_stagger_ms=24,
        cascade_item_ms=230,
        uses_spring=True,
        spring_overshoot=0.95,
        enable_sheen=True,
    ),
}


def get_motion_level() -> str:
    lvl = config.get('animation_level', 'comfort')
    return lvl if lvl in MOTION_PROFILES else 'comfort'


def set_motion_level(level: str, persist: bool = True) -> str:
    lvl = level if level in MOTION_PROFILES else 'comfort'
    config['animation_level'] = lvl
    if persist:
        save_config(config)
    return lvl


def current_motion_profile() -> MotionProfile:
    return MOTION_PROFILES[get_motion_level()]


def make_ease_out(level: str = None) -> QEasingCurve:
    lvl = level if level in MOTION_PROFILES else get_motion_level()
    if lvl == 'performance':
        return QEasingCurve(QEasingCurve.OutCubic)
    if lvl == 'balanced':
        return QEasingCurve(QEasingCurve.OutQuart)
    return QEasingCurve(QEasingCurve.OutQuint)


def make_return_ease(level: str = None) -> QEasingCurve:
    lvl = level if level in MOTION_PROFILES else get_motion_level()
    profile = MOTION_PROFILES[lvl]
    if profile.uses_spring:
        curve = QEasingCurve(QEasingCurve.OutBack)
        curve.setOvershoot(profile.spring_overshoot)
        return curve
    return make_ease_out(lvl)


def make_spring_ease(overshoot: float = None, level: str = None) -> QEasingCurve:
    lvl = level if level in MOTION_PROFILES else get_motion_level()
    profile = MOTION_PROFILES[lvl]
    ov = profile.spring_overshoot if overshoot is None else float(overshoot)
    if profile.uses_spring or ov > 0.0:
        curve = QEasingCurve(QEasingCurve.OutBack)
        curve.setOvershoot(max(0.0, ov))
        return curve
    return QEasingCurve(QEasingCurve.OutQuart)


def make_press_ease() -> QEasingCurve:
    return QEasingCurve(QEasingCurve.OutCubic)


def make_close_ease() -> QEasingCurve:
    return QEasingCurve(QEasingCurve.InCubic)


def is_headless_or_hidden(widget: QWidget) -> bool:
    """判断窗口是否处于单元测试隐藏态（避免无头测试期间启动真实窗口动画干扰像素断言）"""
    if widget is None or not _qt_is_valid(widget):
        return True
    try:
        if widget.testAttribute(Qt.WA_DontShowOnScreen):
            return True
        win = widget.window()
        if win is not None and _qt_is_valid(win) and win.testAttribute(Qt.WA_DontShowOnScreen):
            return True
    except RuntimeError:
        return True
    return False


def draw_animated_checkmark(
    p: QPainter,
    cx: float,
    cy: float,
    scale: float,
    progress: float,
    color: QColor,
    pen_width: float = 1.8,
):
    """分段渐进描边绘制对勾（0.0..0.42 绘制短臂，0.42..1.0 绘制长臂）"""
    t = max(0.0, min(1.0, float(progress)))
    if t <= 0.01:
        return

    p0 = QPointF(cx - 4.0 * scale, cy + 0.3 * scale)
    p1 = QPointF(cx - 1.2 * scale, cy + 3.1 * scale)
    p2 = QPointF(cx + 4.3 * scale, cy - 2.9 * scale)

    path = QPainterPath()
    path.moveTo(p0)

    split = 0.42
    if t <= split:
        seg1 = t / split
        mid = QPointF(
            p0.x() + (p1.x() - p0.x()) * seg1,
            p0.y() + (p1.y() - p0.y()) * seg1,
        )
        path.lineTo(mid)
    else:
        seg2 = (t - split) / (1.0 - split)
        path.lineTo(p1)
        end = QPointF(
            p1.x() + (p2.x() - p1.x()) * seg2,
            p1.y() + (p2.y() - p1.y()) * seg2,
        )
        path.lineTo(end)

    col = QColor(color)
    col.setAlpha(int(col.alpha() * min(1.0, t * 1.4)))
    p.save()
    p.setPen(QPen(col, pen_width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    p.restore()


def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(c1.red() + (c2.red() - c1.red()) * t),
        int(c1.green() + (c2.green() - c1.green()) * t),
        int(c1.blue() + (c2.blue() - c1.blue()) * t),
        int(c1.alpha() + (c2.alpha() - c1.alpha()) * t),
    )


class AnimatedScrollBar(QScrollBar):
    """极简自绘胶囊滚动条（60fps 悬停/滚动展宽，防圆角容器边缘裁切）"""

    def __init__(self, orientation=Qt.Vertical, parent=None):
        super().__init__(orientation, parent)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setStyleSheet('QScrollBar { background: transparent; border: none; }')
        if orientation == Qt.Vertical:
            self.setFixedWidth(10)
        else:
            self.setFixedHeight(10)

        self._hovered = False
        self._hover_p = 0.0
        self._active_p = 0.0

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(150)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._active_anim = QPropertyAnimation(self, b'activeProgress', self)
        self._active_anim.setDuration(160)
        self._active_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._idle_timer = QTimer(self)
        self._idle_timer.setSingleShot(True)
        self._idle_timer.setInterval(850)
        self._idle_timer.timeout.connect(self._on_idle_timeout)

        self.valueChanged.connect(self._on_activity)
        self.sliderMoved.connect(self._on_activity)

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

    def _animate_hover(self, target: float):
        profile = current_motion_profile()
        self._hover_anim.stop()
        self._hover_anim.setDuration(profile.hover_ms if target > 0.5 else profile.return_ms)
        self._hover_anim.setEasingCurve(make_ease_out())
        self._hover_anim.setStartValue(self._hover_p)
        self._hover_anim.setEndValue(target)
        self._hover_anim.start()

    def _animate_active(self, target: float, dur: int):
        self._active_anim.stop()
        self._active_anim.setDuration(dur)
        self._active_anim.setEasingCurve(make_ease_out())
        self._active_anim.setStartValue(self._active_p)
        self._active_anim.setEndValue(target)
        self._active_anim.start()

    def _on_activity(self, *_args):
        if not _qt_is_valid(self):
            return
        if self._active_p < 0.99:
            self._animate_active(1.0, 110)
        self._idle_timer.start()
        self.update()

    def _on_idle_timeout(self):
        if not _qt_is_valid(self):
            return
        if not self._hovered and not self.isSliderDown():
            self._animate_active(0.0, 260)

    def enterEvent(self, event):
        self._hovered = True
        self._animate_hover(1.0)
        self._on_activity()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._animate_hover(0.0)
        if not self.isSliderDown():
            self._idle_timer.start()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        self._on_activity()
        self.update()

    def mouseReleaseEvent(self, event):
        super().mouseReleaseEvent(event)
        if not self._hovered:
            self._idle_timer.start()
        self.update()

    def sliderChange(self, change):
        super().sliderChange(change)
        self.update()

    def paintEvent(self, event):
        span = self.maximum() - self.minimum()
        if span <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        w, h = float(self.width()), float(self.height())
        pad = 6.0
        page = max(1, self.pageStep())
        ratio = max(0.0, min(1.0, (self.sliderPosition() - self.minimum()) / float(span)))

        idle_thick = 3.5
        active_thick = 4.8
        hover_thick = 6.0
        act_or_hov = max(self._active_p, self._hover_p)
        t_base = idle_thick + (active_thick - idle_thick) * act_or_hov
        hover_or_drag = 1.0 if self.isSliderDown() else self._hover_p
        thick = t_base + (hover_thick - t_base) * hover_or_drag

        c_idle = QColor(29, 29, 31, 56)
        c_active = QColor(29, 29, 31, 108)
        c_hover = QColor(29, 29, 31, 142)
        c_drag = QColor(255, 149, 0, 215)
        col = _lerp_color(c_idle, c_active, self._active_p)
        col = _lerp_color(col, c_hover, self._hover_p)
        if self.isSliderDown():
            col = c_drag

        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(col))

        if self.orientation() == Qt.Vertical:
            track_len = max(1.0, h - 2.0 * pad)
            thumb_len = min(track_len, max(28.0, track_len * page / float(span + page)))
            travel = max(0.0, track_len - thumb_len)
            y = pad + travel * ratio
            x = max(0.5, w - thick - 2.0)
            rect = QRectF(x, y, thick, thumb_len)
        else:
            track_len = max(1.0, w - 2.0 * pad)
            thumb_len = min(track_len, max(28.0, track_len * page / float(span + page)))
            travel = max(0.0, track_len - thumb_len)
            x = pad + travel * ratio
            y = max(0.5, h - thick - 2.0)
            rect = QRectF(x, y, thumb_len, thick)

        r = thick / 2.0
        p.drawRoundedRect(rect, r, r)
        p.end()


class SmoothScrollController(QObject):
    """60fps 指数阻尼平滑滚轮控制器（兼容 QScrollArea / QTableWidget / QListWidget）"""

    def __init__(self, scroll_area: QAbstractScrollArea):
        super().__init__(scroll_area)
        self._area = scroll_area
        if isinstance(scroll_area, QAbstractItemView):
            scroll_area.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self._vbar: QScrollBar = scroll_area.verticalScrollBar()
        self._target_val = float(self._vbar.value()) if self._vbar is not None else 0.0
        self._current_val = self._target_val
        self._animating = False
        self._applying = False

        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._on_tick)
        self._elapsed = QElapsedTimer()

        if self._vbar is not None:
            self._vbar.sliderPressed.connect(self.stop_and_sync)
            self._vbar.valueChanged.connect(self._on_vbar_changed)
            self._vbar.rangeChanged.connect(self._on_range_changed)
            self._vbar.installEventFilter(self)

        vp = scroll_area.viewport()
        if vp is not None:
            vp.installEventFilter(self)
        scroll_area.installEventFilter(self)

    def target_value(self) -> float:
        return self._target_val

    def is_animating(self) -> bool:
        return self._animating

    def stop_and_sync(self):
        self._timer.stop()
        self._animating = False
        if self._vbar is not None and _qt_is_valid(self._vbar):
            val = float(self._vbar.value())
            self._target_val = val
            self._current_val = val

    def _on_vbar_changed(self, value: int):
        if self._applying:
            return
        self._timer.stop()
        self._animating = False
        self._target_val = float(value)
        self._current_val = float(value)

    def _on_range_changed(self, _min_v: int, _max_v: int):
        if self._vbar is None or not _qt_is_valid(self._vbar):
            return
        vmin, vmax = float(self._vbar.minimum()), float(self._vbar.maximum())
        self._target_val = max(vmin, min(vmax, self._target_val))
        self._current_val = max(vmin, min(vmax, self._current_val))
        if self._target_val == self._current_val and self._animating:
            self._timer.stop()
            self._animating = False

    def _should_yield_wheel(self, global_pos: QPoint) -> bool:
        w = QApplication.widgetAt(global_pos)
        cur = w
        while cur is not None and cur is not self._area:
            if isinstance(cur, QMenu):
                return True
            if isinstance(cur, QComboBox) and cur.view() is not None and cur.view().isVisible():
                return True
            if isinstance(cur, QAbstractScrollArea) and cur is not self._area:
                nb = cur.verticalScrollBar()
                if nb is not None and nb.maximum() > nb.minimum():
                    return True
            cur = cur.parentWidget()
        return False

    def handle_wheel_delta(self, angle_delta_y: int, pixel_delta_y: int = 0) -> bool:
        if self._vbar is None or not _qt_is_valid(self._vbar):
            return False
        vmin, vmax = self._vbar.minimum(), self._vbar.maximum()
        if vmax <= vmin:
            return False

        profile = current_motion_profile()
        if angle_delta_y != 0:
            notches = angle_delta_y / 120.0
            delta_px = -notches * profile.scroll_step_px
        elif pixel_delta_y != 0:
            delta_px = -float(pixel_delta_y)
        else:
            return False

        if not self._animating:
            cur = float(self._vbar.value())
            self._current_val = cur
            self._target_val = cur

        new_target = max(float(vmin), min(float(vmax), self._target_val + delta_px))
        if abs(new_target - self._target_val) < 0.1 and abs(new_target - self._current_val) < 0.5:
            return False

        self._target_val = new_target
        if not self._animating:
            self._animating = True
            self._elapsed.start()
            self._timer.start()
        return True

    def _apply_value(self, value: int):
        if self._vbar is None or not _qt_is_valid(self._vbar):
            return
        self._applying = True
        try:
            self._vbar.setValue(value)
        finally:
            self._applying = False

    def _on_tick(self):
        if not _qt_is_valid(self._area) or not _qt_is_valid(self._vbar):
            self._timer.stop()
            self._animating = False
            return
        if not self._area.isVisible():
            self.stop_and_sync()
            return

        vmin, vmax = float(self._vbar.minimum()), float(self._vbar.maximum())
        self._target_val = max(vmin, min(vmax, self._target_val))
        diff = self._target_val - self._current_val
        if abs(diff) < 0.5:
            self._current_val = self._target_val
            self._apply_value(int(round(self._target_val)))
            self._timer.stop()
            self._animating = False
            return

        dt = self._elapsed.restart() / 1000.0
        if dt <= 0.0 or dt > 0.05:
            dt = 1.0 / 60.0

        rate = current_motion_profile().scroll_smooth_rate
        alpha = 1.0 - math.exp(-rate * dt)
        step = diff * alpha
        if abs(step) < 0.6:
            step = math.copysign(min(abs(diff), 0.6), diff)

        self._current_val += step
        self._apply_value(int(round(self._current_val)))

    def eventFilter(self, obj, event):
        etype = event.type()
        if etype == QEvent.Wheel:
            if not _qt_is_valid(self._area) or not self._area.isEnabled():
                return False
            if event.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier | Qt.AltModifier):
                return False
            gpos = event.globalPosition().toPoint() if hasattr(event, 'globalPosition') else QPoint()
            if obj is self._area.viewport() and not gpos.isNull() and self._should_yield_wheel(gpos):
                return False
            if self.handle_wheel_delta(event.angleDelta().y(), event.pixelDelta().y()):
                event.accept()
                return True
        elif etype == QEvent.MouseButtonPress and obj is self._vbar:
            self.stop_and_sync()
        return super().eventFilter(obj, event)


def attach_smooth_scroll(scroll_area: QAbstractScrollArea) -> SmoothScrollController:
    """为 QScrollArea / QTableWidget / QListWidget 挂载平滑滚轮控制器与自绘胶囊滚动条"""
    old_bar = scroll_area.verticalScrollBar()
    if not isinstance(old_bar, AnimatedScrollBar):
        new_bar = AnimatedScrollBar(Qt.Vertical, scroll_area)
        if old_bar is not None and _qt_is_valid(old_bar):
            new_bar.setRange(old_bar.minimum(), old_bar.maximum())
            new_bar.setPageStep(old_bar.pageStep())
            new_bar.setSingleStep(old_bar.singleStep())
            new_bar.setValue(old_bar.value())
        scroll_area.setVerticalScrollBar(new_bar)
        existing = getattr(scroll_area, '_smooth_scroll_ctrl', None)
        if existing is not None and _qt_is_valid(existing):
            existing.deleteLater()
        scroll_area._smooth_scroll_ctrl = None
    old_hbar = scroll_area.horizontalScrollBar()
    if not isinstance(old_hbar, AnimatedScrollBar):
        new_hbar = AnimatedScrollBar(Qt.Horizontal, scroll_area)
        if old_hbar is not None and _qt_is_valid(old_hbar):
            new_hbar.setRange(old_hbar.minimum(), old_hbar.maximum())
            new_hbar.setPageStep(old_hbar.pageStep())
            new_hbar.setSingleStep(old_hbar.singleStep())
            new_hbar.setValue(old_hbar.value())
        scroll_area.setHorizontalScrollBar(new_hbar)
    existing = getattr(scroll_area, '_smooth_scroll_ctrl', None)
    if existing is not None and _qt_is_valid(existing):
        return existing
    ctrl = SmoothScrollController(scroll_area)
    scroll_area._smooth_scroll_ctrl = ctrl
    return ctrl


class FloatingNavIndicator(QWidget):
    """侧栏浮动选中胶囊指示器（随导航切换弹性滑行并带微拉伸果冻质感）"""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self._target_widget: QWidget = None
        self._start_rect = QRectF()
        self._end_rect = QRectF()
        self._stretch = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._on_anim_step)
        self._anim.finished.connect(self._on_anim_finished)
        self.lower()
        self.hide()
        parent.installEventFilter(self)

    def _on_anim_step(self, val):
        t = float(val)
        cur = QRectF(
            self._start_rect.x() + (self._end_rect.x() - self._start_rect.x()) * t,
            self._start_rect.y() + (self._end_rect.y() - self._start_rect.y()) * t,
            self._start_rect.width() + (self._end_rect.width() - self._start_rect.width()) * t,
            self._start_rect.height() + (self._end_rect.height() - self._start_rect.height()) * t,
        )
        tc = max(0.0, min(1.0, t))
        self._stretch = math.sin(tc * math.pi)
        self.setGeometry(cur.toAlignedRect())
        self.update()

    def _on_anim_finished(self):
        self._stretch = 0.0
        self.sync_immediate()

    def sync_immediate(self):
        if self._target_widget is None or not _qt_is_valid(self._target_widget):
            return
        geo = self._target_widget.geometry()
        if geo.width() <= 0 or geo.height() <= 0:
            return
        self._end_rect = QRectF(geo)
        self.setGeometry(geo)
        self.lower()
        if not self.isVisible():
            self.show()
        self.update()

    def move_to(self, target_widget: QWidget, animate: bool = True):
        if target_widget is None or not _qt_is_valid(target_widget):
            return
        self._target_widget = target_widget
        target_geo = target_widget.geometry()
        if target_geo.width() <= 0 or target_geo.height() <= 0:
            return

        parent = self.parentWidget()
        can_anim = (
            animate
            and parent is not None
            and parent.isVisible()
            and self.isVisible()
            and self.geometry().width() > 0
            and not is_headless_or_hidden(parent)
        )

        self._anim.stop()
        if not can_anim:
            self._stretch = 0.0
            self._end_rect = QRectF(target_geo)
            self.setGeometry(target_geo)
            self.lower()
            self.show()
            self.update()
            return

        self._start_rect = QRectF(self.geometry())
        self._end_rect = QRectF(target_geo)
        profile = current_motion_profile()
        self._anim.setDuration(profile.selection_ms)
        self._anim.setEasingCurve(make_spring_ease(0.85 if profile.uses_spring else 0.0))
        self.lower()
        self.show()
        self._anim.start()

    def eventFilter(self, obj, event):
        if obj is self.parentWidget() and event.type() in (QEvent.Resize, QEvent.Show, QEvent.LayoutRequest):
            if self._anim.state() != QVariantAnimation.Running:
                self.sync_immediate()
            elif self._target_widget is not None and _qt_is_valid(self._target_widget):
                geo = self._target_widget.geometry()
                if geo.width() > 0 and geo.height() > 0:
                    self._end_rect = QRectF(geo)
        return super().eventFilter(obj, event)

    def paintEvent(self, event):
        w, h = float(self.width()), float(self.height())
        if w <= 2 or h <= 4:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        rect = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
        p.setBrush(QBrush(tcol('#FDF8F5')))
        p.setPen(QPen(tcol('#EADAD3'), 1.0))
        p.drawRoundedRect(rect, 9.0, 9.0)

        bar_h = min(h - 10.0, 18.0 + 7.0 * self._stretch)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor('#FF9500')))
        p.drawRoundedRect(QRectF(5.0, (h - bar_h) / 2.0, 3.0, bar_h), 1.5, 1.5)
        p.end()


class FloatingTabBarIndicator(QWidget):
    """QTabWidget 标签栏底部浮动狐橙滑条（带滞后弹性滑动）"""

    def __init__(self, tab_widget: QTabWidget):
        bar = tab_widget.tabBar()
        super().__init__(bar)
        self._tabs = tab_widget
        self._bar = bar
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)

        self._start_x = 0.0
        self._start_w = 0.0
        self._end_x = 0.0
        self._end_w = 0.0
        self._cur_x = 0.0
        self._cur_w = 0.0

        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.valueChanged.connect(self._on_step)
        self._anim.finished.connect(self.sync_immediate)

        bar.installEventFilter(self)
        tab_widget.currentChanged.connect(lambda idx: self.move_to_index(idx, animate=True))
        self.sync_immediate()

    def _target_span(self, idx: int):
        if idx < 0 or idx >= self._bar.count():
            return None
        r = self._bar.tabRect(idx)
        if r.width() <= 0 or r.height() <= 0:
            return None
        pad = min(10.0, max(4.0, r.width() * 0.12))
        return float(r.left() + pad), max(16.0, float(r.width() - 2.0 * pad)), int(self._bar.height())

    def _apply_span(self, x: float, w: float, bar_h: int):
        self._cur_x = x
        self._cur_w = w
        self.setGeometry(int(round(x)), max(0, bar_h - 4), max(8, int(round(w))), 3)
        self.raise_()
        if not self.isVisible():
            self.show()
        self.update()

    def _on_step(self, val):
        t = float(val)
        span = self._target_span(self._tabs.currentIndex())
        bar_h = span[2] if span is not None else self._bar.height()
        x = self._start_x + (self._end_x - self._start_x) * t
        w = self._start_w + (self._end_w - self._start_w) * t
        self._apply_span(x, w, bar_h)

    def sync_immediate(self):
        span = self._target_span(self._tabs.currentIndex())
        if span is None:
            self.hide()
            return
        tx, tw, bar_h = span
        self._end_x, self._end_w = tx, tw
        self._apply_span(tx, tw, bar_h)

    def move_to_index(self, idx: int, animate: bool = True):
        span = self._target_span(idx)
        if span is None:
            return
        tx, tw, bar_h = span
        can_anim = (
            animate
            and self._bar.isVisible()
            and self.isVisible()
            and self._cur_w > 0
            and not is_headless_or_hidden(self._bar)
        )
        self._anim.stop()
        if not can_anim:
            self._end_x, self._end_w = tx, tw
            self._apply_span(tx, tw, bar_h)
            return

        self._start_x = self._cur_x
        self._start_w = self._cur_w
        self._end_x = tx
        self._end_w = tw
        profile = current_motion_profile()
        self._anim.setDuration(profile.selection_ms)
        self._anim.setEasingCurve(make_spring_ease(0.75 if profile.uses_spring else 0.0))
        self._anim.start()

    def eventFilter(self, obj, event):
        if obj is self._bar and event.type() in (QEvent.Resize, QEvent.Show, QEvent.LayoutRequest):
            if self._anim.state() != QVariantAnimation.Running:
                self.sync_immediate()
            else:
                span = self._target_span(self._tabs.currentIndex())
                if span is not None:
                    self._end_x, self._end_w = span[0], span[1]
        return super().eventFilter(obj, event)

    def paintEvent(self, event):
        w, h = float(self.width()), float(self.height())
        if w <= 2 or h <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(QColor('#FF9500')))
        p.drawRoundedRect(QRectF(0.0, 0.0, w, h), h / 2.0, h / 2.0)
        p.end()


class CascadeEntranceController(QObject):
    """页面切换级联交错入场控制器（自动清理 QGraphicsOpacityEffect，杜绝文字模糊与悬空引用）"""

    def __init__(self, parent: QObject = None):
        super().__init__(parent)
        self._active_items = []

    def cancel(self):
        items = self._active_items[:]
        self._active_items.clear()
        for group, widget, eff in items:
            try:
                if _qt_is_valid(group):
                    group.stop()
            except Exception:
                pass
            try:
                if _qt_is_valid(widget) and widget.graphicsEffect() is eff:
                    widget.setGraphicsEffect(None)
            except Exception:
                pass

    def animate_targets(
        self,
        widgets,
        stagger_ms: int = None,
        duration_ms: int = None,
        force: bool = False,
        start_opacity: float = 0.0,
    ):
        self.cancel()
        if not widgets:
            return

        profile = current_motion_profile()
        stagger = profile.cascade_stagger_ms if stagger_ms is None else max(0, int(stagger_ms))
        dur = profile.cascade_item_ms if duration_ms is None else max(50, int(duration_ms))
        s_op = max(0.0, min(0.95, float(start_opacity)))

        valid_targets = []
        for w in widgets:
            if w is None or not _qt_is_valid(w):
                continue
            top = w.window()
            if not force:
                if top is None or not _qt_is_valid(top) or not top.isVisible():
                    continue
                if is_headless_or_hidden(top):
                    continue
                if not w.isVisibleTo(top):
                    continue
            valid_targets.append(w)
            if len(valid_targets) >= 10:
                break

        if not valid_targets:
            return

        ease = make_ease_out()
        for idx, w in enumerate(valid_targets):
            eff = QGraphicsOpacityEffect(w)
            eff.setOpacity(s_op)
            w.setGraphicsEffect(eff)

            group = QSequentialAnimationGroup(self)
            delay = idx * stagger
            if delay > 0:
                group.addAnimation(QPauseAnimation(delay, group))
            fade = QPropertyAnimation(eff, b'opacity', group)
            fade.setDuration(dur)
            fade.setStartValue(s_op)
            fade.setEndValue(1.0)
            fade.setEasingCurve(ease)
            group.addAnimation(fade)

            entry = (group, w, eff)
            self._active_items.append(entry)

            def _cleanup(target_w=w, target_eff=eff, target_entry=entry):
                if target_entry in self._active_items:
                    self._active_items.remove(target_entry)
                try:
                    if _qt_is_valid(target_w) and target_w.graphicsEffect() is target_eff:
                        target_w.setGraphicsEffect(None)
                except Exception:
                    pass

            group.finished.connect(_cleanup)
            group.start()


def _stop_widget_window_anim(widget: QWidget):
    anim = getattr(widget, '_win_motion_anim', None)
    if anim is not None:
        try:
            anim.stop()
        except Exception:
            pass
        widget._win_motion_anim = None


def animate_window_open(widget: QWidget, rise_px: int = 12, duration_ms: int = None):
    """极简扁平风格窗口平滑上浮淡入"""
    if widget is None or not _qt_is_valid(widget):
        return
    _stop_widget_window_anim(widget)
    if is_headless_or_hidden(widget):
        widget.setWindowOpacity(1.0)
        return

    profile = current_motion_profile()
    dur = (profile.tab_ms - 30) if duration_ms is None else int(duration_ms)
    dur = max(120, dur)
    end_pos = widget.pos()
    start_pos = QPoint(end_pos.x(), end_pos.y() + int(rise_px))

    widget.setWindowOpacity(0.0)
    if rise_px:
        widget.move(start_pos)

    group = QParallelAnimationGroup(widget)
    fade = QPropertyAnimation(widget, b'windowOpacity', group)
    fade.setDuration(dur)
    fade.setStartValue(0.0)
    fade.setEndValue(1.0)
    fade.setEasingCurve(make_ease_out())
    group.addAnimation(fade)

    if rise_px:
        move = QPropertyAnimation(widget, b'pos', group)
        move.setDuration(dur + 20)
        move.setStartValue(start_pos)
        move.setEndValue(end_pos)
        move.setEasingCurve(make_ease_out())
        group.addAnimation(move)

    def _done():
        if _qt_is_valid(widget):
            widget.setWindowOpacity(1.0)
            widget._win_motion_anim = None

    group.finished.connect(_done)
    widget._win_motion_anim = group
    group.start()


def animate_window_hide(widget: QWidget, drop_px: int = 10, duration_ms: int = 150, on_finished=None):
    """极简扁平风格窗口平滑下沉淡出后隐藏并复位坐标"""
    if widget is None or not _qt_is_valid(widget):
        return
    _stop_widget_window_anim(widget)
    if is_headless_or_hidden(widget) or not widget.isVisible():
        widget.hide()
        widget.setWindowOpacity(1.0)
        if callable(on_finished):
            on_finished()
        return

    start_pos = widget.pos()
    end_pos = QPoint(start_pos.x(), start_pos.y() + int(drop_px))
    dur = max(90, int(duration_ms))

    group = QParallelAnimationGroup(widget)
    fade = QPropertyAnimation(widget, b'windowOpacity', group)
    fade.setDuration(dur)
    fade.setStartValue(float(widget.windowOpacity()))
    fade.setEndValue(0.0)
    fade.setEasingCurve(make_close_ease())
    group.addAnimation(fade)

    if drop_px:
        move = QPropertyAnimation(widget, b'pos', group)
        move.setDuration(dur)
        move.setStartValue(start_pos)
        move.setEndValue(end_pos)
        move.setEasingCurve(make_close_ease())
        group.addAnimation(move)

    def _done():
        if _qt_is_valid(widget):
            widget.hide()
            widget.move(start_pos)
            widget.setWindowOpacity(1.0)
            widget._win_motion_anim = None
        if callable(on_finished):
            on_finished()

    group.finished.connect(_done)
    widget._win_motion_anim = group
    group.start()


def animate_popup_fade_in(widget: QWidget, duration_ms: int = 145):
    """弹出菜单/浮动卡柔和淡入（仅驱动 windowOpacity，绝不改动几何尺寸）"""
    if widget is None or not _qt_is_valid(widget):
        return
    prev = getattr(widget, '_popup_fade_anim', None)
    if prev is not None:
        try:
            prev.stop()
        except Exception:
            pass
        widget._popup_fade_anim = None

    if is_headless_or_hidden(widget):
        widget.setWindowOpacity(1.0)
        return

    widget.setWindowOpacity(0.0)
    anim = QPropertyAnimation(widget, b'windowOpacity', widget)
    anim.setDuration(max(80, int(duration_ms)))
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(make_ease_out())

    def _done():
        if _qt_is_valid(widget):
            widget.setWindowOpacity(1.0)
            widget._popup_fade_anim = None

    anim.finished.connect(_done)
    widget._popup_fade_anim = anim
    anim.start()


def animate_widget_fade_in(widget: QWidget, duration_ms: int = 170, force: bool = False):
    """单个子控件平滑淡入并在完成后立即清除 QGraphicsOpacityEffect"""
    if widget is None or not _qt_is_valid(widget):
        return
    prev = getattr(widget, '_widget_fade_anim', None)
    if prev is not None:
        try:
            prev.stop()
        except Exception:
            pass
        widget._widget_fade_anim = None
    prev_eff = widget.graphicsEffect()
    if prev_eff is not None:
        widget.setGraphicsEffect(None)

    if not force:
        top = widget.window()
        if top is None or not _qt_is_valid(top) or not top.isVisible() or is_headless_or_hidden(top):
            return

    eff = QGraphicsOpacityEffect(widget)
    eff.setOpacity(0.0)
    widget.setGraphicsEffect(eff)

    anim = QPropertyAnimation(eff, b'opacity', widget)
    anim.setDuration(max(80, int(duration_ms)))
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(make_ease_out())

    def _done():
        if _qt_is_valid(widget):
            if widget.graphicsEffect() is eff:
                widget.setGraphicsEffect(None)
            widget._widget_fade_anim = None

    anim.finished.connect(_done)
    widget._widget_fade_anim = anim
    anim.start()


def _build_bottom_rounded_rect_path(rect: QRectF, radius: float) -> QPainterPath:
    """构造上边直角、底部两角圆角的闭合绘制路径。"""
    path = QPainterPath()
    r = min(max(0.0, float(radius)), rect.width() / 2.0, rect.height())
    if r <= 0.0:
        path.addRect(rect)
        return path

    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    d = 2.0 * r
    path.moveTo(x, y)
    path.lineTo(x + w, y)
    path.lineTo(x + w, y + h - r)
    path.arcTo(QRectF(x + w - d, y + h - d, d, d), 0.0, -90.0)
    path.lineTo(x + r, y + h)
    path.arcTo(QRectF(x, y + h - d, d, d), -90.0, -90.0)
    path.closeSubpath()
    return path


def _resolve_stack_bottom_radius(stack: QStackedWidget) -> float:
    """探测 QStackedWidget 是否左右下三边贴合圆角主窗外框并解析底部圆角半径。"""
    if stack is None or not _qt_is_valid(stack):
        return 0.0
    sw, sh = stack.width(), stack.height()
    if sw <= 4 or sh <= 4:
        return 0.0

    cur = stack.parentWidget()
    while cur is not None and _qt_is_valid(cur):
        if hasattr(cur, 'BORDER_RADIUS') and hasattr(cur, 'SHADOW_MARGIN'):
            try:
                radius = float(getattr(cur, 'BORDER_RADIUS', 0.0) or 0.0)
                margin = int(getattr(cur, 'SHADOW_MARGIN', 0) or 0)
            except (TypeError, ValueError):
                return 0.0
            if radius <= 0.0:
                return 0.0
            tl = stack.mapTo(cur, QPoint(0, 0))
            br = stack.mapTo(cur, QPoint(sw, sh))
            if (
                abs(tl.x() - margin) <= 2
                and abs(br.x() - (cur.width() - margin)) <= 2
                and abs(br.y() - (cur.height() - margin)) <= 2
            ):
                return radius
            return 0.0
        if cur.isWindow():
            break
        cur = cur.parentWidget()
    return 0.0


class _PageTransitionOverlay(QWidget):
    """QStackedWidget 方向感知滑动交叉淡入覆盖层（自动防重复叠压并自释放）"""

    def __init__(
        self,
        parent: QWidget,
        old_pix: QPixmap,
        new_pix: QPixmap,
        direction: int = 1,
        slide_px: float = 24.0,
        use_scale: bool = True,
        bg_color: str = '#FFF4F0',
        bottom_radius: float = 0.0,
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self._old_pix = old_pix
        self._new_pix = new_pix
        self._dir = 1.0 if int(direction) >= 0 else -1.0
        self._slide_px = max(0.0, float(slide_px))
        self._use_scale = bool(use_scale)
        self._bg_color = tcol(bg_color)
        self._bottom_radius = max(0.0, float(bottom_radius))
        self._progress = 0.0
        self._anim = None

    def start(self, duration_ms: int, on_finished=None):
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()

        anim = QVariantAnimation(self)
        anim.setDuration(max(90, int(duration_ms)))
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(make_ease_out())

        def _on_val(val):
            self._progress = max(0.0, min(1.0, float(val)))
            self.update()

        def _on_done():
            if callable(on_finished):
                on_finished()

        anim.valueChanged.connect(_on_val)
        anim.finished.connect(_on_done)
        self._anim = anim
        anim.start()

    def stop_and_cleanup(self):
        if self._anim is not None:
            try:
                self._anim.stop()
            except Exception:
                pass
            self._anim = None
        if _qt_is_valid(self):
            self.hide()
            self.deleteLater()

    def paintEvent(self, event):
        w, h = float(self.width()), float(self.height())
        if w <= 1.0 or h <= 1.0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        clip_path = None
        if self._bottom_radius > 0.0 and w > 4.0 and h > 2.0:
            # 左右下各内缩 1px 避开外框描边，顶部紧贴分隔线不缩进
            inset = 1.0
            r = max(0.0, self._bottom_radius - inset)
            clip_path = _build_bottom_rounded_rect_path(
                QRectF(inset, 0.0, w - 2.0 * inset, h - inset),
                r,
            )

        # 用纯平画布底色遮挡底层已切换的目标页，防止未完成动画期间透底
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(self._bg_color))
        if clip_path is not None:
            p.drawPath(clip_path)
            p.setClipPath(clip_path)
        else:
            p.drawRect(self.rect())

        t = self._progress
        old_alpha = max(0.0, 1.0 - min(1.0, t / 0.65))
        if not self._old_pix.isNull() and old_alpha > 0.01:
            p.save()
            p.setOpacity(old_alpha)
            old_dx = -self._dir * self._slide_px * 0.42 * t
            p.translate(old_dx, 0.0)
            p.drawPixmap(0, 0, self._old_pix)
            p.restore()

        if not self._new_pix.isNull() and t > 0.01:
            p.save()
            p.setOpacity(min(1.0, t))
            new_dx = self._dir * self._slide_px * (1.0 - t)
            p.translate(new_dx, 0.0)
            if self._use_scale:
                s = 0.988 + 0.012 * t
                p.translate(w / 2.0, h / 2.0)
                p.scale(s, s)
                p.translate(-w / 2.0, -h / 2.0)
            p.drawPixmap(0, 0, self._new_pix)
            p.restore()

        p.end()


def animate_stack_page_transition(
    stack: QStackedWidget,
    target,
    direction: int = 1,
    slide_px: int = 24,
    duration_ms: int = None,
    bg_color: str = '#FFF4F0',
    bottom_radius: float = None,
):
    """QStackedWidget 方向感知滑动 + 淡入切换（兼容索引或页控件，自动跳过无头态）"""
    if stack is None or not _qt_is_valid(stack):
        return None

    if isinstance(target, int):
        target_idx = target
    elif isinstance(target, QWidget):
        target_idx = stack.indexOf(target)
    else:
        return None

    if target_idx < 0 or target_idx >= stack.count():
        return None

    prev_overlay = getattr(stack, '_page_transition_overlay', None)
    if prev_overlay is not None:
        stack._page_transition_overlay = None
        try:
            prev_overlay.stop_and_cleanup()
        except Exception:
            pass

    cur_idx = stack.currentIndex()
    if cur_idx == target_idx:
        stack.setCurrentIndex(target_idx)
        return None

    top = stack.window()
    if (
        is_headless_or_hidden(stack)
        or top is None
        or not _qt_is_valid(top)
        or not top.isVisible()
        or not stack.isVisible()
        or stack.width() <= 4
        or stack.height() <= 4
    ):
        stack.setCurrentIndex(target_idx)
        return None

    old_widget = stack.widget(cur_idx) if 0 <= cur_idx < stack.count() else None
    new_widget = stack.widget(target_idx)
    if new_widget is None:
        stack.setCurrentIndex(target_idx)
        return None

    old_pix = QPixmap()
    if old_widget is not None and _qt_is_valid(old_widget):
        old_widget.resize(stack.size())
        if old_widget.layout() is not None:
            old_widget.layout().activate()
        old_pix = old_widget.grab()

    stack.setCurrentIndex(target_idx)
    new_widget.resize(stack.size())
    if new_widget.layout() is not None:
        new_widget.layout().activate()
    new_pix = new_widget.grab()

    profile = current_motion_profile()
    dur = profile.tab_ms if duration_ms is None else max(90, int(duration_ms))
    resolved_radius = (
        _resolve_stack_bottom_radius(stack)
        if bottom_radius is None
        else max(0.0, float(bottom_radius))
    )
    overlay = _PageTransitionOverlay(
        stack,
        old_pix=old_pix,
        new_pix=new_pix,
        direction=direction,
        slide_px=float(slide_px),
        use_scale=(get_motion_level() == 'comfort'),
        bg_color=bg_color,
        bottom_radius=resolved_radius,
    )
    stack._page_transition_overlay = overlay

    def _finish():
        if getattr(stack, '_page_transition_overlay', None) is overlay:
            stack._page_transition_overlay = None
        if _qt_is_valid(overlay):
            overlay.hide()
            overlay.deleteLater()

    overlay.start(dur, on_finished=_finish)
    return overlay
