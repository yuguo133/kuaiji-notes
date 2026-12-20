package com.kuaiji.app.util

import org.json.JSONArray
import org.json.JSONObject

/** notes.meta / queue.meta 里 OCR 相关信息的读写。 */
object MetaUtil {
    data class OcrMeta(
        val level: String = "high",
        val filtered: List<String> = emptyList(),
        val lowMarks: List<String> = emptyList(),
        val sourceImage: String = "",
        val engine: String = "mlkit",
    )

    fun ocr(meta: String?): OcrMeta {
        if (meta.isNullOrBlank()) return OcrMeta()
        return try {
            val o = JSONObject(meta).optJSONObject("ocr") ?: return OcrMeta()
            OcrMeta(
                level = o.optString("level", "high"),
                filtered = arr(o.optJSONArray("filtered")),
                lowMarks = arr(o.optJSONArray("low_marks")),
                sourceImage = o.optString("source_image", ""),
                engine = o.optString("engine", "mlkit"),
            )
        } catch (_: Throwable) {
            OcrMeta()
        }
    }

    fun buildOcr(
        level: String,
        filtered: List<String>,
        lowMarks: List<String>,
        sourceImage: String,
        engine: String = "mlkit",
    ): String {
        val o = JSONObject()
        o.put("level", level)
        o.put("filtered", JSONArray(filtered))
        o.put("low_marks", JSONArray(lowMarks))
        o.put("source_image", sourceImage)
        o.put("engine", engine)
        return JSONObject().put("ocr", o).toString()
    }

    private fun arr(a: JSONArray?): List<String> {
        if (a == null) return emptyList()
        val out = ArrayList<String>(a.length())
        for (i in 0 until a.length()) {
            val s = a.optString(i, "")
            if (s.isNotBlank()) out.add(s)
        }
        return out
    }
}
