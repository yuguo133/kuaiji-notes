"""KJ 品牌标记：C 形圆环包住小写 j，添一笔斜笔，读成 KJ。

同一份 SVG 用于三处：应用图标 / 悬浮窗 / 启动画面。
唯一源文件为 app/assets/kj.svg；PNG 与 ICO 均由该文件导出。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import (
    QColor, QGuiApplication, QIcon, QLinearGradient, QPixmap, QPainter,
)
from PySide6.QtSvg import QSvgRenderer

from .config import COLOR_PRIMARY, FLOAT_BALL_GRADIENT

KJ_SVG_PATH = Path(__file__).resolve().parent / "assets" / "kj.svg"
ASSET_DIR = Path(__file__).resolve().parent / "assets"

# 悬浮球用的那套位图标记：白字 / 蓝字，都是透明底
MARK_LIGHT = "kj_mark_light.png"   # 白标记 + 青行星，配深底
MARK_DARK = "kj_mark_dark.png"     # 蓝标记，配浅底


def asset_path(name: str) -> str:
    """assets 目录下某个资源的绝对路径（找不到时返回原样，交给调用方兜底）。"""
    p = ASSET_DIR / name
    return str(p) if p.exists() else str(KJ_SVG_PATH)


def _tinted_svg(color: str) -> str:
    return KJ_SVG_PATH.read_text(encoding="utf-8").replace(COLOR_PRIMARY, color)


def _dpr() -> float:
    try:
        app = QGuiApplication.instance()
        if app is None:
            return 1.0
        scr = app.primaryScreen()
        d = float(scr.devicePixelRatio()) if scr is not None else 1.0
        return d if d > 0 else 1.0
    except Exception:
        return 1.0


def render_kj_pixmap(size: int, color: str = COLOR_PRIMARY) -> QPixmap:
    """渲染 KJ 标记到指定尺寸的 QPixmap（保留透明背景）。

    按物理像素渲染再标回 DPR，高缩放屏上不会糊。
    """
    dpr = _dpr()
    px = max(1, int(round(size * dpr)))
    svg = QByteArray(_tinted_svg(color).encode("utf-8"))
    renderer = QSvgRenderer(svg)
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
    renderer.render(painter)
    painter.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def render_mark_pixmap(size: int, on_dark: bool = False) -> QPixmap:
    """位图标记（C + J + 括号型 K + 行星），透明背景，按 DPR 渲染。"""
    dpr = _dpr()
    px = max(1, int(round(size * dpr)))
    pm = QPixmap(asset_path(MARK_LIGHT if on_dark else MARK_DARK))
    if pm.isNull():
        return render_kj_pixmap(size)
    pm = pm.scaled(px, px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    pm.setDevicePixelRatio(dpr)
    return pm


def render_app_icon(size: int = 256) -> QIcon:
    """应用图标 = 渐变蓝球 + 白标记，任务栏深浅背景下都认得出。"""
    dpr = _dpr()
    px = max(8, int(round(size * dpr)))
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    g = QLinearGradient(0, 0, px, px)
    g.setColorAt(0.0, QColor(FLOAT_BALL_GRADIENT[0]))
    g.setColorAt(0.55, QColor(FLOAT_BALL_GRADIENT[1]))
    g.setColorAt(1.0, QColor(FLOAT_BALL_GRADIENT[2]))
    p.setBrush(g)
    p.setPen(Qt.NoPen)
    p.drawEllipse(QRectF(0, 0, px, px))
    side = int(px * 0.66)
    mark = QPixmap(asset_path(MARK_LIGHT)).scaled(
        side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    p.drawPixmap((px - mark.width()) // 2, (px - mark.height()) // 2, mark)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return QIcon(pm)


def render_kj_icon(size: int = 64, color: str = COLOR_PRIMARY) -> QIcon:
    if color == COLOR_PRIMARY:
        return QIcon(str(KJ_SVG_PATH))
    return QIcon(render_kj_pixmap(size, color))


def kj_svg_string(color: str = COLOR_PRIMARY) -> str:
    return _tinted_svg(color)
