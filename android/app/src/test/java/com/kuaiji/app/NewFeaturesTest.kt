package com.kuaiji.app

import com.kuaiji.app.data.Note
import com.kuaiji.app.util.Dates
import com.kuaiji.app.util.Related
import com.kuaiji.app.util.Review
import com.kuaiji.app.util.Summary
import com.kuaiji.app.util.Translate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import java.time.LocalDateTime

/** 1.1.0 新增纯逻辑：日期识别、复习阶梯、首页一句、反思总结、相关笔记。 */
class NewFeaturesTest {

    private val today: LocalDate = LocalDate.of(2026, 12, 17) // 周四

    @Test
    fun dates_relativeAndAbsolute() {
        assertEquals("2026-12-18", Dates.parseDue("明天交作业", today))
        assertEquals("2026-12-19", Dates.parseDue("后天去看展", today))
        assertEquals("2026-12-20", Dates.parseDue("3天后回访", today))
        assertEquals("2026-12-20", Dates.parseDue("12月20日考试", today))
        assertEquals("2027-01-05", Dates.parseDue("2027-01-05 之前完成", today))
        assertEquals("2026-12-23", Dates.parseDue("下周三开会", today)) // 下周一 12-21 → 周三 12-23
        assertEquals("2026-12-19", Dates.parseDue("周六爬山", today))
        assertEquals("", Dates.parseDue("没有日期的普通笔记", today))
        assertTrue(Dates.dueLabel("2026-12-17", today).contains("今天"))
        assertTrue(Dates.dueLabel("2026-12-15", today).contains("过期"))
    }

    @Test
    fun review_ladder_oneThreeSevenDays() {
        val base = LocalDateTime.of(2026, 12, 17, 9, 0, 0)
        var n = Note(id = 1, body = "复盘", tags = listOf("学习"))
        assertTrue(Review.inReviewPool(n, setOf("学习")))
        assertFalse(Review.inReviewPool(n.copy(reviewPick = "out"), setOf("学习")))
        assertTrue(Review.inReviewPool(n.copy(tags = emptyList(), reviewPick = "in"), setOf("学习")))

        // 第一次记得 → 隔 1 天
        val (at1, step1) = Review.advance(n, true, base)
        n = n.copy(reviewAt = at1, reviewStep = step1)
        assertEquals("2026-12-18T09:00", Review.nextDue(n).toString())
        assertTrue(Review.isDue(n, LocalDateTime.of(2026, 12, 18, 9, 0, 1)))
        assertFalse(Review.isDue(n, LocalDateTime.of(2026, 12, 17, 20, 0)))

        // 第二次记得 → 上次+3 天
        val base2 = LocalDateTime.of(2026, 12, 18, 9, 0, 1)
        val (at2, step2) = Review.advance(n, true, base2)
        n = n.copy(reviewAt = at2, reviewStep = step2)
        assertEquals("2026-12-21T09:00:01", Review.nextDue(n).toString())

        // 第 7 次封顶 180 天
        n = n.copy(reviewStep = 99)
        assertEquals(180L, java.time.Duration.between(
            LocalDateTime.parse(n.reviewAt, java.time.format.DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")),
            Review.nextDue(n),
        ).toDays())

        // 没记住 → 退回第 0 阶，1 天后再来
        val (at3, step3) = Review.advance(n.copy(reviewStep = 3), false, base2)
        assertEquals(0, step3)
        assertEquals("2026-12-19T09:00:01", Review.nextDue(n.copy(reviewAt = at3, reviewStep = step3)).toString())
    }

    @Test
    fun review_dueNotesCapsAtThreeOldestFirst() {
        val old = "2026-01-01 08:00:00"
        val notes = (1..5).map { i ->
            Note(id = i.toLong(), title = "n$i", body = "内容 $i", tags = listOf("学习"), reviewAt = old, reviewStep = 0)
        }
        val due = Review.dueNotes(notes, setOf("学习"), LocalDateTime.of(2026, 12, 17, 12, 0), 3)
        assertEquals(3, due.size)
        assertEquals(listOf(1L, 2L, 3L), due.map { it.id })
    }

    @Test
    fun lineOfDay_picksFromLinePoolAndCutsShort() {
        val notes = listOf(
            Note(id = 1, body = "今天做实验，结果不错。", tags = listOf("学习"), category = "学习"),
            Note(id = 2, body = "行到水穷处，坐看云起时。\n后面还有一段注释不应该出现在首页", tags = listOf("诗词")),
        )
        val line = Review.lineOfDay(notes, setOf("诗词"), today)
        assertNotNull(line)
        assertTrue(line!!.startsWith("行到水穷处"))
        assertFalse(line.contains("后面"))
        // 学习笔记不在「诗词/摘抄/灵感」池里 → 不会当鸡汤
        val onlyStudy = Review.lineOfDay(notes.take(1), setOf("诗词"), today)
        assertEquals(null, onlyStudy)
    }

    @Test
    fun summary_extractsResultReasonNextAndMarksInferred() {
        val body = "复盘：今天完成了第三章练习。因为提前整理了错题，速度比上次快。下次先复习公式再做综合题。"
        val lines = Summary.summarize(body)
        assertEquals(3, lines.size)
        assertFalse(lines.first { it.label == "结果" }.inferred)
        assertFalse(lines.first { it.label == "原因" }.inferred)
        assertFalse(lines.first { it.label == "下次" }.inferred)

        val bare = Summary.summarize("今天去了图书馆，看到一本很有意思的书。")
        assertEquals(3, bare.size)
        assertTrue(bare.first { it.label == "原因" }.inferred)
        assertTrue(Summary.copyText(bare).contains("结果: "))
    }

    @Test
    fun related_findsSharedKeywordsAndSameTag() {
        val a = Note(id = 1, title = "高数复习", body = "泰勒展开和极限计算", tags = listOf("学习"))
        val b = Note(id = 2, title = "高数错题", body = "极限计算里泰勒展开用错阶数", tags = listOf("学习"))
        val c = Note(id = 3, title = "晚饭", body = "吃了牛肉面", tags = listOf("生活"))
        val rel = Related.find(a, listOf(a, b, c))
        assertEquals(1, rel.size)
        assertEquals(2L, rel[0].note.id)
        assertTrue(rel[0].reason.contains("同标签"))
        assertTrue(Related.tokens("Taylor 展开").contains("taylor"))
    }

    @Test
    fun translate_hashAndLanguageDetect() {
        assertEquals(Translate.hash("你好"), Translate.hash("你好"))
        assertTrue(Translate.hash("你好") != Translate.hash("你好！"))
        assertTrue(Translate.isChinese("今天天气不错"))
        assertFalse(Translate.isChinese("Hello world"))
    }
}