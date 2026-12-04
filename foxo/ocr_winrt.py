"""Windows 原生 WinRT OCR 后端（Windows.Media.Ocr）

优势：
  1. 零额外模型下载，原生支持日文 / 英文 / 中文 / 韩文等系统已安装的语言包
  2. 速度极快（通常 20~80ms），不与 3D 游戏争抢显存
  3. 自动智能拼接日文/中日韩词元，去除 WinRT 默认在每个汉字/假名之间插入的多余空格
"""

import asyncio
import re
import threading
from concurrent.futures import ThreadPoolExecutor
import numpy as np

_WINRT_AVAILABLE = False
_OcrEngine = None
_Language = None
_SoftwareBitmap = None
_BitmapPixelFormat = None
_BitmapAlphaMode = None
_DataWriter = None

try:
    from winrt.windows.media.ocr import OcrEngine as _OcrEngine
    from winrt.windows.globalization import Language as _Language
    from winrt.windows.graphics.imaging import (
        SoftwareBitmap as _SoftwareBitmap,
        BitmapPixelFormat as _BitmapPixelFormat,
        BitmapAlphaMode as _BitmapAlphaMode,
    )
    from winrt.windows.storage.streams import DataWriter as _DataWriter
    _WINRT_AVAILABLE = True
except Exception:
    _WINRT_AVAILABLE = False

_engine_cache = {}
_avail_langs_cache = None
_engine_lock = threading.Lock()
_winrt_executor = None
_winrt_loop = None
_re_cjk = re.compile(
    r'[\u3000-\u303F\u3040-\u309F\u30A0-\u30FF\u31F0-\u31FF'
    r'\u3400-\u4DBF\u4E00-\u9FFF\uAC00-\uD7AF\uFF00-\uFFEF]'
)
_re_real_ja = re.compile(
    r'[\u3040-\u3096\u30A1-\u30FA\u31F0-\u31FF\uFF66-\uFF9D\u4E00-\u9FFF\u3400-\u4DBF]'
)
_re_lead_icon_word = re.compile(
    r'^(?:[0-9]|[・•·,，.。、?？+＋=＝~～\-ー―々ゞ\)）]+)$'
)
_re_ja_counter_start = re.compile(
    r'^(?:セット|回|日|個|ヶ|ヵ|つ|種|体|枚|人|名|位|章|話|幕|節|層|階|段|級|等|星|連|'
    r'秒|分|時|週|月|年|倍|万|千|百|本|匹|頭|羽|冊|着|点|件|枠|番|号|式|型|列|行|戦|勝|敗|円|次|'
    r'撃|重|属|色|弾|発|割|歩|周|度|組|対|品|曲|通|目)'
)
_re_ja_lead = re.compile(r'^[\u3040-\u30FF\u4E00-\u9FFF]')


def is_available():
    """检查 WinRT OCR Python 绑定是否可用"""
    return _WINRT_AVAILABLE


def clear_language_cache():
    """清除已缓存的 WinRT 可用语言列表（测试或系统语言包热更新时调用）"""
    global _avail_langs_cache
    with _engine_lock:
        _avail_langs_cache = None


def get_available_languages():
    """返回系统已安装的 Windows OCR 语言标签列表，如 ['en-US', 'ja', 'zh-Hans-CN']"""
    global _avail_langs_cache
    if not _WINRT_AVAILABLE:
        return []
    with _engine_lock:
        if _avail_langs_cache is not None:
            return list(_avail_langs_cache)
    try:
        langs = _OcrEngine.available_recognizer_languages
        tags = [str(lang.language_tag) for lang in langs]
        with _engine_lock:
            _avail_langs_cache = list(tags)
        return tags
    except Exception:
        return []


def resolve_language_tag(lang_code):
    """将 Foxo 语言代码（如 'ja', 'en', 'zh-CN', 'auto'）匹配到系统已安装的语言标签"""
    avail = get_available_languages()
    if not avail:
        return None
    if not lang_code or lang_code == 'auto':
        # 自动模式：优先日文，其次英文，最后第一个可用语言
        for pref in ('ja', 'en'):
            tag = resolve_language_tag(pref)
            if tag:
                return tag
        return avail[0]

    code = lang_code.lower()
    # 精确匹配
    for tag in avail:
        if tag.lower() == code:
            return tag
    # 前缀匹配（如 'ja' -> 'ja-JP', 'en' -> 'en-US', 'zh-cn' -> 'zh-Hans-CN'）
    prefix = code.split('-')[0]
    for tag in avail:
        if tag.lower().startswith(prefix):
            return tag
    return None


def has_language(lang_code):
    return resolve_language_tag(lang_code) is not None


def _get_engine(lang_code):
    if not _WINRT_AVAILABLE:
        return None
    tag = resolve_language_tag(lang_code)
    if not tag:
        return None
    with _engine_lock:
        if tag not in _engine_cache:
            try:
                lang_obj = _Language(tag)
                engine = _OcrEngine.try_create_from_language(lang_obj)
                _engine_cache[tag] = engine
            except Exception as e:
                print(f'[WinRT OCR] 初始化语言 {tag} 失败: {e}')
                _engine_cache[tag] = None
        return _engine_cache[tag]


def _join_ocr_words(words):
    """智能拼接 WinRT OCR 词元：CJK 字符与紧邻数值/小数点/百分号不插空格，英文单词间保留空格"""
    parts = []
    prev_rect = None
    for w in words:
        t = (w.text or '').strip()
        if not t:
            continue
        cur_rect = getattr(w, 'bounding_rect', None)
        if not parts:
            parts.append(t)
            prev_rect = cur_rect
            continue
        prev = parts[-1]
        p_ch = prev[-1]
        c_ch = t[0]
        join_tight = False
        if _re_cjk.search(p_ch) or _re_cjk.search(c_ch):
            join_tight = True
        elif (p_ch.isdigit() and c_ch in '%％.') or (p_ch == '.' and c_ch.isdigit()):
            join_tight = True
        elif p_ch.isdigit() and c_ch.isdigit() and prev_rect is not None and cur_rect is not None:
            gap_x = float(cur_rect.x) - float(prev_rect.x + prev_rect.width)
            h_min = min(float(prev_rect.height or 0.0), float(cur_rect.height or 0.0))
            if gap_x <= max(3.0, h_min * 0.45):
                join_tight = True
        parts.append(t if join_tight else (' ' + t))
        prev_rect = cur_rect
    return ''.join(parts)


def _trim_leading_icon_words(words):
    """剥离行首与日文正文几何分离或尺寸异常的 UI 图标误识词元，同时保留合法量词与编号"""
    if not words or len(words) < 2:
        return words
    cur = list(words)
    while len(cur) >= 2:
        w0_text = (getattr(cur[0], 'text', '') or '').strip()
        if not w0_text or not _re_lead_icon_word.match(w0_text):
            break
        rest_text = _join_ocr_words(cur[1:])
        if not rest_text or not _re_ja_lead.match(rest_text):
            break
        if _re_ja_counter_start.match(rest_text):
            break
        if len(_re_real_ja.findall(rest_text)) < 2:
            break

        r0 = getattr(cur[0], 'bounding_rect', None)
        r1 = getattr(cur[1], 'bounding_rect', None)
        strip = (w0_text == '0') or (not w0_text.isdigit())
        if not strip and r0 is not None and r1 is not None:
            text_hs = [
                float(getattr(w.bounding_rect, 'height', 0.0) or 0.0)
                for w in cur[1:]
                if getattr(w, 'bounding_rect', None) is not None
            ]
            text_h = (sum(text_hs) / len(text_hs)) if text_hs else float(r1.height)
            w0_h = float(r0.height)
            gap_x = float(r1.x) - float(r0.x + r0.width)
            if gap_x > max(3.0, text_h * 0.25):
                strip = True
            elif text_h > 0 and (w0_h > text_h * 1.18 or w0_h < text_h * 0.72):
                strip = True
        if not strip:
            break
        cur = cur[1:]
    return cur


async def _recognize_async(engine, rgba_buf, width, height):
    writer = _DataWriter()
    try:
        writer.write_bytes(rgba_buf)
    except TypeError:
        writer.write_bytes(bytes(rgba_buf))
    ibuffer = writer.detach_buffer()
    bitmap = _SoftwareBitmap.create_copy_from_buffer(
        ibuffer,
        _BitmapPixelFormat.RGBA8,
        width,
        height,
        _BitmapAlphaMode.PREMULTIPLIED,
    )
    ocr_result = await engine.recognize_async(bitmap)
    results = []
    for line in ocr_result.lines:
        words = list(line.words)
        if not words:
            text = (line.text or '').strip()
            if text:
                results.append(([[0, 0], [width, 0], [width, height], [0, height]], text, 0.95))
            continue

        words = _trim_leading_icon_words(words)
        text = _join_ocr_words(words)
        if not text:
            continue

        x1 = min(w.bounding_rect.x for w in words)
        y1 = min(w.bounding_rect.y for w in words)
        x2 = max(w.bounding_rect.x + w.bounding_rect.width for w in words)
        y2 = max(w.bounding_rect.y + w.bounding_rect.height for w in words)
        box = [[float(x1), float(y1)], [float(x2), float(y1)],
               [float(x2), float(y2)], [float(x1), float(y2)]]
        results.append((box, text, 0.95))
    return results


def _get_winrt_executor():
    """延迟创建单线程执行器，确保所有 WinRT OcrEngine COM 调用始终在同一 OS 线程执行"""
    global _winrt_executor
    with _engine_lock:
        if _winrt_executor is None:
            _winrt_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='winrt-ocr')
        return _winrt_executor


def _get_winrt_loop():
    """在专用 WinRT OCR 线程上复用常驻事件循环，避免每次识别重复创建/销毁 EventLoop"""
    global _winrt_loop
    if _winrt_loop is None or _winrt_loop.is_closed():
        _winrt_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_winrt_loop)
    return _winrt_loop


def _recognize_on_dedicated_thread(rgba_buf, width, height, lang):
    global _winrt_loop
    engine = _get_engine(lang)
    if engine is None:
        return None
    loop = _get_winrt_loop()
    try:
        return loop.run_until_complete(_recognize_async(engine, rgba_buf, width, height))
    except RuntimeError:
        try:
            loop.close()
        except Exception:
            pass
        _winrt_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_winrt_loop)
        return _winrt_loop.run_until_complete(_recognize_async(engine, rgba_buf, width, height))


def recognize(img_rgb, lang='ja'):
    """使用 Windows 原生 OCR 识别 RGB numpy 图像

    Returns:
        list of (box, text, conf) — 与 RapidOCR 输出格式完全兼容；
        若当前语言不可用返回 None（调用方可自动回退 RapidOCR）。
    """
    if not _WINRT_AVAILABLE or img_rgb is None or img_rgb.size == 0:
        return None
    if not has_language(lang):
        return None

    h, w = img_rgb.shape[:2]
    if h < 4 or w < 4:
        return []

    # 转为 RGBA8（优先 OpenCV SIMD 一次转换，避免逐次拼接与 .tobytes() 额外全帧拷贝）
    rgba = None
    if img_rgb.dtype == np.uint8 and (img_rgb.ndim == 2 or img_rgb.shape[2] == 3):
        try:
            import cv2
            if img_rgb.ndim == 2:
                rgba = cv2.cvtColor(img_rgb, cv2.COLOR_GRAY2RGBA)
            else:
                rgba = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2RGBA)
        except Exception:
            rgba = None
    if rgba is None:
        if img_rgb.ndim == 2:
            rgba = np.stack([img_rgb, img_rgb, img_rgb, np.full((h, w), 255, dtype=np.uint8)], axis=-1)
        elif img_rgb.shape[2] == 3:
            alpha = np.full((h, w, 1), 255, dtype=np.uint8)
            rgba = np.concatenate([img_rgb, alpha], axis=-1)
        else:
            rgba = img_rgb[:, :, :4]

    rgba_contig = np.ascontiguousarray(rgba, dtype=np.uint8)
    rgba_buf = memoryview(rgba_contig).cast('B')

    try:
        executor = _get_winrt_executor()
        fut = executor.submit(_recognize_on_dedicated_thread, rgba_buf, w, h, lang)
        return fut.result(timeout=15)
    except Exception as e:
        print(f'[WinRT OCR] 识别异常: {e}')
        return None
