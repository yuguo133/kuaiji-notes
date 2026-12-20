# -*- coding: utf-8 -*-
"""记笔记小工具弹窗：Python 图表（matplotlib）/ Excel 表格（渲染成图片）。

两个弹窗都是「写/填 → 预览 → 插入到笔记」：
- ChartDialog：左边写 matplotlib 代码（带 8 个示例模板：折线、柱状、散点拟合、饼图、热力图、函数曲线、数学公式、空白），
  右边预览，Ctrl+Enter 运行；结果 PNG 由调用方存成笔记的原图。
- TableDialog：类 Excel 网格，可导入 .xlsx/.csv、从剪贴板粘贴 Excel 区域、增删行列，预览生成蓝白主题表格图。

渲染都在 toolbox 的子进程里跑，不卡界面；用户代码报错/死循环只会得到一段友好提示。
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QSize, QThread, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog,
    QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from .. import toolbox
from ..config import (
    COLOR_BG, COLOR_BORDER, COLOR_CARD, COLOR_DANGER, COLOR_HAIRLINE,
    COLOR_INPUT_BG, COLOR_MUTED, COLOR_PRIMARY, COLOR_PRIMARY_SOFT,
    COLOR_SURFACE, COLOR_TEXT, COLOR_TEXT_BODY, BTN_RADIUS, DIALOG_RADIUS,
    SHADOW_BLUR, SHADOW_OFFSET_X, SHADOW_OFFSET_Y, SHADOW_ALPHA,
    FONT_SMALL, FONT_TITLE, INPUT_RADIUS,
)
from ..i18n import tr
from ..toolbox import ToolError


# ============================================================ 共用

class _RunWorker(QThread):
    ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self):
        try:
            self.ok.emit(self._fn())
        except ToolError as e:
            self.failed.emit(str(e))
        except Exception as e:      # noqa: BLE001
            self.failed.emit(f"{type(e).__name__}: {e}")


def _brief_error(msg: str, max_lines: int = 3) -> str:
    lines = [ln.rstrip() for ln in (msg or "").strip().splitlines() if ln.strip()]
    if not lines:
        return "运行失败"
    if len(lines) > max_lines:
        lines = [lines[0]] + lines[-(max_lines - 1):]
    return "\n".join(lines)


def _card_layout(dialog: QDialog) -> QVBoxLayout:
    """无边框圆角卡片底板（和标签选择弹窗同一套风格）。"""
    outer = QVBoxLayout(dialog)
    outer.setContentsMargins(16, 16, 16, 16)
    card = QFrame()
    card.setObjectName("ToolCard")
    card.setStyleSheet(
        f"QFrame#ToolCard {{ background:{COLOR_BG}; border:1px solid {COLOR_BORDER};"
        f" border-radius:{DIALOG_RADIUS}px; }}")
    sh = QGraphicsDropShadowEffect(card)
    sh.setBlurRadius(SHADOW_BLUR)
    sh.setOffset(SHADOW_OFFSET_X, SHADOW_OFFSET_Y)
    sh.setColor(QColor(0, 0, 0, SHADOW_ALPHA))
    card.setGraphicsEffect(sh)
    outer.addWidget(card)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(20, 16, 20, 16)
    lay.setSpacing(9)
    return lay


def _title_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        f"color:{COLOR_TEXT}; font-size:{FONT_TITLE}px; font-weight:600;"
        "background:transparent; border:none;")
    return lbl


def _small_label(text: str, color: str = COLOR_MUTED) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        f"color:{color}; font-size:{FONT_SMALL}px; background:transparent; border:none;")
    return lbl


def _ghost_btn(text: str, min_h: int = 32) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("Ghost")
    b.setCursor(Qt.PointingHandCursor)
    b.setMinimumHeight(min_h)
    return b


def _fmt_size(png: bytes):
    """PNG 字节 → (宽, 高)；读不出返回 (0, 0)。"""
    img = QImage.fromData(png)
    if img.isNull():
        return 0, 0
    return img.width(), img.height()


# ============================================================ Python 图表

class ChartDialog(QDialog):
    """写 matplotlib 代码 → 运行预览 → 插入到笔记。"""

    def __init__(self, parent=None, initial_code: str | None = None,
                 initial_preview: str | None = None):
        super().__init__(parent)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setFixedSize(920, 620)
        self._png: bytes | None = None
        self._worker: _RunWorker | None = None
        self._loading = True
        self._build()
        if initial_code:
            self._editor.setPlainText(initial_code)
        else:
            self._loading = True
            self._combo.setCurrentIndex(1)
            self._editor.setPlainText(toolbox.template_code(toolbox.TEMPLATES[0][0]))
        if initial_preview:
            pm = QPixmap(initial_preview)
            if not pm.isNull():
                self._preview.setPixmap(pm.scaled(self._preview.size(), Qt.KeepAspectRatio,
                                                  Qt.SmoothTransformation))
                self._status.setText(tr("当前是笔记里已有的图；改完代码点「运行预览」刷新后再插入。",
                                        "This is the image already in the note; run again to refresh."))
        self._loading = False

    # ---------- 界面 ----------
    def _build(self):
        lay = _card_layout(self)

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(_title_label(tr("小工具 · Python 图表", "Tool · Python chart")))
        head.addStretch(1)
        head.addWidget(_small_label(tr("示例模板", "Template")))
        self._combo = QComboBox()
        self._combo.setFixedWidth(180)
        self._combo.addItem(tr("选择示例模板…", "Pick a template…"))
        for name, _code in toolbox.TEMPLATES:
            self._combo.addItem(name)
        self._combo.setToolTip(tr("选一个示例会替换左边的代码（可以再改）", "Replaces the code on the left"))
        self._combo.currentIndexChanged.connect(self._on_template)
        head.addWidget(self._combo)
        lay.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(4)
        left.addWidget(_small_label(tr("Python 代码（matplotlib）", "Python code (matplotlib)")))
        self._editor = QPlainTextEdit()
        self._editor.setPlaceholderText(tr("在这里写 matplotlib 绘图代码…", "Write matplotlib code here…"))
        self._editor.setLineWrapMode(QPlainTextEdit.NoWrap)
        f = QFont("Consolas", 11)
        self._editor.setFont(f)
        self._editor.setTabStopDistance(QFontMetricsF(f).horizontalAdvance(" ") * 4)
        self._editor.setStyleSheet(
            f"QPlainTextEdit {{ background:{COLOR_CARD}; border:1px solid {COLOR_BORDER};"
            f" border-radius:{INPUT_RADIUS}px; padding:10px; color:{COLOR_TEXT_BODY};"
            f" selection-background-color:{COLOR_PRIMARY_SOFT}; selection-color:{COLOR_TEXT}; }}"
            f"QPlainTextEdit:focus {{ border:1px solid {COLOR_PRIMARY}; }}")
        self._editor.textChanged.connect(self._on_code_changed)
        left.addWidget(self._editor, 1)
        left.addWidget(_small_label(
            tr("plt / np 已预置不用 import · 中文自动用微软雅黑 · 只导出最后一张图 · Ctrl+Enter 运行",
               "plt / np pre-imported · Chinese font ready · last figure is exported · Ctrl+Enter to run")))
        body.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(4)
        right.addWidget(_small_label(tr("预览", "Preview")))
        self._preview = QLabel(tr("点「运行预览」\n查看图表", "Click “Run preview”"))
        self._preview.setFixedSize(332, 352)
        self._preview.setAlignment(Qt.AlignCenter)
        self._preview.setWordWrap(True)
        self._preview.setStyleSheet(
            f"QLabel {{ background:#FFFFFF; border:1px solid {COLOR_HAIRLINE};"
            f" border-radius:{BTN_RADIUS}px; color:{COLOR_MUTED}; font-size:12px; }}")
        right.addWidget(self._preview)
        right.addWidget(_small_label(tr("白底 · 150 DPI · 存进笔记的原图位", "White bg · 150 DPI · saved as note image")))
        body.addLayout(right, 0)
        lay.addLayout(body, 1)

        self._status = _small_label("", COLOR_MUTED)
        self._status.setFixedHeight(38)
        self._status.setWordWrap(True)
        self._status.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._status.setText(tr("写几行代码，点「运行预览」看效果；满意就点「插入到笔记」。",
                                "Write code, run preview, then insert into the note."))
        lay.addWidget(self._status)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        btns.addStretch(1)
        cancel = _ghost_btn(tr("取消", "Cancel"), 38)
        cancel.clicked.connect(self.reject)
        self._run_btn = QPushButton(tr("运行预览", "Run preview"))
        self._run_btn.setObjectName("Soft")
        self._run_btn.setCursor(Qt.PointingHandCursor)
        self._run_btn.setMinimumHeight(38)
        self._run_btn.setMinimumWidth(104)
        self._run_btn.setToolTip("Ctrl+Enter")
        self._run_btn.clicked.connect(self._start_run)
        self._insert_btn = QPushButton(tr("插入到笔记", "Insert into note"))
        self._insert_btn.setCursor(Qt.PointingHandCursor)
        self._insert_btn.setMinimumHeight(38)
        self._insert_btn.setMinimumWidth(116)
        self._insert_btn.setEnabled(False)
        self._insert_btn.clicked.connect(self._on_insert)
        for b in (cancel, self._run_btn, self._insert_btn):
            btns.addWidget(b)
        lay.addLayout(btns)

        self._run_seq = QShortcut(QKeySequence("Ctrl+Return"), self)
        self._run_seq.activated.connect(self._start_run)

    # ---------- 状态 ----------
    def _set_status(self, text: str, tone: str = "muted"):
        color = {"muted": COLOR_MUTED, "ok": COLOR_PRIMARY, "danger": COLOR_DANGER}.get(tone, COLOR_MUTED)
        self._status.setStyleSheet(
            f"color:{color}; font-size:{FONT_SMALL}px; background:transparent; border:none;")
        self._status.setText(text)
        if tone != "danger":
            self._status.setToolTip("")

    def _show_error(self, msg: str):
        self._set_status("✗ " + _brief_error(msg), "danger")
        self._status.setToolTip(msg)

    def _clear_png_hint(self):
        self._png = None
        self._insert_btn.setEnabled(False)

    # ---------- 交互 ----------
    def _on_template(self, index: int):
        if self._loading or index <= 0:
            return
        name = self._combo.itemText(index)
        self._editor.setPlainText(toolbox.template_code(name))
        self._loading = True
        self._combo.setCurrentIndex(0)
        self._loading = False
        self._set_status(tr(f"已载入示例「{name}」，可以改数字/文字后再运行。",
                            f"Template “{name}” loaded — edit and run."))

    def _on_code_changed(self):
        if self._loading:
            return
        if self._png is not None:
            self._clear_png_hint()
            self._set_status(tr("代码改过了：点「运行预览」刷新后再插入。",
                                "Code changed — run preview again before inserting."))

    def _start_run(self):
        if self._worker is not None:
            return
        code = self._editor.toPlainText()
        if not code.strip():
            self._show_error("代码是空的，先写几行绘图代码。")
            return
        self._clear_png_hint()
        self._run_btn.setEnabled(False)
        self._run_btn.setText(tr("运行中…", "Running…"))
        self._set_status(tr("正在运行代码、生成图表…（首次运行要加载绘图库，稍等一两秒）",
                            "Running…"), "muted")
        worker = _RunWorker(lambda: toolbox.run_chart_code(code), self)
        self._worker = worker
        worker.ok.connect(self._on_run_ok)
        worker.failed.connect(self._on_run_fail)
        worker.finished.connect(self._on_worker_done)
        worker.start()

    def _on_run_ok(self, png: bytes):
        img = QImage.fromData(png)
        if img.isNull():
            self._show_error("生成了内容但读不出图片，换个写法再试一次。")
            return
        self._png = bytes(png)
        self._preview.setPixmap(QPixmap.fromImage(img).scaled(
            self._preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self._insert_btn.setEnabled(True)
        self._set_status(
            tr(f"✓ 已生成 {img.width()}×{img.height()} 的图片，满意就点「插入到笔记」。",
               f"✓ Generated {img.width()}×{img.height()} — ready to insert."), "ok")

    def _on_run_fail(self, msg: str):
        self._png = None
        self._show_error(msg)

    def _on_worker_done(self):
        w = self.sender()
        if w is not None:
            w.deleteLater()
        self._worker = None
        self._run_btn.setEnabled(True)
        self._run_btn.setText(tr("运行预览", "Run preview"))

    def _on_insert(self):
        if self._png is None:
            return
        self.accept()

    def reject(self):
        if self._worker is not None:      # 运行中不允许 Esc / 取消，避免线程被销毁
            return
        super().reject()

    # ---------- 给调用方 ----------
    def png_bytes(self) -> bytes | None:
        return self._png

    def code(self) -> str:
        return self._editor.toPlainText()


# ============================================================ Excel 表格

class TableDialog(QDialog):
    """类 Excel 网格 → 导入 / 粘贴 / 编辑 → 预览蓝白表格图 → 插入到笔记。"""

    def __init__(self, parent=None, initial: dict | None = None,
                 initial_preview: str | None = None):
        super().__init__(parent)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setFixedSize(920, 650)
        self._png: bytes | None = None
        self._worker: _RunWorker | None = None
        self._filling = False
        self._preview_payload: dict | None = None
        self._final_payload: dict | None = None
        self._build()
        initial = dict(initial or {})
        rows = initial.get("rows") or []
        if rows:
            self._filling = True
            self._caption.setText(str(initial.get("caption") or ""))
            self._has_header.setChecked(bool(initial.get("has_header", True)))
            self._fill_rows(rows)
            self._filling = False
        else:
            self._fill_rows([[""] * 4 for _ in range(5)])
        if initial_preview:
            pm = QPixmap(initial_preview)
            if not pm.isNull():
                self._preview.setPixmap(pm.scaled(self._preview.size(), Qt.KeepAspectRatio,
                                                  Qt.SmoothTransformation))
                self._status.setText(tr("当前是笔记里已有的表格图；改完点「生成预览」刷新后再插入。",
                                        "This is the image already in the note; preview again to refresh."))

    # ---------- 界面 ----------
    def _build(self):
        lay = _card_layout(self)

        head = QHBoxLayout()
        head.addWidget(_title_label(tr("小工具 · Excel 表格", "Tool · Excel table")))
        head.addStretch(1)
        head.addWidget(_small_label(tr("导入 .xlsx / .csv、粘贴 Excel 区域，或直接打字；预览后插入笔记",
                                       "Import .xlsx/.csv, paste from Excel, or type; preview then insert")))
        lay.addLayout(head)

        cap_row = QHBoxLayout()
        cap_row.setSpacing(8)
        cap_row.addWidget(_small_label(tr("标题", "Caption")))
        self._caption = QLineEdit()
        self._caption.setPlaceholderText(tr("表格标题（可选，会显示在图片顶部）", "Caption (optional)"))
        self._caption.setMinimumHeight(32)
        self._caption.textChanged.connect(self._on_option_changed)
        cap_row.addWidget(self._caption, 1)
        self._has_header = QCheckBox(tr("首行是表头", "First row is header"))
        self._has_header.setChecked(True)
        self._has_header.setCursor(Qt.PointingHandCursor)
        self._has_header.toggled.connect(self._on_option_changed)
        cap_row.addWidget(self._has_header)
        lay.addLayout(cap_row)

        tools = QHBoxLayout()
        tools.setSpacing(6)
        self._import_btn = _ghost_btn(tr("导入 Excel / CSV…", "Import Excel/CSV…"))
        self._import_btn.clicked.connect(self._import_file)
        self._paste_btn = _ghost_btn(tr("粘贴 Excel 内容", "Paste from Excel"))
        self._paste_btn.clicked.connect(self._paste_clipboard)
        tools.addWidget(self._import_btn)
        tools.addWidget(self._paste_btn)
        tools.addSpacing(10)
        for text, tip, fn in (
            (tr("＋ 行", "+ Row"), tr("在末尾加一行", "Add a row"), self._add_row),
            (tr("－ 行", "− Row"), tr("删掉选中的行（没选就删最后一行）", "Delete selected row"), self._del_row),
            (tr("＋ 列", "+ Col"), tr("在末尾加一列", "Add a column"), self._add_col),
            (tr("－ 列", "− Col"), tr("删掉选中的列（没选就删最后一列）", "Delete selected column"), self._del_col),
        ):
            b = _ghost_btn(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            tools.addWidget(b)
        tools.addStretch(1)
        lay.addLayout(tools)

        self._table = QTableWidget(5, 4)
        self._table.horizontalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(30)
        self._table.verticalHeader().setMinimumWidth(34)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self._table.setStyleSheet(
            f"QTableWidget {{ background:#FFFFFF; alternate-background-color:#F6F9FE;"
            f" border:1px solid {COLOR_BORDER}; border-radius:{INPUT_RADIUS}px;"
            f" gridline-color:{COLOR_HAIRLINE}; color:{COLOR_TEXT_BODY}; font-size:13px;"
            f" selection-background-color:{COLOR_PRIMARY_SOFT}; selection-color:{COLOR_TEXT}; }}"
            f"QTableWidget::item {{ padding: 2px 8px; }}"
            f"QHeaderView::section {{ background:{COLOR_SURFACE}; color:{COLOR_MUTED};"
            f" border:none; border-right:1px solid {COLOR_HAIRLINE};"
            f" border-bottom:1px solid {COLOR_HAIRLINE}; padding:3px 6px; font-size:11px; }}"
            f"QTableCornerButton::section {{ background:{COLOR_SURFACE}; border:none; }}")
        self._table.itemChanged.connect(self._on_item_changed)
        lay.addWidget(self._table, 1)

        self._preview = QLabel(tr("点「生成预览」看表格图片（蓝白主题、自动配中文字体）",
                                  "Click “Generate preview” to see the table image"))
        self._preview.setFixedHeight(132)
        self._preview.setAlignment(Qt.AlignCenter)
        self._preview.setWordWrap(True)
        self._preview.setStyleSheet(
            f"QLabel {{ background:#FFFFFF; border:1px solid {COLOR_HAIRLINE};"
            f" border-radius:{BTN_RADIUS}px; color:{COLOR_MUTED}; font-size:12px; }}")
        lay.addWidget(self._preview)

        self._status = _small_label("", COLOR_MUTED)
        self._status.setFixedHeight(18)
        self._status.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._status.setText(tr("支持 .xlsx / .xlsm / .csv / .tsv；最多 60 行 × 12 列。",
                                "Supports .xlsx/.xlsm/.csv/.tsv; up to 60 rows × 12 cols."))
        lay.addWidget(self._status)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        self._append = QCheckBox(tr("同时把表格文字追加到正文（方便搜索/复制）", "Also append table text to body"))
        self._append.setCursor(Qt.PointingHandCursor)
        btns.addWidget(self._append)
        btns.addStretch(1)
        cancel = _ghost_btn(tr("取消", "Cancel"), 38)
        cancel.clicked.connect(self.reject)
        self._run_btn = QPushButton(tr("生成预览", "Generate preview"))
        self._run_btn.setObjectName("Soft")
        self._run_btn.setCursor(Qt.PointingHandCursor)
        self._run_btn.setMinimumHeight(38)
        self._run_btn.setMinimumWidth(104)
        self._run_btn.clicked.connect(self._start_preview)
        self._insert_btn = QPushButton(tr("插入到笔记", "Insert into note"))
        self._insert_btn.setCursor(Qt.PointingHandCursor)
        self._insert_btn.setMinimumHeight(38)
        self._insert_btn.setMinimumWidth(116)
        self._insert_btn.setEnabled(False)
        self._insert_btn.clicked.connect(self._on_insert)
        for b in (cancel, self._run_btn, self._insert_btn):
            btns.addWidget(b)
        lay.addLayout(btns)

    # ---------- 状态 ----------
    def _set_status(self, text: str, tone: str = "muted"):
        color = {"muted": COLOR_MUTED, "ok": COLOR_PRIMARY, "danger": COLOR_DANGER}.get(tone, COLOR_MUTED)
        self._status.setStyleSheet(
            f"color:{color}; font-size:{FONT_SMALL}px; background:transparent; border:none;")
        self._status.setText(text)
        self._status.setToolTip(text if tone == "danger" else "")

    def _show_error(self, msg: str):
        self._set_status("✗ " + _brief_error(msg, 2), "danger")
        self._status.setToolTip(msg)

    def _invalidate_preview(self, hint: str | None = None):
        self._png = None
        self._preview_payload = None
        self._insert_btn.setEnabled(False)
        self._preview.setPixmap(QPixmap())
        self._preview.setText(tr("表格改过了，点「生成预览」刷新图片",
                                 "Table changed — preview again"))
        if hint:
            self._set_status(hint, "muted")

    # ---------- 表格数据 ----------
    def _fill_rows(self, rows: list[list[str]]):
        was = self._filling
        self._filling = True
        try:
            ncol = max(1, max((len(r) for r in rows), default=1))
            nrow = max(1, len(rows))
            self._table.clear()
            self._table.setRowCount(nrow)
            self._table.setColumnCount(ncol)
            for r in range(nrow):
                row = rows[r] if r < len(rows) else []
                for c in range(ncol):
                    txt = str(row[c]) if c < len(row) else ""
                    self._table.setItem(r, c, QTableWidgetItem(txt))
        finally:
            self._filling = was
        self._invalidate_preview(tr("表格已更新，点「生成预览」看效果。",
                                    "Table updated — generate preview."))

    def _collect_rows(self) -> list[list[str]]:
        rows: list[list[str]] = []
        for r in range(self._table.rowCount()):
            row = []
            for c in range(self._table.columnCount()):
                it = self._table.item(r, c)
                row.append(" ".join((it.text() if it else "").split()))
            rows.append(row)
        while rows and not any(rows[-1]):
            rows.pop()
        if not rows:
            return []
        ncol = max(len(r) for r in rows)
        rows = [r + [""] * (ncol - len(r)) for r in rows]
        keep = [j for j in range(ncol) if any(r[j] for r in rows)]
        return [[r[j] for j in keep] for r in rows]

    def _on_item_changed(self, _item):
        if self._filling:
            return
        if self._png is not None or self._preview_payload is not None:
            self._invalidate_preview(tr("表格改过了：点「生成预览」刷新后再插入。",
                                        "Table changed — preview again before inserting."))
        else:
            self._set_status(tr("内容改了，点「生成预览」看效果。", "Changed — generate preview."))

    def _on_option_changed(self, *_):
        if self._filling:
            return
        if self._png is not None or self._preview_payload is not None:
            self._invalidate_preview(tr("选项改过了：点「生成预览」刷新后再插入。",
                                        "Option changed — preview again before inserting."))

    # ---------- 导入 / 粘贴 / 增删 ----------
    def _import_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("导入表格", "Import table"), "",
            tr("表格文件 (*.xlsx *.xlsm *.csv *.tsv *.txt)",
               "Table files (*.xlsx *.xlsm *.csv *.tsv *.txt)"))
        if not path:
            return
        try:
            res = toolbox.read_table_file(path)
        except ToolError as e:
            QMessageBox.warning(self, tr("导入失败", "Import failed"), str(e))
            return
        rows = res["rows"]
        self._fill_rows(rows)
        ncol = max(len(r) for r in rows)
        extra = tr("（只取了前 60 行 × 12 列）", " (first 60 rows × 12 cols only)") if res.get("truncated") else ""
        self._set_status(tr(f"已导入 {len(rows)} 行 × {ncol} 列{extra}，点「生成预览」看效果。",
                            f"Imported {len(rows)} rows × {ncol} cols{extra}."), "ok")

    def _paste_clipboard(self):
        try:
            rows = toolbox.parse_clipboard_table(QApplication.clipboard().text())
        except ToolError as e:
            self._show_error(str(e))
            return
        self._fill_rows(rows)
        ncol = max(len(r) for r in rows)
        truncated = len(rows) >= toolbox.MAX_TABLE_ROWS or ncol >= toolbox.MAX_TABLE_COLS
        extra = tr("（只取了前 60 行 × 12 列）", " (first 60 rows × 12 cols only)") if truncated else ""
        self._set_status(tr(f"已粘贴 {len(rows)} 行 × {ncol} 列{extra}，点「生成预览」看效果。",
                            f"Pasted {len(rows)} rows × {ncol} cols{extra}."), "ok")

    def _append_row(self):
        r = self._table.rowCount()
        self._table.insertRow(r)
        for c in range(self._table.columnCount()):
            self._table.setItem(r, c, QTableWidgetItem(""))

    def _add_row(self):
        self._append_row()
        self._invalidate_preview(tr("已加一行，点「生成预览」看效果。", "Row added."))

    def _del_row(self):
        rows = sorted({i.row() for i in self._table.selectedIndexes()}, reverse=True)
        if not rows:
            rows = [self._table.rowCount() - 1]
        if self._table.rowCount() <= 1:
            self._set_status(tr("至少留一行。", "Keep at least one row."))
            return
        for r in rows:
            if self._table.rowCount() > 1 and r < self._table.rowCount():
                self._table.removeRow(r)
        self._invalidate_preview(tr("已删行，点「生成预览」看效果。", "Row removed."))

    def _add_col(self):
        c = self._table.columnCount()
        self._table.insertColumn(c)
        for r in range(self._table.rowCount()):
            self._table.setItem(r, c, QTableWidgetItem(""))
        self._invalidate_preview(tr("已加一列，点「生成预览」看效果。", "Column added."))

    def _del_col(self):
        cols = sorted({i.column() for i in self._table.selectedIndexes()}, reverse=True)
        if not cols:
            cols = [self._table.columnCount() - 1]
        if self._table.columnCount() <= 1:
            self._set_status(tr("至少留一列。", "Keep at least one column."))
            return
        for c in cols:
            if self._table.columnCount() > 1 and c < self._table.columnCount():
                self._table.removeColumn(c)
        self._invalidate_preview(tr("已删列，点「生成预览」看效果。", "Column removed."))

    # ---------- 预览 ----------
    def _start_preview(self):
        if self._worker is not None:
            return
        rows = self._collect_rows()
        if not rows:
            self._show_error("表格是空的：先填几格数据，或导入一个 Excel / CSV 文件。")
            return
        ncol = max(len(r) for r in rows)
        if len(rows) > toolbox.MAX_TABLE_ROWS:
            self._show_error(f"表格行数太多（{len(rows)} 行），一张图最多 60 行，先删掉多余的行使。")
            return
        if ncol > toolbox.MAX_TABLE_COLS:
            self._show_error(f"表格列数太多（{ncol} 列），一张图最多 12 列，先删掉多余的列。")
            return
        payload = {
            "kind": "table",
            "caption": self._caption.text().strip(),
            "has_header": bool(self._has_header.isChecked()),
            "rows": rows,
        }
        self._run_btn.setEnabled(False)
        self._run_btn.setText(tr("生成中…", "Rendering…"))
        self._set_status(tr("正在生成表格图片…", "Rendering…"), "muted")
        self._pending_payload = payload
        worker = _RunWorker(
            lambda: toolbox.render_table(rows, payload["has_header"], payload["caption"]), self)
        self._worker = worker
        worker.ok.connect(self._on_preview_ok)
        worker.failed.connect(self._on_preview_fail)
        worker.finished.connect(self._on_worker_done)
        worker.start()

    def _on_preview_ok(self, png: bytes):
        img = QImage.fromData(png)
        if img.isNull():
            self._show_error("生成了内容但读不出图片，换个表格再试一次。")
            return
        self._png = bytes(png)
        self._preview_payload = dict(getattr(self, "_pending_payload", {}) or {})
        self._preview.setPixmap(QPixmap.fromImage(img).scaled(
            QSize(max(1, self._preview.width() - 8), max(1, self._preview.height() - 8)),
            Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self._insert_btn.setEnabled(True)
        self._set_status(
            tr(f"✓ 已生成 {img.width()}×{img.height()} 的表格图片，满意就点「插入到笔记」。",
               f"✓ Generated {img.width()}×{img.height()} — ready to insert."), "ok")

    def _on_preview_fail(self, msg: str):
        self._png = None
        self._preview_payload = None
        self._show_error(msg)

    def _on_worker_done(self):
        w = self.sender()
        if w is not None:
            w.deleteLater()
        self._worker = None
        self._run_btn.setEnabled(True)
        self._run_btn.setText(tr("生成预览", "Generate preview"))

    def _on_insert(self):
        if self._png is None or self._preview_payload is None:
            return
        self._final_payload = dict(self._preview_payload)
        self.accept()

    def reject(self):
        if self._worker is not None:
            return
        super().reject()

    # ---------- 给调用方 ----------
    def png_bytes(self) -> bytes | None:
        return self._png

    def payload(self) -> dict:
        return dict(self._final_payload or {})

    def append_text(self) -> bool:
        return bool(self._append.isChecked())