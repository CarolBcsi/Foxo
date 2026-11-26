"""翻译结果 SQLite 缓存（优化版）

优化点：
  1. WAL 模式：读写并发不阻塞，读取速度提升 ~3x
  2. 批量查询：IN (...) 一次查询替代 N 次单查
  3. 批量写入：单次事务提交替代逐行 commit
  4. 索引优化：text_hash + src_lang + dest_lang 复合主键
  5. 连接复用：全局单连接 + 线程锁
  6. 自动清理：超过 10000 条时自动淘汰旧数据
"""

import sqlite3
import hashlib
import threading
import os
import time

import re
from foxo.config import DATA_DIR

_CACHE_DB = os.path.join(DATA_DIR, 'translate_cache.db')
_lock = threading.Lock()
_conn = None
_MAX_ENTRIES = 10000


def format_size(size_bytes):
    """格式化字节数为可读大小文本"""
    if not size_bytes or size_bytes <= 0:
        return '0 B'
    if size_bytes < 1024:
        return f'{int(size_bytes)} B'
    if size_bytes < 1024 * 1024:
        return f'{size_bytes / 1024:.1f} KB'
    if size_bytes < 1024 ** 3:
        return f'{size_bytes / (1024 * 1024):.2f} MB'
    return f'{size_bytes / (1024 ** 3):.2f} GB'


def _get_disk_size_bytes():
    """汇总缓存数据库及 WAL/SHM 伴随文件的实际磁盘占用字节数"""
    total = 0
    for suffix in ('', '-wal', '-shm'):
        path = _CACHE_DB + suffix
        try:
            if os.path.exists(path):
                total += os.path.getsize(path)
        except OSError:
            pass
    return total


def _get_conn():
    global _conn
    if _conn is None:
        os.makedirs(DATA_DIR, exist_ok=True)
        _conn = sqlite3.connect(_CACHE_DB, check_same_thread=False, timeout=5)
        # WAL 模式：读写并发不阻塞
        _conn.execute('PRAGMA journal_mode=WAL')
        _conn.execute('PRAGMA synchronous=NORMAL')
        _conn.execute('PRAGMA cache_size=-64000')  # 64MB cache
        _conn.execute('''
            CREATE TABLE IF NOT EXISTS cache (
                text_hash TEXT,
                src_lang TEXT,
                dest_lang TEXT,
                original TEXT,
                translated TEXT,
                created_at REAL DEFAULT (unixepoch('now')),
                PRIMARY KEY (text_hash, src_lang, dest_lang)
            )
        ''')
        _conn.execute('''
            CREATE INDEX IF NOT EXISTS idx_hash
            ON cache (text_hash)
        ''')
        _conn.commit()
    return _conn


def _hash_text(text):
    normalized = re.sub(r'\s+', ' ', (text or '').strip())
    return hashlib.md5(normalized.encode('utf-8')).hexdigest()


def get(text, src_lang, dest_lang):
    """查询缓存，命中返回译文，未命中返回 None"""
    h = _hash_text(text)
    with _lock:
        if _conn is None and not os.path.exists(_CACHE_DB):
            return None
        conn = _get_conn()
        cur = conn.execute(
            'SELECT translated FROM cache WHERE text_hash=? AND src_lang=? AND dest_lang=?',
            (h, src_lang, dest_lang)
        )
        row = cur.fetchone()
    return row[0] if row else None


def get_batch(texts, src_lang, dest_lang):
    """批量查询缓存（优化版：IN 一次查询）
    
    Returns:
        (cached_list, missed_indices) - 已缓存的译文列表 + 未命中的索引列表
    """
    if not texts:
        return [], []

    cached = [None] * len(texts)
    missed = []

    # 构建 hash → 原索引映射
    hash_to_indices = {}
    hash_list = []
    for i, text in enumerate(texts):
        h = _hash_text(text)
        hash_list.append(h)
        if h not in hash_to_indices:
            hash_to_indices[h] = []
        hash_to_indices[h].append(i)

    # 批量查询：IN (...)
    if not hash_list:
        return cached, missed

    placeholders = ','.join('?' * len(hash_list))
    with _lock:
        if _conn is None and not os.path.exists(_CACHE_DB):
            return cached, list(range(len(texts)))
        conn = _get_conn()
        cur = conn.execute(
            f'SELECT text_hash, translated FROM cache '
            f'WHERE text_hash IN ({placeholders}) AND src_lang=? AND dest_lang=?',
            hash_list + [src_lang, dest_lang]
        )
        for row in cur.fetchall():
            h, translated = row[0], row[1]
            for idx in hash_to_indices.get(h, []):
                cached[idx] = translated

    # 找出未命中的索引
    for i, val in enumerate(cached):
        if val is None:
            missed.append(i)

    return cached, missed


def put(text, translated, src_lang, dest_lang):
    """写入缓存"""
    if not translated or translated == text:
        return
    h = _hash_text(text)
    now = time.time()
    with _lock:
        conn = _get_conn()
        conn.execute(
            'INSERT OR REPLACE INTO cache '
            '(text_hash, src_lang, dest_lang, original, translated, created_at) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (h, src_lang, dest_lang, text, translated, now)
        )
        conn.commit()
        _maybe_cleanup(conn)


def put_batch(texts, translations, src_lang, dest_lang):
    """批量写入缓存（优化版：单次事务 + executemany）"""
    if not texts:
        return
    now = time.time()
    rows = []
    for text, translated in zip(texts, translations):
        if translated and translated != text:
            h = _hash_text(text)
            rows.append((h, src_lang, dest_lang, text, translated, now))

    if not rows:
        return

    with _lock:
        conn = _get_conn()
        conn.executemany(
            'INSERT OR REPLACE INTO cache '
            '(text_hash, src_lang, dest_lang, original, translated, created_at) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            rows
        )
        conn.commit()
        _maybe_cleanup(conn)


def _maybe_cleanup(conn):
    """自动清理：超过最大条目时，删除最旧的 20%"""
    try:
        cur = conn.execute('SELECT COUNT(*) FROM cache')
        count = cur.fetchone()[0]
        if count > _MAX_ENTRIES:
            remove_count = int(count * 0.2)
            conn.execute(
                'DELETE FROM cache WHERE rowid IN ('
                'SELECT rowid FROM cache ORDER BY created_at ASC LIMIT ?)',
                (remove_count,)
            )
            conn.commit()
    except Exception:
        pass


def clear():
    """清空缓存并回收磁盘空间"""
    global _conn
    with _lock:
        if _conn is None and not os.path.exists(_CACHE_DB):
            return
        conn = _get_conn()
        conn.execute('DELETE FROM cache')
        conn.commit()
        try:
            conn.execute('VACUUM')
            conn.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        except sqlite3.Error:
            pass
        try:
            conn.close()
        finally:
            _conn = None
        for suffix in ('', '-wal', '-shm'):
            path = _CACHE_DB + suffix
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass


def stats():
    """返回缓存统计（条目数与实际磁盘占用大小）"""
    with _lock:
        if _conn is None and not os.path.exists(_CACHE_DB):
            return {
                'entries': 0,
                'size_bytes': 0,
                'size_kb': 0.0,
                'size_text': '0 B',
            }
        conn = _get_conn()
        cur = conn.execute('SELECT COUNT(*) FROM cache')
        count = cur.fetchone()[0]
        disk_bytes = _get_disk_size_bytes()
    size_bytes = 0 if (count == 0 and disk_bytes == 0) else disk_bytes
    return {
        'entries': count,
        'size_bytes': size_bytes,
        'size_kb': round(size_bytes / 1024, 1),
        'size_text': format_size(size_bytes),
    }
