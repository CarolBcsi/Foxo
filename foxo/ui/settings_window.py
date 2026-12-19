"""设置窗口 - 主页三模式 + 左导航设置面板"""

from __future__ import annotations

import os
import time
import threading
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import (
    Qt, QTimer, QSize, QRect, QRectF, QPointF, QUrl, QPropertyAnimation, QParallelAnimationGroup,
    QVariantAnimation, QEasingCurve, Signal, QThread, QEvent,
)
from PySide6.QtGui import (
    QFont, QColor, QPainter, QPen, QBrush, QPixmap, QIcon, QLinearGradient,
    QAction, QDesktopServices,
)
from PySide6.QtWidgets import (
    QApplication, QWidget, QLabel, QVBoxLayout, QPushButton, QComboBox, QHBoxLayout,
    QSystemTrayIcon, QMenu, QFrame, QRadioButton, QButtonGroup,
    QInputDialog, QMessageBox, QLineEdit, QTextEdit, QFileDialog, QDialog,
    QGridLayout, QCheckBox, QSlider, QScrollArea, QSizePolicy,
    QGraphicsOpacityEffect, QCompleter, QLayout, QProgressBar,
    QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QListWidget, QListWidgetItem, QStyledItemDelegate, QStyle,
    QStackedWidget,
)

from foxo import __version__
from foxo.config import (
    config, save_config, DEFAULT_CONFIG, DEFAULT_HOTKEYS, AI_PRESETS, PROJECT_ROOT,
    AUTHOR_NAME, AUTHOR_BILIBILI_URL, IS_FROZEN, APP_DIR, LOGS_DIR,
)
from foxo.i18n import tr
from foxo.logger import (
    get_log_stats,
    prune_old_logs,
    export_logs_zip,
    clear_logs,
    flush_logging,
)
from foxo.updater import (
    UpdateInfo,
    check_for_updates,
    download_update_asset,
    get_github_repo,
    get_github_repo_url,
    get_local_release_notes,
    launch_update_script,
    prepare_windows_exe_update,
)
from foxo.translation import (
    PROVIDERS, translate_one, translate_pool, fetch_ai_models,
    get_last_ai_latency, warmup_ai_connection, abort_cancel_event,
)
from foxo.pack_builder import (
    BUILTIN_PROTECTED_PACK_IDS,
    PACK_ORIGIN_OFFICIAL,
    PACK_ORIGIN_PERSONAL,
    is_ai_update_allowed,
    should_fork_on_ai_update,
    resolve_pack_builder_provider,
    build_game_pack_with_ai,
    update_game_pack_with_ai,
    build_external_pack_prompt,
    build_external_update_prompt,
    scan_and_validate_packs,
    import_pack_from_file,
    delete_custom_pack,
    save_pack_data,
)
from foxo.pack_store import (
    PackCatalogResult,
    RemotePackItem,
    PackSyncResult,
    compute_pack_updates,
    download_and_install_pack,
    fetch_pack_catalog,
    load_cached_catalog,
    normalize_pack_repo_source,
    get_configured_pack_repo_source,
)
from foxo.capture import (
    enum_visible_windows, capture_fullscreen, capture_region,
    get_window_rect, is_window_valid, is_window_foreground,
    is_process_elevated, is_window_process_elevated, relaunch_as_admin,
    frame_hash, frame_hash_distance, frame_hash_local_distance,
)
from foxo.logo import load_logo_icon, load_logo_icon_tight
from foxo.hotkey import GlobalHotkeyManager, HOTKEY_ACTIONS
from foxo.clipboard_translate import (
    clear_clipboard_echo,
    translate_clipboard_text,
    validate_clipboard_input,
)
from foxo.ui.overlay import ClipboardStatusToast

# 黄金级引擎与 OCR 后端可用性检测（仅用于设置页显示状态与全屏/窗口 DXGI 预检）
try:
    from foxo.dxgi_capture import (
        is_available as _dxgi_is_available,
        capture_fullscreen_dxgi as _capture_fullscreen_dxgi,
        capture_region_dxgi as _capture_region_dxgi,
        capture_fullscreen_dxgi_ex as _capture_fullscreen_dxgi_ex,
        capture_region_dxgi_ex as _capture_region_dxgi_ex,
    )
    _DXGI_AVAILABLE = _dxgi_is_available()
except ImportError:
    _DXGI_AVAILABLE = False
    _capture_fullscreen_dxgi = None
    _capture_region_dxgi = None
    _capture_fullscreen_dxgi_ex = None
    _capture_region_dxgi_ex = None
try:
    from foxo.wgc_capture import (
        is_available as _wgc_is_available,
        capture_window_wgc_ex as _capture_window_wgc_ex,
        capture_fullscreen_wgc_ex as _capture_fullscreen_wgc_ex,
        release_wgc_capture as _release_wgc_capture,
    )
except ImportError:
    _wgc_is_available = lambda: False
    _capture_window_wgc_ex = None
    _capture_fullscreen_wgc_ex = None
    _release_wgc_capture = None
try:
    from foxo.ocr_winrt import is_available as _winrt_is_available, get_available_languages as _winrt_langs
    _WINRT_OCR_AVAILABLE = _winrt_is_available()
except ImportError:
    _WINRT_OCR_AVAILABLE = False
    _winrt_langs = lambda: []
try:
    from foxo.translate_cache import get_batch as _cache_get_batch  # noqa: F401
    _CACHE_AVAILABLE = True
except ImportError:
    _CACHE_AVAILABLE = False
try:
    from foxo.ocr_advanced import multi_scale_ocr  # noqa: F401
    _ADV_OCR_AVAILABLE = True
except ImportError:
    _ADV_OCR_AVAILABLE = False
try:
    from foxo.ocr_models import (
        is_directml_available,
        is_japan_rec_model_ready,
        download_japan_rec_model,
        get_active_ocr_model_version,
    )
    _DIRECTML_AVAILABLE = is_directml_available()
except ImportError:
    _DIRECTML_AVAILABLE = False

    def is_japan_rec_model_ready():
        return False

    def download_japan_rec_model(*_a, **_kw):
        raise RuntimeError('ocr_models module missing')

    def get_active_ocr_model_version():
        return ''


# ============================================================
# 对话框辅助：修复 WA_TranslucentBackground 主窗口弹出黑窗问题
# ============================================================
# 根因：主窗口设置了 WA_TranslucentBackground，导致其子 QMessageBox /
# QInputDialog 在 Windows DWM 中被当作透明窗口渲染 → 显示为黑色。
# 解决：对话框仍挂在父窗口下（保持模态 & 置顶），但通过强制清除透明
#       属性 + 应用不透明背景样式来覆盖继承的透明渲染。

_DIALOG_QSS = """
QMessageBox, QInputDialog, QDialog {
    background-color: #FFF4F0;
    border: 1px solid #EADAD3;
    border-radius: 12px;
}
QLabel { color: #1D1D1F; }
QPushButton {
    background-color: #F9ECE6;
    border: 1px solid #DECBC2;
    border-radius: 8px;
    padding: 6px 18px;
    color: #1D1D1F;
    min-width: 70px;
}
QPushButton:hover { background-color: #F3E3DC; border-color: #CBB5AA; }
QPushButton:pressed { background-color: #EDE0D9; }
QComboBox {
    combobox-popup: 0;
    background: #F9ECE6;
    border: 1px solid #DECBC2;
    border-radius: 8px;
    padding: 6px 10px;
    color: #1D1D1F;
}
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background: transparent;
    color: #1D1D1F;
    border: none;
    padding: 0px;
    selection-background-color: transparent;
    selection-color: #C46A00;
    outline: 0;
}
QLineEdit {
    background: #F9ECE6;
    border: 1px solid #DECBC2;
    border-radius: 8px;
    padding: 6px 10px;
    color: #1D1D1F;
}
QLineEdit:focus { border: 1.5px solid #FF9500; background: #FDF8F5; }
QListWidget {
    background-color: #F9ECE6;
    color: #1D1D1F;
    border: 1px solid #EADAD3;
    border-radius: 10px;
    padding: 4px;
    outline: 0;
}
QListWidget::item {
    padding: 8px 10px;
    border-radius: 7px;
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


def _center_dialog_on_parent(dlg, parent):
    """将对话框居中到父窗口屏幕位置"""
    if parent is None:
        return
    try:
        pw = parent.frameGeometry()
        cx = pw.center().x()
        cy = pw.center().y()
        cw = dlg.sizeHint()
        dlg.move(cx - cw.width() // 2, cy - cw.height() // 2)
    except Exception:
        pass


def _force_opaque_topmost(dlg):
    """强制对话框：独立顶层 + 不透明背景 + 显示前置

    根因 1：主窗口设置了 WA_TranslucentBackground，在 Windows DWM 下
    子窗口无法真正脱离透明渲染，必须让对话框成为独立顶层窗口。
    根因 2：主窗口设置了 WindowStaysOnTopHint，对话框必须同样设置
    该标志，否则会被主窗口遮挡而看不见，导致“弹窗失效 / 主窗口卡死”
    （ApplicationModal 阻塞了事件循环，但对话框被遮住无法操作）。
    必须在 show() / exec() 之前调用 setWindowFlags，避免运行中改
    flags 触发原生窗口重建导致闪烁或崩溃。
    注意：PySide6 中 QPalette 的枚举属性名变为小写（QPalette.Window →
    QPalette.window），直接用 setStyleSheet 设置背景即可，无需 QPalette。
    """
    # 关键：在 show() 之前设置 flags（包含置顶），避免运行中改 flags
    dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowStaysOnTopHint | Qt.Window)
    dlg.setAttribute(Qt.WA_TranslucentBackground, False)
    dlg.setAttribute(Qt.WA_NoSystemBackground, False)
    dlg.setAutoFillBackground(True)
    # 不透明背景通过 QSS 控制，避免 PySide6/PyQt5 间 QPalette 枚举名差异
    dlg.setStyleSheet(_DIALOG_QSS)
    for combo in dlg.findChildren(QComboBox):
        style_combobox_popup(combo)
    apply_theme_to_widget_tree(dlg)
    # 设为应用模态，阻塞主窗口直到对话框关闭
    dlg.setWindowModality(Qt.ApplicationModal)


def _show_message_box(parent, icon, title, text, buttons=QMessageBox.Ok, default=QMessageBox.Ok):
    """统一弹出 Foxo 无边框圆角消息框（保持 QMessageBox 签名与返回值兼容）"""
    from foxo.ui.widgets import show_foxo_message_box
    return show_foxo_message_box(parent, icon, title, text, buttons=buttons, default=default)


def _show_input_dialog(parent, title, label, items=None, default=0, editable=False):
    """包装 QInputDialog：独立顶层窗口 + 置顶 + 不透明背景"""
    dlg = QInputDialog(parent=None)
    dlg.setWindowTitle(title)
    dlg.setLabelText(label)
    if items is not None:
        dlg.setComboBoxItems(items)
        # 关键：让 ComboBox 不可编辑（与 editable 参数语义一致）
        # PySide6 中 setComboBoxItems 默认会让 ComboBox 可编辑，需显式关闭
        dlg.setComboBoxEditable(editable)
        if items and 0 <= default < len(items):
            dlg.setTextValue(items[default])
    _force_opaque_topmost(dlg)
    _center_dialog_on_parent(dlg, parent)
    result = dlg.exec()
    return dlg.textValue(), result == QDialog.Accepted


from foxo.worker import TranslationWorker, reset_dedup_state, reset_ocr_engine, get_stable_text_frames
from foxo.ui.overlay import TranslationOverlay
from foxo.ui.region_selector import RegionSelector
from foxo.ui.game_dict_dialog import GameDictDialog
from foxo.ui.widgets import (
    AnimatedToggleSwitch,
    AnimatedModeCard,
    AnimatedNavButton,
    AnimatedPrimaryButton,
    AnimatedSecondaryButton,
    AnimatedSegmentedControl,
    AnimatedCollapsibleBar,
    AnimatedSettingCard,
    PulseStatusDot,
    IconGhostButton,
    NoWheelSlider,
    NoWheelComboBox,
    FoxoTrayMenu,
    FoxoToastPopup,
    FoxoRoundedWindowFrame,
    FoxoTooltipPopup,
    RoundedTableFrame,
    HotkeyCaptureButton,
    FoxoSearchBar,
    RinoTopTabBar,
    _RinoTopTabItem,
    SectionDivider,
    GamePackDropdownButton,
    THEME,
    FOXO_INPUT_QSS,
    FOXO_TABLE_QSS,
    attach_hover_tooltip,
    is_window_drag_target,
    build_foxo_title_bar,
    show_foxo_message_box,
    style_combobox_popup,
    style_completer_popup,
    apply_light_theme,
    ui_font,
    ui_font_qss,
    mono_font,
)
from foxo.ui.theme import (
    tcol,
    tqss,
    apply_theme_to_widget_tree,
)
from foxo.ui.motion import (
    attach_smooth_scroll,
    FloatingNavIndicator,
    CascadeEntranceController,
    animate_window_open,
    animate_window_hide,
    animate_widget_fade_in,
    animate_stack_page_transition,
    current_motion_profile,
    is_headless_or_hidden,
    make_ease_out,
    get_motion_level,
    set_motion_level,
)


# ============================================================
# 品牌配置
# ============================================================

_PROVIDER_COLORS = {
    'ai':           '#10A37F',
    'baidu':       '#2932E1',
    'youdao':      '#E8380D',
    'deepl':       '#0F2B46',
}
_PROVIDER_SHORT = {
    'ai':           'AI',
    'baidu':       'du',
    'youdao':      'yd',
    'deepl':       'D',
}


# ============================================================
# 自定义圆角带阴影容器：复用 FoxoRoundedWindowFrame
# ============================================================

_RoundedShadowFrame = FoxoRoundedWindowFrame


# ============================================================
# 图标绘制
# ============================================================

def _load_provider_icon(provider_key, size=40):
    """优先从 assets/providers/ 加载图标，回退到代码绘制

    支持的图标格式：.png / .jpg / .jpeg / .ico / .svg
    命名规则：{provider_key}.png，如 baidu.png, deepl.png, ai.png
    """
    providers_dir = os.path.join(PROJECT_ROOT, 'assets', 'providers')
    for ext in ('.png', '.jpg', '.jpeg', '.ico'):
        p = os.path.join(providers_dir, f'{provider_key}{ext}')
        if os.path.exists(p):
            pm = QPixmap(p)
            if not pm.isNull():
                return QIcon(pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    # 回退：代码绘制彩色圆形 + 缩写
    color = QColor(_PROVIDER_COLORS.get(provider_key, '#FF9500'))
    text = _PROVIDER_SHORT.get(provider_key, '?')
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setBrush(QBrush(color))
    p.setPen(Qt.NoPen)
    p.drawEllipse(0, 0, size, size)
    p.setPen(QPen(QColor('white')))
    font = ui_font(max(10, int(size * 0.4)), QFont.Bold)
    p.setFont(font)
    p.drawText(pix.rect(), Qt.AlignCenter, text)
    p.end()
    return QIcon(pix)


def _make_mode_icon(mode, size=56, color='#FF9500'):
    """绘制三模式图标，color 控制图标主色"""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)

    c = QColor(color)
    pen = QPen(c, max(2, int(size * 0.05)))
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    m = int(size * 0.22)
    iw = size - 2 * m

    if mode == 'fullscreen':
        h = int(iw * 0.6)
        p.drawRoundedRect(m, m, iw, h, 3, 3)
        # 底部两个小支架
        p.setBrush(QBrush(c))
        leg_w = max(2, int(size * 0.06))
        leg_h = max(2, int(size * 0.05))
        cx = m + iw // 2
        p.drawRect(cx - leg_w - 1, m + h + 1, leg_w, leg_h)
        p.drawRect(cx + 1, m + h + 1, leg_w, leg_h)
    elif mode == 'window':
        p.drawRoundedRect(m, m, iw, iw, 3, 3)
        p.setBrush(QBrush(c))
        p.drawRect(m, m, iw, max(3, int(size * 0.1)))
    else:
        dash = QPen(c, max(1.5, size * 0.035), Qt.DashLine)
        p.setPen(dash)
        p.drawRect(m, m, iw, iw)
        p.setPen(pen)
        c2 = max(3, int(size * 0.06))
        lines = [
            (m, m, m + c2, m), (m, m, m, m + c2),
            (m + iw, m, m + iw - c2, m), (m + iw, m, m + iw, m + c2),
            (m, m + iw, m + c2, m + iw), (m, m + iw, m, m + iw - c2),
            (m + iw, m + iw, m + iw - c2, m + iw), (m + iw, m + iw, m + iw, m + iw - c2),
        ]
        for x1, y1, x2, y2 in lines:
            p.drawLine(x1, y1, x2, y2)
    p.end()
    return QIcon(pix)


def _make_gear_icon(size=20):
    """绘制简洁齿轮图标"""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    cx, cy = size / 2, size / 2
    outer_r = size * 0.42
    inner_r = size * 0.22
    pen = QPen(QColor('#888'), max(1.5, size * 0.08))
    p.setPen(pen)
    p.drawEllipse(int(cx - outer_r), int(cy - outer_r), int(outer_r * 2), int(outer_r * 2))
    p.drawEllipse(int(cx - inner_r), int(cy - inner_r), int(inner_r * 2), int(inner_r * 2))
    for i, (dx, dy) in enumerate([
        (outer_r - 1, -2), (outer_r - 1, 2),
        (-2, outer_r - 1), (2, outer_r - 1),
        (-outer_r + 1, -2), (-outer_r + 1, 2),
        (-2, -outer_r + 1), (2, -outer_r + 1),
    ]):
        x1 = int(cx + dx)
        y1 = int(cy + dy)
        if i % 2 == 0:
            x2 = x1 + 3 if dx > 0 else x1 - 3 if dx < 0 else x1
            y2 = y1
        else:
            x2 = x1
            y2 = y1 + 3 if dy > 0 else y1 - 3 if dy < 0 else y1
        p.drawLine(x1, y1, x2, y2)
    p.end()
    return QIcon(pix)


def _draw_nav_icon(icon_type, size=22, color='#6b7785'):
    """绘制左侧导航图标，color 控制图标主色"""
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    c = QColor(color)
    pen = QPen(c, 2)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    if icon_type == 'provider':
        # 翻译源：语言翻译图标
        p.drawRoundedRect(1, 2, 14, 11, 2, 2)
        p.setBrush(QBrush(c))
        p.setPen(Qt.NoPen)
        p.drawRect(4, 5, 2, 5)
        p.drawRect(10, 7, 2, 5)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(c, 2))
        # 箭头
        p.drawLine(14, 4, 18, 4)
        p.drawLine(16, 2, 18, 4)
        p.drawLine(16, 6, 18, 4)
    elif icon_type == 'perf':
        # 性能：仪表盘
        cx, cy = size / 2, size - 4
        r = 7
        p.drawArc(int(cx - r), int(cy - r - 2), int(r * 2), int(r * 2), 200 * 16, 140 * 16)
        p.setBrush(QBrush(c))
        p.setPen(Qt.NoPen)
        p.drawEllipse(int(cx - 1.5), int(cy - r - 4), 3, 3)
    elif icon_type == 'ui':
        # 界面：窗口
        light_c = QColor(color)
        light_c.setAlpha(60)
        p.setBrush(QBrush(light_c))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(2, 2, 18, 16, 3, 3)
        p.setBrush(QBrush(c))
        p.drawEllipse(4, 5, 2, 2)
        p.drawEllipse(7, 5, 2, 2)
        p.drawEllipse(10, 5, 2, 2)
        p.setBrush(Qt.NoBrush)
        sep_c = QColor(color)
        sep_c.setAlpha(80)
        p.setPen(QPen(sep_c, 1))
        p.drawLine(2, 9, 20, 9)

    p.end()
    return QIcon(pix)


# ============================================================
# 模式卡片
# ============================================================

class ModeCard(QFrame):
    clicked = Signal(str)

    def __init__(self, mode_key, title, desc, parent=None):
        super().__init__(parent)
        self.mode_key = mode_key
        self._selected = False
        self.setObjectName(f'modeCard_{mode_key}')
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(140)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(5)
        layout.setAlignment(Qt.AlignHCenter | Qt.AlignTop)

        # 顶部图标胶囊（更大，让细节清晰）
        self.icon_wrap = QFrame()
        self.icon_wrap.setObjectName(f'iconWrap_{mode_key}')
        self.icon_wrap.setFixedSize(64, 64)
        icon_wrap_lay = QVBoxLayout(self.icon_wrap)
        icon_wrap_lay.setContentsMargins(0, 0, 0, 0)
        icon_wrap_lay.setAlignment(Qt.AlignCenter)
        self._icon_white = _make_mode_icon(mode_key, 52, color='#FF9500')
        self._icon_blue = _make_mode_icon(mode_key, 52, color='#57534E')
        self.icon_label = QLabel()
        self.icon_label.setAlignment(Qt.AlignCenter)
        icon_wrap_lay.addWidget(self.icon_label)
        layout.addWidget(self.icon_wrap, 0, Qt.AlignCenter)

        title_l = QLabel(title)
        title_l.setFont(ui_font(11.5, QFont.Bold))
        title_l.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_l)

        desc_l = QLabel(desc)
        desc_l.setFont(ui_font(9.5, QFont.Medium))
        desc_l.setStyleSheet('color: #8A827C;')
        desc_l.setAlignment(Qt.AlignCenter)
        layout.addWidget(desc_l)

        self._update_style()

    def set_selected(self, selected):
        self._selected = selected
        self._update_style()

    def _update_style(self):
        key = self.mode_key
        obj = self.objectName()
        if self._selected:
            self.setStyleSheet(f'''
                ModeCard#{obj} {{
                    background: #FDF8F5;
                    border: 1.5px solid #FF9500;
                    border-radius: 14px;
                }}
                ModeCard#{obj} > QLabel {{ background: transparent; color: #1D1D1F; }}
                ModeCard#{obj} QFrame#iconWrap_{key} {{
                    background: #FAEBDD;
                    border-radius: 14px;
                }}
                ModeCard#{obj} QFrame#iconWrap_{key} QLabel {{ background: transparent; }}
            ''')
            self.icon_label.setPixmap(self._icon_white.pixmap(52, 52))
        else:
            self.setStyleSheet(f'''
                ModeCard#{obj} {{
                    background: #F9ECE6;
                    border: 1px solid #EADAD3;
                    border-radius: 14px;
                }}
                ModeCard#{obj}:hover {{
                    background: #F3E3DC;
                    border: 1px solid #DECBC2;
                }}
                ModeCard#{obj} > QLabel {{ background: transparent; color: #1D1D1F; }}
                ModeCard#{obj} QFrame#iconWrap_{key} {{
                    background: #EDE0D9;
                    border-radius: 14px;
                }}
                ModeCard#{obj} QFrame#iconWrap_{key} QLabel {{ background: transparent; }}
            ''')
            self.icon_label.setPixmap(self._icon_blue.pixmap(52, 52))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.mode_key)
            event.accept()
        super().mousePressEvent(event)


# ============================================================
# 设置面板（左导航）
# ============================================================

class NavButton(QFrame):
    clicked = Signal()

    def __init__(self, icon_type, text, parent=None):
        super().__init__(parent)
        self._selected = False
        self._icon_type = icon_type
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(42)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(0)

        # 选中态左边条
        self.indicator = QFrame()
        self.indicator.setFixedWidth(3)
        self.indicator.setStyleSheet('background: #FF9500; border-radius: 2px;')
        self.indicator.hide()
        lay.addWidget(self.indicator)

        # 内容器
        inner = QHBoxLayout()
        inner.setContentsMargins(10, 6, 14, 6)
        inner.setSpacing(10)

        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedSize(22, 22)
        self._icon_gray = _draw_nav_icon(icon_type, 22, color='#57534E')
        self._icon_blue = _draw_nav_icon(icon_type, 22, color='#FF9500')
        self.icon_lbl.setPixmap(self._icon_gray.pixmap(22, 22))
        inner.addWidget(self.icon_lbl)
        self.text_lbl = QLabel(text)
        self.text_lbl.setFont(ui_font(10, QFont.Medium))
        inner.addWidget(self.text_lbl)
        inner.addStretch()

        lay.addLayout(inner, 1)

        self._update_style()

    def set_selected(self, selected):
        self._selected = selected
        self._update_style()

    def _update_style(self):
        if self._selected:
            self.indicator.show()
            self.setStyleSheet('''
                NavButton {
                    background: #FDF8F5;
                    border: 1px solid #EADAD3;
                    border-radius: 10px;
                }
                NavButton > QLabel { background: transparent; color: #1D1D1F; }
            ''')
            self.text_lbl.setFont(ui_font(10, QFont.Bold))
            self.icon_lbl.setPixmap(self._icon_blue.pixmap(22, 22))
        else:
            self.indicator.hide()
            self.setStyleSheet('''
                NavButton {
                    background: transparent;
                    border: none;
                    border-radius: 10px;
                }
                NavButton:hover {
                    background: #F3E3DC;
                }
                NavButton > QLabel { background: transparent; color: #57534E; }
            ''')
            self.text_lbl.setFont(ui_font(10, QFont.Medium))
            self.icon_lbl.setPixmap(self._icon_gray.pixmap(22, 22))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
            event.accept()
        super().mousePressEvent(event)


class _ModelFetchThread(QThread):
    """后台线程拉取 OpenAI 兼容接口的官方模型列表，避免阻塞 Qt 主线程"""
    fetched = Signal(list, str)

    def __init__(self, base_url, api_key='', parent=None):
        super().__init__(parent)
        self._base_url = base_url
        self._api_key = api_key

    def run(self):
        models, err = fetch_ai_models(self._base_url, self._api_key)
        self.fetched.emit(models, err)


def _is_thread_running(thread) -> bool:
    """安全检查 QThread 运行状态，规避 C++ 对象已销毁时的 RuntimeError"""
    if thread is None:
        return False
    try:
        return bool(thread.isRunning())
    except RuntimeError:
        return False


class _TestTranslationThread(QThread):
    """后台线程执行设置页「测试日译中效果」，实时上报首字延迟与生成速度"""
    done = Signal(str)
    latency = Signal(str, int, int)
    first_token = Signal(int)
    partial = Signal(str)
    completed = Signal(dict)

    def __init__(self, text, provider, parent=None):
        super().__init__(parent)
        self._text = text
        self._provider = provider
        self._cancel_event = threading.Event()

    def cancel(self):
        self._cancel_event.set()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def run(self):
        t0 = time.perf_counter()
        try:
            if self._provider == 'ai':
                from foxo.translation import build_ai_system_prompt, translate_ai_chunk
                ai_cfg = config.get('ai', {})
                api_key = (ai_cfg.get('api_key', '') or '').strip()
                base_url = (ai_cfg.get('base_url', '') or '').strip()
                model = (ai_cfg.get('model', '') or '').strip()
                sys_prompt = build_ai_system_prompt('ja', 'zh-CN', is_batch=True)
                metrics_out = {}
                stream_buf = []

                def _on_first_token(ms):
                    if not self._cancel_event.is_set():
                        self.first_token.emit(int(ms))

                def _on_delta(chunk):
                    if self._cancel_event.is_set():
                        return
                    stream_buf.append(str(chunk))
                    self.partial.emit(''.join(stream_buf))

                out, err = translate_ai_chunk(
                    [(0, self._text)], sys_prompt, 'ja', 'zh-CN',
                    api_key=api_key, base_url=base_url, model=model,
                    metrics_out=metrics_out,
                    cancel_event=self._cancel_event,
                    include_usage=True,
                    on_first_token=_on_first_token,
                    on_delta=_on_delta,
                )
                elapsed_ms = int(round((time.perf_counter() - t0) * 1000))
                if self._cancel_event.is_set():
                    self.completed.emit({
                        'ok': False,
                        'cancelled': True,
                        'provider': 'ai',
                        'model': model,
                        'total_ms': elapsed_ms,
                    })
                    return
                if err:
                    self.completed.emit({
                        'ok': False,
                        'cancelled': False,
                        'provider': 'ai',
                        'model': model,
                        'error': str(err),
                        'total_ms': elapsed_ms,
                    })
                    self.done.emit(f'[失败] {err}')
                elif out.get(0):
                    translated = str(out[0])
                    ttft_raw = metrics_out.get('ttft_ms')
                    ttft_val = int(ttft_raw) if ttft_raw is not None else None
                    total_val = int(metrics_out.get('total_ms') or (ttft_val if ttft_val is not None else elapsed_ms))
                    if ttft_val is not None:
                        self.latency.emit(model, ttft_val, total_val)
                        delay_tag = f'{ttft_val}ms' if ttft_val < 1000 else f'{ttft_val / 1000.0:.2f}s'
                        done_msg = f'{translated}\n({tr("首字延迟 {val}", val=delay_tag)})'
                    else:
                        done_msg = translated
                    self.completed.emit({
                        'ok': True,
                        'cancelled': False,
                        'provider': 'ai',
                        'model': model,
                        'translated': translated,
                        'ttft_ms': ttft_val,
                        'total_ms': total_val,
                        'output_tokens': metrics_out.get('output_tokens'),
                        'tokens_per_sec': metrics_out.get('tokens_per_sec'),
                        'tokens_estimated': metrics_out.get('tokens_estimated', True),
                        'is_stream': metrics_out.get('is_stream', False),
                    })
                    self.done.emit(done_msg)
                else:
                    err_msg = tr('接口未返回译文')
                    self.completed.emit({
                        'ok': False,
                        'cancelled': False,
                        'provider': 'ai',
                        'model': model,
                        'error': err_msg,
                        'total_ms': elapsed_ms,
                    })
                    self.done.emit(f'[失败] {err_msg}')
                return

            from foxo.translation import estimate_token_count
            res = translate_one(self._text, 'ja', 'zh-CN', self._provider)
            dt_ms = int(round((time.perf_counter() - t0) * 1000))
            if self._cancel_event.is_set():
                self.completed.emit({
                    'ok': False,
                    'cancelled': True,
                    'provider': self._provider,
                    'model': self._provider,
                    'total_ms': dt_ms,
                })
                return
            if res:
                translated = str(res)
                self.latency.emit(self._provider, dt_ms, dt_ms)
                self.completed.emit({
                    'ok': True,
                    'cancelled': False,
                    'provider': self._provider,
                    'model': self._provider,
                    'translated': translated,
                    'ttft_ms': dt_ms,
                    'total_ms': dt_ms,
                    'output_tokens': estimate_token_count(translated),
                    'tokens_per_sec': None,
                    'tokens_estimated': True,
                    'is_stream': False,
                })
                self.done.emit(translated)
            else:
                err_msg = tr('接口未返回译文')
                self.completed.emit({
                    'ok': False,
                    'cancelled': False,
                    'provider': self._provider,
                    'model': self._provider,
                    'error': err_msg,
                    'total_ms': dt_ms,
                })
                self.done.emit(f'[失败] {err_msg}')
        except Exception as e:
            dt_ms = int(round((time.perf_counter() - t0) * 1000))
            self.completed.emit({
                'ok': False,
                'cancelled': False,
                'provider': self._provider,
                'model': '',
                'error': str(e),
                'total_ms': dt_ms,
            })
            self.done.emit(f'[错误] {e}')


class _TranslationTestDialog(QDialog):
    """Foxo 无边框圆角翻译测试弹窗：立即打开并实时展示首字延迟 (TTFT)、Token 速度与译文"""
    ai_latency = Signal(str, int, int)
    DEFAULT_TEST_TEXT = '魔法攻撃力が15%上昇し、10秒間スキルクールタイムを短縮する。'

    def __init__(self, parent=None, provider='ai', text=None, retiring_threads=None):
        super().__init__(parent)
        self._provider = provider or 'ai'
        self._text = text or self.DEFAULT_TEST_TEXT
        self._retiring_threads = retiring_threads if retiring_threads is not None else set()
        self._thread = None
        self._drag_pos = None
        self._first_show_animated = False
        self._closed = False
        self._running = False
        self._run_token = 0
        self._started_at = 0.0

        self._elapsed_timer = QTimer(self)
        self._elapsed_timer.setInterval(100)
        self._elapsed_timer.timeout.connect(self._on_elapsed_tick)

        self.setWindowTitle(tr('翻译速度与效果测试'))
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.setWindowModality(Qt.ApplicationModal)
        self.setFont(ui_font(10.0, QFont.Medium))

        if parent is not None and isinstance(parent, QWidget):
            try:
                anchor = parent.window() if parent.window() is not None else parent
                if parent.testAttribute(Qt.WA_DontShowOnScreen) or anchor.testAttribute(Qt.WA_DontShowOnScreen):
                    self.setAttribute(Qt.WA_DontShowOnScreen, True)
            except Exception:
                pass

        self._build_ui()
        apply_theme_to_widget_tree(self)

    @staticmethod
    def _format_ms(ms: int) -> str:
        val = max(0, int(ms))
        return f'{val}ms' if val < 1000 else f'{val / 1000.0:.2f}s'

    @staticmethod
    def _latency_color(ms: int) -> str:
        val = max(0, int(ms))
        if val < 1000:
            return '#1F8E3D'
        if val <= 2500:
            return '#C46A00'
        return '#D70015'

    def _current_target_tag(self) -> str:
        if self._provider == 'ai':
            model = ((config.get('ai') or {}).get('model', '') or '').strip()
            return tr('模型 {name}', name=model or 'AI')
        p_name = PROVIDERS.get(self._provider, {}).get('name', self._provider)
        return tr('翻译源 {name}', name=p_name)

    def _make_metric_card(self, title_text: str, sub_text: str):
        card = QFrame()
        card.setObjectName('metricCard')
        card.setStyleSheet(
            'QFrame#metricCard { background-color: #F9ECE6; border: 1px solid #EADAD3; border-radius: 12px; }'
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(4)

        title_lbl = QLabel(title_text)
        title_lbl.setFont(ui_font(9.0, QFont.Medium))
        title_lbl.setStyleSheet('color: #8A827C; background: transparent; border: none;')
        lay.addWidget(title_lbl)

        val_lbl = QLabel('--')
        val_lbl.setFont(ui_font(14.5, QFont.Bold))
        val_lbl.setStyleSheet('color: #8A827C; background: transparent; border: none;')
        lay.addWidget(val_lbl)

        sub_lbl = QLabel(sub_text)
        sub_lbl.setFont(ui_font(8.5, QFont.Medium))
        sub_lbl.setStyleSheet('color: #A69D96; background: transparent; border: none;')
        lay.addWidget(sub_lbl)

        return card, val_lbl, sub_lbl

    def _build_ui(self):
        frame = FoxoRoundedWindowFrame(shadow_margin=18, border_radius=18)
        self._frame = frame
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(frame)

        sm = frame.SHADOW_MARGIN
        cl = QVBoxLayout(frame)
        cl.setContentsMargins(sm + 20, sm + 16, sm + 20, sm + 18)
        cl.setSpacing(12)

        # 标题栏：标题 + 模型/源胶囊 + 关闭按钮
        header = QHBoxLayout()
        header.setSpacing(10)

        title_lbl = QLabel(tr('翻译速度与效果测试'))
        title_lbl.setFont(ui_font(12.0, QFont.Bold))
        title_lbl.setStyleSheet('color: #1D1D1F; background: transparent;')
        header.addWidget(title_lbl)

        self.target_pill = QLabel(self._current_target_tag())
        self.target_pill.setFont(ui_font(9.0, QFont.Bold))
        self.target_pill.setStyleSheet(
            'color: #C46A00; background-color: #FAEBDD; border: 1px solid #F0C999; '
            'border-radius: 8px; padding: 3px 10px;'
        )
        header.addWidget(self.target_pill)
        header.addStretch(1)

        close_x = IconGhostButton('close', tr('关闭'))
        close_x.clicked.connect(self.reject)
        header.addWidget(close_x)
        cl.addLayout(header)

        # 三项核心性能指标卡片：首字延迟 / Token 速度 / 总耗时
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(10)

        is_ai = self._provider == 'ai'
        c1, self.ttft_value_label, self.ttft_sub_label = self._make_metric_card(
            tr('首字延迟 (TTFT)') if is_ai else tr('响应延迟'),
            tr('首字响应') if is_ai else tr('非流式接口'),
        )
        c2, self.speed_value_label, self.speed_sub_label = self._make_metric_card(
            tr('Token 速度'),
            tr('流式输出') if is_ai else tr('非流式接口'),
        )
        c3, self.total_value_label, self.total_sub_label = self._make_metric_card(
            tr('总耗时'),
            '',
        )
        metrics_row.addWidget(c1, 1)
        metrics_row.addWidget(c2, 1)
        metrics_row.addWidget(c3, 1)
        cl.addLayout(metrics_row)

        # 实时状态行
        self.status_label = QLabel('')
        self.status_label.setFont(ui_font(9.5, QFont.Medium))
        self.status_label.setStyleSheet('color: #8A827C; background: transparent;')
        self.status_label.setWordWrap(True)
        cl.addWidget(self.status_label)

        # 原文与译文预览卡
        preview = QFrame()
        preview.setObjectName('testPreviewCard')
        preview.setStyleSheet(
            'QFrame#testPreviewCard { background-color: #F9ECE6; border: 1px solid #EADAD3; border-radius: 12px; }'
        )
        p_lay = QVBoxLayout(preview)
        p_lay.setContentsMargins(14, 12, 14, 12)
        p_lay.setSpacing(6)

        src_hdr = QLabel(tr('原文 (日语)'))
        src_hdr.setFont(ui_font(9.0, QFont.Bold))
        src_hdr.setStyleSheet('color: #8A827C; background: transparent; border: none;')
        p_lay.addWidget(src_hdr)

        self.source_label = QLabel(self._text)
        self.source_label.setFont(ui_font(10.0, QFont.Medium))
        self.source_label.setStyleSheet('color: #57534E; background: transparent; border: none;')
        self.source_label.setWordWrap(True)
        self.source_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        p_lay.addWidget(self.source_label)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet('background-color: #EADAD3; border: none;')
        p_lay.addWidget(sep)

        dst_hdr = QLabel(tr('译文 (简体中文)'))
        dst_hdr.setFont(ui_font(9.0, QFont.Bold))
        dst_hdr.setStyleSheet('color: #8A827C; background: transparent; border: none;')
        p_lay.addWidget(dst_hdr)

        self.result_label = QLabel(tr('等待返回...'))
        self.result_label.setFont(ui_font(10.5, QFont.Bold))
        self.result_label.setStyleSheet('color: #8A827C; background: transparent; border: none;')
        self.result_label.setWordWrap(True)
        self.result_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        p_lay.addWidget(self.result_label)

        cl.addWidget(preview)

        # 底部操作按钮
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)

        self.retest_btn = AnimatedSecondaryButton(tr('重新测试'), variant='outline', radius=10)
        self.retest_btn.setFont(ui_font(10.0, QFont.Medium))
        self.retest_btn.setFixedHeight(36)
        self.retest_btn.setMinimumWidth(100)
        self.retest_btn.clicked.connect(self.start_test)
        btn_row.addWidget(self.retest_btn)

        self.close_btn = AnimatedPrimaryButton(tr('取消'), variant='primary', radius=10)
        self.close_btn.setFont(ui_font(10.0, QFont.Bold))
        self.close_btn.setFixedHeight(36)
        self.close_btn.setMinimumWidth(96)
        self.close_btn.clicked.connect(self._on_close_btn_clicked)
        btn_row.addWidget(self.close_btn)

        cl.addLayout(btn_row)

        self.setMinimumWidth(530)
        self.adjustSize()

    def _on_elapsed_tick(self):
        if self._closed or not self._running:
            return
        elapsed_s = max(0.0, time.perf_counter() - self._started_at)
        self.total_value_label.setText(f'{elapsed_s:.1f}s')

    def start_test(self):
        self.target_pill.setText(self._current_target_tag())
        if _is_thread_running(self._thread):
            return

        self._closed = False
        self._running = True
        self._run_token += 1
        tok = self._run_token
        is_ai = self._provider == 'ai'

        self.ttft_value_label.setText('--')
        self.ttft_value_label.setStyleSheet(tqss('color: #8A827C; background: transparent; border: none;'))
        self.speed_value_label.setText('--')
        self.speed_value_label.setStyleSheet(tqss('color: #8A827C; background: transparent; border: none;'))
        self.speed_sub_label.setText(tr('流式输出') if is_ai else tr('非流式接口'))
        self.total_value_label.setText('0.0s')
        self.total_value_label.setStyleSheet('color: #1D1D1F; background: transparent; border: none;')
        self.total_sub_label.setText('')
        self.status_label.setText(
            tr('正在请求翻译，等待首字响应...') if is_ai else tr('正在请求翻译接口...')
        )
        self.status_label.setStyleSheet(tqss('color: #8A827C; background: transparent;'))
        self.result_label.setText(tr('等待返回...'))
        self.result_label.setStyleSheet(tqss('color: #8A827C; background: transparent; border: none;'))

        self.retest_btn.setEnabled(False)
        self.close_btn.setText(tr('取消'))

        self._started_at = time.perf_counter()
        self._elapsed_timer.start()

        # parent=None 防止弹窗关闭释放时同步销毁仍在等待网络的后台线程
        thread = _TestTranslationThread(self._text, self._provider, parent=None)
        self._thread = thread
        self._retiring_threads.add(thread)

        def _on_first_token(ttft_ms, expected_tok=tok):
            if self._closed or expected_tok != self._run_token:
                return
            col = self._latency_color(ttft_ms)
            self.ttft_value_label.setText(self._format_ms(ttft_ms))
            self.ttft_value_label.setStyleSheet(f'color: {col}; background: transparent; border: none;')
            self.status_label.setText(tr('已收到首字，正在生成译文...'))
            self.status_label.setStyleSheet('color: #C46A00; background: transparent;')

        def _on_latency(model_name, ttft_ms, total_ms, expected_tok=tok):
            if self._closed or expected_tok != self._run_token:
                return
            self.ai_latency.emit(model_name, ttft_ms, total_ms)

        def _on_completed(res, expected_tok=tok):
            if self._closed or expected_tok != self._run_token:
                return
            self._running = False
            self._elapsed_timer.stop()
            self.retest_btn.setEnabled(True)
            self.close_btn.setText(tr('关闭'))

            if res.get('cancelled'):
                self.status_label.setText(tr('已取消测试'))
                self.status_label.setStyleSheet(tqss('color: #8A827C; background: transparent;'))
                return

            total_ms = res.get('total_ms')
            if total_ms is not None:
                self.total_value_label.setText(self._format_ms(total_ms))
                self.total_value_label.setStyleSheet('color: #1D1D1F; background: transparent; border: none;')

            if res.get('ok'):
                ttft_ms = res.get('ttft_ms')
                if ttft_ms is not None:
                    col = self._latency_color(ttft_ms)
                    self.ttft_value_label.setText(self._format_ms(ttft_ms))
                    self.ttft_value_label.setStyleSheet(f'color: {col}; background: transparent; border: none;')

                tps = res.get('tokens_per_sec')
                out_tok = res.get('output_tokens')
                is_est = res.get('tokens_estimated', True)
                if tps is not None and float(tps) > 0:
                    self.speed_value_label.setText(f'{float(tps):.1f} tok/s')
                    self.speed_value_label.setStyleSheet('color: #1F8E3D; background: transparent; border: none;')
                    if out_tok:
                        sub_txt = tr('估算 ({n} tok)', n=int(out_tok)) if is_est else tr('接口统计 ({n} tok)', n=int(out_tok))
                        self.speed_sub_label.setText(sub_txt)
                else:
                    self.speed_value_label.setText('--')
                    self.speed_value_label.setStyleSheet(tqss('color: #8A827C; background: transparent; border: none;'))
                    if not res.get('is_stream'):
                        self.speed_sub_label.setText(tr('非流式接口'))

                self.status_label.setText(tr('测试完成'))
                self.status_label.setStyleSheet('color: #1F8E3D; background: transparent;')
                self.result_label.setText(str(res.get('translated') or ''))
                self.result_label.setStyleSheet('color: #1D1D1F; background: transparent; border: none;')
            else:
                err_txt = str(res.get('error') or tr('接口未返回译文'))
                self.status_label.setText(tr('测试失败：{err}', err=err_txt))
                self.status_label.setStyleSheet('color: #D70015; background: transparent;')
                self.result_label.setText(err_txt)
                self.result_label.setStyleSheet('color: #D70015; background: transparent; border: none;')

        def _on_finished(th=thread):
            self._retiring_threads.discard(th)
            if self._thread is th:
                self._thread = None
            th.deleteLater()

        thread.first_token.connect(_on_first_token)
        thread.latency.connect(_on_latency)
        thread.completed.connect(_on_completed)
        thread.finished.connect(_on_finished)
        thread.start()

    def cancel_active(self):
        self._closed = True
        self._running = False
        self._elapsed_timer.stop()
        if _is_thread_running(self._thread):
            self._thread.cancel()

    def _on_close_btn_clicked(self):
        self.reject()

    def reject(self):
        self.cancel_active()
        super().reject()

    def closeEvent(self, event):
        self.cancel_active()
        super().closeEvent(event)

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
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)


class _UpdateCheckThread(QThread):
    """后台线程检查 GitHub 官方源与镜像源更新，避免阻塞 Qt 主线程"""
    checked = Signal(object)

    def __init__(self, repo=None, parent=None):
        super().__init__(parent)
        self._repo = repo

    def run(self):
        try:
            info = check_for_updates(repo=self._repo)
        except Exception as e:
            info = UpdateInfo(
                status='error',
                current_version=__version__,
                release_notes=get_local_release_notes(),
                error=str(e),
            )
        self.checked.emit(info)


class _UpdateDownloadThread(QThread):
    """后台线程流式下载更新安装包，支持取消与镜像回退"""
    progress = Signal(int, int, str)
    finished_ok = Signal(str, str)
    failed = Signal(str)

    def __init__(
        self,
        asset_url,
        dest_dir,
        asset_name='',
        preferred_mirror='',
        prefer_mirror_first=False,
        parent=None,
    ):
        super().__init__(parent)
        self._asset_url = asset_url
        self._dest_dir = dest_dir
        self._asset_name = asset_name
        self._preferred_mirror = preferred_mirror
        self._prefer_mirror_first = bool(prefer_mirror_first)
        self._cancel_event = threading.Event()

    def cancel(self):
        self._cancel_event.set()

    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def run(self):
        try:
            path, src_label = download_update_asset(
                self._asset_url,
                self._dest_dir,
                asset_name=self._asset_name,
                preferred_mirror=self._preferred_mirror,
                prefer_mirror_first=self._prefer_mirror_first,
                progress_cb=lambda done, total, src: self.progress.emit(int(done), int(total), str(src or '')),
                cancel_event=self._cancel_event,
            )
            self.finished_ok.emit(path, src_label)
        except Exception as e:
            self.failed.emit(str(e))


class _OcrModelDownloadThread(QThread):
    """后台线程流式下载 PP-OCRv5 日文增强识别模型，避免阻塞 Qt 主线程"""
    progress = Signal(int, int)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cancel_event = threading.Event()

    def cancel(self):
        self._cancel_event.set()

    def run(self):
        try:
            onnx_path, _ = download_japan_rec_model(
                progress_cb=lambda done, total: self.progress.emit(int(done), int(total)),
                cancel_event=self._cancel_event,
            )
            self.finished_ok.emit(str(onnx_path))
        except Exception as e:
            self.failed.emit(str(e))


def _mix_color(c1: QColor, c2: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, float(t)))
    return QColor(
        int(round(c1.red() + (c2.red() - c1.red()) * t)),
        int(round(c1.green() + (c2.green() - c1.green()) * t)),
        int(round(c1.blue() + (c2.blue() - c1.blue()) * t)),
        int(round(c1.alpha() + (c2.alpha() - c1.alpha()) * t)),
    )


class _FlatPresetRowDelegate(QStyledItemDelegate):
    """暖瓷扁平卡片行代理（展示预设名 + 模型胶囊 + 接口短地址 + 右侧选中对勾）"""

    ROW_HEIGHT = 52

    def sizeHint(self, option, index):
        return QSize(max(160, option.rect.width()), self.ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        row = index.row()
        parent = self.parent()
        total = parent.rowCount() if hasattr(parent, 'rowCount') else 0
        is_sel = bool(option.state & QStyle.State_Selected) or (
            hasattr(parent, 'currentRow') and parent.currentRow() == row
        )
        is_hov = bool(option.state & QStyle.State_MouseOver)

        if hasattr(parent, 'row_hover_progress') and hasattr(parent, 'row_select_progress'):
            h = parent.row_hover_progress(row, fallback=1.0 if is_hov else 0.0)
            s = parent.row_select_progress(row, fallback=1.0 if is_sel else 0.0)
        else:
            h = 1.0 if is_hov else 0.0
            s = 1.0 if is_sel else 0.0

        card = QRectF(option.rect).adjusted(2.0, 2.0, -2.0, -2.0)
        radius = 10.0

        # 卡片底色与选中态描边
        bg = _mix_color(tcol((243, 227, 220), 0), tcol((243, 227, 220), 235), h)
        bg = _mix_color(bg, tcol((253, 248, 245), 255), s)
        painter.setBrush(QBrush(bg))
        if s > 0.01:
            border_col = QColor('#FF9500')
            border_col.setAlpha(int(round(255 * s)))
            painter.setPen(QPen(border_col, 1.25))
        else:
            painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(card, radius, radius)

        # 左侧暖橙指示胶囊
        if s > 0.01:
            ind_col = QColor('#FF9500')
            ind_col.setAlpha(int(round(255 * s)))
            ind_h = 12.0 + 14.0 * s
            ind_rect = QRectF(
                card.left() + 6.0,
                card.center().y() - ind_h / 2.0,
                3.0,
                ind_h,
            )
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(ind_col))
            painter.drawRoundedRect(ind_rect, 1.5, 1.5)

        model_ref = index.model()
        name_text = str(index.data(Qt.DisplayRole) or '')
        model_text = str(model_ref.index(row, 1).data(Qt.DisplayRole) or '') if model_ref is not None else ''
        url_text = str(model_ref.index(row, 2).data(Qt.DisplayRole) or '') if model_ref is not None else ''

        text_left = card.left() + 16.0
        content_right = card.right() - 36.0
        avail_w = max(40, int(content_right - text_left))

        # 第一行：预设名 + 内联模型胶囊
        name_font = ui_font(9.8, QFont.Bold if s >= 0.5 else QFont.Medium)
        painter.setFont(name_font)
        fm_name = painter.fontMetrics()
        max_name_w = max(60, int(avail_w * 0.54)) if model_text else avail_w
        elided_name = fm_name.elidedText(name_text, Qt.ElideRight, max_name_w)
        drawn_name_w = min(max_name_w, fm_name.horizontalAdvance(elided_name))
        painter.setPen(QPen(QColor('#1D1D1F')))
        painter.drawText(
            QRectF(text_left, card.top() + 6.0, float(drawn_name_w + 4), 20.0),
            Qt.AlignVCenter | Qt.AlignLeft,
            elided_name,
        )

        if model_text:
            pill_x = text_left + drawn_name_w + 8.0
            max_pill_w = content_right - pill_x
            if max_pill_w >= 44.0:
                pill_font = ui_font(8.3, QFont.Medium)
                painter.setFont(pill_font)
                fm_pill = painter.fontMetrics()
                elided_model = fm_pill.elidedText(model_text, Qt.ElideRight, max(16, int(max_pill_w - 14.0)))
                pill_w = min(max_pill_w, float(fm_pill.horizontalAdvance(elided_model)) + 14.0)
                pill_rect = QRectF(pill_x, card.top() + 7.0, pill_w, 18.0)
                pill_bg = _mix_color(tcol('#EDE0D9'), tcol('#FAEBDD'), s)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QBrush(pill_bg))
                painter.drawRoundedRect(pill_rect, 6.0, 6.0)
                pill_fg = _mix_color(QColor('#57534E'), QColor('#C46A00'), s)
                painter.setPen(QPen(pill_fg))
                painter.drawText(pill_rect, Qt.AlignCenter, elided_model)

        # 第二行：精简接口地址
        if url_text:
            url_font = ui_font(8.5, QFont.Medium)
            painter.setFont(url_font)
            elided_url = painter.fontMetrics().elidedText(url_text, Qt.ElideRight, avail_w)
            painter.setPen(QPen(tcol('#8A827C')))
            painter.drawText(
                QRectF(text_left, card.top() + 26.0, float(avail_w), 16.0),
                Qt.AlignVCenter | Qt.AlignLeft,
                elided_url,
            )

        # 右侧暖橙选中对勾徽标
        if s > 0.01:
            cx = card.right() - 18.0
            cy = card.center().y()
            chk_scale = 0.65 + 0.35 * s
            painter.save()
            painter.translate(cx, cy)
            painter.scale(chk_scale, chk_scale)
            chk_bg = QColor('#FF9500')
            chk_bg.setAlpha(int(round(255 * s)))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(chk_bg))
            painter.drawEllipse(QPointF(0.0, 0.0), 9.0, 9.0)

            chk_fg = QColor('#FFFFFF')
            chk_fg.setAlpha(int(round(255 * s)))
            painter.setPen(QPen(chk_fg, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            painter.drawLine(QPointF(-3.8, 0.2), QPointF(-1.1, 3.0))
            painter.drawLine(QPointF(-1.1, 3.0), QPointF(4.0, -2.8))
            painter.restore()

        # 非悬停/选中相邻行之间的内嵌细分割线
        if total > 0 and row < total - 1:
            next_h = parent.row_hover_progress(row + 1) if hasattr(parent, 'row_hover_progress') else 0.0
            next_s = parent.row_select_progress(row + 1) if hasattr(parent, 'row_select_progress') else 0.0
            if max(h, s, next_h, next_s) < 0.15:
                painter.setPen(QPen(tcol((234, 218, 211), 145), 1.0))
                line_y = float(option.rect.bottom()) + 0.5
                painter.drawLine(QPointF(text_left, line_y), QPointF(card.right() - 12.0, line_y))

        painter.restore()


class _FlatPresetTableWidget(QTableWidget):
    """极简扁平化 AI 快捷预设选择器（兼容 QTableWidget 选中/点击接口与 60fps 行级动效）"""

    def __init__(self, rows: int, cols: int = 3, parent=None):
        super().__init__(rows, cols, parent)
        self._hover_row = -1
        self._row_hover_p: dict[int, float] = {}
        self._row_select_p: dict[int, float] = {}

        self.setItemDelegate(_FlatPresetRowDelegate(self))
        self.setMouseTracking(True)
        if self.viewport() is not None:
            self.viewport().setMouseTracking(True)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._step_row_anims)

        self.currentCellChanged.connect(lambda *_a: self._start_or_snap())
        self.itemSelectionChanged.connect(self._start_or_snap)

    def row_hover_progress(self, row: int, fallback: float = 0.0) -> float:
        if row in self._row_hover_p:
            return self._row_hover_p[row]
        return 1.0 if row == self._hover_row else fallback

    def row_select_progress(self, row: int, fallback: float = 0.0) -> float:
        if row in self._row_select_p:
            return self._row_select_p[row]
        return 1.0 if row == self.currentRow() else fallback

    def sync_immediate(self):
        self._anim_timer.stop()
        cur = self.currentRow()
        n = self.rowCount()
        self._row_hover_p = {r: (1.0 if r == self._hover_row else 0.0) for r in range(n)}
        self._row_select_p = {r: (1.0 if r == cur else 0.0) for r in range(n)}
        if self.viewport() is not None:
            self.viewport().update()

    def _start_or_snap(self):
        profile = current_motion_profile()
        if is_headless_or_hidden(self) or not self.isVisible() or profile.selection_ms <= 0:
            self.sync_immediate()
            return
        if not self._anim_timer.isActive():
            self._anim_timer.start()

    def _step_row_anims(self):
        profile = current_motion_profile()
        hover_step = 16.0 / max(40.0, float(profile.hover_ms))
        select_step = 16.0 / max(60.0, float(profile.selection_ms))
        cur = self.currentRow()
        n = self.rowCount()
        dirty = False
        active_rows = set(self._row_hover_p.keys()) | set(self._row_select_p.keys())
        if 0 <= self._hover_row < n:
            active_rows.add(self._hover_row)
        if 0 <= cur < n:
            active_rows.add(cur)

        for r in list(active_rows):
            if r < 0 or r >= n:
                self._row_hover_p.pop(r, None)
                self._row_select_p.pop(r, None)
                continue
            ht = 1.0 if r == self._hover_row else 0.0
            hc = self._row_hover_p.get(r, 0.0)
            if abs(ht - hc) <= 0.005:
                self._row_hover_p[r] = ht
                if ht == 0.0:
                    self._row_hover_p.pop(r, None)
            else:
                self._row_hover_p[r] = hc + (ht - hc) * min(1.0, hover_step * 2.2)
                dirty = True

            st = 1.0 if r == cur else 0.0
            sc = self._row_select_p.get(r, 0.0)
            if abs(st - sc) <= 0.005:
                self._row_select_p[r] = st
                if st == 0.0:
                    self._row_select_p.pop(r, None)
            else:
                self._row_select_p[r] = sc + (st - sc) * min(1.0, select_step * 2.4)
                dirty = True

        if self.viewport() is not None:
            self.viewport().update()
        if not dirty:
            self._anim_timer.stop()

    def viewportEvent(self, event):
        etype = event.type()
        if etype in (QEvent.MouseMove, QEvent.HoverMove):
            pos = event.position().toPoint() if hasattr(event, 'position') else event.pos()
            idx = self.indexAt(pos)
            new_row = idx.row() if idx.isValid() else -1
            if new_row != self._hover_row:
                self._hover_row = new_row
                self._start_or_snap()
        elif etype in (QEvent.Leave, QEvent.HoverLeave):
            if self._hover_row != -1:
                self._hover_row = -1
                self._start_or_snap()
        return super().viewportEvent(event)


class _PackBuildThread(QThread):
    """后台运行专属游戏词库包 AI 制作流程，支持实时进度与立即中断"""

    progress = Signal(int, int, str, dict)
    finished_result = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        game_name: str,
        ai_cfg: dict,
        translation_source: str,
        tier: str = 'standard',
        enable_search: bool = True,
        reference_text: str = '',
        src_lang: str = 'ja',
        dest_lang: str = 'zh-CN',
        update_pack_id: str = '',
        parent=None,
    ):
        super().__init__(parent)
        self._game_name = str(game_name or '').strip()
        self._ai_cfg = dict(ai_cfg or {})
        self._translation_source = str(translation_source or 'ai')
        self._tier = str(tier or 'standard')
        self._enable_search = bool(enable_search)
        self._reference_text = str(reference_text or '')
        self._src_lang = str(src_lang or 'ja')
        self._dest_lang = str(dest_lang or 'zh-CN')
        self._update_pack_id = str(update_pack_id or '').strip()
        self._cancel_event = threading.Event()

    def cancel(self):
        abort_cancel_event(self._cancel_event)

    def run(self):
        try:
            if self._update_pack_id:
                res = update_game_pack_with_ai(
                    pack_id=self._update_pack_id,
                    ai_cfg=self._ai_cfg,
                    translation_source=self._translation_source,
                    enable_search=self._enable_search,
                    reference_text=self._reference_text,
                    cancel_event=self._cancel_event,
                    on_progress=lambda step, total, msg, usage: self.progress.emit(step, total, msg, usage),
                )
            else:
                res = build_game_pack_with_ai(
                    game_name=self._game_name,
                    ai_cfg=self._ai_cfg,
                    translation_source=self._translation_source,
                    tier=self._tier,
                    enable_search=self._enable_search,
                    reference_text=self._reference_text,
                    src_lang=self._src_lang,
                    dest_lang=self._dest_lang,
                    cancel_event=self._cancel_event,
                    on_progress=lambda step, total, msg, usage: self.progress.emit(step, total, msg, usage),
                )
            self.finished_result.emit(res)
        except Exception as e:
            self.failed.emit(str(e))


class _PackCatalogCheckThread(QThread):
    """后台线程拉取在线词库清单 manifest.json，避免阻塞 UI 主线程"""

    checked = Signal(object)

    def __init__(self, source=None, parent=None):
        super().__init__(parent)
        self._source = source
        self._cancel_event = threading.Event()

    def cancel(self):
        abort_cancel_event(self._cancel_event)

    def run(self):
        try:
            res = fetch_pack_catalog(source=self._source, cancel_event=self._cancel_event)
        except Exception as e:
            res = PackCatalogResult(status='error', error=str(e))
        if not self._cancel_event.is_set():
            self.checked.emit(res)


class _PackSyncThread(QThread):
    """后台线程执行单个或批量在线词库下载、三方智能合并或重置原版"""

    progress = Signal(int, int, str)
    finished_results = Signal(list, list)

    def __init__(self, tasks, source=None, preferred_source_key: str = '', parent=None):
        super().__init__(parent)
        self._tasks = list(tasks or [])
        self._source = source
        self._preferred_source_key = str(preferred_source_key or '').strip()
        self._cancel_event = threading.Event()

    def cancel(self):
        abort_cancel_event(self._cancel_event)

    def run(self):
        results = []
        errors = []
        total = len(self._tasks)
        for idx, (remote_item, mode) in enumerate(self._tasks, start=1):
            if self._cancel_event.is_set():
                break
            self.progress.emit(idx, total, remote_item.name)
            try:
                res = download_and_install_pack(
                    remote_item=remote_item,
                    source=self._source,
                    mode=mode,
                    preferred_source_key=self._preferred_source_key,
                    cancel_event=self._cancel_event,
                )
                results.append(res)
            except Exception as e:
                errors.append(f'{remote_item.name}: {e}')
        self.finished_results.emit(results, errors)


class SettingsPanel(QFrame):
    ai_latency = Signal(str, int, int)
    update_install_requested = Signal(str)
    update_available_noticed = Signal(object)
    hotkeys_changed = Signal()
    hotkey_capture_toggled = Signal(bool)
    relaunch_admin_requested = Signal()
    packs_changed = Signal()
    recording_mode_changed = Signal(bool)

    _CTRL_COL_W = 280
    _FORM_LABEL_W = 86

    def __init__(self, parent=None, on_back=None, logo_icon=None, embedded: bool = False):
        super().__init__(parent)
        self._embedded = bool(embedded)
        self._on_back_callback = on_back
        self._logo_icon = logo_icon
        self._model_fetch_thread = None
        self._model_fetch_token = 0
        self._retiring_threads = set()
        self._test_thread = None
        self._update_check_thread = None
        self._update_download_thread = None
        self._ocr_model_download_thread = None
        self._pack_build_thread = None
        self._pack_catalog_thread = None
        self._pack_sync_thread = None
        self._packs_sub_tab = 'installed'
        self._pack_catalog = load_cached_catalog()
        self._pack_updates = compute_pack_updates(self._pack_catalog) if self._pack_catalog is not None else {}
        self._pack_catalog_checking = False
        self._pack_syncing = False
        self._online_pack_search_cache = ''
        self._pack_build_mode = 'builtin'
        self._pack_build_tier = 'standard'
        self._pack_enable_search = True
        self._pack_game_name_cache = ''
        self._pack_ref_cache = ''
        self._pack_known_ids = set()
        self._reset_pack_tab_refs()
        self._update_info = None
        self._update_checking = False
        self._update_downloading = False
        self._ocr_model_status_label = None
        self._ocr_model_btn = None
        self._about_widgets = {}
        self._hotkey_rows = {}
        self._hotkey_status_map = {}
        self.setObjectName('settingsPanel')
        # 与主窗口同样的无残影配置：避免 Windows 下透明窗口背景与 QSS 渐变合成残影
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.setFont(ui_font(10.0, QFont.Medium))
        self.setStyleSheet('''
            QFrame#settingsPanel QLabel { background: transparent; }
            QFrame#settingsPanel QComboBox {
                combobox-popup: 0;
                padding: 7px 30px 7px 12px; border: 1px solid #DECBC2; border-radius: 8px;
                background: #F9ECE6; color: #1D1D1F; font-size: 10pt;
            }
            QFrame#settingsPanel QComboBox:hover { border-color: #CBB5AA; background: #F3E3DC; }
            QFrame#settingsPanel QComboBox:focus { border: 1.5px solid #FF9500; background: #FDF8F5; }
            QFrame#settingsPanel QComboBox QLineEdit {
                padding: 0px; border: none; border-radius: 0px;
                background: transparent; color: #1D1D1F; font-size: 10pt;
            }
            QFrame#settingsPanel QComboBox QLineEdit:focus { border: none; background: transparent; }
            QFrame#settingsPanel QComboBox::drop-down { border: none; width: 26px; background: transparent; }
            QFrame#settingsPanel QComboBox::down-arrow {
                image: none; border: none; width: 0px; height: 0px;
            }
            QFrame#settingsPanel QComboBox QAbstractItemView {
                background: transparent;
                color: #1D1D1F;
                border: none;
                padding: 0px;
                selection-background-color: transparent;
                selection-color: #C46A00;
                outline: 0;
            }
            QFrame#settingsPanel QComboBox QAbstractItemView QWidget {
                background: transparent;
                color: #1D1D1F;
            }
            QFrame#settingsPanel QLineEdit {
                padding: 8px 12px; border: 1px solid #DECBC2; border-radius: 8px;
                background: #F9ECE6; color: #1D1D1F; font-size: 10pt;
            }
            QFrame#settingsPanel QLineEdit:hover { border-color: #CBB5AA; background: #F3E3DC; }
            QFrame#settingsPanel QLineEdit:focus { border: 1.5px solid #FF9500; background: #FDF8F5; }
            QFrame#settingsPanel QCheckBox { color: #57534E; spacing: 8px; font-size: 10pt; }
            QFrame#settingsPanel QCheckBox::indicator {
                width: 17px; height: 17px; border-radius: 5px;
                border: 1.5px solid #DECBC2; background: #F9ECE6;
            }
            QFrame#settingsPanel QCheckBox::indicator:checked {
                border-color: #FF9500; background: #FF9500;
            }
            QFrame#settingsPanel QCheckBox::indicator:hover {
                border-color: #FF9500;
            }
            QFrame#settingsPanel QRadioButton { color: #57534E; spacing: 7px; }
            QFrame#settingsPanel QRadioButton::indicator {
                width: 14px; height: 14px; border-radius: 9px;
                border: 2px solid #DECBC2; background: #F9ECE6;
            }
            QFrame#settingsPanel QRadioButton::indicator:hover {
                border-color: #FF9500;
            }
            QFrame#settingsPanel QRadioButton::indicator:checked {
                width: 8px; height: 8px; border-radius: 9px;
                border: 5px solid #FF9500; background: #FFFDFC;
            }
            QFrame#settingsPanel QPushButton#cardBtn {
                background: #F9ECE6; border: 1px solid #EADAD3;
                border-radius: 12px; padding: 14px 16px;
            }
            QFrame#settingsPanel QPushButton#cardBtn:hover {
                border-color: #CBB5AA; background: #F3E3DC;
            }
        ''')

        self._provider_btns = {}
        self._nav_buttons = {}
        self._nav_indicator = None
        self._nav_frame = None
        self._scroll_ctrl = None
        self._cascade = CascadeEntranceController(self)
        self._cache_size_label = None
        self._clear_cache_btn = None
        self._clear_current_cache_btn = None
        self._recording_mode_switch = None
        self._dev_recording_status_label = None
        self._dev_log_stats_label = None
        self._dev_export_log_btn = None
        self._dev_open_log_btn = None
        self._dev_clear_log_btn = None
        self._dev_log_limit_slider = None
        self._current_tab = 'provider'
        self._settings_mode = config.get('settings_mode', 'simple')
        if self._settings_mode not in ('simple', 'pro'):
            self._settings_mode = 'simple'
        self.current_provider = 'ai'
        if config.get('translation_source') in ('mymemory', 'google_free', '', None):
            config['translation_source'] = 'ai'

        self._build_ui()
        apply_theme_to_widget_tree(self)

    def showEvent(self, event):
        super().showEvent(event)
        if self._current_tab == 'perf':
            self._refresh_cache_stats()
        elif self._current_tab == 'developer':
            self._refresh_log_stats()
        if self._nav_indicator is not None:
            self._nav_indicator.sync_immediate()

    def paintEvent(self, event):
        """SettingsPanel 的 paintEvent：嵌入主窗时透出统一暖米白底，独立展示时自绘圆角渐变。"""
        if getattr(self, '_embedded', False):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(self.rect(), QBrush(QColor(0, 0, 0, 0)))
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setBrush(QBrush(tcol('#FFF4F0')))
        p.setPen(QPen(QColor(186, 166, 156, 110), 1))
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 22, 22)
        p.end()

    def _build_ui(self):
        main_hbox = QHBoxLayout(self)
        main_hbox.setContentsMargins(0 if self._embedded else 1, 0 if self._embedded else 1, 0 if self._embedded else 1, 0 if self._embedded else 1)
        main_hbox.setSpacing(0)

        # ============== 左侧导航 ==============
        nav_frame = QFrame()
        nav_frame.setObjectName('navFrame')
        nav_frame.setFixedWidth(182)
        if self._embedded:
            nav_frame.setStyleSheet('''
                QFrame#navFrame {
                    background: transparent;
                    border-right: 1px solid #EADAD3;
                }
            ''')
        else:
            nav_frame.setStyleSheet('''
                QFrame#navFrame {
                    background: #FFF4F0;
                    border-top-left-radius: 21px;
                    border-bottom-left-radius: 21px;
                    border-right: 1px solid #EADAD3;
                }
            ''')
        self._nav_frame = nav_frame
        self._nav_indicator = FloatingNavIndicator(nav_frame)

        nav_lay = QVBoxLayout(nav_frame)
        self._nav_layout = nav_lay
        nav_lay.setContentsMargins(14, 14 if self._embedded else 18, 14, 16)
        nav_lay.setSpacing(5)

        if not self._embedded:
            back_btn = AnimatedSecondaryButton(tr('← 返回'), variant='ghost', radius=8)
            back_btn.setFont(ui_font(10.0, QFont.Bold))
            back_btn.setFixedHeight(34)
            back_btn.clicked.connect(lambda: self._on_back_callback() if self._on_back_callback else self.hide())
            nav_lay.addWidget(back_btn)

            nav_lay.addSpacing(8)

            nav_brand_row = QHBoxLayout()
            nav_brand_row.setContentsMargins(6, 0, 4, 0)
            nav_brand_row.setSpacing(8)
            nav_logo_lbl = QLabel()
            if self._logo_icon is not None and not self._logo_icon.isNull():
                nav_logo_lbl.setPixmap(self._logo_icon.pixmap(26, 26))
            nav_logo_lbl.setAlignment(Qt.AlignCenter)
            nav_logo_lbl.setStyleSheet('background: transparent;')
            nav_brand_row.addWidget(nav_logo_lbl)
            nl_txt = QLabel(tr('Foxo'))
            nl_txt.setFont(ui_font(13.0, QFont.Bold))
            nl_txt.setStyleSheet('color: #1D1D1F; background: transparent;')
            nav_brand_row.addWidget(nl_txt)
            nav_brand_row.addStretch()
            nav_lay.addLayout(nav_brand_row)

            nav_lay.addSpacing(10)

        # 导航项（AnimatedNavButton 60fps 动效 + 浮动滑行背景指示器）
        for key, text in [
            ('provider', tr('翻译源')),
            ('packs', tr('词库包')),
            ('ui', tr('界面')),
            ('perf', tr('性能')),
            ('hotkeys', tr('快捷键')),
            ('about', tr('关于')),
            ('developer', tr('开发者')),
        ]:
            btn = AnimatedNavButton(key, text)
            btn.set_external_indicator(True)
            btn.clicked.connect(lambda k=key: self._switch_tab(k))
            self._nav_buttons[key] = btn
            nav_lay.addWidget(btn)
        self._sync_developer_nav_visibility()
        self._sync_packs_nav_badge()
        self._nav_indicator.lower()

        nav_lay.addStretch()

        mode_sep = QFrame()
        mode_sep.setFixedHeight(1)
        mode_sep.setStyleSheet('background: #EADAD3;')
        nav_lay.addWidget(mode_sep)
        nav_lay.addSpacing(4)

        self._mode_seg_control = AnimatedSegmentedControl(
            [('simple', tr('简约')), ('pro', tr('专业'))],
            current_key=self._settings_mode,
            height=34,
            font_size=9.2,
            radius=9.0,
        )
        self._mode_seg_control.setToolTip(
            tr('切换设置模式：简约模式仅保留常用设置，专业模式显示全部底层参数')
        )
        self._mode_seg_control.changed.connect(self._on_settings_mode_changed)
        nav_lay.addWidget(self._mode_seg_control)

        # 恢复默认按钮
        reset_btn = AnimatedSecondaryButton(tr('恢复默认'), variant='danger_ghost', radius=9)
        reset_btn.setFont(ui_font(9.5, QFont.Bold))
        reset_btn.setFixedHeight(34)
        reset_btn.clicked.connect(self._on_factory_reset)
        self._reset_btn = reset_btn
        nav_lay.addWidget(reset_btn)

        main_hbox.addWidget(nav_frame)

        # ============== 右侧内容区（滚动，绝不纵向挤压） ==============
        scroll = QScrollArea()
        scroll.setObjectName('settingsScroll')
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet('''
            QScrollArea#settingsScroll {
                background: transparent;
                border: none;
            }
        ''')
        self._scroll = scroll

        content_frame = QFrame()
        content_frame.setObjectName('settingsContentFrame')
        content_frame.setStyleSheet('QFrame#settingsContentFrame { background: transparent; }')
        content_frame.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.MinimumExpanding)
        self._content_frame = content_frame
        content_lay = QVBoxLayout(content_frame)
        content_lay.setSizeConstraint(QLayout.SetMinimumSize)
        content_lay.setContentsMargins(28, 18, 28, 24)
        content_lay.setSpacing(12)

        # 标题栏 + 一致副标题
        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        title_col.setContentsMargins(0, 0, 0, 2)

        self.tab_title = QLabel(tr('常规'))
        self.tab_title.setFont(ui_font(16.0, QFont.Bold))
        self.tab_title.setStyleSheet('color: #1D1D1F; letter-spacing: 0.5px;')
        title_col.addWidget(self.tab_title)

        self.tab_subtitle = QLabel('')
        self.tab_subtitle.setFont(ui_font(9.5, QFont.Medium))
        self.tab_subtitle.setStyleSheet('color: #8A827C;')
        self.tab_subtitle.setWordWrap(True)
        title_col.addWidget(self.tab_subtitle)

        content_lay.addLayout(title_col)

        # 动态内容堆叠
        self.content_container = QVBoxLayout()
        self.content_container.setSpacing(10)
        content_lay.addLayout(self.content_container, 1)

        scroll.setWidget(content_frame)
        self._scroll_ctrl = attach_smooth_scroll(scroll)
        main_hbox.addWidget(scroll, 1)

        # 默认打开翻译源页（填 API Key / 选词库包一步到位）
        self._switch_tab('provider')

    # ============== 导航切换 ==============

    @staticmethod
    def _clear_layout(layout):
        """递归彻底清理布局中的所有控件与子布局，杜绝残影叠字"""
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                SettingsPanel._clear_layout(item.layout())

    def _is_pro_mode(self) -> bool:
        return self._settings_mode == 'pro'

    def _sync_developer_nav_visibility(self):
        dev_btn = self._nav_buttons.get('developer')
        if dev_btn is not None:
            dev_btn.setVisible(self._is_pro_mode())

    def set_settings_mode(self, mode_key, animate=True):
        if mode_key not in ('simple', 'pro'):
            mode_key = 'simple'
        self._settings_mode = mode_key
        if hasattr(self, '_mode_seg_control') and self._mode_seg_control is not None:
            if self._mode_seg_control.current_key() != mode_key:
                self._mode_seg_control.set_current(mode_key, animate=animate)
        config['settings_mode'] = mode_key
        save_config(config)
        self._sync_developer_nav_visibility()
        if not self._is_pro_mode() and self._current_tab == 'developer':
            self._current_tab = 'provider'
        self._switch_tab(self._current_tab)

    def _on_settings_mode_changed(self, mode_key):
        self.set_settings_mode(mode_key, animate=True)

    def trigger_tab_entrance(self, start_opacity: float = 0.0):
        if not hasattr(self, '_cascade') or self._cascade is None:
            return
        targets = []
        if hasattr(self, 'tab_title') and self.tab_title is not None:
            targets.append(self.tab_title)
        if hasattr(self, 'content_container') and self.content_container is not None:
            for i in range(self.content_container.count()):
                item = self.content_container.itemAt(i)
                w = item.widget() if item is not None else None
                if w is not None:
                    targets.append(w)
        self._cascade.animate_targets(targets, start_opacity=start_opacity)

    def _switch_tab(self, tab_key):
        self._current_tab = tab_key
        animate = self.isVisible()
        for k, btn in self._nav_buttons.items():
            btn.set_selected(k == tab_key, animate=animate)
        if hasattr(self, '_nav_indicator') and self._nav_indicator is not None:
            target_nav = self._nav_buttons.get(tab_key)
            if target_nav is not None:
                self._nav_indicator.move_to(target_nav, animate=animate)
        if hasattr(self, '_cascade') and self._cascade is not None:
            self._cascade.cancel()
        if hasattr(self, '_scroll_ctrl') and self._scroll_ctrl is not None:
            self._scroll_ctrl.stop_and_sync()
        self.cancel_hotkey_recording()
        self._cache_size_label = None
        self._clear_cache_btn = None
        self._clear_current_cache_btn = None
        self._recording_mode_switch = None
        self._dev_recording_status_label = None
        self._dev_log_stats_label = None
        self._dev_export_log_btn = None
        self._dev_open_log_btn = None
        self._dev_clear_log_btn = None
        self._dev_log_limit_slider = None
        self._ocr_model_status_label = None
        self._ocr_model_btn = None
        self._about_widgets = {}
        self._hotkey_rows = {}
        self._reset_pack_tab_refs()
        self._clear_layout(self.content_container)

        is_pro = self._is_pro_mode()
        subtitles = {
            'provider': tr('配置 AI 兼容接口与快捷预设'),
            'packs': tr('切换游戏专属词库包、在线浏览与更新官方词库，或制作自定义游戏词库'),
            'ui': (
                tr('调整原位覆盖层外观、边距与位置容差')
                if is_pro else tr('调整原位覆盖层外观、字号与界面动效')
            ),
            'perf': (
                tr('调优 DXGI 截屏、OCR 引擎、脏矩形检测与段落合并')
                if is_pro else tr('选择常用截屏与 OCR 引擎，更多底层参数请切换至专业模式')
            ),
            'hotkeys': tr('自定义全局快捷键；开启自动翻译时按键翻译失效，关闭后按键翻译激活'),
            'about': tr('版本信息、作者主页与自动检查更新'),
            'developer': tr('录屏演示模式、日志导出、调试信息与恢复出厂配置'),
        }
        self.tab_subtitle.setText(subtitles.get(tab_key, ''))

        if tab_key == 'provider':
            self.tab_title.setText(tr('翻译源'))
            self._build_provider_tab()
        elif tab_key == 'packs':
            self.tab_title.setText(tr('词库包'))
            self._build_packs_tab()
        elif tab_key == 'perf':
            self.tab_title.setText(tr('性能'))
            self._build_perf_tab()
        elif tab_key == 'hotkeys':
            self.tab_title.setText(tr('快捷键'))
            self._build_hotkeys_tab()
        elif tab_key == 'about':
            self.tab_title.setText(tr('关于'))
            self._build_about_tab()
        elif tab_key == 'developer':
            self.tab_title.setText(tr('开发者'))
            self._build_developer_tab()
        else:
            self.tab_title.setText(tr('界面'))
            self._build_ui_tab()

        if hasattr(self, '_content_frame'):
            self._content_frame.updateGeometry()
            self._content_frame.adjustSize()
        if hasattr(self, '_scroll'):
            self._scroll.verticalScrollBar().setValue(0)
        if hasattr(self, '_scroll_ctrl') and self._scroll_ctrl is not None:
            self._scroll_ctrl.stop_and_sync()
        apply_theme_to_widget_tree(self)
        if animate:
            self.trigger_tab_entrance(start_opacity=0.0)

    def _make_card(self):
        """创建无外框的透明分组容器，兼容测试与旧引用"""
        return AnimatedSettingCard(show_indicator=False)

    def _add_toggle_row(
        self,
        layout,
        title: str,
        checked: bool,
        on_toggle,
        desc: str = '',
        enabled: bool = True,
        tooltip: str = '',
        divider: bool = False,
    ):
        """Rino 风格双列开关行：左列标题与紧贴说明，右列严格对齐拨动开关"""
        if divider:
            div = QFrame()
            div.setFixedHeight(1)
            div.setStyleSheet('background: #EADAD3; border: none;')
            layout.addWidget(div)

        row_w = QWidget()
        row_w.setStyleSheet('background: transparent;')
        row = QHBoxLayout(row_w)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(16)

        txt_col = QVBoxLayout()
        txt_col.setContentsMargins(0, 0, 0, 0)
        txt_col.setSpacing(2)

        t_lbl = QLabel(title)
        t_lbl.setFont(ui_font(10.0, QFont.Medium))
        t_lbl.setStyleSheet('color: #1D1D1F;')
        t_lbl.setWordWrap(True)
        txt_col.addWidget(t_lbl)

        if desc:
            d_lbl = QLabel(desc)
            d_lbl.setFont(ui_font(8.8, QFont.Medium))
            d_lbl.setStyleSheet('color: #8A827C;')
            d_lbl.setWordWrap(True)
            d_lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            txt_col.addWidget(d_lbl)

        row.addLayout(txt_col, 1)

        sw = AnimatedToggleSwitch(checked=bool(checked))
        if not enabled:
            sw.setEnabled(False)
        if tooltip:
            sw.setToolTip(tooltip)
        sw.toggled.connect(on_toggle)
        row.addWidget(sw, 0, Qt.AlignRight | Qt.AlignVCenter)

        layout.addWidget(row_w)
        return sw

    def _add_combo_row(
        self,
        layout,
        title: str,
        combo: QComboBox,
        desc: str = '',
        ctrl_width: int = None,
    ):
        """Rino 风格双列下拉行：左列标题说明，右列统一宽度右对齐"""
        cw = int(ctrl_width or self._CTRL_COL_W)
        row_w = QWidget()
        row_w.setStyleSheet('background: transparent;')
        row = QHBoxLayout(row_w)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(16)

        txt_col = QVBoxLayout()
        txt_col.setContentsMargins(0, 0, 0, 0)
        txt_col.setSpacing(2)

        t_lbl = QLabel(title)
        t_lbl.setFont(ui_font(10.0, QFont.Medium))
        t_lbl.setStyleSheet('color: #1D1D1F;')
        t_lbl.setWordWrap(True)
        txt_col.addWidget(t_lbl)

        if desc:
            d_lbl = QLabel(desc)
            d_lbl.setFont(ui_font(8.8, QFont.Medium))
            d_lbl.setStyleSheet('color: #8A827C;')
            d_lbl.setWordWrap(True)
            d_lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            txt_col.addWidget(d_lbl)

        row.addLayout(txt_col, 1)

        combo.setFixedWidth(cw)
        combo.setFixedHeight(36)
        row.addWidget(combo, 0, Qt.AlignRight | Qt.AlignVCenter)

        layout.addWidget(row_w)
        return row_w

    def _build_provider_tab(self):
        c = self.content_container

        self.current_provider = 'ai'
        if config.get('translation_source') in ('mymemory', 'google_free', '', None):
            config['translation_source'] = 'ai'

        self._provider_btns = {}
        self._seg_control = None

        # 简明说明
        self.provider_name_label = QLabel('')
        self.provider_name_label.setFont(ui_font(9.5, QFont.Medium))
        self.provider_name_label.setStyleSheet('color: #8A827C;')
        self.provider_name_label.setWordWrap(True)
        self.provider_name_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        c.addWidget(self.provider_name_label)

        # 去框化配置容器（Rino 分节排版）
        self.api_container = QWidget()
        self.api_container.setObjectName('apiFormContainer')
        self.api_container.setStyleSheet('QWidget#apiFormContainer { background: transparent; }')
        self.api_layout = QVBoxLayout(self.api_container)
        self.api_layout.setContentsMargins(0, 2, 0, 2)
        self.api_layout.setSpacing(10)
        c.addWidget(self.api_container)

        # 底部操作行：编辑词库 + 测试日译中
        t_row = QHBoxLayout()
        t_row.setContentsMargins(0, 4, 0, 0)
        t_row.setSpacing(10)
        dict_btn = AnimatedSecondaryButton(tr('编辑词库 / 技能直替'), variant='outline', radius=10)
        dict_btn.setFont(ui_font(10.0, QFont.Bold))
        dict_btn.setFixedHeight(40)
        dict_btn.clicked.connect(self._open_game_dict)

        t_btn = AnimatedPrimaryButton(tr('测试日译中效果'), variant='primary', radius=10)
        t_btn.setFont(ui_font(10.0, QFont.Bold))
        t_btn.setFixedHeight(40)
        t_btn.clicked.connect(self._test_translation)
        self._test_btn = t_btn

        t_row.addWidget(dict_btn)
        t_row.addStretch()
        t_row.addWidget(t_btn)
        c.addLayout(t_row)

        c.addStretch()

        self._refresh_provider_ui(self.current_provider)
        self._rebuild_api_form(self.current_provider)

    def _on_provider_clicked(self, key):
        self.current_provider = key
        self._refresh_provider_ui(key)
        self._rebuild_api_form(key)
        config['translation_source'] = key
        save_config(config)

    def _refresh_provider_ui(self, key):
        desc_map = {
            'ai': tr('支持阿里云百炼 / DeepSeek / 豆包 / OpenAI / OpenRouter / OpenCode / Gemini / Grok / 本地 Ollama，结合词库精准翻译日语游戏。'),
        }
        if hasattr(self, 'provider_name_label'):
            self.provider_name_label.setText(desc_map.get(key, ''))

    def _apply_fetched_models(self, models, open_popup=False):
        """将官方拉取的模型列表写入可编辑下拉框，同时保留用户当前手动输入"""
        em = getattr(self, '_ai_model_combo', None)
        if em is None:
            return
        cur = em.currentText().strip()
        em.blockSignals(True)
        em.clear()
        em.addItems(models)
        if cur:
            if cur in models:
                em.setCurrentIndex(models.index(cur))
            else:
                em.setCurrentIndex(-1)
                em.setEditText(cur)
        elif models:
            em.setCurrentIndex(0)
        em.blockSignals(False)

        final_model = em.currentText().strip()
        config['ai'] = {**config.get('ai', {}), 'model': final_model}

        completer = QCompleter(models, em)
        completer.setCaseSensitivity(Qt.CaseInsensitive)
        completer.setFilterMode(Qt.MatchContains)
        style_completer_popup(completer)
        em.setCompleter(completer)
        style_combobox_popup(em)

        if open_popup and em.isVisible() and self.isVisible():
            em.showPopup()

    def _rebuild_api_form(self, provider_key):
        if not hasattr(self, 'api_layout'):
            return
        self._model_fetch_token += 1
        self._clear_layout(self.api_layout)

        if provider_key != 'ai':
            self.api_layout.addWidget(SectionDivider(tr('API 密钥')))

        if provider_key == 'baidu':
            r1 = QHBoxLayout()
            r1.setSpacing(8)
            l1 = QLabel('AppID'); l1.setFixedWidth(self._FORM_LABEL_W); l1.setFont(ui_font(10.0, QFont.Medium)); l1.setStyleSheet('color: #57534E;')
            e1 = QLineEdit(); e1.setPlaceholderText(tr('百度 AppID'))
            e1.setText(config.get('baidu', {}).get('appid', ''))
            e1.textChanged.connect(lambda v: config.__setitem__('baidu', {**config.get('baidu', {}), 'appid': v}))
            r1.addWidget(l1); r1.addWidget(e1)
            self.api_layout.addLayout(r1)

            r2 = QHBoxLayout()
            r2.setSpacing(8)
            l2 = QLabel('Secret'); l2.setFixedWidth(self._FORM_LABEL_W); l2.setFont(ui_font(10.0, QFont.Medium)); l2.setStyleSheet('color: #57534E;')
            e2 = QLineEdit(); e2.setPlaceholderText(tr('百度 Secret Key')); e2.setEchoMode(QLineEdit.Password)
            e2.setText(config.get('baidu', {}).get('secret', ''))
            e2.textChanged.connect(lambda v: config.__setitem__('baidu', {**config.get('baidu', {}), 'secret': v}))
            r2.addWidget(l2); r2.addWidget(e2)
            self.api_layout.addLayout(r2)

        elif provider_key == 'youdao':
            r1 = QHBoxLayout()
            r1.setSpacing(8)
            l1 = QLabel('AppID'); l1.setFixedWidth(self._FORM_LABEL_W); l1.setFont(ui_font(10.0, QFont.Medium)); l1.setStyleSheet('color: #57534E;')
            e1 = QLineEdit(); e1.setPlaceholderText(tr('有道 AppID（应用ID）'))
            e1.setText(config.get('youdao', {}).get('appid', ''))
            e1.textChanged.connect(lambda v: config.__setitem__('youdao', {**config.get('youdao', {}), 'appid': v}))
            r1.addWidget(l1); r1.addWidget(e1)
            self.api_layout.addLayout(r1)

            r2 = QHBoxLayout()
            r2.setSpacing(8)
            l2 = QLabel('Secret'); l2.setFixedWidth(self._FORM_LABEL_W); l2.setFont(ui_font(10.0, QFont.Medium)); l2.setStyleSheet('color: #57534E;')
            e2 = QLineEdit(); e2.setPlaceholderText(tr('有道 Secret Key（应用密钥）')); e2.setEchoMode(QLineEdit.Password)
            e2.setText(config.get('youdao', {}).get('secret', ''))
            e2.textChanged.connect(lambda v: config.__setitem__('youdao', {**config.get('youdao', {}), 'secret': v}))
            r2.addWidget(l2); r2.addWidget(e2)
            self.api_layout.addLayout(r2)

            tip = QLabel(tr('注册地址：https://ai.youdao.com/console/  免费额度 48 万字符/月'))
            tip.setFont(ui_font(9.0, QFont.Medium))
            tip.setStyleSheet('color: #8A827C; padding: 2px;')
            self.api_layout.addWidget(tip)

        elif provider_key == 'deepl':
            r = QHBoxLayout()
            r.setSpacing(8)
            l3 = QLabel('Key'); l3.setFixedWidth(self._FORM_LABEL_W); l3.setFont(ui_font(10.0, QFont.Medium)); l3.setStyleSheet('color: #57534E;')
            e3 = QLineEdit(); e3.setPlaceholderText('DeepL API Key'); e3.setEchoMode(QLineEdit.Password)
            e3.setText(config.get('deepl', {}).get('api_key', ''))
            e3.textChanged.connect(lambda v: config.__setitem__('deepl', {'api_key': v}))
            r.addWidget(l3); r.addWidget(e3)
            self.api_layout.addLayout(r)

        elif provider_key == 'ai':
            ai_cfg = config.get('ai', {})

            # 快捷预设置于 API 密钥上方（去框化分节标题 + 默认收起的展开式表格选择器）
            preset_lbl = SectionDivider(tr('快捷预设（一键填充接口与模型）'))
            self._ai_preset_label = preset_lbl
            self.api_layout.addWidget(preset_lbl)

            toggle_btn = AnimatedCollapsibleBar()
            self._ai_preset_toggle_btn = toggle_btn
            self.api_layout.addWidget(toggle_btn)

            preset_panel = QFrame()
            preset_panel.setObjectName('aiPresetPanel')
            preset_panel.setStyleSheet('QFrame#aiPresetPanel { background: transparent; border: none; }')
            preset_panel_lay = QVBoxLayout(preset_panel)
            preset_panel_lay.setContentsMargins(0, 4, 0, 0)
            preset_panel_lay.setSpacing(0)
            self._ai_preset_panel = preset_panel

            preset_table = _FlatPresetTableWidget(len(AI_PRESETS), 3)
            preset_table.setHorizontalHeaderLabels([tr('预设'), tr('默认模型'), tr('接口地址')])
            preset_table.setSelectionBehavior(QAbstractItemView.SelectRows)
            preset_table.setSelectionMode(QAbstractItemView.SingleSelection)
            preset_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
            preset_table.setFocusPolicy(Qt.NoFocus)
            preset_table.setShowGrid(False)
            preset_table.setWordWrap(False)
            preset_table.setTextElideMode(Qt.ElideRight)
            preset_table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
            preset_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            preset_table.setCursor(Qt.PointingHandCursor)
            preset_table.setMinimumHeight(0)

            preset_table.setFont(ui_font(9.5, QFont.Medium))

            vh = preset_table.verticalHeader()
            vh.setVisible(False)
            vh.setDefaultSectionSize(_FlatPresetRowDelegate.ROW_HEIGHT)

            hh = preset_table.horizontalHeader()
            hh.setVisible(False)
            hh.setSectionResizeMode(0, QHeaderView.Stretch)
            preset_table.setColumnHidden(1, True)
            preset_table.setColumnHidden(2, True)

            preset_table.setStyleSheet('''
                QTableWidget {
                    background-color: #F9ECE6;
                    color: #1D1D1F;
                    border: none;
                    border-radius: 0px;
                    padding: 6px;
                    show-decoration-selected: 0;
                    selection-background-color: transparent;
                    selection-color: #1D1D1F;
                    outline: 0;
                }
                QTableWidget::item,
                QTableWidget::item:hover,
                QTableWidget::item:selected,
                QTableWidget::item:focus {
                    background: transparent;
                    background-color: transparent;
                    border: none;
                }
            ''')

            preset_table.setAutoFillBackground(True)
            if preset_table.viewport() is not None:
                preset_table.viewport().setAutoFillBackground(True)
                preset_table.viewport().setStyleSheet('background-color: #F9ECE6;')

            self._ai_preset_rows = {}
            for idx_p, (name, url, model) in enumerate(AI_PRESETS):
                short_url = url
                for prefix in ('https://', 'http://'):
                    if short_url.startswith(prefix):
                        short_url = short_url[len(prefix):]
                        break
                tip_text = f'{tr(name)}\n{model}\n{url}'

                it_name = QTableWidgetItem(tr(name))
                it_name.setToolTip(tip_text)

                it_model = QTableWidgetItem(model)
                it_model.setForeground(QBrush(QColor('#57534E')))
                it_model.setToolTip(tip_text)

                it_url = QTableWidgetItem(short_url)
                it_url.setForeground(QBrush(QColor('#8A827C')))
                it_url.setToolTip(tip_text)

                preset_table.setItem(idx_p, 0, it_name)
                preset_table.setItem(idx_p, 1, it_model)
                preset_table.setItem(idx_p, 2, it_url)
                self._ai_preset_rows[name] = idx_p

            self._ai_preset_table = preset_table
            attach_smooth_scroll(preset_table)
            preset_table_frame = RoundedTableFrame(preset_table, radius=14)
            preset_table.setStyleSheet('''
                QTableWidget {
                    background-color: #F9ECE6;
                    color: #1D1D1F;
                    border: none;
                    border-radius: 0px;
                    padding: 6px;
                    show-decoration-selected: 0;
                    selection-background-color: transparent;
                    selection-color: #1D1D1F;
                    outline: 0;
                }
                QTableWidget::item,
                QTableWidget::item:hover,
                QTableWidget::item:selected,
                QTableWidget::item:focus {
                    background: transparent;
                    background-color: transparent;
                    border: none;
                }
            ''')
            preset_panel_lay.addWidget(preset_table_frame)
            panel_target_h = min(280, len(AI_PRESETS) * _FlatPresetRowDelegate.ROW_HEIGHT + 20) + 4
            preset_panel.setFixedHeight(0)
            preset_panel.setVisible(False)
            self.api_layout.addWidget(preset_panel)

            self._ai_presets_expanded = False
            preset_anim = QVariantAnimation(preset_panel)
            preset_anim.setDuration(230)
            preset_anim.setEasingCurve(make_ease_out())
            preset_anim.valueChanged.connect(lambda v, p=preset_panel: p.setFixedHeight(max(0, int(v))))
            preset_anim.finished.connect(
                lambda p=preset_panel: (not self._ai_presets_expanded) and p.setVisible(False)
            )
            self._ai_preset_anim = preset_anim

            k_lbl = SectionDivider(tr('API 密钥'))
            self._ai_key_section_label = k_lbl
            self.api_layout.addWidget(k_lbl)

            # API 地址
            r1 = QHBoxLayout()
            r1.setSpacing(8)
            la = QLabel(tr('地址')); la.setFixedWidth(self._FORM_LABEL_W); la.setFont(ui_font(10.0, QFont.Medium)); la.setStyleSheet('color: #57534E;')
            ea = QLineEdit(); ea.setPlaceholderText('https://api.openai.com/v1')
            ea.setText(ai_cfg.get('base_url', ''))
            ea.editingFinished.connect(lambda: save_config(config))
            self._ai_url_edit = ea
            r1.addWidget(la); r1.addWidget(ea)
            self.api_layout.addLayout(r1)

            # API Key
            r2 = QHBoxLayout()
            r2.setSpacing(8)
            lk = QLabel('Key'); lk.setFixedWidth(self._FORM_LABEL_W); lk.setFont(ui_font(10.0, QFont.Medium)); lk.setStyleSheet('color: #57534E;')
            ek = QLineEdit(); ek.setPlaceholderText('sk-...'); ek.setEchoMode(QLineEdit.Password)
            ek.setText(ai_cfg.get('api_key', ''))
            ek.textChanged.connect(lambda v: config.__setitem__('ai', {**config.get('ai', {}), 'api_key': v.strip()}))
            ek.editingFinished.connect(lambda: save_config(config))
            self._ai_key_edit = ek
            r2.addWidget(lk); r2.addWidget(ek)
            self.api_layout.addLayout(r2)

            # 模型（支持直接手动输入，也支持点击拉取官方模型列表下拉选择）
            r3 = QHBoxLayout()
            r3.setSpacing(8)
            lm = QLabel(tr('模型')); lm.setFixedWidth(self._FORM_LABEL_W); lm.setFont(ui_font(10.0, QFont.Medium)); lm.setStyleSheet('color: #57534E;')
            em = NoWheelComboBox()
            em.setEditable(True)
            em.setInsertPolicy(QComboBox.NoInsert)
            em.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            em.setMinimumContentsLength(14)
            em.lineEdit().setPlaceholderText(tr('可手动输入或点击右侧获取官方列表'))
            em.lineEdit().setStyleSheet('border: none; padding: 0px; background: transparent; color: #1D1D1F;')
            cur_model = ai_cfg.get('model', '')
            if cur_model:
                em.addItem(cur_model)
            em.setCurrentText(cur_model)
            em.lineEdit().editingFinished.connect(lambda: save_config(config))
            em.activated.connect(lambda _idx: save_config(config))
            self._ai_model_combo = em

            fetch_btn = AnimatedSecondaryButton(tr('获取列表'), variant='outline', radius=8)
            fetch_btn.setFont(ui_font(9.5, QFont.Bold))
            fetch_btn.setFixedHeight(36)
            self._ai_fetch_models_btn = fetch_btn

            r3.addWidget(lm)
            r3.addWidget(em, 1)
            r3.addWidget(fetch_btn)
            self.api_layout.addLayout(r3)

            model_status_lbl = QLabel('')
            model_status_lbl.setFont(ui_font(9.5, QFont.Medium))
            model_status_lbl.setWordWrap(True)
            model_status_lbl.hide()
            self._ai_model_status_lbl = model_status_lbl
            self.api_layout.addWidget(model_status_lbl)

            def _sync_preset_state():
                cur_u = ea.text().strip()
                cur_m = em.currentText().strip()
                matched_idx = -1
                matched_name = ''
                for idx_p, (p_name, p_url, p_model) in enumerate(AI_PRESETS):
                    if cur_u == p_url and cur_m == p_model:
                        matched_idx = idx_p
                        matched_name = p_name
                        break
                badge = tr('收起') if self._ai_presets_expanded else tr('共 {n} 项', n=len(AI_PRESETS))
                if matched_idx >= 0:
                    toggle_btn.set_content(tr(matched_name), cur_m, badge, active=True)
                    if preset_table.currentRow() != matched_idx:
                        preset_table.selectRow(matched_idx)
                else:
                    toggle_btn.set_content(tr('自定义配置'), cur_m or cur_u, badge, active=False)
                    preset_table.clearSelection()
                    preset_table.setCurrentCell(-1, -1)

            def _set_presets_expanded(expanded: bool, animate: bool = True):
                expanded = bool(expanded)
                self._ai_presets_expanded = expanded
                preset_anim.stop()
                toggle_btn.set_expanded(expanded, animate=animate)
                _sync_preset_state()
                use_anim = bool(animate and self.isVisible())
                cur_h = preset_panel.maximumHeight() if preset_panel.isVisible() else 0
                cur_h = max(0, min(panel_target_h, cur_h))
                if expanded:
                    preset_panel.setVisible(True)
                    preset_table.sync_immediate()
                    cur_row = preset_table.currentRow()
                    if cur_row >= 0:
                        item = preset_table.item(cur_row, 0)
                        if item is not None:
                            preset_table.scrollToItem(item, QAbstractItemView.PositionAtCenter)
                    if use_anim:
                        preset_anim.setStartValue(cur_h)
                        preset_anim.setEndValue(panel_target_h)
                        preset_anim.start()
                    else:
                        preset_panel.setFixedHeight(panel_target_h)
                else:
                    if use_anim and cur_h > 0:
                        preset_anim.setStartValue(cur_h)
                        preset_anim.setEndValue(0)
                        preset_anim.start()
                    else:
                        preset_panel.setFixedHeight(0)
                        preset_panel.setVisible(False)

            self._set_ai_presets_expanded = _set_presets_expanded

            def _apply_preset_choice(row: int):
                if row < 0 or row >= len(AI_PRESETS):
                    return
                _name, u, m = AI_PRESETS[row]
                ea.blockSignals(True)
                ea.setText(u)
                ea.blockSignals(False)
                em.blockSignals(True)
                em.clear()
                if m:
                    em.addItem(m)
                em.setCurrentText(m)
                em.setCompleter(None)
                em.blockSignals(False)
                config['ai'] = {**config.get('ai', {}), 'base_url': u, 'model': m}
                save_config(config)
                model_status_lbl.hide()
                _sync_preset_state()
                _set_presets_expanded(False, animate=True)

            ea.textChanged.connect(lambda v: (
                config.__setitem__('ai', {**config.get('ai', {}), 'base_url': v.strip()}),
                _sync_preset_state(),
            ))
            em.currentTextChanged.connect(lambda v: (
                config.__setitem__('ai', {**config.get('ai', {}), 'model': v.strip()}),
                _sync_preset_state(),
            ))
            toggle_btn.clicked.connect(lambda: _set_presets_expanded(not self._ai_presets_expanded, animate=True))
            preset_table.cellClicked.connect(lambda row, _col: _apply_preset_choice(row))
            _sync_preset_state()

            def _on_fetch_models():
                url_val = ea.text().strip()
                key_val = ek.text().strip()
                self._model_fetch_token += 1
                tok = self._model_fetch_token
                fetch_btn.setEnabled(False)
                fetch_btn.setText(tr('获取中...'))
                model_status_lbl.setText(tr('正在获取官方模型列表...'))
                model_status_lbl.setStyleSheet('color: #8A827C; padding-left: 94px;')
                model_status_lbl.show()

                prev_worker = self._model_fetch_thread
                if _is_thread_running(prev_worker):
                    self._retiring_threads.add(prev_worker)
                    prev_worker.finished.connect(
                        lambda w=prev_worker: self._retiring_threads.discard(w)
                    )
                worker = _ModelFetchThread(url_val, key_val, parent=self)
                self._model_fetch_thread = worker

                def _on_fetched(models, err, expected_tok=tok):
                    if expected_tok != self._model_fetch_token:
                        return
                    fetch_btn.setEnabled(True)
                    fetch_btn.setText(tr('获取列表'))
                    if err:
                        model_status_lbl.setText(tr('获取失败：{err}', err=err))
                        model_status_lbl.setStyleSheet('color: #D70015; padding-left: 94px;')
                        model_status_lbl.show()
                        return
                    self._apply_fetched_models(models, open_popup=True)
                    model_status_lbl.setText(
                        tr('已获取 {n} 个模型，可下拉选择或手动输入', n=len(models))
                    )
                    model_status_lbl.setStyleSheet('color: #1F8E3D; padding-left: 94px;')
                    model_status_lbl.show()

                def _on_fetch_finished(w=worker):
                    self._retiring_threads.discard(w)
                    if self._model_fetch_thread is w:
                        self._model_fetch_thread = None
                    w.deleteLater()

                worker.fetched.connect(_on_fetched)
                worker.finished.connect(_on_fetch_finished)
                worker.start()

            fetch_btn.clicked.connect(_on_fetch_models)

            self.api_layout.addWidget(SectionDivider(tr('加速与词库')))

            # AI 高并发极速模式开关（简约与专业模式均展示）
            self._add_toggle_row(
                self.api_layout,
                tr('AI 高并发极速模式'),
                bool(config.get('ai_turbo_concurrency', True)),
                lambda v: (config.__setitem__('ai_turbo_concurrency', v), save_config(config)),
                desc=tr('细粒度多线程并发分片与长句独立快车道，大幅降低整屏等待时间'),
            )

            # AI 高级开关（仅专业模式显示）
            if self._is_pro_mode():
                for lbl_txt, cfg_k, def_v in [
                    ('关闭思考模式（低延迟直出）', 'ai_disable_thinking', True),
                    ('注入游戏术语词典（稳定命中 Prompt Cache）', 'ai_use_glossary', True),
                ]:
                    self._add_toggle_row(
                        self.api_layout,
                        tr(lbl_txt),
                        bool(config.get(cfg_k, def_v)),
                        lambda v, k=cfg_k: (config.__setitem__(k, v), save_config(config)),
                    )

                self._add_slider_to_layout(
                    self.api_layout, tr('AI 最大并发数'),
                    'ai_max_concurrency', 2, 32, 8, 2,
                    fmt=lambda v: tr('{v} 并发', v=v),
                    tip=tr('同时在途的最大 AI 请求数；直连低延迟接口建议 8 到 16，高延迟代理会自动合并分片'),
                )
                self._add_slider_to_layout(
                    self.api_layout, tr('极速模式每批条数'),
                    'ai_turbo_chunk_size', 1, 12, 6, 1,
                    fmt=lambda v: tr('{v}条/片', v=v),
                    tip=tr('短词每批条数；默认 6 兼顾速度与流式上屏，高首字延迟接口会自动合并为大流式批'),
                )

    def _open_game_dict(self, pack_id=None):
        if not hasattr(self, '_dict_dialog') or self._dict_dialog is None:
            self._dict_dialog = GameDictDialog()
            self._dict_dialog.dict_changed.connect(self._on_dict_dialog_changed)
        self._dict_dialog._reload_targets(select_pack_id=pack_id)
        self._dict_dialog.show()
        self._dict_dialog.raise_()
        self._dict_dialog.activateWindow()

    def _on_dict_dialog_changed(self, _data=None):
        self.packs_changed.emit()
        if self._current_tab == 'packs':
            self._refresh_existing_packs_list()

    # ============== 词库包页 ==============

    def _reset_pack_tab_refs(self):
        self._packs_sub_seg = None
        self._packs_installed_box = None
        self._packs_online_box = None
        self._packs_create_box = None
        self._pack_update_banner = None
        self._pack_update_banner_lbl = None
        self._pack_update_all_btn = None
        self._pack_check_updates_btn = None
        self._online_check_btn = None
        self._online_update_all_btn = None
        self._online_search_bar = None
        self._online_status_lbl = None
        self._online_pack_list_layout = None
        self._pack_repo_edit = None
        self._pack_mode_seg = None
        self._pack_game_name_edit = None
        self._pack_ref_edit = None
        self._pack_builtin_box = None
        self._pack_external_box = None
        self._pack_provider_banner = None
        self._pack_search_sw = None
        self._pack_start_btn = None
        self._pack_cancel_btn = None
        self._pack_progress_wrap = None
        self._pack_progress_bar = None
        self._pack_status_lbl = None
        self._pack_token_lbl = None
        self._pack_prompt_preview = None
        self._pack_ext_status_lbl = None
        self._pack_copy_btn = None
        self._pack_scan_btn = None
        self._pack_import_btn = None
        self._pack_open_dir_btn = None
        self._pack_edit_btn = None
        self._pack_list_layout = None

    def focus_pack_creator(self):
        """切换至「词库包 -> 制作词库」页并聚焦游戏名称输入框"""
        self._packs_sub_tab = 'create'
        if self._current_tab != 'packs':
            self._switch_tab('packs')
        else:
            self._on_packs_sub_tab_changed('create')
        if self._pack_game_name_edit is not None:
            self._pack_game_name_edit.setFocus()
            self._pack_game_name_edit.selectAll()

    def refresh_packs_view(self):
        """外部切换当前游戏后同步刷新词库包列表状态"""
        if self._current_tab == 'packs':
            self._refresh_existing_packs_list()
            self._refresh_online_packs_list()

    def _sync_packs_nav_badge(self):
        btn = self._nav_buttons.get('packs')
        if btn is None:
            return
        n_upd = len(self._pack_updates or {})
        if n_upd > 0:
            btn.set_text(tr('词库包 ({n})', n=n_upd))
        else:
            btn.set_text(tr('词库包'))

    def _build_packs_tab(self):
        from foxo.game_pack import pack_manager
        pack_manager.reload()
        self._pack_known_ids = {pid for pid, _n, _t, _e in pack_manager.list_packs()}
        if self._pack_catalog is not None:
            self._pack_updates = compute_pack_updates(self._pack_catalog)
        self._sync_packs_nav_badge()

        c = self.content_container

        self._packs_sub_seg = AnimatedSegmentedControl(
            [
                ('installed', tr('已安装')),
                ('online', tr('在线词库')),
                ('create', tr('制作词库')),
            ],
            current_key=self._packs_sub_tab,
            height=34,
            font_size=9.2,
            radius=9.0,
        )
        self._packs_sub_seg.changed.connect(self._on_packs_sub_tab_changed)
        c.addWidget(self._packs_sub_seg)

        # ---- 子页 1：已安装词库 ----
        installed_box = QWidget()
        installed_box.setStyleSheet('background: transparent;')
        inst_lay = QVBoxLayout(installed_box)
        inst_lay.setContentsMargins(0, 0, 0, 0)
        inst_lay.setSpacing(10)
        self._packs_installed_box = installed_box

        inst_lay.addWidget(SectionDivider(tr('已有词库包')))

        inst_toolbar = QHBoxLayout()
        inst_toolbar.setContentsMargins(0, 0, 0, 0)
        inst_toolbar.setSpacing(8)

        self._pack_check_updates_btn = AnimatedSecondaryButton(tr('检查词库更新'), variant='outline', radius=8)
        self._pack_check_updates_btn.setFont(ui_font(8.8, QFont.Bold))
        self._pack_check_updates_btn.setFixedHeight(30)
        self._pack_check_updates_btn.setEnabled(not self._pack_catalog_checking and not self._pack_syncing)
        self._pack_check_updates_btn.clicked.connect(lambda: self.start_pack_catalog_check(manual=True))
        inst_toolbar.addWidget(self._pack_check_updates_btn)

        self._pack_edit_btn = AnimatedSecondaryButton(tr('编辑词库 / 技能直替'), variant='outline', radius=8)
        self._pack_edit_btn.setFont(ui_font(8.8, QFont.Bold))
        self._pack_edit_btn.setFixedHeight(30)
        self._pack_edit_btn.clicked.connect(lambda: self._open_game_dict())
        inst_toolbar.addWidget(self._pack_edit_btn)

        inst_toolbar.addStretch(1)

        refresh_btn = AnimatedSecondaryButton(tr('刷新'), variant='ghost', radius=8)
        refresh_btn.setFont(ui_font(8.8, QFont.Medium))
        refresh_btn.setFixedHeight(30)
        refresh_btn.clicked.connect(self._on_refresh_packs_clicked)
        inst_toolbar.addWidget(refresh_btn)

        inst_lay.addLayout(inst_toolbar)

        upd_banner = QFrame()
        upd_banner.setObjectName('packUpdateBanner')
        upd_banner.setStyleSheet(tqss('''
            QFrame#packUpdateBanner {
                background: #FAEBDD;
                border: 1px solid #F0C999;
                border-radius: 10px;
            }
        '''))
        ub_lay = QHBoxLayout(upd_banner)
        ub_lay.setContentsMargins(12, 8, 12, 8)
        ub_lay.setSpacing(10)
        self._pack_update_banner_lbl = QLabel('')
        self._pack_update_banner_lbl.setFont(ui_font(9.2, QFont.Bold))
        self._pack_update_banner_lbl.setStyleSheet('color: #C46A00; background: transparent;')
        self._pack_update_banner_lbl.setWordWrap(True)
        ub_lay.addWidget(self._pack_update_banner_lbl, 1)

        self._pack_update_all_btn = AnimatedPrimaryButton(tr('一键更新全部'), variant='primary', radius=8)
        self._pack_update_all_btn.setFont(ui_font(8.8, QFont.Bold))
        self._pack_update_all_btn.setFixedHeight(30)
        self._pack_update_all_btn.clicked.connect(self._on_update_all_packs_clicked)
        ub_lay.addWidget(self._pack_update_all_btn)
        upd_banner.setVisible(bool(self._pack_updates))
        self._pack_update_banner = upd_banner
        inst_lay.addWidget(upd_banner)

        list_wrap = QWidget()
        list_wrap.setStyleSheet('background: transparent;')
        self._pack_list_layout = QVBoxLayout(list_wrap)
        self._pack_list_layout.setContentsMargins(0, 0, 0, 0)
        self._pack_list_layout.setSpacing(8)
        inst_lay.addWidget(list_wrap)
        inst_lay.addStretch(1)
        c.addWidget(installed_box)

        # ---- 子页 2：在线词库 ----
        online_box = QWidget()
        online_box.setStyleSheet('background: transparent;')
        on_lay = QVBoxLayout(online_box)
        on_lay.setContentsMargins(0, 0, 0, 0)
        on_lay.setSpacing(10)
        self._packs_online_box = online_box

        on_top_row = QHBoxLayout()
        on_top_row.setSpacing(8)
        self._online_search_bar = FoxoSearchBar(tr('搜索在线词库（游戏名、ID、语言）...'))
        self._online_search_bar.setText(self._online_pack_search_cache)
        self._online_search_bar.textChanged.connect(self._on_online_search_changed)
        on_top_row.addWidget(self._online_search_bar, 1)

        self._online_check_btn = AnimatedSecondaryButton(tr('检查更新'), variant='outline', radius=9)
        self._online_check_btn.setFont(ui_font(9.0, QFont.Bold))
        self._online_check_btn.setFixedHeight(34)
        self._online_check_btn.setEnabled(not self._pack_catalog_checking and not self._pack_syncing)
        self._online_check_btn.clicked.connect(lambda: self.start_pack_catalog_check(manual=True))
        on_top_row.addWidget(self._online_check_btn)

        self._online_update_all_btn = AnimatedPrimaryButton(tr('一键更新全部'), variant='primary', radius=9)
        self._online_update_all_btn.setFont(ui_font(9.0, QFont.Bold))
        self._online_update_all_btn.setFixedHeight(34)
        self._online_update_all_btn.setVisible(bool(self._pack_updates))
        self._online_update_all_btn.clicked.connect(self._on_update_all_packs_clicked)
        on_top_row.addWidget(self._online_update_all_btn)
        on_lay.addLayout(on_top_row)

        self._online_status_lbl = QLabel('')
        self._online_status_lbl.setWordWrap(True)
        self._online_status_lbl.setFont(ui_font(8.8, QFont.Medium))
        self._online_status_lbl.setStyleSheet('color: #57534E; background: transparent;')
        on_lay.addWidget(self._online_status_lbl)

        if self._is_pro_mode():
            repo_card = QFrame()
            repo_card.setObjectName('packRepoCard')
            repo_card.setStyleSheet(tqss('''
                QFrame#packRepoCard {
                    background: #F9ECE6;
                    border: 1px solid #EADAD3;
                    border-radius: 10px;
                }
            '''))
            rc_lay = QVBoxLayout(repo_card)
            rc_lay.setContentsMargins(12, 10, 12, 10)
            rc_lay.setSpacing(6)

            rc_hdr = QLabel(tr('自定义词库源'))
            rc_hdr.setFont(ui_font(9.2, QFont.Bold))
            rc_hdr.setStyleSheet('color: #1D1D1F; background: transparent;')
            rc_lay.addWidget(rc_hdr)

            rc_row = QHBoxLayout()
            rc_row.setSpacing(8)
            self._pack_repo_edit = QLineEdit(str(config.get('pack_repo_source') or ''))
            self._pack_repo_edit.setPlaceholderText(
                tr('留空默认官方仓库（miaoyu2233/Foxo-Packs），支持 owner/repo 或 manifest.json 链接')
            )
            self._pack_repo_edit.setFont(ui_font(9.0, QFont.Medium))
            rc_row.addWidget(self._pack_repo_edit, 1)

            save_repo_btn = AnimatedSecondaryButton(tr('保存并刷新'), variant='outline', radius=8)
            save_repo_btn.setFont(ui_font(8.6, QFont.Bold))
            save_repo_btn.setFixedHeight(32)
            save_repo_btn.clicked.connect(self._on_save_pack_repo_source)
            rc_row.addWidget(save_repo_btn)

            reset_repo_btn = AnimatedSecondaryButton(tr('恢复官方源'), variant='ghost', radius=8)
            reset_repo_btn.setFont(ui_font(8.6, QFont.Medium))
            reset_repo_btn.setFixedHeight(32)
            reset_repo_btn.clicked.connect(self._on_reset_pack_repo_source)
            rc_row.addWidget(reset_repo_btn)
            rc_lay.addLayout(rc_row)
            on_lay.addWidget(repo_card)

        online_list_wrap = QWidget()
        online_list_wrap.setStyleSheet('background: transparent;')
        self._online_pack_list_layout = QVBoxLayout(online_list_wrap)
        self._online_pack_list_layout.setContentsMargins(0, 0, 0, 0)
        self._online_pack_list_layout.setSpacing(8)
        on_lay.addWidget(online_list_wrap)
        on_lay.addStretch(1)
        c.addWidget(online_box)

        # ---- 子页 3：制作词库 ----
        create_box = QWidget()
        create_box.setStyleSheet('background: transparent;')
        cr_lay = QVBoxLayout(create_box)
        cr_lay.setContentsMargins(0, 0, 0, 0)
        cr_lay.setSpacing(10)
        self._packs_create_box = create_box

        cr_lay.addWidget(SectionDivider(tr('创建专属游戏词库包')))

        self._pack_mode_seg = AnimatedSegmentedControl(
            [
                ('builtin', tr('软件内 AI 制作（百炼 / DeepSeek）')),
                ('external', tr('AI 编程工具制作（Skill）')),
            ],
            current_key=self._pack_build_mode,
            height=34,
            font_size=9.2,
            radius=9.0,
        )
        self._pack_mode_seg.changed.connect(self._on_pack_build_mode_changed)
        cr_lay.addWidget(self._pack_mode_seg)

        # 共用输入区：游戏名称 + 可选参考资料
        form_card = QFrame()
        form_card.setObjectName('packFormCard')
        form_card.setStyleSheet('''
            QFrame#packFormCard {
                background: #F9ECE6;
                border: 1px solid #EADAD3;
                border-radius: 12px;
            }
        ''')
        form_lay = QVBoxLayout(form_card)
        form_lay.setContentsMargins(14, 12, 14, 12)
        form_lay.setSpacing(10)

        name_row = QHBoxLayout()
        name_row.setSpacing(10)
        name_lbl = QLabel(tr('游戏名称'))
        name_lbl.setFixedWidth(self._FORM_LABEL_W)
        name_lbl.setFont(ui_font(9.8, QFont.Bold))
        name_lbl.setStyleSheet('color: #1D1D1F; background: transparent;')
        self._pack_game_name_edit = QLineEdit(self._pack_game_name_cache)
        self._pack_game_name_edit.setPlaceholderText(
            tr('输入要翻译的游戏名称，例如：赛马娘 / ウマ娘 / Fate/Grand Order')
        )
        self._pack_game_name_edit.setFont(ui_font(9.6, QFont.Medium))
        self._pack_game_name_edit.setStyleSheet('''
            QLineEdit {
                padding: 7px 12px;
                border: 1px solid #DECBC2;
                border-radius: 8px;
                background: #FDF8F5;
                color: #1D1D1F;
            }
            QLineEdit:focus {
                border: 1.5px solid #FF9500;
                background: #FDF8F5;
            }
        ''')
        self._pack_game_name_edit.textChanged.connect(self._on_pack_inputs_changed)
        name_row.addWidget(name_lbl)
        name_row.addWidget(self._pack_game_name_edit, 1)
        form_lay.addLayout(name_row)

        ref_row = QHBoxLayout()
        ref_row.setSpacing(10)
        ref_lbl = QLabel(tr('参考资料'))
        ref_lbl.setFixedWidth(self._FORM_LABEL_W)
        ref_lbl.setFont(ui_font(9.6, QFont.Medium))
        ref_lbl.setStyleSheet('color: #57534E; background: transparent;')
        ref_lbl.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._pack_ref_edit = QTextEdit()
        self._pack_ref_edit.setPlainText(self._pack_ref_cache)
        self._pack_ref_edit.setPlaceholderText(
            tr('可选：粘贴 Wiki 链接、角色表或术语片段，减少新游幻觉并提高译名准确度')
        )
        self._pack_ref_edit.setFixedHeight(62)
        self._pack_ref_edit.setFont(ui_font(9.0, QFont.Medium))
        self._pack_ref_edit.setStyleSheet('''
            QTextEdit {
                padding: 6px 10px;
                border: 1px solid #DECBC2;
                border-radius: 8px;
                background: #FDF8F5;
                color: #1D1D1F;
            }
            QTextEdit:focus {
                border: 1.5px solid #FF9500;
            }
        ''')
        attach_smooth_scroll(self._pack_ref_edit)
        self._pack_ref_edit.textChanged.connect(self._on_pack_inputs_changed)
        ref_row.addWidget(ref_lbl)
        ref_row.addWidget(self._pack_ref_edit, 1)
        form_lay.addLayout(ref_row)

        cr_lay.addWidget(form_card)

        # ---- 子面板 A：软件内 AI 制作（仅百炼 / DeepSeek） ----
        builtin_box = QWidget()
        builtin_box.setStyleSheet('background: transparent;')
        bi_lay = QVBoxLayout(builtin_box)
        bi_lay.setContentsMargins(0, 0, 0, 0)
        bi_lay.setSpacing(10)
        self._pack_builtin_box = builtin_box

        prov = resolve_pack_builder_provider(
            ai_cfg=config.get('ai'),
            translation_source=config.get('translation_source'),
        )
        banner = QFrame()
        banner.setObjectName('packProviderBanner')
        if prov['supported']:
            banner.setStyleSheet('''
                QFrame#packProviderBanner {
                    background: #FAEBDD;
                    border: 1px solid #F0C999;
                    border-radius: 10px;
                }
            ''')
        else:
            banner.setStyleSheet('''
                QFrame#packProviderBanner {
                    background: #F9ECE6;
                    border: 1px solid #DECBC2;
                    border-radius: 10px;
                }
            ''')
        bn_lay = QVBoxLayout(banner)
        bn_lay.setContentsMargins(12, 10, 12, 10)
        bn_lay.setSpacing(6)

        if prov['supported']:
            hdr_txt = tr(
                '当前可用接口：{provider} / {model}。制作专属游戏词库会调用您的 API，消耗一定量 Token 与联网搜索费用。',
                provider=prov['provider_label'],
                model=prov['model'],
            )
            bn_lbl = QLabel(hdr_txt)
            bn_lbl.setWordWrap(True)
            bn_lbl.setFont(ui_font(9.2, QFont.Bold))
            bn_lbl.setStyleSheet('color: #C46A00; background: transparent;')
            bn_lay.addWidget(bn_lbl)
            if prov.get('borrowed_model') and prov.get('reason'):
                sub_lbl = QLabel(prov['reason'])
                sub_lbl.setWordWrap(True)
                sub_lbl.setFont(ui_font(8.8, QFont.Medium))
                sub_lbl.setStyleSheet('color: #57534E; background: transparent;')
                bn_lay.addWidget(sub_lbl)
        else:
            bn_lbl = QLabel(prov['reason'])
            bn_lbl.setWordWrap(True)
            bn_lbl.setFont(ui_font(9.2, QFont.Medium))
            bn_lbl.setStyleSheet('color: #57534E; background: transparent;')
            bn_lay.addWidget(bn_lbl)

            bn_btns = QHBoxLayout()
            bn_btns.setSpacing(8)
            go_prov_btn = AnimatedSecondaryButton(tr('前往配置翻译源'), variant='outline', radius=8)
            go_prov_btn.setFont(ui_font(8.8, QFont.Bold))
            go_prov_btn.setFixedHeight(32)
            go_prov_btn.clicked.connect(lambda: self._switch_tab('provider'))
            bn_btns.addWidget(go_prov_btn)

            go_ext_btn = AnimatedSecondaryButton(tr('改用 AI 编程工具制作'), variant='ghost', radius=8)
            go_ext_btn.setFont(ui_font(8.8, QFont.Medium))
            go_ext_btn.setFixedHeight(32)
            go_ext_btn.clicked.connect(lambda: self._on_pack_build_mode_changed('external'))
            bn_btns.addWidget(go_ext_btn)
            bn_btns.addStretch(1)
            bn_lay.addLayout(bn_btns)

        self._pack_provider_banner = banner
        bi_lay.addWidget(banner)

        self._pack_search_sw = self._add_toggle_row(
            bi_lay,
            tr('启用官方联网搜索（推荐）'),
            self._pack_enable_search,
            self._on_pack_search_toggled,
            desc=tr('调用百炼 / DeepSeek 服务端联网搜索检索官方与 Wiki 译名，会额外产生联网搜索费与输入 Token'),
        )

        act_row = QHBoxLayout()
        act_row.setSpacing(10)
        self._pack_start_btn = AnimatedPrimaryButton(tr('开始制作词库包'), variant='primary', radius=10)
        self._pack_start_btn.setFont(ui_font(10.0, QFont.Bold))
        self._pack_start_btn.setFixedHeight(38)
        self._pack_start_btn.setEnabled(bool(prov['supported']) and not _is_thread_running(self._pack_build_thread))
        self._pack_start_btn.clicked.connect(self._on_start_pack_build)
        act_row.addWidget(self._pack_start_btn)

        self._pack_cancel_btn = AnimatedSecondaryButton(tr('停止制作'), variant='danger_ghost', radius=10)
        self._pack_cancel_btn.setFont(ui_font(9.4, QFont.Bold))
        self._pack_cancel_btn.setFixedHeight(38)
        self._pack_cancel_btn.setVisible(_is_thread_running(self._pack_build_thread))
        self._pack_cancel_btn.clicked.connect(self._on_cancel_pack_build)
        act_row.addWidget(self._pack_cancel_btn)
        act_row.addStretch(1)
        bi_lay.addLayout(act_row)

        prog_wrap = QFrame()
        prog_wrap.setObjectName('packProgressCard')
        prog_wrap.setStyleSheet('''
            QFrame#packProgressCard {
                background: #F9ECE6;
                border: 1px solid #EADAD3;
                border-radius: 10px;
            }
        ''')
        pw_lay = QVBoxLayout(prog_wrap)
        pw_lay.setContentsMargins(12, 10, 12, 10)
        pw_lay.setSpacing(6)

        pw_top = QHBoxLayout()
        self._pack_status_lbl = QLabel(tr('等待开始...'))
        self._pack_status_lbl.setFont(ui_font(9.2, QFont.Medium))
        self._pack_status_lbl.setStyleSheet('color: #1D1D1F; background: transparent;')
        self._pack_status_lbl.setWordWrap(True)
        pw_top.addWidget(self._pack_status_lbl, 1)

        self._pack_token_lbl = QLabel('')
        self._pack_token_lbl.setFont(mono_font(8.6, QFont.Bold))
        self._pack_token_lbl.setStyleSheet('color: #C46A00; background: transparent;')
        pw_top.addWidget(self._pack_token_lbl, 0)
        pw_lay.addLayout(pw_top)

        self._pack_progress_bar = QProgressBar()
        self._pack_progress_bar.setRange(0, 100)
        self._pack_progress_bar.setValue(0)
        self._pack_progress_bar.setTextVisible(False)
        self._pack_progress_bar.setFixedHeight(6)
        self._pack_progress_bar.setStyleSheet('''
            QProgressBar {
                background: #F3E3DC;
                border: none;
                border-radius: 3px;
            }
            QProgressBar::chunk {
                background: #FF9500;
                border-radius: 3px;
            }
        ''')
        pw_lay.addWidget(self._pack_progress_bar)
        prog_wrap.setVisible(_is_thread_running(self._pack_build_thread))
        self._pack_progress_wrap = prog_wrap
        bi_lay.addWidget(prog_wrap)

        cr_lay.addWidget(builtin_box)

        # ---- 子面板 B：AI 编程工具制作（调用内置 Skill，复制提示词 + 检测/导入） ----
        ext_box = QWidget()
        ext_box.setStyleSheet('background: transparent;')
        ex_lay = QVBoxLayout(ext_box)
        ex_lay.setContentsMargins(0, 0, 0, 0)
        ex_lay.setSpacing(10)
        self._pack_external_box = ext_box

        ext_guide = QLabel(
            tr(
                '1. 在上方输入游戏名称后点击「复制制作提示词」；\n'
                '2. 粘贴给 AI 编程工具（如 Claude Code、Codex、Cursor、Trae、OpenCode 等），工具会自动读取软件内置 Skill 制作词库并直接写入词库目录；\n'
                '3. 制作完成后回到这里点击「检测词库包」，即可校验并加入可选游戏。'
            )
        )
        ext_guide.setWordWrap(True)
        ext_guide.setFont(ui_font(9.0, QFont.Medium))
        ext_guide.setStyleSheet(
            'color: #57534E; background: #F9ECE6; border: 1px solid #EADAD3; '
            'border-radius: 10px; padding: 10px 12px;'
        )
        ex_lay.addWidget(ext_guide)

        self._pack_prompt_preview = QTextEdit()
        self._pack_prompt_preview.setReadOnly(True)
        self._pack_prompt_preview.setFixedHeight(106)
        self._pack_prompt_preview.setFont(mono_font(8.5, QFont.Medium))
        self._pack_prompt_preview.setStyleSheet('''
            QTextEdit {
                padding: 8px 10px;
                border: 1px solid #DECBC2;
                border-radius: 9px;
                background: #F9ECE6;
                color: #57534E;
            }
        ''')
        attach_smooth_scroll(self._pack_prompt_preview)
        ex_lay.addWidget(self._pack_prompt_preview)

        ext_btn_row1 = QHBoxLayout()
        ext_btn_row1.setSpacing(8)
        self._pack_copy_btn = AnimatedPrimaryButton(tr('复制制作提示词'), variant='primary', radius=9)
        self._pack_copy_btn.setFont(ui_font(9.4, QFont.Bold))
        self._pack_copy_btn.setFixedHeight(36)
        self._pack_copy_btn.clicked.connect(self._on_copy_external_prompt)
        ext_btn_row1.addWidget(self._pack_copy_btn)

        self._pack_scan_btn = AnimatedSecondaryButton(tr('检测词库包'), variant='outline', radius=9)
        self._pack_scan_btn.setFont(ui_font(9.2, QFont.Bold))
        self._pack_scan_btn.setFixedHeight(36)
        self._pack_scan_btn.clicked.connect(self._on_scan_external_packs)
        ext_btn_row1.addWidget(self._pack_scan_btn)
        ext_btn_row1.addStretch(1)
        ex_lay.addLayout(ext_btn_row1)

        ext_btn_row2 = QHBoxLayout()
        ext_btn_row2.setSpacing(8)
        self._pack_import_btn = AnimatedSecondaryButton(tr('导入 JSON 文件'), variant='outline', radius=8)
        self._pack_import_btn.setFont(ui_font(8.8, QFont.Medium))
        self._pack_import_btn.setFixedHeight(32)
        self._pack_import_btn.clicked.connect(self._on_import_pack_from_file)
        ext_btn_row2.addWidget(self._pack_import_btn)

        self._pack_open_dir_btn = AnimatedSecondaryButton(tr('打开词库目录'), variant='ghost', radius=8)
        self._pack_open_dir_btn.setFont(ui_font(8.8, QFont.Medium))
        self._pack_open_dir_btn.setFixedHeight(32)
        self._pack_open_dir_btn.clicked.connect(self._on_open_packs_dir)
        ext_btn_row2.addWidget(self._pack_open_dir_btn)
        ext_btn_row2.addStretch(1)
        ex_lay.addLayout(ext_btn_row2)

        self._pack_ext_status_lbl = QLabel('')
        self._pack_ext_status_lbl.setWordWrap(True)
        self._pack_ext_status_lbl.setFont(ui_font(8.9, QFont.Medium))
        self._pack_ext_status_lbl.setStyleSheet('color: #57534E; background: transparent;')
        self._pack_ext_status_lbl.hide()
        ex_lay.addWidget(self._pack_ext_status_lbl)

        cr_lay.addWidget(ext_box)
        cr_lay.addStretch(1)
        c.addWidget(create_box)

        self._sync_packs_sub_tab_visibility()
        self._sync_pack_mode_visibility()
        self._refresh_external_prompt_preview()
        self._refresh_existing_packs_list()
        self._refresh_online_packs_list()

    def _on_packs_sub_tab_changed(self, sub_key: str):
        if sub_key not in ('installed', 'online', 'create'):
            sub_key = 'installed'
        self._packs_sub_tab = sub_key
        if self._packs_sub_seg is not None and self._packs_sub_seg.current_key() != sub_key:
            self._packs_sub_seg.set_current(sub_key, animate=True)
        self._sync_packs_sub_tab_visibility()
        if sub_key == 'online':
            if self._pack_catalog is None and not self._pack_catalog_checking:
                self.start_pack_catalog_check(manual=False)
            else:
                self._refresh_online_packs_list()

    def _sync_packs_sub_tab_visibility(self):
        tab = self._packs_sub_tab
        if self._packs_installed_box is not None:
            self._packs_installed_box.setVisible(tab == 'installed')
        if self._packs_online_box is not None:
            self._packs_online_box.setVisible(tab == 'online')
        if self._packs_create_box is not None:
            self._packs_create_box.setVisible(tab == 'create')

    def _on_online_search_changed(self, text: str):
        self._online_pack_search_cache = str(text or '')
        self._refresh_online_packs_list()

    def _on_save_pack_repo_source(self):
        if self._pack_repo_edit is None:
            return
        raw = self._pack_repo_edit.text().strip()
        if raw:
            kind, target = normalize_pack_repo_source(raw)
            if not kind or not target:
                _show_message_box(
                    self,
                    QMessageBox.Warning,
                    tr('提示'),
                    tr('自定义词库仓库源格式无效，请填写 owner/repo 或以 .json 结尾的清单链接。'),
                )
                return
        config['pack_repo_source'] = raw
        save_config(config)
        self.start_pack_catalog_check(manual=True)

    def _on_reset_pack_repo_source(self):
        config['pack_repo_source'] = ''
        save_config(config)
        if self._pack_repo_edit is not None:
            self._pack_repo_edit.setText('')
        if self._online_status_lbl is not None:
            self._online_status_lbl.setText(tr('已恢复默认官方词库源（miaoyu2233/Foxo-Packs）。'))
        self.start_pack_catalog_check(manual=True)

    def start_pack_catalog_check(self, manual: bool = False):
        if self._pack_catalog_checking:
            return
        self._pack_catalog_checking = True
        if self._pack_check_updates_btn is not None:
            self._pack_check_updates_btn.setEnabled(False)
        if self._online_check_btn is not None:
            self._online_check_btn.setEnabled(False)
        if self._online_status_lbl is not None:
            self._online_status_lbl.setStyleSheet('color: #57534E; background: transparent;')
            self._online_status_lbl.setText(tr('正在检查在线词库...'))

        th = _PackCatalogCheckThread(source=get_configured_pack_repo_source(), parent=self)
        self._pack_catalog_thread = th
        self._retiring_threads.add(th)
        th.checked.connect(lambda res, m=manual: self._on_pack_catalog_checked(res, m))
        th.finished.connect(lambda t=th: (
            self._retiring_threads.discard(t),
            t.deleteLater(),
        ))
        th.start()

    def _on_pack_catalog_checked(self, res: PackCatalogResult, manual: bool = False):
        self._pack_catalog_checking = False
        self._pack_catalog_thread = None
        if self._pack_check_updates_btn is not None:
            self._pack_check_updates_btn.setEnabled(not self._pack_syncing)
        if self._online_check_btn is not None:
            self._online_check_btn.setEnabled(not self._pack_syncing)

        if res is not None and res.status == 'ok':
            self._pack_catalog = res
            self._pack_updates = compute_pack_updates(res)
            self._sync_packs_nav_badge()
            if self._current_tab == 'packs':
                self._refresh_existing_packs_list()
                self._refresh_online_packs_list()
            if manual and self._packs_sub_tab == 'installed':
                if self._pack_updates:
                    _show_message_box(
                        self,
                        QMessageBox.Information,
                        tr('检查词库更新'),
                        tr('检测到 {n} 个已安装词库有新版本可用', n=len(self._pack_updates)),
                    )
                else:
                    _show_message_box(
                        self,
                        QMessageBox.Information,
                        tr('检查词库更新'),
                        tr('未发现可更新的已安装词库，当前均为最新版本。'),
                    )
        else:
            err = (res.error if res is not None else '') or ''
            if self._online_status_lbl is not None:
                self._online_status_lbl.setStyleSheet('color: #D70015; background: transparent;')
                self._online_status_lbl.setText(err)
            if manual:
                _show_message_box(
                    self,
                    QMessageBox.Warning,
                    tr('在线词库检查失败'),
                    err or tr('检查更新失败：{err}', err='Unknown'),
                )

    def _start_online_pack_sync(self, tasks):
        if not tasks or self._pack_syncing:
            return
        self._pack_syncing = True
        if self._pack_check_updates_btn is not None:
            self._pack_check_updates_btn.setEnabled(False)
        if self._online_check_btn is not None:
            self._online_check_btn.setEnabled(False)
        if self._pack_update_all_btn is not None:
            self._pack_update_all_btn.setEnabled(False)
        if self._online_update_all_btn is not None:
            self._online_update_all_btn.setEnabled(False)
        if self._online_status_lbl is not None:
            self._online_status_lbl.setStyleSheet('color: #C46A00; background: transparent;')
            if len(tasks) > 1:
                self._online_status_lbl.setText(tr('正在批量更新 {count} 个词库...', count=len(tasks)))
            else:
                self._online_status_lbl.setText(tr('正在同步《{name}》...', name=tasks[0][0].name))
        self._refresh_existing_packs_list()
        self._refresh_online_packs_list()

        pref_key = ''
        if self._pack_catalog is not None and getattr(self._pack_catalog, 'source_key', '') not in ('', 'cache', 'custom'):
            pref_key = self._pack_catalog.source_key
        th = _PackSyncThread(
            tasks=tasks,
            source=get_configured_pack_repo_source(),
            preferred_source_key=pref_key,
            parent=self,
        )
        self._pack_sync_thread = th
        self._retiring_threads.add(th)
        th.progress.connect(self._on_pack_sync_progress)
        th.finished_results.connect(self._on_pack_sync_finished)
        th.finished.connect(lambda t=th: (
            self._retiring_threads.discard(t),
            t.deleteLater(),
        ))
        th.start()

    def _on_pack_sync_progress(self, idx: int, total: int, name: str):
        if self._online_status_lbl is not None:
            prefix = f'[{idx}/{total}] ' if total > 1 else ''
            self._online_status_lbl.setText(prefix + tr('正在同步《{name}》...', name=name))

    def _on_pack_sync_finished(self, results: list, errors: list):
        self._pack_syncing = False
        self._pack_sync_thread = None
        if self._pack_check_updates_btn is not None:
            self._pack_check_updates_btn.setEnabled(not self._pack_catalog_checking)
        if self._online_check_btn is not None:
            self._online_check_btn.setEnabled(not self._pack_catalog_checking)
        if self._pack_update_all_btn is not None:
            self._pack_update_all_btn.setEnabled(True)
        if self._online_update_all_btn is not None:
            self._online_update_all_btn.setEnabled(True)

        from foxo.game_pack import pack_manager
        pack_manager.reload()
        self._pack_known_ids = {pid for pid, _n, _t, _e in pack_manager.list_packs()}
        if self._pack_catalog is not None:
            self._pack_updates = compute_pack_updates(self._pack_catalog)
        self._sync_packs_nav_badge()
        self._refresh_existing_packs_list()
        self._refresh_online_packs_list()
        self.packs_changed.emit()

        if errors:
            err_text = '\n'.join(errors)
            _show_message_box(self, QMessageBox.Warning, tr('词库同步失败'), err_text)
        if not results:
            return

        if len(results) == 1:
            r: PackSyncResult = results[0]
            if r.action == 'installed':
                msg = tr(
                    '已安装「{name}」（v{ver}，{nt} 术语 / {ne} 直替）',
                    name=r.name, ver=r.new_version, nt=r.terms_count, ne=r.entries_count,
                )
                ret = _show_message_box(
                    self,
                    QMessageBox.Question,
                    tr('词库同步完成'),
                    msg + '\n\n' + tr('是否立即启用新安装的「{name}」？', name=r.name),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes,
                )
                if ret == QMessageBox.Yes:
                    self._activate_game_pack(r.pack_id)
                return
            if r.action == 'reset':
                msg = tr(
                    '已重置「{name}」为官方原版（v{ver}，{nt} 术语 / {ne} 直替）',
                    name=r.name, ver=r.new_version, nt=r.terms_count, ne=r.entries_count,
                )
            else:
                st = r.merge_stats
                msg = tr(
                    '已更新「{name}」（v{old} -> v{new}）：新增 {at} 术语 / {ae} 直替，修正 {ut} 术语 / {ue} 直替，保留 {pt} 术语 / {pe} 直替本地修改',
                    name=r.name,
                    old=r.old_version or '?',
                    new=r.new_version,
                    at=st.added_terms if st else 0,
                    ae=st.added_entries if st else 0,
                    ut=st.updated_terms if st else 0,
                    ue=st.updated_entries if st else 0,
                    pt=st.preserved_custom_terms if st else 0,
                    pe=st.preserved_custom_entries if st else 0,
                )
            _show_message_box(self, QMessageBox.Information, tr('词库同步完成'), msg)
        else:
            _show_message_box(
                self,
                QMessageBox.Information,
                tr('词库同步完成'),
                tr('已完成 {count} 个词库的在线更新，均已保留您的本地自定义修改。', count=len(results)),
            )

    def _on_update_all_packs_clicked(self):
        if not self._pack_updates:
            return
        tasks = [(item, 'smart_merge') for item in self._pack_updates.values()]
        self._start_online_pack_sync(tasks)

    def _on_reset_official_pack_clicked(self, remote_item: RemotePackItem):
        ret = _show_message_box(
            self,
            QMessageBox.Warning,
            tr('确认重置为官方原版'),
            tr(
                '确定将「{name}」重置为官方原版（v{ver}）吗？\n\n这会覆盖您对该词库包的本地修改与停用设置，此操作不可撤销。',
                name=remote_item.name,
                ver=remote_item.version,
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ret == QMessageBox.Yes:
            self._start_online_pack_sync([(remote_item, 'reset_official')])

    def _refresh_online_packs_list(self):
        if self._online_pack_list_layout is None:
            return
        self._clear_layout(self._online_pack_list_layout)

        cat = self._pack_catalog
        if self._online_update_all_btn is not None:
            n_upd = len(self._pack_updates or {})
            self._online_update_all_btn.setVisible(n_upd > 0)
            self._online_update_all_btn.setText(tr('一键更新全部 ({n})', n=n_upd))

        if cat is None or cat.status != 'ok':
            if self._online_status_lbl is not None and not self._pack_catalog_checking:
                self._online_status_lbl.setStyleSheet('color: #57534E; background: transparent;')
                self._online_status_lbl.setText(tr('在线词库目录暂未加载，点击「检查更新」获取最新词库列表'))
            return

        if self._online_status_lbl is not None and not self._pack_catalog_checking and not self._pack_syncing:
            self._online_status_lbl.setStyleSheet('color: #57534E; background: transparent;')
            self._online_status_lbl.setText(
                tr('在线词库来源：{source}（共 {n} 个）', source=cat.source_label or cat.repo_source, n=len(cat.packs))
            )

        q = self._online_pack_search_cache.strip().lower()
        items = [
            p for p in cat.packs
            if not q or (
                q in p.name.lower()
                or q in p.pack_id.lower()
                or q in p.src_lang.lower()
                or q in p.dest_lang.lower()
                or q in p.description.lower()
            )
        ]

        if not items:
            empty_lbl = QLabel(tr('未找到匹配的在线词库'))
            empty_lbl.setFont(ui_font(9.2, QFont.Medium))
            empty_lbl.setStyleSheet('color: #8A827C; background: transparent; padding: 12px 4px;')
            self._online_pack_list_layout.addWidget(empty_lbl)
            return

        from foxo.game_pack import pack_manager
        for remote in items:
            local_pack = pack_manager.get_pack(remote.pack_id)
            is_installed = local_pack is not None
            has_upd = remote.pack_id in self._pack_updates

            card = QFrame()
            card.setObjectName('onlinePackRowCard')
            if has_upd:
                card.setStyleSheet(tqss('''
                    QFrame#onlinePackRowCard {
                        background: #FDF8F5;
                        border: 1.25px solid #FF9500;
                        border-radius: 10px;
                    }
                '''))
            else:
                card.setStyleSheet(tqss('''
                    QFrame#onlinePackRowCard {
                        background: #F9ECE6;
                        border: 1px solid #EADAD3;
                        border-radius: 10px;
                    }
                '''))
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 10, 14, 10)
            cl.setSpacing(6)

            t_row = QHBoxLayout()
            t_row.setContentsMargins(0, 0, 0, 0)
            t_row.setSpacing(6)
            name_lbl = QLabel(remote.name)
            name_lbl.setFont(ui_font(9.8, QFont.Bold))
            name_lbl.setStyleSheet('color: #1D1D1F; background: transparent;')
            name_lbl.setWordWrap(True)
            t_row.addWidget(name_lbl, 1)

            ver_lbl = QLabel(f'v{remote.version}')
            ver_lbl.setFont(ui_font(8.0, QFont.Bold))
            ver_lbl.setStyleSheet(tqss(
                'color: #57534E; background: #EDE0D9; border: 1px solid #DECBC2; '
                'border-radius: 6px; padding: 1px 6px;'
            ))
            t_row.addWidget(ver_lbl, 0, Qt.AlignTop)

            lang_lbl = QLabel(f'{remote.src_lang} -> {remote.dest_lang}')
            lang_lbl.setFont(ui_font(8.0, QFont.Medium))
            lang_lbl.setStyleSheet(tqss(
                'color: #57534E; background: #FDF8F5; border: 1px solid #EADAD3; '
                'border-radius: 6px; padding: 1px 6px;'
            ))
            t_row.addWidget(lang_lbl, 0, Qt.AlignTop)

            if remote.reference is not None:
                ref_badge = QLabel(tr('含官方中文参考库'))
                ref_badge.setFont(ui_font(8.0, QFont.Medium))
                ref_badge.setStyleSheet(tqss(
                    'color: #C46A00; background: #FAEBDD; border: 1px solid #F0C999; '
                    'border-radius: 6px; padding: 1px 6px;'
                ))
                t_row.addWidget(ref_badge, 0, Qt.AlignTop)

            cl.addLayout(t_row)

            size_kb = max(1, (remote.size_bytes + 512) // 1024) if remote.size_bytes else 0
            meta_txt = f'ID: {remote.pack_id} · {remote.terms_count} / {remote.entries_count}'
            if remote.updated_at:
                meta_txt += f' · {remote.updated_at}'
            if size_kb:
                meta_txt += f' · {size_kb} KB'
            meta_lbl = QLabel(meta_txt)
            meta_lbl.setFont(ui_font(8.4, QFont.Medium))
            meta_lbl.setStyleSheet('color: #8A827C; background: transparent;')
            meta_lbl.setWordWrap(True)
            cl.addWidget(meta_lbl)

            desc_text = remote.changelog or remote.description
            if desc_text:
                d_lbl = QLabel(desc_text)
                d_lbl.setWordWrap(True)
                d_lbl.setFont(ui_font(8.6, QFont.Medium))
                d_lbl.setStyleSheet('color: #57534E; background: transparent;')
                cl.addWidget(d_lbl)

            act_row = QHBoxLayout()
            act_row.setContentsMargins(0, 2, 0, 0)
            act_row.setSpacing(6)
            act_row.addStretch(1)

            if is_installed:
                rst_btn = AnimatedSecondaryButton(tr('重置原版'), variant='ghost', radius=8)
                rst_btn.setFont(ui_font(8.4, QFont.Medium))
                rst_btn.setFixedHeight(28)
                rst_btn.setEnabled(not self._pack_syncing)
                rst_btn.clicked.connect(lambda _c=False, r=remote: self._on_reset_official_pack_clicked(r))
                act_row.addWidget(rst_btn)

            if not is_installed:
                dl_btn = AnimatedPrimaryButton(tr('下载安装'), variant='primary', radius=8)
                dl_btn.setFont(ui_font(8.5, QFont.Bold))
                dl_btn.setFixedHeight(28)
                dl_btn.setEnabled(not self._pack_syncing)
                dl_btn.clicked.connect(
                    lambda _c=False, r=remote: self._start_online_pack_sync([(r, 'smart_merge')])
                )
                act_row.addWidget(dl_btn)
            elif has_upd:
                up_btn = AnimatedPrimaryButton(tr('更新到 v{ver}', ver=remote.version), variant='primary', radius=8)
                up_btn.setFont(ui_font(8.5, QFont.Bold))
                up_btn.setFixedHeight(28)
                up_btn.setEnabled(not self._pack_syncing)
                up_btn.clicked.connect(
                    lambda _c=False, r=remote: self._start_online_pack_sync([(r, 'smart_merge')])
                )
                act_row.addWidget(up_btn)
            else:
                ok_btn = AnimatedSecondaryButton(tr('已是最新'), variant='ghost', radius=8)
                ok_btn.setFont(ui_font(8.4, QFont.Medium))
                ok_btn.setFixedHeight(28)
                ok_btn.setEnabled(False)
                act_row.addWidget(ok_btn)

            cl.addLayout(act_row)

            self._online_pack_list_layout.addWidget(card)

    def _on_pack_build_mode_changed(self, mode_key: str):
        self._pack_build_mode = 'external' if mode_key == 'external' else 'builtin'
        if self._pack_mode_seg is not None and self._pack_mode_seg.current_key() != self._pack_build_mode:
            self._pack_mode_seg.set_current(self._pack_build_mode, animate=True)
        self._sync_pack_mode_visibility()
        if self._pack_build_mode == 'external':
            self._refresh_external_prompt_preview()

    def _sync_pack_mode_visibility(self):
        is_builtin = (self._pack_build_mode == 'builtin')
        if self._pack_builtin_box is not None:
            self._pack_builtin_box.setVisible(is_builtin)
        if self._pack_external_box is not None:
            self._pack_external_box.setVisible(not is_builtin)

    def _on_pack_search_toggled(self, checked: bool):
        self._pack_enable_search = bool(checked)

    def _on_pack_inputs_changed(self):
        if self._pack_game_name_edit is not None:
            self._pack_game_name_cache = self._pack_game_name_edit.text()
        if self._pack_ref_edit is not None:
            self._pack_ref_cache = self._pack_ref_edit.toPlainText()
        if self._pack_build_mode == 'external':
            self._refresh_external_prompt_preview()

    def _refresh_external_prompt_preview(self):
        if self._pack_prompt_preview is None:
            return
        gname = self._pack_game_name_cache.strip()
        prompt_text, _pid, _tpath = build_external_pack_prompt(
            game_name=gname or tr('请输入游戏名称'),
            src_lang=config.get('src_lang', 'ja'),
            dest_lang=config.get('dest_lang', 'zh-CN'),
            reference_text=self._pack_ref_cache,
        )
        self._pack_prompt_preview.setPlainText(prompt_text)

    def _set_external_status(self, text: str, is_error: bool = False):
        if self._pack_ext_status_lbl is None:
            return
        color = '#D70015' if is_error else '#1F8E3D'
        self._pack_ext_status_lbl.setStyleSheet(f'color: {color}; background: transparent;')
        self._pack_ext_status_lbl.setText(text)
        self._pack_ext_status_lbl.show()

    def _on_copy_external_prompt(self):
        gname = self._pack_game_name_cache.strip()
        if not gname:
            _show_message_box(self, QMessageBox.Warning, tr('提示'), tr('请先在上方输入要翻译的游戏名称。'))
            if self._pack_game_name_edit is not None:
                self._pack_game_name_edit.setFocus()
            return
        prompt_text, pid, target_path = build_external_pack_prompt(
            game_name=gname,
            src_lang=config.get('src_lang', 'ja'),
            dest_lang=config.get('dest_lang', 'zh-CN'),
            reference_text=self._pack_ref_cache,
        )
        if self._pack_prompt_preview is not None:
            self._pack_prompt_preview.setPlainText(prompt_text)
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(prompt_text)
        self._set_external_status(
            tr('已复制 Skill 制作提示词到剪贴板。粘贴给 AI 编程工具生成 {fname} 后，点击「检测词库包」即可启用。', fname=f'{pid}.json')
        )

    def _on_scan_external_packs(self):
        report = scan_and_validate_packs(known_ids=self._pack_known_ids)
        new_packs = report.get('new_packs') or []
        invalid_files = report.get('invalid_files') or []
        self._pack_known_ids = {p['pack_id'] for p in (report.get('valid_packs') or [])}
        self._refresh_existing_packs_list()
        self.packs_changed.emit()

        if new_packs:
            names = ', '.join(
                f"{p['name']} ({p['terms_count']}/{p['entries_count']})" for p in new_packs
            )
            self._set_external_status(tr('已检测到新词库包并加入可选游戏：{names}', names=names))
            newest = new_packs[0]
            ret = _show_message_box(
                self,
                QMessageBox.Question,
                tr('检测到新词库包'),
                tr(
                    '已检测到新的游戏词库包「{name}」（{nt} 术语 / {ne} 直替）并加入顶栏可选游戏。\n\n是否立即切换为当前游戏？',
                    name=newest['name'],
                    nt=newest['terms_count'],
                    ne=newest['entries_count'],
                ),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if ret == QMessageBox.Yes:
                self._activate_game_pack(newest['pack_id'])
        elif invalid_files:
            err_lines = '\n'.join(f'- {fn}: {err}' for fn, err in invalid_files[:5])
            self._set_external_status(tr('检测到格式有误的词库文件，请检查 JSON 语法。'), is_error=True)
            _show_message_box(
                self,
                QMessageBox.Warning,
                tr('词库文件校验失败'),
                tr('以下文件无法作为 Foxo 词库包加载：\n{errs}', errs=err_lines),
            )
        else:
            self._set_external_status(
                tr('未发现新增词库包（当前共 {n} 个有效词库包）。请确认 AI 编程工具已保存至 data/packs/ 目录。', n=len(self._pack_known_ids))
            )

    def _on_import_pack_from_file(self):
        fpath, _ = QFileDialog.getOpenFileName(
            self,
            tr('选择游戏词库包 JSON 文件'),
            '',
            tr('JSON 词库包 (*.json)'),
        )
        if not fpath:
            return
        try:
            info = import_pack_from_file(fpath)
        except Exception as e:
            self._set_external_status(str(e), is_error=True)
            _show_message_box(self, QMessageBox.Warning, tr('导入失败'), str(e))
            return
        self._pack_known_ids.add(info['pack_id'])
        self._refresh_existing_packs_list()
        self.packs_changed.emit()
        self._set_external_status(
            tr(
                '已导入词库包「{name}」（{nt} 术语 / {ne} 直替），已加入可选游戏。',
                name=info['name'], nt=info['terms_count'], ne=info['entries_count'],
            )
        )
        ret = _show_message_box(
            self,
            QMessageBox.Question,
            tr('导入成功'),
            tr(
                '已保存专属游戏词库包「{name}」（{nt} 术语 / {ne} 直替）。\n\n是否立即切换为当前游戏？',
                name=info['name'], nt=info['terms_count'], ne=info['entries_count'],
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ret == QMessageBox.Yes:
            self._activate_game_pack(info['pack_id'])

    def _on_open_packs_dir(self):
        from foxo.game_pack import PACKS_DIR
        os.makedirs(PACKS_DIR, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(PACKS_DIR))

    def _on_start_pack_build(self):
        if _is_thread_running(self._pack_build_thread):
            return
        gname = self._pack_game_name_cache.strip()
        if not gname:
            _show_message_box(self, QMessageBox.Warning, tr('提示'), tr('请先输入要翻译的游戏名称。'))
            if self._pack_game_name_edit is not None:
                self._pack_game_name_edit.setFocus()
            return

        prov = resolve_pack_builder_provider(
            ai_cfg=config.get('ai'),
            translation_source=config.get('translation_source'),
        )
        if not prov['supported']:
            _show_message_box(self, QMessageBox.Warning, tr('当前接口不支持'), prov['reason'])
            return

        tier_text = tr('标准完整包（约 12k-25k Token）')
        search_text = tr('开启（将额外产生官方联网搜索调用费与网页输入 Token）') if self._pack_enable_search else tr('关闭（仅使用模型已有知识）')
        confirm_msg = tr(
            '即将使用您的 API 制作《{game}》专属词库包，此操作会消耗一定量 Token：\n\n'
            '接口与模型：{provider} / {model}\n'
            '制作规模：{tier}\n'
            '联网搜索：{search}\n\n'
            '确认开始制作吗？',
            game=gname,
            provider=prov['provider_label'],
            model=prov['model'],
            tier=tier_text,
            search=search_text,
        )
        ret = _show_message_box(
            self,
            QMessageBox.Question,
            tr('确认消耗 Token 制作词库包'),
            confirm_msg,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ret != QMessageBox.Yes:
            return

        if self._pack_start_btn is not None:
            self._pack_start_btn.setEnabled(False)
        if self._pack_cancel_btn is not None:
            self._pack_cancel_btn.show()
        if self._pack_progress_wrap is not None:
            self._pack_progress_wrap.show()
        if self._pack_progress_bar is not None:
            self._pack_progress_bar.setValue(8)
        if self._pack_status_lbl is not None:
            self._pack_status_lbl.setStyleSheet('color: #1D1D1F; background: transparent;')
            self._pack_status_lbl.setText(tr('正在准备制作《{game}》词库包...', game=gname))
        if self._pack_token_lbl is not None:
            self._pack_token_lbl.setText('')

        th = _PackBuildThread(
            game_name=gname,
            ai_cfg=config.get('ai') or {},
            translation_source=config.get('translation_source', 'ai'),
            tier='standard',
            enable_search=self._pack_enable_search,
            reference_text=self._pack_ref_cache,
            src_lang=config.get('src_lang', 'ja'),
            dest_lang=config.get('dest_lang', 'zh-CN'),
            parent=self,
        )
        th.progress.connect(self._on_pack_build_progress)
        th.finished_result.connect(self._on_pack_build_finished)
        th.failed.connect(self._on_pack_build_failed)
        self._pack_build_thread = th
        th.start()

    def _on_cancel_pack_build(self):
        if _is_thread_running(self._pack_build_thread):
            self._pack_build_thread.cancel()
            if self._pack_status_lbl is not None:
                self._pack_status_lbl.setText(tr('正在停止制作，请稍候...'))

    def _on_pack_build_progress(self, step: int, total: int, msg: str, usage: dict):
        if self._pack_status_lbl is not None:
            self._pack_status_lbl.setText(f'[{step}/{total}] {msg}')
        if self._pack_progress_bar is not None and total > 0:
            pct = max(10, min(95, int((step - 0.35) / total * 100)))
            self._pack_progress_bar.setValue(pct)
        if self._pack_token_lbl is not None and isinstance(usage, dict):
            tt = int(usage.get('total_tokens') or 0)
            req = int(usage.get('requests') or 0)
            if tt > 0:
                self._pack_token_lbl.setText(tr('{tt} Tokens / {req} 次', tt=tt, req=req))

    def _finish_pack_build_ui_state(self):
        self._pack_build_thread = None
        prov = resolve_pack_builder_provider(
            ai_cfg=config.get('ai'),
            translation_source=config.get('translation_source'),
        )
        if self._pack_start_btn is not None:
            self._pack_start_btn.setEnabled(bool(prov['supported']))
        if self._pack_cancel_btn is not None:
            self._pack_cancel_btn.hide()

    def _on_pack_build_finished(self, res: dict):
        self._finish_pack_build_ui_state()
        usage = res.get('usage') or {}
        tt = int(usage.get('total_tokens') or 0)
        req = int(usage.get('requests') or 0)
        if self._pack_token_lbl is not None and tt > 0:
            self._pack_token_lbl.setText(tr('{tt} Tokens / {req} 次', tt=tt, req=req))

        if res.get('cancelled'):
            if self._pack_progress_bar is not None:
                self._pack_progress_bar.setValue(0)
            if self._pack_status_lbl is not None:
                self._pack_status_lbl.setText(tr('已停止词库包制作。'))
            partial = res.get('partial_pack')
            if isinstance(partial, dict):
                ret = _show_message_box(
                    self,
                    QMessageBox.Question,
                    tr('保留已生成的词条'),
                    tr(
                        '制作已中止，但已完成部分词条（{nt} 术语 / {ne} 直替，已消耗约 {tt} Tokens）。\n\n是否保存这些已生成的词条以免浪费额度？',
                        nt=len(partial.get('terms') or {}),
                        ne=len(partial.get('entries') or []),
                        tt=tt,
                    ),
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes,
                )
                if ret == QMessageBox.Yes:
                    is_fork = bool(res.get('forked'))
                    pid, _fp, _nt, _ne = save_pack_data(
                        partial,
                        merge_existing=not is_fork,
                        preserve_id=bool(is_fork or res.get('is_update')),
                    )
                    from foxo.game_pack import pack_manager
                    pack_manager.reload()
                    self._pack_known_ids.add(pid)
                    self._refresh_existing_packs_list()
                    self.packs_changed.emit()
            return

        if self._pack_progress_bar is not None:
            self._pack_progress_bar.setValue(100)

        pid = res.get('pack_id', '')
        if pid:
            self._pack_known_ids.add(pid)
        self._refresh_existing_packs_list()
        self.packs_changed.emit()

        if res.get('is_update'):
            if res.get('up_to_date'):
                if self._pack_status_lbl is not None:
                    self._pack_status_lbl.setStyleSheet('color: #1F8E3D; background: transparent;')
                    self._pack_status_lbl.setText(
                        tr('词库已是最新：{name}（未检出新增词条）', name=res.get('name', ''))
                    )
                _show_message_box(
                    self,
                    QMessageBox.Information,
                    tr('词库已是最新'),
                    tr(
                        '已完成《{name}》联网检查，未发现需要补充的新增词条。\n\n'
                        '- 当前总计：{nt} 术语 / {ne} 直替\n'
                        '- 本次消耗：约 {tt} Tokens（{req} 次请求）',
                        name=res.get('name', ''),
                        nt=res.get('terms_count', 0),
                        ne=res.get('entries_count', 0),
                        tt=tt,
                        req=req,
                    ),
                    QMessageBox.Ok,
                    QMessageBox.Ok,
                )
            else:
                at = res.get('added_terms', 0)
                ae = res.get('added_entries', 0)
                if res.get('forked'):
                    if self._pack_status_lbl is not None:
                        self._pack_status_lbl.setStyleSheet('color: #1F8E3D; background: transparent;')
                        self._pack_status_lbl.setText(
                            tr('已创建个人版词库：{name}（新增 {at} 术语 / {ae} 直替）', name=res.get('name', ''), at=at, ae=ae)
                        )
                    ret = _show_message_box(
                        self,
                        QMessageBox.Question,
                        tr('已创建个人版词库包'),
                        tr(
                            '已基于官方词库创建新的个人版词库「{name}」（v{ver}），原官方词库已完整保留：\n'
                            '- 本次新增：{at} 条术语 / {ae} 条直替\n'
                            '- 词库总计：{nt} 条术语 / {ne} 条直替\n'
                            '- 累计消耗：约 {tt} Tokens（{req} 次请求）\n\n'
                            '是否立即切换为该个人版词库？',
                            name=res.get('name', ''),
                            ver=res.get('version', '1.0.1'),
                            at=at,
                            ae=ae,
                            nt=res.get('terms_count', 0),
                            ne=res.get('entries_count', 0),
                            tt=tt,
                            req=req,
                        ),
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.Yes,
                    )
                    if ret == QMessageBox.Yes and pid:
                        self._activate_game_pack(pid)
                else:
                    if self._pack_status_lbl is not None:
                        self._pack_status_lbl.setStyleSheet('color: #1F8E3D; background: transparent;')
                        self._pack_status_lbl.setText(
                            tr('词库更新完成：{name}（新增 {at} 术语 / {ae} 直替）', name=res.get('name', ''), at=at, ae=ae)
                        )
                    _show_message_box(
                        self,
                        QMessageBox.Information,
                        tr('专属游戏词库包更新完成'),
                        tr(
                            '已增量更新「{name}」（v{ver}），原有词条已完整保留：\n'
                            '- 本次新增：{at} 条术语 / {ae} 条直替\n'
                            '- 更新后总计：{nt} 条术语 / {ne} 条直替\n'
                            '- 累计消耗：约 {tt} Tokens（{req} 次请求）',
                            name=res.get('name', ''),
                            ver=res.get('version', '1.0.1'),
                            at=at,
                            ae=ae,
                            nt=res.get('terms_count', 0),
                            ne=res.get('entries_count', 0),
                            tt=tt,
                            req=req,
                        ),
                        QMessageBox.Ok,
                        QMessageBox.Ok,
                    )
            return

        if self._pack_status_lbl is not None:
            self._pack_status_lbl.setStyleSheet('color: #1F8E3D; background: transparent;')
            self._pack_status_lbl.setText(
                tr(
                    '制作完成：{name}（{nt} 术语 / {ne} 直替）',
                    name=res.get('name', ''),
                    nt=res.get('terms_count', 0),
                    ne=res.get('entries_count', 0),
                )
            )

        fam_note = ''
        if res.get('familiarity') == 'low':
            fam_note = '\n\n' + tr('提示：模型对该游戏熟悉度较低，建议打开词库编辑器抽查译名准确度。')

        ret = _show_message_box(
            self,
            QMessageBox.Question,
            tr('专属游戏词库包制作完成'),
            tr(
                '已生成并保存「{name}」词库包：\n'
                '- 核心术语：{nt} 条\n'
                '- 本地直替：{ne} 条\n'
                '- 累计消耗：约 {tt} Tokens（{req} 次请求）{fam}\n\n'
                '是否立即切换为当前游戏？',
                name=res.get('name', ''),
                nt=res.get('terms_count', 0),
                ne=res.get('entries_count', 0),
                tt=tt,
                req=req,
                fam=fam_note,
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ret == QMessageBox.Yes and pid:
            self._activate_game_pack(pid)

    def _on_pack_build_failed(self, err_msg: str):
        self._finish_pack_build_ui_state()
        if self._pack_progress_bar is not None:
            self._pack_progress_bar.setValue(0)
        if self._pack_status_lbl is not None:
            self._pack_status_lbl.setStyleSheet('color: #D70015; background: transparent;')
            self._pack_status_lbl.setText(tr('制作失败：{err}', err=err_msg))
        _show_message_box(self, QMessageBox.Warning, tr('制作失败'), err_msg)

    def _on_refresh_packs_clicked(self):
        from foxo.game_pack import pack_manager
        pack_manager.reload()
        if self._pack_catalog is not None:
            self._pack_updates = compute_pack_updates(self._pack_catalog)
        self._sync_packs_nav_badge()
        self._refresh_existing_packs_list()
        self._refresh_online_packs_list()
        self.packs_changed.emit()

    def _activate_game_pack(self, pack_id: str):
        config['active_game_pack'] = pack_id or 'none'
        save_config(config)
        self._refresh_existing_packs_list()
        self._activate_game_pack_cache_refresh()
        self.packs_changed.emit()

    def _activate_game_pack_cache_refresh(self):
        if self._current_tab == 'perf':
            self._refresh_cache_stats()

    def _delete_custom_pack_clicked(self, pack_id: str, pack_name: str):
        ret = _show_message_box(
            self,
            QMessageBox.Warning,
            tr('删除自定义词库包'),
            tr('确定删除专属游戏词库包「{name}」吗？删除后将无法恢复。', name=pack_name),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ret != QMessageBox.Yes:
            return
        if delete_custom_pack(pack_id):
            if _CACHE_AVAILABLE:
                try:
                    from foxo.translate_cache import clear as clear_cache
                    clear_cache(game_pack=pack_id)
                except Exception:
                    pass
            if config.get('active_game_pack') == pack_id:
                config['active_game_pack'] = 'azur_promilia'
                save_config(config)
            self._pack_known_ids.discard(pack_id)
            if self._pack_catalog is not None:
                self._pack_updates = compute_pack_updates(self._pack_catalog)
            self._sync_packs_nav_badge()
            self._refresh_existing_packs_list()
            self._refresh_online_packs_list()
            self._activate_game_pack_cache_refresh()
            self.packs_changed.emit()

    def _on_update_pack_clicked(self, pack_id: str, pack_name: str):
        """增量更新已有游戏词库包（官方词库自动派生为个人版副本；走百炼/DeepSeek 或外部 Skill）"""
        if not is_ai_update_allowed(pack_id):
            return
        if _is_thread_running(self._pack_build_thread):
            _show_message_box(
                self,
                QMessageBox.Information,
                tr('提示'),
                tr('词库包正在制作或更新中，请等待当前任务完成或点击停止。'),
            )
            return

        from foxo.game_pack import pack_manager
        pack = pack_manager.get_pack(pack_id)
        pack_meta = pack.meta if (pack is not None and isinstance(pack.meta, dict)) else {}
        will_fork = should_fork_on_ai_update(pack_id, pack_meta)

        self._on_packs_sub_tab_changed('create')
        if self._pack_game_name_edit is not None:
            self._pack_game_name_edit.setText(pack_name)

        prov = resolve_pack_builder_provider(
            ai_cfg=config.get('ai'),
            translation_source=config.get('translation_source'),
        )
        if self._pack_build_mode != 'builtin' or not prov['supported']:
            self._on_pack_build_mode_changed('external')
            prompt_text, _pid, _tpath = build_external_update_prompt(
                pack_id, reference_text=self._pack_ref_cache,
            )
            if self._pack_prompt_preview is not None:
                self._pack_prompt_preview.setPlainText(prompt_text)
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(prompt_text)
            if will_fork:
                self._set_external_status(
                    tr(
                        '已复制《{name}》的 Skill 增量更新提示词到剪贴板。粘贴给 AI 编程工具后将基于官方词库创建新的个人版副本（不会修改原官方文件），完成后点击「检测词库包」刷新词库。',
                        name=pack_name,
                    )
                )
            else:
                self._set_external_status(
                    tr(
                        '已复制《{name}》的 Skill 增量更新提示词到剪贴板。粘贴给 AI 编程工具原地更新后，点击「检测词库包」刷新词库。',
                        name=pack_name,
                    )
                )
            return

        updated_str = str(pack_meta.get('updated_at') or '').strip()
        search_text = (
            tr('开启（将额外产生官方联网搜索调用费与网页输入 Token）')
            if self._pack_enable_search else tr('关闭（仅使用模型已有知识）')
        )
        if will_fork:
            confirm_msg = tr(
                '即将使用您的 API 联网增量更新官方词库《{game}》（上次更新：{updated}），此操作会消耗一定量 Token：\n\n'
                '接口与模型：{provider} / {model}\n'
                '联网搜索：{search}\n\n'
                '说明：本次更新不会覆盖原官方词库，而是会复制全部既有词条并合并新增词条，创建一个标记为「个人创建」的新词库包。\n'
                '确认开始更新吗？',
                game=pack_name,
                updated=updated_str or '--',
                provider=prov['provider_label'],
                model=prov['model'],
                search=search_text,
            )
        else:
            confirm_msg = tr(
                '即将使用您的 API 联网增量更新《{game}》词库包（上次更新：{updated}），此操作会消耗一定量 Token：\n\n'
                '接口与模型：{provider} / {model}\n'
                '联网搜索：{search}\n\n'
                '说明：仅增量补充新版本未收录词条，不会覆盖您已有的词条。\n'
                '确认开始更新吗？',
                game=pack_name,
                updated=updated_str or '--',
                provider=prov['provider_label'],
                model=prov['model'],
                search=search_text,
            )
        ret = _show_message_box(
            self,
            QMessageBox.Question,
            tr('确认消耗 Token 增量更新词库包'),
            confirm_msg,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        )
        if ret != QMessageBox.Yes:
            return

        if self._pack_start_btn is not None:
            self._pack_start_btn.setEnabled(False)
        if self._pack_cancel_btn is not None:
            self._pack_cancel_btn.show()
        if self._pack_progress_wrap is not None:
            self._pack_progress_wrap.show()
        if self._pack_progress_bar is not None:
            self._pack_progress_bar.setValue(8)
        if self._pack_status_lbl is not None:
            self._pack_status_lbl.setStyleSheet('color: #1D1D1F; background: transparent;')
            self._pack_status_lbl.setText(tr('正在增量更新《{game}》词库包...', game=pack_name))
        if self._pack_token_lbl is not None:
            self._pack_token_lbl.setText('')

        th = _PackBuildThread(
            game_name=pack_name,
            ai_cfg=config.get('ai') or {},
            translation_source=config.get('translation_source', 'ai'),
            enable_search=self._pack_enable_search,
            reference_text=self._pack_ref_cache,
            update_pack_id=pack_id,
            parent=self,
        )
        th.progress.connect(self._on_pack_build_progress)
        th.finished_result.connect(self._on_pack_build_finished)
        th.failed.connect(self._on_pack_build_failed)
        self._pack_build_thread = th
        th.start()

    def _refresh_existing_packs_list(self):
        if self._pack_list_layout is None:
            return
        self._clear_layout(self._pack_list_layout)

        from foxo.game_pack import pack_manager
        packs = pack_manager.list_packs()
        active_id = config.get('active_game_pack', 'azur_promilia')
        remote_by_id = {
            p.pack_id: p
            for p in (self._pack_catalog.packs if self._pack_catalog is not None and self._pack_catalog.status == 'ok' else [])
        }
        if self._pack_update_banner is not None and self._pack_update_banner_lbl is not None:
            n_upd = len(self._pack_updates or {})
            self._pack_update_banner.setVisible(n_upd > 0)
            if n_upd > 0:
                self._pack_update_banner_lbl.setText(tr('发现 {n} 个词库有可用更新', n=n_upd))
            if self._pack_update_all_btn is not None:
                self._pack_update_all_btn.setEnabled(not self._pack_syncing)

        def _add_pack_row(
            pid: str,
            title: str,
            subtitle: str,
            is_active: bool,
            version_str: str = '',
            is_builtin_official: bool = False,
            pack_origin: str = '',
            remote_update: RemotePackItem | None = None,
            remote_item: RemotePackItem | None = None,
            can_ai_update: bool = False,
            can_edit: bool = False,
            can_delete: bool = False,
        ):
            row_card = QFrame()
            row_card.setObjectName('packRowCard')
            if is_active:
                row_card.setStyleSheet(tqss('''
                    QFrame#packRowCard {
                        background: #FDF8F5;
                        border: 1.25px solid #FF9500;
                        border-radius: 10px;
                    }
                '''))
            else:
                row_card.setStyleSheet(tqss('''
                    QFrame#packRowCard {
                        background: #F9ECE6;
                        border: 1px solid #EADAD3;
                        border-radius: 10px;
                    }
                '''))
            badges = []
            if version_str:
                ver_badge = QLabel(f'v{version_str}')
                ver_badge.setFont(ui_font(7.9, QFont.Bold))
                ver_badge.setStyleSheet(tqss(
                    'color: #57534E; background: #EDE0D9; border: 1px solid #DECBC2; '
                    'border-radius: 6px; padding: 1px 6px;'
                ))
                badges.append(ver_badge)
            if is_builtin_official:
                off_badge = QLabel(tr('官方内置'))
                off_badge.setFont(ui_font(7.9, QFont.Medium))
                off_badge.setStyleSheet(tqss(
                    'color: #57534E; background: #FDF8F5; border: 1px solid #EADAD3; '
                    'border-radius: 6px; padding: 1px 6px;'
                ))
                badges.append(off_badge)
            elif pack_origin == PACK_ORIGIN_OFFICIAL:
                off_badge = QLabel(tr('官方词库'))
                off_badge.setFont(ui_font(7.9, QFont.Medium))
                off_badge.setStyleSheet(tqss(
                    'color: #57534E; background: #FDF8F5; border: 1px solid #EADAD3; '
                    'border-radius: 6px; padding: 1px 6px;'
                ))
                badges.append(off_badge)
            elif pack_origin == PACK_ORIGIN_PERSONAL:
                per_badge = QLabel(tr('个人创建'))
                per_badge.setFont(ui_font(7.9, QFont.Medium))
                per_badge.setStyleSheet(tqss(
                    'color: #C46A00; background: #FDF2E8; border: 1px solid #EED1B4; '
                    'border-radius: 6px; padding: 1px 6px;'
                ))
                badges.append(per_badge)
            if is_active:
                badge = QLabel(tr('当前启用'))
                badge.setFont(ui_font(8.0, QFont.Bold))
                badge.setStyleSheet(tqss(
                    'color: #C46A00; background: #FAEBDD; border: 1px solid #F0C999; '
                    'border-radius: 6px; padding: 1px 6px;'
                ))
                badges.append(badge)
            if remote_update is not None:
                upd_badge = QLabel(tr('可更新 v{ver}', ver=remote_update.version))
                upd_badge.setFont(ui_font(7.9, QFont.Bold))
                upd_badge.setStyleSheet(tqss(
                    'color: #C46A00; background: #FAEBDD; border: 1px solid #FF9500; '
                    'border-radius: 6px; padding: 1px 6px;'
                ))
                badges.append(upd_badge)

            action_btns = []
            delete_btn = None
            if not is_active:
                use_btn = AnimatedSecondaryButton(tr('启用'), variant='outline', radius=8)
                use_btn.setFont(ui_font(8.4, QFont.Bold))
                use_btn.setFixedHeight(28)
                use_btn.clicked.connect(lambda _c=False, target=pid: self._activate_game_pack(target))
                action_btns.append(use_btn)

            if remote_update is not None:
                online_upd_btn = AnimatedPrimaryButton(tr('在线更新'), variant='primary', radius=8)
                online_upd_btn.setFont(ui_font(8.4, QFont.Bold))
                online_upd_btn.setFixedHeight(28)
                online_upd_btn.setEnabled(not self._pack_syncing)
                online_upd_btn.clicked.connect(
                    lambda _c=False, r=remote_update: self._start_online_pack_sync([(r, 'smart_merge')])
                )
                action_btns.append(online_upd_btn)

            if remote_item is not None:
                rst_btn = AnimatedSecondaryButton(tr('重置原版'), variant='ghost', radius=8)
                rst_btn.setFont(ui_font(8.4, QFont.Medium))
                rst_btn.setFixedHeight(28)
                rst_btn.setEnabled(not self._pack_syncing)
                rst_btn.clicked.connect(
                    lambda _c=False, r=remote_item: self._on_reset_official_pack_clicked(r)
                )
                action_btns.append(rst_btn)

            if can_ai_update:
                upd_btn = AnimatedSecondaryButton(tr('AI 补全'), variant='outline', radius=8)
                upd_btn.setFont(ui_font(8.4, QFont.Medium))
                upd_btn.setFixedHeight(28)
                upd_btn.clicked.connect(
                    lambda _c=False, target=pid, nm=title: self._on_update_pack_clicked(target, nm)
                )
                action_btns.append(upd_btn)

            if can_edit:
                ed_btn = AnimatedSecondaryButton(tr('编辑'), variant='ghost', radius=8)
                ed_btn.setFont(ui_font(8.4, QFont.Medium))
                ed_btn.setFixedHeight(28)
                ed_btn.clicked.connect(lambda _c=False, target=pid: self._open_game_dict(pack_id=target))
                action_btns.append(ed_btn)

            if can_delete:
                delete_btn = AnimatedSecondaryButton(tr('删除'), variant='danger_ghost', radius=8)
                delete_btn.setFont(ui_font(8.4, QFont.Medium))
                delete_btn.setFixedHeight(28)
                delete_btn.clicked.connect(
                    lambda _c=False, target=pid, nm=title: self._delete_custom_pack_clicked(target, nm)
                )

            t_lbl = QLabel(title)
            t_lbl.setFont(ui_font(9.8, QFont.Bold if is_active else QFont.Medium))
            t_lbl.setStyleSheet('color: #1D1D1F; background: transparent;')
            t_lbl.setWordWrap(True)

            sub_lbl = QLabel(subtitle)
            sub_lbl.setFont(ui_font(8.5, QFont.Medium))
            sub_lbl.setStyleSheet('color: #8A827C; background: transparent;')
            sub_lbl.setWordWrap(True)

            total_actions = len(action_btns) + (1 if delete_btn is not None else 0)
            compact_single_row = (pid == 'none' and total_actions <= 1)

            if compact_single_row:
                rl = QHBoxLayout(row_card)
                rl.setContentsMargins(14, 10, 14, 10)
                rl.setSpacing(10)

                info_col = QVBoxLayout()
                info_col.setContentsMargins(0, 0, 0, 0)
                info_col.setSpacing(2)

                title_row = QHBoxLayout()
                title_row.setContentsMargins(0, 0, 0, 0)
                title_row.setSpacing(6)
                title_row.addWidget(t_lbl, 1)
                for b in badges:
                    title_row.addWidget(b, 0, Qt.AlignTop)
                info_col.addLayout(title_row)
                info_col.addWidget(sub_lbl)
                rl.addLayout(info_col, 1)
                for btn in action_btns:
                    rl.addWidget(btn)
            else:
                card_lay = QVBoxLayout(row_card)
                card_lay.setContentsMargins(14, 10, 14, 10)
                card_lay.setSpacing(6)

                title_row = QHBoxLayout()
                title_row.setContentsMargins(0, 0, 0, 0)
                title_row.setSpacing(6)
                title_row.addWidget(t_lbl, 1)
                for b in badges:
                    title_row.addWidget(b, 0, Qt.AlignTop)
                card_lay.addLayout(title_row)

                card_lay.addWidget(sub_lbl)

                if total_actions > 0:
                    act_row = QHBoxLayout()
                    act_row.setContentsMargins(0, 2, 0, 0)
                    act_row.setSpacing(6)
                    if delete_btn is not None:
                        act_row.addWidget(delete_btn)
                    act_row.addStretch(1)
                    for btn in action_btns:
                        act_row.addWidget(btn)
                    card_lay.addLayout(act_row)

            self._pack_list_layout.addWidget(row_card)

        for pid, pname, nt, ne in packs:
            pack_obj = pack_manager.get_pack(pid)
            meta = pack_obj.meta if (pack_obj is not None and isinstance(pack_obj.meta, dict)) else {}
            ver = str(meta.get('version') or '1.0.0').strip()
            origin = str(meta.get('origin') or '').strip().lower()
            _add_pack_row(
                pid,
                pname,
                tr('ID: {pid} · {nt} 术语 / {ne} 直替', pid=pid, nt=nt, ne=ne),
                is_active=(pid == active_id),
                version_str=ver,
                is_builtin_official=(pid in BUILTIN_PROTECTED_PACK_IDS),
                pack_origin=origin,
                remote_update=self._pack_updates.get(pid),
                remote_item=remote_by_id.get(pid),
                can_ai_update=is_ai_update_allowed(pid),
                can_edit=True,
                can_delete=(pid not in BUILTIN_PROTECTED_PACK_IDS),
            )

        _add_pack_row(
            'none',
            tr('无（仅通用词典）'),
            tr('不加载任何游戏专属词库包，仅使用通用术语词典'),
            is_active=(active_id == 'none' or not active_id),
        )

    def _test_translation(self):
        dlg = _TranslationTestDialog(
            parent=self,
            provider=self.current_provider,
            retiring_threads=self._retiring_threads,
        )
        dlg.ai_latency.connect(self.ai_latency)
        try:
            anchor = self.window() if self.window() is not None else self
            pw = anchor.frameGeometry()
            dlg.adjustSize()
            dw = dlg.size()
            dlg.move(
                pw.center().x() - dw.width() // 2,
                pw.center().y() - dw.height() // 2,
            )
        except Exception:
            pass
        self._test_dialog = dlg
        dlg.start_test()
        try:
            dlg.exec()
        finally:
            self._test_dialog = None

    def wait_threads(self, timeout_ms=2000):
        """退出前等待设置页后台线程结束，防止运行中 QThread 被销毁"""
        if _is_thread_running(self._update_download_thread):
            try:
                self._update_download_thread.cancel()
            except Exception:
                pass
        threads = list(self._retiring_threads)
        for th in (
            self._model_fetch_thread,
            self._test_thread,
            self._update_check_thread,
            self._update_download_thread,
            self._ocr_model_download_thread,
            self._pack_build_thread,
            self._pack_catalog_thread,
            self._pack_sync_thread,
        ):
            if th is not None and th not in threads:
                threads.append(th)
        for th in threads:
            try:
                if _is_thread_running(th):
                    if hasattr(th, 'cancel'):
                        try:
                            th.cancel()
                        except Exception:
                            pass
                    th.quit()
                    th.wait(timeout_ms)
            except Exception:
                pass

    # ============== 性能页 ==============

    def _add_engine_status_badges(self, target):
        """添加 DXGI / WinRT / GPU / 缓存可用性状态徽标"""
        dxgi_badge = tr('可用') if _DXGI_AVAILABLE else tr('未安装')
        dxgi_badge_color = '#1F8E3D' if _DXGI_AVAILABLE else '#D70015'
        winrt_badge = tr('可用') if _WINRT_OCR_AVAILABLE else tr('未安装')
        winrt_badge_color = '#1F8E3D' if _WINRT_OCR_AVAILABLE else '#D70015'
        dml_badge = tr('可用') if _DIRECTML_AVAILABLE else tr('未安装')
        dml_badge_color = '#1F8E3D' if _DIRECTML_AVAILABLE else '#8A827C'
        cache_badge = tr('缓存可用') if _CACHE_AVAILABLE else tr('缓存缺失')
        cache_badge_color = '#1F8E3D' if _CACHE_AVAILABLE else '#D70015'
        for txt, col in (('DXGI: ' + dxgi_badge, dxgi_badge_color),
                         ('WinRT: ' + winrt_badge, winrt_badge_color),
                         ('GPU: ' + dml_badge, dml_badge_color),
                         (cache_badge, cache_badge_color)):
            qc = QColor(col)
            bg_rgba = f'rgba({qc.red()}, {qc.green()}, {qc.blue()}, 28)'
            bd_rgba = f'rgba({qc.red()}, {qc.green()}, {qc.blue()}, 78)'
            b_lbl = QLabel(txt)
            b_lbl.setFont(ui_font(8.8, QFont.Bold))
            b_lbl.setStyleSheet(
                f'color: {col}; background: {bg_rgba}; padding: 2px 8px; '
                f'border-radius: 7px; border: 1px solid {bd_rgba};'
            )
            if isinstance(target, SectionDivider):
                target.add_right_widget(b_lbl)
            else:
                target.addWidget(b_lbl)

    def _on_ocr_engine_changed(self, engine_key, checked):
        if not checked:
            return
        config['ocr_engine'] = engine_key
        save_config(config)
        reset_ocr_engine()
        reset_dedup_state()

    def _add_ocr_gpu_model_bar(self, target_layout):
        """在引擎选择下方展示 DirectML 显卡加速与 PP-OCRv5 日文增强模型状态及下载入口"""
        bar = QFrame()
        bar.setObjectName('ocrModelBar')
        bar.setStyleSheet(
            'QFrame#ocrModelBar { background: #F9ECE6; border: 1px solid #EADAD3; border-radius: 10px; }'
        )
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(12, 8, 10, 8)
        bar_lay.setSpacing(10)

        self._ocr_model_status_label = QLabel('')
        self._ocr_model_status_label.setFont(ui_font(9.3, QFont.Medium))
        self._ocr_model_status_label.setStyleSheet('color: #57534E; background: transparent; border: none;')
        self._ocr_model_status_label.setWordWrap(True)
        bar_lay.addWidget(self._ocr_model_status_label, 1)

        self._ocr_model_btn = AnimatedSecondaryButton(tr('下载 PP-OCRv5 模型 (~20MB)'), variant='outline', radius=8)
        self._ocr_model_btn.setFont(ui_font(9.2, QFont.Bold))
        self._ocr_model_btn.setFixedHeight(32)
        self._ocr_model_btn.clicked.connect(self._on_download_jp_model_clicked)
        bar_lay.addWidget(self._ocr_model_btn, 0, Qt.AlignVCenter)

        target_layout.addWidget(bar)
        self._refresh_ocr_gpu_model_bar()

    def _refresh_ocr_gpu_model_bar(self):
        lbl = getattr(self, '_ocr_model_status_label', None)
        btn = getattr(self, '_ocr_model_btn', None)
        if lbl is None or btn is None:
            return
        dml_txt = tr('DirectML GPU 已就绪') if _DIRECTML_AVAILABLE else tr('DirectML 未启用（CPU 模式）')
        ready = is_japan_rec_model_ready()
        if ready:
            ver = get_active_ocr_model_version()
            ready_key = '日文 PP-OCRv4 模型：已就绪' if ver == 'v4' else 'PP-OCRv5 日文增强模型：已就绪'
            lbl.setText(f'{dml_txt}  ·  ' + tr(ready_key))
            lbl.setStyleSheet('color: #1F8E3D; background: transparent; border: none;')
            btn.setText(tr('日文模型已就绪'))
            btn.setEnabled(False)
        else:
            lbl.setText(f'{dml_txt}  ·  ' + tr('PP-OCRv5 日文增强模型：未下载'))
            lbl.setStyleSheet('color: #8A827C; background: transparent; border: none;')
            downloading = _is_thread_running(self._ocr_model_download_thread)
            if downloading:
                btn.setText(tr('下载中...'))
                btn.setEnabled(False)
            else:
                btn.setText(tr('下载 PP-OCRv5 模型 (~20MB)'))
                btn.setEnabled(True)

    def _on_download_jp_model_clicked(self):
        if _is_thread_running(self._ocr_model_download_thread):
            return
        btn = getattr(self, '_ocr_model_btn', None)
        lbl = getattr(self, '_ocr_model_status_label', None)
        if btn is not None:
            btn.setEnabled(False)
            btn.setText(tr('下载中...'))
        if lbl is not None:
            lbl.setText(tr('正在下载 PP-OCRv5 日文增强识别模型...'))
            lbl.setStyleSheet('color: #C46A00; background: transparent; border: none;')

        worker = _OcrModelDownloadThread(parent=self)
        self._ocr_model_download_thread = worker

        def _on_prog(done, total):
            cur_lbl = getattr(self, '_ocr_model_status_label', None)
            if cur_lbl is None:
                return
            if total > 0:
                pct = min(100, int(done * 100 / total))
                cur_lbl.setText(tr('正在下载 PP-OCRv5 模型... {pct}%', pct=pct))
            else:
                mb = done / (1024.0 * 1024.0)
                cur_lbl.setText(tr('正在下载 PP-OCRv5 模型... {mb:.1f}MB', mb=mb))

        def _on_ok(_path):
            config['ocr_rapid_jp_model'] = True
            save_config(config)
            reset_ocr_engine()
            reset_dedup_state()
            self._refresh_ocr_gpu_model_bar()

        def _on_fail(err):
            cur_lbl = getattr(self, '_ocr_model_status_label', None)
            cur_btn = getattr(self, '_ocr_model_btn', None)
            if cur_lbl is not None:
                cur_lbl.setText(tr('日文模型下载失败：{err}', err=str(err)[:80]))
                cur_lbl.setStyleSheet('color: #D70015; background: transparent; border: none;')
            if cur_btn is not None:
                cur_btn.setText(tr('重试下载'))
                cur_btn.setEnabled(True)

        def _on_fin(w=worker):
            self._retiring_threads.discard(w)
            if self._ocr_model_download_thread is w:
                self._ocr_model_download_thread = None
            w.deleteLater()

        worker.progress.connect(_on_prog)
        worker.finished_ok.connect(_on_ok)
        worker.failed.connect(_on_fail)
        worker.finished.connect(_on_fin)
        worker.start()

    def _add_engine_selectors(self, target_layout):
        """添加 OCR 引擎与截图引擎（Rino 风格双列右对齐下拉选择器）"""
        ocr_combo = NoWheelComboBox()
        ocr_items = (
            ('auto', tr('自动推荐'), tr('具备显卡加速与日文模型时自动优先 RapidOCR GPU，否则优先 WinRT 原生 OCR'), True),
            ('winrt', tr('Windows 原生'), tr('仅使用系统 WinRT OCR，零显存占用'), _WINRT_OCR_AVAILABLE),
            ('rapidocr', tr('RapidOCR (日文/GPU)'), tr('使用 RapidOCR 本地推理，开启显卡加速与日文模型时抗描边准确度最高'), True),
        )
        cur_ocr = config.get('ocr_engine', 'auto')
        sel_ocr = 0
        ocr_model = ocr_combo.model()
        for idx, (key, name, tip, available) in enumerate(ocr_items):
            ocr_combo.addItem(name, key)
            ocr_combo.setItemData(idx, tip, Qt.ToolTipRole)
            if not available and hasattr(ocr_model, 'item'):
                it = ocr_model.item(idx)
                if it is not None:
                    it.setEnabled(False)
            if key == cur_ocr and available:
                sel_ocr = idx
        ocr_combo.setCurrentIndex(sel_ocr)
        ocr_combo.currentIndexChanged.connect(
            lambda _i, c=ocr_combo: self._on_ocr_engine_changed(c.currentData() or 'auto', True)
        )
        self._ocr_engine_combo = ocr_combo
        self._add_combo_row(
            target_layout,
            tr('OCR 引擎'),
            ocr_combo,
            desc=tr('自动推荐：优先 DirectML GPU 日文模型，未就绪时自动回退 WinRT'),
        )

        cap_combo = NoWheelComboBox()
        cap_items = (
            ('dxgi', tr('DXGI 高速（推荐）'), tr('低延迟桌面采集；若特定全屏游戏黑屏可切换 mss 兼容'), _DXGI_AVAILABLE),
            ('mss', tr('mss 兼容（旧方案）'), tr('通用兼容截屏方式，支持窗口与多屏兼容'), True),
        )
        cur_engine = config.get('capture_engine', 'dxgi')
        sel_cap = 0 if _DXGI_AVAILABLE else 1
        cap_model = cap_combo.model()
        for idx, (key, name, tip, available) in enumerate(cap_items):
            cap_combo.addItem(name, key)
            cap_combo.setItemData(idx, tip, Qt.ToolTipRole)
            if not available and hasattr(cap_model, 'item'):
                it = cap_model.item(idx)
                if it is not None:
                    it.setEnabled(False)
            if key == cur_engine and available:
                sel_cap = idx
        cap_combo.setCurrentIndex(sel_cap)
        cap_combo.currentIndexChanged.connect(
            lambda _i, c=cap_combo: self._on_capture_engine_change(c.currentData() or 'mss', True)
        )
        self._cap_engine_combo = cap_combo
        self._add_combo_row(target_layout, tr('截图引擎'), cap_combo)

        self._add_ocr_gpu_model_bar(target_layout)

    def _build_perf_tab(self):
        c = self.content_container

        if not self._is_pro_mode():
            core_div = SectionDivider(tr('常用引擎设置'))
            self._add_engine_status_badges(core_div)
            c.addWidget(core_div)

            core_desc = QLabel(
                tr('默认配置已针对主流游戏优化；仅在出现黑屏或识别异常时调整引擎。')
            )
            core_desc.setFont(ui_font(9.3, QFont.Medium))
            core_desc.setStyleSheet('color: #8A827C;')
            core_desc.setWordWrap(True)
            core_desc.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            c.addWidget(core_desc)

            self._add_engine_selectors(c)

            simple_items = [
                ('显卡加速 OCR (DirectML)', '使用独显/核显加速 RapidOCR 日文模型识别，兼顾高精度与低延迟',
                    'use_directml', True, _DIRECTML_AVAILABLE),
                ('翻译结果缓存', 'SQLite 持久化缓存翻译结果，重复内容 0 延迟',
                    'enable_cache', True, _CACHE_AVAILABLE),
                ('过滤 URL/代码', '过滤 URL、路径、代码符号等无意义内容',
                    'filter_url_meaningless', True, True),
            ]
            for idx_s, (title, desc, key, default, dep_ok) in enumerate(simple_items):
                self._add_toggle_row(
                    c,
                    tr(title),
                    bool(config.get(key, default)),
                    lambda b, k=key: self._on_perf_toggle(k, b),
                    desc=tr(desc),
                    enabled=dep_ok,
                    tooltip='' if dep_ok else tr('依赖模块未安装，无法启用'),
                    divider=(idx_s > 0),
                )
                if key == 'enable_cache':
                    self._add_cache_manage_bar(c)

            tip = QLabel(tr(
                '当前为简约模式，已内置《蓝色星原》最优默认参数并隐藏底层微调项；'
                '如需精细调节，请在左下角切换至「专业」模式。'
            ))
            tip.setFont(ui_font(9.2, QFont.Medium))
            tip.setStyleSheet('color: #A69D96;')
            tip.setWordWrap(True)
            tip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            c.addWidget(tip)
            c.addStretch()
            return

        # ========== 基础优化开关（去框化分节） ==========
        c.addWidget(SectionDivider(tr('基础优化')))
        items = [
            ('OCR 预热', '启动后台线程提前加载 OCR 模型，避免首次翻译卡顿',
                'ocr_warmup', True),
            ('画面变化检测', '全屏模式下仅在画面变化时重新翻译，节省资源',
                'frame_hash', True),
            ('动态循环间隔', '根据处理速度动态调整截图间隔',
                'dyn_interval', True),
            ('过滤 URL/代码', '过滤 URL、路径、代码符号等无意义内容',
                'filter_url_meaningless', True),
        ]
        for idx_i, (title, desc, key, default) in enumerate(items):
            self._add_toggle_row(
                c,
                tr(title),
                bool(config.get(key, default)),
                lambda b, k=key: self._on_perf_toggle(k, b),
                desc=tr(desc),
                divider=(idx_i > 0),
            )

        # ========== 截图与识别引擎 ==========
        gold_div = SectionDivider(tr('截图与识别引擎'))
        self._add_engine_status_badges(gold_div)
        c.addWidget(gold_div)

        gold_desc = QLabel(tr(
            '通过 DXGI 高速截图、Windows 原生 OCR（日文极速）、局部脏矩形增量更新与 SQLite 缓存，'
            '在全屏和游戏窗口模式下实现「固定 UI 稳住不闪 + 详情实时刷新」。'
        ))
        gold_desc.setFont(ui_font(9.3, QFont.Medium))
        gold_desc.setStyleSheet('color: #8A827C;')
        gold_desc.setWordWrap(True)
        gold_desc.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        c.addWidget(gold_desc)

        self._add_engine_selectors(c)

        gold_items = [
            ('显卡加速 OCR (DirectML)', '使用独显/核显加速 RapidOCR，免去纯 CPU 高耗时推理',
                'use_directml', True, _DIRECTML_AVAILABLE),
            ('PP-OCRv5 日文增强模型', 'RapidOCR 优先加载 PP-OCRv5 日文增强检测与识别模型，显著提升假名与描边字准确率',
                'ocr_rapid_jp_model', True, True),
            ('翻译结果缓存', 'SQLite 持久化缓存翻译结果，重复内容 0 延迟',
                'enable_cache', True, _CACHE_AVAILABLE),
            ('增量 OCR（脏矩形）', '全屏与游戏窗口均生效：固定 UI 不重算，仅刷新像素变化区域',
                'enable_incremental_ocr', True, True),
            ('多尺度识别', '低分辨率快速检测 + 小字体区域高清重识别（RapidOCR CPU 模式）',
                'enable_multi_scale', True, _ADV_OCR_AVAILABLE),
            ('时空滤波', '连续多帧确认文本稳定性，过滤 OCR 单帧抖动',
                'enable_temporal_filter', True, _ADV_OCR_AVAILABLE),
        ]
        for idx_g, (title, desc, key, default, dep_ok) in enumerate(gold_items):
            self._add_toggle_row(
                c,
                tr(title),
                bool(config.get(key, default)),
                lambda b, k=key: self._on_perf_toggle(k, b),
                desc=tr(desc),
                enabled=dep_ok,
                tooltip='' if dep_ok else tr('依赖模块未安装，无法启用'),
                divider=(idx_g > 0),
            )
            if key == 'enable_cache':
                self._add_cache_manage_bar(c)

        self._add_slider_to_layout(c, tr('时空滤波确认帧数'),
            'temporal_confirm_frames', 1, 5, 2, 1,
            fmt=lambda v: tr('{v}帧', v=v),
            tip=tr('连续多少帧识别到相同文本才输出；1=立即输出，3=最稳定但延迟略增'))
        self._add_slider_to_layout(c, tr('脏矩形网格大小'),
            'dirty_block_size', 16, 64, 32, 4,
            fmt=lambda v: f'{v}px',
            tip=tr('增量 OCR 的检测网格大小；越小越精细但 CPU 占用更高'))
        self._add_slider_to_layout(c, tr('脏矩形 MAD 阈值'),
            'dirty_threshold', 3, 20, 8, 1,
            fmt=lambda v: str(v),
            tip=tr('像素差均值超过此值才判定为变化；越小越敏感，越大越抗噪'))
        self._add_slider_to_layout(c, tr('多尺度检测宽度'),
            'multi_scale_detect_width', 480, 960, 640, 32,
            fmt=lambda v: f'{v}px',
            tip=tr('低分辨率检测阶段的目标宽度；越小越快但可能漏小字'))

        # ========== OCR 全屏参数 ==========
        c.addWidget(SectionDivider(tr('OCR 参数 - 全屏模式')))

        self._add_slider_to_layout(c, tr('分辨率上限 (像素)'),
            'ocr_max_width', 768, 1536, 1280, 64,
            fmt=lambda v: f'{v}px',
            tip=tr('更小 = 更快，但可能降低小字识别率；1088~1280 为推荐范围'))
        self._add_slider_to_layout(c, tr('检测阈值 (box_thresh)'),
            'ocr_box_thresh', 30, 80, 55, 1,
            fmt=lambda v: f'{v/100:.2f}',
            tip=tr('越高 = 越快但可能漏字；0.50~0.65 为推荐范围'))
        self._add_slider_to_layout(c, tr('框扩展比 (unclip_ratio)'),
            'ocr_unclip_ratio', 10, 25, 15, 1,
            fmt=lambda v: f'{v/10:.1f}',
            tip=tr('检测框扩展倍数；1.5~2.0 为推荐范围'))
        self._add_slider_to_layout(c, tr('文本置信度 (text_score)'),
            'ocr_text_score', 30, 70, 45, 1,
            fmt=lambda v: f'{v/100:.2f}',
            tip=tr('低于此值的识别结果被过滤；0.40~0.55 为推荐范围'))
        self._add_slider_to_layout(c, tr('结果过滤阈值 (conf)'),
            'ocr_conf_threshold', 20, 70, 40, 1,
            fmt=lambda v: f'{v/100:.2f}',
            tip=tr('OCR 置信度低于此值的结果被丢弃；0.30~0.50 为推荐范围'))

        # ========== OCR 字幕参数 ==========
        c.addWidget(SectionDivider(tr('OCR 参数 - 字幕模式（选区/窗口）')))

        self._add_slider_to_layout(c, tr('分辨率上限 (像素)'),
            'ocr_max_width_subtitle', 512, 1152, 896, 64,
            fmt=lambda v: f'{v}px',
            tip=tr('字幕区域小，640~960px 足够且更快'))
        self._add_slider_to_layout(c, tr('检测阈值 (box_thresh)'),
            'ocr_box_thresh_subtitle', 40, 85, 60, 1,
            fmt=lambda v: f'{v/100:.2f}',
            tip=tr('字幕字体大，可用高阈值加速；0.60~0.70 为推荐范围'))
        self._add_slider_to_layout(c, tr('框扩展比 (unclip_ratio)'),
            'ocr_unclip_ratio_subtitle', 10, 25, 14, 1,
            fmt=lambda v: f'{v/10:.1f}',
            tip=tr('字幕字体大，减少框扩展加速；1.3~1.8 为推荐范围'))
        self._add_slider_to_layout(c, tr('文本置信度 (text_score)'),
            'ocr_text_score_subtitle', 35, 75, 48, 1,
            fmt=lambda v: f'{v/100:.2f}',
            tip=tr('0.45~0.55 为推荐范围'))

        # ========== 循环速度 ==========
        c.addWidget(SectionDivider(tr('循环速度')))

        self._add_slider_to_layout(c, tr('字幕模式循环间隔 (ms)'),
            'subtitle_interval_ms', 100, 500, 100, 10,
            fmt=lambda v: f'{v}ms',
            tip=tr('选区/窗口模式的基础检测间隔；越小越快但 CPU 占用越高'))
        self._add_slider_to_layout(c, tr('全屏模式循环间隔 (ms)'),
            'fullscreen_interval_ms', 100, 1000, 150, 10,
            fmt=lambda v: f'{v}ms',
            tip=tr('全屏模式的基础检测间隔'))
        self._add_slider_to_layout(c, tr('画面变化敏感度 (MAD阈值)'),
            'frame_hash_threshold', 2, 15, 4, 1,
            fmt=lambda v: str(v),
            tip=tr('全屏模式专用；越小越敏感（2=极敏感，8=迟钝）；字幕模式跳过此检测'))
        self._add_slider_to_layout(c, tr('帧确认数'),
            'frame_confirm_frames', 1, 5, 2, 1,
            fmt=lambda v: tr('{v}帧', v=v),
            tip=tr('连续多少帧变化才触发翻译；1=立即触发，2=避免单帧噪声；字幕模式固定为1'))

        # ========== 段落合并 ==========
        c.addWidget(SectionDivider(tr('段落合并算法')))

        self._add_slider_to_layout(c, tr('相对行距阈值 (rel_gap)'),
            'merge_rel_gap', 50, 200, 120, 5,
            fmt=lambda v: f'{v/100:.2f}',
            tip=tr('行距/行高的最大比值；1.0=紧贴，1.5=宽松，2.0=极宽松；越大越容易合并'))
        self._add_slider_to_layout(c, tr('硬断阈值 (hard_cut)'),
            'merge_hard_cut_gap', 150, 350, 200, 10,
            fmt=lambda v: f'{v/100:.2f}',
            tip=tr('行距超过此值时绝对断开；应大于相对行距阈值'))
        self._add_slider_to_layout(c, tr('左缩进差阈值 (rel_indent)'),
            'merge_rel_indent', 50, 300, 150, 10,
            fmt=lambda v: f'{v/100:.2f}',
            tip=tr('左缩进差/行高的最大比值；1.5=允许1.5倍行高的缩进差'))
        self._add_slider_to_layout(c, tr('字号差阈值 (size_diff)'),
            'merge_size_diff', 20, 80, 40, 5,
            fmt=lambda v: f'{v/100:.2f}',
            tip=tr('相邻行字号差最大比值；0.4=允许40%字号差异'))
        self._add_slider_to_layout(c, tr('水平重叠阈值 (x_overlap)'),
            'merge_x_overlap', 20, 80, 45, 5,
            fmt=lambda v: f'{v/100:.2f}',
            tip=tr('相邻行水平重叠最小比值；0.45=需45%重叠才合并'))

        c.addStretch()

    def _add_slider_to_layout(self, layout, title, config_key, min_val, max_val, default, step, fmt=None, tip=None, on_changed=None):
        """Rino 风格双列滑块行：左列标题与紧贴说明，右列统一宽度右对齐（滑块 + 数值胶囊）"""
        row_w = QWidget()
        row_w.setStyleSheet('background: transparent;')
        row = QHBoxLayout(row_w)
        row.setContentsMargins(0, 5, 0, 5)
        row.setSpacing(16)

        txt_col = QVBoxLayout()
        txt_col.setContentsMargins(0, 0, 0, 0)
        txt_col.setSpacing(2)

        lbl = QLabel(title)
        lbl.setFont(ui_font(9.8, QFont.Medium))
        lbl.setStyleSheet('color: #1D1D1F;')
        lbl.setWordWrap(True)
        txt_col.addWidget(lbl)

        if tip:
            tip_lbl = QLabel(tip)
            tip_lbl.setFont(ui_font(8.8, QFont.Medium))
            tip_lbl.setStyleSheet('color: #8A827C;')
            tip_lbl.setWordWrap(True)
            tip_lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            txt_col.addWidget(tip_lbl)

        ctrl_wrap = QWidget()
        ctrl_wrap.setStyleSheet('background: transparent;')
        ctrl_wrap.setFixedWidth(self._CTRL_COL_W)
        ctrl_lay = QHBoxLayout(ctrl_wrap)
        ctrl_lay.setContentsMargins(0, 0, 0, 0)
        ctrl_lay.setSpacing(10)

        slider = NoWheelSlider(Qt.Horizontal)
        slider.setMinimum(min_val)
        slider.setMaximum(max_val)
        slider.setSingleStep(step)
        cur_val = int(config.get(config_key, default))
        slider.setValue(cur_val)

        val_lbl = QLabel(fmt(cur_val) if fmt else str(cur_val))
        val_lbl.setFixedSize(62, 28)
        val_lbl.setAlignment(Qt.AlignCenter)
        val_lbl.setFont(mono_font(9.2, QFont.Bold))
        val_lbl.setStyleSheet('''
            color: #C46A00;
            background: #FAEBDD; border: 1px solid #F0C999;
            padding: 0 6px; border-radius: 7px;
        ''')

        def on_change(v):
            val_lbl.setText(fmt(v) if fmt else str(v))
            config[config_key] = v
            save_config(config)
            if on_changed is not None:
                on_changed(v)

        slider.valueChanged.connect(on_change)
        ctrl_lay.addWidget(slider, 1)
        ctrl_lay.addWidget(val_lbl, 0)

        row.addLayout(txt_col, 1)
        row.addWidget(ctrl_wrap, 0, Qt.AlignRight | Qt.AlignVCenter)
        layout.addWidget(row_w)
        return slider

    def _on_perf_toggle(self, key, value):
        config[key] = value
        save_config(config)
        if key in ('use_directml', 'ocr_rapid_jp_model'):
            reset_ocr_engine()
            reset_dedup_state()
            self._refresh_ocr_gpu_model_bar()

    def _add_cache_manage_bar(self, target_layout):
        """在翻译结果缓存开关下方添加当前缓存大小展示与清除按钮条"""
        bar = QFrame()
        bar.setObjectName('cacheManageBar')
        bar.setStyleSheet(
            'QFrame#cacheManageBar { background: #F9ECE6; border: 1px solid #EADAD3; border-radius: 10px; }'
        )
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(12, 8, 10, 8)
        bar_lay.setSpacing(10)

        self._cache_size_label = QLabel('')
        self._cache_size_label.setFont(ui_font(9.3, QFont.Medium))
        self._cache_size_label.setStyleSheet('color: #57534E; background: transparent; border: none;')
        self._cache_size_label.setWordWrap(True)
        bar_lay.addWidget(self._cache_size_label, 1)

        self._clear_current_cache_btn = AnimatedSecondaryButton(tr('清除当前游戏'), variant='outline', radius=8)
        self._clear_current_cache_btn.setFont(ui_font(9.2, QFont.Bold))
        self._clear_current_cache_btn.setFixedHeight(32)
        self._clear_current_cache_btn.clicked.connect(self._on_clear_current_cache_clicked)
        bar_lay.addWidget(self._clear_current_cache_btn, 0, Qt.AlignVCenter)

        self._clear_cache_btn = AnimatedSecondaryButton(tr('清除缓存'), variant='danger_ghost', radius=8)
        self._clear_cache_btn.setFont(ui_font(9.5, QFont.Bold))
        self._clear_cache_btn.setFixedHeight(32)
        self._clear_cache_btn.clicked.connect(self._on_clear_cache_clicked)
        bar_lay.addWidget(self._clear_cache_btn, 0, Qt.AlignVCenter)

        target_layout.addWidget(bar)
        self._refresh_cache_stats()

    @staticmethod
    def _active_game_display_name():
        active_pid = str(config.get('active_game_pack', 'none') or 'none').strip() or 'none'
        if active_pid == 'none':
            return 'none', tr('通用词典')
        from foxo.game_pack import pack_manager
        pack = pack_manager.get_pack(active_pid)
        if pack is not None:
            pname = str(pack.name or active_pid).strip()
            if '(' in pname and pname.index('(') >= 2:
                pname = pname[:pname.index('(')].strip()
            return active_pid, pname
        return active_pid, active_pid

    def _refresh_cache_stats(self):
        """刷新翻译结果缓存大小与条目数显示（区分当前游戏分区与总缓存）"""
        if self._cache_size_label is None or self._clear_cache_btn is None:
            return
        if not _CACHE_AVAILABLE:
            self._cache_size_label.setText(tr('当前缓存：不可用'))
            self._clear_cache_btn.setEnabled(False)
            self._clear_cache_btn.setToolTip('')
            if self._clear_current_cache_btn is not None:
                self._clear_current_cache_btn.setEnabled(False)
                self._clear_current_cache_btn.setToolTip('')
            return
        try:
            from foxo.translate_cache import stats as cache_stats
            active_pid, game_label = self._active_game_display_name()
            cs = cache_stats()
            cs_cur = cache_stats(game_pack=active_pid)
            self._cache_size_label.setText(
                tr(
                    '当前游戏：{game}（{cur} 条） · 总缓存：{size}（{entries} 条）',
                    game=game_label,
                    cur=cs_cur['entries'],
                    size=cs['size_text'],
                    entries=cs['entries'],
                )
            )
            has_cache = (cs.get('entries', 0) > 0) or (cs.get('size_bytes', 0) > 0)
            has_cur = cs_cur.get('entries', 0) > 0
            self._clear_cache_btn.setEnabled(has_cache)
            self._clear_cache_btn.setToolTip('' if has_cache else tr('当前暂无可清除的缓存'))
            if self._clear_current_cache_btn is not None:
                self._clear_current_cache_btn.setEnabled(has_cur)
                self._clear_current_cache_btn.setToolTip(
                    '' if has_cur else tr('当前游戏暂无可清除的缓存')
                )
        except Exception:
            self._cache_size_label.setText(tr('当前缓存：不可用'))
            self._clear_cache_btn.setEnabled(False)
            self._clear_cache_btn.setToolTip('')
            if self._clear_current_cache_btn is not None:
                self._clear_current_cache_btn.setEnabled(False)
                self._clear_current_cache_btn.setToolTip('')

    def _on_clear_current_cache_clicked(self):
        """仅清除当前激活游戏的翻译缓存，保留其他游戏缓存"""
        if not _CACHE_AVAILABLE:
            return
        active_pid, game_label = self._active_game_display_name()
        try:
            from foxo.translate_cache import stats as cache_stats, clear as clear_cache
            cs_cur = cache_stats(game_pack=active_pid)
        except Exception as e:
            _show_message_box(
                self,
                QMessageBox.Warning,
                tr('清除失败'),
                tr('清除翻译缓存时出错：{err}', err=str(e)),
                QMessageBox.Ok,
                QMessageBox.Ok,
            )
            return

        if cs_cur.get('entries', 0) == 0:
            self._refresh_cache_stats()
            return

        confirm = _show_message_box(
            self,
            QMessageBox.Warning,
            tr('确认清除当前游戏缓存？'),
            tr(
                '确定仅清除「{game}」的 {entries} 条翻译缓存吗？\n\n'
                '其他游戏的翻译缓存将完好保留；该游戏已缓存的文本后续需要重新翻译。',
                game=game_label,
                entries=cs_cur['entries'],
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        try:
            clear_cache(game_pack=active_pid)
        except Exception as e:
            self._refresh_cache_stats()
            _show_message_box(
                self,
                QMessageBox.Warning,
                tr('清除失败'),
                tr('清除翻译缓存时出错：{err}', err=str(e)),
                QMessageBox.Ok,
                QMessageBox.Ok,
            )
            return

        self._refresh_cache_stats()
        _show_message_box(
            self,
            QMessageBox.Information,
            tr('当前游戏缓存已清除'),
            tr(
                '已清除「{game}」的 {entries} 条翻译缓存（其他游戏缓存不受影响）。',
                game=game_label,
                entries=cs_cur['entries'],
            ),
            QMessageBox.Ok,
            QMessageBox.Ok,
        )

    def _on_clear_cache_clicked(self):
        """点击清除缓存：明确提示危害与影响，经用户二次确认后再清空"""
        if not _CACHE_AVAILABLE:
            return
        try:
            from foxo.translate_cache import stats as cache_stats, clear as clear_cache
            cs = cache_stats()
        except Exception as e:
            _show_message_box(
                self,
                QMessageBox.Warning,
                tr('清除失败'),
                tr('清除翻译缓存时出错：{err}', err=str(e)),
                QMessageBox.Ok,
                QMessageBox.Ok,
            )
            return

        if cs.get('entries', 0) == 0 and cs.get('size_bytes', 0) == 0:
            self._refresh_cache_stats()
            return

        risk_msg = tr(
            '当前缓存：{size}（共 {entries} 条记录）。\n\n'
            '清除翻译缓存会带来以下影响与风险：\n'
            '1. 历史译文全部丢失：已缓存的游戏文本需要重新请求翻译，无法再 0 延迟直接复用。\n'
            '2. 翻译速度明显变慢：再次进入相同游戏界面或对话时，需重新等待网络与 AI 响应，画面刷新延迟增加。\n'
            '3. 增加接口费用与额度消耗：使用付费 AI API（按 Token 计费）时，重复内容将重新计费或消耗额度。\n'
            '4. 不可撤销：缓存数据库清空后无法恢复（不影响游戏词库包与软件设置）。\n\n'
            '确定要继续清除吗？',
            size=cs['size_text'],
            entries=cs['entries'],
        )
        confirm = _show_message_box(
            self,
            QMessageBox.Warning,
            tr('确认清除翻译结果缓存？'),
            risk_msg,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        try:
            clear_cache()
        except Exception as e:
            self._refresh_cache_stats()
            _show_message_box(
                self,
                QMessageBox.Warning,
                tr('清除失败'),
                tr('清除翻译缓存时出错：{err}', err=str(e)),
                QMessageBox.Ok,
                QMessageBox.Ok,
            )
            return

        self._refresh_cache_stats()
        _show_message_box(
            self,
            QMessageBox.Information,
            tr('缓存已清除'),
            tr(
                '翻译结果缓存已清空，已释放 {size}（原 {entries} 条记录）。',
                size=cs['size_text'],
                entries=cs['entries'],
            ),
            QMessageBox.Ok,
            QMessageBox.Ok,
        )

    def _on_capture_engine_change(self, engine_key, checked):
        """截图引擎切换：dxgi / mss（两种截图方式均支持脏矩形局部增量 OCR）"""
        if not checked:
            return
        config['capture_engine'] = engine_key
        save_config(config)

    # ============== 初始化 ==============

    def _on_reset_defaults(self):
        """点击「初始化」后弹出引导对话框，完成后自动重启应用

        重启原因：语言切换等需要全新进程才能确保所有 UI 文本、
        OCR 参数、缓存等完全重新加载，避免半刷新状态。
        """
        from foxo.ui.welcome_wizard import WelcomeWizard
        # 先重置 config 到默认值（但保留 first_run_completed，避免重复弹窗）
        import copy
        defaults = copy.deepcopy(DEFAULT_CONFIG)
        first_run_flag = config.get('first_run_completed', True)
        config.clear()
        config.update(defaults)
        config['first_run_completed'] = first_run_flag
        save_config(config)

        # 弹出引导对话框（is_reset=True 显示「初始化设置」标题）
        # self 是 SettingsPanel，self.window() 是主窗口 SettingsWindow
        main_win = self.window()
        wizard = WelcomeWizard(main_win, is_reset=True)
        # 隐藏主窗口（含 SettingsPanel），让引导对话框独占屏幕
        main_win.hide()
        # wizard._finish() 会通过 QApplication.exit(RESTART_EXIT_CODE) 触发应用重启
        # exec() 返回后进程即将退出，无需执行后续 UI 操作
        wizard.exec()
        return

    # ============== 界面页 ==============

    def _build_ui_tab(self):
        c = self.content_container

        # 翻译弹层样式（Rino 去框化分节线 + 双列统一对齐栅格）
        c.addWidget(SectionDivider(tr('翻译弹层样式')))

        for idx_u, (label_txt, cfg_key, default_val) in enumerate([
            (tr('原位底色采样融合'), 'adaptive_overlay_color', True),
            (tr('显示弹层边框'), 'overlay_show_border', False),
            (tr('匹配原字体大小'), 'match_original_font', True),
        ]):
            self._add_toggle_row(
                c,
                label_txt,
                bool(config.get(cfg_key, default_val)),
                lambda v, k=cfg_key: (config.__setitem__(k, v), save_config(config)),
                divider=(idx_u > 0),
            )

        self._add_slider_to_layout(c, tr('背景不透明度'),
            'overlay_opacity', 30, 100, 85, 1,
            fmt=lambda v: f'{v}%',
            tip=tr('弹层背景透明度，值越大越不透明；85% 为默认'))

        self._add_slider_to_layout(c, tr('字号比例'),
            'font_scale', 50, 150, 72, 1,
            fmt=lambda v: f'{v}%',
            tip=tr('翻译文字大小缩放；100% = 与原字号完全一致'))

        if self._is_pro_mode():
            self._add_slider_to_layout(c, tr('背景圆角'),
                'overlay_border_radius', 0, 20, 5, 1,
                fmt=lambda v: f'{v}px',
                tip=tr('弹层背景圆角大小；0 = 直角，10 = 中等圆角'))
            self._add_slider_to_layout(c, tr('水平边距 (X)'),
                'overlay_pad_x', 4, 30, 14, 1,
                fmt=lambda v: f'{v}px',
                tip=tr('弹层左右内边距；值越大越宽'))
            self._add_slider_to_layout(c, tr('垂直边距 (Y)'),
                'overlay_pad_y', 2, 30, 12, 1,
                fmt=lambda v: f'{v}px',
                tip=tr('弹层上下内边距；值越大越高'))
            self._add_slider_to_layout(c, tr('弹层最小间距'),
                'overlay_min_gap', 0, 30, 4, 1,
                fmt=lambda v: f'{v}px',
                tip=tr('相邻弹层之间的最小距离；防止叠加'))
            self._add_slider_to_layout(c, tr('位置复用容差'),
                'overlay_pos_tolerance', 10, 80, 30, 2,
                fmt=lambda v: f'{v}px',
                tip=tr('同位置文字判定距离；值越大越容易复用旧标签（减少闪烁）'))
        else:
            ui_tip = QLabel(tr(
                '简约模式已隐藏圆角、边距与位置容差等微调项，可在左下角切换至「专业」模式调节。'
            ))
            ui_tip.setFont(ui_font(9.2, QFont.Medium))
            ui_tip.setStyleSheet('color: #A69D96;')
            ui_tip.setWordWrap(True)
            ui_tip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            c.addWidget(ui_tip)

        # 界面动效强度
        c.addWidget(SectionDivider(tr('界面动效')))

        m_row_w = QWidget()
        m_row_w.setStyleSheet('background: transparent;')
        m_row = QHBoxLayout(m_row_w)
        m_row.setContentsMargins(0, 4, 0, 4)
        m_row.setSpacing(16)

        m_txt = QVBoxLayout()
        m_txt.setContentsMargins(0, 0, 0, 0)
        m_txt.setSpacing(2)
        m_lbl = QLabel(tr('动效强度'))
        m_lbl.setFont(ui_font(10.0, QFont.Medium))
        m_lbl.setStyleSheet('color: #1D1D1F;')
        m_txt.addWidget(m_lbl)

        m_tip = QLabel(tr('调节页面切换、平滑滚动、卡片与按钮的动效丰富度'))
        m_tip.setFont(ui_font(8.8, QFont.Medium))
        m_tip.setStyleSheet('color: #8A827C;')
        m_tip.setWordWrap(True)
        m_tip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        m_txt.addWidget(m_tip)

        self._motion_seg_control = AnimatedSegmentedControl(
            [
                ('performance', tr('轻快')),
                ('balanced', tr('均衡')),
                ('comfort', tr('丰富')),
            ],
            current_key=get_motion_level(),
            height=36,
            font_size=9.5,
            radius=9.0,
        )
        self._motion_seg_control.setFixedWidth(self._CTRL_COL_W)
        self._motion_seg_control.changed.connect(lambda lvl: set_motion_level(lvl, persist=True))

        m_row.addLayout(m_txt, 1)
        m_row.addWidget(self._motion_seg_control, 0, Qt.AlignRight | Qt.AlignVCenter)
        c.addWidget(m_row_w)

        c.addStretch()

    # ============== 快捷键页 ==============

    @staticmethod
    def _hotkey_action_meta():
        return [
            (
                'toggle_translate',
                tr('开始 / 停止自动翻译'),
                tr('开启或关闭自动持续翻译；自动翻译运行期间按键翻译失效'),
            ),
            (
                'manual_translate',
                tr('按键翻译（单页）'),
                tr('关闭自动翻译时激活：按一次仅翻译当前页，再按一次关闭本页译文'),
            ),
            (
                'force_refresh',
                tr('强制刷新当前画面'),
                tr('立即忽略缓存帧差并重新识别翻译当前屏幕'),
            ),
            (
                'clipboard_translate',
                tr('剪贴板翻译（中 -> 日）'),
                tr('将剪贴板中的中文口语翻译为日语并写回，支持当前游戏词库；按 Ctrl+V 直接粘贴'),
            ),
        ]

    @classmethod
    def _action_display_name(cls, action: str) -> str:
        for k, name, _desc in cls._hotkey_action_meta():
            if k == action:
                return name
        return action

    def _build_hotkeys_tab(self):
        c = self.content_container

        reset_hk_btn = AnimatedSecondaryButton(tr('恢复默认快捷键'), variant='outline', radius=9)
        reset_hk_btn.setFont(ui_font(9.2, QFont.Bold))
        reset_hk_btn.setFixedHeight(32)
        reset_hk_btn.clicked.connect(self._reset_default_hotkeys)
        self._reset_hotkeys_btn = reset_hk_btn

        hk_section_btns = []
        if not is_process_elevated():
            admin_hk_btn = AnimatedSecondaryButton(tr('管理员重启'), variant='outline', radius=9)
            admin_hk_btn.setFont(ui_font(9.0, QFont.Medium))
            admin_hk_btn.setFixedHeight(32)
            admin_hk_btn.setToolTip(tr(
                '若游戏以管理员权限运行，请点击此处以管理员身份重启 Foxo，否则游戏前台快捷键会被系统拦截'
            ))
            admin_hk_btn.clicked.connect(self.relaunch_admin_requested.emit)
            self._admin_relaunch_btn = admin_hk_btn
            hk_section_btns.append(admin_hk_btn)
        hk_section_btns.append(reset_hk_btn)

        c.addWidget(SectionDivider(tr('全局快捷键'), right_widgets=hk_section_btns))

        h_rule = QLabel(tr(
            '点击「开始翻译」或按开始快捷键时进入自动持续翻译，此时按键翻译失效；'
            '关闭自动翻译后按键翻译自动激活，按一次仅翻译当前页，再按一次关闭。'
        ))
        h_rule.setFont(ui_font(9.3, QFont.Medium))
        h_rule.setStyleSheet('color: #57534E;')
        h_rule.setWordWrap(True)
        h_rule.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        c.addWidget(h_rule)

        h_tip = QLabel(tr(
            '点击右侧按键框后按下目标键（支持单键或 Ctrl / Alt / Shift 组合键，Esc 取消），游戏前台无边框窗口化下直接生效；建议避开游戏常用移动或技能键。'
        ))
        h_tip.setFont(ui_font(8.8, QFont.Medium))
        h_tip.setStyleSheet('color: #8A827C;')
        h_tip.setWordWrap(True)
        h_tip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        c.addWidget(h_tip)

        cur_hotkeys = dict(DEFAULT_HOTKEYS)
        if isinstance(config.get('hotkeys'), dict):
            for k in HOTKEY_ACTIONS:
                v = config['hotkeys'].get(k, DEFAULT_HOTKEYS[k])
                if isinstance(v, str):
                    cur_hotkeys[k] = v.strip()

        self._hotkey_rows = {}
        for idx_r, (action, title_txt, desc_txt) in enumerate(self._hotkey_action_meta()):
            if idx_r > 0:
                div = QFrame()
                div.setFixedHeight(1)
                div.setStyleSheet('background: #EADAD3;')
                c.addWidget(div)

            row_w = QWidget()
            row_w.setStyleSheet('background: transparent;')
            row = QHBoxLayout(row_w)
            row.setContentsMargins(0, 4, 0, 4)
            row.setSpacing(16)

            info_col = QVBoxLayout()
            info_col.setContentsMargins(0, 0, 0, 0)
            info_col.setSpacing(2)
            lbl_name = QLabel(title_txt)
            lbl_name.setFont(ui_font(10.0, QFont.Bold))
            lbl_name.setStyleSheet('color: #1D1D1F;')
            info_col.addWidget(lbl_name)

            lbl_desc = QLabel(desc_txt)
            lbl_desc.setFont(ui_font(8.8, QFont.Medium))
            lbl_desc.setStyleSheet('color: #8A827C;')
            lbl_desc.setWordWrap(True)
            lbl_desc.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            info_col.addWidget(lbl_desc)

            lbl_status = QLabel('')
            lbl_status.setFont(ui_font(8.8, QFont.Medium))
            lbl_status.setStyleSheet('color: #D70015;')
            lbl_status.setWordWrap(True)
            lbl_status.hide()
            info_col.addWidget(lbl_status)

            row.addLayout(info_col, 1)

            ctrl_row = QHBoxLayout()
            ctrl_row.setContentsMargins(0, 0, 0, 0)
            ctrl_row.setSpacing(6)
            cap_btn = HotkeyCaptureButton(cur_hotkeys.get(action, ''))
            cap_btn.recording_changed.connect(self._on_hotkey_btn_recording_changed)
            cap_btn.hotkey_captured.connect(lambda spec, a=action: self._on_hotkey_captured(a, spec))

            clr_btn = AnimatedSecondaryButton(tr('清除'), variant='ghost', radius=8)
            clr_btn.setFont(ui_font(9.0, QFont.Medium))
            clr_btn.setFixedHeight(32)
            clr_btn.clicked.connect(lambda _chk=False, a=action: self._on_hotkey_cleared(a))

            ctrl_row.addWidget(cap_btn)
            ctrl_row.addWidget(clr_btn)
            row.addLayout(ctrl_row, 0)
            c.addWidget(row_w)

            self._hotkey_rows[action] = {
                'btn': cap_btn,
                'clear_btn': clr_btn,
                'status_lbl': lbl_status,
            }

        c.addSpacing(8)
        c.addWidget(SectionDivider(tr('剪贴板翻译')))

        tone_row_w = QWidget()
        tone_row_w.setStyleSheet('background: transparent;')
        tone_row = QHBoxLayout(tone_row_w)
        tone_row.setContentsMargins(0, 4, 0, 4)
        tone_row.setSpacing(16)

        tone_info = QVBoxLayout()
        tone_info.setContentsMargins(0, 0, 0, 0)
        tone_info.setSpacing(2)
        tone_lbl = QLabel(tr('剪贴板语气'))
        tone_lbl.setFont(ui_font(10.0, QFont.Bold))
        tone_lbl.setStyleSheet('color: #1D1D1F;')
        tone_info.addWidget(tone_lbl)

        tone_desc = QLabel(tr(
            '礼貌适合野队与陌生玩家，口语适合熟人与公会聊天；不写入屏幕缓存，发出的日语在本次运行内自动直替回原中文；使用百炼 qwen-mt 时自动借用 qwen-flash。'
        ))
        tone_desc.setFont(ui_font(8.8, QFont.Medium))
        tone_desc.setStyleSheet('color: #8A827C;')
        tone_desc.setWordWrap(True)
        tone_desc.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tone_info.addWidget(tone_desc)

        cur_tone = str(config.get('clipboard_tone', 'polite') or 'polite').strip().lower()
        if cur_tone not in ('polite', 'casual'):
            cur_tone = 'polite'
        self._clipboard_tone_seg = AnimatedSegmentedControl(
            [
                ('polite', tr('礼貌')),
                ('casual', tr('口语')),
            ],
            current_key=cur_tone,
            height=34,
            font_size=9.3,
            radius=9.0,
        )
        self._clipboard_tone_seg.setFixedWidth(168)
        self._clipboard_tone_seg.changed.connect(self._on_clipboard_tone_changed)

        tone_row.addLayout(tone_info, 1)
        tone_row.addWidget(self._clipboard_tone_seg, 0, Qt.AlignRight | Qt.AlignVCenter)
        c.addWidget(tone_row_w)

        c.addStretch()

        if self._hotkey_status_map:
            self.set_hotkey_status(self._hotkey_status_map)

    def _on_clipboard_tone_changed(self, tone_key: str):
        tone = tone_key if tone_key in ('polite', 'casual') else 'polite'
        config['clipboard_tone'] = tone
        save_config(config)

    def _on_hotkey_btn_recording_changed(self, _recording: bool):
        any_rec = any(
            row['btn'].is_recording()
            for row in self._hotkey_rows.values()
        )
        self.hotkey_capture_toggled.emit(bool(any_rec))

    def cancel_hotkey_recording(self):
        for row in list(self._hotkey_rows.values()):
            btn = row.get('btn')
            if btn is not None and btn.is_recording():
                btn.cancel_recording()

    def _on_hotkey_captured(self, action: str, spec: str):
        hotkeys = dict(DEFAULT_HOTKEYS)
        if isinstance(config.get('hotkeys'), dict):
            hotkeys.update(config['hotkeys'])

        row = self._hotkey_rows.get(action)
        for other_action, other_spec in hotkeys.items():
            if other_action != action and isinstance(other_spec, str) and other_spec.strip():
                if other_spec.strip().lower() == spec.strip().lower():
                    prev_spec = hotkeys.get(action, '')
                    if row is not None:
                        row['btn'].set_hotkey(prev_spec if isinstance(prev_spec, str) else '')
                        lbl = row['status_lbl']
                        lbl.setText(tr(
                            '与「{name}」快捷键冲突，请换一个按键',
                            name=self._action_display_name(other_action),
                        ))
                        lbl.setStyleSheet('color: #D70015;')
                        lbl.show()
                    return

        hotkeys[action] = spec
        config['hotkeys'] = hotkeys
        save_config(config)
        if row is not None:
            row['status_lbl'].setText('')
            row['status_lbl'].hide()
        self.hotkeys_changed.emit()

    def _on_hotkey_cleared(self, action: str):
        self.cancel_hotkey_recording()
        hotkeys = dict(DEFAULT_HOTKEYS)
        if isinstance(config.get('hotkeys'), dict):
            hotkeys.update(config['hotkeys'])
        hotkeys[action] = ''
        config['hotkeys'] = hotkeys
        save_config(config)
        row = self._hotkey_rows.get(action)
        if row is not None:
            row['btn'].set_hotkey('')
            row['status_lbl'].setText('')
            row['status_lbl'].hide()
        self.hotkeys_changed.emit()

    def _reset_default_hotkeys(self):
        self.cancel_hotkey_recording()
        config['hotkeys'] = dict(DEFAULT_HOTKEYS)
        save_config(config)
        for action, row in self._hotkey_rows.items():
            row['btn'].set_hotkey(DEFAULT_HOTKEYS.get(action, ''))
            row['status_lbl'].setText('')
            row['status_lbl'].hide()
        self.hotkeys_changed.emit()

    def set_hotkey_status(self, status_map: dict):
        self._hotkey_status_map = dict(status_map or {})
        for action, row in self._hotkey_rows.items():
            ok, reason = self._hotkey_status_map.get(action, (True, ''))
            lbl = row['status_lbl']
            if ok:
                lbl.setText('')
                lbl.hide()
            elif reason == 'occupied':
                lbl.setText(tr('注册失败：可能已被其他程序占用'))
                lbl.setStyleSheet('color: #C46A00;')
                lbl.show()
            elif reason == 'conflict':
                lbl.setText(tr('与其他快捷键冲突'))
                lbl.setStyleSheet('color: #D70015;')
                lbl.show()
            else:
                lbl.setText(tr('无效按键组合'))
                lbl.setStyleSheet('color: #D70015;')
                lbl.show()

    # ============== 关于页与自动更新 ==============

    @staticmethod
    def _format_update_bytes(num_bytes: int) -> str:
        val = max(0, int(num_bytes or 0))
        if val < 1024:
            return f'{val} B'
        if val < 1024 * 1024:
            return f'{val / 1024:.1f} KB'
        return f'{val / (1024 * 1024):.1f} MB'

    def _build_about_tab(self):
        c = self.content_container

        # 分节 1：软件信息、当前版本与作者跳转
        c.addWidget(SectionDivider(tr('软件信息')))

        brand_row = QHBoxLayout()
        brand_row.setSpacing(12)

        logo_lbl = QLabel()
        if self._logo_icon is not None and not self._logo_icon.isNull():
            logo_lbl.setPixmap(self._logo_icon.pixmap(44, 44))
        logo_lbl.setFixedSize(44, 44)
        logo_lbl.setAlignment(Qt.AlignCenter)
        logo_lbl.setStyleSheet('background: transparent;')
        brand_row.addWidget(logo_lbl)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(3)

        name_ver_row = QHBoxLayout()
        name_ver_row.setSpacing(8)
        app_lbl = QLabel(tr('Foxo'))
        app_lbl.setFont(ui_font(13.5, QFont.Bold))
        app_lbl.setStyleSheet('color: #1D1D1F;')
        name_ver_row.addWidget(app_lbl)

        ver_badge = QLabel(f'v{__version__}')
        ver_badge.setFont(ui_font(9.0, QFont.Bold))
        ver_badge.setStyleSheet(
            'color: #C46A00; background: #FAEBDD; padding: 2px 9px; '
            'border-radius: 8px; border: 1px solid #F0C999;'
        )
        name_ver_row.addWidget(ver_badge)
        name_ver_row.addStretch()
        brand_col.addLayout(name_ver_row)

        desc_lbl = QLabel(tr('实时屏幕翻译工具'))
        desc_lbl.setFont(ui_font(9.5, QFont.Medium))
        desc_lbl.setStyleSheet('color: #8A827C;')
        brand_col.addWidget(desc_lbl)
        brand_row.addLayout(brand_col, 1)
        c.addLayout(brand_row)

        sep1 = QFrame()
        sep1.setFixedHeight(1)
        sep1.setStyleSheet('background: #EADAD3; border: none;')
        c.addWidget(sep1)

        # 作者行（哔哩哔哩主页跳转）
        author_row = QHBoxLayout()
        author_row.setSpacing(12)
        author_col = QVBoxLayout()
        author_col.setSpacing(2)
        author_k = QLabel(tr('作者'))
        author_k.setFont(ui_font(9.2, QFont.Medium))
        author_k.setStyleSheet('color: #8A827C;')
        author_v = QLabel(f'{AUTHOR_NAME}  ·  {tr("哔哩哔哩个人空间")}')
        author_v.setFont(ui_font(10.0, QFont.Bold))
        author_v.setStyleSheet('color: #1D1D1F;')
        author_v.setWordWrap(True)
        author_col.addWidget(author_k)
        author_col.addWidget(author_v)
        author_row.addLayout(author_col, 1)

        author_btn = AnimatedSecondaryButton(tr('访问作者主页'), variant='accent_soft', radius=9)
        author_btn.setFont(ui_font(9.5, QFont.Bold))
        author_btn.setFixedHeight(34)
        author_btn.clicked.connect(self._open_author_space)
        author_row.addWidget(author_btn, 0, Qt.AlignVCenter)
        c.addLayout(author_row)

        # GitHub 仓库行
        repo_row = QHBoxLayout()
        repo_row.setSpacing(12)
        repo_col = QVBoxLayout()
        repo_col.setSpacing(2)
        repo_k = QLabel(tr('GitHub 仓库'))
        repo_k.setFont(ui_font(9.2, QFont.Medium))
        repo_k.setStyleSheet('color: #8A827C;')
        repo_v = QLabel('')
        repo_v.setFont(ui_font(9.5, QFont.Medium))
        repo_v.setStyleSheet('color: #57534E;')
        repo_v.setWordWrap(True)
        repo_col.addWidget(repo_k)
        repo_col.addWidget(repo_v)
        repo_row.addLayout(repo_col, 1)

        repo_btn = AnimatedSecondaryButton(tr('打开仓库'), variant='outline', radius=9)
        repo_btn.setFont(ui_font(9.5, QFont.Bold))
        repo_btn.setFixedHeight(34)
        repo_btn.clicked.connect(self._open_github_repo)
        repo_row.addWidget(repo_btn, 0, Qt.AlignVCenter)
        c.addLayout(repo_row)

        # 分节 2：GitHub 检查更新与自动更新
        status_badge = QLabel('')
        status_badge.setFont(ui_font(8.8, QFont.Bold))
        c.addWidget(SectionDivider(tr('检查更新与自动更新'), right_widgets=[status_badge]))

        u_desc = QLabel(tr('默认优先使用 GitHub 官方源检测更新，网络异常时自动切换镜像源。'))
        u_desc.setFont(ui_font(9.3, QFont.Medium))
        u_desc.setStyleSheet('color: #8A827C;')
        u_desc.setWordWrap(True)
        c.addWidget(u_desc)

        auto_toggle = self._add_toggle_row(
            c,
            tr('启动时自动检查更新'),
            bool(config.get('auto_check_update', True)),
            self._on_auto_check_toggle,
        )

        status_lbl = QLabel('')
        status_lbl.setFont(ui_font(9.3, QFont.Medium))
        status_lbl.setStyleSheet('color: #57534E;')
        status_lbl.setWordWrap(True)
        c.addWidget(status_lbl)

        progress_bar = QProgressBar()
        progress_bar.setFixedHeight(8)
        progress_bar.setRange(0, 100)
        progress_bar.setValue(0)
        progress_bar.setTextVisible(False)
        progress_bar.setStyleSheet(
            'QProgressBar { background: #EDE0D9; border: none; border-radius: 4px; } '
            'QProgressBar::chunk { background: #FF9500; border-radius: 4px; }'
        )
        progress_bar.hide()
        c.addWidget(progress_bar)

        u_btn_row = QHBoxLayout()
        u_btn_row.setSpacing(10)
        check_btn = AnimatedPrimaryButton(tr('GitHub 检查更新'), variant='primary', radius=10)
        check_btn.setFont(ui_font(9.8, QFont.Bold))
        check_btn.setFixedHeight(38)
        check_btn.clicked.connect(lambda: self.start_update_check(manual=True))
        u_btn_row.addWidget(check_btn)

        auto_update_btn = AnimatedSecondaryButton(tr('立即自动更新'), variant='accent_soft', radius=10)
        auto_update_btn.setFont(ui_font(9.8, QFont.Bold))
        auto_update_btn.setFixedHeight(38)
        auto_update_btn.clicked.connect(self._on_auto_update_btn_clicked)
        u_btn_row.addWidget(auto_update_btn)
        u_btn_row.addStretch()
        c.addLayout(u_btn_row)

        # 分节 3：更新公告
        notes_ver_lbl = QLabel('')
        notes_ver_lbl.setFont(ui_font(9.0, QFont.Medium))
        notes_ver_lbl.setStyleSheet('color: #8A827C;')
        c.addWidget(SectionDivider(tr('更新公告'), right_widgets=[notes_ver_lbl]))

        notes_box = QFrame()
        notes_box.setObjectName('notesBox')
        notes_box.setStyleSheet(
            'QFrame#notesBox { background: #F9ECE6; border: 1px solid #EADAD3; border-radius: 10px; }'
        )
        nb_lay = QVBoxLayout(notes_box)
        nb_lay.setContentsMargins(14, 12, 14, 12)
        notes_lbl = QLabel('')
        notes_lbl.setFont(ui_font(9.4, QFont.Medium))
        notes_lbl.setStyleSheet('color: #57534E; background: transparent; border: none;')
        notes_lbl.setWordWrap(True)
        notes_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        nb_lay.addWidget(notes_lbl)
        c.addWidget(notes_box)

        notes_hint_lbl = QLabel(
            tr('GitHub 页面暂未创建，当前显示本地版本公告；配置仓库后将自动拉取在线更新公告。')
        )
        notes_hint_lbl.setFont(ui_font(9.0, QFont.Medium))
        notes_hint_lbl.setStyleSheet('color: #A69D96;')
        notes_hint_lbl.setWordWrap(True)
        c.addWidget(notes_hint_lbl)

        c.addStretch()

        self._about_widgets = {
            'author_btn': author_btn,
            'repo_val_lbl': repo_v,
            'repo_btn': repo_btn,
            'status_badge': status_badge,
            'auto_toggle': auto_toggle,
            'status_lbl': status_lbl,
            'progress_bar': progress_bar,
            'check_btn': check_btn,
            'auto_update_btn': auto_update_btn,
            'notes_ver_lbl': notes_ver_lbl,
            'notes_lbl': notes_lbl,
            'notes_hint_lbl': notes_hint_lbl,
        }
        self._refresh_about_ui()

    def _set_about_badge(self, badge_lbl, text: str, color: str):
        qc = QColor(color)
        bg_rgba = f'rgba({qc.red()}, {qc.green()}, {qc.blue()}, 28)'
        bd_rgba = f'rgba({qc.red()}, {qc.green()}, {qc.blue()}, 78)'
        badge_lbl.setText(text)
        badge_lbl.setStyleSheet(
            f'color: {color}; background: {bg_rgba}; padding: 2px 9px; '
            f'border-radius: 8px; border: 1px solid {bd_rgba};'
        )

    def _refresh_about_ui(self):
        if self._current_tab != 'about' or not self._about_widgets:
            return
        w = self._about_widgets
        required_keys = (
            'repo_val_lbl', 'status_badge', 'status_lbl', 'progress_bar',
            'check_btn', 'auto_update_btn', 'notes_ver_lbl', 'notes_lbl', 'notes_hint_lbl',
        )
        if not all(k in w and w[k] is not None for k in required_keys):
            return

        repo_slug = get_github_repo()
        repo_url = get_github_repo_url()
        w['repo_val_lbl'].setText(repo_url if repo_url else tr('暂未创建（敬请期待）'))

        info = self._update_info
        if self._update_downloading:
            self._set_about_badge(w['status_badge'], tr('下载中'), '#C46A00')
            w['check_btn'].setEnabled(False)
            w['check_btn'].setText(tr('GitHub 检查更新'))
            w['auto_update_btn'].setEnabled(True)
            w['auto_update_btn'].setText(tr('取消下载'))
            w['auto_update_btn'].setToolTip('')
            w['progress_bar'].setVisible(True)
        elif self._update_checking:
            self._set_about_badge(w['status_badge'], tr('正在检测'), '#C46A00')
            w['status_lbl'].setText(
                tr('正在从 GitHub 官方源检查更新（不可用时将自动切换镜像源）...')
            )
            w['check_btn'].setEnabled(False)
            w['check_btn'].setText(tr('检查中...'))
            w['auto_update_btn'].setEnabled(False)
            w['auto_update_btn'].setText(tr('立即自动更新'))
            w['auto_update_btn'].setToolTip('')
            w['progress_bar'].setVisible(False)
        elif info is not None:
            w['progress_bar'].setVisible(False)
            w['check_btn'].setEnabled(True)
            w['check_btn'].setText(tr('GitHub 检查更新'))
            w['auto_update_btn'].setText(tr('立即自动更新'))

            if info.status == 'unconfigured':
                self._set_about_badge(w['status_badge'], tr('未配置仓库'), '#8A827C')
                w['status_lbl'].setText(
                    tr('GitHub 页面暂未创建，当前仅保留本地版本信息与检查更新入口；创建仓库并填入仓库地址后即可启用在线检测与自动更新。')
                )
                w['auto_update_btn'].setEnabled(False)
                w['auto_update_btn'].setToolTip(tr('暂无可用新版本可更新，请先执行检查更新。'))
            elif info.status == 'update_available':
                self._set_about_badge(w['status_badge'], tr('发现新版本'), '#C46A00')
                w['status_lbl'].setText(
                    tr(
                        '发现新版本 v{latest}（当前 v{current}，来源：{src}）',
                        latest=info.latest_version,
                        current=info.current_version,
                        src=info.source_label or 'GitHub',
                    )
                )
                can_dl = bool(info.asset_url)
                w['auto_update_btn'].setEnabled(can_dl)
                w['auto_update_btn'].setToolTip(
                    '' if can_dl else tr('当前版本未附带自动下载安装包地址，请前往发布页手动下载。')
                )
            elif info.status == 'up_to_date':
                self._set_about_badge(w['status_badge'], tr('已是最新'), '#1F8E3D')
                w['status_lbl'].setText(
                    tr(
                        '当前已是最新版本 v{ver}（来源：{src}）',
                        ver=info.current_version,
                        src=info.source_label or 'GitHub',
                    )
                )
                w['auto_update_btn'].setEnabled(False)
                w['auto_update_btn'].setToolTip(tr('暂无可用新版本可更新，请先执行检查更新。'))
            else:
                self._set_about_badge(w['status_badge'], tr('检测失败'), '#D70015')
                w['status_lbl'].setText(tr('检查更新失败：{err}', err=info.error or ''))
                w['auto_update_btn'].setEnabled(False)
                w['auto_update_btn'].setToolTip(tr('暂无可用新版本可更新，请先执行检查更新。'))
        else:
            w['progress_bar'].setVisible(False)
            w['check_btn'].setEnabled(True)
            w['check_btn'].setText(tr('GitHub 检查更新'))
            w['auto_update_btn'].setEnabled(False)
            w['auto_update_btn'].setText(tr('立即自动更新'))
            w['auto_update_btn'].setToolTip(tr('暂无可用新版本可更新，请先执行检查更新。'))
            if not repo_slug:
                self._set_about_badge(w['status_badge'], tr('未配置仓库'), '#8A827C')
                w['status_lbl'].setText(
                    tr('GitHub 页面暂未创建，当前仅保留本地版本信息与检查更新入口；创建仓库并填入仓库地址后即可启用在线检测与自动更新。')
                )
            else:
                self._set_about_badge(w['status_badge'], tr('等待检测'), '#8A827C')
                w['status_lbl'].setText(
                    tr('默认优先使用 GitHub 官方源检测更新，网络异常时自动切换镜像源。')
                )

        if info is not None and info.latest_version:
            date_part = (info.published_at or '')[:10]
            ver_txt = f'v{info.latest_version}' + (f' · {date_part}' if date_part else '')
            w['notes_ver_lbl'].setText(ver_txt)
            w['notes_lbl'].setText(info.release_notes or get_local_release_notes())
        else:
            w['notes_ver_lbl'].setText(tr('当前版本 v{ver}', ver=__version__))
            w['notes_lbl'].setText(get_local_release_notes())

        w['notes_hint_lbl'].setVisible(not bool(repo_slug))

    def _on_auto_check_toggle(self, checked: bool):
        config['auto_check_update'] = bool(checked)
        save_config(config)

    def _open_author_space(self):
        QDesktopServices.openUrl(QUrl(AUTHOR_BILIBILI_URL))

    def _open_github_repo(self):
        repo_url = get_github_repo_url()
        if not repo_url:
            _show_message_box(
                self,
                QMessageBox.Information,
                tr('GitHub 页面暂未创建'),
                tr('GitHub 仓库页面暂未创建，待发布后将在此关联项目主页并支持检查更新与自动更新。'),
                QMessageBox.Ok,
                QMessageBox.Ok,
            )
            return
        QDesktopServices.openUrl(QUrl(repo_url))

    def start_update_check(self, manual: bool = True):
        if self._update_checking:
            return
        if not get_github_repo():
            self._update_info = UpdateInfo(
                status='unconfigured',
                current_version=__version__,
                release_notes=get_local_release_notes(),
            )
            self._refresh_about_ui()
            if manual:
                _show_message_box(
                    self,
                    QMessageBox.Information,
                    tr('GitHub 页面暂未创建'),
                    tr('GitHub 仓库页面暂未创建，待发布后将在此关联项目主页并支持检查更新与自动更新。'),
                    QMessageBox.Ok,
                    QMessageBox.Ok,
                )
            return

        self._update_checking = True
        self._refresh_about_ui()

        thread = _UpdateCheckThread(parent=self)
        self._update_check_thread = thread
        self._retiring_threads.add(thread)
        thread.checked.connect(lambda info, m=manual: self._on_update_checked(info, m))
        thread.finished.connect(lambda th=thread: (
            self._retiring_threads.discard(th),
            th.deleteLater(),
        ))
        thread.start()

    def _on_update_checked(self, info: UpdateInfo, manual: bool = True):
        self._update_checking = False
        self._update_info = info
        self._refresh_about_ui()
        if not manual and info is not None and info.status == 'update_available':
            self.update_available_noticed.emit(info)

    def _on_auto_update_btn_clicked(self):
        if self._update_downloading:
            th = self._update_download_thread
            if th is not None:
                th.cancel()
            return
        self._start_auto_update()

    def _start_auto_update(self):
        info = self._update_info
        if info is None or not info.has_update:
            _show_message_box(
                self,
                QMessageBox.Information,
                tr('提示'),
                tr('暂无可用新版本可更新，请先执行检查更新。'),
                QMessageBox.Ok,
                QMessageBox.Ok,
            )
            return
        if not info.asset_url:
            _show_message_box(
                self,
                QMessageBox.Information,
                tr('提示'),
                tr('当前版本未附带自动下载安装包地址，请前往发布页手动下载。'),
                QMessageBox.Ok,
                QMessageBox.Ok,
            )
            return

        self._update_downloading = True
        self._refresh_about_ui()
        if self._current_tab == 'about' and self._about_widgets:
            bar = self._about_widgets.get('progress_bar')
            lbl = self._about_widgets.get('status_lbl')
            if bar is not None:
                bar.setRange(0, 0)
            if lbl is not None:
                lbl.setText(tr('正在准备下载更新...'))

        dest_dir = os.path.join(APP_DIR, '_update')
        thread = _UpdateDownloadThread(
            info.asset_url,
            dest_dir,
            asset_name=info.asset_name,
            preferred_mirror=info.mirror_prefix,
            prefer_mirror_first=(info.source_type == 'mirror' and bool(info.mirror_prefix)),
            parent=self,
        )
        self._update_download_thread = thread
        self._retiring_threads.add(thread)
        thread.progress.connect(self._on_update_download_progress)
        thread.finished_ok.connect(self._on_update_downloaded)
        thread.failed.connect(self._on_update_download_failed)
        thread.finished.connect(lambda th=thread: (
            self._retiring_threads.discard(th),
            th.deleteLater(),
        ))
        thread.start()

    def _on_update_download_progress(self, done: int, total: int, src_label: str):
        if self._current_tab != 'about' or not self._about_widgets:
            return
        bar = self._about_widgets.get('progress_bar')
        lbl = self._about_widgets.get('status_lbl')
        done_str = self._format_update_bytes(done)
        if total > 0:
            pct = min(100, int(done * 100 / total))
            if bar is not None:
                if bar.maximum() == 0:
                    bar.setRange(0, 100)
                bar.setValue(pct)
            if lbl is not None:
                lbl.setText(
                    tr(
                        '正在从 {src} 下载... {pct}% ({done}/{total})',
                        src=src_label or 'GitHub',
                        pct=pct,
                        done=done_str,
                        total=self._format_update_bytes(total),
                    )
                )
        else:
            if bar is not None and bar.maximum() != 0:
                bar.setRange(0, 0)
            if lbl is not None:
                lbl.setText(
                    tr('正在从 {src} 下载... {done}', src=src_label or 'GitHub', done=done_str)
                )

    def _on_update_downloaded(self, path: str, src_label: str):
        self._update_downloading = False
        self._refresh_about_ui()
        if self._current_tab == 'about' and self._about_widgets:
            lbl = self._about_widgets.get('status_lbl')
            if lbl is not None:
                lbl.setText(tr('下载已完成（来源：{src}）', src=src_label or 'GitHub'))

        ver_txt = (
            self._update_info.latest_version
            if self._update_info is not None and self._update_info.latest_version
            else __version__
        )
        if IS_FROZEN:
            confirm = _show_message_box(
                self,
                QMessageBox.Question,
                tr('更新已就绪'),
                tr(
                    '新版本 v{ver} 已下载完成（来源：{src}）。\n\n点击「是」立即关闭当前程序并自动替换重启为新版本；点击「否」稍后手动更新。',
                    ver=ver_txt,
                    src=src_label or 'GitHub',
                ),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if confirm == QMessageBox.Yes:
                try:
                    bat_path, _staged = prepare_windows_exe_update(path)
                    self.update_install_requested.emit(bat_path)
                except Exception as e:
                    _show_message_box(
                        self,
                        QMessageBox.Warning,
                        tr('自动更新失败'),
                        tr('下载或应用更新时出错：{err}', err=str(e)),
                        QMessageBox.Ok,
                        QMessageBox.Ok,
                    )
        else:
            _show_message_box(
                self,
                QMessageBox.Information,
                tr('更新已就绪'),
                tr(
                    '源码模式暂不支持自动覆盖可执行文件，安装包已保存至：\n{path}\n\n来源：{src}',
                    path=path,
                    src=src_label or 'GitHub',
                ),
                QMessageBox.Ok,
                QMessageBox.Ok,
            )

    def _on_update_download_failed(self, err: str):
        self._update_downloading = False
        self._refresh_about_ui()
        if str(err or '').strip() == '下载已取消':
            if self._current_tab == 'about' and self._about_widgets:
                lbl = self._about_widgets.get('status_lbl')
                if lbl is not None:
                    lbl.setText(tr('已取消更新下载。'))
            return
        _show_message_box(
            self,
            QMessageBox.Warning,
            tr('自动更新失败'),
            tr('下载或应用更新时出错：{err}', err=str(err or '')),
            QMessageBox.Ok,
            QMessageBox.Ok,
        )

    # ============== 开发者页 ==============

    def _on_toggle_allow_screen_recording(self, checked: bool, sw=None):
        """切换「允许录屏（演示模式）」：开启前弹窗详细说明用途并确认"""
        checked = bool(checked)
        if checked:
            msg = tr(
                '开启后将允许 OBS 等录屏或直播软件直接采集到 Foxo 的翻译覆盖层（保留原位底色融合与淡入动效）：\n\n'
                '• 原理：关闭覆盖层的系统防截屏保护（WDA_EXCLUDEFROMCAPTURE），并自动改用 Windows 窗口级独立抓取（WGC）仅捕获游戏窗口本体，避免自动翻译时出现自捕获闪烁。\n'
                '• 建议：游戏使用窗口化或无边框全屏，并在 Foxo 中选择「应用窗口」模式（无边框全屏也可使用「全屏翻译」），OBS 使用「显示器采集」即可录到译文。\n'
                '• 注意：日常游玩无需开启此项；关闭后将立即恢复默认防截屏保护。\n\n'
                '确定要开启「允许录屏（演示模式）」吗？'
            )
            if not _wgc_is_available():
                msg = msg + '\n\n' + tr('提示：当前环境未检测到 windows-capture 组件，开启后将无法使用 WGC 窗口级独立抓取，自动翻译可能出现自捕获闪烁。')
            confirm = _show_message_box(
                self,
                QMessageBox.Information,
                tr('开启允许录屏（演示模式）'),
                msg,
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if confirm != QMessageBox.Yes:
                target_sw = sw or self._recording_mode_switch
                if target_sw is not None:
                    target_sw.blockSignals(True)
                    target_sw.setChecked(False)
                    target_sw.blockSignals(False)
                return

        config['allow_screen_recording'] = checked
        save_config(config)
        if self._dev_recording_status_label is not None:
            self._dev_recording_status_label.setText(
                tr('允许录屏（演示模式）: 已开启') if checked else tr('允许录屏（演示模式）: 未开启')
            )
        self.recording_mode_changed.emit(checked)

    def _build_developer_tab(self):
        c = self.content_container

        c.addWidget(SectionDivider(tr('录屏与演示')))

        rec_sw = self._add_toggle_row(
            c,
            tr('允许录屏（演示模式）'),
            bool(config.get('allow_screen_recording', False)),
            lambda val: self._on_toggle_allow_screen_recording(val, self._recording_mode_switch),
            desc=tr('关闭覆盖层防截屏保护以便 OBS 等录屏软件采集，同时自动改用 Windows 窗口级独立抓取避免自捕获闪烁（建议游戏窗口化或无边框全屏）'),
        )
        self._recording_mode_switch = rec_sw

        c.addWidget(SectionDivider(tr('运行日志')))

        self._dev_log_limit_slider = self._add_slider_to_layout(
            c,
            tr('日志文件数量上限'),
            'log_max_files',
            3,
            30,
            10,
            1,
            fmt=lambda v: tr('{v} 个', v=v),
            tip=tr('超过上限时自动删除最早的日志文件（单文件上限 2 MB），避免长期运行占用过多空间'),
            on_changed=self._on_log_max_files_changed,
        )

        log_bar = QFrame()
        log_bar.setObjectName('logManageBar')
        log_bar.setStyleSheet(
            'QFrame#logManageBar { background: #F9ECE6; border: 1px solid #EADAD3; border-radius: 10px; }'
        )
        log_lay = QHBoxLayout(log_bar)
        log_lay.setContentsMargins(12, 10, 10, 10)
        log_lay.setSpacing(8)

        log_stats_lbl = QLabel('')
        log_stats_lbl.setFont(ui_font(9.2, QFont.Medium))
        log_stats_lbl.setStyleSheet('color: #57534E; background: transparent; border: none;')
        log_stats_lbl.setWordWrap(True)
        log_lay.addWidget(log_stats_lbl, 1)
        self._dev_log_stats_label = log_stats_lbl

        export_log_btn = AnimatedPrimaryButton(tr('导出日志'), radius=8)
        export_log_btn.setFont(ui_font(9.2, QFont.Bold))
        export_log_btn.setFixedHeight(32)
        export_log_btn.clicked.connect(self._on_export_logs)
        log_lay.addWidget(export_log_btn, 0)
        self._dev_export_log_btn = export_log_btn

        open_log_btn = AnimatedSecondaryButton(tr('打开目录'), radius=8)
        open_log_btn.setFont(ui_font(9.2, QFont.Medium))
        open_log_btn.setFixedHeight(32)
        open_log_btn.clicked.connect(self._on_open_logs_dir)
        log_lay.addWidget(open_log_btn, 0)
        self._dev_open_log_btn = open_log_btn

        clear_log_btn = AnimatedSecondaryButton(tr('清空日志'), variant='danger_ghost', radius=8)
        clear_log_btn.setFont(ui_font(9.2, QFont.Medium))
        clear_log_btn.setFixedHeight(32)
        clear_log_btn.clicked.connect(self._on_clear_logs)
        log_lay.addWidget(clear_log_btn, 0)
        self._dev_clear_log_btn = clear_log_btn

        c.addWidget(log_bar)
        self._refresh_log_stats()

        c.addWidget(SectionDivider(tr('调试信息')))

        from foxo import __version__
        from foxo.dxgi_capture import is_available as dxgi_ok
        from foxo.translate_cache import stats as cache_stats
        wgc_ok = bool(_wgc_is_available())
        rec_on = bool(config.get('allow_screen_recording', False))
        info_lines = [
            f'版本: Foxo v{__version__}',
            f'DXGI 可用: {"是" if dxgi_ok() else "否"}',
            f'WGC 窗口独立抓取可用: {"是" if wgc_ok else "否"}',
            f'WinRT 原生 OCR 可用: {"是 (" + ", ".join(_winrt_langs()) + ")" if _WINRT_OCR_AVAILABLE else "否"}',
            f'当前翻译源: {config.get("translation_source", "unknown")}',
            f'OCR 引擎: {config.get("ocr_engine", "auto")}',
            f'截图引擎: {config.get("capture_engine", "unknown")}',
            f'界面语言: {config.get("language", "zh")}',
        ]
        try:
            cs = cache_stats()
            size_text = cs.get('size_text', f'{cs["size_kb"]} KB')
            info_lines.append(f'翻译缓存: {cs["entries"]} 条 / {size_text}')
        except Exception:
            info_lines.append('翻译缓存: 不可用')
        dbg_box = QFrame()
        dbg_box.setObjectName('dbgBox')
        dbg_box.setStyleSheet(
            'QFrame#dbgBox { background: #F9ECE6; border: 1px solid #EADAD3; border-radius: 10px; }'
        )
        d_lay = QVBoxLayout(dbg_box)
        d_lay.setContentsMargins(14, 12, 14, 12)
        d_lay.setSpacing(6)
        for line in info_lines:
            il = QLabel(line)
            il.setFont(mono_font(9.2, QFont.Medium))
            il.setStyleSheet('color: #57534E; background: transparent; border: none;')
            d_lay.addWidget(il)
        rec_status_lbl = QLabel(
            tr('允许录屏（演示模式）: 已开启') if rec_on else tr('允许录屏（演示模式）: 未开启')
        )
        rec_status_lbl.setFont(mono_font(9.2, QFont.Medium))
        rec_status_lbl.setStyleSheet('color: #57534E; background: transparent; border: none;')
        d_lay.addWidget(rec_status_lbl)
        self._dev_recording_status_label = rec_status_lbl
        c.addWidget(dbg_box)

        c.addWidget(SectionDivider(tr('恢复出厂设置')))

        rd = QLabel(tr('将应用恢复到首次启动时的状态：\n• 清空所有配置（翻译源密钥、参数设置等）\n• 清空翻译结果缓存（SQLite）\n• 所有参数恢复默认值\n• 当前设置面板立即刷新'))
        rd.setFont(ui_font(9.5, QFont.Medium))
        rd.setStyleSheet('color: #57534E;')
        rd.setWordWrap(True)
        c.addWidget(rd)

        r_btn_row = QHBoxLayout()
        r_btn_row.addStretch()
        reset_btn = AnimatedPrimaryButton(tr('恢复出厂设置'), variant='danger', radius=10)
        reset_btn.setFont(ui_font(10.0, QFont.Bold))
        reset_btn.setFixedHeight(40)
        reset_btn.clicked.connect(self._on_factory_reset)
        r_btn_row.addWidget(reset_btn)
        c.addLayout(r_btn_row)

        c.addStretch()

    def _refresh_log_stats(self):
        lbl = getattr(self, '_dev_log_stats_label', None)
        if lbl is None:
            return
        try:
            st = get_log_stats()
            lbl.setText(
                tr(
                    '当前日志：{count} 个文件 / {size}',
                    count=st['count'],
                    size=st['size_text'],
                )
            )
        except Exception:
            lbl.setText(tr('当前日志：不可用'))

    def _on_log_max_files_changed(self, val: int):
        try:
            prune_old_logs(max_files=int(val))
        except Exception:
            pass
        self._refresh_log_stats()

    def _on_export_logs(self):
        import datetime as _dt
        import subprocess as _sp
        default_name = f'Foxo_logs_{_dt.datetime.now().strftime("%Y%m%d_%H%M%S")}.zip'
        desktop_dir = os.path.join(os.path.expanduser('~'), 'Desktop')
        base_dir = desktop_dir if os.path.isdir(desktop_dir) else APP_DIR
        default_path = os.path.join(base_dir, default_name)

        dest_path, _ = QFileDialog.getSaveFileName(
            self,
            tr('导出运行日志'),
            default_path,
            'ZIP Archive (*.zip)',
        )
        if not dest_path:
            return
        if not dest_path.lower().endswith('.zip'):
            dest_path = dest_path + '.zip'

        try:
            from foxo.dxgi_capture import is_available as dxgi_ok
            extra = {
                'dxgi_available': bool(dxgi_ok()),
                'wgc_available': bool(_wgc_is_available()),
                'winrt_ocr_available': bool(_WINRT_OCR_AVAILABLE),
                'directml_available': bool(_DIRECTML_AVAILABLE),
            }
            res = export_logs_zip(dest_path, config_snapshot=config, extra_info=extra)
            self._refresh_log_stats()
            open_dir = _show_message_box(
                self,
                QMessageBox.Information,
                tr('日志导出成功'),
                tr(
                    '已将 {count} 个日志文件与脱敏诊断信息导出至：\n{path}\n\n导出的日志已自动脱敏 API Key 与密钥，可直接上传反馈问题。\n是否立即打开所在文件夹？',
                    count=res['log_count'],
                    path=res['path'],
                ),
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if open_dir == QMessageBox.Yes:
                try:
                    _sp.Popen(['explorer', '/select,', os.path.normpath(res['path'])])
                except Exception:
                    QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(os.path.abspath(res['path']))))
        except Exception as e:
            _show_message_box(
                self,
                QMessageBox.Warning,
                tr('日志导出失败'),
                tr('导出日志时出错：{err}', err=str(e)),
                QMessageBox.Ok,
                QMessageBox.Ok,
            )

    def _on_open_logs_dir(self):
        try:
            os.makedirs(LOGS_DIR, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(LOGS_DIR))
        except Exception as e:
            _show_message_box(
                self,
                QMessageBox.Warning,
                tr('打开日志目录失败'),
                tr('无法打开日志目录：{err}', err=str(e)),
                QMessageBox.Ok,
                QMessageBox.Ok,
            )

    def _on_clear_logs(self):
        confirm = _show_message_box(
            self,
            QMessageBox.Warning,
            tr('确认清空日志？'),
            tr('将删除所有历史运行日志文件，仅保留当前会话的空白日志。是否继续？'),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        try:
            clear_logs()
        except Exception:
            pass
        self._refresh_log_stats()

    def _on_factory_reset(self):
        """恢复出厂设置：清空配置 + 清缓存，不重启

        与「初始化」按钮的区别：
          - 初始化：弹出引导对话框，用户可以选择语言与默认翻译源后再应用
          - 恢复出厂：直接全部清空到默认值，不重启，当前面板立即刷新
        """
        from PySide6.QtWidgets import QMessageBox

        # 1. 二次确认
        confirm = _show_message_box(
            self,
            QMessageBox.Warning,
            tr('确认恢复出厂设置？'),
            tr('此操作将清空所有设置和翻译缓存。\n\n请确认：\n• 所有翻译源 API 密钥将被删除\n• 所有自定义参数将恢复默认\n• 翻译缓存数据库将清空\n\n此操作无法撤销，是否继续？'),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        if confirm != QMessageBox.Yes:
            return

        # 2. 清空 config 到纯默认值
        import copy
        defaults = copy.deepcopy(DEFAULT_CONFIG)
        config.clear()
        config.update(defaults)
        save_config(config)
        self._settings_mode = config.get('settings_mode', 'simple')
        if hasattr(self, '_mode_seg_control') and self._mode_seg_control is not None:
            self._mode_seg_control.set_current(self._settings_mode, animate=True)
        self._sync_developer_nav_visibility()
        if not self._is_pro_mode() and self._current_tab == 'developer':
            self._current_tab = 'provider'
        self.current_provider = config.get('translation_source', 'ai')

        # 3. 清空 SQLite 翻译缓存
        try:
            from foxo.translate_cache import clear as clear_cache
            clear_cache()
        except Exception:
            pass

        # 4. 清空游戏词典（内存中的）
        try:
            from foxo.config import game_dict as _gd
            _gd.clear()
        except Exception:
            pass

        # 5. 刷新当前设置面板，让 UI 显示默认值
        self._hotkey_status_map = {}
        self._switch_tab(self._current_tab)
        self.hotkeys_changed.emit()
        self.recording_mode_changed.emit(bool(config.get('allow_screen_recording', False)))

        # 6. 提示完成（不重启）
        _show_message_box(
            self,
            QMessageBox.Information,
            tr('已恢复出厂设置'),
            tr('所有设置已恢复为默认值。'),
            QMessageBox.Ok,
            QMessageBox.Ok
        )


# ============================================================
# 无边框应用窗口选择器
# ============================================================


class _FlatWindowRowDelegate(QStyledItemDelegate):
    """暖瓷扁平化窗口列表项自绘代理：圆角卡片 + 矢量窗口徽标 + 左侧橙色指示条 + 右侧完成勾标"""

    ROW_HEIGHT = 46

    def sizeHint(self, option, index):
        return QSize(max(120, option.rect.width()), self.ROW_HEIGHT)

    def paint(self, painter: QPainter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)

        row = index.row()
        parent = self.parent()
        total = parent.count() if hasattr(parent, 'count') else 0
        is_sel = bool(option.state & QStyle.State_Selected)
        is_hov = bool(option.state & QStyle.State_MouseOver)

        if hasattr(parent, 'row_hover_progress') and hasattr(parent, 'row_select_progress'):
            h = parent.row_hover_progress(row, fallback=1.0 if is_hov else 0.0)
            s = parent.row_select_progress(row, fallback=1.0 if is_sel else 0.0)
        else:
            h = 1.0 if is_hov else 0.0
            s = 1.0 if is_sel else 0.0

        card = QRectF(option.rect).adjusted(2.0, 1.5, -2.0, -1.5)
        radius = 10.0

        # 卡片底色与选中态描边
        bg = _mix_color(tcol((243, 227, 220), 0), tcol((243, 227, 220), 235), h)
        bg = _mix_color(bg, tcol((253, 248, 245), 255), s)
        painter.setBrush(QBrush(bg))
        if s > 0.01:
            border_col = QColor('#FF9500')
            border_col.setAlpha(int(round(255 * s)))
            painter.setPen(QPen(border_col, 1.25))
        else:
            painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(card, radius, radius)

        # 左侧竖向强调胶囊
        if s > 0.01:
            ind_col = QColor('#FF9500')
            ind_col.setAlpha(int(round(255 * s)))
            ind_h = 10.0 + 12.0 * s
            ind_rect = QRectF(
                card.left() + 6.0,
                card.center().y() - ind_h / 2.0,
                3.0,
                ind_h,
            )
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(ind_col))
            painter.drawRoundedRect(ind_rect, 1.5, 1.5)

        # 前置 28x28 矢量窗口图标磁贴
        tile = QRectF(card.left() + 14.0, card.center().y() - 14.0, 28.0, 28.0)
        tile_bg = _mix_color(tcol('#EDE0D9'), tcol('#E8D8D0'), h)
        tile_bg = _mix_color(tile_bg, tcol('#FAEBDD'), s)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(tile_bg))
        painter.drawRoundedRect(tile, 8.0, 8.0)

        glyph_col = _mix_color(QColor('#57534E'), QColor('#1D1D1F'), h)
        glyph_col = _mix_color(glyph_col, QColor('#C46A00'), s)
        painter.setPen(QPen(glyph_col, 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(Qt.NoBrush)
        win_rect = tile.adjusted(6.5, 7.5, -6.5, -7.5)
        painter.drawRoundedRect(win_rect, 2.2, 2.2)
        bar_y = win_rect.top() + 3.6
        painter.drawLine(QPointF(win_rect.left() + 0.5, bar_y), QPointF(win_rect.right() - 0.5, bar_y))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(glyph_col))
        painter.drawEllipse(QPointF(win_rect.left() + 2.6, win_rect.top() + 1.8), 0.75, 0.75)
        painter.drawEllipse(QPointF(win_rect.left() + 5.0, win_rect.top() + 1.8), 0.75, 0.75)

        # 标题文字（超长标题强制右侧省略，杜绝水平滚动条）
        title = str(index.data(Qt.DisplayRole) or '')
        font = ui_font(9.8, QFont.DemiBold if s >= 0.5 else QFont.Medium)
        painter.setFont(font)
        painter.setPen(QPen(QColor('#1D1D1F')))
        text_left = tile.right() + 11.0
        text_right = card.right() - 34.0
        avail_w = max(24, int(text_right - text_left))
        fm = painter.fontMetrics()
        elided = fm.elidedText(title, Qt.ElideRight, avail_w)
        text_rect = QRectF(text_left, card.top(), float(avail_w), card.height())
        painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, elided)

        # 尾端暖橙圆形对勾徽标
        if s > 0.01:
            cx = card.right() - 20.0
            cy = card.center().y()
            chk_scale = 0.65 + 0.35 * s
            painter.save()
            painter.translate(cx, cy)
            painter.scale(chk_scale, chk_scale)
            chk_bg = QColor('#FF9500')
            chk_bg.setAlpha(int(round(255 * s)))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(chk_bg))
            painter.drawEllipse(QPointF(0.0, 0.0), 9.0, 9.0)

            chk_fg = QColor('#FFFFFF')
            chk_fg.setAlpha(int(round(255 * s)))
            painter.setPen(QPen(chk_fg, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            painter.drawLine(QPointF(-3.8, 0.2), QPointF(-1.1, 3.0))
            painter.drawLine(QPointF(-1.1, 3.0), QPointF(4.0, -2.8))
            painter.restore()

        # 非悬停/选中相邻行之间的内嵌分割细线
        if total > 0 and row < total - 1:
            next_h = parent.row_hover_progress(row + 1) if hasattr(parent, 'row_hover_progress') else 0.0
            next_s = parent.row_select_progress(row + 1) if hasattr(parent, 'row_select_progress') else 0.0
            if max(h, s, next_h, next_s) < 0.15:
                painter.setPen(QPen(tcol((234, 218, 211), 140), 1.0))
                line_y = float(option.rect.bottom()) + 0.5
                painter.drawLine(QPointF(text_left, line_y), QPointF(card.right() - 12.0, line_y))

        painter.restore()


class _FlatWindowListWidget(QListWidget):
    """平滑行级悬停/选中过渡列表（强制隐藏水平滚动条并绘制空状态提示）"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hover_row = -1
        self._row_hover_p: dict[int, float] = {}
        self._row_select_p: dict[int, float] = {}

        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setUniformItemSizes(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setSpacing(3)
        self.setMouseTracking(True)
        if self.viewport() is not None:
            self.viewport().setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setItemDelegate(_FlatWindowRowDelegate(self))
        self.setStyleSheet(
            'QListWidget { background: transparent; border: none; padding: 6px; '
            'selection-background-color: transparent; outline: 0; }'
            'QListWidget::item, QListWidget::item:hover, QListWidget::item:selected, QListWidget::item:focus '
            '{ background: transparent; border: none; }'
        )
        attach_smooth_scroll(self)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._step_row_anims)

        self.currentRowChanged.connect(self._on_current_row_changed)

    def row_hover_progress(self, row: int, fallback: float = 0.0) -> float:
        if row in self._row_hover_p:
            return self._row_hover_p[row]
        return 1.0 if row == self._hover_row else fallback

    def row_select_progress(self, row: int, fallback: float = 0.0) -> float:
        if row in self._row_select_p:
            return self._row_select_p[row]
        return 1.0 if row == self.currentRow() else fallback

    def sync_immediate(self):
        self._anim_timer.stop()
        cur = self.currentRow()
        self._row_hover_p = {r: (1.0 if r == self._hover_row else 0.0) for r in range(self.count())}
        self._row_select_p = {r: (1.0 if r == cur else 0.0) for r in range(self.count())}
        if self.viewport() is not None:
            self.viewport().update()

    def _start_or_snap(self):
        profile = current_motion_profile()
        if is_headless_or_hidden(self) or not self.isVisible() or profile.selection_ms <= 0:
            self.sync_immediate()
            return
        if not self._anim_timer.isActive():
            self._anim_timer.start()

    def _on_current_row_changed(self, _row: int):
        self._start_or_snap()

    def _step_row_anims(self):
        profile = current_motion_profile()
        hover_step = 16.0 / max(40.0, float(profile.hover_ms))
        select_step = 16.0 / max(60.0, float(profile.selection_ms))
        cur = self.currentRow()
        dirty = False
        active_rows = set(self._row_hover_p.keys()) | set(self._row_select_p.keys())
        if 0 <= self._hover_row < self.count():
            active_rows.add(self._hover_row)
        if 0 <= cur < self.count():
            active_rows.add(cur)

        for r in list(active_rows):
            if r < 0 or r >= self.count():
                self._row_hover_p.pop(r, None)
                self._row_select_p.pop(r, None)
                continue
            ht = 1.0 if r == self._hover_row else 0.0
            hc = self._row_hover_p.get(r, 0.0)
            if abs(ht - hc) <= 0.005:
                self._row_hover_p[r] = ht
                if ht == 0.0:
                    self._row_hover_p.pop(r, None)
            else:
                self._row_hover_p[r] = hc + (ht - hc) * min(1.0, hover_step * 2.2)
                dirty = True

            st = 1.0 if r == cur else 0.0
            sc = self._row_select_p.get(r, 0.0)
            if abs(st - sc) <= 0.005:
                self._row_select_p[r] = st
                if st == 0.0:
                    self._row_select_p.pop(r, None)
            else:
                self._row_select_p[r] = sc + (st - sc) * min(1.0, select_step * 2.4)
                dirty = True

        if self.viewport() is not None:
            self.viewport().update()
        if not dirty:
            self._anim_timer.stop()

    def viewportEvent(self, event):
        etype = event.type()
        if etype in (QEvent.MouseMove, QEvent.HoverMove):
            pos = event.position().toPoint() if hasattr(event, 'position') else event.pos()
            idx = self.indexAt(pos)
            new_row = idx.row() if idx.isValid() else -1
            if new_row != self._hover_row:
                self._hover_row = new_row
                self._start_or_snap()
        elif etype in (QEvent.Leave, QEvent.HoverLeave):
            if self._hover_row != -1:
                self._hover_row = -1
                self._start_or_snap()
        return super().viewportEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.count() == 0 and self.viewport() is not None:
            p = QPainter(self.viewport())
            p.setRenderHint(QPainter.Antialiasing, True)
            p.setFont(ui_font(9.6, QFont.Medium))
            p.setPen(QPen(QColor('#8A827C')))
            p.drawText(self.viewport().rect(), Qt.AlignCenter, tr('未找到匹配的窗口'))
            p.end()


class _WindowPickerDialog(QDialog):
    """Foxo 统一样式无边框圆角应用窗口选择器"""

    def __init__(self, parent=None, logo_icon=None, windows=None, refresh_callback=None):
        super().__init__(parent)
        self._drag_pos = None
        self._first_show_animated = False
        self._windows = list(windows) if windows is not None else []
        self._refresh_callback = refresh_callback
        self._cascade = CascadeEntranceController(self)

        self.search_bar = None
        self.refresh_btn = None
        self.window_list = None
        self.count_label = None
        self.btn_cancel = None
        self.btn_ok = None
        self._list_frame = None
        self._search_row_widget = None
        self._footer_widget = None

        self.setWindowTitle(tr('选择应用窗口'))
        if logo_icon is not None:
            self.setWindowIcon(logo_icon)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.setWindowModality(Qt.ApplicationModal)
        self.setFixedSize(520 + 36, 468 + 36)
        self.setFont(ui_font(10.0, QFont.Medium))

        if parent is not None and isinstance(parent, QWidget):
            try:
                anchor = parent.window() if parent.window() is not None else parent
                if parent.testAttribute(Qt.WA_DontShowOnScreen) or anchor.testAttribute(Qt.WA_DontShowOnScreen):
                    self.setAttribute(Qt.WA_DontShowOnScreen, True)
            except Exception:
                pass

        if windows is not None:
            self._build_ui(logo_icon)

    def _build_ui(self, logo_icon=None):
        frame = FoxoRoundedWindowFrame(shadow_margin=18, border_radius=20)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(frame)

        sm = frame.SHADOW_MARGIN
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(sm + 20, sm + 16, sm + 20, sm + 18)
        lay.setSpacing(12)

        header = build_foxo_title_bar(
            tr('选择应用窗口'),
            subtitle=tr('双击或选中要翻译的游戏窗口'),
            logo_icon=logo_icon,
            on_close=self.reject,
            close_tooltip=tr('关闭'),
        )
        lay.addWidget(header)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet('background: #EADAD3; border: none;')
        lay.addWidget(sep)

        # Spotlight 风格搜索行 + 刷新图标按钮
        self._search_row_widget = QWidget()
        self._search_row_widget.setStyleSheet('background: transparent;')
        s_lay = QHBoxLayout(self._search_row_widget)
        s_lay.setContentsMargins(0, 0, 0, 0)
        s_lay.setSpacing(8)

        self.search_bar = FoxoSearchBar(tr('输入关键词筛选窗口...'))
        self.search_bar.line_edit.installEventFilter(self)
        s_lay.addWidget(self.search_bar, 1)

        self.refresh_btn = IconGhostButton('refresh', tr('刷新窗口列表'))
        self.refresh_btn.setFixedSize(36, 36)
        self.refresh_btn.clicked.connect(self._on_refresh_clicked)
        s_lay.addWidget(self.refresh_btn)
        lay.addWidget(self._search_row_widget)

        # 圆角自绘列表容器
        self.window_list = _FlatWindowListWidget()
        self._list_frame = RoundedTableFrame(self.window_list, radius=14)
        self.window_list.setAutoFillBackground(False)
        if self.window_list.viewport() is not None:
            self.window_list.viewport().setAutoFillBackground(False)
            self.window_list.viewport().setStyleSheet('background: transparent;')
        self.window_list.setStyleSheet(
            'QListWidget { background: transparent; border: none; padding: 6px; '
            'selection-background-color: transparent; outline: 0; }'
            'QListWidget::item, QListWidget::item:hover, QListWidget::item:selected, QListWidget::item:focus '
            '{ background: transparent; border: none; }'
        )
        lay.addWidget(self._list_frame, 1)

        # 底部计数与操作栏
        self._footer_widget = QWidget()
        self._footer_widget.setStyleSheet('background: transparent;')
        btn_row = QHBoxLayout(self._footer_widget)
        btn_row.setContentsMargins(0, 2, 0, 0)
        btn_row.setSpacing(8)

        self.count_label = QLabel('')
        self.count_label.setFont(ui_font(8.8, QFont.Medium))
        self.count_label.setStyleSheet('color: #8A827C; background: transparent;')
        btn_row.addWidget(self.count_label)
        btn_row.addStretch(1)

        self.btn_cancel = AnimatedSecondaryButton(tr('取消'), variant='outline', radius=9)
        self.btn_cancel.setFont(ui_font(9.8, QFont.Medium))
        self.btn_cancel.setFixedHeight(36)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_ok = AnimatedPrimaryButton(tr('确定绑定'), variant='primary', radius=9)
        self.btn_ok.setFont(ui_font(10.0, QFont.Bold))
        self.btn_ok.setFixedHeight(36)
        self.btn_ok.clicked.connect(self.accept)

        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_ok)
        lay.addWidget(self._footer_widget)

        self.search_bar.textChanged.connect(self._populate)
        self.search_bar.returnPressed.connect(self._accept_if_selected)
        self.window_list.itemDoubleClicked.connect(lambda _it: self.accept())
        self.window_list.currentItemChanged.connect(self._on_current_item_changed)

        self._populate('')
        apply_theme_to_widget_tree(self)

    def _populate(self, keyword: str = '', preserve_hwnd=None):
        if self.window_list is None:
            return
        kw = (keyword or '').strip().lower()
        self.window_list.clear()
        total = len(self._windows)
        shown = 0
        target_row = 0
        for hwnd, title in self._windows:
            title_s = str(title or '')
            if not kw or kw in title_s.lower():
                item = QListWidgetItem(title_s)
                item.setData(Qt.UserRole, hwnd)
                item.setToolTip(title_s)
                self.window_list.addItem(item)
                if preserve_hwnd is not None and hwnd == preserve_hwnd:
                    target_row = shown
                shown += 1

        if shown > 0:
            self.window_list.setCurrentRow(target_row)
            self.window_list.sync_immediate()
        self._update_footer_state(shown, total, bool(kw))

    def _update_footer_state(self, shown: int, total: int, filtered: bool):
        if self.count_label is not None:
            if filtered:
                self.count_label.setText(tr('匹配 {shown} / {total} 个窗口', shown=shown, total=total))
            else:
                self.count_label.setText(tr('共 {n} 个可用窗口', n=total))
        if self.btn_ok is not None:
            self.btn_ok.setEnabled(shown > 0 and self.window_list is not None and self.window_list.currentItem() is not None)

    def _on_current_item_changed(self, current, _previous):
        if self.btn_ok is not None:
            self.btn_ok.setEnabled(current is not None)

    def _accept_if_selected(self):
        if self.window_list is not None and self.window_list.currentItem() is not None:
            self.accept()

    def _on_refresh_clicked(self):
        if not callable(self._refresh_callback):
            return
        cur_hwnd = None
        if self.window_list is not None and self.window_list.currentItem() is not None:
            cur_hwnd = self.window_list.currentItem().data(Qt.UserRole)
        fresh = self._refresh_callback() or []
        self._windows = list(fresh)
        kw = self.search_bar.text() if self.search_bar is not None else ''
        self._populate(kw, preserve_hwnd=cur_hwnd)

    def selected_window(self):
        if self.window_list is None:
            return None
        cur = self.window_list.currentItem()
        if cur is None:
            return None
        return cur.data(Qt.UserRole), cur.text()

    def eventFilter(self, obj, event):
        if (
            self.search_bar is not None
            and obj is self.search_bar.line_edit
            and event.type() == QEvent.KeyPress
            and self.window_list is not None
        ):
            key = event.key()
            count = self.window_list.count()
            if key in (Qt.Key_Down, Qt.Key_Up) and count > 0:
                cur = self.window_list.currentRow()
                if key == Qt.Key_Down:
                    nxt = 0 if cur < 0 else min(count - 1, cur + 1)
                else:
                    nxt = 0 if cur <= 0 else cur - 1
                self.window_list.setCurrentRow(nxt)
                it = self.window_list.currentItem()
                if it is not None:
                    self.window_list.scrollToItem(it, QAbstractItemView.EnsureVisible)
                event.accept()
                return True
            if key == Qt.Key_Escape:
                if self.search_bar.text():
                    self.search_bar.clear()
                else:
                    self.reject()
                event.accept()
                return True
        return super().eventFilter(obj, event)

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
            widgets = [w for w in (self._search_row_widget, self._list_frame, self._footer_widget) if w is not None]
            if widgets:
                self._cascade.animate_targets(widgets, start_opacity=0.25)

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
            self.reject()
            event.accept()
            return
        super().keyPressEvent(event)


# ============================================================
# 主窗口
# ============================================================

class _ClipboardTranslateThread(QThread):
    """后台执行剪贴板中译日翻译请求，避免阻塞 Qt 主线程"""

    finished_result = Signal(int, dict)

    def __init__(self, req_id: int, text: str, tone: str = 'polite', cancel_event=None, parent=None):
        super().__init__(parent)
        self._req_id = int(req_id)
        self._text = str(text or '')
        self._tone = str(tone or 'polite')
        self._cancel_event = cancel_event

    def run(self):
        try:
            res = translate_clipboard_text(
                self._text,
                tone=self._tone,
                cancel_event=self._cancel_event,
            )
        except Exception as exc:
            res = {
                'ok': False,
                'translated': '',
                'original': self._text,
                'source': '',
                'glossary_hits': 0,
                'borrowed_model': False,
                'error_code': 'exception',
                'error': str(exc)[:160],
            }
        self.finished_result.emit(self._req_id, res)


class SettingsWindow(QWidget):
    _precheck_ready = Signal(int, str, object, object, object)

    def __init__(self):
        super().__init__()
        self.overlay = TranslationOverlay()
        self.running = False
        self._closing = False
        self._force_quit = False
        self.timer = None
        self.worker = None
        self._retiring_workers = set()
        self._precheck_pool = None
        self._precheck_gen = 0
        self._precheck_inflight = False
        self._precheck_ready.connect(self._on_precheck_ready)
        self._last_error_toast = ('', 0.0)
        self._drag_pos = None
        self.target_hwnd = None
        self._bound_window_text = ''
        self._syncing_page_stack = False
        self.region = None
        self.region_selector = None
        self.mode = 'fullscreen'
        self._manual_page_active = False
        self._last_window_rect = None
        self._clip_req_id = 0
        self._clip_thread = None
        self._clip_cancel_event = None
        self._clip_toast = None
        self.logo_icon = load_logo_icon(256)
        self.logo_icon_tight = load_logo_icon_tight(64)
        self.setWindowIcon(self.logo_icon)
        self.initUI()
        self.init_tray()
        self._init_global_hotkeys()
        QTimer.singleShot(100, self._preload_ocr)
        self._auto_update_timer = QTimer(self)
        self._auto_update_timer.setSingleShot(True)
        self._auto_update_timer.timeout.connect(self._maybe_auto_check_update)
        self._auto_update_timer.start(3000)

    def _init_global_hotkeys(self):
        from PySide6.QtWidgets import QApplication
        self._hotkey_mgr = GlobalHotkeyManager(self)
        self._hotkey_mgr.toggle_translate.connect(self.toggle_translation)
        self._hotkey_mgr.force_refresh.connect(self.force_refresh_translation)
        self._hotkey_mgr.manual_translate.connect(self.trigger_manual_page_translation)
        self._hotkey_mgr.clipboard_translate.connect(self.trigger_clipboard_translation)
        app = QApplication.instance()
        if app is not None:
            status = self._hotkey_mgr.register_defaults(app, config.get('hotkeys') or DEFAULT_HOTKEYS)
            if hasattr(self, 'settings_panel') and self.settings_panel is not None and isinstance(status, dict):
                self.settings_panel.set_hotkey_status(status)

    def _apply_hotkeys_from_config(self):
        from PySide6.QtWidgets import QApplication
        if hasattr(self, '_hotkey_mgr') and self._hotkey_mgr is not None:
            status = self._hotkey_mgr.apply_bindings(
                config.get('hotkeys') or DEFAULT_HOTKEYS,
                app=QApplication.instance(),
            )
            if hasattr(self, 'settings_panel') and self.settings_panel is not None and isinstance(status, dict):
                self.settings_panel.set_hotkey_status(status)
        self._refresh_hotkey_hints()

    def _on_hotkey_capture_toggled(self, recording: bool):
        if not hasattr(self, '_hotkey_mgr') or self._hotkey_mgr is None:
            return
        if recording:
            self._hotkey_mgr.suspend()
        else:
            self._hotkey_mgr.resume()

    def paintEvent(self, event):
        """自定义 paintEvent：彻底清除背景，避免 Windows 下透明窗口出现残影。

        关键要点：
          1. 不调用 super().paintEvent(event)：QWidget 的默认 paintEvent 会根据
             WA_OpaquePaintEvent / WA_NoSystemBackground 做系统级合成，而这些
             属性在 Windows DWM 下不一定可靠，容易留下"复制残影"。
          2. 只用 CompositionMode_Clear 把整窗画成全透明，子控件的 paintEvent
             会紧接着在上面正常绘制。
        """
        p = QPainter(self)
        # 清屏为全透明，不保留任何旧像素
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.fillRect(self.rect(), QBrush(QColor(0, 0, 0, 0)))
        p.end()

    def _preload_ocr(self):
        if config.get('translation_mode', 'online') != 'local' and config.get('translation_source', 'ai') == 'ai':
            ai_cfg = config.get('ai') or {}
            warmup_ai_connection(ai_cfg.get('base_url', ''), ai_cfg.get('api_key', ''))
        if not config.get('ocr_warmup', True):
            return
        try:
            import threading
            def _warmup():
                try:
                    from foxo.worker import warmup_ocr_engine
                    warmup_ocr_engine()
                except Exception as e:
                    print(f'[预热] OCR 预热完成: {e}')
            threading.Thread(target=_warmup, daemon=True).start()
        except Exception:
            pass

    def initUI(self):
        self.setWindowTitle(tr('Foxo'))
        self.setWindowFlags(
            Qt.Window | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint | Qt.WindowMinimizeButtonHint
        )
        self.setWindowIcon(self.logo_icon)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)
        self.setAttribute(Qt.WA_PaintOnScreen, False)
        self._first_show_animated = False
        self._last_latency_model = ''
        self._last_ttft_ms = None
        self._main_size = (900, 636)
        self._settings_size = (900, 636)
        self._top_chrome_height = 89
        self.setMinimumSize(860, 600)
        self.resize(*self._main_size)
        self.setFont(ui_font(10.0, QFont.Medium))

        self.setStyleSheet('''
            QWidget { background: transparent; }
            QToolTip {
                background-color: #FDF8F5;
                color: #1D1D1F;
                border: 1px solid #DECBC2;
                padding: 4px 8px;
            }
            QMenu {
                background-color: #FDF8F5;
                color: #1D1D1F;
                border: 1px solid #DECBC2;
                padding: 5px;
            }
            QMenu::item {
                padding: 6px 14px;
                color: #1D1D1F;
                background: transparent;
                border-radius: 6px;
            }
            QMenu::item:selected {
                background-color: #FAEBDD;
                color: #C46A00;
            }
            QMenu::item:disabled { color: #A69D96; }
            QMenu::separator {
                height: 1px;
                background: #EADAD3;
                margin: 4px 8px;
            }
        ''')

        # ========== 核心容器：自定义绘制圆角背景 + 外阴影 ==========
        self._container = _RoundedShadowFrame()
        container = self._container
        container.setObjectName('container')

        outer_wrapper = QVBoxLayout(self)
        outer_wrapper.setContentsMargins(0, 0, 0, 0)
        outer_wrapper.setSpacing(0)
        outer_wrapper.addWidget(container)

        sm = container.SHADOW_MARGIN
        cl = QVBoxLayout(container)
        cl.setContentsMargins(sm, sm, sm, sm)
        cl.setSpacing(0)

        # ========== 顶部标题区（紧凑标题条 + 顶部主页/设置选项卡） ==========
        header_wrap = QWidget()
        header_wrap.setFixedHeight(44)
        header = QHBoxLayout(header_wrap)
        header.setContentsMargins(20, 8, 16, 2)
        header.setSpacing(8)

        logo_inner = QLabel()
        logo_inner.setPixmap(self.logo_icon_tight.pixmap(26, 26))
        logo_inner.setAlignment(Qt.AlignCenter)
        logo_inner.setStyleSheet('background: transparent;')
        header.addWidget(logo_inner)

        app_name = QLabel(tr('Foxo'))
        app_name.setFont(ui_font(13.0, QFont.Bold))
        app_name.setStyleSheet('color: #1D1D1F; letter-spacing: 0.3px;')
        header.addWidget(app_name)

        ver_badge = QLabel(f'v{__version__}')
        ver_badge.setFont(ui_font(8.4, QFont.Bold))
        ver_badge.setStyleSheet('''
            color: #C46A00;
            background: #FAEBDD;
            border: 1px solid #F0C999;
            border-radius: 6px;
            padding: 1px 7px;
        ''')
        header.addWidget(ver_badge)

        tagline = QLabel(tr('日语游戏实时原地翻译'))
        tagline.setFont(ui_font(9.2, QFont.Medium))
        tagline.setStyleSheet('color: #8A827C;')
        header.addWidget(tagline)

        header.addStretch(1)

        self._header_status_pill = QFrame()
        self._header_status_pill.setObjectName('headerStatusPill')
        self._header_status_pill.setFixedHeight(26)
        self._header_status_pill.setStyleSheet('''
            QFrame#headerStatusPill {
                background: #F9ECE6;
                border: 1px solid #EADAD3;
                border-radius: 13px;
            }
        ''')
        pill_lay = QHBoxLayout(self._header_status_pill)
        pill_lay.setContentsMargins(10, 0, 10, 0)
        pill_lay.setSpacing(6)
        self._header_status_dot = PulseStatusDot()
        pill_lay.addWidget(self._header_status_dot)
        self._header_status_lbl = QLabel(tr('已停止'))
        self._header_status_lbl.setFont(ui_font(8.8, QFont.Medium))
        self._header_status_lbl.setStyleSheet('color: #57534E; background: transparent;')
        pill_lay.addWidget(self._header_status_lbl)
        header.addWidget(self._header_status_pill)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(2)
        min_btn = IconGhostButton('minimize', tr('最小化'))
        min_btn.clicked.connect(self.minimize_window)
        close_btn = IconGhostButton('close', tr('关闭窗口到托盘'))
        close_btn.clicked.connect(self.minimize_to_tray)
        self._min_btn = min_btn
        self._close_btn = close_btn
        btn_row.addWidget(min_btn)
        btn_row.addWidget(close_btn)
        header.addLayout(btn_row)
        cl.addWidget(header_wrap)

        nav_wrap = QWidget()
        nav_wrap.setFixedHeight(44)
        nav_lay = QHBoxLayout(nav_wrap)
        nav_lay.setContentsMargins(14, 0, 18, 0)
        nav_lay.setSpacing(0)

        self._top_tabs = RinoTopTabBar([('home', tr('主页')), ('settings', tr('设置'))], current_key='home')
        self._top_tabs.changed.connect(self._switch_main_page)

        lang_bar = QFrame()
        lang_bar.setObjectName('langBar')
        lang_bar.setFixedHeight(28)
        lang_bar.setStyleSheet('''
            QFrame#langBar {
                background: #F9ECE6;
                border: 1px solid #EADAD3;
                border-radius: 9px;
            }
        ''')
        lang_row = QHBoxLayout(lang_bar)
        lang_row.setContentsMargins(10, 0, 10, 0)
        lang_row.setSpacing(6)
        lbl_ja = QLabel(tr('日语 JA'))
        lbl_ja.setFont(ui_font(9.0, QFont.Bold))
        lbl_ja.setStyleSheet('color: #1D1D1F; background: transparent;')
        arrow = QLabel('→')
        arrow.setFont(ui_font(10.0, QFont.Bold))
        arrow.setStyleSheet('color: #C46A00; background: transparent;')
        lbl_zh = QLabel(tr('简体中文 ZH'))
        lbl_zh.setFont(ui_font(9.0, QFont.Bold))
        lbl_zh.setStyleSheet('color: #1D1D1F; background: transparent;')
        lang_row.addWidget(lbl_ja)
        lang_row.addWidget(arrow)
        lang_row.addWidget(lbl_zh)
        self._top_tabs.right_layout.addWidget(lang_bar)

        self._game_pack_btn = GamePackDropdownButton(self)
        self._game_pack_btn.pack_selected.connect(self._on_top_game_pack_selected)
        self._game_pack_btn.create_requested.connect(self._on_create_custom_game_requested)
        self._top_tabs.right_layout.addWidget(self._game_pack_btn)

        nav_lay.addWidget(self._top_tabs)
        cl.addWidget(nav_wrap)

        top_sep = QFrame()
        top_sep.setFixedHeight(1)
        top_sep.setStyleSheet('background: #EADAD3; border: none;')
        cl.addWidget(top_sep)

        # ========== 页面栈：主页双栏工作台 / 内嵌设置面板 ==========
        self._page_stack = QStackedWidget()
        self._home_cascade = CascadeEntranceController(self)
        cl.addWidget(self._page_stack, 1)

        # ---- 页面 0：主页（双栏工作台） ----
        self._home_page = QWidget()
        home_row = QHBoxLayout(self._home_page)
        home_row.setContentsMargins(20, 14, 20, 16)
        home_row.setSpacing(18)

        # 左栏：模式卡片组 + 固定上下文操作栏 + 主 CTA 行
        self._home_left = QWidget()
        home_left_lay = QVBoxLayout(self._home_left)
        home_left_lay.setContentsMargins(0, 0, 0, 0)
        home_left_lay.setSpacing(10)

        left_hdr = QHBoxLayout()
        left_hdr.setSpacing(6)
        sub = QLabel(tr('选择翻译模式'))
        sub.setFont(ui_font(10.8, QFont.Bold))
        sub.setStyleSheet('color: #1D1D1F;')
        left_hdr.addWidget(sub)
        sub_hint = QLabel(tr('支持全屏 / 窗口 / 选区'))
        sub_hint.setFont(ui_font(9.2, QFont.Medium))
        sub_hint.setStyleSheet('color: #8A827C;')
        left_hdr.addWidget(sub_hint)
        left_hdr.addStretch(1)
        home_left_lay.addLayout(left_hdr)

        self.card_fullscreen = AnimatedModeCard('fullscreen', tr('全屏翻译'), tr('翻译整个屏幕内容'), layout_style='horizontal')
        self.card_window = AnimatedModeCard('window', tr('应用窗口翻译'), tr('翻译指定窗口内容'), layout_style='horizontal')
        self.card_region = AnimatedModeCard('region', tr('选取翻译'), tr('框选区域进行翻译'), layout_style='horizontal')

        self.card_fullscreen.clicked.connect(self._on_mode_selected)
        self.card_window.clicked.connect(self._on_mode_selected)
        self.card_region.clicked.connect(self._on_mode_selected)

        home_left_lay.addWidget(self.card_fullscreen)
        home_left_lay.addWidget(self.card_window)
        home_left_lay.addWidget(self.card_region)

        # 模式上下文栏（固定 44px 高度，三种模式均有内容，防止纵坐标跳变）
        self._action_bar_wrap = QFrame()
        self._action_bar_wrap.setObjectName('actionBar')
        self._action_bar_wrap.setFixedHeight(44)
        self._action_bar_wrap.setStyleSheet('''
            QFrame#actionBar {
                background: #F9ECE6;
                border: 1px solid #EADAD3;
                border-radius: 10px;
            }
        ''')
        action_bar = QHBoxLayout(self._action_bar_wrap)
        action_bar.setContentsMargins(12, 0, 10, 0)
        action_bar.setSpacing(8)

        self._fs_mode_hint = QLabel(tr('自动全屏捕获当前主屏幕，适合全屏或无边框游戏'))
        self._fs_mode_hint.setFont(ui_font(9.2, QFont.Medium))
        self._fs_mode_hint.setStyleSheet('color: #57534E; background: transparent;')
        self._fs_mode_hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        action_bar.addWidget(self._fs_mode_hint, 1)

        self._win_target_lbl = QLabel(tr('未绑定目标窗口，请点击右侧按钮选择'))
        self._win_target_lbl.setFont(ui_font(9.2, QFont.Medium))
        self._win_target_lbl.setStyleSheet('color: #57534E; background: transparent;')
        self._win_target_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._win_target_lbl.hide()
        action_bar.addWidget(self._win_target_lbl, 1)

        self.sentence_cb = AnimatedToggleSwitch(checked=config.get('sentence_mode', False))
        self.sentence_cb.setFixedSize(36, 20)
        self.sentence_cb.toggled.connect(lambda v: (
            config.__setitem__('sentence_mode', v),
            save_config(config),
        ))
        action_bar.addWidget(self.sentence_cb)

        self.sentence_lbl = QLabel(tr('一句话模式'))
        self.sentence_lbl.setFont(ui_font(9.6, QFont.Medium))
        self.sentence_lbl.setStyleSheet('color: #1D1D1F; background: transparent;')
        action_bar.addWidget(self.sentence_lbl)

        self.sentence_hint = QLabel(tr('框内所有文本合并为一句翻译'))
        self.sentence_hint.setFont(ui_font(9.0, QFont.Medium))
        self.sentence_hint.setStyleSheet('color: #8A827C; background: transparent;')
        self.sentence_hint.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        action_bar.addWidget(self.sentence_hint, 1)

        self._reselect_slot = QWidget()
        slot_lay = QHBoxLayout(self._reselect_slot)
        slot_lay.setContentsMargins(0, 0, 0, 0)
        slot_lay.setSpacing(0)

        self.btn_reselect_region = AnimatedSecondaryButton(tr('重新选框'), variant='outline', radius=8)
        self.btn_reselect_region.setFont(ui_font(9.0, QFont.Bold))
        self.btn_reselect_region.setFixedHeight(30)
        self.btn_reselect_region.clicked.connect(self.pick_region)
        slot_lay.addWidget(self.btn_reselect_region)

        self.btn_reselect_window = AnimatedSecondaryButton(tr('重新选择窗口'), variant='outline', radius=8)
        self.btn_reselect_window.setFont(ui_font(9.0, QFont.Bold))
        self.btn_reselect_window.setFixedHeight(30)
        self.btn_reselect_window.clicked.connect(self.pick_window)
        self.btn_reselect_window.hide()
        slot_lay.addWidget(self.btn_reselect_window)

        action_bar.addWidget(self._reselect_slot, 0)
        home_left_lay.addWidget(self._action_bar_wrap)
        home_left_lay.addStretch(1)

        cta_row = QHBoxLayout()
        cta_row.setContentsMargins(0, 0, 0, 0)
        cta_row.setSpacing(10)

        self.btn_toggle = AnimatedPrimaryButton(tr('开始翻译'), variant='primary', radius=11)
        self.btn_toggle.setFont(ui_font(11.5, QFont.Bold))
        self.btn_toggle.setFixedHeight(46)
        self.btn_toggle.clicked.connect(self.toggle_translation)
        cta_row.addWidget(self.btn_toggle, 3)

        self.btn_manual_once = AnimatedSecondaryButton(tr('单页翻译'), variant='outline', radius=11)
        self.btn_manual_once.setFont(ui_font(10.0, QFont.Bold))
        self.btn_manual_once.setFixedHeight(46)
        self.btn_manual_once.setMinimumWidth(124)
        self.btn_manual_once.clicked.connect(self.trigger_manual_page_translation)
        cta_row.addWidget(self.btn_manual_once, 1)

        home_left_lay.addLayout(cta_row)
        self._on_mode_selected('fullscreen', animate=False)

        # 右栏：翻译模式卡 + 运行状态与延迟卡 + 全局快捷键卡
        self._home_right = QWidget()
        self._home_right.setMinimumWidth(316)
        home_right_lay = QVBoxLayout(self._home_right)
        home_right_lay.setContentsMargins(0, 0, 0, 0)
        home_right_lay.setSpacing(12)

        mode_card = QFrame()
        mode_card.setObjectName('homeCard')
        mode_card.setStyleSheet('''
            QFrame#homeCard {
                background: #F9ECE6;
                border: 1px solid #EADAD3;
                border-radius: 12px;
            }
        ''')
        self._mode_card_box = mode_card
        mc_lay = QVBoxLayout(mode_card)
        mc_lay.setContentsMargins(14, 12, 14, 12)
        mc_lay.setSpacing(8)

        mc_top = QHBoxLayout()
        mc_top.setSpacing(8)
        mc_title = QLabel(tr('翻译模式'))
        mc_title.setFont(ui_font(10.2, QFont.Bold))
        mc_title.setStyleSheet('color: #1D1D1F; background: transparent;')
        mc_top.addWidget(mc_title)
        mc_top.addStretch(1)

        self._translation_mode = config.get('translation_mode', 'online')
        if self._translation_mode not in ('online', 'local'):
            self._translation_mode = 'online'
        self.trans_mode_seg = AnimatedSegmentedControl(
            [('online', tr('网络翻译')), ('local', tr('本地翻译'))],
            current_key=self._translation_mode,
            height=30,
            font_size=8.8,
            radius=8.5,
        )
        self.trans_mode_seg.setFixedWidth(164)
        self.trans_mode_seg.changed.connect(self._on_translation_mode_changed)
        mc_top.addWidget(self.trans_mode_seg, 0, Qt.AlignVCenter)
        mc_lay.addLayout(mc_top)

        self._trans_mode_desc_lbl = QLabel('')
        self._trans_mode_desc_lbl.setWordWrap(True)
        self._trans_mode_desc_lbl.setFont(ui_font(9.0, QFont.Medium))
        self._trans_mode_desc_lbl.setStyleSheet('color: #57534E; background: transparent;')
        mc_lay.addWidget(self._trans_mode_desc_lbl)

        self._trans_mode_tooltip = FoxoTooltipPopup(
            title=tr('翻译模式说明'),
            items=[
                (
                    'online',
                    tr('网络翻译'),
                    tr('优先命中游戏词库包、通用术语词典与本地缓存；未命中条目自动调用已配置的在线翻译 API，并将新译文写入本地缓存。'),
                ),
                (
                    'local',
                    tr('本地翻译'),
                    tr('不调用任何网络 API，完全离线且零费用；仅使用游戏词库包、通用术语词典与本地缓存进行即时匹配，未命中条目保持原文不覆盖。'),
                ),
            ],
            active_key=self._translation_mode,
            active_badge_text=tr('当前使用'),
        )
        attach_hover_tooltip(self.trans_mode_seg, self._trans_mode_tooltip, delay_ms=150)
        home_right_lay.addWidget(mode_card)

        status_frame = QFrame()
        status_frame.setObjectName('statusBar')
        status_frame.setStyleSheet('''
            QFrame#statusBar {
                background: #F9ECE6;
                border-radius: 12px;
                border: 1px solid #EADAD3;
            }
        ''')
        self._status_card_box = status_frame
        sf_vbox = QVBoxLayout(status_frame)
        sf_vbox.setContentsMargins(14, 11, 14, 11)
        sf_vbox.setSpacing(8)

        sf_lay = QHBoxLayout()
        sf_lay.setContentsMargins(0, 0, 0, 0)
        sf_lay.setSpacing(7)

        self.status_dot = PulseStatusDot()
        sf_lay.addWidget(self.status_dot)

        self.status_label = QLabel(tr('已停止'))
        self.status_label.setFont(ui_font(9.6, QFont.Medium))
        self.status_label.setStyleSheet('color: #1D1D1F; background: transparent;')
        self.status_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        sf_lay.addWidget(self.status_label, 1)

        self.sf_hint = QLabel('')
        self.sf_hint.setFont(ui_font(8.6, QFont.Medium))
        self.sf_hint.setStyleSheet('color: #8A827C; background: transparent;')
        self.sf_hint.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        sf_lay.addWidget(self.sf_hint, 0)
        sf_vbox.addLayout(sf_lay)

        sf_sep = QFrame()
        sf_sep.setFixedHeight(1)
        sf_sep.setStyleSheet('background: #EADAD3; border: none;')
        sf_vbox.addWidget(sf_sep)

        sf_model_lay = QHBoxLayout()
        sf_model_lay.setContentsMargins(0, 0, 0, 0)
        sf_model_lay.setSpacing(8)

        self.model_info_label = QLabel('')
        self.model_info_label.setFont(ui_font(9.2, QFont.Medium))
        self.model_info_label.setStyleSheet('color: #57534E; background: transparent;')
        self.model_info_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        sf_model_lay.addWidget(self.model_info_label, 1)

        self.ttft_label = QLabel(tr('首字延迟 --'))
        self.ttft_label.setFont(ui_font(9.2, QFont.Bold))
        self.ttft_label.setStyleSheet('color: #8A827C; background: transparent;')
        self.ttft_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        sf_model_lay.addWidget(self.ttft_label, 0)
        sf_vbox.addLayout(sf_model_lay)
        home_right_lay.addWidget(status_frame)

        hotkey_card = QFrame()
        hotkey_card.setObjectName('hotkeyCard')
        hotkey_card.setStyleSheet('''
            QFrame#hotkeyCard {
                background: #F9ECE6;
                border: 1px solid #EADAD3;
                border-radius: 12px;
            }
        ''')
        self._hotkey_card_box = hotkey_card
        hk_vbox = QVBoxLayout(hotkey_card)
        hk_vbox.setContentsMargins(14, 10, 14, 10)
        hk_vbox.setSpacing(6)

        hk_hdr = QHBoxLayout()
        hk_hdr.setSpacing(6)
        hk_title = QLabel(tr('全局快捷键'))
        hk_title.setFont(ui_font(10.2, QFont.Bold))
        hk_title.setStyleSheet('color: #1D1D1F; background: transparent;')
        hk_hdr.addWidget(hk_title)
        hk_hdr.addStretch(1)

        if not is_process_elevated():
            self._hk_admin_btn = AnimatedSecondaryButton(tr('管理员重启'), variant='ghost', radius=7)
            self._hk_admin_btn.setFont(ui_font(8.6, QFont.Medium))
            self._hk_admin_btn.setFixedHeight(30)
            self._hk_admin_btn.setToolTip(tr(
                '若游戏以管理员权限运行，请点击此处以管理员身份重启 Foxo，否则游戏前台快捷键会被系统拦截'
            ))
            self._hk_admin_btn.clicked.connect(self._relaunch_as_admin)
            hk_hdr.addWidget(self._hk_admin_btn)

        self._hk_custom_btn = AnimatedSecondaryButton(tr('自定义'), variant='ghost', radius=7)
        self._hk_custom_btn.setFont(ui_font(8.8, QFont.Medium))
        self._hk_custom_btn.setFixedHeight(30)
        self._hk_custom_btn.clicked.connect(self._open_hotkeys_settings)
        hk_hdr.addWidget(self._hk_custom_btn)
        hk_vbox.addLayout(hk_hdr)

        hk_sep = QFrame()
        hk_sep.setFixedHeight(1)
        hk_sep.setStyleSheet('background: #EADAD3; border: none;')
        hk_vbox.addWidget(hk_sep)

        self._home_hotkey_badges = {}
        for act_key, act_label in (
            ('toggle_translate', tr('开始 / 停止自动翻译')),
            ('manual_translate', tr('单页翻译 / 收起译文')),
            ('force_refresh', tr('强制刷新画面')),
            ('clipboard_translate', tr('剪贴板翻译（中 -> 日）')),
        ):
            r = QHBoxLayout()
            r.setContentsMargins(0, 0, 0, 0)
            r.setSpacing(8)
            badge = QLabel('--')
            badge.setFont(mono_font(8.6, QFont.Bold))
            badge.setAlignment(Qt.AlignCenter)
            badge.setMinimumWidth(52)
            badge.setStyleSheet('''
                color: #C46A00;
                background: #FAEBDD;
                border: 1px solid #F0C999;
                border-radius: 6px;
                padding: 2px 8px;
            ''')
            desc = QLabel(act_label)
            desc.setFont(ui_font(9.2, QFont.Medium))
            desc.setStyleSheet('color: #57534E; background: transparent;')
            r.addWidget(badge, 0)
            r.addWidget(desc, 1)
            hk_vbox.addLayout(r)
            self._home_hotkey_badges[act_key] = badge

        home_right_lay.addWidget(hotkey_card)
        home_right_lay.addStretch(1)

        home_row.addWidget(self._home_left, 56)
        home_row.addWidget(self._home_right, 44)

        # ---- 页面 1：设置面板（内嵌于 QStackedWidget） ----
        self.settings_panel = SettingsPanel(
            self._page_stack,
            on_back=self._hide_settings,
            logo_icon=self.logo_icon_tight,
            embedded=True,
        )
        self.settings_panel.ai_latency.connect(self.on_ai_latency)
        self.settings_panel.update_install_requested.connect(self._on_apply_update_and_quit)
        self.settings_panel.update_available_noticed.connect(self._on_background_update_noticed)
        self.settings_panel.hotkeys_changed.connect(self._apply_hotkeys_from_config)
        self.settings_panel.hotkey_capture_toggled.connect(self._on_hotkey_capture_toggled)
        self.settings_panel.relaunch_admin_requested.connect(self._relaunch_as_admin)
        self.settings_panel.packs_changed.connect(self._refresh_game_pack_selector)
        self.settings_panel.recording_mode_changed.connect(self._on_recording_mode_changed)
        self.settings_panel.installEventFilter(self)

        self._page_stack.addWidget(self._home_page)
        self._page_stack.addWidget(self.settings_panel)
        self._page_stack.setCurrentWidget(self._home_page)

        self._refresh_game_pack_selector()
        self._update_trans_mode_desc()
        self._refresh_model_latency_bar()
        self._refresh_hotkey_hints()
        apply_theme_to_widget_tree(self)

    def _panel_rect_for_size(self, w, h):
        sm = _RoundedShadowFrame.SHADOW_MARGIN
        if hasattr(self, '_page_stack') and self._page_stack is not None:
            sr = self._page_stack.rect()
            if sr.width() > 100 and sr.height() > 100:
                return sr
        top_reserved = getattr(self, '_top_chrome_height', 87)
        return QRect(0, 0, max(100, w - 2 * sm), max(100, h - 2 * sm - top_reserved))

    def eventFilter(self, obj, event):
        if (
            obj is getattr(self, 'settings_panel', None)
            and event.type() in (QEvent.Show, QEvent.ShowToParent)
            and not getattr(self, '_syncing_page_stack', False)
        ):
            self._syncing_page_stack = True
            try:
                if hasattr(self, '_page_stack') and self._page_stack is not None:
                    if self._page_stack.currentWidget() is not self.settings_panel:
                        self._page_stack.setCurrentWidget(self.settings_panel)
                if hasattr(self, '_top_tabs') and self._top_tabs is not None:
                    if self._top_tabs.current_key() != 'settings':
                        self._top_tabs.set_current('settings', animate=False)
                if self.settings_panel._nav_indicator is not None:
                    self.settings_panel._nav_indicator.sync_immediate()
            finally:
                self._syncing_page_stack = False
        return super().eventFilter(obj, event)

    def _switch_main_page(self, page_key: str):
        if page_key == 'settings':
            self._show_settings()
        else:
            self._hide_settings()

    def _refresh_game_pack_selector(self):
        if not hasattr(self, '_game_pack_btn') or self._game_pack_btn is None:
            return
        from foxo.game_pack import pack_manager
        packs = pack_manager.list_packs()
        active_id = config.get('active_game_pack', 'azur_promilia')
        self._game_pack_btn.set_packs(packs, active_id)

    def _on_top_game_pack_selected(self, pack_id: str):
        config['active_game_pack'] = pack_id or 'none'
        save_config(config)
        self._refresh_game_pack_selector()
        if hasattr(self, 'settings_panel') and self.settings_panel is not None:
            self.settings_panel.refresh_packs_view()
            self.settings_panel._activate_game_pack_cache_refresh()

    def _on_create_custom_game_requested(self):
        ret = _show_message_box(
            self,
            QMessageBox.Information,
            tr('创建专属游戏词库'),
            tr(
                '即将进入「设置 -> 词库包」页面创建专属游戏词库包。\n\n'
                '在页面内可使用阿里云百炼（Qwen）或 DeepSeek 联网自动制作（会消耗一定量 Token 与联网搜索费用），'
                '也可复制提示词交由 AI 编程工具调用内置 Skill 制作。'
            ),
            QMessageBox.Ok | QMessageBox.Cancel,
            QMessageBox.Ok,
        )
        if ret == QMessageBox.Ok:
            self._open_packs_settings(focus_creator=True)

    def _open_packs_settings(self, focus_creator: bool = False):
        self._show_settings()
        if hasattr(self, 'settings_panel') and self.settings_panel is not None:
            if focus_creator:
                self.settings_panel.focus_pack_creator()
            else:
                self.settings_panel._switch_tab('packs')

    def _open_hotkeys_settings(self):
        self._show_settings()
        if hasattr(self, 'settings_panel') and self.settings_panel is not None:
            self.settings_panel._switch_tab('hotkeys')

    def showEvent(self, event):
        super().showEvent(event)
        if not self._first_show_animated:
            self._first_show_animated = True
            animate_window_open(self, rise_px=12)
            if hasattr(self, '_home_cascade') and self._home_cascade is not None:
                self._home_cascade.animate_targets(
                    [
                        getattr(self, 'card_fullscreen', None),
                        getattr(self, 'card_window', None),
                        getattr(self, 'card_region', None),
                        getattr(self, '_action_bar_wrap', None),
                        getattr(self, '_mode_card_box', None),
                        getattr(self, '_status_card_box', None),
                        getattr(self, '_hotkey_card_box', None),
                    ],
                    start_opacity=0.25,
                )

    def _show_settings(self):
        self._stop_anim()
        if hasattr(self, '_home_cascade') and self._home_cascade is not None:
            self._home_cascade.cancel()
        if hasattr(self, '_trans_mode_tooltip') and self._trans_mode_tooltip is not None:
            self._trans_mode_tooltip.hide_popup()
        self._syncing_page_stack = True
        try:
            if hasattr(self, '_top_tabs') and self._top_tabs is not None:
                if self._top_tabs.current_key() != 'settings':
                    self._top_tabs.set_current('settings', animate=True)
            if hasattr(self, '_page_stack') and self._page_stack is not None:
                animate_stack_page_transition(
                    self._page_stack,
                    self.settings_panel,
                    direction=1,
                    slide_px=28,
                    bottom_radius=self._container.BORDER_RADIUS,
                )
        finally:
            self._syncing_page_stack = False
        if self.settings_panel._nav_indicator is not None:
            self.settings_panel._nav_indicator.sync_immediate()
        self.settings_panel.setFocus()

    def _hide_settings(self):
        self._stop_anim()
        if hasattr(self, '_home_cascade') and self._home_cascade is not None:
            self._home_cascade.cancel()
        if hasattr(self, 'settings_panel') and self.settings_panel is not None:
            self.settings_panel.cancel_hotkey_recording()
        self._syncing_page_stack = True
        try:
            if hasattr(self, '_top_tabs') and self._top_tabs is not None:
                if self._top_tabs.current_key() != 'home':
                    self._top_tabs.set_current('home', animate=True)
            if hasattr(self, '_page_stack') and self._page_stack is not None:
                animate_stack_page_transition(
                    self._page_stack,
                    self._home_page,
                    direction=-1,
                    slide_px=28,
                    bottom_radius=self._container.BORDER_RADIUS,
                )
        finally:
            self._syncing_page_stack = False

        mode_key = config.get('translation_mode', 'online')
        if mode_key not in ('online', 'local'):
            mode_key = 'online'
        self._translation_mode = mode_key
        if hasattr(self, 'trans_mode_seg') and self.trans_mode_seg is not None:
            if self.trans_mode_seg.current_key() != mode_key:
                self.trans_mode_seg.set_current(mode_key, animate=False)
        if hasattr(self, '_trans_mode_tooltip') and self._trans_mode_tooltip is not None:
            self._trans_mode_tooltip.set_active_key(mode_key)
        self._update_trans_mode_desc()
        self._refresh_hotkey_hints()
        self._refresh_model_latency_bar()

    def _update_trans_mode_desc(self):
        if not hasattr(self, '_trans_mode_desc_lbl') or self._trans_mode_desc_lbl is None:
            return
        if getattr(self, '_translation_mode', 'online') == 'local':
            self._trans_mode_desc_lbl.setText(
                tr('完全离线且零费用：仅匹配游戏词库包、通用术语与本地缓存，未命中条目保持原文。')
            )
        else:
            self._trans_mode_desc_lbl.setText(
                tr('优先命中本地词库与缓存；未命中条目自动调用已配置的在线翻译源。')
            )

    def set_translation_mode(self, mode_key, animate=True):
        if mode_key not in ('online', 'local'):
            mode_key = 'online'
        self._translation_mode = mode_key
        if hasattr(self, 'trans_mode_seg') and self.trans_mode_seg is not None:
            if self.trans_mode_seg.current_key() != mode_key:
                self.trans_mode_seg.set_current(mode_key, animate=animate)
        config['translation_mode'] = mode_key
        save_config(config)
        if hasattr(self, '_trans_mode_tooltip') and self._trans_mode_tooltip is not None:
            self._trans_mode_tooltip.set_active_key(mode_key)
        self._update_trans_mode_desc()
        self._refresh_model_latency_bar()
        reset_dedup_state()
        if self.running:
            self.force_refresh_translation()

    def _on_translation_mode_changed(self, mode_key):
        self.set_translation_mode(mode_key, animate=True)

    @staticmethod
    def _hotkey_raw(action: str) -> str:
        hk = (config.get('hotkeys') or {}).get(action, DEFAULT_HOTKEYS.get(action, ''))
        return hk.strip() if isinstance(hk, str) else ''

    def _hotkey_display(self, action: str) -> str:
        raw = self._hotkey_raw(action)
        return raw if raw else tr('未设置')

    def _refresh_hotkey_hints(self):
        k_toggle = self._hotkey_display('toggle_translate')
        k_refresh = self._hotkey_display('force_refresh')
        k_manual = self._hotkey_display('manual_translate')
        k_clipboard = self._hotkey_display('clipboard_translate')
        badges = getattr(self, '_home_hotkey_badges', None)
        if isinstance(badges, dict):
            mapping = {
                'toggle_translate': k_toggle,
                'manual_translate': k_manual,
                'force_refresh': k_refresh,
                'clipboard_translate': k_clipboard,
            }
            for act_key, lbl_widget in badges.items():
                lbl_widget.setText(mapping.get(act_key, tr('未设置')))
        if hasattr(self, 'sf_hint') and self.sf_hint is not None:
            self.sf_hint.setText(tr('{toggle} 自动 · {refresh} 刷新 · {manual} 单页', toggle=k_toggle, refresh=k_refresh, manual=k_manual))
            self.sf_hint.setToolTip(tr(
                '开始/停止自动翻译：{toggle}\n按键翻译（关闭自动时激活）：{manual}\n强制刷新：{refresh}\n剪贴板翻译：{clipboard}',
                toggle=k_toggle,
                manual=k_manual,
                refresh=k_refresh,
                clipboard=k_clipboard,
            ))
        self._sync_tray_menu_state()

    def _stop_anim(self):
        """停止当前动画并清理"""
        if hasattr(self, '_setting_anim') and self._setting_anim is not None:
            try:
                self._setting_anim.stop()
            except Exception:
                pass
            try:
                self._setting_anim.finished.disconnect()
            except (TypeError, RuntimeError):
                pass
            self._setting_anim = None

    def _on_mode_selected(self, mode_key, animate=True):
        prev_mode = getattr(self, 'mode', None)
        self.mode = mode_key
        self.card_fullscreen.set_selected(mode_key == 'fullscreen', animate=animate)
        self.card_window.set_selected(mode_key == 'window', animate=animate)
        self.card_region.set_selected(mode_key == 'region', animate=animate)

        if mode_key == 'region':
            self._fs_mode_hint.hide()
            self._win_target_lbl.hide()
            self.btn_reselect_window.hide()
            self.btn_reselect_region.show()
            self.sentence_cb.show()
            self.sentence_lbl.show()
            self.sentence_hint.show()
            if animate and self.isVisible() and prev_mode != 'region':
                for w in (self.btn_reselect_region, self.sentence_cb, self.sentence_lbl, self.sentence_hint):
                    animate_widget_fade_in(w, 170)
        elif mode_key == 'window':
            self._fs_mode_hint.hide()
            self.btn_reselect_region.hide()
            self.sentence_cb.hide()
            self.sentence_lbl.hide()
            self.sentence_hint.hide()
            if getattr(self, 'target_hwnd', None) and getattr(self, '_bound_window_text', ''):
                self._win_target_lbl.setText(self._bound_window_text)
            elif getattr(self, 'target_hwnd', None):
                self._win_target_lbl.setText(tr('已绑定目标窗口'))
            else:
                self._win_target_lbl.setText(tr('未绑定目标窗口，请点击右侧按钮选择'))
            self._win_target_lbl.show()
            self.btn_reselect_window.show()
            if animate and self.isVisible() and prev_mode != 'window':
                animate_widget_fade_in(self._win_target_lbl, 170)
                animate_widget_fade_in(self.btn_reselect_window, 170)
        else:
            self._win_target_lbl.hide()
            self.btn_reselect_region.hide()
            self.btn_reselect_window.hide()
            self.sentence_cb.hide()
            self.sentence_lbl.hide()
            self.sentence_hint.hide()
            self._fs_mode_hint.show()
            if animate and self.isVisible() and prev_mode != 'fullscreen':
                animate_widget_fade_in(self._fs_mode_hint, 170)
        # 选取翻译：未选过时立即弹出；已选过时再次点卡片也允许重选
        if mode_key == 'region':
            if not self.region:
                self.pick_region()
        # 应用窗口翻译：未选过时立即弹出
        elif mode_key == 'window' and not self.target_hwnd:
            self.pick_window()

    def pick_region(self):
        self.hide()
        self.region_selector = RegionSelector()
        self.region_selector.region_selected.connect(self.on_region_selected)
        self.region_selector.show()

    def on_region_selected(self, x, y, w, h):
        self.region = (x, y, w, h)
        self.show()
        self.activateWindow()
        self.raise_()
        self.status_label.setText(tr('已选区域: {w}×{h}  点击「开始翻译」', w=w, h=h))

    def pick_window(self):
        windows = enum_visible_windows()
        if not windows:
            _show_message_box(self, QMessageBox.Information, tr('提示'), tr('未找到可用窗口'))
            return

        dlg = _WindowPickerDialog(
            parent=None,
            logo_icon=self.logo_icon_tight,
            windows=windows,
            refresh_callback=enum_visible_windows,
        )
        if self.testAttribute(Qt.WA_DontShowOnScreen):
            dlg.setAttribute(Qt.WA_DontShowOnScreen, True)

        _center_dialog_on_parent(dlg, self)
        if dlg.exec() == QDialog.Accepted:
            sel = dlg.selected_window()
            if sel is not None:
                hwnd, title = sel
                self.target_hwnd = hwnd
                self._bound_window_text = tr('已绑定：{title}', title=title)
                if hasattr(self, '_win_target_lbl') and self._win_target_lbl is not None:
                    self._win_target_lbl.setText(self._bound_window_text)
                self.status_label.setText(tr('已绑定: {title}', title=title))
                if (
                    not is_process_elevated()
                    and is_window_process_elevated(hwnd)
                    and not self.testAttribute(Qt.WA_DontShowOnScreen)
                ):
                    ans = _show_message_box(
                        self,
                        QMessageBox.Warning,
                        tr('需要管理员权限'),
                        tr(
                            '检测到「{title}」正以管理员权限运行。\n\n'
                            'Windows 系统会拦截普通权限程序在高权限游戏前台时的全局快捷键（如单页翻译）。'
                            '是否立即以管理员身份重启 Foxo？',
                            title=title,
                        ),
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.Yes,
                    )
                    if ans == QMessageBox.Yes:
                        self._relaunch_as_admin()

    def _is_in_drag_area(self, pos):
        """判断点击位置是否在可拖动区域（标题栏、顶部导航空白处及非交互背景区域）"""
        return is_window_drag_target(self, pos)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._is_in_drag_area(event.position().toPoint()):
            anim = getattr(self, '_win_motion_anim', None)
            if anim is not None:
                try:
                    anim.stop()
                except Exception:
                    pass
                self._win_motion_anim = None
                self.setWindowOpacity(1.0)
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton and self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'settings_panel') and self.settings_panel is not None:
            if self.settings_panel.isVisible() and self.settings_panel._nav_indicator is not None:
                self.settings_panel._nav_indicator.sync_immediate()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            if self.settings_panel.isVisible():
                self._hide_settings()
            elif self.running:
                self.stop_translation()
            elif getattr(self, '_manual_page_active', False):
                self.trigger_manual_page_translation()
        super().keyPressEvent(event)

    def init_tray(self):
        self.tray = QSystemTrayIcon(self.logo_icon, self)
        self.tray.setToolTip(tr('Foxo - 实时游戏原地翻译'))
        menu = FoxoTrayMenu(
            logo_icon=self.logo_icon_tight,
            on_header_click=self.restore_from_tray,
        )
        self._tray_act_show = menu.add_item(
            'window', tr('显示主窗口'), self.toggle_main_window_visibility, tone='normal',
        )
        self._tray_act_toggle = menu.add_item(
            'play', tr('开始翻译'), self.toggle_translation,
            shortcut=self._hotkey_raw('toggle_translate'), tone='accent',
        )
        self._tray_act_manual = menu.add_item(
            'hotkey', tr('按键翻译本页'), self.trigger_manual_page_translation,
            shortcut=self._hotkey_raw('manual_translate'), tone='normal',
        )
        self._tray_act_refresh = menu.add_item(
            'refresh', tr('强制刷新画面'), self.force_refresh_translation,
            shortcut=self._hotkey_raw('force_refresh'), tone='normal',
        )
        self._tray_act_clipboard = menu.add_item(
            'clipboard', tr('翻译剪贴板'), self.trigger_clipboard_translation,
            shortcut=self._hotkey_raw('clipboard_translate'), tone='normal',
        )
        menu.add_divider()
        self._tray_act_settings = menu.add_item(
            'settings', tr('打开设置'), self.open_settings_from_tray, tone='normal',
        )
        if not is_process_elevated():
            self._tray_act_admin = menu.add_item(
                'refresh', tr('以管理员身份重启'), self._relaunch_as_admin, tone='normal',
            )
        menu.add_divider()
        self._tray_act_quit = menu.add_item(
            'quit', tr('退出'), self.quit_app, tone='danger',
        )
        menu.aboutToShow.connect(self._sync_tray_menu_state)
        self._tray_menu = menu
        self._sync_tray_menu_state()
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self.restore_from_tray)
        self.tray.show()

    def _sync_tray_menu_state(self):
        if not hasattr(self, '_tray_menu') or self._tray_menu is None:
            return
        if hasattr(self, '_tray_act_show') and self._tray_act_show is not None:
            win_visible = self.isVisible() and not self.isMinimized()
            self._tray_act_show.configure(
                icon_kind='window_hide' if win_visible else 'window',
                text=tr('隐藏主窗口') if win_visible else tr('显示主窗口'),
            )
        running = bool(getattr(self, 'running', False))
        manual_active = bool(getattr(self, '_manual_page_active', False))
        active_any = running or manual_active

        if not running:
            if manual_active:
                self._tray_menu.set_status('running', tr('单页翻译'))
            else:
                self._tray_menu.set_status('idle', tr('已停止'))
            self._tray_act_toggle.configure(
                icon_kind='play', text=tr('开始翻译'), tone='accent',
                shortcut=self._hotkey_raw('toggle_translate'),
            )
        else:
            self._tray_menu.set_status('running', tr('翻译中'))
            self._tray_act_toggle.configure(
                icon_kind='stop', text=tr('停止翻译'), tone='danger_active',
                shortcut=self._hotkey_raw('toggle_translate'),
            )

        if hasattr(self, '_tray_act_manual') and self._tray_act_manual is not None:
            if running:
                self._tray_act_manual.configure(
                    icon_kind='hotkey', text=tr('按键翻译本页'), tone='normal',
                    enabled=False, shortcut=self._hotkey_raw('manual_translate'),
                )
            elif manual_active:
                self._tray_act_manual.configure(
                    icon_kind='stop', text=tr('关闭本页译文'), tone='danger_active',
                    enabled=True, shortcut=self._hotkey_raw('manual_translate'),
                )
            else:
                self._tray_act_manual.configure(
                    icon_kind='hotkey', text=tr('按键翻译本页'), tone='normal',
                    enabled=True, shortcut=self._hotkey_raw('manual_translate'),
                )

        self._tray_act_refresh.configure(
            enabled=active_any,
            shortcut=self._hotkey_raw('force_refresh'),
        )
        if hasattr(self, '_tray_act_clipboard') and self._tray_act_clipboard is not None:
            self._tray_act_clipboard.configure(
                enabled=True,
                shortcut=self._hotkey_raw('clipboard_translate'),
            )
        if hasattr(self, '_header_status_dot') and self._header_status_dot is not None:
            if running:
                self._header_status_dot.set_state(True, '#34C759')
            elif manual_active:
                self._header_status_dot.set_state(True, '#FF9500')
            else:
                self._header_status_dot.set_state(False)
        if hasattr(self, '_header_status_lbl') and self._header_status_lbl is not None:
            if running:
                self._header_status_lbl.setText(tr('翻译中'))
            elif manual_active:
                self._header_status_lbl.setText(tr('单页翻译'))
            else:
                self._header_status_lbl.setText(tr('已停止'))
        if hasattr(self, 'btn_manual_once') and self.btn_manual_once is not None:
            if running:
                self.btn_manual_once.setEnabled(False)
                self.btn_manual_once.setText(tr('单页翻译'))
            elif manual_active:
                self.btn_manual_once.setEnabled(True)
                self.btn_manual_once.setText(tr('收起译文'))
            else:
                self.btn_manual_once.setEnabled(True)
                self.btn_manual_once.setText(tr('单页翻译'))

    def force_refresh_translation(self):
        """立即强制刷新当前画面翻译（运行中抢占打断旧任务）"""
        if self.running:
            self._precheck_gen += 1
            self._precheck_inflight = False
            self._last_frame_hash = None
            self._pending_change_frames = 0
            self._last_dispatch_ts = 0.0
            self._last_window_rect = None
            if self.worker and self.worker.isRunning():
                self._abort_active_worker()
            self.dispatch_worker(force_refresh=True)
            return
        if getattr(self, '_manual_page_active', False):
            if self.worker and self.worker.isRunning():
                self._abort_active_worker()
            reset_dedup_state()
            self.dispatch_worker(force_refresh=True, single_shot=True)

    def _check_manual_target_ready(self) -> bool:
        if self.mode == 'window':
            if not self.target_hwnd or not is_window_valid(self.target_hwnd):
                msg = tr('请先选择要翻译的游戏窗口')
                self.status_label.setText(msg)
                if not self.isVisible():
                    self._show_toast(
                        tr('请先选择目标窗口'),
                        msg,
                        tone='warning',
                        duration_ms=2800,
                        on_click=self.restore_from_tray,
                    )
                return False
        elif self.mode == 'region':
            if not self.region:
                msg = tr('请先框选要翻译的区域')
                self.status_label.setText(msg)
                if not self.isVisible():
                    self._show_toast(
                        tr('请先框选翻译区域'),
                        msg,
                        tone='warning',
                        duration_ms=2800,
                        on_click=self.restore_from_tray,
                    )
                return False
        return True

    def _ensure_clipboard_toast(self):
        if self._clip_toast is None:
            self._clip_toast = ClipboardStatusToast()
            if self.testAttribute(Qt.WA_DontShowOnScreen):
                self._clip_toast.setAttribute(Qt.WA_DontShowOnScreen, True)
        return self._clip_toast

    def _show_clipboard_status(self, message: str, kind: str = 'info', auto_hide_ms: int = 1800):
        toast = self._ensure_clipboard_toast()
        toast.show_status(message, kind=kind, auto_hide_ms=auto_hide_ms)

    def trigger_clipboard_translation(self):
        """全局快捷键或托盘触发剪贴板中译日翻译（网络请求在后台线程执行，剪贴板读写在主线程）"""
        if getattr(self, '_closing', False):
            return
        clipboard = QApplication.clipboard()
        raw_text = clipboard.text() if clipboard is not None else ''
        ok, cleaned, err_code = validate_clipboard_input(raw_text)
        if not ok:
            from foxo.clipboard_translate import _error_message_for_code
            self._show_clipboard_status(_error_message_for_code(err_code), kind='info', auto_hide_ms=2200)
            return

        if self._clip_cancel_event is not None:
            abort_cancel_event(self._clip_cancel_event)

        self._clip_req_id += 1
        req_id = self._clip_req_id
        cancel_event = threading.Event()
        self._clip_cancel_event = cancel_event

        if hasattr(self, 'settings_panel') and self.settings_panel is not None:
            config['translation_source'] = self.settings_panel.current_provider
        config['translation_mode'] = getattr(self, '_translation_mode', config.get('translation_mode', 'online'))

        tone = str(config.get('clipboard_tone', 'polite') or 'polite').strip().lower()
        self._show_clipboard_status(tr('正在翻译剪贴板...'), kind='busy', auto_hide_ms=0)

        thread = _ClipboardTranslateThread(
            req_id=req_id,
            text=cleaned,
            tone=tone,
            cancel_event=cancel_event,
            parent=self,
        )
        thread.finished_result.connect(self._on_clipboard_translate_done)
        self._clip_thread = thread
        thread.start()

    def _on_clipboard_translate_done(self, req_id: int, result: dict):
        if getattr(self, '_closing', False) or req_id != self._clip_req_id:
            return
        res = result if isinstance(result, dict) else {}
        if not res.get('ok'):
            if res.get('error_code') == 'cancelled':
                return
            err_msg = str(res.get('error') or tr('剪贴板翻译失败'))
            self._show_clipboard_status(err_msg, kind='error', auto_hide_ms=2600)
            return

        translated = str(res.get('translated') or '').strip()
        original = str(res.get('original') or '').strip()
        if not translated:
            self._show_clipboard_status(tr('剪贴板翻译失败'), kind='error', auto_hide_ms=2400)
            return

        clipboard = QApplication.clipboard()
        if clipboard is not None:
            current_clip = (clipboard.text() or '').strip()
            if current_clip != original:
                self._show_clipboard_status(tr('剪贴板内容已变更，已取消覆盖'), kind='info', auto_hide_ms=2200)
                return
            clipboard.setText(translated)

        # 仅展示状态文案，不展示译文预览、不播放提示音
        self._show_clipboard_status(tr('剪贴板已翻译，可按 Ctrl+V 粘贴'), kind='success', auto_hide_ms=1600)

    def trigger_manual_page_translation(self):
        """按键翻译（单页）：自动翻译运行期间失效；关闭自动翻译时激活（按一次仅译本页，再按关闭）"""
        if self.running:
            return

        if getattr(self, '_manual_page_active', False):
            self._manual_page_active = False
            self._abort_active_worker()
            self.overlay.clear_labels()
            self.overlay.hide_overlay()
            reset_dedup_state()
            self.status_dot.set_state(False)
            self.status_label.setText(tr('已关闭本页译文'))
            self._sync_tray_menu_state()
            return

        if not self._check_manual_target_ready():
            return

        config['src_lang'] = 'ja'
        config['dest_lang'] = 'zh-CN'
        config['translation_source'] = self.settings_panel.current_provider
        config['translation_mode'] = getattr(self, '_translation_mode', config.get('translation_mode', 'online'))
        save_config(config)

        if (config.get('translation_mode', 'online') != 'local'
                and hasattr(self, 'settings_panel') and self.settings_panel.current_provider == 'ai'):
            ai_cfg = config.get('ai') or {}
            warmup_ai_connection(ai_cfg.get('base_url', ''), ai_cfg.get('api_key', ''))

        if self.isVisible() and not self.settings_panel.isVisible() and self.mode in ('fullscreen', 'window'):
            self.hide()

        self._manual_page_active = True
        self._abort_active_worker()
        self.overlay.clear_labels()
        if self.mode == 'fullscreen':
            self.overlay.set_fullscreen()
        reset_dedup_state()
        self.status_dot.set_state(True, '#FF9500')
        self.status_label.setText(tr('按键翻译本页中...'))
        self._sync_tray_menu_state()
        self.dispatch_worker(force_refresh=True, single_shot=True)

    def toggle_translation(self):
        config['src_lang'] = 'ja'
        config['dest_lang'] = 'zh-CN'
        config['translation_source'] = self.settings_panel.current_provider
        config['translation_mode'] = getattr(self, '_translation_mode', config.get('translation_mode', 'online'))
        save_config(config)
        self._refresh_model_latency_bar()

        if self.mode == 'window' and not self.target_hwnd:
            self.pick_window()
            if not self.target_hwnd:
                return
        if self.mode == 'region' and not self.region:
            self.pick_region()
            if not self.region:
                return

        if self.running:
            self.stop_translation()
        else:
            self.start_translation()

    def start_translation(self):
        if (config.get('translation_mode', 'online') != 'local'
                and hasattr(self, 'settings_panel') and self.settings_panel.current_provider == 'ai'):
            ai_cfg = config.get('ai') or {}
            warmup_ai_connection(ai_cfg.get('base_url', ''), ai_cfg.get('api_key', ''))
        if getattr(self, '_manual_page_active', False) or (self.worker and self.worker.isRunning()):
            self._abort_active_worker()
            self.overlay.clear_labels()
            reset_dedup_state()
        self.running = True
        self._manual_page_active = False
        self.btn_toggle.setText(tr('停止翻译'))
        self.btn_toggle.set_variant('danger', animate=True)
        self.status_dot.set_state(True, '#34C759')
        self.status_label.setText(tr('准备中...'))
        if self.mode == 'fullscreen':
            self.overlay.set_fullscreen()
        self.hide()

        self._show_toast(
            tr('翻译已开始'),
            tr('主窗口已隐藏，点击此弹窗或托盘图标可恢复'),
            tone='success',
            duration_ms=3000,
            on_click=self.restore_from_tray,
        )
        self._last_frame_hash = None
        self._pending_change_frames = 0  # 连续变化帧计数
        self._recheck_pending = False
        self._precheck_gen += 1
        self._precheck_inflight = False
        self._last_dispatch_ts = 0.0
        self._last_window_rect = None
        self._dispatch_started_at = None
        self._last_process_ms = 500  # 上次处理耗时估计，用于动态间隔

        self._base_interval = self._compute_base_interval()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_poll_timer)
        self.timer.start(self._base_interval)
        self.check_and_dispatch(async_capture=True)
        self._sync_tray_menu_state()

    def _compute_base_interval(self):
        if not config.get('dyn_interval', True):
            return 1000
        if self.mode == 'region':
            raw = int(config.get('subtitle_interval_ms', 100))
        else:
            raw = int(config.get('fullscreen_interval_ms', 150))
        return max(60, min(400, raw))

    def _abort_active_worker(self):
        """安全断开并中止当前活动翻译线程，并交由 retiring 集合等待其自然退出"""
        w = self.worker
        if w is None:
            return
        self.worker = None
        for sig in (
            w.result_ready, w.batch_start, w.prune_stale, w.ai_latency,
            w.batch_done, w.finished_status, w.finished_error,
            w.overlay_geometry, w.progress, w.recheck_needed,
        ):
            try:
                sig.disconnect()
            except Exception:
                pass
        try:
            w.finished.disconnect(self._on_worker_finished)
        except Exception:
            pass
        w.abort()
        if w.isRunning():
            self._retiring_workers.add(w)
        else:
            w.deleteLater()

    def stop_translation(self):
        self.running = False
        self._manual_page_active = False
        self._precheck_gen += 1
        self._precheck_inflight = False
        self.btn_toggle.setText(tr('开始翻译'))
        self.btn_toggle.set_variant('primary', animate=True)
        self.status_dot.set_state(False)
        self.status_label.setText(tr('已停止'))
        if getattr(self, 'timer', None) is not None:
            self.timer.stop()
        self._abort_active_worker()
        self._last_frame_hash = None
        self._pending_change_frames = 0
        self._last_window_rect = None
        # 重置去重状态，避免下次启动时误判为"内容无变化"
        reset_dedup_state()
        if _release_wgc_capture is not None:
            try:
                _release_wgc_capture()
            except Exception:
                pass
        self.overlay.hide_overlay()
        self.show()
        self.activateWindow()
        self.raise_()
        self._sync_tray_menu_state()

    def _cleanup_worker(self, w):
        self._retiring_workers.discard(w)
        if self.worker is w:
            self.worker = None
        try:
            w.deleteLater()
        except Exception:
            pass

    def dispatch_worker(self, force_refresh=False, initial_frame=None, initial_rect=None, single_shot=False):
        if self.worker and self.worker.isRunning():
            return
        self._recheck_pending = False
        provider = self.settings_panel.current_provider
        local_only = (config.get('translation_mode', 'online') == 'local')
        worker = TranslationWorker(
            'ja', 'zh-CN', mode=self.mode,
            target_hwnd=self.target_hwnd,
            region=self.region, provider=provider,
            force_refresh=force_refresh,
            initial_frame=initial_frame,
            initial_rect=initial_rect,
            local_only=local_only,
            single_shot=single_shot,
        )
        self.worker = worker
        worker.result_ready.connect(self.on_result_ready)
        worker.batch_start.connect(self.on_batch_start)
        worker.prune_stale.connect(self.on_prune_stale)
        worker.ai_latency.connect(self.on_ai_latency)
        worker.batch_done.connect(self.on_batch_done)
        worker.finished_status.connect(self.on_status)
        worker.finished_error.connect(self.on_error)
        worker.overlay_geometry.connect(self.on_overlay_geometry)
        worker.progress.connect(self.on_progress)
        worker.recheck_needed.connect(self.on_recheck_needed)
        worker.finished.connect(self._on_worker_finished)
        worker.finished.connect(lambda w=worker: self._cleanup_worker(w))
        worker.start()

    def on_overlay_geometry(self, x, y, w, h):
        self.overlay.set_geometry(x, y, w, h)

    def on_batch_start(self, count):
        self.overlay.begin_batch(count)

    def on_prune_stale(self, keep_boxes=None):
        self.overlay.prune_stale(keep_boxes)

    def on_recheck_needed(self):
        self._precheck_gen += 1
        self._precheck_inflight = False
        self._last_frame_hash = None
        self._pending_change_frames = 0
        self._last_dispatch_ts = 0.0
        self._last_window_rect = None
        self._recheck_pending = True

    def _on_worker_finished(self):
        if self.worker is not None and self.worker.isRunning():
            return
        if not self.running:
            self._recheck_pending = False
            return
        if self._recheck_pending and self.running:
            self._recheck_pending = False
            self._last_dispatch_ts = 0.0
            if hasattr(self, 'timer') and self.timer is not None:
                try:
                    self.timer.setInterval(self._base_interval)
                except Exception:
                    pass
            QTimer.singleShot(15, self._on_poll_timer)
        elif (self.running and config.get('dyn_interval', True)
              and hasattr(self, 'timer') and self.timer is not None
              and get_stable_text_frames() >= 3):
            try:
                stable_ms = max(300, min(1000, int(config.get('stable_interval_ms', 550))))
                if self.mode == 'region':
                    cap_ms = 150 if config.get('translation_mode', 'online') == 'local' else 220
                    self.timer.setInterval(min(stable_ms, cap_ms))
                else:
                    # 全屏与窗口保持高频帧哈希检测以便切页零延迟响应，仅小幅波动走稳定期冷却限频
                    self.timer.setInterval(self._base_interval)
            except Exception:
                pass

    def on_result_ready(self, box, translated, style_info=None):
        self.overlay.add_result(box, translated, style_info=style_info)

    def _ensure_precheck_pool(self):
        pool = getattr(self, '_precheck_pool', None)
        if pool is None or getattr(pool, '_shutdown', False):
            pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='foxo-precheck')
            self._precheck_pool = pool
        return pool

    def _on_poll_timer(self):
        self.check_and_dispatch(async_capture=True)

    def _on_recording_mode_changed(self, enabled: bool):
        """响应开发者「允许录屏（演示模式）」开关变化，立即同步覆盖层防截屏属性与 WGC 会话"""
        if hasattr(self, 'overlay') and self.overlay is not None:
            self.overlay.sync_capture_affinity()
        if not enabled and _release_wgc_capture is not None:
            try:
                _release_wgc_capture()
            except Exception:
                pass

    @staticmethod
    def _capture_precheck_frame(mode, initial_rect, use_dxgi_pre, allow_unchanged, target_hwnd=None, use_wgc=False):
        """在独立线程或同步测试路径抓取预检帧并计算帧哈希（区分 DXGI 静止无新帧与异常回退）"""
        img = None
        if mode == 'window' and initial_rect is not None:
            wx, wy, ww, wh = initial_rect
            if use_wgc and target_hwnd and _capture_window_wgc_ex is not None:
                try:
                    st, img = _capture_window_wgc_ex(
                        target_hwnd, initial_rect, allow_unchanged=allow_unchanged
                    )
                    if st == 'unchanged' and allow_unchanged:
                        return 'unchanged', None, None
                    if st != 'ok':
                        img = None
                except Exception:
                    img = None
            if img is None and use_dxgi_pre:
                if _capture_region_dxgi_ex is not None:
                    try:
                        st, img = _capture_region_dxgi_ex(wx, wy, ww, wh)
                        if st == 'unchanged' and allow_unchanged:
                            return 'unchanged', None, None
                        if st != 'ok':
                            img = None
                    except Exception:
                        img = None
                elif _capture_region_dxgi is not None:
                    try:
                        img = _capture_region_dxgi(wx, wy, ww, wh)
                    except Exception:
                        img = None
            if img is None:
                try:
                    img = capture_region(wx, wy, ww, wh)
                except Exception:
                    return 'error', None, None
        else:
            if use_wgc and _capture_fullscreen_wgc_ex is not None:
                try:
                    st, img = _capture_fullscreen_wgc_ex(allow_unchanged=allow_unchanged)
                    if st == 'unchanged' and allow_unchanged:
                        return 'unchanged', None, None
                    if st != 'ok':
                        img = None
                except Exception:
                    img = None
            if img is None and use_dxgi_pre:
                if _capture_fullscreen_dxgi_ex is not None:
                    try:
                        st, img = _capture_fullscreen_dxgi_ex()
                        if st == 'unchanged' and allow_unchanged:
                            return 'unchanged', None, None
                        if st != 'ok':
                            img = None
                    except Exception:
                        img = None
                elif _capture_fullscreen_dxgi is not None:
                    try:
                        img = _capture_fullscreen_dxgi()
                    except Exception:
                        img = None
            if img is None:
                try:
                    img = capture_fullscreen()
                except Exception:
                    return 'error', None, None

        if img is None:
            return 'error', None, None
        return 'ok', img, frame_hash(img)

    def _apply_precheck_result(self, status, img, cur_hash, initial_rect):
        """根据后台抓取的预检帧差决定跳过静止帧或派发翻译 Worker"""
        window_rect_changed = (
            self.mode == 'window'
            and initial_rect is not None
            and getattr(self, '_last_window_rect', None) != initial_rect
        )
        last_hash = getattr(self, '_last_frame_hash', None)
        if status == 'unchanged' and not window_rect_changed and last_hash is not None:
            self._pending_change_frames = 0
            return
        if status != 'ok' or img is None or cur_hash is None:
            return

        if not window_rect_changed and last_hash is not None:
            dist = frame_hash_distance(cur_hash, last_hash)
            local_dist = frame_hash_local_distance(cur_hash, last_hash)
            frame_thresh = int(config.get('frame_hash_threshold', 4))
            local_thresh = max(frame_thresh + 2, 6)
            if dist < frame_thresh and local_dist < local_thresh:
                self._pending_change_frames = 0
                return
            # 页面关闭/切页/局部面板切换直接跳过确认帧与稳定期冷却，零延迟响应
            scene_change_thresh = max(frame_thresh * 3, 12)
            local_scene_thresh = max(frame_thresh * 4, 18)
            if dist >= scene_change_thresh or local_dist >= local_scene_thresh:
                self._pending_change_frames = 0
            else:
                if config.get('dyn_interval', True) and get_stable_text_frames() >= 3:
                    stable_ms = max(300, min(1000, int(config.get('stable_interval_ms', 550))))
                    eff_stable_ms = (
                        min(stable_ms, 200)
                        if config.get('translation_mode', 'online') == 'local'
                        else stable_ms
                    )
                    if (time.monotonic() - getattr(self, '_last_dispatch_ts', 0.0)) * 1000.0 < eff_stable_ms:
                        return
                confirm_frames = int(config.get('frame_confirm_frames', 1))
                self._pending_change_frames += 1
                if self._pending_change_frames < confirm_frames:
                    # 保持 _last_frame_hash 指向"上次已派发翻译的帧"，禁止在此覆盖导致单帧切页被吞掉
                    return

        self._last_frame_hash = cur_hash
        self._last_window_rect = initial_rect
        self._pending_change_frames = 0
        self._last_dispatch_ts = time.monotonic()
        self._dispatch_started_at = time.time()
        self.dispatch_worker(initial_frame=img, initial_rect=initial_rect)

    def _on_precheck_ready(self, gen, status, img, cur_hash, initial_rect):
        self._precheck_inflight = False
        if (gen != getattr(self, '_precheck_gen', 0)
                or getattr(self, '_closing', False)
                or not self.running
                or (self.worker and self.worker.isRunning())):
            return
        self._apply_precheck_result(status, img, cur_hash, initial_rect)

    def check_and_dispatch(self, async_capture=False):
        if not self.running:
            return

        initial_rect = None
        window_rect = None
        is_subtitle_mode = (self.mode == 'region')

        if self.mode == 'window' and self.target_hwnd:
            valid = is_window_valid(self.target_hwnd)
            fg_ok = is_window_foreground(self.target_hwnd) if valid else False
            w = h = 0
            if valid and fg_ok:
                wx, wy, w, h = get_window_rect(self.target_hwnd)
                window_rect = (wx, wy, w, h)
            if not valid or not fg_ok or w <= 0 or h <= 0:
                self._precheck_gen += 1
                self._precheck_inflight = False
                if self.worker and self.worker.isRunning():
                    self._abort_active_worker()
                self.overlay.clear_labels()
                reset_dedup_state()
                self._last_frame_hash = None
                self._pending_change_frames = 0
                self._last_window_rect = None
                if hasattr(self, 'status_label'):
                    if valid and not fg_ok:
                        self.status_label.setText(tr('目标窗口未在前台，已暂停翻译'))
                    else:
                        self.status_label.setText(tr('目标窗口已最小化或关闭，等待恢复...'))
                return

        if self.worker and self.worker.isRunning():
            return

        if not is_subtitle_mode and config.get('frame_hash', True):
            use_dxgi_pre = (_DXGI_AVAILABLE and config.get('capture_engine', 'dxgi') == 'dxgi')
            use_wgc_pre = bool(config.get('allow_screen_recording', False))
            if self.mode == 'window' and self.target_hwnd:
                wx, wy, ww, wh = window_rect or get_window_rect(self.target_hwnd)
                if ww <= 0 or wh <= 0:
                    return
                initial_rect = (wx, wy, ww, wh)
            window_rect_changed = (
                self.mode == 'window'
                and initial_rect is not None
                and getattr(self, '_last_window_rect', None) != initial_rect
            )
            allow_unchanged = (
                not window_rect_changed
                and getattr(self, '_last_frame_hash', None) is not None
            )

            if async_capture:
                if getattr(self, '_precheck_inflight', False):
                    return
                self._precheck_inflight = True
                gen = getattr(self, '_precheck_gen', 0)
                mode_snap = self.mode
                hwnd_snap = self.target_hwnd
                pool = self._ensure_precheck_pool()

                def _bg_capture():
                    st, im, ch = 'error', None, None
                    try:
                        st, im, ch = self._capture_precheck_frame(
                            mode_snap, initial_rect, use_dxgi_pre, allow_unchanged,
                            target_hwnd=hwnd_snap, use_wgc=use_wgc_pre,
                        )
                    except Exception:
                        st, im, ch = 'error', None, None
                    finally:
                        if not getattr(self, '_closing', False):
                            try:
                                self._precheck_ready.emit(gen, st, im, ch, initial_rect)
                            except RuntimeError:
                                pass

                pool.submit(_bg_capture)
                return

            st, img, cur_hash = self._capture_precheck_frame(
                self.mode, initial_rect, use_dxgi_pre, allow_unchanged,
                target_hwnd=self.target_hwnd, use_wgc=use_wgc_pre,
            )
            if st == 'error':
                return
            self._apply_precheck_result(st, img, cur_hash, initial_rect)
            return

        # 记录开始时间，用于动态间隔与稳定期冷却调整
        self._last_dispatch_ts = time.monotonic()
        self._dispatch_started_at = time.time()
        self.dispatch_worker(initial_frame=None, initial_rect=None)

    def _update_interval(self, process_ms):
        """根据基础检测间隔与单次处理耗时动态调整轮询频率"""
        if not config.get('dyn_interval', True):
            return
        if self.mode == 'region':
            base = int(config.get('subtitle_interval_ms', 100))
        else:
            base = int(config.get('fullscreen_interval_ms', 150))
        min_int = max(60, int(round(base * 0.75)))
        max_int = min(420, int(round(base * 1.5)))
        target = max(min_int, min(max_int, int(process_ms * 0.08 + min_int)))
        if hasattr(self, 'timer') and self.timer is not None:
            try:
                self.timer.setInterval(target)
            except Exception:
                pass

    def on_batch_done(self):
        self.overlay.finish_batch()
        if getattr(self, '_manual_page_active', False):
            if not self.overlay.labels:
                self._manual_page_active = False
                self.overlay.hide_overlay()
                if not self.running:
                    self.status_dot.set_state(False)
            else:
                k_manual = self._hotkey_display('manual_translate')
                self.status_label.setText(tr('本页已翻译 · 再按 {key} 关闭', key=k_manual))
            self._sync_tray_menu_state()
        # 计算本次处理耗时，更新动态间隔
        import time
        if getattr(self, '_dispatch_started_at', None) is not None:
            process_ms = (time.time() - self._dispatch_started_at) * 1000
            self._last_process_ms = process_ms
            self._update_interval(process_ms)

    def on_progress(self, done, total):
        if (self.running or getattr(self, '_manual_page_active', False)) and total > 0:
            pct = int(done * 100 / total)
            self.status_label.setText(tr('翻译进度 {done}/{total} ({pct}%)', done=done, total=total, pct=pct))

    def _current_model_display(self):
        if config.get('translation_mode', 'online') == 'local':
            return 'local', tr('本地翻译 · 词库与缓存')
        provider = self.settings_panel.current_provider if hasattr(self, 'settings_panel') else config.get('translation_source', 'ai')
        if provider == 'ai':
            model = ((config.get('ai') or {}).get('model', '') or '').strip()
            return model or 'AI', tr('模型 {name}', name=model or 'AI')
        p_info = PROVIDERS.get(provider, {})
        p_name = p_info.get('name', provider)
        return provider, tr('翻译源 {name}', name=p_name)

    def _refresh_model_latency_bar(self):
        if not hasattr(self, 'model_info_label') or not hasattr(self, 'ttft_label'):
            return
        if config.get('translation_mode', 'online') == 'local':
            self.model_info_label.setText(tr('本地翻译 · 词库与缓存'))
            self.ttft_label.setText(tr('离线模式 · 0 API'))
            self.ttft_label.setStyleSheet('color: #1F8E3D; background: transparent;')
            return
        model_id, display_txt = self._current_model_display()
        self.model_info_label.setText(display_txt)

        if self._last_ttft_ms is None:
            latest = get_last_ai_latency()
            if latest.get('ttft_ms') is not None and latest.get('model') == model_id:
                self._last_latency_model = model_id
                self._last_ttft_ms = int(latest['ttft_ms'])

        if self._last_latency_model != model_id or self._last_ttft_ms is None:
            self._last_latency_model = model_id
            self._last_ttft_ms = None
            self.ttft_label.setText(tr('首字延迟 --'))
            self.ttft_label.setStyleSheet(tqss('color: #8A827C; background: transparent;'))
            return

        ms = int(self._last_ttft_ms)
        val_txt = f'{ms}ms' if ms < 1000 else f'{ms / 1000.0:.2f}s'
        is_ai = (self.settings_panel.current_provider if hasattr(self, 'settings_panel') else config.get('translation_source', 'ai')) == 'ai'
        lbl_text = tr('首字延迟 {val}', val=val_txt) if is_ai else tr('响应延迟 {val}', val=val_txt)
        if ms < 1000:
            color = '#1F8E3D'
        elif ms <= 2500:
            color = '#C46A00'
        else:
            color = '#D70015'
        self.ttft_label.setText(lbl_text)
        self.ttft_label.setStyleSheet(f'color: {color}; background: transparent;')

    def on_ai_latency(self, model, ttft_ms, total_ms=0):
        self._last_latency_model = str(model or '')
        self._last_ttft_ms = max(0, int(ttft_ms))
        self._refresh_model_latency_bar()

    def on_status(self, msg):
        self.status_label.setText(msg)

    def on_error(self, err):
        import time
        msg = str(err or '')
        self.status_label.setText(tr('错误: {err}', err=msg))
        was_manual_active = bool(getattr(self, '_manual_page_active', False))
        if was_manual_active and not self.overlay.labels:
            self._manual_page_active = False
            self.overlay.hide_overlay()
            if not self.running:
                self.status_dot.set_state(False)
            self._sync_tray_menu_state()
        if ((self.running or was_manual_active) and not self.isVisible()):
            last_msg, last_ts = getattr(self, '_last_error_toast', ('', 0.0))
            now = time.monotonic()
            if msg != last_msg or (now - last_ts) >= 15.0:
                self._last_error_toast = (msg, now)
                self._show_toast(
                    tr('Foxo 翻译失败'),
                    msg[:160],
                    tone='error',
                    duration_ms=5000,
                    on_click=self.restore_from_tray,
                )

    def _show_toast(self, title: str, message: str = '', tone: str = 'info',
                    duration_ms: int = 2600, on_click=None):
        toast = getattr(self, '_toast', None)
        if toast is None:
            icon = getattr(self, 'logo_icon_tight', None) or getattr(self, 'logo_icon', None)
            toast = FoxoToastPopup(logo_icon=icon)
            self._toast = toast
        if self.testAttribute(Qt.WA_DontShowOnScreen):
            toast.setAttribute(Qt.WA_DontShowOnScreen, True)
        toast.show_toast(
            title=title,
            message=message,
            tone=tone,
            duration_ms=duration_ms,
            on_click=on_click,
        )
        return toast

    def _open_about_from_toast(self):
        self.open_settings_from_tray()
        if hasattr(self, 'settings_panel') and self.settings_panel is not None:
            self.settings_panel._switch_tab('about')

    def toggle_main_window_visibility(self):
        if self.isVisible() and not self.isMinimized():
            self.minimize_to_tray()
        else:
            self.restore_from_tray()

    def open_settings_from_tray(self):
        self.restore_from_tray()
        self._show_settings()

    def minimize_window(self):
        if hasattr(self, 'settings_panel') and self.settings_panel is not None:
            self.settings_panel.cancel_hotkey_recording()
        if hasattr(self, '_trans_mode_tooltip') and self._trans_mode_tooltip is not None:
            self._trans_mode_tooltip.hide_popup()
        self.showMinimized()
        self._sync_tray_menu_state()

    def minimize_to_tray(self):
        if hasattr(self, 'settings_panel') and self.settings_panel is not None:
            self.settings_panel.cancel_hotkey_recording()
        if hasattr(self, '_trans_mode_tooltip') and self._trans_mode_tooltip is not None:
            self._trans_mode_tooltip.hide_popup()

        def _after():
            self._sync_tray_menu_state()
            self._show_toast(
                tr('已最小化到托盘'),
                tr('点击此弹窗或托盘图标可恢复主窗口'),
                tone='info',
                duration_ms=2400,
                on_click=self.restore_from_tray,
            )
        animate_window_hide(self, drop_px=10, on_finished=_after)

    def restore_from_tray(self, reason=None):
        if reason == QSystemTrayIcon.Context:
            return
        toast = getattr(self, '_toast', None)
        if toast is not None and toast.isVisible():
            toast.dismiss(animate=True)
        was_minimized = self.isMinimized()
        was_visible = self.isVisible() and not was_minimized
        self.showNormal()
        self.setWindowOpacity(1.0)
        self.activateWindow()
        self.raise_()
        if not was_visible and not was_minimized:
            animate_window_open(self, rise_px=10)
        self._sync_tray_menu_state()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event is not None and event.type() == QEvent.WindowStateChange:
            self._sync_tray_menu_state()

    def _maybe_auto_check_update(self):
        if getattr(self, '_closing', False):
            return
        if not config.get('auto_check_update', True):
            return
        if hasattr(self, 'settings_panel') and self.settings_panel is not None:
            if get_github_repo():
                self.settings_panel.start_update_check(manual=False)
            self.settings_panel.start_pack_catalog_check(manual=False)

    def _on_background_update_noticed(self, info):
        if getattr(self, '_closing', False) or info is None or not getattr(info, 'has_update', False):
            return
        if not self.isVisible():
            self._show_toast(
                tr('发现 Foxo 新版本 v{ver}', ver=info.latest_version),
                tr('点击打开设置「关于」页，查看更新公告并一键自动更新'),
                tone='info',
                duration_ms=6000,
                on_click=self._open_about_from_toast,
            )

    def _relaunch_as_admin(self):
        if relaunch_as_admin():
            self.quit_app()
        elif hasattr(self, 'status_label'):
            self.status_label.setText(tr('已取消管理员重启'))

    def quit_app(self):
        from PySide6.QtWidgets import QApplication
        self._force_quit = True
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _on_apply_update_and_quit(self, bat_path):
        from PySide6.QtWidgets import QApplication
        try:
            launch_update_script(bat_path)
        except Exception as e:
            _show_message_box(
                self,
                QMessageBox.Warning,
                tr('自动更新失败'),
                tr('下载或应用更新时出错：{err}', err=str(e)),
                QMessageBox.Ok,
                QMessageBox.Ok,
            )
            return
        self._force_quit = True
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, event):
        from PySide6.QtWidgets import QApplication
        if not getattr(self, '_force_quit', False) and event.spontaneous():
            event.ignore()
            self.minimize_to_tray()
            return
        self._closing = True
        if hasattr(self, '_auto_update_timer') and self._auto_update_timer is not None:
            self._auto_update_timer.stop()
        if hasattr(self, 'settings_panel') and self.settings_panel is not None:
            self.settings_panel.cancel_hotkey_recording()
        if hasattr(self, '_hotkey_mgr') and self._hotkey_mgr is not None:
            self._hotkey_mgr.unregister_all(QApplication.instance())
        if getattr(self, '_clip_cancel_event', None) is not None:
            abort_cancel_event(self._clip_cancel_event)
        if getattr(self, '_clip_thread', None) is not None:
            try:
                if self._clip_thread.isRunning():
                    self._clip_thread.wait(1500)
            except Exception:
                pass
            self._clip_thread = None
        if getattr(self, '_clip_toast', None) is not None:
            try:
                self._clip_toast.close()
            except Exception:
                pass
            self._clip_toast = None
        clear_clipboard_echo()
        self.stop_translation()
        for w in list(self._retiring_workers):
            try:
                if w.isRunning():
                    w.abort()
                    w.wait(2000)
            except Exception:
                pass
        self._retiring_workers.clear()
        if hasattr(self, 'settings_panel') and self.settings_panel is not None:
            self.settings_panel.wait_threads(2000)
        try:
            from foxo.dxgi_capture import release_camera
            release_camera()
        except Exception:
            pass
        if _release_wgc_capture is not None:
            try:
                _release_wgc_capture()
            except Exception:
                pass
        try:
            from foxo import translate_cache as _tc_mod
            _tc_mod.close()
        except Exception:
            pass
        try:
            from foxo import ocr_winrt as _winrt_mod
            _winrt_mod.shutdown()
        except Exception:
            pass
        save_config(config)
        flush_logging()
        if hasattr(self, '_tray_menu') and self._tray_menu is not None:
            self._tray_menu.close()
        if hasattr(self, '_trans_mode_tooltip') and self._trans_mode_tooltip is not None:
            self._trans_mode_tooltip.hide_popup()
            self._trans_mode_tooltip.close()
        if getattr(self, '_toast', None) is not None:
            self._toast.dismiss(animate=False)
            self._toast.close()
        self.tray.hide()
        self.overlay.close()
        if getattr(self, '_precheck_pool', None) is not None:
            try:
                self._precheck_pool.shutdown(wait=False)
            except Exception:
                pass
            self._precheck_pool = None
        translate_pool.shutdown(wait=False)
        event.accept()
