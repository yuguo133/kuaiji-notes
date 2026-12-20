@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package com.kuaiji.app.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kuaiji.app.util.TextUtil
import kotlin.math.cos
import kotlin.math.sin

@Composable
fun SearchIcon(onClick: () -> Unit) {
    Box(
        Modifier.size(44.dp).clip(CircleShape).clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Canvas(Modifier.size(20.dp)) {
            val sw = 1.7.dp.toPx()
            drawCircle(
                TextMuted,
                radius = size.minDimension * 0.30f,
                center = Offset(size.width * 0.42f, size.height * 0.42f),
                style = Stroke(sw),
            )
            drawLine(
                TextMuted,
                Offset(size.width * 0.64f, size.height * 0.64f),
                Offset(size.width * 0.90f, size.height * 0.90f),
                sw, StrokeCap.Round,
            )
        }
    }
}

fun copyText(ctx: Context, text: String, toast: String = "已复制") {
    try {
        val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(ClipData.newPlainText("kuaiji", text))
    } catch (_: Throwable) {
    }
}

/** 复制富文本（HTML + 纯文本兜底），可粘到 Notion / 印象笔记 / 公众号编辑器等支持富文本的地方。 */
fun copyRichText(ctx: Context, plain: String, html: String) {
    try {
        val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        cm.setPrimaryClip(ClipData.newHtmlText("kuaiji", plain, html))
    } catch (_: Throwable) {
    }
}

fun readClipboard(ctx: Context): String? {
    return try {
        val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val clip = cm.primaryClip
        if (clip != null && clip.itemCount > 0) clip.getItemAt(0).coerceToText(ctx)?.toString() else null
    } catch (_: Throwable) {
        null
    }
}

/** 文本高亮：命中词加淡蓝底 + 主色加粗。 */
@Composable
fun HighlightedText(
    text: String,
    query: String,
    modifier: Modifier = Modifier,
    style: TextStyle,
    maxLines: Int = Int.MAX_VALUE,
    overflow: androidx.compose.ui.text.style.TextOverflow = androidx.compose.ui.text.style.TextOverflow.Clip,
) {
    val needles = remember(query) {
        query.trim().split(Regex("\\s+"))
            .map { it.removePrefix("#").trim().lowercase() }
            .filter { it.isNotEmpty() }.distinct()
    }
    if (needles.isEmpty()) {
        Text(text, modifier = modifier, style = style, maxLines = maxLines, overflow = overflow)
        return
    }
    val annotated = remember(text, query) {
        buildAnnotatedString {
            val lower = text.lowercase()
            val marked = BooleanArray(text.length)
            for (needle in needles) {
                if (lower.length != text.length) break
                var start = 0
                while (true) {
                    val idx = lower.indexOf(needle, start)
                    if (idx < 0) break
                    for (k in idx until minOf(idx + needle.length, marked.size)) marked[k] = true
                    start = idx + needle.length
                }
            }
            var i = 0
            while (i < text.length) {
                val mark = marked[i]
                var j = i + 1
                while (j < text.length && marked[j] == mark) j++
                val sub = text.substring(i, j)
                if (mark) {
                    withStyle(SpanStyle(background = PrimarySoft, color = Primary, fontWeight = FontWeight.Bold)) { append(sub) }
                } else {
                    append(sub)
                }
                i = j
            }
        }
    }
    Text(annotated, modifier = modifier, style = style, maxLines = maxLines, overflow = overflow)
}

/** 标签多选/新建弹窗（对应桌面 TagPickerDialog）。 */
@Composable
fun TagPickerDialog(
    title: String = "选择标签",
    allTags: List<String>,
    selected: List<String>,
    onDismiss: () -> Unit,
    onConfirm: (List<String>) -> Unit,
) {
    var current by remember { mutableStateOf(selected.toList()) }
    var input by remember { mutableStateOf("") }

    fun addTag(raw: String) {
        val t = raw.trim().trimStart('#').trim()
        if (t.isEmpty()) return
        if (t !in current) current = current + t
        input = ""
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Card,
        title = { Text(title, color = TextMain, fontSize = 17.sp, fontWeight = FontWeight.Bold) },
        text = {
            Column(Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState())) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    PaperField(
                        value = input,
                        onValueChange = { input = it.replace("\n", " ") },
                        placeholder = "输入新标签，点「添加」",
                        modifier = Modifier.weight(1f),
                        singleLine = true,
                        textStyle = TextStyle(fontSize = 14.sp, color = TextMain),
                    )
                    Spacer(Modifier.width(8.dp))
                    SecondaryButton("添加", onClick = { addTag(input) })
                }
                if (current.isNotEmpty()) {
                    Spacer(Modifier.height(10.dp))
                    Text("已选 ${current.size} 个", fontSize = 11.sp, color = TextMuted)
                    Spacer(Modifier.height(6.dp))
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        current.forEach { t ->
                            SelectablePill(t, selected = true) { current = current - t }
                        }
                    }
                }
                val others = allTags.filter { it !in current }
                if (others.isNotEmpty()) {
                    Spacer(Modifier.height(10.dp))
                    Text("已有标签（点一下加上）", fontSize = 11.sp, color = TextMuted)
                    Spacer(Modifier.height(6.dp))
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        others.forEach { t ->
                            SelectablePill(t, selected = false) { addTag(t) }
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = { onConfirm(current.filter { it.isNotBlank() }) }) {
                Text("确定", color = Primary, fontWeight = FontWeight.Bold)
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("取消", color = TextMuted) }
        },
    )
}

@Composable
fun SelectablePill(text: String, selected: Boolean, onClick: () -> Unit) {
    val shape = RoundedCornerShape(50)
    Box(
        Modifier
            .clip(shape)
            .background(if (selected) PrimarySoft else TagBg)
            .border(1.dp, if (selected) Primary else TagBorder, shape)
            .clickable(onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 5.dp),
    ) {
        Text(
            text,
            fontSize = 11.5.sp,
            color = if (selected) Primary else TagText,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
        )
    }
}

/** 标签编辑条：已选标签 + 建议标签 + 「+ 标签」弹窗。 */
@Composable
fun TagEditorInline(
    tags: List<String>,
    allTags: List<String>,
    label: String = "标签",
    onChange: (List<String>) -> Unit,
) {
    var picker by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth()) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(label, fontSize = 12.sp, color = TextMuted)
            Spacer(Modifier.width(8.dp))
            SelectablePill("+ 标签", selected = false) { picker = true }
            if (tags.isNotEmpty()) {
                Spacer(Modifier.width(6.dp))
                Text("${tags.size} 个", fontSize = 11.sp, color = TextMuted)
            }
        }
        if (tags.isNotEmpty()) {
            Spacer(Modifier.height(6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                tags.forEach { t -> SelectablePill(t, selected = true) { onChange(tags - t) } }
            }
        }
        // 建议标签：只从已有标签里挑没选过的，最多 3 个（对齐桌面 tagger.py）
        val suggestions = allTags.filter { it !in tags }.take(3)
        if (suggestions.isNotEmpty()) {
            Spacer(Modifier.height(6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text("建议：", fontSize = 11.sp, color = TextMuted, modifier = Modifier.padding(top = 4.dp))
                suggestions.forEach { t -> SelectablePill("+ " + t, selected = false) { onChange(tags + t) } }
            }
        }
    }
    if (picker) {
        TagPickerDialog(
            allTags = allTags,
            selected = tags,
            onDismiss = { picker = false },
            onConfirm = { onChange(it); picker = false },
        )
    }
}

/** 二级确认弹窗（删除等）。 */
@Composable
fun ConfirmDialog(
    title: String,
    message: String,
    confirmText: String = "确定",
    danger: Boolean = false,
    onDismiss: () -> Unit,
    onConfirm: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Card,
        title = { Text(title, fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextMain) },
        text = { Text(message, fontSize = 13.sp, color = TextBody, lineHeight = 20.sp) },
        confirmButton = {
            TextButton(onClick = onConfirm) {
                Text(confirmText, color = if (danger) Danger else Primary, fontWeight = FontWeight.Bold)
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("取消", color = TextMuted) } },
    )
}

/** 简单可撤销文本历史（编辑页「撤回」按钮用）。 */
class TextHistory {
    private val stack = ArrayList<Pair<String, String>>()
    fun push(title: String, body: String) {
        if (stack.lastOrNull()?.let { it.first == title && it.second == body } == true) return
        stack.add(title to body)
        if (stack.size > 40) stack.removeAt(0)
    }
    fun undo(currentTitle: String, currentBody: String): Pair<String, String>? {
        if (stack.isEmpty()) return null
        val last = stack.removeAt(stack.size - 1)
        if (last.first == currentTitle && last.second == currentBody) return undo(currentTitle, currentBody)
        return last
    }
}
