package com.kuaiji.app

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import com.kuaiji.app.data.NotesDb
import com.kuaiji.app.data.NoteStore
import com.kuaiji.app.util.SyncBundle
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/** 双端共享包 .kuaiji：导出、合并导入、去重、图片/闪卡、导入桌面格式。 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class SyncBundleTest {
    private lateinit var ctx: Context
    private lateinit var helper: NotesDb
    private lateinit var store: NoteStore

    @Before
    fun setUp() {
        ctx = ApplicationProvider.getApplicationContext()
        ctx.deleteDatabase(NotesDb.DB_NAME)
        File(ctx.filesDir, "captures").deleteRecursively()
        helper = NotesDb(ctx)
        store = NoteStore(helper)
    }

    @After
    fun tearDown() {
        helper.close()
        ctx.deleteDatabase(NotesDb.DB_NAME)
    }

    @Test
    fun exportImportRoundTripDedupAndImages() {
        val img = File(File(ctx.filesDir, "captures").apply { mkdirs() }, "shot.png")
        img.writeBytes(byteArrayOf(1, 2, 3, 4, 5, 6, 7, 8))
        val nid = store.add(
            "高数复盘", "复盘：今天完成了泰勒展开练习。", "学习", img.absolutePath,
            """{"ocr":{"low":false,"source_image":"${img.absolutePath.replace("\\", "\\\\")}"}}""",
            listOf("学习", "高数"),
        )
        store.addFlashcard(nid, "泰勒第一项？", "1 + x + …")

        val exp = SyncBundle.export(ctx, helper)
        assertEquals(1, exp.notes)
        assertEquals(1, exp.images)
        assertEquals(1, exp.cards)
        assertTrue(exp.file.isFile)

        // 清空后导入
        File(ctx.filesDir, "captures").deleteRecursively()
        ctx.deleteDatabase(NotesDb.DB_NAME)
        helper.close()
        helper = NotesDb(ctx)
        store = NoteStore(helper)
        val imp = SyncBundle.import(ctx, helper, exp.file.inputStream())
        assertEquals(1, imp.added)
        assertEquals(0, imp.updated)
        assertEquals(0, imp.skipped)
        assertEquals(1, imp.cardsAdded)

        val notes = store.allNotes()
        assertEquals(1, notes.size)
        val n = notes[0]
        assertEquals("高数复盘", n.title)
        assertEquals(listOf("学习", "高数"), n.tags)
        assertEquals("学习", n.category)
        assertNotNull(n.imagePath)
        assertTrue(File(n.imagePath!!).isFile)
        assertEquals("泰勒第一项？", store.listDueFlashcards().first().front)

        // 重复导入全部跳过，不会变两份
        val again = SyncBundle.import(ctx, helper, exp.file.inputStream())
        assertEquals(0, again.added)
        assertEquals(0, again.updated)
        assertEquals(1, again.skipped)
        assertEquals(1, again.cardsSkipped)
        assertEquals(1, store.allNotes().size)
    }

    @Test
    fun newerWinsAndStaleIsSkipped() {
        val exp = SyncBundle.export(ctx, helper) // 空库也可以导出
        assertEquals(0, exp.notes)

        // 先导入一条
        val zip = File(ctx.cacheDir, "desktop.kuaiji")
        writeBundle(zip, "uid-same", "桌面标题", "桌面正文", "2026-12-17 10:00:00", "2026-12-17 10:00:00")
        val r1 = SyncBundle.import(ctx, helper, zip.inputStream())
        assertEquals(1, r1.added)

        // 更新的版本覆盖
        val zip2 = File(ctx.cacheDir, "desktop2.kuaiji")
        writeBundle(zip2, "uid-same", "桌面标题（新）", "新正文", "2026-12-17 10:00:00", "2026-12-17 11:00:00")
        val r2 = SyncBundle.import(ctx, helper, zip2.inputStream())
        assertEquals(0, r2.added)
        assertEquals(1, r2.updated)
        assertEquals("桌面标题（新）", store.allNotes()[0].title)

        // 旧版本跳过
        val r3 = SyncBundle.import(ctx, helper, zip.inputStream())
        assertEquals(0, r3.added)
        assertEquals(0, r3.updated)
        assertEquals(1, r3.skipped)
    }

    private fun writeBundle(file: File, uid: String, title: String, body: String, created: String, updated: String) {
        val note = JSONObject().apply {
            put("sync_uid", uid); put("title", title); put("body", body); put("category", "学习")
            put("tags", JSONArray().put("学习")); put("image", JSONObject.NULL)
            put("extra_images", JSONArray()); put("ocr_source_image", JSONObject.NULL)
            put("meta", JSONObject()); put("pinned", 0); put("review_state", "reviewed")
            put("due_at", ""); put("todo_done", 0); put("review_at", ""); put("review_step", 0)
            put("review_pick", ""); put("translation_text", ""); put("translation_lang", "")
            put("translation_source_hash", ""); put("translation_status", "none"); put("translated_at", "")
            put("created_at", created); put("updated_at", updated)
        }
        val card = JSONObject().apply {
            put("note_uid", uid); put("front", "桌面闪卡正面"); put("back", "答案")
            put("due_at", "2026-12-17 10:00:00"); put("interval_min", 1440)
            put("last_review_at", ""); put("created_at", created); put("updated_at", updated)
        }
        val manifest = JSONObject().apply {
            put("format", "kuaiji-share"); put("version", 1); put("exported_at", updated)
            put("platform", "windows"); put("notes", JSONArray().put(note)); put("flashcards", JSONArray().put(card))
        }
        ZipOutputStream(file.outputStream()).use { z ->
            z.putNextEntry(ZipEntry("manifest.json"))
            z.write(manifest.toString().toByteArray(Charsets.UTF_8))
            z.closeEntry()
        }
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectsNonBundle() {
        val bad = File(ctx.cacheDir, "not.kuaiji").apply { writeText("hello") }
        SyncBundle.import(ctx, helper, bad.inputStream())
        assertFalse(false)
    }

    @Test
    fun importsActualDesktopExport() {
        val bytes = javaClass.classLoader!!.getResourceAsStream("desktop_sample.kuaiji")!!.readBytes()
        val r = SyncBundle.import(ctx, helper, bytes.inputStream())
        assertEquals(2, r.added)
        assertEquals(1, r.cardsAdded)
        val notes = store.allNotes()
        val n = notes.first { it.title == "桌面样例笔记" }
        assertEquals(listOf("学习", "高数"), n.tags)
        assertEquals("学习", n.category)
        assertTrue(n.body.contains("桌面端导出的样例"))
        assertNotNull(n.imagePath)
        assertTrue(File(n.imagePath!!).isFile)
        assertTrue(store.listDueFlashcards().any { it.front == "桌面闪卡：泰勒第一项？" })
        // 再次导入桌面包：不新增、不更新
        val again = SyncBundle.import(ctx, helper, bytes.inputStream())
        assertEquals(0, again.added)
        assertEquals(0, again.updated)
        assertEquals(2, again.skipped)
    }

    @Test
    fun exportSampleForDesktopCrossCheck() {
        val img = File(File(ctx.filesDir, "captures").apply { mkdirs() }, "phone.png")
        img.writeBytes(byteArrayOf(9, 8, 7, 6, 5, 4, 3, 2, 1))
        val nid = store.add("手机样例笔记", "手机端正文。\n明天再看。", "灵光一现", img.absolutePath, "{}", listOf("灵感", "随手"))
        store.addFlashcard(nid, "手机闪卡正面", "背面答案")
        val exp = SyncBundle.export(ctx, helper)
        File("/tmp/android_sample.kuaiji").writeBytes(exp.file.readBytes())
        println("ANDROID_EXPORT " + exp.file.absolutePath + " -> /tmp/android_sample.kuaiji")
    }
}
