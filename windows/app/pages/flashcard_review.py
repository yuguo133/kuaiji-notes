"""笔记库 · 闪卡复习：子层页面（不显示底部导航）。

只有两档反馈：记得 / 忘了。记得→间隔拉长；忘了→10 分钟后再出现。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QScrollArea, QSizePolicy,
)

from ..config import (
    COLOR_TEXT, COLOR_MUTED, COLOR_PRIMARY, COLOR_PRIMARY_SOFT, COLOR_BORDER,
    COLOR_HAIRLINE, COLOR_BG, PAGE_PAD, CARD_RADIUS, FONT_TITLE, FONT_BODY,
    FONT_SMALL, SPACE_M,
)
from .. import icons
from ..i18n import tr
from ..widgets.common import EmptyState


class FlashcardReviewPage(QWidget):
    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        self._due: list[dict] = []
        self._revealed = False
        self._build()
        self.reload()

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
        root.addLayout(head)

        self._empty = EmptyState(
            icons.CHECK,
            tr("今天没有需要复习的闪卡。",
               "No flashcards to review today."))
        root.addWidget(self._empty)

        self._card = QFrame()
        self._card.setObjectName("Card")
        self._card.setStyleSheet(
            f"QFrame#Card {{ background:{COLOR_BG}; border:1px solid {COLOR_HAIRLINE};"
            f" border-radius:{CARD_RADIUS}px; }}")
        card_lay = QVBoxLayout(self._card)
        card_lay.setContentsMargins(24, 24, 24, 24)
        card_lay.setSpacing(16)

        self._side = QLabel("")
        self._side.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        card_lay.addWidget(self._side)

        front_scroll = QScrollArea()
        front_scroll.setWidgetResizable(True)
        front_scroll.setFrameShape(QFrame.NoFrame)
        front_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }")
        front_holder = QWidget()
        front_holder.setStyleSheet("background: transparent;")
        fv = QVBoxLayout(front_holder)
        fv.setContentsMargins(0, 0, 0, 0)
        self._front = QLabel("")
        self._front.setWordWrap(True)
        self._front.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._front.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_TITLE + 3}px; font-weight:600;"
            "background:transparent; border:none;")
        fv.addWidget(self._front)
        fv.addStretch(1)
        front_scroll.setWidget(front_holder)
        card_lay.addWidget(front_scroll, 1)

        self._divider = QFrame()
        self._divider.setFixedHeight(1)
        self._divider.setStyleSheet(f"background:{COLOR_BORDER}; border:none;")
        card_lay.addWidget(self._divider)

        self._back_scroll = QScrollArea()
        self._back_scroll.setWidgetResizable(True)
        self._back_scroll.setFrameShape(QFrame.NoFrame)
        self._back_scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }")
        back_holder = QWidget()
        back_holder.setStyleSheet("background: transparent;")
        bv = QVBoxLayout(back_holder)
        bv.setContentsMargins(0, 0, 0, 0)
        self._back = QLabel("")
        self._back.setWordWrap(True)
        self._back.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._back.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_BODY}px; line-height:150%;"
            "background:transparent; border:none;")
        bv.addWidget(self._back)
        bv.addStretch(1)
        self._back_scroll.setWidget(back_holder)
        card_lay.addWidget(self._back_scroll, 1)

        root.addWidget(self._card, 1)

        self._hint = QLabel(
            tr("记得 → 下次更晚；忘了 → 10 分钟后再来",
               "Remember → later next time; Forgot → again in 10 minutes"))
        self._hint.setAlignment(Qt.AlignCenter)
        self._hint.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        root.addWidget(self._hint)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self._reveal = QPushButton(tr("显示答案", "Show answer"))
        self._reveal.setCursor(Qt.PointingHandCursor)
        self._reveal.setMinimumHeight(44)
        self._reveal.setMinimumWidth(160)
        self._reveal.clicked.connect(self._do_reveal)
        self._forgot = QPushButton(tr("忘了", "Forgot"))
        self._forgot.setObjectName("Ghost")
        self._forgot.setCursor(Qt.PointingHandCursor)
        self._forgot.setMinimumHeight(44)
        self._forgot.setMinimumWidth(120)
        self._forgot.clicked.connect(lambda: self._review(False))
        self._remember = QPushButton(tr("记得", "Remember"))
        self._remember.setObjectName("Soft")
        self._remember.setCursor(Qt.PointingHandCursor)
        self._remember.setMinimumHeight(44)
        self._remember.setMinimumWidth(120)
        self._remember.clicked.connect(lambda: self._review(True))
        actions.addWidget(self._forgot)
        actions.addWidget(self._remember)
        actions.addWidget(self._reveal)
        actions.addStretch(1)
        root.addLayout(actions)

    # ---------- 数据 ----------
    def reload(self):
        self._due = self._db.due_flashcards()
        self._revealed = False
        self._show_current()

    def _show_current(self):
        remaining = len(self._due)
        if not remaining:
            self._card.hide()
            self._hint.hide()
            self._progress.hide()
            self._empty.show()
            self._refresh_buttons(has_card=False)
            return
        self._empty.hide()
        self._card.show()
        self._hint.show()
        self._progress.show()
        card = self._due[0]
        self._progress.setText(tr(f"剩余 {remaining} 张", f"{remaining} left"))
        source = card.get("source") or ""
        self._side.setText(source or tr("闪卡", "Flashcard"))
        self._front.setText(card.get("front", ""))
        self._back.setText(card.get("back", "") or tr("（无背面）", "(no back)"))
        self._back_scroll.setVisible(self._revealed)
        self._divider.setVisible(self._revealed)
        self._refresh_buttons(has_card=True)

    def _refresh_buttons(self, has_card: bool):
        self._reveal.setVisible(has_card and not self._revealed)
        self._forgot.setVisible(has_card and self._revealed)
        self._remember.setVisible(has_card and self._revealed)

    def _do_reveal(self):
        self._revealed = True
        self._back_scroll.show()
        self._divider.show()
        self._refresh_buttons(has_card=True)

    def _review(self, remembered: bool):
        if not self._due:
            return
        card = self._due.pop(0)
        self._db.review_flashcard(card["id"], remembered)
        self._revealed = False
        self._show_current()
