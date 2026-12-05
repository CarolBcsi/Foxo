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


if __name__ == '__main__':
    unittest.main()
