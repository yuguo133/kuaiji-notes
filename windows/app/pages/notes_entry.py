"""记笔记层 · 入口：草稿列表（真实草稿，可见积累）。"""
from __future__ import annotations

import random

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea, QMenu, QFrame, QDialog,
)

from ..config import (
    COLOR_TEXT, COLOR_MUTED, COLOR_PRIMARY, COLOR_PRIMARY_SOFT,
    FONT_BODY, FONT_SMALL, QUOTES, QUOTES_EN,
)
from ..db import format_when, count_words
from ..i18n import tr, tf, language
from .. import icons
from ..widgets.common import (
    RoundPlusButton, IconButton, EmptyState, ElidedLabel, StatusTag,
    IndexLabel, hairline,
)
from ..widgets.action_hub import ActionHubDialog


def _first_sentence(text: str) -> str:
    for line in (text or "").splitlines():
        line = line.strip()
        if line:
            return line
    return ""


class DraftCard(QFrame):
    open_requested = Signal(int)
    pin_requested = Signal(int)
    delete_requested = Signal(int)

    def __init__(self, draft: dict, index: int = 1, parent=None):
        super().__init__(parent)
        self.draft = draft
        self.setObjectName("Card")
        self.setProperty("pressable", True)
        self.setMinimumHeight(64)
        self.setCursor(Qt.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 12, 12)
        lay.setSpacing(12)

        lay.addWidget(IndexLabel(index), 0, Qt.AlignVCenter)
        sep = hairline(horizontal=False)
        sep.setFixedHeight(26)
        lay.addWidget(sep, 0, Qt.AlignVCenter)

        body_text = draft.get("body", "")
        title = draft.get("title") or _first_sentence(body_text) or tr("空草稿", "Empty draft")
        t = ElidedLabel(title, max_lines=2)
        t.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_BODY}px; font-weight:600;"
            "background:transparent; border:none;")
        lay.addWidget(t, 1)

        if draft.get("pinned"):
            lay.addWidget(StatusTag(tr("置顶", "Pinned"), "accent"),
                          0, Qt.AlignVCenter)

        meta_style = (
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        date = QLabel(format_when(draft.get("updated_at", "")))
        date.setStyleSheet(meta_style)
        lay.addWidget(date, 0, Qt.AlignVCenter)
        words = QLabel(tf("已写{n}字", "{n} chars", n=count_words(body_text)))
        words.setStyleSheet(meta_style)
        lay.addWidget(words, 0, Qt.AlignVCenter)

        self._more = IconButton(icons.DOTS_V, 18, COLOR_MUTED,
                                tooltip=tr("更多操作", "More actions"))
        self._more.setFixedSize(32, 32)
        self._more.setCursor(Qt.PointingHandCursor)
        self._more.clicked.connect(lambda _=False: self._show_menu())
        lay.addWidget(self._more, 0, Qt.AlignVCenter)

    def _show_menu(self):
        pinned = bool(self.draft.get("pinned"))
        title = self.draft.get("title") or _first_sentence(self.draft.get("body", "")) \
            or tr("空草稿", "Empty draft")
        dlg = ActionHubDialog(tr("草稿操作", "Draft actions"), title[:42], parent=self.window())
        dlg.add_section(tr("整理草稿", "Draft"), [
            {"key": "pin", "title": tr("取消置顶", "Unpin") if pinned else tr("置顶", "Pin"),
             "badge": tr("置顶", "Top"), "subtitle": tr("把这条草稿排在列表最上面",
                                                          "Keep this draft at the top of the list")},
        ])
        dlg.add_section(tr("危险操作", "Danger"), [
            {"key": "delete", "title": tr("删除草稿", "Delete draft"), "danger": True,
             "badge": tr("不可恢复", "No undo"),
             "subtitle": tr("草稿正文和附图会一起移除", "The draft text and image will be removed")},
        ])
        dlg.finalize(footer_hint=tr("选中后马上执行对应操作。", "The chosen action runs immediately."))
        if dlg.exec() != QDialog.Accepted or not dlg.picked:
            return
        if dlg.picked == "pin":
            self.pin_requested.emit(self.draft["id"])
        elif dlg.picked == "delete":
            self.delete_requested.emit(self.draft["id"])

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and not self._more.underMouse():
            self.open_requested.emit(self.draft["id"])
        super().mousePressEvent(e)


class NotesEntryPage(QWidget):
    new_draft = Signal()
    open_draft = Signal(int)
    pin_draft = Signal(int)
    delete_draft = Signal(int)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        self._build()
        self.reload()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget()
        content = QVBoxLayout(container)
        content.setContentsMargins(20, 20, 20, 20)
        content.setSpacing(12)
        self._list = QVBoxLayout()
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(12)
        content.addLayout(self._list)
        content.addStretch(1)

        self._empty = EmptyState(
            icons.PEN_LINE,
            tr("还没有草稿。点右下角的加号，随手记一笔。",
               "No drafts yet. Tap the + button to jot something down."))
        content.addWidget(self._empty)
        content.addStretch(1)
        self._scroll.setWidget(container)
        root.addWidget(self._scroll, 1)

        self._quote = QLabel(self._pick_quote())
        self._quote.setObjectName("Quote")
        self._quote.setAlignment(Qt.AlignCenter)
        self._quote.setFixedHeight(32)
        self._quote.setContentsMargins(20, 0, 20, 0)
        root.addWidget(self._quote, 0)

        self._plus = RoundPlusButton(self)
        self._plus.clicked.connect(self.new_draft.emit)

    def reload(self):
        while self._list.count():
            it = self._list.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()
        drafts = self._db.list_drafts()
        for i, d in enumerate(drafts, start=1):
            card = DraftCard(d, i)
            card.open_requested.connect(self.open_draft.emit)
            card.pin_requested.connect(self.pin_draft.emit)
            card.delete_requested.connect(self.delete_draft.emit)
            self._list.addWidget(card)
        self._empty.setVisible(not drafts)

    def _pick_quote(self) -> str:
        return random.choice(QUOTES if language() == "zh" else QUOTES_EN)

    def refresh_quote(self):
        self._quote.setText(self._pick_quote())

    def resizeEvent(self, e):
        margin = 20
        self._plus.move(self.width() - self._plus.width() - margin,
                        self.height() - self._plus.height() - margin)
        self._plus.raise_()
        super().resizeEvent(e)
