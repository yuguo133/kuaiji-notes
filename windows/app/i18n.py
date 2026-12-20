"""极简 UI 国际化：tr("中文", "English")，切换语言后重建界面生效。

除了自绘界面文案，这里也负责装载 Qt 自带的 qtbase 中文翻译：右键菜单
（撤销 / 重做 / 剪切 / 复制 / 粘贴 / 删除 / 全选）、标准按钮和文件对话框
都走 Qt 内置文案，不装翻译就会在中文界面里冒出英文。
"""
from __future__ import annotations

_lang = "zh"


def _sync_qt_translator():
    """按当前界面语言装载 / 卸载 Qt 内置中文翻译（Qt 6 自带 qm 文件）。"""
    try:
        from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator
    except Exception:
        return
    app = QCoreApplication.instance()
    if app is None:
        return

    old = getattr(app, "_kj_qt_translator", None)
    if old is not None:
        try:
            app.removeTranslator(old)
        except Exception:
            pass
        try:
            old.deleteLater()
        except Exception:
            pass
        app._kj_qt_translator = None

    if _lang != "zh":
        return

    path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    translator = QTranslator(app)
    loaded = False
    try:
        loaded = translator.load(QLocale("zh_CN"), "qtbase", "_", path)
    except Exception:
        loaded = False
    if not loaded:
        try:
            loaded = translator.load("qtbase_zh_CN", path)
        except Exception:
            loaded = False
    if loaded:
        app.installTranslator(translator)
        app._kj_qt_translator = translator


def set_language(display: str):
    """display: 简体中文 / English。"""
    global _lang
    _lang = "en" if str(display).strip().lower().startswith("english") else "zh"
    _sync_qt_translator()


def language() -> str:
    return _lang


def tr(zh: str, en: str) -> str:
    return zh if _lang == "zh" else en


def tf(zh: str, en: str, **kwargs) -> str:
    """带格式化的翻译，例如 tf("已选 {n} 条", "{n} selected", n=2)。"""
    return tr(zh, en).format(**kwargs)
