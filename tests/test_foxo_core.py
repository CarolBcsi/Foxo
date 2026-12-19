"""Foxo 核心功能测试：日文过滤、段落合并、局部脏矩形增量更新、原位底色采样、WinRT OCR"""

import unittest
import numpy as np

from foxo.worker import _should_translate, _merge_lines_into_paragraphs, _texts_hash
from foxo.color_sampler import sample_box_style
from foxo.dxgi_capture import compute_dirty_rects, merge_nearby_rects, pad_rects

_ORIG_MODULE_TRANSLATION_MODE = None


def setUpModule():
    global _ORIG_MODULE_TRANSLATION_MODE
    from foxo.config import config
    _ORIG_MODULE_TRANSLATION_MODE = config.get('translation_mode', 'online')
    config['translation_mode'] = 'online'


def tearDownModule():
    from foxo.config import config
    if _ORIG_MODULE_TRANSLATION_MODE is not None:
        config['translation_mode'] = _ORIG_MODULE_TRANSLATION_MODE


class TestJapaneseFilteringAndMerge(unittest.TestCase):
    def test_japanese_kanji_ui_not_dropped(self):
        """纯汉字与多汉字日文游戏 UI 必须保留翻译，不得误杀"""
        for text in ['攻撃力', '装備編成', '探索任務', '最大HP増加', '魔法攻撃を強化する', 'バッグ']:
            self.assertTrue(
                _should_translate(text, 'ja', 'zh-CN'),
                f'Expected Japanese text to be translated: {text}',
            )

    def test_meaningless_numbers_filtered(self):
        for text in ['1200/3000', '+15%', 'Lv.50', '99:59', '---']:
            self.assertFalse(
                _should_translate(text, 'ja', 'zh-CN'),
                f'Expected numeric/noise text to be skipped: {text}',
            )

    def test_japanese_multiline_paragraph_merge(self):
        """日文汉字+假名多行说明应正确合并为同一段落且不插入英文空格"""
        lines = [
            ([[100, 100], [360, 100], [360, 124], [100, 124]], '魔法攻撃力が大幅に上昇し'),
            ([[100, 130], [340, 130], [340, 154], [100, 154]], 'スキル冷却時間を短縮する'),
        ]
        merged = _merge_lines_into_paragraphs(lines)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0][1], '魔法攻撃力が大幅に上昇しスキル冷却時間を短縮する')

    def test_english_footer_and_simplified_chinese_filtered(self):
        """日译中时应跳过纯英文/版权声明与简体中文，同时保留所有真实日文文本"""
        for skip_text in [
            '© Manjuu Co., Ltd. © Yostar, Inc. All Rights Reserved.',
            '回 Manjuu Co., Ltd. All Rights Reserved.',
            'AZUR PROMILIA',
            '60FPS',
            '设置',
            '点击开始游戏',
            '正在加载中',
            '画面质量',
            '我的好友',
        ]:
            self.assertFalse(
                _should_translate(skip_text, 'ja', 'zh-CN'),
                f'Expected English/Chinese text to be skipped: {skip_text}',
            )

        for keep_text in ['攻撃力', '装備編成', '探索任務', '最大HP増加', 'カスタム', 'オリジナル画質', '最高']:
            self.assertTrue(
                _should_translate(keep_text, 'ja', 'zh-CN'),
                f'Expected Japanese text to be kept: {keep_text}',
            )

    def test_redundant_identical_translation_detected(self):
        from foxo.worker import _is_redundant_identical_translation
        self.assertTrue(_is_redundant_identical_translation('最高', '最高', 'ja', 'zh-CN'))
        self.assertFalse(_is_redundant_identical_translation('攻撃力', '攻击力', 'ja', 'zh-CN'))
        self.assertFalse(_is_redundant_identical_translation('スキル', 'スキル', 'ja', 'zh-CN'))

    def test_short_tail_continuation_merge_and_list_isolation(self):
        """短尾续行应合并至完整段落，同时保持新圆点项、短词菜单与左右双栏隔离"""
        # 1. 「間：12秒)。」短尾行不能被 _x_overlap_ratio 拆断
        lines_12s = [
            ([[31, 19], [391, 19], [391, 42], [31, 42]], '装着者が氷属性ダメージを与えた後、チー'),
            ([[32, 45], [371, 45], [371, 65], [32, 65]], 'ム全体のEX強度が6％上昇する(効果時'),
            ([[31, 69], [119, 69], [119, 90], [31, 90]], '間：12秒)。'),
        ]
        merged_12s = _merge_lines_into_paragraphs(lines_12s)
        self.assertEqual(len(merged_12s), 1)
        self.assertEqual(
            merged_12s[0][1],
            '装着者が氷属性ダメージを与えた後、チーム全体のEX強度が6％上昇する(効果時間：12秒)。',
        )

        # 2. 套装圆点列表：悬挂缩进短尾「る。」与「時間：30秒)。」各自併入所属项，新圆点行不被吸入
        lines_set = [
            ([[18, 15], [134, 15], [134, 37], [18, 37]], '旅路の錬磨'),
            ([[21, 52], [347, 52], [347, 72], [21, 72]], '・2点セット：攻撃力が10%上昇す'),
            ([[42, 85], [70, 85], [70, 103], [42, 103]], 'る。'),
            ([[21, 118], [365, 118], [365, 138], [21, 138]], '・4点セット：装着者が星響スキルを'),
            ([[41, 150], [373, 150], [373, 170], [41, 170]], '発動した後、チーム全体の与える全'),
            ([[41, 182], [377, 182], [377, 202], [41, 202]], '属性ダメージが25%増加する（効果'),
            ([[41, 214], [179, 214], [179, 234], [41, 234]], '時間：30秒）。'),
        ]
        merged_set = _merge_lines_into_paragraphs(lines_set)
        self.assertEqual(len(merged_set), 3)
        self.assertEqual(merged_set[0][1], '旅路の錬磨')
        self.assertEqual(merged_set[1][1], '・2点セット：攻撃力が10%上昇する。')
        self.assertEqual(
            merged_set[2][1],
            '・4点セット：装着者が星響スキルを発動した後、チーム全体の与える全属性ダメージが25%増加する（効果時間：30秒）。',
        )

        # 3. 灵子限制横幅单字尾巴「す。」合并
        lines_banner = [
            ([[83, 52], [388, 52], [388, 71], [83, 71]], '以下の効果は[支援]に適用されま'),
            ([[85, 73], [108, 73], [108, 91], [85, 91]], 'す。'),
        ]
        merged_banner = _merge_lines_into_paragraphs(lines_banner)
        self.assertEqual(len(merged_banner), 1)
        self.assertEqual(merged_banner[0][1], '以下の効果は[支援]に適用されます。')

        # 4. 竖排短属性菜单（主项 < 8 字且次项过窄 < 0.45 重叠）与左右双栏不得误合
        lines_menu_and_cols = [
            ([[20, 100], [120, 100], [120, 120], [20, 120]], '物理防御力'),
            ([[20, 126], [56, 126], [56, 146], [20, 146]], 'HP'),
            ([[260, 100], [420, 100], [420, 120], [260, 120]], '最大HP増加'),
        ]
        merged_menu = _merge_lines_into_paragraphs(lines_menu_and_cols)
        self.assertEqual(len(merged_menu), 3)

    def test_winrt_join_ocr_words_preserves_compact_numbers_and_percent(self):
        """WinRT 词元拼接不得在紧凑数字与百分号/小数点间插入空格，但保留英文与远距数字空格"""
        from types import SimpleNamespace
        from foxo.ocr_winrt import _join_ocr_words

        def w(text, x, width, height=20):
            return SimpleNamespace(text=text, bounding_rect=SimpleNamespace(x=x, y=0, width=width, height=height))

        self.assertEqual(_join_ocr_words([w('攻撃力が', 0, 60), w('1', 62, 8), w('0', 71, 8), w('%', 80, 12), w('上昇する', 94, 60)]), '攻撃力が10%上昇する')
        self.assertEqual(_join_ocr_words([w('Lv.', 10, 22), w('1', 33, 8)]), 'Lv.1')
        self.assertEqual(_join_ocr_words([w('100', 10, 26), w('200', 60, 26)]), '100 200')
        self.assertEqual(_join_ocr_words([w('60', 10, 18), w('FPS', 32, 30)]), '60 FPS')

    def test_standalone_kv_and_stat_delta_lines_not_merged(self):
        """独立属性键值对与增益短行不得并入料理名或下一条效果描述，同时不破坏原有短尾续行"""
        lines = [
            ([[49, 44], [242, 44], [242, 61], [49, 61]], '上質なコーンクラッカー'),
            ([[49, 79], [145, 79], [145, 98], [49, 98]], '所持数：0'),
            ([[49, 107], [212, 107], [212, 128], [49, 128]], '販売価格：110'),
            ([[59, 413], [279, 413], [279, 435], [59, 435]], 'キボの満腹度+30'),
            ([[94, 459], [423, 459], [423, 482], [94, 482]], 'チーム全体の防御力30上昇（効'),
            ([[93, 487], [261, 487], [261, 510], [93, 510]], '果時間：325秒）'),
        ]
        merged = _merge_lines_into_paragraphs(lines)
        texts = [m[1] for m in merged]
        self.assertEqual(
            texts,
            [
                '上質なコーンクラッカー',
                '所持数：0',
                '販売価格：110',
                'キボの満腹度+30',
                'チーム全体の防御力30上昇（効果時間：325秒）',
            ],
        )


class TestBackpackIncrementalLogic(unittest.TestCase):
    def test_partial_detail_change_triggers_update(self):
        """背包 20 个固定字不变 + 1 个物品详情变化时，哈希必须改变（不能被跳过）"""
        fixed = [([[20, i * 30], [120, i * 30], [120, i * 30 + 20], [20, i * 30 + 20]], f'項目{i}') for i in range(20)]
        detail_a = [([[500, 200], [780, 200], [780, 280], [500, 280]], '古い剣：攻撃力+10')]
        detail_b = [([[500, 200], [780, 200], [780, 280], [500, 280]], '炎の剣：攻撃力+50')]
        h_a = _texts_hash(fixed + detail_a)
        h_b = _texts_hash(fixed + detail_b)
        self.assertNotEqual(h_a, h_b)

    def test_dirty_rect_isolates_changed_panel(self):
        """两帧仅右侧物品详情区像素变化时，脏矩形应精准锁定右侧区域"""
        f1 = np.full((720, 1280, 3), 40, dtype=np.uint8)
        f2 = f1.copy()
        # 仅改变右侧详情区 (800..1150, 200..400)
        f2[200:400, 800:1150] = 200
        rects = compute_dirty_rects(f1, f2, block_size=32, threshold=8)
        self.assertTrue(len(rects) >= 1)
        merged = merge_nearby_rects(rects, gap=80)
        padded = pad_rects(merged, pad=24, img_w=1280, img_h=720)
        self.assertEqual(len(padded), 1)
        rx, ry, rw, rh = padded[0]
        # 左侧固定栏 (x < 400) 不在脏区内
        self.assertGreater(rx, 700)
        self.assertLess(rw, 500)

    def test_compute_dirty_rects_simd_edge_cases(self):
        """SIMD 脏矩形检测在静止帧、极小帧与局部变化时行为准确"""
        same = np.full((360, 640, 3), 50, dtype=np.uint8)
        self.assertEqual(compute_dirty_rects(same, same.copy(), block_size=32, threshold=8), [])

        tiny = np.full((16, 16, 3), 50, dtype=np.uint8)
        tiny2 = np.full((16, 16, 3), 200, dtype=np.uint8)
        self.assertEqual(compute_dirty_rects(tiny, tiny2, block_size=32, threshold=8), [])

        changed = same.copy()
        changed[64:128, 128:256] = 220
        rects = compute_dirty_rects(same, changed, block_size=32, threshold=8)
        self.assertEqual(len(rects), 1)
        rx, ry, rw, rh = rects[0]
        self.assertEqual((rx, ry, rw, rh), (128, 64, 128, 64))


class TestAdaptiveColorSampler(unittest.TestCase):
    def test_light_button_picks_dark_text(self):
        img = np.full((200, 300, 3), [240, 236, 228], dtype=np.uint8)
        box = [[60, 80], [200, 80], [200, 110], [60, 110]]
        style = sample_box_style(img, box)
        self.assertEqual(style['bg'], (240, 236, 228))
        self.assertEqual(style['fg'], '#1a1f29')

    def test_dark_panel_picks_light_text(self):
        img = np.full((200, 300, 3), [24, 30, 44], dtype=np.uint8)
        box = [[60, 80], [200, 80], [200, 110], [60, 110]]
        style = sample_box_style(img, box)
        self.assertEqual(style['bg'], (24, 30, 44))
        self.assertEqual(style['fg'], '#f8fafc')


class TestWinRTOcrIntegration(unittest.TestCase):
    def test_winrt_ocr_recognizes_japanese_if_available(self):
        from foxo import ocr_winrt
        if not ocr_winrt.is_available() or not ocr_winrt.has_language('ja'):
            self.skipTest('WinRT Japanese OCR not available in this environment')

        from PIL import Image, ImageDraw, ImageFont
        import os

        img = Image.new('RGB', (480, 120), color=(245, 245, 245))
        draw = ImageDraw.Draw(img)
        font_candidates = [
            r'C:\Windows\Fonts\meiryo.ttc',
            r'C:\Windows\Fonts\msgothic.ttc',
            r'C:\Windows\Fonts\YuGothM.ttc',
            r'C:\Windows\Fonts\msyh.ttc',
        ]
        font = None
        for fp in font_candidates:
            if os.path.exists(fp):
                font = ImageFont.truetype(fp, 36)
                break
        if font is None:
            self.skipTest('No CJK system font found for synthetic OCR test')

        draw.text((30, 35), '攻撃力アップ', fill=(20, 20, 20), font=font)
        res = ocr_winrt.recognize(np.array(img), lang='ja')
        self.assertIsNotNone(res)
        combined = ''.join(t for _, t, _ in res)
        self.assertIn('攻撃力', combined)


class TestOverlayDpiCoordinates(unittest.TestCase):
    class _FakeScreen:
        def __init__(self, x, y, w, h, dpr):
            from PySide6.QtCore import QRect
            self._geo = QRect(x, y, w, h)
            self._dpr = dpr

        def geometry(self):
            return self._geo

        def devicePixelRatio(self):
            return self._dpr

    def test_physical_and_qt_rect_roundtrip_high_dpi_and_multimonitor(self):
        """125% 主屏与 200% 负坐标副屏的物理/逻辑坐标双向换算必须无偏移"""
        from foxo.ui.overlay import (
            screen_physical_rect,
            find_screen_for_physical_rect,
            physical_rect_to_qt_rect,
            qt_rect_to_physical_rect,
        )

        primary = self._FakeScreen(0, 0, 1536, 864, 1.25)        # 物理 1920x1080
        secondary = self._FakeScreen(-2256, 318, 1128, 752, 2.0) # 物理 2256x1504
        screens = [primary, secondary]

        self.assertEqual(screen_physical_rect(primary), (0, 0, 1920, 1080))
        self.assertEqual(screen_physical_rect(secondary), (-2256, 318, 2256, 1504))

        # 主屏子区域：物理 (1000, 500, 500, 250) <-> 逻辑 (800, 400, 400, 200)
        s0 = find_screen_for_physical_rect(1000, 500, 500, 250, screens=screens)
        self.assertIs(s0, primary)
        qrect, _, dpr = physical_rect_to_qt_rect(1000, 500, 500, 250, screen=s0)
        self.assertEqual((qrect.x(), qrect.y(), qrect.width(), qrect.height()), (800, 400, 400, 200))
        self.assertAlmostEqual(dpr, 1.25)
        self.assertEqual(
            qt_rect_to_physical_rect(800, 400, 400, 200, screen=primary),
            (1000, 500, 500, 250),
        )

        # 副屏子区域：物理 (-2056, 518, 600, 400) <-> 逻辑 (-2156, 418, 300, 200)
        s1 = find_screen_for_physical_rect(-2056, 518, 600, 400, screens=screens)
        self.assertIs(s1, secondary)
        qrect2, _, dpr2 = physical_rect_to_qt_rect(-2056, 518, 600, 400, screen=s1)
        self.assertEqual((qrect2.x(), qrect2.y(), qrect2.width(), qrect2.height()), (-2156, 418, 300, 200))
        self.assertAlmostEqual(dpr2, 2.0)
        self.assertEqual(
            qt_rect_to_physical_rect(-2156, 418, 300, 200, screen=secondary),
            (-2056, 518, 600, 400),
        )

    def test_overlay_physical_box_maps_to_local_logical_coords(self):
        """高 DPI 下 OCR 物理框应按实际物理/逻辑比例精准映射到覆盖层局部坐标"""
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import TranslationOverlay

        app = QApplication.instance() or QApplication([])
        overlay = TranslationOverlay()
        try:
            # 模拟 125% 全屏：物理 1920x1080 -> 覆盖层逻辑 1536x864
            overlay._phys_rect = (0, 0, 1920, 1080)
            overlay._dpr = 1.25
            overlay.resize(1536, 864)
            box = [[1000, 600], [1200, 600], [1200, 640], [1000, 640]]
            self.assertEqual(overlay._physical_box_to_local_rect(box), (800, 480, 160, 32))

            # 模拟 200% 副屏窗口：物理 (-2056, 518, 600, 400) -> 覆盖层逻辑 300x200
            overlay._phys_rect = (-2056, 518, 600, 400)
            overlay._dpr = 2.0
            overlay.resize(300, 200)
            box2 = [[-1856, 618], [-1656, 618], [-1656, 658], [-1856, 658]]
            self.assertEqual(overlay._physical_box_to_local_rect(box2), (100, 50, 100, 20))
        finally:
            overlay.close()

    def test_dxgi_region_rejects_out_of_bounds_without_silent_shift(self):
        """DXGI 区域截屏遇到负坐标或越界区域时应返回 None 交由 mss 捕获，禁止静默裁剪偏移"""
        from unittest.mock import patch
        from foxo import dxgi_capture

        class _DummyCam:
            width = 1920
            height = 1080

            def grab(self, region=None):
                return region

        with patch.object(dxgi_capture, '_get_camera', return_value=_DummyCam()):
            # 最大化窗口 (-8, -8, 1936, 1096) 与副屏 (-2000, 400, 800, 600) 不得被静默裁到 (0, 0)
            self.assertIsNone(dxgi_capture.capture_region_dxgi(-8, -8, 1936, 1096))
            self.assertIsNone(dxgi_capture.capture_region_dxgi(-2000, 400, 800, 600))
            self.assertIsNone(dxgi_capture.capture_region_dxgi(1500, 100, 600, 400))
            # 合法主屏区域正常走 DXGI
            self.assertEqual(dxgi_capture.capture_region_dxgi(100, 200, 500, 300), (100, 200, 600, 500))


class TestUiLightThemeAndPopup(unittest.TestCase):
    def test_light_theme_and_combo_popup_under_transparent_parent(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QPalette
        from PySide6.QtWidgets import QApplication, QFrame, QVBoxLayout
        from foxo.ui.theme import get_ui_theme, set_ui_theme
        from foxo.ui.widgets import NoWheelComboBox, apply_light_theme

        app = QApplication.instance() or QApplication([])
        app.setStyle('Fusion')
        orig_theme = get_ui_theme()
        set_ui_theme('soft_porcelain', persist=False)
        apply_light_theme(app)

        pal = app.palette()
        self.assertEqual(pal.color(QPalette.ColorRole.Base).name().lower(), '#fffdf9')
        self.assertEqual(pal.color(QPalette.ColorRole.Text).name().lower(), '#1d1d1f')
        self.assertEqual(pal.color(QPalette.ColorRole.WindowText).name().lower(), '#1d1d1f')

        set_ui_theme(orig_theme, persist=False)
        apply_light_theme(app)

        host = QFrame()
        host.setAttribute(Qt.WA_TranslucentBackground, True)
        host.setStyleSheet('QWidget { background: transparent; }')
        lay = QVBoxLayout(host)
        combo = NoWheelComboBox()
        combo.addItems(['无（仅通用日语词典）', '蓝色星原：旅谣'])
        lay.addWidget(combo)

        host.show()
        combo.showPopup()
        app.processEvents()
        try:
            from foxo.ui.motion import AnimatedScrollBar
            from foxo.ui.widgets import _FlatComboItemDelegate
            view = combo.view()
            self.assertEqual(view.horizontalScrollBarPolicy(), Qt.ScrollBarAlwaysOff)
            self.assertIsInstance(view.verticalScrollBar(), AnimatedScrollBar)
            self.assertIsInstance(view.itemDelegate(), _FlatComboItemDelegate)
            container = view.parentWidget()
            img = container.grab().toImage()
            corner = img.pixelColor(0, 0)
            self.assertEqual(corner.alpha(), 0)
            inner_top = img.pixelColor(14, 14)
            inner_right = img.pixelColor(max(14, img.width() - 14), img.height() // 2)
            for px in (inner_top, inner_right):
                self.assertEqual(px.alpha(), 255)
                self.assertGreater(px.red(), 240)
                self.assertGreater(px.green(), 230)
                self.assertGreater(px.blue(), 220)
        finally:
            combo.hidePopup()
            host.close()
            app.processEvents()

        # 多条目下拉应自动注入 combobox-popup: 0 隐藏 scroller 箭头并启用 AnimatedScrollBar
        from PySide6.QtWidgets import QWidget as _QW
        host2 = _QW()
        host2.setAttribute(Qt.WA_DontShowOnScreen, True)
        lay2 = QVBoxLayout(host2)
        combo_long = NoWheelComboBox()
        combo_long.addItems([f'model/item-{i}' for i in range(15)])
        lay2.addWidget(combo_long)
        host2.show()
        app.processEvents()
        combo_long.showPopup()
        app.processEvents()
        try:
            v_long = combo_long.view()
            c_long = v_long.parentWidget()
            self.assertEqual(v_long.verticalScrollBarPolicy(), Qt.ScrollBarAsNeeded)
            self.assertGreater(v_long.verticalScrollBar().maximum(), 0)
            self.assertTrue(v_long.verticalScrollBar().isVisibleTo(v_long))
            vis_scrollers = [
                ch for ch in c_long.children()
                if isinstance(ch, _QW)
                and ch.metaObject().className() == 'QComboBoxPrivateScroller'
                and ch.isVisible()
            ]
            self.assertEqual(vis_scrollers, [])
        finally:
            combo_long.hidePopup()
            host2.close()

    def test_ai_settings_presets_above_api_key_and_editable_model_list(self):
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication
        from foxo.config import config, AI_PRESETS
        from foxo.ui.settings_window import SettingsPanel

        app = QApplication.instance() or QApplication([])
        orig_source = config.get('translation_source')
        orig_ai = dict(config.get('ai') or {})
        panel = None
        try:
            config['translation_source'] = 'ai'
            config['ai'] = {
                'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
                'api_key': '',
                'model': 'qwen-flash',
            }
            with patch('foxo.ui.settings_window.save_config'):
                panel = SettingsPanel(logo_icon=QIcon())
                layout = panel.api_layout
                preset_idx = layout.indexOf(panel._ai_preset_label)
                toggle_idx = layout.indexOf(panel._ai_preset_toggle_btn)
                api_key_idx = layout.indexOf(panel._ai_key_section_label)
                self.assertGreaterEqual(preset_idx, 0)
                self.assertGreater(toggle_idx, preset_idx)
                self.assertGreater(api_key_idx, toggle_idx)

                # 默认收起，折叠栏显示当前匹配预设
                self.assertFalse(panel._ai_presets_expanded)
                self.assertTrue(panel._ai_preset_panel.isHidden())
                self.assertEqual(panel._ai_preset_toggle_btn.title_text(), '百炼 Qwen-Flash')

                # 点击折叠栏展开表格
                panel._ai_preset_toggle_btn.click()
                self.assertTrue(panel._ai_presets_expanded)
                self.assertFalse(panel._ai_preset_panel.isHidden())
                table = panel._ai_preset_table
                self.assertEqual(table.rowCount(), len(AI_PRESETS))
                for pname in ('OpenRouter', 'OpenCode Zen', 'Google Gemini', 'xAI Grok', 'OpenDesign Go'):
                    self.assertIn(pname, panel._ai_preset_rows)

                # 点击预设行一键填充并自动收起
                or_row = panel._ai_preset_rows['OpenRouter']
                table.cellClicked.emit(or_row, 0)
                self.assertEqual(panel._ai_url_edit.text(), 'https://openrouter.ai/api/v1')
                self.assertEqual(panel._ai_model_combo.currentText(), 'openai/gpt-4o-mini')
                self.assertFalse(panel._ai_presets_expanded)
                self.assertEqual(panel._ai_preset_toggle_btn.title_text(), 'OpenRouter')

                # 模型支持手动输入，偏离预设后显示为自定义配置
                self.assertTrue(panel._ai_model_combo.isEditable())
                panel._ai_model_combo.setEditText('custom/my-model')
                self.assertEqual(config['ai']['model'], 'custom/my-model')
                self.assertEqual(panel._ai_preset_toggle_btn.title_text(), '自定义配置')

                # 拉取官方列表后：下拉填充模型且不覆盖用户已输入的自定义模型名，并应用扁平补全样式
                from foxo.ui.motion import AnimatedScrollBar
                from foxo.ui.widgets import _FlatComboItemDelegate
                panel._apply_fetched_models(['anthropic/claude-3.5-haiku', 'openai/gpt-4o-mini'])
                items = [
                    panel._ai_model_combo.itemText(i)
                    for i in range(panel._ai_model_combo.count())
                ]
                self.assertEqual(items, ['anthropic/claude-3.5-haiku', 'openai/gpt-4o-mini'])
                self.assertEqual(panel._ai_model_combo.currentText(), 'custom/my-model')
                comp = panel._ai_model_combo.completer()
                self.assertIsNotNone(comp)
                comp_pop = comp.popup()
                self.assertEqual(comp_pop.horizontalScrollBarPolicy(), Qt.ScrollBarAlwaysOff)
                self.assertIsInstance(comp_pop.verticalScrollBar(), AnimatedScrollBar)
                self.assertIsInstance(comp_pop.itemDelegate(), _FlatComboItemDelegate)
        finally:
            if panel is not None:
                panel.close()
            config['translation_source'] = orig_source
            config['ai'] = orig_ai

    def test_settings_panel_tabs_never_crush_vertically(self):
        """设置页所有分页在 QScrollArea 中不得被纵向压缩或产生按钮叠压"""
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from foxo.config import config
        from foxo.ui.settings_window import SettingsWindow

        app = QApplication.instance() or QApplication([])
        orig_source = config.get('translation_source')
        config['translation_source'] = 'ai'
        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'):
                try:
                    win = SettingsWindow()
                    win.setAttribute(Qt.WA_DontShowOnScreen, True)
                    win.show()
                    win.resize(*win._settings_size)
                    win.settings_panel.setGeometry(win._panel_rect_for_size(win.width(), win.height()))
                    win.settings_panel.show()
                    app.processEvents()

                    for tab in ('provider', 'packs', 'ui', 'perf', 'about'):
                        win.settings_panel._switch_tab(tab)
                        app.processEvents()
                        cf = win.settings_panel._content_frame
                        self.assertGreaterEqual(
                            cf.height(),
                            cf.minimumSizeHint().height(),
                            f'Tab {tab} content frame crushed vertically: {cf.height()} < {cf.minimumSizeHint().height()}',
                        )
                        if tab == 'provider':
                            from foxo.ui.settings_window import _FlatPresetRowDelegate
                            self.assertTrue(win.settings_panel._ai_preset_panel.isHidden())
                            win.settings_panel._set_ai_presets_expanded(True, animate=False)
                            app.processEvents()
                            self.assertFalse(win.settings_panel._ai_preset_panel.isHidden())
                            pt = win.settings_panel._ai_preset_table
                            self.assertGreater(pt.height(), 0)
                            self.assertIsInstance(pt.itemDelegate(), _FlatPresetRowDelegate)
                            self.assertFalse(pt.horizontalHeader().isVisible())
                            self.assertTrue(pt.isColumnHidden(1))
                            self.assertTrue(pt.isColumnHidden(2))
                            self.assertGreaterEqual(
                                cf.height(),
                                cf.minimumSizeHint().height(),
                                f'Expanded provider tab crushed vertically: {cf.height()} < {cf.minimumSizeHint().height()}',
                            )
                            img = pt.grab().toImage()
                            hdr_px = img.pixelColor(img.width() // 2, 12)
                            body_px = img.pixelColor(img.width() // 2, img.height() // 2)
                            for px in (hdr_px, body_px):
                                self.assertGreater(px.red(), 235)
                                self.assertGreater(px.green(), 215)
                                self.assertGreater(px.blue(), 210)
                    self.assertNotIn('general', win.settings_panel._nav_buttons)
                finally:
                    if win is not None:
                        win.close()
        finally:
            config['translation_source'] = orig_source

    def test_tray_menu_syncs_live_state_and_ignores_context_restore(self):
        """系统托盘菜单应随运行/停止状态同步文案与可用性，且右键菜单呼出不误唤醒主窗口"""
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QSystemTrayIcon
        from foxo.i18n import tr
        from foxo.ui.settings_window import SettingsWindow
        from foxo.ui.widgets import FoxoTrayMenu

        app = QApplication.instance() or QApplication([])
        with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
             patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
             patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
             patch('foxo.ui.settings_window.translate_pool.shutdown'), \
             patch('foxo.ui.settings_window.save_config'):
            win = None
            try:
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                menu = win.tray.contextMenu()
                self.assertIsInstance(menu, FoxoTrayMenu)
                menu.setAttribute(Qt.WA_DontShowOnScreen, True)
                expected_w = menu._card.CARD_WIDTH + menu._card.SHADOW_MARGIN * 2
                self.assertEqual(menu.width(), expected_w)
                self.assertEqual(menu._card.width(), expected_w)
                self.assertGreaterEqual(menu.sizeHint().height(), 240)
                self.assertEqual(menu.height(), menu.sizeHint().height())
                self.assertEqual(menu._card.height(), menu.height())

                menu.show()
                app.processEvents()
                self.assertEqual(menu.width(), expected_w)
                self.assertEqual(menu._card.width(), expected_w)
                self.assertGreaterEqual(menu.height(), 240)
                self.assertEqual(menu.height(), menu.sizeHint().height())
                self.assertEqual(menu._card.height(), menu.height())
                menu.hide()

                # 1. 停止态：刷新禁用，状态为已停止，托盘菜单不再显示隐藏覆盖层项
                win.running = False
                win._sync_tray_menu_state()
                self.assertEqual(menu._header._status_kind, 'idle')
                self.assertEqual(menu._header._status_text, tr('已停止'))
                self.assertEqual(win._tray_act_toggle._text, tr('开始翻译'))
                self.assertEqual(win._tray_act_toggle._icon_kind, 'play')
                self.assertFalse(hasattr(win, '_tray_act_overlay'))
                self.assertFalse(win._tray_act_refresh.isEnabled())

                # 2. 运行态 + 覆盖层可见
                win.running = True
                win._sync_tray_menu_state()
                self.assertEqual(menu._header._status_kind, 'running')
                self.assertEqual(menu._header._status_text, tr('翻译中'))
                self.assertEqual(win._tray_act_toggle._text, tr('停止翻译'))
                self.assertEqual(win._tray_act_toggle._icon_kind, 'stop')
                self.assertTrue(win._tray_act_refresh.isEnabled())

                # 3. 右键 Context 激活不误打开设置主窗口
                win.hide()
                win.restore_from_tray(QSystemTrayIcon.Context)
                self.assertFalse(win.isVisible())
            finally:
                if win is not None:
                    win.close()


class TestOverlayScrollFollowAndCleanup(unittest.TestCase):
    def test_scroll_reuses_and_moves_same_column_label_without_recreating(self):
        """列表下滑时，同文案同列旧标签应被直接复用并跟随移动到新坐标，而不是销毁重建"""
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import TranslationOverlay

        app = QApplication.instance() or QApplication([])
        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)

            ov.begin_batch(3)
            ov.add_result([[80, 100], [180, 100], [180, 130], [80, 130]], '画质')
            ov.add_result([[80, 200], [220, 200], [220, 230], [80, 230]], '帧率')
            ov.add_result([[80, 300], [220, 300], [220, 330], [80, 330]], '显示模式')
            ov.finish_batch()
            self.assertEqual(len(ov.labels), 3)
            old_fps_lbl = next(l for l in ov.labels if l.text() == '帧率')
            old_mode_lbl = next(l for l in ov.labels if l.text() == '显示模式')
            old_fps_y = old_fps_lbl.geometry().y()

            ov.begin_batch(2)
            ov.add_result([[80, 80], [220, 80], [220, 110], [80, 110]], '帧率')
            ov.add_result([[80, 180], [220, 180], [220, 210], [80, 210]], '显示模式')
            ov.prune_stale()

            self.assertEqual(len(ov.labels), 2)
            self.assertEqual(len(ov._stale_labels), 0)
            new_fps_lbl = next(l for l in ov.labels if l.text() == '帧率')
            new_mode_lbl = next(l for l in ov.labels if l.text() == '显示模式')
            self.assertIs(new_fps_lbl, old_fps_lbl)
            self.assertIs(new_mode_lbl, old_mode_lbl)
            self.assertEqual(new_fps_lbl.geometry().y(), old_fps_y - 120)
        finally:
            ov.hide_overlay()
            ov.close()

    def test_clear_labels_hides_stale_text(self):
        """关闭页面/窗口时 clear_labels 应清空所有译文并隐藏覆盖层"""
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import TranslationOverlay

        app = QApplication.instance() or QApplication([])
        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)
            ov.begin_batch(1)
            ov.add_result([[100, 100], [260, 100], [260, 130], [100, 130]], '初始设置')
            ov.finish_batch()
            self.assertEqual(len(ov.labels), 1)

            ov.clear_labels()
            self.assertEqual(len(ov.labels), 0)
            self.assertFalse(ov.isVisible())
        finally:
            ov.hide_overlay()
            ov.close()

    def test_window_mode_clears_overlay_when_target_window_closed(self):
        """窗口模式下目标窗口关闭或最小化时，Worker 必须发空批次清空覆盖层"""
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod

        app = QApplication.instance() or QApplication([])
        w = worker_mod.TranslationWorker('ja', 'zh-CN', mode='window', target_hwnd=12345)
        events = []
        w.batch_start.connect(lambda n: events.append(('batch_start', n)))
        w.batch_done.connect(lambda: events.append(('batch_done',)))

        with patch.object(worker_mod, 'is_window_valid', return_value=False), \
             patch.object(worker_mod, '_HAS_DXGI', False):
            w.run()

        self.assertEqual(events, [('batch_start', 0), ('batch_done',)])


class TestCrashResilience(unittest.TestCase):
    def test_dxgi_com_error_falls_back_to_none_without_crashing(self):
        """DXGI 截图抛出异常（如桌面锁屏/UAC 权限拒绝）时必须安全回退返回 None 并进入冷却期"""
        from unittest.mock import patch
        from foxo import dxgi_capture

        class _FailingCam:
            width = 1920
            height = 1080

            def grab(self, region=None):
                raise OSError('拒绝访问')

            def release(self):
                pass

        orig_cooldown = dxgi_capture._dxgi_cooldown_until
        orig_cam = dxgi_capture._camera
        try:
            dxgi_capture._dxgi_cooldown_until = 0.0
            dxgi_capture._camera = None
            with patch.object(dxgi_capture, '_get_camera', return_value=_FailingCam()):
                self.assertIsNone(dxgi_capture.capture_fullscreen_dxgi())
            dxgi_capture._dxgi_cooldown_until = 0.0
            with patch.object(dxgi_capture, '_get_camera', return_value=_FailingCam()):
                self.assertIsNone(dxgi_capture.capture_region_dxgi(10, 10, 100, 100))
        finally:
            dxgi_capture._dxgi_cooldown_until = orig_cooldown
            dxgi_capture._camera = orig_cam

    def test_overlay_dispose_label_stops_fade_animation_safely(self):
        """在淡入动画未结束时清空或淘汰覆盖层标签不得引发 C++ 对象已删除异常"""
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import TranslationOverlay

        app = QApplication.instance() or QApplication([])
        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)
            ov.begin_batch(1)
            ov.add_result([[100, 100], [260, 100], [260, 130], [100, 130]], '淡入清理测试')
            self.assertEqual(len(ov.labels), 1)
            ov.clear_labels()
            app.processEvents()
            self.assertEqual(len(ov.labels), 0)
        finally:
            ov.hide_overlay()
            ov.close()

    def test_untranslated_kana_echo_is_not_emitted(self):
        from foxo.worker import _is_untranslated_echo
        self.assertTrue(_is_untranslated_echo('スキル発動', 'スキル発動', 'ja', 'zh-CN'))
        self.assertTrue(_is_untranslated_echo('スキル発動', '', 'ja', 'zh-CN'))
        self.assertTrue(_is_untranslated_echo('スキル発動', None, 'ja', 'zh-CN'))
        self.assertFalse(_is_untranslated_echo('属性', '属性', 'ja', 'zh-CN'))
        self.assertFalse(_is_untranslated_echo('スキル発動', '发动技能', 'ja', 'zh-CN'))

    def test_ai_http_error_does_not_emit_japanese_echo_and_resets_hash(self):
        """AI 返回 401 等错误时，不得把日文原文贴回覆盖层，且必须重置去重哈希并上报错误"""
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod
        from foxo.config import config

        app = QApplication.instance() or QApplication([])
        worker_mod.reset_dedup_state()
        orig_ai = dict(config.get('ai') or {})
        orig_pack = config.get('active_game_pack')
        config['ai'] = {
            'base_url': 'https://openrouter.ai/api/v1',
            'api_key': 'sk-invalid',
            'model': 'openai/gpt-4o-mini',
        }
        config['active_game_pack'] = 'none'

        fake_img = np.zeros((200, 400, 3), dtype=np.uint8)
        fake_ocr = [([[10, 10], [220, 10], [220, 40], [10, 40]], '魔法攻撃力が15%上昇する。', 0.95)]
        emitted_results = []
        emitted_errors = []

        w = worker_mod.TranslationWorker('ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=fake_img)
        w.result_ready.connect(lambda b, t, s: emitted_results.append((b, t)))
        w.finished_error.connect(lambda e: emitted_errors.append(e))

        try:
            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_HAS_CACHE', False), \
                 patch.object(worker_mod, '_run_ocr_on_image', return_value=(fake_ocr, 1.0)), \
                 patch('foxo.translation.translate_ai_chunk', return_value=({}, 'HTTP 401: Invalid API key')):
                w.run()

            self.assertEqual(emitted_results, [])
            self.assertEqual(len(emitted_errors), 1)
            self.assertIn('HTTP 401', emitted_errors[0])
            self.assertIsNone(worker_mod._state.last_texts_hash)
        finally:
            config['ai'] = orig_ai
            config['active_game_pack'] = orig_pack
            worker_mod.reset_dedup_state()


class TestCenterAlignmentAndDynamicVideoStability(unittest.TestCase):
    def test_centered_dropdown_alignment_and_left_list_alignment(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from foxo.worker import _infer_box_alignments
        from foxo.ui.overlay import TranslationOverlay

        app = QApplication.instance() or QApplication([])
        # 5 行居中下拉菜单（共享中心 x=500，各自宽度不同）
        centered_items = [
            ([[450, 100], [550, 100], [550, 128], [450, 128]], 'カスタム'),
            ([[410, 150], [590, 150], [590, 178], [410, 178]], 'パフォーマンス'),
            ([[440, 200], [560, 200], [560, 228], [440, 228]], 'バランス'),
            ([[470, 250], [530, 250], [530, 278], [470, 278]], '最高'),
            ([[390, 300], [610, 300], [610, 328], [390, 328]], 'オリジナル画質'),
        ]
        aligns = _infer_box_alignments(centered_items)
        self.assertEqual(len(aligns), 5)
        for a in aligns:
            self.assertEqual(a['align'], 'center')
            self.assertAlmostEqual(a['anchor_cx'], 500.0, delta=1.0)

        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)
            ov.begin_batch(4)
            labels_zh = ['自定义', '性能', '平衡', '原始画质']
            for (box, _), zh, a in zip(
                [centered_items[0], centered_items[1], centered_items[2], centered_items[4]],
                labels_zh,
                [aligns[0], aligns[1], aligns[2], aligns[4]],
            ):
                ov.add_result(box, zh, style_info=a)
            ov.finish_batch()
            cxs = [lbl.geometry().center().x() for lbl in ov.labels]
            for lbl in ov.labels:
                self.assertEqual(lbl.alignment() & Qt.AlignHorizontal_Mask, Qt.AlignHCenter)
            self.assertLessEqual(max(cxs) - min(cxs), 2)
        finally:
            ov.hide_overlay()
            ov.close()

        # 左对齐列表（同左边 x1=80，不同宽度导致中心 cx 不同）
        left_items = [
            ([[80, 100], [180, 100], [180, 128], [80, 128]], '画質設定'),
            ([[80, 150], [340, 150], [340, 178], [80, 178]], 'フレームレート上限'),
            ([[80, 200], [260, 200], [260, 228], [80, 228]], '垂直同期'),
        ]
        left_aligns = _infer_box_alignments(left_items)
        for a in left_aligns:
            self.assertEqual(a['align'], 'left')

    def test_dynamic_video_background_anchors_text_and_skips_retranslation(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod
        from foxo.config import config

        app = QApplication.instance() or QApplication([])
        worker_mod.reset_dedup_state()
        orig_ai = dict(config.get('ai') or {})
        orig_pack = config.get('active_game_pack')
        config['ai'] = {
            'base_url': 'https://openrouter.ai/api/v1',
            'api_key': 'sk-test',
            'model': 'openai/gpt-4o-mini',
        }
        config['active_game_pack'] = 'none'

        frame1 = np.zeros((300, 600, 3), dtype=np.uint8)
        frame2 = np.full((300, 600, 3), 180, dtype=np.uint8)

        ocr1 = [
            ([[200, 100], [380, 100], [380, 130], [200, 130]], 'オリジナル画質', 0.96),
            ([[240, 160], [340, 160], [340, 190], [240, 190]], '最高', 0.96),
        ]
        # 跨 8px 网格偏移 (dx=5, dy=4) 且在动态背景上 1 字轻微抖动
        ocr2 = [
            ([[205, 104], [385, 104], [385, 134], [205, 134]], 'オリジナル画貿', 0.94),
            ([[245, 164], [345, 164], [345, 194], [245, 194]], '最高', 0.95),
        ]

        ai_calls = []

        def _fake_ai(chunk, *args, **kwargs):
            ai_calls.append(list(chunk))
            mapping = {}
            for idx, txt in chunk:
                mapping[idx] = '原始画质' if 'オリジナル' in txt else '最高'
            return mapping, ''

        try:
            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_HAS_CACHE', False), \
                 patch('foxo.translation.translate_ai_chunk', side_effect=_fake_ai):

                emitted1 = []
                w1 = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame1
                )
                w1.result_ready.connect(lambda b, t, s: emitted1.append(t))
                with patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr1, 1.0)):
                    w1.run()

                self.assertEqual(len(ai_calls), 1)
                # 同形词「最高」不产生冗余遮罩
                self.assertEqual(emitted1, ['原始画质'])

                emitted2 = []
                batches2 = []
                w2 = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame2
                )
                w2.batch_start.connect(lambda n: batches2.append(n))
                w2.result_ready.connect(lambda b, t, s: emitted2.append(t))
                with patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr2, 1.0)):
                    w2.run()

                # 动态背景锚定命中：不再重复调用 AI、不再重发 batch_start/result_ready
                self.assertEqual(len(ai_calls), 1)
                self.assertEqual(batches2, [])
                self.assertEqual(emitted2, [])
                self.assertGreaterEqual(worker_mod.get_stable_text_frames(), 1)
        finally:
            config['ai'] = orig_ai
            config['active_game_pack'] = orig_pack
            worker_mod.reset_dedup_state()

    def test_overlay_reuse_deadzone_prevents_micro_jitter_and_color_flicker(self):
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import TranslationOverlay

        app = QApplication.instance() or QApplication([])
        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)

            ov.begin_batch(1)
            ov.add_result(
                [[200, 100], [340, 100], [340, 130], [200, 130]],
                '原始画质',
                style_info={'bg': (30, 30, 30), 'fg': '#f8fafc', 'align': 'center'},
            )
            ov.finish_batch()
            lbl = ov.labels[0]
            orig_geo = lbl.geometry()
            orig_qss = lbl.styleSheet()

            ov.begin_batch(1)
            ov.add_result(
                [[203, 102], [343, 102], [343, 132], [203, 132]],
                '原始画质',
                style_info={'bg': (48, 46, 50), 'fg': '#f8fafc', 'align': 'center'},
            )
            ov.finish_batch()
            self.assertIs(ov.labels[0], lbl)
            self.assertEqual(lbl.geometry(), orig_geo)
            self.assertEqual(lbl.styleSheet(), orig_qss)
        finally:
            ov.hide_overlay()
            ov.close()


class TestLogoRenderingAndAssets(unittest.TestCase):
    def test_render_logo_pixmap_and_asset(self):
        import os
        from PIL import Image
        from PySide6.QtGui import QIcon
        from PySide6.QtWidgets import QApplication
        from foxo.config import PROJECT_ROOT
        from foxo.logo import (
            render_logo_pixmap,
            generate_logo,
            load_logo_icon,
            load_logo_icon_tight,
        )

        _app = QApplication.instance() or QApplication([])
        pm = render_logo_pixmap(256)
        self.assertFalse(pm.isNull())
        self.assertEqual((pm.width(), pm.height()), (256, 256))

        img = pm.toImage()
        for cx, cy in ((0, 0), (255, 0), (0, 255), (255, 255), (128, 128)):
            self.assertEqual(img.pixelColor(cx, cy).alpha(), 0)

        def _has_orange_in_box(x0, y0, x1, y1):
            for y in range(y0, y1, 2):
                for x in range(x0, x1, 2):
                    c = img.pixelColor(x, y)
                    if (
                        c.alpha() == 255
                        and c.red() > 190
                        and c.green() > 75
                        and c.red() > c.green() > c.blue()
                    ):
                        return True
            return False

        # 外圆角方框四边中点区域与四象限 FO / XO 字母区域均包含不透明暖橙线条
        for box in (
            (116, 8, 140, 30),      # 顶边
            (116, 226, 140, 248),   # 底边
            (8, 116, 30, 140),      # 左边
            (226, 116, 248, 140),   # 右边
            (54, 50, 116, 118),     # 左上 F
            (140, 50, 202, 118),    # 右上 O
            (54, 138, 116, 206),    # 左下 X
            (140, 138, 202, 206),   # 右下 O
        ):
            self.assertTrue(_has_orange_in_box(*box), f'missing orange stroke in {box}')

        for icon in (generate_logo(), load_logo_icon(), load_logo_icon_tight()):
            self.assertIsInstance(icon, QIcon)
            self.assertFalse(icon.isNull())

        tight_img = load_logo_icon_tight(64).pixmap(64, 64).toImage()
        tw, th = tight_img.width(), tight_img.height()
        for cx, cy in ((0, 0), (tw - 1, 0), (0, th - 1), (tw - 1, th - 1)):
            self.assertEqual(tight_img.pixelColor(cx, cy).alpha(), 0)
        edge_band = max(4, tw // 6)
        self.assertTrue(any(tight_img.pixelColor(x, y).alpha() > 200 for x in range(edge_band) for y in range(th)))
        self.assertTrue(any(tight_img.pixelColor(x, y).alpha() > 200 for x in range(tw - edge_band, tw) for y in range(th)))
        self.assertTrue(any(tight_img.pixelColor(x, y).alpha() > 200 for x in range(tw) for y in range(edge_band)))
        self.assertTrue(any(tight_img.pixelColor(x, y).alpha() > 200 for x in range(tw) for y in range(th - edge_band, th)))

        logo_path = os.path.join(PROJECT_ROOT, 'assets', 'logo.png')
        self.assertTrue(os.path.exists(logo_path))
        with Image.open(logo_path) as asset_img:
            self.assertEqual(asset_img.size, (256, 256))
            self.assertEqual(asset_img.mode, 'RGBA')
            for cx, cy in ((0, 0), (255, 0), (0, 255), (255, 255), (128, 128)):
                self.assertEqual(asset_img.getpixel((cx, cy))[3], 0)
            for qx0, qy0, qx1, qy1 in (
                (54, 50, 116, 118),
                (140, 50, 202, 118),
                (54, 138, 116, 206),
                (140, 138, 202, 206),
            ):
                self.assertTrue(
                    any(
                        asset_img.getpixel((x, y))[3] == 255
                        and asset_img.getpixel((x, y))[0] > 190
                        and asset_img.getpixel((x, y))[1] > 75
                        and asset_img.getpixel((x, y))[0] > asset_img.getpixel((x, y))[1] > asset_img.getpixel((x, y))[2]
                        for y in range(qy0, qy1, 2)
                        for x in range(qx0, qx1, 2)
                    ),
                    f'missing orange stroke in asset quadrant {(qx0, qy0, qx1, qy1)}',
                )

    def test_windows_app_user_model_id(self):
        import ctypes
        import sys
        from foxo.__main__ import _set_windows_app_id

        res = _set_windows_app_id('Foxo.OverlayTranslator')
        if sys.platform == 'win32':
            self.assertTrue(res)
            ptr = ctypes.c_wchar_p()
            try:
                hr = ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(ptr))
                self.assertEqual(hr, 0)
                self.assertEqual(ptr.value, 'Foxo.OverlayTranslator')
            finally:
                if ptr:
                    ctypes.windll.ole32.CoTaskMemFree(ptr)
        else:
            self.assertFalse(res)


class TestPresetDifferentiation(unittest.TestCase):
    def test_scene_presets_removed_and_azur_promilia_defaults_applied(self):
        import json
        import os
        import tempfile
        from unittest.mock import patch
        from foxo import config as config_mod
        from foxo.config import DEFAULT_CONFIG

        self.assertFalse(hasattr(config_mod, 'PRESETS'))
        self.assertNotIn('preset', DEFAULT_CONFIG)
        self.assertEqual(DEFAULT_CONFIG['active_game_pack'], 'azur_promilia')
        self.assertEqual(DEFAULT_CONFIG['ocr_max_width'], 1280)
        self.assertEqual(DEFAULT_CONFIG['ocr_max_width_subtitle'], 896)
        self.assertEqual(DEFAULT_CONFIG['ocr_unclip_ratio'], 15)
        self.assertEqual(DEFAULT_CONFIG['fullscreen_interval_ms'], 150)
        self.assertEqual(DEFAULT_CONFIG['subtitle_interval_ms'], 100)
        self.assertEqual(DEFAULT_CONFIG['stable_interval_ms'], 500)
        self.assertTrue(DEFAULT_CONFIG['use_directml'])
        self.assertTrue(DEFAULT_CONFIG['ai_turbo_concurrency'])

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, 'config.json')
            with open(cfg_path, 'w', encoding='utf-8') as f:
                json.dump({'preset': 'accurate', 'ocr_max_width': 1280}, f)
            with patch.object(config_mod, 'CONFIG_FILE', cfg_path):
                loaded = config_mod.load_config()
            self.assertNotIn('preset', loaded)

    def test_prepare_winrt_image_scales_and_caps_correctly(self):
        from foxo.worker import _prepare_winrt_image

        big = np.zeros((1080, 1920, 3), dtype=np.uint8)
        small_crop = np.zeros((200, 400, 3), dtype=np.uint8)
        mid = np.zeros((600, 800, 3), dtype=np.uint8)
        qhd = np.zeros((1440, 2560, 3), dtype=np.uint8)

        out_fast, s_fast = _prepare_winrt_image(big, 0.75)
        self.assertEqual(out_fast.shape[:2], (810, 1440))
        self.assertAlmostEqual(s_fast, 0.75, places=3)

        out_crop, s_crop = _prepare_winrt_image(small_crop, 0.75)
        self.assertEqual(out_crop.shape[:2], (200, 400))
        self.assertEqual(s_crop, 1.0)

        out_bal, s_bal = _prepare_winrt_image(big, 1.0)
        self.assertEqual(out_bal.shape[:2], (1080, 1920))
        self.assertEqual(s_bal, 1.0)

        out_acc, s_acc = _prepare_winrt_image(mid, 1.5)
        self.assertEqual(out_acc.shape[:2], (900, 1200))
        self.assertAlmostEqual(s_acc, 1.5, places=3)

        out_cap, s_cap = _prepare_winrt_image(qhd, 1.5)
        self.assertEqual(out_cap.shape[:2], (1728, 3072))
        self.assertAlmostEqual(s_cap, 1.2, places=3)

    def test_winrt_ocr_applies_preset_scale_and_temporal_confirm(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod
        from foxo.config import config

        import copy
        app = QApplication.instance() or QApplication([])
        orig_scale = config.get('winrt_scale')
        orig_temp = config.get('temporal_confirm_frames')
        orig_pack = config.get('active_game_pack')
        orig_mode = config.get('translation_mode')
        orig_ai = copy.deepcopy(config.get('ai'))
        seen_shapes = []

        def _fake_winrt(img_in, lang='ja'):
            seen_shapes.append(img_in.shape[:2])
            return [([[15, 15], [150, 15], [150, 45], [15, 45]], '攻撃力アップ', 0.95)]

        try:
            config['translation_mode'] = 'online'
            config['ai'] = {
                'base_url': 'https://example.com/v1',
                'api_key': 'test-key',
                'model': 'qwen-flash',
            }
            config['winrt_scale'] = 1.5
            img = np.zeros((400, 600, 3), dtype=np.uint8)
            with patch.object(worker_mod, '_should_use_winrt', return_value=True), \
                 patch.object(worker_mod._winrt_ocr, 'recognize', side_effect=_fake_winrt):
                res, scale = worker_mod._run_ocr_on_image(img, 'ja', 'fullscreen')
            self.assertEqual(seen_shapes[-1], (600, 900))
            self.assertAlmostEqual(scale, 1.5, places=3)
            self.assertEqual(len(res), 1)

            # accurate 档 temporal_confirm_frames=2 在 WinRT 下同样需要 2 帧确认
            worker_mod.reset_dedup_state()
            config['winrt_scale'] = 1.0
            config['temporal_confirm_frames'] = 2
            config['active_game_pack'] = 'none'

            emitted1, recheck1 = [], []
            w1 = worker_mod.TranslationWorker(
                'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=img
            )
            w1.result_ready.connect(lambda b, t, s: emitted1.append(t))
            w1.recheck_needed.connect(lambda: recheck1.append(True))

            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_HAS_CACHE', False), \
                 patch.object(worker_mod, '_should_use_winrt', return_value=True), \
                 patch.object(worker_mod._winrt_ocr, 'recognize', side_effect=_fake_winrt), \
                 patch('foxo.translation.translate_ai_chunk', return_value=({0: '攻击力提升'}, '')):
                w1.run()
                self.assertEqual(emitted1, [])
                self.assertEqual(recheck1, [True])

                emitted2 = []
                w2 = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=img
                )
                w2.result_ready.connect(lambda b, t, s: emitted2.append(t))
                w2.run()
                self.assertEqual(emitted2, ['攻击力提升'])
        finally:
            config['winrt_scale'] = orig_scale
            config['temporal_confirm_frames'] = orig_temp
            config['active_game_pack'] = orig_pack
            config['translation_mode'] = orig_mode
            config['ai'] = orig_ai
            worker_mod.reset_dedup_state()


class TestSoftFoxThemeAndCopyrightSafeTypography(unittest.TestCase):
    def test_ui_typography_copyright_safe_and_soft_fox_theme(self):
        """UI 代码不得硬编码微软雅黑，字体默认 Medium 500 起跳且使用淡柔狐毛橙主题"""
        import glob
        import os
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication
        from foxo.config import PROJECT_ROOT
        from foxo.config import config
        from foxo.ui.theme import get_ui_theme, set_ui_theme
        from foxo.ui.widgets import THEME, mono_font, ui_font, ui_font_qss

        orig_theme = get_ui_theme()
        try:
            set_ui_theme('soft_porcelain', persist=False)
            self.assertEqual(THEME['accent'], '#FF9500')
            self.assertEqual(THEME['accent_dark'], '#C46A00')
            self.assertEqual(THEME['bg_window'], '#FFF8F2')
            self.assertEqual(THEME['card_bg'], '#FFF0E2')
            self.assertEqual(THEME['surface_elevated'], '#FFFDF9')
        finally:
            set_ui_theme(orig_theme, persist=False)

        QApplication.instance() or QApplication([])
        ui_files = glob.glob(os.path.join(PROJECT_ROOT, 'foxo', 'ui', '*.py'))
        self.assertGreaterEqual(len(ui_files), 6)
        for path in ui_files:
            with open(path, 'r', encoding='utf-8') as f:
                src = f.read()
            self.assertNotIn('Microsoft YaHei', src, f'Found copyrighted font in {path}')
            self.assertNotIn('font-family: __UI_FONT__', src, f'QSS font-family override drops hinting in {path}')

        f = ui_font()
        self.assertGreaterEqual(f.weight(), QFont.Medium)
        self.assertGreaterEqual(f.pointSizeF(), 10.0)
        self.assertEqual(f.hintingPreference(), QFont.PreferNoHinting)
        self.assertTrue(bool(f.styleStrategy() & QFont.NoSubpixelAntialias))
        self.assertTrue(bool(f.styleStrategy() & QFont.PreferAntialias))
        self.assertEqual(ui_font(10.0, QFont.DemiBold).weight(), QFont.Bold)

        mf = mono_font()
        self.assertEqual(mf.hintingPreference(), QFont.PreferNoHinting)
        self.assertTrue(bool(mf.styleStrategy() & QFont.NoSubpixelAntialias))

        self.assertNotIn('yahei', f.family().lower())
        self.assertNotIn('yahei', ui_font_qss().lower())


class TestDirtyRectExpansionAndAdaptiveOverlay(unittest.TestCase):
    def test_expand_dirty_rects_preserves_touched_ocr_box(self):
        """脏矩形仅擦到旧文本右边缘时，应外扩至完整包住旧文本框，防止拦腰切碎文字"""
        from foxo.worker import _expand_dirty_rects_for_boxes

        prev_ocr = [
            ([[100, 100], [320, 100], [320, 130], [100, 130]], '◆星源の庭◆', 0.95),
            ([[500, 400], [620, 400], [620, 430], [500, 430]], '装備', 0.95),
        ]
        # 仅右侧 300..360 区域变动（例如 3D 头发飘过文字右侧）
        dirty = [(300, 95, 60, 40)]
        expanded = _expand_dirty_rects_for_boxes(dirty, prev_ocr, img_w=1920, img_h=1080, margin=8)
        self.assertEqual(len(expanded), 1)
        rx, ry, rw, rh = expanded[0]
        self.assertLessEqual(rx, 92)
        self.assertGreaterEqual(rx + rw, 360)
        self.assertLessEqual(ry, 92)
        self.assertGreaterEqual(ry + rh, 138)

    def test_adaptive_overlay_tight_sizing_for_buttons_and_narrow_sidebar(self):
        """单行按钮与窄两行侧边栏应按像素字号自适应贴合尺寸，不得虚胖膨胀"""
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import TranslationOverlay

        app = QApplication.instance() or QApplication([])
        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)

            # 1) 单行按钮 106x23 -> 紧贴原框，高度 <= 30px
            dx, dy, fw, fh, fpx, _ = ov._compute_label_geometry(
                '帮助', 106, 23, 62, 85, style_info={'align': 'center', 'line_count': 1, 'line_h': 23}
            )
            self.assertLessEqual(fh, 30)
            self.assertLessEqual(fw, 118)
            self.assertGreaterEqual(fpx, 12)

            # 2) 两行窄侧边栏 56x33 (line_count=2, line_h=14) -> 紧凑换行，禁止爆成 260px 或 54px 高
            dx2, dy2, fw2, fh2, fpx2, _ = ov._compute_label_geometry(
                '任务道具', 56, 33, 28, 591, style_info={'align': 'center', 'line_count': 2, 'line_h': 14}
            )
            self.assertLessEqual(fw2, 72)
            self.assertLessEqual(fh2, 42)
            self.assertLessEqual(fpx2, 14)
        finally:
            ov.hide_overlay()
            ov.close()

    def test_frame_hash_local_distance_detects_localized_text_change(self):
        """1080p 白底卡片仅局部出现深色文字时，局部块帧差必须大于阈值避免吞帧"""
        from foxo.capture import frame_hash, frame_hash_distance, frame_hash_local_distance

        f1 = np.full((1080, 1920, 3), 242, dtype=np.uint8)
        f2 = f1.copy()
        # 在局部任务文本区域绘制深色文字块 (约 220x110 区域)
        f2[200:310, 280:500] = 60
        h1, h2 = frame_hash(f1), frame_hash(f2)
        global_dist = frame_hash_distance(h1, h2)
        local_dist = frame_hash_local_distance(h1, h2)
        self.assertLessEqual(global_dist, 3)
        self.assertGreaterEqual(local_dist, 6)

    def test_winrt_tiling_splits_large_frame_and_dedupes_overlap(self):
        """1920x1080 大图应拆为上下双条带调用 WinRT，回映射下半区纵坐标并淘汰切边残框"""
        from unittest.mock import patch
        from foxo import worker as worker_mod

        img = np.zeros((1080, 1920, 3), dtype=np.uint8)
        calls = []

        # mid_y = 540, ov_y = max(48, int(1080 * 0.05)) = 54 -> 上条带 0..594，下条带 486..1080
        def _fake_recognize(sub_img, lang='ja'):
            calls.append(sub_img.shape[:2])
            if len(calls) == 1:
                # 上条带：返回顶部文本、重叠区完整文本、贴近下切边 594 的残框
                return [
                    ([[30, 20], [160, 20], [160, 50], [30, 50]], 'クエスト', 0.95),
                    ([[200, 520], [420, 520], [420, 548], [200, 548]], '中央のタイトル', 0.95),
                    ([[200, 580], [320, 580], [320, 594], [200, 594]], '途中で切', 0.95),
                ]
            # 下条带 (local y + 486)：重叠区返回同一文本，580..608 返回完整版，底部返回按钮文本
            return [
                ([[200, 34], [420, 34], [420, 62], [200, 62]], '中央のタイトル', 0.95),
                ([[200, 94], [440, 94], [440, 122], [200, 122]], '途中で切れない全文', 0.95),
                ([[700, 414], [920, 414], [920, 444], [700, 444]], 'ターゲットを確認', 0.95),
            ]

        with patch.object(worker_mod._winrt_ocr, 'recognize', side_effect=_fake_recognize):
            res = worker_mod._run_winrt_with_tiling(img, 'ja')

        self.assertEqual(calls, [(594, 1920), (594, 1920)])
        texts = [t for _, t, _ in res]
        self.assertEqual(
            texts,
            ['クエスト', '中央のタイトル', '途中で切れない全文', 'ターゲットを確認'],
        )
        # 下半区坐标已回映射至全图 y=900..930
        self.assertAlmostEqual(res[-1][0][0][1], 900.0, delta=1.0)

    def test_winrt_skips_narrow_dirty_rect_slicing(self):
        """WinRT 路径下局部画面变化不得走窄脏矩形裁切切碎文字，静止帧仍直接跳过"""
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod
        from foxo.config import config

        app = QApplication.instance() or QApplication([])
        worker_mod.reset_dedup_state()
        orig_pack = config.get('active_game_pack')
        orig_cache = config.get('enable_cache')
        orig_inc = config.get('enable_incremental_ocr')
        orig_temp = config.get('temporal_confirm_frames')
        seen_shapes = []

        def _fake_ocr(im, src_lang, mode, use_multi_scale=False):
            seen_shapes.append(im.shape[:2])
            return [([[200, 220], [520, 220], [520, 250], [200, 250]], '森のなかの道に沿って、進み続ける。', 0.95)], 1.0

        try:
            config['active_game_pack'] = 'none'
            config['enable_cache'] = False
            config['enable_incremental_ocr'] = True
            config['temporal_confirm_frames'] = 1

            f1 = np.full((720, 1280, 3), 240, dtype=np.uint8)
            f2 = f1.copy()
            f2[220:250, 200:360] = 40  # 仅局部区域变化

            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_should_use_winrt', return_value=True), \
                 patch.object(worker_mod, '_run_ocr_on_image', side_effect=_fake_ocr), \
                 patch('foxo.translation.translate_ai_chunk', return_value=({0: '沿着森林中的道路继续前进。'}, '')):
                w1 = worker_mod.TranslationWorker('ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=f1)
                w1.run()
                w2 = worker_mod.TranslationWorker('ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=f2)
                w2.run()
                # 第二帧虽然只有局部变化，WinRT 仍传入整帧 (720, 1280) 而不是裁碎的脏块
                self.assertEqual(seen_shapes, [(720, 1280), (720, 1280)])

                # 第三帧完全静止时，由 compute_dirty_rects==[] 直接跳过 OCR
                w3 = worker_mod.TranslationWorker('ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=f2.copy())
                w3.run()
                self.assertEqual(len(seen_shapes), 2)
        finally:
            config['active_game_pack'] = orig_pack
            config['enable_cache'] = orig_cache
            config['enable_incremental_ocr'] = orig_inc
            config['temporal_confirm_frames'] = orig_temp
            worker_mod.reset_dedup_state()


class TestSubtitleStabilitySharpOverlayAndTTFT(unittest.TestCase):
    def test_subtitle_row_overlap_reuses_prev_when_ocr_drops_prefix(self):
        """3D 动态背景导致字幕前半句漏识或轻微改字时，同行重叠锚定仍应复用原译文"""
        from foxo.worker import _match_prev_anchored_items, _normalize_ocr_text

        prev_anchored = [{
            'box': [[200, 900], [920, 900], [920, 932], [200, 932]],
            'x1': 200.0, 'y1': 900.0, 'x2': 920.0, 'y2': 932.0, 'w': 720.0, 'h': 32.0,
            'cx': 560.0, 'cy': 916.0,
            'text': 'ま。アタシも、最初見たときは々ほんと一にびつくりしたよ!',
            'norm': _normalize_ocr_text('ま。アタシも、最初見たときは々ほんと一にびつくりしたよ!'),
            'translated': '嘛。我一开始看到的时候，也真的吓了一跳呢！',
            'style': {},
            'suppressed': False,
        }]
        jittered = [(
            [[340, 902], [918, 902], [918, 932], [340, 932]],
            '最初見たときほんと一にひっくりしたよ- !',
        )]
        all_matched, matched_map = _match_prev_anchored_items(jittered, prev_anchored)
        self.assertTrue(all_matched)
        self.assertIn(0, matched_map)
        self.assertEqual(matched_map[0]['translated'], '嘛。我一开始看到的时候，也真的吓了一跳呢！')

    def test_single_empty_ocr_debounces_before_clearing_static_subtitle(self):
        """单帧偶发空 OCR 在未切页时不得立即清屏，连续两帧为空才清空覆盖层"""
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod
        from foxo.config import config

        import copy
        app = QApplication.instance() or QApplication([])
        worker_mod.reset_dedup_state()
        orig_pack = config.get('active_game_pack')
        orig_cache = config.get('enable_cache')
        orig_inc = config.get('enable_incremental_ocr')
        orig_temp = config.get('temporal_confirm_frames')
        orig_mode = config.get('translation_mode')
        orig_ai = copy.deepcopy(config.get('ai'))
        try:
            config['translation_mode'] = 'online'
            config['ai'] = {
                'base_url': 'https://example.com/v1',
                'api_key': 'test-key',
                'model': 'qwen-flash',
            }
            config['active_game_pack'] = 'none'
            config['enable_cache'] = False
            config['enable_incremental_ocr'] = False
            config['temporal_confirm_frames'] = 1

            frame = np.full((300, 600, 3), 80, dtype=np.uint8)
            frame_ocr = [([[100, 220], [500, 220], [500, 250], [100, 250]], 'ま。アタシもびっくりしたよ！', 0.95)]

            w1 = worker_mod.TranslationWorker('ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame)
            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_run_ocr_on_image', return_value=(frame_ocr, 1.0)), \
                 patch('foxo.translation.translate_ai_chunk', return_value=({0: '嘛，我也吓了一跳！'}, '')):
                w1.run()
            self.assertEqual(len(worker_mod._state.last_anchored_items), 1)

            # 第 1 次偶发空 OCR（同背景）：保留译文并发出 recheck_needed
            batches_e1, rechecks_e1 = [], []
            w2 = worker_mod.TranslationWorker('ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame)
            w2.batch_start.connect(lambda n: batches_e1.append(n))
            w2.recheck_needed.connect(lambda: rechecks_e1.append(True))
            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_run_ocr_on_image', return_value=([], 1.0)):
                w2.run()
            self.assertEqual(batches_e1, [])
            self.assertEqual(rechecks_e1, [True])
            self.assertEqual(len(worker_mod._state.last_anchored_items), 1)

            # 第 2 次仍为空 OCR：确认消失，发 batch_start(0) 清屏
            batches_e2 = []
            w3 = worker_mod.TranslationWorker('ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame)
            w3.batch_start.connect(lambda n: batches_e2.append(n))
            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_run_ocr_on_image', return_value=([], 1.0)):
                w3.run()
            self.assertEqual(batches_e2, [0])
            self.assertEqual(len(worker_mod._state.last_anchored_items), 0)
        finally:
            config['active_game_pack'] = orig_pack
            config['enable_cache'] = orig_cache
            config['enable_incremental_ocr'] = orig_inc
            config['temporal_confirm_frames'] = orig_temp
            config['translation_mode'] = orig_mode
            config['ai'] = orig_ai
            worker_mod.reset_dedup_state()

    def test_prune_stale_keeps_pending_in_place_subtitle(self):
        """prune_stale(keep_boxes=...) 应保留原地等待刷新的旧字幕，同时清除已消失区域的旧标签"""
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import TranslationOverlay

        app = QApplication.instance() or QApplication([])
        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)

            sub_box = [[200, 900], [820, 900], [820, 930], [200, 930]]
            gone_box = [[100, 100], [260, 100], [260, 130], [100, 130]]
            ov.begin_batch(2)
            ov.add_result(sub_box, '正在显示的字幕')
            ov.add_result(gone_box, '已关闭的按钮')
            ov.finish_batch()
            self.assertEqual(len(ov.labels), 2)

            ov.begin_batch(1)
            ov.prune_stale(keep_boxes=[sub_box])
            self.assertEqual(len(ov._stale_labels), 1)
            kept_lbl = next(iter(ov._stale_labels.values()))
            self.assertEqual(kept_lbl.text(), '正在显示的字幕')
        finally:
            ov.hide_overlay()
            ov.close()

    def test_overlay_sharp_custom_paint_and_enlarged_font_ratio(self):
        """自绘覆盖层标签不得使用 QGraphicsOpacityEffect 模糊缓存，且字号接近原文 1:1"""
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import TranslationOverlay, _OverlayTextLabel

        app = QApplication.instance() or QApplication([])
        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)

            ov.begin_batch(1)
            ov.add_result(
                [[200, 900], [880, 900], [880, 926], [200, 926]],
                '嘛，我一开始看的时候，也真的吓了一跳呢！',
                style_info={'bg': (28, 32, 42), 'fg': '#f8fafc', 'align': 'center', 'line_count': 1, 'line_h': 26},
            )
            ov.finish_batch()
            self.assertEqual(len(ov.labels), 1)
            lbl = ov.labels[0]
            self.assertIsInstance(lbl, _OverlayTextLabel)
            self.assertIsNone(lbl.graphicsEffect())
            self.assertGreaterEqual(lbl.font().pixelSize(), 20)
            self.assertEqual(lbl.font().hintingPreference(), QFont.HintingPreference.PreferNoHinting)
            pm = lbl.grab()
            self.assertFalse(pm.isNull())
        finally:
            ov.hide_overlay()
            ov.close()

    def test_status_bar_displays_model_and_ttft_latency(self):
        """主窗底部状态条应显示当前模型名并在收到首字延迟信号后刷新 TTFT 数值"""
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo.config import config
        from foxo.ui.settings_window import SettingsWindow

        app = QApplication.instance() or QApplication([])
        orig_src = config.get('translation_source')
        orig_ai = dict(config.get('ai') or {})
        win = None
        try:
            config['translation_source'] = 'ai'
            config['ai'] = {
                'base_url': 'https://amr-link.open-design.ai/v1',
                'api_key': 'sk-test',
                'model': 'deepseek-v4.1-flash-eco',
            }
            with patch.object(SettingsWindow, '_preload_ocr'), \
                 patch.object(SettingsWindow, '_init_global_hotkeys'):
                win = SettingsWindow()
            self.assertIn('deepseek-v4.1-flash-eco', win.model_info_label.text())
            self.assertIn('--', win.ttft_label.text())

            win.on_ai_latency('deepseek-v4.1-flash-eco', 840, 1420)
            self.assertIn('840ms', win.ttft_label.text())

            win.on_ai_latency('deepseek-v4.1-flash-eco', 2150, 3100)
            self.assertIn('2.15s', win.ttft_label.text())
        finally:
            if win is not None:
                win.close()
            config['translation_source'] = orig_src
            config['ai'] = orig_ai


class TestSpeedInterruptAndStability(unittest.TestCase):
    def test_dxgi_warmup_is_idempotent_until_reset(self):
        """DXGI warmup 预热后应幂等跳过，仅在释放重建后才重新抓取预热帧"""
        from unittest.mock import MagicMock, patch
        from foxo import dxgi_capture

        dxgi_capture.release_camera()
        mock_cam = MagicMock()
        mock_cam.grab.return_value = np.zeros((16, 16, 3), dtype=np.uint8)
        mock_dxcam = MagicMock()
        mock_dxcam.create.return_value = mock_cam

        try:
            with patch.object(dxgi_capture, '_DXCAM_AVAILABLE', True), \
                 patch.object(dxgi_capture, 'dxcam', mock_dxcam, create=True):
                dxgi_capture.warmup()
                dxgi_capture.warmup()
                dxgi_capture.warmup()
                self.assertEqual(mock_cam.grab.call_count, 1)

                dxgi_capture.release_camera()
                dxgi_capture.warmup()
                self.assertEqual(mock_cam.grab.call_count, 2)
        finally:
            dxgi_capture.release_camera()

    def test_ai_wait_local_scene_change_cancels_stream_and_clears_overlay(self):
        """AI 翻译期间仅局部面板切换且前景文字未留存时，应立即置位 cancel_event、清屏并触发重检"""
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod
        from foxo.config import config

        app = QApplication.instance() or QApplication([])
        worker_mod.reset_dedup_state()
        orig_ai = dict(config.get('ai') or {})
        orig_pack = config.get('active_game_pack')
        orig_thresh = config.get('frame_hash_threshold')
        config['ai'] = {
            'base_url': 'https://api.openai.com/v1',
            'api_key': 'sk-test',
            'model': 'gpt-4o-mini',
        }
        config['active_game_pack'] = 'none'
        config['frame_hash_threshold'] = 4

        frame1 = np.full((512, 512, 3), 80, dtype=np.uint8)
        # 仅改变约 12% 局部区域 (global dist 较低而 8x8 local_dist 很高)
        frame_local_switch = frame1.copy()
        frame_local_switch[0:180, 0:180] = 245

        ocr_res = [([[20, 20], [160, 20], [160, 50], [20, 50]], '装備編成を開く', 0.96)]
        cancel_states = []
        batches = []
        rechecks = []
        ai_returned = threading.Event() if 'threading' in globals() else __import__('threading').Event()

        def _slow_ai(chunk, *args, **kwargs):
            ev = kwargs.get('cancel_event')
            try:
                if ev is not None:
                    ev.wait(timeout=1.5)
                    cancel_states.append(ev.is_set())
            finally:
                ai_returned.set()
            return {}, ''

        w = worker_mod.TranslationWorker(
            'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame1
        )
        w.batch_start.connect(lambda n: batches.append(n))
        w.recheck_needed.connect(lambda: rechecks.append(True))

        try:
            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_HAS_CACHE', False), \
                 patch.object(worker_mod, '_should_use_winrt', return_value=True), \
                 patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr_res, 1.0)), \
                 patch.object(worker_mod, '_check_text_retention_winrt', return_value=0.0), \
                 patch.object(w, '_grab_check_frame', return_value=('ok', frame_local_switch)), \
                 patch('foxo.translation.translate_ai_chunk', side_effect=_slow_ai):
                w.run()

            ai_returned.wait(timeout=1.5)
            self.assertEqual(cancel_states, [True])
            self.assertEqual(batches, [1, 0])
            self.assertEqual(rechecks, [True])
        finally:
            config['ai'] = orig_ai
            config['active_game_pack'] = orig_pack
            config['frame_hash_threshold'] = orig_thresh
            worker_mod.reset_dedup_state()

    def test_prune_stale_clears_old_page_labels_on_page_switch(self):
        """切到同坐标但内容完全不同的新页面时，发起 AI 前 prune_stale 应清空旧标签而不滞留"""
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod
        from foxo.config import config

        app = QApplication.instance() or QApplication([])
        worker_mod.reset_dedup_state()
        orig_ai = dict(config.get('ai') or {})
        orig_pack = config.get('active_game_pack')
        orig_cache = config.get('enable_cache')
        orig_inc = config.get('enable_incremental_ocr')
        orig_temp = config.get('temporal_confirm_frames')
        config['ai'] = {
            'base_url': 'https://api.openai.com/v1',
            'api_key': 'sk-test',
            'model': 'gpt-4o-mini',
        }
        config['active_game_pack'] = 'none'
        config['enable_cache'] = False
        config['enable_incremental_ocr'] = False
        config['temporal_confirm_frames'] = 1

        frame_a = np.full((300, 600, 3), 40, dtype=np.uint8)
        frame_b = np.full((300, 600, 3), 210, dtype=np.uint8)
        same_slot = [[120, 100], [360, 100], [360, 132], [120, 132]]
        ocr_a = [(same_slot, '装備強化を完了する', 0.96)]
        ocr_b = [(same_slot, 'システム設定メニュー', 0.96)]

        try:
            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_HAS_CACHE', False):
                w1 = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame_a
                )
                with patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr_a, 1.0)), \
                     patch('foxo.translation.translate_ai_chunk', return_value=({0: '完成装备强化'}, '')):
                    w1.run()

                prune_keeps = []
                w2 = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame_b
                )
                w2.prune_stale.connect(lambda kb: prune_keeps.append(list(kb)))
                with patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr_b, 1.0)), \
                     patch('foxo.translation.translate_ai_chunk', return_value=({0: '系统设置菜单'}, '')):
                    w2.run()

                self.assertEqual(prune_keeps, [[]])
        finally:
            config['ai'] = orig_ai
            config['active_game_pack'] = orig_pack
            config['enable_cache'] = orig_cache
            config['enable_incremental_ocr'] = orig_inc
            config['temporal_confirm_frames'] = orig_temp
            worker_mod.reset_dedup_state()

    def test_static_page_locks_geometry_and_shields_single_frame_ocr_drop(self):
        """静态页面单帧漏检 1 项应防闪烁跳过；另一项真变化时未变锚定项应锁定原框与对齐"""
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod
        from foxo.config import config

        app = QApplication.instance() or QApplication([])
        worker_mod.reset_dedup_state()
        orig_ai = dict(config.get('ai') or {})
        orig_pack = config.get('active_game_pack')
        orig_inc = config.get('enable_incremental_ocr')
        orig_temp = config.get('temporal_confirm_frames')
        config['ai'] = {
            'base_url': 'https://api.openai.com/v1',
            'api_key': 'sk-test',
            'model': 'gpt-4o-mini',
        }
        config['active_game_pack'] = 'none'
        config['enable_incremental_ocr'] = False
        config['temporal_confirm_frames'] = 1

        frame1 = np.full((400, 600, 3), 90, dtype=np.uint8)
        box_a = [[100, 60], [220, 60], [220, 90], [100, 90]]
        box_b = [[100, 140], [220, 140], [220, 170], [100, 170]]
        box_c = [[100, 220], [220, 220], [220, 250], [100, 250]]
        ocr1 = [
            (box_a, '攻撃力アップ', 0.96),
            (box_b, '防御力アップ', 0.96),
            (box_c, '移動速度増加', 0.96),
        ]
        # 第 2 帧背景未变但 OCR 偶发漏检第 3 项
        ocr2 = [
            (box_a, '攻撃力アップ', 0.96),
            (box_b, '防御力アップ', 0.96),
        ]
        # 第 3 帧 box_a 略微抖动 2px，而第 2 项对齐边发生变化，第 3 项真变新文本
        box_a_jitter = [[101, 61], [218, 61], [218, 89], [101, 89]]
        box_b_shifted = [[100, 140], [280, 140], [280, 170], [100, 170]]
        ocr3 = [
            (box_a_jitter, '攻撃力アップ', 0.95),
            (box_b_shifted, '防御力アップ', 0.95),
            (box_c, '魔法耐性強化', 0.96),
        ]

        try:
            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_HAS_CACHE', False):
                emitted1 = []
                w1 = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame1
                )
                w1.result_ready.connect(lambda b, t, s: emitted1.append((b, t, dict(s))))
                with patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr1, 1.0)), \
                     patch('foxo.translation.translate_ai_chunk',
                           return_value=({0: '攻击力提升', 1: '防御力提升', 2: '移动速度提升'}, '')):
                    w1.run()
                self.assertEqual(len(emitted1), 3)
                orig_a_box, _t, orig_a_style = emitted1[0]

                batches2 = []
                w2 = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame1.copy()
                )
                w2.batch_start.connect(lambda n: batches2.append(n))
                with patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr2, 1.0)):
                    w2.run()
                self.assertEqual(batches2, [])
                self.assertGreaterEqual(worker_mod.get_stable_text_frames(), 1)

                emitted3 = []
                w3 = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame1.copy()
                )
                w3.result_ready.connect(lambda b, t, s: emitted3.append((b, t, dict(s))))
                with patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr3, 1.0)), \
                     patch('foxo.translation.translate_ai_chunk', return_value=({0: '魔法抗性强化'}, '')):
                    w3.run()
                a_items = [it for it in emitted3 if it[1] == '攻击力提升']
                self.assertEqual(len(a_items), 1)
                self.assertEqual(a_items[0][0], orig_a_box)
                self.assertEqual(a_items[0][2].get('align'), orig_a_style.get('align'))
                self.assertEqual(a_items[0][2].get('anchor_cx'), orig_a_style.get('anchor_cx'))
        finally:
            config['ai'] = orig_ai
            config['active_game_pack'] = orig_pack
            config['enable_incremental_ocr'] = orig_inc
            config['temporal_confirm_frames'] = orig_temp
            worker_mod.reset_dedup_state()

    def test_subtitle_typewriter_growth_retranslates_and_updates_inplace_without_fade_blink(self):
        """打字机字幕显着变长应重新翻译，覆盖层应在原地更新文本而不销毁或从 0 淡入闪烁"""
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import TranslationOverlay
        from foxo.worker import _match_prev_anchored_items, _normalize_ocr_text

        prev_anchored = [{
            'box': [[200, 900], [420, 900], [420, 930], [200, 930]],
            'x1': 200.0, 'y1': 900.0, 'x2': 420.0, 'y2': 930.0, 'w': 220.0, 'h': 30.0,
            'cx': 310.0, 'cy': 915.0,
            'text': '最初見たときは',
            'norm': _normalize_ocr_text('最初見たときは'),
            'translated': '一开始看到的时候',
            'style': {},
            'suppressed': False,
        }]
        grown = [(
            [[200, 900], [720, 900], [720, 930], [200, 930]],
            '最初見たときはほんとにびっくりしたよ',
        )]
        all_matched, matched_map = _match_prev_anchored_items(grown, prev_anchored)
        self.assertFalse(all_matched)
        self.assertNotIn(0, matched_map)

        app = QApplication.instance() or QApplication([])
        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)

            ov.begin_batch(1)
            ov.add_result([[200, 900], [420, 900], [420, 930], [200, 930]], '一开始看到的时候')
            ov.finish_batch()
            lbl1 = ov.labels[0]
            lbl1_id = id(lbl1)

            ov.begin_batch(1)
            ov.add_result(
                [[200, 900], [640, 900], [640, 930], [200, 930]],
                '一开始看到的时候真的吓了一跳呢',
            )
            ov.finish_batch()
            self.assertEqual(len(ov.labels), 1)
            self.assertEqual(id(ov.labels[0]), lbl1_id)
            self.assertEqual(ov.labels[0].text(), '一开始看到的时候真的吓了一跳呢')
            self.assertGreaterEqual(ov.labels[0].fadeOpacity, 0.99)
        finally:
            ov.hide_overlay()
            ov.close()

    def test_numeric_stat_change_not_swallowed_by_fuzzy_anchor(self):
        """属性数值变化不得被跨帧模糊锚定误认为抖动而吞掉"""
        from foxo.worker import _match_prev_anchored_items, _normalize_ocr_text

        prev_anchored = [{
            'box': [[100, 100], [280, 100], [280, 130], [100, 130]],
            'x1': 100.0, 'y1': 100.0, 'x2': 280.0, 'y2': 130.0, 'w': 180.0, 'h': 30.0,
            'cx': 190.0, 'cy': 115.0,
            'text': '攻撃力1200です',
            'norm': _normalize_ocr_text('攻撃力1200です'),
            'translated': '攻击力为1200',
            'style': {},
            'suppressed': False,
        }]
        changed = [([[100, 100], [280, 100], [280, 130], [100, 130]], '攻撃力1300です')]
        all_matched, matched_map = _match_prev_anchored_items(changed, prev_anchored)
        self.assertFalse(all_matched)
        self.assertEqual(matched_map, {})

    def test_overlay_begin_batch_never_leaks_zombie_labels_across_interrupted_batches(self):
        """未 finish_batch 的中断批次后再开新批次或发空批次，绝不得残留游离僵尸子标签"""
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import TranslationOverlay, _OverlayTextLabel

        app = QApplication.instance() or QApplication([])
        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)

            box1 = [[100, 100], [260, 100], [260, 130], [100, 130]]
            box2 = [[100, 200], [260, 200], [260, 230], [100, 230]]
            box3 = [[500, 500], [660, 500], [660, 530], [500, 530]]

            ov.begin_batch(2)
            ov.add_result(box1, '旧页第一项')
            ov.add_result(box2, '旧页第二项')
            ov.finish_batch()
            self.assertEqual(len(ov.findChildren(_OverlayTextLabel)), 2)

            # 模拟切页/刷新中断：prune_stale(keep_boxes=[box1]) 后未调 finish_batch，直接触发下一次 begin_batch
            ov.begin_batch(2)
            ov.prune_stale(keep_boxes=[box1])
            self.assertEqual(len(ov._stale_labels), 1)

            ov.begin_batch(1)
            ov.add_result(box3, '全新页面')
            ov.finish_batch()

            alive = ov.findChildren(_OverlayTextLabel)
            self.assertEqual([lbl.text() for lbl in alive], ['全新页面'])

            ov.begin_batch(0)
            self.assertEqual(ov.findChildren(_OverlayTextLabel), [])
        finally:
            ov.hide_overlay()
            ov.close()

    def test_retention_fast_path_low_score_falls_back_to_full_tiling_no_false_flash(self):
        """0.75x 快捷留存识别漏检未达阈值时，必须回退完整分片核验，避免误判切页引起闪屏"""
        from unittest.mock import patch
        from foxo import worker as worker_mod

        img_1080p = np.zeros((1080, 1920, 3), dtype=np.uint8)
        orig_texts = ['クエスト確認', 'スキル編成', '装備一覧', 'ターゲット詳細']
        fast_only = [([[100, 100], [240, 100], [240, 130], [100, 130]], 'クエスト確認', 0.95)]
        full_all = [
            ([[100, 100], [240, 100], [240, 130], [100, 130]], 'クエスト確認', 0.95),
            ([[100, 200], [240, 200], [240, 230], [100, 230]], 'スキル編成', 0.95),
            ([[100, 700], [240, 700], [240, 730], [100, 730]], '装備一覧', 0.95),
            ([[100, 820], [260, 820], [260, 850], [100, 850]], 'ターゲット詳細', 0.95),
        ]

        with patch.object(worker_mod, '_HAS_WINRT_OCR', True), \
             patch.object(worker_mod._winrt_ocr, 'recognize', return_value=fast_only) as mock_fast, \
             patch.object(worker_mod, '_run_winrt_with_tiling', return_value=full_all) as mock_tile:
            score = worker_mod._check_text_retention_winrt(
                img_1080p, orig_texts, 'ja', 'zh-CN', orig_boxes=None, min_retention=0.55
            )

        self.assertGreaterEqual(mock_fast.call_count, 1)
        self.assertEqual(mock_tile.call_count, 1)
        self.assertAlmostEqual(score, 1.0, places=3)

    def test_single_frame_drop_shield_does_not_freeze_vanished_text_on_static_page(self):
        """浅底细字真实消失不得被单帧漏检保护误留；触发 1 帧保护时须置空 prev_frame 防锁死"""
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod
        from foxo.config import config

        app = QApplication.instance() or QApplication([])
        worker_mod.reset_dedup_state()
        orig_ai = dict(config.get('ai') or {})
        orig_pack = config.get('active_game_pack')
        orig_inc = config.get('enable_incremental_ocr')
        orig_temp = config.get('temporal_confirm_frames')
        config['ai'] = {
            'base_url': 'https://api.openai.com/v1',
            'api_key': 'sk-test',
            'model': 'gpt-4o-mini',
        }
        config['active_game_pack'] = 'none'
        config['enable_incremental_ocr'] = False
        config['temporal_confirm_frames'] = 1

        box_a = [[100, 60], [220, 60], [220, 90], [100, 90]]
        box_b = [[100, 140], [220, 140], [220, 170], [100, 170]]
        box_c = [[100, 220], [220, 220], [220, 250], [100, 250]]
        frame1 = np.full((400, 600, 3), 240, dtype=np.uint8)
        # 在 box_c 区域绘制约 5% 像素细字笔画，第 2 帧抹除该细字（整体均值差小但局部变化超过 3%）
        frame1_with_stroke = frame1.copy()
        frame1_with_stroke[228:230, 105:210] = 60

        ocr_all = [
            (box_a, '攻撃力アップ', 0.96),
            (box_b, '防御力アップ', 0.96),
            (box_c, '移動速度増加', 0.96),
        ]
        ocr_ab = [
            (box_a, '攻撃力アップ', 0.96),
            (box_b, '防御力アップ', 0.96),
        ]

        try:
            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_HAS_CACHE', False):
                w1 = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame1_with_stroke
                )
                with patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr_all, 1.0)), \
                     patch('foxo.translation.translate_ai_chunk',
                           return_value=({0: '攻击力提升', 1: '防御力提升', 2: '移动速度提升'}, '')):
                    w1.run()
                self.assertEqual(len(worker_mod._state.last_anchored_items), 3)

                # frame1 (抹除 box_c 笔画)：不能再误触发单帧漏检保护，直接更新为仅剩 2 项
                w_vanished = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame1.copy()
                )
                with patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr_ab, 1.0)):
                    w_vanished.run()
                self.assertEqual(len(worker_mod._state.last_anchored_items), 2)

                # 同画面未变但 OCR 偶发漏掉 1 项：触发 1 帧保护时须清空 prev_frame 并发 recheck_needed
                rechecks = []
                w_glitch = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame1.copy()
                )
                w_glitch.recheck_needed.connect(lambda: rechecks.append(True))
                with patch.object(worker_mod, '_run_ocr_on_image', return_value=([ocr_ab[0]], 1.0)):
                    w_glitch.run()
                self.assertEqual(rechecks, [True])
                self.assertIsNone(worker_mod._state.prev_frame)
        finally:
            config['ai'] = orig_ai
            config['active_game_pack'] = orig_pack
            config['enable_incremental_ocr'] = orig_inc
            config['temporal_confirm_frames'] = orig_temp
            worker_mod.reset_dedup_state()

    def test_dirty_rect_skip_checks_anchored_box_stroke_change(self):
        """fast 档高块阈值下若已锚定浅底细字消失（块 MAD < 阈值），仍应检测笔画像素变化而不跳过 OCR"""
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod
        from foxo.config import config
        from foxo.dxgi_capture import compute_dirty_rects

        app = QApplication.instance() or QApplication([])
        worker_mod.reset_dedup_state()
        orig_ai = dict(config.get('ai') or {})
        orig_pack = config.get('active_game_pack')
        orig_inc = config.get('enable_incremental_ocr')
        orig_bs = config.get('dirty_block_size')
        orig_th = config.get('dirty_threshold')
        orig_temp = config.get('temporal_confirm_frames')
        config['ai'] = {
            'base_url': 'https://api.openai.com/v1',
            'api_key': 'sk-test',
            'model': 'gpt-4o-mini',
        }
        config['active_game_pack'] = 'none'
        config['enable_incremental_ocr'] = True
        config['dirty_block_size'] = 48
        config['dirty_threshold'] = 12
        config['temporal_confirm_frames'] = 1

        frame_plain = np.full((384, 384, 3), 240, dtype=np.uint8)
        frame_text = frame_plain.copy()
        # 2px 细暗字线条：48x48 块 MAD ≈ 6.7 < 12，但框内强变化像素占比 ≈ 7.6% >= 3%
        frame_text[58:60, 52:140] = 80
        self.assertEqual(compute_dirty_rects(frame_text, frame_plain, block_size=48, threshold=12), [])

        box_stroke = [[48, 48], [144, 48], [144, 72], [48, 72]]
        ocr_text = [(box_stroke, '閉じる', 0.96)]
        ocr_calls = []

        def _ocr_side(im, src_lang, mode, use_multi_scale=False):
            ocr_calls.append(len(ocr_calls))
            return (ocr_text if len(ocr_calls) == 1 else []), 1.0

        try:
            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_HAS_CACHE', False):
                w1 = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame_text
                )
                with patch.object(worker_mod, '_run_ocr_on_image', side_effect=_ocr_side), \
                     patch('foxo.translation.translate_ai_chunk', return_value=({0: '关闭'}, '')):
                    w1.run()

                w2 = worker_mod.TranslationWorker(
                    'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame_plain
                )
                with patch.object(worker_mod, '_run_ocr_on_image', side_effect=_ocr_side):
                    w2.run()

                self.assertEqual(len(ocr_calls), 2)
        finally:
            config['ai'] = orig_ai
            config['active_game_pack'] = orig_pack
            config['enable_incremental_ocr'] = orig_inc
            config['dirty_block_size'] = orig_bs
            config['dirty_threshold'] = orig_th
            config['temporal_confirm_frames'] = orig_temp
            worker_mod.reset_dedup_state()

    def test_clean_ocr_text_strips_icon_digits_but_preserves_real_counters(self):
        """OCR 行首图标误识数字/标点应被剥离，但合法量词与编号、词库词条须完整保留"""
        from foxo.worker import _clean_ocr_text

        self.assertEqual(_clean_ocr_text('9観測で獲得', 'ja'), '観測で獲得')
        self.assertEqual(_clean_ocr_text('0設定', 'ja'), '設定')
        self.assertEqual(_clean_ocr_text('4衣装', 'ja'), '衣装')
        self.assertEqual(_clean_ocr_text('・,ヘッドアクセサリー', 'ja'), 'ヘッドアクセサリー')
        self.assertEqual(_clean_ocr_text('-イベント', 'ja'), 'イベント')
        self.assertEqual(_clean_ocr_text(':イベント', 'ja'), 'イベント')
        self.assertEqual(_clean_ocr_text('：イベント', 'ja'), 'イベント')
        self.assertEqual(_clean_ocr_text('"イベント', 'ja'), 'イベント')
        self.assertEqual(_clean_ocr_text('●イベント', 'ja'), 'イベント')
        self.assertEqual(_clean_ocr_text('*農園本部', 'ja'), '農園本部')
        self.assertEqual(_clean_ocr_text('＊農園本部', 'ja'), '農園本部')
        self.assertEqual(_clean_ocr_text('報酬を獲得てきます9', 'ja'), '報酬を獲得てきます。')
        self.assertEqual(_clean_ocr_text('…続いて', 'ja'), '…続いて')

        for kept in [
            '1回観測',
            '7日間ログインボーナス',
            '2セット効果',
            '• 2点セット：攻撃力+10%',
            '"イベント"詳細',
            '5種類の異なるキボ',
            '◆農園本部◆',
            '01キボ小屋',
        ]:
            self.assertEqual(_clean_ocr_text(kept, 'ja'), kept)

    def test_ja_ctc_filter_blocks_simplified_chinese_in_jp_mode(self):
        """PP-OCRv5 日文识别应通过 CTC 掩码屏蔽纯简体字（如 术/值），切至 zh-CN 时正常保留"""
        import numpy as np
        from foxo.config import config
        from foxo.worker import _LangFilteredCTCDecode

        class _DummyDecode:
            def __init__(self, chars):
                self.character = chars

            def __call__(self, preds, return_word_box=False, **_kw):
                idx = preds.argmax(axis=2)[0]
                return [(''.join(self.character[int(i)] for i in idx if i > 0), 0.99)]

        chars = ['blank'] + [f'x{i}' for i in range(10000)] + ['术', 'ボ', '值', '偵']
        idx_shu = chars.index('术')
        idx_bo = chars.index('ボ')
        idx_zhi = chars.index('值')
        idx_zhen = chars.index('偵')

        preds = np.zeros((1, 2, len(chars)), dtype=np.float32)
        preds[0, 0, idx_shu] = 0.95
        preds[0, 0, idx_bo] = 0.80
        preds[0, 1, idx_zhi] = 0.92
        preds[0, 1, idx_zhen] = 0.78

        decoder = _LangFilteredCTCDecode(_DummyDecode(chars))
        orig_src = config.get('src_lang')
        try:
            config['src_lang'] = 'ja'
            self.assertEqual(decoder(preds)[0][0], 'ボ偵')

            config['src_lang'] = 'zh-CN'
            self.assertEqual(decoder(preds)[0][0], '术值')
        finally:
            config['src_lang'] = orig_src

    def test_merge_same_row_fragments_and_task_subitem_isolation(self):
        """同行碎片（如 る(19/20)）应先拼合再过滤，任务标题与缩进/圆点子目标不得误合并"""
        from foxo.worker import (
            _clean_ocr_text,
            _merge_same_row_fragments,
            _merge_lines_into_paragraphs,
            _strip_leading_geom_icon,
        )

        raw = [
            ([[49.0, 0.0], [238.0, 0.0], [238.0, 26.0], [49.0, 27.0]], '作業用のキボを派遣'),
            ([[66.0, 28.0], [408.0, 28.0], [408.0, 56.0], [66.0, 56.0]], '農園本部に作業用のキボを20体派遣す'),
            ([[395.0, 30.0], [495.0, 29.0], [495.0, 55.0], [395.0, 56.0]], 'る(19/20)'),
            ([[700.0, 28.0], [820.0, 28.0], [820.0, 56.0], [700.0, 56.0]], '右欄項目'),
        ]
        row_merged = _merge_same_row_fragments(raw, 'ja')
        self.assertEqual(
            [t for _, t in row_merged],
            ['作業用のキボを派遣', '農園本部に作業用のキボを20体派遣する(19/20)', '右欄項目'],
        )
        para_merged = _merge_lines_into_paragraphs(row_merged)
        self.assertEqual(
            [t for _, t, _ in para_merged],
            ['作業用のキボを派遣', '農園本部に作業用のキボを20体派遣する(19/20)', '右欄項目'],
        )

        # 带 ◆ 子目标在段落合并期间保留符号防误粘连，合并后再剥离单侧 ◆，对称 ◆農園本部◆ 保持完整
        bullet_lines = [
            ([[49.0, 0.0], [300.0, 0.0], [300.0, 26.0], [49.0, 26.0]],
             _clean_ocr_text('作業用のキボを派遣・三', 'ja', strip_leading_geom=False)),
            ([[49.0, 28.0], [495.0, 28.0], [495.0, 56.0], [49.0, 56.0]],
             _clean_ocr_text('◆農園本部に作業用のキボを20体派遣する(19/20)', 'ja', strip_leading_geom=False)),
        ]
        bullet_merged = _merge_lines_into_paragraphs(bullet_lines)
        self.assertEqual(
            [_strip_leading_geom_icon(t) for _, t, _ in bullet_merged],
            ['作業用のキボを派遣・三', '農園本部に作業用のキボを20体派遣する(19/20)'],
        )
        self.assertEqual(_strip_leading_geom_icon('◆農園本部◆'), '◆農園本部◆')

    def test_ocr_garbage_filter_rejects_zero_runs_hud_uid_and_single_char_noise(self):
        """连续 0000000、HUD 长 UID 及单字夹杂噪点应被拦截，合法含数字游戏词条须放行"""
        from foxo.worker import _is_untranslated_echo, _should_translate

        for junk in [
            '0000000',
            'は0000009',
            '・0 0・0の00000 00000',
            '320mS団D : 349937633580',
            '915360ー',
            '74を',
            '1ル',
            '0の0',
        ]:
            self.assertFalse(
                _should_translate(junk, 'ja', 'zh-CN'),
                f'Expected OCR garbage to be rejected: {junk}',
            )

        for valid in [
            '秘虹晶X1000',
            '攻撃力 +15%',
            '26円',
            '☆5アニマ',
            'キ在庫数/ 5000',
        ]:
            self.assertTrue(
                _should_translate(valid, 'ja', 'zh-CN'),
                f'Expected valid Japanese UI text to pass: {valid}',
            )

        self.assertTrue(_is_untranslated_echo('テスト', '0000000', 'ja', 'zh-CN'))
        self.assertFalse(_is_untranslated_echo('テスト', '100000', 'ja', 'zh-CN'))

    def test_winrt_trim_leading_icon_words_tightens_box(self):
        """WinRT 行首与正文分离的图标词元应被移除，真实数字+量词组合保持不变"""
        from types import SimpleNamespace
        from foxo.ocr_winrt import _trim_leading_icon_words

        w_icon = SimpleNamespace(
            text='9',
            bounding_rect=SimpleNamespace(x=100.0, y=200.0, width=16.0, height=20.0),
        )
        w_body = SimpleNamespace(
            text='観測で獲得',
            bounding_rect=SimpleNamespace(x=128.0, y=200.0, width=100.0, height=20.0),
        )
        trimmed = _trim_leading_icon_words([w_icon, w_body])
        self.assertEqual([w.text for w in trimmed], ['観測で獲得'])

        w_num = SimpleNamespace(
            text='1',
            bounding_rect=SimpleNamespace(x=100.0, y=200.0, width=12.0, height=20.0),
        )
        w_cnt = SimpleNamespace(
            text='回観測',
            bounding_rect=SimpleNamespace(x=124.0, y=200.0, width=60.0, height=20.0),
        )
        kept = _trim_leading_icon_words([w_num, w_cnt])
        self.assertEqual([w.text for w in kept], ['1', '回観測'])

    def test_split_dense_horizontal_box_splits_toolbar_and_preserves_sentences(self):
        """横向密集工具栏粘连框应按字符间距与边界精准拆分，正常句子与词库整句不得误拆"""
        from foxo.worker import _split_dense_horizontal_box

        def _mk_boxes(items):
            boxes = []
            chars = []
            for ch, x1, x2 in items:
                chars.append(ch)
                boxes.append([[x1, 70.0], [x2, 70.0], [x2, 92.0], [x1, 92.0]])
            return boxes, chars

        toolbar_items = [
            ('ク', 126.0, 141.0), ('エ', 143.0, 156.0), ('ス', 156.0, 170.0), ('ト', 171.0, 186.0),
            (' ', 188.0, 203.0),
            ('編', 203.0, 220.0), ('成', 220.0, 236.0),
            (' ', 249.0, 264.0),
            ('記', 265.0, 281.0), ('録', 285.0, 302.0),
            ('イ', 315.0, 330.0), ('ベ', 331.0, 344.0), ('ン', 344.0, 358.0), ('ト', 359.0, 375.0),
            ('漫', 383.0, 400.0), ('遊', 400.0, 416.0), ('記', 416.0, 432.0),
            (' ', 437.0, 452.0),
            ('観', 453.0, 469.0), ('測', 469.0, 486.0),
            (' ', 499.0, 514.0),
            ('活', 518.0, 535.0), ('躍', 535.0, 551.0),
            (' ', 564.0, 579.0),
            ('キ', 580.0, 596.0), ('ボ', 597.0, 612.0),
            (' ', 621.0, 635.0),
            ('キ', 635.0, 649.0), ('ャ', 650.0, 665.0), ('ラ', 670.0, 686.0),
        ]
        w_boxes, words = _mk_boxes(toolbar_items)
        full_box = [[124.0, 68.0], [688.0, 68.0], [688.0, 94.0], [124.0, 94.0]]
        parts = _split_dense_horizontal_box(
            full_box, ''.join(words), 0.90, w_boxes, words, src_lang='ja'
        )
        self.assertEqual(
            [p[1] for p in parts],
            ['クエスト', '編成', '記録', 'イベント', '漫遊記', '観測', '活躍', 'キボ', 'キャラ'],
        )
        self.assertTrue(all(p[3] for p in parts))

        # 正常含标点日语长句与属性增益短行不得误拆分
        sent_items = [
            ('こ', 100.0, 116.0), ('れ', 117.0, 133.0), ('は', 134.0, 150.0), ('、', 151.0, 159.0),
            ('テ', 173.0, 189.0), ('ス', 190.0, 206.0), ('ト', 207.0, 223.0), ('で', 224.0, 240.0),
            ('す', 241.0, 257.0), ('。', 258.0, 265.0),
        ]
        sw_boxes, s_words = _mk_boxes(sent_items)
        sent_box = [[98.0, 68.0], [268.0, 68.0], [268.0, 94.0], [98.0, 94.0]]
        sent_parts = _split_dense_horizontal_box(
            sent_box, ''.join(s_words), 0.96, sw_boxes, s_words, src_lang='ja'
        )
        self.assertEqual(len(sent_parts), 1)
        self.assertFalse(sent_parts[0][3])

        # 属性数值（攻撃力 +15%）与英文句不得按普通空格切碎
        stat_items = [
            ('攻', 100.0, 116.0), ('撃', 117.0, 133.0), ('力', 134.0, 150.0),
            (' ', 151.0, 158.0), ('+', 159.0, 168.0), ('1', 169.0, 178.0),
            ('5', 179.0, 188.0), ('%', 189.0, 201.0),
        ]
        st_boxes, st_words = _mk_boxes(stat_items)
        stat_parts = _split_dense_horizontal_box(
            [[98.0, 68.0], [204.0, 68.0], [204.0, 94.0], [98.0, 94.0]],
            ''.join(st_words), 0.95, st_boxes, st_words, src_lang='ja',
        )
        self.assertEqual(len(stat_parts), 1)

        # 单假名碎片保护：不得拆出孤立单假名「ラ」
        kana_guard_items = [
            ('キ', 100.0, 116.0), ('ャ', 117.0, 132.0), ('ラ', 142.0, 158.0),
        ]
        kg_boxes, kg_words = _mk_boxes(kana_guard_items)
        kg_parts = _split_dense_horizontal_box(
            [[98.0, 68.0], [160.0, 68.0], [160.0, 94.0], [98.0, 94.0]],
            ''.join(kg_words), 0.95, kg_boxes, kg_words, src_lang='ja',
        )
        self.assertEqual(len(kg_parts), 1)

    def test_merge_same_row_fragments_preserves_adjacent_ui_buttons(self):
        """同行紧邻按钮（クエスト/編成/記録/イベント/漫遊記）不得被误合，真实断行碎片仍应拼合"""
        from foxo.worker import _merge_same_row_fragments

        buttons = [
            ([[127.0, 71.0], [190.0, 71.0], [190.0, 89.0], [127.0, 89.0]], 'クエスト'),
            ([[202.0, 71.0], [242.0, 71.0], [242.0, 89.0], [202.0, 89.0]], '編成'),
            ([[268.0, 71.0], [306.0, 71.0], [306.0, 89.0], [268.0, 89.0]], '記録'),
            ([[318.0, 70.0], [378.0, 70.0], [378.0, 90.0], [318.0, 90.0]], 'イベント'),
            ([[386.0, 70.0], [442.0, 70.0], [442.0, 90.0], [386.0, 90.0]], '漫遊記'),
        ]
        merged = _merge_same_row_fragments(buttons, 'ja')
        ordered = [t for _, t in sorted(merged, key=lambda it: it[0][0][0])]
        self.assertEqual(ordered, ['クエスト', '編成', '記録', 'イベント', '漫遊記'])

    def test_right_aligned_keybind_menu_isolated_and_aligned_right(self):
        """右对齐快捷键菜单不得跨行误合、不得吞并右侧键帽，且全列正确推断右对齐"""
        from foxo.worker import (
            _infer_box_alignments,
            _merge_lines_into_paragraphs,
            _merge_same_row_fragments,
            _split_dense_horizontal_box,
        )

        # 1. 同行碎片：括号修饰「（長押し）」应拼合，独立键帽 G / 方形误识 2 与紧邻词库按钮不得合并
        row_items = [
            ([[24.7, 68.7], [130.3, 68.7], [130.3, 84.3], [24.7, 84.3]], 'マウント管理'),
            ([[135.9, 68.1], [207.1, 68.1], [207.1, 85.9], [135.9, 85.9]], '（長押し）'),
            ([[50.4, 98.7], [217.1, 98.7], [217.1, 125.3], [50.4, 125.3]], 'キボとスターリンク'),
            ([[223.0, 99.0], [254.0, 99.0], [254.0, 125.0], [223.0, 125.0]], 'G'),
            ([[125.1, 176.3], [220.4, 176.3], [220.4, 200.7], [125.1, 200.7]], 'キボを召喚'),
            ([[224.2, 175.8], [259.2, 175.8], [259.2, 198.9], [224.2, 198.9]], '2'),
            ([[282.8, 60.0], [343.2, 60.0], [343.2, 81.3], [282.8, 81.3]], '漫遊記'),
            ([[348.0, 62.9], [402.0, 62.9], [402.0, 79.6], [348.0, 79.6]], '観測'),
        ]
        row_merged = _merge_same_row_fragments(row_items, 'ja')
        row_texts = [t for _, t in row_merged]
        self.assertIn('マウント管理（長押し）', row_texts)
        self.assertIn('キボとスターリンク', row_texts)
        self.assertIn('キボを召喚', row_texts)
        self.assertIn('漫遊記', row_texts)
        self.assertIn('観測', row_texts)
        self.assertNotIn('キボとスターリンクG', row_texts)
        self.assertNotIn('キボを召喚2', row_texts)

        # 2. 单框粘连行尾键帽 [G] 剥离 & 两段密集工具栏二次拆出 イベント | 漫遊記
        keycap_tokens = [
            ('キ', 50.0, 66.0), ('ボ', 67.0, 83.0), ('と', 84.0, 100.0), ('ス', 101.0, 117.0),
            ('タ', 118.0, 134.0), ('ー', 135.0, 150.0), ('リ', 151.0, 166.0), ('ン', 167.0, 182.0),
            ('ク', 183.0, 199.0), ('G', 222.0, 238.0),
        ]
        kw_boxes = [[[x1, 100.0], [x2, 100.0], [x2, 124.0], [x1, 124.0]] for _, x1, x2 in keycap_tokens]
        k_words = [c for c, _, _ in keycap_tokens]
        k_parts = _split_dense_horizontal_box(
            [[48.0, 98.0], [242.0, 98.0], [242.0, 126.0], [48.0, 126.0]],
            ''.join(k_words), 0.94, kw_boxes, k_words, src_lang='ja',
        )
        self.assertEqual([p[1] for p in k_parts], ['キボとスターリンク', 'G'])

        two_seg_tokens = [
            ('記', 168.0, 186.0), ('録', 186.0, 205.0),
            ('イ', 221.0, 235.0), ('ベ', 235.0, 249.0), ('ン', 249.0, 263.0), ('ト', 263.0, 277.0),
            ('漫', 284.0, 303.0), ('遊', 303.0, 322.0), ('記', 322.0, 340.0),
        ]
        tw_boxes = [[[x1, 60.0], [x2, 60.0], [x2, 82.0], [x1, 82.0]] for _, x1, x2 in two_seg_tokens]
        t_words = [c for c, _, _ in two_seg_tokens]
        t_parts = _split_dense_horizontal_box(
            [[166.0, 58.0], [342.0, 58.0], [342.0, 84.0], [166.0, 84.0]],
            ''.join(t_words), 0.95, tw_boxes, t_words, src_lang='ja',
        )
        self.assertEqual([p[1] for p in t_parts], ['記録', 'イベント', '漫遊記'])

        # 3. 1440p 下 5 行右对齐 HUD 菜单不得合并，且全部推断为 right 对齐
        menu_1440p = [
            ([[124.9, 24.7], [223.1, 24.7], [223.1, 51.3], [124.9, 51.3]], 'キボに乗る'),
            ([[17.0, 60.9], [215.0, 60.9], [215.0, 89.1], [17.0, 89.1]], 'マウント管理（長押し）'),
            ([[50.9, 100.7], [217.1, 100.7], [217.1, 127.3], [50.9, 127.3]], 'キボとスターリンク'),
            ([[140.7, 138.4], [219.3, 138.4], [219.3, 163.6], [140.7, 163.6]], 'エモート'),
            ([[123.4, 171.5], [224.6, 171.5], [224.6, 202.5], [123.4, 202.5]], 'キボを召喚'),
        ]
        para_merged = _merge_lines_into_paragraphs(menu_1440p)
        self.assertEqual(
            [t for _, t, _ in para_merged],
            ['キボに乗る', 'マウント管理（長押し）', 'キボとスターリンク', 'エモート', 'キボを召喚'],
        )
        aligns = _infer_box_alignments([(b, t) for b, t, _ in para_merged])
        self.assertEqual([a['align'] for a in aligns], ['right'] * 5)

    def test_dml_bucket_ctc_calibration_and_rerec_second_pass_split(self):
        """DirectML 分桶填充应校准 max_wh_ratio 消除 CTC 字框左漂，重识别恢复出多词时应二次拆分"""
        from foxo.worker import (
            _BucketGroupedTextRec,
            _expand_rapidocr_boxes_with_split,
            _run_dml_bucketed_rec,
        )

        # 1. 验证 _BucketGroupedTextRec 校准 eff_max_wh_ratio
        captured_kwargs = []

        class _FakeDmlSess:
            active_provider = 'DmlExecutionProvider'

            def __init__(self):
                self._last_bucket_meta = None

            def run(self, out_names, feed_dict):
                arr = next(iter(feed_dict.values()))
                n, _, _, w = arr.shape
                return [np.ones((n, w // 8, 16), dtype=np.float32)]

            def __call__(self, inp):
                meta = {}
                res = _run_dml_bucketed_rec(self, ['x'], ['y'], inp, meta_out=meta)
                self._last_bucket_meta = meta
                return res

        class _FakeInnerRec:
            rec_image_shape = (3, 48, 320)

            def __init__(self):
                self.session = _FakeDmlSess()

            def resize_norm_img(self, img, max_wh_ratio):
                img_w = int(48 * max_wh_ratio)
                return np.zeros((3, 48, img_w), dtype=np.float32)

            def postprocess_op(self, preds, return_word_box=False, **kwargs):
                captured_kwargs.append((preds.shape[1], kwargs['max_wh_ratio'], kwargs['wh_ratio_list']))
                return [('dummy', 0.99, [preds.shape[1] * (kwargs['wh_ratio_list'][0] / kwargs['max_wh_ratio'])])]

        grouped = _BucketGroupedTextRec(_FakeInnerRec())
        wide_crop = np.zeros((28, 580, 3), dtype=np.uint8)
        res, _ = grouped([wide_crop], return_word_box=True)
        t_keep, eff_ratio, whs = captured_kwargs[0]
        # 580/28 * 48 = 994.286 px -> stride 8 -> 精确 col_num = 124.2857（而非未校准的 127.0）
        self.assertEqual(t_keep, 127)
        self.assertAlmostEqual(res[0][2][0], (580.0 / 28.0) * 48.0 / 8.0, places=2)
        self.assertGreater(eff_ratio, whs[0])

        # 2. 验证 _expand_rapidocr_boxes_with_split 对重识别恢复出的多按钮二次拆分
        class _FakeOcrModel:
            def get_crop_img_list(self, img, boxes):
                return [np.zeros((28, max(8, int(b[1][0] - b[0][0])), 3), dtype=np.uint8) for b in boxes]

            def text_rec(self, crops, return_word_box=False):
                # 二次重识别返回 word_box 标志与完整恢复的「キボキャラ」
                assert return_word_box is True
                out = []
                for c in crops:
                    if c.shape[1] > 100:
                        out.append(('キボキャラ', 0.99, 'rerec_kibo_chara'))
                    else:
                        out.append(('活躍', 0.99, 'rerec_katsuyaku'))
                return out, 0.01

            def cal_rec_boxes(self, crops, boxes, recs):
                tag = recs[0][2]
                if tag == 'pass1':
                    words = ['活', '躍', ' ', 'キ', 'ボ', ' ', 'ラ']
                    xs = [(416, 433), (434, 451), (462, 478), (480, 496), (498, 514), (517, 533), (567, 583)]
                    wbs = [[[x1, 58], [x2, 58], [x2, 86], [x1, 86]] for x1, x2 in xs]
                    return [(recs[0][0], recs[0][1], wbs, words, [0.95] * len(words))]
                if tag == 'rerec_kibo_chara':
                    words = ['キ', 'ボ', 'キ', 'ャ', 'ラ']
                    xs = [(486, 504), (504, 523), (542, 560), (560, 579), (579, 598)]
                    wbs = [[[x1, 58], [x2, 58], [x2, 86], [x1, 86]] for x1, x2 in xs]
                    return [('キボキャラ', 0.99, wbs, words, [0.99] * 5)]
                words = ['活', '躍']
                xs = [(416, 433), (434, 451)]
                wbs = [[[x1, 58], [x2, 58], [x2, 86], [x1, 86]] for x1, x2 in xs]
                return [('活躍', 0.99, wbs, words, [0.99] * 2)]

        dt_box = np.array([[412.0, 58.0], [605.0, 58.0], [605.0, 86.0], [412.0, 86.0]], dtype=np.float32)
        expanded = _expand_rapidocr_boxes_with_split(
            _FakeOcrModel(),
            np.zeros((140, 680, 3), dtype=np.uint8),
            [dt_box],
            [('活躍 キボ ラ', 0.90, 'pass1')],
            0.45,
            src_lang='ja',
        )
        self.assertEqual([it[1] for it in expanded], ['活躍', 'キボ', 'キャラ'])

    def test_winrt_split_ocr_line_words_separates_dense_toolbar(self):
        """WinRT 整行词元列表应按水平间距拆分成独立工具栏标签，正常句子保持完整"""
        from types import SimpleNamespace
        from foxo.ocr_winrt import _split_ocr_line_words, _join_ocr_words

        def _w(t, x1, x2, y=71.0, h=17.0):
            return SimpleNamespace(
                text=t,
                bounding_rect=SimpleNamespace(x=x1, y=y, width=x2 - x1, height=h),
            )

        words = [
            _w('ク', 128.0, 141.0), _w('エ', 143.0, 158.0), _w('ス', 160.0, 174.0), _w('ト', 179.0, 190.0),
            _w('編', 205.0, 222.0), _w('成', 223.0, 240.0),
            _w('記', 269.0, 286.0), _w('録', 287.0, 305.0),
            _w('イ', 319.0, 334.0), _w('へ', 335.0, 351.0), _w('ン', 352.0, 366.0), _w('ト', 371.0, 382.0),
            _w('漫', 388.0, 405.0), _w('遊', 406.0, 424.0), _w('記', 424.0, 441.0),
            _w('観', 461.0, 478.0), _w('測', 479.0, 496.0),
            _w('活', 525.0, 542.0), _w('躍', 543.0, 561.0),
            _w('キ', 589.0, 606.0), _w('ボ', 608.0, 625.0),
            _w('キ', 644.0, 661.0), _w('ャ', 664.0, 677.0), _w('ラ', 681.0, 696.0),
        ]
        groups = _split_ocr_line_words(words)
        self.assertEqual(
            [_join_ocr_words(g) for g in groups],
            ['クエスト', '編成', '記録', 'イへント', '漫遊記', '観測', '活躍', 'キボ', 'キャラ'],
        )

        # 正常英语句子不得按单词空格拆分
        en_words = [
            _w('Press', 100.0, 145.0), _w('any', 152.0, 180.0), _w('key', 187.0, 214.0),
        ]
        en_groups = _split_ocr_line_words(en_words)
        self.assertEqual([_join_ocr_words(g) for g in en_groups], ['Press any key'])

    def test_anchored_match_blocks_subbox_stealing_merged_wide_box(self):
        """上一帧合并宽框在下帧拆成多个子框时，子框不得通过包含度复用旧合并译文并撑大撞框"""
        from foxo.worker import _match_prev_anchored_items, _normalize_ocr_text

        prev_merged = [{
            'box': [[265, 70], [490, 70], [490, 90], [265, 90]],
            'x1': 265.0, 'y1': 70.0, 'x2': 490.0, 'y2': 90.0, 'w': 225.0, 'h': 20.0,
            'cx': 377.5, 'cy': 80.0,
            'text': '記録イベント漫遊記観測',
            'norm': _normalize_ocr_text('記録イベント漫遊記観測'),
            'translated': '记录活动漫游记观测',
            'style': {},
            'suppressed': False,
        }]
        split_cur = [
            ([[265, 70], [303, 70], [303, 90], [265, 90]], '記録'),
            ([[314, 70], [377, 70], [377, 90], [314, 90]], 'イベント'),
            ([[382, 70], [435, 70], [435, 90], [382, 90]], '漫遊記'),
            ([[452, 70], [488, 70], [488, 90], [452, 90]], '観測'),
        ]
        all_matched, matched_map = _match_prev_anchored_items(split_cur, prev_merged)
        self.assertFalse(all_matched)
        self.assertEqual(matched_map, {})


class TestTranslationTestDialogAndCentering(unittest.TestCase):
    def test_translation_test_dialog_displays_live_ttft_speed_and_retests(self):
        """测试弹窗应立即显示实时首字延迟、Token 速度与译文，且重复测试不触发 QThread 已销毁异常"""
        import time
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from foxo.config import config
        from foxo.ui.settings_window import SettingsWindow, _TranslationTestDialog

        app = QApplication.instance() or QApplication([])
        orig_src = config.get('translation_source')
        orig_ai = dict(config.get('ai') or {})
        win = None
        dlg = None
        try:
            config['translation_source'] = 'ai'
            config['ai'] = {
                'base_url': 'https://api.openai.com/v1',
                'api_key': 'sk-test',
                'model': 'gpt-4o-mini',
            }
            with patch.object(SettingsWindow, '_preload_ocr'), \
                 patch.object(SettingsWindow, '_init_global_hotkeys'):
                win = SettingsWindow()
            win.setAttribute(Qt.WA_DontShowOnScreen, True)

            def _fake_chunk(batch, sys_prompt, src='ja', dest='zh-CN', api_key='', base_url='',
                            model='', metrics_out=None, on_item=None, cancel_event=None,
                            include_usage=False, on_first_token=None, on_delta=None):
                if on_first_token is not None:
                    on_first_token(320)
                time.sleep(0.02)
                if isinstance(metrics_out, dict):
                    metrics_out.update({
                        'model': model,
                        'ttft_ms': 320,
                        'total_ms': 820,
                        'output_tokens': 21,
                        'tokens_per_sec': 40.0,
                        'tokens_estimated': False,
                        'is_stream': True,
                    })
                return {0: '魔法攻击力提升15%，技能冷却时间缩短10秒。'}, ''

            dlg = _TranslationTestDialog(
                parent=win.settings_panel,
                provider='ai',
                retiring_threads=win.settings_panel._retiring_threads,
            )
            dlg.ai_latency.connect(win.on_ai_latency)

            with patch('foxo.translation.translate_ai_chunk', side_effect=_fake_chunk):
                for _attempt in range(2):
                    dlg.start_test()
                    deadline = time.monotonic() + 3.0
                    while dlg._running and time.monotonic() < deadline:
                        app.processEvents()
                        time.sleep(0.01)
                    # 清空 finished/deleteLater 队列，确保第二轮验证已清理线程引用不报 RuntimeError
                    for _ in range(10):
                        app.processEvents()
                        time.sleep(0.005)
                    self.assertFalse(dlg._running)
                    self.assertEqual(dlg.ttft_value_label.text(), '320ms')
                    self.assertEqual(dlg.speed_value_label.text(), '40.0 tok/s')
                    self.assertIn('21 tok', dlg.speed_sub_label.text())
                    self.assertEqual(dlg.total_value_label.text(), '820ms')
                    self.assertIn('魔法攻击力提升15%', dlg.result_label.text())
                    self.assertIn('320ms', win.ttft_label.text())
        finally:
            if dlg is not None:
                dlg.close()
            if win is not None:
                win.close()
            config['translation_source'] = orig_src
            config['ai'] = orig_ai

    def test_settings_panel_test_translation_cancels_cleanly_on_early_close(self):
        """点击测试后立即弹窗，请求未结束前关闭弹窗应取消线程并安全退出"""
        import time
        from unittest.mock import patch
        from PySide6.QtCore import Qt, QTimer
        from PySide6.QtWidgets import QApplication
        from foxo.config import config
        from foxo.ui.settings_window import SettingsWindow

        app = QApplication.instance() or QApplication([])
        orig_src = config.get('translation_source')
        orig_ai = dict(config.get('ai') or {})
        win = None
        try:
            config['translation_source'] = 'ai'
            config['ai'] = {
                'base_url': 'https://api.openai.com/v1',
                'api_key': 'sk-test',
                'model': 'gpt-4o-mini',
            }
            with patch.object(SettingsWindow, '_preload_ocr'), \
                 patch.object(SettingsWindow, '_init_global_hotkeys'):
                win = SettingsWindow()
            win.setAttribute(Qt.WA_DontShowOnScreen, True)

            cancelled_seen = []

            def _blocking_chunk(batch, sys_prompt, src='ja', dest='zh-CN', api_key='', base_url='',
                                model='', metrics_out=None, on_item=None, cancel_event=None,
                                include_usage=False, on_first_token=None, on_delta=None):
                if cancel_event is not None:
                    cancel_event.wait(2.0)
                    cancelled_seen.append(cancel_event.is_set())
                return {}, ''

            def _close_soon():
                dlg = getattr(win.settings_panel, '_test_dialog', None)
                if dlg is not None:
                    dlg.reject()

            QTimer.singleShot(80, _close_soon)
            with patch('foxo.translation.translate_ai_chunk', side_effect=_blocking_chunk):
                win.settings_panel._test_translation()
            win.settings_panel.wait_threads(2000)
            self.assertEqual(cancelled_seen, [True])
        finally:
            if win is not None:
                win.close()
            config['translation_source'] = orig_src
            config['ai'] = orig_ai

    def test_show_foxo_message_box_centers_on_top_level_window(self):
        """子控件调用 show_foxo_message_box 时应基于顶层窗口居中定位而非局部坐标"""
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QWidget, QMessageBox
        from foxo.ui.widgets import FoxoMessageDialog, show_foxo_message_box

        app = QApplication.instance() or QApplication([])
        top = QWidget()
        top.setAttribute(Qt.WA_DontShowOnScreen, True)
        top.setGeometry(320, 240, 700, 500)
        child = QWidget(top)
        child.setGeometry(0, 0, 120, 80)
        moved_to = []
        try:
            orig_move = FoxoMessageDialog.move

            def _capture_move(dlg_self, *args):
                if len(args) == 2:
                    moved_to.append((args[0], args[1]))
                return orig_move(dlg_self, *args)

            with patch.object(FoxoMessageDialog, 'move', _capture_move), \
                 patch.object(FoxoMessageDialog, 'exec', return_value=QMessageBox.Ok):
                show_foxo_message_box(child, QMessageBox.Information, '标题', '正文内容')

            self.assertTrue(moved_to)
            mx, my = moved_to[-1]
            # 顶层窗口中心 (670, 490)，远大于局部子控件中心 (60, 40)
            self.assertGreater(mx, 250)
            self.assertGreater(my, 200)
        finally:
            top.close()


class TestDirectMlJapaneseOcrAndBoundedAiConcurrency(unittest.TestCase):
    def test_ocr_models_path_resolution_and_mirror_fallback_download(self):
        import os
        import tempfile
        from unittest.mock import MagicMock, patch
        from foxo import ocr_models

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.object(ocr_models._config_mod, 'OCR_MODELS_DIR', tmpdir), \
                 patch.object(ocr_models._config_mod, 'BUNDLE_DIR', tmpdir):
                self.assertFalse(ocr_models.is_japan_rec_model_ready())
                self.assertEqual(ocr_models.get_japan_rec_model_paths(), (None, None))

                fail_resp = MagicMock()
                fail_resp.status_code = 503
                onnx_payload = b'O' * (ocr_models.JAPAN_REC_MIN_BYTES + 10)
                dict_payload = 'あ\nい\nう\n'.encode('utf-8') * 30

                onnx_resp = MagicMock()
                onnx_resp.status_code = 200
                onnx_resp.headers = {'content-length': str(len(onnx_payload))}
                onnx_resp.iter_content.return_value = [onnx_payload[:600000], onnx_payload[600000:]]

                dict_resp = MagicMock()
                dict_resp.status_code = 200
                dict_resp.headers = {'content-length': str(len(dict_payload))}
                dict_resp.iter_content.return_value = [dict_payload]

                with patch('foxo.ocr_models.requests.get', side_effect=[fail_resp, onnx_resp, dict_resp]):
                    p_onnx, p_dict = ocr_models.download_japan_rec_model()

                self.assertTrue(os.path.isfile(p_onnx))
                self.assertTrue(os.path.isfile(p_dict))
                self.assertEqual(os.path.basename(p_onnx), ocr_models.PPOCR_V5_REC_ONNX_NAME)
                self.assertEqual(os.path.basename(p_dict), ocr_models.PPOCR_V5_DICT_NAME)
                self.assertFalse(os.path.exists(p_onnx + '.tmp'))
                self.assertTrue(ocr_models.is_japan_rec_model_ready())
                self.assertEqual(ocr_models.get_active_ocr_model_version(), 'v5')
                self.assertEqual(ocr_models.get_japan_rec_model_paths(), (p_onnx, p_dict))

    def test_ocr_models_resolves_from_bundle_dir_and_prefers_user_dir(self):
        import os
        import tempfile
        from unittest.mock import patch
        from foxo import ocr_models

        with tempfile.TemporaryDirectory() as user_dir, tempfile.TemporaryDirectory() as bundle_root:
            bundle_ocr_dir = os.path.join(bundle_root, 'models', 'ocr')
            os.makedirs(bundle_ocr_dir, exist_ok=True)
            # 内置仅放 v4 模型时可正常回退识别为 v4
            bundle_onnx = os.path.join(bundle_ocr_dir, ocr_models.JAPAN_REC_ONNX_NAME)
            bundle_dict = os.path.join(bundle_ocr_dir, ocr_models.JAPAN_REC_DICT_NAME)
            with open(bundle_onnx, 'wb') as f:
                f.write(b'B' * (ocr_models.JAPAN_REC_MIN_BYTES + 16))
            with open(bundle_dict, 'w', encoding='utf-8') as f:
                f.write('あ\nい\nう\n')

            with patch.object(ocr_models._config_mod, 'OCR_MODELS_DIR', user_dir), \
                 patch.object(ocr_models._config_mod, 'BUNDLE_DIR', bundle_root):
                self.assertTrue(ocr_models.is_japan_rec_model_ready())
                self.assertEqual(ocr_models.get_active_ocr_model_version(), 'v4')
                self.assertEqual(ocr_models.get_japan_rec_model_paths(), (bundle_onnx, bundle_dict))

                # 用户目录写入 PP-OCRv5 模型后应优先于内置 v4
                user_onnx = os.path.join(user_dir, ocr_models.PPOCR_V5_REC_ONNX_NAME)
                user_dict = os.path.join(user_dir, ocr_models.PPOCR_V5_DICT_NAME)
                with open(user_onnx, 'wb') as f:
                    f.write(b'U' * (ocr_models.JAPAN_REC_MIN_BYTES + 16))
                with open(user_dict, 'w', encoding='utf-8') as f:
                    f.write('え\nお\n')

                self.assertEqual(ocr_models.get_active_ocr_model_version(), 'v5')
                self.assertEqual(ocr_models.get_japan_rec_model_paths(), (user_onnx, user_dict))

    def test_foxo_spec_bundles_ocr_models_and_excludes_cache_db(self):
        import os

        spec_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'foxo.spec')
        with open(spec_path, 'r', encoding='utf-8') as f:
            spec_text = f.read()

        self.assertIn('ch_PP-OCRv5_rec_mobile.onnx', spec_text)
        self.assertIn('ch_PP-OCRv5_det_mobile.onnx', spec_text)
        self.assertIn('ppocrv5_dict.txt', spec_text)
        self.assertIn('_RAPIDOCR_EXCLUDED_V4_MODELS', spec_text)
        self.assertIn('ch_PP-OCRv4_det_infer.onnx', spec_text)
        self.assertIn('ch_PP-OCRv4_rec_infer.onnx', spec_text)
        self.assertIn('ocr_model_files', spec_text)
        self.assertIn("if _fname.endswith('.json'):", spec_text)
        self.assertIn('COLLECT(', spec_text)
        self.assertIn('opencv_videoio_ffmpeg', spec_text)
        self.assertIn('opengl32sw.dll', spec_text)

    def test_should_use_winrt_auto_prefers_directml_jp_model_and_falls_back(self):
        from unittest.mock import patch
        from foxo import worker as worker_mod
        from foxo.config import config

        orig_engine = config.get('ocr_engine')
        orig_dml = config.get('use_directml')
        orig_jp = config.get('ocr_rapid_jp_model')
        try:
            config['ocr_engine'] = 'auto'
            config['use_directml'] = True
            config['ocr_rapid_jp_model'] = True

            with patch.object(worker_mod, '_HAS_WINRT_OCR', True), \
                 patch.object(worker_mod._winrt_ocr, 'has_language', return_value=True), \
                 patch.object(worker_mod, 'is_directml_available', return_value=True), \
                 patch.object(worker_mod, 'is_japan_rec_model_ready', return_value=True):
                self.assertFalse(worker_mod._should_use_winrt('ja'))
                # 用户显式强制 WinRT 时仍走 WinRT
                config['ocr_engine'] = 'winrt'
                self.assertTrue(worker_mod._should_use_winrt('ja'))
                # 切回 auto 后关闭 DirectML -> 自动回退 WinRT
                config['ocr_engine'] = 'auto'
                config['use_directml'] = False
                self.assertTrue(worker_mod._should_use_winrt('ja'))
                # 显式指定 RapidOCR -> 始终返回 False
                config['ocr_engine'] = 'rapidocr'
                self.assertFalse(worker_mod._should_use_winrt('ja'))
        finally:
            config['ocr_engine'] = orig_engine
            config['use_directml'] = orig_dml
            config['ocr_rapid_jp_model'] = orig_jp

    def test_get_ocr_passes_japan_model_and_rebuilds_on_config_toggle(self):
        from unittest.mock import MagicMock, patch
        import rapidocr_onnxruntime
        from foxo import worker as worker_mod
        from foxo.config import config

        orig_dml = config.get('use_directml')
        orig_jp = config.get('ocr_rapid_jp_model')
        calls = []

        def _fake_rapid(**kwargs):
            calls.append(dict(kwargs))
            m = MagicMock()
            m.text_rec = MagicMock()
            return m

        try:
            worker_mod.reset_ocr_engine()
            config['use_directml'] = True
            config['ocr_rapid_jp_model'] = True
            with patch.object(rapidocr_onnxruntime, 'RapidOCR', side_effect=_fake_rapid), \
                 patch.object(worker_mod, 'is_directml_available', return_value=True), \
                 patch.object(worker_mod, 'get_v5_det_model_path', return_value='/tmp/v5_det.onnx'), \
                 patch.object(worker_mod, 'get_japan_rec_model_paths', return_value=('/tmp/jp.onnx', '/tmp/jp.txt')):
                m1 = worker_mod._get_ocr()
                m2 = worker_mod._get_ocr()
                self.assertIs(m1, m2)
                self.assertEqual(len(calls), 1)
                self.assertIs(calls[0]['use_cls'], False)
                self.assertEqual(calls[0]['det_model_path'], '/tmp/v5_det.onnx')
                self.assertEqual(calls[0]['rec_model_path'], '/tmp/jp.onnx')
                self.assertEqual(calls[0]['rec_keys_path'], '/tmp/jp.txt')
                self.assertEqual(m1.text_rec.rec_batch_num, 8)

                # 切换 DirectML 开关后应重建引擎并调整 batch_num
                config['use_directml'] = False
                m3 = worker_mod._get_ocr()
                self.assertIsNot(m3, m1)
                self.assertEqual(len(calls), 2)
                self.assertEqual(m3.text_rec.rec_batch_num, 32)
        finally:
            worker_mod.reset_ocr_engine()
            config['use_directml'] = orig_dml
            config['ocr_rapid_jp_model'] = orig_jp

    def test_get_ocr_forces_v5_when_bundled_v4_excluded(self):
        from unittest.mock import MagicMock, patch
        import rapidocr_onnxruntime
        from foxo import worker as worker_mod
        from foxo.config import config

        orig_dml = config.get('use_directml')
        orig_jp = config.get('ocr_rapid_jp_model')
        calls = []

        def _fake_rapid(**kwargs):
            calls.append(dict(kwargs))
            m = MagicMock()
            m.text_rec = MagicMock()
            return m

        try:
            worker_mod.reset_ocr_engine()
            config['use_directml'] = False
            config['ocr_rapid_jp_model'] = False
            with patch.object(rapidocr_onnxruntime, 'RapidOCR', side_effect=_fake_rapid), \
                 patch.object(worker_mod, '_has_bundled_rapidocr_v4_models', return_value=False), \
                 patch.object(worker_mod, 'get_v5_det_model_path', return_value='/tmp/v5_det.onnx'), \
                 patch.object(worker_mod, 'get_japan_rec_model_paths', return_value=('/tmp/v5_rec.onnx', '/tmp/v5_dict.txt')):
                worker_mod._get_ocr()
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0].get('det_model_path'), '/tmp/v5_det.onnx')
                self.assertEqual(calls[0].get('rec_model_path'), '/tmp/v5_rec.onnx')
                self.assertEqual(calls[0].get('rec_keys_path'), '/tmp/v5_dict.txt')
        finally:
            worker_mod.reset_ocr_engine()
            config['use_directml'] = orig_dml
            config['ocr_rapid_jp_model'] = orig_jp

    def test_worker_ai_bounded_concurrency_caps_inflight_requests(self):
        import threading
        import time
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod
        from foxo.config import config

        app = QApplication.instance() or QApplication([])
        worker_mod.reset_dedup_state()
        orig_ai = dict(config.get('ai') or {})
        orig_pack = config.get('active_game_pack')
        orig_turbo = config.get('ai_turbo_concurrency')
        orig_max_c = config.get('ai_max_concurrency')
        orig_csize = config.get('ai_turbo_chunk_size')
        orig_temp = config.get('temporal_confirm_frames')
        orig_inc = config.get('enable_incremental_ocr')

        config['ai'] = {
            'base_url': 'https://api.deepseek.com/v1',
            'api_key': 'sk-test',
            'model': 'deepseek-flash',
        }
        config['active_game_pack'] = 'none'
        config['ai_turbo_concurrency'] = True
        config['ai_max_concurrency'] = 2
        config['ai_turbo_chunk_size'] = 1
        config['temporal_confirm_frames'] = 1
        config['enable_incremental_ocr'] = False

        ocr_res = [
            ([[100, 20 + i * 110], [280, 20 + i * 110], [280, 50 + i * 110], [100, 50 + i * 110]], f'アイテム名称{i}', 0.96)
            for i in range(5)
        ]
        frame = np.full((600, 600, 3), 50, dtype=np.uint8)
        lock = threading.Lock()
        inflight = [0]
        peak_inflight = [0]

        def _fake_chunk(batch, *_a, **_kw):
            with lock:
                inflight[0] += 1
                peak_inflight[0] = max(peak_inflight[0], inflight[0])
            time.sleep(0.04)
            with lock:
                inflight[0] -= 1
            return {orig_idx: f'道具{orig_idx}' for orig_idx, _ in batch}, ''

        emitted = []
        w = worker_mod.TranslationWorker(
            'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame
        )
        w.result_ready.connect(lambda _b, t, _s: emitted.append(t))

        try:
            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_HAS_CACHE', False), \
                 patch.object(worker_mod, '_should_use_winrt', return_value=True), \
                 patch.object(worker_mod, '_run_ocr_on_image', return_value=(ocr_res, 1.0)), \
                 patch.object(w, '_grab_check_frame', return_value=('unchanged', None)), \
                 patch('foxo.translation.translate_ai_chunk', side_effect=_fake_chunk):
                w.run()

            self.assertEqual(len(emitted), 5)
            self.assertLessEqual(peak_inflight[0], 2)
            self.assertGreaterEqual(peak_inflight[0], 1)
        finally:
            config['ai'] = orig_ai
            config['active_game_pack'] = orig_pack
            config['ai_turbo_concurrency'] = orig_turbo
            config['ai_max_concurrency'] = orig_max_c
            config['ai_turbo_chunk_size'] = orig_csize
            config['temporal_confirm_frames'] = orig_temp
            config['enable_incremental_ocr'] = orig_inc
            worker_mod.reset_dedup_state()

    def test_dml_bucketed_rec_pads_and_preserves_right_edge(self):
        import math
        from unittest.mock import MagicMock
        from foxo.worker import _run_dml_bucketed_rec

        sess = MagicMock()

        def _fake_run(out_names, feed_dict):
            arr = next(iter(feed_dict.values()))
            n, _, _, w = arr.shape
            t_pad = w // 4
            return [np.ones((n, t_pad, 99), dtype=np.float32)]

        sess.run.side_effect = _fake_run

        rec_inp = np.ones((7, 3, 48, 210), dtype=np.float32)
        out = _run_dml_bucketed_rec(sess, ['x'], ['y'], rec_inp)
        fed = sess.run.call_args.args[1]['x']
        self.assertEqual(fed.shape, (8, 3, 48, 320))
        self.assertEqual(out[0].shape[0], 7)
        expected_min_t = math.ceil((320 // 4) * (210.0 / 320.0))
        self.assertGreaterEqual(out[0].shape[1], expected_min_t)

        # 宽行输入（W > 640）应按微批 4 切片并分桶至 1152，拼接还原完整批次与右端时间步
        sess.run.reset_mock()
        wide_inp = np.ones((6, 3, 48, 1020), dtype=np.float32)
        out_wide = _run_dml_bucketed_rec(sess, ['x'], ['y'], wide_inp)
        self.assertEqual(sess.run.call_count, 2)
        for call_args in sess.run.call_args_list:
            self.assertEqual(call_args.args[1]['x'].shape, (4, 3, 48, 1152))
        self.assertEqual(out_wide[0].shape[0], 6)
        expected_wide_min_t = math.ceil((1152 // 4) * (1020.0 / 1152.0))
        self.assertGreaterEqual(out_wide[0].shape[1], expected_wide_min_t)

        # det 张量（H != 48）应保持零填充原样透传
        sess.run.reset_mock()
        det_inp = np.ones((1, 3, 704, 1280), dtype=np.float32)
        _run_dml_bucketed_rec(sess, ['x'], ['y'], det_inp)
        self.assertIs(sess.run.call_args.args[1]['x'], det_inp)

    def test_warmup_ocr_engine_skips_winrt_and_warms_dml_buckets(self):
        from unittest.mock import MagicMock, patch
        from foxo import worker as worker_mod

        with patch.object(worker_mod, '_should_use_winrt', return_value=True), \
             patch.object(worker_mod, '_get_ocr') as mock_get_ocr:
            self.assertFalse(worker_mod.warmup_ocr_engine())
            mock_get_ocr.assert_not_called()

        fake_ocr = MagicMock()
        fake_rec_sess = MagicMock()
        fake_rec_sess.active_provider = 'DmlExecutionProvider'
        fake_ocr.text_rec.session = fake_rec_sess

        with patch.object(worker_mod, '_should_use_winrt', return_value=False), \
             patch.object(worker_mod, 'is_directml_available', return_value=True), \
             patch.object(worker_mod, '_ocr_max_width', return_value=1280), \
             patch.object(worker_mod, '_get_ocr', return_value=fake_ocr):
            self.assertTrue(worker_mod.warmup_ocr_engine())

        dummy_shape = fake_ocr.call_args.args[0].shape
        self.assertEqual(dummy_shape, (720, 1280, 3))
        rec_shapes = [c.args[0].shape for c in fake_rec_sess.call_args_list]
        self.assertEqual(
            rec_shapes,
            [
                (8, 3, 48, 320), (8, 3, 48, 512), (8, 3, 48, 640),
                (4, 3, 48, 896), (4, 3, 48, 1152), (4, 3, 48, 1536),
            ],
        )

    def test_worker_rapidocr_gpu_skips_incremental_and_uses_winrt_retention(self):
        from unittest.mock import MagicMock, patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod
        from foxo.config import config

        app = QApplication.instance() or QApplication([])
        worker_mod.reset_dedup_state()
        orig_ai = dict(config.get('ai') or {})
        orig_pack = config.get('active_game_pack')
        orig_inc = config.get('enable_incremental_ocr')
        orig_dml = config.get('use_directml')
        orig_temp = config.get('temporal_confirm_frames')
        orig_thresh = config.get('frame_hash_threshold')

        config['ai'] = {
            'base_url': 'https://api.deepseek.com/v1',
            'api_key': 'sk-test',
            'model': 'deepseek-flash',
        }
        config['active_game_pack'] = 'none'
        config['enable_incremental_ocr'] = True
        config['use_directml'] = True
        config['temporal_confirm_frames'] = 1
        config['frame_hash_threshold'] = 4

        frame1 = np.full((320, 640, 3), 20, dtype=np.uint8)
        frame2 = frame1.copy()
        frame2[0:80, 0:80] = 240
        box1 = [[100, 100], [320, 100], [320, 132], [100, 132]]
        ocr_calls = []

        # 预置上一帧状态，验证 DirectML GPU 模式下不会走局部裁块增量 OCR
        worker_mod._state.prev_frame = frame1.copy()
        worker_mod._state.prev_ocr_results = [(box1, '旧のテキスト', 0.95)]

        def _fake_ocr(im, *_a, **_kw):
            ocr_calls.append(im.shape[:2])
            return [(box1, '冒険の記録を確認', 0.96)], 1.0

        fake_winrt = MagicMock()
        fake_winrt.has_language.return_value = True
        retention_calls = []
        frame_minor_anim = frame2.copy()
        frame_minor_anim[0:140, 0:260] = 220

        def _slow_ai(batch, *_a, **_kw):
            import time as _t
            _t.sleep(0.18)
            return {orig_idx: '确认冒险记录' for orig_idx, _ in batch}, ''

        def _fake_retention(*_a, **_kw):
            retention_calls.append(True)
            return 0.90

        emitted = []
        w = worker_mod.TranslationWorker(
            'ja', 'zh-CN', mode='fullscreen', provider='ai', initial_frame=frame2
        )
        w.result_ready.connect(lambda _b, t, _s: emitted.append(t))

        try:
            with patch.object(worker_mod, '_HAS_DXGI', False), \
                 patch.object(worker_mod, '_HAS_CACHE', False), \
                 patch.object(worker_mod, '_HAS_WINRT_OCR', True), \
                 patch.object(worker_mod, '_winrt_ocr', fake_winrt), \
                 patch.object(worker_mod, 'is_directml_available', return_value=True), \
                 patch.object(worker_mod, '_should_use_winrt', return_value=False), \
                 patch.object(worker_mod, '_run_ocr_on_image', side_effect=_fake_ocr), \
                 patch.object(worker_mod, '_check_text_retention_winrt', side_effect=_fake_retention), \
                 patch.object(w, '_grab_check_frame', return_value=('ok', frame_minor_anim)), \
                 patch('foxo.translation.translate_ai_chunk', side_effect=_slow_ai):
                w.run()

            self.assertEqual(ocr_calls, [(320, 640)])
            self.assertGreaterEqual(len(retention_calls), 1)
            self.assertEqual(emitted, ['确认冒险记录'])
        finally:
            config['ai'] = orig_ai
            config['active_game_pack'] = orig_pack
            config['enable_incremental_ocr'] = orig_inc
            config['use_directml'] = orig_dml
            config['temporal_confirm_frames'] = orig_temp
            config['frame_hash_threshold'] = orig_thresh
            worker_mod.reset_dedup_state()


class TestOverlayTypographyCalibrationAndLayout(unittest.TestCase):
    def test_tighten_rapidocr_box_trims_inflation_without_distorting_small_squares(self):
        from foxo.worker import _tighten_rapidocr_box, _box_rect

        horiz = [[100.0, 200.0], [260.0, 200.0], [260.0, 232.0], [100.0, 232.0]]
        tight = _tighten_rapidocr_box(horiz)
        x1, y1, x2, y2, w, h = _box_rect(tight)
        self.assertAlmostEqual(y1, 200.0 + 32.0 * 0.13, places=2)
        self.assertAlmostEqual(y2, 232.0 - 32.0 * 0.13, places=2)
        self.assertGreater(w, 150.0)
        self.assertLess(h, 32.0)

        small_sq = [[10.0, 10.0], [24.0, 10.0], [24.0, 24.0], [10.0, 24.0]]
        self.assertEqual(_tighten_rapidocr_box(small_sq), small_sq)

    def test_overlay_shrinks_and_wraps_long_text_without_pushing_neighbors(self):
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import TranslationOverlay

        app = QApplication.instance() or QApplication([])
        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)

            # 1) 窄按钮长译文：应将像素字号缩小至 0.82x 以下（最低 9px）而非横向撑爆
            dx, dy, fw, fh, fpx, _ = ov._compute_label_geometry(
                '立即确认当前装备强化效果', 100, 24, 120, 100,
                style_info={'align': 'center', 'line_count': 1, 'line_h': 24},
            )
            self.assertLessEqual(fpx, 14)
            self.assertGreaterEqual(fpx, 9)
            self.assertLessEqual(fw, 122)

            # 2) 极长单行溢槽文本：应自动折行成紧凑多行而非横向爆出
            dx_w, dy_w, fw_w, fh_w, fpx_w, _ = ov._compute_label_geometry(
                '在战斗中释放共鸣技能时额外提升全队暴击率与技能伤害加成', 160, 24, 200, 260,
                style_info={'align': 'left', 'line_count': 1, 'line_h': 24},
            )
            self.assertLessEqual(fw_w, 205)
            self.assertGreater(fh_w, 30)

            # 3) 紧密堆叠菜单行（y=100..122 与 y=124..146）不得触发多米诺避让挤飞
            ov.begin_batch(2)
            ov.add_result(
                [[100, 100], [260, 100], [260, 122], [100, 122]],
                '任务详情',
                style_info={'bg': (30, 34, 44), 'fg': '#f8fafc', 'align': 'left', 'line_count': 1, 'line_h': 22},
            )
            ov.add_result(
                [[100, 124], [260, 124], [260, 146], [100, 146]],
                '装备列表',
                style_info={'bg': (30, 34, 44), 'fg': '#f8fafc', 'align': 'left', 'line_count': 1, 'line_h': 22},
            )
            ov.finish_batch()
            self.assertEqual(len(ov.labels), 2)
            self.assertLess(abs(ov.labels[0].y() - 100), 6)
            self.assertLess(abs(ov.labels[1].y() - 124), 6)
        finally:
            ov.hide_overlay()
            ov.close()

    def test_overlay_forced_wrap_sets_and_updates_multiline_flag(self):
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import TranslationOverlay

        app = QApplication.instance() or QApplication([])
        ov = TranslationOverlay()
        try:
            ov._phys_rect = (0, 0, 1920, 1080)
            ov._dpr = 1.0
            ov.resize(1920, 1080)

            wrap_text = '在战斗中释放共鸣技能时额外提升全队暴击率与技能伤害加成'
            style = {'bg': (30, 34, 44), 'fg': '#f8fafc', 'align': 'left', 'line_count': 1, 'line_h': 24}

            # 窄框触发强制折行时，_is_multiline 必须为 True
            ov.begin_batch(1)
            ov.add_result([[200, 260], [360, 260], [360, 284], [200, 284]], wrap_text, style_info=style)
            ov.finish_batch()
            self.assertEqual(len(ov.labels), 1)
            lbl = ov.labels[0]
            self.assertTrue(lbl._is_multiline)

            # 同文本/同底色复用到足够宽的单行框时，应同步更新 _is_multiline 为 False
            ov.begin_batch(1)
            ov.add_result([[200, 260], [920, 260], [920, 284], [200, 284]], wrap_text, style_info=style)
            ov.finish_batch()
            self.assertEqual(len(ov.labels), 1)
            self.assertIs(ov.labels[0], lbl)
            self.assertFalse(lbl._is_multiline)
        finally:
            ov.hide_overlay()
            ov.close()


class TestWindowModeFocusAndQualityParity(unittest.TestCase):
    def test_is_window_foreground_matches_target_and_owned_popups(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from foxo import capture as capture_mod

        fake_fg = {'hwnd': 100, 'root': 100, 'owner': 100}

        def _get_ancestor(hwnd_arg, flags):
            _val = capture_mod._hwnd_to_int(hwnd_arg)
            if flags == capture_mod.GA_ROOT:
                return fake_fg['root']
            if flags == capture_mod.GA_ROOTOWNER:
                return fake_fg['owner']
            return 0

        fake_user32 = SimpleNamespace(
            GetForegroundWindow=lambda: fake_fg['hwnd'],
            GetAncestor=_get_ancestor,
        )

        with patch.object(capture_mod, 'user32', fake_user32), \
             patch.object(capture_mod, 'is_window_valid', return_value=True):
            self.assertTrue(capture_mod.is_window_foreground(100))

            # 目标窗口内部弹窗/子窗口获焦时仍视为在前台
            fake_fg.update({'hwnd': 202, 'root': 999, 'owner': 100})
            self.assertTrue(capture_mod.is_window_foreground(100))

            # 切换到其他应用后返回 False
            fake_fg.update({'hwnd': 303, 'root': 303, 'owner': 303})
            self.assertFalse(capture_mod.is_window_foreground(100))

        with patch.object(capture_mod, 'is_window_valid', return_value=False):
            self.assertFalse(capture_mod.is_window_foreground(100))

    def test_is_window_foreground_handles_same_pid_ime_null_fg_and_own_window(self):
        import ctypes
        from ctypes import wintypes
        from types import SimpleNamespace
        from unittest.mock import patch
        from foxo import capture as capture_mod

        # Z 序（由顶到底）：[ime, foxo, other, target, fg_sibling]
        state = {
            'fg': 200,
            'own_pid': 9999,
            'pids': {100: 5000, 200: 5000, 300: 7000, 400: 8000, 500: 9999},
            'titles': {100: 'Game', 200: 'GameRenderer', 300: '', 400: 'Browser', 500: 'Foxo'},
            'classes': {100: 'UnityWndClass', 200: 'UnityRender', 300: 'IME', 400: 'Chrome_WidgetWin_1', 500: 'Qt6QWindowIcon'},
            'rects': {
                100: (0, 0, 1920, 1080),
                200: (0, 0, 1920, 1080),
                300: (20, 20, 120, 40),
                400: (0, 0, 1920, 1080),
                500: (2000, 100, 900, 636),
            },
            'visible': {100: True, 200: True, 300: True, 400: True, 500: True},
            'iconic': {100: False, 200: False, 300: False, 400: False, 500: False},
            'ex_styles': {100: 0, 200: 0, 300: capture_mod.WS_EX_TOOLWINDOW, 400: 0, 500: 0},
            'z_order': [300, 500, 100, 200],
            'owners': {},
            'children': set(),
        }

        def _get_ancestor(h, flags):
            return capture_mod._hwnd_to_int(h)

        def _get_window(h, cmd):
            hi = capture_mod._hwnd_to_int(h)
            if cmd == capture_mod.GW_OWNER:
                return state['owners'].get(hi, 0)
            if cmd == capture_mod.GW_HWNDPREV:
                z = state['z_order']
                if hi in z:
                    idx = z.index(hi)
                    return z[idx - 1] if idx > 0 else 0
            return 0

        def _get_pid(h, p_ptr):
            hi = capture_mod._hwnd_to_int(h)
            pid = state['pids'].get(hi, 0)
            ctypes.cast(p_ptr, ctypes.POINTER(wintypes.DWORD)).contents.value = pid
            return 1

        def _get_title_len(h):
            return len(state['titles'].get(capture_mod._hwnd_to_int(h), ''))

        def _get_title(h, buf, _n):
            t = state['titles'].get(capture_mod._hwnd_to_int(h), '')
            buf.value = t
            return len(t)

        def _get_cls(h, buf, _n):
            c = state['classes'].get(capture_mod._hwnd_to_int(h), '')
            buf.value = c
            return len(c)

        fake_user32 = SimpleNamespace(
            GetForegroundWindow=lambda: state['fg'],
            GetAncestor=_get_ancestor,
            GetWindow=_get_window,
            IsChild=lambda a, b: (capture_mod._hwnd_to_int(a), capture_mod._hwnd_to_int(b)) in state['children'],
            GetWindowThreadProcessId=_get_pid,
            GetWindowTextLengthW=_get_title_len,
            GetWindowTextW=_get_title,
            GetClassNameW=_get_cls,
            IsWindowVisible=lambda h: state['visible'].get(capture_mod._hwnd_to_int(h), False),
            IsIconic=lambda h: state['iconic'].get(capture_mod._hwnd_to_int(h), False),
            GetWindowLongW=lambda h, _idx: state['ex_styles'].get(capture_mod._hwnd_to_int(h), 0),
        )

        with patch.object(capture_mod, 'user32', fake_user32), \
             patch.object(capture_mod, 'is_window_valid', return_value=True), \
             patch.object(capture_mod, '_is_window_cloaked', return_value=False), \
             patch.object(capture_mod, 'get_window_rect', side_effect=lambda h: state['rects'].get(int(h), (0, 0, 0, 0))), \
             patch('foxo.capture.os.getpid', return_value=state['own_pid']):
            # 1) 同进程渲染/子窗口获焦：视为在前台
            self.assertTrue(capture_mod.is_window_foreground(100))

            # 2) GW_OWNER / IsChild 关联窗口获焦：视为在前台
            state['fg'] = 400
            state['owners'][100] = 400
            self.assertTrue(capture_mod.is_window_foreground(100))
            state['owners'].clear()
            state['children'].add((400, 100))
            self.assertTrue(capture_mod.is_window_foreground(100))
            state['children'].clear()

            # 3) IME 输入法窗口在前台且目标未被其他正常窗遮挡：视为在前台
            state['fg'] = 300
            self.assertTrue(capture_mod.is_window_foreground(100))

            # 若有第三方全屏浏览器窗在 Z 序上方遮挡目标窗，IME 在前台时也应返回 False
            state['z_order'] = [300, 400, 100]
            self.assertFalse(capture_mod.is_window_foreground(100))

            # 4) GetForegroundWindow 返回 0 时：无遮挡返回 True，有遮挡返回 False
            state['fg'] = 0
            self.assertFalse(capture_mod.is_window_foreground(100))
            state['z_order'] = [300, 100]
            self.assertTrue(capture_mod.is_window_foreground(100))

            # 5) Foxo 自身窗口在前台：在副屏未遮挡目标时返回 True，遮挡目标时返回 False
            state['fg'] = 500
            state['z_order'] = [500, 100]
            self.assertTrue(capture_mod.is_window_foreground(100))
            state['rects'][500] = (100, 100, 900, 636)
            self.assertFalse(capture_mod.is_window_foreground(100))

    def test_enum_visible_windows_filters_cloaked_own_pid_and_toolwindows(self):
        import ctypes
        from ctypes import wintypes
        from types import SimpleNamespace
        from unittest.mock import patch
        from foxo import capture as capture_mod

        entries = {
            10: {'pid': 9999, 'cloaked': False, 'ex': 0, 'title': 'Foxo Helper'},
            20: {'pid': 2000, 'cloaked': True, 'ex': 0, 'title': 'Hidden UWP Game'},
            30: {'pid': 3000, 'cloaked': False, 'ex': capture_mod.WS_EX_TOOLWINDOW, 'title': 'Game Overlay Tool'},
            40: {'pid': 4000, 'cloaked': False, 'ex': 0, 'title': 'Real Game Window'},
        }

        def _enum_windows(cb, _lparam):
            for h in entries:
                cb(h, 0)
            return 1

        def _get_pid(h, p_ptr):
            hi = capture_mod._hwnd_to_int(h)
            ctypes.cast(p_ptr, ctypes.POINTER(wintypes.DWORD)).contents.value = entries[hi]['pid']
            return 1

        def _get_title(h, buf, _n):
            t = entries[capture_mod._hwnd_to_int(h)]['title']
            buf.value = t
            return len(t)

        fake_user32 = SimpleNamespace(
            EnumWindows=_enum_windows,
            IsWindowVisible=lambda _h: True,
            IsIconic=lambda _h: False,
            GetWindowThreadProcessId=_get_pid,
            GetWindowLongW=lambda h, _idx: entries[capture_mod._hwnd_to_int(h)]['ex'],
            GetWindowTextLengthW=lambda h: len(entries[capture_mod._hwnd_to_int(h)]['title']),
            GetWindowTextW=_get_title,
        )

        with patch.object(capture_mod, 'user32', fake_user32), \
             patch.object(capture_mod, '_is_window_cloaked', side_effect=lambda h: entries[int(h)]['cloaked']), \
             patch.object(capture_mod, 'get_window_rect', return_value=(0, 0, 1280, 720)), \
             patch('foxo.capture.os.getpid', return_value=9999):
            wins = capture_mod.enum_visible_windows()

        self.assertEqual(wins, [(40, 'Real Game Window')])

    def test_get_window_rect_uses_dwm_bounds_and_clips_maximized_overhang(self):
        import ctypes
        from ctypes import wintypes
        from types import SimpleNamespace
        from unittest.mock import patch
        from foxo import capture as capture_mod

        state = {'dwm_hr': 0, 'dwm_rect': (0, 0, 1920, 1080), 'win_rect': (-8, -8, 1928, 1088), 'zoomed': True}

        def _fill_rect(ptr, coords):
            r = ctypes.cast(ptr, ctypes.POINTER(wintypes.RECT)).contents
            r.left, r.top, r.right, r.bottom = coords

        def _fake_dwm(_hwnd, _attr, ptr, _sz):
            if state['dwm_hr'] == 0:
                _fill_rect(ptr, state['dwm_rect'])
            return state['dwm_hr']

        def _fake_get_window_rect(_hwnd, ptr):
            _fill_rect(ptr, state['win_rect'])
            return 1

        def _fake_get_monitor_info(_hmon, ptr):
            mi = ctypes.cast(ptr, ctypes.POINTER(capture_mod._MONITORINFO)).contents
            mi.rcMonitor.left, mi.rcMonitor.top = 0, 0
            mi.rcMonitor.right, mi.rcMonitor.bottom = 1920, 1080
            mi.rcWork.left, mi.rcWork.top = 0, 0
            mi.rcWork.right, mi.rcWork.bottom = 1920, 1080
            mi.dwFlags = 1
            return 1

        fake_dwm = SimpleNamespace(DwmGetWindowAttribute=_fake_dwm)
        fake_user32 = SimpleNamespace(
            GetWindowRect=_fake_get_window_rect,
            MonitorFromWindow=lambda _h, _f: 1,
            GetMonitorInfoW=_fake_get_monitor_info,
            IsZoomed=lambda _h: 1 if state['zoomed'] else 0,
            GetSystemMetrics=lambda idx: {
                capture_mod.SM_XVIRTUALSCREEN: 0,
                capture_mod.SM_YVIRTUALSCREEN: 0,
                capture_mod.SM_CXVIRTUALSCREEN: 1920,
                capture_mod.SM_CYVIRTUALSCREEN: 1080,
            }.get(idx, 0),
        )

        with patch.object(capture_mod, 'dwmapi', fake_dwm), \
             patch.object(capture_mod, 'user32', fake_user32):
            self.assertEqual(capture_mod.get_window_rect(12345), (0, 0, 1920, 1080))

            # DWM 失败回退 GetWindowRect 且窗口覆盖主屏带隐形边框时，应裁剪为干净主屏尺寸
            state['dwm_hr'] = -1
            state['zoomed'] = False
            state['win_rect'] = (-8, -8, 1928, 1088)
            self.assertEqual(capture_mod.get_window_rect(12345), (0, 0, 1920, 1080))

    def test_capture_region_dxgi_full_monitor_calls_grab_without_region(self):
        from unittest.mock import patch
        from foxo import dxgi_capture

        grab_calls = []

        class _FakeCam:
            width = 1920
            height = 1080

            def grab(self, region=None):
                grab_calls.append(region)
                return np.zeros((1080, 1920, 3), dtype=np.uint8)

        with patch.object(dxgi_capture, '_get_camera', return_value=_FakeCam()):
            full_img = dxgi_capture.capture_region_dxgi(0, 0, 1920, 1080)
            sub_img = dxgi_capture.capture_region_dxgi(100, 100, 800, 600)

        self.assertIsNotNone(full_img)
        self.assertIsNotNone(sub_img)
        self.assertEqual(grab_calls, [None, (100, 100, 900, 700)])

    def test_window_mode_directml_enforces_1280_min_width(self):
        from unittest.mock import patch
        from foxo.config import config
        from foxo import worker as worker_mod

        orig_mw = config.get('ocr_max_width', 1280)
        orig_dml = config.get('use_directml', True)
        seen_shapes = []

        def _fake_ocr(ocr_img, **_kw):
            seen_shapes.append(ocr_img.shape[:2])
            return [], None

        try:
            config['ocr_max_width'] = 960
            config['use_directml'] = True
            img = np.zeros((1080, 1920, 3), dtype=np.uint8)
            with patch.object(worker_mod, '_should_use_winrt', return_value=False), \
                 patch.object(worker_mod, 'is_directml_available', return_value=True), \
                 patch.object(worker_mod, '_get_ocr', return_value=_fake_ocr):
                worker_mod._run_ocr_on_image(img, 'ja', 'window', use_multi_scale=False)

            self.assertEqual(seen_shapes, [(720, 1280)])
        finally:
            config['ocr_max_width'] = orig_mw
            config['use_directml'] = orig_dml

    def test_worker_window_mode_pauses_when_inactive_and_reuses_initial_frame(self):
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from foxo import worker as worker_mod

        QApplication.instance() or QApplication([])
        worker_mod.reset_dedup_state()

        # 1) 目标窗口不在前台时：直接清空覆盖层并跳过 OCR
        w_inactive = worker_mod.TranslationWorker('ja', 'zh-CN', mode='window', target_hwnd=12345)
        events = []
        statuses = []
        w_inactive.batch_start.connect(lambda n: events.append(('batch_start', n)))
        w_inactive.batch_done.connect(lambda: events.append(('batch_done',)))
        w_inactive.finished_status.connect(lambda s: statuses.append(s))

        with patch.object(worker_mod, 'is_window_valid', return_value=True), \
             patch.object(worker_mod, 'is_window_foreground', return_value=False), \
             patch.object(worker_mod, '_HAS_DXGI', False), \
             patch.object(worker_mod, '_run_ocr_on_image') as mock_ocr:
            w_inactive.run()
            self.assertEqual(w_inactive._grab_check_frame(False), ('window_inactive', None))

        self.assertEqual(events, [('batch_start', 0), ('batch_done',)])
        self.assertIn('目标窗口未在前台，已暂停翻译', statuses)
        mock_ocr.assert_not_called()

        # 2) 目标窗口在前台且传入匹配 initial_frame 时：直接复用预检帧不再重复截图
        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        w_active = worker_mod.TranslationWorker(
            'ja', 'zh-CN', mode='window', target_hwnd=12345,
            initial_frame=frame, initial_rect=(10, 20, 640, 360),
        )
        ocr_inputs = []

        def _fake_ocr(im, *_a, **_kw):
            ocr_inputs.append(im)
            return [], 1.0

        with patch.object(worker_mod, 'is_window_valid', return_value=True), \
             patch.object(worker_mod, 'is_window_foreground', return_value=True), \
             patch.object(worker_mod, 'get_window_rect', return_value=(10, 20, 640, 360)), \
             patch.object(worker_mod, '_HAS_DXGI', False), \
             patch.object(worker_mod, '_run_ocr_on_image', side_effect=_fake_ocr), \
             patch.object(w_active, '_safe_capture_region') as mock_cap:
            w_active.run()

        mock_cap.assert_not_called()
        self.assertEqual(len(ocr_inputs), 1)
        self.assertIs(ocr_inputs[0], frame)

        # 3) single_shot=True 在 window 模式下即使 is_window_foreground 返回 False 也允许完成本次单页翻译
        worker_mod.reset_dedup_state()
        w_single = worker_mod.TranslationWorker(
            'ja', 'zh-CN', mode='window', target_hwnd=12345,
            initial_frame=frame, initial_rect=(10, 20, 640, 360),
            single_shot=True,
        )
        single_ocr_inputs = []
        with patch.object(worker_mod, 'is_window_valid', return_value=True), \
             patch.object(worker_mod, 'is_window_foreground', return_value=False), \
             patch.object(worker_mod, 'get_window_rect', return_value=(10, 20, 640, 360)), \
             patch.object(worker_mod, '_HAS_DXGI', False), \
             patch.object(worker_mod, '_run_ocr_on_image', side_effect=lambda im, *_a, **_kw: (single_ocr_inputs.append(im), ([], 1.0))[1]), \
             patch.object(w_single, '_safe_capture_region', return_value=frame):
            w_single.run()
        self.assertEqual(len(single_ocr_inputs), 1)
        worker_mod.reset_dedup_state()

    def test_settings_window_pauses_inactive_window_and_uses_frame_hash(self):
        from unittest.mock import MagicMock, patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from foxo.config import config
        from foxo.i18n import get_language, set_language, tr
        from foxo.ui.settings_window import SettingsWindow

        QApplication.instance() or QApplication([])
        orig_full_ms = config.get('fullscreen_interval_ms', 150)
        orig_sub_ms = config.get('subtitle_interval_ms', 100)
        orig_hash = config.get('frame_hash', True)
        orig_lang = get_language()

        win = None
        try:
            config['fullscreen_interval_ms'] = 175
            config['subtitle_interval_ms'] = 90
            config['frame_hash'] = True

            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.SettingsWindow._preload_ocr'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'):
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.overlay.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.mode = 'window'
                win.target_hwnd = 12345
                win.running = True
                self.assertEqual(win._compute_base_interval(), 175)

                # 切到其他应用：立即中止活跃 worker、清空覆盖层并暂停
                fake_worker = MagicMock()
                fake_worker.isRunning.return_value = True
                win.worker = fake_worker
                win.overlay.begin_batch(1)
                win.overlay.add_result([[10, 10], [80, 10], [80, 30], [10, 30]], '测试')
                win.overlay.finish_batch()
                self.assertEqual(len(win.overlay.labels), 1)

                with patch('foxo.ui.settings_window.is_window_valid', return_value=True), \
                     patch('foxo.ui.settings_window.is_window_foreground', return_value=False):
                    win.check_and_dispatch()

                fake_worker.abort.assert_called_once()
                self.assertIsNone(win.worker)
                self.assertEqual(len(win.overlay.labels), 0)
                self.assertEqual(win.status_label.text(), tr('目标窗口未在前台，已暂停翻译'))

                # 切回目标窗口：启用帧哈希预检并在静止帧跳过重复派发
                static_frame = np.full((360, 640, 3), 42, dtype=np.uint8)
                dispatched = []
                with patch('foxo.ui.settings_window.is_window_valid', return_value=True), \
                     patch('foxo.ui.settings_window.is_window_foreground', return_value=True), \
                     patch('foxo.ui.settings_window.get_window_rect', return_value=(0, 0, 640, 360)), \
                     patch('foxo.ui.settings_window._DXGI_AVAILABLE', False), \
                     patch('foxo.ui.settings_window.capture_region', return_value=static_frame), \
                     patch.object(win, 'dispatch_worker', side_effect=lambda **kw: dispatched.append(kw)):
                    win.check_and_dispatch()
                    win.check_and_dispatch()

                self.assertEqual(len(dispatched), 1)
                self.assertIs(dispatched[0]['initial_frame'], static_frame)
                self.assertEqual(dispatched[0]['initial_rect'], (0, 0, 640, 360))

                with patch('foxo.config.save_config'):
                    set_language('en')
                    self.assertNotEqual(tr('目标窗口未在前台，已暂停翻译'), '目标窗口未在前台，已暂停翻译')
                    self.assertNotEqual(tr('目标窗口已最小化或关闭，等待恢复...'), '目标窗口已最小化或关闭，等待恢复...')
        finally:
            config['fullscreen_interval_ms'] = orig_full_ms
            config['subtitle_interval_ms'] = orig_sub_ms
            config['frame_hash'] = orig_hash
            with patch('foxo.config.save_config'):
                set_language(orig_lang)
            if win is not None:
                win.running = False
                win._retiring_workers.clear()
                win.overlay.hide_overlay()
                win.overlay.close()
                win.close()
                QApplication.instance().processEvents()


class TestWindowDragButtonClearanceAndTrayParity(unittest.TestCase):
    def test_main_window_drag_target_and_mouse_move(self):
        """主窗口标题栏/导航空白区可正常拖拽移动，交互按钮与模式卡不误触发拖拽"""
        from unittest.mock import patch
        from PySide6.QtCore import Qt, QPoint, QPointF, QEvent
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication
        from foxo.config import config
        from foxo.ui.settings_window import SettingsWindow

        app = QApplication.instance() or QApplication([])
        orig_warmup = config.get('ocr_warmup', True)
        orig_auto = config.get('auto_check_update', True)
        config['ocr_warmup'] = False
        config['auto_check_update'] = False
        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'):
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.move(120, 100)
                win.show()
                app.processEvents()

                drag_pt = QPoint(420, 44)
                self.assertTrue(win._is_in_drag_area(drag_pt))

                for widget in (
                    win.btn_toggle,
                    win._top_tabs.tab_button('settings'),
                    win.card_fullscreen,
                    win._hk_custom_btn,
                ):
                    pt_in_win = widget.mapTo(win, widget.rect().center())
                    self.assertFalse(win._is_in_drag_area(pt_in_win), f'Should exclude {type(widget).__name__}')

                start_pos = win.pos()
                start_global = QPointF(win.mapToGlobal(drag_pt))
                press = QMouseEvent(
                    QEvent.MouseButtonPress,
                    QPointF(drag_pt),
                    start_global,
                    Qt.LeftButton,
                    Qt.LeftButton,
                    Qt.NoModifier,
                )
                win.mousePressEvent(press)
                self.assertIsNotNone(win._drag_pos)

                move_global = QPointF(start_global.x() + 45.0, start_global.y() + 28.0)
                move_ev = QMouseEvent(
                    QEvent.MouseMove,
                    QPointF(drag_pt),
                    move_global,
                    Qt.NoButton,
                    Qt.LeftButton,
                    Qt.NoModifier,
                )
                win.mouseMoveEvent(move_ev)
                self.assertEqual(win.pos().x(), start_pos.x() + 45)
                self.assertEqual(win.pos().y(), start_pos.y() + 28)

                rel = QMouseEvent(
                    QEvent.MouseButtonRelease,
                    QPointF(drag_pt),
                    move_global,
                    Qt.LeftButton,
                    Qt.NoButton,
                    Qt.NoModifier,
                )
                win.mouseReleaseEvent(rel)
                self.assertIsNone(win._drag_pos)
        finally:
            config['ocr_warmup'] = orig_warmup
            config['auto_check_update'] = orig_auto
            if win is not None:
                win.overlay.close()
                win.close()
                app.processEvents()

    def test_tray_menu_rino_parity_visibility_settings_and_header(self):
        """托盘菜单应支持顶部卡片直达主窗、显示/隐藏动态切换以及打开设置快捷项"""
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from foxo.config import config
        from foxo.i18n import tr, get_language, set_language
        from foxo.ui.settings_window import SettingsWindow

        app = QApplication.instance() or QApplication([])
        orig_lang = get_language()
        orig_warmup = config.get('ocr_warmup', True)
        orig_auto = config.get('auto_check_update', True)
        config['ocr_warmup'] = False
        config['auto_check_update'] = False
        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'):
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                menu = win.tray.contextMenu()
                self.assertEqual(menu._header._on_click, win.restore_from_tray)
                self.assertEqual(win._tray_act_show._text, tr('显示主窗口'))
                self.assertEqual(win._tray_act_show._icon_kind, 'window')
                self.assertEqual(win._tray_act_settings._text, tr('打开设置'))
                self.assertEqual(win._tray_act_settings._icon_kind, 'settings')

                # 显示主窗后应自动切换为「隐藏主窗口」
                win.show()
                app.processEvents()
                win._sync_tray_menu_state()
                self.assertEqual(win._tray_act_show._text, tr('隐藏主窗口'))
                self.assertEqual(win._tray_act_show._icon_kind, 'window_hide')

                # 最小化到托盘后应恢复为「显示主窗口」，且使用自绘弹窗而非原生托盘消息
                with patch.object(win.tray, 'showMessage') as mock_native_msg:
                    win.toggle_main_window_visibility()
                app.processEvents()
                mock_native_msg.assert_not_called()
                self.assertFalse(win.isVisible())
                self.assertEqual(win._tray_act_show._text, tr('显示主窗口'))
                self.assertEqual(win._tray_act_show._icon_kind, 'window')

                # 从托盘直接打开设置页
                win.open_settings_from_tray()
                app.processEvents()
                self.assertTrue(win.isVisible())
                self.assertEqual(win._top_tabs.current_key(), 'settings')
                self.assertIs(win._page_stack.currentWidget(), win.settings_panel)

                with patch('foxo.config.save_config'):
                    set_language('en')
                    self.assertNotEqual(tr('隐藏主窗口'), '隐藏主窗口')
                    self.assertNotEqual(tr('打开设置'), '打开设置')
        finally:
            with patch('foxo.config.save_config'):
                set_language(orig_lang)
            config['ocr_warmup'] = orig_warmup
            config['auto_check_update'] = orig_auto
            if win is not None:
                win.overlay.close()
                win.close()
                app.processEvents()

    def test_close_button_and_spontaneous_close_hide_to_tray_while_tray_quit_exits(self):
        """点击主窗口关闭按钮(X)或系统级关闭应隐藏到托盘继续运行，仅托盘退出才真正退出"""
        import pathlib
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from foxo.config import config
        from foxo.i18n import tr, get_language, set_language
        from foxo.ui.settings_window import SettingsWindow

        app = QApplication.instance() or QApplication([])
        orig_lang = get_language()
        orig_warmup = config.get('ocr_warmup', True)
        orig_auto = config.get('auto_check_update', True)
        config['ocr_warmup'] = False
        config['auto_check_update'] = False
        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'):
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.show()
                app.processEvents()

                # 0. 点击右上角 - 按钮：仅最小化到任务栏，不隐藏到托盘、不弹通知，且支持还原
                flags = win.windowFlags()
                self.assertTrue(bool(flags & Qt.FramelessWindowHint))
                self.assertTrue(bool(flags & Qt.WindowMinimizeButtonHint))
                self.assertEqual(win._min_btn.toolTip(), tr('最小化'))
                with patch.object(win.tray, 'showMessage') as mock_native_msg, \
                     patch.object(win, '_show_toast', wraps=win._show_toast) as mock_toast, \
                     patch.object(win.tray, 'hide', wraps=win.tray.hide) as mock_tray_hide:
                    win._min_btn.clicked.emit()
                    app.processEvents()
                    self.assertTrue(win.isMinimized())
                    self.assertTrue(win.isVisible())
                    self.assertFalse(win._closing)
                    mock_tray_hide.assert_not_called()
                    mock_native_msg.assert_not_called()
                    mock_toast.assert_not_called()
                    self.assertEqual(win._tray_act_show._text, tr('显示主窗口'))

                win.restore_from_tray()
                app.processEvents()
                self.assertFalse(win.isMinimized())
                self.assertTrue(win.isVisible())
                self.assertEqual(win._tray_act_show._text, tr('隐藏主窗口'))

                # 1. 点击右上角 X 按钮：隐藏到托盘，不销毁主窗、不隐藏托盘图标，并弹出自绘通知
                with patch.object(win.tray, 'showMessage') as mock_native_msg, \
                     patch.object(win, '_show_toast', wraps=win._show_toast) as mock_toast, \
                     patch.object(win.tray, 'hide', wraps=win.tray.hide) as mock_tray_hide:
                    win._close_btn.clicked.emit()
                    app.processEvents()
                    self.assertFalse(win.isVisible())
                    self.assertFalse(win._closing)
                    mock_tray_hide.assert_not_called()
                    mock_native_msg.assert_not_called()
                    mock_toast.assert_called_once()
                    self.assertEqual(win._tray_act_show._text, tr('显示主窗口'))

                # 2. 系统自发关闭事件（如 Alt+F4 / 任务栏关闭窗口）：忽略退出并隐藏到托盘
                win.restore_from_tray()
                app.processEvents()
                self.assertTrue(win.isVisible())

                class _SpontaneousCloseEvent:
                    def __init__(self):
                        self.ignored = False
                        self.accepted = False

                    def spontaneous(self):
                        return True

                    def ignore(self):
                        self.ignored = True

                    def accept(self):
                        self.accepted = True

                ev = _SpontaneousCloseEvent()
                with patch.object(win.tray, 'showMessage') as mock_native_msg, \
                     patch.object(win.tray, 'hide', wraps=win.tray.hide) as mock_tray_hide:
                    win.closeEvent(ev)
                    app.processEvents()
                    self.assertTrue(ev.ignored)
                    self.assertFalse(ev.accepted)
                    self.assertFalse(win.isVisible())
                    self.assertFalse(win._closing)
                    mock_tray_hide.assert_not_called()
                    mock_native_msg.assert_not_called()

                # 3. 托盘「退出」菜单项：触发 quit_app，真正清理并退出应用
                self.assertEqual(win._tray_act_quit._callback, win.quit_app)
                with patch.object(win.tray, 'hide', wraps=win.tray.hide) as mock_tray_hide, \
                     patch.object(QApplication, 'quit') as mock_app_quit:
                    win.quit_app()
                    app.processEvents()
                    self.assertTrue(win._force_quit)
                    self.assertTrue(win._closing)
                    mock_tray_hide.assert_called_once()
                    mock_app_quit.assert_called_once()

                # 4. 英文文案与入口防止末窗口关闭退出设置
                with patch('foxo.config.save_config'):
                    set_language('en')
                    self.assertEqual(tr('最小化'), 'Minimize')
                    self.assertNotEqual(tr('关闭窗口到托盘'), '关闭窗口到托盘')
                main_src = pathlib.Path('foxo/__main__.py').read_text(encoding='utf-8')
                self.assertIn('setQuitOnLastWindowClosed(False)', main_src)
        finally:
            with patch('foxo.config.save_config'):
                set_language(orig_lang)
            config['ocr_warmup'] = orig_warmup
            config['auto_check_update'] = orig_auto
            if win is not None and not win._closing:
                win.overlay.close()
                win.close()
                app.processEvents()

    def test_foxo_toast_popup_and_settings_integration(self):
        """自绘暖瓷浮动通知弹窗应替代系统原生托盘弹窗，具备无焦点、四态渲染、点击回调与双语文案"""
        from types import SimpleNamespace
        from unittest.mock import patch
        from PySide6.QtCore import Qt, QPointF
        from PySide6.QtGui import QGuiApplication, QMouseEvent
        from PySide6.QtWidgets import QApplication
        from foxo.config import config
        from foxo.i18n import tr, get_language, set_language
        from foxo.logo import load_logo_icon
        from foxo.ui.settings_window import SettingsWindow
        from foxo.ui.widgets import FoxoToastPopup

        app = QApplication.instance() or QApplication([])
        orig_lang = get_language()
        orig_warmup = config.get('ocr_warmup', True)
        orig_auto = config.get('auto_check_update', True)
        config['ocr_warmup'] = False
        config['auto_check_update'] = False

        toast = FoxoToastPopup(logo_icon=load_logo_icon(64))
        toast.setAttribute(Qt.WA_DontShowOnScreen, True)
        win = None
        try:
            # 1. 无焦点与无边框置顶属性
            flags = toast.windowFlags()
            self.assertTrue(bool(flags & Qt.FramelessWindowHint))
            self.assertTrue(bool(flags & Qt.WindowStaysOnTopHint))
            self.assertTrue(bool(flags & Qt.WindowDoesNotAcceptFocus))
            self.assertTrue(toast.testAttribute(Qt.WA_ShowWithoutActivating))
            self.assertTrue(toast.testAttribute(Qt.WA_TranslucentBackground))

            # 2. 四种语义色调渲染与右下角工作区定位
            avail = QGuiApplication.primaryScreen().availableGeometry()
            for tone in ('info', 'success', 'warning', 'error'):
                toast.show_toast(f'Title {tone}', f'Body {tone}', tone=tone, duration_ms=2500)
                app.processEvents()
                self.assertTrue(toast.isVisible())
                self.assertEqual(toast._tone, tone)
                self.assertGreaterEqual(toast.x(), avail.left())
                self.assertGreaterEqual(toast.y(), avail.top())
                self.assertFalse(toast.grab().isNull())

            # 3. 悬停状态切换
            toast.enterEvent(None)
            self.assertTrue(toast._hovered)
            toast.leaveEvent(None)
            self.assertFalse(toast._hovered)

            # 4. 点击关闭按钮仅隐藏不触发 on_click
            clicked = []
            toast.show_toast('Test', 'Close only', tone='info', duration_ms=2500,
                             on_click=lambda: clicked.append('card'))
            app.processEvents()
            toast._close_btn.click()
            app.processEvents()
            self.assertFalse(toast.isVisible())
            self.assertEqual(clicked, [])

            # 5. 点击卡片主体触发 on_click 并隐藏
            toast.show_toast('Test', 'Click card', tone='info', duration_ms=2500,
                             on_click=lambda: clicked.append('card'))
            app.processEvents()
            pos = QPointF(toast.width() / 2.0, toast.height() / 2.0)
            ev = QMouseEvent(
                QMouseEvent.MouseButtonRelease,
                pos,
                pos,
                Qt.LeftButton,
                Qt.LeftButton,
                Qt.NoModifier,
            )
            toast.mouseReleaseEvent(ev)
            app.processEvents()
            self.assertFalse(toast.isVisible())
            self.assertEqual(clicked, ['card'])

            # 6. 主窗口集成：错误与更新通知走自绘弹窗，恢复主窗自动收起弹窗，点击更新跳关于页
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'):
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.hide()
                with patch.object(win.tray, 'showMessage') as mock_native:
                    win.running = True
                    win.on_error('rate limit')
                    app.processEvents()
                    self.assertIsNotNone(getattr(win, '_toast', None))
                    self.assertTrue(win._toast.isVisible())
                    self.assertEqual(win._toast._tone, 'error')
                    mock_native.assert_not_called()

                    win.running = False
                    win._on_background_update_noticed(
                        SimpleNamespace(has_update=True, latest_version='9.9.9')
                    )
                    app.processEvents()
                    self.assertTrue(win._toast.isVisible())
                    self.assertIn('9.9.9', win._toast._title_text)
                    mock_native.assert_not_called()

                    win._open_about_from_toast()
                    app.processEvents()
                    self.assertTrue(win.isVisible())
                    self.assertFalse(win._toast.isVisible())
                    self.assertEqual(win.settings_panel._current_tab, 'about')

            # 7. 双语文案完整性
            with patch('foxo.config.save_config'):
                set_language('en')
                for key in (
                    '请先选择目标窗口',
                    '请先框选翻译区域',
                    '翻译已开始',
                    '主窗口已隐藏，点击此弹窗或托盘图标可恢复',
                    '点击此弹窗或托盘图标可恢复主窗口',
                    '点击打开设置「关于」页，查看更新公告并一键自动更新',
                    '关闭通知',
                ):
                    self.assertNotEqual(tr(key), key)
        finally:
            toast.dismiss(animate=False)
            toast.close()
            with patch('foxo.config.save_config'):
                set_language(orig_lang)
            config['ocr_warmup'] = orig_warmup
            config['auto_check_update'] = orig_auto
            if win is not None and not win._closing:
                win.overlay.close()
                win.close()
                app.processEvents()

    def test_button_clearance_and_warm_theme_preservation(self):
        """按钮文字在中英文界面下均不得裁切，且窗口背景色保持暖调奶白不变"""
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from foxo.config import config
        from foxo.ui.settings_window import SettingsWindow
        from foxo.ui.widgets import THEME, apply_light_theme

        app = QApplication.instance() or QApplication([])
        apply_light_theme(app)
        self.assertEqual(THEME['bg_window'], '#FFF8F2')

        orig_warmup = config.get('ocr_warmup', True)
        orig_auto = config.get('auto_check_update', True)
        config['ocr_warmup'] = False
        config['auto_check_update'] = False
        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'):
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.show()
                app.processEvents()

                self.assertFalse(hasattr(win, '_home_dict_btn'))
                for btn in (
                    win._hk_custom_btn,
                    win._game_pack_btn,
                    win.btn_toggle,
                    win.btn_manual_once,
                ):
                    tw = btn.fontMetrics().horizontalAdvance(btn.text().replace('&', ''))
                    var = getattr(btn, '_variant', '')
                    inner_w = btn.width() - 4 - (12 if var == 'ghost' else 0)
                    self.assertGreaterEqual(inner_w, tw, f'{btn.text()} clipped horizontally')
                    self.assertGreaterEqual(btn.height(), btn.sizeHint().height(), f'{btn.text()} shorter than sizeHint')

                win._switch_main_page('settings')
                app.processEvents()
                sp = win.settings_panel
                for tab_key, attr_name in (
                    ('perf', '_ocr_model_btn'),
                    ('perf', '_clear_cache_btn'),
                    ('hotkeys', '_reset_hotkeys_btn'),
                ):
                    sp._switch_tab(tab_key)
                    app.processEvents()
                    btn = getattr(sp, attr_name)
                    tw = btn.fontMetrics().horizontalAdvance(btn.text().replace('&', ''))
                    self.assertGreaterEqual(btn.width() - 4, tw)
                    self.assertGreaterEqual(btn.height(), btn.sizeHint().height())
        finally:
            config['ocr_warmup'] = orig_warmup
            config['auto_check_update'] = orig_auto
            if win is not None:
                win.overlay.close()
                win.close()
                app.processEvents()

    def test_flat_design_system_and_rich_motion_widgets(self):
        """全界面应采用统一暖瓷扁平层次（无 #FFFFFF 孤岛与旧橙色卡片底），并支持增强微交互动效"""
        import glob
        import os
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from foxo.config import DEFAULT_CONFIG, PROJECT_ROOT, config
        from foxo.ui.game_dict_dialog import GameDictDialog
        from foxo.ui.settings_window import SettingsWindow
        from foxo.ui.theme import get_ui_theme, set_ui_theme
        from foxo.ui.welcome_wizard import WelcomeWizard
        from foxo.ui.widgets import (
            AnimatedModeCard,
            AnimatedToggleSwitch,
            FOXO_INPUT_QSS,
            FOXO_TABLE_QSS,
            HotkeyCaptureButton,
            RinoTopTabBar,
            THEME,
        )

        app = QApplication.instance() or QApplication([])

        for forbidden in ('#FFF2E5', '#FFECD8', '#DC7B45', '#FFB44F'):
            for path in glob.glob(os.path.join(PROJECT_ROOT, 'foxo', 'ui', '*.py')):
                if os.path.basename(path) == 'overlay.py':
                    continue
                with open(path, 'r', encoding='utf-8') as f:
                    src = f.read()
                self.assertNotIn(forbidden, src, f'Legacy color {forbidden} found in {path}')

        self.assertEqual(DEFAULT_CONFIG['ui_theme'], 'soft_porcelain')
        orig_theme = get_ui_theme()
        set_ui_theme('soft_porcelain', persist=False)
        self.assertEqual(THEME['card_bg'], '#FFF0E2')
        self.assertEqual(THEME['surface_elevated'], '#FFFDF9')
        self.assertNotIn('#FFFFFF', FOXO_INPUT_QSS.upper())
        self.assertNotIn('#FFFFFF', FOXO_TABLE_QSS.upper())

        # AnimatedModeCard 无橙色渐变重底且绘制正常
        mc = AnimatedModeCard('fullscreen', '全屏翻译', '翻译整个屏幕内容', layout_style='horizontal')
        mc.setAttribute(Qt.WA_DontShowOnScreen, True)
        mc.resize(320, 74)
        mc.set_selected(True, animate=False)
        mc.show()
        app.processEvents()
        self.assertFalse(mc.grab().isNull())
        mc.close()

        # AnimatedToggleSwitch 支持 pressStretch 属性
        sw = AnimatedToggleSwitch(checked=True)
        self.assertIsNotNone(sw.property('pressStretch'))
        sw.setProperty('pressStretch', 1.0)
        self.assertAlmostEqual(float(sw.property('pressStretch')), 1.0)
        sw.setAttribute(Qt.WA_DontShowOnScreen, True)
        sw.show()
        self.assertFalse(sw.grab().isNull())
        sw.close()

        # HotkeyCaptureButton 支持录制状态启停与脉冲
        hk = HotkeyCaptureButton('F6')
        hk.setAttribute(Qt.WA_DontShowOnScreen, True)
        hk.show()
        hk.set_recording(True)
        self.assertTrue(hk.is_recording())
        hk.set_recording(False)
        self.assertFalse(hk.is_recording())
        hk.close()

        # GameDictDialog 统一使用 RinoTopTabBar 且无白色卡片样式
        with patch('foxo.ui.game_dict_dialog.save_game_dict'):
            dlg = GameDictDialog()
            dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
            dlg.show()
            app.processEvents()
            try:
                self.assertIsInstance(dlg._tab_bar, RinoTopTabBar)
                for tab_i in range(dlg.tabs.count()):
                    dlg.tabs.setCurrentIndex(tab_i)
                    app.processEvents()
                    self.assertNotIn('#FFFFFF', dlg.styleSheet().upper())
            finally:
                dlg.close()

        # WelcomeWizard 统一扁平卡片与无渐变顶栏
        wiz = WelcomeWizard()
        wiz.setAttribute(Qt.WA_DontShowOnScreen, True)
        wiz.show()
        app.processEvents()
        try:
            self.assertEqual(wiz._stack.currentIndex(), 0)
            wiz._current_step = 1
            wiz._update_step()
            app.processEvents()
            self.assertEqual(wiz._stack.currentIndex(), 1)
        finally:
            wiz.close()

        # SettingsWindow 主页右侧卡片统一使用浅暖杏 #FFF0E2 且无孤立白块
        orig_warmup = config.get('ocr_warmup', True)
        orig_auto = config.get('auto_check_update', True)
        config['ocr_warmup'] = False
        config['auto_check_update'] = False
        win = None
        try:
            with patch('foxo.ui.settings_window.GlobalHotkeyManager.register_defaults'), \
                 patch('foxo.ui.settings_window.QSystemTrayIcon.show'), \
                 patch('foxo.ui.settings_window.translate_pool.shutdown'), \
                 patch('foxo.ui.settings_window.save_config'):
                win = SettingsWindow()
                win.setAttribute(Qt.WA_DontShowOnScreen, True)
                win.show()
                app.processEvents()
                for card in (win._mode_card_box, win._status_card_box, win._hotkey_card_box, win._action_bar_wrap):
                    self.assertIn('#FFF0E2', card.styleSheet().upper())
                    self.assertNotIn('#FFFFFF', card.styleSheet().upper())
        finally:
            set_ui_theme(orig_theme, persist=False)
            config['ocr_warmup'] = orig_warmup
            config['auto_check_update'] = orig_auto
            if win is not None:
                win.overlay.close()
                win.close()
                app.processEvents()

    def test_window_picker_dialog_flat_and_interactions(self):
        """选择应用窗口弹窗应采用暖瓷扁平设计：无原生水平滚动条、自绘圆角行、平滑检索与刷新"""
        from unittest.mock import patch
        from PySide6.QtCore import Qt, QEvent
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtWidgets import QApplication, QDialog
        from foxo.i18n import get_language, set_language, tr
        from foxo.ui.motion import AnimatedScrollBar
        from foxo.ui.settings_window import (
            _FlatWindowRowDelegate,
            _WindowPickerDialog,
        )
        from foxo.ui.widgets import FoxoSearchBar

        app = QApplication.instance() or QApplication([])
        long_title = 'ExpGiftia/azur-promilia-optimizer-cn: ' + '很长的游戏窗口标题测试' * 6
        sample_windows = [
            (101, long_title),
            (102, r'C:\WINDOWS\system32\cmd.exe'),
            (103, 'Azur Promilia Client'),
        ]
        refreshed_windows = sample_windows + [(104, 'New Game Window')]

        orig_lang = get_language()
        dlg = _WindowPickerDialog(
            parent=None,
            windows=sample_windows,
            refresh_callback=lambda: refreshed_windows,
        )
        dlg.setAttribute(Qt.WA_DontShowOnScreen, True)
        dlg.show()
        app.processEvents()
        try:
            self.assertEqual(dlg.window_list.horizontalScrollBarPolicy(), Qt.ScrollBarAlwaysOff)
            self.assertIsInstance(dlg.window_list.verticalScrollBar(), AnimatedScrollBar)
            self.assertIsInstance(dlg.window_list.horizontalScrollBar(), AnimatedScrollBar)
            self.assertIsInstance(dlg.window_list.itemDelegate(), _FlatWindowRowDelegate)
            self.assertIsInstance(dlg.search_bar, FoxoSearchBar)
            self.assertEqual(dlg.refresh_btn._kind, 'refresh')
            self.assertEqual(dlg.window_list.count(), 3)
            self.assertEqual(dlg.window_list.currentRow(), 0)
            self.assertTrue(dlg.btn_ok.isEnabled())
            self.assertEqual(dlg.selected_window(), (101, long_title))

            # 关键词过滤 + 空匹配禁用确定按钮
            dlg.search_bar.setText('nomatch_xyz')
            app.processEvents()
            self.assertEqual(dlg.window_list.count(), 0)
            self.assertFalse(dlg.btn_ok.isEnabled())
            self.assertIn('0 / 3', dlg.count_label.text())
            self.assertFalse(dlg.grab().isNull())

            # 清空检索恢复全部
            dlg.search_bar.clear()
            app.processEvents()
            self.assertEqual(dlg.window_list.count(), 3)
            self.assertTrue(dlg.btn_ok.isEnabled())

            # 搜索框内上下键切换列表选中项
            ev_down = QKeyEvent(QEvent.KeyPress, Qt.Key_Down, Qt.NoModifier)
            app.sendEvent(dlg.search_bar.line_edit, ev_down)
            app.processEvents()
            self.assertEqual(dlg.window_list.currentRow(), 1)
            self.assertEqual(dlg.selected_window(), (102, r'C:\WINDOWS\system32\cmd.exe'))

            ev_up = QKeyEvent(QEvent.KeyPress, Qt.Key_Up, Qt.NoModifier)
            app.sendEvent(dlg.search_bar.line_edit, ev_up)
            app.processEvents()
            self.assertEqual(dlg.window_list.currentRow(), 0)

            # 刷新列表保留之前选中的 hwnd 并更新总数
            dlg.window_list.setCurrentRow(2)
            dlg.refresh_btn.click()
            app.processEvents()
            self.assertEqual(dlg.window_list.count(), 4)
            self.assertEqual(dlg.selected_window(), (103, 'Azur Promilia Client'))

            # 回车确认选中
            dlg.search_bar.returnPressed.emit()
            app.processEvents()
            self.assertEqual(dlg.result(), QDialog.Accepted)

            # 中英文按钮零裁切校验
            for lang in ('zh', 'en'):
                with patch('foxo.config.save_config'):
                    set_language(lang)
                d2 = _WindowPickerDialog(parent=None, windows=sample_windows)
                d2.setAttribute(Qt.WA_DontShowOnScreen, True)
                d2.show()
                app.processEvents()
                try:
                    for btn in (d2.btn_cancel, d2.btn_ok):
                        tw = btn.fontMetrics().horizontalAdvance(btn.text().replace('&', ''))
                        self.assertGreaterEqual(btn.width() - 4, tw)
                        self.assertGreaterEqual(btn.height(), btn.sizeHint().height())
                    self.assertFalse(d2.grab().isNull())
                    for key in ('刷新窗口列表', '未找到匹配的窗口', '共 {n} 个可用窗口', '匹配 {shown} / {total} 个窗口'):
                        self.assertNotEqual(tr(key, n=3, shown=1, total=3), key) if lang == 'en' else None
                finally:
                    d2.close()
                    app.processEvents()
        finally:
            with patch('foxo.config.save_config'):
                set_language(orig_lang)
            dlg.close()
            app.processEvents()


class TestPipelineOptimizations(unittest.TestCase):
    def test_frame_hash_and_dirty_rects_cover_1080p_bottom_edge(self):
        from foxo.capture import frame_hash, frame_hash_local_distance
        from foxo.dxgi_capture import compute_dirty_rects

        f1 = np.full((1080, 1920, 3), 30, dtype=np.uint8)
        f2 = f1.copy()
        # 仅修改 1080p 底部最后 20px（旧版 frame_hash 丢弃底 56px，旧版 dirty_rect 丢弃底 24px）
        f2[1058:1078, 500:1300] = 240

        h1, h2 = frame_hash(f1), frame_hash(f2)
        self.assertGreater(frame_hash_local_distance(h1, h2), 0)

        rects = compute_dirty_rects(f1, f2, block_size=32, threshold=8)
        self.assertTrue(any((y + h) > 1056 for _x, y, _w, h in rects))

    def test_dxgi_ex_distinguishes_unchanged_and_fallback(self):
        from unittest.mock import patch
        from foxo import dxgi_capture

        orig_region = dxgi_capture._dxgi_last_ok_region
        orig_cool = dxgi_capture._dxgi_cooldown_until
        try:
            dxgi_capture._dxgi_last_ok_region = None
            dxgi_capture._dxgi_cooldown_until = 0.0

            frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
            responses = [None, frame, None]

            class _SeqCam:
                width = 1920
                height = 1080

                def grab(self, region=None):
                    return responses.pop(0)

            with patch.object(dxgi_capture, '_get_camera', return_value=_SeqCam()):
                self.assertEqual(dxgi_capture.capture_fullscreen_dxgi_ex(), ('fallback', None))
                st, img = dxgi_capture.capture_fullscreen_dxgi_ex()
                self.assertEqual(st, 'ok')
                self.assertIs(img, frame)
                self.assertEqual(dxgi_capture.capture_fullscreen_dxgi_ex(), ('unchanged', None))
        finally:
            dxgi_capture._dxgi_last_ok_region = orig_region
            dxgi_capture._dxgi_cooldown_until = orig_cool

    def test_merge_lines_isolates_two_columns_below_wide_header(self):
        lines = [
            ([[50, 20], [900, 20], [900, 48], [50, 48]], '装備詳細ステータス一覧'),
            ([[50, 90], [460, 90], [460, 112], [50, 112]], '装着者がスキルを発動した時、'),
            ([[520, 90], [890, 90], [890, 112], [520, 112]], '敵に与える氷属性ダメージが'),
            ([[50, 118], [460, 118], [460, 140], [50, 140]], '自身の攻撃力が上昇する。'),
            ([[520, 118], [890, 118], [890, 140], [520, 140]], '20%増加し、移動速度が下がる。'),
        ]
        merged = _merge_lines_into_paragraphs(lines)
        texts = [t for _b, t, _i in merged]
        self.assertIn('装着者がスキルを発動した時、自身の攻撃力が上昇する。', texts)
        self.assertIn('敵に与える氷属性ダメージが20%増加し、移動速度が下がる。', texts)
        self.assertIn('装備詳細ステータス一覧', texts)

    def test_multi_scale_ocr_uses_rec_only_and_parses_2tuple(self):
        from foxo.ocr_advanced import multi_scale_ocr

        calls = []

        def _fake_ocr(im, use_det=None, use_cls=None, use_rec=None, **_kw):
            calls.append((use_det, use_rec))
            if use_det is False:
                return [['高い文字', 0.95]], [0.01]
            return [([[10, 10], [100, 10], [100, 26], [10, 26]], '低い', 0.40)], [0.01]

        img = np.full((80, 160, 3), 255, dtype=np.uint8)
        res = multi_scale_ocr(_fake_ocr, img, {'box_thresh': 0.5, 'unclip_ratio': 1.5, 'text_score': 0.5})
        self.assertEqual(res[0][1], '高い文字')
        self.assertAlmostEqual(float(res[0][2]), 0.95)
        self.assertIn((False, True), calls)

    def test_admin_only_startup_spec_and_elevation_guard(self):
        import pathlib
        from unittest.mock import patch
        from foxo import __main__ as main_mod
        from foxo import capture as capture_mod

        spec_text = (pathlib.Path(__file__).resolve().parents[1] / 'foxo.spec').read_text(encoding='utf-8')
        self.assertIn('uac_admin=True', spec_text)

        # 1. 已是管理员：直接放行
        args = ['foxo']
        with patch.object(capture_mod, 'is_process_elevated', return_value=True), \
             patch.object(capture_mod, 'relaunch_as_admin') as mock_relaunch, \
             patch.object(main_mod, '_show_admin_required_notice') as mock_notice:
            self.assertIsNone(main_mod.ensure_admin_privileges(args))
        mock_relaunch.assert_not_called()
        mock_notice.assert_not_called()

        # 2. 非管理员首次启动且提权成功：返回 0 退出当前普通进程
        args = ['foxo']
        with patch.object(capture_mod, 'is_process_elevated', return_value=False), \
             patch.object(capture_mod, 'relaunch_as_admin', return_value=True) as mock_relaunch, \
             patch.object(main_mod, '_show_admin_required_notice') as mock_notice:
            self.assertEqual(main_mod.ensure_admin_privileges(args), 0)
        mock_relaunch.assert_called_once_with(extra_args=[main_mod.ELEVATION_RETRY_FLAG])
        mock_notice.assert_not_called()

        # 3. 非管理员取消 UAC 或提权失败：弹窗提示并拒绝启动（返回 1）
        args = ['foxo']
        with patch.object(capture_mod, 'is_process_elevated', return_value=False), \
             patch.object(capture_mod, 'relaunch_as_admin', return_value=False), \
             patch.object(main_mod, '_show_admin_required_notice') as mock_notice:
            self.assertEqual(main_mod.ensure_admin_privileges(args), 1)
        mock_notice.assert_called_once()

        # 4. 重试标记存在仍非管理员：剥离标记且不再循环重启，直接提示并退出
        args = ['foxo', main_mod.ELEVATION_RETRY_FLAG]
        with patch.object(capture_mod, 'is_process_elevated', return_value=False), \
             patch.object(capture_mod, 'relaunch_as_admin') as mock_relaunch, \
             patch.object(main_mod, '_show_admin_required_notice') as mock_notice:
            self.assertEqual(main_mod.ensure_admin_privileges(args), 1)
        self.assertNotIn(main_mod.ELEVATION_RETRY_FLAG, args)
        mock_relaunch.assert_not_called()
        mock_notice.assert_called_once()

    def test_developer_recording_toggle_is_flat_without_zero_margin_card(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from foxo.ui.settings_window import SettingsPanel
        from foxo.ui.widgets import AnimatedSettingCard

        _app = QApplication.instance() or QApplication([])
        panel = SettingsPanel(embedded=True)
        panel.setAttribute(Qt.WA_DontShowOnScreen, True)
        try:
            panel.set_settings_mode('pro', animate=False)
            panel._switch_tab('developer')
            _app.processEvents()
            sw = panel._recording_mode_switch
            self.assertIsNotNone(sw)
            # 确认允许录屏开关行未包裹在 AnimatedSettingCard 中导致文字贴边
            parent = sw.parentWidget()
            while parent is not None and parent is not panel:
                self.assertNotIsInstance(parent, AnimatedSettingCard)
                parent = parent.parentWidget()
        finally:
            panel.close()

    def test_ui_theme_engine_and_settings_switcher(self):
        """集中主题引擎应固定使用浅暖杏配色，自动迁移旧 classic 配置，且设置界面页不再显示配色切换器"""
        import json
        import tempfile
        from unittest.mock import patch
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication, QFrame, QLabel, QWidget
        from foxo.config import DEFAULT_CONFIG, config, load_config
        from foxo.ui.settings_window import SettingsPanel
        from foxo.ui.theme import (
            THEME,
            UI_THEME_KEYS,
            UI_THEME_SOFT,
            apply_theme_to_widget_tree,
            get_ui_theme,
            set_ui_theme,
            tcol,
            thex,
            tqss,
        )

        app = QApplication.instance() or QApplication([])
        orig_theme = get_ui_theme()
        self.assertEqual(DEFAULT_CONFIG['ui_theme'], UI_THEME_SOFT)
        self.assertEqual(UI_THEME_KEYS, (UI_THEME_SOFT,))

        panel = None
        w_root = None
        try:
            set_ui_theme(UI_THEME_SOFT, persist=False)
            self.assertEqual(get_ui_theme(), UI_THEME_SOFT)
            self.assertEqual(thex('#F9ECE6'), '#FFF0E2')
            self.assertEqual(tcol((237, 224, 217), 150).getRgb(), (252, 226, 201, 150))
            self.assertEqual(
                tqss('background: #F9ECE6; border: 1px solid #DECBC2;'),
                'background: #FFF0E2; border: 1px solid #F0CFAF;',
            )

            w_root = QWidget()
            w_child = QFrame(w_root)
            raw_qss = 'QFrame { background: #F9ECE6; border: 1px solid #EADAD3; }'
            w_child.setStyleSheet(raw_qss)
            apply_theme_to_widget_tree(w_root)
            self.assertIn('#FFF0E2', w_child.styleSheet().upper())
            self.assertIn('#F7DEC8', w_child.styleSheet().upper())

            # 传入旧版 'classic' 时仍固定收敛为浅暖杏
            self.assertEqual(set_ui_theme('classic', persist=False), UI_THEME_SOFT)
            self.assertEqual(get_ui_theme(), UI_THEME_SOFT)
            self.assertEqual(config['ui_theme'], UI_THEME_SOFT)
            self.assertEqual(THEME['card_bg'], '#FFF0E2')
            self.assertEqual(thex('#F9ECE6'), '#FFF0E2')
            self.assertEqual(tcol((237, 224, 217), 150).getRgb(), (252, 226, 201, 150))

            config['ui_theme'] = 'classic'
            self.assertEqual(get_ui_theme(), UI_THEME_SOFT)
            apply_theme_to_widget_tree(w_root)
            self.assertIn('#FFF0E2', w_child.styleSheet().upper())

            # load_config() 自动把历史 'classic' 迁移为 'soft_porcelain'
            with tempfile.NamedTemporaryFile('w', suffix='.json', encoding='utf-8', delete=False) as tf:
                json.dump({'ui_theme': 'classic'}, tf)
                tmp_cfg_path = tf.name
            try:
                with patch('foxo.config.CONFIG_FILE', tmp_cfg_path):
                    migrated = load_config()
                self.assertEqual(migrated['ui_theme'], UI_THEME_SOFT)
            finally:
                import os
                os.unlink(tmp_cfg_path)

            # 设置「界面」页不应再存在界面配色切换器或「经典暖瓷」文案
            panel = SettingsPanel(embedded=True)
            panel.setAttribute(Qt.WA_DontShowOnScreen, True)
            panel._switch_tab('ui')
            app.processEvents()
            self.assertFalse(hasattr(panel, '_ui_theme_seg_control'))
            self.assertFalse(hasattr(panel, 'ui_theme_changed'))
            ui_texts = [lbl.text() for lbl in panel.findChildren(QLabel)]
            self.assertFalse(any('经典暖瓷' in t for t in ui_texts))
            self.assertFalse(any('界面配色' in t for t in ui_texts))
        finally:
            if w_root is not None:
                w_root.close()
            if panel is not None:
                panel.close()
            set_ui_theme(orig_theme, persist=False)


if __name__ == '__main__':
    unittest.main()
