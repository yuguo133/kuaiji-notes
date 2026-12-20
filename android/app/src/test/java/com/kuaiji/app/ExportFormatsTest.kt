package com.kuaiji.app

import com.kuaiji.app.data.Note
import com.kuaiji.app.util.Exporter
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.security.MessageDigest
import java.util.Base64
import java.util.zip.ZipInputStream
import javax.xml.parsers.DocumentBuilderFactory
import org.w3c.dom.Element

/** 新导出格式（Markdown / HTML / Word / 印象笔记）的纯 JVM 单测：生成物必须能被标准解析器读回来。 */
class ExportFormatsTest {

    private val sample = Note(
        id = 1,
        title = "测试：标题/含 \"引号\" 和 <xml> & 符号",
        body = "第一段 第一行\n第一段 第二行\n\n第二段：a<b & c>d\n\n  缩进行",
        category = "学习",
        tags = listOf("学习", "诗词", "tag with space"),
        createdAt = "2026-12-18 21:30:00",
        updatedAt = "2026-12-18 22:05:00",
        dueAt = "2026-12-20",
        todoDone = false,
        translationText = "First paragraph line one\nline two\n\nSecond paragraph: a<b & c>d",
        translationLang = "英语",
    )

    private val pngBytes = byteArrayOf(
        0x89.toByte(), 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 1, 2, 3, 4, 5, 6, 7, 8,
    )
    private val img = Exporter.ExportImage(pngBytes, "png", "image/png", 1080, 2400)

    private fun unzip(bytes: ByteArray): Map<String, ByteArray> {
        val out = LinkedHashMap<String, ByteArray>()
        ZipInputStream(ByteArrayInputStream(bytes)).use { z ->
            while (true) {
                val e = z.nextEntry ?: break
                out[e.name] = z.readBytes()
            }
        }
        return out
    }

    private fun parser() = DocumentBuilderFactory.newInstance().apply {
        setFeature("http://apache.org/xml/features/nonvalidating/load-external-dtd", false)
        setFeature("http://xml.org/sax/features/external-general-entities", false)
        setFeature("http://xml.org/sax/features/external-parameter-entities", false)
        isValidating = false
    }.newDocumentBuilder()

    private fun parseXml(bytes: ByteArray) = parser().parse(ByteArrayInputStream(bytes))
    private fun parseXml(text: String) = parseXml(text.toByteArray(Charsets.UTF_8))

    private fun md5Hex(bytes: ByteArray) =
        MessageDigest.getInstance("MD5").digest(bytes).joinToString("") { "%02x".format(it) }

    // ---------------------------------------------------------------- Markdown

    @Test
    fun markdown_front_matter_meta_and_image_link() {
        val md = Exporter.buildMarkdown(sample, bilingual = false, imageHref = "我的 笔记_assets/image.png")
        assertTrue(md.startsWith("---\ntitle: \"测试：标题/含 \\\"引号\\\" 和 <xml> & 符号\"\n"))
        assertTrue(md.contains("created: \"2026-12-18 21:30:00\""))
        assertTrue(md.contains("updated: \"2026-12-18 22:05:00\""))
        assertTrue(md.contains("category: \"学习\""))
        assertTrue(md.contains("tags:\n  - \"学习\"\n  - \"诗词\"\n  - \"tag with space\"\n"))
        assertTrue(md.contains("due: \"2026-12-20\"\ndone: false"))
        assertTrue(md.contains("source: 快记\n---\n"))
        assertTrue(md.contains("# 测试：标题/含 \"引号\" 和 <xml> & 符号"))
        assertTrue(md.contains("> 2026-12-18 21:30 · 学习 · 到期 2026-12-20 · #学习 #诗词 #tag-with-space"))
        assertTrue(md.contains("![原图](<我的%20笔记_assets/image.png>)"))
        assertTrue(md.contains("第二段：a<b & c>d\n\n  缩进行"))
        assertFalse(md.contains("译文"))
    }

    @Test
    fun markdown_bilingual_appends_translation_only_when_present() {
        val md = Exporter.buildMarkdown(sample, bilingual = true, imageHref = null)
        assertTrue(md.contains("## 译文（英语）"))
        assertTrue(md.contains("First paragraph line one"))
        assertTrue(md.contains("> 机器翻译，仅供参考"))
        assertFalse(md.contains("!["))
        val md2 = Exporter.buildMarkdown(sample.copy(translationText = ""), bilingual = true, imageHref = null)
        assertFalse(md2.contains("## 译文"))
    }

    @Test
    fun markdown_blank_title_falls_back_to_body() {
        val md = Exporter.buildMarkdown(Note(body = "  今天的灵感  \n第二行"), bilingual = false, imageHref = null)
        assertTrue(md.contains("title: \"今天的灵感\""))
        assertTrue(md.contains("# 今天的灵感"))
        assertFalse(md.contains("source: 快记\n---\n\n# 今天的灵感\n\n>"))
    }

    // ---------------------------------------------------------------- HTML

    @Test
    fun html_single_file_with_embedded_image() {
        val html = Exporter.buildHtml(sample, bilingual = true, image = img)
        assertTrue(html.startsWith("<!doctype html>"))
        assertTrue(html.trimEnd().endsWith("</html>"))
        val b64 = Base64.getEncoder().encodeToString(pngBytes)
        assertTrue(html.contains("src=\"data:image/png;base64,$b64\""))
        assertTrue(html.contains("第二段：a&lt;b &amp; c&gt;d"))
        assertTrue(html.contains("缩进行"))
        assertTrue(html.contains("译文（英语）"))
        assertTrue(html.contains("机器翻译，仅供参考"))
        assertTrue(html.contains(">#诗词</span>"))
        assertTrue(html.contains("<title>测试：标题/含 &quot;引号&quot; 和 &lt;xml&gt; &amp; 符号</title>"))

        val noImg = Exporter.buildHtml(sample.copy(title = "", body = "只有正文"), bilingual = false, image = null)
        assertTrue(noImg.contains("只有正文"))
        assertFalse(noImg.contains("data:image"))
        assertFalse(noImg.contains("译文"))
    }

    // ---------------------------------------------------------------- Word (.docx)

    @Test
    fun docx_zip_entries_and_xml_are_valid() {
        val files = unzip(Exporter.buildDocx(sample, bilingual = true, image = img))
        for (name in listOf(
            "[Content_Types].xml", "_rels/.rels", "word/document.xml",
            "word/_rels/document.xml.rels", "word/media/image1.png",
            "docProps/core.xml", "docProps/app.xml",
        )) {
            assertTrue("docx 缺少 $name", files.containsKey(name))
        }
        assertTrue(files["word/media/image1.png"]!!.contentEquals(pngBytes))
        for ((name, data) in files) {
            if (name.endsWith(".xml") || name.endsWith(".rels")) parseXml(data)
        }
        val doc = String(files["word/document.xml"]!!, Charsets.UTF_8)
        assertTrue(doc.contains("<w:drawing>"))
        assertTrue(doc.contains("r:embed=\"rIdImg\""))
        assertTrue(doc.contains("<wp:extent cx=\""))
        assertTrue(doc.contains("测试：标题/含 &quot;引号&quot; 和 &lt;xml&gt; &amp; 符号"))
        assertTrue(doc.contains("第二段：a&lt;b &amp; c&gt;d"))
        assertTrue(doc.contains("译文（英语）"))
        assertTrue(doc.contains("First paragraph line one"))
        val rels = String(files["word/_rels/document.xml.rels"]!!, Charsets.UTF_8)
        assertTrue(rels.contains("Target=\"media/image1.png\""))
        val core = String(files["docProps/core.xml"]!!, Charsets.UTF_8)
        assertTrue(core.contains("<dc:title>测试：标题/含 &quot;引号&quot; 和 &lt;xml&gt; &amp; 符号</dc:title>"))
        assertTrue(core.contains("T") && core.contains("Z</dcterms:created>"))
    }

    @Test
    fun docx_without_image_has_no_media_entry() {
        val files = unzip(Exporter.buildDocx(sample, bilingual = false, image = null))
        assertFalse(files.keys.any { it.startsWith("word/media/") })
        val rels = String(files["word/_rels/document.xml.rels"]!!, Charsets.UTF_8)
        assertFalse(rels.contains("rIdImg"))
        val doc = String(files["word/document.xml"]!!, Charsets.UTF_8)
        assertFalse(doc.contains("<w:drawing>"))
        assertTrue(doc.contains("第一段 第一行"))
    }

    @Test
    fun docx_supports_jpg_image() {
        val jpg = Exporter.ExportImage(byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 0xFF.toByte(), 1, 2), "jpg", "image/jpeg", 400, 300)
        val files = unzip(Exporter.buildDocx(sample, bilingual = false, image = jpg))
        assertTrue(files.containsKey("word/media/image1.jpg"))
        val rels = String(files["word/_rels/document.xml.rels"]!!, Charsets.UTF_8)
        assertTrue(rels.contains("Target=\"media/image1.jpg\""))
        val ct = String(files["[Content_Types].xml"]!!, Charsets.UTF_8)
        assertTrue(ct.contains("Extension=\"jpg\" ContentType=\"image/jpeg\""))
    }

    // ---------------------------------------------------------------- 印象笔记 (.enex)

    @Test
    fun enex_parses_and_image_hash_and_resource_match() {
        val xml = Exporter.buildEnex(sample, bilingual = true, image = img)
        assertTrue(xml.startsWith("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<!DOCTYPE en-export"))
        val doc = parseXml(xml)
        assertEquals("en-export", doc.documentElement.tagName)
        val note = doc.getElementsByTagName("note").item(0) as Element
        assertEquals(sample.title, note.getElementsByTagName("title").item(0).textContent)
        val tags = note.getElementsByTagName("tag")
        assertEquals(3, tags.length)
        assertEquals("诗词", tags.item(1).textContent)

        val created = note.getElementsByTagName("created").item(0).textContent
        assertEquals(16, created.length)
        assertTrue(created.endsWith("Z"))
        assertTrue(Regex("\\d{8}T\\d{6}Z").matches(created))

        val hash = md5Hex(pngBytes)
        val content = note.getElementsByTagName("content").item(0).textContent
        assertTrue(content.contains("<en-note>"))
        assertTrue(content.contains("<en-media type=\"image/png\" hash=\"$hash\"/>"))
        assertTrue(content.contains("第二段：a&lt;b &amp; c&gt;d"))
        assertTrue(content.contains("译文（英语）"))
        assertTrue(content.contains("First paragraph line one"))
        // 内层 ENML 也是合法 XML
        parseXml(content.substring(content.indexOf("<en-note>")))

        val res = note.getElementsByTagName("resource").item(0) as Element
        val b64 = res.getElementsByTagName("data").item(0).textContent
        assertTrue(Base64.getDecoder().decode(b64.replace(Regex("\\s"), "")).contentEquals(pngBytes))
        assertEquals("image/png", res.getElementsByTagName("mime").item(0).textContent)
        assertEquals("image.png", res.getElementsByTagName("file-name").item(0).textContent)
    }

    @Test
    fun enex_without_image_has_no_resource() {
        val doc = parseXml(Exporter.buildEnex(sample, bilingual = false, image = null))
        val note = doc.getElementsByTagName("note").item(0) as Element
        assertEquals(0, note.getElementsByTagName("resource").length)
        val content = note.getElementsByTagName("content").item(0).textContent
        assertFalse(content.contains("en-media"))
        assertTrue(content.contains("第一段 第一行"))
    }

    @Test
    fun enex_body_with_special_markup_stays_valid_xml() {
        val n = sample.copy(body = "危险结尾 ]]> 还有 & < > \"引号\"", tags = emptyList(), translationText = "")
        val xml = Exporter.buildEnex(n, bilingual = false, image = null)
        val doc = parseXml(xml)
        val content = (doc.getElementsByTagName("note").item(0) as Element)
            .getElementsByTagName("content").item(0).textContent
        assertTrue(content.contains("危险结尾 ]]&gt; 还有 &amp; &lt; &gt; &quot;引号&quot;"))
        assertFalse(xml.contains("<resource>"))
    }

    // ---------------------------------------------------------------- 工具

    @Test
    fun xml_escape_handles_quotes_and_control_chars() {
        assertEquals("a&amp;b&lt;c&gt;&quot;d&apos;e", Exporter.xmlEscape("a&b<c>\"d'e"))
        assertEquals("ab", Exporter.xmlEscape("a\u0001b"))
        assertEquals("a\nb", Exporter.xmlEscape("a\nb"))
    }
}