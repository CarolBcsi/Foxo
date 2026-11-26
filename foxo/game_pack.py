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
import unicodedata
from difflib import SequenceMatcher

from foxo.config import DATA_DIR

PACKS_DIR = os.path.join(DATA_DIR, 'packs')
REFERENCES_DIR = os.path.join(DATA_DIR, 'references')

# 匹配正负整数、小数、百分数中的数值本体（保留 % 等单位在骨架中）
_RE_NUM = re.compile(r'\d+(?:\.\d+)?')
# 匹配已有占位符 {0}, {1} ...
_RE_PLACEHOLDER = re.compile(r'\{(\d+)\}')
# 归一化时去除的空白、常见易误识标点及游戏 UI 装饰符
_RE_NOISE_PUNCT = re.compile(
    r'[\s\u3000・•·,，.。、!！?？:：;；「」『』【】\[\]()（）~～\-ー―'
    r'◆◇♦♢●○■□▲△▼▽★☆✦✧❖▶▷►▻▸◂◀◁]+'
)
# 假名判定（用于限制仅对包含假名的术语建立去浊音兜底映射）
_RE_HAS_KANA = re.compile(r'[\u3040-\u309F\u30A0-\u30FF]')
# 多行拆分时可直接原样透传的纯数字/等级/星级行
_RE_PASSTHROUGH_LINE = re.compile(r'^[\d\s.,:%+\-/()（）\[\]Lv\.・•×xX★☆]+$')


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
    """归一化文本用于容错比对（去除空白与易抖动标点，统一小写）"""
    if not text:
        return ''
    return _RE_NOISE_PUNCT.sub('', text.strip()).lower()


def _char_bigrams(text):
    """提取去重字符 2-gram 集合，用于大词库模糊匹配倒排召回"""
    if not text or len(text) < 2:
        return set()
    return {text[i:i + 2] for i in range(len(text) - 1)}


# 匹配已有占位符 {0} 或动态数值（一次扫描，绝不误改已有占位符内部的索引数字）
_RE_PH_OR_NUM = re.compile(r'(\{\d+\})|(\d+(?:\.\d+)?)')


def extract_number_template(text):
    """将文本中的动态数字替换为占位符 {0}, {1}, ... 并返回 (模板字符串, 数值列表)

    若原文已包含 {0} 占位符，则完整保留原样（用于词库作者手写模板）。
    """
    if not text:
        return '', []
    nums = []

    def _repl(match):
        if match.group(1) is not None:
            return match.group(1)
        idx = len(nums)
        nums.append(match.group(2))
        return f'{{{idx}}}'

    templated = _RE_PH_OR_NUM.sub(_repl, text)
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
            pattern = re.compile(rf'(?<!\d){re.escape(num_str)}(?!\d)')
            if pattern.search(out) and idx not in used_idx:
                out = pattern.sub(f'{{{idx}}}', out, count=1)
                used_idx.add(idx)
        return out

    # 数量完全一致：检查值集合是否一致或按顺序一一对应
    pieces = []
    last = 0
    for idx, m in enumerate(dst_nums):
        pieces.append(dst_raw[last:m.start()])
        pieces.append(f'{{{idx}}}')
        last = m.end()
    pieces.append(dst_raw[last:])
    return ''.join(pieces)


def _fill_template(dst_template, nums):
    """将实时识别到的数值填回中文模板"""
    if not nums:
        return dst_template

    def _sub(m):
        idx = int(m.group(1))
        if 0 <= idx < len(nums):
            return nums[idx]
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
        self._build_index()

    def _build_index(self):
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

        # 2. 长文本（技能/装备/灵子/道具描述）模板索引 + 2-gram 倒排模糊匹配索引
        self._entry_exact = {}        # raw_src -> dst
        self._entry_skel = {}         # norm_skeleton -> (dst_template, expected_num_count)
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

    def match_entry(self, text, fuzzy_threshold=0.86):
        """匹配技能/装备/道具长描述，支持数值模板与 2-gram 加速容错模糊匹配"""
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

        # 2.3 容错模糊匹配（仅对 >= 8 字符的长文本，抗 OCR 错 1-2 个假名/标点）
        if len(norm_skel) < 8 or not self._fuzzy_candidates:
            return None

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
            ranked = sorted(
                ((c, idx) for idx, c in counts.items() if c >= min_hits),
                reverse=True,
            )
            if not ranked:
                ranked = sorted(((c, idx) for idx, c in counts.items()), reverse=True)
            candidates = [self._fuzzy_candidates[idx] for _, idx in ranked[:32]]

        best_ratio = 0.0
        best_match = None
        q_len = len(norm_skel)

        for cand_skel, dst_tpl, expected_n in candidates:
            # 长度快速剪枝：长度差超过 25% 直接跳过
            c_len = len(cand_skel)
            if abs(q_len - c_len) > max(q_len, c_len) * 0.25:
                continue
            # 若存在动态数值，要求数值个数一致，避免把完全不同的技能配错数值
            if expected_n > 0 and len(live_nums) != expected_n:
                continue
            ratio = SequenceMatcher(None, norm_skel, cand_skel).ratio()
            if ratio >= fuzzy_threshold and ratio > best_ratio:
                best_ratio = ratio
                best_match = (dst_tpl, live_nums)

        if best_match is not None:
            return _fill_template(best_match[0], best_match[1])
        return None

    def _match_single(self, text, fuzzy_threshold=0.86):
        hit = self.match_term(text)
        if hit is not None:
            return hit
        return self.match_entry(text, fuzzy_threshold=fuzzy_threshold)

    def match(self, text, fuzzy_threshold=0.86):
        """统一直替入口：先整段查短术语与描述，未命中且为多行文本时尝试全行直替"""
        if not text:
            return None
        hit = self._match_single(text, fuzzy_threshold=fuzzy_threshold)
        if hit is not None:
            return hit
        if '\n' not in text:
            return None

        out_lines = []
        matched_any = False
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                out_lines.append('')
                continue
            if _RE_PASSTHROUGH_LINE.match(stripped):
                out_lines.append(stripped)
                continue
            line_hit = self._match_single(stripped, fuzzy_threshold=fuzzy_threshold)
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
        self._packs = {}
        self._references_cache = {}
        self.reload()

    def reload(self):
        self._packs.clear()
        self._references_cache.clear()
        if not os.path.isdir(self.packs_dir):
            return
        for fname in sorted(os.listdir(self.packs_dir)):
            if not fname.endswith('.json'):
                continue
            fpath = os.path.join(self.packs_dir, fname)
            pack_id = os.path.splitext(fname)[0]
            try:
                with open(fpath, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                self._packs[pack_id] = GamePack(pack_id, data, file_path=fpath)
            except Exception as e:
                print(f'[GamePack] 加载 {fname} 失败: {e}')

    def list_packs(self):
        """返回 [(pack_id, display_name, terms_count, entries_count), ...]"""
        return [
            (pid, p.name, len(p.terms), len(p.entries))
            for pid, p in self._packs.items()
        ]

    def get_pack(self, pack_id):
        if not pack_id or pack_id == 'none':
            return None
        return self._packs.get(pack_id)

    def get_active_pack(self):
        from foxo.config import config
        pack_id = config.get('active_game_pack', 'azur_promilia')
        return self.get_pack(pack_id)

    def match_active(self, text, fuzzy_threshold=None):
        pack = self.get_active_pack()
        if pack is None:
            return None
        if fuzzy_threshold is None:
            from foxo.config import config
            fuzzy_threshold = float(config.get('pack_fuzzy_threshold', 86)) / 100.0
        return pack.match(text, fuzzy_threshold=fuzzy_threshold)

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
        if pack_id in self._references_cache:
            return self._references_cache[pack_id]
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
