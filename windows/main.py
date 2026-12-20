"""快记 入口：数据层 → 主界面 → 启动动画 → 悬浮窗与快捷键。"""
from __future__ import annotations

import os
import sys
import threading


def _enable_per_monitor_v2():
    """必须在创建任何 Qt 对象前声明 Windows DPI 感知。"""
    if sys.platform != "win32":
        return
    import ctypes
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = (HANDLE)-4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except (AttributeError, OSError):
        pass


_enable_per_monitor_v2()

from PySide6.QtCore import Qt, QTimer, QElapsedTimer
from PySide6.QtWidgets import QApplication

from app.config import COLOR_PRIMARY
from app.db import Database
from app.i18n import set_language
from app.icon import render_app_icon
from app.single_instance import SingleInstance
from app.theme import build_stylesheet
from app.translate import shutdown_translation
from app.main_window import MainWindow
from app.controller import AppController
from app.widgets.splash import Splash
from app.widgets.common import install_press_feedback, install_focus_indicator


def main():
    app = QApplication(sys.argv)

    # 只允许一份：多开一份就是多背 Qt + 字体 + OCR 一整套（实测每份约 105MB）。
    # 第二份启动时把已经开着的那份叫到前台，然后立刻退出。
    lock = SingleInstance()
    if not lock.try_lock():
        return

    app.setApplicationName("快记")
    app.setWindowIcon(render_app_icon(256))
    app.setStyleSheet(build_stylesheet())
    if os.environ.get("KJ_NO_PRESS") != "1":
        install_press_feedback(app)
    if os.environ.get("KJ_NO_FOCUS") != "1":
        install_focus_indicator(app)

    db = Database()
    set_language(db.get_settings().get("ui_language", "简体中文"))
    screen = app.primaryScreen().availableGeometry()

    win = MainWindow(db)
    win.setWindowIcon(render_app_icon(256))
    controller = AppController(app, db, win)

    splash = Splash(screen, color=COLOR_PRIMARY)

    def show_main():
        # 同样用自绘时钟淡入：首次 show 期间 QPropertyAnimation 的首个 tick
        # 会被拖到 200ms 之后，淡入会跳帧。
        win.setWindowOpacity(0.0)
        win.show()
        win.raise_()
        clock = QElapsedTimer()
        beat = {"n": 0}

        def tick():
            if beat["n"] == 0:
                beat["n"] = 1
                win.setWindowOpacity(0.0)
                return
            if not clock.isValid():
                clock.start()
            k = min(1.0, clock.elapsed() / 280.0)
            win.setWindowOpacity(min(1.0, 1.0 - (1.0 - k) ** 2))
            if k >= 1.0:
                fade.stop()
                win.setWindowOpacity(1.0)

        fade = QTimer(win)
        fade.setInterval(16)
        fade.timeout.connect(tick)
        fade.start()
        tick()
        win._fade_anim = fade
        controller.on_main_shown()

    # 启动页铺满底色后再让主窗口淡入，避免白屏底下先闪一下窗口
    splash.covered.connect(show_main)

    def on_second_launch():
        """又双击了一次图标：把现有窗口叫到前台，别开第二份。"""
        if not win.isVisible():
            show_main()
            return
        win.showNormal()
        win.raise_()
        win.activateWindow()
        if controller.float.isVisible():
            controller.float.raise_()

    lock.activated.connect(on_second_launch)

    app.aboutToQuit.connect(controller.shutdown)
    app.aboutToQuit.connect(shutdown_translation)
    app.aboutToQuit.connect(lock.release)
    splash.start()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
