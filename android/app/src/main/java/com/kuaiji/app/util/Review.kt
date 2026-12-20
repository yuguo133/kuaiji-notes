package com.kuaiji.app.util

import com.kuaiji.app.data.Note
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/** 桌面 review.py 的手机版：双池 + 间隔阶梯 1→3→7→21→60→180 天，每天最多翻 3 条。 */
object Review {
    val LADDER = intArrayOf(1, 3, 7, 21, 60, 180)
    const val DAY_LIMIT = 3
    private val fmt = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")

    /** 是否进「复习池」：单篇强制不进/加入 > 标签命中 reviewTags。 */
    fun inReviewPool(n: Note, reviewTags: Set<String>): Boolean = when (n.reviewPick) {
        "out" -> false
        "in" -> true
        else -> n.tags.any { it in reviewTags } || n.category in reviewTags
    }

    /** 是否进「首页一句池」：标签或分类命中 line_tags（默认 诗词/摘抄/灵感）。 */
    fun inLinePool(n: Note, lineTags: Set<String>): Boolean =
        n.category in lineTags || n.tags.any { it in lineTags }

    /** 下次该复习的时间；从没复习过 → 现在就到期。 */
    fun nextDue(n: Note): LocalDateTime {
        val base = try { LocalDateTime.parse(n.reviewAt, fmt) } catch (_: Throwable) { null }
            ?: return LocalDateTime.now().minusSeconds(1)
        // reviewStep 是「已记住的次数」：第 1 次成功后隔 1 天、第 2 次隔 3 天……第 6 次后隔 180 天
        val days = LADDER[(n.reviewStep - 1).coerceIn(0, LADDER.size - 1)].toLong()
        return base.plusDays(days)
    }

    fun isDue(n: Note, now: LocalDateTime = LocalDateTime.now()): Boolean =
        inReviewPool(n, com.kuaiji.app.data.AppSettings.reviewTagSet()) && !nextDue(n).isAfter(now)

    /** 今天要翻的（最多 3 条），最久没翻的优先。 */
    fun dueNotes(notes: List<Note>, reviewTags: Set<String>, now: LocalDateTime = LocalDateTime.now(), limit: Int = DAY_LIMIT): List<Note> =
        notes.filter { inReviewPool(it, reviewTags) }
            .filter { !nextDue(it).isAfter(now) }
            .sortedBy { it.reviewAt.ifBlank { "0" } }
            .take(limit)

    /** 记得：阶梯前进一格；没记住：退回明天（step=0）。 */
    fun advance(n: Note, remembered: Boolean, now: LocalDateTime = LocalDateTime.now()): Pair<String, Int> {
        val ts = now.format(fmt)
        return if (remembered) ts to (n.reviewStep + 1).coerceAtMost(LADDER.size)
        else ts to 0
    }

    /** 今天的「一句」：按日期固定轮换一句 line 池里的笔记句子（诗词笔记取短句）。 */
    fun lineOfDay(notes: List<Note>, lineTags: Set<String>, today: LocalDate = LocalDate.now()): String? {
        val pool = notes.filter { it.body.isNotBlank() && inLinePool(it, lineTags) }
        if (pool.isEmpty()) return null
        val sorted = pool.sortedBy { it.id }
        val pick = sorted[Math.floorMod(today.toEpochDay(), sorted.size.toLong()).toInt()]
        val raw = pick.body.lineSequence().map { it.trim() }.filter { it.isNotEmpty() }.firstOrNull() ?: return null
        return TextUtil.preview(raw, 42)
    }

    /** 「今天」视图：今天新存 + 今天到期/过期未完成。 */
    fun inTodayView(n: Note, today: LocalDate = LocalDate.now()): Boolean {
        val created = n.createdAt.take(10)
        if (created == today.toString()) return true
        if (n.dueAt.isNotBlank() && !n.todoDone) {
            return n.dueAt <= today.toString()
        }
        return false
    }
}
