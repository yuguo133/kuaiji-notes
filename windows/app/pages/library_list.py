"""笔记库层 · 列表：搜索（标题/正文/标签/图片信息，支持模糊匹配）+ 视图（今天/待办/未核对）+ 标签 + 每日回顾。

视图是一排会自己算数的入口，点一下就是一次完整筛选，不用每次重新勾条件：
- 今天：今天新存的 + 今天到期/已经过期的（没打勾的）
- 待办：正文里写过「明天」「下周三」这类日期、还没打勾的
- 未核对：OCR 置信度偏低、需要人看一眼的
"""
from __future__ import annotations

import html
import re
from datetime import date

from PySide6.QtCore import Qt, Signal, QTimer, QRect, QRectF, QPointF
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea, QFrame, QPushButton,
    QLineEdit, QMenu, QToolButton, QDialog,
)

from ..config import (
    COLOR_TEXT, COLOR_MUTED, COLOR_TEXT_BODY, COLOR_PRIMARY, COLOR_PRIMARY_SOFT,
    COLOR_BORDER, COLOR_HAIRLINE, COLOR_BG, COLOR_ACCENT_LINE, COLOR_DANGER,
    SPACE_S, SPACE_M, PAGE_PAD, FONT_BODY, FONT_SMALL, CARD_RADIUS, FONT_TITLE,
    BTN_RADIUS,
)
from .. import dates, icons
from .. import review as review_mod
from ..db import format_when
from ..i18n import tr, tf
from ..widgets.thumb import RoundedImage
from ..widgets.toast import Toast
from ..widgets import motion
from ..widgets.common import (
    EmptyState, ElidedLabel, ErrorState, StatusTag, IndexLabel, hairline,
    elide_multiline,
)
from ..widgets.action_hub import ActionHubDialog, HubToggleDialog

BATCH = 24          # 每批渲染的卡片数（滚动加载）
FIRST_BATCH = 8     # 首屏先建这几张，剩下的下一轮事件循环补齐

VIEW_ALL = "all"
VIEW_TODAY = "today"
VIEW_TODO = "todo"
VIEW_REVIEW = "review"
VIEW_ORDER = (VIEW_ALL, VIEW_TODAY, VIEW_TODO, VIEW_REVIEW)


def _view_label(view: str, n_todo: int = 0, n_review: int = 0) -> str:
    if view == VIEW_TODAY:
        return tr("今天", "Today")
    if view == VIEW_TODO:
        # 叫「到期」而不是「待办」：库里本来就有一个「待办」标签，两个同名词挨着会看不懂
        return tr(f"到期 {n_todo}", f"Due {n_todo}") if n_todo else tr("到期", "Due")
    if view == VIEW_REVIEW:
        return tr(f"未核对 {n_review}", f"Unchecked {n_review}") if n_review \
            else tr("未核对", "Unchecked")
    return tr("全部", "All")


def _hl(text: str, query: str) -> str:
    """把命中的词包成高亮片段（富文本，已转义）；支持空格分开的多个关键词。"""
    raw = text or ""
    toks = [t for t in (query or "").split() if t]
    if not toks:
        return html.escape(raw)
    toks = sorted(set(toks), key=len, reverse=True)
    pat = re.compile("|".join(re.escape(t) for t in toks), re.IGNORECASE)
    out, last = [], 0
    for m in pat.finditer(raw):
        out.append(html.escape(raw[last:m.start()]))
        out.append(
            f'<span style="background:{COLOR_PRIMARY_SOFT}; color:{COLOR_TEXT};">'
            f'{html.escape(m.group(0))}</span>')
        last = m.end()
    out.append(html.escape(raw[last:]))
    return "".join(out)


class HitTitle(QLabel):
    """标题：搜索时把命中的词标出来；太长照旧两行截断加省略号。

    ElidedLabel 是纯文本 + 手工截断，套不了富文本，所以这里单独做一份：
    先按宽度截断，再把命中的词包成高亮。
    """

    def __init__(self, text: str, query: str = "", max_lines: int = 2, parent=None):
        super().__init__(parent)
        self._full = text or ""
        self._query = query or ""
        self._max = max(1, int(max_lines))
        self.setWordWrap(False)
        self.setTextFormat(Qt.RichText)
        self.setToolTip(self._full)
        self.setText(_hl(self._full, self._query))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = self.contentsRect().width()
        plain = elide_multiline(self._full, self.fontMetrics(), w, self._max)
        if plain != self._full:
            self.setText(_hl(plain, self._query))


def _sub_line(note: dict, query: str, hit=None) -> str:
    """卡片第二行：图片命中给图片片段；有搜索词就给命中的那一段，否则给正文首行。"""
    if hit is not None and getattr(hit, "image_snippet", ""):
        return hit.image_snippet
    body = note.get("body") or ""
    if query:
        toks = [t.lower() for t in query.split() if t]
        for line in body.splitlines():
            ll = line.lower()
            found = ""
            for tok in toks:
                if tok in ll:
                    found = tok
                    break
            if found:
                if len(line) > 64:
                    k = ll.find(found)
                    start = max(0, k - 20)
                    line = ("…" if start else "") + line[start:start + 64] + "…"
                return line
        # 正文没命中：标题命中就照常给正文首行（不用解释），只有标签/分类/译文命中才说明来源
        title_low = (note.get("title") or "").lower()
        if any(tok in title_low for tok in toks):
            return body.splitlines()[0] if body else ""
        for tag in note.get("tags") or []:
            if any(tok in str(tag).lower() for tok in toks):
                return tr(f"标签命中：{tag}", f"hit in tag: {tag}")
        cat = note.get("category") or ""
        if any(tok in cat.lower() for tok in toks):
            return tr(f"分类命中：{cat}", f"hit in {cat}")
        trans = (note.get("translation_text") or "").strip()
        if trans:
            for line in trans.splitlines():
                if any(tok in line.lower() for tok in toks):
                    snippet = line.strip()[:56]
                    return tr(f"译文命中：{snippet}", f"translation: {snippet}")
        if hit is not None and getattr(hit, "field", "") == "tags" and note.get("tags"):
            tag = note.get("tags")[0]
            return tr(f"标签命中：{tag}", f"hit in tag: {tag}")
    return body.splitlines()[0] if body else ""


class TodayCard(QFrame):
    """今天：上半是「该翻的几条」，下半是「今天的一句」。

    以前这里是随机抽 1-3 条 + 换一批：抽完不留痕、下回还是随机，所以没人用。
    现在上半按间隔排期（点「开始」一条条过），下半一天一句、当天不变。
    """

    start_review = Signal()
    open_note = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setStyleSheet(
            f"QFrame#Card {{ background:{COLOR_BG}; border:1px solid {COLOR_HAIRLINE};"
            f" border-radius:{CARD_RADIUS}px; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(8)
        self._title = QLabel("")
        self._title.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_BODY}px; font-weight:600;"
            "background:transparent; border:none;")
        head.addWidget(self._title)
        self._hint = QLabel("")
        self._hint.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        head.addWidget(self._hint)
        head.addStretch(1)
        self._start = QPushButton(tr("开始", "Start"))
        self._start.setObjectName("Ghost")
        self._start.setCursor(Qt.PointingHandCursor)
        self._start.setFixedHeight(28)
        self._start.setStyleSheet(
            f"QPushButton {{ color:{COLOR_PRIMARY}; background:transparent;"
            f" border:1px solid {COLOR_BORDER}; border-radius:{BTN_RADIUS}px;"
            f" padding:2px 14px; font-size:{FONT_SMALL}px; }}"
            f"QPushButton:hover {{ background:{COLOR_PRIMARY_SOFT}; }}")
        self._start.clicked.connect(self.start_review.emit)
        head.addWidget(self._start)
        lay.addLayout(head)

        self._divider = QFrame()
        self._divider.setFixedHeight(1)
        self._divider.setStyleSheet(f"background:{COLOR_HAIRLINE}; border:none;")
        lay.addWidget(self._divider)

        self._line = QPushButton("")
        self._line.setCursor(Qt.PointingHandCursor)
        self._line.setStyleSheet(
            f"QPushButton {{ color:{COLOR_MUTED}; background:transparent;"
            " border:none; text-align:left; padding:2px 0;"
            f" font-size:{FONT_SMALL}px; font-style:italic; }}"
            f"QPushButton:hover {{ color:{COLOR_PRIMARY}; }}")
        self._line.clicked.connect(self._open_line)
        lay.addWidget(self._line)
        self._line_id = 0

    def set_snapshot(self, data: dict):
        n = int(data.get("due_count") or 0)
        pool = int(data.get("pool_count") or 0)
        if n:
            self._title.setText(tr(f"今天要翻 {n} 条", f"{n} to revisit"))
            self._hint.setText(tr("按间隔排的，不是随机抽", "Spaced, not random"))
            self._start.setVisible(True)
        else:
            self._title.setText(tr("今天不用翻", "Nothing today"))
            self._hint.setText(tr(f"排着的还有 {pool} 条", f"{pool} queued") if pool else "")
            self._start.setVisible(False)
        text = (data.get("line_text") or "").strip()
        src = ((data.get("line") or {}).get("title") or "").strip()
        if text:
            body = f"今天的一句：{text}"
            self._line.setText(body + (f"　——《{src}》" if src and src not in text else ""))
            self._line.setToolTip(text)
            self._line_id = int((data.get("line") or {}).get("id") or 0)
            self._line.setVisible(True)
            self._divider.setVisible(True)
        else:
            self._line.setVisible(False)
            self._divider.setVisible(False)

    def _open_line(self):
        if self._line_id:
            self.open_note.emit(self._line_id)


class DoneDot(QPushButton):
    """待办左侧的圆圈：点一下打勾，再点取消。"""

    def __init__(self, done: bool, parent=None):
        super().__init__(parent)
        self._done = done
        self._hover = False
        self.setFixedSize(24, 24)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("取消完成", "Mark not done") if done
                        else tr("标记完成", "Mark done"))
        self.setStyleSheet("QPushButton { background:transparent; border:none; }")

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(3.5, 3.5, 17, 17)
        if self._done:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(COLOR_PRIMARY))
            p.drawEllipse(r)
            pen = QPen(QColor("#FFFFFF"), 1.8)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.drawPolyline(QPolygonF(_check(r.center())))
        else:
            p.setBrush(Qt.NoBrush)
            col = QColor(COLOR_PRIMARY if self._hover else COLOR_BORDER)
            p.setPen(QPen(col, 1.4))
            p.drawEllipse(r)
            if self._hover:
                pen = QPen(QColor(COLOR_PRIMARY), 1.4)
                pen.setCapStyle(Qt.RoundCap)
                pen.setJoinStyle(Qt.RoundJoin)
                p.setPen(pen)
                p.drawPolyline(QPolygonF(_check(r.center())))
        p.end()


def _check(c) -> list[QPointF]:
    return [c + QPointF(-3.4, 0.6), c + QPointF(-0.8, 3.2), c + QPointF(3.8, -2.6)]


class NoteCard(QFrame):
    open_requested = Signal(int)
    edit_requested = Signal(int)
    done_toggled = Signal(int, bool)

    def __init__(self, note: dict, show_thumb: bool, index: int = 1,
                 query: str = "", hit=None, parent=None):
        super().__init__(parent)
        self.note = note
        self.setObjectName("Card")
        self.setProperty("pressable", True)
        self.setMinimumHeight(86)
        self.setCursor(Qt.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(12)

        lay.addWidget(IndexLabel(index), 0, Qt.AlignVCenter)
        sep = hairline(horizontal=False)
        sep.setFixedHeight(40)
        lay.addWidget(sep, 0, Qt.AlignVCenter)

        mid = QVBoxLayout()
        mid.setSpacing(8)
        body = note.get("body") or ""
        title = note.get("title") or (body[:20] + ("…" if len(body) > 20 else "") or tr("无标题", "Untitled"))
        toks = [t.lower() for t in (query or "").split() if t]
        if toks and any(tok in title.lower() for tok in toks):
            t = HitTitle(title, query, max_lines=2)
        else:
            t = ElidedLabel(title, max_lines=2)
        t.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_BODY}px; font-weight:600;"
            "background:transparent; border:none;")
        sub = _sub_line(note, query, hit)
        if len(sub) > 60 and not query:
            sub = sub[:60] + "…"
        b = QLabel()
        b.setTextFormat(Qt.RichText)
        b.setText(_hl(sub, query) or tr("（无正文）", "(no text)"))
        b.setWordWrap(False)
        b.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")

        meta = QHBoxLayout()
        meta.setSpacing(8)
        d = QLabel(format_when(note.get("created_at", "")))
        d.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        meta.addWidget(d)
        if query and hit is not None:
            if getattr(hit, "fuzzy", False):
                meta.addWidget(StatusTag(tr("≈ 模糊", "≈ fuzzy"), "accent"))
            for lab in (getattr(hit, "image_labels", None) or [])[:3]:
                tone = "accent" if lab in ("图中文字", "图表", "表格", "公式") else "neutral"
                meta.addWidget(StatusTag(str(lab), tone))
        if note.get("due"):
            if note.get("todo_done"):
                meta.addWidget(StatusTag(tr("已完成", "Done"), "accent"))
            else:
                meta.addWidget(StatusTag(
                    tr("到期 ", "Due ") + dates.due_label(note["due"]),
                    dates.due_tone(note["due"])))
        for tag in note.get("tags", []):
            meta.addWidget(StatusTag(tag))
        if note.get("spark"):
            meta.addWidget(StatusTag(tr("灵光一现", "Spark"), "accent"))
        if note.get("needs_review"):
            meta.addWidget(StatusTag(tr("待核对", "Needs review"), "danger"))
        meta.addStretch(1)

        mid.addWidget(t)
        mid.addWidget(b)
        mid.addLayout(meta)
        lay.addLayout(mid, 1)

        if note.get("due"):
            dot = DoneDot(bool(note.get("todo_done")))
            dot.clicked.connect(
                lambda _=False: self.done_toggled.emit(
                    self.note["id"], not bool(self.note.get("todo_done"))))
            lay.addWidget(dot, 0, Qt.AlignVCenter)

        if show_thumb and note.get("image_path"):
            thumb = RoundedImage(note["image_path"], radius=12, fixed=72)
            lay.addWidget(thumb, 0, Qt.AlignVCenter)

    def enterEvent(self, e):
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, e):
        """悬停时在左边缘亮一条 2px 青色刻线：比整卡高亮更克制，也更像面板指示。"""
        super().paintEvent(e)
        if not getattr(self, "_hover", False):
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, False)
        p.fillRect(QRect(0, 0, 2, self.height()), QColor(COLOR_PRIMARY))
        p.fillRect(QRect(2, 0, 1, self.height()), QColor(COLOR_ACCENT_LINE))
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.open_requested.emit(self.note["id"])
        super().mousePressEvent(e)

    def contextMenuEvent(self, e):
        """右键 → 二级操作中心：编辑与查看 / 复制。"""
        title = (self.note.get("title") or self.note.get("body") or "").strip().splitlines()
        subtitle = title[0][:42] if title else tr("无标题笔记", "Untitled note")
        dlg = ActionHubDialog(tr("笔记操作", "Note actions"), subtitle, parent=self.window())
        dlg.add_section(tr("编辑与查看", "Edit & view"), [
            {"key": "edit", "title": tr("快速编辑", "Quick edit"), "badge": tr("就地改", "Inline"),
             "subtitle": tr("直接弹小窗改标题、正文和标签，不用进详情页",
                            "Edit title, body and tags in a small popup without leaving the list")},
            {"key": "open", "title": tr("打开笔记详情", "Open note"), "badge": tr("详情", "Detail"),
             "subtitle": tr("看完整内容、译文、原图、导出和更多操作",
                            "See full content, translation, image, export and more")},
        ])
        dlg.add_section(tr("其他", "Other"), [
            {"key": "copy", "title": tr("复制全文", "Copy text"), "badge": tr("剪贴板", "Clipboard"),
             "subtitle": tr("把正文整段复制到剪贴板", "Copy the whole body to the clipboard")},
        ])
        dlg.finalize(footer_hint=tr("选中后马上执行对应操作。", "The chosen action runs immediately."))
        if dlg.exec() != QDialog.Accepted or not dlg.picked:
            return
        if dlg.picked == "edit":
            self.edit_requested.emit(self.note["id"])
        elif dlg.picked == "open":
            self.open_requested.emit(self.note["id"])
        elif dlg.picked == "copy":
            text = (self.note.get("body") or self.note.get("title") or "").strip()
            QGuiApplication.clipboard().setText(text)
            Toast.show_message(self.window(),
                               tr("全文已复制", "Copied") if text
                               else tr("这条是空的", "Nothing to copy"))


class LibraryListPage(QWidget):
    open_note = Signal(int)
    edit_note = Signal(int)
    open_flashcards = Signal()
    start_review = Signal()

    def __init__(self, db, settings: dict | None = None, parent=None):
        super().__init__(parent)
        self._db = db
        self._settings = settings or {}
        self._show_thumb = self._settings.get("show_thumbnails", True)
        self._active_view = VIEW_ALL
        self._active_tag = ""
        self._scope = ("title", "body", "tags", "image")
        self._query = ""
        self._notes: list[dict] = []
        self._hits: dict[int, object] = {}
        self._today: dict = {}
        self._chips: dict[tuple[str, str], QPushButton] = {}
        self._scope_actions: dict[str, object] = {}
        self._pending: list[dict] = []
        self._rendered = 0
        self._build()
        self.reload()

    # ---------- 列表分批渲染 ----------
    def _render_more(self, count: int | None = None):
        """一次只建一批卡片（默认 BATCH），滚到底再建下一批。"""
        pending = getattr(self, "_pending", [])
        start = self._rendered
        chunk = pending[start:start + (count or BATCH)]
        for offset, n in enumerate(chunk):
            hit = self._hits.get(int(n.get("id") or 0))
            card = NoteCard(n, self._show_thumb, start + offset + 1, self._query, hit)
            card.open_requested.connect(self.open_note.emit)
            card.edit_requested.connect(self.edit_note.emit)
            card.done_toggled.connect(self._on_done_toggled)
            self._list.addWidget(card)
        self._rendered = start + len(chunk)

    def _fill_first_batch(self):
        """首屏先只建 FIRST_BATCH 张把画面顶出来，剩下的一次补齐到 BATCH。

        建卡片是纯 CPU 活：一口气建 24 张要两三百毫秒，期间切页动画只能干等。
        先给 8 张，用户立刻看到内容，剩下的在下一轮事件循环里悄悄补上。
        """
        target = min(BATCH, len(getattr(self, "_pending", [])))
        while self._rendered < target:
            before = self._rendered
            self._render_more(target - before)
            if self._rendered == before:
                break

    def _cards_in_list(self) -> list:
        out = []
        for i in range(self._list.count()):
            w = self._list.itemAt(i).widget()
            if w is not None:
                out.append(w)
        return out

    def _maybe_load_more(self, value: int):
        if self._rendered >= len(getattr(self, "_pending", [])):
            return
        bar = self._scroll.verticalScrollBar()
        if bar.maximum() - value < bar.pageStep() * 2:   # 提前两屏就开始补
            self._render_more()

    def set_show_thumb(self, v: bool):
        self._show_thumb = v
        self.reload()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        srow = QHBoxLayout()
        srow.setContentsMargins(PAGE_PAD, SPACE_M, PAGE_PAD, 0)
        self._search = QLineEdit()
        self._search.setObjectName("Search")
        self._search.setPlaceholderText(
            tr("搜索标题、正文、标签、图片信息（OCR/图表/表格/公式）…",
               "Search title, text, tags, image info…"))
        self._search.setClearButtonEnabled(True)
        self._search.addAction(
            icons.render_icon(icons.SEARCH, 16, COLOR_MUTED),
            QLineEdit.LeadingPosition)
        self._search.textChanged.connect(self._on_search)
        # 输入防抖：每敲一个字就整页重建会明显卡顿，等 180ms 再查
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(180)
        self._search_timer.timeout.connect(self._apply_search)
        srow.addWidget(self._search)

        # 筛选（搜索范围 / 视图 / 标签）统一收进一个二级弹窗入口
        self._filter_btn = QPushButton(tr("筛选 ▾", "Filter ▾"))
        self._filter_btn.setObjectName("Ghost")
        self._filter_btn.setCursor(Qt.PointingHandCursor)
        self._filter_btn.setMinimumHeight(40)
        self._filter_btn.setMinimumWidth(92)
        self._filter_btn.setToolTip(tr(
            "打开筛选中心：搜索范围 / 视图 / 标签；标签上右键还能设「进复习 / 每日一句」规则",
            "Open the filter hub: scope, view, tags; right-click a tag to set review / daily-line rules"))
        self._filter_btn.clicked.connect(self._open_filter_dialog)
        srow.addWidget(self._filter_btn)

        self._card_entry = QPushButton("")
        self._card_entry.setObjectName("Soft")
        self._card_entry.setCursor(Qt.PointingHandCursor)
        self._card_entry.setMinimumHeight(40)
        self._card_entry.setVisible(False)
        self._card_entry.clicked.connect(self.open_flashcards.emit)
        srow.addWidget(self._card_entry)
        root.addLayout(srow)
        # 旧版平铺的视图 / 标签圆片区不再显示；保留空容器变量兼容外部引用。
        self._chips = {}
        self._chips_scroll = QWidget()
        self._chips_scroll.hide()

        # 搜索/视图/标签筛选进行中时，明确显示条件并提供一键清除。
        self._filter_bar = QFrame()
        self._filter_bar.setObjectName("FilterBar")
        self._filter_bar.setStyleSheet(
            f"QFrame#FilterBar {{ background:{COLOR_PRIMARY_SOFT};"
            f" border:1px solid {COLOR_BORDER}; border-radius:{CARD_RADIUS}px; }}")
        fb = QHBoxLayout(self._filter_bar)
        fb.setContentsMargins(12, 6, 8, 6)
        fb.setSpacing(8)
        self._filter_label = QLabel("")
        self._filter_label.setStyleSheet(
            f"color:{COLOR_TEXT}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        self._filter_clear = QPushButton(tr("清除筛选", "Clear filters"))
        self._filter_clear.setCursor(Qt.PointingHandCursor)
        self._filter_clear.setFixedHeight(26)
        self._filter_clear.setStyleSheet(
            f"QPushButton {{ color:{COLOR_PRIMARY}; background:transparent;"
            f"border:none; font-size:{FONT_SMALL}px; font-weight:600; padding:0 6px; }}"
            f"QPushButton:hover {{ text-decoration:underline; }}")
        self._filter_clear.clicked.connect(self._clear_filters)
        fb.addWidget(self._filter_label, 1)
        fb.addWidget(self._filter_clear)
        bar_wrap = QWidget()
        bar_lay = QVBoxLayout(bar_wrap)
        bar_lay.setContentsMargins(PAGE_PAD, 0, PAGE_PAD, SPACE_S)
        bar_lay.addWidget(self._filter_bar)
        self._filter_wrap = bar_wrap
        self._filter_wrap.hide()
        root.addWidget(self._filter_wrap)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        c = QWidget()
        content = QVBoxLayout(c)
        content.setContentsMargins(PAGE_PAD, 0, PAGE_PAD, PAGE_PAD)
        content.setSpacing(12)
        self._review = TodayCard()
        self._review.open_note.connect(self.open_note.emit)
        self._review.start_review.connect(self.start_review.emit)
        self._review.setVisible(False)
        content.addWidget(self._review)
        self._list = QVBoxLayout()
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(12)
        content.addLayout(self._list)
        content.addStretch(1)

        self._empty = EmptyState(
            icons.SHELF_LINE,
            tr("还没有笔记。截图识字，或去工坊整理一篇吧。",
               "No notes yet. Capture some text, or finish one in the workshop."))
        content.addWidget(self._empty)
        self._noresult = EmptyState(
            icons.SEARCH,
            tr("没有找到匹配的笔记。", "No matching notes."))
        content.addWidget(self._noresult)
        self._error = ErrorState(
            tr("笔记库暂时打不开", "Couldn't open the library"),
            tr("可能是数据库被占用或损坏，请重试；若反复出现可重启软件。",
               "The database may be busy or damaged. Retry, or restart the app if it keeps happening."),
            retry_text=tr("重试", "Retry"))
        self._error.retry.connect(self.reload)
        content.addWidget(self._error)
        content.addStretch(1)
        self._scroll.setWidget(c)
        self._scroll.verticalScrollBar().valueChanged.connect(self._maybe_load_more)
        root.addWidget(self._scroll, 1)
        self._empty.hide()
        self._noresult.hide()
        self._error.hide()

    # ---------- 视图 / 标签圆片 ----------
    def _chip_key_now(self):
        try:
            n_todo = self._db.count_todo()
            n_review = self._db.count_pending_review()
            tags = tuple(self._db.list_tags() + ["灵光一现"])
        except Exception:
            n_todo = n_review = 0
            tags = ("灵光一现",)
        return (tags, n_todo, n_review)

    def _build_chips(self):
        """旧版顶部的视图/标签圆片行已收进「筛选」弹窗；这里只刷新筛选入口文案与计数。"""
        self._refresh_filter_button()

    def _active_filter_count(self) -> int:
        default_scope = ("title", "body", "tags", "image")
        n = 0
        if tuple(self._scope) != default_scope:
            n += 1
        if self._active_view != VIEW_ALL:
            n += 1
        if self._active_tag:
            n += 1
        return n

    def _refresh_filter_button(self):
        btn = getattr(self, "_filter_btn", None)
        if btn is None:
            return
        n = self._active_filter_count()
        if n:
            btn.setText(tr(f"筛选 · {n} 项 ▾", f"Filter · {n} ▾"))
            btn.setStyleSheet(
                f"QPushButton {{ color:{COLOR_PRIMARY}; border:1px solid {COLOR_PRIMARY};"
                f" background:{COLOR_PRIMARY_SOFT}; border-radius:{BTN_RADIUS}px;"
                f" padding:0 12px; font-weight:600; }}")
        else:
            btn.setText(tr("筛选 ▾", "Filter ▾"))
            btn.setStyleSheet("")

    def _open_filter_dialog(self):
        """「筛选」→ 二级筛选中心：视图（单选）/ 搜索范围（多选）/ 标签（单选，右键设规则）。"""
        try:
            n_todo = self._db.count_todo()
            n_review = self._db.count_pending_review()
            raw_tags = list(self._db.list_tags() or [])
        except Exception:
            n_todo = n_review = 0
            raw_tags = []
        tags: list[str] = []
        for t in raw_tags + ["灵光一现"]:
            if t and t not in tags:
                tags.append(t)

        view_opts = [("view:all", tr("全部", "All"))]
        for v in VIEW_ORDER:
            if v == VIEW_ALL:
                continue
            view_opts.append((f"view:{v}", _view_label(v, n_todo, n_review)))
        scope_opts = [
            ("scope:title", tr("标题", "Title")),
            ("scope:body", tr("正文", "Body")),
            ("scope:tags", tr("标签", "Tags")),
            ("scope:image", tr("图片信息", "Image info")),
        ]
        tag_opts = [("tag:", tr("全部标签", "All tags"))]
        for t in tags:
            label = tr("灵光一现", "Spark") if t == "灵光一现" else t
            tag_opts.append((f"tag:{t}", label))

        selected = {f"scope:{s}" for s in self._scope}
        selected.add(f"view:{self._active_view}")
        selected.add(f"tag:{self._active_tag}" if self._active_tag else "tag:")
        defaults = {"scope:title", "scope:body", "scope:tags", "scope:image",
                    "view:all", "tag:"}
        dlg = HubToggleDialog(
            tr("筛选笔记", "Filter notes"),
            tr("搜索范围可多选；视图与标签各单选，点「应用筛选」一次生效。标签胶囊上右键可设「进复习 / 每日一句」规则。",
               "Pick search scopes; one view and one tag. Right-click a tag chip to set review / daily-line rules."),
            [
                (tr("视图（单选）", "View (single)"), view_opts),
                (tr("搜索范围（可多选）", "Search scope (multi)"), scope_opts),
                (tr("标签（单选）", "Tag (single)"), tag_opts),
            ],
            selected=selected, defaults=defaults, parent=self.window(),
        )
        # 标签胶囊右键：保留原来的「进复习 / 每日一句 / 都不进」规则设置入口
        for key, btn in getattr(dlg, "_buttons", {}).items():
            if key.startswith("tag:") and key != "tag:":
                tag = key.split(":", 1)[1]
                btn.setContextMenuPolicy(Qt.CustomContextMenu)
                btn.customContextMenuRequested.connect(
                    lambda pos, t=tag, b=btn: self._tag_rule_menu(t, b.mapToGlobal(pos)))
        if dlg.exec() != QDialog.Accepted:
            return
        keys = dlg.selected_keys()
        picked_scopes = {k.split(":", 1)[1] for k in keys if k.startswith("scope:")}
        scopes = tuple(s for s in ("title", "body", "tags", "image") if s in picked_scopes)
        if not scopes:
            scopes = ("title", "body", "tags", "image")
        view_pick = next((k.split(":", 1)[1] for k in keys if k.startswith("view:")), VIEW_ALL)
        if view_pick not in VIEW_ORDER:
            view_pick = VIEW_ALL
        tag_pick = next((k.split(":", 1)[1] for k in keys if k.startswith("tag:")), "")
        changed = (scopes != tuple(self._scope) or view_pick != self._active_view
                   or tag_pick != self._active_tag)
        self._scope = scopes
        self._active_view = view_pick
        self._active_tag = tag_pick
        self._refresh_filter_button()
        if not changed:
            return
        self._refresh_today()
        self._scroll.verticalScrollBar().setValue(0)
        self.reload(preserve_scroll=False)

    def _tag_rule_menu(self, tag: str, at):
        """标签右键：这个标签算「要记住」还是「只想看一眼」。

        用户自己加的标签不用改代码，在这里划一次就写进 settings，之后全类生效。
        """
        if self._db is None:
            return
        s = self._db.get_settings()
        rt = [t for t in (s.get("review_tags") or [])]
        lt = [t for t in (s.get("line_tags") or [])]
        m = QMenu(self)
        a1 = m.addAction(tr("这个标签进复习", "Review this tag"))
        a1.setCheckable(True)
        a1.setChecked(tag in rt)
        a2 = m.addAction(tr("这个标签当一句", "Use as daily line"))
        a2.setCheckable(True)
        a2.setChecked(tag in lt)
        m.addSeparator()
        a3 = m.addAction(tr("都不进", "Neither"))
        act = m.exec(at)
        if act is None:
            return
        if act is a1:
            self._apply_tag_rule(tag, "review", a1.isChecked())
        elif act is a2:
            self._apply_tag_rule(tag, "line", a2.isChecked())
        elif act is a3:
            self._apply_tag_rule(tag, "none", True)

    def _apply_tag_rule(self, tag: str, kind: str, on: bool):
        """把标签划进某一边（或都不进），写进 settings。"""
        if self._db is None:
            return
        s = self._db.get_settings()
        rt = [t for t in (s.get("review_tags") or [])]
        lt = [t for t in (s.get("line_tags") or [])]
        if kind == "review":
            rt = [t for t in rt if t != tag]
            lt = [t for t in lt if t != tag]
            if on:
                rt.append(tag)
        elif kind == "line":
            rt = [t for t in rt if t != tag]
            lt = [t for t in lt if t != tag]
            if on:
                lt.append(tag)
        else:
            rt = [t for t in rt if t != tag]
            lt = [t for t in lt if t != tag]
        self._db.save_settings({"review_tags": rt, "line_tags": lt})
        self._refresh_today()
        self._update_review()

    def _set_view(self, view: str):
        self._active_view = view
        self._refresh_filter_button()
        self._refresh_today()
        self._scroll.verticalScrollBar().setValue(0)
        self._render()

    def _set_tag(self, tag: str):
        self._active_tag = "" if tag == self._active_tag else tag
        self._refresh_filter_button()
        self._refresh_today()
        self._scroll.verticalScrollBar().setValue(0)
        self._render()

    def _on_scope_changed(self, _checked: bool = False):
        """兼容旧接口：现在搜索范围在筛选弹窗里统一应用。"""
        return

    def _on_search(self, text):
        self._query = text.strip()
        self._search_timer.start()

    def _apply_search(self):
        self.reload(preserve_scroll=False)

    def _clear_filters(self):
        self._search.blockSignals(True)
        self._search.clear()
        self._search.blockSignals(False)
        self._search_timer.stop()
        self._query = ""
        self._scope = ("title", "body", "tags", "image")
        self._active_view = VIEW_ALL
        self._active_tag = ""
        self.reload(preserve_scroll=False)

    def _update_filter_bar(self):
        parts = []
        if self._query:
            parts.append(tr(f"搜索「{self._query}」", f"Search “{self._query}”"))
        default_scope = ("title", "body", "tags", "image")
        if tuple(self._scope) != default_scope:
            names = {"title": tr("标题", "Title"), "body": tr("正文", "Body"),
                     "tags": tr("标签", "Tags"), "image": tr("图片信息", "Image info")}
            parts.append(tr("范围：", "Scope: ") + " / ".join(names.get(s, s) for s in self._scope))
        if self._active_view != VIEW_ALL:
            parts.append(tr(f"视图「{_view_label(self._active_view)}」",
                            f"View “{_view_label(self._active_view)}”"))
        if self._active_tag:
            parts.append(tr(f"标签「{self._active_tag}」", f"Tag “{self._active_tag}”"))
        if parts:
            self._filter_label.setText(
                tr("当前筛选：", "Filtered by: ") + " · ".join(parts))
            self._filter_wrap.show()
        else:
            self._filter_wrap.hide()

    # ---------- 数据 ----------
    def reload(self, preserve_scroll: bool = True):
        old_scroll = self._scroll.verticalScrollBar().value() if preserve_scroll else 0
        try:
            if self._query:
                hits = self._db.search_hits(self._query, fields=self._scope)
                self._hits = {int(h.note.get("id") or 0): h for h in hits}
                self._notes = [h.note for h in hits]
            else:
                self._hits = {}
                self._notes = self._db.list_notes()
        except Exception:
            self._render_error()
            return
        self._build_chips()
        self._refresh_card_entry()
        self._refresh_today()
        self._render()
        if preserve_scroll:
            QTimer.singleShot(0, lambda: self._restore_scroll(old_scroll))

    def _restore_scroll(self, value: int):
        try:
            bar = self._scroll.verticalScrollBar()
            bar.setValue(min(value, bar.maximum()))
        except RuntimeError:
            pass

    def _refresh_card_entry(self):
        try:
            total = self._db.count_flashcards()
            due = len(self._db.due_flashcards())
        except Exception:
            total = due = 0
        self._card_entry.setVisible(total > 0)
        if total > 0:
            self._card_entry.setText(
                tf("闪卡复习 · {n}", "Flashcards · {n}", n=due) if due
                else tr("闪卡复习", "Flashcards"))

    def _on_done_toggled(self, note_id: int, done: bool):
        """打勾/取消：写库 → 重新算视图 → 保住滚动位置。"""
        try:
            self._db.set_todo_done(note_id, done)
        except Exception:
            return
        bar = self._scroll.verticalScrollBar()
        keep = bar.value()
        self._build_chips()
        self.reload(preserve_scroll=False)
        QTimer.singleShot(0, lambda: self._restore_scroll(keep))

    # ---------- 筛选 ----------
    def _matches_view(self, n: dict) -> bool:
        view = self._active_view
        if view == VIEW_ALL:
            return True
        if view == VIEW_TODO:
            return bool(n.get("due")) and not n.get("todo_done")
        if view == VIEW_REVIEW:
            return bool(n.get("needs_review"))
        if view == VIEW_TODAY:
            created = (n.get("created_at") or "")[:10]
            if created == date.today().strftime("%Y-%m-%d"):
                return True
            gap = dates.due_gap(n.get("due"))
            return gap is not None and gap <= 0 and not n.get("todo_done")
        return True

    def _matches_tag(self, n: dict) -> bool:
        if not self._active_tag:
            return True
        if self._active_tag == "灵光一现":
            return bool(n.get("spark"))
        return self._active_tag in (n.get("tags") or [])

    def _sorted(self, notes: list[dict]) -> list[dict]:
        if self._active_view == VIEW_TODO:
            # 待办按到期日排，今天/过期的顶在最上面
            return sorted(
                notes,
                key=lambda n: (dates.due_gap(n.get("due")) is None,
                               dates.due_gap(n.get("due")) or 0))
        return notes

    def _visible(self) -> list[dict]:
        return self._sorted([n for n in self._notes
                             if self._matches_view(n) and self._matches_tag(n)])

    # ---------- 今天（复习 + 一句） ----------
    def _refresh_today(self):
        try:
            self._today = review_mod.snapshot(self._db) if self._db is not None else {}
        except Exception:  # noqa: BLE001
            self._today = {}

    def _update_review(self):
        # 只在「全部」且没搜索时出现：切到到期/今天还要看回顾是噪声
        show = bool(self._today) and not self._query and self._active_view == VIEW_ALL
        if not show:
            self._review.setVisible(False)
            return
        has = (self._today.get("due_count") or self._today.get("line_text"))
        self._review.setVisible(bool(has))
        if has:
            self._review.set_snapshot(self._today)

    def _render_error(self):
        while self._list.count():
            it = self._list.takeAt(0)
            w = it.widget()
            if w:
                w.hide()
                w.deleteLater()
        self._review.hide()
        self._empty.hide()
        self._noresult.hide()
        self._filter_wrap.hide()
        self._error.show()

    def _empty_text(self) -> str:
        v = self._active_view
        if v == VIEW_TODO:
            return tr("没有要办的事。\n在笔记里写下「明天」「下周三」，这里会自动排上。",
                      "Nothing scheduled.\nWrite “tomorrow” or “next Wed” in a note and it lands here.")
        if v == VIEW_TODAY:
            return tr("今天还没有要处理的。\n今天新存的、和已经到期的会出现在这里。",
                      "Nothing for today yet.\nNew notes and due items show up here.")
        if v == VIEW_REVIEW:
            return tr("没有待核对的笔记。", "No notes need review.")
        if self._active_tag:
            return tr(f"「{self._active_tag}」标签下还没有笔记。",
                      f"No notes under “{self._active_tag}” yet.")
        return tr("没有符合条件的笔记。", "No matching notes.")

    def _render(self):
        while self._list.count():
            it = self._list.takeAt(0)
            w = it.widget()
            if w:
                w.hide()
                w.deleteLater()
        self._error.hide()
        self._update_filter_bar()
        self._update_review()
        notes = self._visible()
        self._pending = notes
        self._rendered = 0
        self._render_more(FIRST_BATCH)
        # 剩下的补齐放到入场动画之后，别跟淡入抢主线程
        QTimer.singleShot(220, self._fill_first_batch)
        # 首屏卡片依次浮上来（只做前几张）。整页正在淡入时不叠这一层，
        # 否则两层透明度相乘，内容看着"灰"。
        if self.graphicsEffect() is None:
            motion.stagger_cards(self._cards_in_list(), limit=10, step=16)
        has_query = bool(self._query)
        has_filter = self._active_view != VIEW_ALL or bool(self._active_tag)
        if notes:
            self._empty.hide()
            self._noresult.hide()
        elif has_query:
            self._noresult.set_text(tr(
                f"没有符合条件的笔记。\n没有找到与「{self._query}」匹配的内容，换个关键词试试。",
                f"No matching notes.\nNothing matches “{self._query}”. Try another keyword."))
            self._empty.hide()
            self._noresult.show()
        elif has_filter:
            self._noresult.set_text(self._empty_text())
            self._empty.hide()
            self._noresult.show()
        else:
            self._empty.show()
            self._noresult.hide()

