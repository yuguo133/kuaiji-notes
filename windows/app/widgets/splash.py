"""启动页：整屏底色 + 细弧转一圈 + 标记淡入 → 底色淡出交给主窗口。

时序（都是定过的）：
- 0–200ms    标记淡入 + 从 0.92 长到 1；细弧淡入，1.8px，1.1 秒转一圈
- 0–700ms    弧长 100° → 220° → 360°，像"充能到满"
- 700–780ms  弧先退干净（80ms），不留尾巴
- 780–900ms  标记淡出
- 900ms      发 covered：主窗口在底下开始 280ms 淡入
- 900–1200ms 整屏底色淡出（300ms）→ 启动页消失

底色跟主题：蓝白主题是白，深色主题是近黑。整屏铺满，不是透明底——
透明底会让桌面图标直接透出来，看着像画糊了。
"""
from __future__ import annotations

from PySide6.QtCore import (
    Qt, QRect, QRectF, QPoint, QPropertyAnimation, QEasingCurve, Property,
    Signal, QTimer,
)
from PySide6.QtGui import QPainter, QColor, QPen
from PySide6.QtWidgets import QWidget

from ..config import COLOR_PRIMARY, COLOR_BG, UI_THEME
from ..icon import render_mark_pixmap


class Splash(QWidget):
    covered = Signal()      # 底色要退了，主窗口可以露面了
    finished = Signal()

    def __init__(self, screen_rect: QRect, color: str = COLOR_PRIMARY, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setGeometry(screen_rect)
        self._color = color
        self._on_dark = (UI_THEME == "dark")
        self._bg = QColor(COLOR_BG) if self._on_dark else QColor("#FFFFFF")
        self._pr = QColor(color)
        self._icon_pix = render_mark_pixmap(220, self._on_dark)
        self._icon_scale = 0.92
        self._icon_opacity = 0.0
        self._arc_len = 100.0
        self._root_opacity = 1.0
        self._ring_opacity = 0.0
        self._spin = 0.0

    # --- properties ---
    def _g_s(self): return self._icon_scale
    def _s_s(self, v): self._icon_scale = v; self.update()
    icon_scale = Property(float, _g_s, _s_s)

    def _g_io(self): return self._icon_opacity
    def _s_io(self, v): self._icon_opacity = v; self.update()
    icon_opacity = Property(float, _g_io, _s_io)

    def _g_arc(self): return self._arc_len
    def _s_arc(self, v): self._arc_len = v; self.update()
    arc_len = Property(float, _g_arc, _s_arc)

    def _g_r(self): return self._root_opacity
    def _s_r(self, v): self._root_opacity = v; self.setWindowOpacity(v); self.update()
    root_opacity = Property(float, _g_r, _s_r)

    def _g_ring(self): return self._ring_opacity
    def _s_ring(self, v): self._ring_opacity = v; self.update()
    ring_opacity = Property(float, _g_ring, _s_ring)

    def _g_spin(self): return self._spin
    def _s_spin(self, v): self._spin = v; self.update()
    spin = Property(float, _g_spin, _s_spin)

    def _icon_logical_size(self) -> float:
        """标记的逻辑边长（pixmap 的 width() 是物理像素）。"""
        try:
            pm = self._icon_pix
            dpr = pm.devicePixelRatio() or 1.0
            return pm.width() / dpr
        except Exception:
            return 220.0

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        cx, cy = w / 2, h / 2
        icon_w = self._icon_logical_size()

        p.fillRect(self.rect(), self._bg)

        # 细弧：只画一段主色弧（不再套整圈底环——标记自己就是 C 形，
        # 再套一圈实线会显得框住，不够干净）
        if self._ring_opacity > 0.001:
            r = icon_w * 0.5 * max(0.6, self._icon_scale) + 40
            box = QRectF(cx - r, cy - r, r * 2, r * 2)
            p.save()
            p.setOpacity(self._ring_opacity)
            angle = -int(self._spin * 360 * 16)
            glow = QPen(QColor(self._pr.red(), self._pr.green(), self._pr.blue(), 46), 5.0)
            glow.setCapStyle(Qt.RoundCap)
            p.setPen(glow)
            p.drawArc(box, angle, -int(self._arc_len * 16))
            arc = QPen(self._pr, 1.8)
            arc.setCapStyle(Qt.RoundCap)
            p.setPen(arc)
            p.drawArc(box, angle, -int(self._arc_len * 16))
            p.restore()

        # 中心标记
        if self._icon_opacity > 0.001:
            p.save()
            p.setOpacity(self._icon_opacity)
            p.translate(cx, cy)
            p.scale(self._icon_scale, self._icon_scale)
            p.drawPixmap(int(-icon_w / 2), int(-icon_w / 2), self._icon_pix)
            p.restore()
        p.end()

    # --- 时间线 ---
    def _anim(self, prop: bytes, ms: int, a: float, b: float, curve) -> QPropertyAnimation:
        anim = QPropertyAnimation(self, prop, self)
        anim.setDuration(ms)
        anim.setStartValue(a)
        anim.setEndValue(b)
        anim.setEasingCurve(curve)
        anim.start(QPropertyAnimation.DeleteWhenStopped)
        return anim

    def start(self):
        self.show()
        self.raise_()

        # ① 标记 200ms 淡入（同时 260ms 从 0.92 长到 1）
        self._anim(b"icon_opacity", 200, 0.0, 1.0, QEasingCurve.OutQuad)
        self._anim(b"icon_scale", 260, 0.92, 1.0, QEasingCurve.OutCubic)

        # ② 细弧淡入 + 匀速转（1.1s/圈）
        self._anim(b"ring_opacity", 200, 0.0, 1.0, QEasingCurve.OutQuad)
        spin = QPropertyAnimation(self, b"spin", self)
        spin.setDuration(1100)
        spin.setStartValue(0.0)
        spin.setEndValue(1.0)
        spin.setLoopCount(-1)
        spin.start(QPropertyAnimation.DeleteWhenStopped)
        self._spin_anim = spin

        # ③ 弧长 100° → 220° → 360°
        self._anim(b"arc_len", 500, 100.0, 220.0, QEasingCurve.OutCubic)
        QTimer.singleShot(500, lambda: self._anim(
            b"arc_len", 200, 220.0, 360.0, QEasingCurve.InOutQuad))

        # ④ 700ms 弧退干净（80ms）→ 780ms 标记淡出 → 900ms 交给主窗口
        QTimer.singleShot(700, self._ring_off)
        QTimer.singleShot(780, lambda: self._anim(
            b"icon_opacity", 120, 1.0, 0.0, QEasingCurve.OutQuad))
        QTimer.singleShot(900, self._hand_over)

    def _ring_off(self):
        try:
            self._spin_anim.stop()
        except Exception:
            pass
        self._anim(b"ring_opacity", 80, 1.0, 0.0, QEasingCurve.OutQuad)

    def _hand_over(self):
        self.covered.emit()
        anim = self._anim(b"root_opacity", 300, 1.0, 0.0, QEasingCurve.InQuad)
        anim.finished.connect(self._on_done)

    def _on_done(self):
        self.hide()
        self.finished.emit()