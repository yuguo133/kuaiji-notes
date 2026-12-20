package com.kuaiji.app.util

import android.graphics.Bitmap
import android.graphics.BitmapFactory

object ImageUtil {

    /** 整张原图解码（识字/编辑用，注意调用方及时 recycle）。 */
    fun decodeFull(path: String): Bitmap? {
        return try {
            BitmapFactory.decodeFile(path)
        } catch (t: Throwable) {
            null
        }
    }

    /** 按目标宽度下采样解码，避免把整张高分屏截图原样读进内存。 */
    fun decodeSampled(path: String, reqWidth: Int): Bitmap? {
        return try {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeFile(path, bounds)
            if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
            var sample = 1
            while (bounds.outWidth / (sample * 2) >= reqWidth) sample *= 2
            val opts = BitmapFactory.Options().apply { inSampleSize = sample }
            BitmapFactory.decodeFile(path, opts)
        } catch (t: Throwable) {
            null
        }
    }
}