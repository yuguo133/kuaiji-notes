package com.kuaiji.app

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import com.kuaiji.app.data.Note
import com.kuaiji.app.data.NoteStore
import com.kuaiji.app.data.NotesDb
import com.kuaiji.app.util.SearchUtil
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** 模糊搜索 + 图片信息搜索（OCR / 图表 / 表格 / 公式 / 文件名 / 类型词）。 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class SearchUtilTest {

    private fun note(
        id: Long,
        title: String = "",
        body: String = "",
        tags: List<String> = emptyList(),
        category: String = "",
        image: String? = null,
        meta: String = "{}",
        pinned: Boolean = false,
        updated: String = "2026-12-19 00:00:00",
    ): Note = Note(
        id = id, title = title, body = body, tags = tags, category = category,
        imagePath = image, meta = meta, pinned = pinned,
        createdAt = updated, updatedAt = updated,
    )

    private fun ocrMeta(vararg lines: String): String {
        val o = JSONObject()
        o.put("level", "high")
        o.put("filtered", JSONArray(lines.toList()))
        o.put("low_marks", JSONArray())
        o.put("source_image", "")
        return JSONObject().put("ocr", o).toString()
    }

    private fun toolMeta(kind: String, code: String = "", caption: String = "", rows: List<List<String>> = emptyList()): String {
        val t = JSONObject()
        t.put("kind", kind)
        if (code.isNotEmpty()) t.put("code", code)
        if (caption.isNotEmpty()) t.put("caption", caption)
        if (rows.isNotEmpty()) {
            val arr = JSONArray()
            rows.forEach { r -> arr.put(JSONArray(r)) }
            t.put("rows", arr)
        }
        return JSONObject().put("tool", t).toString()
    }

    // ---------------------------------------------------------------- 基础 + 模糊

    @Test
    fun exactAndMultiKeyword_orderIndependent() {
        val a = note(1, title = "数据分析入门", body = "第一章")
        val b = note(2, title = "日记", body = "今天学了数据分析")
        val c = note(3, title = "无关", body = "今天天气不错")
        val notes = listOf(a, b, c)

        val h1 = SearchUtil.search(notes, "数据分析")
        assertEquals(listOf(1L, 2L), h1.map { it.note.id })   // 标题命中排在正文前
        assertFalse(h1[0].fuzzy)

        assertEquals(listOf(1L), SearchUtil.search(notes, "入门 数据").map { it.note.id })
        assertEquals(listOf(1L), SearchUtil.search(notes, "数据 入门").map { it.note.id }) // 词序无关
        assertEquals(listOf(2L), SearchUtil.search(notes, "学了 数据分析").map { it.note.id })
        assertTrue(SearchUtil.search(notes, "数据 不存在").isEmpty())
    }

    @Test
    fun fuzzy_typoTolerance_and_subsequence() {
        val a = note(1, title = "数据库原理", body = "MySQL 索引与事务")
        val b = note(2, title = "英语笔记", body = "I put my money in the bank")
        val notes = listOf(a, b)

        // 错别字：数剧库 → 数据库（1 个替换）
        val typo = SearchUtil.search(notes, "数剧库")
        assertEquals(listOf(1L), typo.map { it.note.id })
        assertTrue(typo[0].fuzzy)

        // 漏字：数据原理 → 数据库原理（相差 1 个「库」）；编辑距离容错
        val missing = SearchUtil.search(notes, "数据原理")
        assertEquals(listOf(1L), missing.map { it.note.id })
        assertTrue(missing[0].fuzzy)

        // 跳字缩写：数分 → 数据分析（短跨度子序列）
        val c = note(3, title = "数据分析方法")
        val sub = SearchUtil.search(listOf(c), "数分")
        assertEquals(listOf(3L), sub.map { it.note.id })
        assertTrue(sub[0].fuzzy)

        // 英文错别字：mony → money
        val en = SearchUtil.search(notes, "mony")
        assertEquals(listOf(2L), en.map { it.note.id })
        assertTrue(en[0].fuzzy)

        // 精确命中不打模糊标
        assertFalse(SearchUtil.search(notes, "数据库")[0].fuzzy)
        // 完全不相干不给结果
        assertTrue(SearchUtil.search(notes, "量子纠缠zzz").isEmpty())
    }

    @Test
    fun fuzzy_farSubsequenceRejected_noNoise() {
        val far = note(1, body = "数学这门课很有意思，" + "中间有很多很多很多很多很多很多的说明文字，".repeat(3) + "最后考试分数出来了")
        assertTrue(SearchUtil.search(listOf(far), "数分").isEmpty())
    }

    @Test
    fun fuzzy_exactRanksAboveFuzzy() {
        val exact = note(1, title = "数据分析")
        val typo = note(2, title = "数据分折")
        val res = SearchUtil.search(listOf(typo, exact), "数据分析")
        assertEquals(listOf(1L, 2L), res.map { it.note.id })
        assertFalse(res[0].fuzzy)
        assertTrue(res[1].fuzzy)
    }

    @Test
    fun tieBreak_pinnedThenUpdated() {
        val a = note(1, title = "会议记录", updated = "2026-12-18 10:00:00")
        val b = note(2, title = "会议记录", updated = "2026-12-17 10:00:00", pinned = true)
        val c = note(3, title = "会议记录", updated = "2026-12-19 10:00:00")
        val res = SearchUtil.search(listOf(a, b, c), "会议记录", "title")
        // 同分：置顶优先，其余按更新时间倒序
        assertEquals(listOf(2L, 3L, 1L), res.map { it.note.id })
    }

    @Test
    fun normalization_fullWidthAndCaseAndPunctuation() {
        val a = note(1, title = "ＡＢＣ１２３ Report 报告", body = "数据-分析\n方法")
        val notes = listOf(a)
        assertEquals(listOf(1L), SearchUtil.search(notes, "abc123").map { it.note.id })
        assertEquals(listOf(1L), SearchUtil.search(notes, "数据分析").map { it.note.id }) // 去掉换行/标点
        assertEquals(listOf(1L), SearchUtil.search(notes, "ＲＥＰＯＲＴ").map { it.note.id }) // NFKC + 小写
    }

    @Test
    fun scopes_isolateFields() {
        val a = note(1, title = "标题词", body = "正文词", tags = listOf("标签词"), category = "分类词",
            image = "photos/scan_2026.png", meta = ocrMeta("图片里的字"))
        val notes = listOf(a)
        assertEquals(listOf(1L), SearchUtil.search(notes, "正文词", "body").map { it.note.id })
        assertTrue(SearchUtil.search(notes, "正文词", "title").isEmpty())
        assertTrue(SearchUtil.search(notes, "正文词", "image").isEmpty())
        assertEquals(listOf(1L), SearchUtil.search(notes, "分类词", "tags").map { it.note.id })
        assertEquals(listOf(1L), SearchUtil.search(notes, "图片里的字", "image").map { it.note.id })
        assertTrue(SearchUtil.search(notes, "图片里的字", "body").isEmpty())
        // all 都能搜到
        assertEquals(listOf(1L), SearchUtil.search(notes, "标题词", "all").map { it.note.id })
        assertEquals(listOf(1L), SearchUtil.search(notes, "图片里的字", "all").map { it.note.id })
    }

    // ---------------------------------------------------------------- 图片 / 小工具信息

    @Test
    fun image_ocrTextAndLabels() {
        val a = note(1, title = "几何笔记", body = "课堂记录", image = "img/page1.png",
            meta = ocrMeta("勾股定理 a^2 + b^2 = c^2", "直角三角形斜边最长"))
        val b = note(2, title = "纯文字")

        val res = SearchUtil.search(listOf(a, b), "勾股定理")
        assertEquals(listOf(1L), res.map { it.note.id })
        assertEquals("image", res[0].field)
        assertEquals("ocr", res[0].imageKind)
        assertTrue(res[0].imageSnippet.startsWith("图中文字："))
        assertTrue(res[0].imageSnippet.contains("勾股定理"))
        assertTrue(res[0].imageLabels.containsAll(listOf("有图", "图中文字")))

        // 类型词也能定位：图片 / 有图 / 图中文字 / OCR / 扫描件
        for (q in listOf("图片", "有图", "原图", "图中文字", "OCR", "扫描件")) {
            val hit = SearchUtil.search(listOf(a, b), q, "image")
            assertEquals("类型词 $q", listOf(1L), hit.map { it.note.id })
        }
        assertTrue(SearchUtil.search(listOf(a, b), "勾股", "title").isEmpty())
    }

    @Test
    fun image_chartFormulaTableInfo() {
        val chart = note(1, title = "月度汇报", image = "chart_a.png",
            meta = toolMeta("chart", code = "plt.plot([1,2],[3,4])\nplt.title('月度趋势')"))
        val formula = note(2, title = "物理", image = "formula_a.png",
            meta = toolMeta("formula", code = "r'\$E = mc^2\$'"))
        val table = note(3, title = "成绩单", image = "table_a.png",
            meta = toolMeta("table", caption = "期末成绩", rows = listOf(listOf("姓名", "分数"), listOf("张三", "95"), listOf("李四", "98"))))
        val plain = note(4, title = "普通笔记", body = "没有图片")
        val notes = listOf(chart, formula, table, plain)

        // 类型词
        val hChart = SearchUtil.search(notes, "折线图", "image")
        assertEquals(listOf(1L), hChart.map { it.note.id })
        assertEquals("chart", hChart[0].imageKind)
        assertTrue(hChart[0].imageSnippet.startsWith("图表："))
        assertTrue(hChart[0].imageLabels.contains("图表"))

        val hFormula = SearchUtil.search(notes, "公式", "image")
        assertEquals(listOf(2L), hFormula.map { it.note.id })
        assertEquals("formula", hFormula[0].imageKind)
        assertTrue(hFormula[0].imageLabels.contains("公式"))

        val hTable = SearchUtil.search(notes, "表格", "image")
        assertEquals(listOf(3L), hTable.map { it.note.id })
        assertEquals("table", hTable[0].imageKind)
        assertTrue(hTable[0].imageLabels.contains("表格"))

        // 代码 / 标题 / 表格内容都能搜
        assertEquals(listOf(1L), SearchUtil.search(notes, "月度趋势").map { it.note.id })
        assertEquals(listOf(2L), SearchUtil.search(notes, "mc^2").map { it.note.id })
        val hCell = SearchUtil.search(notes, "张三")
        assertEquals(listOf(3L), hCell.map { it.note.id })
        assertTrue(hCell[0].imageSnippet.startsWith("表格："))
        assertTrue(hCell[0].imageSnippet.contains("张三"))

        // 模糊也能搜图片信息：表格式 → 表格
        val hFuzzy = SearchUtil.search(notes, "表格式", "image")
        assertEquals(listOf(3L), hFuzzy.map { it.note.id })
        assertTrue(hFuzzy[0].fuzzy)

        // 普通笔记不在「图片」范围里
        assertTrue(SearchUtil.search(notes, "普通笔记", "image").isEmpty())
        // 文件名可搜
        val hFile = SearchUtil.search(notes, "chart_a", "image")
        assertEquals(listOf(1L), hFile.map { it.note.id })
        // all 范围融合图片信息
        assertEquals(listOf(3L), SearchUtil.search(notes, "李四").map { it.note.id })
    }

    @Test
    fun emptyQuery_keepsOrder_andCarriesLabels() {
        val a = note(1, title = "甲", updated = "2026-12-18 10:00:00")
        val b = note(2, title = "乙", image = "x.png", meta = ocrMeta("文字"), updated = "2026-12-19 10:00:00")
        val res = SearchUtil.search(listOf(a, b), "  ")
        assertEquals(listOf(1L, 2L), res.map { it.note.id })
        assertTrue(res[0].imageLabels.isEmpty())
        assertTrue(res[1].imageLabels.containsAll(listOf("有图", "图中文字")))
        assertEquals(0.0, res[1].score, 0.0)
    }

    @Test
    fun malformedOrEmptyMeta_doesNotCrash() {
        val a = note(1, title = "坏 meta", image = "broken.png", meta = "not json")
        val res = SearchUtil.search(listOf(a), "broken")
        assertEquals(listOf(1L), res.map { it.note.id })
        assertTrue(res[0].imageLabels.contains("有图"))
        val b = note(2, title = "空 meta", meta = "")
        assertEquals(listOf(2L), SearchUtil.search(listOf(b), "空 meta").map { it.note.id })
    }

    @Test
    fun utils_tokensAndTags() {
        assertEquals(listOf("数据", "分析"), SearchUtil.tokens("  数据   分析 数据 "))
        assertEquals("数据 分析", SearchUtil.keywordOf("数据 #学习 分析"))
        assertEquals(listOf("学习", "考研"), SearchUtil.tagTermsOf("#学习 数据 #考研"))
        assertNotNull(SearchUtil.imageInfo(note(1, title = "x")))
    }

    // ---------------------------------------------------------------- NoteStore 集成

    @Test
    fun noteStore_searchHitsAndListWork() {
        val ctx = ApplicationProvider.getApplicationContext<Context>()
        ctx.deleteDatabase("kuaiji.db")
        val helper = NotesDb(ctx)
        val store = NoteStore(helper)
        try {
            val id1 = store.add("数据库原理", "索引和事务", tags = listOf("学习"))
            val id2 = store.add("几何笔记", "课堂记录", imagePath = "img/page2.png", meta = ocrMeta("勾股定理：直角三角形"))
            val id3 = store.add("成绩单", "期末", imagePath = "table.png",
                meta = toolMeta("table", caption = "期末成绩", rows = listOf(listOf("姓名", "分数"), listOf("张三", "95"))))

            // 模糊错字
            assertEquals(listOf(id1), store.searchHits("数剧库").map { it.note.id })
            assertEquals(listOf(id1), store.list("数据原理").map { it.id })
            // 图片 OCR
            val h = store.searchHits("勾股定理")
            assertEquals(listOf(id2), h.map { it.note.id })
            assertEquals("image", h[0].field)
            assertTrue(h[0].imageSnippet.contains("勾股定理"))
            // 图片范围 + 类型词
            assertEquals(listOf(id2), store.list("图中文字", "image").map { it.id })
            assertEquals(listOf(id3), store.list("张三", "image").map { it.id })
            assertEquals(listOf(id3), store.list("表格", "image").map { it.id })
            // 标题范围不应搜到正文 / 图片
            assertTrue(store.list("勾股定理", "title").isEmpty())
            // 空查询保持默认顺序（最近在前）
            assertEquals(setOf(id1, id2, id3), store.list("").map { it.id }.toSet())
        } finally {
            helper.close()
            ctx.deleteDatabase("kuaiji.db")
        }
    }
}
