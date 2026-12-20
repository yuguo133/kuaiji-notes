"""SQLite 数据层：settings / notes / queue / tags。

纯 Python，不依赖 Qt，便于单测。数据库与图片统一放在应用数据目录。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from . import dates
from . import search_util
from .defaults import DEFAULT_SETTINGS, SEED_TAGS
from .i18n import tr


def data_dir() -> Path:
    """应用数据目录；测试可用 KUAJI_DATA_DIR 覆盖。"""
    env = os.environ.get("KUAJI_DATA_DIR")
    if env:
        p = Path(env)
    else:
        p = Path.home() / ".kuaiji"
    p.mkdir(parents=True, exist_ok=True)
    return p


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def count_words(text: str) -> int:
    """字数：去掉空白后的字符数（中英文通用）。"""
    return len(re.sub(r"\s+", "", text or ""))


def body_hash(text: str) -> str:
    """原文指纹：用于判断已有译文是否对应当前正文。"""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def format_when(iso: str) -> str:
    """把存储时间格式化为「今天 23:14 / 昨天 20:02 / 12-01 09:30」。"""
    if not iso:
        return ""
    try:
        dt = datetime.strptime(iso[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return iso[:16]
    today = date.today()
    if dt.date() == today:
        return f"{tr('今天', 'Today')} {dt:%H:%M}"
    if (today - dt.date()).days == 1:
        return f"{tr('昨天', 'Yesterday')} {dt:%H:%M}"
    if dt.year == today.year:
        return f"{dt:%m-%d %H:%M}"
    return f"{dt:%Y-%m-%d}"


def _row_to_note(r: sqlite3.Row) -> dict:
    d = dict(r)
    try:
        d["tags"] = json.loads(d.get("tags") or "[]")
    except (TypeError, json.JSONDecodeError):
        d["tags"] = []
    try:
        d["meta"] = json.loads(d.get("meta") or "{}")
    except (TypeError, json.JSONDecodeError):
        d["meta"] = {}
    d["spark"] = d.get("category") == "灵光一现"
    d["has_image"] = bool(d.get("image_path"))
    d["needs_review"] = d.get("review_state") == "pending"
    d["due"] = d.get("due_at") or ""
    d["todo_done"] = bool(d.get("todo_done") or 0)
    d["review_at"] = d.get("review_at") or ""
    d["review_step"] = int(d.get("review_step") or 0)
    d["review_pick"] = d.get("review_pick") or ""
    return d


class Database:
    def __init__(self, path: str | Path | None = None):
        self.base_dir = data_dir()
        self.path = Path(path) if path else self.base_dir / "kuaiji.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path))
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    # ---------- schema ----------
    def _init_schema(self):
        c = self.conn
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings(
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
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
                sync_uid TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS queue(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL DEFAULT '',
                image_path TEXT,
                meta TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tags(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS drafts(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT '',
                body TEXT NOT NULL DEFAULT '',
                tags TEXT NOT NULL DEFAULT '[]',
                image_path TEXT,
                meta TEXT NOT NULL DEFAULT '{}',
                pinned INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS flashcards(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                front TEXT NOT NULL DEFAULT '',
                back TEXT NOT NULL DEFAULT '',
                note_id INTEGER,
                due_at TEXT NOT NULL DEFAULT '',
                interval_days REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        # 旧库迁移：按目标 schema 补齐任意缺失列，不改动已有数据。
        # 旧版本可能缺 meta / pinned / tags.created_at 等后加列，逐表补列即可。
        expected_cols = {
            "notes": [
                ("title", "TEXT NOT NULL DEFAULT ''"),
                ("body", "TEXT NOT NULL DEFAULT ''"),
                ("category", "TEXT NOT NULL DEFAULT ''"),
                ("tags", "TEXT NOT NULL DEFAULT '[]'"),
                ("image_path", "TEXT"),
                ("meta", "TEXT NOT NULL DEFAULT '{}'"),
                ("pinned", "INTEGER NOT NULL DEFAULT 0"),
                ("review_state", "TEXT NOT NULL DEFAULT 'reviewed'"),
                ("due_at", "TEXT NOT NULL DEFAULT ''"),
                ("todo_done", "INTEGER NOT NULL DEFAULT 0"),
                ("review_at", "TEXT NOT NULL DEFAULT ''"),
                ("review_step", "INTEGER NOT NULL DEFAULT 0"),
                ("review_pick", "TEXT NOT NULL DEFAULT ''"),
                ("translation_text", "TEXT NOT NULL DEFAULT ''"),
                ("translation_lang", "TEXT NOT NULL DEFAULT ''"),
                ("translation_source_hash", "TEXT NOT NULL DEFAULT ''"),
                ("translation_status", "TEXT NOT NULL DEFAULT 'none'"),
                ("translated_at", "TEXT NOT NULL DEFAULT ''"),
                ("sync_uid", "TEXT NOT NULL DEFAULT ''"),
                ("created_at", "TEXT NOT NULL DEFAULT ''"),
                ("updated_at", "TEXT NOT NULL DEFAULT ''"),
            ],
            "queue": [
                ("text", "TEXT NOT NULL DEFAULT ''"),
                ("image_path", "TEXT"),
                ("meta", "TEXT NOT NULL DEFAULT '{}'"),
                ("created_at", "TEXT NOT NULL DEFAULT ''"),
                ("updated_at", "TEXT NOT NULL DEFAULT ''"),
            ],
            "tags": [
                ("name", "TEXT NOT NULL DEFAULT ''"),
                ("created_at", "TEXT NOT NULL DEFAULT ''"),
            ],
            "drafts": [
                ("title", "TEXT NOT NULL DEFAULT ''"),
                ("body", "TEXT NOT NULL DEFAULT ''"),
                ("tags", "TEXT NOT NULL DEFAULT '[]'"),
                ("image_path", "TEXT"),
                ("meta", "TEXT NOT NULL DEFAULT '{}'"),
                ("pinned", "INTEGER NOT NULL DEFAULT 0"),
                ("created_at", "TEXT NOT NULL DEFAULT ''"),
                ("updated_at", "TEXT NOT NULL DEFAULT ''"),
            ],
            "flashcards": [
                ("front", "TEXT NOT NULL DEFAULT ''"),
                ("back", "TEXT NOT NULL DEFAULT ''"),
                ("note_id", "INTEGER"),
                ("due_at", "TEXT NOT NULL DEFAULT ''"),
                ("interval_days", "REAL NOT NULL DEFAULT 0"),
                ("created_at", "TEXT NOT NULL DEFAULT ''"),
                ("updated_at", "TEXT NOT NULL DEFAULT ''"),
            ],
        }
        existing_tables = {
            r["name"] for r in c.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        for table, cols_def in expected_cols.items():
            if table not in existing_tables:
                continue  # 全新表由上方 CREATE TABLE IF NOT EXISTS 建好
            have = {r["name"] for r in c.execute(f'PRAGMA table_info("{table}")')}
            for col, ddl in cols_def:
                if col not in have:
                    c.execute(f'ALTER TABLE "{table}" ADD COLUMN {col} {ddl}')
        cur = c.execute("SELECT COUNT(*) AS n FROM tags")
        if cur.fetchone()["n"] == 0:
            for name in SEED_TAGS:
                c.execute("INSERT OR IGNORE INTO tags(name, created_at) VALUES (?, ?)",
                          (name, now_str()))
        c.commit()
        self._backfill_due()

    def _backfill_due(self):
        """老库第一次升级时，把已有笔记里的日期补算成到期日（只跑一次）。"""
        try:
            row = self.conn.execute(
                "SELECT value FROM settings WHERE key='due_backfill'").fetchone()
            if row:
                return
            rows = self.conn.execute(
                "SELECT id, title, body, created_at, due_at FROM notes").fetchall()
            for r in rows:
                if r["due_at"]:
                    continue
                text = f"{r['title'] or ''}\n{(r['body'] or '')[:300]}"
                base = dates.as_date(r["created_at"]) or date.today()
                iso = dates.parse_due_iso(text, base)
                if iso:
                    self.conn.execute("UPDATE notes SET due_at=? WHERE id=?",
                                      (iso, r["id"]))
            self.conn.execute(
                "INSERT OR REPLACE INTO settings(key, value) VALUES ('due_backfill', ?)",
                (json.dumps(True),))
            self.conn.commit()
        except sqlite3.Error:
            pass

    def close(self):
        self.conn.close()

    # ---------- settings ----------
    def get_settings(self) -> dict:
        s = dict(DEFAULT_SETTINGS)
        for r in self.conn.execute("SELECT key, value FROM settings"):
            try:
                s[r["key"]] = json.loads(r["value"])
            except json.JSONDecodeError:
                s[r["key"]] = r["value"]
        if s.get("language") not in ("中英混合", "仅中文", "仅英文"):
            s["language"] = DEFAULT_SETTINGS["language"]
        if s.get("ui_language") not in ("简体中文", "English"):
            s["ui_language"] = DEFAULT_SETTINGS["ui_language"]
        return s

    def set_setting(self, key: str, value):
        self.conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )
        self.conn.commit()

    def save_settings(self, values: dict):
        for k, v in values.items():
            self.set_setting(k, v)

    # ---------- notes ----------
    @staticmethod
    def _guess_due(title: str, body: str, ts: str = "") -> str:
        """从标题 / 正文前 300 字里认出到期日；认不出就空着。"""
        text = f"{title or ''}\n{(body or '')[:300]}"
        base = dates.as_date(ts) or date.today()
        return dates.parse_due_iso(text, base)

    def add_note(self, title: str = "", body: str = "", category: str = "",
                 tags: list[str] | None = None, image_path: str | None = None,
                 created_at: str | None = None, meta: dict | None = None,
                 review_state: str | None = None,
                 due_at: str | None = None,
                 auto_tag: bool = True,
                 review_at: str | None = None) -> int:
        ts = created_at or now_str()
        if review_state is None:
            level = ((meta or {}).get("ocr") or {}).get("level")
            review_state = "pending" if level in ("medium", "low") else "reviewed"
        if due_at is None:
            due_at = self._guess_due(title, body, ts)
        if auto_tag and not tags:
            # 没带标签就按「库里已有的标签」认一遍，绝不造新词；认不出就留空。
            from . import tagger
            tags = tagger.suggest(self, title, body)
        if review_at is None:
            # 进复习池的第一条，排到明天再看；其余的什么都不排。
            from . import review as _review
            rt, lt = _review.rules(self)
            stub = {"tags": tags or [], "category": category,
                    "review_pick": "", "review_at": "", "review_step": 0}
            if _review.pool_of(stub, rt, lt) == _review.POOL_REVIEW:
                review_at = (date.today() + timedelta(days=_review.LADDER[0])).isoformat()
            else:
                review_at = ""
        cur = self.conn.execute(
            "INSERT INTO notes(title, body, category, tags, image_path, meta, "
            "review_state, due_at, review_at, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (title or "", body or "", category or "",
             json.dumps(tags or [], ensure_ascii=False), image_path,
             json.dumps(meta or {}, ensure_ascii=False), review_state,
             due_at or "", review_at or "", ts, ts),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def update_note(self, note_id: int, **fields) -> None:
        allowed = {"title", "body", "category", "tags", "image_path", "pinned",
                   "meta", "review_state", "translation_text", "translation_lang",
                   "translation_source_hash", "translation_status", "translated_at",
                   "due_at", "todo_done", "review_at", "review_step", "review_pick"}
        # 改了正文/标题但没显式给到期日：重新认一遍，否则「明天」改完还挂着旧日子
        if ("title" in fields or "body" in fields) and "due_at" not in fields:
            row = self.conn.execute(
                "SELECT title, body, created_at FROM notes WHERE id=?", (note_id,)
            ).fetchone()
            if row:
                title = fields.get("title", row["title"])
                body = fields.get("body", row["body"])
                fields["due_at"] = self._guess_due(title, body, row["created_at"])
        sets, vals = [], []
        for k, v in fields.items():
            if k not in allowed:
                continue
            if k in ("tags", "meta"):
                v = json.dumps(v or ([] if k == "tags" else {}), ensure_ascii=False)
            if k == "todo_done":
                v = 1 if v else 0
            sets.append(f"{k}=?")
            vals.append(v)
        if not sets:
            return
        # 正文变了但译文不是本次一起写入的：把旧译文标记为过期，保留内容可重译。
        if "body" in fields and "translation_text" not in fields:
            row = self.conn.execute(
                "SELECT translation_source_hash, translation_status FROM notes WHERE id=?",
                (note_id,),
            ).fetchone()
            if (row and row["translation_source_hash"]
                    and row["translation_status"] in ("done", "stale")
                    and row["translation_source_hash"] != body_hash(fields["body"])):
                sets.append("translation_status=?")
                vals.append("stale")
        sets.append("updated_at=?")
        vals.append(now_str())
        vals.append(note_id)
        self.conn.execute(f"UPDATE notes SET {', '.join(sets)} WHERE id=?", vals)
        self.conn.commit()

    def delete_note(self, note_id: int) -> str | None:
        r = self.conn.execute("SELECT image_path FROM notes WHERE id=?", (note_id,)).fetchone()
        self.conn.execute("DELETE FROM notes WHERE id=?", (note_id,))
        self.conn.commit()
        return r["image_path"] if r else None

    def get_note(self, note_id: int) -> dict | None:
        r = self.conn.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
        return _row_to_note(r) if r else None

    def _all_notes(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM notes ORDER BY created_at DESC, id DESC")
        return [_row_to_note(r) for r in rows]

    def search_hits(self, query: str = "", fields: tuple[str, ...] | None = None) -> list:
        """模糊搜索 + 图片信息搜索：返回带相关度 / 命中域 / 图片片段的 SearchHit 列表。"""
        return search_util.search(self._all_notes(), query or "", fields=fields)

    def list_notes(self, query: str = "", include_image_filter: bool = False,
                   fields: tuple[str, ...] | None = None) -> list[dict]:
        """检索：默认标题 / 正文 / 标签 / 图片信息一起查，支持模糊与相关度排序。

        fields 可传 title / body / tags / image 的任意组合（None = 全部）。
        include_image_filter 为旧参数保留，不再使用。
        """
        notes = self._all_notes()
        if not (query or "").strip():
            return notes
        return [h.note for h in search_util.search(notes, query, fields=fields)]

    def set_todo_done(self, note_id: int, done: bool = True) -> None:
        self.conn.execute(
            "UPDATE notes SET todo_done=?, updated_at=? WHERE id=?",
            (1 if done else 0, now_str(), note_id))
        self.conn.commit()

    def count_todo(self) -> int:
        """还挂着、没打勾的待办。"""
        r = self.conn.execute(
            "SELECT COUNT(*) AS n FROM notes"
            " WHERE due_at<>'' AND todo_done=0").fetchone()
        return int(r["n"]) if r else 0

    def count_due_today(self) -> int:
        """今天（含已过期）还没打勾的。"""
        today = date.today().strftime("%Y-%m-%d")
        r = self.conn.execute(
            "SELECT COUNT(*) AS n FROM notes"
            " WHERE due_at<>'' AND due_at<=? AND todo_done=0", (today,)).fetchone()
        return int(r["n"]) if r else 0

    def count_pending_review(self) -> int:
        r = self.conn.execute(
            "SELECT COUNT(*) AS n FROM notes WHERE review_state='pending'"
        ).fetchone()
        return int(r["n"]) if r else 0

    def mark_reviewed(self, note_id: int) -> None:
        """只改核对状态，尽量不触碰正文内容。"""
        self.conn.execute(
            "UPDATE notes SET review_state='reviewed', updated_at=? WHERE id=?",
            (now_str(), note_id),
        )
        self.conn.commit()

    def save_translation(self, note_id: int, text: str, lang: str,
                         source_hash: str) -> None:
        """写入/覆盖译文：同一篇笔记只保留一份，不新增记录。"""
        self.conn.execute(
            "UPDATE notes SET translation_text=?, translation_lang=?,"
            " translation_source_hash=?, translation_status='done', translated_at=?"
            " WHERE id=?",
            (text or "", lang or "", source_hash or "", now_str(), note_id),
        )
        self.conn.commit()

    def clear_translation(self, note_id: int) -> None:
        """只清空译文字段，正文、标题、标签等一概不动。"""
        self.conn.execute(
            "UPDATE notes SET translation_text='', translation_lang='',"
            " translation_source_hash='', translation_status='none', translated_at=''"
            " WHERE id=?",
            (note_id,),
        )
        self.conn.commit()

    def remove_note_image(self, note_id: int) -> str | None:
        r = self.conn.execute("SELECT image_path FROM notes WHERE id=?", (note_id,)).fetchone()
        if not r:
            return None
        path = r["image_path"]
        self.conn.execute(
            "UPDATE notes SET image_path=NULL, updated_at=? WHERE id=?", (now_str(), note_id))
        self.conn.commit()
        return path

    # ---------- queue（工坊待加工） ----------
    def add_queue_item(self, text: str, image_path: str | None = None,
                       meta: dict | None = None) -> int:
        ts = now_str()
        cur = self.conn.execute(
            "INSERT INTO queue(text, image_path, meta, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (text or "", image_path,
             json.dumps(meta or {}, ensure_ascii=False), ts, ts),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def update_queue_item(self, item_id: int, **fields) -> None:
        allowed = {"text", "image_path", "meta"}
        sets, vals = [], []
        for k, v in fields.items():
            if k in allowed:
                if k == "meta":
                    v = json.dumps(v or {}, ensure_ascii=False)
                sets.append(f"{k}=?")
                vals.append(v)
        if not sets:
            return
        sets.append("updated_at=?")
        vals += [now_str(), item_id]
        self.conn.execute(f"UPDATE queue SET {', '.join(sets)} WHERE id=?", vals)
        self.conn.commit()

    def get_queue_item(self, item_id: int) -> dict | None:
        r = self.conn.execute("SELECT * FROM queue WHERE id=?", (item_id,)).fetchone()
        return self._queue_dict(r) if r else None

    def list_queue(self) -> list[dict]:
        rows = self.conn.execute("SELECT * FROM queue ORDER BY created_at ASC, id ASC")
        return [self._queue_dict(r) for r in rows]

    def delete_queue_item(self, item_id: int) -> str | None:
        r = self.conn.execute("SELECT image_path FROM queue WHERE id=?", (item_id,)).fetchone()
        self.conn.execute("DELETE FROM queue WHERE id=?", (item_id,))
        self.conn.commit()
        return r["image_path"] if r else None

    @staticmethod
    def _queue_dict(r: sqlite3.Row) -> dict:
        d = dict(r)
        try:
            d["meta"] = json.loads(d.get("meta") or "{}")
        except (TypeError, json.JSONDecodeError):
            d["meta"] = {}
        d["has_image"] = bool(d.get("image_path"))
        return d

    # ---------- drafts（草稿） ----------
    def add_draft(self, title: str = "", body: str = "",
                  tags: list[str] | None = None,
                  image_path: str | None = None,
                  meta: dict | None = None) -> int:
        ts = now_str()
        cur = self.conn.execute(
            "INSERT INTO drafts(title, body, tags, image_path, meta, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (title or "", body or "", json.dumps(tags or [], ensure_ascii=False),
             image_path, json.dumps(meta or {}, ensure_ascii=False), ts, ts),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def update_draft(self, draft_id: int, **fields) -> None:
        allowed = {"title", "body", "tags", "image_path", "pinned", "meta"}
        sets, vals = [], []
        for k, v in fields.items():
            if k not in allowed:
                continue
            if k == "tags":
                v = json.dumps(v or [], ensure_ascii=False)
            elif k == "meta":
                v = json.dumps(v or {}, ensure_ascii=False)
            sets.append(f"{k}=?")
            vals.append(v)
        if not sets:
            return
        sets.append("updated_at=?")
        vals += [now_str(), draft_id]
        self.conn.execute(f"UPDATE drafts SET {', '.join(sets)} WHERE id=?", vals)
        self.conn.commit()

    def get_draft(self, draft_id: int) -> dict | None:
        r = self.conn.execute("SELECT * FROM drafts WHERE id=?", (draft_id,)).fetchone()
        return self._draft_dict(r) if r else None

    def list_drafts(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM drafts ORDER BY pinned DESC, updated_at DESC, id DESC")
        return [self._draft_dict(r) for r in rows]

    def delete_draft(self, draft_id: int) -> str | None:
        r = self.conn.execute("SELECT image_path FROM drafts WHERE id=?", (draft_id,)).fetchone()
        self.conn.execute("DELETE FROM drafts WHERE id=?", (draft_id,))
        self.conn.commit()
        return r["image_path"] if r else None

    @staticmethod
    def _draft_dict(r: sqlite3.Row) -> dict:
        d = dict(r)
        try:
            d["tags"] = json.loads(d.get("tags") or "[]")
        except (TypeError, json.JSONDecodeError):
            d["tags"] = []
        try:
            d["meta"] = json.loads(d.get("meta") or "{}")
        except (TypeError, json.JSONDecodeError):
            d["meta"] = {}
        d["has_image"] = bool(d.get("image_path"))
        return d

    # ---------- flashcards（极简闪卡） ----------
    @staticmethod
    def _flashcard_dict(r: sqlite3.Row) -> dict:
        d = dict(r)
        try:
            d["interval_days"] = float(d.get("interval_days") or 0)
        except (TypeError, ValueError):
            d["interval_days"] = 0.0
        return d

    def add_flashcard(self, front: str, back: str = "",
                      note_id: int | None = None,
                      due_at: str | None = None) -> int:
        ts = now_str()
        cur = self.conn.execute(
            "INSERT INTO flashcards(front, back, note_id, due_at, interval_days,"
            " created_at, updated_at) VALUES (?, ?, ?, ?, 0, ?, ?)",
            (front or "", back or "", note_id, due_at or ts, ts, ts),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def get_flashcard(self, card_id: int) -> dict | None:
        r = self.conn.execute(
            "SELECT * FROM flashcards WHERE id=?", (card_id,)).fetchone()
        return self._flashcard_dict(r) if r else None

    def list_flashcards(self) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM flashcards ORDER BY due_at ASC, id ASC")
        return [self._flashcard_dict(r) for r in rows]

    def due_flashcards(self, now: str | None = None) -> list[dict]:
        """到期（含已逾期）的闪卡；按到期时间从早到晚。"""
        rows = self.conn.execute(
            "SELECT * FROM flashcards WHERE due_at <= ? ORDER BY due_at ASC, id ASC",
            (now or now_str(),),
        )
        return [self._flashcard_dict(r) for r in rows]

    def count_flashcards(self) -> int:
        r = self.conn.execute("SELECT COUNT(*) AS n FROM flashcards").fetchone()
        return int(r["n"]) if r else 0

    def delete_flashcard(self, card_id: int) -> None:
        self.conn.execute("DELETE FROM flashcards WHERE id=?", (card_id,))
        self.conn.commit()

    def update_flashcard(self, card_id: int, **fields) -> None:
        allowed = {"front", "back", "note_id", "due_at", "interval_days"}
        sets, vals = [], []
        for k, v in fields.items():
            if k in allowed:
                sets.append(f"{k}=?")
                vals.append(v)
        if not sets:
            return
        sets.append("updated_at=?")
        vals += [now_str(), card_id]
        self.conn.execute(
            f"UPDATE flashcards SET {', '.join(sets)} WHERE id=?", vals)
        self.conn.commit()

    def review_flashcard(self, card_id: int, remembered: bool) -> dict | None:
        """两档反馈：记得→间隔拉长、下次更晚；忘了→10 分钟后再出现。"""
        card = self.get_flashcard(card_id)
        if not card:
            return None
        now = datetime.now()
        if remembered:
            prev = float(card.get("interval_days") or 0)
            days = 1 if prev < 1 else min(60.0, round(prev * 2.5))
            due = now + timedelta(days=days)
            interval = days
        else:
            interval = 0.0
            due = now + timedelta(minutes=10)
        self.update_flashcard(
            card_id, interval_days=interval,
            due_at=due.strftime("%Y-%m-%d %H:%M:%S"))
        return self.get_flashcard(card_id)

    # ---------- tags ----------
    def list_tags(self) -> list[str]:
        return [r["name"] for r in self.conn.execute("SELECT name FROM tags ORDER BY id ASC")]
    def add_tag(self, name: str) -> None:
        name = name.strip()
        if not name:
            return
        self.conn.execute("INSERT OR IGNORE INTO tags(name, created_at) VALUES (?, ?)",
                          (name, now_str()))
        self.conn.commit()
