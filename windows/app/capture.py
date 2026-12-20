"""全屏框选遮罩：拖动选择屏幕区域，返回截图（QPixmap）。

对齐 Windows「截图工具」的手感：

- 先把所有屏幕截成一张虚拟桌面快照，框选后直接从快照裁剪（避免二次抓屏）
- 全屏压暗，选区内保持清晰；松手后**不立刻提交**，选区保留可继续调
- 光标旁放大镜：6× 像素放大 + 坐标 + 取色（和截图工具一样）
- 悬停自动识别窗口，单击直接选中整个窗口；拖动则自由框选
- 选区可拖动移动、八向手柄缩放、方向键微调（Shift ×10）、贴边吸附
- Enter / 双击 / 工具条「完成」确认；Esc / 右键 / × 取消；Ctrl+A 全屏
- 工具条在选区旁：完成 / 标注 / 长截图 / 取消；标注只改展示图，识字用原图
"""
from __future__ import annotations

import math
import sys

from PySide6.QtCore import Qt, QRect, QRectF, QPoint, QPointF, QSize, Signal, QTimer
from PySide6.QtGui import (
    QPixmap, QImage, QPainter, QColor, QPen, QBrush, QGuiApplication, QFont,
    QPolygonF, QCursor,
)
from PySide6.QtWidgets import (
    QWidget, QFrame, QHBoxLayout, QPushButton,
)

from .config import COLOR_PRIMARY, COLOR_DANGER, COLOR_ON_PRIMARY
from .i18n import tr

TOOLBAR_QSS = (
    "QFrame#CapTools { background: rgba(18,22,28,235); border-radius: 14px;"
    " border: 1px solid rgba(255,255,255,34); }"
    "QPushButton { background: transparent; color: #F2F5F8; border: none;"
    " border-radius: 8px; padding: 4px 12px; font-size: 12px; }"
    "QPushButton:hover { background: rgba(255,255,255,38); }"
    "QPushButton:pressed { background: rgba(255,255,255,64); }"
    "QPushButton#Primary { background: rgba(255,255,255,236); color: #12161C;"
    " font-weight: 600; }"
    "QPushButton#Primary:hover { background: #FFFFFF; }"
)

HANDLE = 8           # 手柄边长（逻辑像素）
MIN_SIDE = 8         # 选区最小边
SNAP = 8             # 贴边吸附距离
MAG_SIZE = 132       # 放大镜直径
MAG_HALF = 13        # 采样半径（逻辑像素）


def _tool_button(text: str, name: str = "") -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedHeight(26)
    return b


class AnnotationEditor(QWidget):
    """标注工具：矩形框 / 箭头 / 马赛克 / 撤销。只作用于展示图。"""

    finished = Signal(QPixmap)
    cancelled = Signal()

    def __init__(self, original: QPixmap, parent=None):
        super().__init__(parent)
        self._original = original
        self._mosaic = QPixmap.fromImage(self._make_mosaic(
            original.toImage().convertToFormat(QImage.Format_RGBA8888)))
        self._ops: list[dict] = []
        self._tool = "rect"
        self._start: QPointF | None = None
        self._cur: QPointF | None = None
        self._dragging = False
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)

        self._tools = QFrame(self)
        self._tools.setObjectName("CapTools")
        self._tools.setStyleSheet(TOOLBAR_QSS)
        lay = QHBoxLayout(self._tools)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(2)
        self._tool_btns = {}
        for key, label in (("rect", tr("矩形", "Rect")),
                           ("arrow", tr("箭头", "Arrow")),
                           ("mosaic", tr("马赛克", "Mosaic"))):
            b = _tool_button(label)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._set_tool(k))
            self._tool_btns[key] = b
            lay.addWidget(b)
        undo = _tool_button(tr("撤销", "Undo"))
        undo.clicked.connect(self._undo)
        lay.addWidget(undo)
        done = _tool_button(tr("完成", "Done"), "Primary")
        done.clicked.connect(self._finish)
        lay.addWidget(done)
        cancel = _tool_button("×")
        cancel.clicked.connect(self.cancelled.emit)
        lay.addWidget(cancel)
        self._set_tool("rect")
        self._tools.adjustSize()

    # ---------- 像素化底图 ----------
    @staticmethod
    def _make_mosaic(img: QImage) -> QImage:
        w, h = max(1, img.width()), max(1, img.height())
        small = img.scaled(max(1, w // 12), max(1, h // 12),
                           Qt.IgnoreAspectRatio, Qt.FastTransformation)
        return small.scaled(w, h, Qt.IgnoreAspectRatio, Qt.FastTransformation)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._tools.move(8, 8)
        self._tools.raise_()

    def _set_tool(self, key: str):
        self._tool = key
        for k, b in self._tool_btns.items():
            b.setChecked(k == key)

    # ---------- 绘制 ----------
    def _scale(self):
        iw = max(1, self._original.width())
        ih = max(1, self._original.height())
        return self.width() / iw, self.height() / ih

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawPixmap(self.rect(), self._original)
        sx, sy = self._scale()
        self._draw_ops(p, sx, sy)
        if self._start is not None and self._cur is not None and self._dragging:
            self._draw_op(p, {"tool": self._tool, "a": (self._start.x(), self._start.y()),
                              "b": (self._cur.x(), self._cur.y())}, sx, sy)
        p.setPen(QPen(QColor(COLOR_PRIMARY), 2))
        p.setBrush(Qt.NoBrush)
        p.drawRect(self.rect().adjusted(1, 1, -1, -1))
        p.end()

    def _draw_ops(self, p: QPainter, sx: float, sy: float, k: float = 1.0):
        for op in self._ops:
            self._draw_op(p, op, sx, sy, k)

    def _draw_op(self, p: QPainter, op: dict, sx: float, sy: float, k: float = 1.0):
        a = QPointF(op["a"][0] * sx, op["a"][1] * sy)
        b = QPointF(op["b"][0] * sx, op["b"][1] * sy)
        tool = op["tool"]
        if tool == "mosaic":
            r = QRectF(a, b).normalized().intersected(QRectF(self.rect()))
            if r.isEmpty():
                return
            iw = max(1, self._original.width())
            ih = max(1, self._original.height())
            src = QRectF(r.x() / sx, r.y() / sy, r.width() / sx, r.height() / sy)
            src = src.intersected(QRectF(0, 0, iw, ih))
            p.drawPixmap(r, self._mosaic, src)
            p.setPen(QPen(QColor(255, 255, 255, 150), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRect(r)
            return
        p.setPen(QPen(QColor(COLOR_DANGER), max(2.0, self.width() / 320) * k))
        p.setBrush(Qt.NoBrush)
        if tool == "rect":
            p.drawRect(QRectF(a, b).normalized())
        elif tool == "arrow":
            p.drawLine(a, b)
            ang = math.atan2(b.y() - a.y(), b.x() - a.x())
            length = max(10.0, self.width() / 60) * k
            p1 = QPointF(b.x() - length * math.cos(ang - 0.42),
                         b.y() - length * math.sin(ang - 0.42))
            p2 = QPointF(b.x() - length * math.cos(ang + 0.42),
                         b.y() - length * math.sin(ang + 0.42))
            p.setBrush(QColor(COLOR_DANGER))
            p.drawPolygon(QPolygonF([b, p1, p2]))

    # ---------- 交互 ----------
    def _to_img(self, pos) -> QPointF:
        iw = max(1, self._original.width())
        ih = max(1, self._original.height())
        return QPointF(pos.x() * iw / max(1, self.width()),
                       pos.y() * ih / max(1, self.height()))

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self._start = self._to_img(e.position())
        self._cur = self._start
        self._dragging = True
        self.update()

    def mouseMoveEvent(self, e):
        if self._dragging:
            self._cur = self._to_img(e.position())
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or not self._dragging:
            return
        self._dragging = False
        self._cur = self._to_img(e.position())
        if self._start is None or self._cur is None:
            return
        dx = abs(self._cur.x() - self._start.x())
        dy = abs(self._cur.y() - self._start.y())
        if dx >= 3 and dy >= 3:
            self._ops.append({"tool": self._tool,
                              "a": (self._start.x(), self._start.y()),
                              "b": (self._cur.x(), self._cur.y())})
        self._start = None
        self._cur = None
        self.update()

    def _undo(self):
        if self._ops:
            self._ops.pop()
            self.update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.cancelled.emit()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            self._finish()
        elif e.key() == Qt.Key_Z and (e.modifiers() & Qt.ControlModifier):
            self._undo()

    def _finish(self):
        out = QPixmap(self._original.size())
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawPixmap(0, 0, self._original)
        # 图上画的时候是物理像素，线宽/箭头要按「图/窗」比例补回来，否则存下来比屏幕上细一圈
        k = self._original.width() / max(1, self.width())
        self._draw_ops(p, 1.0, 1.0, k)
        p.end()
        self.finished.emit(out)


class CaptureOverlay(QWidget):
    selected = Signal(QPixmap, QPixmap)              # 原图（识字用）, 展示图（含标注）
    long_capture_requested = Signal(QRect, QPixmap)  # 全局逻辑选区, 首段原图
    cancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
            | Qt.BypassWindowManagerHint
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setCursor(Qt.CrossCursor)          # 截图工具那种细十字
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)

        self._virtual = self._virtual_geometry()
        self.setGeometry(self._virtual)
        self._snapshot = self._compose_snapshot()

        self._sel: QRect | None = None            # 选区（窗口内逻辑坐标）
        self._drag: str | None = None             # new / move / resize:<edge>
        self._press: QPoint | None = None
        self._drag_origin: QRect | None = None
        self._cursor: QPoint | None = None

        self._annotating = False
        self._annot_editor: AnnotationEditor | None = None
        self._hide_mag = False

        self._windows: list[QRect] = []
        self._hover_win: QRect | None = None
        self._win_stamp = 0.0

        self._bar = self._build_bar()
        self._bar.hide()

    # ---------- 工具条 ----------
    def _build_bar(self) -> QFrame:
        bar = QFrame(self)
        bar.setObjectName("CapTools")
        bar.setStyleSheet(TOOLBAR_QSS)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(4)

        done = _tool_button(tr("完成", "Done"), "Primary")
        done.setToolTip(tr("确认选区（Enter / 双击）", "Confirm (Enter / double-click)"))
        done.clicked.connect(self._confirm)
        lay.addWidget(done)

        mark = _tool_button(tr("标注", "Annotate"))
        mark.setToolTip(tr("加矩形、箭头或马赛克（识字仍用原图）",
                           "Rect, arrow or mosaic (OCR still uses the original)"))
        mark.clicked.connect(self._annotate)
        lay.addWidget(mark)

        longb = _tool_button(tr("长截图", "Long screenshot"))
        longb.setToolTip(tr("从选区起向下滚动拼接长图",
                            "Scroll down from the selection and stitch"))
        longb.clicked.connect(self._long_shot)
        lay.addWidget(longb)

        close = _tool_button("×")
        close.setToolTip(tr("取消（Esc）", "Cancel (Esc)"))
        close.clicked.connect(self._cancel)
        lay.addWidget(close)
        bar.adjustSize()
        return bar

    def _position_bar(self):
        sel = self._sel
        bw, bh = self._bar.width(), self._bar.height()
        if not sel:
            self._bar.move(max(8, (self.width() - bw) // 2), 60)
            self._bar.hide()
            return
        x = sel.right() - bw + 1
        x = max(8, min(x, self.width() - bw - 8))
        y = sel.bottom() + 10
        if y + bh > self.height() - 8:
            y = sel.top() - bh - 10
        if y < 8:
            y = min(sel.bottom() - bh - 10, self.height() - bh - 8)
        self._bar.move(x, int(max(8, y)))
        self._bar.show()
        self._bar.raise_()

    # ---------- 屏幕快照 ----------
    @staticmethod
    def _virtual_geometry() -> QRect:
        rect = QRect()
        for screen in QGuiApplication.screens():
            rect = rect.united(screen.geometry())
        if rect.isNull():
            rect = QRect(0, 0, 1280, 800)
        return rect

    def _compose_snapshot(self) -> QPixmap:
        # 底图按**物理像素**铺：以前用逻辑尺寸画布，在 150% 缩放的屏上会被 Qt 再放大一次，
        # 整个选图过程看着就是糊的。这里按屏幕真实像素画，再打上 dpr，与屏幕 1:1 对上。
        self._screen_shots: list[tuple[QRect, QPixmap]] = []
        shots: list[tuple[QRect, QPixmap]] = []
        scale = 1.0
        for screen in QGuiApplication.screens():
            try:
                shot = screen.grabWindow(0)
            except Exception:
                continue
            if shot.isNull():
                continue
            geo = QRect(screen.geometry())
            # 统一成「像素坐标」：内部一律按 shot.width()/geo.width() 反推比例
            shot.setDevicePixelRatio(1.0)
            shots.append((geo, shot))
            scale = max(scale, shot.width() / max(1, geo.width()))
        self._screen_shots = shots
        self._snap_scale = scale

        canvas = QPixmap(max(1, round(self._virtual.width() * scale)),
                         max(1, round(self._virtual.height() * scale)))
        canvas.fill(QColor("#2A2F3A"))
        painter = QPainter(canvas)
        for geo, shot in shots:
            target = QRect(
                round((geo.x() - self._virtual.x()) * scale),
                round((geo.y() - self._virtual.y()) * scale),
                round(geo.width() * scale),
                round(geo.height() * scale),
            )
            painter.drawPixmap(target, shot, shot.rect())
        painter.end()
        canvas.setDevicePixelRatio(scale)
        return canvas

    def _dev_rect(self, rect: QRect) -> QRect:
        """逻辑矩形 → 快照的像素矩形（dpr 位图的源矩形按像素算）。"""
        s = getattr(self, "_snap_scale", 1.0)
        return QRect(round(rect.x() * s), round(rect.y() * s),
                     round(rect.width() * s), round(rect.height() * s))

    def _crop_physical(self, rect: QRect) -> QPixmap:
        """将逻辑选区换算为各屏幕的物理像素，不对原图做二次缩放。"""
        global_rect = rect.translated(self._virtual.topLeft())
        parts: list[tuple[QRect, QPixmap, float]] = []
        for geo, shot in self._screen_shots:
            selected = global_rect.intersected(geo)
            if selected.isEmpty():
                continue
            local = selected.translated(-geo.x(), -geo.y())
            # 用截图实际像素 / 逻辑尺寸反推缩放比，不依赖 DPR 元数据。
            sx = shot.width() / geo.width() if geo.width() else 1.0
            sy = shot.height() / geo.height() if geo.height() else 1.0
            physical = QRect(
                round(local.x() * sx),
                round(local.y() * sy),
                max(1, round(local.width() * sx)),
                max(1, round(local.height() * sy)),
            ).intersected(shot.rect())
            if not physical.isEmpty():
                parts.append((selected, shot.copy(physical), max(sx, sy)))

        if not parts:
            return QPixmap()
        if len(parts) == 1:
            crop = parts[0][1]
            # PNG 的像素尺寸就是截取尺寸；DPR 元数据不用于后续二次缩放。
            crop.setDevicePixelRatio(1.0)
            return crop

        # 跨屏选区统一到最高 DPR；单屏选区走上面的无损分支。
        output_dpr = max(dpr for _, _, dpr in parts)
        output = QPixmap(
            max(1, round(global_rect.width() * output_dpr)),
            max(1, round(global_rect.height() * output_dpr)),
        )
        output.setDevicePixelRatio(1.0)
        output.fill(QColor("#2A2F3A"))
        painter = QPainter(output)
        for selected, crop, _ in parts:
            offset = selected.topLeft() - global_rect.topLeft()
            target = QRect(
                round(offset.x() * output_dpr),
                round(offset.y() * output_dpr),
                max(1, round(selected.width() * output_dpr)),
                max(1, round(selected.height() * output_dpr)),
            )
            painter.drawPixmap(target, crop, crop.rect())
        painter.end()
        return output

    # ---------- 窗口悬停识别 ----------
    def _refresh_windows(self):
        """枚举可见顶层窗口（逻辑坐标），用于悬停高亮与单击整窗选中。"""
        if sys.platform != "win32":
            self._windows = []
            return
        try:
            import ctypes
            from ctypes import wintypes
        except Exception:
            self._windows = []
            return
        user32 = ctypes.windll.user32
        # 64 位下必须显式声明：不写 argtypes，HWND 会被截成 32 位
        try:
            user32.IsWindowVisible.argtypes = [wintypes.HWND]
            user32.IsWindowVisible.restype = ctypes.c_bool
            user32.IsIconic.argtypes = [wintypes.HWND]
            user32.IsIconic.restype = ctypes.c_bool
            user32.GetWindowRect.argtypes = [wintypes.HWND,
                                             ctypes.POINTER(wintypes.RECT)]
            user32.GetWindowRect.restype = ctypes.c_bool
            user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.GetWindowLongW.restype = ctypes.c_long
            user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                                        ctypes.POINTER(wintypes.DWORD)]
            user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR,
                                             ctypes.c_int]
            user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
        except Exception:  # noqa: BLE001
            pass

        out: list[tuple[int, QRect]] = []
        own_pid = ctypes.windll.kernel32.GetCurrentProcessId()
        GWL_EXSTYLE = -20
        WS_EX_TOOLWINDOW = 0x00000080
        WS_EX_TRANSPARENT = 0x00000020
        SKIP_CLASS = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                      "Windows.UI.Core.CoreWindow", "MultitaskingViewFrame",
                      "TaskListThumbnailWnd", "ForegroundStaging"}

        EnumProc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, _lparam):
            try:
                if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                    return True
                rect = wintypes.RECT()
                if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    return True
                w, h = rect.right - rect.left, rect.bottom - rect.top
                if w < 64 or h < 48:
                    return True
                ex = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
                if ex & (WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT):
                    return True
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value == own_pid:
                    return True
                cls = ctypes.create_unicode_buffer(96)
                user32.GetClassNameW(hwnd, cls, 96)
                if cls.value in SKIP_CLASS:
                    return True
                out.append((hwnd, QRect(rect.left, rect.top, w, h)))
            except Exception:  # noqa: BLE001
                pass
            return True

        try:
            user32.EnumWindows(EnumProc(_cb), 0)
        except Exception:  # noqa: BLE001
            self._windows = []
            return
        rects: list[QRect] = []
        seen: set[tuple[int, int, int, int]] = set()
        # 按真实 z 序（最上层在前）排序：悬停取第一个命中的窗口，
        # 否则被挡住的后台窗口（如压在快记背后的微信）会被误选。
        order: dict[int, int] = {}
        try:
            user32.GetTopWindow.restype = wintypes.HWND
            user32.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
            user32.GetWindow.restype = wintypes.HWND
            h = user32.GetTopWindow(None)
            idx = 0
            while h and idx < 8192:
                order[int(h)] = idx
                idx += 1
                h = user32.GetWindow(h, 2)  # GW_HWNDNEXT
        except Exception:  # noqa: BLE001
            order = {}
        out.sort(key=lambda it: order.get(int(it[0]), 1 << 20))
        for _hwnd, phys in out:
            log = self._phys_to_logical(phys)
            if log is None or log.width() < 24 or log.height() < 24:
                continue
            key = (log.x(), log.y(), log.width(), log.height())
            if key in seen:
                continue
            seen.add(key)
            rects.append(log)
        self._windows = rects

    def _phys_to_logical(self, phys: QRect) -> QRect | None:
        """物理像素矩形 → 遮罩内部逻辑坐标（按所在屏幕的缩放比换算）。"""
        center = phys.center()
        pick = None
        best_dist = None
        for geo, shot in self._screen_shots:
            sx = shot.width() / max(1, geo.width())
            sy = shot.height() / max(1, geo.height())
            phys_geo = QRect(geo.x(), geo.y(),
                             round(geo.width() * sx), round(geo.height() * sy))
            if phys_geo.contains(center):
                pick = (geo, sx, sy)
                break
            dist = abs(center.x() - phys_geo.center().x()) + \
                abs(center.y() - phys_geo.center().y())
            if best_dist is None or dist < best_dist:
                best_dist = dist
                pick = (geo, sx, sy)
        if pick is None:
            return None
        geo, sx, sy = pick
        local = QPoint(round((phys.x() - geo.x()) / sx),
                       round((phys.y() - geo.y()) / sy))
        origin = geo.topLeft() - self._virtual.topLeft()
        return QRect(local - origin,
                     QSize(max(1, round(phys.width() / sx)),
                           max(1, round(phys.height() / sy))))

    def _window_at(self, pos: QPoint) -> QRect | None:
        # _windows 已按 z 序（上→下）排好：取第一个盖住光标的，跟系统截图一致
        for r in self._windows:
            if r.contains(pos):
                return r
        return None

    # ---------- 绘制 ----------
    def _dim_rect(self) -> QRect:
        return self.rect()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        # 鼠标事件偶尔会稀疏（远程桌面/高 DPI 下），每次重绘都用真实光标位置校正一次，
        # 保证放大镜与窗口高亮永远跟手。
        if self.isVisible() and not self._annotating:
            live = self.mapFromGlobal(QCursor.pos())
            if self.rect().contains(live) and self._drag is None:
                self._cursor = live
                if self._sel is None:
                    self._hover_win = self._window_at(live)
        p.drawPixmap(0, 0, self._snapshot)
        p.fillRect(self._dim_rect(), QColor(12, 16, 22, 132))

        sel = self._sel
        hover = self._hover_win if not sel else None
        if hover:
            p.drawPixmap(QRectF(hover), self._snapshot, QRectF(self._dev_rect(hover)))
            p.setPen(QPen(QColor(COLOR_PRIMARY), 2, Qt.DashLine))
            p.setBrush(QColor(COLOR_PRIMARY).lighter(180))
            p.setBrush(Qt.NoBrush)
            p.drawRect(hover)
            self._draw_badge(p, hover, tr("窗口", "Window"))

        if sel and sel.width() > 0 and sel.height() > 0:
            p.drawPixmap(QRectF(sel), self._snapshot, QRectF(self._dev_rect(sel)))
            # 白色描边 + 主色细线：亮底深底都看得清，接近系统截图工具
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 235), 1))
            p.drawRect(sel)
            p.setPen(QPen(QColor(COLOR_PRIMARY), 2))
            p.drawRect(sel.adjusted(-1, -1, 1, 1))
            self._draw_badge(p, sel, self._size_label(sel))
            if self._drag != "new":
                self._draw_handles(p, sel)
        elif not self._annotating:
            self._draw_hint(p)

        if not self._annotating and not self._hide_mag and self._cursor is not None:
            self._draw_magnifier(p, self._cursor)
        p.end()

    def _size_label(self, rect: QRect) -> str:
        dpr = 1.0
        for geo, shot in self._screen_shots:
            dpr = shot.width() / max(1, geo.width())
            break
        return f"{round(rect.width() * dpr)} × {round(rect.height() * dpr)}"

    def _draw_badge(self, p: QPainter, rect: QRect, text: str):
        p.setFont(QFont("Microsoft YaHei UI", 9))
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text) + 14
        th = fm.height() + 8
        x = rect.left()
        y = rect.top() - th - 6
        if y < 2:
            y = rect.top() + 6
        box = QRect(int(x), int(y), int(tw), int(th))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(18, 22, 28, 220))
        p.drawRoundedRect(box, 5, 5)
        p.setPen(QColor(235, 240, 245))
        p.drawText(box, Qt.AlignCenter, text)

    def _draw_hint(self, p: QPainter):
        p.setFont(QFont("Microsoft YaHei UI", 10))
        text = tr("拖动框选　·　单击选中窗口　·　Ctrl+A 全屏　·　Esc 取消",
                  "Drag to select · click a window · Ctrl+A full screen · Esc")
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text) + 32
        th = fm.height() + 16
        box = QRect((self.width() - tw) // 2, 56, tw, th)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(18, 22, 28, 190))
        p.drawRoundedRect(box, 9, 9)
        p.setPen(QColor(240, 244, 248))
        p.drawText(box, Qt.AlignCenter, text)

    def _draw_handles(self, p: QPainter, sel: QRect):
        hs = 9
        p.setBrush(QBrush(QColor(255, 255, 255)))
        p.setPen(QPen(QColor(COLOR_PRIMARY), 1.5))
        for pt in self._handle_points(sel):
            p.drawRect(QRectF(pt.x() - hs / 2, pt.y() - hs / 2, hs, hs))

    def _handle_points(self, sel: QRect) -> list[QPoint]:
        cx = (sel.left() + sel.right()) // 2
        cy = (sel.top() + sel.bottom()) // 2
        return [
            QPoint(sel.left(), sel.top()), QPoint(cx, sel.top()),
            QPoint(sel.right(), sel.top()), QPoint(sel.right(), cy),
            QPoint(sel.right(), sel.bottom()), QPoint(cx, sel.bottom()),
            QPoint(sel.left(), sel.bottom()), QPoint(sel.left(), cy),
        ]

    # ---------- 放大镜 ----------
    def _screen_at(self, pos: QPoint):
        global_pt = pos + self._virtual.topLeft()
        for geo, shot in self._screen_shots:
            if geo.contains(global_pt):
                return geo, shot
        if self._screen_shots:
            return self._screen_shots[0]
        return None, None

    def _draw_magnifier(self, p: QPainter, pos: QPoint):
        geo, shot = self._screen_at(pos)
        if geo is None or shot is None or shot.isNull():
            return
        if self._bar.isVisible() and self._bar.geometry().contains(pos):
            return
        local = pos + self._virtual.topLeft() - geo.topLeft()
        sx = shot.width() / max(1, geo.width())
        sy = shot.height() / max(1, geo.height())
        pc = QPoint(round(local.x() * sx), round(local.y() * sy))

        half_w = max(1, round(MAG_HALF * sx))
        half_h = max(1, round(MAG_HALF * sy))
        src = QRect(pc.x() - half_w, pc.y() - half_h, half_w * 2, half_h * 2)
        patch = shot.copy(src.intersected(shot.rect()))

        # 位置：默认右下，贴边时翻到另一侧
        offset = 26
        size = MAG_SIZE
        x = pos.x() + offset
        y = pos.y() + offset
        if x + size > self.width() - 8:
            x = pos.x() - offset - size
        if y + size + 28 > self.height() - 8:
            y = pos.y() - offset - size - 28
        x = max(8, x)
        y = max(8, y)
        box = QRect(int(x), int(y), size, size)

        p.save()
        path = _round_rect_path(QRectF(box))
        p.setClipPath(path)
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        # 按屏幕真实像素放大再打 dpr：只重采样一次，否则 128 逻辑像素的补丁会被 Qt 再拉一次，糊成一片
        dpr = float(self.devicePixelRatioF() or 1.0)
        big = max(1, round(size * dpr))
        zoom = patch.scaled(big, big, Qt.IgnoreAspectRatio, Qt.FastTransformation)
        zoom.setDevicePixelRatio(dpr)
        p.drawPixmap(box, zoom)
        p.restore()

        # 十字线（十字中心＝光标所在像素）
        p.setRenderHint(QPainter.Antialiasing, False)
        p.setPen(QPen(QColor(COLOR_PRIMARY), 1))
        p.drawLine(box.left(), box.center().y(), box.right(), box.center().y())
        p.drawLine(box.center().x(), box.top(), box.center().x(), box.bottom())
        # 中心那一像素：画个小方框，放大倍数一目了然
        px = max(4, round(size / (MAG_HALF * 2)))
        p.setPen(QPen(QColor(255, 255, 255, 200), 1))
        p.drawRect(QRect(box.center().x() - px // 2, box.center().y() - px // 2,
                         px, px))
        p.setRenderHint(QPainter.Antialiasing, True)

        # 外圈：深色垫底 + 白色描边，白底深处都立得住
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(0, 0, 0, 70), 4))
        p.drawPath(_round_rect_path(QRectF(box).adjusted(-2, -2, 2, 2)))
        p.setPen(QPen(QColor(255, 255, 255, 240), 2))
        p.drawPath(path)

        # 坐标 + 取色
        color = shot.toImage().pixelColor(pc)
        label = f"{pos.x()} , {pos.y()}   {color.name().upper()}"
        p.setFont(QFont("Microsoft YaHei UI", 8))
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(label) + 14
        th = fm.height() + 6
        tip = QRect(box.left(), box.bottom() + 6, tw, th)
        if tip.right() > self.width() - 6:
            tip.moveRight(self.width() - 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(18, 22, 28, 220))
        p.drawRoundedRect(tip, 5, 5)
        p.setBrush(QColor(color))
        p.setPen(QPen(QColor(255, 255, 255, 120), 1))
        p.drawRect(QRect(tip.left() + 5, tip.center().y() - 4, 8, 8))
        p.setPen(QColor(236, 241, 246))
        p.drawText(tip.adjusted(16, 0, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, label)

    # ---------- 选区几何 ----------
    def _hit_handle(self, pos: QPoint) -> str | None:
        sel = self._sel
        if not sel:
            return None
        tol = HANDLE
        edges = {
            "tl": QPoint(sel.left(), sel.top()),
            "t": QPoint((sel.left() + sel.right()) // 2, sel.top()),
            "tr": QPoint(sel.right(), sel.top()),
            "r": QPoint(sel.right(), (sel.top() + sel.bottom()) // 2),
            "br": QPoint(sel.right(), sel.bottom()),
            "b": QPoint((sel.left() + sel.right()) // 2, sel.bottom()),
            "bl": QPoint(sel.left(), sel.bottom()),
            "l": QPoint(sel.left(), (sel.top() + sel.bottom()) // 2),
        }
        for key, pt in edges.items():
            if abs(pos.x() - pt.x()) <= tol and abs(pos.y() - pt.y()) <= tol:
                return key
        return None

    def _cursor_for(self, edge: str | None) -> Qt.CursorShape:
        if not edge:
            return Qt.CrossCursor
        if edge in ("tl", "br"):
            return Qt.SizeFDiagCursor
        if edge in ("tr", "bl"):
            return Qt.SizeBDiagCursor
        if edge in ("t", "b"):
            return Qt.SizeVerCursor
        return Qt.SizeHorCursor

    def _snap_edges(self, rect: QRect) -> QRect:
        """贴边吸附：屏幕边、窗口边界（新框选 / 拖手柄时用）。"""
        tx, ty = self._snap_targets()
        x1, y1 = rect.left(), rect.top()
        x2, y2 = rect.left() + rect.width(), rect.top() + rect.height()
        x1 = self._near(x1, tx)
        x2 = self._near(x2, tx)
        y1 = self._near(y1, ty)
        y2 = self._near(y2, ty)
        return QRect(x1, y1, max(MIN_SIDE, x2 - x1), max(MIN_SIDE, y2 - y1))

    def _snap_move(self, rect: QRect) -> QRect:
        """整体移动时按最近的边吸附，只平移、不改尺寸。"""
        tx, ty = self._snap_targets()
        dx_c = [t - rect.left() for t in tx if abs(t - rect.left()) <= SNAP]
        dx_c += [t - (rect.left() + rect.width()) for t in tx
                 if abs(t - (rect.left() + rect.width())) <= SNAP]
        dy_c = [t - rect.top() for t in ty if abs(t - rect.top()) <= SNAP]
        dy_c += [t - (rect.top() + rect.height()) for t in ty
                 if abs(t - (rect.top() + rect.height())) <= SNAP]
        dx = min(dx_c, key=abs) if dx_c else 0
        dy = min(dy_c, key=abs) if dy_c else 0
        out = QRect(rect)
        out.translate(int(dx), int(dy))
        return out

    def _snap_targets(self):
        tx = {0, self.width()}
        ty = {0, self.height()}
        for r in self._windows:
            tx.update((r.left(), r.left() + r.width()))
            ty.update((r.top(), r.top() + r.height()))
        return tx, ty

    @staticmethod
    def _near(value: int, targets) -> int:
        for t in targets:
            if abs(value - t) <= SNAP:
                return int(t)
        return value

    def _clamp(self, rect: QRect) -> QRect:
        r = QRect(rect)
        if r.width() < MIN_SIDE:
            r.setWidth(MIN_SIDE)
        if r.height() < MIN_SIDE:
            r.setHeight(MIN_SIDE)
        if r.left() < 0:
            r.moveLeft(0)
        if r.top() < 0:
            r.moveTop(0)
        if r.right() > self.width() - 1:
            r.moveRight(self.width() - 1)
        if r.bottom() > self.height() - 1:
            r.moveBottom(self.height() - 1)
        return r

    # ---------- 交互 ----------
    def mousePressEvent(self, e):
        if self._annotating:
            return
        pos = e.position().toPoint()
        if e.button() == Qt.RightButton:
            self._cancel()
            return
        if e.button() != Qt.LeftButton:
            return
        self._press = pos
        self._cursor = pos
        self._hide_mag = True
        if self._sel is not None:
            handle = self._hit_handle(pos)
            if handle:
                self._drag = f"resize:{handle}"
                self._drag_origin = QRect(self._sel)
                self.update()
                return
            if self._sel.contains(pos):
                self._drag = "move"
                self._drag_origin = QRect(self._sel)
                self.update()
                return
        self._sel = QRect(pos, QSize(0, 0))
        self._drag = "new"
        self._drag_origin = QRect(self._sel)
        self._bar.hide()
        self.update()

    def mouseMoveEvent(self, e):
        if self._annotating:
            return
        pos = e.position().toPoint()
        self._cursor = pos
        if self._drag is None:
            hit = self._window_at(pos) if not self._sel else None
            if hit != self._hover_win:
                self._hover_win = hit
                self.update()
            if self._sel is not None:
                self.setCursor(self._cursor_for(self._hit_handle(pos)))
            else:
                self.setCursor(Qt.CrossCursor)
            self.update()
            return

        if self._drag == "new" and self._press is not None:
            rect = QRect(self._press, pos).normalized()
            rect = self._clamp(self._snap_edges(rect))
            self._sel = rect
        elif self._drag == "move" and self._drag_origin is not None:
            delta = pos - self._press
            rect = QRect(self._drag_origin)
            rect.translate(delta)
            rect = self._snap_move(rect)
            rect.moveLeft(max(0, min(rect.left(), self.width() - rect.width())))
            rect.moveTop(max(0, min(rect.top(), self.height() - rect.height())))
            self._sel = rect
        elif self._drag.startswith("resize:") and self._drag_origin is not None:
            edge = self._drag.split(":", 1)[1]
            r = QRect(self._drag_origin)
            x1, y1, x2, y2 = r.left(), r.top(), r.right(), r.bottom()
            if "l" in edge:
                x1 = pos.x()
            if "r" in edge:
                x2 = pos.x()
            if "t" in edge:
                y1 = pos.y()
            if "b" in edge:
                y2 = pos.y()
            if x2 - x1 < MIN_SIDE:
                if "l" in edge:
                    x1 = x2 - MIN_SIDE
                else:
                    x2 = x1 + MIN_SIDE
            if y2 - y1 < MIN_SIDE:
                if "t" in edge:
                    y1 = y2 - MIN_SIDE
                else:
                    y2 = y1 + MIN_SIDE
            self._sel = self._clamp(self._snap_edges(QRect(QPoint(x1, y1), QPoint(x2, y2))))
        self._position_bar()
        self.update()

    def mouseReleaseEvent(self, e):
        if self._annotating or e.button() != Qt.LeftButton:
            return
        pos = e.position().toPoint()
        if self._drag == "new":
            # 没拖动（<5px）→ 当成"单击选窗口"
            small = (self._press is not None
                     and (pos - self._press).manhattanLength() < 5)
            if small:
                hit = self._window_at(pos)
                self._sel = QRect(hit) if hit else None
                self._hover_win = None
        self._drag = None
        self._drag_origin = None
        self._hide_mag = False
        if self._sel is not None and (self._sel.width() <= 2 or self._sel.height() <= 2):
            self._sel = None
        self._position_bar()
        self.update()

    def mouseDoubleClickEvent(self, e):
        if self._annotating or e.button() != Qt.LeftButton:
            return
        pos = e.position().toPoint()
        if self._sel is not None and self._sel.contains(pos):
            self._confirm()
        else:
            self._sel = QRect(self.rect())
            self._position_bar()
            self.update()

    def keyPressEvent(self, e):
        key = e.key()
        if key == Qt.Key_Escape:
            self._cancel()
            return
        if key in (Qt.Key_Return, Qt.Key_Enter):
            self._confirm()
            return
        if key == Qt.Key_A and (e.modifiers() & Qt.ControlModifier):
            self._sel = QRect(self.rect())
            self._position_bar()
            self.update()
            return
        step = 10 if (e.modifiers() & Qt.ShiftModifier) else 1
        if self._sel is not None and key in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down):
            r = QRect(self._sel)
            if key == Qt.Key_Left:
                r.translate(-step, 0)
            elif key == Qt.Key_Right:
                r.translate(step, 0)
            elif key == Qt.Key_Up:
                r.translate(0, -step)
            else:
                r.translate(0, step)
            r.moveLeft(max(0, min(r.left(), self.width() - r.width())))
            r.moveTop(max(0, min(r.top(), self.height() - r.height())))
            self._sel = r
            self._position_bar()
            self.update()

    # ---------- 提交 ----------
    def _confirm(self):
        sel = self._sel
        if not sel or sel.width() < 3 or sel.height() < 3:
            return
        crop = self._crop_physical(sel)
        if crop.isNull():
            self._cancel()
            return
        self.hide()
        self.selected.emit(crop, crop)
        self.close()

    def _long_shot(self):
        sel = self._sel
        if not sel or sel.width() < 8 or sel.height() < 8:
            return
        crop = self._crop_physical(sel)
        if crop.isNull():
            self._cancel()
            return
        global_rect = sel.translated(self._virtual.topLeft())
        self.hide()
        self.long_capture_requested.emit(global_rect, crop)
        self.close()

    def _annotate(self):
        sel = self._sel
        if not sel or sel.width() < 8 or sel.height() < 8:
            return
        crop = self._crop_physical(sel)
        if crop.isNull():
            self._cancel()
            return
        self._annotating = True
        self._bar.hide()
        editor = AnnotationEditor(crop, self)
        editor.setGeometry(sel)
        editor.finished.connect(self._on_annotated)
        editor.cancelled.connect(self._cancel)
        editor.show()
        editor.raise_()
        editor.setFocus()
        self._annot_editor = editor
        self.update()

    def _on_annotated(self, display: QPixmap):
        sel = self._sel
        original = self._crop_physical(sel) if sel else QPixmap()
        if original.isNull():
            original = display
        self.hide()
        self.selected.emit(original, display)
        self.close()

    def _cancel(self):
        self.hide()
        self.cancelled.emit()
        self.close()

    def showEvent(self, e):
        super().showEvent(e)
        self.activateWindow()
        self.raise_()
        self.setFocus()
        self._refresh_windows()
        QTimer.singleShot(120, self._refresh_windows)


def _round_rect_path(rect: QRectF):
    from PySide6.QtGui import QPainterPath
    path = QPainterPath()
    path.addRoundedRect(rect, 10, 10)
    return path