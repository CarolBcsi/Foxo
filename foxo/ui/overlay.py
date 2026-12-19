"""翻译覆盖层 - 原位底色融合、精准复用防闪烁、鼠标穿透 + 防截屏自捕获"""

from PySide6.QtCore import Qt, QRect, QRectF, Property, QPropertyAnimation, QEasingCurve, QTimer
from PySide6.QtGui import (
    QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QColor, QPen, QCursor,
)
from PySide6.QtWidgets import QWidget, QLabel

try:
    from shiboken6 import isValid as _qt_is_valid
except ImportError:
    def _qt_is_valid(obj):
        return obj is not None

from foxo.capture import make_click_through, raise_window_topmost, set_exclude_from_capture
from foxo.config import config
from foxo.ui.widgets import ui_font, ui_font_family
from foxo.ui.theme import tcol

LABEL_MAX_W = 1600      # 单个翻译弹层最大宽度
LABEL_MIN_W = 24        # 最小宽度（紧凑适配短词，不再硬撑宽）
QSS_H_OVERHEAD = 10     # QSS padding-left+right (4+4) + 2px 渲染余量
QSS_V_OVERHEAD = 4      # QSS padding-top+bottom (1+1) + 2px 渲染余量


_FONT_CACHE = {}
_FM_CACHE = {}
_FONT_CACHE_MAX = 128


def _overlay_font(pixel_size: int, weight=QFont.Bold) -> QFont:
    """使用像素字号 + 灰度平滑抗锯齿无网格微调构建覆盖层字体并按 (字体, 字号, 字重) 缓存"""
    px = max(9, int(pixel_size))
    if weight == QFont.DemiBold:
        weight = QFont.Bold
    w_key = int(weight.value) if hasattr(weight, 'value') else int(weight)
    fam = ui_font_family()
    key = (fam, px, w_key)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    if len(_FONT_CACHE) >= _FONT_CACHE_MAX:
        _FONT_CACHE.clear()
        _FM_CACHE.clear()
    f = QFont(fam)
    f.setPixelSize(px)
    f.setWeight(weight)
    f.setStyleStrategy(QFont.StyleStrategy.PreferAntialias | QFont.StyleStrategy.NoSubpixelAntialias)
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    _FONT_CACHE[key] = f
    return f


def _overlay_font_metrics(pixel_size: int, weight=QFont.Bold) -> QFontMetrics:
    """返回缓存的覆盖层字体度量对象，避免二分拟合与批量排版重复分配"""
    px = max(9, int(pixel_size))
    if weight == QFont.DemiBold:
        weight = QFont.Bold
    w_key = int(weight.value) if hasattr(weight, 'value') else int(weight)
    key = (ui_font_family(), px, w_key)
    cached = _FM_CACHE.get(key)
    if cached is not None:
        return cached
    fm = QFontMetrics(_overlay_font(px, weight))
    _FM_CACHE[key] = fm
    return fm


class _OverlayTextLabel(QLabel):
    """自绘抗锯齿覆盖层文本标签：避免 QGraphicsOpacityEffect 离屏缓存与 QSS 导致的模糊锯齿"""

    def __init__(self, text='', parent=None):
        super().__init__(str(text), parent)
        self._fade_opacity = 1.0
        self._bg_color = QColor(26, 34, 52, _opacity())
        self._fg_color = QColor('#ffffff')
        self._border_color = QColor(255, 255, 255, 90)
        self._show_border = False
        self._border_radius = _border_radius()
        self._is_multiline = False
        self._is_dark_bg = True
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)

    def _get_fade_opacity(self):
        return self._fade_opacity

    def _set_fade_opacity(self, val):
        self._fade_opacity = max(0.0, min(1.0, float(val)))
        self.update()

    fadeOpacity = Property(float, _get_fade_opacity, _set_fade_opacity)

    def apply_overlay_style(self, style_info=None, qss='', is_multiline=False):
        a = _opacity()
        r = _border_radius()
        adaptive = config.get('adaptive_overlay_color', True)
        show_border = config.get('overlay_show_border', False)
        if adaptive and style_info and 'bg' in style_info:
            br, bg, bb = style_info['bg']
            self._bg_color = QColor(int(br), int(bg), int(bb), a)
            self._fg_color = QColor(style_info.get('fg', '#f8fafc'))
            bdr_r, bdr_g, bdr_b = style_info.get('border', (255, 255, 255))
            self._border_color = QColor(int(bdr_r), int(bdr_g), int(bdr_b), 120)
            lum = 0.299 * float(br) + 0.587 * float(bg) + 0.114 * float(bb)
            self._is_dark_bg = lum < 145.0
        else:
            self._bg_color = QColor(26, 34, 52, a)
            self._fg_color = QColor('#ffffff')
            self._border_color = QColor(255, 255, 255, 90)
            self._is_dark_bg = True
        self._show_border = bool(show_border)
        self._border_radius = int(r)
        self._is_multiline = bool(is_multiline)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(
            QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform,
            True,
        )
        p.setOpacity(self._fade_opacity)

        rect = QRectF(self.rect())
        if self._show_border:
            rect = rect.adjusted(0.5, 0.5, -0.5, -0.5)
        r = min(float(self._border_radius), rect.width() / 2.0, rect.height() / 2.0)
        path = QPainterPath()
        path.addRoundedRect(rect, max(0.0, r), max(0.0, r))
        p.fillPath(path, self._bg_color)
        if self._show_border:
            p.setPen(QPen(self._border_color, 1.0))
            p.drawPath(path)

        text_rect = QRectF(self.rect()).adjusted(4.0, 1.0, -4.0, -1.0)
        p.setFont(self.font())
        flags = int(self.alignment()) | (
            Qt.TextFlag.TextWordWrap if self._is_multiline else Qt.TextFlag.TextDontClip
        )
        txt = self.text()
        if self._is_dark_bg:
            p.setPen(QColor(0, 0, 0, 70))
            p.drawText(text_rect.translated(0.0, 1.0), flags, txt)
        p.setPen(self._fg_color)
        p.drawText(text_rect, flags, txt)
        p.end()


def screen_physical_rect(screen):
    """返回 QScreen 在 Win32 虚拟桌面上的物理像素矩形 (x, y, w, h)"""
    geo = screen.geometry()
    dpr = float(screen.devicePixelRatio() or 1.0)
    return (
        int(geo.x()),
        int(geo.y()),
        max(1, int(round(geo.width() * dpr))),
        max(1, int(round(geo.height() * dpr))),
    )


def find_screen_for_physical_rect(px, py, pw, ph, screens=None):
    """按中心点或最大交集面积查找物理矩形所在的 QScreen"""
    if screens is None:
        screens = QGuiApplication.screens()
    if not screens:
        return QGuiApplication.primaryScreen()

    cx = px + pw / 2.0
    cy = py + ph / 2.0
    for s in screens:
        sx, sy, sw, sh = screen_physical_rect(s)
        if sx <= cx < sx + sw and sy <= cy < sy + sh:
            return s

    best_screen = None
    best_area = -1
    rx2, ry2 = px + pw, py + ph
    for s in screens:
        sx, sy, sw, sh = screen_physical_rect(s)
        ix = max(0, min(rx2, sx + sw) - max(px, sx))
        iy = max(0, min(ry2, sy + sh) - max(py, sy))
        area = ix * iy
        if area > best_area:
            best_area = area
            best_screen = s
    return best_screen or QGuiApplication.primaryScreen()


def physical_rect_to_qt_rect(px, py, pw, ph, screen=None):
    """将 Win32 物理像素矩形换算为 Qt 逻辑像素 QRect（支持高 DPI 与多显示器）"""
    target_screen = screen or find_screen_for_physical_rect(px, py, pw, ph)
    if target_screen is None:
        return QRect(int(px), int(py), max(1, int(pw)), max(1, int(ph))), None, 1.0

    sg = target_screen.geometry()
    dpr = float(target_screen.devicePixelRatio() or 1.0)
    qx = sg.x() + int(round((px - sg.x()) / dpr))
    qy = sg.y() + int(round((py - sg.y()) / dpr))
    qw = max(1, int(round(pw / dpr)))
    qh = max(1, int(round(ph / dpr)))
    return QRect(qx, qy, qw, qh), target_screen, dpr


def qt_rect_to_physical_rect(qx, qy, qw, qh, screen=None):
    """将 Qt 逻辑像素矩形换算为 Win32 物理像素矩形 (px, py, pw, ph)"""
    target_screen = screen or QGuiApplication.primaryScreen()
    if target_screen is None:
        return (int(qx), int(qy), max(1, int(qw)), max(1, int(qh)))

    sg = target_screen.geometry()
    dpr = float(target_screen.devicePixelRatio() or 1.0)
    px = sg.x() + int(round((qx - sg.x()) * dpr))
    py = sg.y() + int(round((qy - sg.y()) * dpr))
    pw = max(1, int(round(qw * dpr)))
    ph = max(1, int(round(qh * dpr)))
    return (px, py, pw, ph)


def _pad_x():
    return int(config.get('overlay_pad_x', 8))


def _pad_y():
    return int(config.get('overlay_pad_y', 4))


def _label_gap():
    return int(config.get('overlay_min_gap', 2))


def _pos_tolerance():
    return int(config.get('overlay_pos_tolerance', 30))


def _border_radius():
    return int(config.get('overlay_border_radius', 4))


def _opacity():
    """返回背景不透明度 alpha (0-255)"""
    v = int(config.get('overlay_opacity', 92))
    return max(30, min(255, int(255 * v / 100)))


def _make_label_stylesheet(style_info=None):
    """根据原位采样色与当前 config 生成 QLabel 样式"""
    a = _opacity()
    r = _border_radius()
    adaptive = config.get('adaptive_overlay_color', True)
    show_border = config.get('overlay_show_border', False)

    if adaptive and style_info and 'bg' in style_info:
        br, bg, bb = style_info['bg']
        fg = style_info.get('fg', '#f8fafc')
        if show_border:
            bdr_r, bdr_g, bdr_b = style_info.get('border', (255, 255, 255))
            border_css = f'1px solid rgba({bdr_r}, {bdr_g}, {bdr_b}, 120)'
        else:
            border_css = 'none'
        return f'''
            QLabel {{
                color: {fg};
                background-color: rgba({br}, {bg}, {bb}, {a});
                padding: 1px 4px;
                border-radius: {r}px;
                border: {border_css};
            }}
        '''

    border_css = '1px solid rgba(255, 255, 255, 90)' if show_border else 'none'
    return f'''
        QLabel {{
            color: #ffffff;
            background-color: rgba(26, 34, 52, {a});
            padding: 1px 4px;
            border-radius: {r}px;
            border: {border_css};
        }}
    '''


class TranslationOverlay(QWidget):
    def __init__(self):
        super().__init__()
        self.labels = []
        self._old_labels = []
        self._visible = False
        self._stale_labels = {}    # id(label) -> label, 待确认是否复用
        self._phys_rect = None     # (px, py, pw, ph) 覆盖层对应的物理像素矩形
        self._dpr = 1.0

        flags = (
            Qt.WindowStaysOnTopHint
            | Qt.FramelessWindowHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.hide()

    def set_geometry(self, x, y, w, h):
        """按 Win32 物理像素设置覆盖层位置与尺寸，自动换算为 Qt 逻辑坐标"""
        phys = (int(x), int(y), max(1, int(w)), max(1, int(h)))
        qt_rect, target_screen, dpr = physical_rect_to_qt_rect(*phys)
        self._phys_rect = phys
        self._dpr = dpr
        screen_changed = False
        if target_screen is not None:
            win_handle = self.windowHandle()
            if win_handle is not None and win_handle.screen() != target_screen:
                # 跨不同缩放比显示器迁移前先同步目标屏幕，避免 Qt 沿用旧 DPR
                win_handle.setScreen(target_screen)
                screen_changed = True
        if screen_changed or self.geometry() != qt_rect:
            self.setGeometry(qt_rect)

    def set_fullscreen(self):
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        px, py, pw, ph = screen_physical_rect(screen)
        self.set_geometry(px, py, pw, ph)

    def sync_capture_affinity(self):
        """根据「允许录屏（演示模式）」配置立即同步覆盖层的防截屏属性"""
        if self.testAttribute(Qt.WA_DontShowOnScreen):
            return
        if not (self.testAttribute(Qt.WA_WState_Created) or self.isVisible()):
            return
        exclude = not bool(config.get('allow_screen_recording', False))
        set_exclude_from_capture(self, exclude)

    def begin_batch(self, count):
        """新批次开始：若为空批次立即清屏；否则合并未清理旧标签与当前标签，杜绝游离僵尸子控件"""
        if count is not None and int(count) <= 0:
            self.clear_labels()
            return
        merged = {}
        for lid, lbl in self._stale_labels.items():
            if lbl is not None:
                merged[lid] = lbl
        for lbl in self.labels:
            if lbl is not None:
                merged[id(lbl)] = lbl
        self._stale_labels = merged
        self._old_labels = list(merged.values())
        self.labels = []

    def _dispose_label(self, lbl):
        """销毁标签前先隐藏并停止淡入动画，避免动画回调命中已销毁 C++ 对象或残留一帧"""
        if lbl is None:
            return
        try:
            anim = getattr(lbl, '_fade_anim', None)
            if anim is not None:
                try:
                    anim.stop()
                except Exception:
                    pass
                lbl._fade_anim = None
            if _qt_is_valid(lbl):
                lbl.hide()
                lbl.setParent(None)
                lbl.deleteLater()
        except Exception:
            pass

    def prune_stale(self, keep_boxes=None):
        """在发起网络翻译前清除已消失旧标签，若传入 keep_boxes 则暂留原地待刷新的字幕"""
        if not self._stale_labels:
            return
        was_enabled = self.updatesEnabled()
        self.setUpdatesEnabled(False)
        try:
            if not keep_boxes:
                for lbl in self._stale_labels.values():
                    self._dispose_label(lbl)
                self._stale_labels = {}
                self._old_labels = []
                if not self.labels and self._visible:
                    self.hide()
                    self._visible = False
                return

            keep_rects = []
            for box in keep_boxes:
                if not box:
                    continue
                kx, ky, kw, kh = self._physical_box_to_local_rect(box)
                keep_rects.append(QRect(kx, ky, kw, kh).adjusted(-16, -10, 16, 10))

            to_remove = [
                lid for lid, lbl in self._stale_labels.items()
                if not any(lbl.geometry().intersects(kr) for kr in keep_rects)
            ]
            for lid in to_remove:
                self._dispose_label(self._stale_labels.pop(lid))
            self._old_labels = list(self._stale_labels.values())
            if not self.labels and not self._stale_labels and self._visible:
                self.hide()
                self._visible = False
        finally:
            self.setUpdatesEnabled(was_enabled)

    def clear_labels(self):
        """立即清空所有译文与任何游离残余子标签并隐藏覆盖层"""
        was_enabled = self.updatesEnabled()
        self.setUpdatesEnabled(False)
        try:
            seen = set()
            for lbl in list(self.labels) + list(self._stale_labels.values()):
                if lbl is not None and id(lbl) not in seen:
                    seen.add(id(lbl))
                    self._dispose_label(lbl)
            for child in self.findChildren(_OverlayTextLabel):
                if id(child) not in seen:
                    seen.add(id(child))
                    self._dispose_label(child)
            self.labels = []
            self._old_labels = []
            self._stale_labels = {}
            if self._visible or self.isVisible():
                self.hide()
                self._visible = False
        finally:
            self.setUpdatesEnabled(was_enabled)

    def finish_batch(self):
        """所有新结果到达后，清理未被复用的旧标签"""
        if not self._stale_labels and not self._old_labels and (self.labels or not self._visible):
            return
        was_enabled = self.updatesEnabled()
        self.setUpdatesEnabled(False)
        try:
            for lbl in self._stale_labels.values():
                self._dispose_label(lbl)
            self._stale_labels = {}
            self._old_labels = []
            if not self.labels and self._visible:
                self.hide()
                self._visible = False
        finally:
            self.setUpdatesEnabled(was_enabled)

    def _find_matching_label(self, translated, target_x, target_y, target_w=0):
        """查找可复用的旧标签：优先原位近邻匹配，其次同列滚动/位移跟随匹配（避免销毁重建闪烁）"""
        tol = _pos_tolerance()
        best_near = (None, None, float('inf'))
        best_moved = (None, None, float('inf'))

        max_dx_scroll = max(tol * 3, 120)
        max_dy_scroll = max(int(self.height() * 0.85), 600)
        target_cx = target_x + (target_w / 2.0 if target_w > 0 else 0.0)

        for lid, lbl in self._stale_labels.items():
            if lbl.text() != translated:
                continue
            geo = lbl.geometry()
            dx_left = abs(geo.x() - target_x)
            dx = min(dx_left, abs(geo.center().x() - target_cx)) if target_w > 0 else dx_left
            dy = abs(geo.y() - target_y)
            if dx <= tol and dy <= tol:
                score = dx + dy
                if score < best_near[2]:
                    best_near = (lid, lbl, score)
            elif dx <= max_dx_scroll and dy <= max_dy_scroll:
                # 优先同列垂直滚动匹配，避免不同列同名按钮交叉错配
                score = dx * 2 + dy
                if score < best_moved[2]:
                    best_moved = (lid, lbl, score)

        if best_near[1] is not None:
            return best_near[0], best_near[1]
        if best_moved[1] is not None:
            return best_moved[0], best_moved[1]
        return None, None

    def _find_inplace_label(self, target_x, target_y, target_w, target_h):
        """查找同一原地槽位的旧标签（用于译文微调或打字机字幕更新，避免销毁重建与从 0 淡入闪烁）"""
        best_lid = None
        best_lbl = None
        best_score = float('inf')
        target_cx = target_x + target_w / 2.0
        tx1, tx2 = float(target_x), float(target_x + target_w)
        for lid, lbl in self._stale_labels.items():
            geo = lbl.geometry()
            dy = abs(geo.y() - target_y)
            dh = abs(geo.height() - target_h)
            if dy > 10 or dh > 12:
                continue
            gx1, gx2 = float(geo.x()), float(geo.x() + geo.width())
            ov_x = max(0.0, min(tx2, gx2) - max(tx1, gx1))
            overlap_ratio = ov_x / max(1.0, min(float(target_w), float(geo.width())))
            dcx = abs(geo.center().x() - target_cx)
            if overlap_ratio < 0.50 and dcx > 28.0:
                continue
            score = dy + dcx * 0.25 + dh
            if score < best_score:
                best_score = score
                best_lid = lid
                best_lbl = lbl
        return best_lid, best_lbl

    def _overlaps_existing(self, rect):
        gap = _label_gap()
        for lbl in self.labels:
            existing = lbl.geometry()
            expanded = existing.adjusted(-gap, -gap, gap, gap)
            inter = rect.intersected(expanded)
            if inter.width() > 4 and inter.height() > 3:
                return True
        return False

    def _find_non_overlapping_pos(self, x, y, w, h):
        screen_h = self.height()
        screen_w = self.width()

        max_dy = min(24, max(8, h))
        limit_y = max_dy if screen_h <= 0 else min(max_dy, max(0, screen_h - y - h))
        for offset in range(2, limit_y + 1, 2):
            test_rect = QRect(x, y + offset, w, h)
            if not self._overlaps_existing(test_rect):
                return x, y + offset

        max_dx = min(24, max(8, w // 3))
        for offset in range(2, max_dx + 1, 2):
            if screen_w <= 0 or x + offset + w <= screen_w - 4:
                test_rect = QRect(x + offset, y, w, h)
                if not self._overlaps_existing(test_rect):
                    return x + offset, y
            if x - offset >= 4:
                test_rect = QRect(x - offset, y, w, h)
                if not self._overlaps_existing(test_rect):
                    return x - offset, y

        return x, y

    def _physical_x_to_local_x(self, px):
        """将全局物理像素 X 坐标转换为当前覆盖层内的 Qt 逻辑坐标"""
        if self._phys_rect is not None:
            phys_ox, _oy, phys_w, _oh = self._phys_rect
            if self.width() > 0 and phys_w > 0:
                scale_x = self.width() / float(phys_w)
            else:
                scale_x = 1.0 / float(self._dpr or self.devicePixelRatioF() or 1.0)
        else:
            geo = self.geometry()
            phys_ox = geo.x()
            scale_x = 1.0 / float(self.devicePixelRatioF() or 1.0)
        return (px - phys_ox) * scale_x

    def _local_y_scale(self):
        """返回覆盖层物理像素到 Qt 逻辑像素的纵向缩放比"""
        if self._phys_rect is not None:
            _ox, _oy, _pw, phys_h = self._phys_rect
            if self.height() > 0 and phys_h > 0:
                return self.height() / float(phys_h)
            return 1.0 / float(self._dpr or self.devicePixelRatioF() or 1.0)
        return 1.0 / float(self.devicePixelRatioF() or 1.0)

    def _compute_label_geometry(self, translated, bbox_w, bbox_h, x, y, style_info=None, check_overlap=True):
        """根据原文单行高度、行数与框体尺寸，自适应拟合紧贴原 UI 的像素字号与紧凑宽高"""
        text = str(translated)
        match_original = config.get('match_original_font', True)
        font_scale = max(0.4, int(config.get('font_scale', 80)) / 100.0)
        pad_x = _pad_x()
        pad_y = _pad_y()
        info = style_info or {}

        line_count = int(info.get('line_count') or 1)
        is_multiline_block = (line_count >= 2) or ('\n' in text) or (bbox_h > 44 and len(text) > 14)

        raw_line_h = info.get('line_h')
        if raw_line_h is not None and float(raw_line_h) > 0:
            orig_line_h = max(8.0, float(raw_line_h) * self._local_y_scale())
        elif is_multiline_block:
            est_lines = max(2, line_count if line_count >= 2 else int(round(bbox_h / 20.0)))
            orig_line_h = max(10.0, min(28.0, bbox_h / float(est_lines)))
        else:
            orig_line_h = max(10.0, min(float(bbox_h), 32.0))

        scale_ratio = font_scale / 0.80
        if match_original:
            base_px = max(10, min(34, int(round(orig_line_h * 0.80 * scale_ratio))))
        else:
            base_px = max(10, min(34, int(round(orig_line_h * font_scale))))

        # 紧凑动态内边距：随原文行高收敛，避免小按钮贴出大块遮挡框
        eff_pad_x = min(pad_x, max(2, int(round(orig_line_h * 0.14))))
        eff_pad_y = min(pad_y, max(0, int(round(orig_line_h * 0.06))))

        align = info.get('align')
        if align not in ('left', 'center', 'right'):
            align = 'left' if is_multiline_block else 'center'
        if align == 'center':
            qt_align = Qt.AlignCenter
        elif align == 'right':
            qt_align = Qt.AlignRight | Qt.AlignVCenter
        else:
            qt_align = Qt.AlignLeft | Qt.AlignVCenter

        font_size = base_px
        wrap_forced_w = None
        if not is_multiline_block:
            cover_w = bbox_w + eff_pad_x * 2
            min_px = max(9, int(round(base_px * 0.58)))
            fm = _overlay_font_metrics(font_size, QFont.Bold)
            text_w = fm.horizontalAdvance(text)
            if text_w + QSS_H_OVERHEAD > cover_w and font_size > min_px:
                est_px = max(
                    min_px,
                    min(font_size - 1, int(font_size * max(1, cover_w - QSS_H_OVERHEAD) / max(1, text_w))),
                )
                lo, hi = min_px, font_size - 1
                best_px, best_w = min_px, None
                while lo <= hi:
                    mid = est_px if (est_px is not None and lo <= est_px <= hi) else (lo + hi) // 2
                    est_px = None
                    w_mid = _overlay_font_metrics(mid, QFont.Bold).horizontalAdvance(text)
                    if w_mid + QSS_H_OVERHEAD <= cover_w:
                        best_px, best_w = mid, w_mid
                        lo = mid + 1
                    else:
                        hi = mid - 1
                font_size = best_px
                text_w = (
                    best_w
                    if best_w is not None
                    else _overlay_font_metrics(font_size, QFont.Bold).horizontalAdvance(text)
                )
            if (text_w + QSS_H_OVERHEAD > cover_w * 1.28
                    and len(text) > 8
                    and bbox_w >= 44):
                is_multiline_block = True
                wrap_forced_w = min(LABEL_MAX_W, max(cover_w, int(round(cover_w * 1.15))))
            else:
                tight_line_h = int(round(font_size * 1.12)) + QSS_V_OVERHEAD
                final_w = min(LABEL_MAX_W, max(cover_w, text_w + QSS_H_OVERHEAD, LABEL_MIN_W))
                final_h = max(bbox_h + eff_pad_y * 2, tight_line_h)

        if is_multiline_block:
            cover_w = bbox_w + eff_pad_x * 2
            cover_h = bbox_h + eff_pad_y * 2
            min_wrap_w = max(LABEL_MIN_W, int(round(base_px * 2.4)) + QSS_H_OVERHEAD)
            target_w = wrap_forced_w if wrap_forced_w is not None else min(LABEL_MAX_W, max(cover_w, min_wrap_w))
            wrap_flags = Qt.TextFlag.TextWordWrap | (qt_align & Qt.AlignHorizontal_Mask)

            def _measure_multiline(px_val, box_w_val):
                fm_cur = _overlay_font_metrics(px_val, QFont.Bold)
                avail_w = max(box_w_val - QSS_H_OVERHEAD, 16)
                rect = fm_cur.boundingRect(QRect(0, 0, avail_w, 999999), wrap_flags, text)
                return rect.height() + QSS_V_OVERHEAD, rect.width() + QSS_H_OVERHEAD

            req_h, _req_w = _measure_multiline(font_size, target_w)
            if req_h > cover_h + 4 and font_size > 9:
                lo, hi = 9, font_size - 1
                best_px, best_h = 9, None
                while lo <= hi:
                    mid = (lo + hi) // 2
                    h_mid, _ = _measure_multiline(mid, target_w)
                    if h_mid <= cover_h + 4:
                        best_px, best_h = mid, h_mid
                        lo = mid + 1
                    else:
                        hi = mid - 1
                font_size = best_px
                req_h = best_h if best_h is not None else _measure_multiline(font_size, target_w)[0]

            if req_h > cover_h + 4 and wrap_forced_w is None:
                max_extra_w = min(48, max(12, int(round(bbox_w * 0.25))))
                expanded_w = min(LABEL_MAX_W, target_w + max_extra_w)
                if expanded_w > target_w:
                    exp_h, exp_w = _measure_multiline(font_size, expanded_w)
                    if exp_h < req_h:
                        target_w = min(expanded_w, max(cover_w, exp_w))
                        req_h, _req_w = _measure_multiline(font_size, target_w)

            final_w = min(LABEL_MAX_W, target_w)
            final_h = max(cover_h, req_h)
            # 强制折行后即使字体较矮，也应满足 add_result 的多行绘制阈值。
            if wrap_forced_w is not None:
                final_h = max(final_h, bbox_h + 10, int(round(font_size * 1.9)))

        # 按推理对齐方式计算横向坐标：居中按中心线（支持共享锚点），右对齐按右边线，左对齐按左边线
        if align == 'center':
            anchor_cx = info.get('anchor_cx')
            if anchor_cx is not None:
                local_cx = self._physical_x_to_local_x(float(anchor_cx))
            else:
                local_cx = x + bbox_w / 2.0
            draw_x = max(2, int(round(local_cx - final_w / 2.0)))
        elif align == 'right':
            draw_x = max(2, int(round(x + bbox_w + eff_pad_x // 2 - final_w)))
        else:
            draw_x = max(2, x - eff_pad_x // 2)

        if is_multiline_block:
            draw_y = max(2, y + (bbox_h - final_h) // 2 if final_h <= bbox_h + 8 else y - eff_pad_y // 2)
        else:
            draw_y = max(2, y + (bbox_h - final_h) // 2)

        screen_w = self.width()
        if screen_w > 0 and draw_x + final_w > screen_w - 4:
            new_x = max(4, screen_w - final_w - 4)
            if new_x + final_w <= screen_w - 4:
                draw_x = new_x
            else:
                final_w = max(LABEL_MIN_W, screen_w - draw_x - 4)

        screen_h = self.height()
        if screen_h > 0 and draw_y + final_h > screen_h - 4:
            final_h = max(20, screen_h - draw_y - 4)

        if check_overlap:
            test_rect = QRect(draw_x, draw_y, final_w, final_h)
            if self._overlaps_existing(test_rect):
                draw_x, draw_y = self._find_non_overlapping_pos(draw_x, draw_y, final_w, final_h)

        return draw_x, draw_y, final_w, final_h, font_size, qt_align

    def _physical_box_to_local_rect(self, box):
        """将全局物理像素四点框转换为当前覆盖层内的 Qt 逻辑坐标 (x, y, w, h)"""
        if self._phys_rect is not None:
            phys_ox, phys_oy, phys_w, phys_h = self._phys_rect
            if self.width() > 0 and self.height() > 0 and phys_w > 0 and phys_h > 0:
                scale_x = self.width() / float(phys_w)
                scale_y = self.height() / float(phys_h)
            else:
                inv_dpr = 1.0 / float(self._dpr or self.devicePixelRatioF() or 1.0)
                scale_x = inv_dpr
                scale_y = inv_dpr
        else:
            inv_dpr = 1.0 / float(self.devicePixelRatioF() or 1.0)
            geo = self.geometry()
            phys_ox = geo.x()
            phys_oy = geo.y()
            scale_x = inv_dpr
            scale_y = inv_dpr

        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        x = int(round((min(xs) - phys_ox) * scale_x))
        y = int(round((min(ys) - phys_oy) * scale_y))
        bbox_w = max(1, int(round((max(xs) - min(xs)) * scale_x)))
        bbox_h = max(1, int(round((max(ys) - min(ys)) * scale_y)))
        return x, y, bbox_w, bbox_h

    def add_result(self, box, translated, style_info=None):
        if not translated:
            return

        x, y, bbox_w, bbox_h = self._physical_box_to_local_rect(box)

        ideal_x, ideal_y, final_w, final_h, font_size, qt_align = self._compute_label_geometry(
            translated, bbox_w, bbox_h, x, y, style_info=style_info, check_overlap=False
        )
        qss = ''
        new_bg = style_info.get('bg') if style_info else None
        new_fg = style_info.get('fg') if style_info else None

        line_count = int((style_info or {}).get('line_count') or 1)
        is_multiline = (
            (line_count >= 2)
            or ('\n' in str(translated))
            or (bbox_h > 44 and len(str(translated)) > 14)
            or (final_h >= max(bbox_h + 10, int(round(font_size * 1.9))))
        )

        def _apply_existing_label_attrs(lbl, is_text_changed=False):
            if is_text_changed:
                lbl.setText(str(translated))
            old_font = lbl.font()
            old_px = old_font.pixelSize() if old_font.pixelSize() > 0 else old_font.pointSize()
            if abs(old_px - font_size) > 2:
                lbl.setFont(_overlay_font(font_size, QFont.Bold))
            old_geo = lbl.geometry()
            in_place = abs(old_geo.x() - ideal_x) <= 18 and abs(old_geo.y() - ideal_y) <= 18
            old_bg = getattr(lbl, '_last_bg', None)
            old_fg = getattr(lbl, '_last_fg', None)
            bg_close = (
                in_place
                and old_bg is not None
                and new_bg is not None
                and old_fg == new_fg
                and max(abs(a - b) for a, b in zip(old_bg, new_bg)) <= 36
            )
            if not bg_close or is_text_changed or getattr(lbl, '_is_multiline', False) != is_multiline:
                if hasattr(lbl, 'apply_overlay_style'):
                    lbl.apply_overlay_style(style_info=style_info, qss=qss, is_multiline=is_multiline)
                elif lbl.styleSheet() != qss:
                    lbl.setStyleSheet(qss)
                lbl._last_bg = new_bg
                lbl._last_fg = new_fg
            if lbl.alignment() != qt_align:
                lbl.setAlignment(qt_align)

        # 1. 先按理想位置复用完全同文本旧标签（避让前锁死原位，防止批次内顺序变化触发乒乓跳动）
        matched_id, matched_lbl = self._find_matching_label(translated, ideal_x, ideal_y, target_w=final_w)
        if matched_lbl is not None:
            del self._stale_labels[matched_id]
            _apply_existing_label_attrs(matched_lbl, is_text_changed=False)
            old_geo = matched_lbl.geometry()
            old_close_no_overlap = (
                abs(old_geo.x() - ideal_x) <= 10
                and abs(old_geo.y() - ideal_y) <= 8
                and abs(old_geo.width() - final_w) <= 14
                and abs(old_geo.height() - final_h) <= 8
                and not self._overlaps_existing(old_geo)
            )
            if not old_close_no_overlap:
                test_rect = QRect(ideal_x, ideal_y, final_w, final_h)
                if self._overlaps_existing(test_rect):
                    final_x, final_y = self._find_non_overlapping_pos(ideal_x, ideal_y, final_w, final_h)
                else:
                    final_x, final_y = ideal_x, ideal_y
                pos_close = (
                    abs(old_geo.x() - final_x) <= 10
                    and abs(old_geo.y() - final_y) <= 8
                    and abs(old_geo.width() - final_w) <= 14
                    and abs(old_geo.height() - final_h) <= 8
                )
                if not pos_close:
                    new_geo = QRect(final_x, final_y, final_w, final_h)
                    if old_geo != new_geo:
                        matched_lbl.setFixedWidth(final_w)
                        matched_lbl.setGeometry(new_geo)
            self.labels.append(matched_lbl)
        else:
            test_rect = QRect(ideal_x, ideal_y, final_w, final_h)
            if self._overlaps_existing(test_rect):
                final_x, final_y = self._find_non_overlapping_pos(ideal_x, ideal_y, final_w, final_h)
            else:
                final_x, final_y = ideal_x, ideal_y
            new_geo = QRect(final_x, final_y, final_w, final_h)

            # 2. 原地槽位文本刷新（如打字机字幕扩展）直接原地改字复用，避免销毁再 0->1 淡入闪烁
            inplace_id, inplace_lbl = self._find_inplace_label(final_x, final_y, final_w, final_h)
            if inplace_lbl is not None:
                del self._stale_labels[inplace_id]
                overlap_ids = [
                    lid for lid, old_l in self._stale_labels.items()
                    if old_l.geometry().intersects(new_geo)
                ]
                for lid in overlap_ids:
                    self._dispose_label(self._stale_labels.pop(lid))
                anim = getattr(inplace_lbl, '_fade_anim', None)
                if anim is not None:
                    try:
                        anim.stop()
                    except Exception:
                        pass
                    inplace_lbl._fade_anim = None
                if hasattr(inplace_lbl, '_set_fade_opacity'):
                    inplace_lbl._set_fade_opacity(1.0)
                _apply_existing_label_attrs(inplace_lbl, is_text_changed=True)
                old_geo = inplace_lbl.geometry()
                if old_geo != new_geo:
                    inplace_lbl.setFixedWidth(final_w)
                    inplace_lbl.setGeometry(new_geo)
                inplace_lbl.show()
                self.labels.append(inplace_lbl)
            else:
                # 先清理与新译文在同一位置重叠的未复用旧标签，避免流式上屏时新旧叠字
                overlap_ids = [
                    lid for lid, old_l in self._stale_labels.items()
                    if old_l.geometry().intersects(new_geo)
                ]
                for lid in overlap_ids:
                    self._dispose_label(self._stale_labels.pop(lid))

                label = _OverlayTextLabel(str(translated), self)
                label.setFont(_overlay_font(font_size, QFont.Bold))
                label.apply_overlay_style(style_info=style_info, qss=qss, is_multiline=is_multiline)
                label._last_bg = new_bg
                label._last_fg = new_fg
                label.setAlignment(qt_align)
                label.setWordWrap(True)
                label.setFixedWidth(final_w)
                label.setGeometry(new_geo)
                self.labels.append(label)
                # 按动效档位与本地/网络模式动态调节淡入时长（性能档零动画直出，本地模式缩短至 60ms）
                anim_level = config.get('animation_level', 'comfort')
                is_local = (config.get('translation_mode', 'online') == 'local')
                fade_ms = (
                    0 if anim_level == 'performance'
                    else (60 if is_local else (90 if anim_level == 'balanced' else 130))
                )
                if fade_ms <= 0:
                    label._set_fade_opacity(1.0)
                    label.show()
                    label._fade_anim = None
                else:
                    label._set_fade_opacity(0.0)
                    label.show()
                    anim = QPropertyAnimation(label, b'fadeOpacity', label)
                    anim.setDuration(fade_ms)
                    anim.setStartValue(0.0)
                    anim.setEndValue(1.0)
                    anim.setEasingCurve(QEasingCurve.OutQuart)
                    label._fade_anim = anim
                    anim.start()

        if not self._visible:
            exclude = not bool(config.get('allow_screen_recording', False))
            make_click_through(self, exclude_from_capture=exclude)
            self.show()
            make_click_through(self, exclude_from_capture=exclude)
            self._visible = True

    def add_results_batch(self, items):
        """批量添加译文并合并窗口重绘，减少高密度瞬时命中时的重复合成"""
        if not items:
            return
        was_enabled = self.updatesEnabled()
        self.setUpdatesEnabled(False)
        try:
            for item in items:
                if not item or len(item) < 2:
                    continue
                box = item[0]
                translated = item[1]
                style_info = item[2] if len(item) >= 3 else None
                self.add_result(box, translated, style_info)
        finally:
            self.setUpdatesEnabled(was_enabled)

    def hide_overlay(self):
        self.clear_labels()


class ClipboardStatusToast(QWidget):
    """极简无焦点状态提示胶囊（仅展示剪贴板翻译状态，不展示译文预览，不抢焦点且防截屏自捕获）"""

    _DOT_COLORS = {
        'busy': QColor('#FF9500'),
        'success': QColor('#34C759'),
        'error': QColor('#FF3B30'),
        'info': QColor('#8A827C'),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowStaysOnTopHint
            | Qt.FramelessWindowHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        self._message = ''
        self._kind = 'info'
        self._font = ui_font(9.6, QFont.Medium)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)

    def current_message(self) -> str:
        return self._message

    def current_kind(self) -> str:
        return self._kind

    def show_status(self, message: str, kind: str = 'info', auto_hide_ms: int = 1800):
        """展示极简状态提示并在指定毫秒后自动隐藏（auto_hide_ms <= 0 表示保持直至下次更新）"""
        text = str(message or '').strip()
        if not text:
            self.hide()
            return
        self._message = text
        self._kind = kind if kind in self._DOT_COLORS else 'info'
        self._hide_timer.stop()

        fm = QFontMetrics(self._font)
        text_w = fm.horizontalAdvance(self._message)
        text_h = fm.height()
        # 左侧状态圆点 + 间距 + 文本 + 左右留白
        w = max(140, min(420, text_w + 48))
        h = max(36, text_h + 18)
        self.resize(w, h)
        self._position_on_screen()

        if not self.testAttribute(Qt.WA_DontShowOnScreen):
            self.show()
            make_click_through(self, exclude_from_capture=True)
            raise_window_topmost(self)
            self.raise_()
        self.update()

        if auto_hide_ms and int(auto_hide_ms) > 0:
            self._hide_timer.start(int(auto_hide_ms))

    def _position_on_screen(self):
        cursor_pos = None
        screen = None
        try:
            cursor_pos = QCursor.pos()
            screen = QGuiApplication.screenAt(cursor_pos)
        except Exception:
            cursor_pos = None
            screen = None
        if screen is None:
            screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        margin = 8
        max_x = max(avail.left() + margin, avail.right() - self.width() - margin)
        max_y = max(avail.top() + margin, avail.bottom() - self.height() - margin)
        if cursor_pos is None:
            self.move(max_x, max(avail.top() + margin, avail.bottom() - self.height() - 56))
            return

        # 优先显示在鼠标指针右下方，不遮挡指针本体；临近屏幕边缘时自动翻转到左/上方并钳位
        x = cursor_pos.x() + 16
        if x + self.width() > avail.right() - margin:
            x = cursor_pos.x() - self.width() - 14
        y = cursor_pos.y() + 18
        if y + self.height() > avail.bottom() - margin:
            y = cursor_pos.y() - self.height() - 14

        x = max(avail.left() + margin, min(max_x, x))
        y = max(avail.top() + margin, min(max_y, y))
        self.move(int(x), int(y))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        radius = min(11.0, rect.height() / 2.0)
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)

        p.fillPath(path, tcol((255, 244, 240), alpha=242))
        p.setPen(QPen(tcol('#EADAD3'), 1.0))
        p.drawPath(path)

        dot_col = tcol('#8A827C') if self._kind == 'info' else self._DOT_COLORS.get(self._kind, tcol('#8A827C'))
        p.setPen(Qt.NoPen)
        p.setBrush(dot_col)
        dot_r = 4.0
        dot_cx = rect.left() + 16.0
        dot_cy = rect.center().y()
        p.drawEllipse(QRectF(dot_cx - dot_r, dot_cy - dot_r, dot_r * 2.0, dot_r * 2.0))

        p.setFont(self._font)
        p.setPen(QColor('#1D1D1F'))
        text_rect = QRectF(rect.left() + 28.0, rect.top(), rect.width() - 40.0, rect.height())
        fm = QFontMetrics(self._font)
        elided = fm.elidedText(self._message, Qt.ElideRight, int(max(40.0, text_rect.width())))
        p.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, elided)
        p.end()

    def closeEvent(self, event):
        self._hide_timer.stop()
        super().closeEvent(event)
