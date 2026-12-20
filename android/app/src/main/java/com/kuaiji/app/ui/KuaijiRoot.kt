package com.kuaiji.app.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import android.widget.Toast
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import com.kuaiji.app.data.AppSettings
import com.kuaiji.app.data.NoteBus
import com.kuaiji.app.util.Review
import java.time.LocalDate

@Composable
fun KuaijiRoot(vm: MainViewModel) {
    val context = LocalContext.current
    val notes by vm.notes.collectAsState()
    val drafts by vm.drafts.collectAsState()
    val queue by vm.queue.collectAsState()
    val query by vm.query.collectAsState()
    val tag by vm.tag.collectAsState()
    val view by vm.view.collectAsState()
    val overlayOk by vm.overlayOk.collectAsState()
    val ballOn by vm.ballOn.collectAsState()
    val openId by vm.openNoteId.collectAsState()
    val openQueue by vm.openQueueId.collectAsState()
    val quickNew by vm.quickNewRequest.collectAsState()
    val searchReq by vm.searchRequest.collectAsState()
    val reqTab by vm.requestTab.collectAsState()
    val version by NoteBus.version.collectAsState()
    val allNotes = remember(version) { vm.allNotes() }

    var tab by rememberSaveable { mutableStateOf(0) }
    var sub by rememberSaveable { mutableStateOf("") }
    var editKind by rememberSaveable { mutableStateOf("draft") }
    var editSrc by rememberSaveable { mutableStateOf(-1L) }
    val todayKey = LocalDate.now().toString()
    val homeQuote = remember(allNotes, AppSettings.lineTags, todayKey) {
        Review.lineOfDay(allNotes, AppSettings.lineTagSet()) ?: QUOTES.random()
    }
    val clipReq by vm.clipboardRequest.collectAsState()

    LaunchedEffect(Unit) {
        vm.toast.collect { msg -> Toast.makeText(context, msg, Toast.LENGTH_SHORT).show() }
    }
    // 快捷方式 / 分享进来的「剪贴板存一条」
    LaunchedEffect(clipReq) {
        if (clipReq) {
            vm.consumeClipboardRequest()
            val txt = readClipboard(context)
            vm.saveClipboardText(txt)
        }
    }

    LaunchedEffect(openId) {
        val id = openId ?: return@LaunchedEffect
        vm.consumeOpen()
        tab = 2
        editKind = "note"
        editSrc = id
        sub = "edit"
    }
    LaunchedEffect(openQueue) {
        val id = openQueue ?: return@LaunchedEffect
        vm.consumeOpenQueue()
        tab = 1
        editKind = "queue"
        editSrc = id
        sub = "edit"
    }
    LaunchedEffect(quickNew) {
        if (quickNew) {
            vm.consumeQuickNew()
            editKind = "draft"
            editSrc = -1L
            sub = "edit"
        }
    }
    LaunchedEffect(searchReq) {
        if (searchReq) {
            vm.consumeSearch()
            sub = "search"
        }
    }
    LaunchedEffect(reqTab) {
        val t = reqTab ?: return@LaunchedEffect
        vm.consumeTab()
        sub = ""
        tab = t
    }

    when (sub) {
        "settings" -> SettingsScreen(
            overlayOk = overlayOk,
            ballOn = ballOn,
            noteCount = allNotes.size,
            draftCount = drafts.size,
            queueCount = queue.size,
            onBack = { sub = "" },
            onRequestOverlay = { openOverlayPermission(context) },
            onStartBall = vm::startBall,
            onStopBall = vm::stopBall,
        )

        "search" -> SearchScreen(
            vm = vm,
            onOpenNote = { id -> editKind = "note"; editSrc = id; sub = "edit" },
            onClose = { sub = "" },
        )

        "review" -> ReviewScreen(
            vm = vm,
            onOpenNote = { id -> editKind = "note"; editSrc = id; sub = "edit" },
            onClose = { sub = "" },
        )

        "flashcards" -> FlashcardReviewScreen(vm = vm, onClose = { sub = "" })

        "edit" -> EditScreen(
            req = when (editKind) {
                "note" -> EditRequest.Note(editSrc)
                "queue" -> EditRequest.Queue(editSrc)
                else -> EditRequest.Draft(editSrc)
            },
            vm = vm,
            onBack = { sub = "" },
            onCommitted = {
                sub = ""
                tab = if (editKind == "queue") 1 else 2
            },
            onEditImage = { id -> editSrc = id; sub = "imgedit" },
            onOpenOtherNote = { id -> editKind = "note"; editSrc = id; sub = "edit" },
        )

        "imgedit" -> ImageEditorScreen(
            queueId = editSrc,
            vm = vm,
            onCancel = { sub = "edit" },
            onSaved = { sub = "edit" },
        )

        else -> Scaffold(
            containerColor = Bg,
            contentWindowInsets = WindowInsets(0, 0, 0, 0),
        ) { padding ->
            Column(Modifier.fillMaxSize().padding(padding).background(Bg).imePadding()) {
                Box(Modifier.weight(1f).fillMaxWidth()) {
                    when (tab) {
                        0 -> NotesEntryScreen(
                            drafts = drafts,
                            onOpenDraft = { id -> editKind = "draft"; editSrc = id; sub = "edit" },
                            onNewDraft = { editKind = "draft"; editSrc = -1L; sub = "edit" },
                            onOpenSettings = { sub = "settings" },
                            onOpenSearch = { sub = "search" },
                            onSaveClipboard = {
                                val txt = readClipboard(context)
                                vm.saveClipboardText(txt)
                            },
                            onTogglePinDraft = { d -> vm.setDraftPinned(d.id, !d.pinned) },
                            onDeleteDraft = { d -> vm.deleteDraft(d.id); vm.emitToast("草稿已删除") },
                            quote = homeQuote,
                        )

                        1 -> WorkshopScreen(
                            queue = queue,
                            onOpenItem = { id -> editKind = "queue"; editSrc = id; sub = "edit" },
                            onOpenSettings = { sub = "settings" },
                            onOpenSearch = { sub = "search" },
                            onMerge = { ids ->
                                val newId = vm.mergeQueue(ids)
                                if (newId == null) vm.emitToast("合并失败") else vm.emitToast("已合并成 1 条待整理")
                            },
                            onMakeFlashcards = { ids ->
                                val items = ids.mapNotNull { vm.queueItem(it) }
                                val n = vm.generateFlashcardsFromQueue(items)
                                vm.emitToast(if (n > 0) "已生成 $n 张闪卡" else "选中的条目没有文字可生成闪卡")
                            },
                        )

                        else -> LibraryScreen(
                            vm = vm,
                            notes = notes,
                            allNotes = allNotes,
                            query = query,
                            tag = tag,
                            view = view,
                            onOpenNote = { id -> editKind = "note"; editSrc = id; sub = "edit" },
                            onOpenReview = { sub = "review" },
                            onOpenFlashcards = { sub = "flashcards" },
                            onOpenSettings = { sub = "settings" },
                            onOpenSearch = { sub = "search" },
                        )
                    }
                }
                BottomNavBar(active = tab, onSelect = { tab = it })
            }
        }
    }
}

private fun openOverlayPermission(context: Context) {
    try {
        context.startActivity(
            Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + context.packageName))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        )
    } catch (_: Throwable) {
        try {
            context.startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (_: Throwable) {
        }
    }
}
