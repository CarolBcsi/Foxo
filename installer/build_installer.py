"""Build Foxo (--onedir) and package into the warm-porcelain WPF LZMS installer dist/Foxo-Setup.exe."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import ctypes
import hashlib
import io
import os
import re
import struct
import subprocess
import sys
import time

from PIL import Image

PROJ_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALLER_SRC_DIR = os.path.join(PROJ_ROOT, 'installer', 'src')
BUILD_DIR = os.path.join(PROJ_ROOT, 'build', 'installer')
DIST_APP_DIR = os.path.join(PROJ_ROOT, 'dist', 'Foxo')
DIST_SETUP_EXE = os.path.join(PROJ_ROOT, 'dist', 'Foxo-Setup.exe')

COMPRESS_ALGORITHM_LZMS = 5
SOLID_CHUNK_BYTES = 24 * 1024 * 1024
PKG_MAGIC = b'FOXO_PKG1'
LZMS_MAGIC = b'FOXO_LZMS1'
TRAILER_MAGIC = b'FOXOSFX1'

_BANNED_REL_PATTERNS = (
    'translate_cache.db',
    'config.json',
    '.log',
    'logs/',
    '.env',
    'opencv_videoio_ffmpeg',
    'opengl32sw.dll',
)


def read_app_version() -> str:
    init_path = os.path.join(PROJ_ROOT, 'foxo', '__init__.py')
    with open(init_path, 'r', encoding='utf-8') as f:
        text = f.read()
    m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)['\"]", text)
    if not m:
        raise RuntimeError(f'无法从 {init_path} 解析 __version__')
    return m.group(1).strip()


def find_csc_and_framework() -> tuple[str, str]:
    candidates = (
        r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319',
        r'C:\Windows\Microsoft.NET\Framework\v4.0.30319',
    )
    for fw_dir in candidates:
        csc = os.path.join(fw_dir, 'csc.exe')
        wpf = os.path.join(fw_dir, 'WPF', 'PresentationFramework.dll')
        if os.path.isfile(csc) and os.path.isfile(wpf):
            return csc, fw_dir
    raise FileNotFoundError('未找到 .NET Framework 4.x csc.exe 或 WPF 程序集')


def generate_ico(png_path: str, ico_path: str):
    os.makedirs(os.path.dirname(ico_path), exist_ok=True)
    with Image.open(png_path) as img:
        rgba = img.convert('RGBA')
        sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
        rgba.save(ico_path, format='ICO', sizes=sizes)


def run_pyinstaller():
    pyinstaller_exe = os.path.join(PROJ_ROOT, '.venv', 'Scripts', 'pyinstaller.exe')
    if not os.path.isfile(pyinstaller_exe):
        pyinstaller_exe = 'pyinstaller'
    cmd = [pyinstaller_exe, os.path.join(PROJ_ROOT, 'foxo.spec'), '--clean', '--noconfirm']
    print('[Build] 执行 PyInstaller (--onedir)...')
    subprocess.run(cmd, cwd=PROJ_ROOT, check=True)


def collect_app_files(app_dir: str) -> list[tuple[str, str, int, int]]:
    foxo_exe = os.path.join(app_dir, 'Foxo.exe')
    if not os.path.isfile(foxo_exe):
        raise FileNotFoundError(f'未找到 {foxo_exe}，请先执行 PyInstaller 打包')

    entries = []
    for root, _dirs, files in os.walk(app_dir):
        for fname in files:
            full = os.path.join(root, fname)
            rel = os.path.relpath(full, app_dir).replace('\\', '/')
            rel_lower = rel.lower()
            for banned in _BANNED_REL_PATTERNS:
                if banned in rel_lower:
                    raise RuntimeError(f'检测到不应打入安装包的敏感或冗余文件: {rel}')
            st = os.stat(full)
            entries.append((rel, full, int(st.st_size), int(st.st_mtime)))

    # 按扩展名与路径排序，让相似 DLL/PYD/JSON 紧邻存放以显著提升 LZMS 固实压缩率
    entries.sort(key=lambda item: (os.path.splitext(item[0])[1].lower(), item[0].lower()))
    return entries


def write_version_info_cs(out_path: str, version: str, required_disk_bytes: int, file_count: int):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    content = (
        'namespace FoxoSetup\n'
        '{\n'
        '    internal static class VersionInfo\n'
        '    {\n'
        f'        public const string AppVersion = "{version}";\n'
        f'        public const long RequiredDiskBytes = {required_disk_bytes}L;\n'
        f'        public const int FileCount = {file_count};\n'
        '    }\n'
        '}\n'
    )
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(content)


def compile_wpf_stub(csc_path: str, fw_dir: str, ico_path: str, version_cs: str, out_exe: str):
    wpf_dir = os.path.join(fw_dir, 'WPF')
    manifest_path = os.path.join(INSTALLER_SRC_DIR, 'app.manifest')
    cs_files = sorted(
        os.path.join(INSTALLER_SRC_DIR, name)
        for name in os.listdir(INSTALLER_SRC_DIR)
        if name.lower().endswith('.cs')
    )
    cs_files.append(version_cs)

    cmd = [
        csc_path,
        '/nologo',
        '/target:winexe',
        '/platform:x64',
        '/optimize+',
        '/utf8output',
        f'/out:{out_exe}',
        f'/win32icon:{ico_path}',
        f'/win32manifest:{manifest_path}',
        f'/r:{os.path.join(fw_dir, "System.dll")}',
        f'/r:{os.path.join(fw_dir, "System.Core.dll")}',
        f'/r:{os.path.join(fw_dir, "System.Xaml.dll")}',
        f'/r:{os.path.join(wpf_dir, "WindowsBase.dll")}',
        f'/r:{os.path.join(wpf_dir, "PresentationCore.dll")}',
        f'/r:{os.path.join(wpf_dir, "PresentationFramework.dll")}',
    ] + cs_files

    print('[Build] 编译 Foxo 暖瓷 WPF 安装器外壳...')
    res = subprocess.run(cmd, cwd=PROJ_ROOT, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout)
        print(res.stderr)
        raise RuntimeError(f'csc.exe 编译失败（退出码 {res.returncode}）')


def _compress_lzms_chunk(raw_chunk: bytes) -> bytes:
    cab = ctypes.WinDLL('Cabinet.dll')
    handle = ctypes.c_void_p()
    if not cab.CreateCompressor(COMPRESS_ALGORITHM_LZMS, None, ctypes.byref(handle)):
        raise OSError('Cabinet.dll CreateCompressor(LZMS) 失败')
    try:
        need = ctypes.c_size_t(0)
        cab.Compress(handle, raw_chunk, len(raw_chunk), None, 0, ctypes.byref(need))
        if need.value <= 0:
            raise OSError('Cabinet.dll Compress 查询缓冲区长度失败')
        out_buf = (ctypes.c_ubyte * need.value)()
        out_len = ctypes.c_size_t(0)
        ok = cab.Compress(handle, raw_chunk, len(raw_chunk), out_buf, need.value, ctypes.byref(out_len))
        if not ok:
            raise OSError('Cabinet.dll Compress(LZMS) 失败')
        return bytes(out_buf[:out_len.value])
    finally:
        cab.CloseCompressor(handle)


def build_pkg_chunks(entries: list[tuple[str, str, int, int]]) -> tuple[list[bytes], int, int]:
    total_file_bytes = sum(e[2] for e in entries)
    chunks = []
    cur = io.BytesIO()
    logical_total = 0

    def _append(data: bytes):
        nonlocal cur, logical_total
        mv = memoryview(data)
        pos = 0
        n = len(mv)
        while pos < n:
            space = SOLID_CHUNK_BYTES - cur.tell()
            take = min(space, n - pos)
            cur.write(mv[pos:pos + take])
            pos += take
            logical_total += take
            if cur.tell() >= SOLID_CHUNK_BYTES:
                chunks.append(cur.getvalue())
                cur = io.BytesIO()

    _append(PKG_MAGIC)
    _append(struct.pack('<IQ', len(entries), total_file_bytes))

    for rel, full, size, mtime in entries:
        rel_bytes = rel.encode('utf-8')
        _append(struct.pack('<H', len(rel_bytes)))
        _append(rel_bytes)
        _append(struct.pack('<QQ', size, max(0, mtime)))
        with open(full, 'rb') as f:
            while True:
                blk = f.read(262144)
                if not blk:
                    break
                _append(blk)

    if cur.tell() > 0:
        chunks.append(cur.getvalue())

    return chunks, logical_total, total_file_bytes


def assemble_installer(stub_exe: str, entries: list[tuple[str, str, int, int]], out_setup_exe: str):
    print(f'[Build] 打包 {len(entries)} 个文件并执行多线程 LZMS 固实压缩...')
    raw_chunks, logical_total, total_file_bytes = build_pkg_chunks(entries)
    workers = max(1, min(4, os.cpu_count() or 2))
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        compressed_chunks = list(pool.map(_compress_lzms_chunk, raw_chunks))
    dt = time.perf_counter() - t0
    print(f'[Build] LZMS 压缩完成：{len(raw_chunks)} 个 24MB 固实块，耗时 {dt:.1f}s')

    with open(stub_exe, 'rb') as sf:
        stub_bytes = sf.read()
    payload_offset = len(stub_bytes)

    os.makedirs(os.path.dirname(out_setup_exe), exist_ok=True)
    sha = hashlib.sha256()
    payload_comp_size = 0

    with open(out_setup_exe, 'wb') as out_f:
        out_f.write(stub_bytes)

        hdr = LZMS_MAGIC + struct.pack('<I', len(compressed_chunks))
        out_f.write(hdr)
        sha.update(hdr)
        payload_comp_size += len(hdr)

        for raw_c, comp_c in zip(raw_chunks, compressed_chunks):
            ch_hdr = struct.pack('<II', len(comp_c), len(raw_c))
            out_f.write(ch_hdr)
            out_f.write(comp_c)
            sha.update(ch_hdr)
            sha.update(comp_c)
            payload_comp_size += len(ch_hdr) + len(comp_c)

        trailer = struct.pack('<QQQ', payload_offset, payload_comp_size, logical_total) + sha.digest() + TRAILER_MAGIC
        assert len(trailer) == 64
        out_f.write(trailer)

    final_size = os.path.getsize(out_setup_exe)
    ratio = (final_size / total_file_bytes * 100.0) if total_file_bytes > 0 else 0.0
    print(
        f'[Build] 输出安装程序: {out_setup_exe}\n'
        f'        原始目录体积: {total_file_bytes / (1024 * 1024):.2f} MB ({len(entries)} 个文件)\n'
        f'        安装包体积:   {final_size / (1024 * 1024):.2f} MB (压缩后占比 {ratio:.1f}%)\n'
        f'        外壳体积:     {payload_offset / 1024:.1f} KB'
    )


def main():
    parser = argparse.ArgumentParser(description='构建 Foxo Windows 安装程序 (dist/Foxo-Setup.exe)')
    parser.add_argument('--skip-pyinstaller', action='store_true', help='跳过 PyInstaller，直接复用现有 dist/Foxo 目录')
    args = parser.parse_args()

    t_start = time.perf_counter()
    version = read_app_version()
    print(f'[Build] 开始构建 Foxo v{version} 安装程序')

    if not args.skip_pyinstaller:
        run_pyinstaller()

    entries = collect_app_files(DIST_APP_DIR)
    total_file_bytes = sum(e[2] for e in entries)

    os.makedirs(BUILD_DIR, exist_ok=True)
    ico_path = os.path.join(BUILD_DIR, 'foxo.ico')
    generate_ico(os.path.join(PROJ_ROOT, 'assets', 'logo.png'), ico_path)

    version_cs = os.path.join(BUILD_DIR, 'VersionInfo.g.cs')
    write_version_info_cs(version_cs, version, total_file_bytes + 20 * 1024 * 1024, len(entries))

    csc_path, fw_dir = find_csc_and_framework()
    stub_exe = os.path.join(BUILD_DIR, 'FoxoSetupStub.exe')
    compile_wpf_stub(csc_path, fw_dir, ico_path, version_cs, stub_exe)

    assemble_installer(stub_exe, entries, DIST_SETUP_EXE)
    print(f'[Build] 全部完成，总耗时 {time.perf_counter() - t_start:.1f}s')


if __name__ == '__main__':
    main()
