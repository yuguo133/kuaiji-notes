"""主窗口：顶栏 + 内容栈 + 底部导航，统一调度层与子层导航。"""
from __future__ import annotations

import sys

from PySide6.QtCore import (
    Qt, Signal, QPropertyAnimation, QEasingCurve, QTimer, QSignalBlocker,
)
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QStackedWidget, QGraphicsOpacityEffect,
)

from .config import (
    WIN_W, WIN_H, WIN_MIN_W, WIN_MIN_H,
    ANIM_PAGE, ANIM_PANEL, SLIDE_PX, system_animations_enabled,
    COLOR_SLOT, COLOR_TEXT, COLOR_BORDER,
)
from .theme import build_stylesheet
from .widgets import motion
from .widgets.top_bar import TopBar
from .widgets.nav_bar import BottomNavBar
from .widgets.toast import Toast
from .widgets.common import ConfirmDialog
from .pages import (
    NotesEntryPage, NoteEditPage, WorkshopQueuePage, WorkshopEditPage,
    LibraryListPage, LibraryDetailPage, FlashcardReviewPage, SettingsPage, ReviewPage,
)
from .pin_window import PinManager
from .quick_edit import QuickEditWindow
from .defaults import DEFAULT_SETTINGS
from . import review
from .i18n import tr, set_language
from .storage import ImageStore


def layer_names() -> list[str]:
    return [tr("记笔记", "Notes"), tr("笔记工坊", "Workshop"), tr("笔记库", "Library")]


def _apply_dark_title_bar(win) -> None:
    """把系统标题栏也换成深色，否则深色界面顶着一根白色标题栏。

    Windows 11（及 Win10 20H1+）走 DWM 属性：先开深色模式，再分别指定
    标题栏底色 / 文字色 / 边框色，让窗口外框和顶栏（COLOR_SLOT）连成一片。
    老系统上这些调用会失败，失败就静默放弃，不影响功能。
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        hwnd = ctypes.c_void_p(int(win.winId()))
        dwm = ctypes.windll.dwmapi

        def set_attr(attr: int, value: int) -> bool:
            v = ctypes.c_int(value)
            return dwm.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(v), ctypes.sizeof(v)) == 0

        # 20 = DWMWA_USE_IMMERSIVE_DARK_MODE，21 之前的系统用 19
        if not (set_attr(20, 1) or set_attr(19, 1)):
            return

        def colorref(hex_color: str) -> int:
            r = int(hex_color[1:3], 16)
            g = int(hex_color[3:5], 16)
            b = int(hex_color[5:7], 16)
            return (b << 16) | (g << 8) | r

        set_attr(35, colorref(COLOR_SLOT))   # DWMWA_CAPTION_COLOR
        set_attr(36, colorref(COLOR_TEXT))   # DWMWA_TEXT_COLOR
        set_attr(34, colorref(COLOR_BORDER))  # DWMWA_BORDER_COLOR
    except Exception:
        pass


class MainWindow(QMainWindow):
    settings_changed = Signal(dict)

    def __init__(self, db, settings: dict | None = None):
        super().__init__()
        self._db = db
        self._settings = db.get_settings() if settings is None else dict(settings)
        self._images = ImageStore(db.base_dir)
        self._sub: list[tuple[str, QWidget]] = []
        self._settings_open = False
        self.setWindowTitle("快记")
        self.resize(WIN_W, WIN_H)
        self.setMinimumSize(WIN_MIN_W, WIN_MIN_H)
        self._build_ui()
        self._apply_theme()
        self.go_top(0, animate=False)

    def showEvent(self, e):
        super().showEvent(e)
        if not getattr(self, "_titlebar_dark", False):
            self._titlebar_dark = True
            _apply_dark_title_bar(self)

    def keyPressEvent(self, e):
        """Esc 逐级返回：详情 / 设置 / 编辑等二级页回到上一层。

        用 keyPressEvent 而不是 QShortcut，这样设置页录制快捷键时
        自己先吃掉 Esc（取消录制），不会顺手把设置页也退掉。
        文本编辑框、输入框、下拉框默认都会把未处理的 Esc 冒泡到这里。
        """
        if e.key() == Qt.Key_Escape and self._sub:
            e.accept()
            self.on_back()
            return
        super().keyPressEvent(e)

    def _build_ui(self):
        central = QWidget()
        central.setObjectName("Central")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._top = TopBar()
        self._top.settings_clicked.connect(self.open_settings)
        self._top.back_clicked.connect(self.on_back)
        self._top.close_pins_clicked.connect(self._close_all_pins)
        root.addWidget(self._top)

        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)

        self._nav = BottomNavBar()
        self._nav.layer_changed.connect(self.go_top)
        root.addWidget(self._nav)

        self._notes = NotesEntryPage(self._db)
        self._notes.new_draft.connect(lambda: self.open_note_edit(None))
        self._notes.open_draft.connect(self.open_note_edit_by_id)
        self._notes.pin_draft.connect(self._toggle_draft_pin)
        self._notes.delete_draft.connect(self._confirm_delete_draft)

        self._workshop = WorkshopQueuePage(self._db)
        self._workshop.open_item.connect(self.open_workshop_edit_by_id)
        self._workshop.merge_items.connect(self.open_workshop_merge)
        self._workshop.make_flashcard.connect(self._on_queue_flashcard)

        self._library = LibraryListPage(self._db, self._settings)
        self._library.open_note.connect(self.open_library_detail_by_id)
        self._library.edit_note.connect(self.open_quick_edit)
        self._library.open_flashcards.connect(self.open_flashcards)
        self._library.start_review.connect(self.open_review)

        self._stack.addWidget(self._notes)
        self._stack.addWidget(self._workshop)
        self._stack.addWidget(self._library)

        pins = PinManager.instance()
        pins.changed.connect(self._sync_pins)
        self._sync_pins()

    def retranslate_ui(self):
        """界面语言切换后重建内容（保留当前所在层）。"""
        idx = self._nav._active
        reopen_settings = self._settings_open
        self._settings_open = False
        self._sub = []
        old = self.centralWidget()
        self.setCentralWidget(None)
        if old is not None:
            old.deleteLater()
        self._build_ui()
        self._apply_theme()
        self.go_top(idx, animate=False)
        if reopen_settings:
            self.open_settings()

    # ---------- 主题 / 设置 ----------
    def _apply_theme(self):
        ss = build_stylesheet(self._settings.get("font_family"),
                              self._settings.get("font_size", "medium"))
        self.setStyleSheet(ss)

    def reload_settings(self):
        self._settings = self._db.get_settings()
        self._apply_theme()
        self._library.set_show_thumb(self._settings.get("show_thumbnails", True))

    # ---------- 顶层导航 ----------
    def go_top(self, idx: int, animate: bool = True):
        while self._sub:
            _, w = self._sub.pop()
            self._stack.removeWidget(w)
            w.deleteLater()
        self._stack.setCurrentIndex(idx)
        # 堵住回路：set_active 会发 layer_changed，而 layer_changed 又连回 go_top，
        # 于是每切一次页 go_top 都被执行两遍（列表重复重建、动画被自己打断）。
        with QSignalBlocker(self._nav):
            self._nav.set_active(idx, animate=animate)
        self._top.set_layer_name(layer_names()[idx])
        self._top.show_back(False)
        self._nav.setVisible(True)
        self._settings_open = False
        if idx == 0:
            self._notes.reload()
            self._notes.refresh_quote()
        if idx == 1:
            self._workshop.reload()
        if idx == 2:
            self._library.reload()
        if animate:
            self._fade_current()

    def _fade_current(self, duration: int = ANIM_PAGE, dx: int = 0, dy: int | None = None):
        """切换页面时的入场：淡入 + 上浮（子层从右侧滑入），外加一层扫光。

        分两步：先把页面压到全透明占住"入场前"的样子（防止首帧闪一下），
        等这一帧真的画出来（16ms 后）再开始播动画 —— 否则动画全耗在白屏上，
        用户只会看到内容"啪"地出现。
        """
        if not system_animations_enabled():
            return
        w = self._stack.currentWidget()
        motion.fade_slide(w, dx=dx, dy=SLIDE_PX if dy is None else dy,
                          duration=duration)
        if dx == 0:
            motion.sweep(self._stack)

    # ---------- 子层导航 ----------
    def _push(self, title: str, widget: QWidget):
        self._stack.addWidget(widget)
        self._stack.setCurrentWidget(widget)
        self._sub.append((title, widget))
        self._top.set_layer_name(title)
        self._top.show_back(True)
        self._nav.setVisible(False)
        self._fade_current(ANIM_PANEL, dx=14)

    def on_back(self):
        if not self._sub:
            return
        cur = self._stack.currentWidget()
        flush = getattr(cur, "flush", None)
        if callable(flush):
            flush()
        _, w = self._sub.pop()
        self._stack.removeWidget(w)
        w.deleteLater()
        if self._sub:
            t, prev = self._sub[-1]
            self._stack.setCurrentWidget(prev)
            self._top.set_layer_name(t)
            self._top.show_back(True)
        else:
            idx = self._nav._active
            self._stack.setCurrentIndex(idx)
            self._top.set_layer_name(layer_names()[idx])
            self._top.show_back(False)
            self._nav.setVisible(True)
            self._settings_open = False
            self._reload_top(idx)
        self._fade_current(ANIM_PAGE, dx=-10)

    def _reload_top(self, idx: int):
        if idx == 0:
            self._notes.reload()
        elif idx == 1:
            self._workshop.reload()
        elif idx == 2:
            self._library.reload()

    # ---------- 刷新（供截图流程调用） ----------
    def refresh_library(self):
        self._library.reload()

    def refresh_queue(self):
        self._workshop.reload()

    # ---------- 记笔记 ----------
    def open_note_edit_by_id(self, draft_id: int):
        draft = self._db.get_draft(draft_id)
        if not draft:
            Toast.show_message(self, tr("该草稿已不存在", "This draft no longer exists"))
            self._notes.reload()
            return
        self.open_note_edit(draft)

    def open_note_edit(self, draft):
        page = NoteEditPage(self._db, draft)
        page.autosave.connect(lambda p: self._autosave_draft(page, p))
        page.commit.connect(lambda p: self._commit_note(page, p))
        self._push(tr("编辑笔记", "Edit note"), page)

    def _autosave_draft(self, page, payload: dict):
        # meta 里放小工具的来源（图表代码 / 表格数据 / 公式），草稿重开还能接着改
        meta = payload.get("meta") or {}
        if payload.get("id") is None:
            new_id = self._db.add_draft(
                title=payload.get("title", ""), body=payload.get("body", ""),
                tags=payload.get("tags", []), image_path=payload.get("image_path"),
                meta=meta)
            page.set_draft_id(new_id)
        else:
            self._db.update_draft(
                payload["id"], title=payload.get("title", ""),
                body=payload.get("body", ""), tags=payload.get("tags", []),
                image_path=payload.get("image_path"), meta=meta)

    def _commit_note(self, page, payload: dict):
        if not (payload.get("title") or payload.get("body", "").strip()
                or payload.get("image_path")):
            page.unmark_committed()
            Toast.show_message(self, tr("内容还是空的，先写点什么吧", "Nothing yet — write something first"))
            return
        for t in payload.get("tags", []):
            self._db.add_tag(t)
        self._db.add_note(
            title=payload.get("title", ""), body=payload.get("body", ""),
            category="", tags=payload.get("tags", []),
            image_path=payload.get("image_path"), meta=payload.get("meta") or {})
        if payload.get("id") is not None:
            self._db.delete_draft(payload["id"])
        self._notes.reload()
        self.refresh_library()
        self.on_back()
        Toast.show_message(self, tr("已保存到笔记库", "Saved to library"))

    def _toggle_draft_pin(self, draft_id: int):
        d = self._db.get_draft(draft_id)
        if not d:
            return
        self._db.update_draft(draft_id, pinned=0 if d.get("pinned") else 1)
        self._notes.reload()

    def _confirm_delete_draft(self, draft_id: int):
        dlg = ConfirmDialog(
            tr("删除这条草稿？", "Delete this draft?"),
            tr("删除后无法恢复。", "This cannot be undone."),
            confirm_text=tr("删除", "Delete"), danger=True, parent=self)
        if dlg.exec() == ConfirmDialog.Accepted:
            path = self._db.delete_draft(draft_id)
            self._images.delete(path)
            self._notes.reload()
            Toast.show_message(self, tr("草稿已删除", "Draft deleted"))

    # ---------- 工坊 ----------
    def open_workshop_edit_by_id(self, item_id: int):
        item = self._db.get_queue_item(item_id)
        if not item:
            Toast.show_message(self, tr("该条目已不存在", "This item no longer exists"))
            self._workshop.reload()
            return
        merged = {
            "id": item["id"],
            "queue_ids": [item["id"]],
            "text": item.get("text", ""),
            "image_path": item.get("image_path"),
            "meta": item.get("meta", {}),
        }
        self._open_workshop_edit(merged)

    def open_workshop_merge(self, ids: list[int]):
        items = [self._db.get_queue_item(i) for i in ids]
        items = [x for x in items if x]
        if len(items) < 2:
            return
        merged = {
            "id": "merge",
            "queue_ids": [x["id"] for x in items],
            "text": "\n\n".join((x.get("text") or "").strip() for x in items),
            "image_path": next((x["image_path"] for x in items if x.get("image_path")), None),
            "meta": self._merge_meta(items),
        }
        self._open_workshop_edit(merged)

    @staticmethod
    def _merge_meta(items: list[dict]) -> dict:
        filtered = []
        marks = []
        blocks = []
        for item in items:
            ocr_meta = (item.get("meta") or {}).get("ocr", {})
            filtered.extend(ocr_meta.get("filtered", []))
            marks.extend(ocr_meta.get("low_marks", []))
            blocks.extend(ocr_meta.get("blocks", []))
        if not (filtered or marks or blocks):
            return {}
        return {"ocr": {"filtered": filtered, "low_marks": marks, "blocks": blocks,
                        "level": "medium"}}

    def _open_workshop_edit(self, item):
        page = WorkshopEditPage(item, all_tags=self._db.list_tags(), db=self._db)
        page.cancel_requested.connect(self._on_workshop_cancel)
        page.saved_to_library.connect(self._on_workshop_saved)
        title = tr("编辑笔记", "Edit note") if item.get("note_id") else tr("改字", "Edit text")
        self._push(title, page)

    def open_workshop_note(self, note_id: int):
        """送工坊（路线 D）：以同一笔记 ID 进入工坊编辑，不移动、不复制。"""
        note = self._db.get_note(note_id)
        if not note:
            Toast.show_message(self, tr("该笔记已不存在", "This note no longer exists"))
            return
        item = {
            "note_id": note["id"],
            "queue_ids": [],
            "text": note.get("body", ""),
            "image_path": note.get("image_path"),
            "meta": note.get("meta", {}),
            "title": note.get("title", ""),
            "tags": note.get("tags", []),
            "translation_text": note.get("translation_text", ""),
            "translation_lang": note.get("translation_lang", ""),
            "translation_source_hash": note.get("translation_source_hash", ""),
            "translation_status": note.get("translation_status", "none"),
        }
        self._open_workshop_edit(item)

    def _on_workshop_cancel(self, keep: bool):
        page = self._stack.currentWidget()
        ids = list(getattr(page, "_item", {}).get("queue_ids", []))
        if keep and ids:
            text = page._text.toPlainText()
            self._db.update_queue_item(ids[0], text=text)
            for extra in ids[1:]:
                self._db.delete_queue_item(extra)
            self.refresh_queue()
            self.on_back()
            Toast.show_message(self, tr("改动已保留", "Changes kept"))
        else:
            self.on_back()

    def _on_workshop_saved(self, note: dict):
        for t in note.get("tags", []):
            self._db.add_tag(t)
        target = note.get("note_id")
        if target:
            old = self._db.get_note(target) or {}
            old_path = old.get("image_path")
            new_path = note.get("image_path")
            self._db.update_note(
                target,
                title=note.get("title", ""),
                body=note.get("body", ""),
                tags=note.get("tags", []),
                image_path=new_path,
                meta=note.get("meta", {}),
            )
            if old_path and old_path != new_path:
                self._images.delete(old_path)
            self.refresh_library()
            while self._sub:
                self.on_back()
            self.go_top(2)
            Toast.show_message(self, tr("已更新原笔记", "Original note updated"))
            return
        self._db.add_note(
            title=note.get("title", ""),
            body=note.get("body", ""),
            category="",
            tags=note.get("tags", []),
            image_path=note.get("image_path"),
            meta=note.get("meta", {}),
        )
        for qid in note.get("queue_ids", []):
            self._db.delete_queue_item(qid)
        self.refresh_queue()
        self.refresh_library()
        while self._sub:
            self.on_back()
        self.go_top(2)
        Toast.show_message(self, tr("已存入笔记库", "Saved to library"))

    # ---------- 笔记库 ----------
    def open_quick_edit(self, note_id: int):
        """列表右键「快速编辑」：不开页面，一个小窗改标题和正文。"""
        note = self._db.get_note(note_id)
        if not note:
            Toast.show_message(self, tr("该笔记已不存在", "This note no longer exists"))
            self._library.reload()
            return
        if getattr(self, "_quick", None) is None:
            self._quick = QuickEditWindow(self._db, self)
            self._quick.saved.connect(self._on_quick_saved)
            self._quick.deleted.connect(self._on_quick_deleted)
        self._quick.edit(note, anchor=self)

    def _on_quick_deleted(self, note_id: int):
        """快速编辑里确认删除：连原图/附件一起清掉，列表就地刷新。"""
        note = self._db.get_note(note_id)
        paths = []
        if note:
            meta = note.get("meta") or {}
            paths.extend(meta.get("extra_images") or [])
            source = (meta.get("ocr") or {}).get("source_image")
            if source:
                paths.append(source)
        path = self._db.delete_note(note_id)
        for p in [path] + paths:
            self._images.delete(p)
        cur = self._stack.currentWidget()
        if isinstance(cur, LibraryDetailPage) and getattr(cur, "_note", {}).get("id") == note_id:
            self.on_back()
        self.refresh_library()
        Toast.show_message(self, tr("笔记已删除", "Note deleted"))

    def _on_quick_saved(self, note_id: int):
        self._library.reload()
        # 详情页正开着同一条：退回列表再进一次，免得看到旧正文
        cur = self._stack.currentWidget()
        if isinstance(cur, LibraryDetailPage) and getattr(cur, "_note", {}).get("id") == note_id:
            note = self._db.get_note(note_id)
            if note:
                self.on_back()
                self.open_library_detail(note)
                return
        Toast.show_message(self, tr("已保存", "Saved"))

    def open_library_detail_by_id(self, note_id: int):
        note = self._db.get_note(note_id)
        if not note:
            Toast.show_message(self, tr("该笔记已不存在", "This note no longer exists"))
            self._library.reload()
            return
        self.open_library_detail(note)

    def open_library_detail(self, note):
        # 进入详情页即关闭完成提示（低置信度常驻提示也在此收起）。
        t = getattr(self, "_toast", None)
        if t is not None and hasattr(t, "dismiss"):
            try:
                t.dismiss()
            except RuntimeError:
                pass
        page = LibraryDetailPage(note, db=self._db)
        page.saved.connect(self._on_note_saved)
        page.deleted.connect(self._on_note_deleted)
        page.exported.connect(self._on_export)
        page.image_removed.connect(self._on_note_image_removed)
        page.pin_requested.connect(self._pin_note)
        page.flashcard_requested.connect(self._on_flashcard_requested)
        page.loaded.connect(self._on_note_loaded)
        page.related_open.connect(self.open_library_detail_by_id)
        self._push(tr("笔记详情", "Note detail"), page)

    def _on_note_loaded(self, note_id: int):
        note = self._db.get_note(note_id)
        if not note or not note.get("needs_review"):
            return
        self._db.mark_reviewed(note_id)
        page = self._stack.currentWidget()
        if isinstance(page, LibraryDetailPage):
            page.clear_review_tag()
        self.refresh_library()

    def _on_note_saved(self, note: dict):
        old = self._db.get_note(note["id"]) or {}
        old_path = old.get("image_path")
        new_path = note.get("image_path")
        fields = dict(title=note.get("title", ""), body=note.get("body", ""),
                      meta=note.get("meta", {}), due_at=note.get("due", ""))
        # 详情页里重跑图表 / 表格会换掉原图：image_path 一起写回，旧图文件顺手清掉
        if new_path != old_path:
            fields["image_path"] = new_path
        self._db.update_note(note["id"], **fields)
        if old_path and new_path and old_path != new_path:
            self._images.delete(old_path)
        self.refresh_library()
        Toast.show_message(self, tr("已保存", "Saved"))

    def _on_note_deleted(self, note_id: int):
        note = self._db.get_note(note_id)
        paths = []
        if note:
            meta = note.get("meta") or {}
            paths.extend(meta.get("extra_images") or [])
            source = (meta.get("ocr") or {}).get("source_image")
            if source:
                paths.append(source)
        path = self._db.delete_note(note_id)
        for p in [path] + paths:
            self._images.delete(p)
        self.refresh_library()
        self.on_back()
        Toast.show_message(self, tr("笔记已删除", "Note deleted"))

    def _on_note_image_removed(self, note_id: int):
        note = self._db.get_note(note_id)
        meta = dict((note or {}).get("meta") or {})
        source = (meta.get("ocr") or {}).get("source_image") if note else None
        path = self._db.remove_note_image(note_id)
        for p in (path, source):
            self._images.delete(p)
        # 文件删了，meta 里那条 source_image 指向就也得摘掉：
        # 否则「重新识别」会去读一个已经不存在的文件，贴图也会指向空。
        changed = False
        if source:
            ocr = dict(meta.get("ocr") or {})
            ocr.pop("source_image", None)
            meta["ocr"] = ocr
            changed = True
        # 原图是小工具（图表/表格/公式）生成的：图和来源一起摘掉，免得详情页还挂着「编辑图表」
        if meta.pop("tool", None) is not None:
            changed = True
        if changed:
            self._db.update_note(note_id, meta=meta)
        self.refresh_library()
        Toast.show_message(self, tr("已去掉原图", "Image removed"))

    def _on_export(self, path: str):
        import os
        Toast.show_message(self, tr(f"已导出 · {os.path.basename(path)}",
                                    f"Exported · {os.path.basename(path)}"))

    # ---------- 贴图 / 闪卡（支线，不影响主链路） ----------
    def open_flashcards(self):
        page = FlashcardReviewPage(self._db)
        self._push(tr("闪卡复习", "Flashcard review"), page)

    # ---------- 复习（今天要翻的那几条） ----------
    def open_review(self):
        rt, lt = review.rules(self._db)
        try:
            batch = review.due(self._db.list_notes(), rt, lt)
        except Exception:  # noqa: BLE001
            batch = []
        page = ReviewPage(self._db, batch)
        page.open_note.connect(self.open_library_detail_by_id)
        page.finished.connect(self._on_review_finished)
        self._push(tr("今天要翻的", "Today's review"), page)

    def _on_review_finished(self):
        self.refresh_library()
        Toast.show_message(self, tr("翻完了，明天见", "Done for today"))

    # ---------- 搜索面板 ----------
    def open_search(self):
        """Ctrl+K：浮一块面板，输入即搜，回车直接开那一条。"""
        palette = getattr(self, "_palette", None)
        if palette is None:
            from .search_palette import SearchPalette
            palette = SearchPalette(self._db)
            palette.open_note.connect(self.open_library_detail_by_id)
            self._palette = palette
        if self.isMinimized():
            self.showNormal()
        palette.open_center(self)

    def _pin_note(self, payload: dict):
        win = PinManager.instance().pin_file(
            payload.get("image_path"), payload.get("text", ""))
        if win is None:
            Toast.show_message(self, tr("原图已不在，无法贴到屏幕",
                                        "Image is gone — cannot pin"))
            return
        Toast.show_message(self, tr("已贴到屏幕 · 可在顶栏一键关闭",
                                    "Pinned · close all from the top bar"))

    def _close_all_pins(self):
        PinManager.instance().close_all()
        Toast.show_message(self, tr("已关闭全部贴图", "All pinned images closed"))

    def _sync_pins(self):
        self._top.show_pins(PinManager.instance().count())

    @staticmethod
    def _split_flashcard(text: str) -> tuple[str, str]:
        text = (text or "").strip()
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not lines:
            return "", ""
        if len(lines) == 1:
            first = lines[0]
            front = first if len(first) <= 80 else first[:80] + "…"
            return front, first
        return lines[0], "\n".join(lines[1:]).strip() or text

    def _on_flashcard_requested(self, payload: dict):
        front = (payload.get("front") or "").strip()
        back = (payload.get("back") or "").strip()
        if not front:
            Toast.show_message(self, tr("没有可做成闪卡的内容",
                                        "Nothing to make a flashcard from"))
            return
        self._db.add_flashcard(front, back, note_id=payload.get("note_id"))
        Toast.show_message(self, tr("闪卡已生成 · 可在笔记库复习",
                                    "Flashcard created · review it in the library"))

    def _on_queue_flashcard(self, item_id: int):
        item = self._db.get_queue_item(item_id)
        if not item:
            Toast.show_message(self, tr("该条目已不存在", "This item no longer exists"))
            self._workshop.reload()
            return
        front, back = self._split_flashcard(item.get("text", ""))
        if not front:
            Toast.show_message(self, tr("这条还没有文字，无法生成闪卡",
                                        "No text here — cannot make a flashcard"))
            return
        self._db.add_flashcard(front, back)
        Toast.show_message(self, tr("闪卡已生成 · 可在笔记库复习",
                                    "Flashcard created · review it in the library"))

    # ---------- 设置 ----------
    def open_settings(self):
        self._settings_open = True
        page = SettingsPage(self._settings)
        page.settings_changed.connect(self._on_settings_changed)
        page.export_share_requested.connect(self.export_share_bundle)
        page.import_share_requested.connect(self.import_share_bundle)
        self._push(tr("设置", "Settings"), page)

    # ---------- 双端笔记共享（.kuaiji 包） ----------
    def export_share_bundle(self):
        from pathlib import Path
        from datetime import datetime
        from PySide6.QtWidgets import QFileDialog
        from .sync_bundle import export_bundle
        desktop = Path.home() / "Desktop"
        base = desktop if desktop.is_dir() else Path.home()
        default = str(base / f"快记-共享笔记-{datetime.now():%Y%m%d-%H%M}.kuaiji")
        path, _ = QFileDialog.getSaveFileName(
            self, tr("导出双端共享包", "Export shared notes"), default,
            tr("快记共享包 (*.kuaiji)", "KuaiJi share (*.kuaiji)"))
        if not path:
            return
        if not path.lower().endswith(".kuaiji"):
            path += ".kuaiji"
        try:
            r = export_bundle(self._db, path)
        except Exception as e:  # noqa: BLE001
            Toast.show_message(self, tr(f"导出失败：{e}", f"Export failed: {e}"))
            return
        Toast.show_message(self, tr(
            f"已导出 {r['notes']} 条笔记、{r['images']} 张图、{r['flashcards']} 张闪卡，发给手机导入",
            f"Exported {r['notes']} notes / {r['images']} images / {r['flashcards']} cards"))

    def import_share_bundle(self):
        from PySide6.QtWidgets import QFileDialog
        from .sync_bundle import import_bundle
        path, _ = QFileDialog.getOpenFileName(
            self, tr("选择对方导出的共享包", "Pick a shared notes file"), str(self._db.base_dir),
            tr("快记共享包 (*.kuaiji)", "KuaiJi share (*.kuaiji)"))
        if not path:
            return
        try:
            r = import_bundle(self._db, path)
        except Exception as e:  # noqa: BLE001
            Toast.show_message(self, tr(f"导入失败：{e}", f"Import failed: {e}"))
            return
        self._settings = self._db.get_settings()
        self._notes.reload()
        self._workshop.reload()
        self._library.reload()
        Toast.show_message(self, tr(
            f"导入完成：新增 {r['added']} 条 · 更新 {r['updated']} 条 · 跳过 {r['skipped']} 条 · 闪卡 +{r['cards_added']}",
            f"Import done: +{r['added']} new / {r['updated']} updated / {r['skipped']} skipped / +{r['cards_added']} cards"))

    def _on_settings_changed(self, s: dict):
        old_lang = self._settings.get("ui_language", "简体中文")
        self._settings.update(s)
        self._db.save_settings(s)
        self._apply_theme()
        self._library.set_show_thumb(s.get("show_thumbnails", True))
        if s.get("ui_language", "简体中文") != old_lang:
            set_language(s.get("ui_language", "简体中文"))
            QTimer.singleShot(0, self.retranslate_ui)
        self.settings_changed.emit(dict(self._settings))


