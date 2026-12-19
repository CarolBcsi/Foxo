"""剪贴板中译日口语翻译、反向词库匹配与会话短暂回显直替单元测试（全 Mock，零真实 API 与落盘缓存）"""

import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from foxo import clipboard_translate as clip_mod
from foxo import config as config_mod
from foxo import translate_cache as cache_mod
from foxo import worker as worker_mod
from foxo.config import DEFAULT_CONFIG, DEFAULT_HOTKEYS, config
from foxo.game_pack import GamePack
from foxo.ui.settings_window import SettingsWindow


def _make_mock_resp(status_code=200, json_data=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


class TestClipboardTranslationCore(unittest.TestCase):
    def setUp(self):
        clip_mod.clear_clipboard_echo()

    def tearDown(self):
        clip_mod.clear_clipboard_echo()

    def test_config_defaults_and_validation(self):
        self.assertEqual(DEFAULT_HOTKEYS['clipboard_translate'], 'F10')
        self.assertEqual(DEFAULT_CONFIG['clipboard_tone'], 'polite')
        self.assertEqual(DEFAULT_CONFIG['clipboard_src_lang'], 'zh-CN')
        self.assertEqual(DEFAULT_CONFIG['clipboard_dest_lang'], 'ja')

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({'clipboard_tone': 'invalid_tone'}, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded = config_mod.load_config()
            self.assertEqual(loaded['clipboard_tone'], 'polite')
            self.assertEqual(loaded['hotkeys']['clipboard_translate'], 'F10')

    def test_reverse_glossary_priority_filter_and_longest_scan(self):
        pack = GamePack('demo', {
            'meta': {'id': 'demo', 'name': 'Demo'},
            'terms': {
                'キボ': '奇波',
                '星原キボ': '星原奇波',
                '最高': '最高',  # 同形词应跳过
            },
            'entries': [
                {'category': 'skill', 'src': '火炎斬', 'dst': '烈焰斩'},
                {'category': 'skill', 'src': '攻撃力が{0}%上昇する。', 'dst': '攻击力提升{0}%。'},
                {'category': 'skill', 'src': '敵に120%のダメージを与える。', 'dst': '对敌人造成120%伤害。'},
                {'category': 'item', 'src': '旧キボ', 'dst': '奇波'},  # 应被 terms 优先级覆盖
                {'category': 'item', 'src': '無効アイテム', 'dst': '停用道具', 'enabled': False},
            ],
        })
        global_dict = {'ギルド': '公会', 'キボ2': '奇波', 'HP': 'HP'}
        rev = clip_mod.build_reverse_glossary(pack=pack, global_dict=global_dict)

        self.assertEqual(rev['奇波'], 'キボ')
        self.assertEqual(rev['星原奇波'], '星原キボ')
        self.assertEqual(rev['烈焰斩'], '火炎斬')
        self.assertEqual(rev['公会'], 'ギルド')
        self.assertNotIn('最高', rev)
        self.assertNotIn('停用道具', rev)
        self.assertNotIn('攻击力提升{0}%。', rev)
        self.assertNotIn('对敌人造成120%伤害。', rev)

        # 最长优先无重叠扫描：命中「星原奇波」后不再重复拆分出「奇波」
        hits = clip_mod.get_relevant_reverse_glossary('等下带星原奇波去公会用烈焰斩', reverse_glossary=rev)
        hit_map = dict(hits)
        self.assertIn('星原奇波', hit_map)
        self.assertNotIn('奇波', hit_map)
        self.assertEqual(hit_map['烈焰斩'], '火炎斬')
        self.assertEqual(hit_map['公会'], 'ギルド')

        # 精确专有名词 0ms 直替
        self.assertEqual(clip_mod.lookup_reverse_glossary_exact('星原奇波', reverse_glossary=rev), '星原キボ')
        self.assertIsNone(clip_mod.lookup_reverse_glossary_exact('等下带星原奇波去打本', reverse_glossary=rev))

    def test_static_system_prompt_tones(self):
        p_polite = clip_mod.build_clipboard_system_prompt('polite')
        p_casual = clip_mod.build_clipboard_system_prompt('casual')
        self.assertNotEqual(p_polite, p_casual)
        self.assertIn('です/ます', p_polite)
        self.assertIn('タメ口', p_casual)
        self.assertIn('ヒーラー', p_polite)
        self.assertIn('Output ONLY the final Japanese chat message', p_polite)
        # 静态确定性
        self.assertEqual(p_polite, clip_mod.build_clipboard_system_prompt('polite'))

    def test_input_validation_guardrails(self):
        self.assertEqual(clip_mod.validate_clipboard_input('   ')[2], 'empty')
        self.assertEqual(clip_mod.validate_clipboard_input('好' * (clip_mod.CLIPBOARD_MAX_CHARS + 1))[2], 'too_long')

        # 纯汉字中文绝不误判为日文
        ok, cleaned, code = clip_mod.validate_clipboard_input('  等下一起打本谢谢  ')
        self.assertTrue(ok)
        self.assertEqual(cleaned, '等下一起打本谢谢')
        self.assertEqual(code, '')

        # 纯日文拦截
        self.assertEqual(clip_mod.validate_clipboard_input('ちょっと待ってください〜')[2], 'already_japanese')

        # 刚写回的译文拦截连按重复翻译
        clip_mod.record_clipboard_echo('OK！', '好的')
        self.assertEqual(clip_mod.validate_clipboard_input('OK！')[2], 'already_translated')

    def test_provider_resolution_and_qwen_mt_borrow(self):
        res_local = clip_mod.resolve_clipboard_ai_config({'translation_mode': 'local', 'translation_source': 'ai'})
        self.assertFalse(res_local['ok'])
        self.assertEqual(res_local['error_code'], 'local_mode')

        res_non_ai = clip_mod.resolve_clipboard_ai_config({'translation_mode': 'online', 'translation_source': 'google'})
        self.assertFalse(res_non_ai['ok'])
        self.assertEqual(res_non_ai['error_code'], 'non_ai_provider')

        res_no_key = clip_mod.resolve_clipboard_ai_config({
            'translation_mode': 'online',
            'translation_source': 'ai',
            'ai': {'base_url': 'https://api.deepseek.com/v1', 'api_key': '', 'model': 'deepseek-flash'},
        })
        self.assertFalse(res_no_key['ok'])
        self.assertEqual(res_no_key['error_code'], 'missing_api_key')

        res_borrow = clip_mod.resolve_clipboard_ai_config({
            'translation_mode': 'online',
            'translation_source': 'ai',
            'ai': {
                'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
                'api_key': 'sk-test-key',
                'model': 'qwen-mt-flash',
            },
        })
        self.assertTrue(res_borrow['ok'])
        self.assertEqual(res_borrow['model'], 'qwen-flash')
        self.assertTrue(res_borrow['borrowed_model'])

    def test_translate_clipboard_ai_call_no_sqlite_cache_and_400_fallback(self):
        cfg = {
            'translation_mode': 'online',
            'translation_source': 'ai',
            'ai_use_glossary': True,
            'ai_disable_thinking': True,
            'clipboard_tone': 'polite',
            'clipboard_src_lang': 'zh-CN',
            'clipboard_dest_lang': 'ja',
            'ai': {
                'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
                'api_key': 'sk-test-key',
                'model': 'qwen-mt-flash',
            },
        }
        rev = {'奇波': 'キボ'}
        calls = []

        def fake_post(url, json=None, headers=None, timeout=None):
            calls.append(dict(json or {}))
            if len(calls) == 1:
                return _make_mock_resp(400, {'error': {'message': 'enable_thinking unsupported'}})
            return _make_mock_resp(200, {
                'choices': [{'message': {'content': '「キボの育成ちょっと待ってください〜」'}, 'finish_reason': 'stop'}],
            })

        with patch.object(clip_mod._session, 'post', side_effect=fake_post), \
             patch.object(cache_mod, 'put_batch') as mock_put_batch:
            res = clip_mod.translate_clipboard_text('等下养一下奇波', cfg=cfg, reverse_glossary=rev)

        self.assertTrue(res['ok'])
        self.assertEqual(res['translated'], 'キボの育成ちょっと待ってください〜')
        self.assertTrue(res['borrowed_model'])
        self.assertEqual(res['glossary_hits'], 1)
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]['model'], 'qwen-flash')
        self.assertIn('enable_thinking', calls[0])
        self.assertNotIn('enable_thinking', calls[1])
        self.assertIn('奇波 => キボ', calls[1]['messages'][1]['content'])
        # 严格不写入屏幕翻译 SQLite 缓存
        mock_put_batch.assert_not_called()
        # 成功后已写入会话短暂回显直替表
        self.assertEqual(
            clip_mod.lookup_clipboard_echo('キボの育成ちょっと待ってください〜'),
            '等下养一下奇波',
        )

    def test_ephemeral_echo_lookup_variants_prefix_ttl_and_clear(self):
        t0 = 1000.0
        clip_mod.record_clipboard_echo(
            'キボのダンジョン一緒に行きませんか？',
            '一起去打奇波副本吗？',
            now=t0,
        )
        # 1. 精确命中
        self.assertEqual(
            clip_mod.lookup_clipboard_echo('キボのダンジョン一緒に行きませんか？', now=t0 + 1),
            '一起去打奇波副本吗？',
        )
        # 2. 标点/空格抖动命中
        self.assertEqual(
            clip_mod.lookup_clipboard_echo('キボのダンジョン 一緒に行きませんか?', now=t0 + 2),
            '一起去打奇波副本吗？',
        )
        # 3. 假名去浊音命中（キボ -> キホ）
        self.assertEqual(
            clip_mod.lookup_clipboard_echo('キホのタンション一緒に行きませんか', now=t0 + 3),
            '一起去打奇波副本吗？',
        )
        # 4. 长句 OCR 轻度偏差模糊命中
        self.assertEqual(
            clip_mod.lookup_clipboard_echo('キボのダンジョン一緒に行きませんあ？', now=t0 + 4),
            '一起去打奇波副本吗？',
        )
        # 5. 游戏聊天昵称/频道冒号前缀保留
        self.assertEqual(
            clip_mod.lookup_clipboard_echo('[世界] FoxoPlayer：キボのダンジョン一緒に行きませんか？', now=t0 + 5),
            '[世界] FoxoPlayer：一起去打奇波副本吗？',
        )
        # 6. TTL 过期后不再命中
        self.assertIsNone(
            clip_mod.lookup_clipboard_echo(
                'キボのダンジョン一緒に行きませんか？',
                now=t0 + clip_mod.CLIPBOARD_ECHO_TTL_SEC + 10.0,
            )
        )
        # 7. clear 后立即清空
        clip_mod.record_clipboard_echo('おつかれさまでした！', '辛苦了！', now=t0)
        clip_mod.clear_clipboard_echo()
        self.assertIsNone(clip_mod.lookup_clipboard_echo('おつかれさまでした！', now=t0))

    def test_worker_uses_ephemeral_echo_without_api_or_cache(self):
        worker_mod.reset_dedup_state()
        clip_mod.record_clipboard_echo('ちょっと待ってください〜', '稍微等一下~')
        frame = np.zeros((320, 480, 3), dtype=np.uint8)
        emitted = []

        w = worker_mod.TranslationWorker(
            mode='fullscreen',
            provider='ai',
            src_lang='ja',
            dest_lang='zh-CN',
            force_refresh=True,
            single_shot=True,
        )
        w.result_ready.connect(lambda box, txt, style: emitted.append(txt))

        fake_ocr = [([[10, 10], [220, 10], [220, 34], [10, 34]], 'ちょっと待ってください〜', 0.99)]
        with patch.object(worker_mod, '_HAS_DXGI', False), \
             patch.object(worker_mod, 'capture_fullscreen', return_value=frame), \
             patch.object(worker_mod, '_run_ocr_on_image', return_value=(fake_ocr, 1.0)), \
             patch.object(worker_mod, 'translate_one') as mock_trans_one, \
             patch.object(worker_mod, '_cache_put_batch') as mock_cache_put:
            w.run()

        self.assertEqual(emitted, ['稍微等一下~'])
        mock_trans_one.assert_not_called()
        mock_cache_put.assert_not_called()


class TestClipboardTranslationUI(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        clip_mod.clear_clipboard_echo()
        self._orig_cfg = dict(config)
        self._orig_hk = dict(config.get('hotkeys') or {})

    def tearDown(self):
        clip_mod.clear_clipboard_echo()
        config.clear()
        config.update(self._orig_cfg)
        config['hotkeys'] = dict(self._orig_hk)

    def _create_window(self):
        with patch.object(SettingsWindow, '_preload_ocr', lambda self: None), \
             patch.object(SettingsWindow, '_maybe_auto_check_update', lambda self: None), \
             patch.object(SettingsWindow, '_init_global_hotkeys', lambda self: None):
            win = SettingsWindow()
            win.setAttribute(Qt.WA_DontShowOnScreen, True)
            return win

    def test_clipboard_ui_writeback_no_preview_race_guard_and_close_clears_echo(self):
        with patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
             patch('foxo.ui.settings_window.translate_pool.shutdown'), \
             patch('foxo.ui.settings_window.save_config'):
            win = self._create_window()
            try:
                cb = QApplication.clipboard()
                cb.setText('等下一起打本')

                # 1. 正常完成写回，且 Toast 状态文案不含译文预览
                win._clip_req_id = 7
                win._on_clipboard_translate_done(7, {
                    'ok': True,
                    'original': '等下一起打本',
                    'translated': 'あとで一緒にダンジョン行こう！',
                })
                self.assertEqual(cb.text(), 'あとで一緒にダンジョン行こう！')
                self.assertIsNotNone(win._clip_toast)
                self.assertNotIn('ダンジョン', win._clip_toast.current_message())
                self.assertIn('Ctrl+V', win._clip_toast.current_message())

                # 2. 竞态保护：等待期间剪贴板被用户改成新内容时不覆盖
                cb.setText('用户刚复制的新内容')
                win._clip_req_id = 8
                win._on_clipboard_translate_done(8, {
                    'ok': True,
                    'original': '旧文本',
                    'translated': '古い訳文',
                })
                self.assertEqual(cb.text(), '用户刚复制的新内容')
                self.assertIn('已变更', win._clip_toast.current_message())

                # 3. 首页快捷键卡与设置快捷键页包含第 5 项且在 900x636 窗内无溢出
                self.assertIn('clipboard_translate', win._home_hotkey_badges)
                win.resize(900, 636)
                win.layout().activate()
                self.assertLessEqual(win._home_right.sizeHint().height(), 580)

                # 4. 强制关闭主窗口时自动清空会话短暂回显表
                clip_mod.record_clipboard_echo('テスト', '测试')
                win._force_quit = True
                win.close()
                self.assertIsNone(clip_mod.lookup_clipboard_echo('テスト'))
            finally:
                win._force_quit = True
                win.close()

    def test_clipboard_toast_positions_next_to_cursor_and_flips_near_edge(self):
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QGuiApplication
        from foxo.ui import overlay as overlay_mod

        toast = overlay_mod.ClipboardStatusToast()
        toast.setAttribute(Qt.WA_DontShowOnScreen, True)
        try:
            screen = QGuiApplication.primaryScreen()
            avail = screen.availableGeometry()

            # 常规位置：显示在鼠标右下方 (x+16, y+18)
            mid = QPoint(avail.left() + 120, avail.top() + 140)
            with patch.object(overlay_mod.QCursor, 'pos', return_value=mid):
                toast.show_status('剪贴板已翻译，可按 Ctrl+V 粘贴', kind='success', auto_hide_ms=0)
            self.assertEqual(toast.x(), mid.x() + 16)
            self.assertEqual(toast.y(), mid.y() + 18)

            # 右下角边缘：自动翻转到鼠标左上方且保持在屏幕可用区内
            corner = QPoint(avail.right() - 4, avail.bottom() - 4)
            with patch.object(overlay_mod.QCursor, 'pos', return_value=corner):
                toast.show_status('剪贴板已翻译，可按 Ctrl+V 粘贴', kind='success', auto_hide_ms=0)
            self.assertLess(toast.x(), corner.x())
            self.assertLess(toast.y(), corner.y())
            self.assertLessEqual(toast.x() + toast.width(), avail.right() - 8)
            self.assertLessEqual(toast.y() + toast.height(), avail.bottom() - 8)
        finally:
            toast.close()

    def test_clipboard_toast_raises_win32_topmost_without_activating(self):
        from foxo import capture as capture_mod
        from foxo.ui import overlay as overlay_mod

        fake_widget = MagicMock()
        fake_widget.winId.return_value = 0x12345
        set_long_calls = []
        set_pos_calls = []

        def fake_get_long(hwnd, idx):
            return capture_mod.WS_EX_TOOLWINDOW

        def fake_set_long(hwnd, idx, val):
            set_long_calls.append((hwnd, idx, val))
            return val

        def fake_set_pos(hwnd, insert_after, x, y, cx, cy, flags):
            set_pos_calls.append((hwnd, insert_after, flags))
            return 1

        with patch.object(capture_mod.user32, 'GetWindowLongW', side_effect=fake_get_long), \
             patch.object(capture_mod.user32, 'SetWindowLongW', side_effect=fake_set_long), \
             patch.object(capture_mod.user32, 'SetWindowPos', side_effect=fake_set_pos):
            ok = capture_mod.raise_window_topmost(fake_widget)

        self.assertTrue(ok)
        self.assertEqual(len(set_long_calls), 1)
        self.assertTrue(bool(set_long_calls[0][2] & capture_mod.WS_EX_TOPMOST))
        self.assertEqual(len(set_pos_calls), 1)
        flags = set_pos_calls[0][2]
        self.assertTrue(bool(flags & capture_mod.SWP_NOACTIVATE))
        self.assertTrue(bool(flags & capture_mod.SWP_NOOWNERZORDER))
        self.assertTrue(bool(flags & capture_mod.SWP_SHOWWINDOW))

        toast = overlay_mod.ClipboardStatusToast()
        try:
            with patch.object(overlay_mod, 'make_click_through') as mock_ct, \
                 patch.object(overlay_mod, 'raise_window_topmost', return_value=True) as mock_top, \
                 patch.object(toast, 'show') as mock_show, \
                 patch.object(toast, 'raise_') as mock_raise:
                toast.show_status('剪贴板已翻译，可按 Ctrl+V 粘贴', kind='success', auto_hide_ms=0)
            mock_show.assert_called_once()
            mock_ct.assert_called_once_with(toast, exclude_from_capture=True)
            mock_top.assert_called_once_with(toast)
            mock_raise.assert_called_once()
        finally:
            toast.close()

    def test_clipboard_http_response_stays_registered_during_body_read(self):
        import threading
        from foxo import translation as trans_mod

        cfg = {
            'translation_mode': 'online',
            'translation_source': 'ai',
            'ai_use_glossary': False,
            'ai_disable_thinking': True,
            'clipboard_tone': 'polite',
            'clipboard_src_lang': 'zh-CN',
            'clipboard_dest_lang': 'ja',
            'ai': {
                'base_url': 'https://api.deepseek.com/v1',
                'api_key': 'sk-test-key',
                'model': 'deepseek-flash',
            },
        }
        cancel_evt = threading.Event()
        seen_stream_flag = []
        registered_during_json = []

        class _TrackingResp:
            status_code = 200

            def json(self_resp):
                with trans_mod._active_responses_lock:
                    bucket = trans_mod._active_responses.get(id(cancel_evt), set())
                    registered_during_json.append(self_resp in bucket)
                return {'choices': [{'message': {'content': 'ありがとう！'}, 'finish_reason': 'stop'}]}

            def close(self_resp):
                pass

        def _fake_post(url, json=None, headers=None, timeout=None, stream=False):
            seen_stream_flag.append(stream)
            return _TrackingResp()

        with patch.object(clip_mod._session, 'post', side_effect=_fake_post):
            res = clip_mod.translate_clipboard_text('谢谢啦', cfg=cfg, cancel_event=cancel_evt)

        self.assertTrue(res['ok'])
        self.assertEqual(seen_stream_flag, [True])
        self.assertEqual(registered_during_json, [True])
        with trans_mod._active_responses_lock:
            self.assertNotIn(id(cancel_evt), trans_mod._active_responses)


if __name__ == '__main__':
    unittest.main()
