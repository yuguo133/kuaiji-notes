"""长截图：自动向下滚动、抓屏并拼接成一张长图。

- 从当前选区起点向下滚动抓取，直到画面不再变化（到底）或达到上限
- 用相邻帧的重叠区域做拼接；找不到可靠重叠时明确失败，交给分段识别兜底
- 滚动注入：Windows 用 SendInput 鼠标滚轮；Linux 尝试 xdotool；其余平台优雅失败
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes
import subprocess
import sys

from PySide6.QtCore import QObject, QTimer, QRect, Qt, Signal
from PySide6.QtGui import QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import QApplication

MAX_SEGMENTS = 12
SCROLL_NOTCHES = 3
SETTLE_MS = 300
STEP_MS = 260


def scroll_down_at(global_x: int, global_y: int,
                   notches: int = SCROLL_NOTCHES) -> bool:
    """把指针移到选区中心并向下滚动；成功返回 True。"""
    if sys.platform == "win32":
        try:
            from PySide6.QtGui import QCursor
            # QCursor 会按当前 DPI 换算到物理坐标
            QCursor.setPos(int(global_x), int(global_y))
            # MOUSEEVENTF_WHEEL = 0x0800；负值向下
            ctypes.windll.user32.mouse_event(
                0x0800, 0, 0, -120 * int(notches), 0)
            return True
        except (AttributeError, OSError):
            return False
    if sys.platform.startswith("linux"):
        try:
            subprocess.run(
                ["xdotool", "mousemove", str(int(global_x)), str(int(global_y)),
                 "click", "--repeat", str(int(notches)), "5"],
                check=True, timeout=2,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except (OSError, subprocess.SubprocessError):
            return False
    return False


def _signature(img: QImage) -> bytes:
    small = img.scaled(64, 64, Qt.IgnoreAspectRatio, Qt.FastTransformation)
    gray = small.convertToFormat(QImage.Format_Grayscale8)
    return bytes(gray.constBits())


def _to_array(img: QImage):
    import numpy as np
    img = img.convertToFormat(QImage.Format_RGBA8888)
    w, h = img.width(), img.height()
    bpl = img.bytesPerLine()
    buf = np.frombuffer(img.constBits(), dtype=np.uint8, count=bpl * h)
    return buf.reshape(h, bpl)[:, : w * 4].reshape(h, w, 4)[:, :, :3]


def find_overlap(prev: QImage, nxt: QImage,
                 min_overlap: int = 24) -> int | None:
    """上一帧末尾与下一帧开头的最优重叠像素数；找不到返回 None。

    自动滚动通常每次前进较多，重叠区不会超过视口的 75%；
    从较小的重叠开始找，避免周期内容（如重复表格行）误判成大重叠。
    """
    if prev.width() != nxt.width():
        nxt = nxt.scaledToWidth(prev.width(), Qt.SmoothTransformation)
    import numpy as np

    a = _to_array(prev).astype(np.int16)
    b = _to_array(nxt).astype(np.int16)
    h = a.shape[0]
    h2 = b.shape[0]
    max_k = int(min(h, h2) * 0.9)
    if max_k <= min_overlap:
        return None
    # 只抽样行列，降低计算量
    a_s = a[:, ::4]
    b_s = b[:, ::4]
    best_k, best_diff = None, 1e9
    for k in range(min_overlap, max_k):
        rows = np.arange(0, k, 4)
        da = a_s[h - k + rows]
        db = b_s[rows]
        if float(np.std(da)) < 3 and float(np.std(db)) < 3:
            continue  # 纯空白区不作为拼接依据
        diff = float(np.mean(np.abs(da - db)))
        if diff < best_diff:
            best_diff, best_k = diff, k
        if diff <= 6.0:
            return k
    if best_k is not None and best_diff <= 14.0:
        return best_k
    return None


def stitch(frames: list[QImage]) -> QPixmap | None:
    """按相邻重叠拼接；任一处找不到重叠则返回 None。"""
    if not frames:
        return None
    if len(frames) == 1:
        pm = QPixmap.fromImage(frames[0])
        pm.setDevicePixelRatio(1.0)
        return pm
    overlaps: list[int] = []
    for i in range(1, len(frames)):
        k = find_overlap(frames[i - 1], frames[i])
        if k is None:
            return None
        overlaps.append(k)
    width = frames[0].width()
    total_h = frames[0].height()
    for i in range(1, len(frames)):
        total_h += frames[i].height() - overlaps[i - 1]
    out = QImage(width, max(1, total_h), QImage.Format_RGBA8888)
    out.fill(Qt.white)
    from PySide6.QtGui import QPainter
    p = QPainter(out)
    p.drawImage(0, 0, frames[0])
    offset = frames[0].height()
    for i in range(1, len(frames)):
        offset -= overlaps[i - 1]
        f = frames[i]
        if f.width() != width:
            f = f.scaledToWidth(width, Qt.SmoothTransformation)
        p.drawImage(0, offset, f)
        offset += f.height()
    p.end()
    pm = QPixmap.fromImage(out)
    pm.setDevicePixelRatio(1.0)
    return pm


class ScrollCapture(QObject):
    """在 Qt 主线程用定时器逐段抓屏，避免跨线程操作 GUI。"""

    progress = Signal(int)            # 已抓取段数
    finished = Signal(QPixmap, list)  # 拼接图, 分段图
    failed = Signal(str, list)        # 原因, 分段图

    def __init__(self, parent=None):
        super().__init__(parent)
        self._frames: list[QImage] = []
        self._screen = None
        self._local_rect = QRect()
        self._center = (0, 0)
        self._grab_func = None
        self._scroll_func = None
        self._max_segments = MAX_SEGMENTS
        self._running = False

    def start(self, global_rect: QRect, first: QPixmap,
              grab_func=None, scroll_func=None, max_segments: int = MAX_SEGMENTS):
        screen = (QGuiApplication.screenAt(global_rect.center())
                  or QGuiApplication.primaryScreen())
        if screen is None:
            self.failed.emit("找不到屏幕，无法长截图", [])
            return
        self._screen = screen
        geo = screen.geometry()
        self._local_rect = global_rect.translated(-geo.left(), -geo.top())
        self._center = (global_rect.center().x(), global_rect.center().y())
        self._grab_func = grab_func
        self._scroll_func = scroll_func
        self._max_segments = max(2, int(max_segments))
        self._frames = [first.toImage().convertToFormat(QImage.Format_RGBA8888)]
        self._running = True
        self.progress.emit(1)
        QTimer.singleShot(SETTLE_MS, self._step)

    def cancel(self):
        self._running = False

    # ---------- 抓屏 ----------
    def _grab(self) -> QImage | None:
        if self._grab_func is not None:
            pm = self._grab_func()
        else:
            r = self._local_rect
            pm = self._screen.grabWindow(
                0, r.x(), r.y(), max(1, r.width()), max(1, r.height()))
        if pm is None or pm.isNull():
            return None
        return pm.toImage().convertToFormat(QImage.Format_RGBA8888)

    def _scroll(self) -> bool:
        if self._scroll_func is not None:
            return bool(self._scroll_func())
        return scroll_down_at(self._center[0], self._center[1])

    # ---------- 循环 ----------
    def _step(self):
        if not self._running:
            return
        if len(self._frames) >= self._max_segments:
            self._finalize()
            return
        if not self._scroll():
            self._fail("当前系统不支持自动滚动，已改为分段识别")
            return
        QTimer.singleShot(STEP_MS, self._grab_next)

    def _grab_next(self):
        if not self._running:
            return
        img = self._grab()
        if img is None:
            self._fail("抓屏失败，已改为分段识别")
            return
        if _signature(img) == _signature(self._frames[-1]):
            # 画面没变化：到底了
            self._finalize()
            return
        self._frames.append(img)
        self.progress.emit(len(self._frames))
        QTimer.singleShot(STEP_MS, self._step)

    def _finalize(self):
        self._running = False
        segments = [QPixmap.fromImage(f) for f in self._frames]
        for s in segments:
            s.setDevicePixelRatio(1.0)
        result = stitch(self._frames)
        if result is None:
            self.failed.emit("长截图拼接失败，已保留分段原图并按分段识别", segments)
            return
        self.finished.emit(result, segments)

    def _fail(self, msg: str):
        self._running = False
        segments = [QPixmap.fromImage(f) for f in self._frames]
        for s in segments:
            s.setDevicePixelRatio(1.0)
        self.failed.emit(msg, segments)
