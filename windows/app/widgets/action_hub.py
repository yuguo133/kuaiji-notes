"""统一二级操作中心（电脑版）。

把原来平铺在主界面上的「导出到各种软件」「小工具」「更多操作」「筛选」
收进一个圆角二级弹窗：先选分组里的动作，再进入下一步（保存位置 / 分享 / 编辑）。

两种形态：
- ActionHubDialog：点一项就选中并关闭（导出、更多、工具、共享与迁移、右键菜单）
- HubToggleDialog：多项勾选，用于「筛选」（搜索范围 / 视图 / 标签）
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QScrollArea, QWidget, QGraphicsDropShadowEffect, QGraphicsOpacityEffect, QGridLayout,
)

from ..config import (
    COLOR_BG, COLOR_SURFACE, COLOR_TEXT, COLOR_MUTED, COLOR_PRIMARY, COLOR_PRIMARY_SOFT,
    COLOR_BORDER, COLOR_HAIRLINE, COLOR_BORDER_HOVER, COLOR_DANGER, COLOR_DANGER_SOFT,
    DIALOG_RADIUS, SHADOW_BLUR, SHADOW_OFFSET_X, SHADOW_OFFSET_Y, SHADOW_ALPHA,
    FONT_TITLE, FONT_BODY, FONT_SMALL, BTN_RADIUS,
)
from ..i18n import tr


class HubOptionButton(QFrame):
    """二级弹窗里的一张圆角选项卡：标题 + 说明 + 右侧小标签 / 箭头。"""

    clicked = Signal(str)

    def __init__(self, key: str, title: str, subtitle: str = "", badge: str = "",
                 danger: bool = False, enabled: bool = True, parent=None):
        super().__init__(parent)
        self.key = key
        self._enabled = bool(enabled)
        self._danger = bool(danger)
        self.setObjectName("HubOption")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor if enabled else Qt.ArrowCursor)
        self.setStyleSheet(f"""
            QFrame#HubOption {{
                background: {COLOR_DANGER_SOFT if danger else COLOR_SURFACE};
                border: 1px solid {COLOR_DANGER if danger else COLOR_HAIRLINE};
                border-radius: 16px;
            }}
            QFrame#HubOption:hover {{
                background: {COLOR_DANGER_SOFT if danger else COLOR_PRIMARY_SOFT};
                border-color: {COLOR_DANGER if danger else COLOR_PRIMARY};
            }}
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 12, 10)
        lay.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(3)
        head = QHBoxLayout()
        head.setSpacing(6)
        self._title = QLabel(title)
        self._title.setStyleSheet(
            f"color:{COLOR_DANGER if danger else COLOR_TEXT};"
            f"font-size:{FONT_BODY - 1}px; font-weight:600;"
            "background:transparent; border:none;")
        head.addWidget(self._title)
        if badge:
            b = QLabel(badge)
            b.setStyleSheet(
                f"color:{COLOR_DANGER if danger else COLOR_PRIMARY};"
                f"background:{COLOR_DANGER_SOFT if danger else COLOR_PRIMARY_SOFT};"
                f"border:1px solid {COLOR_DANGER if danger else COLOR_PRIMARY};"
                "border-radius:9px; padding:2px 8px; font-size:10px;")
            head.addWidget(b)
        head.addStretch(1)
        col.addLayout(head)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setWordWrap(True)
            sub.setStyleSheet(
                f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
                "background:transparent; border:none;")
            col.addWidget(sub)
        lay.addLayout(col, 1)
        arrow = QLabel("›" if not danger else "›")
        arrow.setStyleSheet(
            f"color:{COLOR_DANGER if danger else COLOR_MUTED}; font-size:20px;"
            "background:transparent; border:none;")
        lay.addWidget(arrow, 0, Qt.AlignVCenter)
        if not enabled:
            try:
                eff = QGraphicsOpacityEffect(self)
                eff.setOpacity(0.45)
                self.setGraphicsEffect(eff)
            except Exception:  # noqa: BLE001
                pass

    def mouseReleaseEvent(self, e):
        if self._enabled and e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit(self.key)
        super().mouseReleaseEvent(e)


class ActionHubDialog(QDialog):
    """统一二级操作中心：分组标题 + 卡片选项 + 底部关闭。"""

    def __init__(self, title: str, subtitle: str = "", parent=None,
                 width: int = 620, footer_hint: str = ""):
        super().__init__(parent)
        self.picked: str | None = None
        self._prev_focus = QApplication.focusWidget()
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setFixedWidth(width)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        card = QFrame(self)
        card.setObjectName("Card")
        card.setStyleSheet(
            f"QFrame#Card {{ background:{COLOR_BG}; border:1px solid {COLOR_BORDER};"
            f" border-radius:{DIALOG_RADIUS + 4}px; }}")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(SHADOW_BLUR)
        shadow.setOffset(SHADOW_OFFSET_X, SHADOW_OFFSET_Y)
        shadow.setColor(QColor(0, 0, 0, SHADOW_ALPHA))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        self._lay = QVBoxLayout(card)
        self._lay.setContentsMargins(22, 20, 22, 18)
        self._lay.setSpacing(10)

        t = QLabel(title)
        t.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_TITLE + 1}px; font-weight:700;"
            "background:transparent; border:none;")
        self._lay.addWidget(t)
        if subtitle:
            s = QLabel(subtitle)
            s.setWordWrap(True)
            s.setStyleSheet(
                f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
                "background:transparent; border:none;")
            self._lay.addWidget(s)

        self._body = QWidget()
        self._body.setObjectName("HubBody")
        self._body.setStyleSheet("QWidget#HubBody { background: transparent; }")
        self._body_lay = QVBoxLayout(self._body)
        self._body_lay.setContentsMargins(0, 0, 0, 0)
        self._body_lay.setSpacing(8)
        self._body_ready = False

        self._footer_hint = footer_hint
        self._footer_added = False
        self.option_buttons: dict[str, HubOptionButton] = {}

    def add_header_widget(self, w: QWidget):
        """在选项分组前面插入自定义控件（例如导出弹窗的「原文 / 原文+译文」切换）。"""
        self._ensure_body()
        host = QWidget()
        host.setStyleSheet("background: transparent;")
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 4)
        lay.addWidget(w)
        self._body_lay.addWidget(host)

    def add_section(self, title: str, options: list[dict]):
        """options: [{key,title,subtitle,badge,danger,enabled}]"""
        self._ensure_body()
        lbl = QLabel(title)
        lbl.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:11px; font-weight:600;"
            "letter-spacing:1px; background:transparent; border:none;")
        self._body_lay.addWidget(lbl)
        for opt in options:
            btn = HubOptionButton(
                key=str(opt.get("key") or ""),
                title=str(opt.get("title") or ""),
                subtitle=str(opt.get("subtitle") or ""),
                badge=str(opt.get("badge") or ""),
                danger=bool(opt.get("danger")),
                enabled=bool(opt.get("enabled", True)),
            )
            btn.clicked.connect(self._pick)
            self.option_buttons[btn.key] = btn
            self._body_lay.addWidget(btn)

    def _ensure_body(self):
        if self._body_ready:
            return
        self._body_ready = True
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setMaximumHeight(520)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }")
        scroll.setWidget(self._body)
        self._lay.addWidget(scroll)

    def finalize(self, footer_hint: str | None = None):
        if self._footer_added:
            return
        self._footer_added = True
        self._ensure_body()
        self._body_lay.addStretch(1)
        if footer_hint is not None:
            self._footer_hint = footer_hint
        row = QHBoxLayout()
        row.setSpacing(8)
        if self._footer_hint:
            hint = QLabel(self._footer_hint)
            hint.setWordWrap(True)
            hint.setStyleSheet(
                f"color:{COLOR_MUTED}; font-size:11px;"
                "background:transparent; border:none;")
            row.addWidget(hint, 1)
        else:
            row.addStretch(1)
        close = QPushButton(tr("关闭", "Close"))
        close.setObjectName("Ghost")
        close.setCursor(Qt.PointingHandCursor)
        close.setMinimumHeight(38)
        close.clicked.connect(self.reject)
        row.addWidget(close)
        self._lay.addLayout(row)
        self._body.adjustSize()
        self.adjustSize()

    def _pick(self, key: str):
        self.picked = key
        self.accept()

    def done(self, result):
        prev = getattr(self, "_prev_focus", None)
        super().done(result)
        if prev is not None:
            try:
                QTimer.singleShot(0, prev.setFocus)
            except RuntimeError:
                pass


class HubToggleDialog(QDialog):
    """筛选二级中心：分组多选 / 单选胶囊，点「应用」一次生效。"""

    def __init__(self, title: str, subtitle: str, groups: list[tuple[str, list[tuple[str, str]]]],
                 selected: set[str], defaults: set[str], parent=None, width: int = 640):
        super().__init__(parent)
        self._defaults = set(defaults)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setFixedWidth(width)
        self._prev_focus = QApplication.focusWidget()
        self._buttons: dict[str, QPushButton] = {}
        self._prefixes: dict[str, str] = {}
        self._exclusive = {"view", "tag"}
        self._required = {"scope"}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        card = QFrame(self)
        card.setObjectName("Card")
        card.setStyleSheet(
            f"QFrame#Card {{ background:{COLOR_BG}; border:1px solid {COLOR_BORDER};"
            f" border-radius:{DIALOG_RADIUS + 4}px; }}")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(SHADOW_BLUR)
        shadow.setOffset(SHADOW_OFFSET_X, SHADOW_OFFSET_Y)
        shadow.setColor(QColor(0, 0, 0, SHADOW_ALPHA))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        t = QLabel(title)
        t.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_TITLE + 1}px; font-weight:700;"
            "background:transparent; border:none;")
        lay.addWidget(t)
        s = QLabel(subtitle)
        s.setWordWrap(True)
        s.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        lay.addWidget(s)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setMaximumHeight(440)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }")
        body = QWidget()
        body.setObjectName("HubBody")
        body.setStyleSheet("QWidget#HubBody { background: transparent; }")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 4, 0, 4)
        bl.setSpacing(8)
        for gtitle, opts in groups:
            gl = QLabel(gtitle)
            gl.setStyleSheet(
                f"color:{COLOR_MUTED}; font-size:11px; font-weight:600;"
                "letter-spacing:1px; background:transparent; border:none;")
            bl.addWidget(gl)
            grid = QGridLayout()
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(8)
            for idx, (key, label) in enumerate(opts):
                prefix = key.split(":", 1)[0]
                self._prefixes[key] = prefix
                btn = QPushButton(label)
                btn.setObjectName("Chip")
                btn.setCheckable(True)
                btn.setCursor(Qt.PointingHandCursor)
                btn.setChecked(key in selected)
                btn.setProperty("active", "true" if key in selected else "false")
                btn.toggled.connect(lambda checked, k=key, b=btn: self._on_toggle(k, checked, b))
                self._buttons[key] = btn
                grid.addWidget(btn, idx // 3, idx % 3)
            grid.setColumnStretch(0, 1); grid.setColumnStretch(1, 1); grid.setColumnStretch(2, 1)
            bl.addLayout(grid)
        bl.addStretch(1)
        scroll.setWidget(body)
        lay.addWidget(scroll)

        row = QHBoxLayout()
        row.setSpacing(8)
        clear = QPushButton(tr("恢复默认筛选", "Reset to defaults"))
        clear.setObjectName("Ghost")
        clear.setCursor(Qt.PointingHandCursor)
        clear.setMinimumHeight(38)
        clear.clicked.connect(self._reset_defaults)
        row.addWidget(clear)
        row.addStretch(1)
        cancel = QPushButton(tr("取消", "Cancel"))
        cancel.setObjectName("Ghost")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.setMinimumHeight(38)
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        apply = QPushButton(tr("应用筛选", "Apply"))
        apply.setCursor(Qt.PointingHandCursor)
        apply.setMinimumHeight(38)
        apply.setDefault(True)
        apply.clicked.connect(self.accept)
        row.addWidget(apply)
        lay.addLayout(row)
        self.adjustSize()

    def _refresh_button(self, key: str):
        b = self._buttons[key]
        want = "true" if b.isChecked() else "false"
        if b.property("active") != want:
            b.setProperty("active", want)
            b.style().unpolish(b)
            b.style().polish(b)

    def _on_toggle(self, key: str, checked: bool, btn: QPushButton):
        prefix = self._prefixes.get(key, "")
        if checked and prefix in self._exclusive:
            for k, other in self._buttons.items():
                if k != key and self._prefixes.get(k) == prefix and other.isChecked():
                    other.blockSignals(True)
                    other.setChecked(False)
                    other.blockSignals(False)
                    self._refresh_button(k)
        if not checked and prefix in self._required:
            same = [k for k, b in self._buttons.items()
                    if self._prefixes.get(k) == prefix and b.isChecked()]
            if not same:
                btn.blockSignals(True)
                btn.setChecked(True)
                btn.blockSignals(False)
        self._refresh_button(key)

    def _reset_defaults(self):
        for key, btn in self._buttons.items():
            btn.blockSignals(True)
            btn.setChecked(key in self._defaults)
            btn.blockSignals(False)
            self._refresh_button(key)

    def selected_keys(self) -> set[str]:
        return {k for k, b in self._buttons.items() if b.isChecked()}

    def done(self, result):
        prev = getattr(self, "_prev_focus", None)
        super().done(result)
        if prev is not None:
            try:
                QTimer.singleShot(0, prev.setFocus)
            except RuntimeError:
                pass