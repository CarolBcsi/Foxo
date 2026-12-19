"""更新器与设置「关于」页单元测试"""

import io
import json
import os
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch
import zipfile

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

from foxo import __version__
from foxo.config import AUTHOR_BILIBILI_URL, AUTHOR_NAME, DEFAULT_CONFIG, config
from foxo.i18n import get_language, set_language, tr
from foxo.updater import (
    DEFAULT_RELEASE_ASSET_NAME,
    FOXO_INSTALLER_TRAILER_MAGIC,
    UpdateInfo,
    build_mirror_url,
    check_for_updates,
    cleanup_stale_update_dir,
    download_update_asset,
    get_github_repo_url,
    get_local_release_notes,
    is_installer_asset,
    is_newer_version,
    normalize_repo,
    parse_version,
    prepare_windows_exe_update,
    select_release_asset,
)


class _FakeResponse:
    def __init__(self, status_code=200, json_data=None, text='', chunks=None, headers=None):
        self.status_code = status_code
        self._json_data = json_data
        self.text = text
        self._chunks = chunks or []
        self.headers = headers or {}
        self.closed = False

    def json(self):
        if isinstance(self._json_data, Exception):
            raise self._json_data
        if self._json_data is None:
            raise ValueError('Not JSON')
        return self._json_data

    def iter_content(self, chunk_size=65536):
        for chunk in self._chunks:
            yield chunk

    def close(self):
        self.closed = True


class _FakeSession:
    def __init__(self, routes):
        self._routes = routes
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        handler = self._routes.get(url)
        if handler is None:
            raise RuntimeError(f'Unexpected URL: {url}')
        if callable(handler):
            return handler(url, **kwargs)
        if isinstance(handler, Exception):
            raise handler
        return handler


class TestUpdaterLogic(unittest.TestCase):
    def test_parse_and_compare_versions(self):
        self.assertEqual(parse_version('v1.2.3'), ((1, 2, 3), 1, ''))
        self.assertEqual(parse_version('V2.0.0-beta.1'), ((2, 0, 0), 0, 'beta.1'))
        self.assertTrue(is_newer_version('v1.0.1', '1.0.0'))
        self.assertTrue(is_newer_version('1.1.0', '1.0.9'))
        self.assertTrue(is_newer_version('1.0.0', '1.0.0-beta.2'))
        self.assertTrue(is_newer_version('1.0.0-beta.10', '1.0.0-beta.2'))
        self.assertFalse(is_newer_version('v1.0.0', '1.0.0'))
        self.assertFalse(is_newer_version('0.9.9', '1.0.0'))

    def test_normalize_repo_and_url(self):
        self.assertEqual(normalize_repo(''), '')
        self.assertEqual(normalize_repo('invalid'), '')
        self.assertEqual(normalize_repo('https://gitlab.com/a/b'), '')
        self.assertEqual(normalize_repo('owner/Foxo'), 'owner/Foxo')
        self.assertEqual(normalize_repo('https://github.com/owner/Foxo.git/'), 'owner/Foxo')
        self.assertEqual(normalize_repo('github.com/owner/Foxo'), 'owner/Foxo')
        self.assertEqual(get_github_repo_url(''), '')
        self.assertEqual(get_github_repo_url('owner/Foxo'), 'https://github.com/owner/Foxo')

    def test_build_mirror_url_and_select_asset(self):
        self.assertEqual(
            build_mirror_url('https://gh-proxy.com', 'https://github.com/a/b/releases/download/v1/Foxo.exe'),
            'https://gh-proxy.com/https://github.com/a/b/releases/download/v1/Foxo.exe',
        )
        self.assertEqual(
            build_mirror_url(
                'https://gh-proxy.com/',
                'https://gh-proxy.com/https://github.com/a/b/releases/download/v1/Foxo.exe',
            ),
            'https://gh-proxy.com/https://github.com/a/b/releases/download/v1/Foxo.exe',
        )
        assets = [
            {'name': 'Foxo.exe.sha256', 'browser_download_url': 'https://example.com/sha'},
            {'name': 'source.zip', 'browser_download_url': 'https://example.com/src.zip'},
            {'name': 'Foxo-1.1.0-win64.exe', 'browser_download_url': 'https://example.com/Foxo.exe'},
        ]
        selected = select_release_asset(assets)
        self.assertIsNotNone(selected)
        self.assertEqual(selected['name'], 'Foxo-1.1.0-win64.exe')

        # 同时存在安装程序与便携单文件时，优先选择安装程序
        assets_with_setup = assets + [
            {'name': 'Foxo-Setup.exe', 'browser_download_url': 'https://example.com/Foxo-Setup.exe'},
        ]
        selected_setup = select_release_asset(assets_with_setup)
        self.assertIsNotNone(selected_setup)
        self.assertEqual(selected_setup['name'], 'Foxo-Setup.exe')

    def test_check_for_updates_unconfigured_does_not_call_network(self):
        session = _FakeSession({})
        info = check_for_updates(current_version='1.0.0', repo='', session=session)
        self.assertEqual(info.status, 'unconfigured')
        self.assertEqual(info.current_version, '1.0.0')
        self.assertFalse(info.has_update)
        self.assertEqual(info.release_notes, get_local_release_notes())
        self.assertEqual(session.calls, [])

    def test_check_for_updates_github_official_success(self):
        api_url = 'https://api.github.com/repos/testuser/Foxo/releases/latest'
        payload = {
            'tag_name': 'v1.2.0',
            'name': 'Foxo v1.2.0',
            'body': '新增自动更新功能与公告展示',
            'published_at': '2026-11-26T10:00:00Z',
            'html_url': 'https://github.com/testuser/Foxo/releases/tag/v1.2.0',
            'assets': [
                {
                    'name': 'Foxo.exe',
                    'browser_download_url': 'https://github.com/testuser/Foxo/releases/download/v1.2.0/Foxo.exe',
                    'size': 102400,
                }
            ],
        }
        session = _FakeSession({api_url: _FakeResponse(200, json_data=payload)})
        info = check_for_updates(
            current_version='1.0.0',
            repo='testuser/Foxo',
            mirrors=('https://mirror.example/',),
            session=session,
        )
        self.assertEqual(info.status, 'update_available')
        self.assertTrue(info.has_update)
        self.assertEqual(info.latest_version, '1.2.0')
        self.assertEqual(info.source_type, 'github')
        self.assertEqual(info.source_label, 'GitHub 官方源')
        self.assertEqual(info.release_notes, '新增自动更新功能与公告展示')
        self.assertEqual(info.asset_name, 'Foxo.exe')
        self.assertEqual(len(session.calls), 1)

    def test_check_for_updates_fallback_to_mirror_json_then_atom(self):
        api_url = 'https://api.github.com/repos/testuser/Foxo/releases/latest'
        atom_url = 'https://github.com/testuser/Foxo/releases.atom'
        m1 = 'https://m1.example/'
        m2 = 'https://m2.example/'

        # Case 1: 官方失败 -> m1 JSON 成功
        payload = {
            'tag_name': 'v1.0.0',
            'name': 'Foxo v1.0.0',
            'body': '当前稳定版本',
            'published_at': '2026-11-26T00:00:00Z',
            'assets': [],
        }
        session_json = _FakeSession({
            api_url: ConnectionError('timeout'),
            build_mirror_url(m1, api_url): _FakeResponse(200, json_data=payload),
        })
        info1 = check_for_updates(
            current_version='1.0.0',
            repo='testuser/Foxo',
            mirrors=(m1, m2),
            session=session_json,
        )
        self.assertEqual(info1.status, 'up_to_date')
        self.assertFalse(info1.has_update)
        self.assertEqual(info1.source_type, 'mirror')
        self.assertIn('m1.example', info1.source_label)
        self.assertEqual(info1.mirror_prefix, m1)

        # Case 2: 官方失败 -> m1 API 返回 HTML -> 回退 m1 releases.atom
        atom_xml = '''<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <id>tag:github.com,2008:Repository/1/v1.3.0</id>
            <updated>2026-11-27T08:30:00Z</updated>
            <link rel="alternate" type="text/html" href="https://github.com/testuser/Foxo/releases/tag/v1.3.0"/>
            <title>Foxo v1.3.0</title>
            <content type="html">&lt;p&gt;优化识别速度&lt;/p&gt;</content>
          </entry>
        </feed>'''
        session_atom = _FakeSession({
            api_url: ConnectionError('blocked'),
            build_mirror_url(m1, api_url): _FakeResponse(200, text='<html>blocked</html>'),
            build_mirror_url(m1, atom_url): _FakeResponse(200, text=atom_xml),
        })
        info2 = check_for_updates(
            current_version='1.0.0',
            repo='testuser/Foxo',
            mirrors=(m1,),
            session=session_atom,
        )
        self.assertEqual(info2.status, 'update_available')
        self.assertTrue(info2.has_update)
        self.assertEqual(info2.latest_version, '1.3.0')
        self.assertEqual(info2.release_notes, '优化识别速度')
        self.assertEqual(info2.source_type, 'mirror')
        self.assertEqual(
            info2.asset_url,
            f'https://github.com/testuser/Foxo/releases/download/v1.3.0/{DEFAULT_RELEASE_ASSET_NAME}',
        )

    def test_check_for_updates_all_failed_returns_error(self):
        api_url = 'https://api.github.com/repos/testuser/Foxo/releases/latest'
        atom_url = 'https://github.com/testuser/Foxo/releases.atom'
        m1 = 'https://m1.example/'
        session = _FakeSession({
            api_url: ConnectionError('no route'),
            build_mirror_url(m1, api_url): _FakeResponse(502),
            build_mirror_url(m1, atom_url): _FakeResponse(502),
        })
        info = check_for_updates(
            current_version='1.0.0',
            repo='testuser/Foxo',
            mirrors=(m1,),
            session=session,
        )
        self.assertEqual(info.status, 'error')
        self.assertTrue(bool(info.error))
        self.assertEqual(info.release_notes, get_local_release_notes())

    def test_download_update_asset_fallback_validation_and_cancel(self):
        raw_url = 'https://github.com/testuser/Foxo/releases/download/v1.1.0/Foxo.exe'
        m1 = 'https://m1.example/'
        m2 = 'https://m2.example/'
        valid_pe = b'MZ' + b'\x00' * 128

        with tempfile.TemporaryDirectory() as tmpdir:
            # 直连返回伪造 HTML 错误页 + m1 404 -> 回退 m2 成功
            session = _FakeSession({
                raw_url: _FakeResponse(
                    200,
                    chunks=[b'<html>not an exe</html>'],
                    headers={'Content-Length': '23'},
                ),
                build_mirror_url(m1, raw_url): _FakeResponse(404),
                build_mirror_url(m2, raw_url): _FakeResponse(
                    200,
                    chunks=[valid_pe[:64], valid_pe[64:]],
                    headers={'Content-Length': str(len(valid_pe))},
                ),
            })
            progress_events = []
            path, src = download_update_asset(
                raw_url,
                tmpdir,
                asset_name='Foxo.exe',
                mirrors=(m1, m2),
                progress_cb=lambda d, t, s: progress_events.append((d, t, s)),
                session=session,
            )
            self.assertTrue(os.path.isfile(path))
            self.assertIn('m2.example', src)
            self.assertEqual(progress_events[-1][0], len(valid_pe))
            self.assertFalse(os.path.exists(path + '.part'))

            # 取消下载立即中断
            cancel_evt = threading.Event()
            cancel_evt.set()
            with self.assertRaises(RuntimeError) as ctx:
                download_update_asset(
                    raw_url,
                    tmpdir,
                    asset_name='Foxo.exe',
                    mirrors=(m1,),
                    cancel_event=cancel_evt,
                    session=session,
                )
            self.assertIn('取消', str(ctx.exception))

    def test_prepare_windows_exe_update_exe_and_zip(self):
        valid_pe = b'MZ' + b'\x90' * 64
        with tempfile.TemporaryDirectory() as tmpdir:
            target_exe = os.path.join(tmpdir, 'Foxo.exe')
            with open(target_exe, 'wb') as f:
                f.write(b'MZ' + b'\x01' * 16)

            # 1) 直接 .exe
            dl_exe = os.path.join(tmpdir, 'dl.exe')
            with open(dl_exe, 'wb') as f:
                f.write(valid_pe)
            stage_1 = os.path.join(tmpdir, 'stage1')
            bat_path, staged_exe = prepare_windows_exe_update(
                dl_exe,
                target_exe=target_exe,
                pid=99999,
                staging_dir=stage_1,
            )
            self.assertTrue(os.path.isfile(bat_path))
            self.assertTrue(os.path.isfile(staged_exe))
            with open(bat_path, 'rb') as f:
                raw_bat = f.read()
            self.assertIn(b'\r\n', raw_bat)
            self.assertNotIn(b'chcp 65001', raw_bat)
            self.assertIn(b'TARGET_PID=99999', raw_bat)

            # 2) .zip 解压提取 Foxo.exe
            dl_zip = os.path.join(tmpdir, 'Foxo-1.1.0.zip')
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w') as zf:
                zf.writestr('Foxo/README.txt', 'notes')
                zf.writestr('Foxo/Foxo.exe', valid_pe)
            with open(dl_zip, 'wb') as f:
                f.write(buf.getvalue())
            stage_2 = os.path.join(tmpdir, 'stage2')
            bat2, staged2 = prepare_windows_exe_update(
                dl_zip,
                target_exe=target_exe,
                pid=88888,
                staging_dir=stage_2,
            )
            self.assertTrue(os.path.isfile(bat2))
            with open(staged2, 'rb') as f:
                self.assertEqual(f.read(), valid_pe)

            # 3) 安装程序 .exe（按文件名或 FOXOSFX1 尾部魔数识别）走静默覆盖更新参数
            self.assertTrue(is_installer_asset('Foxo-Setup.exe'))
            self.assertFalse(is_installer_asset('Foxo.exe'))
            dl_setup = os.path.join(tmpdir, 'Foxo-Setup-0.5.0.exe')
            with open(dl_setup, 'wb') as f:
                f.write(valid_pe + FOXO_INSTALLER_TRAILER_MAGIC)
            self.assertTrue(is_installer_asset(dl_setup))

            renamed_setup = os.path.join(tmpdir, 'custom_release.exe')
            with open(renamed_setup, 'wb') as f:
                f.write(valid_pe + FOXO_INSTALLER_TRAILER_MAGIC)
            self.assertTrue(is_installer_asset(renamed_setup))

            stage_3 = os.path.join(tmpdir, 'stage3')
            bat3, staged3 = prepare_windows_exe_update(
                dl_setup,
                target_exe=target_exe,
                pid=77777,
                staging_dir=stage_3,
            )
            self.assertTrue(os.path.isfile(bat3))
            self.assertTrue(os.path.isfile(staged3))
            with open(bat3, 'rb') as f:
                raw_bat3 = f.read()
            self.assertIn(b'\r\n', raw_bat3)
            self.assertNotIn(b'chcp 65001', raw_bat3)
            self.assertIn(b'/SILENT', raw_bat3)
            self.assertIn(b'TARGET_PID=77777', raw_bat3)
            self.assertIn(b'/WAITPID=%TARGET_PID%', raw_bat3)
            self.assertIn(b'INSTALL_DIR=', raw_bat3)

            # 4) 清理遗留 _update 目录
            stale_dir = os.path.join(tmpdir, '_update')
            os.makedirs(stale_dir, exist_ok=True)
            with open(os.path.join(stale_dir, 'old.exe'), 'wb') as f:
                f.write(b'test')
            self.assertTrue(cleanup_stale_update_dir(tmpdir))
            self.assertFalse(os.path.exists(stale_dir))
            self.assertFalse(cleanup_stale_update_dir(tmpdir))

    def test_installer_trailer_sha256_validation_and_direct_launch_meta(self):
        import hashlib
        import struct
        from foxo.updater import _validate_downloaded_file, _sanitize_http_url, launch_update_script

        self.assertEqual(_sanitize_http_url('javascript:alert(1)', 'https://fallback.test'), 'https://fallback.test')
        self.assertEqual(_sanitize_http_url('file:///C:/Windows/cmd.exe'), '')
        self.assertEqual(_sanitize_http_url('https://github.com/miaoyu2233/Foxo'), 'https://github.com/miaoyu2233/Foxo')

        with tempfile.TemporaryDirectory() as tmpdir:
            stub = b'MZ' + b'\x90' * 126
            payload = b'FOXO_LZMS1' + b'\x01\x02\x03\x04' * 16
            digest = hashlib.sha256(payload).digest()
            trailer = struct.pack('<QQQ', len(stub), len(payload), 1024) + digest + FOXO_INSTALLER_TRAILER_MAGIC
            good_setup = os.path.join(tmpdir, 'Foxo-Setup.exe')
            with open(good_setup, 'wb') as f:
                f.write(stub + payload + trailer)
            _validate_downloaded_file(good_setup, 'Foxo-Setup.exe')

            bad_setup = os.path.join(tmpdir, 'Foxo-Setup-bad.exe')
            tampered_payload = b'FOXO_LZMS1' + b'\xFF\xFE\xFD\xFC' * 16
            with open(bad_setup, 'wb') as f:
                f.write(stub + tampered_payload + trailer)
            with self.assertRaises(ValueError):
                _validate_downloaded_file(bad_setup, 'Foxo-Setup-bad.exe')

            # 截断的安装程序（仅有 MZ 头但缺失 FOXOSFX1 尾部校验）必须被拒绝
            truncated_setup = os.path.join(tmpdir, 'Foxo-Setup-trunc.exe')
            with open(truncated_setup, 'wb') as f:
                f.write(stub + payload[:32])
            with self.assertRaises(ValueError):
                _validate_downloaded_file(truncated_setup, 'Foxo-Setup-trunc.exe')

            # HTTP 下载流实际字节少于 Content-Length 时必须判定截断失败
            raw_url = 'https://github.com/testuser/Foxo/releases/download/v1.1.0/Foxo.exe'
            trunc_session = _FakeSession({
                raw_url: _FakeResponse(
                    200,
                    chunks=[b'MZ' + b'\x00' * 62],
                    headers={'Content-Length': '256'},
                ),
            })
            with self.assertRaises(RuntimeError):
                download_update_asset(
                    raw_url,
                    tmpdir,
                    asset_name='Foxo.exe',
                    mirrors=(),
                    session=trunc_session,
                )

            unicode_dir = os.path.join(tmpdir, '游戏目录%100')
            os.makedirs(unicode_dir, exist_ok=True)
            target_exe = os.path.join(unicode_dir, 'Foxo.exe')
            with open(target_exe, 'wb') as f:
                f.write(b'MZ' + b'\x00' * 16)
            stage = os.path.join(tmpdir, 'stage_u')
            bat_path, staged_setup = prepare_windows_exe_update(
                good_setup, target_exe=target_exe, pid=43210, staging_dir=stage,
            )
            with open(bat_path, 'rb') as f:
                self.assertIn(b'%%100', f.read())

            with patch('foxo.updater.subprocess.Popen') as mock_popen:
                launch_update_script(bat_path)
            mock_popen.assert_called_once()
            cmd_args = mock_popen.call_args[0][0]
            self.assertEqual(cmd_args[0], staged_setup)
            self.assertIn('/SILENT', cmd_args)
            self.assertIn(f'/DIR={unicode_dir}', cmd_args)
            self.assertIn('/WAITPID=43210', cmd_args)


class TestAboutTabAndI18n(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self._orig_mode = config.get('settings_mode', 'simple')
        self._orig_auto = config.get('auto_check_update', True)

    def tearDown(self):
        config['settings_mode'] = self._orig_mode
        config['auto_check_update'] = self._orig_auto

    def test_about_tab_ui_author_link_and_update_states(self):
        from foxo.ui.settings_window import SettingsPanel, SettingsWindow

        self.assertIn('auto_check_update', DEFAULT_CONFIG)
        panel = None
        try:
            with patch('foxo.ui.settings_window.save_config'):
                panel = SettingsPanel(logo_icon=QIcon())
                self.assertIn('about', panel._nav_buttons)

                panel._switch_tab('about')
                self.app.processEvents()
                self.assertEqual(panel.tab_title.text(), tr('关于'))

                w = panel._about_widgets
                label_texts = [lbl.text() for lbl in panel._content_frame.findChildren(QLabel)]
                self.assertTrue(any(AUTHOR_NAME in t for t in label_texts))
                self.assertTrue(any(f'v{__version__}' in t for t in label_texts))
                self.assertFalse(w['auto_update_btn'].isEnabled())
                self.assertIn(__version__, w['notes_ver_lbl'].text())
                self.assertEqual(w['notes_lbl'].text(), get_local_release_notes())

                # 作者 B 站主页跳转
                with patch('foxo.ui.settings_window.QDesktopServices.openUrl') as mock_open:
                    w['author_btn'].click()
                mock_open.assert_called_once()
                opened_url = mock_open.call_args[0][0]
                self.assertEqual(opened_url, QUrl(AUTHOR_BILIBILI_URL))

                # 未配置 GitHub 仓库时点击检查更新：友好提示且不发起网络请求
                with patch('foxo.ui.settings_window.get_github_repo', return_value=''), \
                     patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.Ok) as mock_box:
                    w['check_btn'].click()
                self.assertEqual(mock_box.call_count, 1)
                self.assertEqual(panel._update_info.status, 'unconfigured')

                # 模拟检测到新版本：更新公告、启用自动更新按钮
                fake_info = UpdateInfo(
                    status='update_available',
                    current_version=__version__,
                    latest_version='1.5.0',
                    has_update=True,
                    release_title='Foxo v1.5.0',
                    release_notes='新增热更新公告测试内容',
                    published_at='2026-11-28T12:00:00Z',
                    release_url='https://github.com/demo/Foxo/releases/tag/v1.5.0',
                    asset_name='Foxo.exe',
                    asset_url='https://github.com/demo/Foxo/releases/download/v1.5.0/Foxo.exe',
                    source_type='mirror',
                    source_label='镜像源 (gh-proxy.com)',
                    mirror_prefix='https://gh-proxy.com/',
                )
                panel._on_update_checked(fake_info, manual=True)
                self.app.processEvents()
                self.assertTrue(w['auto_update_btn'].isEnabled())
                self.assertEqual(w['notes_lbl'].text(), '新增热更新公告测试内容')
                self.assertIn('1.5.0', w['notes_ver_lbl'].text())
                self.assertIn('镜像源', w['status_lbl'].text())
        finally:
            if panel is not None:
                panel.close()

        # 验证 SettingsWindow 在简约与专业模式下打开关于页均不被纵向挤压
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
                for mode in ('simple', 'pro'):
                    win.settings_panel.set_settings_mode(mode, animate=False)
                    win.settings_panel._switch_tab('about')
                    self.app.processEvents()
                    cf = win.settings_panel._content_frame
                    self.assertGreaterEqual(
                        cf.height(),
                        cf.minimumSizeHint().height(),
                        f'About tab crushed in {mode} mode',
                    )
        finally:
            if win is not None:
                win.close()

    def test_auto_check_update_and_apply_flow(self):
        from foxo.ui.settings_window import SettingsPanel, SettingsWindow

        panel = None
        try:
            with patch('foxo.ui.settings_window.save_config'):
                panel = SettingsPanel(logo_icon=QIcon())
                panel._update_info = UpdateInfo(
                    status='update_available',
                    current_version=__version__,
                    latest_version='1.6.0',
                    has_update=True,
                    asset_name='Foxo.exe',
                    asset_url='https://github.com/demo/Foxo/releases/download/v1.6.0/Foxo.exe',
                    source_type='github',
                    source_label='GitHub 官方源',
                )
                # 源码模式下载完成后提示路径，不触发替换脚本
                with patch('foxo.ui.settings_window.IS_FROZEN', False), \
                     patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.Ok) as mock_box:
                    panel._on_update_downloaded('C:/tmp/Foxo.exe', 'GitHub 官方源')
                self.assertEqual(mock_box.call_count, 1)

                # 打包模式下载完成且用户确认后，生成批处理并发射 update_install_requested
                emitted = []
                panel.update_install_requested.connect(emitted.append)
                with patch('foxo.ui.settings_window.IS_FROZEN', True), \
                     patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.Yes), \
                     patch('foxo.ui.settings_window.prepare_windows_exe_update', return_value=('C:/tmp/apply.bat', 'C:/tmp/Foxo_new.exe')) as mock_prep:
                    panel._on_update_downloaded('C:/tmp/Foxo.exe', 'GitHub 官方源')
                mock_prep.assert_called_once_with('C:/tmp/Foxo.exe')
                self.assertEqual(emitted, ['C:/tmp/apply.bat'])
        finally:
            if panel is not None:
                panel.close()

        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'):
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                # 未配置仓库时自动检查更新直接跳过，不触发网络或线程
                with patch('foxo.ui.settings_window.get_github_repo', return_value=''), \
                     patch.object(win.settings_panel, 'start_update_check') as mock_chk:
                    win._maybe_auto_check_update()
                mock_chk.assert_not_called()

                # 配置仓库后自动检查更新触发静默检查
                with patch('foxo.ui.settings_window.get_github_repo', return_value='demo/Foxo'), \
                     patch.object(win.settings_panel, 'start_update_check') as mock_chk:
                    win._maybe_auto_check_update()
                mock_chk.assert_called_once_with(manual=False)

                # 应用更新启动脚本并退出
                with patch('foxo.ui.settings_window.launch_update_script') as mock_launch, \
                     patch.object(win, 'close') as mock_close, \
                     patch('PySide6.QtWidgets.QApplication.quit') as mock_quit:
                    win._on_apply_update_and_quit('C:/tmp/apply_update.bat')
                mock_launch.assert_called_once_with('C:/tmp/apply_update.bat')
                mock_close.assert_called_once()
                mock_quit.assert_called_once()
        finally:
            if win is not None:
                win.close()

    def test_about_i18n_keys_have_english_translations(self):
        orig_lang = get_language()
        keys = [
            '关于',
            '版本信息、作者主页与自动检查更新',
            '当前版本',
            '作者',
            '哔哩哔哩个人空间',
            '访问作者主页',
            'GitHub 仓库',
            '打开仓库',
            '暂未创建（敬请期待）',
            'GitHub 页面暂未创建',
            '检查更新与自动更新',
            '默认优先使用 GitHub 官方源检测更新，网络异常时自动切换镜像源。',
            '启动时自动检查更新',
            'GitHub 检查更新',
            '立即自动更新',
            '取消下载',
            '更新公告',
            '发现新版本',
            '已是最新',
            '检测失败',
            '更新已就绪',
            '自动更新失败',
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
