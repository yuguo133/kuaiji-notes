"""悬浮球：一枚圆钮 + 长按展开的扇形菜单。

- 外观：浅色主题用渐变蓝球，深色主题用墨球，标记始终是白色「C+J+括号K+行星」
- 单击：截图识字（一次点击）
- 长按 260ms：进度环扫满后展开扇形，四项自上而下 = 截图记 / 随手写 / 划词存 / 笔记库
- 右键：等同长按
- 拖动：移动位置，不算点击；位置持久化
- 不选就放着：2.2 秒自动收起

实现约束（踩过的坑）：
1. 绝不给控件挂 QGraphicsEffect —— 带 effect 时 Qt 先渲染到离屏位图，自绘会拿到空图。
2. 窗口用 setMask 限定点击区，mask 必须盖住"要画出来的东西"，否则进度环/扩散环会被裁。
3. 球的屏幕位置一律用内部逻辑坐标（_bx/_by）算，不信 widget 的 x()/y() ——
   控件没 show 时那对值是 0，会算出错误的展开方向。
4. 动画用 16ms 定时器逐帧算值 + update()，不动窗口几何。
5. 拖动走系统级移动（startSystemMove）：自己逐帧 move() 半透明窗口会被 DWM 拖慢、看得出卡；
   系统移动期间不再自绘、不再判长按，松手靠轮询鼠标键判断（模态循环里收不到 release）。
6. 按下不再改 mask（SetWindowRgn 很贵），点击区固定 = 球 + 进度环。
"""
from __future__ import annotations

import math
import sys

from PySide6.QtCore import (
    QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal, QElapsedTimer,
)
from PySide6.QtGui import (
    QAction, QColor, QCursor, QGuiApplication, QLinearGradient, QPainter,
    QPen, QPixmap, QPolygonF, QRadialGradient, QRegion,
)
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from .config import (
    COLOR_BG, COLOR_PRIMARY, FLOAT_BALL_INK, FLOAT_BALL_GRADIENT,
    FLOAT_BALL_STYLE,
)
from .i18n import tr

# ---------- 尺寸 / 节奏 ----------
ACTIONS = ("shot", "quick", "clip", "library")   # 扇形四项，自上而下
SUB_RATIO = 0.76          # 子球直径 / 主球直径（四项要塞得下，比三项时略小）
FAN_GAP = 26              # 主球与子球之间的空隙
FAN_SPREAD = 60           # 扇形半张角（度）
MAX_TILT = 56             # 贴边时扇形整体偏移上限（贴死上/下边时用得着）
EDGE_ROOM = 6             # 子球离屏幕边至少留这么多
HOLD_MS = 260             # 长按多久展开
EXPAND_MS = 200           # 展开
STAGGER_MS = 40           # 子球依次出场间隔
CLOSE_MS = 120            # 收起
PRESS_MS = 130            # 按下
RIPPLE_MS = 260           # 松手扩散环
AUTO_CLOSE_MS = 2200      # 展开后无操作自动收起
TICK_MS = 16

MARK_FILE = "kj_mark_light.png"
MARK_RATIO = 0.52         # 标记外接方 / 球径


def _bg_is_dark() -> bool:
    c = QColor(COLOR_BG)
    return (c.red() * 299 + c.green() * 587 + c.blue() * 114) / 1000 < 128


def _ease_out_cubic(t: float) -> float:
    return 1 - (1 - t) ** 3


def _ease_out_back(t: float, s: float = 1.7) -> float:
    t -= 1
    return 1 + t * t * ((s + 1) * t + s)


def _clamp01(v: float) -> float:
    return 0.0 if v < 0 else (1.0 if v > 1 else v)


def _apply_win_noactivate(widget) -> None:
    """给悬浮球窗口补上 WS_EX_NOACTIVATE：点球/点扇形都不抢前台焦点。

    Qt 的 WindowDoesNotAcceptFocus 在当前 Windows 平台插件下实测没有把
    WS_EX_NOACTIVATE 写进扩展样式；不补这一位的话，点「划词存」会先把前台
    窗口切成悬浮球自己，紧接着发的 Ctrl+C 就复制不到刚才选中的文字。
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        u.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        u.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        hwnd = int(widget.winId())
        GWL_EXSTYLE = -20
        WS_EX_NOACTIVATE = 0x08000000
        ex = int(u.GetWindowLongPtrW(hwnd, GWL_EXSTYLE))
        if not (ex & WS_EX_NOACTIVATE):
            u.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE)
            # 让系统立刻刷新窗口样式缓存，但不移动、不改大小、不激活窗口
            SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER = 0x0001, 0x0002, 0x0004
            SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x0010, 0x0020
            u.SetWindowPos(
                hwnd, None, 0, 0, 0, 0,
                SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)
    except Exception:
        pass


class FloatingButton(QWidget):
    clicked = Signal()                 # 单击 -> 截图
    open_settings_requested = Signal()
    hide_requested = Signal()
    position_saved = Signal(int, int)
    action_requested = Signal(str)     # "shot" / "clip" / "library"
    hovered = Signal()                 # 鼠标搭上来：给 OCR 预热留个提前量

    MARGIN = 16
    PAD = 8

    def __init__(self, size: int = 64, color: str = COLOR_PRIMARY,
                 opacity: float = 0.95, parent=None):
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("快记 · 单击截图，长按展开（截图 / 随手写 / 划词存 / 笔记库）",
                           "KuaiJi · click to capture, hold for the fan"))

        self._size = 64
        self._color = color
        self._opacity = opacity
        self._style_opt = FLOAT_BALL_STYLE
        self._style = self._resolve_style()

        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._tick)

        # 球的屏幕逻辑位置（左上角）
        self._bx = 0
        self._by = 0

        self._pressed = False
        self._press_at = 0
        self._press_pos: QPoint | None = None
        self._grab = QPoint(0, 0)       # 指针相对窗口左上角，拖动时保持不动
        self._moved = False
        self._sys_move = False          # 正在走系统级拖动
        self._use_system_move = True    # 关掉就退回自己搬（自测/异常兜底）
        self._up = 0                    # 系统拖动期间连续读到"鼠标已松"的次数
        self._sys_moved = False         # 系统拖动真的挪过窗口
        self._sys_t0 = 0
        self._edge_lock = False         # 贴边吸附时防止 move() 回调套娃
        self._poll = QTimer(self)       # 系统拖动期间轮询鼠标是否已松手
        self._poll.setInterval(40)
        self._poll.timeout.connect(self._poll_drag)
        self._probe = QTimer(self)      # 系统拖动没生效时，500ms 后自动退回手动拖
        self._probe.setSingleShot(True)
        self._probe.timeout.connect(self._probe_sys_move)
        # 松手后的收尾要等系统拖拽的模态循环结束再算：系统最后那一次定位
        # 会把我们重排出来的窗口位置盖掉，看着就是"松手球自己挪了一下"
        self._settle = QTimer(self)
        self._settle.setSingleShot(True)
        self._settle.setInterval(0)
        self._settle.timeout.connect(self._finish_drag)
        self._open = False
        self._open_at = 0
        self._close_at = 0
        self._ripple_at = -99999
        self._hover = False
        self._hover_idx = -1
        self._dir = -1                 # -1 向左展开，+1 向右展开
        self._tilt = 0.0               # 贴边时扇形整体偏转（度）
        self._mark_pm: QPixmap | None = None
        self._mark_sc: QPixmap | None = None
        self._mark_key = -1
        self._mask_scale = 1.0

        # 打开主界面时的"缩一下再回来"：0/0.86/1.0 三段
        self._ln_scale = 1.0
        self._ln_alpha = 1.0
        self._ln_from = (1.0, 1.0)
        self._ln_to = (1.0, 1.0)
        self._ln_t0 = -1
        self._ln_ms = 1
        self._ln_back = False

        # 几何（由 _relayout 计算）
        self._cw = self._ch = 0
        self._cx = 0.0
        self._cy = 0.0
        self._sub_d = 0.0
        self._fan_r = 0.0
        self._sub_pts: list[QPoint] = []

        self._size = max(32, int(size))
        self._place_default()
        self.apply_config(size, color, opacity)

    def showEvent(self, e):
        super().showEvent(e)
        _apply_win_noactivate(self)

    # ---------- 外观参数 ----------
    def _resolve_style(self) -> str:
        opt = self._style_opt or "auto"
        if opt in ("gradient", "ink"):
            return opt
        return "ink" if _bg_is_dark() else "gradient"

    # ---------- 打开主界面的球体动作 ----------
    def launch_out(self, ms: int = 120):
        """球先缩到 0.86、淡到 0.45，给主窗口让出视觉焦点。"""
        self._start_launch((0.86, 0.45), ms, back=False)

    def launch_in(self, ms: int = 240):
        """主窗口到位后弹回来，带一点过冲。"""
        self._start_launch((1.0, 1.0), ms, back=True)

    def _start_launch(self, target, ms: int, back: bool):
        self._ln_from = (self._ln_scale, self._ln_alpha)
        self._ln_to = target
        self._ln_t0 = self._clock.elapsed()
        self._ln_ms = max(1, int(ms))
        self._ln_back = back
        self._timer.start()
        self.update()

    def _launch_state(self, now: int):
        if self._ln_t0 < 0:
            return self._ln_scale, self._ln_alpha
        k = _clamp01((now - self._ln_t0) / self._ln_ms)
        e = _ease_out_back(k) if self._ln_back else _ease_out_cubic(k)
        s0, a0 = self._ln_from
        s1, a1 = self._ln_to
        self._ln_scale = s0 + (s1 - s0) * e
        self._ln_alpha = min(1.0, max(0.0, a0 + (a1 - a0) * e))
        if k >= 1.0:
            self._ln_t0 = -1
            self._ln_scale, self._ln_alpha = s1, a1
        return self._ln_scale, self._ln_alpha

    def apply_config(self, size: int, color: str, opacity: float,
                     style: str = "gradient"):
        self._size = max(32, int(size))
        self._color = color
        self._opacity = min(1.0, max(0.3, float(opacity)))
        self._style_opt = style or "auto"
        self._style = self._resolve_style()
        self.setWindowOpacity(self._opacity)
        self._update_dir()
        self._relayout()
        self.update()

    def move_to(self, x, y):
        """x, y 是"球左上角"的屏幕坐标（兼容旧版本保存的位置）。"""
        if x is None or y is None:
            self._place_default()
            return
        self._bx, self._by = int(x), int(y)
        self._update_dir()
        self._clamp_ball()
        self._relayout()

    # ---------- 位置 ----------
    def _screen_at_ball(self):
        scr = QGuiApplication.screenAt(
            QPoint(int(self._bx + self._size / 2), int(self._by + self._size / 2)))
        return scr or QGuiApplication.primaryScreen()

    def _place_default(self):
        geo = QGuiApplication.primaryScreen().availableGeometry()
        self._bx = geo.right() - self._size - self.MARGIN
        self._by = geo.top() + (geo.height() - self._size) // 2
        self._update_dir()

    EDGE_KEEP = 8          # 贴边时球心离屏幕边至少留这么多，球可以垂出去一半

    def _clamp_ball(self):
        """把球心收回屏幕可用区，但不强求整颗球都在屏内。

        旧版要求"整颗球进来"，贴边丢下时会被硬拉回最多 size/2（64px 球就是 32px），
        用户看到的就是"松手以后球自己跑了"。现在只守球心，球可以贴边挂出去。
        """
        geo = self._screen_at_ball().availableGeometry()
        m = self.EDGE_KEEP
        cx = min(max(self._bx + self._size / 2, geo.left() + m), geo.right() - m)
        cy = min(max(self._by + self._size / 2, geo.top() + m), geo.bottom() - m)
        self._bx, self._by = int(cx - self._size / 2), int(cy - self._size / 2)

    def _update_dir(self):
        geo = self._screen_at_ball().availableGeometry()
        cx = self._bx + self._size / 2
        new = -1 if cx >= geo.center().x() else 1
        self._dir = new

    @property
    def ball_center(self) -> QPoint:
        return QPoint(int(self._bx + self._size / 2), int(self._by + self._size / 2))

    # ---------- 拖动 ----------
    def _sync_ball_from_window(self):
        """窗口被谁挪了（系统拖动）之后，把 _bx/_by 追回来。"""
        d = float(self._size)
        self._bx = int(round(self.x() + self._cx - d / 2))
        self._by = int(round(self.y() + self._cy - d / 2))

    def _begin_drag(self, glob: QPoint) -> bool:
        """让窗口系统接管拖动：硬件级跟随，不会逐帧重排半透明窗口。"""
        self._moved = True
        self._set_mask_scale(1.0)
        self._timer.stop()
        self._hover = False
        self.update()
        wh = self.windowHandle()
        if self._use_system_move and wh is not None and wh.startSystemMove():
            self._sys_move = True
            self._sys_moved = False
            self._sys_t0 = self._clock.elapsed()
            self._up = 0
            self._poll.start()
            self._probe.start(500)
            return True
        # 系统不支持时退回自己搬：抓取点取"按下的那一点"，这样跨过阈值的那一段也不会丢
        self._grab = (self._press_pos or glob) - self.pos()
        return False

    def _probe_sys_move(self):
        """系统拖动声称开始了，窗口却没动 —— 退回手动拖，别让球卡在指针外。"""
        if not self._sys_move or self._sys_moved:
            return
        if (QCursor.pos() - (self._press_pos or QCursor.pos())).manhattanLength() < 12:
            self._probe.start(500)     # 指针还没怎么动，再给一次机会
            return
        self._sys_move = False
        self._use_system_move = False
        self._poll.stop()
        self._grab = QCursor.pos() - self.pos()

    def _poll_drag(self):
        if not self._sys_move:
            self._poll.stop()
            return
        if self._clock.elapsed() - self._sys_t0 > 15000:   # 兜底：别卡在拖动状态里
            self._end_sys_move()
            return
        if QGuiApplication.mouseButtons() & Qt.LeftButton:
            self._up = 0
            return
        self._up += 1
        if self._up >= 2:       # 连续两次读到松开，才算真的松手
            self._end_sys_move()

    def _end_sys_move(self):
        if not self._sys_move:
            return
        self._sys_move = False
        self._sys_moved = False
        self._up = 0
        self._poll.stop()
        self._probe.stop()
        self._pressed = False
        self._moved = False
        self._press_pos = None
        self._settle.start()        # 等系统拖拽收尾后再落坐标

    def _finish_drag(self):
        """松手收尾：按窗口真实位置反算球心，再定扇形朝向和画布。"""
        self._sync_ball_from_window()
        self._clamp_ball()
        self._update_dir()
        self._relayout()
        self.update()
        self.position_saved.emit(int(self._bx), int(self._by))

    def moveEvent(self, e):
        # 拖动中窗口位置由系统改，这里把球坐标追回来（系统拖动时收不到 move 事件坐标）
        if self._pressed and not self._open:
            self._sync_ball_from_window()
        if self._sys_move:
            self._sys_moved = True
            self._hold_at_edge()
        super().moveEvent(e)

    def _hold_at_edge(self):
        """系统拖动时不让球出屏：越界就把窗口顶回去，等于边走边贴边。

        以前只在松手那一下 clamp，球被硬拉回最多 size/2（64px 球 32px），
        手感就是"松手它自己跑了"。现在边拖边收，松手时已经贴好，不用再挪。
        """
        if self._edge_lock:
            return
        ox, oy = self._bx, self._by
        self._clamp_ball()
        if (self._bx, self._by) == (ox, oy):
            return
        d = float(self._size)
        self._edge_lock = True
        try:
            self.move(int(round(self._bx + d / 2 - self._cx)),
                      int(round(self._by + d / 2 - self._cy)))
        finally:
            self._edge_lock = False

    # ---------- 几何 ----------

    def _relayout(self):
        geo = self._screen_at_ball().availableGeometry()
        d = float(self._size)
        sub = d * SUB_RATIO
        fan_r = d / 2 + FAN_GAP + sub / 2
        c = self.ball_center
        center = 180.0 if self._dir < 0 else 360.0
        orient = 1.0 if self._dir < 0 else -1.0

        def pts_for(spread, rot):
            out = []
            side = 1.0 if self._dir < 0 else -1.0   # 四项始终"从上到下"排
            n = len(ACTIONS)
            for i in range(n):
                off = 1.0 - (2.0 * i / (n - 1)) if n > 1 else 0.0
                a = math.radians(center + side * spread * off + rot * orient)
                out.append((fan_r * math.cos(a), fan_r * math.sin(a)))
            return out

        def fits(pts, room):
            for px, py in pts:
                x, y = c.x() + px, c.y() + py
                if (x - sub / 2 < geo.left() + room
                        or x + sub / 2 > geo.right() - room
                        or y - sub / 2 < geo.top() + room
                        or y + sub / 2 > geo.bottom() - room):
                    return False
            return True

        # 贴边时把整个扇形朝屏幕内侧转，转到三个子球都进得来为止：
        # 先找最小转角（离边越远越不转），转不够再收到 46°、42°（角上才用得上）。
        spread, tilt = FAN_SPREAD, 0.0
        if not fits(pts_for(spread, 0.0), EDGE_ROOM):
            found = None
            for room in (EDGE_ROOM, 2.0, 0.0):
                for s in (FAN_SPREAD, 46.0, 42.0):
                    for step in range(1, 91):
                        for rot in (float(step), -float(step)):
                            if fits(pts_for(s, rot), room):
                                found = (s, rot)
                                break
                        if found:
                            break
                    if found:
                        break
                if found:
                    break
            if found:
                spread, tilt = found
            else:
                spread, tilt = 46.0, MAX_TILT
        self._tilt = tilt
        rel = pts_for(spread, tilt)

        # 窗口按真实占地算：球的涟漪/进度环也算进去，别被窗口裁掉
        reach = max(d / 2, (d / 2 + 4.5) * 1.58)
        xs = [-reach, reach]
        ys = [-reach, reach]
        for px, py in rel:
            xs += [px - sub / 2, px + sub / 2]
            ys += [py - sub / 2, py + sub / 2]
        minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
        cw = int(math.ceil(maxx - minx)) + self.PAD * 2
        ch = int(math.ceil(maxy - miny)) + self.PAD * 2

        cx = -minx + self.PAD
        cy = -miny + self.PAD
        self._cw, self._ch = cw, ch
        self._sub_d = sub
        self._fan_r = fan_r
        self._cx, self._cy = cx, cy
        self._sub_pts = [QPoint(int(round(cx + px)), int(round(cy + py)))
                         for px, py in rel]

        # 尺寸没变就别再 setFixedSize：每次重设尺寸 Windows 都会重算窗口矩形，
        # 拖完松手那一下会把窗口多挪几像素（摸起来就是球"滑一下"）
        if self.width() != cw or self.height() != ch:
            self.setFixedSize(QSize(cw, ch))
        # 窗口位置由球位置反推，保证视觉上球不动
        self.move(int(round(self._bx + d / 2 - cx)), int(round(self._by + d / 2 - cy)))
        self._update_mask()

    def _update_mask(self):
        """点击区 = 主球圆（动效时放大）+ 展开后的三个子球圆。

        基础半径比球大 4.5px：长按进度环浮在球外 3.8px 处，
        mask 不放这一点会把环裁掉半圈。
        """
        scale = self._mask_scale
        r = self._size / 2 * scale + 4.5
        reg = QRegion(int(self._cx - r), int(self._cy - r),
                      int(r * 2), int(r * 2), QRegion.Ellipse)
        if self._open or self._close_at > 0:
            for p in self._sub_pts:
                rr = self._sub_d / 2 + 3
                reg = reg.united(QRegion(int(p.x() - rr), int(p.y() - rr),
                                         int(rr * 2), int(rr * 2), QRegion.Ellipse))
        self.setMask(reg)

    def _set_mask_scale(self, scale: float):
        if abs(scale - self._mask_scale) > 0.02:
            self._mask_scale = scale
            self._update_mask()

    # ---------- 动画驱动 ----------
    def _tick(self):
        now = self._clock.elapsed()
        if self._sys_move or self._moved:
            self._timer.stop()      # 拖动期间不重绘、不判长按，省下的全给系统跟手
            return
        if self._pressed and not self._open and not self._moved \
                and now - self._press_at >= HOLD_MS:
            self._open_fan()

        expanding = self._open and (now - self._open_at) < EXPAND_MS
        closing = self._close_at > 0
        rippling = 0 <= now - self._ripple_at <= RIPPLE_MS

        if closing and now - self._close_at >= CLOSE_MS + 40:
            self._close_at = 0
            closing = False

        if rippling:
            self._set_mask_scale(1.58)
        else:
            self._set_mask_scale(1.0)

        self.update()
        if not (self._pressed or expanding or closing or rippling
                or self._ln_t0 >= 0):
            self._timer.stop()

    # ---------- 展开 / 收起 ----------
    def _open_fan(self):
        self._open = True
        self._open_at = self._clock.elapsed()
        self._hover_idx = -1
        self._update_mask()
        self._timer.start()
        QTimer.singleShot(EXPAND_MS + AUTO_CLOSE_MS, self._auto_close)

    def _auto_close(self):
        """不选就放着：超时自己收起；鼠标还停在某一项上就再等等。"""
        if not self._open:
            return
        if self._hover_idx >= 0 or self._pressed:
            QTimer.singleShot(900, self._auto_close)
            return
        self._close_fan()

    def _close_fan(self):
        if not self._open:
            return
        self._open = False
        self._close_at = max(1, self._clock.elapsed())
        self._hover_idx = -1
        self._timer.start()

    def _expand_progress(self, now: int) -> float:
        if self._open:
            return _clamp01((now - self._open_at) / EXPAND_MS)
        if self._close_at > 0:
            return 1 - _clamp01((now - self._close_at) / CLOSE_MS)
        return 0.0

    def _sub_state(self, i: int, prog: float):
        span = 1 - 2 * STAGGER_MS / EXPAND_MS
        st = _clamp01((prog - i * STAGGER_MS / EXPAND_MS) / span)
        return _ease_out_back(st), _clamp01(st * 1.6)

    # ---------- 绘制 ----------
    def _mark(self) -> QPixmap:
        pm = self._mark_pm
        if pm is not None and not pm.isNull():
            return pm
        from .icon import asset_path
        pm = QPixmap(asset_path(MARK_FILE))
        if pm.isNull():
            pm = QPixmap(1, 1)
            pm.fill(Qt.transparent)
        self._mark_pm = pm
        return pm

    def _mark_scaled(self, w_px: int) -> QPixmap | None:
        """按需要的物理像素预缩一次；逐帧 SmoothTransformation 512px 原图会拖慢每帧。"""
        pm = self._mark()
        if pm.isNull() or pm.width() <= 1 or w_px < 2:
            return None
        if self._mark_key == w_px and self._mark_sc is not None:
            return self._mark_sc
        h_px = max(1, int(round(w_px * pm.height() / pm.width())))
        # 一步 1024→50 会把细线糊掉；逐级减半到最后一步，边缘干净得多
        cur = pm
        while cur.width() // 2 >= w_px * 2:
            nw = cur.width() // 2
            cur = cur.scaled(nw, max(1, int(round(nw * pm.height() / pm.width()))),
                             Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        self._mark_sc = cur.scaled(w_px, h_px, Qt.IgnoreAspectRatio,
                                   Qt.SmoothTransformation)
        self._mark_sc.setDevicePixelRatio(self.devicePixelRatioF())
        self._mark_key = w_px
        return self._mark_sc

    def paintEvent(self, e):
        now = self._clock.elapsed()
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)

        scale = 1.0
        if self._pressed and not self._open and not self._moved:
            k = _clamp01((now - self._press_at) / PRESS_MS)
            scale = 1 - 0.06 * _ease_out_cubic(k)
        elif 0 <= now - self._ripple_at <= 220:
            k = _clamp01((now - self._ripple_at) / 200)
            scale = 0.94 + 0.085 * _ease_out_back(k) - 0.02 * k

        # 先画子球、后画主球：展开时子球从主球底下钻出来，不会糊在球面上
        prog = self._expand_progress(now)
        if prog > 0.01:
            for i in reversed(range(len(ACTIONS))):
                e, alpha = self._sub_state(i, prog)
                if alpha <= 0.02:
                    continue
                tx, ty = self._sub_pts[i].x(), self._sub_pts[i].y()
                x = self._cx + (tx - self._cx) * e
                y = self._cy + (ty - self._cy) * e
                d = self._sub_d * (0.45 + 0.55 * e)
                if i == self._hover_idx and prog >= 0.97:
                    d *= 1.05
                self._paint_sub(p, x, y, d, i, alpha)

        ln_scale, ln_alpha = self._launch_state(now)
        if ln_alpha < 0.999:
            p.setOpacity(ln_alpha)
        self._paint_ball(p, self._cx, self._cy, float(self._size), scale * ln_scale)
        if ln_alpha < 0.999:
            p.setOpacity(1.0)

        # 长按进度环：浮在球外，一眼看得出是在"充能"
        if self._pressed and not self._open and not self._moved:
            k = _clamp01((now - self._press_at) / HOLD_MS)
            if k > 0.03:
                r = self._size / 2 + 2.6
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor("#2E6BE6"), 2.8, Qt.SolidLine, Qt.RoundCap))
                p.drawArc(QRectF(self._cx - r, self._cy - r, r * 2, r * 2),
                          int(90 * 16), int(-360 * 16 * k))

        # 松手扩散环
        if 0 <= now - self._ripple_at <= RIPPLE_MS:
            k = (now - self._ripple_at) / RIPPLE_MS
            r = self._size / 2 * (1.0 + 0.5 * k)
            ring = QColor("#1A5FE8") if self._style == "gradient" else QColor("#8FA3B8")
            ring.setAlpha(int(104 * (1 - k) ** 1.6))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(ring, 2.4))
            p.drawEllipse(QRectF(self._cx - r, self._cy - r, r * 2, r * 2))

        p.end()

    def _paint_ball(self, p: QPainter, cx, cy, d, scale=1.0):
        r = d / 2 * scale
        rect = QRectF(cx - r, cy - r, r * 2, r * 2)
        grad = self._style == "gradient"
        p.setPen(Qt.NoPen)

        # 落影：球底垫一团很淡的暗，浅色壁纸上才有"浮起来"的体积
        sh = QRadialGradient(QPointF(cx + r * 0.02, cy + r * 0.30), r * 1.02)
        sh.setColorAt(0.0, QColor(6, 20, 52, 38))
        sh.setColorAt(0.66, QColor(6, 20, 52, 17))
        sh.setColorAt(1.0, QColor(6, 20, 52, 0))
        p.setBrush(sh)
        p.drawEllipse(QPointF(cx + r * 0.02, cy + r * 0.20), r * 0.99, r * 0.99)

        if grad:
            g = QLinearGradient(rect.topLeft(), rect.bottomRight())
            g.setColorAt(0.00, QColor("#4C8AFF"))
            g.setColorAt(0.34, QColor("#2A66E4"))
            g.setColorAt(0.72, QColor("#1A4CBC"))
            g.setColorAt(1.00, QColor("#0A2764"))
        else:
            g = QLinearGradient(rect.topLeft(), rect.bottomRight())
            g.setColorAt(0.0, QColor("#39414F"))
            g.setColorAt(1.0, QColor(FLOAT_BALL_INK))
        p.setBrush(g)
        p.drawEllipse(rect)

        # 左上高光：一层薄薄的径向光，把球面撑出弧度（不是塑料高光，别过）
        hi = QRadialGradient(QPointF(cx - r * 0.38, cy - r * 0.46), r * 0.92)
        hi.setColorAt(0.00, QColor(255, 255, 255, 38 if grad else 30))
        hi.setColorAt(0.50, QColor(255, 255, 255, 10))
        hi.setColorAt(1.00, QColor(255, 255, 255, 0))
        p.setBrush(hi)
        p.drawEllipse(rect)

        # 边：一道极淡的暗轮廓定形 + 上部亮边 + 底部内阴影，球才不"平"
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(4, 16, 44, 13 if grad else 28), 1.0))
        p.drawEllipse(rect.adjusted(0.5, 0.5, -0.5, -0.5))
        p.setPen(QPen(QColor(255, 255, 255, 44 if grad else 30), 1.0))
        p.drawArc(rect.adjusted(1.3, 1.3, -1.3, -1.3), 34 * 16, 146 * 16)
        p.setPen(QPen(QColor(255, 255, 255, 72), max(0.9, d * 0.013),
                      Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect.adjusted(2.2, 2.2, -2.2, -2.2), 62 * 16, 58 * 16)
        p.setPen(QPen(QColor(3, 18, 52, 46 if grad else 88),
                      max(1.2, d * 0.022), Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect.adjusted(1.8, 1.8, -1.8, -1.8), 206 * 16, 128 * 16)
        p.setPen(QPen(QColor(255, 255, 255, 74), max(1.0, d * 0.017),
                      Qt.SolidLine, Qt.RoundCap))
        p.drawArc(rect.adjusted(2.0, 2.0, -2.0, -2.0), 40 * 16, 100 * 16)

        if self._hover and not self._open:
            p.setBrush(Qt.NoBrush)
            ring = QColor("#FFFFFF") if self._style == "ink" else QColor("#0E3D9E")
            ring.setAlpha(70)
            p.setPen(QPen(ring, 1.6))
            p.drawEllipse(rect.adjusted(0.8, 0.8, -0.8, -0.8))

        pm = self._mark()
        if not pm.isNull() and pm.width() > 1:
            # 小尺寸把标记再放大一点，不然 54px 的球上线太细看不清
            ratio = MARK_RATIO if d >= 68 else MARK_RATIO + 0.04
            w = d * ratio * scale
            dpr = self.devicePixelRatioF() or 1.0
            sc = self._mark_scaled(max(2, int(round(w * dpr))))
            if sc is not None:
                wl = sc.width() / dpr
                hl = sc.height() / dpr
                # 贴到设备像素整数格上，差半像素整张标记就糊一层
                ox = round((cx - wl / 2) * dpr) / dpr
                oy = round((cy - hl / 2) * dpr) / dpr
                p.drawPixmap(QPointF(ox, oy), sc)

    def _paint_sub(self, p: QPainter, cx, cy, d, idx, alpha):
        r = d / 2
        rect = QRectF(cx - r, cy - r, r * 2, r * 2)
        p.setOpacity(alpha)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(23, 43, 77, 40))
        p.drawEllipse(rect.adjusted(-1, 2, 1, 3))
        p.setBrush(QColor("#FFFFFF"))
        p.setPen(QPen(QColor("#B9C7DA"), 1))
        p.drawEllipse(rect)

        col = QColor("#1550C8")
        pen = QPen(col, max(1.6, d * 0.043))
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        u = d * 0.30

        if idx == 0:      # 截图：四个取景角
            k = u * 0.54
            for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                ax, ay = cx + sx * u, cy + sy * u
                p.drawLine(QPoint(int(ax), int(ay)), QPoint(int(ax - sx * k), int(ay)))
                p.drawLine(QPoint(int(ax), int(ay)), QPoint(int(ax), int(ay - sy * k)))
        elif idx == 1:    # 随手写：一支斜放的铅笔（实心笔尖 + 笔杆）
            tx, ty = cx - u * 0.76, cy + u * 0.76
            ex, ey = cx + u * 0.60, cy - u * 0.60
            vx, vy = ex - tx, ey - ty
            ln = math.hypot(vx, vy) or 1.0
            ax, ay = vx / ln, vy / ln
            nx, ny = -ay, ax
            bx, by = tx + ax * ln * 0.30, ty + ay * ln * 0.30
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            # 笔尖
            p.drawPolygon(QPolygonF([
                QPointF(tx, ty),
                QPointF(bx + nx * u * 0.21, by + ny * u * 0.21),
                QPointF(bx - nx * u * 0.21, by - ny * u * 0.21),
            ]))
            # 笔杆（略收窄）
            p.drawPolygon(QPolygonF([
                QPointF(bx + nx * u * 0.17, by + ny * u * 0.17),
                QPointF(ex + nx * u * 0.13, ey + ny * u * 0.13),
                QPointF(ex - nx * u * 0.13, ey - ny * u * 0.13),
                QPointF(bx - nx * u * 0.17, by - ny * u * 0.17),
            ]))
            p.setBrush(Qt.NoBrush)
            p.setPen(pen)
        elif idx == 2:    # 划词存：三道横线，长度递减
            for i, ww in enumerate((1.76, 1.32, 0.86)):
                yy = cy - u * 0.60 + i * u * 0.60
                p.drawLine(QPoint(int(cx - u * 0.88), int(yy)),
                           QPoint(int(cx - u * 0.88 + u * ww), int(yy)))
        else:             # 笔记库：一叠卡片
            for i in range(3):
                yy = cy - u * 0.56 + i * u * 0.42
                p.drawRoundedRect(QRectF(cx - u * 0.78, yy, u * 1.56, u * 0.40),
                                  d * 0.05, d * 0.05)
        p.setOpacity(1.0)

    # ---------- 鼠标 ----------
    def _hit_sub(self, pos: QPoint) -> int:
        if self._expand_progress(self._clock.elapsed()) < 0.9:
            return -1
        lim = self._sub_d / 2 + 3
        for i, pt in enumerate(self._sub_pts):
            if (pos - pt).manhattanLength() <= lim * 1.35:
                return i
        return -1

    def _on_ball(self, pos: QPoint) -> bool:
        c = QPoint(int(self._cx), int(self._cy))
        return (pos - c).manhattanLength() <= self._size * 0.72

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self._close_fan() if self._open else self._open_fan()
            return
        if e.button() != Qt.LeftButton:
            return
        if self._sys_move:
            self._end_sys_move()
        pos = e.position().toPoint()
        if self._open:
            idx = self._hit_sub(pos)
            if idx >= 0:
                self._activate(idx)
                return
            if not self._on_ball(pos):
                self._close_fan()
                return
        self._pressed = True
        self._press_at = self._clock.elapsed()
        self._press_pos = e.globalPosition().toPoint()
        self._grab = self._press_pos - self.pos()
        self._moved = False
        self._timer.start()

    def mouseMoveEvent(self, e):
        pos = e.position().toPoint()
        if not self._pressed:
            if self._open:
                idx = self._hit_sub(pos)
                if idx != self._hover_idx:
                    self._hover_idx = idx
                    self.update()
            return
        if self._press_pos is None or self._sys_move:
            return
        glob = e.globalPosition().toPoint()
        if not self._moved:
            slack = max(5, QApplication.startDragDistance() // 2)
            if (glob - self._press_pos).manhattanLength() <= slack:
                return          # 还当是"按着没动"，长按进度环继续走
            if self._open:
                self._moved = True
                return
            if self._begin_drag(glob):
                return
        tgt = glob - self._grab
        if tgt != self.pos():
            self.move(tgt)
            self._sync_ball_from_window()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        if self._sys_move:
            self._end_sys_move()
            return
        if not self._pressed:
            return
        held = self._clock.elapsed() - self._press_at
        was_moved = self._moved
        self._pressed = False
        self._moved = False
        self._press_pos = None

        if was_moved:
            self._settle.start()        # 走同一条收尾，别在两处各算一套坐标
        elif self._open:
            if not self._on_ball(e.position().toPoint()):
                self._close_fan()
        elif held < HOLD_MS:
            self._ripple_at = self._clock.elapsed()
            self._set_mask_scale(1.58)
            self.update()
            self.clicked.emit()
        self._timer.start()

    def enterEvent(self, e):
        self._hover = True
        self.hovered.emit()
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self._hover_idx = -1
        self.update()

    def _activate(self, idx: int):
        self._close_fan()
        self.action_requested.emit(ACTIONS[idx] if 0 <= idx < len(ACTIONS) else "shot")

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        act_search = QAction(tr("搜索笔记", "Search notes"), self)
        act_search.triggered.connect(lambda: self.action_requested.emit("search"))
        act_settings = QAction(tr("打开设置", "Open settings"), self)
        act_settings.triggered.connect(self.open_settings_requested.emit)
        act_hide = QAction(tr("隐藏悬浮窗", "Hide floating button"), self)
        act_hide.triggered.connect(self.hide_requested.emit)
        menu.addAction(act_search)
        menu.addSeparator()
        menu.addAction(act_settings)
        menu.addAction(act_hide)
        menu.exec(e.globalPos())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and self._open:
            self._close_fan()
