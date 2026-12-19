package com.foxo.android.capture

import android.content.Context
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.Image
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.util.DisplayMetrics
import android.view.WindowManager
import java.nio.ByteBuffer
import java.util.concurrent.atomic.AtomicLong

class MediaProjectionCapturer(
    private val context: Context,
    private val mediaProjection: MediaProjection,
    private val onProjectionStopped: () -> Unit = {},
) {
    private val lock = Any()
    private val frameSignalLock = Object()
    private val frameGeneration = AtomicLong(0L)

    private var handlerThread: HandlerThread? = null
    private var handler: Handler? = null
    private var imageReader: ImageReader? = null
    private var virtualDisplay: VirtualDisplay? = null
    private var lastCapturedBitmap: Bitmap? = null
    @Volatile
    private var released = false

    @Volatile
    var captureWidth: Int = 0
        private set

    @Volatile
    var captureHeight: Int = 0
        private set

    @Volatile
    private var captureDensityDpi: Int = DisplayMetrics.DENSITY_DEFAULT

    val isActive: Boolean
        get() = synchronized(lock) { !released && virtualDisplay != null && imageReader != null }

    private val projectionCallback = object : MediaProjection.Callback() {
        override fun onStop() {
            release()
            onProjectionStopped()
        }

        override fun onCapturedContentResize(width: Int, height: Int) {
            if (width > 0 && height > 0) {
                updateDimensions(width, height, readDisplayMetrics().third)
            }
        }
    }

    init {
        startCapturePipeline()
    }

    private fun startCapturePipeline() {
        val thread = HandlerThread("foxo-capture-reader").apply { start() }
        val threadHandler = Handler(thread.looper)
        val (w, h, dpi) = readDisplayMetrics()
        synchronized(lock) {
            if (released) {
                thread.quitSafely()
                return
            }
            handlerThread = thread
            handler = threadHandler
            captureWidth = w
            captureHeight = h
            captureDensityDpi = dpi

            // Android 14+ requires registering a MediaProjection.Callback before createVirtualDisplay.
            mediaProjection.registerCallback(projectionCallback, threadHandler)

            val reader = createImageReader(w, h, threadHandler)
            imageReader = reader
            virtualDisplay = mediaProjection.createVirtualDisplay(
                VIRTUAL_DISPLAY_NAME,
                w,
                h,
                dpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                reader.surface,
                null,
                threadHandler,
            )
        }
    }

    private fun createImageReader(width: Int, height: Int, targetHandler: Handler): ImageReader {
        return ImageReader.newInstance(
            width.coerceAtLeast(1),
            height.coerceAtLeast(1),
            PixelFormat.RGBA_8888,
            IMAGE_READER_MAX_IMAGES,
        ).apply {
            setOnImageAvailableListener(
                {
                    frameGeneration.incrementAndGet()
                    synchronized(frameSignalLock) {
                        frameSignalLock.notifyAll()
                    }
                },
                targetHandler,
            )
        }
    }

    fun refreshDisplayMetrics() {
        val (w, h, dpi) = readDisplayMetrics()
        updateDimensions(w, h, dpi)
    }

    fun updateDimensions(width: Int, height: Int, densityDpi: Int) {
        val safeW = width.coerceAtLeast(1)
        val safeH = height.coerceAtLeast(1)
        val safeDpi = densityDpi.coerceAtLeast(DisplayMetrics.DENSITY_LOW)
        var projectionBroken = false
        synchronized(lock) {
            if (released) return
            if (safeW == captureWidth && safeH == captureHeight && safeDpi == captureDensityDpi) {
                return
            }
            val targetHandler = handler ?: return
            val oldReader = imageReader
            val newReader = createImageReader(safeW, safeH, targetHandler)
            captureWidth = safeW
            captureHeight = safeH
            captureDensityDpi = safeDpi
            imageReader = newReader
            lastCapturedBitmap?.let {
                if (!it.isRecycled) it.recycle()
            }
            lastCapturedBitmap = null

            val vd = virtualDisplay
            if (vd != null) {
                try {
                    vd.resize(safeW, safeH, safeDpi)
                    vd.surface = newReader.surface
                } catch (_: Exception) {
                    try {
                        vd.release()
                    } catch (_: Exception) {
                    }
                    virtualDisplay = null
                    // Android 14+ MediaProjection tokens are single-use; recreating VirtualDisplay throws SecurityException.
                    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                        try {
                            virtualDisplay = mediaProjection.createVirtualDisplay(
                                VIRTUAL_DISPLAY_NAME,
                                safeW,
                                safeH,
                                safeDpi,
                                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                                newReader.surface,
                                null,
                                targetHandler,
                            )
                        } catch (_: Exception) {
                            projectionBroken = true
                        }
                    } else {
                        projectionBroken = true
                    }
                }
            }
            try {
                oldReader?.setOnImageAvailableListener(null, null)
                oldReader?.close()
            } catch (_: Exception) {
            }
            if (projectionBroken) {
                try {
                    newReader.setOnImageAvailableListener(null, null)
                    newReader.close()
                } catch (_: Exception) {
                }
                imageReader = null
            }
        }
        if (projectionBroken) {
            release()
            onProjectionStopped()
        }
    }

    fun drainPendingFrames() {
        synchronized(lock) {
            if (released) return
            val reader = imageReader ?: return
            try {
                reader.acquireLatestImage()?.close()
            } catch (_: Exception) {
            }
        }
    }

    fun captureLatestBitmap(): Bitmap? = captureLatestBitmap(requireFresh = false, timeoutMs = 150L)

    fun captureLatestBitmap(requireFresh: Boolean, timeoutMs: Long = 160L): Bitmap? {
        val genBefore = frameGeneration.get()
        val immediate = acquireAndCopyBitmap()
        if (immediate != null) return immediate

        if (timeoutMs > 0L) {
            waitForFrameAdvance(genBefore, timeoutMs)
            val afterWait = acquireAndCopyBitmap()
            if (afterWait != null) return afterWait
        }

        if (!requireFresh) {
            synchronized(lock) {
                val cached = lastCapturedBitmap
                if (cached != null && !cached.isRecycled) {
                    return cached.copy(Bitmap.Config.ARGB_8888, false)
                }
            }
        }
        return null
    }

    private fun waitForFrameAdvance(sinceGen: Long, timeoutMs: Long) {
        val deadline = System.currentTimeMillis() + timeoutMs
        synchronized(frameSignalLock) {
            while (!released && frameGeneration.get() == sinceGen) {
                val remain = deadline - System.currentTimeMillis()
                if (remain <= 0L) break
                try {
                    frameSignalLock.wait(remain)
                } catch (_: InterruptedException) {
                    break
                }
            }
        }
    }

    private fun acquireAndCopyBitmap(): Bitmap? {
        synchronized(lock) {
            if (released) return null
            val reader = imageReader ?: return null
            val image: Image = try {
                reader.acquireLatestImage()
            } catch (_: Exception) {
                null
            } ?: return null

            return try {
                val bmp = imageToBitmap(image)
                if (bmp != null) {
                    lastCapturedBitmap?.let { prev ->
                        if (!prev.isRecycled) prev.recycle()
                    }
                    lastCapturedBitmap = bmp.copy(Bitmap.Config.ARGB_8888, false)
                }
                bmp
            } finally {
                try {
                    image.close()
                } catch (_: Exception) {
                }
            }
        }
    }

    private fun imageToBitmap(image: Image): Bitmap? {
        val planes = image.planes
        if (planes.isEmpty()) return null
        val plane = planes[0]
        val buffer = plane.buffer ?: return null
        val imgW = image.width
        val imgH = image.height
        if (imgW <= 0 || imgH <= 0) return null

        val pixelStride = plane.pixelStride.coerceAtLeast(4)
        val rowStride = plane.rowStride
        val rowBytes = imgW * pixelStride
        val rowPadding = rowStride - rowBytes

        buffer.rewind()
        val availableBytes = buffer.remaining()
        if (rowPadding == 0 && pixelStride == 4 && availableBytes >= imgW * imgH * 4) {
            return Bitmap.createBitmap(imgW, imgH, Bitmap.Config.ARGB_8888).apply {
                copyPixelsFromBuffer(buffer)
            }
        }

        if (rowPadding > 0 && pixelStride == 4 && rowPadding % pixelStride == 0) {
            val paddedWidth = imgW + rowPadding / pixelStride
            if (availableBytes >= paddedWidth * imgH * 4) {
                val padded = Bitmap.createBitmap(paddedWidth, imgH, Bitmap.Config.ARGB_8888)
                return try {
                    padded.copyPixelsFromBuffer(buffer)
                    Bitmap.createBitmap(padded, 0, 0, imgW, imgH)
                } finally {
                    padded.recycle()
                }
            }
        }

        val tightBytes = ByteArray(imgW * imgH * 4)
        val rowTemp = ByteArray(rowStride)
        for (y in 0 until imgH) {
            val available = buffer.remaining()
            if (available <= 0) break
            val toRead = minOf(rowStride, available)
            buffer.get(rowTemp, 0, toRead)
            val dstRowOff = y * imgW * 4
            if (pixelStride == 4) {
                System.arraycopy(rowTemp, 0, tightBytes, dstRowOff, minOf(imgW * 4, toRead))
            } else {
                for (x in 0 until imgW) {
                    val srcOff = x * pixelStride
                    if (srcOff + 3 >= toRead) break
                    val dstOff = dstRowOff + x * 4
                    tightBytes[dstOff] = rowTemp[srcOff]
                    tightBytes[dstOff + 1] = rowTemp[srcOff + 1]
                    tightBytes[dstOff + 2] = rowTemp[srcOff + 2]
                    tightBytes[dstOff + 3] = rowTemp[srcOff + 3]
                }
            }
        }
        return Bitmap.createBitmap(imgW, imgH, Bitmap.Config.ARGB_8888).apply {
            copyPixelsFromBuffer(ByteBuffer.wrap(tightBytes))
        }
    }

    private fun readDisplayMetrics(): Triple<Int, Int, Int> {
        val wm = context.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        val dpi = context.resources.displayMetrics.densityDpi.coerceAtLeast(DisplayMetrics.DENSITY_LOW)
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val bounds = wm.maximumWindowMetrics.bounds
            Triple(bounds.width().coerceAtLeast(1), bounds.height().coerceAtLeast(1), dpi)
        } else {
            val dm = DisplayMetrics()
            @Suppress("DEPRECATION")
            wm.defaultDisplay.getRealMetrics(dm)
            Triple(dm.widthPixels.coerceAtLeast(1), dm.heightPixels.coerceAtLeast(1), dm.densityDpi.coerceAtLeast(dpi))
        }
    }

    fun release() {
        synchronized(lock) {
            if (released) return
            released = true

            try {
                virtualDisplay?.release()
            } catch (_: Exception) {
            }
            virtualDisplay = null

            try {
                imageReader?.setOnImageAvailableListener(null, null)
                imageReader?.close()
            } catch (_: Exception) {
            }
            imageReader = null

            lastCapturedBitmap?.let {
                if (!it.isRecycled) it.recycle()
            }
            lastCapturedBitmap = null

            try {
                mediaProjection.unregisterCallback(projectionCallback)
            } catch (_: Exception) {
            }
            try {
                mediaProjection.stop()
            } catch (_: Exception) {
            }

            handler = null
            try {
                handlerThread?.quitSafely()
            } catch (_: Exception) {
            }
            handlerThread = null
        }
        synchronized(frameSignalLock) {
            frameSignalLock.notifyAll()
        }
    }

    companion object {
        private const val VIRTUAL_DISPLAY_NAME = "foxo-screen-capture"
        private const val IMAGE_READER_MAX_IMAGES = 2
    }
}
