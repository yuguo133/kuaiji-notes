package com.kuaiji.app.util

import com.kuaiji.app.data.Note
import org.json.JSONArray
import org.json.JSONObject
import java.text.Normalizer

/**
 * 一条搜索命中：笔记 + 相关度 + 「为什么搜到它」。
 * [field] 最佳命中域：title / body / tags / image；空查询时为空。
 * [imageSnippet] 命中图片信息（OCR 文字 / 图表代码 / 表格内容 / 公式 / 文件名）时的展示片段。
 */
data class SearchHit(
    val note: Note,
    val score: Double = 0.0,
    val field: String = "",
    val imageKind: String = "",
    val imageSnippet: String = "",
    val fuzzy: Boolean = false,
    val imageLabels: List<String> = emptyList(),
)

/** 图片侧的可搜索信息：OCR 原始识别行、图表代码、表格数据、公式代码、文件名。 */
data class SearchImagePart(
    val kind: String,
    val label: String,
    /** 展示/正文内容（OCR 文字、图表代码、表格内容、文件名…） */
    val text: String,
    /** 只参与搜索、不放进结果片段的类型词（图片/原图/图中文字/OCR/图表/折线图/表格/公式…） */
    val keywords: String = "",
)

data class SearchImageInfo(
    val parts: List<SearchImagePart> = emptyList(),
    val labels: List<String> = emptyList(),
    val hasImage: Boolean = false,
    val hasOcr: Boolean = false,
    val toolKind: String = "",
)

/**
 * 纯 Kotlin 搜索核心（不依赖 Android，方便 JVM 单测）：
 *  - 多关键词（空格分开）AND 搜索，词序无关；
 *  - 精确包含 → 去标点包含 → 顺序缩写（如「数分」→「数据分析」，限短跨度）→ 编辑距离容错（错别字/漏字）；
 *  - 相关度排序：标题 > 标签 > 图片信息 > 正文；精确 > 模糊；同分按置顶、更新时间；
 *  - 范围 scope=all/title/body/tags/image，其中 image 搜索笔记的图片/OCR/图表/表格/公式信息；
 *  - 「大概信息」也能定位：有图 / 图中文字 / 图表 / 表格 / 公式 / 截图等类型词直接命中图片信息域。
 */
object SearchUtil {

    const val SCOPE_ALL = "all"
    const val SCOPE_TITLE = "title"
    const val SCOPE_BODY = "body"
    const val SCOPE_TAGS = "tags"
    const val SCOPE_IMAGE = "image"

    val SCOPES: List<String> = listOf(SCOPE_ALL, SCOPE_TITLE, SCOPE_BODY, SCOPE_TAGS, SCOPE_IMAGE)

    private val WS = Regex("\\s+")
    private val NON_WORD = Regex("[^\\p{L}\\p{N}]+")

    private data class Field(
        val key: String,
        val text: String,
        val weight: Double,
        val kind: String = key,
        val label: String = "",
        val display: String = text,
        val normalized: String = normalize(text),
        val compact: String = compact(normalized),
    )

    private data class TokenMatch(
        val quality: Double,
        val exact: Boolean,
        val fuzzy: Boolean,
        val index: Int,
    )

    // ------------------------------------------------------------------ 入口

    /** 在给定笔记里搜索；query 为空时按默认顺序（置顶、更新时间）返回全部，score=0。 */
    fun search(notes: List<Note>, query: String, scope: String = SCOPE_ALL): List<SearchHit> {
        val tokens = tokens(query)
        val sc = if (scope in SCOPES) scope else SCOPE_ALL
        if (tokens.isEmpty()) {
            return notes.map { n -> SearchHit(n, 0.0, imageLabels = imageInfo(n).labels) }
        }
        val out = ArrayList<SearchHit>()
        for (note in notes) {
            val info = imageInfo(note)
            val fields = buildFields(note, info, sc)
            if (fields.none { it.text.isNotBlank() }) continue
            val hit = scoreNote(note, info, fields, tokens) ?: continue
            out.add(hit)
        }
        return out.sortedWith(
            compareByDescending<SearchHit> { it.score }
                .thenByDescending { it.note.pinned }
                .thenByDescending { it.note.updatedAt }
                .thenByDescending { it.note.id }
        )
    }

    fun tokens(query: String): List<String> =
        normalize(query.trim()).split(WS).map { it.trim() }.filter { it.isNotEmpty() }.distinct()

    /** 当前输入里的关键词（去掉 #标签 项）。 */
    fun keywordOf(query: String): String {
        val parts = query.trim().split(WS).filter { it.isNotEmpty() && !it.startsWith("#") }
        return parts.joinToString(" ")
    }

    fun tagTermsOf(query: String): List<String> =
        query.trim().split(WS).filter { it.startsWith("#") && it.length > 1 }
            .map { it.removePrefix("#") }.filter { it.isNotEmpty() }.distinct()

    // ------------------------------------------------------------------ 图片 / 小工具信息

    /** 从 note.imagePath + meta（OCR / tool / extra_images）抽出图片侧可搜索文本和展示标签。 */
    fun imageInfo(note: Note): SearchImageInfo {
        val parts = ArrayList<SearchImagePart>()
        val labels = ArrayList<String>()
        val path = note.imagePath?.trim().orEmpty()
        var hasImage = path.isNotEmpty()
        var hasOcr = false
        var toolKind = ""

        if (hasImage) {
            labels.add("有图")
            parts.add(SearchImagePart("image", "图片：", imageFileText(path), IMAGE_KEYWORDS))
        }

        try {
            val root = JSONObject(note.meta.ifBlank { "{}" })

            root.optJSONObject("ocr")?.let { o ->
                val sb = StringBuilder()
                appendArrayText(sb, o.optJSONArray("filtered"))
                appendArrayText(sb, o.optJSONArray("low_marks"))
                val ocrText = sb.toString().trim()
                if (ocrText.isNotEmpty()) {
                    hasOcr = true
                    // 类型词只参与搜索（不显示在片段里）：搜「图中文字 / OCR / 扫描件」也能定位到
                    parts.add(SearchImagePart("ocr", "图中文字：", ocrText, "图中文字 OCR 文字识别 扫描件"))
                }
                val src = o.optString("source_image", "").trim()
                if (src.isNotEmpty()) {
                    hasImage = true
                    parts.add(SearchImagePart("image", "图片：", imageFileText(src), IMAGE_KEYWORDS))
                }
            }

            root.optJSONArray("extra_images")?.let { arr ->
                for (i in 0 until arr.length()) {
                    val p = arr.optString(i, "").trim()
                    if (p.isNotEmpty()) {
                        hasImage = true
                        parts.add(SearchImagePart("image", "图片：", imageFileText(p), IMAGE_KEYWORDS))
                    }
                }
            }

            root.optJSONObject("tool")?.let { t ->
                val kind = t.optString("kind", "").trim()
                toolKind = kind
                val cap = t.optString("caption", "").trim()
                val code = t.optString("code", "").trim()
                val sb = StringBuilder()
                val keywords = when (kind) {
                    "chart" -> "图表 折线图 柱状图 饼图 散点图 热力图 可视化 图表代码 python matplotlib plot"
                    "formula" -> "公式 数学公式 方程 函数 latex mathtext"
                    "table" -> "表格 excel 数据表 表头 csv xlsx"
                    else -> "小工具"
                }
                val label = when (kind) {
                    "chart" -> "图表"; "formula" -> "公式"; "table" -> "表格"; else -> "小工具"
                }
                if (cap.isNotEmpty()) sb.append(cap).append('\n')
                if (code.isNotEmpty()) sb.append(code).append('\n')
                if (kind == "table") appendTableRows(sb, t.optJSONArray("rows"))
                val toolText = sb.toString().trim()
                if (toolText.isNotEmpty() || keywords.isNotEmpty()) {
                    if (kind.isNotEmpty()) hasImage = true
                    parts.add(SearchImagePart(kind.ifEmpty { "image" }, "$label：", toolText, keywords))
                }
            }
        } catch (_: Throwable) {
            // meta 不是合法 JSON 就只按有图 / 文件名搜索
        }

        if (hasImage && labels.none { it == "有图" }) labels.add("有图")
        if (hasOcr) labels.add("图中文字")
        when (toolKind) {
            "chart" -> if ("图表" !in labels) labels.add("图表")
            "formula" -> if ("公式" !in labels) labels.add("公式")
            "table" -> if ("表格" !in labels) labels.add("表格")
        }
        return SearchImageInfo(
            parts = parts.filter { it.text.isNotBlank() || it.keywords.isNotBlank() }
                .distinctBy { it.kind + "\u0000" + it.text },
            labels = labels.distinct(),
            hasImage = hasImage,
            hasOcr = hasOcr,
            toolKind = toolKind,
        )
    }

    fun imageLabels(note: Note): List<String> = imageInfo(note).labels

    private const val IMAGE_KEYWORDS = "图片 原图 有图 照片 截图 图像 image photo picture screenshot"

    private fun imageFileText(path: String): String {
        val name = fileName(path)
        val stem = name.substringBeforeLast('.', name)
        return buildString {
            if (name.isNotBlank()) append(name)
            if (stem.isNotBlank() && stem != name) append(' ').append(stem)
        }
    }

    private fun fileName(path: String): String =
        path.substringAfterLast('/').substringAfterLast('\\').trim()

    private fun appendArrayText(sb: StringBuilder, arr: JSONArray?) {
        if (arr == null) return
        for (i in 0 until arr.length()) {
            val s = arr.optString(i, "").trim()
            if (s.isNotEmpty()) sb.append(s).append('\n')
        }
    }

    private fun appendTableRows(sb: StringBuilder, rows: JSONArray?) {
        if (rows == null) return
        for (i in 0 until rows.length()) {
            val row = rows.optJSONArray(i) ?: continue
            val cells = ArrayList<String>()
            for (j in 0 until row.length()) {
                val s = row.optString(j, "").trim()
                if (s.isNotEmpty()) cells.add(s)
            }
            if (cells.isNotEmpty()) sb.append(cells.joinToString(" ")).append('\n')
        }
    }

    // ------------------------------------------------------------------ 字段与打分

    private fun buildFields(note: Note, info: SearchImageInfo, scope: String): List<Field> {
        val list = ArrayList<Field>()
        if (scope == SCOPE_ALL || scope == SCOPE_TITLE) {
            list.add(Field(SCOPE_TITLE, note.title, 3.0))
        }
        if (scope == SCOPE_ALL || scope == SCOPE_TAGS) {
            val tagText = (listOf(note.category) + note.tags)
                .filter { it.isNotBlank() }.joinToString(" ")
            list.add(Field(SCOPE_TAGS, tagText, 2.2))
        }
        if (scope == SCOPE_ALL || scope == SCOPE_BODY) {
            list.add(Field(SCOPE_BODY, note.body, 1.0))
            if (scope == SCOPE_ALL && note.translationText.isNotBlank()) {
                list.add(Field(SCOPE_BODY, note.translationText, 0.85, kind = "translation"))
            }
        }
        if (scope == SCOPE_ALL || scope == SCOPE_IMAGE) {
            for (p in info.parts) {
                val combined = if (p.keywords.isBlank()) p.text else p.text + "\n" + p.keywords
                list.add(Field(SCOPE_IMAGE, combined, 1.7, kind = p.kind, label = p.label, display = p.text))
            }
        }
        return list
    }

    private fun scoreNote(
        note: Note,
        info: SearchImageInfo,
        fields: List<Field>,
        tokens: List<String>,
    ): SearchHit? {
        var total = 0.0
        var bestField = ""
        var bestScore = -1.0
        var bestFuzzy = false
        var bestImageKind = ""
        var bestImageSnippet = ""
        var bestImageScore = -1.0
        var usedFuzzy = false
        var exactTitleTokens = 0
        val hitFieldKeys = HashSet<String>()

        for (tok in tokens) {
            var tokBestScore = -1.0
            var tokBestField: Field? = null
            var tokBestMatch: TokenMatch? = null
            for (f in fields) {
                if (f.text.isBlank()) continue
                val m = matchToken(tok, f) ?: continue
                val s = m.quality * f.weight
                if (s > tokBestScore) {
                    tokBestScore = s
                    tokBestField = f
                    tokBestMatch = m
                }
                if (f.key == SCOPE_IMAGE && s > bestImageScore) {
                    bestImageScore = s
                    bestImageKind = if (f.kind == SCOPE_IMAGE) "image" else f.kind
                    val partLabel = f.label.ifBlank { "图片：" }
                    bestImageSnippet = makeSnippet(partLabel, f.display, tok, m)
                }
            }
            if (tokBestField == null || tokBestMatch == null) return null
            total += tokBestScore
            hitFieldKeys.add(tokBestField.key)
            if (tokBestField.key == SCOPE_TITLE && tokBestMatch.exact) exactTitleTokens++
            if (tokBestMatch.fuzzy) usedFuzzy = true
            if (tokBestScore > bestScore) {
                bestScore = tokBestScore
                bestField = tokBestField.key
                bestFuzzy = tokBestMatch.fuzzy
            }
        }

        // 多域同时命中加一点分；标题整词精确命中再加一点
        if (hitFieldKeys.size > 1) total += 0.18 * (hitFieldKeys.size - 1)
        if (exactTitleTokens > 0) total += 0.35 * exactTitleTokens

        return SearchHit(
            note = note,
            score = total,
            field = bestField,
            imageKind = if (bestImageSnippet.isNotEmpty()) bestImageKind else "",
            imageSnippet = bestImageSnippet,
            fuzzy = usedFuzzy || bestFuzzy,
            imageLabels = info.labels,
        )
    }

    // ------------------------------------------------------------------ 匹配算法

    private fun matchToken(token: String, field: Field): TokenMatch? = matchToken(token, field.normalized, field.compact)

    private fun matchToken(token: String, text: String): TokenMatch? =
        matchToken(token, normalize(text), compact(text))

    private fun matchToken(token: String, nText: String, cText: String): TokenMatch? {
        val nTok = normalize(token)
        if (nTok.isEmpty()) return null
        // 1) 原样包含（忽略大小写/全半角）
        val plain = nText.indexOf(nTok)
        if (plain >= 0) return TokenMatch(1.0, true, false, plain)

        val cTok = compact(nTok)
        if (cTok.isEmpty()) return null
        // 2) 去标点/空格后包含（「数据 分析」也能中「数据-分析」「数据\n分析」）
        val cIdx = cText.indexOf(cTok)
        if (cIdx >= 0) return TokenMatch(0.94, true, false, cIdx)

        // 3) 顺序缩写 / 跳字：「数分」→「数据分析」、「sjfx」→ 拼音首字母等，限制在短跨度内避免满篇乱配
        if (cTok.length >= 2) {
            val span = subsequenceSpan(cTok, cText)
            if (span > 0 && span <= cTok.length * 5 + 3) {
                val density = cTok.length.toDouble() / span.coerceAtLeast(cTok.length)
                return TokenMatch(0.62 + 0.10 * density, false, true, -1)
            }
        }

        // 4) 错别字 / 漏字 / 多字容错：对 3 字以上词做近似子串匹配（编辑距离 1；7 字以上允许 2）
        if (cTok.length >= 3) {
            val maxDist = if (cTok.length >= 7) 2 else 1
            val d = approxSubstringDistance(cText, cTok, maxDist)
            if (d <= maxDist) {
                return TokenMatch(if (d <= 1) 0.74 else 0.66, false, true, -1)
            }
        }
        return null
    }

    /** 子序列匹配，返回最短跨度的字符长度（找不到返回 -1）。 */
    internal fun subsequenceSpan(needle: String, hay: String): Int {
        if (needle.isEmpty()) return -1
        if (needle.length > hay.length) return -1
        var best = Int.MAX_VALUE
        val first = needle[0]
        var start = hay.indexOf(first)
        while (start >= 0) {
            var ni = 1
            var hi = start + 1
            while (ni < needle.length && hi < hay.length) {
                if (hay[hi] == needle[ni]) ni++
                hi++
            }
            if (ni < needle.length) break // 从当前起点也凑不齐，后面更凑不齐
            val span = hi - start
            if (span < best) best = span
            if (best == needle.length) break
            start = hay.indexOf(first, start + 1)
        }
        return if (best == Int.MAX_VALUE) -1 else best
    }

    /**
     * 近似子串匹配：token 与 text 任意子串的最小编辑距离（只关心是否 ≤ maxDist）。
     * 经典 Sellers 算法，row[0]=0 允许从任意位置开始。
     */
    internal fun approxSubstringDistance(text: String, token: String, maxDist: Int): Int {
        val m = token.length
        if (m == 0) return 0
        if (maxDist < 0) return maxDist + 1
        if (text.length < m - maxDist) return maxDist + 1
        var prev = IntArray(m + 1) { it }
        var cur = IntArray(m + 1)
        var best = maxDist + 1
        for (i in 1..text.length) {
            cur[0] = 0
            for (j in 1..m) {
                val cost = if (text[i - 1] == token[j - 1]) 0 else 1
                cur[j] = minOf(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            }
            if (cur[m] < best) best = cur[m]
            if (best == 0) return 0
            val t = prev; prev = cur; cur = t
        }
        return best
    }

    // ------------------------------------------------------------------ 文本处理与片段

    fun normalize(raw: String): String {
        val nfkc = try {
            Normalizer.normalize(raw, Normalizer.Form.NFKC)
        } catch (_: Throwable) {
            raw
        }
        return nfkc.lowercase()
    }

    fun compact(raw: String): String = NON_WORD.replace(normalize(raw), "")

    private fun makeSnippet(prefix: String, display: String, token: String, match: TokenMatch): String {
        val flat = display.replace(WS, " ").trim()
        if (flat.isEmpty()) return ""
        val nFlat = normalize(flat)
        val nTok = normalize(token)
        val maxLen = 52
        // 先看能不能在展示文本里直接找到命中词（取命中词附近）；找不到就显示开头一段
        var center = nFlat.indexOf(nTok)
        if (center < 0) {
            val cFlat = compact(nFlat)
            val ci = cFlat.indexOf(compact(nTok))
            if (ci >= 0) {
                val ratio = if (cFlat.isEmpty()) 0.0 else ci.toDouble() / cFlat.length
                center = (ratio * flat.length).toInt().coerceIn(0, flat.length)
            }
        }
        val snippet = if (center < 0 || match.fuzzy && nFlat.indexOf(nTok) < 0) {
            if (flat.length > maxLen) flat.take(maxLen).trimEnd() + "…" else flat
        } else {
            val from = (center - 14).coerceAtLeast(0)
            val to = (center + maxLen - 14).coerceAtMost(flat.length)
            (if (from > 0) "…" else "") + flat.substring(from, to).trim() +
                (if (to < flat.length) "…" else "")
        }
        return prefix + snippet
    }
}