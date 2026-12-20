package com.kuaiji.app.util

import com.kuaiji.app.data.Note

/** 桌面 related.py：中文二元组 + 英文整词重合 + 同标签加分，取 Top3，给理由。 */
object Related {
    data class Item(val note: Note, val reason: String, val score: Int)

    fun tokens(text: String): Set<String> {
        val out = HashSet<String>()
        val cjk = Regex("[\\u4e00-\\u9fff]+").findAll(text).map { it.value }.toList()
        for (run in cjk) {
            if (run.length == 1) continue
            for (i in 0 until run.length - 1) out.add(run.substring(i, i + 2))
        }
        Regex("[A-Za-z]{3,}").findAll(text).forEach { out.add(it.value.lowercase()) }
        return out
    }

    fun find(note: Note, all: List<Note>, limit: Int = 3): List<Item> {
        val base = tokens(note.title + " " + note.body)
        val tags = (note.tags + note.category).filter { it.isNotBlank() }.toSet()
        val items = ArrayList<Item>()
        for (n in all) {
            if (n.id == note.id) continue
            val t = tokens(n.title + " " + n.body)
            val shared = base.intersect(t)
            val sameTags = tags.intersect((n.tags + n.category).filter { it.isNotBlank() }.toSet())
            val score = shared.size + sameTags.size * 3
            if (score <= 0) continue
            val parts = ArrayList<String>()
            if (shared.isNotEmpty()) parts.add("共同：" + shared.take(4).joinToString("、"))
            if (sameTags.isNotEmpty()) parts.add("同标签：" + sameTags.joinToString("、"))
            items.add(Item(n, parts.joinToString(" · "), score))
        }
        return items.sortedWith(compareByDescending<Item> { it.score }.thenByDescending { it.note.updatedAt }).take(limit)
    }
}
