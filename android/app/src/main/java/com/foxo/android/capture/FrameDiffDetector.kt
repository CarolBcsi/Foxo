package com.foxo.android.capture

import android.graphics.Bitmap
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min

data class MaskRect(
    val left: Float,
    val top: Float,
    val right: Float,
    val bottom: Float,
)

class FrameHash(
    val width: Int,
    val height: Int,
    val luma: IntArray,
) {
    val size: Int get() = luma.size

    override fun equals(other: Any?): Boolean {
        if (this === other) return true
        if (other !is FrameHash) return false
        return width == other.width && height == other.height && luma.contentEquals(other.luma)
    }

    override fun hashCode(): Int {
        var result = width
        result = 31 * result + height
        result = 31 * result + luma.contentHashCode()
        return result
    }
}

object FrameDiffDetector {
    const val HASH_SIZE: Int = 64
    const val LOCAL_GRID: Int = 8
    const val DEFAULT_FULL_DIFF_THRESHOLD: Double = 4.0
    const val DEFAULT_LOCAL_DIFF_THRESHOLD: Double = 8.0

    fun computeHash(bitmap: Bitmap): FrameHash {
        val w = bitmap.width
        val h = bitmap.height
        if (w <= 0 || h <= 0) {
            return FrameHash(0, 0, IntArray(0))
        }
        // Downscale directly to HASH_SIZE x HASH_SIZE (~16 KB) instead of allocating a full-screen IntArray.
        if (w > HASH_SIZE || h > HASH_SIZE) {
            val scaled = Bitmap.createScaledBitmap(bitmap, HASH_SIZE, HASH_SIZE, true)
            return try {
                val pixels = IntArray(HASH_SIZE * HASH_SIZE)
                scaled.getPixels(pixels, 0, HASH_SIZE, 0, 0, HASH_SIZE, HASH_SIZE)
                val out = IntArray(HASH_SIZE * HASH_SIZE)
                for (i in pixels.indices) {
                    val argb = pixels[i]
                    val r = (argb ushr 16) and 0xFF
                    val g = (argb ushr 8) and 0xFF
                    val b = argb and 0xFF
                    out[i] = (77 * r + 150 * g + 29 * b) ushr 8
                }
                FrameHash(HASH_SIZE, HASH_SIZE, out)
            } finally {
                if (scaled !== bitmap && !scaled.isRecycled) scaled.recycle()
            }
        }
        val pixels = IntArray(w * h)
        bitmap.getPixels(pixels, 0, w, 0, 0, w, h)
        return computeHash(pixels, w, h)
    }

    fun computeHash(argbPixels: IntArray, width: Int, height: Int): FrameHash {
        if (width <= 0 || height <= 0 || argbPixels.size < width * height) {
            return FrameHash(0, 0, IntArray(0))
        }
        val out = IntArray(HASH_SIZE * HASH_SIZE)
        for (hy in 0 until HASH_SIZE) {
            val y0 = (hy * height) / HASH_SIZE
            val y1 = min(height, max(y0 + 1, ((hy + 1) * height) / HASH_SIZE))
            val cellH = y1 - y0
            val stepY = max(1, cellH / 4)
            val rowOffHash = hy * HASH_SIZE
            for (hx in 0 until HASH_SIZE) {
                val x0 = (hx * width) / HASH_SIZE
                val x1 = min(width, max(x0 + 1, ((hx + 1) * width) / HASH_SIZE))
                val cellW = x1 - x0
                val stepX = max(1, cellW / 4)

                var lumaSum = 0L
                var count = 0
                var y = y0
                while (y < y1) {
                    val rowOff = y * width
                    var x = x0
                    while (x < x1) {
                        val argb = argbPixels[rowOff + x]
                        val r = (argb ushr 16) and 0xFF
                        val g = (argb ushr 8) and 0xFF
                        val b = argb and 0xFF
                        lumaSum += (77 * r + 150 * g + 29 * b) ushr 8
                        count++
                        x += stepX
                    }
                    y += stepY
                }
                out[rowOffHash + hx] = if (count > 0) (lumaSum / count).toInt() else 0
            }
        }
        return FrameHash(HASH_SIZE, HASH_SIZE, out)
    }

    fun buildExclusionMask(
        frameWidth: Int,
        frameHeight: Int,
        maskedRects: List<MaskRect>,
        padPx: Float = 0f,
    ): BooleanArray? {
        if (frameWidth <= 0 || frameHeight <= 0 || maskedRects.isEmpty()) return null
        val mask = BooleanArray(HASH_SIZE * HASH_SIZE)
        val fw = frameWidth.toFloat()
        val fh = frameHeight.toFloat()
        var anyMasked = false
        for (rect in maskedRects) {
            val l = (rect.left - padPx).coerceIn(0f, fw)
            val t = (rect.top - padPx).coerceIn(0f, fh)
            val r = (rect.right + padPx).coerceIn(0f, fw)
            val b = (rect.bottom + padPx).coerceIn(0f, fh)
            if (r <= l || b <= t) continue

            val hx1 = floor((l / fw) * HASH_SIZE).toInt().coerceIn(0, HASH_SIZE - 1)
            val hy1 = floor((t / fh) * HASH_SIZE).toInt().coerceIn(0, HASH_SIZE - 1)
            val hx2 = ceil((r / fw) * HASH_SIZE).toInt().coerceIn(hx1 + 1, HASH_SIZE)
            val hy2 = ceil((b / fh) * HASH_SIZE).toInt().coerceIn(hy1 + 1, HASH_SIZE)
            for (hy in hy1 until hy2) {
                val off = hy * HASH_SIZE
                for (hx in hx1 until hx2) {
                    mask[off + hx] = true
                    anyMasked = true
                }
            }
        }
        return if (anyMasked) mask else null
    }

    fun meanAbsoluteDiff(
        h1: FrameHash,
        h2: FrameHash,
        excludedMask: BooleanArray? = null,
    ): Double {
        if (h1.width <= 0 || h1.height <= 0 || h1.width != h2.width || h1.height != h2.height) {
            return 255.0
        }
        val n = h1.luma.size
        if (n == 0 || n != h2.luma.size) return 255.0
        val useMask = excludedMask != null && excludedMask.size == n
        var sum = 0L
        var count = 0
        for (i in 0 until n) {
            if (useMask && excludedMask!![i]) continue
            sum += abs(h1.luma[i] - h2.luma[i])
            count++
        }
        if (count == 0) return 0.0
        return sum.toDouble() / count.toDouble()
    }

    fun localMaxBlockDiff(
        h1: FrameHash,
        h2: FrameHash,
        excludedMask: BooleanArray? = null,
    ): Double {
        if (h1.width <= 0 || h1.height <= 0 || h1.width != h2.width || h1.height != h2.height) {
            return 255.0
        }
        val w = h1.width
        val h = h1.height
        val n = h1.luma.size
        if (n == 0 || n != h2.luma.size) return 255.0
        if (w < LOCAL_GRID || h < LOCAL_GRID) {
            return meanAbsoluteDiff(h1, h2, excludedMask)
        }
        val useMask = excludedMask != null && excludedMask.size == n
        val blockW = w / LOCAL_GRID
        val blockH = h / LOCAL_GRID
        var maxBlockMad = 0.0

        for (by in 0 until LOCAL_GRID) {
            val yStart = by * blockH
            val yEnd = yStart + blockH
            for (bx in 0 until LOCAL_GRID) {
                val xStart = bx * blockW
                val xEnd = xStart + blockW
                var sum = 0L
                var count = 0
                for (y in yStart until yEnd) {
                    val rowOff = y * w
                    for (x in xStart until xEnd) {
                        val idx = rowOff + x
                        if (useMask && excludedMask!![idx]) continue
                        sum += abs(h1.luma[idx] - h2.luma[idx])
                        count++
                    }
                }
                if (count > 0) {
                    val mad = sum.toDouble() / count.toDouble()
                    if (mad > maxBlockMad) {
                        maxBlockMad = mad
                    }
                }
            }
        }
        return maxBlockMad
    }

    fun hasFrameChanged(
        h1: FrameHash,
        h2: FrameHash,
        fullThreshold: Double = DEFAULT_FULL_DIFF_THRESHOLD,
        localThreshold: Double = DEFAULT_LOCAL_DIFF_THRESHOLD,
        excludedMask: BooleanArray? = null,
    ): Boolean {
        val fullDiff = meanAbsoluteDiff(h1, h2, excludedMask)
        if (fullDiff >= fullThreshold) return true
        val localDiff = localMaxBlockDiff(h1, h2, excludedMask)
        return localDiff >= localThreshold
    }
}
