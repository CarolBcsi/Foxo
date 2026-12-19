"""GitHub 检查更新、镜像源自动回退与 Windows 自动更新模块（零 UI 依赖）"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import html
import json
import locale
import os
import re
import shutil
import struct
import subprocess
import sys
from urllib.parse import urlparse
import xml.etree.ElementTree as ET
import zipfile

import requests

from foxo import __version__
from foxo.config import (
    APP_DIR,
    CURRENT_RELEASE_NOTES,
    GITHUB_API_BASE,
    GITHUB_MIRRORS,
    GITHUB_REPO,
    GITHUB_WEB_BASE,
    config,
)

_REPO_SEGMENT_RE = re.compile(r'^[A-Za-z0-9_.-]+$')
_HTML_TAG_RE = re.compile(r'<[^>]+>')
_VERSION_SPLIT_RE = re.compile(r'[^0-9A-Za-z]+')

DEFAULT_RELEASE_ASSET_NAME = 'Foxo-Setup.exe'
FOXO_INSTALLER_TRAILER_MAGIC = b'FOXOSFX1'
_FOXO_INSTALLER_TRAILER_SIZE = 64
_UPDATE_LAUNCH_META_NAME = 'update_launch.json'


def _sanitize_http_url(url: str, fallback: str = '') -> str:
    raw = str(url or '').strip()
    if raw:
        parsed = urlparse(raw)
        if parsed.scheme.lower() in ('http', 'https') and parsed.netloc:
            return raw
    return fallback


def _escape_bat_var_value(value: str) -> str:
    s = str(value or '')
    if any(ch in s for ch in ('\r', '\n', '"', '\x00')):
        raise ValueError(f'更新路径包含非法字符: {value!r}')
    return s.replace('%', '%%')


def _verify_foxo_installer_trailer_sha256(file_path: str, require_trailer: bool = False):
    """校验安装程序 FOXOSFX1 64 字节尾部结构与内嵌载荷 SHA-256 完整性。"""
    fsize = os.path.getsize(file_path)
    if fsize < _FOXO_INSTALLER_TRAILER_SIZE:
        if require_trailer:
            raise ValueError('安装程序数据不完整，缺少尾部校验结构，请重新下载')
        return
    with open(file_path, 'rb') as f:
        f.seek(-_FOXO_INSTALLER_TRAILER_SIZE, os.SEEK_END)
        trailer = f.read(_FOXO_INSTALLER_TRAILER_SIZE)
        if trailer[56:64] != FOXO_INSTALLER_TRAILER_MAGIC:
            if require_trailer:
                raise ValueError('安装程序数据不完整，缺少尾部校验结构，请重新下载')
            return
        payload_offset, comp_size, uncomp_size = struct.unpack('<QQQ', trailer[:24])
        expected_digest = trailer[24:56]
        if (
            payload_offset <= 0
            or comp_size <= 0
            or uncomp_size <= 0
            or payload_offset + comp_size + _FOXO_INSTALLER_TRAILER_SIZE > fsize
        ):
            raise ValueError('安装程序尾部校验结构异常，请重新下载')
        f.seek(payload_offset)
        sha = hashlib.sha256()
        remaining = comp_size
        while remaining > 0:
            chunk = f.read(min(262144, remaining))
            if not chunk:
                raise ValueError('安装程序数据不完整，请重新下载')
            sha.update(chunk)
            remaining -= len(chunk)
        if sha.digest() != expected_digest:
            raise ValueError('安装程序载荷 SHA-256 校验失败，请重新下载')


@dataclass
class UpdateInfo:
    """检查更新结果数据结构"""

    status: str  # 'unconfigured' | 'up_to_date' | 'update_available' | 'error'
    current_version: str
    latest_version: str = ''
    has_update: bool = False
    release_title: str = ''
    release_notes: str = ''
    published_at: str = ''
    release_url: str = ''
    asset_name: str = ''
    asset_url: str = ''
    asset_size: int = 0
    source_type: str = ''  # 'github' | 'mirror' | ''
    source_label: str = ''
    mirror_prefix: str = ''
    error: str = ''


def normalize_repo(repo: str) -> str:
    """将仓库名称或 GitHub URL 规范化为 'owner/repo'；不合法或为空返回 ''。"""
    text = (repo or '').strip()
    if not text:
        return ''
    if text.startswith(('http://', 'https://')):
        parsed = urlparse(text)
        host = (parsed.netloc or '').lower()
        if host not in ('github.com', 'www.github.com'):
            return ''
        text = parsed.path or ''
    elif text.lower().startswith('github.com/'):
        text = text[len('github.com/'):]

    text = text.strip().strip('/')
    if text.endswith('.git'):
        text = text[:-4]
    parts = [p for p in text.split('/') if p]
    if len(parts) != 2:
        return ''
    owner, name = parts
    if owner in ('.', '..') or name in ('.', '..'):
        return ''
    if not _REPO_SEGMENT_RE.match(owner) or not _REPO_SEGMENT_RE.match(name):
        return ''
    return f'{owner}/{name}'


def get_github_repo(override=None) -> str:
    """获取当前生效的 GitHub 仓库 slug（优先 override，其次 config，最后默认常量）。"""
    if override is not None:
        return normalize_repo(str(override))
    cfg_repo = normalize_repo(str(config.get('github_repo') or ''))
    if cfg_repo:
        return cfg_repo
    return normalize_repo(GITHUB_REPO)


def get_github_repo_url(repo=None) -> str:
    """返回规范化后的 GitHub 仓库页面地址，未配置返回 ''。"""
    slug = get_github_repo(repo)
    if not slug:
        return ''
    return f'{GITHUB_WEB_BASE.rstrip("/")}/{slug}'


def get_local_release_notes() -> str:
    """返回内置的当前版本更新公告文本。"""
    return CURRENT_RELEASE_NOTES


def _parse_prerelease_key(prerelease: str) -> tuple:
    if not prerelease:
        return ()
    tokens = []
    for part in _VERSION_SPLIT_RE.split(prerelease.lower()):
        if not part:
            continue
        if part.isdigit():
            tokens.append((0, int(part), ''))
        else:
            tokens.append((1, 0, part))
    return tuple(tokens)


def parse_version(version_str: str) -> tuple[tuple[int, ...], int, str]:
    """解析语义化版本号，返回 (主数字段元组, 正式版标志 1/0, 预发布标识)。"""
    raw = (version_str or '').strip()
    if raw.startswith(('v', 'V')):
        raw = raw[1:].strip()
    raw = raw.split('+', 1)[0].strip()
    if not raw:
        return ((0,), 0, '')

    if '-' in raw:
        core_part, pre_part = raw.split('-', 1)
    else:
        core_part, pre_part = raw, ''

    nums = []
    for seg in core_part.split('.'):
        seg = seg.strip()
        if not seg:
            nums.append(0)
            continue
        m = re.match(r'^(\d+)(.*)$', seg)
        if m:
            nums.append(int(m.group(1)))
            tail = m.group(2).strip()
            if tail and not pre_part:
                pre_part = tail
        else:
            nums.append(0)
    if not nums:
        nums = [0]
    is_stable = 0 if pre_part.strip() else 1
    return (tuple(nums), is_stable, pre_part.strip().lower())


def is_newer_version(latest: str, current: str) -> bool:
    """判断 latest 是否严格高于 current。"""
    nums_l, stable_l, pre_l = parse_version(latest)
    nums_c, stable_c, pre_c = parse_version(current)

    max_len = max(len(nums_l), len(nums_c))
    padded_l = nums_l + (0,) * (max_len - len(nums_l))
    padded_c = nums_c + (0,) * (max_len - len(nums_c))
    if padded_l != padded_c:
        return padded_l > padded_c

    if stable_l != stable_c:
        return stable_l > stable_c
    if stable_l == 1:
        return False
    return _parse_prerelease_key(pre_l) > _parse_prerelease_key(pre_c)


def is_installer_asset(file_path_or_name: str) -> bool:
    """判断更新包是否为 Foxo 安装程序（按文件名关键字或尾部 FOXOSFX1 魔数识别）。"""
    raw = str(file_path_or_name or '').strip()
    if not raw:
        return False
    base = os.path.basename(raw).lower()
    if base.endswith('.exe') and ('setup' in base or 'installer' in base):
        return True
    try:
        if os.path.isfile(raw) and os.path.getsize(raw) >= len(FOXO_INSTALLER_TRAILER_MAGIC):
            with open(raw, 'rb') as f:
                f.seek(-len(FOXO_INSTALLER_TRAILER_MAGIC), os.SEEK_END)
                if f.read(len(FOXO_INSTALLER_TRAILER_MAGIC)) == FOXO_INSTALLER_TRAILER_MAGIC:
                    return True
    except OSError:
        pass
    return False


def select_release_asset(assets: list) -> dict | None:
    """按优先级筛选 Windows 更新包：foxo*setup*.exe -> *setup*.exe -> foxo*.exe -> *.exe -> foxo*.zip -> *.zip。"""
    if not isinstance(assets, list):
        return None
    valid = [
        a for a in assets
        if isinstance(a, dict)
        and str(a.get('browser_download_url') or '').strip()
        and str(a.get('name') or '').strip()
    ]
    if not valid:
        return None

    def _priority(asset):
        name = str(asset.get('name') or '').lower()
        is_foxo = 'foxo' in name
        is_setup = ('setup' in name) or ('installer' in name)
        if name.endswith('.exe'):
            if is_setup:
                return (0 if is_foxo else 1, len(name))
            return (2 if is_foxo else 3, len(name))
        if name.endswith('.zip'):
            return (4 if is_foxo else 5, len(name))
        return (99, len(name))

    ranked = sorted(valid, key=_priority)
    best = ranked[0]
    best_name = str(best.get('name') or '').lower()
    if best_name.endswith('.exe') or best_name.endswith('.zip'):
        return best
    return None


def build_mirror_url(mirror_prefix: str, target_url: str) -> str:
    """安全拼接镜像前缀与目标 URL，避免重复拼接。"""
    target = (target_url or '').strip()
    prefix = (mirror_prefix or '').strip()
    if not prefix or not target:
        return target
    norm_prefix = prefix.rstrip('/') + '/'
    if target.startswith(norm_prefix):
        return target
    return norm_prefix + target.lstrip('/')


def _mirror_source_label(mirror_prefix: str) -> str:
    host = urlparse(mirror_prefix).netloc or mirror_prefix.strip('/')
    return f'镜像源 ({host})'


def _strip_html(text: str) -> str:
    if not text:
        return ''
    text = re.sub(r'<\s*br\s*/?\s*>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'</\s*(p|li|div|h\d)\s*>', '\n', text, flags=re.IGNORECASE)
    text = _HTML_TAG_RE.sub('', text)
    text = html.unescape(text)
    lines = [line.rstrip() for line in text.splitlines()]
    cleaned = '\n'.join(lines).strip()
    return re.sub(r'\n{3,}', '\n\n', cleaned)


def _build_info_from_release_json(
    data: dict,
    cur_ver: str,
    slug: str,
    source_type: str,
    source_label: str,
    mirror_prefix: str = '',
) -> UpdateInfo:
    if not isinstance(data, dict):
        raise ValueError('无效的 Release JSON 响应')
    tag = str(data.get('tag_name') or '').strip()
    if not tag:
        raise ValueError('Release 响应缺少 tag_name')

    latest_ver = tag.lstrip('vV').strip() or tag
    has_update = is_newer_version(latest_ver, cur_ver)
    title = str(data.get('name') or tag).strip()
    notes = str(data.get('body') or '').strip() or get_local_release_notes()
    published = str(data.get('published_at') or data.get('created_at') or '').strip()
    default_rel_url = f'{GITHUB_WEB_BASE.rstrip("/")}/{slug}/releases/tag/{tag}'
    rel_url = _sanitize_http_url(str(data.get('html_url') or '').strip(), fallback=default_rel_url)
    asset = select_release_asset(data.get('assets') or [])
    asset_name = str(asset.get('name') or '').strip() if asset else ''
    asset_url = _sanitize_http_url(str(asset.get('browser_download_url') or '').strip()) if asset else ''
    asset_size = int(asset.get('size') or 0) if asset else 0

    return UpdateInfo(
        status='update_available' if has_update else 'up_to_date',
        current_version=cur_ver,
        latest_version=latest_ver,
        has_update=has_update,
        release_title=title,
        release_notes=notes,
        published_at=published,
        release_url=rel_url,
        asset_name=asset_name,
        asset_url=asset_url,
        asset_size=asset_size,
        source_type=source_type,
        source_label=source_label,
        mirror_prefix=mirror_prefix,
    )


def _find_atom_child(elem, local_name: str):
    for child in elem:
        tag = child.tag.rsplit('}', 1)[-1]
        if tag == local_name:
            return child
    return None


def _parse_releases_atom(
    atom_text: str,
    cur_ver: str,
    slug: str,
    source_label: str,
    mirror_prefix: str,
) -> UpdateInfo:
    root = ET.fromstring(atom_text)
    entry = _find_atom_child(root, 'entry')
    if entry is None:
        raise ValueError('releases.atom 中未找到版本条目')

    link_href = ''
    link_el = _find_atom_child(entry, 'link')
    if link_el is not None:
        link_href = str(link_el.attrib.get('href') or '').strip()

    id_el = _find_atom_child(entry, 'id')
    id_text = (id_el.text or '').strip() if id_el is not None else ''

    tag = ''
    for candidate in (link_href, id_text):
        if '/releases/tag/' in candidate:
            tag = candidate.rsplit('/releases/tag/', 1)[-1].split('?', 1)[0].strip('/')
            break
        if candidate and '/' in candidate:
            tail = candidate.rstrip('/').rsplit('/', 1)[-1]
            if tail:
                tag = tail
                break

    if not tag:
        raise ValueError('releases.atom 条目缺少版本号标签')

    title_el = _find_atom_child(entry, 'title')
    updated_el = _find_atom_child(entry, 'updated')
    content_el = _find_atom_child(entry, 'content')

    title = ((title_el.text or '').strip() if title_el is not None else '') or tag
    updated = ((updated_el.text or '').strip() if updated_el is not None else '')
    raw_content = ((content_el.text or '') if content_el is not None else '')
    notes = _strip_html(raw_content) or get_local_release_notes()

    latest_ver = tag.lstrip('vV').strip() or tag
    has_update = is_newer_version(latest_ver, cur_ver)
    default_rel_url = f'{GITHUB_WEB_BASE.rstrip("/")}/{slug}/releases/tag/{tag}'
    rel_url = _sanitize_http_url(link_href, fallback=default_rel_url)
    asset_url = f'{GITHUB_WEB_BASE.rstrip("/")}/{slug}/releases/download/{tag}/{DEFAULT_RELEASE_ASSET_NAME}'

    return UpdateInfo(
        status='update_available' if has_update else 'up_to_date',
        current_version=cur_ver,
        latest_version=latest_ver,
        has_update=has_update,
        release_title=title,
        release_notes=notes,
        published_at=updated,
        release_url=rel_url,
        asset_name=DEFAULT_RELEASE_ASSET_NAME,
        asset_url=asset_url,
        asset_size=0,
        source_type='mirror',
        source_label=source_label,
        mirror_prefix=mirror_prefix,
    )


def check_for_updates(
    current_version=None,
    repo=None,
    mirrors=None,
    timeout: float = 8.0,
    session=None,
) -> UpdateInfo:
    """检查更新：默认先请求 GitHub 官方源，网络异常或限流时自动切换镜像源。"""
    cur_ver = (current_version or __version__ or '0.7.0').strip()
    slug = get_github_repo(repo)
    if not slug:
        return UpdateInfo(
            status='unconfigured',
            current_version=cur_ver,
            release_notes=get_local_release_notes(),
        )

    http = session or requests
    api_url = f'{GITHUB_API_BASE.rstrip("/")}/repos/{slug}/releases/latest'
    atom_url = f'{GITHUB_WEB_BASE.rstrip("/")}/{slug}/releases.atom'
    api_headers = {
        'Accept': 'application/vnd.github+json',
        'User-Agent': f'Foxo/{cur_ver}',
    }
    atom_headers = {
        'Accept': 'application/atom+xml, application/xml, text/xml',
        'User-Agent': f'Foxo/{cur_ver}',
    }

    errors = []

    # 1. 优先尝试 GitHub 官方 API
    try:
        resp = http.get(api_url, headers=api_headers, timeout=timeout)
        if resp.status_code == 404:
            return UpdateInfo(
                status='error',
                current_version=cur_ver,
                release_notes=get_local_release_notes(),
                source_type='github',
                source_label='GitHub 官方源',
                error='仓库暂无已发布版本',
            )
        if resp.status_code == 200:
            data = resp.json()
            return _build_info_from_release_json(
                data,
                cur_ver=cur_ver,
                slug=slug,
                source_type='github',
                source_label='GitHub 官方源',
                mirror_prefix='',
            )
        errors.append(f'GitHub 官方源 HTTP {resp.status_code}')
    except Exception as exc:
        errors.append(f'GitHub 官方源: {exc}')

    # 2. 官方源失败后，自动依次回退镜像源
    mirror_list = list(mirrors if mirrors is not None else GITHUB_MIRRORS)
    for mirror in mirror_list:
        prefix = (mirror or '').strip()
        if not prefix:
            continue
        source_lbl = _mirror_source_label(prefix)

        # 先尝试通过镜像代理 GitHub API JSON
        try:
            mirrored_api = build_mirror_url(prefix, api_url)
            resp_m = http.get(mirrored_api, headers=api_headers, timeout=timeout)
            if resp_m.status_code == 200:
                data_m = resp_m.json()
                if isinstance(data_m, dict) and data_m.get('tag_name'):
                    return _build_info_from_release_json(
                        data_m,
                        cur_ver=cur_ver,
                        slug=slug,
                        source_type='mirror',
                        source_label=source_lbl,
                        mirror_prefix=prefix,
                    )
        except Exception as exc_api:
            errors.append(f'{source_lbl} API: {exc_api}')

        # 再尝试镜像代理 releases.atom
        try:
            mirrored_atom = build_mirror_url(prefix, atom_url)
            resp_a = http.get(mirrored_atom, headers=atom_headers, timeout=timeout)
            if resp_a.status_code == 200:
                return _parse_releases_atom(
                    resp_a.text,
                    cur_ver=cur_ver,
                    slug=slug,
                    source_label=source_lbl,
                    mirror_prefix=prefix,
                )
            errors.append(f'{source_lbl} Atom HTTP {resp_a.status_code}')
        except Exception as exc_atom:
            errors.append(f'{source_lbl} Atom: {exc_atom}')

    return UpdateInfo(
        status='error',
        current_version=cur_ver,
        release_notes=get_local_release_notes(),
        error='；'.join(errors) if errors else '无法连接到更新源',
    )


def _validate_downloaded_file(file_path: str, file_name: str, expected_sha256: str = ''):
    if not os.path.isfile(file_path) or os.path.getsize(file_path) <= 0:
        raise ValueError('下载的文件为空')
    lower = (file_name or '').lower()
    if lower.endswith('.exe'):
        with open(file_path, 'rb') as f:
            magic = f.read(2)
        if magic != b'MZ':
            raise ValueError('下载文件不是有效的 Windows 可执行程序')
        _verify_foxo_installer_trailer_sha256(
            file_path,
            require_trailer=is_installer_asset(file_name),
        )
    elif lower.endswith('.zip'):
        if not zipfile.is_zipfile(file_path):
            raise ValueError('下载文件不是有效的 ZIP 压缩包')
    expected_hash = str(expected_sha256 or '').strip().lower()
    if expected_hash:
        sha = hashlib.sha256()
        with open(file_path, 'rb') as f:
            while True:
                chunk = f.read(262144)
                if not chunk:
                    break
                sha.update(chunk)
        actual_hash = sha.hexdigest().lower()
        if actual_hash != expected_hash:
            raise ValueError(f'下载文件 SHA-256 校验失败（期望 {expected_hash[:12]}，实际 {actual_hash[:12]}）')


def download_update_asset(
    asset_url: str,
    dest_dir: str,
    asset_name: str = '',
    preferred_mirror: str = '',
    prefer_mirror_first: bool = False,
    mirrors=None,
    progress_cb=None,
    cancel_event=None,
    timeout: float = 15.0,
    session=None,
    expected_sha256: str = '',
) -> tuple[str, str]:
    """流式下载更新包并校验完整性；支持官方源与镜像源自动回退。"""
    raw_url = _sanitize_http_url((asset_url or '').strip())
    if not raw_url:
        raise ValueError('缺少有效的安装包下载地址')
    if cancel_event is not None and cancel_event.is_set():
        raise RuntimeError('下载已取消')

    fname = os.path.basename((asset_name or '').strip())
    if not fname:
        fname = os.path.basename(urlparse(raw_url).path) or 'Foxo_update.exe'

    os.makedirs(dest_dir, exist_ok=True)
    dest_path = os.path.join(dest_dir, fname)
    part_path = dest_path + '.part'

    mirror_list = [str(m).strip() for m in (mirrors if mirrors is not None else GITHUB_MIRRORS) if str(m).strip()]
    pref = (preferred_mirror or '').strip()

    candidates = []
    if prefer_mirror_first and pref:
        candidates.append((build_mirror_url(pref, raw_url), _mirror_source_label(pref)))
        for m in mirror_list:
            if m != pref:
                candidates.append((build_mirror_url(m, raw_url), _mirror_source_label(m)))
        candidates.append((raw_url, 'GitHub 官方源'))
    else:
        candidates.append((raw_url, 'GitHub 官方源'))
        if pref:
            candidates.append((build_mirror_url(pref, raw_url), _mirror_source_label(pref)))
        for m in mirror_list:
            if m != pref:
                candidates.append((build_mirror_url(m, raw_url), _mirror_source_label(m)))

    seen_urls = set()
    unique_candidates = []
    for u, lbl in candidates:
        if u not in seen_urls:
            seen_urls.add(u)
            unique_candidates.append((u, lbl))

    http = session or requests
    headers = {'User-Agent': f'Foxo/{__version__}'}
    errors = []

    for cand_url, src_label in unique_candidates:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError('下载已取消')

        if os.path.exists(part_path):
            try:
                os.remove(part_path)
            except OSError:
                pass

        resp = None
        try:
            resp = http.get(cand_url, stream=True, timeout=timeout, headers=headers)
            if resp.status_code >= 400:
                raise RuntimeError(f'HTTP {resp.status_code}')
            total_bytes = int(resp.headers.get('Content-Length') or 0)
            downloaded = 0

            with open(part_path, 'wb') as out_f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if cancel_event is not None and cancel_event.is_set():
                        raise RuntimeError('下载已取消')
                    if not chunk:
                        continue
                    out_f.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb is not None:
                        progress_cb(downloaded, total_bytes, src_label)

            if cancel_event is not None and cancel_event.is_set():
                raise RuntimeError('下载已取消')
            if total_bytes > 0 and downloaded < total_bytes:
                raise ValueError(f'下载不完整（已下载 {downloaded} / {total_bytes} 字节）')

            _validate_downloaded_file(part_path, fname, expected_sha256=expected_sha256)
            os.replace(part_path, dest_path)
            return dest_path, src_label
        except RuntimeError as exc:
            if os.path.exists(part_path):
                try:
                    os.remove(part_path)
                except OSError:
                    pass
            if str(exc) == '下载已取消' or (cancel_event is not None and cancel_event.is_set()):
                raise RuntimeError('下载已取消')
            errors.append(f'{src_label}: {exc}')
        except Exception as exc:
            if os.path.exists(part_path):
                try:
                    os.remove(part_path)
                except OSError:
                    pass
            errors.append(f'{src_label}: {exc}')
        finally:
            if resp is not None:
                try:
                    resp.close()
                except Exception:
                    pass

    raise RuntimeError('下载更新失败: ' + ('；'.join(errors) if errors else '未知错误'))


def prepare_windows_exe_update(
    downloaded_path: str,
    target_exe: str | None = None,
    pid: int | None = None,
    staging_dir: str | None = None,
) -> tuple[str, str]:
    """解压或复制新版本可执行文件并生成标准 CRLF 换行的 Windows 替换重启脚本。"""
    src_path = os.path.abspath(downloaded_path)
    if not os.path.isfile(src_path):
        raise FileNotFoundError(f'未找到已下载的更新文件: {src_path}')

    tgt_exe = os.path.abspath(target_exe or sys.executable)
    cur_pid = int(pid if pid is not None else os.getpid())
    stage_root = os.path.abspath(staging_dir or os.path.join(APP_DIR, '_update'))
    os.makedirs(stage_root, exist_ok=True)

    bat_path = os.path.join(stage_root, 'apply_update.bat')
    bat_encoding = locale.getpreferredencoding(False) or 'utf-8'

    if is_installer_asset(src_path):
        staged_setup = os.path.join(stage_root, 'Foxo_Setup_Update.exe')
        if os.path.abspath(src_path) != os.path.abspath(staged_setup):
            shutil.copy2(src_path, staged_setup)
        with open(staged_setup, 'rb') as f:
            if f.read(2) != b'MZ':
                raise ValueError('更新安装程序不是有效的 Windows 可执行文件')
        install_dir = os.path.dirname(tgt_exe)
        safe_setup = _escape_bat_var_value(staged_setup)
        safe_dir = _escape_bat_var_value(install_dir)
        # 写入 UTF-8 伴随启动清单，供 launch_update_script 绕过 cmd.exe 编码限制直接拉起安装程序
        meta_path = os.path.join(stage_root, _UPDATE_LAUNCH_META_NAME)
        with open(meta_path, 'w', encoding='utf-8') as mf:
            json.dump(
                {
                    'kind': 'installer',
                    'setup_exe': staged_setup,
                    'install_dir': install_dir,
                    'wait_pid': cur_pid,
                },
                mf,
                ensure_ascii=False,
            )
        # 同步保留标准 CRLF 批处理脚本兼容外部/脚本调用
        lines = [
            '@echo off',
            'setlocal',
            f'set "TARGET_PID={cur_pid}"',
            f'set "SETUP_EXE={safe_setup}"',
            f'set "INSTALL_DIR={safe_dir}"',
            'start "" "%SETUP_EXE%" /SILENT /DIR="%INSTALL_DIR%" /WAITPID=%TARGET_PID%',
            'del /f /q "%~f0" >NUL 2>&1',
        ]
        bat_text = '\r\n'.join(lines) + '\r\n'
        with open(bat_path, 'w', encoding=bat_encoding, errors='replace', newline='') as f:
            f.write(bat_text)
        return bat_path, staged_setup

    staged_exe = os.path.join(stage_root, 'Foxo_new.exe')
    if src_path.lower().endswith('.zip'):
        with zipfile.ZipFile(src_path, 'r') as zf:
            exe_members = [n for n in zf.namelist() if n.lower().endswith('.exe') and not n.endswith('/')]
            if not exe_members:
                raise ValueError('更新压缩包中未找到 .exe 可执行文件')
            preferred = [n for n in exe_members if os.path.basename(n).lower() == 'foxo.exe']
            chosen = preferred[0] if preferred else exe_members[0]
            with zf.open(chosen, 'r') as z_src, open(staged_exe, 'wb') as out_f:
                shutil.copyfileobj(z_src, out_f)
    else:
        if os.path.abspath(src_path) != os.path.abspath(staged_exe):
            shutil.copy2(src_path, staged_exe)

    with open(staged_exe, 'rb') as f:
        if f.read(2) != b'MZ':
            raise ValueError('更新包不是有效的 Windows 可执行文件')

    bak_exe = tgt_exe + '.bak'
    safe_staged_exe = _escape_bat_var_value(staged_exe)
    safe_tgt_exe = _escape_bat_var_value(tgt_exe)
    safe_bak_exe = _escape_bat_var_value(bak_exe)
    safe_src_path = _escape_bat_var_value(src_path)

    # 清理可能残留的安装器启动清单，避免误走直拉分支
    stale_meta = os.path.join(stage_root, _UPDATE_LAUNCH_META_NAME)
    if os.path.exists(stale_meta):
        try:
            os.remove(stale_meta)
        except OSError:
            pass

    # 不使用 chcp 65001 并强制 CRLF，避免 cmd.exe 解析截断命令
    lines = [
        '@echo off',
        'setlocal',
        f'set "TARGET_PID={cur_pid}"',
        f'set "NEW_EXE={safe_staged_exe}"',
        f'set "TARGET_EXE={safe_tgt_exe}"',
        f'set "BAK_EXE={safe_bak_exe}"',
        'set /a RETRIES=0',
        ':wait_loop',
        'tasklist /FI "PID eq %TARGET_PID%" 2>NUL | findstr /R /C:" %TARGET_PID% " >NUL',
        'if errorlevel 1 goto do_replace',
        'set /a RETRIES+=1',
        'if %RETRIES% GEQ 60 goto do_replace',
        'ping 127.0.0.1 -n 2 >NUL',
        'goto wait_loop',
        ':do_replace',
        'if exist "%BAK_EXE%" del /f /q "%BAK_EXE%" >NUL 2>&1',
        'if exist "%TARGET_EXE%" move /y "%TARGET_EXE%" "%BAK_EXE%" >NUL 2>&1',
        'move /y "%NEW_EXE%" "%TARGET_EXE%" >NUL 2>&1',
        'if errorlevel 1 (',
        '    if exist "%BAK_EXE%" move /y "%BAK_EXE%" "%TARGET_EXE%" >NUL 2>&1',
        '    goto cleanup',
        ')',
        'if exist "%BAK_EXE%" del /f /q "%BAK_EXE%" >NUL 2>&1',
        'start "" "%TARGET_EXE%"',
        ':cleanup',
        f'if exist "{safe_src_path}" del /f /q "{safe_src_path}" >NUL 2>&1',
        'del /f /q "%~f0" >NUL 2>&1',
    ]
    bat_text = '\r\n'.join(lines) + '\r\n'
    with open(bat_path, 'w', encoding=bat_encoding, errors='replace', newline='') as f:
        f.write(bat_text)

    return bat_path, staged_exe


def cleanup_stale_update_dir(app_dir: str | None = None) -> bool:
    """清理上次自动更新遗留的 _update 临时目录，避免长期占用磁盘空间。"""
    root = os.path.abspath(app_dir or APP_DIR)
    update_dir = os.path.join(root, '_update')
    if not os.path.isdir(update_dir):
        return False
    try:
        shutil.rmtree(update_dir, ignore_errors=False)
        return True
    except OSError:
        return False


def launch_update_script(bat_path: str):
    """在后台独立进程启动更新：安装程序优先直传参数启动（免受 cmd.exe ANSI 编码与特殊字符影响），其余回退批处理。"""
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'DETACHED_PROCESS', 0)
    meta_path = os.path.join(os.path.dirname(os.path.abspath(bat_path)), _UPDATE_LAUNCH_META_NAME)
    if os.path.isfile(meta_path):
        try:
            with open(meta_path, 'r', encoding='utf-8') as mf:
                meta = json.load(mf)
            if isinstance(meta, dict) and meta.get('kind') == 'installer':
                setup_exe = str(meta.get('setup_exe') or '').strip()
                install_dir = str(meta.get('install_dir') or '').strip()
                wait_pid = int(meta.get('wait_pid') or 0)
                if setup_exe and os.path.isfile(setup_exe) and install_dir:
                    cmd = [setup_exe, '/SILENT', f'/DIR={install_dir}']
                    if wait_pid > 0:
                        cmd.append(f'/WAITPID={wait_pid}')
                    subprocess.Popen(cmd, creationflags=flags)
                    return
        except Exception:
            pass
    subprocess.Popen(['cmd.exe', '/c', bat_path], creationflags=flags)
