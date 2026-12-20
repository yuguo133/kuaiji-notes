package com.kuaiji.app.util

/** 桌面 assist.py「提一句」：从正文里抽 结果 / 原因 / 下次 三行；原文没写的标「推断」。 */
object Summary {
    data class Line(val label: String, val text: String, val inferred: Boolean)

    private val RESULT_KEYS = listOf("结果", "完成", "产出", "做了", "收获", "发现", "结论", "输出", "实现", "通过", "得到", "最终", "写完", "进展", "提交", "上线")
    private val REASON_KEYS = listOf("因为", "原因", "由于", "导致", "之所以", "归因", "得益于", "源于", "因为")
    private val NEXT_KEYS = listOf("下次", "以后", "接下来", "改进", "避免", "后续", "计划", "准备", "明天", "坚持", "需要", "试着", "争取")
    private val CUE = listOf("复盘", "项目", "输出", "学习", "实验", "考试", "读书", "课程", "会议", "论文", "反思", "总结", "打卡", "训练", "科研", "教程")

    fun hasCue(body: String): Boolean = CUE.any { body.contains(it) } || body.length >= 60

    fun summarize(body: String): List<Line> {
        val sentences = body.split(Regex("[\\n。！？!?；;]+"))
            .map { it.trim().trimStart('-', '•', '·', '*', ' ') }
            .filter { it.length >= 3 }
        if (sentences.isEmpty()) return emptyList()

        val result = sentences.firstOrNull { s -> RESULT_KEYS.any { s.contains(it) } }
        val reason = sentences.firstOrNull { s -> REASON_KEYS.any { s.contains(it) } }
        val next = sentences.firstOrNull { s -> NEXT_KEYS.any { s.contains(it) } }

        val resLine = if (result != null) Line("结果", clip(result), false)
        else Line("结果", clip(sentences.first()), true)

        val reasonLine = when {
            reason != null -> Line("原因", clip(reason), false)
            sentences.size >= 2 -> Line("原因", clip(sentences[1]), true)
            else -> Line("原因", "原文没写，可补一句为什么", true)
        }

        val nextLine = if (next != null) Line("下次", clip(next), false)
        else if (sentences.size >= 3) Line("下次", clip(sentences.last()), true)
        else Line("下次", "原文没写，可补一句下次怎么做", true)

        return listOf(resLine, reasonLine, nextLine)
    }

    fun copyText(lines: List<Line>): String = lines.joinToString("\n") { "${it.label}: ${it.text}" }

    private fun clip(s: String): String = if (s.length > 80) s.take(80).trimEnd() + "…" else s
}
