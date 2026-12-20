package com.kuaiji.app.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

// ============ 主题色板：LIGHT 与桌面 theme_tokens.py(LIGHT) 逐色对齐；DARK 对齐 theme_tokens.py(DARK) ============
// 色值是 Compose 状态：设置页切换主题时整体换肤、界面立刻重组生效。
var Bg by mutableStateOf(Color(0xFFF4F7FB)); private set
var Card by mutableStateOf(Color(0xFFFFFFFF)); private set
var Surface by mutableStateOf(Color(0xFFEDF2F9)); private set
var SurfaceDeep by mutableStateOf(Color(0xFFDFE7F1)); private set
var Primary by mutableStateOf(Color(0xFF1A5FE8)); private set
var PrimaryHover by mutableStateOf(Color(0xFF2B6CEF)); private set
var PrimaryPressed by mutableStateOf(Color(0xFF1247B8)); private set
var PrimarySoft by mutableStateOf(Color(0xFFE8F0FF)); private set
var OnPrimary by mutableStateOf(Color(0xFFFFFFFF)); private set
var AccentLine by mutableStateOf(Color(0xFF9BBCF2)); private set
var TextMain by mutableStateOf(Color(0xFF0D1726)); private set
var TextBody by mutableStateOf(Color(0xFF2B3A4D)); private set
var TextMuted by mutableStateOf(Color(0xFF5A6B7F)); private set
var Border by mutableStateOf(Color(0xFFC7D3E2)); private set
var Hairline by mutableStateOf(Color(0xFFE3EAF3)); private set
var Danger by mutableStateOf(Color(0xFFCC2A1E)); private set
var DangerSoft by mutableStateOf(Color(0xFFFDECEA)); private set
var EnLabel by mutableStateOf(Color(0xFF8194A8)); private set
var TagBg by mutableStateOf(Color(0xFFF2F6FB)); private set
var TagBorder by mutableStateOf(Color(0xFFD8E1EC)); private set
var TagText by mutableStateOf(Color(0xFF5D6B7A)); private set
var TagAccentBorder by mutableStateOf(Color(0xFF9BBCF2)); private set
var TagDangerBorder by mutableStateOf(Color(0xFFE4A9A2)); private set
var ToastBg by mutableStateOf(Color(0xFF0D1726)); private set
var ToastBorder by mutableStateOf(Color(0xFF243449)); private set
var ToastText by mutableStateOf(Color(0xFFF2F6FA)); private set

/** 当前是否为深色主题（供少量自绘/非 Compose 场景读取）。 */
var IsDarkTheme by mutableStateOf(false); private set

/** 切换主题（light / dark）。 */
fun applyThemeMode(mode: String) {
    val dark = mode == "dark"
    IsDarkTheme = dark
    if (!dark) {
        Bg = Color(0xFFF4F7FB); Card = Color(0xFFFFFFFF); Surface = Color(0xFFEDF2F9); SurfaceDeep = Color(0xFFDFE7F1)
        Primary = Color(0xFF1A5FE8); PrimaryHover = Color(0xFF2B6CEF); PrimaryPressed = Color(0xFF1247B8)
        PrimarySoft = Color(0xFFE8F0FF); OnPrimary = Color(0xFFFFFFFF); AccentLine = Color(0xFF9BBCF2)
        TextMain = Color(0xFF0D1726); TextBody = Color(0xFF2B3A4D); TextMuted = Color(0xFF5A6B7F)
        Border = Color(0xFFC7D3E2); Hairline = Color(0xFFE3EAF3)
        Danger = Color(0xFFCC2A1E); DangerSoft = Color(0xFFFDECEA); EnLabel = Color(0xFF8194A8)
        TagBg = Color(0xFFF2F6FB); TagBorder = Color(0xFFD8E1EC); TagText = Color(0xFF5D6B7A)
        TagAccentBorder = Color(0xFF9BBCF2); TagDangerBorder = Color(0xFFE4A9A2)
        ToastBg = Color(0xFF0D1726); ToastBorder = Color(0xFF243449); ToastText = Color(0xFFF2F6FA)
    } else {
        Bg = Color(0xFF0D1116); Card = Color(0xFF141A21); Surface = Color(0xFF1A2129); SurfaceDeep = Color(0xFF232C36)
        Primary = Color(0xFF48D8E6); PrimaryHover = Color(0xFF71E5EF); PrimaryPressed = Color(0xFF2FB4C2)
        PrimarySoft = Color(0xFF123039); OnPrimary = Color(0xFF06131A); AccentLine = Color(0xFF2E6E79)
        TextMain = Color(0xFFE9EFF5); TextBody = Color(0xFFCBD5E0); TextMuted = Color(0xFF8A98A8)
        Border = Color(0xFF2A343F); Hairline = Color(0xFF1F282F)
        Danger = Color(0xFFFF5C63); DangerSoft = Color(0xFF331A1E); EnLabel = Color(0xFF5E7183)
        TagBg = Color(0xFF161D24); TagBorder = Color(0xFF2A343F); TagText = Color(0xFF9CABBA)
        TagAccentBorder = Color(0xFF2E6E79); TagDangerBorder = Color(0xFF5A2B30)
        ToastBg = Color(0xFF1E2831); ToastBorder = Color(0xFF33414E); ToastText = Color(0xFFEDF4FA)
    }
}

// 旧名字保留成别名（getter 形式，跟随换肤），避免其它文件引用不到
val Blue get() = Primary
val BgColor get() = Bg
val CardBg get() = Card
val TextSub get() = TextBody

// 手机端按体验反馈整体「圆角柔化」：卡片 16dp、控件 12dp，标签/搜索框走胶囊形。
val RadiusCard = 16.dp
val RadiusCtl = 12.dp

// 桌面版「记笔记」入口页每次进入随机换一句的励志短句（原文 QUOTES）
val QUOTES = listOf(
    "记录，是思考的开始。",
    "今天记下的，明天会发光。",
    "灵感稍纵即逝，快记把它留下。",
    "积少成多，每一条都算数。",
    "不积跬步，无以至千里。",
    "好记性不如烂笔头，何况是快记。",
    "让知识有迹可循。",
    "专注当下，其余交给快记。",
)

@Composable
fun KuaijiTheme(content: @Composable () -> Unit) {
    val scheme = if (IsDarkTheme) {
        darkColorScheme(
            primary = Primary,
            onPrimary = OnPrimary,
            secondary = PrimaryPressed,
            background = Bg,
            surface = Card,
            onBackground = TextMain,
            onSurface = TextMain,
            onSurfaceVariant = TextMuted,
            outline = Border,
            outlineVariant = Hairline,
            error = Danger,
        )
    } else {
        lightColorScheme(
            primary = Primary,
            onPrimary = OnPrimary,
            secondary = PrimaryPressed,
            background = Bg,
            surface = Card,
            onBackground = TextMain,
            onSurface = TextMain,
            onSurfaceVariant = TextMuted,
            outline = Border,
            outlineVariant = Hairline,
            error = Danger,
        )
    }
    MaterialTheme(colorScheme = scheme, content = content)
}