"""系统级全局快捷键（应用不聚焦也生效）。

实现策略：
- Windows：RegisterHotKey + QAbstractNativeEventFilter 接收 WM_HOTKEY
- Linux/X11：XGrabKey + QSocketNotifier 读取 X 事件
- macOS：暂不支持（返回 False，由调用方回退到应用内快捷键）

注意：QShortcut 只是应用内快捷键，不能代替这里的系统级热键。
"""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QObject, Signal, QAbstractNativeEventFilter, QSocketNotifier, QTimer

from .i18n import tr

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN = 0x1, 0x2, 0x4, 0x8
WM_HOTKEY = 0x0312


def parse_sequence(seq: str) -> tuple[bool, bool, bool, bool, str]:
    """把 "Ctrl+Shift+A" 解析为 (ctrl, alt, shift, meta, key)。"""
    seq = (seq or "").strip()
    if not seq:
        raise ValueError("快捷键为空")
    parts = [p.strip() for p in seq.split("+") if p.strip()]
    if not parts:
        raise ValueError("快捷键为空")
    key = parts[-1]
    mods = {p.lower() for p in parts[:-1]}
    ctrl = bool(mods & {"ctrl", "control"})
    alt = bool(mods & {"alt", "option"})
    shift = bool(mods & {"shift"})
    meta = bool(mods & {"meta", "win", "cmd", "command", "super"})
    return ctrl, alt, shift, meta, key


_VK_SPECIAL = {
    "SPACE": 0x20, "TAB": 0x09, "ESC": 0x1B, "ESCAPE": 0x1B,
    "ENTER": 0x0D, "RETURN": 0x0D, "BACKSPACE": 0x08, "DELETE": 0x2E,
    "INSERT": 0x2D, "HOME": 0x24, "END": 0x23,
    "PAGEUP": 0x21, "PAGEDOWN": 0x22,
    "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27,
    "PRINT": 0x2C,
}


def _win_vk(key: str) -> int:
    k = key.upper()
    if len(k) == 1 and (k.isalnum()):
        return ord(k)
    if k.startswith("F") and k[1:].isdigit() and 1 <= int(k[1:]) <= 24:
        return 0x70 + int(k[1:]) - 1
    if k in _VK_SPECIAL:
        return _VK_SPECIAL[k]
    raise ValueError(f"不支持的按键：{key}")


# ---------------- Windows ----------------
if sys.platform.startswith("win"):
    _user32 = ctypes.windll.user32
    _user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    _user32.RegisterHotKey.restype = wintypes.BOOL
    _user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.UnregisterHotKey.restype = wintypes.BOOL

    class _WinHotkeyFilter(QAbstractNativeEventFilter):
        def __init__(self, hotkey_id: int, callback):
            super().__init__()
            self.hotkey_id = hotkey_id
            self.callback = callback

        def nativeEventFilter(self, eventType, message):
            # PySide6 6.8 传进来的是 QByteArray，不是 bytes；直接 str() 会得到
            # "PySide6.QtCore.QByteArray(b'windows_generic_MSG')"，永远匹配不上，
            # 于是热键注册成功却收不到 WM_HOTKEY。统一转成纯字符串再判断。
            try:
                if isinstance(eventType, (bytes, bytearray)):
                    et = bytes(eventType).decode("utf-8", "ignore")
                elif hasattr(eventType, "data"):
                    et = bytes(eventType.data()).decode("utf-8", "ignore")
                else:
                    et = str(eventType)
            except Exception:
                et = ""
            if et in ("windows_generic_MSG", "windows_dispatcher_MSG"):
                try:
                    msg = wintypes.MSG.from_address(int(message))
                except Exception:
                    return False, 0
                if msg.message == WM_HOTKEY and int(msg.wParam) == self.hotkey_id:
                    # 原生消息回调里不直接跑 UI 逻辑（截图 / 弹窗 / 切页），
                    # 推迟到事件循环下一拍，避免重入系统消息分发。
                    QTimer.singleShot(0, self.callback)
                    return True, 0
            return False, 0


# ---------------- X11 ----------------
class _X11Backend:
    KeyPress = 2
    GrabModeAsync = 1
    LockMask = 2
    Mod2Mask = 16

    class XKeyEvent(ctypes.Structure):
        _fields_ = [
            ("type", ctypes.c_int),
            ("serial", ctypes.c_ulong),
            ("send_event", ctypes.c_int),
            ("display", ctypes.c_void_p),
            ("window", ctypes.c_ulong),
            ("root", ctypes.c_ulong),
            ("subwindow", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("x", ctypes.c_int), ("y", ctypes.c_int),
            ("x_root", ctypes.c_int), ("y_root", ctypes.c_int),
            ("state", ctypes.c_uint), ("keycode", ctypes.c_uint),
            ("same_screen", ctypes.c_int),
        ]

    def __init__(self):
        self.lib = ctypes.CDLL("libX11.so.6")
        self.lib.XOpenDisplay.restype = ctypes.c_void_p
        self.lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.lib.XDefaultRootWindow.restype = ctypes.c_ulong
        self.lib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        self.lib.XStringToKeysym.restype = ctypes.c_ulong
        self.lib.XStringToKeysym.argtypes = [ctypes.c_char_p]
        self.lib.XKeysymToKeycode.restype = ctypes.c_ubyte
        self.lib.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.lib.XGrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint,
                                      ctypes.c_ulong, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        self.lib.XUngrabKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong]
        self.lib.XFlush.argtypes = [ctypes.c_void_p]
        self.lib.XPending.restype = ctypes.c_int
        self.lib.XPending.argtypes = [ctypes.c_void_p]
        self.lib.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.lib.XConnectionNumber.restype = ctypes.c_int
        self.lib.XConnectionNumber.argtypes = [ctypes.c_void_p]
        self.lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
        self.display = self.lib.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError("无法连接 X11 显示服务")
        self.root = self.lib.XDefaultRootWindow(self.display)
        self._grabbed: tuple[int, list[int]] | None = None

    def _keysym(self, key: str) -> int:
        k = key.lower()
        name = {
            "space": b"space", "tab": b"Tab", "esc": b"Escape",
            "escape": b"Escape", "enter": b"Return", "return": b"Return",
        }.get(k)
        if name is None:
            if len(key) == 1:
                name = key.lower().encode()
            else:
                name = key.encode()
        ks = self.lib.XStringToKeysym(name)
        if ks == 0:
            raise ValueError(f"不支持的按键：{key}")
        return ks

    def grab(self, ctrl, alt, shift, meta, key):
        if meta:
            raise ValueError("X11 下暂不支持 Super/Win 组合键")
        mods = 0
        if ctrl: mods |= 0x4      # ControlMask
        if shift: mods |= 0x1     # ShiftMask
        if alt: mods |= 0x8       # Mod1Mask
        keycode = self.lib.XKeysymToKeycode(self.display, self._keysym(key))
        if not keycode:
            raise ValueError(f"无法映射按键：{key}")
        combos = [mods, mods | self.Mod2Mask, mods | self.LockMask,
                  mods | self.Mod2Mask | self.LockMask]
        for m in combos:
            self.lib.XGrabKey(self.display, keycode, m, self.root, True,
                              self.GrabModeAsync, self.GrabModeAsync)
        self.lib.XFlush(self.display)
        self._grabbed = (keycode, combos)
        return keycode

    def ungrab(self):
        if not self._grabbed:
            return
        keycode, combos = self._grabbed
        for m in combos:
            self.lib.XUngrabKey(self.display, keycode, m, self.root)
        self.lib.XFlush(self.display)
        self._grabbed = None

    def pending(self) -> int:
        return self.lib.XPending(self.display)

    def next_type(self) -> int:
        buf = ctypes.create_string_buffer(192)
        self.lib.XNextEvent(self.display, buf)
        ev = self.XKeyEvent.from_buffer_copy(buf)
        return ev.type

    def fd(self) -> int:
        return self.lib.XConnectionNumber(self.display)

    def close(self):
        try:
            self.ungrab()
        finally:
            if self.display:
                self.lib.XCloseDisplay(self.display)
                self.display = None


class GlobalHotkey(QObject):
    triggered = Signal()
    status_changed = Signal(bool, str)   # (是否生效, 说明)

    HOTKEY_ID = 0xB001

    def __init__(self, app, parent=None, hotkey_id: int | None = None):
        super().__init__(parent)
        self._app = app
        # 系统级热键靠 id 区分：同一个进程里挂多个热键时，每个实例必须有各自的 id，
        # 否则后注册的会把先注册的顶掉（WM_HOTKEY 的 wParam 也对不上）。
        self._id = self.HOTKEY_ID if hotkey_id is None else int(hotkey_id)
        self._seq: str | None = None
        self._backend = None
        self._filter = None
        self._notifier = None
        self._native_ok = False

    def current(self) -> str | None:
        return self._seq

    def register(self, seq: str) -> tuple[bool, str]:
        self.unregister()
        if not seq:
            return False, tr("尚未设置快捷键", "No shortcut set")
        if sys.platform.startswith("win"):
            ok, msg = self._register_win(seq)
        elif sys.platform.startswith("linux"):
            ok, msg = self._register_x11(seq)
        else:
            ok, msg = False, tr("当前系统暂不支持全局快捷键，已回退为应用内快捷键",
                                "Global hotkey unavailable; using in-app shortcut")
        self._native_ok = ok
        if ok:
            self._seq = seq
        self.status_changed.emit(ok, msg)
        return ok, msg

    # ---------- Windows ----------
    def _register_win(self, seq: str) -> tuple[bool, str]:
        try:
            ctrl, alt, shift, meta, key = parse_sequence(seq)
            mods = (MOD_CONTROL if ctrl else 0) | (MOD_ALT if alt else 0) | \
                   (MOD_SHIFT if shift else 0) | (MOD_WIN if meta else 0)
            if mods == 0:
                return False, tr("全局快捷键需要包含 Ctrl/Alt/Shift/Win",
                                 "Global shortcut needs Ctrl/Alt/Shift/Win")
            vk = _win_vk(key)
            if not _user32.RegisterHotKey(None, self._id, mods, vk):
                return False, tr("快捷键注册失败（可能已被其他程序占用）",
                                 "Registration failed (maybe already in use)")
            self._filter = _WinHotkeyFilter(self._id, self.triggered.emit)
            self._app.installNativeEventFilter(self._filter)
            return True, tr(f"全局快捷键 {seq} 已生效", f"Global shortcut {seq} active")
        except Exception as e:
            return False, str(e)

    # ---------- X11 ----------
    def _register_x11(self, seq: str) -> tuple[bool, str]:
        try:
            ctrl, alt, shift, meta, key = parse_sequence(seq)
            be = _X11Backend()
            be.grab(ctrl, alt, shift, meta, key)
            self._backend = be
            self._notifier = QSocketNotifier(be.fd(), QSocketNotifier.Read, self)
            self._notifier.activated.connect(self._drain_x11)
            return True, tr(f"全局快捷键 {seq} 已生效", f"Global shortcut {seq} active")
        except Exception as e:
            return False, tr(f"全局快捷键不可用：{e}", f"Global shortcut unavailable: {e}")

    def _drain_x11(self, *_):
        be = self._backend
        if not be:
            return
        try:
            while be.pending():
                if be.next_type() == _X11Backend.KeyPress:
                    self.triggered.emit()
        except Exception:
            pass

    # ---------- 通用 ----------
    def unregister(self):
        if self._filter is not None:
            try:
                self._app.removeNativeEventFilter(self._filter)
            except Exception:
                pass
            self._filter = None
        if sys.platform.startswith("win"):
            try:
                _user32.UnregisterHotKey(None, self._id)
            except Exception:
                pass
        if self._notifier is not None:
            try:
                self._notifier.setEnabled(False)
                self._notifier.deleteLater()
            except Exception:
                pass
            self._notifier = None
        if self._backend is not None:
            try:
                self._backend.close()
            except Exception:
                pass
            self._backend = None
        self._seq = None
        self._native_ok = False

    def native_ok(self) -> bool:
        return self._native_ok
