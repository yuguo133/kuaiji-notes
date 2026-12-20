package com.kuaiji.app.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kuaiji.app.data.QueueItem
import com.kuaiji.app.util.ImageUtil
import com.kuaiji.app.util.MetaUtil
import com.kuaiji.app.util.TextUtil
import com.kuaiji.app.util.TimeFmt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * 第 2 层「笔记工坊」：待整理队列。
 * 卡片右侧圆点可多选（按选择顺序标 1/2/3），底部出现「生成闪卡 / 合并成一篇（N）」。
 */
@Composable
fun WorkshopScreen(
    queue: List<QueueItem>,
    onOpenItem: (Long) -> Unit,
    onOpenSettings: () -> Unit,
    onOpenSearch: () -> Unit,
    onMerge: (List<Long>) -> Unit,
    onMakeFlashcards: (List<Long>) -> Unit,
) {
    var selected by remember { mutableStateOf(listOf<Long>()) }
    var actionOpen by remember { mutableStateOf(false) }

    Column(Modifier.fillMaxSize().background(Bg)) {
        KTopBar("笔记工坊", "WORKSHOP", actions = {
            SearchIcon(onOpenSearch)
            SettingsIcon(onOpenSettings)
        })
        LazyColumn(
            Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(start = 20.dp, end = 20.dp, top = 8.dp, bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            item {
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 6.dp, bottom = 2.dp)) {
                    Text("待整理", fontSize = 13.sp, fontWeight = FontWeight.SemiBold, color = TextMuted, letterSpacing = 1.sp)
                    Spacer(Modifier.width(8.dp))
                    Text(
                        if (queue.isEmpty()) "· 截屏识字的结果先到这里" else "· ${queue.size} 条 · 点右侧圆点多选",
                        fontSize = 11.sp, color = EnLabel,
                    )
                }
            }
            if (queue.isEmpty()) {
                item { WorkshopEmpty() }
            } else {
                itemsIndexed(queue, key = { _, q -> q.id }) { idx, q ->
                    val order = selected.indexOf(q.id)
                    QueueCard(
                        no = idx + 1, q = q, selectedOrder = order,
                        onToggleSelect = { selected = if (order >= 0) selected - q.id else selected + q.id },
                        onOpen = { onOpenItem(q.id) },
                    )
                }
            }
        }
        if (selected.isNotEmpty()) {
            Column(Modifier.fillMaxWidth().background(Card)) {
                Box(Modifier.fillMaxWidth().height(1.dp).background(Hairline))
                Row(
                    Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text("已选 ${selected.size} 条", fontSize = 12.sp, color = TextMain, fontWeight = FontWeight.SemiBold)
                    Spacer(Modifier.weight(1f))
                    SecondaryButton("取消选择", onClick = { selected = emptyList() })
                    PrimaryButton("整理已选（${selected.size}）", onClick = { actionOpen = true })
                }
            }
        }
    }
    if (actionOpen && selected.isNotEmpty()) {
        val picks = selected.toList()
        ActionHubDialog(
            title = "整理已选的 ${picks.size} 条",
            subtitle = "先选要做什么，进入下一步确认 / 编辑",
            onDismiss = { actionOpen = false },
            sections = listOf(
                HubSection("整理成笔记", listOf(
                    HubOption(
                        title = "合并成一篇",
                        subtitle = "把选中的待整理按顺序合并，进入整理页统一改标题、分类、标签后存入笔记库",
                        badge = "${picks.size} 条",
                        onClick = {
                            actionOpen = false
                            selected = emptyList()
                            onMerge(picks)
                        },
                    ),
                )),
                HubSection("转成复习闪卡", listOf(
                    HubOption(
                        title = "生成闪卡",
                        subtitle = "直接按选中的文字拆正反面生成复习卡，不合并成笔记",
                        badge = "闪卡",
                        onClick = {
                            actionOpen = false
                            selected = emptyList()
                            onMakeFlashcards(picks)
                        },
                    ),
                )),
            ),
        )
    }
}

@Composable
private fun QueueCard(no: Int, q: QueueItem, selectedOrder: Int, onToggleSelect: () -> Unit, onOpen: () -> Unit) {
    val title = q.title.ifBlank { TextUtil.titleFromBody(q.text) }
    val selected = selectedOrder >= 0
    val ocr = remember(q.meta) { MetaUtil.ocr(q.meta) }
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(RadiusCard))
            .background(if (selected) PrimarySoft else Card)
            .border(1.dp, if (selected) Primary else Hairline, RoundedCornerShape(RadiusCard))
            .clickable(onClick = onOpen)
            .height(IntrinsicSize.Min),
    ) {
        Box(Modifier.width(34.dp).padding(top = 12.dp), contentAlignment = Alignment.TopCenter) {
            Text("%02d".format(no), fontSize = 11.sp, color = TextMuted)
        }
        Box(Modifier.width(1.dp).fillMaxHeight().background(Hairline))
        Row(Modifier.weight(1f).padding(horizontal = 10.dp, vertical = 10.dp)) {
            if (!q.imagePath.isNullOrBlank()) {
                QueueThumb(q.imagePath)
                Spacer(Modifier.width(10.dp))
            }
            Column(Modifier.weight(1f)) {
                if (title.isNotBlank()) {
                    Text(title, fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextMain, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Spacer(Modifier.height(3.dp))
                }
                Text(
                    if (q.text.isBlank()) "没识别到文字 · 原图已保存，可以自己补一句" else TextUtil.preview(q.text, 70),
                    fontSize = 12.sp, color = TextMuted, lineHeight = 18.sp, maxLines = 2, overflow = TextOverflow.Ellipsis,
                )
                Spacer(Modifier.height(6.dp))
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(TimeFmt.friendly(q.createdAt), fontSize = 11.sp, color = TextMuted)
                    if (ocr.level == "low") TagChip("低置信·待核对", ChipTone.Danger)
                    else if (ocr.level == "medium") TagChip("置信中等", ChipTone.Normal)
                    q.tags.take(2).forEach { TagChip(it, ChipTone.Normal) }
                    Spacer(Modifier.weight(1f))
                    TagChip("待整理", ChipTone.Accent)
                }
            }
        }
        // 多选圆点：按勾选顺序标数字
        Box(
            Modifier.padding(end = 10.dp, top = 10.dp).size(26.dp).clip(CircleShape)
                .background(if (selected) Primary else Card)
                .border(1.5.dp, if (selected) Primary else Border, CircleShape)
                .clickable(onClick = onToggleSelect),
            contentAlignment = Alignment.Center,
        ) {
            Text(if (selected) "${selectedOrder + 1}" else "", fontSize = 12.sp, color = OnPrimary, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
private fun QueueThumb(path: String) {
    var bmp by remember(path) { mutableStateOf<ImageBitmap?>(null) }
    LaunchedEffect(path) {
        bmp = withContext(Dispatchers.IO) {
            runCatching { ImageUtil.decodeSampled(path, 120)?.asImageBitmap() }.getOrNull()
        }
    }
    Box(Modifier.size(54.dp).clip(RoundedCornerShape(RadiusCtl)).background(Surface), contentAlignment = Alignment.Center) {
        if (bmp != null) Image(bmp!!, "截图缩略图", Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
    }
}

@Composable
private fun WorkshopEmpty() {
    Column(
        Modifier.fillMaxWidth().padding(top = 46.dp, start = 12.dp, end = 12.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text("没有待整理的笔记", fontSize = 15.sp, color = TextBody, fontWeight = FontWeight.Medium)
        Spacer(Modifier.height(8.dp))
        Text(
            "在别的应用里点一下悬浮球截屏\n识别出的文字会先到这里，整理好再存入笔记库",
            fontSize = 13.sp, color = TextMuted, lineHeight = 21.sp, textAlign = TextAlign.Center,
        )
    }
}
