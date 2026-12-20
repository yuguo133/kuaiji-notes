"""随手写：球旁边的一枚小窗，打一行回车就进库。

刻意不做富文本、不选分类、不弹主窗：灵感这类东西，多一个选择就多一次放弃。
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPlainTextEdit, QVBoxLayout, QWidget,
)

from ..config import (
    COLOR_CARD, COLOR_HAIRLINE, COLOR_MUTED, COLOR_PRIMARY, COLOR_TEXT_BODY,
    FONT_BODY, FONT_SMALL,
)
from ..i18n import tr


class _Editor(QPlainTextEdit):
    """回车=存，Shift+回车=换行，Esc=关。"""

    submitted = Signal()
    cancelled = Signal()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            if e.modifiers() & Qt.ShiftModifier:
                super().keyPressEvent(e)
            else:
                self.submitted.emit()
            return
        if e.key() == Qt.Key_Escape:
            self.cancelled.emit()
            return
        super().keyPressEvent(e)


class QuickNote(QWidget):
    saved = Signal(str)

    W, H = 404, 178

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(self.W, self.H)
        self.setWindowTitle(tr("随手写", "Quick note"))

        self._done = False
        self._armed = False

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 12)
        root.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        dot = QLabel()
        dot.setFixedSize(6, 6)
        dot.setStyleSheet(f"background:{COLOR_PRIMARY}; border-radius:3px;")
        head.addWidget(dot, 0, Qt.AlignVCenter)
        tag = QLabel(tr("随手写", "Quick note"))
        tag.setStyleSheet(f"color:{COLOR_PRIMARY}; font-size:{FONT_SMALL}px;"
                          "background:transparent; border:none;")
        head.addWidget(tag)
        head.addStretch(1)
        self._hint = QLabel(tr("回车存", "Enter to save"))
        self._hint.setStyleSheet(f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
                                 "background:transparent; border:none;")
        head.addWidget(self._hint)
        root.addLayout(head)

        self._edit = _Editor()
        self._edit.setPlaceholderText(tr("想到什么就打什么…", "Type it before it goes…"))
        self._edit.setFrameShape(QPlainTextEdit.NoFrame)
        self._edit.setStyleSheet(
            f"QPlainTextEdit {{ background:transparent; border:none;"
            f" color:{COLOR_TEXT_BODY}; font-size:{FONT_BODY}px;"
            f" padding:0; selection-background-color:{COLOR_PRIMARY}; }}")
        self._edit.submitted.connect(self._submit)
        self._edit.cancelled.connect(self.close)
        root.addWidget(self._edit, 1)

        foot = QLabel(tr("Shift+回车换行 · Esc 关 · 关窗即丢弃",
                         "Shift+Enter newline · Esc close"))
        foot.setStyleSheet(f"color:{COLOR_MUTED}; font-size:{FONT_SMALL - 1}px;"
                           "background:transparent; border:none;")
        root.addWidget(foot)

        self._foot = foot

    # ---------- 外壳 ----------
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setBrush(QColor(COLOR_CARD))
        p.setPen(QPen(QColor(COLOR_HAIRLINE), 1))
        p.drawRoundedRect(r, 14, 14)

    # ---------- 打开 / 关闭 ----------
    def open_at(self, anchor: QPoint, toward_left: bool):
        scr = QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()
        geo = scr.availableGeometry()
        x = anchor.x() - self.width() - 20 if toward_left else anchor.x() + 20
        y = anchor.y() - self.height() // 2
        x = max(geo.left() + 8, min(x, geo.right() - self.width() - 8))
        y = max(geo.top() + 8, min(y, geo.bottom() - self.height() - 8))
        self.move(int(x), int(y))

        self._done = False
        self._armed = False
        self._edit.setReadOnly(False)
        self._edit.clear()
        self._hint.setText(tr("回车存", "Enter to save"))
        self._hint.setStyleSheet(f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
                                 "background:transparent; border:none;")
        self._foot.setText(tr("Shift+回车换行 · Esc 关 · 关窗即丢弃",
                              "Shift+Enter newline · Esc close"))
        self.setFixedHeight(self.H)
        self.show()
        self.raise_()
        self.activateWindow()
        self._edit.setFocus(Qt.OtherFocusReason)
        QTimer.singleShot(260, self._arm)

    def _arm(self):
        self._armed = True

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if self._armed and not self._done and self.isVisible():
            self.close()

    # ---------- 存 ----------
    def _submit(self):
        text = self._edit.toPlainText().strip()
        if not text:
            self.close()
            return
        self._done = True
        self._edit.setReadOnly(True)
        self._hint.setText(tr("已存进笔记库", "Saved"))
        self._hint.setStyleSheet(f"color:{COLOR_PRIMARY}; font-size:{FONT_SMALL}px;"
                                 "background:transparent; border:none;")
        self._foot.setText(tr(f"{len(text)} 字 · 已收好", f"{len(text)} chars saved"))
        self.saved.emit(text)
        QTimer.singleShot(420, self.close)