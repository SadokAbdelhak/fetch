package com.fetch.downloader.ui.components

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.fetch.downloader.core.model.PlatformId
import com.fetch.downloader.ui.theme.LocalFetchColors

@Composable
fun FetchLogoIcon(modifier: Modifier = Modifier, size: Dp = 28.dp) {
    val colors = LocalFetchColors.current
    Canvas(modifier = modifier.size(size)) {
        val w = this.size.width
        val h = this.size.height
        val r = w * 0.24f
        drawRoundRect(
            color = colors.accent,
            topLeft = Offset(1f, 1f),
            size = Size(w - 2f, h - 2f),
            cornerRadius = CornerRadius(r, r),
        )
        val tri = Path().apply {
            moveTo(w * 0.39f, h * 0.30f)
            lineTo(w * 0.39f, h * 0.70f)
            lineTo(w * 0.71f, h * 0.50f)
            close()
        }
        drawPath(tri, color = Color.White)
    }
}

@Composable
fun PlatformIcon(
    platform: PlatformId,
    modifier: Modifier = Modifier,
    size: Dp = 32.dp,
) {
    val isDark = LocalFetchColors.current.isDark
    Canvas(modifier = modifier.size(size)) {
        val s = this.size.minDimension
        when (platform) {
            PlatformId.YOUTUBE -> {
                drawRoundRect(
                    color = Color(0xFFFF0000),
                    topLeft = Offset(1f, s * 0.14f),
                    size = Size(s - 2f, s * 0.72f),
                    cornerRadius = CornerRadius(s * 0.20f, s * 0.20f),
                )
                val tri = Path().apply {
                    moveTo(s * 0.41f, s * 0.34f)
                    lineTo(s * 0.41f, s * 0.66f)
                    lineTo(s * 0.67f, s * 0.50f)
                    close()
                }
                drawPath(tri, color = Color.White)
            }
            PlatformId.TIKTOK -> {
                drawRoundRect(
                    color = Color(0xFF111114),
                    topLeft = Offset(1f, 1f),
                    size = Size(s - 2f, s - 2f),
                    cornerRadius = CornerRadius(s * 0.24f, s * 0.24f),
                )
                if (isDark) {
                    drawRoundRect(
                        color = Color(0xFF2E323D),
                        topLeft = Offset(1f, 1f),
                        size = Size(s - 2f, s - 2f),
                        cornerRadius = CornerRadius(s * 0.24f, s * 0.24f),
                        style = Stroke(width = 1.5f),
                    )
                }
                val stroke = Stroke(width = maxOf(2f, s * 0.10f), cap = StrokeCap.Round, join = StrokeJoin.Round)
                fun drawNote(dx: Float, dy: Float, c: Color) {
                    val stem = Path().apply {
                        moveTo(s * 0.55f + dx, s * 0.24f + dy)
                        lineTo(s * 0.55f + dx, s * 0.64f + dy)
                        arcTo(
                            rect = Rect(s * 0.31f + dx, s * 0.52f + dy, s * 0.55f + dx, s * 0.76f + dy),
                            startAngleDegrees = 0f,
                            sweepAngleDegrees = 250f,
                            forceMoveTo = false,
                        )
                    }
                    drawPath(stem, color = c, style = stroke)
                    val flag = Path().apply {
                        moveTo(s * 0.55f + dx, s * 0.24f + dy)
                        quadraticTo(s * 0.58f + dx, s * 0.38f + dy, s * 0.72f + dx, s * 0.39f + dy)
                    }
                    drawPath(flag, color = c, style = stroke)
                }
                drawNote(-s * 0.035f, -s * 0.025f, Color(0xFF25F4EE))
                drawNote(s * 0.035f, s * 0.025f, Color(0xFFFE2C55))
                drawNote(0f, 0f, Color.White)
            }
            PlatformId.INSTAGRAM -> {
                val grad = Brush.linearGradient(
                    colors = listOf(Color(0xFFF58529), Color(0xFFDD2A7B), Color(0xFF8134AF)),
                    start = Offset(0f, s),
                    end = Offset(s, 0f),
                )
                drawRoundRect(
                    brush = grad,
                    topLeft = Offset(1f, 1f),
                    size = Size(s - 2f, s - 2f),
                    cornerRadius = CornerRadius(s * 0.26f, s * 0.26f),
                )
                val inset = s * 0.22f
                val stroke = Stroke(width = maxOf(1.8f, s * 0.075f))
                drawRoundRect(
                    color = Color.White,
                    topLeft = Offset(inset, inset),
                    size = Size(s - 2 * inset, s - 2 * inset),
                    cornerRadius = CornerRadius(s * 0.16f, s * 0.16f),
                    style = stroke,
                )
                drawCircle(
                    color = Color.White,
                    radius = s * 0.14f,
                    center = Offset(s * 0.5f, s * 0.5f),
                    style = stroke,
                )
                drawCircle(
                    color = Color.White,
                    radius = s * 0.045f,
                    center = Offset(s * 0.67f, s * 0.33f),
                )
            }
            PlatformId.TWITTER -> {
                drawRoundRect(
                    color = Color(0xFF0F1419),
                    topLeft = Offset(1f, 1f),
                    size = Size(s - 2f, s - 2f),
                    cornerRadius = CornerRadius(s * 0.24f, s * 0.24f),
                )
                if (isDark) {
                    drawRoundRect(
                        color = Color(0xFF2E3440),
                        topLeft = Offset(1f, 1f),
                        size = Size(s - 2f, s - 2f),
                        cornerRadius = CornerRadius(s * 0.24f, s * 0.24f),
                        style = Stroke(width = 1.5f),
                    )
                }
                val sw = maxOf(2f, s * 0.085f)
                drawLine(Color.White, Offset(s * 0.29f, s * 0.27f), Offset(s * 0.65f, s * 0.73f), sw, StrokeCap.Round)
                drawLine(Color.White, Offset(s * 0.35f, s * 0.27f), Offset(s * 0.71f, s * 0.73f), sw, StrokeCap.Round)
                drawLine(Color.White, Offset(s * 0.69f, s * 0.27f), Offset(s * 0.29f, s * 0.73f), sw, StrokeCap.Round)
            }
            PlatformId.FACEBOOK -> {
                drawCircle(color = Color(0xFF1877F2), radius = (s - 2f) / 2f, center = Offset(s / 2f, s / 2f))
                val sw = maxOf(2.2f, s * 0.11f)
                val fPath = Path().apply {
                    moveTo(s * 0.50f, s * 0.80f)
                    lineTo(s * 0.50f, s * 0.36f)
                    quadraticTo(s * 0.50f, s * 0.23f, s * 0.64f, s * 0.24f)
                    moveTo(s * 0.39f, s * 0.50f)
                    lineTo(s * 0.63f, s * 0.50f)
                }
                drawPath(fPath, color = Color.White, style = Stroke(sw, cap = StrokeCap.Round))
            }
            PlatformId.REDDIT -> {
                drawCircle(color = Color(0xFFFF4500), radius = (s - 2f) / 2f, center = Offset(s / 2f, s / 2f))
                // Snoo face + ears + antenna
                drawOval(
                    color = Color.White,
                    topLeft = Offset(s * 0.24f, s * 0.38f),
                    size = Size(s * 0.52f, s * 0.38f),
                )
                drawCircle(Color.White, s * 0.065f, Offset(s * 0.23f, s * 0.50f))
                drawCircle(Color.White, s * 0.065f, Offset(s * 0.77f, s * 0.50f))
                val antStroke = maxOf(1.6f, s * 0.06f)
                drawLine(Color.White, Offset(s * 0.50f, s * 0.38f), Offset(s * 0.56f, s * 0.24f), antStroke, StrokeCap.Round)
                drawLine(Color.White, Offset(s * 0.56f, s * 0.24f), Offset(s * 0.67f, s * 0.27f), antStroke, StrokeCap.Round)
                drawCircle(Color.White, s * 0.055f, Offset(s * 0.69f, s * 0.27f))
                drawCircle(Color(0xFFFF4500), s * 0.045f, Offset(s * 0.40f, s * 0.55f))
                drawCircle(Color(0xFFFF4500), s * 0.045f, Offset(s * 0.60f, s * 0.55f))
            }
        }
    }
}
