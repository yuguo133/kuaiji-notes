"""双主题色板：蓝白（默认）/ 深色（原来的靛青战术面板）。

只放颜色，不放 QSS——`theme.py` 负责把 token 拼成样式表，`config.py`
负责在导入时向本模块要一套颜色并展开成 `COLOR_*` 常量。

为什么切换要重启：全项目都是 `from ..config import COLOR_PRIMARY` 这种
导入期绑定，常量一旦被各模块取走就固定了；Qt 控件在构造时也把颜色吃进了
自己的 palette/样式里。运行期改 config 不会传导，唯一干净的做法是重启。
"""
from __future__ import annotations

import os
import pathlib

# ---------------------------------------------------------------- 蓝白（默认）
LIGHT = {
    "BG": "#F4F7FB",
    "CARD": "#FFFFFF",
    "SURFACE": "#EDF2F9",
    "SURFACE_DEEP": "#DFE7F1",
    "PRIMARY": "#1A5FE8",
    "PRIMARY_HOVER": "#2B6CEF",
    "PRIMARY_PRESSED": "#1247B8",
    "PRIMARY_SOFT": "#E8F0FF",
    "PRIMARY_SOFT_HOVER": "#D8E5FF",
    "PRIMARY_SOFT_PRESSED": "#C7D9FF",
    "ON_PRIMARY": "#FFFFFF",
    "ACCENT_LINE": "#9BBCF2",     # 草稿左侧竖线 / 卡片左缘刻线
    "TEXT": "#0D1726",
    "TEXT_BODY": "#2B3A4D",
    "MUTED": "#5A6B7F",
    "BORDER": "#C7D3E2",
    "BORDER_HOVER": "#A9BACD",
    "HAIRLINE": "#E3EAF3",
    "DANGER": "#CC2A1E",
    "DANGER_SOFT": "#FDECEA",
    "DANGER_PRESSED": "#F6D3CF",
    "EN_LABEL": "#8194A8",
    "TAG_BG": "#F2F6FB",
    "TAG_BORDER": "#D8E1EC",
    "TAG_TEXT": "#5D6B7A",
    "TAG_ACCENT_BORDER": "#9BBCF2",
    "TAG_DANGER_BORDER": "#E4A9A2",
    "TOAST_BG": "#0D1726",
    "TOAST_BORDER": "#243449",
    "TOAST_TEXT": "#F2F6FA",
    "SLOT": "#FFFFFF",            # 顶栏 / 底栏 / 系统标题栏
    "MENU_BG": "#FFFFFF",         # 右键菜单 / 下拉弹层
    "INPUT_BG": "#FFFFFF",
    "SCROLL_HANDLE": "#C9D5E3",
    "SCROLL_HANDLE_HOVER": "#A9BACD",
    "SELECTION_BG": "#CFE0FF",
}

# ---------------------------------------------------------------- 深色（现有）
DARK = {
    "BG": "#0D1116",
    "CARD": "#141A21",
    "SURFACE": "#1A2129",
    "SURFACE_DEEP": "#232C36",
    "PRIMARY": "#48D8E6",
    "PRIMARY_HOVER": "#71E5EF",
    "PRIMARY_PRESSED": "#2FB4C2",
    "PRIMARY_SOFT": "#123039",
    "PRIMARY_SOFT_HOVER": "#17404B",
    "PRIMARY_SOFT_PRESSED": "#1B4C58",
    "ON_PRIMARY": "#06131A",
    "ACCENT_LINE": "#2E6E79",
    "TEXT": "#E9EFF5",
    "TEXT_BODY": "#CBD5E0",
    "MUTED": "#8A98A8",          # #7C8A99 在卡片上只有 4.2:1，压到 4.6
    "BORDER": "#2A343F",
    "BORDER_HOVER": "#3A4753",
    "HAIRLINE": "#1F282F",
    "DANGER": "#FF5C63",
    "DANGER_SOFT": "#331A1E",
    "DANGER_PRESSED": "#42171C",
    "EN_LABEL": "#5E7183",
    "TAG_BG": "#161D24",
    "TAG_BORDER": "#2A343F",
    "TAG_TEXT": "#9CABBA",
    "TAG_ACCENT_BORDER": "#2E6E79",
    "TAG_DANGER_BORDER": "#5A2B30",
    "TOAST_BG": "#1E2831",
    "TOAST_BORDER": "#33414E",
    "TOAST_TEXT": "#EDF4FA",
    "SLOT": "#090D11",
    "MENU_BG": "#11171D",
    "INPUT_BG": "#0F151B",
    "SCROLL_HANDLE": "#232C36",
    "SCROLL_HANDLE_HOVER": "#3A4753",
    "SELECTION_BG": "#1D5361",
}

PALETTES = {"light": LIGHT, "dark": DARK}
DEFAULT_MODE = "light"
ENV_VAR = "KUAJI_THEME"

LABELS = {"light": ("蓝白", "Blue & white"), "dark": ("深色", "Dark")}


# ---------------------------------------------------------------- 取用
def data_dir() -> pathlib.Path:
    """和数据目录保持一致：优先 KUAJI_DATA_DIR，否则 ~/.kuaiji。

    这里刻意不 import db（db 会 import config，会成环），只复制这两行路径规则。
    """
    raw = os.environ.get("KUAJI_DATA_DIR")
    return pathlib.Path(raw) if raw else pathlib.Path.home() / ".kuaiji"


def _mode_file() -> pathlib.Path:
    return data_dir() / "ui_theme.txt"


def normalize(name: str | None) -> str:
    n = (name or "").strip().lower()
    if n in ("light", "blue", "white", "蓝白"):
        return "light"
    if n in ("dark", "深色"):
        return "dark"
    return ""


def resolve(name: str | None = None) -> str:
    """决定当前用哪套：显式参数 > 环境变量 > 落盘设置 > 默认蓝白。"""
    for candidate in (name, os.environ.get(ENV_VAR)):
        got = normalize(candidate)
        if got:
            return got
    try:
        got = normalize(_mode_file().read_text(encoding="utf-8"))
        if got:
            return got
    except OSError:
        pass
    return DEFAULT_MODE


def tokens(name: str | None = None) -> dict:
    return PALETTES[resolve(name)]


def current() -> str:
    return resolve()


def write_mode(name: str) -> str:
    """设置页切换时调用：把选择落盘，重启后生效。返回最终写入的模式。"""
    mode = normalize(name) or DEFAULT_MODE
    path = _mode_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(mode, encoding="utf-8")
    except OSError:
        pass
    return mode


# ---------------------------------------------------------------- 对比度自检
def _lin(c: float) -> float:
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast(fg: str, bg: str) -> float:
    a, b = luminance(fg), luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


# (说明, 前景 token, 背景 token, 要求)
CHECKS = [
    ("标题 on 页面底", "TEXT", "BG", 4.5),
    ("标题 on 卡片", "TEXT", "CARD", 4.5),
    ("正文 on 页面底", "TEXT_BODY", "BG", 4.5),
    ("正文 on 卡片", "TEXT_BODY", "CARD", 4.5),
    ("辅助字 on 页面底", "MUTED", "BG", 4.5),
    ("辅助字 on 卡片", "MUTED", "CARD", 4.5),
    ("辅助字 on 次级底", "MUTED", "SURFACE", 4.5),
    ("英文标签 on 卡片", "EN_LABEL", "CARD", 3.0),
    ("主色块上的字", "ON_PRIMARY", "PRIMARY", 4.5),
    ("主色悬停上的字", "ON_PRIMARY", "PRIMARY_HOVER", 4.5),
    ("主色当文字 on 底", "PRIMARY", "BG", 4.5),
    ("主色当文字 on 卡片", "PRIMARY", "CARD", 4.5),
    ("主色当文字 on 浅底", "PRIMARY", "PRIMARY_SOFT", 4.5),
    ("危险色 on 卡片", "DANGER", "CARD", 4.5),
    ("状态标签字", "TAG_TEXT", "TAG_BG", 4.5),
    ("提示条文字", "TOAST_TEXT", "TOAST_BG", 4.5),
    ("边框 vs 页面底（轮廓）", "BORDER", "BG", 1.3),
    ("细线 vs 卡片", "HAIRLINE", "CARD", 1.1),
]


def self_check(mode: str | None = None) -> list[tuple[str, float, float, bool]]:
    """跑一遍对比度检查。设置页可以拿它做"这套配色有没有翻车"的自检。"""
    pal = PALETTES[resolve(mode)]
    out = []
    for label, fg, bg, need in CHECKS:
        r = contrast(pal[fg], pal[bg])
        out.append((label, round(r, 2), need, r >= need))
    return out


if __name__ == "__main__":
    for mode in ("light", "dark"):
        rows = self_check(mode)
        bad = [x for x in rows if not x[3]]
        print(f"== {mode}: {len(rows) - len(bad)}/{len(rows)} 通过")
        for label, r, need, ok in rows:
            if not ok:
                print(f"   FAIL {label}: {r} < {need}")