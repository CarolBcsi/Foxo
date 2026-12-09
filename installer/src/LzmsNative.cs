using System;
using System.ComponentModel;
using System.Runtime.InteropServices;

namespace FoxoSetup
{
    /// <summary>
    /// Windows native Cabinet.dll Compression API wrapper for LZMS solid blocks.
    /// </summary>
    internal sealed class LzmsDecompressor : IDisposable
    {
        private const uint AlgorithmLzms = 5;
        private IntPtr _handle = IntPtr.Zero;

        [DllImport("Cabinet.dll", SetLastError = true)]
        private static extern bool CreateDecompressor(
            uint algorithm,
            IntPtr allocationRoutines,
            out IntPtr decompressorHandle);

        [DllImport("Cabinet.dll", SetLastError = true)]
        private static extern bool Decompress(
            IntPtr decompressorHandle,
            byte[] compressedData,
            UIntPtr compressedDataSize,
            byte[] uncompressedBuffer,
            UIntPtr uncompressedBufferSize,
            out UIntPtr uncompressedDataSize);

        [DllImport("Cabinet.dll", SetLastError = true)]
        private static extern bool CloseDecompressor(IntPtr decompressorHandle);

        public LzmsDecompressor()
        {
            if (!CreateDecompressor(AlgorithmLzms, IntPtr.Zero, out _handle) || _handle == IntPtr.Zero)
            {
                throw new Win32Exception(Marshal.GetLastWin32Error(), "无法初始化系统 LZMS 解压引擎");
            }
        }

        public byte[] DecompressBlock(byte[] compressed, int expectedUncompressedLen)
        {
            if (_handle == IntPtr.Zero)
            {
                throw new ObjectDisposedException("LzmsDecompressor");
            }
            if (expectedUncompressedLen < 0)
            {
                throw new InvalidOperationException("安装包块大小异常");
            }
            byte[] output = new byte[expectedUncompressedLen];
            UIntPtr outSize;
            bool ok = Decompress(
                _handle,
                compressed,
                (UIntPtr)compressed.Length,
                output,
                (UIntPtr)output.Length,
                out outSize);
            if (!ok)
            {
                throw new Win32Exception(Marshal.GetLastWin32Error(), "解压安装包数据块失败");
            }
            if ((long)outSize != expectedUncompressedLen)
            {
                throw new InvalidOperationException(
                    string.Format("解压长度校验失败：预期 {0} 字节，实际 {1} 字节", expectedUncompressedLen, (long)outSize));
            }
            return output;
        }

        public void Dispose()
        {
            if (_handle != IntPtr.Zero)
            {
                CloseDecompressor(_handle);
                _handle = IntPtr.Zero;
            }
        }
    }
}
