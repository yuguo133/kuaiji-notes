package com.kuaiji.app.util

import android.content.Context
import android.net.Uri
import java.io.File
import java.util.UUID

/** 把相册/文件选择器选的图片复制到应用私有目录，存下稳定路径。 */
object ImageFiles {
    fun importUri(ctx: Context, uri: Uri): String? {
        return try {
            val dir = File(ctx.filesDir, "images").apply { mkdirs() }
            val name = "img_" + UUID.randomUUID().toString().take(8) + ".jpg"
            val out = File(dir, name)
            ctx.contentResolver.openInputStream(uri)?.use { input ->
                out.outputStream().use { output -> input.copyTo(output) }
            } ?: return null
            out.absolutePath
        } catch (_: Throwable) {
            null
        }
    }
}
