package com.kuaiji.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.cos
import kotlin.math.sin

// ============================================================ 顶栏（蓝竖标 + 中文层名 + 英文小标）

@Composable
fun KTopBar(
    title: String,
    en: String,
    onBack: (() -> Unit)? = null,
    actions: @Composable RowScope.() -> Unit = {},
) {
    Row(
        Modifier
            .fillMaxWidth()
            .background(Bg)
            .statusBarsPadding()
            .height(52.dp)
            .padding(start = if (onBack != null) 4.dp else 20.dp, end = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (onBack != null) {
            Box(
                Modifier
                    .size(40.dp)
                    .clip(CircleShape)
                    .clickable(onClick = onBack),
                contentAlignment = Alignment.Center,
            ) {
                Canvas(Modifier.size(20.dp)) {
                    val w = 1.9.dp.toPx()
                    drawLine(
                        TextMain,
                        Offset(size.width * 0.62f, size.height * 0.14f),
                        Offset(size.width * 0.28f, size.height * 0.5f),
                        w, StrokeCap.Round,
                    )
                    drawLine(
                        TextMain,
                        Offset(size.width * 0.28f, size.height * 0.5f),
                        Offset(size.width * 0.62f, size.height * 0.86f),
                        w, StrokeCap.Round,
                    )
                }
            }
            Spacer(Modifier.width(2.dp))
        } else {
            Box(
                Modifier
                    .width(4.dp)
                    .height(20.dp)
                    .background(Primary, RoundedCornerShape(50))
            )
            Spacer(Modifier.width(10.dp))
        }
        Text(title, fontSize = 18.sp, fontWeight = FontWeight.Bold, color = TextMain)
        Spacer(Modifier.width(8.dp))
        Text(en, fontSize = 9.sp, color = EnLabel, letterSpacing = 1.2.sp, fontWeight = FontWeight.Medium)
        Spacer(Modifier.weight(1f))
        actions()
    }
}

/** 顶栏右侧的齿轮（设置入口）。 */
@Composable
fun SettingsIcon(onClick: () -> Unit) {
    Box(
        Modifier
            .size(44.dp)
            .clip(CircleShape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Canvas(Modifier.size(22.dp)) {
            val w = 1.6.dp.toPx()
            val c = center
            val r = size.minDimension
            drawCircle(TextMuted, radius = r * 0.27f, center = c, style = Stroke(w))
            for (i in 0 until 8) {
                val a = Math.toRadians((i * 45).toDouble())
                val x1 = c.x + cos(a).toFloat() * r * 0.30f
                val y1 = c.y + sin(a).toFloat() * r * 0.30f
                val x2 = c.x + cos(a).toFloat() * r * 0.42f
                val y2 = c.y + sin(a).toFloat() * r * 0.42f
                drawLine(TextMuted, Offset(x1, y1), Offset(x2, y2), w, StrokeCap.Round)
            }
        }
    }
}

// ============================================================ 底部三格导航（记笔记 / 笔记工坊 / 笔记库）

@Composable
fun BottomNavBar(active: Int, onSelect: (Int) -> Unit) {
    val items = listOf(
        Pair("记笔记", "NOTE"),
        Pair("笔记工坊", "WORKSHOP"),
        Pair("笔记库", "LIBRARY"),
    )
    Column(
        Modifier
            .fillMaxWidth()
            .background(Card)
            .navigationBarsPadding()
    ) {
        Box(Modifier.fillMaxWidth().height(1.dp).background(Hairline))
        Row(Modifier.fillMaxWidth().height(72.dp)) {
            items.forEachIndexed { i, (zh, en) ->
                val on = i == active
                val col = if (on) Primary else TextMuted
                val interaction = remember { MutableInteractionSource() }
                Box(
                    Modifier
                        .weight(1f)
                        .fillMaxHeight()
                        .clickable(interactionSource = interaction, indication = null) { onSelect(i) },
                    contentAlignment = Alignment.TopCenter,
                ) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        // 顶部指示条：悬浮小胶囊（圆角柔化）
                        Box(Modifier.height(12.dp), contentAlignment = Alignment.Center) {
                            Box(
                                Modifier
                                    .width(26.dp)
                                    .height(4.dp)
                                    .background(if (on) Primary else Color.Transparent, RoundedCornerShape(50))
                            )
                        }
                        NavIcon(i, col, Modifier.size(22.dp))
                        Spacer(Modifier.height(4.dp))
                        Text(
                            zh,
                            fontSize = 12.sp,
                            color = col,
                            fontWeight = if (on) FontWeight.Bold else FontWeight.Normal,
                            lineHeight = 16.sp,
                        )
                        Spacer(Modifier.height(2.dp))
                        Text(
                            en,
                            fontSize = 8.5.sp,
                            color = EnLabel,
                            letterSpacing = 1.4.sp,
                            lineHeight = 11.sp,
                            fontWeight = FontWeight.Medium,
                        )
                    }
                }
            }
        }
    }
}

/** 桌面底部导航的手绘单线图标：0 笔 / 1 扳手 / 2 书架。 */
@Composable
fun NavIcon(kind: Int, color: Color, modifier: Modifier = Modifier) {
    Canvas(modifier) {
        val u = size.width / 24f
        val sw = 1.7.dp.toPx()
        val stroke = Stroke(width = sw, cap = StrokeCap.Round, join = StrokeJoin.Round)
        when (kind) {
            0 -> {
                // 笔：一笔三折的三角笔尖
                val path = Path().apply {
                    moveTo(4.4f * u, 19.6f * u)
                    quadraticTo(3.2f * u, 21.2f * u, 5.0f * u, 20.4f * u)
                    lineTo(17.4f * u, 6.2f * u)
                    quadraticTo(18.4f * u, 5.1f * u, 20.2f * u, 4.8f * u)
                    quadraticTo(21.4f * u, 4.7f * u, 21.0f * u, 6.4f * u)
                    lineTo(20.4f * u, 15.6f * u)
                    quadraticTo(20.2f * u, 17.2f * u, 18.8f * u, 16.4f * u)
                    lineTo(5.6f * u, 19.0f * u)
                    close()
                }
                drawPath(path, color, style = stroke)
            }
            1 -> {
                // 扳手：右上开口的圆钳口 + 斜向左下的柄（和放大镜区分开）
                drawArc(
                    color = color,
                    startAngle = 0f,
                    sweepAngle = 270f,
                    useCenter = false,
                    topLeft = Offset(9.6f * u, 4.4f * u),
                    size = Size(10.0f * u, 10.0f * u),
                    style = stroke,
                )
                // 钳口的 U 形缺口：从弧线两端往圆心方向各切一小段
                drawLine(color, Offset(19.6f * u, 9.4f * u), Offset(16.9f * u, 9.4f * u), strokeWidth = sw, cap = StrokeCap.Round)
                drawLine(color, Offset(14.6f * u, 4.4f * u), Offset(14.6f * u, 7.1f * u), strokeWidth = sw, cap = StrokeCap.Round)
                drawLine(
                    color,
                    Offset(11.2f * u, 12.8f * u),
                    Offset(4.2f * u, 19.8f * u),
                    strokeWidth = sw, cap = StrokeCap.Round,
                )
            }
            else -> {
                // 书架：外框 + 一层横板 + 一本竖书
                drawRoundRect(
                    color,
                    topLeft = Offset(2.6f * u, 4.2f * u),
                    size = Size(18.8f * u, 16.8f * u),
                    cornerRadius = CornerRadius(4.5f * u, 4.5f * u),
                    style = stroke,
                )
                drawLine(color, Offset(2.6f * u, 10.2f * u), Offset(21.4f * u, 10.2f * u), strokeWidth = sw, cap = StrokeCap.Round)
                drawLine(color, Offset(9.0f * u, 10.2f * u), Offset(9.0f * u, 21.0f * u), strokeWidth = sw, cap = StrokeCap.Round)
            }
        }
    }
}

// ============================================================ 小圆片 / 标签

enum class ChipTone { Normal, Accent, Danger }

@Composable
fun TagChip(text: String, tone: ChipTone = ChipTone.Normal) {
    val bg = when (tone) {
        ChipTone.Accent -> PrimarySoft
        ChipTone.Danger -> DangerSoft
        ChipTone.Normal -> TagBg
    }
    val border = when (tone) {
        ChipTone.Accent -> TagAccentBorder
        ChipTone.Danger -> TagDangerBorder
        ChipTone.Normal -> TagBorder
    }
    val fg = when (tone) {
        ChipTone.Accent -> Primary
        ChipTone.Danger -> Danger
        ChipTone.Normal -> TagText
    }
    Box(
        Modifier
            .background(bg, RoundedCornerShape(50))
            .border(1.dp, border, RoundedCornerShape(50))
            .padding(horizontal = 8.dp, vertical = 2.5.dp)
    ) {
        Text(text, fontSize = 10.sp, color = fg, lineHeight = 13.sp)
    }
}

// ============================================================ 输入框（自己画的纸面输入框：文字颜色永远写死，不靠默认值）

@Composable
fun PaperField(
    value: String,
    onValueChange: (String) -> Unit,
    placeholder: String,
    modifier: Modifier = Modifier,
    singleLine: Boolean = false,
    textStyle: TextStyle = TextStyle(fontSize = 15.sp, color = TextMain, lineHeight = 24.sp),
    minHeight: Dp = 0.dp,
    focusRequester: FocusRequester? = null,
) {
    var focused by remember { mutableStateOf(false) }
    var mod = modifier.onFocusChanged { focused = it.isFocused }
    if (focusRequester != null) mod = mod.focusRequester(focusRequester)
    BasicTextField(
        value = value,
        onValueChange = onValueChange,
        modifier = mod,
        singleLine = singleLine,
        textStyle = textStyle,
        cursorBrush = SolidColor(Primary),
        decorationBox = { inner ->
            Box(
                Modifier
                    .fillMaxWidth()
                    .then(if (minHeight > 0.dp) Modifier.heightIn(min = minHeight) else Modifier)
                    .background(Card, RoundedCornerShape(RadiusCtl))
                    .border(1.dp, if (focused) Primary else Border, RoundedCornerShape(RadiusCtl))
                    .padding(horizontal = 14.dp, vertical = 12.dp)
            ) {
                if (value.isEmpty()) {
                    Text(placeholder, style = textStyle.copy(color = TextMuted))
                }
                inner()
            }
        },
    )
}

// ============================================================ 按钮

@Composable
fun PrimaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
) {
    val bg = if (enabled) Primary else SurfaceDeep
    val fg = if (enabled) OnPrimary else TextMuted
    Box(
        modifier
            .height(44.dp)
            .clip(RoundedCornerShape(RadiusCtl))
            .background(bg)
            .clickable(enabled = enabled, onClick = onClick)
            .padding(horizontal = 16.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(text, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = fg)
    }
}

/** 次要按钮：白底细边（删除 / 丢弃等）。 */
@Composable
fun SecondaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    danger: Boolean = false,
) {
    Box(
        modifier
            .height(44.dp)
            .clip(RoundedCornerShape(RadiusCtl))
            .background(if (danger) DangerSoft else Card)
            .border(1.dp, if (danger) Danger else Border, RoundedCornerShape(RadiusCtl))
            .clickable(onClick = onClick)
            .padding(horizontal = 14.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text,
            fontSize = 14.sp,
            fontWeight = if (danger) FontWeight.Bold else FontWeight.Medium,
            color = if (danger) Danger else TextBody,
        )
    }
}

/** 编辑页底部操作栏：随键盘抬起来，不挡输入框。 */
@Composable
fun BottomActionBar(content: @Composable RowScope.() -> Unit) {
    Column(
        Modifier
            .fillMaxWidth()
            .background(Card)
            .navigationBarsPadding()
            .imePadding()
    ) {
        Box(Modifier.fillMaxWidth().height(1.dp).background(Hairline))
        Row(
            Modifier
                .fillMaxWidth()
                .padding(horizontal = 16.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
            content = content,
        )
    }
}

/** 圆形「＋」按钮（桌面 RoundPlusButton 的安卓版）。 */
@Composable
fun RoundPlusButton(onClick: () -> Unit, modifier: Modifier = Modifier) {
    Box(
        modifier
            .size(56.dp)
            .clip(CircleShape)
            .background(Primary)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Canvas(Modifier.size(22.dp)) {
            val w = 2.2.dp.toPx()
            drawLine(Color.White, Offset(size.width * 0.5f, size.height * 0.12f), Offset(size.width * 0.5f, size.height * 0.88f), w, StrokeCap.Round)
            drawLine(Color.White, Offset(size.width * 0.12f, size.height * 0.5f), Offset(size.width * 0.88f, size.height * 0.5f), w, StrokeCap.Round)
        }
    }
}

