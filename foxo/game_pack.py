"""游戏专属词库包（Game Pack）引擎：专有名词直替 + 技能/装备描述数值模板与容错模糊直替

设计目标：
  1. 开源可扩展：社区只需向 data/packs/<game_id>.json 放入标准 JSON 即可适配任意游戏
  2. 0ms / 0 费用精准直替：
     - Level 1: 专有名词精确匹配（角色名、奇波名、属性、UI 按钮）
     - Level 2: 技能/装备描述「数值参数化模板」精确匹配（自动抽取动态数值如 120% / 8秒，
       即使用户技能升级导致数值变化，仍可 0ms 命中官方中文描述并填回实时数值）
     - Level 3: 容错模糊匹配（针对 >= 8 字符的长文本，抗 OCR 偶尔错 1~2 个假名或标点）
  3. 联动 AI 翻译：自动将激活游戏包的 terms 合并进固定排序的 System Prompt 前缀，
     未收录的剧情/新装备依然保持官方译名一致且吃满 Prompt Cache。
"""

import os
import re
import json
import csv
import threading
import unicodedata
from collections import OrderedDict
from difflib import SequenceMatcher

try:
    from rapidfuzz.distance import Indel as _rf_indel
    _HAS_RAPIDFUZZ = True
except ImportError:
    _rf_indel = None
    _HAS_RAPIDFUZZ = False


def _sim_ratio(a: str, b: str, cutoff: float = 0.0) -> float:
    if _HAS_RAPIDFUZZ and _rf_indel is not None:
        return float(_rf_indel.normalized_similarity(a, b, score_cutoff=cutoff))
    return SequenceMatcher(None, a, b).ratio()

from foxo.config import DATA_DIR

PACKS_DIR = os.path.join(DATA_DIR, 'packs')
REFERENCES_DIR = os.path.join(DATA_DIR, 'references')

# 匹配正负整数、小数、百分数中的数值本体（保留 % 等单位在骨架中）
_RE_NUM = re.compile(r'\d+(?:\.\d+)?')
# 匹配已有占位符 {0}, {1} ...
_RE_PLACEHOLDER = re.compile(r'\{(\d+)\}')
# 归一化时去除的空白、常见易误识标点及游戏 UI 装饰符
_RE_NOISE_PUNCT = re.compile(
    r'[\s\u3000・•·,，.。、!！?？:：;；「」『』【】\[\]\uFF3B\uFF3D()（）~～\-ー―'
    r'◆◇♦♢●○■□▲△▼▽★☆✦✧❖▶▷►▻▸◂◀◁]+'
)
# 假名判定（用于限制仅对包含假名的术语建立去浊音兜底映射）
_RE_HAS_KANA = re.compile(r'[\u3040-\u309F\u30A0-\u30FF]')
_RE_REAL_JA_CHAR = re.compile(
    r'[\u3040-\u3096\u30A1-\u30FA\u31F0-\u31FF\uFF66-\uFF9D\u4E00-\u9FFF\u3400-\u4DBF]'
)
_VALID_JA_LEADING_PREFIXES = frozenset(
    '総全大中小超極真偽未非無不反再初各毎自敵他現元前後上下左右内外高低強弱'
    '長短多少単複半純副主仮追連特最第約計新旧正悪善神魔聖暗光火水風雷氷土草木'
    '金銀銅鉄星月日空海山森花竜龍鬼王姫男女おごのをにはがでともやへ'
)


def is_safe_leading_icon_noise_char(ch: str) -> bool:
    """判断行首单字符是否可能为 UI 图标误识噪点（排除空白、ASCII/全角数字字母、正负号及常见合法前缀字）"""
    if not ch or len(ch) != 1:
        return False
    if ch.isspace():
        return False
    if ch.isascii() and (ch.isalnum() or ch in '+-'):
        return False
    if ch in '０１２３４５６７８９＋－' or ('\uFF21' <= ch <= '\uFF3A') or ('\uFF41' <= ch <= '\uFF5A'):
        return False
    if ch in _VALID_JA_LEADING_PREFIXES:
        return False
    return True


def strip_leading_icon_noise_candidate(text: str):
    """剥离疑似行首 UI 图标误识单字后的候选文本（仅用于严格精确查表兜底）"""
    if not text:
        return None
    stripped = str(text).strip()
    if len(stripped) < 4:
        return None
    if not is_safe_leading_icon_noise_char(stripped[0]):
        return None
    tail = stripped[1:].lstrip()
    if len(tail) < 3:
        return None
    if len(_RE_REAL_JA_CHAR.findall(tail)) < 2:
        return None
    return tail
# 多行拆分时可直接原样透传的纯数字/等级/星级行
_RE_PASSTHROUGH_LINE = re.compile(r'^[\d\s.,:%+\-/()（）\[\]Lv\.・•×xX★☆]+$')
# 装备套装效果前缀（如 "• 2点セット：..." / "4セット効果：..."）
_RE_SET_BONUS_PREFIX = re.compile(
    r'^[・•·●○◆◇■□\-ー\s]*(\d+)\s*点?\s*セット(?:効果)?\s*[:：]\s*(.+)$',
    re.DOTALL,
)
_RE_SET_BONUS_LINE = re.compile(
    r'^\s*[・•·●○◆◇■□\-ー]?\s*\d+\s*点?\s*セット(?:効果)?\s*[:：]'
)
# 装备/属性后缀（如 "雲嘯風吟+10" / "風属性ダメージ増幅 +24.3%" / "EX強度 Lv.2"）
_RE_ENHANCE_OR_STAT_SUFFIX = re.compile(r'^(.+?)\s*[+＋]\s*(\d+(?:\.\d+)?[%％]?)\s*$')
_RE_LEVEL_SUFFIX = re.compile(r'^(.+?)\s+(Lv\.?\s*\d+)\s*$', re.IGNORECASE)


def _strip_kana_diacritics(text):
    """去除假名浊音/半浊音组合符，用于抗小字体 OCR 浊点丢失或误加"""
    if not text:
        return ''
    decomposed = unicodedata.normalize('NFD', text)
    cleaned = ''.join(ch for ch in decomposed if ch not in ('\u3099', '\u309A'))
    return unicodedata.normalize('NFC', cleaned)


def is_entry_enabled(entry):
    """判断直替词条是否启用（缺省 enabled 字段视为启用）"""
    if not isinstance(entry, dict):
        return False
    return bool(entry.get('enabled', True))


def normalize_for_match(text):
    """归一化文本用于容错比对（全半角 NFKC 归一化、去除空白与易抖动标点，统一小写）"""
    if not text:
        return ''
    return _RE_NOISE_PUNCT.sub('', unicodedata.normalize('NFKC', text.strip())).lower()


def _char_bigrams(text):
    """提取去重字符 2-gram 集合，用于大词库模糊匹配倒排召回"""
    if not text or len(text) < 2:
        return set()
    return {text[i:i + 2] for i in range(len(text) - 1)}


# 仅对全角数字/小数点/百分号转为半角，并修复 OCR 拆开的数值空格（不跨越换行或普通数字间距）
_FULLWIDTH_NUM_TRANS = str.maketrans('０１２３４５６７８９％．', '0123456789%.')
_RE_OCR_NUM_SPACE = re.compile(r'(?<=\d)[ \t]+(?=%|\.\d)')
_RE_OCR_DOT_SPACE = re.compile(r'(?<=\d\.)[ \t]+(?=\d)')
_RE_OCR_TEN_PCT_SPACE = re.compile(r'(?<=\d)[ \t](?=\d(?:[ \t]*%))')
# 匹配已有占位符 {0} 或动态数值（一次扫描，绝不误改已有占位符内部的索引数字）
_RE_PH_OR_NUM = re.compile(r'(\{\d+\})|(\d+(?:\.\d+)?)')


def extract_number_template(text):
    """将文本中的动态数字替换为占位符 {0}, {1}, ... 并返回 (模板字符串, 数值列表)

    若原文已包含 {0} 占位符，则完整保留原样（用于词库作者手写模板）。
    """
    if not text:
        return '', []
    cleaned = text.translate(_FULLWIDTH_NUM_TRANS)
    cleaned = _RE_OCR_DOT_SPACE.sub('', cleaned)
    cleaned = _RE_OCR_NUM_SPACE.sub('', cleaned)
    cleaned = _RE_OCR_TEN_PCT_SPACE.sub('', cleaned)
    cleaned = _RE_OCR_NUM_SPACE.sub('', cleaned)
    nums = []

    def _repl(match):
        if match.group(1) is not None:
            return match.group(1)
        idx = len(nums)
        nums.append(match.group(2))
        return f'{{{idx}}}'

    templated = _RE_PH_OR_NUM.sub(_repl, cleaned)
    return templated, nums


def _build_dst_template(src_raw, dst_raw):
    """把译文中与原文数值对应的位置自动转为 {0}, {1} 模板

    支持两种写法：
      1. 词库已写好占位符：src="攻撃力の{0}%", dst="攻击力的{0}%" -> 直接复用
      2. 词库直接粘贴 Wiki 原文：src="攻撃力の120%のダメージ、5秒継続", dst="造成攻击力120%的伤害，持续5秒"
         -> 自动识别两边出现的数值并替换为 {0}, {1}，以后技能升级变成 150% / 8秒 时自动回填！
    """
    if _RE_PLACEHOLDER.search(dst_raw):
        return dst_raw

    _, src_nums = extract_number_template(src_raw)
    if not src_nums:
        return dst_raw

    # 按出现顺序，把 dst 中与 src_nums 逐一对应的数字替换为 {i}
    dst_nums = list(_RE_NUM.finditer(dst_raw))
    if len(dst_nums) != len(src_nums):
        # 数值个数不一致时，尝试按值一一匹配；不强行破坏原文
        out = dst_raw
        used_idx = set()
        for idx, num_str in enumerate(src_nums):
            pattern = re.compile(rf'(?<!\d)(?<!\{{){re.escape(num_str)}(?!\d)(?!\}})')
            if pattern.search(out) and idx not in used_idx:
                out = pattern.sub(f'{{{idx}}}', out, count=1)
                used_idx.add(idx)
        return out

    # 数量一致时优先按数值字面值一对一映射（处理日译中语序倒置，如「5秒 120% -> 提升120%，持续5秒」）
    src_val_positions = {}
    for idx, num_str in enumerate(src_nums):
        src_val_positions.setdefault(num_str, []).append(idx)
    mapped_indices = []
    for m in dst_nums:
        positions = src_val_positions.get(m.group(0))
        if positions:
            mapped_indices.append(positions.pop(0))
        else:
            mapped_indices = None
            break
    if mapped_indices is None:
        mapped_indices = list(range(len(dst_nums)))

    pieces = []
    last = 0
    for idx, m in zip(mapped_indices, dst_nums):
        pieces.append(dst_raw[last:m.start()])
        pieces.append(f'{{{idx}}}')
        last = m.end()
    pieces.append(dst_raw[last:])
    return ''.join(pieces)


def _fill_template(dst_template, nums, missing_placeholder=None):
    """将实时识别到的数值填回中文模板，截断场景下缺失占位符可替换为省略符"""
    if not nums and missing_placeholder is None:
        return dst_template

    def _sub(m):
        idx = int(m.group(1))
        if nums and 0 <= idx < len(nums):
            return nums[idx]
        if missing_placeholder is not None:
            return missing_placeholder
        return m.group(0)

    return _RE_PLACEHOLDER.sub(_sub, dst_template)


class GamePack:
    """单个游戏词库包实例（内存索引，查询耗时 < 1ms）"""

    def __init__(self, pack_id, data, file_path=None):
        self.pack_id = pack_id
        self.file_path = file_path
        self.raw_data = data or {}
        self.meta = self.raw_data.get('meta', {})
        self.name = self.meta.get('name', pack_id)
        self.terms = dict(self.raw_data.get('terms', {}))
        self.entries = list(self.raw_data.get('entries', []))
        self._cache_lock = threading.Lock()
        self._fuzzy_cache_max = 512
        self._fuzzy_cache = OrderedDict()
        self._build_index()

    def _build_index(self):
        if not hasattr(self, '_cache_lock'):
            self._cache_lock = threading.Lock()
        self._fuzzy_cache_max = 512
        with self._cache_lock:
            self._fuzzy_cache = OrderedDict()
        # 1. 短术语索引（精确 + ASCII 小写 + 归一化容错 + 无歧义假名去浊音兜底）
        self._terms_exact = {}
        self._terms_lower = {}
        self._terms_norm = {}
        self._terms_kana_base = {}
        for k, v in self.terms.items():
            if not k or not v:
                continue
            ks = k.strip()
            self._terms_exact[ks] = v
            if ks.isascii():
                self._terms_lower[ks.lower()] = v
            norm_k = normalize_for_match(ks)
            if norm_k and len(norm_k) >= 2 and norm_k not in self._terms_norm:
                self._terms_norm[norm_k] = v
            if norm_k and len(norm_k) >= 3 and _RE_HAS_KANA.search(norm_k):
                base_k = _strip_kana_diacritics(norm_k)
                if base_k not in self._terms_kana_base:
                    self._terms_kana_base[base_k] = v
                elif self._terms_kana_base[base_k] != v:
                    # 存在不同译文碰撞时标记为 None，禁止去浊音兜底误配
                    self._terms_kana_base[base_k] = None

        # 2. 长文本与配对直替描述（技能/装备/灵子/料理/道具描述）模板索引 + 无歧义去浊音 + 2-gram 倒排模糊匹配索引
        self._entry_exact = {}        # raw_src -> dst
        self._entry_skel = {}         # norm_skeleton -> (dst_template, expected_num_count)
        self._entry_kana_base = {}    # strip_kana_diacritics(norm_skeleton) -> dst (static kana only)
        self._fuzzy_candidates = []   # list of (norm_skeleton, dst_template, expected_num_count)
        self._fuzzy_ngram_index = {}  # bigram -> list[cand_idx]

        for item in self.entries:
            if not isinstance(item, dict) or not is_entry_enabled(item):
                continue
            src = (item.get('src') or '').strip()
            dst = (item.get('dst') or '').strip()
            if not src or not dst:
                continue

            self._entry_exact[src] = dst
            src_tpl, src_nums = extract_number_template(src)
            # 若词库本来就用 {0} 写法，计算占位符数量
            ph_indices = [int(x) for x in _RE_PLACEHOLDER.findall(src_tpl)]
            num_count = max(len(src_nums), (max(ph_indices) + 1) if ph_indices else 0)
            dst_tpl = _build_dst_template(src, dst)
            norm_skel = normalize_for_match(src_tpl)

            if norm_skel:
                self._entry_skel[norm_skel] = (dst_tpl, num_count)
                if num_count == 0 and len(norm_skel) >= 3 and _RE_HAS_KANA.search(norm_skel):
                    base_k = _strip_kana_diacritics(norm_skel)
                    if base_k not in self._entry_kana_base:
                        self._entry_kana_base[base_k] = dst_tpl
                    elif self._entry_kana_base[base_k] != dst_tpl:
                        self._entry_kana_base[base_k] = None
                if len(norm_skel) >= 6:
                    cand_idx = len(self._fuzzy_candidates)
                    self._fuzzy_candidates.append((norm_skel, dst_tpl, num_count))
                    for bg in _char_bigrams(norm_skel):
                        self._fuzzy_ngram_index.setdefault(bg, []).append(cand_idx)

    def match_term(self, text):
        if not text:
            return None
        key = text.strip()
        if key in self._terms_exact:
            return self._terms_exact[key]
        if key.isascii():
            hit = self._terms_lower.get(key.lower())
            if hit is not None:
                return hit
        norm_k = normalize_for_match(key)
        if len(norm_k) >= 2:
            hit = self._terms_norm.get(norm_k)
            if hit is not None:
                return hit
        if len(norm_k) >= 3 and _RE_HAS_KANA.search(norm_k):
            return self._terms_kana_base.get(_strip_kana_diacritics(norm_k))
        return None

    def _recall_prefix_candidates(self, q_skel, q_bigrams=None, counts=None):
        """按 2-gram 倒排召回截断前缀候选（大词库免线性全扫）"""
        if len(self._fuzzy_candidates) <= 64:
            return self._fuzzy_candidates
        if q_bigrams is None:
            q_bigrams = _char_bigrams(q_skel)
        if not q_bigrams:
            return []
        if counts is None:
            counts = {}
            for bg in q_bigrams:
                for idx in self._fuzzy_ngram_index.get(bg, ()):
                    counts[idx] = counts.get(idx, 0) + 1
        if not counts:
            return []
        min_hits = max(4, int(len(q_bigrams) * 0.45))
        ranked = sorted(
            ((c, idx) for idx, c in counts.items() if c >= min_hits),
            reverse=True,
        )[:48]
        return [self._fuzzy_candidates[idx] for _, idx in ranked]

    def _match_truncated_prefix(self, norm_skel, live_nums, fuzzy_threshold=0.86, q_bigrams=None, counts=None):
        """在滚动框底部被截断的长文本场景下，按无歧义句首前缀匹配并输出完整译文"""
        if len(norm_skel) < 12 or not self._fuzzy_candidates:
            return None

        min_ratio = max(0.86, float(fuzzy_threshold))

        def _score_prefix(q_skel, q_nums, cands):
            q_len = len(q_skel)
            if q_len < 12 or not cands:
                return None
            num_live = len(q_nums)
            head_len = min(q_len, max(6, q_len // 3))
            q_head = q_skel[:head_len]
            use_rf = _HAS_RAPIDFUZZ and _rf_indel is not None
            sm_head = None if use_rf else SequenceMatcher(None, '', q_head)
            sm_body = None if use_rf else SequenceMatcher(None, '', q_skel)
            scored = []

            for cand_skel, dst_tpl, expected_n in cands:
                c_len = len(cand_skel)
                if c_len <= q_len:
                    continue
                if expected_n > 0:
                    if (q_len / float(c_len)) < 0.50:
                        continue
                    if num_live < 1 or num_live > expected_n:
                        continue
                else:
                    if (q_len / float(c_len)) < 0.50 and q_len < 18:
                        continue

                head_cand = cand_skel[:min(c_len, head_len + 2)]
                if use_rf:
                    if float(_rf_indel.normalized_similarity(head_cand, q_head, score_cutoff=0.72)) < 0.72:
                        continue
                else:
                    sm_head.set_seq1(head_cand)
                    if sm_head.real_quick_ratio() < 0.72 or sm_head.quick_ratio() < 0.72 or sm_head.ratio() < 0.72:
                        continue

                best_cand_r = 0.0
                for delta in (0, 1, 2, -1, -2):
                    sl = max(1, min(c_len, q_len + delta))
                    body_cand = cand_skel[:sl]
                    if use_rf:
                        r = float(_rf_indel.normalized_similarity(body_cand, q_skel, score_cutoff=min_ratio))
                    else:
                        sm_body.set_seq1(body_cand)
                        if sm_body.real_quick_ratio() < min_ratio or sm_body.quick_ratio() < min_ratio:
                            continue
                        r = sm_body.ratio()
                    if r > best_cand_r:
                        best_cand_r = r
                        if best_cand_r >= 0.99:
                            break
                if best_cand_r >= min_ratio:
                    scored.append((best_cand_r, dst_tpl))

            if not scored:
                return None

            scored.sort(key=lambda item: item[0], reverse=True)
            best_r, best_dst = scored[0]
            second_r = 0.0
            for r, dst_tpl in scored[1:]:
                if dst_tpl != best_dst:
                    second_r = r
                    break
            if second_r >= min_ratio and (best_r - second_r) < 0.08:
                return None

            return _fill_template(best_dst, q_nums, missing_placeholder='…')

        cands1 = self._recall_prefix_candidates(norm_skel, q_bigrams=q_bigrams, counts=counts)
        hit = _score_prefix(norm_skel, live_nums, cands1)
        if hit is not None:
            return hit

        # 滚动视口将底行文字拦腰截断成乱码时，尝试截去尾部 ~30%~35% 乱码区并用已出现的干净前序数值匹配
        if len(norm_skel) >= 26:
            for frac in (0.70, 0.65):
                cut = int(len(norm_skel) * frac)
                sub_q = norm_skel[:cut]
                last_open = sub_q.rfind('{')
                if last_open != -1 and '}' not in sub_q[last_open:]:
                    sub_q = sub_q[:last_open]
                if len(sub_q) >= 18:
                    kept_ph = [int(x) for x in _RE_PLACEHOLDER.findall(sub_q)]
                    sub_nums = live_nums[:max(kept_ph) + 1] if kept_ph else []
                    cands2 = self._recall_prefix_candidates(sub_q)
                    hit2 = _score_prefix(sub_q, sub_nums, cands2)
                    if hit2 is not None:
                        return hit2
        return None

    def match_entry(self, text, fuzzy_threshold=0.86, allow_fuzzy=True):
        """匹配技能/装备/道具长描述，支持数值模板与 2-gram 加速容错模糊/截断前缀匹配"""
        if not text or not self.entries:
            return None
        s = text.strip()
        if not s:
            return None

        # 2.1 原文完全精确命中
        if s in self._entry_exact:
            return self._entry_exact[s]

        # 2.2 数值参数化骨架精确命中（技能升级变数值依然 100% 命中！）
        src_tpl, live_nums = extract_number_template(s)
        norm_skel = normalize_for_match(src_tpl)
        if not norm_skel:
            return None

        if norm_skel in self._entry_skel:
            dst_tpl, expected_n = self._entry_skel[norm_skel]
            if expected_n == 0 or len(live_nums) == expected_n:
                return _fill_template(dst_tpl, live_nums)

        if not live_nums and len(norm_skel) >= 3 and _RE_HAS_KANA.search(norm_skel):
            kana_hit = self._entry_kana_base.get(_strip_kana_diacritics(norm_skel))
            if kana_hit is not None:
                return kana_hit

        # 2.3 容错模糊匹配（仅对 >= 8 字符的长文本，抗 OCR 错 1-2 个假名/标点；命中与未命中均走有界 LRU 负缓存）
        if not allow_fuzzy or len(norm_skel) < 8 or not self._fuzzy_candidates:
            return None

        cache_key = (s, round(float(fuzzy_threshold), 3))
        with self._cache_lock:
            if cache_key in self._fuzzy_cache:
                self._fuzzy_cache.move_to_end(cache_key)
                return self._fuzzy_cache[cache_key]

        res = self._match_fuzzy_and_prefix(norm_skel, live_nums, fuzzy_threshold=fuzzy_threshold)
        with self._cache_lock:
            self._fuzzy_cache[cache_key] = res
            self._fuzzy_cache.move_to_end(cache_key)
            while len(self._fuzzy_cache) > self._fuzzy_cache_max:
                self._fuzzy_cache.popitem(last=False)
        return res

    def _match_fuzzy_and_prefix(self, norm_skel, live_nums, fuzzy_threshold=0.86):
        q_bigrams = None
        counts = None
        q_len = len(norm_skel)
        if len(self._fuzzy_candidates) <= 64:
            candidates = self._fuzzy_candidates
        else:
            q_bigrams = _char_bigrams(norm_skel)
            if not q_bigrams:
                return None
            counts = {}
            for bg in q_bigrams:
                for idx in self._fuzzy_ngram_index.get(bg, ()):
                    counts[idx] = counts.get(idx, 0) + 1
            if not counts:
                return None
            min_hits = max(2, int(len(q_bigrams) * 0.35))
            len_matched = [
                (c, idx)
                for idx, c in counts.items()
                if abs(q_len - len(self._fuzzy_candidates[idx][0]))
                <= max(q_len, len(self._fuzzy_candidates[idx][0])) * 0.25
            ]
            ranked = sorted(((c, idx) for c, idx in len_matched if c >= min_hits), reverse=True)
            if not ranked:
                ranked = sorted(len_matched, reverse=True)
            candidates = [self._fuzzy_candidates[idx] for _, idx in ranked[:32]]

        best_ratio = 0.0
        best_match = None
        use_rf = _HAS_RAPIDFUZZ and _rf_indel is not None
        sm = None if use_rf else SequenceMatcher(None, '', norm_skel)

        for cand_skel, dst_tpl, expected_n in candidates:
            # 长度快速剪枝：长度差超过 25% 直接跳过
            c_len = len(cand_skel)
            if abs(q_len - c_len) > max(q_len, c_len) * 0.25:
                continue
            # 若存在动态数值，要求数值个数一致，避免把完全不同的技能配错数值
            if expected_n > 0 and len(live_nums) != expected_n:
                continue
            if use_rf:
                ratio = float(_rf_indel.normalized_similarity(cand_skel, norm_skel, score_cutoff=fuzzy_threshold))
            else:
                sm.set_seq1(cand_skel)
                if sm.real_quick_ratio() < fuzzy_threshold or sm.quick_ratio() < fuzzy_threshold:
                    continue
                ratio = sm.ratio()
            if ratio >= fuzzy_threshold and ratio > best_ratio:
                best_ratio = ratio
                best_match = (dst_tpl, live_nums)

        if best_match is not None:
            return _fill_template(best_match[0], best_match[1])

        # 2.4 截断长文本前缀补全匹配
        return self._match_truncated_prefix(
            norm_skel,
            live_nums,
            fuzzy_threshold=fuzzy_threshold,
            q_bigrams=q_bigrams,
            counts=counts,
        )

    def _match_single(self, text, fuzzy_threshold=0.86, allow_fuzzy=True, allow_leading_strip=True):
        hit = self.match_term(text)
        if hit is not None:
            return hit
        hit = self.match_entry(text, fuzzy_threshold=fuzzy_threshold, allow_fuzzy=allow_fuzzy)
        if hit is not None:
            return hit

        stripped = text.strip()
        m = _RE_SET_BONUS_PREFIX.match(stripped)
        if m:
            set_num, body = m.group(1), m.group(2).strip()
            if body:
                body_hit = self.match_entry(
                    body, fuzzy_threshold=fuzzy_threshold, allow_fuzzy=allow_fuzzy
                )
                if body_hit is None:
                    body_hit = self.match_term(body)
                if body_hit is not None:
                    return f'{set_num}件套：{body_hit}'

        for pattern, sep, transform in (
            (_RE_ENHANCE_OR_STAT_SUFFIX, '+', lambda s: s.replace('％', '%')),
            (_RE_LEVEL_SUFFIX, ' ', lambda s: re.sub(r'\s+', '', s)),
        ):
            m_sfx = pattern.match(stripped)
            if not m_sfx:
                continue
            base = m_sfx.group(1).strip()
            if len(base) >= 2 and base[-1] not in '。！？、，.:：':
                base_hit = self.match_term(base)
                if base_hit is None:
                    base_hit = self.match_entry(
                        base, fuzzy_threshold=fuzzy_threshold, allow_fuzzy=allow_fuzzy
                    )
                if base_hit is not None:
                    return f'{base_hit}{sep}{transform(m_sfx.group(2))}'

        if allow_leading_strip:
            tail = strip_leading_icon_noise_candidate(stripped)
            if tail:
                tail_hit = self.match_term(tail)
                if tail_hit is not None:
                    return tail_hit
                tail_hit = self.match_entry(tail, allow_fuzzy=False)
                if tail_hit is not None:
                    return tail_hit
        return None

    @staticmethod
    def _group_set_bonus_blocks(lines):
        """将合并在一起的装备套装效果块按 N件套 前缀分组，保留非套装前导行独立"""
        blocks = []
        buf = None
        for line in lines:
            stripped = line.strip()
            if not stripped:
                if buf is not None:
                    blocks.append('\n'.join(buf))
                    buf = None
                blocks.append('')
            elif _RE_SET_BONUS_LINE.match(stripped):
                if buf is not None:
                    blocks.append('\n'.join(buf))
                buf = [stripped]
            elif buf is not None:
                if _RE_PASSTHROUGH_LINE.match(stripped):
                    blocks.append('\n'.join(buf))
                    buf = None
                    blocks.append(stripped)
                else:
                    buf.append(stripped)
            else:
                blocks.append(stripped)
        if buf is not None:
            blocks.append('\n'.join(buf))
        return blocks

    def match(self, text, fuzzy_threshold=0.86, allow_fuzzy=True, allow_leading_strip=True):
        """统一直替入口：先整段查短术语与描述，未命中且为多行文本时尝试全行或套装分组直替"""
        if not text:
            return None
        hit = self._match_single(
            text, fuzzy_threshold=fuzzy_threshold, allow_fuzzy=allow_fuzzy,
            allow_leading_strip=allow_leading_strip,
        )
        if hit is not None:
            return hit
        if '\n' not in text:
            return None

        raw_lines = text.splitlines()
        if any(_RE_SET_BONUS_LINE.match(l) for l in raw_lines):
            segments = self._group_set_bonus_blocks(raw_lines)
        else:
            segments = [l.strip() for l in raw_lines]

        out_lines = []
        matched_any = False
        for seg in segments:
            if not seg:
                out_lines.append('')
                continue
            if _RE_PASSTHROUGH_LINE.match(seg):
                out_lines.append(seg)
                continue
            line_hit = self._match_single(
                seg, fuzzy_threshold=fuzzy_threshold, allow_fuzzy=allow_fuzzy,
                allow_leading_strip=allow_leading_strip,
            )
            if line_hit is None:
                return None
            matched_any = True
            out_lines.append(line_hit)
        return '\n'.join(out_lines) if matched_any else None

    def _set_term_raw(self, src, dst):
        self.terms[src.strip()] = dst.strip()
        self.raw_data['terms'] = self.terms

    def _upsert_entry_raw(self, src, dst, category='skill', title='', src_index=None, enabled=True):
        entry = {
            'category': (category or 'skill').strip() or 'skill',
            'title': (title or '').strip(),
            'src': src.strip(),
            'dst': dst.strip(),
        }
        if enabled is False:
            entry['enabled'] = False
        if src_index is not None and entry['src'] in src_index:
            self.entries[src_index[entry['src']]] = entry
        else:
            for i, existing in enumerate(self.entries):
                if (existing.get('src') or '').strip() == entry['src']:
                    self.entries[i] = entry
                    if src_index is not None:
                        src_index[entry['src']] = i
                    break
            else:
                if src_index is not None:
                    src_index[entry['src']] = len(self.entries)
                self.entries.append(entry)
        self.raw_data['entries'] = self.entries

    def add_term(self, src, dst):
        self._set_term_raw(src, dst)
        self._build_index()

    def remove_term(self, src):
        key = (src or '').strip()
        if key in self.terms:
            del self.terms[key]
            self.raw_data['terms'] = self.terms
            self._build_index()
            return True
        return False

    def update_term(self, old_src, new_src, new_dst):
        old_k = (old_src or '').strip()
        new_k = (new_src or '').strip()
        new_v = (new_dst or '').strip()
        if not new_k or not new_v or old_k not in self.terms:
            return False
        if old_k != new_k:
            del self.terms[old_k]
        self.terms[new_k] = new_v
        self.raw_data['terms'] = self.terms
        self._build_index()
        return True

    def add_entry(self, src, dst, category='skill', title=''):
        self._upsert_entry_raw(src, dst, category=category, title=title)
        self._build_index()

    def remove_entry(self, index):
        if 0 <= index < len(self.entries):
            self.entries.pop(index)
            self.raw_data['entries'] = self.entries
            self._build_index()
            return True
        return False

    def update_entry(self, index, src, dst, category='skill', title='', enabled=None):
        if not (0 <= index < len(self.entries)):
            return False
        src_s = (src or '').strip()
        dst_s = (dst or '').strip()
        if not src_s or not dst_s:
            return False
        old_entry = self.entries[index]
        eff_enabled = is_entry_enabled(old_entry) if enabled is None else bool(enabled)
        new_entry = {
            'category': (category or 'skill').strip() or 'skill',
            'title': (title or '').strip(),
            'src': src_s,
            'dst': dst_s,
        }
        if not eff_enabled:
            new_entry['enabled'] = False
        self.entries[index] = new_entry
        self.raw_data['entries'] = self.entries
        self._build_index()
        return True

    def set_entry_enabled(self, index, enabled):
        if not (0 <= index < len(self.entries)):
            return False
        entry = self.entries[index]
        if not isinstance(entry, dict):
            return False
        if enabled:
            entry.pop('enabled', None)
        else:
            entry['enabled'] = False
        self.raw_data['entries'] = self.entries
        self._build_index()
        return True

    def enabled_entries_count(self):
        return sum(1 for e in self.entries if is_entry_enabled(e))

    def save(self):
        if not self.file_path:
            os.makedirs(PACKS_DIR, exist_ok=True)
            self.file_path = os.path.join(PACKS_DIR, f'{self.pack_id}.json')
        with open(self.file_path, 'w', encoding='utf-8') as f:
            json.dump(self.raw_data, f, ensure_ascii=False, indent=2)


class GamePackManager:
    """扫描、加载并管理 data/packs/ 下的所有游戏专属词库包"""

    def __init__(self, packs_dir=None, references_dir=None):
        self.packs_dir = packs_dir or PACKS_DIR
        if references_dir is not None:
            self.references_dir = references_dir
        elif packs_dir is not None:
            self.references_dir = os.path.join(os.path.dirname(self.packs_dir), 'references')
        else:
            self.references_dir = REFERENCES_DIR
        self._lock = threading.RLock()
        self._packs = {}
        self._references_cache = {}
        self.reload()

    def reload(self):
        new_packs = {}
        if os.path.isdir(self.packs_dir):
            for fname in sorted(os.listdir(self.packs_dir)):
                if not fname.endswith('.json'):
                    continue
                fpath = os.path.join(self.packs_dir, fname)
                pack_id = os.path.splitext(fname)[0]
                try:
                    with open(fpath, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    new_packs[pack_id] = GamePack(pack_id, data, file_path=fpath)
                except Exception as e:
                    print(f'[GamePack] 加载 {fname} 失败: {e}')
        with self._lock:
            self._packs = new_packs
            self._references_cache.clear()

    def list_packs(self):
        """返回 [(pack_id, display_name, terms_count, entries_count), ...]"""
        with self._lock:
            items = list(self._packs.items())
        return [
            (pid, p.name, len(p.terms), len(p.entries))
            for pid, p in items
        ]

    def get_pack(self, pack_id):
        if not pack_id or pack_id == 'none':
            return None
        with self._lock:
            return self._packs.get(pack_id)

    def get_active_pack(self):
        from foxo.config import config
        pack_id = config.get('active_game_pack', 'azur_promilia')
        return self.get_pack(pack_id)

    def match_active(self, text, fuzzy_threshold=None, allow_fuzzy=True, allow_leading_strip=True):
        pack = self.get_active_pack()
        if pack is None:
            return None
        if fuzzy_threshold is None:
            from foxo.config import config
            fuzzy_threshold = float(config.get('pack_fuzzy_threshold', 86)) / 100.0
        return pack.match(
            text, fuzzy_threshold=fuzzy_threshold, allow_fuzzy=allow_fuzzy,
            allow_leading_strip=allow_leading_strip,
        )

    def get_active_terms(self):
        pack = self.get_active_pack()
        return pack.terms if pack is not None else {}

    def has_references(self, pack_id):
        if not pack_id or pack_id in ('none', '__global__'):
            return False
        return os.path.isfile(os.path.join(self.references_dir, f'{pack_id}.json'))

    def load_references(self, pack_id):
        """按需加载并缓存指定词库包对应的官方中文参考库"""
        empty = {'meta': {}, 'items': []}
        if not pack_id or pack_id in ('none', '__global__'):
            return empty
        with self._lock:
            cached = self._references_cache.get(pack_id)
        if cached is not None:
            return cached
        fpath = os.path.join(self.references_dir, f'{pack_id}.json')
        if not os.path.isfile(fpath):
            return empty
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return empty
            res = {
                'meta': data.get('meta') if isinstance(data.get('meta'), dict) else {},
                'items': data.get('items') if isinstance(data.get('items'), list) else [],
            }
            with self._lock:
                self._references_cache[pack_id] = res
            return res
        except Exception as e:
            print(f'[GamePack] 加载参考库 {pack_id}.json 失败: {e}')
            return empty

    def bind_reference_to_pack(self, pack_id, src_text, dst_text, category='equipment', title='', as_term=False):
        """将参考库中的官方中文与用户输入原文配对写入游戏包并保存"""
        pack = self.get_pack(pack_id)
        if pack is None:
            return False
        src_s = (src_text or '').strip()
        dst_s = (dst_text or '').strip()
        if not src_s or not dst_s:
            return False
        if as_term:
            pack.add_term(src_s, dst_s)
        else:
            pack.add_entry(src_s, dst_s, category=category, title=title)
        pack.save()
        return True

    def import_entries_from_csv(self, pack_id, csv_path):
        """从 CSV/TSV 批量导入技能或装备直替词条（表头支持 src,dst,category,title）"""
        pack = self.get_pack(pack_id)
        if pack is None:
            raise ValueError(f'Unknown game pack: {pack_id}')
        delimiter = '\t' if csv_path.lower().endswith('.tsv') else ','
        added = 0
        src_index = {
            (e.get('src') or '').strip(): i
            for i, e in enumerate(pack.entries)
            if isinstance(e, dict) and (e.get('src') or '').strip()
        }
        with open(csv_path, 'r', encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f, delimiter=delimiter)
            for row in reader:
                src = (row.get('src') or row.get('jp') or row.get('original') or '').strip()
                dst = (row.get('dst') or row.get('zh') or row.get('translated') or '').strip()
                if not src or not dst:
                    continue
                cat = (row.get('category') or 'skill').strip()
                title = (row.get('title') or '').strip()
                if cat == 'term':
                    pack._set_term_raw(src, dst)
                else:
                    pack._upsert_entry_raw(src, dst, category=cat, title=title, src_index=src_index)
                added += 1
        if added:
            pack._build_index()
        pack.save()
        return added

    def import_entries_from_json(self, pack_id, json_path):
        """从 JSON 词库包或词条列表批量增量导入术语与直替描述"""
        pack = self.get_pack(pack_id)
        if pack is None:
            raise ValueError(f'Unknown game pack: {pack_id}')
        with open(json_path, 'r', encoding='utf-8-sig') as f:
            payload = json.load(f)

        added = 0
        src_index = {
            (e.get('src') or '').strip(): i
            for i, e in enumerate(pack.entries)
            if isinstance(e, dict) and (e.get('src') or '').strip()
        }

        if isinstance(payload, dict):
            terms = payload.get('terms') or {}
            if isinstance(terms, dict):
                for k, v in terms.items():
                    ks = (str(k) if k is not None else '').strip()
                    vs = (str(v) if v is not None else '').strip()
                    if ks and vs:
                        pack._set_term_raw(ks, vs)
                        added += 1
            entries = payload.get('entries') or []
        elif isinstance(payload, list):
            entries = payload
        else:
            raise ValueError('JSON root must be an object or array')

        if isinstance(entries, list):
            for item in entries:
                if not isinstance(item, dict):
                    continue
                src = (item.get('src') or item.get('jp') or item.get('original') or '').strip()
                dst = (item.get('dst') or item.get('zh') or item.get('translated') or '').strip()
                if not src or not dst:
                    continue
                cat = (item.get('category') or 'skill').strip()
                title = (item.get('title') or '').strip()
                if cat == 'term':
                    pack._set_term_raw(src, dst)
                else:
                    pack._upsert_entry_raw(src, dst, category=cat, title=title, src_index=src_index)
                added += 1

        if added:
            pack._build_index()
        pack.save()
        return added


# 全局词库包管理器单例
pack_manager = GamePackManager()
