"""游戏词库与技能/装备描述直替编辑器

支持：
  1. 切换编辑「当前游戏专属词库包（data/packs/*.json）」或「全局通用词典」
  2. Tab 1 - 专有名词术语（Terms）：交互式搜索表格 + 新增/行内编辑/删除（0ms 直出 + 注入 AI Prompt）
  3. Tab 2 - 技能/装备描述直替（Entries）：支持按分类筛选、关键词搜索、勾选单独启停、编辑与删除，
     自动抽取动态数值模板（{0}, {1}）并保留实时数值
  4. Tab 3 - 中文参考库（References）：按需加载官方 Wiki 中文装备/礼物/道具/料理/奇波库，
     支持查找与一键带入表单和日文原文配对
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QWidget, QLabel, QVBoxLayout, QComboBox, QFormLayout, QLineEdit,
    QTextEdit, QHBoxLayout, QMessageBox, QStackedWidget, QFileDialog, QFrame,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
)

from foxo.config import config, game_dict, save_game_dict
from foxo.game_pack import pack_manager, is_entry_enabled
from foxo.i18n import tr
from foxo.logo import load_logo_icon_tight
from foxo.ui.widgets import (
    style_combobox_popup,
    NoWheelComboBox,
    AnimatedPrimaryButton,
    AnimatedSecondaryButton,
    AnimatedSettingCard,
    FoxoRoundedWindowFrame,
    RoundedTableFrame,
    RinoTopTabBar,
    FOXO_INPUT_QSS,
    FOXO_TABLE_QSS,
    is_window_drag_target,
    build_foxo_title_bar,
    show_foxo_message_box,
    ui_font,
)
from foxo.ui.theme import apply_theme_to_widget_tree
from foxo.ui.motion import (
    attach_smooth_scroll,
    animate_window_open,
    animate_widget_fade_in,
    animate_stack_page_transition,
    CascadeEntranceController,
)

_REF_DISPLAY_LIMIT = 200

_ENTRY_CAT_ITEMS = [
    'ui', 'system', 'story', 'location', 'character', 'dialogue',
    'skill', 'anima', 'equipment', 'item', 'gift', 'dish', 'kibo', 'other',
]

_ENTRY_CAT_NAMES = {
    'ui': '界面',
    'system': '系统',
    'story': '剧情',
    'location': '场景',
    'character': '角色',
    'dialogue': '短句',
    'skill': '技能',
    'anima': '灵子',
    'equipment': '装备',
    'item': '道具',
    'gift': '礼物',
    'dish': '料理',
    'kibo': '奇波',
    'saddle': '鞍具',
    'tool': '工具',
    'other': '其他',
}

_REF_CAT_NAMES = {
    'equipment': '装备',
    'gift': '牵绊礼物',
    'item': '道具',
    'dish': '料理',
    'kibo': '奇波',
    'saddle': '鞍具',
    'tool': '采集工具',
}


class GameDictDialog(QWidget):
    """游戏术语词典 & 技能/装备直替包编辑器"""

    dict_changed = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._logo_icon_tight = load_logo_icon_tight(64)
        self.setWindowTitle(tr('游戏词库与直替管理'))
        self.setWindowIcon(self._logo_icon_tight)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.setMinimumSize(820, 710)
        self.resize(860, 740)
        self.setFont(ui_font(10.0, QFont.Medium))
        self._drag_pos = None
        self._first_show_animated = False
        self._editing_term_src = None
        self._editing_entry_index = None
        self._ref_show_all = False
        self._filtered_refs = []
        self._tab_keys = ['terms', 'entries', 'refs']
        self._cascade = CascadeEntranceController(self)
        self._init_ui()
        self._reload_targets()
        apply_theme_to_widget_tree(self)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(self.rect(), QBrush(QColor(0, 0, 0, 0)))
        p.end()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._first_show_animated:
            self._first_show_animated = True
            animate_window_open(self, rise_px=10)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and is_window_drag_target(self, event.position().toPoint()):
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
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def _cascade_tab_cards(self, idx: int):
        w = self.tabs.widget(idx)
        if w is None:
            return
        targets = [c for c in w.findChildren(AnimatedSettingCard) if c.isVisibleTo(w)]
        if targets:
            self._cascade.animate_targets(targets, start_opacity=0.35)

    def _on_tab_changed(self, idx: int):
        if 0 <= idx < len(self._tab_keys):
            self._tab_bar.set_current(self._tab_keys[idx], animate=True)
        if getattr(self, '_syncing_tab_switch', False):
            return
        w = self.tabs.widget(idx)
        if w is not None:
            animate_widget_fade_in(w, 160)
            self._cascade_tab_cards(idx)

    def _init_ui(self):
        self.setStyleSheet(
            'QWidget { background: transparent; color: #1D1D1F; }\n'
            'QLabel { background: transparent; color: #1D1D1F; }\n'
            + FOXO_INPUT_QSS
            + '\n'
            + FOXO_TABLE_QSS
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._container = FoxoRoundedWindowFrame(shadow_margin=18, border_radius=20)
        outer.addWidget(self._container)

        sm = self._container.SHADOW_MARGIN
        layout = QVBoxLayout(self._container)
        layout.setContentsMargins(sm + 20, sm + 14, sm + 20, sm + 16)
        layout.setSpacing(10)

        # 统一无边框标题栏 + 分隔线
        title_bar = build_foxo_title_bar(
            tr('游戏词库与直替管理'),
            logo_icon=self._logo_icon_tight,
            on_close=self.close,
            close_tooltip=tr('关闭'),
        )
        layout.addWidget(title_bar)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet('background: #EADAD3;')
        layout.addWidget(sep)

        # 顶部目标词库选择行
        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        lbl_target = QLabel(tr('编辑目标：'))
        lbl_target.setStyleSheet('color: #1D1D1F; font-weight: bold;')
        self.target_combo = NoWheelComboBox()
        self.target_combo.setMinimumWidth(300)
        style_combobox_popup(self.target_combo)
        self.target_combo.currentIndexChanged.connect(self._on_target_changed)

        btn_import = AnimatedSecondaryButton(tr('导入词库 (CSV/TSV/JSON)'), variant='accent_ghost', radius=9)
        btn_import.setFixedHeight(34)
        btn_import.clicked.connect(self._import_csv)

        top_row.addWidget(lbl_target)
        top_row.addWidget(self.target_combo, 1)
        top_row.addWidget(btn_import)
        layout.addLayout(top_row)

        # 统一 RinoTopTabBar 顶部标签 + 1px 底部分割线 + 滑动页堆叠
        self._tab_bar = RinoTopTabBar(
            [
                ('terms', tr('专有名词术语')),
                ('entries', tr('技能 / 装备描述直替')),
                ('refs', tr('中文参考库（配对直替）')),
            ],
            current_key='terms',
            height=38,
            font_size=10.0,
        )
        self._tab_seg = self._tab_bar
        layout.addWidget(self._tab_bar)

        tab_sep = QFrame()
        tab_sep.setFixedHeight(1)
        tab_sep.setStyleSheet('background: #EADAD3;')
        layout.addWidget(tab_sep)

        self.tabs = QStackedWidget()
        self.tabs.addWidget(self._build_terms_tab())
        self.tabs.addWidget(self._build_entries_tab())
        self.tabs.addWidget(self._build_references_tab())

        def _on_tab_bar_changed(key):
            if key in self._tab_keys:
                idx = self._tab_keys.index(key)
                old_idx = self.tabs.currentIndex()
                if old_idx != idx:
                    self._syncing_tab_switch = True
                    try:
                        animate_stack_page_transition(
                            self.tabs,
                            idx,
                            direction=(1 if idx > old_idx else -1),
                            slide_px=24,
                        )
                    finally:
                        self._syncing_tab_switch = False
                    self._cascade_tab_cards(idx)

        self._tab_bar.changed.connect(_on_tab_bar_changed)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self.tabs, 1)

        # 底部状态与关闭按钮
        bottom = QHBoxLayout()
        self.stats_lbl = QLabel('')
        self.stats_lbl.setStyleSheet('color: #57534E; font-size: 9.5pt;')
        btn_close = AnimatedSecondaryButton(tr('关闭'), variant='outline', radius=9)
        btn_close.setFixedHeight(34)
        btn_close.clicked.connect(self.close)
        bottom.addWidget(self.stats_lbl)
        bottom.addStretch()
        bottom.addWidget(btn_close)
        layout.addLayout(bottom)

    def _build_terms_tab(self):
        tab = QWidget()
        tab.setStyleSheet('background: transparent;')
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(2, 6, 2, 2)
        lay.setSpacing(8)

        hint = QLabel(tr('专有名词（角色名、奇波名、技能类别、UI 按钮）：精确命中时 0ms 直出，同时自动注入 AI 提示词前缀。'))
        hint.setStyleSheet('color: #57534E; font-size: 9.5pt;')
        hint.setWordWrap(True)
        lay.addWidget(hint)

        # 工具栏：搜索 + 计数 + 编辑/删除
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.terms_search = QLineEdit()
        self.terms_search.setPlaceholderText(tr('搜索原文或译文...'))
        self._style_line(self.terms_search)
        self.terms_search.textChanged.connect(self._refresh_terms_table)

        self.terms_count_lbl = QLabel('')
        self.terms_count_lbl.setStyleSheet('color: #57534E; font-size: 9.5pt;')

        self.btn_edit_term = AnimatedSecondaryButton(tr('编辑选中'), variant='outline', radius=8)
        self.btn_edit_term.setFixedHeight(32)
        self.btn_edit_term.clicked.connect(self._edit_selected_term)

        self.btn_del_term = AnimatedSecondaryButton(tr('删除选中'), variant='outline', radius=8)
        self.btn_del_term.setFixedHeight(32)
        self.btn_del_term.clicked.connect(self._delete_selected_term)

        bar.addWidget(self.terms_search, 1)
        bar.addWidget(self.terms_count_lbl)
        bar.addWidget(self.btn_edit_term)
        bar.addWidget(self.btn_del_term)
        lay.addLayout(bar)

        # 术语表格
        self.terms_table = QTableWidget(0, 2)
        self.terms_table.setHorizontalHeaderLabels([tr('原文术语'), tr('中文译名')])
        self.terms_table.setAlternatingRowColors(True)
        self.terms_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.terms_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.terms_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.terms_table.verticalHeader().setVisible(False)
        self.terms_table.verticalHeader().setDefaultSectionSize(28)
        hdr = self.terms_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Interactive)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        self.terms_table.setColumnWidth(0, 290)
        self.terms_table.cellDoubleClicked.connect(lambda _r, _c: self._edit_selected_term())
        attach_smooth_scroll(self.terms_table)
        lay.addWidget(RoundedTableFrame(self.terms_table), 1)

        # 底部新增 / 编辑卡片
        card = AnimatedSettingCard()
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(16, 12, 16, 14)
        card_lay.setSpacing(8)

        self.term_form_title = QLabel(tr('添加新术语'))
        self.term_form_title.setStyleSheet('color: #1D1D1F; font-weight: bold; font-size: 10pt;')
        card_lay.addWidget(self.term_form_title)

        form = QFormLayout()
        form.setSpacing(6)
        form.setLabelAlignment(Qt.AlignVCenter | Qt.AlignLeft)

        self.src_input = QLineEdit()
        self.src_input.setPlaceholderText(tr('原文术语，如 星響スキル / アビィ / キボ'))
        self._style_line(self.src_input)
        form.addRow(tr('原文：'), self.src_input)

        self.zh_input = QLineEdit()
        self.zh_input.setPlaceholderText(tr('中文译名，如 星鸣技 / 阿比 / 奇波'))
        self._style_line(self.zh_input)
        form.addRow(tr('译文：'), self.zh_input)
        card_lay.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_save_term = AnimatedPrimaryButton(tr('添加术语'), variant='primary', radius=9)
        self.btn_save_term.setFixedHeight(38)
        self.btn_save_term.clicked.connect(self._add_term)

        self.btn_cancel_term = AnimatedSecondaryButton(tr('取消编辑'), variant='outline', radius=9)
        self.btn_cancel_term.setFixedHeight(34)
        self.btn_cancel_term.clicked.connect(self._cancel_term_edit)
        self.btn_cancel_term.setVisible(False)

        btn_row.addWidget(self.btn_save_term, 1)
        btn_row.addWidget(self.btn_cancel_term)
        card_lay.addLayout(btn_row)
        lay.addWidget(card)
        return tab

    def _build_entries_tab(self):
        tab = QWidget()
        tab.setStyleSheet('background: transparent;')
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(2, 6, 2, 2)
        lay.setSpacing(8)

        hint = QLabel(tr(
            '长文本直替（技能描述、装备/灵子特效、道具说明）：直接粘贴日文原文与 Wiki 中文即可。'
            '系统会自动提取数值模板（如 120% → {0}%），技能升级后仍可 0ms 精准替换并保留实时数值！'
        ))
        hint.setStyleSheet('color: #57534E; font-size: 9.5pt;')
        hint.setWordWrap(True)
        lay.addWidget(hint)

        # 工具栏：分类筛选 + 搜索 + 计数 + 编辑/删除
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.entry_cat_filter = NoWheelComboBox()
        self.entry_cat_filter.setMinimumWidth(145)
        style_combobox_popup(self.entry_cat_filter)
        self.entry_cat_filter.currentIndexChanged.connect(self._refresh_entries_table)

        self.entries_search = QLineEdit()
        self.entries_search.setPlaceholderText(tr('搜索备注、原文或中文直替...'))
        self._style_line(self.entries_search)
        self.entries_search.textChanged.connect(self._refresh_entries_table)

        self.entries_count_lbl = QLabel('')
        self.entries_count_lbl.setStyleSheet('color: #57534E; font-size: 9.5pt;')

        self.btn_edit_entry = AnimatedSecondaryButton(tr('编辑选中'), variant='outline', radius=8)
        self.btn_edit_entry.setFixedHeight(32)
        self.btn_edit_entry.clicked.connect(self._edit_selected_entry)

        self.btn_del_entry = AnimatedSecondaryButton(tr('删除选中'), variant='outline', radius=8)
        self.btn_del_entry.setFixedHeight(32)
        self.btn_del_entry.clicked.connect(self._delete_selected_entry)

        bar.addWidget(self.entry_cat_filter)
        bar.addWidget(self.entries_search, 1)
        bar.addWidget(self.entries_count_lbl)
        bar.addWidget(self.btn_edit_entry)
        bar.addWidget(self.btn_del_entry)
        lay.addLayout(bar)

        # 直替描述交互表格
        self.entries_table = QTableWidget(0, 5)
        self.entries_table.setHorizontalHeaderLabels([
            tr('启用'), tr('分类'), tr('名称 / 备注'), tr('原文描述'), tr('中文直替'),
        ])
        self.entries_table.setAlternatingRowColors(True)
        self.entries_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.entries_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.entries_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.entries_table.verticalHeader().setVisible(False)
        self.entries_table.verticalHeader().setDefaultSectionSize(30)
        hdr = self.entries_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Fixed)
        hdr.setSectionResizeMode(1, QHeaderView.Interactive)
        hdr.setSectionResizeMode(2, QHeaderView.Interactive)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        hdr.setSectionResizeMode(4, QHeaderView.Stretch)
        self.entries_table.setColumnWidth(0, 48)
        self.entries_table.setColumnWidth(1, 76)
        self.entries_table.setColumnWidth(2, 138)
        self.entries_table.itemChanged.connect(self._on_entry_item_changed)
        self.entries_table.cellDoubleClicked.connect(lambda _r, _c: self._edit_selected_entry())
        attach_smooth_scroll(self.entries_table)
        lay.addWidget(RoundedTableFrame(self.entries_table), 1)

        # 底部新增 / 编辑卡片
        card = AnimatedSettingCard()
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(16, 12, 16, 14)
        card_lay.setSpacing(8)

        self.entry_form_title = QLabel(tr('添加技能 / 装备直替词条（需选中具体游戏词库包）'))
        self.entry_form_title.setStyleSheet('color: #1D1D1F; font-weight: bold; font-size: 10pt;')
        card_lay.addWidget(self.entry_form_title)

        form = QFormLayout()
        form.setSpacing(6)
        form.setLabelAlignment(Qt.AlignVCenter | Qt.AlignLeft)

        meta_row = QHBoxLayout()
        self.cat_combo = NoWheelComboBox()
        self.cat_combo.addItems(_ENTRY_CAT_ITEMS)
        style_combobox_popup(self.cat_combo)
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText(tr('备注名称（可选，如：阿比-星鸣技）'))
        self._style_line(self.title_input)
        meta_row.addWidget(self.cat_combo)
        meta_row.addWidget(self.title_input, 1)
        form.addRow(tr('分类/备注：'), meta_row)

        self.entry_src_input = QTextEdit()
        self.entry_src_input.setFixedHeight(54)
        self.entry_src_input.setPlaceholderText(tr('粘贴日文描述，如：前方の敵に攻撃力の120%の炎属性ダメージを与える。'))
        attach_smooth_scroll(self.entry_src_input)
        form.addRow(tr('原文描述：'), self.entry_src_input)

        self.entry_dst_input = QTextEdit()
        self.entry_dst_input.setFixedHeight(54)
        self.entry_dst_input.setPlaceholderText(tr('粘贴官方/Wiki 中文描述，如：对前方敌人造成攻击力120%的火属性伤害。'))
        attach_smooth_scroll(self.entry_dst_input)
        form.addRow(tr('中文直替：'), self.entry_dst_input)
        card_lay.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_save_entry = AnimatedPrimaryButton(tr('保存直替词条'), variant='primary', radius=9)
        self.btn_save_entry.setFixedHeight(38)
        self.btn_save_entry.clicked.connect(self._add_entry)

        self.btn_cancel_entry = AnimatedSecondaryButton(tr('取消编辑'), variant='outline', radius=9)
        self.btn_cancel_entry.setFixedHeight(34)
        self.btn_cancel_entry.clicked.connect(self._cancel_entry_edit)
        self.btn_cancel_entry.setVisible(False)

        btn_row.addWidget(self.btn_save_entry, 1)
        btn_row.addWidget(self.btn_cancel_entry)
        card_lay.addLayout(btn_row)
        lay.addWidget(card)
        return tab

    def _build_references_tab(self):
        tab = QWidget()
        tab.setStyleSheet('background: transparent;')
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(2, 6, 2, 2)
        lay.setSpacing(8)

        hint = QLabel(tr('收录官方 Wiki 中文资料，可按名称或效果快速查找，并一键带入「术语」或「描述直替」表单与日文原文配对。'))
        hint.setStyleSheet('color: #57534E; font-size: 9.5pt;')
        hint.setWordWrap(True)
        lay.addWidget(hint)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.ref_cat_filter = NoWheelComboBox()
        self.ref_cat_filter.setMinimumWidth(145)
        style_combobox_popup(self.ref_cat_filter)
        self.ref_cat_filter.currentIndexChanged.connect(self._on_ref_filter_changed)

        self.ref_search = QLineEdit()
        self.ref_search.setPlaceholderText(tr('搜索中文名称、效果、套装或获取方式...'))
        self._style_line(self.ref_search)
        self.ref_search.textChanged.connect(self._on_ref_filter_changed)

        self.ref_count_lbl = QLabel('')
        self.ref_count_lbl.setStyleSheet('color: #57534E; font-size: 9.5pt;')

        self.btn_ref_show_all = AnimatedSecondaryButton(tr('显示全部'), variant='outline', radius=8)
        self.btn_ref_show_all.setFixedHeight(32)
        self.btn_ref_show_all.setVisible(False)
        self.btn_ref_show_all.clicked.connect(self._on_ref_show_all)

        bar.addWidget(self.ref_cat_filter)
        bar.addWidget(self.ref_search, 1)
        bar.addWidget(self.ref_count_lbl)
        bar.addWidget(self.btn_ref_show_all)
        lay.addLayout(bar)

        self.ref_table = QTableWidget(0, 4)
        self.ref_table.setHorizontalHeaderLabels([
            tr('分类'), tr('中文名称'), tr('子类 / 稀有度'), tr('官方中文描述'),
        ])
        self.ref_table.setAlternatingRowColors(True)
        self.ref_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.ref_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.ref_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.ref_table.verticalHeader().setVisible(False)
        self.ref_table.verticalHeader().setDefaultSectionSize(28)
        hdr = self.ref_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Interactive)
        hdr.setSectionResizeMode(1, QHeaderView.Interactive)
        hdr.setSectionResizeMode(2, QHeaderView.Interactive)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        self.ref_table.setColumnWidth(0, 80)
        self.ref_table.setColumnWidth(1, 140)
        self.ref_table.setColumnWidth(2, 130)
        self.ref_table.itemSelectionChanged.connect(self._on_ref_selected)
        attach_smooth_scroll(self.ref_table)
        lay.addWidget(RoundedTableFrame(self.ref_table), 1)

        # 详情预览与配对卡片
        card = AnimatedSettingCard()
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(16, 12, 16, 14)
        card_lay.setSpacing(8)

        self.ref_detail = QTextEdit()
        self.ref_detail.setReadOnly(True)
        self.ref_detail.setFixedHeight(108)
        self.ref_detail.setPlaceholderText(tr('点击上方任意条目查看完整官方中文详情与配对按钮'))
        attach_smooth_scroll(self.ref_detail)
        card_lay.addWidget(self.ref_detail)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_pair_term = AnimatedSecondaryButton(tr('配对为名称术语'), variant='outline', radius=9)
        self.btn_pair_term.setFixedHeight(34)
        self.btn_pair_term.clicked.connect(self._pair_ref_as_term)

        self.btn_pair_desc = AnimatedPrimaryButton(tr('配对为描述直替'), variant='primary', radius=9)
        self.btn_pair_desc.setFixedHeight(38)
        self.btn_pair_desc.clicked.connect(lambda: self._pair_ref_as_entry(use_extra=False))

        self.btn_pair_extra = AnimatedSecondaryButton(tr('配对套装/特殊描述'), variant='accent_soft', radius=9)
        self.btn_pair_extra.setFixedHeight(34)
        self.btn_pair_extra.clicked.connect(lambda: self._pair_ref_as_entry(use_extra=True))

        btn_row.addWidget(self.btn_pair_term)
        btn_row.addWidget(self.btn_pair_desc, 1)
        btn_row.addWidget(self.btn_pair_extra)
        card_lay.addLayout(btn_row)
        lay.addWidget(card)
        self._update_ref_pair_buttons(None)
        return tab

    def _style_line(self, _line):
        # 统一样式已由顶层 FOXO_INPUT_QSS 接管
        pass

    def _cat_display(self, cat):
        return tr(_ENTRY_CAT_NAMES.get(cat, cat or 'skill'))

    def _ref_cat_display(self, cat):
        return tr(_REF_CAT_NAMES.get(cat, cat or 'item'))

    def _reload_targets(self, select_pack_id=None):
        pack_manager.reload()
        self.target_combo.blockSignals(True)
        self.target_combo.clear()
        active_id = select_pack_id if select_pack_id is not None else config.get('active_game_pack', 'azur_promilia')
        selected_idx = 0

        for idx, (pid, name, n_terms, n_entries) in enumerate(pack_manager.list_packs()):
            self.target_combo.addItem(name, pid)
            if pid == active_id:
                selected_idx = idx
        self.target_combo.addItem(tr('通用全局词典 (game_dict.json)'), '__global__')
        if active_id == 'none':
            selected_idx = self.target_combo.count() - 1
        self.target_combo.setCurrentIndex(selected_idx)
        self.target_combo.blockSignals(False)
        self._refresh_views()

    def _sync_target_combo_label(self):
        tid = self._current_target_id()
        if tid == '__global__':
            return
        pack = pack_manager.get_pack(tid)
        if pack is None:
            return
        idx = self.target_combo.currentIndex()
        if idx >= 0:
            self.target_combo.setItemText(idx, pack.name)

    def _current_target_id(self):
        return self.target_combo.currentData() or '__global__'

    def _on_target_changed(self):
        self._cancel_term_edit()
        self._cancel_entry_edit()
        self._ref_show_all = False
        self._refresh_views()

    def _refresh_views(self):
        self._sync_target_combo_label()
        self._refresh_terms_table()
        self._rebuild_entry_filter_options()
        self._refresh_entries_table()
        self._rebuild_ref_filter_options()
        self._refresh_ref_table()
        self._refresh_stats_label()

    def _refresh_stats_label(self):
        tid = self._current_target_id()
        if tid == '__global__':
            self.stats_lbl.setText(tr('通用词典：{n} 条术语', n=len(game_dict)))
        else:
            pack = pack_manager.get_pack(tid)
            if pack is not None:
                self.stats_lbl.setText(tr(
                    '当前包：{t} 条专有名词 / 已启用 {en}/{e} 条直替描述',
                    t=len(pack.terms),
                    en=pack.enabled_entries_count(),
                    e=len(pack.entries),
                ))

    # ============================================================
    # Tab 1: 专有名词术语表格与增删改
    # ============================================================

    def _get_active_terms_dict(self):
        tid = self._current_target_id()
        if tid == '__global__':
            return game_dict
        pack = pack_manager.get_pack(tid)
        return pack.terms if pack is not None else {}

    def _refresh_terms_table(self):
        terms_dict = self._get_active_terms_dict()
        kw = (self.terms_search.text() or '').strip().lower()
        pairs = []
        for k, v in sorted(terms_dict.items()):
            if kw and kw not in k.lower() and kw not in str(v).lower():
                continue
            pairs.append((k, v))

        self.terms_table.setRowCount(len(pairs))
        for row, (src, dst) in enumerate(pairs):
            it_src = QTableWidgetItem(src)
            it_src.setToolTip(src)
            it_dst = QTableWidgetItem(str(dst))
            it_dst.setToolTip(str(dst))
            self.terms_table.setItem(row, 0, it_src)
            self.terms_table.setItem(row, 1, it_dst)

        total = len(terms_dict)
        if kw:
            self.terms_count_lbl.setText(tr('{shown}/{total} 条', shown=len(pairs), total=total))
        else:
            self.terms_count_lbl.setText(tr('共 {n} 条', n=total))

    def _edit_selected_term(self):
        row = self.terms_table.currentRow()
        if row < 0:
            show_foxo_message_box(self, QMessageBox.Information, tr('提示'), tr('请先在表格中选中一条术语'))
            return
        src = self.terms_table.item(row, 0).text()
        dst = self.terms_table.item(row, 1).text()
        self._editing_term_src = src
        self.src_input.setText(src)
        self.zh_input.setText(dst)
        self.term_form_title.setText(tr('编辑术语'))
        self.btn_save_term.setText(tr('保存修改'))
        self.btn_cancel_term.setVisible(True)
        self.src_input.setFocus()

    def _cancel_term_edit(self):
        self._editing_term_src = None
        self.src_input.clear()
        self.zh_input.clear()
        self.term_form_title.setText(tr('添加新术语'))
        self.btn_save_term.setText(tr('添加术语'))
        self.btn_cancel_term.setVisible(False)

    def _delete_selected_term(self):
        row = self.terms_table.currentRow()
        if row < 0:
            show_foxo_message_box(self, QMessageBox.Information, tr('提示'), tr('请先在表格中选中一条术语'))
            return
        src = self.terms_table.item(row, 0).text()
        tid = self._current_target_id()
        if tid == '__global__':
            if src in game_dict:
                del game_dict[src]
                save_game_dict(game_dict)
                self.dict_changed.emit(game_dict)
        else:
            pack = pack_manager.get_pack(tid)
            if pack is not None and pack.remove_term(src):
                pack.save()
        if self._editing_term_src == src:
            self._cancel_term_edit()
        self._sync_target_combo_label()
        self._refresh_terms_table()
        self._refresh_stats_label()

    def _add_term(self):
        src = self.src_input.text().strip()
        zh = self.zh_input.text().strip()
        if not src or not zh:
            show_foxo_message_box(self, QMessageBox.Warning, tr('提示'), tr('请填写原文和译文术语'))
            return
        tid = self._current_target_id()
        old_src = self._editing_term_src

        if tid == '__global__':
            if old_src is not None and old_src != src and old_src in game_dict:
                del game_dict[old_src]
            game_dict[src] = zh
            save_game_dict(game_dict)
            self.dict_changed.emit(game_dict)
        else:
            pack = pack_manager.get_pack(tid)
            if pack is not None:
                if old_src is not None:
                    if not pack.update_term(old_src, src, zh):
                        pack.add_term(src, zh)
                else:
                    pack.add_term(src, zh)
                pack.save()

        self._cancel_term_edit()
        self._sync_target_combo_label()
        self._refresh_terms_table()
        self._refresh_stats_label()

    # ============================================================
    # Tab 2: 技能 / 装备描述直替表格与单独启停
    # ============================================================

    @staticmethod
    def _match_entry_filter(entry, filter_key):
        if filter_key == 'all':
            return True
        cat = (entry.get('category') or 'skill').strip()
        if filter_key == 'item_gift':
            return cat in ('item', 'gift')
        if filter_key == 'other':
            return cat not in ('skill', 'anima', 'equipment', 'item', 'gift')
        return cat == filter_key

    def _rebuild_entry_filter_options(self):
        tid = self._current_target_id()
        pack = None if tid == '__global__' else pack_manager.get_pack(tid)
        entries = pack.entries if pack is not None else []
        prev_key = self.entry_cat_filter.currentData() or 'all'

        counts = {
            'all': len(entries),
            'skill': 0,
            'anima': 0,
            'equipment': 0,
            'item_gift': 0,
            'other': 0,
        }
        for e in entries:
            for k in ('skill', 'anima', 'equipment', 'item_gift', 'other'):
                if self._match_entry_filter(e, k):
                    counts[k] += 1
                    break

        options = [
            ('all', tr('全部分类 ({n})', n=counts['all'])),
            ('skill', tr('技能 ({n})', n=counts['skill'])),
            ('anima', tr('灵子 ({n})', n=counts['anima'])),
            ('equipment', tr('装备 ({n})', n=counts['equipment'])),
            ('item_gift', tr('道具 / 礼物 ({n})', n=counts['item_gift'])),
            ('other', tr('料理 / 奇波 / 界面 ({n})', n=counts['other'])),
        ]

        self.entry_cat_filter.blockSignals(True)
        self.entry_cat_filter.clear()
        sel = 0
        for idx, (key, label) in enumerate(options):
            self.entry_cat_filter.addItem(label, key)
            if key == prev_key:
                sel = idx
        self.entry_cat_filter.setCurrentIndex(sel)
        self.entry_cat_filter.blockSignals(False)

    def _refresh_entries_table(self):
        tid = self._current_target_id()
        is_global = (tid == '__global__')
        pack = None if is_global else pack_manager.get_pack(tid)

        self.btn_edit_entry.setEnabled(not is_global)
        self.btn_del_entry.setEnabled(not is_global)
        self.btn_save_entry.setEnabled(not is_global)

        if pack is None:
            self.entries_table.blockSignals(True)
            self.entries_table.setRowCount(0)
            self.entries_table.blockSignals(False)
            self.entries_count_lbl.setText(tr('全局词典不支持长描述'))
            return

        filter_key = self.entry_cat_filter.currentData() or 'all'
        kw = (self.entries_search.text() or '').strip().lower()

        rows_data = []
        for orig_idx, e in enumerate(pack.entries):
            if not isinstance(e, dict):
                continue
            if not self._match_entry_filter(e, filter_key):
                continue
            cat = (e.get('category') or 'skill').strip()
            title = e.get('title') or ''
            src = e.get('src') or ''
            dst = e.get('dst') or ''
            if kw and (
                kw not in title.lower()
                and kw not in src.lower()
                and kw not in dst.lower()
                and kw not in cat.lower()
            ):
                continue
            rows_data.append((orig_idx, e))

        self.entries_table.blockSignals(True)
        try:
            self.entries_table.setRowCount(len(rows_data))
            enabled_fg = QBrush(QColor('#1D1D1F'))
            disabled_fg = QBrush(QColor('#A69D96'))
            for row, (orig_idx, e) in enumerate(rows_data):
                enabled = is_entry_enabled(e)
                cat = (e.get('category') or 'skill').strip()
                title = e.get('title') or ''
                src = e.get('src') or ''
                dst = e.get('dst') or ''
                fg = enabled_fg if enabled else disabled_fg

                chk_item = QTableWidgetItem('')
                chk_item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                chk_item.setCheckState(Qt.Checked if enabled else Qt.Unchecked)
                chk_item.setToolTip(tr('勾选启用该直替词条，取消勾选可临时停用'))

                cat_item = QTableWidgetItem(self._cat_display(cat))
                cat_item.setData(Qt.UserRole, orig_idx)
                cat_item.setForeground(fg)
                cat_item.setToolTip(cat)

                title_item = QTableWidgetItem(title)
                title_item.setForeground(fg)
                title_item.setToolTip(title)

                src_item = QTableWidgetItem(src)
                src_item.setForeground(fg)
                src_item.setToolTip(src)

                dst_item = QTableWidgetItem(dst)
                dst_item.setForeground(fg)
                dst_item.setToolTip(dst)

                self.entries_table.setItem(row, 0, chk_item)
                self.entries_table.setItem(row, 1, cat_item)
                self.entries_table.setItem(row, 2, title_item)
                self.entries_table.setItem(row, 3, src_item)
                self.entries_table.setItem(row, 4, dst_item)
        finally:
            self.entries_table.blockSignals(False)

        self.entries_count_lbl.setText(tr('显示 {n} 条', n=len(rows_data)))

    def _on_entry_item_changed(self, item):
        if item is None or item.column() != 0:
            return
        row = item.row()
        meta_item = self.entries_table.item(row, 1)
        if meta_item is None:
            return
        orig_idx = meta_item.data(Qt.UserRole)
        if orig_idx is None:
            return
        tid = self._current_target_id()
        pack = pack_manager.get_pack(tid)
        if pack is None:
            return
        enabled = (item.checkState() == Qt.Checked)
        if pack.set_entry_enabled(int(orig_idx), enabled):
            pack.save()
            fg = QBrush(QColor('#1D1D1F' if enabled else '#A69D96'))
            self.entries_table.blockSignals(True)
            try:
                for col in range(1, 5):
                    cell = self.entries_table.item(row, col)
                    if cell is not None:
                        cell.setForeground(fg)
            finally:
                self.entries_table.blockSignals(False)
            self._refresh_stats_label()

    def _get_selected_entry_index(self):
        row = self.entries_table.currentRow()
        if row < 0:
            return None
        meta_item = self.entries_table.item(row, 1)
        if meta_item is None:
            return None
        return meta_item.data(Qt.UserRole)

    def _edit_selected_entry(self):
        tid = self._current_target_id()
        if tid == '__global__':
            return
        orig_idx = self._get_selected_entry_index()
        if orig_idx is None:
            show_foxo_message_box(self, QMessageBox.Information, tr('提示'), tr('请先在表格中选中一条直替词条'))
            return
        pack = pack_manager.get_pack(tid)
        if pack is None or not (0 <= orig_idx < len(pack.entries)):
            return
        e = pack.entries[orig_idx]
        self._editing_entry_index = orig_idx
        cat = (e.get('category') or 'skill').strip()
        if self.cat_combo.findText(cat) == -1:
            self.cat_combo.addItem(cat)
        self.cat_combo.setCurrentText(cat)
        self.title_input.setText(e.get('title', ''))
        self.entry_src_input.setPlainText(e.get('src', ''))
        self.entry_dst_input.setPlainText(e.get('dst', ''))
        self.entry_form_title.setText(tr('编辑直替词条'))
        self.btn_save_entry.setText(tr('保存修改'))
        self.btn_cancel_entry.setVisible(True)
        self.entry_src_input.setFocus()

    def _cancel_entry_edit(self):
        self._editing_entry_index = None
        self.title_input.clear()
        self.entry_src_input.clear()
        self.entry_dst_input.clear()
        self.entry_form_title.setText(tr('添加技能 / 装备直替词条（需选中具体游戏词库包）'))
        self.btn_save_entry.setText(tr('保存直替词条'))
        self.btn_cancel_entry.setVisible(False)

    def _delete_selected_entry(self):
        tid = self._current_target_id()
        if tid == '__global__':
            return
        orig_idx = self._get_selected_entry_index()
        if orig_idx is None:
            show_foxo_message_box(self, QMessageBox.Information, tr('提示'), tr('请先在表格中选中一条直替词条'))
            return
        pack = pack_manager.get_pack(tid)
        if pack is not None and pack.remove_entry(int(orig_idx)):
            pack.save()
        self._cancel_entry_edit()
        self._refresh_views()

    def _add_entry(self):
        tid = self._current_target_id()
        if tid == '__global__':
            show_foxo_message_box(self, QMessageBox.Warning, tr('提示'), tr('请先在顶部下拉框选择一个游戏词库包（如 蓝色星原：旅谣）'))
            return
        src = self.entry_src_input.toPlainText().strip()
        dst = self.entry_dst_input.toPlainText().strip()
        if not src or not dst:
            show_foxo_message_box(self, QMessageBox.Warning, tr('提示'), tr('请填写原文描述与中文直替内容'))
            return
        pack = pack_manager.get_pack(tid)
        if pack is None:
            return
        cat = self.cat_combo.currentText()
        title = self.title_input.text()
        if self._editing_entry_index is not None:
            if not pack.update_entry(self._editing_entry_index, src, dst, category=cat, title=title):
                pack.add_entry(src, dst, category=cat, title=title)
        else:
            pack.add_entry(src, dst, category=cat, title=title)
        pack.save()
        self._cancel_entry_edit()
        self._refresh_views()

    # ============================================================
    # Tab 3: 中文参考库查询与一键配对
    # ============================================================

    @staticmethod
    def _match_ref_filter(item, filter_key):
        if filter_key == 'all':
            return True
        cat = item.get('category', 'item')
        if filter_key == 'saddle_tool':
            return cat in ('saddle', 'tool')
        return cat == filter_key

    def _rebuild_ref_filter_options(self):
        tid = self._current_target_id()
        refs = pack_manager.load_references(tid) if tid != '__global__' else {'items': []}
        items = refs.get('items', [])
        prev_key = self.ref_cat_filter.currentData() or 'all'

        counts = {
            'all': len(items),
            'equipment': 0,
            'gift': 0,
            'item': 0,
            'dish': 0,
            'kibo': 0,
            'saddle_tool': 0,
        }
        for it in items:
            c = it.get('category', 'item')
            if c in ('saddle', 'tool'):
                counts['saddle_tool'] += 1
            elif c in counts:
                counts[c] += 1

        options = [
            ('all', tr('全部分类 ({n})', n=counts['all'])),
            ('equipment', tr('装备 ({n})', n=counts['equipment'])),
            ('gift', tr('牵绊礼物 ({n})', n=counts['gift'])),
            ('item', tr('道具 ({n})', n=counts['item'])),
            ('dish', tr('料理 ({n})', n=counts['dish'])),
            ('kibo', tr('奇波 ({n})', n=counts['kibo'])),
            ('saddle_tool', tr('鞍具与工具 ({n})', n=counts['saddle_tool'])),
        ]
        self.ref_cat_filter.blockSignals(True)
        self.ref_cat_filter.clear()
        sel = 0
        for idx, (key, label) in enumerate(options):
            self.ref_cat_filter.addItem(label, key)
            if key == prev_key:
                sel = idx
        self.ref_cat_filter.setCurrentIndex(sel)
        self.ref_cat_filter.blockSignals(False)

    def _on_ref_filter_changed(self):
        self._ref_show_all = False
        self._refresh_ref_table()

    def _on_ref_show_all(self):
        self._ref_show_all = True
        self._refresh_ref_table()

    def _refresh_ref_table(self):
        tid = self._current_target_id()
        if tid == '__global__':
            self._filtered_refs = []
            self.ref_table.setRowCount(0)
            self.btn_ref_show_all.setVisible(False)
            self.ref_count_lbl.setText(tr('0 条'))
            self.ref_detail.setPlainText(tr('请先在顶部选择一个具体的游戏词库包（如 蓝色星原：旅谣）以查看对应中文参考库。'))
            self._update_ref_pair_buttons(None)
            return

        refs = pack_manager.load_references(tid)
        items = refs.get('items', [])
        if not items:
            self._filtered_refs = []
            self.ref_table.setRowCount(0)
            self.btn_ref_show_all.setVisible(False)
            self.ref_count_lbl.setText(tr('暂无参考库'))
            self.ref_detail.setPlainText(tr('当前词库包未附带中文参考库（data/references/<pack_id>.json）。'))
            self._update_ref_pair_buttons(None)
            return

        filter_key = self.ref_cat_filter.currentData() or 'all'
        kw = (self.ref_search.text() or '').strip().lower()

        matched = []
        for it in items:
            if not self._match_ref_filter(it, filter_key):
                continue
            if kw:
                hay = ' '.join([
                    it.get('name', ''),
                    it.get('subtype', ''),
                    it.get('rarity', ''),
                    it.get('desc', ''),
                    it.get('extra_desc', ''),
                    it.get('set_bonus', ''),
                    it.get('source', ''),
                ]).lower()
                if kw not in hay:
                    continue
            matched.append(it)

        self._filtered_refs = matched
        total_matched = len(matched)
        show_items = matched if self._ref_show_all else matched[:_REF_DISPLAY_LIMIT]
        truncated = (not self._ref_show_all) and (total_matched > _REF_DISPLAY_LIMIT)

        self.btn_ref_show_all.setVisible(truncated)
        if truncated:
            self.ref_count_lbl.setText(tr('显示前 {shown}/{total} 条', shown=len(show_items), total=total_matched))
        else:
            self.ref_count_lbl.setText(tr('共 {n} 条', n=total_matched))

        self.ref_table.setRowCount(len(show_items))
        for row, it in enumerate(show_items):
            cat = it.get('category', 'item')
            name = it.get('name', '')
            sub_parts = [x for x in (it.get('subtype', ''), it.get('rarity', '')) if x]
            sub_text = ' · '.join(sub_parts)
            desc_preview = (it.get('desc') or it.get('set_bonus') or it.get('extra_desc') or '').replace('\n', ' ')

            c0 = QTableWidgetItem(self._ref_cat_display(cat))
            c0.setData(Qt.UserRole, row)
            c1 = QTableWidgetItem(name)
            c1.setToolTip(name)
            c2 = QTableWidgetItem(sub_text)
            c2.setToolTip(sub_text)
            c3 = QTableWidgetItem(desc_preview)
            c3.setToolTip(desc_preview)

            self.ref_table.setItem(row, 0, c0)
            self.ref_table.setItem(row, 1, c1)
            self.ref_table.setItem(row, 2, c2)
            self.ref_table.setItem(row, 3, c3)

        self.ref_detail.clear()
        self._update_ref_pair_buttons(None)

    def _current_ref_item(self):
        row = self.ref_table.currentRow()
        if row < 0:
            return None
        c0 = self.ref_table.item(row, 0)
        if c0 is None:
            return None
        idx = c0.data(Qt.UserRole)
        if idx is None or not (0 <= idx < len(self._filtered_refs)):
            return None
        return self._filtered_refs[idx]

    def _on_ref_selected(self):
        it = self._current_ref_item()
        if it is None:
            self.ref_detail.clear()
            self._update_ref_pair_buttons(None)
            return
        lines = []
        sub_parts = [x for x in (self._ref_cat_display(it.get('category', '')), it.get('subtype', ''), it.get('rarity', '')) if x]
        lines.append(f'{it.get("name", "")}  [{" | ".join(sub_parts)}]')
        if it.get('desc'):
            lines.append(f'【{tr("主描述")}】{it["desc"]}')
        if it.get('set_bonus'):
            lines.append(f'【{tr("套装效果")}】{it["set_bonus"]}')
        if it.get('extra_desc'):
            lines.append(f'【{tr("详细/特殊描述")}】{it["extra_desc"]}')
        if it.get('source'):
            lines.append(f'【{tr("获取方式")}】{it["source"]}')
        self.ref_detail.setPlainText('\n'.join(lines))
        self._update_ref_pair_buttons(it)

    def _update_ref_pair_buttons(self, item):
        has_item = item is not None
        self.btn_pair_term.setEnabled(has_item)
        has_desc = bool(item and (item.get('desc') or item.get('extra_desc') or item.get('set_bonus')))
        self.btn_pair_desc.setEnabled(has_desc)
        has_extra = bool(item and (item.get('set_bonus') or item.get('extra_desc') or item.get('source')))
        self.btn_pair_extra.setEnabled(has_extra)

    def _pair_ref_as_term(self):
        it = self._current_ref_item()
        if it is None:
            return
        self._cancel_term_edit()
        self.zh_input.setText(it.get('name', ''))
        self.tabs.setCurrentIndex(0)
        self.src_input.setFocus()

    def _pair_ref_as_entry(self, use_extra=False):
        it = self._current_ref_item()
        if it is None:
            return
        self._cancel_entry_edit()
        raw_cat = it.get('category', 'item')
        cat = 'item' if raw_cat in ('saddle', 'tool') else raw_cat
        if self.cat_combo.findText(cat) == -1:
            self.cat_combo.addItem(cat)
        self.cat_combo.setCurrentText(cat)

        name = it.get('name', '')
        if use_extra:
            dst = it.get('set_bonus') or it.get('extra_desc') or it.get('source') or ''
            suffix = tr('套装/特效') if (it.get('set_bonus') or it.get('extra_desc')) else tr('获取方式')
            self.title_input.setText(f'{name}-{suffix}' if name else suffix)
        else:
            dst = it.get('desc') or it.get('extra_desc') or it.get('set_bonus') or ''
            self.title_input.setText(name)

        self.entry_dst_input.setPlainText(dst)
        self.entry_src_input.clear()
        self.tabs.setCurrentIndex(1)
        self.entry_src_input.setFocus()

    def _import_csv(self):
        tid = self._current_target_id()
        if tid == '__global__':
            show_foxo_message_box(self, QMessageBox.Warning, tr('提示'), tr('请先选择一个游戏词库包再批量导入词条'))
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr('选择 CSV/TSV/JSON 词条文件'),
            '',
            'Pack / Table Files (*.json *.csv *.tsv);;JSON Files (*.json);;CSV/TSV Files (*.csv *.tsv);;All Files (*)',
        )
        if not path:
            return
        try:
            if path.lower().endswith('.json'):
                count = pack_manager.import_entries_from_json(tid, path)
            else:
                count = pack_manager.import_entries_from_csv(tid, path)
            self._refresh_views()
            show_foxo_message_box(self, QMessageBox.Information, tr('导入成功'), tr('已成功导入 {n} 条词条并保存！', n=count))
        except Exception as e:
            show_foxo_message_box(self, QMessageBox.Critical, tr('错误'), str(e))
