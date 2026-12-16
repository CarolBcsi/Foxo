import os
import re
import tempfile
import threading
import unittest
from unittest.mock import patch

import foxo.translate_cache as tc


class _IsolatedCacheMixin:
    """将 translate_cache 隔离到临时目录，避免影响本地真实缓存库。"""

    def setUp(self):
        super().setUp()
        self._tmpdir = tempfile.TemporaryDirectory()
        self._orig_db = tc._CACHE_DB
        with tc._lock:
            if tc._conn is not None:
                try:
                    tc._conn.close()
                except Exception:
                    pass
                tc._conn = None
            tc._CACHE_DB = os.path.join(self._tmpdir.name, 'translate_cache.db')

    def tearDown(self):
        with tc._lock:
            if tc._conn is not None:
                try:
                    tc._conn.close()
                except Exception:
                    pass
                tc._conn = None
            tc._CACHE_DB = self._orig_db
        self._tmpdir.cleanup()
        super().tearDown()


class TranslateCacheTests(_IsolatedCacheMixin, unittest.TestCase):
    def test_format_size_units(self):
        self.assertEqual(tc.format_size(0), '0 B')
        self.assertEqual(tc.format_size(-10), '0 B')
        self.assertEqual(tc.format_size(512), '512 B')
        self.assertEqual(tc.format_size(2048), '2.0 KB')
        self.assertEqual(tc.format_size(2 * 1024 * 1024), '2.00 MB')
        self.assertEqual(tc.format_size(3 * (1024 ** 3)), '3.00 GB')

    def test_empty_db_stats_and_reads_do_not_create_db_file(self):
        self.assertEqual(
            tc.stats(),
            {'entries': 0, 'size_bytes': 0, 'size_kb': 0.0, 'size_text': '0 B'},
        )
        self.assertIsNone(tc.get('hello', 'en', 'zh-CN'))
        self.assertEqual(
            tc.get_batch(['a', 'b'], 'en', 'zh-CN'),
            ([None, None], [0, 1]),
        )
        self.assertFalse(os.path.exists(tc._CACHE_DB))

    def test_put_get_stats_and_clear_reclaims_disk(self):
        tc.put('攻撃力', '攻击力', 'ja', 'zh-CN')
        tc.put_batch(
            ['HP', 'MP', 'HP'],
            ['生命值', '魔法值', '生命值'],
            'en',
            'zh-CN',
        )

        self.assertEqual(tc.get('攻撃力', 'ja', 'zh-CN'), '攻击力')
        self.assertEqual(
            tc.get_batch(['HP', 'UNKNOWN'], 'en', 'zh-CN'),
            (['生命值', None], [1]),
        )

        st = tc.stats()
        self.assertEqual(st['entries'], 3)
        self.assertGreater(st['size_bytes'], 0)
        self.assertGreater(st['size_kb'], 0.0)
        self.assertNotEqual(st['size_text'], '0 B')
        self.assertTrue(os.path.exists(tc._CACHE_DB))

        tc.clear()

        for suffix in ('', '-wal', '-shm'):
            self.assertFalse(os.path.exists(tc._CACHE_DB + suffix))
        self.assertEqual(
            tc.stats(),
            {'entries': 0, 'size_bytes': 0, 'size_kb': 0.0, 'size_text': '0 B'},
        )

        # 清空后可继续正常写入与查询
        tc.put('新词条', 'New Entry', 'zh-CN', 'en')
        self.assertEqual(tc.get('新词条', 'zh-CN', 'en'), 'New Entry')
        self.assertEqual(tc.stats()['entries'], 1)

    def test_concurrent_clear_and_read_write_thread_safe(self):
        tc.put_batch(['t1', 't2'], ['译1', '译2'], 'zh-CN', 'en')
        errors = []
        stop_evt = threading.Event()

        def _reader_writer():
            try:
                for i in range(40):
                    if stop_evt.is_set():
                        break
                    tc.put_batch([f'k{i}'], [f'v{i}'], 'en', 'zh-CN')
                    tc.get_batch([f'k{i}', 't1'], 'en', 'zh-CN')
                    tc.stats()
            except Exception as exc:
                errors.append(exc)

        def _clearer():
            try:
                for _ in range(12):
                    if stop_evt.is_set():
                        break
                    tc.clear()
            except Exception as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=_reader_writer),
            threading.Thread(target=_reader_writer),
            threading.Thread(target=_clearer),
        ]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=10)
        stop_evt.set()

        self.assertEqual(errors, [])

    def test_lru_eviction_and_tier_isolation(self):
        import time as _t

        orig_max = tc._MAX_ENTRIES
        try:
            tc._MAX_ENTRIES = 3
            tc.put('a', '甲', 'ja', 'zh-CN', tier='ai')
            _t.sleep(0.01)
            tc.put('b', '乙', 'ja', 'zh-CN', tier='ai')
            _t.sleep(0.01)
            tc.put('c', '丙', 'ja', 'zh-CN', tier='ai')
            _t.sleep(0.01)
            # 访问 'a' 刷新其 LRU 访问时间，使 'b' 成为最久未使用条目
            self.assertEqual(tc.get('a', 'ja', 'zh-CN'), '甲')
            _t.sleep(0.01)
            tc.put('d', '丁', 'ja', 'zh-CN', tier='ai')

            self.assertEqual(tc.get('a', 'ja', 'zh-CN'), '甲')
            self.assertIsNone(tc.get('b', 'ja', 'zh-CN'))
            self.assertEqual(tc.get('d', 'ja', 'zh-CN'), '丁')

            # tier='mt' 在 prefer_tier='ai' 时应视为未命中，本地/默认模式仍可命中
            tc.put('mt_src', '机翻旧值', 'ja', 'zh-CN', tier='mt')
            self.assertEqual(tc.get_batch(['mt_src'], 'ja', 'zh-CN', 'ai'), ([None], [0]))
            self.assertEqual(tc.get_batch(['mt_src'], 'ja', 'zh-CN'), (['机翻旧值'], []))
            tc.put('mt_src', 'AI精翻', 'ja', 'zh-CN', tier='ai')
            self.assertEqual(tc.get_batch(['mt_src'], 'ja', 'zh-CN', 'ai'), (['AI精翻'], []))
        finally:
            tc._MAX_ENTRIES = orig_max

    def test_lru_orders_reads_and_writes_within_one_clock_tick(self):
        with patch.object(tc, '_MAX_ENTRIES', 3), patch.object(tc, 'time') as clock:
            clock.time.return_value = 1000.0
            tc.put_batch(['a', 'b'], ['甲', '乙'], 'ja', 'zh-CN')
            tc.put('c', '丙', 'ja', 'zh-CN')
            self.assertEqual(tc.get_batch(['a', 'b'], 'ja', 'zh-CN'), (['甲', '乙'], []))
            tc.put('d', '丁', 'ja', 'zh-CN')
            self.assertIsNone(tc.get('c', 'ja', 'zh-CN'))
            self.assertEqual(tc.get_batch(['a', 'b', 'd'], 'ja', 'zh-CN'), (['甲', '乙', '丁'], []))

    def test_l1_hit_skips_sqlite_read_and_eviction_clears_l1(self):
        import sqlite3 as _sqlite3
        import time as _t

        orig_max = tc._MAX_ENTRIES
        try:
            tc._MAX_ENTRIES = 3
            tc.put('k1', 'v1', 'ja', 'zh-CN', tier='ai')
            _t.sleep(0.01)
            tc.put('k2', 'v2', 'ja', 'zh-CN', tier='ai')
            _t.sleep(0.01)
            tc.put('k3', 'v3', 'ja', 'zh-CN', tier='ai')

            # L1 热命中时不得再触发 SQLite connect / execute，也不得回退磁盘写入
            with patch.object(tc, '_get_conn', side_effect=AssertionError('L1 hit should skip SQLite')):
                self.assertEqual(tc.get('k1', 'ja', 'zh-CN'), 'v1')
                self.assertEqual(tc.get_batch(['k1', 'k2'], 'ja', 'zh-CN'), (['v1', 'v2'], []))

            # L1 命中刷新了 _pending_touches，并在下一次写入前落盘；写入 k4 淘汰最旧的 k3，同时清理 L1
            _t.sleep(0.02)
            self.assertEqual(tc.get('k1', 'ja', 'zh-CN'), 'v1')
            _t.sleep(0.02)
            tc.put('k4', 'v4', 'ja', 'zh-CN', tier='ai')

            # k3 应已从 SQLite 与 L1 中同步淘汰（k2 或 k3 被删后直接读不到），k1 保留
            self.assertEqual(tc.get('k1', 'ja', 'zh-CN'), 'v1')
            self.assertIsNone(tc.get('k3', 'ja', 'zh-CN'))
            # 直接校验底层数据库已无 k3，且 L1 未返回陈旧数据
            raw_conn = _sqlite3.connect(tc._CACHE_DB)
            try:
                cnt = raw_conn.execute(
                    'SELECT COUNT(*) FROM cache WHERE text_hash=?',
                    (tc._hash_text('k3'),),
                ).fetchone()[0]
                self.assertEqual(cnt, 0)
            finally:
                raw_conn.close()
        finally:
            tc._MAX_ENTRIES = orig_max


class CacheSettingsUiAndI18nTests(_IsolatedCacheMixin, unittest.TestCase):
    def test_settings_panel_cache_ui_simple_and_pro_and_warning_dialog(self):
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication, QMessageBox
        from foxo.config import config
        from foxo.i18n import tr
        from foxo.ui.settings_window import SettingsPanel

        app = QApplication.instance() or QApplication([])
        orig_mode = config.get('settings_mode', 'simple')
        orig_lang = config.get('language', 'zh')
        panel = None

        try:
            config['language'] = 'zh'
            for mode in ('simple', 'pro'):
                config['settings_mode'] = mode
                with patch('foxo.ui.settings_window.save_config'):
                    panel = SettingsPanel(logo_icon=QIcon())
                    panel._switch_tab('perf')
                    app.processEvents()

                    self.assertIsNotNone(panel._cache_size_label)
                    self.assertIsNotNone(panel._clear_cache_btn)
                    self.assertIn('0 B', panel._cache_size_label.text())
                    self.assertIn('0 条', panel._cache_size_label.text())
                    self.assertFalse(panel._clear_cache_btn.isEnabled())

                    tc.put_batch(['攻撃力', '魔力'], ['攻击力', '魔法值'], 'ja', 'zh-CN')
                    st = tc.stats()
                    self.assertEqual(st['entries'], 2)
                    panel._refresh_cache_stats()
                    self.assertIn(st['size_text'], panel._cache_size_label.text())
                    self.assertIn(f'{st["entries"]} 条', panel._cache_size_label.text())
                    self.assertTrue(panel._clear_cache_btn.isEnabled())

                    # 取消清除：弹出明确风险提示且默认选中 No，不清除缓存
                    with patch(
                        'foxo.ui.settings_window._show_message_box',
                        return_value=QMessageBox.No,
                    ) as mock_box:
                        panel._clear_cache_btn.click()

                    self.assertEqual(mock_box.call_count, 1)
                    _, icon, title, text, buttons, default = mock_box.call_args[0]
                    self.assertEqual(icon, QMessageBox.Warning)
                    self.assertEqual(title, tr('确认清除翻译结果缓存？'))
                    self.assertEqual(buttons, QMessageBox.Yes | QMessageBox.No)
                    self.assertEqual(default, QMessageBox.No)
                    for kw in ('丢失', '变慢', '费用', '不可撤销'):
                        self.assertIn(kw, text)
                    self.assertEqual(tc.stats()['entries'], 2)

                    # 确认清除：执行 clear()、刷新为空状态并弹出完成提示
                    with patch(
                        'foxo.ui.settings_window._show_message_box',
                        side_effect=[QMessageBox.Yes, QMessageBox.Ok],
                    ) as mock_box:
                        panel._clear_cache_btn.click()

                    self.assertEqual(mock_box.call_count, 2)
                    self.assertEqual(
                        tc.stats(),
                        {'entries': 0, 'size_bytes': 0, 'size_kb': 0.0, 'size_text': '0 B'},
                    )
                    self.assertIn('0 B', panel._cache_size_label.text())
                    self.assertIn('0 条', panel._cache_size_label.text())
                    self.assertFalse(panel._clear_cache_btn.isEnabled())

                    done_args = mock_box.call_args_list[1][0]
                    self.assertEqual(done_args[1], QMessageBox.Information)
                    self.assertEqual(done_args[2], tr('缓存已清除'))

                    panel.close()
                    panel = None
        finally:
            if panel is not None:
                panel.close()
            config['settings_mode'] = orig_mode
            config['language'] = orig_lang

    def test_i18n_cache_keys_and_no_emojis(self):
        from foxo.i18n import _TRANSLATIONS

        keys = [
            '当前缓存：{size}（{entries} 条）',
            '当前缓存：不可用',
            '清除缓存',
            '当前暂无可清除的缓存',
            '确认清除翻译结果缓存？',
            '当前缓存：{size}（共 {entries} 条记录）。\n\n清除翻译缓存会带来以下影响与风险：\n1. 历史译文全部丢失：已缓存的游戏文本需要重新请求翻译，无法再 0 延迟直接复用。\n2. 翻译速度明显变慢：再次进入相同游戏界面或对话时，需重新等待网络与 AI 响应，画面刷新延迟增加。\n3. 增加接口费用与额度消耗：使用付费 AI API（按 Token 计费）时，重复内容将重新计费或消耗额度。\n4. 不可撤销：缓存数据库清空后无法恢复（不影响游戏词库包与软件设置）。\n\n确定要继续清除吗？',
            '缓存已清除',
            '翻译结果缓存已清空，已释放 {size}（原 {entries} 条记录）。',
            '清除失败',
            '清除翻译缓存时出错：{err}',
        ]
        emoji_re = re.compile(r'[\U0001F300-\U0001FAFF\u2600-\u27BF]')
        placeholder_re = re.compile(r'\{(\w+)\}')

        for k in keys:
            self.assertIn(k, _TRANSLATIONS)
            en = _TRANSLATIONS[k].get('en', '')
            self.assertTrue(en)
            self.assertIsNone(emoji_re.search(k))
            self.assertIsNone(emoji_re.search(en))
            self.assertEqual(set(placeholder_re.findall(k)), set(placeholder_re.findall(en)))
            # 验证英文模板可正常 format
            en.format(size='1.0 KB', entries=5, err='err')

    def test_per_game_pack_isolation_eviction_migration_and_selective_clear(self):
        import sqlite3 as _sqlite3
        import time as _t
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication, QMessageBox
        from foxo.config import config
        from foxo.translation import _cache_key
        from foxo.ui.settings_window import SettingsPanel

        orig_pack = config.get('active_game_pack', 'azur_promilia')
        orig_max = tc._MAX_ENTRIES
        try:
            # 1. 不同游戏写入相同原文互不串译（含 L1 与 SQLite）
            tc.put('ブレイク', '失衡', 'ja', 'zh-CN', tier='ai', game_pack='azur_promilia')
            tc.put('ブレイク', '破防', 'ja', 'zh-CN', tier='ai', game_pack='umamusume')
            self.assertEqual(tc.get('ブレイク', 'ja', 'zh-CN', game_pack='azur_promilia'), '失衡')
            self.assertEqual(tc.get('ブレイク', 'ja', 'zh-CN', game_pack='umamusume'), '破防')
            self.assertIsNone(tc.get('ブレイク', 'ja', 'zh-CN', game_pack='none'))

            # 切换 config['active_game_pack'] 自动路由到对应分区，且 translation._cache_key 同步隔离
            config['active_game_pack'] = 'azur_promilia'
            k_ap = _cache_key('ブレイク', 'ja', 'zh-CN')
            self.assertEqual(tc.get('ブレイク', 'ja', 'zh-CN'), '失衡')
            config['active_game_pack'] = 'umamusume'
            k_uma = _cache_key('ブレイク', 'ja', 'zh-CN')
            self.assertEqual(tc.get('ブレイク', 'ja', 'zh-CN'), '破防')
            self.assertNotEqual(k_ap, k_uma)

            # 2. stats(game_pack=...) 与 stats_by_pack() 分别统计
            self.assertEqual(tc.stats(game_pack='azur_promilia')['entries'], 1)
            self.assertEqual(tc.stats(game_pack='umamusume')['entries'], 1)
            self.assertEqual(tc.stats()['entries'], 2)
            self.assertEqual(tc.stats_by_pack(), {'azur_promilia': 1, 'umamusume': 1})

            # 3. 每游戏独立 LRU 淘汰配额：game_a 写满淘汰不影响 game_b
            tc._MAX_ENTRIES = 2
            tc.put('a1', '译1', 'ja', 'zh-CN', tier='ai', game_pack='game_a')
            _t.sleep(0.01)
            tc.put('a2', '译2', 'ja', 'zh-CN', tier='ai', game_pack='game_a')
            _t.sleep(0.01)
            tc.put('a3', '译3', 'ja', 'zh-CN', tier='ai', game_pack='game_a')
            self.assertEqual(tc.get('ブレイク', 'ja', 'zh-CN', game_pack='azur_promilia'), '失衡')
            self.assertEqual(tc.get('ブレイク', 'ja', 'zh-CN', game_pack='umamusume'), '破防')

            # 4. clear(game_pack=...) 仅清空目标游戏，保留其他游戏
            tc.clear(game_pack='umamusume')
            self.assertIsNone(tc.get('ブレイク', 'ja', 'zh-CN', game_pack='umamusume'))
            self.assertEqual(tc.get('ブレイク', 'ja', 'zh-CN', game_pack='azur_promilia'), '失衡')

            # 5. 设置「性能」页「清除当前游戏」按钮仅清当前游戏缓存
            tc.put('専用詞', '专属词', 'ja', 'zh-CN', tier='ai', game_pack='umamusume')
            config['active_game_pack'] = 'umamusume'
            app = QApplication.instance() or QApplication([])
            panel = None
            try:
                with patch('foxo.ui.settings_window.save_config'):
                    panel = SettingsPanel(logo_icon=QIcon())
                    panel._switch_tab('perf')
                    app.processEvents()
                    self.assertIsNotNone(panel._clear_current_cache_btn)
                    self.assertTrue(panel._clear_current_cache_btn.isEnabled())
                    with patch(
                        'foxo.ui.settings_window._show_message_box',
                        side_effect=[QMessageBox.Yes, QMessageBox.Ok],
                    ):
                        panel._clear_current_cache_btn.click()
                    self.assertIsNone(tc.get('専用詞', 'ja', 'zh-CN', game_pack='umamusume'))
                    self.assertEqual(tc.get('ブレイク', 'ja', 'zh-CN', game_pack='azur_promilia'), '失衡')
            finally:
                if panel is not None:
                    panel.close()

            # 6. 旧版无 game_pack 列的 SQLite 库自动无损迁移至 azur_promilia
            tc.clear()
            raw = _sqlite3.connect(tc._CACHE_DB)
            try:
                raw.execute('''
                    CREATE TABLE cache (
                        text_hash TEXT,
                        src_lang TEXT,
                        dest_lang TEXT,
                        original TEXT,
                        translated TEXT,
                        created_at REAL,
                        last_used_at REAL,
                        tier TEXT,
                        PRIMARY KEY (text_hash, src_lang, dest_lang)
                    )
                ''')
                raw.execute(
                    'INSERT INTO cache VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                    (tc._hash_text('星臨者'), 'ja', 'zh-CN', '星臨者', '星临者', 100.0, 100.0, 'ai'),
                )
                raw.commit()
            finally:
                raw.close()

            self.assertEqual(tc.get('星臨者', 'ja', 'zh-CN', game_pack='azur_promilia'), '星临者')
            self.assertIsNone(tc.get('星臨者', 'ja', 'zh-CN', game_pack='umamusume'))
        finally:
            tc._MAX_ENTRIES = orig_max
            config['active_game_pack'] = orig_pack


if __name__ == '__main__':
    unittest.main()
