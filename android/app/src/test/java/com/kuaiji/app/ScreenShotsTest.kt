package com.kuaiji.app

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipe
import androidx.test.core.app.ApplicationProvider
import com.kuaiji.app.floatball.FanBallView
import com.kuaiji.app.floatball.FloatBallService
import com.kuaiji.app.ui.EditRequest
import com.kuaiji.app.ui.EditScreen
import com.kuaiji.app.ui.ImageEditorScreen
import com.kuaiji.app.ui.KuaijiRoot
import com.kuaiji.app.ui.KuaijiTheme
import com.kuaiji.app.ui.LibraryScreen
import com.kuaiji.app.ui.MainViewModel
import com.kuaiji.app.data.AppSettings
import com.kuaiji.app.ui.IsDarkTheme
import com.kuaiji.app.ui.NotesEntryScreen
import com.kuaiji.app.ui.NoteEdit
import com.kuaiji.app.ui.SettingsScreen
import com.kuaiji.app.ui.WorkshopScreen
import com.kuaiji.app.ui.applyThemeMode
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.io.FileOutputStream

/**
 * 不靠真机也能「看见」界面：Robolectric 原生 Skia 渲染真实 Compose 页面和自绘悬浮球，
 * 把每一屏存成 PNG 到 /tmp/kjshots 供肉眼检查（验证：三导航按钮、图标、标记、编辑页打字可见）。
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w360dp-h800dp-xhdpi")
class ScreenShotsTest {

    @get:Rule
    val rule = createAndroidComposeRule<ComponentActivity>()

    private val outDir = File("/tmp/kjshots").apply { mkdirs() }

    private fun app(): KuaijiApp = ApplicationProvider.getApplicationContext()

    private fun save(name: String, bmp: Bitmap) {
        FileOutputStream(File(outDir, name)).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
        println("SHOT $name ${bmp.width}x${bmp.height}")
    }

    private fun shot(name: String) {
        rule.waitForIdle()
        // Compose 弹窗在独立 Window 里渲染，优先截当前显示的弹窗窗口，避免截到背后的页面。
        val dlg = org.robolectric.shadows.ShadowDialog.getLatestDialog()
        val view: View = if (dlg != null && dlg.isShowing && dlg.window != null) {
            dlg.window!!.decorView
        } else {
            rule.activity.window.decorView
        }
        val dm = rule.activity.resources.displayMetrics
        val w = dm.widthPixels
        val h = dm.heightPixels
        view.measure(
            View.MeasureSpec.makeMeasureSpec(w, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY),
        )
        view.layout(0, 0, w, h)
        val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        view.draw(Canvas(bmp))
        save(name, bmp)
    }

    // ------------------------------------------------------------ 整棵主界面：底部三导航 + 点击切换

    @Test
    fun mainTabsWithBottomNav() {
        val vm = MainViewModel(app())
        rule.setContent {
            KuaijiTheme {
                KuaijiRoot(vm)
            }
        }
        rule.waitForIdle()
        // 底部三格导航：记笔记 / 笔记工坊 / 笔记库
        assertTrue(rule.onAllNodes(hasText("记笔记", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue(rule.onAllNodes(hasText("笔记工坊", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue(rule.onAllNodes(hasText("LIBRARY", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("00_主界面_底部三导航.png")

        // 点底部「笔记库」能切到笔记库那层
        rule.onNodeWithText("笔记库").performClick()
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("搜索笔记…", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("00b_切到笔记库.png")

        // 点底部「笔记工坊」切过去
        rule.onNodeWithText("笔记工坊").performClick()
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("待整理", substring = true)).fetchSemanticsNodes().isNotEmpty())
    }

    // ------------------------------------------------------------ 三屏

    @Test
    fun notesEntry() {
        val s = app().store
        s.addDraft("周末骑行路线", "滨江绿道 → 老码头 → 山顶观景台，全程约 32 公里，全程有补给点。")
        s.addDraft("", "只写了一半的灵感：把「记笔记」做成一个只放草稿和一句鸡汤的入口……")
        val drafts = s.listDrafts()
        rule.setContent {
            KuaijiTheme {
                NotesEntryScreen(
                    drafts = drafts, onOpenDraft = {}, onNewDraft = {}, onOpenSettings = {},
                    onOpenSearch = {}, onSaveClipboard = {}, onTogglePinDraft = {}, onDeleteDraft = {},
                )
            }
        }
        shot("01_记笔记.png")
    }

    @Test
    fun workshop() {
        val s = app().store
        s.addQueueItem(
            "第一章 绪论\n\n材料科学是研究材料成分、组织结构、制备工艺与性能之间关系的学科。\n\n今天先把第一章的框架记下来。",
            null,
        )
        s.addQueueItem("", null)
        val queue = s.listQueue()
        rule.setContent {
            KuaijiTheme {
                WorkshopScreen(queue = queue, onOpenItem = {}, onOpenSettings = {}, onOpenSearch = {}, onMerge = {}, onMakeFlashcards = {})
            }
        }
        shot("02_笔记工坊.png")
    }

    @Test
    fun library() {
        val s = app().store
        s.add("会议纪要：蓝白主题定稿", "今天定下了蓝白主题：BG #F4F7FB、PRIMARY #1A5FE8，圆角统一收到 3px。", "灵光一现", null, "{}")
        s.add("读书摘抄", "记录，是思考的开始。今天记下的，明天会发光。", "", null, "{}")
        s.add("高数复习：泰勒展开", "常用展开式：e^x = 1 + x + x²/2! + x³/3! + o(x³)", "", null, "{}")
        s.add("截屏：力学平衡要点", "第三章 力学平衡 · 合力为零时物体保持平衡。", "", makeSampleShot(), "{}")
        val notes = s.list("")
        val vm = MainViewModel(app())
        rule.setContent {
            KuaijiTheme {
                LibraryScreen(
                    vm = vm, notes = notes, allNotes = notes, query = "", tag = "全部", view = "all",
                    onOpenNote = {}, onOpenReview = {}, onOpenFlashcards = {}, onOpenSettings = {}, onOpenSearch = {},
                )
            }
        }
        shot("03_笔记库.png")
    }

    // ------------------------------------------------------------ 编辑页：打字要看得见

    @Test
    fun draftEditorTypingIsVisible() {
        val vm = MainViewModel(app())
        rule.setContent {
            KuaijiTheme {
                EditScreen(req = EditRequest.Draft(-1L), vm = vm, onBack = {}, onCommitted = {})
            }
        }
        rule.waitForIdle()
        val fields = rule.onAllNodes(hasSetTextAction())
        fields[0].performClick()
        fields[0].performTextInput("今天想到的一个点子")
        rule.waitForIdle()
        val typed = rule.onAllNodes(hasText("今天想到的一个点子", substring = true)).fetchSemanticsNodes()
        assertTrue("标题输入框里应该能看到刚打的字", typed.isNotEmpty())
        fields[1].performClick()
        fields[1].performTextInput("先把草稿记下来，写的时候自动保存，写完再存入笔记库。")
        rule.waitForIdle()
        shot("04_编辑草稿_打字后.png")
    }

    @Test
    fun draftImageOcrPill() {
        val vm = MainViewModel(app())
        val img = makeSampleShot()
        val id = vm.saveDraft(null, "", "", img, emptyList())
        rule.setContent {
            KuaijiTheme {
                EditScreen(req = EditRequest.Draft(id), vm = vm, onBack = {}, onCommitted = {})
            }
        }
        rule.waitForIdle()
        rule.onNodeWithText("图片操作").performClick()
        rule.waitForIdle()
        assertTrue(
            "图片操作二级弹窗应有「识别图中文字」",
            rule.onAllNodes(hasText("识别图中文字", substring = true)).fetchSemanticsNodes().isNotEmpty(),
        )
        assertTrue(rule.onAllNodes(hasText("换一张图", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue(rule.onAllNodes(hasText("移除图片", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("04b_编辑草稿_加图识字.png")
        rule.onNodeWithText("关闭").performClick()
        rule.waitForIdle()
    }

    @Test
    fun noteEditExportToOtherApps() {
        val vm = MainViewModel(app())
        val img = makeSampleShot()
        val id = app().store.add(
            "导出测试笔记", "第一段正文。\n\n第二段正文。", "学习", img, "{}", listOf("学习", "诗词"),
        )
        rule.setContent {
            KuaijiTheme {
                NoteEdit(noteId = id, vm = vm, onBack = {}, onOpenOtherNote = {})
            }
        }
        rule.waitForIdle()
        rule.onNodeWithText("导出").performClick()
        rule.waitForIdle()
        for (label in listOf("导出到哪里？", "Markdown 文档（.md）", "印象笔记（.enex）", "单文件网页（HTML）", "复制 Markdown", "复制富文本", "PDF 文档", "Word 文档（.docx）", "纯文本（.txt）")) {
            assertTrue(
                "导出二级弹窗缺少「$label」",
                rule.onAllNodes(hasText(label, substring = true)).fetchSemanticsNodes().isNotEmpty(),
            )
        }
        shot("17_笔记详情_导出选择.png")
        rule.onNodeWithText("关闭").performClick()
        rule.waitForIdle()
        rule.onNodeWithText("更多").performClick()
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("更多操作", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue(rule.onAllNodes(hasText("去掉原图", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("17b_笔记详情_更多操作.png")
        rule.onNodeWithText("关闭").performClick()
        rule.waitForIdle()
    }

    @Test
    fun queueEditor() {
        val s = app().store
        val qid = s.addQueueItem("截图识别出来的一行行文字，整理页里可以直接改，改好存入笔记库。", makeSampleShot())
        val vm = MainViewModel(app())
        rule.setContent {
            KuaijiTheme {
                EditScreen(req = EditRequest.Queue(qid), vm = vm, onBack = {}, onCommitted = {})
            }
        }
        shot("05_整理截屏.png")
    }

    // ------------------------------------------------------------ 笔记工坊 → 图片编辑（裁剪 / 标注）

    private fun makeSampleShot(): String {
        val w = 540; val h = 1170
        val bmp = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        c.drawColor(Color.rgb(244, 247, 251))
        val p = Paint(Paint.ANTI_ALIAS_FLAG)
        // 顶部蓝条
        p.color = Color.rgb(26, 95, 232); c.drawRoundRect(RectF(24f, 40f, 516f, 130f), 26f, 26f, p)
        // 白色卡片 + 文本行
        p.color = Color.WHITE
        for (i in 0 until 3) {
            val top = 170f + i * 300f
            c.drawRoundRect(RectF(24f, top, 516f, top + 260f), 28f, 28f, p)
        }
        p.color = Color.rgb(13, 23, 38)
        p.textSize = 34f; p.typeface = android.graphics.Typeface.DEFAULT_BOLD
        c.drawText("第三章 力学平衡", 48f, 232f, p)
        c.drawText("实验数据记录", 48f, 532f, p)
        c.drawText("会议要点速记", 48f, 832f, p)
        p.color = Color.rgb(90, 107, 127); p.textSize = 26f; p.typeface = android.graphics.Typeface.DEFAULT
        for (i in 0 until 3) {
            val top = 270f + i * 300f
            c.drawText("这一行是截图里识别出来的正文内容，可以对照着改。", 48f, top, p)
            c.drawText("第二行：公式 F = ma，当合力为零时物体保持平衡。", 48f, top + 44f, p)
            c.drawText("第三行：实验误差范围 ±0.5%。", 48f, top + 88f, p)
        }
        // 一个彩色图表块
        p.color = Color.rgb(255, 77, 79); c.drawCircle(430f, 1080f, 46f, p)
        p.color = Color.rgb(77, 163, 255); c.drawRoundRect(RectF(60f, 1020f, 300f, 1110f), 24f, 24f, p)
        val dir = File(app().filesDir, "captures").apply { mkdirs() }
        val f = File(dir, "sample_shot.png")
        FileOutputStream(f).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
        return f.absolutePath
    }

    @Test
    fun imageEditor() {
        val s = app().store
        val path = makeSampleShot()
        val qid = s.addQueueItem("第三章 力学平衡\n这一行是截图里识别出来的正文内容，可以对照着改。", path)
        val vm = MainViewModel(app())
        var saved = false
        rule.setContent {
            KuaijiTheme {
                ImageEditorScreen(queueId = qid, vm = vm, onCancel = {}, onSaved = { saved = true })
            }
        }
        rule.waitForIdle()
        // 用画笔在图上斜着划一笔
        runCatching {
            rule.onNodeWithTag("editorCanvas").performTouchInput {
                swipe(start = androidx.compose.ui.geometry.Offset(width * 0.18f, height * 0.32f), end = androidx.compose.ui.geometry.Offset(width * 0.82f, height * 0.40f), durationMillis = 300)
            }
        }
        rule.waitForIdle()
        // 切到箭头再划一笔
        runCatching {
            rule.onNodeWithText("箭头").performClick()
            rule.waitForIdle()
            rule.onNodeWithTag("editorCanvas").performTouchInput {
                swipe(start = androidx.compose.ui.geometry.Offset(width * 0.25f, height * 0.66f), end = androidx.compose.ui.geometry.Offset(width * 0.78f, height * 0.60f), durationMillis = 300)
            }
        }
        rule.waitForIdle()
        shot("08_图片编辑_画笔箭头.png")

        // 切到裁剪：出现四角手柄 + 九宫格 + 「应用裁剪」
        rule.onNodeWithText("裁剪").performClick()
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("应用裁剪", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("08b_图片编辑_裁剪.png")

        // 应用裁剪（默认框掉四周 6%）→ 保存：新图回写队列项、旧图被删、导出图能打开
        rule.onNodeWithText("应用裁剪").performClick()
        rule.waitForIdle()
        rule.onNodeWithText("保存").performClick()
        rule.waitUntil(10_000) { saved }
        val newPath = vm.queueItem(qid)?.imagePath
        assertTrue("保存后队列项应指向新图: $newPath", !newPath.isNullOrBlank() && newPath != path)
        assertTrue("新图文件应存在", File(newPath!!).exists())
        assertTrue("旧图应被删除", !File(path).exists())
        val nb = android.graphics.BitmapFactory.decodeFile(newPath)
        assertTrue("裁剪后宽度应变小: ${nb.width}", nb != null && nb.width < 540)
        save("09_图片编辑_保存结果.png", nb!!)
    }

    // ------------------------------------------------------------ 悬浮球自绘（收起态 + 展开态）

    @Test
    fun floatingBall() {
        val ctx = app()
        val d = ctx.resources.displayMetrics.density
        val size = (64 * d).toInt()
        val v = FanBallView(ctx)
        v.measure(
            View.MeasureSpec.makeMeasureSpec(size, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(size, View.MeasureSpec.EXACTLY),
        )
        v.layout(0, 0, size, size)
        val bmp = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        v.draw(Canvas(bmp))
        save("06_悬浮球_收起.png", bmp)

        // 放大 4 倍再画一遍，方便看细节
        val big = Bitmap.createBitmap(size * 4, size * 4, Bitmap.Config.ARGB_8888)
        val c = Canvas(big)
        c.scale(4f, 4f)
        v.draw(c)
        save("06b_悬浮球_4x.png", big)

        // 展开态：5 个选项按屏幕从左到右固定顺序（截图→随手写→笔记库→搜索→隐藏）
        val fs = (300 * d).toInt()
        fun drawFan(name: String, cyDp: Float, angles: List<Float>) {
            val v2 = FanBallView(ctx)
            v2.measure(
                View.MeasureSpec.makeMeasureSpec(fs, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(fs, View.MeasureSpec.EXACTLY),
            )
            v2.layout(0, 0, fs, fs)
            v2.setExpanded(
                cx = 150f * d, cy = cyDp * d,
                anglesDeg = angles,
                dist = 106f * d, itemRadius = 22f * d,
            )
            val fb = Bitmap.createBitmap(fs, fs, Bitmap.Config.ARGB_8888)
            v2.draw(Canvas(fb))
            save(name, fb)
        }
        drawFan("07_悬浮球_展开.png", 232f, FloatBallService.fanAngles(up = true, nearLeft = false, nearRight = false))
        drawFan("07b_悬浮球_展开_朝上.png", 232f, FloatBallService.fanAngles(up = true, nearLeft = false, nearRight = false))
        drawFan("07c_悬浮球_展开_朝下.png", 68f, FloatBallService.fanAngles(up = false, nearLeft = false, nearRight = false))
    }

    // ------------------------------------------------------------ 设置页：桌面同款分组 + 深色主题

    @Test
    fun settingsAllGroupsAndDarkTheme() {
        rule.setContent {
            KuaijiTheme {
                SettingsScreen(
                    overlayOk = true,
                    ballOn = false,
                    noteCount = 3,
                    draftCount = 2,
                    queueCount = 1,
                    onBack = {},
                    onRequestOverlay = {},
                    onStartBall = {},
                    onStopBall = {},
                )
            }
        }
        rule.waitForIdle()
        // 顶部：外观 + 识字（桌面设置分组）
        assertTrue(rule.onAllNodes(hasText("外观", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue(rule.onAllNodes(hasText("字体大小", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue(rule.onAllNodes(hasText("识别语言", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("10_设置_外观与识字.png")

        // 往下滚：悬浮窗分组（大小/球体/透明度）+ 快捷入口
        rule.onNode(hasScrollAction()).performScrollToNode(hasText("悬浮窗"))
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("球体", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue(rule.onAllNodes(hasText("透明度", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("10b_设置_悬浮窗与外观参数.png")

        // 切深色主题：色板整体换肤并立即生效
        rule.onNode(hasScrollAction()).performScrollToNode(hasText("主题"))
        rule.waitForIdle()
        rule.onNodeWithText("深色").performClick()
        rule.waitForIdle()
        assertTrue(IsDarkTheme)
        shot("10c_设置_深色主题.png")

        // 再用代码切回蓝白，避免影响同进程其它用例
        AppSettings.updateTheme("light")
        applyThemeMode("light")
        rule.waitForIdle()
        assertFalse(IsDarkTheme)
    }

    @Test
    fun settingsShareBundleSection() {
        rule.setContent {
            KuaijiTheme {
                SettingsScreen(
                    overlayOk = true,
                    ballOn = false,
                    noteCount = 3,
                    draftCount = 2,
                    queueCount = 1,
                    onBack = {},
                    onRequestOverlay = {},
                    onStartBall = {},
                    onStopBall = {},
                )
            }
        }
        rule.waitForIdle()
        rule.onNode(hasScrollAction()).performScrollToNode(hasText("共享与迁移…"))
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("双端笔记共享（.kuaiji）", substring = true)).fetchSemanticsNodes().isNotEmpty())
        rule.onNodeWithText("共享与迁移…").performClick()
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("共享与迁移", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue(rule.onAllNodes(hasText("导出全部笔记", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue(rule.onAllNodes(hasText("导入对方笔记", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue(rule.onAllNodes(hasText("不删本地已有笔记", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("10d_设置_双端笔记共享.png")
    }
}
