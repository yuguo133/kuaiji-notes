package com.kuaiji.app

import android.content.ClipboardManager
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import androidx.test.core.app.ApplicationProvider
import com.kuaiji.app.data.Note
import com.kuaiji.app.ui.copyRichText
import com.kuaiji.app.util.Exporter
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.ByteArrayInputStream
import java.io.File
import java.io.FileOutputStream
import java.util.zip.ZipInputStream

/** 带 Android Context 的导出落盘测试：Markdown 有图打 zip、HTML/docx/enex 单文件写出。 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34])
class ExportFilesTest {

    private fun app(): KuaijiApp = ApplicationProvider.getApplicationContext()

    private fun makePng(name: String): String {
        val bmp = Bitmap.createBitmap(64, 40, Bitmap.Config.ARGB_8888)
        bmp.eraseColor(Color.rgb(26, 95, 232))
        val f = File(app().cacheDir, name)
        FileOutputStream(f).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
        return f.absolutePath
    }

    private fun unzip(f: File): Map<String, ByteArray> {
        val out = LinkedHashMap<String, ByteArray>()
        ZipInputStream(ByteArrayInputStream(f.readBytes())).use { z ->
            while (true) {
                val e = z.nextEntry ?: break
                out[e.name] = z.readBytes()
            }
        }
        return out
    }

    private fun note(image: String? = null) = Note(
        id = 1, title = "我的 笔记", body = "正文第一行\n正文第二行", category = "学习",
        tags = listOf("学习"), imagePath = image, createdAt = "2026-12-18 21:30:00",
        updatedAt = "2026-12-18 22:00:00",
    )

    @Test
    fun markdown_with_image_is_zip_bundle_with_assets_folder() {
        val ctx = app()
        val pngPath = makePng("md_src.png")
        val f = Exporter.exportMarkdown(ctx, note(pngPath), bilingual = false)
        assertTrue("有原图时应该打成 zip：${f.name}", f.name.endsWith(".zip"))
        val files = unzip(f)
        assertEquals(setOf("我的_笔记.md", "我的_笔记_assets/image.png"), files.keys)
        val md = String(files["我的_笔记.md"]!!, Charsets.UTF_8)
        assertTrue(md.contains("![原图](<我的_笔记_assets/image.png>)"))
        assertTrue(md.contains("# 我的 笔记"))
        assertTrue(files["我的_笔记_assets/image.png"]!!.contentEquals(File(pngPath).readBytes()))
    }

    @Test
    fun markdown_without_image_is_plain_md_file() {
        val f = Exporter.exportMarkdown(app(), note(null), bilingual = false)
        assertTrue(f.name.endsWith(".md"))
        val md = f.readText(Charsets.UTF_8)
        assertTrue(md.startsWith("---\ntitle: \"我的 笔记\"\n"))
        assertFalse(md.contains("!["))
        assertTrue(md.contains("正文第一行\n正文第二行"))
    }

    @Test
    fun html_docx_enex_single_files_embed_the_image() {
        val ctx = app()
        val pngPath = makePng("single_src.png")
        val n = note(pngPath).copy(translationText = "Translated line", translationLang = "英语")
        val png = File(pngPath).readBytes()

        val html = Exporter.exportHtml(ctx, n, bilingual = true)
        assertTrue(html.name.endsWith(".html"))
        val h = html.readText(Charsets.UTF_8)
        assertTrue("开头不对：${h.take(120)}", h.startsWith("<!doctype html>"))
        assertTrue("没有内嵌图片：${h.length} ${h.contains("data:image")}", h.contains("data:image/png;base64,"))
        assertTrue("双语 HTML 应该带译文区：${h.length}", h.contains("译文（英语）") && h.contains("Translated line"))

        val docx = Exporter.exportDocx(ctx, n, bilingual = false)
        assertTrue(docx.name.endsWith(".docx") && docx.length() > 1000)
        val z = unzip(docx)
        assertTrue(z.containsKey("word/media/image1.png"))
        assertTrue(z["word/media/image1.png"]!!.contentEquals(png))

        val enex = Exporter.exportEnex(ctx, n, bilingual = false)
        assertTrue(enex.name.endsWith(".enex"))
        val e = enex.readText(Charsets.UTF_8)
        assertTrue(e.contains("<!DOCTYPE en-export") && e.contains("<en-media type=\"image/png\" hash="))
    }

    @Test
    fun rich_text_clipboard_carries_html_and_plain_fallback() {
        val ctx = app()
        val cm = ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        copyRichText(ctx, "纯文本兜底", Exporter.buildHtml(note(null), bilingual = false, image = null))
        val item = cm.primaryClip!!.getItemAt(0)
        assertEquals("纯文本兜底", item.text.toString())
        val html = item.htmlText
        assertTrue("剪贴板里应有 HTML 富文本：$html", html != null && html.contains("我的 笔记") && html.contains("font-size:26px"))
    }
}