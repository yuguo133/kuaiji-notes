package com.kuaiji.app.capture

import android.app.Activity
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.hardware.display.VirtualDisplay
import android.media.Image
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import android.os.Looper
import android.util.DisplayMetrics
import android.view.WindowManager
import android.widget.Toast
import androidx.core.app.NotificationCompat
import com.kuaiji.app.KuaijiApp
import com.kuaiji.app.R
import com.kuaiji.app.data.AppSettings
import com.kuaiji.app.data.NoteBus
import com.kuaiji.app.ui.MainActivity
import com.kuaiji.app.util.ImageUtil
import com.kuaiji.app.util.MetaUtil
import com.kuaiji.app.util.OcrEngine
import com.kuaiji.app.util.TextUtil
import java.io.File
import java.io.FileOutputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * 截屏识字：
 *  - ACTION_CAPTURE：拿到授权抓一帧；按设置可选进 CropActivity 框选区域
 *  - ACTION_PROCESS_FILE：对截图（可裁剪）做预处理 + ML Kit 识字 + 版面整理 + 置信度评估
 *  - 结果带 meta（置信等级/被过滤行/低置信行），进「笔记工坊 · 待整理」，通知带「撤销」
 */
class ScreenCaptureService : Service() {

    companion object {
        const val ACTION_CAPTURE = "com.kuaiji.capture.ACTION_CAPTURE"
        const val ACTION_PROCESS_FILE = "com.kuaiji.capture.ACTION_PROCESS_FILE"
        const val EXTRA_RESULT_CODE = "result_code"
        const val EXTRA_RESULT_DATA = "result_data"
        const val EXTRA_FILE_PATH = "file_path"
        const val EXTRA_CROP_L = "crop_l"
        const val EXTRA_CROP_T = "crop_t"
        const val EXTRA_CROP_R = "crop_r"
        const val EXTRA_CROP_B = "crop_b"
        const val EXTRA_QUEUE_ID = "queue_id"

        private const val CHANNEL_RUNNING = "kuaiji_capture_running"
        private const val CHANNEL_RESULT = "kuaiji_capture_result"
        const val NOTIF_RUNNING = 2001
        const val NOTIF_RESULT = 2002
    }

    private var bgThread: HandlerThread? = null
    private var bg: Handler? = null
    private val main = Handler(Looper.getMainLooper())
    private var projection: MediaProjection? = null
    private var finished = false
    private var processOnly = false

    override fun onCreate() {
        super.onCreate()
        ensureChannels()
        bgThread = HandlerThread("kuaiji-capture").also { it.start() }
        bg = Handler(bgThread!!.looper)
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent == null) {
            stopSelf(); return START_NOT_STICKY
        }
        finished = false
        processOnly = intent.action == ACTION_PROCESS_FILE
        try {
            startForegroundCompat(processOnly)
        } catch (t: Throwable) {
            toast("截屏服务起不来：${t.message}")
            stopSelf()
            return START_NOT_STICKY
        }
        when (intent.action) {
            ACTION_PROCESS_FILE -> {
                val path = intent.getStringExtra(EXTRA_FILE_PATH).orEmpty()
                val l = intent.getIntExtra(EXTRA_CROP_L, -1)
                val t = intent.getIntExtra(EXTRA_CROP_T, -1)
                val r = intent.getIntExtra(EXTRA_CROP_R, -1)
                val b = intent.getIntExtra(EXTRA_CROP_B, -1)
                bg?.post { doProcessFile(path, l, t, r, b) }
            }
            ACTION_CAPTURE -> {
                val code = intent.getIntExtra(EXTRA_RESULT_CODE, Activity.RESULT_CANCELED)
                val data: Intent? = if (Build.VERSION.SDK_INT >= 33) {
                    intent.getParcelableExtra(EXTRA_RESULT_DATA, Intent::class.java)
                } else {
                    @Suppress("DEPRECATION")
                    intent.getParcelableExtra(EXTRA_RESULT_DATA)
                }
                if (code != Activity.RESULT_OK || data == null) {
                    finishNow()
                    return START_NOT_STICKY
                }
                bg?.post { doCapture(code, data) }
            }
            else -> finishNow()
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        try { projection?.stop() } catch (_: Throwable) {}
        projection = null
        bgThread?.quitSafely()
        super.onDestroy()
    }

    // ---------------------------------------------------------------- capture

    private fun doCapture(resultCode: Int, data: Intent) {
        try { Thread.sleep(180) } catch (_: InterruptedException) {}

        val mpm = getSystemService(MediaProjectionManager::class.java)
        val proj: MediaProjection? = try { mpm.getMediaProjection(resultCode, data) } catch (_: Throwable) { null }
        if (proj == null) {
            main.post { toast("截屏授权已失效，请再点一次悬浮球"); finishNow() }
            return
        }
        projection = proj
        proj.registerCallback(object : MediaProjection.Callback() {}, main)

        val (w, h) = realScreenSize()
        val dpi = resources.displayMetrics.densityDpi
        var vd: VirtualDisplay? = null
        var reader: ImageReader? = null
        var bitmap: Bitmap? = null
        try {
            reader = ImageReader.newInstance(w, h, PixelFormat.RGBA_8888, 2)
            vd = proj.createVirtualDisplay(
                "kuaiji-cap", w, h, dpi,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                reader.surface, null, bg
            )
            bitmap = readOneFrame(reader, w, h)
        } catch (_: Throwable) {
        } finally {
            try { vd?.release() } catch (_: Throwable) {}
            try { reader?.close() } catch (_: Throwable) {}
            try { proj.stop() } catch (_: Throwable) {}
            projection = null
        }
        if (bitmap == null) {
            main.post { toast("没抓到画面，请再试一次"); finishNow() }
            return
        }
        val file = saveBitmap(bitmap)
        if (AppSettings.regionCapture && file != null) {
            // 框选区域（框选页点「整屏识别」就是整张）
            try { bitmap.recycle() } catch (_: Throwable) {}
            main.post {
                try {
                    startActivity(Intent(this@ScreenCaptureService, CropActivity::class.java).apply {
                        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_ANIMATION or Intent.FLAG_ACTIVITY_EXCLUDE_FROM_RECENTS)
                        putExtra(CropActivity.EXTRA_PATH, file.absolutePath)
                    })
                } catch (t: Throwable) {
                    toast("打不开框选页：${t.message}")
                }
                finishNow()
            }
            return
        }
        processBitmap(bitmap, file?.absolutePath.orEmpty())
    }

    private fun doProcessFile(path: String, l: Int, t: Int, r: Int, b: Int) {
        if (path.isBlank()) { main.post { finishNow() }; return }
        val full = ImageUtil.decodeFull(path)
        if (full == null) {
            main.post { toast("截图读取失败"); finishNow() }
            return
        }
        var bitmap = full
        var storedPath = path
        val hasCrop = l >= 0 && t >= 0 && r > l && b > t && (l > 0 || t > 0 || r < full.width || b < full.height)
        if (hasCrop) {
            val cl = l.coerceIn(0, full.width - 1)
            val ct = t.coerceIn(0, full.height - 1)
            val cr = r.coerceIn(cl + 1, full.width)
            val cb = b.coerceIn(ct + 1, full.height)
            try {
                val cropped = Bitmap.createBitmap(full, cl, ct, cr - cl, cb - ct)
                val cf = saveBitmap("crop_" + SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date()) + ".png", cropped)
                if (cf != null) {
                    storedPath = cf.absolutePath
                    bitmap = cropped
                    if (full !== cropped) full.recycle()
                    // 选区外的整图不再需要，删掉省空间
                    runCatching { File(path).delete() }
                }
            } catch (_: Throwable) {
            }
        }
        processBitmap(bitmap, storedPath, recycleInput = true)
    }

    private fun processBitmap(bitmap: Bitmap, storedPath: String, recycleInput: Boolean = true) {
        val lang = AppSettings.ocrLanguage
        val detail = try {
            OcrEngine.recognizeDetailed(applicationContext, bitmap, lang)
        } catch (_: Throwable) {
            OcrEngine.Detail("", "low")
        }
        if (recycleInput) {
            try { bitmap.recycle() } catch (_: Throwable) {}
        }
        val meta = MetaUtil.buildOcr(detail.level, detail.filtered, detail.lowMarks, storedPath)
        finishWithDetail(detail.text, detail.level, storedPath.ifBlank { null }, meta)
    }

    private fun finishWithDetail(body: String, level: String, imagePath: String?, meta: String) {
        val title = TextUtil.titleFromBody(body)
        val app = application as KuaijiApp
        val queueId = app.store.addQueueItem(text = body, imagePath = imagePath, title = title, meta = meta)
        NoteBus.notifyChanged()
        main.post {
            val levelNote = when (level) {
                "low" -> " · 置信低，建议核对"
                "medium" -> " · 置信中等"
                else -> ""
            }
            toast(
                if (body.isBlank()) "没识别到文字，原图已存进笔记工坊"
                else "已存入笔记工坊$levelNote，点开整理：${title.ifBlank { "截图" }}"
            )
            postResultNotification(queueId, title, body, level)
            if (AppSettings.previewBeforeSave) {
                try {
                    startActivity(Intent(this@ScreenCaptureService, MainActivity::class.java).apply {
                        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                        putExtra(MainActivity.EXTRA_QUEUE_ID, queueId)
                        putExtra(MainActivity.EXTRA_TAB, 1)
                    })
                } catch (_: Throwable) {
                }
            }
            finishNow()
        }
    }

    private fun readOneFrame(reader: ImageReader, w: Int, h: Int, timeoutMs: Long = 2500): Bitmap? {
        val latch = CountDownLatch(1)
        val result = arrayOfNulls<Bitmap>(1)
        reader.setOnImageAvailableListener({ r ->
            try {
                val image = r.acquireLatestImage() ?: return@setOnImageAvailableListener
                try {
                    if (result[0] == null) result[0] = imageToBitmap(image, w, h)
                } finally { image.close() }
                latch.countDown()
            } catch (_: Throwable) {
            }
        }, main)
        latch.await(timeoutMs, TimeUnit.MILLISECONDS)
        reader.setOnImageAvailableListener(null, null)
        return result[0]
    }

    private fun imageToBitmap(image: Image, w: Int, h: Int): Bitmap {
        val plane = image.planes[0]
        val buffer = plane.buffer
        val pixelStride = plane.pixelStride
        val rowStride = plane.rowStride
        val rowPadding = rowStride - pixelStride * w
        val bmpW = w + rowPadding / pixelStride
        val raw = Bitmap.createBitmap(bmpW, h, Bitmap.Config.ARGB_8888)
        raw.copyPixelsFromBuffer(buffer)
        if (bmpW == w) return raw
        val cropped = Bitmap.createBitmap(raw, 0, 0, w, h)
        raw.recycle()
        return cropped
    }

    private fun saveBitmap(bmp: Bitmap): File? {
        return saveBitmap("cap_" + SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date()) + ".png", bmp)
    }

    private fun saveBitmap(name: String, bmp: Bitmap): File? {
        return try {
            val dir = File(filesDir, "captures")
            if (!dir.exists()) dir.mkdirs()
            val f = File(dir, name)
            FileOutputStream(f).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
            f
        } catch (_: Throwable) {
            null
        }
    }

    private fun realScreenSize(): Pair<Int, Int> {
        val wm = getSystemService(WINDOW_SERVICE) as WindowManager
        return if (Build.VERSION.SDK_INT >= 30) {
            val b = wm.currentWindowMetrics.bounds
            b.width() to b.height()
        } else {
            val dm = DisplayMetrics()
            @Suppress("DEPRECATION")
            wm.defaultDisplay.getRealMetrics(dm)
            dm.widthPixels to dm.heightPixels
        }
    }

    // ----------------------------------------------------------- notification

    private fun ensureChannels() {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_RUNNING, "截屏识字进度", NotificationManager.IMPORTANCE_LOW)
        )
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL_RESULT, "截屏识字结果", NotificationManager.IMPORTANCE_DEFAULT)
        )
    }

    private fun startForegroundCompat(processingOnly: Boolean) {
        val n = NotificationCompat.Builder(this, CHANNEL_RUNNING)
            .setSmallIcon(R.drawable.ic_stat_kuaiji)
            .setContentTitle("快记正在截屏识字")
            .setContentText("马上就好…")
            .setOngoing(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .build()
        when {
            // 裁剪后只做识字（不再抓屏）：用 specialUse，避免 Android 14 要求重新拿 MediaProjection 授权
            Build.VERSION.SDK_INT >= 34 && processingOnly ->
                startForeground(NOTIF_RUNNING, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
            Build.VERSION.SDK_INT >= 29 ->
                startForeground(NOTIF_RUNNING, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)
            else -> startForeground(NOTIF_RUNNING, n)
        }
    }

    private fun finishNow() {
        if (finished) return
        finished = true
        try { stopForeground(STOP_FOREGROUND_REMOVE) } catch (_: Throwable) {}
        stopSelf()
    }

    private fun postResultNotification(queueId: Long, title: String, body: String, level: String) {
        val intent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
            putExtra(MainActivity.EXTRA_QUEUE_ID, queueId)
            putExtra(MainActivity.EXTRA_TAB, 1)
        }
        val pi = PendingIntent.getActivity(
            this, (queueId % Int.MAX_VALUE).toInt(), intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val undoIntent = Intent(this, CaptureUndoReceiver::class.java).apply {
            action = "com.kuaiji.capture.UNDO"
            putExtra(EXTRA_QUEUE_ID, queueId)
        }
        val undoPi = PendingIntent.getBroadcast(
            this, (queueId % Int.MAX_VALUE).toInt(), undoIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val text = if (body.isBlank()) "没识别到文字，原图已保留" else TextUtil.preview(body, 60)
        val levelTag = when (level) { "low" -> " · 建议核对"; "medium" -> " · 置信中等"; else -> "" }
        val n = NotificationCompat.Builder(this, CHANNEL_RESULT)
            .setSmallIcon(R.drawable.ic_stat_kuaiji)
            .setContentTitle("已存入笔记工坊 · " + title.ifBlank { "截图" } + levelTag)
            .setContentText(text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body.ifBlank { text }))
            .setAutoCancel(true)
            .setContentIntent(pi)
            .addAction(0, "撤销", undoPi)
            .addAction(0, "去整理", pi)
            .setPriority(NotificationCompat.PRIORITY_DEFAULT)
            .build()
        try {
            getSystemService(NotificationManager::class.java).notify(NOTIF_RESULT, n)
        } catch (_: Throwable) {
        }
    }

    private fun toast(msg: String) {
        try { Toast.makeText(applicationContext, msg, Toast.LENGTH_SHORT).show() } catch (_: Throwable) {}
    }
}
