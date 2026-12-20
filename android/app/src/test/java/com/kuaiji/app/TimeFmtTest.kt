package com.kuaiji.app

import com.kuaiji.app.util.TimeFmt
import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.LocalDate

class TimeFmtTest {

    private val today = LocalDate.of(2026, 12, 16)

    @Test
    fun todayShowsClock() {
        assertEquals("今天 22:38", TimeFmt.friendly("2026-12-16 22:38:05", today))
    }

    @Test
    fun yesterdayShowsYesterday() {
        assertEquals("昨天 09:12", TimeFmt.friendly("2026-12-15 09:12:00", today))
    }

    @Test
    fun sameYearShowsMonthDay() {
        assertEquals("03-08 07:30", TimeFmt.friendly("2026-03-08 07:30:00", today))
    }

    @Test
    fun otherYearShowsDate() {
        assertEquals("2025-12-15", TimeFmt.friendly("2025-12-15 23:59:59", today))
    }

    @Test
    fun badInputReturnedAsIs() {
        assertEquals("", TimeFmt.friendly("", today))
        assertEquals("不是时间", TimeFmt.friendly("不是时间", today))
    }

    @Test
    fun clockOnly() {
        assertEquals("22:38", TimeFmt.clock("2026-12-16 22:38:05"))
        assertEquals("", TimeFmt.clock(""))
    }
}