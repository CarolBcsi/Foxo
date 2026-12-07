"""配置管理：路径常量、配置读写、游戏词典读写、AI 预设"""

import os
import sys
import json
import copy
import shutil

# ============================================================
# 路径常量（同时兼容源码运行与 PyInstaller 打包后的单文件 Foxo.exe）
# ============================================================

IS_FROZEN = getattr(sys, 'frozen', False)
PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))

# 只读内置资源目录（assets/ 及默认初始 data/ 种子文件）
BUNDLE_DIR = getattr(sys, '_MEIPASS', os.path.dirname(PACKAGE_DIR)) if IS_FROZEN else os.path.dirname(PACKAGE_DIR)
# 可写用户数据目录（打包为 Foxo.exe 后落盘在 exe 同级目录，退出不丢失）
APP_DIR = os.path.dirname(sys.executable) if IS_FROZEN else os.path.dirname(PACKAGE_DIR)

PROJECT_ROOT = BUNDLE_DIR
DATA_DIR = os.path.join(APP_DIR, 'data')
MODELS_DIR = os.path.join(APP_DIR, 'models')
OCR_MODELS_DIR = os.path.join(MODELS_DIR, 'ocr')

CONFIG_FILE = os.path.join(APP_DIR, 'config.json')
DEFAULT_DICT_FILE = os.path.join(DATA_DIR, 'game_dict.json')


def _ensure_user_data_seeded():
    """打包版首次启动时，将内置的默认词典与游戏词库包复制到 exe 同级 data/ 目录（不覆盖用户已有修改）"""
    if not IS_FROZEN:
        return
    seed_root = os.path.join(BUNDLE_DIR, 'data')
    if not os.path.isdir(seed_root):
        return
    os.makedirs(DATA_DIR, exist_ok=True)
    for root, _dirs, files in os.walk(seed_root):
        rel_dir = os.path.relpath(root, seed_root)
        dst_dir = DATA_DIR if rel_dir == '.' else os.path.join(DATA_DIR, rel_dir)
        os.makedirs(dst_dir, exist_ok=True)
        for fname in files:
            if not fname.endswith('.json'):
                continue
            src_file = os.path.join(root, fname)
            dst_file = os.path.join(dst_dir, fname)
            if not os.path.exists(dst_file):
                try:
                    shutil.copy2(src_file, dst_file)
                except Exception as e:
                    print(f'[Config] 初始化数据文件 {fname} 失败: {e}')


_ensure_user_data_seeded()

# ============================================================
# 作者信息与 GitHub 更新源配置
# ============================================================

AUTHOR_NAME = '今天也困得想睡觉'
AUTHOR_BILIBILI_URL = 'https://space.bilibili.com/284856636'

# GitHub 仓库标识（格式 'owner/Foxo'），用于官方源与镜像源检测更新
GITHUB_REPO = 'miaoyu2233/Foxo'
GITHUB_API_BASE = 'https://api.github.com'
GITHUB_WEB_BASE = 'https://github.com'
GITHUB_MIRRORS = (
    'https://gh-proxy.com/',
    'https://ghfast.top/',
    'https://ghproxy.net/',
)

CURRENT_RELEASE_NOTES = (
    'Foxo v0.4.0\n'
    '- 顶栏新增「当前游戏」下拉选择器，支持一键切换词库包并快捷跳转创建专属游戏词库。\n'
    '- 设置页新增独立「词库包」分页，支持软件内百炼 Qwen / DeepSeek 官方联网搜索多阶段新建与无损增量更新（按 RPG / Galgame / SLG 等品类自动适配），以及外部 AI 提示词复制与剪贴板/文件 JSON 校验导入。\n'
    '- 翻译结果缓存升级为按游戏词库包（game_pack）分区隔离，旧缓存自动无损迁移至默认词库包，每游戏独立 10,000 条真 LRU 配额，支持按当前游戏查看与单独清理。\n'
    '- 词库编辑器补齐系统/剧情/地点/角色/对话等通用分类，延续 PP-OCRv5 Mobile（FP16/FP32）显卡 6 桶加速、日文 cp932 CTC 过滤、强韧全局热键与极简暖瓷单窗工作台。'
)

# ============================================================
# AI 翻译源快捷预设（OpenAI 兼容接口）
# ============================================================

AI_PRESETS = [
    ('百炼 Qwen-Flash', 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen-flash'),
    ('百炼 Qwen-MT', 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen-mt-flash'),
    ('DeepSeek Flash', 'https://api.deepseek.com/v1', 'deepseek-flash'),
    ('豆包', 'https://ark.cn-beijing.volces.com/api/v3', 'doubao-1-5-lite-32k'),
    ('本地 Ollama', 'http://localhost:11434/v1', 'qwen2.5:7b'),
    ('OpenAI', 'https://api.openai.com/v1', 'gpt-4o-mini'),
    ('OpenRouter', 'https://openrouter.ai/api/v1', 'openai/gpt-4o-mini'),
    ('OpenCode Zen', 'https://opencode.ai/zen/v1', 'big-pickle'),
    ('Google Gemini', 'https://generativelanguage.googleapis.com/v1beta/openai', 'gemini-2.5-flash'),
    ('xAI Grok', 'https://api.x.ai/v1', 'grok-4-fast'),
    ('OpenDesign Go', 'https://amr-link.open-design.ai/v1', 'deepseek-v4.1-flash-eco'),
]

# ============================================================
# 默认配置（已针对《蓝色星原：旅谣》3D 动态场景与高密日文 UI 调优）
# ============================================================

DEFAULT_HOTKEYS = {
    'toggle_translate': 'F6',
    'toggle_overlay': 'F7',
    'force_refresh': 'F8',
    'manual_translate': 'F9',
}

DEFAULT_CONFIG = {
    # 界面语言与首次启动标记（默认直接进入主界面，不再弹繁琐引导）
    'language': 'zh',
    'first_run_completed': True,
    'settings_mode': 'simple',  # 设置页显示模式: 'simple'（简约） | 'pro'（专业）

    # 翻译源与翻译模式
    'translation_source': 'ai',
    'translation_mode': 'online',       # 翻译模式: 'online'（网络翻译） | 'local'（本地翻译：仅词库与本地缓存）
    'hotkeys': dict(DEFAULT_HOTKEYS),   # 自定义全局快捷键映射
    'baidu': {'appid': '', 'secret': ''},
    'youdao': {'appid': '', 'secret': ''},
    'deepl': {'api_key': ''},
    'mymemory': {'email': ''},
    'ai': {
        'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
        'api_key': '',
        'model': 'qwen-flash',
    },
    'ai_disable_thinking': True,    # 翻译直出模式（关闭深度思考，大幅降低延迟）
    'ai_use_glossary': True,        # 将游戏术语词典注入 AI 固定前缀（吃满 Prompt Cache）
    'ai_turbo_concurrency': True,   # AI 高并发极速模式（细粒度并发分片 + 长句快车道）
    'ai_max_concurrency': 8,        # AI 高并发最大在途请求数（2~32）
    'ai_turbo_chunk_size': 6,       # 极速模式短词每批条数（1~12）
    'active_game_pack': 'azur_promilia',  # 当前激活的游戏专属词库包（'none' 表示不启用）
    'pack_fuzzy_threshold': 86,     # 技能/装备描述容错模糊匹配阈值（86 = 0.86）
    'src_lang': 'ja',
    'dest_lang': 'zh-CN',
    'game_dict': {},

    # 性能 - 开关项
    'ocr_warmup': True,
    'frame_hash': True,
    'dyn_interval': True,
    'filter_url_meaningless': True,

    # 性能 - 黄金级引擎 & OCR 后端
    'capture_engine': 'dxgi',           # 截图引擎: 'dxgi' | 'mss'
    'ocr_engine': 'auto',               # OCR 引擎: 'auto' | 'winrt' | 'rapidocr'
    'use_directml': True,               # 启用 DirectML 显卡加速 RapidOCR（需 onnxruntime-directml）
    'ocr_directml_fp16': True,          # DirectML 优先加载 FP16 半精度 ONNX OCR 模型（不存在时回退 FP32）
    'ocr_rapid_jp_model': True,         # RapidOCR 优先使用 PP-OCRv5 日文增强识别模型（回退 v4 日文模型）
    'winrt_scale': 1.0,                 # WinRT 输入图像缩放倍率
    'ai_batch_max_items': 12,           # 非极速模式 AI 并发分片每批最大条数
    'stable_interval_ms': 500,          # 动态背景稳定后的温和轮询间隔
    'enable_cache': True,               # 翻译结果 SQLite 缓存
    'enable_incremental_ocr': True,     # 增量 OCR（脏矩形，全屏与游戏窗口均生效）
    'enable_multi_scale': True,         # 多尺度 OCR（RapidOCR CPU 小字体增强）
    'enable_temporal_filter': True,     # 时空滤波（连续帧确认）
    'temporal_confirm_frames': 1,       # 时空滤波确认帧数
    'dirty_block_size': 32,             # 脏矩形网格大小
    'dirty_threshold': 8,               # 脏矩形 MAD 阈值
    'multi_scale_detect_width': 640,    # 多尺度检测阶段宽度

    # 性能 - OCR 全屏参数
    'ocr_max_width': 1280,
    'ocr_box_thresh': 55,
    'ocr_unclip_ratio': 15,
    'ocr_text_score': 45,
    'ocr_conf_threshold': 40,

    # 性能 - OCR 字幕参数
    'ocr_max_width_subtitle': 896,
    'ocr_box_thresh_subtitle': 60,
    'ocr_unclip_ratio_subtitle': 14,
    'ocr_text_score_subtitle': 48,

    # 性能 - 循环速度
    'subtitle_interval_ms': 100,
    'fullscreen_interval_ms': 150,
    'frame_hash_threshold': 4,
    'frame_confirm_frames': 1,

    # 性能 - 段落合并
    'merge_rel_gap': 120,
    'merge_hard_cut_gap': 200,
    'merge_rel_indent': 150,
    'merge_size_diff': 40,
    'merge_x_overlap': 45,

    # 界面 - 弹层样式（默认开启原位底色采样融合，贴合游戏 UI）
    'adaptive_overlay_color': True,     # 自动采样原 UI 底色与对比字色
    'overlay_show_border': False,       # 是否显示弹层边框（融合模式默认关闭）
    'match_original_font': True,
    'overlay_opacity': 92,
    'font_scale': 80,
    'overlay_border_radius': 4,
    'overlay_pad_x': 8,
    'overlay_pad_y': 4,
    'overlay_min_gap': 2,
    'overlay_pos_tolerance': 30,

    # 界面 - 动效档位（'performance' 轻快 | 'balanced' 均衡 | 'comfort' 丰富）
    'animation_level': 'comfort',

    # 选区模式 - 一句话模式
    'sentence_mode': False,

    # 关于与自动更新
    'auto_check_update': True,
}

# ============================================================
# 配置读写
# ============================================================


def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                cfg = json.load(f)
                merged = copy.deepcopy(DEFAULT_CONFIG)
                for k, v in cfg.items():
                    if k in merged and isinstance(merged[k], dict) and isinstance(v, dict):
                        merged[k].update(v)
                    else:
                        merged[k] = v
                merged.pop('preset', None)
                merged['first_run_completed'] = True
                merged['language'] = 'zh'
                merged['src_lang'] = 'ja'
                merged['dest_lang'] = 'zh-CN'
                if merged.get('settings_mode') not in ('simple', 'pro'):
                    merged['settings_mode'] = 'simple'
                if merged.get('translation_mode') not in ('online', 'local'):
                    merged['translation_mode'] = 'online'
                merged.pop('trigger_mode', None)
                raw_hk = merged.get('hotkeys')
                clean_hk = dict(DEFAULT_HOTKEYS)
                if isinstance(raw_hk, dict):
                    for hk_k, hk_def in DEFAULT_HOTKEYS.items():
                        val = raw_hk.get(hk_k, hk_def)
                        clean_hk[hk_k] = val.strip() if isinstance(val, str) else hk_def
                merged['hotkeys'] = clean_hk
                if merged.get('animation_level') not in ('performance', 'balanced', 'comfort'):
                    merged['animation_level'] = 'comfort'
                try:
                    merged['ai_max_concurrency'] = max(2, min(32, int(merged.get('ai_max_concurrency', 8))))
                except (TypeError, ValueError):
                    merged['ai_max_concurrency'] = 8
                try:
                    merged['ai_turbo_chunk_size'] = max(1, min(12, int(merged.get('ai_turbo_chunk_size', 6))))
                except (TypeError, ValueError):
                    merged['ai_turbo_chunk_size'] = 6
                return merged
        except Exception:
            pass
    return copy.deepcopy(DEFAULT_CONFIG)


def save_config(cfg):
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def load_game_dict():
    if os.path.exists(DEFAULT_DICT_FILE):
        try:
            with open(DEFAULT_DICT_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_game_dict(d):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(DEFAULT_DICT_FILE, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, indent=2)


# ============================================================
# 全局状态
# ============================================================

config = load_config()
game_dict = load_game_dict()
