package com.kuaiji.app.util

import com.google.android.gms.tasks.Tasks
import com.google.mlkit.nl.translate.TranslateLanguage
import com.google.mlkit.nl.translate.Translation
import com.google.mlkit.nl.translate.TranslatorOptions
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/**
 * 译文：优先使用 ML Kit 设备端离线翻译（首次需联网下载语言模型，之后离线可用）；
 * 设备不支持/模型没下下来时退回到内置轻量词库，保证界面上不会空着。
 */
object Translate {
    data class Result(val text: String, val targetLang: String, val engine: String)

    fun isChinese(text: String): Boolean {
        val cjk = text.count { it in '\u4e00'..'\u9fff' || it in '\u3400'..'\u4dbf' }
        val letters = text.count { it.isLetter() }
        return cjk > 0 && cjk * 2 >= letters.coerceAtLeast(1)
    }

    fun hash(text: String): String {
        return try {
            val md = MessageDigest.getInstance("SHA-256")
            md.digest(text.toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it) }
        } catch (_: Throwable) {
            text.hashCode().toString(16)
        }
    }

    /**
     * 阻塞调用，放后台线程。target 由检测源语言反向决定：中→英 / 英→中。
     * @throws Throwable 当 ML Kit 和内置词库都没有产出时
     */
    @Throws(Throwable::class)
    fun translateBlocking(text: String): Result {
        val src = if (isChinese(text)) TranslateLanguage.CHINESE else TranslateLanguage.ENGLISH
        val dst = if (src == TranslateLanguage.CHINESE) TranslateLanguage.ENGLISH else TranslateLanguage.CHINESE
        val dstCode = if (dst == TranslateLanguage.ENGLISH) "en" else "zh"
        var mlErr: Throwable? = null
        try {
            val options = TranslatorOptions.Builder()
                .setSourceLanguage(src)
                .setTargetLanguage(dst)
                .build()
            val translator = Translation.getClient(options)
            try {
                Tasks.await(translator.downloadModelIfNeeded(), 90, TimeUnit.SECONDS)
                val out = Tasks.await(translator.translate(text), 30, TimeUnit.SECONDS)
                if (out.isNotBlank()) return Result(out, dstCode, "mlkit")
            } finally {
                try { translator.close() } catch (_: Throwable) {}
            }
        } catch (t: Throwable) {
            mlErr = t
        }
        val fallback = if (src == TranslateLanguage.CHINESE) dictZhToEn(text) else dictEnToZh(text)
        if (fallback.isNotBlank()) return Result(fallback, dstCode, "dict")
        throw mlErr ?: IllegalStateException("翻译失败：首次使用需要联网下载语言模型")
    }

    // ------------------------------------------------------------ 兜底轻量词库

    private val enZh = mapOf(
        "a" to "一个", "about" to "关于", "after" to "之后", "again" to "再次", "all" to "全部",
        "also" to "也", "and" to "和", "answer" to "答案", "are" to "是", "book" to "书",
        "but" to "但是", "can" to "可以", "car" to "汽车", "day" to "天", "do" to "做",
        "first" to "第一", "for" to "为了", "from" to "从", "good" to "好的", "have" to "有",
        "hello" to "你好", "how" to "怎么", "i" to "我", "in" to "在", "is" to "是",
        "it" to "它", "know" to "知道", "learn" to "学习", "like" to "喜欢", "make" to "制作",
        "more" to "更多", "my" to "我的", "need" to "需要", "new" to "新的", "no" to "不",
        "not" to "不", "note" to "笔记", "of" to "的", "on" to "在", "one" to "一",
        "people" to "人们", "please" to "请", "see" to "看", "study" to "学习", "thank" to "感谢",
        "that" to "那个", "the" to "这", "this" to "这个", "time" to "时间", "to" to "去",
        "today" to "今天", "tomorrow" to "明天", "use" to "使用", "want" to "想要", "we" to "我们",
        "what" to "什么", "when" to "什么时候", "where" to "哪里", "who" to "谁", "why" to "为什么",
        "will" to "将会", "with" to "和", "word" to "单词", "work" to "工作", "world" to "世界",
        "write" to "写", "you" to "你", "your" to "你的", "life" to "生活", "love" to "爱",
        "friend" to "朋友", "school" to "学校", "teacher" to "老师", "student" to "学生", "water" to "水",
        "food" to "食物", "morning" to "早上", "night" to "夜晚", "happy" to "开心", "home" to "家",
    )
    private val zhEn = enZh.entries.associate { it.value to it.key } +
        mapOf("今天" to "today", "明天" to "tomorrow", "笔记" to "note", "学习" to "study", "工作" to "work",
            "时间" to "time", "朋友" to "friend", "世界" to "world", "知识" to "knowledge", "记忆" to "memory",
            "快记" to "Kuaiji", "记录" to "record", "思考" to "think", "灵感" to "inspiration", "复习" to "review")

    private fun dictEnToZh(text: String): String {
        val sb = StringBuilder()
        var hits = 0
        Regex("[A-Za-z]+|[^A-Za-z]+").findAll(text).forEach { m ->
            val w = m.value
            if (w.firstOrNull()?.isLetter() == true) {
                val hit = enZh[w.lowercase()]
                if (hit != null) hits++
                sb.append(hit ?: w)
            } else sb.append(w)
        }
        return if (hits > 0) sb.toString() else ""
    }

    private fun dictZhToEn(text: String): String {
        val keys = zhEn.keys.sortedByDescending { it.length }
        val sb = StringBuilder()
        var i = 0
        while (i < text.length) {
            val hit = keys.firstOrNull { text.startsWith(it, i) && it.isNotEmpty() }
            if (hit != null && hit != "的" && hit != "了" && hit != "是" && hit != "不") {
                if (sb.isNotEmpty() && sb.last().isLetter()) sb.append(' ')
                sb.append(zhEn[hit]); i += hit.length
            } else if (text[i].code < 128) {
                sb.append(text[i]); i++
            } else i++
        }
        val out = sb.toString().trim()
        return if (out.any { it.isLetter() }) out else ""
    }
}
