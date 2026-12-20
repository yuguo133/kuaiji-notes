package com.kuaiji.app.data

/** 工坊待整理项：悬浮球截屏识字的结果先到这里，整理好再「存入笔记库」。 */
data class QueueItem(
    val id: Long = 0,
    val title: String = "",
    val text: String = "",
    val imagePath: String? = null,
    val tags: List<String> = emptyList(),
    /** 识字元信息：ocr.level / ocr.filtered / ocr.low_marks 等 */
    val meta: String = "{}",
    val createdAt: String = "",
    val updatedAt: String = "",
)
