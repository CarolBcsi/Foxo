"""在线词库仓库目录、镜像回退、三方智能合并与官方词库保护单元测试"""

import gzip
import hashlib
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock

from foxo.pack_builder import (
    is_ai_update_allowed,
    is_official_pack,
    should_fork_on_ai_update,
    update_game_pack_with_ai,
    build_external_update_prompt,
)
from foxo.pack_store import (
    PackCatalogResult,
    RemotePackItem,
    RemotePackReference,
    build_pack_candidate_urls,
    compute_pack_updates,
    download_and_install_pack,
    fetch_pack_catalog,
    load_cached_catalog,
    load_official_snapshot,
    normalize_pack_repo_source,
    three_way_merge_pack,
)


class _FakeResponse:
    def __init__(self, status_code=200, body_bytes=b''):
        self.status_code = status_code
        self._body = body_bytes
        self.headers = {'Content-Length': str(len(body_bytes))}

    def iter_content(self, chunk_size=65536):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i:i + chunk_size]

    def close(self):
        pass


class TestPackStoreUrlsAndCatalog(unittest.TestCase):
    def test_normalize_pack_repo_source_variants(self):
        self.assertEqual(normalize_pack_repo_source(''), ('github', 'miaoyu2233/Foxo-Packs'))
        self.assertEqual(normalize_pack_repo_source(None), ('github', 'miaoyu2233/Foxo-Packs'))
        self.assertEqual(normalize_pack_repo_source('custom/my-packs'), ('github', 'custom/my-packs'))
        self.assertEqual(
            normalize_pack_repo_source('https://github.com/custom/my-packs.git'),
            ('github', 'custom/my-packs'),
        )
        self.assertEqual(
            normalize_pack_repo_source('https://cdn.example.com/foxo/manifest.json'),
            ('url', 'https://cdn.example.com/foxo/manifest.json'),
        )
        self.assertEqual(normalize_pack_repo_source('invalid-single-token'), ('', ''))
        self.assertEqual(normalize_pack_repo_source('https://example.com/not-json'), ('', ''))

    def test_build_candidate_urls_and_preferred_reorder(self):
        urls = build_pack_candidate_urls(
            source='',
            rel_path='packs/azur_promilia.json',
            mirrors=('https://gh-proxy.com/', 'https://ghfast.top/'),
        )
        self.assertEqual(urls[0][1], 'raw')
        self.assertTrue(urls[0][0].startswith('https://raw.githubusercontent.com/miaoyu2233/Foxo-Packs/main/'))
        self.assertEqual(urls[1][1], 'jsdelivr')
        self.assertEqual(urls[2][1], 'mirror:https://gh-proxy.com/')

        reordered = build_pack_candidate_urls(
            source='',
            rel_path='packs/azur_promilia.json',
            preferred_source_key='jsdelivr',
            mirrors=('https://gh-proxy.com/',),
        )
        self.assertEqual(reordered[0][1], 'jsdelivr')

        custom_urls = build_pack_candidate_urls(
            source='https://example.com/packs/manifest.json',
            rel_path='packs/demo.json',
        )
        self.assertEqual(custom_urls[0][0], 'https://example.com/packs/packs/demo.json')
        self.assertEqual(custom_urls[0][1], 'custom')

        with self.assertRaises(ValueError):
            build_pack_candidate_urls(rel_path='../secret.json')
        with self.assertRaises(ValueError):
            build_pack_candidate_urls(rel_path='https://evil.com/a.json')

    def test_fetch_catalog_fallback_and_cache(self):
        manifest = {
            'schema_version': 1,
            'repo': 'miaoyu2233/Foxo-Packs',
            'generated_at': '2026-12-17T10:00:00Z',
            'packs': [
                {
                    'id': 'azur_promilia',
                    'name': '蓝色星原',
                    'src_lang': 'ja',
                    'dest_lang': 'zh-CN',
                    'version': '1.7.0',
                    'terms_count': 10,
                    'entries_count': 20,
                    'path': 'packs/azur_promilia.json',
                    'size_bytes': 1234,
                    'sha256': 'a' * 64,
                }
            ],
        }
        payload = json.dumps(manifest, ensure_ascii=False).encode('utf-8')
        sess = MagicMock()
        sess.get.side_effect = [
            _FakeResponse(status_code=502),
            _FakeResponse(status_code=200, body_bytes=payload),
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            res = fetch_pack_catalog(
                source='',
                mirrors=('https://gh-proxy.com/',),
                session=sess,
                store_dir=tmpdir,
            )
            self.assertEqual(res.status, 'ok')
            self.assertEqual(res.source_key, 'jsdelivr')
            self.assertEqual(len(res.packs), 1)
            self.assertEqual(res.packs[0].version, '1.7.0')

            cached = load_cached_catalog(store_dir=tmpdir)
            self.assertIsNotNone(cached)
            self.assertTrue(cached.from_cache)
            self.assertEqual(cached.packs[0].pack_id, 'azur_promilia')


class TestThreeWayMergeAndSync(unittest.TestCase):
    def test_three_way_merge_preserves_user_edits_and_disabled_state(self):
        base = {
            'meta': {'id': 'demo', 'name': 'Demo', 'version': '1.0.0'},
            'terms': {
                'TermUnchanged': '旧译名',
                'TermUserEdited': '原译名',
                'TermUserDeleted': '将被用户删除',
                'TermOfficialRemoved': '官方待删除',
            },
            'entries': [
                {'category': 'skill', 'title': 'A', 'src': 'S1', 'dst': '旧技能1'},
                {'category': 'skill', 'title': 'B', 'src': 'S2', 'dst': '原技能2'},
                {'category': 'skill', 'title': 'C', 'src': 'S3', 'dst': '官方修正且用户停用'},
                {'category': 'ui', 'title': 'D', 'src': 'S4', 'dst': '用户删除条目'},
                {'category': 'ui', 'title': 'E', 'src': 'S5', 'dst': '官方删除条目'},
            ],
        }
        local = {
            'meta': {'id': 'demo', 'name': 'Demo', 'version': '1.0.0'},
            'terms': {
                'TermUnchanged': '旧译名',
                'TermUserEdited': '玩家自定义译名',
                'TermOfficialRemoved': '官方待删除',
                'TermUserAdded': '玩家自加术语',
            },
            'entries': [
                {'category': 'skill', 'title': 'A', 'src': 'S1', 'dst': '旧技能1'},
                {'category': 'skill', 'title': 'B', 'src': 'S2', 'dst': '玩家改写的技能2'},
                {'category': 'skill', 'title': 'C', 'src': 'S3', 'dst': '官方修正且用户停用', 'enabled': False},
                {'category': 'ui', 'title': 'E', 'src': 'S5', 'dst': '官方删除条目'},
                {'category': 'ui', 'title': 'U', 'src': 'S_USER', 'dst': '玩家自加条目', 'enabled': False},
            ],
        }
        remote = {
            'meta': {'id': 'demo', 'name': 'Demo', 'version': '1.1.0'},
            'terms': {
                'TermUnchanged': '官方修正译名',
                'TermUserEdited': '官方新改名但应保留玩家版',
                'TermUserDeleted': '将被用户删除',
                'TermOfficialAdded': '官方新术语',
            },
            'entries': [
                {'category': 'skill', 'title': 'A', 'src': 'S1', 'dst': '官方新版技能1'},
                {'category': 'skill', 'title': 'B', 'src': 'S2', 'dst': '官方新版技能2'},
                {'category': 'skill', 'title': 'C', 'src': 'S3', 'dst': '官方修正后的S3文本'},
                {'category': 'ui', 'title': 'D', 'src': 'S4', 'dst': '用户删除条目'},
                {'category': 'skill', 'title': 'N', 'src': 'S_NEW', 'dst': '官方新增条目'},
            ],
        }

        merged, stats = three_way_merge_pack(local, base, remote, pack_id='demo')
        self.assertEqual(merged['meta']['version'], '1.1.0')
        # terms assertions
        self.assertEqual(merged['terms']['TermUnchanged'], '官方修正译名')
        self.assertEqual(merged['terms']['TermUserEdited'], '玩家自定义译名')
        self.assertNotIn('TermUserDeleted', merged['terms'])
        self.assertNotIn('TermOfficialRemoved', merged['terms'])
        self.assertEqual(merged['terms']['TermOfficialAdded'], '官方新术语')
        self.assertEqual(merged['terms']['TermUserAdded'], '玩家自加术语')
        self.assertEqual(stats.added_terms, 1)
        self.assertEqual(stats.updated_terms, 1)
        self.assertEqual(stats.removed_terms, 1)

        # entries assertions
        by_src = {e['src']: e for e in merged['entries']}
        self.assertEqual(by_src['S1']['dst'], '官方新版技能1')
        self.assertEqual(by_src['S2']['dst'], '玩家改写的技能2')
        self.assertEqual(by_src['S3']['dst'], '官方修正后的S3文本')
        self.assertIs(by_src['S3']['enabled'], False)
        self.assertNotIn('S4', by_src)
        self.assertNotIn('S5', by_src)
        self.assertEqual(by_src['S_NEW']['dst'], '官方新增条目')
        self.assertEqual(by_src['S_USER']['dst'], '玩家自加条目')
        self.assertIs(by_src['S_USER']['enabled'], False)
        self.assertEqual(stats.added_entries, 1)
        self.assertEqual(stats.updated_entries, 2)
        self.assertEqual(stats.removed_entries, 1)

    def test_download_sha256_bundled_baseline_and_reference_sync(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            packs_dir = os.path.join(tmpdir, 'packs')
            refs_dir = os.path.join(tmpdir, 'references')
            store_dir = os.path.join(tmpdir, '.pack_store')
            bundled_dir = os.path.join(tmpdir, 'bundled_packs')
            os.makedirs(packs_dir, exist_ok=True)
            os.makedirs(refs_dir, exist_ok=True)
            os.makedirs(bundled_dir, exist_ok=True)

            base_pack = {
                'meta': {'id': 'azur_promilia', 'name': '蓝色星原', 'version': '1.6.2'},
                'terms': {'A': '旧A', 'B': '旧B'},
                'entries': [],
            }
            local_pack = {
                'meta': {'id': 'azur_promilia', 'name': '蓝色星原', 'version': '1.6.2'},
                'terms': {'A': '旧A', 'B': '用户自定义B', 'UserT': '自定义'},
                'entries': [],
            }
            with open(os.path.join(bundled_dir, 'azur_promilia.json'), 'w', encoding='utf-8') as f:
                json.dump(base_pack, f, ensure_ascii=False)
            with open(os.path.join(packs_dir, 'azur_promilia.json'), 'w', encoding='utf-8') as f:
                json.dump(local_pack, f, ensure_ascii=False)

            remote_pack = {
                'meta': {'id': 'azur_promilia', 'name': '蓝色星原', 'version': '1.7.0'},
                'terms': {'A': '新A', 'B': '新B', 'OfficialC': '新C'},
                'entries': [],
            }
            remote_bytes = json.dumps(remote_pack, ensure_ascii=False).encode('utf-8')
            remote_sha = hashlib.sha256(remote_bytes).hexdigest()

            ref_obj = {'meta': {'id': 'azur_promilia'}, 'items': [{'name': '武器1'}]}
            ref_bytes = json.dumps(ref_obj, ensure_ascii=False).encode('utf-8')
            ref_sha = hashlib.sha256(ref_bytes).hexdigest()

            item = RemotePackItem(
                pack_id='azur_promilia',
                name='蓝色星原',
                version='1.7.0',
                path='packs/azur_promilia.json',
                sha256=remote_sha,
                reference=RemotePackReference(
                    path='references/azur_promilia.json',
                    items_count=1,
                    size_bytes=len(ref_bytes),
                    sha256=ref_sha,
                ),
            )

            # SHA-256 mismatch must fail safely
            bad_sess = MagicMock()
            bad_sess.get.return_value = _FakeResponse(200, b'{"corrupted":true}')
            with self.assertRaises(RuntimeError):
                download_and_install_pack(
                    item,
                    session=bad_sess,
                    packs_dir=packs_dir,
                    references_dir=refs_dir,
                    store_dir=store_dir,
                    bundled_packs_dir=bundled_dir,
                )

            # Good download merges using bundled baseline and writes snapshot + reference
            good_sess = MagicMock()
            good_sess.get.side_effect = [
                _FakeResponse(200, remote_bytes),
                _FakeResponse(200, ref_bytes),
            ]
            res = download_and_install_pack(
                item,
                session=good_sess,
                packs_dir=packs_dir,
                references_dir=refs_dir,
                store_dir=store_dir,
                bundled_packs_dir=bundled_dir,
            )
            self.assertEqual(res.action, 'updated')
            self.assertTrue(res.reference_updated)
            with open(os.path.join(packs_dir, 'azur_promilia.json'), 'r', encoding='utf-8') as f:
                saved = json.load(f)
            self.assertEqual(saved['terms']['A'], '新A')
            self.assertEqual(saved['terms']['B'], '用户自定义B')
            self.assertEqual(saved['terms']['UserT'], '自定义')
            self.assertEqual(saved['terms']['OfficialC'], '新C')
            self.assertEqual(saved['meta'].get('origin'), 'official')

            snap = load_official_snapshot('azur_promilia', store_dir=store_dir)
            self.assertIsNotNone(snap)
            self.assertEqual(snap['terms']['B'], '新B')

            # Second sync with same reference SHA-256 skips re-downloading reference
            good_sess2 = MagicMock()
            good_sess2.get.side_effect = [_FakeResponse(200, remote_bytes)]
            res_reset = download_and_install_pack(
                item,
                mode='reset_official',
                session=good_sess2,
                packs_dir=packs_dir,
                references_dir=refs_dir,
                store_dir=store_dir,
                bundled_packs_dir=bundled_dir,
            )
            self.assertEqual(res_reset.action, 'reset')
            self.assertFalse(res_reset.reference_updated)
            self.assertEqual(good_sess2.get.call_count, 1)
            with open(os.path.join(packs_dir, 'azur_promilia.json'), 'r', encoding='utf-8') as f:
                reset_saved = json.load(f)
            self.assertEqual(reset_saved['terms']['B'], '新B')
            self.assertNotIn('UserT', reset_saved['terms'])
            self.assertEqual(reset_saved['meta'].get('origin'), 'official')

    def test_download_from_official_repo_stamps_origin_and_custom_does_not(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            packs_dir = os.path.join(tmpdir, 'packs')
            store_dir = os.path.join(tmpdir, '.pack_store')
            remote_pack = {
                'meta': {'id': 'official_demo', 'name': '官方演示', 'version': '1.0.0'},
                'terms': {'テスト': '测试'},
                'entries': [],
            }
            remote_bytes = json.dumps(remote_pack, ensure_ascii=False).encode('utf-8')
            remote_sha = hashlib.sha256(remote_bytes).hexdigest()
            item = RemotePackItem(
                pack_id='official_demo',
                name='官方演示',
                version='1.0.0',
                path='packs/official_demo.json',
                sha256=remote_sha,
            )

            sess_off = MagicMock()
            sess_off.get.return_value = _FakeResponse(200, remote_bytes)
            download_and_install_pack(
                item,
                source='',
                session=sess_off,
                packs_dir=packs_dir,
                store_dir=store_dir,
            )
            with open(os.path.join(packs_dir, 'official_demo.json'), 'r', encoding='utf-8') as f:
                saved_off = json.load(f)
            self.assertEqual(saved_off['meta'].get('origin'), 'official')

            custom_packs_dir = os.path.join(tmpdir, 'custom_packs')
            sess_custom = MagicMock()
            sess_custom.get.return_value = _FakeResponse(200, remote_bytes)
            download_and_install_pack(
                item,
                source='other/custom-repo',
                session=sess_custom,
                packs_dir=custom_packs_dir,
                store_dir=store_dir,
            )
            with open(os.path.join(custom_packs_dir, 'official_demo.json'), 'r', encoding='utf-8') as f:
                saved_custom = json.load(f)
            self.assertNotIn('origin', saved_custom['meta'])

    def test_compute_pack_updates_and_builtin_ai_fork_allowed(self):
        self.assertTrue(is_ai_update_allowed('azur_promilia'))
        self.assertTrue(is_ai_update_allowed('custom_game'))
        self.assertFalse(is_ai_update_allowed(''))
        self.assertFalse(is_ai_update_allowed('none'))
        self.assertTrue(is_official_pack('azur_promilia'))
        self.assertTrue(should_fork_on_ai_update('azur_promilia'))
        self.assertTrue(is_official_pack('other', {'origin': 'official'}))
        self.assertFalse(is_official_pack('other', {'origin': 'personal'}))

        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, 'azur_promilia.json'), 'w', encoding='utf-8') as f:
                json.dump({
                    'meta': {'id': 'azur_promilia', 'name': '蓝色星原', 'version': '1.6.2'},
                    'terms': {'A': '甲'},
                    'entries': [],
                }, f, ensure_ascii=False)
            prompt, fork_id, fork_path = build_external_update_prompt('azur_promilia', packs_dir=tmpdir)
            self.assertEqual(fork_id, 'azur_promilia_personal')
            self.assertEqual(fork_path, os.path.join(tmpdir, 'azur_promilia_personal.json'))
            self.assertIn('meta.origin="personal"', prompt)
            self.assertIn('Do NOT modify', prompt)

        mock_mgr = MagicMock()
        mock_pack = MagicMock()
        mock_pack.meta = {'version': '1.6.2'}
        mock_mgr.get_pack.side_effect = lambda pid: mock_pack if pid == 'azur_promilia' else None
        catalog = PackCatalogResult(
            status='ok',
            packs=[
                RemotePackItem(pack_id='azur_promilia', name='蓝色星原', version='1.7.0'),
                RemotePackItem(pack_id='uninstalled_game', name='未安装游戏', version='2.0.0'),
            ],
        )
        updates = compute_pack_updates(catalog, manager=mock_mgr)
        self.assertEqual(list(updates.keys()), ['azur_promilia'])

    def test_download_size_limit_and_rel_path_hardening(self):
        from foxo.pack_store import _validate_rel_path, _download_bytes_with_fallback

        for bad in ('packs/a?b=1.json', 'packs/a#frag.json', 'packs/a b.json', 'packs/%2e%2e/evil.json', 'https://x.com/a.json'):
            with self.assertRaises(ValueError):
                _validate_rel_path(bad)

        oversized_resp = _FakeResponse(200, b'x' * 4096)
        sess = MagicMock()
        sess.get.return_value = oversized_resp
        with self.assertRaises(RuntimeError) as ctx:
            _download_bytes_with_fallback(
                source='',
                rel_path='packs/demo.json',
                mirrors=(),
                session=sess,
                max_bytes=1024,
            )
        self.assertIn('上限', str(ctx.exception))

    def test_fetch_catalog_cancel_event_and_truncated_download_rejection(self):
        import threading
        from foxo.pack_store import _download_bytes_with_fallback

        ev = threading.Event()
        ev.set()
        sess = MagicMock()
        with tempfile.TemporaryDirectory() as tmpdir:
            res = fetch_pack_catalog(
                source='',
                mirrors=('https://gh-proxy.com/',),
                session=sess,
                store_dir=tmpdir,
                cancel_event=ev,
            )
            self.assertEqual(res.status, 'error')
            self.assertIn('取消', res.error)
            sess.get.assert_not_called()

        trunc_resp = _FakeResponse(200, b'{"a":1}')
        trunc_resp.headers = {'Content-Length': '999'}
        sess2 = MagicMock()
        sess2.get.return_value = trunc_resp
        with self.assertRaises(RuntimeError) as ctx:
            _download_bytes_with_fallback(
                source='',
                rel_path='packs/demo.json',
                mirrors=(),
                session=sess2,
            )
        self.assertIn('不完整', str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
