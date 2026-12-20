package com.kuaiji.app.util

import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/** 时间显示：跟桌面版一样「今天 22:38 / 昨天 09:12 / 12-15 22:38 / 2025-12-15」。 */
object TimeFmt {
    private val fmt = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")
    private val outClock = DateTimeFormatter.ofPattern("HH:mm")
    private val outMd = DateTimeFormatter.ofPattern("MM-dd HH:mm")

    /** 把库里存的 "yyyy-MM-dd HH:mm:ss" 变成好读的短时间；解析不了就原样返回。 */
    fun friendly(raw: String, today: LocalDate = LocalDate.now()): String {
        val dt = parse(raw) ?: return raw
        val d = dt.toLocalDate()
        return when {
            d == today -> "今天 " + dt.format(outClock)
            d == today.minusDays(1) -> "昨天 " + dt.format(outClock)
            d.year == today.year -> dt.format(outMd)
            else -> d.toString()
        }
    }

    /** 只要 "HH:mm"。 */
    fun clock(raw: String): String = parse(raw)?.format(outClock) ?: ""

    /** 现在几点 "HH:mm"（草稿自动保存的时间戳）。 */
    fun clockNow(): String = LocalDateTime.now().format(outClock)

    private fun parse(raw: String): LocalDateTime? =
        try {
            LocalDateTime.parse(raw.trim(), fmt)
        } catch (_: Throwable) {
            null
        }
}