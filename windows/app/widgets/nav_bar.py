"""底部三键导航：记笔记 / 笔记工坊 / 笔记库。

当前层：蓝色线条图标 + 加粗蓝字；未选中：灰色线条图标 + 常规字重。
切换时图标轻轻压扁回弹（约 0.3s），底下的蓝色短横线滑到新位置。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QRectF, QPropertyAnimation, QEasingCurve, QPoint
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QLabel, QPushButton

from ..config import (
    BOTTOM_NAV_H, NAV_ICON_SIZE, COLOR_PRIMARY, COLOR_MUTED, FONT_EN_LABEL,
    ANIM_PAGE, system_animations_enabled,
)
from .. import icons
from ..i18n import tr, language
from .common import JellyIconLabel, EnLabel


NAV_ITEMS = [
    {"key": "notes", "zh": "记笔记", "en": "Notes", "label_en": "NOTE",
     "line": icons.PEN_LINE},
    {"key": "workshop", "zh": "笔记工坊", "en": "Workshop", "label_en": "WORKSHOP",
     "line": icons.TOOL_LINE},
    {"key": "library", "zh": "笔记库", "en": "Library", "label_en": "LIBRARY",
     "line": icons.SHELF_LINE},
]


class _NavIndicator(QWidget):
    """当前层的指示短横线：贴住导航上边框的 2px 直角青色短线，切换时滑动到位。"""

    W, H = 30, 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setFixedSize(self.W, self.H)
        self._anim = None

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(Qt.NoPen)
        c = QColor(COLOR_PRIMARY)
        p.setBrush(c)
        p.drawRect(self.rect())
        p.end()

    def move_to(self, x: int, animate: bool = True):
        target = QPoint(int(x), 0)
        if not animate or not system_animations_enabled() or not self.isVisible():
            self.move(target)
            return
        anim = QPropertyAnimation(self, b"pos", self)
        anim.setDuration(max(140, ANIM_PAGE - 20))
        anim.setStartValue(self.pos())
        anim.setEndValue(target)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        self._anim = anim


class BottomNavBar(QWidget):
    layer_changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("BottomNav")
        self.setFixedHeight(BOTTOM_NAV_H)
        self._active = 0
        self._buttons = []

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        for i, item in enumerate(NAV_ITEMS):
            cell = QPushButton()
            cell.setObjectName("NavBtn")
            cell.setFixedHeight(BOTTOM_NAV_H)
            cell.setCursor(Qt.PointingHandCursor)
            cell.clicked.connect(lambda _, idx=i: self.set_active(idx))
            v = QVBoxLayout(cell)
            v.setContentsMargins(0, 4, 0, 4)
            v.setSpacing(1)
            v.setAlignment(Qt.AlignCenter)
            icon = JellyIconLabel(item["line"], NAV_ICON_SIZE, COLOR_MUTED)
            icon.setAlignment(Qt.AlignCenter)
            label = QLabel(tr(item["zh"], item["en"]))
            label.setObjectName("NavText")
            label.setProperty("active", "false")
            label.setAlignment(Qt.AlignCenter)
            label.setAttribute(Qt.WA_StyledBackground, False)
            en_label = EnLabel(item["label_en"], FONT_EN_LABEL)
            en_label.setAlignment(Qt.AlignCenter)
            en_label.setVisible(language() != "en")
            v.addWidget(icon, 0, Qt.AlignCenter)
            v.addWidget(label, 0, Qt.AlignCenter)
            v.addWidget(en_label, 0, Qt.AlignCenter)
            root.addWidget(cell, 1)
            self._buttons.append({"cell": cell, "icon": icon, "label": label,
                                  "en": en_label, "item": item})

        self._ind = _NavIndicator(self)
        self.set_active(0, animate=False)

    def _place_indicator(self, animate: bool = True):
        ind = getattr(self, "_ind", None)
        n = len(getattr(self, "_buttons", []))
        if ind is None or not n:
            return
        # 三格等宽（stretch 都是 1、间距 0），直接按比例算中心点，
        # 不读 cell.geometry() —— 布局还没激活时那里是旧值，指示条会先跳错位置再跳回来。
        x = int((self._active + 0.5) * self.width() / n) - ind.W // 2
        ind.move_to(x, animate=animate)
        ind.show()
        ind.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_indicator(animate=False)

    def set_active(self, idx: int, animate: bool = True):
        if idx < 0 or idx >= len(self._buttons):
            return
        prev = self._active
        self._active = idx
        for i, b in enumerate(self._buttons):
            item = b["item"]
            if i == idx:
                b["icon"].set_icon(item["line"], COLOR_PRIMARY)
                b["label"].setProperty("active", "true")
                b["label"].setStyleSheet(b["label"].styleSheet())  # 刷新
                b["label"].setStyleSheet("")  # 触发重新 polish
                b["label"].style().unpolish(b["label"])
                b["label"].style().polish(b["label"])
                if animate and i != prev:
                    b["icon"].squash()
            else:
                b["icon"].set_icon(item["line"], COLOR_MUTED)
                b["label"].setProperty("active", "false")
                b["label"].style().unpolish(b["label"])
                b["label"].style().polish(b["label"])
        if animate and idx != prev:
            self._place_indicator(animate=True)
            self.layer_changed.emit(idx)
        else:
            self._place_indicator(animate=False)
