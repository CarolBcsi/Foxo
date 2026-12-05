# 更新日志

## v0.3.0 (PP-OCRv5 FP16 引擎升级、cp932 过滤、强韧全局热键与焦点判定优化)

### 新增功能
- **升级预置 OCR 至 PP-OCRv5 Mobile（`FP16 / FP32`）**：预置 `ch_PP-OCRv5_det_mobile.onnx`（FP32）与 `ch_PP-OCRv5_rec_mobile_fp16.onnx`（异常自动回退 FP32），`PyInstaller` 单文件打包剔除 `rapidocr_onnxruntime` 冗余 v4 模型（瘦身约 `14.88 MB`）。
- **日文 `cp932` CTC 解码字符过滤**：日语识别模式下在 CTC 解码阶段拦截非 `cp932` 简体汉字（保留标准日文汉字、假名与常见全角符号），从源头减少描边字体的形近简字误识。
- **管理员提权重启与 35ms 强韧全局热键**：设置页新增「以管理员身份重启」按钮；全局热键改用独立隐藏消息窗口配合 `35ms` `GetAsyncKeyState` 轮询兜底，并支持快捷键录制弹窗单次捕获旁路。
- **游戏 UI 词库增强**：`game_dict.json` 新增 `20+` 条常用设置项（声音/界面/画质/通知/帧率等），`game_pack.py` 新增日文术语匹配归一化。
- **开源协议变更**：项目开源协议切换为 GNU AGPL-3.0（上游项目 MIT 版权声明保留于 `NOTICE`，单文件包内同步附带 `LICENSE` 与 `NOTICE`）。

### 关键修复
- **同行片段合并、图标剥离与左边缘锚定**：优化 `worker.py` 同行碎片拼接、`strip_leading_icon_noise_candidate` 行首图标清洗、延迟 `_strip_leading_geom_icon`（避免合并任务列表 `◆` 条目），并增加译文左边缘对齐锚定。
- **多窗体前台焦点精确判定**：升级 `is_window_foreground` 支持同进程多窗口、输入法焦点与 Z 序遮挡校验，减少全屏游戏切窗口时的误清屏。
