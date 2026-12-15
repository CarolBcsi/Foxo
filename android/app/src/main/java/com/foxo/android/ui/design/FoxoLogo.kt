package com.foxo.android.ui.design

import android.graphics.Canvas as AndroidCanvas
import android.graphics.Paint
import android.graphics.Path as AndroidPath
import android.graphics.RectF as AndroidRectF
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.toArgb

/**
 * Shared geometric paths matching foxo/logo.py (flat rounded box + 2x2 FO/XO).
 */
object FoxoLogoGeometry {
    const val BOX_INSET = 0.068f
    const val BOX_SIZE = 0.864f
    const val BOX_RADIUS = 0.215f
    const val STROKE_RATIO = 0.056f

    const val F_X = 0.244f
    const val F_Y_BOT = 0.436f
    const val F_Y_CURVE_START = 0.260f
    const val F_Y_TOP = 0.224f
    const val F_X_CURVE_END = 0.280f
    const val F_X_TOP_END = 0.424f
    const val F_Y_MID = 0.332f
    const val F_X_MID_END = 0.394f

    const val O_X = 0.568f
    const val O_W = 0.200f
    const val O_H = 0.212f
    const val O_R = 0.100f
    const val O_TOP_Y = 0.224f
    const val O_BOT_Y = 0.564f

    const val X_LEFT = 0.240f
    const val X_RIGHT = 0.424f
    const val X_TOP = 0.568f
    const val X_BOT = 0.772f
}

@Composable
fun FoxoLogoVector(
    modifier: Modifier = Modifier,
    strokeColor: Color = FoxoColors.Accent,
    backgroundColor: Color = Color.Transparent,
) {
    Canvas(modifier = modifier) {
        val s = minOf(size.width, size.height)
        val ox = (size.width - s) / 2f
        val oy = (size.height - s) / 2f
        val strokeWidth = (s * FoxoLogoGeometry.STROKE_RATIO).coerceAtLeast(1.5f)
        val stroke = Stroke(width = strokeWidth, cap = StrokeCap.Round, join = StrokeJoin.Round)

        fun pt(nx: Float, ny: Float) = Offset(ox + nx * s, oy + ny * s)

        if (backgroundColor.alpha > 0f) {
            drawRoundRect(
                color = backgroundColor,
                topLeft = pt(FoxoLogoGeometry.BOX_INSET, FoxoLogoGeometry.BOX_INSET),
                size = Size(FoxoLogoGeometry.BOX_SIZE * s, FoxoLogoGeometry.BOX_SIZE * s),
                cornerRadius = CornerRadius(FoxoLogoGeometry.BOX_RADIUS * s, FoxoLogoGeometry.BOX_RADIUS * s),
            )
        }

        drawRoundRect(
            color = strokeColor,
            topLeft = pt(FoxoLogoGeometry.BOX_INSET, FoxoLogoGeometry.BOX_INSET),
            size = Size(FoxoLogoGeometry.BOX_SIZE * s, FoxoLogoGeometry.BOX_SIZE * s),
            cornerRadius = CornerRadius(FoxoLogoGeometry.BOX_RADIUS * s, FoxoLogoGeometry.BOX_RADIUS * s),
            style = stroke,
        )

        val fPath = Path().apply {
            moveTo(ox + FoxoLogoGeometry.F_X * s, oy + FoxoLogoGeometry.F_Y_BOT * s)
            lineTo(ox + FoxoLogoGeometry.F_X * s, oy + FoxoLogoGeometry.F_Y_CURVE_START * s)
            quadraticTo(
                ox + FoxoLogoGeometry.F_X * s,
                oy + FoxoLogoGeometry.F_Y_TOP * s,
                ox + FoxoLogoGeometry.F_X_CURVE_END * s,
                oy + FoxoLogoGeometry.F_Y_TOP * s,
            )
            lineTo(ox + FoxoLogoGeometry.F_X_TOP_END * s, oy + FoxoLogoGeometry.F_Y_TOP * s)
            moveTo(ox + FoxoLogoGeometry.F_X * s, oy + FoxoLogoGeometry.F_Y_MID * s)
            lineTo(ox + FoxoLogoGeometry.F_X_MID_END * s, oy + FoxoLogoGeometry.F_Y_MID * s)
        }
        drawPath(path = fPath, color = strokeColor, style = stroke)

        drawRoundRect(
            color = strokeColor,
            topLeft = pt(FoxoLogoGeometry.O_X, FoxoLogoGeometry.O_TOP_Y),
            size = Size(FoxoLogoGeometry.O_W * s, FoxoLogoGeometry.O_H * s),
            cornerRadius = CornerRadius(FoxoLogoGeometry.O_R * s, FoxoLogoGeometry.O_R * s),
            style = stroke,
        )

        drawLine(
            color = strokeColor,
            start = pt(FoxoLogoGeometry.X_LEFT, FoxoLogoGeometry.X_TOP),
            end = pt(FoxoLogoGeometry.X_RIGHT, FoxoLogoGeometry.X_BOT),
            strokeWidth = strokeWidth,
            cap = StrokeCap.Round,
        )
        drawLine(
            color = strokeColor,
            start = pt(FoxoLogoGeometry.X_RIGHT, FoxoLogoGeometry.X_TOP),
            end = pt(FoxoLogoGeometry.X_LEFT, FoxoLogoGeometry.X_BOT),
            strokeWidth = strokeWidth,
            cap = StrokeCap.Round,
        )

        drawRoundRect(
            color = strokeColor,
            topLeft = pt(FoxoLogoGeometry.O_X, FoxoLogoGeometry.O_BOT_Y),
            size = Size(FoxoLogoGeometry.O_W * s, FoxoLogoGeometry.O_H * s),
            cornerRadius = CornerRadius(FoxoLogoGeometry.O_R * s, FoxoLogoGeometry.O_R * s),
            style = stroke,
        )
    }
}

fun drawFoxoLogoOnAndroidCanvas(
    canvas: AndroidCanvas,
    sizePx: Float,
    offsetX: Float = 0f,
    offsetY: Float = 0f,
    strokeColorArgb: Int = FoxoColors.Accent.toArgb(),
    bgColorArgb: Int? = null,
) {
    val s = sizePx
    if (bgColorArgb != null) {
        val bgPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
            color = bgColorArgb
        }
        val boxRect = AndroidRectF(
            offsetX + FoxoLogoGeometry.BOX_INSET * s,
            offsetY + FoxoLogoGeometry.BOX_INSET * s,
            offsetX + (FoxoLogoGeometry.BOX_INSET + FoxoLogoGeometry.BOX_SIZE) * s,
            offsetY + (FoxoLogoGeometry.BOX_INSET + FoxoLogoGeometry.BOX_SIZE) * s,
        )
        canvas.drawRoundRect(
            boxRect,
            FoxoLogoGeometry.BOX_RADIUS * s,
            FoxoLogoGeometry.BOX_RADIUS * s,
            bgPaint,
        )
    }

    val strokePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        color = strokeColorArgb
        strokeWidth = (s * FoxoLogoGeometry.STROKE_RATIO).coerceAtLeast(2f)
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }

    val path = AndroidPath().apply {
        addRoundRect(
            AndroidRectF(
                offsetX + FoxoLogoGeometry.BOX_INSET * s,
                offsetY + FoxoLogoGeometry.BOX_INSET * s,
                offsetX + (FoxoLogoGeometry.BOX_INSET + FoxoLogoGeometry.BOX_SIZE) * s,
                offsetY + (FoxoLogoGeometry.BOX_INSET + FoxoLogoGeometry.BOX_SIZE) * s,
            ),
            FoxoLogoGeometry.BOX_RADIUS * s,
            FoxoLogoGeometry.BOX_RADIUS * s,
            AndroidPath.Direction.CW,
        )
        moveTo(offsetX + FoxoLogoGeometry.F_X * s, offsetY + FoxoLogoGeometry.F_Y_BOT * s)
        lineTo(offsetX + FoxoLogoGeometry.F_X * s, offsetY + FoxoLogoGeometry.F_Y_CURVE_START * s)
        quadTo(
            offsetX + FoxoLogoGeometry.F_X * s,
            offsetY + FoxoLogoGeometry.F_Y_TOP * s,
            offsetX + FoxoLogoGeometry.F_X_CURVE_END * s,
            offsetY + FoxoLogoGeometry.F_Y_TOP * s,
        )
        lineTo(offsetX + FoxoLogoGeometry.F_X_TOP_END * s, offsetY + FoxoLogoGeometry.F_Y_TOP * s)
        moveTo(offsetX + FoxoLogoGeometry.F_X * s, offsetY + FoxoLogoGeometry.F_Y_MID * s)
        lineTo(offsetX + FoxoLogoGeometry.F_X_MID_END * s, offsetY + FoxoLogoGeometry.F_Y_MID * s)

        addRoundRect(
            AndroidRectF(
                offsetX + FoxoLogoGeometry.O_X * s,
                offsetY + FoxoLogoGeometry.O_TOP_Y * s,
                offsetX + (FoxoLogoGeometry.O_X + FoxoLogoGeometry.O_W) * s,
                offsetY + (FoxoLogoGeometry.O_TOP_Y + FoxoLogoGeometry.O_H) * s,
            ),
            FoxoLogoGeometry.O_R * s,
            FoxoLogoGeometry.O_R * s,
            AndroidPath.Direction.CW,
        )

        moveTo(offsetX + FoxoLogoGeometry.X_LEFT * s, offsetY + FoxoLogoGeometry.X_TOP * s)
        lineTo(offsetX + FoxoLogoGeometry.X_RIGHT * s, offsetY + FoxoLogoGeometry.X_BOT * s)
        moveTo(offsetX + FoxoLogoGeometry.X_RIGHT * s, offsetY + FoxoLogoGeometry.X_TOP * s)
        lineTo(offsetX + FoxoLogoGeometry.X_LEFT * s, offsetY + FoxoLogoGeometry.X_BOT * s)

        addRoundRect(
            AndroidRectF(
                offsetX + FoxoLogoGeometry.O_X * s,
                offsetY + FoxoLogoGeometry.O_BOT_Y * s,
                offsetX + (FoxoLogoGeometry.O_X + FoxoLogoGeometry.O_W) * s,
                offsetY + (FoxoLogoGeometry.O_BOT_Y + FoxoLogoGeometry.O_H) * s,
            ),
            FoxoLogoGeometry.O_R * s,
            FoxoLogoGeometry.O_R * s,
            AndroidPath.Direction.CW,
        )
    }
    canvas.drawPath(path, strokePaint)
}
