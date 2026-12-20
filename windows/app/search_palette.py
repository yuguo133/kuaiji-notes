"""搜索面板：一个输入框，下面几行结果，回车打开。

为什么要单独一块面板，而不是把库里那个搜索框做大：
找东西的时候，人还停在别的页上（正在看详情、正在改字），要的是「随手一问」，
不是先回笔记库、再点搜索框。所以这块面板是浮起来的，关掉就回到原来的页面。

约定：
- 直接打关键词，标题 / 正文 / 标签 / 图片信息（OCR/图表/表格/公式）都搜，支持模糊匹配；
- `#标签` 过滤（可以跟关键词一起，如 `#科研 干涉`）；
- ↑↓ 选、回车打开、Esc 关；
- 输入框为空时先摆最近几条，让「找刚才那条」也只要两次击键。
"""
from __future__ import annotations

import html
import re

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QVBoxLayout, QWidget,
)

from .config import (
    COLOR_CARD, COLOR_HAIRLINE, COLOR_INPUT_BG, COLOR_MUTED, COLOR_PRIMARY,
    COLOR_PRIMARY_SOFT, COLOR_TEXT, COLOR_TEXT_BODY, COLOR_BG,
    FONT_BODY, FONT_SMALL, CARD_RADIUS,
)
from .i18n import tr

MAX_ROWS = 8
SNIPPET_PAD = 18


def _query_tokens(keyword: str) -> list[str]:
    seen, out = set(), []
    for t in (keyword or "").split():
        k = t.lower()
        if k and k not in seen:
            seen.add(k)
            out.append(t)
    return sorted(out, key=len, reverse=True)


def parse_query(text: str) -> tuple[str, list[str]]:
    """把 `#科研 干涉 #2026` 拆成 ("干涉", ["科研", "2026"])。"""
    tags, words = [], []
    for token in re.split(r"\s+", (text or "").strip()):
        if not token:
            continue
        if token.startswith("#") and len(token) > 1:
            tags.append(token[1:])
        else:
            words.append(token)
    return " ".join(words), tags


def snippet_of(note: dict, keyword: str, width: int = SNIPPET_PAD, hit=None) -> str:
    """结果第二行：命中图片信息先给图片片段；否则给正文命中处上下文或开头。"""
    if hit is not None and getattr(hit, "image_snippet", ""):
        return hit.image_snippet
    body = (note.get("body") or "").strip().replace("\n", " ")
    if not body:
        return ""
    low = body.lower()
    best_at, best_tok = -1, ""
    for tok in _query_tokens(keyword):
        at = low.find(tok.lower())
        if at >= 0 and (best_at < 0 or at < best_at):
            best_at, best_tok = at, tok
    if best_at >= 0:
        start = max(0, best_at - width)
        end = min(len(body), best_at + len(best_tok) + width)
        return ("…" if start > 0 else "") + body[start:end] + (
            "…" if end < len(body) else "")
    trans = (note.get("translation_text") or "").strip().replace("\n", " ")
    if trans and keyword:
        tl = trans.lower()
        for tok in _query_tokens(keyword):
            at = tl.find(tok.lower())
            if at >= 0:
                start = max(0, at - width)
                end = min(len(trans), at + len(tok) + width)
                return tr("译文：", "Translation: ") + (
                    ("…" if start > 0 else "") + trans[start:end]
                    + ("…" if end < len(trans) else ""))
    return body[: width * 2] + ("…" if len(body) > width * 2 else "")


def highlight(text: str, keyword: str) -> str:
    """把关键词包成主色（先转义，避免正文里的 < > 被当成标签）；支持多个词。"""
    raw = text or ""
    toks = _query_tokens(keyword)
    if not toks:
        return html.escape(raw)
    # 加粗在这套字体上几乎看不出来（YaHei 的 700 和 400 只差 1px），
    # 所以命中处直接用主色点出来：扫一眼就能定位，比压粗可靠。
    style = f"color:{COLOR_PRIMARY}; font-weight:700;"
    pat = re.compile("|".join(re.escape(t) for t in toks), re.IGNORECASE)
    out, last = [], 0
    for m in pat.finditer(raw):
        out.append(html.escape(raw[last:m.start()]))
        out.append(f'<span style="{style}">{html.escape(m.group(0))}</span>')
        last = m.end()
    out.append(html.escape(raw[last:]))
    return "".join(out)


class _Row(QWidget):
    """一条结果：标题 + 一行上下文（或图片命中片段）。"""

    def __init__(self, note: dict, keyword: str, hit=None, parent=None):
        super().__init__(parent)
        self.note_id = int(note.get("id") or 0)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(3)

        title = (note.get("title") or "").strip()
        if not title:
            body = (note.get("body") or "").strip()
            title = body.splitlines()[0][:40] if body else tr("无标题", "Untitled")
        title_html = highlight(title, keyword)
        if hit is not None and getattr(hit, "fuzzy", False):
            title_html += (
                f'<span style="color:{COLOR_MUTED}; font-size:{FONT_SMALL - 1}px;">'
                f'　{html.escape(tr("≈ 模糊", "≈ fuzzy"))}</span>')
        self._t = QLabel()
        self._t.setTextFormat(Qt.RichText)
        self._t.setText(
            f'<span style="color:{COLOR_TEXT}; font-size:{FONT_BODY}px;">'
            f"{title_html}</span>")
        lay.addWidget(self._t)

        snip = snippet_of(note, keyword, hit=hit)
        tags = note.get("tags") or []
        tail_bits = [f"#{t}" for t in tags[:3]]
        if hit is not None:
            for lab in (getattr(hit, "image_labels", None) or []):
                if len(tail_bits) >= 5:
                    break
                if str(lab) not in tail_bits:
                    tail_bits.append(str(lab))
        tail = " · ".join(tail_bits)
        line = highlight(snip, keyword) if snip else ""
        if tail:
            line = (line + "　" if line else "") + f'<span style="color:{COLOR_MUTED};">{html.escape(tail)}</span>'
        self._s = QLabel()
        self._s.setTextFormat(Qt.RichText)
        self._s.setText(f'<span style="color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;">{line}</span>')
        self._s.setVisible(bool(line))
        lay.addWidget(self._s)


class SearchPalette(QWidget):
    open_note = Signal(int)
    closed = Signal()

    W, H = 660, 452

    def __init__(self, db, parent=None):
        super().__init__(parent)
        self._db = db
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(self.W, self.H)
        self.setWindowTitle(tr("搜索", "Search"))

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self.refresh)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 12)
        root.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(10)
        mark = QLabel("⌕")
        mark.setStyleSheet(f"color:{COLOR_PRIMARY}; font-size:{FONT_BODY + 3}px;"
                           "background:transparent; border:none;")
        head.addWidget(mark)
        self._edit = QLineEdit()
        self._edit.setPlaceholderText(tr(
            "搜标题、正文、标签、图片信息（OCR/图表/表格/公式）…　用 #标签 过滤",
            "Search text, tags, image info… use #tag to filter"))
        self._edit.setFrame(False)
        self._edit.setMinimumHeight(38)
        self._edit.setStyleSheet(
            f"QLineEdit {{ background:transparent; border:none; color:{COLOR_TEXT};"
            f" font-size:{FONT_BODY + 1}px; padding:0;"
            f" selection-background-color:{COLOR_PRIMARY}; }}")
        self._edit.textChanged.connect(lambda _: self._timer.start())
        self._edit.installEventFilter(self)
        head.addWidget(self._edit, 1)
        esc = QLabel("Esc")
        esc.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL - 1}px;"
            f"background:{COLOR_PRIMARY_SOFT}; border-radius:10px; padding:2px 8px;")
        esc.setFixedHeight(20)
        head.addWidget(esc, 0, Qt.AlignVCenter)
        root.addLayout(head)

        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background:{COLOR_HAIRLINE}; border:none;")
        root.addWidget(sep)

        self._list = QListWidget()
        self._list.setFrameShape(QFrame.NoFrame)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._list.setUniformItemSizes(False)
        self._list.setStyleSheet(
            f"QListWidget {{ background:transparent; border:none; outline:none; }}"
            f"QListWidget::item {{ border-radius:{CARD_RADIUS}px; margin:1px 0; }}"
            f"QListWidget::item:selected {{ background:{COLOR_PRIMARY_SOFT}; }}"
            f"QListWidget::item:hover {{ background:{COLOR_INPUT_BG}; }}")
        self._list.itemActivated.connect(lambda _: self._open_current())
        self._list.itemClicked.connect(lambda _: self._open_current())
        root.addWidget(self._list, 1)

        self._foot = QLabel("")
        self._foot.setStyleSheet(f"color:{COLOR_MUTED}; font-size:{FONT_SMALL - 1}px;"
                                 "background:transparent; border:none;")
        root.addWidget(self._foot)

    # ---------- 外壳 ----------
    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setBrush(QColor(COLOR_CARD))
        p.setPen(QPen(QColor(COLOR_HAIRLINE), 1))
        p.drawRoundedRect(r, 12, 12)

    # ---------- 打开 / 关闭 ----------
    def open_center(self, host: QWidget | None = None):
        self._edit.clear()
        self.refresh()                     # 先定高度，再算位置，免得面板先高后矮跳一下
        anchor = host.geometry() if host is not None else None
        if anchor is None or anchor.width() < 200:
            scr = QGuiApplication.primaryScreen().availableGeometry()
            anchor = scr
        x = anchor.center().x() - self.width() // 2
        y = anchor.top() + max(60, int(anchor.height() * 0.18))
        scr = QGuiApplication.screenAt(QPoint(x, y)) or QGuiApplication.primaryScreen()
        geo = scr.availableGeometry()
        x = max(geo.left() + 8, min(x, geo.right() - self.width() - 8))
        y = max(geo.top() + 8, min(y, geo.bottom() - self.height() - 8))
        self.move(int(x), int(y))
        self.show()
        self.raise_()
        self.activateWindow()
        self._edit.setFocus(Qt.OtherFocusReason)

    def closeEvent(self, e):
        super().closeEvent(e)
        self.closed.emit()

    def open_current(self) -> bool:
        item = self._list.currentItem()
        if item is None and self._list.count():
            item = self._list.item(0)
        if item is None:
            return False
        self._open_current()
        return True

    def _open_current(self):
        item = self._list.currentItem() or (self._list.item(0) if self._list.count() else None)
        if item is None:
            return
        note_id = item.data(Qt.UserRole)
        self.hide()
        if note_id:
            self.open_note.emit(int(note_id))

    # ---------- 查询 ----------
    def refresh(self):
        keyword, tags = parse_query(self._edit.text())
        try:
            hits = self._db.search_hits(
                keyword, fields=("title", "body", "tags", "image"))
        except Exception:  # noqa: BLE001
            hits = []
        if tags:
            hits = [h for h in hits
                    if all(t in (h.note.get("tags") or []) for t in tags)]
        hits = hits[:MAX_ROWS]

        self._list.clear()
        for h in hits:
            n = h.note
            row = _Row(n, keyword, h)
            item = QListWidgetItem()
            item.setData(Qt.UserRole, n.get("id"))
            item.setSizeHint(row.sizeHint())
            self._list.addItem(item)
            self._list.setItemWidget(item, row)
        if hits:
            self._list.setCurrentRow(0)
            has_fuzzy = bool(keyword) and any(bool(getattr(h, "fuzzy", False)) for h in hits)
            count = tr(f"{len(hits)} 条" + (" · 含模糊匹配" if has_fuzzy else ""),
                       f"{len(hits)} found" + (" · fuzzy" if has_fuzzy else ""))
            self._foot.setText(count + tr(" · ↑↓ 选 · 回车打开 · Esc 关",
                                          " · ↑↓ · Enter · Esc"))
        else:
            self._foot.setText(tr("没找到。换个词，或者用 #标签 过滤",
                                  "Nothing found — try another word or #tag"))
        self._fit_height(len(hits))

    def _fit_height(self, rows: int):
        """结果少就矮一点，别让一块大面板只装两行。"""
        h = 84 + max(1, min(rows, MAX_ROWS)) * 58 + 40
        self.setFixedHeight(max(210, min(self.H, h)))

    # ---------- 键盘 ----------
    def eventFilter(self, obj, e):
        if obj is self._edit and e.type() == QEvent.KeyPress:
            key = e.key()
            if key == Qt.Key_Escape:
                self.hide()
                return True
            if key in (Qt.Key_Down, Qt.Key_Up) and self._list.count():
                step = 1 if key == Qt.Key_Down else -1
                row = (self._list.currentRow() + step) % self._list.count()
                self._list.setCurrentRow(row)
                self._list.scrollToItem(self._list.item(row))
                return True
            if key in (Qt.Key_Return, Qt.Key_Enter):
                self.open_current()
                return True
        return super().eventFilter(obj, e)