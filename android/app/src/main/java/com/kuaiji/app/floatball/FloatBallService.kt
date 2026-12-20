package com.kuaiji.app.floatball

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.content.res.Configuration
import android.graphics.PixelFormat
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.util.DisplayMetrics
import android.view.Gravity
import android.view.WindowManager
import android.widget.Toast
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.kuaiji.app.R
import com.kuaiji.app.data.AppSettings
import com.kuaiji.app.capture.CaptureActivity
import com.kuaiji.app.ui.MainActivity

/**
 * 悬浮球常驻服务：
 * - 用 TYPE_APPLICATION_OVERLAY 窗口把 FanBallView 画在所有应用上面
 * - 收起态窗口 = 球大小（60dp+4dp 余量），拖动只移动这个小窗口
 * - 长按展开时把窗口临时铺满全屏（透明底），坐标系与屏幕 1:1，画出扇形菜单；
 *   拖动球时球和扇形菜单一起移动，收起时窗口缩回球大小、球停在原屏幕坐标不漂移
 * - 单击 → 透明页 CaptureActivity 要截屏授权 → ScreenCaptureService 截屏识字
 */
class FloatBallService : Service() {

    companion object {
        const val ACTION_START = "com.kuaiji.floatball.START"
        const val ACTION_STOP = "com.kuaiji.floatball.STOP"
        private const val CHANNEL_ID = "kuaiji_float"
        private const val NOTIF_ID = 1001
        private const val PREFS = "kuaiji_float"

        @Volatile
        var isRunning = false
            private set

        fun start(ctx: Context) {
            val i = Intent(ctx, FloatBallService::class.java).setAction(ACTION_START)
            ContextCompat.startForegroundService(ctx, i)
        }

        fun stop(ctx: Context) {
            ctx.stopService(Intent(ctx, FloatBallService::class.java))
        }

        /**
         * 悬浮球展开时的 5 个扇形角度（度，安卓坐标系：0° 向右，90° 向下，-90° 向上）。
         * 返回顺序与 FanBallView.items 一致；所有分支都按屏幕 x 坐标从左到右排列，
         * 扇面永远朝屏幕内侧展开：球在屏幕上半区时朝下，下半区时朝上，靠左右边时朝对应内侧收拢。
         */
        fun fanAngles(up: Boolean, nearLeft: Boolean, nearRight: Boolean): List<Float> = when {
            up && nearLeft -> listOf(-88f, -70f, -52f, -34f, -16f)
            up && nearRight -> listOf(-164f, -146f, -128f, -110f, -92f)
            up -> listOf(-162f, -126f, -90f, -54f, -18f)
            !up && nearLeft -> listOf(88f, 70f, 52f, 34f, 16f)
            !up && nearRight -> listOf(164f, 146f, 128f, 110f, 92f)
            else -> listOf(162f, 126f, 90f, 54f, 18f)
        }

        /** 按球心当前屏幕坐标选扇形角度：拖动球时重新调用，菜单永远跟着球并朝屏幕内侧展开。 */
        fun fanAnglesAt(cx: Float, cy: Float, screenW: Int, screenH: Int, edgePx: Float): List<Float> {
            val up = cy > screenH / 2f
            val nearLeft = cx < edgePx
            val nearRight = screenW - cx < edgePx
            return fanAngles(up, nearLeft, nearRight)
        }

        /** 球窗口左上角坐标夹到屏幕内（收起 / 展开拖动共用的同一套屏幕坐标）。 */
        fun clampBallX(x: Int, screenW: Int, ballSize: Int): Int =
            x.coerceIn(0, maxOf(0, screenW - ballSize))

        fun clampBallY(y: Int, screenH: Int, ballSize: Int): Int =
            y.coerceIn(0, maxOf(0, screenH - ballSize))

        /** 设置页改了球体大小/样式/透明度后，球在运行时立刻按新设置重画。 */
        fun refresh(ctx: Context) {
            if (!isRunning) return
            try {
                ContextCompat.startForegroundService(
                    ctx.applicationContext,
                    Intent(ctx, FloatBallService::class.java).setAction(ACTION_START)
                )
            } catch (_: Throwable) {
            }
        }
    }

    private lateinit var wm: WindowManager
    private var view: FanBallView? = null
    private lateinit var params: WindowManager.LayoutParams
    private val main = Handler(Looper.getMainLooper())

    private var screenW = 0
    private var screenH = 0
    private var ballSize = 0
    private var ballX = 0 // 收起态时球窗口左上角的屏幕坐标
    private var ballY = 0
    private var expanded = false
    private var dragBaseX = 0
    private var dragBaseY = 0

    private val autoCollapse = Runnable { collapse() }

    private fun dp(v: Float): Int = (v * resources.displayMetrics.density + 0.5f).toInt()

    override fun onCreate() {
        super.onCreate()
        isRunning = true
        wm = getSystemService(WINDOW_SERVICE) as WindowManager
        ballSize = windowSizePx()
        updateScreenSize()
        ensureChannel()
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            removeBall()
            stopSelf()
            return START_NOT_STICKY
        }
        startForegroundCompat()
        if (view == null) addBall() else applySettings()
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        isRunning = false
        removeBall()
        super.onDestroy()
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        if (expanded) collapse()
        updateScreenSize()
        moveBall(ballX, ballY)
    }

    // ------------------------------------------------------------- 窗口管理

    /** 悬浮球窗口边长 = 球直径 + 4dp 余量（给落影/亮边留位置）。 */
    private fun windowSizePx(): Int = dp(AppSettings.floatSizeDp + 4f)

    private fun applyBallStyle(v: FanBallView) {
        v.setBallSizeDp(AppSettings.floatSizeDp.toFloat())
        v.setBallStyle(AppSettings.resolvedBallStyle())
        // 透明度只作用在球体图层上（扇形按钮保持清晰），不再把整张视图设 alpha
        v.setBallOpacity(AppSettings.floatOpacity)
        v.alpha = 1f
    }

    private fun applySettings() {
        val v = view ?: return
        if (expanded) collapse()
        applyBallStyle(v)
        val newSize = windowSizePx()
        if (newSize != ballSize) {
            ballSize = newSize
            params.width = ballSize
            params.height = ballSize
            ballX = clampBallX(ballX, screenW, ballSize)
            ballY = clampBallY(ballY, screenH, ballSize)
            params.x = ballX
            params.y = ballY
            try {
                wm.updateViewLayout(v, params)
            } catch (_: Throwable) {
            }
        }
        v.invalidate()
    }

    private fun addBall() {
        val prefs = getSharedPreferences(PREFS, MODE_PRIVATE)
        var x = prefs.getInt("x", -1)
        var y = prefs.getInt("y", -1)
        if (x < 0 || y < 0) {
            x = screenW - dp(72f)
            y = (screenH * 0.62f).toInt()
        }
        ballX = clampBallX(x, screenW, ballSize)
        ballY = clampBallY(y, screenH, ballSize)

        params = WindowManager.LayoutParams(
            ballSize, ballSize,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            this.x = ballX
            this.y = ballY
            // 悬浮窗统一用整屏左上角作坐标原点，避免窗口放大/缩小时被状态栏、导航栏、刘海二次挤偏
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                fitInsetsTypes = 0
                layoutInDisplayCutoutMode =
                    WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
            } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                layoutInDisplayCutoutMode =
                    WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
            }
        }

        val v = FanBallView(this)
        applyBallStyle(v)
        v.onTapBall = { launchCapture() }
        v.onLongPressBall = { expand() }
        v.onAction = { id -> handleAction(id) }
        v.onCollapse = { collapse() }
        v.onDragStart = {
            dragBaseX = ballX
            dragBaseY = ballY
            main.removeCallbacks(autoCollapse)
        }
        v.onDrag = { dx, dy -> moveBall(dragBaseX + dx, dragBaseY + dy) }
        v.onDragEnd = {
            savePos()
            if (expanded) scheduleAutoCollapse()
        }
        view = v
        try {
            wm.addView(v, params)
        } catch (t: Throwable) {
            view = null
            toast("悬浮球加不上：${t.message}")
            stopSelf()
        }
    }

    private fun moveBall(x: Int, y: Int) {
        val v = view ?: return
        ballX = clampBallX(x, screenW, ballSize)
        ballY = clampBallY(y, screenH, ballSize)
        if (expanded) {
            // 展开态窗口铺满全屏（窗口本身不动），只更新球心并让扇形选项跟着球心重排
            val cx = ballX + ballSize / 2f
            val cy = ballY + ballSize / 2f
            v.updateExpandedBall(cx, cy, fanAnglesAt(cx, cy, screenW, screenH, dp(130f).toFloat()))
        } else {
            params.x = ballX
            params.y = ballY
            try {
                wm.updateViewLayout(v, params)
            } catch (_: Throwable) {
            }
        }
    }

    private fun savePos() {
        getSharedPreferences(PREFS, MODE_PRIVATE).edit()
            .putInt("x", ballX)
            .putInt("y", ballY)
            .apply()
    }

    private fun removeBall() {
        main.removeCallbacks(autoCollapse)
        val v = view ?: return
        view = null
        expanded = false
        try {
            wm.removeView(v)
        } catch (_: Throwable) {
        }
    }

    // ------------------------------------------------------------- 扇形展开

    private fun expand() {
        val v = view ?: return
        if (expanded) return
        updateScreenSize()

        // 球的屏幕中心（全屏窗口下视图局部坐标 = 屏幕坐标）
        val cx = ballX + ballSize / 2f
        val cy = ballY + ballSize / 2f

        // 5 个选项的扇形角度（安卓坐标系：y 向下，负角=向上）。
        // 顺序固定为 items 的顺序（截图→随手写→笔记库→搜索→隐藏），且由 fanAngles 保证
        // 屏幕上「从左到右」依次是 1→5，并朝屏幕内侧展开。
        val angles: List<Float> = fanAnglesAt(cx, cy, screenW, screenH, dp(130f).toFloat())

        expanded = true
        // 展开窗口直接铺满整屏（透明底）：不再依赖 300dp 小窗口的裁剪/夹取，
        // 球心就是屏幕坐标，拖动时球与 5 个选项一起重排，收起时直接缩回球窗口。
        params.width = screenW
        params.height = screenH
        params.x = 0
        params.y = 0
        try {
            wm.updateViewLayout(v, params)
        } catch (_: Throwable) {
        }
        v.setExpanded(cx, cy, angles, dp(106f).toFloat(), dp(22f).toFloat())
        scheduleAutoCollapse()
    }

    private fun collapse() {
        val v = view ?: return
        if (!expanded) return
        main.removeCallbacks(autoCollapse)
        expanded = false
        // 先把扇形隐去、保留球心在原屏幕位置，等窗口缩回小球大小 onSizeChanged 再换算到窗口中心：
        // 整个过程球在屏幕上纹丝不动，不会闪一下或飘到别处。
        v.beginCollapse()
        params.width = ballSize
        params.height = ballSize
        params.x = ballX
        params.y = ballY
        try {
            wm.updateViewLayout(v, params)
        } catch (_: Throwable) {
        }
        v.post { v.syncCollapsedCenter() }
    }

    private fun scheduleAutoCollapse() {
        main.removeCallbacks(autoCollapse)
        main.postDelayed(autoCollapse, 5000L)
    }

    private fun handleAction(id: String) {
        collapse()
        when (id) {
            "shot" -> launchCapture()
            "library" -> openApp(tab = 2)       // 落到「笔记库」那层
            "quick" -> {
                // 桌面 QuickNote：球旁小浮窗，回车直接入库，不打开主界面；权限不够时才退回主界面草稿页
                if (!QuickNoteService.start(this)) openApp(quickNew = true)
            }
            "search" -> openApp(search = true)
            "hide" -> {
                savePos()
                removeBall()
                stopSelf()
            }
        }
    }

    private fun launchCapture() {
        val i = Intent(this, CaptureActivity::class.java).apply {
            addFlags(
                Intent.FLAG_ACTIVITY_NEW_TASK or
                    Intent.FLAG_ACTIVITY_NO_ANIMATION or
                    Intent.FLAG_ACTIVITY_EXCLUDE_FROM_RECENTS
            )
        }
        try {
            startActivity(i)
        } catch (t: Throwable) {
            toast("打不开截屏：${t.message}")
        }
    }

    private fun openApp(quickNew: Boolean = false, search: Boolean = false, tab: Int = -1) {
        val i = Intent(this, MainActivity::class.java).apply {
            addFlags(
                Intent.FLAG_ACTIVITY_NEW_TASK or
                    Intent.FLAG_ACTIVITY_SINGLE_TOP or
                    Intent.FLAG_ACTIVITY_CLEAR_TOP
            )
            if (quickNew) putExtra(MainActivity.EXTRA_QUICK_NEW, true)
            if (search) putExtra(MainActivity.EXTRA_SEARCH, true)
            if (tab in 0..2) putExtra(MainActivity.EXTRA_TAB, tab)
        }
        try {
            startActivity(i)
        } catch (_: Throwable) {
        }
    }

    // ------------------------------------------------------------- 系统杂项

    private fun updateScreenSize() {
        if (Build.VERSION.SDK_INT >= 30) {
            // maximumWindowMetrics 是整个显示区域（含状态栏/导航栏），与 LAYOUT_IN_SCREEN 的坐标基准一致
            val b = wm.maximumWindowMetrics.bounds
            screenW = b.width()
            screenH = b.height()
        } else {
            val dm = DisplayMetrics()
            @Suppress("DEPRECATION")
            wm.defaultDisplay.getRealMetrics(dm)
            screenW = dm.widthPixels
            screenH = dm.heightPixels
        }
    }

    private fun ensureChannel() {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_ID, "悬浮球常驻", NotificationManager.IMPORTANCE_LOW)
        )
    }

    private fun startForegroundCompat() {
        val pi = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val n = NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_kuaiji)
            .setContentTitle("快记悬浮球")
            .setContentText("点一下截屏识字 · 长按展开扇形（截图/随手写/笔记库/搜索/隐藏）")
            .setOngoing(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setContentIntent(pi)
            .build()
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIF_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        } else {
            startForeground(NOTIF_ID, n)
        }
    }

    private fun toast(msg: String) {
        try {
            Toast.makeText(applicationContext, msg, Toast.LENGTH_SHORT).show()
        } catch (_: Throwable) {
        }
    }
}