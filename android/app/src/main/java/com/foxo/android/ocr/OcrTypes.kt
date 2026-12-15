package com.foxo.android.ocr

enum class TextAlign {
    LEFT,
    CENTER,
    RIGHT,
}

data class OcrBox(
    val x1: Float,
    val y1: Float,
    val x2: Float,
    val y2: Float,
    val text: String,
    val score: Float = 1.0f,
    val lineHeight: Float = (y2 - y1).coerceAtLeast(1f),
    val lineCount: Int = 1,
    val align: TextAlign = TextAlign.LEFT,
    val anchorCx: Float = (x1 + x2) / 2f,
) {
    val width: Float get() = (x2 - x1).coerceAtLeast(1f)
    val height: Float get() = (y2 - y1).coerceAtLeast(1f)
    val cx: Float get() = (x1 + x2) / 2f
    val cy: Float get() = (y1 + y2) / 2f
}

data class BoxColorStyle(
    val bgRgb: Int,
    val fgHex: String,
    val borderRgb: Int,
    val luminance: Double,
)
