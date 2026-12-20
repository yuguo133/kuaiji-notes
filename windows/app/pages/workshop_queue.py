"""工坊一层 · 待加工：截图段落排队，单选进改字、多选带 1/2/3 合并。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea, QFrame, QPushButton, QDialog,
)

from ..config import (
    COLOR_TEXT, COLOR_MUTED, COLOR_TEXT_BODY, COLOR_PRIMARY, COLOR_PRIMARY_SOFT,
    COLOR_PRIMARY_PRESSED, COLOR_ON_PRIMARY, COLOR_BG, COLOR_SURFACE, COLOR_BORDER,
    PAGE_PAD, CARD_RADIUS, FONT_BODY, FONT_SMALL,
    BTN_RADIUS,
)
from .. import icons
from ..db import format_when
from ..i18n import tr, tf
from ..widgets.thumb import RoundedImage
from ..widgets.common import EmptyState
from ..widgets.action_hub import ActionHubDialog


class QueueCard(QFrame):
    open_requested = Signal(int)
    toggle_requested = Signal(int)

    def __init__(self, item: dict, parent=None):
        super().__init__(parent)
        self.item = item
        self.setObjectName("Card")
        self.setProperty("pressable", True)
        self.setMinimumHeight(72)
        self.setCursor(Qt.PointingHandCursor)
        self._selected = False

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(16)

        if item.get("image_path"):
            thumb = RoundedImage(item["image_path"], radius=12, fixed=56)
        else:
            thumb = QWidget()
            thumb.setFixedSize(56, 56)
            thumb.setStyleSheet(
                f"background:{COLOR_SURFACE}; border:1px dashed {COLOR_BORDER};"
                f" border-radius:{CARD_RADIUS}px;")
        lay.addWidget(thumb)

        mid = QVBoxLayout()
        mid.setSpacing(8)
        text = item.get("text") or ""
        first = text.splitlines()[0] if text else tr("（无文字）", "(no text)")
        if len(first) > 30:
            first = first[:30] + "…"
        t = QLabel(first)
        t.setWordWrap(False)
        t.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_BODY}px; background:transparent; border:none;")
        d = QLabel(format_when(item.get("created_at", "")))
        d.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px; background:transparent; border:none;")
        mid.addWidget(t)
        mid.addWidget(d)
        mid.addStretch(1)
        lay.addLayout(mid, 1)

        self._check = QPushButton("")
        self._check.setFixedSize(26, 26)
        self._check.setCursor(Qt.PointingHandCursor)
        self._check.clicked.connect(lambda: self.toggle_requested.emit(self.item["id"]))
        lay.addWidget(self._check, 0, Qt.AlignVCenter)
        self._style_check()

    def _style_check(self):
        if self._selected:
            self._check.setStyleSheet(
                f"QPushButton {{ background:{COLOR_PRIMARY}; color:{COLOR_ON_PRIMARY};"
                f" border:none; border-radius:{BTN_RADIUS}px; padding:0;"
                f" font-size:12px; font-weight:700; }}"
                f"QPushButton:hover {{ background:{COLOR_PRIMARY_PRESSED}; }}")
        else:
            self._check.setStyleSheet(
                f"QPushButton {{ background:{COLOR_BG}; border:1px solid {COLOR_BORDER};"
                f" border-radius:{BTN_RADIUS}px; }}"
                f"QPushButton:hover {{ border-color:{COLOR_PRIMARY};"
                f" background:{COLOR_SURFACE}; }}"
                f"QPushButton:pressed {{ background:{COLOR_PRIMARY_SOFT}; }}"
                f"QPushButton:disabled {{ border-color:{COLOR_BORDER};"
                f" background:{COLOR_SURFACE}; }}")

    def set_selected(self, selected: bool, order: int = 0):
        self._selected = selected
        if selected:
            self.setStyleSheet(
                f"QFrame#Card {{ background:{COLOR_BG};"
                f"border:1px solid {COLOR_PRIMARY};"
                f" border-radius:{CARD_RADIUS}px; }}")
            self._check.setText(str(order))
        else:
            self.setStyleSheet("")
            self._check.setText("")
        self._style_check()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.open_requested.emit(self.item["id"])
        super().mousePressEvent(e)


class WorkshopQueuePage(QWidget):
    open_item = Signal(int)
    merge_items = Signal(list)
    make_flashcard = Signal(int)

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        self._cards: dict[int, QueueCard] = {}
        self._selected: list[int] = []
        self._build()
        self.reload()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        hint = QLabel(tr("点条目直接改字；点右侧圆点多选，按顺序合并",
                         "Tap an item to edit; tap circles to multi-select and merge"))
        hint.setAlignment(Qt.AlignCenter)
        hint.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px; background:transparent;"
            "border:none; padding:8px 16px;")
        root.addWidget(hint)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        c = QWidget()
        content = QVBoxLayout(c)
        content.setContentsMargins(PAGE_PAD, 0, PAGE_PAD, PAGE_PAD)
        content.setSpacing(12)
        self._list = QVBoxLayout()
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(12)
        content.addLayout(self._list)
        content.addStretch(1)

        self._empty = EmptyState(
            icons.TOOL_LINE,
            tr("暂无待加工段落。截图后选择「送工坊」即可在此排队。",
               "Nothing to process yet. Send screenshots here from the capture dialog."))
        content.addWidget(self._empty)
        content.addStretch(1)
        self._scroll.setWidget(c)
        root.addWidget(self._scroll, 1)

        self._bar = QFrame()
        self._bar.setObjectName("Bar")
        self._bar.setFixedHeight(64)
        self._bar.setStyleSheet(
            f"QFrame#Bar {{ background:{COLOR_BG};"
            f" border-top:1px solid {COLOR_BORDER}; }}")
        bl = QHBoxLayout(self._bar)
        bl.setContentsMargins(PAGE_PAD, 8, PAGE_PAD, 8)
        self._bar_label = QLabel(tf("已选 {n} 条", "{n} selected", n=0))
        self._bar_label.setStyleSheet(
            f"color:{COLOR_TEXT_BODY}; font-size:{FONT_BODY}px;"
            "background:transparent; border:none;")
        bl.addWidget(self._bar_label)
        bl.addStretch(1)
        # 旧的平铺按钮保留为隐藏状态代理；底栏只留「取消选择」+「整理已选（N）」二级入口。
        self._flash_btn = QPushButton(tr("生成闪卡", "Make flashcard"), self)
        self._flash_btn.setObjectName("Ghost")
        self._flash_btn.clicked.connect(self._make_flashcard)
        self._flash_btn.hide()
        self._merge_btn = QPushButton(tr("合并成一篇", "Merge into one"), self)
        self._merge_btn.clicked.connect(lambda: self.merge_items.emit(list(self._selected)))
        self._merge_btn.hide()
        self._cancel_sel_btn = QPushButton(tr("取消选择", "Cancel selection"))
        self._cancel_sel_btn.setObjectName("Ghost")
        self._cancel_sel_btn.setCursor(Qt.PointingHandCursor)
        self._cancel_sel_btn.setMinimumHeight(40)
        self._cancel_sel_btn.clicked.connect(self._clear_selection)
        bl.addWidget(self._cancel_sel_btn)
        self._organize_btn = QPushButton(tr("整理已选（0）", "Organize (0)"))
        self._organize_btn.setCursor(Qt.PointingHandCursor)
        self._organize_btn.setMinimumWidth(140)
        self._organize_btn.setMinimumHeight(40)
        self._organize_btn.clicked.connect(self._open_organize_dialog)
        bl.addWidget(self._organize_btn)
        self._bar.setVisible(False)
        root.addWidget(self._bar)

    def reload(self):
        self._selected = []
        self._cards = {}
        while self._list.count():
            it = self._list.takeAt(0)
            w = it.widget()
            if w:
                w.deleteLater()
        items = self._db.list_queue()
        for item in items:
            card = QueueCard(item)
            card.open_requested.connect(self._on_row_click)
            card.toggle_requested.connect(self._toggle)
            self._cards[item["id"]] = card
            self._list.addWidget(card)
        self._empty.setVisible(not items)
        self._refresh()

    def _on_row_click(self, item_id: int):
        # 已有选择时，行点击参与多选；否则直接进入改字
        if self._selected:
            self._toggle(item_id)
        else:
            self.open_item.emit(item_id)

    def _toggle(self, item_id: int):
        if item_id in self._selected:
            self._selected.remove(item_id)
        else:
            self._selected.append(item_id)
        self._refresh()

    def _refresh(self):
        for iid, card in self._cards.items():
            if iid in self._selected:
                card.set_selected(True, self._selected.index(iid) + 1)
            else:
                card.set_selected(False)
        n = len(self._selected)
        self._bar_label.setText(tf("已选 {n} 条", "{n} selected", n=n))
        self._merge_btn.setEnabled(n >= 2)
        self._merge_btn.setText(
            tf("合并成一篇（{n}）", "Merge ({n})", n=n) if n >= 2
            else tr("合并成一篇", "Merge into one"))
        self._flash_btn.setEnabled(n == 1)
        self._flash_btn.setVisible(False)
        self._merge_btn.setVisible(False)
        self._organize_btn.setText(tf("整理已选（{n}）", "Organize ({n})", n=n))
        self._organize_btn.setToolTip(tr(
            "点开选择：合并成一篇（至少 2 条）或生成复习闪卡（1 条）",
            "Choose: merge into one (2+) or make a flashcard (1)"))
        self._bar.setVisible(n >= 1)

    def _clear_selection(self):
        self._selected = []
        self._refresh()

    def _open_organize_dialog(self):
        """底栏「整理已选」→ 二级面板：按选中条数启用合并 / 闪卡。"""
        n = len(self._selected)
        if n <= 0:
            return
        dlg = ActionHubDialog(
            tr("整理已选", "Organize selected"),
            tf("当前选了 {n} 条待加工段落，先选整理方式，再进入下一步。",
               "{n} queued item(s) selected — pick what to do next.", n=n),
            parent=self.window(),
        )
        dlg.add_section(tr("整理成笔记", "Into a note"), [
            {"key": "merge", "title": tr("合并成一篇", "Merge into one"),
             "badge": tf("{n} 条", "{n} items", n=n), "enabled": n >= 2,
             "subtitle": (tr("把选中的段落按顺序合成一篇笔记，下一步进入整理编辑",
                             "Combine the selected items in order into one note")
                          if n >= 2 else
                          tr("至少选 2 条才能合并；现在只有 1 条，可以直接打开单条加工",
                             "Select at least 2 items to merge; with 1 item, open it directly"))},
        ])
        dlg.add_section(tr("转成复习闪卡", "Into flashcards"), [
            {"key": "flash", "title": tr("生成闪卡", "Make flashcard"),
             "badge": "闪卡 / Flashcard", "enabled": n == 1,
             "subtitle": (tr("把选中的这一条转成一张正反面复习闪卡",
                             "Turn this selected item into a review flashcard")
                          if n == 1 else
                          tr("闪卡一次只能选 1 条；现在选了多条，请先取消多选再单选",
                             "Flashcards take exactly 1 item; deselect others first"))},
        ])
        dlg.finalize(footer_hint=tr("不可用的选项是因为当前选中条数不匹配。",
                                    "Unavailable options don't match the number of selected items."))
        if dlg.exec() != QDialog.Accepted or not dlg.picked:
            return
        if dlg.picked == "merge" and len(self._selected) >= 2:
            self.merge_items.emit(list(self._selected))
        elif dlg.picked == "flash" and len(self._selected) == 1:
            self._make_flashcard()

    def _make_flashcard(self):
        if len(self._selected) == 1:
            self.make_flashcard.emit(self._selected[0])
