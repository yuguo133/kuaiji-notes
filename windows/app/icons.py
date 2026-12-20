"""统一风格的线条图标（2px、圆头、圆角、currentColor 可着色）。

全部使用 24x24 viewBox 的 SVG 路径，不使用字体字符或 emoji。
"""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPixmap, QPainter
from PySide6.QtSvg import QSvgRenderer

from .config import COLOR_MUTED, COLOR_PRIMARY, COLOR_TEXT

VIEW = 'xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none"'


def _wrap(body: str, *, stroke: float = 2) -> str:
    return (f'<svg {VIEW} stroke="currentColor" stroke-width="{stroke}" '
            f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>')


# ---------- 导航：笔 / 扳手 / 书架 ----------
PEN_LINE = _wrap('<path d="M4 20l4-1 11-11-3-3L5 16l-1 4z"/>'
                 '<path d="M13.5 6.5l3 3M14.5 4.5l2-2 5 5-2 2"/>')
TOOL_LINE = _wrap('<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.3 2.3-2-2 2.3-2.3z"/>')
SHELF_LINE = _wrap('<path d="M4 4h16M4 12h16M4 20h16M4 4v16M20 4v16"/>'
                   '<path d="M8 5v6M12 5v6M16 13l-2 6"/>')





# ---------- 其余线条图标 ----------
LIGHTBULB = _wrap('<path d="M9 18h6"/><path d="M10 21h4"/>'
                  '<path d="M12 3a6 6 0 0 0-3.5 10.9c.5.4.8 1 .9 1.6h5.2c.1-.6.4-1.2.9-1.6A6 6 0 0 0 12 3z"/>')
PLUS = _wrap('<path d="M12 5v14M5 12h14"/>', stroke=3)
BACK = _wrap('<path d="M15 18l-6-6 6-6"/>')
CHECK = _wrap('<path d="M5 12l5 5 9-11"/>')
TRASH = _wrap('<path d="M4 7h16"/><path d="M9 7V4h6v3"/>'
              '<path d="M6 7l1 13h10l1-13"/>')
PIN = _wrap('<path d="M9 4h6l-1 5 3 3v2H7v-2l3-3-1-5z"/>'
            '<path d="M12 14v6"/>')
SEARCH = _wrap('<circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/>')
GEAR = _wrap('<circle cx="12" cy="12" r="3"/>'
             '<path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 0 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 0 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 0 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 0 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>')
DOTS_V = _wrap('<circle cx="12" cy="5" r="1.6" fill="currentColor" stroke="none"/>'
               '<circle cx="12" cy="12" r="1.6" fill="currentColor" stroke="none"/>'
               '<circle cx="12" cy="19" r="1.6" fill="currentColor" stroke="none"/>')
IMAGE = _wrap('<rect x="3" y="4" width="18" height="16" rx="2"/>'
              '<circle cx="8.5" cy="9.5" r="1.8"/>'
              '<path d="M21 16l-5-5L5 20"/>')
TAG = _wrap('<path d="M3 12V4h8l10 10-8 8L3 12z"/><circle cx="7.5" cy="7.5" r="1.4" fill="currentColor" stroke="none"/>')
UNDO = _wrap('<path d="M9 14L4 9l5-5"/>'
             '<path d="M4 9h11a6 6 0 0 1 0 12h-3"/>')
CLOSE = _wrap('<path d="M6 6l12 12M18 6L6 18"/>')
MERGE = _wrap('<path d="M7 4v7a4 4 0 0 0 4 4h6"/><path d="M14 12l3 3-3 3"/>'
              '<path d="M17 4v3"/>')
CHEVRON_DOWN = _wrap('<path d="M6 9l6 6 6-6"/>')
CHEVRON_UP = _wrap('<path d="M6 15l6-6 6 6"/>')
TEXT = _wrap('<path d="M5 5h14v3H5z"/><path d="M12 8v11"/><path d="M9 19h6"/>')
PDF = _wrap('<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>')
MORE_H = _wrap('<circle cx="5" cy="12" r="1.6" fill="currentColor" stroke="none"/>'
               '<circle cx="12" cy="12" r="1.6" fill="currentColor" stroke="none"/>'
               '<circle cx="19" cy="12" r="1.6" fill="currentColor" stroke="none"/>')
CHART = _wrap('<path d="M4 4v16h16"/><path d="M7.5 15l3.5-4 3 3 4.5-6"/>'
              '<circle cx="7.5" cy="15" r="1.2" fill="currentColor" stroke="none"/>'
              '<circle cx="18.5" cy="8" r="1.2" fill="currentColor" stroke="none"/>')
TABLE = _wrap('<rect x="3" y="5" width="18" height="14" rx="2"/>'
              '<path d="M3 10h18M9 10v9M15 10v9"/>')


def _dpr() -> float:
    """当前屏幕的缩放比；必须在有 QGuiApplication 之后取。"""
    try:
        app = QGuiApplication.instance()
        if app is None:
            return 1.0
        scr = app.primaryScreen()
        d = float(scr.devicePixelRatio()) if scr is not None else 1.0
        return d if d > 0 else 1.0
    except Exception:
        return 1.0


@lru_cache(maxsize=512)
def _render_cached(svg: str, size: int, color: str, dpr: float) -> QPixmap:
    px = max(1, int(round(size * dpr)))
    s = QByteArray(svg.replace("currentColor", color).encode("utf-8"))
    renderer = QSvgRenderer(s)
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    p.setRenderHint(QPainter.TextAntialiasing, True)
    renderer.render(p)
    p.end()
    # 按物理像素绘制后再标回 DPR：150% 屏上图标是原生清晰，而不是放大糊掉
    pm.setDevicePixelRatio(dpr)
    return pm


def render_pixmap(svg: str, size: int = 22, color: str = COLOR_MUTED) -> QPixmap:
    return _render_cached(svg, int(size), color, _dpr())


def render_icon(svg: str, size: int = 22, color: str = COLOR_MUTED) -> QIcon:
    return QIcon(render_pixmap(svg, size, color))
