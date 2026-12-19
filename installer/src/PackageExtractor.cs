using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using Microsoft.Win32;

namespace FoxoSetup
{
    internal sealed class PayloadTrailer
    {
        public long PayloadOffset;
        public long CompressedSize;
        public long UncompressedSize;
        public byte[] Sha256;
    }

    internal sealed class InstallOptions
    {
        public string TargetDir;
        public bool CreateDesktopShortcut = true;
        public bool CreateStartMenuShortcut = true;
        public bool MigrateLegacyUserData = false;
        public string LegacySourceDir;
        public int WaitPid = 0;
        public bool ForceCloseTarget = true;
    }

    internal static class PackageExtractor
    {
        public const int TrailerSize = 64;
        private static readonly byte[] TrailerMagic = Encoding.ASCII.GetBytes("FOXOSFX1");
        private static readonly byte[] LzmsMagic = Encoding.ASCII.GetBytes("FOXO_LZMS1");
        private static readonly byte[] PkgMagic = Encoding.ASCII.GetBytes("FOXO_PKG1");
        public const string UninstallRegSubKey = @"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Foxo";
        public const string ManifestFileName = "install_manifest.txt";
        public const string UninstallExeName = "Uninstall.exe";

        public static string GetSelfExePath()
        {
            return Process.GetCurrentProcess().MainModule.FileName;
        }

        public static PayloadTrailer TryReadTrailer(string exePath)
        {
            if (string.IsNullOrEmpty(exePath) || !File.Exists(exePath))
            {
                return null;
            }
            FileInfo fi = new FileInfo(exePath);
            if (fi.Length < TrailerSize)
            {
                return null;
            }
            byte[] buf = new byte[TrailerSize];
            using (FileStream fs = new FileStream(exePath, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                fs.Seek(-TrailerSize, SeekOrigin.End);
                ReadExact(fs, buf, 0, TrailerSize);
            }
            for (int i = 0; i < TrailerMagic.Length; i++)
            {
                if (buf[56 + i] != TrailerMagic[i])
                {
                    return null;
                }
            }
            long payloadOffset = BitConverter.ToInt64(buf, 0);
            long compSize = BitConverter.ToInt64(buf, 8);
            long uncompSize = BitConverter.ToInt64(buf, 16);
            if (payloadOffset <= 0 || compSize <= 0 || uncompSize <= 0 || payloadOffset + compSize + TrailerSize > fi.Length)
            {
                return null;
            }
            byte[] hash = new byte[32];
            Buffer.BlockCopy(buf, 24, hash, 0, 32);
            return new PayloadTrailer
            {
                PayloadOffset = payloadOffset,
                CompressedSize = compSize,
                UncompressedSize = uncompSize,
                Sha256 = hash
            };
        }

        public static bool HasEmbeddedPayload(string exePath)
        {
            return TryReadTrailer(exePath) != null;
        }

        public static bool DetectLegacySingleFileMigration(string selfExePath)
        {
            if (string.IsNullOrEmpty(selfExePath))
            {
                return false;
            }
            string name = Path.GetFileName(selfExePath);
            return string.Equals(name, "Foxo.exe", StringComparison.OrdinalIgnoreCase) && HasEmbeddedPayload(selfExePath);
        }

        public static string ReadPreviousInstallDir()
        {
            foreach (RegistryKey hive in new[] { Registry.LocalMachine, Registry.CurrentUser })
            {
                try
                {
                    using (RegistryKey key = hive.OpenSubKey(UninstallRegSubKey, false))
                    {
                        if (key != null)
                        {
                            string loc = key.GetValue("InstallLocation") as string;
                            if (!string.IsNullOrWhiteSpace(loc))
                            {
                                return loc.Trim().TrimEnd('\\');
                            }
                        }
                    }
                }
                catch
                {
                }
            }
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Foxo");
        }

        public static bool IsSameDirectory(string a, string b)
        {
            if (string.IsNullOrWhiteSpace(a) || string.IsNullOrWhiteSpace(b))
            {
                return false;
            }
            try
            {
                string pa = Path.GetFullPath(a).TrimEnd('\\', '/');
                string pb = Path.GetFullPath(b).TrimEnd('\\', '/');
                return string.Equals(pa, pb, StringComparison.OrdinalIgnoreCase);
            }
            catch
            {
                return false;
            }
        }

        public static string NormalizeDirPath(string rawPath)
        {
            if (string.IsNullOrWhiteSpace(rawPath)) return "";
            string full = Path.GetFullPath(rawPath.Trim());
            string root = Path.GetPathRoot(full) ?? "";
            if (!string.IsNullOrEmpty(root) &&
                string.Equals(full.TrimEnd('\\', '/'), root.TrimEnd('\\', '/'), StringComparison.OrdinalIgnoreCase))
            {
                return root;
            }
            return full.TrimEnd('\\', '/');
        }

        public static bool IsUnsafeTargetDir(string targetPath, out string reason)
        {
            reason = null;
            if (string.IsNullOrWhiteSpace(targetPath))
            {
                reason = "安装路径不能为空";
                return true;
            }
            string rawTrim = targetPath.Trim();
            if (rawTrim.Length == 2 && char.IsLetter(rawTrim[0]) && rawTrim[1] == ':')
            {
                reason = "不能直接安装到磁盘根目录，请选择单独子目录（例如 D:\\Foxo）";
                return true;
            }
            string full;
            try
            {
                full = NormalizeDirPath(rawTrim);
            }
            catch
            {
                reason = "路径包含非法字符，请重新选择目录";
                return true;
            }
            string fullClean = full.TrimEnd('\\', '/');
            string root = (Path.GetPathRoot(full) ?? "").TrimEnd('\\', '/');
            if (string.Equals(fullClean, root, StringComparison.OrdinalIgnoreCase))
            {
                reason = "不能直接安装到磁盘根目录，请选择单独子目录（例如 D:\\Foxo）";
                return true;
            }
            string winDir = (Environment.GetFolderPath(Environment.SpecialFolder.Windows) ?? "").TrimEnd('\\', '/');
            if (!string.IsNullOrEmpty(winDir) &&
                (string.Equals(fullClean, winDir, StringComparison.OrdinalIgnoreCase) ||
                 fullClean.StartsWith(winDir + "\\", StringComparison.OrdinalIgnoreCase)))
            {
                reason = "不能安装到 Windows 系统目录内，请选择其他目录";
                return true;
            }
            Environment.SpecialFolder[] blockedExact = new[]
            {
                Environment.SpecialFolder.ProgramFiles,
                Environment.SpecialFolder.ProgramFilesX86,
                Environment.SpecialFolder.CommonProgramFiles,
                Environment.SpecialFolder.CommonProgramFilesX86,
                Environment.SpecialFolder.UserProfile,
                Environment.SpecialFolder.DesktopDirectory,
                Environment.SpecialFolder.CommonDesktopDirectory,
                Environment.SpecialFolder.ApplicationData,
                Environment.SpecialFolder.LocalApplicationData,
            };
            foreach (Environment.SpecialFolder sf in blockedExact)
            {
                string p = (Environment.GetFolderPath(sf) ?? "").TrimEnd('\\', '/');
                if (!string.IsNullOrEmpty(p) && string.Equals(fullClean, p, StringComparison.OrdinalIgnoreCase))
                {
                    reason = "不能直接安装到系统公共目录根部，请指定 Foxo 子文件夹";
                    return true;
                }
            }
            return false;
        }

        public static long GetAvailableDiskBytes(string targetPath)
        {
            try
            {
                string root = Path.GetPathRoot(Path.GetFullPath(targetPath));
                if (string.IsNullOrEmpty(root))
                {
                    return -1;
                }
                DriveInfo di = new DriveInfo(root);
                return di.IsReady ? di.AvailableFreeSpace : -1;
            }
            catch
            {
                return -1;
            }
        }

        public static string FormatBytes(long bytes)
        {
            if (bytes < 0) return "未知";
            double mb = bytes / (1024.0 * 1024.0);
            if (mb >= 1024.0)
            {
                return string.Format("{0:F2} GB", mb / 1024.0);
            }
            return string.Format("{0:F1} MB", mb);
        }

        public static void VerifyPayloadSha256(
            string exePath,
            PayloadTrailer trailer,
            Action<double> onProgress,
            CancellationToken ct)
        {
            using (FileStream fs = new FileStream(exePath, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (SHA256 sha = SHA256.Create())
            {
                fs.Seek(trailer.PayloadOffset, SeekOrigin.Begin);
                byte[] buffer = new byte[262144];
                long remaining = trailer.CompressedSize;
                long processed = 0;
                while (remaining > 0)
                {
                    ct.ThrowIfCancellationRequested();
                    int toRead = (int)Math.Min(buffer.Length, remaining);
                    int read = fs.Read(buffer, 0, toRead);
                    if (read <= 0)
                    {
                        throw new EndOfStreamException("安装包数据不完整，请重新下载");
                    }
                    sha.TransformBlock(buffer, 0, read, null, 0);
                    remaining -= read;
                    processed += read;
                    if (onProgress != null && trailer.CompressedSize > 0)
                    {
                        onProgress((double)processed / trailer.CompressedSize);
                    }
                }
                sha.TransformFinalBlock(new byte[0], 0, 0);
                byte[] actual = sha.Hash;
                if (actual == null || actual.Length != trailer.Sha256.Length)
                {
                    throw new InvalidOperationException("安装包校验失败");
                }
                for (int i = 0; i < actual.Length; i++)
                {
                    if (actual[i] != trailer.Sha256[i])
                    {
                        throw new InvalidOperationException("安装包完整性校验失败（SHA-256 不匹配），请重新下载");
                    }
                }
            }
        }

        public static void WaitForProcessExit(
            int waitPid,
            string targetDir,
            bool forceClose,
            Action<string> onStatus,
            CancellationToken ct)
        {
            int selfPid = Process.GetCurrentProcess().Id;
            if (waitPid > 0 && waitPid != selfPid)
            {
                if (onStatus != null) onStatus("正在等待旧版 Foxo 退出...");
                try
                {
                    using (Process p = Process.GetProcessById(waitPid))
                    {
                        for (int i = 0; i < 60 && !p.HasExited; i++)
                        {
                            ct.ThrowIfCancellationRequested();
                            Thread.Sleep(250);
                        }
                        if (!p.HasExited && forceClose)
                        {
                            try { p.Kill(); p.WaitForExit(3000); } catch { }
                        }
                    }
                }
                catch
                {
                }
            }

            if (string.IsNullOrWhiteSpace(targetDir))
            {
                return;
            }
            string fullTarget = Path.GetFullPath(targetDir).TrimEnd('\\') + "\\";
            for (int attempt = 0; attempt < 24; attempt++)
            {
                ct.ThrowIfCancellationRequested();
                List<Process> matching = new List<Process>();
                foreach (Process proc in Process.GetProcessesByName("Foxo"))
                {
                    if (proc.Id == selfPid) continue;
                    try
                    {
                        string modPath = proc.MainModule != null ? proc.MainModule.FileName : null;
                        if (!string.IsNullOrEmpty(modPath) &&
                            modPath.StartsWith(fullTarget, StringComparison.OrdinalIgnoreCase))
                        {
                            matching.Add(proc);
                        }
                    }
                    catch
                    {
                    }
                }
                if (matching.Count == 0)
                {
                    return;
                }
                if (onStatus != null) onStatus("正在关闭运行中的 Foxo 进程...");
                if (attempt == 0)
                {
                    foreach (Process p in matching)
                    {
                        try { p.CloseMainWindow(); } catch { }
                    }
                }
                if (attempt >= 12 && forceClose)
                {
                    foreach (Process p in matching)
                    {
                        try { if (!p.HasExited) p.Kill(); } catch { }
                    }
                }
                Thread.Sleep(300);
            }
        }

        public static void Install(
            string selfExePath,
            PayloadTrailer trailer,
            InstallOptions options,
            Action<double, string, long, long> onProgress,
            Action<string> onStatus,
            CancellationToken ct)
        {
            string unsafeReason;
            if (IsUnsafeTargetDir(options.TargetDir, out unsafeReason))
            {
                throw new InvalidOperationException(unsafeReason ?? "安装目录不安全");
            }
            string targetDir = NormalizeDirPath(options.TargetDir);
            Directory.CreateDirectory(targetDir);

            // 1. Verify integrity (0% -> 10%)
            if (onStatus != null) onStatus("正在验证安装包完整性...");
            VerifyPayloadSha256(selfExePath, trailer, p =>
            {
                if (onProgress != null) onProgress(p * 0.10, "校验安装包数据...", 0, trailer.UncompressedSize);
            }, ct);

            // 2. Wait for old Foxo process (10% -> 12%)
            WaitForProcessExit(options.WaitPid, targetDir, options.ForceCloseTarget, onStatus, ct);
            if (onProgress != null) onProgress(0.12, "准备写入文件...", 0, trailer.UncompressedSize);

            // 3. Read previous manifest if upgrading
            HashSet<string> oldManifestFiles = ReadManifestFiles(targetDir);

            // 4. Stream-decompress FOXO_LZMS1 -> FOXO_PKG1 (12% -> 92%)
            if (onStatus != null) onStatus(string.Format("正在安装 Foxo v{0}...", VersionInfo.AppVersion));
            List<string> newManifestFiles = new List<string>();
            using (FileStream fs = new FileStream(selfExePath, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (LzmsDecompressor decomp = new LzmsDecompressor())
            {
                fs.Seek(trailer.PayloadOffset, SeekOrigin.Begin);
                byte[] magicBuf = new byte[LzmsMagic.Length];
                ReadExact(fs, magicBuf, 0, magicBuf.Length);
                for (int i = 0; i < LzmsMagic.Length; i++)
                {
                    if (magicBuf[i] != LzmsMagic[i])
                    {
                        throw new InvalidOperationException("安装包压缩头无效");
                    }
                }
                byte[] countBuf = new byte[4];
                ReadExact(fs, countBuf, 0, 4);
                uint chunkCount = BitConverter.ToUInt32(countBuf, 0);

                using (PackageExtractWriter writer = new PackageExtractWriter(
                    targetDir,
                    newManifestFiles,
                    (written, total, relPath) =>
                    {
                        double ratio = total > 0 ? Math.Min(1.0, (double)written / total) : 0.0;
                        if (onProgress != null)
                        {
                            onProgress(0.12 + ratio * 0.80, relPath, written, total);
                        }
                    }))
                {
                    byte[] hdr = new byte[8];
                    for (uint c = 0; c < chunkCount; c++)
                    {
                        ct.ThrowIfCancellationRequested();
                        ReadExact(fs, hdr, 0, 8);
                        int compLen = (int)BitConverter.ToUInt32(hdr, 0);
                        int uncompLen = (int)BitConverter.ToUInt32(hdr, 4);
                        byte[] compBytes = new byte[compLen];
                        ReadExact(fs, compBytes, 0, compLen);
                        byte[] rawChunk = decomp.DecompressBlock(compBytes, uncompLen);
                        writer.Feed(rawChunk, 0, rawChunk.Length);
                    }
                    writer.Complete();
                }
            }

            // 5. Remove obsolete files from previous install (never touching user files)
            if (onStatus != null) onStatus("正在清理旧版本残留文件...");
            HashSet<string> newFileSet = new HashSet<string>(newManifestFiles, StringComparer.OrdinalIgnoreCase);
            foreach (string oldRel in oldManifestFiles)
            {
                if (!newFileSet.Contains(oldRel))
                {
                    string oldFull = Path.Combine(targetDir, oldRel.Replace('/', '\\'));
                    try
                    {
                        if (File.Exists(oldFull))
                        {
                            File.Delete(oldFull);
                        }
                    }
                    catch
                    {
                    }
                }
            }

            // 6. Optional legacy single-file data migration
            if (options.MigrateLegacyUserData &&
                !string.IsNullOrWhiteSpace(options.LegacySourceDir) &&
                !IsSameDirectory(options.LegacySourceDir, targetDir))
            {
                if (onStatus != null) onStatus("正在迁移旧版本配置与词库...");
                MigrateLegacyUserFiles(options.LegacySourceDir, targetDir);
            }

            // 7. Write lightweight Uninstall.exe (stub bytes [0..payloadOffset))
            if (onStatus != null) onStatus("正在写入卸载程序与快捷方式...");
            if (onProgress != null) onProgress(0.95, "创建卸载程序与快捷方式...", trailer.UncompressedSize, trailer.UncompressedSize);
            string uninstallPath = Path.Combine(targetDir, UninstallExeName);
            WriteStubOnly(selfExePath, trailer.PayloadOffset, uninstallPath);

            // 8. Create shortcuts
            List<string> createdShortcuts = new List<string>();
            string foxoExe = Path.Combine(targetDir, "Foxo.exe");
            if (options.CreateDesktopShortcut)
            {
                string desktopDir = Environment.GetFolderPath(Environment.SpecialFolder.CommonDesktopDirectory);
                if (!TryCreateShortcutSafe(desktopDir, "Foxo.lnk", foxoExe, targetDir, "Foxo 游戏实时原地覆盖翻译", "", createdShortcuts))
                {
                    string userDesktop = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);
                    TryCreateShortcutSafe(userDesktop, "Foxo.lnk", foxoExe, targetDir, "Foxo 游戏实时原地覆盖翻译", "", createdShortcuts);
                }
            }
            if (options.CreateStartMenuShortcut)
            {
                string programsDir = Environment.GetFolderPath(Environment.SpecialFolder.CommonPrograms);
                string folder = !string.IsNullOrEmpty(programsDir) ? Path.Combine(programsDir, "Foxo") : null;
                if (!TryCreateShortcutSafe(folder, "Foxo.lnk", foxoExe, targetDir, "Foxo 游戏实时原地覆盖翻译", "", createdShortcuts))
                {
                    string userPrograms = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
                    folder = !string.IsNullOrEmpty(userPrograms) ? Path.Combine(userPrograms, "Foxo") : null;
                    TryCreateShortcutSafe(folder, "Foxo.lnk", foxoExe, targetDir, "Foxo 游戏实时原地覆盖翻译", "", createdShortcuts);
                }
                TryCreateShortcutSafe(folder, "卸载 Foxo.lnk", uninstallPath, targetDir, "卸载 Foxo", "/UNINSTALL", createdShortcuts);
            }

            // 9. Write install_manifest.txt
            WriteManifest(targetDir, newManifestFiles, createdShortcuts);

            // 10. Register Windows Uninstall entry
            RegisterUninstallEntry(targetDir, foxoExe, uninstallPath, trailer.UncompressedSize);

            if (onProgress != null) onProgress(1.0, "安装完成", trailer.UncompressedSize, trailer.UncompressedSize);
            if (onStatus != null) onStatus("安装完成");
        }

        public static void Uninstall(
            string installDir,
            bool removeUserData,
            Action<double, string> onProgress,
            Action<string> onStatus)
        {
            string unsafeReason;
            if (IsUnsafeTargetDir(installDir, out unsafeReason))
            {
                throw new InvalidOperationException(unsafeReason ?? "卸载目录不安全");
            }
            string targetDir = NormalizeDirPath(installDir);
            if (onStatus != null) onStatus("正在停止运行中的 Foxo...");
            WaitForProcessExit(0, targetDir, true, onStatus, CancellationToken.None);

            List<string> manifestFiles;
            List<string> manifestShortcuts;
            ReadManifestAll(targetDir, out manifestFiles, out manifestShortcuts);

            if (onStatus != null) onStatus("正在移除快捷方式...");
            if (onProgress != null) onProgress(0.15, "移除快捷方式...");
            HashSet<string> shortcutDirsToClean = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (string lnk in manifestShortcuts)
            {
                TryDeleteFile(lnk);
                string parent = Path.GetDirectoryName(lnk);
                if (!string.IsNullOrEmpty(parent) && parent.EndsWith("\\Foxo", StringComparison.OrdinalIgnoreCase))
                {
                    shortcutDirsToClean.Add(parent);
                }
            }
            // Fallback standard shortcut locations
            string commonDesktop = Environment.GetFolderPath(Environment.SpecialFolder.CommonDesktopDirectory);
            if (!string.IsNullOrEmpty(commonDesktop)) TryDeleteFile(Path.Combine(commonDesktop, "Foxo.lnk"));
            string commonProgramsFoxo = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonPrograms), "Foxo");
            if (Directory.Exists(commonProgramsFoxo))
            {
                TryDeleteFile(Path.Combine(commonProgramsFoxo, "Foxo.lnk"));
                TryDeleteFile(Path.Combine(commonProgramsFoxo, "卸载 Foxo.lnk"));
                shortcutDirsToClean.Add(commonProgramsFoxo);
            }
            foreach (string d in shortcutDirsToClean)
            {
                TryDeleteEmptyDir(d);
            }

            if (onStatus != null) onStatus("正在删除程序文件...");
            int total = Math.Max(1, manifestFiles.Count);
            for (int i = 0; i < manifestFiles.Count; i++)
            {
                string rel = manifestFiles[i];
                string full = Path.Combine(targetDir, rel.Replace('/', '\\'));
                TryDeleteFile(full);
                if (i % 16 == 0 || i == manifestFiles.Count - 1)
                {
                    if (onProgress != null) onProgress(0.15 + 0.65 * ((double)(i + 1) / total), rel);
                }
            }
            // Also clean _internal directory if manifest was missing
            string internalDir = Path.Combine(targetDir, "_internal");
            if (Directory.Exists(internalDir))
            {
                TryDeleteDirectoryRecursive(internalDir);
            }
            TryDeleteFile(Path.Combine(targetDir, "Foxo.exe"));
            TryDeleteFile(Path.Combine(targetDir, ManifestFileName));

            if (removeUserData)
            {
                if (onStatus != null) onStatus("正在清理个人配置、词库与缓存...");
                if (onProgress != null) onProgress(0.85, "清理用户数据...");
                TryDeleteFile(Path.Combine(targetDir, "config.json"));
                TryDeleteDirectoryRecursive(Path.Combine(targetDir, "data"));
                TryDeleteDirectoryRecursive(Path.Combine(targetDir, "skills"));
                TryDeleteDirectoryRecursive(Path.Combine(targetDir, "logs"));
                TryDeleteDirectoryRecursive(Path.Combine(targetDir, "models"));
                TryDeleteDirectoryRecursive(Path.Combine(targetDir, "_update"));
            }
            else
            {
                TryDeleteDirectoryRecursive(Path.Combine(targetDir, "_update"));
            }

            CleanEmptySubdirectories(targetDir);

            if (onStatus != null) onStatus("正在移除系统注册信息...");
            if (onProgress != null) onProgress(0.95, "移除卸载注册项...");
            try { Registry.LocalMachine.DeleteSubKeyTree(UninstallRegSubKey, false); } catch { }
            try { Registry.CurrentUser.DeleteSubKeyTree(UninstallRegSubKey, false); } catch { }

            if (onProgress != null) onProgress(1.0, "卸载完成");
            if (onStatus != null) onStatus("卸载完成");
        }

        public static void ScheduleSelfDelete(string installDir)
        {
            try
            {
                string unsafeReason;
                if (IsUnsafeTargetDir(installDir, out unsafeReason))
                {
                    return;
                }
                string selfExe = GetSelfExePath();
                string targetDir = NormalizeDirPath(installDir);
                string cmdArgs = string.Format(
                    "/c ping 127.0.0.1 -n 3 >NUL & del /f /q \"{0}\" >NUL 2>&1 & rd \"{1}\" >NUL 2>&1",
                    selfExe,
                    targetDir);
                ProcessStartInfo psi = new ProcessStartInfo("cmd.exe", cmdArgs)
                {
                    CreateNoWindow = true,
                    UseShellExecute = false,
                    WindowStyle = ProcessWindowStyle.Hidden
                };
                Process.Start(psi);
            }
            catch
            {
            }
        }

        public static void LaunchInstalledFoxo(string installDir)
        {
            string exePath = Path.Combine(Path.GetFullPath(installDir), "Foxo.exe");
            if (!File.Exists(exePath))
            {
                return;
            }
            ProcessStartInfo psi = new ProcessStartInfo(exePath)
            {
                WorkingDirectory = Path.GetFullPath(installDir),
                UseShellExecute = true
            };
            Process.Start(psi);
        }

        private static void WriteStubOnly(string selfExePath, long stubLength, string destPath)
        {
            using (FileStream src = new FileStream(selfExePath, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (FileStream dst = new FileStream(destPath, FileMode.Create, FileAccess.Write, FileShare.None))
            {
                byte[] buf = new byte[65536];
                long remaining = stubLength;
                while (remaining > 0)
                {
                    int toRead = (int)Math.Min(buf.Length, remaining);
                    int read = src.Read(buf, 0, toRead);
                    if (read <= 0) break;
                    dst.Write(buf, 0, read);
                    remaining -= read;
                }
            }
        }

        private static void MigrateLegacyUserFiles(string srcDir, string dstDir)
        {
            try
            {
                string srcCfg = Path.Combine(srcDir, "config.json");
                string dstCfg = Path.Combine(dstDir, "config.json");
                if (File.Exists(srcCfg) && !File.Exists(dstCfg))
                {
                    File.Copy(srcCfg, dstCfg, false);
                }
                string srcData = Path.Combine(srcDir, "data");
                string dstData = Path.Combine(dstDir, "data");
                if (Directory.Exists(srcData))
                {
                    CopyDirectoryMerge(srcData, dstData);
                }
            }
            catch
            {
            }
        }

        private static void CopyDirectoryMerge(string srcDir, string dstDir)
        {
            Directory.CreateDirectory(dstDir);
            foreach (string file in Directory.GetFiles(srcDir))
            {
                string name = Path.GetFileName(file);
                string dstFile = Path.Combine(dstDir, name);
                if (!File.Exists(dstFile))
                {
                    try { File.Copy(file, dstFile, false); } catch { }
                }
            }
            foreach (string sub in Directory.GetDirectories(srcDir))
            {
                string name = Path.GetFileName(sub);
                CopyDirectoryMerge(sub, Path.Combine(dstDir, name));
            }
        }

        private static HashSet<string> ReadManifestFiles(string targetDir)
        {
            List<string> files;
            List<string> shortcuts;
            ReadManifestAll(targetDir, out files, out shortcuts);
            return new HashSet<string>(files, StringComparer.OrdinalIgnoreCase);
        }

        private static void ReadManifestAll(string targetDir, out List<string> files, out List<string> shortcuts)
        {
            files = new List<string>();
            shortcuts = new List<string>();
            string path = Path.Combine(targetDir, ManifestFileName);
            if (!File.Exists(path)) return;
            try
            {
                foreach (string raw in File.ReadAllLines(path, Encoding.UTF8))
                {
                    string line = raw.Trim();
                    if (string.IsNullOrEmpty(line)) continue;
                    if (line.StartsWith("SHORTCUT:", StringComparison.OrdinalIgnoreCase))
                    {
                        shortcuts.Add(line.Substring("SHORTCUT:".Length).Trim());
                    }
                    else
                    {
                        files.Add(line);
                    }
                }
            }
            catch
            {
            }
        }

        private static void WriteManifest(string targetDir, List<string> files, List<string> shortcuts)
        {
            string path = Path.Combine(targetDir, ManifestFileName);
            using (StreamWriter sw = new StreamWriter(path, false, new UTF8Encoding(false)))
            {
                foreach (string f in files)
                {
                    sw.WriteLine(f);
                }
                foreach (string s in shortcuts)
                {
                    sw.WriteLine("SHORTCUT:" + s);
                }
            }
        }

        private static void RegisterUninstallEntry(string installDir, string foxoExe, string uninstallPath, long uncompBytes)
        {
            RegistryKey key = null;
            try
            {
                key = Registry.LocalMachine.CreateSubKey(UninstallRegSubKey);
            }
            catch
            {
                try { key = Registry.CurrentUser.CreateSubKey(UninstallRegSubKey); } catch { }
            }
            if (key == null) return;
            using (key)
            {
                key.SetValue("DisplayName", "Foxo", RegistryValueKind.String);
                key.SetValue("DisplayVersion", VersionInfo.AppVersion, RegistryValueKind.String);
                key.SetValue("Publisher", "Foxo", RegistryValueKind.String);
                key.SetValue("InstallLocation", installDir, RegistryValueKind.String);
                key.SetValue("DisplayIcon", foxoExe + ",0", RegistryValueKind.String);
                key.SetValue("UninstallString", string.Format("\"{0}\" /UNINSTALL", uninstallPath), RegistryValueKind.String);
                key.SetValue("QuietUninstallString", string.Format("\"{0}\" /UNINSTALL /VERYSILENT", uninstallPath), RegistryValueKind.String);
                key.SetValue("EstimatedSize", (int)Math.Max(1, uncompBytes / 1024), RegistryValueKind.DWord);
                key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
        }

        private static void TryDeleteFile(string path)
        {
            try
            {
                if (File.Exists(path))
                {
                    File.SetAttributes(path, FileAttributes.Normal);
                    File.Delete(path);
                }
            }
            catch
            {
            }
        }

        private static void TryDeleteEmptyDir(string dir)
        {
            try
            {
                if (Directory.Exists(dir) &&
                    Directory.GetFiles(dir).Length == 0 &&
                    Directory.GetDirectories(dir).Length == 0)
                {
                    Directory.Delete(dir, false);
                }
            }
            catch
            {
            }
        }

        private static void TryDeleteDirectoryRecursive(string dir)
        {
            try
            {
                if (Directory.Exists(dir))
                {
                    Directory.Delete(dir, true);
                }
            }
            catch
            {
            }
        }

        private static void CleanEmptySubdirectories(string rootDir)
        {
            try
            {
                foreach (string sub in Directory.GetDirectories(rootDir))
                {
                    CleanEmptySubdirectories(sub);
                    TryDeleteEmptyDir(sub);
                }
            }
            catch
            {
            }
        }

        private static void ReadExact(Stream stream, byte[] buffer, int offset, int count)
        {
            int total = 0;
            while (total < count)
            {
                int n = stream.Read(buffer, offset + total, count - total);
                if (n <= 0)
                {
                    throw new EndOfStreamException("读取安装包数据意外结束");
                }
                total += n;
            }
        }

        private static bool TryCreateShortcutSafe(
            string folder,
            string fileName,
            string targetPath,
            string workingDir,
            string description,
            string arguments,
            List<string> createdOut)
        {
            if (string.IsNullOrWhiteSpace(folder)) return false;
            try
            {
                Directory.CreateDirectory(folder);
                string lnk = Path.Combine(folder, fileName);
                CreateShortcut(lnk, targetPath, workingDir, description, arguments);
                createdOut.Add(lnk);
                return true;
            }
            catch
            {
                return false;
            }
        }

        private static void CreateShortcut(string lnkPath, string targetPath, string workingDir, string description, string arguments = "")
        {
            Type shellLinkType = Type.GetTypeFromCLSID(new Guid("00021401-0000-0000-C000-000000000046"));
            object shellLinkObj = Activator.CreateInstance(shellLinkType);
            try
            {
                IShellLinkW link = (IShellLinkW)shellLinkObj;
                link.SetPath(targetPath);
                link.SetWorkingDirectory(workingDir);
                link.SetDescription(description);
                link.SetIconLocation(targetPath, 0);
                if (!string.IsNullOrEmpty(arguments))
                {
                    link.SetArguments(arguments);
                }
                IPersistFile persistFile = (IPersistFile)shellLinkObj;
                persistFile.Save(lnkPath, false);
            }
            finally
            {
                if (Marshal.IsComObject(shellLinkObj))
                {
                    Marshal.ReleaseComObject(shellLinkObj);
                }
            }
        }

        [ComImport]
        [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        [Guid("000214F9-0000-0000-C000-000000000046")]
        private interface IShellLinkW
        {
            void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszFile, int cchMaxPath, IntPtr pfd, uint fFlags);
            void GetIDList(out IntPtr ppidl);
            void SetIDList(IntPtr pidl);
            void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszName, int cchMaxName);
            void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string pszName);
            void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszDir, int cchMaxPath);
            void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string pszDir);
            void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszArgs, int cchMaxPath);
            void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string pszArgs);
            void GetHotkey(out short pwHotkey);
            void SetHotkey(short wHotkey);
            void GetShowCmd(out int piShowCmd);
            void SetShowCmd(int iShowCmd);
            void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder pszIconPath, int cchIconPath, out int piIcon);
            void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string pszIconPath, int iIcon);
            void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string pszPathRel, uint dwReserved);
            void Resolve(IntPtr hwnd, uint fFlags);
            void SetPath([MarshalAs(UnmanagedType.LPWStr)] string pszFile);
        }

        [ComImport]
        [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
        [Guid("0000010b-0000-0000-C000-000000000046")]
        private interface IPersistFile
        {
            void GetClassID(out Guid pClassID);
            [PreserveSig] int IsDirty();
            void Load([MarshalAs(UnmanagedType.LPWStr)] string pszFileName, uint dwMode);
            void Save([MarshalAs(UnmanagedType.LPWStr)] string pszFileName, [MarshalAs(UnmanagedType.Bool)] bool fRemember);
            void SaveCompleted([MarshalAs(UnmanagedType.LPWStr)] string pszFileName);
            void GetCurFile([MarshalAs(UnmanagedType.LPWStr)] out string ppszFileName);
        }

        /// <summary>
        /// Streaming state-machine parser for FOXO_PKG1 solid stream across arbitrary chunk boundaries.
        /// </summary>
        private sealed class PackageExtractWriter : IDisposable
        {
            private enum ParseState
            {
                Header,
                EntryPathLen,
                EntryPathBytes,
                EntryMeta,
                EntryData,
                Finished
            }

            private readonly string _targetRoot;
            private readonly string _targetRootFullPrefix;
            private readonly List<string> _manifestOut;
            private readonly Action<long, long, string> _onProgress;

            private ParseState _state = ParseState.Header;
            private byte[] _accum = new byte[256];
            private int _accumPos = 0;
            private int _accumNeed = 21; // 9 magic + 4 fileCount + 8 totalBytes

            private uint _fileCount = 0;
            private uint _filesDone = 0;
            private long _totalBytes = 0;
            private long _writtenBytes = 0;
            private long _lastProgressBytes = 0;

            private string _currentRelPath = "";
            private long _currentFileSize = 0;
            private long _currentFileRemaining = 0;
            private long _currentMtimeUnix = 0;
            private string _currentFullPath = "";
            private FileStream _currentStream = null;

            public PackageExtractWriter(string targetRoot, List<string> manifestOut, Action<long, long, string> onProgress)
            {
                _targetRoot = Path.GetFullPath(targetRoot);
                _targetRootFullPrefix = _targetRoot.TrimEnd('\\') + "\\";
                _manifestOut = manifestOut;
                _onProgress = onProgress;
            }

            public void Feed(byte[] data, int offset, int count)
            {
                int pos = offset;
                int end = offset + count;
                while (pos < end)
                {
                    if (_state == ParseState.Finished)
                    {
                        throw new InvalidOperationException("安装包末尾存在多余数据");
                    }
                    if (_state == ParseState.EntryData)
                    {
                        int toWrite = (int)Math.Min(_currentFileRemaining, end - pos);
                        if (toWrite > 0)
                        {
                            _currentStream.Write(data, pos, toWrite);
                            pos += toWrite;
                            _currentFileRemaining -= toWrite;
                            _writtenBytes += toWrite;
                            if (_writtenBytes - _lastProgressBytes >= 262144)
                            {
                                _lastProgressBytes = _writtenBytes;
                                if (_onProgress != null) _onProgress(_writtenBytes, _totalBytes, _currentRelPath);
                            }
                        }
                        if (_currentFileRemaining == 0)
                        {
                            FinishCurrentFile();
                        }
                        continue;
                    }

                    int need = _accumNeed - _accumPos;
                    int take = Math.Min(need, end - pos);
                    if (_accum.Length < _accumNeed)
                    {
                        Array.Resize(ref _accum, _accumNeed);
                    }
                    Buffer.BlockCopy(data, pos, _accum, _accumPos, take);
                    pos += take;
                    _accumPos += take;

                    if (_accumPos == _accumNeed)
                    {
                        ProcessAccumulated();
                    }
                }
            }

            public void Complete()
            {
                if (_state != ParseState.Finished || _filesDone != _fileCount)
                {
                    throw new InvalidOperationException("安装包解压未完整结束");
                }
            }

            private void ProcessAccumulated()
            {
                if (_state == ParseState.Header)
                {
                    for (int i = 0; i < PkgMagic.Length; i++)
                    {
                        if (_accum[i] != PkgMagic[i])
                        {
                            throw new InvalidOperationException("安装包归档头魔数无效");
                        }
                    }
                    _fileCount = BitConverter.ToUInt32(_accum, 9);
                    _totalBytes = BitConverter.ToInt64(_accum, 13);
                    if (_fileCount == 0)
                    {
                        _state = ParseState.Finished;
                    }
                    else
                    {
                        BeginAccum(ParseState.EntryPathLen, 2);
                    }
                }
                else if (_state == ParseState.EntryPathLen)
                {
                    ushort pathLen = BitConverter.ToUInt16(_accum, 0);
                    if (pathLen == 0 || pathLen > 4096)
                    {
                        throw new InvalidOperationException("安装包内文件路径长度异常");
                    }
                    BeginAccum(ParseState.EntryPathBytes, pathLen);
                }
                else if (_state == ParseState.EntryPathBytes)
                {
                    _currentRelPath = Encoding.UTF8.GetString(_accum, 0, _accumNeed);
                    BeginAccum(ParseState.EntryMeta, 16);
                }
                else if (_state == ParseState.EntryMeta)
                {
                    _currentFileSize = BitConverter.ToInt64(_accum, 0);
                    _currentMtimeUnix = BitConverter.ToInt64(_accum, 8);
                    OpenCurrentFile();
                    if (_currentFileSize == 0)
                    {
                        FinishCurrentFile();
                    }
                    else
                    {
                        _currentFileRemaining = _currentFileSize;
                        _state = ParseState.EntryData;
                    }
                }
            }

            private void BeginAccum(ParseState nextState, int need)
            {
                _state = nextState;
                _accumPos = 0;
                _accumNeed = need;
            }

            private void OpenCurrentFile()
            {
                string sanitized = _currentRelPath.Replace('/', '\\').TrimStart('\\');
                if (string.IsNullOrEmpty(sanitized) || sanitized.Contains("..") || Path.IsPathRooted(sanitized))
                {
                    throw new InvalidOperationException("检测到非法安装包路径: " + _currentRelPath);
                }
                string full = Path.GetFullPath(Path.Combine(_targetRoot, sanitized));
                if (!full.StartsWith(_targetRootFullPrefix, StringComparison.OrdinalIgnoreCase))
                {
                    throw new InvalidOperationException("检测到越界安装包路径: " + _currentRelPath);
                }
                string parent = Path.GetDirectoryName(full);
                if (!string.IsNullOrEmpty(parent))
                {
                    Directory.CreateDirectory(parent);
                }
                _currentFullPath = full;
                _currentStream = new FileStream(full, FileMode.Create, FileAccess.Write, FileShare.None, 65536);
            }

            private void FinishCurrentFile()
            {
                if (_currentStream != null)
                {
                    _currentStream.Dispose();
                    _currentStream = null;
                }
                if (_currentMtimeUnix > 0)
                {
                    try
                    {
                        DateTime utc = new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc).AddSeconds(_currentMtimeUnix);
                        File.SetLastWriteTimeUtc(_currentFullPath, utc);
                    }
                    catch
                    {
                    }
                }
                _manifestOut.Add(_currentRelPath);
                _filesDone++;
                if (_onProgress != null)
                {
                    _onProgress(_writtenBytes, _totalBytes, _currentRelPath);
                }
                if (_filesDone >= _fileCount)
                {
                    _state = ParseState.Finished;
                }
                else
                {
                    BeginAccum(ParseState.EntryPathLen, 2);
                }
            }

            public void Dispose()
            {
                if (_currentStream != null)
                {
                    _currentStream.Dispose();
                    _currentStream = null;
                }
            }
        }
    }
}
