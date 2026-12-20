package com.kuaiji.app.util.ocr

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import ai.onnxruntime.TensorInfo
import java.nio.FloatBuffer
import kotlin.math.ceil
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

/**
 * 纯 Kotlin + ONNX Runtime 的 PP-OCRv4 中文/英文离线识字核心（不依赖 Android API，可在 JVM 上直接测试）。
 *
 * 流程和桌面版 RapidOCR 对齐：
 *  1. 检测：ch_PP-OCRv4_det（输入 BGR、归一化 [-1,1]）→ DB 概率图 → 2x2 膨胀 → 连通域 → 矩形框扩展（unclip 1.6）
 *  2. 识别：逐行裁图 → ch_PP-OCRv4_rec（高 48，按比例缩放，最小宽 320，批量最多 6 行）→ CTC 贪心解码
 *  3. 输出每行文字、识别置信度和原图坐标框
 *
 * 说明：模型输入通道顺序和 PaddleOCR 一致，是 BGR（Bitmap 取出的 int 里依次取 B/G/R）。
 */
class RgbImage(val width: Int, val height: Int, val pixels: IntArray)

data class OcrBoxLine(
    val text: String,
    val score: Float,
    val x0: Float,
    val y0: Float,
    val x1: Float,
    val y1: Float,
)

class RapidOcrCore(
    detModel: ByteArray,
    recModel: ByteArray,
    keysText: String,
) : AutoCloseable {

    private val env: OrtEnvironment = OrtEnvironment.getEnvironment()
    private val detSession: OrtSession
    private val recSession: OrtSession
    private val vocab: List<String>

    init {
        val threads = Runtime.getRuntime().availableProcessors().coerceIn(2, 4)
        val detOpts = newOptions(threads)
        val recOpts = newOptions(threads)
        try {
            detSession = env.createSession(detModel, detOpts)
            recSession = env.createSession(recModel, recOpts)
        } catch (t: Throwable) {
            try { detOpts.close() } catch (_: Throwable) {}
            try { recOpts.close() } catch (_: Throwable) {}
            throw t
        }
        val chars = ArrayList<String>()
        var start = 0
        // 字典按行保存；最后一行空行只是文件结尾换行，不是词表字符
        val text = keysText.removeSuffix("\n")
        var idx = 0
        while (idx <= text.length) {
            if (idx == text.length || text[idx] == '\n') {
                var end = idx
                if (idx > start && text[end - 1] == '\r') end -= 1
                chars.add(text.substring(start, end))
                start = idx + 1
            }
            idx++
        }
        vocab = chars
    }

    private fun newOptions(threads: Int): OrtSession.SessionOptions =
        OrtSession.SessionOptions().apply {
            setIntraOpNumThreads(threads)
            setInterOpNumThreads(1)
            setOptimizationLevel(OrtSession.SessionOptions.OptLevel.ALL_OPT)
            // 手机内存优先：不长期保留 CPU arena，避免一次识字后内存一直涨
            setCPUArenaAllocator(false)
        }

    @Synchronized
    fun recognize(image: RgbImage): List<OcrBoxLine> {
        if (image.width <= 0 || image.height <= 0 || image.pixels.size < image.width * image.height) return emptyList()
        val boxes = detect(image)
        if (boxes.isEmpty()) return emptyList()
        return recognizeBoxes(image, boxes)
    }

    // ------------------------------------------------------------ 检测

    private data class Box(val left: Int, val top: Int, val right: Int, val bottom: Int, val score: Float)

    private fun detDims(w: Int, h: Int): Pair<Int, Int> {
        val minSide = min(w, h)
        val maxSide = max(w, h)
        if (minSide <= 0 || maxSide <= 0) return 32 to 32
        var scale = 1f
        if (minSide < 736) scale = 736f / minSide
        var rw = (w * scale).roundToInt()
        var rh = (h * scale).roundToInt()
        val maxAfter = max(rw, rh)
        if (maxAfter > 1600) {
            val down = 1600f / maxAfter
            rw = (rw * down).roundToInt()
            rh = (rh * down).roundToInt()
        }
        rw = max(32, (rw / 32f).roundToInt() * 32)
        rh = max(32, (rh / 32f).roundToInt() * 32)
        return rw to rh
    }

    private fun detect(image: RgbImage): List<Box> {
        val w = image.width
        val h = image.height
        val (rw, rh) = detDims(w, h)
        val resized = resizeArgb(image.pixels, w, h, rw, rh)

        val area = rw * rh
        val data = FloatArray(3 * area)
        for (i in 0 until area) {
            val c = resized[i]
            data[i] = ((c and 0xFF) / 127.5f) - 1f
            data[area + i] = (((c shr 8) and 0xFF) / 127.5f) - 1f
            data[2 * area + i] = (((c shr 16) and 0xFF) / 127.5f) - 1f
        }

        val outBoxes = ArrayList<Box>()
        var inputTensor: OnnxTensor? = null
        var result: OrtSession.Result? = null
        try {
            inputTensor = OnnxTensor.createTensor(
                env, FloatBuffer.wrap(data),
                longArrayOf(1, 3, rh.toLong(), rw.toLong())
            )
            result = detSession.run(mapOf("x" to inputTensor))
            val outTensor = result.get(0) as OnnxTensor
            val shape = (outTensor.info as TensorInfo).shape
            val ph = shape[2].toInt()
            val pw = shape[3].toInt()
            val buf = outTensor.floatBuffer
            extractDetBoxes(buf, pw, ph, w, h, outBoxes)
        } finally {
            try { result?.close() } catch (_: Throwable) {}
            try { inputTensor?.close() } catch (_: Throwable) {}
        }
        return outBoxes
    }

    private fun extractDetBoxes(
        buf: FloatBuffer, pw: Int, ph: Int, origW: Int, origH: Int, out: MutableList<Box>,
    ) {
        val n = pw * ph
        val thresh = 0.3f
        val src = BooleanArray(n)
        for (i in 0 until n) src[i] = buf.get(i) > thresh
        // 2x2 膨胀：把同一行相邻的笔画粘连起来，避免每个字变成一个框
        val mask = BooleanArray(n)
        for (y in 0 until ph) {
            val y2 = min(y + 1, ph - 1)
            val row = y * pw
            val row2 = y2 * pw
            for (x in 0 until pw) {
                val x2 = min(x + 1, pw - 1)
                val i = row + x
                mask[i] = src[i] || src[row + x2] || src[row2 + x] || src[row2 + x2]
            }
        }

        val queue = IntArray(n)
        val sx = origW.toFloat() / pw
        val sy = origH.toFloat() / ph
        for (y0 in 0 until ph) {
            val row0 = y0 * pw
            for (x0 in 0 until pw) {
                val start = row0 + x0
                if (!mask[start]) continue
                var head = 0
                var tail = 0
                queue[tail++] = start
                mask[start] = false
                var minX = x0
                var maxX = x0
                var minY = y0
                var maxY = y0
                var count = 0
                var probSum = 0f
                while (head < tail) {
                    val k = queue[head++]
                    val ky = k / pw
                    val kx = k - ky * pw
                    probSum += buf.get(k)
                    count++
                    if (kx < minX) minX = kx
                    if (kx > maxX) maxX = kx
                    if (ky < minY) minY = ky
                    if (ky > maxY) maxY = ky
                    val ya = max(0, ky - 1)
                    val yb = min(ph - 1, ky + 1)
                    val xa = max(0, kx - 1)
                    val xb = min(pw - 1, kx + 1)
                    for (ny in ya..yb) {
                        val nrow = ny * pw
                        for (nx in xa..xb) {
                            val nk = nrow + nx
                            if (mask[nk]) {
                                mask[nk] = false
                                queue[tail++] = nk
                            }
                        }
                    }
                }
                val bw = (maxX - minX + 1).toFloat()
                val bh = (maxY - minY + 1).toFloat()
                if (bw <= 3f || bh <= 3f) continue
                val score = if (count > 0) probSum / count else 0f
                if (score < 0.5f) continue

                // DBNet unclip：按面积/周长比例向外扩一圈，把被缩小的行框还原到真实文字边缘
                val dist = bw * bh * UNCLIP_RATIO / (2f * (bw + bh))
                val left = floor((minX - dist) * sx).toInt().coerceIn(0, origW - 1)
                val top = floor((minY - dist) * sy).toInt().coerceIn(0, origH - 1)
                val right = ceil((maxX + 1 + dist) * sx).toInt().coerceIn(left + 1, origW)
                val bottom = ceil((maxY + 1 + dist) * sy).toInt().coerceIn(top + 1, origH)
                if (right - left < 6 || bottom - top < 4) continue
                out.add(Box(left, top, right, bottom, score))
            }
        }
        out.sortWith(compareBy<Box> { it.top }.thenBy { it.left })
    }

    // ------------------------------------------------------------ 识别

    private fun recognizeBoxes(image: RgbImage, boxes: List<Box>): List<OcrBoxLine> {
        val w = image.width
        val h = image.height
        val n = boxes.size
        val order = (0 until n).sortedBy { i ->
            val b = boxes[i]
            (b.right - b.left).toFloat() / max(1, b.bottom - b.top).toFloat()
        }
        val texts = arrayOfNulls<String>(n)
        val scores = FloatArray(n)
        // PP-OCRv5 对同批不同宽度的零填充较敏感：批内 padding 过多会偶发漏字，逐行识别最稳且耗时接近
        val batchSize = 1
        var start = 0
        while (start < n) {
            val end = min(n, start + batchSize)
            val batch = order.subList(start, end)
            var maxRatio = 320f / 48f
            for (idx in batch) {
                val b = boxes[idx]
                val ratio = (b.right - b.left).toFloat() / max(1, b.bottom - b.top).toFloat()
                if (ratio > maxRatio) maxRatio = ratio
            }
            // 和 PaddleOCR 一致：整批按最大宽高比补零成同一宽度
            val imgW = max(1, (48f * maxRatio).toInt())
            val bsz = batch.size
            val plane = 48 * imgW
            val data = FloatArray(bsz * 3 * plane)
            val cropWH = ArrayList<Pair<Int, Int>>(bsz)
            for ((bi, idx) in batch.withIndex()) {
                val b = boxes[idx]
                val cw = b.right - b.left
                val ch = b.bottom - b.top
                val ratio = cw.toFloat() / max(1, ch).toFloat()
                val resizedW = min(imgW, max(1, ceil(48f * ratio).toInt()))
                cropWH.add(resizedW to 48)
                val crop = cropArgb(image.pixels, w, h, b.left, b.top, cw, ch)
                val small = resizeArgb(crop, cw, ch, resizedW, 48)
                val base = bi * 3 * plane
                for (yy in 0 until 48) {
                    val rowOff = base + yy * imgW
                    val srow = yy * resizedW
                    for (xx in 0 until resizedW) {
                        val c = small[srow + xx]
                        val off = rowOff + xx
                        data[off] = ((c and 0xFF) / 127.5f) - 1f
                        data[off + plane] = (((c shr 8) and 0xFF) / 127.5f) - 1f
                        data[off + 2 * plane] = (((c shr 16) and 0xFF) / 127.5f) - 1f
                    }
                }
            }

            var tensor: OnnxTensor? = null
            var res: OrtSession.Result? = null
            try {
                tensor = OnnxTensor.createTensor(
                    env, FloatBuffer.wrap(data),
                    longArrayOf(bsz.toLong(), 3, 48, imgW.toLong())
                )
                res = recSession.run(mapOf("x" to tensor))
                val out = res.get(0) as OnnxTensor
                val shape = (out.info as TensorInfo).shape
                val steps = shape[1].toInt()
                val classes = shape[2].toInt()
                val buf = out.floatBuffer
                for (bi in 0 until bsz) {
                    val decoded = decodeCtc(buf, bi, steps, classes)
                    texts[batch[bi]] = decoded.first
                    scores[batch[bi]] = decoded.second
                }
            } finally {
                try { res?.close() } catch (_: Throwable) {}
                try { tensor?.close() } catch (_: Throwable) {}
            }
            start = end
        }

        val out = ArrayList<OcrBoxLine>()
        for (i in 0 until n) {
            val t = texts[i] ?: continue
            val s = scores[i]
            if (t.isBlank() || s < TEXT_SCORE_MIN) continue
            val b = boxes[i]
            out.add(OcrBoxLine(t, s, b.left.toFloat(), b.top.toFloat(), b.right.toFloat(), b.bottom.toFloat()))
        }
        return out
    }

    private fun decodeCtc(buf: FloatBuffer, batchIdx: Int, steps: Int, classes: Int): Pair<String, Float> {
        val sb = StringBuilder()
        var sum = 0f
        var count = 0
        var prev = -1
        var base = batchIdx * steps * classes
        for (t in 0 until steps) {
            var bestId = 0
            var bestProb = Float.NEGATIVE_INFINITY
            for (c in 0 until classes) {
                val v = buf.get(base + c)
                if (v > bestProb) {
                    bestProb = v
                    bestId = c
                }
            }
            base += classes
            if (bestId != prev && bestId != 0) {
                // 词表：0=blank，1..vocab.size=字，vocab.size+1=空格
                val char = if (bestId - 1 < vocab.size) vocab[bestId - 1] else " "
                sb.append(char)
                sum += bestProb
                count++
            }
            prev = bestId
        }
        return sb.toString() to (if (count > 0) sum / count else 0f)
    }

    // ------------------------------------------------------------ 位图工具

    private fun cropArgb(src: IntArray, sw: Int, sh: Int, x: Int, y: Int, cw: Int, ch: Int): IntArray {
        val out = IntArray(cw * ch)
        val x0 = x.coerceIn(0, sw - 1)
        val y0 = y.coerceIn(0, sh - 1)
        val w = min(cw, sw - x0)
        val h = min(ch, sh - y0)
        for (row in 0 until h) {
            System.arraycopy(src, (y0 + row) * sw + x0, out, row * cw, w)
        }
        return out
    }

    private fun resizeArgb(src: IntArray, sw: Int, sh: Int, dw: Int, dh: Int): IntArray {
        if (sw == dw && sh == dh) return src.copyOf()
        if (dw <= 0 || dh <= 0 || sw <= 0 || sh <= 0) return IntArray(0)
        val out = IntArray(dw * dh)
        val fx = sw.toFloat() / dw
        val fy = sh.toFloat() / dh
        for (dy in 0 until dh) {
            val syf = (dy + 0.5f) * fy - 0.5f
            var y0 = floor(syf).toInt()
            val wy1 = (syf - y0).coerceIn(0f, 1f)
            if (y0 < 0) y0 = 0
            val y1 = min(y0 + 1, sh - 1)
            val wy0 = 1f - wy1
            val row0 = y0 * sw
            val row1 = y1 * sw
            val outRow = dy * dw
            for (dx in 0 until dw) {
                val sxf = (dx + 0.5f) * fx - 0.5f
                var x0 = floor(sxf).toInt()
                val wx1 = (sxf - x0).coerceIn(0f, 1f)
                if (x0 < 0) x0 = 0
                val x1 = min(x0 + 1, sw - 1)
                val wx0 = 1f - wx1
                val p00 = src[row0 + x0]
                val p01 = src[row0 + x1]
                val p10 = src[row1 + x0]
                val p11 = src[row1 + x1]
                val w00 = wx0 * wy0
                val w01 = wx1 * wy0
                val w10 = wx0 * wy1
                val w11 = wx1 * wy1
                val b = ((p00 and 0xFF) * w00 + (p01 and 0xFF) * w01 + (p10 and 0xFF) * w10 + (p11 and 0xFF) * w11).roundToInt()
                val g = (((p00 shr 8) and 0xFF) * w00 + ((p01 shr 8) and 0xFF) * w01 + ((p10 shr 8) and 0xFF) * w10 + ((p11 shr 8) and 0xFF) * w11).roundToInt()
                val r = (((p00 shr 16) and 0xFF) * w00 + ((p01 shr 16) and 0xFF) * w01 + ((p10 shr 16) and 0xFF) * w10 + ((p11 shr 16) and 0xFF) * w11).roundToInt()
                out[outRow + dx] = (0xFF shl 24) or (r shl 16) or (g shl 8) or b
            }
        }
        return out
    }

    override fun close() {
        try { detSession.close() } catch (_: Throwable) {}
        try { recSession.close() } catch (_: Throwable) {}
    }

    companion object {
        private const val UNCLIP_RATIO = 1.6f
        private const val TEXT_SCORE_MIN = 0.5f
    }
}