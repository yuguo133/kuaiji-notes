package com.kuaiji.app.util

/** 纯 Kotlin 文本处理（不依赖 Android），方便 JVM 单测。 */
object TextUtil {

    /** 句末标点：OCR 换行若正好落在这些字符后面，就保留换行（大概率是两段/两句）。 */
    private val SENTENCE_END = charArrayOf('。', '！', '？', '!', '?', '；', ';', '…')

    /** 行首像是新条目的标志：• · - * 或 “1.” “1、” “(1)” “一、” */
    private val BULLET = Regex("^([•·▪◦\\-*–]|\\d+\\s*[.、)）]|[（(]\\s*\\d+\\s*[)）]|[一二三四五六七八九十]+、)")

    private val WS = Regex("\\s+")

    /**
     * 把 OCR 识别出的同一段落里的视觉折行拼回自然段：
     * - 上一行以句末标点结尾 → 换行
     * - 下一行像新条目 → 换行
     * - 两侧都是英文/数字 → 补一个空格
     * - 其余（中文折行）→ 直接接上
     */
    fun joinOcrLines(lines: List<String>): String {
        val sb = StringBuilder()
        for (raw in lines) {
            val line = raw.trim()
            if (line.isEmpty()) continue
            if (sb.isEmpty()) {
                sb.append(line)
                continue
            }
            val last = sb[sb.length - 1]
            val first = line[0]
            val breakLine = last in SENTENCE_END || BULLET.containsMatchIn(line)
            when {
                breakLine -> sb.append('\n')
                isAsciiWord(last) && isAsciiWord(first) -> sb.append(' ')
                else -> sb.append("")
            }
            sb.append(line)
        }
        return sb.toString()
    }

    /** 把 ML Kit 的「块（段落）→ 行」结构拼成正文：块内拼折行，块间空一行。 */
    fun assembleOcr(blocks: List<List<String>>): String =
        blocks.map { joinOcrLines(it) }
            .filter { it.isNotBlank() }
            .joinToString("\n\n")

    /** 取第一行非空文本当标题，过长截断。 */
    fun titleFromBody(body: String, maxLen: Int = 40): String {
        val line = body.lineSequence().map { it.trim() }.firstOrNull { it.isNotEmpty() } ?: return ""
        val oneLine = WS.replace(line, " ").trim()
        return if (oneLine.length > maxLen) oneLine.take(maxLen).trimEnd() + "…" else oneLine
    }

    /** 列表卡片上的正文摘要：空白压成单空格，截断。 */
    fun preview(body: String, maxLen: Int = 90): String {
        val s = WS.replace(body, " ").trim()
        return if (s.length > maxLen) s.take(maxLen).trimEnd() + "…" else s
    }

    /** 字数：不计空白。 */
    fun charCount(body: String): Int = body.count { !it.isWhitespace() }

    /**
     * 把从图片里识别出的文字接到正文末尾：
     * 正文是空的就整段填进去，否则空一行再接 —— 绝不覆盖已经写好的字。
     */
    fun appendOcrText(body: String, text: String): String {
        val b = body.trimEnd()
        val t = text.trim()
        return when {
            t.isEmpty() -> body
            b.isBlank() -> t
            else -> "$b\n\n$t"
        }
    }

    private fun isAsciiWord(c: Char): Boolean =
        c.code < 128 && (c.isLetterOrDigit())
}