"""设置页：界面/字号/字体/识字语言/原图/悬浮窗/全局快捷键。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QSpinBox, QPushButton,
    QFrame, QScrollArea, QCheckBox, QDialog,
)

from ..config import (
    COLOR_TEXT, COLOR_MUTED, COLOR_TEXT_BODY, COLOR_PRIMARY, COLOR_PRIMARY_SOFT,
    COLOR_BORDER, COLOR_HAIRLINE, COLOR_BG, SPACE_S, SPACE_M, PAGE_PAD, CARD_GAP,
    CARD_RADIUS, FONT_TITLE, FONT_BODY, FONT_SMALL, FONT_FAMILY_CN,
    BTN_RADIUS,
    FONT_EN_LABEL_LARGE,
)
from .. import theme_tokens
from .. import theme
from ..defaults import DEFAULT_SETTINGS
from ..i18n import tr, language
from ..widgets.common import ConfirmDialog, EnLabel, hairline
from ..widgets.action_hub import ActionHubDialog


def font_choices() -> list[tuple[str, str, str]]:
    """只列系统里真装了的字体。

    列一堆装不上的（苹方、思源）只会让人选完发现没变化——现在缺的直接不出现。
    """
    out: list[tuple[str, str, str]] = []

    def add(zh: str, en: str, name: str) -> None:
        if not name or name in {item[2] for item in out}:
            return
        if theme.pick_installed((name,)):
            out.append((zh, en, name))

    add(tr("系统黑体（推荐）", "System sans (recommended)"),
        "Sans", theme.resolve_font_family())
    add("微软雅黑", "Microsoft YaHei", "Microsoft YaHei")
    add("苹方", "PingFang SC", "PingFang SC")
    add("思源宋体", "Source Han Serif", "Noto Serif CJK SC")
    add("宋体", "SimSun", "SimSun")
    add("楷体", "KaiTi", "KaiTi")
    if not out:
        out.append((tr("系统黑体", "System sans"), "Sans", theme.resolve_font_family()))
    return out


def _section(title: str, en: str = "") -> QWidget:
    """分组标题：中文标题 + 宽字距英文小标签 + 一条拉到底的细线，当分区刻度用。"""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 12, 0, 0)
    h.setSpacing(8)
    l = QLabel(title)
    l.setStyleSheet(
        f"color:{COLOR_TEXT}; font-size:{FONT_TITLE}px; font-weight:700;"
        "background:transparent; border:none;")
    h.addWidget(l)
    if en:
        h.addWidget(EnLabel(en, FONT_EN_LABEL_LARGE))
    line = hairline()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background:{COLOR_HAIRLINE}; border:none;")
    h.addWidget(line, 1, Qt.AlignVCenter)
    return w


def _EN(text: str) -> str:
    """英文装饰标签只在中文界面出现，英文界面下中文标题本身已是英文，不再重复。"""
    return text if language() == "zh" else ""


def _row_label(text: str) -> QLabel:
    l = QLabel(text)
    l.setStyleSheet(
        f"color:{COLOR_TEXT_BODY}; font-size:{FONT_BODY}px; background:transparent; border:none;")
    return l


class SettingsPage(QWidget):
    settings_changed = Signal(dict)
    export_share_requested = Signal()
    import_share_requested = Signal()

    def __init__(self, settings: dict, parent=None):
        super().__init__(parent)
        self._s = dict(DEFAULT_SETTINGS)
        self._s.update(settings or {})
        self._capturing = False
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        scroll = QScrollArea(); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        c = QWidget(); v = QVBoxLayout(c)
        v.setContentsMargins(PAGE_PAD, PAGE_PAD, PAGE_PAD, PAGE_PAD)
        v.setSpacing(CARD_GAP)

        v.addWidget(_section(tr("外观", "Appearance"), _EN("APPEARANCE")))
        v.addWidget(self._row_theme())
        v.addWidget(self._row_ui_language())
        v.addWidget(self._row_font_size())
        v.addWidget(self._row_font())

        v.addWidget(_section(tr("识字", "Recognition"), _EN("RECOGNITION")))
        v.addWidget(self._row_language())

        v.addWidget(_section(tr("截图", "Capture"), _EN("CAPTURE")))
        v.addWidget(self._row_preview())

        v.addWidget(_section(tr("笔记库", "Library"), _EN("LIBRARY")))
        v.addWidget(self._row_thumb())

        v.addWidget(_section(tr("数据共享", "Sync"), _EN("SHARED NOTES")))
        v.addWidget(self._row_share())

        v.addWidget(_section(tr("悬浮窗", "Floating button"), _EN("FLOAT WIDGET")))
        v.addWidget(self._row_float_toggle())
        v.addWidget(self._row_float_size())
        v.addWidget(self._row_float_style())
        v.addWidget(self._row_float_opacity())

        v.addWidget(_section(tr("快捷键", "Shortcut"), _EN("SHORTCUT")))
        v.addWidget(self._row_hotkey())
        v.addWidget(self._row_hotkey_quick())
        v.addWidget(self._row_hotkey_clip())
        v.addWidget(self._row_hotkey_search())

        v.addStretch(1)
        scroll.setWidget(c)
        root.addWidget(scroll)

    # ---- 行构造 ----
    def _row(self, label: str, control: QWidget) -> QFrame:
        f = QFrame(); f.setObjectName("Card")
        f.setStyleSheet(
            f"QFrame#Card {{ background:{COLOR_BG}; border:1px solid {COLOR_HAIRLINE};"
            f" border-radius:{CARD_RADIUS}px; }}")
        h = QHBoxLayout(f); h.setContentsMargins(16, 8, 16, 8)
        h.addWidget(_row_label(label)); h.addStretch(1); h.addWidget(control)
        return f

    def _row_theme(self):
        """整体主题：蓝白 / 深色。

        颜色是导入期取好的常量（各页都 from ..config import COLOR_*），
        所以只落盘、提示重启，不做运行期换肤。
        """
        modes = ("light", "dark")
        cb = QComboBox()
        cb.setMinimumWidth(180); cb.setMinimumHeight(40)
        for m in modes:
            zh, en = theme_tokens.LABELS[m]
            cb.addItem(tr(zh, en), m)
        cur = theme_tokens.current()
        cb.setCurrentIndex(modes.index(cur) if cur in modes else 0)
        cb.currentIndexChanged.connect(
            lambda i: self._pick_theme(cb.itemData(i)))
        return self._row(tr("主题（重启生效）", "Theme (restart)"), cb)

    def _pick_theme(self, mode: str):
        theme_tokens.write_mode(mode)
        self._update("ui_theme", mode)

    def _row_ui_language(self):
        cb = QComboBox()
        cb.addItem(tr("简体中文", "Simplified Chinese"), "简体中文")
        cb.addItem(tr("English", "English"), "English")
        idx = 1 if self._s.get("ui_language") == "English" else 0
        cb.setCurrentIndex(idx)
        cb.currentIndexChanged.connect(
            lambda i: self._update("ui_language", cb.itemData(i)))
        return self._row(tr("界面语言", "Interface language"), cb)

    def _row_font_size(self):
        cb = QComboBox()
        for label in (tr("小", "Small"), tr("中", "Medium"), tr("大", "Large")):
            cb.addItem(label)
        idx = {"small": 0, "medium": 1, "large": 2}.get(self._s["font_size"], 1)
        cb.setCurrentIndex(idx)
        cb.currentIndexChanged.connect(lambda i: self._update("font_size", ["small", "medium", "large"][i]))
        return self._row(tr("字体大小", "Font size"), cb)

    def _row_font(self):
        choices = font_choices()
        cur = theme.normalize_font_family(self._s["font_family"])
        if cur not in [f for _, _, f in choices]:
            choices.append(("当前字体", "Current font", cur))
        cb = QComboBox()
        for zh, en, _ in choices:
            cb.addItem(tr(zh, en))
        idx = next((i for i, (_, _, f) in enumerate(choices)
                    if f == cur), 0)
        cb.setCurrentIndex(idx)
        cb.currentIndexChanged.connect(
            lambda i: self._update("font_family", choices[i][2]))
        return self._row(tr("字体", "Font"), cb)

    def _row_language(self):
        cb = QComboBox()
        for value, zh, en in (("中英混合", "中英混合", "Chinese + English"),
                              ("仅中文", "仅中文", "Chinese only"),
                              ("仅英文", "仅英文", "English only")):
            cb.addItem(tr(zh, en), value)
        idx = next((i for i in range(cb.count())
                    if cb.itemData(i) == self._s.get("language")), 0)
        cb.setCurrentIndex(idx)
        cb.currentIndexChanged.connect(
            lambda i: self._update("language", cb.itemData(i)))
        return self._row(tr("识别语言", "OCR language"), cb)

    def _row_thumb(self):
        chk = QCheckBox(tr("列表默认显示原图缩略图", "Show image thumbnails in list"))
        chk.setChecked(self._s["show_thumbnails"])
        chk.toggled.connect(lambda v: self._update("show_thumbnails", v))
        return self._row(tr("原图显示", "Images"), chk)

    def _row_share(self):
        """双端笔记共享：顶层只留一个「共享与迁移…」入口，点进去再选导出 / 导入。"""
        btn = QPushButton(tr("共享与迁移…", "Share & migrate…"))
        btn.setObjectName("Ghost")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(40)
        btn.setToolTip(tr("点进去选择：导出全部笔记（.kuaiji）或导入对方笔记",
                          "Choose: export all notes (.kuaiji) or import notes from the other device"))
        btn.clicked.connect(self._open_share_dialog)
        self._share_btn = btn
        wrap = QHBoxLayout(); wrap.setSpacing(8)
        wrap.addWidget(btn)
        host = QWidget(); host.setLayout(wrap)
        return self._row(tr("双端笔记共享（.kuaiji）", "Shared notes (.kuaiji)"), host)

    def _open_share_dialog(self):
        dlg = ActionHubDialog(
            tr("共享与迁移", "Share & migrate"),
            tr("双端笔记共享（.kuaiji）：笔记 + 原图 + 闪卡；草稿 / 工坊 / 设置不进包。",
               "Desktop ↔ phone bundle (.kuaiji): notes, images and flashcards."),
            parent=self.window(),
        )
        dlg.add_section(tr("生成与发送", "Export & send"), [
            {"key": "export", "title": tr("导出全部笔记", "Export all notes"), "badge": tr("导出", "Export"),
             "subtitle": tr("生成 .kuaiji 共享包，下一步选择保存位置，再发给手机或另一端",
                            "Create a .kuaiji bundle, then choose where to save it")},
        ])
        dlg.add_section(tr("接收与合并", "Receive & merge"), [
            {"key": "import", "title": tr("导入对方笔记", "Import notes"), "badge": tr("导入", "Import"),
             "subtitle": tr("选择另一端导出的 .kuaiji 包按同步 ID 合并：两边改过的取较新版本，不删本地已有笔记",
                            "Pick a .kuaiji file and merge by sync ID; newer versions win, local notes stay")},
        ])
        dlg.finalize(footer_hint=tr("重复导入不会变两份；旧版本会被跳过，不会覆盖本地更新的内容。",
                                    "Repeat imports are deduplicated; newer local edits are kept."))
        if dlg.exec() != QDialog.Accepted:
            return
        if dlg.picked == "export":
            self.export_share_requested.emit()
        elif dlg.picked == "import":
            self.import_share_requested.emit()

    def _row_preview(self):
        chk = QCheckBox(tr("开启后先显示预览卡", "Show a preview card first"))
        chk.setChecked(self._s.get("preview_before_save", False))
        chk.toggled.connect(lambda v: self._update("preview_before_save", v))
        return self._row(tr("存入前预览", "Preview before saving"), chk)

    def _row_float_toggle(self):
        chk = QCheckBox(tr("启用悬浮窗", "Enable floating button"))
        chk.setChecked(self._s["float_enabled"])
        chk.toggled.connect(lambda v: self._update("float_enabled", v))
        return self._row(tr("悬浮窗", "Floating button"), chk)

    def _row_float_size(self):
        sp = QSpinBox(); sp.setRange(32, 96); sp.setSingleStep(2)
        sp.setMinimumWidth(146); sp.setMinimumHeight(40)
        sp.setValue(self._s["float_size"]); sp.setSuffix(" px")
        sp.valueChanged.connect(lambda v: self._update("float_size", v))
        return self._row(tr("大小", "Size"), sp)

    def _row_float_style(self):
        """球体配色：渐变蓝 / 墨黑 / 跟随主题。"""
        cb = QComboBox()
        cb.setMinimumWidth(180); cb.setMinimumHeight(40)
        for label, en, val in (("渐变蓝", "Gradient blue", "gradient"),
                               ("墨黑", "Ink black", "ink"),
                               ("跟随主题", "Follow theme", "auto")):
            cb.addItem(tr(label, en), val)
        idx = cb.findData(self._s.get("float_style", "gradient"))
        cb.setCurrentIndex(max(0, idx))
        cb.currentIndexChanged.connect(
            lambda i: self._update("float_style", cb.itemData(i)))
        return self._row(tr("球体", "Ball"), cb)

    def _row_float_opacity(self):
        sp = QSpinBox(); sp.setRange(30, 100); sp.setSingleStep(5)
        sp.setMinimumWidth(120); sp.setMinimumHeight(40)
        sp.setValue(int(self._s["float_opacity"] * 100)); sp.setSuffix(" %")
        sp.valueChanged.connect(lambda v: self._update("float_opacity", v / 100))
        return self._row(tr("透明度", "Opacity"), sp)

    def _row_hotkey(self):
        return self._hotkey_row(tr("截图", "Capture"), "hotkey", "hotkey_enabled")

    def _row_hotkey_quick(self):
        return self._hotkey_row(tr("随手写", "Quick note"), "hotkey_quick",
                                "hotkey_quick_enabled")

    def _row_hotkey_clip(self):
        return self._hotkey_row(tr("剪贴板存一条", "Save clipboard"), "hotkey_clip",
                                "hotkey_clip_enabled")

    def _row_hotkey_search(self):
        return self._hotkey_row(tr("搜索", "Search"), "hotkey_search",
                                "hotkey_search_enabled")

    def _hotkey_row(self, label: str, key: str, enabled_key: str):
        """一行 = 一个入口：勾上就常驻，右边按钮点一下开始录新组合键。"""
        wrap = QHBoxLayout(); wrap.setSpacing(8)
        chk = QCheckBox(tr("启用", "Enable"))
        chk.setChecked(bool(self._s.get(enabled_key, True)))
        chk.toggled.connect(lambda v: self._update(enabled_key, v))
        btn = QPushButton(self._s.get(key, ""))
        btn.setObjectName("Ghost"); btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumWidth(150)
        btn.setMinimumHeight(40)
        btn.clicked.connect(lambda: self._start_capture(key, btn))
        wrap.addWidget(chk); wrap.addWidget(btn)
        host = QWidget(); host.setLayout(wrap)
        return self._row(label, host)

    # ---- 更新 ----
    def _update(self, key, value):
        self._s[key] = value
        self.settings_changed.emit(dict(self._s))

    # ---- 快捷键捕获 ----
    def _start_capture(self, key: str, btn: QPushButton):
        self._cap = (key, btn, self._s.get(key, ""))
        self._capturing = True
        btn.setText(tr("按下组合键…（Esc 取消）", "Press keys… (Esc to cancel)"))
        btn.setFocus()
        self.grabKeyboard()

    def keyPressEvent(self, e):
        if self._capturing:
            key = e.key()
            if key == Qt.Key_Escape:
                self._end_capture(cancel=True)
                return
            mods = e.modifiers()
            if mods & (Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier | Qt.MetaModifier):
                combo = int(mods.value) | int(key)
                seq = QKeySequence(combo).toString(QKeySequence.NativeText)
                if seq and key not in (Qt.Key_Control, Qt.Key_Alt, Qt.Key_Shift, Qt.Key_Meta):
                    name, btn, _old = self._cap
                    self._s[name] = seq
                    btn.setText(seq)
                    self.settings_changed.emit(dict(self._s))
                    self._end_capture()
                    return
        super().keyPressEvent(e)

    def _end_capture(self, cancel=False):
        self._capturing = False
        self.releaseKeyboard()
        cap = getattr(self, "_cap", None)
        if cancel and cap:
            name, btn, old = cap
            btn.setText(old)
        self._cap = None

    def current(self) -> dict:
        return dict(self._s)
