"""专属游戏词库双轨制作引擎（Mock API + 外部提示词/导入校验）与顶栏游戏选择下拉 / 词库包设置页单元测试"""

import json
import os
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from foxo.config import config
from foxo.i18n import get_language, set_language
from foxo.pack_builder import (
    _infer_game_archetype,
    apply_web_search_options,
    build_external_pack_prompt,
    build_external_update_prompt,
    build_game_pack_with_ai,
    delete_custom_pack,
    ensure_pack_builder_skill_file,
    get_pack_builder_skill_path,
    import_pack_from_file,
    import_pack_from_json_text,
    is_ai_update_allowed,
    is_official_pack,
    resolve_fork_pack_identity,
    resolve_pack_builder_provider,
    save_pack_data,
    scan_and_validate_packs,
    should_fork_on_ai_update,
    slugify_pack_id,
    update_game_pack_with_ai,
    validate_and_normalize_pack_data,
)


def _mock_http_response(payload_dict, status_code=200, text=''):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text or json.dumps(payload_dict, ensure_ascii=False)
    resp.json.return_value = payload_dict
    resp.close.return_value = None
    return resp


class TestPackBuilderProviderAndOptions(unittest.TestCase):
    def test_provider_whitelist_and_qwen_mt_borrowing(self):
        # 阿里云百炼 qwen-flash 直接支持
        res_qwen = resolve_pack_builder_provider(
            ai_cfg={
                'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
                'api_key': 'sk-test-qwen',
                'model': 'qwen-flash',
            },
            translation_source='ai',
        )
        self.assertTrue(res_qwen['supported'])
        self.assertEqual(res_qwen['provider'], 'qwen')
        self.assertEqual(res_qwen['model'], 'qwen-flash')
        self.assertFalse(res_qwen['borrowed_model'])

        # 阿里云百炼 qwen-mt-flash 自动借用 qwen-flash
        res_mt = resolve_pack_builder_provider(
            ai_cfg={
                'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
                'api_key': 'sk-test-qwen',
                'model': 'qwen-mt-flash',
            },
            translation_source='ai',
        )
        self.assertTrue(res_mt['supported'])
        self.assertEqual(res_mt['provider'], 'qwen')
        self.assertEqual(res_mt['model'], 'qwen-flash')
        self.assertTrue(res_mt['borrowed_model'])
        self.assertIn('qwen-flash', res_mt['reason'])

        # DeepSeek 直接支持
        res_ds = resolve_pack_builder_provider(
            ai_cfg={
                'base_url': 'https://api.deepseek.com',
                'api_key': 'sk-test-ds',
                'model': 'deepseek-flash',
            },
            translation_source='ai',
        )
        self.assertTrue(res_ds['supported'])
        self.assertEqual(res_ds['provider'], 'deepseek')
        self.assertEqual(res_ds['model'], 'deepseek-flash')

        # 其余厂商/空 Key/非 AI 源均拒绝
        for bad_cfg, bad_src in (
            ({'base_url': 'https://api.openai.com/v1', 'api_key': 'sk-x', 'model': 'gpt-4o-mini'}, 'ai'),
            ({'base_url': 'http://localhost:11434/v1', 'api_key': 'ollama', 'model': 'qwen2.5:7b'}, 'ai'),
            ({'base_url': 'https://openrouter.ai/api/v1', 'api_key': 'sk-x', 'model': 'openai/gpt-4o-mini'}, 'ai'),
            ({'base_url': 'https://api.deepseek.com', 'api_key': '', 'model': 'deepseek-flash'}, 'ai'),
            ({'base_url': 'https://api.deepseek.com', 'api_key': 'sk-x', 'model': 'deepseek-flash'}, 'baidu'),
        ):
            r = resolve_pack_builder_provider(ai_cfg=bad_cfg, translation_source=bad_src)
            self.assertFalse(r['supported'])
            self.assertTrue(len(r['reason']) > 0)

    def test_apply_web_search_options(self):
        p_ds = {'model': 'deepseek-flash'}
        apply_web_search_options(p_ds, 'deepseek', enable_search=True)
        self.assertEqual(p_ds['thinking'], {'type': 'disabled'})
        tool_names = [t['name'] for t in p_ds['tools']]
        self.assertEqual(tool_names, ['deepseek_web_search', 'deepseek_read_url'])

        p_qwen = {'model': 'qwen-flash'}
        apply_web_search_options(p_qwen, 'qwen', enable_search=True)
        self.assertTrue(p_qwen['enable_search'])
        self.assertEqual(p_qwen['search_options']['search_strategy'], 'turbo')
        self.assertFalse(p_qwen['enable_thinking'])

        p_off = {'model': 'deepseek-flash'}
        apply_web_search_options(p_off, 'deepseek', enable_search=False)
        self.assertNotIn('tools', p_off)
        self.assertEqual(p_off['thinking'], {'type': 'disabled'})


class TestPackBuilderPipelineMocked(unittest.TestCase):
    def test_build_core_and_standard_pack_with_mocked_session(self):
        s1 = {
            'choices': [{'message': {'content': json.dumps({
                'jp_title': 'ウマ娘 プリティーダービー',
                'zh_title': '赛马娘',
                'suggested_id': 'umamusume',
                'genre': '育成シミュレーション',
                'familiarity': 'high',
                'sources': ['https://gamewith.jp/uma-musume/'],
                'description': '赛马娘日服核心术语与直替词库',
            }, ensure_ascii=False)}}],
            'usage': {'prompt_tokens': 120, 'completion_tokens': 80, 'total_tokens': 200},
        }
        s2 = {
            'choices': [{'message': {'content': json.dumps({
                'terms': {
                    'トレセン学園': '特雷森学园',
                    'スピード': '速度',
                    'スタミナ': '耐力',
                }
            }, ensure_ascii=False)}}],
            'usage': {'prompt_tokens': 200, 'completion_tokens': 150, 'total_tokens': 350},
        }
        s3 = {
            'choices': [{'message': {'content': json.dumps({
                'entries': [
                    {'category': 'ui', 'title': '主菜单', 'src': '育成開始', 'dst': '开始培育'},
                    {'category': 'skill', 'title': '加速', 'src': '速度が{0}%上昇する', 'dst': '速度提升{0}%'},
                    # 占位符越界的坏条目应被自动剔除
                    {'category': 'skill', 'title': '坏条目', 'src': '速度が上昇する', 'dst': '速度提升{0}%'},
                ]
            }, ensure_ascii=False)}}],
            'usage': {'prompt_tokens': 250, 'completion_tokens': 180, 'total_tokens': 430},
        }
        s4 = {
            'choices': [{'message': {'content': json.dumps({
                'entries': [
                    {'category': 'skill', 'title': '回复', 'src': '持久力が{0}%回復する', 'dst': '恢复{0}%持久力'},
                ]
            }, ensure_ascii=False)}}],
            'usage': {'prompt_tokens': 220, 'completion_tokens': 140, 'total_tokens': 360},
        }

        with tempfile.TemporaryDirectory() as tmpdir:
            progress_events = []
            with patch('foxo.pack_builder._session.post', side_effect=[
                _mock_http_response(s1),
                _mock_http_response(s2),
                _mock_http_response(s3),
                _mock_http_response(s4),
            ]) as mock_post:
                res = build_game_pack_with_ai(
                    game_name='赛马娘',
                    ai_cfg={
                        'base_url': 'https://api.deepseek.com',
                        'api_key': 'sk-mock-never-real',
                        'model': 'deepseek-flash',
                    },
                    translation_source='ai',
                    enable_search=True,
                    packs_dir=tmpdir,
                    on_progress=lambda step, total, msg, usage: progress_events.append((step, total, msg, usage)),
                )

            self.assertEqual(mock_post.call_count, 4)
            # 核实发送给 DeepSeek 的请求体包含官方联网搜索 tools
            sent_json = mock_post.call_args_list[0].kwargs['json']
            self.assertEqual([t['name'] for t in sent_json['tools']], ['deepseek_web_search', 'deepseek_read_url'])
            self.assertFalse(res['cancelled'])
            self.assertEqual(res['pack_id'], 'umamusume')
            self.assertEqual(res['terms_count'], 3)
            self.assertEqual(res['entries_count'], 3)  # 坏占位符条目被剔除
            self.assertEqual(res['usage']['total_tokens'], 200 + 350 + 430 + 360)
            self.assertEqual(res['usage']['requests'], 4)
            self.assertEqual(len(progress_events), 4)
            self.assertTrue(os.path.isfile(os.path.join(tmpdir, 'umamusume.json')))
            with open(os.path.join(tmpdir, 'umamusume.json'), 'r', encoding='utf-8') as f:
                saved_uma = json.load(f)
            self.assertEqual(saved_uma['meta'].get('origin'), 'personal')

    def test_http_400_strips_search_params_and_retries(self):
        err_400 = _mock_http_response({'error': 'enable_search not supported'}, status_code=400, text='enable_search not supported')
        ok_s1 = _mock_http_response({'choices': [{'message': {'content': '{"jp_title":"Test","zh_title":"测试游戏","suggested_id":"test_game","familiarity":"high"}'}}]})
        ok_s2 = _mock_http_response({'choices': [{'message': {'content': '{"terms":{"テスト":"测试"}}'}}]})
        ok_s3 = _mock_http_response({'choices': [{'message': {'content': '{"entries":[{"category":"ui","src":"開始","dst":"开始"}]}'}}]})

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch('foxo.pack_builder._session.post', side_effect=[err_400, ok_s1, ok_s2, ok_s3]) as mock_post:
                res = build_game_pack_with_ai(
                    game_name='测试游戏',
                    ai_cfg={
                        'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
                        'api_key': 'sk-mock',
                        'model': 'qwen-flash',
                    },
                    translation_source='ai',
                    tier='core',
                    enable_search=True,
                    packs_dir=tmpdir,
                )
            self.assertEqual(mock_post.call_count, 4)
            retry_payload = mock_post.call_args_list[1].kwargs['json']
            self.assertNotIn('enable_search', retry_payload)
            self.assertEqual(res['pack_id'], 'test_game')
            self.assertEqual(res['terms_count'], 1)

    def test_cancel_after_stage2_returns_partial_pack(self):
        cancel_ev = threading.Event()
        s1 = _mock_http_response({'choices': [{'message': {'content': '{"jp_title":"Demo","zh_title":"演示游戏","suggested_id":"demo_cancel","familiarity":"medium"}'}}]})
        s2 = _mock_http_response({'choices': [{'message': {'content': '{"terms":{"攻撃":"攻击","スキル":"技能"}}'}}]})

        def _fake_post(*args, **kwargs):
            if _fake_post.calls == 0:
                _fake_post.calls += 1
                return s1
            if _fake_post.calls == 1:
                _fake_post.calls += 1
                cancel_ev.set()
                return s2
            raise AssertionError('Should not invoke stage 3 after cancel_event is set')

        _fake_post.calls = 0

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch('foxo.pack_builder._session.post', side_effect=_fake_post):
                res = build_game_pack_with_ai(
                    game_name='演示游戏',
                    ai_cfg={'base_url': 'https://api.deepseek.com', 'api_key': 'sk-mock', 'model': 'deepseek-flash'},
                    translation_source='ai',
                    tier='core',
                    packs_dir=tmpdir,
                    cancel_event=cancel_ev,
                )
            self.assertTrue(res['cancelled'])
            self.assertIsNotNone(res['partial_pack'])
            self.assertEqual(len(res['partial_pack']['terms']), 2)

    def test_galgame_archetype_inference_and_non_rpg_prompt_adaptation(self):
        # 1. 品类自动推断
        self.assertEqual(_infer_game_archetype('', '恋愛アドベンチャー / Galgame'), 'vn_gal')
        self.assertEqual(_infer_game_archetype('', 'Visual Novel'), 'vn_gal')
        self.assertEqual(_infer_game_archetype('', 'アクションRPG'), 'rpg_action')
        self.assertEqual(_infer_game_archetype('', '戦棋 SLG'), 'slg_strategy')
        self.assertEqual(_infer_game_archetype('', 'リズムゲーム'), 'other')
        self.assertEqual(_infer_game_archetype('vn_gal', 'RPG'), 'vn_gal')

        # 2. Galgame 完整 4 阶段 Mock：不应要求编造装备/技能，保留 story/location/system/dialogue 分类与 meta.archetype
        s1 = _mock_http_response({'choices': [{'message': {'content': json.dumps({
            'jp_title': '千恋＊万花',
            'zh_title': '千恋万花',
            'suggested_id': 'senren_banka',
            'genre': '恋愛アドベンチャー',
            'archetype': 'vn_gal',
            'familiarity': 'high',
            'sources': ['https://yuzu-soft.com/'],
            'description': '柚子社和风恋爱视觉小说',
        }, ensure_ascii=False)}}]})
        s2 = _mock_http_response({'choices': [{'message': {'content': json.dumps({
            'terms': {
                '朝武芳乃': '朝武芳乃',
                '叢雨': '丛雨',
                '穂織': '穗织',
            }
        }, ensure_ascii=False)}}]})
        s3 = _mock_http_response({'choices': [{'message': {'content': json.dumps({
            'entries': [
                {'category': 'ui', 'title': '存档', 'src': 'セーブ', 'dst': '存档'},
                {'category': 'system', 'title': '回想', 'src': 'バックログ', 'dst': '对话履历'},
            ]
        }, ensure_ascii=False)}}]})
        s4 = _mock_http_response({'choices': [{'message': {'content': json.dumps({
            'entries': [
                {'category': 'location', 'title': '地点', 'src': '建実神社', 'dst': '建实神社'},
                {'category': 'story', 'title': '路线', 'src': '叢雨ルート', 'dst': '丛雨线'},
                {'category': 'dialogue', 'title': '固定提示', 'src': 'タイトルに戻りますか？', 'dst': '要返回标题画面吗？'},
            ]
        }, ensure_ascii=False)}}]})

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch('foxo.pack_builder._session.post', side_effect=[s1, s2, s3, s4]) as mock_post:
                res = build_game_pack_with_ai(
                    game_name='千恋万花',
                    ai_cfg={'base_url': 'https://api.deepseek.com', 'api_key': 'sk-mock', 'model': 'deepseek-flash'},
                    translation_source='ai',
                    packs_dir=tmpdir,
                )

            self.assertEqual(res['archetype'], 'vn_gal')
            self.assertEqual(res['pack_id'], 'senren_banka')
            # 核实 Stage 4 提示词走英文视觉小说分支（route/chapter，明确禁止编造装备/技能）
            s4_user_msg = mock_post.call_args_list[3].kwargs['json']['messages'][1]['content']
            self.assertIn('route/chapter', s4_user_msg)
            self.assertIn('Do not invent RPG equipment', s4_user_msg)

            with open(os.path.join(tmpdir, 'senren_banka.json'), 'r', encoding='utf-8') as f:
                saved = json.load(f)
            self.assertEqual(saved['meta'].get('archetype'), 'vn_gal')
            saved_cats = {e['category'] for e in saved['entries']}
            self.assertEqual(saved_cats, {'ui', 'system', 'location', 'story', 'dialogue'})

        # 3. AI 编程工具 Skill 提示词指向内置 SKILL.md，且 Skill 文件包含品类自适应规则且不含开发仓私密路径
        ext_prompt, _pid, _tp = build_external_pack_prompt('千恋万花')
        skill_path = get_pack_builder_skill_path()
        self.assertTrue(os.path.isfile(skill_path))
        self.assertIn('Foxo Game Pack Builder skill', ext_prompt)
        self.assertIn(skill_path, ext_prompt)
        self.assertIn('vn_gal', ext_prompt)
        self.assertNotIn('Web AI', ext_prompt)
        self.assertNotIn('Clipboard', ext_prompt)
        with open(skill_path, 'r', encoding='utf-8') as sf:
            skill_text = sf.read()
        self.assertIn('vn_gal', skill_text)
        self.assertIn('Do not invent equipment, skills, or combat templates', skill_text)
        self.assertIn('Incremental Update Rules', skill_text)
        self.assertNotIn('.venv', skill_text)
        self.assertNotIn('pytest', skill_text)

    def test_incremental_update_preserves_existing_and_external_update_prompt(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pack_path = os.path.join(tmpdir, 'demo_rpg.json')
            with open(pack_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'meta': {
                        'id': 'demo_rpg',
                        'name': '演示RPG (Demo RPG)',
                        'src_lang': 'ja',
                        'dest_lang': 'zh-CN',
                        'version': '1.2.3',
                        'archetype': 'rpg_action',
                        'updated_at': '2026-10-01',
                    },
                    'terms': {'既存用語': '用户自定义译名'},
                    'entries': [{'category': 'ui', 'title': '菜单', 'src': '開始', 'dst': '开始', 'enabled': True}],
                }, f, ensure_ascii=False)

            # 1. 有新增词条时：保留旧词条不覆盖，新增新词条并递增版本号 1.2.3 -> 1.2.4
            u1 = _mock_http_response({'choices': [{'message': {'content': '{"archetype":"rpg_action","update_summary":"新增2.0版本角色与活动","sources":["https://example.com/v2"]}'}}],
                                      'usage': {'prompt_tokens': 80, 'completion_tokens': 40, 'total_tokens': 120}})
            u2 = _mock_http_response({'choices': [{'message': {'content': '{"terms":{"既存用語":"不应覆盖旧译名","新キャラ":"新角色"}}'}}],
                                      'usage': {'prompt_tokens': 100, 'completion_tokens': 50, 'total_tokens': 150}})
            u3 = _mock_http_response({'choices': [{'message': {'content': '{"entries":[{"category":"ui","src":"開始","dst":"不应覆盖"},{"category":"skill","src":"新スキル{0}%","dst":"新技能{0}%"}]}'}}],
                                      'usage': {'prompt_tokens': 110, 'completion_tokens': 60, 'total_tokens': 170}})

            with patch('foxo.pack_builder._session.post', side_effect=[u1, u2, u3]):
                res = update_game_pack_with_ai(
                    pack_id='demo_rpg',
                    ai_cfg={'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'api_key': 'sk-mock', 'model': 'qwen-flash'},
                    translation_source='ai',
                    packs_dir=tmpdir,
                )

            self.assertTrue(res['is_update'])
            self.assertFalse(res['up_to_date'])
            self.assertEqual(res['version'], '1.2.4')
            self.assertEqual(res['added_terms'], 1)
            self.assertEqual(res['added_entries'], 1)
            self.assertEqual(res['terms_count'], 2)
            self.assertEqual(res['entries_count'], 2)
            self.assertEqual(res['usage']['total_tokens'], 440)

            with open(pack_path, 'r', encoding='utf-8') as f:
                saved = json.load(f)
            # 原用户自定义译名必须原样保留
            self.assertEqual(saved['terms']['既存用語'], '用户自定义译名')
            self.assertEqual(saved['terms']['新キャラ'], '新角色')
            self.assertEqual(saved['meta']['version'], '1.2.4')

            # 2. 无新增词条时优雅返回 up_to_date=True，不报错
            n1 = _mock_http_response({'choices': [{'message': {'content': '{"archetype":"rpg_action","update_summary":"无新增"}'}}]})
            n2 = _mock_http_response({'choices': [{'message': {'content': '{"terms":{}}'}}]})
            n3 = _mock_http_response({'choices': [{'message': {'content': '{"entries":[]}'}}]})
            with patch('foxo.pack_builder._session.post', side_effect=[n1, n2, n3]):
                res2 = update_game_pack_with_ai(
                    pack_id='demo_rpg',
                    ai_cfg={'base_url': 'https://api.deepseek.com', 'api_key': 'sk-mock', 'model': 'deepseek-flash'},
                    translation_source='ai',
                    packs_dir=tmpdir,
                )
            self.assertTrue(res2['up_to_date'])
            self.assertEqual(res2['added_terms'], 0)
            self.assertEqual(res2['added_entries'], 0)

            # 3. AI 编程工具 Skill 增量更新提示词包含 SKILL.md 路径、版本信息、目标路径与不覆盖原则，不含网页版指引
            upd_prompt, pid, tpath = build_external_update_prompt('demo_rpg', packs_dir=tmpdir)
            self.assertEqual(pid, 'demo_rpg')
            self.assertEqual(tpath, pack_path)
            self.assertIn('incrementally update', upd_prompt)
            self.assertIn('SKILL.md', upd_prompt)
            self.assertIn('v1.2.4', upd_prompt)
            self.assertIn('do not delete or overwrite existing', upd_prompt)
            self.assertNotIn('Web AI', upd_prompt)
            self.assertNotIn('clipboard', upd_prompt.lower())

    def test_official_pack_fork_identity_update_and_partial_cancel(self):
        self.assertTrue(is_ai_update_allowed('azur_promilia'))
        self.assertTrue(is_official_pack('azur_promilia'))
        self.assertTrue(should_fork_on_ai_update('azur_promilia'))
        self.assertTrue(should_fork_on_ai_update('custom_off', {'origin': 'official'}))
        self.assertFalse(should_fork_on_ai_update('custom_per', {'origin': 'personal'}))

        norm, _ = validate_and_normalize_pack_data({
            'meta': {'id': 'p1', 'name': 'P1', 'origin': 'personal', 'forked_from': 'azur_promilia'},
            'terms': {'A': '甲'},
            'entries': [],
        })
        self.assertEqual(norm['meta']['origin'], 'personal')
        self.assertEqual(norm['meta']['forked_from'], 'azur_promilia')

        with tempfile.TemporaryDirectory() as tmpdir:
            fid1, fname1 = resolve_fork_pack_identity('azur_promilia', '蓝色星原', packs_dir=tmpdir)
            self.assertEqual((fid1, fname1), ('azur_promilia_personal', '蓝色星原（个人版）'))

            fid2, fname2 = resolve_fork_pack_identity(
                'azur_promilia', '蓝色星原', existing_ids={'azur_promilia_personal'}, packs_dir=tmpdir,
            )
            self.assertEqual((fid2, fname2), ('azur_promilia_personal_2', '蓝色星原（个人版 2）'))

            official_path = os.path.join(tmpdir, 'azur_promilia.json')
            official_data = {
                'meta': {
                    'id': 'azur_promilia',
                    'name': '蓝色星原：旅谣',
                    'src_lang': 'ja',
                    'dest_lang': 'zh-CN',
                    'version': '1.6.2',
                    'origin': 'official',
                },
                'terms': {'星臨者': '星临者'},
                'entries': [{'category': 'ui', 'title': '开始', 'src': '開始', 'dst': '开始'}],
            }
            with open(official_path, 'w', encoding='utf-8') as f:
                json.dump(official_data, f, ensure_ascii=False)
            orig_bytes = open(official_path, 'rb').read()

            # 1. 无新增词条时不生成派生文件
            n1 = _mock_http_response({'choices': [{'message': {'content': '{"archetype":"rpg_action","update_summary":"无新增"}'}}]})
            n2 = _mock_http_response({'choices': [{'message': {'content': '{"terms":{}}'}}]})
            n3 = _mock_http_response({'choices': [{'message': {'content': '{"entries":[]}'}}]})
            with patch('foxo.pack_builder._session.post', side_effect=[n1, n2, n3]):
                res_noop = update_game_pack_with_ai(
                    pack_id='azur_promilia',
                    ai_cfg={'base_url': 'https://api.deepseek.com', 'api_key': 'sk-mock', 'model': 'deepseek-flash'},
                    translation_source='ai',
                    packs_dir=tmpdir,
                )
            self.assertTrue(res_noop['up_to_date'])
            self.assertFalse(res_noop['forked'])
            self.assertFalse(os.path.exists(os.path.join(tmpdir, 'azur_promilia_personal.json')))
            self.assertEqual(open(official_path, 'rb').read(), orig_bytes)

            # 2. 有新增词条时派生为 azur_promilia_personal.json，原官方文件保持不变
            u1 = _mock_http_response({'choices': [{'message': {'content': '{"archetype":"rpg_action","update_summary":"新增测试角色"}'}}]})
            u2 = _mock_http_response({'choices': [{'message': {'content': '{"terms":{"新キャラ":"新角色"}}'}}]})
            u3 = _mock_http_response({'choices': [{'message': {'content': '{"entries":[{"category":"skill","src":"新技","dst":"新技能"}]}'}}]})
            with patch('foxo.pack_builder._session.post', side_effect=[u1, u2, u3]):
                res_fork = update_game_pack_with_ai(
                    pack_id='azur_promilia',
                    ai_cfg={'base_url': 'https://api.deepseek.com', 'api_key': 'sk-mock', 'model': 'deepseek-flash'},
                    translation_source='ai',
                    packs_dir=tmpdir,
                )
            self.assertTrue(res_fork['is_update'])
            self.assertFalse(res_fork['up_to_date'])
            self.assertTrue(res_fork['forked'])
            self.assertEqual(res_fork['source_pack_id'], 'azur_promilia')
            self.assertEqual(res_fork['pack_id'], 'azur_promilia_personal')
            self.assertEqual(res_fork['name'], '蓝色星原：旅谣（个人版）')
            self.assertEqual(res_fork['added_terms'], 1)
            self.assertEqual(res_fork['added_entries'], 1)
            self.assertEqual(res_fork['terms_count'], 2)
            self.assertEqual(res_fork['entries_count'], 2)
            self.assertEqual(open(official_path, 'rb').read(), orig_bytes)

            fork_path = os.path.join(tmpdir, 'azur_promilia_personal.json')
            self.assertTrue(os.path.isfile(fork_path))
            with open(fork_path, 'r', encoding='utf-8') as f:
                fork_saved = json.load(f)
            self.assertEqual(fork_saved['meta']['id'], 'azur_promilia_personal')
            self.assertEqual(fork_saved['meta']['origin'], 'personal')
            self.assertEqual(fork_saved['meta']['forked_from'], 'azur_promilia')
            self.assertEqual(fork_saved['terms'], {'星臨者': '星临者', '新キャラ': '新角色'})
            self.assertEqual({e['src'] for e in fork_saved['entries']}, {'開始', '新技'})

            # 3. 外部 Skill 提示词在 _personal 已存在时自动递进为 _personal_2
            ext_p, ext_id, ext_path = build_external_update_prompt('azur_promilia', packs_dir=tmpdir)
            self.assertEqual(ext_id, 'azur_promilia_personal_2')
            self.assertEqual(ext_path, os.path.join(tmpdir, 'azur_promilia_personal_2.json'))
            self.assertIn('meta.origin="personal"', ext_p)
            self.assertIn('meta.forked_from="azur_promilia"', ext_p)
            self.assertIn('Do NOT modify', ext_p)

            # 4. 中途取消时 partial_pack 指向新个人版并包含旧+新词条，不覆盖官方文件
            cancel_ev = threading.Event()
            c_calls = {'n': 0}

            def _cancel_post(*args, **kwargs):
                c_calls['n'] += 1
                if c_calls['n'] == 1:
                    return u1
                cancel_ev.set()
                return u2

            with patch('foxo.pack_builder._session.post', side_effect=_cancel_post):
                res_cancel = update_game_pack_with_ai(
                    pack_id='azur_promilia',
                    ai_cfg={'base_url': 'https://api.deepseek.com', 'api_key': 'sk-mock', 'model': 'deepseek-flash'},
                    translation_source='ai',
                    packs_dir=tmpdir,
                    cancel_event=cancel_ev,
                )
            self.assertTrue(res_cancel['cancelled'])
            self.assertTrue(res_cancel['forked'])
            partial = res_cancel['partial_pack']
            self.assertIsNotNone(partial)
            self.assertEqual(partial['meta']['id'], 'azur_promilia_personal_2')
            self.assertEqual(partial['meta']['origin'], 'personal')
            self.assertEqual(partial['meta']['forked_from'], 'azur_promilia')
            self.assertIn('星臨者', partial['terms'])
            self.assertIn('新キャラ', partial['terms'])
            self.assertEqual(open(official_path, 'rb').read(), orig_bytes)

    def test_long_official_pack_id_fork_not_truncated(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            long_pid = 'official_pack_' + 'x' * 26  # 40 chars
            self.assertEqual(len(long_pid), 40)
            off_path = os.path.join(tmpdir, f'{long_pid}.json')
            with open(off_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'meta': {
                        'id': long_pid,
                        'name': '超长官方词库',
                        'src_lang': 'ja',
                        'dest_lang': 'zh-CN',
                        'version': '1.0.0',
                        'origin': 'official',
                    },
                    'terms': {'既存': '已有'},
                    'entries': [],
                }, f, ensure_ascii=False)
            orig_bytes = open(off_path, 'rb').read()

            u1 = _mock_http_response({'choices': [{'message': {'content': '{"archetype":"other","update_summary":"add"}'}}]})
            u2 = _mock_http_response({'choices': [{'message': {'content': '{"terms":{"新規":"新增"}}'}}]})
            u3 = _mock_http_response({'choices': [{'message': {'content': '{"entries":[]}'}}]})
            ai_cfg = {'base_url': 'https://api.deepseek.com', 'api_key': 'sk-mock', 'model': 'deepseek-flash'}

            # 1. 首次派生生成 49 字符 _personal.json，不截断也不覆盖原 40 字符官方包
            with patch('foxo.pack_builder._session.post', side_effect=[u1, u2, u3]):
                res1 = update_game_pack_with_ai(
                    pack_id=long_pid, ai_cfg=ai_cfg, translation_source='ai', packs_dir=tmpdir,
                )
            expected_id1 = f'{long_pid}_personal'
            self.assertTrue(res1['forked'])
            self.assertEqual(res1['pack_id'], expected_id1)
            self.assertTrue(os.path.isfile(os.path.join(tmpdir, f'{expected_id1}.json')))
            self.assertEqual(open(off_path, 'rb').read(), orig_bytes)

            # 2. 再次派生生成 _personal_2.json，不覆盖 _personal.json
            with patch('foxo.pack_builder._session.post', side_effect=[u1, u2, u3]):
                res2 = update_game_pack_with_ai(
                    pack_id=long_pid, ai_cfg=ai_cfg, translation_source='ai', packs_dir=tmpdir,
                )
            expected_id2 = f'{long_pid}_personal_2'
            self.assertEqual(res2['pack_id'], expected_id2)
            self.assertTrue(os.path.isfile(os.path.join(tmpdir, f'{expected_id2}.json')))

            # 3. 中途取消保存 partial_pack 也保留 _personal_3 完整 ID
            cancel_ev = threading.Event()
            cnt = {'n': 0}

            def _cancel_post(*args, **kwargs):
                cnt['n'] += 1
                if cnt['n'] == 1:
                    return u1
                cancel_ev.set()
                return u2

            with patch('foxo.pack_builder._session.post', side_effect=_cancel_post):
                res_c = update_game_pack_with_ai(
                    pack_id=long_pid, ai_cfg=ai_cfg, translation_source='ai', packs_dir=tmpdir, cancel_event=cancel_ev,
                )
            expected_id3 = f'{long_pid}_personal_3'
            saved_pid3, saved_path3, _, _ = save_pack_data(
                res_c['partial_pack'], packs_dir=tmpdir, merge_existing=False, preserve_id=True,
            )
            self.assertEqual(saved_pid3, expected_id3)
            self.assertTrue(os.path.isfile(saved_path3))
            self.assertEqual(open(off_path, 'rb').read(), orig_bytes)

            # 4. 对已派生的 49 字符个人版执行原地增量更新，不截断回官方包
            u2_more = _mock_http_response({'choices': [{'message': {'content': '{"terms":{"追加":"再新增"}}'}}]})
            with patch('foxo.pack_builder._session.post', side_effect=[u1, u2_more, u3]):
                res_upd = update_game_pack_with_ai(
                    pack_id=expected_id1, ai_cfg=ai_cfg, translation_source='ai', packs_dir=tmpdir,
                )
            self.assertFalse(res_upd['forked'])
            self.assertEqual(res_upd['pack_id'], expected_id1)
            self.assertEqual(open(off_path, 'rb').read(), orig_bytes)
            with open(os.path.join(tmpdir, f'{expected_id1}.json'), 'r', encoding='utf-8') as f:
                p1_saved = json.load(f)
            self.assertIn('追加', p1_saved['terms'])


class TestExternalPromptScanImportDelete(unittest.TestCase):
    def test_ensure_bundled_skill_seeded_and_spec_collects_skills(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            seeded_path = ensure_pack_builder_skill_file(skills_dir=tmpdir)
            self.assertTrue(os.path.isfile(seeded_path))
            self.assertTrue(seeded_path.endswith(os.path.join('foxo-game-pack-builder', 'SKILL.md')))
            prompt, pid, target_path = build_external_pack_prompt(
                'Granblue Fantasy', packs_dir=tmpdir, skill_path=seeded_path,
            )
            self.assertEqual(pid, 'granblue_fantasy')
            self.assertIn(seeded_path, prompt)
            self.assertIn(target_path, prompt)

        spec_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'foxo.spec')
        with open(spec_path, 'r', encoding='utf-8') as f:
            spec_text = f.read()
        self.assertIn('skill_files', spec_text)
        self.assertIn("os.path.join(PROJ, 'skills')", spec_text)

    def test_external_prompt_and_scan_import_delete(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            prompt, pid, target_path = build_external_pack_prompt('Granblue Fantasy', packs_dir=tmpdir)
            self.assertEqual(pid, 'granblue_fantasy')
            self.assertTrue(target_path.endswith('granblue_fantasy.json'))
            self.assertIn(target_path, prompt)
            self.assertIn('SKILL.md', prompt)
            self.assertIn('Granblue Fantasy', prompt)
            self.assertNotIn('Web AI', prompt)
            self.assertNotIn('Clipboard', prompt)

            # 粘贴带 markdown 代码围栏的 JSON 导入
            fenced = '```json\n' + json.dumps({
                'meta': {'id': 'granblue_fantasy', 'name': '碧蓝幻想 (GBF)'},
                'terms': {'騎空団': '骑空团'},
                'entries': [{'category': 'ui', 'src': '編成', 'dst': '编队'}],
            }, ensure_ascii=False) + '\n```'
            info = import_pack_from_json_text(fenced, packs_dir=tmpdir)
            self.assertEqual(info['pack_id'], 'granblue_fantasy')
            self.assertEqual(info['terms_count'], 1)
            self.assertEqual(info['entries_count'], 1)

            # 写入一个损坏的 JSON 验证 scan_and_validate_packs 能识别有效与无效文件
            with open(os.path.join(tmpdir, 'broken.json'), 'w', encoding='utf-8') as f:
                f.write('{broken json')

            report = scan_and_validate_packs(packs_dir=tmpdir, known_ids=set())
            self.assertEqual(len(report['valid_packs']), 1)
            self.assertEqual(len(report['new_packs']), 1)
            self.assertEqual(report['new_packs'][0]['pack_id'], 'granblue_fantasy')
            self.assertEqual(len(report['invalid_files']), 1)
            self.assertEqual(report['invalid_files'][0][0], 'broken.json')

            # 从文件导入并增量合并
            ext_file = os.path.join(tmpdir, 'incoming_ext.json')
            with open(ext_file, 'w', encoding='utf-8') as f:
                json.dump({
                    'meta': {'id': 'granblue_fantasy', 'name': '碧蓝幻想 (GBF)'},
                    'terms': {'星晶獣': '星晶兽'},
                    'entries': [],
                }, f, ensure_ascii=False)
            merged = import_pack_from_file(ext_file, packs_dir=tmpdir, merge_existing=True)
            self.assertEqual(merged['terms_count'], 2)
            self.assertEqual(merged['entries_count'], 1)

            # 删除保护：内置包不可删除，自定义包可删除
            self.assertFalse(delete_custom_pack('azur_promilia', packs_dir=tmpdir))
            self.assertTrue(delete_custom_pack('granblue_fantasy', packs_dir=tmpdir))
            self.assertFalse(os.path.exists(os.path.join(tmpdir, 'granblue_fantasy.json')))

    def test_slugify_and_validation_errors(self):
        s_cn = slugify_pack_id('未知中文游戏')
        self.assertTrue(s_cn.startswith('game_'))
        with self.assertRaises(ValueError):
            validate_and_normalize_pack_data({'meta': {'name': 'empty'}, 'terms': {}, 'entries': []})


class TestTopBarGameSelectorAndPacksTabUI(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self._orig_pack = config.get('active_game_pack', 'azur_promilia')
        self._orig_lang = get_language()
        self._orig_warmup = config.get('ocr_warmup', True)
        self._orig_auto = config.get('auto_check_update', True)

    def tearDown(self):
        config['active_game_pack'] = self._orig_pack
        config['ocr_warmup'] = self._orig_warmup
        config['auto_check_update'] = self._orig_auto
        set_language(self._orig_lang)

    def test_top_bar_dropdown_replaces_dict_btn_and_navigates_to_packs_tab(self):
        from foxo.ui.settings_window import SettingsWindow

        config['ocr_warmup'] = False
        config['auto_check_update'] = False
        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config') as mock_save:
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.show()
                self.app.processEvents()

                # 上方原「词库管理」按钮已删除，替换为选择当前游戏下拉按钮
                self.assertFalse(hasattr(win, '_home_dict_btn'))
                self.assertIsNotNone(win._game_pack_btn)
                self.assertIn('packs', win.settings_panel._nav_buttons)

                # 下拉按钮展开并包含「创建专属游戏」
                win._game_pack_btn.open_popup()
                self.app.processEvents()
                popup = win._game_pack_btn._popup
                self.assertIsNotNone(popup)
                self.assertIsNotNone(popup._create_row)
                win._game_pack_btn.close_popup()

                # 切换当前游戏同步写入配置
                win._game_pack_btn.pack_selected.emit('none')
                self.app.processEvents()
                self.assertEqual(config['active_game_pack'], 'none')
                self.assertEqual(win._game_pack_btn.active_pack_id(), 'none')
                self.assertGreaterEqual(mock_save.call_count, 1)

                # 点击「创建专属游戏」先弹窗提醒，确认后进入设置 -> 词库包页
                with patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.Ok) as mock_msg:
                    win._game_pack_btn.create_requested.emit()
                    self.app.processEvents()
                    self.assertEqual(mock_msg.call_count, 1)
                    self.assertEqual(win._top_tabs.current_key(), 'settings')
                    self.assertEqual(win.settings_panel._current_tab, 'packs')
                    self.assertIsNotNone(win.settings_panel._pack_game_name_edit)

                # 词库包页可在内置 AI 制作与 AI 编程工具 Skill 制作间切换并生成提示词
                from foxo.ui.motion import AnimatedScrollBar
                sp = win.settings_panel
                self.assertIsInstance(sp._pack_ref_edit.verticalScrollBar(), AnimatedScrollBar)
                self.assertIsInstance(sp._pack_prompt_preview.verticalScrollBar(), AnimatedScrollBar)
                self.assertFalse(hasattr(sp, '_pack_paste_btn'))
                self.assertIsNotNone(sp._pack_import_btn)
                self.assertIsNotNone(sp._pack_open_dir_btn)
                sp._pack_game_name_edit.setText('Umamusume')
                sp._on_pack_build_mode_changed('external')
                self.app.processEvents()
                self.assertFalse(sp._pack_external_box.isHidden())
                self.assertTrue(sp._pack_builtin_box.isHidden())
                preview_text = sp._pack_prompt_preview.toPlainText()
                self.assertIn('Umamusume', preview_text)
                self.assertIn('SKILL.md', preview_text)
                self.assertNotIn('网页版', preview_text)
                self.assertNotIn('Web AI', preview_text)

                # 切回内置模式，确认已移除「制作规模」切换控件
                sp._on_pack_build_mode_changed('builtin')
                self.app.processEvents()
                self.assertFalse(sp._pack_builtin_box.isHidden())
                self.assertTrue(sp._pack_external_box.isHidden())
                self.assertIsNone(getattr(sp, '_pack_tier_seg', None))

                # 官方内置词库 azur_promilia 也显示「AI 补全」按钮；个人创建与官方词库分别显示对应徽章
                from PySide6.QtWidgets import QLabel
                from foxo.ui.widgets import AnimatedSecondaryButton
                upd_btns_official = [
                    b for b in sp._content_frame.findChildren(AnimatedSecondaryButton)
                    if b.text() == 'AI 补全'
                ]
                self.assertGreaterEqual(len(upd_btns_official), 1)

                from foxo.game_pack import pack_manager
                fake_packs = {
                    'azur_promilia': MagicMock(meta={'version': '1.6.2', 'origin': 'official'}),
                    'remote_official': MagicMock(meta={'version': '1.1.0', 'origin': 'official'}),
                    'demo_rpg': MagicMock(meta={'version': '1.0.0', 'origin': 'personal'}),
                }
                with patch.object(
                    pack_manager,
                    'list_packs',
                    return_value=[
                        ('azur_promilia', '蓝色星原：旅谣', 10, 20),
                        ('remote_official', '远端官方词库', 6, 9),
                        ('demo_rpg', '演示RPG (Demo RPG)', 5, 8),
                    ],
                ), patch.object(pack_manager, 'get_pack', side_effect=lambda pid: fake_packs.get(pid)):
                    sp._refresh_existing_packs_list()
                    self.app.processEvents()
                badge_texts = [lbl.text() for lbl in sp._content_frame.findChildren(QLabel)]
                self.assertIn('官方内置', badge_texts)
                self.assertIn('官方词库', badge_texts)
                self.assertIn('个人创建', badge_texts)

                upd_btns = [
                    b for b in sp._content_frame.findChildren(AnimatedSecondaryButton)
                    if b.text() == 'AI 补全'
                ]
                self.assertEqual(len(upd_btns), 3)
                sp._on_pack_build_mode_changed('external')
                self.app.processEvents()
                upd_btns[0].click()
                self.app.processEvents()
                fork_preview = sp._pack_prompt_preview.toPlainText()
                self.assertIn('meta.origin="personal"', fork_preview)
                self.assertIn('Do NOT modify', fork_preview)

                upd_btns[2].click()
                self.app.processEvents()
                upd_preview = sp._pack_prompt_preview.toPlainText()
                self.assertIn('incrementally update', upd_preview)
                self.assertIn('SKILL.md', upd_preview)

                # 官方词库派生更新完成后，弹窗询问是否切换，确认后调用 _activate_game_pack
                with patch('foxo.ui.settings_window._show_message_box', return_value=QMessageBox.Yes) as mock_q, \
                     patch.object(sp, '_activate_game_pack') as mock_act:
                    sp._on_pack_build_finished({
                        'cancelled': False,
                        'is_update': True,
                        'up_to_date': False,
                        'forked': True,
                        'source_pack_id': 'azur_promilia',
                        'pack_id': 'azur_promilia_personal',
                        'name': '蓝色星原：旅谣（个人版）',
                        'version': '1.6.3',
                        'added_terms': 2,
                        'added_entries': 3,
                        'terms_count': 12,
                        'entries_count': 23,
                        'usage': {'total_tokens': 100, 'requests': 3},
                    })
                    self.app.processEvents()
                    self.assertEqual(mock_q.call_count, 1)
                    mock_act.assert_called_once_with('azur_promilia_personal')

                # 词库编辑器目标下拉框不应拼接「(N词/M段)」后缀，且分类下拉包含通用分类
                from foxo.ui.game_dict_dialog import GameDictDialog, _ENTRY_CAT_ITEMS
                self.assertIn('system', _ENTRY_CAT_ITEMS)
                self.assertIn('story', _ENTRY_CAT_ITEMS)
                self.assertIn('location', _ENTRY_CAT_ITEMS)
                dlg = GameDictDialog()
                dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
                try:
                    for idx in range(dlg.target_combo.count()):
                        txt = dlg.target_combo.itemText(idx)
                        self.assertNotIn('词/', txt)
                        self.assertNotIn('段)', txt)
                finally:
                    dlg.close()
        finally:
            if win is not None:
                win.overlay.close()
                win.close()
                self.app.processEvents()


if __name__ == '__main__':
    unittest.main()
