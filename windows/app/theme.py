"""全局 QSS：深色战术面板（参考《明日方舟》的界面语言）。

原则：
- 靠 1px 细线和两级底色分层，不靠圆角和阴影 —— 直角、窄间距、边界清楚。
- 主色亮青只出现在"当前 / 可点 / 强调"，面积小、纯度高。
- 英文标签大写 + 宽字距，当装饰和刻度用，不当正文。
"""
from __future__ import annotations

from pathlib import Path

from .config import (
    COLOR_BG, COLOR_CARD, COLOR_SURFACE, COLOR_SURFACE_DEEP, COLOR_PRIMARY,
    COLOR_PRIMARY_HOVER, COLOR_PRIMARY_PRESSED, COLOR_PRIMARY_SOFT,
    COLOR_PRIMARY_SOFT_HOVER, COLOR_ON_PRIMARY, COLOR_TEXT, COLOR_TEXT_BODY,
    COLOR_MUTED, COLOR_BORDER, COLOR_HAIRLINE, COLOR_DANGER, COLOR_DANGER_SOFT,
    COLOR_ACCENT_LINE,
    COLOR_TAG_DANGER_BORDER, COLOR_TOAST_BG, COLOR_TOAST_BORDER, COLOR_TOAST_TEXT,
    COLOR_EN_LABEL, FONT_FAMILY_CN, FONT_FAMILY_CANDIDATES, COLOR_SLOT, COLOR_INPUT_BG,
    COLOR_BORDER_HOVER, COLOR_PRIMARY_SOFT_PRESSED, COLOR_DANGER_PRESSED,
    COLOR_MENU_BG, COLOR_SCROLL_HANDLE, COLOR_SCROLL_HANDLE_HOVER, COLOR_SELECTION_BG,
    BTN_RADIUS, CARD_RADIUS, DIALOG_RADIUS, INPUT_RADIUS, MENU_RADIUS,
    PILL_RADIUS, LETTER_SPACING_EN,
)

# 字号档位 -> (正文, 标题, 小字)
FONT_LEVELS = {
    "small":  (14, 16, 11),
    "medium": (15, 17, 12),
    "large":  (16, 18, 13),
}


def font_triplet(level: str) -> tuple[int, int, int]:
    return FONT_LEVELS.get(level, FONT_LEVELS["medium"])


def pick_installed(candidates) -> str:
    """返回候选里第一个系统真装了的族名，一个都没有就返回空串。"""
    try:
        from PySide6.QtGui import QFontDatabase
        installed = set(QFontDatabase.families())
    except Exception:
        return ""
    for name in candidates:
        if name in installed:
            return name
    return ""


def resolve_font_family() -> str:
    """从候选里挑第一个系统真装了的族，返回单个族名。

    为什么不用逗号串：QSS 里写 "A, B, sans-serif"，Qt 会当成一个整名字去找，
    找不到就退回西文默认字（本机是 Tahoma），中文只能逐字回退——画第一行中文
    多占 60MB 左右，字重和行高也不准（README 第 29 节有实测）。
    """
    hit = pick_installed(FONT_FAMILY_CANDIDATES)
    if hit:
        return hit
    try:
        from PySide6.QtWidgets import QApplication
        fallback = QApplication.font().family()
        if fallback:
            return fallback
    except Exception:
        pass
    return FONT_FAMILY_CN


def normalize_font_family(name: str | None) -> str:
    """把历史设置里那串逗号字体名、以及系统没装的字体，统一收敛到一个真族名。

    老版本把候选全塞进一个 font-family 字符串存进了数据库，直接改常量不够——
    用户设置里还存着旧串，得在这里兜住，否则升级完还是 67MB。
    """
    name = (name or "").strip().strip('"').strip("'")
    if not name or "," in name:
        return resolve_font_family()
    if name.lower() in ("sans-serif", "serif", "monospace", "system-ui", "sans"):
        return resolve_font_family()
    return name if pick_installed((name,)) else resolve_font_family()


def build_stylesheet(font_family: str | None = None, level: str = "medium") -> str:
    font_family = normalize_font_family(font_family)
    body, title, small = font_triplet(level)
    assets = Path(__file__).resolve().parent / "assets"
    chevron = (assets / "chevron_down.svg").as_posix()
    chevron_up = (assets / "chevron_up.svg").as_posix()
    check_dark = (assets / "check_dark.svg").as_posix()
    en_space = LETTER_SPACING_EN
    return f"""
    * {{
        font-family: "{font_family}";
        color: {COLOR_TEXT_BODY};
        font-size: {body}px;
    }}
    QMainWindow, QWidget#Central {{
        background: {COLOR_BG};
    }}
    QStackedWidget > QWidget {{
        background: {COLOR_BG};
    }}
    QScrollArea {{
        background: {COLOR_BG};
        border: none;
    }}
    QScrollArea > QWidget > QWidget {{
        background: {COLOR_BG};
    }}
    QLabel {{
        background: transparent;
        border: none;
    }}
    /* 顶栏 */
    QWidget#TopBar {{
        background: {COLOR_SLOT};
        border-bottom: 1px solid {COLOR_BORDER};
    }}
    QLabel#LayerName {{
        color: {COLOR_TEXT};
        font-size: {title}px;
        font-weight: 600;
        letter-spacing: 0.5px;
    }}
    /* 底部导航 */
    QWidget#BottomNav {{
        background: {COLOR_SLOT};
        border-top: 1px solid {COLOR_BORDER};
    }}
    QPushButton#NavBtn {{
        background: transparent;
        border: none;
        border-radius: {BTN_RADIUS}px;
        padding: 0;
    }}
    QPushButton#NavBtn:hover {{ background: {COLOR_SURFACE}; }}
    QPushButton#NavBtn:pressed {{ background: {COLOR_PRIMARY_SOFT}; }}
    QPushButton#NavBtn:disabled {{ background: transparent; }}
    QLabel#NavText {{
        color: {COLOR_MUTED};
        font-size: {small}px;
        font-weight: 400;
        letter-spacing: 0.6px;
        background: transparent;
    }}
    QLabel#NavText[active="true"] {{
        color: {COLOR_PRIMARY};
        font-weight: 600;
    }}
    /* 通用按钮 */
    QPushButton {{
        background: {COLOR_PRIMARY};
        color: {COLOR_ON_PRIMARY};
        border: none;
        border-radius: {BTN_RADIUS}px;
        padding: 8px 16px;
        font-weight: 600;
        letter-spacing: 0.5px;
    }}
    QPushButton:hover {{ background: {COLOR_PRIMARY_HOVER}; }}
    QPushButton:pressed {{ background: {COLOR_PRIMARY_PRESSED}; }}
    QPushButton:disabled {{
        background: {COLOR_SURFACE};
        color: {COLOR_MUTED};
    }}
    QPushButton#Ghost {{
        background: transparent;
        color: {COLOR_TEXT};
        border: 1px solid {COLOR_BORDER};
        font-weight: 400;
    }}
    QPushButton#Ghost:hover {{
        background: {COLOR_SURFACE};
        border-color: {COLOR_BORDER_HOVER};
    }}
    QPushButton#Ghost:pressed {{ background: {COLOR_SURFACE_DEEP}; }}
    QPushButton#Ghost:disabled {{
        background: transparent;
        color: {COLOR_MUTED};
        border-color: {COLOR_HAIRLINE};
    }}
    QPushButton#Soft {{
        background: {COLOR_PRIMARY_SOFT};
        color: {COLOR_PRIMARY};
        border: none;
    }}
    QPushButton#Soft:hover {{ background: {COLOR_PRIMARY_SOFT_HOVER}; }}
    QPushButton#Soft:pressed {{ background: {COLOR_PRIMARY_SOFT_PRESSED}; }}
    QPushButton#Soft:disabled {{
        background: {COLOR_SURFACE};
        color: {COLOR_MUTED};
    }}
    QPushButton#Danger {{
        background: transparent;
        color: {COLOR_DANGER};
        border: 1px solid {COLOR_TAG_DANGER_BORDER};
        font-weight: 600;
    }}
    QPushButton#Danger:hover {{
        background: {COLOR_DANGER_SOFT};
        border-color: {COLOR_DANGER};
    }}
    QPushButton#Danger:pressed {{ background: {COLOR_DANGER_PRESSED}; }}
    QPushButton#Danger:disabled {{
        background: transparent;
        color: {COLOR_MUTED};
        border-color: {COLOR_BORDER};
    }}
    /* 卡片 */
    QFrame#Card {{
        background: {COLOR_CARD};
        border: 1px solid {COLOR_HAIRLINE};
        border-radius: {CARD_RADIUS}px;
    }}
    QFrame#Card[pressable="true"]:hover {{
        background: {COLOR_SURFACE};
        border-color: {COLOR_ACCENT_LINE};
    }}
    /* 输入框 */
    QLineEdit, QTextEdit, QPlainTextEdit {{
        background: {COLOR_INPUT_BG};
        border: 1px solid {COLOR_BORDER};
        border-radius: {INPUT_RADIUS}px;
        padding: 8px 16px;
        color: {COLOR_TEXT_BODY};
        selection-background-color: {COLOR_SELECTION_BG};
        selection-color: {COLOR_TEXT};
    }}
    QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover {{
        border-color: {COLOR_BORDER_HOVER};
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {{
        border-color: {COLOR_PRIMARY};
    }}
    QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled {{
        background: {COLOR_SURFACE};
        color: {COLOR_MUTED};
    }}
    QLineEdit#TitleInput, QTextEdit#TitleInput {{
        font-size: {title}px;
        font-weight: 600;
        color: {COLOR_TEXT};
        border: 1px solid {COLOR_HAIRLINE};
        border-radius: {INPUT_RADIUS}px;
        padding: 8px 12px;
    }}
    QLineEdit#TitleInput:focus, QTextEdit#TitleInput:focus {{
        border-color: {COLOR_PRIMARY};
    }}
    QTextEdit#BodyEdit, QPlainTextEdit#BodyEdit {{
        border: 1px solid {COLOR_HAIRLINE};
        border-radius: {INPUT_RADIUS}px;
        font-size: {body}px;
        padding: 8px 12px;
    }}
    QTextEdit#BodyEdit:focus, QPlainTextEdit#BodyEdit:focus {{
        border-color: {COLOR_PRIMARY};
    }}
    QTextEdit#TranslationText {{
        border: none;
        background: transparent;
        padding: 0;
        font-size: {body}px;
    }}
    QTextEdit#TranslationText:focus {{ border: none; }}
    /* 搜索框 */
    QLineEdit#Search {{
        background: {COLOR_SURFACE};
        border: 1px solid {COLOR_HAIRLINE};
        border-radius: {INPUT_RADIUS}px;
        padding: 8px 16px;
        font-size: {body}px;
        letter-spacing: 0.3px;
    }}
    QLineEdit#Search:hover {{ background: {COLOR_SURFACE_DEEP}; }}
    QLineEdit#Search:focus {{
        background: {COLOR_INPUT_BG};
        border-color: {COLOR_PRIMARY};
    }}
    /* 标签圆片 */
    QPushButton#Chip {{
        background: transparent;
        color: {COLOR_TEXT_BODY};
        border: 1px solid {COLOR_BORDER};
        border-radius: {PILL_RADIUS}px;
        padding: 8px 16px;
        font-size: {small}px;
        font-weight: 400;
        letter-spacing: 0.5px;
    }}
    QPushButton#Chip:hover {{
        background: {COLOR_SURFACE};
        border-color: {COLOR_BORDER_HOVER};
    }}
    QPushButton#Chip:pressed {{ background: {COLOR_SURFACE_DEEP}; }}
    QPushButton#Chip:disabled {{ color: {COLOR_MUTED}; }}
    QPushButton#Chip[active="true"] {{
        background: {COLOR_PRIMARY};
        color: {COLOR_ON_PRIMARY};
        border-color: {COLOR_PRIMARY};
        font-weight: 600;
    }}
    QPushButton#Chip[active="true"]:hover {{ background: {COLOR_PRIMARY_HOVER}; }}
    QPushButton#Chip[active="true"]:pressed {{ background: {COLOR_PRIMARY_PRESSED}; }}
    /* 励志小字 */
    QLabel#Quote {{
        color: {COLOR_EN_LABEL};
        font-size: {small}px;
        letter-spacing: {en_space}px;
        background: transparent;
    }}
    /* 滚动条 */
    QScrollBar:vertical {{
        background: transparent; width: 6px; margin: 0;
    }}
    QScrollBar::handle:vertical {{
        background: {COLOR_SCROLL_HANDLE}; border-radius: 3px; min-height: 32px;
    }}
    QScrollBar::handle:vertical:hover {{ background: {COLOR_SCROLL_HANDLE_HOVER}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar:horizontal {{
        background: transparent; height: 6px; margin: 0;
    }}
    QScrollBar::handle:horizontal {{
        background: {COLOR_SCROLL_HANDLE}; border-radius: 3px; min-width: 32px;
    }}
    QScrollBar::handle:horizontal:hover {{ background: {COLOR_SCROLL_HANDLE_HOVER}; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    /* 菜单 */
    QMenu {{
        background: {COLOR_MENU_BG};
        border: 1px solid {COLOR_BORDER};
        border-radius: {MENU_RADIUS}px;
        padding: 6px;
    }}
    QMenu::item {{
        padding: 8px 16px;
        border-radius: {MENU_RADIUS}px;
        color: {COLOR_TEXT};
    }}
    QMenu::item:selected {{ background: {COLOR_SURFACE}; color: {COLOR_PRIMARY}; }}
    QMenu::separator {{ height: 1px; background: {COLOR_BORDER}; margin: 6px 10px; }}
    /* 列表项选中 */
    QListWidget, QListWidget::item {{
        background: transparent; border: none; outline: none;
    }}
    QListWidget::item:selected {{
        background: {COLOR_PRIMARY_SOFT}; border-radius: {CARD_RADIUS}px;
        color: {COLOR_TEXT};
    }}
    /* 设置行控件 */
    QComboBox {{
        background: {COLOR_SURFACE};
        border: 1px solid {COLOR_BORDER};
        border-radius: {INPUT_RADIUS}px;
        padding: 8px 16px;
        min-height: 20px;
        color: {COLOR_TEXT_BODY};
    }}
    QComboBox:hover {{ background: {COLOR_SURFACE_DEEP}; }}
    QComboBox:focus {{ border-color: {COLOR_PRIMARY}; background: {COLOR_INPUT_BG}; }}
    QComboBox:disabled {{ color: {COLOR_MUTED}; }}
    QComboBox::drop-down {{
        border: none; width: 32px;
        subcontrol-origin: padding;
        subcontrol-position: center right;
    }}
    QComboBox::down-arrow {{
        image: url("{chevron}");
        width: 12px; height: 12px;
    }}
    QComboBox QAbstractItemView {{
        background: {COLOR_MENU_BG}; border: 1px solid {COLOR_BORDER};
        border-radius: {MENU_RADIUS}px; selection-background-color: {COLOR_PRIMARY_SOFT};
        color: {COLOR_TEXT_BODY};
        outline: none;
    }}
    QSpinBox {{
        background: {COLOR_SURFACE};
        border: 1px solid {COLOR_BORDER};
        border-radius: {INPUT_RADIUS}px;
        padding: 0 32px 0 16px;
        color: {COLOR_TEXT_BODY};
    }}
    QSpinBox:hover {{ background: {COLOR_SURFACE_DEEP}; }}
    QSpinBox:focus {{ border-color: {COLOR_PRIMARY}; background: {COLOR_INPUT_BG}; }}
    QSpinBox::up-button {{
        subcontrol-origin: border;
        subcontrol-position: top right;
        width: 28px; border: none; background: transparent;
    }}
    QSpinBox::down-button {{
        subcontrol-origin: border;
        subcontrol-position: bottom right;
        width: 28px; border: none; background: transparent;
    }}
    QSpinBox::up-arrow {{
        image: url("{chevron_up}");
        width: 14px; height: 14px;
    }}
    QSpinBox::down-arrow {{
        image: url("{chevron}");
        width: 14px; height: 14px;
    }}
    QCheckBox {{ color: {COLOR_TEXT}; letter-spacing: 0.3px; }}
    QCheckBox::indicator {{
        width: 15px; height: 15px;
        border: 1px solid {COLOR_BORDER};
        border-radius: 5px;
        background: {COLOR_INPUT_BG};
    }}
    QCheckBox::indicator:hover {{ border-color: {COLOR_PRIMARY}; }}
    QCheckBox::indicator:checked {{
        background: {COLOR_PRIMARY};
        border-color: {COLOR_PRIMARY};
        image: url("{check_dark}");
    }}
    QCheckBox::indicator:disabled {{
        background: {COLOR_SURFACE};
        border-color: {COLOR_BORDER};
    }}
    QToolTip {{
        background: {COLOR_TOAST_BG};
        color: {COLOR_TOAST_TEXT};
        border: 1px solid {COLOR_TOAST_BORDER};
        border-radius: {BTN_RADIUS}px;
        padding: 6px 12px;
        font-size: {small}px;
    }}
    /* 键盘焦点环：仅 Tab/Shift+Tab/快捷键聚焦时显示，鼠标点击不残留 */
    QPushButton[kbFocus="true"]:focus,
    QPushButton#Soft[kbFocus="true"]:focus {{
        border: 1px solid {COLOR_PRIMARY};
        padding: 7px 15px;
    }}
    QPushButton#Ghost[kbFocus="true"]:focus,
    QPushButton#Danger[kbFocus="true"]:focus,
    QPushButton#Chip[kbFocus="true"]:focus {{
        border-color: {COLOR_PRIMARY};
    }}
    QPushButton#NavBtn[kbFocus="true"]:focus {{
        background: {COLOR_PRIMARY_SOFT};
    }}
    """