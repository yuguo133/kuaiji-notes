package com.kuaiji.app.ui

import android.app.Application
import android.content.Intent
import android.provider.Settings
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.kuaiji.app.KuaijiApp
import com.kuaiji.app.data.AppSettings
import com.kuaiji.app.data.Draft
import com.kuaiji.app.data.Flashcard
import com.kuaiji.app.data.Note
import com.kuaiji.app.data.NoteBus
import com.kuaiji.app.data.NoteStore
import com.kuaiji.app.data.QueueItem
import com.kuaiji.app.floatball.FloatBallService
import com.kuaiji.app.util.Dates
import com.kuaiji.app.util.TextUtil
import com.kuaiji.app.util.Translate
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import com.kuaiji.app.util.SearchHit

class MainViewModel(app: Application) : AndroidViewModel(app) {

    private val store = (app as KuaijiApp).store
    private val ctx = app

    // ---- 笔记库 / 记笔记草稿 / 工坊待整理，三层数据各一份 ----
    private val _notes = MutableStateFlow<List<Note>>(emptyList())
    val notes: StateFlow<List<Note>> = _notes

    private val _drafts = MutableStateFlow<List<Draft>>(emptyList())
    val drafts: StateFlow<List<Draft>> = _drafts

    private val _queue = MutableStateFlow<List<QueueItem>>(emptyList())
    val queue: StateFlow<List<QueueItem>> = _queue

    private val _dueCards = MutableStateFlow<List<Flashcard>>(emptyList())
    val dueCards: StateFlow<List<Flashcard>> = _dueCards

    private val _query = MutableStateFlow("")
    val query: StateFlow<String> = _query

    private val _tag = MutableStateFlow("全部")
    val tag: StateFlow<String> = _tag

    private val _view = MutableStateFlow("all") // all / today / due / unchecked
    val view: StateFlow<String> = _view

    private val _overlayOk = MutableStateFlow(false)
    val overlayOk: StateFlow<Boolean> = _overlayOk

    private val _ballOn = MutableStateFlow(false)
    val ballOn: StateFlow<Boolean> = _ballOn

    // 外部入口（通知 / 悬浮球 / 快捷方式 / 分享）
    val openNoteId = MutableStateFlow<Long?>(null)
    val openQueueId = MutableStateFlow<Long?>(null)
    val quickNewRequest = MutableStateFlow(false)
    val searchRequest = MutableStateFlow(false)
    val requestTab = MutableStateFlow<Int?>(null)

    private val _toast = MutableSharedFlow<String>(extraBufferCapacity = 8)
    val toast: SharedFlow<String> = _toast

    init {
        refreshAll()
        viewModelScope.launch {
            NoteBus.version.collect { refreshAll() }
        }
    }

    fun refresh() {
        _notes.value = store.list(_query.value, AppSettings.searchScope)
    }

    fun refreshAll() {
        refresh()
        _drafts.value = store.listDrafts()
        _queue.value = store.listQueue()
        _dueCards.value = store.listDueFlashcards()
    }

    fun setQuery(q: String) {
        _query.value = q
        refresh()
    }

    fun setTag(t: String) {
        _tag.value = t
    }

    fun setView(v: String) {
        _view.value = v
    }

    fun handleIntent(intent: Intent?) {
        if (intent == null) return
        val action = intent.action
        val noteId = intent.getLongExtra(MainActivity.EXTRA_NOTE_ID, -1L)
        intent.removeExtra(MainActivity.EXTRA_NOTE_ID)
        if (noteId > 0) openNoteId.value = noteId
        val queueId = intent.getLongExtra(MainActivity.EXTRA_QUEUE_ID, -1L)
        intent.removeExtra(MainActivity.EXTRA_QUEUE_ID)
        if (queueId > 0) openQueueId.value = queueId
        // 桌面快捷方式 <extra> 按字符串存；服务/悬浮球用布尔/整数。两种都认。
        val quick = intentFlag(intent, MainActivity.EXTRA_QUICK_NEW)
        intent.removeExtra(MainActivity.EXTRA_QUICK_NEW)
        if (quick) quickNewRequest.value = true
        val search = intentFlag(intent, MainActivity.EXTRA_SEARCH)
        intent.removeExtra(MainActivity.EXTRA_SEARCH)
        if (search) searchRequest.value = true
        val clip = intentFlag(intent, MainActivity.EXTRA_CLIPBOARD_SAVE)
        intent.removeExtra(MainActivity.EXTRA_CLIPBOARD_SAVE)
        if (clip) requestClipboardSave()
        // 系统分享「划词存」：任意应用选中文字 → 分享 → 快记
        if (action == Intent.ACTION_SEND) {
            val text = intent.getStringExtra(Intent.EXTRA_TEXT)
            if (!text.isNullOrBlank()) importText(text, fromShare = true)
            intent.action = null
        }
        val tab = intentInt(intent, MainActivity.EXTRA_TAB, -1)
        intent.removeExtra(MainActivity.EXTRA_TAB)
        if (tab in 0..2) requestTab.value = tab
    }

    private fun intentFlag(intent: Intent, key: String): Boolean =
        when (val raw = intent.extras?.get(key)) {
            is Boolean -> raw
            is Number -> raw.toInt() != 0
            is String -> raw.equals("true", ignoreCase = true) || raw == "1"
            else -> false
        }

    private fun intentInt(intent: Intent, key: String, def: Int): Int =
        when (val raw = intent.extras?.get(key)) {
            is Number -> raw.toInt()
            is String -> raw.toIntOrNull() ?: def
            else -> def
        }

    fun consumeOpen() { openNoteId.value = null }
    fun consumeOpenQueue() { openQueueId.value = null }
    fun consumeQuickNew() { quickNewRequest.value = false }
    fun consumeSearch() { searchRequest.value = false }
    fun consumeTab() { requestTab.value = null }

    fun refreshOverlayState() {
        _overlayOk.value = Settings.canDrawOverlays(ctx)
        _ballOn.value = FloatBallService.isRunning
    }

    fun startBall() {
        if (!Settings.canDrawOverlays(ctx)) {
            emitToast("请先开启「显示在其他应用上层」权限")
            return
        }
        FloatBallService.start(ctx)
        _ballOn.value = true
    }

    fun stopBall() {
        FloatBallService.stop(ctx)
        _ballOn.value = false
    }

    // ---------------------------------------------------------------- 笔记库

    fun note(id: Long): Note? = store.get(id)

    /** id 为空或 <=0 时新建；返回笔记 id。 */
    fun save(id: Long?, title: String, body: String): Long {
        val t = title.trim()
        val b = body.trim()
        return if (id != null && id > 0) {
            store.update(id, t, b)
            NoteBus.notifyChanged()
            id
        } else {
            val due = Dates.parseDue(b)
            val nid = store.add(t, b, "", null, "{}", dueAt = due)
            NoteBus.notifyChanged()
            nid
        }
    }

    fun saveNote(note: Note) {
        store.updateFull(note)
        NoteBus.notifyChanged()
    }

    fun delete(id: Long) {
        val path = store.delete(id)
        if (!path.isNullOrBlank()) runCatching { File(path).delete() }
        NoteBus.notifyChanged()
    }

    fun setPinned(id: Long, pinned: Boolean) {
        store.setPinned(id, pinned)
        NoteBus.notifyChanged()
    }

    fun setTags(id: Long, tags: List<String>) {
        store.setTags(id, tags)
        NoteBus.notifyChanged()
    }

    fun setCategory(id: Long, category: String) {
        store.setCategory(id, category)
        NoteBus.notifyChanged()
    }

    fun setDue(id: Long, dueAt: String, done: Boolean = false) {
        store.setDue(id, dueAt, done)
        NoteBus.notifyChanged()
    }

    fun setTodoDone(id: Long, done: Boolean) {
        store.setTodoDone(id, done)
        NoteBus.notifyChanged()
    }

    fun setReviewPick(id: Long, pick: String) {
        store.setReviewPick(id, pick)
        NoteBus.notifyChanged()
    }

    fun markReviewed(id: Long) {
        store.setReviewState(id, "reviewed")
        NoteBus.notifyChanged()
    }

    /** 去掉原图：库里的路径清空，旧图文件删掉。 */
    fun removeNoteImage(note: Note) {
        val old = note.imagePath
        store.setImagePath(note.id, null)
        if (!old.isNullOrBlank()) runCatching { File(old).delete() }
        NoteBus.notifyChanged()
    }

    fun updateNoteMeta(id: Long, meta: String) {
        store.setMeta(id, meta)
        NoteBus.notifyChanged()
    }

    fun setTranslation(id: Long, text: String, lang: String, sourceHash: String, status: String) {
        store.setTranslation(id, text, lang, sourceHash, status, NoteStore.nowStr())
        NoteBus.notifyChanged()
    }

    /** 后台翻译整条笔记（ML Kit 离线模型 + 本地兜底词库），完成后写库并提示。 */
    fun translateNote(noteId: Long) {
        val n = store.get(noteId) ?: return
        val source = n.body.trim()
        if (source.isEmpty()) {
            emitToast("正文还是空的，没有可翻译的内容")
            return
        }
        viewModelScope.launch {
            emitToast("正在翻译…")
            val res = withContext(Dispatchers.IO) {
                runCatching { Translate.translateBlocking(source) }
            }
            val r = res.getOrNull()
            if (r == null) {
                val msg = res.exceptionOrNull()?.message?.take(60) ?: "未知错误"
                store.setTranslation(noteId, "", "", Translate.hash(source), "failed", NoteStore.nowStr())
                NoteBus.notifyChanged()
                emitToast("翻译失败：首次使用需联网下载语言模型（$msg）")
            } else {
                store.setTranslation(noteId, r.text, r.targetLang, Translate.hash(source), "done", NoteStore.nowStr())
                NoteBus.notifyChanged()
                emitToast(if (r.engine == "mlkit") "翻译完成（离线模型）" else "翻译完成（内置词库）")
            }
        }
    }

    fun deleteTranslation(id: Long) {
        store.setTranslation(id, "", "", "", "none", "")
        NoteBus.notifyChanged()
    }

    /** 把正文拆成闪卡：每段首行当正面（提示），其余当背面（答案）；最多 8 张。 */
    fun generateFlashcardsFromNote(note: Note): Int {
        val cards = splitCards(note.title, note.body)
        cards.forEach { (f, b) -> store.addFlashcard(note.id, f, b) }
        if (cards.isNotEmpty()) NoteBus.notifyChanged()
        return cards.size
    }

    fun reviewFlashcard(card: Flashcard, remembered: Boolean) {
        store.reviewFlashcard(card.id, remembered)
        NoteBus.notifyChanged()
    }

    /** 间隔复习判定：记得→阶梯前进；没记住→明天再来。 */
    fun reviewNote(note: Note, remembered: Boolean) {
        val (ts, step) = com.kuaiji.app.util.Review.advance(note, remembered)
        store.setReviewSchedule(note.id, ts, step)
        NoteBus.notifyChanged()
    }

    fun allTags(): List<String> = store.allTags()

    fun flashcardsFor(noteId: Long): List<Flashcard> = store.listFlashcards(noteId)

    fun allNotes(): List<Note> = store.allNotes()

    fun searchNotes(query: String, scope: String): List<Note> = store.list(query, scope)

    /** 模糊搜索 + 图片信息搜索：带命中片段 / 相关度，搜索页用。 */
    fun searchHits(query: String, scope: String): List<SearchHit> = store.searchHits(query, scope)

    fun searchAllTags(): List<String> {
        val set = LinkedHashSet<String>()
        set.addAll(store.allTags())
        AppSettings.reviewTagSet().forEach { set.add(it) }
        AppSettings.lineTagSet().forEach { set.add(it) }
        return set.toList()
    }

    fun refreshSearch() {
        refresh()
    }

    // ---------------------------------------------------------------- 记笔记（草稿）

    fun draft(id: Long): Draft? = store.getDraft(id)

    fun saveDraft(id: Long?, title: String, body: String, imagePath: String? = null, tags: List<String> = emptyList()): Long {
        val t = title.trim()
        val b = body.trim()
        val rid = if (id != null && id > 0) {
            val old = store.getDraft(id)?.imagePath
            val path = imagePath ?: old
            store.updateDraft(id, t, b, path, tags)
            NoteBus.notifyChanged()
            id
        } else {
            val nid = store.addDraft(t, b, imagePath, tags)
            NoteBus.notifyChanged()
            nid
        }
        return rid
    }

    fun setDraftPinned(id: Long, pinned: Boolean) {
        store.setDraftPinned(id, pinned)
        NoteBus.notifyChanged()
    }

    fun deleteDraft(id: Long) {
        val path = store.deleteDraft(id)
        if (!path.isNullOrBlank()) runCatching { File(path).delete() }
        NoteBus.notifyChanged()
    }

    /** 草稿定型：写进笔记库（带图/标签/自动到期日），并删掉草稿（图片转交笔记，不删文件）。 */
    fun commitDraft(draftId: Long?, title: String, body: String, imagePath: String? = null, tags: List<String> = emptyList()): Long {
        val b = body.trim()
        val t = title.trim().ifEmpty { TextUtil.titleFromBody(b) }
        val d = if (draftId != null && draftId > 0) store.getDraft(draftId) else null
        val img = imagePath ?: d?.imagePath
        val due = Dates.parseDue(b)
        val nid = store.add(t, b, "", img, "{}", tags, dueAt = due)
        if (draftId != null && draftId > 0) store.deleteDraft(draftId)
        NoteBus.notifyChanged()
        return nid
    }

    // ---------------------------------------------------------------- 笔记工坊（待整理队列）

    fun queueItem(id: Long): QueueItem? = store.getQueue(id)

    fun updateQueue(id: Long, title: String, text: String, tags: List<String>, meta: String = "{}") {
        store.updateQueue(id, title, text, tags, meta)
        NoteBus.notifyChanged()
    }

    fun removeQueueImage(queueId: Long) {
        val old = store.updateQueueImage(queueId, null)
        if (!old.isNullOrBlank()) runCatching { File(old).delete() }
        NoteBus.notifyChanged()
    }

    /** 工坊整理完：队列项 → 笔记库（可带标签、选分类、保留/去掉原图）。 */
    fun commitQueue(
        queueId: Long,
        title: String,
        body: String,
        tags: List<String> = emptyList(),
        category: String = "灵光一现",
        keepImage: Boolean = true,
        meta: String? = null,
    ): Long? {
        val b = body.trim()
        val item = store.getQueue(queueId)
        val t = title.trim().ifEmpty {
            TextUtil.titleFromBody(b).ifEmpty { if (item?.imagePath != null) "截图" else "" }
        }
        val oldImg = item?.imagePath
        val due = Dates.parseDue(b)
        val nid = store.commitQueue(queueId, t, b, tags, category, keepImage, meta)
        if (nid != null) {
            if (due.isNotBlank()) store.setDue(nid, due, false)
            if (!keepImage && !oldImg.isNullOrBlank()) runCatching { File(oldImg).delete() }
            NoteBus.notifyChanged()
        }
        return nid
    }

    /** 工坊图片编辑保存：队列项指向新图，旧图删掉，通知各页刷新。 */
    fun updateQueueImage(queueId: Long, newPath: String) {
        val old = store.updateQueueImage(queueId, newPath)
        if (!old.isNullOrBlank() && old != newPath) runCatching { File(old).delete() }
        NoteBus.notifyChanged()
    }

    fun deleteQueue(id: Long) {
        val path = store.deleteQueueItem(id)
        if (!path.isNullOrBlank()) runCatching { File(path).delete() }
        NoteBus.notifyChanged()
    }

    /** 多选合并：按勾选顺序合并成一条待整理；被合并掉的其他图片文件顺手清理。 */
    fun mergeQueue(ids: List<Long>): Long? {
        val items = ids.mapNotNull { store.getQueue(it) }
        if (items.isEmpty()) return null
        val keepImg = items.firstNotNullOfOrNull { it.imagePath }
        val newId = store.mergeQueue(ids)
        items.mapNotNull { it.imagePath }.filter { it != keepImg }.forEach { p ->
            runCatching { File(p).delete() }
        }
        NoteBus.notifyChanged()
        return newId
    }

    /** 工坊条目 → 闪卡（note_id=0，独立闪卡）。返回生成张数。 */
    fun generateFlashcardsFromQueue(items: List<QueueItem>): Int {
        var count = 0
        for (it in items) {
            val body = it.text.trim()
            if (body.isBlank()) continue
            val cards = splitCards(it.title, body)
            cards.forEach { (f, b) -> store.addFlashcard(0, f, b); count++ }
        }
        if (count > 0) NoteBus.notifyChanged()
        return count
    }

    private fun splitCards(title: String, body: String): List<Pair<String, String>> {
        val b = body.trim()
        if (b.isEmpty()) return emptyList()
        val out = ArrayList<Pair<String, String>>()
        val paras = b.split(Regex("\\n\\s*\\n")).map { it.trim() }.filter { it.isNotEmpty() }
        for (p in paras) {
            val lines = p.lines().map { it.trim() }.filter { it.isNotEmpty() }
            if (lines.size >= 2) {
                val front = lines.first().take(80)
                val back = lines.drop(1).joinToString("\n").take(400)
                out.add(front to back)
            } else {
                val s = lines.firstOrNull() ?: continue
                val colon = Regex("[:：]").find(s)
                if (colon != null && colon.range.first in 1 until s.length - 1) {
                    out.add(s.substring(0, colon.range.first).trim() to s.substring(colon.range.last + 1).trim())
                } else {
                    val cut = (s.length / 3).coerceAtLeast(6).coerceAtMost(40)
                    if (s.length > cut + 4) out.add(s.take(cut) + "…" to s.drop(cut).trim())
                    else out.add((title.ifBlank { "问题" } + "：这一条讲了什么？") to s.take(400))
                }
            }
            if (out.size >= 8) break
        }
        return out.take(8)
    }

    // ---------------------------------------------------------------- 快捷入口 / 剪贴板 / 分享

    /** 悬浮球「随手写」小浮窗：回车直接入库，分类「灵光一现」。 */
    fun quickSave(text: String): Long? {
        val b = text.trim()
        if (b.isEmpty()) return null
        val nid = store.add(TextUtil.titleFromBody(b), b, "灵光一现", null, "{}", emptyList(), dueAt = Dates.parseDue(b))
        NoteBus.notifyChanged()
        emitToast("已存入笔记库 · ${TextUtil.charCount(b)} 字")
        return nid
    }

    /** 悬空/快捷方式传进来的「剪贴板存一条」请求（由界面收集后读剪贴板，兼容 onNewIntent）。 */
    val clipboardRequest = MutableStateFlow(false)

    fun requestClipboardSave() {
        clipboardRequest.value = true
    }

    fun consumeClipboardRequest(): Boolean {
        val v = clipboardRequest.value
        clipboardRequest.value = false
        return v
    }

    /** 剪贴板存一条：和前一条正文相同则跳过（去重），直接进笔记库。 */
    fun saveClipboardText(text: String?): Boolean {
        val t = text?.trim().orEmpty()
        if (t.isEmpty()) {
            emitToast("剪贴板里没有文字")
            return false
        }
        val latest = store.allNotes().firstOrNull()
        if (latest != null && latest.body.trim() == t) {
            emitToast("刚存过这条，没有重复保存")
            return false
        }
        val nid = store.add(TextUtil.titleFromBody(t), t, "灵光一现", null, "{}", emptyList(), dueAt = Dates.parseDue(t))
        NoteBus.notifyChanged()
        emitToast("已存 ${TextUtil.charCount(t)} 字 · ${TextUtil.titleFromBody(t).ifBlank { "剪贴板" }}")
        return nid > 0
    }

    fun importText(text: String, fromShare: Boolean) {
        val t = text.trim()
        if (t.isEmpty()) return
        val nid = store.add(TextUtil.titleFromBody(t), t, "灵光一现", null, "{}", emptyList(), dueAt = Dates.parseDue(t))
        NoteBus.notifyChanged()
        emitToast(if (fromShare) "已从分享存入笔记库" else "已存入笔记库")
        if (nid > 0) openNoteId.value = nid
    }

    fun emitToast(msg: String) {
        _toast.tryEmit(msg)
    }
}
