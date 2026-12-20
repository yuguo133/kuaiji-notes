"""截图 → 识字 → 自动入库 → 完成反馈（撤销 / 贴图 / 送工坊 / 重新识别）。"""
from __future__ import annotations

import re

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QPixmap, QImage
from PySide6.QtWidgets import QApplication

from .capture import CaptureOverlay
from .defaults import SPARK_CATEGORY
from .i18n import tr
from .pin_window import PinManager
from .scroll_capture import ScrollCapture
from .storage import ImageStore
from .widgets.preview_card import PreviewCard
from .widgets.toast import Toast, ActionToast


class OcrWorker(QThread):
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, image: QImage, lang: str = "chi_sim+eng", parent=None):
        super().__init__(parent)
        self._image = image
        self._lang = lang

    def run(self):
        from . import ocr          # 懒导入：启动时不背 numpy / onnxruntime（约 50MB + 800MB 提交）
        try:
            self.done.emit(ocr.recognize_layout(self._image, self._lang))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class CaptureFlow(QObject):
    """一次框选识别的生命周期：默认零操作入库，按钮只是可选的后悔药。"""

    def __init__(self, db, window, images: ImageStore | None = None, parent=None):
        super().__init__(parent)
        self._db = db
        self._window = window
        self._images = images or ImageStore(db.base_dir)
        self._overlay: CaptureOverlay | None = None
        self._worker: OcrWorker | None = None
        self._busy = False
        self._job: tuple[int | None, str | None, str | None] = (None, None, None)
        self._scroll: ScrollCapture | None = None
        self._seg_images: list[QImage] = []
        self._seg_paths: list[str | None] = []
        self._seg_results: list[dict] = []
        self._seg_errors: list[str] = []
        self._seg_index = 0
        self._seg_message = ""
        # 存入前预览：在框选开始时快照设置，识别中途切换不影响本次任务。
        self._preview_enabled = False
        self._preview_widget: PreviewCard | None = None
        self._preview_ctx: dict | None = None
        self._pending_original: QPixmap | None = None
        self._pending_display: QPixmap | None = None
        self._pending_source: QPixmap | None = None
        self._result_note_id: int | None = None
        self._result_snapshot: dict | None = None

    def start(self):
        if self._busy:
            Toast.show_message(self._window, tr("正在识别中，请稍候…", "Recognizing, please wait…"))
            return
        if self._overlay is not None or self._preview_widget is not None:
            return
        self._preview_enabled = bool(
            self._db.get_settings().get("preview_before_save", False))
        overlay = CaptureOverlay()
        overlay.selected.connect(self._on_region)
        overlay.long_capture_requested.connect(self._on_long_capture)
        overlay.cancelled.connect(self._on_cancelled)
        self._overlay = overlay
        overlay.show()
        overlay.raise_()
        overlay.activateWindow()
        overlay.setFocus()

    def _on_cancelled(self):
        self._overlay = None

    def _on_region(self, original: QPixmap, display: QPixmap):
        self._overlay = None
        if self._preview_enabled:
            # 预览模式：先不落盘，用户确认存入/送工坊时再保存。
            self._pending_original = original
            self._pending_display = display
            self._pending_source = (original
                                    if original.cacheKey() != display.cacheKey()
                                    else None)
            self._start_ocr(original.toImage().copy(), None, None)
            return
        # 默认路径：保存的是展示图（可能含标注）；识字始终用未标注原图。
        image_path = self._images.save_pixmap(display, "cap")
        source_path = None
        if original.cacheKey() != display.cacheKey():
            source_path = self._images.save_pixmap(original, "src")
        self._start_ocr(original.toImage().copy(), image_path, None,
                        source_image=source_path)

    # ---------- 长截图 ----------
    def _on_long_capture(self, rect, first: QPixmap):
        self._overlay = None
        Toast.show_message(self._window, tr("长截图 · 正在滚动抓取…",
                                            "Long shot · scrolling…"), 60000)
        worker = ScrollCapture(self)
        worker.progress.connect(self._on_long_progress)
        worker.finished.connect(self._on_long_finished)
        worker.failed.connect(self._on_long_failed)
        self._scroll = worker
        worker.start(rect, first)

    def _on_long_progress(self, n: int):
        Toast.show_message(
            self._window,
            tr(f"长截图 · 已抓取 {n} 段…", f"Long shot · captured {n} parts…"),
            60000)

    def _on_long_finished(self, stitched: QPixmap, segments: list):
        self._scroll = None
        self._clear_busy_toast()
        if self._preview_enabled:
            self._pending_original = stitched
            self._pending_display = stitched
            self._pending_source = None
            self._start_ocr(stitched.toImage().copy(), None, None)
            return
        path = self._images.save_pixmap(stitched, "cap")
        self._start_ocr(stitched.toImage().copy(), path, None)

    def _on_long_failed(self, msg: str, segments: list):
        self._scroll = None
        self._clear_busy_toast()
        if not segments:
            Toast.show_message(self._window, msg, 4200)
            return
        # 拼接失败：保留分段原图，按多图分别识别后合并为一篇。
        paths = [self._images.save_pixmap(pm, "cap") for pm in segments]
        self._start_segment_ocr(
            [pm.toImage().copy() for pm in segments], paths, msg)

    def _start_segment_ocr(self, images: list[QImage],
                           paths: list[str | None], message: str):
        if self._busy:
            return
        self._busy = True
        self._job = (None, None, None)
        self._seg_images = images
        self._seg_paths = paths
        self._seg_results = []
        self._seg_errors = []
        self._seg_index = 0
        self._seg_message = message
        self._segment_step()

    def _segment_step(self):
        if self._seg_index >= len(self._seg_images):
            self._finish_segments()
            return
        Toast.show_message(
            self._window,
            tr(f"分段识别 · {self._seg_index + 1}/{len(self._seg_images)}…",
               f"Recognizing part {self._seg_index + 1}/{len(self._seg_images)}…"),
            60000)
        from . import ocr
        lang = ocr.lang_code(self._db.get_settings().get("language", ""))
        worker = OcrWorker(self._seg_images[self._seg_index], lang, parent=self)
        worker.done.connect(self._on_segment_done)
        worker.failed.connect(self._on_segment_failed)
        worker.finished.connect(worker.deleteLater)
        self._worker = worker
        worker.start()

    def _on_segment_done(self, data: dict):
        self._seg_results.append(data)
        self._seg_index += 1
        self._segment_step()

    def _on_segment_failed(self, msg: str):
        self._seg_errors.append(msg)
        self._seg_index += 1
        self._segment_step()

    def _finish_segments(self):
        self._busy = False
        self._clear_busy_toast()
        if not self._seg_results:
            if self._preview_enabled:
                def retry_segments():
                    self._start_segment_ocr(list(self._seg_images),
                                            list(self._seg_paths),
                                            self._seg_message)

                def cancel_segments():
                    for p in self._seg_paths:
                        if p:
                            self._images.delete(p)

                ActionToast.show_actions(
                    self._window,
                    tr("分段识别失败，未保存任何内容",
                       "Part recognition failed — nothing saved"),
                    [("重新识别", retry_segments), ("取消", cancel_segments)],
                    duration=0, persistent=True, closable=False)
                return
            meta = {"ocr": {"level": "low", "failed": True,
                            "error": self._seg_errors[0] if self._seg_errors else "",
                            "low_marks": [], "filtered": [], "blocks": []}}
            note_id = self._db.add_note(
                title="", body="", category=SPARK_CATEGORY, tags=[],
                image_path=self._seg_paths[0] if self._seg_paths else None,
                meta=meta,
            )
            self._refresh()
            ActionToast.show_actions(
                self._window,
                tr("没识别到文字，原图已保留", "No text found — image kept"),
                [("重新识别", lambda: self.retry(note_id)),
                 ("送工坊", lambda: self.send_to_workshop(note_id))],
                duration=4200)
            return
        first = self._seg_results[0]
        title = first.get("title", "")
        body = "\n\n".join((r.get("body") or "").strip()
                           for r in self._seg_results if (r.get("body") or "").strip())
        level = "high"
        rank = {"high": 2, "medium": 1, "low": 0}
        filtered: list = []
        marks: list = []
        blocks: list = []
        for r in self._seg_results:
            ocr_meta = (r.get("meta") or {}).get("ocr", {})
            filtered.extend(ocr_meta.get("filtered", []))
            marks.extend(ocr_meta.get("low_marks", []))
            blocks.extend(ocr_meta.get("blocks", []))
            lv = r.get("level", "medium")
            if rank.get(lv, 1) < rank.get(level, 2):
                level = lv
        meta = {"ocr": {"level": level, "filtered": filtered,
                        "low_marks": marks, "blocks": blocks}}
        extras = [p for p in self._seg_paths[1:] if p]
        if extras:
            meta["extra_images"] = extras
        if self._preview_enabled:
            self._show_preview(
                {"title": title, "body": body, "meta": meta, "level": level},
                image_path=self._seg_paths[0] if self._seg_paths else None,
                display=None, source=None,
                cleanup=[p for p in self._seg_paths if p],
            )
            return
        note_id = self._db.add_note(
            title=title, body=body, category=SPARK_CATEGORY, tags=[],
            image_path=self._seg_paths[0] if self._seg_paths else None,
            meta=meta,
        )
        self._refresh()
        text = tr(
            f"长截图拼接失败，已按 {len(self._seg_results)} 段分别识别并存入",
            f"Stitch failed — saved {len(self._seg_results)} recognized parts")
        self._show_result(note_id, self._seg_paths[0] if self._seg_paths else None,
                          level, title=title, body=body, text_override=text)

    # ---------- 普通识别 ----------
    def _start_ocr(self, image: QImage, image_path: str | None,
                   existing_note: int | None, source_image: str | None = None):
        if self._busy:
            return
        self._busy = True
        self._job = (existing_note, image_path, source_image)
        Toast.show_message(self._window, tr("识别中…", "Recognizing…"), 30000)
        from . import ocr
        lang = ocr.lang_code(self._db.get_settings().get("language", ""))
        worker = OcrWorker(image, lang, parent=self)
        worker.done.connect(self._on_ocr_done)
        worker.failed.connect(self._on_ocr_failed)
        worker.finished.connect(worker.deleteLater)
        self._worker = worker
        worker.start()

    def _clear_busy_toast(self):
        t = getattr(self._window, "_toast", None)
        if t is not None:
            try:
                t.hide()
                t.deleteLater()
            except RuntimeError:
                pass
            self._window._toast = None

    def _on_ocr_done(self, data: dict):
        self._busy = False
        self._clear_busy_toast()
        note_id, image_path, source_image = self._job
        title = data.get("title", "")
        body = data.get("body", "")
        meta = data.get("meta", {})
        level = data.get("level", "high")
        if note_id is None and self._preview_enabled:
            display = self._pending_display
            source = self._pending_source
            self._pending_original = None
            self._pending_display = None
            self._pending_source = None
            if display is not None:
                self._show_preview(data, image_path=None, display=display,
                                   source=source, cleanup=[])
                return
            # 没有可落盘的展示图时退回默认路径，避免丢结果。
            image_path = None
        if source_image:
            meta.setdefault("ocr", {})["source_image"] = source_image
        if note_id is None:
            note_id = self._db.add_note(
                title=title, body=body, category=SPARK_CATEGORY, tags=[],
                image_path=image_path, meta=meta,
            )
        else:
            # 重新识别：保留未标注原图、分段图等附加信息。
            old_meta = (self._db.get_note(note_id) or {}).get("meta") or {}
            old_ocr = old_meta.get("ocr") or {}
            merged = dict(old_meta)
            merged.update(meta)
            merged["ocr"] = dict(meta.get("ocr") or {})
            if old_ocr.get("source_image"):
                merged["ocr"]["source_image"] = old_ocr["source_image"]
            if old_meta.get("extra_images"):
                merged["extra_images"] = old_meta["extra_images"]
            self._db.update_note(note_id, title=title, body=body, meta=merged)
        self._refresh()
        self._show_result(note_id, image_path, level, title=title, body=body)

    def _on_ocr_failed(self, msg: str):
        self._busy = False
        self._clear_busy_toast()
        note_id, image_path, _ = self._job
        if note_id is None and self._preview_enabled:
            self._preview_failed(msg)
            return
        if note_id is not None:
            # 重新识别失败：保留旧内容，不做任何覆盖。
            Toast.show_message(self._window, tr(
                f"重新识别失败，原文已保留：{msg}",
                f"Recognition failed, original kept: {msg}"), 3600)
            return
        meta = {"ocr": {"level": "low", "failed": True, "error": msg,
                        "low_marks": [], "filtered": [], "blocks": []}}
        note_id = self._db.add_note(
            title="", body="", category=SPARK_CATEGORY, tags=[],
            image_path=image_path, meta=meta,
        )
        self._refresh()
        actions = [("重新识别", lambda: self.retry(note_id)),
                   ("贴图", lambda: self.pin_note(note_id)),
                   ("送工坊", lambda: self.send_to_workshop(note_id))]
        ActionToast.show_actions(
            self._window,
            tr("没识别到文字，原图已保留", "No text found — image kept"),
            actions, duration=0, persistent=True, closable=True,
        )

    def _refresh(self):
        if hasattr(self._window, "refresh_library"):
            self._window.refresh_library()
        if hasattr(self._window, "refresh_queue"):
            self._window.refresh_queue()

    @staticmethod
    def _toast_title(title: str, body: str) -> str:
        t = (title or "").strip()
        if not t:
            t = re.sub(r"\s+", " ", (body or "").strip())
            t = t[:15] + ("…" if len(t) > 15 else "")
        if len(t) > 60:
            t = t[:60] + "…"
        return t

    def _show_result(self, note_id: int, image_path: str | None, level: str,
                     title: str = "", body: str = "",
                     text_override: str | None = None):
        if text_override:
            text = text_override
            duration = 4200
            persistent = False
        elif level == "low":
            text = tr("已存入笔记库 · 这次识别可能不全",
                      "Saved · recognition may be incomplete")
            duration = 0
            persistent = True
        elif level == "medium":
            text = tr("已存入笔记库 · 建议快速扫一眼",
                      "Saved · worth a quick look")
            duration = 3000
            persistent = False
        else:
            text = tr("已存入笔记库 · 灵光一现", "Saved to library · Spark")
            duration = 3000
            persistent = False
        actions = [
            ("撤销", lambda: self.undo(note_id)),
            ("贴图", lambda: self.pin_note(note_id)),
            ("送工坊", lambda: self.send_to_workshop(note_id)),
        ]
        if level == "low" and not text_override:
            actions.append(("重新识别", lambda: self.retry(note_id)))
        note = self._db.get_note(note_id)
        self._result_note_id = note_id
        self._result_snapshot = self._note_signature(note) if note else None
        ActionToast.show_actions(
            self._window, text, actions,
            duration=duration, title=self._toast_title(title, body),
            closable=persistent, persistent=persistent)

    def dismiss_result(self):
        """关闭当前完成提示（不删除笔记），用于进入详情页时。"""
        t = getattr(self._window, "_toast", None)
        if t is not None and hasattr(t, "dismiss"):
            try:
                t.dismiss()
            except RuntimeError:
                pass

    # ---------- 存入前预览 ----------
    def _show_preview(self, data: dict, image_path: str | None,
                      display: QPixmap | None, source: QPixmap | None,
                      cleanup: list[str]):
        title = data.get("title", "")
        body = data.get("body", "")
        meta = data.get("meta") or {}
        level = data.get("level", "high")
        filtered = (meta.get("ocr") or {}).get("filtered", [])
        card = PreviewCard(title, body, level, filtered, parent=self._window)
        card.saved.connect(self._preview_save)
        card.workshop.connect(self._preview_workshop)
        card.cancelled.connect(self._preview_cancel)
        self._preview_widget = card
        self._preview_ctx = {
            "title": title, "meta": meta, "level": level,
            "image_path": image_path, "display": display,
            "source": source, "cleanup": list(cleanup),
        }
        card.show_over(self._window)

    def _preview_meta(self, payload: dict) -> dict:
        ctx = self._preview_ctx or {}
        meta = dict(ctx.get("meta") or {})
        ocr = dict(meta.get("ocr") or {})
        ocr["filtered"] = list(payload.get("filtered") or [])
        meta["ocr"] = ocr
        return meta

    def _materialize(self, meta: dict) -> tuple[str | None, list[str]]:
        """确认后才把预览图落盘；返回图片路径与本次新建的文件。"""
        ctx = self._preview_ctx or {}
        path = ctx.get("image_path")
        created: list[str] = []
        if ctx.get("display") is not None:
            path = self._images.save_pixmap(ctx["display"], "cap")
            created.append(path)
            if ctx.get("source") is not None:
                src = self._images.save_pixmap(ctx["source"], "src")
                created.append(src)
                meta.setdefault("ocr", {})["source_image"] = src
        return path, created

    def _drop_paths(self, paths: list[str]):
        for p in paths:
            if p:
                self._images.delete(p)

    def _preview_save(self, payload: dict):
        if self._preview_ctx is None or self._preview_widget is None:
            return
        ctx = self._preview_ctx
        meta = self._preview_meta(payload)
        created: list[str] = []
        try:
            path, created = self._materialize(meta)
            note_id = self._db.add_note(
                title=ctx.get("title", ""), body=payload.get("body", ""),
                category=SPARK_CATEGORY, tags=[], image_path=path, meta=meta,
            )
        except Exception as e:  # noqa: BLE001
            self._drop_paths(created)
            self._preview_widget.set_busy(False)
            Toast.show_message(self._window, tr(
                f"保存失败：{e}", f"Save failed: {e}"), 4200)
            return
        level = ctx.get("level", "high")
        title = ctx.get("title", "")
        self._close_preview()
        self._refresh()
        self._show_result(note_id, path, level, title=title,
                          body=payload.get("body", ""))

    def _preview_workshop(self, payload: dict):
        if self._preview_ctx is None or self._preview_widget is None:
            return
        meta = self._preview_meta(payload)
        created: list[str] = []
        try:
            path, created = self._materialize(meta)
            qid = self._db.add_queue_item(
                payload.get("body", ""), path, meta=meta)
        except Exception as e:  # noqa: BLE001
            self._drop_paths(created)
            self._preview_widget.set_busy(False)
            Toast.show_message(self._window, tr(
                f"送入工坊失败：{e}", f"Couldn't send to workshop: {e}"), 4200)
            return
        self._close_preview()
        if hasattr(self._window, "refresh_queue"):
            self._window.refresh_queue()
        if hasattr(self._window, "open_workshop_edit_by_id"):
            self._window.open_workshop_edit_by_id(qid)
        elif hasattr(self._window, "go_top"):
            self._window.go_top(1, animate=True)
        Toast.show_message(self._window, tr("已送入笔记工坊", "Sent to the workshop"))

    def _preview_cancel(self):
        ctx = self._preview_ctx
        if ctx:
            self._drop_paths(ctx.get("cleanup") or [])
        self._pending_original = None
        self._pending_display = None
        self._pending_source = None
        self._close_preview()

    def _close_preview(self):
        card = self._preview_widget
        self._preview_widget = None
        self._preview_ctx = None
        if card is not None:
            try:
                card.close_card()
            except RuntimeError:
                pass

    def _preview_failed(self, msg: str):
        def retry_preview():
            if self._pending_original is None:
                return
            self._start_ocr(self._pending_original.toImage().copy(), None, None)

        ActionToast.show_actions(
            self._window,
            tr(f"识别失败，未保存任何内容：{msg}",
               f"Recognition failed, nothing saved: {msg}"),
            [("重新识别", retry_preview), ("取消", lambda: None)],
            duration=0, persistent=True, closable=False)

    # ---------- 后悔药 ----------
    def _note_images(self, note: dict) -> list[str]:
        paths = [note.get("image_path")]
        meta = note.get("meta") or {}
        paths.extend(meta.get("extra_images") or [])
        source = (meta.get("ocr") or {}).get("source_image")
        if source:
            paths.append(source)
        return [p for p in paths if p]

    @staticmethod
    def _note_signature(note: dict) -> dict:
        return {k: note.get(k) for k in
                ("title", "body", "tags", "meta", "image_path", "review_state")}

    def undo(self, note_id: int):
        note = self._db.get_note(note_id)
        if (note and note_id == self._result_note_id
                and self._result_snapshot is not None
                and self._note_signature(note) != self._result_snapshot):
            Toast.show_message(self._window, tr(
                "这条笔记已经修改过，撤销已取消",
                "This note was changed — undo cancelled"), 3600)
            return
        paths = self._note_images(note) if note else []
        self._db.delete_note(note_id)
        for path in paths:
            self._images.delete(path)
        if note_id == self._result_note_id:
            self._result_note_id = None
            self._result_snapshot = None
        self._refresh()
        Toast.show_message(self._window, tr("已撤销，这条笔记已删除", "Undone — note deleted"))

    def send_to_workshop(self, note_id: int):
        # 路线 D：同一笔记 ID 进入工坊编辑，不移动、不复制、不新增待加工条目。
        if hasattr(self._window, "open_workshop_note"):
            self._window.open_workshop_note(note_id)
        else:
            Toast.show_message(self._window, tr("工坊暂时不可用", "Workshop unavailable"))

    def pin_note(self, note_id: int):
        note = self._db.get_note(note_id)
        if not note or not note.get("image_path"):
            Toast.show_message(self._window, tr("原图已不在了，无法贴到屏幕",
                                                "Image is gone — cannot pin"))
            return
        win = PinManager.instance().pin_file(
            note["image_path"], note.get("body", ""))
        if win is None:
            Toast.show_message(self._window, tr("原图读取失败，无法贴到屏幕",
                                                "Cannot read the image"))
            return
        Toast.show_message(self._window, tr("已贴到屏幕 · 可在顶栏一键关闭",
                                            "Pinned · close all from the top bar"))

    def retry(self, note_id: int):
        note = self._db.get_note(note_id)
        if not note:
            return
        meta = note.get("meta") or {}
        # 有未标注原图时优先用它重新识字。
        path = (meta.get("ocr") or {}).get("source_image") or note.get("image_path")
        if not path:
            Toast.show_message(self._window, tr("原图已不在了，无法重新识别",
                                                "Image is gone — cannot retry"))
            return
        image = QImage(path)
        if image.isNull():
            Toast.show_message(self._window, tr("原图读取失败", "Cannot read image"))
            return
        QApplication.processEvents()
        self._start_ocr(image, note.get("image_path"), note_id)
