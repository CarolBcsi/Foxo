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
LOGS_DIR = os.path.join(APP_DIR, 'logs')
SKILLS_DIR = os.path.join(APP_DIR, 'skills')
PACK_BUILDER_SKILL_FILE = os.path.join(SKILLS_DIR, 'foxo-game-pack-builder', 'SKILL.md')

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


def _ensure_user_skills_seeded():
    """打包版首次启动时，将内置的词库制作 Skill 释放到 exe 同级 skills/ 目录（不覆盖用户已有修改）"""
    if not IS_FROZEN:
        return
    seed_root = os.path.join(BUNDLE_DIR, 'skills')
    if not os.path.isdir(seed_root):
        return
    os.makedirs(SKILLS_DIR, exist_ok=True)
    for root, _dirs, files in os.walk(seed_root):
        rel_dir = os.path.relpath(root, seed_root)
        dst_dir = SKILLS_DIR if rel_dir == '.' else os.path.join(SKILLS_DIR, rel_dir)
        os.makedirs(dst_dir, exist_ok=True)
        for fname in files:
            if not fname.endswith('.md'):
                continue
            src_file = os.path.join(root, fname)
            dst_file = os.path.join(dst_dir, fname)
            if not os.path.exists(dst_file):
                try:
                    shutil.copy2(src_file, dst_file)
                except Exception as e:
                    print(f'[Config] 初始化 Skill 文件 {fname} 失败: {e}')


_ensure_user_data_seeded()
_ensure_user_skills_seeded()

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
    'Foxo v0.6.0\n'
    '- Android 客户端正式发布（Foxo-android-arm64.apk）：支持 Android 10+ 免 Root 原地覆盖翻译，提供全屏 / 选区 / Android 14+ 单应用三种捕获模式；方形悬浮 FO/XO 图标支持单击单页、长按自动、双击快捷菜单与贴边半隐；提供低 / 标准 / 高三档性能（默认高性能），内置 PP-OCRv5 日文识别与 cp932 简体过滤、PC/Android 共享游戏词库包三级直替及分区 SQLite 缓存，支持应用内 GitHub 与国内镜像检查更新及 APK 下载安装。\n'
    '- PC 与 Android 双端界面配色统一升级为柔和零灰感的「浅暖杏」：统一采用浅暖杏白画布 #FFF8F2、分组卡片与输入容器 #FFF0E2、高层浮出表面 #FFFDF9、滑轨槽底 #FCE2C9 及细描边 #F7DEC8 / #F0CFAF，保留高辨识度 #FF9500 暖橙高亮与文字对比度。\n'
    '- PC 端新增集中主题引擎（foxo/ui/theme.py）：在「设置 -> 界面 -> 界面外观」支持「浅暖杏 / 经典暖瓷」免重启即时无损切换。'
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
    'force_refresh': 'F8',
    'manual_translate': 'F9',
    'clipboard_translate': 'F10',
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
    'clipboard_tone': 'polite',          # 剪贴板翻译语气: 'polite'（自然礼貌） | 'casual'（轻松口语）
    'clipboard_src_lang': 'zh-CN',       # 剪贴板翻译源语言
    'clipboard_dest_lang': 'ja',         # 剪贴板翻译目标语言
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
    # 界面 - 主题配色（'soft_porcelain' 浅暖杏 | 'classic' 经典暖瓷）
    'ui_theme': 'soft_porcelain',

    # 选区模式 - 一句话模式
    'sentence_mode': False,

    # 关于与自动更新
    'auto_check_update': True,

    # 开发者选项
    'allow_screen_recording': False,    # 允许录屏（演示模式）：关闭覆盖层防截屏并启用 WGC 窗口独立抓取
    'log_max_files': 10,                # 运行日志文件保留数量上限（3~30，超过自动删除最早日志）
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
                merged.pop('mymemory', None)
                if merged.get('translation_source') not in ('ai', 'baidu', 'youdao', 'deepl'):
                    merged['translation_source'] = 'ai'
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
                if merged.get('ui_theme') not in ('soft_porcelain', 'classic'):
                    merged['ui_theme'] = 'soft_porcelain'
                merged['allow_screen_recording'] = bool(merged.get('allow_screen_recording', False))
                try:
                    _lmf = int(merged.get('log_max_files', 10))
                except (TypeError, ValueError):
                    _lmf = 10
                merged['log_max_files'] = max(3, min(30, _lmf))
                if merged.get('clipboard_tone') not in ('polite', 'casual'):
                    merged['clipboard_tone'] = 'polite'
                if not isinstance(merged.get('clipboard_src_lang'), str) or not merged['clipboard_src_lang'].strip():
                    merged['clipboard_src_lang'] = 'zh-CN'
                if not isinstance(merged.get('clipboard_dest_lang'), str) or not merged['clipboard_dest_lang'].strip():
                    merged['clipboard_dest_lang'] = 'ja'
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
