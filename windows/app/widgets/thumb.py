"""圆角图片控件：缩略图 / 原图预览，等比裁切填充。

性能要点：列表里一张卡片只有 72 逻辑像素，旧实现每次 paintEvent 都把
2560×1600 的原图用 SmoothTransformation 缩一遍——滚动一下就重算，几十张卡片
直接卡住。现在改成：
1. 解码时就按目标尺寸缩（QImageReader.setScaledSize），不在内存里留大图；
2. 裁切结果按 (路径, 尺寸, DPR) 缓存，paintEvent 只 drawPixmap，不再缩放；
3. 缓存位图按物理像素生成并标回 DPR，150% 屏上圆角与细节是清晰的原生像素。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QRectF, QSize, QPointF
from PySide6.QtGui import QColor, QImageReader, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QWidget, QSizePolicy

from ..config import COLOR_SURFACE

# 缓存上限按条目数控制，超了就整体清空（列表场景几十张，清一次代价可忽略）
_MAX_CACHE = 96
_SCALED_CACHE: dict[tuple, QPixmap] = {}


def _dpr_of(widget) -> float:
    try:
        d = widget.devicePixelRatioF()
        return d if d and d > 0 else 1.0
    except Exception:
        return 1.0


def load_cover(path: str, w: int, h: int, dpr: float = 1.0) -> QPixmap:
    """把图片按 cover 方式装进 w*h（逻辑像素），返回带 DPR 的 QPixmap。

    解码阶段就缩到需要的尺寸，避免把原图整张读进内存。
    """
    if not path:
        return QPixmap()
    tw, th = max(1, int(round(w * dpr))), max(1, int(round(h * dpr)))
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    src = reader.size()
    if src.isValid() and src.width() > 0 and src.height() > 0:
        scale = max(tw / src.width(), th / src.height())
        if scale < 1.0:
            reader.setScaledSize(QSize(max(1, int(src.width() * scale)),
                                       max(1, int(src.height() * scale))))
    img = reader.read()
    if img.isNull():
        return QPixmap()
    pm = QPixmap.fromImage(img)
    # 等比裁切到目标区域中心
    pw, ph = pm.width(), pm.height()
    scale = max(tw / pw, th / ph)
    cw = min(pw, max(1, int(round(tw / scale))))
    ch = min(ph, max(1, int(round(th / scale))))
    x, y = (pw - cw) // 2, (ph - ch) // 2
    out = pm.copy(x, y, cw, ch).scaled(
        tw, th, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    out.setDevicePixelRatio(dpr)
    return out


def _cached_cover(path: str, w: int, h: int, dpr: float) -> QPixmap:
    key = (path, w, h, round(dpr, 2), "cover")
    pm = _SCALED_CACHE.get(key)
    if pm is None:
        pm = load_cover(path, w, h, dpr)
        if len(_SCALED_CACHE) > _MAX_CACHE:
            _SCALED_CACHE.clear()
        _SCALED_CACHE[key] = pm
    return pm


def load_fit(path: str, w: int, h: int, dpr: float = 1.0) -> QPixmap:
    """整张装进 w*h（逻辑像素）：等比、不裁切、不放大超过 1:1（放大只会糊）。"""
    if not path:
        return QPixmap()
    tw, th = max(1, int(round(w * dpr))), max(1, int(round(h * dpr)))
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    src = reader.size()
    if src.isValid() and src.width() > 0 and src.height() > 0:
        scale = min(tw / src.width(), th / src.height(), dpr)
        reader.setScaledSize(QSize(max(1, int(round(src.width() * scale))),
                                   max(1, int(round(src.height() * scale)))))
    img = reader.read()
    if img.isNull():
        return QPixmap()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(dpr)
    return pm


def _cached_fit(path: str, w: int, h: int, dpr: float) -> QPixmap:
    key = (path, w, h, round(dpr, 2), "fit")
    pm = _SCALED_CACHE.get(key)
    if pm is None:
        pm = load_fit(path, w, h, dpr)
        if len(_SCALED_CACHE) > _MAX_CACHE:
            _SCALED_CACHE.clear()
        _SCALED_CACHE[key] = pm
    return pm


def image_ratio(path: str) -> float:
    """宽/高；读不到就当 16:10。"""
    try:
        reader = QImageReader(path)
        reader.setAutoTransform(True)
        s = reader.size()
        if s.isValid() and s.height() > 0:
            return s.width() / s.height()
    except Exception:  # noqa: BLE001
        pass
    return 1.6


class RoundedImage(QWidget):
    def __init__(self, path: str | None = None, radius: int = 10,
                 fixed: int | None = None, parent=None, fit: str = "cover"):
        super().__init__(parent)
        self._radius = radius
        self._path = path or ""
        self._fit = fit                 # cover=铺满裁边（缩略图）/ fit=整张装进去（看原图）
        self._pix = QPixmap()          # 兼容旧接口的占位位图
        self._empty_text = "无原图"
        if fixed:
            self.setFixedSize(fixed, fixed)
        else:
            self.setMinimumHeight(120)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_image(self, path: str | None):
        self._path = path or ""
        self.update()

    def has_image(self) -> bool:
        return bool(self._path)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(rect, self._radius, self._radius)
        p.setClipPath(clip)
        if not self._path:
            p.fillPath(clip, QColor(COLOR_SURFACE))
            p.end()
            return
        dpr = _dpr_of(self)
        if self._fit == "fit":
            # 看原图：整张等比装进去，居中，不裁不放大
            pm = _cached_fit(self._path, self.width(), self.height(), dpr)
            if pm.isNull():
                p.fillPath(clip, QColor(COLOR_SURFACE))
            else:
                k = pm.devicePixelRatio() or 1.0
                lw, lh = pm.width() / k, pm.height() / k
                p.drawPixmap(QPointF((self.width() - lw) / 2,
                                     (self.height() - lh) / 2), pm)
            p.end()
            return
        pm = _cached_cover(self._path, self.width(), self.height(), dpr)
        if pm.isNull():
            p.fillPath(clip, QColor(COLOR_SURFACE))
        else:
            # 位图已是目标尺寸，直接贴，不再缩放
            p.drawPixmap(0, 0, pm)
        p.end()