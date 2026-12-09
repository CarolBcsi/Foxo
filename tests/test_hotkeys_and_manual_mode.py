"""自动翻译与按键翻译互斥激活、单页按键翻译及自定义快捷键页单元测试"""

import json
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from foxo import config as config_mod
from foxo import hotkey as hotkey_mod
from foxo import worker as worker_mod
from foxo.config import DEFAULT_CONFIG, DEFAULT_HOTKEYS, config
from foxo.hotkey import (
    HOTKEY_ID_CLIPBOARD_TRANSLATE,
    HOTKEY_ID_FORCE_REFRESH,
    HOTKEY_ID_MANUAL_TRANSLATE,
    HOTKEY_ID_TOGGLE_TRANSLATE,
    GlobalHotkeyManager,
    normalize_hotkey,
    parse_hotkey,
    qt_key_event_to_hotkey,
)
from foxo.i18n import get_language, set_language, tr
from foxo.ui.settings_window import SettingsWindow
from foxo.ui.widgets import HotkeyCaptureButton


class TestHotkeyParserAndManager(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])

    def test_default_config_hotkeys_and_load_validation(self):
        self.assertNotIn('trigger_mode', DEFAULT_CONFIG)
        self.assertEqual(DEFAULT_CONFIG['hotkeys'], DEFAULT_HOTKEYS)
        self.assertEqual(
            set(DEFAULT_HOTKEYS.keys()),
            {'toggle_translate', 'force_refresh', 'manual_translate', 'clipboard_translate'},
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'trigger_mode': 'manual',
                    'hotkeys': {
                        'manual_translate': '  Alt+T  ',
                        'toggle_overlay': 'F7',
                        'clipboard_translate': '',
                        'force_refresh': 123,
                    },
                }, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded = config_mod.load_config()
            self.assertNotIn('trigger_mode', loaded)
            self.assertNotIn('toggle_overlay', loaded['hotkeys'])
            self.assertEqual(loaded['hotkeys']['manual_translate'], 'Alt+T')
            self.assertEqual(loaded['hotkeys']['clipboard_translate'], '')
            self.assertEqual(loaded['hotkeys']['force_refresh'], DEFAULT_HOTKEYS['force_refresh'])
            self.assertEqual(loaded['hotkeys']['toggle_translate'], DEFAULT_HOTKEYS['toggle_translate'])

    def test_parse_normalize_and_qt_key_event_to_hotkey(self):
        self.assertEqual(parse_hotkey('f9'), (0, 0x78, 'F9'))
        self.assertEqual(parse_hotkey('shift+alt+ctrl+t'), (0x0002 | 0x0001 | 0x0004, ord('T'), 'Ctrl+Alt+Shift+T'))
        self.assertEqual(parse_hotkey('ctrl+num+'), (0x0002, 0x6B, 'Ctrl+Num+'))
        self.assertEqual(parse_hotkey('`'), (0, 0xC0, '`'))
        self.assertEqual(normalize_hotkey('  Home '), 'Home')
        self.assertIsNone(parse_hotkey(''))
        self.assertIsNone(parse_hotkey('Esc'))
        self.assertIsNone(parse_hotkey('Ctrl'))
        self.assertIsNone(parse_hotkey('Ctrl+'))

        self.assertEqual(qt_key_event_to_hotkey(Qt.Key_F9, Qt.NoModifier), 'F9')
        self.assertEqual(
            qt_key_event_to_hotkey(Qt.Key_T, Qt.ControlModifier | Qt.ShiftModifier),
            'Ctrl+Shift+T',
        )
        self.assertEqual(
            qt_key_event_to_hotkey(Qt.Key_1, Qt.KeypadModifier),
            'Num1',
        )
        self.assertEqual(
            qt_key_event_to_hotkey(Qt.Key_Exclam, Qt.ShiftModifier, native_vk=0x31),
            'Shift+1',
        )
        self.assertEqual(
            qt_key_event_to_hotkey(Qt.Key_Exclam, Qt.ShiftModifier, native_vk=0),
            'Shift+1',
        )
        self.assertIsNone(qt_key_event_to_hotkey(Qt.Key_Control, Qt.ControlModifier))
        self.assertIsNone(qt_key_event_to_hotkey(Qt.Key_Escape, Qt.NoModifier))

    def test_global_hotkey_manager_apply_conflict_suspend_resume_and_signals(self):
        mgr = GlobalHotkeyManager()
        reg_calls = []
        unreg_calls = []

        def fake_register(_hwnd, hk_id, mods, vk):
            reg_calls.append((hk_id, mods, vk))
            return 0 if vk == ord('Z') else 1

        def fake_unregister(_hwnd, hk_id):
            unreg_calls.append(hk_id)
            return 1

        with patch.object(hotkey_mod.user32, 'RegisterHotKey', side_effect=fake_register), \
             patch.object(hotkey_mod.user32, 'UnregisterHotKey', side_effect=fake_unregister):
            status = mgr.apply_bindings({
                'toggle_translate': 'F6',
                'clipboard_translate': 'f6',
                'force_refresh': '',
                'manual_translate': 'Alt+Z',
            })
            self.assertEqual(status['toggle_translate'], (True, ''))
            self.assertEqual(status['clipboard_translate'], (False, 'conflict'))
            self.assertEqual(status['force_refresh'], (True, 'unbound'))
            self.assertEqual(status['manual_translate'], (False, 'occupied'))
            self.assertEqual(mgr.get_binding('toggle_translate'), 'F6')

            mgr.suspend()
            self.assertIn(HOTKEY_ID_TOGGLE_TRANSLATE, unreg_calls)
            before_cnt = len(reg_calls)
            mgr.apply_bindings(DEFAULT_HOTKEYS)
            self.assertEqual(len(reg_calls), before_cnt)

            mgr.resume()
            self.assertGreater(len(reg_calls), before_cnt)
            self.assertEqual(mgr.get_binding('manual_translate'), 'F9')

            fired = []
            mgr.toggle_translate.connect(lambda: fired.append('toggle'))
            mgr.force_refresh.connect(lambda: fired.append('refresh'))
            mgr.manual_translate.connect(lambda: fired.append('manual'))
            mgr.clipboard_translate.connect(lambda: fired.append('clipboard'))

            for hk_id in (
                HOTKEY_ID_TOGGLE_TRANSLATE,
                HOTKEY_ID_FORCE_REFRESH,
                HOTKEY_ID_MANUAL_TRANSLATE,
                HOTKEY_ID_CLIPBOARD_TRANSLATE,
            ):
                mgr._on_hotkey_id(hk_id)
            self.assertEqual(fired, ['toggle', 'refresh', 'manual', 'clipboard'])
            mgr.unregister_all()

    def test_global_hotkey_manager_async_poll_fallback_and_dedup(self):
        mgr = GlobalHotkeyManager()
        key_state = {}

        def fake_get_async_key_state(vk):
            return -32768 if key_state.get(int(vk), False) else 0

        try:
            with patch.object(hotkey_mod.user32, 'RegisterHotKey', return_value=1), \
                 patch.object(hotkey_mod.user32, 'UnregisterHotKey', return_value=1), \
                 patch.object(hotkey_mod.user32, 'GetAsyncKeyState', side_effect=fake_get_async_key_state):
                mgr.apply_bindings({
                    'toggle_translate': 'F6',
                    'force_refresh': '',
                    'manual_translate': 'Alt+K',
                })
                fired = []
                mgr.toggle_translate.connect(lambda: fired.append('toggle'))
                mgr.manual_translate.connect(lambda: fired.append('manual'))

                # 1) 仅按 K 不按 Alt 不应触发 Alt+K；按下 Alt+K 边沿触发一次；持续按住不重复触发
                key_state[ord('K')] = True
                mgr._poll_async_hotkeys()
                self.assertEqual(fired, [])

                key_state[hotkey_mod.VK_MENU] = True
                mgr._poll_async_hotkeys()
                mgr._poll_async_hotkeys()
                self.assertEqual(fired, ['manual'])

                # 2) 短时间窗口内 WM_HOTKEY 与轮询交叉去重不重复触发
                mgr._on_hotkey_id(HOTKEY_ID_MANUAL_TRANSLATE)
                self.assertEqual(fired, ['manual'])

                # 先收到 WM_HOTKEY 的按键，同帧轮询也不再重复触发
                key_state.clear()
                mgr._poll_async_hotkeys()
                mgr._on_hotkey_id(HOTKEY_ID_TOGGLE_TRANSLATE)
                key_state[hotkey_mod.VK_F6] = True
                mgr._poll_async_hotkeys()
                self.assertEqual(fired, ['manual', 'toggle'])

                # 3) suspend/resume 按当前按键状态初始化，不因按键保持或松开误触发
                mgr.suspend()
                mgr.resume()
                mgr._poll_async_hotkeys()
                self.assertEqual(fired, ['manual', 'toggle'])
        finally:
            mgr.unregister_all()


class TestSingleShotWorkerAndMutualExclusion(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self._orig_hotkeys = dict(config.get('hotkeys') or DEFAULT_HOTKEYS)
        self._orig_trans_mode = config.get('translation_mode', 'online')
        self._orig_source = config.get('translation_source', 'ai')
        self._orig_ai = dict(config.get('ai') or {})
        self._orig_cache = config.get('enable_cache', True)
        self._orig_pack = config.get('active_game_pack', 'azur_promilia')
        self._orig_temp = config.get('temporal_confirm_frames', 1)
        self._orig_inc = config.get('enable_incremental_ocr', True)
        worker_mod.reset_dedup_state()

    def tearDown(self):
        config['hotkeys'] = self._orig_hotkeys
        config['translation_mode'] = self._orig_trans_mode
        config['translation_source'] = self._orig_source
        config['ai'] = self._orig_ai
        config['enable_cache'] = self._orig_cache
        config['active_game_pack'] = self._orig_pack
        config['temporal_confirm_frames'] = self._orig_temp
        config['enable_incremental_ocr'] = self._orig_inc
        worker_mod.reset_dedup_state()

    def test_worker_single_shot_skips_scene_change_watch_and_supports_abort(self):
        config['ai'] = {'base_url': 'https://api.example.com/v1', 'api_key': 'sk-test', 'model': 'm'}
        config['enable_cache'] = False
        config['active_game_pack'] = 'none'
        config['temporal_confirm_frames'] = 1
        config['enable_incremental_ocr'] = False

        ocr_res = [([[50, 40], [260, 40], [260, 72], [50, 72]], '未登録の長いテスト文章', 0.96)]
        frame = np.full((360, 480, 3), 40, dtype=np.uint8)
        emitted = []
        rechecks = []
        done_cnt = [0]

        def slow_ai_chunk(chunk, *_a, on_item=None, cancel_event=None, **_kw):
            time.sleep(0.18)
            if cancel_event is not None and cancel_event.is_set():
                return {}, 'cancelled'
            if on_item is not None:
                for oi, _txt in chunk:
                    on_item(oi, '未注册的长测试文本')
            return {oi: '未注册的长测试文本' for oi, _txt in chunk}, ''

        w = worker_mod.TranslationWorker(
            'ja', 'zh-CN', mode='fullscreen', provider='ai',
            initial_frame=frame, force_refresh=True, local_only=False, single_shot=True,
        )
        w.result_ready.connect(lambda _b, t, _s: emitted.append(t))
        w.recheck_needed.connect(lambda: rechecks.append(True))
        w.batch_done.connect(lambda: done_cnt.__setitem__(0, done_cnt[0] + 1))

        with patch.object(worker_mod, '_HAS_DXGI', False), \
             patch.object(worker_mod, '_HAS_CACHE', False), \
             patch.object(worker_mod, '_should_use_winrt', return_value=True), \
             patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr_res, 1.0)), \
             patch.object(worker_mod, 'lookup_glossary_exact', return_value=None), \
             patch.object(w, '_safe_capture_fullscreen', return_value=frame), \
             patch.object(w, '_grab_check_frame', side_effect=AssertionError('single_shot should not watch frame')), \
             patch('foxo.translation.translate_ai_chunk', side_effect=slow_ai_chunk):
            w.run()

        self.assertEqual(emitted, ['未注册的长测试文本'])
        self.assertEqual(rechecks, [])
        self.assertEqual(done_cnt[0], 1)

        # abort 依然可立即中断 single_shot 请求
        worker_mod.reset_dedup_state()
        started = threading.Event()

        def cancellable_ai(chunk, *_a, cancel_event=None, **_kw):
            started.set()
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                if cancel_event is not None and cancel_event.is_set():
                    return {}, 'cancelled'
                time.sleep(0.02)
            return {}, 'timeout'

        w2 = worker_mod.TranslationWorker(
            'ja', 'zh-CN', mode='fullscreen', provider='ai',
            initial_frame=frame, force_refresh=True, local_only=False, single_shot=True,
        )
        emitted2 = []
        w2.result_ready.connect(lambda _b, t, _s: emitted2.append(t))
        with patch.object(worker_mod, '_HAS_DXGI', False), \
             patch.object(worker_mod, '_HAS_CACHE', False), \
             patch.object(worker_mod, '_should_use_winrt', return_value=True), \
             patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr_res, 1.0)), \
             patch.object(worker_mod, 'lookup_glossary_exact', return_value=None), \
             patch.object(w2, '_safe_capture_fullscreen', return_value=frame), \
             patch('foxo.translation.translate_ai_chunk', side_effect=cancellable_ai):
            th = threading.Thread(target=w2.run)
            th.start()
            self.assertTrue(started.wait(1.0))
            w2.abort()
            th.join(1.5)
            self.assertFalse(th.is_alive())
        self.assertEqual(emitted2, [])

    def test_auto_and_hotkey_mutual_exclusion_and_hotkeys_tab(self):
        config['hotkeys'] = dict(DEFAULT_HOTKEYS)
        config['translation_mode'] = 'local'
        win = None
        with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults',
                   return_value={k: (True, '') for k in DEFAULT_HOTKEYS}), \
             patch('foxo.ui.settings_window.GlobalHotkeyManager.apply_bindings',
                   return_value={k: (True, '') for k in DEFAULT_HOTKEYS}) as mock_apply, \
             patch('foxo.ui.settings_window.GlobalHotkeyManager.suspend') as mock_suspend, \
             patch('foxo.ui.settings_window.GlobalHotkeyManager.resume') as mock_resume, \
             patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
             patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
             patch('foxo.ui.settings_window.translate_pool.shutdown'), \
             patch('foxo.ui.settings_window.save_config'):
            try:
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.show()
                self.app.processEvents()

                # 主窗口已无自动/按键开关控件，保持原有方向条布局且不挤压
                self.assertFalse(hasattr(win, 'trigger_mode_seg'))
                self.assertGreaterEqual(win.height(), win._container.minimumSizeHint().height())

                # 1. 初始未启动自动翻译（running=False）：按键翻译激活
                self.assertFalse(win.running)
                self.assertTrue(win._tray_act_manual.isEnabled())

                dispatched = []

                def fake_dispatch(**kwargs):
                    dispatched.append(dict(kwargs))

                # 首按 F9：仅单次派发 single_shot=True
                with patch.object(win, 'dispatch_worker', side_effect=fake_dispatch):
                    win.trigger_manual_page_translation()
                self.assertEqual(len(dispatched), 1)
                self.assertTrue(dispatched[0]['force_refresh'])
                self.assertTrue(dispatched[0]['single_shot'])
                self.assertTrue(win._manual_page_active)

                # 模拟收到当前页译文并完成批次
                win.on_batch_start(1)
                win.on_result_ready([[100, 100], [260, 100], [260, 130], [100, 130]], '新游戏')
                win.on_batch_done()
                self.assertTrue(win._manual_page_active)
                self.assertEqual(len(win.overlay.labels), 1)
                self.assertIn('F9', win.status_label.text())

                # 再按一次 F9：关闭当前页译文且不弹出主窗口
                win.trigger_manual_page_translation()
                self.app.processEvents()
                self.assertFalse(win._manual_page_active)
                self.assertEqual(len(win.overlay.labels), 0)
                self.assertFalse(win.isVisible())

                # 空结果自动重置 _manual_page_active 以便下次按键直接翻译新画面
                with patch.object(win, 'dispatch_worker', side_effect=fake_dispatch):
                    win.trigger_manual_page_translation()
                self.assertTrue(win._manual_page_active)
                win.on_batch_start(0)
                win.on_batch_done()
                self.assertFalse(win._manual_page_active)

                # 单页译文显示期间开启自动翻译：清理单页状态并切入自动翻译
                with patch.object(win, 'dispatch_worker', side_effect=fake_dispatch):
                    win.trigger_manual_page_translation()
                win.on_batch_start(1)
                win.on_result_ready([[100, 100], [260, 100], [260, 130], [100, 130]], '单页译文')
                win.on_batch_done()
                self.assertTrue(win._manual_page_active)

                with patch.object(win, 'check_and_dispatch') as mock_chk:
                    win.start_translation()
                    self.app.processEvents()
                    mock_chk.assert_called_once()
                self.assertTrue(win.running)
                self.assertFalse(win._manual_page_active)
                self.assertIsNotNone(win.timer)
                self.assertTrue(win.timer.isActive())
                self.assertFalse(win._tray_act_manual.isEnabled())

                # 2. 自动翻译运行期间：按键翻译彻底失效
                dispatched.clear()
                with patch.object(win, 'dispatch_worker', side_effect=fake_dispatch):
                    win.trigger_manual_page_translation()
                self.assertEqual(dispatched, [])
                self.assertFalse(win._manual_page_active)

                # 3. 关闭自动翻译：按键翻译重新激活
                win.stop_translation()
                self.app.processEvents()
                self.assertFalse(win.running)
                self.assertTrue(win._tray_act_manual.isEnabled())

                with patch.object(win, 'dispatch_worker', side_effect=fake_dispatch):
                    win.trigger_manual_page_translation()
                self.assertEqual(len(dispatched), 1)
                self.assertTrue(win._manual_page_active)
                win.trigger_manual_page_translation()
                self.assertFalse(win._manual_page_active)

                # 3.5 window 模式下点击单页翻译时也应隐藏主窗口避免遮挡游戏窗
                win.mode = 'window'
                win.target_hwnd = 12345
                win.show()
                self.app.processEvents()
                dispatched.clear()
                with patch('foxo.ui.settings_window.is_window_valid', return_value=True), \
                     patch.object(win, 'dispatch_worker', side_effect=fake_dispatch):
                    win.trigger_manual_page_translation()
                self.assertFalse(win.isVisible())
                self.assertEqual(len(dispatched), 1)
                win.trigger_manual_page_translation()
                win.mode = 'fullscreen'
                win.target_hwnd = None

                # 4. 独立快捷键设置页：无触发开关，仅 4 项快捷键，简约/专业模式均不挤压
                win.show()
                win.resize(*win._settings_size)
                win.settings_panel.setGeometry(win._panel_rect_for_size(win.width(), win.height()))
                win.settings_panel.show()
                for smode in ('simple', 'pro'):
                    win.settings_panel.set_settings_mode(smode, animate=False)
                    win.settings_panel._switch_tab('hotkeys')
                    self.app.processEvents()
                    cf = win.settings_panel._content_frame
                    self.assertGreaterEqual(cf.height(), cf.minimumSizeHint().height())
                    self.assertIn('hotkeys', win.settings_panel._nav_buttons)
                    self.assertEqual(
                        set(win.settings_panel._hotkey_rows.keys()),
                        {'toggle_translate', 'manual_translate', 'force_refresh', 'clipboard_translate'},
                    )
                    self.assertNotIn('toggle_overlay', win._home_hotkey_badges)

                manual_btn = win.settings_panel._hotkey_rows['manual_translate']['btn']
                self.assertIsInstance(manual_btn, HotkeyCaptureButton)
                self.assertEqual(manual_btn.hotkey(), 'F9')

                # Esc 取消录音不改变按键且恢复热键监听
                manual_btn.start_recording()
                self.assertEqual(mock_suspend.call_count, 1)
                esc_ev = QKeyEvent(QEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier)
                QApplication.sendEvent(manual_btn, esc_ev)
                self.assertFalse(manual_btn.is_recording())
                self.assertEqual(manual_btn.hotkey(), 'F9')
                self.assertEqual(mock_resume.call_count, 1)

                # 录制新快捷键 Alt+K
                manual_btn.start_recording()
                key_ev = QKeyEvent(QEvent.KeyPress, Qt.Key_K, Qt.AltModifier)
                QApplication.sendEvent(manual_btn, key_ev)
                self.assertEqual(manual_btn.hotkey(), 'Alt+K')
                self.assertEqual(config['hotkeys']['manual_translate'], 'Alt+K')
                self.assertGreaterEqual(mock_apply.call_count, 1)
                self.assertIn('Alt+K', win.sf_hint.text())
                self.assertEqual(win._tray_act_manual._shortcut, 'Alt+K')

                # 尝试录成已占用的 F6：冲突拒绝并回退原值
                manual_btn.start_recording()
                dup_ev = QKeyEvent(QEvent.KeyPress, Qt.Key_F6, Qt.NoModifier)
                QApplication.sendEvent(manual_btn, dup_ev)
                self.assertEqual(manual_btn.hotkey(), 'Alt+K')
                self.assertEqual(config['hotkeys']['manual_translate'], 'Alt+K')
                self.assertTrue(win.settings_panel._hotkey_rows['manual_translate']['status_lbl'].isVisible())

                # 清除与恢复默认
                win.settings_panel._hotkey_rows['manual_translate']['clear_btn'].click()
                self.assertEqual(manual_btn.hotkey(), '')
                self.assertEqual(config['hotkeys']['manual_translate'], '')
                self.assertEqual(win._tray_act_manual._shortcut, '')

                win.settings_panel._reset_hotkeys_btn.click()
                self.assertEqual(config['hotkeys'], DEFAULT_HOTKEYS)
                self.assertEqual(manual_btn.hotkey(), 'F9')
                self.assertEqual(win._tray_act_manual._shortcut, 'F9')
            finally:
                if win is not None:
                    win.close()

    def test_hotkey_and_manual_mode_i18n_keys(self):
        orig_lang = get_language()
        keys = [
            '请按下按键...',
            '未设置',
            '调整原位覆盖层外观、边距与位置容差',
            '调整原位覆盖层外观、字号与界面动效',
            '自定义全局快捷键；开启自动翻译时按键翻译失效，关闭后按键翻译激活',
            '开始 / 停止自动翻译',
            '开启或关闭自动持续翻译；自动翻译运行期间按键翻译失效',
            '按键翻译（单页）',
            '关闭自动翻译时激活：按一次仅翻译当前页，再按一次关闭本页译文',
            '强制刷新当前画面',
            '立即忽略缓存帧差并重新识别翻译当前屏幕',
            '全局快捷键',
            '恢复默认快捷键',
            '清除',
            '与「{name}」快捷键冲突，请换一个按键',
            '注册失败：可能已被其他程序占用',
            '与其他快捷键冲突',
            '无效按键组合',
            '{toggle} 自动 · {refresh} 刷新 · {manual} 单页',
            '开始/停止自动翻译：{toggle}\n按键翻译（关闭自动时激活）：{manual}\n强制刷新：{refresh}\n剪贴板翻译：{clipboard}',
            '单页翻译',
            '关闭本页译文',
            '按键翻译本页',
            '请先选择要翻译的游戏窗口',
            '请先框选要翻译的区域',
            '已关闭本页译文',
            '按键翻译本页中...',
            '本页已翻译 · 再按 {key} 关闭',
            '管理员重启',
            '以管理员身份重启',
            '若游戏以管理员权限运行，请点击此处以管理员身份重启 Foxo，否则游戏前台快捷键会被系统拦截',
            '需要管理员权限',
            '检测到「{title}」正以管理员权限运行。\n\nWindows 系统会拦截普通权限程序在高权限游戏前台时的全局快捷键（如单页翻译）。是否立即以管理员身份重启 Foxo？',
            '已取消管理员重启',
        ]
        try:
            with patch('foxo.config.save_config'):
                set_language('en')
                for k in keys:
                    self.assertNotEqual(tr(k), k, f'Missing English translation for: {k}')
        finally:
            with patch('foxo.config.save_config'):
                set_language(orig_lang)


if __name__ == '__main__':
    unittest.main()
