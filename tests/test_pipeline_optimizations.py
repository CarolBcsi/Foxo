import os
import unittest
import warnings
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np


class TestRound2PipelineOptimizations(unittest.TestCase):
    def test_bucket_grouped_text_rec_splits_narrow_and_wide_and_preserves_order(self):
        from foxo.worker import _BucketGroupedTextRec

        sess_calls = []

        class _FakeSess:
            active_provider = 'DmlExecutionProvider'

            def __call__(self, batch):
                sess_calls.append(tuple(batch.shape))
                tag_map = {}
                for i in range(batch.shape[0]):
                    tag_map[i] = int(batch[i, 0, 0, 0])
                return ((batch.shape[0], batch.shape[3], tag_map),)

        class _FakeInner:
            rec_image_shape = (3, 48, 320)
            session = _FakeSess()

            def resize_norm_img(self, crop, max_wh_ratio):
                ch, cw = crop.shape[:2]
                out_w = max(1, int(round(48 * max_wh_ratio)))
                arr = np.zeros((3, 48, out_w), dtype=np.float32)
                arr[0, 0, 0] = float(cw)
                return arr

            def postprocess_op(self, preds, return_word_box, wh_ratio_list=None, max_wh_ratio=None):
                bs_n, _w, tag_map = preds
                return [(f'w={tag_map[i]}', 0.99) for i in range(bs_n)]

        grouped = _BucketGroupedTextRec(_FakeInner())
        crops = [
            np.zeros((40, 560, 3), dtype=np.uint8),   # wide -> bucket 896
            np.zeros((40, 100, 3), dtype=np.uint8),   # narrow -> bucket 320
            np.zeros((40, 120, 3), dtype=np.uint8),   # narrow -> bucket 320
        ]
        res, _elapse = grouped(crops, return_word_box=False)

        self.assertEqual([r[0] for r in res], ['w=560', 'w=100', 'w=120'])
        self.assertEqual(len(sess_calls), 2)
        self.assertEqual(sorted(c[0] for c in sess_calls), [1, 2])

    def test_dml_box_reuse_skips_rec_for_clean_unchanged_boxes(self):
        from foxo.worker import _run_rapidocr_dml_box_reuse, _tighten_rapidocr_box

        box_clean = np.array([[100, 100], [220, 100], [220, 130], [100, 130]], dtype=np.float32)
        box_dirty = np.array([[400, 300], [560, 300], [560, 330], [400, 330]], dtype=np.float32)
        rec_crops = []

        class _FakeModel:
            text_det = SimpleNamespace(postprocess_op=SimpleNamespace(box_thresh=0.55, unclip_ratio=1.5))
            text_score = 0.45

            def load_img(self, img):
                return img

            def preprocess(self, img):
                return img, 1.0, 1.0

            def maybe_add_letterbox(self, img, op_record):
                return img, op_record

            def auto_text_det(self, img):
                return np.array([box_clean, box_dirty], dtype=np.float32), 0.01

            def _get_origin_points(self, dt_boxes, op_record, h, w):
                return dt_boxes

            def get_crop_img_list(self, img, sub_dt):
                rec_crops.append(len(sub_dt))
                return [np.zeros((40, 120, 3), dtype=np.uint8) for _ in sub_dt]

            def text_rec(self, crop_list, flag):
                return [('新变化文本', 0.96) for _ in crop_list], 0.01

            def filter_result(self, boxes, rec_res):
                return list(boxes), list(rec_res)

        prev_ocr = [
            (_tighten_rapidocr_box(box_clean.tolist()), '旧不变文本', 0.95),
            (_tighten_rapidocr_box(box_dirty.tolist()), '旧变化文本', 0.95),
        ]
        dirty_rects = [(390, 290, 190, 60)]
        img = np.zeros((720, 1280, 3), dtype=np.uint8)

        out = _run_rapidocr_dml_box_reuse(
            _FakeModel(), img, {'box_thresh': 0.55, 'unclip_ratio': 1.5, 'text_score': 0.45},
            1.0, dirty_rects, prev_ocr,
        )
        self.assertIsNotNone(out)
        self.assertEqual(rec_crops, [1])
        self.assertEqual([item[1] for item in out], ['旧不变文本', '新变化文本'])

    def test_retention_winrt_fast_fails_on_definitive_new_page(self):
        from foxo import worker as worker_mod

        img_1080p = np.zeros((1080, 1920, 3), dtype=np.uint8)
        orig_texts = ['クエスト確認', 'スキル編成', '装備一覧', 'ターゲット詳細']
        new_page_fast = [
            ([[100, 100], [220, 100], [220, 130], [100, 130]], 'システム設定', 0.95),
            ([[100, 180], [220, 180], [220, 210], [100, 210]], '音量調整', 0.95),
            ([[100, 260], [220, 260], [220, 290], [100, 290]], '画質設定', 0.95),
            ([[100, 340], [220, 340], [220, 370], [100, 370]], '操作ガイド', 0.95),
        ]

        with patch.object(worker_mod, '_HAS_WINRT_OCR', True), \
             patch.object(worker_mod._winrt_ocr, 'recognize', return_value=new_page_fast) as mock_fast, \
             patch.object(worker_mod, '_run_winrt_with_tiling') as mock_tile:
            score = worker_mod._check_text_retention_winrt(
                img_1080p, orig_texts, 'ja', 'zh-CN', orig_boxes=None, min_retention=0.55
            )

        self.assertEqual(score, 0.0)
        self.assertGreaterEqual(mock_fast.call_count, 1)
        self.assertEqual(mock_tile.call_count, 0)

    def test_overlay_font_metrics_cache_and_batch_add(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication
        from foxo.ui.overlay import _overlay_font_metrics, TranslationOverlay

        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)

        fm1 = _overlay_font_metrics(16, QFont.Bold)
        fm2 = _overlay_font_metrics(16, QFont.Bold)
        self.assertIs(fm1, fm2)

        ov = TranslationOverlay()
        try:
            ov.set_geometry(0, 0, 1280, 720)
            ov.begin_batch(2)
            ov.add_results_batch([
                ([[40, 40], [160, 40], [160, 70], [40, 70]], '攻击力', None),
                ([[40, 120], [160, 120], [160, 150], [40, 150]], '防御力', None),
            ])
            ov.finish_batch()
            self.assertEqual(len(ov.labels), 2)
            self.assertTrue(ov.updatesEnabled())
        finally:
            ov.hide_overlay()
            ov.close()

    def test_capture_get_mss_no_deprecation_warning(self):
        import foxo.capture as cap_mod

        if hasattr(cap_mod._tls, 'mss'):
            try:
                cap_mod._tls.mss.close()
            except Exception:
                pass
            delattr(cap_mod._tls, 'mss')

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always', DeprecationWarning)
            sct = cap_mod._get_mss()
            self.assertIsNotNone(sct)
            dep_msgs = [str(w.message) for w in caught if issubclass(w.category, DeprecationWarning)]
            self.assertEqual(dep_msgs, [])

    def test_worker_text_sim_rapidfuzz_and_fallback_parity(self):
        import foxo.worker as worker_mod

        orig_flag = worker_mod._HAS_RAPIDFUZZ
        pairs = [
            ('攻撃力アップ120%', '攻撃力アップ120%'),
            ('スキル発動時に攻撃力上昇', 'スキル発動時に防御力上昇'),
            ('装備編成', 'システム設定'),
        ]
        try:
            self.assertTrue(orig_flag)
            rf_ratios = [worker_mod._text_sim_ratio(a, b) for a, b in pairs]
            rf_pairs = [worker_mod._text_sim_and_matched(a, b) for a, b in pairs]

            worker_mod._HAS_RAPIDFUZZ = False
            dl_ratios = [worker_mod._text_sim_ratio(a, b) for a, b in pairs]
            dl_pairs = [worker_mod._text_sim_and_matched(a, b) for a, b in pairs]

            for (r1, _m1), (r2, _m2) in zip(rf_pairs, dl_pairs):
                self.assertAlmostEqual(r1, r2, delta=0.05)
            for rr, dr in zip(rf_ratios, dl_ratios):
                self.assertAlmostEqual(rr, dr, delta=0.05)
        finally:
            worker_mod._HAS_RAPIDFUZZ = orig_flag

    def test_ocr_models_fp16_resolution_and_directml_routing(self):
        import tempfile
        from unittest.mock import MagicMock
        import rapidocr_onnxruntime
        from foxo import config as cfg_mod
        from foxo import ocr_models
        from foxo import worker as worker_mod
        from foxo.config import config

        with tempfile.TemporaryDirectory() as tmpdir:
            fp32_rec = os.path.join(tmpdir, 'japan_PP-OCRv4_rec_mobile.onnx')
            fp16_rec = os.path.join(tmpdir, 'japan_PP-OCRv4_rec_mobile_fp16.onnx')
            fp32_dict = os.path.join(tmpdir, 'japan_dict.txt')
            det_fp16 = os.path.join(tmpdir, ocr_models.DET_FP16_ONNX_NAME)

            with open(fp32_rec, 'wb') as f:
                f.write(b'x' * (ocr_models.FP16_MIN_BYTES + 10))
            with open(fp32_dict, 'w', encoding='utf-8') as f:
                f.write('あ\n')
            # 不存在 _fp16 文件时返回原路径
            self.assertEqual(ocr_models.get_fp16_sibling_path(fp32_rec), fp32_rec)

            # 创建有效体积的 _fp16 与 det_fp16 文件后优先解析 FP16
            with open(fp16_rec, 'wb') as f:
                f.write(b'h' * (ocr_models.FP16_MIN_BYTES + 10))
            with open(det_fp16, 'wb') as f:
                f.write(b'd' * (ocr_models.FP16_MIN_BYTES + 10))
            self.assertEqual(ocr_models.get_fp16_sibling_path(fp32_rec), fp16_rec)

            orig_models_dir = getattr(cfg_mod, 'OCR_MODELS_DIR', None)
            orig_bundle_dir = getattr(cfg_mod, 'BUNDLE_DIR', '')
            orig_dml = config.get('use_directml')
            orig_fp16 = config.get('ocr_directml_fp16')
            orig_jp = config.get('ocr_rapid_jp_model')
            calls = []

            def _fake_rapid(**kwargs):
                calls.append(dict(kwargs))
                if any('fp16' in str(v) for v in kwargs.values()):
                    raise RuntimeError('simulated fp16 init fail')
                m = MagicMock()
                m.text_rec = MagicMock()
                return m

            try:
                cfg_mod.OCR_MODELS_DIR = tmpdir
                cfg_mod.BUNDLE_DIR = tmpdir
                self.assertEqual(ocr_models.get_det_fp16_model_path(), det_fp16)

                worker_mod.reset_ocr_engine()
                config['use_directml'] = True
                config['ocr_directml_fp16'] = True
                config['ocr_rapid_jp_model'] = True

                # 1. FP16 加载异常时自动回退至 FP32 日文模型
                with patch.object(rapidocr_onnxruntime, 'RapidOCR', side_effect=_fake_rapid), \
                     patch.object(worker_mod, 'is_directml_available', return_value=True), \
                     patch.object(worker_mod, 'get_japan_rec_model_paths', return_value=(fp32_rec, fp32_dict)):
                    m1 = worker_mod._get_ocr()
                    self.assertIsNotNone(m1)
                    self.assertEqual(len(calls), 2)
                    self.assertEqual(calls[0].get('rec_model_path'), fp16_rec)
                    self.assertEqual(calls[0].get('det_model_path'), det_fp16)
                    self.assertEqual(calls[1].get('rec_model_path'), fp32_rec)
                    self.assertNotIn('det_model_path', calls[1])

                # 2. 正常加载 FP16 并随 ocr_directml_fp16=False 切换回 FP32
                calls2 = []

                def _ok_rapid(**kwargs):
                    calls2.append(dict(kwargs))
                    m = MagicMock()
                    m.text_rec = MagicMock()
                    return m

                worker_mod.reset_ocr_engine()
                with patch.object(rapidocr_onnxruntime, 'RapidOCR', side_effect=_ok_rapid), \
                     patch.object(worker_mod, 'is_directml_available', return_value=True), \
                     patch.object(worker_mod, 'get_japan_rec_model_paths', return_value=(fp32_rec, fp32_dict)):
                    worker_mod._get_ocr()
                    config['ocr_directml_fp16'] = False
                    worker_mod._get_ocr()
                    self.assertEqual(len(calls2), 2)
                    self.assertEqual(calls2[0].get('rec_model_path'), fp16_rec)
                    self.assertEqual(calls2[0].get('det_model_path'), det_fp16)
                    self.assertEqual(calls2[1].get('rec_model_path'), fp32_rec)
                    self.assertNotIn('det_model_path', calls2[1])
            finally:
                worker_mod.reset_ocr_engine()
                if orig_models_dir is None:
                    if hasattr(cfg_mod, 'OCR_MODELS_DIR'):
                        delattr(cfg_mod, 'OCR_MODELS_DIR')
                else:
                    cfg_mod.OCR_MODELS_DIR = orig_models_dir
                cfg_mod.BUNDLE_DIR = orig_bundle_dir
                config['use_directml'] = orig_dml
                if orig_fp16 is None:
                    config.pop('ocr_directml_fp16', None)
                else:
                    config['ocr_directml_fp16'] = orig_fp16
                config['ocr_rapid_jp_model'] = orig_jp

    def test_foxo_spec_includes_rapidfuzz_and_fp16_models(self):
        spec_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'foxo.spec')
        with open(spec_path, 'r', encoding='utf-8') as f:
            spec_text = f.read()
        self.assertIn('rapidfuzz', spec_text)
        self.assertIn("'.onnx'", spec_text)

    def test_reset_dedup_state_preserves_ocr_session_and_bumps_epoch(self):
        from foxo import worker as worker_mod

        orig_ocr = worker_mod._state.ocr_model
        orig_sig = worker_mod._state.ocr_model_sig
        sentinel = object()
        try:
            worker_mod._state.ocr_model = sentinel
            worker_mod._state.ocr_model_sig = ('sig', 1)
            worker_mod._state.last_texts_hash = 'abc'
            epoch_before = worker_mod._state.epoch

            worker_mod.reset_dedup_state()

            self.assertIs(worker_mod._state.ocr_model, sentinel)
            self.assertEqual(worker_mod._state.ocr_model_sig, ('sig', 1))
            self.assertIsNone(worker_mod._state.last_texts_hash)
            self.assertGreater(worker_mod._state.epoch, epoch_before)
        finally:
            worker_mod._state.ocr_model = orig_ocr
            worker_mod._state.ocr_model_sig = orig_sig

    def test_merge_nearby_rects_merges_contained_and_overlapping_rects(self):
        from foxo.dxgi_capture import merge_nearby_rects

        merged = merge_nearby_rects([(0, 0, 500, 50), (100, 0, 50, 50)], gap=16)
        self.assertEqual(merged, [(0, 0, 500, 50)])

        merged2 = merge_nearby_rects([(10, 10, 200, 40), (150, 20, 80, 30)], gap=16)
        self.assertEqual(merged2, [(10, 10, 220, 40)])

    def test_close_thread_mss_releases_thread_local_instance(self):
        from unittest.mock import MagicMock
        from foxo import capture as cap_mod

        fake_sct = MagicMock()
        cap_mod._tls.mss = fake_sct
        cap_mod.close_thread_mss()
        fake_sct.close.assert_called_once()
        self.assertIsNone(getattr(cap_mod._tls, 'mss', None))

    def test_temporal_filter_evicts_decayed_zero_entries(self):
        from foxo import ocr_advanced

        ocr_advanced.reset_temporal_filter()
        try:
            ocr_advanced.temporal_filter(['一時的テキスト'], min_frames=2)
            self.assertEqual(len(ocr_advanced._text_frame_count), 1)
            ocr_advanced.temporal_filter(['別テキスト'], min_frames=2)
            self.assertNotIn(ocr_advanced.normalize_text('一時的テキスト'), ocr_advanced._text_frame_count)
        finally:
            ocr_advanced.reset_temporal_filter()

    def test_incremental_cpu_ocr_does_not_retighten_retained_boxes(self):
        from foxo import worker as worker_mod
        from foxo.config import config

        worker_mod.reset_dedup_state()
        orig_cfg = {
            k: config.get(k)
            for k in (
                'enable_incremental_ocr', 'use_directml', 'enable_cache',
                'enable_temporal_filter', 'adaptive_overlay_color', 'translation_mode',
                'ocr_engine', 'capture_engine',
            )
        }
        try:
            config['enable_incremental_ocr'] = True
            config['use_directml'] = False
            config['enable_cache'] = False
            config['enable_temporal_filter'] = False
            config['adaptive_overlay_color'] = False
            config['translation_mode'] = 'local'
            config['ocr_engine'] = 'rapidocr'
            config['capture_engine'] = 'mss'

            retained_box = [[20.0, 20.0], [180.0, 20.0], [180.0, 60.0], [20.0, 60.0]]
            frame1 = np.full((300, 400, 3), 20, dtype=np.uint8)
            frame2 = frame1.copy()
            # 仅在右下角制造脏矩形，不与 retained_box (20..180, 20..60) 相交
            frame2[220:280, 260:380] = 240

            worker_mod._state.prev_frame = frame1
            worker_mod._state.prev_ocr_results = [(retained_box, 'オプション', 0.99)]

            def _fake_crop_ocr(crop, src_lang, mode, use_multi_scale=False, **kw):
                return [([[10.0, 10.0], [90.0, 10.0], [90.0, 40.0], [10.0, 40.0]], '新規項目', 0.99)], 1.0

            w = worker_mod.TranslationWorker(
                src_lang='ja', dest_lang='zh-CN', mode='fullscreen', provider='ai',
                initial_frame=frame2, local_only=True,
            )
            with patch.object(worker_mod, '_should_use_winrt', return_value=False), \
                 patch.object(worker_mod, 'is_directml_available', return_value=False), \
                 patch.object(worker_mod, '_run_ocr_on_image', side_effect=_fake_crop_ocr):
                w.run()

            stored = worker_mod._state.prev_ocr_results
            self.assertTrue(stored)
            retained_after = [b for b, t, _ in stored if t == 'オプション']
            self.assertEqual(len(retained_after), 1)
            self.assertEqual(retained_after[0], retained_box)
        finally:
            for k, v in orig_cfg.items():
                config[k] = v
            worker_mod.reset_dedup_state()

    def test_window_drag_recomputes_anchored_center_for_new_offset(self):
        from foxo import worker as worker_mod
        from foxo.config import config

        worker_mod.reset_dedup_state()
        orig_cfg = {
            k: config.get(k)
            for k in (
                'enable_incremental_ocr', 'enable_cache', 'enable_temporal_filter',
                'adaptive_overlay_color', 'translation_mode', 'ocr_engine', 'capture_engine',
            )
        }
        try:
            config['enable_incremental_ocr'] = False
            config['enable_cache'] = False
            config['enable_temporal_filter'] = False
            config['adaptive_overlay_color'] = False
            config['translation_mode'] = 'local'
            config['ocr_engine'] = 'rapidocr'
            config['capture_engine'] = 'mss'

            img = np.zeros((300, 600, 3), dtype=np.uint8)
            centered_boxes = [
                ([[250.0, 40.0], [350.0, 40.0], [350.0, 68.0], [250.0, 68.0]], 'カスタム', 0.99),
                ([[230.0, 90.0], [370.0, 90.0], [370.0, 118.0], [230.0, 118.0]], 'バランス', 0.99),
            ]
            # 模拟窗口先位于 x=100，后向右拖动到 x=500（局部中心均为 300）
            emitted_styles = []
            w1 = worker_mod.TranslationWorker(
                src_lang='ja', dest_lang='zh-CN', mode='window', target_hwnd=1234,
                provider='ai', local_only=True,
            )
            w1.result_ready.connect(lambda _b, _t, st: emitted_styles.append(dict(st)))
            with patch.object(worker_mod, 'is_window_valid', return_value=True), \
                 patch.object(worker_mod, 'is_window_foreground', return_value=True), \
                 patch.object(worker_mod, 'get_window_rect', return_value=(100, 50, 600, 300)), \
                 patch.object(worker_mod, '_should_use_winrt', return_value=False), \
                 patch.object(worker_mod, 'is_directml_available', return_value=False), \
                 patch.object(worker_mod, '_run_ocr_on_image', return_value=(centered_boxes, 1.0)), \
                 patch.object(worker_mod, 'capture_region', return_value=img), \
                 patch.object(worker_mod, 'lookup_glossary_exact', side_effect=lambda t: {'カスタム': '自定义', 'バランス': '平衡'}.get(t)):
                w1.run()
            self.assertTrue(emitted_styles)
            self.assertAlmostEqual(emitted_styles[0]['anchor_cx'], 400.0, delta=1.5)

            # 拖动窗口到 x=500 并新增一行触发重新发射，原位锚定条目必须使用新 offset_x=500
            emitted_styles_2 = []
            centered_boxes_2 = centered_boxes + [
                ([[240.0, 140.0], [360.0, 140.0], [360.0, 168.0], [240.0, 168.0]], 'システム', 0.99),
            ]
            w2 = worker_mod.TranslationWorker(
                src_lang='ja', dest_lang='zh-CN', mode='window', target_hwnd=1234,
                provider='ai', local_only=True,
            )
            w2.result_ready.connect(lambda _b, _t, st: emitted_styles_2.append(dict(st)))
            with patch.object(worker_mod, 'is_window_valid', return_value=True), \
                 patch.object(worker_mod, 'is_window_foreground', return_value=True), \
                 patch.object(worker_mod, 'get_window_rect', return_value=(500, 50, 600, 300)), \
                 patch.object(worker_mod, '_should_use_winrt', return_value=False), \
                 patch.object(worker_mod, 'is_directml_available', return_value=False), \
                 patch.object(worker_mod, '_run_ocr_on_image', return_value=(centered_boxes_2, 1.0)), \
                 patch.object(worker_mod, 'capture_region', return_value=img), \
                 patch.object(worker_mod, 'lookup_glossary_exact', side_effect=lambda t: {'カスタム': '自定义', 'バランス': '平衡', 'システム': '系统'}.get(t)):
                w2.run()
            self.assertEqual(len(emitted_styles_2), 3)
            self.assertAlmostEqual(emitted_styles_2[0]['anchor_cx'], 800.0, delta=1.5)
        finally:
            for k, v in orig_cfg.items():
                config[k] = v
            worker_mod.reset_dedup_state()

    def test_partial_ai_failure_rolls_back_last_texts_hash_and_emits_error(self):
        from foxo import worker as worker_mod
        from foxo.config import config

        worker_mod.reset_dedup_state()
        orig_cfg = {
            k: config.get(k)
            for k in (
                'enable_incremental_ocr', 'enable_cache', 'enable_temporal_filter',
                'adaptive_overlay_color', 'translation_mode', 'ocr_engine', 'capture_engine',
                'ai', 'ai_turbo_concurrency', 'ai_turbo_chunk_size',
            )
        }
        try:
            config['enable_incremental_ocr'] = False
            config['enable_cache'] = False
            config['enable_temporal_filter'] = False
            config['adaptive_overlay_color'] = False
            config['translation_mode'] = 'online'
            config['ocr_engine'] = 'rapidocr'
            config['capture_engine'] = 'mss'
            config['ai_turbo_concurrency'] = True
            config['ai_turbo_chunk_size'] = 1
            config['ai'] = {
                'base_url': 'https://api.example.com/v1',
                'api_key': 'sk-test',
                'model': 'qwen-flash',
            }

            img = np.zeros((300, 600, 3), dtype=np.uint8)
            boxes = [
                ([[20.0, 20.0], [220.0, 20.0], [220.0, 50.0], [20.0, 50.0]], '冒険の始まりですね', 0.99),
                ([[20.0, 120.0], [220.0, 120.0], [220.0, 150.0], [20.0, 150.0]], '森の奥へ進みましょう', 0.99),
            ]

            def _partial_chunk(batch, *_args, **_kwargs):
                orig_idx, text = batch[0]
                if orig_idx == 0:
                    return {0: '冒险开始了呢'}, ''
                return {}, 'HTTP 500: upstream error'

            errors = []
            w = worker_mod.TranslationWorker(
                src_lang='ja', dest_lang='zh-CN', mode='fullscreen', provider='ai',
                initial_frame=img, local_only=False,
            )
            w.finished_error.connect(errors.append)
            with patch.object(worker_mod, '_should_use_winrt', return_value=False), \
                 patch.object(worker_mod, 'is_directml_available', return_value=False), \
                 patch.object(worker_mod, '_run_ocr_on_image', return_value=(boxes, 1.0)), \
                 patch.object(worker_mod, 'lookup_glossary_exact', return_value=None), \
                 patch('foxo.translation.translate_ai_chunk', side_effect=_partial_chunk):
                w.run()

            self.assertEqual(len(errors), 1)
            self.assertIn('500', errors[0])
            # 必须清空 last_texts_hash 以便下次轮询自动重试未译片段
            self.assertIsNone(worker_mod._state.last_texts_hash)
        finally:
            for k, v in orig_cfg.items():
                config[k] = v
            worker_mod.reset_dedup_state()

    def test_color_sampler_saturated_solid_button_keeps_outer_ring(self):
        from foxo.color_sampler import sample_box_style

        # 纯橙色按钮底色 (#FF9500)，框内四角模拟被深色字笔画污染；
        # 跨通道 std 曾错误把纯橙外环判成杂色(>48)从而切去读框内黑字
        img = np.zeros((80, 160, 3), dtype=np.uint8)
        img[:, :] = (255, 149, 0)
        img[20:60, 20:140] = (15, 15, 20)
        box = [[20, 20], [140, 20], [140, 60], [20, 60]]
        style = sample_box_style(img, box)
        self.assertEqual(style['bg'], (255, 149, 0))

    def test_region_dxgi_unchanged_short_circuits_without_mss_fallback(self):
        from foxo import worker as worker_mod
        from foxo.config import config

        worker_mod.reset_dedup_state()
        orig_cfg = {
            k: config.get(k)
            for k in ('capture_engine', 'allow_screen_recording')
        }
        try:
            config['capture_engine'] = 'dxgi'
            config['allow_screen_recording'] = False
            worker_mod._state.prev_frame = np.zeros((100, 200, 3), dtype=np.uint8)

            w = worker_mod.TranslationWorker(
                src_lang='ja', dest_lang='zh-CN', mode='region',
                region=(10, 20, 200, 100), provider='ai', local_only=True,
            )
            with patch.object(worker_mod, '_HAS_DXGI', True), \
                 patch.object(worker_mod, '_dxgi_warmup'), \
                 patch.object(worker_mod, 'capture_region_dxgi_ex', return_value=('unchanged', None)), \
                 patch.object(worker_mod, 'capture_region', side_effect=AssertionError('should not fallback to mss')), \
                 patch.object(worker_mod, '_run_ocr_on_image', side_effect=AssertionError('should not run OCR')):
                w.run()
        finally:
            for k, v in orig_cfg.items():
                config[k] = v
            worker_mod.reset_dedup_state()

    def test_ocr_models_prefers_bundled_v5_over_stale_user_v4(self):
        import os
        import tempfile
        from foxo import config as cfg_mod
        from foxo import ocr_models

        with tempfile.TemporaryDirectory() as tmpdir:
            user_dir = os.path.join(tmpdir, 'user_models')
            bundle_root = os.path.join(tmpdir, 'bundle')
            bundle_ocr = os.path.join(bundle_root, 'models', 'ocr')
            os.makedirs(user_dir, exist_ok=True)
            os.makedirs(bundle_ocr, exist_ok=True)

            # 用户目录残留旧版 PP-OCRv4，内置目录已有新版 PP-OCRv5
            v4_rec = os.path.join(user_dir, ocr_models.JAPAN_REC_ONNX_NAME)
            v5_rec = os.path.join(bundle_ocr, ocr_models.PPOCR_V5_REC_ONNX_NAME)
            v5_dict = os.path.join(bundle_ocr, ocr_models.PPOCR_V5_DICT_NAME)
            with open(v4_rec, 'wb') as f:
                f.write(b'\x00' * (ocr_models.JAPAN_REC_MIN_BYTES + 16))
            with open(v5_rec, 'wb') as f:
                f.write(b'\x00' * (ocr_models.JAPAN_REC_MIN_BYTES + 16))
            with open(v5_dict, 'w', encoding='utf-8') as f:
                f.write('あ\n')

            with patch.object(cfg_mod, 'OCR_MODELS_DIR', user_dir), \
                 patch.object(cfg_mod, 'BUNDLE_DIR', bundle_root):
                rec_path, dict_path = ocr_models.get_japan_rec_model_paths()
                self.assertEqual(rec_path, v5_rec)
                self.assertEqual(dict_path, v5_dict)

    def test_wgc_session_generation_discards_orphaned_start_after_release(self):
        from foxo import wgc_capture as wgc_mod

        stopped = []

        class _FakeSession:
            def __init__(self, hwnd):
                self.hwnd = hwnd

            def start(self, timeout_sec=1.2):
                # 模拟 start() 阻塞期间外部调用了 release_wgc_capture()
                wgc_mod.release_wgc_capture()
                return True

            def is_alive(self):
                return True

            def stop(self):
                stopped.append(self.hwnd)

        orig_avail = wgc_mod._WGC_AVAILABLE
        try:
            wgc_mod.release_wgc_capture()
            wgc_mod._cooldown_map.clear()
            wgc_mod._WGC_AVAILABLE = True
            with patch.object(wgc_mod, '_is_real_visible_window', return_value=True), \
                 patch.object(wgc_mod, '_WgcWindowSession', _FakeSession):
                sess = wgc_mod._get_or_start_session(12345)
                self.assertIsNone(sess)
                self.assertIsNone(wgc_mod._session)
                self.assertEqual(stopped, [12345])
        finally:
            wgc_mod._WGC_AVAILABLE = orig_avail
            wgc_mod.release_wgc_capture()

    def test_merge_lines_into_paragraphs_leading_blank_text_no_index_error(self):
        from foxo.worker import _merge_lines_into_paragraphs

        lines = [
            ([[10, 10], [200, 10], [200, 34], [10, 34]], '   '),
            ([[10, 38], [200, 38], [200, 62], [10, 62]], 'テスト文章です'),
        ]
        merged = _merge_lines_into_paragraphs(lines)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0][1], 'テスト文章です')

    def test_multi_scale_ocr_applies_detect_width_and_scales_boxes_back(self):
        from foxo.ocr_advanced import multi_scale_ocr

        seen_widths = []

        def _fake_ocr(inp, use_cls=False, **kwargs):
            seen_widths.append(inp.shape[1])
            return [([[50.0, 40.0], [150.0, 40.0], [150.0, 70.0], [50.0, 70.0]], 'テスト', 0.96)], 0.01

        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        res = multi_scale_ocr(_fake_ocr, img, {}, detect_width=640)
        self.assertEqual(seen_widths, [640])
        self.assertEqual(len(res), 1)
        box, text, conf = res[0]
        self.assertEqual(text, 'テスト')
        self.assertAlmostEqual(conf, 0.96, places=2)
        self.assertAlmostEqual(box[0][0], 100.0, places=1)
        self.assertAlmostEqual(box[0][1], 80.0, places=1)
        self.assertAlmostEqual(box[2][0], 300.0, places=1)
        self.assertAlmostEqual(box[2][1], 140.0, places=1)

        seen_widths.clear()
        res_full = multi_scale_ocr(_fake_ocr, img, {}, detect_width=0)
        self.assertEqual(seen_widths, [1280])
        self.assertAlmostEqual(res_full[0][0][0][0], 50.0, places=1)

    def test_multi_scale_ocr_recheck_does_not_corrupt_subsequent_box_scale(self):
        from foxo.ocr_advanced import multi_scale_ocr

        call_count = [0]

        def _fake_ocr(inp, use_cls=False, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                # Stage 1 (detect_width=640 on 1280x720 -> det_scale=0.5):
                # item 0 has orig_h=16 (<22) and triggers Stage-2 recheck (r_scale=2.0);
                # item 1 is a normal box that must still scale back by 1 / det_scale = 2.0.
                return [
                    ([[20.0, 20.0], [80.0, 20.0], [80.0, 28.0], [20.0, 28.0]], '小文字', 0.60),
                    ([[100.0, 100.0], [200.0, 100.0], [200.0, 130.0], [100.0, 130.0]], '通常文字', 0.95),
                ], 0.01
            # Stage 2 crop recheck for item 0
            return [([[0.0, 0.0], [100.0, 0.0], [100.0, 30.0], [0.0, 30.0]], '小文字補完', 0.92)], 0.01

        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        res = multi_scale_ocr(_fake_ocr, img, {}, detect_width=640)
        self.assertEqual(call_count[0], 2)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0][1], '小文字補完')
        box1, text1, _ = res[1]
        self.assertEqual(text1, '通常文字')
        self.assertAlmostEqual(box1[0][0], 200.0, places=1)
        self.assertAlmostEqual(box1[0][1], 200.0, places=1)
        self.assertAlmostEqual(box1[2][0], 400.0, places=1)
        self.assertAlmostEqual(box1[2][1], 260.0, places=1)

    def test_worker_reexports_text_filter_and_ocr_layout_modules(self):
        from foxo import ocr_layout, text_filter, worker as worker_mod

        self.assertIs(worker_mod._should_translate, text_filter._should_translate)
        self.assertIs(worker_mod._clean_ocr_text, text_filter._clean_ocr_text)
        self.assertIs(worker_mod._texts_hash, text_filter._texts_hash)
        self.assertIs(worker_mod._merge_lines_into_paragraphs, ocr_layout._merge_lines_into_paragraphs)
        self.assertIs(worker_mod._match_prev_anchored_items, ocr_layout._match_prev_anchored_items)
        self.assertIs(worker_mod._expand_dirty_rects_for_boxes, ocr_layout._expand_dirty_rects_for_boxes)


if __name__ == '__main__':
    unittest.main()
