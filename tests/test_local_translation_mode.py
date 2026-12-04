"""主窗网络/本地翻译切换、本地离线推理模式与悬停说明卡单元测试"""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication

from foxo import config as config_mod
from foxo import worker as worker_mod
from foxo.config import DEFAULT_CONFIG, config
from foxo.i18n import get_language, set_language, tr
from foxo.ui.settings_window import SettingsWindow


class TestLocalTranslationMode(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self._orig_mode = config.get('translation_mode', 'online')
        self._orig_source = config.get('translation_source', 'ai')
        self._orig_ai = dict(config.get('ai') or {})
        self._orig_cache = config.get('enable_cache', True)
        self._orig_pack = config.get('active_game_pack', 'azur_promilia')
        self._orig_temp = config.get('temporal_confirm_frames', 1)
        self._orig_inc = config.get('enable_incremental_ocr', True)
        self._orig_ocr_warmup = config.get('ocr_warmup', True)
        worker_mod.reset_dedup_state()

    def tearDown(self):
        config['translation_mode'] = self._orig_mode
        config['translation_source'] = self._orig_source
        config['ai'] = self._orig_ai
        config['enable_cache'] = self._orig_cache
        config['active_game_pack'] = self._orig_pack
        config['temporal_confirm_frames'] = self._orig_temp
        config['enable_incremental_ocr'] = self._orig_inc
        config['ocr_warmup'] = self._orig_ocr_warmup
        worker_mod.reset_dedup_state()

    def test_default_translation_mode_and_load_config_validation(self):
        self.assertEqual(DEFAULT_CONFIG['translation_mode'], 'online')
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({'translation_mode': 'invalid_mode'}, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded_bad = config_mod.load_config()
            self.assertEqual(loaded_bad['translation_mode'], 'online')

            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({'translation_mode': 'local'}, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded_local = config_mod.load_config()
            self.assertEqual(loaded_local['translation_mode'], 'local')

            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({'translation_mode': 'online'}, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded_online = config_mod.load_config()
            self.assertEqual(loaded_online['translation_mode'], 'online')

    def test_worker_local_mode_partial_hit_skips_api_and_checks_cache(self):
        config['ai'] = {'base_url': '', 'api_key': '', 'model': ''}
        config['enable_cache'] = False
        config['active_game_pack'] = 'none'
        config['temporal_confirm_frames'] = 1
        config['enable_incremental_ocr'] = False

        ocr_res = [
            ([[50, 40], [210, 40], [210, 72], [50, 72]], 'ニューゲーム', 0.96),
            ([[50, 120], [210, 120], [210, 152], [50, 152]], 'セーブ', 0.95),
            ([[50, 200], [260, 200], [260, 232], [50, 232]], '未登録テキスト', 0.94),
        ]
        frame = np.full((360, 480, 3), 40, dtype=np.uint8)

        emitted = []
        errors = []
        statuses = []
        batch_done_cnt = [0]

        w = worker_mod.TranslationWorker(
            'ja', 'zh-CN', mode='fullscreen', provider='ai',
            initial_frame=frame, local_only=True,
        )
        w.result_ready.connect(lambda _b, t, _s: emitted.append(t))
        w.finished_error.connect(lambda msg: errors.append(msg))
        w.finished_status.connect(lambda msg: statuses.append(msg))
        w.batch_done.connect(lambda: batch_done_cnt.__setitem__(0, batch_done_cnt[0] + 1))

        with patch.object(worker_mod, '_HAS_DXGI', False), \
             patch.object(worker_mod, '_HAS_CACHE', True), \
             patch.object(worker_mod, '_should_use_winrt', return_value=True), \
             patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr_res, 1.0)), \
             patch.object(worker_mod, 'lookup_glossary_exact', side_effect=lambda t: '新游戏' if t == 'ニューゲーム' else None), \
             patch.object(worker_mod, '_cache_get_batch', side_effect=lambda texts, *_a: ([('存档' if t == 'セーブ' else None) for t in texts], 1)) as mock_cache, \
             patch('foxo.translation.translate_ai_chunk') as mock_ai, \
             patch('foxo.translation.translate_one') as mock_one:
            w.run()

        mock_cache.assert_called_once()
        mock_ai.assert_not_called()
        mock_one.assert_not_called()
        self.assertEqual(errors, [])
        self.assertEqual(emitted, ['新游戏', '存档'])
        self.assertEqual(batch_done_cnt[0], 1)
        self.assertTrue(any('本地命中 2/3' in s for s in statuses))

    def test_worker_local_mode_zero_hit_and_full_hit(self):
        config['ai'] = {'base_url': '', 'api_key': '', 'model': ''}
        config['active_game_pack'] = 'none'
        config['temporal_confirm_frames'] = 1
        config['enable_incremental_ocr'] = False

        frame = np.full((360, 480, 3), 40, dtype=np.uint8)

        # 全未命中：不发出 result_ready，但发出 batch_done 清空旧标签并给出提示状态
        ocr_miss = [([[50, 40], [220, 40], [220, 72], [50, 72]], '未知の文章', 0.95)]
        emitted_miss, errors_miss, statuses_miss, done_miss = [], [], [], [0]
        w_miss = worker_mod.TranslationWorker(
            'ja', 'zh-CN', mode='fullscreen', provider='ai',
            initial_frame=frame, local_only=True,
        )
        w_miss.result_ready.connect(lambda _b, t, _s: emitted_miss.append(t))
        w_miss.finished_error.connect(lambda msg: errors_miss.append(msg))
        w_miss.finished_status.connect(lambda msg: statuses_miss.append(msg))
        w_miss.batch_done.connect(lambda: done_miss.__setitem__(0, done_miss[0] + 1))

        with patch.object(worker_mod, '_HAS_DXGI', False), \
             patch.object(worker_mod, '_HAS_CACHE', True), \
             patch.object(worker_mod, '_should_use_winrt', return_value=True), \
             patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr_miss, 1.0)), \
             patch.object(worker_mod, 'lookup_glossary_exact', return_value=None), \
             patch.object(worker_mod, '_cache_get_batch', side_effect=lambda texts, *_a: ([None] * len(texts), 0)), \
             patch('foxo.translation.translate_ai_chunk') as mock_ai, \
             patch('foxo.translation.translate_one') as mock_one:
            w_miss.run()

        mock_ai.assert_not_called()
        mock_one.assert_not_called()
        self.assertEqual(emitted_miss, [])
        self.assertEqual(errors_miss, [])
        self.assertEqual(done_miss[0], 1)
        self.assertTrue(any('本地未命中' in s for s in statuses_miss))

        # 全命中：重置状态后再次运行，全部命中并输出本地命中提示
        worker_mod.reset_dedup_state()
        ocr_full = [([[50, 40], [220, 40], [220, 72], [50, 72]], 'ステータス', 0.97)]
        emitted_full, errors_full, statuses_full, done_full = [], [], [], [0]
        w_full = worker_mod.TranslationWorker(
            'ja', 'zh-CN', mode='fullscreen', provider='ai',
            initial_frame=frame, local_only=True,
        )
        w_full.result_ready.connect(lambda _b, t, _s: emitted_full.append(t))
        w_full.finished_error.connect(lambda msg: errors_full.append(msg))
        w_full.finished_status.connect(lambda msg: statuses_full.append(msg))
        w_full.batch_done.connect(lambda: done_full.__setitem__(0, done_full[0] + 1))

        with patch.object(worker_mod, '_HAS_DXGI', False), \
             patch.object(worker_mod, '_HAS_CACHE', False), \
             patch.object(worker_mod, '_should_use_winrt', return_value=True), \
             patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr_full, 1.0)), \
             patch.object(worker_mod, 'lookup_glossary_exact', return_value='状态'), \
             patch('foxo.translation.translate_ai_chunk') as mock_ai2:
            w_full.run()

        mock_ai2.assert_not_called()
        self.assertEqual(emitted_full, ['状态'])
        self.assertEqual(errors_full, [])
        self.assertEqual(done_full[0], 1)
        self.assertTrue(any('本地命中' in s for s in statuses_full))

    def test_settings_window_toggle_tooltip_and_layout(self):
        config['translation_mode'] = 'online'
        config['translation_source'] = 'ai'
        orig_preload = SettingsWindow._preload_ocr
        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'), \
                 patch('foxo.ui.settings_window.warmup_ai_connection') as mock_warmup:
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.show()
                self.app.processEvents()

                self.assertEqual(win.trans_mode_seg.current_key(), 'online')
                self.assertTrue(win.trans_mode_seg.isVisible())
                self.assertGreaterEqual(win.height(), win._container.minimumSizeHint().height())

                summary = win._trans_mode_tooltip.summary_text()
                self.assertIn('网络翻译', summary)
                self.assertIn('本地翻译', summary)
                self.assertIn('词库', summary)
                self.assertIn('缓存', summary)

                # 悬停显示与离开隐藏（经事件过滤器与显示接口，验证 Apple 扁平自绘卡无继承边框）
                from foxo.ui.widgets import _TooltipOptionCard
                win._trans_mode_tooltip.show_for_widget(win.trans_mode_seg)
                self.app.processEvents()
                self.assertTrue(win._trans_mode_tooltip.isVisible())
                self.assertEqual(win._trans_mode_tooltip.active_key(), 'online')
                for _k, (card, t_lbl, _b_lbl, d_lbl, _t, _d) in win._trans_mode_tooltip._item_widgets.items():
                    self.assertIsInstance(card, _TooltipOptionCard)
                    self.assertIn('border: none', t_lbl.styleSheet())
                    self.assertIn('border: none', d_lbl.styleSheet())
                win._trans_mode_tooltip.set_hovered_key('local')
                self.app.processEvents()
                self.assertFalse(win._trans_mode_tooltip.grab().isNull())
                win._trans_mode_tooltip.set_hovered_key('')

                leave_ev = QEvent(QEvent.Leave)
                QApplication.sendEvent(win.trans_mode_seg, leave_ev)
                self.app.processEvents()
                self.assertFalse(win._trans_mode_tooltip.isVisible())

                # ToolTip 事件触发自定义卡片并抑制原生 Tooltip
                tt_event = QEvent(QEvent.ToolTip)
                accepted = QApplication.sendEvent(win.trans_mode_seg, tt_event)
                self.app.processEvents()
                self.assertTrue(accepted)
                self.assertTrue(win._trans_mode_tooltip.isVisible())

                # 打开设置页时自动隐藏悬浮说明卡
                win._show_settings()
                self.app.processEvents()
                self.assertFalse(win._trans_mode_tooltip.isVisible())
                win._hide_settings()
                self.app.processEvents()

                # 切至本地翻译：持久化配置、同步状态栏与提示卡，且跳过 AI 预热
                win.set_translation_mode('local', animate=False)
                self.app.processEvents()
                self.assertEqual(config['translation_mode'], 'local')
                self.assertEqual(win.trans_mode_seg.current_key(), 'local')
                self.assertEqual(win._trans_mode_tooltip.active_key(), 'local')
                self.assertEqual(win.model_info_label.text(), tr('本地翻译 · 词库与缓存'))
                self.assertEqual(win.ttft_label.text(), tr('离线模式 · 0 API'))

                with patch.object(win, 'check_and_dispatch'):
                    win.start_translation()
                    self.app.processEvents()
                    mock_warmup.assert_not_called()
                    win.stop_translation()
                    self.app.processEvents()

                # _preload_ocr 在本地模式下不预热 AI 连接，切回网络模式恢复预热
                config['ocr_warmup'] = False
                orig_preload(win)
                mock_warmup.assert_not_called()

                win.set_translation_mode('online', animate=False)
                self.app.processEvents()
                self.assertEqual(config['translation_mode'], 'online')
                self.assertEqual(win._trans_mode_tooltip.active_key(), 'online')
                self.assertNotEqual(win.model_info_label.text(), tr('本地翻译 · 词库与缓存'))

                orig_preload(win)
                mock_warmup.assert_called_once()
        finally:
            if win is not None:
                win.close()

    def test_local_mode_i18n_keys_have_english_translations(self):
        orig_lang = get_language()
        keys = [
            '网络翻译',
            '本地翻译',
            '翻译模式说明',
            '当前使用',
            '当前：{mode}',
            '优先命中游戏词库包、通用术语词典与本地缓存；未命中条目自动调用已配置的在线翻译 API，并将新译文写入本地缓存。',
            '不调用任何网络 API，完全离线且零费用；仅使用游戏词库包、通用术语词典与本地缓存进行即时匹配，未命中条目保持原文不覆盖。',
            '本地翻译 · 词库与缓存',
            '离线模式 · 0 API',
        ]
        try:
            with patch('foxo.config.save_config'):
                set_language('en')
                for k in keys:
                    self.assertNotEqual(tr(k), k, f'Missing English translation for: {k}')
        finally:
            with patch('foxo.config.save_config'):
                set_language(orig_lang)

    def test_lookup_glossary_fast_skips_fuzzy_while_exact_retains_fuzzy(self):
        from foxo.game_pack import GamePack, pack_manager
        from foxo.translation import lookup_glossary_exact, lookup_glossary_fast

        sample_pack = GamePack('fast_test', {
            'meta': {'id': 'fast_test', 'name': 'Fast Test'},
            'terms': {'装備編成': '装备编成'},
            'entries': [{
                'category': 'skill',
                'src': 'スキル発動時、敵に攻撃力の120%のダメージを与え、8秒間継続する。',
                'dst': '施放技能时，对敌人造成攻击力120%的伤害，持续8秒。',
            }],
        })
        with patch.object(pack_manager, 'get_active_pack', return_value=sample_pack):
            # O(1) 精确术语与数值参数化骨架均应命中
            self.assertEqual(lookup_glossary_fast('装備編成'), '装备编成')
            self.assertEqual(
                lookup_glossary_fast('スキル発動時、敵に攻撃力の150%のダメージを与え、10秒間継続する。'),
                '施放技能时，对敌人造成攻击力150%的伤害，持续10秒。',
            )
            # 存在 OCR 错字需要 2-gram 模糊匹配时：fast 跳过，exact 正常命中
            typo_text = 'スキル発動時、敵に攻撃力の150%のタメーシを与え、10秒間継続する。'
            self.assertIsNone(lookup_glossary_fast(typo_text))
            self.assertEqual(
                lookup_glossary_exact(typo_text),
                '施放技能时，对敌人造成攻击力150%的伤害，持续10秒。',
            )

    def test_overlay_fade_duration_adapts_to_local_and_performance_mode(self):
        from foxo.ui.overlay import TranslationOverlay

        orig_anim = config.get('animation_level', 'comfort')
        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)

            config['translation_mode'] = 'local'
            config['animation_level'] = 'comfort'
            ov.begin_batch(1)
            ov.add_result([[100, 100], [260, 100], [260, 130], [100, 130]], '本地快显')
            self.assertIsNotNone(ov.labels[0]._fade_anim)
            self.assertEqual(ov.labels[0]._fade_anim.duration(), 60)

            ov.clear_labels()
            config['translation_mode'] = 'online'
            config['animation_level'] = 'comfort'
            ov.begin_batch(1)
            ov.add_result([[100, 100], [260, 100], [260, 130], [100, 130]], '网络淡入')
            self.assertIsNotNone(ov.labels[0]._fade_anim)
            self.assertEqual(ov.labels[0]._fade_anim.duration(), 130)

            ov.clear_labels()
            config['translation_mode'] = 'local'
            config['animation_level'] = 'performance'
            ov.begin_batch(1)
            ov.add_result([[100, 100], [260, 100], [260, 130], [100, 130]], '性能直出')
            self.assertIsNone(ov.labels[0]._fade_anim)
            self.assertGreaterEqual(ov.labels[0].fadeOpacity, 0.99)
        finally:
            config['animation_level'] = orig_anim
            ov.hide_overlay()
            ov.close()


if __name__ == '__main__':
    unittest.main()
