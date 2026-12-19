using System;
using System.IO;
using System.Threading;
using System.Windows;

namespace FoxoSetup
{
    internal static class Program
    {
        [STAThread]
        public static int Main(string[] rawArgs)
        {
            SetupArgs args = ParseArgs(rawArgs);
            string selfExe = PackageExtractor.GetSelfExePath();
            PayloadTrailer trailer = PackageExtractor.TryReadTrailer(selfExe);

            if (args.VerySilent)
            {
                return RunVerySilent(args, selfExe, trailer);
            }

            Application app = new Application();
            app.ShutdownMode = ShutdownMode.OnMainWindowClose;
            InstallerWindow win = new InstallerWindow(args, selfExe, trailer);
            if (!string.IsNullOrWhiteSpace(args.RenderPreviewDir))
            {
                win.ShowInTaskbar = false;
                win.Left = -20000;
                win.Top = -20000;
            }
            app.Run(win);
            return 0;
        }

        private static int RunVerySilent(SetupArgs args, string selfExe, PayloadTrailer trailer)
        {
            try
            {
                bool isUninstall = args.Uninstall || trailer == null;
                if (isUninstall)
                {
                    string targetDir = !string.IsNullOrWhiteSpace(args.DirOverride)
                        ? PackageExtractor.NormalizeDirPath(args.DirOverride)
                        : ResolveUninstallDir(selfExe);
                    PackageExtractor.Uninstall(targetDir, false, null, null);
                    PackageExtractor.ScheduleSelfDelete(targetDir);
                    return 0;
                }

                string installDir = !string.IsNullOrWhiteSpace(args.DirOverride)
                    ? PackageExtractor.NormalizeDirPath(args.DirOverride)
                    : PackageExtractor.ReadPreviousInstallDir();

                bool isLegacy = PackageExtractor.DetectLegacySingleFileMigration(selfExe);
                string legacyDir = isLegacy ? Path.GetDirectoryName(selfExe) : null;
                if (isLegacy && PackageExtractor.IsSameDirectory(installDir, legacyDir))
                {
                    installDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Foxo");
                }

                InstallOptions opts = new InstallOptions
                {
                    TargetDir = installDir,
                    CreateDesktopShortcut = true,
                    CreateStartMenuShortcut = true,
                    MigrateLegacyUserData = isLegacy,
                    LegacySourceDir = legacyDir,
                    WaitPid = args.WaitPid,
                    ForceCloseTarget = true
                };
                PackageExtractor.Install(selfExe, trailer, opts, null, null, CancellationToken.None);
                if (!args.NoRelaunch)
                {
                    PackageExtractor.LaunchInstalledFoxo(installDir);
                }
                return 0;
            }
            catch
            {
                return 1;
            }
        }

        private static string ResolveUninstallDir(string selfExe)
        {
            string selfDir = Path.GetDirectoryName(selfExe);
            if (!string.IsNullOrEmpty(selfDir) &&
                (File.Exists(Path.Combine(selfDir, PackageExtractor.ManifestFileName)) ||
                 File.Exists(Path.Combine(selfDir, "Foxo.exe"))))
            {
                return selfDir.TrimEnd('\\');
            }
            return PackageExtractor.ReadPreviousInstallDir();
        }

        private static SetupArgs ParseArgs(string[] rawArgs)
        {
            SetupArgs res = new SetupArgs();
            if (rawArgs == null) return res;

            for (int i = 0; i < rawArgs.Length; i++)
            {
                string a = (rawArgs[i] ?? "").Trim();
                if (string.IsNullOrEmpty(a)) continue;

                string norm = a.StartsWith("--") ? a.Substring(2) : (a.StartsWith("/") ? a.Substring(1) : a);
                string lower = norm.ToLowerInvariant();

                if (lower == "silent")
                {
                    res.Silent = true;
                }
                else if (lower == "verysilent")
                {
                    res.VerySilent = true;
                }
                else if (lower == "uninstall")
                {
                    res.Uninstall = true;
                }
                else if (lower == "norelaunch" || lower == "norestart")
                {
                    res.NoRelaunch = true;
                }
                else if (lower.StartsWith("dir="))
                {
                    res.DirOverride = norm.Substring(4).Trim().Trim('"');
                }
                else if (lower.StartsWith("waitpid="))
                {
                    int pid;
                    if (int.TryParse(norm.Substring(8).Trim(), out pid))
                    {
                        res.WaitPid = pid;
                    }
                }
                else if (lower.StartsWith("wait-pid="))
                {
                    int pid;
                    if (int.TryParse(norm.Substring(9).Trim(), out pid))
                    {
                        res.WaitPid = pid;
                    }
                }
                else if (lower.StartsWith("render-preview="))
                {
                    res.RenderPreviewDir = norm.Substring("render-preview=".Length).Trim().Trim('"');
                }
            }
            return res;
        }
    }
}
