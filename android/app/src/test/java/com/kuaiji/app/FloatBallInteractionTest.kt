package com.kuaiji.app

import android.content.Context
import android.os.SystemClock
import android.view.MotionEvent
import android.view.View
import com.kuaiji.app.floatball.FanBallView
import com.kuaiji.app.floatball.FloatBallService
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import kotlin.math.cos
import kotlin.math.sin

/**
 * 展开态交互回归：
 * - 按空白 / 点球 → 抬手才收起（不再一按下就缩放窗口）；
 * - 按住球拖动 → 球与子界面一起移动，不触发收起；
 * - 点选项 → 正常触发动作。
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w360dp-h800dp-xhdpi")
class FloatBallInteractionTest {

    private val ctx: Context get() = RuntimeEnvironment.getApplication()
    private val density: Float get() = ctx.resources.displayMetrics.density
    private val screenW = 1080
    private val screenH = 2400

    private fun newExpandedView(): FanBallView {
        val v = FanBallView(ctx)
        v.measure(
            View.MeasureSpec.makeMeasureSpec(screenW, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(screenH, View.MeasureSpec.EXACTLY),
        )
        v.layout(0, 0, screenW, screenH)
        val angles = FloatBallService.fanAngles(up = true, nearLeft = false, nearRight = false)
        v.setExpanded(
            cx = 540f, cy = 1600f,
            anglesDeg = angles,
            dist = 106f * density,
            itemRadius = 22f * density,
        )
        return v
    }

    private fun ev(action: Int, x: Float, y: Float, down: Long = SystemClock.uptimeMillis()): MotionEvent =
        MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, x, y, 0)

    private fun touch(v: FanBallView, action: Int, x: Float, y: Float, down: Long = SystemClock.uptimeMillis()) {
        val e = ev(action, x, y, down)
        v.dispatchTouchEvent(e)
        e.recycle()
    }

    @Test
    fun tapBlank_collapsesOnlyOnUp() {
        val v = newExpandedView()
        var collapsed = 0
        v.onCollapse = { collapsed++ }
        val t = SystemClock.uptimeMillis()
        touch(v, MotionEvent.ACTION_DOWN, 60f, 60f, t)
        assertEquals("按下空白处不应立刻收起（否则会边按边缩窗口）", 0, collapsed)
        touch(v, MotionEvent.ACTION_UP, 60f, 60f, t)
        assertEquals(1, collapsed)
    }

    @Test
    fun tapBall_collapsesOnUpNotOnDown() {
        val v = newExpandedView()
        var collapsed = 0
        v.onCollapse = { collapsed++ }
        val t = SystemClock.uptimeMillis()
        touch(v, MotionEvent.ACTION_DOWN, 540f, 1600f, t)
        assertEquals(0, collapsed)
        touch(v, MotionEvent.ACTION_UP, 540f, 1600f, t)
        assertEquals(1, collapsed)
    }

    @Test
    fun dragBallInExpanded_movesBallAndFanTogether_noCollapse() {
        val v = newExpandedView()
        var collapsed = 0
        var dragStart = 0
        var dragEnd = 0
        var lastDx = 0
        var lastDy = 0
        var action = ""
        v.onCollapse = { collapsed++ }
        v.onDragStart = { dragStart++ }
        v.onDrag = { dx, dy ->
            lastDx = dx; lastDy = dy
            // 模拟 Service.moveBall：球心变了就把扇形选项一起重排到新球心周围
            val cx = 540f + dx
            val cy = 1600f + dy
            val angles = FloatBallService.fanAnglesAt(cx, cy, screenW, screenH, 130f * density)
            v.updateExpandedBall(cx, cy, angles)
        }
        v.onDragEnd = { dragEnd++ }
        v.onAction = { action = it }
        val t = SystemClock.uptimeMillis()
        touch(v, MotionEvent.ACTION_DOWN, 540f, 1600f, t)
        touch(v, MotionEvent.ACTION_MOVE, 590f, 1540f, t)
        touch(v, MotionEvent.ACTION_MOVE, 640f, 1480f, t)
        touch(v, MotionEvent.ACTION_UP, 640f, 1480f, t)
        assertEquals("拖动过程中不应触发收起", 0, collapsed)
        assertEquals(1, dragStart)
        assertEquals(1, dragEnd)
        assertEquals(100, lastDx)
        assertEquals(-120, lastDy)

        // 子界面跟着球走到新位置：点新球心 → 收起；点新扇形上的「笔记库」→ 触发动作
        val t2 = SystemClock.uptimeMillis()
        touch(v, MotionEvent.ACTION_DOWN, 640f, 1480f, t2)
        touch(v, MotionEvent.ACTION_UP, 640f, 1480f, t2)
        assertEquals(1, collapsed)

        val angles = FloatBallService.fanAnglesAt(640f, 1480f, screenW, screenH, 130f * density)
        val a = Math.toRadians(angles[2].toDouble())
        val ix = 640f + (cos(a) * 106f * density).toFloat()
        val iy = 1480f + (sin(a) * 106f * density).toFloat()
        val t3 = SystemClock.uptimeMillis()
        touch(v, MotionEvent.ACTION_DOWN, ix, iy, t3)
        touch(v, MotionEvent.ACTION_UP, ix, iy, t3)
        assertEquals("library", action)
    }

    @Test
    fun dragBall_updatesFanAnglesAsItMoves() {
        // 拖动到下半屏靠右时，扇形仍按屏幕从左到右 1→5 且朝左上内侧展开
        val angles = FloatBallService.fanAnglesAt(1000f, 1700f, screenW, screenH, 130f * density)
        val xs = angles.map { cos(Math.toRadians(it.toDouble())) }
        val ys = angles.map { sin(Math.toRadians(it.toDouble())) }
        for (i in 1 until xs.size) assertTrue(xs[i] >= xs[i - 1] - 1e-4)
        assertTrue(ys.all { it < 0f })
        assertTrue(xs.all { it <= 1e-4f })
    }

    @Test
    fun tapItem_stillTriggersAction() {
        val v = newExpandedView()
        var action = ""
        v.onAction = { action = it }
        val angles = FloatBallService.fanAngles(up = true, nearLeft = false, nearRight = false)
        val a = Math.toRadians(angles[2].toDouble())
        val ix = 540f + (cos(a) * 106f * density).toFloat()
        val iy = 1600f + (sin(a) * 106f * density).toFloat()
        val t = SystemClock.uptimeMillis()
        touch(v, MotionEvent.ACTION_DOWN, ix, iy, t)
        touch(v, MotionEvent.ACTION_UP, ix, iy, t)
        assertEquals("library", action)
        assertTrue(v.expanded)
    }
}
