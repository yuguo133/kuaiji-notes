"""提一句 · 反思总结卡：系统直接读，把结果 / 原因 / 建议摆出来。

不问问题，不要用户输入。原文没写的那一行换柔和标签并转灰，可一键复制成一段文字。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QGridLayout

from .. import assist
from ..config import (
    COLOR_CARD, COLOR_HAIRLINE, COLOR_MUTED, COLOR_PRIMARY, COLOR_TEXT,
    COLOR_TEXT_BODY, CARD_RADIUS, FONT_BODY, FONT_SMALL,
)
from ..i18n import tr

_LABEL_W = 42


class NoteSummary(QFrame):
    collapsed = Signal()
    copy_requested = Signal(str)

    def __init__(self, note: dict, parent=None):
        super().__init__(parent)
        self._note = note
        self.setObjectName("SumCard")
        self.setStyleSheet(
            f"QFrame#SumCard {{ background: {COLOR_CARD};"
            f" border: 1px solid {COLOR_HAIRLINE}; border-radius: {CARD_RADIUS}px; }}")
        self._body = QVBoxLayout(self)
        self._body.setContentsMargins(16, 11, 16, 12)
        self._body.setSpacing(8)
        self.refresh()

    def refresh(self):
        data = assist.summarize(self._note)
        if not data:
            self.hide()
            return
        self.show()
        while self._body.count():
            item = self._body.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            lay = item.layout()
            if lay is not None:
                while lay.count():
                    sub = lay.takeAt(0)
                    sw = sub.widget()
                    if sw is not None:
                        sw.deleteLater()
                lay.deleteLater()

        head = QHBoxLayout()
        head.setSpacing(8)
        dot = QLabel()
        dot.setFixedSize(6, 6)
        dot.setStyleSheet(f"background:{COLOR_PRIMARY}; border-radius:3px;")
        head.addWidget(dot, 0, Qt.AlignVCenter)
        tag = QLabel(tr("提一句", "Worth noting"))
        tag.setStyleSheet(f"color:{COLOR_PRIMARY}; font-size:{FONT_SMALL}px;"
                          "background:transparent; border:none;")
        head.addWidget(tag)
        title = QLabel(data["title"])
        title.setStyleSheet(f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
                            "background:transparent; border:none;")
        head.addWidget(title)
        head.addStretch(1)
        hide = QPushButton(tr("收起", "Hide"))
        hide.setCursor(Qt.PointingHandCursor)
        hide.setStyleSheet(
            f"QPushButton {{ background:transparent; border:none; color:{COLOR_MUTED};"
            f" font-size:{FONT_SMALL}px; padding:0; }}"
            f"QPushButton:hover {{ color:{COLOR_PRIMARY}; }}")
        hide.clicked.connect(self._on_collapse)
        head.addWidget(hide)
        self._body.addLayout(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(7)
        grid.setContentsMargins(0, 0, 0, 0)
        labs = []
        for i, (label, text, inferred) in enumerate(data["rows"]):
            lab = QLabel(label)
            lab.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            lab.setStyleSheet(f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
                              "background:transparent; border:none;")
            labs.append(lab)
            grid.addWidget(lab, i, 0)
            val = QLabel(text)
            val.setWordWrap(True)
            val.setAlignment(Qt.AlignLeft | Qt.AlignTop)
            val.setTextInteractionFlags(Qt.TextSelectableByMouse)
            val.setStyleSheet(
                f"color:{COLOR_TEXT_BODY if not inferred else COLOR_MUTED};"
                f" font-size:{FONT_BODY - 1}px; background:transparent; border:none;")
            grid.addWidget(val, i, 1)
        need = 0
        for lab in labs:
            need = max(need, lab.fontMetrics().horizontalAdvance(lab.text()))
        col_w = max(_LABEL_W, need + 4)
        for lab in labs:
            lab.setFixedWidth(col_w)
        grid.setColumnMinimumWidth(0, col_w)
        self._body.addLayout(grid)

        foot = QHBoxLayout()
        foot.setSpacing(12)
        copy = QPushButton(data["action"]["label"])
        copy.setCursor(Qt.PointingHandCursor)
        copy.setStyleSheet(
            f"QPushButton {{ background:transparent; border:none; color:{COLOR_PRIMARY};"
            f" font-size:13px; padding:0; }}"
            f"QPushButton:hover {{ text-decoration: underline; }}")
        copy.clicked.connect(lambda: self.copy_requested.emit(data["action"]["payload"]))
        foot.addWidget(copy)
        foot.addStretch(1)
        self._body.addLayout(foot)

    def _on_collapse(self):
        self.collapsed.emit()
        self.hide()