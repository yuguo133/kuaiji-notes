"""标签选择弹窗：勾选已有标签 + 新建标签（可空选）。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QLineEdit,
    QGridLayout, QFrame, QGraphicsDropShadowEffect,
)
from PySide6.QtGui import QColor

from ..config import (
    COLOR_BG, COLOR_BORDER, COLOR_TEXT, COLOR_MUTED, COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT, FONT_TITLE, FONT_SMALL, DIALOG_RADIUS,
)
from ..i18n import tr


class TagPickerDialog(QDialog):
    def __init__(self, all_tags: list[str], selected: list[str] | None = None,
                 parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setFixedWidth(400)
        self._all = list(dict.fromkeys(all_tags))
        self._selected = set(selected or [])
        self._build()

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background:{COLOR_BG}; border:1px solid {COLOR_BORDER};"
            f" border-radius:{DIALOG_RADIUS}px; }}")
        sh = QGraphicsDropShadowEffect(card)
        sh.setBlurRadius(30)
        sh.setOffset(0, 6)
        sh.setColor(QColor(0, 0, 0, 30))
        card.setGraphicsEffect(sh)
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(16)

        title = QLabel(tr("选择标签（可选）", "Choose tags (optional)"))
        title.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_TITLE}px; font-weight:600;"
            "background:transparent; border:none;")
        lay.addWidget(title)

        self._grid = QGridLayout()
        self._grid.setSpacing(8)
        lay.addLayout(self._grid)

        row = QHBoxLayout()
        row.setSpacing(8)
        self._new = QLineEdit()
        self._new.setPlaceholderText(tr("新建标签，回车添加", "New tag, press Enter"))
        self._new.returnPressed.connect(self._add_new)
        add = QPushButton(tr("添加", "Add"))
        add.setObjectName("Soft")
        add.setCursor(Qt.PointingHandCursor)
        add.setMinimumHeight(40)
        add.clicked.connect(self._add_new)
        row.addWidget(self._new, 1)
        row.addWidget(add)
        lay.addLayout(row)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        cancel = QPushButton(tr("取消", "Cancel"))
        cancel.setObjectName("Ghost")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        ok = QPushButton(tr("确定", "OK"))
        ok.setCursor(Qt.PointingHandCursor)
        ok.clicked.connect(self.accept)
        for b in (cancel, ok):
            b.setMinimumHeight(40)
        btns.addStretch(1)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        lay.addLayout(btns)

        self._render()

    def _render(self):
        while self._grid.count():
            it = self._grid.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()
        for i, tag in enumerate(self._all):
            active = tag in self._selected
            chip = QPushButton(tag)
            chip.setObjectName("Chip")
            chip.setProperty("active", "true" if active else "false")
            chip.setCursor(Qt.PointingHandCursor)
            chip.clicked.connect(lambda _, t=tag: self._toggle(t))
            chip.style().unpolish(chip)
            chip.style().polish(chip)
            self._grid.addWidget(chip, i // 4, i % 4)

    def _toggle(self, tag):
        if tag in self._selected:
            self._selected.discard(tag)
        else:
            self._selected.add(tag)
        self._render()

    def _add_new(self):
        tag = self._new.text().strip()
        if tag:
            if tag not in self._all:
                self._all.append(tag)
            self._selected.add(tag)
            self._new.clear()
            self._render()

    def selected(self) -> list[str]:
        return [t for t in self._all if t in self._selected] + \
               [t for t in self._selected if t not in self._all]
