package com.kuaiji.app

import com.kuaiji.app.util.OcrLayout
import com.kuaiji.app.util.OcrLayout.OcrLine
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** OCR 版面整理器纯逻辑单测：清洗、标题/分段、页眉页脚过滤、语言过滤。 */
class OcrLayoutTest {

    private fun line(text: String, x0: Float, y0: Float, x1: Float, y1: Float) =
        OcrLine(text, x0, y0, x1, y1)

    @Test
    fun cleanLineHandlesCjkSpacesAndPunctuation() {
        assertEquals("材料科学 AI 2024 年，好", OcrLayout.cleanLine("材 料 科 学 AI 2024 年 ， 好"))
        assertEquals("中文 OCR 识别", OcrLayout.cleanLine("中文OCR识别"))
        assertEquals("（示例）内容", OcrLayout.cleanLine("（ 示例 ） 内容"))
        assertEquals("", OcrLayout.cleanLine("   \u3000  "))
    }

    @Test
    fun processBuildsTitleParagraphsAndDropsChrome() {
        val lines = listOf(
            // 状态栏/页眉：顶部 5% 内的小字，应过滤
            line("中国移动 5G 10:30", 30f, 10f, 300f, 30f),
            // 大字号标题
            line("材料科学导论", 80f, 180f, 520f, 230f),
            // 正文第一段（两条折行应接回一段）
            line("材料科学是研究材料成分、组织结构、", 80f, 300f, 1000f, 330f),
            line("制备工艺与性能之间关系的学科。", 80f, 340f, 640f, 370f),
            // 空出较大间距 → 新段落
            line("今天先把第一章的框架记下来。", 80f, 430f, 620f, 460f),
            // 页码：底部，应过滤
            line("12", 520f, 2320f, 560f, 2345f),
        )
        val out = OcrLayout.process(lines, 1080f, 2400f, "mixed")
        val linesOut = out.lines()
        assertEquals("材料科学导论", linesOut[0])
        assertFalse(out.contains("中国移动"))
        assertFalse(out.lines().any { it.trim() == "12" })
        assertTrue(out.contains("材料科学是研究材料成分、组织结构、制备工艺与性能之间关系的学科。"))
        assertTrue(out.contains("导论\n\n材料科学是研究")) // 标题与正文分开
        assertTrue(out.contains("。\n\n今天先把第一章的框架记下来。")) // 段间空行
    }

    @Test
    fun processKeepsBulletItemsOnSeparateLines() {
        val lines = listOf(
            line("购物清单", 80f, 100f, 300f, 140f),
            line("1. 牛奶两盒", 80f, 180f, 500f, 210f),
            line("2. 鸡蛋一板", 80f, 230f, 500f, 260f),
            line("3. 面包切片", 80f, 280f, 500f, 310f),
        )
        val out = OcrLayout.process(lines, 1080f, 2400f, "mixed")
        assertEquals("购物清单\n\n1. 牛奶两盒\n2. 鸡蛋一板\n3. 面包切片", out)
    }

    @Test
    fun dedupeConsecutiveRepeatedLines() {
        val lines = listOf(
            line("同一句话出现两次", 80f, 100f, 700f, 130f),
            line("同一句话出现两次", 80f, 132f, 700f, 162f),
            line("后面一句不同", 80f, 200f, 700f, 230f),
        )
        val out = OcrLayout.process(lines, 1080f, 2400f, "mixed")
        assertEquals(1, out.split("同一句话出现两次").size - 1)
        assertTrue(out.contains("后面一句不同"))
    }

    @Test
    fun languageFilterZhAndEn() {
        val mixed = listOf(
            line("中英混合测试", 80f, 100f, 500f, 140f),
            line("Hello world from OCR", 80f, 200f, 700f, 230f),
            line("这是中文句子。", 80f, 300f, 500f, 330f),
        )
        val zh = OcrLayout.process(mixed, 1080f, 2400f, "zh")
        assertTrue(zh.contains("中英混合测试"))
        assertTrue(zh.contains("这是中文句子。"))
        assertFalse(zh.contains("Hello world"))

        val en = OcrLayout.process(mixed, 1080f, 2400f, "en")
        assertTrue(en.contains("Hello world from OCR"))
        assertFalse(en.contains("这是中文句子"))
    }

    @Test
    fun mergedSameRowFragmentsJoinInReadingOrder() {
        val lines = listOf(
            line("左侧一栏", 60f, 100f, 300f, 130f),
            line("右侧一栏", 600f, 101f, 900f, 131f),
            line("下一行正文", 60f, 200f, 500f, 230f),
        )
        val out = OcrLayout.process(lines, 1080f, 2400f, "mixed")
        val first = out.lines().first { it.isNotBlank() }
        assertTrue(first.contains("左侧一栏"))
        assertTrue(first.contains("右侧一栏"))
        assertTrue(first.indexOf("左侧一栏") < first.indexOf("右侧一栏"))
    }
    @Test
    fun cleanLineFixesPlusIconBeforeUiVerbsOnly() {
        assertEquals("+ 添加原图", OcrLayout.cleanLine("十添加原图"))
        assertEquals("点右下角 + 新建草稿", OcrLayout.cleanLine("点右下角十新建草稿"))
        assertEquals("点右下角 + 新建草稿", OcrLayout.cleanLine("点右下角 十 新建草稿"))
        assertEquals("十全十美", OcrLayout.cleanLine("十全十美"))
    }

    @Test
    fun cleanLineNormalizesPunctuationUnitsAndMathSpacing() {
        assertEquals("常用展开式：e^x = 1 + x + x²/2! + x³/3! + o(x³)", OcrLayout.cleanLine("常用展开式：e^x = 1+x +x²/2!+x³/3!+o(x³)"))
        assertEquals("圆角统一收到 3px。", OcrLayout.cleanLine("圆角统一收到 3pX。"))
        assertEquals("第三章力学平衡·合力为零", OcrLayout.cleanLine("第三章力学平衡・合力为零"))
        assertEquals("图片可以裁剪/标注", OcrLayout.cleanLine("图片可以裁剪∕标注"))
        assertEquals("入口…", OcrLayout.cleanLine("入口..."))
    }

    @Test
    fun plusIconFixedAfterSameRowFragmentsAreMerged() {
        val lines = listOf(
            line("记笔记", 80f, 100f, 300f, 140f),
            line("点右下角十", 80f, 300f, 220f, 330f),
            line("新建草稿，写的时候会自动保存", 240f, 300f, 700f, 330f),
        )
        val out = OcrLayout.process(lines, 1080f, 2400f, "mixed")
        assertTrue(out.contains("点右下角 + 新建草稿"))
    }

    @Test
    fun multiColumnRowsAndTimestampStayOnOwnLines() {
        val lines = listOf(
            line("设置", 60f, 40f, 220f, 84f),
            line("主题", 60f, 300f, 160f, 332f),
            line("蓝白 深色", 420f, 300f, 620f, 332f),
            line("字体大小", 60f, 360f, 220f, 392f),
            line("小 中 大", 420f, 360f, 620f, 392f),
            line("这是一段正常正文，第一行写到右边。", 60f, 500f, 620f, 532f),
            line("今天 12:48", 60f, 548f, 220f, 580f),
            line("灵光一现", 250f, 548f, 380f, 580f),
        )
        val out = OcrLayout.process(lines, 720f, 1600f, "mixed")
        assertTrue(out.contains("主题 蓝白深色"))
        assertTrue(out.contains("字体大小 小中大"))
        assertTrue(out.contains("\n字体大小")) // 多列设置行之间不能粘成一行
        assertTrue(out.lines().any { it == "今天 12:48 灵光一现" })
        assertTrue(out.contains("\n今天 12:48")) // 时间副标题前另起一行
    }

    @Test
    fun bottomRealContentAndLeftNumberAreKept() {
        val lines = listOf(
            line("笔记库", 50f, 40f, 260f, 84f),
            line("04 会议纪要：蓝白主题定稿", 60f, 1380f, 520f, 1415f),
            line("今天定下了蓝白主题。", 60f, 1440f, 460f, 1473f),
            line("今天 12:48 灵光一现", 60f, 1555f, 380f, 1588f),
            line("12", 510f, 1560f, 570f, 1585f), // 居中页码才过滤
        )
        val out = OcrLayout.process(lines, 720f, 1600f, "mixed")
        assertTrue(out.contains("04 会议纪要"))
        assertTrue(out.contains("灵光一现"))
        assertFalse(out.lines().any { it.trim() == "12" })
    }

    @Test
    fun tinyDenseThumbnailTextIsRemovedButNormalAndSingleSmallTextStay() {
        val lines = listOf(
            line("整理笔记", 92f, 31f, 244f, 74f),
            line("编辑图片", 70f, 404f, 166f, 434f),
            line("重新识字", 54f, 505f, 154f, 538f),
            line("截图识别出来的一行行文字", 60f, 844f, 658f, 874f),
            line("接改，改好存入笔记库。", 60f, 893f, 373f, 925f),
            line("已写 31 字", 31f, 1273f, 143f, 1303f),
            // 缩略图块：4 行小字紧挨着
            line("第三章力学平衡", 292f, 180f, 373f, 202f),
            line("第一行公式", 294f, 197f, 439f, 213f),
            line("第二行公式", 293f, 209f, 439f, 227f),
            line("第三行公式", 293f, 223f, 400f, 238f),
            // 孤立的一行小字（不是缩略图块）应保留
            line("小字说明", 300f, 600f, 420f, 616f),
        )
        val out = OcrLayout.dropTinyDenseBlocks(lines, 720f, 1600f).map { it.text }
        assertTrue(out.contains("整理笔记"))
        assertTrue(out.contains("小字说明"))
        assertFalse(out.any { it == "第三章力学平衡" })
        assertFalse(out.any { it.startsWith("第") && it.endsWith("行公式") })
        assertEquals(7, out.size)
    }

}
