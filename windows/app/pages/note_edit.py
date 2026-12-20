"""记笔记层 · 编辑页：标题 + 正文，附图/标签/撤回，自动存草稿。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QTimer, QThread
from PySide6.QtGui import (
    QImage, QColor, QBrush, QTextCharFormat, QTextCursor, QTextFormat,
)
from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QTextEdit, QPushButton,
    QLabel, QFileDialog, QMessageBox,
)

from ..config import (
    COLOR_MUTED, COLOR_TEXT_BODY, COLOR_BORDER, COLOR_PRIMARY, FONT_SMALL,
    SPACE_M, SPACE_S, PAGE_PAD, BTN_RADIUS,
)
from ..db import count_words
from ..i18n import tr
from .. import icons, toolbox
from ..storage import ImageStore
from ..toolbox import rows_to_tsv
from ..widgets.common import IconButton, apply_line_height
from ..widgets.thumb import RoundedImage
from ..widgets.tag_picker import TagPickerDialog
from ..widgets.toast import Toast
from ..widgets.tool_dialogs import ChartDialog, TableDialog
from ..widgets.action_hub import ActionHubDialog
from ..widgets.rich_style_dialogs import ColorChoiceDialog, FontStyleDialog
from .. import rich_text


# 识别线程不挂在页面上：页面切走/销毁时线程仍在跑，挂父对象会被连带析构而崩。
_RUNNING_OCR: set = set()


class _ImageOcrWorker(QThread):
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self._path = path

    def run(self):
        from .. import ocr          # 懒导入：平时不背 numpy / onnxruntime
        try:
            image = QImage(self._path)
            if image.isNull():
                self.failed.emit(tr("这张图打不开", "Cannot open this image"))
                return
            self.done.emit(ocr.recognize_layout(image))
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class NoteEditPage(QWidget):
    autosave = Signal(dict)
    commit = Signal(dict)

    def __init__(self, db, draft: dict | None = None, parent=None):
        super().__init__(parent)
        self._db = db
        self._draft = dict(draft) if draft else {}
        self._draft_id = self._draft.get("id")
        self._tags: list[str] = list(self._draft.get("tags", []))
        self._image_path = self._draft.get("image_path")
        self._meta = dict(self._draft.get("meta") or {})
        self._tool = dict(self._meta.get("tool") or {}) or None
        self._rich_used = bool(self._meta.get("rich_html"))
        self._committed = False
        self._loading = True
        self._ocr_worker = None
        self._ocr_busy = False
        self._build()
        self._load()
        self._loading = False

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(600)
        self._timer.timeout.connect(self._emit_autosave)

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(PAGE_PAD, PAGE_PAD, PAGE_PAD, PAGE_PAD)
        root.setSpacing(SPACE_M)

        top = QHBoxLayout()
        self._tag_line = QLabel("")
        self._tag_line.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        top.addWidget(self._tag_line, 1)
        save = QPushButton(tr("保存", "Save"))
        save.setCursor(Qt.PointingHandCursor)
        save.setMinimumWidth(84)
        save.setMinimumHeight(40)
        save.clicked.connect(self._on_commit)
        top.addWidget(save)
        root.addLayout(top)

        self._title = QLineEdit()
        self._title.setObjectName("TitleInput")
        self._title.setPlaceholderText(tr("标题（可不填）", "Title (optional)"))
        root.addWidget(self._title)

        sep = QWidget()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background:{COLOR_BORDER};")
        root.addWidget(sep)

        self._body = QTextEdit()
        self._body.setObjectName("BodyEdit")
        self._body.setPlaceholderText(tr("记下点什么……", "Write something…"))
        root.addWidget(self._body, 1)

        bar = QHBoxLayout()
        bar.setSpacing(SPACE_S)
        self._img_btn = IconButton(icons.IMAGE, 20, COLOR_TEXT_BODY)
        self._tag_btn = IconButton(icons.TAG, 20, COLOR_TEXT_BODY)
        undo_btn = IconButton(icons.UNDO, 20, COLOR_TEXT_BODY)
        for b in (self._img_btn, self._tag_btn, undo_btn):
            b.setFixedSize(40, 40)
        self._img_btn.setToolTip(tr("添加原图", "Add image"))
        self._tag_btn.setToolTip(tr("选择标签", "Choose tags"))
        undo_btn.setToolTip(tr("撤回", "Undo"))
        self._img_btn.clicked.connect(self._attach_image)
        self._tag_btn.clicked.connect(self._pick_tags)
        undo_btn.clicked.connect(self._body.undo)
        bar.addWidget(self._img_btn)
        bar.addWidget(self._tag_btn)
        bar.addWidget(undo_btn)

        self._thumb = RoundedImage(None, radius=BTN_RADIUS, fixed=40)
        self._thumb.hide()
        bar.addWidget(self._thumb)

        # 识别按钮 / 编辑当前工具按钮保留为状态代理（隐藏），统一收进底栏「小工具」二级弹窗。
        self._ocr_btn = QPushButton(tr("识别图中文字", "Extract text"), self)
        self._ocr_btn.setObjectName("Ghost")
        self._ocr_btn.setCursor(Qt.PointingHandCursor)
        self._ocr_btn.setFixedHeight(32)
        self._ocr_btn.setToolTip(
            tr("把这张图里的文字识别出来，追加到正文末尾",
               "Read the text in this image into the note"))
        self._ocr_btn.clicked.connect(lambda: self._recognize_image())
        self._ocr_btn.hide()

        # 小工具：Python 图表 / Excel 表格 / 数学公式（+ 图片识字 / 编辑当前工具）
        self._tools_btn = QPushButton(tr("小工具 ▾", "Tools ▾"))
        self._tools_btn.setObjectName("Ghost")
        self._tools_btn.setCursor(Qt.PointingHandCursor)
        self._tools_btn.setFixedHeight(34)
        self._tools_btn.setToolTip(
            tr("打开工具二级面板：画重点、彩色笔、字号字体加粗、Python 图表、Excel 表格、数学公式、识别文字等",
               "Open the tools hub: highlight, text colours, font styles, charts, tables, formulas, OCR"))
        self._tools_btn.clicked.connect(self._open_tools_dialog)
        bar.addWidget(self._tools_btn)

        self._tool_edit_btn = QPushButton("", self)
        self._tool_edit_btn.setObjectName("Ghost")
        self._tool_edit_btn.setCursor(Qt.PointingHandCursor)
        self._tool_edit_btn.setFixedHeight(32)
        self._tool_edit_btn.clicked.connect(self._edit_tool)
        self._tool_edit_btn.hide()

        bar.addStretch(1)
        self._count = QLabel(f"0 {tr('字', 'chars')}")
        self._count.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        bar.addWidget(self._count)
        root.addLayout(bar)

        self._title.textChanged.connect(self._on_changed)
        self._body.textChanged.connect(self._on_changed)

    def _load(self):
        self._title.setText(self._draft.get("title", ""))
        self._rich_used = rich_text.load_body(
            self._body, self._draft.get("body", ""), self._meta)
        apply_line_height(self._body)
        self._sync_tags()
        self._sync_image()
        self._update_count()

    # ---------- 状态 ----------
    def set_draft_id(self, draft_id: int):
        self._draft_id = draft_id

    def draft_id(self):
        return self._draft_id

    def mark_committed(self):
        self._committed = True
        if self._timer.isActive():
            self._timer.stop()

    def unmark_committed(self):
        self._committed = False

    def set_image_path(self, path: str | None):
        self._image_path = path
        self._sync_image()

    def _sync_image(self):
        if self._image_path:
            self._thumb.set_image(self._image_path)
            self._thumb.show()
        else:
            self._thumb.hide()
        # 图表 / 表格 / 公式图是算出来的，不参与识字；普通图片才启用「识别图中文字」
        self._ocr_btn.setEnabled(bool(self._image_path) and not self._ocr_busy and not self._tool)
        self._ocr_btn.hide()
        self._sync_tool_btn()

    def _sync_tool_btn(self):
        kind = (self._tool or {}).get("kind")
        if not kind:
            self._tool_edit_btn.hide()
            return
        label = {"table": tr("编辑表格", "Edit table"),
                 "formula": tr("编辑公式", "Edit formula")}.get(
                     kind, tr("编辑图表代码", "Edit chart code"))
        self._tool_edit_btn.setText(label)
        self._tool_edit_btn.setToolTip(
            tr("重新打开小工具改代码 / 改表格 / 改公式，再生成一张图替换当前图",
               "Reopen the tool, edit and regenerate the image"))
        self._tool_edit_btn.hide()

    def _open_tools_dialog(self):
        """底栏「小工具」→ 二级面板：数据图表 / 数学公式 / 图片与识别。"""
        dlg = ActionHubDialog(
            tr("小工具", "Tools"),
            tr("先选工具，再进入编辑或生成；文字标注需先在正文里选中文字。",
               "Pick a tool first; select text in the note before using markup tools."),
            parent=self.window(),
        )
        cur = self._body.textCursor()
        has_sel = cur.hasSelection()
        n_sel = len(cur.selectedText().replace("\u2029", "\n")) if has_sel else 0
        need_sel = tr("先在正文里选中文字，再打开小工具就能用",
                      "Select some text in the note first, then open Tools")
        style_opts = [
            {"key": "highlight", "title": tr("画重点（荧光笔）", "Highlight"), "badge": tr("高亮", "Highlight"),
             "enabled": has_sel,
             "subtitle": (tr(f"给选中的 {n_sel} 个字铺荧光底色（黄 / 绿 / 粉 / 蓝 / 紫 / 橙），可一键去掉高亮",
                             f"Add a highlighter background to the {n_sel} selected chars")
                          if has_sel else need_sel)},
            {"key": "text_color", "title": tr("彩色笔（文字颜色）", "Text pen colour"),
             "badge": tr("彩色", "Colour"), "enabled": has_sel,
             "subtitle": (tr(f"把选中的 {n_sel} 个字换成红 / 蓝 / 绿 / 紫 / 橙 / 黑色，像换不同颜色的笔",
                             f"Change the {n_sel} selected chars to a pen colour")
                          if has_sel else need_sel)},
            {"key": "font_style", "title": tr("文字样式（字号 / 加粗 / 字体）", "Text style"),
             "badge": tr("排版", "Type"), "enabled": has_sel,
             "subtitle": (tr(f"调整选中 {n_sel} 个字的字体、字号、加粗、斜体、下划线、删除线，或清除所选格式",
                             f"Change font, size, bold, italic, underline, strike for the {n_sel} selected chars")
                          if has_sel else need_sel)},
        ]
        dlg.add_section(tr("文字标注与排版", "Text markup & typography"), style_opts)
        dlg.add_section(tr("数据与图表", "Data & charts"), [
            {"key": "chart", "title": tr("Python 图表（matplotlib）", "Python chart (matplotlib)"),
             "badge": tr("图表", "Chart"),
             "subtitle": tr("用 Python 画折线 / 柱状 / 散点等图；自带可改代码和实时预览",
                            "Draw charts with Python code, editable with live preview")},
            {"key": "table", "title": tr("Excel 表格", "Excel table"), "badge": tr("表格", "Table"),
             "subtitle": tr("粘贴或导入单元格数据，自动生成蓝白表格图（可同时把数据带进正文）",
                            "Paste / import cells and render a clean table image")},
        ])
        dlg.add_section(tr("数学公式", "Math formula"), [
            {"key": "formula", "title": tr("数学公式（LaTeX / mathtext）", "Math formula (LaTeX / mathtext)"),
             "badge": tr("公式", "Formula"),
             "subtitle": tr("写 LaTeX 公式，生成高清公式图存进原图位",
                            "Render a LaTeX formula into the note image")},
        ])
        img_opts = []
        if self._image_path and self._tool and self._tool.get("kind"):
            img_opts.append({
                "key": "edit_tool", "title": self._tool_edit_btn.text() or tr("编辑当前工具图", "Edit current tool"),
                "badge": tr("当前原图", "Current image"),
                "subtitle": tr("重新打开小工具改代码 / 表格 / 公式，再生成一张新图替换当前原图",
                               "Reopen the tool, edit and replace the current image"),
            })
        if self._image_path and not self._tool:
            img_opts.append({
                "key": "ocr",
                "title": tr("识别中…", "Reading…") if self._ocr_busy else tr("识别图中文字", "Extract text"),
                "badge": "OCR",
                "enabled": not self._ocr_busy,
                "subtitle": tr("不用手打：识别原图里的文字，追加到正文末尾（正文为空时直接填入）",
                               "Recognize text in the image and append it to the note body"),
            })
        if img_opts:
            dlg.add_section(tr("图片与识别", "Image & recognition"), img_opts)
        dlg.finalize(footer_hint=tr(
            "文字标注需先在正文选中文字；图片识字只在普通原图上可用；图表 / 表格 / 公式图可用「编辑当前工具」。",
            "Select text first for markup; OCR works on ordinary images; generated tool images can be reopened to edit."))
        if dlg.exec() != QDialog.Accepted or not dlg.picked:
            return
        kind = dlg.picked
        if kind == "highlight":
            self._open_text_tool("highlight")
        elif kind == "text_color":
            self._open_text_tool("color")
        elif kind == "font_style":
            self._open_text_tool("font")
        elif kind == "chart":
            self._open_chart_dialog()
        elif kind == "table":
            self._open_table_dialog()
        elif kind == "formula":
            self._open_formula_dialog()
        elif kind == "ocr":
            self._recognize_image()
        elif kind == "edit_tool":
            self._edit_tool()

    # ---------- 文字标注 / 彩色笔 / 文字样式 ----------
    def _selected_text_range(self):
        cursor = self._body.textCursor()
        if not cursor.hasSelection():
            return None
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        return (start, end) if end > start else None

    def _open_text_tool(self, kind: str):
        rng = self._selected_text_range()
        if not rng:
            Toast.show_message(
                self.window(),
                tr("先在正文里选中要处理的文字，再点小工具",
                   "Select some text in the note first, then open Tools"))
            return
        start, end = rng
        plain = self._body.toPlainText()
        end = min(end, len(plain))
        if end <= start:
            return
        selected_text = plain[start:end]
        if kind in ("highlight", "color"):
            dlg = ColorChoiceDialog(kind, selected_text, parent=self.window())
            if dlg.exec() != QDialog.Accepted:
                return
            prop = (QTextFormat.BackgroundBrush if kind == "highlight"
                    else QTextFormat.ForegroundBrush)
            if dlg.removed or not dlg.chosen:
                # mergeCharFormat 只会叠加「已设置」的属性，clearProperty 叠不掉旧底色 / 旧字色；
                # 去掉时逐个字符取出原格式、删掉这一个属性再写回，其他样式不受影响。
                self._transform_char_formats(
                    start, end, lambda cf, p=prop: cf.clearProperty(p))
                return
            fmt = QTextCharFormat()
            if kind == "highlight":
                fmt.setBackground(QBrush(QColor(dlg.chosen)))
            else:
                fmt.setForeground(QBrush(QColor(dlg.chosen)))
            self._apply_char_format(start, end, fmt)
            return

        # 文字样式：字体 / 字号 / 加粗 / 斜体 / 下划线 / 删除线
        cursor = QTextCursor(self._body.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        cf = cursor.charFormat()
        # 注意：本机 PySide6 在 FontFamilies 未设置时调 fontFamily() 会崩，必须用 fontFamilies()
        fams = cf.fontFamilies() or []
        current = {
            "family": str(fams[0]) if fams else "",
            "point_size": cf.fontPointSize() if cf.hasProperty(QTextFormat.FontPointSize) else 0.0,
            "bold": cf.fontWeight() >= 600,
            "italic": bool(cf.fontItalic()),
            "underline": bool(cf.fontUnderline()),
            "strike": bool(cf.fontStrikeOut()),
        }
        dlg = FontStyleDialog(selected_text, current, parent=self.window())
        if dlg.exec() != QDialog.Accepted:
            return
        if dlg.clear_requested:
            self._clear_char_format(start, end)
            return
        st = dlg.style_payload()
        self._apply_font_style(start, end, st)

    def _apply_font_style(self, start: int, end: int, st: dict):
        fam = (st.get("family") or "").strip()
        size = float(st.get("point_size") or 0)

        def mut(cf: QTextCharFormat):
            if fam:
                cf.setFontFamily(fam)
            else:
                for prop_name in ("FontFamilies", "FontFamily"):
                    if hasattr(QTextFormat, prop_name):
                        cf.clearProperty(getattr(QTextFormat, prop_name))
            if size > 0:
                cf.setFontPointSize(size)
            else:
                cf.clearProperty(QTextFormat.FontPointSize)
            cf.setFontWeight(700 if st.get("bold") else 400)
            cf.setFontItalic(bool(st.get("italic")))
            cf.setFontUnderline(bool(st.get("underline")))
            cf.setFontStrikeOut(bool(st.get("strike")))

        self._transform_char_formats(start, end, mut)

    def _clamp_range(self, start: int, end: int):
        doc = self._body.document()
        limit = max(0, doc.characterCount() - 1)
        start = max(0, min(int(start), limit))
        end = max(start, min(int(end), limit))
        return start, end

    def _finish_rich_edit(self, start: int, end: int, cursor: QTextCursor | None = None):
        doc = self._body.document()
        if cursor is None:
            cursor = QTextCursor(doc)
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.KeepAnchor)
        self._rich_used = True
        self._body.setTextCursor(cursor)
        self._body.setFocus()
        self._on_changed()
        self._schedule_save()

    def _transform_char_formats(self, start: int, end: int, mutator):
        """逐个字符改格式（保留其他属性）；用于去高亮 / 还原默认颜色 / 字体字号回到默认。"""
        start, end = self._clamp_range(start, end)
        if end <= start:
            return
        doc = self._body.document()
        work = QTextCursor(doc)
        work.beginEditBlock()
        for pos in range(start, end):
            work.setPosition(pos)
            work.setPosition(pos + 1, QTextCursor.KeepAnchor)
            cf = QTextCharFormat(work.charFormat())
            mutator(cf)
            work.setCharFormat(cf)
        work.endEditBlock()
        self._finish_rich_edit(start, end)

    def _apply_char_format(self, start: int, end: int, fmt: QTextCharFormat,
                           replace: bool = False):
        start, end = self._clamp_range(start, end)
        if end <= start:
            return
        doc = self._body.document()
        cursor = QTextCursor(doc)
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        if replace:
            cursor.setCharFormat(fmt)
        else:
            cursor.mergeCharFormat(fmt)
        self._finish_rich_edit(start, end, cursor)

    def _clear_char_format(self, start: int, end: int):
        self._apply_char_format(start, end, QTextCharFormat(), replace=True)
        if start <= 0 and end >= len(self._body.toPlainText()):
            self._rich_used = False

    def _sync_tags(self):
        self._tag_line.setText(
            tr("标签：", "Tags: ") + " ".join(self._tags) if self._tags else "")

    def _update_count(self):
        self._count.setText(f"{count_words(self._body.toPlainText())} {tr('字', 'chars')}")

    def _on_changed(self):
        self._update_count()
        if self._loading or self._committed:
            return
        self._timer.start()

    # ---------- 附图 / 标签 ----------
    def _attach_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("选择图片", "Choose image"), "",
            tr("图片 (*.png *.jpg *.jpeg *.bmp *.webp)",
               "Images (*.png *.jpg *.jpeg *.bmp *.webp)"))
        if path:
            self._tool = None          # 换成普通图片：之前的小工具来源就不再对应了
            self.set_image_path(path)
            self._schedule_save()
            if not self._body.toPlainText().strip():
                self._recognize_image(auto=True)

    # ---------- 小工具：Python 图表 / Excel 表格 / 数学公式 ----------
    def _open_chart_dialog(self, initial_code: str | None = None):
        dlg = ChartDialog(self.window(), initial_code=initial_code,
                          initial_preview=self._image_path if self._tool else None)
        if dlg.exec() != QDialog.Accepted:
            return
        png, code = dlg.png_bytes(), dlg.code().strip()
        if png and code:
            self._apply_tool({"kind": "chart", "lang": "python", "code": code}, png, prefix="chart")

    def _open_formula_dialog(self, initial_code: str | None = None):
        if not initial_code:
            initial_code = toolbox.template_code("数学公式（mathtext）")
        preview = self._image_path if (self._tool or {}).get("kind") == "formula" else None
        dlg = ChartDialog(self.window(), initial_code=initial_code, initial_preview=preview)
        if dlg.exec() != QDialog.Accepted:
            return
        png, code = dlg.png_bytes(), dlg.code().strip()
        if png and code:
            self._apply_tool({"kind": "formula", "lang": "python", "code": code}, png, prefix="formula")

    def _open_table_dialog(self, initial: dict | None = None):
        preview = self._image_path if (self._tool or {}).get("kind") == "table" else None
        dlg = TableDialog(self.window(), initial=initial, initial_preview=preview)
        if dlg.exec() != QDialog.Accepted:
            return
        png, payload = dlg.png_bytes(), dlg.payload()
        if png and payload:
            self._apply_tool(payload, png, prefix="table", append_text=dlg.append_text())

    def _edit_tool(self):
        tool = dict(self._tool or {})
        kind = tool.get("kind")
        if kind == "table":
            self._open_table_dialog(initial=tool)
        elif kind == "formula":
            self._open_formula_dialog(initial_code=tool.get("code") or None)
        elif kind == "chart":
            self._open_chart_dialog(initial_code=tool.get("code") or None)

    def _apply_tool(self, tool: dict, png: bytes, prefix: str = "chart",
                    append_text: bool = False) -> bool:
        """把工具生成的 PNG 存进 images 目录并挂到原图位；成功返回 True。"""
        if self._image_path and not self._tool:
            ret = QMessageBox.question(
                self, tr("替换当前原图？", "Replace current image?"),
                tr("一篇笔记只带一张图。插入小工具生成的图会替换现在的原图，继续吗？",
                   "A note keeps one image. Inserting this will replace the current image. Continue?"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if ret != QMessageBox.Yes:
                return False
        store = ImageStore(self._db.base_dir)
        new_path = store.save_bytes(png, prefix=prefix)
        if not new_path:
            Toast.show_message(self.window(), tr("图片保存失败", "Failed to save image"))
            return False
        old = self._image_path
        if old and old != new_path:
            store.delete(old)
        self._tool = dict(tool)
        self._image_path = new_path
        if append_text and tool.get("kind") == "table":
            tsv = rows_to_tsv(tool.get("rows") or [])
            if tsv.strip():
                existing = self._body.toPlainText().rstrip()
                self._body.setPlainText((existing + "\n\n" + tsv) if existing.strip() else tsv)
        self._sync_image()
        self._on_changed()
        self._schedule_save()
        return True

    # ---------- 图里识字 ----------
    def _recognize_image(self, auto: bool = False):
        if self._ocr_busy or not self._image_path:
            return
        self._ocr_busy = True
        self._ocr_btn.setEnabled(False)
        self._ocr_btn.setText(tr("识别中…", "Reading…"))
        worker = _ImageOcrWorker(self._image_path)
        self._ocr_worker = worker
        _RUNNING_OCR.add(worker)
        worker.done.connect(self._on_ocr_done)
        worker.failed.connect(self._on_ocr_failed)
        worker.finished.connect(lambda: (_RUNNING_OCR.discard(worker), worker.deleteLater()))
        worker.start()

    def _finish_ocr(self):
        self._ocr_busy = False
        self._ocr_worker = None
        try:
            self._ocr_btn.setText(tr("识别图中文字", "Extract text"))
            self._ocr_btn.setEnabled(bool(self._image_path))
        except RuntimeError:   # 页面已经销毁
            pass

    def _on_ocr_done(self, data: dict):
        text = (data.get("body") or "").strip()
        title = (data.get("title") or "").strip()
        self._finish_ocr()
        if not text:
            Toast.show_message(self.window(), tr("这张图里没认出文字", "No text found in this image"))
            return
        existing = self._body.toPlainText().rstrip()
        if existing.strip():
            self._body.setPlainText(existing + "\n\n" + text)
        else:
            self._body.setPlainText(text)
        if title and not self._title.text().strip():
            self._title.setText(title)
        self._on_changed()
        self._schedule_save()
        Toast.show_message(
            self.window(), tr(f"已识别 {len(text)} 字，追加到正文", f"{len(text)} chars added"))

    def _on_ocr_failed(self, message: str):
        self._finish_ocr()
        Toast.show_message(self.window(), tr(f"识别失败：{message}", f"Recognition failed: {message}"))

    def _pick_tags(self):
        dlg = TagPickerDialog(self._db.list_tags(), self._tags, parent=self.window())
        if dlg.exec() == TagPickerDialog.Accepted:
            self._tags = dlg.selected()
            for t in self._tags:
                self._db.add_tag(t)
            self._sync_tags()
            self._schedule_save()

    # ---------- 保存 ----------
    def payload(self) -> dict:
        meta = dict(self._meta)
        if self._tool:
            meta["tool"] = dict(self._tool)
        else:
            meta.pop("tool", None)
        if self._rich_used:
            meta["rich_html"] = rich_text.dump_html(self._body)
        else:
            meta.pop("rich_html", None)
        return {
            "id": self._draft_id,
            "title": self._title.text().strip(),
            "body": self._body.toPlainText(),
            "tags": list(self._tags),
            "image_path": self._image_path,
            "meta": meta,
        }

    def _schedule_save(self):
        if not self._committed:
            self._timer.start()

    def _emit_autosave(self):
        if self._committed:
            return
        p = self.payload()
        if not (p["title"] or p["body"].strip() or p["image_path"]):
            return
        self.autosave.emit(p)

    def flush(self):
        """离开页面前强制保存草稿。"""
        if self._timer.isActive():
            self._timer.stop()
        self._emit_autosave()

    def is_empty(self) -> bool:
        p = self.payload()
        return not (p["title"] or p["body"].strip() or p["image_path"])

    def _on_commit(self):
        self.flush()
        self.mark_committed()
        self.commit.emit(self.payload())
