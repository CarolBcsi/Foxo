# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Foxo v0.7.0 (--onedir 目录打包，供安装程序固实压缩)"""

import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

PROJ = os.path.abspath('.')

# 排除 rapidocr_onnxruntime 自带通用 v4 det/rec（~14.88 MB），保留 config.yaml 与轻量方向分类器 cls
_RAPIDOCR_EXCLUDED_V4_MODELS = {'ch_PP-OCRv4_det_infer.onnx', 'ch_PP-OCRv4_rec_infer.onnx'}
rapidocr_datas = [
    (_src, _dst) for _src, _dst in collect_data_files('rapidocr_onnxruntime')
    if os.path.basename(_src) not in _RAPIDOCR_EXCLUDED_V4_MODELS
]
onnxrt_datas = collect_data_files('onnxruntime')
onnxrt_bins = collect_dynamic_libs('onnxruntime')
rapidfuzz_bins = collect_dynamic_libs('rapidfuzz')
try:
    wgc_bins = collect_dynamic_libs('windows_capture')
    wgc_submods = collect_submodules('windows_capture')
except Exception:
    wgc_bins = []
    wgc_submods = []

# 仅收集 data/ 下的种子 JSON（词典与词库包），严禁把本地 translate_cache.db* 打包进发行版 exe
data_jsons = []
_data_root = os.path.join(PROJ, 'data')
if os.path.isdir(_data_root):
    for _root, _dirs, _files in os.walk(_data_root):
        _dirs[:] = [d for d in _dirs if not d.startswith('.')]
        _rel_dir = os.path.relpath(_root, PROJ)
        for _fname in _files:
            if _fname.endswith('.json'):
                data_jsons.append((os.path.join(_root, _fname), _rel_dir))

# 收集面向 AI 编程工具的内置用户版 Skill 文件（skills/**/*.md）
skill_files = []
_skills_root = os.path.join(PROJ, 'skills')
if os.path.isdir(_skills_root):
    for _root, _dirs, _files in os.walk(_skills_root):
        _rel_dir = os.path.relpath(_root, PROJ)
        for _fname in _files:
            if _fname.endswith('.md'):
                skill_files.append((os.path.join(_root, _fname), _rel_dir))

# 收集预置 OCR 模型与词典（models/ocr/*.onnx, *.txt），使单文件 Foxo.exe 开箱即用无需二次下载
ocr_model_files = []
_ocr_model_root = os.path.join(PROJ, 'models', 'ocr')
_required_jp_onnx = os.path.join(_ocr_model_root, 'ch_PP-OCRv5_rec_mobile.onnx')
_required_v5_det_onnx = os.path.join(_ocr_model_root, 'ch_PP-OCRv5_det_mobile.onnx')
_required_jp_dict = os.path.join(_ocr_model_root, 'ppocrv5_dict.txt')
if os.environ.get('FOXO_ALLOW_MISSING_OCR_MODEL') != '1':
    if not (os.path.isfile(_required_jp_onnx) and os.path.getsize(_required_jp_onnx) >= 1_000_000):
        raise FileNotFoundError(
            f'缺少预置 PP-OCRv5 识别模型或文件不完整: {_required_jp_onnx}。'
            '请先在「设置 -> 性能」下载模型或放入 models/ocr/ 后再打包（或设置 FOXO_ALLOW_MISSING_OCR_MODEL=1 跳过检查）。'
        )
    if not (os.path.isfile(_required_v5_det_onnx) and os.path.getsize(_required_v5_det_onnx) >= 1_000_000):
        raise FileNotFoundError(
            f'缺少预置 PP-OCRv5 检测模型或文件不完整: {_required_v5_det_onnx}。'
            '请确保 ch_PP-OCRv5_det_mobile.onnx 存在于 models/ocr/ 后再打包（或设置 FOXO_ALLOW_MISSING_OCR_MODEL=1 跳过检查）。'
        )
    if not (os.path.isfile(_required_jp_dict) and os.path.getsize(_required_jp_dict) > 0):
        raise FileNotFoundError(
            f'缺少预置 PP-OCRv5 识别词典: {_required_jp_dict}。'
            '请确保 ppocrv5_dict.txt 存在于 models/ocr/ 后再打包（或设置 FOXO_ALLOW_MISSING_OCR_MODEL=1 跳过检查）。'
        )

if os.path.isdir(_ocr_model_root):
    _ocr_rel_dir = os.path.join('models', 'ocr')
    for _fname in sorted(os.listdir(_ocr_model_root)):
        _fpath = os.path.join(_ocr_model_root, _fname)
        if not os.path.isfile(_fpath):
            continue
        _lower = _fname.lower()
        if _lower.endswith('.tmp'):
            continue
        if _lower.endswith(('.onnx', '.txt')):
            ocr_model_files.append((_fpath, _ocr_rel_dir))

datas = [
    (os.path.join(PROJ, 'assets'), 'assets'),
    (os.path.join(PROJ, 'LICENSE'), '.'),
    (os.path.join(PROJ, 'NOTICE'), '.'),
] + data_jsons + skill_files + ocr_model_files + rapidocr_datas + onnxrt_datas

hiddenimports = [
    'rapidocr_onnxruntime',
    'rapidocr_onnxruntime.utils',
    'rapidocr_onnxruntime.rapid_ocr_api',
    'onnxruntime',
    'onnxruntime.capi',
    'PIL',
    'mss',
    'numpy',
    'cv2',
    'dxcam',
    'comtypes',
    'comtypes.client',
    'comtypes.stream',
    'winrt.runtime',
    'winrt.windows.media.ocr',
    'winrt.windows.graphics.imaging',
    'winrt.windows.storage.streams',
    'winrt.windows.globalization',
    'winrt.windows.foundation',
    'winrt.windows.foundation.collections',
    'rapidfuzz',
    'windows_capture',
] + collect_submodules('rapidocr_onnxruntime') + collect_submodules('winrt') + collect_submodules('rapidfuzz') + wgc_submods

icon_path = os.path.join(PROJ, 'assets', 'logo.png')

a = Analysis(
    [os.path.join(PROJ, 'foxo', '__main__.py')],
    pathex=[PROJ],
    binaries=onnxrt_bins + rapidfuzz_bins + wgc_bins,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'tests', 'pytest', 'matplotlib', 'tkinter',
        'torch', 'torchvision', 'tensorflow', 'tensorboard',
        'pandas', 'scipy', 'sklearn', 'sympy',
        'IPython', 'jupyter', 'notebook',
        'win32com', 'pythoncom', 'pywintypes',
        'fsspec', 'pyarrow', 'openpyxl', 'xlrd',
        # 剔除离线模型转换与未使用图像编解码依赖
        'onnx', 'onnxconverter_common', 'ml_dtypes', 'google.protobuf',
        'PIL.AvifImagePlugin', 'PIL.TiffImagePlugin',
        # 剔除未使用的重型 Qt 模块，避免单文件 exe 膨胀上百 MB
        'PySide6.QtWebEngineCore',
        'PySide6.QtWebEngineWidgets',
        'PySide6.QtWebEngineQuick',
        'PySide6.QtWebChannel',
        'PySide6.QtPdf',
        'PySide6.QtPdfWidgets',
        'PySide6.Qt3DCore',
        'PySide6.Qt3DRender',
        'PySide6.Qt3DInput',
        'PySide6.Qt3DLogic',
        'PySide6.Qt3DExtras',
        'PySide6.Qt3DAnimation',
        'PySide6.QtQuick',
        'PySide6.QtQuickWidgets',
        'PySide6.QtQuickControls2',
        'PySide6.QtQml',
        'PySide6.QtMultimedia',
        'PySide6.QtMultimediaWidgets',
        'PySide6.QtCharts',
        'PySide6.QtDataVisualization',
        'PySide6.QtGraphs',
        'PySide6.QtBluetooth',
        'PySide6.QtNfc',
        'PySide6.QtPositioning',
        'PySide6.QtLocation',
        'PySide6.QtSensors',
        'PySide6.QtSerialPort',
        'PySide6.QtSerialBus',
        'PySide6.QtSql',
        'PySide6.QtTest',
        'PySide6.QtWebSockets',
        'PySide6.QtDesigner',
        'PySide6.QtHelp',
        'PySide6.QtOpenGL',
        'PySide6.QtOpenGLWidgets',
        'PySide6.QtNetwork',
        'PySide6.QtPrintSupport',
        'PySide6.QtRemoteObjects',
        'PySide6.QtScxml',
        'PySide6.QtStateMachine',
        'PySide6.QtTextToSpeech',
    ],
    noarchive=False,
)

# 剔除由 hook 传递拉入但运行时未使用的重型二进制（约减重 80~100 MB 原始体积）
_EXCLUDED_BINARY_PREFIXES = (
    'opencv_videoio_ffmpeg',
    'qt6quick',
    'qt6qml',
    'qt6pdf',
    'qt6opengl',
    'qt6network',
    'qt6virtualkeyboard',
    '_avif',
)
_EXCLUDED_BINARY_NAMES = {
    'opengl32sw.dll',
    'qpdf.dll',
    'qdirect2d.dll',
    'qtiff.dll',
}


def _should_exclude_binary(entry_name: str) -> bool:
    base = os.path.basename(entry_name).lower()
    if base in _EXCLUDED_BINARY_NAMES:
        return True
    return any(base.startswith(prefix) for prefix in _EXCLUDED_BINARY_PREFIXES)


a.binaries = [b for b in a.binaries if not _should_exclude_binary(b[0])]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Foxo',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    uac_admin=True,
    icon=icon_path if os.path.exists(icon_path) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Foxo',
)
