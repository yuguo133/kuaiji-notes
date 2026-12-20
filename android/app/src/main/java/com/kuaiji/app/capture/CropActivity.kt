package com.kuaiji.app.capture

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.RectF
import android.os.Bundle
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.core.content.ContextCompat
import com.kuaiji.app.util.ImageUtil
import kotlin.math.hypot
import kotlin.math.min

/**
 * 截屏后框选区域：显示整张截图，四角手柄拖动选区，带 3× 放大镜；
 * 可「识别选区」或「整屏识别」。对应桌面 CaptureOverlay 的框选 + 放大镜能力。
 */
class CropActivity : Activity() {

    companion object {
        const val EXTRA_PATH = "capture_path"
    }

    private var cropView: CropView? = null
    private var path: String = ""

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        path = intent.getStringExtra(EXTRA_PATH).orEmpty()
        val bmp = if (path.isNotBlank()) ImageUtil.decodeSampled(path, 2400) ?: BitmapFactory.decodeFile(path) else null
        if (bmp == null) {
            Toast.makeText(this, "截图读取失败，请重试", Toast.LENGTH_SHORT).show()
            finish()
            return
        }
        val density = resources.displayMetrics.density
        fun dp(v: Int) = (v * density + 0.5f).toInt()

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.BLACK)
            setPadding(dp(12), dp(14), dp(12), dp(14))
        }
        val title = TextView(this).apply {
            text = "截屏识字 · 拖四个角框选区域（蓝框内识别，框外不识别）"
            setTextColor(Color.WHITE)
            setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 13f)
            gravity = Gravity.CENTER
        }
        root.addView(title, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))

        val cv = CropView(this, bmp)
        cropView = cv
        root.addView(cv, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f))

        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            setPadding(0, dp(8), 0, 0)
        }
        fun btn(text: String, bg: Int, fg: Int, onClick: () -> Unit): TextView {
            return TextView(this).apply {
                this.text = text
                setTextColor(fg)
                setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 14f)
                setPadding(dp(16), dp(10), dp(16), dp(10))
                gravity = Gravity.CENTER
                background = android.graphics.drawable.GradientDrawable().apply {
                    cornerRadius = 12f * density
                    setColor(bg)
                }
                setOnClickListener { onClick() }
            }
        }
        val cancel = btn("取消", Color.parseColor("#2A343F"), Color.WHITE) { finish() }
        val full = btn("整屏识别", Color.parseColor("#2A343F"), Color.WHITE) { submit(null) }
        val sel = btn("识别选区", Color.parseColor("#1A5FE8"), Color.WHITE) {
            val r = cv.selectionRect()
            submit(r)
        }
        row.addView(cancel)
        row.addView(android.view.View(this).apply { layoutParams = LinearLayout.LayoutParams(dp(8), 1) })
        row.addView(full)
        row.addView(android.view.View(this).apply { layoutParams = LinearLayout.LayoutParams(dp(8), 1) })
        row.addView(sel)
        root.addView(row, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        setContentView(root)
    }

    private fun submit(rect: Rect?) {
        val svc = Intent(this, ScreenCaptureService::class.java).apply {
            action = ScreenCaptureService.ACTION_PROCESS_FILE
            putExtra(ScreenCaptureService.EXTRA_FILE_PATH, path)
            if (rect != null) {
                putExtra(ScreenCaptureService.EXTRA_CROP_L, rect.left)
                putExtra(ScreenCaptureService.EXTRA_CROP_T, rect.top)
                putExtra(ScreenCaptureService.EXTRA_CROP_R, rect.right)
                putExtra(ScreenCaptureService.EXTRA_CROP_B, rect.bottom)
            }
        }
        try {
            ContextCompat.startForegroundService(this, svc)
        } catch (t: Throwable) {
            Toast.makeText(this, "启动识字失败：${t.message}", Toast.LENGTH_SHORT).show()
        }
        finish()
    }

    private class CropView(ctx: Context, private val bmp: Bitmap) : View(ctx) {
        private val density = resources.displayMetrics.density
        private fun dp(v: Float) = v * density
        private val imageRect = RectF()
        val sel = RectF(0f, 0f, bmp.width.toFloat(), bmp.height.toFloat())
        private var activeCorner = -1
        private var dragInside = false
        private var lastX = 0f
        private var lastY = 0f
        private var touchBmpX = 0f
        private var touchBmpY = 0f
        private var showMagnifier = false

        private val paint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
        private val dim = Paint().apply { color = 0xB0000000.toInt() }
        private val border = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE; strokeWidth = dp(2f); color = Color.parseColor("#48A3FF")
        }
        private val handleFill = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }
        private val handleStroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE; strokeWidth = dp(2f); color = Color.parseColor("#1A5FE8")
        }

        override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
            super.onSizeChanged(w, h, oldw, oldh)
            val pad = dp(8f)
            val scale = min((w - pad * 2) / bmp.width, (h - pad * 2) / bmp.height)
            val dw = bmp.width * scale
            val dh = bmp.height * scale
            val left = (w - dw) / 2f
            val top = (h - dh) / 2f
            imageRect.set(left, top, left + dw, top + dh)
        }

        private fun toViewX(bx: Float) = imageRect.left + bx / bmp.width * imageRect.width()
        private fun toViewY(by: Float) = imageRect.top + by / bmp.height * imageRect.height()
        private fun toBmpX(vx: Float) = ((vx - imageRect.left) / imageRect.width() * bmp.width).coerceIn(0f, bmp.width.toFloat())
        private fun toBmpY(vy: Float) = ((vy - imageRect.top) / imageRect.height() * bmp.height).coerceIn(0f, bmp.height.toFloat())

        fun selectionRect(): Rect? {
            val l = sel.left.toInt().coerceIn(0, bmp.width - 1)
            val t = sel.top.toInt().coerceIn(0, bmp.height - 1)
            val r = sel.right.toInt().coerceIn(l + 1, bmp.width)
            val b = sel.bottom.toInt().coerceIn(t + 1, bmp.height)
            return if (r - l < 8 || b - t < 8) null else Rect(l, t, r, b)
        }

        override fun onDraw(canvas: Canvas) {
            canvas.drawColor(Color.BLACK)
            canvas.drawBitmap(bmp, null, imageRect, paint)
            val l = toViewX(sel.left); val t = toViewY(sel.top)
            val r = toViewX(sel.right); val b = toViewY(sel.bottom)
            // 框外压暗
            canvas.drawRect(imageRect.left, imageRect.top, imageRect.right, t, dim)
            canvas.drawRect(imageRect.left, b, imageRect.right, imageRect.bottom, dim)
            canvas.drawRect(imageRect.left, t, l, b, dim)
            canvas.drawRect(r, t, imageRect.right, b, dim)
            canvas.drawRect(l, t, r, b, border)
            val corners = arrayOf(floatArrayOf(l, t), floatArrayOf(r, t), floatArrayOf(r, b), floatArrayOf(l, b))
            for (c in corners) {
                canvas.drawCircle(c[0], c[1], dp(9f), handleFill)
                canvas.drawCircle(c[0], c[1], dp(9f), handleStroke)
            }
            // 3× 放大镜：画在右上角，显示手指附近的画面
            if (showMagnifier) {
                val rad = dp(46f)
                val cx = width - rad - dp(8f)
                val cy = rad + dp(8f)
                val srcHalf = rad / 3f / (imageRect.width() / bmp.width) // 位图里的半径
                val src = Rect(
                    (touchBmpX - srcHalf).toInt().coerceIn(0, bmp.width - 1),
                    (touchBmpY - srcHalf).toInt().coerceIn(0, bmp.height - 1),
                    (touchBmpX + srcHalf).toInt().coerceIn(1, bmp.width),
                    (touchBmpY + srcHalf).toInt().coerceIn(1, bmp.height),
                )
                if (src.right <= src.left) src.right = (src.left + 1).coerceAtMost(bmp.width)
                if (src.bottom <= src.top) src.bottom = (src.top + 1).coerceAtMost(bmp.height)
                canvas.save()
                val clip = android.graphics.Path().apply { addCircle(cx, cy, rad, android.graphics.Path.Direction.CW) }
                canvas.clipPath(clip)
                canvas.drawColor(Color.WHITE)
                val dst = RectF(cx - rad, cy - rad, cx + rad, cy + rad)
                canvas.drawBitmap(bmp, src, dst, paint)
                // 十字准星
                val cross = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                    color = Color.parseColor("#1A5FE8"); strokeWidth = dp(1f); style = Paint.Style.STROKE
                }
                canvas.drawLine(cx - dp(8f), cy, cx + dp(8f), cy, cross)
                canvas.drawLine(cx, cy - dp(8f), cx, cy + dp(8f), cross)
                canvas.restore()
                val ring = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                    style = Paint.Style.STROKE; strokeWidth = dp(2f); color = Color.WHITE
                }
                canvas.drawCircle(cx, cy, rad, ring)
            }
        }

        override fun onTouchEvent(e: MotionEvent): Boolean {
            val vx = e.x; val vy = e.y
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    val l = toViewX(sel.left); val t = toViewY(sel.top)
                    val r = toViewX(sel.right); val b = toViewY(sel.bottom)
                    val hit = dp(30f)
                    activeCorner = when {
                        hypot(vx - l, vy - t) <= hit -> 0
                        hypot(vx - r, vy - t) <= hit -> 1
                        hypot(vx - r, vy - b) <= hit -> 2
                        hypot(vx - l, vy - b) <= hit -> 3
                        else -> -1
                    }
                    dragInside = activeCorner < 0 && vx in l..r && vy in t..b &&
                        !(sel.left <= 0f && sel.top <= 0f && sel.right >= bmp.width && sel.bottom >= bmp.height)
                    lastX = vx; lastY = vy
                    touchBmpX = toBmpX(vx); touchBmpY = toBmpY(vy)
                    showMagnifier = activeCorner >= 0
                    invalidate()
                    return true
                }
                MotionEvent.ACTION_MOVE -> {
                    touchBmpX = toBmpX(vx); touchBmpY = toBmpY(vy)
                    if (activeCorner >= 0) {
                        val bx = toBmpX(vx); val by = toBmpY(vy)
                        when (activeCorner) {
                            0 -> { sel.left = bx.coerceAtMost(sel.right - 8); sel.top = by.coerceAtMost(sel.bottom - 8) }
                            1 -> { sel.right = bx.coerceAtLeast(sel.left + 8); sel.top = by.coerceAtMost(sel.bottom - 8) }
                            2 -> { sel.right = bx.coerceAtLeast(sel.left + 8); sel.bottom = by.coerceAtLeast(sel.top + 8) }
                            3 -> { sel.left = bx.coerceAtMost(sel.right - 8); sel.bottom = by.coerceAtLeast(sel.top + 8) }
                        }
                    } else if (dragInside) {
                        val dx = (vx - lastX) / imageRect.width() * bmp.width
                        val dy = (vy - lastY) / imageRect.height() * bmp.height
                        val w = sel.width(); val h = sel.height()
                        val nl = (sel.left + dx).coerceIn(0f, bmp.width - w)
                        val nt = (sel.top + dy).coerceIn(0f, bmp.height - h)
                        sel.set(nl, nt, nl + w, nt + h)
                        lastX = vx; lastY = vy
                    }
                    invalidate()
                    return true
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    activeCorner = -1; dragInside = false; showMagnifier = false
                    invalidate()
                    return true
                }
            }
            return super.onTouchEvent(e)
        }
    }
}
