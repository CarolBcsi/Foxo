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

    def test_set_bonus_prefix_and_truncated_prefix_completion(self):
        demo = GamePack('set_trunc_demo', {
            'meta': {'id': 'set_trunc_demo'},
            'terms': {
                '旅路の錬磨': '行旅磨锋',
                '［支援］': '［赋予］',
            },
            'entries': [
                {
                    'category': 'equipment',
                    'title': '2件套攻击',
                    'src': '攻撃力が{0}%上昇する。',
                    'dst': '攻击力提高{0}%。',
                },
                {
                    'category': 'equipment',
                    'title': '4件套星鸣',
                    'src': '装着者が星響スキルを発動した後、チーム全体の与える全属性ダメージが{0}%増加する（効果時間：{1}秒）。',
                    'dst': '携带者施放星鸣技后，使全队造成的全属性伤害提高{0}%，持续{1}秒。',
                },
                {
                    'category': 'anima',
                    'title': '歧义A',
                    'src': '装着者のHPが{0}%未満の時、攻撃力が{1}%上昇する（効果時間：{2}秒）。',
                    'dst': '携带者生命值低于{0}%时，攻击力提高{1}%，持续{2}秒。',
                },
                {
                    'category': 'anima',
                    'title': '歧义B',
                    'src': '装着者のHPが{0}%未満の時、回復効果が{1}%上昇する（効果時間：{2}秒）。',
                    'dst': '携带者生命值低于{0}%时，治疗效果提高{1}%，持续{2}秒。',
                },
                {
                    'category': 'anima',
                    'title': '静态故事',
                    'src': 'この渓谷の風景は、ガーデナーの故郷とはまるで違っていた。けれど、その緑を守り続ければよい。',
                    'dst': '这座山谷的风景与守护者的故乡截然不同，但只要守住那抹绿意便已足够。',
                },
            ],
        })

        # 套装前缀剥离与多段套装合并
        self.assertEqual(demo.match('• 2点セット：攻撃力が10%上昇す\nる。'), '2件套：攻击力提高10%。')
        self.assertEqual(
            demo.match('旅路の錬磨\n• 2点セット：攻撃力が10%上昇す\nる。\n• 4点セット：装着者が星響スキルを\n発動した後、チーム全体の与える全\n属性ダメージが25%増加する（効果\n時間：30秒）。'),
            '行旅磨锋\n2件套：攻击力提高10%。\n4件套：携带者施放星鸣技后，使全队造成的全属性伤害提高25%，持续30秒。',
        )
        # 全角/半角方括号归一化
        self.assertEqual(demo.match('［支援］'), '［赋予］')
        self.assertEqual(demo.match('[支援]'), '［赋予］')

        # 截断长文本前缀补全（含未露出尾部占位符替换为省略号、带套装前缀截断与静态故事首行截断）
        self.assertEqual(
            demo.match('• 4点セット：装着者が星響スキルを発動した後、チーム全体の与える全属性ダメージが25%増加す'),
            '4件套：携带者施放星鸣技后，使全队造成的全属性伤害提高25%，持续…秒。',
        )
        self.assertEqual(
            demo.match('この谷の風景はガーデナーの故郷とはまるで違'),
            '这座山谷的风景与守护者的故乡截然不同，但只要守住那抹绿意便已足够。',
        )

        # 防误配：歧义前半句、无数值前半句、过短截断与 allow_fuzzy=False 均不得命中
        self.assertIsNone(demo.match('装着者のHPが50%未満の時、味方全体が回復'))
        self.assertIsNone(demo.match('装着者が星響スキルを発動した後、チーム全体の'))
        self.assertIsNone(demo.match('この渓谷の風景'))
        self.assertIsNone(demo.match('この谷の風景はガーデナーの故郷とはまるで違', allow_fuzzy=False))

        # 全角百分号 / WinRT 紧凑数值空格归一化不误配固定点数，空格分隔的双独立数值保持分离
        self.assertEqual(demo.match('• 2点セット：攻撃力が10％上昇す'), '2件套：攻击力提高10%。')
        self.assertEqual(demo.match('・2点セット:攻撃力が1 0 %上昇する。'), '2件套：攻击力提高10%。')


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
            self.assertNotRegex(src, r'？[%％秒回点层]|^？$')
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

    def test_azur_promilia_jp_wiki_equipment_anima_kibo_dish_completion(self):
        pack_manager.reload()
        pack = pack_manager.get_pack('azur_promilia')
        self.assertIsNotNone(pack)
        self.assertGreaterEqual(len(pack.terms), 500)
        self.assertGreaterEqual(len(pack.entries), 380)
        self.assertGreaterEqual(len(pack.terms) + len(pack.entries), 2100)

        cats = {}
        for e in pack.entries:
            c = e.get('category', '')
            cats[c] = cats.get(c, 0) + 1
        self.assertGreaterEqual(cats.get('equipment', 0), 15)
        self.assertGreaterEqual(cats.get('kibo', 0), 50)
        self.assertGreaterEqual(cats.get('anima', 0), 130)

        # 武器 / 装备 / 套装名直替
        self.assertEqual(pack.match('不滅の炎光'), '不熄的炎光')
        self.assertEqual(pack.match('潮鳴の声'), '潮鸣之声')
        self.assertEqual(pack.match('秘刃の破勢'), '藏锋破势')
        self.assertEqual(pack.match('残影の彼岸花'), '彼岸之影')

        # 套装效果动态数值模板直替
        self.assertEqual(
            pack.match('装着者が会心ダメージを与えた時、自身の会心ダメージが5.0%上昇する（20秒間：最大8スタック）。'),
            '携带者每次造成暴击伤害时，自身暴击伤害提高5.0%，持续20秒，至多可叠加8层。',
        )

        # 新增灵子名称与正式版效果直替
        self.assertEqual(pack.match('千朔の夢'), '一梦千约')
        self.assertEqual(
            pack.match('装着者が闇属性ダメージを与えた後、チーム全体の攻撃力が12.0%上昇する（最大5スタック、効果時間：20秒、クールタイム：2.8秒）。'),
            '携带者造成暗属性伤害后，使全队攻击力提高12.0%，持续20秒，至多可叠加5层，冷却2.8秒。',
        )

        # 奇波名、特性名与特性效果直替
        self.assertEqual(pack.match('ナイトフォール'), '怯影之翼')
        self.assertEqual(pack.match('豪奢な毛皮'), '华贵皮毛')
        self.assertEqual(
            pack.match('行動制御効果を受けない。キボ特殊スキルを発動した後、味方全員の会心ダメージが9.5%増加し、EX会心率が9.5%上昇する（効果時間：20秒）。'),
            '不受控制效果影响。施放奇波特技后友方全体造成的暴击伤害提高9.5%，超限会心率提高9.5%，持续20秒。',
        )

        # 素材与分级料理直替
        self.assertEqual(pack.match('獣霊の角'), '兽灵之角')
        self.assertEqual(pack.match('逸品の弾けるどっきりコーン'), '完美惊奇爆谷')

    def test_azur_promilia_full_equipment_flavor_affix_kibo_farm_completion(self):
        pack_manager.reload()
        pack = pack_manager.get_pack('azur_promilia')
        self.assertIsNotNone(pack)
        self.assertGreaterEqual(
            tuple(int(p) for p in pack.meta.get('version', '0.0.0').split('.')),
            (1, 4, 0),
        )
        self.assertGreaterEqual(len(pack.terms), 500)
        self.assertGreaterEqual(len(pack.entries), 605)
        self.assertGreaterEqual(len(pack.terms) + len(pack.entries), 2100)

        cats = {}
        for e in pack.entries:
            c = e.get('category', '')
            cats[c] = cats.get(c, 0) + 1
        self.assertGreaterEqual(cats.get('equipment', 0), 180)
        self.assertGreaterEqual(cats.get('skill', 0), 210)

        # 1~4 星与补齐 5 星装备名称直替
        self.assertEqual(pack.match('見習いハンターの短刀'), '见习猎人短刀')
        self.assertEqual(pack.match('森の守り手の刃'), '巡林者之刃')
        self.assertEqual(pack.match('斥候のダガー'), '卓行先锋之匕')
        self.assertEqual(pack.match('先駆けの旗'), '先驱之旗')
        self.assertEqual(pack.match('閃光の空隙'), '裂隙')
        self.assertEqual(pack.match('星降る腕輪'), '碎星')

        # 1~5 星装备背景风味文直替（含自然日文问号与多行段落）
        self.assertEqual(
            pack.match('木を削って作った短刀。殺傷能力はほとんどない。見習いハンターには、よい練習道具となっている。'),
            '一把以木材削制的短刀，虽然基本没有什么杀伤能力，但形貌已全，对于见习猎人来说是很好的练习工具。',
        )
        self.assertEqual(
            pack.match('翡翠の羽'),
            '翠华响',
        )
        jade_feather_flavor = (
            'ある職人が、偶然に一羽のカワセミを手に入れた。その羽の色を愛し、心を込めて育てはじめる。餌も住まいも、いつも自分のものより上等なものを与えたという。\n'
            'だが、「いずれその翡翠の羽を飾りにして、高値で売るつもりなのか」と戯れに尋ねられた。彼はふと、みずからの心を疑いはじめる。「自分が本当に愛しているのはカワセミではなく、その美しい羽なのか？」その迷いを拭えずにいたある日、鳥籠の戸を閉め忘れ、カワセミは飛び去ってしまう。\n'
            '胸にはぽっかりと穴が空いた。だが同時に、どこか楽になっている自分にも気づいていた。\n'
            '数日が過ぎ、部屋を掃いていると、机の下から二枚の翡翠の羽が出てきた。色は昔と変わらず鮮やかなままだった。職人はその羽で一対の耳飾りを仕立て、音なき響きをそこに託したという。'
        )
        self.assertIn('以作无声之响', pack.match(jade_feather_flavor) or '')

        # 装备单件词条动态数值模板回填（含跨位占位符与高阶双句词条）
        self.assertEqual(
            pack.match('装着者がチャージ攻撃を行った時、自身のEX強度が55上昇する（最大4スタック、効果時間：15秒）。最大までスタックすると、EX会心率が10%上昇する。'),
            '重击时，自身超限强度增加55点，至多可叠加4层，叠满后，自身超限会心率提高10%，持续15秒。',
        )
        self.assertEqual(
            pack.match('攻撃力が460上昇する。装着者がダメージを与えた時、自身の与ダメージが1.2%増加する（最大10スタック、効果時間：15秒）。'),
            '攻击力增加460点。携带者造成伤害时，自身造成的伤害提高1.2%，持续15秒，至多可叠加10层。',
        )
        self.assertEqual(
            pack.match('HP上限が3050上昇する。装着者のHPが20%未満の時、自身のHP上限の10%分のシールドを獲得する（クールタイム：20秒）。'),
            '生命值增加3050点。携带者生命值低于20%时，获得自身生命值上限10%的护盾，冷却20秒。',
        )

        # 刻印 / EX 术语与效果直替
        self.assertEqual(pack.match('火の刻印'), '火印记')
        self.assertEqual(pack.match('氷EX'), '冰超限')
        self.assertEqual(
            pack.match('光の刻印の数に応じて5秒ごとに次の攻撃に少量の光属性EXダメージが1回追加'),
            '根据光印记数量，每5秒使下次攻击附加1次少量光属性超限伤害。',
        )
        self.assertEqual(
            pack.match('敵に火属性EXダメージを1回与え、一定時間、継続して火属性EX小ダメージを与える'),
            '对敌人造成1次火属性超限伤害，一定时间内持续造成火属性超限小伤害。',
        )

        # 新补齐奇波、牧场素材、工艺品、农园设施、商店道具与道具说明文直替
        self.assertEqual(pack.match('アマルテイア'), '阿玛尔蒂亚')
        self.assertEqual(pack.match('シュネルフ'), '迅狼')
        self.assertEqual(pack.match('アザレイ'), '阿兹莱霆')
        self.assertEqual(pack.match('不動のコア'), '恒定核心')
        self.assertEqual(pack.match('彫刻の宝石箱'), '雕花首饰盒')
        self.assertEqual(pack.match('果樹園'), '林果园')
        self.assertEqual(pack.match('無垢な痕跡'), '纯粹忆痕')
        self.assertEqual(pack.match('一般的な原木。農園での加工に使える。'), '基础的原木，能够用于家园加工。')

    def test_azur_promilia_kibo_factors_fruits_and_home_talents(self):
        pack_manager.reload()
        pack = pack_manager.get_pack('azur_promilia')
        self.assertIsNotNone(pack)
        self.assertGreaterEqual(
            tuple(int(p) for p in pack.meta.get('version', '0.0.0').split('.')),
            (1, 5, 0),
        )
        self.assertGreaterEqual(len(pack.terms), 500)
        self.assertGreaterEqual(len(pack.entries), 740)
        self.assertGreaterEqual(len(pack.terms) + len(pack.entries), 2150)

        # 游戏内「因子詳細」界面术语、因子名与动态数值效果直替
        self.assertEqual(pack.match('因子詳細'), '因子详情')
        self.assertEqual(pack.match('天性'), '天性')
        self.assertEqual(pack.match('質素・卓越'), '节俭·卓越')
        self.assertEqual(pack.match('友好・普通'), '友好·普通')
        self.assertEqual(pack.match('強壮・普通'), '健壮·普通')
        self.assertEqual(pack.match('慎重・普通'), '谨慎·普通')
        self.assertEqual(
            pack.match('キボスキルを発動した後、自身のエネルギーをエネルギー上限の1.2%回復する。'),
            '施放奇波技能后，自身恢复能量上限1.2%的能量。',
        )
        self.assertEqual(
            pack.match('自身の回復効果が10%上昇する。'),
            '自身造成的治疗效果提高10%。',
        )
        self.assertEqual(
            pack.match('自身の攻撃力が75上昇し、HPが200増加する。'),
            '自身攻击力提高75点，生命值提高200点。',
        )
        self.assertEqual(
            pack.match('自身の被ダメージが4.2%減少する。'),
            '自身受到的伤害降低4.2%。',
        )

        # 1~2 星负面、5 星先天与 6 星彩虹因子（含奇波对决限制与多占位符）
        self.assertEqual(pack.match('精神衰弱'), '心理阴影')
        self.assertEqual(pack.match('無鉄砲'), '鲁莽')
        self.assertEqual(pack.match('戦闘開始後、防御力が45低下する（効果時間：15秒）。'), '战斗开始后，防御力降低45点，持续15秒。')
        self.assertEqual(pack.match('防御力が45低下する。'), '防御力降低45点。')
        self.assertEqual(pack.match('超伝導体'), '超导体')
        self.assertEqual(pack.match('剛力無双'), '无坚不摧')
        self.assertEqual(
            pack.match('自身のHPが50%未満の時、回復効果が40%上昇する。'),
            '自身生命值低于50%时，造成的治疗效果提高40%。',
        )
        self.assertEqual(pack.match('迅速果断'), '干脆利落')
        self.assertEqual(
            pack.match('自身のスキルのクールタイム効率が10%、エネルギー回復効率が11%上昇する。エネルギー回復効率上昇の効果はキボファイトでは適用されない。'),
            '自身技能冷却效率提高10%，能量恢复效率提高11%。能量恢复效率提高的效果在奇波对决中不生效。',
        )
        self.assertEqual(
            pack.match('自身がキボ特殊スキルまたはキボスキルを発動した時、30%の確率で自身のEX強度が55%上昇し、会心ダメージが55%増加する（効果時間：10秒）。'),
            '自身施放奇波特技或奇波技能时，有30%概率使自身超限强度提高55%，暴击伤害提高55%，持续10秒。',
        )
        self.assertEqual(pack.match('自身の会心ダメージが30%増加する。'), '自身造成的暴击伤害提高30%。')
        self.assertEqual(pack.match('自身の防御貫通が21%上昇する。'), '自身防御穿透提高21%。')

        # 因子之果（含正式版差异命名）与家园设施/天赋
        self.assertEqual(pack.match('勤勉の実'), '实干之果')
        self.assertEqual(pack.match('洞察の実'), '洞察之果')
        self.assertEqual(pack.match('慎重の実'), '谨慎之果')
        self.assertEqual(pack.match('精錬所'), '熔炼铺')
        self.assertEqual(pack.match('採鉱場'), '采矿场')
        self.assertEqual(pack.match('畑仕事パイオニア'), '农耕先锋')
        self.assertEqual(pack.match('小食の頼れる味方'), '节食能手')
        self.assertEqual(pack.match('闇元素の達人'), '暗元素达人')
        self.assertEqual(pack.match('孵化促進'), '孵化促进')
        self.assertEqual(
            pack.match('果樹園に派遣時、伐採成功時に10%の確率で産出量2倍。'),
            '派遣至林果园时，伐木成功时有10%概率产出量变为2倍。',
        )
        self.assertEqual(
            pack.match('元素祭壇の光元素産出量が20%の確率で2倍になる。'),
            '元素祭坛的光元素产出量有20%概率变为2倍。',
        )
        self.assertEqual(
            pack.match('溶鉱炉、精錬所に派遣時、加工完了後に10%の確率で基本素材を1つ返還。'),
            '派遣至熔炉、熔炼铺时，加工完成后有10%概率返还1个基础材料。',
        )
        self.assertEqual(pack.match('すべてのキボのタマゴの孵化時間-600秒。'), '所有奇波之蛋的孵化时间-600秒。')

    def test_azur_promilia_equipment_set_anima_role_and_truncated_descriptions(self):
        pack_manager.reload()
        pack = pack_manager.get_pack('azur_promilia')
        self.assertIsNotNone(pack)
        self.assertGreaterEqual(
            tuple(int(p) for p in pack.meta.get('version', '0.0.0').split('.')),
            (1, 5, 1),
        )
        self.assertGreaterEqual(len(pack.terms), 500)
        self.assertGreaterEqual(len(pack.entries), 745)
        self.assertGreaterEqual(len(pack.terms) + len(pack.entries), 2200)

        # 实机套装效果前缀剥离、多行合并与 2 件套完整句式直替
        self.assertEqual(pack.match('旅路の錬磨'), '行旅磨锋')
        self.assertEqual(pack.match('• 2点セット：攻撃力が10%上昇す\nる。'), '2件套：攻击力提高10%。')
        self.assertEqual(
            pack.match('• 4点セット：装着者が星響スキルを\n発動した後、チーム全体の与える全\n属性ダメージが25%増加する（効果\n時間：30秒）。'),
            '4件套：携带者施放星鸣技后，使全队造成的全属性伤害提高25%，持续30秒。',
        )
        self.assertEqual(
            pack.match('旅路の錬磨\n• 2点セット：攻撃力が10%上昇す\nる。\n• 4点セット：装着者が星響スキルを\n発動した後、チーム全体の与える全\n属性ダメージが25%増加する（効果\n時間：30秒）。'),
            '行旅磨锋\n2件套：攻击力提高10%。\n4件套：携带者施放星鸣技后，使全队造成的全属性伤害提高25%，持续30秒。',
        )
        self.assertEqual(pack.match('2点セット：会心率が8%上昇する。'), '2件套：暴击率提高8%。')
        self.assertEqual(pack.match('2点セット：回復効果が24%上昇する。'), '2件套：造成的治疗效果提高24%。')

        # 灵子职业限定横幅（全角/半角方括号与换行）
        self.assertEqual(pack.match('以下の効果は［支援］に適用されま\nす。'), '以下效果适用于［赋予］。')
        self.assertEqual(pack.match('以下の効果は[支援]に適用されます。'), '以下效果适用于［赋予］。')
        self.assertEqual(pack.match('以下の効果は［猛攻］に適用されます。'), '以下效果适用于［猛攻］。')
        self.assertEqual(pack.match('以下の効果は［爆発］に適用されます。'), '以下效果适用于［爆发］。')
        self.assertEqual(pack.match('以下の効果は［破壊］に適用されます。'), '以下效果适用于［破坏］。')
        self.assertEqual(pack.match('以下の効果は［増幅］に適用されます。'), '以下效果适用于［增幅］。')

        # 滚动视口截断长文本前缀补全并展示后文
        self.assertEqual(
            pack.match('木の刻印または風の刻印を獲得した後6秒以内に装着者がチャージ攻撃を行った場合、チーム全体の攻撃力が18%上昇する（効果'),
            '携带者获得木或风印记后6秒内，施放重击时，使全队攻击力提高18%，持续…秒。',
        )
        self.assertEqual(
            pack.match('木の刻印または風の刻印を獲得した後6秒以内に装着者がチャージ攻撃を行った場合、チーム全体の攻撃力が18%ト昇する'),
            '携带者获得木或风印记后6秒内，施放重击时，使全队攻击力提高18%，持续…秒。',
        )
        self.assertEqual(
            pack.match('この谷の風景はガーデナーの故郷とはまるで違'),
            '这座山谷的风景与守护者的故乡截然不同。然而，只要坚守那抹绿意——一定能与这片土地共迎新生。她如此相信着。',
        )
        self.assertEqual(
            pack.match('• 4点セット：装着者が星響スキルを発動した後、チーム全体の与える全属性ダメージが25%増加す'),
            '4件套：携带者施放星鸣技后，使全队造成的全属性伤害提高25%，持续…秒。',
        )

        # 防误配负面用例与全角百分号/腰斩乱码兜底
        self.assertEqual(pack.match('2点セット：攻撃力が10％上昇す'), '2件套：攻击力提高10%。')
        self.assertEqual(
            pack.match('装着者が氷属性ダメーヅを与えた後、チーム全体のEX強度が6％上昇する(効果時間：12秒)'),
            '携带者造成冰属性伤害后，使全队超限强度提高6%，持续12秒。',
        )
        self.assertEqual(
            pack.match('木の刻印または風の刻印を獲得した後6秒以内に装着者がチャ-ジ攻撃を行った場合、手一/い全イ木のサ1がIRト昱オる(物里'),
            '携带者获得木或风印记后6秒内，施放重击时，使全队攻击力提高…%，持续…秒。',
        )
        self.assertEqual(
            pack.match('木の刻印または風の刻印を獲得した後6秒ソ内に装着者がチヤ一シ攻撃を行つた場合、千一ム全休のや戦ナが18ツ卜豆する(か里'),
            '携带者获得木或风印记后6秒内，施放重击时，使全队攻击力提高…%，持续…秒。',
        )
        self.assertIsNone(pack.match('自身のHPが50%未満の時、'))
        self.assertIsNone(pack.match('装着者が通常攻撃またはチャージ攻撃を行った'))
        self.assertIsNone(pack.match('木の刻印または'))
        self.assertIsNone(pack.match('この谷の風景はガーデナーの故郷とはまるで違', allow_fuzzy=False))

    def test_azur_promilia_food_effects_and_pruned_ai_terms(self):
        pack_manager.reload()
        pack = pack_manager.get_pack('azur_promilia')
        self.assertIsNotNone(pack)
        ver = tuple(int(x) for x in str(pack.meta.get('version', '0')).split('.') if x.isdigit())
        self.assertGreaterEqual(ver, (1, 6, 2))
        self.assertGreaterEqual(len(pack.terms), 450)
        self.assertLessEqual(len(pack.terms), 550)
        self.assertGreaterEqual(len(pack.entries), 1770)

        # AI 提示词仅保留核心角色/奇波/游戏设定，不注入食物/技能/装备/灵子/因子/家园天赋/因子之果/食材素材工艺品名
        for keep_term in ('アビィ', 'フィフィ', 'EXダメージ', 'フレンド'):
            self.assertIn(keep_term, pack.terms)
            self.assertTrue(pack.match(keep_term))

        for entry_only_name, expected_cn in [
            ('上質なコーンクラッカー', '优质玉米煎饼'),
            ('コーンクラッカー', '玉米煎饼'),
            ('疾風の矢', '疾风之箭'),
            ('見習いハンターの短刀', '见习猎人短刀'),
            ('新生', '新生'),
            ('質素・卓越', '节俭·卓越'),
            ('畑仕事パイオニア', '农耕先锋'),
            ('金麦', '金麦'),
            ('機敏の実', '机敏之果'),
            ('勤勉の実', '实干之果'),
            ('獣霊の角', '兽灵之角'),
            ('彫刻の宝石箱', '雕花首饰盒'),
            ('織物工房', '纺织铺'),
            ('塩', '盐'),
        ]:
            self.assertNotIn(entry_only_name, pack.terms)
            self.assertEqual(pack.match(entry_only_name), expected_cn)

        # 烹饪界面 UI 与食物效果动态数值模板直替
        self.assertEqual(pack.match('リストに追加'), '加入列表')
        self.assertEqual(pack.match('作成'), '制作')
        self.assertEqual(pack.match('所持数：0'), '持有数量：0')
        self.assertEqual(pack.match('販売価格：110'), '出售价格：110')
        self.assertEqual(pack.match('ランクアップ確率：無'), '升阶概率：无')
        self.assertEqual(pack.match('低品質食材を優先'), '优先使用低品质食材')

        self.assertEqual(pack.match('キボの満腹度+30'), '奇波饱食度+30')
        self.assertEqual(
            pack.match('チーム全体の防御力30上昇（効果時間：325秒）'),
            '全队防御力提高30点，持续325秒',
        )
        self.assertEqual(
            pack.match('チーム全体の攻撃力90上昇（効果時間：350秒）'),
            '全队攻击力提高90点，持续350秒',
        )
        self.assertEqual(
            pack.match('チーム全体の回復効果8%上昇（効果時間：375秒）'),
            '全队治疗效果提高8%，持续375秒',
        )
        self.assertEqual(
            pack.match('チーム全体の会心率6%上昇（効果時間：400秒）'),
            '全队暴击率提高6%，持续400秒',
        )
        self.assertEqual(
            pack.match('チーム全体のEX強度100上昇（効果時間：325秒）'),
            '全队超限强度提高100点，持续325秒',
        )
        self.assertEqual(
            pack.match('チーム全体のブレイク値340上昇（効果時間：350秒）'),
            '全队破韧值提高340点，持续350秒',
        )
        self.assertEqual(
            pack.match('チーム全体の火属性ダメージ10%上昇（効果時間：300秒）'),
            '全队火属性伤害提高10%，持续300秒',
        )
        self.assertEqual(
            pack.match('野生のキボのHPが1%未満にならない（効果時間：35秒）'),
            '野生奇波生命值不会低于1%，持续35秒',
        )
        self.assertEqual(
            pack.match('スターリンク成功率が少し上昇（効果時間：60秒）'),
            '星结成功率小幅提升，持续60秒',
        )
        self.assertEqual(
            pack.match('ほどほどの厚みがあるコーンクラッカーで、ふんわりとした食感。'),
            '有一定厚度的玉米煎饼，质地松软。',
        )
        self.assertEqual(pack.match('友愛団子'), '友爱团子')
        self.assertEqual(pack.match('逸品の幸運の蒸しパン'), '完美幸运甜糕')

    def test_azur_promilia_equipment_detail_screen_and_enhance_suffix(self):
        """装备详情页（武器强化等级/稀有度/属性/词条/无套装提示）应全量本地直替且竖排短词条不误合"""
        from foxo.worker import _merge_lines_into_paragraphs

        pack_manager.reload()
        pack = pack_manager.get_pack('azur_promilia')
        self.assertIsNotNone(pack)

        # 武器强化等级 +N / 全角 ＋N
        self.assertEqual(pack.match('雲嘯風吟+10'), '云啸风吟+10')
        self.assertEqual(pack.match('雲嘯風吟+ 10'), '云啸风吟+10')
        self.assertEqual(pack.match('雲嘯風吟＋15'), '云啸风吟+15')

        # 稀有度标签
        self.assertEqual(pack.match('レア'), '稀有')
        self.assertEqual(pack.match('エピック'), '史诗')
        self.assertEqual(pack.match('レジェンド'), '传奇')

        # 主/副属性、OCR 容错与数值/等级后缀拼接
        self.assertEqual(pack.match('風属性ダメージ増幅'), '风属性伤害增幅')
        self.assertEqual(pack.match('風属性ダメーヅ増幅'), '风属性伤害增幅')
        self.assertEqual(pack.match('風属性ダメージ増幅 +24.3%'), '风属性伤害增幅+24.3%')
        self.assertEqual(pack.match('攻撃'), '攻击')
        self.assertEqual(pack.match('攻撃+20.2%'), '攻击+20.2%')
        self.assertEqual(pack.match('EX強度'), '超限强度')
        self.assertEqual(pack.match('EX強度 Lv.2'), '超限强度 Lv.2')

        # 装备词条与概述描述
        for src, dst in (
            ('累勢', '累势'),
            ('強襲', '强袭'),
            ('貫撃', '贯击'),
            ('猛撃', '猛击'),
            ('剛貫', '刚贯'),
            ('堅守', '坚守'),
            ('生息', '生息'),
            ('星移・EX', '星移·超限'),
            ('星移・勁貫', '星移·劲贯'),
            ('攻撃力が上昇し、ダメージを与えた時にダメージ増幅が上昇する。', '攻击力提高，造成伤害时伤害增幅提高。'),
            ('スキルと星極スキルのダメージ増幅率。', '星鸣技和星决技的伤害增幅率。'),
            ('通常攻撃とチャージ攻撃のダメージ増幅率。', '普攻和重击的伤害增幅率。'),
        ):
            self.assertEqual(pack.match(src), dst)

        # 无套装提示（含 OCR 浊点误识か）
        self.assertEqual(pack.match('この装備にはセット効果がありません'), '该装备没有套装效果')
        self.assertEqual(pack.match('この装備にはセット効果かありません'), '该装备没有套装效果')

        # 竖排短词条保持独立，不破坏下方折行段落合并
        lines = [
            ([[132, 264], [183, 264], [183, 289], [132, 289]], '累勢'),
            ([[136, 308], [183, 308], [183, 331], [136, 331]], '強襲'),
            ([[132, 351], [183, 351], [183, 376], [132, 376]], '貫撃'),
            ([[48, 403], [372, 403], [372, 425], [48, 425]], 'この装備にはセット効果があり'),
            ([[46, 432], [118, 432], [118, 457], [46, 457]], 'ません'),
        ]
        merged = _merge_lines_into_paragraphs(lines)
        self.assertEqual(
            [m[1] for m in merged],
            ['累勢', '強襲', '貫撃', 'この装備にはセット効果がありません'],
        )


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


class TestTemplateReorderAndPruning(unittest.TestCase):
    def test_build_dst_template_reordered_numbers(self):
        pack = GamePack(
            'reorder_demo',
            {
                'meta': {'id': 'reorder_demo', 'name': 'Reorder Demo'},
                'terms': {},
                'entries': [
                    {
                        'category': 'skill',
                        'src': '5秒間、攻撃力120%アップ。',
                        'dst': '攻击力提升120%，持续5秒。',
                    }
                ],
            },
        )
        self.assertEqual(pack.match('8秒間、攻撃力150%アップ。'), '攻击力提升150%，持续8秒。')

    def test_fuzzy_negative_cache_skips_repeat_scan_and_resets_on_rebuild(self):
        from unittest.mock import patch

        pack = GamePack(
            'neg_cache_demo',
            {
                'meta': {'id': 'neg_cache_demo', 'name': 'Neg Cache Demo'},
                'terms': {},
                'entries': [
                    {
                        'category': 'skill',
                        'src': '装備者の攻撃力が20%上昇し、スキル発動時に追加効果を発動する。',
                        'dst': '装备者攻击力提升20%，并在释放技能时触发额外效果。',
                    }
                ],
            },
        )
        unmatched = 'このクエストは指定された条件を達成するまで進行できない長い未収録文章です。'
        with patch.object(pack, '_match_fuzzy_and_prefix', wraps=pack._match_fuzzy_and_prefix) as mock_scan:
            self.assertIsNone(pack.match_entry(unmatched))
            self.assertIsNone(pack.match_entry(unmatched))
            self.assertEqual(mock_scan.call_count, 1)

            # 重建索引必须清空负缓存
            pack._build_index()
            self.assertIsNone(pack.match_entry(unmatched))
            self.assertEqual(mock_scan.call_count, 2)

    def test_rapidfuzz_and_difflib_fallback_parity(self):
        import foxo.game_pack as gp_mod

        pack = GamePack(
            'rf_parity_demo',
            {
                'meta': {'id': 'rf_parity_demo', 'name': 'RF Parity Demo'},
                'terms': {},
                'entries': [
                    {
                        'category': 'skill',
                        'src': '装備者の攻撃力が20%上昇し、スキル発動時に追加効果を発動する。',
                        'dst': '装备者攻击力提升20%，并在释放技能时触发额外效果。',
                    },
                    {
                        'category': 'skill',
                        'src': '戦闘開始時、味方全体の会心率が15%上昇して10秒間持続する。',
                        'dst': '战斗开始时，我方全体暴击率提升15%，持续10秒。',
                    },
                ],
            },
        )
        fuzzy_q = '装備者の攻撃力が35%上昇し、スキル発動時に追加効果を発動する'
        prefix_q = '戦闘開始時、味方全体の会心率が22%上昇して'

        orig_flag = gp_mod._HAS_RAPIDFUZZ
        try:
            self.assertTrue(orig_flag)
            pack._build_index()
            rf_fuzzy = pack.match(fuzzy_q)
            rf_prefix = pack.match(prefix_q)
            self.assertEqual(rf_fuzzy, '装备者攻击力提升35%，并在释放技能时触发额外效果。')
            self.assertEqual(rf_prefix, '战斗开始时，我方全体暴击率提升22%，持续…秒。')

            gp_mod._HAS_RAPIDFUZZ = False
            pack._build_index()
            self.assertEqual(pack.match(fuzzy_q), rf_fuzzy)
            self.assertEqual(pack.match(prefix_q), rf_prefix)
        finally:
            gp_mod._HAS_RAPIDFUZZ = orig_flag

    def test_leading_icon_noise_stripping_exact_only_and_prefix_guard(self):
        """行首 UI 图标误识单字仅在剥离后精确命中词库/词典时生效，且保护合法修饰前缀"""
        from foxo.game_pack import strip_leading_icon_noise_candidate
        from foxo.translation import lookup_glossary_exact, lookup_glossary_fast

        pack_manager.reload()
        pack = pack_manager.get_pack('azur_promilia')
        self.assertIsNotNone(pack)

        # 游戏词库包中「頑強・普通」被图标误识为「参頑強・普通」时应 0ms 精确直替
        self.assertEqual(pack.match('参頑強・普通'), '顽强·普通')
        self.assertEqual(lookup_glossary_exact('参頑強・普通'), '顽强·普通')

        # 通用词典中「イベント -> 活动」被误识为「省イベント」「コイベント」「当イベント」「本イベント」时应 0ms 直替
        self.assertEqual(lookup_glossary_exact('省イベント'), '活动')
        self.assertEqual(lookup_glossary_fast('コイベント'), '活动')
        self.assertEqual(lookup_glossary_exact('当イベント'), '活动')
        self.assertEqual(lookup_glossary_fast('本イベント'), '活动')
        # 2字短词如「本編」「本部」不会因剥离误配
        self.assertIsNone(strip_leading_icon_noise_candidate('本部'))

        # 合法前缀保护：不能把「新」「総」「大」「未」误当图标剥离
        for protected in ('新イベント', '総攻撃力', '大回復', '未所持', '前攻撃'):
            self.assertIsNone(strip_leading_icon_noise_candidate(protected))
            self.assertIsNone(lookup_glossary_fast(protected))

        # 过短文本与未命中模糊句不触发图标剥离
        self.assertIsNone(strip_leading_icon_noise_candidate('省イベ'))
        self.assertIsNone(pack.match('省頑強・普'))

    def test_azur_promilia_placeholder_sets_strictly_match(self):
        import re
        pack_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            'data', 'packs', 'azur_promilia.json',
        )
        with open(pack_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        ph_re = re.compile(r'\{\d+\}')
        mismatches = []
        for idx, entry in enumerate(data.get('entries', [])):
            src_ph = set(ph_re.findall(str(entry.get('src', ''))))
            dst_ph = set(ph_re.findall(str(entry.get('dst', ''))))
            if src_ph != dst_ph:
                mismatches.append((idx, entry.get('title'), src_ph, dst_ph))
        self.assertEqual(mismatches, [])

    def test_game_pack_manager_reload_atomic_under_concurrency(self):
        import threading

        with tempfile.TemporaryDirectory() as tmpdir:
            pack_path = os.path.join(tmpdir, 'demo.json')
            with open(pack_path, 'w', encoding='utf-8') as f:
                json.dump({
                    'meta': {'id': 'demo', 'name': 'Demo', 'version': '1.0.0'},
                    'terms': {'HP': '生命值'},
                    'entries': [],
                }, f, ensure_ascii=False)
            mgr = GamePackManager(packs_dir=tmpdir)
            errors = []
            stop_evt = threading.Event()

            def _reader():
                while not stop_evt.is_set():
                    try:
                        p = mgr.get_pack('demo')
                        packs = mgr.list_packs()
                        if p is None or not any(x[0] == 'demo' for x in packs):
                            errors.append('pack_missing_during_reload')
                            return
                    except Exception as e:
                        errors.append(repr(e))
                        return

            readers = [threading.Thread(target=_reader) for _ in range(3)]
            for t in readers:
                t.start()
            try:
                for _ in range(25):
                    mgr.reload()
            finally:
                stop_evt.set()
                for t in readers:
                    t.join(timeout=5)
            self.assertEqual(errors, [])


if __name__ == '__main__':
    unittest.main()
