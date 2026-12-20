package com.kuaiji.app.ui

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.material3.LocalTextStyle
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.unit.Density
import com.kuaiji.app.data.AppSettings

class MainActivity : ComponentActivity() {

    companion object {
        const val EXTRA_NOTE_ID = "note_id"
        const val EXTRA_QUEUE_ID = "queue_id"
        const val EXTRA_QUICK_NEW = "quick_new"
        const val EXTRA_TAB = "tab"
        const val EXTRA_SEARCH = "open_search"
        const val EXTRA_CLIPBOARD_SAVE = "clipboard_save"
    }

    private val vm: MainViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        vm.handleIntent(intent)
        setContent {
            KuaijiTheme {
                // 外观设置：字体大小（整体字号缩放）与字体（黑体/宋体），改完立刻生效
                val base = LocalDensity.current
                val family = when (AppSettings.fontFamily) {
                    "serif" -> FontFamily.Serif
                    "mono" -> FontFamily.Monospace
                    "cursive" -> FontFamily.Cursive
                    else -> FontFamily.SansSerif
                }
                CompositionLocalProvider(
                    LocalDensity provides Density(
                        base.density,
                        base.fontScale * AppSettings.fontScaleFactor(),
                    ),
                    LocalTextStyle provides TextStyle(fontFamily = family),
                ) {
                    KuaijiRoot(vm)
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        vm.handleIntent(intent)
    }

    override fun onResume() {
        super.onResume()
        vm.refreshOverlayState()
    }
}