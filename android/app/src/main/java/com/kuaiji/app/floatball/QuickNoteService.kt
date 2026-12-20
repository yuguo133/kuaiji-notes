package com.kuaiji.app.floatball

import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.IBinder
import android.provider.Settings
import android.text.InputType
import android.util.TypedValue
import android.view.Gravity
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import com.kuaiji.app.KuaijiApp
import com.kuaiji.app.data.NoteBus
import com.kuaiji.app.util.Dates
import com.kuaiji.app.util.TextUtil

/** 桌面 QuickNote 的手机版：悬浮球旁的独立小浮窗编辑器，回车直接存入笔记库（分类「灵光一现」），不打开主界面。 */
class QuickNoteService : android.app.Service() {

    companion object {
        const val ACTION_OPEN = "com.kuaiji.quicknote.OPEN"

        fun start(ctx: Context): Boolean {
            if (!Settings.canDrawOverlays(ctx)) return false
            return try {
                val i = Intent(ctx, QuickNoteService::class.java).setAction(ACTION_OPEN)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                ctx.startService(i)
                true
            } catch (_: Throwable) {
                false
            }
        }
    }

    private var wm: WindowManager? = null
    private var root: View? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!Settings.canDrawOverlays(this)) {
            toast("需要「显示在其他应用上层」权限才能用随手写浮窗")
            stopSelf()
            return START_NOT_STICKY
        }
        if (root == null) showWindow()
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        root?.let { try { wm?.removeView(it) } catch (_: Throwable) {} }
        root = null
        super.onDestroy()
    }

    private fun dp(v: Int): Int = (v * resources.displayMetrics.density + 0.5f).toInt()

    private fun showWindow() {
        val wm = getSystemService(WINDOW_SERVICE) as WindowManager
        this.wm = wm
        val density = resources.displayMetrics.density
        val width = (resources.displayMetrics.widthPixels - 28 * density).toInt().coerceAtLeast(dp(240))

        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(12), dp(16), dp(12))
            background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 20f * density
                setColor(Color.WHITE)
                setStroke((1.2f * density).toInt(), Color.parseColor("#C7D3E2"))
            }
            elevation = 12f * density
        }

        val titleRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        titleRow.addView(TextView(this).apply {
            text = "随手写 · 直接进笔记库"
            setTextColor(Color.parseColor("#5A6B7F"))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        })
        val close = TextView(this).apply {
            text = "关闭"
            setTextColor(Color.parseColor("#5A6B7F"))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
            setPadding(dp(10), dp(4), dp(2), dp(4))
            setOnClickListener { stopSelf() }
        }
        titleRow.addView(close)
        card.addView(titleRow)

        val edit = EditText(this).apply {
            hint = "突然想到什么？直接写…\n回车存入 · Shift+回车换行 · Esc 关闭"
            setHintTextColor(Color.parseColor("#8194A8"))
            setTextColor(Color.parseColor("#0D1726"))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 16f)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE
            minLines = 3
            maxLines = 8
            setBackgroundColor(Color.TRANSPARENT)
            setPadding(0, dp(10), 0, dp(8))
            setOnKeyListener { _, keyCode, event ->
                if (event.action == KeyEvent.ACTION_DOWN && keyCode == KeyEvent.KEYCODE_ENTER) {
                    if (event.isShiftPressed) {
                        append("\n"); true
                    } else {
                        saveAndClose(text.toString()); true
                    }
                } else if (event.action == KeyEvent.ACTION_DOWN && keyCode == KeyEvent.KEYCODE_ESCAPE) {
                    stopSelf(); true
                } else false
            }
        }
        card.addView(edit)

        val bottom = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val hint = TextView(this).apply {
            text = "不用打开主界面 · 存入笔记库 · 灵光一现"
            setTextColor(Color.parseColor("#8194A8"))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 10.5f)
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }
        bottom.addView(hint)
        val save = Button(this).apply {
            text = "存入"
            isAllCaps = false
            setTextColor(Color.WHITE)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
            background = GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                cornerRadius = 12f * density
                setColor(Color.parseColor("#1A5FE8"))
            }
            setPadding(dp(18), dp(6), dp(18), dp(6))
            setOnClickListener { saveAndClose(edit.text.toString()) }
        }
        bottom.addView(save)
        card.addView(bottom)

        val params = WindowManager.LayoutParams(
            width,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
            y = (resources.displayMetrics.heightPixels * 0.22f).toInt()
            softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE or WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE
        }
        try {
            wm.addView(card, params)
        } catch (t: Throwable) {
            toast("随手写浮窗打不开：${t.message}")
            stopSelf()
            return
        }
        root = card
        edit.requestFocus()
        card.postDelayed({
            try {
                val imm = getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager
                imm.showSoftInput(edit, InputMethodManager.SHOW_IMPLICIT)
            } catch (_: Throwable) {
            }
        }, 180)
    }

    private fun saveAndClose(text: String) {
        val t = text.trim()
        if (t.isEmpty()) {
            toast("还没写内容")
            return
        }
        val store = (application as KuaijiApp).store
        store.add(TextUtil.titleFromBody(t), t, "灵光一现", null, "{}", emptyList(), dueAt = Dates.parseDue(t))
        NoteBus.notifyChanged()
        toast("已存入笔记库 · ${TextUtil.charCount(t)} 字")
        stopSelf()
    }

    private fun toast(msg: String) {
        try { Toast.makeText(applicationContext, msg, Toast.LENGTH_SHORT).show() } catch (_: Throwable) {}
    }
}
