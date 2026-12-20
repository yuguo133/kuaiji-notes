package com.kuaiji.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** 二级操作中心里的一项：标题 + 一句说明（去哪 / 生成什么），点击进入下一步。 */
data class HubOption(
    val title: String,
    val subtitle: String = "",
    val badge: String = "",
    val danger: Boolean = false,
    val enabled: Boolean = true,
    val selected: Boolean = false,
    val onClick: () -> Unit,
)

/** 二级操作中心的分组（如「笔记软件」「办公文档」「危险操作」）。 */
data class HubSection(val title: String, val options: List<HubOption>)

/**
 * 统一二级操作中心：所有「先选要做什么，再继续下一步」的弹窗都用它。
 * 圆角卡片 + 分组标题 + 说明文字，避免把一长排平铺按钮直接摊在主界面上。
 */
@Composable
fun ActionHubDialog(
    title: String,
    subtitle: String = "",
    sections: List<HubSection>,
    onDismiss: () -> Unit,
    leading: (@Composable ColumnScope.() -> Unit)? = null,
    confirmText: String = "关闭",
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Card,
        title = {
            Column {
                Text(title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextMain)
                if (subtitle.isNotBlank()) {
                    Spacer(Modifier.height(4.dp))
                    Text(subtitle, fontSize = 11.5.sp, color = TextMuted, lineHeight = 17.sp)
                }
            }
        },
        text = {
            Column(Modifier.fillMaxWidth().testTag("hub_scroll").heightIn(max = 470.dp).verticalScroll(rememberScrollState())) {
                leading?.invoke(this)
                sections.forEachIndexed { si, section ->
                    if (si > 0 || leading != null) Spacer(Modifier.height(12.dp))
                    Text(
                        section.title,
                        fontSize = 11.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = TextMuted,
                        letterSpacing = 0.8.sp,
                        modifier = Modifier.padding(start = 2.dp, bottom = 6.dp),
                    )
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        section.options.forEach { opt -> HubOptionRow(opt) }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = onDismiss) { Text(confirmText, color = TextMuted) }
        },
    )
}

@Composable
private fun HubOptionRow(opt: HubOption) {
    val shape = RoundedCornerShape(12.dp)
    Row(
        Modifier
            .fillMaxWidth()
            .alpha(if (opt.enabled) 1f else 0.45f)
            .clip(shape)
            .background(
                when {
                    opt.danger -> DangerSoft
                    opt.selected -> PrimarySoft
                    else -> Surface
                }
            )
            .border(
                1.dp,
                when {
                    opt.danger -> Danger.copy(alpha = 0.35f)
                    opt.selected -> Primary
                    else -> Hairline
                },
                shape,
            )
            .clickable(enabled = opt.enabled, onClick = opt.onClick)
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    opt.title,
                    fontSize = 14.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = if (opt.danger) Danger else if (opt.selected) Primary else TextMain,
                )
                if (opt.badge.isNotBlank()) {
                    Spacer(Modifier.width(6.dp))
                    TagChip(opt.badge, if (opt.danger) ChipTone.Danger else ChipTone.Accent)
                }
            }
            if (opt.subtitle.isNotBlank()) {
                Spacer(Modifier.height(3.dp))
                Text(opt.subtitle, fontSize = 11.5.sp, color = TextMuted, lineHeight = 16.5.sp)
            }
        }
        Spacer(Modifier.width(8.dp))
        Text(
            if (opt.selected) "✓" else "›",
            fontSize = if (opt.selected) 15.sp else 20.sp,
            fontWeight = if (opt.selected) FontWeight.Bold else FontWeight.Normal,
            color = if (opt.danger) Danger else if (opt.selected) Primary else TextMuted,
        )
    }
}