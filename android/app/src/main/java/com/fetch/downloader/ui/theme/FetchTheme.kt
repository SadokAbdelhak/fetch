package com.fetch.downloader.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

data class FetchThemePalette(
    val id: String,
    val name: String,
    val subtitle: String,
    val isDark: Boolean,
    val bgApp: Color,
    val bgSurface: Color,
    val bgCard: Color,
    val bgElevated: Color,
    val bgInput: Color,
    val border: Color,
    val borderStrong: Color,
    val textPrimary: Color,
    val textSecondary: Color,
    val textMuted: Color,
    val accent: Color,
    val accentText: Color,
    val accentSoft: Color,
    val success: Color,
    val successBg: Color,
    val warning: Color,
    val warningBg: Color,
    val error: Color,
    val errorBg: Color,
)

object FetchThemes {
    val Claude = FetchThemePalette(
        id = "claude",
        name = "Claude-inspired",
        subtitle = "Warm off-white with muted terracotta accents",
        isDark = false,
        bgApp = Color(0xFFFAF8F5),
        bgSurface = Color(0xFFF3EFE8),
        bgCard = Color(0xFFFFFDF9),
        bgElevated = Color(0xFFEFEAE0),
        bgInput = Color(0xFFFFFFFF),
        border = Color(0xFFE5DFD3),
        borderStrong = Color(0xFFD4CCC0),
        textPrimary = Color(0xFF1F1E1C),
        textSecondary = Color(0xFF5B5750),
        textMuted = Color(0xFF8C857B),
        accent = Color(0xFFC96442),
        accentText = Color(0xFFFFFFFF),
        accentSoft = Color(0xFFF5E5DE),
        success = Color(0xFF2E7D5B),
        successBg = Color(0xFFE6F3EC),
        warning = Color(0xFFB4691E),
        warningBg = Color(0xFFF8EDE0),
        error = Color(0xFFC2413B),
        errorBg = Color(0xFFF9E7E6),
    )

    val Classy = FetchThemePalette(
        id = "classy",
        name = "Classy",
        subtitle = "Refined warm grays and understated bronze",
        isDark = false,
        bgApp = Color(0xFFF3F1ED),
        bgSurface = Color(0xFFEAE6DF),
        bgCard = Color(0xFFFFFFFF),
        bgElevated = Color(0xFFE4DFD6),
        bgInput = Color(0xFFFAF9F7),
        border = Color(0xFFDBD5CA),
        borderStrong = Color(0xFFC7BFB2),
        textPrimary = Color(0xFF22201D),
        textSecondary = Color(0xFF5A554D),
        textMuted = Color(0xFF8A8378),
        accent = Color(0xFF78624D),
        accentText = Color(0xFFFFFFFF),
        accentSoft = Color(0xFFEDE7E0),
        success = Color(0xFF2F7356),
        successBg = Color(0xFFE7F1EC),
        warning = Color(0xFFA66A24),
        warningBg = Color(0xFFF5ECDF),
        error = Color(0xFFB5443E),
        errorBg = Color(0xFFF6E8E7),
    )

    val Minimal = FetchThemePalette(
        id = "minimal",
        name = "Minimal",
        subtitle = "Crisp white canvas with hairline borders",
        isDark = false,
        bgApp = Color(0xFFFFFFFF),
        bgSurface = Color(0xFFF9FAFB),
        bgCard = Color(0xFFFFFFFF),
        bgElevated = Color(0xFFF3F4F6),
        bgInput = Color(0xFFFFFFFF),
        border = Color(0xFFE5E7EB),
        borderStrong = Color(0xFFD1D5DB),
        textPrimary = Color(0xFF111827),
        textSecondary = Color(0xFF4B5563),
        textMuted = Color(0xFF9CA3AF),
        accent = Color(0xFF18181B),
        accentText = Color(0xFFFFFFFF),
        accentSoft = Color(0xFFF1F2F4),
        success = Color(0xFF15803D),
        successBg = Color(0xFFECFDF3),
        warning = Color(0xFFB45309),
        warningBg = Color(0xFFFFFBEB),
        error = Color(0xFFDC2626),
        errorBg = Color(0xFFFEF2F2),
    )

    val Dark = FetchThemePalette(
        id = "dark",
        name = "Dark",
        subtitle = "Deep charcoal with subtle contrast",
        isDark = true,
        bgApp = Color(0xFF151619),
        bgSurface = Color(0xFF1B1D22),
        bgCard = Color(0xFF1E2026),
        bgElevated = Color(0xFF252830),
        bgInput = Color(0xFF181A1F),
        border = Color(0xFF2B2F39),
        borderStrong = Color(0xFF3B404E),
        textPrimary = Color(0xFFECEEF2),
        textSecondary = Color(0xFFA1A7B5),
        textMuted = Color(0xFF6E7484),
        accent = Color(0xFF6B7FE3),
        accentText = Color(0xFFFFFFFF),
        accentSoft = Color(0xFF262B47),
        success = Color(0xFF34D399),
        successBg = Color(0xFF142C24),
        warning = Color(0xFFFBBF24),
        warningBg = Color(0xFF2B2413),
        error = Color(0xFFF87171),
        errorBg = Color(0xFF2E181A),
    )

    val Midnight = FetchThemePalette(
        id = "midnight",
        name = "Midnight",
        subtitle = "Near-black navy with cool understated accents",
        isDark = true,
        bgApp = Color(0xFF0B0E14),
        bgSurface = Color(0xFF101520),
        bgCard = Color(0xFF121825),
        bgElevated = Color(0xFF182032),
        bgInput = Color(0xFF0E131E),
        border = Color(0xFF1E273B),
        borderStrong = Color(0xFF2C3854),
        textPrimary = Color(0xFFEAF0FA),
        textSecondary = Color(0xFF97A4BC),
        textMuted = Color(0xFF606F89),
        accent = Color(0xFF4F8BFF),
        accentText = Color(0xFFFFFFFF),
        accentSoft = Color(0xFF172745),
        success = Color(0xFF34D399),
        successBg = Color(0xFF0E2620),
        warning = Color(0xFFFBBF24),
        warningBg = Color(0xFF272010),
        error = Color(0xFFFB7185),
        errorBg = Color(0xFF2A141D),
    )

    val all: List<FetchThemePalette> = listOf(Claude, Classy, Minimal, Dark, Midnight)

    fun byId(id: String): FetchThemePalette =
        all.firstOrNull { it.id == id } ?: Claude
}

val LocalFetchColors = staticCompositionLocalOf { FetchThemes.Claude }

private val FetchTypography = Typography(
    headlineSmall = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 20.sp,
        lineHeight = 26.sp,
    ),
    titleMedium = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.SemiBold,
        fontSize = 15.sp,
        lineHeight = 20.sp,
    ),
    bodyMedium = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Normal,
        fontSize = 13.sp,
        lineHeight = 19.sp,
    ),
    bodySmall = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Normal,
        fontSize = 12.sp,
        lineHeight = 16.sp,
    ),
    labelMedium = TextStyle(
        fontFamily = FontFamily.SansSerif,
        fontWeight = FontWeight.Medium,
        fontSize = 12.sp,
        lineHeight = 16.sp,
    ),
)

@Composable
fun FetchTheme(
    themeId: String,
    content: @Composable () -> Unit,
) {
    val palette = FetchThemes.byId(themeId)
    val colorScheme = if (palette.isDark) {
        darkColorScheme(
            primary = palette.accent,
            onPrimary = palette.accentText,
            primaryContainer = palette.accentSoft,
            onPrimaryContainer = palette.textPrimary,
            background = palette.bgApp,
            onBackground = palette.textPrimary,
            surface = palette.bgCard,
            onSurface = palette.textPrimary,
            surfaceVariant = palette.bgSurface,
            onSurfaceVariant = palette.textSecondary,
            outline = palette.border,
            outlineVariant = palette.borderStrong,
            error = palette.error,
            onError = Color.White,
        )
    } else {
        lightColorScheme(
            primary = palette.accent,
            onPrimary = palette.accentText,
            primaryContainer = palette.accentSoft,
            onPrimaryContainer = palette.textPrimary,
            background = palette.bgApp,
            onBackground = palette.textPrimary,
            surface = palette.bgCard,
            onSurface = palette.textPrimary,
            surfaceVariant = palette.bgSurface,
            onSurfaceVariant = palette.textSecondary,
            outline = palette.border,
            outlineVariant = palette.borderStrong,
            error = palette.error,
            onError = Color.White,
        )
    }

    CompositionLocalProvider(LocalFetchColors provides palette) {
        MaterialTheme(
            colorScheme = colorScheme,
            typography = FetchTypography,
            content = content,
        )
    }
}
