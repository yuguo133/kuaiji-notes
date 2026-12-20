"""统一的过渡动效。

三条硬规矩（都是前面踩过的坑）：
1. 不用自绘 QGraphicsEffect —— 控件一旦被要求走离屏位图再合成，自绘的
   effect 会拿到空图，屏幕上的按钮整块变白。这里只用 Qt 内置的
   QGraphicsOpacityEffect，并保证动画结束就摘掉。
2. 位移不用 effect 实现，直接动控件的 pos/geometry，成本几乎为零。
3. 扫光、光带这类装饰走纯绘制（paintEvent），不影响被覆盖控件的绘制路径。

对外只有四个入口：fade_slide / sweep / stagger_cards / dialog_in。
"""
from __future__ import annotations

from PySide6.QtCore import (
    Qt, QPoint, QRectF, QPropertyAnimation, QEasingCurve, Property, QTimer,
)
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

from ..config import (  # primary 取自设计 token
    COLOR_PRIMARY, system_animations_enabled,
    ANIM_PAGE, ANIM_SWEEP, ANIM_TOAST_IN, SLIDE_PX,
)

_PR = QColor(COLOR_PRIMARY)


def _stop_quietly(anim):
    try:
        if anim is not None:
            anim.stop()
    except (RuntimeError, TypeError):
        pass


def prepare_slide(widget, dx: int = 0, dy: int = SLIDE_PX) -> bool:
    """把控件摆到"入场前"的状态：透明 + 偏移，但先不播动画。

    为什么要拆成两步：新页面刚换上来时，卡片还没建、布局还没算，
    这时候就开始淡入，动画会全耗在"白屏"上，用户看到的是先白一下、
    内容再"啪"地出现。所以先同步把透明度压到 0（避免首帧闪一下），
    等这一帧画完了再 play_slide，动画才真正作用在看得见的内容上。
    """
    if widget is None or not system_animations_enabled():
        return False
    try:
        _stop_quietly(getattr(widget, "_fx_fade", None))
        _stop_quietly(getattr(widget, "_fx_pos", None))

        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.0)
        widget.setGraphicsEffect(effect)

        home = widget.pos()
        widget._fx_home = home
        widget._fx_offset = (dx, dy)
        if dx or dy:
            widget.move(home.x() + dx, home.y() + dy)
        return True
    except RuntimeError:
        return False


def play_slide(widget, duration: int = ANIM_PAGE) -> None:
    """配合 prepare_slide：淡入 + 滑回原位，结束摘掉 effect。"""
    if widget is None or not system_animations_enabled():
        return
    try:
        effect = widget.graphicsEffect()
        if effect is None:
            return
        home = getattr(widget, "_fx_home", widget.pos())
        dx, dy = getattr(widget, "_fx_offset", (0, 0))

        anim = QPropertyAnimation(effect, b"opacity", widget)
        anim.setDuration(duration)
        anim.setStartValue(effect.opacity())
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)

        if dx or dy:
            pos_anim = QPropertyAnimation(widget, b"pos", widget)
            pos_anim.setDuration(duration)
            pos_anim.setStartValue(widget.pos())
            pos_anim.setEndValue(home)
            pos_anim.setEasingCurve(QEasingCurve.OutCubic)
            pos_anim.start(QPropertyAnimation.DeleteWhenStopped)
            widget._fx_pos = pos_anim

        def _done():
            try:
                widget.setGraphicsEffect(None)
                if dx or dy:
                    widget.move(home)
            except RuntimeError:
                pass
            widget._fx_fade = None

        anim.finished.connect(_done)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        widget._fx_fade = anim
    except RuntimeError:
        pass


def fade_slide(widget, dx: int = 0, dy: int = SLIDE_PX,
               duration: int = ANIM_PAGE) -> None:
    """一步到位版：立刻淡入 + 上浮（给布局里已经摆好的控件用，比如卡片）。"""
    if prepare_slide(widget, dx=dx, dy=dy):
        play_slide(widget, duration=duration)


class SweepOverlay(QWidget):
    """切页时盖在内容区上的一层极淡光幕，自下往上扫过后消失。

    观感：底部一条 1.6px 蓝线带着 26px 的渐隐光带往上走，同时整层薄纱
    （4% 的冷灰蓝）退掉。约 260ms，不挡鼠标、不抢焦点。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self._p = 0.0
        self._anim = None

    # --- property ---
    def _get_p(self):
        return self._p

    def _set_p(self, v):
        self._p = v
        self.update()

    progress = Property(float, _get_p, _set_p)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        prog = max(0.0, min(1.0, self._p))
        fade = 1.0 - prog

        # ① 薄纱：整层压一点点冷色，随扫光退掉
        veil = int(12 * fade)
        if veil > 0:
            p.fillRect(self.rect(), QColor(214, 226, 242, veil))

        # ② 光带 + 细线。两头淡出，中间最亮 —— 看起来是一道光扫过去，
        #    而不是横贯全宽的分隔线。
        y = h * fade
        band = 28
        if 0.0 <= y <= h:
            edge = QLinearGradient(0, 0, w, 0)
            edge.setColorAt(0.0, QColor(_PR.red(), _PR.green(), _PR.blue(), 0))
            edge.setColorAt(0.28, QColor(_PR.red(), _PR.green(), _PR.blue(), int(32 * fade)))
            edge.setColorAt(0.5, QColor(_PR.red(), _PR.green(), _PR.blue(), int(52 * fade)))
            edge.setColorAt(0.72, QColor(_PR.red(), _PR.green(), _PR.blue(), int(32 * fade)))
            edge.setColorAt(1.0, QColor(_PR.red(), _PR.green(), _PR.blue(), 0))
            p.fillRect(QRectF(0, y - band, w, band), QBrush(edge))

            line = QLinearGradient(0, 0, w, 0)
            line.setColorAt(0.0, QColor(_PR.red(), _PR.green(), _PR.blue(), 0))
            line.setColorAt(0.24, QColor(_PR.red(), _PR.green(), _PR.blue(), int(80 * fade)))
            line.setColorAt(0.5, QColor(_PR.red(), _PR.green(), _PR.blue(), int(170 * fade)))
            line.setColorAt(0.76, QColor(_PR.red(), _PR.green(), _PR.blue(), int(80 * fade)))
            line.setColorAt(1.0, QColor(_PR.red(), _PR.green(), _PR.blue(), 0))
            p.fillRect(QRectF(0, y - 0.9, w, 1.8), QBrush(line))
        p.end()

    def play(self, duration: int = ANIM_SWEEP) -> "SweepOverlay":
        parent = self.parentWidget()
        if parent is None or not system_animations_enabled():
            self.deleteLater()
            return self
        self.setGeometry(parent.rect())
        self.show()
        self.raise_()
        anim = QPropertyAnimation(self, b"progress", self)
        anim.setDuration(duration)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutQuad)
        anim.finished.connect(self._done)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        self._anim = anim
        return self

    def _done(self):
        parent = self.parentWidget()
        if parent is not None and getattr(parent, "_fx_sweep", None) is self:
            parent._fx_sweep = None
        self.hide()
        self.deleteLater()


def sweep(parent) -> None:
    """在 parent 上播一次扫光（同一时刻只留一层）。"""
    if parent is None or not system_animations_enabled():
        return
    old = getattr(parent, "_fx_sweep", None)
    if old is not None:
        try:
            old.hide()
            old.deleteLater()
        except RuntimeError:
            pass
        parent._fx_sweep = None
    try:
        parent._fx_sweep = SweepOverlay(parent).play()
    except RuntimeError:
        parent._fx_sweep = None


def stagger_cards(widgets, limit: int = 10, step: int = 18,
                  duration: int = 140) -> None:
    """列表首屏入场：前 limit 张卡片依次淡入。

    只做透明度，不动位置 —— 卡片在布局里，动 pos 会和布局抢位置，
    出现卡片叠在一起的错帧（第一版就是这么翻车的）。只做首屏，滚动加载
    的批次不做，免得拖慢拖动。
    """
    if not system_animations_enabled():
        return
    for i, w in enumerate(list(widgets)[:limit]):
        QTimer.singleShot(i * step, lambda w=w: fade_slide(
            w, dx=0, dy=0, duration=duration))


def dialog_in(dialog, duration: int = 160) -> None:
    """对话框入场：窗口整体淡入 + 从下 8px 浮起。"""
    if dialog is None or not system_animations_enabled():
        return
    try:
        start = dialog.pos()
        dialog.move(start.x(), start.y() + 8)
        dialog.setWindowOpacity(0.0)
        anim = QPropertyAnimation(dialog, b"windowOpacity", dialog)
        anim.setDuration(duration)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        pos_anim = QPropertyAnimation(dialog, b"pos", dialog)
        pos_anim.setDuration(duration)
        pos_anim.setStartValue(QPoint(start.x(), start.y() + 8))
        pos_anim.setEndValue(start)
        pos_anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        pos_anim.start(QPropertyAnimation.DeleteWhenStopped)
        dialog._fx_fade = anim
        dialog._fx_pos = pos_anim
    except RuntimeError:
        pass