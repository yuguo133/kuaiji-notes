package com.kuaiji.app.ui

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kuaiji.app.data.AppSettings
import com.kuaiji.app.data.Note
import com.kuaiji.app.util.Dates
import com.kuaiji.app.util.ImageUtil
import com.kuaiji.app.util.Review
import com.kuaiji.app.util.TextUtil
import com.kuaiji.app.util.TimeFmt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import java.time.LocalDate

/**
 * 第 3 层「笔记库」：搜索（范围可选）+ 视图筛选（全部/今天/到期/未核对）+ 标签圆片
 * + 今日复习/今日一句/闪卡入口 + 编号卡片（长按快速编辑/复制/置顶）。
 */
@Composable
fun LibraryScreen(
    vm: MainViewModel,
    notes: List<Note>,
    allNotes: List<Note>,
    query: String,
    tag: String,
    view: String,
    onOpenNote: (Long) -> Unit,
    onOpenReview: () -> Unit,
    onOpenFlashcards: () -> Unit,
    onOpenSettings: () -> Unit,
    onOpenSearch: () -> Unit,
) {
    val ctx = LocalContext.current
    val dueCards by vm.dueCards.collectAsState()
    var input by remember { mutableStateOf(query) }
    var scope by remember { mutableStateOf(AppSettings.searchScope) }
    var filterOpen by remember { mutableStateOf(false) }
    var menuNote by remember { mutableStateOf<Note?>(null) }
    var pendingQuickNote by remember { mutableStateOf<Note?>(null) }
    var quickEditNote by remember { mutableStateOf<Note?>(null) }

    // 先让长按菜单完全关掉，再开快速编辑弹窗：避免两个 Dialog 同帧交接造成窗口焦点抖动
    LaunchedEffect(menuNote) {
        if (menuNote == null) {
            pendingQuickNote?.let { quickEditNote = it; pendingQuickNote = null }
        }
    }

    LaunchedEffect(input) {
        if (input != query) {
            delay(180)
            vm.setQuery(input)
        }
    }

    val tags = remember(allNotes, tag) {
        val ts = allNotes.flatMap { n ->
            buildList {
                if (n.category.isNotBlank()) add(n.category)
                addAll(n.tags)
            }
        }.distinct()
        if (tag != "全部" && tag !in ts) listOf(tag) + ts else ts
    }
    val today = LocalDate.now()
    val dueCount = remember(allNotes) { allNotes.count { it.dueOpen } }
    val uncheckedCount = remember(allNotes) { allNotes.count { it.needsReview } }

    val shown = remember(notes, tag, view, today) {
        notes.filter { n ->
            val tagOk = tag == "全部" || n.category == tag || n.tags.contains(tag)
            val viewOk = when (view) {
                "today" -> Review.inTodayView(n, today)
                "due" -> n.dueOpen
                "unchecked" -> n.needsReview
                else -> true
            }
            tagOk && viewOk
        }
    }

    val filterCount = listOf(tag != "全部", view != "all", scope != "all").count { it }
    val filterSummary = buildString {
        append("视图：").append(when (view) { "today" -> "今天"; "due" -> "到期 $dueCount"; "unchecked" -> "未核对 $uncheckedCount"; else -> "全部" })
        append(" · 标签：").append(if (tag == "全部") "全部" else tag)
        append(" · 范围：").append(scopeLabel(scope))
    }

    Box(Modifier.fillMaxSize().background(Bg)) {
        Column(Modifier.fillMaxSize()) {
        KTopBar("笔记库", "LIBRARY", actions = {
            SearchIcon(onOpenSearch)
            SettingsIcon(onOpenSettings)
        })
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Box(Modifier.weight(1f)) {
                SearchBox(input, "搜索笔记…", onValueChange = { input = it }, onClear = { input = ""; vm.setQuery("") })
            }
            SelectablePill(if (filterCount == 0) "筛选" else "筛选 · $filterCount 项", selected = filterCount > 0) {
                filterOpen = true
            }
        }
        if (filterCount > 0) {
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(filterSummary, fontSize = 10.5.sp, color = TextMuted, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(
                    "清除",
                    fontSize = 11.sp,
                    color = Primary,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.clickable {
                        vm.setTag("全部"); vm.setView("all")
                        scope = "all"; AppSettings.updateSearchScope("all"); vm.refreshSearch()
                    },
                )
            }
        }
        LazyColumn(
            Modifier.fillMaxSize(),
            contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = 10.dp, bottom = 90.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            if (query.isNotBlank()) {
                item { Text("找到 ${shown.size} 条", fontSize = 11.sp, color = TextMuted) }
            }
            val showDash = tag == "全部" && query.isBlank() && view == "all"
            if (showDash) {
                item { TodayCard(allNotes, dueCards.size, onOpenReview, onOpenFlashcards) }
            }
            if (shown.isEmpty()) {
                item { LibraryEmpty(hasFilter = query.isNotBlank() || tag != "全部" || view != "all") }
            } else {
                itemsIndexed(shown, key = { _, n -> n.id }) { idx, n ->
                    NoteCard(
                        idx + 1, n, query,
                        onClick = { onOpenNote(n.id) },
                        onLongClick = { menuNote = n },
                    )
                }
            }
        }
        }

        // 快速编辑浮层（同窗口覆盖，键盘弹起不跳窗）
        quickEditNote?.let { n ->
            QuickEditOverlay(
                note = n,
                onDismiss = { quickEditNote = null },
                onSave = { t, b ->
                    vm.save(n.id, t, b)
                    vm.emitToast("已保存")
                    quickEditNote = null
                },
                onDelete = {
                    vm.delete(n.id)
                    vm.emitToast("已删除")
                    quickEditNote = null
                },
            )
        }
    }

    // 长按二级菜单：编辑 / 打开 / 复制 / 置顶
    menuNote?.let { n ->
        ActionHubDialog(
            title = n.title.ifBlank { "无标题" },
            subtitle = "选择要进行的操作",
            onDismiss = { menuNote = null },
            sections = listOf(
                HubSection("编辑与查看", listOf(
                    HubOption("快速编辑（含删除）", "在原位改标题和正文；里面也能删除这条笔记", onClick = { pendingQuickNote = n; menuNote = null }),
                    HubOption("打开笔记详情", "看原图、OCR 核对、译文、复习、导出", onClick = { menuNote = null; onOpenNote(n.id) }),
                )),
                HubSection("其他操作", listOf(
                    HubOption(if (n.pinned) "取消置顶" else "置顶", if (n.pinned) "从列表顶部取消固定" else "固定到列表最上面", onClick = {
                        vm.setPinned(n.id, !n.pinned)
                        menuNote = null
                    }),
                    HubOption("复制全文", "把标题 + 正文复制到剪贴板", onClick = {
                        copyText(ctx, n.title + "\n\n" + n.body)
                        vm.emitToast("已复制全文")
                        menuNote = null
                    }),
                )),
            ),
        )
    }

    if (filterOpen) {
        ActionHubDialog(
            title = "筛选笔记",
            subtitle = "搜索范围、视图、标签可叠加；当前：$filterSummary",
            onDismiss = { filterOpen = false },
            confirmText = "完成",
            sections = listOf(
                HubSection("搜索范围", listOf(
                    "all" to ("全部" to "标题 + 正文 + 标签 / 分类 + 图片信息"),
                    "title" to ("只搜标题" to "只看标题命中"),
                    "body" to ("只搜正文" to "只看正文命中"),
                    "tags" to ("只搜标签 / 分类" to "按分类和标签找人"),
                    "image" to ("只搜图片信息" to "图中文字 OCR / 图表代码 / 表格数据 / 公式 / 文件名"),
                ).map { (k, pair) ->
                    HubOption(
                        title = pair.first, subtitle = pair.second,
                        badge = scopeLabel(k),
                        selected = scope == k,
                        onClick = { scope = k; AppSettings.updateSearchScope(k); vm.refreshSearch() },
                    )
                }),
                HubSection("视图", listOf(
                    HubOption("全部", "不按时间或状态过滤", selected = view == "all", onClick = { vm.setView("all") }),
                    HubOption("今天", "今天要翻的：复习池 + 到期", selected = view == "today", onClick = { vm.setView("today") }),
                    HubOption("到期 $dueCount", "有未完成到期日的笔记", selected = view == "due", onClick = { vm.setView("due") }),
                    HubOption("未核对 $uncheckedCount", "OCR 低置信、标了待核对的笔记", selected = view == "unchecked", onClick = { vm.setView("unchecked") }),
                )),
                HubSection("标签", (listOf("全部" to "全部标签") + tags.map { it to "分类 / 标签：$it" }).map { (t, desc) ->
                    HubOption(
                        title = t, subtitle = desc,
                        selected = tag == t,
                        onClick = { vm.setTag(t) },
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
private fun MenuAction(text: String, selected: Boolean = false, onClick: () -> Unit) {
    Box(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).clickable(onClick = onClick).padding(vertical = 11.dp, horizontal = 6.dp),
    ) {
        Text(text, fontSize = 14.sp, color = if (selected) Primary else TextBody, fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal)
    }
}

@Composable
private fun QuickEditOverlay(note: Note, onDismiss: () -> Unit, onSave: (String, String) -> Unit, onDelete: () -> Unit) {
    var title by remember(note.id) { mutableStateOf(note.title) }
    var body by remember(note.id) { mutableStateOf(note.body) }
    var confirmDel by remember { mutableStateOf(false) }
    Box(
        Modifier.fillMaxSize().background(Color(0x73000000)).clickable(onClick = onDismiss),
        contentAlignment = Alignment.Center,
    ) {
        Column(
            Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp)
                .clip(RoundedCornerShape(RadiusCard))
                .background(Card)
                .clickable(enabled = true, onClick = {})
                .padding(16.dp),
        ) {
            Text("快速编辑", fontSize = 17.sp, fontWeight = FontWeight.Bold, color = TextMain)
            Spacer(Modifier.height(10.dp))
            PaperField(
                value = title, onValueChange = { title = it.replace("\n", " ") },
                placeholder = "标题", singleLine = true,
                textStyle = TextStyle(fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextMain),
            )
            Spacer(Modifier.height(8.dp))
            PaperField(
                value = body, onValueChange = { body = it },
                placeholder = "正文", minHeight = 150.dp,
                textStyle = TextStyle(fontSize = 14.sp, color = TextMain, lineHeight = 22.sp),
            )
            Spacer(Modifier.height(8.dp))
            Text(
                if (confirmDel) "再点一次确认删除" else "删除这条笔记",
                fontSize = 12.sp, color = Danger, modifier = Modifier.clickable {
                    if (!confirmDel) confirmDel = true else onDelete()
                }.padding(vertical = 6.dp),
                fontWeight = if (confirmDel) FontWeight.Bold else FontWeight.Normal,
            )
            Spacer(Modifier.height(6.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                SecondaryButton("取消", onClick = onDismiss, modifier = Modifier.weight(1f))
                PrimaryButton("保存", onClick = { onSave(title, body) }, modifier = Modifier.weight(1f))
            }
        }
    }
}

@Composable
private fun SearchBox(value: String, placeholder: String, onValueChange: (String) -> Unit, onClear: (() -> Unit)? = null) {
    var focused by remember { mutableStateOf(false) }
    BasicTextField(
        value = value,
        onValueChange = onValueChange,
        modifier = Modifier
            .fillMaxWidth()
            .height(44.dp)
            .onFocusChanged { focused = it.isFocused },
        singleLine = true,
        textStyle = TextStyle(fontSize = 14.sp, color = TextMain),
        cursorBrush = SolidColor(Primary),
        decorationBox = { inner ->
            Row(
                Modifier
                    .fillMaxSize()
                    .background(Card, RoundedCornerShape(50))
                    .border(1.dp, if (focused) Primary else Border, RoundedCornerShape(50))
                    .padding(horizontal = 16.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("🔍", fontSize = 12.sp, color = TextMuted)
                Spacer(Modifier.width(8.dp))
                Box(Modifier.weight(1f)) {
                    if (value.isEmpty()) Text(placeholder, fontSize = 14.sp, color = TextMuted)
                    inner()
                }
                if (value.isNotEmpty() && onClear != null) {
                    Spacer(Modifier.width(8.dp))
                    Text("×", fontSize = 17.sp, color = TextMuted, modifier = Modifier.clickable(onClick = onClear).padding(horizontal = 4.dp))
                }
            }
        },
    )
}

@Composable
private fun FilterChip(text: String, selected: Boolean, onClick: () -> Unit) {
    Box(
        Modifier
            .clip(RoundedCornerShape(50))
            .background(if (selected) Primary else Card)
            .border(1.dp, if (selected) Primary else Border, RoundedCornerShape(50))
            .clickable(onClick = onClick)
            .padding(horizontal = 13.dp, vertical = 6.dp),
    ) {
        Text(
            text,
            fontSize = 12.sp,
            color = if (selected) OnPrimary else TextBody,
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal,
        )
    }
}

@Composable
private fun TodayCard(allNotes: List<Note>, dueCardsCount: Int, onOpenReview: () -> Unit, onOpenFlashcards: () -> Unit) {
    val due = remember(allNotes) {
        Review.dueNotes(allNotes, AppSettings.reviewTagSet())
    }
    val line = remember(allNotes) {
        Review.lineOfDay(allNotes, AppSettings.lineTagSet())
    }
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(RadiusCard))
            .background(Card)
            .border(1.dp, Hairline, RoundedCornerShape(RadiusCard))
            .padding(14.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("今天要翻 ${due.size} 条", fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextMain)
            Spacer(Modifier.width(8.dp))
            Text(if (due.isEmpty()) "今天不用翻" else "最多 3 条 · 间隔 1/3/7/21/60/180 天", fontSize = 10.5.sp, color = TextMuted)
            Spacer(Modifier.weight(1f))
            if (due.isNotEmpty()) {
                Box(
                    Modifier
                        .clip(RoundedCornerShape(50))
                        .background(Primary)
                        .clickable(onClick = onOpenReview)
                        .padding(horizontal = 12.dp, vertical = 5.dp),
                ) { Text("开始", fontSize = 11.5.sp, color = OnPrimary, fontWeight = FontWeight.Bold) }
            }
        }
        if (due.isNotEmpty()) {
            Spacer(Modifier.height(6.dp))
            due.take(3).forEach { n ->
                Text("· " + (n.title.ifBlank { "无标题" }), fontSize = 12.sp, color = TextBody, maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
        }
        Spacer(Modifier.height(10.dp))
        Box(Modifier.fillMaxWidth().height(1.dp).background(Hairline))
        Spacer(Modifier.height(10.dp))
        if (!line.isNullOrBlank()) {
            Text("今天的一句", fontSize = 11.sp, color = TextMuted)
            Spacer(Modifier.height(4.dp))
            Text(line, fontSize = 14.sp, color = TextBody, fontWeight = FontWeight.Medium, lineHeight = 21.sp)
        } else {
            Text("今天的一句：在笔记里加上「诗词 / 摘抄 / 灵感」标签，这里就会轮换一句。", fontSize = 11.5.sp, color = TextMuted, lineHeight = 18.sp)
        }
        Spacer(Modifier.height(10.dp))
        Row(
            Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).clickable(onClick = onOpenFlashcards).padding(vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("闪卡待复习 $dueCardsCount 张", fontSize = 12.sp, color = TextBody, fontWeight = FontWeight.Medium)
            Spacer(Modifier.weight(1f))
            Text(if (dueCardsCount > 0) "去翻卡 →" else "查看闪卡 →", fontSize = 12.sp, color = Primary, fontWeight = FontWeight.SemiBold)
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun NoteCard(no: Int, note: Note, query: String, onClick: () -> Unit, onLongClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(RadiusCard))
            .background(Card)
            .border(1.dp, if (note.needsReview) TagDangerBorder else Hairline, RoundedCornerShape(RadiusCard))
            .combinedClickable(onClick = onClick, onLongClick = onLongClick)
            .height(IntrinsicSize.Min),
    ) {
        Box(Modifier.width(34.dp).padding(top = 12.dp), contentAlignment = Alignment.TopCenter) {
            Text("%02d".format(no), fontSize = 11.sp, color = TextMuted)
        }
        Box(Modifier.width(1.dp).fillMaxHeight().background(Hairline))
        Column(Modifier.weight(1f).padding(horizontal = 10.dp, vertical = 10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                HighlightedText(
                    note.title.ifBlank { "无标题" }, query,
                    modifier = Modifier.weight(1f),
                    style = TextStyle(fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = if (note.title.isBlank()) TextMuted else TextMain),
                    maxLines = 1, overflow = TextOverflow.Ellipsis,
                )
                if (note.pinned) { Spacer(Modifier.width(6.dp)); TagChip("置顶", ChipTone.Accent) }
                if (!note.imagePath.isNullOrBlank()) { Spacer(Modifier.width(5.dp)); TagChip("原图", ChipTone.Accent) }
            }
            if (note.body.isNotBlank()) {
                Spacer(Modifier.height(4.dp))
                HighlightedText(
                    TextUtil.preview(note.body, 90), query,
                    style = TextStyle(fontSize = 12.sp, color = TextMuted, lineHeight = 18.sp),
                    maxLines = 2, overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.height(6.dp))
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(TimeFmt.friendly(note.updatedAt), fontSize = 11.sp, color = TextMuted)
                if (note.category.isNotBlank()) {
                    TagChip(note.category, if (note.category == "灵光一现") ChipTone.Danger else ChipTone.Normal)
                }
                note.tags.take(3).forEach { t ->
                    val hit = query.isNotBlank() && (t.contains(query, true) || query.contains(t, true))
                    TagChip(t, if (hit) ChipTone.Accent else ChipTone.Normal)
                }
                if (note.dueAt.isNotBlank()) {
                    val txt = if (note.todoDone) "已完成" else Dates.dueLabel(note.dueAt)
                    TagChip(if (note.todoDone) "✓ $txt" else txt, if (note.todoDone) ChipTone.Normal else ChipTone.Danger)
                }
                if (note.needsReview) TagChip("待核对", ChipTone.Danger)
            }
        }
        if (AppSettings.showThumbnails && !note.imagePath.isNullOrBlank()) {
            NoteThumb(note.imagePath)
        }
    }
}

@Composable
private fun NoteThumb(path: String) {
    var bmp by remember(path) { mutableStateOf<ImageBitmap?>(null) }
    LaunchedEffect(path) {
        bmp = withContext(Dispatchers.IO) {
            try { ImageUtil.decodeSampled(path, 160)?.asImageBitmap() } catch (_: Throwable) { null }
        }
    }
    val shape = RoundedCornerShape(10.dp)
    Box(
        Modifier.padding(top = 10.dp, end = 12.dp).size(52.dp).clip(shape).background(SurfaceDeep).border(1.dp, Hairline, shape),
        contentAlignment = Alignment.Center,
    ) {
        val b = bmp
        if (b != null) Image(b, "原图缩略图", Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
        else Text("图", fontSize = 11.sp, color = TextMuted)
    }
}

@Composable
private fun LibraryEmpty(hasFilter: Boolean) {
    Column(
        Modifier.fillMaxWidth().padding(top = 46.dp, start = 12.dp, end = 12.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(
            if (hasFilter) "没有符合条件的笔记" else "笔记库还是空的",
            fontSize = 15.sp, color = TextBody, fontWeight = FontWeight.Medium,
        )
        Spacer(Modifier.height(8.dp))
        Text(
            if (hasFilter) "换个关键词、视图或点「全部」看看"
            else "在「记笔记」里写一条，点「存入笔记库」\n或在「笔记工坊」里整理一条截屏识字，这里就有了",
            fontSize = 13.sp, color = TextMuted, lineHeight = 21.sp, textAlign = TextAlign.Center,
        )
    }
}
