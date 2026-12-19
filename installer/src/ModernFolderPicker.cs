using System;
using System.IO;
using System.Windows;
using Microsoft.Win32;

namespace FoxoSetup
{
    internal static class ModernFolderPicker
    {
        private const string SentinelFileName = "选择此文件夹";

        public static string PickFolder(Window owner, string initialDirectory)
        {
            OpenFileDialog dlg = new OpenFileDialog
            {
                Title = "选择 Foxo 安装目录",
                ValidateNames = false,
                CheckFileExists = false,
                CheckPathExists = true,
                FileName = SentinelFileName
            };

            if (!string.IsNullOrWhiteSpace(initialDirectory))
            {
                try
                {
                    string candidate = Path.GetFullPath(initialDirectory);
                    while (!string.IsNullOrEmpty(candidate) && !Directory.Exists(candidate))
                    {
                        candidate = Path.GetDirectoryName(candidate);
                    }
                    if (!string.IsNullOrEmpty(candidate) && Directory.Exists(candidate))
                    {
                        dlg.InitialDirectory = candidate;
                    }
                }
                catch
                {
                }
            }

            bool? ok = owner != null ? dlg.ShowDialog(owner) : dlg.ShowDialog();
            if (ok != true || string.IsNullOrWhiteSpace(dlg.FileName))
            {
                return null;
            }

            string selectedDir = Path.GetDirectoryName(dlg.FileName);
            if (string.IsNullOrWhiteSpace(selectedDir))
            {
                return null;
            }
            return PackageExtractor.NormalizeDirPath(selectedDir);
        }
    }
}
