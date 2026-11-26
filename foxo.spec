# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Foxo v0.1.0 (单文件 Foxo.exe)"""

import os
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

PROJ = os.path.abspath('.')

rapidocr_datas = collect_data_files('rapidocr_onnxruntime')
onnxrt_datas = collect_data_files('onnxruntime')
onnxrt_bins = collect_dynamic_libs('onnxruntime')

# 仅收集 data/ 下的种子 JSON（词典与词库包），严禁把本地 translate_cache.db* 打包进发行版 exe
data_jsons = []
_data_root = os.path.join(PROJ, 'data')
if os.path.isdir(_data_root):
    for _root, _dirs, _files in os.walk(_data_root):
        _rel_dir = os.path.relpath(_root, PROJ)
        for _fname in _files:
            if _fname.endswith('.json'):
                data_jsons.append((os.path.join(_root, _fname), _rel_dir))

datas = [
    (os.path.join(PROJ, 'assets'), 'assets'),
] + data_jsons + rapidocr_datas + onnxrt_datas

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
] + collect_submodules('rapidocr_onnxruntime') + collect_submodules('winrt')

icon_path = os.path.join(PROJ, 'assets', 'logo.png')

a = Analysis(
    [os.path.join(PROJ, 'foxo', '__main__.py')],
    pathex=[PROJ],
    binaries=onnxrt_bins,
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

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Foxo',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    icon=icon_path if os.path.exists(icon_path) else None,
)
