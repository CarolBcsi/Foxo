"""设置页简约/专业模式切换单元测试"""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from foxo import config as config_mod
from foxo.config import DEFAULT_CONFIG, config
from foxo.i18n import get_language, set_language, tr
from foxo.ui.settings_window import SettingsPanel, SettingsWindow
from foxo.ui.widgets import AnimatedToggleSwitch, NoWheelSlider


class TestSettingsSimpleAndProMode(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self._orig_settings_mode = config.get('settings_mode', 'simple')
        self._orig_source = config.get('translation_source', 'ai')
        self._orig_ai = dict(config.get('ai') or {})
        self._orig_recording = bool(config.get('allow_screen_recording', False))
        self._orig_log_max_files = int(config.get('log_max_files', 10))

    def tearDown(self):
        config['settings_mode'] = self._orig_settings_mode
        config['translation_source'] = self._orig_source
        config['ai'] = self._orig_ai
        config['allow_screen_recording'] = self._orig_recording
        config['log_max_files'] = self._orig_log_max_files

    def test_default_settings_mode_and_load_config_validation(self):
        self.assertEqual(DEFAULT_CONFIG['settings_mode'], 'simple')
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({'settings_mode': 'invalid_value'}, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded = config_mod.load_config()
            self.assertEqual(loaded['settings_mode'], 'simple')

            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({'settings_mode': 'pro'}, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded_pro = config_mod.load_config()
            self.assertEqual(loaded_pro['settings_mode'], 'pro')

    def test_mode_toggle_position_and_tab_visibility(self):
        config['settings_mode'] = 'simple'
        config['translation_source'] = 'ai'
        panel = None
        try:
            with patch('foxo.ui.settings_window.save_config') as mock_save:
                panel = SettingsPanel(logo_icon=QIcon())

                mode_idx = panel._nav_layout.indexOf(panel._mode_seg_control)
                reset_idx = panel._nav_layout.indexOf(panel._reset_btn)
                self.assertGreaterEqual(mode_idx, 0)
                self.assertGreater(reset_idx, mode_idx)
                self.assertEqual(panel._mode_seg_control.current_key(), 'simple')

                # 简约模式：翻译源（AI）保留极速并发开关、隐藏底层双开关，保留预设/输入/词库包
                panel._switch_tab('provider')
                self.app.processEvents()
                self.assertEqual(len(panel.api_container.findChildren(AnimatedToggleSwitch)), 1)
                self.assertEqual(len(panel.api_container.findChildren(NoWheelSlider)), 0)
                presets = getattr(panel, '_ai_preset_rows', getattr(panel, '_ai_preset_buttons', {}))
                self.assertGreater(len(presets), 0)
                self.assertIsNotNone(panel._ai_url_edit)

                # 简约模式：界面页仅保留不透明度与字号比例 2 个滑块
                panel._switch_tab('ui')
                self.app.processEvents()
                self.assertEqual(len(panel._content_frame.findChildren(NoWheelSlider)), 2)
                self.assertEqual(len(panel._content_frame.findChildren(AnimatedToggleSwitch)), 3)

                # 简约模式：性能页隐藏全部 22 个微调滑块，仅保留 3 个常用开关（DirectML + 缓存 + 过滤）
                panel._switch_tab('perf')
                self.app.processEvents()
                self.assertEqual(len(panel._content_frame.findChildren(NoWheelSlider)), 0)
                self.assertEqual(len(panel._content_frame.findChildren(AnimatedToggleSwitch)), 3)

                # 切换至专业模式：持久化并立即展开全部选项
                panel.set_settings_mode('pro', animate=False)
                self.app.processEvents()
                self.assertEqual(config['settings_mode'], 'pro')
                self.assertEqual(panel._mode_seg_control.current_key(), 'pro')
                self.assertGreaterEqual(mock_save.call_count, 1)
                self.assertEqual(len(panel._content_frame.findChildren(NoWheelSlider)), 22)

                panel._switch_tab('ui')
                self.app.processEvents()
                self.assertEqual(len(panel._content_frame.findChildren(NoWheelSlider)), 7)

                panel._switch_tab('provider')
                self.app.processEvents()
                self.assertEqual(len(panel.api_container.findChildren(AnimatedToggleSwitch)), 3)
                self.assertEqual(len(panel.api_container.findChildren(NoWheelSlider)), 2)

                # 切回简约模式：立即折叠并持久化
                panel.set_settings_mode('simple', animate=False)
                self.app.processEvents()
                self.assertEqual(config['settings_mode'], 'simple')
                self.assertEqual(panel._mode_seg_control.current_key(), 'simple')
                self.assertEqual(len(panel.api_container.findChildren(AnimatedToggleSwitch)), 1)
        finally:
            if panel is not None:
                panel.close()

    def test_tabs_never_crush_in_both_modes(self):
        config['translation_source'] = 'ai'
        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'):
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.show()
                win.resize(*win._settings_size)
                win.settings_panel.setGeometry(win._panel_rect_for_size(win.width(), win.height()))
                win.settings_panel.show()
                self.app.processEvents()

                for mode in ('simple', 'pro'):
                    win.settings_panel.set_settings_mode(mode, animate=False)
                    tabs = ('provider', 'packs', 'ui', 'perf', 'about', 'developer') if mode == 'pro' else ('provider', 'packs', 'ui', 'perf', 'about')
                    for tab in tabs:
                        win.settings_panel._switch_tab(tab)
                        self.app.processEvents()
                        cf = win.settings_panel._content_frame
                        self.assertGreaterEqual(
                            cf.height(),
                            cf.minimumSizeHint().height(),
                            f'Mode {mode} tab {tab} crushed: {cf.height()} < {cf.minimumSizeHint().height()}',
                        )
                    self.assertNotIn('general', win.settings_panel._nav_buttons)
        finally:
            if win is not None:
                win.close()

    def test_new_i18n_keys_have_english_translations(self):
        orig_lang = get_language()
        keys = [
            '简约',
            '专业',
            '切换设置模式：简约模式仅保留常用设置，专业模式显示全部底层参数',
            '常用引擎设置',
            '默认配置已针对主流游戏优化；仅在出现黑屏或识别异常时调整引擎。',
            '选择常用截屏与 OCR 引擎，更多底层参数请切换至专业模式',
            '调整原位覆盖层外观、字号与全局热键说明',
            '当前为简约模式，已内置《蓝色星原》最优默认参数并隐藏底层微调项；如需精细调节，请在左下角切换至「专业」模式。',
            '简约模式已隐藏圆角、边距与位置容差等微调项，可在左下角切换至「专业」模式调节。',
            '恢复默认',
            'AI 高并发极速模式',
            'AI 最大并发数',
            '极速模式每批条数',
            '显卡加速 OCR (DirectML)',
            '日文 PP-OCRv4 轻量模型',
            '下载日文模型 (9.3MB)',
            '开发者',
            '录屏演示模式、调试信息与恢复出厂配置',
            '录屏与演示',
            '允许录屏（演示模式）',
            '关闭覆盖层防截屏保护以便 OBS 等录屏软件采集，同时自动改用 Windows 窗口级独立抓取避免自捕获闪烁（建议游戏窗口化或无边框全屏）',
            '开启允许录屏（演示模式）',
            '提示：当前环境未检测到 windows-capture 组件，开启后将无法使用 WGC 窗口级独立抓取，自动翻译可能出现自捕获闪烁。',
            '允许录屏（演示模式）: 已开启',
            '允许录屏（演示模式）: 未开启',
            '录屏演示模式、日志导出、调试信息与恢复出厂配置',
            '运行日志',
            '日志文件数量上限',
            '{v} 个',
            '超过上限时自动删除最早的日志文件（单文件上限 2 MB），避免长期运行占用过多空间',
            '当前日志：{count} 个文件 / {size}',
            '当前日志：不可用',
            '导出日志',
            '打开目录',
            '清空日志',
            '导出运行日志',
            '日志导出成功',
            '日志导出失败',
            '打开日志目录失败',
            '确认清空日志？',
            '将删除所有历史运行日志文件，仅保留当前会话的空白日志。是否继续？',
            '配置 AI 兼容接口与快捷预设',
            '正在请求翻译接口...',
        ]
        try:
            with patch('foxo.config.save_config'):
                set_language('en')
                for k in keys:
                    self.assertNotEqual(tr(k), k, f'Missing English translation for: {k}')
        finally:
            with patch('foxo.config.save_config'):
                set_language(orig_lang)

    def test_developer_tab_visibility_and_recording_mode_confirm(self):
        self.assertFalse(DEFAULT_CONFIG['allow_screen_recording'])
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({'allow_screen_recording': True}, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded = config_mod.load_config()
            self.assertTrue(loaded['allow_screen_recording'])

        config['settings_mode'] = 'simple'
        config['allow_screen_recording'] = False
        panel = None
        try:
            with patch('foxo.ui.settings_window.save_config'):
                panel = SettingsPanel(logo_icon=QIcon())
                self.assertIn('developer', panel._nav_buttons)
                self.assertTrue(panel._nav_buttons['developer'].isHidden())

                # 开启专业模式：显示开发者导航页
                panel.set_settings_mode('pro', animate=False)
                self.app.processEvents()
                self.assertFalse(panel._nav_buttons['developer'].isHidden())

                panel._switch_tab('developer')
                self.app.processEvents()
                sw = panel._recording_mode_switch
                self.assertIsNotNone(sw)
                self.assertFalse(sw.isChecked())

                emitted = []
                panel.recording_mode_changed.connect(lambda v: emitted.append(bool(v)))

                # 开启时弹窗提醒：点「否」回滚开关且不改配置
                with patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.No) as mock_box:
                    sw.setChecked(True)
                    self.app.processEvents()
                mock_box.assert_called_once()
                self.assertFalse(sw.isChecked())
                self.assertFalse(config['allow_screen_recording'])
                self.assertEqual(emitted, [])

                # 点「是」确认开启：保存配置并发射信号
                with patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.Yes) as mock_box:
                    sw.setChecked(True)
                    self.app.processEvents()
                mock_box.assert_called_once()
                self.assertTrue(sw.isChecked())
                self.assertTrue(config['allow_screen_recording'])
                self.assertEqual(emitted, [True])

                # 关闭时无需弹窗，直接保存并发射信号
                with patch('foxo.ui.settings_window._show_message_box') as mock_box:
                    sw.setChecked(False)
                    self.app.processEvents()
                mock_box.assert_not_called()
                self.assertFalse(config['allow_screen_recording'])
                self.assertEqual(emitted, [True, False])

                # 切回简约模式：隐藏开发者页并从 developer 回退至 provider
                panel.set_settings_mode('simple', animate=False)
                self.app.processEvents()
                self.assertTrue(panel._nav_buttons['developer'].isHidden())
                self.assertEqual(panel._current_tab, 'provider')
        finally:
            if panel is not None:
                panel.close()

    def test_recording_mode_overlay_affinity_and_wgc_gate(self):
        import numpy as np
        from foxo import wgc_capture as wc
        from foxo.ui.overlay import TranslationOverlay

        # 1) WGC 基础转换与区域裁剪 + 假句柄安全回退
        self.assertEqual(wc.capture_window_wgc_ex(12345, (0, 0, 100, 100)), ('fallback', None))
        bgra = np.zeros((120, 220, 4), dtype=np.uint8)
        bgra[:, :, 0] = 255
        bgra[10:110, 10:210, 0] = 0
        bgra[10:110, 10:210, 2] = 255
        rgb = wc._bgra_to_rgb(bgra)
        self.assertEqual(rgb[0, 0].tolist(), [0, 0, 255])
        with patch.object(wc, '_get_raw_rects', return_value=[(100, 100, 200, 100), (90, 90, 220, 120)]):
            cropped = wc._align_frame_to_rect(rgb, 999, (100, 100, 200, 100))
        self.assertEqual(cropped.shape, (100, 200, 3))
        self.assertEqual(cropped[0, 0].tolist(), [255, 0, 0])

        full_rgb = np.zeros((300, 400, 3), dtype=np.uint8)
        full_rgb[50:150, 60:160] = [12, 34, 56]
        with patch.object(wc, '_get_foreground_external_root', return_value=777), \
             patch.object(wc, 'get_window_rect', return_value=(100, 200, 400, 300)), \
             patch.object(wc, 'capture_window_wgc_ex', return_value=('ok', full_rgb)):
            st, reg = wc.capture_region_wgc_ex(160, 250, 100, 100)
        self.assertEqual(st, 'ok')
        self.assertEqual(reg.shape, (100, 100, 3))
        self.assertEqual(reg[0, 0].tolist(), [12, 34, 56])

        # 2) 覆盖层防截屏属性随 allow_screen_recording 切换
        overlay = TranslationOverlay()
        try:
            overlay.winId()  # 触发本地窗口句柄创建
            config['allow_screen_recording'] = False
            with patch('foxo.ui.overlay.set_exclude_from_capture') as mock_exc:
                overlay.sync_capture_affinity()
            mock_exc.assert_called_once_with(overlay, True)

            config['allow_screen_recording'] = True
            with patch('foxo.ui.overlay.set_exclude_from_capture') as mock_exc:
                overlay.sync_capture_affinity()
            mock_exc.assert_called_once_with(overlay, False)
        finally:
            overlay.close()

        # 3) _capture_precheck_frame 仅在 use_wgc=True 时优先调用 WGC
        fake_wgc_frame = np.full((100, 120, 3), 77, dtype=np.uint8)
        fake_mss_frame = np.full((100, 120, 3), 33, dtype=np.uint8)
        with patch('foxo.ui.settings_window._capture_window_wgc_ex', return_value=('ok', fake_wgc_frame)) as mock_wgc, \
             patch('foxo.ui.settings_window.capture_region', return_value=fake_mss_frame):
            st_off, im_off, _ = SettingsWindow._capture_precheck_frame(
                'window', (0, 0, 120, 100), False, True, target_hwnd=12345, use_wgc=False
            )
            mock_wgc.assert_not_called()
            self.assertEqual(st_off, 'ok')
            self.assertIs(im_off, fake_mss_frame)

            st_on, im_on, _ = SettingsWindow._capture_precheck_frame(
                'window', (0, 0, 120, 100), False, True, target_hwnd=12345, use_wgc=True
            )
            mock_wgc.assert_called_once()
            self.assertEqual(st_on, 'ok')
            self.assertIs(im_on, fake_wgc_frame)

    def test_developer_tab_log_limit_export_and_clear(self):
        import zipfile
        self.assertEqual(DEFAULT_CONFIG['log_max_files'], 10)
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            for raw, expected in ((1, 3), (99, 30), ('bad', 10), (15, 15)):
                with open(cfg_path, 'w', encoding='utf-8') as f:
                    json.dump({'log_max_files': raw}, f)
                with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                    loaded = config_mod.load_config()
                self.assertEqual(loaded['log_max_files'], expected)

            logs_dir = os.path.join(tmpdir, 'logs')
            os.makedirs(logs_dir, exist_ok=True)
            for idx in range(5):
                p = os.path.join(logs_dir, f'foxo_20261208_16000{idx}_999.log')
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(f'entry-{idx}\n')
                os.utime(p, (1700000000 + idx * 10, 1700000000 + idx * 10))

            config['settings_mode'] = 'pro'
            config['log_max_files'] = 10
            panel = None
            try:
                from foxo import logger as logger_mod
                with patch('foxo.ui.settings_window.save_config'), \
                     patch.object(logger_mod, 'LOGS_DIR', logs_dir), \
                     patch('foxo.ui.settings_window.LOGS_DIR', logs_dir):
                    panel = SettingsPanel(logo_icon=QIcon())
                    panel._switch_tab('developer')
                    self.app.processEvents()

                    self.assertIsNotNone(panel._dev_log_limit_slider)
                    self.assertIsNotNone(panel._dev_export_log_btn)
                    self.assertIsNotNone(panel._dev_clear_log_btn)
                    self.assertIn('5', panel._dev_log_stats_label.text())

                    # 调低日志文件数量上限至 3：自动删除最早的 2 份日志并刷新统计
                    panel._dev_log_limit_slider.setValue(3)
                    self.app.processEvents()
                    self.assertEqual(config['log_max_files'], 3)
                    self.assertEqual(len(logger_mod.list_log_files(logs_dir)), 3)
                    self.assertIn('3', panel._dev_log_stats_label.text())

                    # 导出日志生成有效 zip
                    export_zip = os.path.join(tmpdir, 'foxo_export.zip')
                    with patch('foxo.ui.settings_window.QFileDialog.getSaveFileName', return_value=(export_zip, 'ZIP Archive (*.zip)')), \
                         patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.No) as mock_box:
                        panel._on_export_logs()
                    mock_box.assert_called_once()
                    self.assertTrue(os.path.isfile(export_zip))
                    with zipfile.ZipFile(export_zip, 'r') as zf:
                        names = zf.namelist()
                        self.assertIn('diagnostics.json', names)
                        self.assertEqual(len([n for n in names if n.startswith('logs/')]), 3)

                    # 清空日志
                    with patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.Yes):
                        panel._on_clear_logs()
                    self.assertEqual(len(logger_mod.list_log_files(logs_dir)), 0)
                    self.assertIn('0', panel._dev_log_stats_label.text())
            finally:
                if panel is not None:
                    panel.close()

    def test_provider_tab_removes_free_provider_switcher(self):
        from PySide6.QtWidgets import QLabel
        config['settings_mode'] = 'simple'
        config['translation_source'] = 'mymemory'
        panel = None
        try:
            with patch('foxo.ui.settings_window.save_config'):
                panel = SettingsPanel(logo_icon=QIcon())
                panel._switch_tab('provider')
                self.app.processEvents()
                self.assertEqual(panel.current_provider, 'ai')
                self.assertEqual(config['translation_source'], 'ai')
                self.assertIsNone(getattr(panel, '_seg_control', None))
                all_texts = [lbl.text() for lbl in panel._content_frame.findChildren(QLabel)]
                for txt in all_texts:
                    self.assertNotIn('免配置免费体验', txt)
                    self.assertNotIn('MyMemory', txt)
                    self.assertNotIn('50,000', txt)
        finally:
            if panel is not None:
                panel.close()

    def test_packs_tab_cards_never_overflow_embedded_viewport(self):
        """设置「词库包」页各子页在中英文与有远程更新/重置按钮时均不得超出嵌入式视口宽度"""
        from PySide6.QtCore import Qt
        from foxo import i18n
        from foxo.pack_store import PackCatalogResult, RemotePackItem, RemotePackReference

        orig_lang = i18n.get_language()
        config['settings_mode'] = 'pro'
        fake_remote = RemotePackItem(
            pack_id='azur_promilia',
            name='蓝色星原：旅谣 (Azur Promilia JP)',
            version='1.9.0',
            src_lang='ja',
            dest_lang='zh-CN',
            path='packs/azur_promilia.json',
            sha256='0' * 64,
            terms_count=528,
            entries_count=1777,
            description='官方日服词库包，涵盖角色、奇波、技能、装备、料理及UI。',
            updated_at='2026-12-18',
            size_bytes=256000,
            reference=RemotePackReference(
                path='references/azur_promilia.json',
                sha256='1' * 64,
                size_bytes=102400,
            ),
        )
        try:
            for lang in ('zh-CN', 'en'):
                i18n.set_language(lang)
                panel = SettingsPanel(embedded=True, logo_icon=QIcon())
                try:
                    panel.setAttribute(Qt.WA_DontShowOnScreen, True)
                    panel.resize(852, 499)
                    panel.show()
                    panel._pack_catalog = PackCatalogResult(
                        status='ok',
                        repo_source='miaoyu2233/Foxo-Packs',
                        packs=[fake_remote],
                    )
                    panel._pack_updates = {'azur_promilia': fake_remote}
                    panel._switch_tab('packs')
                    self.app.processEvents()
                    for sub in ('installed', 'online', 'create'):
                        panel._on_packs_sub_tab_changed(sub)
                        self.app.processEvents()
                        vp_w = panel._scroll.viewport().width()
                        cf_w = panel._content_frame.width()
                        cf_min = panel._content_frame.minimumSizeHint().width()
                        self.assertLessEqual(
                            cf_min, vp_w,
                            f'Packs sub-tab {sub!r} ({lang}) min width {cf_min} > viewport {vp_w}',
                        )
                        self.assertLessEqual(
                            cf_w, vp_w,
                            f'Packs sub-tab {sub!r} ({lang}) width {cf_w} > viewport {vp_w}',
                        )
                finally:
                    panel.close()
        finally:
            i18n.set_language(orig_lang)


if __name__ == '__main__':
    unittest.main()
