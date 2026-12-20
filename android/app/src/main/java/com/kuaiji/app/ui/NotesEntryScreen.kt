package com.kuaiji.app.ui

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kuaiji.app.data.Draft
import com.kuaiji.app.util.TextUtil
import com.kuaiji.app.util.TimeFmt

/** 第 1 层「记笔记」：励志短句 + 草稿列表 + 右下角圆形＋ + 剪贴板存一条。 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun NotesEntryScreen(
    drafts: List<Draft>,
    onOpenDraft: (Long) -> Unit,
    onNewDraft: () -> Unit,
    onOpenSettings: () -> Unit,
    onOpenSearch: () -> Unit,
    onSaveClipboard: () -> Unit,
    onTogglePinDraft: (Draft) -> Unit,
    onDeleteDraft: (Draft) -> Unit,
    quote: String? = null,
) {
    val fallbackQuote = remember { QUOTES.random() }
    val shownQuote = quote ?: fallbackQuote
    var menuDraft by remember { mutableStateOf<Draft?>(null) }
    Box(Modifier.fillMaxSize().background(Bg)) {
        Column(Modifier.fillMaxSize()) {
            KTopBar("记笔记", "NOTE", actions = {
                SearchIcon(onOpenSearch)
                SettingsIcon(onOpenSettings)
            })
            LazyColumn(
                Modifier.fillMaxSize(),
                contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = 8.dp, bottom = 110.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                item { QuoteBlock(shownQuote) }
                item {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        SelectablePill("从剪贴板存一条", selected = false, onClick = onSaveClipboard)
                        Text("直接进笔记库，不打断当前事", fontSize = 10.5.sp, color = TextMuted)
                    }
                }
                item { DraftHeader(drafts.size) }
                if (drafts.isEmpty()) {
                    item { DraftsEmpty() }
                } else {
                    items(drafts, key = { it.id }) { d ->
                        DraftCard(d, onClick = { onOpenDraft(d.id) }, onLongClick = { menuDraft = d })
                    }
                }
            }
        }
        RoundPlusButton(
            onClick = onNewDraft,
            modifier = Modifier.align(Alignment.BottomEnd).padding(end = 20.dp, bottom = 22.dp),
        )
    }
    menuDraft?.let { d ->
        ActionHubDialog(
            title = d.title.ifBlank { "无标题草稿" },
            subtitle = "选择要对这篇草稿做的操作",
            onDismiss = { menuDraft = null },
            sections = listOf(
                HubSection("草稿管理", listOf(
                    HubOption(
                        title = if (d.pinned) "取消置顶" else "置顶草稿",
                        subtitle = if (d.pinned) "取消后按最近修改时间排序" else "固定到草稿列表最上面",
                        badge = if (d.pinned) "已置顶" else "",
                        onClick = { onTogglePinDraft(d); menuDraft = null },
                    ),
                    HubOption(
                        title = "删除草稿",
                        subtitle = "草稿还没存入笔记库；删除后无法恢复",
                        danger = true,
                        onClick = { onDeleteDraft(d); menuDraft = null },
                    ),
                )),
            ),
        )
    }
}

@Composable
private fun QuoteBlock(quote: String) {
    Row(
        Modifier.fillMaxWidth().padding(top = 8.dp, bottom = 2.dp).height(IntrinsicSize.Min),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.width(3.dp).fillMaxHeight().background(AccentLine, RoundedCornerShape(2.dp)))
        Spacer(Modifier.width(10.dp))
        Text(quote, fontSize = 15.sp, color = TextBody, fontWeight = FontWeight.Medium, lineHeight = 22.sp)
    }
}

@Composable
private fun DraftHeader(count: Int) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 6.dp, bottom = 2.dp)) {
        Text("草稿", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = TextMuted, letterSpacing = 1.sp)
        Spacer(Modifier.width(8.dp))
        Text(if (count > 0) "· $count 篇 · 长按可置顶/删除" else "· 写的时候自动保存", fontSize = 11.sp, color = EnLabel)
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun DraftCard(d: Draft, onClick: () -> Unit, onLongClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(RadiusCard))
            .background(Card)
            .border(1.dp, Hairline, RoundedCornerShape(RadiusCard))
            .combinedClickable(onClick = onClick, onLongClick = onLongClick)
            .height(IntrinsicSize.Min),
    ) {
        Box(Modifier.width(3.dp).fillMaxHeight().background(AccentLine))
        Column(Modifier.weight(1f).padding(horizontal = 12.dp, vertical = 10.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    d.title.ifBlank { "无标题草稿" },
                    fontSize = 16.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = if (d.title.isBlank()) TextMuted else TextMain,
                    maxLines = 1, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f),
                )
                if (d.pinned) { Spacer(Modifier.width(6.dp)); TagChip("置顶", ChipTone.Accent) }
                Spacer(Modifier.width(6.dp))
                TagChip("草稿", ChipTone.Accent)
            }
            if (d.body.isNotBlank()) {
                Spacer(Modifier.height(4.dp))
                Text(TextUtil.preview(d.body, 80), fontSize = 13.sp, color = TextBody, lineHeight = 19.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
            Spacer(Modifier.height(6.dp))
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(TimeFmt.friendly(d.updatedAt), fontSize = 11.sp, color = TextMuted)
                d.tags.take(3).forEach { TagChip(it, ChipTone.Normal) }
                if (!d.imagePath.isNullOrBlank()) TagChip("原图", ChipTone.Accent)
                Spacer(Modifier.weight(1f))
                Text("${TextUtil.charCount(d.body)} 字", fontSize = 11.sp, color = TextMuted)
            }
        }
    }
}

@Composable
private fun DraftsEmpty() {
    Column(
        Modifier.fillMaxWidth().padding(top = 46.dp, start = 12.dp, end = 12.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text("还没有草稿", fontSize = 15.sp, color = TextBody, fontWeight = FontWeight.Medium)
        Spacer(Modifier.height(8.dp))
        Text(
            "想到什么就写下来\n点右下角 ＋ 新建草稿，写的时候会自动保存\n写完点「存入笔记库」就收进笔记库",
            fontSize = 13.sp, color = TextMuted, lineHeight = 21.sp, textAlign = TextAlign.Center,
        )
    }
}
