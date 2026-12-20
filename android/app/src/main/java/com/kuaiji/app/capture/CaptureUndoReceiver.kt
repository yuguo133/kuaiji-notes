package com.kuaiji.app.capture

import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.kuaiji.app.KuaijiApp
import com.kuaiji.app.data.NoteBus
import java.io.File

/** 截屏结果通知里的「撤销」：立刻撤回刚生成的待整理条目并删掉截图。 */
class CaptureUndoReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val queueId = intent.getLongExtra(ScreenCaptureService.EXTRA_QUEUE_ID, -1L)
        if (queueId <= 0) return
        val store = (context.applicationContext as KuaijiApp).store
        val path = store.deleteQueueItem(queueId)
        if (!path.isNullOrBlank()) runCatching { File(path).delete() }
        NoteBus.notifyChanged()
        try {
            val nm = context.getSystemService(NotificationManager::class.java)
            nm.cancel(ScreenCaptureService.NOTIF_RESULT)
        } catch (_: Throwable) {
        }
    }
}
