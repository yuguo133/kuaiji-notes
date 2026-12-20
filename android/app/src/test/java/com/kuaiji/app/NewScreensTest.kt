package com.kuaiji.app

import android.graphics.Bitmap
import android.graphics.Canvas
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipe
import androidx.test.core.app.ApplicationProvider
import com.kuaiji.app.ui.EditRequest
import com.kuaiji.app.ui.EditScreen
import com.kuaiji.app.ui.FlashcardReviewScreen
import com.kuaiji.app.ui.KuaijiRoot
import com.kuaiji.app.ui.KuaijiTheme
import com.kuaiji.app.ui.LibraryScreen
import com.kuaiji.app.ui.MainViewModel
import com.kuaiji.app.ui.ReviewScreen
import com.kuaiji.app.ui.SearchScreen
import org.junit.Assert.assertEquals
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

/** 1.1.0 新增页面在真实 Compose 渲染下跑一遍（防运行时崩溃 + 留截图肉眼验收）。 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w360dp-h800dp-xhdpi")
class NewScreensTest {

    @get:Rule
    val rule = createAndroidComposeRule<ComponentActivity>()

    private val outDir = File("/tmp/kjshots").apply { mkdirs() }

    private fun app(): KuaijiApp = ApplicationProvider.getApplicationContext()

    private fun shot(name: String) {
        rule.waitForIdle()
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
        FileOutputStream(File(outDir, name)).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
        println("SHOT $name")
    }

    @Test
    fun noteDetailShowsAllSections() {
        val s = app().store
        val id = s.add(
            "高数复盘：泰勒展开",
            "复盘：今天完成了泰勒展开的练习。因为提前整理了错题，速度比上次快。下次先复习公式再做综合题。\n明天再看一遍。",
            "学习", null, "{}", listOf("学习", "高数"),
        )
        s.add("高数错题本", "泰勒展开和极限计算的错题整理。", "学习", null, "{}", listOf("学习"))
        val vm = MainViewModel(app())
        rule.setContent {
            KuaijiTheme { EditScreen(req = EditRequest.Note(id), vm = vm, onBack = {}, onCommitted = {}) }
        }
        rule.waitForIdle()
        for (t in listOf("提一句 · 反思总结", "间隔复习", "相关笔记", "译文", "导出", "更多")) {
            assertTrue("笔记详情应有：$t", rule.onAllNodes(hasText(t, substring = true)).fetchSemanticsNodes().isNotEmpty())
        }
        shot("11_笔记详情.png")
        // 导出收进右上角「导出」二级中心：按目标软件 / 格式分组
        rule.onNodeWithText("导出").performClick()
        rule.waitForIdle()
        for (t in listOf("导出到哪里？", "Markdown 文档（.md）", "印象笔记（.enex）", "PDF 文档", "Word 文档（.docx）", "复制富文本")) {
            assertTrue("导出二级弹窗应有：$t", rule.onAllNodes(hasText(t, substring = true)).fetchSemanticsNodes().isNotEmpty())
        }
        shot("11b_笔记详情_导出选择.png")
        rule.onNodeWithText("关闭").performClick()
        rule.waitForIdle()
        // 闪卡 / 贴屏 / 原图 / 删除收进「更多」
        rule.onNodeWithText("更多").performClick()
        rule.waitForIdle()
        for (t in listOf("更多操作", "生成闪卡", "贴到屏幕", "删除笔记")) {
            assertTrue("更多操作弹窗应有：$t", rule.onAllNodes(hasText(t, substring = true)).fetchSemanticsNodes().isNotEmpty())
        }
        shot("11c_笔记详情_更多操作.png")
        rule.onNodeWithText("关闭").performClick()
        rule.waitForIdle()
    }

    @Test
    fun searchScreenAndScopeToggle() {
        val s = app().store
        s.add("高数复习：泰勒展开", "e^x = 1 + x + x²/2! + …", "学习", null, "{}", listOf("学习"))
        s.add("诗词摘抄", "行到水穷处，坐看云起时。", "诗词", null, "{}", listOf("诗词"))
        val vm = MainViewModel(app())
        rule.setContent {
            KuaijiTheme { SearchScreen(vm = vm, onOpenNote = {}, onClose = {}) }
        }
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("高数复习：泰勒展开", substring = true)).fetchSemanticsNodes().isNotEmpty())
        rule.onNodeWithText("范围:全部").performClick()
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("搜索范围", substring = true)).fetchSemanticsNodes().isNotEmpty())
        rule.onNodeWithText("只搜标题").performClick()
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("范围:标题", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("12_搜索面板.png")
    }

    @Test
    fun searchFuzzyAndImageInfoLocatesNote() {
        val s = app().store
        s.add(
            "几何笔记", "课堂记录", "学习", "img/page1.png",
            """{"ocr":{"filtered":["勾股定理：直角三角形斜边最长"],"low_marks":[],"source_image":""}}""",
            listOf("学习"),
        )
        s.add("数据库原理", "索引和事务", "学习", null, "{}", listOf("学习"))
        val vm = MainViewModel(app())
        rule.setContent {
            KuaijiTheme { SearchScreen(vm = vm, onOpenNote = {}, onClose = {}) }
        }
        rule.waitForIdle()
        val field = rule.onAllNodes(hasSetTextAction())[0]
        // 1) 错别字模糊搜索：数剧库 → 数据库原理
        field.performTextInput("数剧库")
        rule.waitForIdle()
        assertTrue("模糊错字应能找到数据库原理", rule.onAllNodes(hasText("数据库原理", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue("应显示模糊匹配标记", rule.onAllNodes(hasText("≈ 模糊", substring = true)).fetchSemanticsNodes().isNotEmpty())
        // 2) 搜图片里的 OCR 文字：勾股定理 → 几何笔记，并显示命中片段
        field.performTextClearance()
        field.performTextInput("勾股定理")
        rule.waitForIdle()
        assertTrue("应搜到带 OCR 的几何笔记", rule.onAllNodes(hasText("几何笔记", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue("应显示图中文字命中片段", rule.onAllNodes(hasText("图中文字：", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue("应显示图片标签", rule.onAllNodes(hasText("有图", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertFalse("没搜中的笔记不应出现", rule.onAllNodes(hasText("数据库原理", substring = true)).fetchSemanticsNodes().isNotEmpty())
        // 3) 打开范围二级弹窗，切到「图片」范围
        rule.onNodeWithText("范围:全部").performClick()
        rule.waitForIdle()
        rule.onNodeWithTag("hub_scroll").performScrollToNode(hasText("只搜图片信息", substring = true))
        rule.onNodeWithText("只搜图片信息", substring = true).performClick()
        rule.waitForIdle()
        assertTrue("图片范围应仍能搜到几何笔记", rule.onAllNodes(hasText("几何笔记", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("18_搜索_图片信息.png")
    }

    @Test
    fun reviewRemembersWithoutSkippingNextDueNote() {
        val s = app().store
        val a = s.add("第一条复习", "内容甲", "学习", null, "{}", listOf("学习"))
        val b = s.add("第二条复习", "内容乙", "学习", null, "{}", listOf("学习"))
        // 固定先后顺序：第一条更早到期 → 应先出现
        s.setReviewSchedule(a, "2026-01-01 00:00:00", 0)
        s.setReviewSchedule(b, "2026-02-01 00:00:00", 0)
        val vm = MainViewModel(app())
        rule.setContent {
            KuaijiTheme { ReviewScreen(vm = vm, onOpenNote = {}, onClose = {}) }
        }
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("第一条复习", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("13_间隔复习.png")
        rule.onNodeWithText("记得").performClick()
        rule.waitForIdle()
        // 复习完第一条后必须轮到第二条，不能因列表刷新被跳过
        assertTrue(rule.onAllNodes(hasText("第二条复习", substring = true)).fetchSemanticsNodes().isNotEmpty())
        val na = vm.note(a)
        assertTrue("记得后第一条应排到下一天", !na!!.reviewAt.isNullOrBlank() && na.reviewStep == 1)
        assertEquals("第二条不应被跳过或改动", "2026-02-01 00:00:00", vm.note(b)!!.reviewAt)
    }

    @Test
    fun flashcardFlipAndRemember() {
        val s = app().store
        s.addFlashcard(0, "泰勒展开的第一项是什么？", "1 + x + x²/2! + …")
        val vm = MainViewModel(app())
        rule.setContent {
            KuaijiTheme { FlashcardReviewScreen(vm = vm, onClose = {}) }
        }
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("泰勒展开的第一项是什么？", substring = true)).fetchSemanticsNodes().isNotEmpty())
        rule.onNodeWithText("提示 · 点一下翻面").performClick()
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("1 + x + x²/2! + …", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("14_闪卡复习.png")
        rule.onNodeWithText("记得").performClick()
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("闪卡翻完了", substring = true)).fetchSemanticsNodes().isNotEmpty())
    }

    @Test
    fun libraryLongPressQuickEditHasDelete() {
        val s = app().store
        val id = s.add("长按测试笔记", "正文内容", "灵光一现", null, "{}")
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
        rule.waitForIdle()
        rule.onNodeWithText("长按测试笔记", substring = true).performTouchInput { longClick() }
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("快速编辑（含删除）", substring = true)).fetchSemanticsNodes().isNotEmpty())
        rule.onNodeWithText("快速编辑（含删除）").performClick()
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("删除这条笔记", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("15_快速编辑弹窗.png")
        rule.onNodeWithText("删除这条笔记").performClick()
        rule.waitForIdle()
        rule.onNodeWithText("再点一次确认删除").performClick()
        rule.waitForIdle()
        assertTrue("二次确认后应已删除", vm.note(id) == null)
    }

    @Test
    fun homeQuoteComesFromPoemNote() {
        val s = app().store
        s.add("古诗一首", "海内存知己，天涯若比邻。\n第二行注释", "诗词", null, "{}", listOf("诗词"))
        val vm = MainViewModel(app())
        rule.setContent {
            KuaijiTheme { KuaijiRoot(vm) }
        }
        rule.waitForIdle()
        assertTrue(
            "首页鸡汤应取笔记库里的诗词短句",
            rule.onAllNodes(hasText("海内存知己", substring = true)).fetchSemanticsNodes().isNotEmpty(),
        )
        assertFalse(
            "有笔记短句时不应再固定显示内置随机句",
            rule.onAllNodes(hasText("记录，是思考的开始。", substring = true)).fetchSemanticsNodes().isNotEmpty(),
        )
        shot("16_首页_笔记短句.png")
    }

    @Test
    fun libraryFilterHubShowsGroupedSections() {
        val s = app().store
        s.add("筛选测试笔记", "正文", "学习", null, "{}", listOf("学习"))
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
        rule.waitForIdle()
        rule.onNodeWithText("筛选").performClick()
        rule.waitForIdle()
        assertTrue(rule.onAllNodes(hasText("筛选笔记", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue(rule.onAllNodes(hasText("搜索范围", substring = true)).fetchSemanticsNodes().isNotEmpty())
        assertTrue(rule.onAllNodes(hasText("视图", substring = true)).fetchSemanticsNodes().isNotEmpty())
        rule.onNodeWithTag("hub_scroll").performScrollToNode(hasText("全部标签", substring = true))
        assertTrue(rule.onAllNodes(hasText("全部标签", substring = true)).fetchSemanticsNodes().isNotEmpty())
        shot("19_笔记库_筛选中心.png")
    }

}