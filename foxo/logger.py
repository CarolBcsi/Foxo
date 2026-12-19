"""本地运行日志落盘、滚动淘汰与脱敏导出模块（零外部依赖）"""

from __future__ import annotations

import copy
import datetime
import json
import logging
import os
import platform
import re
import sys
import threading
import time
import traceback
import zipfile

from foxo import __version__
from foxo.config import IS_FROZEN, LOGS_DIR, config

LOG_FILE_PREFIX = 'foxo_'
LOG_FILE_EXT = '.log'
LOG_MAX_FILE_BYTES = 2 * 1024 * 1024        # 单个日志文件上限 2 MB
LOG_DEFAULT_MAX_FILES = 10                  # 默认最多保留 10 个日志文件
LOG_MIN_FILES = 3
LOG_MAX_FILES_LIMIT = 30
LOG_MAX_TOTAL_BYTES = 20 * 1024 * 1024      # 总日志体积兜底上限 20 MB

# 常见密钥/凭据脱敏正则（导出日志供用户上传排查问题时强制脱敏）
_RE_BEARER = re.compile(r'(Bearer\s+)[A-Za-z0-9._\-+/=]{6,}', re.IGNORECASE)
_RE_SK_KEY = re.compile(r'\bsk-[A-Za-z0-9_\-]{8,}\b')
_RE_GEMINI_KEY = re.compile(r'\bAIza[0-9A-Za-z_\-]{20,}\b')
_RE_XAI_KEY = re.compile(r'\bxai-[0-9A-Za-z_\-]{12,}\b')
_RE_DEEPL_KEY = re.compile(
    r'\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}:fx\b'
)
_RE_KV_SECRET = re.compile(
    r'(["\']?(?:x-api-key|api[_-]?key|app[_-]?id|appid|app[_-]?secret|app[_-]?key|secret|authorization|'
    r'deepl-auth-key|access[_-]?token|refresh[_-]?token|password|passwd|token)["\']?'
    r'\s*[:=]\s*["\']?)([^"\'\s,;&}\]]{4,})(["\']?)',
    re.IGNORECASE,
)

_SENSITIVE_CFG_KEYS = {
    'api_key', 'apikey', 'x-api-key', 'secret', 'appid', 'app_id', 'app_secret', 'app_key',
    'token', 'password', 'passwd', 'email', 'authorization',
}


def _clamp_max_files(val) -> int:
    try:
        n = int(val)
    except (TypeError, ValueError):
        n = LOG_DEFAULT_MAX_FILES
    return max(LOG_MIN_FILES, min(LOG_MAX_FILES_LIMIT, n))


def _format_bytes(num_bytes: int) -> str:
    n = max(0, int(num_bytes or 0))
    if n < 1024:
        return f'{n} B'
    if n < 1024 * 1024:
        return f'{n / 1024.0:.1f} KB'
    return f'{n / (1024.0 * 1024.0):.2f} MB'


def _is_foxo_log_name(fname: str) -> bool:
    return fname.startswith(LOG_FILE_PREFIX) and fname.endswith(LOG_FILE_EXT)


def list_log_files(logs_dir: str | None = None) -> list[str]:
    """列出指定目录下的 Foxo 日志文件，按 (mtime, 文件名) 从旧到新排序"""
    target_dir = logs_dir or LOGS_DIR
    if not target_dir or not os.path.isdir(target_dir):
        return []
    entries = []
    try:
        for fname in os.listdir(target_dir):
            if not _is_foxo_log_name(fname):
                continue
            fpath = os.path.join(target_dir, fname)
            if not os.path.isfile(fpath):
                continue
            try:
                st = os.stat(fpath)
                entries.append((float(st.st_mtime), fname, fpath))
            except OSError:
                continue
    except OSError:
        return []
    entries.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in entries]


def prune_old_logs(
    logs_dir: str | None = None,
    max_files: int | None = None,
    max_total_bytes: int | None = None,
    keep_paths=None,
) -> list[str]:
    """按文件数量上限与总大小上限删除最早的日志文件，始终保护当前活跃日志文件"""
    target_dir = logs_dir or LOGS_DIR
    files = list_log_files(target_dir)
    if not files:
        return []

    limit_files = _clamp_max_files(
        config.get('log_max_files', LOG_DEFAULT_MAX_FILES) if max_files is None else max_files
    )
    if max_total_bytes is None:
        limit_bytes = min(max(LOG_MAX_FILE_BYTES, limit_files * LOG_MAX_FILE_BYTES), LOG_MAX_TOTAL_BYTES)
    else:
        limit_bytes = max(1, int(max_total_bytes))

    protected = set()
    if keep_paths:
        for p in keep_paths:
            if p:
                protected.add(os.path.normcase(os.path.abspath(p)))
    active_path = _manager.current_log_path()
    if active_path and os.path.normcase(os.path.dirname(os.path.abspath(active_path))) == os.path.normcase(os.path.abspath(target_dir)):
        protected.add(os.path.normcase(os.path.abspath(active_path)))

    # 始终至少保留最新的一份日志文件
    newest_norm = os.path.normcase(os.path.abspath(files[-1]))
    protected.add(newest_norm)

    sizes: dict[str, int] = {}
    total_bytes = 0
    for fpath in files:
        try:
            sz = int(os.path.getsize(fpath))
        except OSError:
            sz = 0
        sizes[fpath] = sz
        total_bytes += sz

    remaining = list(files)
    removed: list[str] = []

    for fpath in files:
        if len(remaining) <= limit_files and total_bytes <= limit_bytes:
            break
        if os.path.normcase(os.path.abspath(fpath)) in protected:
            continue
        try:
            os.remove(fpath)
            removed.append(fpath)
            remaining.remove(fpath)
            total_bytes = max(0, total_bytes - sizes.get(fpath, 0))
        except OSError:
            continue

    return removed


def get_log_stats(logs_dir: str | None = None) -> dict:
    """返回当前日志目录的文件数、总大小与上限统计"""
    target_dir = logs_dir or LOGS_DIR
    files = list_log_files(target_dir)
    total_bytes = 0
    for fpath in files:
        try:
            total_bytes += int(os.path.getsize(fpath))
        except OSError:
            continue
    return {
        'count': len(files),
        'total_bytes': total_bytes,
        'size_text': _format_bytes(total_bytes),
        'logs_dir': target_dir,
        'current_log': _manager.current_log_path(),
        'max_files': _clamp_max_files(config.get('log_max_files', LOG_DEFAULT_MAX_FILES)),
    }


def sanitize_log_text(text: str) -> str:
    """对日志文本中的常见 API Key / Bearer Token / Secret 字段进行脱敏"""
    if not text:
        return ''
    out = _RE_BEARER.sub(r'\1[REDACTED]', text)
    out = _RE_SK_KEY.sub('sk-[REDACTED]', out)
    out = _RE_GEMINI_KEY.sub('AIza[REDACTED]', out)
    out = _RE_XAI_KEY.sub('xai-[REDACTED]', out)
    out = _RE_DEEPL_KEY.sub('[REDACTED]:fx', out)
    out = _RE_KV_SECRET.sub(r'\1[REDACTED]\3', out)
    return out


def sanitize_config_snapshot(cfg: dict | None) -> dict:
    """深拷贝配置并脱敏所有密钥/凭据类字段"""
    if not isinstance(cfg, dict):
        return {}

    def _scrub(obj):
        if isinstance(obj, dict):
            cleaned = {}
            for k, v in obj.items():
                k_low = str(k).lower()
                is_sensitive = (
                    k_low in _SENSITIVE_CFG_KEYS
                    or any(tok in k_low for tok in ('api_key', 'apikey', 'secret', 'token', 'password', 'appid'))
                )
                if is_sensitive and isinstance(v, str):
                    cleaned[k] = '<REDACTED>' if v.strip() else ''
                else:
                    cleaned[k] = _scrub(v)
            return cleaned
        if isinstance(obj, list):
            return [_scrub(item) for item in obj]
        if isinstance(obj, str):
            return sanitize_log_text(obj)
        return copy.deepcopy(obj)

    return _scrub(cfg)


def export_logs_zip(
    dest_path: str,
    logs_dir: str | None = None,
    config_snapshot: dict | None = None,
    extra_info: dict | None = None,
) -> dict:
    """将全部脱敏后的日志文件与环境诊断信息打包导出为 ZIP"""
    flush_logging()
    target_dir = logs_dir or LOGS_DIR
    files = list_log_files(target_dir)
    stats = get_log_stats(target_dir)

    diag = {
        'exported_at': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'app_version': f'Foxo v{__version__}',
        'platform': platform.platform(),
        'python_version': platform.python_version(),
        'is_frozen': bool(IS_FROZEN),
        'log_stats': {
            'count': stats['count'],
            'total_bytes': stats['total_bytes'],
            'size_text': stats['size_text'],
            'max_files': stats['max_files'],
        },
        'extra_info': sanitize_config_snapshot(extra_info) if isinstance(extra_info, dict) else {},
        'config': sanitize_config_snapshot(config if config_snapshot is None else config_snapshot),
    }

    dest_parent = os.path.dirname(os.path.abspath(dest_path))
    if dest_parent:
        os.makedirs(dest_parent, exist_ok=True)

    exported_count = 0
    with zipfile.ZipFile(dest_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('diagnostics.json', json.dumps(diag, ensure_ascii=False, indent=2))
        if files:
            for fpath in files:
                try:
                    with open(fpath, 'r', encoding='utf-8', errors='replace') as rf:
                        raw_text = rf.read()
                    safe_text = sanitize_log_text(raw_text)
                    zf.writestr(f'logs/{os.path.basename(fpath)}', safe_text.encode('utf-8'))
                    exported_count += 1
                except OSError:
                    continue
        if exported_count == 0:
            zf.writestr(
                'README.txt',
                '当前日志目录暂无历史日志文件，本压缩包已附带脱敏后的环境诊断信息（diagnostics.json）。\n',
            )

    zip_bytes = os.path.getsize(dest_path) if os.path.isfile(dest_path) else 0
    return {
        'path': dest_path,
        'log_count': exported_count,
        'zip_bytes': int(zip_bytes),
    }


class _TeeStream:
    """线程安全的 stdout/stderr 双向镜像流：保留控制台输出并按线程独立缓冲写入日志文件"""

    def __init__(self, orig_stream, manager: '_LogManager', tag: str):
        self._orig = orig_stream
        self._manager = manager
        self._tag = tag
        self._tls = threading.local()
        self.encoding = getattr(orig_stream, 'encoding', None) or 'utf-8'

    def write(self, data):
        if not isinstance(data, str):
            data = str(data)
        if self._orig is not None:
            try:
                self._orig.write(data)
            except Exception:
                pass
        if not data:
            return 0
        buf = getattr(self._tls, 'buf', '') + data
        lines_to_log = []
        while '\n' in buf:
            line, buf = buf.split('\n', 1)
            lines_to_log.append(line.rstrip('\r'))
        self._tls.buf = buf
        for line in lines_to_log:
            if line:
                self._manager.write_line(self._tag, line)
        return len(data)

    def flush(self):
        if self._orig is not None:
            try:
                self._orig.flush()
            except Exception:
                pass
        pending = getattr(self._tls, 'buf', '')
        if pending:
            self._tls.buf = ''
            pending = pending.rstrip('\r\n')
            if pending:
                self._manager.write_line(self._tag, pending)
        self._manager.flush()

    def isatty(self):
        if self._orig is not None:
            try:
                return bool(self._orig.isatty())
            except Exception:
                pass
        return False

    def __getattr__(self, name):
        if self._orig is not None:
            return getattr(self._orig, name)
        raise AttributeError(name)


class _LogFileHandler(logging.Handler):
    """将标准库 logging 消息转发至 _LogManager"""

    def __init__(self, manager: '_LogManager'):
        super().__init__(level=logging.INFO)
        self._manager = manager

    def emit(self, record):
        try:
            msg = self.format(record)
            self._manager.write_line(record.levelname, msg)
        except Exception:
            pass


class _LogManager:
    """单进程日志落盘与自动滚动管理器"""

    def __init__(self):
        self._lock = threading.RLock()
        self._installed = False
        self._logs_dir: str | None = None
        self._max_files_override: int | None = None
        self._max_file_bytes: int = LOG_MAX_FILE_BYTES
        self._fp = None
        self._current_path: str | None = None
        self._current_bytes: int = 0
        self._last_flush_mono: float = 0.0
        self._session_prefix: str = ''
        self._roll_index: int = 0
        self._orig_stdout = None
        self._orig_stderr = None
        self._orig_excepthook = None
        self._orig_threading_excepthook = None
        self._log_handler: _LogFileHandler | None = None

    def current_log_path(self) -> str | None:
        with self._lock:
            return self._current_path

    def _effective_max_files(self) -> int:
        if self._max_files_override is not None:
            return _clamp_max_files(self._max_files_override)
        return _clamp_max_files(config.get('log_max_files', LOG_DEFAULT_MAX_FILES))

    def _open_new_file_locked(self, header_note: str = 'startup') -> str | None:
        if not self._logs_dir:
            return None
        try:
            os.makedirs(self._logs_dir, exist_ok=True)
        except OSError:
            return None

        if self._fp is not None:
            try:
                self._fp.flush()
                self._fp.close()
            except Exception:
                pass
            self._fp = None

        if self._roll_index == 0:
            fname = f'{self._session_prefix}{LOG_FILE_EXT}'
        else:
            fname = f'{self._session_prefix}_{self._roll_index:02d}{LOG_FILE_EXT}'
        self._roll_index += 1
        fpath = os.path.join(self._logs_dir, fname)

        try:
            fp = open(fpath, 'a', encoding='utf-8', errors='replace')
        except OSError:
            return None

        self._fp = fp
        self._current_path = fpath
        header = (
            f'===== Foxo v{__version__} Log ({header_note}) | '
            f'{datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")} | '
            f'OS={platform.platform()} | Python={platform.python_version()} | '
            f'Frozen={bool(IS_FROZEN)} =====\n'
        )
        try:
            encoded = header.encode('utf-8')
            fp.write(header)
            fp.flush()
            self._current_bytes = len(encoded)
        except Exception:
            self._current_bytes = 0

        try:
            prune_old_logs(
                logs_dir=self._logs_dir,
                max_files=self._effective_max_files(),
                keep_paths={fpath},
            )
        except Exception:
            pass
        return fpath

    def install(
        self,
        logs_dir: str | None = None,
        max_files: int | None = None,
        max_file_bytes: int | None = None,
    ) -> str | None:
        with self._lock:
            if self._installed:
                return self._current_path
            self._logs_dir = logs_dir or LOGS_DIR
            self._max_files_override = max_files
            self._max_file_bytes = max(1024, int(max_file_bytes)) if max_file_bytes is not None else LOG_MAX_FILE_BYTES
            stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
            self._session_prefix = f'{LOG_FILE_PREFIX}{stamp}_{os.getpid()}'
            self._roll_index = 0

            fpath = self._open_new_file_locked(header_note='startup')
            if fpath is None:
                return None

            self._orig_stdout = sys.stdout
            self._orig_stderr = sys.stderr
            sys.stdout = _TeeStream(self._orig_stdout, self, 'OUT')
            sys.stderr = _TeeStream(self._orig_stderr, self, 'ERR')

            self._orig_excepthook = sys.excepthook
            sys.excepthook = self._handle_exception

            if hasattr(threading, 'excepthook'):
                self._orig_threading_excepthook = threading.excepthook
                threading.excepthook = self._handle_thread_exception

            root_logger = logging.getLogger()
            handler = _LogFileHandler(self)
            handler.setFormatter(logging.Formatter('%(name)s: %(message)s'))
            root_logger.addHandler(handler)
            if root_logger.level == logging.NOTSET or root_logger.level > logging.INFO:
                root_logger.setLevel(logging.INFO)
            logging.getLogger('urllib3').setLevel(logging.WARNING)
            self._log_handler = handler

            self._installed = True
            return fpath

    def write_line(self, tag: str, line: str):
        ts = datetime.datetime.now().strftime('%H:%M:%S.%f')[:-3]
        formatted = f'[{ts}] [{tag}] {line}\n'
        byte_len = len(formatted.encode('utf-8', errors='replace'))
        with self._lock:
            if self._fp is None:
                return
            if self._current_bytes > 0 and (self._current_bytes + byte_len) > self._max_file_bytes:
                self._open_new_file_locked(header_note='rotated')
                if self._fp is None:
                    return
            try:
                self._fp.write(formatted)
                now_mono = time.monotonic()
                if tag in ('ERR', 'EXC', 'ERROR', 'CRITICAL') or (now_mono - self._last_flush_mono) >= 0.25:
                    self._fp.flush()
                    self._last_flush_mono = now_mono
                self._current_bytes += byte_len
            except Exception:
                pass

    def _handle_exception(self, exc_type, exc_value, exc_tb):
        try:
            tb_text = ''.join(traceback.format_exception(exc_type, exc_value, exc_tb)).rstrip()
            for line in tb_text.splitlines():
                self.write_line('EXC', line)
            self.flush()
        except Exception:
            pass
        if self._orig_excepthook is not None:
            try:
                self._orig_excepthook(exc_type, exc_value, exc_tb)
            except Exception:
                pass

    def _handle_thread_exception(self, args):
        try:
            tname = getattr(getattr(args, 'thread', None), 'name', 'thread')
            tb_text = ''.join(
                traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)
            ).rstrip()
            self.write_line('EXC', f'Unhandled exception in thread {tname}:')
            for line in tb_text.splitlines():
                self.write_line('EXC', line)
            self.flush()
        except Exception:
            pass
        if self._orig_threading_excepthook is not None:
            try:
                self._orig_threading_excepthook(args)
            except Exception:
                pass

    def flush(self):
        with self._lock:
            if self._fp is not None:
                try:
                    self._fp.flush()
                except Exception:
                    pass

    def clear(self, logs_dir: str | None = None) -> int:
        target_dir = logs_dir or self._logs_dir or LOGS_DIR
        removed_count = 0
        with self._lock:
            was_same_dir = (
                self._installed
                and self._logs_dir is not None
                and os.path.normcase(os.path.abspath(self._logs_dir)) == os.path.normcase(os.path.abspath(target_dir))
            )
            if was_same_dir and self._fp is not None:
                try:
                    self._fp.flush()
                    self._fp.close()
                except Exception:
                    pass
                self._fp = None
                self._current_path = None
                self._current_bytes = 0

            for fpath in list_log_files(target_dir):
                try:
                    os.remove(fpath)
                    removed_count += 1
                except OSError:
                    try:
                        with open(fpath, 'w', encoding='utf-8') as tf:
                            tf.truncate(0)
                        removed_count += 1
                    except OSError:
                        pass

            if was_same_dir:
                stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
                self._session_prefix = f'{LOG_FILE_PREFIX}{stamp}_{os.getpid()}'
                self._roll_index = 0
                self._open_new_file_locked(header_note='cleared')
        return removed_count

    def shutdown(self):
        with self._lock:
            if not self._installed:
                return
            if isinstance(sys.stdout, _TeeStream):
                try:
                    sys.stdout.flush()
                except Exception:
                    pass
                sys.stdout = self._orig_stdout
            if isinstance(sys.stderr, _TeeStream):
                try:
                    sys.stderr.flush()
                except Exception:
                    pass
                sys.stderr = self._orig_stderr
            if self._orig_excepthook is not None:
                sys.excepthook = self._orig_excepthook
                self._orig_excepthook = None
            if self._orig_threading_excepthook is not None and hasattr(threading, 'excepthook'):
                threading.excepthook = self._orig_threading_excepthook
                self._orig_threading_excepthook = None
            if self._log_handler is not None:
                try:
                    logging.getLogger().removeHandler(self._log_handler)
                except Exception:
                    pass
                self._log_handler = None
            if self._fp is not None:
                try:
                    self._fp.flush()
                    self._fp.close()
                except Exception:
                    pass
                self._fp = None
            self._current_path = None
            self._current_bytes = 0
            self._logs_dir = None
            self._max_files_override = None
            self._installed = False


_manager = _LogManager()


def install_logging(
    logs_dir: str | None = None,
    max_files: int | None = None,
    max_file_bytes: int | None = None,
) -> str | None:
    """安装全局日志落盘、滚动与异常捕获（幂等）"""
    return _manager.install(logs_dir=logs_dir, max_files=max_files, max_file_bytes=max_file_bytes)


def flush_logging():
    """刷写当前日志文件缓冲"""
    _manager.flush()


def clear_logs(logs_dir: str | None = None) -> int:
    """清空指定日志目录下的 Foxo 日志文件"""
    return _manager.clear(logs_dir=logs_dir)


def shutdown_logging():
    """关闭日志系统并恢复原始标准流与异常钩子"""
    _manager.shutdown()
