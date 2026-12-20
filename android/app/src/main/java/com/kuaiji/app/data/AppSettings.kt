package com.kuaiji.app.data

import android.content.Context
import android.content.SharedPreferences
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

/**
 * 设置项（对齐桌面版 pages/settings.py 的分组），持久化到 SharedPreferences。
 * 用 Compose 的 mutableState 承载：设置页一改，用到的地方立刻重组生效。
 */
object AppSettings {
    private const val PREFS = "kuaiji_settings"
    private var sp: SharedPreferences? = null

    /** 悬浮球默认不透明度：70% 半透明玻璃感（旧版默认 100% 会一次性迁移过来）。 */
    const val DEFAULT_FLOAT_OPACITY = 70

    /**
     * 悬浮球透明度首次迁移：
     * - 已有 v2 设置：直接用；
     * - 旧版自定义过 30..95：保留用户选择；
     * - 旧版 100（默认实心感）或没存过：降到 70%。
     */
    fun resolveFloatOpacity(savedV2: Int, legacy: Int): Int = when {
        savedV2 >= 0 -> savedV2.coerceIn(30, 100)
        legacy in 30..95 -> legacy
        else -> DEFAULT_FLOAT_OPACITY
    }

    // ---- 外观 ----
    var uiTheme by mutableStateOf("light"); private set
    var fontScale by mutableStateOf("medium"); private set
    /** sans 系统黑体 / serif 系统宋体 / mono 等宽 / cursive 手写体 */
    var fontFamily by mutableStateOf("sans"); private set
    /** zh 简体中文 / en English（部分界面文案；逐步补齐） */
    var uiLang by mutableStateOf("zh"); private set

    // ---- 识字 ----
    var ocrLanguage by mutableStateOf("mixed"); private set

    // ---- 截图 ----
    /** 存入前预览：截屏识字完自动打开整理页 */
    var previewBeforeSave by mutableStateOf(false); private set
    /** 截屏后先框选区域（可切整屏）；默认开启，对齐桌面截屏框选 */
    var regionCapture by mutableStateOf(true); private set
    /** 识别低置信时标「待核对」 */
    var markLowConfidence by mutableStateOf(true); private set

    // ---- 笔记库 ----
    var showThumbnails by mutableStateOf(true); private set
    /** 搜索范围：all / title / body / tags */
    var searchScope by mutableStateOf("all"); private set

    // ---- 复习 / 首页一句 ----
    /** 标签进复习池（逗号分隔），对齐桌面 DEFAULT_REVIEW_TAGS */
    var reviewTags by mutableStateOf("学习,科研,读书,教程"); private set
    /** 标签进每日一句池（逗号分隔），对齐桌面 DEFAULT_LINE_TAGS */
    var lineTags by mutableStateOf("诗词,摘抄,灵感"); private set

    // ---- 悬浮窗 ----
    /** 球直径 dp，32..96，步进 2 */
    var floatSizeDp by mutableIntStateOf(60); private set
    /** gradient 渐变蓝 / ink 墨黑 / auto 跟随主题 */
    var floatStyle by mutableStateOf("gradient"); private set
    /** 30..100，默认 70：半透明渐变，不再是一颗实心纯色球 */
    var floatOpacity by mutableIntStateOf(DEFAULT_FLOAT_OPACITY); private set

    fun init(ctx: Context) {
        val p = ctx.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        sp = p
        uiTheme = p.getString("ui_theme", "light") ?: "light"
        fontScale = p.getString("font_scale", "medium") ?: "medium"
        fontFamily = p.getString("font_family", "sans") ?: "sans"
        uiLang = p.getString("ui_lang", "zh") ?: "zh"
        ocrLanguage = p.getString("ocr_language", "mixed") ?: "mixed"
        previewBeforeSave = p.getBoolean("preview_before_save", false)
        regionCapture = p.getBoolean("region_capture", true)
        markLowConfidence = p.getBoolean("mark_low_confidence", true)
        showThumbnails = p.getBoolean("show_thumbnails", true)
        searchScope = p.getString("search_scope", "all") ?: "all"
        reviewTags = p.getString("review_tags", "学习,科研,读书,教程") ?: "学习,科研,读书,教程"
        lineTags = p.getString("line_tags", "诗词,摘抄,灵感") ?: "诗词,摘抄,灵感"
        floatSizeDp = p.getInt("float_size", 60)
        floatStyle = p.getString("float_style", "gradient") ?: "gradient"
        // v2 迁移：旧版默认 100%（实心感太强），未自定义过的用户一次性降到 70%；
        // 旧版里自定义成 30..95 的保留原值，不覆盖用户选择。
        val savedV2 = p.getInt("float_opacity_v2", -1)
        val legacy = p.getInt("float_opacity", -1)
        floatOpacity = resolveFloatOpacity(savedV2, legacy)
        if (savedV2 < 0) p.edit().putInt("float_opacity_v2", floatOpacity).apply()
    }

    fun updateTheme(v: String) { uiTheme = v; sp?.edit()?.putString("ui_theme", v)?.apply() }
    fun updateFontScale(v: String) { fontScale = v; sp?.edit()?.putString("font_scale", v)?.apply() }
    fun updateFontFamily(v: String) { fontFamily = v; sp?.edit()?.putString("font_family", v)?.apply() }
    fun updateUiLang(v: String) { uiLang = v; sp?.edit()?.putString("ui_lang", v)?.apply() }
    fun updateOcrLanguage(v: String) { ocrLanguage = v; sp?.edit()?.putString("ocr_language", v)?.apply() }
    fun updatePreviewBeforeSave(v: Boolean) { previewBeforeSave = v; sp?.edit()?.putBoolean("preview_before_save", v)?.apply() }
    fun updateRegionCapture(v: Boolean) { regionCapture = v; sp?.edit()?.putBoolean("region_capture", v)?.apply() }
    fun updateMarkLowConfidence(v: Boolean) { markLowConfidence = v; sp?.edit()?.putBoolean("mark_low_confidence", v)?.apply() }
    fun updateShowThumbnails(v: Boolean) { showThumbnails = v; sp?.edit()?.putBoolean("show_thumbnails", v)?.apply() }
    fun updateSearchScope(v: String) { searchScope = v; sp?.edit()?.putString("search_scope", v)?.apply() }
    fun updateReviewTags(v: String) { reviewTags = v; sp?.edit()?.putString("review_tags", v)?.apply() }
    fun updateLineTags(v: String) { lineTags = v; sp?.edit()?.putString("line_tags", v)?.apply() }
    fun updateFloatSize(v: Int) {
        val n = v.coerceIn(32, 96)
        floatSizeDp = n; sp?.edit()?.putInt("float_size", n)?.apply()
    }
    fun updateFloatStyle(v: String) { floatStyle = v; sp?.edit()?.putString("float_style", v)?.apply() }
    fun updateFloatOpacity(v: Int) {
        val n = v.coerceIn(30, 100)
        floatOpacity = n; sp?.edit()?.putInt("float_opacity_v2", n)?.apply()
    }

    fun fontScaleFactor(): Float = when (fontScale) {
        "small" -> 0.9f
        "large" -> 1.12f
        else -> 1f
    }

    fun ocrLanguageLabel(): String = when (ocrLanguage) {
        "zh" -> "仅中文"
        "en" -> "仅英文"
        else -> "中英混合"
    }

    fun reviewTagSet(): Set<String> = splitTags(reviewTags)
    fun lineTagSet(): Set<String> = splitTags(lineTags)

    fun splitTags(raw: String): Set<String> =
        raw.split(',', '，', ' ', '\n').map { it.trim() }.filter { it.isNotEmpty() }.toSet()

    /** 悬浮球最终画法：auto 时深色主题→墨黑，否则渐变蓝。 */
    fun resolvedBallStyle(): String = when (floatStyle) {
        "auto" -> if (uiTheme == "dark") "ink" else "gradient"
        else -> floatStyle
    }
}
