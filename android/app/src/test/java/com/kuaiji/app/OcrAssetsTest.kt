package com.kuaiji.app

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** 确认 PP-OCRv4 检测 + PP-OCRv5 识别模型和字典真的打进了安装包，且词表行数能和识别输出对齐。 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class OcrAssetsTest {

    @Test
    fun bundledModelsAndKeysAreValid() {
        val ctx = ApplicationProvider.getApplicationContext<Context>()
        val det = ctx.assets.open("ocr/det.onnx").use { it.readBytes() }
        val rec = ctx.assets.open("ocr/rec.onnx").use { it.readBytes() }
        val keys = ctx.assets.open("ocr/keys.txt").use { it.readBytes().toString(Charsets.UTF_8) }
        assertTrue("det.onnx 太小，可能没打进包", det.size > 4_000_000)
        assertTrue("rec.onnx 太小，可能没打进包", rec.size > 15_000_000)
        val lines = keys.trimEnd('\n').split('\n')
        assertEquals(18383, lines.size)
        assertTrue(lines.all { it.isNotEmpty() })
    }
}