package com.kuaiji.app.capture

import android.app.Activity
import android.content.Intent
import android.media.projection.MediaProjectionManager
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat

/**
 * 透明中转页：只负责弹一次系统「截屏授权」弹窗。
 * 用户点「立即开始」→ 把授权凭据交给 ScreenCaptureService 去真正抓帧 + 识字；
 * 点取消 → 直接关掉，什么都不发生。
 */
class CaptureActivity : ComponentActivity() {

    private val launcher = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { res ->
        if (res.resultCode == Activity.RESULT_OK && res.data != null) {
            val svc = Intent(this, ScreenCaptureService::class.java).apply {
                action = ScreenCaptureService.ACTION_CAPTURE
                putExtra(ScreenCaptureService.EXTRA_RESULT_CODE, res.resultCode)
                putExtra(ScreenCaptureService.EXTRA_RESULT_DATA, res.data)
            }
            ContextCompat.startForegroundService(this, svc)
        } else {
            Toast.makeText(this, "已取消截图", Toast.LENGTH_SHORT).show()
        }
        finishNoAnim()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val mpm = getSystemService(MediaProjectionManager::class.java)
        try {
            launcher.launch(mpm.createScreenCaptureIntent())
        } catch (t: Throwable) {
            Toast.makeText(this, "无法发起截屏授权：${t.message}", Toast.LENGTH_SHORT).show()
            finishNoAnim()
        }
    }

    private fun finishNoAnim() {
        finish()
        overridePendingTransition(0, 0)
    }
}