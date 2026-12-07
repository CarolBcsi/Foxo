"""设置页简约/专业模式切换单元测试"""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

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

    def tearDown(self):
        config['settings_mode'] = self._orig_settings_mode
        config['translation_source'] = self._orig_source
        config['ai'] = self._orig_ai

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
                    for tab in ('provider', 'packs', 'ui', 'perf', 'about'):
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
