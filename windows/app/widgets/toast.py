"""轻量 Toast：底部居中的圆角深色提示，自动淡出。

ActionToast 额外带 1-3 个按钮，用于「撤销 / 送工坊 / 重新识别」，不阻塞操作。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, QPoint, QPropertyAnimation, QEasingCurve
from PySide6.QtWidgets import (
    QLabel, QGraphicsOpacityEffect, QFrame, QHBoxLayout, QVBoxLayout, QPushButton,
)

from ..config import (
    COLOR_TOAST_BG, COLOR_TOAST_BORDER, COLOR_TOAST_TEXT, COLOR_PRIMARY,
    CARD_RADIUS, BTN_RADIUS, ANIM_TOAST_IN, ANIM_TOAST_OUT,
)
from ..i18n import tr


class Toast(QLabel):
    @staticmethod
    def show_message(parent, text: str, duration: int = 1800) -> "Toast":
        old = getattr(parent, "_toast", None)
        if old is not None:
            try:
                old.deleteLater()
            except RuntimeError:
                pass
        t = Toast(parent, text)
        parent._toast = t
        t._popup(duration)
        return t

    def __init__(self, parent, text: str):
        super().__init__(text, parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setWordWrap(False)
        self.setStyleSheet(
            f"background: {COLOR_TOAST_BG};"
            f"color: {COLOR_TOAST_TEXT};"
            f"border: 1px solid {COLOR_TOAST_BORDER};"
            f"border-left: 2px solid {COLOR_PRIMARY};"
            f"border-radius: {CARD_RADIUS}px;"
            "padding: 8px 16px; font-size: 12px;"
        )
        self.adjustSize()
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._effect.setOpacity(0.0)
        self.raise_()

    def _popup(self, duration: int):
        pw = self.parentWidget()
        if pw is None:
            return
        x = (pw.width() - self.width()) // 2
        y = pw.height() - self.height() - 96
        self.move(max(0, x), max(0, y))
        self.show()
        self._rise(max(0, x), max(0, y))
        self._fade(0.0, 1.0, ANIM_TOAST_IN)
        QTimer.singleShot(duration, self._dismiss)

    def _rise(self, x: int, y: int, dy: int = 10):
        """淡入的同时从下 10px 浮上来，提示会"弹"一下而不是凭空出现。"""
        anim = QPropertyAnimation(self, b"pos", self)
        anim.setDuration(ANIM_TOAST_IN)
        anim.setStartValue(QPoint(x, y + dy))
        anim.setEndValue(QPoint(x, y))
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        self._pos_anim = anim

    def _dismiss(self):
        self._clear_parent_ref()
        self._fade(1.0, 0.0, ANIM_TOAST_OUT, close=True)

    def _clear_parent_ref(self):
        pw = self.parentWidget()
        if pw is not None and getattr(pw, "_toast", None) is self:
            pw._toast = None

    def _fade(self, a: float, b: float, ms: int, close: bool = False):
        anim = QPropertyAnimation(self._effect, b"opacity", self)
        anim.setDuration(ms)
        anim.setStartValue(a)
        anim.setEndValue(b)
        anim.setEasingCurve(QEasingCurve.OutQuad)
        if close:
            anim.finished.connect(self.deleteLater)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        self._anim = anim


class ActionToast(QFrame):
    """带按钮的完成反馈：约 3 秒自动消失，悬停暂停，不打断当前操作。"""

    @staticmethod
    def show_actions(parent, text: str,
                     actions: list[tuple[str, callable]],
                     duration: int = 3000, *,
                     title: str = "", closable: bool = False,
                     persistent: bool = False) -> "ActionToast":
        old = getattr(parent, "_toast", None)
        if old is not None:
            try:
                old.hide()
                old.deleteLater()
            except RuntimeError:
                pass
        t = ActionToast(parent, text, actions, duration, title=title,
                        closable=closable, persistent=persistent)
        parent._toast = t
        return t

    def __init__(self, parent, text: str,
                 actions: list[tuple[str, callable]], duration: int = 3000,
                 *, title: str = "", closable: bool = False,
                 persistent: bool = False):
        super().__init__(parent)
        self._duration = duration
        self._persistent = persistent
        self._closing = False
        self.setObjectName("ActionToast")
        self.setStyleSheet(
            f"QFrame#ActionToast {{ background:{COLOR_TOAST_BG};"
            f" border:1px solid {COLOR_TOAST_BORDER};"
            f" border-left:2px solid {COLOR_PRIMARY};"
            f" border-radius:{CARD_RADIUS}px; }}"
            f"QLabel {{ color:{COLOR_TOAST_TEXT}; font-size: 12px; background: transparent; }}"
            f"QLabel#ToastTitle {{ color:{COLOR_TOAST_TEXT}; font-size: 13px;"
            " font-weight: 600; background: transparent; letter-spacing: 0.3px; }"
            "QLabel#ToastSub { color: rgba(237,244,250,168); font-size: 11px;"
            " background: transparent; }"
            f"QPushButton {{ color:{COLOR_PRIMARY}; background: transparent;"
            f" border: 1px solid rgba(72,216,230,120); border-radius: {BTN_RADIUS - 1}px;"
            " padding: 4px 10px; font-size: 12px; font-weight: 400; }"
            "QPushButton:hover { background: rgba(72,216,230,36); }"
            "QPushButton:pressed { background: rgba(72,216,230,64); }"
            "QPushButton#ToastClose { border: none; padding: 0; font-size: 15px;"
            " color: rgba(237,244,250,150); }"
            "QPushButton#ToastClose:hover { background: rgba(237,244,250,30);"
            " border-radius: 2px; }"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 10, 10, 10)
        row.setSpacing(10)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        if title:
            t = QLabel(title)
            t.setObjectName("ToastTitle")
            t.setMaximumWidth(420)
            t.setWordWrap(False)
            text_col.addWidget(t)
            sub = QLabel(text)
            sub.setObjectName("ToastSub")
            sub.setMaximumWidth(420)
            sub.setWordWrap(False)
            text_col.addWidget(sub)
        else:
            label = QLabel(text)
            text_col.addWidget(label)
        row.addLayout(text_col, 1)

        for name, callback in actions:
            btn = QPushButton(name)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(28)
            btn.clicked.connect(lambda _=False, cb=callback: self._run(cb))
            row.addWidget(btn)

        if closable:
            close = QPushButton("×")
            close.setObjectName("ToastClose")
            close.setCursor(Qt.PointingHandCursor)
            close.setFixedSize(24, 24)
            close.setToolTip(tr("关闭提示（笔记仍会保留）", "Dismiss (note is kept)"))
            close.clicked.connect(self.dismiss)
            row.addWidget(close, 0, Qt.AlignVCenter)

        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._effect.setOpacity(0.0)
        self.adjustSize()
        self.raise_()
        self._popup()

    def _run(self, callback):
        if self._closing:
            return
        self._dismiss(instant=True)
        try:
            callback()
        except RuntimeError:
            pass

    def _popup(self):
        pw = self.parentWidget()
        if pw is None:
            return
        max_w = max(320, pw.width() - 48)
        if self.width() > max_w:
            self.setFixedWidth(max_w)
            self.adjustSize()
        x = (pw.width() - self.width()) // 2
        y = pw.height() - self.height() - 96
        self.move(max(0, x), max(0, y))
        self.show()
        self._rise(max(0, x), max(0, y))
        self._fade(0.0, 1.0, ANIM_TOAST_IN)
        if not self._persistent:
            self._timer = QTimer(self)
            self._timer.setSingleShot(True)
            self._timer.timeout.connect(self._dismiss)
            self._timer.start(self._duration)

    def enterEvent(self, e):
        timer = getattr(self, "_timer", None)
        if timer is not None:
            timer.stop()
        super().enterEvent(e)

    def leaveEvent(self, e):
        timer = getattr(self, "_timer", None)
        if timer is not None and not self._closing:
            timer.start(1600)
        super().leaveEvent(e)

    def dismiss(self):
        """主动关闭提示；不删除笔记。"""
        self._dismiss()

    def _dismiss(self, instant: bool = False):
        if self._closing:
            return
        self._closing = True
        self._clear_parent_ref()
        timer = getattr(self, "_timer", None)
        if timer is not None:
            timer.stop()
        if instant:
            self.hide()
            self.deleteLater()
        else:
            self._fade(1.0, 0.0, ANIM_TOAST_OUT, close=True)

    def _clear_parent_ref(self):
        pw = self.parentWidget()
        if pw is not None and getattr(pw, "_toast", None) is self:
            pw._toast = None

    def _rise(self, x: int, y: int, dy: int = 10):
        """淡入时从下 10px 浮上来，和普通 Toast 保持一致的弹入反馈。"""
        anim = QPropertyAnimation(self, b"pos", self)
        anim.setDuration(ANIM_TOAST_IN)
        anim.setStartValue(QPoint(x, y + dy))
        anim.setEndValue(QPoint(x, y))
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        self._pos_anim = anim

    def _fade(self, a: float, b: float, ms: int, close: bool = False):
        anim = QPropertyAnimation(self._effect, b"opacity", self)
        anim.setDuration(ms)
        anim.setStartValue(a)
        anim.setEndValue(b)
        anim.setEasingCurve(QEasingCurve.OutQuad)
        if close:
            anim.finished.connect(self.deleteLater)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        self._anim = anim
