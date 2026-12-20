"""贴图钉屏：独立无边框置顶浮窗（不进入三层结构）。

- 默认显示原图，可切换为识别文字
- 拖动移动、右下角缩放、透明度循环、鼠标穿透
- 由 PinManager 统一管理，支持「一键关闭全部贴图」，退出时全部关闭
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QPoint, QRectF, Signal, QObject
from PySide6.QtGui import (
    QPixmap, QPainter, QColor, QPen, QPainterPath, QGuiApplication, QCursor,
)
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QHBoxLayout, QTextBrowser,
    QSizeGrip, QGraphicsDropShadowEffect, QApplication,
)

from .config import COLOR_BORDER, COLOR_TEXT, COLOR_MUTED, COLOR_SURFACE
from .i18n import tr

SHADOW_PAD = 14          # 浮窗四周给投影留的空隙
RADIUS = 12
OPACITY_STEPS = [1.0, 0.85, 0.7, 0.55, 0.4]


class _PinCanvas(QWidget):
    """等比完整显示原图（不裁切），圆角裁剪。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pix = QPixmap()
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_pixmap(self, pix: QPixmap):
        self._pix = pix
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), RADIUS - 1, RADIUS - 1)
        p.setClipPath(path)
        if self._pix.isNull():
            p.fillPath(path, QColor(COLOR_SURFACE))
        else:
            scaled = self._pix.scaled(
                self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            p.fillPath(path, QColor("#FFFFFF"))
            p.drawPixmap(x, y, scaled)
        p.end()


class PinWindow(QWidget):
    """单张贴图：始终置顶，不抢焦点；关闭时通知管理器。"""

    closed = Signal(object)

    def __init__(self, pixmap: QPixmap, text: str = "", parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip(tr("拖动移动 · 右下角缩放 · 双击切换文字/图片",
                           "Drag to move · resize at corner · double-click to toggle text"))

        self._pix = pixmap
        self._text_content = (text or "").strip()
        self._text_mode = False
        self._through = False
        self._opacity_idx = 0
        self._press_global: QPoint | None = None
        self._press_pos: QPoint | None = None

        self._card = QFrame(self)
        self._card.setObjectName("PinCard")
        self._card.setStyleSheet(
            f"QFrame#PinCard {{ background:{COLOR_CARD}; border:1px solid {COLOR_BORDER};"
            f" border-radius:{RADIUS}px; }}")
        shadow = QGraphicsDropShadowEffect(self._card)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(0, 0, 0, 46))
        self._card.setGraphicsEffect(shadow)

        self._canvas = _PinCanvas(self._card)
        self._canvas.set_pixmap(pixmap)

        self._text = QTextBrowser(self._card)
        self._text.setReadOnly(True)
        self._text.setFrameShape(QFrame.NoFrame)
        self._text.setStyleSheet(
            f"QTextBrowser {{ background:transparent; border:none;"
            f" color:{COLOR_TEXT}; font-size:14px; }}")
        self._text.document().setDocumentMargin(8)
        self._text.setPlainText(
            self._text_content or tr("这条笔记没有文字", "No text in this note"))
        self._text.setVisible(False)

        self._grip = QSizeGrip(self)
        self._grip.setFixedSize(20, 20)

        self._toolbar = QFrame(self._card)
        self._toolbar.setStyleSheet(
            "QFrame#PinTools { background: rgba(9,13,17,222); border-radius:12px; border:1px solid rgba(72,216,230,100); }"
            "QLabel#PinHint { color: rgba(255,255,255,190); font-size:11px; }")
        self._toolbar.setObjectName("PinTools")
        tl = QHBoxLayout(self._toolbar)
        tl.setContentsMargins(6, 4, 6, 4)
        tl.setSpacing(2)
        self._mode_btn = self._tool_button(tr("文字", "Text"), self._toggle_mode)
        self._opacity_btn = self._tool_button("100%", self._cycle_opacity)
        self._through_btn = self._tool_button(tr("穿透", "Click-through"),
                                              self._enable_through)
        self._close_btn = self._tool_button("×", self.close_pin)
        for b in (self._mode_btn, self._opacity_btn,
                  self._through_btn, self._close_btn):
            tl.addWidget(b)

        w, h = self._image_window_size()
        self.resize(w, h)
        self._toolbar.adjustSize()

    @staticmethod
    def _tool_button(text: str, slot) -> QPushButton:
        b = QPushButton(text)
        b.setCursor(Qt.PointingHandCursor)
        b.setFixedHeight(24)
        b.setStyleSheet(
            "QPushButton { background:transparent; color:white; border:none;"
            " border-radius:8px; padding:2px 8px; font-size:12px; }"
            "QPushButton:hover { background: rgba(255,255,255,42); }"
            "QPushButton:pressed { background: rgba(255,255,255,64); }")
        b.clicked.connect(lambda _=False: slot())
        return b

    # ---------- 尺寸 / 布局 ----------
    def _image_window_size(self) -> tuple[int, int]:
        pw = max(1, self._pix.width())
        ph = max(1, self._pix.height())
        scale = min(1.0, 760 / pw, 600 / ph)
        w = max(180, int(pw * scale))
        h = max(120, int(ph * scale))
        return w + SHADOW_PAD * 2, h + SHADOW_PAD * 2

    def resizeEvent(self, e):
        super().resizeEvent(e)
        card = self.rect().adjusted(SHADOW_PAD, SHADOW_PAD, -SHADOW_PAD, -SHADOW_PAD)
        self._card.setGeometry(card)
        inner = self._card.rect().adjusted(1, 1, -1, -1)
        self._canvas.setGeometry(inner)
        self._text.setGeometry(inner.adjusted(12, 36, -12, -12))
        self._grip.move(card.right() - 18, card.bottom() - 18)
        self._toolbar.adjustSize()
        self._toolbar.move(
            self._card.width() - self._toolbar.width() - 8, 8)
        self._toolbar.raise_()

    # ---------- 交互 ----------
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press_global = e.globalPosition().toPoint()
            self._press_pos = self.pos()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._press_global is None:
            return
        delta = e.globalPosition().toPoint() - self._press_global
        self.move(self._press_pos + delta)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._press_global = None
            self._press_pos = None
            self.setCursor(Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._toggle_mode()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.close_pin()

    # ---------- 工具条动作 ----------
    def _toggle_mode(self):
        self._text_mode = not self._text_mode
        self._canvas.setVisible(not self._text_mode)
        self._text.setVisible(self._text_mode)
        if self._text_mode:
            self._mode_btn.setText(tr("图片", "Image"))
            if self.width() < 420 or self.height() < 300:
                self.resize(max(self.width(), 420), max(self.height(), 300))
        else:
            self._mode_btn.setText(tr("文字", "Text"))
            self.resize(*self._image_window_size())

    def _cycle_opacity(self):
        self._opacity_idx = (self._opacity_idx + 1) % len(OPACITY_STEPS)
        v = OPACITY_STEPS[self._opacity_idx]
        self.setWindowOpacity(v)
        self._opacity_btn.setText(f"{int(v * 100)}%")

    def _enable_through(self):
        self._through = True
        self._toolbar.hide()
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setWindowFlag(Qt.WindowTransparentForInput, True)
        self.show()
        PinManager.instance().changed.emit()

    def close_pin(self):
        self.close()

    def closeEvent(self, e):
        self.closed.emit(self)
        super().closeEvent(e)


class PinManager(QObject):
    """全局贴图管理：统一创建、计数、一键关闭、退出清理。"""

    changed = Signal()

    _instance: "PinManager | None" = None

    @classmethod
    def instance(cls) -> "PinManager":
        if cls._instance is None:
            cls._instance = PinManager()
        return cls._instance

    def __init__(self):
        super().__init__()
        self._pins: list[PinWindow] = []
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.close_all)

    def count(self) -> int:
        return len(self._pins)

    def pin_file(self, path: str | None, text: str = "") -> PinWindow | None:
        pix = QPixmap(path) if path else QPixmap()
        if pix.isNull():
            return None
        return self.pin_pixmap(pix, text)

    def pin_pixmap(self, pixmap: QPixmap, text: str = "") -> PinWindow | None:
        if pixmap is None or pixmap.isNull():
            return None
        win = PinWindow(pixmap, text)
        win.closed.connect(self._remove)
        screen = (QGuiApplication.screenAt(QCursor.pos())
                  or QGuiApplication.primaryScreen())
        geo = screen.availableGeometry()
        offset = 24 * (len(self._pins) % 6)
        x = geo.left() + (geo.width() - win.width()) // 2 + offset
        y = geo.top() + max(40, (geo.height() - win.height()) // 3) + offset
        win.move(max(geo.left(), x), max(geo.top(), y))
        win.show()
        win.raise_()
        self._pins.append(win)
        self.changed.emit()
        return win

    def _remove(self, win):
        if win in self._pins:
            self._pins.remove(win)
            self.changed.emit()

    def close_all(self):
        for win in list(self._pins):
            try:
                win.close()
            except RuntimeError:
                pass
        self._pins.clear()
        self.changed.emit()
