package com.kuaiji.app.util

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import com.kuaiji.app.data.NotesDb
import com.kuaiji.app.data.NoteStore
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.InputStream
import java.io.OutputStream
import java.security.MessageDigest
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.UUID
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

/**
 * 双端笔记共享包（.kuaiji，ZIP）：和桌面版 app/sync_bundle.py 同一格式。
 * - manifest.json：notes + flashcards（含稳定 sync_uid）
 * - images/<hash>.<ext>：笔记原图，按内容哈希去重
 * 导入时按 sync_uid 合并：新的覆盖旧的、旧版本跳过，不删本地已有笔记；重复导入不会变两份。
 */
object SyncBundle {

    const val FORMAT = "kuaiji-share"
    const val VERSION = 1
    private val TS = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")
    private val FILE_TS = DateTimeFormatter.ofPattern("yyyyMMdd-HHmm")

    data class ExportResult(val file: File, val notes: Int, val images: Int, val cards: Int)
    data class ImportResult(val added: Int, val updated: Int, val skipped: Int, val cardsAdded: Int, val cardsSkipped: Int)

    private fun now(): String = LocalDateTime.now().format(TS)
    private fun newUid(): String = UUID.randomUUID().toString().replace("-", "")

    // ------------------------------------------------------------------ 导出

    fun export(ctx: Context, helper: NotesDb): ExportResult {
        val db = helper.writableDatabase
        ensureSyncColumn(db)
        ensureUids(db)
        val images = LinkedHashMap<String, ByteArray>()
        val notes = JSONArray()
        val idToUid = HashMap<Long, String>()

        db.rawQuery("SELECT * FROM notes ORDER BY id ASC", null).use { c ->
            while (c.moveToNext()) {
                val id = c.getLong(c.getColumnIndexOrThrow("id"))
                val uid = c.str("sync_uid").ifBlank { newUid() }
                if (uid != c.str("sync_uid")) {
                    db.execSQL("UPDATE notes SET sync_uid=? WHERE id=?", arrayOf(uid, id))
                }
                idToUid[id] = uid
                val meta = parseObj(c.str("meta"))
                val metaOut = JSONObject(meta.toString())
                val extraKeys = JSONArray()
                val extraArr = meta.optJSONArray("extra_images")
                if (extraArr != null) {
                    for (i in 0 until extraArr.length()) {
                        packImage(extraArr.optString(i), images)?.let { extraKeys.put(it) }
                    }
                }
                metaOut.remove("extra_images")
                var ocrKey: String? = null
                val ocr = metaOut.optJSONObject("ocr")
                if (ocr != null) {
                    ocrKey = packImage(ocr.optString("source_image"), images)
                    ocr.remove("source_image")
                }
                val imageKey = packImage(c.str("image_path"), images)
                val o = JSONObject()
                o.put("sync_uid", uid)
                o.put("title", c.str("title"))
                o.put("body", c.str("body"))
                o.put("category", c.str("category"))
                o.put("tags", parseArr(c.str("tags")))
                o.put("image", imageKey ?: JSONObject.NULL)
                o.put("extra_images", extraKeys)
                o.put("ocr_source_image", ocrKey ?: JSONObject.NULL)
                o.put("meta", metaOut)
                o.put("pinned", c.int("pinned"))
                o.put("review_state", c.str("review_state").ifBlank { "reviewed" })
                o.put("due_at", c.str("due_at"))
                o.put("todo_done", c.int("todo_done"))
                o.put("review_at", c.str("review_at"))
                o.put("review_step", c.int("review_step"))
                o.put("review_pick", c.str("review_pick"))
                o.put("translation_text", c.str("translation_text"))
                o.put("translation_lang", c.str("translation_lang"))
                o.put("translation_source_hash", c.str("translation_source_hash"))
                o.put("translation_status", c.str("translation_status").ifBlank { "none" })
                o.put("translated_at", c.str("translated_at"))
                o.put("created_at", c.str("created_at").ifBlank { now() })
                o.put("updated_at", c.str("updated_at").ifBlank { c.str("created_at").ifBlank { now() } })
                notes.put(o)
            }
        }

        val cards = JSONArray()
        db.rawQuery("SELECT * FROM flashcards ORDER BY id ASC", null).use { c ->
            while (c.moveToNext()) {
                val noteId = c.longOrNull("note_id")
                val card = JSONObject()
                card.put("note_uid", (if (noteId != null && noteId > 0) idToUid[noteId] else null) ?: JSONObject.NULL)
                card.put("front", c.str("front"))
                card.put("back", c.str("back"))
                card.put("due_at", c.str("due_at"))
                card.put("interval_min", c.int("interval_min"))
                card.put("last_review_at", c.str("last_review_at"))
                card.put("created_at", c.str("created_at").ifBlank { now() })
                card.put("updated_at", c.str("created_at").ifBlank { now() })
                cards.put(card)
            }
        }

        val manifest = JSONObject()
        manifest.put("format", FORMAT)
        manifest.put("version", VERSION)
        manifest.put("exported_at", now())
        manifest.put("platform", "android")
        manifest.put("notes", notes)
        manifest.put("flashcards", cards)

        val dir = File(ctx.cacheDir, "exports").apply { mkdirs() }
        val file = File(dir, "快记-共享笔记-${LocalDateTime.now().format(FILE_TS)}.kuaiji")
        ZipOutputStream(file.outputStream().buffered()).use { z ->
            z.putNextEntry(ZipEntry("manifest.json"))
            z.write(manifest.toString(1).toByteArray(Charsets.UTF_8))
            z.closeEntry()
            for ((key, bytes) in images) {
                z.putNextEntry(ZipEntry("images/$key"))
                z.write(bytes)
                z.closeEntry()
            }
        }
        return ExportResult(file, notes.length(), images.size, cards.length())
    }

    // ------------------------------------------------------------------ 导入

    fun import(ctx: Context, helper: NotesDb, input: InputStream): ImportResult {
        val imageData = LinkedHashMap<String, ByteArray>()
        var manifest: JSONObject? = null
        ZipInputStream(input.buffered()).use { z ->
            while (true) {
                val e = z.nextEntry ?: break
                val name = e.name
                if (name == "manifest.json") {
                    manifest = JSONObject(z.readBytes().toString(Charsets.UTF_8))
                } else if (name.startsWith("images/") && !name.endsWith("/")) {
                    imageData[name.removePrefix("images/")] = z.readBytes()
                }
                z.closeEntry()
            }
        }
        val m = manifest ?: throw IllegalArgumentException("不是有效的快记共享包（缺 manifest.json）")
        if (m.optString("format") != FORMAT) throw IllegalArgumentException("不是快记共享包")
        if (m.optInt("version", 1) > VERSION) throw IllegalArgumentException("共享包版本太新，请升级快记")

        // 图片写入本地私有目录
        val imgDir = File(ctx.filesDir, "captures").apply { mkdirs() }
        val imageMap = HashMap<String, String>()
        for ((key, bytes) in imageData) {
            val safe = "shared_" + key.filter { it.isLetterOrDigit() || it in "._-" }.take(64)
            val target = File(imgDir, safe)
            if (!target.isFile || target.length() != bytes.size.toLong()) target.writeBytes(bytes)
            imageMap[key] = target.absolutePath
        }

        val db = helper.writableDatabase
        ensureSyncColumn(db)
        val noteCols = columns(db, "notes")
        val now = now()
        var added = 0
        var updated = 0
        var skipped = 0
        var cardsAdded = 0
        var cardsSkipped = 0
        val uidToId = HashMap<String, Long>()
        val byUid = HashMap<String, MutableMap<String, Any?>>()
        val legacyRows = ArrayList<MutableMap<String, Any?>>()

        db.rawQuery("SELECT * FROM notes ORDER BY id ASC", null).use { c ->
            while (c.moveToNext()) {
                val row = rowMap(c, "notes")
                val id = (row["id"] as Long)
                val uid = (row["sync_uid"] as? String).orEmpty()
                if (uid.isNotBlank()) byUid[uid] = row else legacyRows.add(row)
            }
        }

        db.beginTransaction()
        try {
            val incoming = m.optJSONArray("notes") ?: JSONArray()
            for (i in 0 until incoming.length()) {
                val item = incoming.optJSONObject(i) ?: continue
                val uid = item.optString("sync_uid").ifBlank { newUid() }
                val title = item.optString("title")
                val body = item.optString("body")
                val created = item.optString("created_at").ifBlank { now }
                val updatedAt = item.optString("updated_at").ifBlank { created }
                var local = byUid[uid]
                if (local == null) {
                    // 老包 / 老库：按创建时间+标题+正文认领同一条
                    local = legacyRows.firstOrNull {
                        it["created_at"] == created && (it["title"] as? String).orEmpty() == title &&
                            (it["body"] as? String).orEmpty() == body
                    }
                    if (local != null) {
                        val lid = local["id"] as Long
                        db.execSQL("UPDATE notes SET sync_uid=? WHERE id=?", arrayOf(uid, lid))
                        local["sync_uid"] = uid
                        legacyRows.remove(local)
                        byUid[uid] = local
                    }
                }
                val fields = fieldsFromItem(item, imageMap, uid, created, updatedAt)
                if (local != null) {
                    val lid = local["id"] as Long
                    uidToId[uid] = lid
                    val localUpdated = (local["updated_at"] as? String).orEmpty()
                    if (updatedAt < localUpdated) {
                        skipped++
                        continue
                    }
                    if (updatedAt == localUpdated) {
                        val same = fields.filterKeys { it in noteCols && it != "sync_uid" }.all { (k, v) ->
                            (local[k] ?: "").toString() == (v ?: "").toString()
                        }
                        if (same) {
                            skipped++
                            continue
                        }
                    }
                    val cv = ContentValues()
                    for ((k, v) in fields) if (k in noteCols) putValue(cv, k, v)
                    db.update("notes", cv, "id=?", arrayOf(lid.toString()))
                    updated++
                    continue
                }
                val cv = ContentValues()
                for ((k, v) in fields) if (k in noteCols) putValue(cv, k, v)
                val nid = db.insertOrThrow("notes", null, cv)
                uidToId[uid] = nid
                added++
            }

            // 闪卡：同一 note_id + 正反面已存在就跳过
            val existingCards = HashSet<String>()
            db.rawQuery("SELECT note_id, front, back FROM flashcards", null).use { c ->
                while (c.moveToNext()) {
                    existingCards.add("${c.getLong(0)}\u0001${c.getString(1)}\u0001${c.getString(2)}")
                }
            }
            val inCards = m.optJSONArray("flashcards") ?: JSONArray()
            for (i in 0 until inCards.length()) {
                val c = inCards.optJSONObject(i) ?: continue
                val front = c.optString("front")
                val back = c.optString("back")
                if (front.isBlank() && back.isBlank()) continue
                val noteUid = c.optString("note_uid")
                val noteId = if (noteUid.isNotBlank()) (uidToId[noteUid] ?: 0L) else 0L
                val key = "$noteId\u0001$front\u0001$back"
                if (key in existingCards) {
                    cardsSkipped++
                    continue
                }
                val cv = ContentValues()
                cv.put("note_id", noteId)
                cv.put("front", front)
                cv.put("back", back)
                cv.put("due_at", c.optString("due_at").ifBlank { now })
                cv.put("interval_min", c.optInt("interval_min", 0))
                cv.put("last_review_at", c.optString("last_review_at"))
                cv.put("created_at", c.optString("created_at").ifBlank { now })
                db.insertOrThrow("flashcards", null, cv)
                existingCards.add(key)
                cardsAdded++
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
        return ImportResult(added, updated, skipped, cardsAdded, cardsSkipped)
    }

    // ------------------------------------------------------------------ 工具

    private fun fieldsFromItem(
        item: JSONObject, imageMap: Map<String, String>, uid: String, created: String, updatedAt: String,
    ): Map<String, Any?> {
        val meta = item.optJSONObject("meta")?.let { JSONObject(it.toString()) } ?: JSONObject()
        val extra = JSONArray()
        val extraIn = item.optJSONArray("extra_images")
        if (extraIn != null) {
            for (i in 0 until extraIn.length()) {
                imageMap[extraIn.optString(i)]?.let { extra.put(it) }
            }
        }
        if (extra.length() > 0) meta.put("extra_images", extra) else meta.remove("extra_images")
        val ocrKey = item.optString("ocr_source_image")
        if (ocrKey.isNotBlank() && imageMap.containsKey(ocrKey)) {
            val ocr = meta.optJSONObject("ocr") ?: JSONObject()
            ocr.put("source_image", imageMap[ocrKey])
            meta.put("ocr", ocr)
        }
        val imageKey = item.optString("image")
        val imagePath = if (imageKey.isNotBlank()) imageMap[imageKey] else null
        val tags = item.optJSONArray("tags")?.let { a ->
            val list = JSONArray()
            for (i in 0 until a.length()) {
                val t = a.optString(i).trim()
                if (t.isNotEmpty()) list.put(t)
            }
            list
        } ?: JSONArray()
        return linkedMapOf(
            "sync_uid" to uid,
            "title" to item.optString("title"),
            "body" to item.optString("body"),
            "category" to item.optString("category"),
            "tags" to tags.toString(),
            "image_path" to imagePath,
            "meta" to meta.toString(),
            "pinned" to item.optInt("pinned", 0),
            "review_state" to item.optString("review_state").ifBlank { "reviewed" },
            "due_at" to item.optString("due_at"),
            "todo_done" to item.optInt("todo_done", 0),
            "review_at" to item.optString("review_at"),
            "review_step" to item.optInt("review_step", 0),
            "review_pick" to item.optString("review_pick"),
            "translation_text" to item.optString("translation_text"),
            "translation_lang" to item.optString("translation_lang"),
            "translation_source_hash" to item.optString("translation_source_hash"),
            "translation_status" to item.optString("translation_status").ifBlank { "none" },
            "translated_at" to item.optString("translated_at"),
            "created_at" to created,
            "updated_at" to updatedAt,
        )
    }

    private fun putValue(cv: ContentValues, key: String, value: Any?) {
        when (value) {
            null -> cv.putNull(key)
            is Int -> cv.put(key, value)
            is Long -> cv.put(key, value)
            is Boolean -> cv.put(key, if (value) 1 else 0)
            else -> cv.put(key, value.toString())
        }
    }

    private fun ensureSyncColumn(db: SQLiteDatabase) {
        if ("sync_uid" !in columns(db, "notes")) {
            try {
                db.execSQL("ALTER TABLE notes ADD COLUMN sync_uid TEXT NOT NULL DEFAULT ''")
            } catch (_: Throwable) {
            }
        }
    }

    private fun ensureUids(db: SQLiteDatabase) {
        val blank = ArrayList<Long>()
        db.rawQuery("SELECT id FROM notes WHERE sync_uid IS NULL OR sync_uid=''", null).use { c ->
            while (c.moveToNext()) blank.add(c.getLong(0))
        }
        for (id in blank) db.execSQL("UPDATE notes SET sync_uid=? WHERE id=?", arrayOf(newUid(), id))
    }

    private fun columns(db: SQLiteDatabase, table: String): Set<String> {
        val out = HashSet<String>()
        db.rawQuery("PRAGMA table_info($table)", null).use { c ->
            while (c.moveToNext()) out.add(c.getString(c.getColumnIndexOrThrow("name")))
        }
        return out
    }

    private fun rowMap(c: android.database.Cursor, table: String): MutableMap<String, Any?> {
        val m = LinkedHashMap<String, Any?>()
        for (i in 0 until c.columnCount) {
            val name = c.getColumnName(i)
            m[name] = when (c.getType(i)) {
                android.database.Cursor.FIELD_TYPE_INTEGER -> c.getLong(i)
                android.database.Cursor.FIELD_TYPE_FLOAT -> c.getDouble(i)
                android.database.Cursor.FIELD_TYPE_NULL -> null
                else -> c.getString(i)
            }
        }
        return m
    }

    private fun packImage(path: String?, out: MutableMap<String, ByteArray>): String? {
        if (path.isNullOrBlank()) return null
        val f = File(path)
        if (!f.isFile) return null
        val bytes = try { f.readBytes() } catch (_: Throwable) { return null }
        if (bytes.isEmpty()) return null
        val ext = f.extension.lowercase().let {
            if (it in setOf("png", "jpg", "jpeg", "webp", "bmp", "gif")) ".$it" else ".png"
        }
        val key = sha1(bytes).take(20) + ext
        out[key] = bytes
        return key
    }

    private fun sha1(bytes: ByteArray): String =
        MessageDigest.getInstance("SHA-1").digest(bytes).joinToString("") { "%02x".format(it) }

    private fun parseArr(raw: String): JSONArray =
        try { JSONArray(raw.ifBlank { "[]" }) } catch (_: Throwable) { JSONArray() }

    private fun parseObj(raw: String): JSONObject =
        try { JSONObject(raw.ifBlank { "{}" }) } catch (_: Throwable) { JSONObject() }

    private fun android.database.Cursor.str(col: String): String {
        val i = getColumnIndex(col)
        return if (i < 0 || isNull(i)) "" else getString(i).orEmpty()
    }

    private fun android.database.Cursor.int(col: String): Int {
        val i = getColumnIndex(col)
        return if (i < 0 || isNull(i)) 0 else try { getInt(i) } catch (_: Throwable) { 0 }
    }

    private fun android.database.Cursor.longOrNull(col: String): Long? {
        val i = getColumnIndex(col)
        return if (i < 0 || isNull(i)) null else getLong(i)
    }
}