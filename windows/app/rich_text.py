"""记笔记正文的富文本样式持久化。

纯文本 body 仍是唯一正文来源（搜索、导出、同步都用它）；高亮 / 彩色字 / 字号 / 字体等
样式额外存一份 ``meta["rich_html"]``。载入时只有当 HTML 的纯文本和 body 完全一致才恢复，
避免另一端同步改了正文后误套旧样式。
"""
from __future__ import annotations

from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QTextEdit


def _norm(text: str | None) -> str:
    return (text or "").replace("\r\n", "\n").replace("\r", "\n")


def load_body(edit: QTextEdit, body: str | None, meta: dict | None = None) -> bool:
    """把正文装进 QTextEdit；有匹配的 rich_html 就恢复样式并返回 True。"""
    text = body or ""
    html = (meta or {}).get("rich_html") or ""
    if html:
        doc = QTextDocument()
        doc.setHtml(html)
        if _norm(doc.toPlainText()) == _norm(text):
            edit.setHtml(html)
            return True
    edit.setPlainText(text)
    return False


def dump_html(edit: QTextEdit) -> str:
    return edit.toHtml()