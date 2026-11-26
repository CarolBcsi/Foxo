"""游戏词库包（Game Pack）与技能/装备描述直替引擎测试"""

import os
import json
import time
import tempfile
import unittest

from foxo.game_pack import GamePack, GamePackManager, extract_number_template, pack_manager
from foxo.translation import lookup_glossary_exact, build_ai_system_prompt
from foxo.config import config


class TestGamePackMatching(unittest.TestCase):
    def setUp(self):
        self.pack = GamePack('test_game', {
            'meta': {'id': 'test_game', 'name': 'Test RPG'},
            'terms': {
                '星臨者': '星临者',
                'キボ': '奇波',
                '星響スキル': '星鸣技',
            },
            'entries': [
                {
                    'category': 'skill',
                    'title': '显式占位符技能',
                    'src': '前方の敵に攻撃力の{0}%の炎属性ダメージを与える。',
                    'dst': '对前方敌人造成攻击力{0}%的火属性伤害。',
                },
                {
                    'category': 'skill',
                    'title': '直接粘贴Wiki原文技能（自动抽数值）',
                    'src': '範囲内の味方の攻撃力を120%上昇させ、5秒間継続する。',
                    'dst': '使范围内友方攻击力提升120%，持续5秒。',
                },
                {
                    'category': 'equipment',
                    'title': '装备特效',
                    'src': '装備者の会心率が15.5%上昇し、スキルダメージが24%増加する。',
                    'dst': '装备者的暴击率提升15.5%，技能伤害提高24%。',
                },
            ],
        })

    def test_exact_term_match(self):
        self.assertEqual(self.pack.match('星臨者'), '星临者')
        self.assertEqual(self.pack.match('星響スキル'), '星鸣技')

    def test_placeholder_template_live_numbers(self):
        live = '前方の敵に攻撃力の240.5%の炎属性ダメージを与える。'
        self.assertEqual(
            self.pack.match(live),
            '对前方敌人造成攻击力240.5%的火属性伤害。',
        )

    def test_auto_templatized_wiki_paste_on_level_up(self):
        """直接粘贴 1 级 Wiki 原文后，玩家升级到满级数值变化时仍应 0ms 精确命中并回填实时数值"""
        live_lv7 = '範囲内の味方の攻撃力を185.5%上昇させ、8秒間継続する。'
        self.assertEqual(
            self.pack.match(live_lv7),
            '使范围内友方攻击力提升185.5%，持续8秒。',
        )

    def test_fuzzy_match_tolerates_ocr_typo(self):
        """OCR 偶尔认错 1~2 个假名或丢标点，容错模糊匹配仍能命中官方描述并保留实时数值"""
        # 把「装備者」错认成「装傭者」，把「、」丢失，且数值变化为 20.0% / 36%
        noisy_ocr = '装傭者の会心率が20.0%上昇しスキルダメージが36%増加する'
        self.assertEqual(
            self.pack.match(noisy_ocr, fuzzy_threshold=0.85),
            '装备者的暴击率提升20.0%，技能伤害提高36%。',
        )

    def test_unrelated_text_does_not_false_match(self):
        self.assertIsNone(self.pack.match('まったく別の説明文です。'))

    def test_extract_number_template_preserves_existing_placeholders(self):
        tpl, nums = extract_number_template('攻撃力の{0}%アップ')
        self.assertEqual(tpl, '攻撃力の{0}%アップ')
        self.assertEqual(nums, [])

    def test_normalized_term_match_tolerates_brackets_and_spaces(self):
        self.assertEqual(self.pack.match('「星臨者」'), '星临者')
        self.assertEqual(self.pack.match('星響 スキル'), '星鸣技')

    def test_multiline_match_all_or_nothing(self):
        hit = self.pack.match('星臨者\nLv.5\n前方の敵に攻撃力の180%の炎属性ダメージを与える。')
        self.assertEqual(hit, '星临者\nLv.5\n对前方敌人造成攻击力180%的火属性伤害。')

        partial_miss = self.pack.match('星臨者\n未収録の説明テキストです')
        self.assertIsNone(partial_miss)

    def test_large_pack_ngram_fuzzy_recall_and_latency(self):
        def _code(idx):
            # 生成无数字的唯一 4 字母代号，避免与 {0} 占位符混用
            chars = []
            v = idx
            for _ in range(4):
                chars.append(chr(ord('A') + (v % 26)))
                v //= 26
            return ''.join(reversed(chars))

        entries = []
        for i in range(2500):
            code = _code(i)
            entries.append({
                'category': 'skill',
                'title': f'Skill {code}',
                'src': f'テスト用のスキル{code}を発動し、敵単体に攻撃力の{{0}}%の特殊属性ダメージを与える。',
                'dst': f'发动测试技能{code}，对单个敌人造成攻击力{{0}}%的特殊属性伤害。',
            })
        large_pack = GamePack('large_test', {'meta': {'id': 'large_test'}, 'terms': {}, 'entries': entries})

        target_code = _code(1234)
        # 含 1 字 OCR 错别字 + 实时数值变化
        noisy = f'テスト用のスキル{target_code}を発動し、敵単体に攻撃力の245%の特殊属牲ダメージを与える。'
        t0 = time.perf_counter()
        hit = large_pack.match(noisy, fuzzy_threshold=0.86)
        elapsed_hit = time.perf_counter() - t0
        self.assertEqual(hit, f'发动测试技能{target_code}，对单个敌人造成攻击力245%的特殊属性伤害。')
        self.assertLess(elapsed_hit, 0.05)

        t1 = time.perf_counter()
        miss = large_pack.match('まったく関係のない長文テキストで、どのスキルにも一致しない内容です。', fuzzy_threshold=0.86)
        elapsed_miss = time.perf_counter() - t1
        self.assertIsNone(miss)
        self.assertLess(elapsed_miss, 0.05)


class TestAzurPromiliaBuiltinPack(unittest.TestCase):
    def test_builtin_azur_promilia_loaded_and_wired(self):
        pack_manager.reload()
        pack = pack_manager.get_pack('azur_promilia')
        self.assertIsNotNone(pack)
        self.assertEqual(lookup_glossary_exact('キボ'), '奇波')
        self.assertEqual(lookup_glossary_exact('星響スキル'), '星鸣技')
        self.assertEqual(lookup_glossary_exact('アビィ'), '阿比')

        prompt = build_ai_system_prompt('ja', 'zh-CN', is_batch=True)
        self.assertIn('- キボ => 奇波', prompt)
        self.assertIn('- 星臨者 => 星临者', prompt)

    def test_csv_batch_import(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pack_path = os.path.join(tmpdir, 'demo.json')
            with open(pack_path, 'w', encoding='utf-8') as f:
                f.write('{"meta": {"id": "demo", "name": "Demo"}, "terms": {}, "entries": []}')
            csv_path = os.path.join(tmpdir, 'skills.csv')
            with open(csv_path, 'w', encoding='utf-8-sig', newline='') as f:
                f.write('category,title,src,dst\n')
                f.write('term,,星結び,星结\n')
                f.write('skill,火焰斩,敵に100%の炎ダメージを与える。,对敌人造成100%火属性伤害。\n')

            mgr = GamePackManager(packs_dir=tmpdir)
            added = mgr.import_entries_from_csv('demo', csv_path)
            self.assertEqual(added, 2)

            reloaded = GamePackManager(packs_dir=tmpdir).get_pack('demo')
            self.assertEqual(reloaded.match('星結び'), '星结')
            self.assertEqual(reloaded.match('敵に165%の炎ダメージを与える。'), '对敌人造成165%火属性伤害。')

    def test_json_batch_import(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            pack_path = os.path.join(tmpdir, 'demo.json')
            with open(pack_path, 'w', encoding='utf-8') as f:
                f.write('{"meta": {"id": "demo", "name": "Demo"}, "terms": {}, "entries": []}')

            obj_json = os.path.join(tmpdir, 'part1.json')
            with open(obj_json, 'w', encoding='utf-8') as f:
                json.dump({
                    'terms': {'同調強度': '同调强度'},
                    'entries': [
                        {
                            'category': 'anima',
                            'title': '测试灵子',
                            'src': '星響スキル発動時、同調強度+{0}。',
                            'dst': '施放星鸣技时，同调强度提高{0}。',
                        }
                    ],
                }, f, ensure_ascii=False)

            arr_json = os.path.join(tmpdir, 'part2.json')
            with open(arr_json, 'w', encoding='utf-8') as f:
                json.dump([
                    {'category': 'term', 'src': '破壊', 'dst': '破坏'},
                    {
                        'category': 'item',
                        'title': '测试道具',
                        'src': 'HPを{0}回復する。',
                        'dst': '恢复{0}点生命值。',
                    },
                ], f, ensure_ascii=False)

            mgr = GamePackManager(packs_dir=tmpdir)
            self.assertEqual(mgr.import_entries_from_json('demo', obj_json), 2)
            self.assertEqual(mgr.import_entries_from_json('demo', arr_json), 2)

            reloaded = GamePackManager(packs_dir=tmpdir).get_pack('demo')
            self.assertEqual(reloaded.match('同調強度'), '同调强度')
            self.assertEqual(reloaded.match('破壊'), '破坏')
            self.assertEqual(reloaded.match('星響スキル発動時、同調強度+90。'), '施放星鸣技时，同调强度提高90。')
            self.assertEqual(reloaded.match('HPを500回復する。'), '恢复500点生命值。')

    def test_builtin_azur_promilia_entries_clean_and_matchable(self):
        pack_manager.reload()
        pack = pack_manager.get_pack('azur_promilia')
        self.assertIsNotNone(pack)
        self.assertGreaterEqual(len(pack.terms), 250)
        self.assertGreaterEqual(len(pack.entries), 200)
        for entry in pack.entries:
            src = entry.get('src', '')
            dst = entry.get('dst', '')
            self.assertTrue(src and dst)
            self.assertNotIn('<span', src)
            self.assertNotIn('<br', src)
            self.assertNotIn('<span', dst)
            self.assertNotIn('<br', dst)
            self.assertNotIn('？', src)
            # 用示例数值替换占位符后应能精确命中
            sample_src = src
            for idx in range(12):
                sample_src = sample_src.replace(f'{{{idx}}}', str(10 + idx))
            self.assertIsNotNone(pack.match(sample_src), f'Entry failed self-match: {src}')

    def test_builtin_azur_promilia_expanded_terms_and_references(self):
        pack_manager.reload()
        pack = pack_manager.get_pack('azur_promilia')
        self.assertIsNotNone(pack)
        self.assertEqual(pack.match('イヤリング'), '耳环')
        self.assertEqual(pack.match('異生類'), '异生类')
        self.assertEqual(pack.match('セット効果'), '套装效果')
        self.assertEqual(pack.match('フリス'), '弗利斯')

        self.assertTrue(pack_manager.has_references('azur_promilia'))
        refs = pack_manager.load_references('azur_promilia')
        items = refs.get('items', [])
        self.assertGreaterEqual(len(items), 1500)
        cats = {it.get('category') for it in items}
        for req_cat in ('equipment', 'gift', 'item', 'dish', 'kibo'):
            self.assertIn(req_cat, cats)

        boardgame = [it for it in items if it.get('name') == '桌上游戏组合']
        self.assertTrue(boardgame)
        self.assertEqual(boardgame[0].get('category'), 'gift')
        self.assertIn('友好度', boardgame[0].get('desc', ''))

        for it in items:
            for val in it.values():
                if isinstance(val, str):
                    self.assertNotIn('<br', val.lower())
                    self.assertNotIn('<span', val.lower())
                    self.assertNotIn('{{', val)

    def test_azur_promilia_ui_decorations_and_kana_diacritic_fallback(self):
        pack_manager.reload()
        pack = pack_manager.get_pack('azur_promilia')
        self.assertIsNotNone(pack)

        # 游戏 UI 装饰符归一化 + 常见无歧义片假名去浊音容错
        self.assertEqual(pack.match('◆ヘルプ・'), '帮助')
        self.assertEqual(pack.match('◆バッグ◆'), '背包')
        self.assertEqual(pack.match('◆パッグ◆'), '背包')
        self.assertEqual(pack.match('◆星源の庭◆'), '星源之庭')
        self.assertEqual(pack.match('◆実績◆'), '成就')
        self.assertEqual(pack.match('キホのタマコ'), '奇波之蛋')
        self.assertEqual(pack.match('クエストアイテム'), '任务道具')

        # 存在碰撞的去浊音词条不得误配
        collision_pack = GamePack('collision_test', {
            'meta': {'id': 'collision_test'},
            'terms': {
                'バフ': '增益',
                'パフ': '泡芙',
            },
            'entries': [],
        })
        self.assertEqual(collision_pack.match('バフ'), '增益')
        self.assertEqual(collision_pack.match('パフ'), '泡芙')
        self.assertIsNone(collision_pack.match('ハフ'))


class TestGamePackCrudAndReferences(unittest.TestCase):
    def test_term_crud_and_entry_toggle_persistence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            packs_dir = os.path.join(tmpdir, 'packs')
            os.makedirs(packs_dir, exist_ok=True)
            pack_path = os.path.join(packs_dir, 'demo.json')
            with open(pack_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'meta': {'id': 'demo', 'name': 'Demo'},
                    'terms': {'キボ': '奇波'},
                    'entries': [
                        {
                            'category': 'skill',
                            'title': '火球',
                            'src': '敵に{0}%の火ダメージ。',
                            'dst': '对敌人造成{0}%火属性伤害。',
                        },
                        {
                            'category': 'equipment',
                            'title': '耳环特效',
                            'src': '装備者の会心率が{0}%上昇する。',
                            'dst': '装备者暴击率提升{0}%。',
                        },
                    ],
                }, f, ensure_ascii=False)

            mgr = GamePackManager(packs_dir=packs_dir)
            pack = mgr.get_pack('demo')
            self.assertEqual(pack.enabled_entries_count(), 2)

            # 术语修改与删除
            self.assertTrue(pack.update_term('キボ', '星霊', '奇波伙伴'))
            self.assertIsNone(pack.match('キボ'))
            self.assertEqual(pack.match('星霊'), '奇波伙伴')
            self.assertTrue(pack.remove_term('星霊'))
            self.assertIsNone(pack.match('星霊'))

            # 单独停用条目 0，条目 1 仍正常工作
            self.assertTrue(pack.set_entry_enabled(0, False))
            self.assertEqual(pack.enabled_entries_count(), 1)
            self.assertIsNone(pack.match('敵に120%の火ダメージ。'))
            self.assertEqual(pack.match('装備者の会心率が15%上昇する。'), '装备者暴击率提升15%。')

            # 编辑停用中的条目应保留停用状态
            self.assertTrue(pack.update_entry(0, '敵に{0}%の炎ダメージ。', '造成{0}%火伤。', category='skill', title='新火球'))
            self.assertIsNone(pack.match('敵に120%の炎ダメージ。'))
            pack.save()

            # 重新加载后停用状态持久化
            reloaded = GamePackManager(packs_dir=packs_dir).get_pack('demo')
            self.assertEqual(reloaded.enabled_entries_count(), 1)
            self.assertIsNone(reloaded.match('敵に120%の炎ダメージ。'))
            self.assertTrue(reloaded.set_entry_enabled(0, True))
            self.assertEqual(reloaded.match('敵に120%の炎ダメージ。'), '造成120%火伤。')
            self.assertNotIn('enabled', reloaded.entries[0])

            # 删除条目
            self.assertTrue(reloaded.remove_entry(0))
            self.assertEqual(len(reloaded.entries), 1)
            self.assertEqual(reloaded.entries[0]['title'], '耳环特效')

    def test_references_load_and_bind(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            packs_dir = os.path.join(tmpdir, 'packs')
            refs_dir = os.path.join(tmpdir, 'references')
            os.makedirs(packs_dir, exist_ok=True)
            os.makedirs(refs_dir, exist_ok=True)
            with open(os.path.join(packs_dir, 'demo.json'), 'w', encoding='utf-8') as f:
                json.dump({'meta': {'id': 'demo', 'name': 'Demo'}, 'terms': {}, 'entries': []}, f)
            with open(os.path.join(refs_dir, 'demo.json'), 'w', encoding='utf-8') as f:
                json.dump({
                    'meta': {'id': 'demo', 'name': 'Demo Refs'},
                    'items': [
                        {'category': 'gift', 'name': '桌上游戏组合', 'desc': '赠予伙伴后可提升友好度。'}
                    ],
                }, f, ensure_ascii=False)

            mgr = GamePackManager(packs_dir=packs_dir, references_dir=refs_dir)
            self.assertTrue(mgr.has_references('demo'))
            self.assertFalse(mgr.has_references('missing'))
            refs = mgr.load_references('demo')
            self.assertEqual(len(refs['items']), 1)
            self.assertEqual(mgr.load_references('missing')['items'], [])

            self.assertTrue(mgr.bind_reference_to_pack('demo', 'ボードゲームセット', '桌上游戏组合', as_term=True))
            self.assertTrue(mgr.bind_reference_to_pack(
                'demo', '仲間に贈ると好感度が上がる。', '赠予伙伴后可提升友好度。', category='gift', title='桌上游戏组合'
            ))
            reloaded = GamePackManager(packs_dir=packs_dir, references_dir=refs_dir).get_pack('demo')
            self.assertEqual(reloaded.match('ボードゲームセット'), '桌上游戏组合')
            self.assertEqual(reloaded.match('仲間に贈ると好感度が上がる。'), '赠予伙伴后可提升友好度。')


class TestGameDictDialogOffscreen(unittest.TestCase):
    def test_dialog_interactive_lists_and_reference_pairing(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        import foxo.ui.game_dict_dialog as dlg_mod

        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)

        with tempfile.TemporaryDirectory() as tmpdir:
            packs_dir = os.path.join(tmpdir, 'packs')
            refs_dir = os.path.join(tmpdir, 'references')
            os.makedirs(packs_dir, exist_ok=True)
            os.makedirs(refs_dir, exist_ok=True)
            with open(os.path.join(packs_dir, 'demo.json'), 'w', encoding='utf-8') as f:
                json.dump({
                    'meta': {'id': 'demo', 'name': 'Demo Pack'},
                    'terms': {'キボ': '奇波', '装備': '装备'},
                    'entries': [
                        {
                            'category': 'skill',
                            'title': '测试技能',
                            'src': '敵に{0}%のダメージ。',
                            'dst': '对敌人造成{0}%伤害。',
                        },
                        {
                            'category': 'equipment',
                            'title': '彼岸之影',
                            'src': '装備者の会心率が{0}%上昇する。',
                            'dst': '装备者暴击率提高{0}%。',
                        },
                    ],
                }, f, ensure_ascii=False)
            with open(os.path.join(refs_dir, 'demo.json'), 'w', encoding='utf-8') as f:
                json.dump({
                    'meta': {'id': 'demo'},
                    'items': [
                        {
                            'category': 'gift',
                            'name': '桌上游戏组合',
                            'subtype': '牵绊礼物',
                            'rarity': '5星',
                            'desc': '风靡普罗米利亚的桌上游戏。赠予伙伴后，可提升与她的友好度。',
                            'source': '栗栗花小铺购买',
                        },
                        {
                            'category': 'equipment',
                            'name': '彼岸之影',
                            'subtype': '耳环',
                            'rarity': '5星',
                            'desc': '一件头饰。',
                            'set_bonus': '2件套：暴击率提高8%',
                        },
                    ],
                }, f, ensure_ascii=False)

            temp_mgr = GamePackManager(packs_dir=packs_dir, references_dir=refs_dir)
            orig_mgr = dlg_mod.pack_manager
            orig_active = config.get('active_game_pack')
            dlg_mod.pack_manager = temp_mgr
            config['active_game_pack'] = 'demo'
            try:
                dlg = dlg_mod.GameDictDialog()
                self.assertEqual(dlg.tabs.count(), 3)
                self.assertEqual(dlg.terms_table.rowCount(), 2)
                self.assertEqual(dlg.entries_table.rowCount(), 2)
                self.assertEqual(dlg.ref_table.rowCount(), 2)

                # 术语搜索与删除
                dlg.terms_search.setText('キボ')
                self.assertEqual(dlg.terms_table.rowCount(), 1)
                dlg.terms_table.selectRow(0)
                dlg._delete_selected_term()
                self.assertNotIn('キボ', temp_mgr.get_pack('demo').terms)
                dlg.terms_search.clear()
                self.assertEqual(dlg.terms_table.rowCount(), 1)

                # 直替分类筛选
                eq_idx = dlg.entry_cat_filter.findData('equipment')
                self.assertGreaterEqual(eq_idx, 0)
                dlg.entry_cat_filter.setCurrentIndex(eq_idx)
                self.assertEqual(dlg.entries_table.rowCount(), 1)
                self.assertEqual(dlg.entries_table.item(0, 2).text(), '彼岸之影')

                # 勾选停用词条并持久化
                dlg.entries_table.item(0, 0).setCheckState(Qt.Unchecked)
                reloaded = GamePackManager(packs_dir=packs_dir, references_dir=refs_dir).get_pack('demo')
                self.assertIsNone(reloaded.match('装備者の会心率が12%上昇する。'))

                # 编辑选中的直替条目
                dlg.entries_table.selectRow(0)
                dlg._edit_selected_entry()
                self.assertEqual(dlg.title_input.text(), '彼岸之影')
                dlg.entry_dst_input.setPlainText('装备者暴击率提升{0}%。')
                dlg._add_entry()
                self.assertEqual(temp_mgr.get_pack('demo').entries[1]['dst'], '装备者暴击率提升{0}%。')

                # 中文参考库搜索与一键配对带入
                dlg.ref_search.setText('桌上游戏')
                self.assertEqual(dlg.ref_table.rowCount(), 1)
                dlg.ref_table.selectRow(0)
                self.assertIn('栗栗花小铺购买', dlg.ref_detail.toPlainText())
                dlg.btn_pair_desc.click()
                self.assertEqual(dlg.tabs.currentIndex(), 1)
                self.assertEqual(dlg.cat_combo.currentText(), 'gift')
                self.assertEqual(dlg.title_input.text(), '桌上游戏组合')
                self.assertIn('友好度', dlg.entry_dst_input.toPlainText())
                dlg.close()
            finally:
                dlg_mod.pack_manager = orig_mgr
                if orig_active is None:
                    config.pop('active_game_pack', None)
                else:
                    config['active_game_pack'] = orig_active


if __name__ == '__main__':
    unittest.main()
