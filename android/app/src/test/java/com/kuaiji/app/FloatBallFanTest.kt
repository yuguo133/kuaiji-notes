package com.kuaiji.app

import com.kuaiji.app.data.AppSettings
import com.kuaiji.app.floatball.FloatBallService
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.cos
import kotlin.math.sin

/** 悬浮球扇形角度 / 位置夹取 / 透明度迁移：所有位置都按屏幕从左到右对应 items 顺序，且朝内侧展开。 */
class FloatBallFanTest {

    private val cases = listOf(
        Triple(true, false, false) to "下半屏居中（朝上展开）",
        Triple(true, true, false) to "下半屏靠左（朝右上展开）",
        Triple(true, false, true) to "下半屏靠右（朝左上展开）",
        Triple(false, false, false) to "上半屏居中（朝下展开）",
        Triple(false, true, false) to "上半屏靠左（朝右下展开）",
        Triple(false, false, true) to "上半屏靠右（朝左下展开）",
    )

    @Test
    fun fanOrderAlwaysLeftToRight() {
        for ((pos, label) in cases) {
            val (up, nearLeft, nearRight) = pos
            val angles = FloatBallService.fanAngles(up, nearLeft, nearRight)
            assertEquals("$label 应有 5 个选项", 5, angles.size)
            val xs = angles.map { cos(Math.toRadians(it.toDouble())) }
            for (i in 1 until xs.size) {
                assertTrue(
                    "$label：第 ${i + 1} 个在屏幕上的 x 应不小于前一个（角度=${angles[i - 1]},${angles[i]}）",
                    xs[i] >= xs[i - 1] - 1e-4
                )
            }
            val ys = angles.map { sin(Math.toRadians(it.toDouble())) }
            if (up) assertTrue("$label 应朝上展开", ys.all { it < 0f })
            else assertTrue("$label 应朝下展开", ys.all { it > 0f })
            if (nearLeft) assertTrue("$label 靠左时扇面应朝右内侧", xs.all { it >= -1e-4f })
            if (nearRight) assertTrue("$label 靠右时扇面应朝左内侧", xs.all { it <= 1e-4f })
        }
    }

    @Test
    fun fanAnglesAt_matchesScreenPositionRules() {
        val w = 1080
        val h = 2400
        val edge = 360f
        // 下半屏居中 → 朝上展开
        assertEquals(
            FloatBallService.fanAngles(up = true, nearLeft = false, nearRight = false),
            FloatBallService.fanAnglesAt(w / 2f, 1700f, w, h, edge)
        )
        // 下半屏靠左 / 靠右
        assertEquals(
            FloatBallService.fanAngles(up = true, nearLeft = true, nearRight = false),
            FloatBallService.fanAnglesAt(100f, 1700f, w, h, edge)
        )
        assertEquals(
            FloatBallService.fanAngles(up = true, nearLeft = false, nearRight = true),
            FloatBallService.fanAnglesAt(1000f, 1700f, w, h, edge)
        )
        // 上半屏居中 → 朝下展开
        assertEquals(
            FloatBallService.fanAngles(up = false, nearLeft = false, nearRight = false),
            FloatBallService.fanAnglesAt(w / 2f, 500f, w, h, edge)
        )
        // 上半屏靠左 / 靠右
        assertEquals(
            FloatBallService.fanAngles(up = false, nearLeft = true, nearRight = false),
            FloatBallService.fanAnglesAt(120f, 500f, w, h, edge)
        )
        assertEquals(
            FloatBallService.fanAngles(up = false, nearLeft = false, nearRight = true),
            FloatBallService.fanAnglesAt(960f, 500f, w, h, edge)
        )
    }

    @Test
    fun ballPosition_clampedInsideScreen() {
        assertEquals(0, FloatBallService.clampBallX(-80, 1080, 192))
        assertEquals(888, FloatBallService.clampBallX(2000, 1080, 192))
        assertEquals(500, FloatBallService.clampBallX(500, 1080, 192))
        assertEquals(0, FloatBallService.clampBallY(-10, 2400, 192))
        assertEquals(2208, FloatBallService.clampBallY(9999, 2400, 192))
        // 小屏上球比屏幕还大时也返回 0，不崩
        assertEquals(0, FloatBallService.clampBallX(10, 100, 200))
    }

    @Test
    fun floatOpacity_defaultsTranslucent_andMigratesLegacy100() {
        assertEquals(70, AppSettings.DEFAULT_FLOAT_OPACITY)
        // 全新安装：默认 70%，不再是实心 100%
        assertEquals(70, AppSettings.resolveFloatOpacity(savedV2 = -1, legacy = -1))
        // 旧版默认 100% 一次性迁移到 70%
        assertEquals(70, AppSettings.resolveFloatOpacity(savedV2 = -1, legacy = 100))
        // 旧版自定义过 60% 的用户保留原选择
        assertEquals(60, AppSettings.resolveFloatOpacity(savedV2 = -1, legacy = 60))
        // v2 已保存则永远以 v2 为准，并夹到 30..100
        assertEquals(85, AppSettings.resolveFloatOpacity(savedV2 = 85, legacy = 100))
        assertEquals(100, AppSettings.resolveFloatOpacity(savedV2 = 100, legacy = -1))
        assertEquals(30, AppSettings.resolveFloatOpacity(savedV2 = 10, legacy = -1))
    }
}