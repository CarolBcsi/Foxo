"""专属游戏词库包双轨制作引擎（内置百炼 Qwen / DeepSeek 联网生成 + AI 编程工具 Skill 提示词与导入校验）"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import threading
from urllib.parse import urlparse

from foxo.config import BUNDLE_DIR, SKILLS_DIR
from foxo.game_pack import (
    PACKS_DIR,
    _RE_PLACEHOLDER,
    extract_number_template,
    normalize_for_match,
    pack_manager,
)
from foxo.i18n import tr
from foxo.translation import (
    _extract_json_object,
    _register_active_response,
    _session,
    _unregister_active_response,
)

ALLOWED_ENTRY_CATEGORIES = (
    'ui',
    'system',
    'story',
    'location',
    'character',
    'dialogue',
    'skill',
    'anima',
    'equipment',
    'item',
    'gift',
    'dish',
    'kibo',
    'saddle',
    'tool',
    'other',
)

GAME_ARCHETYPES = ('vn_gal', 'rpg_action', 'slg_strategy', 'other')

_VN_GENRE_KEYWORDS = (
    'galgame', 'gal', 'visual novel', 'ビジュアルノベル', 'ノベル', 'adv',
    'アドベンチャー', '乙女', '恋爱', '文字冒险', '视觉小说', '美少女', 'eroge', '恋愛',
)
_SLG_GENRE_KEYWORDS = (
    'slg', '策略', '战棋', 'シミュレーション', 'simulation', '模拟经营',
    'rts', '塔防', '战略', 'strategy', '4x', '卡牌构筑', 'deckbuilder',
)
_RPG_GENRE_KEYWORDS = (
    'rpg', 'arpg', 'jrpg', 'アクション', 'action', '动作', '养成', '育成',
    '抽卡', 'gacha', 'roguelike', '肉鸽', '狩猎', 'mmo', '卡牌', '格斗',
)


def _infer_game_archetype(raw_archetype: str = '', genre: str = '') -> str:
    """根据 Stage 1 探测结果或游戏类型文本推断游戏品类，用于差异化词库生成"""
    arch = str(raw_archetype or '').strip().lower()
    if arch in GAME_ARCHETYPES:
        return arch
    g = str(genre or '').strip().lower()
    if g:
        if any(k in g for k in _VN_GENRE_KEYWORDS):
            return 'vn_gal'
        if any(k in g for k in _SLG_GENRE_KEYWORDS):
            return 'slg_strategy'
        if any(k in g for k in _RPG_GENRE_KEYWORDS):
            return 'rpg_action'
    return 'other'

BUILTIN_PROTECTED_PACK_IDS = frozenset({'azur_promilia'})
PACK_ORIGIN_OFFICIAL = 'official'
PACK_ORIGIN_PERSONAL = 'personal'
_RESERVED_PACK_IDS = frozenset({'none', '__global__', 'con', 'prn', 'aux', 'nul'})
_SAFE_PACK_ID_RE = re.compile(r'^[a-z0-9][a-z0-9_-]{0,127}$')


def is_ai_update_allowed(pack_id: str) -> bool:
    """判断词库包是否允许使用 AI 联网更新（官方词库将自动派生为个人版副本）"""
    pid = str(pack_id or '').strip()
    return bool(pid) and pid not in _RESERVED_PACK_IDS


def is_official_pack(pack_id: str, meta: dict | None = None) -> bool:
    """判断词库包是否为官方词库（内置受保护包或 meta.origin 为 official）"""
    pid = str(pack_id or '').strip()
    if pid in BUILTIN_PROTECTED_PACK_IDS:
        return True
    origin = str((meta or {}).get('origin') or '').strip().lower()
    return origin == PACK_ORIGIN_OFFICIAL


def should_fork_on_ai_update(pack_id: str, meta: dict | None = None) -> bool:
    """判断 AI 补全时是否应派生为新的个人版副本而不覆盖原包"""
    return is_official_pack(pack_id, meta)


def resolve_fork_pack_identity(
    source_pack_id: str,
    source_name: str,
    existing_ids=None,
    packs_dir: str | None = None,
) -> tuple[str, str]:
    """为从官方词库派生的个人副本生成不冲突的 (pack_id, display_name)"""
    base_pid = str(source_pack_id or '').strip()
    base_name = str(source_name or base_pid).strip() or base_pid
    taken = {str(x).strip() for x in (existing_ids or ()) if str(x or '').strip()}
    target_dir = packs_dir or PACKS_DIR
    if target_dir and os.path.isdir(target_dir):
        try:
            for fname in os.listdir(target_dir):
                if fname.endswith('.json') and os.path.isfile(os.path.join(target_dir, fname)):
                    taken.add(os.path.splitext(fname)[0])
        except OSError:
            pass

    cand_id = f'{base_pid}_personal'
    cand_name = f'{base_name}（个人版）'
    if cand_id not in taken:
        return cand_id, cand_name
    n = 2
    while True:
        cand_id = f'{base_pid}_personal_{n}'
        cand_name = f'{base_name}（个人版 {n}）'
        if cand_id not in taken:
            return cand_id, cand_name
        n += 1

_BAILIAN_HOST_KEYWORDS = (
    'dashscope.aliyuncs.com',
    'dashscope-intl.aliyuncs.com',
    'dashscope-us.aliyuncs.com',
)
_DEEPSEEK_HOST_KEYWORDS = ('api.deepseek.com',)


def _build_chat_completions_url(base_url: str) -> str:
    url = str(base_url or '').strip().rstrip('/')
    if not url:
        return ''
    if url.endswith('/chat/completions'):
        return url
    return url + '/chat/completions'


def resolve_pack_builder_provider(ai_cfg=None, translation_source=None) -> dict:
    """校验当前配置是否满足软件内制作词库包要求（仅允许阿里云百炼 Qwen 与 DeepSeek）"""
    if translation_source is None or ai_cfg is None:
        from foxo.config import config as _cfg
        if translation_source is None:
            translation_source = _cfg.get('translation_source', 'ai')
        if ai_cfg is None:
            ai_cfg = _cfg.get('ai') or {}

    src = str(translation_source or '').strip().lower()
    cfg = ai_cfg if isinstance(ai_cfg, dict) else {}
    base_url = str(cfg.get('base_url') or '').strip()
    api_key = str(cfg.get('api_key') or '').strip()
    configured_model = str(cfg.get('model') or '').strip()

    result = {
        'supported': False,
        'provider': '',
        'provider_label': '',
        'base_url': base_url,
        'api_key': api_key,
        'model': configured_model,
        'configured_model': configured_model,
        'borrowed_model': False,
        'reason': '',
    }

    if src != 'ai':
        result['reason'] = tr(
            '当前翻译源不是 AI 接口。软件内制作专属词库仅支持阿里云百炼（Qwen）与 DeepSeek，请先切换并配置翻译源，或改用「AI 编程工具制作」。'
        )
        return result

    host = ''
    try:
        host = (urlparse(base_url).hostname or '').lower()
    except Exception:
        host = ''

    provider = ''
    provider_label = ''
    if any(k in host for k in _BAILIAN_HOST_KEYWORDS):
        provider = 'qwen'
        provider_label = tr('阿里云百炼 (Qwen)')
    elif any(k in host for k in _DEEPSEEK_HOST_KEYWORDS):
        provider = 'deepseek'
        provider_label = 'DeepSeek'
    else:
        result['reason'] = tr(
            '软件内制作专属词库仅支持阿里云百炼（Qwen）与 DeepSeek 官方接口；当前接口地址不受支持，可前往「翻译源」切换或改用「AI 编程工具制作」。'
        )
        return result

    if not api_key:
        result['provider'] = provider
        result['provider_label'] = provider_label
        result['reason'] = tr(
            '尚未填写 {provider} 的 API Key，请先在「翻译源」页面填写后再制作，或改用「AI 编程工具制作」。',
            provider=provider_label,
        )
        return result

    effective_model = configured_model
    borrowed = False
    if provider == 'qwen':
        if not effective_model:
            effective_model = 'qwen-flash'
        elif effective_model.lower().startswith('qwen-mt'):
            effective_model = 'qwen-flash'
            borrowed = True
    elif provider == 'deepseek':
        if not effective_model:
            effective_model = 'deepseek-flash'

    result.update({
        'supported': True,
        'provider': provider,
        'provider_label': provider_label,
        'model': effective_model,
        'borrowed_model': borrowed,
        'reason': (
            tr(
                '当前翻译模型 {orig} 为专用翻译模型，制作词库将临时借用同账号的 {eff}（不改动日常翻译配置）。',
                orig=configured_model,
                eff=effective_model,
            )
            if borrowed else ''
        ),
    })
    return result


def apply_web_search_options(payload: dict, provider: str, enable_search: bool = True) -> dict:
    """按厂商协议向请求体注入官方联网搜索与低延迟思考控制参数"""
    model_l = str(payload.get('model') or '').lower()
    prov = str(provider or '').lower()

    if prov == 'deepseek':
        if 'reasoner' not in model_l:
            payload['thinking'] = {'type': 'disabled'}
        if enable_search:
            payload['tools'] = [
                {'type': 'deepseek_web_search', 'name': 'deepseek_web_search'},
                {'type': 'deepseek_read_url', 'name': 'deepseek_read_url'},
            ]
    elif prov == 'qwen':
        payload['enable_thinking'] = False
        if enable_search:
            payload['enable_search'] = True
            payload['search_options'] = {
                'search_strategy': 'turbo',
                'forced_search': True,
            }
    return payload


def _estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, int(len(text) * 0.65))


def _strip_unsupported_params(payload: dict, err_text: str) -> bool:
    """HTTP 400 参数不兼容时按报错关键词剥离扩展字段，返回是否有字段被移除"""
    low = (err_text or '').lower()
    removed = False
    for key in ('tools', 'search_options', 'enable_search', 'thinking', 'enable_thinking', 'response_format'):
        if key not in payload:
            continue
        if key in low or 'search' in low or 'tool' in low or 'thinking' in low or 'response_format' in low:
            payload.pop(key, None)
            removed = True
    if not removed:
        for key in ('tools', 'search_options', 'enable_search', 'response_format'):
            if key in payload:
                payload.pop(key, None)
                removed = True
    return removed


def _call_builder_api(
    provider_info: dict,
    system_prompt: str,
    user_prompt: str,
    enable_search: bool = True,
    max_tokens: int = 4096,
    cancel_event: threading.Event = None,
    timeout=(15, 90),
):
    """向百炼/DeepSeek 发送单阶段结构化 JSON 请求，返回 (parsed_dict, usage_dict)"""
    if cancel_event is not None and cancel_event.is_set():
        raise InterruptedError('cancelled')

    url = _build_chat_completions_url(provider_info.get('base_url', ''))
    headers = {
        'Authorization': f"Bearer {provider_info.get('api_key', '')}",
        'Content-Type': 'application/json',
    }
    payload = {
        'model': provider_info.get('model', ''),
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt},
        ],
        'temperature': 0.2,
        'max_tokens': int(max_tokens),
    }
    if not enable_search:
        payload['response_format'] = {'type': 'json_object'}
    apply_web_search_options(payload, provider_info.get('provider', ''), enable_search=enable_search)

    last_err = ''
    for attempt in range(2):
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError('cancelled')
        resp = None
        try:
            resp = _session.post(url, headers=headers, json=payload, timeout=timeout)
            _register_active_response(cancel_event, resp)
            status = getattr(resp, 'status_code', 0)
            if status == 400 and attempt == 0:
                body_txt = getattr(resp, 'text', '') or ''
                if _strip_unsupported_params(payload, body_txt):
                    continue
            if status >= 400:
                body_txt = (getattr(resp, 'text', '') or '')[:240]
                raise RuntimeError(f'HTTP {status}: {body_txt}')
            data = resp.json()
        except InterruptedError:
            raise
        except Exception as e:
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError('cancelled')
            last_err = str(e)
            if attempt == 0 and '400' in last_err and _strip_unsupported_params(payload, last_err):
                continue
            raise RuntimeError(last_err) from e
        finally:
            _unregister_active_response(cancel_event, resp)
            if resp is not None:
                try:
                    resp.close()
                except Exception:
                    pass

        choices = data.get('choices') if isinstance(data, dict) else None
        content = ''
        if isinstance(choices, list) and choices:
            msg = choices[0].get('message') if isinstance(choices[0], dict) else None
            if isinstance(msg, dict):
                content = str(msg.get('content') or '')

        usage_raw = data.get('usage') if isinstance(data, dict) else None
        if isinstance(usage_raw, dict) and (usage_raw.get('total_tokens') or usage_raw.get('prompt_tokens')):
            pt = int(usage_raw.get('prompt_tokens') or 0)
            ct = int(usage_raw.get('completion_tokens') or 0)
            tt = int(usage_raw.get('total_tokens') or (pt + ct))
        else:
            pt = _estimate_tokens(system_prompt + user_prompt)
            ct = _estimate_tokens(content)
            tt = pt + ct
        usage = {
            'prompt_tokens': pt,
            'completion_tokens': ct,
            'total_tokens': tt,
            'requests': 1,
        }

        parsed = _extract_json_object(content)
        if not isinstance(parsed, dict):
            raise RuntimeError(tr('模型返回内容无法解析为有效 JSON，请稍后重试或切换模型。'))
        return parsed, usage

    raise RuntimeError(last_err or tr('API 请求失败'))


def slugify_pack_id(game_name: str, suggested_id: str = '', existing_ids=None) -> str:
    """生成合法的词库包文件名 ID（小写字母、数字、下划线）"""
    existing = set(existing_ids or ())
    candidates = [suggested_id, game_name]
    slug = ''
    for raw in candidates:
        s = str(raw or '').strip().lower()
        if not s:
            continue
        cleaned = re.sub(r'[^a-z0-9]+', '_', s).strip('_')
        if cleaned and len(cleaned) >= 2:
            slug = cleaned[:40].strip('_')
            break
    if not slug or slug in _RESERVED_PACK_IDS:
        seed = str(game_name or suggested_id or 'custom_game').strip()
        digest = hashlib.md5(seed.encode('utf-8')).hexdigest()[:8]
        slug = f'game_{digest}'
    if slug in _RESERVED_PACK_IDS:
        slug = f'{slug}_pack'
    base = slug
    idx = 2
    while slug in existing:
        slug = f'{base}_{idx}'
        idx += 1
    return slug


def validate_and_normalize_pack_data(
    raw_data,
    fallback_name: str = '',
    fallback_id: str = '',
    src_lang: str = 'ja',
    dest_lang: str = 'zh-CN',
):
    """校验并规范化词库包字典或 JSON 文本，返回 (normalized_dict, warnings)"""
    warnings = []
    data = raw_data
    if isinstance(raw_data, str):
        parsed = _extract_json_object(raw_data)
        if not isinstance(parsed, dict):
            try:
                parsed = json.loads(raw_data.strip())
            except Exception as e:
                raise ValueError(tr('无法解析 JSON 内容：{err}', err=str(e))) from e
        data = parsed

    if not isinstance(data, dict):
        raise ValueError(tr('词库包根节点必须是 JSON 对象（包含 meta / terms / entries）。'))

    raw_meta = data.get('meta') if isinstance(data.get('meta'), dict) else {}
    display_name = str(raw_meta.get('name') or fallback_name or '').strip()
    raw_id = str(raw_meta.get('id') or fallback_id or '').strip()
    pack_id = slugify_pack_id(display_name or raw_id, suggested_id=raw_id)
    if not display_name:
        display_name = pack_id

    meta = {
        'id': pack_id,
        'name': display_name,
        'src_lang': str(raw_meta.get('src_lang') or src_lang or 'ja').strip(),
        'dest_lang': str(raw_meta.get('dest_lang') or dest_lang or 'zh-CN').strip(),
        'version': str(raw_meta.get('version') or '1.0.0').strip(),
        'source': str(raw_meta.get('source') or '').strip(),
        'description': str(raw_meta.get('description') or '').strip(),
        'updated_at': str(raw_meta.get('updated_at') or datetime.date.today().isoformat()).strip(),
    }
    raw_arch = str(raw_meta.get('archetype') or '').strip().lower()
    if raw_arch in GAME_ARCHETYPES:
        meta['archetype'] = raw_arch
    raw_origin = str(raw_meta.get('origin') or '').strip().lower()
    if raw_origin in (PACK_ORIGIN_OFFICIAL, PACK_ORIGIN_PERSONAL):
        meta['origin'] = raw_origin
    raw_forked_from = str(raw_meta.get('forked_from') or '').strip()
    if raw_forked_from:
        meta['forked_from'] = raw_forked_from

    terms = {}
    raw_terms = data.get('terms')
    if isinstance(raw_terms, dict):
        for k, v in raw_terms.items():
            ks = str(k or '').strip()
            vs = str(v or '').strip()
            if not ks or not vs:
                continue
            if len(ks) > 60 or len(vs) > 80:
                warnings.append(tr('跳过过长术语：{k}', k=ks[:24]))
                continue
            if ks == vs:
                continue
            terms[ks] = vs

    entries = []
    seen_src = set()
    raw_entries = data.get('entries')
    if isinstance(raw_entries, list):
        for item in raw_entries:
            if not isinstance(item, dict):
                continue
            src = str(item.get('src') or item.get('jp') or item.get('original') or '').strip()
            dst = str(item.get('dst') or item.get('zh') or item.get('translated') or '').strip()
            if not src or not dst or src == dst:
                continue
            cat = str(item.get('category') or 'ui').strip().lower()
            if cat not in ALLOWED_ENTRY_CATEGORIES:
                cat = 'ui'
            title = str(item.get('title') or '').strip()
            enabled = bool(item.get('enabled', True))

            src_placeholders = [int(m) for m in _RE_PLACEHOLDER.findall(src)]
            dst_placeholders = [int(m) for m in _RE_PLACEHOLDER.findall(dst)]
            if src_placeholders or dst_placeholders:
                _, src_nums = extract_number_template(src)
                expected_n = max(len(src_placeholders), len(src_nums))
                if dst_placeholders and (expected_n == 0 or max(dst_placeholders) >= expected_n):
                    warnings.append(tr('跳过占位符不匹配词条：{s}', s=src[:24]))
                    continue

            norm_key = normalize_for_match(src) or src
            if norm_key in seen_src:
                continue
            seen_src.add(norm_key)
            entry_obj = {
                'category': cat,
                'title': title,
                'src': src,
                'dst': dst,
                'enabled': enabled,
            }
            entries.append(entry_obj)

    if not terms and not entries:
        raise ValueError(tr('词库包中未包含有效的 terms 或 entries 词条。'))

    return {'meta': meta, 'terms': terms, 'entries': entries}, warnings


def save_pack_data(
    pack_data: dict,
    packs_dir: str = None,
    merge_existing: bool = True,
    preserve_id: bool = False,
):
    """原子保存词库包 JSON 到 packs_dir，可选与既有同名词库包增量合并"""
    target_dir = packs_dir or PACKS_DIR
    os.makedirs(target_dir, exist_ok=True)

    meta = pack_data.get('meta') or {}
    raw_id = str(meta.get('id') or '').strip()
    keep_exact_id = preserve_id or bool(str(meta.get('forked_from') or '').strip())
    if keep_exact_id and _SAFE_PACK_ID_RE.match(raw_id) and raw_id not in _RESERVED_PACK_IDS:
        pack_id = raw_id
    else:
        pack_id = slugify_pack_id(meta.get('name', ''), suggested_id=raw_id)
    meta['id'] = pack_id
    fpath = os.path.join(target_dir, f'{pack_id}.json')

    final_data = {
        'meta': dict(meta),
        'terms': dict(pack_data.get('terms') or {}),
        'entries': list(pack_data.get('entries') or []),
    }

    if merge_existing and os.path.isfile(fpath):
        try:
            with open(fpath, 'r', encoding='utf-8-sig') as f:
                existing = json.load(f)
            if isinstance(existing, dict):
                old_meta = existing.get('meta') if isinstance(existing.get('meta'), dict) else {}
                merged_meta = dict(old_meta)
                for k, v in final_data['meta'].items():
                    if v:
                        merged_meta[k] = v
                merged_meta['id'] = pack_id
                merged_meta['updated_at'] = datetime.date.today().isoformat()

                merged_terms = dict(existing.get('terms') or {})
                for k, v in final_data['terms'].items():
                    if k not in merged_terms or not merged_terms[k]:
                        merged_terms[k] = v

                old_entries = existing.get('entries') if isinstance(existing.get('entries'), list) else []
                merged_entries = list(old_entries)
                existing_keys = {
                    (normalize_for_match(e.get('src', '')) or (e.get('src') or '').strip())
                    for e in old_entries
                    if isinstance(e, dict) and (e.get('src') or '').strip()
                }
                for e in final_data['entries']:
                    k = normalize_for_match(e.get('src', '')) or (e.get('src') or '').strip()
                    if k and k not in existing_keys:
                        merged_entries.append(e)
                        existing_keys.add(k)

                final_data = {
                    'meta': merged_meta,
                    'terms': merged_terms,
                    'entries': merged_entries,
                }
        except Exception:
            pass

    tmp_path = fpath + '.tmp'
    with open(tmp_path, 'w', encoding='utf-8') as f:
        json.dump(final_data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, fpath)

    return pack_id, fpath, len(final_data['terms']), len(final_data['entries'])


def _merge_usage(total_usage: dict, delta: dict):
    total_usage['prompt_tokens'] += int(delta.get('prompt_tokens') or 0)
    total_usage['completion_tokens'] += int(delta.get('completion_tokens') or 0)
    total_usage['total_tokens'] += int(delta.get('total_tokens') or 0)
    total_usage['requests'] += int(delta.get('requests') or 0)


def build_game_pack_with_ai(
    game_name: str,
    ai_cfg: dict = None,
    translation_source: str = None,
    tier: str = 'standard',
    enable_search: bool = True,
    reference_text: str = '',
    src_lang: str = 'ja',
    dest_lang: str = 'zh-CN',
    packs_dir: str = None,
    merge_existing: bool = True,
    cancel_event: threading.Event = None,
    on_progress=None,
) -> dict:
    """使用阿里云百炼（Qwen）或 DeepSeek 多阶段联网制作专属游戏词库包"""
    gname = str(game_name or '').strip()
    if not gname:
        raise ValueError(tr('请先输入要翻译的游戏名称。'))

    prov = resolve_pack_builder_provider(ai_cfg=ai_cfg, translation_source=translation_source)
    if not prov['supported']:
        raise ValueError(prov['reason'])

    tier_key = 'standard' if str(tier or '').strip().lower() == 'standard' else 'core'
    total_steps = 4 if tier_key == 'standard' else 3
    ref_snippet = str(reference_text or '').strip()[:6000]
    usage = {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0, 'requests': 0}

    def _emit(step_idx: int, msg: str):
        if callable(on_progress):
            try:
                on_progress(step_idx, total_steps, msg, dict(usage))
            except Exception:
                pass

    # Stage 1: 游戏信息探测与熟悉度评估
    _emit(1, tr('正在识别游戏信息与检索官方译名来源...'))
    sys_s1 = (
        'You are a Japanese-to-Simplified-Chinese game localization researcher building a Foxo game pack. '
        'Return ONLY a strict JSON object with no extra commentary.'
    )
    user_s1 = (
        f'Game: {gname}\n'
        f'Pair: {src_lang} -> {dest_lang}\n'
        + (f'Reference:\n{ref_snippet}\n' if ref_snippet else '')
        + 'Search and verify this game. Return ONLY this JSON object:\n'
        '{\n'
        '  "jp_title": "Original Japanese title",\n'
        '  "zh_title": "Official or widely accepted Simplified Chinese title",\n'
        '  "suggested_id": "lowercase_ascii_snake_case_id e.g. umamusume",\n'
        '  "genre": "Game genre",\n'
        '  "archetype": "vn_gal | rpg_action | slg_strategy | other (vn_gal=galgame/VN/ADV; rpg_action=RPG/action/gacha/raising; slg_strategy=SLG/tactics/sim; other=rhythm/shooter/puzzle/etc.)",\n'
        '  "familiarity": "high | medium | low",\n'
        '  "sources": ["Main official/Wiki URLs"],\n'
        '  "description": "One-sentence Simplified Chinese summary"\n'
        '}'
    )
    try:
        s1_data, u1 = _call_builder_api(
            prov, sys_s1, user_s1,
            enable_search=enable_search, max_tokens=1024, cancel_event=cancel_event,
        )
    except InterruptedError:
        return {'cancelled': True, 'partial_pack': None, 'usage': usage}
    _merge_usage(usage, u1)

    jp_title = str(s1_data.get('jp_title') or gname).strip()
    zh_title = str(s1_data.get('zh_title') or gname).strip()
    display_name = zh_title if jp_title == zh_title else f'{zh_title} ({jp_title})'
    suggested_id = str(s1_data.get('suggested_id') or '').strip()
    genre = str(s1_data.get('genre') or '').strip()
    archetype = _infer_game_archetype(s1_data.get('archetype', ''), genre)
    familiarity = str(s1_data.get('familiarity') or 'medium').strip().lower()
    if familiarity not in ('high', 'medium', 'low'):
        familiarity = 'medium'
    sources_raw = s1_data.get('sources')
    sources_str = ' | '.join(str(s).strip() for s in sources_raw if str(s).strip()) if isinstance(sources_raw, list) else str(sources_raw or '').strip()
    description = str(s1_data.get('description') or tr('{name} 专属游戏词库包', name=zh_title)).strip()

    pack_id = slugify_pack_id(zh_title, suggested_id=suggested_id)
    accumulated_terms = {}
    accumulated_entries = []

    def _build_partial_result():
        if not accumulated_terms and not accumulated_entries:
            return None
        raw_partial = {
            'meta': {
                'id': pack_id,
                'name': display_name,
                'src_lang': src_lang,
                'dest_lang': dest_lang,
                'version': '1.0.0',
                'archetype': archetype,
                'source': sources_str,
                'description': description,
                'origin': PACK_ORIGIN_PERSONAL,
            },
            'terms': accumulated_terms,
            'entries': accumulated_entries,
        }
        norm_partial, _ = validate_and_normalize_pack_data(
            raw_partial, fallback_name=display_name, fallback_id=pack_id,
            src_lang=src_lang, dest_lang=dest_lang,
        )
        return norm_partial

    # Stage 2: 按游戏品类生成核心专有名词 terms（供 AI Prompt Cache 前缀注入）
    _emit(2, tr('正在生成核心专有名词术语表...'))
    term_target = '80-140' if tier_key == 'standard' else '50-100'
    if archetype == 'vn_gal':
        sys_s2 = (
            'You are a JP-to-ZH-CN visual novel / galgame localization expert building Foxo Game Pack terms. '
            'Focus on character names, nicknames, honorifics, schools, clubs, locations, and story lore. '
            'Do not invent combat stats, equipment, or currencies. Return ONLY strict JSON.'
        )
        s2_rules = (
            '1. Focus on character full/short names, nicknames/honorifics, schools/orgs/locations, lore terms, and catchphrases.\n'
            '2. This is a visual novel / galgame / ADV: do not invent combat stats, equipment, or currencies.\n'
            '3. Keep terms short (no full dialogue lines). Use official/accepted Simplified Chinese names; omit uncertain items.'
        )
    elif archetype == 'slg_strategy':
        sys_s2 = (
            'You are a JP-to-ZH-CN strategy/SLG localization expert building Foxo Game Pack terms. '
            'Focus on factions, units, buildings, tech, policies, resources, and core mechanics. Return ONLY strict JSON.'
        )
        s2_rules = (
            '1. Focus on factions, units, buildings, tech/policies, resources, and core system terms.\n'
            '2. No long descriptions in terms.\n'
            '3. Use official/Wiki Simplified Chinese names; omit uncertain items.'
        )
    elif archetype == 'other':
        sys_s2 = (
            'You are a JP-to-ZH-CN game localization expert building Foxo Game Pack terms. '
            'Include only verified proper nouns and core gameplay terms that actually exist in this game. '
            'Do not invent RPG equipment or skill terms. Return ONLY strict JSON.'
        )
        s2_rules = (
            '1. Include only real core characters, world/location names, mode/difficulty/judgment and gameplay proper nouns.\n'
            '2. Do not invent nonexistent equipment, skills, or stats; no long sentences in terms.\n'
            '3. Use official/Wiki Simplified Chinese names; omit uncertain items.'
        )
    else:
        sys_s2 = (
            'You are a JP-to-ZH-CN game localization expert building Foxo Game Pack terms. '
            'Include only verified proper nouns (characters, lore, stats, combat mechanics, currencies). '
            'Never put long skill descriptions into terms. Return ONLY strict JSON.'
        )
        s2_rules = (
            '1. Include core characters, factions/locations, core gameplay mechanics, stats, rarities, and currencies.\n'
            '2. Do not put long skill descriptions into terms.\n'
            '3. Use official/Wiki Simplified Chinese names; omit uncertain items.'
        )

    user_s2 = (
        f'Game: {display_name} (JP: {jp_title}, Genre: {genre or archetype})\n'
        f'Target: {term_target} verified proper nouns.\n'
        + (f'Reference:\n{ref_snippet}\n' if ref_snippet else '')
        + 'Return ONLY JSON: {"terms": {"Japanese term": "Simplified Chinese translation", ...}}\n'
        f'Rules:\n{s2_rules}'
    )
    try:
        s2_data, u2 = _call_builder_api(
            prov, sys_s2, user_s2,
            enable_search=enable_search, max_tokens=3072, cancel_event=cancel_event,
        )
    except InterruptedError:
        return {'cancelled': True, 'partial_pack': _build_partial_result(), 'usage': usage}
    _merge_usage(usage, u2)
    if isinstance(s2_data.get('terms'), dict):
        accumulated_terms.update(s2_data['terms'])

    # Stage 3: 按游戏品类生成高频界面 UI 与系统提示 entries
    _emit(3, tr('正在生成高频界面 UI 与基础属性直替词条...'))
    sample_terms = list(accumulated_terms.items())[:40]
    terms_hint = json.dumps(dict(sample_terms), ensure_ascii=False) if sample_terms else '{}'
    if archetype == 'vn_gal':
        sys_s3 = (
            'Build direct-replacement UI and system dialog entries for a visual novel / galgame Foxo pack. '
            'Focus on save/load, backlog, auto/skip, CG/music gallery, config, and confirm prompts. Return ONLY strict JSON.'
        )
        s3_body = (
            'Generate 40-80 high-frequency VN/galgame UI labels, menus, settings, and confirm dialogs as JSON:\n'
            '{"entries": [{"category": "ui", "title": "note", "src": "Japanese text", "dst": "Simplified Chinese"}]}\n'
            'Rules:\n'
            '1. Use category from: ui | system (save/load, quick save, backlog, gallery, auto/skip, audio/text settings, dialogs).\n'
            '2. Replace dynamic numbers with {0}, {1} with matching counts in src and dst.\n'
            '3. Do not invent nonexistent combat or equipment entries.'
        )
    elif archetype == 'slg_strategy':
        sys_s3 = (
            'Build direct-replacement UI and panel entries for a strategy/SLG Foxo pack. '
            'Use {0}, {1} for dynamic numbers. Return ONLY strict JSON.'
        )
        s3_body = (
            'Generate 40-80 high-frequency SLG/strategy UI labels, commands, diplomacy/build/turn/resource prompts as JSON:\n'
            '{"entries": [{"category": "ui", "title": "note", "src": "Japanese text", "dst": "Simplified Chinese"}]}\n'
            'Rules:\n'
            '1. Use category from: ui | system | other.\n'
            '2. Replace dynamic numbers with {0}, {1} with matching counts in src and dst.\n'
            '3. Include only verified UI and system text.'
        )
    elif archetype == 'other':
        sys_s3 = (
            'Build direct-replacement UI and system entries for a Foxo Game Pack. '
            'Use {0}, {1} for dynamic numbers if present. Return ONLY strict JSON.'
        )
        s3_body = (
            'Generate 40-80 high-frequency menus, mode labels, settings, result screens, and system prompts as JSON:\n'
            '{"entries": [{"category": "ui", "title": "note", "src": "Japanese text", "dst": "Simplified Chinese"}]}\n'
            'Rules:\n'
            '1. Use category from: ui | system | other.\n'
            '2. Replace dynamic numbers with {0}, {1} with matching counts in src and dst.\n'
            '3. Do not invent nonexistent equipment or skill entries.'
        )
    else:
        sys_s3 = (
            'Build direct-replacement UI and status entries for a Foxo Game Pack. '
            'Use {0}, {1} for dynamic numbers with matching indices. Return ONLY strict JSON.'
        )
        s3_body = (
            'Generate 40-80 high-frequency UI buttons, menu titles, stat phrases, and status prompts as JSON:\n'
            '{"entries": [{"category": "ui", "title": "note", "src": "Japanese text", "dst": "Simplified Chinese"}]}\n'
            'Rules:\n'
            '1. Use category from: ui | system | skill | equipment | item | dish | kibo.\n'
            '2. Replace dynamic numbers with {0}, {1} with matching counts in src and dst.\n'
            '3. Do not fabricate uncertain long skill descriptions.'
        )

    user_s3 = (
        f'Game: {display_name}\n'
        f'Known terms: {terms_hint}\n'
        + (f'Reference:\n{ref_snippet}\n' if ref_snippet else '')
        + s3_body
    )
    try:
        s3_data, u3 = _call_builder_api(
            prov, sys_s3, user_s3,
            enable_search=enable_search, max_tokens=3072, cancel_event=cancel_event,
        )
    except InterruptedError:
        return {'cancelled': True, 'partial_pack': _build_partial_result(), 'usage': usage}
    _merge_usage(usage, u3)
    if isinstance(s3_data.get('entries'), list):
        accumulated_entries.extend(s3_data['entries'])

    # Stage 4 (标准完整包): 按游戏品类补充深度直替 entries
    if tier_key == 'standard':
        if archetype == 'vn_gal':
            _emit(4, tr('正在补充路线 / 章节 / 场景与固定系统文案...'))
            sys_s4 = (
                'Build route titles, chapter names, recurring location labels, character profile tags, '
                'and fixed UI/choice phrases for a VN/galgame Foxo pack. '
                'Do not invent RPG skills, equipment, or combat templates. Return ONLY strict JSON.'
            )
            s4_body = (
                'Verify online and generate 30-80 real route/chapter titles, recurring location plates, character profile tags, '
                'and fixed system/choice phrases as JSON:\n'
                '{"entries": [{"category": "story", "title": "note", "src": "Japanese text", "dst": "Simplified Chinese"}]}\n'
                'Rules:\n'
                '1. Use category from: story | location | character | dialogue | system | ui.\n'
                '2. Do not invent RPG equipment, skills, or numerical combat templates.\n'
                '3. Keep all names consistent with known terms.'
            )
        elif archetype == 'slg_strategy':
            _emit(4, tr('正在补充兵种 / 建筑 / 科技与面板模板...'))
            sys_s4 = (
                'Build verified unit, building, tech, policy, and numerical panel templates for a strategy/SLG Foxo pack. '
                'Use {0}, {1} for numbers. Return ONLY strict JSON.'
            )
            s4_body = (
                'Verify online and generate 50-100 common unit/building/tech/policy names and numerical panel templates as JSON:\n'
                '{"entries": [{"category": "system", "title": "note", "src": "Japanese text", "dst": "Simplified Chinese"}]}\n'
                'Rules:\n'
                '1. Use category from: system | skill | equipment | item | other.\n'
                '2. Replace dynamic numbers (%, turns, yield) with {0}, {1} matching in src and dst.\n'
                '3. Keep all proper nouns consistent with known terms.'
            )
        elif archetype == 'other':
            _emit(4, tr('正在补充模式 / 判定 / 玩法专有固定文案...'))
            sys_s4 = (
                'Build verified recurring mode labels, stage/location names, and fixed gameplay/system entries '
                'for a Foxo Game Pack. Do not invent RPG equipment or skill templates. Return ONLY strict JSON.'
            )
            s4_body = (
                'Verify online and generate 30-80 real mode names, stage/location labels, judgment/achievement tags, or fixed prompts as JSON:\n'
                '{"entries": [{"category": "system", "title": "note", "src": "Japanese text", "dst": "Simplified Chinese"}]}\n'
                'Rules:\n'
                '1. Use category from: ui | system | story | location | other | item.\n'
                '2. Use {0}, {1} for dynamic numbers if present; do not invent nonexistent systems.\n'
                '3. Keep all proper nouns consistent with known terms.'
            )
        else:
            _emit(4, tr('正在补充常见技能 / 装备 / 道具直替模板...'))
            sys_s4 = (
                'Build verified skill, equipment, and item direct-replacement entries for a Foxo Game Pack. '
                'Use {0}, {1} for numerical values. Return ONLY strict JSON.'
            )
            s4_body = (
                'Verify online and generate 50-100 common skill/equipment/item/trait names and numerical effect templates as JSON:\n'
                '{"entries": [{"category": "skill", "title": "note", "src": "Japanese text", "dst": "Simplified Chinese"}]}\n'
                'Rules:\n'
                '1. Use category from: skill | anima | equipment | item | gift | dish | kibo | other.\n'
                '2. Replace dynamic numbers (%, sec, stacks) with {0}, {1} matching in src and dst.\n'
                '3. Keep all proper nouns consistent with known terms.'
            )

        user_s4 = (
            f'Game: {display_name}\n'
            f'Known terms: {terms_hint}\n'
            + (f'Reference:\n{ref_snippet}\n' if ref_snippet else '')
            + s4_body
        )
        try:
            s4_data, u4 = _call_builder_api(
                prov, sys_s4, user_s4,
                enable_search=enable_search, max_tokens=4096, cancel_event=cancel_event,
            )
        except InterruptedError:
            return {'cancelled': True, 'partial_pack': _build_partial_result(), 'usage': usage}
        _merge_usage(usage, u4)
        if isinstance(s4_data.get('entries'), list):
            accumulated_entries.extend(s4_data['entries'])

    raw_pack = {
        'meta': {
            'id': pack_id,
            'name': display_name,
            'src_lang': src_lang,
            'dest_lang': dest_lang,
            'version': '1.0.0',
            'archetype': archetype,
            'source': sources_str,
            'description': description,
            'origin': PACK_ORIGIN_PERSONAL,
        },
        'terms': accumulated_terms,
        'entries': accumulated_entries,
    }
    normalized, warnings = validate_and_normalize_pack_data(
        raw_pack, fallback_name=display_name, fallback_id=pack_id,
        src_lang=src_lang, dest_lang=dest_lang,
    )
    saved_id, fpath, nt, ne = save_pack_data(
        normalized, packs_dir=packs_dir, merge_existing=merge_existing,
    )
    if packs_dir is None or os.path.normcase(os.path.abspath(packs_dir)) == os.path.normcase(os.path.abspath(PACKS_DIR)):
        pack_manager.reload()

    return {
        'cancelled': False,
        'pack_id': saved_id,
        'name': normalized['meta']['name'],
        'archetype': archetype,
        'file_path': fpath,
        'terms_count': nt,
        'entries_count': ne,
        'usage': usage,
        'warnings': warnings,
        'familiarity': familiarity,
        'provider': prov['provider'],
        'model': prov['model'],
    }


def _bump_patch_version(version: str) -> str:
    """将语义版本号最后一位递增 1（如 1.0.0 -> 1.0.1），异常格式回退 1.0.1"""
    s = str(version or '').strip()
    parts = s.split('.')
    if len(parts) == 3 and all(p.isdigit() for p in parts):
        return f'{parts[0]}.{parts[1]}.{int(parts[2]) + 1}'
    if len(parts) == 2 and all(p.isdigit() for p in parts):
        return f'{parts[0]}.{parts[1]}.1'
    return '1.0.1'


def update_game_pack_with_ai(
    pack_id: str,
    ai_cfg: dict = None,
    translation_source: str = None,
    enable_search: bool = True,
    reference_text: str = '',
    packs_dir: str = None,
    cancel_event: threading.Event = None,
    on_progress=None,
) -> dict:
    """使用阿里云百炼（Qwen）或 DeepSeek 联网增量更新已有游戏词库包（保留既有词条不覆盖）"""
    pid = str(pack_id or '').strip()
    if not pid or pid in _RESERVED_PACK_IDS:
        raise ValueError(tr('未指定有效的游戏词库包。'))

    target_dir = packs_dir or PACKS_DIR
    fpath = os.path.join(target_dir, f'{pid}.json')
    if not os.path.isfile(fpath):
        raise ValueError(tr('找不到词库包文件：{fname}', fname=f'{pid}.json'))

    prov = resolve_pack_builder_provider(ai_cfg=ai_cfg, translation_source=translation_source)
    if not prov['supported']:
        raise ValueError(prov['reason'])

    with open(fpath, 'r', encoding='utf-8-sig') as f:
        existing = json.load(f)
    if not isinstance(existing, dict):
        raise ValueError(tr('词库包文件格式无效：{fname}', fname=f'{pid}.json'))

    old_meta = existing.get('meta') if isinstance(existing.get('meta'), dict) else {}
    old_terms = existing.get('terms') if isinstance(existing.get('terms'), dict) else {}
    old_entries = existing.get('entries') if isinstance(existing.get('entries'), list) else []
    old_nt = len(old_terms)
    old_ne = len(old_entries)
    is_fork = should_fork_on_ai_update(pid, old_meta)

    display_name = str(old_meta.get('name') or pid).strip()
    src_lang = str(old_meta.get('src_lang') or 'ja').strip()
    dest_lang = str(old_meta.get('dest_lang') or 'zh-CN').strip()
    old_version = str(old_meta.get('version') or '1.0.0').strip()
    old_updated_at = str(old_meta.get('updated_at') or '').strip()
    old_source = str(old_meta.get('source') or '').strip()
    old_desc = str(old_meta.get('description') or '').strip()
    archetype = _infer_game_archetype(old_meta.get('archetype', ''), old_desc)

    ref_snippet = str(reference_text or '').strip()[:6000]
    usage = {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0, 'requests': 0}
    total_steps = 3

    def _emit(step_idx: int, msg: str):
        if callable(on_progress):
            try:
                on_progress(step_idx, total_steps, msg, dict(usage))
            except Exception:
                pass

    # Stage 1: 联网检索游戏新版本更新内容
    _emit(1, tr('正在联网检索《{name}》近期更新内容与新增词条来源...', name=display_name))
    sys_s1 = (
        'You are a JP-to-ZH-CN game localization researcher performing an incremental update '
        'for an existing Foxo Game Pack. Return ONLY strict JSON.'
    )
    user_s1 = (
        f'Pack: {display_name} (id={pid}, {src_lang}->{dest_lang})\n'
        f'Last updated: {old_updated_at or "unknown"} | Existing: {old_nt} terms, {old_ne} entries\n'
        + (f'Sources: {old_source}\n' if old_source else '')
        + (f'Reference:\n{ref_snippet}\n' if ref_snippet else '')
        + 'Search recent game updates or missing verified content. Return ONLY JSON:\n'
        '{\n'
        '  "archetype": "vn_gal | rpg_action | slg_strategy | other",\n'
        '  "update_summary": "Brief summary of new characters/events/systems/content",\n'
        '  "sources": ["New Wiki or official patch-note URLs"]\n'
        '}'
    )
    try:
        s1_data, u1 = _call_builder_api(
            prov, sys_s1, user_s1,
            enable_search=enable_search, max_tokens=1024, cancel_event=cancel_event,
        )
    except InterruptedError:
        return {'cancelled': True, 'is_update': True, 'forked': is_fork, 'source_pack_id': pid, 'partial_pack': None, 'usage': usage}
    _merge_usage(usage, u1)

    if not old_meta.get('archetype'):
        archetype = _infer_game_archetype(s1_data.get('archetype', ''), old_desc)
    update_summary = str(s1_data.get('update_summary') or '').strip()
    new_sources = s1_data.get('sources')
    merged_source = old_source
    if isinstance(new_sources, list):
        existing_srcs = [s.strip() for s in old_source.split('|') if s.strip()]
        for ns in new_sources:
            ns_s = str(ns or '').strip()
            if ns_s and ns_s not in existing_srcs:
                existing_srcs.append(ns_s)
        merged_source = ' | '.join(existing_srcs)

    new_version = _bump_patch_version(old_version)
    new_terms = {}
    new_entries = []

    def _merge_fork_data(norm_delta: dict) -> dict:
        target_pid, target_name = resolve_fork_pack_identity(pid, display_name, packs_dir=target_dir)
        fork_meta = dict(old_meta)
        fork_meta.update(norm_delta['meta'])
        fork_meta['id'] = target_pid
        fork_meta['name'] = target_name
        fork_meta['origin'] = PACK_ORIGIN_PERSONAL
        fork_meta['forked_from'] = pid
        fork_meta['version'] = new_version

        merged_terms = dict(old_terms)
        for k, v in (norm_delta.get('terms') or {}).items():
            if k not in merged_terms or not merged_terms[k]:
                merged_terms[k] = v

        merged_entries = [dict(e) if isinstance(e, dict) else e for e in old_entries]
        seen_keys = {
            (normalize_for_match(e.get('src', '')) or (e.get('src') or '').strip())
            for e in old_entries
            if isinstance(e, dict) and (e.get('src') or '').strip()
        }
        for e in (norm_delta.get('entries') or []):
            k = normalize_for_match(e.get('src', '')) or (e.get('src') or '').strip()
            if k and k not in seen_keys:
                merged_entries.append(e)
                seen_keys.add(k)

        return {'meta': fork_meta, 'terms': merged_terms, 'entries': merged_entries}

    def _build_partial_update():
        if not new_terms and not new_entries:
            return None
        try:
            norm_p, _ = validate_and_normalize_pack_data(
                {
                    'meta': {
                        'id': pid,
                        'name': display_name,
                        'src_lang': src_lang,
                        'dest_lang': dest_lang,
                        'version': new_version,
                        'archetype': archetype,
                        'source': merged_source,
                        'description': old_desc,
                    },
                    'terms': new_terms,
                    'entries': new_entries,
                },
                fallback_name=display_name,
                fallback_id=pid,
                src_lang=src_lang,
                dest_lang=dest_lang,
            )
            if is_fork:
                return _merge_fork_data(norm_p)
            norm_p['meta']['id'] = pid
            return norm_p
        except ValueError:
            return None

    # Stage 2: 仅补充尚未收录的新增核心专有名词 terms
    _emit(2, tr('正在补充尚未收录的新版本核心专有名词...'))
    existing_term_keys = list(old_terms.keys())
    existing_sample = json.dumps(existing_term_keys[:120], ensure_ascii=False)
    sys_s2 = (
        'Incrementally update an existing Foxo Game Pack with newly added proper nouns only. '
        'Do not repeat existing terms. Never invent unverified terms. Return ONLY strict JSON.'
    )
    user_s2 = (
        f'Game: {display_name} (archetype={archetype})\n'
        f'Update summary: {update_summary or "Add new-version or missing core proper nouns"}\n'
        f'Existing terms sample (do not repeat): {existing_sample}\n'
        + (f'Reference:\n{ref_snippet}\n' if ref_snippet else '')
        + 'Return ONLY JSON: {"terms": {"New Japanese term": "Simplified Chinese translation", ...}}\n'
        'Rules:\n'
        '1. Output ONLY verified new characters, locations/factions, mechanics, or core proper nouns missing from the pack.\n'
        '2. If none found, return {"terms": {}}. Never fabricate.'
    )
    try:
        s2_data, u2 = _call_builder_api(
            prov, sys_s2, user_s2,
            enable_search=enable_search, max_tokens=2048, cancel_event=cancel_event,
        )
    except InterruptedError:
        return {'cancelled': True, 'is_update': True, 'forked': is_fork, 'source_pack_id': pid, 'partial_pack': _build_partial_update(), 'usage': usage}
    _merge_usage(usage, u2)
    if isinstance(s2_data.get('terms'), dict):
        for k, v in s2_data['terms'].items():
            ks = str(k or '').strip()
            vs = str(v or '').strip()
            if ks and vs and ks not in old_terms:
                new_terms[ks] = vs

    # Stage 3: 按品类补充尚未收录的新增直替 entries
    _emit(3, tr('正在补充新版本界面 / 玩法新增直替词条...'))
    existing_entry_norms = {
        (normalize_for_match(e.get('src', '')) or (e.get('src') or '').strip())
        for e in old_entries
        if isinstance(e, dict) and (e.get('src') or '').strip()
    }
    if archetype == 'vn_gal':
        s3_focus = (
            'Focus on new routes/chapters/DLC, location plates, menus, and system prompts; '
            'category in ui|system|story|location|character|dialogue. Do not invent equipment or skills.'
        )
    elif archetype == 'slg_strategy':
        s3_focus = (
            'Focus on new units/buildings/tech/policies, UI labels, and numerical panel templates ({0}, {1}); '
            'category in ui|system|skill|equipment|item|other.'
        )
    elif archetype == 'other':
        s3_focus = (
            'Focus on new modes/events UI, judgments, or fixed system prompts; '
            'category in ui|system|story|location|item|other. Do not invent nonexistent systems.'
        )
    else:
        s3_focus = (
            'Focus on new UI labels, new character skills/equipment/items/traits and numerical effect templates ({0}, {1}); '
            'category in ui|system|skill|anima|equipment|item|gift|dish|kibo|other.'
        )

    sys_s3 = (
        'Incrementally update an existing Foxo Game Pack with newly added direct-replacement entries. '
        'Output only verified new entries. Return ONLY strict JSON.'
    )
    user_s3 = (
        f'Game: {display_name} (archetype={archetype})\n'
        f'Update summary: {update_summary or "Add new-version or missing direct-replacement entries"}\n'
        + (f'Reference:\n{ref_snippet}\n' if ref_snippet else '')
        + 'Return ONLY JSON: {"entries": [{"category": "ui", "title": "note", "src": "Japanese text", "dst": "Simplified Chinese"}]}\n'
        f'Rules:\n1. {s3_focus}\n'
        '2. Match {0}, {1} placeholder counts in src and dst.\n'
        '3. If none found, return {"entries": []}. Never fabricate.'
    )
    try:
        s3_data, u3 = _call_builder_api(
            prov, sys_s3, user_s3,
            enable_search=enable_search, max_tokens=3072, cancel_event=cancel_event,
        )
    except InterruptedError:
        return {'cancelled': True, 'is_update': True, 'forked': is_fork, 'source_pack_id': pid, 'partial_pack': _build_partial_update(), 'usage': usage}
    _merge_usage(usage, u3)
    if isinstance(s3_data.get('entries'), list):
        for item in s3_data['entries']:
            if not isinstance(item, dict):
                continue
            src = str(item.get('src') or item.get('jp') or item.get('original') or '').strip()
            norm_k = normalize_for_match(src) or src
            if src and norm_k not in existing_entry_norms:
                new_entries.append(item)

    def _up_to_date_result(warn_list=None):
        return {
            'cancelled': False,
            'is_update': True,
            'up_to_date': True,
            'forked': False,
            'source_pack_id': pid,
            'pack_id': pid,
            'name': display_name,
            'version': old_version,
            'archetype': archetype,
            'file_path': fpath,
            'terms_count': old_nt,
            'entries_count': old_ne,
            'added_terms': 0,
            'added_entries': 0,
            'usage': usage,
            'warnings': list(warn_list or ()),
            'update_summary': update_summary,
            'provider': prov['provider'],
            'model': prov['model'],
        }

    if not new_terms and not new_entries:
        return _up_to_date_result()

    try:
        normalized, warnings = validate_and_normalize_pack_data(
            {
                'meta': {
                    'id': pid,
                    'name': display_name,
                    'src_lang': src_lang,
                    'dest_lang': dest_lang,
                    'version': new_version,
                    'archetype': archetype,
                    'source': merged_source,
                    'description': old_desc,
                },
                'terms': new_terms,
                'entries': new_entries,
            },
            fallback_name=display_name,
            fallback_id=pid,
            src_lang=src_lang,
            dest_lang=dest_lang,
        )
    except ValueError:
        return _up_to_date_result()

    if is_fork:
        fork_data = _merge_fork_data(normalized)
        if len(fork_data['terms']) == old_nt and len(fork_data['entries']) == old_ne:
            return _up_to_date_result(warnings)
        target_name = fork_data['meta']['name']
        saved_id, saved_path, nt, ne = save_pack_data(
            fork_data, packs_dir=packs_dir, merge_existing=False, preserve_id=True,
        )
        if packs_dir is None or os.path.normcase(os.path.abspath(target_dir)) == os.path.normcase(os.path.abspath(PACKS_DIR)):
            pack_manager.reload()
        added_t = max(0, nt - old_nt)
        added_e = max(0, ne - old_ne)
        return {
            'cancelled': False,
            'is_update': True,
            'up_to_date': False,
            'forked': True,
            'source_pack_id': pid,
            'pack_id': saved_id,
            'name': target_name,
            'version': new_version,
            'archetype': archetype,
            'file_path': saved_path,
            'terms_count': nt,
            'entries_count': ne,
            'added_terms': added_t,
            'added_entries': added_e,
            'usage': usage,
            'warnings': warnings,
            'update_summary': update_summary,
            'provider': prov['provider'],
            'model': prov['model'],
        }

    normalized['meta']['id'] = pid
    saved_id, saved_path, nt, ne = save_pack_data(
        normalized, packs_dir=packs_dir, merge_existing=True, preserve_id=True,
    )
    if packs_dir is None or os.path.normcase(os.path.abspath(target_dir)) == os.path.normcase(os.path.abspath(PACKS_DIR)):
        pack_manager.reload()

    added_t = max(0, nt - old_nt)
    added_e = max(0, ne - old_ne)
    return {
        'cancelled': False,
        'is_update': True,
        'up_to_date': (added_t == 0 and added_e == 0),
        'forked': False,
        'source_pack_id': pid,
        'pack_id': saved_id,
        'name': display_name,
        'version': new_version,
        'archetype': archetype,
        'file_path': saved_path,
        'terms_count': nt,
        'entries_count': ne,
        'added_terms': added_t,
        'added_entries': added_e,
        'usage': usage,
        'warnings': warnings,
        'update_summary': update_summary,
        'provider': prov['provider'],
        'model': prov['model'],
    }


PACK_BUILDER_SKILL_NAME = 'foxo-game-pack-builder'


def get_pack_builder_skill_path(skills_dir: str = None) -> str:
    """返回内置词库制作 Skill 文件的本机绝对路径"""
    base_dir = skills_dir or SKILLS_DIR
    return os.path.abspath(os.path.join(base_dir, PACK_BUILDER_SKILL_NAME, 'SKILL.md'))


def ensure_pack_builder_skill_file(skills_dir: str = None) -> str:
    """确保词库制作 Skill 文件已释放到目标 skills 目录，缺失时自动从内置资源复制"""
    target_path = get_pack_builder_skill_path(skills_dir=skills_dir)
    if not os.path.isfile(target_path):
        bundled_path = os.path.abspath(
            os.path.join(BUNDLE_DIR, 'skills', PACK_BUILDER_SKILL_NAME, 'SKILL.md')
        )
        if os.path.isfile(bundled_path) and os.path.normcase(bundled_path) != os.path.normcase(target_path):
            try:
                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                shutil.copy2(bundled_path, target_path)
            except Exception:
                pass
    return target_path


def build_external_update_prompt(
    pack_id: str,
    packs_dir: str = None,
    reference_text: str = '',
    skill_path: str = None,
):
    """生成面向 AI 编程工具的已有词库包 Skill 增量更新提示词"""
    pid = str(pack_id or '').strip()
    if not is_ai_update_allowed(pid):
        raise ValueError(tr('未指定有效的游戏词库包。'))
    target_dir = packs_dir or PACKS_DIR
    target_path = os.path.join(target_dir, f'{pid}.json')
    skill_file = skill_path or ensure_pack_builder_skill_file()

    existing_meta = {}
    name = pid
    version = '1.0.0'
    updated_at = ''
    src_lang = 'ja'
    dest_lang = 'zh-CN'
    archetype = 'other'
    nt = 0
    ne = 0
    if os.path.isfile(target_path):
        try:
            with open(target_path, 'r', encoding='utf-8-sig') as f:
                existing = json.load(f)
            if isinstance(existing, dict):
                m = existing.get('meta') if isinstance(existing.get('meta'), dict) else {}
                existing_meta = m
                name = str(m.get('name') or pid).strip()
                version = str(m.get('version') or '1.0.0').strip()
                updated_at = str(m.get('updated_at') or '').strip()
                src_lang = str(m.get('src_lang') or 'ja').strip()
                dest_lang = str(m.get('dest_lang') or 'zh-CN').strip()
                archetype = _infer_game_archetype(m.get('archetype', ''), str(m.get('description') or ''))
                nt = len(existing.get('terms') or {})
                ne = len(existing.get('entries') or [])
        except Exception:
            pass

    next_ver = _bump_patch_version(version)
    today = datetime.date.today().isoformat()
    ref = str(reference_text or '').strip()
    ref_block = f'\nReference / patch URLs:\n{ref}\n' if ref else ''

    if is_official_pack(pid, existing_meta):
        fork_id, fork_name = resolve_fork_pack_identity(pid, name, packs_dir=target_dir)
        fork_path = os.path.join(target_dir, f'{fork_id}.json')
        prompt = (
            f'Use the Foxo Game Pack Builder skill to create a personal updated copy of the official Foxo Game Pack for "{name}" ({src_lang} -> {dest_lang}).\n\n'
            'Skill file (read and follow strictly, especially Section 5 Incremental Update Rules):\n'
            f'{skill_file}\n\n'
            'Source official pack file (READ-ONLY — do NOT modify or overwrite this file):\n'
            f'{target_path}\n\n'
            'Target output file (save the new standalone UTF-8 JSON here):\n'
            f'{fork_path}\n\n'
            'Pack info:\n'
            f'- source official meta.id: {pid}\n'
            f'- new meta.id: {fork_id}\n'
            f'- new meta.name: {fork_name}\n'
            f'- new meta.origin: "personal"\n'
            f'- new meta.forked_from: "{pid}"\n'
            f'- current version: v{version} -> next version: {next_ver}\n'
            f'- updated_at: {updated_at or "unknown"} -> {today}\n'
            f'- archetype: {archetype}\n'
            f'- existing counts: {nt} terms / {ne} entries\n'
            f'{ref_block}\n'
            'Requirements:\n'
            f'1. Read both the skill file and the source official pack {target_path} (read-only). Do NOT modify {target_path}.\n'
            '2. Search recent patches, characters, events, routes, UI, or verified missing content. Never fabricate.\n'
            f'3. Copy ALL existing terms and entries from {target_path}, append only missing verified items, set meta.id="{fork_id}", meta.name="{fork_name}", meta.origin="personal", meta.forked_from="{pid}", meta.version="{next_ver}", and meta.updated_at="{today}".\n'
            f'4. Save the complete standalone UTF-8 JSON to {fork_path}, validate it, and report only the summary of newly added counts so I can click "Detect Packs" in Foxo.'
        )
        return prompt, fork_id, fork_path

    prompt = (
        f'Use the Foxo Game Pack Builder skill to incrementally update the Foxo Game Pack for "{name}" ({src_lang} -> {dest_lang}).\n\n'
        'Skill file (read and follow strictly, especially Section 5 Incremental Update Rules):\n'
        f'{skill_file}\n\n'
        'Target pack file (read existing content first and update in place):\n'
        f'{target_path}\n\n'
        'Current pack info:\n'
        f'- meta.id: {pid}\n'
        f'- current version: v{version} -> next version: {next_ver}\n'
        f'- updated_at: {updated_at or "unknown"} -> {today}\n'
        f'- archetype: {archetype}\n'
        f'- existing counts: {nt} terms / {ne} entries\n'
        f'{ref_block}\n'
        'Requirements:\n'
        f'1. Read both the skill file and existing {target_path} first.\n'
        '2. Search recent patches, characters, events, routes, UI, or verified missing content. Never fabricate.\n'
        f'3. Preserve all existing terms and entries untouched (do not delete or overwrite existing user edits); append only missing verified items, bump meta.version to "{next_ver}", and refresh meta.updated_at to "{today}".\n'
        '4. Validate the updated UTF-8 JSON in place and report only the summary of newly added counts so I can click "Detect Packs" in Foxo.'
    )
    return prompt, pid, target_path


def build_external_pack_prompt(
    game_name: str,
    pack_id: str = '',
    packs_dir: str = None,
    src_lang: str = 'ja',
    dest_lang: str = 'zh-CN',
    reference_text: str = '',
    skill_path: str = None,
):
    """生成面向 AI 编程工具的专属游戏词库包 Skill 制作提示词（精简英文以节约 Token）"""
    gname = str(game_name or '').strip() or 'Target Game'
    pid = slugify_pack_id(gname, suggested_id=pack_id)
    target_dir = packs_dir or PACKS_DIR
    target_path = os.path.join(target_dir, f'{pid}.json')
    skill_file = skill_path or ensure_pack_builder_skill_file()
    today = datetime.date.today().isoformat()
    ref = str(reference_text or '').strip()

    ref_block = f'\nReference / Wiki URLs:\n{ref}\n' if ref else ''
    prompt = (
        f'Use the Foxo Game Pack Builder skill to create a Foxo Game Pack for "{gname}" ({src_lang} -> {dest_lang}, translations in Simplified Chinese).\n\n'
        'Skill file (read and follow strictly before writing any file):\n'
        f'{skill_file}\n\n'
        'Target output file (save UTF-8 JSON directly here):\n'
        f'{target_path}\n\n'
        'Pack parameters:\n'
        f'- meta.id: {pid}\n'
        f'- meta.src_lang: {src_lang}\n'
        f'- meta.dest_lang: {dest_lang}\n'
        f'- meta.updated_at: {today}\n'
        f'{ref_block}\n'
        'Requirements:\n'
        '1. Read the skill file above first, then research official JP/ZH sources and Wikis to verify names and archetype (vn_gal / rpg_action / slg_strategy / other). Never fabricate entries.\n'
        f'2. Write the completed UTF-8 JSON directly to {target_path} (create parent directories if needed).\n'
        '3. Validate JSON syntax, schema fields, and {0}/{1} placeholder parity before finishing. Do not print the entire JSON in chat; summarize the saved pack stats so I can click "Detect Packs" in Foxo.'
    )
    return prompt, pid, target_path


def scan_and_validate_packs(packs_dir: str = None, known_ids=None) -> dict:
    """扫描并校验词库目录中的所有 JSON 文件，返回有效包、新增包与损坏文件列表"""
    target_dir = packs_dir or PACKS_DIR
    known = set(known_ids or ())
    valid_packs = []
    new_packs = []
    invalid_files = []

    if not os.path.isdir(target_dir):
        return {
            'valid_packs': valid_packs,
            'new_packs': new_packs,
            'invalid_files': invalid_files,
        }

    for fname in sorted(os.listdir(target_dir)):
        if not fname.endswith('.json'):
            continue
        fpath = os.path.join(target_dir, fname)
        if not os.path.isfile(fpath):
            continue
        pid = os.path.splitext(fname)[0]
        try:
            with open(fpath, 'r', encoding='utf-8-sig') as f:
                data = json.load(f)
            norm, _ = validate_and_normalize_pack_data(data, fallback_id=pid)
            info = {
                'pack_id': pid,
                'name': norm['meta']['name'],
                'file_path': fpath,
                'terms_count': len(norm['terms']),
                'entries_count': len(norm['entries']),
            }
            valid_packs.append(info)
            if pid not in known:
                new_packs.append(info)
        except Exception as e:
            invalid_files.append((fname, str(e)))

    if packs_dir is None or os.path.normcase(os.path.abspath(target_dir)) == os.path.normcase(os.path.abspath(PACKS_DIR)):
        pack_manager.reload()

    return {
        'valid_packs': valid_packs,
        'new_packs': new_packs,
        'invalid_files': invalid_files,
    }


def import_pack_from_json_text(
    raw_text: str,
    fallback_name: str = '',
    packs_dir: str = None,
    merge_existing: bool = True,
) -> dict:
    """从 JSON 文本校验并导入词库包（自动剥离 markdown 代码块）"""
    normalized, warnings = validate_and_normalize_pack_data(
        raw_text, fallback_name=fallback_name,
    )
    saved_id, fpath, nt, ne = save_pack_data(
        normalized, packs_dir=packs_dir, merge_existing=merge_existing,
    )
    if packs_dir is None or os.path.normcase(os.path.abspath(packs_dir)) == os.path.normcase(os.path.abspath(PACKS_DIR)):
        pack_manager.reload()
    return {
        'pack_id': saved_id,
        'name': normalized['meta']['name'],
        'file_path': fpath,
        'terms_count': nt,
        'entries_count': ne,
        'warnings': warnings,
    }


def import_pack_from_file(
    file_path: str,
    packs_dir: str = None,
    merge_existing: bool = True,
) -> dict:
    """从外部 JSON 文件校验并导入词库包"""
    with open(file_path, 'r', encoding='utf-8-sig') as f:
        raw_text = f.read()
    fallback_name = os.path.splitext(os.path.basename(file_path))[0]
    return import_pack_from_json_text(
        raw_text, fallback_name=fallback_name,
        packs_dir=packs_dir, merge_existing=merge_existing,
    )


def delete_custom_pack(pack_id: str, packs_dir: str = None) -> bool:
    """删除用户自定义游戏词库包（内置默认词库包受保护不可删除）"""
    pid = str(pack_id or '').strip()
    if not pid or pid in BUILTIN_PROTECTED_PACK_IDS or pid in _RESERVED_PACK_IDS:
        return False
    target_dir = packs_dir or PACKS_DIR
    fpath = os.path.join(target_dir, f'{pid}.json')
    if not os.path.isfile(fpath):
        return False
    os.remove(fpath)
    if packs_dir is None or os.path.normcase(os.path.abspath(target_dir)) == os.path.normcase(os.path.abspath(PACKS_DIR)):
        pack_manager.reload()
    return True
