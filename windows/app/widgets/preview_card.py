"""存入前预览：轻量浮层卡片（非全屏编辑器）。

只在设置开启「存入前预览」时出现；默认路径完全不受影响。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit, QPushButton,
    QScrollArea,
)

from ..config import (
    COLOR_TEXT, COLOR_MUTED, COLOR_BG, COLOR_HAIRLINE, COLOR_BORDER,
    COLOR_PRIMARY, COLOR_ON_PRIMARY, COLOR_PRIMARY_HOVER, COLOR_SURFACE_DEEP, SPACE_M, PAGE_PAD, DIALOG_RADIUS, BTN_RADIUS, CARD_RADIUS,
    FONT_TITLE, FONT_BODY, FONT_SMALL,
)
from ..i18n import tr
from .common import StatusTag, apply_line_height


class PreviewCard(QWidget):
    """覆盖主窗口的透明遮罩 + 居中预览卡；点卡片外、Esc、关闭都等同取消。"""

    saved = Signal(dict)
    workshop = Signal(dict)
    cancelled = Signal()

    def __init__(self, title: str, body: str, level: str,
                 filtered: list[dict] | None, parent=None):
        super().__init__(parent)
        self._title = title
        self._initial_body = body
        self._filtered = [dict(x) for x in (filtered or [])]
        self._busy = False
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._panel = QFrame()
        self._panel.setObjectName("PreviewPanel")
        self._panel.setStyleSheet(
            f"QFrame#PreviewPanel {{ background:{COLOR_BG};"
            f" border:1px solid {COLOR_HAIRLINE};"
            f" border-radius:{DIALOG_RADIUS}px; }}")
        self._build(level)
        self._panel.setParent(self)
        self._panel.show()

    # ---------- 布局 ----------
    def _build(self, level: str):
        root = QVBoxLayout(self._panel)
        root.setContentsMargins(PAGE_PAD, SPACE_M, PAGE_PAD, PAGE_PAD)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        h = QLabel(tr("存入前预览", "Preview before saving"))
        h.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_TITLE}px; font-weight:700;"
            "background:transparent; border:none;")
        head.addWidget(h)
        head.addWidget(self._confidence_tag(level))
        head.addStretch(1)
        close = QPushButton("×")
        close.setCursor(Qt.PointingHandCursor)
        close.setFixedSize(28, 28)
        close.setStyleSheet(
            f"QPushButton {{ color:{COLOR_MUTED}; background:transparent;"
            f" border:none; font-size:18px; border-radius:{BTN_RADIUS}px; }}"
            f"QPushButton:hover {{ background:{COLOR_HAIRLINE}; }}")
        close.clicked.connect(self._cancel)
        head.addWidget(close)
        root.addLayout(head)

        title = QLabel(self._title or tr("（无标题）", "(untitled)"))
        title.setWordWrap(True)
        title.setMaximumHeight(52)
        title.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_BODY}px; font-weight:600;"
            "background:transparent; border:none;")
        root.addWidget(title)

        self._body = QTextEdit()
        self._body.setObjectName("BodyEdit")
        self._body.setPlainText(self._body_text())
        self._body.setPlaceholderText(tr("识别结果可以直接修改…",
                                          "Edit the recognized text…"))
        self._body.setStyleSheet(
            f"QTextEdit#BodyEdit {{ background:{COLOR_BG};"
            f" border:1px solid {COLOR_HAIRLINE}; border-radius:{CARD_RADIUS}px;"
            f" padding:8px; font-size:{FONT_BODY}px; }}")
        apply_line_height(self._body)
        root.addWidget(self._body, 1)

        self._filter_box = QFrame()
        self._filter_box.setObjectName("FilterBox")
        self._filter_box.setStyleSheet(
            f"QFrame#FilterBox {{ background:{COLOR_BG};"
            f" border:1px solid {COLOR_HAIRLINE}; border-radius:{CARD_RADIUS}px; }}")
        fv = QVBoxLayout(self._filter_box)
        fv.setContentsMargins(12, 8, 12, 8)
        fv.setSpacing(4)
        fh = QHBoxLayout()
        fh.setSpacing(8)
        self._filter_head = StatusTag("")
        fh.addWidget(self._filter_head)
        hint = QLabel(tr("可恢复", "Restorable"))
        hint.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        fh.addWidget(hint)
        fh.addStretch(1)
        fv.addLayout(fh)
        self._filter_host = QWidget()
        self._filter_rows = QVBoxLayout(self._filter_host)
        self._filter_rows.setContentsMargins(0, 0, 0, 0)
        self._filter_rows.setSpacing(4)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setMaximumHeight(96)
        scroll.setWidget(self._filter_host)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        fv.addWidget(scroll)
        root.addWidget(self._filter_box)
        self._refresh_filtered()

        foot = QHBoxLayout()
        foot.setSpacing(8)
        note = QLabel(tr("不会自动保存；关闭等同取消。",
                         "Nothing is saved until you choose; closing cancels."))
        note.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        foot.addWidget(note, 1)
        cancel = QPushButton(tr("取消", "Cancel"))
        cancel.setObjectName("Ghost")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.setMinimumHeight(38)
        cancel.clicked.connect(self._cancel)
        self._workshop_btn = QPushButton(tr("送工坊", "Workshop"))
        self._workshop_btn.setObjectName("Soft")
        self._workshop_btn.setCursor(Qt.PointingHandCursor)
        self._workshop_btn.setMinimumHeight(38)
        self._workshop_btn.clicked.connect(self._to_workshop)
        self._save_btn = QPushButton(tr("存入笔记库", "Save to library"))
        self._save_btn.setCursor(Qt.PointingHandCursor)
        self._save_btn.setMinimumHeight(38)
        self._save_btn.setStyleSheet(
            f"QPushButton {{ background:{COLOR_PRIMARY}; color:{COLOR_ON_PRIMARY}; border:none;"
            f" border-radius:{BTN_RADIUS}px; padding:6px 18px; font-weight:600; }}"
            f"QPushButton:hover {{ background:{COLOR_PRIMARY_HOVER}; }}"
            f"QPushButton:disabled {{ background:{COLOR_SURFACE_DEEP}; color:{COLOR_MUTED}; }}")
        self._save_btn.clicked.connect(self._save)
        foot.addWidget(cancel)
        foot.addWidget(self._workshop_btn)
        foot.addWidget(self._save_btn)
        root.addLayout(foot)

    def _body_text(self) -> str:
        return self._initial_body

    def set_body(self, text: str):
        self._initial_body = text
        if hasattr(self, "_body"):
            self._body.setPlainText(text)

    @staticmethod
    def _confidence_tag(level: str) -> StatusTag:
        if level == "low":
            return StatusTag(tr("识别可能不全", "May be incomplete"), "danger")
        if level == "medium":
            return StatusTag(tr("建议快速核对", "Quick check advised"), "neutral")
        return StatusTag(tr("识别可信度高", "High confidence"), "accent")

    # ---------- 已过滤内容 ----------
    def _refresh_filtered(self):
        while self._filter_rows.count():
            item = self._filter_rows.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._filter_box.setVisible(bool(self._filtered))
        self._filter_head.setText(tr(
            f"已过滤内容 · {len(self._filtered)} 块",
            f"Filtered content · {len(self._filtered)} blocks"))
        for i, block in enumerate(self._filtered):
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            text = (block.get("text") or "").strip()
            label = QLabel(text if len(text) <= 42 else text[:42] + "…")
            label.setToolTip(text)
            label.setStyleSheet(
                f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
                "background:transparent; border:none;")
            h.addWidget(label, 1)
            btn = QPushButton(tr("恢复", "Restore"))
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(24)
            btn.setStyleSheet(
                f"QPushButton {{ color:{COLOR_PRIMARY}; background:transparent;"
                f" border:1px solid {COLOR_BORDER}; border-radius:{BTN_RADIUS}px;"
                f" padding:1px 8px; font-size:{FONT_SMALL}px; }}"
                f"QPushButton:hover {{ background:{COLOR_BG}; }}")
            btn.clicked.connect(lambda _=False, idx=i: self._restore(idx))
            h.addWidget(btn)
            self._filter_rows.addWidget(row)

    def _restore(self, idx: int):
        if not (0 <= idx < len(self._filtered)):
            return
        block = self._filtered.pop(idx)
        text = (block.get("text") or "").strip()
        body = self._body.toPlainText()
        if text:
            if body and not body.endswith("\n"):
                body += "\n"
            self._body.setPlainText(body + text)
        self._refresh_filtered()

    # ---------- 结果 ----------
    def _payload(self) -> dict:
        return {
            "title": self._title,
            "body": self._body.toPlainText(),
            "filtered": list(self._filtered),
        }

    def _save(self):
        if self._busy:
            return
        self.set_busy(True)
        self.saved.emit(self._payload())

    def _to_workshop(self):
        if self._busy:
            return
        self.set_busy(True)
        self.workshop.emit(self._payload())

    def _cancel(self):
        if self._busy:
            return
        self.hide()
        self.cancelled.emit()

    def set_busy(self, busy: bool):
        self._busy = busy
        self._save_btn.setEnabled(not busy)
        self._workshop_btn.setEnabled(not busy)
        self._save_btn.setText(tr("保存中…", "Saving…") if busy
                               else tr("存入笔记库", "Save to library"))

    def close_card(self):
        self.hide()
        self.deleteLater()

    # ---------- 浮层 ----------
    def show_over(self, parent):
        self.setGeometry(parent.rect())
        w = min(660, max(360, parent.width() - 80))
        h = min(600, max(380, parent.height() - 110))
        self._panel.setFixedSize(w, h)
        self._panel.move((self.width() - w) // 2, (self.height() - h) // 2)
        self.show()
        self.raise_()
        self.setFocus()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "_panel"):
            w, h = self._panel.width(), self._panel.height()
            self._panel.move((self.width() - w) // 2, (self.height() - h) // 2)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(15, 23, 42, 60))
        p.end()

    def mousePressEvent(self, e):
        if not self._panel.geometry().contains(e.position().toPoint()):
            self._cancel()
            return
        super().mousePressEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self._cancel()
            return
        super().keyPressEvent(e)
