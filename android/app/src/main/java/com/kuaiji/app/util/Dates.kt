package com.kuaiji.app.util

import java.time.DayOfWeek
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.time.temporal.TemporalAdjusters

/** 模拟桌面 dates.py：从正文里识别「明天 / 下周三 / 3天后 / 12月20日 / 2026-12-31」到期日。 */
object Dates {
    private val fmt = DateTimeFormatter.ofPattern("yyyy-MM-dd")

    data class Found(val at: Int, val date: LocalDate)

    fun parseDue(text: String, today: LocalDate = LocalDate.now()): String {
        val found = ArrayList<Found>()
        Regex("(\\d{4})[-/年](\\d{1,2})[-/月](\\d{1,2})[日号]?").findAll(text).forEach { m ->
            runCatching {
                LocalDate.of(m.groupValues[1].toInt(), m.groupValues[2].toInt(), m.groupValues[3].toInt())
            }.getOrNull()?.let { found.add(Found(m.range.first, it)) }
        }
        Regex("(\\d{1,2})月(\\d{1,2})[日号]").findAll(text).forEach { m ->
            val md = runCatching { LocalDate.of(today.year, m.groupValues[1].toInt(), m.groupValues[2].toInt()) }.getOrNull()
            if (md != null) found.add(Found(m.range.first, if (md.isBefore(today)) md.plusYears(1) else md))
        }
        Regex("(?:大后天|后天|明天|今天|昨天|明日|today|tomorrow)").findAll(text).forEach { m ->
            val d = when (m.value) {
                "大后天" -> today.plusDays(3)
                "后天" -> today.plusDays(2)
                "明天", "明日", "tomorrow" -> today.plusDays(1)
                "昨天" -> today.minusDays(1)
                else -> today
            }
            found.add(Found(m.range.first, d))
        }
        Regex("(?:过|再过)?(\\d{1,3})\\s*(?:天后|天之后|days?\\s*later)").findAll(text).forEach { m ->
            val n = m.groupValues[1].toIntOrNull() ?: return@forEach
            found.add(Found(m.range.first, today.plusDays(n.toLong())))
        }
        Regex("(下下周|下周|本周|这周|周|星期|礼拜)([一二三四五六日天1-7])").findAll(text).forEach { m ->
            val prefix = m.groupValues[1]
            val dow = parseDow(m.groupValues[2]) ?: return@forEach
            val monday = today.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY))
            val d = when (prefix) {
                "下下周" -> monday.plusWeeks(2).plusDays((dow.value - 1).toLong())
                "下周" -> monday.plusWeeks(1).plusDays((dow.value - 1).toLong())
                "本周", "这周" -> monday.plusDays((dow.value - 1).toLong())
                else -> {
                    var cand = monday.plusDays((dow.value - 1).toLong())
                    if (cand.isBefore(today)) cand = cand.plusWeeks(1)
                    cand
                }
            }
            found.add(Found(m.range.first, d))
        }
        if (found.isEmpty()) return ""
        return found.minByOrNull { it.at }!!.date.format(fmt)
    }

    private fun parseDow(s: String): DayOfWeek? = when (s) {
        "一", "1" -> DayOfWeek.MONDAY
        "二", "2" -> DayOfWeek.TUESDAY
        "三", "3" -> DayOfWeek.WEDNESDAY
        "四", "4" -> DayOfWeek.THURSDAY
        "五", "5" -> DayOfWeek.FRIDAY
        "六", "6" -> DayOfWeek.SATURDAY
        "日", "天", "7" -> DayOfWeek.SUNDAY
        else -> null
    }

    fun dueLabel(due: String, today: LocalDate = LocalDate.now()): String {
        if (due.isBlank()) return ""
        val d = try { LocalDate.parse(due, fmt) } catch (_: Throwable) { return due }
        return when {
            d == today -> "今天到期"
            d == today.plusDays(1) -> "明天到期"
            d == today.minusDays(1) -> "昨天到期"
            d.isBefore(today) -> "已过期 ${java.time.temporal.ChronoUnit.DAYS.between(d, today)} 天"
            d.year == today.year -> "${d.monthValue}月${d.dayOfMonth}日到期"
            else -> "$due 到期"
        }
    }
}
