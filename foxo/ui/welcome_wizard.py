"""首次启动引导对话框

两步流程：
  1. 选择软件界面语言（中文 / English）
  2. 选择默认翻译源

完成后写入 config['first_run_completed'] = True
「恢复默认」按钮也会复用此对话框，让用户重新走一遍设置。
"""

from PySide6.QtCore import Qt, Signal, Property, QPropertyAnimation, QRectF, QPointF, QEasingCurve
from PySide6.QtGui import QFont, QColor, QPixmap, QIcon, QBrush, QPainter, QPen
from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QStackedWidget, QFrame, QSizePolicy, QLayout
)

from foxo.config import config, save_config, PROJECT_ROOT
from foxo.i18n import tr, set_language, get_language, SUPPORTED_LANGS
from foxo.translation import PROVIDERS
from foxo.logo import load_logo_icon_tight
from foxo.ui.widgets import (
    AnimatedPrimaryButton, AnimatedSecondaryButton,
    IconGhostButton, FoxoRoundedWindowFrame, is_window_drag_target,
    ui_font,
)
from foxo.ui.theme import tcol, apply_theme_to_widget_tree
from foxo.ui.motion import (
    current_motion_profile,
    make_ease_out,
    make_return_ease,
    make_spring_ease,
    make_press_ease,
    draw_animated_checkmark,
    animate_window_open,
    animate_stack_page_transition,
    CascadeEntranceController,
)


# 翻译源元数据（从 translation.py 中提取，附加图标与简要说明）
# 注：翻译源的 name/desc 在 translation.py 中是中文，这里通过 tr() 做多语言
_PROVIDER_ORDER = ['ai', 'youdao', 'baidu', 'deepl']
_PROVIDER_DESC = {
    'ai': {
        'zh': '推荐：支持百炼 Qwen-Flash / DeepSeek-Flash / Ollama，懂游戏术语与上下文',
        'en': 'Recommended: Qwen-Flash / DeepSeek-Flash / Ollama, context & glossary aware',
    },
    'baidu': {
        'zh': '国内速度快，免费额度 1万字符/月',
        'en': 'Fast in China, 10k chars/month free',
    },
    'youdao': {
        'zh': '国内稳定，免费额度 48万字符/月',
        'en': 'Stable in China, 480k chars/month free',
    },
    'deepl': {
        'zh': '翻译质量最高，适合长文/文学',
        'en': 'Best quality, good for long text',
    },
}


class _AnimatedStepProgressBar(QWidget):
    """平滑填充步骤进度段（支持 60fps 弹性宽度推进）"""

    def __init__(self, filled: bool = False, parent=None):
        super().__init__(parent)
        self.setFixedHeight(5)
        self._filled = bool(filled)
        self._fill_p = 1.0 if filled else 0.0
        self._anim = QPropertyAnimation(self, b'fillProgress', self)
        self._anim.setDuration(240)
        self._anim.setEasingCurve(QEasingCurve.OutQuart)

    def _get_fp(self):
        return self._fill_p

    def _set_fp(self, v):
        self._fill_p = float(v)
        self.update()

    fillProgress = Property(float, _get_fp, _set_fp)

    def set_filled(self, filled: bool, animate: bool = True):
        filled = bool(filled)
        if self._filled == filled and self._anim.state() != QPropertyAnimation.Running:
            return
        self._filled = filled
        target = 1.0 if filled else 0.0
        if not animate or not self.isVisible():
            self._anim.stop()
            self._fill_p = target
            self.update()
            return
        profile = current_motion_profile()
        self._anim.stop()
        self._anim.setDuration(profile.selection_ms)
        self._anim.setEasingCurve(make_ease_out())
        self._anim.setStartValue(self._fill_p)
        self._anim.setEndValue(target)
        self._anim.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        r = h / 2.0
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(tcol('#EDE0D9')))
        p.drawRoundedRect(QRectF(0.0, 0.0, w, h), r, r)
        if self._fill_p > 0.01:
            fw = max(h, w * min(1.0, self._fill_p))
            p.setBrush(QBrush(QColor('#FF9500')))
            p.drawRoundedRect(QRectF(0.0, 0.0, fw, h), r, r)
        p.end()


class _OptionCard(QFrame):
    """可点击的选项卡片：60fps QPainter 悬停/按压/选中动效 + 图标 + 标题 + 描述"""
    clicked = Signal(object)

    def __init__(self, icon, title, desc, parent=None):
        super().__init__(parent)
        self._selected = False
        self._hover_p = 0.0
        self._select_p = 0.0
        self._press_p = 0.0

        self.setFixedHeight(80)
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName('optionCard')
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self._hover_anim = QPropertyAnimation(self, b'hoverProgress', self)
        self._hover_anim.setDuration(160)
        self._hover_anim.setEasingCurve(QEasingCurve.OutCubic)

        self._select_anim = QPropertyAnimation(self, b'selectProgress', self)
        self._select_anim.setDuration(220)
        self._select_anim.setEasingCurve(QEasingCurve.OutQuart)

        self._press_anim = QPropertyAnimation(self, b'pressProgress', self)
        self._press_anim.setDuration(105)
        self._press_anim.setEasingCurve(QEasingCurve.OutCubic)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 46, 12)
        lay.setSpacing(14)

        if icon is not None:
            icon_lbl = QLabel()
            icon_lbl.setPixmap(icon.pixmap(40, 40))
            icon_lbl.setFixedSize(40, 40)
            icon_lbl.setStyleSheet('background: transparent;')
            lay.addWidget(icon_lbl)

        txt = QVBoxLayout()
        txt.setSpacing(2)
        self.title_lbl = QLabel(title)
        self.title_lbl.setFont(ui_font(11.5, QFont.Bold))
        self.title_lbl.setStyleSheet('color: #1D1D1F; background: transparent;')
        txt.addWidget(self.title_lbl)

        self.desc_lbl = QLabel(desc)
        self.desc_lbl.setFont(ui_font(9.5, QFont.Medium))
        self.desc_lbl.setStyleSheet('color: #8A827C; background: transparent;')
        self.desc_lbl.setWordWrap(True)
        txt.addWidget(self.desc_lbl)
        lay.addLayout(txt, 1)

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
        if not animate or not self.isVisible():
            self._selected = selected
            self._select_anim.stop()
            self._select_p = 1.0 if selected else 0.0
            self.update()
            return
        if self._selected == selected and self._select_anim.state() != QPropertyAnimation.Running:
            return
        profile = current_motion_profile()
        self._selected = selected
        self._select_anim.stop()
        self._select_anim.setDuration(profile.selection_ms)
        self._select_anim.setEasingCurve(make_ease_out())
        self._select_anim.setStartValue(self._select_p)
        self._select_anim.setEndValue(1.0 if selected else 0.0)
        self._select_anim.start()

    def is_selected(self):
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
            self.clicked.emit(self)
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

    @staticmethod
    def _lerp(c1: QColor, c2: QColor, t: float) -> QColor:
        t = max(0.0, min(1.0, float(t)))
        return QColor(
            int(c1.red() + (c2.red() - c1.red()) * t),
            int(c1.green() + (c2.green() - c1.green()) * t),
            int(c1.blue() + (c2.blue() - c1.blue()) * t),
            int(c1.alpha() + (c2.alpha() - c1.alpha()) * t),
        )

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        press_p = max(0.0, self._press_p)
        scale = min(1.0, 1.0 - 0.012 * press_p)

        p.save()
        p.translate(w / 2.0, h / 2.0)
        p.scale(scale, scale)
        p.translate(-w / 2.0, -h / 2.0)

        rect = QRectF(3.0, 3.5, w - 6.0, h - 7.0)
        rest_or_hover = self._lerp(tcol('#F9ECE6'), tcol('#F3E3DC'), self._hover_p)
        bg = self._lerp(rest_or_hover, tcol('#FDF8F5'), self._select_p)
        if press_p > 0.01:
            bg = self._lerp(bg, tcol('#EDE0D9'), press_p * 0.45)

        bdr = self._lerp(self._lerp(tcol('#EADAD3'), tcol('#DECBC2'), self._hover_p), QColor('#FF9500'), self._select_p)
        p.setBrush(QBrush(bg))
        p.setPen(QPen(bdr, 1.0 + 0.25 * self._select_p))
        p.drawRoundedRect(rect, 12.0, 12.0)

        ind_p = max(self._hover_p * 0.55, self._select_p)
        if ind_p > 0.02:
            bar_h = min(24.0, (h - 16.0) * ind_p)
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(QColor(255, 149, 0, int(245 * ind_p))))
            p.drawRoundedRect(QRectF(rect.left() + 5.5, rect.center().y() - bar_h / 2.0, 3.0, bar_h), 1.5, 1.5)

        chk_cx, chk_cy = rect.right() - 22.0, rect.center().y()
        chk_r = 9.0
        if self._select_p > 0.05:
            p.setPen(QPen(self._lerp(tcol('#DECBC2'), QColor('#FF9500'), self._select_p), 1.5))
            p.setBrush(QBrush(self._lerp(tcol('#FDF8F5'), QColor('#FF9500'), self._select_p)))
            p.drawEllipse(QPointF(chk_cx, chk_cy), chk_r, chk_r)
            tick_p = (self._select_p - 0.25) / 0.75
            if tick_p > 0.02:
                draw_animated_checkmark(p, chk_cx, chk_cy, 0.95, tick_p, QColor(255, 255, 255, 255), 1.8)
        else:
            p.setPen(QPen(self._lerp(tcol('#DECBC2'), tcol('#CBB5AA'), self._hover_p), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(chk_cx, chk_cy), chk_r, chk_r)
        p.restore()
        p.end()


class WelcomeWizard(QDialog):
    """首次启动引导：语言 → 翻译源

    完成后通过 QApplication.exit(RESTART_EXIT_CODE) 触发应用重启，
    确保语言切换等配置在全新进程中生效。
    """

    # 自定义退出码：表示需要重启应用
    RESTART_EXIT_CODE = 1001

    completed = Signal()  # 用户完成引导后发出

    SHADOW_MARGIN = 16
    WIZARD_INNER_WIDTH = 620
    WIZARD_INNER_HEIGHT = 696
    WIZARD_WIDTH = WIZARD_INNER_WIDTH + SHADOW_MARGIN * 2
    WIZARD_HEIGHT = WIZARD_INNER_HEIGHT + SHADOW_MARGIN * 2

    def __init__(self, parent=None, is_reset=False):
        super().__init__(parent)
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.setWindowIcon(load_logo_icon_tight(64))
        self.setFont(ui_font(10.0, QFont.Medium))
        # 设置窗口标题，避免默认显示 "python"
        self.setWindowTitle(tr('初始化设置'))

        self._is_reset = is_reset
        self._drag_pos = None
        self._first_show_animated = False
        self._current_step = 0
        self._lang_choice = get_language()
        self._provider_choice = config.get('translation_source', 'ai')
        if self._provider_choice not in _PROVIDER_ORDER:
            self._provider_choice = 'ai'
        self._cascade = CascadeEntranceController(self)

        self._init_ui()
        self._retranslate()
        apply_theme_to_widget_tree(self)
        # 关键：在 _init_ui 完成后再设固定尺寸，确保所有子控件
        # 的 sizeHint 已计算完毕，不会覆盖固定尺寸约束
        self.setFixedSize(self.WIZARD_WIDTH, self.WIZARD_HEIGHT)
        self._center_on_screen()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(self.rect(), QBrush(QColor(0, 0, 0, 0)))
        p.end()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._first_show_animated:
            self._first_show_animated = True
            animate_window_open(self, rise_px=12)
            if hasattr(self, '_cascade') and hasattr(self, '_lang_cards'):
                self._cascade.animate_targets(list(self._lang_cards.values()), start_opacity=0.2)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and is_window_drag_target(
            self, event.position().toPoint(), extra_excluded=(_OptionCard,)
        ):
            anim = getattr(self, '_win_motion_anim', None)
            if anim is not None:
                try:
                    anim.stop()
                except Exception:
                    pass
                self._win_motion_anim = None
                self.setWindowOpacity(1.0)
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
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)

    def sizeHint(self):
        """重写：锁定 sizeHint，防止 QStackedWidget 切换页面时
        因子控件 sizeHint 变化导致对话框大小抖动"""
        from PySide6.QtCore import QSize
        return QSize(self.WIZARD_WIDTH, self.WIZARD_HEIGHT)

    def minimumSizeHint(self):
        """重写：锁定 minimumSizeHint，与 sizeHint 保持一致"""
        from PySide6.QtCore import QSize
        return QSize(self.WIZARD_WIDTH, self.WIZARD_HEIGHT)

    def _center_on_screen(self):
        """将对话框居中到屏幕中央"""
        try:
            screen = self.screen().availableGeometry()
        except Exception:
            from PySide6.QtGui import QGuiApplication
            screen = QGuiApplication.primaryScreen().availableGeometry()
        self.move(
            screen.center().x() - self.width() // 2,
            screen.center().y() - self.height() // 2
        )

    # ============================================================
    # UI 构建
    # ============================================================

    def _init_ui(self):
        self.setStyleSheet('''
            QDialog { background: transparent; }
            QLabel { background: transparent; color: #1D1D1F; }
        ''')

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        # 关键：使用 SetFixedSize 约束，禁止 layout 根据子控件的
        # sizeHint 变化而调整对话框大小
        outer.setSizeConstraint(QLayout.SetFixedSize)

        self._container = FoxoRoundedWindowFrame(shadow_margin=self.SHADOW_MARGIN, border_radius=20)
        outer.addWidget(self._container)

        sm = self._container.SHADOW_MARGIN
        inner = QVBoxLayout(self._container)
        inner.setContentsMargins(sm + 1, sm + 1, sm + 1, sm + 1)
        inner.setSpacing(0)

        # ===== 标题区（纯平暖白顶栏 + 1px 底部分隔线 + 右上角关闭按钮） =====
        header = QFrame()
        header.setObjectName('wizardHeader')
        header.setFixedHeight(92)
        header.setStyleSheet('''
            QFrame#wizardHeader {
                background: #FFF4F0;
                border: none;
                border-top-left-radius: 19px;
                border-top-right-radius: 19px;
                border-bottom: 1px solid #EADAD3;
            }
        ''')
        h_lay = QHBoxLayout(header)
        h_lay.setContentsMargins(32, 16, 20, 14)
        h_lay.setSpacing(14)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(load_logo_icon_tight(48).pixmap(48, 48))
        logo_lbl.setFixedSize(48, 48)
        h_lay.addWidget(logo_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        self.title_main = QLabel()
        self.title_main.setFont(ui_font(17.5, QFont.Bold))
        self.title_main.setStyleSheet('color: #1D1D1F; background: transparent;')
        title_col.addWidget(self.title_main)

        self.title_sub = QLabel()
        self.title_sub.setFont(ui_font(10.0, QFont.Medium))
        self.title_sub.setStyleSheet('color: #57534E; background: transparent;')
        title_col.addWidget(self.title_sub)
        h_lay.addLayout(title_col, 1)

        close_btn = IconGhostButton('close', tr('关闭'))
        close_btn.clicked.connect(self.reject)
        h_lay.addWidget(close_btn, 0, Qt.AlignTop)
        inner.addWidget(header)

        # ===== 步骤指示器（精致狐橙平滑填充胶囊进度段） =====
        self._step_indicators = []
        step_bar = QHBoxLayout()
        step_bar.setContentsMargins(32, 12, 32, 4)
        step_bar.setSpacing(8)
        for i in range(2):
            seg = _AnimatedStepProgressBar(filled=(i == 0))
            self._step_indicators.append(seg)
            step_bar.addWidget(seg, 1)
        inner.addLayout(step_bar)

        # ===== 内容区（QStackedWidget） =====
        # 关键：给 QStackedWidget 设固定最小/最大宽度，避免切换页面时
        # 因子页面宽度 sizeHint 不同导致窗口宽度抖动
        content_width = self.WIZARD_INNER_WIDTH - 2
        self._stack = QStackedWidget()
        self._stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._stack.setMinimumWidth(content_width)
        self._stack.setMaximumWidth(content_width)
        inner.addWidget(self._stack, 1)

        # 两个步骤页面
        self._page_lang = self._build_lang_page()
        self._page_provider = self._build_provider_page()
        # 给所有页面设置相同的固定宽度 + sizePolicy，避免宽度 sizeHint 差异
        for page in (self._page_lang, self._page_provider):
            page.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            page.setMinimumWidth(content_width)
            page.setMaximumWidth(content_width)
        self._stack.addWidget(self._page_lang)
        self._stack.addWidget(self._page_provider)

        # ===== 按钮区 =====
        btn_bar = QHBoxLayout()
        btn_bar.setContentsMargins(32, 6, 32, 18)
        btn_bar.setSpacing(12)

        self._btn_back = AnimatedSecondaryButton('', variant='outline', radius=10)
        self._btn_back.setFont(ui_font(10.5, QFont.Medium))
        self._btn_back.setFixedHeight(42)
        self._btn_back.setMinimumWidth(108)
        self._btn_back.clicked.connect(self._go_back)
        btn_bar.addWidget(self._btn_back)

        btn_bar.addStretch()

        self._btn_skip = AnimatedSecondaryButton('', variant='ghost', radius=10)
        self._btn_skip.setFont(ui_font(10.5, QFont.Medium))
        self._btn_skip.setFixedHeight(42)
        self._btn_skip.clicked.connect(self._finish)
        btn_bar.addWidget(self._btn_skip)

        self._btn_next = AnimatedPrimaryButton('', variant='primary', radius=10)
        self._btn_next.setFont(ui_font(10.5, QFont.Bold))
        self._btn_next.setFixedHeight(42)
        self._btn_next.setMinimumWidth(122)
        self._btn_next.clicked.connect(self._go_next)
        btn_bar.addWidget(self._btn_next)

        inner.addLayout(btn_bar)

        self._update_step()

    def _build_lang_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(32, 8, 32, 12)
        lay.setSpacing(10)

        self._lang_step_title = QLabel()
        self._lang_step_title.setFont(ui_font(14.0, QFont.Bold))
        self._lang_step_title.setStyleSheet('color: #1D1D1F;')
        lay.addWidget(self._lang_step_title)

        self._lang_step_desc = QLabel()
        self._lang_step_desc.setFont(ui_font(10.0, QFont.Medium))
        self._lang_step_desc.setStyleSheet('color: #57534E;')
        lay.addWidget(self._lang_step_desc)
        lay.addSpacing(6)

        self._lang_cards = {}
        for lang_code, lang_name in SUPPORTED_LANGS.items():
            card = _OptionCard(
                icon=None,
                title=lang_name,
                desc={'zh': '软件界面将使用此语言', 'en': 'Interface will use this language'}[lang_code],
            )
            card.setProperty('lang_code', lang_code)
            card.clicked.connect(lambda c, cards=self._lang_cards: self._select_exclusive(c, cards))
            lay.addWidget(card)
            self._lang_cards[lang_code] = card
            if lang_code == self._lang_choice:
                card.set_selected(True)

        lay.addStretch()
        return page

    def _build_provider_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(32, 4, 32, 6)
        lay.setSpacing(6)

        self._prov_step_title = QLabel()
        self._prov_step_title.setFont(ui_font(14.0, QFont.Bold))
        self._prov_step_title.setStyleSheet('color: #1D1D1F;')
        lay.addWidget(self._prov_step_title)

        self._prov_step_desc = QLabel()
        self._prov_step_desc.setFont(ui_font(10.0, QFont.Medium))
        self._prov_step_desc.setStyleSheet('color: #57534E;')
        self._prov_step_desc.setWordWrap(True)
        lay.addWidget(self._prov_step_desc)
        lay.addSpacing(2)

        # 加载翻译源图标
        from foxo.ui.settings_window import _load_provider_icon

        self._prov_cards = {}
        for key in _PROVIDER_ORDER:
            if key not in PROVIDERS:
                continue
            info = PROVIDERS[key]
            desc = _PROVIDER_DESC.get(key, {}).get(self._lang_choice, info.get('desc', ''))
            icon = _load_provider_icon(key, 40)
            card = _OptionCard(icon=icon, title=info['name'], desc=desc)
            card.setProperty('provider_key', key)
            card.clicked.connect(lambda c, cards=self._prov_cards: self._select_exclusive(c, cards))
            lay.addWidget(card)
            self._prov_cards[key] = card
            if key == self._provider_choice:
                card.set_selected(True)

        lay.addStretch()
        return page

    # ============================================================
    # 卡片互斥选中
    # ============================================================

    def _select_exclusive(self, clicked_card, cards_dict):
        """点击某个卡片时，取消同组其他卡片的选中状态"""
        for card in cards_dict.values():
            card.set_selected(card is clicked_card)

    # ============================================================
    # 多语言：刷新所有可见文本
    # ============================================================

    def _retranslate(self):
        """根据当前语言刷新所有文本（语言切换后调用）"""
        # 窗口标题
        self.setWindowTitle(tr('初始化设置'))
        # 标题区
        if self._is_reset:
            self.title_main.setText(tr('初始化设置'))
            self.title_sub.setText(tr('重新进行初始设置'))
        else:
            self.title_main.setText(f"{tr('欢迎使用')} Foxo")
            self.title_sub.setText(tr('首次使用请完成简单设置（约 30 秒）'))

        # 步骤 1：语言
        self._lang_step_title.setText(tr('选择软件界面语言'))
        self._lang_step_desc.setText(tr('稍后可在设置中修改'))

        # 步骤 2：翻译源
        self._prov_step_title.setText(tr('选择默认翻译源'))
        self._prov_step_desc.setText(tr('稍后可在设置中修改'))
        # 刷新翻译源卡片描述
        for key, card in self._prov_cards.items():
            desc = _PROVIDER_DESC.get(key, {}).get(self._lang_choice, '')
            card.desc_lbl.setText(desc)

        # 按钮
        self._btn_back.setText(tr('上一步'))
        self._btn_skip.setText(tr('跳过'))
        self._btn_next.setText(tr('下一步'))

        self._update_step()

    # ============================================================
    # 步骤切换逻辑
    # ============================================================

    def _update_step(self):
        """刷新步骤指示器、按钮状态并触发当前页卡片级联入场"""
        animate = self.isVisible()
        for i, seg in enumerate(self._step_indicators):
            seg.set_filled(i <= self._current_step, animate=animate)

        # 切换页面（方向感知滑动淡入）
        prev_idx = self._stack.currentIndex()
        if animate and prev_idx != self._current_step:
            animate_stack_page_transition(
                self._stack,
                self._current_step,
                direction=(1 if self._current_step > prev_idx else -1),
                slide_px=24,
            )
        else:
            self._stack.setCurrentIndex(self._current_step)

        # 按钮状态
        self._btn_back.setEnabled(self._current_step > 0)
        if self._current_step == 1:
            self._btn_next.setText(tr('完成'))
            self._btn_skip.hide()
        else:
            self._btn_next.setText(tr('下一步'))
            self._btn_skip.show()

        if animate and prev_idx != self._current_step and hasattr(self, '_cascade'):
            if self._current_step == 0:
                cards = list(self._lang_cards.values())
            else:
                cards = list(self._prov_cards.values())
            self._cascade.animate_targets(cards, start_opacity=0.15)

    def _go_next(self):
        if self._current_step < 1:
            # 记录当前步骤的选择
            self._collect_step_choice(self._current_step)
            self._current_step += 1
            # 第一步选择语言后，立即应用语言切换（让后续步骤显示对应语言）
            if self._current_step == 1 and self._lang_choice != get_language():
                set_language(self._lang_choice)
                self._retranslate()
            self._update_step()
        else:
            self._collect_step_choice(self._current_step)
            self._finish()

    def _go_back(self):
        if self._current_step > 0:
            self._current_step -= 1
            self._update_step()

    def _collect_step_choice(self, step):
        """收集当前步骤的选择"""
        if step == 0:
            for lang_code, card in self._lang_cards.items():
                if card.is_selected():
                    self._lang_choice = lang_code
                    break
        elif step == 1:
            for key, card in self._prov_cards.items():
                if card.is_selected():
                    self._provider_choice = key
                    break

    def _finish(self):
        """完成引导：保存所有选择到 config，然后触发应用重启

        重启原因：语言切换等需要全新进程才能确保所有 UI 文本完全重新加载，
        避免半刷新状态。
        """
        # 收集步骤选择（跳过/完成时）
        self._collect_step_choice(0)
        self._collect_step_choice(1)

        # 应用语言（如果还没应用）
        if self._lang_choice != get_language():
            set_language(self._lang_choice)

        # 保存翻译源
        config['translation_source'] = self._provider_choice

        # 标记完成
        config['first_run_completed'] = True
        save_config(config)

        self.completed.emit()
        # 关闭对话框，触发应用重启
        from PySide6.QtWidgets import QApplication
        QApplication.exit(self.RESTART_EXIT_CODE)
