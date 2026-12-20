"""笔记库 · 右键快速编辑：一个小窗只改标题和正文，Ctrl+Enter 存，Esc 关。

为什么不复用编辑页：编辑页是「一层」页面，进去就离开列表了；快速编辑要的是
「看见一行错字，就地改掉，列表还在原处」。所以这里只有一个标题、一段正文，
存完直接发信号让列表刷新。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTextEdit,
    QPushButton, QToolButton, QGraphicsDropShadowEffect,
)

from .config import (
    COLOR_CARD, COLOR_BORDER, COLOR_SURFACE, COLOR_TEXT, COLOR_TEXT_BODY,
    COLOR_MUTED, COLOR_PRIMARY, COLOR_PRIMARY_HOVER, COLOR_PRIMARY_PRESSED,
    COLOR_ON_PRIMARY, COLOR_HAIRLINE, COLOR_DANGER,
    FONT_BODY, FONT_SMALL, BTN_RADIUS, SPACE_S, SPACE_M,
)
from .i18n import tr

PAD = 16          # 四周给投影留的空隙


class _Header(QWidget):
    """按住标题条拖窗：交给系统搬，省得自己算偏移。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(30)
        self.setCursor(Qt.SizeAllCursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            wh = self.window().windowHandle()
            if wh is not None and wh.startSystemMove():
                return
        super().mousePressEvent(e)


class QuickEditWindow(QWidget):
    saved = Signal(int)
    deleted = Signal(int)

    W, H = 560, 436

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        self._note: dict | None = None
        self._armed = False          # 删除按钮是否已经进入「再点一次」状态
        self._arm_timer = QTimer(self)
        self._arm_timer.setSingleShot(True)
        self._arm_timer.timeout.connect(self._disarm)
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(self.W, self.H)
        self.setWindowTitle(tr("快速编辑", "Quick edit"))


        root = QVBoxLayout(self)
        root.setContentsMargins(PAD, PAD, PAD, PAD)

        card = QFrame(self)
        card.setObjectName("QECard")
        card.setStyleSheet(
            f"QFrame#QECard {{ background:{COLOR_CARD};"
            f" border:1px solid {COLOR_BORDER}; border-radius:14px; }}")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(32)
        shadow.setOffset(0, 10)
        shadow.setColor(QColor(12, 30, 66, 48))
        card.setGraphicsEffect(shadow)
        root.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(SPACE_M)

        # ---- 标题条：左边名字，右边快捷键提示 + 关闭 ----
        head = QHBoxLayout()
        head.setSpacing(SPACE_S)
        name = QLabel(tr("快速编辑", "Quick edit"))
        name.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_BODY}px; font-weight:600;"
            "background:transparent; border:none;")
        head.addWidget(name)
        self._hint = QLabel(tr("Ctrl+Enter 保存 · Esc 关闭", "Ctrl+Enter save · Esc close"))
        self._hint.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL - 1}px;"
            "background:transparent; border:none;")
        head.addWidget(self._hint)
        head.addStretch(1)

        close = QToolButton()
        close.setText("×")
        close.setCursor(Qt.PointingHandCursor)
        close.setFixedSize(26, 26)
        close.setStyleSheet(
            f"QToolButton {{ background:transparent; border:none; color:{COLOR_MUTED};"
            f" font-size:{FONT_BODY + 3}px; border-radius:13px; }}"
            f"QToolButton:hover {{ background:{COLOR_SURFACE}; color:{COLOR_TEXT}; }}")
        close.clicked.connect(self.close)
        head.addWidget(close)

        bar = _Header(card)
        bar.setLayout(head)
        head.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(bar)

        # ---- 标题 ----
        self._title = QLineEdit()
        self._title.setPlaceholderText(tr("标题（可不填）", "Title (optional)"))
        self._title.setFixedHeight(42)
        self._title.setStyleSheet(
            f"QLineEdit {{ background:{COLOR_SURFACE}; border:1px solid {COLOR_BORDER};"
            f" border-radius:{BTN_RADIUS + 6}px; padding:0 12px;"
            f" color:{COLOR_TEXT}; font-size:{FONT_BODY + 1}px; font-weight:600; }}"
            f"QLineEdit:focus {{ border-color:{COLOR_PRIMARY}; background:{COLOR_CARD}; }}")
        lay.addWidget(self._title)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background:{COLOR_HAIRLINE}; border:none;")
        lay.addWidget(sep)

        # ---- 正文 ----
        self._body = QTextEdit()
        self._body.setPlaceholderText(tr("正文……", "Body…"))
        self._body.setAcceptRichText(False)
        self._body.setStyleSheet(
            f"QTextEdit {{ background:transparent; border:none;"
            f" color:{COLOR_TEXT_BODY}; font-size:{FONT_BODY}px; }}")
        lay.addWidget(self._body, 1)

        # ---- 底栏 ----
        foot = QHBoxLayout()
        foot.setSpacing(SPACE_S)

        # 删除：两段式。第一下只把按钮变红并改字，3 秒内再点一下才真删，
        # 这样不用弹对话框，手滑一下也删不掉。
        self._del = QPushButton(tr("删除", "Delete"))
        self._del.setCursor(Qt.PointingHandCursor)
        self._del.setMinimumSize(68, 38)
        self._del.setStyleSheet(self._del_style(False))
        self._del.clicked.connect(self._on_delete_clicked)
        foot.addWidget(self._del)

        self._count = QLabel("")
        self._count.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        foot.addWidget(self._count)
        foot.addStretch(1)

        r = BTN_RADIUS + 6
        cancel = QPushButton(tr("取消", "Cancel"))
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.setMinimumSize(84, 38)
        cancel.setStyleSheet(
            f"QPushButton {{ background:transparent; color:{COLOR_TEXT};"
            f" border:1px solid {COLOR_BORDER}; border-radius:{r}px;"
            f" font-size:{FONT_BODY - 1}px; }}"
            f"QPushButton:hover {{ background:{COLOR_SURFACE}; }}")
        cancel.clicked.connect(self.close)
        foot.addWidget(cancel)

        self._save = QPushButton(tr("保存", "Save"))
        self._save.setCursor(Qt.PointingHandCursor)
        self._save.setMinimumSize(96, 38)
        self._save.setStyleSheet(
            f"QPushButton {{ background:{COLOR_PRIMARY}; color:{COLOR_ON_PRIMARY};"
            f" border:none; border-radius:{r}px; font-size:{FONT_BODY - 1}px;"
            f" font-weight:600; }}"
            f"QPushButton:hover {{ background:{COLOR_PRIMARY_HOVER}; }}"
            f"QPushButton:pressed {{ background:{COLOR_PRIMARY_PRESSED}; }}"
            f"QPushButton:disabled {{ background:{COLOR_SURFACE}; color:{COLOR_MUTED}; }}")
        self._save.clicked.connect(self.save)
        foot.addWidget(self._save)
        lay.addLayout(foot)

        self._title.textChanged.connect(self._on_changed)
        self._body.textChanged.connect(self._on_changed)

        for seq in ("Ctrl+Return", "Ctrl+Enter"):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.WindowShortcut)
            sc.activated.connect(self.save)
        esc = QShortcut(QKeySequence("Escape"), self)
        esc.setContext(Qt.WindowShortcut)
        esc.activated.connect(self.close)

    # ---------- 对外 ----------
    def edit(self, note: dict, anchor: QWidget | None = None):
        self._note = dict(note)
        self._title.setText(note.get("title") or "")
        self._body.setPlainText(note.get("body") or "")
        self._body.document().setModified(False)
        self._on_changed()
        self._disarm()
        self._place(anchor)
        self.show()
        self.raise_()
        self.activateWindow()
        if (note.get("title") or "").strip():
            self._body.setFocus()
            cur = self._body.textCursor()
            cur.movePosition(QTextCursor.End)
            self._body.setTextCursor(cur)
        else:
            self._title.setFocus()

    def save(self):
        if not self._note:
            return
        title = self._title.text().strip()
        body = self._body.toPlainText()
        if not title and not body.strip():
            self._hint.setText(tr("内容空了，先写点什么", "Nothing to save"))
            self._hint.setStyleSheet(
                f"color:{COLOR_DANGER}; font-size:{FONT_SMALL - 1}px;"
                "background:transparent; border:none;")
            return
        note_id = int(self._note["id"])
        # 只写标题/正文：其余字段（标签、到期、复习）由 update_note 原样保留
        self._db.update_note(note_id, title=title, body=body)
        self.saved.emit(note_id)
        self.close()

    # ---------- 内部 ----------
    def _del_style(self, armed: bool) -> str:
        r = BTN_RADIUS + 6
        if armed:
            return (
                f"QPushButton {{ background:{COLOR_DANGER}; color:#FFFFFF; border:none;"
                f" border-radius:{r}px; font-size:{FONT_BODY - 1}px; font-weight:600; }}"
                f"QPushButton:hover {{ background:{COLOR_DANGER}; }}")
        return (
            f"QPushButton {{ background:transparent; color:{COLOR_DANGER};"
            f" border:1px solid transparent; border-radius:{r}px;"
            f" font-size:{FONT_BODY - 1}px; }}"
            "QPushButton:hover { background:#FCEDED; border-color:#F3C9C9; }")

    def _disarm(self):
        self._armed = False
        self._del.setText(tr("删除", "Delete"))
        self._del.setStyleSheet(self._del_style(False))
        self._normal_hint()

    def _on_delete_clicked(self):
        if not self._note:
            return
        if not self._armed:
            self._armed = True
            self._del.setText(tr("确认删除", "Confirm"))
            self._del.setStyleSheet(self._del_style(True))
            self._hint.setText(tr("再点一下即删除，无法恢复", "Click again to delete for good"))
            self._hint.setStyleSheet(
                f"color:{COLOR_DANGER}; font-size:{FONT_SMALL - 1}px;"
                "background:transparent; border:none;")
            self._arm_timer.start(3000)
            return
        self._arm_timer.stop()
        note_id = int(self._note["id"])
        self._note = None
        self.deleted.emit(note_id)
        self.close()

    def _normal_hint(self):
        self._hint.setText(tr("Ctrl+Enter 保存 · Esc 关闭", "Ctrl+Enter save · Esc close"))
        self._hint.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL - 1}px;"
            "background:transparent; border:none;")

    def _on_changed(self):
        if self._armed:
            self._disarm()
        text = self._body.toPlainText()
        self._count.setText(tr(f"{len(text)} 字", f"{len(text)} chars"))
        self._normal_hint()
        self._save.setEnabled(bool(self._title.text().strip() or text.strip()))

    def _place(self, anchor: QWidget | None):
        scr = None
        if anchor is not None:
            try:
                scr = anchor.screen()
            except Exception:
                scr = None
        scr = scr or QGuiApplication.primaryScreen()
        geo = scr.availableGeometry()
        if anchor is not None:
            base = anchor.frameGeometry()
            x = base.center().x() - self.W // 2
            y = base.center().y() - self.H // 2 - 30
        else:
            x = geo.center().x() - self.W // 2
            y = geo.center().y() - self.H // 2
        x = max(geo.left() + 8, min(x, geo.right() - self.W - 8))
        y = max(geo.top() + 8, min(y, geo.bottom() - self.H - 8))
        self.move(x, y)