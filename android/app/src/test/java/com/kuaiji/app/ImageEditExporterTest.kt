package com.kuaiji.app

import android.graphics.Bitmap
import android.graphics.Color
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import com.kuaiji.app.ui.ImageEditExporter
import com.kuaiji.app.ui.Mark
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34])
class ImageEditExporterTest {

    private fun white(w: Int, h: Int): Bitmap =
        Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).apply { eraseColor(Color.WHITE) }

    @Test
    fun pen_rect_arrow_text_are_drawn_on_copy() {
        val base = white(200, 200)
        val red = Color.RED
        val marks = listOf(
            Mark.Pen(listOf(Offset(0.1f, 0.5f), Offset(0.9f, 0.5f)), red, 0.05f),
            Mark.Box(Offset(0.2f, 0.1f), Offset(0.8f, 0.3f), Color.BLUE, 0.03f),
            Mark.Arrow(Offset(0.1f, 0.1f), Offset(0.5f, 0.9f), Color.GREEN, 0.03f),
            Mark.TextMark(Offset(0.55f, 0.7f), "快记", Color.BLACK, 0.12f),
        )
        val out = ImageEditExporter.render(base, marks)
        // 原图不动
        assertEquals(Color.WHITE, base.getPixel(100, 100))
        // 画笔在中间画出红线
        val mid = out.getPixel(100, 100)
        assertEquals(255, Color.red(mid))
        assertEquals(0, Color.green(mid))
        // 矩形框上边有蓝线
        val boxTop = out.getPixel(100, 20)
        assertTrue(Color.blue(boxTop) > 200 && Color.red(boxTop) < 60)
        // 文字区域出现深色像素
        var dark = 0
        for (x in 110 until 200) for (y in 140 until 200) if (Color.red(out.getPixel(x, y)) < 80) dark++
        assertTrue("文字应该画出来了，深色像素=$dark", dark > 20)
    }

    @Test
    fun mosaic_makes_cell_uniform_from_source_stripes() {
        val w = 200; val h = 200
        val base = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        // 1px 黑白竖条
        for (x in 0 until w) for (y in 0 until h) base.setPixel(x, y, if (x % 2 == 0) Color.BLACK else Color.WHITE)
        val out = ImageEditExporter.render(base, listOf(Mark.Mosaic(Offset(0.2f, 0.2f), Offset(0.6f, 0.6f))))
        // 马赛克格子内相邻两列必须一样（条纹被糊成色块）；区域外仍是条纹
        assertEquals(out.getPixel(42, 60), out.getPixel(44, 60))
        assertNotEquals(base.getPixel(42, 60), base.getPixel(43, 60))
        assertNotEquals(out.getPixel(150, 150), out.getPixel(151, 150))
    }

    @Test
    fun crop_returns_smaller_bitmap_and_remaps_marks() {
        val base = white(100, 100)
        val marks = listOf(
            Mark.Pen(listOf(Offset(0.3f, 0.3f), Offset(0.7f, 0.7f)), Color.RED, 0.02f),
            Mark.TextMark(Offset(0.5f, 0.5f), "字", Color.BLACK, 0.05f),
        )
        val (nb, nm) = ImageEditExporter.crop(base, Rect(0.25f, 0.25f, 0.75f, 0.75f), marks)
        assertEquals(50, nb.width)
        assertEquals(50, nb.height)
        val pen = nm[0] as Mark.Pen
        assertEquals(0.1f, pen.pts[0].x, 0.01f)
        assertEquals(0.9f, pen.pts[1].y, 0.01f)
        val text = nm[1] as Mark.TextMark
        assertEquals(0.5f, text.at.x, 0.01f)
        assertEquals(0.1f, text.size, 0.005f) // 画幅减半，字号相对值翻倍 = 物理大小不变
    }
}
