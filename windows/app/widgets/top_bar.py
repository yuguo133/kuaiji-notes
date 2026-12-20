"""顶栏：左侧当前层名称，右上设置齿轮。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QPropertyAnimation, QEasingCurve
from PySide6.QtWidgets import (
    QWidget, QHBoxLayout, QLabel, QPushButton, QGraphicsOpacityEffect, QFrame,
)

from ..config import (
    TOP_BAR_H, COLOR_TEXT, COLOR_MUTED, COLOR_PRIMARY, FONT_EN_LABEL_LARGE,
    system_animations_enabled,
)
from ..i18n import tr
from .. import icons
from .common import IconButton, EnLabel
from .motion import _stop_quietly

# 当前层 -> 英文装饰标签（找不到映射时不显示，避免生造翻译）
_LAYER_EN = {
    "记笔记": "NOTES",
    "笔记工坊": "WORKSHOP",
    "笔记库": "LIBRARY",
    "设置": "SETTINGS",
    "笔记详情": "NOTE DETAIL",
    "编辑笔记": "EDIT NOTE",
    "改字": "EDIT TEXT",
    "闪卡复习": "FLASHCARDS",
    "合并整理": "MERGE",
    "定型": "FINALIZE",
}


class TopBar(QWidget):
    settings_clicked = Signal()
    back_clicked = Signal()
    close_pins_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TopBar")
        self.setFixedHeight(TOP_BAR_H)
        self._layer_name = QLabel(tr("记笔记", "Notes"))
        self._layer_name.setObjectName("LayerName")
        self._layer_en = EnLabel("", FONT_EN_LABEL_LARGE)
        self._layer_en.setAlignment(Qt.AlignVCenter)
        self._layer_en.setVisible(False)
        name_row = QHBoxLayout()
        name_row.setContentsMargins(0, 0, 0, 0)
        name_row.setSpacing(8)
        name_row.addWidget(self._layer_name)
        name_row.addWidget(self._layer_en, 0, Qt.AlignVCenter)
        self._back_btn = IconButton(icons.BACK, 22, COLOR_MUTED,
                                    tooltip=tr("返回（Esc）", "Back (Esc)"))
        self._back_btn.setVisible(False)
        self._back_btn.clicked.connect(self.back_clicked)
        self._gear = IconButton(icons.GEAR, 24, COLOR_MUTED,
                                tooltip=tr("设置", "Settings"))
        self._gear.clicked.connect(self.settings_clicked)
        self._pins_btn = QPushButton(tr("关闭贴图", "Close pins"))
        self._pins_btn.setObjectName("Ghost")
        self._pins_btn.setCursor(Qt.PointingHandCursor)
        self._pins_btn.setFixedHeight(32)
        self._pins_btn.setVisible(False)
        self._pins_btn.setToolTip(tr("一键关闭全部贴图", "Close all pinned images"))
        self._pins_btn.clicked.connect(self.close_pins_clicked.emit)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(20, 0, 12, 0)
        lay.setSpacing(8)
        # 层名左侧的 3×16 青色竖标：像仪表盘上的当前档位刻线
        accent = QFrame()
        accent.setObjectName("LayerAccent")
        accent.setFixedSize(3, 16)
        accent.setStyleSheet(
            f"QFrame#LayerAccent {{ background:{COLOR_PRIMARY}; border:none; }}")
        lay.addWidget(self._back_btn)
        lay.addWidget(accent, 0, Qt.AlignVCenter)
        lay.addLayout(name_row)
        lay.addStretch(1)
        lay.addWidget(self._pins_btn)
        lay.addWidget(self._gear)
        self.set_layer_name(tr("记笔记", "Notes"))

    def show_pins(self, count: int):
        self._pins_btn.setVisible(count > 0)
        if count > 0:
            self._pins_btn.setText(tr(f"关闭贴图 · {count}", f"Close pins · {count}"))

    def set_layer_name(self, name: str):
        changed = name != self._layer_name.text()
        self._layer_name.setText(name)
        en = _LAYER_EN.get(name, "")
        self._layer_en.setText(en)
        self._layer_en.setVisible(bool(en))
        if changed:
            self._swap_in()

    def _swap_in(self):
        """层名换字时轻轻一淡，避免标题"硬跳"。"""
        if not system_animations_enabled():
            return
        try:
            _stop_quietly(getattr(self, "_name_anim", None))
            effect = QGraphicsOpacityEffect(self._layer_name)
            effect.setOpacity(0.25)
            self._layer_name.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b"opacity", self._layer_name)
            anim.setDuration(180)
            anim.setStartValue(0.25)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.OutCubic)

            def _done():
                try:
                    self._layer_name.setGraphicsEffect(None)
                except RuntimeError:
                    pass

            anim.finished.connect(_done)
            anim.start(QPropertyAnimation.DeleteWhenStopped)
            self._name_anim = anim
        except RuntimeError:
            pass

    def show_back(self, show: bool):
        self._back_btn.setVisible(show)
