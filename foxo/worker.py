"""后台翻译工作线程：多 OCR 后端（WinRT 原生 / RapidOCR）+ 真局部增量更新 + 原位底色采样"""

import time
import math
import queue
import threading
import numpy as np
from concurrent.futures import as_completed, TimeoutError as FuturesTimeoutError

from PySide6.QtCore import QThread, Signal

from foxo.translation import (
    translate_one, translate_batch_non_ai,
    translate_pool, get_translate_pool,
    lookup_glossary_exact, lookup_glossary_fast,
    abort_cancel_event, build_ai_static_system_prompt,
)
from foxo.capture import (
    get_window_rect, is_window_valid, is_window_foreground,
    capture_fullscreen, capture_region, close_thread_mss,
    frame_hash, frame_hash_distance, frame_hash_local_distance,
)
from foxo.clipboard_translate import lookup_clipboard_echo
from foxo.color_sampler import sample_box_style
from foxo.config import config
from foxo.state import TranslationState
from foxo.text_filter import (
    _HAS_RAPIDFUZZ,
    _clean_ocr_text,
    _count_lang_chars,
    _extract_digits,
    _is_copyright_or_english_footer,
    _is_ocr_noise_garbage,
    _is_redundant_identical_translation,
    _is_simplified_chinese_text,
    _is_untranslated_echo,
    _is_url_or_meaningless,
    _normalize_ocr_text,
    _should_translate,
    _strip_leading_geom_icon,
    _text_sim_and_matched as _tf_text_sim_and_matched,
    _text_sim_ratio as _tf_text_sim_ratio,
    _texts_hash,
)
from foxo.ocr_layout import (
    _box_intersects_rect,
    _box_rect,
    _expand_dirty_rects_for_boxes,
    _has_anchored_stroke_change,
    _infer_box_alignments,
    _match_prev_anchored_items,
    _merge_lines_into_paragraphs,
    _merge_same_row_fragments,
    _select_keep_pending_boxes,
    _split_dense_horizontal_box,
    _tighten_rapidocr_box,
    _to_float,
)


def _text_sim_ratio(a: str, b: str, cutoff: float = 0.0) -> float:
    return _tf_text_sim_ratio(a, b, cutoff=cutoff, use_rapidfuzz=_HAS_RAPIDFUZZ)


def _text_sim_and_matched(a: str, b: str):
    return _tf_text_sim_and_matched(a, b, use_rapidfuzz=_HAS_RAPIDFUZZ)

# 全局翻译状态实例
_state = TranslationState()

# 黄金级引擎（DXGI / 脏矩形）
try:
    from foxo.dxgi_capture import (
        is_available as _dxgi_available,
        capture_fullscreen_dxgi,
        capture_region_dxgi,
        capture_fullscreen_dxgi_ex,
        capture_region_dxgi_ex,
        compute_dirty_rects,
        merge_nearby_rects,
        pad_rects,
        warmup as _dxgi_warmup,
    )
    _HAS_DXGI = _dxgi_available()
except ImportError:
    _HAS_DXGI = False
    capture_fullscreen_dxgi_ex = None
    capture_region_dxgi_ex = None
    compute_dirty_rects = None
    merge_nearby_rects = None
    pad_rects = None

# WGC 窗口级独立抓取（开启「允许录屏（演示模式）」时用于防自捕获）
try:
    from foxo.wgc_capture import (
        capture_window_wgc,
        capture_window_wgc_ex,
        capture_fullscreen_wgc,
        capture_fullscreen_wgc_ex,
        capture_region_wgc,
        capture_region_wgc_ex,
    )
except ImportError:
    capture_window_wgc = None
    capture_window_wgc_ex = None
    capture_fullscreen_wgc = None
    capture_fullscreen_wgc_ex = None
    capture_region_wgc = None
    capture_region_wgc_ex = None


def _use_wgc_capture() -> bool:
    return bool(config.get('allow_screen_recording', False))

# WinRT Windows 原生 OCR
try:
    from foxo import ocr_winrt as _winrt_ocr
    _HAS_WINRT_OCR = _winrt_ocr.is_available()
except ImportError:
    _winrt_ocr = None
    _HAS_WINRT_OCR = False

try:
    from foxo.translate_cache import get_batch as _cache_get_batch
    from foxo.translate_cache import put_batch as _cache_put_batch
    from foxo.translate_cache import clear as _cache_clear
    _HAS_CACHE = True
except ImportError:
    _HAS_CACHE = False

try:
    from foxo.ocr_advanced import multi_scale_ocr, temporal_filter, reset_temporal_filter
    _HAS_ADV_OCR = True
except ImportError:
    _HAS_ADV_OCR = False

try:
    from foxo.ocr_models import (
        is_directml_available,
        invalidate_ocr_model_cache,
        get_japan_rec_model_paths,
        is_japan_rec_model_ready,
        get_fp16_sibling_path,
        get_det_fp16_model_path,
        get_v5_det_model_path,
    )
except ImportError:
    def is_directml_available():
        return False

    def invalidate_ocr_model_cache():
        return None

    def get_japan_rec_model_paths():
        return None, None

    def is_japan_rec_model_ready():
        return False

    def get_fp16_sibling_path(onnx_path):
        return onnx_path

    def get_det_fp16_model_path():
        return None

    def get_v5_det_model_path():
        return None

_ocr_lock = threading.RLock()


_DML_REC_NARROW_BUCKETS = (320, 512, 640)
_DML_REC_WIDE_BUCKETS = (896, 1152, 1536)
_DML_REC_WIDTH_BUCKETS = _DML_REC_NARROW_BUCKETS + _DML_REC_WIDE_BUCKETS
_DML_REC_WIDE_THRESH = 640
_DML_REC_NARROW_BATCH = 8
_DML_REC_WIDE_BATCH = 4
_DML_PAD_BUFFERS = {}


def _dml_target_bucket(req_w):
    if req_w <= _DML_REC_WIDE_THRESH:
        bw = next((b for b in _DML_REC_NARROW_BUCKETS if req_w <= b), _DML_REC_WIDE_THRESH)
        return bw, _DML_REC_NARROW_BATCH
    bw = next((b for b in _DML_REC_WIDE_BUCKETS if req_w <= b), ((req_w + 255) // 256) * 256)
    return bw, _DML_REC_WIDE_BATCH


def _run_dml_bucketed_rec(session, in_names, out_names, input_content, meta_out=None):
    """对 DirectML 识别输入做分档微批与固定宽度分桶填充（复用预分配缓冲区），消除宽行大 batch 性能断崖与 DX12 重编译"""
    if (isinstance(input_content, np.ndarray)
            and input_content.ndim == 4
            and input_content.shape[2] == 48
            and len(in_names) == 1):
        n, c, h, w = input_content.shape
        if n <= 0:
            return session.run(out_names, {in_names[0]: input_content})
        target_w, target_n = _dml_target_bucket(w)

        primary_chunks = []
        extra_chunks = None
        last_t_pad = None
        last_t_keep = None
        for start in range(0, n, target_n):
            chunk = input_content[start:start + target_n]
            cn = chunk.shape[0]
            if cn == target_n and w == target_w:
                feed = np.ascontiguousarray(chunk) if not chunk.flags['C_CONTIGUOUS'] else chunk
            else:
                buf_key = (target_n, c, h, target_w, str(input_content.dtype))
                feed = _DML_PAD_BUFFERS.get(buf_key)
                if feed is None:
                    feed = np.zeros((target_n, c, h, target_w), dtype=input_content.dtype)
                    _DML_PAD_BUFFERS[buf_key] = feed
                feed[:cn, :, :, :w] = chunk
                if w < target_w:
                    feed[:cn, :, :, w:] = 0
                if cn < target_n:
                    feed[cn:] = 0
            out = session.run(out_names, {in_names[0]: feed})
            if not (out and isinstance(out[0], np.ndarray) and out[0].ndim == 3):
                if n <= target_n:
                    return out
                return session.run(out_names, {in_names[0]: input_content})
            arr = out[0]
            t_pad = arr.shape[1]
            if w < target_w:
                t_keep = min(t_pad, int(math.ceil(t_pad * (w / float(target_w)))) + 2)
            else:
                t_keep = t_pad
            last_t_pad = t_pad
            last_t_keep = t_keep
            primary_chunks.append(arr[:cn, :t_keep, :])
            if len(out) > 1:
                if extra_chunks is None:
                    extra_chunks = [[] for _ in range(len(out) - 1)]
                for idx_ext, ext_val in enumerate(out[1:]):
                    if isinstance(ext_val, np.ndarray) and ext_val.shape[0] == target_n:
                        extra_chunks[idx_ext].append(ext_val[:cn])
                    else:
                        extra_chunks[idx_ext].append(ext_val)

        if isinstance(meta_out, dict) and last_t_pad and last_t_keep:
            meta_out['w'] = w
            meta_out['target_w'] = target_w
            meta_out['t_pad'] = last_t_pad
            meta_out['t_keep'] = last_t_keep

        merged_primary = (
            primary_chunks[0]
            if len(primary_chunks) == 1
            else np.concatenate(primary_chunks, axis=0)
        )
        res = [merged_primary]
        if extra_chunks is not None:
            for ext_list in extra_chunks:
                if len(ext_list) == 1:
                    res.append(ext_list[0])
                elif all(isinstance(v, np.ndarray) and v.ndim >= 1 for v in ext_list):
                    res.append(np.concatenate(ext_list, axis=0))
                else:
                    res.append(ext_list[0])
        return res

    input_dict = dict(zip(in_names, [input_content]))
    return session.run(out_names, input_dict)


def _patch_ort_for_cpu():
    """优化 RapidOCR 的 ONNX Runtime 推理会话（支持 DirectML 显卡加速与纯 CPU 回退）"""
    try:
        import importlib
        from rapidocr_onnxruntime import utils as rapid_utils
        from onnxruntime import (
            InferenceSession, SessionOptions, GraphOptimizationLevel,
            ExecutionMode, get_available_providers,
        )

        _OrigSession = rapid_utils.OrtInferSession

        class _OptimizedSession:
            def __init__(self, cfg):
                avail_providers = get_available_providers() or ()
                use_dml = bool(config.get('use_directml', True)) and ('DmlExecutionProvider' in avail_providers)
                self._verify_model(cfg.get('model_path'))
                self.session = None

                if use_dml:
                    dml_opt = SessionOptions()
                    dml_opt.log_severity_level = 4
                    dml_opt.graph_optimization_level = GraphOptimizationLevel.ORT_ENABLE_ALL
                    dml_opt.enable_cpu_mem_arena = False
                    dml_opt.enable_mem_pattern = False
                    dml_opt.execution_mode = ExecutionMode.ORT_SEQUENTIAL
                    ep_list = [
                        ('DmlExecutionProvider', {'device_id': 0}),
                        ('CPUExecutionProvider', {'arena_extend_strategy': 'kSameAsRequested'}),
                    ]
                    try:
                        self.session = InferenceSession(
                            cfg['model_path'],
                            sess_options=dml_opt,
                            providers=ep_list,
                        )
                    except Exception as e:
                        print(f'[OCR] DirectML 初始化失败，回退 CPU: {e}')
                        self.session = None

                if self.session is None:
                    cpu_opt = SessionOptions()
                    cpu_opt.log_severity_level = 4
                    cpu_opt.graph_optimization_level = GraphOptimizationLevel.ORT_ENABLE_ALL
                    cpu_opt.enable_cpu_mem_arena = True
                    cpu_opt.enable_mem_pattern = True
                    cpu_opt.intra_op_num_threads = 0
                    self.session = InferenceSession(
                        cfg['model_path'],
                        sess_options=cpu_opt,
                        providers=['CPUExecutionProvider'],
                    )

                try:
                    provs = self.session.get_providers()
                    self.active_provider = provs[0] if provs else 'CPUExecutionProvider'
                except Exception:
                    self.active_provider = 'CPUExecutionProvider'

                self._input_names = [v.name for v in self.session.get_inputs()]
                self._output_names = [v.name for v in self.session.get_outputs()]
                self._last_bucket_meta = None

            def __call__(self, input_content: np.ndarray) -> np.ndarray:
                in_names = self._input_names
                out_names = self._output_names
                self._last_bucket_meta = None
                if getattr(self, 'active_provider', '') == 'DmlExecutionProvider':
                    meta = {}
                    res = _run_dml_bucketed_rec(
                        self.session, in_names, out_names, input_content, meta_out=meta
                    )
                    self._last_bucket_meta = meta or None
                    return res
                input_dict = dict(zip(in_names, [input_content]))
                return self.session.run(out_names, input_dict)

            def get_input_names(self):
                return list(self._input_names)

            def get_output_names(self):
                return list(self._output_names)

            def get_character_list(self, key: str = 'character'):
                meta_dict = self.session.get_modelmeta().custom_metadata_map
                return meta_dict[key].splitlines()

            def have_key(self, key: str = 'character') -> bool:
                self.meta_dict = self.session.get_modelmeta().custom_metadata_map
                return key in self.meta_dict.keys()

            @staticmethod
            def _verify_model(model_path):
                _OrigSession._verify_model(model_path)

        rapid_utils.OrtInferSession = _OptimizedSession
        for _mod_name in (
            'rapidocr_onnxruntime.utils.infer_engine',
            'rapidocr_onnxruntime.ch_ppocr_det.text_detect',
            'rapidocr_onnxruntime.ch_ppocr_rec.text_recognize',
            'rapidocr_onnxruntime.ch_ppocr_cls.text_cls',
        ):
            try:
                _m = importlib.import_module(_mod_name)
                if hasattr(_m, 'OrtInferSession'):
                    setattr(_m, 'OrtInferSession', _OptimizedSession)
            except Exception:
                pass
        return True
    except Exception as e:
        print(f'[OCR] Session patch 失败: {e}')
        return False


_patch_success = False
_ort_patch_attempted = False


def _ensure_ort_patched():
    """延迟到首次使用 RapidOCR 时才注入优化 Session，避免 WinRT 路径在导入期加载 ONNX DLL"""
    global _patch_success, _ort_patch_attempted
    if not _ort_patch_attempted:
        _ort_patch_attempted = True
        _patch_success = _patch_ort_for_cpu()
    return _patch_success


def get_stable_text_frames():
    """返回当前连续稳定（画面文字未变化）的帧计数"""
    return int(_state.stable_text_frames)


def _score_winrt_retention(ocr_res, orig_norms, src_lang, dest_lang):
    """根据单次或分片 WinRT OCR 结果计算前缀/模糊前景文字留存比例"""
    if not ocr_res or not orig_norms:
        return 0.0

    raw_items = []
    for item in ocr_res:
        if not item or len(item) < 2:
            continue
        t = _clean_ocr_text(item[1] or '', src_lang)
        if not t or not _should_translate(t, src_lang, dest_lang):
            continue
        raw_items.append((item[0], t))
    if not raw_items:
        return 0.0

    # 先按段落合并再与待译文本比对，避免多行段落因未合并导致漏匹配
    merged_items = _merge_lines_into_paragraphs(raw_items)
    cur_norms = []
    for _box, m_text, _indices in merged_items:
        nt = _normalize_ocr_text(m_text)
        if nt:
            cur_norms.append(nt)
    for _box, r_text in raw_items:
        nt = _normalize_ocr_text(r_text)
        if nt and nt not in cur_norms:
            cur_norms.append(nt)
    if not cur_norms:
        return 0.0

    retained = 0
    for on in orig_norms:
        tail_on = on[len(on) // 3:] if len(on) >= 6 else ''
        for cn in cur_norms:
            if on == cn or (len(on) >= 2 and (on in cn or cn in on)):
                retained += 1
                break
            if tail_on and len(tail_on) >= 4 and tail_on in cn:
                retained += 1
                break
            if len(on) >= 4 and len(cn) >= 4:
                ratio, matched_chars = _text_sim_and_matched(on, cn)
                if ratio >= 0.72:
                    retained += 1
                    break
                if min(len(on), len(cn)) >= 6:
                    if matched_chars / float(min(len(on), len(cn))) >= 0.65:
                        retained += 1
                        break
    return retained / float(len(orig_norms))


def _check_text_retention_winrt(check_img, orig_texts, src_lang, dest_lang, orig_boxes=None, min_retention=None):
    """在 AI 等待期间快速复核前景文字留存比例；快捷通道未达阈值时回退完整分片，防止误判切页闪屏"""
    if not orig_texts or not _HAS_WINRT_OCR or _winrt_ocr is None:
        return 0.0
    orig_norms = [_normalize_ocr_text(t) for t in orig_texts if _normalize_ocr_text(t)]
    if not orig_norms:
        return 0.0

    accept_thresh = (
        float(min_retention)
        if min_retention is not None
        else (0.45 if len(orig_texts) <= 3 else 0.55)
    )
    best_score = 0.0
    try:
        h_img, w_img = check_img.shape[:2]
        if orig_boxes:
            xs = [float(p[0]) for b in orig_boxes if b for p in b]
            ys = [float(p[1]) for b in orig_boxes if b for p in b]
            if xs and ys:
                rx1 = max(0, int(min(xs)) - 32)
                ry1 = max(0, int(min(ys)) - 32)
                rx2 = min(w_img, int(max(xs)) + 32)
                ry2 = min(h_img, int(max(ys)) + 32)
                crop_area = max(0, rx2 - rx1) * max(0, ry2 - ry1)
                if crop_area > 0 and crop_area < (h_img * w_img * 0.55) and (rx2 - rx1) >= 16 and (ry2 - ry1) >= 16:
                    crop = np.ascontiguousarray(check_img[ry1:ry2, rx1:rx2])
                    sub_res = _winrt_ocr.recognize(crop, lang=src_lang)
                    if sub_res:
                        mapped_sub = [
                            ([[float(p[0]) + rx1, float(p[1]) + ry1] for p in it[0]],
                             it[1], it[2] if len(it) >= 3 else 0.95)
                            for it in sub_res if it and len(it) >= 2
                        ]
                        best_score = max(best_score, _score_winrt_retention(mapped_sub, orig_norms, src_lang, dest_lang))
                        if best_score >= accept_thresh:
                            return best_score

        if w_img >= 1600:
            prep_img, _ = _prepare_winrt_image(check_img, 0.75)
            fast_res = _winrt_ocr.recognize(prep_img, lang=src_lang)
            if fast_res:
                best_score = max(best_score, _score_winrt_retention(fast_res, orig_norms, src_lang, dest_lang))
                if best_score >= accept_thresh:
                    return best_score
                # 若 0.75x 已明确识别出 >= 4 条有效可译新文本且与原页留存率为 0，跳过后续耗时分片兜底
                if best_score == 0.0 and len(fast_res) >= 4:
                    valid_fast = 0
                    for it in fast_res:
                        if not it or len(it) < 2:
                            continue
                        cleaned = _clean_ocr_text(it[1] or '', src_lang)
                        if cleaned and _should_translate(cleaned, src_lang, dest_lang) and _normalize_ocr_text(cleaned):
                            valid_fast += 1
                    if valid_fast >= 4:
                        return 0.0

        full_res = _run_winrt_with_tiling(check_img, src_lang)
        if full_res:
            best_score = max(best_score, _score_winrt_retention(full_res, orig_norms, src_lang, dest_lang))
    except Exception:
        return best_score
    return best_score


def reset_dedup_state():
    """重置文本去重与增量帧状态（保留已加载的 OCR 引擎会话，避免无锁销毁 DirectML 会话）"""
    _state.reset_frame_state()
    if _HAS_ADV_OCR:
        reset_temporal_filter()


class _BucketGroupedTextRec:
    """在 DirectML 下按目标分桶宽度预先分组后再批推理，避免窄文本框混入宽句造成全批填充浪费"""

    def __init__(self, inner):
        self._inner = inner

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __call__(self, img_list, return_word_box=False):
        if isinstance(img_list, np.ndarray):
            img_list = [img_list]
        if not img_list:
            return [], 0.0
        sess = getattr(self._inner, 'session', None)
        if (getattr(sess, 'active_provider', '') != 'DmlExecutionProvider'
                or not hasattr(self._inner, 'rec_image_shape')
                or not hasattr(self._inner, 'resize_norm_img')
                or not hasattr(self._inner, 'postprocess_op')):
            return self._inner(img_list, return_word_box)

        imgC, imgH, imgW = self._inner.rec_image_shape[:3]
        base_wh = imgW / float(max(1, imgH))
        buckets = {}
        for idx, crop in enumerate(img_list):
            ch, cw = crop.shape[:2]
            wh_ratio = cw / float(max(1, ch))
            req_w = int(math.ceil(imgH * max(base_wh, wh_ratio)))
            bw, bs = _dml_target_bucket(req_w)
            buckets.setdefault((bw, bs), []).append((wh_ratio, idx))

        rec_res = [('', 0.0)] * len(img_list)
        elapse = 0.0
        for (_bw, bs), items in buckets.items():
            items.sort(key=lambda x: x[0])
            for start in range(0, len(items), bs):
                chunk = items[start:start + bs]
                wh_ratios = [r for r, _ in chunk]
                max_wh_ratio = max(base_wh, max(wh_ratios))
                norm_batch = np.concatenate([
                    self._inner.resize_norm_img(img_list[orig_idx], max_wh_ratio)[np.newaxis, :]
                    for _r, orig_idx in chunk
                ]).astype(np.float32)
                t0 = time.time()
                preds = sess(norm_batch)[0]
                eff_max_wh_ratio = max_wh_ratio
                if return_word_box and isinstance(preds, np.ndarray) and preds.ndim == 3:
                    bmeta = getattr(sess, '_last_bucket_meta', None)
                    if (isinstance(bmeta, dict)
                            and bmeta.get('w') == norm_batch.shape[3]
                            and bmeta.get('t_keep') == preds.shape[1]
                            and bmeta.get('t_pad', 0) > 0
                            and bmeta.get('target_w', 0) > 0):
                        # 校准分桶右端多余时间步，保证 CTC 字框横坐标零漂移
                        eff_w = float(bmeta['t_keep']) * (float(bmeta['target_w']) / float(bmeta['t_pad']))
                        eff_max_wh_ratio = eff_w / float(max(1, imgH))
                chunk_res = self._inner.postprocess_op(
                    preds,
                    return_word_box,
                    wh_ratio_list=wh_ratios,
                    max_wh_ratio=eff_max_wh_ratio,
                )
                elapse += time.time() - t0
                for out_i, (_r, orig_idx) in enumerate(chunk):
                    if out_i < len(chunk_res):
                        rec_res[orig_idx] = chunk_res[out_i]
        return rec_res, elapse


_JA_CTC_EXTRA_ALLOWED_CHARS = frozenset('—•·～〜♥♡♦✦✧▶▷►▻▸◂◀◁')


class _LangFilteredCTCDecode:
    """在 PP-OCRv5 多语大词表做日文识别时，屏蔽纯简体中文独有字与 emoji，防止 キボ -> キ术 / 偵察 -> 值察 等误识"""

    def __init__(self, inner):
        self._inner = inner
        self._ja_invalid_mask = None
        chars = getattr(inner, 'character', None)
        if chars and len(chars) > 10000:
            mask = np.zeros(len(chars), dtype=bool)
            for idx, ch in enumerate(chars):
                if idx == 0 or not ch or ch == ' ' or ch in _JA_CTC_EXTRA_ALLOWED_CHARS:
                    continue
                try:
                    ch.encode('cp932')
                except UnicodeEncodeError:
                    mask[idx] = True
            if mask.any():
                self._ja_invalid_mask = mask

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def __call__(self, preds, return_word_box=False, **kwargs):
        if (self._ja_invalid_mask is not None
                and config.get('src_lang', 'ja') == 'ja'
                and isinstance(preds, np.ndarray)
                and preds.ndim == 3
                and preds.shape[2] == len(self._ja_invalid_mask)):
            hit_b, hit_t = np.nonzero(self._ja_invalid_mask[preds.argmax(axis=2)])
            if hit_b.size == 0:
                return self._inner(preds, return_word_box, **kwargs)
            if preds.flags.writeable:
                saved = preds[hit_b, hit_t].copy()
                patched = saved.copy()
                patched[:, self._ja_invalid_mask] = -1.0
                preds[hit_b, hit_t] = patched
                try:
                    return self._inner(preds, return_word_box, **kwargs)
                finally:
                    preds[hit_b, hit_t] = saved
            masked = preds.copy()
            masked[hit_b, hit_t] = np.where(self._ja_invalid_mask, -1.0, masked[hit_b, hit_t])
            return self._inner(masked, return_word_box, **kwargs)
        return self._inner(preds, return_word_box, **kwargs)


def _install_ja_ctc_filter(model):
    if model is None:
        return
    for attr_name in ('text_rec', 'text_recognizer'):
        rec_obj = getattr(model, attr_name, None)
        if rec_obj is not None and hasattr(rec_obj, 'postprocess_op'):
            op = rec_obj.postprocess_op
            if op is not None and not isinstance(op, _LangFilteredCTCDecode):
                rec_obj.postprocess_op = _LangFilteredCTCDecode(op)


def _install_dml_bucket_grouping(model, use_dml):
    if not use_dml or model is None:
        return
    for attr_name in ('text_rec', 'text_recognizer'):
        rec_obj = getattr(model, attr_name, None)
        if rec_obj is not None and not isinstance(rec_obj, _BucketGroupedTextRec):
            if hasattr(rec_obj, 'resize_norm_img') and hasattr(rec_obj, 'postprocess_op'):
                setattr(model, attr_name, _BucketGroupedTextRec(rec_obj))


_bundled_v4_models_cache = None
_ocr_probe_key = None


def reset_ocr_engine():
    """释放当前缓存的 RapidOCR 实例，使其按最新显卡/模型配置重建"""
    global _bundled_v4_models_cache, _ocr_probe_key
    with _ocr_lock:
        _state.ocr_model = None
        _state.ocr_model_sig = None
        _bundled_v4_models_cache = None
        _ocr_probe_key = None
        invalidate_ocr_model_cache()


def _has_bundled_rapidocr_v4_models() -> bool:
    """检查 rapidocr_onnxruntime 包内是否仍保留默认 v4 det/rec 模型（单文件打包版已剔除减重）"""
    global _bundled_v4_models_cache
    if _bundled_v4_models_cache is not None:
        return _bundled_v4_models_cache
    try:
        import os
        import rapidocr_onnxruntime
        models_dir = os.path.join(os.path.dirname(rapidocr_onnxruntime.__file__), 'models')
        _bundled_v4_models_cache = (
            os.path.isfile(os.path.join(models_dir, 'ch_PP-OCRv4_det_infer.onnx'))
            and os.path.isfile(os.path.join(models_dir, 'ch_PP-OCRv4_rec_infer.onnx'))
        )
    except Exception:
        _bundled_v4_models_cache = False
    return _bundled_v4_models_cache


def _get_ocr():
    global _ocr_probe_key
    with _ocr_lock:
        _ensure_ort_patched()
        use_dml = bool(config.get('use_directml', True)) and is_directml_available()
        has_v4_default = _has_bundled_rapidocr_v4_models()
        use_jp = bool(config.get('ocr_rapid_jp_model', True)) or (not has_v4_default)
        use_fp16 = use_dml and bool(config.get('ocr_directml_fp16', True))
        probe_key = (use_dml, use_jp, use_fp16, has_v4_default)
        if _state.ocr_model is not None and _ocr_probe_key == probe_key:
            return _state.ocr_model
        jp_onnx, jp_dict = get_japan_rec_model_paths() if use_jp else (None, None)
        v5_det_onnx = get_v5_det_model_path() if use_jp else None
        effective_rec_onnx = get_fp16_sibling_path(jp_onnx) if (use_fp16 and jp_onnx) else jp_onnx
        det_fp16_onnx = None if v5_det_onnx else (get_det_fp16_model_path() if use_fp16 else None)
        effective_det_onnx = v5_det_onnx or det_fp16_onnx
        sig = (use_dml, effective_rec_onnx, jp_dict, effective_det_onnx)

        if _state.ocr_model is None or _state.ocr_model_sig != sig:
            from rapidocr_onnxruntime import RapidOCR
            rapid_kwargs = {
                'use_cls': False,
                'print_verbose': False,
            }
            if effective_det_onnx:
                rapid_kwargs['det_model_path'] = effective_det_onnx
            if effective_rec_onnx:
                rapid_kwargs['rec_model_path'] = effective_rec_onnx
                if jp_dict:
                    rapid_kwargs['rec_keys_path'] = jp_dict
            try:
                _state.ocr_model = RapidOCR(**rapid_kwargs)
            except Exception as e:
                fp16_active = bool(det_fp16_onnx or (effective_rec_onnx and effective_rec_onnx != jp_onnx))
                if fp16_active:
                    print(f'[OCR] 加载 DirectML FP16 模型失败，回退 FP32 模型: {e}')
                    fp32_kwargs = {'use_cls': False, 'print_verbose': False}
                    if v5_det_onnx:
                        fp32_kwargs['det_model_path'] = v5_det_onnx
                    if jp_onnx:
                        fp32_kwargs['rec_model_path'] = jp_onnx
                        if jp_dict:
                            fp32_kwargs['rec_keys_path'] = jp_dict
                    try:
                        _state.ocr_model = RapidOCR(**fp32_kwargs)
                    except Exception as e2:
                        if has_v4_default and (jp_onnx or v5_det_onnx):
                            print(f'[OCR] 加载日文增强模型失败，回退默认模型: {e2}')
                            _state.ocr_model = RapidOCR(use_cls=False, print_verbose=False)
                        else:
                            raise
                elif has_v4_default and (jp_onnx or v5_det_onnx):
                    print(f'[OCR] 加载日文增强模型失败，回退默认模型: {e}')
                    _state.ocr_model = RapidOCR(use_cls=False, print_verbose=False)
                else:
                    raise
            model = _state.ocr_model
            for attr in ('use_cls', 'use_angle_cls'):
                try:
                    setattr(model, attr, False)
                except Exception:
                    pass
            try:
                if hasattr(model, 'text_rec') and model.text_rec is not None:
                    model.text_rec.rec_batch_num = _DML_REC_NARROW_BATCH if use_dml else 32
                elif hasattr(model, 'text_recognizer') and model.text_recognizer is not None:
                    model.text_recognizer.rec_batch_num = _DML_REC_NARROW_BATCH if use_dml else 32
            except Exception:
                pass
            _install_ja_ctc_filter(model)
            _install_dml_bucket_grouping(model, use_dml)
            _state.ocr_model_sig = sig
        _ocr_probe_key = probe_key
        return _state.ocr_model


def warmup_ocr_engine():
    """预热 OCR 引擎与 DirectML 常用张量形状，避免首帧及切屏触发 DX12 着色器编译停顿"""
    src_lang = config.get('src_lang', 'ja')
    if _should_use_winrt(src_lang):
        return False
    use_dml = bool(config.get('use_directml', True)) and is_directml_available()
    w_target = max(640, _ocr_max_width('fullscreen'))
    if use_dml:
        w_target = max(w_target, 1280)
    h_target = max(360, int(round(w_target * 9.0 / 16.0)))
    dummy = np.zeros((h_target, w_target, 3), dtype=np.uint8)
    ocr_kwargs = _ocr_kwargs('fullscreen')
    with _ocr_lock:
        ocr = _get_ocr()
        ocr(dummy, use_cls=False, **ocr_kwargs)
        rec_sess = getattr(getattr(ocr, 'text_rec', None), 'session', None)
        if use_dml and rec_sess is not None and getattr(rec_sess, 'active_provider', '') == 'DmlExecutionProvider':
            for bw in _DML_REC_NARROW_BUCKETS:
                rec_sess(np.zeros((_DML_REC_NARROW_BATCH, 3, 48, bw), dtype=np.float32))
            for bw in _DML_REC_WIDE_BUCKETS:
                rec_sess(np.zeros((_DML_REC_WIDE_BATCH, 3, 48, bw), dtype=np.float32))
    return True


def _should_use_winrt(src_lang):
    """根据配置与系统可用性决定是否使用 Windows 原生 WinRT OCR"""
    engine_pref = config.get('ocr_engine', 'auto')
    if engine_pref == 'rapidocr':
        return False
    if engine_pref == 'auto':
        if (src_lang == 'ja'
                and config.get('use_directml', True)
                and config.get('ocr_rapid_jp_model', True)
                and is_directml_available()
                and is_japan_rec_model_ready()):
            return False
    if not _HAS_WINRT_OCR or _winrt_ocr is None:
        return False
    if engine_pref == 'winrt':
        return _winrt_ocr.has_language(src_lang)
    # auto 模式：当系统装有对应语言包（尤其是 ja/en/ko）时优先使用极速 WinRT OCR
    return _winrt_ocr.has_language(src_lang)


def _prepare_winrt_image(img, target_scale):
    """按预设倍率预处理 WinRT OCR 输入图并返回 (处理后图像, 实际缩放比例)"""
    if img is None or img.size == 0:
        return img, 1.0
    try:
        scale_pref = float(target_scale)
    except (TypeError, ValueError):
        return img, 1.0

    if 0.99 <= scale_pref <= 1.01:
        return img, 1.0

    h_img, w_img = img.shape[:2]
    try:
        import cv2
    except ImportError:
        return img, 1.0

    if scale_pref < 0.99:
        # 性能档仅对大图做下采样，避免把小脏矩形裁块缩糊
        if w_img < 1280 or scale_pref <= 0.1:
            return img, 1.0
        new_w = max(1, int(round(w_img * scale_pref)))
        new_h = max(1, int(round(h_img * scale_pref)))
        resized = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)
        return np.ascontiguousarray(resized), new_w / float(w_img)

    # 精细档上采样并轻度锐化，上限封顶 3072px 以适配 WinRT 尺寸约束
    actual_scale = min(scale_pref, 3072.0 / max(1, w_img, h_img))
    if actual_scale <= 1.02:
        return img, 1.0
    new_w = max(1, int(round(w_img * actual_scale)))
    new_h = max(1, int(round(h_img * actual_scale)))
    up = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
    blur = cv2.GaussianBlur(up, (0, 0), 1.0)
    sharp = cv2.addWeighted(up, 1.25, blur, -0.25, 0)
    return np.ascontiguousarray(sharp), new_w / float(w_img)


def _dedupe_tiled_ocr_results(items, cut_y=None, cut_x=None, edge_tol=3.0):
    """对分片 WinRT OCR 结果去重：按重叠比例合并同文本框，优先淘汰被切割边缘截断的残框"""
    if not items:
        return []

    cut_ys = [float(v) for v in (cut_y or ()) if v is not None]
    cut_xs = [float(v) for v in (cut_x or ()) if v is not None]

    entries = []
    for item in items:
        if not item or len(item) < 2:
            continue
        box = item[0]
        text = item[1]
        conf = item[2] if len(item) >= 3 else 0.95
        tile_id = item[3] if len(item) >= 4 else None
        clipped = bool(item[4]) if len(item) >= 5 else False
        if not box or not text or not str(text).strip():
            continue

        xs = [float(p[0]) for p in box]
        ys = [float(p[1]) for p in box]
        x1, x2 = min(xs), max(xs)
        y1, y2 = min(ys), max(ys)

        if not clipped:
            for cy in cut_ys:
                if abs(y1 - cy) <= edge_tol or abs(y2 - cy) <= edge_tol:
                    clipped = True
                    break
        if not clipped:
            for cx in cut_xs:
                if abs(x1 - cx) <= edge_tol or abs(x2 - cx) <= edge_tol:
                    clipped = True
                    break

        entries.append({
            'box': box,
            'text': text,
            'conf': conf,
            'tile_id': tile_id,
            'clipped': clipped,
            'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
            'area': max(1.0, (x2 - x1) * (y2 - y1)),
            'text_len': len(str(text).strip()),
        })

    # 优先保留未贴切割边、文本更完整、面积更大的检测框
    entries.sort(key=lambda e: (not e['clipped'], e['text_len'], e['area']), reverse=True)

    kept = []
    for cand in entries:
        is_dup = False
        for prev in kept:
            if (cand['tile_id'] is not None and prev['tile_id'] is not None
                    and cand['tile_id'] == prev['tile_id']):
                continue
            iw = max(0.0, min(cand['x2'], prev['x2']) - max(cand['x1'], prev['x1']))
            ih = max(0.0, min(cand['y2'], prev['y2']) - max(cand['y1'], prev['y1']))
            if iw <= 0.0 or ih <= 0.0:
                continue
            min_w = max(1.0, min(cand['x2'] - cand['x1'], prev['x2'] - prev['x1']))
            min_h = max(1.0, min(cand['y2'] - cand['y1'], prev['y2'] - prev['y1']))
            if (iw / min_w) >= 0.45 and (ih / min_h) >= 0.45:
                is_dup = True
                break
        if not is_dup:
            kept.append(cand)

    kept.sort(key=lambda e: (e['y1'], e['x1']))
    return [(e['box'], e['text'], e['conf']) for e in kept]


def _run_winrt_with_tiling(prep_img, src_lang):
    """大图采用上下双条带分片调用 WinRT OCR，规避大插画背景导致的整帧 0 检出"""
    if prep_img is None or prep_img.size == 0 or _winrt_ocr is None:
        return None
    h, w = prep_img.shape[:2]
    if w < 1200 or h < 680:
        return _winrt_ocr.recognize(prep_img, lang=src_lang)

    def _collect_tiles(tile_specs):
        tagged = []
        for tile_id, (x1, y1, x2, y2, edge_cuts) in enumerate(tile_specs):
            sub = np.ascontiguousarray(prep_img[y1:y2, x1:x2])
            res = _winrt_ocr.recognize(sub, lang=src_lang)
            if res is None:
                return None
            cut_top, cut_bottom, cut_left, cut_right = edge_cuts
            for item in res:
                if not item or len(item) < 2:
                    continue
                box, text = item[0], item[1]
                conf = item[2] if len(item) >= 3 else 0.95
                mapped = [[float(p[0]) + x1, float(p[1]) + y1] for p in box]
                mxs = [p[0] for p in mapped]
                mys = [p[1] for p in mapped]
                bx1, bx2 = min(mxs), max(mxs)
                by1, by2 = min(mys), max(mys)
                clipped = (
                    (cut_top is not None and abs(by1 - cut_top) <= 3.0)
                    or (cut_bottom is not None and abs(by2 - cut_bottom) <= 3.0)
                    or (cut_left is not None and abs(bx1 - cut_left) <= 3.0)
                    or (cut_right is not None and abs(bx2 - cut_right) <= 3.0)
                )
                tagged.append((mapped, text, conf, tile_id, clipped))
        return _dedupe_tiled_ocr_results(tagged)

    # 阶段 1：上下双条带（带重叠防跨线切字）
    ov_y = max(48, int(h * 0.05))
    mid_y = h // 2
    top_end = min(h, mid_y + ov_y)
    bot_start = max(0, mid_y - ov_y)
    strip_res = _collect_tiles([
        (0, 0, w, top_end, (None, float(top_end), None, None)),
        (0, bot_start, w, h, (float(bot_start), None, None, None)),
    ])
    if strip_res is None:
        return None
    if strip_res:
        return strip_res

    # 阶段 2 兜底：若双条带仍全空（竖向强干扰插画），切 2x2 四象限重试
    ov_2x2 = 48
    mid_x = w // 2
    x_left_end = min(w, mid_x + ov_2x2)
    x_right_start = max(0, mid_x - ov_2x2)
    y_top_end = min(h, mid_y + ov_2x2)
    y_bot_start = max(0, mid_y - ov_2x2)
    return _collect_tiles([
        (0, 0, x_left_end, y_top_end, (None, float(y_top_end), None, float(x_left_end))),
        (x_right_start, 0, w, y_top_end, (None, float(y_top_end), float(x_right_start), None)),
        (0, y_bot_start, x_left_end, h, (float(y_bot_start), None, None, float(x_left_end))),
        (x_right_start, y_bot_start, w, h, (float(y_bot_start), None, float(x_right_start), None)),
    ])


def _box_iou(box_a, box_b):
    ax1, ay1, ax2, ay2, _, _ = _box_rect(box_a)
    bx1, by1, bx2, by2, _, _ = _box_rect(box_b)
    iw = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    ih = max(0.0, min(ay2, by2) - max(ay1, by1))
    if iw <= 0.0 or ih <= 0.0:
        return 0.0
    inter = iw * ih
    area_a = max(1.0, (ax2 - ax1) * (ay2 - ay1))
    area_b = max(1.0, (bx2 - bx1) * (by2 - by1))
    return inter / max(1.0, area_a + area_b - inter)


def _expand_rapidocr_boxes_with_split(ocr_model, crop_img_src, dt_boxes_src, rec_res_list, text_score, src_lang='ja'):
    """对高分辨率 RapidOCR 识别结果计算词框、拆分横向粘连 UI 行并对拆分切片批量重识别"""
    if dt_boxes_src is None or rec_res_list is None:
        return []
    cal_fn = getattr(ocr_model, 'cal_rec_boxes', None)
    can_word_box = callable(cal_fn)
    crops_for_cal = []
    boxes_for_cal = []
    recs_for_cal = []
    plain_results = []

    for b, r in zip(dt_boxes_src, rec_res_list):
        if not r or len(r) < 2 or not r[0] or not str(r[0]).strip():
            continue
        conf = float(r[1])
        if conf < float(text_score):
            continue
        if can_word_box and len(r) >= 3 and r[2]:
            boxes_for_cal.append(b)
            recs_for_cal.append(r)
        else:
            b_list = b.tolist() if hasattr(b, 'tolist') else list(b)
            plain_results.append([b_list, str(r[0]), conf])

    if not recs_for_cal:
        return plain_results

    try:
        crops_for_cal = ocr_model.get_crop_img_list(crop_img_src, boxes_for_cal)
    except Exception:
        for b, r in zip(boxes_for_cal, recs_for_cal):
            b_list = b.tolist() if hasattr(b, 'tolist') else list(b)
            plain_results.append([b_list, str(r[0]), float(r[1])])
        return plain_results

    final_items = list(plain_results)
    rerec_jobs = []
    for crop, b, r in zip(crops_for_cal, boxes_for_cal, recs_for_cal):
        b_list = b.tolist() if hasattr(b, 'tolist') else list(b)
        txt = str(r[0])
        conf = float(r[1])
        try:
            wb_res = cal_fn([crop], [b], [r])
        except Exception:
            wb_res = None
        if not wb_res or len(wb_res[0]) < 5:
            final_items.append([b_list, txt, conf])
            continue
        _rt, _rc, w_boxes, words, _w_confs = wb_res[0]
        parts = _split_dense_horizontal_box(b_list, txt, conf, w_boxes, words, src_lang=src_lang)
        for seg_box, seg_txt, seg_conf, was_split, crop_box in parts:
            idx = len(final_items)
            final_items.append([seg_box, seg_txt, seg_conf])
            if was_split:
                cx1, cy1, cx2, cy2, cw, ch = _box_rect(crop_box)
                if cw >= 4.0 and ch >= 4.0:
                    rerec_jobs.append((idx, np.array(crop_box, dtype=np.float32), seg_txt))

    if rerec_jobs:
        try:
            rerec_boxes = [cb for _, cb, _ in rerec_jobs]
            rerec_crops = ocr_model.get_crop_img_list(crop_img_src, rerec_boxes)
            rerec_res, _ = ocr_model.text_rec(rerec_crops, can_word_box)
            replacements = {}
            for (idx, cb, old_t), r_crop, r_item in zip(rerec_jobs, rerec_crops, rerec_res):
                if not r_item or len(r_item) < 2:
                    continue
                nt, nc = r_item[0], float(r_item[1])
                if nt and str(nt).strip() and nc >= float(text_score):
                    nt_s = str(nt).strip()
                    cb_list = cb.tolist()
                    if can_word_box and len(r_item) >= 3 and r_item[2]:
                        try:
                            sub_wb = cal_fn([r_crop], [cb], [r_item])
                        except Exception:
                            sub_wb = None
                        if sub_wb and len(sub_wb[0]) >= 5:
                            _srt, _src, sub_w_boxes, sub_words, _swc = sub_wb[0]
                            sub_parts = _split_dense_horizontal_box(
                                cb_list, nt_s, nc, sub_w_boxes, sub_words, src_lang=src_lang
                            )
                            if len(sub_parts) > 1:
                                rep = [
                                    [sb, str(st).strip(), sc]
                                    for sb, st, sc, _ws, _cb in sub_parts
                                    if st and str(st).strip()
                                ]
                                if rep:
                                    replacements[idx] = rep
                                    continue
                            final_items[idx][1] = nt_s
                            final_items[idx][2] = nc
                            if len(_clean_ocr_text(nt_s, src_lang)) > len(_clean_ocr_text(old_t, src_lang)):
                                valid_wbs = [
                                    wb for ch, wb in zip(sub_words, sub_w_boxes)
                                    if ch and not str(ch).isspace() and wb
                                ]
                                if valid_wbs:
                                    cx1, cy1, cx2, cy2, _cw, _ch = _box_rect(cb_list)
                                    wx1 = max(cx1, float(min(min(p[0] for p in wb) for wb in valid_wbs)) - 2.5)
                                    wx2 = min(cx2, float(max(max(p[0] for p in wb) for wb in valid_wbs)) + 2.5)
                                    if wx2 - wx1 >= 4.0:
                                        final_items[idx][0] = [[wx1, cy1], [wx2, cy1], [wx2, cy2], [wx1, cy2]]
                                    else:
                                        final_items[idx][0] = cb_list
                                else:
                                    final_items[idx][0] = cb_list
                            continue
                    final_items[idx][1] = nt_s
                    final_items[idx][2] = nc
                    if len(nt_s) > len(old_t):
                        final_items[idx][0] = cb_list
            if replacements:
                rebuilt = []
                for i, item in enumerate(final_items):
                    if i in replacements:
                        rebuilt.extend(replacements[i])
                    else:
                        rebuilt.append(item)
                final_items = rebuilt
        except Exception:
            pass

    return final_items


def _run_rapidocr_full_with_split(ocr_model, full_img, ocr_img, ocr_kwargs, scale, src_lang='ja'):
    """在缩放图上运行 DBNet 检测，再从全分辨率原图裁剪并拆分密集横向排列文本"""
    required_attrs = (
        'auto_text_det', 'get_crop_img_list', 'text_rec', '_get_origin_points',
        'load_img', 'preprocess', 'maybe_add_letterbox', 'cal_rec_boxes',
    )
    if any(not callable(getattr(ocr_model, attr, None)) for attr in required_attrs):
        return None
    if not hasattr(ocr_model, 'text_det') or not hasattr(ocr_model.text_det, 'postprocess_op'):
        return None
    try:
        ocr_model.text_det.postprocess_op.box_thresh = ocr_kwargs.get('box_thresh', 0.55)
        ocr_model.text_det.postprocess_op.unclip_ratio = ocr_kwargs.get('unclip_ratio', 1.5)
        ocr_model.text_score = ocr_kwargs.get('text_score', 0.45)

        loaded = ocr_model.load_img(ocr_img)
        raw_h, raw_w = loaded.shape[:2]
        op_record = {}
        proc_img, ratio_h, ratio_w = ocr_model.preprocess(loaded)
        op_record['preprocess'] = {'ratio_h': ratio_h, 'ratio_w': ratio_w}
        proc_img, op_record = ocr_model.maybe_add_letterbox(proc_img, op_record)
        dt_boxes, _det_elapse = ocr_model.auto_text_det(proc_img)
        if dt_boxes is None or len(dt_boxes) == 0:
            return [], 1.0

        orig_dt_boxes = ocr_model._get_origin_points(dt_boxes, op_record, raw_h, raw_w)
        inv_scale = 1.0 / float(scale or 1.0)
        if scale != 1.0:
            full_dt_boxes = [
                np.array([[p[0] * inv_scale, p[1] * inv_scale] for p in b], dtype=np.float32)
                for b in orig_dt_boxes
            ]
        else:
            full_dt_boxes = [np.array(b, dtype=np.float32) for b in orig_dt_boxes]

        full_loaded = ocr_model.load_img(full_img)
        crops = ocr_model.get_crop_img_list(full_loaded, full_dt_boxes)
        rec_res, _rec_elapse = ocr_model.text_rec(crops, True)
        expanded = _expand_rapidocr_boxes_with_split(
            ocr_model, full_loaded, full_dt_boxes, rec_res,
            float(ocr_model.text_score), src_lang=src_lang,
        )
        return expanded, 1.0
    except Exception:
        return None


def _run_rapidocr_dml_box_reuse(
    ocr_model, ocr_img, ocr_kwargs, scale, dirty_rects, prev_ocr_results,
    full_img=None, src_lang='ja',
):
    """DirectML 下全帧固定形状跑 det 后，对未落入脏矩形的旧框直接复用上帧 rec 结果"""
    required_attrs = (
        'auto_text_det', 'get_crop_img_list', 'text_rec', '_get_origin_points',
        'load_img', 'preprocess', 'maybe_add_letterbox', 'filter_result',
    )
    if any(not callable(getattr(ocr_model, attr, None)) for attr in required_attrs):
        return None
    if not hasattr(ocr_model, 'text_det') or not hasattr(ocr_model.text_det, 'postprocess_op'):
        return None
    try:
        ocr_model.text_det.postprocess_op.box_thresh = ocr_kwargs.get('box_thresh', 0.55)
        ocr_model.text_det.postprocess_op.unclip_ratio = ocr_kwargs.get('unclip_ratio', 1.5)
        ocr_model.text_score = ocr_kwargs.get('text_score', 0.45)

        loaded = ocr_model.load_img(ocr_img)
        raw_h, raw_w = loaded.shape[:2]
        op_record = {}
        proc_img, ratio_h, ratio_w = ocr_model.preprocess(loaded)
        op_record['preprocess'] = {'ratio_h': ratio_h, 'ratio_w': ratio_w}
        proc_img, op_record = ocr_model.maybe_add_letterbox(proc_img, op_record)
        dt_boxes, _det_elapse = ocr_model.auto_text_det(proc_img)
        if dt_boxes is None or len(dt_boxes) == 0:
            return []

        orig_dt_boxes = ocr_model._get_origin_points(dt_boxes, op_record, raw_h, raw_w)
        padded_dirty = [(rx - 8, ry - 8, rw + 16, rh + 16) for (rx, ry, rw, rh) in dirty_rects]
        prev_entries = []
        for item in prev_ocr_results:
            if not item or len(item) < 2 or not item[0]:
                continue
            p_conf = float(item[2]) if len(item) >= 3 else 1.0
            if item[1] and p_conf >= float(ocr_model.text_score):
                prev_entries.append((item[0], item[1], p_conf))

        inv_scale = 1.0 / float(scale or 1.0)
        if full_img is None:
            rec_res = [None] * len(dt_boxes)
            rec_indices = []
            for idx in range(len(dt_boxes)):
                box_ocr = orig_dt_boxes[idx].tolist()
                full_box = [[p[0] * inv_scale, p[1] * inv_scale] for p in box_ocr]
                if not any(_box_intersects_rect(full_box, dr) for dr in padded_dirty):
                    tight_full = _tighten_rapidocr_box(full_box)
                    best_hit = None
                    best_iou = 0.78
                    for p_box, p_text, p_conf in prev_entries:
                        iou = _box_iou(tight_full, p_box)
                        if iou >= best_iou:
                            best_iou = iou
                            best_hit = (p_text, p_conf)
                    if best_hit is not None:
                        rec_res[idx] = best_hit
                        continue
                rec_indices.append(idx)

            if rec_indices:
                sub_dt = [dt_boxes[i] for i in rec_indices]
                crop_list = ocr_model.get_crop_img_list(proc_img, sub_dt)
                sub_rec_res, _rec_elapse = ocr_model.text_rec(crop_list, False)
                for pos, orig_idx in enumerate(rec_indices):
                    rec_res[orig_idx] = sub_rec_res[pos] if pos < len(sub_rec_res) else ('', 0.0)

            filtered_boxes, filtered_rec = ocr_model.filter_result(orig_dt_boxes, rec_res)
            if not filtered_boxes or not filtered_rec:
                return []
            return [[box.tolist(), *res] for box, res in zip(filtered_boxes, filtered_rec)]

        reused_results = []
        rec_indices = []
        for idx in range(len(dt_boxes)):
            box_ocr = orig_dt_boxes[idx].tolist()
            full_box = [[p[0] * inv_scale, p[1] * inv_scale] for p in box_ocr]
            if not any(_box_intersects_rect(full_box, dr) for dr in padded_dirty):
                tight_full = _tighten_rapidocr_box(full_box)
                best_hit = None
                best_iou = 0.78
                for p_box, p_text, p_conf in prev_entries:
                    iou = _box_iou(tight_full, p_box)
                    if iou >= best_iou:
                        best_iou = iou
                        best_hit = (p_text, p_conf)
                if best_hit is not None:
                    reused_results.append([box_ocr, best_hit[0], best_hit[1]])
                    continue

                # 1 对多拆分框复用：大检测框内部已落有多个互不重叠的上一帧子词框时直接按原框拆分复用
                fx1, fy1, fx2, fy2, fw, fh = _box_rect(full_box)
                sub_cands = []
                for p_box, p_text, p_conf in prev_entries:
                    px1, py1, px2, py2, pw, ph = _box_rect(p_box)
                    pcx = (px1 + px2) / 2.0
                    ov_y = max(0.0, min(fy2, py2) - max(fy1, py1))
                    if (fx1 - 4.0) <= pcx <= (fx2 + 4.0) and ov_y >= 0.50 * ph:
                        sub_cands.append((px1, px2, pw, p_text, p_conf))
                sub_cands.sort(key=lambda it: it[0])
                non_ov = []
                prev_end = -1e9
                covered_w = 0.0
                for px1, px2, pw, p_text, p_conf in sub_cands:
                    if not non_ov or px1 >= prev_end - 4.0:
                        non_ov.append((px1, px2, pw, p_text, p_conf))
                        prev_end = max(prev_end, px2)
                        covered_w += pw
                if len(non_ov) >= 2 and covered_w >= fw * 0.55:
                    trim_x = min(fh * 0.08, 4.0) if fh >= 16.0 else 0.0
                    for px1, px2, pw, p_text, p_conf in non_ov:
                        pad_x = trim_x if (fh >= 16.0 and pw > fh * 1.1) else 0.0
                        sx1 = (px1 - pad_x) * scale
                        sx2 = (px2 + pad_x) * scale
                        sy1 = fy1 * scale
                        sy2 = fy2 * scale
                        reused_results.append([
                            [[sx1, sy1], [sx2, sy1], [sx2, sy2], [sx1, sy2]],
                            p_text,
                            p_conf,
                        ])
                    continue
            rec_indices.append(idx)

        if rec_indices:
            can_split = callable(getattr(ocr_model, 'cal_rec_boxes', None))
            sub_full_dt = [
                np.array([[p[0] * inv_scale, p[1] * inv_scale] for p in orig_dt_boxes[i]], dtype=np.float32)
                for i in rec_indices
            ]
            full_loaded = ocr_model.load_img(full_img)
            crop_list = ocr_model.get_crop_img_list(full_loaded, sub_full_dt)
            sub_rec_res, _rec_elapse = ocr_model.text_rec(crop_list, can_split)
            if can_split:
                expanded = _expand_rapidocr_boxes_with_split(
                    ocr_model, full_loaded, sub_full_dt, sub_rec_res,
                    float(ocr_model.text_score), src_lang=src_lang,
                )
                for fbox, ftext, fconf in expanded:
                    sbox = [[p[0] * scale, p[1] * scale] for p in fbox] if scale != 1.0 else fbox
                    reused_results.append([sbox, ftext, fconf])
            else:
                sub_ocr_dt = [orig_dt_boxes[i] for i in rec_indices]
                filtered_boxes, filtered_rec = ocr_model.filter_result(sub_ocr_dt, sub_rec_res)
                if filtered_boxes and filtered_rec:
                    reused_results.extend(
                        [[box.tolist(), *res] for box, res in zip(filtered_boxes, filtered_rec)]
                    )
        return reused_results
    except Exception:
        return None


def _run_ocr_on_image(img, src_lang, mode, use_multi_scale=False, dirty_rects=None, prev_ocr_results=None):
    """统一 OCR 入口：支持 WinRT 原生 OCR 与 DirectML/CPU 加速 RapidOCR

    Returns:
        (results_list, scale) — results_list 中每项为 (box, text, conf)
    """
    if _should_use_winrt(src_lang):
        prep_img, w_scale = _prepare_winrt_image(img, config.get('winrt_scale', 1.0))
        winrt_res = _run_winrt_with_tiling(prep_img, src_lang)
        if winrt_res is not None:
            return winrt_res, w_scale

    # RapidOCR（支持 DirectML 显卡加速与日文专用轻量模型）
    ocr_model = _get_ocr()
    ocr_kwargs = _ocr_kwargs(mode)
    gpu_active = bool(config.get('use_directml', True)) and is_directml_available()

    if use_multi_scale and _HAS_ADV_OCR and not gpu_active:
        detect_w = config.get('multi_scale_detect_width', 640)
        with _ocr_lock:
            ms_results = multi_scale_ocr(ocr_model, img, ocr_kwargs, detect_width=detect_w)
        return [(box, text, conf) for box, text, conf in ms_results], 1.0

    max_width = _ocr_max_width(mode)
    if gpu_active and mode in ('fullscreen', 'window'):
        max_width = max(max_width, 1280)
    h_img, w_img = img.shape[:2]
    scale = 1.0
    if w_img > max_width:
        import cv2
        scale = max_width / w_img
        ocr_img = cv2.resize(img, (max_width, max(1, int(h_img * scale))), interpolation=cv2.INTER_AREA)
    else:
        ocr_img = img
    if not ocr_img.flags['C_CONTIGUOUS']:
        ocr_img = np.ascontiguousarray(ocr_img)
    with _ocr_lock:
        if gpu_active and dirty_rects and prev_ocr_results:
            total_area = max(1, h_img * w_img)
            dirty_area = sum(r[2] * r[3] for r in dirty_rects)
            if dirty_area < total_area * 0.85:
                reused = _run_rapidocr_dml_box_reuse(
                    ocr_model, ocr_img, ocr_kwargs, scale, dirty_rects, prev_ocr_results,
                    full_img=img, src_lang=src_lang,
                )
                if reused is not None:
                    return reused, scale
        split_res = _run_rapidocr_full_with_split(
            ocr_model, img, ocr_img, ocr_kwargs, scale, src_lang=src_lang
        )
        if split_res is not None:
            return split_res
        result, _ = ocr_model(ocr_img, use_cls=False, **ocr_kwargs)
    return (result or []), scale


def _ocr_kwargs(mode='fullscreen'):
    if mode in ('region',):
        return dict(
            box_thresh=_to_float(config.get('ocr_box_thresh_subtitle', 60), 100, 0.60),
            unclip_ratio=_to_float(config.get('ocr_unclip_ratio_subtitle', 14), 10, 1.4),
            text_score=_to_float(config.get('ocr_text_score_subtitle', 48), 100, 0.48),
        )
    return dict(
        box_thresh=_to_float(config.get('ocr_box_thresh', 55), 100, 0.55),
        unclip_ratio=_to_float(config.get('ocr_unclip_ratio', 15), 10, 1.5),
        text_score=_to_float(config.get('ocr_text_score', 45), 100, 0.45),
    )


def _ocr_max_width(mode='fullscreen'):
    if mode in ('region',):
        return int(config.get('ocr_max_width_subtitle', 896))
    return int(config.get('ocr_max_width', 1280))


class TranslationWorker(QThread):
    # (screen_box, translated_text, style_info_dict)
    result_ready = Signal(list, str, dict)
    batch_start = Signal(int)
    prune_stale = Signal(list)
    ai_latency = Signal(str, int, int)
    finished_status = Signal(str)
    finished_error = Signal(str)
    batch_done = Signal()
    overlay_geometry = Signal(int, int, int, int)
    progress = Signal(int, int)
    recheck_needed = Signal()

    def __init__(self, src_lang, dest_lang, mode='fullscreen',
                 target_hwnd=None, region=None, provider=None,
                 force_refresh=False, initial_frame=None,
                 initial_rect=None, local_only=None, single_shot=False, parent=None):
        super().__init__(parent)
        self.src_lang = src_lang
        self.dest_lang = dest_lang
        self.mode = mode
        self.target_hwnd = target_hwnd
        self.region = region
        self.provider = provider
        self.force_refresh = force_refresh
        self.initial_frame = initial_frame
        self.initial_rect = initial_rect
        self.local_only = (
            config.get('translation_mode', 'online') == 'local'
            if local_only is None
            else bool(local_only)
        )
        self.single_shot = bool(single_shot)
        self._abort = False
        self._cancel_event = threading.Event()

    def _can_commit_state(self, expected_epoch):
        return (not self._abort) and (_state.epoch == expected_epoch)

    def _clear_overlay_and_state(self, status_msg=None, expected_epoch=None):
        with _state.lock:
            if expected_epoch is not None and not self._can_commit_state(expected_epoch):
                return
            _state.prev_frame = None
            _state.prev_ocr_results = None
            _state.last_texts_hash = None
            _state.last_texts = []
            _state.last_anchored_items = []
            _state.stable_text_frames = 0
            _state.empty_ocr_streak = 0
            _state.last_frame_hash = None
        self.batch_start.emit(0)
        if status_msg:
            self.finished_status.emit(status_msg)
        self.batch_done.emit()

    def _commit_anchored_items(
        self, to_translate, final_results, styles, carried_miss_counts=None, expected_epoch=None
    ):
        """将当前批次成功翻译（或被同形抑制）的结果写入跨帧锚定状态"""
        anchored = []
        miss_counts = carried_miss_counts or {}
        for i, (box, text) in enumerate(to_translate):
            trans = final_results[i]
            if trans is None or _is_untranslated_echo(text, trans, self.src_lang, self.dest_lang):
                continue
            x1, y1, x2, y2, w, h = _box_rect(box)
            cx, cy = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            anchored.append({
                'box': box,
                'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2, 'w': w, 'h': h,
                'cx': cx,
                'cy': cy,
                'text': text,
                'norm': _normalize_ocr_text(text),
                'translated': trans,
                'style': dict(styles[i]) if i < len(styles) else {},
                'suppressed': _is_redundant_identical_translation(
                    text, trans, self.src_lang, self.dest_lang
                ),
                'miss_count': int(miss_counts.get(i, 0)),
            })
        with _state.lock:
            if expected_epoch is not None and not self._can_commit_state(expected_epoch):
                return
            _state.last_anchored_items = anchored

    def _safe_capture_region(self, x, y, w, h, use_dxgi, allow_wgc=True):
        if allow_wgc and _use_wgc_capture() and capture_region_wgc is not None:
            img = capture_region_wgc(x, y, w, h)
            if img is not None:
                return img
        img = capture_region_dxgi(x, y, w, h) if use_dxgi else None
        if img is None:
            try:
                img = capture_region(x, y, w, h)
            except Exception as e:
                print(f'[capture] 区域截图失败（已跳过本帧）: {e}')
                return None
        return img

    def _safe_capture_fullscreen(self, use_dxgi, allow_wgc=True):
        if allow_wgc and _use_wgc_capture() and capture_fullscreen_wgc is not None:
            img = capture_fullscreen_wgc()
            if img is not None:
                return img
        img = capture_fullscreen_dxgi() if use_dxgi else None
        if img is None:
            try:
                img = capture_fullscreen()
            except Exception as e:
                print(f'[capture] 全屏截图失败（已跳过本帧）: {e}')
                return None
        return img

    def _grab_check_frame(self, use_dxgi):
        """在后台线程快速抓取一帧，用于 AI 翻译期间检测画面切换、滚动或窗口关闭"""
        use_wgc = _use_wgc_capture()
        if self.mode == 'window' and self.target_hwnd:
            if not is_window_valid(self.target_hwnd):
                return 'window_closed', None
            if not is_window_foreground(self.target_hwnd):
                return 'window_inactive', None
            x, y, w, h = get_window_rect(self.target_hwnd)
            if w <= 0 or h <= 0:
                return 'window_closed', None
            if use_wgc and capture_window_wgc_ex is not None:
                st, frame = capture_window_wgc_ex(self.target_hwnd, (x, y, w, h), allow_unchanged=True)
                if st == 'unchanged':
                    return 'unchanged', None
                if st == 'ok' and frame is not None:
                    return 'ok', frame
            if use_dxgi and capture_region_dxgi_ex is not None:
                st, frame = capture_region_dxgi_ex(x, y, w, h)
                if st == 'unchanged':
                    return 'unchanged', None
                if st == 'ok' and frame is not None:
                    return 'ok', frame
            return 'ok', self._safe_capture_region(x, y, w, h, False, allow_wgc=False)
        elif self.mode == 'region' and self.region:
            x, y, w, h = self.region
            if use_wgc and capture_region_wgc_ex is not None:
                st, frame = capture_region_wgc_ex(x, y, w, h, allow_unchanged=True)
                if st == 'unchanged':
                    return 'unchanged', None
                if st == 'ok' and frame is not None:
                    return 'ok', frame
            if use_dxgi and capture_region_dxgi_ex is not None:
                st, frame = capture_region_dxgi_ex(x, y, w, h)
                if st == 'unchanged':
                    return 'unchanged', None
                if st == 'ok' and frame is not None:
                    return 'ok', frame
            return 'ok', self._safe_capture_region(x, y, w, h, False, allow_wgc=False)
        else:
            if use_wgc and capture_fullscreen_wgc_ex is not None:
                st, frame = capture_fullscreen_wgc_ex(allow_unchanged=True)
                if st == 'unchanged':
                    return 'unchanged', None
                if st == 'ok' and frame is not None:
                    return 'ok', frame
            if use_dxgi and capture_fullscreen_dxgi_ex is not None:
                st, frame = capture_fullscreen_dxgi_ex()
                if st == 'unchanged':
                    return 'unchanged', None
                if st == 'ok' and frame is not None:
                    return 'ok', frame
            return 'ok', self._safe_capture_fullscreen(False, allow_wgc=False)

    def run(self):
        start_time = time.time()
        batch_started = False
        state_epoch = _state.epoch
        try:
            # === 0. DXGI 预热 ===
            use_dxgi = _HAS_DXGI and config.get('capture_engine', 'dxgi') == 'dxgi'
            if use_dxgi and not (self.mode in ('fullscreen', 'window') and self.initial_frame is not None and not self.force_refresh):
                _dxgi_warmup()

            # === 1. 截图 ===
            if self.mode == 'window' and self.target_hwnd:
                if not is_window_valid(self.target_hwnd):
                    self._clear_overlay_and_state('目标窗口已最小化或关闭，等待恢复...', expected_epoch=state_epoch)
                    return
                if not self.single_shot and not is_window_foreground(self.target_hwnd):
                    self._clear_overlay_and_state('目标窗口未在前台，已暂停翻译', expected_epoch=state_epoch)
                    return
                x, y, w, h = get_window_rect(self.target_hwnd)
                if w <= 0 or h <= 0:
                    self._clear_overlay_and_state('目标窗口不可用', expected_epoch=state_epoch)
                    return
                self.overlay_geometry.emit(x, y, w, h)
                if (self.initial_frame is not None
                        and not self.force_refresh
                        and (self.initial_rect is None or self.initial_rect == (x, y, w, h))
                        and self.initial_frame.shape[:2] == (h, w)):
                    img = self.initial_frame
                else:
                    img = (
                        capture_window_wgc(self.target_hwnd, (x, y, w, h))
                        if (_use_wgc_capture() and capture_window_wgc is not None)
                        else None
                    )
                    if img is None:
                        img = self._safe_capture_region(x, y, w, h, use_dxgi, allow_wgc=False)
                offset_x, offset_y = x, y

            elif self.mode == 'region' and self.region:
                x, y, w, h = self.region
                self.overlay_geometry.emit(x, y, w, h)
                img = None
                allow_unchanged = (not self.force_refresh) and (_state.prev_frame is not None)
                if _use_wgc_capture() and capture_region_wgc_ex is not None:
                    st, frame = capture_region_wgc_ex(x, y, w, h, allow_unchanged=allow_unchanged)
                    if st == 'unchanged' and allow_unchanged:
                        return
                    if st == 'ok' and frame is not None:
                        img = frame
                if img is None and use_dxgi and capture_region_dxgi_ex is not None:
                    st, frame = capture_region_dxgi_ex(x, y, w, h)
                    if st == 'unchanged' and allow_unchanged:
                        return
                    if st == 'ok' and frame is not None:
                        img = frame
                if img is None:
                    img = self._safe_capture_region(x, y, w, h, use_dxgi=False, allow_wgc=False)
                offset_x, offset_y = x, y

            else:
                if self.initial_frame is not None and not self.force_refresh:
                    img = self.initial_frame
                else:
                    img = None
                    allow_unchanged = (not self.force_refresh) and (_state.prev_frame is not None)
                    if _use_wgc_capture() and capture_fullscreen_wgc_ex is not None:
                        st, frame = capture_fullscreen_wgc_ex(allow_unchanged=allow_unchanged)
                        if st == 'unchanged' and allow_unchanged:
                            return
                        if st == 'ok' and frame is not None:
                            img = frame
                    if img is None and use_dxgi and capture_fullscreen_dxgi_ex is not None:
                        st, frame = capture_fullscreen_dxgi_ex()
                        if st == 'unchanged' and allow_unchanged:
                            return
                        if st == 'ok' and frame is not None:
                            img = frame
                    if img is None:
                        img = self._safe_capture_fullscreen(use_dxgi=False, allow_wgc=False)
                offset_x, offset_y = 0, 0
                if img is not None:
                    h_full, w_full = img.shape[:2]
                    self.overlay_geometry.emit(0, 0, w_full, h_full)

            if self._abort or img is None:
                return

            start_frame_hash = frame_hash(img)

            # === 1.5 真局部脏矩形检测（同时支持 fullscreen 与 window 游戏窗口模式！）===
            prev_frame = None if self.force_refresh else _state.prev_frame
            prev_ocr_results = None if self.force_refresh else _state.prev_ocr_results

            can_incremental = (
                config.get('enable_incremental_ocr', True)
                and compute_dirty_rects is not None
                and self.mode in ('fullscreen', 'window')
                and prev_frame is not None
                and prev_frame.shape == img.shape
            )

            dirty_rects = []
            if can_incremental:
                block_size = config.get('dirty_block_size', 32)
                threshold = config.get('dirty_threshold', 8)
                dirty_rects = compute_dirty_rects(prev_frame, img, block_size, threshold)
                if not dirty_rects and not _has_anchored_stroke_change(
                        prev_frame, img, _state.last_anchored_items):
                    self.finished_status.emit('画面无变化，保持当前译文')
                    return

            if self._abort:
                return

            # === 2. OCR 识别（支持局部脏区域增量 OCR）===
            used_winrt = _should_use_winrt(self.src_lang)
            gpu_active = (not used_winrt) and bool(config.get('use_directml', True)) and is_directml_available()
            if used_winrt:
                engine_tag = 'WinRT'
            elif gpu_active:
                engine_tag = 'RapidOCR GPU'
            else:
                engine_tag = 'RapidOCR'
            self.finished_status.emit(f'OCR 识别中 ({engine_tag})...')

            h_img, w_img = img.shape[:2]
            total_area = max(1, h_img * w_img)
            dirty_area = sum(r[2] * r[3] for r in dirty_rects)
            # DirectML 下变尺寸脏矩形会触发 DX12 着色器重编译，仅纯 CPU RapidOCR 路径启用增量裁剪
            use_incremental = (
                can_incremental
                and not used_winrt
                and not gpu_active
                and bool(dirty_rects)
                and dirty_area < total_area * 0.5
                and prev_ocr_results is not None
            )

            if use_incremental:
                merged = merge_nearby_rects(dirty_rects, gap=80)
                if len(merged) > 8:
                    use_incremental = False
                else:
                    # 外扩 24px 防止文字被网格边界截断，并沿旧文本框完整外包避免拦腰切碎文字
                    padded = pad_rects(merged, pad=24, img_w=w_img, img_h=h_img)
                    padded = _expand_dirty_rects_for_boxes(
                        padded, prev_ocr_results, w_img, h_img, margin=8
                    )
                    padded = merge_nearby_rects(padded, gap=16)
                    padded_area = sum(r[2] * r[3] for r in padded)
                    if len(padded) > 8 or padded_area >= total_area * 0.55:
                        use_incremental = False
                    else:
                        new_results = []
                        for (rx, ry, rw, rh) in padded:
                            if rw < 8 or rh < 8:
                                continue
                            crop = img[ry:ry + rh, rx:rx + rw]
                            sub_result, c_scale = _run_ocr_on_image(
                                crop, self.src_lang, self.mode, use_multi_scale=False
                            )
                            for item in sub_result:
                                if not item or len(item) < 2:
                                    continue
                                box, text = item[0], item[1]
                                conf = item[2] if len(item) >= 3 else 1.0
                                mapped_box = [
                                    [p[0] / c_scale + rx, p[1] / c_scale + ry]
                                    for p in box
                                ]
                                new_results.append((mapped_box, text, conf))

                        # 保留未与任何脏区域相交的旧 OCR 项（已归一化并收缩，禁止二次收缩）
                        retained_ocr = []
                        for item in prev_ocr_results:
                            if not item or len(item) < 2:
                                continue
                            box = item[0]
                            if not any(_box_intersects_rect(box, r) for r in padded):
                                conf = item[2] if len(item) >= 3 else 1.0
                                retained_ocr.append((box, item[1], conf))
                        result = new_results
                        scale = 1.0

            if not use_incremental:
                retained_ocr = []
                use_ms = bool(config.get('enable_multi_scale', True)) and not _should_use_winrt(self.src_lang)
                gpu_dirty = dirty_rects if (can_incremental and gpu_active and dirty_rects and prev_ocr_results) else None
                if gpu_dirty is not None:
                    try:
                        result, scale = _run_ocr_on_image(
                            img, self.src_lang, self.mode, use_multi_scale=use_ms,
                            dirty_rects=gpu_dirty, prev_ocr_results=prev_ocr_results,
                        )
                    except TypeError as exc:
                        if 'dirty_rects' not in str(exc):
                            raise
                        result, scale = _run_ocr_on_image(
                            img, self.src_lang, self.mode, use_multi_scale=use_ms
                        )
                else:
                    result, scale = _run_ocr_on_image(
                        img, self.src_lang, self.mode, use_multi_scale=use_ms
                    )

            # 仅对本帧新识别项换算原图坐标与收紧 RapidOCR 外框，再与已归一化旧项合并
            normalized_ocr = list(retained_ocr)
            for item in (result or []):
                if not item or len(item) < 2:
                    continue
                box, text = item[0], item[1]
                conf = item[2] if len(item) >= 3 else 1.0
                if scale != 1.0:
                    box = [[p[0] / scale, p[1] / scale] for p in box]
                if not used_winrt:
                    box = _tighten_rapidocr_box(box)
                normalized_ocr.append((box, text, conf))

            if self._abort or not self._can_commit_state(state_epoch):
                return

            if self.mode in ('fullscreen', 'window'):
                with _state.lock:
                    if not self._can_commit_state(state_epoch):
                        return
                    _state.prev_ocr_results = normalized_ocr[:250]

            # === 3. 先拼合同水平基线的横向碎片，再清洗过滤（防止尾部短碎片如「る(19/20)」被单字噪点过滤器误杀）===
            conf_filtered = []
            conf_thresh = _to_float(config.get('ocr_conf_threshold', 40), 100, 0.4)

            for box, text, conf in normalized_ocr:
                try:
                    conf_f = float(conf)
                except (TypeError, ValueError):
                    conf_f = 1.0
                if not text or not text.strip():
                    continue
                if conf_f < conf_thresh:
                    continue
                conf_filtered.append((box, text))

            conf_filtered = _merge_same_row_fragments(conf_filtered, self.src_lang)

            to_translate = []
            raw_texts = []
            for box, text in conf_filtered:
                text_key = _clean_ocr_text(text, self.src_lang, strip_leading_geom=False)
                if not text_key or not _should_translate(text_key, self.src_lang, self.dest_lang):
                    continue
                raw_texts.append(text_key)
                to_translate.append((box, text_key))

            if not to_translate:
                prev_hash = _state.last_frame_hash
                scene_dist = (
                    frame_hash_distance(start_frame_hash, prev_hash)
                    if (prev_hash is not None and start_frame_hash is not None)
                    else 0
                )
                with _state.lock:
                    if not self._can_commit_state(state_epoch):
                        return
                    if (not self.force_refresh
                            and _state.last_anchored_items
                            and scene_dist < 16
                            and _state.empty_ocr_streak < 1):
                        # 单帧偶发漏检且未大幅切页：暂保当前字幕，置空 prev_frame 触发下一帧立即复核
                        _state.empty_ocr_streak += 1
                        _state.prev_frame = None
                        _state.last_texts_hash = None
                        should_recheck_empty = True
                    else:
                        should_recheck_empty = False
                        _state.empty_ocr_streak = 0
                        _state.prev_frame = img
                        _state.last_texts_hash = None
                        _state.last_texts = []
                        _state.last_anchored_items = []
                        _state.last_frame_hash = start_frame_hash
                        _state.stable_text_frames = 0
                if should_recheck_empty:
                    self.finished_status.emit('复核画面文字...')
                    self.recheck_needed.emit()
                    return
                # 发空批次以清除旧覆盖层（例如关掉背包回到 3D 跑图画面时自动清屏）
                self.batch_start.emit(0)
                self.finished_status.emit('未检测到需翻译的文字')
                self.batch_done.emit()
                return

            with _state.lock:
                if not self._can_commit_state(state_epoch):
                    return
                _state.empty_ocr_streak = 0
                prev_frame_hash = _state.last_frame_hash
                _state.last_frame_hash = start_frame_hash

            # === 3.3 时空滤波（当确认帧数 > 1 时对 WinRT 与 RapidOCR 均生效）===
            has_unconfirmed_texts = False
            if (not self.force_refresh
                    and config.get('enable_temporal_filter', True)
                    and _HAS_ADV_OCR):
                min_frames = int(config.get('temporal_confirm_frames', 1))
                if min_frames > 1:
                    orig_count = len(to_translate)
                    confirmed_texts = temporal_filter(raw_texts, min_frames)
                    to_translate = [(b, t) for b, t in to_translate if t in confirmed_texts]
                    raw_texts = [t for _, t in to_translate]
                    has_unconfirmed_texts = len(to_translate) < orig_count
                    if not to_translate:
                        # 旧页面文本已全部消失：立刻清掉过期覆盖层，且不锁死 prev_frame，触发下一帧立即确认
                        need_clear_emit = False
                        with _state.lock:
                            if not self._can_commit_state(state_epoch):
                                return
                            if _state.last_texts_hash is not None:
                                _state.last_texts_hash = None
                                _state.last_texts = []
                                _state.last_anchored_items = []
                                _state.stable_text_frames = 0
                                need_clear_emit = True
                        if need_clear_emit:
                            self.batch_start.emit(0)
                            self.batch_done.emit()
                        self.finished_status.emit('等待文本稳定确认...')
                        self.recheck_needed.emit()
                        return

            # 仅在全部文本已确认时提交 prev_frame，避免下帧脏矩形为空造成时空滤波死锁
            if not has_unconfirmed_texts:
                with _state.lock:
                    if not self._can_commit_state(state_epoch):
                        return
                    _state.prev_frame = img
            else:
                self.recheck_needed.emit()

            # === 3.5 纵向合并相邻行成段落，最后剥离单侧行首几何符号 ===
            raw_line_boxes = [b for b, _ in to_translate]
            line_metas = []
            if config.get('sentence_mode', False) and self.mode == 'region':
                all_texts = [t for _, t in to_translate]
                all_boxes = [b for b, _ in to_translate]
                xs = [p[0] for box in all_boxes for p in box]
                ys = [p[1] for box in all_boxes for p in box]
                merged_box = [[min(xs), min(ys)], [max(xs), min(ys)],
                              [max(xs), max(ys)], [min(xs), max(ys)]]
                sep = '' if self.src_lang in ('ja', 'zh-CN', 'ko') else ' '
                merged_text = sep.join(all_texts)
                if self.src_lang in ('ja', 'auto'):
                    merged_text = _strip_leading_geom_icon(merged_text)
                line_hs = [
                    max(1.0, float(max(p[1] for p in b) - min(p[1] for p in b)))
                    for b in all_boxes
                ]
                avg_lh = sum(line_hs) / max(1, len(line_hs))
                to_translate = [(merged_box, merged_text)]
                line_metas = [(len(all_boxes), avg_lh)]
            else:
                merged = _merge_lines_into_paragraphs(to_translate)
                to_translate = []
                for m_box, m_text, indices in merged:
                    if self.src_lang in ('ja', 'auto'):
                        m_text = _strip_leading_geom_icon(m_text)
                    to_translate.append((m_box, m_text))
                    line_hs = [
                        max(1.0, float(max(p[1] for p in raw_line_boxes[idx]) - min(p[1] for p in raw_line_boxes[idx])))
                        for idx in indices
                        if 0 <= idx < len(raw_line_boxes)
                    ]
                    if line_hs:
                        avg_lh = sum(line_hs) / len(line_hs)
                    else:
                        avg_lh = max(1.0, float(max(p[1] for p in m_box) - min(p[1] for p in m_box)))
                    line_metas.append((max(1, len(indices)), avg_lh))

            # 固定阅读序排序，保证多标签发射顺序与避让结果跨帧 100% 确定
            if len(to_translate) > 1:
                paired = sorted(
                    zip(to_translate, line_metas),
                    key=lambda pair: (
                        int(min(p[1] for p in pair[0][0]) // 16),
                        int(min(p[0] for p in pair[0][0]) // 16),
                    ),
                )
                to_translate = [p[0] for p in paired]
                line_metas = [p[1] for p in paired]

            # === 4. 精确位置+内容哈希去重 + 动态背景文字锚定复用 + 静态单帧漏检保护 ===
            cur_texts_hash = _texts_hash(to_translate)
            if not self.force_refresh and cur_texts_hash == _state.last_texts_hash:
                for item in _state.last_anchored_items:
                    if item.get('miss_count'):
                        item['miss_count'] = 0
                _state.stable_text_frames += 1
                self.finished_status.emit('内容无变化，跳过翻译')
                return

            anchored_matched_map = {}
            carried_miss_indices = set()
            if not self.force_refresh and _state.last_anchored_items:
                all_matched, anchored_matched_map = _match_prev_anchored_items(
                    to_translate, _state.last_anchored_items
                )
                if (not all_matched
                        and len(_state.last_anchored_items) >= 2
                        and prev_frame is not None
                        and prev_frame.shape == img.shape):
                    scene_dist = (
                        frame_hash_distance(start_frame_hash, prev_frame_hash)
                        if (prev_frame_hash is not None and start_frame_hash is not None)
                        else 9999
                    )
                    min_keep = max(1, int(len(_state.last_anchored_items) * 0.55))
                    if scene_dist < 12 and len(anchored_matched_map) >= min_keep:
                        matched_prev_ids = {id(v) for v in anchored_matched_map.values()}
                        cur_rects = [_box_rect(b)[:4] for b, _ in to_translate]
                        h_img_f, w_img_f = img.shape[:2]
                        for prev_item in _state.last_anchored_items:
                            if id(prev_item) in matched_prev_ids:
                                continue
                            if int(prev_item.get('miss_count', 0)) >= 1:
                                continue
                            p_box = prev_item.get('box')
                            if not p_box:
                                continue
                            px1, py1, px2, py2, _pw, _ph = _box_rect(p_box)
                            if any(
                                min(px2, cx2) > max(px1, cx1) and min(py2, cy2) > max(py1, cy1)
                                for (cx1, cy1, cx2, cy2) in cur_rects
                            ):
                                continue
                            ix1 = max(0, int(px1) - 2)
                            iy1 = max(0, int(py1) - 2)
                            ix2 = min(w_img_f, int(px2) + 2)
                            iy2 = min(h_img_f, int(py2) + 2)
                            if ix2 <= ix1 or iy2 <= iy1:
                                continue
                            diff_patch = np.abs(
                                img[iy1:iy2, ix1:ix2, :3].astype(np.int16)
                                - prev_frame[iy1:iy2, ix1:ix2, :3].astype(np.int16)
                            )
                            patch_mad = float(diff_patch.mean())
                            strong_ratio = float((diff_patch.max(axis=-1) > 24).mean())
                            if patch_mad < 6.0 and strong_ratio < 0.03:
                                new_idx = len(to_translate)
                                to_translate.append((p_box, prev_item['text']))
                                prev_st = prev_item.get('style') or {}
                                line_metas.append((
                                    int(prev_st.get('line_count') or 1),
                                    float(prev_st.get('line_h') or max(1.0, _ph)),
                                ))
                                anchored_matched_map[new_idx] = prev_item
                                carried_miss_indices.add(new_idx)
                        if carried_miss_indices:
                            all_matched = (
                                len(to_translate) == len(_state.last_anchored_items)
                                and len(anchored_matched_map) == len(to_translate)
                            )
                if all_matched:
                    with _state.lock:
                        if not self._can_commit_state(state_epoch):
                            return
                        carried_ids = {id(anchored_matched_map[idx]) for idx in carried_miss_indices}
                        for item in _state.last_anchored_items:
                            item['miss_count'] = (item.get('miss_count', 0) + 1) if id(item) in carried_ids else 0
                        _state.stable_text_frames += 1
                        _state.last_texts_hash = _texts_hash(to_translate) if carried_miss_indices else cur_texts_hash
                        _state.last_texts = [t for _, t in to_translate]
                        if carried_miss_indices:
                            # 清空 prev_frame 并发出复核信号，避免将已消失文字锁死在静态页面
                            _state.prev_frame = None
                    if carried_miss_indices:
                        self.recheck_needed.emit()
                    self.finished_status.emit('画面文字稳定，保持当前译文')
                    return

            if carried_miss_indices:
                cur_texts_hash = _texts_hash(to_translate)
            with _state.lock:
                if not self._can_commit_state(state_epoch):
                    return
                _state.stable_text_frames = 0
                _state.last_texts_hash = cur_texts_hash
                _state.last_texts = [t for _, t in to_translate]

            # === 4.5 原位底色采样 + 自动排版对齐推断 ===
            adaptive_color = config.get('adaptive_overlay_color', True)
            styles = [
                sample_box_style(img, box) if adaptive_color else {}
                for box, _ in to_translate
            ]
            align_infos = _infer_box_alignments(to_translate)
            for i, a_info in enumerate(align_infos):
                styles[i]['align'] = a_info['align']
                if a_info['anchor_cx'] is not None:
                    styles[i]['anchor_cx_local'] = a_info['anchor_cx']
                    styles[i]['anchor_cx'] = a_info['anchor_cx'] + offset_x
                if i < len(line_metas):
                    styles[i]['line_count'] = line_metas[i][0]
                    styles[i]['line_h'] = line_metas[i][1]

            total = len(to_translate)
            self.batch_start.emit(total)
            batch_started = True
            self.finished_status.emit(f'翻译中 ({total} 段)...')

            # === 5. 翻译（原位锚定复用 → 术语表精确命中 → SQLite 缓存 → 增量调用翻译 API）===
            texts_only = [t for _, t in to_translate]
            resolved = [None] * len(texts_only)

            if anchored_matched_map:
                cur_rects_lock = [_box_rect(b)[:4] for b, _ in to_translate]
                for i, prev_item in anchored_matched_map.items():
                    prev_trans = prev_item.get('translated')
                    if prev_trans is not None:
                        resolved[i] = prev_trans
                        cur_x1, cur_y1, cur_x2, cur_y2, cur_w, cur_h = _box_rect(to_translate[i][0])
                        cur_cx = (cur_x1 + cur_x2) / 2.0
                        cur_cy = (cur_y1 + cur_y2) / 2.0
                        prev_cx = float(prev_item.get('cx', cur_cx))
                        prev_cy = float(prev_item.get('cy', cur_cy))
                        prev_box = prev_item.get('box')
                        prev_w = float(prev_item.get('w', cur_w))
                        prev_h = float(prev_item.get('h', cur_h))
                        in_place_anchor = (
                            (abs(cur_cx - prev_cx) <= 24.0 and abs(cur_cy - prev_cy) <= 20.0)
                            or (abs(cur_cy - prev_cy) <= max(20.0, prev_h * 0.90) and prev_w >= cur_w * 0.90)
                        )
                        prev_style = prev_item.get('style') or {}
                        lock_keys = (
                            ('bg', 'fg', 'border', 'align', 'anchor_cx_local', 'line_count', 'line_h')
                            if in_place_anchor
                            else ('bg', 'fg', 'border')
                        )
                        for ck in lock_keys:
                            if ck in prev_style:
                                styles[i][ck] = prev_style[ck]
                        if in_place_anchor:
                            if 'anchor_cx_local' in prev_style and prev_style['anchor_cx_local'] is not None:
                                styles[i]['anchor_cx'] = prev_style['anchor_cx_local'] + offset_x
                            elif 'anchor_cx' in prev_style and offset_x == 0:
                                styles[i]['anchor_cx'] = prev_style['anchor_cx']
                        if prev_box and (
                            (in_place_anchor and prev_w >= cur_w * 0.90 and prev_h >= cur_h * 0.85)
                            or prev_w > cur_w * 1.15
                        ):
                            px1_b, py1_b, px2_b, py2_b, _pw_b, _ph_b = _box_rect(prev_box)
                            overlaps_sibling = any(
                                j != i
                                and (min(px2_b, ox2) - max(px1_b, ox1)) > 2.0
                                and (min(py2_b, oy2) - max(py1_b, oy1)) > 2.0
                                for j, (ox1, oy1, ox2, oy2) in enumerate(cur_rects_lock)
                            )
                            if not overlaps_sibling:
                                to_translate[i] = (prev_box, to_translate[i][1])
                                cur_rects_lock[i] = (px1_b, py1_b, px2_b, py2_b)

            carried_miss_counts = {
                idx: int(anchored_matched_map[idx].get('miss_count', 0)) + 1
                for idx in carried_miss_indices
                if idx in anchored_matched_map
            }

            # 5.0 会话内剪贴板回显短暂直替 + 术语词典精确命中（0ms，0 费用）
            for i, t in enumerate(texts_only):
                if resolved[i] is None:
                    echo_hit = lookup_clipboard_echo(t, src_lang=self.src_lang, dest_lang=self.dest_lang)
                    if echo_hit is not None:
                        resolved[i] = echo_hit
                        continue
                    exact = lookup_glossary_exact(t)
                    if exact is not None:
                        resolved[i] = exact

            # 5.1 查询 SQLite 翻译缓存（本地模式始终查询本地缓存；AI 模式跳过低质 mt 缓存）
            cache_tier = 'ai' if self.provider == 'ai' else 'mt'
            remaining_for_cache = [i for i, v in enumerate(resolved) if v is None]
            if remaining_for_cache and _HAS_CACHE and (self.local_only or config.get('enable_cache', True)):
                sub_texts = [texts_only[i] for i in remaining_for_cache]
                prefer_tier = 'ai' if (not self.local_only and self.provider == 'ai') else ''
                if prefer_tier:
                    cached_list, _ = _cache_get_batch(sub_texts, self.src_lang, self.dest_lang, prefer_tier)
                else:
                    cached_list, _ = _cache_get_batch(sub_texts, self.src_lang, self.dest_lang)
                for idx, val in zip(remaining_for_cache, cached_list):
                    if val is not None:
                        resolved[idx] = val

            # 5.2 先立刻输出已命中的条目（固定 UI 0ms 秒出不闪烁；同形等价词条不盖多余遮罩）
            done = 0
            for i, val in enumerate(resolved):
                if val is not None:
                    if self._abort:
                        return
                    if not _is_redundant_identical_translation(
                        texts_only[i], val, self.src_lang, self.dest_lang
                    ):
                        box, _ = to_translate[i]
                        screen_box = [[p[0] + offset_x, p[1] + offset_y] for p in box]
                        self.result_ready.emit(screen_box, val, styles[i])
                    done += 1
                    self.progress.emit(done, total)

            missed_indices = [i for i, v in enumerate(resolved) if v is None]
            if not missed_indices:
                if self._abort:
                    return
                self._commit_anchored_items(
                    to_translate, resolved, styles, carried_miss_counts=carried_miss_counts,
                    expected_epoch=state_epoch,
                )
                elapsed = time.time() - start_time
                hit_tag = '本地命中' if self.local_only else '缓存命中'
                self.finished_status.emit(f'完成 ({elapsed:.2f}s, {hit_tag})')
                batch_started = False
                self.batch_done.emit()
                return

            if self.local_only:
                if self._abort:
                    return
                self._commit_anchored_items(
                    to_translate, resolved, styles, carried_miss_counts=carried_miss_counts,
                    expected_epoch=state_epoch,
                )
                elapsed = time.time() - start_time
                if done > 0:
                    self.finished_status.emit(f'完成 ({elapsed:.2f}s, 本地命中 {done}/{total})')
                else:
                    self.finished_status.emit(f'本地未命中 ({total} 段未匹配词库/缓存)')
                batch_started = False
                self.batch_done.emit()
                return

            # 在发起网络翻译前，无条件清除非原地延续（如切页/换句）的旧页过期标签，避免滞留新画面
            pending_boxes = _select_keep_pending_boxes(
                to_translate, missed_indices, _state.last_anchored_items,
                offset_x=offset_x, offset_y=offset_y,
            )
            self.prune_stale.emit(pending_boxes)

            # 去重未命中文本，同一帧重复词条只发一次 API
            unique_missed_texts = []
            text_to_indices = {}
            for idx in missed_indices:
                t = texts_only[idx]
                if t not in text_to_indices:
                    text_to_indices[t] = []
                    unique_missed_texts.append(t)
                text_to_indices[t].append(idx)

            cache_writes_text = []
            cache_writes_trans = []
            self.finished_status.emit(f'翻译中 ({len(unique_missed_texts)}/{total} 段新文本)...')

            if self.provider == 'ai':
                ai_cfg = config.get('ai', {})
                api_key = (ai_cfg.get('api_key', '') or '').strip()
                base_url = (ai_cfg.get('base_url', '') or '').strip()
                model = (ai_cfg.get('model', '') or '').strip()
                is_local = 'localhost' in base_url or '127.0.0.1' in base_url

                if not model or (not api_key and not is_local):
                    with _state.lock:
                        if self._can_commit_state(state_epoch):
                            _state.last_texts_hash = None
                            _state.prev_frame = None
                    self.finished_error.emit('请先在设置中配置 AI API Key 和模型')
                    batch_started = False
                    self.batch_done.emit()
                    return

                from foxo.translation import (
                    plan_ai_chunks, resolve_ai_chunk_strategy,
                    translate_ai_chunk, get_last_ai_latency,
                )
                self.finished_status.emit(f'AI 翻译中 ({len(unique_missed_texts)} 段)...')
                sys_prompt = build_ai_static_system_prompt(
                    self.src_lang, self.dest_lang, is_batch=True
                )
                batch_limit = max(4, min(24, int(config.get('ai_batch_max_items', 12))))
                turbo_mode = bool(config.get('ai_turbo_concurrency', True))
                turbo_chunk_size = max(1, min(12, int(config.get('ai_turbo_chunk_size', 6))))
                max_concurrency = max(2, min(32, int(config.get('ai_max_concurrency', 8))))
                latest_lat = get_last_ai_latency()
                last_ttft_ms = latest_lat.get('ttft_ms') if latest_lat.get('model') == model else None
                eff_turbo, eff_chunk_size, eff_long_len, eff_max_conc = resolve_ai_chunk_strategy(
                    base_url,
                    model,
                    turbo_mode=turbo_mode,
                    batch_limit=batch_limit,
                    turbo_chunk_size=turbo_chunk_size,
                    max_concurrency=max_concurrency,
                    last_ttft_ms=last_ttft_ms,
                )
                chunks = plan_ai_chunks(
                    unique_missed_texts,
                    turbo_mode=eff_turbo,
                    max_items=batch_limit,
                    turbo_chunk_size=eff_chunk_size,
                    long_text_len=eff_long_len,
                )

                stream_queue = queue.Queue()
                emitted_orig_indices = set()
                chunk_queue = list(chunks)
                pending = {}

                def _fill_inflight():
                    pool = get_translate_pool()
                    while chunk_queue and len(pending) < eff_max_conc:
                        if self._abort or self._cancel_event.is_set():
                            chunk_queue.clear()
                            break
                        ch = chunk_queue.pop(0)
                        m_out = {}
                        fut = pool.submit(
                            translate_ai_chunk,
                            ch, sys_prompt, self.src_lang, self.dest_lang,
                            api_key, base_url, model,
                            metrics_out=m_out,
                            on_item=lambda oi, tr, q=stream_queue: q.put((oi, tr)),
                            cancel_event=self._cancel_event,
                        )
                        pending[fut] = (ch, m_out)

                _fill_inflight()

                frame_thresh = int(config.get('frame_hash_threshold', 4))
                watch_thresh = max(frame_thresh * 2, 10)
                local_watch_thresh = max(frame_thresh * 4, 18)
                major_thresh = max(frame_thresh * 6, 28)
                can_winrt_retain = bool(
                    used_winrt or (_HAS_WINRT_OCR and _winrt_ocr is not None and _winrt_ocr.has_language(self.src_lang))
                )
                deadline = time.time() + 45.0
                last_watch_ts = time.monotonic()
                first_err = ''
                any_succeeded = False
                missing_chunk_items = False
                fatal_abort = False
                watch_status = 'ok'
                retention_fut = None
                retention_hash_candidate = None
                retention_dist = 0

                def _apply_one_translation(orig_idx, translated):
                    nonlocal done, any_succeeded
                    if orig_idx in emitted_orig_indices:
                        return
                    if not (0 <= orig_idx < len(unique_missed_texts)):
                        return
                    orig_text = unique_missed_texts[orig_idx]
                    emitted_orig_indices.add(orig_idx)
                    if _is_untranslated_echo(orig_text, translated, self.src_lang, self.dest_lang):
                        done += len(text_to_indices[orig_text])
                        self.progress.emit(done, total)
                        return
                    any_succeeded = True
                    if translated != orig_text:
                        cache_writes_text.append(orig_text)
                        cache_writes_trans.append(translated)
                    suppress_overlay = _is_redundant_identical_translation(
                        orig_text, translated, self.src_lang, self.dest_lang
                    )
                    for idx in text_to_indices[orig_text]:
                        resolved[idx] = translated
                        if not suppress_overlay:
                            box = to_translate[idx][0]
                            screen_box = [[p[0] + offset_x, p[1] + offset_y] for p in box]
                            self.result_ready.emit(screen_box, translated, styles[idx])
                        done += 1
                        self.progress.emit(done, total)

                def _drain_stream_queue():
                    while True:
                        if self._abort or self._cancel_event.is_set():
                            return False
                        try:
                            oi, tr = stream_queue.get_nowait()
                        except queue.Empty:
                            return True
                        _apply_one_translation(oi, tr)

                while pending:
                    if self._abort or self._cancel_event.is_set():
                        watch_status = 'aborted'
                        break
                    if not _drain_stream_queue():
                        watch_status = 'aborted'
                        break
                    if time.time() >= deadline:
                        watch_status = 'timeout'
                        break

                    if retention_fut is not None and retention_fut.done():
                        try:
                            ret_score = retention_fut.result()
                        except Exception:
                            ret_score = 0.0
                        retention_fut = None
                        min_ret = 0.45 if len(texts_only) <= 3 else 0.55
                        if ret_score >= min_ret:
                            start_frame_hash = retention_hash_candidate
                        else:
                            abort_cancel_event(self._cancel_event)
                            chunk_queue.clear()
                            for rem_f in pending:
                                rem_f.cancel()
                            watch_status = 'scene_changed_major' if retention_dist >= major_thresh else 'scene_changed'
                            break

                    completed_futs = [f for f in list(pending.keys()) if f.done()]
                    if not completed_futs:
                        # 事件唤醒排空 SSE 增量流（0ms 响应首条上屏），异步复核文字留存防阻塞流式渲染
                        try:
                            oi, tr = stream_queue.get(timeout=0.03)
                            _apply_one_translation(oi, tr)
                            if not _drain_stream_queue():
                                watch_status = 'aborted'
                                break
                        except queue.Empty:
                            pass
                        if self._abort or self._cancel_event.is_set():
                            watch_status = 'aborted'
                            break
                        if self.single_shot or retention_fut is not None:
                            continue
                        now_ts = time.monotonic()
                        if (now_ts - last_watch_ts) < 0.12:
                            continue
                        last_watch_ts = now_ts
                        try:
                            st, check_img = self._grab_check_frame(use_dxgi)
                        except Exception:
                            st, check_img = 'ok', None
                        if st == 'unchanged':
                            continue
                        if st in ('window_closed', 'window_inactive'):
                            abort_cancel_event(self._cancel_event)
                            watch_status = st
                            break
                        if check_img is not None and start_frame_hash is not None:
                            cur_h = frame_hash(check_img)
                            dist = frame_hash_distance(cur_h, start_frame_hash)
                            local_dist = frame_hash_local_distance(cur_h, start_frame_hash)
                            if dist >= watch_thresh or (can_winrt_retain and local_dist >= local_watch_thresh):
                                if can_winrt_retain:
                                    min_retention = 0.45 if len(texts_only) <= 3 else 0.55
                                    retention_hash_candidate = cur_h
                                    retention_dist = dist
                                    retention_fut = get_translate_pool().submit(
                                        _check_text_retention_winrt,
                                        check_img, texts_only, self.src_lang, self.dest_lang,
                                        orig_boxes=[b for b, _ in to_translate],
                                        min_retention=min_retention,
                                    )
                                    continue
                                elif dist < max(frame_thresh * 3, 14):
                                    continue
                                abort_cancel_event(self._cancel_event)
                                chunk_queue.clear()
                                for rem_f in pending:
                                    rem_f.cancel()
                                if dist >= major_thresh:
                                    watch_status = 'scene_changed_major'
                                else:
                                    watch_status = 'scene_changed'
                                break
                        continue

                    if not _drain_stream_queue():
                        watch_status = 'aborted'
                        break

                    for fut in completed_futs:
                        chunk, m_out = pending.pop(fut)
                        try:
                            chunk_map, err_msg = fut.result()
                        except Exception as e:
                            chunk_map, err_msg = {}, str(e)[:160]

                        if self._abort or self._cancel_event.is_set():
                            watch_status = 'aborted'
                            break

                        if chunk_map:
                            ttft_val = m_out.get('ttft_ms')
                            if ttft_val is not None:
                                self.ai_latency.emit(
                                    str(m_out.get('model') or model),
                                    int(ttft_val),
                                    int(m_out.get('total_ms') or ttft_val),
                                )
                        elif err_msg and not first_err:
                            first_err = err_msg
                            if any(tag in err_msg for tag in ('HTTP 401', 'HTTP 403', 'HTTP 404', '未配置')):
                                fatal_abort = True
                                watch_status = 'fatal_error'
                                abort_cancel_event(self._cancel_event)
                                chunk_queue.clear()
                                for rem_f in pending:
                                    rem_f.cancel()
                                break

                        for orig_idx, _orig_txt in chunk:
                            if fatal_abort:
                                break
                            if self._abort or self._cancel_event.is_set():
                                watch_status = 'aborted'
                                break
                            if orig_idx in emitted_orig_indices:
                                continue
                            val = chunk_map.get(orig_idx)
                            if val is None:
                                missing_chunk_items = True
                            _apply_one_translation(orig_idx, val)
                        if watch_status == 'aborted' or fatal_abort:
                            break
                    if fatal_abort:
                        break
                    if watch_status == 'ok':
                        _fill_inflight()

                if retention_fut is not None:
                    try:
                        retention_fut.cancel()
                    except Exception:
                        pass

                if watch_status in ('aborted', 'window_closed', 'window_inactive', 'scene_changed', 'scene_changed_major'):
                    abort_cancel_event(self._cancel_event)
                    chunk_queue.clear()
                    for rem_fut in list(pending.keys()):
                        rem_fut.cancel()

                    if cache_writes_text and config.get('enable_cache', True) and _HAS_CACHE:
                        _cache_put_batch(cache_writes_text, cache_writes_trans,
                                         self.src_lang, self.dest_lang, cache_tier)

                    if watch_status == 'window_closed':
                        batch_started = False
                        self._clear_overlay_and_state('目标窗口已关闭', expected_epoch=state_epoch)
                    elif watch_status == 'window_inactive':
                        batch_started = False
                        self._clear_overlay_and_state('目标窗口未在前台，已暂停翻译', expected_epoch=state_epoch)
                    elif watch_status in ('scene_changed', 'scene_changed_major'):
                        batch_started = False
                        self._clear_overlay_and_state('画面已切换，正在刷新...', expected_epoch=state_epoch)
                        self.recheck_needed.emit()
                    return

                if watch_status == 'timeout':
                    abort_cancel_event(self._cancel_event)
                    chunk_queue.clear()
                    for rem_fut in list(pending.keys()):
                        rem_fut.cancel()

                if not any_succeeded:
                    with _state.lock:
                        if self._can_commit_state(state_epoch):
                            _state.last_texts_hash = None
                            _state.prev_frame = None
                            _state.last_anchored_items = []
                            _state.stable_text_frames = 0
                    self.finished_error.emit(first_err or 'AI 翻译超时或未返回有效译文')
                    batch_started = False
                    self.batch_done.emit()
                    return

                partial_failed = (
                    watch_status in ('timeout', 'fatal_error')
                    or bool(first_err)
                    or missing_chunk_items
                    or len(emitted_orig_indices) < len(unique_missed_texts)
                )
                if partial_failed:
                    if cache_writes_text and config.get('enable_cache', True) and _HAS_CACHE:
                        _cache_put_batch(cache_writes_text, cache_writes_trans,
                                         self.src_lang, self.dest_lang, cache_tier)
                    self._commit_anchored_items(
                        to_translate, resolved, styles, carried_miss_counts=carried_miss_counts,
                        expected_epoch=state_epoch,
                    )
                    with _state.lock:
                        if self._can_commit_state(state_epoch):
                            _state.last_texts_hash = None
                            _state.prev_frame = None
                    self.finished_error.emit(first_err or '部分 AI 翻译超时或未返回，稍后自动重试')
                    batch_started = False
                    self.batch_done.emit()
                    return
            else:
                non_ai_chunks = []
                cur_chunk = []
                cur_chars = 0
                batch_capable = self.provider in ('baidu', 'youdao', 'deepl')
                for orig_text in unique_missed_texts:
                    if batch_capable and '\n' not in orig_text and len(orig_text) <= 400:
                        if cur_chunk and (len(cur_chunk) >= 10 or cur_chars + len(orig_text) + 1 > 1000):
                            non_ai_chunks.append(cur_chunk)
                            cur_chunk = []
                            cur_chars = 0
                        cur_chunk.append(orig_text)
                        cur_chars += len(orig_text) + 1
                    else:
                        if cur_chunk:
                            non_ai_chunks.append(cur_chunk)
                            cur_chunk = []
                            cur_chars = 0
                        non_ai_chunks.append([orig_text])
                if cur_chunk:
                    non_ai_chunks.append(cur_chunk)

                def _run_non_ai_chunk(chunk_texts):
                    if len(chunk_texts) == 1:
                        t0 = chunk_texts[0]
                        return [(t0, translate_one(t0, self.src_lang, self.dest_lang, self.provider))]
                    res_list = translate_batch_non_ai(
                        chunk_texts, self.src_lang, self.dest_lang, provider=self.provider
                    )
                    return list(zip(chunk_texts, res_list))

                futures = {}
                for ch_texts in non_ai_chunks:
                    if self._abort:
                        return
                    fut = get_translate_pool().submit(_run_non_ai_chunk, ch_texts)
                    futures[fut] = ch_texts

                frame_thresh = int(config.get('frame_hash_threshold', 4))
                watch_thresh = max(frame_thresh * 2, 10)
                local_watch_thresh = max(frame_thresh * 4, 18)
                major_thresh = max(frame_thresh * 6, 28)
                can_winrt_retain = bool(
                    used_winrt or (_HAS_WINRT_OCR and _winrt_ocr is not None and _winrt_ocr.has_language(self.src_lang))
                )
                deadline = time.time() + 120.0
                last_watch_ts = time.monotonic()
                watch_status = 'ok'
                non_ai_any_succeeded = False
                non_ai_had_error = False
                non_ai_first_err = ''
                pending_map = dict(futures)

                while pending_map:
                    if self._abort or self._cancel_event.is_set():
                        watch_status = 'aborted'
                        break
                    if time.time() >= deadline:
                        watch_status = 'timeout'
                        abort_cancel_event(self._cancel_event)
                        for fut, ch_texts in list(pending_map.items()):
                            if not fut.done():
                                fut.cancel()
                                for orig_text in ch_texts:
                                    done += len(text_to_indices[orig_text])
                                self.progress.emit(done, total)
                        pending_map.clear()
                        break

                    completed_futs = [f for f in list(pending_map.keys()) if f.done()]
                    if not completed_futs:
                        time.sleep(0.04)
                        if self._abort or self._cancel_event.is_set():
                            watch_status = 'aborted'
                            break
                        if self.single_shot:
                            continue
                        now_ts = time.monotonic()
                        if (now_ts - last_watch_ts) < 0.12:
                            continue
                        last_watch_ts = now_ts
                        try:
                            st, check_img = self._grab_check_frame(use_dxgi)
                        except Exception:
                            st, check_img = 'ok', None
                        if st == 'unchanged':
                            continue
                        if st in ('window_closed', 'window_inactive'):
                            abort_cancel_event(self._cancel_event)
                            watch_status = st
                            break
                        if check_img is not None and start_frame_hash is not None:
                            cur_h = frame_hash(check_img)
                            dist = frame_hash_distance(cur_h, start_frame_hash)
                            local_dist = frame_hash_local_distance(cur_h, start_frame_hash)
                            if dist >= watch_thresh or (can_winrt_retain and local_dist >= local_watch_thresh):
                                if can_winrt_retain:
                                    min_retention = 0.45 if len(texts_only) <= 3 else 0.55
                                    if _check_text_retention_winrt(
                                            check_img, texts_only, self.src_lang, self.dest_lang,
                                            orig_boxes=[b for b, _ in to_translate],
                                            min_retention=min_retention) >= min_retention:
                                        start_frame_hash = cur_h
                                        continue
                                elif dist < max(frame_thresh * 3, 14):
                                    continue
                                abort_cancel_event(self._cancel_event)
                                for rem_f in pending_map:
                                    rem_f.cancel()
                                watch_status = 'scene_changed_major' if dist >= major_thresh else 'scene_changed'
                                break
                        continue

                    for fut in completed_futs:
                        ch_texts = pending_map.pop(fut)
                        if self._abort or self._cancel_event.is_set():
                            watch_status = 'aborted'
                            break
                        try:
                            pairs = fut.result(timeout=0.1)
                        except Exception as e:
                            non_ai_had_error = True
                            if not non_ai_first_err:
                                non_ai_first_err = str(e)[:160]
                            pairs = [(t, None) for t in ch_texts]
                        for orig_text, translated in pairs:
                            if translated is None:
                                non_ai_had_error = True
                            if _is_untranslated_echo(orig_text, translated, self.src_lang, self.dest_lang):
                                done += len(text_to_indices[orig_text])
                                self.progress.emit(done, total)
                                continue
                            non_ai_any_succeeded = True
                            if translated != orig_text:
                                cache_writes_text.append(orig_text)
                                cache_writes_trans.append(translated)
                            suppress_overlay = _is_redundant_identical_translation(
                                orig_text, translated, self.src_lang, self.dest_lang
                            )
                            for idx in text_to_indices[orig_text]:
                                resolved[idx] = translated
                                if not suppress_overlay:
                                    box = to_translate[idx][0]
                                    screen_box = [[p[0] + offset_x, p[1] + offset_y] for p in box]
                                    self.result_ready.emit(screen_box, translated, styles[idx])
                                done += 1
                                self.progress.emit(done, total)

                if watch_status in ('aborted', 'window_closed', 'window_inactive', 'scene_changed', 'scene_changed_major'):
                    abort_cancel_event(self._cancel_event)
                    for rem_fut in list(pending_map.keys()):
                        rem_fut.cancel()
                    if cache_writes_text and config.get('enable_cache', True) and _HAS_CACHE:
                        _cache_put_batch(cache_writes_text, cache_writes_trans,
                                         self.src_lang, self.dest_lang, cache_tier)
                    if watch_status == 'window_closed':
                        batch_started = False
                        self._clear_overlay_and_state('目标窗口已关闭', expected_epoch=state_epoch)
                    elif watch_status == 'window_inactive':
                        batch_started = False
                        self._clear_overlay_and_state('目标窗口未在前台，已暂停翻译', expected_epoch=state_epoch)
                    elif watch_status in ('scene_changed', 'scene_changed_major'):
                        batch_started = False
                        self._clear_overlay_and_state('画面已切换，正在刷新...', expected_epoch=state_epoch)
                        self.recheck_needed.emit()
                    return

                if not non_ai_any_succeeded and (watch_status == 'timeout' or non_ai_had_error):
                    with _state.lock:
                        if self._can_commit_state(state_epoch):
                            _state.last_texts_hash = None
                            _state.prev_frame = None
                            _state.last_anchored_items = []
                            _state.stable_text_frames = 0
                    self.finished_error.emit(non_ai_first_err or '翻译超时或未返回有效译文')
                    batch_started = False
                    self.batch_done.emit()
                    return

                if watch_status == 'timeout' or non_ai_had_error:
                    if cache_writes_text and config.get('enable_cache', True) and _HAS_CACHE:
                        _cache_put_batch(cache_writes_text, cache_writes_trans,
                                         self.src_lang, self.dest_lang, cache_tier)
                    self._commit_anchored_items(
                        to_translate, resolved, styles, carried_miss_counts=carried_miss_counts,
                        expected_epoch=state_epoch,
                    )
                    with _state.lock:
                        if self._can_commit_state(state_epoch):
                            _state.last_texts_hash = None
                            _state.prev_frame = None
                    self.finished_error.emit(non_ai_first_err or '部分翻译超时或失败，稍后自动重试')
                    batch_started = False
                    self.batch_done.emit()
                    return

            # 5.4 批量写入 SQLite 缓存并写入跨帧锚定状态
            if config.get('enable_cache', True) and _HAS_CACHE and cache_writes_text:
                _cache_put_batch(cache_writes_text, cache_writes_trans,
                                 self.src_lang, self.dest_lang, cache_tier)

            if self._abort:
                return

            self._commit_anchored_items(
                to_translate, resolved, styles, carried_miss_counts=carried_miss_counts,
                expected_epoch=state_epoch,
            )
            elapsed = time.time() - start_time
            self.finished_status.emit(f'完成 ({elapsed:.2f}s)')
            batch_started = False
            self.batch_done.emit()

        except Exception as e:
            import traceback
            traceback.print_exc()
            if not self._abort:
                self.finished_error.emit(str(e)[:200])
                if batch_started:
                    self.batch_done.emit()
        finally:
            close_thread_mss()

    def abort(self):
        self._abort = True
        abort_cancel_event(self._cancel_event)
