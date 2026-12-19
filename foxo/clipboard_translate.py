"""剪贴板中译日口语翻译与会话内短暂回显直替引擎

职责：
  1. 独立于屏幕 OCR 日译中管线：固定静态中译日口语 System Prompt + 2 档语气（礼貌 / 口语），
     不写入屏幕翻译 SQLite 持久化缓存。
  2. 基于当前激活游戏词库包与通用词典构建反向术语表（中 -> 日），优先保留专有名词并最长匹配召回。
  3. 兼容百炼 qwen-mt-* 专用机翻模型，自动借用同 Key 的 qwen-flash 执行口语翻译。
  4. 维护纯内存会话级短暂回显直替表：玩家发送翻译后的日语进入游戏聊天框后，
     屏幕自动翻译遇到该句（含昵称冒号前缀或轻度 OCR 抖动）时 0ms 直接替换回原中文，
     软件关闭后自动清空。
"""

import re
import threading
import time
from collections import OrderedDict
from urllib.parse import urlparse

from foxo.config import config, game_dict
from foxo.game_pack import (
    _RE_HAS_KANA,
    _RE_PLACEHOLDER,
    _sim_ratio,
    _strip_kana_diacritics,
    extract_number_template,
    is_entry_enabled,
    normalize_for_match,
    pack_manager,
)
from foxo.i18n import tr
from foxo.translation import (
    _apply_ai_speed_options,
    _extract_http_error,
    _register_active_response,
    _session,
    _unregister_active_response,
)

CLIPBOARD_TONES = ('polite', 'casual')
CLIPBOARD_MAX_CHARS = 500
CLIPBOARD_ECHO_MAX_ITEMS = 64
CLIPBOARD_ECHO_TTL_SEC = 1800.0

_BAILIAN_HOST_KEYWORDS = (
    'dashscope.aliyuncs.com',
    'dashscope-intl.aliyuncs.com',
    'dashscope-us.aliyuncs.com',
)

_RE_KANA_CHAR = re.compile(r'[\u3040-\u309F\u30A0-\u30FF\uFF66-\uFF9F]')
_RE_CJK_CHAR = re.compile(r'[\u4E00-\u9FFF\u3400-\u4DBF]')
_RE_PURE_NUM_OR_PUNCT = re.compile(r'^[\d\s.,:%+\-/()（）\[\]{}!?！？~～・•·\-ー―_+=*#@$%^&\\|;:\'"<>`]+$')
_RE_CHAT_PREFIX = re.compile(r'^(.{1,32}[:：]\s*)(.+)$', re.DOTALL)

_THINKING_PAYLOAD_KEYS = ('enable_thinking', 'thinking', 'reasoning', 'reasoning_effort')
_WRAPPER_QUOTE_PAIRS = (
    ('"', '"'),
    ("'", "'"),
    ('「', '」'),
    ('『', '』'),
    ('“', '”'),
)

# ============================================================
# 会话内短暂回显直替表（纯内存，进程退出自动清空）
# ============================================================

_echo_lock = threading.Lock()
_echo_store = OrderedDict()  # (src_lang, dest_lang, norm_key) -> dict
_last_written_text = ''
_last_written_ts = 0.0


def _prune_echo_locked(now_ts: float):
    expired = [
        k for k, entry in _echo_store.items()
        if (now_ts - entry['ts']) > CLIPBOARD_ECHO_TTL_SEC
    ]
    for k in expired:
        _echo_store.pop(k, None)


def record_clipboard_echo(
    translated_text: str,
    original_text: str,
    src_lang: str = 'ja',
    dest_lang: str = 'zh-CN',
    now: float = None,
):
    """记录本次剪贴板翻译结果供同会话屏幕回显 0ms 直替回原中文"""
    global _last_written_text, _last_written_ts
    trans_s = str(translated_text or '').strip()
    orig_s = str(original_text or '').strip()
    if not trans_s or not orig_s:
        return
    now_ts = time.monotonic() if now is None else float(now)
    norm_t = normalize_for_match(trans_s)
    kana_base = _strip_kana_diacritics(norm_t) if (len(norm_t) >= 4 and _RE_HAS_KANA.search(norm_t)) else ''
    key = (str(src_lang or 'ja'), str(dest_lang or 'zh-CN'), norm_t or trans_s)
    record = {
        'raw': trans_s,
        'norm': norm_t,
        'kana_base': kana_base,
        'original': orig_s,
        'src_lang': str(src_lang or 'ja'),
        'dest_lang': str(dest_lang or 'zh-CN'),
        'ts': now_ts,
    }
    with _echo_lock:
        _prune_echo_locked(now_ts)
        _echo_store[key] = record
        _echo_store.move_to_end(key)
        while len(_echo_store) > CLIPBOARD_ECHO_MAX_ITEMS:
            _echo_store.popitem(last=False)
        _last_written_text = trans_s
        _last_written_ts = now_ts


def is_recent_clipboard_output(text: str) -> bool:
    """判断剪贴板文本是否与上次刚写回的译文相同，防止连按热键重复翻译"""
    s = str(text or '').strip()
    if not s:
        return False
    with _echo_lock:
        return bool(_last_written_text) and s == _last_written_text


def clear_clipboard_echo():
    """清空会话内短暂回显直替表与上次写回记录"""
    global _last_written_text, _last_written_ts
    with _echo_lock:
        _echo_store.clear()
        _last_written_text = ''
        _last_written_ts = 0.0


def _match_echo_body_locked(text: str, src_lang: str, dest_lang: str):
    s = str(text or '').strip()
    if not s or not _echo_store:
        return None
    norm_s = normalize_for_match(s)
    has_kana = bool(norm_s and _RE_HAS_KANA.search(norm_s))
    kana_s = _strip_kana_diacritics(norm_s) if (len(norm_s) >= 4 and has_kana) else ''

    # 1. 原文 strip 精确匹配（优先最新记录）
    for entry in reversed(_echo_store.values()):
        if entry['src_lang'] != src_lang or entry['dest_lang'] != dest_lang:
            continue
        if entry['raw'] == s:
            return entry['original']

    # 2. 归一化精确匹配（抗标点、全半角、空格抖动）
    if norm_s:
        direct = _echo_store.get((src_lang, dest_lang, norm_s))
        if direct is not None:
            return direct['original']

    # 3. 假名去浊音精确匹配（抗小字体 OCR 浊点丢失）
    if kana_s:
        for entry in reversed(_echo_store.values()):
            if entry['src_lang'] != src_lang or entry['dest_lang'] != dest_lang:
                continue
            if entry['kana_base'] and entry['kana_base'] == kana_s:
                return entry['original']

    # 4. 长句高阈值模糊匹配（抗聊天框 OCR 偶发 1~2 字偏差）
    if len(norm_s) >= 8:
        best_score = 0.0
        best_orig = None
        for entry in reversed(_echo_store.values()):
            if entry['src_lang'] != src_lang or entry['dest_lang'] != dest_lang:
                continue
            cand_norm = entry['norm']
            if len(cand_norm) < 8:
                continue
            max_len = max(len(norm_s), len(cand_norm))
            if abs(len(norm_s) - len(cand_norm)) > max_len * 0.25:
                continue
            score = _sim_ratio(norm_s, cand_norm, cutoff=0.88)
            if score >= 0.88 and score > best_score:
                best_score = score
                best_orig = entry['original']
        if best_orig is not None:
            return best_orig

    return None


def lookup_clipboard_echo(
    text: str,
    src_lang: str = 'ja',
    dest_lang: str = 'zh-CN',
    now: float = None,
):
    """查询会话内短暂回显直替表；支持聊天昵称/频道冒号前缀保留"""
    s = str(text or '').strip()
    if not s:
        return None
    now_ts = time.monotonic() if now is None else float(now)
    src_s = str(src_lang or 'ja')
    dest_s = str(dest_lang or 'zh-CN')
    with _echo_lock:
        if not _echo_store:
            return None
        _prune_echo_locked(now_ts)
        if not _echo_store:
            return None
        hit = _match_echo_body_locked(s, src_s, dest_s)
        if hit is not None:
            return hit
        m = _RE_CHAT_PREFIX.match(s)
        if m:
            prefix = m.group(1)
            body = m.group(2).strip()
            if body:
                body_hit = _match_echo_body_locked(body, src_s, dest_s)
                if body_hit is not None:
                    return f'{prefix}{body_hit}'
    return None


# ============================================================
# 输入合法性与语言防呆
# ============================================================


def _has_simplified_non_cp932_hanzi(text: str) -> bool:
    for ch in text:
        if '\u4E00' <= ch <= '\u9FFF':
            try:
                ch.encode('cp932')
            except UnicodeEncodeError:
                return True
    return False


def _looks_like_japanese(text: str) -> bool:
    """判断文本是否已是日文（含足够假名且不含纯简体中文特征字）"""
    if not text:
        return False
    kana_cnt = len(_RE_KANA_CHAR.findall(text))
    if kana_cnt < 2:
        return False
    if _has_simplified_non_cp932_hanzi(text):
        return False
    cjk_cnt = len(_RE_CJK_CHAR.findall(text))
    total = kana_cnt + cjk_cnt
    if total <= 0:
        return False
    return (kana_cnt / total) >= 0.25


def validate_clipboard_input(text: str):
    """校验剪贴板文本是否适合执行中译日翻译，返回 (ok, cleaned_text, reason_code)"""
    if not isinstance(text, str):
        return False, '', 'empty'
    cleaned = text.strip()
    if not cleaned:
        return False, '', 'empty'
    if len(cleaned) > CLIPBOARD_MAX_CHARS:
        return False, '', 'too_long'
    if is_recent_clipboard_output(cleaned):
        return False, '', 'already_translated'
    if _looks_like_japanese(cleaned):
        return False, '', 'already_japanese'
    return True, cleaned, ''


# ============================================================
# 反向词库索引与句内召回（中 -> 日）
# ============================================================


def _is_valid_reverse_pair(zh_key: str, ja_val: str) -> bool:
    if not zh_key or not ja_val:
        return False
    if zh_key == ja_val:
        return False
    if _RE_PURE_NUM_OR_PUNCT.match(zh_key):
        return False
    return True


def build_reverse_glossary(pack=None, global_dict=None) -> dict:
    """构建中文 -> 日文反向词库，优先级：游戏包 terms > 游戏包短名称 entries > 通用词典"""
    if pack is None:
        try:
            pack = pack_manager.get_active_pack()
        except Exception:
            pack = None
    g_dict = game_dict if global_dict is None else global_dict

    rev = {}

    # 1. 游戏包核心专有名词 terms（最高优先级）
    if pack is not None and isinstance(getattr(pack, 'terms', None), dict):
        for ja_raw, zh_raw in pack.terms.items():
            ja_s = str(ja_raw or '').strip()
            zh_s = str(zh_raw or '').strip()
            if _is_valid_reverse_pair(zh_s, ja_s) and zh_s not in rev:
                rev[zh_s] = ja_s

    # 2. 游戏包启用的短名称 entries（排除带 {0} 数值模板与长句描述）
    if pack is not None and isinstance(getattr(pack, 'entries', None), list):
        for item in pack.entries:
            if not isinstance(item, dict) or not is_entry_enabled(item):
                continue
            ja_s = str(item.get('src') or '').strip()
            zh_s = str(item.get('dst') or '').strip()
            if not _is_valid_reverse_pair(zh_s, ja_s):
                continue
            if len(zh_s) > 16 or len(ja_s) > 24:
                continue
            if '。' in zh_s or '。' in ja_s or '\n' in zh_s or '\n' in ja_s:
                continue
            if _RE_PLACEHOLDER.search(ja_s) or _RE_PLACEHOLDER.search(zh_s):
                continue
            tpl_ja, nums_ja = extract_number_template(ja_s)
            tpl_zh, nums_zh = extract_number_template(zh_s)
            if nums_ja or nums_zh or _RE_PLACEHOLDER.search(tpl_ja) or _RE_PLACEHOLDER.search(tpl_zh):
                continue
            if zh_s not in rev:
                rev[zh_s] = ja_s

    # 3. 通用词典 game_dict（兜底优先级）
    if isinstance(g_dict, dict):
        for ja_raw, zh_raw in sorted(g_dict.items(), key=lambda kv: str(kv[0])):
            ja_s = str(ja_raw or '').strip()
            zh_s = str(zh_raw or '').strip()
            if _is_valid_reverse_pair(zh_s, ja_s) and zh_s not in rev:
                rev[zh_s] = ja_s

    return rev


def lookup_reverse_glossary_exact(text: str, reverse_glossary=None):
    """仅当整段文本精确等于词库中文专有名词（长度 >= 2 或 ASCII）时 0ms 直替"""
    s = str(text or '').strip()
    if not s:
        return None
    rev = build_reverse_glossary() if reverse_glossary is None else reverse_glossary
    if not rev:
        return None
    if s in rev:
        if len(s) >= 2 or s.isascii():
            return rev[s]
        return None
    if s.isascii():
        low = s.lower()
        for k, v in rev.items():
            if k.isascii() and k.lower() == low:
                return v
    return None


def get_relevant_reverse_glossary(text: str, reverse_glossary=None, max_items: int = 30):
    """从中文输入句中按最长优先无重叠召回命中的词库术语（中 => 日），按中文键排序输出"""
    s = str(text or '').strip()
    if not s:
        return []
    rev = build_reverse_glossary() if reverse_glossary is None else reverse_glossary
    if not rev:
        return []

    non_ascii_keys = []
    ascii_map = {}
    for k, v in rev.items():
        if not k or not v:
            continue
        ks = str(k)
        if ks.isascii():
            kl = ks.lower()
            if kl and kl not in ascii_map:
                ascii_map[kl] = (ks, str(v))
        elif len(ks) >= 2:
            non_ascii_keys.append((ks, str(v)))

    occupied = [False] * len(s)
    matched = {}

    # 非 ASCII 中文键按长度降序扫描，先命中长专有名词并占位，避免短子串重复截胡
    non_ascii_keys.sort(key=lambda kv: (-len(kv[0]), kv[0]))
    for zh_k, ja_v in non_ascii_keys:
        start = 0
        k_len = len(zh_k)
        found_unoccupied = False
        while True:
            idx = s.find(zh_k, start)
            if idx == -1:
                break
            if not any(occupied[idx:idx + k_len]):
                for pos in range(idx, idx + k_len):
                    occupied[pos] = True
                found_unoccupied = True
            start = idx + 1
        if found_unoccupied and zh_k not in matched:
            matched[zh_k] = ja_v

    # ASCII 术语按最长优先词边界匹配
    if ascii_map:
        s_low = s.lower()
        ascii_keys = sorted(ascii_map.keys(), key=lambda x: (-len(x), x))
        pattern = r'(?<![a-z0-9_])(?:' + '|'.join(re.escape(k) for k in ascii_keys) + r')(?![a-z0-9_])'
        for m in re.finditer(pattern, s_low):
            span_l, span_r = m.span()
            if any(occupied[span_l:span_r]):
                continue
            orig_k, ja_v = ascii_map[m.group(0)]
            if orig_k not in matched:
                matched[orig_k] = ja_v
            for pos in range(span_l, span_r):
                occupied[pos] = True

    items = list(matched.items())
    if len(items) > max_items:
        items.sort(key=lambda kv: (-len(kv[0]), kv[0]))
        items = items[:max_items]
    items.sort(key=lambda kv: kv[0])
    return items


# ============================================================
# AI 路由解析、独立静态 System Prompt 与翻译调用
# ============================================================


def resolve_clipboard_ai_config(cfg=None) -> dict:
    """解析剪贴板翻译的 AI 接口配置，百炼 qwen-mt-* 自动借用同 Key 的 qwen-flash"""
    c = config if cfg is None else cfg
    mode = str(c.get('translation_mode', 'online') or 'online').strip().lower()
    if mode == 'local':
        return {
            'ok': False,
            'error_code': 'local_mode',
            'error': tr('当前处于本地离线模式，无法使用剪贴板 AI 翻译'),
        }
    src = str(c.get('translation_source', 'ai') or 'ai').strip().lower()
    if src != 'ai':
        return {
            'ok': False,
            'error_code': 'non_ai_provider',
            'error': tr('剪贴板口语翻译需要 AI 翻译源，请先在设置中切换为 AI 接口'),
        }

    ai_cfg = c.get('ai') or {}
    base_url = str(ai_cfg.get('base_url') or 'https://api.openai.com/v1').strip().rstrip('/')
    api_key = str(ai_cfg.get('api_key') or '').strip()
    configured_model = str(ai_cfg.get('model') or '').strip()
    if not configured_model:
        return {
            'ok': False,
            'error_code': 'missing_model',
            'error': tr('尚未配置 AI 模型，请先在设置中填写模型名称'),
        }

    is_local = 'localhost' in base_url.lower() or '127.0.0.1' in base_url.lower()
    if not api_key and not is_local:
        return {
            'ok': False,
            'error_code': 'missing_api_key',
            'error': tr('尚未填写 AI API Key，请先在设置中配置'),
        }

    host = ''
    try:
        host = (urlparse(base_url).hostname or '').lower()
    except Exception:
        host = ''

    effective_model = configured_model
    borrowed_model = False
    if any(k in host for k in _BAILIAN_HOST_KEYWORDS) and configured_model.lower().startswith('qwen-mt'):
        effective_model = 'qwen-flash'
        borrowed_model = True

    endpoint = base_url if base_url.endswith('/chat/completions') else base_url + '/chat/completions'
    return {
        'ok': True,
        'endpoint': endpoint,
        'base_url': base_url,
        'api_key': api_key,
        'model': effective_model,
        'configured_model': configured_model,
        'borrowed_model': borrowed_model,
        'error_code': '',
        'error': '',
    }


def build_clipboard_system_prompt(tone: str = 'polite', src: str = 'zh-CN', dest: str = 'ja') -> str:
    """构造剪贴板中译日专用静态 System Prompt（按语气完全静态，吃满 Prompt Cache）"""
    eff_tone = tone if tone in CLIPBOARD_TONES else 'polite'
    if eff_tone == 'casual':
        tone_rule = (
            'Tone: Casual spoken Japanese (タメ口) used with friends or guildmates in-game '
            '(e.g. 「ちょっと待って」「ありがとう！」「もう一回いこ」「おつ！」). '
            'Keep it warm, natural, and concise.'
        )
    else:
        tone_rule = (
            'Tone: Natural, relaxed polite Japanese suited for random teammates / PUGs in-game '
            '(soft です/ます or gentle chat phrasing like 「よろしくお願いします」「ちょっと待ってください〜」「ありがとうございます！」). '
            'Be polite without sounding robotic or like business keigo.'
        )

    lines = [
        'You are a native Japanese online-game player chatting in-game.',
        'Translate the user\'s Simplified Chinese chat message into natural, idiomatic spoken Japanese as typed by real Japanese gamers.',
        tone_rule,
        'Rules:',
        '1. Omit unnecessary pronouns such as 私は / あなたは unless genuinely needed for clarity.',
        '2. Avoid stiff textbook phrasing, literal calques, and formal business keigo (avoid 〜することができます, 申し訳ございません, 〜と思います unless truly natural in casual game chat).',
        '3. Localize Chinese gaming slang naturally into Japanese gamer expressions (e.g. 奶妈 -> ヒーラー, 拉怪 -> タゲ取る, 挂机 -> 放置/AFK, 掉线 -> 落ちた, 卡了 -> 重い/ラグい, 再开一把 -> もう一回, 大佬 -> 猛者/上手い人, 团灭 -> 全滅).',
        '4. If a Glossary section is provided, strictly use those exact Japanese game terms.',
        '5. Preserve numbers, game abbreviations (HP, MP, DPS, Lv), emoticons/kaomoji, and emotional punctuation (~, !, ?).',
        '6. Output ONLY the final Japanese chat message ready to paste and send. No quotes, no romaji, no furigana, no explanations.',
    ]
    return '\n'.join(lines)


def _strip_stray_outer_quotes(translated: str, original: str) -> str:
    s = str(translated or '').strip()
    orig = str(original or '').strip()
    if len(s) < 2:
        return s
    for left, right in _WRAPPER_QUOTE_PAIRS:
        if s.startswith(left) and s.endswith(right):
            if not (orig.startswith(left) and orig.endswith(right)):
                inner = s[len(left):-len(right)].strip()
                if inner:
                    return inner
    return s


def _error_message_for_code(code: str) -> str:
    mapping = {
        'empty': tr('剪贴板为空，请先复制要翻译的中文'),
        'too_long': tr('剪贴板文本过长（上限 {limit} 字），已跳过', limit=CLIPBOARD_MAX_CHARS),
        'already_translated': tr('当前剪贴板已是刚翻译好的内容'),
        'already_japanese': tr('当前剪贴板内容已是日文，已跳过'),
        'cancelled': tr('已取消剪贴板翻译'),
    }
    return mapping.get(code, tr('剪贴板翻译失败'))


def translate_clipboard_text(
    text: str,
    tone: str = None,
    cfg=None,
    cancel_event=None,
    reverse_glossary=None,
) -> dict:
    """将剪贴板中文口语翻译为日语（不写入屏幕翻译 SQLite 缓存，成功后写入会话短暂回显直替表）"""
    c = config if cfg is None else cfg
    eff_tone = str(tone or c.get('clipboard_tone', 'polite') or 'polite').strip().lower()
    if eff_tone not in CLIPBOARD_TONES:
        eff_tone = 'polite'
    src_lang = str(c.get('clipboard_src_lang', 'zh-CN') or 'zh-CN').strip()
    dest_lang = str(c.get('clipboard_dest_lang', 'ja') or 'ja').strip()

    ok, cleaned, err_code = validate_clipboard_input(text)
    if not ok:
        return {
            'ok': False,
            'translated': '',
            'original': cleaned,
            'source': '',
            'glossary_hits': 0,
            'borrowed_model': False,
            'error_code': err_code,
            'error': _error_message_for_code(err_code),
        }

    use_glossary = bool(c.get('ai_use_glossary', True))
    rev_glossary = reverse_glossary
    if use_glossary and rev_glossary is None:
        rev_glossary = build_reverse_glossary()

    # 1. 整段精确命中词库专有名词时 0ms 直出
    if use_glossary and rev_glossary:
        exact_hit = lookup_reverse_glossary_exact(cleaned, reverse_glossary=rev_glossary)
        if exact_hit:
            record_clipboard_echo(exact_hit, cleaned, src_lang=dest_lang, dest_lang=src_lang)
            return {
                'ok': True,
                'translated': exact_hit,
                'original': cleaned,
                'source': 'glossary',
                'glossary_hits': 1,
                'borrowed_model': False,
                'error_code': '',
                'error': '',
            }

    # 2. 解析 AI 接口配置（百炼 qwen-mt-* 自动借用 qwen-flash）
    ai_info = resolve_clipboard_ai_config(c)
    if not ai_info.get('ok'):
        return {
            'ok': False,
            'translated': '',
            'original': cleaned,
            'source': '',
            'glossary_hits': 0,
            'borrowed_model': False,
            'error_code': ai_info.get('error_code', 'provider_error'),
            'error': ai_info.get('error', tr('剪贴板翻译失败')),
        }

    # 3. 反向词库句内最长匹配召回，注入 user 消息头部，保持 system prompt 100% 静态
    glossary_items = (
        get_relevant_reverse_glossary(cleaned, reverse_glossary=rev_glossary, max_items=30)
        if (use_glossary and rev_glossary)
        else []
    )
    sys_prompt = build_clipboard_system_prompt(tone=eff_tone, src=src_lang, dest=dest_lang)
    if glossary_items:
        g_lines = [f'- {zh} => {ja}' for zh, ja in glossary_items]
        user_content = 'Glossary:\n' + '\n'.join(g_lines) + '\n\nMessage:\n' + cleaned
    else:
        user_content = cleaned

    headers = {'Content-Type': 'application/json'}
    if ai_info['api_key']:
        headers['Authorization'] = f"Bearer {ai_info['api_key']}"

    payload = {
        'model': ai_info['model'],
        'messages': [
            {'role': 'system', 'content': sys_prompt},
            {'role': 'user', 'content': user_content},
        ],
        'temperature': 0.35,
        'max_tokens': 512,
    }
    _apply_ai_speed_options(payload, ai_info['base_url'], ai_info['model'])

    def _close_resp(r):
        if r is None:
            return
        _unregister_active_response(cancel_event, r)
        try:
            r.close()
        except Exception:
            pass

    def _post_once(req_payload):
        if cancel_event is not None and cancel_event.is_set():
            return None, 'cancelled', _error_message_for_code('cancelled')
        resp = None
        try:
            try:
                resp = _session.post(
                    ai_info['endpoint'],
                    json=req_payload,
                    headers=headers,
                    timeout=(8, 18),
                    stream=True,
                )
            except TypeError:
                resp = _session.post(
                    ai_info['endpoint'],
                    json=req_payload,
                    headers=headers,
                    timeout=(8, 18),
                )
            _register_active_response(cancel_event, resp)
            if cancel_event is not None and cancel_event.is_set():
                _close_resp(resp)
                return None, 'cancelled', _error_message_for_code('cancelled')
            return resp, '', ''
        except Exception as exc:
            _close_resp(resp)
            if cancel_event is not None and cancel_event.is_set():
                return None, 'cancelled', _error_message_for_code('cancelled')
            return None, 'network_error', tr('网络请求失败：{err}', err=str(exc)[:100])

    resp, err_code, err_msg = _post_once(payload)
    if resp is None:
        return {
            'ok': False,
            'translated': '',
            'original': cleaned,
            'source': 'ai',
            'glossary_hits': len(glossary_items),
            'borrowed_model': ai_info['borrowed_model'],
            'error_code': err_code,
            'error': err_msg,
        }

    # HTTP 400 不支持思考参数时自动剥离重试一次
    if resp.status_code == 400 and any(k in payload for k in _THINKING_PAYLOAD_KEYS):
        fallback_payload = dict(payload)
        for k in _THINKING_PAYLOAD_KEYS:
            fallback_payload.pop(k, None)
        _close_resp(resp)
        payload = fallback_payload
        resp, err_code, err_msg = _post_once(payload)
        if resp is None:
            return {
                'ok': False,
                'translated': '',
                'original': cleaned,
                'source': 'ai',
                'glossary_hits': len(glossary_items),
                'borrowed_model': ai_info['borrowed_model'],
                'error_code': err_code,
                'error': err_msg,
            }

    def _parse_choice(r):
        if r.status_code >= 400:
            return None, '', False, _extract_http_error(r)
        try:
            data = r.json()
        except Exception as exc:
            if cancel_event is not None and cancel_event.is_set():
                return None, '', False, _error_message_for_code('cancelled')
            return None, '', False, tr('响应解析失败：{err}', err=str(exc)[:100])
        choices = data.get('choices') if isinstance(data, dict) else None
        if not choices or not isinstance(choices, list):
            err_obj = data.get('error') if isinstance(data, dict) else None
            if err_obj:
                return None, '', False, str(err_obj)[:160]
            return None, '', False, tr('AI 返回为空')
        choice0 = choices[0] or {}
        msg = choice0.get('message') or {}
        content = (msg.get('content') or '').strip()
        finish_reason = str(choice0.get('finish_reason') or '')
        has_reasoning = bool((msg.get('reasoning_content') or '').strip())
        return content, finish_reason, has_reasoning, ''

    try:
        content, finish_reason, has_reasoning, parse_err = _parse_choice(resp)
    finally:
        _close_resp(resp)

    if cancel_event is not None and cancel_event.is_set():
        return {
            'ok': False,
            'translated': '',
            'original': cleaned,
            'source': 'ai',
            'glossary_hits': len(glossary_items),
            'borrowed_model': ai_info['borrowed_model'],
            'error_code': 'cancelled',
            'error': _error_message_for_code('cancelled'),
        }

    # 若深度思考耗尽 token 预算导致正文为空，提额至 2048 重试一次
    if not parse_err and not content and has_reasoning and finish_reason == 'length':
        retry_payload = dict(payload)
        retry_payload['max_tokens'] = 2048
        resp2, err_code2, err_msg2 = _post_once(retry_payload)
        if resp2 is None:
            return {
                'ok': False,
                'translated': '',
                'original': cleaned,
                'source': 'ai',
                'glossary_hits': len(glossary_items),
                'borrowed_model': ai_info['borrowed_model'],
                'error_code': err_code2,
                'error': err_msg2,
            }
        try:
            content, _, _, parse_err = _parse_choice(resp2)
        finally:
            _close_resp(resp2)
        if cancel_event is not None and cancel_event.is_set():
            return {
                'ok': False,
                'translated': '',
                'original': cleaned,
                'source': 'ai',
                'glossary_hits': len(glossary_items),
                'borrowed_model': ai_info['borrowed_model'],
                'error_code': 'cancelled',
                'error': _error_message_for_code('cancelled'),
            }

    if parse_err or not content:
        return {
            'ok': False,
            'translated': '',
            'original': cleaned,
            'source': 'ai',
            'glossary_hits': len(glossary_items),
            'borrowed_model': ai_info['borrowed_model'],
            'error_code': 'api_error',
            'error': parse_err or tr('AI 返回为空'),
        }

    translated = _strip_stray_outer_quotes(content, cleaned)
    record_clipboard_echo(translated, cleaned, src_lang=dest_lang, dest_lang=src_lang)
    return {
        'ok': True,
        'translated': translated,
        'original': cleaned,
        'source': 'ai',
        'glossary_hits': len(glossary_items),
        'borrowed_model': ai_info['borrowed_model'],
        'error_code': '',
        'error': '',
    }
