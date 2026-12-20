"""记笔记 · 文字标注与排版弹窗（电脑版）。

三件小工具：
- 画重点 / 荧光笔：给选中文字加彩色荧光底色，可一键去掉高亮；
- 彩色笔：把选中文字改成红 / 蓝 / 绿 / 紫 / 橙 / 黑色，像换不同颜色的笔；
- 文字样式：调字号、字体、加粗、斜体、下划线、删除线，也可清除所选格式。
全部先要求用户在正文里选中文字，再从小工具打开。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFrame, QGraphicsDropShadowEffect,
    QGridLayout, QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from ..config import (
    COLOR_BG, COLOR_SURFACE, COLOR_TEXT, COLOR_MUTED, COLOR_PRIMARY,
    COLOR_PRIMARY_HOVER, COLOR_BORDER, COLOR_BORDER_HOVER, COLOR_HAIRLINE,
    COLOR_DANGER, COLOR_DANGER_SOFT,
    DIALOG_RADIUS, SHADOW_BLUR, SHADOW_OFFSET_X, SHADOW_OFFSET_Y, SHADOW_ALPHA,
    FONT_TITLE, FONT_BODY, FONT_SMALL,
)
from ..i18n import tr

HIGHLIGHT_COLORS = [
    ("黄色", "#FFF176"),
    ("绿色", "#B9F6CA"),
    ("粉色", "#FFCDD2"),
    ("蓝色", "#B3E5FC"),
    ("紫色", "#E1BEE7"),
    ("橙色", "#FFE0B2"),
]
PEN_COLORS = [
    ("红笔", "#D94841"),
    ("蓝笔", "#1A5FE8"),
    ("绿笔", "#1E9E62"),
    ("紫笔", "#7B5CD6"),
    ("橙笔", "#E07B1A"),
    ("黑笔", "#1F2937"),
]
FONT_FAMILIES = [
    (tr("跟随正文", "Default"), ""),
    (tr("微软雅黑", "Microsoft YaHei"), "Microsoft YaHei"),
    (tr("宋体", "SimSun"), "SimSun"),
    (tr("黑体", "SimHei"), "SimHei"),
    (tr("楷体", "KaiTi"), "KaiTi"),
    (tr("等线", "DengXian"), "DengXian"),
]


def _snippet(text: str, limit: int = 26) -> str:
    one = " ".join((text or "").split())
    return one if len(one) <= limit else one[:limit] + "…"


class _BaseStyleDialog(QDialog):
    def __init__(self, title: str, subtitle: str, parent=None, width: int = 520):
        super().__init__(parent)
        self._prev_focus = QApplication.focusWidget()
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setFixedWidth(width)
        # 新弹窗统一圆角柔化：用带 ID 的选择器，避免被全局 QPushButton 的小圆角盖掉
        self.setStyleSheet(f"""
            QPushButton#SoftBtn {{
                background:{COLOR_SURFACE}; color:{COLOR_TEXT};
                border:1px solid {COLOR_BORDER}; border-radius:12px;
                padding:8px 18px; font-size:{FONT_SMALL + 1}px; font-weight:600;
            }}
            QPushButton#SoftBtn:hover {{ background:{COLOR_BG}; border-color:{COLOR_BORDER_HOVER}; }}
            QPushButton#SoftBtnPrimary {{
                background:{COLOR_PRIMARY}; color:#FFFFFF; border:none; border-radius:12px;
                padding:8px 18px; font-size:{FONT_SMALL + 1}px; font-weight:600;
            }}
            QPushButton#SoftBtnPrimary:hover {{ background:{COLOR_PRIMARY_HOVER}; }}
            QPushButton#SoftChip {{
                background:transparent; color:{COLOR_TEXT};
                border:1px solid {COLOR_BORDER}; border-radius:12px;
                padding:7px 16px; font-size:{FONT_SMALL + 1}px; font-weight:500;
            }}
            QPushButton#SoftChip:hover {{ background:{COLOR_SURFACE}; border-color:{COLOR_BORDER_HOVER}; }}
            QPushButton#SoftChip[active="true"] {{
                background:{COLOR_PRIMARY}; color:#FFFFFF;
                border-color:{COLOR_PRIMARY}; font-weight:600;
            }}
        """)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        card = QFrame(self)
        card.setObjectName("Card")
        card.setStyleSheet(
            f"QFrame#Card {{ background:{COLOR_BG}; border:1px solid {COLOR_BORDER};"
            f" border-radius:{DIALOG_RADIUS + 6}px; }}")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(SHADOW_BLUR)
        shadow.setOffset(SHADOW_OFFSET_X, SHADOW_OFFSET_Y)
        shadow.setColor(QColor(0, 0, 0, SHADOW_ALPHA))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)
        self._lay = QVBoxLayout(card)
        self._lay.setContentsMargins(22, 20, 22, 18)
        self._lay.setSpacing(12)
        t = QLabel(title)
        t.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_TITLE + 1}px; font-weight:700;"
            "background:transparent; border:none;")
        self._lay.addWidget(t)
        s = QLabel(subtitle)
        s.setWordWrap(True)
        s.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px; line-height:1.5;"
            "background:transparent; border:none;")
        self._lay.addWidget(s)

    def _soft_button(self, text: str, primary: bool = False) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("SoftBtnPrimary" if primary else "SoftBtn")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(38)
        return btn

    def _footer(self, left: QWidget | None, *right: QWidget):
        row = QHBoxLayout()
        row.setSpacing(8)
        if left is not None:
            row.addWidget(left)
        row.addStretch(1)
        for w in right:
            row.addWidget(w)
        self._lay.addLayout(row)

    def done(self, result):
        prev = getattr(self, "_prev_focus", None)
        super().done(result)
        if prev is not None:
            try:
                from PySide6.QtCore import QTimer
                QTimer.singleShot(0, prev.setFocus)
            except RuntimeError:
                pass


class ColorChoiceDialog(_BaseStyleDialog):
    """画重点 / 彩色笔的颜色选择弹窗。chosen 为十六进制颜色，removed 表示去掉。"""

    def __init__(self, mode: str, selected_text: str, parent=None):
        self.mode = mode
        self.chosen: str | None = None
        self.removed = False
        n = len(selected_text or "")
        if mode == "highlight":
            title = tr("画重点（荧光笔）", "Highlight")
            subtitle = tr(
                f"已选中 {n} 个字：「{_snippet(selected_text)}」\n选一种荧光色直接给这段文字铺底色。",
                f"{n} chars selected. Pick a highlighter colour.")
            options = HIGHLIGHT_COLORS
        else:
            title = tr("彩色笔（文字颜色）", "Text pen colour")
            subtitle = tr(
                f"已选中 {n} 个字：「{_snippet(selected_text)}」\n选一支笔，直接改变这段文字的颜色。",
                f"{n} chars selected. Pick a text colour.")
            options = PEN_COLORS
        super().__init__(title, subtitle, parent=parent, width=500)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        for idx, (name, hex_color) in enumerate(options):
            btn = QPushButton(name)
            btn.setObjectName("SwatchBtn")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(46)
            btn.setToolTip(hex_color)
            if mode == "highlight":
                btn.setStyleSheet(
                    f"QPushButton#SwatchBtn {{ background:{hex_color}; color:#263238;"
                    f" border:1px solid rgba(0,0,0,28); border-radius:12px;"
                    f" font-size:{FONT_BODY}px; font-weight:600; }}"
                    f"QPushButton#SwatchBtn:hover {{ border:2px solid {COLOR_PRIMARY}; }}")
            else:
                btn.setStyleSheet(
                    f"QPushButton#SwatchBtn {{ background:{hex_color}; color:#FFFFFF;"
                    f" border:1px solid transparent; border-radius:12px;"
                    f" font-size:{FONT_BODY}px; font-weight:600; }}"
                    f"QPushButton#SwatchBtn:hover {{ border:2px solid {COLOR_PRIMARY}; }}")
            btn.clicked.connect(lambda _=False, c=hex_color: self._pick(c))
            grid.addWidget(btn, idx // 3, idx % 3)
        for col in range(3):
            grid.setColumnStretch(col, 1)
        self._lay.addLayout(grid)

        remove = self._soft_button(
            tr("去掉高亮", "Remove highlight") if mode == "highlight"
            else tr("恢复默认颜色", "Reset colour"))
        remove.clicked.connect(self._remove)
        cancel = self._soft_button(tr("取消", "Cancel"))
        cancel.clicked.connect(self.reject)
        self._footer(remove, cancel)
        self.adjustSize()

    def _pick(self, hex_color: str):
        self.chosen = hex_color
        self.removed = False
        self.accept()

    def _remove(self):
        self.chosen = None
        self.removed = True
        self.accept()


class FontStyleDialog(_BaseStyleDialog):
    """文字样式弹窗：字体 / 字号 / 加粗 / 斜体 / 下划线 / 删除线。"""

    def __init__(self, selected_text: str, current: dict | None = None, parent=None):
        current = current or {}
        n = len(selected_text or "")
        super().__init__(
            tr("文字样式", "Text style"),
            tr(f"已选中 {n} 个字：「{_snippet(selected_text)}」\n调整字体、字号或字形，点「应用样式」生效。",
               f"{n} chars selected. Change font, size or weight, then apply."),
            parent=parent, width=540,
        )
        self.clear_requested = False

        self._preview = QLabel(_snippet(selected_text, 32) or tr("示例文字 Aa 123", "Sample Aa 123"))
        self._preview.setAlignment(Qt.AlignCenter)
        self._preview.setMinimumHeight(64)
        self._preview.setWordWrap(True)
        self._preview.setStyleSheet(
            f"color:{COLOR_TEXT}; background:{COLOR_SURFACE};"
            f" border:1px solid {COLOR_HAIRLINE}; border-radius:10px; padding:10px;")
        self._lay.addWidget(self._preview)

        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(10)
        lbl_style = f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px; background:transparent; border:none;"

        l1 = QLabel(tr("字体", "Font"))
        l1.setStyleSheet(lbl_style)
        self._family = QComboBox()
        for label, data in FONT_FAMILIES:
            self._family.addItem(label, data)
        self._family.setMinimumHeight(36)
        self._family.setMinimumWidth(180)
        cur_fam = (current.get("family") or "").strip()
        fam_idx = 0
        for i in range(self._family.count()):
            if self._family.itemData(i) == cur_fam:
                fam_idx = i
                break
        self._family.setCurrentIndex(fam_idx)
        self._family.currentIndexChanged.connect(self._update_preview)
        form.addWidget(l1, 0, 0)
        form.addWidget(self._family, 0, 1)

        l2 = QLabel(tr("字号（pt）", "Size (pt)"))
        l2.setStyleSheet(lbl_style)
        self._size = QSpinBox()
        self._size.setRange(0, 48)
        self._size.setSpecialValueText(tr("跟随正文（默认）", "Follow body (default)"))
        self._size.setSuffix(" pt")
        self._size.setMinimumHeight(36)
        self._size.setMinimumWidth(180)
        cur_size = float(current.get("point_size") or 0.0)
        self._size.setValue(int(round(cur_size)) if cur_size > 0 else 0)
        self._size.valueChanged.connect(self._update_preview)
        form.addWidget(l2, 0, 2)
        form.addWidget(self._size, 0, 3)

        l3 = QLabel(tr("字形", "Weight & decoration"))
        l3.setStyleSheet(lbl_style)
        form.addWidget(l3, 1, 0)
        pill_row = QHBoxLayout()
        pill_row.setSpacing(8)
        self._bold = self._make_pill(tr("B 加粗", "B Bold"), bool(current.get("bold")))
        self._italic = self._make_pill(tr("I 斜体", "I Italic"), bool(current.get("italic")))
        self._underline = self._make_pill(tr("U 下划线", "U Underline"), bool(current.get("underline")))
        self._strike = self._make_pill(tr("S 删除线", "S Strike"), bool(current.get("strike")))
        for b in (self._bold, self._italic, self._underline, self._strike):
            pill_row.addWidget(b)
        pill_row.addStretch(1)
        form.addLayout(pill_row, 1, 1, 1, 3)
        self._lay.addLayout(form)

        clear = self._soft_button(tr("清除所选格式", "Clear formatting"))
        clear.clicked.connect(self._clear)
        cancel = self._soft_button(tr("取消", "Cancel"))
        cancel.clicked.connect(self.reject)
        apply = self._soft_button(tr("应用样式", "Apply style"), primary=True)
        apply.setDefault(True)
        apply.clicked.connect(self.accept)
        self._footer(clear, cancel, apply)
        self._update_preview()
        self.adjustSize()

    def _make_pill(self, text: str, checked: bool) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("SoftChip")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.setChecked(checked)
        b.setProperty("active", "true" if checked else "false")
        b.toggled.connect(lambda on, btn=b: self._sync_pill(btn, on))
        b.toggled.connect(self._update_preview)
        return b

    def _sync_pill(self, btn: QPushButton, on: bool):
        btn.setProperty("active", "true" if on else "false")
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    def _update_preview(self, *_):
        fam = self._family.currentData() or ""
        size = int(self._size.value())
        font = QFont(self.font())
        if fam:
            font.setFamily(fam)
        if size > 0:
            font.setPointSize(size)
        else:
            font.setPointSize(11)
        font.setBold(self._bold.isChecked())
        font.setItalic(self._italic.isChecked())
        font.setUnderline(self._underline.isChecked())
        font.setStrikeOut(self._strike.isChecked())
        self._preview.setFont(font)
        hint = []
        if self._bold.isChecked():
            hint.append(tr("加粗", "bold"))
        if self._italic.isChecked():
            hint.append(tr("斜体", "italic"))
        if self._underline.isChecked():
            hint.append(tr("下划线", "underline"))
        if self._strike.isChecked():
            hint.append(tr("删除线", "strike"))
        suffix = (" · " + " / ".join(hint)) if hint else ""
        self._preview.setToolTip(tr("预览", "Preview") + suffix)

    def _clear(self):
        self.clear_requested = True
        self.accept()

    def style_payload(self) -> dict:
        return {
            "family": self._family.currentData() or "",
            "point_size": float(self._size.value()) if self._size.value() > 0 else 0.0,
            "bold": self._bold.isChecked(),
            "italic": self._italic.isChecked(),
            "underline": self._underline.isChecked(),
            "strike": self._strike.isChecked(),
        }