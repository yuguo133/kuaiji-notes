package com.kuaiji.app

import com.kuaiji.app.util.TextUtil
import org.junit.Assert.assertEquals
import org.junit.Test

class TextUtilTest {

    @Test
    fun title_takes_first_nonempty_line() {
        assertEquals("今天天气不错", TextUtil.titleFromBody("\n\n  今天天气不错  \n第二行"))
    }

    @Test
    fun title_truncates_long_line() {
        val s = "一".repeat(50)
        val t = TextUtil.titleFromBody(s, 40)
        assertEquals(41, t.length)
        assertEquals("…", t.last().toString())
    }

    @Test
    fun title_empty_when_blank() {
        assertEquals("", TextUtil.titleFromBody("   \n\t "))
    }

    @Test
    fun join_chinese_visual_lines_directly() {
        assertEquals("今天天气不错我们去公园", TextUtil.joinOcrLines(listOf("今天天气不错", "我们去公园")))
    }

    @Test
    fun join_keeps_newline_after_sentence_end() {
        assertEquals("第一句。\n第二句", TextUtil.joinOcrLines(listOf("第一句。", "第二句")))
    }

    @Test
    fun join_bullets_start_new_line() {
        assertEquals("要点：\n1. 第一条\n2. 第二条", TextUtil.joinOcrLines(listOf("要点：", "1. 第一条", "2. 第二条")))
    }

    @Test
    fun join_english_lines_with_space() {
        assertEquals("hello world", TextUtil.joinOcrLines(listOf("hello", "world")))
    }

    @Test
    fun join_skips_blank_lines() {
        assertEquals("前面后面", TextUtil.joinOcrLines(listOf("", "前面", "  ", "后面")))
    }

    @Test
    fun assemble_blocks_with_blank_line() {
        val blocks = listOf(listOf("第一段第一行", "第一段第二行"), listOf("第二段"))
        assertEquals("第一段第一行第一段第二行\n\n第二段", TextUtil.assembleOcr(blocks))
    }

    @Test
    fun assemble_skips_blank_blocks() {
        assertEquals("只有一段", TextUtil.assembleOcr(listOf(listOf("  "), listOf("只有一段"), emptyList())))
    }

    @Test
    fun preview_collapses_whitespace_and_truncates() {
        assertEquals("a b c", TextUtil.preview("  a \n b\t c "))
        val p = TextUtil.preview("一二三四五六七八九十", 5)
        assertEquals("一二三四五…", p)
    }

    @Test
    fun char_count_ignores_whitespace() {
        assertEquals(4, TextUtil.charCount(" 你好 \n 世界 "))
    }

    @Test
    fun append_ocr_text_fills_blank_body() {
        assertEquals("图里的字", TextUtil.appendOcrText("", "图里的字"))
        assertEquals("图里的字", TextUtil.appendOcrText("  \n\t", " 图里的字 "))
    }

    @Test
    fun append_ocr_text_keeps_existing_words() {
        assertEquals("自己写的\n\n识别出来的", TextUtil.appendOcrText("自己写的", "识别出来的"))
        assertEquals("自己写的\n\n识别出来的", TextUtil.appendOcrText("自己写的  \n", "  识别出来的 "))
    }

    @Test
    fun append_ocr_text_ignores_empty_result() {
        assertEquals("自己写的", TextUtil.appendOcrText("自己写的", "   "))
        assertEquals("", TextUtil.appendOcrText("", ""))
    }
}