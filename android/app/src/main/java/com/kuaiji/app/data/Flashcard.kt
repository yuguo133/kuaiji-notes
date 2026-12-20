package com.kuaiji.app.data

/** 闪卡：front 正面（提示），back 背面（答案），dueAt yyyy-MM-dd HH:mm:ss。 */
data class Flashcard(
    val id: Long = 0,
    val noteId: Long = 0,
    val front: String = "",
    val back: String = "",
    val dueAt: String = "",
    val intervalMin: Int = 0,
    val lastReviewAt: String = "",
    val createdAt: String = "",
)
