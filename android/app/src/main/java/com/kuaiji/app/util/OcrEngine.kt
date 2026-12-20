package com.kuaiji.app.util

import android.content.Context
import android.graphics.Bitmap
import com.kuaiji.app.util.ocr.RapidOcrCore
import com.kuaiji.app.util.ocr.RgbImage

/**
 * 截图识字引擎：
 *  原图直接交给内置 PP-OCR 模型（PP-OCRv4 检测 + PP-OCRv5 识别，ONNX Runtime，离线运行）
 *  → OcrLayout 版面整理（去页眉页脚、合并折行、标题/分段）
 *  → 清晰度 + 识别置信度评估（低置信行标「待核对」）
 *
 * 全部离线、全中文/英文混合；阻塞调用，必须在后台线程使用（截屏服务在 HandlerThread，整理页在 Dispatchers.IO）。
 */
object OcrEngine {

    /** 详细识字结果：正文 + 置信等级 + 被过滤行 + 疑似低置信行。 */
    data class Detail(
        val text: String = "",
        val level: String = "high", // high / medium / low
        val filtered: List<String> = emptyList(),
        val lowMarks: List<String> = emptyList(),
        val sharpness: Float = 0f,
    )

    private const val RAPID_LOW_SCORE = 0.75f

    /** 低于该置信度的识别行过滤掉，避免把缩略图/装饰里的噪声认成正文。 */
    private const val MIN_TEXT_SCORE = 0.68f

    /** 纯按钮符号/图标行（如右下角「+」），不是正文。 */
    private const val SYMBOL_CHARS = "+＋-—–×✕✓✔←→‹›<>«»·•|/\\~^*#"

    /** 读文件并整篇识别，返回整理后的文本；失败/没认出返回空串。 */
    fun recognizeFile(context: Context, path: String, lang: String): String =
        recognizeFileDetailed(context, path, lang).text

    fun recognizeFileDetailed(context: Context, path: String, lang: String): Detail {
        val bmp = ImageUtil.decodeFull(path) ?: return Detail()
        return try {
            recognizeDetailed(context, bmp, lang)
        } finally {
            try {
                bmp.recycle()
            } catch (_: Throwable) {
            }
        }
    }

    /**
     * 识别行（含置信度与坐标）；模型不可用/运行失败返回 null。
     * 每次识字临时加载模型、用完立刻 close 释放 native 会话，避免平时常驻几十 MB 内存。
     */
    @Synchronized
    private fun recognizeRapid(context: Context, bitmap: Bitmap): List<com.kuaiji.app.util.ocr.OcrBoxLine>? {
        var core: RapidOcrCore? = null
        return try {
            val w = bitmap.width
            val h = bitmap.height
            if (w <= 0 || h <= 0) return emptyList()
            val app = context.applicationContext
            val det = app.assets.open("ocr/det.onnx").use { it.readBytes() }
            val rec = app.assets.open("ocr/rec.onnx").use { it.readBytes() }
            val keys = app.assets.open("ocr/keys.txt").use { it.readBytes().toString(Charsets.UTF_8) }
            core = RapidOcrCore(det, rec, keys)
            val pixels = IntArray(w * h)
            bitmap.getPixels(pixels, 0, w, 0, 0, w, h)
            val recognized = core.recognize(RgbImage(w, h, pixels)).filter { it.score >= MIN_TEXT_SCORE }
            recognized.filter { line ->
                val text = line.text.trim()
                val symbolOnly = text.length <= 2 && text.all { ch -> ch.isWhitespace() || ch in SYMBOL_CHARS }
                text.isNotBlank() && !symbolOnly
            }
        } catch (_: Throwable) {
            null
        } finally {
            try { core?.close() } catch (_: Throwable) {}
        }
    }

    /** 对一张位图整篇识别 + 版面整理 + 置信度评估。 */
    fun recognizeDetailed(context: Context, bitmap: Bitmap, lang: String): Detail {
        if (bitmap.width <= 0 || bitmap.height <= 0) return Detail()
        val sharp = sharpness(bitmap)
        val rapid = recognizeRapid(context, bitmap).orEmpty()
        if (rapid.isEmpty()) return Detail("", "low", emptyList(), emptyList(), sharp)

        val lines0 = rapid.map {
            OcrLayout.OcrLine(
                text = it.text,
                x0 = it.x0,
                y0 = it.y0,
                x1 = it.x1,
                y1 = it.y1,
            )
        }
        // 先用完整行集识别并去掉缩略图里的密集小字块（此时不能先把矮行删掉，否则整块会被拆散）
        val visibleSet = OcrLayout.dropTinyDenseBlocks(
            lines0, bitmap.width.toFloat(), bitmap.height.toFloat()
        ).toHashSet()
        val pairs = rapid.zip(lines0).filter { it.second in visibleSet }
        // 再过滤顶部/底部被视口或状态栏裁掉一半的行：字高明显偏矮且置信度偏低，会输出整行乱码
        val heights = pairs.map { it.second.h }.sorted()
        val medianH = if (heights.isEmpty()) 1f else heights[heights.size / 2]
        val keptPairs = pairs.filter { (box, line) ->
            !(line.h < medianH * 0.82f && box.score < 0.85f)
        }
        val lines = keptPairs.map { it.second }
        val detailed = OcrLayout.processDetailed(
            lines, bitmap.width.toFloat(), bitmap.height.toFloat(), lang
        )
        val recLow = keptPairs.filter { it.first.score < RAPID_LOW_SCORE }.map { it.first.text }.take(8)
        val lowMarks = (detailed.lowMarks + recLow).map { OcrLayout.cleanLine(it) }
            .filter { it.isNotBlank() }.distinct().take(8)
        val lowRatio = if (detailed.lineCount > 0) lowMarks.size.toFloat() / detailed.lineCount else 0f
        val level = when {
            detailed.lineCount > 0 && detailed.text.isBlank() -> "low"
            lowRatio > 0.45f -> "low"
            lowRatio > 0.20f || sharp < 10f -> "medium"
            else -> "high"
        }
        return Detail(detailed.text, level, detailed.filtered, lowMarks, sharp)
    }

    /** 粗糙清晰度评估（拉普拉斯方差，降采样到 ~200px 计算）：越大越清晰。 */
    fun sharpness(src: Bitmap): Float {
        return try {
            val w = 200
            val h = (src.height * (w.toFloat() / src.width)).toInt().coerceIn(20, 400)
            val small = Bitmap.createScaledBitmap(src, w, h, true)
            val px = IntArray(w * h)
            small.getPixels(px, 0, w, 0, 0, w, h)
            if (small !== src) small.recycle()
            var sum = 0f
            var sumSq = 0f
            var n = 0
            for (y in 1 until h - 1) {
                for (x in 1 until w - 1) {
                    val c = lum(px[y * w + x])
                    val lap = 4 * c - lum(px[(y - 1) * w + x]) - lum(px[(y + 1) * w + x]) -
                        lum(px[y * w + x - 1]) - lum(px[y * w + x + 1])
                    sum += lap; sumSq += lap * lap; n++
                }
            }
            if (n == 0) 0f else {
                val mean = sum / n
                val variance = sumSq / n - mean * mean
                kotlin.math.sqrt(variance.coerceAtLeast(0f))
            }
        } catch (_: Throwable) {
            0f
        }
    }

    private fun lum(c: Int): Float =
        0.299f * ((c shr 16) and 0xFF) + 0.587f * ((c shr 8) and 0xFF) + 0.114f * (c and 0xFF)
}