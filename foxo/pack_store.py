"""在线词库仓库目录拉取、镜像回退、三方智能合并与本地快照管理（零 UI 依赖）"""

from __future__ import annotations

import copy
from dataclasses import dataclass
import gzip
import hashlib
import json
import os
import re
from urllib.parse import urljoin, urlparse

import requests

from foxo import __version__
from foxo.config import (
    BUNDLE_DIR,
    GITHUB_MIRRORS,
    PACKS_REPO,
    PACKS_REPO_BRANCH,
    PACK_STORE_DIR,
    config,
)
from foxo.game_pack import PACKS_DIR, REFERENCES_DIR, pack_manager
from foxo.translation import _register_active_response, _unregister_active_response
from foxo.updater import build_mirror_url, is_newer_version, normalize_repo

_PACK_ID_RE = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')
_RESERVED_PACK_IDS = frozenset({'none', '__global__', 'con', 'prn', 'aux', 'nul'})
_MANIFEST_FILENAME = 'manifest.json'
_MANIFEST_CACHE_FILE = 'manifest_cache.json'
_MAX_MANIFEST_BYTES = 2 * 1024 * 1024
_MAX_PACK_BYTES = 20 * 1024 * 1024


@dataclass
class RemotePackReference:
    """在线词库配套官方中文参考库元数据"""

    path: str
    items_count: int = 0
    size_bytes: int = 0
    sha256: str = ''


@dataclass
class RemotePackItem:
    """在线词库目录中的单个游戏词库描述"""

    pack_id: str
    name: str
    src_lang: str = 'ja'
    dest_lang: str = 'zh-CN'
    version: str = '1.0.0'
    updated_at: str = ''
    archetype: str = ''
    description: str = ''
    changelog: str = ''
    terms_count: int = 0
    entries_count: int = 0
    path: str = ''
    size_bytes: int = 0
    sha256: str = ''
    min_app_version: str = ''
    reference: RemotePackReference | None = None


@dataclass
class PackCatalogResult:
    """在线词库目录拉取结果"""

    status: str  # 'ok' | 'error'
    repo_source: str = ''
    generated_at: str = ''
    packs: list[RemotePackItem] | None = None
    source_key: str = ''
    source_label: str = ''
    error: str = ''
    from_cache: bool = False

    def __post_init__(self):
        if self.packs is None:
            self.packs = []


@dataclass
class PackMergeStats:
    """三方智能合并统计信息"""

    added_terms: int = 0
    updated_terms: int = 0
    removed_terms: int = 0
    added_entries: int = 0
    updated_entries: int = 0
    removed_entries: int = 0
    preserved_custom_terms: int = 0
    preserved_custom_entries: int = 0


@dataclass
class PackSyncResult:
    """单个词库下载/更新/重置执行结果"""

    pack_id: str
    name: str
    action: str  # 'installed' | 'updated' | 'reset'
    old_version: str = ''
    new_version: str = ''
    terms_count: int = 0
    entries_count: int = 0
    merge_stats: PackMergeStats | None = None
    reference_updated: bool = False
    source_label: str = ''


def _validate_pack_id(pack_id: str) -> str:
    pid = str(pack_id or '').strip()
    if not _PACK_ID_RE.match(pid) or pid in _RESERVED_PACK_IDS:
        raise ValueError(f'非法的词库 ID: {pack_id!r}')
    return pid


def _validate_rel_path(rel_path: str) -> str:
    raw = str(rel_path or '').strip()
    if not raw or '\\' in raw or raw.startswith('/') or '://' in raw:
        raise ValueError(f'非法的相对路径: {rel_path!r}')
    if any(ch in raw for ch in ('?', '#')) or any(ch.isspace() or ord(ch) < 32 for ch in raw):
        raise ValueError(f'相对路径包含非法字符: {rel_path!r}')
    if '%2e' in raw.lower() or '%2f' in raw.lower() or '%5c' in raw.lower():
        raise ValueError(f'相对路径包含非法编码片段: {rel_path!r}')
    parsed = urlparse(raw)
    if parsed.scheme or parsed.netloc:
        raise ValueError(f'相对路径不得包含协议或主机: {rel_path!r}')
    parts = [p for p in raw.split('/') if p]
    if not parts or any(p in ('.', '..') for p in parts):
        raise ValueError(f'非法的相对路径片段: {rel_path!r}')
    return '/'.join(parts)


def get_configured_pack_repo_source(override: str | None = None) -> str:
    """获取当前配置的在线词库仓库源字符串（留空代表默认官方仓库）"""
    if override is not None:
        return str(override).strip()
    return str(config.get('pack_repo_source') or '').strip()


def normalize_pack_repo_source(source: str | None = None) -> tuple[str, str]:
    """规范化在线词库仓库源。

    返回 ('github', 'owner/repo') 或 ('url', 'https://.../manifest.json')；
    不合法时返回 ('', '')。
    """
    raw = str(source or '').strip()
    if not raw:
        return ('github', PACKS_REPO)

    if raw.startswith(('http://', 'https://')):
        parsed = urlparse(raw)
        host = (parsed.netloc or '').lower()
        path = (parsed.path or '').strip()
        if not host:
            return ('', '')
        # GitHub 仓库主页 URL 走 github 通道；其余以 .json 结尾的 URL 走直连 manifest URL
        if host in ('github.com', 'www.github.com') and not path.lower().endswith('.json'):
            slug = normalize_repo(raw)
            return ('github', slug) if slug else ('', '')
        if path.lower().endswith('.json'):
            return ('url', raw)
        return ('', '')

    slug = normalize_repo(raw)
    if slug:
        return ('github', slug)
    return ('', '')


def _mirror_source_label(mirror_prefix: str) -> str:
    host = urlparse(mirror_prefix).netloc or mirror_prefix.strip('/')
    return f'镜像源 ({host})'


def build_pack_candidate_urls(
    source: str | None = None,
    rel_path: str = _MANIFEST_FILENAME,
    preferred_source_key: str = '',
    mirrors=None,
) -> list[tuple[str, str, str]]:
    """按优先级构建 (url, source_key, source_label) 候选列表"""
    clean_rel = _validate_rel_path(rel_path)
    kind, target = normalize_pack_repo_source(source)
    if not kind or not target:
        raise ValueError('自定义词库仓库源格式无效，请填写 owner/repo 或以 .json 结尾的清单链接')

    candidates: list[tuple[str, str, str]] = []
    if kind == 'github':
        raw_url = f'https://raw.githubusercontent.com/{target}/{PACKS_REPO_BRANCH}/{clean_rel}'
        jsdelivr_url = f'https://cdn.jsdelivr.net/gh/{target}@{PACKS_REPO_BRANCH}/{clean_rel}'
        candidates.append((raw_url, 'raw', 'GitHub Raw'))
        candidates.append((jsdelivr_url, 'jsdelivr', 'jsDelivr CDN'))
        mirror_list = list(mirrors if mirrors is not None else GITHUB_MIRRORS)
        for m in mirror_list:
            prefix = str(m or '').strip()
            if not prefix:
                continue
            candidates.append((
                build_mirror_url(prefix, raw_url),
                f'mirror:{prefix}',
                _mirror_source_label(prefix),
            ))
    else:
        host_lbl = urlparse(target).netloc or '自定义源'
        if clean_rel == _MANIFEST_FILENAME:
            candidates.append((target, 'custom', f'自定义源 ({host_lbl})'))
        else:
            resolved = urljoin(target, clean_rel)
            candidates.append((resolved, 'custom', f'自定义源 ({host_lbl})'))

    pref = str(preferred_source_key or '').strip()
    if pref:
        matched = [c for c in candidates if c[1] == pref]
        others = [c for c in candidates if c[1] != pref]
        if matched:
            candidates = matched + others

    seen = set()
    unique: list[tuple[str, str, str]] = []
    for item in candidates:
        if item[0] not in seen:
            seen.add(item[0])
            unique.append(item)
    return unique


def _parse_reference_obj(raw_ref) -> RemotePackReference | None:
    if not isinstance(raw_ref, dict):
        return None
    raw_path = str(raw_ref.get('path') or '').strip()
    if not raw_path:
        return None
    clean_path = _validate_rel_path(raw_path)
    return RemotePackReference(
        path=clean_path,
        items_count=max(0, int(raw_ref.get('items_count') or 0)),
        size_bytes=max(0, int(raw_ref.get('size_bytes') or 0)),
        sha256=str(raw_ref.get('sha256') or '').strip().lower(),
    )


def parse_manifest_dict(data: dict, fallback_repo: str = '') -> tuple[str, str, list[RemotePackItem]]:
    """解析并校验 manifest.json 对象，返回 (repo_source, generated_at, packs)"""
    if not isinstance(data, dict):
        raise ValueError('词库清单格式无效：根节点必须是 JSON 对象')
    schema_ver = int(data.get('schema_version') or 1)
    if schema_ver != 1:
        raise ValueError(f'不支持的词库清单版本: {schema_ver}')

    raw_packs = data.get('packs')
    if not isinstance(raw_packs, list):
        raise ValueError('词库清单缺少有效的 packs 列表')

    packs: list[RemotePackItem] = []
    seen_ids = set()
    for item in raw_packs:
        if not isinstance(item, dict):
            continue
        pid = _validate_pack_id(item.get('id') or '')
        if pid in seen_ids:
            continue
        seen_ids.add(pid)
        rel_path = _validate_rel_path(item.get('path') or f'packs/{pid}.json')
        ref_obj = None
        if item.get('reference') is not None:
            ref_obj = _parse_reference_obj(item.get('reference'))
        packs.append(
            RemotePackItem(
                pack_id=pid,
                name=str(item.get('name') or pid).strip() or pid,
                src_lang=str(item.get('src_lang') or 'ja').strip() or 'ja',
                dest_lang=str(item.get('dest_lang') or 'zh-CN').strip() or 'zh-CN',
                version=str(item.get('version') or '1.0.0').strip() or '1.0.0',
                updated_at=str(item.get('updated_at') or '').strip(),
                archetype=str(item.get('archetype') or '').strip(),
                description=str(item.get('description') or '').strip(),
                changelog=str(item.get('changelog') or '').strip(),
                terms_count=max(0, int(item.get('terms_count') or 0)),
                entries_count=max(0, int(item.get('entries_count') or 0)),
                path=rel_path,
                size_bytes=max(0, int(item.get('size_bytes') or 0)),
                sha256=str(item.get('sha256') or '').strip().lower(),
                min_app_version=str(item.get('min_app_version') or '').strip(),
                reference=ref_obj,
            )
        )

    repo_str = str(data.get('repo') or fallback_repo or '').strip()
    gen_at = str(data.get('generated_at') or '').strip()
    return repo_str, gen_at, packs


def validate_remote_pack_data(data: dict, expected_pack_id: str | None = None) -> dict:
    """校验下载的词库包 JSON 结构合法性，返回规范化后的浅拷贝对象"""
    if not isinstance(data, dict):
        raise ValueError('词库包 JSON 根节点必须是对象')
    meta = data.get('meta')
    if not isinstance(meta, dict):
        raise ValueError('词库包缺少 meta 对象')
    terms = data.get('terms')
    if not isinstance(terms, dict):
        raise ValueError('词库包缺少 terms 对象')
    entries = data.get('entries')
    if not isinstance(entries, list):
        raise ValueError('词库包缺少 entries 数组')

    pid_in_meta = str(meta.get('id') or '').strip()
    target_pid = _validate_pack_id(expected_pack_id or pid_in_meta)

    clean_meta = copy.deepcopy(meta)
    clean_meta['id'] = target_pid
    if not str(clean_meta.get('name') or '').strip():
        clean_meta['name'] = target_pid

    clean_terms: dict[str, str] = {}
    for k, v in terms.items():
        if not isinstance(k, str) or not isinstance(v, str):
            continue
        ks = k.strip()
        vs = v.strip()
        if ks and vs:
            clean_terms[ks] = vs

    clean_entries: list[dict] = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        src = str(item.get('src') or '').strip()
        dst = str(item.get('dst') or '').strip()
        if not src or not dst:
            continue
        clean_item = {
            'category': str(item.get('category') or 'skill').strip() or 'skill',
            'title': str(item.get('title') or '').strip(),
            'src': src,
            'dst': dst,
        }
        if item.get('enabled') is False:
            clean_item['enabled'] = False
        clean_entries.append(clean_item)

    return {
        'meta': clean_meta,
        'terms': clean_terms,
        'entries': clean_entries,
    }


def _atomic_write_bytes(dest_path: str, raw_bytes: bytes):
    parent = os.path.dirname(os.path.abspath(dest_path))
    os.makedirs(parent, exist_ok=True)
    tmp_path = f'{dest_path}.tmp'
    with open(tmp_path, 'wb') as f:
        f.write(raw_bytes)
    os.replace(tmp_path, dest_path)


def _atomic_write_json(dest_path: str, obj: dict):
    text = json.dumps(obj, ensure_ascii=False, indent=2) + '\n'
    _atomic_write_bytes(dest_path, text.encode('utf-8'))


def _snapshot_path(pack_id: str, store_dir: str | None = None) -> str:
    pid = _validate_pack_id(pack_id)
    root = store_dir or PACK_STORE_DIR
    return os.path.join(root, 'snapshots', f'{pid}.json.gz')


def load_official_snapshot(
    pack_id: str,
    store_dir: str | None = None,
    bundled_packs_dir: str | None = None,
) -> dict | None:
    """读取上次下载的官方词库快照；首次更新时可回退内置只读种子作为初始基线"""
    pid = _validate_pack_id(pack_id)
    snap_file = _snapshot_path(pid, store_dir=store_dir)
    if os.path.isfile(snap_file):
        try:
            with gzip.open(snap_file, 'rt', encoding='utf-8') as f:
                raw = json.load(f)
            return validate_remote_pack_data(raw, expected_pack_id=pid)
        except Exception:
            pass

    bundled_dir = bundled_packs_dir
    if bundled_dir is None:
        bundled_dir = os.path.join(BUNDLE_DIR, 'data', 'packs')
    if bundled_dir:
        bundled_file = os.path.join(bundled_dir, f'{pid}.json')
        if os.path.isfile(bundled_file):
            try:
                with open(bundled_file, 'r', encoding='utf-8-sig') as f:
                    raw = json.load(f)
                return validate_remote_pack_data(raw, expected_pack_id=pid)
            except Exception:
                pass
    return None


def save_official_snapshot(pack_id: str, data: dict, store_dir: str | None = None) -> str:
    """原子保存官方词库 gzip 压缩快照"""
    pid = _validate_pack_id(pack_id)
    snap_file = _snapshot_path(pid, store_dir=store_dir)
    parent = os.path.dirname(snap_file)
    os.makedirs(parent, exist_ok=True)
    tmp_path = f'{snap_file}.tmp'
    payload = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    compressed = gzip.compress(payload)
    with open(tmp_path, 'wb') as f:
        f.write(compressed)
    os.replace(tmp_path, snap_file)
    return snap_file


def _entry_content_tuple(entry: dict) -> tuple[str, str, str]:
    return (
        str(entry.get('dst') or '').strip(),
        str(entry.get('category') or 'skill').strip() or 'skill',
        str(entry.get('title') or '').strip(),
    )


def _entry_enabled(entry: dict) -> bool:
    return entry.get('enabled') is not False


def _format_entry(src: str, content: tuple[str, str, str], enabled: bool) -> dict:
    dst, category, title = content
    out = {
        'category': category,
        'title': title,
        'src': src,
        'dst': dst,
    }
    if not enabled:
        out['enabled'] = False
    return out


def three_way_merge_pack(
    local_data: dict,
    base_data: dict | None,
    remote_data: dict,
    pack_id: str | None = None,
) -> tuple[dict, PackMergeStats]:
    """基于官方基线快照对本地词库与最新官方词库执行三方智能合并

    规则：
      1. meta 以最新官方为准并保持 meta.id 一致。
      2. terms：未改动的官方词条随官方新增/修正/删除；用户新增、修改或删除的词条完整保留。
      3. entries（按 src 键匹配）：内容三元组 (dst, category, title) 独立于 enabled 做三方合并；
         用户对某条目的启用/停用状态（enabled=False）始终优先保留。
    """
    pid = _validate_pack_id(
        pack_id
        or (remote_data.get('meta') or {}).get('id')
        or (local_data.get('meta') or {}).get('id')
        or ''
    )
    local_norm = validate_remote_pack_data(local_data, expected_pack_id=pid)
    remote_norm = validate_remote_pack_data(remote_data, expected_pack_id=pid)
    base_norm = (
        validate_remote_pack_data(base_data, expected_pack_id=pid)
        if isinstance(base_data, dict)
        else {'meta': {}, 'terms': {}, 'entries': []}
    )

    stats = PackMergeStats()
    merged_meta = copy.deepcopy(remote_norm['meta'])
    merged_meta['id'] = pid

    # ---- 1. terms 三方合并 ----
    local_terms = local_norm['terms']
    base_terms = base_norm['terms']
    remote_terms = remote_norm['terms']
    merged_terms: dict[str, str] = {}

    for k, r_val in remote_terms.items():
        in_base = k in base_terms
        in_local = k in local_terms
        if not in_base and not in_local:
            merged_terms[k] = r_val
            stats.added_terms += 1
        elif not in_base and in_local:
            l_val = local_terms[k]
            merged_terms[k] = l_val
            if l_val != r_val:
                stats.preserved_custom_terms += 1
        elif in_base and not in_local:
            # 用户在本地删除了该官方术语，保留用户的删除决策
            stats.preserved_custom_terms += 1
        else:
            b_val = base_terms[k]
            l_val = local_terms[k]
            if l_val == b_val:
                merged_terms[k] = r_val
                if r_val != b_val:
                    stats.updated_terms += 1
            else:
                merged_terms[k] = l_val
                stats.preserved_custom_terms += 1

    for k, l_val in local_terms.items():
        if k in remote_terms:
            continue
        if k not in base_terms:
            merged_terms[k] = l_val
            stats.preserved_custom_terms += 1
        else:
            b_val = base_terms[k]
            if l_val == b_val:
                stats.removed_terms += 1
            else:
                merged_terms[k] = l_val
                stats.preserved_custom_terms += 1

    # ---- 2. entries 三方合并 ----
    def _index_entries(items: list[dict]) -> dict[str, dict]:
        indexed: dict[str, dict] = {}
        for item in items:
            s = str(item.get('src') or '').strip()
            if s and s not in indexed:
                indexed[s] = item
        return indexed

    local_entries = _index_entries(local_norm['entries'])
    base_entries = _index_entries(base_norm['entries'])
    remote_entries = _index_entries(remote_norm['entries'])

    merged_entries: list[dict] = []

    for src, r_item in remote_entries.items():
        r_content = _entry_content_tuple(r_item)
        r_enabled = _entry_enabled(r_item)
        in_base = src in base_entries
        in_local = src in local_entries

        if not in_base and not in_local:
            merged_entries.append(_format_entry(src, r_content, r_enabled))
            stats.added_entries += 1
        elif not in_base and in_local:
            l_item = local_entries[src]
            l_content = _entry_content_tuple(l_item)
            l_enabled = _entry_enabled(l_item)
            merged_entries.append(_format_entry(src, l_content, l_enabled))
            if l_content != r_content or not l_enabled:
                stats.preserved_custom_entries += 1
        elif in_base and not in_local:
            # 用户在本地删除了该官方条目，保留用户删除决策
            stats.preserved_custom_entries += 1
        else:
            b_item = base_entries[src]
            l_item = local_entries[src]
            b_content = _entry_content_tuple(b_item)
            l_content = _entry_content_tuple(l_item)
            l_enabled = _entry_enabled(l_item)
            b_enabled = _entry_enabled(b_item)

            if l_content == b_content:
                merged_entries.append(_format_entry(src, r_content, l_enabled))
                if r_content != b_content:
                    stats.updated_entries += 1
                elif l_enabled != b_enabled:
                    stats.preserved_custom_entries += 1
            else:
                merged_entries.append(_format_entry(src, l_content, l_enabled))
                stats.preserved_custom_entries += 1

    for src, l_item in local_entries.items():
        if src in remote_entries:
            continue
        l_content = _entry_content_tuple(l_item)
        l_enabled = _entry_enabled(l_item)
        if src not in base_entries:
            merged_entries.append(_format_entry(src, l_content, l_enabled))
            stats.preserved_custom_entries += 1
        else:
            b_content = _entry_content_tuple(base_entries[src])
            if l_content == b_content:
                stats.removed_entries += 1
            else:
                merged_entries.append(_format_entry(src, l_content, l_enabled))
                stats.preserved_custom_entries += 1

    return {
        'meta': merged_meta,
        'terms': merged_terms,
        'entries': merged_entries,
    }, stats


def _download_bytes_with_fallback(
    source: str | None,
    rel_path: str,
    expected_sha256: str = '',
    preferred_source_key: str = '',
    mirrors=None,
    timeout: float = 15.0,
    session=None,
    progress_cb=None,
    cancel_event=None,
    max_bytes: int = _MAX_PACK_BYTES,
) -> tuple[bytes, str, str]:
    """从候选多路源下载字节流，校验大小上限与 SHA-256，返回 (raw_bytes, source_key, source_label)"""
    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError('操作已取消')

    candidates = build_pack_candidate_urls(
        source=source,
        rel_path=rel_path,
        preferred_source_key=preferred_source_key,
        mirrors=mirrors,
    )
    http = session or requests
    headers = {
        'User-Agent': f'Foxo/{__version__}',
        'Accept': 'application/json, */*',
    }
    expected_hash = str(expected_sha256 or '').strip().lower()
    limit_bytes = max(1024, int(max_bytes or _MAX_PACK_BYTES))
    errors: list[str] = []

    for url, src_key, src_label in candidates:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError('操作已取消')
        resp = None
        try:
            resp = http.get(url, stream=True, timeout=timeout, headers=headers)
            if cancel_event is not None:
                _register_active_response(cancel_event, resp)
            if resp.status_code >= 400:
                raise RuntimeError(f'HTTP {resp.status_code}')
            total = int(resp.headers.get('Content-Length') or 0)
            if total > limit_bytes:
                raise ValueError(f'响应体积超出上限（{total} > {limit_bytes} 字节）')
            chunks: list[bytes] = []
            downloaded = 0
            for chunk in resp.iter_content(chunk_size=65536):
                if cancel_event is not None and cancel_event.is_set():
                    raise RuntimeError('操作已取消')
                if not chunk:
                    continue
                downloaded += len(chunk)
                if downloaded > limit_bytes:
                    raise ValueError(f'下载内容超出体积上限（{limit_bytes} 字节）')
                chunks.append(chunk)
                if progress_cb is not None:
                    progress_cb(downloaded, total, src_label)

            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError('操作已取消')
            if total > 0 and downloaded < total:
                raise ValueError(f'下载不完整（已下载 {downloaded} / {total} 字节）')
            raw = b''.join(chunks)
            if not raw:
                raise ValueError('下载内容为空')
            if expected_hash:
                actual_hash = hashlib.sha256(raw).hexdigest().lower()
                if actual_hash != expected_hash:
                    raise ValueError(f'SHA-256 校验失败（期望 {expected_hash[:12]}，实际 {actual_hash[:12]}）')
            return raw, src_key, src_label
        except RuntimeError as exc:
            if str(exc) == '操作已取消' or (cancel_event is not None and cancel_event.is_set()):
                raise RuntimeError('操作已取消')
            errors.append(f'{src_label}: {exc}')
        except Exception as exc:
            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError('操作已取消')
            errors.append(f'{src_label}: {exc}')
        finally:
            if resp is not None:
                if cancel_event is not None:
                    _unregister_active_response(cancel_event, resp)
                try:
                    resp.close()
                except Exception:
                    pass

    raise RuntimeError('；'.join(errors) if errors else '所有词库源均不可用')


def load_cached_catalog(store_dir: str | None = None) -> PackCatalogResult | None:
    """读取本地缓存的 manifest_cache.json"""
    root = store_dir or PACK_STORE_DIR
    cache_path = os.path.join(root, _MANIFEST_CACHE_FILE)
    if not os.path.isfile(cache_path):
        return None
    try:
        with open(cache_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        repo_str, gen_at, packs = parse_manifest_dict(data)
        return PackCatalogResult(
            status='ok',
            repo_source=repo_str,
            generated_at=gen_at,
            packs=packs,
            source_key='cache',
            source_label='本地缓存',
            from_cache=True,
        )
    except Exception:
        return None


def fetch_pack_catalog(
    source: str | None = None,
    mirrors=None,
    timeout: float = 8.0,
    session=None,
    store_dir: str | None = None,
    cancel_event=None,
) -> PackCatalogResult:
    """拉取在线词库清单 manifest.json，并在成功后写入本地缓存"""
    eff_source = get_configured_pack_repo_source(source)
    kind, target = normalize_pack_repo_source(eff_source)
    if not kind or not target:
        return PackCatalogResult(
            status='error',
            repo_source=eff_source,
            error='自定义词库仓库源格式无效，请填写 owner/repo 或以 .json 结尾的清单链接',
        )

    try:
        raw, src_key, src_label = _download_bytes_with_fallback(
            source=eff_source,
            rel_path=_MANIFEST_FILENAME,
            expected_sha256='',
            preferred_source_key='',
            mirrors=mirrors,
            timeout=timeout,
            session=session,
            cancel_event=cancel_event,
            max_bytes=_MAX_MANIFEST_BYTES,
        )
        data = json.loads(raw.decode('utf-8-sig'))
        repo_str, gen_at, packs = parse_manifest_dict(data, fallback_repo=target)
    except Exception as exc:
        return PackCatalogResult(
            status='error',
            repo_source=target,
            error=str(exc),
        )

    root = store_dir or PACK_STORE_DIR
    try:
        _atomic_write_json(os.path.join(root, _MANIFEST_CACHE_FILE), data)
    except Exception:
        pass

    return PackCatalogResult(
        status='ok',
        repo_source=repo_str or target,
        generated_at=gen_at,
        packs=packs,
        source_key=src_key,
        source_label=src_label,
        from_cache=False,
    )


def compute_pack_updates(catalog: PackCatalogResult | None, manager=None) -> dict[str, RemotePackItem]:
    """比对本地已安装词库与在线目录，返回存在新版本的 {pack_id: RemotePackItem}"""
    if catalog is None or catalog.status != 'ok' or not catalog.packs:
        return {}
    mgr = manager or pack_manager
    updates: dict[str, RemotePackItem] = {}
    for remote in catalog.packs:
        local_pack = mgr.get_pack(remote.pack_id)
        if local_pack is None:
            continue
        local_ver = str((local_pack.meta or {}).get('version') or '0.0.0').strip()
        if is_newer_version(remote.version, local_ver):
            updates[remote.pack_id] = remote
    return updates


def _file_sha256(path: str) -> str:
    if not os.path.isfile(path):
        return ''
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def download_and_install_pack(
    remote_item: RemotePackItem,
    source: str | None = None,
    mode: str = 'smart_merge',
    preferred_source_key: str = '',
    mirrors=None,
    timeout: float = 15.0,
    session=None,
    packs_dir: str | None = None,
    references_dir: str | None = None,
    store_dir: str | None = None,
    bundled_packs_dir: str | None = None,
    progress_cb=None,
    cancel_event=None,
) -> PackSyncResult:
    """下载并安装、智能合并更新或重置为官方原版词库，同时按需同步配套中文参考库"""
    if mode not in ('smart_merge', 'reset_official'):
        raise ValueError(f'不支持的同步模式: {mode!r}')

    pid = _validate_pack_id(remote_item.pack_id)
    eff_source = get_configured_pack_repo_source(source)
    target_packs_dir = packs_dir or PACKS_DIR
    if references_dir is not None:
        target_refs_dir = references_dir
    elif packs_dir is not None:
        target_refs_dir = os.path.join(os.path.dirname(os.path.abspath(target_packs_dir)), 'references')
    else:
        target_refs_dir = REFERENCES_DIR

    raw_bytes, src_key, src_label = _download_bytes_with_fallback(
        source=eff_source,
        rel_path=remote_item.path or f'packs/{pid}.json',
        expected_sha256=remote_item.sha256,
        preferred_source_key=preferred_source_key,
        mirrors=mirrors,
        timeout=timeout,
        session=session,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )
    remote_raw = json.loads(raw_bytes.decode('utf-8-sig'))
    remote_data = validate_remote_pack_data(remote_raw, expected_pack_id=pid)

    local_path = os.path.join(target_packs_dir, f'{pid}.json')
    local_exists = os.path.isfile(local_path)
    old_version = ''
    local_data = None
    if local_exists:
        with open(local_path, 'r', encoding='utf-8-sig') as f:
            local_loaded = json.load(f)
        local_data = validate_remote_pack_data(local_loaded, expected_pack_id=pid)
        old_version = str((local_data.get('meta') or {}).get('version') or '').strip()

    merge_stats: PackMergeStats | None = None
    if not local_exists:
        final_data = remote_data
        action = 'installed'
    elif mode == 'reset_official':
        final_data = remote_data
        action = 'reset'
    else:
        base_data = load_official_snapshot(
            pid,
            store_dir=store_dir,
            bundled_packs_dir=bundled_packs_dir,
        )
        final_data, merge_stats = three_way_merge_pack(
            local_data=local_data,
            base_data=base_data,
            remote_data=remote_data,
            pack_id=pid,
        )
        action = 'updated'

    if normalize_pack_repo_source(eff_source) == ('github', PACKS_REPO):
        final_data['meta']['origin'] = 'official'

    _atomic_write_json(local_path, final_data)
    save_official_snapshot(pid, remote_data, store_dir=store_dir)

    ref_updated = False
    if remote_item.reference is not None:
        ref_path = os.path.join(target_refs_dir, f'{pid}.json')
        need_ref = True
        if remote_item.reference.sha256 and os.path.isfile(ref_path):
            if _file_sha256(ref_path) == remote_item.reference.sha256:
                need_ref = False
        if need_ref:
            ref_bytes, _rk, _rl = _download_bytes_with_fallback(
                source=eff_source,
                rel_path=remote_item.reference.path,
                expected_sha256=remote_item.reference.sha256,
                preferred_source_key=src_key,
                mirrors=mirrors,
                timeout=timeout,
                session=session,
                cancel_event=cancel_event,
            )
            ref_parsed = json.loads(ref_bytes.decode('utf-8-sig'))
            if not isinstance(ref_parsed, dict) or not isinstance(ref_parsed.get('items'), list):
                raise ValueError('配套中文参考库 JSON 格式无效')
            _atomic_write_bytes(ref_path, ref_bytes)
            ref_updated = True

    if os.path.normcase(os.path.abspath(target_packs_dir)) == os.path.normcase(os.path.abspath(PACKS_DIR)):
        pack_manager.reload()

    final_meta = final_data.get('meta') or {}
    return PackSyncResult(
        pack_id=pid,
        name=str(final_meta.get('name') or remote_item.name or pid),
        action=action,
        old_version=old_version,
        new_version=str(final_meta.get('version') or remote_item.version),
        terms_count=len(final_data.get('terms') or {}),
        entries_count=len(final_data.get('entries') or []),
        merge_stats=merge_stats,
        reference_updated=ref_updated,
        source_label=src_label,
    )
