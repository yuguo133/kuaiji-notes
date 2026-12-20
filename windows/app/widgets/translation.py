"""译文显示块：开关默认关，原文在上、译文在下，全程本地离线。

只负责展示与触发翻译；译文持久化通过 persist/clear 回调交给页面，
队列条目等没有落库对象的场景可以不传回调（仅内存展示）。
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QTextEdit, QPushButton,
    QFrame, QCheckBox, QProgressBar, QGraphicsOpacityEffect,
)

from ..config import (
    COLOR_MUTED, COLOR_TEXT, COLOR_DANGER, COLOR_HAIRLINE, COLOR_BG,
    COLOR_PRIMARY, COLOR_SURFACE, CARD_RADIUS, FONT_SMALL,
    system_animations_enabled,
)
from ..db import body_hash
from ..i18n import tr
from ..translate import (
    direction_label, release_models, start_translation,
)
from .common import apply_line_height, StatusTag

_EMPTY = {
    "text": "", "lang": "", "source_hash": "", "status": "none",
}


class TranslationBlock(QWidget):
    """译文开关 + 译文卡片。

    get_source      返回当前原文（原始文本，用于哈希与翻译）
    translation     数据库/条目里已有的译文字段
    persist         保存译文回调 (text, lang, source_hash)
    clear           清空译文回调
    """

    IDLE_RELEASE_MS = 5 * 60 * 1000   # 译文闲置 5 分钟后卸载模型

    def __init__(self, get_source: Callable[[], str],
                 translation: dict | None = None,
                 persist: Callable[[str, str, str], None] | None = None,
                 clear: Callable[[], None] | None = None,
                 parent=None):
        super().__init__(parent)
        self._get_source = get_source
        self._persist = persist
        self._clear = clear
        self._t = self._normalize(translation)
        self._worker = None
        self._pending_hash = ""
        self._gen = 0
        self._pending_gen = 0
        self._deleted = False
        self._release_pending = False
        self._idle_timer = QTimer(self)
        self._idle_timer.setSingleShot(True)
        self._idle_timer.timeout.connect(self._on_idle_timeout)
        self._build()

    @staticmethod
    def _normalize(t: dict | None) -> dict:
        t = dict(t or {})
        return {
            "text": t.get("translation_text") or "",
            "lang": t.get("translation_lang") or "",
            "source_hash": t.get("translation_source_hash") or "",
            "status": t.get("translation_status") or "none",
        }

    # ---------- UI ----------
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        head = QHBoxLayout()
        head.setContentsMargins(12, 0, 12, 0)
        head.setSpacing(8)
        self._switch = QCheckBox(tr("译文显示", "Show translation"))
        self._switch.setCursor(Qt.PointingHandCursor)
        self._switch.toggled.connect(self._on_toggled)
        head.addWidget(self._switch)
        head.addStretch(1)
        self._dir_tag = StatusTag("", "accent")
        self._dir_tag.hide()
        head.addWidget(self._dir_tag)
        root.addLayout(head)

        self._card = QFrame()
        self._card.setObjectName("Card")
        self._card.setStyleSheet(
            f"QFrame#Card {{ background:{COLOR_BG}; border:1px solid {COLOR_HAIRLINE};"
            f" border-radius:{CARD_RADIUS}px; }}")
        self._card.hide()
        v = QVBoxLayout(self._card)
        v.setContentsMargins(16, 12, 16, 12)
        v.setSpacing(8)

        self._status = QLabel("")
        self._status.setWordWrap(True)
        self._status.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        self._status.hide()

        # 等待期的过渡：3px 不确定进度条，Qt 自己跑动画，零额外开销
        self._busy = QProgressBar()
        self._busy.setRange(0, 0)
        self._busy.setTextVisible(False)
        self._busy.setFixedHeight(3)
        self._busy.setStyleSheet(
            f"QProgressBar {{ background:{COLOR_SURFACE}; border:none;"
            " border-radius:2px; }}"
            f"QProgressBar::chunk {{ background:{COLOR_PRIMARY};"
            " border-radius:2px; }")
        self._busy.hide()

        v.addWidget(self._status)
        v.addWidget(self._busy)

        self._text = QTextEdit()
        self._text.setObjectName("TranslationText")
        self._text.setReadOnly(True)
        self._text.setFrameShape(QFrame.NoFrame)
        self._text.setMinimumHeight(72)
        self._text.setMaximumHeight(200)
        self._text.hide()
        apply_line_height(self._text)
        v.addWidget(self._text)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self._note = QLabel(tr("机器翻译，仅供参考", "Machine translation, for reference only"))
        self._note.setStyleSheet(
            f"color:{COLOR_MUTED}; font-size:{FONT_SMALL}px;"
            "background:transparent; border:none;")
        self._note.hide()
        foot.addWidget(self._note)
        foot.addStretch(1)
        self._retry = QPushButton(tr("重新翻译", "Translate again"))
        self._retry.setObjectName("Ghost")
        self._retry.setCursor(Qt.PointingHandCursor)
        self._retry.setFixedHeight(30)
        self._retry.clicked.connect(self._on_retry)
        self._retry.hide()
        self._delete = QPushButton(tr("删除译文", "Delete translation"))
        self._delete.setObjectName("Ghost")
        self._delete.setCursor(Qt.PointingHandCursor)
        self._delete.setFixedHeight(30)
        self._delete.clicked.connect(self._on_delete)
        self._delete.hide()
        foot.addWidget(self._retry)
        foot.addWidget(self._delete)
        v.addLayout(foot)

        root.addWidget(self._card)

    # ---------- 开关 ----------
    def _on_toggled(self, on: bool):
        self._card.setVisible(on)
        if on:
            self._release_pending = False
            self._idle_timer.stop()
            self._refresh(auto_translate=True)
        else:
            # 关闭译文显示即卸载模型；已显示的译文文本保留在内存里。
            self._busy.hide()
            self._release_translation_models()

    def _release_translation_models(self):
        self._idle_timer.stop()
        if self._worker is not None and self._worker.isRunning():
            self._release_pending = True
            return
        self._release_pending = False
        release_models()

    def _on_idle_timeout(self):
        if self._worker is not None and self._worker.isRunning():
            self._release_pending = True
            return
        release_models()

    def _on_retry(self):
        raw = self._get_source() or ""
        if not raw.strip():
            self._refresh(auto_translate=False)
            return
        self._start(raw)

    def _on_delete(self):
        if self._clear is not None:
            try:
                self._clear()
            except Exception:  # noqa: BLE001
                pass
        # 作废还在路上的翻译结果，避免删除后又被写回来。
        self._gen += 1
        self._t = dict(_EMPTY)
        self._deleted = True
        self._show_empty(deleted=True)

    # ---------- 状态刷新 ----------
    def _refresh(self, auto_translate: bool):
        raw = self._get_source() or ""
        if not raw.strip():
            self._show_empty(deleted=False)
            return
        has_text = bool(self._t["text"].strip())
        same = self._t["source_hash"] == body_hash(raw)
        if has_text and self._t["status"] == "done" and same:
            self._show_text(stale=False)
        elif has_text:
            self._show_text(stale=True)
        elif auto_translate:
            self._start(raw)
        else:
            self._show_empty(deleted=self._deleted)

    def notify_source_changed(self):
        """正文改动后立即把旧译文标成过期，不把过期译文当最新展示。"""
        if not self._switch.isChecked():
            return
        if self._worker is not None and self._worker.isRunning():
            return
        raw = self._get_source() or ""
        if not self._t["text"].strip():
            # 原文从空变为有内容（或译文已删除）时，给出可点击的翻译入口。
            if raw.strip():
                self._set_status(tr("尚未翻译", "Not translated yet"))
                self._retry.setText(tr("翻译", "Translate"))
                self._retry.setEnabled(True)
                self._retry.show()
            else:
                self._show_empty(deleted=self._deleted)
            return
        same = self._t["source_hash"] == body_hash(raw)
        if same and self._t["status"] == "stale":
            self._t["status"] = "done"
            self._show_text(stale=False)
        elif not same and self._t["status"] != "stale":
            self._t["status"] = "stale"
            self._show_text(stale=True)

    def _show_text(self, stale: bool):
        self._deleted = False
        self._busy.hide()
        self._text.setPlainText(self._t["text"])
        apply_line_height(self._text)
        self._text.show()
        self._fade_in(self._text)
        self._note.show()
        label = direction_label(self._t["lang"])
        self._dir_tag.setText(label)
        self._dir_tag.setVisible(bool(label))
        if stale:
            self._set_status(tr("原文已修改，当前译文可能已过期",
                                "Source changed — this translation may be out of date"),
                             danger=True)
        else:
            self._set_status("")
        self._retry.setText(tr("重新翻译", "Translate again"))
        self._retry.setEnabled(True)
        self._retry.show()
        self._delete.show()

    def _show_empty(self, deleted: bool):
        self._busy.hide()
        self._text.hide()
        self._note.hide()
        self._dir_tag.hide()
        self._delete.hide()
        if deleted:
            self._set_status(tr("译文已删除", "Translation deleted"))
            self._retry.setText(tr("翻译", "Translate"))
            self._retry.setEnabled(True)
            self._retry.show()
        else:
            self._set_status(tr("原文为空，暂无可翻译内容",
                                "Nothing to translate yet"))
            self._retry.hide()

    def _fade_in(self, w: QWidget, ms: int = 140):
        """译文出现时淡入一下，别硬切；用完就把 effect 摘掉（自绘 effect 会白）。"""
        if not system_animations_enabled():
            return
        try:
            eff = QGraphicsOpacityEffect(w)
            w.setGraphicsEffect(eff)
            anim = QPropertyAnimation(eff, b"opacity", w)
            anim.setDuration(ms)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.OutQuad)

            def _clear():
                try:
                    if w.graphicsEffect() is eff:
                        w.setGraphicsEffect(None)
                except RuntimeError:
                    pass

            anim.finished.connect(_clear)
            anim.start(QPropertyAnimation.DeleteWhenStopped)
            w._fade_anim = anim
        except Exception:
            pass

    def _set_status(self, text: str, danger: bool = False):
        self._status.setText(text)
        self._status.setStyleSheet(
            f"color:{COLOR_DANGER if danger else COLOR_MUTED};"
            f" font-size:{FONT_SMALL}px; background:transparent; border:none;")
        self._status.setVisible(bool(text))

    # ---------- 翻译 ----------
    def _start(self, raw: str):
        if self._worker is not None and self._worker.isRunning():
            return
        self._idle_timer.stop()
        self._release_pending = False
        self._pending_hash = body_hash(raw)
        self._gen += 1
        self._pending_gen = self._gen
        self._set_status(tr("正在翻译…", "Translating…"))
        self._text.hide()
        self._busy.show()
        self._retry.setEnabled(False)
        self._worker = start_translation(raw)
        self._worker.ok.connect(self._on_ok)
        self._worker.failed.connect(self._on_fail)

    def _on_ok(self, text: str, direction: str):
        self._worker = None
        self._busy.hide()
        if self._pending_gen != self._gen:
            if self._release_pending:
                self._release_translation_models()
            return
        if not text.strip():
            self._on_fail(tr("没有可翻译的文字", "Nothing to translate"))
            return
        self._t = {
            "text": text, "lang": direction,
            "source_hash": self._pending_hash, "status": "done",
        }
        if self._persist is not None:
            try:
                self._persist(text, direction, self._pending_hash)
            except Exception:  # noqa: BLE001
                pass
        self._deleted = False
        self._refresh(auto_translate=False)
        if self._release_pending:
            self._release_translation_models()
        else:
            self._idle_timer.start(self.IDLE_RELEASE_MS)

    def _on_fail(self, reason: str):
        self._worker = None
        self._busy.hide()
        if self._pending_gen != self._gen:
            if self._release_pending:
                self._release_translation_models()
            return
        self._set_status(tr(f"翻译失败：{reason}", f"Translation failed: {reason}"), danger=True)
        self._retry.setText(tr("重试", "Retry"))
        self._retry.setEnabled(True)
        self._retry.show()
        if self._t["text"].strip():
            self._text.show()
            self._note.show()
            self._delete.show()
        if self._release_pending:
            self._release_translation_models()
        else:
            self._idle_timer.start(self.IDLE_RELEASE_MS)

    # ---------- 供页面/导出读取 ----------
    def valid_translation(self) -> dict | None:
        """只有方向匹配、状态完成且原文未变的译文才算“最新”。"""
        raw = self._get_source() or ""
        if (self._t["text"].strip() and self._t["status"] == "done"
                and self._t["source_hash"] == body_hash(raw)):
            return dict(self._t)
        return None

    @property
    def is_on(self) -> bool:
        return self._switch.isChecked()
