"""本地运行日志落盘、滚动淘汰与脱敏导出单元测试"""

import json
import os
import sys
import tempfile
import unittest
import zipfile

from foxo import logger as logger_mod


class TestLoggerModule(unittest.TestCase):
    def tearDown(self):
        logger_mod.shutdown_logging()

    def test_install_tee_stdout_stderr_and_shutdown_restore(self):
        orig_out = sys.stdout
        orig_err = sys.stderr
        orig_hook = sys.excepthook
        with tempfile.TemporaryDirectory() as tmpdir:
            log_path = logger_mod.install_logging(logs_dir=tmpdir, max_files=5, max_file_bytes=65536)
            self.assertIsNotNone(log_path)
            self.assertTrue(os.path.isfile(log_path))

            print('hello foxo stdout line')
            print('hello foxo stderr line', file=sys.stderr)
            logger_mod.flush_logging()
            logger_mod.shutdown_logging()

            self.assertIs(sys.stdout, orig_out)
            self.assertIs(sys.stderr, orig_err)
            self.assertIs(sys.excepthook, orig_hook)

            with open(log_path, 'r', encoding='utf-8') as f:
                content = f.read()
            self.assertIn('Foxo v', content)
            self.assertIn('[OUT] hello foxo stdout line', content)
            self.assertIn('[ERR] hello foxo stderr line', content)

    def test_prune_old_logs_by_max_files_deletes_oldest(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            created = []
            for idx in range(7):
                p = os.path.join(tmpdir, f'foxo_20261208_12000{idx}_100.log')
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(f'log-{idx}\n')
                os.utime(p, (1700000000 + idx * 10, 1700000000 + idx * 10))
                created.append(p)
            # 非 Foxo 日志文件不应被误删
            other = os.path.join(tmpdir, 'notes.txt')
            with open(other, 'w', encoding='utf-8') as f:
                f.write('keep me')

            removed = logger_mod.prune_old_logs(logs_dir=tmpdir, max_files=4)
            self.assertEqual(len(removed), 3)
            self.assertEqual(removed, created[:3])

            remaining = logger_mod.list_log_files(tmpdir)
            self.assertEqual(remaining, created[3:])
            self.assertTrue(os.path.isfile(other))

    def test_prune_old_logs_by_total_bytes_keeps_newest(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            created = []
            for idx in range(5):
                p = os.path.join(tmpdir, f'foxo_20261208_13000{idx}_200.log')
                with open(p, 'w', encoding='utf-8') as f:
                    f.write('x' * 1000)
                os.utime(p, (1700000000 + idx * 10, 1700000000 + idx * 10))
                created.append(p)

            removed = logger_mod.prune_old_logs(logs_dir=tmpdir, max_files=10, max_total_bytes=2200)
            self.assertEqual(removed, created[:3])
            self.assertEqual(logger_mod.list_log_files(tmpdir), created[3:])

            # 即使单个最新文件超过 total_bytes，也至少保留最新 1 份
            removed2 = logger_mod.prune_old_logs(logs_dir=tmpdir, max_files=10, max_total_bytes=100)
            self.assertEqual(removed2, [created[3]])
            self.assertEqual(logger_mod.list_log_files(tmpdir), [created[4]])

    def test_auto_rotate_on_file_size_and_prune(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            logger_mod.install_logging(logs_dir=tmpdir, max_files=3, max_file_bytes=1024)
            for i in range(45):
                print(f'line-{i:03d}-' + ('A' * 120))
            logger_mod.flush_logging()
            logger_mod.shutdown_logging()

            files = logger_mod.list_log_files(tmpdir)
            self.assertGreaterEqual(len(files), 2)
            self.assertLessEqual(len(files), 3)

    def test_sanitize_and_export_logs_zip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = os.path.join(tmpdir, 'foxo_20261208_140000_300.log')
            with open(log_file, 'w', encoding='utf-8') as f:
                f.write(
                    'Authorization: Bearer secret_token_123456789\n'
                    'key=sk-abcdefgh12345678\n'
                    '{"api_key": "my-private-key-999", "secret": "top-secret-abc"}\n'
                )

            cfg = {
                'translation_source': 'ai',
                'ai': {
                    'base_url': 'https://api.example.com/v1',
                    'api_key': 'sk-live-secret-99999999',
                    'model': 'qwen-flash',
                },
                'baidu': {'appid': '123456', 'secret': 'baidu-secret-xyz'},
                'profile': {'email': 'user@example.com'},
            }
            zip_path = os.path.join(tmpdir, 'out', 'exported.zip')
            res = logger_mod.export_logs_zip(
                zip_path,
                logs_dir=tmpdir,
                config_snapshot=cfg,
                extra_info={'dxgi_available': True},
            )
            self.assertEqual(res['log_count'], 1)
            self.assertTrue(os.path.isfile(zip_path))
            self.assertGreater(res['zip_bytes'], 0)

            with zipfile.ZipFile(zip_path, 'r') as zf:
                names = set(zf.namelist())
                self.assertIn('diagnostics.json', names)
                self.assertIn('logs/foxo_20261208_140000_300.log', names)

                diag = json.loads(zf.read('diagnostics.json').decode('utf-8'))
                self.assertEqual(diag['config']['ai']['api_key'], '<REDACTED>')
                self.assertEqual(diag['config']['baidu']['secret'], '<REDACTED>')
                self.assertEqual(diag['config']['baidu']['appid'], '<REDACTED>')
                self.assertEqual(diag['config']['profile']['email'], '<REDACTED>')
                self.assertEqual(diag['config']['ai']['model'], 'qwen-flash')
                self.assertTrue(diag['extra_info']['dxgi_available'])

                log_text = zf.read('logs/foxo_20261208_140000_300.log').decode('utf-8')
                self.assertNotIn('secret_token_123456789', log_text)
                self.assertNotIn('sk-abcdefgh12345678', log_text)
                self.assertNotIn('my-private-key-999', log_text)
                self.assertNotIn('top-secret-abc', log_text)
                self.assertIn('[REDACTED]', log_text)

    def test_clear_logs_removes_historical_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            for idx in range(3):
                p = os.path.join(tmpdir, f'foxo_20261208_15000{idx}_400.log')
                with open(p, 'w', encoding='utf-8') as f:
                    f.write('hello\n')
            removed = logger_mod.clear_logs(logs_dir=tmpdir)
            self.assertEqual(removed, 3)
            self.assertEqual(logger_mod.list_log_files(tmpdir), [])

    def test_sanitize_redacts_gemini_xai_deepl_and_extra_info(self):
        sample = (
            'gemini=AIzaSyA1234567890abcdefghijkLMNOP '
            'xai=xai-1234567890abcdef '
            'deepl=12345678-1234-1234-1234-1234567890ab:fx '
            'x-api-key: raw-header-secret-99 '
            'appid=202699998888'
        )
        cleaned = logger_mod.sanitize_log_text(sample)
        self.assertNotIn('AIzaSyA1234567890', cleaned)
        self.assertNotIn('xai-1234567890abcdef', cleaned)
        self.assertNotIn('12345678-1234-1234-1234-1234567890ab:fx', cleaned)
        self.assertNotIn('raw-header-secret-99', cleaned)
        self.assertNotIn('202699998888', cleaned)

        with tempfile.TemporaryDirectory() as tmpdir:
            zip_path = os.path.join(tmpdir, 'diag.zip')
            logger_mod.export_logs_zip(
                zip_path,
                logs_dir=tmpdir,
                config_snapshot={},
                extra_info={'api_key': 'AIzaSyA1234567890abcdefghijkLMNOP', 'note': 'xai-1234567890abcdef'},
            )
            with zipfile.ZipFile(zip_path, 'r') as zf:
                diag = json.loads(zf.read('diagnostics.json').decode('utf-8'))
            self.assertEqual(diag['extra_info']['api_key'], '<REDACTED>')
            self.assertNotIn('xai-1234567890abcdef', diag['extra_info']['note'])


if __name__ == '__main__':
    unittest.main()
