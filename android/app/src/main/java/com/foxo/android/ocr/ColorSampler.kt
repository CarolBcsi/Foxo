package com.foxo.android.ocr

import android.graphics.Bitmap
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.sqrt

object ColorSampler {

    fun computeLuminance(r: Int, g: Int, b: Int): Double {
        return 0.299 * r + 0.587 * g + 0.114 * b
    }

    fun computeWcagLuminance(r: Int, g: Int, b: Int): Double {
        fun lin(ch: Int): Double {
            val c = (ch / 255.0).coerceIn(0.0, 1.0)
            return if (c <= 0.04045) c / 12.92 else ((c + 0.055) / 1.055).pow(2.4)
        }
        return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
    }

    fun sampleBoxStyle(bitmap: Bitmap, box: OcrBox): BoxColorStyle {
        val w = bitmap.width
        val h = bitmap.height
        if (w <= 0 || h <= 0) {
            return defaultStyle()
        }
        val pixels = IntArray(w * h)
        bitmap.getPixels(pixels, 0, w, 0, 0, w, h)
        return sampleBoxStyle(pixels, w, h, box)
    }

    fun sampleBoxStyle(pixelsArgb: IntArray, width: Int, height: Int, box: OcrBox): BoxColorStyle {
        if (pixelsArgb.isEmpty() || width <= 0 || height <= 0) {
            return defaultStyle()
        }
        val x1 = box.x1.toInt().coerceIn(0, width - 1)
        val y1 = box.y1.toInt().coerceIn(0, height - 1)
        val x2 = box.x2.toInt().coerceIn(x1 + 1, width)
        val y2 = box.y2.toInt().coerceIn(y1 + 1, height)

        val ring = ((y2 - y1) * 0.18).toInt().coerceIn(2, 6)
        val ox1 = max(0, x1 - ring)
        val oy1 = max(0, y1 - ring)
        val ox2 = min(width, x2 + ring)
        val oy2 = min(height, y2 + ring)

        val ringPixels = ArrayList<Int>(256)
        if (y1 > oy1) collectRect(pixelsArgb, width, ox1, oy1, ox2, y1, ringPixels)
        if (oy2 > y2) collectRect(pixelsArgb, width, ox1, y2, ox2, oy2, ringPixels)
        if (x1 > ox1) collectRect(pixelsArgb, width, ox1, y1, x1, y2, ringPixels)
        if (ox2 > x2) collectRect(pixelsArgb, width, x2, y1, ox2, y2, ringPixels)

        var chosen = ringPixels
        if (chosen.isEmpty()) {
            chosen = ArrayList((x2 - x1) * (y2 - y1))
            collectRect(pixelsArgb, width, x1, y1, x2, y2, chosen)
        }
        if (chosen.isEmpty()) return defaultStyle()

        if (chosen.size >= 4 && stdRgb(chosen) > 48.0) {
            val cw = ((x2 - x1) / 6).coerceIn(1, 6)
            val ch = ((y2 - y1) / 4).coerceIn(1, 4)
            val innerPx = ArrayList<Int>(cw * ch * 4)
            collectRect(pixelsArgb, width, x1, y1, x1 + cw, y1 + ch, innerPx)
            collectRect(pixelsArgb, width, max(x1, x2 - cw), y1, x2, y1 + ch, innerPx)
            collectRect(pixelsArgb, width, x1, max(y1, y2 - ch), x1 + cw, y2, innerPx)
            collectRect(pixelsArgb, width, max(x1, x2 - cw), max(y1, y2 - ch), x2, y2, innerPx)
            if (innerPx.isNotEmpty() && stdRgb(innerPx) < stdRgb(chosen)) {
                chosen = innerPx
            }
        }

        val r = medianChannel(chosen, 16)
        val g = medianChannel(chosen, 8)
        val b = medianChannel(chosen, 0)
        val lum = computeLuminance(r, g, b)
        val wcagLum = computeWcagLuminance(r, g, b)

        val fgHex: String
        val borderRgb: Int
        if (wcagLum >= 0.28) {
            fgHex = "#1A1F29"
            borderRgb = argb(max(0, r - 35), max(0, g - 35), max(0, b - 35))
        } else {
            fgHex = "#F8FAFC"
            borderRgb = argb(min(255, r + 45), min(255, g + 45), min(255, b + 45))
        }
        return BoxColorStyle(
            bgRgb = argb(r, g, b),
            fgHex = fgHex,
            borderRgb = borderRgb,
            luminance = (lum * 10.0).roundToInt() / 10.0,
        )
    }

    private fun argb(r: Int, g: Int, b: Int): Int {
        return (0xFF shl 24) or ((r and 0xFF) shl 16) or ((g and 0xFF) shl 8) or (b and 0xFF)
    }

    private fun defaultStyle() = BoxColorStyle(
        bgRgb = argb(28, 34, 48),
        fgHex = "#F8FAFC",
        borderRgb = argb(255, 255, 255),
        luminance = 34.0,
    )

    private fun collectRect(
        pixels: IntArray,
        stride: Int,
        x1: Int,
        y1: Int,
        x2: Int,
        y2: Int,
        out: MutableList<Int>,
    ) {
        if (x2 <= x1 || y2 <= y1) return
        for (y in y1 until y2) {
            val rowOff = y * stride
            for (x in x1 until x2) {
                out.add(pixels[rowOff + x])
            }
        }
    }

    private fun stdRgb(pixels: List<Int>): Double {
        if (pixels.isEmpty()) return 0.0
        var sum = 0.0
        val count = pixels.size * 3
        for (p in pixels) {
            sum += ((p ushr 16) and 0xFF) + ((p ushr 8) and 0xFF) + (p and 0xFF)
        }
        val mean = sum / count
        var sq = 0.0
        for (p in pixels) {
            val dr = ((p ushr 16) and 0xFF) - mean
            val dg = ((p ushr 8) and 0xFF) - mean
            val db = (p and 0xFF) - mean
            sq += dr * dr + dg * dg + db * db
        }
        return sqrt(sq / count)
    }

    private fun medianChannel(pixels: List<Int>, shift: Int): Int {
        val arr = IntArray(pixels.size) { idx -> (pixels[idx] ushr shift) and 0xFF }
        arr.sort()
        val mid = arr.size / 2
        return if (arr.size % 2 == 1) arr[mid] else (arr[mid - 1] + arr[mid]) / 2
    }
}
