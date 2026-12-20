"""工坊三层 · 定型：从底部滑上的面板，只做收尾。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QFrame,
    QSizePolicy,
)

from ..config import (
    COLOR_TEXT, COLOR_MUTED, COLOR_TEXT_BODY, COLOR_PRIMARY, COLOR_ON_PRIMARY, COLOR_PRIMARY_SOFT,
    COLOR_PRIMARY_HOVER, COLOR_PRIMARY_PRESSED, COLOR_SURFACE, COLOR_SURFACE_DEEP,
    COLOR_BORDER, COLOR_BG, SPACE_S, SPACE_M, PAGE_PAD, DIALOG_RADIUS, BTN_RADIUS,
    FONT_TITLE, FONT_BODY, FONT_SMALL,
)
from .. import icons
from ..i18n import tr
from ..widgets.common import FlowLayout, IconButton


class WorkshopFinalizeSheet(QFrame):
    back_to_edit = Signal()
    saved = Signal(dict)   # {"title","tags","keep_image","body","image"}

    def __init__(self, parent=None):
        super().__init__(parent)
        self._selected_tags: list[str] = []
        self._all_tags: list[str] = []
        self._keep_image = True
        self._body = ""
        self._image_path: str | None = None
        self._build()

    def prepare(self, body: str, image_path: str | None = None,
                tags: list[str] | None = None, *, title: str = "",
                selected_tags: list[str] | None = None,
                save_text: str | None = None):
        self._body = body
        self._image_path = image_path
        self._keep_image = bool(image_path)
        self._all_tags = list(dict.fromkeys(tags or []))
        self._title.setText(title or "")
        self._selected_tags = list(selected_tags or [])
        self._save_btn.setText(save_text or tr("存入笔记库", "Save to library"))
        self._img_block.setVisible(bool(image_path))
        self._refresh_chips()
        self._refresh_image_toggle()

    def _build(self):
        self.setObjectName("Sheet")
        self.setStyleSheet(
            f"QFrame#Sheet {{ background:{COLOR_BG};"
            f" border-top:1px solid {COLOR_BORDER};"
            f" border-top-left-radius:{DIALOG_RADIUS}px;"
            f" border-top-right-radius:{DIALOG_RADIUS}px; }}")
        root = QVBoxLayout(self)
        root.setContentsMargins(PAGE_PAD, SPACE_M, PAGE_PAD, PAGE_PAD)
        root.setSpacing(SPACE_M)

        # 把手
        handle = QFrame(); handle.setFixedSize(40, 4)
        handle.setStyleSheet(f"background:{COLOR_BORDER}; border-radius:2px;")
        hrow = QHBoxLayout(); hrow.addStretch(1); hrow.addWidget(handle); hrow.addStretch(1)
        root.addLayout(hrow)

        head = QHBoxLayout()
        back = IconButton(icons.BACK, 20, COLOR_MUTED)
        back.setToolTip(tr("返回改字", "Back to edit"))
        back.clicked.connect(self.back_to_edit.emit)
        title = QLabel(tr("定型", "Finalize")); title.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_TITLE}px; font-weight:700; background:transparent; border:none;")
        head.addWidget(back); head.addWidget(title); head.addStretch(1)
        root.addLayout(head)

        # 标题
        root.addWidget(self._section_label(tr("标题", "Title")))
        self._title = QLineEdit(); self._title.setPlaceholderText(
            tr("给这篇起个名字（可不填）", "Name this note (optional)"))
        root.addWidget(self._title)

        # 标签
        root.addWidget(self._section_label(tr("标签（可选）", "Tags (optional)")))
        self._chips_host = QWidget()
        self._chips_host.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        self._chips_flow = FlowLayout(self._chips_host, spacing=8)
        self._new_tag = QLineEdit(); self._new_tag.setPlaceholderText(
            tr("新建标签，回车添加", "New tag, press Enter"))
        self._new_tag.setMinimumHeight(40)
        self._new_tag.returnPressed.connect(self._add_tag)
        wrap = QVBoxLayout(); wrap.setSpacing(8)
        wrap.addWidget(self._chips_host)
        wrap.addWidget(self._new_tag)
        root.addLayout(wrap)
        self._refresh_chips()

        # 原图去留（没有原图时整块隐藏）
        self._img_block = QWidget()
        block = QVBoxLayout(self._img_block)
        block.setContentsMargins(0, 0, 0, 0); block.setSpacing(8)
        block.addWidget(self._section_label(tr("原图", "Original image")))
        self._img_row = QHBoxLayout(); self._img_row.setSpacing(8)
        self._keep_btn = QPushButton(tr("保留原图", "Keep image")); self._keep_btn.setObjectName("Soft")
        self._remove_btn = QPushButton(tr("去掉原图", "Remove image")); self._remove_btn.setObjectName("Ghost")
        for b in (self._keep_btn, self._remove_btn):
            b.setCursor(Qt.PointingHandCursor); b.setMinimumHeight(40)
        self._keep_btn.clicked.connect(lambda: self._set_keep(True))
        self._remove_btn.clicked.connect(lambda: self._set_keep(False))
        self._img_row.addWidget(self._keep_btn); self._img_row.addWidget(self._remove_btn)
        self._img_row.addStretch(1)
        block.addLayout(self._img_row)
        root.addWidget(self._img_block)
        self._refresh_image_toggle()

        root.addStretch(1)
        self._save_btn = QPushButton(tr("存入笔记库", "Save to library"))
        self._save_btn.setCursor(Qt.PointingHandCursor); self._save_btn.setMinimumHeight(48)
        self._save_btn.clicked.connect(self._on_save)
        root.addWidget(self._save_btn)

    def _section_label(self, text):
        l = QLabel(text)
        l.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px; background:transparent;"
            " border:none; padding-top:8px;")
        return l

    def _refresh_chips(self):
        while self._chips_flow.count():
            it = self._chips_flow.takeAt(0); w = it.widget()
            if w: w.deleteLater()
        for tag in self._all_tags:
            active = tag in self._selected_tags
            chip = QPushButton(tag); chip.setObjectName("Chip")
            chip.setProperty("active", "true" if active else "false")
            chip.setCursor(Qt.PointingHandCursor)
            chip.clicked.connect(lambda _, t=tag: self._toggle_tag(t))
            chip.style().unpolish(chip); chip.style().polish(chip)
            self._chips_flow.addWidget(chip)

    def _toggle_tag(self, tag):
        if tag in self._selected_tags:
            self._selected_tags.remove(tag)
        else:
            self._selected_tags.append(tag)
        self._refresh_chips()

    def _add_tag(self):
        t = self._new_tag.text().strip()
        if t:
            if t not in self._all_tags:
                self._all_tags.append(t)
            if t not in self._selected_tags:
                self._selected_tags.append(t)
        self._new_tag.clear()
        self._refresh_chips()

    def _set_keep(self, keep: bool):
        self._keep_image = keep
        self._refresh_image_toggle()

    def _refresh_image_toggle(self):
        on = f"""
            QPushButton {{ background:{COLOR_PRIMARY}; color:{COLOR_ON_PRIMARY}; border:none;
                           border-radius:{BTN_RADIUS}px; padding:8px 16px;
                           font-weight:600; }}
            QPushButton:hover {{ background:{COLOR_PRIMARY_HOVER}; }}
            QPushButton:pressed {{ background:{COLOR_PRIMARY_PRESSED}; }}
            QPushButton:disabled {{ background:{COLOR_SURFACE_DEEP};
                                    color:{COLOR_MUTED}; }}
        """
        off = f"""
            QPushButton {{ background:{COLOR_BG}; color:{COLOR_TEXT_BODY};
                           border:1px solid {COLOR_BORDER};
                           border-radius:{BTN_RADIUS}px; padding:8px 16px; }}
            QPushButton:hover {{ background:{COLOR_SURFACE}; }}
            QPushButton:pressed {{ background:{COLOR_SURFACE_DEEP}; }}
            QPushButton:disabled {{ background:{COLOR_SURFACE};
                                    color:{COLOR_MUTED}; }}
        """
        self._keep_btn.setStyleSheet(on if self._keep_image else off)
        self._remove_btn.setStyleSheet(off if self._keep_image else on)

    def _on_save(self):
        self.saved.emit({
            "title": self._title.text().strip(),
            "tags": list(self._selected_tags),
            "keep_image": self._keep_image,
            "body": self._body,
            "image_path": self._image_path if self._keep_image else None,
        })
