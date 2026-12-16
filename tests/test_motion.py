"""Foxo 动效系统与自绘控件回归测试"""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt, QPointF, QEvent, QEasingCurve
from PySide6.QtGui import QIcon, QMouseEvent
from PySide6.QtWidgets import (
    QApplication, QScrollArea, QWidget, QVBoxLayout, QLabel, QTableWidget, QTabWidget,
    QStackedWidget, QMessageBox,
)

from foxo import config as config_mod
from foxo.config import DEFAULT_CONFIG, config
from foxo.i18n import get_language, set_language, tr
from foxo.ui.motion import (
    MOTION_PROFILES,
    get_motion_level,
    set_motion_level,
    current_motion_profile,
    make_ease_out,
    make_return_ease,
    make_spring_ease,
    make_press_ease,
    make_close_ease,
    AnimatedScrollBar,
    attach_smooth_scroll,
    FloatingNavIndicator,
    FloatingTabBarIndicator,
    CascadeEntranceController,
    animate_window_open,
    animate_window_hide,
    animate_popup_fade_in,
    animate_widget_fade_in,
    animate_stack_page_transition,
    _PageTransitionOverlay,
    _resolve_stack_bottom_radius,
)
from foxo.ui.widgets import (
    AnimatedSettingCard,
    AnimatedToggleSwitch,
    AnimatedModeCard,
    AnimatedNavButton,
    AnimatedPrimaryButton,
    AnimatedSecondaryButton,
    AnimatedSegmentedControl,
    AnimatedPresetCard,
    AnimatedCollapsibleBar,
    PulseStatusDot,
    IconGhostButton,
    NoWheelSlider,
    NoWheelComboBox,
    FoxoTrayMenu,
    FoxoRoundedWindowFrame,
    RoundedTableFrame,
    FoxoMessageDialog,
    RinoTopTabBar,
)


def _send_hover_and_click(widget, pos=None):
    app = QApplication.instance()
    if pos is None:
        pos = QPointF(widget.width() / 2.0, widget.height() / 2.0)
    enter = QEvent(QEvent.Enter)
    app.sendEvent(widget, enter)
    press = QMouseEvent(QEvent.MouseButtonPress, pos, pos, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(widget, press)
    release = QMouseEvent(QEvent.MouseButtonRelease, pos, pos, Qt.LeftButton, Qt.NoButton, Qt.NoModifier)
    app.sendEvent(widget, release)
    leave = QEvent(QEvent.Leave)
    app.sendEvent(widget, leave)


class TestMotionProfilesAndConfig(unittest.TestCase):
    def setUp(self):
        self._orig_level = config.get('animation_level', 'comfort')

    def tearDown(self):
        config['animation_level'] = self._orig_level

    def test_default_level_and_config_validation(self):
        self.assertEqual(DEFAULT_CONFIG['animation_level'], 'comfort')
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({'animation_level': 'unknown_level'}, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded_bad = config_mod.load_config()
            self.assertEqual(loaded_bad['animation_level'], 'comfort')

            for valid in ('performance', 'balanced', 'comfort'):
                with open(cfg_path, 'w', encoding='utf-8') as f:
                    json.dump({'animation_level': valid}, f)
                with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                    loaded = config_mod.load_config()
                self.assertEqual(loaded['animation_level'], valid)

    def test_profiles_and_easing_curves(self):
        with patch('foxo.ui.motion.save_config') as mock_save:
            set_motion_level('performance', persist=True)
            self.assertEqual(get_motion_level(), 'performance')
            self.assertEqual(mock_save.call_count, 1)
            p_fast = current_motion_profile()
            self.assertEqual(make_ease_out().type(), QEasingCurve.OutCubic)
            self.assertEqual(make_return_ease().type(), QEasingCurve.OutCubic)
            self.assertFalse(p_fast.uses_spring)

            set_motion_level('balanced', persist=False)
            p_bal = current_motion_profile()
            self.assertEqual(make_ease_out().type(), QEasingCurve.OutQuart)
            self.assertGreater(p_bal.tab_ms, p_fast.tab_ms)

            set_motion_level('comfort', persist=False)
            p_com = current_motion_profile()
            self.assertEqual(make_ease_out().type(), QEasingCurve.OutQuint)
            self.assertEqual(make_return_ease().type(), QEasingCurve.OutBack)
            self.assertEqual(make_spring_ease().type(), QEasingCurve.OutBack)
            self.assertEqual(make_press_ease().type(), QEasingCurve.OutCubic)
            self.assertEqual(make_close_ease().type(), QEasingCurve.InCubic)
            self.assertTrue(p_com.uses_spring)
            self.assertGreater(p_com.tab_ms, p_bal.tab_ms)

            # 非法值回退 comfort
            self.assertEqual(set_motion_level('invalid', persist=False), 'comfort')
            self.assertEqual(set(MOTION_PROFILES.keys()), {'performance', 'balanced', 'comfort'})


class TestSmoothScrollAndIndicators(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self._orig_level = config.get('animation_level', 'comfort')
        config['animation_level'] = 'comfort'

    def tearDown(self):
        config['animation_level'] = self._orig_level

    def test_smooth_scroll_controller_accumulates_clamps_and_syncs(self):
        area = QScrollArea()
        area.setAttribute(Qt.WA_DontShowOnScreen, True)
        area.resize(300, 200)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        for i in range(30):
            lbl = QLabel(f'Row {i}')
            lbl.setFixedHeight(40)
            lay.addWidget(lbl)
        area.setWidget(inner)
        area.setWidgetResizable(True)
        area.show()
        self.app.processEvents()

        try:
            ctrl = attach_smooth_scroll(area)
            self.assertIs(attach_smooth_scroll(area), ctrl)
            vbar = area.verticalScrollBar()
            self.assertIsInstance(vbar, AnimatedScrollBar)
            self.assertGreater(vbar.maximum(), 100)
            vbar.hoverProgress = 1.0
            vbar.activeProgress = 1.0
            self.assertFalse(vbar.grab().isNull())

            # 不可滚状态绘制也必须安全无异常
            empty_bar = AnimatedScrollBar(Qt.Vertical)
            empty_bar.setAttribute(Qt.WA_DontShowOnScreen, True)
            empty_bar.setRange(0, 0)
            empty_bar.resize(10, 120)
            empty_bar.show()
            self.app.processEvents()
            self.assertFalse(empty_bar.grab().isNull())
            empty_bar.close()

            # 向下滚一格
            handled = ctrl.handle_wheel_delta(-120)
            self.assertTrue(handled)
            self.assertTrue(ctrl.is_animating())
            self.assertAlmostEqual(ctrl.target_value(), current_motion_profile().scroll_step_px, delta=1.0)

            # 连续多次滚动并限幅到 maximum
            for _ in range(40):
                ctrl.handle_wheel_delta(-120)
            self.assertLessEqual(ctrl.target_value(), float(vbar.maximum()))

            # 模拟定时器推进一帧
            ctrl._on_tick()
            self.assertGreater(vbar.value(), 0)

            # 停止并同步
            ctrl.stop_and_sync()
            self.assertFalse(ctrl.is_animating())
            self.assertEqual(ctrl.target_value(), float(vbar.value()))

            # 向上滚限幅不低于 minimum
            vbar.setValue(10)
            ctrl.handle_wheel_delta(240)
            self.assertEqual(ctrl.target_value(), float(vbar.minimum()))
        finally:
            area.close()

    def test_table_smooth_scroll_sets_pixel_mode(self):
        from PySide6.QtWidgets import QAbstractItemView
        table = QTableWidget(40, 2)
        table.setAttribute(Qt.WA_DontShowOnScreen, True)
        table.resize(300, 180)
        table.show()
        self.app.processEvents()
        try:
            ctrl = attach_smooth_scroll(table)
            self.assertIsInstance(table.verticalScrollBar(), AnimatedScrollBar)
            self.assertEqual(table.verticalScrollMode(), QAbstractItemView.ScrollPerPixel)
            self.assertTrue(ctrl.handle_wheel_delta(-120))
            ctrl.stop_and_sync()
        finally:
            table.close()

    def test_floating_indicators_and_settings_panel_integration(self):
        from foxo.ui.settings_window import SettingsPanel
        from foxo.ui.game_dict_dialog import GameDictDialog

        with patch('foxo.ui.settings_window.save_config'):
            panel = SettingsPanel(logo_icon=QIcon())
            panel.setAttribute(Qt.WA_DontShowOnScreen, True)
            panel.resize(750, 620)
            panel.show()
            self.app.processEvents()
            try:
                self.assertIsInstance(panel._nav_indicator, FloatingNavIndicator)
                self.assertIsNotNone(panel._scroll_ctrl)
                for btn in panel._nav_buttons.values():
                    self.assertTrue(btn._external_indicator)

                # _nav_layout 顺序未被破坏
                mode_idx = panel._nav_layout.indexOf(panel._mode_seg_control)
                reset_idx = panel._nav_layout.indexOf(panel._reset_btn)
                self.assertGreater(reset_idx, mode_idx)

                # 切换标签，验证动效强度控制器在界面页可用
                panel._switch_tab('ui')
                self.app.processEvents()
                self.assertIsNotNone(panel._motion_seg_control)
                self.assertEqual(panel._motion_seg_control.current_key(), 'comfort')
                panel._motion_seg_control.changed.emit('balanced')
                self.assertEqual(config['animation_level'], 'balanced')

                for tab in ('perf', 'ui', 'about', 'provider'):
                    panel._switch_tab(tab)
                    self.app.processEvents()
            finally:
                panel.close()

        dlg = GameDictDialog()
        dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
        dlg.show()
        self.app.processEvents()
        try:
            self.assertIsInstance(dlg._container, FoxoRoundedWindowFrame)
            self.assertTrue(bool(dlg.windowFlags() & Qt.FramelessWindowHint))
            self.assertIsInstance(dlg._tab_bar, RinoTopTabBar)
            self.assertIs(dlg._tab_seg, dlg._tab_bar)
            self.assertIsInstance(dlg.tabs, QStackedWidget)
            self.assertEqual(dlg._tab_bar.current_key(), 'terms')

            dlg.tabs.setCurrentIndex(1)
            self.app.processEvents()
            self.assertEqual(dlg._tab_bar.current_key(), 'entries')

            dlg._tab_bar.changed.emit('refs')
            self.app.processEvents()
            self.assertEqual(dlg.tabs.currentIndex(), 2)
        finally:
            dlg.close()

        # 独立验证 FloatingTabBarIndicator 在标准 QTabWidget 上的显隐与切换
        tabw = QTabWidget()
        tabw.setAttribute(Qt.WA_DontShowOnScreen, True)
        tabw.addTab(QWidget(), 'One')
        tabw.addTab(QWidget(), 'Two')
        ind = FloatingTabBarIndicator(tabw)
        tabw.resize(360, 200)
        tabw.show()
        self.app.processEvents()
        try:
            tabw.setCurrentIndex(1)
            self.app.processEvents()
            self.assertTrue(ind.isVisible())
        finally:
            tabw.close()


class TestWidgetsAndCascadeSafety(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])

    def test_all_animated_widgets_paint_and_interact_safely(self):
        host = QWidget()
        host.setAttribute(Qt.WA_DontShowOnScreen, True)
        lay = QVBoxLayout(host)

        slider = NoWheelSlider(Qt.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(40)
        combo = NoWheelComboBox()
        combo.addItems(['A', 'B', 'C'])
        toggle = AnimatedToggleSwitch(checked=False)
        dot = PulseStatusDot()
        dot.set_state(True, '#10B981')
        ghost = IconGhostButton('gear')
        mode_v = AnimatedModeCard('fullscreen', 'Full', 'Desc', 'vertical')
        mode_h = AnimatedModeCard('region', 'Region', 'Desc', 'horizontal')
        mode_v.set_selected(True, animate=True)
        mode_h.set_selected(True, animate=True)
        nav = AnimatedNavButton('provider', 'Provider')
        nav.set_selected(True, animate=True)
        pri = AnimatedPrimaryButton('Start', variant='primary')
        pri.set_variant('danger', animate=True)
        sec = AnimatedSecondaryButton('Test', variant='outline')
        sec.set_active(True, animate=True)
        seg = AnimatedSegmentedControl([('a', 'A'), ('b', 'B')], current_key='a')
        seg.set_current('b', animate=True)
        preset = AnimatedPresetCard('balanced', 'Balanced', 'Desc', detail='1.0x', recommended=True)
        preset.set_selected(True, animate=True)
        cbar = AnimatedCollapsibleBar('Preset', 'qwen-flash', '共 11 项')
        cbar.set_expanded(True, animate=True)
        card = AnimatedSettingCard()
        card.setFixedHeight(60)

        widgets = [slider, combo, toggle, dot, ghost, mode_v, mode_h, nav, pri, sec, seg, preset, cbar, card]
        for w in widgets:
            lay.addWidget(w)

        host.resize(420, 900)
        host.show()
        self.app.processEvents()
        try:
            for w in widgets:
                _send_hover_and_click(w)
                self.app.processEvents()
                pm = w.grab()
                self.assertFalse(pm.isNull())

            tray_menu = FoxoTrayMenu()
            tray_menu.setAttribute(Qt.WA_DontShowOnScreen, True)
            it = tray_menu.add_item('play', 'Start', lambda: None, shortcut='F6', tone='accent')
            tray_menu.show()
            self.app.processEvents()
            _send_hover_and_click(it)
            self.app.processEvents()
            tray_menu.close()

            from foxo.ui.welcome_wizard import WelcomeWizard
            from foxo.ui.region_selector import RegionSelector
            wiz = WelcomeWizard()
            wiz.setAttribute(Qt.WA_DontShowOnScreen, True)
            wiz.show()
            self.app.processEvents()
            try:
                self.assertTrue(bool(wiz.windowFlags() & Qt.FramelessWindowHint))
                self.assertIsInstance(wiz._container, FoxoRoundedWindowFrame)
                wiz._go_next()
                self.app.processEvents()
                self.assertEqual(wiz._current_step, 1)
                self.assertTrue(wiz._step_indicators[1]._filled)
                # 翻译源页所有卡片不得被纵向压缩
                for pcard in wiz._prov_cards.values():
                    self.assertEqual(pcard.height(), 80)
                wiz._go_back()
                self.app.processEvents()
                self.assertEqual(wiz._current_step, 0)
            finally:
                wiz.close()

            sel = RegionSelector()
            sel.setAttribute(Qt.WA_DontShowOnScreen, True)
            sel.show()
            self.app.processEvents()
            try:
                self.assertAlmostEqual(sel._mask_alpha, 100.0)
                pm_sel = sel.grab()
                self.assertFalse(pm_sel.isNull())
            finally:
                sel.close()
        finally:
            dot.set_state(False)
            host.close()

    def test_anti_clipping_borders_on_hover_and_select(self):
        for prof in MOTION_PROFILES.values():
            self.assertEqual(prof.hover_scale, 1.0)
            self.assertLessEqual(prof.pressed_scale, 1.0)

        host = QWidget()
        host.setAttribute(Qt.WA_DontShowOnScreen, True)
        host.setStyleSheet('QWidget { background: #FFFFFF; }')
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)

        preset = AnimatedPresetCard('balanced', '综合', '原生分辨率与响应速度均衡', detail='1.0x', recommended=True)
        mode_v = AnimatedModeCard('fullscreen', '全屏翻译', '翻译整个屏幕内容', 'vertical')
        mode_h = AnimatedModeCard('region', '选取翻译', '框选区域进行翻译', 'horizontal')
        pri = AnimatedPrimaryButton('开始翻译', variant='primary', radius=14)
        pri.setFixedHeight(50)

        for w in (preset, mode_v, mode_h, pri):
            lay.addWidget(w)

        host.resize(520, 440)
        host.show()
        self.app.processEvents()
        try:
            for card in (preset, mode_v, mode_h):
                card.set_selected(True, animate=False)
                card._hover_p = 1.0
                card._press_p = 0.0
                card.update()
            pri._hover_p = 1.0
            pri._press_p = 0.0
            pri.update()
            self.app.processEvents()

            for card in (preset, mode_v, mode_h):
                own_img = card.grab().toImage()
                cy = own_img.height() // 2
                cx = own_img.width() // 2
                self.assertLessEqual(own_img.pixelColor(0, cy).alpha(), 20)
                self.assertLessEqual(own_img.pixelColor(own_img.width() - 1, cy).alpha(), 20)
                self.assertLessEqual(own_img.pixelColor(cx, 0).alpha(), 20)
                self.assertLessEqual(own_img.pixelColor(cx, own_img.height() - 1).alpha(), 20)

                img = host.grab(card.geometry()).toImage()
                left_outer = img.pixelColor(0, cy)
                right_outer = img.pixelColor(img.width() - 1, cy)
                self.assertGreater(left_outer.red(), 245)
                self.assertGreater(left_outer.blue(), 245)
                self.assertGreater(right_outer.red(), 245)
                self.assertGreater(right_outer.blue(), 245)

                # 边框中心距侧边 3 个逻辑像素，抗锯齿会把线宽分散到相邻像素。
                dpr = img.devicePixelRatio()
                band = range(max(1, round(2 * dpr)), round(4 * dpr) + 1)
                for edge in (0, img.width() - 1):
                    colors = [img.pixelColor(abs(edge - x), cy) for x in band]
                    self.assertGreater(max(c.red() - c.blue() for c in colors), 60)

                top_band = range(max(1, round(2 * dpr)), round(5 * dpr) + 1)
                bot_band = range(max(2, round(3 * dpr)), round(7 * dpr) + 1)
                has_top_bdr = any(
                    img.pixelColor(cx, y).red() > img.pixelColor(cx, y).blue() + 50
                    for y in top_band
                )
                has_bot_bdr = any(
                    img.pixelColor(cx, img.height() - d).red() > img.pixelColor(cx, img.height() - d).blue() + 40
                    for d in bot_band
                )
                self.assertTrue(has_top_bdr)
                self.assertTrue(has_bot_bdr)

            p_img = host.grab(pri.geometry()).toImage()
            p_cy = p_img.height() // 2
            p_x = max(3, round(4 * p_img.devicePixelRatio()))
            self.assertGreater(p_img.pixelColor(0, p_cy).blue(), 245)
            self.assertGreater(p_img.pixelColor(p_img.width() - 1, p_cy).blue(), 245)
            self.assertGreater(p_img.pixelColor(p_x, p_cy).red(), p_img.pixelColor(p_x, p_cy).blue() + 60)
        finally:
            host.close()

    def test_main_window_no_overlap_and_fixed_geometry_across_modes(self):
        from foxo.ui.settings_window import SettingsWindow

        with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
             patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
             patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
             patch('foxo.ui.settings_window.translate_pool.shutdown'), \
             patch('foxo.ui.settings_window.save_config'), \
             patch('foxo.ui.settings_window.SettingsWindow.pick_region'), \
             patch('foxo.ui.settings_window.SettingsWindow.pick_window'):
            win = None
            try:
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.show()
                self.app.processEvents()

                y_region = {}
                y_btn = {}
                for mode in ('fullscreen', 'window', 'region'):
                    win._on_mode_selected(mode, animate=False)
                    self.app.processEvents()
                    self.assertLessEqual(win.card_fullscreen.geometry().bottom() + 4, win.card_region.geometry().top())
                    self.assertLessEqual(win.card_window.geometry().bottom() + 4, win.card_region.geometry().top())
                    self.assertLessEqual(win.card_region.geometry().bottom() + 4, win._action_bar_wrap.geometry().top())
                    self.assertLessEqual(win._action_bar_wrap.geometry().bottom() + 4, win.btn_toggle.geometry().top())
                    y_region[mode] = win.card_region.geometry().y()
                    y_btn[mode] = win.btn_toggle.geometry().y()

                self.assertEqual(len(set(y_region.values())), 1)
                self.assertEqual(len(set(y_btn.values())), 1)
            finally:
                if win is not None:
                    win.close()

    def test_unified_rounded_table_frame_and_foxo_message_dialog(self):
        from PySide6.QtWidgets import QFrame
        table = QTableWidget(5, 2)
        attach_smooth_scroll(table)
        frame = RoundedTableFrame(table)
        frame.setAttribute(Qt.WA_DontShowOnScreen, True)
        frame.resize(320, 180)
        frame.show()
        self.app.processEvents()
        try:
            self.assertEqual(table.frameShape(), QFrame.NoFrame)
            self.assertFalse(frame.grab().isNull())
        finally:
            frame.close()

        win_frame = FoxoRoundedWindowFrame(shadow_margin=18, border_radius=20)
        win_frame.setAttribute(Qt.WA_DontShowOnScreen, True)
        win_frame.resize(260, 180)
        win_frame.show()
        self.app.processEvents()
        try:
            self.assertFalse(win_frame.grab().isNull())
        finally:
            win_frame.close()

        dlg = FoxoMessageDialog(
            icon=QMessageBox.Warning,
            title='Confirm Action',
            text='First line warning\nSecond line details',
            buttons=QMessageBox.Yes | QMessageBox.No,
            default=QMessageBox.No,
        )
        dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
        dlg.show()
        self.app.processEvents()
        try:
            self.assertTrue(dlg._button_map[QMessageBox.No].isDefault())
            self.assertEqual(dlg._button_map[QMessageBox.Yes]._variant, 'danger')
            self.assertFalse(dlg.grab().isNull())
            dlg._on_button_clicked(QMessageBox.Yes)
            self.assertEqual(dlg.result_button(), QMessageBox.Yes)
            dlg._on_cancel_close()
            self.assertEqual(dlg.result_button(), QMessageBox.No)
        finally:
            dlg.close()

    def test_cascade_controller_rapid_cancel_and_headless_window_helpers(self):
        win = QWidget()
        win.setAttribute(Qt.WA_DontShowOnScreen, True)
        lay = QVBoxLayout(win)
        cards = [AnimatedSettingCard() for _ in range(4)]
        for c in cards:
            c.setFixedHeight(40)
            lay.addWidget(c)
        win.show()
        self.app.processEvents()

        ctrl = CascadeEntranceController(win)
        try:
            # 连续快速触发 + 销毁其中一项，不得抛 C++ 已删除异常
            ctrl.animate_targets(cards, force=True)
            self.app.processEvents()
            cards[2].deleteLater()
            ctrl.animate_targets([cards[0], cards[1], cards[3]], force=True)
            self.app.processEvents()
            ctrl.cancel()
            self.app.processEvents()
            for idx in (0, 1, 3):
                self.assertIsNone(cards[idx].graphicsEffect())

            # 无头窗口辅助函数不阻塞且能触发回调
            closed = []
            animate_window_open(win)
            animate_popup_fade_in(win)
            animate_widget_fade_in(cards[0], force=True)
            animate_window_hide(win, on_finished=lambda: closed.append(True))
            self.assertEqual(closed, [True])
            self.assertFalse(win.isVisible())
        finally:
            ctrl.cancel()
            win.close()

    def test_animate_stack_page_transition_headless_and_cleanup(self):
        stack = QStackedWidget()
        stack.setAttribute(Qt.WA_DontShowOnScreen, True)
        stack.resize(320, 200)
        p0 = QLabel('Page 0')
        p1 = QLabel('Page 1')
        stack.addWidget(p0)
        stack.addWidget(p1)
        stack.show()
        self.app.processEvents()
        try:
            # 无头态下应瞬时切换且不挂载覆盖层
            ov = animate_stack_page_transition(stack, 1, direction=1, slide_px=24)
            self.assertIsNone(ov)
            self.assertEqual(stack.currentIndex(), 1)

            # 同索引或越界索引安全返回
            self.assertIsNone(animate_stack_page_transition(stack, 1))
            self.assertIsNone(animate_stack_page_transition(stack, 99))

            # 支持按 QWidget 引用切换
            ov2 = animate_stack_page_transition(stack, p0, direction=-1, slide_px=24)
            self.assertIsNone(ov2)
            self.assertEqual(stack.currentIndex(), 0)

            # 覆盖层组件绘制与防叠压清理逻辑可正常运作
            ov_w = _PageTransitionOverlay(
                stack,
                old_pix=p0.grab(),
                new_pix=p1.grab(),
                direction=1,
                slide_px=24.0,
            )
            ov_w.start(120)
            self.app.processEvents()
            self.assertFalse(ov_w.grab().isNull())
            ov_w.stop_and_cleanup()
            self.app.processEvents()
        finally:
            stack.close()

    def test_page_transition_overlay_clips_bottom_corners_and_resolves_frame_radius(self):
        from foxo.ui.settings_window import SettingsWindow

        stack = QStackedWidget()
        stack.setAttribute(Qt.WA_DontShowOnScreen, True)
        stack.resize(320, 200)
        p0 = QLabel('Page 0')
        p1 = QLabel('Page 1')
        stack.addWidget(p0)
        stack.addWidget(p1)
        stack.show()
        self.app.processEvents()
        try:
            ov = _PageTransitionOverlay(
                stack,
                old_pix=p0.grab(),
                new_pix=p1.grab(),
                direction=1,
                slide_px=24.0,
                bottom_radius=22.0,
            )
            ov.setGeometry(stack.rect())
            ov.show()
            ov._progress = 0.5
            img = ov.grab().toImage()
            w, h = img.width(), img.height()
            self.assertEqual(img.pixelColor(0, h - 1).alpha(), 0)
            self.assertEqual(img.pixelColor(w - 1, h - 1).alpha(), 0)
            self.assertEqual(img.pixelColor(2, 2).alpha(), 255)
            self.assertEqual(img.pixelColor(w // 2, h // 2).alpha(), 255)
            ov.stop_and_cleanup()
            self.app.processEvents()
        finally:
            stack.close()

        # 贴合主窗圆角外框时自动解析 BORDER_RADIUS；存在底部间隔时不裁剪圆角
        with patch('foxo.ui.settings_window.GlobalHotkeyManager') as mock_hk:
            mock_hk.return_value.register_defaults.return_value = {}
            win = SettingsWindow()
            win.setAttribute(Qt.WA_DontShowOnScreen, True)
            win.show()
            self.app.processEvents()
            try:
                self.assertEqual(
                    _resolve_stack_bottom_radius(win._page_stack),
                    float(win._container.BORDER_RADIUS),
                )
            finally:
                win.close()
                self.app.processEvents()

        outer = FoxoRoundedWindowFrame(shadow_margin=18, border_radius=18)
        outer.setAttribute(Qt.WA_DontShowOnScreen, True)
        outer.resize(360, 260)
        outer_lay = QVBoxLayout(outer)
        outer_lay.setContentsMargins(*outer.get_content_margins())
        inner_stack = QStackedWidget()
        inner_stack.addWidget(QLabel('A'))
        footer = QLabel('footer')
        footer.setFixedHeight(28)
        outer_lay.addWidget(inner_stack, 1)
        outer_lay.addWidget(footer)
        outer.show()
        self.app.processEvents()
        try:
            self.assertEqual(_resolve_stack_bottom_radius(inner_stack), 0.0)
        finally:
            outer.close()
            self.app.processEvents()


class TestMotionI18nAndCompliance(unittest.TestCase):
    def test_motion_i18n_keys_and_no_forbidden_fonts_or_emoji(self):
        import glob

        orig_lang = get_language()
        keys = [
            '界面动效',
            '动效强度',
            '轻快',
            '均衡',
            '丰富',
            '调节页面切换、平滑滚动、卡片与按钮的动效丰富度',
            '双击或选中要翻译的游戏窗口',
            '输入关键词筛选窗口...',
            '确定绑定',
        ]
        try:
            with patch('foxo.config.save_config'):
                set_language('en')
                for k in keys:
                    self.assertNotEqual(tr(k), k, f'Missing English translation for: {k}')
        finally:
            with patch('foxo.config.save_config'):
                set_language(orig_lang)

        ui_files = glob.glob(os.path.join(config_mod.PROJECT_ROOT, 'foxo', 'ui', '*.py'))
        self.assertGreaterEqual(len(ui_files), 6)
        for path in ui_files:
            with open(path, 'r', encoding='utf-8') as f:
                src = f.read()
            self.assertNotIn('Microsoft YaHei', src, f'Found copyrighted font in {path}')
            self.assertNotIn('font-family: __UI_FONT__', src, f'Found QSS font override in {path}')
            for ch in src:
                self.assertLess(ord(ch), 0x1F300, f'Unexpected emoji character in {path}: {ch!r}')


class TestRinoLayoutRefactor(unittest.TestCase):
    def test_rino_top_tabs_section_divider_and_setting_card_defaults(self):
        from PySide6.QtWidgets import QApplication, QLabel
        from foxo.ui.widgets import AnimatedSettingCard, RinoTopTabBar, SectionDivider

        app = QApplication.instance() or QApplication([])

        tabs = RinoTopTabBar([('home', '主页'), ('settings', '设置')], current_key='home')
        switched = []
        tabs.changed.connect(switched.append)
        self.assertEqual(tabs.current_key(), 'home')
        tabs.tab_button('settings').click()
        app.processEvents()
        self.assertEqual(tabs.current_key(), 'settings')
        self.assertEqual(switched, ['settings'])

        sec = SectionDivider('基础优化', parent=None)
        self.assertEqual(sec.text(), '基础优化')
        sec.setText('高级选项')
        self.assertEqual(sec.text(), '高级选项')
        extra = QLabel('tag')
        sec.add_right_widget(extra)
        self.assertIs(extra.parentWidget(), sec)

        card = AnimatedSettingCard()
        self.assertFalse(card._show_indicator)

    def test_settings_window_unified_top_nav_and_context_bar(self):
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from foxo.ui.settings_window import SettingsWindow

        app = QApplication.instance() or QApplication([])
        with patch('foxo.ui.settings_window.GlobalHotkeyManager') as mock_hk:
            mock_hk.return_value.register_defaults.return_value = {}
            win = SettingsWindow()
            win.setAttribute(Qt.WA_DontShowOnScreen, True)
            win.show()
            app.processEvents()
            try:
                self.assertEqual(win._main_size, (900, 636))
                self.assertEqual(win._settings_size, (900, 636))
                self.assertEqual(win._top_tabs.current_key(), 'home')
                self.assertIs(win._page_stack.currentWidget(), win._home_page)
                self.assertFalse(win.settings_panel.isVisible())

                # 顶部导航切到设置页再切回主页
                win._top_tabs.tab_button('settings').click()
                app.processEvents()
                self.assertEqual(win._top_tabs.current_key(), 'settings')
                self.assertIs(win._page_stack.currentWidget(), win.settings_panel)
                self.assertTrue(win.settings_panel.isVisible())

                win._top_tabs.tab_button('home').click()
                app.processEvents()
                self.assertEqual(win._top_tabs.current_key(), 'home')
                self.assertIs(win._page_stack.currentWidget(), win._home_page)
                self.assertFalse(win.settings_panel.isVisible())

                # 三种模式下上下文栏均非空展示
                win._on_mode_selected('fullscreen', animate=False)
                app.processEvents()
                self.assertFalse(win._fs_mode_hint.isHidden())
                self.assertTrue(win._win_target_lbl.isHidden())
                self.assertTrue(win.sentence_cb.isHidden())

                win.target_hwnd = 12345
                win._on_mode_selected('window', animate=False)
                app.processEvents()
                self.assertTrue(win._fs_mode_hint.isHidden())
                self.assertFalse(win._win_target_lbl.isHidden())
                self.assertFalse(win.btn_reselect_window.isHidden())

                win.region = (10, 10, 200, 100)
                win._on_mode_selected('region', animate=False)
                app.processEvents()
                self.assertFalse(win.sentence_cb.isHidden())
                self.assertFalse(win.btn_reselect_region.isHidden())
            finally:
                win.close()
                app.processEvents()

    def test_attach_smooth_scroll_replaces_both_vertical_and_horizontal_scrollbars(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QListWidget
        from foxo.ui.motion import AnimatedScrollBar, attach_smooth_scroll

        app = QApplication.instance() or QApplication([])
        lw = QListWidget()
        attach_smooth_scroll(lw)
        self.assertIsInstance(lw.verticalScrollBar(), AnimatedScrollBar)
        self.assertEqual(lw.verticalScrollBar().orientation(), Qt.Vertical)
        self.assertIsInstance(lw.horizontalScrollBar(), AnimatedScrollBar)
        self.assertEqual(lw.horizontalScrollBar().orientation(), Qt.Horizontal)
        lw.close()
        app.processEvents()


if __name__ == '__main__':
    unittest.main()
