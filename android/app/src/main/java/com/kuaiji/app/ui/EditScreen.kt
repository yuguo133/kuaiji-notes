@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package com.kuaiji.app.ui

import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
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
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import com.kuaiji.app.data.AppSettings
import com.kuaiji.app.util.ImageFiles
import com.kuaiji.app.util.ImageUtil
import com.kuaiji.app.util.MetaUtil
import com.kuaiji.app.util.OcrEngine
import com.kuaiji.app.util.TextUtil
import com.kuaiji.app.util.TimeFmt
import com.kuaiji.app.util.Translate
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject

/** 打开编辑页的三种来路：草稿 / 笔记库里的笔记 / 工坊待整理。 */
sealed interface EditRequest {
    data class Draft(val id: Long) : EditRequest
    data class Note(val id: Long) : EditRequest
    data class Queue(val id: Long) : EditRequest
}

@Composable
fun EditScreen(
    req: EditRequest,
    vm: MainViewModel,
    onBack: () -> Unit,
    onCommitted: () -> Unit = onBack,
    onEditImage: (Long) -> Unit = {},
    onOpenOtherNote: (Long) -> Unit = {},
) {
    when (req) {
        is EditRequest.Draft -> DraftEdit(req.id, vm, onBack, onCommitted)
        is EditRequest.Note -> NoteEdit(req.id, vm, onBack, onOpenOtherNote)
        is EditRequest.Queue -> QueueEdit(req.id, vm, onBack, onCommitted, onEditImage)
    }
}

// ================================================================ 记笔记 → 编辑草稿

@Composable
private fun DraftEdit(srcId: Long, vm: MainViewModel, onBack: () -> Unit, onCommitted: () -> Unit) {
    val ctx = LocalContext.current
    val existing = remember(srcId) { if (srcId > 0) vm.draft(srcId) else null }
    var id by rememberSaveable(srcId) { mutableStateOf(if (srcId > 0) srcId else -1L) }
    var title by rememberSaveable(srcId) { mutableStateOf(existing?.title ?: "") }
    var body by rememberSaveable(srcId) { mutableStateOf(existing?.body ?: "") }
    var imagePath by rememberSaveable(srcId) { mutableStateOf(existing?.imagePath ?: "") }
    var tags by remember(srcId) { mutableStateOf(existing?.tags ?: emptyList()) }
    var savedT by remember(srcId) { mutableStateOf(existing?.title ?: "") }
    var savedB by remember(srcId) { mutableStateOf(existing?.body ?: "") }
    var savedImg by remember(srcId) { mutableStateOf(existing?.imagePath ?: "") }
    var savedTags by remember(srcId) { mutableStateOf(existing?.tags ?: emptyList()) }
    var savedAt by remember(srcId) { mutableStateOf(existing?.updatedAt?.let { TimeFmt.clock(it) } ?: "") }
    var confirming by remember { mutableStateOf(false) }
    var writing by remember { mutableStateOf(false) }
    val focus = remember { FocusRequester() }
    val history = remember(srcId) { TextHistory() }
    var undoCount by remember { mutableStateOf(0) }
    var ocrBusy by remember { mutableStateOf(false) }
    var imageMenuOpen by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    // 图里的字不用手打：识别后接到正文末尾，空正文就直接填进去。
    fun runImageOcr(path: String) {
        if (ocrBusy || path.isBlank()) return
        ocrBusy = true
        scope.launch {
            val lang = AppSettings.ocrLanguage
            val detail = withContext(Dispatchers.IO) {
                runCatching { OcrEngine.recognizeFileDetailed(ctx, path, lang) }.getOrNull()
            }
            ocrBusy = false
            val text = detail?.text?.trim().orEmpty()
            if (text.isBlank()) {
                vm.emitToast("这张图里没认出文字：可以裁小一点、拍清楚些再试")
            } else {
                history.push(title, body)
                body = TextUtil.appendOcrText(body, text)
                if (title.isBlank()) title = TextUtil.titleFromBody(body)
                vm.emitToast(
                    "已识别 ${TextUtil.charCount(text)} 字并接到正文" +
                        if (detail != null && detail.level != "high") "（置信${levelLabel(detail.level)}，建议扫一眼）" else ""
                )
            }
        }
    }

    val allTags = remember { vm.searchAllTags() }
    val pickImage = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri: Uri? ->
        if (uri != null) {
            val p = ImageFiles.importUri(ctx, uri)
            if (p != null) {
                history.push(title, body)
                imagePath = p
                undoCount = history.let { history.toString().length }
                // 正文还是空的：选完图就直接读一遍，省得再点一次
                if (body.isBlank()) runImageOcr(p)
            } else vm.emitToast("图片导入失败")
        }
    }

    LaunchedEffect(Unit) {
        if (srcId <= 0) {
            try { delay(120); focus.requestFocus() } catch (_: Throwable) {}
        }
    }

    // 自动存草稿：停手 400ms 写库
    LaunchedEffect(title, body, imagePath, tags) {
        val t = title.trim()
        val b = body.trim()
        if (t.isEmpty() && b.isEmpty() && imagePath.isBlank() && id <= 0) return@LaunchedEffect
        if (id > 0 && t == savedT && b == savedB && imagePath == savedImg && tags == savedTags) return@LaunchedEffect
        delay(400)
        writing = true
        id = vm.saveDraft(id.takeIf { it > 0 }, title, body, imagePath.ifBlank { null }, tags)
        savedT = t; savedB = b; savedImg = imagePath; savedTags = tags
        savedAt = TimeFmt.clockNow()
        writing = false
    }

    val saveNow: () -> Unit = {
        val t = title.trim(); val b = body.trim()
        if (id > 0 || t.isNotEmpty() || b.isNotEmpty() || imagePath.isNotBlank()) {
            if (id <= 0 || t != savedT || b != savedB || imagePath != savedImg || tags != savedTags) {
                id = vm.saveDraft(id.takeIf { it > 0 }, title, body, imagePath.ifBlank { null }, tags)
                savedT = t; savedB = b; savedImg = imagePath; savedTags = tags
            }
        }
    }
    val leave: () -> Unit = { saveNow(); onBack() }

    LaunchedEffect(confirming) {
        if (confirming) { delay(3000); confirming = false }
    }
    BackHandler { leave() }

    val dirty = title.trim() != savedT || body.trim() != savedB || imagePath != savedImg || tags != savedTags
    val status = when {
        dirty || writing -> "已写 ${TextUtil.charCount(body)} 字 · 正在自动保存草稿…"
        savedAt.isNotEmpty() -> "已写 ${TextUtil.charCount(body)} 字 · 草稿已自动保存 $savedAt"
        else -> "草稿会自动保存，不用手动点保存"
    }

    Column(Modifier.fillMaxSize().background(Bg)) {
        KTopBar("编辑笔记", "EDIT NOTE", onBack = leave, actions = {
            Box(
                Modifier.height(36.dp).clip(RoundedCornerShape(RadiusCtl))
                    .clickable {
                        val prev = history.undo(title, body)
                        if (prev == null) vm.emitToast("没有可撤回的改动了")
                        else { title = prev.first; body = prev.second; vm.emitToast("已撤回") }
                    }.padding(horizontal = 10.dp),
                contentAlignment = Alignment.Center,
            ) { Text("撤回", fontSize = 13.sp, color = TextMuted) }
        })
        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 12.dp)
        ) {
            PaperField(
                value = title,
                onValueChange = { history.push(title, body); title = it.replace("\n", " ") },
                placeholder = "标题（可留空）",
                singleLine = true,
                textStyle = TextStyle(fontSize = 18.sp, fontWeight = FontWeight.SemiBold, color = TextMain),
                focusRequester = focus,
            )
            Spacer(Modifier.height(10.dp))
            PaperField(
                value = body,
                onValueChange = { history.push(title, body); body = it },
                placeholder = "写点什么…",
                minHeight = 260.dp,
                textStyle = TextStyle(fontSize = 16.sp, color = TextMain, lineHeight = 26.sp),
            )
            Spacer(Modifier.height(10.dp))
            if (imagePath.isNotBlank()) {
                ImageThumb(imagePath, onClick = { pickImage.launch("image/*") }, onEdit = null)
                Spacer(Modifier.height(6.dp))
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    SelectablePill("图片操作", selected = false) { imageMenuOpen = true }
                    Text("识别图中文字 / 换图 / 移除", fontSize = 10.5.sp, color = TextMuted)
                }
            } else {
                SelectablePill("＋ 添加原图", selected = false) { pickImage.launch("image/*") }
            }
            Spacer(Modifier.height(12.dp))
            TagEditorInline(tags = tags, allTags = allTags, onChange = { tags = it })
            Spacer(Modifier.height(10.dp))
            Text(status, fontSize = 11.sp, color = TextMuted)
        }
        BottomActionBar {
            if (id > 0) {
                SecondaryButton(
                    text = if (confirming) "确认删除" else "删除草稿",
                    onClick = {
                        if (!confirming) confirming = true
                        else { vm.deleteDraft(id); vm.emitToast("草稿已删除"); onBack() }
                    },
                    danger = confirming,
                )
            }
            PrimaryButton(
                text = "存入笔记库",
                onClick = {
                    if (title.isBlank() && body.isBlank() && imagePath.isBlank()) {
                        vm.emitToast("内容还是空的，先写点什么吧")
                    } else {
                        vm.commitDraft(id.takeIf { it > 0 }, title, body, imagePath.ifBlank { null }, tags)
                        vm.emitToast("已存入笔记库")
                        onCommitted()
                    }
                },
                modifier = Modifier.weight(1f),
            )
        }
    }
    if (imageMenuOpen) {
        ActionHubDialog(
            title = "图片操作",
            subtitle = "选择要对这张原图做的事",
            onDismiss = { imageMenuOpen = false },
            sections = listOf(
                HubSection("识别", listOf(
                    HubOption(
                        title = if (ocrBusy) "识字中…" else "识别图中文字",
                        subtitle = "把原图里的文字识别出来，接到正文末尾（正文为空时直接填入）",
                        badge = "OCR",
                        enabled = !ocrBusy,
                        onClick = { imageMenuOpen = false; runImageOcr(imagePath) },
                    ),
                )),
                HubSection("更换或移除", listOf(
                    HubOption("换一张图", "重新从相册选择原图", onClick = { imageMenuOpen = false; pickImage.launch("image/*") }),
                    HubOption("移除图片", "从草稿里去掉原图，正文和标签保留", danger = true, onClick = { imageMenuOpen = false; imagePath = "" }),
                )),
            ),
        )
    }
}

// ================================================================ 笔记工坊 → 整理（定型）一条截屏

@Composable
private fun QueueEdit(queueId: Long, vm: MainViewModel, onBack: () -> Unit, onCommitted: () -> Unit, onEditImage: (Long) -> Unit) {
    val ctx = LocalContext.current
    val item = remember(queueId) { vm.queueItem(queueId) }
    if (item == null) {
        LaunchedEffect(queueId) { vm.emitToast("这条待整理已不存在"); onBack() }
        return
    }
    val initTitle = item.title.ifBlank { TextUtil.titleFromBody(item.text) }
    var title by rememberSaveable(queueId) { mutableStateOf(initTitle) }
    var body by rememberSaveable(queueId) { mutableStateOf(item.text) }
    var tags by remember(queueId) { mutableStateOf(item.tags) }
    var meta by remember(queueId) { mutableStateOf(item.meta) }
    var keepImage by remember(queueId) { mutableStateOf(!item.imagePath.isNullOrBlank()) }
    var category by remember(queueId) { mutableStateOf(queueCategory(item.meta)) }
    // 暂存 / 提交后的基准快照：用来判断是否还有未保存改动
    var baseTitle by remember(queueId) { mutableStateOf(initTitle.trim()) }
    var baseBody by remember(queueId) { mutableStateOf(item.text.trim()) }
    var baseTags by remember(queueId) { mutableStateOf(item.tags) }
    var baseMeta by remember(queueId) { mutableStateOf(item.meta) }
    var baseCategory by remember(queueId) { mutableStateOf(queueCategory(item.meta)) }
    var baseKeep by remember(queueId) { mutableStateOf(!item.imagePath.isNullOrBlank()) }
    var confirming by remember { mutableStateOf(false) }
    var showImage by remember { mutableStateOf(false) }
    var reOcrBusy by remember { mutableStateOf(false) }
    var transBusy by remember { mutableStateOf(false) }
    var transText by remember { mutableStateOf("") }
    var transLang by remember { mutableStateOf("") }
    var leaveDialog by remember { mutableStateOf(false) }
    var queueMenuOpen by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val imagePath = item.imagePath
    val history = remember(queueId) { TextHistory() }

    val ocr = remember(meta) { MetaUtil.ocr(meta) }
    val dirty = title.trim() != baseTitle || body.trim() != baseBody || tags != baseTags ||
        meta != baseMeta || keepImage != baseKeep || category != baseCategory
    val allTags = remember { vm.searchAllTags() }

    LaunchedEffect(confirming) { if (confirming) { delay(3000); confirming = false } }

    fun saveToQueue() {
        val newMeta = withQueueCategory(meta, category)
        meta = newMeta
        vm.updateQueue(queueId, title.trim(), body.trim(), tags, newMeta)
        baseTitle = title.trim(); baseBody = body.trim(); baseTags = tags
        baseMeta = newMeta; baseCategory = category; baseKeep = keepImage
    }
    fun leaveAsk() {
        if (dirty) leaveDialog = true else onBack()
    }
    BackHandler { leaveAsk() }

    Column(Modifier.fillMaxSize().background(Bg)) {
        KTopBar("整理笔记", "FINALIZE", onBack = { leaveAsk() }, actions = {
            SelectablePill("撤回", selected = false) {
                val prev = history.undo(title, body)
                if (prev == null) vm.emitToast("没有可撤回的改动了")
                else { title = prev.first; body = prev.second; vm.emitToast("已撤回") }
            }
            SelectablePill("更多", selected = false) { queueMenuOpen = true }
        })
        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 12.dp)
        ) {
            if (!imagePath.isNullOrBlank()) {
                if (keepImage) {
                    ImageThumb(imagePath, onEdit = { onEditImage(queueId) }, onClick = { showImage = true })
                    Spacer(Modifier.height(8.dp))
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        val pillShape = RoundedCornerShape(50)
                        Row(
                            Modifier.clip(pillShape)
                                .background(if (reOcrBusy) SurfaceDeep else PrimarySoft)
                                .border(1.dp, if (reOcrBusy) Border else Primary, pillShape)
                                .clickable(enabled = !reOcrBusy) {
                                    reOcrBusy = true
                                    scope.launch {
                                        val lang = AppSettings.ocrLanguage
                                        val detail = withContext(Dispatchers.IO) {
                                            runCatching { OcrEngine.recognizeFileDetailed(ctx, imagePath, lang) }.getOrNull()
                                        }
                                        reOcrBusy = false
                                        if (detail == null || detail.text.isBlank()) {
                                            vm.emitToast("没认出文字：可以把图裁剪放大后再试，或换「识别语言」")
                                        } else {
                                            title = TextUtil.titleFromBody(detail.text)
                                            body = detail.text
                                            meta = MetaUtil.buildOcr(detail.level, detail.filtered, detail.lowMarks, imagePath)
                                            vm.emitToast("已重新识字，共 ${TextUtil.charCount(detail.text)} 字（${AppSettings.ocrLanguageLabel()} · 置信${levelLabel(detail.level)}）")
                                        }
                                    }
                                }
                                .padding(horizontal = 12.dp, vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(if (reOcrBusy) "识字中…" else "重新识字", fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = if (reOcrBusy) TextMuted else Primary)
                        }
                        SelectablePill("去掉原图", selected = false) { keepImage = false }
                    }
                } else {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text("已去掉原图，这条笔记不会保存截图", fontSize = 11.sp, color = TextMuted, modifier = Modifier.weight(1f))
                        SelectablePill("保留原图", selected = false) { keepImage = true }
                    }
                }
                Spacer(Modifier.height(10.dp))
            }
            if (ocr.level == "low" || ocr.level == "medium" || ocr.lowMarks.isNotEmpty()) {
                OcrCheckCard(
                    level = ocr.level, lowMarks = ocr.lowMarks, filtered = ocr.filtered,
                    onRestore = { line ->
                        body = (body.trimEnd() + "\n" + line).trim()
                        val left = ocr.filtered - line
                        meta = MetaUtil.buildOcr(ocr.level, left, ocr.lowMarks, imagePath ?: "")
                    },
                )
                Spacer(Modifier.height(10.dp))
            }
            Text("截屏识字的结果可以直接改，图片可以裁剪 / 标注；定型时可填标签、选分类、保留或去掉原图", fontSize = 11.sp, color = TextMuted)
            Spacer(Modifier.height(8.dp))
            PaperField(
                value = title,
                onValueChange = { history.push(title, body); title = it.replace("\n", " ") },
                placeholder = "标题（可留空）",
                singleLine = true,
                textStyle = TextStyle(fontSize = 18.sp, fontWeight = FontWeight.SemiBold, color = TextMain),
            )
            Spacer(Modifier.height(10.dp))
            PaperField(
                value = body,
                onValueChange = { history.push(title, body); body = it },
                placeholder = "识别到的文字…",
                minHeight = 220.dp,
                textStyle = TextStyle(fontSize = 15.sp, color = TextMain, lineHeight = 25.sp),
            )
            Spacer(Modifier.height(6.dp))
            Text("已写 ${TextUtil.charCount(body)} 字", fontSize = 11.sp, color = TextMuted)
            Spacer(Modifier.height(12.dp))
            Text("分类", fontSize = 12.sp, color = TextMuted)
            Spacer(Modifier.height(6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf("灵光一现", "学习", "工作", "生活", "").forEach { c ->
                    SelectablePill(c.ifBlank { "不分类" }, selected = category == c) { category = c }
                }
            }
            Spacer(Modifier.height(12.dp))
            TagEditorInline(tags = tags, allTags = allTags, onChange = { tags = it })
            Spacer(Modifier.height(12.dp))
            // 译文块（与桌面整页一致：改完字可以看译文，不写回笔记）
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("译文", fontSize = 12.sp, color = TextMuted)
                SelectablePill(if (transBusy) "翻译中…" else if (transText.isBlank()) "生成译文" else "重新翻译", selected = transText.isNotBlank()) {
                    if (!transBusy && body.isNotBlank()) {
                        transBusy = true
                        scope.launch {
                            val res = withContext(Dispatchers.IO) { runCatching { Translate.translateBlocking(body) } }
                            transBusy = false
                            val r = res.getOrNull()
                            if (r == null) vm.emitToast("翻译失败：首次使用需联网下载语言模型") else {
                                transText = r.text; transLang = r.targetLang
                            }
                        }
                    }
                }
                if (transText.isNotBlank()) {
                    SelectablePill("删除译文", selected = false) { transText = ""; transLang = "" }
                }
            }
            if (transText.isNotBlank()) {
                Spacer(Modifier.height(6.dp))
                Box(Modifier.fillMaxWidth().clip(RoundedCornerShape(RadiusCtl)).background(Surface).padding(10.dp)) {
                    Text(transText, fontSize = 13.sp, color = TextBody, lineHeight = 21.sp)
                }
            }
            Spacer(Modifier.height(8.dp))
        }
        BottomActionBar {
            SecondaryButton(
                text = if (confirming) "确认丢弃" else "丢弃",
                onClick = {
                    if (!confirming) confirming = true
                    else { vm.deleteQueue(queueId); vm.emitToast("已丢弃"); onBack() }
                },
                danger = confirming,
            )
            PrimaryButton(
                text = "存入笔记库",
                onClick = {
                    if (title.isBlank() && body.isBlank() && (imagePath.isNullOrBlank() || !keepImage)) {
                        vm.emitToast("内容还是空的，先写点什么吧")
                    } else {
                        vm.commitQueue(queueId, title, body, tags, category, keepImage, meta)
                        vm.emitToast("已存入笔记库")
                        onCommitted()
                    }
                },
                modifier = Modifier.weight(1f),
            )
        }
    }

    if (showImage && !imagePath.isNullOrBlank() && keepImage) {
        ImageDialog(imagePath) { showImage = false }
    }
    if (queueMenuOpen) {
        ActionHubDialog(
            title = "整理操作",
            subtitle = "先选下一步动作；改完文字再存入笔记库",
            onDismiss = { queueMenuOpen = false },
            sections = listOf(
                HubSection("保存进度", listOf(
                    HubOption(
                        title = "暂存改动，下次继续",
                        subtitle = "把当前标题、正文、分类、标签和原图选择写回工坊，退出后可再改",
                        badge = "暂存",
                        onClick = { queueMenuOpen = false; saveToQueue(); vm.emitToast("已暂存改动") },
                    ),
                )),
                HubSection("转成复习闪卡", listOf(
                    HubOption(
                        title = "生成闪卡",
                        subtitle = "按当前正文自动拆正反面，生成复习卡（不存入笔记库也能生成）",
                        badge = "闪卡",
                        onClick = {
                            queueMenuOpen = false
                            if (body.isBlank()) vm.emitToast("先有文字再生成闪卡")
                            else {
                                val n = vm.generateFlashcardsFromQueue(listOf(item.copy(title = title, text = body, meta = meta)))
                                vm.emitToast(if (n > 0) "已生成 $n 张闪卡，去笔记库→闪卡复习" else "没生成出闪卡")
                            }
                        },
                    ),
                )),
            ),
        )
    }
    if (leaveDialog) {
        AlertDialog(
            onDismissRequest = { leaveDialog = false },
            containerColor = Card,
            title = { Text("改动还没存入", fontSize = 16.sp, fontWeight = FontWeight.Bold, color = TextMain) },
            text = { Text("是否保留当前改动？保留改动=回到列表，下次点开继续改；不保留=退回上次暂存/识字原稿。", fontSize = 13.sp, color = TextBody, lineHeight = 20.sp) },
            confirmButton = {
                TextButton(onClick = { saveToQueue(); leaveDialog = false; vm.emitToast("已保留改动"); onBack() }) {
                    Text("保留改动", color = Primary, fontWeight = FontWeight.Bold)
                }
            },
            dismissButton = {
                Row {
                    TextButton(onClick = { leaveDialog = false; onBack() }) { Text("不保留", color = Danger) }
                    TextButton(onClick = { leaveDialog = false }) { Text("继续改", color = TextMuted) }
                }
            },
        )
    }
}

private fun queueCategory(meta: String): String = try {
    JSONObject(meta).optString("category", "").ifBlank { "灵光一现" }
} catch (_: Throwable) { "灵光一现" }

private fun withQueueCategory(meta: String, category: String): String = try {
    JSONObject(meta.ifBlank { "{}" }).put("category", category).toString()
} catch (_: Throwable) { meta }

private fun levelLabel(level: String): String = when (level) {
    "low" -> "低"; "medium" -> "中"; else -> "高"
}

/** OCR 核对卡：显示置信等级、疑似识别不准的行、被过滤但可恢复的行。 */
@Composable
fun OcrCheckCard(
    level: String,
    lowMarks: List<String>,
    filtered: List<String>,
    onRestore: (String) -> Unit,
) {
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(RadiusCard))
            .background(if (level == "low") DangerSoft else Surface)
            .border(1.dp, if (level == "low") TagDangerBorder else Hairline, RoundedCornerShape(RadiusCard))
            .padding(10.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("识字置信度：${levelLabel(level)}", fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = if (level == "low") Danger else TextBody)
            if (level == "low") TagChip("待核对", ChipTone.Danger)
        }
        if (lowMarks.isNotEmpty()) {
            Spacer(Modifier.height(5.dp))
            Text("疑似识别不准，建议核对：", fontSize = 11.sp, color = TextMuted)
            lowMarks.take(5).forEach { line ->
                Text("· " + TextUtil.preview(line, 40), fontSize = 11.sp, color = TextBody, lineHeight = 17.sp)
            }
        }
        if (filtered.isNotEmpty()) {
            Spacer(Modifier.height(6.dp))
            Text("已过滤内容（${filtered.size} 行，可恢复写回正文）", fontSize = 11.sp, color = TextMuted)
            filtered.forEach { line ->
                Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth().padding(top = 3.dp)) {
                    Text(TextUtil.preview(line, 38), fontSize = 11.sp, color = TextBody, modifier = Modifier.weight(1f))
                    SelectablePill("恢复", selected = false) { onRestore(line) }
                }
            }
        }
    }
}

// ================================================================ 原图

@Composable
fun ImageThumb(path: String, onEdit: (() -> Unit)? = null, onClick: () -> Unit) {
    var bmp by remember(path) { mutableStateOf<ImageBitmap?>(null) }
    LaunchedEffect(path) {
        bmp = withContext(Dispatchers.IO) {
            runCatching { ImageUtil.decodeSampled(path, 720)?.asImageBitmap() }.getOrNull()
        }
    }
    if (bmp != null) {
        Box(
            Modifier.fillMaxWidth().height(170.dp).clip(RoundedCornerShape(RadiusCard))
                .background(Color(0xFF0F172A)).clickable(onClick = onClick)
        ) {
            Image(
                bitmap = bmp!!,
                contentDescription = "截图原图",
                contentScale = ContentScale.Fit,
                modifier = Modifier.fillMaxSize(),
            )
            if (onEdit != null) {
                Row(
                    Modifier.align(Alignment.BottomStart).padding(8.dp).clip(RoundedCornerShape(50))
                        .background(Primary).clickable(onClick = onEdit).padding(horizontal = 12.dp, vertical = 5.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) { Text("编辑图片", fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = Color.White) }
            }
            Text(
                "原图 · 点击看大图",
                fontSize = 10.sp, color = Color.White,
                modifier = Modifier.align(Alignment.BottomEnd).padding(8.dp)
                    .background(Color(0x99000000), RoundedCornerShape(50)).padding(horizontal = 10.dp, vertical = 3.dp),
            )
        }
    } else {
        Box(Modifier.fillMaxWidth().height(100.dp).clip(RoundedCornerShape(RadiusCard)).background(Surface), contentAlignment = Alignment.Center) {
            Text("图片加载中…", fontSize = 12.sp, color = TextMuted)
        }
    }
}

@Composable
fun ImageDialog(path: String, onDismiss: () -> Unit) {
    var bmp by remember(path) { mutableStateOf<ImageBitmap?>(null) }
    LaunchedEffect(path) {
        bmp = withContext(Dispatchers.IO) {
            runCatching { ImageUtil.decodeSampled(path, 1440)?.asImageBitmap() }.getOrNull()
        }
    }
    Dialog(onDismissRequest = onDismiss) {
        Box(
            Modifier.fillMaxWidth().heightIn(max = 640.dp).clip(RoundedCornerShape(16.dp))
                .background(Color(0xFF0B1220)).clickable { onDismiss() },
            contentAlignment = Alignment.Center,
        ) {
            if (bmp != null) Image(bmp!!, "原图", Modifier.fillMaxWidth().padding(4.dp), contentScale = ContentScale.Fit)
            else Text("加载中…", color = Color.White, fontSize = 13.sp, modifier = Modifier.padding(40.dp))
        }
    }
}
