<div align="center">

<img src=".github/assets/hero-zh.svg" alt="Foxo — 零注入、反作弊安全的实时游戏 UI 原地覆盖翻译工具" width="100%">

<br/>

**简体中文** &nbsp;·&nbsp; [English](README_EN.md) &nbsp;&nbsp;|&nbsp;&nbsp; [界面预览](#界面预览) &nbsp;·&nbsp; [核心能力](#核心能力) &nbsp;·&nbsp; [工作原理](#工作原理与安全边界) &nbsp;·&nbsp; [快速开始](#快速开始) &nbsp;·&nbsp; [全局热键](#全局热键) &nbsp;·&nbsp; [AI 与词库包](#ai-翻译源与游戏词库包) &nbsp;·&nbsp; [开发与打包](#项目结构与开发打包)

<br/>

<img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-DC7B45?style=flat-square&labelColor=292524" alt="Windows 10 / 11">
<img src="https://img.shields.io/badge/Python-3.9%2B-57534E?style=flat-square&labelColor=292524" alt="Python 3.9+">
<img src="https://img.shields.io/badge/UI-PySide6%20%C2%B7%20Warm%20Porcelain-DC7B45?style=flat-square&labelColor=292524" alt="PySide6 Warm Porcelain UI">
<img src="https://img.shields.io/badge/OCR-DirectML%20GPU%20%C2%B7%20PP--OCRv4%20%2F%20WinRT-57534E?style=flat-square&labelColor=292524" alt="DirectML GPU PP-OCRv4 and WinRT OCR">
<img src="https://img.shields.io/badge/Version-v0.1.0-B55E31?style=flat-square&labelColor=292524" alt="Version v0.1.0">
<a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-059669?style=flat-square&labelColor=292524" alt="MIT License"></a>

</div>

> **零注入、反作弊安全的 Windows PC 游戏实时原地覆盖翻译工具**
>
> 基于 [时译 (shiyi-overlay-trans)](https://github.com/Tangruwo/shiyi-overlay-trans)（MIT）深度重构与演进，专注日服与外服游戏 UI 场景：固定界面稳如原生，点击详情局部刷新，词库直替毫秒出字。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 界面预览

<div align="center">
  <img src=".github/assets/ui-showcase.png" alt="Foxo 主控窗口与设置面板预览" width="100%">
  <p><sub><b>Warm Porcelain &amp; Soft Fox Ginger</b> 视觉语言：暖瓷白多层表面与淡柔狐毛橙强调，全 <code>QPainter</code> 自绘 60fps 动效，全局免版权 <code>Noto Sans SC</code> 字体，支持「简约 / 专业」设置模式实时切换。</sub></p>
</div>

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 核心能力

<div align="center">
  <img src=".github/assets/features-zh.svg" alt="Foxo 核心能力概览" width="100%">
</div>

### 《蓝色星原：旅谣》开箱即用调优默认参数

软件已按 3D 动态背景与高密度描边日文 UI 预设好最优默认配置，无需再在多档场景预设之间反复切换（专业模式下仍支持按需微调）：

| 模块 | 默认参数 | 说明 |
| :--- | :--- | :--- |
| **OCR 识别分辨率** | 全屏 `1280 px` / 字幕 `896 px` | 保留小字描边细节；RapidOCR `unclip_ratio=1.5/1.4` 配合边框收紧，贴合原字尺寸 |
| **显卡加速与日文模型** | `DirectML GPU` + `japan_PP-OCRv4` | 自动优先走 GPU 日文轻量模型与脏矩形增量裁剪，未就绪时自动回退 WinRT |
| **轮询与帧差节奏** | 全屏 `150 ms` / 字幕 `100 ms` / 稳定 `500 ms` | `1 帧` 快速触发，切页实时响应，3D 动画背景不反复跳动 |
| **AI 高并发极速** | `16` 最大在途并发 · 短词 `2` 条/片 | 长句独立 1 条快车道优先，同前缀共享服务端 Prompt Cache |
| **专属词库包** | 默认启用 `azur_promilia`（`86%` 模糊阈值） | 354 条专有名词 + 247 条技能/灵子/装备描述优先 0ms 直替 |

### DirectML 显卡加速与日文 PP-OCRv4 智能路由

- **智能路由 (`ocr_engine='auto'`)**：在检测到 `DirectML` GPU（`onnxruntime-directml`，兼容 NVIDIA / AMD / Intel 独显与核显）与本地日文轻量识别模型（`models/ocr/japan_PP-OCRv4_rec_mobile.onnx`）均已就绪时，自动优先走 RapidOCR GPU（`enable_mem_pattern=False` + 线程安全推理），兼顾低延迟与游戏描边字体识别率；未就绪或异常时无缝自动回退至零显存占用的 Windows 原生 WinRT OCR 或 CPU RapidOCR。
- **一键镜像按需下载**：无需随包内置大体积权重，可在 **设置 -> 性能** 一键从 ModelScope / HuggingFace 双镜像拉取日文 PP-OCRv4 模型与词典至运行时 `models/ocr/` 目录。

### AI 高并发极速模式、测试面板与 OCR 噪点净化

- **AI 高并发极速模式（`ai_turbo_concurrency`，默认开启）**：`plan_ai_chunks` 将长句（`>= 45` 字）优先拆入 1 条/批独立快车道，短词按细粒度小分片（`ai_turbo_chunk_size` 默认 `2`，可调 `1~6`）通过有界滑动窗口（`ai_max_concurrency` 默认 `16`，可调 `2~32`；底层 `32` 线程与 `32/48` HTTP 连接池）并发请求并共享同一排序 **Prompt Cache** 前缀，配合 `warmup_ai_connection` 提前建立 TLS/Keep-Alive 连接与 `429` 限流抖动重试，大幅压缩整屏等待时间。
- **SSE 逐条流式上屏与实时评测弹窗**：`translate_ai_chunk` 边解析增量 JSON 键值对边通知覆盖层渲染；主控台底部状态条实时展示当前模型与首字延迟（TTFT）；点击设置页 **测试日译中效果** 即开实时测速窗，显示首字延迟（TTFT）、吞吐速度（`tok/s`）与总耗时。
- **OCR 图标噪点净化与零残留切页**：`ocr_winrt.py` 的 `_trim_leading_icon_words` 在词元级按间距与高度比剥离行首 UI 图标误识；`worker.py` 的 `_clean_ocr_text` 与 `_is_ocr_noise_garbage` 结合词库优先策略过滤前导杂符、孤立数字、`0000000` 与 HUD 长 UID 噪点；`overlay.py` 切页时清理全部游离旧标签并配合 `_score_winrt_retention` 杜绝残留与同页闪烁。
- **SQLite WAL 持久缓存**：翻译结果保存在 `data/translate_cache.db`（WAL 模式），重复菜单零延迟零费用；在 **设置 -> 性能** 中可查看实际磁盘占用并安全执行 `VACUUM` 清理。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 工作原理与安全边界

<div align="center">
  <img src=".github/assets/pipeline-zh.svg" alt="Foxo 四阶段实时翻译管线" width="100%">
</div>

| 底层机制 | 实现模块 | 工程保障 |
| :--- | :--- | :--- |
| **`WS_EX_TRANSPARENT \| WS_EX_NOACTIVATE`** | `foxo/capture.py` / `foxo/ui/overlay.py` | 透明覆盖层对鼠标点击完全穿透且永不抢占游戏焦点；绝不注入 DLL、不读写内存、不挂钩渲染管线，对 ACE / NGS 等内核级反作弊零侵入。 |
| **`WDA_EXCLUDEFROMCAPTURE`** | `foxo/capture.py` / `foxo/dxgi_capture.py` | Windows 10 (2004+) / 11 原生截屏隔离：玩家屏幕可见清晰中文译文，DXGI / mss 每次采到的仍是纯净原版游戏画面，彻底避免自捕获循环闪烁。 |
| **物理像素坐标系 + 后台全异步** | `foxo/worker.py` / `foxo/ui/overlay.py` | 截图、脏矩形合并、WinRT 单线程 COM OCR / RapidOCR 与网络请求全部留在后台线程；125% / 150% / 200% 高 DPI 多屏环境统一按屏幕 DPR 双向换算，杜绝覆盖偏移。 |

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 快速开始

### 运行环境

- **操作系统**：Windows 10 (2004+) / Windows 11
- **Python**：3.9 及以上版本（源码运行）
- **OCR 后端与显卡加速（可选）**：
  - 安装 `onnxruntime-directml>=1.19.0` 并在 **设置 -> 性能** 一键下载日文 PP-OCRv4 模型（存放于运行期 `models/ocr/`，已纳入 `.gitignore`），即可启用 DirectML GPU 加速与抗描边日文识别；
  - 或在 Windows「设置 -> 时间和语言 -> 语言和区域」确认已安装 **日语** 语言包，以启用零显存占用的原生 WinRT OCR；未就绪时会自动回退至 CPU RapidOCR。

### 方式一：从源码运行

```bash
# 1. 创建并激活虚拟环境
python -m venv .venv
.venv\Scripts\activate

# 2. 安装基础依赖
pip install -r requirements.txt

# （可选）启用 DirectML GPU 显卡加速 RapidOCR（支持 NVIDIA / AMD / Intel）
pip install "onnxruntime-directml>=1.19.0"
# 或以可编辑模式安装 gpu 扩展组：pip install -e ".[gpu]"

# 3. 启动 Foxo（或直接双击根目录 run_foxo.bat）
python -m foxo
```

### 方式二：单文件便携版（`Foxo.exe`）

- 通过 `pyinstaller foxo.spec --clean --noconfirm` 构建的 `dist/Foxo.exe` 为单文件绿色程序。
- 首次启动会自动将内置的 `data/*.json` 与词库包初始化到 `Foxo.exe` 同级 `data/` 目录（绝不覆盖用户已有修改），`config.json` 与 `translate_cache.db` 均保存在程序同级目录。
- 设置页 **关于** 分页支持 GitHub 官方源与国内镜像源自动回退检查更新与一键替换升级。

### 游戏内推荐配置流程

1. 将目标游戏设为 **无边框窗口化（Borderless Windowed）**（独占全屏下系统级悬浮窗无法置顶显示）。
2. 打开右上角设置图标 -> **翻译源**，选择 **AI 智能翻译** 并在 **快捷预设** 中点选常用服务（如 **百炼 Qwen-Flash** 或 **DeepSeek Flash**），填入 API Key；也可切换 **免配置免费体验** 或连接本地 **Ollama**。
3. 回到主控窗口，确认翻译方向（默认 `日语 JA -> 简体中文 ZH`），点选 **全屏翻译**、**应用窗口翻译**（绑定游戏窗口）或 **选取翻译**（可开启 **一句话模式** 合并整框字幕）。
4. 点击 **开始翻译** 或在游戏内直接通过 `F6` / `F7` / `F8` 控制。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 全局热键

在游戏窗口前台运行时随时可用（无需切出游戏）：

| 热键 | 功能 | 说明 |
| :--- | :--- | :--- |
| <kbd>F6</kbd> | **开关翻译** | 全局启动或停止后台截屏与翻译流水线 |
| <kbd>F7</kbd> | **隐身 / 恢复覆盖层** | 仅隐藏或恢复译文覆盖层，不中断后台状态（跑图战斗时一键隐身） |
| <kbd>F8</kbd> | **立即抢占重扫** | 强制丢弃进行中的旧帧并立刻对当前画面执行一次完整识别与翻译 |

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## AI 翻译源与游戏词库包

### 内置 AI 快捷预设（OpenAI 兼容接口）

Foxo 内置 `11` 项一键预设（支持下拉自动拉取官方 `/models` 列表并保留自定义模型名），固定排序 System Prompt 与术语词典前缀以吃满服务端 **Prompt Cache**，并为支持深度思考的模型自动注入直出参数降低延迟：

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

> 传统与免费翻译源同样开箱可用：**MyMemory（免 Key 免费）**、**百度翻译**、**有道翻译**、**DeepL** 与 **Google 免费（需代理）**。

### 三级游戏专属词库包引擎（`foxo/game_pack.py`）

针对游戏技能升级、装备属性变化和 OCR 偶发错字，Foxo 设计了独立于大模型之外的三级本地直替引擎：

1. **专有名词精确直替（0 ms）**：先查当前激活词库包再查通用游戏词典（`data/game_dict.json`），支持 UI 装饰符归一化与无歧义片假名去浊音兜底。
2. **数值参数化模板 `{0}`**：自动将日文技能/装备描述中的数字与百分比提取为占位符模板，升级后数值改变也能精准匹配并回填实时数值。
3. **2-gram 倒排模糊直替**：对长文本描述建立 2-gram 倒排索引，容忍 OCR 识别错 1~2 个字符直接命中官方译文。

已内置 **《蓝色星原：旅谣》(Azur Promilia JP)** 词库包（`data/packs/azur_promilia.json`，含 `354` 条日汉专有名词 + `247` 条技能/灵子/装备描述直替）与 BWIKI 官方中文参考库（`data/references/azur_promilia.json`，收录 `1,758` 条装备、牵绊礼物、道具、料理、奇波与鞍具资料）。点击设置页 **编辑词库 / 技能直替** 即可在三标签交互表格中搜索、单独启停词条、对照参考库配对或批量导入 CSV / TSV / JSON。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

<details>
<summary><b>设计语言与动效系统（Warm Porcelain &amp; Soft Fox Ginger）</b></summary>

<br/>

| 视觉维度 | 规范取值 | 实现位置 |
| :--- | :--- | :--- |
| **表面梯度** | `#FFFFFF` -> `#FDFCFB` -> `#FAF8F5` -> `#F6F3EF` | `foxo/ui/widgets.py` (`THEME`) |
| **描边与分层** | `#EAE6E1`（浅分隔） / `#DDD7D0`（控件边框） / `#F8F6F3`（柔底卡片） | `foxo/ui/widgets.py` |
| **品牌强调色** | 淡柔狐毛橙 `#DC7B45` / `#E8925E` / `#B55E31`，浅狐腹暖杏 `#FDF5EE` | `foxo/ui/widgets.py` & `foxo/logo.py` |
| **字体排印** | 免版权开源字体 `Noto Sans SC`（`SIL OFL 1.1`），Medium 500 / Bold 700，`PreferNoHinting` + 灰度平滑抗锯齿 | `foxo/ui/widgets.py` (`ui_font`) |
| **动效档位** | 三档可调：轻快 (`performance`) / 均衡 (`balanced`) / 丰富 (`comfort`)，覆盖滑行指示器、阻尼滚轮、级联入场与按压物理曲线 | `foxo/ui/motion.py` |
| **覆盖层默认样式** | 原位边缘底色采样融合、无边框、默认 `92%` 不透明度、字号按原文 `0.96x` 自绘抗锯齿 | `foxo/ui/overlay.py` & `foxo/color_sampler.py` |

</details>

## 项目结构与开发打包

<details>
<summary><b>展开查看完整工程目录结构</b></summary>

```text
Foxo/
├── foxo/
│   ├── __main__.py              # 程序入口 (python -m foxo)
│   ├── config.py                # 路径双态、蓝色星原默认配置与 11 项 AI 快捷预设
│   ├── capture.py               # 窗口枚举、mss 截图、局部块帧差与 Win32 穿透/防自捕获
│   ├── dxgi_capture.py          # DXGI 单实例高速截图与脏矩形合并/外扩
│   ├── hotkey.py                # Windows 全局热键 (F6 / F7 / F8)
│   ├── ocr_winrt.py             # Windows 原生 WinRT OCR 单线程后端与行首图标剥离
│   ├── ocr_advanced.py          # RapidOCR 多尺度识别、DirectML 线程安全与时空滤波
│   ├── ocr_models.py            # DirectML 检测与日文 PP-OCRv4 轻量模型镜像按需下载
│   ├── color_sampler.py         # 原位 UI 边缘底色中位数采样与高对比字色计算
│   ├── game_pack.py             # 游戏词库包三级直替引擎与中文参考库加载
│   ├── translation.py           # 多源翻译、AI 高并发快车道分片与 Prompt Cache 固定前缀
│   ├── translate_cache.py       # SQLite WAL 持久缓存与磁盘空间回收
│   ├── worker.py                # 后台异步流水线（噪点净化 / 滑动窗口并发 / 抢占取消）
│   ├── state.py                 # 跨帧稳定态与锚定记录容器
│   ├── updater.py               # GitHub 官方源与镜像源检测更新与自替换重启
│   ├── i18n.py                  # 中英双语界面键值表
│   ├── logo.py                  # 尖耳狐狸矢量图标生成与透明裁边处理
│   └── ui/
│       ├── motion.py            # 60fps 动效引擎、平滑滚动、浮动指示器与级联入场
│       ├── widgets.py           # 纯 QPainter 自绘组件库与暖瓷白浅色主题
│       ├── settings_window.py   # 主控窗口、设置面板与托盘状态联动
│       ├── overlay.py           # 原位底色融合透明置顶覆盖层（DPR 物理换算）
│       ├── game_dict_dialog.py  # 术语表 / 直替表 / 中文参考库三标签交互编辑器
│       ├── region_selector.py   # 高 DPI 选区框选器
│       └── welcome_wizard.py    # 引导向导窗口
├── data/
│   ├── game_dict.json           # 通用游戏 UI 术语种子词典
│   ├── packs/
│   │   └── azur_promilia.json   # 《蓝色星原：旅谣》日服专有名词与直替词库包
│   └── references/
│       └── azur_promilia.json   # 《蓝色星原：旅谣》BWIKI 官方中文参考库
├── assets/                      # 程序运行期图标与翻译源标识资源
├── tests/                       # pytest 单元测试与 OCR 基准调优脚本
├── foxo.spec                    # PyInstaller 单文件打包配置
├── requirements.txt
├── pyproject.toml
├── run_foxo.bat
├── CHANGELOG.md
└── LICENSE
```

</details>

```bash
# 运行全部单元测试
.venv\Scripts\python.exe -m pytest tests/

# 打包为单文件可执行程序 (输出至 dist/Foxo.exe)
pip install pyinstaller
pyinstaller foxo.spec --clean --noconfirm
```

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## 致谢、作者与许可证

- **上游致谢**：基于开源项目 [Tangruwo/shiyi-overlay-trans (时译 v3.0)](https://github.com/Tangruwo/shiyi-overlay-trans) 二次开发与深度重构，感谢原作者的架构基础。
- **作者**：[今天也困得想睡觉](https://space.bilibili.com/284856636)（Bilibili 主页）
- **开源协议**：本项目采用 [MIT License](LICENSE) 开源。

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>
