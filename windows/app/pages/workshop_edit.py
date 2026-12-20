"""工坊二层 · 改字：上图下文，带撤回；取消询问保留，完成滑出定型面板。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QPropertyAnimation, QEasingCurve, QRect
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit, QPushButton, QFrame,
)

from ..config import (
    COLOR_TEXT, COLOR_MUTED, COLOR_TEXT_BODY, COLOR_BORDER, COLOR_HAIRLINE,
    COLOR_BG, COLOR_SURFACE, SPACE_S, SPACE_M, PAGE_PAD, CARD_RADIUS, FONT_BODY,
    FONT_SMALL, ANIM_PANEL, system_animations_enabled,
)
from .. import icons
from ..i18n import tr
from ..widgets.common import IconButton, ConfirmDialog, apply_line_height
from ..widgets.translation import TranslationBlock
from ..widgets.thumb import RoundedImage
from .workshop_finalize import WorkshopFinalizeSheet


class _Scrim(QWidget):
    """定型面板背后的半透明遮罩：压暗底层并拦截误点。"""

    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Scrim")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#Scrim { background: rgba(31, 39, 51, 72); }")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


class WorkshopEditPage(QWidget):
    cancel_requested = Signal(bool)   # keep_changes
    saved_to_library = Signal(dict)

    def __init__(self, item: dict, all_tags: list[str] | None = None,
                 db=None, parent=None):
        super().__init__(parent)
        self._item = item
        self._db = db
        self._all_tags = list(all_tags or [])
        self._is_note = bool(item.get("note_id"))
        self._img_open = True
        self._build()
        self._text.setPlainText(item.get("text", ""))
        apply_line_height(self._text)

    def _build(self):
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(PAGE_PAD, PAGE_PAD, PAGE_PAD, PAGE_PAD)
        self._root.setSpacing(SPACE_M)

        # 顶行：取消 / 完成
        top = QHBoxLayout()
        cancel = QPushButton(tr("取消", "Cancel")); cancel.setObjectName("Ghost")
        cancel.setCursor(Qt.PointingHandCursor); cancel.setMinimumWidth(76)
        cancel.setMinimumHeight(40)
        cancel.clicked.connect(self._on_cancel)
        top.addWidget(cancel); top.addStretch(1)
        done = QPushButton(tr("完成", "Done")); done.setCursor(Qt.PointingHandCursor)
        done.setMinimumWidth(76); done.setMinimumHeight(40)
        done.clicked.connect(self._open_sheet)
        top.addWidget(done)
        self._root.addLayout(top)

        # 原图（可展开/收起）
        img_card = QFrame(); img_card.setObjectName("Card")
        img_card.setStyleSheet(
            f"QFrame#Card {{ background:{COLOR_BG}; border:1px solid {COLOR_HAIRLINE};"
            f" border-radius:{CARD_RADIUS}px; }}")
        iv = QVBoxLayout(img_card); iv.setContentsMargins(16, 8, 16, 8)
        head = QHBoxLayout()
        lbl = QLabel(tr("原图对照", "Original image"))
        lbl.setStyleSheet(f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px; background:transparent; border:none;")
        self._chev = IconButton(icons.CHEVRON_UP, 18, COLOR_MUTED)
        self._chev.setFixedSize(28, 28)
        self._chev.clicked.connect(self._toggle_image)
        head.addWidget(lbl); head.addStretch(1); head.addWidget(self._chev)
        iv.addLayout(head)
        self._img_box = RoundedImage(self._item.get("image_path"), radius=10)
        self._img_box.setFixedHeight(150)
        iv.addWidget(self._img_box)
        self._img_card = img_card
        self._root.addWidget(img_card)
        if not self._item.get("image_path"):
            img_card.hide()
            self._img_open = False

        # 文字编辑区
        self._text = QTextEdit()
        self._text.setObjectName("BodyEdit")
        self._text.setPlaceholderText(tr("校对、修改识别结果……", "Proofread and edit the text…"))
        self._root.addWidget(self._text, 1)

        note_id = self._item.get("note_id")
        persist = clear = None
        if self._db is not None and note_id:
            persist = lambda text, lang, h: self._db.save_translation(note_id, text, lang, h)
            clear = lambda: self._db.clear_translation(note_id)
        self._translation = TranslationBlock(
            lambda: self._text.toPlainText(),
            translation=self._item, persist=persist, clear=clear)
        self._root.addWidget(self._translation)
        self._text.textChanged.connect(self._translation.notify_source_changed)

        # 底栏：撤回
        bar = QHBoxLayout(); bar.setSpacing(SPACE_S)
        undo = IconButton(icons.UNDO, 20, COLOR_TEXT_BODY); undo.setFixedSize(40, 40)
        undo.setToolTip(tr("撤回", "Undo"))
        undo.clicked.connect(self._text.undo)
        bar.addWidget(undo); bar.addStretch(1)
        self._root.addLayout(bar)

        # 定型面板（底部滑入）
        self._scrim = _Scrim(self)
        self._scrim.clicked.connect(self._close_sheet)
        self._scrim.hide()
        self._sheet = WorkshopFinalizeSheet(self)
        self._sheet.back_to_edit.connect(self._close_sheet)
        self._sheet.saved.connect(self._on_sheet_saved)
        self._sheet.hide()
        self._sheet_up = False

    # ---- 原图展开/收起 ----
    def _toggle_image(self):
        self._img_open = not self._img_open
        self._img_box.setVisible(self._img_open)
        self._chev.set_svg(icons.CHEVRON_UP if self._img_open else icons.CHEVRON_DOWN)

    # ---- 取消询问 ----
    def _on_cancel(self):
        if self._is_note:
            # 编辑既有笔记：取消直接返回，不改动原笔记。
            self.cancel_requested.emit(False)
            return
        dlg = ConfirmDialog(
            tr("是否保留当前改动？", "Keep your changes?"),
            tr("保留则回到列表下次续改；不保留则退回识字原稿（条目不会删除）。",
               "Keep them to continue later, or discard to restore the original text."),
            confirm_text=tr("保留改动", "Keep changes"),
            cancel_text=tr("不保留", "Discard"), parent=self.window())
        keep = dlg.exec() == ConfirmDialog.Accepted
        self.cancel_requested.emit(keep)

    # ---- 定型面板滑入/滑出 ----
    def _open_sheet(self):
        if self._sheet_up:
            return
        self._sheet.prepare(
            self._text.toPlainText(),
            image_path=self._item.get("image_path"),
            tags=self._all_tags,
            title=self._item.get("title", "") if self._is_note else "",
            selected_tags=self._item.get("tags", []) if self._is_note else [],
            save_text=tr("保存修改", "Save changes") if self._is_note else None,
        )
        self._scrim.setGeometry(0, 0, self.width(), self.height())
        self._scrim.show()
        self._scrim.raise_()
        self._sheet.show()
        self._sheet.raise_()
        self._layout_sheet(start_hidden=True)
        self._anim_sheet(up=True)
        self._sheet_up = True

    def _close_sheet(self):
        if not self._sheet_up:
            return
        self._anim_sheet(up=False)
        self._sheet_up = False

    def _on_sheet_saved(self, note: dict):
        self._close_sheet()
        payload = dict(note)
        payload["queue_ids"] = list(self._item.get("queue_ids", []))
        payload["meta"] = self._item.get("meta", {})
        if self._item.get("note_id"):
            payload["note_id"] = self._item["note_id"]
        self.saved_to_library.emit(payload)

    def _layout_sheet(self, start_hidden=False):
        h = 500
        self._sheet.setFixedHeight(h)
        if start_hidden:
            self._sheet.setGeometry(0, self.height(), self.width(), h)
        else:
            self._sheet.setGeometry(0, self.height() - h, self.width(), h)

    def _anim_sheet(self, up: bool):
        h = self._sheet.height()
        start = QRect(0, self.height() if up else self.height() - h, self.width(), h)
        end = QRect(0, self.height() - h if up else self.height(), self.width(), h)
        anim = QPropertyAnimation(self._sheet, b"geometry", self)
        anim.setDuration(ANIM_PANEL if system_animations_enabled() else 0)
        anim.setStartValue(start); anim.setEndValue(end)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        if not up:
            anim.finished.connect(self._hide_sheet)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        self._cur_anim = anim

    def _hide_sheet(self):
        self._sheet.hide()
        self._scrim.hide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._scrim.setGeometry(0, 0, self.width(), self.height())
        if self._sheet.isVisible() or self._sheet_up:
            self._layout_sheet(start_hidden=False)
        else:
            self._sheet.setGeometry(0, self.height(), self.width(), 460)
