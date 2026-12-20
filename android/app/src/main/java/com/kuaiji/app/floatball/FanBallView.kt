package com.kuaiji.app.floatball

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Path
import android.graphics.Paint
import android.graphics.PointF
import android.graphics.RadialGradient
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.Typeface
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import com.kuaiji.app.R
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.roundToInt
import kotlin.math.sin

/**
 * 悬浮球本体 + 扇形菜单，全自绘。
 *
 * 球体画法和桌面版 float_window._paint_ball 逐层对齐：
 *   落影 → 线性渐变球 (#9CC4FF/#5A93F8@0.26/#2E6BE6@0.62/#0A2F7A) → 左上高光 →
 *   亮边 → 底部内阴影弧 → 顶部亮弧 → 按下光圈 → 白色 KJ 标记 + 青色行星（d<68dp 时占球径 0.56）。
 *
 * 收起态（窗口 64dp 见方）：
 *   单击 → onTapBall（截屏识字）
 *   长按 420ms → onLongPressBall（展开扇形）
 *   拖动 → 超过 touchSlop 才算拖动，onDrag 回调窗口位移
 *
 * 展开态（窗口铺满全屏、背景透明，坐标与屏幕一一对应）：以球心为圆心，5 个选项排成扇形
 * （屏幕从左到右固定顺序）。按住球可拖动，球和扇形菜单一起走；点球 / 点空白 → onCollapse()；
 * 点选项 → onAction(id)。收起前后球心始终落在同一屏幕坐标，不会因为窗口缩放而漂移。
 */
class FanBallView(context: Context) : View(context) {

    data class FanItem(val id: String, val label: String)

    val items = listOf(
        FanItem("shot", "截图"),
        FanItem("quick", "随手写"),
        FanItem("library", "笔记库"),
        FanItem("search", "搜索"),
        FanItem("hide", "隐藏"),
    )

    var onTapBall: (() -> Unit)? = null
    var onLongPressBall: (() -> Unit)? = null
    var onAction: ((String) -> Unit)? = null
    var onCollapse: (() -> Unit)? = null
    var onDragStart: (() -> Unit)? = null
    var onDrag: ((Int, Int) -> Unit)? = null
    var onDragEnd: (() -> Unit)? = null

    var expanded = false
        private set

    private val density = resources.displayMetrics.density
    private fun dp(v: Float) = v * density

    private var ballCx = 0f
    private var ballCy = 0f
    private var ballSizeDp = 60f // 球直径 dp（设置页 40..84 可调）
    private val ballR: Float get() = ballSizeDp / 2f * density
    private var styleMode = "gradient" // gradient 渐变蓝 / ink 墨黑（两套都是半透明多段渐变）
    private var ballOpacity = 0.70f // 只作用于球体，扇形按钮保持清晰不透明

    /** 设置页调整悬浮球大小后调用：收起态重新按新球径布局。 */
    fun setBallSizeDp(v: Float) {
        ballSizeDp = v.coerceIn(32f, 96f)
        if (!expanded) setCollapsed()
        invalidate()
    }

    /** 设置页切换球体样式（已把 auto 解析成 gradient / ink）。 */
    fun setBallStyle(mode: String) {
        styleMode = if (mode == "ink") "ink" else "gradient"
        invalidate()
    }

    /** 球体不透明度（30..100）。用图层透明实现，避免把展开的扇形选项一起变淡。 */
    fun setBallOpacity(percent: Int) {
        ballOpacity = percent.coerceIn(30, 100) / 100f
        invalidate()
    }

    private var itemCenters: List<PointF> = emptyList()
    private var itemR = 24f * density
    private var pressedIdx = -1

    private val touchSlop = ViewConfiguration.get(context).scaledTouchSlop
    private val longMs = 260L

    // 手势状态（收起态拖动球 / 展开态拖动球、点选项共用）
    private var downRawX = 0f
    private var downRawY = 0f
    private var dragging = false
    private var longFired = false
    private var pressed = false
    private var downOnBall = false // 展开态按在球上（可拖球；不拖松手=收起）
    private var blankDown = false  // 展开态按在空白处，抬手收起

    private val longRunnable = Runnable {
        longFired = true
        pressed = false
        invalidate()
        onLongPressBall?.invoke()
    }

    // ---- 标记位图：和桌面 kj_mark_light.png 同源（白 KJ + 青色行星）----
    private val mark: Bitmap? = runCatching {
        BitmapFactory.decodeResource(resources, R.drawable.ic_kj_mark)
    }.getOrNull()

    // ---- 画笔 ----
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { isFilterBitmap = true }
    private val stroke = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val arcRect = RectF()

    private val textPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        typeface = Typeface.create("sans-serif-black", Typeface.BOLD)
        textAlign = Paint.Align.CENTER
    }

    private val itemShadow = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0x1F0D1726 }
    private val itemFill = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.WHITE }
    private val itemFillPressed = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFFE8F0FF.toInt() }
    private val itemStroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeWidth = dp(1.2f)
        color = 0xFFC7D3E2.toInt()
    }
    /** 展开项蓝色单线图标画笔（圆头圆角，线条柔化）。 */
    private val iconStroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
        color = 0xFF1A5FE8.toInt()
    }
    private val itemText = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = 0xFF1A5FE8.toInt()
        textAlign = Paint.Align.CENTER
        typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
    }

    init {
        setCollapsed()
    }

    fun setCollapsed() {
        expanded = false
        itemCenters = emptyList()
        pressedIdx = -1
        ballCx = dp((ballSizeDp + 4f) / 2f)
        ballCy = dp((ballSizeDp + 4f) / 2f)
        pressed = false
        dragging = false
        downOnBall = false
        blankDown = false
        removeCallbacks(longRunnable)
        invalidate()
    }

    /**
     * 展开 → 收起的过渡：先隐去扇形，但保留球心在「全屏坐标」里的位置。
     * 随后 WindowManager 把窗口缩回小球大小时，onSizeChanged 会把球心换算到小球窗口中心，
     * 屏幕坐标不变，避免收起瞬间球闪到屏幕左上角或乱飘。
     */
    fun beginCollapse() {
        expanded = false
        itemCenters = emptyList()
        pressedIdx = -1
        pressed = false
        dragging = false
        downOnBall = false
        blankDown = false
        removeCallbacks(longRunnable)
        invalidate()
    }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        super.onSizeChanged(w, h, oldw, oldh)
        // 收起态窗口尺寸 = 球窗口大小：球心永远等于当前窗口中心
        if (!expanded && w > 0 && h > 0) {
            ballCx = w / 2f
            ballCy = h / 2f
        }
    }

    /**
     * 收起后的兜底校准：如果窗口尺寸已经缩回小球大小（onSizeChanged 没触发也能校正），
     * 把球心对齐到窗口中心；窗口还是收起尺寸时才会生效，不会误改全屏过渡帧。
     */
    fun syncCollapsedCenter() {
        if (expanded) return
        val small = dp(ballSizeDp + 4f) + 1f
        if (width > 0 && height > 0 && width <= small && height <= small) {
            ballCx = width / 2f
            ballCy = height / 2f
            invalidate()
        }
    }

    private var expandedDist = 0f

    fun setExpanded(cx: Float, cy: Float, anglesDeg: List<Float>, dist: Float, itemRadius: Float) {
        expanded = true
        removeCallbacks(longRunnable)
        ballCx = cx
        ballCy = cy
        expandedDist = dist
        itemR = itemRadius
        pressedIdx = -1
        pressed = false
        dragging = false
        downOnBall = false
        blankDown = false
        longFired = true // 展开后手指抬起不再触发「单击截图」
        updateExpandedBall(cx, cy, anglesDeg)
    }

    /** 展开态拖动球：球心和 5 个选项的落点一起更新，菜单跟着球走且始终朝屏幕内侧展开。 */
    fun updateExpandedBall(cx: Float, cy: Float, anglesDeg: List<Float>) {
        if (!expanded) return
        ballCx = cx
        ballCy = cy
        itemCenters = anglesDeg.map { a ->
            val rad = Math.toRadians(a.toDouble())
            PointF(cx + (cos(rad) * expandedDist).toFloat(), cy + (sin(rad) * expandedDist).toFloat())
        }
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        drawBall(canvas, ballCx, ballCy, ballR)

        if (expanded) {
            for (i in itemCenters.indices) {
                val c = itemCenters[i]
                val isPressed = i == pressedIdx
                canvas.drawCircle(c.x, c.y + dp(2f), itemR, itemShadow)
                canvas.drawCircle(c.x, c.y, itemR, if (isPressed) itemFillPressed else itemFill)
                canvas.drawCircle(c.x, c.y, itemR - itemStroke.strokeWidth / 2f, itemStroke)
                // 展开项用蓝色单线图标（和桌面扇形一致），不再用文字；
                // 造型全部走大圆角 / 圆弧，线条 round cap，整体柔化一圈。
                drawItemIcon(canvas, i, c.x, c.y)
            }
        }
    }

    /**
     * 展开项图标（24×24 网格绘制，线宽 1.7dp，圆头圆角），顺序与 items 对应：
     *   0 截图 = 大圆角取景框 + 中心小镜头
     *   1 随手写 = 圆润的斜铅笔（笔杆 + 笔箍）
     *   2 笔记库 = 两张错位叠放的圆角卡片
     *   3 搜索 = 放大镜
     *   4 隐藏 = 眼睛轮廓 + 斜杠
     */
    private fun drawItemIcon(canvas: Canvas, idx: Int, cx: Float, cy: Float) {
        val side = itemR * 0.94f
        val u = side / 24f
        val ox = cx - side / 2f
        val oy = cy - side / 2f
        iconStroke.color = 0xFF1A5FE8.toInt()
        iconStroke.strokeWidth = maxOf(dp(1.6f), itemR * 0.072f)

        fun px(x: Float) = ox + x * u
        fun py(y: Float) = oy + y * u
        fun p(x: Float, y: Float) = PointF(px(x), py(y))

        when (idx) {
            0 -> {
                // 截图：大圆角取景框 + 中心小镜头
                val r = 4.6f * u
                arcRect.set(px(3.4f), py(5.0f), px(20.6f), py(19.0f))
                canvas.drawRoundRect(arcRect, r, r, iconStroke)
                canvas.drawCircle(px(12.0f), py(12.0f), 2.3f * u, iconStroke)
            }
            1 -> {
                // 随手写：圆润铅笔
                val body = Path().apply {
                    moveTo(px(4.6f), py(19.4f))
                    lineTo(px(5.6f), py(15.4f))
                    lineTo(px(15.6f), py(5.4f))
                    quadTo(px(16.6f), py(4.4f), px(17.7f), py(5.5f))
                    lineTo(px(18.5f), py(6.3f))
                    quadTo(px(19.6f), py(7.4f), px(18.6f), py(8.4f))
                    lineTo(px(8.6f), py(18.4f))
                    close()
                }
                canvas.drawPath(body, iconStroke)
                canvas.drawLine(px(13.7f), py(7.3f), px(16.7f), py(10.3f), iconStroke)
            }
            2 -> {
                // 笔记库：两张错位叠放的圆角卡片
                val r = 2.6f * u
                arcRect.set(px(8.6f), py(4.0f), px(20.8f), py(14.8f))
                canvas.drawRoundRect(arcRect, r, r, iconStroke)
                arcRect.set(px(3.4f), py(9.0f), px(15.6f), py(19.8f))
                canvas.drawRoundRect(arcRect, r, r, iconStroke)
            }
            3 -> {
                // 搜索：放大镜
                canvas.drawCircle(px(10.4f), py(10.4f), 5.6f * u, iconStroke)
                canvas.drawLine(px(14.6f), py(14.6f), px(20.2f), py(20.2f), iconStroke)
            }
            else -> {
                // 隐藏：圆眼 + 斜杠
                val eye = Path().apply {
                    moveTo(px(3.2f), py(12.0f))
                    quadTo(px(12.0f), py(4.0f), px(20.8f), py(12.0f))
                    quadTo(px(12.0f), py(20.0f), px(3.2f), py(12.0f))
                    close()
                }
                canvas.drawPath(eye, iconStroke)
                canvas.drawCircle(px(12.0f), py(12.0f), 2.6f * u, iconStroke)
                canvas.drawLine(px(5.2f), py(19.4f), px(18.8f), py(4.6f), iconStroke)
            }
        }
    }

    /**
     * 桌面 _paint_ball 的逐层复刻：
     * 落影 → 渐变球 → 左上高光 → 亮边 → 底部内阴影弧 → 顶部亮弧 → 按下光圈 → 标记。
     */
    private fun drawBall(canvas: Canvas, cx: Float, cy: Float, r: Float) {
        val d = r * 2f

        // 球体（落影 / 渐变 / 高光 / 亮边）作为一个图层统一做半透明，
        // 既不会把展开态扇形里的白色按钮和图标一起弄淡，也把白色 KJ 标记留在图层外保持清晰。
        val pad = r * 1.42f + dp(4f)
        val save = canvas.saveLayerAlpha(
            cx - pad, cy - pad, cx + pad, cy + pad,
            (ballOpacity * 255f).roundToInt().coerceIn(0, 255)
        )

        // 1) 落影：径向渐变，中心 (cx+r*0.02, cy+r*0.26) 半径 r*1.16；画在 (cx+r*0.02, cy+r*0.16) 半径 r*1.06
        fill.shader = RadialGradient(
            cx + r * 0.02f, cy + r * 0.26f, r * 1.16f,
            intArrayOf(
                Color.argb(74, 8, 26, 64),
                Color.argb(40, 8, 26, 64),
                Color.argb(0, 8, 26, 64),
            ),
            floatArrayOf(0f, 0.70f, 1f), Shader.TileMode.CLAMP,
        )
        canvas.drawCircle(cx + r * 0.02f, cy + r * 0.16f, r * 1.06f, fill)

        // 2) 球体：左上→右下 5 段半透明渐变（冷调冰蓝 → 天蓝 → 钴蓝 → 深靛；墨黑同理走青灰玻璃渐变），
        //    色标本身带一点透明度，就算设置里把球调到 100% 也不是一整块死板纯色。
        val stops = if (styleMode == "ink") {
            intArrayOf(
                Color.argb(224, 196, 214, 236),
                Color.argb(220, 130, 153, 184),
                Color.argb(216, 66, 86, 116),
                Color.argb(214, 28, 41, 63),
                Color.argb(210, 10, 17, 30),
            )
        } else {
            intArrayOf(
                Color.argb(230, 214, 236, 255),
                Color.argb(226, 140, 190, 255),
                Color.argb(222, 75, 134, 244),
                Color.argb(218, 43, 88, 206),
                Color.argb(214, 16, 46, 116),
            )
        }
        fill.shader = LinearGradient(
            cx - r, cy - r, cx + r, cy + r,
            stops,
            floatArrayOf(0f, 0.22f, 0.50f, 0.78f, 1f), Shader.TileMode.CLAMP,
        )
        canvas.drawCircle(cx, cy, r, fill)

        // 2b) 右下角一层冷青/淡紫反光，形成玻璃球的通透层次（避免看起来像纯色圆片）
        fill.shader = RadialGradient(
            cx + r * 0.42f, cy + r * 0.46f, r * 0.92f,
            intArrayOf(
                if (styleMode == "ink") Color.argb(52, 120, 196, 255) else Color.argb(66, 132, 228, 255),
                if (styleMode == "ink") Color.argb(20, 160, 186, 255) else Color.argb(26, 176, 188, 255),
                Color.argb(0, 255, 255, 255),
            ),
            floatArrayOf(0f, 0.55f, 1f), Shader.TileMode.CLAMP,
        )
        canvas.drawCircle(cx, cy, r, fill)

        // 3) 左上高光：径向渐变 中心 (cx-r*0.36, cy-r*0.44) 半径 r*1.12，白 alpha 105 → 0.52 alpha 30 → 1.0 alpha 0
        fill.shader = RadialGradient(
            cx - r * 0.36f, cy - r * 0.44f, r * 1.12f,
            intArrayOf(
                Color.argb(105, 255, 255, 255),
                Color.argb(30, 255, 255, 255),
                Color.argb(0, 255, 255, 255),
            ),
            floatArrayOf(0f, 0.52f, 1f), Shader.TileMode.CLAMP,
        )
        canvas.drawCircle(cx, cy, r, fill)
        fill.shader = null

        // 4) 亮边：白 alpha 60 宽 1.0dp
        stroke.color = Color.argb(60, 255, 255, 255)
        stroke.strokeWidth = 1.0f * density
        canvas.drawCircle(cx, cy, r - stroke.strokeWidth / 2f, stroke)

        // 5) 底部内阴影弧：(3,18,52,66) 宽 max(1.2dp, d*0.024)，Qt 208°..332° → Android start 28° sweep 124°
        stroke.color = Color.argb(66, 3, 18, 52)
        stroke.strokeWidth = maxOf(1.2f * density, d * 0.024f)
        val sw1 = stroke.strokeWidth
        arcRect.set(cx - r + sw1 / 2f, cy - r + sw1 / 2f, cx + r - sw1 / 2f, cy + r - sw1 / 2f)
        canvas.drawArc(arcRect, 28f, 124f, false, stroke)

        // 6) 顶部亮弧：白 alpha 104 宽 max(1.1dp, d*0.020)，Qt 36°..144° → Android start 216° sweep 108°
        stroke.color = Color.argb(104, 255, 255, 255)
        stroke.strokeWidth = maxOf(1.1f * density, d * 0.020f)
        val sw2 = stroke.strokeWidth
        arcRect.set(cx - r + sw2 / 2f, cy - r + sw2 / 2f, cx + r - sw2 / 2f, cy + r - sw2 / 2f)
        canvas.drawArc(arcRect, 216f, 108f, false, stroke)

        // 7) 按下/悬停光圈：白 alpha 70
        if (pressed) {
            stroke.color = Color.argb(70, 255, 255, 255)
            stroke.strokeWidth = 2f * density
            canvas.drawCircle(cx, cy, r + 1.5f * density, stroke)
        }

        canvas.restoreToCount(save)

        // 8) 标记：画在半透明球体图层之外，略带跟随但不低于 86% 不透明，白底上也能看清
        //    宽 = d * ratio（d<68dp 用 0.56，否则 0.52），居中
        val markAlpha = (0.82f + 0.18f * ballOpacity).coerceIn(0.86f, 1f)
        val markAlphaInt = (markAlpha * 255f).roundToInt().coerceIn(0, 255)
        val m = mark
        if (m != null) {
            val ratio = if (d < 68f * density) 0.56f else 0.52f
            val side = d * ratio
            arcRect.set(cx - side / 2f, cy - side / 2f, cx + side / 2f, cy + side / 2f)
            fill.alpha = markAlphaInt
            canvas.drawBitmap(m, null, arcRect, fill)
            fill.alpha = 255
        } else {
            // 兜底：资源没加载到时至少有个白色 K，不至于空球
            textPaint.textSize = r * 1.05f
            val fm = textPaint.fontMetrics
            textPaint.alpha = markAlphaInt
            canvas.drawText("K", cx, cy - (fm.ascent + fm.descent) / 2f, textPaint)
            textPaint.alpha = 255
        }
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        return if (expanded) handleExpanded(e) else handleCollapsed(e)
    }

    private fun handleCollapsed(e: MotionEvent): Boolean {
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                downRawX = e.rawX
                downRawY = e.rawY
                dragging = false
                longFired = false
                pressed = true
                removeCallbacks(longRunnable)
                postDelayed(longRunnable, longMs)
                invalidate()
            }

            MotionEvent.ACTION_MOVE -> {
                val dx = e.rawX - downRawX
                val dy = e.rawY - downRawY
                if (!dragging && !longFired && hypot(dx, dy) > touchSlop) {
                    // 超过 touchSlop 才升级成拖动；这样短按不会被手指抖动误判成拖动
                    dragging = true
                    pressed = false
                    removeCallbacks(longRunnable)
                    onDragStart?.invoke()
                    invalidate()
                }
                if (dragging) onDrag?.invoke(dx.toInt(), dy.toInt())
            }

            MotionEvent.ACTION_UP -> {
                removeCallbacks(longRunnable)
                val wasDragging = dragging
                val wasLong = longFired
                dragging = false
                pressed = false
                invalidate()
                if (wasDragging) {
                    onDragEnd?.invoke()
                } else if (!wasLong) {
                    onTapBall?.invoke()
                }
            }

            MotionEvent.ACTION_CANCEL -> {
                removeCallbacks(longRunnable)
                if (dragging) onDragEnd?.invoke()
                dragging = false
                pressed = false
                invalidate()
            }
        }
        return true
    }

    private fun handleExpanded(e: MotionEvent): Boolean {
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                val x = e.x
                val y = e.y
                pressedIdx = -1
                downOnBall = false
                blankDown = false
                var hit = -1
                for (i in itemCenters.indices) {
                    val c = itemCenters[i]
                    if (hypot(x - c.x, y - c.y) <= itemR + dp(8f)) {
                        hit = i
                        break
                    }
                }
                if (hit >= 0) {
                    pressedIdx = hit
                    invalidate()
                } else if (hypot(x - ballCx, y - ballCy) <= ballR + dp(10f)) {
                    // 按在球上：先进入「可拖球」状态；超过 touchSlop 就拖球+菜单一起移动，
                    // 没拖动直接松手则收起子界面（球留在原地，不再乱飘）。
                    downOnBall = true
                    dragging = false
                    pressed = true
                    downRawX = e.rawX
                    downRawY = e.rawY
                    invalidate()
                } else {
                    // 按空白处：抬手再收起，避免手指还按着就缩放窗口导致事件错乱
                    blankDown = true
                    invalidate()
                }
            }

            MotionEvent.ACTION_MOVE -> {
                if (downOnBall) {
                    val dx = e.rawX - downRawX
                    val dy = e.rawY - downRawY
                    if (!dragging && hypot(dx, dy) > touchSlop) {
                        dragging = true
                        pressed = false
                        onDragStart?.invoke()
                        invalidate()
                    }
                    if (dragging) onDrag?.invoke(dx.toInt(), dy.toInt())
                } else if (pressedIdx >= 0) {
                    val c = itemCenters[pressedIdx]
                    if (hypot(e.x - c.x, e.y - c.y) > itemR + dp(16f)) {
                        pressedIdx = -1
                        invalidate()
                    }
                }
            }

            MotionEvent.ACTION_UP -> {
                val i = pressedIdx
                val wasDragging = dragging
                val wasOnBall = downOnBall
                val wasBlank = blankDown
                pressedIdx = -1
                dragging = false
                downOnBall = false
                blankDown = false
                pressed = false
                invalidate()
                when {
                    wasDragging -> onDragEnd?.invoke()
                    i >= 0 && i < itemCenters.size -> {
                        val c = itemCenters[i]
                        if (hypot(e.x - c.x, e.y - c.y) <= itemR + dp(14f)) {
                            onAction?.invoke(items[i].id)
                        }
                    }
                    wasOnBall || wasBlank -> onCollapse?.invoke()
                }
            }

            MotionEvent.ACTION_CANCEL -> {
                val wasDragging = dragging
                pressedIdx = -1
                dragging = false
                downOnBall = false
                blankDown = false
                pressed = false
                invalidate()
                if (wasDragging) onDragEnd?.invoke()
            }
        }
        return true
    }
}