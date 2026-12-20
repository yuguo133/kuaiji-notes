"""双端笔记共享包（.kuaiji，ZIP 格式）。

同一个文件在 Windows 桌面版和 Android 版都能导出 / 导入：
- manifest.json 记录 notes + flashcards，不含草稿/工坊等临时数据；
- images/<hash>.<ext> 存原图（按内容哈希去重）；
- 每条笔记带稳定 sync_uid：首次导入后两端同一篇笔记 uid 相同，
  之后再次互传会按 uid 合并：新的覆盖旧的，旧版本跳过，不会越导越多。

纯标准库实现，不依赖 Qt，方便单测。Android 端 SyncBundle.kt 用同一格式。
"""
from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

FORMAT = "kuaiji-share"
VERSION = 1

NOTE_FIELDS = (
    "sync_uid", "title", "body", "category", "tags", "image_path", "meta",
    "pinned", "review_state", "due_at", "todo_done", "review_at", "review_step",
    "review_pick", "translation_text", "translation_lang",
    "translation_source_hash", "translation_status", "translated_at",
    "created_at", "updated_at",
)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _table_cols(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}


def _ensure_sync_uid(conn: sqlite3.Connection) -> None:
    cols = _table_cols(conn, "notes")
    if "sync_uid" not in cols:
        conn.execute("ALTER TABLE notes ADD COLUMN sync_uid TEXT NOT NULL DEFAULT ''")
    rows = conn.execute("SELECT id FROM notes WHERE sync_uid IS NULL OR sync_uid=''").fetchall()
    for r in rows:
        conn.execute("UPDATE notes SET sync_uid=? WHERE id=?", (uuid.uuid4().hex, int(r[0])))
    if rows:
        conn.commit()


def _parse_tags(raw) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    try:
        v = json.loads(raw or "[]")
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    return []


def _parse_meta(raw) -> dict:
    if isinstance(raw, dict):
        return dict(raw)
    try:
        v = json.loads(raw or "{}")
        return v if isinstance(v, dict) else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}


def _pack_image(path, out: dict[str, bytes]) -> str | None:
    if not path:
        return None
    try:
        p = Path(str(path))
        if not p.is_file():
            return None
        data = p.read_bytes()
    except OSError:
        return None
    if not data:
        return None
    ext = p.suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"):
        ext = ".png"
    key = hashlib.sha1(data).hexdigest()[:20] + ext
    out[key] = data
    return key


def export_bundle(db, out_path: str | Path) -> dict:
    """把当前笔记库（笔记 + 原图 + 闪卡）导出为 .kuaiji 包。"""
    conn: sqlite3.Connection = db.conn
    conn.row_factory = sqlite3.Row
    _ensure_sync_uid(conn)
    cols = _table_cols(conn, "notes")
    rows = conn.execute("SELECT * FROM notes ORDER BY id ASC").fetchall()

    images: dict[str, bytes] = {}
    notes: list[dict] = []
    id_to_uid: dict[int, str] = {}
    for r in rows:
        d = dict(r)
        note_id = int(d.get("id") or 0)
        uid = str(d.get("sync_uid") or "").strip()
        if not uid:
            uid = uuid.uuid4().hex
            conn.execute("UPDATE notes SET sync_uid=? WHERE id=?", (uid, note_id))
        id_to_uid[note_id] = uid
        meta = _parse_meta(d.get("meta"))
        meta_out = copy.deepcopy(meta)
        extra_keys: list[str] = []
        for p in (meta.get("extra_images") or []):
            key = _pack_image(p, images)
            if key:
                extra_keys.append(key)
        meta_out.pop("extra_images", None)
        ocr_src_key = None
        if isinstance(meta_out.get("ocr"), dict):
            ocr_src_key = _pack_image(meta.get("ocr", {}).get("source_image"), images)
            meta_out["ocr"].pop("source_image", None)
        image_key = _pack_image(d.get("image_path"), images)

        note = {
            "sync_uid": uid,
            "title": d.get("title") or "",
            "body": d.get("body") or "",
            "category": d.get("category") or "",
            "tags": _parse_tags(d.get("tags")),
            "image": image_key,
            "extra_images": extra_keys,
            "ocr_source_image": ocr_src_key,
            "meta": meta_out,
            "pinned": int(d.get("pinned") or 0),
            "review_state": d.get("review_state") or "reviewed",
            "due_at": d.get("due_at") or "",
            "todo_done": int(d.get("todo_done") or 0),
            "review_at": d.get("review_at") or "",
            "review_step": int(d.get("review_step") or 0),
            "review_pick": d.get("review_pick") or "",
            "translation_text": d.get("translation_text") or "",
            "translation_lang": d.get("translation_lang") or "",
            "translation_source_hash": d.get("translation_source_hash") or "",
            "translation_status": d.get("translation_status") or "none",
            "translated_at": d.get("translated_at") or "",
            "created_at": d.get("created_at") or _now(),
            "updated_at": d.get("updated_at") or d.get("created_at") or _now(),
        }
        # 只带出本端确实存在的列（老库缺列时用默认值）
        for k in list(note.keys()):
            if k in ("image", "extra_images", "ocr_source_image", "sync_uid") or k in cols:
                continue
            note.pop(k, None)
        notes.append(note)

    cards: list[dict] = []
    if "flashcards" in {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        fcols = _table_cols(conn, "flashcards")
        for r in conn.execute("SELECT * FROM flashcards ORDER BY id ASC").fetchall():
            d = dict(r)
            interval_min = 0
            if "interval_days" in fcols:
                try:
                    interval_min = int(round(float(d.get("interval_days") or 0) * 1440))
                except (TypeError, ValueError):
                    interval_min = 0
            elif "interval_min" in fcols:
                interval_min = int(d.get("interval_min") or 0)
            nid = d.get("note_id")
            cards.append({
                "note_uid": id_to_uid.get(int(nid)) if nid is not None else None,
                "front": d.get("front") or "",
                "back": d.get("back") or "",
                "due_at": d.get("due_at") or "",
                "interval_min": interval_min,
                "last_review_at": d.get("last_review_at") or "",
                "created_at": d.get("created_at") or _now(),
                "updated_at": d.get("updated_at") or _now(),
            })

    manifest = {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": _now(),
        "platform": "windows",
        "notes": notes,
        "flashcards": cards,
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
        for key, data in images.items():
            z.writestr(f"images/{key}", data)
    tmp.replace(out)
    return {"notes": len(notes), "flashcards": len(cards), "images": len(images), "path": str(out)}


def _safe_name(key: str) -> str:
    name = Path(str(key)).name
    return "shared_" + "".join(ch for ch in name if ch.isalnum() or ch in "._-")[:64]


def import_bundle(db, in_path: str | Path) -> dict:
    """从 .kuaiji 包合并进当前笔记库：按 sync_uid 更新/去重，不删本地已有笔记。"""
    conn: sqlite3.Connection = db.conn
    conn.row_factory = sqlite3.Row
    _ensure_sync_uid(conn)
    conn.commit()
    with zipfile.ZipFile(in_path, "r") as z:
        try:
            manifest = json.loads(z.read("manifest.json").decode("utf-8"))
        except KeyError as e:
            raise ValueError("不是有效的快记共享包（缺 manifest.json）") from e
        if manifest.get("format") != FORMAT:
            raise ValueError("不是快记共享包")
        images_dir = Path(db.base_dir) / "images"
        images_dir.mkdir(parents=True, exist_ok=True)
        image_map: dict[str, str] = {}
        for name in z.namelist():
            if not name.startswith("images/") or name.endswith("/"):
                continue
            key = name[len("images/"):]
            target = images_dir / _safe_name(key)
            data = z.read(name)
            if not target.is_file() or target.stat().st_size != len(data):
                target.write_bytes(data)
            image_map[key] = str(target)

    def img(key):
        return image_map.get(key) if key else None

    cols = _table_cols(conn, "notes")
    now = _now()
    added = updated = skipped = 0
    uid_to_id: dict[str, int] = {}
    # 现有笔记索引
    existing_rows = conn.execute("SELECT * FROM notes ORDER BY id ASC").fetchall()
    by_uid: dict[str, dict] = {}
    for r in existing_rows:
        d = dict(r)
        if d.get("sync_uid"):
            by_uid[str(d["sync_uid"])] = d

    for item in manifest.get("notes") or []:
        if not isinstance(item, dict):
            continue
        uid = str(item.get("sync_uid") or "").strip() or uuid.uuid4().hex
        title = str(item.get("title") or "")
        body = str(item.get("body") or "")
        created = str(item.get("created_at") or now)
        updated_at = str(item.get("updated_at") or created)
        local = by_uid.get(uid)
        if local is None:
            # 兼容老包/老库：没有 uid 时按创建时间+标题+正文认领
            for d in by_uid.values():
                if (not d.get("sync_uid") and d.get("created_at") == created
                        and (d.get("title") or "") == title and (d.get("body") or "") == body):
                    local = d
                    break
            if local is None:
                for r in existing_rows:
                    d = dict(r)
                    if (not d.get("sync_uid") and d.get("created_at") == created
                            and (d.get("title") or "") == title and (d.get("body") or "") == body):
                        local = d
                        break
        if local is not None:
            old_id = int(local["id"])
            uid_to_id[uid] = old_id
            local_uid = str(local.get("sync_uid") or "")
            if not local_uid:
                conn.execute("UPDATE notes SET sync_uid=? WHERE id=?", (uid, old_id))
                local["sync_uid"] = uid
                by_uid[uid] = local
            local_updated = str(local.get("updated_at") or "")
            fields = _note_fields_from_item(item, image_map, uid, created, updated_at)
            if updated_at < local_updated:
                skipped += 1
                continue
            if updated_at == local_updated:
                cmp_cols = [k for k in fields if k in cols and k not in ("sync_uid", "tags_list")]
                same = all(
                    str(local.get(k) if local.get(k) is not None else "") == str(fields[k] if fields[k] is not None else "")
                    for k in cmp_cols
                )
                if same:
                    skipped += 1
                    continue
            sets = [f"{k}=?" for k in fields if k in cols]
            vals = [fields[k] for k in fields if k in cols]
            if sets:
                vals.append(old_id)
                conn.execute(f"UPDATE notes SET {', '.join(sets)} WHERE id=?", vals)
                updated += 1
            else:
                skipped += 1
            continue

        fields = _note_fields_from_item(item, image_map, uid, created, updated_at)
        use_cols = [k for k in fields if k in cols]
        cur = conn.execute(
            f"INSERT INTO notes({', '.join(use_cols)}) VALUES ({', '.join('?' * len(use_cols))})",
            [fields[k] for k in use_cols],
        )
        new_id = int(cur.lastrowid)
        uid_to_id[uid] = new_id
        added += 1
        for tag in fields.get("tags_list") or []:
            conn.execute("INSERT OR IGNORE INTO tags(name, created_at) VALUES (?, ?)", (tag, now))

    # 闪卡：同一 note_id + 正反面已存在就跳过
    card_exists: set[tuple] = set()
    for r in conn.execute("SELECT note_id, front, back FROM flashcards").fetchall():
        card_exists.add((r[0], r[1], r[2]))
    cards_added = cards_skipped = 0
    fcols = _table_cols(conn, "flashcards")
    for c in manifest.get("flashcards") or []:
        if not isinstance(c, dict):
            continue
        front = str(c.get("front") or "")
        back = str(c.get("back") or "")
        if not front and not back:
            continue
        note_uid = c.get("note_uid")
        note_id = uid_to_id.get(str(note_uid)) if note_uid else None
        key = (note_id, front, back)
        if key in card_exists:
            cards_skipped += 1
            continue
        interval_min = int(c.get("interval_min") or 0)
        due_at = str(c.get("due_at") or now)
        created = str(c.get("created_at") or now)
        updated_at = str(c.get("updated_at") or created)
        if "interval_days" in fcols:
            conn.execute(
                "INSERT INTO flashcards(front, back, note_id, due_at, interval_days, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (front, back, note_id, due_at, interval_min / 1440.0, created, updated_at),
            )
        else:
            conn.execute(
                "INSERT INTO flashcards(note_id, front, back, due_at, interval_min, last_review_at, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (note_id, front, back, due_at, interval_min, str(c.get("last_review_at") or ""), created),
            )
        card_exists.add(key)
        cards_added += 1
    conn.commit()
    return {"added": added, "updated": updated, "skipped": skipped,
            "cards_added": cards_added, "cards_skipped": cards_skipped}


def _note_fields_from_item(item: dict, image_map: dict[str, str], uid: str,
                           created: str, updated_at: str) -> dict:
    meta = copy.deepcopy(item.get("meta") if isinstance(item.get("meta"), dict) else {})
    extra = [image_map.get(k) for k in (item.get("extra_images") or []) if image_map.get(k)]
    if extra:
        meta["extra_images"] = extra
    else:
        meta.pop("extra_images", None)
    ocr_key = item.get("ocr_source_image")
    if ocr_key and image_map.get(ocr_key):
        if not isinstance(meta.get("ocr"), dict):
            meta["ocr"] = {}
        meta["ocr"]["source_image"] = image_map[ocr_key]
    fields = {
        "sync_uid": uid,
        "title": str(item.get("title") or ""),
        "body": str(item.get("body") or ""),
        "category": str(item.get("category") or ""),
        "tags": json.dumps(_parse_tags(item.get("tags")), ensure_ascii=False),
        "tags_list": _parse_tags(item.get("tags")),
        "image_path": image_map.get(item.get("image")) if item.get("image") else None,
        "meta": json.dumps(meta, ensure_ascii=False),
        "pinned": int(item.get("pinned") or 0),
        "review_state": str(item.get("review_state") or "reviewed"),
        "due_at": str(item.get("due_at") or ""),
        "todo_done": int(item.get("todo_done") or 0),
        "review_at": str(item.get("review_at") or ""),
        "review_step": int(item.get("review_step") or 0),
        "review_pick": str(item.get("review_pick") or ""),
        "translation_text": str(item.get("translation_text") or ""),
        "translation_lang": str(item.get("translation_lang") or ""),
        "translation_source_hash": str(item.get("translation_source_hash") or ""),
        "translation_status": str(item.get("translation_status") or "none"),
        "translated_at": str(item.get("translated_at") or ""),
        "created_at": created,
        "updated_at": updated_at,
    }
    return fields