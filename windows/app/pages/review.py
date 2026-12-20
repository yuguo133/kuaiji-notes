"""复习页：一次一条，记得 / 没记住 / 用起来。

只露标题和前几行，不把整篇铺开——这里的目的不是读，是「还认不认得」。
「用起来」不在这里复制一整套功能，直接把人送进详情页（提一句、到期、闪卡、删除都在那儿）。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QScrollArea,
    QSizePolicy, QSpacerItem,
)

from .. import icons, review
from ..config import (
    COLOR_TEXT, COLOR_MUTED, COLOR_BG, COLOR_HAIRLINE, COLOR_BORDER,
    CARD_RADIUS, FONT_TITLE, FONT_BODY, FONT_SMALL, PAGE_PAD, SPACE_M,
)
from ..db import format_when
from ..i18n import tr
from ..widgets.common import EmptyState


class ReviewPage(QWidget):
    finished = Signal()
    open_note = Signal(int)

    def __init__(self, db, notes=None, parent=None):
        super().__init__(parent)
        self._db = db
        self._batch: list[dict] = list(notes or [])
        self._done = 0
        self._build()
        self._show()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(PAGE_PAD, PAGE_PAD, PAGE_PAD, PAGE_PAD)
        root.setSpacing(SPACE_M)

        head = QHBoxLayout()
        self._progress = QLabel("")
        self._progress.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        head.addWidget(self._progress)
        head.addStretch(1)
        self._why = QLabel(tr("按间隔排的：记得就越隔越久，没记住就明天再见",
                              "Spaced: remembered ones wait longer, missed ones come back tomorrow"))
        self._why.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        head.addWidget(self._why)
        root.addLayout(head)

        self._card = QFrame()
        self._card.setObjectName("Card")
        self._card.setStyleSheet(
            f"QFrame#Card {{ background:{COLOR_BG}; border:1px solid {COLOR_HAIRLINE};"
            f" border-radius:{CARD_RADIUS}px; }}")
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(10)

        self._when = QLabel("")
        self._when.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        lay.addWidget(self._when)

        self._title = QLabel("")
        self._title.setWordWrap(True)
        self._title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._title.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_TITLE}px; font-weight:600;"
            "background:transparent; border:none;")
        lay.addWidget(self._title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }")
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        hv = QVBoxLayout(holder)
        hv.setContentsMargins(0, 0, 0, 0)
        self._body = QLabel("")
        self._body.setWordWrap(True)
        self._body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._body.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_BODY}px; line-height:160%;"
            "background:transparent; border:none;")
        hv.addWidget(self._body)
        hv.addStretch(1)
        scroll.setWidget(holder)
        self._scroll = scroll
        lay.addWidget(scroll, 1)

        root.addWidget(self._card, 0)

        self._empty = EmptyState(
            icons.CHECK, tr("今天的翻完了。明天见。", "All done for today. See you tomorrow."))
        root.addWidget(self._empty, 1)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self._again = QPushButton(tr("没记住", "Not yet"))
        self._again.setObjectName("Ghost")
        self._again.setCursor(Qt.PointingHandCursor)
        self._again.setMinimumHeight(44)
        self._again.setMinimumWidth(120)
        self._again.clicked.connect(lambda: self._grade(False))
        self._use = QPushButton(tr("用起来", "Use it"))
        self._use.setObjectName("Soft")
        self._use.setCursor(Qt.PointingHandCursor)
        self._use.setMinimumHeight(44)
        self._use.setMinimumWidth(120)
        self._use.clicked.connect(self._use_current)
        self._ok = QPushButton(tr("记得", "Got it"))
        self._ok.setCursor(Qt.PointingHandCursor)
        self._ok.setMinimumHeight(44)
        self._ok.setMinimumWidth(120)
        self._ok.clicked.connect(lambda: self._grade(True))
        actions.addWidget(self._again)
        actions.addWidget(self._use)
        actions.addWidget(self._ok)
        actions.addStretch(1)
        root.addLayout(actions)
        self._tail = QSpacerItem(0, 0, QSizePolicy.Minimum, QSizePolicy.Expanding)
        root.addItem(self._tail)

    # ---------- 数据 ----------
    def _show(self):
        if not self._batch:
            self._card.hide()
            self._progress.hide()
            self._why.hide()
            for b in (self._again, self._use, self._ok):
                b.hide()
            self._tail.changeSize(0, 0)
            self._empty.show()
            return
        self._empty.hide()
        self._card.show()
        self._tail.changeSize(0, 0, QSizePolicy.Minimum, QSizePolicy.Expanding)
        self._progress.show()
        self._why.show()
        for b in (self._again, self._use, self._ok):
            b.show()
        note = self._batch[0]
        total = self._done + len(self._batch)
        self._progress.setText(tr(f"第 {self._done + 1} / {total} 条", f"{self._done + 1} of {total}"))
        title = (note.get("title") or "").strip()
        if not title:
            body = (note.get("body") or "").strip()
            title = body.splitlines()[0][:30] if body else tr("无标题", "Untitled")
        self._title.setText(title)
        self._when.setText(format_when(note.get("created_at", "")))
        body = (note.get("body") or "").strip()
        self._body.setText(body or tr("（这条只有标题）", "(title only)"))
        self._fit_body()

    def _fit_body(self):
        """短的一屏放得下就给短卡，长的封顶到 320px 再滚，别让一张白卡把屏撑满。"""
        if not self._batch:
            return
        inner = max(240, self.width() - 2 * PAGE_PAD - 48 - 8)
        need = self._body.heightForWidth(inner)
        body_h = max(32, min(need + 6, 320))
        self._scroll.setFixedHeight(body_h)
        title_h = self._title.heightForWidth(inner)
        when_h = self._when.sizeHint().height()
        self._card.setFixedHeight(22 + when_h + 10 + title_h + 10 + body_h + 22)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_body()

    def _grade(self, ok: bool):
        if not self._batch:
            return
        note = self._batch.pop(0)
        self._done += 1
        try:
            self._db.update_note(note["id"], **review.schedule(note, ok))
        except Exception:  # noqa: BLE001
            pass
        if self._batch:
            self._show()
        else:
            self._show()
            self.finished.emit()

    def _use_current(self):
        if self._batch:
            self.open_note.emit(self._batch[0]["id"])

    def keyPressEvent(self, e):
        key = e.key()
        if key in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self._grade(True)
            return
        if key == Qt.Key_1:
            self._grade(False)
            return
        if key == Qt.Key_2:
            self._grade(True)
            return
        super().keyPressEvent(e)