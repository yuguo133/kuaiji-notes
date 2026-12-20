"""应用控制器：串联悬浮窗、全局快捷键、截图识字流程与设置实时生效。"""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, Qt, QTimer, QRect, QElapsedTimer

from PySide6.QtGui import QShortcut, QKeySequence, QGuiApplication, QCursor
from PySide6.QtWidgets import QLabel

from .capture_flow import CaptureFlow
from .config import COLOR_PRIMARY, COLOR_CARD, COLOR_TEXT, COLOR_HAIRLINE, FONT_SMALL
from .defaults import SPARK_CATEGORY
from .float_window import FloatingButton
from .hotkey import GlobalHotkey
from .storage import ImageStore
from .i18n import tr
from .widgets.quick_note import QuickNote
from .widgets.toast import Toast


class AppController(QObject):
    def __init__(self, app, db, window):
        super().__init__(window)
        self._app = app
        self._db = db
        self._window = window
        self._main_shown = False
        self._started_at = time.monotonic()
        self._app_shortcuts: dict[str, QShortcut] = {}

        self.images = ImageStore(db.base_dir)
        self.flow = CaptureFlow(db, window, self.images, parent=self)

        self.float = FloatingButton(parent=None)
        self._rv_clock = QElapsedTimer()
        self._rv_t = {"from": QRect(0, 0, 1, 1), "to": QRect(0, 0, 1, 1), "ms": 240}
        self._rv_timer = QTimer(self)
        self._rv_timer.setInterval(16)
        self._rv_timer.timeout.connect(self._rv_tick)
        self.float.clicked.connect(self._start_capture)
        self.float.hovered.connect(self._warm_ocr)
        self.float.open_settings_requested.connect(self._open_settings)
        self.float.hide_requested.connect(self._hide_float)
        self.float.position_saved.connect(self._save_float_pos)
        self.float.action_requested.connect(self._float_action)
        self._clip_before = ""
        self._clip_seq_before = 0
        self._clip_waited = 0
        self._clip_serial = 0
        self._clip_timer = QTimer(self)
        self._clip_timer.setSingleShot(True)
        self._clip_timer.timeout.connect(self._clip_poll)
        self._quick: QuickNote | None = None

        # 四个系统级热键，各占一个 id（同一进程里 id 不能重复）：
        # 截图 / 随手写 / 剪贴板存 / 搜索。任何一个注册不上，就退化成应用内快捷键。
        self.hotkey = GlobalHotkey(app, parent=self, hotkey_id=0xB001)
        self.hotkey.triggered.connect(self._start_capture)
        self.hotkey_quick = GlobalHotkey(app, parent=self, hotkey_id=0xB002)
        self.hotkey_quick.triggered.connect(self._open_quick_at_cursor)
        self.hotkey_clip = GlobalHotkey(app, parent=self, hotkey_id=0xB003)
        self.hotkey_clip.triggered.connect(self._clip_to_note)
        self.hotkey_search = GlobalHotkey(app, parent=self, hotkey_id=0xB004)
        self.hotkey_search.triggered.connect(self._open_search)
        self._hotkeys = {
            "hotkey": (self.hotkey, self._start_capture),
            "hotkey_quick": (self.hotkey_quick, self._open_quick_at_cursor),
            "hotkey_clip": (self.hotkey_clip, self._clip_to_note),
            "hotkey_search": (self.hotkey_search, self._open_search),
        }
        for hk, _ in self._hotkeys.values():
            hk.status_changed.connect(self._on_hotkey_status)

        # 应用内再留一个 Ctrl+K：面板开着的时候，热键多半也被系统吞了，这个更顺手。
        self._search_shortcut = QShortcut(QKeySequence("Ctrl+K"), window)
        self._search_shortcut.setContext(Qt.ApplicationShortcut)
        self._search_shortcut.activated.connect(self._open_search)

        window.settings_changed.connect(self.apply_settings)
        self.apply_settings(db.get_settings(), initial=True)

    # ---------- 设置生效 ----------
    def apply_settings(self, s: dict, initial: bool = False):
        enabled = bool(s.get("float_enabled", True))
        self.float.apply_config(
            int(s.get("float_size", 64)),
            s.get("float_color", COLOR_PRIMARY),
            float(s.get("float_opacity", 0.95)),
            s.get("float_style", "gradient"),
        )
        if s.get("float_x") is not None and s.get("float_y") is not None:
            self.float.move_to(s.get("float_x"), s.get("float_y"))
        if enabled and self._main_shown:
            self.float.show()
            self.float.raise_()
        else:
            self.float.hide()

        # 全局快捷键：截图 / 随手写 / 剪贴板存 / 搜索，各自独立开关
        for name, (hk, action) in self._hotkeys.items():
            seq = s.get(name, "")
            on = bool(s.get(name + "_enabled", True)) and bool(seq) and bool(
                s.get("hotkey_enabled", True) or name != "hotkey")
            if on:
                if hk.current() != seq:
                    ok, _msg = hk.register(seq)
                    self._setup_app_shortcut(name, None if ok else seq, action)
            else:
                hk.unregister()
                self._setup_app_shortcut(name, None, action)

    def _on_hotkey_status(self, ok: bool, msg: str):
        if not ok and self._main_shown:
            Toast.show_message(self._window, msg, 2600)

    def _setup_app_shortcut(self, name: str, seq: str | None, action=None):
        """全局热键注册不上时的退路：应用内快捷键，至少窗口在前台时还能按。"""
        old = self._app_shortcuts.pop(name, None)
        if old is not None:
            try:
                old.setEnabled(False)
                old.deleteLater()
            except RuntimeError:
                pass
        if seq and action is not None:
            try:
                sc = QShortcut(QKeySequence(seq), self._window)
                sc.setContext(Qt.ApplicationShortcut)
                sc.activated.connect(action)
                self._app_shortcuts[name] = sc
            except Exception:
                pass

    # ---------- 生命周期 ----------
    def on_main_shown(self):
        self._main_shown = True
        s = self._db.get_settings()
        if s.get("float_enabled", True):
            self.float.show()
            self.float.raise_()

    def shutdown(self):
        for hk, _ in self._hotkeys.values():
            try:
                hk.unregister()
            except Exception:
                pass
        palette = getattr(self._window, "_palette", None)
        if palette is not None:
            try:
                palette.close()
            except RuntimeError:
                pass
        if self._quick is not None:
            try:
                self._quick.close()
            except RuntimeError:
                pass

    # ---------- 悬浮窗事件 ----------
    def _open_settings(self):
        self._window.showNormal()
        self._window.raise_()
        self._window.activateWindow()
        self._window.open_settings()

    def _hide_float(self):
        self.float.hide()
        self._db.set_setting("float_enabled", False)
        if hasattr(self._window, "reload_settings"):
            self._window.reload_settings()
        Toast.show_message(self._window, tr(
            "悬浮窗已隐藏，可在设置中重新开启",
            "Floating button hidden — re-enable it in Settings"))

    def _save_float_pos(self, x: int, y: int):
        self._db.set_setting("float_x", x)
        self._db.set_setting("float_y", y)

    def _start_capture(self):
        """截图这条路上顺手把 OCR 引擎叫起来。

        启动时不再预热（省 90MB 内存 + 800MB 提交），改成「鼠标搭上球、或按下
        截图热键」才拉；加载那一两秒正好被「拖选区」吃掉，用户感觉不到。
        """
        self._warm_ocr()
        self.flow.start()

    def _warm_ocr(self):
        """按需把 OCR 拉起来；ocr 模块本身也懒导入，见 ocr.py 顶部说明。"""
        # 刚启动那两秒不动：球是浮在最上面的，如果它正好出现在鼠标底下，
        # Qt 会补一个 enter，等于又变成「一启动就加载」。等两秒就只为真悬停服务了。
        if time.monotonic() - self._started_at < 2.5:
            return
        from . import ocr
        ocr.preload_async()

    # ---------- 扇形四项 ----------
    def _show_main(self):
        """点球打开：窗口先在原位以 0 透明度把首帧算完，再从球的方向"长"出来，
        球缩一下再弹回。整条时间线用自己的 16ms 时钟推，避免首次 show 期间
        QPropertyAnimation 的首个 tick 被拖到 200ms 之后。"""
        win = self._window
        if win.isVisible() and not win.isMinimized():
            win.showNormal()
            win.raise_()
            win.activateWindow()
            return

        target = QRect(win.geometry())
        if target.width() < 200:
            target = QRect(0, 0, 1000, 680)
        small = QRect(0, 0, int(target.width() * 0.96), int(target.height() * 0.96))
        small.moveCenter(target.center())
        c = self.float.ball_center
        small.translate(14 if c.x() > target.center().x() else -14,
                        14 if c.y() > target.center().y() else -14)

        # 透明状态下先 show：首帧布局/首绘的开销在这里吃掉，用户看不到
        win.setWindowOpacity(0.0)
        win.showNormal()
        win.setGeometry(small)
        win.raise_()
        win.activateWindow()

        try:
            self.float.launch_out()
        except (AttributeError, RuntimeError):
            pass

        self._rv_t = {"from": QRect(small), "to": QRect(target), "ms": 240, "beat": 0}
        self._rv_clock.invalidate()
        self._rv_timer.start(16)
        self._rv_tick()

    def _rv_tick(self):
        win = self._window
        d = self._rv_t
        if d["beat"] == 0:
            # 起点帧：窗口还是全透明的小尺寸。首绘的开销落在这帧之后，
            # 所以时钟留到下一帧再起，免得动画一开始就跳到后半段。
            d["beat"] = 1
            win.setGeometry(d["from"])
            win.setWindowOpacity(0.0)
            return
        if not self._rv_clock.isValid():
            self._rv_clock.start()
        el = self._rv_clock.elapsed()
        k = min(1.0, el / float(d["ms"]))
        e = 1.0 - (1.0 - k) ** 3          # OutCubic
        a, b = d["from"], d["to"]
        win.setGeometry(QRect(
            int(a.x() + (b.x() - a.x()) * e),
            int(a.y() + (b.y() - a.y()) * e),
            int(a.width() + (b.width() - a.width()) * e),
            int(a.height() + (b.height() - a.height()) * e),
        ))
        fk = min(1.0, el / 200.0)
        win.setWindowOpacity(min(1.0, 1.0 - (1.0 - fk) ** 2))   # OutQuad
        if k >= 1.0:
            self._rv_timer.stop()
            win.setGeometry(b)
            win.setWindowOpacity(1.0)
            try:
                self.float.launch_in()
            except (AttributeError, RuntimeError):
                pass

    def _float_action(self, name: str):
        if name == "shot":
            self._start_capture()
        elif name == "library":
            self._show_main()
            self._window.go_top(2)
        elif name == "quick":
            self._open_quick()
        elif name == "clip":
            self._clip_save()
        elif name == "search":
            self._open_search()

    def _open_quick(self):
        """随手写：在球旁边开一枚小窗，不打开主界面、不抢走当前窗口。"""
        if self._quick is None:
            self._quick = QuickNote()
            self._quick.saved.connect(self._save_quick)
        c = self.float.ball_center
        scr = QGuiApplication.screenAt(c) or QGuiApplication.primaryScreen()
        self._quick.open_at(c, toward_left=c.x() > scr.availableGeometry().center().x())

    def _open_quick_at_cursor(self):
        """热键版随手写：在鼠标这儿开，主界面一直是关着的。"""
        if self._quick is None:
            self._quick = QuickNote()
            self._quick.saved.connect(self._save_quick)
        pos = QCursor.pos()
        scr = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        self._quick.open_at(pos, toward_left=pos.x() > scr.availableGeometry().center().x())

    def _open_search(self):
        """热键版搜索：先把窗口叫出来，再浮面板。窗口本来就开着就只浮面板。"""
        if not self._window.isVisible() or self._window.isMinimized():
            self._show_main()
        QTimer.singleShot(0, self._window.open_search)

    def _flash(self, text: str, ms: int = 1600):
        """主界面关着的时候也要有一句确认：贴在鼠标旁边，自己淡掉。"""
        old = getattr(self, "_pill", None)
        if old is not None:
            try:
                old.close()
            except RuntimeError:
                pass
        pill = QLabel(text)
        pill.setWindowFlags(Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        pill.setAttribute(Qt.WA_TranslucentBackground, True)
        pill.setStyleSheet(
            f"background:{COLOR_CARD}; color:{COLOR_TEXT};"
            f"border:1px solid {COLOR_HAIRLINE}; border-radius:9px;"
            f"font-size:{FONT_SMALL}px; padding:8px 14px;")
        pill.adjustSize()
        pos = QCursor.pos()
        scr = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        geo = scr.availableGeometry()
        x = pos.x() + 14
        y = pos.y() + 18
        if x + pill.width() > geo.right() - 8:
            x = pos.x() - pill.width() - 14
        if y + pill.height() > geo.bottom() - 8:
            y = pos.y() - pill.height() - 18
        x = max(geo.left() + 8, min(x, geo.right() - pill.width() - 8))
        y = max(geo.top() + 8, min(y, geo.bottom() - pill.height() - 8))
        pill.move(int(x), int(y))
        pill.show()
        QTimer.singleShot(ms, pill.close)
        self._pill = pill

    def _save_quick(self, text: str):
        text = (text or "").strip()
        if not text:
            return
        title = text.splitlines()[0][:40]
        self._db.add_note(title=title, body=text,
                          category=SPARK_CATEGORY, tags=[])
        try:
            self._window.refresh_library()
        except (AttributeError, RuntimeError):
            pass

    def _clip_to_note(self):
        """剪贴板存：不管窗口开没开，Ctrl+Alt+V 就把剪贴板那段文字收进库。"""
        text = (QGuiApplication.clipboard().text() or "").strip()
        if not text:
            self._flash(tr("剪贴板里没有文字", "Clipboard is empty"))
            return
        if len(text) > 20000:
            text = text[:20000]
        try:
            latest = self._db.list_notes()[:1]
        except Exception:  # noqa: BLE001
            latest = []
        if latest and (latest[0].get("body") or "").strip() == text:
            self._flash(tr("这条刚才已经存过了", "Already saved a moment ago"))
            return
        title = text.splitlines()[0][:40]
        self._db.add_note(title=title, body=text, category="", tags=[])
        try:
            self._window.refresh_library()
        except (AttributeError, RuntimeError):
            pass
        head = title[:14] + ("…" if len(title) > 14 else "")
        self._flash(tr(f"已存 {len(text)} 字 · {head}", f"Saved {len(text)} chars · {head}"))

    def _clip_save(self):
        """划词存：先把当前选中文字复制过来，再开一张带正文的草稿。

        悬浮球现在是 WindowDoesNotAcceptFocus，点它不会把前台窗口抢走，
        所以 Ctrl+C 能发给真正选字的应用。复制后按系统剪贴板序号轮询
        最多约 0.75 秒（有些应用复制慢），拿到文字再开编辑页；抓不到时
        用贴在鼠标旁的 _flash 提示，不能挂在可能隐藏着的主窗口 Toast 上。
        """
        self._clip_timer.stop()
        self._clip_serial += 1
        serial = self._clip_serial
        clip = QGuiApplication.clipboard()
        self._clip_before = clip.text() or ""
        self._clip_seq_before = _clipboard_sequence()
        self._clip_waited = 0
        # 等这一下鼠标点击收尾（扇形先收起）再把 Ctrl+C 发给前台应用
        QTimer.singleShot(35, lambda s=serial: self._clip_send(s))
        self._clip_timer.start(110)

    def _clip_send(self, serial: int):
        if serial != self._clip_serial:
            return
        _send_copy()

    def _clip_poll(self):
        self._clip_waited += 80
        text = (QGuiApplication.clipboard().text() or "").strip()
        seq = _clipboard_sequence()
        if seq > 0 and self._clip_seq_before > 0:
            changed = seq != self._clip_seq_before
        else:
            changed = bool(text) and text != (self._clip_before or "").strip()
        if changed and text:
            self._clip_timer.stop()
            self._clip_serial += 1
            self._clip_take(text)
            return
        if self._clip_waited >= 760:
            self._clip_timer.stop()
            self._clip_serial += 1
            self._clip_fail()
            return
        # 个别应用（或首次按键时序）没响应：中间补发一次 Ctrl+C
        if self._clip_waited == 240:
            _send_copy()
        self._clip_timer.start(80)

    def _clip_take(self, text: str | None = None):
        if text is None:
            text = (QGuiApplication.clipboard().text() or "").strip()
        if not text:
            self._clip_fail()
            return
        if len(text) > 20000:
            text = text[:20000]
        title = text.splitlines()[0][:40]
        draft_id = self._db.add_draft(title=title, body=text, tags=[], image_path=None)
        self._show_main()
        self._window.open_note_edit_by_id(int(draft_id))
        Toast.show_message(self._window, tr(
            f"已抓取 {len(text)} 字，改完即可存入笔记库",
            f"Grabbed {len(text)} chars — edit then save"))

    def _clip_fail(self):
        self._flash(tr(
            "没有抓到文字：先选中一段文字，再点「划词存」",
            "No text grabbed — select some text, then use Clip save"), 2400)


def _clipboard_sequence() -> int:
    """Windows 剪贴板序号；变化就说明发生了新的复制（同文重复复制也算）。"""
    try:
        import ctypes
        return int(ctypes.windll.user32.GetClipboardSequenceNumber())
    except Exception:
        return 0


def _send_copy():
    """给当前前台窗口发一次 Ctrl+C（划词存要先拿到选中文本）。"""
    try:
        import ctypes
        KEYUP = 0x0002
        ctypes.windll.user32.keybd_event(0x11, 0, 0, 0)        # Ctrl down
        ctypes.windll.user32.keybd_event(0x43, 0, 0, 0)        # C down
        ctypes.windll.user32.keybd_event(0x43, 0, KEYUP, 0)    # C up
        ctypes.windll.user32.keybd_event(0x11, 0, KEYUP, 0)    # Ctrl up
    except Exception:
        pass
