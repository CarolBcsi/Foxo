"""OCR 文本清洗、语言过滤、噪点拦截与相似度工具（纯逻辑无 UI / 线程状态）"""

import hashlib
import re
from difflib import SequenceMatcher

try:
    from rapidfuzz.distance import Indel as _rf_indel
    _HAS_RAPIDFUZZ = True
except ImportError:
    _rf_indel = None
    _HAS_RAPIDFUZZ = False

from foxo.config import config
from foxo.translation import is_target_language, lookup_glossary_fast

# 语言字符判定与 OCR 噪点清洗正则
_re_chinese = re.compile(r'[\u4E00-\u9FFF\u3400-\u4DBF]')
_re_english = re.compile(r'[a-zA-Z]')
_re_kana = re.compile(r'[\u3040-\u309F\u30A0-\u30FF\u31F0-\u31FF\uFF65-\uFF9F]')
_re_japanese_full = re.compile(
    r'[\u3040-\u309F\u30A0-\u30FF\u31F0-\u31FF\uFF65-\uFF9F\u4E00-\u9FFF\u3400-\u4DBF]'
)
_re_real_ja = re.compile(
    r'[\u3040-\u3096\u30A1-\u30FA\u31F0-\u31FF\uFF66-\uFF9D\u4E00-\u9FFF\u3400-\u4DBF]'
)
_re_lead_icon_punct = re.compile(
    r'^[・•·,，.。、:：*＊?？+＋=＝~～\-ー―々ゞ\)）]+\s*(?=[\u3040-\u30FF\u4E00-\u9FFF])'
)
_LEAD_GEOM_ICON_CHARS = frozenset('●○◆◇■□▲△▼▽★☆✦✧❖▶▷►▻▸◂◀◁◎〇')
_re_ja_counter = re.compile(
    r'^(?:セット|回|日|個|ヶ|ヵ|つ|種|体|枚|人|名|位|章|話|幕|節|層|階|段|級|等|星|連|'
    r'秒|分|時|週|月|年|倍|万|千|百|本|匹|頭|羽|冊|着|点|件|枠|番|号|式|型|列|行|戦|勝|敗|円|次|'
    r'撃|重|属|色|弾|発|割|歩|周|度|組|対|品|曲|通|目)'
)
_re_valid_num_unit = re.compile(
    r'^\s*[\+\-]?\d+(?:\.\d+)?\s*'
    r'(?:円|秒|分|時|日|週|月|年|回|個|つ|体|枚|人|名|位|章|話|階|層|段|級|等|星|連|倍|万|千|百|本|匹|冊|点|件|枠|番|号|戦|勝|敗|種|組|度|周|歩|撃|重|割)\s*$'
)
_re_zero_run = re.compile(r'(?<![\d.])0{3,}')
_re_iso_zero = re.compile(r'(?<!\d)0(?!\d)')
_re_noise_punct = re.compile(r'[\s・•·,，.。、!！?？:：;；/\\\-ー―~～=+*<>()（）\[\]"\'`′〃]')
_re_trail_90 = re.compile(r'(ます|です|ました|でした|ません|ください|できる|できます|てきます)[90]$')
_re_bad_zero_trans = re.compile(r'(?<![\d.])0{4,}')
_re_korean = re.compile(r'[\uAC00-\uD7AF\u1100-\u11FF]')
_TRAILING_SPACE_PUNCT = frozenset('、。，．！？!?,.;:：；」』）】〉》〕｝"\'’')
_LEADING_SPACE_PUNCT = frozenset('「『（【〈《〔｛"\'‘')
_MID_JOIN_PUNCT = frozenset('・•·ー―─〜～…+-＋－/／×xX=')
_re_kana_only = re.compile(r'^[\u3040-\u309F\u30A0-\u30FF\u31F0-\u31FF\uFF65-\uFF9Fー]+$')
_re_kata = re.compile(r'[\u30A0-\u30FF\u31F0-\u31FF\uFF65-\uFF9F]')
_re_kanji = re.compile(r'[\u4E00-\u9FFF\u3400-\u4DBF]')
_re_row_cont_start = re.compile(
    r'^(?:[\u3041-\u3096]|[。、，．！？!?,.;:：；\)）\]】%％]|[\(\（]\d|\([^()]{1,16}\)|（[^（）]{1,16}）|[+\-＋－]\s*\d)'
)
_RE_KEYCAP_NAME = re.compile(
    r'^(?:F(?:[1-9]|1[0-2])|ESC|TAB|ALT|CTRL|SHIFT|SPACE|ENTER|CAPS|DEL|INS|HOME|END|PGUP|PGDN|LMB|RMB|MMB)$',
    re.IGNORECASE,
)
_re_lead_digit_ja = re.compile(r'^[0-9][\u3040-\u30FF\u4E00-\u9FFF]')
_re_digits = re.compile(r'\d+')

_RE_URL_SCHEME = re.compile(r'^(https?|ftp|file)://', re.IGNORECASE)
_RE_URL_WWW = re.compile(r'^www\.', re.IGNORECASE)
_RE_DOMAIN_LIKE = re.compile(r'^[\w-]+(\.[\w-]+)+\w$')
_RE_PATH_EXT = re.compile(r'[\w]+\.[a-z]{2,4}$')
_RE_EMAIL_LIKE = re.compile(r'^[\w.+-]+@[\w-]+\.[\w.-]+$')
_RE_ONLY_SYMBOLS = re.compile(r'^[=\-#*<>{}()\[\]|/\\~`!@#$%^&+×÷±・•※★☆♪♫]{1,}$')
_RE_ONLY_NUM_SYM = re.compile(r'^[\d\.,\-\+:/%xX×\s\(\)\[\]]+$')
_RE_LV_NO_ID = re.compile(r'^(Lv\.?|LV\.?|No\.?|ID[:\s]?)\s*\d+$', re.IGNORECASE)
_RE_SNAKE_IDENT = re.compile(r'^[a-zA-Z][a-zA-Z0-9_]*$')
_RE_KV_LINE = re.compile(
    r'^[^:：。、，,.!！?？]{1,12}\s*[:：]\s*(?:[+\-]?\d[\d.,KMBkmb%％/]*|無|なし|あり|有|MAX|MIN)$'
)
_RE_STAT_DELTA_LINE = re.compile(
    r'^[^。、，,.!！?？]{2,16}[+\-＋－]\s*\d+(?:\.\d+)?[%％]?$'
)

_re_norm_punct = re.compile(
    r'[\s\u3000・•·,，.。、!！?？:：;；「」『』【】\[\]()（）~～\-ー―'
    r'◆◇♦♢●○■□▲△▼▽★☆✦✧❖▶▷►▻▸◂◀◁]+'
)
_RE_FOOTER_COPYRIGHT = re.compile(
    r'(?:all\s*rights\s*reserved|co\.,?\s*ltd\.?|copyright|trademark|\binc\.)',
    re.IGNORECASE,
)
_CHINESE_PHRASES = (
    '我的', '你的', '他的', '她的', '是的', '好的', '可以', '不要', '没有',
    '正在', '已经', '完成', '打开', '关闭', '全部', '默认', '自定义', '开始游戏', '返回主菜单',
)
_CHINESE_PARTICLES = set('了吗呢吧啊呀么')


def _text_sim_ratio(a: str, b: str, cutoff: float = 0.0, use_rapidfuzz=None) -> float:
    use_rf = _HAS_RAPIDFUZZ if use_rapidfuzz is None else bool(use_rapidfuzz)
    if use_rf and _rf_indel is not None:
        return float(_rf_indel.normalized_similarity(a, b, score_cutoff=cutoff))
    return SequenceMatcher(None, a, b).ratio()


def _text_sim_and_matched(a: str, b: str, use_rapidfuzz=None):
    use_rf = _HAS_RAPIDFUZZ if use_rapidfuzz is None else bool(use_rapidfuzz)
    if use_rf and _rf_indel is not None:
        total_len = len(a) + len(b)
        if total_len == 0:
            return 1.0, 0
        dist = int(_rf_indel.distance(a, b))
        matched = max(0, (total_len - dist) // 2)
        return (2.0 * matched) / float(total_len), matched
    sm = SequenceMatcher(None, a, b)
    return sm.ratio(), sum(blk.size for blk in sm.get_matching_blocks())


def _count_lang_chars(text, lang):
    if lang == 'zh-CN':
        return len(_re_chinese.findall(text))
    if lang == 'en':
        return len(_re_english.findall(text))
    if lang == 'ja':
        # 日文包含假名与汉字，不能把纯汉字日文（如 攻撃力/装備編成）漏掉
        return len(_re_japanese_full.findall(text))
    if lang == 'ko':
        return len(_re_korean.findall(text))
    return len(text)


def _is_url_or_meaningless(text):
    """判断是否为 URL、路径、代码片段、纯数字等无需翻译的内容"""
    if not text:
        return True
    t = text.strip()
    if not t:
        return True
    if _RE_URL_SCHEME.match(t):
        return True
    if _RE_URL_WWW.match(t):
        return True
    if '.' in t and _RE_DOMAIN_LIKE.match(t):
        return True
    if ('/' in t or '\\' in t) and _RE_PATH_EXT.search(t):
        return True
    if '@' in t and _RE_EMAIL_LIKE.match(t):
        return True
    if _RE_ONLY_SYMBOLS.match(t):
        return True
    # 纯数字 + 常见数值符号（如 12:30, 1,200/3,000, +15%, Lv.50, x99）
    if _RE_ONLY_NUM_SYM.match(t):
        return True
    if _RE_LV_NO_ID.match(t):
        return True
    if len(t) == 1 and not (t.isalpha() or '\u3040' <= t <= '\u9fff'):
        return True
    if '_' in t and len(t) > 3 and _RE_SNAKE_IDENT.match(t):
        return True
    return False


def _normalize_ocr_text(text):
    """归一化 OCR 文本，屏蔽空白与易抖动标点"""
    if not text:
        return ''
    return _re_norm_punct.sub('', text.strip()).lower()


def _extract_digits(text):
    """提取归一化文本中的阿拉伯数字序列，防止数值变动被模糊锚定误吞"""
    return ''.join(_re_digits.findall(text or ''))


def _is_copyright_or_english_footer(text):
    """过滤版权声明及以英文为主的底部标识，避免 OCR 将 © 等符号误认成汉字后触发翻译"""
    if not text:
        return False
    if _RE_FOOTER_COPYRIGHT.search(text):
        return True
    if any(ch in text for ch in '©®™') and not _re_kana.search(text) and len(_re_english.findall(text)) >= 4:
        return True
    return False


def _is_simplified_chinese_text(text):
    """判定纯汉字文本是否属于简体中文（仅用于不含假名的候选文本）"""
    if not text:
        return False
    for ch in text:
        if '\u4e00' <= ch <= '\u9fff':
            try:
                ch.encode('cp932')
            except UnicodeEncodeError:
                return True
        if ch in _CHINESE_PARTICLES:
            return True
    for phrase in _CHINESE_PHRASES:
        if phrase in text:
            return True
    return False


def _is_redundant_identical_translation(orig_text, translated, src_lang, dest_lang):
    """判定译文是否与原文等价（如同形汉字 最高->最高），这类词条无需覆盖多余遮罩"""
    if not orig_text or not translated or src_lang == dest_lang:
        return False
    if _re_kana.search(str(translated)):
        return False
    n_orig = _normalize_ocr_text(orig_text)
    n_trans = _normalize_ocr_text(translated)
    return bool(n_orig) and n_orig == n_trans


def _strip_leading_geom_icon(text):
    """剥离行首单侧几何装饰符（如 ● / ◆），保留首尾对称标题装饰（如 ◆農園本部◆）"""
    s = str(text or '').strip()
    if len(s) >= 2 and s[0] in _LEAD_GEOM_ICON_CHARS and s[-1] != s[0]:
        after_geom = s[1:].lstrip()
        if after_geom and _re_japanese_full.match(after_geom[0]):
            return after_geom
    return s


def _clean_ocr_text(text, src_lang='ja', strip_leading_geom=True):
    """清洗 OCR 行首图标误识数字/标点及敬体句末误识 9/0，保留合法量词与词库精确词条"""
    if not text:
        return ''
    s = str(text).strip()
    if not s:
        return ''
    if lookup_glossary_fast(s, allow_leading_strip=False) is not None:
        return s
    if src_lang in ('ja', 'auto'):
        if len(s) >= 2 and s[0] in ('"', "'") and s[0] not in s[1:]:
            after_quote = s[1:].lstrip()
            if after_quote and _re_japanese_full.match(after_quote[0]):
                s = after_quote
        if strip_leading_geom:
            s = _strip_leading_geom_icon(s)
        s = _re_lead_icon_punct.sub('', s).strip()
        if _re_lead_digit_ja.match(s):
            rest = s[1:]
            if not _re_ja_counter.match(rest) and len(_re_real_ja.findall(rest)) >= 2:
                s = rest
        s = _re_trail_90.sub(r'\1。', s)
    return s


def _is_ocr_noise_garbage(text):
    """拦截 WinRT OCR 对 HUD/点阵/边框图标产生的 0000000、长 UID 与单字夹杂噪点"""
    if not text:
        return True
    s = str(text).strip()
    if not s:
        return True
    rja = len(_re_real_ja.findall(s))
    if rja == 0:
        return True
    if _re_zero_run.search(s) or len(_re_iso_zero.findall(s)) >= 3:
        return True
    dig = sum(ch.isdigit() for ch in s)
    if dig >= 8 and rja <= 3:
        return True
    npct = len(_re_noise_punct.findall(s))
    if rja == 1 and (dig >= 1 or npct >= 1) and not _re_valid_num_unit.match(s):
        return True
    if len(s) >= 6 and rja <= 3 and (dig + npct) / float(len(s)) >= 0.60:
        return True
    return False


def _should_translate(text, src_lang, dest_lang):
    """判断一段 OCR 文本是否需要翻译

    关键约束：
      当日文 (ja) 翻译为中文 (zh-CN) 时，保留日文纯汉字（如「攻撃力」「装備編成」），
      同时过滤纯英文标题/版权声明以及明显属于简体中文的界面提示文本。
    """
    if not text or not text.strip():
        return False

    stripped = text.strip()
    total = len(stripped)

    if config.get('filter_url_meaningless', True) and _is_url_or_meaningless(stripped):
        return False

    # 日文/中文/韩文单字在游戏 UI 中有时也是独立标签，默认仍要求 >= 2 字符减少误识，
    # 但命中术语词典时允许单字直接翻译
    if total < 2:
        return lookup_glossary_fast(stripped) is not None

    if src_lang == 'auto':
        # 自动模式：包含假名/韩文/英文则翻译；纯汉字时仅当目标非中文才翻译
        if _re_kana.search(stripped) or _re_korean.search(stripped):
            return True
        dest_count = _count_lang_chars(stripped, dest_lang)
        if dest_count > 0 and dest_count >= max(1, total * 0.3):
            return False
        return True

    # 特判：日文 → 中文（仅翻日文，跳过纯英文/版权脚标、OCR 噪点数字与简体中文）
    if src_lang == 'ja' and dest_lang == 'zh-CN':
        if _is_copyright_or_english_footer(stripped):
            return False
        if lookup_glossary_fast(stripped) is not None:
            return True
        if _is_ocr_noise_garbage(stripped):
            return False
        kana_count = len(_re_kana.findall(stripped))
        kanji_count = len(_re_chinese.findall(stripped))
        ja_count = kana_count + kanji_count
        en_count = len(_re_english.findall(stripped))
        if ja_count == 0:
            return False
        if kana_count == 0 and en_count >= 4 and en_count >= kanji_count * 2:
            return False
        if kana_count == 0 and _is_simplified_chinese_text(stripped):
            return False
        return True

    src_count = _count_lang_chars(stripped, src_lang)
    dest_count = _count_lang_chars(stripped, dest_lang)

    if dest_count > 0 and dest_count >= max(1, src_count):
        return False

    if src_count == 0 and dest_count == 0:
        return False

    if total > 0:
        src_ratio = src_count / total
        if src_ratio < 0.2 and src_count < 2:
            return False

    return is_target_language(text, src_lang)


def _texts_hash(texts_with_boxes):
    """基于文本内容与大致位置计算哈希，位置或内容任意变化都会触发局部更新"""
    sig_parts = []
    for box, text in texts_with_boxes:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        # 按 8px 网格量化位置：既滤掉 1-2px OCR 抖动，又能及时捕捉列表小幅滚动
        qx = int(min(xs) // 8)
        qy = int(min(ys) // 8)
        sig_parts.append(f'{qx},{qy}:{text.strip()}')
    sig_parts.sort()
    return hashlib.md5('|'.join(sig_parts).encode('utf-8')).hexdigest()


def _is_untranslated_echo(orig_text, translated, src_lang, dest_lang):
    """判断译文是否为空、包含异常连续零串噪点，或直接原样回显了含假名的源日文，避免把噪点/日文再贴回画面"""
    if not translated or not str(translated).strip():
        return True
    trans_s = str(translated).strip()
    if _re_bad_zero_trans.search(trans_s):
        return True
    if src_lang != dest_lang and trans_s == str(orig_text).strip():
        if _re_kana.search(trans_s):
            return True
    return False
