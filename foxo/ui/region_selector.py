"""区域选择器"""

from PySide6.QtCore import Qt, Signal, QRectF, Property, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QColor, QPen, QPainter, QGuiApplication, QCursor, QFont, QBrush
from PySide6.QtWidgets import QWidget

from foxo.ui.overlay import qt_rect_to_physical_rect
from foxo.ui.widgets import mono_font
from foxo.ui.motion import is_headless_or_hidden


class RegionSelector(QWidget):
    region_selected = Signal(int, int, int, int)

    def __init__(self):
        super().__init__()
        flags = Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.Tool
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setCursor(Qt.CrossCursor)

        self._screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        self.setGeometry(self._screen.geometry())
        self._origin = None
        self._current = None
        self._mask_alpha = 0.0
        self._fade_anim = QPropertyAnimation(self, b'maskAlpha', self)
        self._fade_anim.setDuration(140)
        self._fade_anim.setEasingCurve(QEasingCurve.OutQuart)

    def _get_ma(self):
        return self._mask_alpha

    def _set_ma(self, v):
        self._mask_alpha = float(v)
        self.update()

    maskAlpha = Property(float, _get_ma, _set_ma)

    def showEvent(self, event):
        super().showEvent(event)
        if is_headless_or_hidden(self):
            self._mask_alpha = 100.0
            self.update()
            return
        self._fade_anim.stop()
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(100.0)
        self._fade_anim.start()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._origin = event.pos()
            self._current = event.pos()
            self.update()

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton and self._origin is not None:
            self._current = event.pos()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._origin is not None and self._current is not None:
            x1 = min(self._origin.x(), self._current.x())
            y1 = min(self._origin.y(), self._current.y())
            x2 = max(self._origin.x(), self._current.x())
            y2 = max(self._origin.y(), self._current.y())
            w, h = x2 - x1, y2 - y1
            if w > 10 and h > 10:
                gx = self.geometry().x() + x1
                gy = self.geometry().y() + y1
                px, py, pw, ph = qt_rect_to_physical_rect(gx, gy, w, h, self._screen)
                self.region_selected.emit(px, py, pw, ph)
            self.close()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.fillRect(self.rect(), QColor(0, 0, 0, int(round(self._mask_alpha))))
        if self._origin is not None and self._current is not None:
            x1 = min(self._origin.x(), self._current.x())
            y1 = min(self._origin.y(), self._current.y())
            x2 = max(self._origin.x(), self._current.x())
            y2 = max(self._origin.y(), self._current.y())
            w, h = x2 - x1, y2 - y1
            painter.setCompositionMode(QPainter.CompositionMode_Clear)
            painter.fillRect(x1, y1, w, h, QColor(0, 0, 0, 0))
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)

            # 柔和狐橙外光晕边线 + 主框线
            painter.setBrush(Qt.NoBrush)
            painter.setPen(QPen(QColor(220, 123, 69, 64), 6))
            painter.drawRect(QRectF(x1 - 1, y1 - 1, w + 2, h + 2))

            pen = QPen(QColor('#DC7B45'), 2)
            painter.setPen(pen)
            painter.drawRect(x1, y1, w, h)

            # 四角柔亮狐橙加粗定位角标
            corner_len = min(10, max(4, min(w, h) // 3))
            cpen = QPen(QColor('#E8925E'), 3, Qt.SolidLine, Qt.SquareCap, Qt.MiterJoin)
            painter.setPen(cpen)
            for cx1, cy1, cx2, cy2 in (
                (x1, y1, x1 + corner_len, y1), (x1, y1, x1, y1 + corner_len),
                (x2, y1, x2 - corner_len, y1), (x2, y1, x2, y1 + corner_len),
                (x1, y2, x1 + corner_len, y2), (x1, y2, x1, y2 - corner_len),
                (x2, y2, x2 - corner_len, y2), (x2, y2, x2, y2 - corner_len),
            ):
                painter.drawLine(cx1, cy1, cx2, cy2)

            # 实时尺寸胶囊
            if w > 24 and h > 16:
                label = f'{w} × {h}'
                font = mono_font(9.5, QFont.Bold)
                painter.setFont(font)
                fm = painter.fontMetrics()
                bw = fm.horizontalAdvance(label) + 18
                bh = 24
                bx = x1
                by = y1 - bh - 6 if y1 >= bh + 8 else y1 + 6
                pill_rect = QRectF(bx, by, bw, bh)
                painter.setPen(QPen(QColor(220, 123, 69, 180), 1))
                painter.setBrush(QBrush(QColor(15, 23, 42, 210)))
                painter.drawRoundedRect(pill_rect, 6, 6)
                painter.setPen(QPen(QColor('#FFFFFF')))
                painter.drawText(pill_rect, Qt.AlignCenter, label)
