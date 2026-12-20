package com.kuaiji.app.data

data class Note(
    val id: Long = 0,
    val title: String = "",
    val body: String = "",
    val category: String = "",
    val tags: List<String> = emptyList(),
    val imagePath: String? = null,
    val meta: String = "{}",
    val pinned: Boolean = false,
    /** reviewed / unchecked（OCR 低置信，待核对） */
    val reviewState: String = "reviewed",
    /** 到期日 yyyy-MM-dd，空表示没有到期日 */
    val dueAt: String = "",
    val todoDone: Boolean = false,
    /** 间隔复习：上次复习时间、阶梯下标 0..5、单篇开关 in/out/空 */
    val reviewAt: String = "",
    val reviewStep: Int = 0,
    val reviewPick: String = "",
    val translationText: String = "",
    val translationLang: String = "",
    val translationSourceHash: String = "",
    val translationStatus: String = "none",
    val translatedAt: String = "",
    val createdAt: String = "",
    val updatedAt: String = "",
) {
    val needsReview: Boolean get() = reviewState == "unchecked"
    val dueOpen: Boolean get() = dueAt.isNotBlank() && !todoDone
}
