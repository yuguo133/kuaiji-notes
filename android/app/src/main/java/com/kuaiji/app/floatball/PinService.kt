package com.kuaiji.app.floatball

import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.IBinder
import android.provider.Settings
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast

/** 桌面 pin_window 的手机版：把文字/原图贴在屏幕最上层；可拖动、切换文字/原图、调透明度、关闭。 */
class PinService : android.app.Service() {

    companion object {
        const val EXTRA_TITLE = "pin_title"
        const val EXTRA_TEXT = "pin_text"
        const val EXTRA_IMAGE = "pin_image"

        fun start(ctx: Context, title: String, text: String, imagePath: String?) {
            if (!Settings.canDrawOverlays(ctx)) return
            val i = Intent(ctx, PinService::class.java)
                .putExtra(EXTRA_TITLE, title)
                .putExtra(EXTRA_TEXT, text)
                .putExtra(EXTRA_IMAGE, imagePath)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            try { ctx.startService(i) } catch (_: Throwable) {}
        }
    }

    private var wm: WindowManager? = null
    private var root: View? = null
    private var params: WindowManager.LayoutParams? = null
    private var showingText = true
    private val opacities = floatArrayOf(1f, 0.85f, 0.7f, 0.55f, 0.4f)
    private var opIdx = 0
    private var downRawX = 0f
    private var downRawY = 0f
    private var startX = 0
    private var startY = 0

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!Settings.canDrawOverlays(this)) {
            toast("需要「显示在其他应用上层」权限")
            stopSelf(); return START_NOT_STICKY
        }
        val title = intent?.getStringExtra(EXTRA_TITLE).orEmpty()
        val bodyText = intent?.getStringExtra(EXTRA_TEXT).orEmpty()
        val imagePath = intent?.getStringExtra(EXTRA_IMAGE)
        if (bodyText.isBlank() && imagePath.isNullOrBlank()) {
            stopSelf(); return START_NOT_STICKY
        }
        root?.let { try { wm?.removeView(it) } catch (_: Throwable) {} }
        show(title, bodyText, imagePath)
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        root?.let { try { wm?.removeView(it) } catch (_: Throwable) {} }
        root = null
        super.onDestroy()
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density + 0.5f).toInt()

    private fun show(title: String, bodyText: String, imagePath: String?) {
        val wm = getSystemService(WINDOW_SERVICE) as WindowManager
        this.wm = wm
        val density = resources.displayMetrics.density
        val screenW = resources.displayMetrics.widthPixels
        val cardW = minOf(dp(300), screenW - dp(24))

        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 16f * density
                setColor(Color.parseColor("#F2FFFFFF"))
                setStroke((1.2f * density).toInt(), Color.parseColor("#9BBCF2"))
            }
            elevation = 10f * density
            setPadding(dp(12), dp(8), dp(12), dp(12))
        }

        val bar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val label = TextView(this).apply {
            text = if (title.isBlank()) "快记 · 贴屏" else "快记 · $title"
            setTextColor(Color.parseColor("#5A6B7F"))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f)
            maxLines = 1
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }
        bar.addView(label)
        if (!imagePath.isNullOrBlank() && bodyText.isNotBlank()) {
            val toggle = TextView(this).apply {
                text = "换图"
                setTextColor(Color.parseColor("#1A5FE8"))
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f)
                setPadding(dp(8), dp(4), dp(6), dp(4))
                setOnClickListener {
                    showingText = !showingText
                    (card.getChildAt(1))?.let { child ->
                        if (child is ImageView) {
                            child.visibility = if (showingText) View.GONE else View.VISIBLE
                        } else if (child is android.widget.ScrollView) {
                            child.visibility = if (showingText) View.VISIBLE else View.GONE
                        }
                    }
                    text = if (showingText) "换图" else "看字"
                }
            }
            bar.addView(toggle)
        }
        val opacity = TextView(this).apply {
            text = "透明"
            setTextColor(Color.parseColor("#1A5FE8"))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f)
            setPadding(dp(8), dp(4), dp(6), dp(4))
            setOnClickListener {
                opIdx = (opIdx + 1) % opacities.size
                card.alpha = opacities[opIdx]
                toast("透明度 ${(opacities[opIdx] * 100).toInt()}%")
            }
        }
        bar.addView(opacity)
        val close = TextView(this).apply {
            text = "关闭"
            setTextColor(Color.parseColor("#CC2A1E"))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f)
            setPadding(dp(8), dp(4), dp(2), dp(4))
            setOnClickListener { stopSelf() }
        }
        bar.addView(close)
        card.addView(bar)

        val textScroll = android.widget.ScrollView(this).apply {
            visibility = if (showingText) View.VISIBLE else View.GONE
            layoutParams = LinearLayout.LayoutParams(cardW, LinearLayout.LayoutParams.WRAP_CONTENT)
        }
        val tv = TextView(this).apply {
            setTextColor(Color.parseColor("#0D1726"))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
            setLineSpacing(0f, 1.25f)
            text = if (title.isNotBlank()) title + "\n\n" + bodyText else bodyText
            setPadding(0, dp(8), 0, dp(2))
            maxLines = 12
        }
        textScroll.addView(tv)
        card.addView(textScroll)

        if (!imagePath.isNullOrBlank()) {
            val bmp = try { BitmapFactory.decodeFile(imagePath) } catch (_: Throwable) { null }
            if (bmp != null) {
                val ratio = bmp.height.toFloat() / bmp.width.coerceAtLeast(1)
                val h = (cardW * ratio).toInt().coerceIn(dp(80), dp(460))
                val iv = ImageView(this).apply {
                    setImageBitmap(bmp)
                    scaleType = ImageView.ScaleType.FIT_CENTER
                    visibility = if (showingText && bodyText.isNotBlank()) View.GONE else View.VISIBLE
                    layoutParams = LinearLayout.LayoutParams(cardW, h).apply { topMargin = dp(6) }
                }
                card.addView(iv)
            }
        }

        val params = WindowManager.LayoutParams(
            cardW,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = dp(16)
            y = (resources.displayMetrics.heightPixels * 0.25f).toInt()
        }
        this.params = params

        // 拖动：按住卡片空白/文字区域拖动；按钮点击不触发拖动
        card.setOnTouchListener { _, e ->
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    downRawX = e.rawX; downRawY = e.rawY
                    startX = params.x; startY = params.y
                    false
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = e.rawX - downRawX
                    val dy = e.rawY - downRawY
                    if (kotlin.math.abs(dx) > dp(4) || kotlin.math.abs(dy) > dp(4)) {
                        params.x = (startX + dx).toInt().coerceAtLeast(0)
                        params.y = (startY + dy).toInt().coerceAtLeast(0)
                        try { wm.updateViewLayout(card, params) } catch (_: Throwable) {}
                        true
                    } else false
                }
                else -> false
            }
        }
        try {
            wm.addView(card, params)
            root = card
        } catch (t: Throwable) {
            toast("贴屏失败：${t.message}")
            stopSelf()
        }
    }

    private fun toast(msg: String) {
        try { Toast.makeText(applicationContext, msg, Toast.LENGTH_SHORT).show() } catch (_: Throwable) {}
    }
}
