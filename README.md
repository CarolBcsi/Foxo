<div align="center">

<img src=".github/assets/hero-zh.svg" alt="Foxo — 零注入、更安全的实时游戏 UI 原地覆盖翻译工具" width="100%">

<br/>

**简体中文** &nbsp;·&nbsp; [English](README_EN.md) &nbsp;&nbsp;|&nbsp;&nbsp; [界面预览](#界面预览) &nbsp;·&nbsp; [核心能力](#核心能力) &nbsp;·&nbsp; [使用方式](#使用方式) &nbsp;·&nbsp; [工作原理](#工作原理与安全边界) &nbsp;·&nbsp; [全局热键](#全局热键) &nbsp;·&nbsp; [AI 与词库包](#ai-翻译源与游戏词库包) &nbsp;·&nbsp; [开发与打包](#项目结构与开发打包)

<br/>

<img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011%20%C2%B7%20Android%2010%2B-FF9500?style=flat-square&labelColor=1D1D1F" alt="Windows 10 / 11 · Android 10+">
<img src="https://img.shields.io/badge/Python-3.9%2B-57534E?style=flat-square&labelColor=1D1D1F" alt="Python 3.9+">
<img src="https://img.shields.io/badge/UI-PySide6%20%C2%B7%2060fps%20Flat%20UI-FF9500?style=flat-square&labelColor=1D1D1F" alt="PySide6 60fps Flat UI">
<img src="https://img.shields.io/badge/OCR-DirectML%20FP16%20%2F%20WinRT-57534E?style=flat-square&labelColor=1D1D1F" alt="DirectML FP16 and WinRT OCR">
<img src="https://img.shields.io/badge/Version-v0.7.0-C46A00?style=flat-square&labelColor=1D1D1F" alt="Version v0.7.0">
<a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL--3.0-21833B?style=flat-square&labelColor=1D1D1F" alt="AGPL-3.0 License"></a>

</div>

> **零注入、免 Root、更安全的 Windows PC 与 Android 10+ 游戏实时原地覆盖翻译工具**
>
> 面向日服与外服游戏 UI 场景深度打造，双端共用同一代码库与统一游戏词库包：支持 **网络翻译 / 本地离线** 一键切换、多游戏专属词库包制作与 0ms 直替、PP-OCRv5 Mobile（DirectML FP16 / ONNX Runtime）与 `cp932` 日文过滤、点击穿透原位融合覆盖层，以及 PC 端 **F10 剪贴板中译日聊天**。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 界面预览

<div align="center">
  <img src=".github/assets/ui-showcase.png" alt="Foxo 主控窗口与设置面板预览" width="100%">
</div>

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 核心能力

<div align="center">
  <img src=".github/assets/features-zh.svg" alt="Foxo 核心能力概览" width="100%">
</div>

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 使用方式

- **直接下载最新版**：
  - Windows 安装程序：[**点击下载 Foxo-Setup.exe（Releases 最新版本）**](https://github.com/miaoyu2233/Foxo/releases/latest/download/Foxo-Setup.exe)
  - Android 安装包：[**点击下载 Foxo-android-arm64.apk（Releases 最新版本）**](https://github.com/miaoyu2233/Foxo/releases/latest/download/Foxo-android-arm64.apk)
  - 发布页：[**查看 Releases 全部版本**](https://github.com/miaoyu2233/Foxo/releases/latest)
- **新手图文教程**：[**Foxo 在线使用教程（GitHub Pages）**](https://miaoyu2233.github.io/Foxo/)

### Windows 安装程序（`Foxo-Setup.exe`）

- `Foxo-Setup.exe` 为暖瓷扁平 WPF 固实压缩安装程序（约 `118 MB`，基于 Windows 原生 `Cabinet.dll` LZMS 固实分块压缩与 SHA-256 校验），已随包内置 DirectML 显卡加速运行库与 PP-OCRv5 Mobile（FP16 / FP32）识别模型及词典，**无需配置 Python 或运行环境**；支持自选安装路径、桌面与开始菜单快捷方式、保留 `config.json` 与 `data/` 的暖瓷 `Uninstall.exe` 卸载程序，以及旧版 `v0.4.0` 单文件自动迁移（启动时会通过 Windows UAC 请求管理员权限，仅用于确保 `F6 / F8–F10` 全局热键在以管理员身份运行的游戏前台稳定响应）。
- 首次启动会自动将内置的 `data/**/*.json` 种子词典、游戏词库包与 `skills/**/*.md` 词库制作 Skill 释放到程序同级目录（绝不覆盖用户已有修改），`config.json`、`translate_cache.db` 与 `logs/` 均保存在安装目录内。
- 设置页 **关于** 分页支持 GitHub 官方源与国内镜像源自动回退检查更新，并支持一键后台静默覆盖升级。

### Android 客户端（Foxo-android-arm64.apk）

- **免 Root 原地覆盖翻译**：面向 **Android 10+（`API 29+`，`arm64-v8a`）**，**无需 Root**；基于系统 `MediaProjection` 前台服务抓屏，并通过外部全屏覆盖层（`FLAG_NOT_FOCUSABLE | FLAG_NOT_TOUCHABLE`）完全穿透触摸与焦点，玩家可正常点击游戏内任意按钮。
- **方形悬浮 `FO/XO` 图标手势**：支持自由拖拽并在静置后自动贴边半隐；**单击**执行单页翻译或收起当前译文，**长按**切换持续自动翻译，**双击**呼出快捷菜单。
- **三档自动翻译性能与三种捕获模式**：自动翻译提供 **低性能 / 标准 / 高性能** 三档（默认 **高性能**，与 PC 端 `150 ms` 全屏 / `100 ms` 选区 / `500 ms` 稳态轮询节奏对齐）；支持 **全屏 / 选区 / Android 14+ 单应用** 三种捕获模式。
- **双端共享核心引擎、在线词库与内置更新**：内置 PP-OCRv5 Mobile（`ONNX Runtime`）与 `cp932` 日文字符过滤；共享 PC 端三级游戏词库包引擎（内置 `azur_promilia` `v1.6.2`，支持 **在线词库商店** 一键下载与三方智能合并更新、**应用内 AI 制作 / 补全词库包** 以及 JSON / CSV / TSV 导入）、分游戏隔离的 SQLite WAL + L1 LRU 缓存、11 项 OpenAI 兼容 AI 预设与离线 **本地模式**；在 **设置 -> 悬浮通用** 内置 GitHub 官方源与国内镜像源自动回退检查更新及 APK 下载安装。

### 游戏内推荐配置流程

1. 启动 `Foxo` 后，可在顶栏 **当前游戏** 下拉菜单一键切换或新建专属游戏词库包，并直接在主页右上角切换为 **本地翻译**（离线模式）免配置翻译大部分界面、技能、装备与词库内容；如需翻译剧情对话等全部内容，切换回 **网络翻译**，在 **设置 -> 翻译源** 点选快捷预设（如 **百炼 Qwen-Flash** 或 **DeepSeek Flash**）并填入 API Key 即可（详见 [在线使用教程](https://miaoyu2233.github.io/Foxo/)）。
2. 在 **主页** 确认翻译方向（`日语 JA -> 简体中文 ZH`），选择 **应用窗口翻译**（自带搜索弹窗一键绑定窗口）、**全屏翻译** 或 **选取翻译**（可开启 **一句话模式** 合并整框字幕）。
3. 点击 **开始翻译** 或通过 `F6` / `F8` / `F9` / `F10` 控制（`F10` 可将复制好的中文聊天内容译为自然口语日语写回剪贴板，直接 `Ctrl+V` 粘贴）；关闭窗口时默认缩小至系统托盘继续运行并弹出暖瓷桌面通知，可通过托盘菜单完全退出。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 特性与调优详解

### 《蓝色星原：旅谣》开箱即用调优默认参数

软件已按 3D 动态背景与高密度描边日文 UI 预设好最优默认配置，无需在多档场景预设之间反复切换（专业模式下仍支持按需微调）：

| 模块 | 默认参数 | 说明 |
| :--- | :--- | :--- |
| **OCR 识别分辨率** | 全屏 `1280 px` / 字幕 `896 px` | 保留小字描边细节；RapidOCR `unclip_ratio=15/14` 配合边框收紧，贴合原字尺寸 |
| **显卡加速与 FP16 模型** | `DirectML GPU FP16` + `PP-OCRv5 Mobile` | 自动优先走半精度 GPU 6 桶定形推理、`cp932` 日文字符过滤与框级脏区跳过，未就绪时无缝回退 WinRT |
| **轮询与前景门控** | 全屏 `150 ms` / 字幕 `100 ms` / 稳定 `500 ms` | DXGI 静止帧免回退 + OpenCV SIMD 脏矩形，应用窗口失焦自动清屏暂停、切回恢复 |
| **AI 自适应流式并发** | `8` 最大并发 · 短词 `6` 条/片 | 长句快车道 + 静态系统提示词前缀共享 **Prompt Cache**，高首字延迟自动合并单批 |
| **专属词库包** | 默认启用 `azur_promilia`（`v1.6.2`，`86%` 阈值） | `528` 条 AI 核心术语 + `1,777` 条技能/灵子/装备/料理/奇波/家园天赋 0ms 本地直替 |

### DirectML FP16 显卡加速与混合 OCR 引擎

- **半精度 GPU 6 桶定形推理 (`ocr_directml_fp16=True`)**：随包预置 `ch_PP-OCRv5_rec_mobile_fp16.onnx`（体积缩减约 `49%`，异常时自动回退 FP32；`ch_PP-OCRv5_det_mobile.onnx` 检测模型保持 FP32 确保小字检出率）。识别阶段按行宽分组进入 `6` 个预热定长桶（窄行 `8x` `320/512/640`、宽行 `4x` `896/1152/1536`）并复用预分配张量，配合日文模式 `cp932` CTC 解码过滤非日文简体误识字符、同行碎片合并与脏矩形跳过，大幅提升描边小字准确率并降低切屏延迟。
- **智能路由与开箱内置 (`ocr_engine='auto'`)**：检测到 `DirectML` GPU（兼容 NVIDIA / AMD / Intel 独显与核显）与本地 PP-OCRv5 模型就绪时自动优先启用 RapidOCR GPU（`enable_mem_pattern=False` + 线程安全推理，保留 v4 回退）；未就绪时自动回退零显存占用的 Windows 原生 WinRT OCR（支持大图条带防漏检）或 CPU RapidOCR。`Foxo-Setup.exe` 安装包已完整内置模型与词典，无需额外下载即可直接运行；源码用户也可在 **设置 -> 性能** 一键拉取至 `models/ocr/`。

### 网络 / 本地双模式、高速缓存与词库引擎

- **网络 / 本地双模式 (`translation_mode`)**：主页右上角支持一键切换 **网络翻译** 与 **本地翻译**。本地模式不校验、不调用任何在线 API，完全离线利用游戏词库包、通用词典与本地持久化缓存进行匹配，未命中条目保持原文不遮挡。
- **分游戏隔离的 2048 条 L1 内存 LRU + SQLite WAL 持久缓存**：缓存按当前激活的游戏词库包（`game_pack`）分区隔离（每游戏独立 `10,000` 条真 LRU 配额、旧库自动无损迁移），防止跨游戏串译与互相挤占；热点读取直接命中内存 `OrderedDict`（零 SQLite 事务开销），配合 `last_used_at` 延迟批量写回与 AI/MT `tier` 隔离，可在 **设置 -> 性能** 查看当前游戏/总缓存并支持单独清除当前游戏或执行 `VACUUM` 空间回收。
- **`rapidfuzz` C++ SIMD 加速与抗锯齿文本净化**：词库模糊/前缀匹配及跨帧文本留存校验均优先启用 `rapidfuzz.distance.Indel`（相对纯 Python 提速约 `53x`，并保留 `SequenceMatcher` 兜底）；`ocr_winrt.py` 剥离行首 UI 图标误识，`worker.py` 隔离独立属性行、合并同行片段与左边缘锚定对齐、延迟几何符号清理以保留任务 `◆` 分隔，并拦截 `0000000` / 长 HUD UID 噪点。

### 剪贴板中译日口语聊天与会话短暂回显（`F10`）

- **一键游戏内中译日闭环**：不依赖自动翻译开关，随时可在聊天框或任意位置打好中文并 `Ctrl+C` 复制 -> 按 `F10` 后台调用 AI 译为自然地道的游戏日语写回剪贴板 -> 直接 `Ctrl+V` 粘贴发送。鼠标旁同步弹出无焦点、无音效的简洁暖瓷状态浮窗（`ClipboardStatusToast`，自动边缘防裁切），且具备空文本/超 500 字/已是日文防呆与等待期间剪贴板变更防覆盖保护。
- **反向游戏词库召回与两档口语语气**：自动基于当前激活游戏词库包与通用词典执行最长优先反向匹配（中 -> 日），保持角色、技能、装备与副本专有名词准确一致；支持在 **设置 -> 快捷键** 中切换 **礼貌**（默认，适合野队与陌生玩家）或 **口语**（适合熟人与公会聊天）；使用百炼 `qwen-mt-*` 模型时自动借用同 Key 的 `qwen-flash` 输出自然口语。
- **同会话发后 0ms 回显原中文**：剪贴板翻译结果不写入屏幕 SQLite 缓存，而是记录在纯内存会话回显表中；玩家发出的日语在本次软件运行期间被屏幕 OCR 扫到时（兼容聊天昵称冒号前缀与轻度 OCR 误差），0ms 直接替换回原本的中文，退出软件自动清空。

### AI 自适应并发、极简扁平界面与录屏演示模式

- **AI 高并发与实时测速弹窗**：跨屏固定确定性 System Prompt（稳定命中服务端 **Prompt Cache**），每片动态注入经单遍词边界正则筛选的相关术语并支持 `response_format=json_object` 自动回退；切页或失焦时强关在途 HTTP Socket 立即让位。主控台底部实时显示当前模型与首字延迟（`TTFT`），点击 **测试日译中效果** 即开实时测速窗展示 `TTFT`、`tok/s` 与总耗时。
- **900x636 极简扁平单窗、双端浅暖杏主题与桌面通知**：PC 与 Android 双端统一采用柔和无灰感的 **浅暖杏** 极简扁平视觉体系——画布 `#FFF8F2`、卡片与输入底 `#FFF0E2`、选中浮层 `#FFFDF9`、悬停洗色 `#FFE7D1`、滑轨槽底 `#FCE2C9`、System Orange `#FF9500` 强调色与纯扁平 `FO / XO` 矢量字标；PC 端由集中主题引擎 `foxo/ui/theme.py` 统一承载，Android 端由 `FoxoTheme.kt` 统一承载。PC 端顶部选项卡在「主页双栏工作台」与「设置面板」间带方向感滑切；自带搜索与行级动效的「选择应用窗口」弹窗；点击右上角关闭按钮自动最小化至 Windows 系统托盘继续驻留，并以自绘桌面浮动通知（`FoxoToastPopup`，无焦点、防截屏、悬停暂停倒计时、点击可恢复主窗或直达更新页）替代系统原生托盘气泡。
- **允许录屏（演示模式）、WGC 窗口抓取与脱敏日志导出**：将设置左下角切至 **专业** 模式后解锁 **开发者** 分页，内置 **允许录屏（演示模式）** 开关（默认关闭）。开启后自动关闭覆盖层 `WDA_EXCLUDEFROMCAPTURE` 以便 OBS 等录屏软件用显示器采集直接录到译文（保留原位底色融合与动效），同时底层切换为 Windows Graphics Capture（`WGC`, `windows-capture`）仅采集目标游戏窗口本体，彻底避免录屏时自动翻译出现自捕获闪烁；关闭后立即恢复默认防截屏保护。该分页同时提供 **运行日志** 管理：自动记录运行输出与未捕获异常至本地 `logs/`（单文件上限 `2 MB` 自动滚动，支持 `3~30` 份数量上限与 `20 MB` 总容量自动淘汰最早日志），支持实时查看文件数与体积、打开日志目录、清空日志，以及一键导出脱敏 ZIP（附带 `diagnostics.json` 环境诊断并自动正则遮蔽 API Key / Bearer Token / Secret / 邮箱等凭据）。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 工作原理与安全边界

<div align="center">
  <img src=".github/assets/pipeline-zh.svg" alt="Foxo 零注入实时翻译管线" width="100%">
</div>

| 底层机制 | 实现模块 | 工程保障 |
| :--- | :--- | :--- |
| **零注入与无焦点穿透 (`WS_EX_TRANSPARENT \| WS_EX_NOACTIVATE`)** | `foxo/capture.py` / `foxo/ui/overlay.py` | 全程作为独立外部窗口运行，绝不注入 DLL、绝不读写目标进程内存、绝不修改游戏文件或挂钩渲染管线；覆盖层完全鼠标穿透且永不抢占游戏焦点，零注入更安全。 |
| **原生截屏隔离 (`WDA_EXCLUDEFROMCAPTURE`)** | `foxo/capture.py` / `foxo/dxgi_capture.py` / `foxo/wgc_capture.py` | Windows 10 (2004+) / 11 原生显示亲和性隔离：玩家屏幕可见清晰中文译文，DXGI / mss 每次采集到的仍是纯净原版游戏画面，彻底避免译文遮挡原文导致的闪烁循环；专业模式「开发者 -> 允许录屏（演示模式）」可按需切换为 WGC 窗口级独立抓取，以便 OBS 录制译文且保持零自捕获闪烁。 |
| **前台门控与后台全异步** | `foxo/capture.py` / `foxo/worker.py` / `foxo/ui/overlay.py` | 截图、SIMD 脏矩形合并、OCR 与网络 IO 全部留在后台线程；应用窗口模式通过 `GetForegroundWindow` 与 DWM 可见边界裁剪实现切出自动清屏暂停、切回自动恢复，高 DPI 多屏按物理像素 DPR 双向换算并使用 WCAG 对比度字色与批绘合并刷新。 |

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 全局热键

在 **设置 -> 快捷键** 中支持录入自定义组合键并自动检测冲突与系统占用，默认配置如下（无需切出游戏即可随时响应）：

| 默认热键 | 功能 | 说明 |
| :--- | :--- | :--- |
| <kbd>F6</kbd> | **开始 / 停止自动翻译** | 全局启动或停止后台截屏与持续翻译流水线；开启自动翻译期间 `F9` 自动禁用防冲突 |
| <kbd>F8</kbd> | **强制刷新画面** | 强制丢弃进行中的旧帧并立刻对当前画面执行一次完整识别与翻译 |
| <kbd>F9</kbd> | **单页按键翻译** | 关闭自动翻译时激活：按一次仅识别并翻译当前页面，再按一次收起译文 |
| <kbd>F10</kbd> | **剪贴板翻译（中 -> 日）** | 独立于自动翻译开关：将已复制的中文聊天内容结合当前游戏词库译为自然口语日语并写回剪贴板（`Ctrl+V` 粘贴），支持礼貌/口语两档语气与同会话发后 0ms 回显原中文 |

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## AI 翻译源与游戏词库包

### 内置 AI 快捷预设（OpenAI 兼容接口）

Foxo 内置 `11` 项一键预设（支持下拉自动拉取官方 `/models` 列表并保留自定义模型名），固定排序 System Prompt 与动态筛选术语前缀以兼顾 **Prompt Cache** 命中与首字速度，并为支持深度思考的模型自动注入直出参数降低延迟：

| 预设名称 | 默认模型 | 接口 Base URL | 备注 |
| :--- | :--- | :--- | :--- |
| **百炼 Qwen-Flash** | `qwen-flash` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | 默认推荐，低延迟直出 |
| **百炼 Qwen-MT** | `qwen-mt-flash` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | 阿里机器翻译专精模型 |
| **DeepSeek Flash** | `deepseek-flash` | `https://api.deepseek.com/v1` | 性价比高，中文游戏润色自然 |
| **豆包** | `doubao-1-5-lite-32k` | `https://ark.cn-beijing.volces.com/api/v3` | 自动注入关闭思考参数 |
| **本地 Ollama** | `qwen2.5:7b` | `http://localhost:11434/v1` | 本地离线运行，无需 API Key |
| **OpenAI** | `gpt-4o-mini` | `https://api.openai.com/v1` | 标准 OpenAI 官方接口 |
| **OpenRouter** | `openai/gpt-4o-mini` | `https://openrouter.ai/api/v1` | 多模型聚合路由 |
| **OpenCode Zen** | `big-pickle` | `https://opencode.ai/zen/v1` | 兼容接入预设 |
| **Google Gemini** | `gemini-2.5-flash` | `https://generativelanguage.googleapis.com/v1beta/openai` | OpenAI 兼容端点，自动关闭思考 |
| **xAI Grok** | `grok-4-fast` | `https://api.x.ai/v1` | 高速响应预设 |
| **OpenDesign Go** | `deepseek-v4.1-flash-eco` | `https://amr-link.open-design.ai/v1` | 自动注入无推理加速参数 |

> 如需离线零费用使用界面/技能/装备翻译，可直接在主页切换为 **本地翻译** 模式（仅词库与缓存）。

### 三级游戏专属词库包引擎（`foxo/game_pack.py`）

针对游戏技能升级、装备属性变化、滚动框长文截断和 OCR 偶发错字，Foxo 设计了基于 `rapidfuzz` 加速的三级本地直替引擎：

1. **专有名词与静态词条精确直替（0 ms）**：先查当前激活词库包再查通用游戏词典（`data/game_dict.json`），支持 `NFKC` / 全角数字整理、`+N` / `+N%` / `Lv.N` 强化后缀剥离回拼、`2/4点セット` 套装前缀分段，以及无歧义片假名去浊音兜底。
2. **数值参数化模板 `{0}`**：自动将日文技能/装备/因子描述中的数字与百分比提取为占位符模板（支持跨语序一对一映射），数值升级也能精准匹配并回填实时数值。
3. **2-gram 倒排模糊与截断前缀补全**：借助 `rapidfuzz` SIMD 与 512 条有界模糊 LRU 缓存加速长文本容错匹配，并可在滚动详情框只露出前半段原文时自动补全完整中文效果。

已内置 **《蓝色星原：旅谣》(Azur Promilia JP)** 词库包（`data/packs/azur_promilia.json`，`v1.6.2`，含 `528` 条 AI 核心术语与 `1,777` 条技能/灵子/职业横幅/全星级装备与词条/料理/奇波特性与因子/家园天赋直替）及 `1,758` 条 BWIKI 官方中文参考库（`data/references/azur_promilia.json`）。通过顶栏 **当前游戏** 下拉选择器可一键切换词库包；PC 与 Android 双端词库页统一提供 **已安装 / 在线词库 / 制作词库** 三栏管理：

- **在线词库商店（`miaoyu2233/Foxo-Packs`）**：支持启动静默检查更新与导航角标提醒、GitHub 官方源 / jsDelivr / 国内镜像自动回退及自定义词库源；下载强制校验 SHA-256 并通过 **三方智能合并** 应用官方新增与修正，同时无损保留用户本地新增、修改、删除及停用状态，并支持 **一键更新全部** 与 **重置原版**。
- **双轨词库制作与官方词库 AI 补全派生个人副本**：既可打开三标签交互编辑器管理词条，也可通过 **软件内 AI（百炼 Qwen / DeepSeek 官方联网搜索）** 或 PC 端 **内置 AI 编程工具 Skill（`skills/foxo-game-pack-builder/SKILL.md`）提示词复制与 JSON 校验导入** 为任意游戏（自动适配 RPG / Galgame / SLG 等品类）新建或增量补全词库包。对内置或官方词库执行 **AI 补全** 时不改动原官方文件，而是自动派生独立个人副本（标注为「个人创建」），原官方词库继续保持纯净以接收后续在线更新。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

<details>
<summary><b>界面设计规范与动效系统</b></summary>

<br/>

| 视觉维度 | 规范取值 | 实现位置 |
| :--- | :--- | :--- |
| **表面体系** | 浅暖杏纯平画布 `#FFF8F2` · 分组卡片/输入底 `#FFF0E2` · 选中浮层 `#FFFDF9` · 悬停洗色 `#FFE7D1` · 分段滑轨槽底 `#FCE2C9` | `foxo/ui/theme.py` & `FoxoTheme.kt` |
| **描边与文字** | 细描边 `#F7DEC8` / `#F0CFAF` · 主字墨黑 `#1D1D1F` · 次字 `#57534E` · 辅助 `#857467` | `foxo/ui/theme.py` & `FoxoTheme.kt` |
| **品牌强调色** | System Orange `#FF9500` / `#C46A00`，浅胶囊底 `#FFEAD4`，纯扁平圆角 `FO / XO` 矢量字标 | `foxo/ui/theme.py` / `foxo/logo.py` / `FoxoLogo.kt` |
| **字体排印** | 免版权开源字体 `Noto Sans SC`（`SIL OFL 1.1`），Medium 500 / Bold 700，`PreferNoHinting` + 灰度平滑抗锯齿 | `foxo/ui/widgets.py` (`ui_font`) |
| **动效与布局** | PC `900x636` 顶部选项卡单窗 + Android Compose 页面，三档 60fps 动效（轻快 / 均衡 / 丰富），方向感知页面滑切、弹性开关与自绘胶囊滚动条 | `foxo/ui/motion.py` & `FoxoMotion.kt` |
| **覆盖层默认样式** | 原位边缘底色采样融合 + WCAG 对比度字色、无边框、默认 `92%` 不透明度、`0.80x` 基准字号与批绘合并 | `foxo/ui/overlay.py` & `TranslationOverlayView.kt` |

</details>

## 项目结构与开发打包

<details>
<summary><b>展开查看完整工程目录结构</b></summary>

```text
Foxo/
├── foxo/
│   ├── __main__.py              # 程序入口与托盘常驻生命周期管理 (python -m foxo)
│   ├── config.py                # 路径双态、蓝色星原默认配置、默认热键 F6/F8-F10 与 11 项 AI 预设
│   ├── capture.py               # 窗口枚举、DWM 边界裁剪、前台门控、mss 截图与 Win32 穿透/防自捕获
│   ├── dxgi_capture.py          # DXGI 单实例截图、静止帧零回退与 OpenCV SIMD 脏矩形合并
│   ├── wgc_capture.py           # Windows Graphics Capture 窗口级独立抓取（开发者录屏演示模式防自捕获）
│   ├── hotkey.py                # 可自定义全局热键 (F6/F8-F10) 解析、冲突检测与录制挂起恢复
│   ├── clipboard_translate.py   # 剪贴板中译日口语翻译、反向词库召回与会话内短暂回显直替
│   ├── ocr_winrt.py             # Windows 原生 WinRT OCR 常驻事件循环与行首图标剥离
│   ├── ocr_advanced.py          # RapidOCR 多尺度识别、DirectML 线程安全与时空滤波
│   ├── ocr_models.py            # DirectML FP16/FP32 检测与 PP-OCRv5 模型解析与镜像下载
│   ├── color_sampler.py         # 原位边缘底色中位数采样、内角补采与 WCAG 高对比字色计算
│   ├── game_pack.py             # rapidfuzz 加速三级词库直替引擎、截断补全与参考库加载
│   ├── pack_store.py            # 独立在线词库商店、多路源回退、SHA-256 校验与三方智能合并
│   ├── pack_builder.py          # 专属游戏词库双轨制作、官方词库 AI 补全派生个人副本与无损增量更新
│   ├── text_filter.py           # OCR 文本清洗、语言判定、噪点/回显拦截与 rapidfuzz 相似度工具
│   ├── ocr_layout.py            # OCR 横栏拆框、同行碎片与段落合并、列对齐推断与跨帧锚定
│   ├── translation.py           # 多源翻译、静态+动态词表、TTFT 自适应并发与 Socket 强关取消
│   ├── translate_cache.py       # 按游戏分区隔离的 L1 内存 LRU + SQLite WAL 持久化缓存与 VACUUM 回收
│   ├── worker.py                # 后台流水线（FP16 6 桶推理 / 框级脏区跳过 / 增量调度 / 单页模式）
│   ├── state.py                 # 跨帧稳定态与锚定记录容器
│   ├── logger.py                # 本地运行日志落盘、滚动淘汰与密钥脱敏导出
│   ├── updater.py               # GitHub 官方源与镜像源检测更新与自替换重启
│   ├── i18n.py                  # 中英双语界面键值表
│   ├── logo.py                  # 纯扁平圆角方框 FO/XO 矢量图标生成
│   └── ui/
│       ├── theme.py             # 集中主题引擎（统一浅暖杏配色）
│       ├── motion.py            # 60fps 动效引擎、双向平滑滚动条、浮动指示器与页面方向滑切
│       ├── widgets.py           # 纯 QPainter 自绘组件库、顶栏游戏选择器与桌面浮动通知 FoxoToastPopup
│       ├── settings_window.py   # 900x636 单窗工作台、内嵌设置页（含词库包/开发者页）、窗口搜索选择器与托盘联动
│       ├── overlay.py           # 原位底色融合透明置顶覆盖层（DPR 换算、批绘合并、动态防截屏与剪贴板浮窗）
│       ├── game_dict_dialog.py  # 术语表 / 直替表 / 中文参考库三标签交互编辑器
│       ├── region_selector.py   # 高 DPI 选区框选器
│       └── welcome_wizard.py    # 引导向导窗口
├── android/                     # Android 10+ (API 29+, arm64-v8a) Kotlin + Compose 客户端工程
│   ├── app/build.gradle.kts     # Gradle 构建配置（同步 foxo/__init__.py 版本号与共享 data/models 资产）
│   └── app/src/
│       ├── main/java/com/foxo/android/
│       │   ├── AppContainer.kt  # 进程级共享依赖容器（配置/缓存/词库/翻译器/更新器单实例）
│       │   ├── FoxoViewModel.kt # 主界面状态与后台词库/同步/更新协程生命周期管理
│       │   ├── config/          # 持久化配置、性能三档（低/标准/高）与 11 项 AI 预设
│       │   ├── ocr/             # PP-OCRv5 Mobile (ONNX Runtime)、cp932 CTC 过滤与边缘取色
│       │   ├── pack/            # 共享三级游戏词库引擎、在线词库商店（三方合并）与 AI 词库制作
│       │   ├── cache/           # 分游戏隔离 SQLite WAL + L1 LRU 缓存
│       │   ├── translation/     # OpenAI 兼容流式/非流式 AI 翻译与本地离线直替
│       │   ├── pipeline/        # 后台抓屏-OCR-翻译流水线与悬浮状态机契约
│       │   ├── capture/         # MediaProjection 前台服务、Android 14+ 单应用捕获与帧差分
│       │   ├── overlay/         # 方形悬浮 FO/XO 图标手势控制器、选区框选与穿透译文覆盖层
│       │   ├── updater/         # GitHub 官方源与国内镜像源版本检测及 APK 下载安装
│       │   └── ui/              # 统一浅暖杏 FoxoTheme.kt、Compose 组件与主页/词库/设置页面
│       └── test/                # JUnit / Robolectric 单元测试与启动冒烟测试
├── data/
│   ├── game_dict.json           # 通用游戏 UI 术语种子词典
│   ├── packs/
│   │   └── azur_promilia.json   # 《蓝色星原：旅谣》日服专有名词与直替词库包 (v1.6.2)
│   └── references/
│       └── azur_promilia.json   # 《蓝色星原：旅谣》BWIKI 官方中文参考库 (1,758 条)
├── skills/
│   └── foxo-game-pack-builder/
│       └── SKILL.md             # 随包释放的 AI 编程工具词库制作与校验 Skill
├── installer/
│   ├── build_installer.py       # PyInstaller (--onedir) + WPF LZMS 固实安装程序一键构建脚本
│   └── src/                     # .NET 4.8 WPF 暖瓷扁平安装/卸载程序源码
├── docs/
│   └── index.html               # GitHub Pages 单页新手使用教程
├── models/                      # 预置及按需下载的 PP-OCRv5 Mobile FP16/FP32 模型目录
├── assets/                      # 程序运行期图标、字体与翻译源标识资源
├── tests/                       # pytest 单元测试与 OCR 基准调优脚本
├── foxo.spec                    # PyInstaller --onedir 目录打包配置（含预置模型、JSON 词库与 Skill）
├── requirements.txt
├── pyproject.toml
├── run_foxo.bat
├── CHANGELOG.md
├── LICENSE
└── NOTICE
```

</details>

```bash
# 运行 PC 端全部单元测试
.venv\Scripts\python.exe -m pytest tests/

# 构建 Windows 安装程序 (输出至 dist/Foxo-Setup.exe)
pip install pyinstaller
.venv\Scripts\python.exe installer\build_installer.py

# 运行 Android 单元测试并构建 Release APK
gradle -p android testDebugUnitTest assembleRelease
```

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 致谢与许可证

- **上游致谢**：感谢开源项目 [Tangruwo/shiyi-overlay-trans (时译 v3.0)](https://github.com/Tangruwo/shiyi-overlay-trans) 提供的架构基础与开源启发。
- **开源协议**：本项目采用 [GNU AGPL-3.0](LICENSE) 开源（上游项目版权声明见 [NOTICE](NOTICE)）。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>
