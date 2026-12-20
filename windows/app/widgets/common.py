"""通用可复用控件：果冻图标、图标按钮、圆角弹窗、按钮按压反馈。"""
from __future__ import annotations

from PySide6.QtCore import (
    Qt, QSize, QEvent, QObject, QPoint, QRect, QPropertyAnimation, QEasingCurve,
    Property, QTimer, Signal,
)
from PySide6.QtGui import (
    QPixmap, QPainter, QColor, QTextCursor, QTextBlockFormat, QFontMetrics,
    QFocusEvent, QFont,
)
from PySide6.QtWidgets import (
    QLabel, QPushButton, QDialog, QVBoxLayout, QHBoxLayout, QWidget, QLayout,
    QFrame, QGraphicsDropShadowEffect, QTextEdit, QApplication,
)

from ..config import (
    COLOR_PRIMARY, COLOR_PRIMARY_HOVER, COLOR_PRIMARY_PRESSED, COLOR_SURFACE,
    COLOR_ON_PRIMARY, COLOR_PRIMARY_SOFT,
    COLOR_BG, COLOR_BORDER, COLOR_TEXT, COLOR_MUTED, COLOR_SURFACE_DEEP,
    COLOR_ACCENT_LINE, COLOR_DANGER, BTN_RADIUS, DIALOG_RADIUS, FONT_BODY,
    ANIM_PRESS, ANIM_RELEASE, ANIM_JELLY,
    SHADOW_BLUR, SHADOW_OFFSET_X, SHADOW_OFFSET_Y, SHADOW_ALPHA,
    COLOR_HAIRLINE, COLOR_EN_LABEL, COLOR_TAG_BG, COLOR_TAG_BORDER,
    COLOR_TAG_TEXT, COLOR_TAG_ACCENT_BORDER, COLOR_TAG_DANGER_BORDER,
    FONT_EN_LABEL, FONT_NUM, LETTER_SPACING_EN, LIST_NUM_WIDTH, HAIRLINE,
    TAG_RADIUS, TAG_PAD_H, TAG_PAD_V, TAG_FONT, FONT_FAMILY_MONO,
    system_animations_enabled,
)
from ..i18n import tr
from .. import icons


class JellyIconLabel(QLabel):
    """图标标签：scaleY 属性可做压扁回弹动画（果冻感，只弹一次）。"""

    def __init__(self, svg: str, size: int = 24, color: str = COLOR_MUTED,
                 parent=None):
        super().__init__(parent)
        self._svg = svg
        self._size = size
        self._color = color
        self._scale_y = 1.0
        self._scale_x = 1.0
        self.setFixedSize(size, size)
        self._pix = icons.render_pixmap(svg, size, color)

    def set_icon(self, svg: str, color: str | None = None):
        self._svg = svg
        if color is not None:
            self._color = color
        self._pix = icons.render_pixmap(self._svg, self._size, self._color)
        self.update()

    def get_scale_y(self):
        return self._scale_y

    def set_scale_y(self, v):
        self._scale_y = v
        self.update()

    scaleY = Property(float, get_scale_y, set_scale_y)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        # 以底部为支点压扁（像果冻落地）
        p.translate(w / 2, h - 2)
        p.scale(1.0, self._scale_y)
        p.translate(-w / 2, -(h - 2))
        x = (w - self._size) / 2
        y = (h - self._size) / 2
        p.drawPixmap(int(x), int(y), self._pix)
        p.end()

    def squash(self):
        """切换导航时调用：压扁到 0.7 再弹回 1.0，约 0.3s，弹一次即停。"""
        if not system_animations_enabled():
            return
        anim = QPropertyAnimation(self, b"scaleY", self)
        anim.setDuration(ANIM_JELLY)
        anim.setStartValue(1.0)
        anim.setKeyValueAt(0.45, 0.68)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutBack)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        self._anim = anim  # 保活


class IconButton(QPushButton):
    """仅图标的圆角按钮，可着色；悬停/按下/禁用由全局样式与滤镜接管。"""

    def __init__(self, svg: str, size: int = 22, color: str = COLOR_MUTED,
                 bg: str | None = None, tooltip: str | None = None, parent=None):
        super().__init__(parent)
        self._svg = svg
        self._size = size
        self._color = color
        self._bg = bg
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(size + 16, size + 16)
        if tooltip:
            self.setToolTip(tooltip)
            self.setAccessibleName(tooltip)
        self._apply()

    def _apply(self):
        bg = self._bg or "transparent"
        self.setStyleSheet(
            f"QPushButton {{ background: {bg}; border: none;"
            f" border-radius: {BTN_RADIUS}px; }}"
            f"QPushButton:hover {{ background: {COLOR_SURFACE}; }}"
            f"QPushButton:pressed {{ background: {COLOR_SURFACE_DEEP}; }}"
            f"QPushButton:disabled {{ background: transparent; }}"
        )
        self.setIconSize(QSize(self._size, self._size))
        pm = icons.render_pixmap(self._svg, self._size, self._color)
        self.setIcon(pm)

    def set_color(self, color: str):
        self._color = color
        self._apply()

    def set_svg(self, svg: str):
        self._svg = svg
        self._apply()


class RoundPlusButton(QPushButton):
    """右下角加号按钮（悬浮圆形，柔和好点按）。"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(54, 54)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(f"""
            QPushButton {{
                background: {COLOR_PRIMARY};
                border: 1px solid {COLOR_PRIMARY};
                border-radius: 27px;
            }}
            QPushButton:hover {{ background: {COLOR_PRIMARY_HOVER};
                border-color: {COLOR_PRIMARY_HOVER}; }}
            QPushButton:pressed {{ background: {COLOR_PRIMARY_PRESSED};
                border-color: {COLOR_PRIMARY_PRESSED}; }}
            QPushButton:disabled {{ background: {COLOR_SURFACE};
                border-color: {COLOR_BORDER}; }}
        """)
        self.setIcon(icons.render_pixmap(icons.PLUS, 22, COLOR_ON_PRIMARY))
        self.setIconSize(QSize(22, 22))


def install_press_feedback(app):
    """按压反馈（保留调用点，实际不再挂 QGraphicsEffect）。

    旧实现给每个按钮挂 _ScaleEffect（QGraphicsEffect）做 2% 缩放。在 Qt 6 下
    这条路有问题：控件一旦带上 effect，按下后的重新绘制里 sourcePixmap()
    会返回空位图，_ScaleEffect.draw() 直接 return，按钮整块变成空白，而且
    不会自行恢复——在笔记详情页点一次「导出」，这个按钮就再也看不见了
    （点「生成闪卡」「保存」「删除」也一样）。

    现在按压反馈完全交给 QSS 的 :pressed 规则（theme.py 里每种按钮都有），
    视觉上是底色变深一档，不再缩放，也不会再丢掉控件。
    如果以后还想要缩放效果，请改用自绘或带图形层的实现，不要再给 QWidget
    挂 QGraphicsEffect。
    """
    return None


class KeyboardFocusFilter(QObject):
    """仅键盘导航（Tab/Shift+Tab/快捷键）聚焦时标记控件，用于显示焦点环。

    鼠标点击聚焦不标记，避免按钮被点后残留焦点框。
    """

    _KEYBOARD_REASONS = (
        Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason,
    )

    def eventFilter(self, obj, ev) -> bool:
        if not isinstance(obj, QWidget):
            return False
        if ev.type() == QEvent.FocusIn and isinstance(ev, QFocusEvent):
            kb = ev.reason() in self._KEYBOARD_REASONS
            obj.setProperty("kbFocus", kb)
            obj.style().unpolish(obj)
            obj.style().polish(obj)
        elif ev.type() == QEvent.FocusOut:
            obj.setProperty("kbFocus", False)
            obj.style().unpolish(obj)
            obj.style().polish(obj)
        return False


def install_focus_indicator(app):
    """在 QApplication 上安装一次键盘焦点指示。"""
    if getattr(app, "_focus_filter", None) is None:
        flt = KeyboardFocusFilter(app)
        app._focus_filter = flt
        app.installEventFilter(flt)


def apply_line_height(edit: QTextEdit, factor: float = 1.5):
    """给文本编辑器设置 1.5 倍行距（在载入内容后调用，不污染撤销栈）。"""
    doc = edit.document()
    undo = doc.isUndoRedoEnabled()
    doc.setUndoRedoEnabled(False)
    cursor = QTextCursor(doc)
    cursor.select(QTextCursor.Document)
    fmt = QTextBlockFormat()
    fmt.setLineHeight(float(int(factor * 100)),
                      int(QTextBlockFormat.ProportionalHeight.value))
    cursor.mergeBlockFormat(fmt)
    doc.setUndoRedoEnabled(undo)


class EmptyState(QWidget):
    """空状态：浅蓝线稿图标 + 一句说明，给空白页一个视觉锚点。"""

    def __init__(self, svg: str, text: str, parent=None):
        super().__init__(parent)
        self.setFixedHeight(192)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        v.addStretch(1)
        icon = QLabel()
        icon.setAlignment(Qt.AlignCenter)
        icon.setPixmap(icons.render_pixmap(svg, 48, COLOR_ACCENT_LINE))
        v.addWidget(icon)
        self._label = QLabel(text)
        self._label.setAlignment(Qt.AlignCenter)
        self._label.setWordWrap(True)
        self._label.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_BODY}px; background:transparent;")
        v.addWidget(self._label)
        v.addStretch(1)

    def set_text(self, text: str):
        self._label.setText(text)


def _wrap_cut(text: str, fm: QFontMetrics, width: int) -> int:
    """返回第一行能容纳的字符数（按字符宽度累加，兼容中英混排）。"""
    n = 0
    w = 0
    for ch in text:
        cw = fm.horizontalAdvance(ch)
        if n > 0 and w + cw > width:
            break
        w += cw
        n += 1
    return max(1, n)


def elide_multiline(text: str, fm: QFontMetrics, width: int, max_lines: int) -> str:
    """按宽度把文本断成最多 max_lines 行，末行超出加省略号。"""
    if not text or width <= 0 or max_lines <= 0:
        return text or ""
    lines: list[str] = []
    remaining = text
    for i in range(max_lines):
        if not remaining:
            break
        if i == max_lines - 1:
            if fm.horizontalAdvance(remaining) <= width:
                lines.append(remaining)
            else:
                lines.append(fm.elidedText(remaining, Qt.ElideRight, width))
            remaining = ""
        else:
            cut = _wrap_cut(remaining, fm, width)
            lines.append(remaining[:cut])
            remaining = remaining[cut:].lstrip()
    return "\n".join(lines)


class ElidedLabel(QLabel):
    """标题标签：最多 max_lines 行，超出在末行加省略号，悬停看全文。"""

    def __init__(self, text: str = "", max_lines: int = 2, parent=None):
        super().__init__(parent)
        self._max_lines = max(1, int(max_lines))
        self._full = ""
        self.setWordWrap(False)
        self.setTextFormat(Qt.PlainText)
        self.set_text(text)

    def set_text(self, text: str):
        self._full = text or ""
        self.setToolTip(self._full)
        self._relayout()

    def setText(self, text: str):  # noqa: N802 - 兼容 QLabel API
        self.set_text(text)

    def _relayout(self):
        new = elide_multiline(
            self._full, self.fontMetrics(), self.width(), self._max_lines)
        if new != self.text():
            super().setText(new)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._relayout()


class LoadingState(QWidget):
    """加载状态：浅蓝图标 + 文案，明确告知正在处理，而非卡死。"""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.setFixedHeight(192)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        v.addStretch(1)
        icon = QLabel()
        icon.setAlignment(Qt.AlignCenter)
        icon.setPixmap(icons.render_pixmap(icons.LIGHTBULB, 48, COLOR_ACCENT_LINE))
        v.addWidget(icon)
        label = QLabel(text)
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        label.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_BODY}px; background:transparent;")
        v.addWidget(label)
        v.addStretch(1)


class ErrorState(QWidget):
    """错误状态：图标 + 自然语言说明（问题 + 解决办法） + 可选重试。"""

    retry = Signal()

    def __init__(self, title: str, hint: str, retry_text: str | None = None,
                 parent=None):
        super().__init__(parent)
        self.setFixedHeight(216)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        v.addStretch(1)
        icon = QLabel()
        icon.setAlignment(Qt.AlignCenter)
        icon.setPixmap(icons.render_pixmap(icons.CLOSE, 48, COLOR_DANGER))
        v.addWidget(icon)
        t = QLabel(title)
        t.setAlignment(Qt.AlignCenter)
        t.setWordWrap(True)
        t.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_BODY}px; font-weight:600;"
            "background:transparent; border:none;")
        v.addWidget(t)
        h = QLabel(hint)
        h.setAlignment(Qt.AlignCenter)
        h.setWordWrap(True)
        h.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:12px; background:transparent;"
            "border:none;")
        v.addWidget(h)
        self._retry = None
        if retry_text:
            self._retry = QPushButton(retry_text)
            self._retry.setObjectName("Ghost")
            self._retry.setCursor(Qt.PointingHandCursor)
            self._retry.setMinimumHeight(36)
            self._retry.clicked.connect(self.retry.emit)
            v.addWidget(self._retry, 0, Qt.AlignCenter)
        v.addStretch(1)


class FlowLayout(QLayout):
    """按可用宽度自动换行的布局，用于数量不定的标签圆片。"""

    def __init__(self, parent=None, spacing: int = 8):
        super().__init__(parent)
        self._items = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientations(Qt.Orientation(0))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect, test_only):
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = area.x(), area.y(), 0
        spacing = self.spacing()
        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + spacing
            if next_x - spacing > area.right() and line_h > 0:
                x = area.x()
                y += line_h + spacing
                next_x = x + hint.width() + spacing
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y() + m.bottom()


# ---------- 圆角对话框 ----------
class ConfirmDialog(QDialog):
    """圆角确认弹窗：删除 / 取消询问等。危险操作只红字，不用红底大按钮。"""

    def __init__(self, title: str, message: str,
                 confirm_text: str | None = None, cancel_text: str | None = None,
                 danger: bool = False, parent=None):
        super().__init__(parent)
        confirm_text = confirm_text or tr("确认", "OK")
        cancel_text = cancel_text or tr("取消", "Cancel")
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setFixedWidth(360)
        self._prev_focus = QApplication.focusWidget()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        card = QFrame(self)
        card.setObjectName("Card")
        card.setStyleSheet(f"""
            QFrame#Card {{
                background: {COLOR_BG};
                border: 1px solid {COLOR_BORDER};
                border-radius: {DIALOG_RADIUS}px;
            }}
        """)
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(SHADOW_BLUR)
        shadow.setOffset(SHADOW_OFFSET_X, SHADOW_OFFSET_Y)
        shadow.setColor(QColor(0, 0, 0, SHADOW_ALPHA))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(16)

        t = QLabel(title)
        t.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:17px; font-weight:600;"
            "background:transparent; border:none;")
        lay.addWidget(t)
        m = QLabel(message)
        m.setWordWrap(True)
        m.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:12px;"
            "background:transparent; border:none;")
        lay.addWidget(m)

        row = QHBoxLayout()
        row.setSpacing(8)
        cancel = QPushButton(cancel_text)
        cancel.setObjectName("Ghost")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.setMinimumHeight(40)
        cancel.clicked.connect(self.reject)
        confirm = QPushButton(confirm_text)
        if danger:
            confirm.setObjectName("Danger")
        confirm.setCursor(Qt.PointingHandCursor)
        confirm.setMinimumHeight(40)
        confirm.clicked.connect(self.accept)
        row.addWidget(cancel); row.addWidget(confirm)
        lay.addLayout(row)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.reject()

    def done(self, result):
        prev = getattr(self, "_prev_focus", None)
        super().done(result)
        if prev is not None:
            QTimer.singleShot(0, prev.setFocus)


class ChoiceDialog(QDialog):
    """二选一弹窗（识字后：直接进库 / 送工坊）。"""
    CHOICE_A = "a"
    CHOICE_B = "b"

    def __init__(self, title: str, a_text: str, a_desc: str,
                 b_text: str, b_desc: str, parent=None):
        super().__init__(parent)
        self.choice = None
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setFixedWidth(420)

        outer = QVBoxLayout(self); outer.setContentsMargins(24, 24, 24, 24)
        card = QFrame(self); card.setObjectName("Card")
        card.setStyleSheet(
            f"QFrame#Card {{ background:{COLOR_BG}; border:1px solid {COLOR_BORDER};"
            f" border-radius:{DIALOG_RADIUS}px; }}")
        sh = QGraphicsDropShadowEffect(card)
        sh.setBlurRadius(SHADOW_BLUR); sh.setOffset(SHADOW_OFFSET_X, SHADOW_OFFSET_Y)
        sh.setColor(QColor(0, 0, 0, SHADOW_ALPHA))
        card.setGraphicsEffect(sh); outer.addWidget(card)

        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(12)
        t = QLabel(title)
        t.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:17px; font-weight:600;"
            "background:transparent; border:none;")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)

        def make_btn(text, desc, primary, which):
            b = QPushButton()
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(72)
            if primary:
                b.setStyleSheet(f"""
                    QPushButton {{ background:{COLOR_PRIMARY}; color:{COLOR_ON_PRIMARY}; border:none;
                                   border-radius:{BTN_RADIUS}px; text-align:left;
                                   padding:8px 16px; }}
                    QPushButton:hover {{ background:{COLOR_PRIMARY_HOVER}; }}
                    QPushButton:pressed {{ background:{COLOR_PRIMARY_PRESSED}; }}
                    QPushButton:disabled {{ background:{COLOR_SURFACE_DEEP};
                                            color:{COLOR_MUTED}; }}
                """)
                col = COLOR_ON_PRIMARY; mut = COLOR_PRIMARY_SOFT
            else:
                b.setStyleSheet(f"""
                    QPushButton {{ background:{COLOR_BG}; color:{COLOR_TEXT};
                                   border:1px solid {COLOR_BORDER};
                                   border-radius:{BTN_RADIUS}px; text-align:left;
                                   padding:8px 16px; }}
                    QPushButton:hover {{ background:{COLOR_SURFACE}; }}
                    QPushButton:pressed {{ background:{COLOR_SURFACE_DEEP}; }}
                    QPushButton:disabled {{ background:{COLOR_SURFACE};
                                            color:{COLOR_MUTED}; }}
                """)
                col = COLOR_TEXT; mut = COLOR_MUTED
            lay2 = QVBoxLayout(b)
            lay2.setContentsMargins(16, 8, 16, 8)
            lay2.setSpacing(8)
            t1 = QLabel(text)
            t1.setStyleSheet(
                f"color:{col}; font-size:15px; font-weight:600;"
                "background:transparent; border:none;")
            t2 = QLabel(desc)
            t2.setStyleSheet(
                f"color:{mut}; font-size:12px;"
                "background:transparent; border:none;")
            lay2.addWidget(t1); lay2.addWidget(t2)
            b.clicked.connect(lambda: self._pick(which))
            return b

        lay.addWidget(make_btn(a_text, a_desc, True, self.CHOICE_A))
        lay.addWidget(make_btn(b_text, b_desc, False, self.CHOICE_B))
        cancel = QPushButton(tr("取消", "Cancel"))
        cancel.setObjectName("Ghost")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.setMinimumHeight(40)
        cancel.clicked.connect(self.reject)
        lay.addWidget(cancel, alignment=Qt.AlignCenter)

    def _pick(self, which):
        self.choice = which
        self.accept()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.reject()


class EnLabel(QLabel):
    """英文装饰小标签：全大写、字距略放宽、次级灰，只做层级提示。"""

    def __init__(self, text: str, size: int = FONT_EN_LABEL,
                 color: str = COLOR_EN_LABEL, parent=None):
        super().__init__(text.upper(), parent)
        self.setObjectName("EnLabel")
        self.setStyleSheet(
            f"color:{color}; background:transparent; border:none;"
            f" font-size:{size}px; font-weight:500;")
        f = self.font()
        f.setPixelSize(size)
        f.setLetterSpacing(QFont.AbsoluteSpacing, LETTER_SPACING_EN)
        self.setFont(f)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)


class StatusTag(QLabel):
    """统一状态小标签：细边框 + 小字号，参数全部来自 config token。"""

    _TONES = {
        "neutral": (COLOR_TAG_TEXT, COLOR_TAG_BORDER),
        "accent": (COLOR_PRIMARY, COLOR_TAG_ACCENT_BORDER),
        "danger": (COLOR_DANGER, COLOR_TAG_DANGER_BORDER),
    }

    def __init__(self, text: str = "", tone: str = "neutral", parent=None):
        super().__init__(text, parent)
        self.setObjectName("StatusTag")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAlignment(Qt.AlignCenter)
        self.set_tone(tone)

    def set_tone(self, tone: str):
        fg, border = self._TONES.get(tone, self._TONES["neutral"])
        self.setStyleSheet(
            f"QLabel#StatusTag {{ color:{fg}; background:{COLOR_TAG_BG};"
            f" border:1px solid {border}; border-radius:{TAG_RADIUS}px;"
            f" padding:{TAG_PAD_V}px {TAG_PAD_H}px; font-size:{TAG_FONT}px; }}")


class IndexLabel(QLabel):
    """列表两位编号：等宽字体 + 固定列宽，保证所有条目左边缘对齐。"""

    def __init__(self, index: int, parent=None):
        super().__init__(f"{index:02d}", parent)
        self.setFixedWidth(LIST_NUM_WIDTH)
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setStyleSheet(
            f"color:{COLOR_MUTED}; background:transparent; border:none;"
            f" font-size:{FONT_NUM}px;")
        f = QFont(FONT_FAMILY_MONO)
        f.setPixelSize(FONT_NUM)
        f.setLetterSpacing(QFont.AbsoluteSpacing, 0.5)
        self.setFont(f)


def hairline(horizontal: bool = True) -> QFrame:
    """1px 浅灰细线，用于列表分栏/分条。"""
    line = QFrame()
    if horizontal:
        line.setFixedHeight(HAIRLINE)
    else:
        line.setFixedWidth(HAIRLINE)
    line.setStyleSheet(f"background:{COLOR_HAIRLINE}; border:none;")
    return line
