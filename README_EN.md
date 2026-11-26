<div align="center">

<img src=".github/assets/hero-en.svg" alt="Foxo — Zero-injection, anti-cheat safe real-time in-place OCR overlay translator" width="100%">

<br/>

[简体中文](README.md) &nbsp;·&nbsp; **English** &nbsp;&nbsp;|&nbsp;&nbsp; [Preview](#interface-preview) &nbsp;·&nbsp; [Capabilities](#core-capabilities) &nbsp;·&nbsp; [Pipeline](#pipeline--security) &nbsp;·&nbsp; [Quick Start](#quick-start) &nbsp;·&nbsp; [Hotkeys](#global-hotkeys) &nbsp;·&nbsp; [AI &amp; Packs](#ai-providers--game-packs) &nbsp;·&nbsp; [Development](#project-structure--development)

<br/>

<img src="https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011-DC7B45?style=flat-square&labelColor=292524" alt="Windows 10 / 11">
<img src="https://img.shields.io/badge/Python-3.9%2B-57534E?style=flat-square&labelColor=292524" alt="Python 3.9+">
<img src="https://img.shields.io/badge/UI-PySide6%20%C2%B7%20Warm%20Porcelain-DC7B45?style=flat-square&labelColor=292524" alt="PySide6 Warm Porcelain UI">
<img src="https://img.shields.io/badge/OCR-DirectML%20GPU%20%C2%B7%20PP--OCRv4%20%2F%20WinRT-57534E?style=flat-square&labelColor=292524" alt="DirectML GPU PP-OCRv4 and WinRT OCR">
<img src="https://img.shields.io/badge/Version-v0.1.0-B55E31?style=flat-square&labelColor=292524" alt="Version v0.1.0">
<a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-059669?style=flat-square&labelColor=292524" alt="MIT License"></a>

</div>

> **Anti-cheat safe, zero-injection real-time in-place OCR overlay translator for PC games (Windows).**
>
> Forked and heavily re-engineered from [ShiYi (shiyi-overlay-trans)](https://github.com/Tangruwo/shiyi-overlay-trans) under the MIT License, tailored for Japanese and foreign-language PC game UIs with stable static labels, instant local game packs, and low-latency streaming AI.

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Interface Preview

<div align="center">
  <img src=".github/assets/ui-showcase.png" alt="Foxo Main Window and Settings Panel Preview" width="100%">
  <p><sub><b>Warm Porcelain &amp; Soft Fox Ginger</b> design system: custom <code>QPainter</code> 60fps animated controls, royalty-free <code>Noto Sans SC</code> typography, and an instant <b>Simple / Pro</b> mode switch in Settings.</sub></p>
</div>

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Core Capabilities

<div align="center">
  <img src=".github/assets/features-en.svg" alt="Foxo Core Capabilities Overview" width="100%">
</div>

### Out-of-the-Box Azur Promilia Default Tuning

Foxo ships pre-tuned for Azur Promilia's 3D dynamic backgrounds and stylized Japanese UI—no preset switching required (advanced Pro mode overrides remain available):

| Component | Default Setting | Behavior |
| :--- | :--- | :--- |
| **OCR Resolution** | Fullscreen `1280 px` / Subtitle `896 px` | Crisp small outlined text; `unclip_ratio=1.5/1.4` + box tightening match native glyph height |
| **GPU & JP OCR** | `DirectML GPU` + `japan_PP-OCRv4` | Auto-prioritizes GPU Japanese recognition + dirty-rect incremental crop; falls back cleanly to WinRT |
| **Polling Cadence** | Fullscreen `150 ms` / Subtitle `100 ms` / Stable `500 ms` | Instant 1-frame trigger on menu switches with quiet 3D background anchoring |
| **AI Turbo Concurrency** | `16` max concurrent · `2` short items/chunk | Longest-first 1-item fast lane for long lines while sharing one Prompt Cache prefix |
| **Game Pack** | `azur_promilia` active (`86%` fuzzy threshold) | 354 terms + 247 skill/anima/gear direct replacements resolved at 0ms |

### DirectML GPU Acceleration & JP PP-OCRv4 Routing

- **Smart Routing (`ocr_engine='auto'`)**: When both `DirectML` GPU (`onnxruntime-directml`, supporting NVIDIA, AMD, and Intel GPUs) and the lightweight Japanese PP-OCRv4 recognition model (`models/ocr/japan_PP-OCRv4_rec_mobile.onnx`) are ready, Foxo automatically prioritizes GPU-accelerated RapidOCR (`enable_mem_pattern=False` + thread-safe inference) for low latency and strong accuracy on stylized/outlined fonts, falling back automatically to zero-VRAM Windows WinRT OCR or CPU RapidOCR when unavailable.
- **One-Click Mirror Download**: Weights are not bundled into the repo; download the Japanese PP-OCRv4 model and dictionary on demand from ModelScope / HuggingFace directly inside **Settings -> Performance** (stored in runtime `models/ocr/`).

### AI Turbo Concurrency, Live Benchmark & OCR Noise Filtering

- **AI Turbo Concurrency (`ai_turbo_concurrency`, on by default)**: `plan_ai_chunks` routes long sentences (`>= 45` chars) into a 1-item-per-request express lane first while batching short strings into fine chunks (`ai_turbo_chunk_size` default `2`, range `1~6`) across a bounded concurrent sliding window (`ai_max_concurrency` default `16`, range `2~32`; `32` worker threads and `32/48` HTTP pool) sharing one deterministic **Prompt Cache** prefix, paired with `warmup_ai_connection` TLS/Keep-Alive preheating and jittered `429` retry.
- **Incremental SSE Streaming & Live Test Dialog**: `translate_ai_chunk` emits translated pairs as tokens arrive; the main control bar displays real-time `TTFT`, and clicking **Test JP -> ZH** opens an instant dialog reporting `TTFT`, `tok/s` throughput, and total duration.
- **OCR Icon/HUD Noise Cleaning & Zero-Residue Switching**: `ocr_winrt.py` (`_trim_leading_icon_words`) strips leading UI icon misreads at token level; `worker.py` (`_clean_ocr_text` and `_is_ocr_noise_garbage`) cleans stray symbols while preserving glossary hits and rejects `0000000` / long HUD UID artifacts; `overlay.py` + `_score_winrt_retention` eliminate stale zombie labels and flicker across menu transitions.
- **SQLite WAL Cache**: Translations persist in `data/translate_cache.db` (WAL mode) for zero-cost repeat UIs, with live disk-usage reporting and safe `VACUUM` cleanup in **Settings -> Performance**.

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Pipeline & Security

<div align="center">
  <img src=".github/assets/pipeline-en.svg" alt="Foxo Four-Stage Real-Time Pipeline" width="100%">
</div>

| Guarantee | Module | Technical Implementation |
| :--- | :--- | :--- |
| **`WS_EX_TRANSPARENT \| WS_EX_NOACTIVATE`** | `foxo/capture.py` / `foxo/ui/overlay.py` | Click-through, non-activating external overlay. Never injects DLLs, reads process memory, or hooks rendering APIs; safe alongside kernel anti-cheat systems (ACE, NGS, etc.). |
| **`WDA_EXCLUDEFROMCAPTURE`** | `foxo/capture.py` / `foxo/dxgi_capture.py` | Native Windows 10 (2004+) / 11 display affinity hides Foxo labels from screen capture while keeping them visible to the player, preventing OCR self-capture flicker loops. |
| **Physical-Pixel DPR Sync & Worker Threading** | `foxo/worker.py` / `foxo/ui/overlay.py` | Capture, dirty-rect merging, single-thread WinRT COM OCR / RapidOCR, and network IO run off the Qt main thread; coordinates convert cleanly per-monitor DPR at UI boundaries (125% / 150% / 200%). |

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Quick Start

### Requirements

- **OS**: Windows 10 (2004+) / Windows 11
- **Python**: 3.9+ (when running from source)
- **OCR & Optional GPU Acceleration**:
  - Install `onnxruntime-directml>=1.19.0` and click to download the Japanese PP-OCRv4 model in **Settings -> Performance** (saved to git-ignored `models/ocr/`) for GPU-accelerated stylized-font OCR;
  - Or install the Windows **Japanese** language pack to enable native VRAM-free WinRT OCR; otherwise Foxo falls back automatically to CPU RapidOCR (ONNX).

### Run from Source

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate

# 2. Install core dependencies
pip install -r requirements.txt

# (Optional) Enable DirectML GPU acceleration for RapidOCR (NVIDIA / AMD / Intel)
pip install "onnxruntime-directml>=1.19.0"
# Or install the optional gpu extra: pip install -e ".[gpu]"

# 3. Launch Foxo (or double-click run_foxo.bat)
python -m foxo
```

### Portable Single-File Executable (`Foxo.exe`)

- Building with `pyinstaller foxo.spec --clean --noconfirm` produces a standalone `dist/Foxo.exe`.
- On first run, built-in `data/*.json` dictionaries and game packs are seeded beside `Foxo.exe` without overwriting user modifications; `config.json` and `translate_cache.db` remain portable in the executable directory.
- The **About** page supports checking and installing updates from GitHub official releases with automatic mirror fallback.

### Recommended In-Game Setup

1. Set your game display mode to **Borderless Windowed** (exclusive fullscreen prevents OS-level topmost overlays).
2. Open **Settings -> Provider**, pick an AI preset (such as **Bailian Qwen-Flash** or **DeepSeek Flash**) and fill in your API Key, or select a zero-config provider / local **Ollama**.
3. On the main window, choose **Fullscreen**, **App Window** (bind the game window), or **Region** (with optional **Sentence Mode**).
4. Start translating and control everything in-game via `F6` / `F7` / `F8`.

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Global Hotkeys

Works system-wide while your game stays in focus:

| Key | Action | Behavior |
| :--- | :--- | :--- |
| <kbd>F6</kbd> | **Toggle Translation** | Start or stop the background capture, OCR, and translation worker |
| <kbd>F7</kbd> | **Show / Hide Overlay** | Instantly hide or restore translated labels without interrupting background tracking |
| <kbd>F8</kbd> | **Force Rescan** | Preempt in-flight requests and re-capture / re-translate the current frame immediately |

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## AI Providers & Game Packs

### Built-in OpenAI-Compatible AI Presets

Foxo ships with `11` quick presets, live `/models` discovery with fuzzy dropdown filtering (preserving custom manual entries), deterministic sorted system-prompt prefixes for server **Prompt Cache** hits, and automatic non-thinking speed flags:

| Preset | Default Model | Base URL | Notes |
| :--- | :--- | :--- | :--- |
| **Bailian Qwen-Flash** | `qwen-flash` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | Default recommendation, low latency |
| **Bailian Qwen-MT** | `qwen-mt-flash` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | Dedicated machine-translation model |
| **DeepSeek Flash** | `deepseek-flash` | `https://api.deepseek.com/v1` | Cost-efficient natural game localization |
| **Doubao** | `doubao-1-5-lite-32k` | `https://ark.cn-beijing.volces.com/api/v3` | Auto-disables thinking overhead |
| **Local Ollama** | `qwen2.5:7b` | `http://localhost:11434/v1` | Offline local inference, no API key required |
| **OpenAI** | `gpt-4o-mini` | `https://api.openai.com/v1` | Standard OpenAI endpoint |
| **OpenRouter** | `openai/gpt-4o-mini` | `https://openrouter.ai/api/v1` | Multi-model aggregator |
| **OpenCode Zen** | `big-pickle` | `https://opencode.ai/zen/v1` | Compatible endpoint preset |
| **Google Gemini** | `gemini-2.5-flash` | `https://generativelanguage.googleapis.com/v1beta/openai` | OpenAI-compatible endpoint, non-thinking mode |
| **xAI Grok** | `grok-4-fast` | `https://api.x.ai/v1` | Fast inference preset |
| **OpenDesign Go** | `deepseek-v4.1-flash-eco` | `https://amr-link.open-design.ai/v1` | Injects zero-reasoning speed flag |

> Traditional providers are also built in: **MyMemory (no key required)**, **Baidu**, **Youdao**, **DeepL**, and **Google Free (proxy)**.

### Three-Tier Game Pack Engine (`foxo/game_pack.py`)

To make skill upgrades, stat changes, and common UI labels instant and immune to minor OCR typos:

1. **Exact Proper-Noun Hit (`0 ms`)**: Checks the active game pack before the general dictionary (`data/game_dict.json`), with UI decorator normalization and unambiguous katakana dakuten fallback.
2. **Numeric Parameter Templates (`{0}`)**: Extracts numbers and percentages into placeholders automatically so upgraded skills/items match and refill live values.
3. **2-Gram Fuzzy Matching**: Inverted 2-gram index tolerates 1-2 OCR character errors on long descriptions.

Includes the built-in **Azur Promilia (JP)** pack (`data/packs/azur_promilia.json`, `354` proper-noun terms + `247` skill/kibo/equipment templates) paired with a `1,758`-entry official BWIKI reference library (`data/references/azur_promilia.json`), editable via the 3-tab interactive dialog with per-entry toggles and CSV/TSV/JSON import.

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

<details>
<summary><b>Design System &amp; Motion Tokens (Warm Porcelain &amp; Soft Fox Ginger)</b></summary>

<br/>

| Token Layer | Values | Source |
| :--- | :--- | :--- |
| **Surfaces** | `#FFFFFF` -> `#FDFCFB` -> `#FAF8F5` -> `#F6F3EF` | `foxo/ui/widgets.py` (`THEME`) |
| **Borders & Cards** | `#EAE6E1` (hairline), `#DDD7D0` (control), `#F8F6F3` (soft surface) | `foxo/ui/widgets.py` |
| **Brand Accent** | Soft Fox Ginger `#DC7B45` / `#E8925E` / `#B55E31`, Warm Apricot `#FDF5EE` | `foxo/ui/widgets.py` & `foxo/logo.py` |
| **Typography** | Royalty-free `Noto Sans SC` (`SIL OFL 1.1`), Medium 500 / Bold 700, `PreferNoHinting` + grayscale AA | `foxo/ui/widgets.py` (`ui_font`) |
| **Motion Profiles** | `performance`, `balanced`, `comfort` — driving floating indicators, damped wheel scroll, cascades, and springs | `foxo/ui/motion.py` |
| **Overlay Defaults** | Borderless perimeter color blending, `92%` background opacity, `0.96x` antialiased rendering | `foxo/ui/overlay.py` & `foxo/color_sampler.py` |

</details>

## Project Structure & Development

<details>
<summary><b>Expand repository layout</b></summary>

```text
Foxo/
├── foxo/
│   ├── __main__.py              # Entry point (python -m foxo)
│   ├── config.py                # Dual-mode paths, Azur Promilia defaults & 11 AI presets
│   ├── capture.py               # Window enumeration, mss capture, block hash & Win32 flags
│   ├── dxgi_capture.py          # Singleton DXGI capture & dirty-rect merge/expand
│   ├── hotkey.py                # System-wide global hotkeys (F6 / F7 / F8)
│   ├── ocr_winrt.py             # Single-thread COM WinRT OCR & leading icon trimming
│   ├── ocr_advanced.py          # Multi-scale RapidOCR, DirectML safety & temporal filter
│   ├── ocr_models.py            # DirectML detection & JP PP-OCRv4 mirror downloader
│   ├── color_sampler.py         # Perimeter median bg sampling & contrast ink selection
│   ├── game_pack.py             # 3-tier game pack engine & reference loader
│   ├── translation.py           # Providers, turbo express-lane chunking & Prompt Cache
│   ├── translate_cache.py       # SQLite WAL persistent cache & VACUUM cleanup
│   ├── worker.py                # Async pipeline (noise cleaning / sliding-window AI / preemption)
│   ├── state.py                 # Cross-frame state container
│   ├── updater.py               # GitHub release & mirror update checker / installer
│   ├── i18n.py                  # Bilingual UI string dictionary
│   ├── logo.py                  # Sharp fox-ear vector logo renderer & alpha trimming
│   └── ui/
│       ├── motion.py            # 60fps easing, smooth scroll, indicators & cascades
│       ├── widgets.py           # Pure QPainter controls & light porcelain palette
│       ├── settings_window.py   # Main window, settings panel & tray menu integration
│       ├── overlay.py           # Adaptive-blending transparent click-through overlay
│       ├── game_dict_dialog.py  # 3-tab dictionary, game pack & reference editor
│       ├── region_selector.py   # High-DPI region selection overlay
│       └── welcome_wizard.py    # Onboarding wizard dialog
├── data/
│   ├── game_dict.json           # General game UI glossary seed
│   ├── packs/
│   │   └── azur_promilia.json   # Azur Promilia (JP) terms & description pack
│   └── references/
│       └── azur_promilia.json   # Azur Promilia BWIKI reference dataset
├── assets/                      # Runtime icons & provider emblems
├── tests/                       # pytest unit tests & OCR benchmarks
├── foxo.spec                    # PyInstaller single-file build spec
├── requirements.txt
├── pyproject.toml
├── run_foxo.bat
├── CHANGELOG.md
└── LICENSE
```

</details>

```bash
# Run full unit test suite
.venv\Scripts\python.exe -m pytest tests/

# Build standalone executable (outputs dist/Foxo.exe)
pip install pyinstaller
pyinstaller foxo.spec --clean --noconfirm
```

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>

## Acknowledgments, Author & License

- **Upstream**: Built upon [Tangruwo/shiyi-overlay-trans (ShiYi v3.0)](https://github.com/Tangruwo/shiyi-overlay-trans) (MIT License).
- **Author**: [今天也困得想睡觉](https://space.bilibili.com/284856636) (Bilibili)
- **License**: Licensed under the [MIT License](LICENSE).

<div align="center">
  <img src=".github/assets/divider.svg" alt="" width="100%">
</div>
