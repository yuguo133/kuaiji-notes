package com.kuaiji.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kuaiji.app.data.Note
import com.kuaiji.app.data.NoteBus
import com.kuaiji.app.util.SearchHit
import com.kuaiji.app.util.TextUtil
import com.kuaiji.app.util.TimeFmt

/**
 * 对应桌面 SearchPalette：任意页呼出。
 * 模糊搜索：标题 / 正文 / 标签 / 图片信息（OCR 原始文字、图表代码、表格数据、公式、文件名），
 * 支持多关键词（词序无关）、跳字缩写、错别字容错；`#标签` 过滤可叠加关键词；空输入显示最近几条。
 */
@Composable
fun SearchScreen(vm: MainViewModel, onOpenNote: (Long) -> Unit, onClose: () -> Unit) {
    var input by remember { mutableStateOf("") }
    var scope by remember { mutableStateOf("all") }
    var scopeOpen by remember { mutableStateOf(false) }
    val version by NoteBus.version.collectAsState()
    val focus = remember { FocusRequester() }
    LaunchedEffect(Unit) {
        try { focus.requestFocus() } catch (_: Throwable) {}
    }

    val tokens = remember(input) { input.trim().split(Regex("\\s+")).filter { it.isNotEmpty() } }
    val tagTerms = tokens.filter { it.startsWith("#") && it.length > 1 }.map { it.removePrefix("#") }
    val keyword = tokens.filter { !it.startsWith("#") }.joinToString(" ")

    val results: List<SearchHit> = remember(input, scope, version) {
        val base = vm.searchHits(keyword, scope)
        if (tagTerms.isEmpty()) base else base.filter { h ->
            val n = h.note
            tagTerms.all { t ->
                n.tags.any { it.contains(t, ignoreCase = true) } ||
                    n.category.contains(t, ignoreCase = true)
            }
        }.take(80)
    }
    val hitTag = remember(tagTerms, results) {
        if (tagTerms.isEmpty()) "" else results.firstOrNull()?.let { h ->
            val n = h.note
            (n.tags + n.category).firstOrNull { c -> tagTerms.any { c.contains(it, ignoreCase = true) } } ?: ""
        } ?: ""
    }
    val hasFuzzy = remember(results, keyword) { keyword.isNotBlank() && results.any { it.fuzzy } }

    Column(Modifier.fillMaxSize().background(Bg)) {
        KTopBar("搜索笔记", "SEARCH", onBack = onClose)
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Box(
                Modifier
                    .weight(1f)
                    .height(44.dp)
                    .background(Card, RoundedCornerShape(50))
                    .border(1.dp, Primary, RoundedCornerShape(50))
                    .padding(horizontal = 16.dp),
                contentAlignment = Alignment.CenterStart,
            ) {
                BasicTextField(
                    value = input,
                    onValueChange = { input = it.replace("\n", " ") },
                    modifier = Modifier.fillMaxWidth().focusRequester(focus),
                    singleLine = true,
                    textStyle = TextStyle(fontSize = 14.sp, color = TextMain),
                    cursorBrush = SolidColor(Primary),
                    decorationBox = { inner ->
                        if (input.isEmpty()) Text("搜标题/正文/标签/图片信息，支持模糊匹配", fontSize = 13.sp, color = TextMuted)
                        inner()
                    },
                )
            }
            SelectablePill("范围:" + scopeLabel(scope), selected = true) { scopeOpen = true }
        }
        if (input.isBlank()) {
            Text("最近笔记", fontSize = 11.sp, color = TextMuted, modifier = Modifier.padding(horizontal = 20.dp, vertical = 4.dp))
        } else {
            Text(
                "找到 ${results.size} 条" + (if (hasFuzzy) " · 含模糊匹配" else "") +
                    (if (hitTag.isNotBlank()) " · 标签命中：$hitTag" else if (tagTerms.isNotEmpty()) " · #${tagTerms.joinToString(" #")}" else ""),
                fontSize = 11.sp, color = TextMuted, modifier = Modifier.padding(horizontal = 20.dp, vertical = 4.dp),
            )
        }
        LazyColumn(
            Modifier.fillMaxSize(),
            contentPadding = androidx.compose.foundation.layout.PaddingValues(start = 16.dp, end = 16.dp, top = 4.dp, bottom = 30.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (results.isEmpty()) {
                item {
                    Text(
                        when {
                            input.isBlank() -> "笔记库还是空的"
                            scope == "image" -> "没有找到匹配的图片信息（试试搜索 OCR 里的字、图表代码、表格内容、公式或「有图」「表格」）"
                            else -> "没有找到匹配的笔记（可试试少打一个字，或切到「全部 / 图片」范围）"
                        },
                        fontSize = 14.sp, color = TextBody, modifier = Modifier.padding(top = 30.dp).fillMaxWidth(),
                    )
                }
            }
            items(results, key = { it.note.id }) { h ->
                SearchResultCard(h, keyword, tagTerms) { onOpenNote(h.note.id) }
            }
        }
    }
    if (scopeOpen) {
        ActionHubDialog(
            title = "搜索范围",
            subtitle = "只搜哪一部分内容？默认「全部」会同时查标题、正文、标签和图片信息",
            onDismiss = { scopeOpen = false },
            sections = listOf(
                HubSection("范围", listOf(
                    "all" to ("全部" to "标题 + 正文 + 标签 / 分类 + 图片信息"),
                    "title" to ("标题" to "只搜标题"),
                    "body" to ("正文" to "只搜正文"),
                    "tags" to ("标签" to "只搜标签 / 分类"),
                    "image" to ("图片" to "只搜图片信息：图中文字 OCR / 图表代码 / 表格数据 / 公式 / 文件名"),
                ).map { (k, pair) ->
                    HubOption(
                        title = pair.first, subtitle = pair.second,
                        badge = scopeLabel(k),
                        selected = scope == k,
                        onClick = { scope = k; scopeOpen = false },
                    )
                }),
            ),
        )
    }
}

private fun scopeLabel(s: String): String = when (s) {
    "title" -> "标题"; "body" -> "正文"; "tags" -> "标签"; "image" -> "图片"; else -> "全部"
}

@Composable
private fun SearchResultCard(hit: SearchHit, keyword: String, tags: List<String>, onClick: () -> Unit) {
    val n: Note = hit.note
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(RadiusCard))
            .background(Card)
            .border(1.dp, Hairline, RoundedCornerShape(RadiusCard))
            .clickable(onClick = onClick)
            .padding(horizontal = 12.dp, vertical = 10.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            HighlightedText(
                n.title.ifBlank { "无标题" }, keyword,
                modifier = Modifier.weight(1f),
                style = TextStyle(fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = if (n.title.isBlank()) TextMuted else TextMain),
                maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
            if (hit.fuzzy) { Spacer(Modifier.width(6.dp)); TagChip("≈ 模糊", ChipTone.Accent) }
            if (n.pinned) { Spacer(Modifier.width(6.dp)); TagChip("置顶", ChipTone.Accent) }
        }
        // 图片/小工具信息命中：直接展示命中的那段原文（图中文字 / 图表代码 / 表格内容 / 图片文件名）
        if (hit.imageSnippet.isNotBlank()) {
            Spacer(Modifier.height(4.dp))
            HighlightedText(
                hit.imageSnippet, keyword,
                style = TextStyle(fontSize = 12.sp, color = TextBody, lineHeight = 18.sp),
                maxLines = 2, overflow = TextOverflow.Ellipsis,
            )
        }
        if (n.body.isNotBlank()) {
            Spacer(Modifier.height(4.dp))
            HighlightedText(
                TextUtil.preview(n.body, if (hit.imageSnippet.isNotBlank()) 60 else 100), keyword,
                style = TextStyle(fontSize = 12.sp, color = TextMuted, lineHeight = 18.sp),
                maxLines = if (hit.imageSnippet.isNotBlank()) 1 else 2, overflow = TextOverflow.Ellipsis,
            )
        }
        Spacer(Modifier.height(6.dp))
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(TimeFmt.friendly(n.updatedAt), fontSize = 11.sp, color = TextMuted)
            if (n.category.isNotBlank()) TagChip(n.category, if (n.category == "灵光一现") ChipTone.Danger else ChipTone.Normal)
            // 图片侧标签：有图 / 图中文字 / 图表 / 表格 / 公式
            hit.imageLabels.take(3).forEach { lb ->
                TagChip(lb, if (keyword.isNotBlank() && hit.field == "image") ChipTone.Accent else ChipTone.Normal)
            }
            n.tags.take(3).forEach { t ->
                val hitTag = tags.any { t.contains(it, ignoreCase = true) || it.contains(t, ignoreCase = true) }
                TagChip(t, if (hitTag) ChipTone.Accent else ChipTone.Normal)
            }
            if (n.needsReview) TagChip("待核对", ChipTone.Danger)
        }
    }
}