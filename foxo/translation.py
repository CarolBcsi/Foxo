"""翻译核心：多翻译源（含 AI 结构化 JSON 批量翻译 + Prompt Cache 固定前缀 + 术语词典注入）"""

import re
import time
import json
import random
import hashlib
import threading
import requests
from requests.adapters import HTTPAdapter
from concurrent.futures import ThreadPoolExecutor

from foxo.config import config, game_dict

# ============================================================
# HTTP Session 复用（连接池，避免每条都重新握手）
# ============================================================

_session = requests.Session()
_adapter = HTTPAdapter(pool_connections=32, pool_maxsize=48, max_retries=0)
_session.mount('http://', _adapter)
_session.mount('https://', _adapter)
_ai_batch_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix='ai-batch')
_warmup_lock = threading.Lock()
_warmed_origins = {}


def warmup_ai_connection(base_url, api_key=''):
    """后台预热 AI 接口 TLS/Keep-Alive 连接（按源站 60 秒内去重，本地地址跳过）"""
    url = str(base_url or '').strip()
    if not url:
        return
    try:
        from urllib.parse import urlparse
        parsed = urlparse(url)
    except Exception:
        return
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        return
    host = (parsed.hostname or '').lower()
    if not host or host in ('localhost', '127.0.0.1', '::1'):
        return
    origin = f'{parsed.scheme}://{parsed.netloc}'
    now = time.monotonic()
    with _warmup_lock:
        last_ts = _warmed_origins.get(origin, 0.0)
        if now - last_ts < 60.0:
            return
        _warmed_origins[origin] = now

    def _do_warmup():
        try:
            resp = _session.head(origin + '/', timeout=3)
            try:
                _ = getattr(resp, 'content', None)
            finally:
                close_fn = getattr(resp, 'close', None)
                if callable(close_fn):
                    close_fn()
        except Exception:
            pass

    threading.Thread(target=_do_warmup, daemon=True, name='ai-tls-warmup').start()

_latency_lock = threading.Lock()
_last_ai_latency = {
    'model': '',
    'ttft_ms': None,
    'total_ms': None,
    'tokens_per_sec': None,
    'ts': 0.0,
}


def _record_ai_latency(model, ttft_ms, total_ms, tokens_per_sec=None):
    """线程安全记录最近一次 AI 翻译首字延迟、总耗时与生成速度"""
    with _latency_lock:
        _last_ai_latency['model'] = str(model or '')
        _last_ai_latency['ttft_ms'] = int(ttft_ms) if ttft_ms is not None else None
        _last_ai_latency['total_ms'] = int(total_ms) if total_ms is not None else None
        _last_ai_latency['tokens_per_sec'] = float(tokens_per_sec) if tokens_per_sec is not None else None
        _last_ai_latency['ts'] = time.time()


def get_last_ai_latency():
    """返回最近一次测得的 AI 延迟字典副本（含 model, ttft_ms, total_ms, tokens_per_sec, ts）"""
    with _latency_lock:
        return dict(_last_ai_latency)

# ============================================================
# 语言代码映射
# ============================================================

LANG_MAP = {
    'en': 'en', 'ja': 'ja', 'ko': 'ko', 'zh-CN': 'zh',
    'fr': 'fr', 'de': 'de', 'es': 'es',
}
BAIDU_LANG_MAP = {
    'en': 'en', 'ja': 'jp', 'ko': 'kor', 'zh-CN': 'zh',
    'fr': 'fra', 'de': 'de', 'es': 'spa',
}
DEEPL_LANG_MAP = {
    'en': 'EN', 'ja': 'JA', 'ko': 'KO', 'zh-CN': 'ZH',
    'fr': 'FR', 'de': 'DE', 'es': 'ES',
}
LANG_NAME_MAP = {
    'auto': 'the source language',
    'en': 'English',
    'ja': 'Japanese',
    'ko': 'Korean',
    'zh-CN': 'Simplified Chinese',
    'fr': 'French',
    'de': 'German',
    'es': 'Spanish',
}

# ============================================================
# 游戏术语词典辅助（精确匹配 + 固定前缀 Prompt 注入）
# ============================================================


def lookup_glossary_exact(text, glossary=None):
    """查询游戏词库包（专有名词 + 技能/装备数值模板与模糊直替）及通用术语词典

    命中即 0ms 返回官方译文，0 API 消耗。
    """
    if not text:
        return None

    # 1. 优先查当前激活的游戏专属词库包（含短术语 + 长文本技能/装备描述直替）
    if glossary is None:
        try:
            from foxo.game_pack import pack_manager
            pack_hit = pack_manager.match_active(text)
            if pack_hit is not None:
                return pack_hit
        except Exception:
            pass

    # 2. 再查通用游戏术语词典
    g = game_dict if glossary is None else glossary
    if not g:
        return None
    key = text.strip()
    if key in g:
        return g[key]
    if key.isascii():
        lower = key.lower()
        for k, v in g.items():
            if k.isascii() and k.lower() == lower:
                return v
    return None


def _get_merged_glossary(glossary=None, max_items=200):
    """合并当前激活游戏包的专有名词（高优先级）+ 通用词典，返回排序后的条目列表"""
    if glossary is not None:
        return sorted(glossary.items(), key=lambda kv: kv[0])[:max_items]
    active_terms = {}
    try:
        from foxo.game_pack import pack_manager
        active_terms = dict(pack_manager.get_active_terms())
    except Exception:
        pass
    # 按词库包声明顺序优先保留靠前的核心词条，再用通用词典补齐，最后按字典序固定排序以命中 Prompt Cache
    selected = dict(list(active_terms.items())[:max_items])
    if len(selected) < max_items:
        for k, v in sorted(game_dict.items(), key=lambda kv: kv[0]):
            if k not in selected:
                selected[k] = v
                if len(selected) >= max_items:
                    break
    return sorted(selected.items(), key=lambda kv: kv[0])


def build_ai_system_prompt(src='ja', dest='zh-CN', is_batch=False, glossary=None):
    """构造固定、确定性的 System Prompt 前缀（利于 DeepSeek / Qwen 触发上下文缓存）"""
    src_name = LANG_NAME_MAP.get(src, src)
    dest_name = LANG_NAME_MAP.get(dest, dest)

    lines = [
        f'You are an expert video game localizer translating {src_name} into natural, idiomatic {dest_name}.',
        'Rules:',
        '1. For short UI labels/buttons/stats, keep translations concise so they fit the original UI slot.',
        '2. For dialogue, quests, and item/skill descriptions, preserve character tone and exact game mechanics.',
        (
            '3. Keep real game numbers, percentages, symbols (+, -, %, /), and common abbreviations '
            '(HP, MP, Lv, ATK) intact, while ignoring obvious OCR icon misreads (such as an isolated 0/9 '
            'glued before a label or repeated 000000 noise).'
        ),
    ]
    if is_batch:
        lines.append(
            '4. Input is a JSON object mapping string IDs to source texts. '
            'Return ONLY a valid JSON object with the exact same keys and translated values, '
            'with no markdown fences or extra commentary.'
        )
    else:
        lines.append('4. Output ONLY the translated text without quotes, notes, or explanations.')

    use_glossary = config.get('ai_use_glossary', True)
    items = _get_merged_glossary(glossary, max_items=200) if use_glossary else []
    if items:
        glossary_lines = [f'- {k} => {v}' for k, v in items if k and v]
        if glossary_lines:
            lines.append('')
            lines.append('Glossary (strictly follow these term mappings):')
            lines.extend(glossary_lines)

    return '\n'.join(lines)


def _apply_ai_speed_options(payload, base_url, model):
    """针对主流模型关闭慢速深度思考，保证实时游戏翻译低延迟"""
    if not config.get('ai_disable_thinking', True):
        return payload
    url_l = (base_url or '').lower()
    model_l = (model or '').lower()
    # 阿里云百炼 OpenAI 兼容接口（qwen-flash / qwen3 等）原生支持顶层 enable_thinking=False
    if 'dashscope.aliyuncs.com' in url_l and ('qwen' in model_l and 'mt' not in model_l):
        payload['enable_thinking'] = False
    elif 'openrouter.ai' in url_l:
        if 'reasoning' not in payload:
            payload['reasoning'] = {'enabled': False}
    elif 'open-design.ai' in url_l:
        if 'reasoning_effort' not in payload:
            payload['reasoning_effort'] = 'none'
    elif 'ark.cn-beijing.volces.com' in url_l:
        if 'thinking' not in payload:
            payload['thinking'] = {'type': 'disabled'}
    elif 'generativelanguage.googleapis.com' in url_l and 'gemini-2.5' in model_l:
        if 'reasoning_effort' not in payload:
            payload['reasoning_effort'] = 'none'
    return payload


def _extract_http_error(resp):
    """从 HTTP 响应中提取简明错误信息（截断至 160 字符）"""
    detail = ''
    try:
        err_data = resp.json()
        if isinstance(err_data, dict):
            err_obj = err_data.get('error')
            if isinstance(err_obj, dict):
                detail = str(err_obj.get('message') or '').strip()
            elif err_obj:
                detail = str(err_obj).strip()
    except Exception:
        pass
    msg = f'HTTP {resp.status_code}' + (f': {detail}' if detail else '')
    return msg[:160]


def _extract_json_object(content):
    """从大模型输出中健壮提取 JSON 对象（兼容 ```json 包裹或少量前后缀）"""
    if not content:
        return None
    text = content.strip()
    # 去除 markdown 代码块
    fence_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()
    else:
        first = text.find('{')
        last = text.rfind('}')
        if first != -1 and last > first:
            text = text[first:last + 1]
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        return None
    return None


def estimate_token_count(text):
    """估算输出文本的 Token 数（用于接口未返回 usage 时的兜底测速）"""
    if not text or not str(text).strip():
        return 0
    cjk = 0
    other = 0
    for ch in str(text):
        code = ord(ch)
        if (
            0x3000 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF
            or 0xFF00 <= code <= 0xFFEF
            or 0xAC00 <= code <= 0xD7AF
        ):
            cjk += 1
        else:
            other += 1
    return max(1, int(round(cjk + other * 0.25)))


def compute_token_speed(output_tokens, ttft_ms, total_ms, is_stream=True):
    """计算输出 Token 速度（tok/s）：流式优先扣除首字延迟，非流式或单包瞬时返回按总耗时计算"""
    if not output_tokens or output_tokens <= 0 or not total_ms or total_ms <= 0:
        return 0.0
    if is_stream and ttft_ms is not None and int(output_tokens) > 1:
        decode_ms = int(total_ms) - int(ttft_ms)
        if decode_ms >= 20:
            return round((int(output_tokens) - 1) / (decode_ms / 1000.0), 1)
    return round(int(output_tokens) / (max(int(total_ms), 1) / 1000.0), 1)


# ============================================================
# 翻译源
# ============================================================


def translate_baidu(text, src='en', dest='zh-CN', appid='', secret=''):
    """百度翻译"""
    if not appid or not secret:
        return None
    salt = str(random.randint(32768, 65536))
    sign_str = appid + text + salt + secret
    sign = hashlib.md5(sign_str.encode('utf-8')).hexdigest()
    url = 'https://fanyi-api.baidu.com/api/trans/vip/translate'
    params = {
        'q': text,
        'from': 'auto' if src == 'auto' else BAIDU_LANG_MAP.get(src, 'auto'),
        'to': BAIDU_LANG_MAP.get(dest, 'zh'),
        'appid': appid,
        'salt': salt,
        'sign': sign,
    }
    try:
        resp = _session.get(url, params=params, timeout=15)
        result = resp.json()
        if not result.get('error_code') or result.get('error_code') == '0':
            trans = result.get('trans_result', [])
            if trans:
                return ''.join(item.get('dst', '') for item in trans)
    except Exception as e:
        print(f'[translate_baidu] 失败: {e}')
    return None


def translate_deepl(text, src='en', dest='zh-CN', api_key=''):
    """DeepL 翻译"""
    if not api_key:
        return None
    url = 'https://api-free.deepl.com/v2/translate'
    params = {
        'text': text,
        'target_lang': DEEPL_LANG_MAP.get(dest, 'ZH'),
        'auth_key': api_key,
    }
    if src != 'auto' and src in DEEPL_LANG_MAP:
        params['source_lang'] = DEEPL_LANG_MAP[src]
    try:
        resp = _session.post(url, data=params, timeout=15)
        result = resp.json()
        if 'translations' in result:
            return result['translations'][0]['text']
    except Exception as e:
        print(f'[translate_deepl] 失败: {e}')
    return None


_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def is_valid_email(email):
    """基础邮箱格式校验（用于 MyMemory de 参数，防止非法格式触发 403）"""
    return bool(email and _EMAIL_RE.match(email.strip()))


def translate_mymemory(text, src='en', dest='zh-CN', email=None):
    """MyMemory 免费翻译（匿名 5,000 字符/天；附带有效邮箱 de 参数可升至 50,000 字符/天）"""
    src_code = 'ja' if src == 'auto' else LANG_MAP.get(src, src)
    dest_code = LANG_MAP.get(dest, dest)
    url = 'https://api.mymemory.translated.net/get'
    params = {'q': text, 'langpair': f'{src_code}|{dest_code}'}

    if email is None:
        email = (config.get('mymemory') or {}).get('email', '')
    email = (email or '').strip()
    if is_valid_email(email):
        params['de'] = email

    try:
        resp = _session.get(url, params=params, timeout=10)
        result = resp.json()
        status = result.get('responseStatus', 200)
        if result.get('quotaFinished') or str(status) != '200':
            details = result.get('responseDetails') or result.get('responseData', {}).get('translatedText', '')
            print(f'[translate_mymemory] 限流或异常 (status={status}): {details}')
            return None
        if 'responseData' in result and 'translatedText' in result['responseData']:
            translated = result['responseData']['translatedText']
            if isinstance(translated, str) and translated.upper().startswith('MYMEMORY WARNING:'):
                print(f'[translate_mymemory] 额度已用尽: {translated}')
                return None
            return translated
    except Exception as e:
        print(f'[translate_mymemory] 失败: {e}')
    return None


def translate_youdao(text, src='en', dest='zh-CN', appid='', secret=''):
    """有道翻译（免费额度：48 万字符/月，国内速度快、稳定）"""
    if not appid or not secret:
        return None
    import time as _t
    import uuid as _uuid

    youdao_lang_map = {
        'auto': 'auto', 'en': 'en', 'ja': 'ja', 'ko': 'ko', 'zh-CN': 'zh-CHS',
        'fr': 'fr', 'de': 'de', 'es': 'es',
    }
    from_lang = youdao_lang_map.get(src, 'auto')
    to_lang = youdao_lang_map.get(dest, 'zh-CHS')

    salt = _uuid.uuid4().hex
    curtime = str(int(_t.time()))
    sign_str = appid + text + salt + curtime + secret
    sign = hashlib.sha1(sign_str.encode('utf-8')).hexdigest()

    url = 'https://openapi.youdao.com/api'
    params = {
        'q': text,
        'from': from_lang,
        'to': to_lang,
        'appKey': appid,
        'salt': salt,
        'sign': sign,
        'signType': 'v1',
        'curtime': curtime,
    }
    try:
        resp = _session.post(url, data=params, timeout=15)
        result = resp.json()
        if result.get('errorCode') == '0':
            return ''.join(result.get('translation', []))
        else:
            print(f'[translate_youdao] 错误码: {result.get("errorCode")}')
    except Exception as e:
        print(f'[translate_youdao] 失败: {e}')
    return None


def translate_google_free(text, src='en', dest='zh-CN'):
    """Google 免费翻译（需代理）"""
    src_code = 'auto' if src == 'auto' else LANG_MAP.get(src, src)
    dest_code = LANG_MAP.get(dest, dest)
    url = 'https://translate.googleapis.com/translate_a/single'
    params = {
        'client': 'gtx',
        'sl': src_code,
        'tl': dest_code,
        'dt': 't',
        'q': text,
    }
    try:
        resp = _session.get(url, params=params, timeout=10,
                            headers={'User-Agent': 'Mozilla/5.0'})
        result = resp.json()
        if result and result[0]:
            return ''.join(seg[0] for seg in result[0] if seg[0])
    except Exception as e:
        print(f'[translate_google_free] 失败: {e}')
    return None


def _build_models_endpoint(base_url):
    """根据 OpenAI 兼容 base_url 推导 /models 接口地址"""
    url = (base_url or '').strip().rstrip('/')
    if not url:
        return ''
    if url.endswith('/chat/completions'):
        url = url[:-len('/chat/completions')].rstrip('/')
    if url.endswith('/models'):
        return url
    return url + '/models'


def fetch_ai_models(base_url, api_key='', timeout=10):
    """从 OpenAI 兼容接口拉取官方模型列表，返回 (models, error_msg)"""
    endpoint = _build_models_endpoint(base_url)
    if not endpoint:
        return [], '请先填写接口地址'

    headers = {'Accept': 'application/json'}
    key = (api_key or '').strip()
    if key:
        headers['Authorization'] = f'Bearer {key}'

    try:
        resp = _session.get(endpoint, headers=headers, timeout=timeout)
    except Exception as e:
        return [], f'网络请求失败: {e}'

    if resp.status_code in (401, 403):
        return [], '认证失败，请检查 API Key 是否正确'
    if resp.status_code >= 400:
        detail = ''
        try:
            err_data = resp.json()
            if isinstance(err_data, dict):
                err_obj = err_data.get('error')
                if isinstance(err_obj, dict):
                    detail = str(err_obj.get('message') or '').strip()
                elif err_obj:
                    detail = str(err_obj).strip()
        except Exception:
            pass
        msg = f'HTTP {resp.status_code}' + (f': {detail}' if detail else '')
        return [], msg

    try:
        data = resp.json()
    except Exception as e:
        return [], f'响应解析失败: {e}'

    raw_items = []
    if isinstance(data, dict):
        if isinstance(data.get('data'), list):
            raw_items = data['data']
        elif isinstance(data.get('models'), list):
            raw_items = data['models']
    elif isinstance(data, list):
        raw_items = data

    # Google Gemini OpenAI 兼容端点返回的 id 常带 models/ 前缀
    is_gemini_compat = 'generativelanguage.googleapis.com' in endpoint.lower()
    seen = set()
    models = []
    for item in raw_items:
        mid = ''
        if isinstance(item, str):
            mid = item.strip()
        elif isinstance(item, dict):
            mid = str(item.get('id') or item.get('name') or '').strip()
        if not mid:
            continue
        if is_gemini_compat and mid.startswith('models/'):
            mid = mid[len('models/'):]
        if mid not in seen:
            seen.add(mid)
            models.append(mid)

    models.sort(key=str.lower)
    if not models:
        return [], '接口未返回可用模型'
    return models, ''


def translate_ai(text, src='ja', dest='zh-CN', api_key='', base_url='', model=''):
    """AI 单条翻译（OpenAI 兼容接口：阿里云百炼 / DeepSeek / OpenAI / 豆包 / Ollama）"""
    if not model:
        return None
    url_norm = (base_url or 'https://api.openai.com/v1').rstrip('/')
    # 本地 Ollama 允许空 api_key
    is_local = 'localhost' in url_norm or '127.0.0.1' in url_norm
    if not api_key and not is_local:
        return None

    exact = lookup_glossary_exact(text)
    if exact is not None:
        return exact

    endpoint = url_norm if url_norm.endswith('/chat/completions') else url_norm + '/chat/completions'
    sys_prompt = build_ai_system_prompt(src, dest, is_batch=False)

    headers = {'Content-Type': 'application/json'}
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'

    payload = {
        'model': model,
        'messages': [
            {'role': 'system', 'content': sys_prompt},
            {'role': 'user', 'content': text},
        ],
        'temperature': 0.1,
        'max_tokens': 1024,
    }
    _apply_ai_speed_options(payload, url_norm, model)

    try:
        resp = _session.post(endpoint, json=payload, headers=headers, timeout=15)
        result = resp.json()
        if 'choices' in result and result['choices']:
            return result['choices'][0]['message']['content'].strip()
        elif 'error' in result:
            print(f'[translate_ai] API错误: {result["error"]}')
    except Exception as e:
        print(f'[translate_ai] 失败: {e}')
    return None


def split_ai_batches(texts, max_items=12, max_chars=1600):
    """将待翻译文本拆分为较小批次，便于并发请求并即时流式上屏"""
    batches = []
    cur_batch = []
    cur_chars = 0
    for i, t in enumerate(texts):
        if (len(cur_batch) >= max_items or cur_chars + len(t) > max_chars) and cur_batch:
            batches.append(cur_batch)
            cur_batch = []
            cur_chars = 0
        cur_batch.append((i, t))
        cur_chars += len(t) + 12
    if cur_batch:
        batches.append(cur_batch)
    return batches


def plan_ai_chunks(texts, turbo_mode=True, max_items=12, turbo_chunk_size=2,
                   long_text_len=45, max_chars=1600):
    """规划 AI 并发分片：极速模式对长句单独 1 条快车道优先并发，短词按细粒度小分片并发"""
    if not texts:
        return []
    if not turbo_mode:
        if len(texts) >= 8:
            eff_items = min(max_items, 6)
            eff_chars = min(max_chars, 900)
        else:
            eff_items = max_items
            eff_chars = max_chars
        return split_ai_batches(texts, max_items=eff_items, max_chars=eff_chars)

    c_size = max(1, min(12, int(turbo_chunk_size)))
    short_char_limit = min(int(max_chars), 420)
    long_chunks = []
    short_items = []
    for orig_idx, t in enumerate(texts):
        s = str(t or '')
        if len(s) >= long_text_len:
            long_chunks.append([(orig_idx, t)])
        else:
            short_items.append((orig_idx, t))

    long_chunks.sort(key=lambda ch: len(str(ch[0][1] or '')), reverse=True)

    short_chunks = []
    cur_batch = []
    cur_chars = 0
    for orig_idx, t in short_items:
        s_len = len(str(t or ''))
        if (len(cur_batch) >= c_size or cur_chars + s_len > short_char_limit) and cur_batch:
            short_chunks.append(cur_batch)
            cur_batch = []
            cur_chars = 0
        cur_batch.append((orig_idx, t))
        cur_chars += s_len + 12
    if cur_batch:
        short_chunks.append(cur_batch)

    return long_chunks + short_chunks


class _IncrementalJsonPairExtractor:
    """增量提取顶层 JSON 对象中的字符串键值对（用于 SSE 流式逐条上屏）"""

    def __init__(self):
        self._started = False
        self._state = 'seek'  # seek -> expect_key -> expect_colon -> expect_val -> expect_comma -> done
        self._in_str = False
        self._str_escape = False
        self._str_target = None  # 'key' | 'val'
        self._str_buf = []
        self._cur_key = None
        self._skip_depth = 0
        self._skip_in_str = False
        self._skip_escape = False

    def feed(self, text):
        if not text or self._state == 'done':
            return []
        pairs = []
        for ch in text:
            if not self._started:
                if ch == '{':
                    self._started = True
                    self._state = 'expect_key'
                continue

            if self._state == 'done':
                break

            if self._in_str:
                self._str_buf.append(ch)
                if self._str_escape:
                    self._str_escape = False
                elif ch == '\\':
                    self._str_escape = True
                elif ch == '"':
                    self._in_str = False
                    raw_lit = ''.join(self._str_buf)
                    self._str_buf.clear()
                    try:
                        val = json.loads(raw_lit, strict=False)
                    except Exception:
                        val = raw_lit[1:-1]
                    if self._str_target == 'key':
                        self._cur_key = str(val)
                        self._state = 'expect_colon'
                    else:
                        if self._cur_key is not None:
                            pairs.append((self._cur_key, str(val)))
                        self._cur_key = None
                        self._state = 'expect_comma'
                continue

            if self._state == 'skip_nested':
                if self._skip_in_str:
                    if self._skip_escape:
                        self._skip_escape = False
                    elif ch == '\\':
                        self._skip_escape = True
                    elif ch == '"':
                        self._skip_in_str = False
                else:
                    if ch == '"':
                        self._skip_in_str = True
                        self._skip_escape = False
                    elif ch in '{[':
                        self._skip_depth += 1
                    elif ch in '}]':
                        self._skip_depth -= 1
                        if self._skip_depth <= 0:
                            self._cur_key = None
                            self._state = 'expect_comma'
                continue

            if self._state == 'skip_scalar':
                if ch == ',':
                    self._cur_key = None
                    self._state = 'expect_key'
                elif ch == '}':
                    self._cur_key = None
                    self._state = 'done'
                continue

            if ch.isspace():
                continue

            if self._state == 'expect_key':
                if ch == '"':
                    self._in_str = True
                    self._str_escape = False
                    self._str_target = 'key'
                    self._str_buf = ['"']
                elif ch == ',':
                    continue
                elif ch == '}':
                    self._state = 'done'
                elif ch in '{[':
                    self._skip_depth = 1
                    self._skip_in_str = False
                    self._skip_escape = False
                    self._state = 'skip_nested'
            elif self._state == 'expect_colon':
                if ch == ':':
                    self._state = 'expect_val'
                elif ch == '}':
                    self._cur_key = None
                    self._state = 'done'
                elif ch == ',':
                    self._cur_key = None
                    self._state = 'expect_key'
            elif self._state == 'expect_val':
                if ch == '"':
                    self._in_str = True
                    self._str_escape = False
                    self._str_target = 'val'
                    self._str_buf = ['"']
                elif ch in '{[':
                    self._skip_depth = 1
                    self._skip_in_str = False
                    self._skip_escape = False
                    self._state = 'skip_nested'
                elif ch == '}':
                    self._cur_key = None
                    self._state = 'done'
                elif ch == ',':
                    self._cur_key = None
                    self._state = 'expect_key'
                else:
                    self._state = 'skip_scalar'
            elif self._state == 'expect_comma':
                if ch == ',':
                    self._state = 'expect_key'
                elif ch == '}':
                    self._state = 'done'
                elif ch == '"':
                    self._in_str = True
                    self._str_escape = False
                    self._str_target = 'key'
                    self._str_buf = ['"']
        return pairs


def _parse_sse_stream(resp, t0, on_pair=None, cancel_event=None,
                      on_first_token=None, on_delta=None, stream_stats=None):
    """按 UTF-8 解析 OpenAI 兼容 SSE 流式响应，返回 (content, ttft_ms, api_error)"""
    content_parts = []
    reasoning_parts = []
    chunk_count = 0
    usage_completion_tokens = None
    ttft_ms = None
    api_err = ''
    pair_extractor = _IncrementalJsonPairExtractor() if on_pair is not None else None
    for raw_line in resp.iter_lines(decode_unicode=False):
        if cancel_event is not None and cancel_event.is_set():
            break
        if not raw_line:
            continue
        if isinstance(raw_line, bytes):
            line = raw_line.decode('utf-8', errors='replace').strip()
        else:
            line = str(raw_line).strip()
        if not line.startswith('data:'):
            continue
        payload_str = line[5:].strip()
        if not payload_str or payload_str == '[DONE]':
            continue
        try:
            ev = json.loads(payload_str)
        except Exception:
            continue
        if not isinstance(ev, dict):
            continue
        if 'error' in ev and ev['error']:
            err_obj = ev['error']
            detail = err_obj.get('message') if isinstance(err_obj, dict) else str(err_obj)
            api_err = f'API 错误: {str(detail)[:140]}'
            break
        usage = ev.get('usage')
        if isinstance(usage, dict):
            ct = usage.get('completion_tokens')
            if isinstance(ct, int) and not isinstance(ct, bool) and ct > 0:
                usage_completion_tokens = int(ct)
        choices = ev.get('choices') or []
        if not choices:
            continue
        delta = (choices[0].get('delta') if isinstance(choices[0], dict) else None) or {}
        d_text = delta.get('content')
        d_reason = delta.get('reasoning_content')
        if ttft_ms is None and (d_text or d_reason):
            ttft_ms = int(round((time.perf_counter() - t0) * 1000))
            if on_first_token is not None:
                try:
                    on_first_token(ttft_ms)
                except Exception:
                    pass
        if d_reason:
            reasoning_parts.append(str(d_reason))
            chunk_count += 1
        if d_text:
            text_chunk = str(d_text)
            content_parts.append(text_chunk)
            chunk_count += 1
            if on_delta is not None:
                try:
                    on_delta(text_chunk)
                except Exception:
                    pass
            if pair_extractor is not None and on_pair is not None:
                for k_str, val_str in pair_extractor.feed(text_chunk):
                    if cancel_event is not None and cancel_event.is_set():
                        break
                    on_pair(k_str, val_str)
                    if cancel_event is not None and cancel_event.is_set():
                        break
        if cancel_event is not None and cancel_event.is_set():
            break
    if isinstance(stream_stats, dict):
        stream_stats['usage_completion_tokens'] = usage_completion_tokens
        stream_stats['chunk_count'] = chunk_count
        stream_stats['raw_output_text'] = ''.join(content_parts) + ''.join(reasoning_parts)
    return ''.join(content_parts).strip(), ttft_ms, api_err


def translate_ai_chunk(batch, sys_prompt, src='ja', dest='zh-CN', api_key='', base_url='', model='',
                       metrics_out=None, on_item=None, cancel_event=None,
                       include_usage=False, on_first_token=None, on_delta=None):
    """翻译单个 AI 分片并测量真实首字延迟（TTFT）与生成速度，返回 (dict[orig_idx, translated], error_msg)"""
    if not batch:
        return {}, ''
    if cancel_event is not None and cancel_event.is_set():
        return {}, ''
    if not model:
        return {}, '未配置 AI 模型'

    url_norm = (base_url or 'https://api.openai.com/v1').rstrip('/')
    is_local = 'localhost' in url_norm or '127.0.0.1' in url_norm
    if not api_key and not is_local:
        return {}, '未配置 AI API Key'

    endpoint = url_norm if url_norm.endswith('/chat/completions') else url_norm + '/chat/completions'
    headers = {'Content-Type': 'application/json'}
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'

    payload_dict = {str(j): t for j, (_, t) in enumerate(batch)}
    user_content = json.dumps(payload_dict, ensure_ascii=False)
    payload = {
        'model': model,
        'messages': [
            {'role': 'system', 'content': sys_prompt},
            {'role': 'user', 'content': user_content},
        ],
        'temperature': 0.1,
        'max_tokens': 2048,
        'stream': True,
    }
    if include_usage:
        payload['stream_options'] = {'include_usage': True}
    _apply_ai_speed_options(payload, url_norm, model)

    streamed_out = {}
    first_key_seen = [None]
    zero_based_confirmed = [len(batch) == 1]

    def _on_pair(k_str, val_str):
        if cancel_event is not None and cancel_event.is_set():
            return
        k_clean = str(k_str or '').strip()
        if not k_clean.isdigit():
            return
        j = int(k_clean)
        if first_key_seen[0] is None:
            first_key_seen[0] = j
            if j == 0:
                zero_based_confirmed[0] = True
        if not zero_based_confirmed[0]:
            return
        if j < 0 or j >= len(batch):
            return
        orig_idx = batch[j][0]
        val_clean = str(val_str or '').strip()
        if not val_clean or orig_idx in streamed_out:
            return
        streamed_out[orig_idx] = val_clean
        if on_item is not None:
            try:
                on_item(orig_idx, val_clean)
            except Exception:
                pass

    resp = None
    try:
        if cancel_event is not None and cancel_event.is_set():
            return {}, ''
        t0 = time.perf_counter()
        resp = _session.post(endpoint, json=payload, headers=headers, timeout=(5, 20), stream=True)
        if cancel_event is not None and cancel_event.is_set():
            return {}, ''
        if resp.status_code == 429:
            try:
                resp.close()
            except Exception:
                pass
            delay = random.uniform(0.35, 0.70)
            if cancel_event is not None:
                if cancel_event.wait(delay):
                    return {}, ''
            else:
                time.sleep(delay)
            if cancel_event is not None and cancel_event.is_set():
                return {}, ''
            t0 = time.perf_counter()
            resp = _session.post(endpoint, json=payload, headers=headers, timeout=(5, 20), stream=True)
            if cancel_event is not None and cancel_event.is_set():
                return {}, ''
        if resp.status_code == 400 and 'stream_options' in payload:
            err_msg_400 = _extract_http_error(resp)
            err_low = err_msg_400.lower()
            if any(tok in err_low for tok in ('stream_options', 'usage', 'unknown', 'extra', 'invalid', 'unsupported')):
                try:
                    resp.close()
                except Exception:
                    pass
                if cancel_event is not None and cancel_event.is_set():
                    return {}, ''
                payload = dict(payload)
                payload.pop('stream_options', None)
                t0 = time.perf_counter()
                resp = _session.post(endpoint, json=payload, headers=headers, timeout=(5, 20), stream=True)
                if cancel_event is not None and cancel_event.is_set():
                    return {}, ''
        if resp.status_code == 400 and payload.get('stream'):
            err_msg_400 = _extract_http_error(resp)
            if 'stream' in err_msg_400.lower():
                try:
                    resp.close()
                except Exception:
                    pass
                if cancel_event is not None and cancel_event.is_set():
                    return {}, ''
                fallback_payload = dict(payload)
                fallback_payload.pop('stream', None)
                fallback_payload.pop('stream_options', None)
                t0 = time.perf_counter()
                resp = _session.post(endpoint, json=fallback_payload, headers=headers, timeout=(5, 20))
                if cancel_event is not None and cancel_event.is_set():
                    return {}, ''

        if resp.status_code >= 400:
            err_msg = _extract_http_error(resp)
            print(f'[translate_ai_chunk] {err_msg}')
            return {}, err_msg

        ctype = str((getattr(resp, 'headers', None) or {}).get('content-type') or '').lower()
        if 'text/event-stream' in ctype:
            stream_stats = {}
            content, ttft_ms, api_err = _parse_sse_stream(
                resp,
                t0,
                on_pair=_on_pair if on_item else None,
                cancel_event=cancel_event,
                on_first_token=on_first_token,
                on_delta=on_delta,
                stream_stats=stream_stats,
            )
            if cancel_event is not None and cancel_event.is_set():
                return {}, ''
            total_ms = int(round((time.perf_counter() - t0) * 1000))
            if ttft_ms is None:
                ttft_ms = total_ms
            if api_err:
                print(f'[translate_ai_chunk] {api_err}')
                return {}, api_err
            if content:
                out = dict(streamed_out)
                parsed = _parse_batch_response(content, len(batch))
                for j, (orig_idx, _) in enumerate(batch):
                    if j < len(parsed) and parsed[j] and orig_idx not in out:
                        out[orig_idx] = parsed[j]
                usage_ct = stream_stats.get('usage_completion_tokens')
                if usage_ct is not None:
                    output_tokens = int(usage_ct)
                    tokens_estimated = False
                else:
                    output_tokens = estimate_token_count(stream_stats.get('raw_output_text') or content)
                    tokens_estimated = True
                tokens_per_sec = compute_token_speed(output_tokens, ttft_ms, total_ms, is_stream=True)
                _record_ai_latency(model, ttft_ms, total_ms, tokens_per_sec=tokens_per_sec)
                if isinstance(metrics_out, dict):
                    metrics_out.update({
                        'model': model,
                        'ttft_ms': ttft_ms,
                        'total_ms': total_ms,
                        'output_tokens': output_tokens,
                        'tokens_per_sec': tokens_per_sec,
                        'tokens_estimated': tokens_estimated,
                        'is_stream': True,
                    })
                return out, ''
            return {}, 'AI 返回为空'

        data = resp.json()
        if cancel_event is not None and cancel_event.is_set():
            return {}, ''
        total_ms = int(round((time.perf_counter() - t0) * 1000))
        ttft_ms = total_ms
        if 'choices' in data and data['choices']:
            content = (data['choices'][0]['message'].get('content') or '').strip()
            parsed = _parse_batch_response(content, len(batch))
            out = {}
            for j, (orig_idx, _) in enumerate(batch):
                if j < len(parsed) and parsed[j]:
                    out[orig_idx] = parsed[j]
            usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
            ct = usage.get('completion_tokens')
            if isinstance(ct, int) and not isinstance(ct, bool) and ct > 0:
                output_tokens = int(ct)
                tokens_estimated = False
            else:
                output_tokens = estimate_token_count(content)
                tokens_estimated = True
            tokens_per_sec = compute_token_speed(output_tokens, ttft_ms, total_ms, is_stream=False)
            _record_ai_latency(model, ttft_ms, total_ms, tokens_per_sec=tokens_per_sec)
            if isinstance(metrics_out, dict):
                metrics_out.update({
                    'model': model,
                    'ttft_ms': ttft_ms,
                    'total_ms': total_ms,
                    'output_tokens': output_tokens,
                    'tokens_per_sec': tokens_per_sec,
                    'tokens_estimated': tokens_estimated,
                    'is_stream': False,
                })
            return out, ''
        if 'error' in data:
            err_obj = data['error']
            detail = err_obj.get('message') if isinstance(err_obj, dict) else str(err_obj)
            err_msg = f'API 错误: {str(detail)[:140]}'
            print(f'[translate_ai_chunk] {err_msg}')
            return {}, err_msg
        return {}, 'AI 返回为空'
    except Exception as e:
        if cancel_event is not None and cancel_event.is_set():
            return {}, ''
        err_msg = str(e)[:160]
        print(f'[translate_ai_chunk] 分片失败: {err_msg}')
        return {}, err_msg
    finally:
        if resp is not None:
            try:
                resp.close()
            except Exception:
                pass


def translate_ai_batch(texts, src='ja', dest='zh-CN', api_key='', base_url='', model=''):
    """AI 结构化 JSON 批量翻译（固定 System Prompt 吃满 Prompt Cache，多分片并发）"""
    if not texts:
        return []
    if not model:
        return None

    url_norm = (base_url or 'https://api.openai.com/v1').rstrip('/')
    is_local = 'localhost' in url_norm or '127.0.0.1' in url_norm
    if not api_key and not is_local:
        return None

    sys_prompt = build_ai_system_prompt(src, dest, is_batch=True)
    batches = split_ai_batches(texts, max_items=12, max_chars=1600)
    result = list(texts)

    if len(batches) == 1:
        chunk_map, _ = translate_ai_chunk(
            batches[0], sys_prompt, src=src, dest=dest,
            api_key=api_key, base_url=base_url, model=model,
        )
        for orig_idx, val in chunk_map.items():
            result[orig_idx] = val
        return result

    futs = [
        _ai_batch_pool.submit(
            translate_ai_chunk, batch, sys_prompt, src, dest, api_key, base_url, model
        )
        for batch in batches
    ]
    for fut in futs:
        try:
            chunk_map, _ = fut.result(timeout=26)
            for orig_idx, val in chunk_map.items():
                result[orig_idx] = val
        except Exception as e:
            print(f'[translate_ai_batch] 并发批次失败: {e}')

    return result


def _parse_batch_response(content, expected_count):
    """解析 AI 批量翻译返回：优先 JSON 字典精确按键映射，回退到行号解析"""
    obj = _extract_json_object(content)
    if obj is not None:
        out = []
        for j in range(expected_count):
            val = obj.get(str(j))
            if val is None:
                val = obj.get(str(j + 1))
            out.append(str(val).strip() if val is not None else '')
        if any(out):
            return out

    # 回退：按行号或纯行解析
    translated = []
    for line in content.split('\n'):
        line = line.strip()
        if not line:
            continue
        m = re.match(r'^\s*(\d+)[.)\]:\s-]\s*(.*)', line)
        if m:
            translated.append(m.group(2).strip())
        elif not line.startswith(('```', 'Translation', '翻译', '{', '}')):
            translated.append(line)

    while len(translated) < expected_count:
        translated.append('')
    return translated[:expected_count]


PROVIDERS = {
    'ai': {
        'name': 'AI 翻译', 'func': translate_ai, 'needs_key': True,
        'desc': '推荐：支持百炼 / DeepSeek / 豆包 / OpenAI / OpenRouter / OpenCode / Gemini / Grok / Ollama，懂游戏语境与术语词典',
    },
    'baidu': {
        'name': '百度翻译', 'func': translate_baidu, 'needs_key': True,
        'desc': '国内速度快，需注册 AppID/密钥，免费额度 1万字符/月',
    },
    'youdao': {
        'name': '有道翻译', 'func': translate_youdao, 'needs_key': True,
        'desc': '国内稳定，免费额度 48万字符/月，需注册 AppID/密钥',
    },
    'deepl': {
        'name': 'DeepL', 'func': translate_deepl, 'needs_key': True,
        'desc': '翻译质量高，需注册 API Key，免费 50万字符/月',
    },
    'mymemory': {
        'name': 'MyMemory 免费', 'func': translate_mymemory, 'needs_key': False,
        'desc': '无需配置即用（匿名 5,000 字符/天，填邮箱可免费升至 50,000 字符/天）',
    },
    'google_free': {
        'name': 'Google 免费（需代理）', 'func': translate_google_free, 'needs_key': False,
        'desc': '翻译质量好，但国内不可用，需自备代理',
    },
}


# ============================================================
# 翻译核心
# ============================================================

_translate_cache = {}
translate_pool = ThreadPoolExecutor(max_workers=32)
_MAX_CACHE_SIZE = 2000


def get_translate_pool():
    """获取共享翻译线程池；若曾被关闭则透明重建"""
    global translate_pool
    if getattr(translate_pool, '_shutdown', False):
        translate_pool = ThreadPoolExecutor(max_workers=32)
    return translate_pool


def is_target_language(text, lang):
    patterns = {
        'en': [r'[a-zA-Z]'],
        # 日文包含平假名、片假名、半角片假名以及汉字
        'ja': [r'[\u3040-\u309F\u30A0-\u30FF\u31F0-\u31FF\uFF65-\uFF9F\u4E00-\u9FFF\u3400-\u4DBF]'],
        'ko': [r'[\uAC00-\uD7AF\u1100-\u11FF]'],
        'zh-CN': [r'[\u4E00-\u9FFF]'],
        'fr': [r'[a-zA-Z]'],
        'de': [r'[a-zA-Z]'],
        'es': [r'[a-zA-Z]'],
    }.get(lang, [])
    if not patterns:
        return True
    return bool(re.search('|'.join(patterns), text))


def _normalize_text(text):
    if not text:
        return ''
    t = text.strip()
    t = re.sub(r'\s+', ' ', t)
    return t


def _cache_key(text, src, dest):
    return f"{src}|{dest}|{_normalize_text(text)}"


def split_sentences(text, max_len=480):
    """长文本按句末标点拆分，支持中/日/英混排"""
    if not text or len(text) <= max_len:
        return [text] if text else []

    parts = re.split(r'(?<=[.!?。！？；;])\s+', text)
    parts = [p for p in parts if p.strip()]
    result = []
    for p in parts:
        if len(p) <= max_len:
            result.append(p)
        else:
            if ' ' in p:
                words = p.split()
                cur = ''
                for w in words:
                    if len(cur) + len(w) + 1 <= max_len:
                        cur = (cur + ' ' + w).strip()
                    else:
                        if cur:
                            result.append(cur)
                        cur = w
                if cur:
                    result.append(cur)
            else:
                i = 0
                while i < len(p):
                    end = min(i + max_len, len(p))
                    if end < len(p):
                        for j in range(end, max(i + max_len // 2, i + 1), -1):
                            if j < len(p) and p[j - 1] in '。！？；.!?;':
                                end = j
                                break
                    result.append(p[i:end])
                    i = end
    return [r for r in result if r]


def translate_one(text, src='ja', dest='zh-CN', provider=None):
    """翻译单条文本，带术语精确命中、内存缓存和长句拆分"""
    if not text or not text.strip():
        return text

    exact = lookup_glossary_exact(text)
    if exact is not None:
        return exact

    key = _cache_key(text, src, dest)
    if key in _translate_cache:
        return _translate_cache[key]

    sentences = split_sentences(text, max_len=480)
    if not sentences:
        return text

    provider_key = provider or config.get('translation_source', 'mymemory')

    if provider_key == 'ai':
        ai_cfg = config.get('ai', {})
        api_key = ai_cfg.get('api_key', '')
        base_url = ai_cfg.get('base_url', '')
        model = ai_cfg.get('model', '')
        is_local = 'localhost' in base_url or '127.0.0.1' in base_url
        if model and (api_key or is_local):
            translated_parts = []
            for s in sentences:
                r = translate_ai(s, src, dest, api_key=api_key, base_url=base_url, model=model)
                if not r:
                    r = translate_mymemory(s, src, dest) or s
                translated_parts.append(r)
        else:
            translated_parts = [_translate_single_sentence(s, src, dest, 'mymemory') for s in sentences]

    elif provider_key in ('baidu', 'youdao', 'deepl'):
        translated_parts = [_translate_single_sentence(s, src, dest, provider_key) for s in sentences]

    else:
        from concurrent.futures import ThreadPoolExecutor as _TPE
        _sent_pool = _TPE(max_workers=min(2, len(sentences)))
        try:
            futs = [
                (i, s, _sent_pool.submit(_translate_single_sentence, s, src, dest, provider_key))
                for i, s in enumerate(sentences)
            ]
            translated_parts = [None] * len(sentences)
            for i, s, fut in futs:
                try:
                    translated_parts[i] = fut.result(timeout=15)
                except Exception:
                    translated_parts[i] = s
        finally:
            _sent_pool.shutdown(wait=False)

    sep = '' if dest == 'zh-CN' else ' '
    final = sep.join(translated_parts) if len(translated_parts) > 1 else translated_parts[0]

    if len(_translate_cache) > _MAX_CACHE_SIZE:
        keys = list(_translate_cache.keys())
        for k in keys[:len(keys) // 2]:
            del _translate_cache[k]
    _translate_cache[key] = final
    return final


def _translate_single_sentence(sentence, src, dest, provider_key):
    """翻译单个句子，带回退逻辑"""
    prov = PROVIDERS.get(provider_key, PROVIDERS['mymemory'])
    func = prov['func']

    if provider_key == 'baidu':
        appid = config.get('baidu', {}).get('appid', '')
        secret = config.get('baidu', {}).get('secret', '')
        r = func(sentence, src, dest, appid=appid, secret=secret) if (appid and secret) else None
    elif provider_key == 'youdao':
        youdao_cfg = config.get('youdao', {})
        appid = youdao_cfg.get('appid', '')
        secret = youdao_cfg.get('secret', '')
        r = func(sentence, src, dest, appid=appid, secret=secret) if (appid and secret) else None
    elif provider_key == 'deepl':
        api_key = config.get('deepl', {}).get('api_key', '')
        r = func(sentence, src, dest, api_key=api_key) if api_key else None
    else:
        r = func(sentence, src, dest)

    if not r and provider_key != 'mymemory':
        r = translate_mymemory(sentence, src, dest)
    if not r:
        r = sentence
    return r
