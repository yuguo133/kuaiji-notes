package com.kuaiji.app.util

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.pdf.PdfDocument
import androidx.core.content.FileProvider
import com.kuaiji.app.data.Note
import java.io.ByteArrayOutputStream
import java.io.File
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Base64
import java.util.Date
import java.util.Locale
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

/**
 * 桌面 exporter.py 的手机版：导出纯文本 / PDF / 原文+译文（PDF、TXT），
 * 以及导到别的软件用的 Markdown(.md/.zip) / 网页 HTML / Word(.docx) / 印象笔记(.enex)，
 * 再调系统分享面板发给目标 App 或存到文件。
 */
object Exporter {
    private const val PAGE_W = 595
    private const val PAGE_H = 842
    private const val MARGIN = 42

    private const val W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    private const val R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    private const val WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
    private const val A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
    private const val PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"

    private val ISO_FMT: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")
    private val W3C_FMT: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss'Z'")
    private val ENEX_FMT: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyyMMdd'T'HHmmss'Z'")

    /** 导出的原图：统一成 png / jpg，HTML / docx / enex 内嵌用，也让别家软件都认得。 */
    data class ExportImage(
        val bytes: ByteArray,
        val ext: String,
        val mime: String,
        val width: Int,
        val height: Int,
    )

    // ============================================================ TXT / PDF（原有）

    fun exportTxt(context: Context, note: Note, bilingual: Boolean): File {
        val dir = File(context.cacheDir, "exports").apply { mkdirs() }
        val f = File(dir, safeName(note.title) + "_" + stamp() + ".txt")
        f.writeText(buildTxt(note, bilingual), Charsets.UTF_8)
        return f
    }

    fun buildTxt(note: Note, bilingual: Boolean): String {
        val sb = StringBuilder()
        sb.append(note.title.ifBlank { "无标题" }).append("\n")
        sb.append("日期：").append(note.createdAt.ifBlank { note.updatedAt }).append("\n")
        if (note.category.isNotBlank()) sb.append("分类：").append(note.category).append("\n")
        if (note.tags.isNotEmpty()) sb.append("标签：").append(note.tags.joinToString("、")).append("\n")
        if (note.dueAt.isNotBlank()) sb.append("到期：").append(note.dueAt).append(if (note.todoDone) "（已完成）" else "").append("\n")
        sb.append("\n").append(note.body).append("\n")
        if (bilingual && note.translationText.isNotBlank()) {
            sb.append("\n---------- 译文（").append(note.translationLang).append("）----------\n\n")
            sb.append(note.translationText).append("\n")
        }
        return sb.toString()
    }

    fun exportPdf(context: Context, note: Note, bilingual: Boolean): File {
        val dir = File(context.cacheDir, "exports").apply { mkdirs() }
        val f = File(dir, safeName(note.title) + "_" + stamp() + ".pdf")
        val doc = PdfDocument()
        val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.BLACK; textSize = 11f }
        val titlePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.BLACK; textSize = 18f; isFakeBoldText = true
        }
        val hintPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.DKGRAY; textSize = 9f }

        var page: PdfDocument.Page? = null
        var pageNo = 0
        var y = 0f
        fun newPage() {
            page?.let { doc.finishPage(it) }
            pageNo += 1
            page = doc.startPage(PdfDocument.PageInfo.Builder(PAGE_W, PAGE_H, pageNo).create())
            y = MARGIN.toFloat()
        }
        fun ensure(need: Float) {
            if (page == null || y + need > PAGE_H - MARGIN) newPage()
        }
        fun drawLine(text: String, p: Paint = paint, indent: Float = 0f) {
            val maxW = PAGE_W - MARGIN * 2 - indent
            val lines = wrap(text, p, maxW)
            for (line in lines) {
                ensure(p.textSize + 4)
                page!!.canvas.drawText(line, MARGIN + indent, y + p.textSize, p)
                y += p.textSize * 1.55f
            }
        }

        newPage()
        drawLine(note.title.ifBlank { "无标题" }, titlePaint)
        y += 4f
        val meta = buildString {
            append(note.createdAt.ifBlank { note.updatedAt })
            if (note.category.isNotBlank()) append(" · ").append(note.category)
            if (note.tags.isNotEmpty()) append(" · ").append(note.tags.joinToString(" "))
        }
        drawLine(meta, hintPaint)
        y += 6f
        val imgPath = note.imagePath
        if (!imgPath.isNullOrBlank()) {
            val bmp = try { BitmapFactory.decodeFile(imgPath) } catch (_: Throwable) { null }
            if (bmp != null) {
                val maxW = (PAGE_W - MARGIN * 2).toFloat()
                val maxH = 240f
                val scale = minOf(maxW / bmp.width.toFloat(), maxH / bmp.height.toFloat())
                val w = bmp.width * scale
                val h = bmp.height * scale
                ensure(h + 10f)
                val dst = Rect(MARGIN, y.toInt(), (MARGIN + w).toInt(), (y + h).toInt())
                page!!.canvas.drawBitmap(bmp, null, dst, null)
                y += h + 10f
                bmp.recycle()
            }
        }
        for (line in note.body.split("\n")) drawLine(line)
        if (bilingual && note.translationText.isNotBlank()) {
            y += 8f
            drawLine("—— 译文（${note.translationLang}）——", hintPaint)
            for (line in note.translationText.split("\n")) drawLine(line)
        }
        page?.let { doc.finishPage(it) }
        f.outputStream().use { doc.writeTo(it) }
        doc.close()
        return f
    }

    /** 用系统分享面板把文件发出去（微信/邮件/文件管理器等）。 */
    fun share(context: Context, file: File, mime: String, title: String) {
        val uri = FileProvider.getUriForFile(context, context.packageName + ".fileprovider", file)
        val i = Intent(Intent.ACTION_SEND).apply {
            type = mime
            putExtra(Intent.EXTRA_STREAM, uri)
            putExtra(Intent.EXTRA_SUBJECT, title)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(Intent.createChooser(i, "分享导出文件").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    // ============================================================ 小工具

    private fun heading(note: Note): String =
        note.title.trim().ifBlank { TextUtil.titleFromBody(note.body).ifBlank { "无标题" } }

    private fun stampText(iso: String): String {
        val s = iso.trim()
        return if (s.length >= 16) s.substring(0, 16).replace("T", " ") else s
    }

    private fun yamlStr(s: String): String {
        val t = s.trim().replace(Regex("\\s+"), " ")
        return "\"" + t.replace("\\", "\\\\").replace("\"", "\\\"") + "\""
    }

    private fun mdTarget(rel: String): String =
        "<" + rel.replace("\\", "/").replace(" ", "%20").replace("(", "%28").replace(")", "%29") + ">"

    /** XML / ENML 文本转义，并去掉 XML 1.0 不允许的控制字符。 */
    internal fun xmlEscape(s: String): String {
        val sb = StringBuilder(s.length + 16)
        for (ch in s) {
            when (ch) {
                '&' -> sb.append("&amp;")
                '<' -> sb.append("&lt;")
                '>' -> sb.append("&gt;")
                '"' -> sb.append("&quot;")
                '\'' -> sb.append("&apos;")
                else -> if (ch.code >= 0x20 || ch == '\n' || ch == '\r' || ch == '\t') sb.append(ch)
            }
        }
        return sb.toString()
    }

    private fun htmlEscape(s: String): String =
        s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\"", "&quot;")

    private fun parseLocal(iso: String): LocalDateTime? {
        val s = iso.trim()
        if (s.length < 19) return null
        return try {
            LocalDateTime.parse(s.substring(0, 19), ISO_FMT)
        } catch (_: Throwable) {
            null
        }
    }

    private fun asUtc(dt: LocalDateTime) =
        dt.atZone(ZoneId.systemDefault()).toInstant().atOffset(ZoneOffset.UTC)

    private fun w3c(iso: String): String = asUtc(parseLocal(iso) ?: LocalDateTime.now()).format(W3C_FMT)

    private fun enexTime(iso: String? = null): String {
        val dt = (if (iso != null) parseLocal(iso) else null) ?: LocalDateTime.now()
        return asUtc(dt).format(ENEX_FMT)
    }

    // ============================================================ 原图读取（统一转 png / jpg）

    private fun detectImage(bytes: ByteArray): String? {
        fun at(i: Int) = if (i < bytes.size) bytes[i].toInt() and 0xFF else -1
        if (at(0) == 0x89 && at(1) == 0x50 && at(2) == 0x4E && at(3) == 0x47) return "png"
        if (at(0) == 0xFF && at(1) == 0xD8 && at(2) == 0xFF) return "jpg"
        if (at(0) == 0x47 && at(1) == 0x49 && at(2) == 0x46) return "gif"
        if (at(0) == 0x52 && at(1) == 0x49 && at(2) == 0x46 && at(3) == 0x46 &&
            at(8) == 0x57 && at(9) == 0x45 && at(10) == 0x42 && at(11) == 0x50) return "webp"
        if (at(0) == 0x42 && at(1) == 0x4D) return "bmp"
        return null
    }

    private fun loadImage(note: Note): ExportImage? {
        val path = note.imagePath?.takeIf { it.isNotBlank() } ?: return null
        val f = File(path)
        if (!f.isFile) return null
        var bytes = runCatching { f.readBytes() }.getOrNull() ?: return null
        if (bytes.isEmpty()) return null
        var ext = detectImage(bytes)
        if (ext != "png" && ext != "jpg") {
            // 认不出的格式（HEIC / GIF / WebP / 源文件后缀与内容不符）就地转 PNG
            val bmp = runCatching { BitmapFactory.decodeByteArray(bytes, 0, bytes.size) }.getOrNull() ?: return null
            val bos = ByteArrayOutputStream()
            bmp.compress(Bitmap.CompressFormat.PNG, 100, bos)
            bmp.recycle()
            bytes = bos.toByteArray()
            ext = "png"
        }
        val opts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, opts)
        val w = if (opts.outWidth > 0) opts.outWidth else 1
        val h = if (opts.outHeight > 0) opts.outHeight else 1
        val mime = if (ext == "png") "image/png" else "image/jpeg"
        return ExportImage(bytes, ext.orEmpty(), mime, w, h)
    }

    // ============================================================ Markdown（Obsidian / Notion / Typora / Logseq / 思源）

    fun buildMarkdown(note: Note, bilingual: Boolean, imageHref: String? = null): String {
        val head = heading(note)
        val sb = StringBuilder()
        sb.append("---\n")
        sb.append("title: ").append(yamlStr(head)).append('\n')
        val created = note.createdAt.trim()
        val updated = note.updatedAt.trim()
        if (created.isNotEmpty()) sb.append("created: ").append(yamlStr(created.take(19))).append('\n')
        if (updated.isNotEmpty() && updated.take(19) != created.take(19)) {
            sb.append("updated: ").append(yamlStr(updated.take(19))).append('\n')
        }
        if (note.category.isNotBlank()) sb.append("category: ").append(yamlStr(note.category)).append('\n')
        val tags = note.tags.map { it.trim() }.filter { it.isNotEmpty() }
        if (tags.isNotEmpty()) {
            sb.append("tags:\n")
            for (t in tags) sb.append("  - ").append(yamlStr(t)).append('\n')
        }
        if (note.dueAt.isNotBlank()) {
            sb.append("due: ").append(yamlStr(note.dueAt)).append('\n')
            sb.append("done: ").append(if (note.todoDone) "true" else "false").append('\n')
        }
        sb.append("source: 快记\n---\n\n")
        sb.append("# ").append(head).append("\n\n")

        val meta = ArrayList<String>()
        stampText(created.ifBlank { updated }).takeIf { it.isNotBlank() }?.let { meta.add(it) }
        if (note.category.isNotBlank()) meta.add(note.category)
        if (note.dueAt.isNotBlank()) meta.add("到期 " + note.dueAt + (if (note.todoDone) "（已完成）" else ""))
        val tagText = tags.joinToString(" ") { "#" + it.replace(" ", "-") }
        if (tagText.isNotBlank()) meta.add(tagText)
        if (meta.isNotEmpty()) sb.append("> ").append(meta.joinToString(" · ")).append("\n\n")

        if (!imageHref.isNullOrBlank()) sb.append("![原图](").append(mdTarget(imageHref)).append(")\n\n")
        sb.append(note.body.trim('\n'))
        val trans = note.translationText.trim()
        if (bilingual && trans.isNotEmpty()) {
            sb.append("\n\n---\n\n## 译文")
            if (note.translationLang.isNotBlank()) sb.append("（").append(note.translationLang).append("）")
            sb.append("\n\n").append(trans).append("\n\n> 机器翻译，仅供参考")
        }
        return sb.toString().trimEnd() + "\n"
    }

    /**
     * 导出 Markdown：没有原图就是一个 .md；有原图则打成一个 zip：
     *   <笔记>.md  +  <笔记>_assets/image.<ext>
     * 解压进 Obsidian 库 / 交给 Notion 导入，图片链接都是现成的相对路径。
     */
    fun exportMarkdown(context: Context, note: Note, bilingual: Boolean): File {
        val dir = File(context.cacheDir, "exports").apply { mkdirs() }
        val name = safeName(heading(note))
        val img = loadImage(note) ?: run {
            val f = File(dir, name + "_" + stamp() + ".md")
            f.writeText(buildMarkdown(note, bilingual, null), Charsets.UTF_8)
            return f
        }
        val folder = name + "_assets"
        val asset = "$folder/image.${img.ext}"
        val md = buildMarkdown(note, bilingual, asset)
        val f = File(dir, name + "_" + stamp() + ".zip")
        ZipOutputStream(f.outputStream()).use { z ->
            z.putNextEntry(ZipEntry(name + ".md"))
            z.write(md.toByteArray(Charsets.UTF_8))
            z.closeEntry()
            z.putNextEntry(ZipEntry(asset))
            z.write(img.bytes)
            z.closeEntry()
        }
        return f
    }

    // ============================================================ 网页 HTML（单文件，图片内嵌）

    private const val HTML_CSS = """
html,body{margin:0;padding:0;background:#F4F7FB;}
body{padding:32px 16px;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif;}
.note{max-width:760px;margin:0 auto;background:#FFFFFF;border:1px solid #E3EAF3;border-radius:16px;padding:36px 40px 40px;box-shadow:0 6px 24px rgba(26,95,232,.06);}
@media (max-width:640px){body{padding:0;}.note{border:0;border-radius:0;padding:24px 18px;}}
@media print{body{padding:0;background:#fff;}.note{border:0;box-shadow:none;max-width:none;padding:0;}}
"""

    private fun textBlocksHtml(text: String): String {
        val blocks = text.trim('\n').split(Regex("\\n\\s*\\n")).filter { it.isNotBlank() }
        return blocks.joinToString("\n") { b ->
            val lines = b.trimEnd('\n').split("\n").joinToString("<br>\n") { htmlEscape(it) }
            "<p style=\"margin:0 0 12px;\">$lines</p>"
        }
    }

    private fun htmlInner(note: Note, bilingual: Boolean, imageDataUri: String?): String {
        val parts = ArrayList<String>()
        parts.add("<h1 style=\"margin:0 0 10px;font-size:26px;line-height:1.35;color:#0D1726;font-weight:700;\">${htmlEscape(heading(note))}</h1>")
        val metaBits = ArrayList<String>()
        stampText(note.createdAt.ifBlank { note.updatedAt }).takeIf { it.isNotBlank() }?.let { metaBits.add(htmlEscape(it)) }
        if (note.category.isNotBlank()) metaBits.add(htmlEscape(note.category))
        if (note.dueAt.isNotBlank()) metaBits.add(htmlEscape("到期 ${note.dueAt}" + if (note.todoDone) "（已完成）" else ""))
        val chips = note.tags.filter { it.isNotBlank() }.joinToString("") {
            "<span style=\"display:inline-block;padding:1px 9px;border-radius:999px;background:#E8F0FF;color:#1A5FE8;font-size:12px;\">#${htmlEscape(it)}</span> "
        }
        var metaHtml = metaBits.joinToString(" · ")
        if (chips.isNotEmpty()) metaHtml = (if (metaHtml.isEmpty()) "" else "$metaHtml ") + chips
        parts.add("<p style=\"margin:0 0 18px;font-size:13px;color:#5A6B7F;line-height:1.6;\">$metaHtml</p>")
        if (imageDataUri != null) {
            parts.add("<img src=\"$imageDataUri\" alt=\"原图\" style=\"display:block;max-width:100%;height:auto;margin:0 0 20px;border-radius:12px;border:1px solid #E3EAF3;\">")
        }
        val bodyHtml = textBlocksHtml(note.body)
        if (bodyHtml.isNotEmpty()) {
            parts.add("<div style=\"font-size:16px;line-height:1.8;color:#2B3A4D;word-break:break-word;\">$bodyHtml</div>")
        }
        val trans = note.translationText.trim()
        if (bilingual && trans.isNotEmpty()) {
            val tHead = "译文" + (if (note.translationLang.isNotBlank()) "（${note.translationLang}）" else "")
            parts.add("<hr style=\"border:0;border-top:1px solid #E3EAF3;margin:26px 0 18px;\">")
            parts.add("<h2 style=\"margin:0 0 12px;font-size:18px;color:#0D1726;font-weight:700;\">${htmlEscape(tHead)}</h2>")
            parts.add("<div style=\"font-size:15px;line-height:1.8;color:#3A4658;\">${textBlocksHtml(trans)}</div>")
            parts.add("<p style=\"margin:14px 0 0;font-size:12px;color:#8194A8;\">机器翻译，仅供参考</p>")
        }
        return parts.joinToString("\n")
    }

    fun buildHtml(note: Note, bilingual: Boolean, image: ExportImage? = null): String {
        val uri = image?.let { "data:${it.mime};base64," + Base64.getEncoder().encodeToString(it.bytes) }
        val title = htmlEscape(heading(note))
        return "<!doctype html>\n<html lang=\"zh-CN\">\n<head>\n<meta charset=\"utf-8\">\n" +
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n" +
            "<title>$title</title>\n<style>$HTML_CSS</style>\n</head>\n<body>\n<article class=\"note\">\n" +
            htmlInner(note, bilingual, uri) + "\n</article>\n</body>\n</html>\n"
    }

    fun exportHtml(context: Context, note: Note, bilingual: Boolean): File {
        val dir = File(context.cacheDir, "exports").apply { mkdirs() }
        val f = File(dir, safeName(heading(note)) + "_" + stamp() + ".html")
        f.writeText(buildHtml(note, bilingual, loadImage(note)), Charsets.UTF_8)
        return f
    }

    // ============================================================ Word (.docx)

    private fun wRun(text: String, size: Int = 22, bold: Boolean = false, color: String = ""): String {
        val rpr = StringBuilder()
        rpr.append("<w:rFonts w:ascii=\"Microsoft YaHei\" w:hAnsi=\"Microsoft YaHei\" w:eastAsia=\"Microsoft YaHei\" w:cs=\"Microsoft YaHei\"/>")
        if (bold) rpr.append("<w:b/><w:bCs/>")
        if (color.isNotEmpty()) rpr.append("<w:color w:val=\"$color\"/>")
        rpr.append("<w:sz w:val=\"$size\"/><w:szCs w:val=\"$size\"/>")
        return "<w:r><w:rPr>$rpr</w:rPr><w:t xml:space=\"preserve\">${xmlEscape(text)}</w:t></w:r>"
    }

    private fun wP(inner: String = "", after: Int = 100, line: Int = 340): String =
        "<w:p><w:pPr><w:spacing w:after=\"$after\" w:line=\"$line\" w:lineRule=\"auto\"/></w:pPr>$inner</w:p>"

    private fun wImageParagraph(width: Int, height: Int, ext: String): String {
        // 96 DPI 估算显示尺寸；等比缩到不超过 6.0 × 4.2 英寸（A4 正文栏装得下）
        val wIn = maxOf(width, 1) / 96.0
        val hIn = maxOf(height, 1) / 96.0
        val scale = minOf(1.0, 6.0 / wIn, 4.2 / hIn)
        val cx = (wIn * scale * 914400).toInt()
        val cy = (hIn * scale * 914400).toInt()
        val rid = "rIdImg"
        return "<w:p><w:pPr><w:spacing w:after=\"160\"/></w:pPr><w:r><w:drawing>" +
            "<wp:inline distT=\"0\" distB=\"0\" distL=\"0\" distR=\"0\">" +
            "<wp:extent cx=\"$cx\" cy=\"$cy\"/><wp:effectExtent l=\"0\" t=\"0\" r=\"0\" b=\"0\"/>" +
            "<wp:docPr id=\"1\" name=\"Original image\"/>" +
            "<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect=\"1\"/></wp:cNvGraphicFramePr>" +
            "<a:graphic><a:graphicData uri=\"$PIC_NS\">" +
            "<pic:pic><pic:nvPicPr><pic:cNvPr id=\"1\" name=\"image1.$ext\"/><pic:cNvPicPr/></pic:nvPicPr>" +
            "<pic:blipFill><a:blip r:embed=\"$rid\"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>" +
            "<pic:spPr><a:xfrm><a:off x=\"0\" y=\"0\"/><a:ext cx=\"$cx\" cy=\"$cy\"/></a:xfrm>" +
            "<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>" +
            "</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>"
    }

    /** 生成最小可用的 .docx（Word / WPS 直接打开，也能导入 Notion、飞书文档）。 */
    fun buildDocx(note: Note, bilingual: Boolean, image: ExportImage? = null): ByteArray {
        val head = heading(note)
        val parts = ArrayList<String>()
        parts.add(wP(wRun(head, 40, bold = true, color = "0D1726"), after = 80, line = 300))

        val metaBits = ArrayList<String>()
        stampText(note.createdAt.ifBlank { note.updatedAt }).takeIf { it.isNotBlank() }?.let { metaBits.add(it) }
        if (note.category.isNotBlank()) metaBits.add(note.category)
        val tags = note.tags.filter { it.isNotBlank() }
        if (tags.isNotEmpty()) metaBits.add(tags.joinToString(" ") { "#$it" })
        if (note.dueAt.isNotBlank()) metaBits.add("到期 " + note.dueAt + (if (note.todoDone) "（已完成）" else ""))
        if (metaBits.isNotEmpty()) parts.add(wP(wRun(metaBits.joinToString(" · "), 18, color = "5A6B7F"), after = 180))

        if (image != null) parts.add(wImageParagraph(image.width, image.height, image.ext))

        for (line in note.body.trim('\n').split("\n")) {
            parts.add(wP(if (line.isNotEmpty()) wRun(line, 22, color = "2B3A4D") else ""))
        }
        val trans = note.translationText.trim()
        if (bilingual && trans.isNotEmpty()) {
            parts.add(wP("", after = 40))
            val tHead = "—— 译文" + (if (note.translationLang.isNotBlank()) "（${note.translationLang}）" else "") + " ——"
            parts.add(wP(wRun(tHead, 20, bold = true, color = "8194A8"), after = 120))
            for (line in trans.split("\n")) {
                parts.add(wP(if (line.isNotEmpty()) wRun(line, 21, color = "3A4658") else ""))
            }
            parts.add(wP(wRun("机器翻译，仅供参考", 17, color = "8194A8"), after = 0))
        }

        val document = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>" +
            "<w:document xmlns:w=\"$W_NS\" xmlns:r=\"$R_NS\" xmlns:wp=\"$WP_NS\" xmlns:a=\"$A_NS\" xmlns:pic=\"$PIC_NS\">" +
            "<w:body>" + parts.joinToString("") +
            "<w:sectPr><w:pgSz w:w=\"11906\" w:h=\"16838\"/>" +
            "<w:pgMar w:top=\"1440\" w:right=\"1440\" w:bottom=\"1440\" w:left=\"1440\" w:header=\"720\" w:footer=\"720\" w:gutter=\"0\"/>" +
            "</w:sectPr></w:body></w:document>"

        val ct = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>" +
            "<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\">" +
            "<Default Extension=\"rels\" ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/>" +
            "<Default Extension=\"xml\" ContentType=\"application/xml\"/>" +
            "<Default Extension=\"png\" ContentType=\"image/png\"/>" +
            "<Default Extension=\"jpg\" ContentType=\"image/jpeg\"/>" +
            "<Override PartName=\"/word/document.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml\"/>" +
            "<Override PartName=\"/docProps/core.xml\" ContentType=\"application/vnd.openxmlformats-package.core-properties+xml\"/>" +
            "<Override PartName=\"/docProps/app.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.extended-properties+xml\"/>" +
            "</Types>"
        val rootRels = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>" +
            "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">" +
            "<Relationship Id=\"rId1\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument\" Target=\"word/document.xml\"/>" +
            "<Relationship Id=\"rId2\" Type=\"http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties\" Target=\"docProps/core.xml\"/>" +
            "<Relationship Id=\"rId3\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties\" Target=\"docProps/app.xml\"/>" +
            "</Relationships>"
        val docRels = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>" +
            "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">" +
            (if (image != null) "<Relationship Id=\"rIdImg\" Type=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships/image\" Target=\"media/image1.${image.ext}\"/>" else "") +
            "</Relationships>"
        val core = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>" +
            "<cp:coreProperties xmlns:cp=\"http://schemas.openxmlformats.org/package/2006/metadata/core-properties\" " +
            "xmlns:dc=\"http://purl.org/dc/elements/1.1/\" xmlns:dcterms=\"http://purl.org/dc/terms/\" " +
            "xmlns:dcmitype=\"http://purl.org/dc/dcmitype/\" xmlns:xsi=\"http://www.w3.org/2001/XMLSchema-instance\">" +
            "<dc:title>${xmlEscape(head)}</dc:title><dc:creator>快记</dc:creator><cp:lastModifiedBy>快记</cp:lastModifiedBy>" +
            "<dcterms:created xsi:type=\"dcterms:W3CDTF\">${w3c(note.createdAt)}</dcterms:created>" +
            "<dcterms:modified xsi:type=\"dcterms:W3CDTF\">${w3c(note.updatedAt.ifBlank { note.createdAt })}</dcterms:modified>" +
            "</cp:coreProperties>"
        val app = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>" +
            "<Properties xmlns=\"http://schemas.openxmlformats.org/officeDocument/2006/extended-properties\">" +
            "<Application>快记</Application></Properties>"

        val buf = ByteArrayOutputStream()
        ZipOutputStream(buf).use { z ->
            fun put(name: String, text: String) {
                z.putNextEntry(ZipEntry(name))
                z.write(text.toByteArray(Charsets.UTF_8))
                z.closeEntry()
            }
            put("[Content_Types].xml", ct)
            put("_rels/.rels", rootRels)
            put("word/document.xml", document)
            put("word/_rels/document.xml.rels", docRels)
            put("docProps/core.xml", core)
            put("docProps/app.xml", app)
            if (image != null) {
                z.putNextEntry(ZipEntry("word/media/image1.${image.ext}"))
                z.write(image.bytes)
                z.closeEntry()
            }
        }
        return buf.toByteArray()
    }

    fun exportDocx(context: Context, note: Note, bilingual: Boolean): File {
        val dir = File(context.cacheDir, "exports").apply { mkdirs() }
        val f = File(dir, safeName(heading(note)) + "_" + stamp() + ".docx")
        f.writeBytes(buildDocx(note, bilingual, loadImage(note)))
        return f
    }

    // ============================================================ 印象笔记 / Evernote (.enex)

    private fun md5Hex(bytes: ByteArray): String =
        MessageDigest.getInstance("MD5").digest(bytes).joinToString("") { "%02x".format(it) }

    /** 印象笔记 / Evernote 的 .enex（单条）；原图作为 resource 内嵌，MD5 对应 en-media。 */
    fun buildEnex(note: Note, bilingual: Boolean, image: ExportImage? = null): String {
        val head = heading(note)
        val created = enexTime(note.createdAt.ifBlank { note.updatedAt })
        val updated = enexTime(note.updatedAt.ifBlank { note.createdAt })
        val imgHash = image?.let { md5Hex(it.bytes) } ?: ""

        val inner = StringBuilder()
        val metaBits = ArrayList<String>()
        stampText(note.createdAt.ifBlank { note.updatedAt }).takeIf { it.isNotBlank() }?.let { metaBits.add(it) }
        if (note.category.isNotBlank()) metaBits.add(note.category)
        val tags = note.tags.filter { it.isNotBlank() }
        if (tags.isNotEmpty()) metaBits.add(tags.joinToString(" ") { "#$it" })
        if (note.dueAt.isNotBlank()) metaBits.add("到期 " + note.dueAt + (if (note.todoDone) "（已完成）" else ""))
        if (metaBits.isNotEmpty()) {
            inner.append("<div style=\"font-size:13px;color:#5A6B7F;\">${xmlEscape(metaBits.joinToString(" · "))}</div>")
        }
        if (image != null) {
            inner.append("<div><en-media type=\"${image.mime}\" hash=\"$imgHash\"/></div>")
        }
        val body = note.body.trim('\n')
        if (body.isNotEmpty()) {
            inner.append("<div style=\"font-size:16px;line-height:1.7;color:#2B3A4D;\">")
            inner.append(body.split("\n").joinToString("<br/>") { xmlEscape(it) })
            inner.append("</div>")
        }
        val trans = note.translationText.trim()
        if (bilingual && trans.isNotEmpty()) {
            inner.append("<hr/>")
            val tHead = "译文" + (if (note.translationLang.isNotBlank()) "（${note.translationLang}）" else "")
            inner.append("<div style=\"font-size:17px;font-weight:bold;\">${xmlEscape(tHead)}</div>")
            inner.append("<div style=\"font-size:15px;line-height:1.7;color:#3A4658;\">")
            inner.append(trans.split("\n").joinToString("<br/>") { xmlEscape(it) })
            inner.append("</div>")
            inner.append("<div style=\"font-size:12px;color:#8194A8;\">机器翻译，仅供参考</div>")
        }
        val enNote = "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n" +
            "<!DOCTYPE en-note SYSTEM \"http://xml.evernote.com/pub/enml2.dtd\">\n" +
            "<en-note>$inner</en-note>"
        // CDATA 里不能出现 "]]>"，按标准做法拆开
        val content = enNote.replace("]]>", "]]]]><![CDATA[>")
        val tagsXml = tags.joinToString("") { "<tag>${xmlEscape(it)}</tag>" }
        var res = ""
        if (image != null) {
            val b64 = Base64.getEncoder().encodeToString(image.bytes)
            val wrapped = b64.chunked(76).joinToString("\n")
            res = "<resource><data encoding=\"base64\">\n$wrapped\n</data>" +
                "<mime>${image.mime}</mime>" +
                "<resource-attributes><file-name>image.${image.ext}</file-name></resource-attributes>" +
                "</resource>"
        }
        return "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n" +
            "<!DOCTYPE en-export SYSTEM \"http://xml.evernote.com/pub/evernote-export3.dtd\">\n" +
            "<en-export export-date=\"${enexTime()}\" application=\"Kuaiji\" version=\"1.0\">" +
            "<note>" +
            "<title>${xmlEscape(head)}</title>" +
            "<created>$created</created><updated>$updated</updated>" +
            tagsXml +
            "<content><![CDATA[$content]]></content>" +
            res +
            "</note></en-export>\n"
    }

    fun exportEnex(context: Context, note: Note, bilingual: Boolean): File {
        val dir = File(context.cacheDir, "exports").apply { mkdirs() }
        val f = File(dir, safeName(heading(note)) + "_" + stamp() + ".enex")
        f.writeText(buildEnex(note, bilingual, loadImage(note)), Charsets.UTF_8)
        return f
    }

    // ============================================================ 原有底部工具

    private fun wrap(text: String, paint: Paint, maxW: Float): List<String> {
        if (text.isEmpty()) return listOf("")
        val out = ArrayList<String>()
        var rest = text
        while (rest.isNotEmpty()) {
            val n = paint.breakText(rest, true, maxW, null).coerceAtLeast(1)
            out.add(rest.substring(0, n))
            rest = rest.substring(n)
        }
        return out
    }

    private fun safeName(s: String): String =
        s.trim().ifBlank { "note" }.replace(Regex("[\\\\/:*?\"<>|\\s]+"), "_").take(24)

    private fun stamp(): String = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())
}