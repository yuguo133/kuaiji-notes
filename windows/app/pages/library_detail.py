"""笔记库层 · 详情：全文 + 原图（可收），编辑保存、导出、删除、单篇去图。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QTimer, QMimeData
from PySide6.QtGui import QColor, QTextCharFormat
from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit, QPushButton, QFrame,
    QMenu, QFileDialog, QMessageBox, QScrollArea, QApplication,
)

from ..config import (
    COLOR_TEXT, COLOR_MUTED, COLOR_PRIMARY, COLOR_BORDER, COLOR_HAIRLINE,
    COLOR_BG, COLOR_DANGER, SPACE_M, PAGE_PAD, CARD_RADIUS, FONT_TITLE, FONT_SMALL, FONT_BODY,
    BTN_RADIUS,
)
from ..db import format_when
from .. import dates, exporter, icons, related, tagger, review as review_mod, rich_text
from ..i18n import tr
from ..widgets.common import (
    IconButton, ConfirmDialog, apply_line_height, StatusTag, ElidedLabel,
)
from ..widgets.translation import TranslationBlock
from ..widgets.thumb import RoundedImage, image_ratio
from ..widgets.note_summary import NoteSummary
from ..widgets.toast import Toast
from ..widgets.tool_dialogs import ChartDialog, TableDialog
from ..widgets.action_hub import ActionHubDialog
from ..storage import ImageStore
from ..toolbox import rows_to_tsv
from .. import assist

# 导出格式 → 保存对话框的文件类型过滤器（中文, English）
_EXPORT_FILTERS = {
    "pdf": ("PDF 文件 (*.pdf)", "PDF files (*.pdf)"),
    "txt": ("文本文件 (*.txt)", "Text files (*.txt)"),
    "md": ("Markdown 文件 (*.md)", "Markdown files (*.md)"),
    "html": ("网页文件 (*.html)", "Web page (*.html)"),
    "docx": ("Word 文档 (*.docx)", "Word documents (*.docx)"),
    "enex": ("印象笔记导出 (*.enex)", "Evernote export (*.enex)"),
}


def _tool_label(tool: dict) -> str:
    """详情页「编辑图表 / 编辑表格 / 编辑公式」按钮的文字。"""
    kind = (tool or {}).get("kind")
    if kind == "table":
        return tr("编辑表格", "Edit table")
    if kind == "formula":
        return tr("编辑公式", "Edit formula")
    return tr("编辑图表代码", "Edit chart code")


class ExportDialog(ActionHubDialog):
    """二级导出中心：按目标软件 / 格式分组；原文 / 原文+译文在顶部切换。

    选中后只返回格式 key，由详情页继续弹保存位置（文件类）或直接复制（剪贴板类）。
    """

    def __init__(self, has_translation: bool, parent=None):
        super().__init__(
            tr("导出到哪里？", "Export where?"),
            tr("先选目标软件或文件格式；文件类下一步再选择保存位置。",
               "Pick the target app or format first; file exports ask for a save location next."),
            parent=parent,
        )
        self.bilingual = False
        self._has_translation = bool(has_translation)

        head = QWidget()
        head.setStyleSheet("background: transparent;")
        hl = QVBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)
        cap = QLabel(tr("导出内容", "Content"))
        cap.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:11px; font-weight:600;"
            "letter-spacing:1px; background:transparent; border:none;")
        hl.addWidget(cap)
        row = QHBoxLayout()
        row.setSpacing(8)
        self._btn_orig = QPushButton(tr("原文", "Original"))
        self._btn_bi = QPushButton(tr("原文 + 译文", "Original + translation"))
        for b, active in ((self._btn_orig, True), (self._btn_bi, False)):
            b.setObjectName("Chip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setChecked(active)
            b.setProperty("active", "true" if active else "false")
            row.addWidget(b, 0)
        row.addStretch(1)
        hl.addLayout(row)
        self._btn_orig.clicked.connect(lambda: self._set_bilingual(False))
        self._btn_bi.clicked.connect(lambda: self._set_bilingual(True))
        self._hint = QLabel("")
        self._hint.setWordWrap(True)
        self._hint.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:11px; background:transparent; border:none;")
        hl.addWidget(self._hint)
        self.add_header_widget(head)
        self._refresh_hint()

        self.add_section(tr("笔记软件 / 知识库", "Notes / knowledge base"), [
            {"key": "md", "title": tr("Markdown 文档（.md）", "Markdown (.md)"), "badge": ".md",
             "subtitle": tr("Obsidian / Notion / Typora / Logseq / 思源笔记；带原图时原图放到同名 _assets 文件夹",
                            "Obsidian / Notion / Typora / Logseq; images go to a sibling _assets folder")},
            {"key": "enex", "title": tr("印象笔记（.enex）", "Evernote (.enex)"), "badge": ".enex",
             "subtitle": tr("印象笔记 / Evernote 的「导入」原生格式，标签、原图、时间一起带过去",
                            "Native Evernote import format with tags, images and dates")},
            {"key": "html", "title": tr("单文件网页（HTML）", "Web page (HTML)"), "badge": ".html",
             "subtitle": tr("单文件、图片内嵌：浏览器直接看，也能拖进语雀 / Word / 印象笔记",
                            "Single self-contained file with embedded images")},
            {"key": "copy_md", "title": tr("复制 Markdown", "Copy as Markdown"), "badge": tr("剪贴板", "Clipboard"),
             "subtitle": tr("不生成文件，直接粘到 Obsidian / Notion / 公众号编辑器",
                            "Copy Markdown text for Obsidian / Notion")},
            {"key": "copy_rich", "title": tr("复制富文本", "Copy as rich text"), "badge": tr("剪贴板", "Clipboard"),
             "subtitle": tr("保留蓝白排版，粘到 Notion / 印象笔记 / Word 直接保留格式",
                            "Styled rich text for Notion / Evernote / Word")},
        ])
        self.add_section(tr("办公文档 / 打印", "Documents / print"), [
            {"key": "pdf", "title": tr("PDF 文档", "PDF document"), "badge": ".pdf",
             "subtitle": tr("排版固定，直接阅读 / 打印；可带原文 + 译文", "Fixed layout for reading / printing")},
            {"key": "docx", "title": tr("Word 文档（.docx）", "Word document (.docx)"), "badge": ".docx",
             "subtitle": tr("Word / WPS 直接打开，也能导入 Notion、飞书文档", "Opens in Word / WPS; imports into Notion")},
            {"key": "txt", "title": tr("纯文本（.txt）", "Plain text (.txt)"), "badge": ".txt",
             "subtitle": tr("只要文字，体积最小", "Text only, smallest file")},
        ])
        self.finalize(footer_hint=tr(
            "选文件格式后，下一步再选择保存位置；带原图的格式图片已内嵌。",
            "After picking a file format, choose the save location next."))

    def _refresh_hint(self):
        if not self._has_translation:
            self._hint.setText(tr(
                "还没有译文；先在详情页「译文显示」里完成翻译，就能选双语导出。",
                "No translation yet — enable translation on the note to export bilingual."))
            self._hint.setStyleSheet(
                f"color:{COLOR_DANGER}; font-size:11px; background:transparent; border:none;")
        else:
            self._hint.setText(tr(
                "已选：" + ("原文 + 译文" if self.bilingual else "只导出原文"),
                "Selected: " + ("original + translation" if self.bilingual else "original only")))
            self._hint.setStyleSheet(
                f"color:{COLOR_MUTED}; font-size:11px; background:transparent; border:none;")

    def _set_bilingual(self, want: bool):
        if want and not self._has_translation:
            self._btn_bi.setChecked(False)
            self._btn_orig.setChecked(True)
            self._btn_bi.setProperty("active", "false")
            self._btn_orig.setProperty("active", "true")
            for b in (self._btn_bi, self._btn_orig):
                b.style().unpolish(b); b.style().polish(b)
            self._refresh_hint()
            return
        self.bilingual = bool(want)
        for b, on in ((self._btn_orig, not self.bilingual), (self._btn_bi, self.bilingual)):
            b.blockSignals(True)
            b.setChecked(on)
            b.setProperty("active", "true" if on else "false")
            b.style().unpolish(b); b.style().polish(b)
            b.blockSignals(False)
        self._refresh_hint()


class ClickableTag(StatusTag):
    """能点的状态标签：点一下切完成，右键清掉这个到期日。"""

    clicked = Signal()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


class RelatedRow(QWidget):
    """相关笔记的一行：标题 + 为什么像它。整行可点。"""

    clicked = Signal(int)

    def __init__(self, note: dict, reason: str, parent=None):
        super().__init__(parent)
        self._id = int(note.get("id") or 0)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(
            f"RelatedRow {{ background: transparent; border-radius: 10px; }}"
            f"RelatedRow:hover {{ background: {COLOR_BG}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(2)
        title = note.get("title") or (note.get("body") or "")[:24] or tr("无标题", "Untitled")
        t = ElidedLabel(title, max_lines=1)
        t.setStyleSheet(
            f"color:{COLOR_PRIMARY}; font-size:{FONT_BODY - 1}px;"
            "background:transparent; border:none;")
        t.setToolTip(title)
        lay.addWidget(t)
        if reason:
            r = QLabel(reason)
            r.setStyleSheet(
                f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
                "background:transparent; border:none;")
            lay.addWidget(r)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self._id:
            self.clicked.emit(self._id)
        super().mousePressEvent(e)


class LibraryDetailPage(QWidget):
    saved = Signal(dict)
    deleted = Signal(int)
    exported = Signal(str)          # 导出成功后的文件路径
    image_removed = Signal(int)
    pin_requested = Signal(dict)        # {"image_path", "text"}
    flashcard_requested = Signal(dict)  # {"front", "back", "note_id"}
    loaded = Signal(int)                # 页面构建完成后发出，用于清除待核对
    related_open = Signal(int)          # 点了「相关笔记」里的某一条

    def __init__(self, note: dict, db=None, parent=None):
        super().__init__(parent)
        self._db = db
        self._note = dict(note)
        self._note["meta"] = dict(self._note.get("meta") or {})
        ocr_meta = self._note["meta"].get("ocr", {})
        self._filtered = list(ocr_meta.get("filtered", []))
        self._img_open = True
        self._review_tag = None
        self._rich_used = False
        self._build()
        self._orig_text = (self._note.get("title", ""), self._note.get("body", ""))
        # 等页面真正进入事件循环后再通知，避免“刚点列表就清除”。
        QTimer.singleShot(0, lambda: self.loaded.emit(self._note.get("id", -1)))

    def clear_review_tag(self):
        self._note["needs_review"] = False
        if self._review_tag is not None:
            self._review_tag.hide()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(PAGE_PAD, PAGE_PAD, PAGE_PAD, PAGE_PAD)
        root.setSpacing(SPACE_M)

        top = QHBoxLayout()
        top.addStretch(1)
        # 顶层只留「导出 / 更多 / 保存」三个入口；其余动作收进二级弹窗。
        # 下面几个隐藏按钮保留为状态代理（去图、工具重跑后仍要更新它们的可见性 / 文案）。
        self._rm_img = QPushButton(tr("去掉原图", "Remove image"), self)
        self._rm_img.setObjectName("Ghost")
        self._rm_img.clicked.connect(self._remove_image)
        self._pin_btn = QPushButton(tr("贴到屏幕", "Pin to screen"), self)
        self._pin_btn.setObjectName("Ghost")
        self._pin_btn.clicked.connect(self._pin_to_screen)
        self._pin_btn.setVisible(bool(self._note.get("image_path")))
        _tool = (self._note.get("meta") or {}).get("tool") or {}
        self._tool_btn = QPushButton(_tool_label(_tool), self)
        self._tool_btn.setObjectName("Ghost")
        self._tool_btn.clicked.connect(self._edit_tool)
        self._tool_btn.setVisible(bool(_tool.get("kind")) and bool(self._note.get("image_path")))
        self._flash_btn = QPushButton(tr("生成闪卡", "Make flashcard"), self)
        self._flash_btn.setObjectName("Ghost")
        self._flash_btn.clicked.connect(self._make_flashcard)
        self._dele = QPushButton(tr("删除", "Delete"), self)
        self._dele.setObjectName("Danger")
        self._dele.clicked.connect(self._confirm_delete)
        for b in (self._rm_img, self._pin_btn, self._tool_btn, self._flash_btn, self._dele):
            b.hide()

        self._exp_btn = QPushButton(tr("导出 ▾", "Export ▾"))
        self._exp_btn.setObjectName("Ghost")
        self._exp_btn.setCursor(Qt.PointingHandCursor)
        self._exp_btn.setToolTip(tr("导出到其他软件 / 格式：Markdown、PDF、Word、印象笔记、HTML、TXT 或复制",
                                    "Export to other apps / formats: Markdown, PDF, Word, Evernote, HTML, TXT or copy"))
        self._exp_btn.clicked.connect(self._open_export_dialog)
        self._more_btn = QPushButton(tr("更多 ▾", "More ▾"))
        self._more_btn.setObjectName("Ghost")
        self._more_btn.setCursor(Qt.PointingHandCursor)
        self._more_btn.setToolTip(tr("闪卡、贴到屏幕、编辑图表/表格/公式、去掉原图、删除",
                                     "Flashcard, pin, edit tool, remove image, delete"))
        self._more_btn.clicked.connect(self._open_more_dialog)
        save = QPushButton(tr("保存", "Save"))
        save.setCursor(Qt.PointingHandCursor)
        save.clicked.connect(self._on_save)
        for b in (self._exp_btn, self._more_btn, save):
            b.setMinimumHeight(40)
        top.addWidget(self._exp_btn)
        top.addWidget(self._more_btn)
        top.addWidget(save)
        root.addLayout(top)

        self._img_card = None
        self._img_box = None
        if self._note.get("image_path"):
            self._img_card = QFrame()
            self._img_card.setObjectName("Card")
            self._img_card.setStyleSheet(
                f"QFrame#Card {{ background:{COLOR_BG}; border:1px solid {COLOR_HAIRLINE};"
                f" border-radius:{CARD_RADIUS}px; }}")
            iv = QVBoxLayout(self._img_card)
            iv.setContentsMargins(16, 8, 16, 8)
            head = QHBoxLayout()
            lbl = QLabel(tr("原图", "Original image"))
            lbl.setStyleSheet(
                f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
                "background:transparent; border:none;")
            self._chev = IconButton(icons.CHEVRON_UP, 18, COLOR_MUTED,
                                    tooltip=tr("收起 / 展开原图", "Collapse / expand image"))
            self._chev.setFixedSize(28, 28)
            self._chev.clicked.connect(self._toggle_image)
            head.addWidget(lbl)
            head.addStretch(1)
            head.addWidget(self._chev)
            iv.addLayout(head)
            self._img_box = RoundedImage(self._note["image_path"], radius=10, fit="fit")
            # 以前固定 200 高 + 铺满裁边：截屏被放大两三倍再切掉两头，看着就是糊的。
            # 现在按图片比例定高、整张装进去，最多到 560 高。
            self._img_ratio = image_ratio(self._note["image_path"])
            self._img_box.setFixedHeight(320)
            iv.addWidget(self._img_box)
            QTimer.singleShot(0, self._fit_image_height)
            root.addWidget(self._img_card)

        self._title = QTextEdit()
        self._title.setObjectName("TitleInput")
        self._title.setFixedHeight(44)
        self._title.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._title.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._title.setPlainText(self._note.get("title", ""))

        head = QVBoxLayout()
        head.setSpacing(8)
        head.addWidget(self._title)
        meta_row = QHBoxLayout()
        meta_row.setContentsMargins(0, 0, 0, 0)
        meta_row.setSpacing(8)
        date = QLabel(format_when(self._note.get("created_at", "")))
        date.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        meta_row.addWidget(date)
        self._due_tag = None
        if self._note.get("due"):
            self._due_tag = ClickableTag("", "neutral")
            self._due_tag.setCursor(Qt.PointingHandCursor)
            self._due_tag.setToolTip(tr("点一下标记完成，右键可以改掉这个到期日",
                                        "Click to mark done; right-click to clear the date"))
            self._due_tag.clicked.connect(self._toggle_due_done)
            self._due_tag.setContextMenuPolicy(Qt.CustomContextMenu)
            self._due_tag.customContextMenuRequested.connect(self._due_menu)
            self._style_due_tag()
            meta_row.addWidget(self._due_tag)
        for tag in self._note.get("tags", []):
            meta_row.addWidget(StatusTag(tag))
        if self._note.get("spark"):
            meta_row.addWidget(StatusTag(tr("灵光一现", "Spark"), "accent"))
        if self._note.get("needs_review"):
            self._review_tag = StatusTag(tr("待核对", "Needs review"), "danger")
            meta_row.addWidget(self._review_tag)
        self._study_tag = ClickableTag("", "neutral")
        self._study_tag.setCursor(Qt.PointingHandCursor)
        self._study_tag.clicked.connect(self._toggle_study)
        self._style_study_tag()
        meta_row.addWidget(self._study_tag)
        meta_row.addStretch(1)
        head.addLayout(meta_row)
        self._meta_row = meta_row
        self._tag_suggest = self._build_tag_suggest()
        head.addWidget(self._tag_suggest)
        root.addLayout(head)

        # 这一条：系统读完直接给反思总结（结果 / 原因 / 下次），可收起、可复制。
        self._sum = None
        collapsed = (self._note.get("meta") or {}).get("summary", {}).get("collapsed")
        if not collapsed:
            self._sum = NoteSummary(self._note)
            self._sum.collapsed.connect(self._on_sum_collapse)
            self._sum.copy_requested.connect(self._on_sum_copy)
            root.addWidget(self._sum)

        self._body = QTextEdit()
        self._body.setObjectName("BodyEdit")
        self._rich_used = rich_text.load_body(
            self._body, self._note.get("body", ""), self._note.get("meta") or {})
        apply_line_height(self._body)
        root.addWidget(self._body, 1)
        self._refresh_tag_suggest()      # 正文有了，重新按真实内容认一遍

        note_id = self._note.get("id")
        persist = clear = None
        if self._db is not None and note_id is not None:
            persist = lambda text, lang, h: self._db.save_translation(note_id, text, lang, h)
            clear = lambda: self._db.clear_translation(note_id)
        self._translation = TranslationBlock(
            lambda: self._body.toPlainText(),
            translation=self._note, persist=persist, clear=clear)
        root.addWidget(self._translation)
        self._body.textChanged.connect(self._translation.notify_source_changed)

        self._build_filtered(root)
        self._related_card = self._build_related()
        if self._related_card is not None:
            root.addWidget(self._related_card)
        self._apply_confidence_marks()

    # ---------- 建议标签：只从库里已有的标签里挑 ----------
    def _build_tag_suggest(self) -> QWidget:
        box = QWidget()
        box.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self._suggest_chips = lay
        self._refresh_tag_suggest()
        return box

    def _refresh_tag_suggest(self):
        lay = self._suggest_chips
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        host = lay.parentWidget()
        if host is not None:
            host.setVisible(False)          # 有内容再露脸，避免留一条空行
        tags = list(self._note.get("tags") or [])
        if tags or self._db is None or self._note.get("id") is None:
            return
        body = (self._body.toPlainText() if getattr(self, "_body", None) is not None
                else self._note.get("body", ""))
        picks = tagger.suggest(self._db, self._title.toPlainText(),
                               body, existing=tags)
        if not picks:
            return
        hint = QLabel(tr("建议标签", "Suggest"))
        hint.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        lay.addWidget(hint)
        for tag in picks:
            chip = ClickableTag("+ " + tag, "neutral")
            chip.setCursor(Qt.PointingHandCursor)
            chip.setToolTip(tr(f"点一下加上「{tag}」", f'Click to add "{tag}"'))
            chip.clicked.connect(lambda t=tag, c=chip: self._add_suggested_tag(t, c))
            lay.addWidget(chip)
        lay.addStretch(1)
        if host is not None:
            host.setVisible(True)

    def _add_suggested_tag(self, tag: str, chip):
        tags = list(self._note.get("tags") or [])
        if tag in tags:
            chip.hide()
            return
        tags.append(tag)
        self._note["tags"] = tags
        if self._db is not None and self._note.get("id") is not None:
            try:
                self._db.update_note(self._note["id"], tags=tags)
            except Exception:  # noqa: BLE001
                pass
        self._meta_row.insertWidget(max(0, self._meta_row.count() - 1), StatusTag(tag))
        chip.hide()

    # ---------- 相关笔记：字面重合，不调模型 ----------
    def _build_related(self):
        items = related.suggest(self._db, self._note, limit=3) if self._db is not None else []
        self._rel_items = items
        if not items:
            return None
        card = QFrame()
        card.setObjectName("RelCard")
        card.setStyleSheet(
            f"QFrame#RelCard {{ background: {COLOR_BG};"
            f" border: 1px solid {COLOR_HAIRLINE}; border-radius: {CARD_RADIUS}px; }}")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 11, 16, 12)
        lay.setSpacing(4)
        head = QHBoxLayout()
        head.setSpacing(8)
        lbl = QLabel(tr("相关笔记", "Related"))
        lbl.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_SMALL}px; font-weight:600;"
            "background:transparent; border:none;")
        head.addWidget(lbl)
        why = QLabel(tr("关键词 + 标签", "keywords + tags"))
        why.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        head.addWidget(why)
        head.addStretch(1)
        lay.addLayout(head)
        for it in items:
            note = it["note"]
            bits = []
            if it["words"]:
                bits.append(tr("共同：", "shared: ") + "、".join(it["words"]))
            if it["tags"]:
                bits.append(tr("同标签：", "same tag: ") + "、".join(it["tags"]))
            row = RelatedRow(note, "　·　".join(bits))
            row.clicked.connect(self.related_open.emit)
            lay.addWidget(row)
        return card

    # ---------- 已过滤内容：可恢复，不销毁 ----------
    def _build_filtered(self, root):
        self._filter_card = QFrame()
        self._filter_card.setObjectName("Card")
        self._filter_card.setStyleSheet(
            f"QFrame#Card {{ background:{COLOR_BG}; border:1px solid {COLOR_HAIRLINE};"
            f" border-radius:{CARD_RADIUS}px; }}")
        outer = QVBoxLayout(self._filter_card)
        outer.setContentsMargins(16, 10, 16, 10)
        outer.setSpacing(6)
        head_row = QHBoxLayout()
        head_row.setSpacing(8)
        self._filter_head = StatusTag("")
        head_row.addWidget(self._filter_head)
        self._filter_hint = QLabel(tr("可恢复", "Restorable"))
        self._filter_hint.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        head_row.addWidget(self._filter_hint)
        head_row.addStretch(1)
        outer.addLayout(head_row)
        self._filter_host = QWidget()
        self._filter_rows = QVBoxLayout(self._filter_host)
        self._filter_rows.setContentsMargins(0, 0, 0, 0)
        self._filter_rows.setSpacing(4)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setMaximumHeight(132)
        scroll.setWidget(self._filter_host)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        outer.addWidget(scroll)
        root.addWidget(self._filter_card)
        self._refresh_filtered()

    def _refresh_filtered(self):
        while self._filter_rows.count():
            item = self._filter_rows.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._filter_card.setVisible(bool(self._filtered))
        self._filter_head.setText(tr(
            f"已过滤内容 · {len(self._filtered)} 块",
            f"Filtered content · {len(self._filtered)} blocks"))
        for i, block in enumerate(self._filtered):
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            text = (block.get("text") or "").strip()
            label = QLabel(text if len(text) <= 46 else text[:46] + "…")
            label.setToolTip(text)
            label.setStyleSheet(
                f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
                "background:transparent; border:none;")
            h.addWidget(label, 1)
            btn = QPushButton(tr("恢复", "Restore"))
            btn.setObjectName("Ghost")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(26)
            btn.setStyleSheet(
                f"QPushButton {{ color:{COLOR_PRIMARY}; background:transparent;"
                f" border:1px solid {COLOR_BORDER}; border-radius:{BTN_RADIUS}px;"
                f" padding:2px 10px; font-size:{FONT_SMALL}px; }}"
                f"QPushButton:hover {{ background:{COLOR_BG}; }}")
            btn.clicked.connect(lambda _=False, idx=i: self._restore_block(idx))
            h.addWidget(btn)
            self._filter_rows.addWidget(row)

    def _restore_block(self, idx: int):
        if not (0 <= idx < len(self._filtered)):
            return
        block = self._filtered.pop(idx)
        text = (block.get("text") or "").strip()
        body = self._body.toPlainText()
        if text:
            if body and not body.endswith("\n"):
                body += "\n"
            body += text
            self._body.setPlainText(body)
            self._rich_used = False
            self._apply_confidence_marks()
        self._note["meta"].setdefault("ocr", {})["filtered"] = self._filtered
        self._refresh_filtered()
        self._on_save()

    def _apply_confidence_marks(self):
        marks = (self._note.get("meta", {}).get("ocr", {}) or {}).get("low_marks", [])
        if not marks:
            return
        doc = self._body.document()
        for mark in marks:
            text = (mark.get("text") or "").strip()
            if not text:
                continue
            cursor = doc.find(text)
            if cursor.isNull():
                continue
            fmt = QTextCharFormat()
            fmt.setUnderlineStyle(QTextCharFormat.SingleUnderline)
            fmt.setUnderlineColor(QColor("#B7C7E0"))
            cursor.mergeCharFormat(fmt)

    # ---------- 这一条：总结卡的收起与复制 ----------
    def _on_sum_collapse(self):
        meta = dict(self._note.get("meta") or {})
        meta["summary"] = {"collapsed": True}
        self._note["meta"] = meta
        self._persist_meta()

    def _on_sum_copy(self, text: str):
        QApplication.clipboard().setText(text or "")
        Toast.show_message(self.window(), tr("已复制", "Copied"))

    def _persist_meta(self):
        if self._db is None or self._note.get("id") is None:
            return
        try:
            self._db.update_note(self._note["id"], meta=self._note["meta"])
        except Exception:  # noqa: BLE001
            pass

    def _toggle_image(self):
        if self._img_box is None:
            return
        self._img_open = not self._img_open
        self._img_box.setVisible(self._img_open)
        self._chev.set_svg(icons.CHEVRON_UP if self._img_open else icons.CHEVRON_DOWN)
        if self._img_open:
            self._fit_image_height()

    def _fit_image_height(self):
        """按图片比例定高：宽多少、高就多少，最多 560，最少 160。"""
        box = getattr(self, "_img_box", None)
        if box is None or not getattr(self, "_img_ratio", 0) or not self._img_open:
            return
        w = box.width()
        if w < 80:
            return
        h = max(160, min(560, int(round(w / self._img_ratio))))
        if h != box.height():
            box.setFixedHeight(h)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_image_height()

    def _open_export_dialog(self):
        """顶层「导出」→ 二级弹窗选目标软件/格式（+ 原文/译文）→ 再进保存位置或剪贴板。"""
        valid = self._translation.valid_translation()
        has_trans = bool((valid or {}).get("text", "").strip())
        dlg = ExportDialog(has_translation=has_trans, parent=self.window())
        if dlg.exec() != QDialog.Accepted or not dlg.picked:
            return
        kind = dlg.picked
        if kind == "copy_md":
            self._copy_as("md")
        elif kind == "copy_rich":
            self._copy_as("html")
        else:
            self._do_export(kind, bilingual=bool(dlg.bilingual))

    def _open_more_dialog(self):
        """顶层「更多」→ 按分组收闪卡 / 贴屏 / 编辑工具 / 去掉原图 / 删除。"""
        dlg = ActionHubDialog(
            tr("更多操作", "More actions"),
            (self._title.toPlainText().strip() or self._note.get("title") or tr("无标题笔记", "Untitled note")),
            parent=self.window(),
        )
        dlg.add_section(tr("内容与展示", "Content"), [
            {"key": "flash", "title": tr("生成闪卡", "Make flashcard"), "badge": "闪卡 / Flashcard",
             "subtitle": tr("从正文（或当前选中的文字）自动拆出正反面，收进闪卡复习",
                            "Make a flashcard from the body or selected text")},
        ])
        if self._note.get("image_path"):
            img_opts = []
            tool = (self._note.get("meta") or {}).get("tool") or {}
            if tool.get("kind"):
                img_opts.append({
                    "key": "edit_tool", "title": _tool_label(tool), "badge": tr("原图", "Image"),
                    "subtitle": tr("重新打开小工具改代码 / 改表格 / 改公式，再生成一张图替换当前图",
                                   "Reopen the tool, edit and regenerate the image"),
                })
            img_opts.extend([
                {"key": "pin", "title": tr("贴到屏幕", "Pin to screen"), "badge": tr("置顶", "Topmost"),
                 "subtitle": tr("把原图和正文钉在最上层，可拖动 / 调透明度 / 关闭",
                                "Pin the image and text on top of other windows")},
                {"key": "remove_img", "title": tr("去掉原图", "Remove image"), "badge": tr("不可恢复", "No undo"),
                 "danger": True,
                 "subtitle": tr("只删除截图原图（正文保留），之后不能恢复",
                                "Delete the image only; the text stays. This cannot be undone.")},
            ])
            dlg.add_section(tr("原图与贴屏", "Image & pin"), img_opts)
        dlg.add_section(tr("危险操作", "Danger"), [
            {"key": "delete", "title": tr("删除笔记", "Delete note"), "danger": True,
             "badge": tr("不可恢复", "No undo"),
             "subtitle": tr("删除后无法恢复，关联的闪卡和复习进度也会一起清掉",
                            "This cannot be undone; flashcards and review progress go with it")},
        ])
        dlg.finalize(footer_hint=tr("选中后马上进入对应的下一步或确认弹窗。",
                                    "Picking an item goes straight to its next step or confirmation."))
        if dlg.exec() != QDialog.Accepted or not dlg.picked:
            return
        kind = dlg.picked
        if kind == "flash":
            self._make_flashcard()
        elif kind == "pin":
            self._pin_to_screen()
        elif kind == "edit_tool":
            self._edit_tool()
        elif kind == "remove_img":
            # 去掉原图有明确后果：先过一层确认
            ok = ConfirmDialog(
                tr("去掉原图？", "Remove the image?"),
                tr("这条笔记的截图原图会被删除（正文保留），之后不能恢复。",
                   "The image file will be deleted; the text stays. This cannot be undone."),
                confirm_text=tr("去掉原图", "Remove image"), danger=True, parent=self.window())
            if ok.exec() == ConfirmDialog.Accepted:
                self._remove_image()
        elif kind == "delete":
            self._confirm_delete()

    def _copy_as(self, kind: str):
        """不落地文件，直接把当前编辑内容放进剪贴板。

        kind="md"  → 纯 Markdown 文本（原图用本机 file:/// 链接）
        kind="html" → 带内联样式的富文本 + 内嵌图片（粘贴到 Notion / 印象笔记 / Word 保留排版）
        """
        snap = self._snapshot()
        try:
            if kind == "md":
                text = exporter.note_markdown(snap, image_href=exporter.local_image_href(snap))
                QApplication.clipboard().setText(text)
                Toast.show_message(self.window(), tr("已复制 Markdown 到剪贴板", "Markdown copied"))
                return
            mime = QMimeData()
            mime.setHtml(exporter.note_html_clipboard(snap))
            mime.setText(exporter.note_markdown(snap, image_href=exporter.local_image_href(snap)))
            # 留一份引用：Qt 虽接管了所有权，但 PySide 下被回收会连带把剪贴板内容清空
            self._clip_mime = mime
            QApplication.clipboard().setMimeData(mime)
            Toast.show_message(self.window(),
                               tr("已复制富文本，可直接粘贴到 Notion / 印象笔记",
                                  "Rich text copied — paste into Notion / Evernote"))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self.window(), tr("复制失败", "Copy failed"), str(e))

    def _snapshot(self) -> dict:
        n = dict(self._note)
        n["title"] = self._title.toPlainText().strip()
        n["body"] = self._body.toPlainText()
        meta = dict(self._note.get("meta") or {})
        if self._rich_used:
            meta["rich_html"] = rich_text.dump_html(self._body)
        else:
            meta.pop("rich_html", None)
        n["meta"] = meta
        valid = self._translation.valid_translation()
        n["translation_text"] = valid["text"] if valid else ""
        n["translation_lang"] = valid["lang"] if valid else ""
        return n

    def _do_export(self, fmt: str, bilingual: bool = False):
        snap = self._snapshot()
        if bilingual and not (snap.get("translation_text") or "").strip():
            QMessageBox.information(
                self.window(), tr("暂无可用译文", "No translation yet"),
                tr("请先打开「译文显示」并完成翻译。",
                   "Turn on “Show translation” and translate first."))
            return
        flt = tr(*_EXPORT_FILTERS[fmt])
        suffix = tr("-译文", "-translated") if bilingual else ""
        default = f"{exporter.safe_filename(exporter.note_heading(snap))}{suffix}.{fmt}"
        path, _ = QFileDialog.getSaveFileName(
            self, tr("导出笔记", "Export note"), default, flt)
        if not path:
            return
        if not path.lower().endswith("." + fmt):
            path += "." + fmt
        try:
            self.export_to(path, fmt, bilingual=bilingual)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self.window(), tr("导出失败", "Export failed"), str(e))

    def export_to(self, path: str, fmt: str, bilingual: bool = False):
        """直接导出到指定路径（供测试与自动化调用）。"""
        exporter.export_note(self._snapshot(), path, fmt, bilingual=bilingual)
        self.exported.emit(path)

    def _remove_image(self):
        self._note["image_path"] = None
        meta = dict(self._note.get("meta") or {})
        meta.pop("tool", None)          # 图没了，小工具来源也一起摘掉
        self._note["meta"] = meta
        if self._img_card is not None:
            self._img_card.hide()
        self._rm_img.setVisible(False)
        self._pin_btn.setVisible(False)
        self._tool_btn.setVisible(False)
        self.image_removed.emit(self._note["id"])

    # ---------- 小工具：重跑图表 / 表格 / 公式 ----------
    def _edit_tool(self):
        tool = dict((self._note.get("meta") or {}).get("tool") or {})
        kind = tool.get("kind")
        if not kind:
            return
        old_preview = self._note.get("image_path")
        if kind == "table":
            dlg = TableDialog(self.window(), initial=tool, initial_preview=old_preview)
        else:
            code = tool.get("code") or ""
            dlg = ChartDialog(self.window(), initial_code=code or None,
                              initial_preview=old_preview)
        if dlg.exec() != QDialog.Accepted:
            return
        png = dlg.png_bytes()
        if not png:
            return
        if kind == "table":
            payload = dlg.payload()
            if not payload:
                return
            self._apply_tool(payload, png, prefix="table", append_text=dlg.append_text())
        else:
            new_tool = dict(tool)
            new_tool["code"] = dlg.code().strip()
            new_tool.setdefault("lang", "python")
            self._apply_tool(new_tool, png,
                             prefix="formula" if kind == "formula" else "chart")

    def _apply_tool(self, tool: dict, png: bytes, prefix: str = "chart",
                    append_text: bool = False) -> bool:
        """重跑小工具后的新图：存文件、换原图、更新 meta 并保存。成功返回 True。"""
        store = ImageStore(self._db.base_dir if self._db is not None else None)
        new_path = store.save_bytes(png, prefix=prefix)
        if not new_path:
            Toast.show_message(self.window(), tr("图片保存失败", "Failed to save image"))
            return False
        old_path = self._note.get("image_path")
        meta = dict(self._note.get("meta") or {})
        meta["tool"] = dict(tool)
        self._note["meta"] = meta
        self._note["image_path"] = new_path
        if self._img_box is not None:
            self._img_box.set_image(new_path)
            self._img_ratio = image_ratio(new_path)
            if self._img_card is not None:
                self._img_card.show()
            QTimer.singleShot(0, self._fit_image_height)
        self._rm_img.setVisible(True)
        self._pin_btn.setVisible(True)
        self._tool_btn.setText(_tool_label(tool))
        self._tool_btn.setVisible(True)
        if append_text and tool.get("kind") == "table":
            tsv = rows_to_tsv(tool.get("rows") or [])
            if tsv.strip():
                existing = self._body.toPlainText().rstrip()
                self._body.setPlainText((existing + "\n\n" + tsv) if existing.strip() else tsv)
        if self._db is not None:
            # 走主窗口 _on_note_saved：写回 image_path / meta / 正文，并清掉旧图文件
            self.saved.emit(self._snapshot())
        elif old_path and old_path != new_path:
            store.delete(old_path)
        return True

    # ---------- 贴图 / 闪卡 ----------
    def _pin_to_screen(self):
        path = self._note.get("image_path")
        if not path:
            return
        self.pin_requested.emit(
            {"image_path": path, "text": self._body.toPlainText()})

    def _make_flashcard(self):
        cursor = self._body.textCursor()
        selected = cursor.selectedText().replace("\u2029", "\n").strip()
        body = self._body.toPlainText().strip()
        title = self._title.toPlainText().strip()
        if selected:
            front = selected
            back = body if body and body != selected else (title or selected)
        else:
            front = title or (body.splitlines()[0] if body else "")
            back = body or title
        self.flashcard_requested.emit({
            "front": front, "back": back, "note_id": self._note.get("id")})

    def _confirm_delete(self):
        dlg = ConfirmDialog(tr("删除这篇笔记？", "Delete this note?"),
                            tr("删除后无法恢复。", "This cannot be undone."),
                            confirm_text=tr("删除", "Delete"), danger=True,
                            parent=self.window())
        if dlg.exec() == ConfirmDialog.Accepted:
            self.deleted.emit(self._note["id"])

    def _on_save(self):
        self._note["title"] = self._title.toPlainText().strip()
        self._note["body"] = self._body.toPlainText()
        meta = dict(self._note.get("meta") or {})
        if self._rich_used:
            meta["rich_html"] = rich_text.dump_html(self._body)
        else:
            meta.pop("rich_html", None)
        self._note["meta"] = meta
        # 只有真的改了标题/正文才重认到期：手动清掉过的日期不会因为顺手保存又冒出来
        changed = (self._note["title"], self._note["body"]) != getattr(
            self, "_orig_text", (None, None))
        if changed and self._db is not None:
            guessed = self._db._guess_due(
                self._note["title"], self._note["body"],
                self._note.get("created_at", ""))
            self._note["due"] = guessed
            if self._due_tag is not None:
                self._due_tag.setVisible(bool(guessed))
                if guessed:
                    self._style_due_tag()
        self._orig_text = (self._note["title"], self._note["body"])
        self._translation.notify_source_changed()
        self.saved.emit(dict(self._note))

    # ---------- 到期 / 完成 ----------
    def _style_due_tag(self):
        if self._due_tag is None:
            return
        done = bool(self._note.get("todo_done"))
        label = (tr("已完成 · ", "Done · ") if done else tr("到期 · ", "Due · ")) \
            + dates.due_label(self._note.get("due"))
        self._due_tag.setText(label)
        self._due_tag.set_tone("neutral" if done else dates.due_tone(self._note.get("due")))

    def _toggle_due_done(self):
        nid = self._note.get("id")
        if nid is None or self._db is None:
            return
        done = not bool(self._note.get("todo_done"))
        self._db.set_todo_done(nid, done)
        self._note["todo_done"] = done
        self._style_due_tag()

    def _study_pool(self) -> str:
        if self._db is None:
            return ""
        rt, lt = review_mod.rules(self._db)
        return review_mod.pool_of(self._note, rt, lt)

    def _style_study_tag(self):
        inside = self._study_pool() == review_mod.POOL_REVIEW
        if inside:
            self._study_tag.setText(tr("在复习中 ✓", "In review ✓"))
            self._study_tag.set_tone("accent")
            self._study_tag.setToolTip(tr("点一下退出每天的复习队列",
                                          "Click to leave the daily review queue"))
        else:
            self._study_tag.setText(tr("加入复习", "Add to review"))
            self._study_tag.set_tone("neutral")
            self._study_tag.setToolTip(tr("加进每天的复习队列（记得就越隔越久）",
                                          "Join the daily queue (spaced repetition)"))

    def _toggle_study(self):
        """单篇的强制开关：跟着标签走之外的例外，就靠这个。"""
        nid = self._note.get("id")
        if nid is None or self._db is None:
            return
        inside = self._study_pool() == review_mod.POOL_REVIEW
        pick = "off" if inside else "on"
        fields = {"review_pick": pick}
        if not inside:                      # 刚加进来：排到今天就翻
            fields["review_at"] = ""
            fields["review_step"] = 0
        try:
            self._db.update_note(nid, **fields)
        except Exception:  # noqa: BLE001
            return
        self._note.update(fields)
        self._style_study_tag()

    def _due_menu(self, pos):
        if self._due_tag is None:
            return
        m = QMenu(self)
        clear = m.addAction(tr("清除这个到期日", "Clear due date"))
        m.addSeparator()
        toggle = m.addAction(tr("取消完成", "Mark not done")
                             if self._note.get("todo_done")
                             else tr("标记完成", "Mark done"))
        act = m.exec(self._due_tag.mapToGlobal(pos))
        if act is clear:
            nid = self._note.get("id")
            if nid is not None and self._db is not None:
                self._db.update_note(nid, due_at="")
            self._note["due"] = ""
            self._due_tag.hide()
        elif act is toggle:
            self._toggle_due_done()
