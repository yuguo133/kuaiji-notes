package com.kuaiji.app.data

/** 草稿（「记笔记」里写了一半的东西；点上「存入笔记库」才变成正式笔记）。 */
data class Draft(
    val id: Long = 0,
    val title: String = "",
    val body: String = "",
    val imagePath: String? = null,
    val tags: List<String> = emptyList(),
    val pinned: Boolean = false,
    val createdAt: String = "",
    val updatedAt: String = "",
)
