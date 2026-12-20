package com.kuaiji.app.util

import kotlin.math.abs

/**
 * 纯 Kotlin 的 OCR 版面整理器（对齐桌面版 layout.py 的核心思路，按手机截图精简）：
 *  1. 过滤状态栏/页眉页脚/页码/页边小装饰（带安全阀：滤太狠就全部保留）
 *  2. 按纵向位置把同一行的碎片（分栏/多段）拼成一行
 *  3. 去连续重复行
 *  4. 识别大字号标题（或首行作标题）
 *  5. 正文按纵向间距分段：折行接回自然段，段间空一行，列表项/句末标点换行
 *  6. 语言过滤：仅中文时丢弃纯英文行；仅英文时丢弃纯中文行
 */
object OcrLayout {

    data class OcrLine(
        val text: String,
        val x0: Float,
        val y0: Float,
        val x1: Float,
        val y1: Float,
        /** 这一行是否由同一水平行的多段碎片拼成（如设置项：左边名称 + 右边选项/开关）。 */
        val multiColumn: Boolean = false,
    ) {
        val h: Float get() = (y1 - y0).coerceAtLeast(1f)
        val w: Float get() = (x1 - x0).coerceAtLeast(1f)
        val cy: Float get() = (y0 + y1) / 2f
    }

    /** 详细结果：正文 + 被过滤掉的行（可在详情里恢复）+ 疑似低置信行。 */
    data class Detailed(
        val text: String = "",
        val filtered: List<String> = emptyList(),
        val lowMarks: List<String> = emptyList(),
        val lineCount: Int = 0,
    )

    private val WS = Regex("\\s+")
    private val CJK = Regex("[\\u4e00-\\u9fff\\u3400-\\u4dbf]")
    private val CJK_RUN = Regex("([\\u4e00-\\u9fff\\u3400-\\u4dbf])\\s+(?=[\\u4e00-\\u9fff\\u3400-\\u4dbf])")
    private val CJK_ASCII = Regex("([\\u4e00-\\u9fff\\u3400-\\u4dbf])([A-Za-z0-9])")
    private val ASCII_CJK = Regex("([A-Za-z0-9])([\\u4e00-\\u9fff\\u3400-\\u4dbf])")
    private val SPACE_BEFORE_PUNCT = Regex("\\s+([，。！？；：、）》」』】,.!?;:])")
    private val SPACE_AFTER_PUNCT = Regex("([，。！？；：、）】》」』])\\s+(?=[\\u4e00-\\u9fff\\u3400-\\u4dbf])")
    private val SPACE_AFTER_OPEN = Regex("([（《「『【(])\\s+")
    private val SENTENCE_END = charArrayOf('。', '！', '？', '!', '?', '；', ';', '…')
    private val BULLET = Regex("^([•·▪◦\\-*–]|\\d+\\s*[.、)）]|[（(]\\s*\\d+\\s*[)）]|[一二三四五六七八九十]+[、.])")
    private val PAGE_NO = Regex("^(第?\\s*\\d+\\s*页?(\\s*/\\s*\\d+)?|[-—]?\\s*\\d+\\s*[-—]?|\\d+\\s*/\\s*\\d+)$")
    /** 界面里的时间/状态副标题行（如「今天 12:48」「今天 12:48 待整理」），前面应另起一行。 */
    private val META_LINE = Regex("^(今天|昨天|前天)?\\s*\\d{1,2}[:：]\\d{2}.*$")
    /** 文本框/按钮里的「＋ 添加/新建」常被识成汉字「十」，只在明确 UI 动词前纠正。 */
    private val PLUS_AFTER_CJK = Regex("([\\u4e00-\\u9fff])\\s*十\\s*(?=添加|新建|上传|导入)")
    private val PLUS_START = Regex("^十\\s*(?=添加|新建|上传|导入)")
    private val MULTI_DOT = Regex("\\.{2,}")
    private val PX_UNIT = Regex("(\\d)\\s*[pP][xX](?![A-Za-z])")
    private val MATH_PLUS = Regex("(?<=[^\\s+])\\s*\\+\\s*(?=[0-9A-Za-z(（xX])")

    private fun fixPlusIcons(raw: String): String {
        var s = PLUS_AFTER_CJK.replace(raw) { "${it.groupValues[1]} + " }
        s = PLUS_START.replace(s, "+ ")
        return s
    }

    /** 单行清洗：压空格、中文之间去空格、中英/中数边界补空格、去中文标点前空格。 */
    fun cleanLine(raw: String): String {
        var s = raw.replace('\u3000', ' ').replace('\t', ' ')
        s = WS.replace(s, " ").trim()
        if (s.isEmpty()) return ""
        s = s.replace('・', '·').replace('∕', '/')
        s = fixPlusIcons(s)
        s = PX_UNIT.replace(s) { "${it.groupValues[1]}px" }
        s = MULTI_DOT.replace(s, "…")
        if (s.contains('^') || s.contains('²') || s.contains('³')) {
            s = MATH_PLUS.replace(s, " + ")
        }
        s = CJK_RUN.replace(s) { it.groupValues[1] }
        s = CJK_ASCII.replace(s) { "${it.groupValues[1]} ${it.groupValues[2]}" }
        s = ASCII_CJK.replace(s) { "${it.groupValues[1]} ${it.groupValues[2]}" }
        s = SPACE_BEFORE_PUNCT.replace(s) { it.groupValues[1] }
        s = SPACE_AFTER_PUNCT.replace(s) { it.groupValues[1] }
        s = SPACE_AFTER_OPEN.replace(s) { it.groupValues[1] }
        return WS.replace(s, " ").trim()
    }

    /** 主入口：lines 的坐标基于识别所用位图的像素尺寸 pageW×pageH。返回整理后的整篇文本。 */
    fun process(lines: List<OcrLine>, pageW: Float, pageH: Float, lang: String = "mixed"): String =
        processDetailed(lines, pageW, pageH, lang).text

    fun processDetailed(lines: List<OcrLine>, pageW: Float, pageH: Float, lang: String = "mixed"): Detailed {
        val cleaned = lines.mapNotNull { l ->
            val t = cleanLine(l.text)
            if (t.isEmpty()) null else l.copy(text = t)
        }
        if (cleaned.isEmpty()) return Detailed()
        val removed = ArrayList<String>()

        val langFiltered = cleaned.filter { keepForLang(it.text, lang) }.ifEmpty { cleaned }
        if (langFiltered.size < cleaned.size) {
            cleaned.filter { it !in langFiltered }.forEach { removed.add(it.text) }
        }

        val bodyH = median(cleaned.map { it.h })
        val (filtered, dropped) = filterChromeWithRemoved(langFiltered, pageW, pageH, bodyH)
        dropped.forEach { removed.add(it.text) }
        val rows = groupRows(filtered, bodyH)
        val deduped = dedupeRows(rows)
        if (deduped.isEmpty()) return Detailed(filtered = removed.distinct())

        // 标题：字号明显大于正文的行里，取最靠前的一条
        val heading = deduped.firstOrNull { it.h >= bodyH * 1.28f && it.w >= pageW * 0.12f && it.text.length <= 48 }
        val titleLine: OcrLine?
        val rest: List<OcrLine>
        if (heading != null) {
            titleLine = heading
            rest = deduped.filter { it !== heading }
        } else {
            // 没有明显大字号：首行只要不过长就当标题（和桌面一致）
            val first = deduped.first()
            if (first.text.length <= 34) {
                titleLine = first
                rest = deduped.drop(1)
            } else {
                titleLine = null
                rest = deduped
            }
        }
        val title = titleLine?.text?.trim()?.trimEnd('：', ':', '。', '.') ?: ""

        // 正文：按间距/句末/列表标记分段
        val content = composeBody(rest, bodyH)
        val low = deduped.filter { looksLow(it.text) }.map { it.text }.take(8)

        val text = when {
            title.isNotEmpty() && content.isNotEmpty() -> "$title\n\n$content"
            title.isNotEmpty() -> title
            else -> content
        }
        return Detailed(text = text, filtered = removed.distinct(), lowMarks = low, lineCount = deduped.size)
    }

    /** 疑似识别不准的行：乱码替代符、异常符号占比高、极短孤字、异常重复。 */
    private fun looksLow(t: String): Boolean {
        if (t.contains('\uFFFD') || t.contains('□')) return true
        if (t.length <= 1) return true
        val bad = t.count { it in "~`^|\\<>_§¥¤" }
        if (bad >= 2) return true
        return false
    }

    // ------------------------------------------------------------ 过滤

    /**
     * 去掉嵌在页面里的缩略图/小图里的密集小字：
     * 同一小块区域内挤着 ≥3 行、字高明显小于页面正文（≤正文中位字高 0.8 倍）、行距很紧的碎字，
     * 通常是截图里的小图预览而不是页面正文。孤立的小字号说明/字幕只有单行，不会被误删。
     */
    fun dropTinyDenseBlocks(lines: List<OcrLine>, pageW: Float, pageH: Float): List<OcrLine> {
        if (lines.size < 6) return lines
        val bodyH = median(lines.map { it.h })
        val tiny = lines.filter { it.h <= bodyH * 0.8f }.sortedBy { it.y0 }
        if (tiny.size < 3) return lines
        val dropped = HashSet<OcrLine>()
        val cluster = ArrayList<OcrLine>()
        fun flush() {
            if (cluster.size >= 3) {
                val x0 = cluster.minOf { it.x0 }
                val x1 = cluster.maxOf { it.x1 }
                val y0 = cluster.minOf { it.y0 }
                val y1 = cluster.maxOf { it.y1 }
                val clusterH = median(cluster.map { it.h })
                val compact = (x1 - x0) <= pageW * 0.45f && (y1 - y0) <= pageH * 0.3f
                if (compact && clusterH <= bodyH * 0.78f) dropped.addAll(cluster)
            }
            cluster.clear()
        }
        for (l in tiny) {
            if (cluster.isEmpty()) {
                cluster.add(l); continue
            }
            val last = cluster.last()
            val tightY = l.y0 - cluster.maxOf { it.y1 } <= bodyH * 0.3f
            val nearX = l.x0 <= cluster.maxOf { it.x1 } + pageW * 0.08f && l.x1 >= cluster.minOf { it.x0 } - pageW * 0.08f
            // 同一张缩略图里的多行彼此很近；间距过大就切成新簇
            if (tightY && nearX && l.y0 >= last.y0 - bodyH * 0.3f) {
                cluster.add(l)
            } else {
                flush()
                cluster.add(l)
            }
        }
        flush()
        return if (dropped.isEmpty()) lines else lines.filter { it !in dropped }
    }

    private fun filterChrome(lines: List<OcrLine>, w: Float, h: Float, bodyH: Float): List<OcrLine> =
        filterChromeWithRemoved(lines, w, h, bodyH).first

    private fun filterChromeWithRemoved(
        lines: List<OcrLine>, w: Float, h: Float, bodyH: Float,
    ): Pair<List<OcrLine>, List<OcrLine>> {
        if (lines.size <= 2) return lines to emptyList()
        val kept = ArrayList<OcrLine>()
        val dropped = ArrayList<OcrLine>()
        for (l in lines) {
            // 只把小字号行当成页眉页脚/边栏；正文同等字号的内容即使贴近底边也保留
            val small = l.h <= bodyH * 0.9f
            val headerSmall = l.h <= bodyH * 1.05f
            val len = l.text.length
            val header = l.y1 <= h * 0.05f && headerSmall && l.w <= w * 0.5f
            val footer = (l.y0 >= h * 0.975f && small) ||
                (l.y0 >= h * 0.90f && l.h <= bodyH * 0.72f && len <= 12 && l.w <= w * 0.35f)
            // 页码只删底部居中的纯数字/第 N 页，避免把笔记卡片左侧编号（如 04）误删
            val centered = abs((l.x0 + l.x1) / 2f - w / 2f) <= w * 0.2f
            val pageNo = centered && l.y0 >= h * 0.86f && l.h <= bodyH && len <= 12 && PAGE_NO.matches(l.text)
            val margin = small && len <= 12 && (l.x1 <= w * 0.045f || l.x0 >= w * 0.955f)
            if (header || footer || pageNo || margin) dropped.add(l) else kept.add(l)
        }
        // 安全阀：滤掉太多说明这是正文页，宁可全留
        return if (kept.size < lines.size * 0.6f) lines to emptyList() else kept to dropped
    }

    private fun keepForLang(text: String, lang: String): Boolean {
        if (lang == "zh") {
            val cjk = text.count { it in '\u4e00'..'\u9fff' || it in '\u3400'..'\u4dbf' }
            val latin = text.count { it in 'A'..'Z' || it in 'a'..'z' }
            // 纯英文单词/句子丢掉；纯数字、符号、含中文的保留
            if (cjk == 0 && latin >= 2) return false
        } else if (lang == "en") {
            val cjk = text.count { it in '\u4e00'..'\u9fff' || it in '\u3400'..'\u4dbf' }
            val latin = text.count { it in 'A'..'Z' || it in 'a'..'z' }
            if (cjk > 0 && cjk >= latin) return false
        }
        return true
    }

    // ------------------------------------------------------------ 行重组

    private fun groupRows(lines: List<OcrLine>, bodyH: Float): List<OcrLine> {
        val sorted = lines.sortedWith(compareBy({ it.cy }, { it.x0 }))
        val out = ArrayList<OcrLine>()
        var i = 0
        while (i < sorted.size) {
            val first = sorted[i]
            val group = ArrayList<OcrLine>()
            group.add(first)
            var j = i + 1
            while (j < sorted.size) {
                val nxt = sorted[j]
                // 同一水平行的碎片中心线应基本重合（0.35 倍字高以内）；
                // 放宽到 0.55 会把两栏表格里「左侧垂直居中的标签 + 右侧已折成两行的说明」误拼成一行
                if (abs(nxt.cy - first.cy) <= bodyH * 0.35f) {
                    group.add(nxt); j++
                } else break
            }
            if (group.size == 1) {
                out.add(first)
            } else {
                val ordered = group.sortedBy { it.x0 }
                val sb = StringBuilder()
                var prev: OcrLine? = null
                var multiColumn = false
                for (f in ordered) {
                    if (sb.isNotEmpty() && prev != null) {
                        val gap = f.x0 - prev.x1
                        if (gap > bodyH * 1.2f) multiColumn = true
                        val l = sb[sb.length - 1]; val r = f.text[0]
                        val needSpace = gap > bodyH * 0.3f || (l.code < 128 && l.isLetterOrDigit() && r.code < 128 && r.isLetterOrDigit())
                        if (needSpace) sb.append(' ')
                    }
                    sb.append(f.text)
                    prev = f
                }
                out.add(
                    OcrLine(
                        text = fixPlusIcons(sb.toString()),
                        x0 = ordered.minOf { it.x0 },
                        y0 = ordered.minOf { it.y0 },
                        x1 = ordered.maxOf { it.x1 },
                        y1 = ordered.maxOf { it.y1 },
                        multiColumn = multiColumn,
                    )
                )
            }
            i = j
        }
        return out
    }

    private fun dedupeRows(rows: List<OcrLine>): List<OcrLine> {
        val out = ArrayList<OcrLine>()
        var lastKey = ""
        for (r in rows) {
            val key = r.text.replace(" ", "").lowercase()
            if (key.isNotEmpty() && key != lastKey) {
                out.add(r); lastKey = key
            }
        }
        return out
    }

    // ------------------------------------------------------------ 正文拼接

    private fun composeBody(lines: List<OcrLine>, bodyH: Float): String {
        if (lines.isEmpty()) return ""
        val contentW = (lines.maxOf { it.x1 } - lines.minOf { it.x0 }).coerceAtLeast(1f)
        val sb = StringBuilder()
        var prev: OcrLine? = null
        for (line in lines) {
            val t = line.text
            if (t.isEmpty()) continue
            if (sb.isEmpty()) {
                sb.append(t); prev = line; continue
            }
            val p = prev!!
            val gap = line.y0 - p.y1
            val last = sb[sb.length - 1]
            val first = t[0]
            val prevShort = p.w < contentW * 0.62f
            val dented = line.x0 - p.x0 > bodyH * 0.8f
            val newParaWhen = gap > bodyH * 1.05f
            // 多列行（设置项/信息行）、时间副标题行都与上下行分属不同结构，强制换行；
            // 普通正文折行仍按间距/句末标点/列表标记规则接回自然段
            val breakLine = last in SENTENCE_END || last == '.' || BULLET.containsMatchIn(t) || prevShort || dented ||
                p.multiColumn || line.multiColumn || (t.length <= 24 && META_LINE.matches(t))
            when {
                newParaWhen -> sb.append("\n\n").append(t)
                breakLine -> sb.append('\n').append(t)
                else -> {
                    if (isAsciiWord(last) && isAsciiWord(first)) sb.append(' ')
                    sb.append(t)
                }
            }
            prev = line
        }
        return sb.toString().trim()
    }

    private fun isAsciiWord(c: Char): Boolean = c.code < 128 && c.isLetterOrDigit()

    private fun median(values: List<Float>): Float {
        if (values.isEmpty()) return 1f
        val s = values.sorted()
        return s[s.size / 2].coerceAtLeast(1f)
    }
}