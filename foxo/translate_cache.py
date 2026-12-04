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
from collections import OrderedDict

import re
from foxo.config import DATA_DIR

_CACHE_DB = os.path.join(DATA_DIR, 'translate_cache.db')
_lock = threading.Lock()
_conn = None
_MAX_ENTRIES = 10000
_writes_since_cleanup = 0
_IN_CHUNK_SIZE = 500
_L1_MAX_SIZE = 2048
_l1_cache = OrderedDict()   # (text_hash, src_lang, dest_lang) -> (translated, tier)
_l1_db_path = None
_pending_touches = {}       # (text_hash, src_lang, dest_lang) -> last_used_at


def _sync_l1_db():
    """切换缓存库路径或库已被外部移除时清空内存 L1 缓存与待写回时间戳"""
    global _l1_db_path
    if _l1_db_path != _CACHE_DB or (_conn is None and not os.path.exists(_CACHE_DB)):
        _l1_cache.clear()
        _pending_touches.clear()
        _l1_db_path = _CACHE_DB


def _l1_put(key, translated, tier_val):
    _l1_cache[key] = (translated, tier_val)
    _l1_cache.move_to_end(key)
    while len(_l1_cache) > _L1_MAX_SIZE:
        _l1_cache.popitem(last=False)


def _flush_pending_touches(conn):
    """在写入/淘汰事务中批量落盘待刷新的 LRU 访问时间，消除热读路径 WAL 提交"""
    if not _pending_touches:
        return
    try:
        conn.executemany(
            'UPDATE cache SET last_used_at=? WHERE text_hash=? AND src_lang=? AND dest_lang=?',
            [(ts, h, s, d) for (h, s, d), ts in _pending_touches.items()],
        )
    except sqlite3.Error:
        pass
    _pending_touches.clear()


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
                last_used_at REAL DEFAULT (unixepoch('now')),
                tier TEXT DEFAULT '',
                PRIMARY KEY (text_hash, src_lang, dest_lang)
            )
        ''')
        # text_hash 已为复合主键最左前缀，移除冗余 idx_hash 减少写入放大并补齐 LRU 列与索引
        _conn.execute('DROP INDEX IF EXISTS idx_hash')
        cols = {row[1] for row in _conn.execute('PRAGMA table_info(cache)').fetchall()}
        if 'last_used_at' not in cols:
            _conn.execute('ALTER TABLE cache ADD COLUMN last_used_at REAL')
            _conn.execute('UPDATE cache SET last_used_at = created_at WHERE last_used_at IS NULL')
        if 'tier' not in cols:
            _conn.execute("ALTER TABLE cache ADD COLUMN tier TEXT DEFAULT ''")
        _conn.execute('''
            CREATE INDEX IF NOT EXISTS idx_last_used
            ON cache (last_used_at)
        ''')
        _conn.commit()
    return _conn


def _hash_text(text):
    normalized = re.sub(r'\s+', ' ', (text or '').strip())
    return hashlib.md5(normalized.encode('utf-8')).hexdigest()


def get(text, src_lang, dest_lang, prefer_tier=''):
    """查询缓存（L1 内存 LRU + SQLite WAL），命中记录延迟写回时间戳，未命中返回 None"""
    h = _hash_text(text)
    key = (h, src_lang, dest_lang)
    now = time.time()
    with _lock:
        _sync_l1_db()
        cached_item = _l1_cache.get(key)
        if cached_item is not None:
            _l1_cache.move_to_end(key)
            translated, row_tier = cached_item
            if prefer_tier == 'ai' and row_tier == 'mt':
                return None
            _pending_touches[key] = now
            return translated
        if _conn is None and not os.path.exists(_CACHE_DB):
            return None
        conn = _get_conn()
        cur = conn.execute(
            'SELECT translated, tier FROM cache WHERE text_hash=? AND src_lang=? AND dest_lang=?',
            (h, src_lang, dest_lang)
        )
        row = cur.fetchone()
        if not row:
            return None
        translated, row_tier = row[0], (row[1] or '')
        _l1_put(key, translated, row_tier)
        if prefer_tier == 'ai' and row_tier == 'mt':
            return None
        _pending_touches[key] = now
    return translated


def get_batch(texts, src_lang, dest_lang, prefer_tier=''):
    """批量查询缓存（L1 内存优先 + SQLite 去重分片 IN 查询 + 延迟写回 LRU 访问时间）

    Returns:
        (cached_list, missed_indices) - 已缓存的译文列表 + 未命中的索引列表
    """
    if not texts:
        return [], []

    cached = [None] * len(texts)
    missed = []

    # 构建 hash -> 原索引映射（去重后查询）
    hash_to_indices = {}
    for i, text in enumerate(texts):
        h = _hash_text(text)
        if h not in hash_to_indices:
            hash_to_indices[h] = []
        hash_to_indices[h].append(i)

    unique_hashes = list(hash_to_indices.keys())
    if not unique_hashes:
        return cached, missed

    now = time.time()
    with _lock:
        _sync_l1_db()
        db_lookup_hashes = []
        for h in unique_hashes:
            key = (h, src_lang, dest_lang)
            cached_item = _l1_cache.get(key)
            if cached_item is not None:
                _l1_cache.move_to_end(key)
                translated, row_tier = cached_item
                if prefer_tier == 'ai' and row_tier == 'mt':
                    continue
                _pending_touches[key] = now
                for idx in hash_to_indices.get(h, []):
                    cached[idx] = translated
            else:
                db_lookup_hashes.append(h)

        if db_lookup_hashes and (_conn is not None or os.path.exists(_CACHE_DB)):
            conn = _get_conn()
            for start in range(0, len(db_lookup_hashes), _IN_CHUNK_SIZE):
                chunk = db_lookup_hashes[start:start + _IN_CHUNK_SIZE]
                placeholders = ','.join('?' * len(chunk))
                cur = conn.execute(
                    f'SELECT text_hash, translated, tier FROM cache '
                    f'WHERE text_hash IN ({placeholders}) AND src_lang=? AND dest_lang=?',
                    chunk + [src_lang, dest_lang]
                )
                for row in cur.fetchall():
                    h, translated, row_tier = row[0], row[1], (row[2] or '')
                    key = (h, src_lang, dest_lang)
                    _l1_put(key, translated, row_tier)
                    if prefer_tier == 'ai' and row_tier == 'mt':
                        continue
                    _pending_touches[key] = now
                    for idx in hash_to_indices.get(h, []):
                        cached[idx] = translated

    for i, val in enumerate(cached):
        if val is None:
            missed.append(i)

    return cached, missed


def put(text, translated, src_lang, dest_lang, tier=''):
    """写入缓存"""
    global _writes_since_cleanup
    if not translated or translated == text:
        return
    h = _hash_text(text)
    now = time.time()
    tier_val = str(tier or '')
    key = (h, src_lang, dest_lang)
    with _lock:
        _sync_l1_db()
        conn = _get_conn()
        conn.execute(
            'INSERT OR REPLACE INTO cache '
            '(text_hash, src_lang, dest_lang, original, translated, created_at, last_used_at, tier) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (h, src_lang, dest_lang, text, translated, now, now, tier_val)
        )
        _l1_put(key, translated, tier_val)
        _pending_touches.pop(key, None)
        _flush_pending_touches(conn)
        conn.commit()
        _writes_since_cleanup += 1
        _maybe_cleanup(conn)


def put_batch(texts, translations, src_lang, dest_lang, tier=''):
    """批量写入缓存（单次事务 + executemany + 刷新 L1 与待写回 LRU）"""
    global _writes_since_cleanup
    if not texts:
        return
    now = time.time()
    tier_val = str(tier or '')
    rows = []
    written = []
    for text, translated in zip(texts, translations):
        if translated and translated != text:
            h = _hash_text(text)
            rows.append((h, src_lang, dest_lang, text, translated, now, now, tier_val))
            written.append((h, translated))

    if not rows:
        return

    with _lock:
        _sync_l1_db()
        conn = _get_conn()
        conn.executemany(
            'INSERT OR REPLACE INTO cache '
            '(text_hash, src_lang, dest_lang, original, translated, created_at, last_used_at, tier) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            rows
        )
        for h, translated in written:
            key = (h, src_lang, dest_lang)
            _l1_put(key, translated, tier_val)
            _pending_touches.pop(key, None)
        _flush_pending_touches(conn)
        conn.commit()
        _writes_since_cleanup += len(rows)
        _maybe_cleanup(conn)


def _maybe_cleanup(conn):
    """按写入节流检查容量：超过最大条目时按 LRU 淘汰最久未使用的 20%，并同步失效 L1"""
    global _writes_since_cleanup
    check_every = min(50, max(1, _MAX_ENTRIES // 5))
    if _writes_since_cleanup < check_every:
        return
    _writes_since_cleanup = 0
    try:
        cur = conn.execute('SELECT COUNT(*) FROM cache')
        count = cur.fetchone()[0]
        if count > _MAX_ENTRIES:
            _flush_pending_touches(conn)
            remove_count = max(1, count - _MAX_ENTRIES, int(count * 0.2))
            evict_rows = conn.execute(
                'SELECT rowid, text_hash, src_lang, dest_lang FROM cache '
                'ORDER BY COALESCE(last_used_at, created_at) ASC LIMIT ?',
                (remove_count,),
            ).fetchall()
            if evict_rows:
                rowids = [r[0] for r in evict_rows]
                for start in range(0, len(rowids), _IN_CHUNK_SIZE):
                    chunk_ids = rowids[start:start + _IN_CHUNK_SIZE]
                    ph = ','.join('?' * len(chunk_ids))
                    conn.execute(f'DELETE FROM cache WHERE rowid IN ({ph})', chunk_ids)
                conn.commit()
                for _rid, eh, es, ed in evict_rows:
                    k = (eh, es, ed)
                    _l1_cache.pop(k, None)
                    _pending_touches.pop(k, None)
    except Exception:
        pass


def clear():
    """清空缓存并回收磁盘空间"""
    global _conn, _writes_since_cleanup, _l1_db_path
    with _lock:
        _writes_since_cleanup = 0
        _l1_cache.clear()
        _pending_touches.clear()
        _l1_db_path = _CACHE_DB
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
