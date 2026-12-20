package com.kuaiji.app.ui

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas as AndroidCanvas
import android.graphics.Paint as AndroidPaint
import android.graphics.Path as AndroidPath
import android.graphics.RectF as AndroidRectF
import android.graphics.Typeface
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.FilterQuality
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File
import java.io.FileOutputStream
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sin

/**
 * 笔记工坊 → 图片编辑（参考微软截图工具的轻量版）。
 *
 * 工具：画笔 / 矩形 / 箭头 / 文字 / 马赛克 / 裁剪，可撤销；「保存」把标注渲染进图片，
 * 写成新文件并回写队列项（旧文件删掉），回到「整理笔记」页缩略图立刻变成改过的图。
 * 所有标注坐标都按 0..1 相对图片宽高存，显示缩放、导出原分辨率都不跑偏。
 */

const val TOOL_PEN = 0
const val TOOL_RECT = 1
const val TOOL_ARROW = 2
const val TOOL_TEXT = 3
const val TOOL_MOSAIC = 4
const val TOOL_CROP = 5
const val TOOL_UNDO = 6

/** 一笔标注（坐标 0..1，相对图片宽高；线宽/字号相对图片宽度）。颜色是 ARGB Int。 */
sealed interface Mark {
    data class Pen(val pts: List<Offset>, val color: Int, val width: Float) : Mark
    data class Box(val a: Offset, val b: Offset, val color: Int, val width: Float) : Mark
    data class Arrow(val a: Offset, val b: Offset, val color: Int, val width: Float) : Mark
    data class TextMark(val at: Offset, val text: String, val color: Int, val size: Float) : Mark
    data class Mosaic(val a: Offset, val b: Offset) : Mark
}

/** 颜色盘：红 / 黄 / 蓝 / 绿 / 白（深色图片也能看清）。 */
private val EDIT_COLORS = listOf(0xFFFF4D4F.toInt(), 0xFFFFC53D.toInt(), 0xFF4DA3FF.toInt(), 0xFF52C41A.toInt(), 0xFFFFFFFF.toInt())

// ============================================================ 导出 / 裁剪（纯图形，测试可直接调）

object ImageEditExporter {

    private const val MOSAIC_CELL = 0.018f

    /** 把裁剪框（0..1）应用到原图上：返回新位图 + 换算到新坐标的标注。 */
    fun crop(base: Bitmap, r: Rect, marks: List<Mark>): Pair<Bitmap, List<Mark>> {
        val w = base.width
        val h = base.height
        val x = (r.left * w).roundToInt().coerceIn(0, w - 1)
        val y = (r.top * h).roundToInt().coerceIn(0, h - 1)
        val cw = ((r.right - r.left) * w).roundToInt().coerceIn(1, w - x)
        val ch = ((r.bottom - r.top) * h).roundToInt().coerceIn(1, h - y)
        val out = Bitmap.createBitmap(base, x, y, cw, ch)
        val l = (r.left * w).toFloat() / w
        val t = (r.top * h).toFloat() / h
        val rw = cw.toFloat() / w
        val rh = ch.toFloat() / h
        fun m(p: Offset) = Offset(((p.x - l) / rw).coerceIn(0f, 1f), ((p.y - t) / rh).coerceIn(0f, 1f))
        val nm = marks.map { m0 ->
            when (m0) {
                is Mark.Pen -> m0.copy(pts = m0.pts.map { m(it) })
                is Mark.Box -> m0.copy(a = m(m0.a), b = m(m0.b))
                is Mark.Arrow -> m0.copy(a = m(m0.a), b = m(m0.b))
                is Mark.TextMark -> m0.copy(at = m(m0.at), size = m0.size / rw)
                is Mark.Mosaic -> m0.copy(a = m(m0.a), b = m(m0.b))
            }
        }
        return out to nm
    }

    /** 把标注画进图片（原分辨率），返回新位图；原图不动。 */
    fun render(base: Bitmap, marks: List<Mark>): Bitmap {
        val out = base.copy(Bitmap.Config.ARGB_8888, true) ?: return base
        val c = AndroidCanvas(out)
        val w = out.width.toFloat()
        val h = out.height.toFloat()
        for (m in marks) {
            when (m) {
                is Mark.Pen -> {
                    if (m.pts.isEmpty()) continue
                    val sw = (m.width * w).coerceAtLeast(2f)
                    if (m.pts.size == 1) {
                        c.drawCircle(m.pts[0].x * w, m.pts[0].y * h, sw / 2f, AndroidPaint(AndroidPaint.ANTI_ALIAS_FLAG).apply {
                            color = m.color; style = AndroidPaint.Style.FILL
                        })
                    } else {
                        val p = AndroidPaint(AndroidPaint.ANTI_ALIAS_FLAG).apply {
                            color = m.color; style = AndroidPaint.Style.STROKE; strokeWidth = sw
                            strokeCap = AndroidPaint.Cap.ROUND; strokeJoin = AndroidPaint.Join.ROUND
                        }
                        val path = AndroidPath()
                        path.moveTo(m.pts[0].x * w, m.pts[0].y * h)
                        for (i in 1 until m.pts.size) path.lineTo(m.pts[i].x * w, m.pts[i].y * h)
                        c.drawPath(path, p)
                    }
                }

                is Mark.Box -> {
                    val l = min(m.a.x, m.b.x) * w
                    val t = min(m.a.y, m.b.y) * h
                    val rr = maxOf(m.a.x, m.b.x) * w
                    val bb = maxOf(m.a.y, m.b.y) * h
                    val sw = (m.width * w).coerceAtLeast(2f)
                    val p = AndroidPaint(AndroidPaint.ANTI_ALIAS_FLAG).apply {
                        color = m.color; style = AndroidPaint.Style.STROKE; strokeWidth = sw; strokeJoin = AndroidPaint.Join.ROUND
                    }
                    val rad = sw * 1.6f
                    c.drawRoundRect(AndroidRectF(l, t, rr, bb), rad, rad, p)
                }

                is Mark.Arrow -> {
                    val x1 = m.a.x * w; val y1 = m.a.y * h
                    val x2 = m.b.x * w; val y2 = m.b.y * h
                    val sw = (m.width * w).coerceAtLeast(2f)
                    val p = AndroidPaint(AndroidPaint.ANTI_ALIAS_FLAG).apply {
                        color = m.color; style = AndroidPaint.Style.STROKE; strokeWidth = sw
                        strokeCap = AndroidPaint.Cap.ROUND; strokeJoin = AndroidPaint.Join.ROUND
                    }
                    c.drawLine(x1, y1, x2, y2, p)
                    drawArrowHeadAndroid(c, x1, y1, x2, y2, sw, p)
                }

                is Mark.TextMark -> {
                    val ts = m.size * w
                    val p = AndroidPaint(AndroidPaint.ANTI_ALIAS_FLAG).apply {
                        color = m.color; textSize = ts; typeface = Typeface.DEFAULT_BOLD
                    }
                    c.drawText(m.text, m.at.x * w, m.at.y * h + ts * 0.35f, p)
                }

                is Mark.Mosaic -> drawMosaicAndroid(c, base, m.a, m.b)
            }
        }
        return out
    }

    private fun drawArrowHeadAndroid(c: AndroidCanvas, x1: Float, y1: Float, x2: Float, y2: Float, sw: Float, p: AndroidPaint) {
        val ang = atan2((y2 - y1).toDouble(), (x2 - x1).toDouble())
        val len = maxOf(sw * 4.5f, 14f)
        for (d in doubleArrayOf(-0.52, 0.52)) {
            c.drawLine(x2, y2, (x2 - len * cos(ang + d)).toFloat(), (y2 - len * sin(ang + d)).toFloat(), p)
        }
    }

    private fun drawMosaicAndroid(c: AndroidCanvas, base: Bitmap, a: Offset, b: Offset) {
        val w = base.width
        val h = base.height
        val cell = maxOf(6, (MOSAIC_CELL * w).roundToInt())
        val l = min(a.x, b.x) * w
        val t = min(a.y, b.y) * h
        val r = maxOf(a.x, b.x) * w
        val bb = maxOf(a.y, b.y) * h
        if (r - l < 1f || bb - t < 1f) return
        val p = AndroidPaint()
        var y = t
        while (y < bb) {
            val y2 = min(y + cell, bb)
            var x = l
            while (x < r) {
                val x2 = min(x + cell, r)
                val sx = ((x + x2) / 2f).roundToInt().coerceIn(0, w - 1)
                val sy = ((y + y2) / 2f).roundToInt().coerceIn(0, h - 1)
                p.color = base.getPixel(sx, sy)
                p.style = AndroidPaint.Style.FILL
                c.drawRect(x, y, x2, y2, p)
                x += cell
            }
            y += cell
        }
    }
}

// ============================================================ 几何小工具

private fun fitRect(cw: Float, ch: Float, bw: Int, bh: Int): Rect {
    if (cw <= 0f || ch <= 0f || bw <= 0 || bh <= 0) return Rect.Zero
    val s = min(cw / bw, ch / bh)
    val w = bw * s
    val h = bh * s
    val l = (cw - w) / 2f
    val t = (ch - h) / 2f
    return Rect(l, t, l + w, t + h)
}

private fun normOf(pos: Offset, dst: Rect): Offset {
    if (dst.width <= 0f || dst.height <= 0f) return Offset.Zero
    return Offset(
        ((pos.x - dst.left) / dst.width).coerceIn(0f, 1f),
        ((pos.y - dst.top) / dst.height).coerceIn(0f, 1f),
    )
}

/** 0 左上 1 右上 2 右下 3 左下；返回命中的角（没有返回 -1）。 */
private fun pickCropHandle(pos: Offset, dst: Rect, crop: Rect, hitPx: Float): Int {
    val cs = arrayOf(
        Offset(dst.left + crop.left * dst.width, dst.top + crop.top * dst.height),
        Offset(dst.left + crop.right * dst.width, dst.top + crop.top * dst.height),
        Offset(dst.left + crop.right * dst.width, dst.top + crop.bottom * dst.height),
        Offset(dst.left + crop.left * dst.width, dst.top + crop.bottom * dst.height),
    )
    var best = -1
    var bestD = hitPx
    cs.forEachIndexed { i, c ->
        val d = hypot(pos.x - c.x, pos.y - c.y)
        if (d <= bestD) {
            bestD = d
            best = i
        }
    }
    return best
}

private fun dragCropHandle(c: Rect, handle: Int, n: Offset, minSize: Float = 0.12f): Rect {
    var l = c.left; var t = c.top; var r = c.right; var b = c.bottom
    when (handle) {
        0 -> { l = n.x; t = n.y }
        1 -> { r = n.x; t = n.y }
        2 -> { r = n.x; b = n.y }
        3 -> { l = n.x; b = n.y }
    }
    if (r - l < minSize) {
        if (handle == 0 || handle == 3) l = r - minSize else r = l + minSize
    }
    if (b - t < minSize) {
        if (handle == 0 || handle == 1) t = b - minSize else b = t + minSize
    }
    return Rect(l.coerceIn(0f, 1f), t.coerceIn(0f, 1f), r.coerceIn(0f, 1f), b.coerceIn(0f, 1f))
}

private fun markBigEnough(d: Mark): Boolean = when (d) {
    is Mark.Pen -> d.pts.isNotEmpty()
    is Mark.Box -> hypot(d.b.x - d.a.x, d.b.y - d.a.y) > 0.02f
    is Mark.Arrow -> hypot(d.b.x - d.a.x, d.b.y - d.a.y) > 0.03f
    is Mark.Mosaic -> hypot(d.b.x - d.a.x, d.b.y - d.a.y) > 0.02f
    else -> false
}

// ============================================================ 预览绘制

private fun DrawScope.drawMark(m: Mark, dst: Rect, base: Bitmap) {
    val w = dst.width
    val h = dst.height
    fun X(x: Float) = dst.left + x * w
    fun Y(y: Float) = dst.top + y * h
    when (m) {
        is Mark.Pen -> {
            if (m.pts.isEmpty()) return
            val sw = (m.width * w).coerceAtLeast(2f)
            if (m.pts.size == 1) {
                drawCircle(Color(m.color), radius = sw / 2f, center = Offset(X(m.pts[0].x), Y(m.pts[0].y)))
            } else {
                val path = Path()
                path.moveTo(X(m.pts[0].x), Y(m.pts[0].y))
                for (i in 1 until m.pts.size) path.lineTo(X(m.pts[i].x), Y(m.pts[i].y))
                drawPath(path, Color(m.color), style = Stroke(sw, cap = StrokeCap.Round, join = StrokeJoin.Round))
            }
        }

        is Mark.Box -> {
            val l = X(min(m.a.x, m.b.x)); val t = Y(min(m.a.y, m.b.y))
            val r = X(maxOf(m.a.x, m.b.x)); val b = Y(maxOf(m.a.y, m.b.y))
            val sw = (m.width * w).coerceAtLeast(2f)
            drawRoundRect(
                color = Color(m.color),
                topLeft = Offset(l, t),
                size = Size(r - l, b - t),
                cornerRadius = CornerRadius(sw * 1.6f, sw * 1.6f),
                style = Stroke(sw),
            )
        }

        is Mark.Arrow -> {
            val x1 = X(m.a.x); val y1 = Y(m.a.y); val x2 = X(m.b.x); val y2 = Y(m.b.y)
            val sw = (m.width * w).coerceAtLeast(2f)
            val col = Color(m.color)
            drawLine(col, Offset(x1, y1), Offset(x2, y2), sw, StrokeCap.Round)
            val ang = atan2((y2 - y1).toDouble(), (x2 - x1).toDouble())
            val len = maxOf(sw * 4.5f, 14f)
            for (d in doubleArrayOf(-0.52, 0.52)) {
                drawLine(
                    col, Offset(x2, y2),
                    Offset((x2 - len * cos(ang + d)).toFloat(), (y2 - len * sin(ang + d)).toFloat()),
                    sw, StrokeCap.Round,
                )
            }
        }

        is Mark.TextMark -> {
            val ts = m.size * w
            val p = AndroidPaint(AndroidPaint.ANTI_ALIAS_FLAG).apply {
                color = m.color; textSize = ts; typeface = Typeface.DEFAULT_BOLD
            }
            val nc = drawContext.canvas.nativeCanvas
            nc.save()
            nc.drawText(m.text, X(m.at.x), Y(m.at.y) + ts * 0.35f, p)
            nc.restore()
        }

        is Mark.Mosaic -> {
            val cell = maxOf(6, (0.018f * w).roundToInt())
            val l = X(min(m.a.x, m.b.x)); val t = Y(min(m.a.y, m.b.y))
            val r = X(maxOf(m.a.x, m.b.x)); val b = Y(maxOf(m.a.y, m.b.y))
            if (r - l < 1f || b - t < 1f) return
            val bw = base.width; val bh = base.height
            var y = t
            while (y < b) {
                val y2 = min(y + cell, b)
                var x = l
                while (x < r) {
                    val x2 = min(x + cell, r)
                    val nx = ((x + x2) / 2f - dst.left) / w
                    val ny = ((y + y2) / 2f - dst.top) / h
                    val px = (nx * bw).roundToInt().coerceIn(0, bw - 1)
                    val py = (ny * bh).roundToInt().coerceIn(0, bh - 1)
                    drawRect(Color(base.getPixel(px, py)), topLeft = Offset(x, y), size = Size(x2 - x, y2 - y))
                    x += cell
                }
                y += cell
            }
        }
    }
}

private fun DrawScope.drawCropOverlay(dst: Rect, crop: Rect, dp: Float) {
    val l = dst.left + crop.left * dst.width
    val t = dst.top + crop.top * dst.height
    val r = dst.left + crop.right * dst.width
    val b = dst.top + crop.bottom * dst.height
    val scrim = Color(0xB3081220)
    drawRect(scrim, topLeft = Offset(dst.left, dst.top), size = Size(dst.width, t - dst.top))
    drawRect(scrim, topLeft = Offset(dst.left, b), size = Size(dst.width, dst.bottom - b))
    drawRect(scrim, topLeft = Offset(dst.left, t), size = Size(l - dst.left, b - t))
    drawRect(scrim, topLeft = Offset(r, t), size = Size(dst.right - r, b - t))
    // 九宫格辅助线
    for (i in 1..2) {
        val x = l + (r - l) * i / 3f
        val y = t + (b - t) * i / 3f
        drawLine(Color(0x66FFFFFF), Offset(x, t), Offset(x, b), 1f)
        drawLine(Color(0x66FFFFFF), Offset(l, y), Offset(r, y), 1f)
    }
    drawRect(Color.White, topLeft = Offset(l, t), size = Size(r - l, b - t), style = Stroke(2f * dp))
    // 四角手柄
    val arm = 18f * dp
    val sw = 4f * dp
    val hc = Color(0xFF4D9BFF)
    val corners = listOf(
        Triple(Offset(l, t), 1f, 1f),
        Triple(Offset(r, t), -1f, 1f),
        Triple(Offset(r, b), -1f, -1f),
        Triple(Offset(l, b), 1f, -1f),
    )
    for ((p, sx, sy) in corners) {
        drawLine(hc, p, Offset(p.x + arm * sx, p.y), sw, StrokeCap.Round)
        drawLine(hc, p, Offset(p.x, p.y + arm * sy), sw, StrokeCap.Round)
    }
}

// ============================================================ 编辑器页面

@Composable
fun ImageEditorScreen(
    queueId: Long,
    vm: MainViewModel,
    onCancel: () -> Unit,
    onSaved: () -> Unit,
    initialTool: Int? = null,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val density = LocalDensity.current.density
    var bitmap by remember { mutableStateOf<Bitmap?>(null) }
    val marks = remember { mutableStateListOf<Mark>() }
    var tool by remember { mutableStateOf(initialTool ?: TOOL_PEN) }
    var colorIdx by remember { mutableIntStateOf(0) }
    var draft by remember { mutableStateOf<Mark?>(null) }
    var crop by remember { mutableStateOf(Rect(0.06f, 0.06f, 0.94f, 0.94f)) }
    var cropHandle by remember { mutableIntStateOf(-1) }
    var textAt by remember { mutableStateOf<Offset?>(null) }
    var textInput by remember { mutableStateOf("") }
    var saving by remember { mutableStateOf(false) }
    var canvasSize by remember { mutableStateOf(IntSize.Zero) }
    var imageBmp by remember { mutableStateOf<ImageBitmap?>(null) }

    LaunchedEffect(queueId) {
        val path = vm.queueItem(queueId)?.imagePath
        if (!path.isNullOrBlank()) {
            val b = withContext(Dispatchers.IO) { runCatching { BitmapFactory.decodeFile(path) }.getOrNull() }
            bitmap = b
            imageBmp = b?.asImageBitmap()
        }
    }

    val dst = remember(canvasSize, bitmap) {
        val b = bitmap
        if (b == null || canvasSize.width <= 0) Rect.Zero
        else fitRect(canvasSize.width.toFloat(), canvasSize.height.toFloat(), b.width, b.height)
    }
    val curColor = EDIT_COLORS[colorIdx]

    fun finishDrag() {
        if (tool == TOOL_CROP) {
            cropHandle = -1
            return
        }
        val d = draft
        draft = null
        if (d != null && markBigEnough(d)) marks.add(d)
    }

    fun applyCrop() {
        val b = bitmap ?: return
        if (crop.width < 0.05f || crop.height < 0.05f) return
        val (nb, nm) = ImageEditExporter.crop(b, crop, marks.toList())
        bitmap = nb
        imageBmp = nb.asImageBitmap()
        marks.clear()
        marks.addAll(nm)
        crop = Rect(0.06f, 0.06f, 0.94f, 0.94f)
        tool = TOOL_PEN
        draft = null
        vm.emitToast("已裁剪，可以继续标注或保存")
    }

    fun save() {
        val b = bitmap ?: return
        if (saving) return
        saving = true
        val list = marks.toList()
        val oldPath = vm.queueItem(queueId)?.imagePath
        scope.launch {
            val ok = withContext(Dispatchers.IO) {
                runCatching {
                    val out = ImageEditExporter.render(b, list)
                    val dir = oldPath?.let { File(it).parentFile } ?: File(context.filesDir, "captures").apply { mkdirs() }
                    val nf = File(dir, "edit_${System.currentTimeMillis()}.png")
                    FileOutputStream(nf).use { out.compress(Bitmap.CompressFormat.PNG, 100, it) }
                    if (out !== b) out.recycle()
                    vm.updateQueueImage(queueId, nf.absolutePath)
                }.isSuccess
            }
            saving = false
            if (ok) {
                vm.emitToast("图片已保存")
                onSaved()
            } else {
                vm.emitToast("保存失败，再试一次")
            }
        }
    }

    BackHandler { if (!saving) onCancel() }

    Column(Modifier.fillMaxSize().background(Color(0xFF0D1526))) {
        // ---------------- 顶栏
        Row(
            Modifier
                .fillMaxWidth()
                .statusBarsPadding()
                .height(52.dp)
                .padding(horizontal = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                Modifier
                    .height(34.dp)
                    .clip(RoundedCornerShape(50))
                    .clickable(enabled = !saving) { onCancel() }
                    .padding(horizontal = 12.dp),
                contentAlignment = Alignment.Center,
            ) { Text("取消", fontSize = 14.sp, color = Color(0xFFB8C6DA)) }
            Spacer(Modifier.width(6.dp))
            Column {
                Text("编辑图片", fontSize = 16.sp, fontWeight = FontWeight.Bold, color = Color.White)
                Text("EDIT IMAGE", fontSize = 8.sp, color = Color(0xFF6F87A8), letterSpacing = 1.2.sp)
            }
            Spacer(Modifier.weight(1f))
            Box(
                Modifier
                    .height(34.dp)
                    .clip(RoundedCornerShape(50))
                    .background(if (bitmap != null && !saving) Primary else Color(0xFF2A3B55))
                    .clickable(enabled = bitmap != null && !saving) { save() }
                    .padding(horizontal = 18.dp),
                contentAlignment = Alignment.Center,
            ) { Text(if (saving) "保存中…" else "保存", fontSize = 14.sp, fontWeight = FontWeight.SemiBold, color = Color.White) }
        }
        Text(
            if (tool == TOOL_CROP) "拖动四角蓝色手柄框选要保留的区域，再点「应用裁剪」"
            else "选工具后在图上拖动画 · 文字工具点一下即可输入",
            fontSize = 11.sp, color = Color(0xFF8FA5C2),
            modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp),
        )

        // ---------------- 画布
        Box(Modifier.weight(1f).fillMaxWidth(), contentAlignment = Alignment.Center) {
            val gestureMod = if (tool == TOOL_TEXT) {
                Modifier.pointerInput(tool, dst, bitmap) {
                    detectTapGestures { pos ->
                        if (!dst.isEmpty && bitmap != null) {
                            textAt = normOf(pos, dst)
                            textInput = ""
                        }
                    }
                }
            } else {
                Modifier.pointerInput(tool, dst, bitmap) {
                    detectDragGestures(
                        onDragStart = { pos ->
                            if (bitmap == null || dst.isEmpty) return@detectDragGestures
                            if (tool == TOOL_CROP) {
                                cropHandle = pickCropHandle(pos, dst, crop, 34f * density)
                            } else {
                                val n = normOf(pos, dst)
                                draft = when (tool) {
                                    TOOL_PEN -> Mark.Pen(listOf(n), curColor, 0.007f)
                                    TOOL_RECT -> Mark.Box(n, n, curColor, 0.006f)
                                    TOOL_ARROW -> Mark.Arrow(n, n, curColor, 0.007f)
                                    TOOL_MOSAIC -> Mark.Mosaic(n, n)
                                    else -> null
                                }
                            }
                        },
                        onDrag = { change, _ ->
                            change.consume()
                            val pos = change.position
                            if (tool == TOOL_CROP) {
                                if (cropHandle >= 0) crop = dragCropHandle(crop, cropHandle, normOf(pos, dst))
                            } else {
                                val n = normOf(pos, dst)
                                draft = when (val d = draft) {
                                    is Mark.Pen -> d.copy(pts = d.pts + n)
                                    is Mark.Box -> d.copy(b = n)
                                    is Mark.Arrow -> d.copy(b = n)
                                    is Mark.Mosaic -> d.copy(b = n)
                                    else -> null
                                }
                            }
                        },
                        onDragEnd = { finishDrag() },
                        onDragCancel = { draft = null; cropHandle = -1 },
                    )
                }
            }
            Canvas(
                Modifier
                    .fillMaxSize()
                    .testTag("editorCanvas")
                    .onSizeChanged { canvasSize = it }
                    .then(gestureMod)
            ) {
                val b = bitmap
                val im = imageBmp
                if (b == null || im == null || dst.isEmpty) return@Canvas
                drawImage(
                    image = im,
                    dstOffset = IntOffset(dst.left.roundToInt(), dst.top.roundToInt()),
                    dstSize = IntSize(dst.width.roundToInt().coerceAtLeast(1), dst.height.roundToInt().coerceAtLeast(1)),
                    filterQuality = FilterQuality.High,
                )
                clipRect(dst.left, dst.top, dst.right, dst.bottom) {
                    marks.forEach { drawMark(it, dst, b) }
                    draft?.let { drawMark(it, dst, b) }
                }
                if (tool == TOOL_CROP) drawCropOverlay(dst, crop, density)
            }
            if (bitmap == null) {
                Text("图片加载中…", fontSize = 13.sp, color = Color(0xFF8FA5C2))
            }
        }

        // ---------------- 裁剪确认栏
        if (tool == TOOL_CROP) {
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                SecondaryButton(text = "取消裁剪", onClick = { tool = TOOL_PEN }, modifier = Modifier.weight(1f))
                PrimaryButton(text = "应用裁剪", onClick = { applyCrop() }, modifier = Modifier.weight(1.4f), enabled = bitmap != null)
            }
        }

        // ---------------- 底部：颜色 + 工具
        Column(
            Modifier
                .fillMaxWidth()
                .background(Color(0xFF101B2E))
                .navigationBarsPadding()
        ) {
            if (tool == TOOL_PEN || tool == TOOL_RECT || tool == TOOL_ARROW || tool == TOOL_TEXT) {
                Row(
                    Modifier.fillMaxWidth().padding(top = 8.dp, bottom = 2.dp),
                    horizontalArrangement = Arrangement.Center,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    EDIT_COLORS.forEachIndexed { i, c ->
                        val on = i == colorIdx
                        Box(
                            Modifier
                                .padding(horizontal = 6.dp)
                                .size(28.dp)
                                .clip(CircleShape)
                                .background(Color(c))
                                .border(if (on) 2.5.dp else 1.dp, if (on) Color.White else Color(0x33FFFFFF), CircleShape)
                                .clickable { colorIdx = i }
                        )
                    }
                }
            } else {
                Spacer(Modifier.height(6.dp))
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 4.dp)) {
                val labels = listOf("画笔", "矩形", "箭头", "文字", "马赛克", "裁剪")
                for (i in labels.indices) {
                    val on = tool == i
                    EditorToolButton(labels[i], on, Modifier.weight(1f)) { if (tool != TOOL_CROP) tool = i }
                }
                EditorToolButton("撤销", false, Modifier.weight(1f)) {
                    if (draft != null) draft = null
                    else if (marks.isNotEmpty()) marks.removeAt(marks.lastIndex)
                }
            }
        }
    }

    // ---------------- 文字输入弹窗
    val at = textAt
    if (at != null) {
        Dialog(onDismissRequest = { textAt = null }) {
            Column(
                Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(20.dp))
                    .background(Card)
                    .padding(16.dp)
            ) {
                Text("添加文字", fontSize = 15.sp, fontWeight = FontWeight.SemiBold, color = TextMain)
                Spacer(Modifier.height(10.dp))
                PaperField(
                    value = textInput,
                    onValueChange = { textInput = it },
                    placeholder = "输入要标注的文字",
                    singleLine = true,
                )
                Spacer(Modifier.height(12.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    SecondaryButton("取消", { textAt = null }, Modifier.weight(1f))
                    PrimaryButton(
                        "添加",
                        {
                            val t = textInput.trim()
                            if (t.isNotEmpty()) marks.add(Mark.TextMark(at, t, curColor, 0.06f))
                            textAt = null
                        },
                        Modifier.weight(1f),
                        enabled = textInput.isNotBlank(),
                    )
                }
            }
        }
    }
}

@Composable
private fun EditorToolButton(label: String, selected: Boolean, modifier: Modifier = Modifier, onClick: () -> Unit) {
    val tint = if (selected) Color.White else Color(0xFFB8C6DA)
    Column(
        modifier
            .clip(RoundedCornerShape(12.dp))
            .clickable(onClick = onClick)
            .padding(vertical = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            Modifier
                .size(34.dp)
                .clip(RoundedCornerShape(11.dp))
                .background(if (selected) Primary else Color.Transparent),
            contentAlignment = Alignment.Center,
        ) {
            Canvas(Modifier.size(20.dp)) {
                val u = size.width / 20f
                val sw = 1.7f * u
                val stroke = Stroke(sw, cap = StrokeCap.Round, join = StrokeJoin.Round)
                val c = tint
                when (label) {
                    "画笔" -> {
                        val p = Path().apply {
                            moveTo(3.2f * u, 16.8f * u)
                            lineTo(5.0f * u, 12.2f * u)
                            lineTo(13.4f * u, 3.8f * u)
                            lineTo(16.2f * u, 6.6f * u)
                            lineTo(7.8f * u, 15.0f * u)
                            close()
                        }
                        drawPath(p, c, style = stroke)
                        drawLine(c, Offset(11.6f * u, 5.6f * u), Offset(14.4f * u, 8.4f * u), sw, StrokeCap.Round)
                    }

                    "矩形" -> drawRoundRect(
                        c, topLeft = Offset(3.2f * u, 4.6f * u), size = Size(13.6f * u, 10.8f * u),
                        cornerRadius = CornerRadius(3f * u, 3f * u), style = stroke,
                    )

                    "箭头" -> {
                        drawLine(c, Offset(4f * u, 16f * u), Offset(15.6f * u, 4.4f * u), sw, StrokeCap.Round)
                        drawLine(c, Offset(15.6f * u, 4.4f * u), Offset(10.2f * u, 4.9f * u), sw, StrokeCap.Round)
                        drawLine(c, Offset(15.6f * u, 4.4f * u), Offset(15.1f * u, 9.8f * u), sw, StrokeCap.Round)
                    }

                    "文字" -> {
                        drawLine(c, Offset(4.4f * u, 5f * u), Offset(15.6f * u, 5f * u), sw, StrokeCap.Round)
                        drawLine(c, Offset(10f * u, 5f * u), Offset(10f * u, 15.8f * u), sw, StrokeCap.Round)
                    }

                    "马赛克" -> {
                        val cell = 4.2f * u
                        for (r in 0 until 3) for (col in 0 until 3) {
                            if ((r + col) % 2 == 0) {
                                drawRect(
                                    c, topLeft = Offset((3.6f + col * cell) * u, (3.6f + r * cell) * u),
                                    size = Size(cell - 0.5f * u, cell - 0.5f * u),
                                )
                            }
                        }
                    }

                    "裁剪" -> {
                        val a = Path().apply {
                            moveTo(6.4f * u, 2.6f * u); lineTo(6.4f * u, 13.6f * u); lineTo(17.4f * u, 13.6f * u)
                        }
                        val b = Path().apply {
                            moveTo(2.6f * u, 6.4f * u); lineTo(13.6f * u, 6.4f * u); lineTo(13.6f * u, 17.4f * u)
                        }
                        drawPath(a, c, style = stroke)
                        drawPath(b, c, style = stroke)
                    }

                    else -> {
                        // 撤销：弧形箭头
                        drawArc(c, startAngle = -40f, sweepAngle = -250f, useCenter = false,
                            topLeft = Offset(5f * u, 5f * u), size = Size(10f * u, 10f * u), style = stroke)
                        drawLine(c, Offset(13.2f * u, 2.9f * u), Offset(13.3f * u, 6.9f * u), sw, StrokeCap.Round)
                        drawLine(c, Offset(13.3f * u, 6.9f * u), Offset(9.6f * u, 6.1f * u), sw, StrokeCap.Round)
                    }
                }
            }
        }
        Spacer(Modifier.height(3.dp))
        Text(
            label,
            fontSize = 10.sp,
            color = if (selected) Color.White else Color(0xFFB8C6DA),
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
            maxLines = 1,
        )
    }
}