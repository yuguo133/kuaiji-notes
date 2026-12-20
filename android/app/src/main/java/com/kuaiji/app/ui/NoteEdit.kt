@file:OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)

package com.kuaiji.app.ui

import android.provider.Settings
import androidx.activity.compose.BackHandler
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.kuaiji.app.data.AppSettings
import com.kuaiji.app.data.Note
import com.kuaiji.app.data.NoteBus
import com.kuaiji.app.floatball.PinService
import com.kuaiji.app.util.Dates
import com.kuaiji.app.util.Exporter
import com.kuaiji.app.util.MetaUtil
import com.kuaiji.app.util.Related
import com.kuaiji.app.util.Review
import com.kuaiji.app.util.Summary
import com.kuaiji.app.util.TextUtil
import com.kuaiji.app.util.Translate
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/** 笔记详情 / 编辑：标签、分类、到期、复习、原图、OCR 核对、闪卡、贴屏、导出、译文、反思总结、相关笔记。 */
@Composable
fun NoteEdit(noteId: Long, vm: MainViewModel, onBack: () -> Unit, onOpenOtherNote: (Long) -> Unit) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val initial = remember(noteId) { vm.note(noteId) }
    if (initial == null) {
        LaunchedEffect(noteId) { vm.emitToast("这条笔记不存在"); onBack() }
        return
    }
    var note by remember(noteId) { mutableStateOf(initial) }
    var saved by remember(noteId) { mutableStateOf(initial) }
    var confirming by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }
    var exportOpen by remember { mutableStateOf(false) }
    var moreOpen by remember { mutableStateOf(false) }
    var showImage by remember { mutableStateOf(true) }
    var imageDialog by remember { mutableStateOf(false) }
    var removeImgConfirm by remember { mutableStateOf(false) }
    var showTrans by remember { mutableStateOf(false) }
    var summaryOpen by remember { mutableStateOf(true) }
    var transBusy by remember { mutableStateOf(false) }
    val history = remember(noteId) { TextHistory() }
    val version by NoteBus.version.collectAsState()

    // 外部异步结果（翻译/复习/闪卡）回写后刷新本地；保留未保存的标题正文编辑
    LaunchedEffect(version) {
        val fresh = vm.note(noteId) ?: return@LaunchedEffect
        if (fresh == saved) return@LaunchedEffect
        if (note.title.trim() == saved.title && note.body.trim() == saved.body) {
            note = fresh
            saved = fresh
        } else {
            // 本地有未保存编辑：只合并非文本字段
            note = note.copy(
                translationText = fresh.translationText, translationLang = fresh.translationLang,
                translationSourceHash = fresh.translationSourceHash, translationStatus = fresh.translationStatus,
                translatedAt = fresh.translatedAt, reviewAt = fresh.reviewAt, reviewStep = fresh.reviewStep,
                reviewPick = fresh.reviewPick, meta = fresh.meta, reviewState = fresh.reviewState,
            )
        }
    }

    val dirty = note.title.trim() != saved.title || note.body.trim() != saved.body ||
        note.tags != saved.tags || note.category != saved.category || note.dueAt != saved.dueAt ||
        note.todoDone != saved.todoDone || note.pinned != saved.pinned

    val allTags = remember { vm.searchAllTags() }
    val cards = remember(version, noteId) { vm.flashcardsFor(noteId) }
    val ocr = remember(note.meta) { MetaUtil.ocr(note.meta) }
    val related = remember(note.id, note.body, note.tags, note.category, version) {
        Related.find(note, vm.allNotes())
    }
    val summaryLines = remember(note.body) { Summary.summarize(note.body) }
    val inReview = Review.inReviewPool(note, AppSettings.reviewTagSet())

    fun saveNow(quiet: Boolean = false): Boolean {
        val t = note.title.trim()
        val b = note.body.trim()
        if (t.isEmpty() && b.isEmpty() && note.imagePath.isNullOrBlank()) {
            if (!quiet) vm.emitToast("内容还是空的，先写点什么吧")
            return false
        }
        val updated = note.copy(title = t, body = b)
        vm.saveNote(updated)
        note = updated
        saved = updated
        if (!quiet) vm.emitToast("已保存")
        return true
    }

    val leave: () -> Unit = {
        if (dirty) saveNow(quiet = true)
        onBack()
    }
    LaunchedEffect(confirming) { if (confirming) { delay(3000); confirming = false } }
    BackHandler { leave() }

    Column(Modifier.fillMaxSize().background(Bg)) {
        KTopBar("笔记", "NOTE", onBack = leave, actions = {
            SelectablePill("导出", selected = true) { exportOpen = true }
            SelectablePill("更多", selected = false) { moreOpen = true }
        })
        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 12.dp)
        ) {
            // ---------------- 标题 / 原图 / 正文
            PaperField(
                value = note.title,
                onValueChange = { history.push(note.title, note.body); note = note.copy(title = it.replace("\n", " ")) },
                placeholder = "标题（可留空）", singleLine = true,
                textStyle = TextStyle(fontSize = 18.sp, fontWeight = FontWeight.SemiBold, color = TextMain),
            )
            if (!note.imagePath.isNullOrBlank()) {
                Spacer(Modifier.height(8.dp))
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    SelectablePill(if (showImage) "收起原图" else "展开原图", selected = false) { showImage = !showImage }
                    Text("图片操作在右上角「更多」里", fontSize = 10.5.sp, color = TextMuted)
                }
                if (showImage) {
                    Spacer(Modifier.height(6.dp))
                    ImageThumb(note.imagePath!!, onClick = { imageDialog = true })
                }
            }
            Spacer(Modifier.height(10.dp))
            PaperField(
                value = note.body,
                onValueChange = { history.push(note.title, note.body); note = note.copy(body = it) },
                placeholder = "写点什么…", minHeight = 220.dp,
                textStyle = TextStyle(fontSize = 16.sp, color = TextMain, lineHeight = 26.sp),
            )
            Spacer(Modifier.height(6.dp))
            Text(
                "已写 ${TextUtil.charCount(note.body)} 字 · ${if (dirty) "有改动未保存，返回会自动保存" else "已保存"}",
                fontSize = 11.sp, color = TextMuted,
            )

            // ---------------- 分类 / 置顶 / 标签
            Spacer(Modifier.height(12.dp))
            SectionLabel("分类")
            Spacer(Modifier.height(6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                listOf("", "灵光一现", "学习", "工作", "生活").forEach { c ->
                    SelectablePill(if (c.isBlank()) "不分类" else c, selected = note.category == c) {
                        note = note.copy(category = c)
                        vm.setCategory(noteId, c)
                        saved = saved.copy(category = c)
                    }
                }
                SelectablePill(if (note.pinned) "已置顶 ✓" else "置顶", selected = note.pinned) {
                    note = note.copy(pinned = !note.pinned)
                    vm.setPinned(noteId, note.pinned)
                    saved = saved.copy(pinned = note.pinned)
                }
            }
            Spacer(Modifier.height(12.dp))
            TagEditorInline(tags = note.tags, allTags = allTags, onChange = { newTags ->
                note = note.copy(tags = newTags)
                vm.setTags(noteId, newTags)
                saved = saved.copy(tags = newTags)
            })

            // ---------------- 到期日
            Spacer(Modifier.height(12.dp))
            SectionLabel("到期日")
            Spacer(Modifier.height(6.dp))
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (note.dueAt.isNotBlank()) {
                    TagChip(
                        if (note.todoDone) "✓ ${Dates.dueLabel(note.dueAt)} 已完成" else Dates.dueLabel(note.dueAt),
                        if (note.todoDone) ChipTone.Normal else ChipTone.Danger,
                    )
                } else {
                    Text("没有到期日", fontSize = 12.sp, color = TextMuted)
                }
            }
            Spacer(Modifier.height(6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                SelectablePill("从正文识别日期", selected = false) {
                    val d = Dates.parseDue(note.body)
                    if (d.isBlank()) vm.emitToast("正文里没找到日期（试试：明天 / 下周三 / 3天后 / 12月20日）")
                    else {
                        note = note.copy(dueAt = d, todoDone = false)
                        vm.setDue(noteId, d, false)
                        saved = saved.copy(dueAt = d, todoDone = false)
                        vm.emitToast("已设到期日：${Dates.dueLabel(d)}")
                    }
                }
                if (note.dueAt.isNotBlank()) {
                    SelectablePill(if (note.todoDone) "恢复未完成" else "标为完成", selected = note.todoDone) {
                        val nd = !note.todoDone
                        note = note.copy(todoDone = nd)
                        vm.setTodoDone(noteId, nd)
                        saved = saved.copy(todoDone = nd)
                    }
                    SelectablePill("清除到期日", selected = false) {
                        note = note.copy(dueAt = "", todoDone = false)
                        vm.setDue(noteId, "", false)
                        saved = saved.copy(dueAt = "", todoDone = false)
                        vm.emitToast("已清除到期日")
                    }
                }
            }

            // ---------------- 复习
            Spacer(Modifier.height(12.dp))
            SectionLabel("间隔复习")
            Spacer(Modifier.height(6.dp))
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                val dueTxt = if (!inReview) "不在复习池"
                else if (note.reviewAt.isBlank()) "现在可翻"
                else "下次 ${Review.nextDue(note).toLocalDate()}（第 ${note.reviewStep + 1} 阶）"
                Text(dueTxt, fontSize = 12.sp, color = if (inReview) TextBody else TextMuted, modifier = Modifier.weight(1f))
                if (inReview) {
                    SecondaryButton("退出复习", onClick = {
                        note = note.copy(reviewPick = "out"); vm.setReviewPick(noteId, "out"); saved = saved.copy(reviewPick = "out")
                        vm.emitToast("已设为不进复习")
                    })
                } else {
                    PrimaryButton("加入复习", onClick = {
                        note = note.copy(reviewPick = "in"); vm.setReviewPick(noteId, "in"); saved = saved.copy(reviewPick = "in")
                        vm.emitToast("已加入复习")
                    })
                }
            }
            if (note.reviewPick == "in" || note.reviewPick == "out") {
                Text(
                    if (note.reviewPick == "in") "单篇强制加入复习（优先于标签规则）" else "单篇强制不进复习（优先于标签规则）",
                    fontSize = 10.5.sp, color = TextMuted,
                )
            } else {
                Text("默认按标签进复习池：${AppSettings.reviewTags}（可在设置里改）", fontSize = 10.5.sp, color = TextMuted)
            }

            

            // ---------------- OCR 核对
            if (note.needsReview || ocr.level != "high" || ocr.lowMarks.isNotEmpty() || ocr.filtered.isNotEmpty()) {
                Spacer(Modifier.height(12.dp))
                OcrCheckCard(
                    level = ocr.level, lowMarks = ocr.lowMarks, filtered = ocr.filtered,
                    onRestore = { line ->
                        val nb = (note.body.trimEnd() + "\n" + line).trim()
                        val nm = MetaUtil.buildOcr(ocr.level, ocr.filtered - line, ocr.lowMarks, ocr.sourceImage)
                        note = note.copy(body = nb, meta = nm)
                        vm.saveNote(note); saved = note
                        vm.emitToast("已恢复这行到正文")
                    },
                )
                if (note.needsReview) {
                    Spacer(Modifier.height(6.dp))
                    SelectablePill("✓ 文字已核对", selected = false) {
                        note = note.copy(reviewState = "reviewed")
                        vm.markReviewed(noteId)
                        saved = saved.copy(reviewState = "reviewed")
                        vm.emitToast("已标为已核对")
                    }
                }
            }

            // ---------------- 译文显示
            Spacer(Modifier.height(12.dp))
            SectionLabel("译文")
            Spacer(Modifier.height(6.dp))
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SelectablePill(if (showTrans) "译文显示：开" else "译文显示：关", selected = showTrans) { showTrans = !showTrans }
                val stale = note.translationText.isNotBlank() && note.translationSourceHash != Translate.hash(note.body.trim())
                if (note.translationText.isNotBlank()) {
                    TagChip(if (stale) "译文已过期" else "译文有效", if (stale) ChipTone.Danger else ChipTone.Accent)
                }
            }
            if (showTrans) {
                Spacer(Modifier.height(6.dp))
                val stale = note.translationText.isNotBlank() && note.translationSourceHash != Translate.hash(note.body.trim())
                if (note.translationText.isBlank()) {
                    Text(
                        if (note.translationStatus == "failed") "上次翻译失败：首次使用需要联网下载英中/中英语言模型；设备不支持时会用内置词库兜底。"
                        else "本地离线英↔中翻译（首次需要联网下载语言模型，之后离线可用）。",
                        fontSize = 11.sp, color = if (note.translationStatus == "failed") Danger else TextMuted, lineHeight = 17.sp,
                    )
                    Spacer(Modifier.height(6.dp))
                    SelectablePill(if (transBusy) "翻译中…" else "生成译文", selected = false) {
                        if (!transBusy && note.body.isNotBlank()) {
                            transBusy = true
                            if (saveNow(quiet = true)) vm.translateNote(noteId)
                            transBusy = false
                        }
                    }
                } else {
                    if (stale) Text("⚠ 原文已修改，下面的译文可能已过期，建议重新翻译。", fontSize = 11.sp, color = Danger)
                    Spacer(Modifier.height(4.dp))
                    Box(Modifier.fillMaxWidth().clip(RoundedCornerShape(RadiusCtl)).background(Surface).padding(10.dp)) {
                        Text(note.translationText, fontSize = 13.5.sp, color = TextBody, lineHeight = 22.sp)
                    }
                    Spacer(Modifier.height(6.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        SelectablePill("重新翻译", selected = false) {
                            if (saveNow(quiet = true)) vm.translateNote(noteId)
                        }
                        SelectablePill("删除译文", selected = false) {
                            vm.deleteTranslation(noteId)
                            note = note.copy(translationText = "", translationLang = "", translationSourceHash = "", translationStatus = "none")
                            saved = saved.copy(translationText = "", translationLang = "", translationSourceHash = "", translationStatus = "none")
                            vm.emitToast("已删除译文")
                        }
                    }
                }
            }

            // ---------------- 反思总结（提一句）
            if (summaryLines.isNotEmpty()) {
                Spacer(Modifier.height(12.dp))
                Column(
                    Modifier.fillMaxWidth().clip(RoundedCornerShape(RadiusCard)).background(Card)
                        .border(1.dp, Hairline, RoundedCornerShape(RadiusCard)).padding(12.dp),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text("提一句 · 反思总结", fontSize = 13.sp, fontWeight = FontWeight.Bold, color = TextMain)
                        Spacer(Modifier.weight(1f))
                        SelectablePill(if (summaryOpen) "收起" else "展开", selected = false) { summaryOpen = !summaryOpen }
                    }
                    if (summaryOpen) {
                        Spacer(Modifier.height(8.dp))
                        summaryLines.forEach { line ->
                            Row(Modifier.fillMaxWidth().padding(vertical = 3.dp)) {
                                Text(line.label, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = Primary, modifier = Modifier.width(40.dp))
                                Text(
                                    line.text + if (line.inferred) "（推断）" else "",
                                    fontSize = 13.sp,
                                    color = if (line.inferred) TextMuted else TextBody,
                                    lineHeight = 20.sp,
                                    modifier = Modifier.weight(1f),
                                )
                            }
                        }
                        Spacer(Modifier.height(6.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            SelectablePill("复制这几句", selected = false) {
                                copyText(ctx, Summary.copyText(summaryLines))
                                vm.emitToast("已复制反思总结")
                            }
                        }
                        Spacer(Modifier.height(4.dp))
                        Text("纯规则从原文里提的；原文没写的地方标了「推断」转灰。只是一个提醒，不是非要回答的问题。", fontSize = 10.sp, color = TextMuted, lineHeight = 15.sp)
                    }
                }
            }

            // ---------------- 相关笔记
            if (related.isNotEmpty()) {
                Spacer(Modifier.height(12.dp))
                SectionLabel("相关笔记")
                Spacer(Modifier.height(6.dp))
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    related.forEach { item ->
                        Column(
                            Modifier.fillMaxWidth().clip(RoundedCornerShape(RadiusCtl)).background(Card)
                                .border(1.dp, Hairline, RoundedCornerShape(RadiusCtl))
                                .clickable { onOpenOtherNote(item.note.id) }.padding(10.dp),
                        ) {
                            Text(item.note.title.ifBlank { "无标题" }, fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = TextMain, maxLines = 1)
                            Spacer(Modifier.height(2.dp))
                            Text(item.reason, fontSize = 11.sp, color = TextMuted, maxLines = 2)
                        }
                    }
                }
            }
            Spacer(Modifier.height(20.dp))
        }
        BottomActionBar {
            SecondaryButton("撤回", onClick = {
                val prev = history.undo(note.title, note.body)
                if (prev == null) vm.emitToast("没有可撤回的改动了")
                else { note = note.copy(title = prev.first, body = prev.second); vm.emitToast("已撤回") }
            })
            PrimaryButton(
                text = "保存",
                onClick = { saveNow() },
                enabled = dirty || note.title.isNotBlank() || note.body.isNotBlank(),
                modifier = Modifier.weight(1f),
            )
        }
    }

    if (imageDialog && !note.imagePath.isNullOrBlank()) ImageDialog(note.imagePath!!) { imageDialog = false }
    if (removeImgConfirm) {
        ConfirmDialog(
            title = "去掉原图？",
            message = "这条笔记的截图原图会被删除（正文保留），之后不能恢复。",
            confirmText = "去掉原图", danger = true,
            onDismiss = { removeImgConfirm = false },
            onConfirm = {
                removeImgConfirm = false
                vm.removeNoteImage(note)
                note = note.copy(imagePath = null)
                saved = saved.copy(imagePath = null)
                vm.emitToast("已去掉原图")
            },
        )
    }
    if (confirmDelete) {
        ConfirmDialog(
            title = "删除这条笔记？",
            message = "删除后无法恢复，关联的闪卡和复习进度也会一起清掉。",
            confirmText = "删除", danger = true,
            onDismiss = { confirmDelete = false },
            onConfirm = {
                confirmDelete = false
                vm.delete(noteId)
                vm.emitToast("已删除")
                onBack()
            },
        )
    }
    if (moreOpen) {
        val moreSections = buildList {
            add(HubSection("内容与展示", listOf(
                HubOption(
                    title = "生成闪卡",
                    subtitle = "从正文自动拆正反面" + if (cards.isEmpty()) "" else "（已有 ${cards.size} 张）",
                    badge = if (cards.isEmpty()) "" else "${cards.size} 张",
                    onClick = {
                        moreOpen = false
                        if (note.body.isBlank()) vm.emitToast("正文为空，写点内容再生成")
                        else if (saveNow(quiet = true)) {
                            val n = vm.generateFlashcardsFromNote(note)
                            vm.emitToast(if (n > 0) "已生成 $n 张闪卡" else "这段内容分不出正反面，先写得有层次一点")
                        }
                    },
                ),
                HubOption(
                    title = "贴到屏幕",
                    subtitle = "把标题、正文和原图钉在最上层，可拖动 / 调透明度 / 关闭",
                    onClick = {
                        moreOpen = false
                        if (!Settings.canDrawOverlays(ctx)) vm.emitToast("先开启悬浮球权限（显示在其他应用上层）才能贴图/贴文字")
                        else if (saveNow(quiet = true)) {
                            PinService.start(ctx, note.title, note.body, note.imagePath)
                            vm.emitToast("已贴到屏幕，可拖动/调透明度/关闭")
                        }
                    },
                ),
            )))
            if (!note.imagePath.isNullOrBlank()) {
                add(HubSection("原图", listOf(
                    HubOption("查看原图", "放大看截图和 OCR 识字来源", onClick = { moreOpen = false; imageDialog = true }),
                    HubOption(
                        "去掉原图", "只删除截图原图，正文保留，不能恢复", danger = true,
                        onClick = { moreOpen = false; removeImgConfirm = true },
                    ),
                )))
            }
            add(HubSection("危险操作", listOf(
                HubOption(
                    "删除笔记", "删除后无法恢复（含闪卡和复习进度）", danger = true,
                    onClick = { moreOpen = false; confirmDelete = true },
                ),
            )))
        }
        ActionHubDialog(
            title = "更多操作",
            subtitle = note.title.ifBlank { "无标题笔记" },
            sections = moreSections,
            onDismiss = { moreOpen = false },
        )
    }
    if (exportOpen) {
        ExportDialog(
            note = note,
            onDismiss = { exportOpen = false },
            onNeedTranslation = { vm.emitToast("还没有译文，先在详情页「译文」里生成") },
            onPick = { kind, bilingual ->
                exportOpen = false
                when (kind) {
                    "copy_md" -> {
                        copyText(ctx, Exporter.buildMarkdown(note, bilingual = false, imageHref = null))
                        vm.emitToast(
                            if (note.imagePath.isNullOrBlank()) "已复制 Markdown，可粘到 Obsidian / Notion"
                            else "已复制 Markdown（不含原图）"
                        )
                    }
                    "copy_rich" -> {
                        copyRichText(
                            ctx,
                            plain = Exporter.buildTxt(note, bilingual = false),
                            html = Exporter.buildHtml(note, bilingual = false, image = null),
                        )
                        vm.emitToast(
                            if (note.imagePath.isNullOrBlank()) "已复制富文本，可粘到 Notion / 印象笔记"
                            else "已复制富文本（不含原图）"
                        )
                    }
                    else -> performExport(ctx, note, kind, bilingual, scope, vm)
                }
            },
        )
    }
}

@Composable
private fun SectionLabel(text: String) {
    Text(text, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, color = TextMuted, letterSpacing = 0.5.sp)
}

/** 二级导出中心：先选目标软件/格式与原文/译文，文件类再进系统分享/保存选择。 */
@Composable
private fun ExportDialog(
    note: Note,
    onDismiss: () -> Unit,
    onNeedTranslation: () -> Unit,
    onPick: (String, Boolean) -> Unit,
) {
    var bilingual by remember { mutableStateOf(false) }
    val hasTrans = note.translationText.isNotBlank()
    ActionHubDialog(
        title = "导出到哪里？",
        subtitle = "先选目标软件或文件格式；文件类下一步再选具体打开 / 保存的位置",
        onDismiss = onDismiss,
        leading = {
            Text("导出内容", fontSize = 11.sp, fontWeight = FontWeight.SemiBold, color = TextMuted, letterSpacing = 0.8.sp)
            Spacer(Modifier.height(6.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                SelectablePill("原文", selected = !bilingual) { bilingual = false }
                SelectablePill("原文 + 译文", selected = bilingual) {
                    if (hasTrans) bilingual = true else onNeedTranslation()
                }
            }
            Spacer(Modifier.height(5.dp))
            Text(
                if (hasTrans) "已选：${if (bilingual) "原文 + 译文" else "只导出原文"}"
                else "还没有译文；先在详情页「译文」里生成，就能选双语导出。",
                fontSize = 10.5.sp, color = if (hasTrans) TextMuted else Danger, lineHeight = 15.sp,
            )
        },
        sections = listOf(
            HubSection("笔记软件 / 知识库", listOf(
                HubOption(
                    "Markdown 文档（.md）",
                    "Obsidian / Notion / Typora / Logseq / 思源；带原图时自动打成 zip",
                    badge = ".md",
                    onClick = { onPick("md", bilingual) },
                ),
                HubOption(
                    "印象笔记（.enex）",
                    "印象笔记 / Evernote 原生导入格式，标签、原图、时间一起带",
                    badge = ".enex",
                    onClick = { onPick("enex", bilingual) },
                ),
                HubOption(
                    "单文件网页（HTML）",
                    "图片内嵌，浏览器直接看，也能拖进语雀 / Word",
                    badge = ".html",
                    onClick = { onPick("html", bilingual) },
                ),
                HubOption(
                    "复制 Markdown",
                    "不生成文件，直接粘到 Obsidian / Notion",
                    badge = "剪贴板",
                    onClick = { onPick("copy_md", bilingual) },
                ),
                HubOption(
                    "复制富文本",
                    "保留蓝白排版，粘到 Notion / 印象笔记",
                    badge = "剪贴板",
                    onClick = { onPick("copy_rich", bilingual) },
                ),
            )),
            HubSection("办公文档 / 打印", listOf(
                HubOption(
                    "PDF 文档",
                    "排版固定，直接阅读 / 打印；可带原文 + 译文",
                    badge = ".pdf",
                    onClick = { onPick("pdf", bilingual) },
                ),
                HubOption(
                    "Word 文档（.docx）",
                    "Word / WPS 打开，也能导入 Notion、飞书文档",
                    badge = ".docx",
                    onClick = { onPick("docx", bilingual) },
                ),
                HubOption(
                    "纯文本（.txt）",
                    "只要文字，体积最小",
                    badge = ".txt",
                    onClick = { onPick("txt", bilingual) },
                ),
            )),
        ),
    )
}

private fun performExport(
    ctx: android.content.Context, note: Note, kind: String, bilingual: Boolean,
    scope: kotlinx.coroutines.CoroutineScope, vm: MainViewModel,
) {
    scope.launch {
        val f = withContext(Dispatchers.IO) {
            runCatching {
                when (kind) {
                    "pdf" -> Exporter.exportPdf(ctx, note, bilingual)
                    "txt" -> Exporter.exportTxt(ctx, note, bilingual)
                    "md" -> Exporter.exportMarkdown(ctx, note, bilingual)
                    "html" -> Exporter.exportHtml(ctx, note, bilingual)
                    "docx" -> Exporter.exportDocx(ctx, note, bilingual)
                    else -> Exporter.exportEnex(ctx, note, bilingual)
                }
            }.getOrNull()
        }
        if (f == null) vm.emitToast("导出失败")
        else {
            val mime = when {
                f.name.endsWith(".zip") -> "application/zip"
                kind == "pdf" -> "application/pdf"
                kind == "txt" -> "text/plain"
                kind == "md" -> "text/markdown"
                kind == "html" -> "text/html"
                kind == "docx" -> "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                else -> "application/octet-stream"
            }
            vm.emitToast("已生成 ${f.name}，下一步选择目标软件或保存位置")
            runCatching { Exporter.share(ctx, f, mime, note.title) }
        }
    }
}
