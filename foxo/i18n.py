"""软件界面多语言支持（i18n）

设计：
  - 使用中文原文作为 key，tr('中文') 返回当前语言对应的文本
  - 中文模式下直接返回原文（零开销），英文模式查翻译表
  - 翻译表集中在 _TRANSLATIONS 中，便于维护
  - 支持 format 参数：tr('已选区域: {w}×{h}').format(w=100, h=200)
"""

from foxo.config import config

SUPPORTED_LANGS = {
    'zh': '中文',
    'en': 'English',
}

# 当前语言（从 config 初始化）
_current_lang = 'zh'


def init_language():
    """从 config 初始化当前语言（应用启动时调用）"""
    global _current_lang
    _current_lang = config.get('language', 'zh')
    if _current_lang not in SUPPORTED_LANGS:
        _current_lang = 'zh'


def set_language(lang):
    """切换当前语言并持久化到 config"""
    global _current_lang
    if lang in SUPPORTED_LANGS:
        _current_lang = lang
        config['language'] = lang
        from foxo.config import save_config
        save_config(config)


def get_language():
    return _current_lang


def tr(text, **kwargs):
    """翻译中文文本到当前语言

    用法：
      tr('时译')                  # 中文→'时译'，英文→'ShiYi'
      tr('已选区域: {w}×{h}', w=100, h=200)
    """
    if _current_lang == 'zh':
        result = text
    else:
        result = _TRANSLATIONS.get(text, {}).get(_current_lang, text)
    if kwargs:
        try:
            return result.format(**kwargs)
        except Exception:
            return result
    return result


# ============================================================
# 翻译表：{中文原文: {'en': 'English text'}}
# 中文模式下不查表，直接返回原文
# ============================================================

_TRANSLATIONS = {
    # ===== 品牌 / 通用 =====
    'Foxo': {'en': 'Foxo'},
    '时译': {'en': 'Foxo'},
    '实时屏幕翻译工具': {'en': 'Real-time Game Overlay Translator'},
    'Foxo - 实时游戏原地翻译': {'en': 'Foxo - Real-time Game Overlay Translator'},
    'F6 开关翻译 · F7 显隐覆盖层 · F8 强制刷新': {
        'en': 'F6 Toggle · F7 Hide/Show Overlay · F8 Refresh'
    },
    '显示/隐藏覆盖层（游戏内一键隐身）': {'en': 'Show/Hide Overlay (Quick Toggle In-Game)'},
    '立即强制刷新当前画面翻译': {'en': 'Force Refresh Current Screen'},
    'OCR 引擎': {'en': 'OCR Engine'},
    '自动推荐（Windows 原生优先）': {'en': 'Auto (Prefer Windows Native OCR)'},
    'Windows 原生 OCR（日文推荐）': {'en': 'Windows Native OCR (Best for JP)'},
    'RapidOCR (ONNX 本地)': {'en': 'RapidOCR (Local ONNX)'},
    '原位底色采样融合': {'en': 'Adaptive UI Color Blending'},
    '自动采样原 UI 背景色并匹配高对比黑/白字色，自然融入游戏按钮与面板': {
        'en': 'Automatically sample original UI background color and pick high-contrast text color'
    },
    '显示弹层边框': {'en': 'Show Overlay Border'},
    '关闭思考模式（低延迟直出）': {'en': 'Disable Thinking Mode (Low Latency)'},
    '注入游戏术语词典（触发 Prompt Cache）': {'en': 'Inject Game Glossary (Prompt Cache Friendly)'},
    '显示/隐藏覆盖层 (F7)': {'en': 'Show/Hide Overlay (F7)'},
    '强制刷新画面 (F8)': {'en': 'Force Refresh (F8)'},
    '原文术语，如 攻撃力 / キボ / Headshot': {'en': 'Source term, e.g. 攻撃力 / Headshot'},
    '中文译名，如 攻击力 / 奇波 / 爆头': {'en': 'Target term, e.g. 攻击力 / 爆头'},
    '原文：': {'en': 'Source:'},
    '译文：': {'en': 'Target:'},
    '请填写原文和译文术语': {'en': 'Please enter both source and target terms'},
    '术语 "{src}" 已存在，是否覆盖？': {'en': 'Term "{src}" already exists. Overwrite?'},
    '游戏词库包:': {'en': 'Game Pack:'},
    '无（仅使用通用词典）': {'en': 'None (Global Glossary Only)'},
    '编辑词库 / 技能直替': {'en': 'Edit Glossary / Direct Replace'},
    '游戏词库与直替管理': {'en': 'Game Packs & Direct Replacement'},
    '编辑目标：': {'en': 'Target:'},
    '导入 CSV/TSV': {'en': 'Import CSV/TSV'},
    '导入词库 (CSV/TSV/JSON)': {'en': 'Import (CSV/TSV/JSON)'},
    '选择 CSV/TSV/JSON 词条文件': {'en': 'Select CSV/TSV/JSON Pack File'},
    '请先选择一个游戏词库包再批量导入词条': {'en': 'Please select a game pack first before batch importing'},
    '专有名词术语': {'en': 'Proper Nouns / Terms'},
    '技能 / 装备描述直替': {'en': 'Skill / Equipment Direct Replace'},
    '添加术语': {'en': 'Add Term'},
    '保存直替词条': {'en': 'Save Direct Entry'},
    '分类/备注：': {'en': 'Category / Note:'},
    '原文描述：': {'en': 'Source Description:'},
    '中文直替：': {'en': 'Direct Translation:'},
    '通用全局词典 (game_dict.json)': {'en': 'Global Glossary (game_dict.json)'},
    '导入成功': {'en': 'Import Successful'},
    '已成功导入 {n} 条词条并保存！': {'en': 'Imported and saved {n} entries!'},
    '添加游戏中的固定术语（角色名、技能名、UI 按钮等）：精确匹配时 0ms 秒出，AI 翻译时自动注入词典前缀。': {
        'en': 'Add fixed game terms (names, skills, UI buttons): instant 0ms match + injected into AI system prompt.'
    },
    '设置': {'en': 'Settings'},
    '确定': {'en': 'OK'},
    '取消': {'en': 'Cancel'},
    '是': {'en': 'Yes'},
    '否': {'en': 'No'},
    '应用': {'en': 'Apply'},
    '关闭': {'en': 'Close'},
    '保存': {'en': 'Save'},
    '下一步': {'en': 'Next'},
    '上一步': {'en': 'Back'},
    '完成': {'en': 'Finish'},
    '跳过': {'en': 'Skip'},
    '提示': {'en': 'Tip'},
    '错误': {'en': 'Error'},
    '警告': {'en': 'Warning'},


    # ===== 主窗口 =====
    '选择翻译模式': {'en': 'Select Translation Mode'},
    '· 支持全屏 / 窗口 / 选区': {'en': '· Fullscreen / Window / Region'},
    '网络翻译': {'en': 'Online'},
    '本地翻译': {'en': 'Local'},
    '翻译模式说明': {'en': 'Translation Mode'},
    '当前使用': {'en': 'Active'},
    '当前：{mode}': {'en': 'Active: {mode}'},
    '优先命中游戏词库包、通用术语词典与本地缓存；未命中条目自动调用已配置的在线翻译 API，并将新译文写入本地缓存。': {
        'en': 'Matches game packs, glossary, and local cache first; falls back to the configured online API for unmatched text and saves results to local cache.'
    },
    '不调用任何网络 API，完全离线且零费用；仅使用游戏词库包、通用术语词典与本地缓存进行即时匹配，未命中条目保持原文不覆盖。': {
        'en': 'Never calls any network API (fully offline, zero cost); matches only against game packs, glossary, and local cache, leaving unmatched text uncovered.'
    },
    '本地翻译 · 词库与缓存': {'en': 'Local Mode · Packs & Cache'},
    '离线模式 · 0 API': {'en': 'Offline · 0 API'},
    '全屏翻译': {'en': 'Fullscreen'},
    '翻译整个屏幕内容': {'en': 'Translate entire screen'},
    '应用窗口翻译': {'en': 'App Window'},
    '翻译指定窗口内容': {'en': 'Translate a specific window'},
    '选取翻译': {'en': 'Region'},
    '框选区域进行翻译': {'en': 'Select an area to translate'},
    '一句话模式': {'en': 'Single sentence'},
    '框内所有文本合并为一句翻译': {'en': 'Merge all text in region into one sentence'},
    '重新选框': {'en': 'Reselect region'},
    '重新选择窗口': {'en': 'Reselect window'},
    '▶  开始翻译': {'en': '▶  Start Translation'},
    '⏹  停止翻译': {'en': '⏹  Stop Translation'},
    '已停止': {'en': 'Stopped'},
    '准备中...': {'en': 'Preparing...'},
    '翻译中...': {'en': 'Translating...'},
    'F6 切换翻译': {'en': 'F6 toggle'},
    '翻译已开始，设置窗口已隐藏\n右键托盘图标可恢复': {
        'en': 'Translation started, window hidden.\nRight-click tray icon to restore.'
    },
    '已选区域: {w}×{h}  点击「开始翻译」': {
        'en': 'Region: {w}×{h}  Click "Start Translation"'
    },
    '未找到可用窗口': {'en': 'No available windows found'},
    '请选择要翻译的窗口：': {'en': 'Select a window to translate:'},
    '选择应用窗口': {'en': 'Select App Window'},
    '双击或选中要翻译的游戏窗口': {'en': 'Double-click or select a game window to translate'},
    '输入关键词筛选窗口...': {'en': 'Filter windows by keyword...'},
    '刷新窗口列表': {'en': 'Refresh window list'},
    '未找到匹配的窗口': {'en': 'No matching windows found'},
    '共 {n} 个可用窗口': {'en': '{n} available windows'},
    '匹配 {shown} / {total} 个窗口': {'en': 'Matching {shown} / {total} windows'},
    '确定绑定': {'en': 'Bind Window'},
    '已绑定: {title}': {'en': 'Bound: {title}'},
    '目标窗口未在前台，已暂停翻译': {'en': 'Target window inactive, translation paused'},
    '目标窗口已最小化或关闭，等待恢复...': {'en': 'Target window minimized or closed, waiting...'},


    # ===== 翻译模式预设 =====
    '性能': {'en': 'Performance'},
    '综合': {'en': 'Balanced'},
    '精细': {'en': 'Accurate'},
    '性能模式：最快翻译速度，降低 OCR 负载': {
        'en': 'Performance: fastest speed, lower OCR load'
    },
    '综合模式：平衡速度与准确度（推荐）': {
        'en': 'Balanced: speed and accuracy (recommended)'
    },
    '精细模式：最高准确度，高分辨率 OCR': {
        'en': 'Accurate: highest accuracy, high-res OCR'
    },
    '推荐': {'en': 'Recommended'},


    # ===== 设置页导航 =====
    '常规': {'en': 'General'},
    '翻译源': {'en': 'Providers'},
    '性能': {'en': 'Performance'},
    '界面': {'en': 'Interface'},
    '开发者': {'en': 'Developer'},
    '返回': {'en': 'Back'},


    # ===== 设置页 - 常规 =====
    '翻译预设': {'en': 'Translation Preset'},
    '选择预设后会自动调整下方参数，也可手动微调': {
        'en': 'Selecting a preset auto-adjusts parameters below. Manual tuning also available.'
    },
    '截图与识别引擎': {'en': 'Capture & OCR Engine'},
    '截图引擎': {'en': 'Screenshot Engine'},
    'DXGI 高速（推荐）': {'en': 'DXGI Fast (Recommended)'},
    'mss 兼容（旧方案）': {'en': 'mss Compatible (Legacy)'},
    '翻译结果缓存': {'en': 'Translation Cache'},
    '增量 OCR': {'en': 'Incremental OCR'},
    '多尺度识别': {'en': 'Multi-scale Recognition'},
    '时空滤波': {'en': 'Temporal-Spatial Filter'},
    '确认帧数': {'en': 'Confirm Frames'},
    '脏矩形网格大小': {'en': 'Dirty Rect Grid Size'},
    '脏矩形 MAD 阈值': {'en': 'Dirty Rect MAD Threshold'},
    '多尺度检测宽度': {'en': 'Multi-scale Detect Width'},


    # ===== 设置页 - 翻译源 =====
    '当前翻译源': {'en': 'Current Provider'},
    'API 配置': {'en': 'API Configuration'},
    '测试翻译': {'en': 'Test Translation'},
    '测试结果': {'en': 'Test Result'},
    'AppID': {'en': 'AppID'},
    '密钥': {'en': 'Secret Key'},
    'API Key': {'en': 'API Key'},
    '模型': {'en': 'Model'},
    '接口地址': {'en': 'Endpoint URL'},
    '源语言': {'en': 'Source Language'},
    '目标语言': {'en': 'Target Language'},
    '自动检测': {'en': 'Auto Detect'},


    # ===== 设置页 - 性能 =====
    'OCR 预热': {'en': 'OCR Warmup'},
    '启动后台线程提前加载 OCR 模型，避免首次翻译卡顿': {
        'en': 'Preload OCR model in background to avoid first-translation lag'
    },
    '画面变化检测': {'en': 'Frame Change Detection'},
    '全屏模式下仅在画面变化时重新翻译，节省资源': {
        'en': 'Only retranslate when screen changes (fullscreen mode), saves resources'
    },
    '动态循环间隔': {'en': 'Dynamic Loop Interval'},
    '根据处理速度动态调整截图间隔': {
        'en': 'Dynamically adjust screenshot interval based on processing speed'
    },
    '过滤 URL/代码': {'en': 'Filter URL/Code'},
    '过滤 URL、路径、代码符号等无意义内容': {
        'en': 'Filter URLs, paths, code symbols and other meaningless content'
    },
    'OCR 参数': {'en': 'OCR Parameters'},
    '循环速度': {'en': 'Loop Speed'},
    '段落合并': {'en': 'Paragraph Merge'},


    # ===== 设置页 - 界面 =====
    '翻译弹层样式': {'en': 'Overlay Style'},
    '字号比例': {'en': 'Font Scale'},
    '弹层背景透明度': {'en': 'Overlay Opacity'},
    '弹层背景圆角大小': {'en': 'Overlay Border Radius'},
    '水平内边距': {'en': 'Horizontal Padding'},
    '垂直内边距': {'en': 'Vertical Padding'},
    '最小间距': {'en': 'Min Gap'},
    '位置容差': {'en': 'Position Tolerance'},
    '匹配原文字号': {'en': 'Match original font size'},


    # ===== 初始化 =====
    '初始化': {'en': 'Initialize'},
    '初始化设置': {'en': 'Initialize Settings'},
    '重新进行初始设置': {'en': 'Re-run initial setup'},
    '确定要将所有设置恢复为默认值吗？\n\n此操作会重置：\n• 翻译源设置\n• 性能参数（OCR、循环、合并）\n• 界面样式（字号、边距、圆角）\n\n翻译源密钥也会被清空，请提前备份。': {
        'en': 'Are you sure you want to reset all settings to defaults?\n\nThis will reset:\n• Translation provider settings\n• Performance parameters (OCR, loop, merge)\n• Interface style (font, padding, radius)\n\nAPI keys will also be cleared. Please back up first.'
    },
    '已初始化': {'en': 'Initialized'},
    '所有设置已恢复为默认值。': {'en': 'All settings have been restored to defaults.'},


    # ===== 欢迎引导 =====
    '欢迎使用': {'en': 'Welcome to'},
    '首次使用请完成简单设置（约 30 秒）': {
        'en': 'Complete a quick setup for first-time use (about 30 seconds)'
    },
    '选择软件界面语言': {'en': 'Choose interface language'},
    '选择默认翻译源': {'en': 'Choose default translation provider'},
    '选择翻译预设': {'en': 'Choose translation preset'},
    '稍后可在设置中修改': {'en': 'Can be changed later in settings'},
    '完成设置，开始使用': {'en': 'Setup complete, start using'},
    '已保存您的偏好设置': {'en': 'Your preferences have been saved'},


    # ===== 托盘菜单 =====
    '显示主窗口': {'en': 'Show Main Window'},
    '隐藏主窗口': {'en': 'Hide Main Window'},
    '打开设置': {'en': 'Open Settings'},
    '退出': {'en': 'Quit'},


    # ===== 翻译源名称（与 translation.py 中 PROVIDERS 对应）=====
    'AI 翻译': {'en': 'AI Translation'},
    '百度翻译': {'en': 'Baidu Translate'},
    '有道翻译': {'en': 'Youdao Translate'},
    'DeepL': {'en': 'DeepL'},


    # ===== 语言代码显示名 =====
    '自动': {'en': 'Auto'},
    '英语': {'en': 'English'},
    '日语': {'en': 'Japanese'},
    '韩语': {'en': 'Korean'},
    '中文': {'en': 'Chinese'},
    '法语': {'en': 'French'},
    '德语': {'en': 'German'},
    '西班牙语': {'en': 'Spanish'},


    # ===== 设置页 - 补充 =====
    '← 返回': {'en': '← Back'},
    '初始化': {'en': 'Initialize'},
    '翻译引擎': {'en': 'Translation Engine'},
    'API 密钥': {'en': 'API Key'},
    '地址': {'en': 'URL'},
    '快速预设:': {'en': 'Quick Presets:'},
    '快捷预设（一键填充接口与模型）': {'en': 'Quick Presets (One-click URL & Model)'},
    '预设': {'en': 'Preset'},
    '默认模型': {'en': 'Default Model'},
    '自定义配置': {'en': 'Custom'},
    '共 {n} 项': {'en': '{n} presets'},
    '收起': {'en': 'Collapse'},
    '百炼 Qwen-Flash': {'en': 'DashScope Qwen-Flash'},
    '百炼 Qwen-MT': {'en': 'DashScope Qwen-MT'},
    'DeepSeek Flash': {'en': 'DeepSeek Flash'},
    '豆包': {'en': 'Doubao'},
    '本地 Ollama': {'en': 'Local Ollama'},
    'OpenAI': {'en': 'OpenAI'},
    'OpenRouter': {'en': 'OpenRouter'},
    'OpenCode Zen': {'en': 'OpenCode Zen'},
    'Google Gemini': {'en': 'Google Gemini'},
    'xAI Grok': {'en': 'xAI Grok'},
    'OpenDesign Go': {'en': 'OpenDesign Go'},
    '获取列表': {'en': 'Fetch Models'},
    '获取中...': {'en': 'Fetching...'},
    '可手动输入或点击右侧获取官方列表': {'en': 'Type model ID or click Fetch Models'},
    '正在获取官方模型列表...': {'en': 'Fetching official model list...'},
    '已获取 {n} 个模型，可下拉选择或手动输入': {'en': 'Loaded {n} models. Pick from list or type manually'},
    '获取失败：{err}': {'en': 'Fetch failed: {err}'},
    '百度 AppID': {'en': 'Baidu AppID'},
    '百度 Secret Key': {'en': 'Baidu Secret Key'},
    '有道 AppID（应用ID）': {'en': 'Youdao AppID'},
    '有道 Secret Key（应用密钥）': {'en': 'Youdao Secret Key'},
    '注册地址：https://ai.youdao.com/console/  免费额度 48 万字符/月': {
        'en': 'Register: https://ai.youdao.com/console/  Free quota: 480K chars/month'
    },


    # ===== 预设方案描述 =====
    '最快翻译速度，降低 OCR 分辨率与检测灵敏度': {
        'en': 'Fastest speed, lower OCR resolution and detection sensitivity'
    },
    '极速低占用，0.75x 轻量 OCR + 小分片并发上屏': {
        'en': 'Fastest and lightweight: 0.75x OCR + small parallel batches'
    },
    '速度与准确度平衡，适合大多数场景': {
        'en': 'Balanced speed and accuracy, suitable for most scenarios'
    },
    '原生分辨率与响应速度均衡，适合大多数游戏场景': {
        'en': 'Balanced native resolution and speed for most games'
    },
    '最高准确度，高分辨率 OCR，严格检测': {
        'en': 'Highest accuracy, high-res OCR, strict detection'
    },
    '小字与复杂背景增强，1.5x 放大锐化 OCR + 2帧稳定确认': {
        'en': 'Enhanced for tiny text: 1.5x sharpened OCR + 2-frame confirm'
    },
    '选择预设方案，一键应用对应的性能与翻译参数': {
        'en': 'Choose a preset to apply performance and translation parameters'
    },
    '点击选择预设方案，自动覆盖性能页中的相关参数。': {
        'en': 'Click to select a preset. Related parameters in the Performance tab will be overridden.'
    },


    # ===== 截图与识别引擎 =====
    '可用': {'en': 'Available'},
    '未安装': {'en': 'Not Installed'},
    '缓存可用': {'en': 'Cache Available'},
    '缓存缺失': {'en': 'Cache Missing'},
    '多尺度可用': {'en': 'Multi-scale Available'},
    '多尺度缺失': {'en': 'Multi-scale Missing'},
    '通过 DXGI 高速截图、Windows 原生 OCR（日文极速）、局部脏矩形增量更新与 SQLite 缓存，在全屏和游戏窗口模式下实现「固定 UI 稳住不闪 + 详情实时刷新」。': {
        'en': 'Combines DXGI fast capture, Windows native OCR, dirty-rect incremental updates, and SQLite cache for stable UI overlays and real-time updates in fullscreen and windowed modes.'
    },
    '未安装 dxcam，无法使用 DXGI 引擎': {
        'en': 'dxcam not installed. DXGI engine unavailable.'
    },
    '依赖模块未安装，无法启用': {
        'en': 'Dependency not installed. Cannot enable.'
    },
    'SQLite 持久化缓存翻译结果，重复内容 0 延迟': {
        'en': 'SQLite persistent cache for translation results. Zero latency for repeated content.'
    },
    '当前缓存：{size}（{entries} 条）': {
        'en': 'Current cache: {size} ({entries} entries)'
    },
    '当前缓存：不可用': {
        'en': 'Current cache: Unavailable'
    },
    '清除缓存': {
        'en': 'Clear Cache'
    },
    '当前暂无可清除的缓存': {
        'en': 'No cache to clear'
    },
    '确认清除翻译结果缓存？': {
        'en': 'Confirm Clear Translation Cache?'
    },
    '当前缓存：{size}（共 {entries} 条记录）。\n\n清除翻译缓存会带来以下影响与风险：\n1. 历史译文全部丢失：已缓存的游戏文本需要重新请求翻译，无法再 0 延迟直接复用。\n2. 翻译速度明显变慢：再次进入相同游戏界面或对话时，需重新等待网络与 AI 响应，画面刷新延迟增加。\n3. 增加接口费用与额度消耗：使用付费 AI API（按 Token 计费）时，重复内容将重新计费或消耗额度。\n4. 不可撤销：缓存数据库清空后无法恢复（不影响游戏词库包与软件设置）。\n\n确定要继续清除吗？': {
        'en': 'Current cache: {size} ({entries} entries).\n\nClearing the translation cache has the following impacts and risks:\n1. All cached translations will be lost: previously translated game text must be translated again instead of instant 0ms reuse.\n2. Noticeably slower translation: revisiting the same game screens or dialogues will wait for network/AI responses again, increasing latency.\n3. Extra API cost and quota usage: paid AI APIs (billed per token) will be charged or consume quota again for repeated text.\n4. Irreversible: cleared cache records cannot be recovered (game packs and app settings are not affected).\n\nAre you sure you want to continue?'
    },
    '缓存已清除': {
        'en': 'Cache Cleared'
    },
    '翻译结果缓存已清空，已释放 {size}（原 {entries} 条记录）。': {
        'en': 'Translation cache cleared. Freed {size} ({entries} entries removed).'
    },
    '清除失败': {
        'en': 'Clear Failed'
    },
    '清除翻译缓存时出错：{err}': {
        'en': 'Failed to clear translation cache: {err}'
    },
    '增量 OCR（脏矩形）': {'en': 'Incremental OCR (Dirty Rect)'},
    '仅识别屏幕变化区域，全屏翻译速度提升显著': {
        'en': 'Only recognizes changed screen areas. Significantly speeds up fullscreen translation.'
    },
    '低分辨率快速检测 + 小字体区域高清重识别': {
        'en': 'Low-res fast detection + high-res re-recognition for small font areas'
    },
    '连续多帧确认文本稳定性，过滤 OCR 单帧抖动': {
        'en': 'Confirms text stability across multiple frames, filtering single-frame OCR jitter'
    },


    # ===== 性能页滑块 =====
    '时空滤波确认帧数': {'en': 'Temporal Filter Confirm Frames'},
    '连续多少帧识别到相同文本才输出；1=立即输出，3=最稳定但延迟略增': {
        'en': 'Consecutive frames with same text before output. 1=instant, 3=most stable but slightly delayed'
    },
    '增量 OCR 的检测网格大小；越小越精细但 CPU 占用更高': {
        'en': 'Detection grid size for incremental OCR. Smaller = finer but higher CPU usage'
    },
    '像素差均值超过此值才判定为变化；越小越敏感，越大越抗噪': {
        'en': 'Pixel difference threshold for change detection. Smaller = more sensitive, larger = more noise-resistant'
    },
    '低分辨率检测阶段的目标宽度；越小越快但可能漏小字': {
        'en': 'Target width for low-res detection. Smaller = faster but may miss small text'
    },
    'OCR 参数 - 全屏模式': {'en': 'OCR Parameters - Fullscreen'},
    '分辨率上限 (像素)': {'en': 'Max Resolution (px)'},
    '更小 = 更快，但可能降低小字识别率；1088~1280 为推荐范围': {
        'en': 'Smaller = faster, but may reduce small text recognition. Recommended: 1088-1280'
    },
    '检测阈值 (box_thresh)': {'en': 'Detection Threshold (box_thresh)'},
    '越高 = 越快但可能漏字；0.50~0.65 为推荐范围': {
        'en': 'Higher = faster but may miss text. Recommended: 0.50-0.65'
    },
    '框扩展比 (unclip_ratio)': {'en': 'Box Expansion Ratio (unclip_ratio)'},
    '检测框扩展倍数；1.5~2.0 为推荐范围': {
        'en': 'Detection box expansion factor. Recommended: 1.5-2.0'
    },
    '文本置信度 (text_score)': {'en': 'Text Confidence (text_score)'},
    '低于此值的识别结果被过滤；0.40~0.55 为推荐范围': {
        'en': 'Results below this value are filtered. Recommended: 0.40-0.55'
    },
    '结果过滤阈值 (conf)': {'en': 'Result Filter Threshold (conf)'},
    'OCR 置信度低于此值的结果被丢弃；0.30~0.50 为推荐范围': {
        'en': 'OCR results below this confidence are discarded. Recommended: 0.30-0.50'
    },
    'OCR 参数 - 字幕模式（选区/窗口）': {'en': 'OCR Parameters - Subtitle (Region/Window)'},
    '字幕区域小，640~960px 足够且更快': {
        'en': 'Subtitle areas are small. 640-960px is sufficient and faster'
    },
    '字幕字体大，可用高阈值加速；0.60~0.70 为推荐范围': {
        'en': 'Subtitle fonts are large. Higher threshold speeds up. Recommended: 0.60-0.70'
    },
    '字幕字体大，减少框扩展加速；1.3~1.8 为推荐范围': {
        'en': 'Subtitle fonts are large. Less expansion speeds up. Recommended: 1.3-1.8'
    },
    '0.45~0.55 为推荐范围': {'en': 'Recommended: 0.45-0.55'},
    '字幕模式循环间隔 (ms)': {'en': 'Subtitle Loop Interval (ms)'},
    '选区/窗口模式的基础检测间隔；越小越快但 CPU 占用越高': {
        'en': 'Base detection interval for region/window mode. Smaller = faster but higher CPU'
    },
    '全屏模式循环间隔 (ms)': {'en': 'Fullscreen Loop Interval (ms)'},
    '全屏模式的基础检测间隔': {'en': 'Base detection interval for fullscreen mode'},
    '画面变化敏感度 (MAD阈值)': {'en': 'Frame Change Sensitivity (MAD Threshold)'},
    '全屏模式专用；越小越敏感（2=极敏感，8=迟钝）；字幕模式跳过此检测': {
        'en': 'Fullscreen only. Smaller = more sensitive (2=very sensitive, 8=sluggish). Skipped in subtitle mode.'
    },
    '帧确认数': {'en': 'Frame Confirm Count'},
    '连续多少帧变化才触发翻译；1=立即触发，2=避免单帧噪声；字幕模式固定为1': {
        'en': 'Consecutive changed frames before translation. 1=instant, 2=avoids single-frame noise. Fixed to 1 in subtitle mode.'
    },
    '段落合并算法': {'en': 'Paragraph Merge Algorithm'},
    '相对行距阈值 (rel_gap)': {'en': 'Relative Line Gap Threshold (rel_gap)'},
    '行距/行高的最大比值；1.0=紧贴，1.5=宽松，2.0=极宽松；越大越容易合并': {
        'en': 'Max ratio of line gap to line height. 1.0=tight, 1.5=loose, 2.0=very loose. Larger = easier to merge.'
    },
    '硬断阈值 (hard_cut)': {'en': 'Hard Break Threshold (hard_cut)'},
    '行距超过此值时绝对断开；应大于相对行距阈值': {
        'en': 'Absolute break when line gap exceeds this value. Should be larger than relative gap threshold.'
    },
    '左缩进差阈值 (rel_indent)': {'en': 'Left Indent Diff Threshold (rel_indent)'},
    '左缩进差/行高的最大比值；1.5=允许1.5倍行高的缩进差': {
        'en': 'Max ratio of indent diff to line height. 1.5=allows 1.5x line height indent diff.'
    },
    '字号差阈值 (size_diff)': {'en': 'Font Size Diff Threshold (size_diff)'},
    '相邻行字号差最大比值；0.4=允许40%字号差异': {
        'en': 'Max font size ratio between adjacent lines. 0.4=allows 40% size difference.'
    },
    '水平重叠阈值 (x_overlap)': {'en': 'Horizontal Overlap Threshold (x_overlap)'},
    '相邻行水平重叠最小比值；0.45=需45%重叠才合并': {
        'en': 'Min horizontal overlap ratio between adjacent lines. 0.45=requires 45% overlap to merge.'
    },
    '{v}帧': {'en': '{v} frames'},


    # ===== 界面页补充 =====
    '匹配原字体大小': {'en': 'Match Original Font Size'},
    '背景不透明度': {'en': 'Background Opacity'},
    '弹层背景透明度，值越大越不透明；85% 为默认': {
        'en': 'Overlay background transparency. Higher = more opaque. Default: 85%'
    },
    '翻译文字大小缩放；100% = 与原字号完全一致': {
        'en': 'Translation text size scale. 100% = same as original'
    },
    '背景圆角': {'en': 'Background Radius'},
    '弹层背景圆角大小；0 = 直角，10 = 中等圆角': {
        'en': 'Overlay background corner radius. 0=square, 10=medium round'
    },
    '水平边距 (X)': {'en': 'Horizontal Padding (X)'},
    '弹层左右内边距；值越大越宽': {
        'en': 'Left/right padding of overlay. Larger = wider'
    },
    '垂直边距 (Y)': {'en': 'Vertical Padding (Y)'},
    '弹层上下内边距；值越大越高': {
        'en': 'Top/bottom padding of overlay. Larger = taller'
    },
    '弹层最小间距': {'en': 'Overlay Min Gap'},
    '相邻弹层之间的最小距离；防止叠加': {
        'en': 'Min distance between adjacent overlays. Prevents overlapping.'
    },
    '位置复用容差': {'en': 'Position Reuse Tolerance'},
    '同位置文字判定距离；值越大越容易复用旧标签（减少闪烁）': {
        'en': 'Distance threshold for same-position text. Larger = easier to reuse old labels (less flicker)'
    },
    '快捷键': {'en': 'Shortcuts'},
    '开始/停止翻译': {'en': 'Start/Stop Translation'},
    '停止当前翻译任务': {'en': 'Stop current translation task'},


    # ===== 托盘与状态补充 =====
    '时译 - 实时屏幕翻译': {'en': 'ShiYi - Real-time Translation'},
    '显示设置窗口': {'en': 'Show Settings Window'},
    '开始/停止翻译 (F6)': {'en': 'Start/Stop Translation (F6)'},
    '已最小化到托盘': {'en': 'Minimized to tray'},
    '翻译中': {'en': 'Translating'},
    '已隐身': {'en': 'Hidden'},
    '隐藏覆盖层': {'en': 'Hide Overlay'},
    '显示覆盖层': {'en': 'Show Overlay'},
    '强制刷新画面': {'en': 'Force Refresh'},
    '翻译进度 {done}/{total} ({pct}%)': {'en': 'Progress {done}/{total} ({pct}%)'},
    '错误: {err}': {'en': 'Error: {err}'},
    '🔄  重新选框': {'en': '🔄  Reselect region'},
    '🔄  重新选择窗口': {'en': '🔄  Reselect window'},


    # ===== 开发者页 =====
    '开发者选项': {'en': 'Developer Options'},
    '以下选项用于开发者调试或发布前恢复出厂状态，普通用户请勿使用。': {
        'en': 'These options are for developer debugging or factory reset before release. Not for regular users.'
    },
    '恢复出厂设置': {'en': 'Factory Reset'},
    '将应用恢复到首次启动时的状态：\n• 清空所有配置（翻译源密钥、参数设置等）\n• 清空翻译结果缓存（SQLite）\n• 所有参数恢复默认值\n• 当前设置面板立即刷新': {
        'en': 'Restore the app to first-launch state:\n• Clear all settings (provider keys, parameters, etc.)\n• Clear translation result cache (SQLite)\n• All parameters restored to defaults\n• Settings panel refreshes immediately'
    },
    '确认恢复出厂设置？': {'en': 'Confirm Factory Reset?'},
    '此操作将清空所有设置和翻译缓存。\n\n请确认：\n• 所有翻译源 API 密钥将被删除\n• 所有自定义参数将恢复默认\n• 翻译缓存数据库将清空\n\n此操作无法撤销，是否继续？': {
        'en': 'This will clear all settings and translation cache.\n\nConfirm:\n• All API keys will be deleted\n• All custom parameters restored to defaults\n• Translation cache database will be cleared\n\nThis cannot be undone. Continue?'
    },
    '已恢复出厂设置': {'en': 'Factory Reset Complete'},
    '所有设置已恢复为默认值。': {
        'en': 'All settings have been restored to defaults.'
    },
    '调试信息': {'en': 'Debug Info'},
    '调整原位覆盖层外观、边距、容差与全局热键说明': {
        'en': 'Customize overlay appearance, padding, reuse tolerance, and hotkeys'
    },
    '调优 DXGI 截屏、OCR 引擎、脏矩形检测与段落合并': {
        'en': 'Tune DXGI capture, OCR engines, dirty-rect detection, and paragraph merging'
    },
    '一键切换场景预设，自动同步性能与识别参数': {
        'en': 'Switch scene presets to sync performance and OCR parameters in one click'
    },
    '调试信息与恢复出厂配置': {
        'en': 'Diagnostics and factory reset'
    },
    '已为你推荐均衡预设，点击卡片即可立即应用并同步至性能页。': {
        'en': 'Recommended balanced preset is active; click any card to apply immediately.'
    },

    # ===== 设置模式（简约 / 专业）=====
    '简约': {'en': 'Simple'},
    '专业': {'en': 'Pro'},
    '切换设置模式：简约模式仅保留常用设置，专业模式显示全部底层参数': {
        'en': 'Switch settings view: Simple keeps common options, Pro shows all advanced parameters'
    },
    '常用引擎设置': {'en': 'Core Engine Settings'},
    '默认配置已针对主流游戏优化；仅在出现黑屏或识别异常时调整引擎。': {
        'en': 'Defaults are tuned for most games. Change engines only if you hit black screen or OCR issues.'
    },
    '选择常用截屏与 OCR 引擎，更多底层参数请切换至专业模式': {
        'en': 'Choose core capture and OCR engines. Switch to Pro mode for fine-grained tuning'
    },
    '调整原位覆盖层外观、字号与全局热键说明': {
        'en': 'Customize overlay appearance, font scale, and global hotkeys'
    },
    '当前为简约模式，已内置《蓝色星原》最优默认参数并隐藏底层微调项；如需精细调节，请在左下角切换至「专业」模式。': {
        'en': 'Simple mode uses built-in defaults tuned for Azur Promilia and hides low-level parameters. Switch to Pro mode at bottom-left for fine tuning.'
    },
    '简约模式已隐藏圆角、边距与位置容差等微调项，可在左下角切换至「专业」模式调节。': {
        'en': 'Simple mode hides corner radius, padding, and reuse tolerance controls. Switch to Pro mode at bottom-left to adjust them.'
    },
    '恢复默认': {'en': 'Reset Defaults'},

    # ===== 词库与直替管理交互列表 =====
    '{name} ({t}词/{e}段)': {'en': '{name} ({t} terms / {e} entries)'},
    '当前包：{t} 条专有名词 / 已启用 {en}/{e} 条直替描述': {
        'en': 'Active pack: {t} terms / {en}/{e} direct entries enabled'
    },
    '中文参考库（配对直替）': {'en': 'CN Reference Library'},
    '搜索原文或译文...': {'en': 'Search source or target term...'},
    '编辑选中': {'en': 'Edit Selected'},
    '删除选中': {'en': 'Delete Selected'},
    '原文术语': {'en': 'Source Term'},
    '中文译名': {'en': 'Target Term'},
    '取消编辑': {'en': 'Cancel Edit'},
    '保存修改': {'en': 'Save Changes'},
    '编辑术语': {'en': 'Edit Term'},
    '共 {n} 条': {'en': '{n} total'},
    '{shown}/{total} 条': {'en': '{shown}/{total} items'},
    '请先在表格中选中一条术语': {'en': 'Please select a term in the table first'},
    '搜索备注、原文或中文直替...': {'en': 'Search note, source, or Chinese text...'},
    '启用': {'en': 'On'},
    '分类': {'en': 'Category'},
    '名称 / 备注': {'en': 'Name / Note'},
    '全部分类 ({n})': {'en': 'All Categories ({n})'},
    '技能 ({n})': {'en': 'Skills ({n})'},
    '灵子 ({n})': {'en': 'Animas ({n})'},
    '装备 ({n})': {'en': 'Equipment ({n})'},
    '道具 / 礼物 ({n})': {'en': 'Items / Gifts ({n})'},
    '料理 / 奇波 / 界面 ({n})': {'en': 'Dishes / Kibo / UI ({n})'},
    '技能': {'en': 'Skill'},
    '灵子': {'en': 'Anima'},
    '装备': {'en': 'Equipment'},
    '道具': {'en': 'Item'},
    '礼物': {'en': 'Gift'},
    '料理': {'en': 'Dish'},
    '奇波': {'en': 'Kibo'},
    '鞍具': {'en': 'Saddle'},
    '工具': {'en': 'Tool'},
    '界面': {'en': 'UI'},
    '全局词典不支持长描述': {'en': 'Global glossary has no long entries'},
    '勾选启用该直替词条，取消勾选可临时停用': {
        'en': 'Checked to enable this direct entry; uncheck to pause it'
    },
    '显示 {n} 条': {'en': 'Showing {n}'},
    '请先在表格中选中一条直替词条': {'en': 'Please select a direct entry in the table first'},
    '编辑直替词条': {'en': 'Edit Direct Entry'},
    '收录官方 Wiki 中文资料，可按名称或效果快速查找，并一键带入「术语」或「描述直替」表单与日文原文配对。': {
        'en': 'Official CN Wiki reference library. Search items/gear and pair them with JP text into Terms or Direct Entries.'
    },
    '搜索中文名称、效果、套装或获取方式...': {
        'en': 'Search CN name, effect, set bonus, or source...'
    },
    '显示全部': {'en': 'Show All'},
    '子类 / 稀有度': {'en': 'Type / Rarity'},
    '官方中文描述': {'en': 'Official CN Description'},
    '点击上方任意条目查看完整官方中文详情与配对按钮': {
        'en': 'Click any row above to inspect full CN details and pairing actions'
    },
    '配对为名称术语': {'en': 'Pair as Term'},
    '配对为描述直替': {'en': 'Pair as Description'},
    '配对套装/特殊描述': {'en': 'Pair Set / Extra Info'},
    '牵绊礼物 ({n})': {'en': 'Bond Gifts ({n})'},
    '道具 ({n})': {'en': 'Items ({n})'},
    '料理 ({n})': {'en': 'Dishes ({n})'},
    '奇波 ({n})': {'en': 'Kibos ({n})'},
    '鞍具与工具 ({n})': {'en': 'Saddles & Tools ({n})'},
    '牵绊礼物': {'en': 'Bond Gift'},
    '采集工具': {'en': 'Gathering Tool'},
    '0 条': {'en': '0 items'},
    '请先在顶部选择一个具体的游戏词库包（如 蓝色星原：旅谣）以查看对应中文参考库。': {
        'en': 'Please select a specific game pack at the top (e.g. Azur Promilia) to view its CN reference library.'
    },
    '暂无参考库': {'en': 'No reference library'},
    '当前词库包未附带中文参考库（data/references/<pack_id>.json）。': {
        'en': 'No CN reference library found for this pack (data/references/<pack_id>.json).'
    },
    '显示前 {shown}/{total} 条': {'en': 'Showing {shown}/{total}'},
    '主描述': {'en': 'Description'},
    '套装效果': {'en': 'Set Bonus'},
    '详细/特殊描述': {'en': 'Details / Flavor'},
    '获取方式': {'en': 'Source'},
    '套装/特效': {'en': 'Set/Effect'},

    # ===== 界面动效 =====
    '界面动效': {'en': 'UI Animations'},
    '动效强度': {'en': 'Animation Intensity'},
    '轻快': {'en': 'Snappy'},
    '均衡': {'en': 'Balanced'},
    '丰富': {'en': 'Rich'},
    '调节页面切换、平滑滚动、卡片与按钮的动效丰富度': {
        'en': 'Adjust fluidity and richness of transitions, smooth scrolling, cards, and buttons'
    },

    # ===== 首字延迟与模型状态 =====
    '模型 {name}': {'en': 'Model {name}'},
    '翻译源 {name}': {'en': 'Provider {name}'},
    '首字延迟 {val}': {'en': 'TTFT {val}'},
    '首字延迟 --': {'en': 'TTFT --'},
    '响应延迟 {val}': {'en': 'Latency {val}'},
    '测试日译中效果': {'en': 'Test JA->ZH Translation'},
    '测试中...': {'en': 'Testing...'},
    '翻译速度与效果测试': {'en': 'Translation Speed & Output Test'},
    '首字延迟 (TTFT)': {'en': 'First Token (TTFT)'},
    'Token 速度': {'en': 'Token Speed'},
    '总耗时': {'en': 'Total Time'},
    '响应延迟': {'en': 'Response Latency'},
    '正在请求翻译，等待首字响应...': {'en': 'Requesting translation, waiting for first token...'},
    '已收到首字，正在生成译文...': {'en': 'First token received, generating translation...'},
    '正在请求翻译接口...': {'en': 'Requesting translation service...'},
    '测试完成': {'en': 'Test completed'},
    '测试失败：{err}': {'en': 'Test failed: {err}'},
    '原文 (日语)': {'en': 'Source (Japanese)'},
    '译文 (简体中文)': {'en': 'Translation (Simplified Chinese)'},
    '等待返回...': {'en': 'Waiting for response...'},
    '重新测试': {'en': 'Retest'},
    '接口统计 ({n} tok)': {'en': 'API usage ({n} tok)'},
    '估算 ({n} tok)': {'en': 'Estimated ({n} tok)'},
    '非流式接口': {'en': 'Non-streaming'},
    '首字响应': {'en': 'First token'},
    '流式输出': {'en': 'Streaming'},
    '接口未返回译文': {'en': 'No translation returned'},
    '已取消测试': {'en': 'Test cancelled'},

    # ===== 关于与自动更新 =====
    '关于': {'en': 'About'},
    '版本信息、作者主页与自动检查更新': {'en': 'Version info, author page, and automatic updates'},
    '当前版本': {'en': 'Current Version'},
    '作者': {'en': 'Author'},
    '哔哩哔哩个人空间': {'en': 'Bilibili Space'},
    '访问作者主页': {'en': 'Visit Author Page'},
    'GitHub 仓库': {'en': 'GitHub Repository'},
    '打开仓库': {'en': 'Open Repo'},
    '暂未创建（敬请期待）': {'en': 'Not created yet (coming soon)'},
    'GitHub 页面暂未创建': {'en': 'GitHub Page Not Created Yet'},
    'GitHub 仓库页面暂未创建，待发布后将在此关联项目主页并支持检查更新与自动更新。': {
        'en': 'The GitHub repository page has not been created yet. Once published, project links and update checks will be enabled here.'
    },
    '检查更新与自动更新': {'en': 'Check & Auto Update'},
    '默认优先使用 GitHub 官方源检测更新，网络异常时自动切换镜像源。': {
        'en': 'Checks GitHub official source first and automatically falls back to mirrors if unreachable.'
    },
    '启动时自动检查更新': {'en': 'Auto-check on startup'},
    'GitHub 检查更新': {'en': 'Check GitHub Updates'},
    '检查中...': {'en': 'Checking...'},
    '立即自动更新': {'en': 'Auto Update Now'},
    '取消下载': {'en': 'Cancel Download'},
    '未配置仓库': {'en': 'Repo Unconfigured'},
    '等待检测': {'en': 'Ready to Check'},
    '正在检测': {'en': 'Checking'},
    '发现新版本': {'en': 'Update Available'},
    '已是最新': {'en': 'Up to Date'},
    '检测失败': {'en': 'Check Failed'},
    '下载中': {'en': 'Downloading'},
    'GitHub 页面暂未创建，当前仅保留本地版本信息与检查更新入口；创建仓库并填入仓库地址后即可启用在线检测与自动更新。': {
        'en': 'GitHub page is not created yet. Online check and auto-update will work once the repository address is configured.'
    },
    '正在从 GitHub 官方源检查更新（不可用时将自动切换镜像源）...': {
        'en': 'Checking GitHub official source (auto-fallback to mirrors if unreachable)...'
    },
    '当前已是最新版本 v{ver}（来源：{src}）': {
        'en': 'You are on the latest version v{ver} (Source: {src})'
    },
    '发现新版本 v{latest}（当前 v{current}，来源：{src}）': {
        'en': 'New version v{latest} available (Current: v{current}, Source: {src})'
    },
    '检查更新失败：{err}': {'en': 'Update check failed: {err}'},
    '暂无可用新版本可更新，请先执行检查更新。': {
        'en': 'No update available. Please check for updates first.'
    },
    '当前版本未附带自动下载安装包地址，请前往发布页手动下载。': {
        'en': 'No downloadable asset found for this release. Please download manually from the release page.'
    },
    '正在准备下载更新...': {'en': 'Preparing to download update...'},
    '正在从 {src} 下载... {pct}% ({done}/{total})': {
        'en': 'Downloading from {src}... {pct}% ({done}/{total})'
    },
    '正在从 {src} 下载... {done}': {'en': 'Downloading from {src}... {done}'},
    '下载已完成（来源：{src}）': {'en': 'Download complete (Source: {src})'},
    '更新已就绪': {'en': 'Update Ready'},
    '新版本 v{ver} 已下载完成（来源：{src}）。\n\n点击「是」立即关闭当前程序并自动替换重启为新版本；点击「否」稍后手动更新。': {
        'en': 'Version v{ver} has finished downloading (Source: {src}).\n\nClick "Yes" to close Foxo, apply the update, and restart automatically; click "No" to update later.'
    },
    '源码模式暂不支持自动覆盖可执行文件，安装包已保存至：\n{path}\n\n来源：{src}': {
        'en': 'Auto-replace is only supported in packaged builds. The downloaded file is saved at:\n{path}\n\nSource: {src}'
    },
    '自动更新失败': {'en': 'Auto Update Failed'},
    '下载或应用更新时出错：{err}': {'en': 'Failed to download or apply update: {err}'},
    '已取消更新下载。': {'en': 'Update download cancelled.'},
    '更新公告': {'en': 'Release Notes'},
    '当前版本 v{ver}': {'en': 'Current v{ver}'},
    'GitHub 页面暂未创建，当前显示本地版本公告；配置仓库后将自动拉取在线更新公告。': {
        'en': 'GitHub page is not created yet; showing local release notes. Online release notes will load automatically once configured.'
    },
    '发现 Foxo 新版本 v{ver}': {'en': 'Foxo v{ver} Available'},
    '点击托盘图标打开主窗口，在设置「关于」页可查看更新公告并一键自动更新。': {
        'en': 'Open Settings -> About to read release notes and update automatically.'
    },

    # ===== 显卡加速 OCR 与 AI 高并发极速模式 =====
    '自动推荐': {'en': 'Auto (Recommended)'},
    '具备显卡加速与日文模型时自动优先 RapidOCR GPU，否则优先 WinRT 原生 OCR': {
        'en': 'Automatically prefers RapidOCR GPU with the Japanese model when ready, otherwise WinRT Native OCR'
    },
    'Windows 原生': {'en': 'Windows Native'},
    '仅使用系统 WinRT OCR，零显存占用': {'en': 'Use Windows built-in WinRT OCR only (zero VRAM usage)'},
    'RapidOCR (日文/GPU)': {'en': 'RapidOCR (JP/GPU)'},
    '使用 RapidOCR 本地推理，开启显卡加速与日文模型时抗描边准确度最高': {
        'en': 'Local RapidOCR inference with best outlined-text accuracy when DirectML GPU & JP model are enabled'
    },
    '下载日文模型 (9.3MB)': {'en': 'Download JP Model (9.3MB)'},
    '下载 PP-OCRv5 模型 (~20MB)': {'en': 'Download PP-OCRv5 Model (~20MB)'},
    'DirectML GPU 已就绪': {'en': 'DirectML GPU Ready'},
    'DirectML 未启用（CPU 模式）': {'en': 'DirectML Unavailable (CPU Mode)'},
    '日文 PP-OCRv4 模型：已就绪': {'en': 'JP PP-OCRv4 Model: Ready'},
    'PP-OCRv5 日文增强模型：已就绪': {'en': 'PP-OCRv5 JP-Enhanced Model: Ready'},
    '日文模型已就绪': {'en': 'JP Model Ready'},
    '日文 PP-OCRv4 模型：未下载': {'en': 'JP PP-OCRv4 Model: Not Downloaded'},
    'PP-OCRv5 日文增强模型：未下载': {'en': 'PP-OCRv5 JP-Enhanced Model: Not Downloaded'},
    '下载中...': {'en': 'Downloading...'},
    '正在下载日文 PP-OCRv4 轻量识别模型...': {'en': 'Downloading JP PP-OCRv4 lightweight recognition model...'},
    '正在下载 PP-OCRv5 日文增强识别模型...': {'en': 'Downloading PP-OCRv5 JP-enhanced recognition model...'},
    '正在下载日文 PP-OCRv4 模型... {pct}%': {'en': 'Downloading JP PP-OCRv4 model... {pct}%'},
    '正在下载 PP-OCRv5 模型... {pct}%': {'en': 'Downloading PP-OCRv5 model... {pct}%'},
    '正在下载日文 PP-OCRv4 模型... {mb:.1f}MB': {'en': 'Downloading JP PP-OCRv4 model... {mb:.1f}MB'},
    '正在下载 PP-OCRv5 模型... {mb:.1f}MB': {'en': 'Downloading PP-OCRv5 model... {mb:.1f}MB'},
    '日文模型下载失败：{err}': {'en': 'JP model download failed: {err}'},
    '重试下载': {'en': 'Retry Download'},
    '显卡加速 OCR (DirectML)': {'en': 'GPU-Accelerated OCR (DirectML)'},
    '使用独显/核显加速 RapidOCR 日文模型识别，兼顾高精度与低延迟': {
        'en': 'Accelerate RapidOCR JP recognition with dedicated or integrated GPU for high accuracy and low latency'
    },
    '使用独显/核显加速 RapidOCR，免去纯 CPU 高耗时推理': {
        'en': 'Accelerate RapidOCR on GPU to avoid heavy CPU inference overhead'
    },
    '日文 PP-OCRv4 轻量模型': {'en': 'JP PP-OCRv4 Lightweight Model'},
    'PP-OCRv5 日文增强模型': {'en': 'PP-OCRv5 JP-Enhanced Model'},
    'RapidOCR 优先加载日文专用识别模型，显著提升假名与描边字准确率': {
        'en': 'Prefer the dedicated Japanese PP-OCRv4 model for much higher kana and outlined-text accuracy'
    },
    'RapidOCR 优先加载 PP-OCRv5 日文增强检测与识别模型，显著提升假名与描边字准确率': {
        'en': 'Prefer PP-OCRv5 JP-enhanced detection and recognition models for much higher kana and outlined-text accuracy'
    },
    '低分辨率快速检测 + 小字体区域高清重识别（RapidOCR CPU 模式）': {
        'en': 'Fast low-res detection + high-res re-recognition for small text (RapidOCR CPU mode)'
    },
    'AI 高并发极速模式': {'en': 'AI High-Concurrency Turbo Mode'},
    '细粒度多线程并发分片与长句独立快车道，大幅降低整屏等待时间': {
        'en': 'Fine-grained multi-threaded batching and dedicated fast-lane for long sentences to minimize latency'
    },
    '注入游戏术语词典（稳定命中 Prompt Cache）': {
        'en': 'Inject Game Glossary (Stable Prompt Cache Hit)'
    },
    'AI 最大并发数': {'en': 'Max AI Concurrency'},
    '{v} 并发': {'en': '{v} concurrent'},
    '同时在途的最大 AI 请求数；DeepSeek 等高并发接口建议 12 到 24': {
        'en': 'Max in-flight AI requests; 12 to 24 recommended for high-concurrency APIs like DeepSeek'
    },
    '同时在途的最大 AI 请求数；直连低延迟接口建议 8 到 16，高延迟代理会自动合并分片': {
        'en': 'Max in-flight AI requests; 8 to 16 for direct low-latency APIs, while high-TTFT proxies coalesce chunks automatically'
    },
    '极速模式每批条数': {'en': 'Turbo Chunk Size'},
    '{v}条/片': {'en': '{v}/chunk'},
    '1=单条全并发最快，2=推荐兼顾速度与 Prompt Cache 成本': {
        'en': '1 = fastest full concurrency; 2 = recommended balance of speed and Prompt Cache cost'
    },
    '短词每批条数；默认 6 兼顾速度与流式上屏，高首字延迟接口会自动合并为大流式批': {
        'en': 'Short items per chunk; default 6 balances speed and streaming, while high-TTFT APIs auto-coalesce into larger streaming batches'
    },

    # ===== 自动 / 按键翻译切换与自定义快捷键 =====
    '请按下按键...': {'en': 'Press a key...'},
    '未设置': {'en': 'Unset'},
    '调整原位覆盖层外观、边距与位置容差': {
        'en': 'Customize overlay appearance, padding, and reuse tolerance'
    },
    '调整原位覆盖层外观、字号与界面动效': {
        'en': 'Customize overlay appearance, font scale, and animations'
    },
    '自定义全局快捷键与自动/按键翻译触发方式，游戏前台直接生效': {
        'en': 'Customize global hotkeys and Auto/Hotkey trigger mode (works in-game)'
    },
    '按键翻译（单页）': {'en': 'Hotkey Page Translate'},
    '按一次仅翻译当前画面，再按一次关闭本页译文': {
        'en': 'Press once to translate current screen only; press again to close overlay'
    },
    '切换自动 / 按键模式': {'en': 'Toggle Auto / Hotkey Mode'},
    '在自动持续翻译与按键单页翻译之间快速切换': {
        'en': 'Quickly switch between Auto continuous mode and Hotkey single-page mode'
    },
    '开始 / 停止翻译': {'en': 'Start / Stop Translation'},
    '开启或停止翻译后台监听与覆盖层': {
        'en': 'Start or stop background translation monitoring and overlay'
    },
    '显示 / 隐藏覆盖层': {'en': 'Show / Hide Overlay'},
    '临时隐藏或恢复当前译文覆盖层（不中断后台状态）': {
        'en': 'Temporarily hide or restore overlay without stopping background state'
    },
    '强制刷新当前画面': {'en': 'Force Refresh Screen'},
    '立即忽略缓存帧差并重新识别翻译当前屏幕': {
        'en': 'Ignore frame diff cache and re-translate the current screen immediately'
    },
    '翻译触发方式': {'en': 'Translation Trigger Mode'},
    '自动翻译': {'en': 'Auto'},
    '按键翻译': {'en': 'Hotkey'},
    '自动翻译：开启后持续检测画面变化并自动更新译文。按键翻译：仅在按下「按键翻译（单页）」快捷键时翻译当前页面，再按一次立即关闭本页译文。': {
        'en': 'Auto: continuously detects screen changes and updates translations. Hotkey: stays idle until you press the single-page hotkey, then press again to close.'
    },
    '全局快捷键': {'en': 'Global Hotkeys'},
    '恢复默认快捷键': {'en': 'Reset Defaults'},
    '点击右侧按键框后按下目标键（支持单键或 Ctrl / Alt / Shift 组合键，Esc 取消），游戏前台无边框窗口化下直接生效；建议避开游戏常用移动或技能键。': {
        'en': 'Click a key box and press a key or Ctrl/Alt/Shift combo (Esc to cancel). Active in borderless games; avoid game movement or skill keys.'
    },
    '清除': {'en': 'Clear'},
    '与「{name}」快捷键冲突，请换一个按键': {
        'en': 'Conflicts with "{name}". Please choose another key.'
    },
    '注册失败：可能已被其他程序占用': {
        'en': 'Registration failed: key may already be used by another app'
    },
    '与其他快捷键冲突': {'en': 'Conflicts with another shortcut'},
    '无效按键组合': {'en': 'Invalid key combination'},
    '触发方式说明': {'en': 'Trigger Mode Guide'},
    '开启后持续检测画面变化并自动更新译文（按 {switch_key} 可随时切至按键模式）。': {
        'en': 'Continuously detects screen changes and updates translations (press {switch_key} to switch to Hotkey mode).'
    },
    '平时保持静默不自动扫描；按 {key} 仅翻译当前页面，再按一次关闭本页译文（按 {switch_key} 切回自动）。': {
        'en': 'Stays idle with no auto scan; press {key} to translate this page once, press again to close (press {switch_key} for Auto).'
    },
    '{manual} 单页 · {switch} 切模式': {'en': '{manual} Page · {switch} Mode'},
    '{toggle} 开关 · {overlay} 隐身 · {manual} 单页': {
        'en': '{toggle} Toggle · {overlay} Hide · {manual} Page'
    },
    '开始/停止：{toggle}\n显示/隐藏覆盖层：{overlay}\n强制刷新：{refresh}\n按键翻译（单页）：{manual}\n切换自动/按键：{switch}': {
        'en': 'Start/Stop: {toggle}\nShow/Hide Overlay: {overlay}\nForce Refresh: {refresh}\nSingle-Page Hotkey: {manual}\nSwitch Auto/Hotkey: {switch}'
    },
    '按键待命中 · 按 {key} 翻译本页': {'en': 'Hotkey standby · Press {key} to translate'},
    'Foxo · 按键翻译模式': {'en': 'Foxo · Hotkey Mode'},
    '已切至按键翻译：按 {key} 翻译当前页，再按一次关闭': {
        'en': 'Switched to Hotkey mode: press {key} to translate current page, press again to close'
    },
    'Foxo · 自动翻译模式': {'en': 'Foxo · Auto Mode'},
    '已切至自动翻译模式': {'en': 'Switched to Auto mode'},
    '单页翻译': {'en': 'Single Page'},
    '关闭本页译文': {'en': 'Close Page Translation'},
    '按键翻译本页': {'en': 'Translate Current Page'},
    '请先选择要翻译的游戏窗口': {'en': 'Please select a target game window first'},
    '请先框选要翻译的区域': {'en': 'Please select a translation region first'},
    '已关闭本页译文': {'en': 'Closed current page translation'},
    '按键翻译本页中...': {'en': 'Translating current page...'},
    '已进入按键翻译待命，按 {key} 翻译当前页，再按一次关闭': {
        'en': 'Hotkey standby active. Press {key} to translate this page, press again to close'
    },
    '本页已翻译 · 再按 {key} 关闭': {'en': 'Page translated · Press {key} again to close'},
    '自定义全局快捷键；开启自动翻译时按键翻译失效，关闭后按键翻译激活': {
        'en': 'Customize global hotkeys. Hotkey translation is disabled while Auto Translation is running, and active when stopped.'
    },
    '开始 / 停止自动翻译': {'en': 'Start / Stop Auto Translation'},
    '开启或关闭自动持续翻译；自动翻译运行期间按键翻译失效': {
        'en': 'Start or stop continuous auto translation; hotkey translation is disabled while running'
    },
    '关闭自动翻译时激活：按一次仅翻译当前页，再按一次关闭本页译文': {
        'en': 'Active when Auto Translation is stopped: press once to translate current page, press again to close'
    },
    '点击「开始翻译」或按开始快捷键时进入自动持续翻译，此时按键翻译失效；关闭自动翻译后按键翻译自动激活，按一次仅翻译当前页，再按一次关闭。': {
        'en': 'Starting translation runs continuous Auto mode (hotkey translation disabled). Stopping Auto mode activates Hotkey mode: press once to translate the current page, press again to close.'
    },
    '{toggle} 自动 · {refresh} 刷新 · {manual} 单页': {
        'en': '{toggle} Auto · {refresh} Refresh · {manual} Page'
    },
    '{toggle} 自动 · {overlay} 隐身 · {manual} 单页': {
        'en': '{toggle} Auto · {overlay} Hide · {manual} Page'
    },
    '开始/停止自动翻译：{toggle}\n按键翻译（关闭自动时激活）：{manual}\n显示/隐藏覆盖层：{overlay}\n强制刷新：{refresh}': {
        'en': 'Start/Stop Auto: {toggle}\nHotkey Page (when Auto stopped): {manual}\nShow/Hide Overlay: {overlay}\nForce Refresh: {refresh}'
    },
    '主页': {
        'en': 'Home'
    },
    '日语游戏实时原地翻译': {
        'en': 'Real-Time In-Place Japanese Game Translator'
    },
    '日语 JA': {
        'en': 'Japanese  JA'
    },
    '简体中文 ZH': {
        'en': 'Chinese  ZH'
    },
    '词库管理': {
        'en': 'Glossary'
    },
    '支持全屏 / 窗口 / 选区': {
        'en': 'Fullscreen / Window / Region'
    },
    '自动全屏捕获当前主屏幕，适合全屏或无边框游戏': {
        'en': 'Captures the primary display automatically for fullscreen or borderless games'
    },
    '未绑定目标窗口，请点击右侧按钮选择': {
        'en': 'No target window bound. Click the button on the right to select.'
    },
    '已绑定目标窗口': {
        'en': 'Target window bound'
    },
    '已绑定：{title}': {
        'en': 'Bound: {title}'
    },
    '收起译文': {
        'en': 'Clear Page'
    },
    '翻译模式': {
        'en': 'Translation Mode'
    },
    '优先命中本地词库与缓存；未命中条目自动调用已配置的在线翻译源。': {
        'en': 'Prioritizes local glossaries and cache; falls back to the configured online provider for misses.'
    },
    '完全离线且零费用：仅匹配游戏词库包、通用术语与本地缓存，未命中条目保持原文。': {
        'en': 'Fully offline and zero-cost: matches glossaries and local cache only, leaving misses untouched.'
    },
    '自定义': {
        'en': 'Customize'
    },
    '单页翻译 / 收起译文': {
        'en': 'Single Page Translate / Clear'
    },
    '基础优化': {
        'en': 'General Optimization'
    },
    '加速与词库': {
        'en': 'Acceleration & Glossary'
    },
    '软件信息': {
        'en': 'About Software'
    },
    '自动推荐：优先 DirectML GPU 日文模型，未就绪时自动回退 WinRT': {
        'en': 'Auto Recommended: prefers DirectML GPU Japanese model and falls back to WinRT if unavailable'
    },
    '低延迟桌面采集；若特定全屏游戏黑屏可切换 mss 兼容': {
        'en': 'Low-latency desktop capture; switch to mss if a fullscreen game turns black'
    },
    '通用兼容截屏方式，支持窗口与多屏兼容': {
        'en': 'Universal compatible capture supporting windows and multi-monitor setups'
    },
    '无（仅通用日语词典）': {
        'en': 'None (General Japanese Dictionary Only)'
    },
    '最小化': {
        'en': 'Minimize'
    },
    '最小化到托盘': {
        'en': 'Minimize to Tray'
    },
    '关闭窗口到托盘': {
        'en': 'Close Window to Tray'
    },
    '开始翻译': {
        'en': 'Start'
    },
    '停止翻译': {
        'en': 'Stop'
    },
    'Foxo 翻译失败': {
        'en': 'Foxo Translation Error'
    },
    '专有名词（角色名、奇波名、技能类别、UI 按钮）：精确命中时 0ms 直出，同时自动注入 AI 提示词前缀。': {
        'en': 'Proper nouns (characters, creatures, skills, UI buttons): 0ms exact match and injected into AI prompt prefix.'
    },
    '中文名称': {
        'en': 'Chinese Name'
    },
    '中文直替': {
        'en': 'Chinese Replacement'
    },
    '中文译名，如 星鸣技 / 阿比 / 奇波': {
        'en': 'Chinese name, e.g. Star Skill / Abby / Kibo'
    },
    '原文描述': {
        'en': 'Original Description'
    },
    '原文术语，如 星響スキル / アビィ / キボ': {
        'en': 'Original term, e.g. 星響スキル / アビィ'
    },
    '备注名称（可选，如：阿比-星鸣技）': {
        'en': 'Label (optional, e.g. Abby - Star Skill)'
    },
    '添加技能 / 装备直替词条（需选中具体游戏词库包）': {
        'en': 'Add Skill / Equipment Entry (select a game pack first)'
    },
    '添加新术语': {
        'en': 'Add New Term'
    },
    '游戏词库包': {
        'en': 'Game Packs'
    },
    '粘贴官方/Wiki 中文描述，如：对前方敌人造成攻击力120%的火属性伤害。': {
        'en': 'Paste official/Wiki Chinese text, e.g. Deals 120% ATK Fire DMG to enemies ahead.'
    },
    '粘贴日文描述，如：前方の敵に攻撃力の120%の炎属性ダメージを与える。': {
        'en': 'Paste Japanese description, e.g. 前方の敵に攻撃力の120%の炎属性ダメージを与える。'
    },
    '请先在顶部下拉框选择一个游戏词库包（如 蓝色星原：旅谣）': {
        'en': 'Please select a game pack from the top dropdown first'
    },
    '请填写原文描述与中文直替内容': {
        'en': 'Please fill in both the original and Chinese replacement fields'
    },
    '通用词典：{n} 条术语': {
        'en': 'General Dict: {n} terms'
    },
    '长文本直替（技能描述、装备/灵子特效、道具说明）：直接粘贴日文原文与 Wiki 中文即可。系统会自动提取数值模板（如 120% → {0}%），技能升级后仍可 0ms 精准替换并保留实时数值！': {
        'en': 'Long-text replacement (skills, equipment, item descriptions): paste Japanese and Wiki Chinese text. Numeric placeholders (e.g. 120% -> {0}%) are extracted automatically for 0ms match across upgrades.'
    },
    '管理员重启': {'en': 'Admin Restart'},
    '以管理员身份重启': {'en': 'Restart as Administrator'},
    '若游戏以管理员权限运行，请点击此处以管理员身份重启 Foxo，否则游戏前台快捷键会被系统拦截': {
        'en': 'If the game runs as Administrator, restart Foxo as Administrator or Windows will block global hotkeys while the game is focused'
    },
    '需要管理员权限': {'en': 'Administrator Privileges Required'},
    '检测到「{title}」正以管理员权限运行。\n\nWindows 系统会拦截普通权限程序在高权限游戏前台时的全局快捷键（如单页翻译）。是否立即以管理员身份重启 Foxo？': {
        'en': '"{title}" is running as Administrator.\n\nWindows blocks global hotkeys (such as single-page translation) from non-elevated apps while an elevated game is focused. Restart Foxo as Administrator now?'
    },
    '已取消管理员重启': {'en': 'Administrator restart canceled'},
    '选择当前游戏': {'en': 'Select Active Game'},
    '创建专属游戏': {'en': 'Create Custom Game'},
    '创建专属游戏词库': {'en': 'Create Custom Game Pack'},
    '创建专属游戏词库包': {'en': 'Create Custom Game Pack'},
    '词库包': {'en': 'Game Packs'},
    '未选择游戏': {'en': 'No Game Selected'},
    '无（仅通用词典）': {'en': 'None (General Dict Only)'},
    '不启用游戏专属词库包': {'en': 'Disable game-specific pack'},
    '不加载任何游戏专属词库包，仅使用通用术语词典': {'en': 'Do not load any game pack; use general terminology only'},
    '{nt} 术语 / {ne} 直替': {'en': '{nt} terms / {ne} entries'},
    'ID: {pid} · {nt} 术语 / {ne} 直替': {'en': 'ID: {pid} · {nt} terms / {ne} entries'},
    '当前游戏：{name}（{nt} 术语 / {ne} 直替）': {'en': 'Active Game: {name} ({nt} terms / {ne} entries)'},
    '当前未启用游戏专属词库包，点击选择或创建专属游戏': {'en': 'No game pack enabled. Click to select or create a custom game pack.'},
    '配置 AI 兼容接口与快捷预设': {'en': 'Configure AI-compatible APIs and quick presets'},
    '支持阿里云百炼 / DeepSeek / 豆包 / OpenAI / OpenRouter / OpenCode / Gemini / Grok / 本地 Ollama，结合词库精准翻译日语游戏。': {
        'en': 'Supports Alibaba Bailian / DeepSeek / Doubao / OpenAI / OpenRouter / OpenCode / Gemini / Grok / Local Ollama with game glossary support.'
    },
    '切换游戏专属词库包，使用百炼 / DeepSeek 联网自动制作，或复制 Skill 提示词交由 AI 编程工具制作': {
        'en': 'Switch game packs, build packs via Alibaba Bailian / DeepSeek web search, or copy a Skill prompt for AI coding tools'
    },
    '即将进入「设置 -> 词库包」页面创建专属游戏词库包。\n\n在页面内可使用阿里云百炼（Qwen）或 DeepSeek 联网自动制作（会消耗一定量 Token 与联网搜索费用），也可复制提示词交由 AI 编程工具调用内置 Skill 制作。': {
        'en': 'You are about to open Settings -> Game Packs to create a custom game pack.\n\nYou can build one automatically with Alibaba Bailian (Qwen) or DeepSeek web search (consumes API tokens and search fees), or copy a prompt for an AI coding tool to run the built-in Skill.'
    },
    '软件内 AI 制作（百炼 / DeepSeek）': {'en': 'In-App AI Builder (Qwen / DeepSeek)'},
    'AI 编程工具制作（Skill）': {'en': 'AI Coding Tool (Skill)'},
    '游戏名称': {'en': 'Game Name'},
    '输入要翻译的游戏名称，例如：赛马娘 / ウマ娘 / Fate/Grand Order': {
        'en': 'Enter the game name, e.g. Umamusume / Fate/Grand Order'
    },
    '参考资料': {'en': 'Reference'},
    '可选：粘贴 Wiki 链接、角色表或术语片段，减少新游幻觉并提高译名准确度': {
        'en': 'Optional: paste Wiki URLs, character lists, or glossary snippets to improve accuracy'
    },
    '阿里云百炼 (Qwen)': {'en': 'Alibaba Bailian (Qwen)'},
    '当前翻译源不是 AI 接口。软件内制作专属词库仅支持阿里云百炼（Qwen）与 DeepSeek，请先切换并配置翻译源，或改用「AI 编程工具制作」。': {
        'en': 'Current provider is not an AI API. In-app pack building supports Alibaba Bailian (Qwen) and DeepSeek only. Configure one in Providers or switch to AI Coding Tool.'
    },
    '软件内制作专属词库仅支持阿里云百炼（Qwen）与 DeepSeek 官方接口；当前接口地址不受支持，可前往「翻译源」切换或改用「AI 编程工具制作」。': {
        'en': 'In-app pack building supports official Alibaba Bailian (Qwen) and DeepSeek endpoints only. Switch provider or use AI Coding Tool.'
    },
    '尚未填写 {provider} 的 API Key，请先在「翻译源」页面填写后再制作，或改用「AI 编程工具制作」。': {
        'en': 'API Key for {provider} is empty. Enter it in Providers first, or use AI Coding Tool.'
    },
    '当前翻译模型 {orig} 为专用翻译模型，制作词库将临时借用同账号的 {eff}（不改动日常翻译配置）。': {
        'en': 'Your translation model {orig} is MT-only. Pack building will temporarily use {eff} on the same key without changing your daily translation settings.'
    },
    '当前可用接口：{provider} / {model}。制作专属游戏词库会调用您的 API，消耗一定量 Token 与联网搜索费用。': {
        'en': 'Active API: {provider} / {model}. Building a custom pack calls your API and consumes tokens and web search fees.'
    },
    '前往配置翻译源': {'en': 'Configure Provider'},
    '改用 AI 编程工具制作': {'en': 'Use AI Coding Tool'},
    '制作规模': {'en': 'Build Size'},
    '轻量核心包（约 3k-8k Token）': {'en': 'Core Pack (~3k-8k Tokens)'},
    '标准完整包（约 12k-25k Token）': {'en': 'Standard Pack (~12k-25k Tokens)'},
    '启用官方联网搜索（推荐）': {'en': 'Enable Official Web Search (Recommended)'},
    '调用百炼 / DeepSeek 服务端联网搜索检索官方与 Wiki 译名，会额外产生联网搜索费与输入 Token': {
        'en': 'Uses Bailian / DeepSeek server-side web search to verify official/Wiki names (incurs extra search fees and input tokens)'
    },
    '开始制作词库包': {'en': 'Start Building Pack'},
    '停止制作': {'en': 'Stop'},
    '等待开始...': {'en': 'Ready...'},
    '1. 在上方输入游戏名称后点击「复制制作提示词」；\n2. 粘贴给 AI 编程工具（如 Claude Code、Codex、Cursor、Trae、OpenCode 等），工具会自动读取软件内置 Skill 制作词库并直接写入词库目录；\n3. 制作完成后回到这里点击「检测词库包」，即可校验并加入可选游戏。': {
        'en': '1. Enter the game name above and click "Copy Builder Prompt".\n2. Paste it into an AI coding tool (Claude Code, Codex, Cursor, Trae, OpenCode, etc.). It will read Foxo\'s built-in Skill and save the pack directly into data/packs/.\n3. Return here and click "Detect Packs" to validate and add the game to the selector.'
    },
    '复制制作提示词': {'en': 'Copy Builder Prompt'},
    '检测词库包': {'en': 'Detect Packs'},
    '导入 JSON 文件': {'en': 'Import JSON File'},
    '打开词库目录': {'en': 'Open Packs Folder'},
    '已有词库包': {'en': 'Installed Game Packs'},
    '刷新': {'en': 'Refresh'},
    '当前启用': {'en': 'Active'},
    '启用': {'en': 'Activate'},
    '编辑': {'en': 'Edit'},
    '删除': {'en': 'Delete'},
    '请输入游戏名称': {'en': 'Enter Game Name'},
    '目标游戏': {'en': 'Target Game'},
    '请先输入要翻译的游戏名称。': {'en': 'Please enter the target game name first.'},
    '请先在上方输入要翻译的游戏名称。': {'en': 'Please enter the target game name above first.'},
    '已复制 Skill 制作提示词到剪贴板。粘贴给 AI 编程工具生成 {fname} 后，点击「检测词库包」即可启用。': {
        'en': 'Copied Skill builder prompt to clipboard. Paste it into your AI coding tool to generate {fname}, then click "Detect Packs".'
    },
    '已检测到新词库包并加入可选游戏：{names}': {'en': 'New game packs detected and added: {names}'},
    '检测到新词库包': {'en': 'New Game Pack Detected'},
    '已检测到新的游戏词库包「{name}」（{nt} 术语 / {ne} 直替）并加入顶栏可选游戏。\n\n是否立即切换为当前游戏？': {
        'en': 'Detected new game pack "{name}" ({nt} terms / {ne} entries) and added it to the game selector.\n\nSwitch to it now?'
    },
    '检测到格式有误的词库文件，请检查 JSON 语法。': {'en': 'Invalid pack JSON detected. Please check JSON syntax.'},
    '词库文件校验失败': {'en': 'Pack Validation Failed'},
    '以下文件无法作为 Foxo 词库包加载：\n{errs}': {'en': 'The following files could not be loaded as Foxo game packs:\n{errs}'},
    '未发现新增词库包（当前共 {n} 个有效词库包）。请确认 AI 编程工具已保存至 data/packs/ 目录。': {
        'en': 'No new game packs found ({n} valid packs installed). Make sure your AI coding tool saved the file to data/packs/.'
    },
    '导入失败': {'en': 'Import Failed'},
    '导入成功': {'en': 'Import Succeeded'},
    '已导入词库包「{name}」（{nt} 术语 / {ne} 直替），已加入可选游戏。': {
        'en': 'Imported game pack "{name}" ({nt} terms / {ne} entries) and added it to the selector.'
    },
    '已保存专属游戏词库包「{name}」（{nt} 术语 / {ne} 直替）。\n\n是否立即切换为当前游戏？': {
        'en': 'Saved custom game pack "{name}" ({nt} terms / {ne} entries).\n\nSwitch to it now?'
    },
    '选择游戏词库包 JSON 文件': {'en': 'Select Game Pack JSON File'},
    'JSON 词库包 (*.json)': {'en': 'JSON Game Pack (*.json)'},
    '当前接口不支持': {'en': 'Unsupported Provider'},
    '开启（将额外产生官方联网搜索调用费与网页输入 Token）': {'en': 'Enabled (incurs extra official web search fees and web input tokens)'},
    '关闭（仅使用模型已有知识）': {'en': 'Disabled (uses model memory only)'},
    '即将使用您的 API 制作《{game}》专属词库包，此操作会消耗一定量 Token：\n\n接口与模型：{provider} / {model}\n制作规模：{tier}\n联网搜索：{search}\n\n确认开始制作吗？': {
        'en': 'About to build a custom game pack for "{game}" using your API. This will consume API tokens:\n\nProvider / Model: {provider} / {model}\nBuild Size: {tier}\nWeb Search: {search}\n\nStart building now?'
    },
    '确认消耗 Token 制作词库包': {'en': 'Confirm Token Usage'},
    '正在准备制作《{game}》词库包...': {'en': 'Preparing to build pack for "{game}"...'},
    '正在停止制作，请稍候...': {'en': 'Stopping pack build, please wait...'},
    '{tt} Tokens / {req} 次': {'en': '{tt} Tokens / {req} reqs'},
    '已停止词库包制作。': {'en': 'Pack building stopped.'},
    '保留已生成的词条': {'en': 'Keep Partial Results'},
    '制作已中止，但已完成部分词条（{nt} 术语 / {ne} 直替，已消耗约 {tt} Tokens）。\n\n是否保存这些已生成的词条以免浪费额度？': {
        'en': 'Build stopped with partial results ({nt} terms / {ne} entries, ~{tt} tokens spent).\n\nSave these generated entries now?'
    },
    '制作完成：{name}（{nt} 术语 / {ne} 直替）': {'en': 'Build complete: {name} ({nt} terms / {ne} entries)'},
    '提示：模型对该游戏熟悉度较低，建议打开词库编辑器抽查译名准确度。': {
        'en': 'Note: Model familiarity with this game is low. Consider reviewing entries in the Dictionary Editor.'
    },
    '专属游戏词库包制作完成': {'en': 'Custom Game Pack Ready'},
    '已生成并保存「{name}」词库包：\n- 核心术语：{nt} 条\n- 本地直替：{ne} 条\n- 累计消耗：约 {tt} Tokens（{req} 次请求）{fam}\n\n是否立即切换为当前游戏？': {
        'en': 'Generated and saved "{name}" pack:\n- Core terms: {nt}\n- Direct entries: {ne}\n- Usage: ~{tt} tokens ({req} requests){fam}\n\nSwitch to this game now?'
    },
    '制作失败：{err}': {'en': 'Build failed: {err}'},
    '制作失败': {'en': 'Build Failed'},
    '删除自定义词库包': {'en': 'Delete Custom Pack'},
    '确定删除专属游戏词库包「{name}」吗？删除后将无法恢复。': {
        'en': 'Delete custom game pack "{name}"? This cannot be undone.'
    },
    '正在识别游戏信息与检索官方译名来源...': {'en': 'Identifying game info and locating official/Wiki sources...'},
    '正在生成核心专有名词术语表（角色 / 世界观 / 系统机制）...': {'en': 'Generating core terminology (characters / lore / systems)...'},
    '正在生成高频界面 UI 与基础属性直替词条...': {'en': 'Generating high-frequency UI and stat direct-replacement entries...'},
    '正在补充常见技能 / 装备 / 道具直替模板...': {'en': 'Generating common skill / equipment / item templates...'},
    '{name} 专属游戏词库包': {'en': 'Custom game pack for {name}'},
    '模型返回内容无法解析为有效 JSON，请稍后重试或切换模型。': {
        'en': 'Model response could not be parsed as valid JSON. Please retry or switch models.'
    },
    'API 请求失败': {'en': 'API request failed'},
    '无法解析 JSON 内容：{err}': {'en': 'Failed to parse JSON: {err}'},
    '词库包根节点必须是 JSON 对象（包含 meta / terms / entries）。': {
        'en': 'Pack JSON root must be an object containing meta / terms / entries.'
    },
    '跳过过长术语：{k}': {'en': 'Skipped overly long term: {k}'},
    '跳过占位符不匹配词条：{s}': {'en': 'Skipped entry with mismatched placeholders: {s}'},
    '词库包中未包含有效的 terms 或 entries 词条。': {
        'en': 'Pack contains no valid terms or entries.'
    },
    '通用词典': {'en': 'General Dict'},
    '清除当前游戏': {'en': 'Clear Current Game'},
    '当前游戏：{game}（{cur} 条） · 总缓存：{size}（{entries} 条）': {
        'en': 'Active Game: {game} ({cur} entries) · Total: {size} ({entries} entries)'
    },
    '当前游戏暂无可清除的缓存': {'en': 'No cached entries for the current game'},
    '确认清除当前游戏缓存？': {'en': 'Clear Current Game Cache?'},
    '确定仅清除「{game}」的 {entries} 条翻译缓存吗？\n\n其他游戏的翻译缓存将完好保留；该游戏已缓存的文本后续需要重新翻译。': {
        'en': 'Clear {entries} cached entries for "{game}" only?\n\nCaches for other games will remain intact; cached text for this game will be re-translated next time.'
    },
    '当前游戏缓存已清除': {'en': 'Current Game Cache Cleared'},
    '已清除「{game}」的 {entries} 条翻译缓存（其他游戏缓存不受影响）。': {
        'en': 'Cleared {entries} cached entries for "{game}" (other games were not affected).'
    },
    '系统': {'en': 'System'},
    '剧情': {'en': 'Story'},
    '场景': {'en': 'Location'},
    '角色': {'en': 'Character'},
    '短句': {'en': 'Phrase'},
    '其他': {'en': 'Other'},
    '正在生成核心专有名词术语表...': {'en': 'Generating core terminology...'},
    '正在补充路线 / 章节 / 场景与固定系统文案...': {'en': 'Generating routes / chapters / locations and fixed system text...'},
    '正在补充兵种 / 建筑 / 科技与面板模板...': {'en': 'Generating units / buildings / tech and panel templates...'},
    '正在补充模式 / 判定 / 玩法专有固定文案...': {'en': 'Generating mode / judgment / gameplay-specific fixed text...'},
    '更新词库': {'en': 'Update Pack'},
    '未指定有效的游戏词库包。': {'en': 'No valid game pack specified.'},
    '找不到词库包文件：{fname}': {'en': 'Game pack file not found: {fname}'},
    '词库包文件格式无效：{fname}': {'en': 'Invalid game pack file format: {fname}'},
    '正在联网检索《{name}》近期更新内容与新增词条来源...': {
        'en': 'Searching recent updates and new terminology sources for "{name}"...'
    },
    '正在补充尚未收录的新版本核心专有名词...': {
        'en': 'Adding missing core proper nouns from recent updates...'
    },
    '正在补充新版本界面 / 玩法新增直替词条...': {
        'en': 'Adding new UI and gameplay direct-replacement entries...'
    },
    '词库包正在制作或更新中，请等待当前任务完成或点击停止。': {
        'en': 'A pack build or update task is already running. Please wait or click Stop first.'
    },
    '确认消耗 Token 增量更新词库包': {'en': 'Confirm Token Usage for Pack Update'},
    '即将使用您的 API 联网增量更新《{game}》词库包（上次更新：{updated}），此操作会消耗一定量 Token：\n\n接口与模型：{provider} / {model}\n联网搜索：{search}\n\n说明：仅增量补充新版本未收录词条，不会覆盖您已有的词条。\n确认开始更新吗？': {
        'en': 'About to incrementally update the "{game}" pack (last updated: {updated}) using your API. This will consume API tokens:\n\nProvider / Model: {provider} / {model}\nWeb Search: {search}\n\nNote: Only missing entries from newer updates will be added; existing entries will not be overwritten.\nStart updating now?'
    },
    '正在增量更新《{game}》词库包...': {'en': 'Updating game pack "{game}"...'},
    '已复制《{name}》的 Skill 增量更新提示词到剪贴板。粘贴给 AI 编程工具原地更新后，点击「检测词库包」刷新词库。': {
        'en': 'Copied Skill incremental update prompt for "{name}" to clipboard. After your AI coding tool updates the file in place, click "Detect Packs" to reload.'
    },
    '词库已是最新': {'en': 'Pack Already Up to Date'},
    '词库已是最新：{name}（未检出新增词条）': {'en': 'Up to date: {name} (no new entries found)'},
    '已完成《{name}》联网检查，未发现需要补充的新增词条。\n\n- 当前总计：{nt} 术语 / {ne} 直替\n- 本次消耗：约 {tt} Tokens（{req} 次请求）': {
        'en': 'Checked "{name}" online and found no new entries to add.\n\n- Current total: {nt} terms / {ne} entries\n- Usage: ~{tt} tokens ({req} requests)'
    },
    '词库更新完成：{name}（新增 {at} 术语 / {ae} 直替）': {
        'en': 'Updated: {name} (+{at} terms / +{ae} entries)'
    },
    '专属游戏词库包更新完成': {'en': 'Game Pack Updated'},
    '已增量更新「{name}」（v{ver}），原有词条已完整保留：\n- 本次新增：{at} 条术语 / {ae} 条直替\n- 更新后总计：{nt} 条术语 / {ne} 条直替\n- 累计消耗：约 {tt} Tokens（{req} 次请求）': {
        'en': 'Incrementally updated "{name}" (v{ver}) with all existing entries preserved:\n- Newly added: +{at} terms / +{ae} entries\n- New total: {nt} terms / {ne} entries\n- Usage: ~{tt} tokens ({req} requests)'
    },
    '请先选择目标窗口': {'en': 'Select Target Window'},
    '请先框选翻译区域': {'en': 'Select Translation Region'},
    '翻译已开始': {'en': 'Translation Started'},
    '主窗口已隐藏，点击此弹窗或托盘图标可恢复': {
        'en': 'Main window hidden. Click here or the tray icon to restore.'
    },
    '点击此弹窗或托盘图标可恢复主窗口': {
        'en': 'Click here or the tray icon to restore the window.'
    },
    '点击打开设置「关于」页，查看更新公告并一键自动更新': {
        'en': 'Click to open Settings -> About for release notes and one-click update.'
    },
    '关闭通知': {'en': 'Dismiss notification'},
    # ===== 剪贴板翻译 =====
    '剪贴板翻译（中 -> 日）': {'en': 'Clipboard Translate (ZH -> JA)'},
    '将剪贴板中的中文口语翻译为日语并写回，支持当前游戏词库；按 Ctrl+V 直接粘贴': {
        'en': 'Translate copied Chinese chat to natural Japanese using the active game pack and write back to clipboard for Ctrl+V'
    },
    '剪贴板翻译': {'en': 'Clipboard Translation'},
    '剪贴板语气': {'en': 'Clipboard Tone'},
    '礼貌': {'en': 'Polite'},
    '口语': {'en': 'Casual'},
    '礼貌适合野队与陌生玩家，口语适合熟人与公会聊天；不写入屏幕缓存，发出的日语在本次运行内自动直替回原中文；使用百炼 qwen-mt 时自动借用 qwen-flash。': {
        'en': 'Polite suits random teammates; Casual suits friends and guild chat. Not saved to screen cache; sent Japanese echoes back to your original Chinese during this session. Auto-borrows qwen-flash when using DashScope qwen-mt.'
    },
    '开始/停止自动翻译：{toggle}\n按键翻译（关闭自动时激活）：{manual}\n强制刷新：{refresh}\n剪贴板翻译：{clipboard}': {
        'en': 'Start/Stop Auto Translate: {toggle}\nSingle-Page Translate (when auto is off): {manual}\nForce Refresh: {refresh}\nClipboard Translate: {clipboard}'
    },
    '开始/停止自动翻译：{toggle}\n按键翻译（关闭自动时激活）：{manual}\n显示/隐藏覆盖层：{overlay}\n强制刷新：{refresh}\n剪贴板翻译：{clipboard}': {
        'en': 'Start/Stop Auto Translate: {toggle}\nSingle-Page Translate (when auto is off): {manual}\nShow/Hide Overlay: {overlay}\nForce Refresh: {refresh}\nClipboard Translate: {clipboard}'
    },
    '翻译剪贴板': {'en': 'Translate Clipboard'},
    '正在翻译剪贴板...': {'en': 'Translating clipboard...'},
    '剪贴板内容已变更，已取消覆盖': {'en': 'Clipboard changed; overwrite cancelled'},
    '剪贴板已翻译，可按 Ctrl+V 粘贴': {'en': 'Clipboard translated; press Ctrl+V to paste'},
    '当前处于本地离线模式，无法使用剪贴板 AI 翻译': {
        'en': 'Local offline mode is active; AI clipboard translation is unavailable'
    },
    '剪贴板口语翻译需要 AI 翻译源，请先在设置中切换为 AI 接口': {
        'en': 'Clipboard translation requires an AI provider; please switch to AI in Settings'
    },
    '尚未配置 AI 模型，请先在设置中填写模型名称': {
        'en': 'No AI model configured; please set a model in Settings'
    },
    '尚未填写 AI API Key，请先在设置中配置': {
        'en': 'Missing AI API Key; please configure it in Settings'
    },
    '剪贴板为空，请先复制要翻译的中文': {'en': 'Clipboard is empty; copy Chinese text first'},
    '剪贴板文本过长（上限 {limit} 字），已跳过': {
        'en': 'Clipboard text too long (limit {limit} chars); skipped'
    },
    '当前剪贴板已是刚翻译好的内容': {'en': 'Clipboard already contains the translated text'},
    '当前剪贴板内容已是日文，已跳过': {'en': 'Clipboard text is already Japanese; skipped'},
    '已取消剪贴板翻译': {'en': 'Clipboard translation cancelled'},
    '剪贴板翻译失败': {'en': 'Clipboard translation failed'},
    '网络请求失败：{err}': {'en': 'Network request failed: {err}'},
    '响应解析失败：{err}': {'en': 'Failed to parse response: {err}'},
    'AI 返回为空': {'en': 'AI returned an empty response'},

    # ===== 开发者页与允许录屏（演示模式） =====
    '录屏演示模式、调试信息与恢复出厂配置': {
        'en': 'Screen recording demo mode, debug info, and factory reset'
    },
    '录屏与演示': {'en': 'Recording & Demo'},
    '允许录屏（演示模式）': {'en': 'Allow Screen Recording (Demo Mode)'},
    '关闭覆盖层防截屏保护以便 OBS 等录屏软件采集，同时自动改用 Windows 窗口级独立抓取避免自捕获闪烁（建议游戏窗口化或无边框全屏）': {
        'en': 'Disables overlay capture protection so OBS can record translations, while switching to Windows Graphics Capture (WGC) per-window capture to prevent self-capture flicker (windowed or borderless fullscreen recommended)'
    },
    '开启允许录屏（演示模式）': {'en': 'Enable Allow Screen Recording (Demo Mode)'},
    '开启后将允许 OBS 等录屏或直播软件直接采集到 Foxo 的翻译覆盖层（保留原位底色融合与淡入动效）：\n\n• 原理：关闭覆盖层的系统防截屏保护（WDA_EXCLUDEFROMCAPTURE），并自动改用 Windows 窗口级独立抓取（WGC）仅捕获游戏窗口本体，避免自动翻译时出现自捕获闪烁。\n• 建议：游戏使用窗口化或无边框全屏，并在 Foxo 中选择「应用窗口」模式（无边框全屏也可使用「全屏翻译」），OBS 使用「显示器采集」即可录到译文。\n• 注意：日常游玩无需开启此项；关闭后将立即恢复默认防截屏保护。\n\n确定要开启「允许录屏（演示模式）」吗？': {
        'en': 'Enabling this allows OBS and other recording/streaming apps to capture Foxo translation overlays (preserving adaptive background blending and fade-in effects):\n\n• How it works: disables system capture exclusion (WDA_EXCLUDEFROMCAPTURE) on the overlay and automatically uses Windows Graphics Capture (WGC) to capture only the target game window, preventing self-capture flicker during auto-translation.\n• Recommended setup: run the game in windowed or borderless fullscreen mode, use App Window mode in Foxo (Fullscreen also works for borderless games), and record with Display Capture in OBS.\n• Note: not needed for normal gameplay; turning it off immediately restores default capture protection.\n\nEnable "Allow Screen Recording (Demo Mode)" now?'
    },
    '提示：当前环境未检测到 windows-capture 组件，开启后将无法使用 WGC 窗口级独立抓取，自动翻译可能出现自捕获闪烁。': {
        'en': 'Note: windows-capture is not installed in this environment. WGC per-window capture will be unavailable and auto-translation may flicker.'
    },
    '允许录屏（演示模式）: 已开启': {'en': 'Allow Screen Recording (Demo Mode): On'},
    '允许录屏（演示模式）: 未开启': {'en': 'Allow Screen Recording (Demo Mode): Off'},

    # ===== 开发者页运行日志与导出 =====
    '录屏演示模式、日志导出、调试信息与恢复出厂配置': {
        'en': 'Screen recording demo mode, log export, debug info, and factory reset'
    },
    '运行日志': {'en': 'Runtime Logs'},
    '日志文件数量上限': {'en': 'Max Log Files'},
    '{v} 个': {'en': '{v} files'},
    '超过上限时自动删除最早的日志文件（单文件上限 2 MB），避免长期运行占用过多空间': {
        'en': 'Automatically deletes the oldest log files when the limit is exceeded (2 MB max per file) to prevent excess disk usage'
    },
    '当前日志：{count} 个文件 / {size}': {'en': 'Current logs: {count} files / {size}'},
    '当前日志：不可用': {'en': 'Current logs: Unavailable'},
    '导出日志': {'en': 'Export Logs'},
    '打开目录': {'en': 'Open Folder'},
    '清空日志': {'en': 'Clear Logs'},
    '导出运行日志': {'en': 'Export Runtime Logs'},
    '日志导出成功': {'en': 'Logs Exported'},
    '已将 {count} 个日志文件与脱敏诊断信息导出至：\n{path}\n\n导出的日志已自动脱敏 API Key 与密钥，可直接上传反馈问题。\n是否立即打开所在文件夹？': {
        'en': 'Exported {count} log file(s) and sanitized diagnostics to:\n{path}\n\nAPI keys and secrets are automatically redacted for safe sharing.\nOpen the containing folder now?'
    },
    '日志导出失败': {'en': 'Log Export Failed'},
    '导出日志时出错：{err}': {'en': 'Failed to export logs: {err}'},
    '打开日志目录失败': {'en': 'Failed to Open Logs Folder'},
    '无法打开日志目录：{err}': {'en': 'Could not open logs folder: {err}'},
    '确认清空日志？': {'en': 'Clear All Logs?'},
    '将删除所有历史运行日志文件，仅保留当前会话的空白日志。是否继续？': {
        'en': 'This will delete all historical log files, keeping only a fresh log for the current session. Continue?'
    },

    # ===== 界面配色切换 =====
    '界面外观': {'en': 'Appearance'},
    '界面配色': {'en': 'Color Theme'},
    '在浅暖杏与经典暖瓷之间即时切换，便于对比外观': {
        'en': 'Switch instantly between Light Apricot and Classic Porcelain to compare styles'
    },
    '浅暖杏': {'en': 'Light Apricot'},
    '经典暖瓷': {'en': 'Classic Porcelain'},
}

# 初始化语言
init_language()
