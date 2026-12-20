package com.kuaiji.app.data

import android.content.ContentValues
import android.database.Cursor
import com.kuaiji.app.util.SearchHit
import com.kuaiji.app.util.SearchUtil
import org.json.JSONArray
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class NoteStore(val helper: NotesDb) {

    companion object {
        fun nowStr(): String = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).format(Date())
    }

    // ------------------------------------------------------------------ 笔记库

    /**
     * 列表 + 搜索（模糊搜索，相关度排序）。
     * 范围 scope=all/title/body/tags/image；all 与 image 会搜图片信息（OCR 原始行、
     * 图表代码、表格数据、公式、文件名、有图/图中文字/图表/表格/公式等类型词）。
     * 数据量是个人笔记级别，内存过滤比拼复杂 SQL 更稳（也便于模糊匹配和图片 meta 解析）。
     */
    @Synchronized
    fun list(query: String = "", scope: String = "all"): List<Note> =
        searchHits(query, scope).map { it.note }

    /** 带相关度与命中理由的搜索，供搜索页 / 笔记库使用。 */
    @Synchronized
    fun searchHits(query: String = "", scope: String = "all"): List<SearchHit> =
        SearchUtil.search(allNotes(), query, scope)

    @Synchronized
    fun allNotes(): List<Note> {
        helper.readableDatabase.rawQuery(
            "SELECT * FROM notes ORDER BY pinned DESC, updated_at DESC, id DESC", null
        ).use { c ->
            val out = ArrayList<Note>(c.count)
            while (c.moveToNext()) out.add(rowToNote(c))
            return out
        }
    }

    @Synchronized
    fun get(id: Long): Note? {
        helper.readableDatabase.rawQuery("SELECT * FROM notes WHERE id = ?", arrayOf(id.toString())).use { c ->
            return if (c.moveToFirst()) rowToNote(c) else null
        }
    }

    @Synchronized
    fun add(
        title: String,
        body: String,
        category: String = "",
        imagePath: String? = null,
        meta: String = "{}",
        tags: List<String> = emptyList(),
        reviewState: String = "reviewed",
        dueAt: String = "",
    ): Long {
        val ts = nowStr()
        val cv = ContentValues().apply {
            put("title", title)
            put("body", body)
            put("category", category)
            put("tags", encodeTags(tags))
            put("image_path", imagePath)
            put("meta", meta)
            put("review_state", reviewState)
            put("due_at", dueAt)
            put("created_at", ts)
            put("updated_at", ts)
        }
        return helper.writableDatabase.insert(NotesDb.TABLE, null, cv)
    }

    @Synchronized
    fun update(id: Long, title: String, body: String): Boolean {
        val cv = ContentValues().apply {
            put("title", title)
            put("body", body)
            put("updated_at", nowStr())
        }
        return helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(id.toString())) > 0
    }

    /** 整条写回（编辑页保存所有字段时用）。 */
    @Synchronized
    fun updateFull(note: Note) {
        val cv = ContentValues().apply {
            put("title", note.title)
            put("body", note.body)
            put("category", note.category)
            put("tags", encodeTags(note.tags))
            put("image_path", note.imagePath)
            put("meta", note.meta)
            put("pinned", if (note.pinned) 1 else 0)
            put("review_state", note.reviewState)
            put("due_at", note.dueAt)
            put("todo_done", if (note.todoDone) 1 else 0)
            put("review_at", note.reviewAt)
            put("review_step", note.reviewStep)
            put("review_pick", note.reviewPick)
            put("translation_text", note.translationText)
            put("translation_lang", note.translationLang)
            put("translation_source_hash", note.translationSourceHash)
            put("translation_status", note.translationStatus)
            put("translated_at", note.translatedAt)
            put("updated_at", nowStr())
        }
        helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(note.id.toString()))
    }

    @Synchronized
    fun setPinned(id: Long, pinned: Boolean) {
        val cv = ContentValues().apply { put("pinned", if (pinned) 1 else 0); put("updated_at", nowStr()) }
        helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun setImagePath(id: Long, path: String?) {
        val cv = ContentValues().apply { put("image_path", path); put("updated_at", nowStr()) }
        helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun setTags(id: Long, tags: List<String>) {
        val cv = ContentValues().apply { put("tags", encodeTags(tags)); put("updated_at", nowStr()) }
        helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun setCategory(id: Long, category: String) {
        val cv = ContentValues().apply { put("category", category); put("updated_at", nowStr()) }
        helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun setMeta(id: Long, meta: String) {
        val cv = ContentValues().apply { put("meta", meta); put("updated_at", nowStr()) }
        helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun setDue(id: Long, dueAt: String, done: Boolean = false) {
        val cv = ContentValues().apply {
            put("due_at", dueAt)
            put("todo_done", if (done) 1 else 0)
            put("updated_at", nowStr())
        }
        helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun setTodoDone(id: Long, done: Boolean) {
        val cv = ContentValues().apply { put("todo_done", if (done) 1 else 0); put("updated_at", nowStr()) }
        helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun setReviewState(id: Long, state: String) {
        val cv = ContentValues().apply { put("review_state", state); put("updated_at", nowStr()) }
        helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun setReviewPick(id: Long, pick: String) {
        val cv = ContentValues().apply { put("review_pick", pick); put("updated_at", nowStr()) }
        helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun setReviewSchedule(id: Long, reviewAt: String, step: Int) {
        val cv = ContentValues().apply {
            put("review_at", reviewAt)
            put("review_step", step)
            put("updated_at", nowStr())
        }
        helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun setTranslation(
        id: Long,
        text: String,
        lang: String,
        sourceHash: String,
        status: String,
        translatedAt: String,
    ) {
        val cv = ContentValues().apply {
            put("translation_text", text)
            put("translation_lang", lang)
            put("translation_source_hash", sourceHash)
            put("translation_status", status)
            put("translated_at", translatedAt)
            put("updated_at", nowStr())
        }
        helper.writableDatabase.update(NotesDb.TABLE, cv, "id = ?", arrayOf(id.toString()))
    }

    /** 删除一条笔记，返回它原来的图片路径（如果有），由调用方决定是否删文件。 */
    @Synchronized
    fun delete(id: Long): String? {
        val db = helper.writableDatabase
        var path: String? = null
        db.rawQuery("SELECT image_path FROM notes WHERE id = ?", arrayOf(id.toString())).use { c ->
            if (c.moveToFirst() && !c.isNull(0)) path = c.getString(0)
        }
        db.delete(NotesDb.TABLE, "id = ?", arrayOf(id.toString()))
        db.delete(NotesDb.TABLE_FLASHCARDS, "note_id = ?", arrayOf(id.toString()))
        return path
    }

    @Synchronized
    fun count(): Int {
        helper.readableDatabase.rawQuery("SELECT COUNT(*) FROM notes", null).use { c ->
            return if (c.moveToFirst()) c.getInt(0) else 0
        }
    }

    /** 笔记库里出现过的所有标签（去重、按出现次数排序）。 */
    @Synchronized
    fun allTags(): List<String> {
        val count = LinkedHashMap<String, Int>()
        for (n in allNotes()) {
            n.tags.forEach { count[it] = (count[it] ?: 0) + 1 }
            if (n.category.isNotBlank() && n.category != "灵光一现") {
                count[n.category] = (count[n.category] ?: 0) + 1
            }
        }
        return count.entries.sortedByDescending { it.value }.map { it.key }
    }

    // ------------------------------------------------------------------ 草稿（记笔记）

    @Synchronized
    fun listDrafts(): List<Draft> {
        val db = helper.readableDatabase
        db.rawQuery("SELECT * FROM drafts ORDER BY pinned DESC, updated_at DESC, id DESC", null).use { c ->
            val out = ArrayList<Draft>(c.count)
            while (c.moveToNext()) out.add(rowToDraft(c))
            return out
        }
    }

    @Synchronized
    fun getDraft(id: Long): Draft? {
        helper.readableDatabase.rawQuery("SELECT * FROM drafts WHERE id = ?", arrayOf(id.toString())).use { c ->
            return if (c.moveToFirst()) rowToDraft(c) else null
        }
    }

    @Synchronized
    fun addDraft(title: String, body: String, imagePath: String? = null, tags: List<String> = emptyList()): Long {
        val ts = nowStr()
        val cv = ContentValues().apply {
            put("title", title)
            put("body", body)
            put("image_path", imagePath)
            put("tags", encodeTags(tags))
            put("created_at", ts)
            put("updated_at", ts)
        }
        return helper.writableDatabase.insert(NotesDb.TABLE_DRAFTS, null, cv)
    }

    @Synchronized
    fun updateDraft(id: Long, title: String, body: String, imagePath: String? = null, tags: List<String> = emptyList()): Boolean {
        val cv = ContentValues().apply {
            put("title", title)
            put("body", body)
            put("image_path", imagePath)
            put("tags", encodeTags(tags))
            put("updated_at", nowStr())
        }
        return helper.writableDatabase.update(NotesDb.TABLE_DRAFTS, cv, "id = ?", arrayOf(id.toString())) > 0
    }

    @Synchronized
    fun setDraftPinned(id: Long, pinned: Boolean) {
        val cv = ContentValues().apply { put("pinned", if (pinned) 1 else 0) }
        helper.writableDatabase.update(NotesDb.TABLE_DRAFTS, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun deleteDraft(id: Long): String? {
        val db = helper.writableDatabase
        var path: String? = null
        db.rawQuery("SELECT image_path FROM drafts WHERE id = ?", arrayOf(id.toString())).use { c ->
            if (c.moveToFirst() && !c.isNull(0)) path = c.getString(0)
        }
        db.delete(NotesDb.TABLE_DRAFTS, "id = ?", arrayOf(id.toString()))
        return path
    }

    @Synchronized
    fun countDrafts(): Int = countTable(NotesDb.TABLE_DRAFTS)

    // ------------------------------------------------------------------ 工坊待整理

    @Synchronized
    fun listQueue(): List<QueueItem> {
        helper.readableDatabase.rawQuery(
            "SELECT * FROM queue ORDER BY created_at DESC, id DESC", null
        ).use { c ->
            val out = ArrayList<QueueItem>(c.count)
            while (c.moveToNext()) out.add(rowToQueue(c))
            return out
        }
    }

    @Synchronized
    fun getQueue(id: Long): QueueItem? {
        helper.readableDatabase.rawQuery("SELECT * FROM queue WHERE id = ?", arrayOf(id.toString())).use { c ->
            return if (c.moveToFirst()) rowToQueue(c) else null
        }
    }

    @Synchronized
    fun addQueueItem(text: String, imagePath: String?, title: String = "", meta: String = "{}"): Long {
        val ts = nowStr()
        val cv = ContentValues().apply {
            put("title", title)
            put("text", text)
            put("image_path", imagePath)
            put("meta", meta)
            put("tags", "[]")
            put("created_at", ts)
            put("updated_at", ts)
        }
        return helper.writableDatabase.insert(NotesDb.TABLE_QUEUE, null, cv)
    }

    @Synchronized
    fun updateQueue(id: Long, title: String, text: String, tags: List<String>, meta: String) {
        val cv = ContentValues().apply {
            put("title", title)
            put("text", text)
            put("tags", encodeTags(tags))
            put("meta", meta)
            put("updated_at", nowStr())
        }
        helper.writableDatabase.update(NotesDb.TABLE_QUEUE, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun deleteQueueItem(id: Long): String? {
        val db = helper.writableDatabase
        var path: String? = null
        db.rawQuery("SELECT image_path FROM queue WHERE id = ?", arrayOf(id.toString())).use { c ->
            if (c.moveToFirst() && !c.isNull(0)) path = c.getString(0)
        }
        db.delete(NotesDb.TABLE_QUEUE, "id = ?", arrayOf(id.toString()))
        return path
    }

    /** 工坊里编辑过图片：把队列项的 image_path 换成新文件，返回旧路径（调用方负责删旧文件）。 */
    @Synchronized
    fun updateQueueImage(id: Long, newPath: String?): String? {
        val db = helper.writableDatabase
        var old: String? = null
        db.rawQuery("SELECT image_path FROM queue WHERE id = ?", arrayOf(id.toString())).use { c ->
            if (c.moveToFirst() && !c.isNull(0)) old = c.getString(0)
        }
        val cv = ContentValues().apply {
            putNull("image_path")
            if (newPath != null) put("image_path", newPath)
            put("updated_at", nowStr())
        }
        db.update(NotesDb.TABLE_QUEUE, cv, "id = ?", arrayOf(id.toString()))
        return old
    }

    @Synchronized
    fun countQueue(): Int = countTable(NotesDb.TABLE_QUEUE)

    /**
     * 工坊整理完：把队列里的截图变成一条正式笔记（默认分类「灵光一现」），并移除队列项。
     * keepImage=false 时笔记不保留原图。返回新笔记 id；队列项不存在时返回 null。
     */
    @Synchronized
    fun commitQueue(
        queueId: Long,
        title: String,
        body: String,
        tags: List<String> = emptyList(),
        category: String = "灵光一现",
        keepImage: Boolean = true,
        meta: String? = null,
    ): Long? {
        val item = getQueue(queueId) ?: return null
        val m = meta ?: item.meta.ifBlank { "{\"ocr\":{\"engine\":\"mlkit\"}}" }
        val reviewState = try {
            val o = org.json.JSONObject(m).optJSONObject("ocr")
            if (o != null && (o.optString("level") == "low")) "unchecked" else "reviewed"
        } catch (_: Throwable) { "reviewed" }
        val noteId = add(
            title = title,
            body = body,
            category = category,
            imagePath = if (keepImage) item.imagePath else null,
            meta = m,
            tags = tags,
            reviewState = if (AppSettings.markLowConfidence) reviewState else "reviewed",
        )
        helper.writableDatabase.delete(NotesDb.TABLE_QUEUE, "id = ?", arrayOf(queueId.toString()))
        return noteId
    }

    /** 工坊多选合并：按勾选顺序把多条待整理合并成一条（正文用空行拼接，保留首个有图的图片）。 */
    @Synchronized
    fun mergeQueue(ids: List<Long>): Long? {
        if (ids.isEmpty()) return null
        val items = ids.mapNotNull { getQueue(it) }
        if (items.isEmpty()) return null
        val text = items.joinToString("\n\n") { it.text.trim() }.trim()
        val title = items.firstNotNullOfOrNull { it.title.ifBlank { null } }
            ?: items.first().title
        val image = items.firstNotNullOfOrNull { it.imagePath }
        val tags = items.flatMap { it.tags }.distinct()
        val meta = items.first().meta.ifBlank { "{}" }
        val ts = nowStr()
        val cv = ContentValues().apply {
            put("title", title.ifBlank { com.kuaiji.app.util.TextUtil.titleFromBody(text) })
            put("text", text)
            put("image_path", image)
            put("tags", encodeTags(tags))
            put("meta", meta)
            put("created_at", ts)
            put("updated_at", ts)
        }
        val db = helper.writableDatabase
        val newId = db.insert(NotesDb.TABLE_QUEUE, null, cv)
        for (id in ids) db.delete(NotesDb.TABLE_QUEUE, "id = ?", arrayOf(id.toString()))
        return newId
    }

    // ------------------------------------------------------------------ 闪卡

    @Synchronized
    fun addFlashcard(noteId: Long, front: String, back: String): Long {
        val ts = nowStr()
        val cv = ContentValues().apply {
            put("note_id", noteId)
            put("front", front)
            put("back", back)
            put("due_at", ts)
            put("interval_min", 0)
            put("last_review_at", "")
            put("created_at", ts)
        }
        return helper.writableDatabase.insert(NotesDb.TABLE_FLASHCARDS, null, cv)
    }

    @Synchronized
    fun listFlashcards(noteId: Long? = null): List<Flashcard> {
        val sql = if (noteId != null) "SELECT * FROM flashcards WHERE note_id = ? ORDER BY id DESC"
        else "SELECT * FROM flashcards ORDER BY due_at ASC, id ASC"
        val args = if (noteId != null) arrayOf(noteId.toString()) else null
        helper.readableDatabase.rawQuery(sql, args).use { c ->
            val out = ArrayList<Flashcard>(c.count)
            while (c.moveToNext()) out.add(rowToFlashcard(c))
            return out
        }
    }

    @Synchronized
    fun listDueFlashcards(now: String = nowStr()): List<Flashcard> {
        helper.readableDatabase.rawQuery(
            "SELECT * FROM flashcards WHERE due_at <= ? ORDER BY due_at ASC, id ASC",
            arrayOf(now)
        ).use { c ->
            val out = ArrayList<Flashcard>(c.count)
            while (c.moveToNext()) out.add(rowToFlashcard(c))
            return out
        }
    }

    /** 记得：间隔拉长（10 分钟 → 1 小时 → 1 天 → 3 天 → 7 天…）；忘了：10 分钟后再出现。 */
    @Synchronized
    fun reviewFlashcard(id: Long, remembered: Boolean, now: String = nowStr()) {
        val card = helper.readableDatabase.rawQuery("SELECT * FROM flashcards WHERE id = ?", arrayOf(id.toString())).use { c ->
            if (c.moveToFirst()) rowToFlashcard(c) else null
        } ?: return
        val nextMin = if (!remembered) 0 else when {
            card.intervalMin <= 0 -> 60
            card.intervalMin < 60 -> 1440
            card.intervalMin < 1440 -> 1440 * 3
            else -> 1440 * 7
        }
        val due = addMinutes(now, if (nextMin == 0) 10 else nextMin)
        val cv = ContentValues().apply {
            put("interval_min", nextMin)
            put("due_at", due)
            put("last_review_at", now)
        }
        helper.writableDatabase.update(NotesDb.TABLE_FLASHCARDS, cv, "id = ?", arrayOf(id.toString()))
    }

    @Synchronized
    fun countDueFlashcards(now: String = nowStr()): Int {
        helper.readableDatabase.rawQuery(
            "SELECT COUNT(*) FROM flashcards WHERE due_at <= ?", arrayOf(now)
        ).use { c -> return if (c.moveToFirst()) c.getInt(0) else 0 }
    }

    // ------------------------------------------------------------------ 内部

    private fun countTable(table: String): Int {
        helper.readableDatabase.rawQuery("SELECT COUNT(*) FROM $table", null).use { c ->
            return if (c.moveToFirst()) c.getInt(0) else 0
        }
    }

    private fun rowToNote(c: Cursor): Note = Note(
        id = c.getLong(c.getColumnIndexOrThrow("id")),
        title = c.getString(c.getColumnIndexOrThrow("title")) ?: "",
        body = c.getString(c.getColumnIndexOrThrow("body")) ?: "",
        category = c.getString(c.getColumnIndexOrThrow("category")) ?: "",
        tags = decodeTags(c.getString(c.getColumnIndexOrThrow("tags"))),
        imagePath = c.getString(c.getColumnIndexOrThrow("image_path")),
        meta = optString(c, "meta", "{}"),
        pinned = c.getInt(c.getColumnIndexOrThrow("pinned")) != 0,
        reviewState = optString(c, "review_state", "reviewed"),
        dueAt = optString(c, "due_at", ""),
        todoDone = optInt(c, "todo_done", 0) != 0,
        reviewAt = optString(c, "review_at", ""),
        reviewStep = optInt(c, "review_step", 0),
        reviewPick = optString(c, "review_pick", ""),
        translationText = optString(c, "translation_text", ""),
        translationLang = optString(c, "translation_lang", ""),
        translationSourceHash = optString(c, "translation_source_hash", ""),
        translationStatus = optString(c, "translation_status", "none"),
        translatedAt = optString(c, "translated_at", ""),
        createdAt = c.getString(c.getColumnIndexOrThrow("created_at")) ?: "",
        updatedAt = c.getString(c.getColumnIndexOrThrow("updated_at")) ?: "",
    )

    private fun rowToDraft(c: Cursor): Draft = Draft(
        id = c.getLong(c.getColumnIndexOrThrow("id")),
        title = c.getString(c.getColumnIndexOrThrow("title")) ?: "",
        body = c.getString(c.getColumnIndexOrThrow("body")) ?: "",
        imagePath = optNullableString(c, "image_path"),
        tags = decodeTags(optString(c, "tags", "[]")),
        pinned = c.getInt(c.getColumnIndexOrThrow("pinned")) != 0,
        createdAt = c.getString(c.getColumnIndexOrThrow("created_at")) ?: "",
        updatedAt = c.getString(c.getColumnIndexOrThrow("updated_at")) ?: "",
    )

    private fun rowToQueue(c: Cursor): QueueItem = QueueItem(
        id = c.getLong(c.getColumnIndexOrThrow("id")),
        title = optString(c, "title", ""),
        text = c.getString(c.getColumnIndexOrThrow("text")) ?: "",
        imagePath = optNullableString(c, "image_path"),
        tags = decodeTags(optString(c, "tags", "[]")),
        meta = optString(c, "meta", "{}"),
        createdAt = c.getString(c.getColumnIndexOrThrow("created_at")) ?: "",
        updatedAt = optString(c, "updated_at", ""),
    )

    private fun rowToFlashcard(c: Cursor): Flashcard = Flashcard(
        id = c.getLong(c.getColumnIndexOrThrow("id")),
        noteId = c.getLong(c.getColumnIndexOrThrow("note_id")),
        front = c.getString(c.getColumnIndexOrThrow("front")) ?: "",
        back = c.getString(c.getColumnIndexOrThrow("back")) ?: "",
        dueAt = c.getString(c.getColumnIndexOrThrow("due_at")) ?: "",
        intervalMin = c.getInt(c.getColumnIndexOrThrow("interval_min")),
        lastReviewAt = c.getString(c.getColumnIndexOrThrow("last_review_at")) ?: "",
        createdAt = c.getString(c.getColumnIndexOrThrow("created_at")) ?: "",
    )

    private fun optNullableString(c: Cursor, col: String): String? {
        val i = c.getColumnIndex(col)
        if (i < 0 || c.isNull(i)) return null
        return c.getString(i)
    }

    private fun optString(c: Cursor, col: String, def: String): String {
        val i = c.getColumnIndex(col)
        if (i < 0 || c.isNull(i)) return def
        return c.getString(i) ?: def
    }

    private fun optInt(c: Cursor, col: String, def: Int): Int {
        val i = c.getColumnIndex(col)
        if (i < 0 || c.isNull(i)) return def
        return c.getInt(i)
    }

    fun encodeTags(tags: List<String>): String {
        val arr = JSONArray()
        tags.map { it.trim() }.filter { it.isNotEmpty() }.distinct().forEach { arr.put(it) }
        return arr.toString()
    }

    private fun decodeTags(raw: String?): List<String> {
        if (raw.isNullOrBlank()) return emptyList()
        try {
            val arr = JSONArray(raw)
            val out = ArrayList<String>(arr.length())
            for (i in 0 until arr.length()) {
                val t = arr.optString(i, "").trim()
                if (t.isNotEmpty()) out.add(t)
            }
            return out
        } catch (_: Throwable) {
            // 兼容桌面旧格式 [a, b]
            val s = raw.trim().removePrefix("[").removeSuffix("]").trim()
            if (s.isEmpty()) return emptyList()
            return s.split(",").map { it.trim().trim('"').trim('\'') }.filter { it.isNotEmpty() }
        }
    }

    private fun addMinutes(now: String, minutes: Int): String {
        return try {
            val fmt = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US)
            val d = fmt.parse(now) ?: Date()
            val cal = java.util.Calendar.getInstance()
            cal.time = d
            cal.add(java.util.Calendar.MINUTE, minutes)
            fmt.format(cal.time)
        } catch (_: Throwable) {
            now
        }
    }
}
