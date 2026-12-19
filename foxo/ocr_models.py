"""OCR 模型与显卡加速管理：PP-OCRv5 日文增强模型与 DirectML 检测/识别按需下载及解析"""

import os
import requests

from foxo import config as _config_mod

PPOCR_V5_DET_ONNX_NAME = 'ch_PP-OCRv5_det_mobile.onnx'
PPOCR_V5_REC_ONNX_NAME = 'ch_PP-OCRv5_rec_mobile.onnx'
PPOCR_V5_REC_FP16_ONNX_NAME = 'ch_PP-OCRv5_rec_mobile_fp16.onnx'
PPOCR_V5_DICT_NAME = 'ppocrv5_dict.txt'

JAPAN_REC_ONNX_NAME = 'japan_PP-OCRv4_rec_mobile.onnx'
JAPAN_REC_FP16_ONNX_NAME = 'japan_PP-OCRv4_rec_mobile_fp16.onnx'
DET_FP16_ONNX_NAME = 'ch_PP-OCRv4_det_infer_fp16.onnx'
JAPAN_REC_DICT_NAME = 'japan_dict.txt'
JAPAN_REC_MIN_BYTES = 1_000_000
FP16_MIN_BYTES = 500_000
FP16_DEFAULT_OP_BLOCK_LIST = (
    'Softmax', 'LayerNormalization', 'BatchNormalization',
    'ReduceMean', 'ReduceSum', 'Pow', 'Sqrt', 'Div',
    'Resize', 'TopK', 'NonMaxSuppression',
)

PPOCR_V5_DET_ONNX_URLS = (
    'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/onnx/PP-OCRv5/det/ch_PP-OCRv5_det_mobile.onnx',
    'https://huggingface.co/bluecopa/rapidocr-onnx/resolve/main/PP-OCRv5_det.onnx',
)
PPOCR_V5_REC_ONNX_URLS = (
    'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/onnx/PP-OCRv5/rec/ch_PP-OCRv5_rec_mobile.onnx',
    'https://huggingface.co/bluecopa/rapidocr-onnx/resolve/main/ch_PP-OCRv5_rec_mobile_infer.onnx',
)
PPOCR_V5_DICT_URLS = (
    'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/paddle/PP-OCRv5/rec/ch_PP-OCRv5_rec_mobile/ppocrv5_dict.txt',
    'https://huggingface.co/bluecopa/rapidocr-onnx/resolve/main/ppocrv5_dict.txt',
)
JAPAN_REC_ONNX_URLS = (
    'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/onnx/PP-OCRv4/rec/japan_PP-OCRv4_rec_mobile.onnx',
    'https://huggingface.co/DjB314/RapidOCR/resolve/main/onnx/PP-OCRv4/rec/japan_PP-OCRv4_rec_mobile.onnx',
)
JAPAN_REC_DICT_URLS = (
    'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/master/paddle/PP-OCRv4/rec/japan_PP-OCRv4_rec_mobile/japan_dict.txt',
    'https://huggingface.co/DjB314/RapidOCR/resolve/main/paddle/PP-OCRv4/rec/japan_PP-OCRv4_rec_mobile/japan_dict.txt',
)


_dml_available_cache = None


def invalidate_ocr_model_cache():
    """清除 DirectML 可用性探测缓存"""
    global _dml_available_cache
    _dml_available_cache = None


def is_directml_available() -> bool:
    """检测当前环境是否支持 DirectML 显卡推理加速"""
    global _dml_available_cache
    if _dml_available_cache is not None:
        return _dml_available_cache
    try:
        from onnxruntime import get_available_providers
        _dml_available_cache = 'DmlExecutionProvider' in (get_available_providers() or ())
    except Exception:
        _dml_available_cache = False
    return _dml_available_cache


def get_ocr_models_dir() -> str:
    """返回可写 OCR 模型存储目录"""
    return getattr(_config_mod, 'OCR_MODELS_DIR', os.path.join(_config_mod.APP_DIR, 'models', 'ocr'))


def _iter_ocr_model_dirs():
    """按用户可写目录优先、内置资源目录回退顺序枚举 OCR 模型目录"""
    candidates = [get_ocr_models_dir()]
    bundle_dir = getattr(_config_mod, 'BUNDLE_DIR', '')
    if bundle_dir:
        bundle_ocr_dir = os.path.join(bundle_dir, 'models', 'ocr')
        if bundle_ocr_dir not in candidates:
            candidates.append(bundle_ocr_dir)
    for folder in candidates:
        if folder and os.path.isdir(folder):
            yield folder


def get_v5_det_model_path():
    """查找本地或内置打包目录中的 PP-OCRv5 Mobile 检测模型，不存在返回 None"""
    for folder in _iter_ocr_model_dirs():
        p = os.path.join(folder, PPOCR_V5_DET_ONNX_NAME)
        try:
            if os.path.isfile(p) and os.path.getsize(p) >= JAPAN_REC_MIN_BYTES:
                return p
        except OSError:
            continue
    return None


def get_japan_rec_model_paths():
    """查找本地可用的日文增强识别模型（所有目录优先 PP-OCRv5 Mobile，全缺失再回退 PP-OCRv4），返回 (onnx_path, dict_path_or_None)"""
    candidates = (
        (PPOCR_V5_REC_ONNX_NAME, PPOCR_V5_DICT_NAME),
        (JAPAN_REC_ONNX_NAME, JAPAN_REC_DICT_NAME),
    )
    dirs = list(_iter_ocr_model_dirs())
    for rec_name, dict_name in candidates:
        for folder in dirs:
            onnx_path = os.path.join(folder, rec_name)
            if not os.path.isfile(onnx_path):
                continue
            try:
                if os.path.getsize(onnx_path) >= JAPAN_REC_MIN_BYTES:
                    dict_path = os.path.join(folder, dict_name)
                    valid_dict = (
                        dict_path
                        if os.path.isfile(dict_path) and os.path.getsize(dict_path) > 0
                        else None
                    )
                    return onnx_path, valid_dict
            except OSError:
                continue
    return None, None


def get_active_ocr_model_version() -> str:
    """返回当前生效的日文增强模型代际 ('v5' | 'v4' | '')"""
    onnx_path, _ = get_japan_rec_model_paths()
    if not onnx_path:
        return ''
    if os.path.basename(onnx_path) == PPOCR_V5_REC_ONNX_NAME:
        return 'v5'
    return 'v4'


def is_japan_rec_model_ready() -> bool:
    """判断本地日文增强识别模型是否已就绪"""
    return get_japan_rec_model_paths()[0] is not None


def get_fp16_sibling_path(onnx_path: str) -> str:
    """若同目录下存在对应的 *_fp16.onnx 模型文件且体积有效则返回之，否则原样返回原路径"""
    if not onnx_path:
        return onnx_path
    root, ext = os.path.splitext(onnx_path)
    if not root or ext.lower() != '.onnx':
        return onnx_path
    if root.endswith('_fp16'):
        return onnx_path
    fp16_path = f'{root}_fp16{ext}'
    try:
        if os.path.isfile(fp16_path) and os.path.getsize(fp16_path) >= FP16_MIN_BYTES:
            return fp16_path
    except OSError:
        pass
    return onnx_path


def get_det_fp16_model_path():
    """查找本地或内置打包目录中的 DirectML FP16 检测模型，不存在返回 None"""
    for folder in _iter_ocr_model_dirs():
        p = os.path.join(folder, DET_FP16_ONNX_NAME)
        try:
            if os.path.isfile(p) and os.path.getsize(p) >= FP16_MIN_BYTES:
                return p
        except OSError:
            continue
    return None


def convert_onnx_to_fp16(src_path: str, dst_path: str, op_block_list=None) -> str:
    """离线将 FP32 ONNX 模型转为 FP16（保留输入输出 FP32 接口与自定义 metadata，原子写盘）"""
    import onnx
    from onnxconverter_common.float16 import convert_float_to_float16

    model = onnx.load(src_path)
    orig_props = {p.key: p.value for p in model.metadata_props}
    block = list(FP16_DEFAULT_OP_BLOCK_LIST if op_block_list is None else op_block_list)
    try:
        fp16_model = convert_float_to_float16(
            model,
            keep_io_types=True,
            op_block_list=block,
        )
    except ValueError:
        if op_block_list is not None or 'Softmax' not in block:
            raise
        # PP-OCRv5 识别模型末尾含 Softmax，需移出 block_list 以避免 remove_unnecessary_cast_node 报错
        fp16_model = convert_float_to_float16(
            model,
            keep_io_types=True,
            op_block_list=[op for op in block if op != 'Softmax'],
        )
    existing_keys = {p.key for p in fp16_model.metadata_props}
    for k, v in orig_props.items():
        if k not in existing_keys:
            entry = fp16_model.metadata_props.add()
            entry.key = k
            entry.value = v

    os.makedirs(os.path.dirname(os.path.abspath(dst_path)), exist_ok=True)
    tmp_path = dst_path + '.tmp'
    try:
        onnx.save(fp16_model, tmp_path)
        os.replace(tmp_path, dst_path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    return dst_path


def _onnx_has_character_meta(onnx_path: str) -> bool:
    """检查 ONNX 模型元数据是否已内嵌 character 字典"""
    try:
        from onnxruntime import InferenceSession, SessionOptions
        opts = SessionOptions()
        opts.log_severity_level = 4
        sess = InferenceSession(onnx_path, sess_options=opts, providers=['CPUExecutionProvider'])
        meta = sess.get_modelmeta().custom_metadata_map or {}
        return bool(meta.get('character'))
    except Exception:
        return False


def _download_with_mirrors(urls, target_path, min_bytes=1, progress_cb=None, cancel_event=None, timeout=45):
    """按镜像列表顺序流式下载到临时文件并校验最小体积后原子替换"""
    tmp_path = target_path + '.tmp'
    last_err = None
    for url in urls:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError('下载已取消')
        resp = None
        try:
            resp = requests.get(url, stream=True, timeout=timeout, allow_redirects=True)
            if resp.status_code >= 400:
                last_err = f'HTTP {resp.status_code} ({url})'
                continue
            total = int(resp.headers.get('content-length') or 0)
            downloaded = 0
            last_cb = 0
            with open(tmp_path, 'wb') as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if cancel_event is not None and cancel_event.is_set():
                        raise RuntimeError('下载已取消')
                    if not chunk:
                        continue
                    f.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb is not None and (downloaded - last_cb >= 65536 or (total > 0 and downloaded >= total)):
                        last_cb = downloaded
                        try:
                            progress_cb(downloaded, total)
                        except Exception:
                            pass
            if downloaded < min_bytes:
                last_err = f'文件大小异常 ({downloaded} bytes < {min_bytes})'
                continue
            if progress_cb is not None:
                try:
                    progress_cb(downloaded, total or downloaded)
                except Exception:
                    pass
            os.replace(tmp_path, target_path)
            return target_path
        except Exception as e:
            last_err = str(e)
            if cancel_event is not None and cancel_event.is_set():
                raise
        finally:
            if resp is not None:
                try:
                    resp.close()
                except Exception:
                    pass
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
    raise RuntimeError(last_err or '模型下载失败')


def download_japan_rec_model(dest_dir=None, progress_cb=None, cancel_event=None, timeout=45, require_det=False):
    """下载 PP-OCRv5 日文增强识别与检测模型到指定目录，返回 (rec_onnx_path, dict_path_or_None)"""
    target_dir = dest_dir or get_ocr_models_dir()
    os.makedirs(target_dir, exist_ok=True)

    onnx_path = os.path.join(target_dir, PPOCR_V5_REC_ONNX_NAME)
    dict_path = os.path.join(target_dir, PPOCR_V5_DICT_NAME)
    det_path = os.path.join(target_dir, PPOCR_V5_DET_ONNX_NAME)

    if not (os.path.isfile(onnx_path) and os.path.getsize(onnx_path) >= JAPAN_REC_MIN_BYTES):
        _download_with_mirrors(
            PPOCR_V5_REC_ONNX_URLS,
            onnx_path,
            min_bytes=JAPAN_REC_MIN_BYTES,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
            timeout=timeout,
        )

    final_dict_path = dict_path if (os.path.isfile(dict_path) and os.path.getsize(dict_path) > 0) else None
    if final_dict_path is None:
        try:
            _download_with_mirrors(
                PPOCR_V5_DICT_URLS,
                dict_path,
                min_bytes=100,
                progress_cb=None,
                cancel_event=cancel_event,
                timeout=timeout,
            )
            final_dict_path = dict_path
        except Exception as e:
            if cancel_event is not None and cancel_event.is_set():
                raise
            if not _onnx_has_character_meta(onnx_path):
                raise RuntimeError(f'日文词典下载失败且模型未内嵌字符集: {e}') from e

    if not (os.path.isfile(det_path) and os.path.getsize(det_path) >= JAPAN_REC_MIN_BYTES):
        try:
            _download_with_mirrors(
                PPOCR_V5_DET_ONNX_URLS,
                det_path,
                min_bytes=JAPAN_REC_MIN_BYTES,
                progress_cb=None,
                cancel_event=cancel_event,
                timeout=timeout,
            )
        except Exception as e:
            if cancel_event is not None and cancel_event.is_set():
                raise
            if require_det:
                raise RuntimeError(f'PP-OCRv5 检测模型下载失败: {e}') from e
            print(f'[OCR] PP-OCRv5 检测模型下载失败，将使用内置检测模型: {e}')

    invalidate_ocr_model_cache()
    return onnx_path, final_dict_path
