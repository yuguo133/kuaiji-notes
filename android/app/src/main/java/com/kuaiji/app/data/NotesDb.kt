package com.kuaiji.app.data

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

/**
 * 和桌面版同名的 kuaiji.db，notes 表结构保持一致（同一套列名/默认值）。
 * v2：drafts / queue；v3：草稿标签、队列标题/标签/元信息、闪卡表 flashcards；
 * v4：notes 增加 sync_uid（双端共享包按它合并去重）。
 */
class NotesDb(context: Context) : SQLiteOpenHelper(context, DB_NAME, null, DB_VERSION) {

    companion object {
        const val DB_NAME = "kuaiji.db"
        const val DB_VERSION = 4
        const val TABLE = "notes"
        const val TABLE_DRAFTS = "drafts"
        const val TABLE_QUEUE = "queue"
        const val TABLE_FLASHCARDS = "flashcards"

        private const val CREATE_NOTES = """
            CREATE TABLE IF NOT EXISTS notes(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT '',
                tags TEXT NOT NULL DEFAULT '[]',
                image_path TEXT,
                meta TEXT NOT NULL DEFAULT '{}',
                pinned INTEGER NOT NULL DEFAULT 0,
                review_state TEXT NOT NULL DEFAULT 'reviewed',
                due_at TEXT NOT NULL DEFAULT '',
                todo_done INTEGER NOT NULL DEFAULT 0,
                review_at TEXT NOT NULL DEFAULT '',
                review_step INTEGER NOT NULL DEFAULT 0,
                review_pick TEXT NOT NULL DEFAULT '',
                translation_text TEXT NOT NULL DEFAULT '',
                translation_lang TEXT NOT NULL DEFAULT '',
                translation_source_hash TEXT NOT NULL DEFAULT '',
                translation_status TEXT NOT NULL DEFAULT 'none',
                translated_at TEXT NOT NULL DEFAULT '',
                sync_uid TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT ''
            )
        """

        private const val CREATE_SETTINGS = """
            CREATE TABLE IF NOT EXISTS settings(
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """

        private const val CREATE_DRAFTS = """
            CREATE TABLE IF NOT EXISTS drafts(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL DEFAULT '',
                image_path TEXT,
                tags TEXT NOT NULL DEFAULT '[]',
                pinned INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT ''
            )
        """

        private const val CREATE_QUEUE = """
            CREATE TABLE IF NOT EXISTS queue(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT '',
                text TEXT NOT NULL DEFAULT '',
                image_path TEXT,
                tags TEXT NOT NULL DEFAULT '[]',
                meta TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT ''
            )
        """

        private const val CREATE_FLASHCARDS = """
            CREATE TABLE IF NOT EXISTS flashcards(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                note_id INTEGER NOT NULL DEFAULT 0,
                front TEXT NOT NULL DEFAULT '',
                back TEXT NOT NULL DEFAULT '',
                due_at TEXT NOT NULL DEFAULT '',
                interval_min INTEGER NOT NULL DEFAULT 0,
                last_review_at TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT ''
            )
        """
    }

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(CREATE_NOTES)
        db.execSQL(CREATE_SETTINGS)
        db.execSQL(CREATE_DRAFTS)
        db.execSQL(CREATE_QUEUE)
        db.execSQL(CREATE_FLASHCARDS)
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        if (oldVersion < 2) {
            db.execSQL(CREATE_DRAFTS)
            db.execSQL(CREATE_QUEUE)
        }
        if (oldVersion < 3) {
            addColumn(db, TABLE_DRAFTS, "tags", "TEXT NOT NULL DEFAULT '[]'")
            addColumn(db, TABLE_QUEUE, "title", "TEXT NOT NULL DEFAULT ''")
            addColumn(db, TABLE_QUEUE, "tags", "TEXT NOT NULL DEFAULT '[]'")
            addColumn(db, TABLE_QUEUE, "meta", "TEXT NOT NULL DEFAULT '{}'")
            db.execSQL(CREATE_FLASHCARDS)
        }
        if (oldVersion < 4) {
            addColumn(db, TABLE, "sync_uid", "TEXT NOT NULL DEFAULT ''")
        }
    }

    override fun onOpen(db: SQLiteDatabase) {
        super.onOpen(db)
        db.execSQL(CREATE_NOTES)
        db.execSQL(CREATE_SETTINGS)
        db.execSQL(CREATE_DRAFTS)
        db.execSQL(CREATE_QUEUE)
        db.execSQL(CREATE_FLASHCARDS)
        // 兼容从旧版/桌面版拷来的库
        addColumn(db, TABLE_DRAFTS, "tags", "TEXT NOT NULL DEFAULT '[]'")
        addColumn(db, TABLE_QUEUE, "title", "TEXT NOT NULL DEFAULT ''")
        addColumn(db, TABLE_QUEUE, "tags", "TEXT NOT NULL DEFAULT '[]'")
        addColumn(db, TABLE_QUEUE, "meta", "TEXT NOT NULL DEFAULT '{}'")
        // 兼容更早的实验版库：notes 缺列时补齐（正常新建/升级时这些列已存在，addColumn 会跳过）
        addColumn(db, TABLE, "meta", "TEXT NOT NULL DEFAULT '{}'")
        addColumn(db, TABLE, "review_state", "TEXT NOT NULL DEFAULT 'reviewed'")
        addColumn(db, TABLE, "due_at", "TEXT NOT NULL DEFAULT ''")
        addColumn(db, TABLE, "todo_done", "INTEGER NOT NULL DEFAULT 0")
        addColumn(db, TABLE, "review_at", "TEXT NOT NULL DEFAULT ''")
        addColumn(db, TABLE, "review_step", "INTEGER NOT NULL DEFAULT 0")
        addColumn(db, TABLE, "review_pick", "TEXT NOT NULL DEFAULT ''")
        addColumn(db, TABLE, "translation_text", "TEXT NOT NULL DEFAULT ''")
        addColumn(db, TABLE, "translation_lang", "TEXT NOT NULL DEFAULT ''")
        addColumn(db, TABLE, "translation_source_hash", "TEXT NOT NULL DEFAULT ''")
        addColumn(db, TABLE, "translation_status", "TEXT NOT NULL DEFAULT 'none'")
        addColumn(db, TABLE, "translated_at", "TEXT NOT NULL DEFAULT ''")
        addColumn(db, TABLE, "sync_uid", "TEXT NOT NULL DEFAULT ''")
    }

    private fun addColumn(db: SQLiteDatabase, table: String, col: String, def: String) {
        try {
            val has = db.rawQuery("PRAGMA table_info($table)", null).use { c ->
                var found = false
                while (c.moveToNext()) {
                    if (c.getString(c.getColumnIndexOrThrow("name")) == col) found = true
                }
                found
            }
            if (!has) db.execSQL("ALTER TABLE $table ADD COLUMN $col $def")
        } catch (_: Throwable) {
        }
    }
}
