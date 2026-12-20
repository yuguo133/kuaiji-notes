"""设计 token：颜色 / 间距 / 字号 / 尺寸 / 圆角。

颜色有两套色板（见 theme_tokens.py），落盘在数据目录的 ui_theme.txt：
- 蓝白（默认）：白底 + 蓝 #1A5FE8，靠 1px 细线分层，不用阴影
- 深色：近黑底 + 亮青 #48D8E6（参考《明日方舟》的界面语言）
两套共用同一套间距 / 字号 / 圆角，切主题只换颜色，布局一点不动。
因为 COLOR_* 是导入期绑定、控件构造时就把颜色吃掉了，切主题需要重启。
"""
from __future__ import annotations

import sys


def system_animations_enabled() -> bool:
    """是否启用动画。Windows「设置 → 辅助功能 → 动画效果」关闭时返回 False。"""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        SPI_GETCLIENTAREAANIMATION = 0x1042
        val = ctypes.c_int()
        if ctypes.windll.user32.SystemParametersInfoW(
                SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(val), 0):
            return bool(val.value)
    except (AttributeError, OSError):
        pass
    return True


# ---------- 颜色（两套色板见 theme_tokens.py，这里展开成常量） ----------
from .theme_tokens import resolve as _resolve_theme, tokens as _theme_tokens

UI_THEME = _resolve_theme()      # "light"（蓝白）/ "dark"（深色）
_T = _theme_tokens(UI_THEME)

COLOR_BG = _T["BG"]                       # 主背景
COLOR_CARD = _T["CARD"]                   # 卡片底
COLOR_SURFACE = _T["SURFACE"]             # 次级底 / 悬停底
COLOR_SURFACE_DEEP = _T["SURFACE_DEEP"]   # 按下底
COLOR_PRIMARY = _T["PRIMARY"]             # 主色
COLOR_PRIMARY_HOVER = _T["PRIMARY_HOVER"]
COLOR_PRIMARY_PRESSED = _T["PRIMARY_PRESSED"]
COLOR_PRIMARY_SOFT = _T["PRIMARY_SOFT"]
COLOR_PRIMARY_SOFT_HOVER = _T["PRIMARY_SOFT_HOVER"]
COLOR_PRIMARY_SOFT_PRESSED = _T["PRIMARY_SOFT_PRESSED"]
COLOR_ON_PRIMARY = _T["ON_PRIMARY"]
COLOR_ACCENT_LINE = _T["ACCENT_LINE"]     # 草稿左侧竖线
COLOR_TEXT = _T["TEXT"]                   # 主文字
COLOR_SLOT = _T["SLOT"]                   # 顶栏 / 底栏 / 标题栏的"槽"色
COLOR_MENU_BG = _T["MENU_BG"]             # 右键菜单 / 下拉弹层
COLOR_INPUT_BG = _T["INPUT_BG"]           # 输入框内部
COLOR_TEXT_BODY = _T["TEXT_BODY"]         # 正文
COLOR_MUTED = _T["MUTED"]                 # 辅助文字
COLOR_BORDER = _T["BORDER"]               # 边框 / 分隔线
COLOR_BORDER_HOVER = _T["BORDER_HOVER"]   # 边框在悬停时亮一档
COLOR_DANGER = _T["DANGER"]
COLOR_DANGER_SOFT = _T["DANGER_SOFT"]
COLOR_DANGER_PRESSED = _T["DANGER_PRESSED"]

# 细线 / 小英文标签 / 状态小标签
COLOR_HAIRLINE = _T["HAIRLINE"]           # 列表 1px 细线（比边框更轻）
COLOR_EN_LABEL = _T["EN_LABEL"]           # 英文装饰小标签
COLOR_TAG_BG = _T["TAG_BG"]               # 状态小标签底色
COLOR_TAG_BORDER = _T["TAG_BORDER"]       # 状态小标签细边框
COLOR_TAG_TEXT = _T["TAG_TEXT"]           # 状态小标签文字
COLOR_TAG_ACCENT_BORDER = _T["TAG_ACCENT_BORDER"]
COLOR_TAG_DANGER_BORDER = _T["TAG_DANGER_BORDER"]

# 提示条（Toast）
COLOR_TOAST_BG = _T["TOAST_BG"]
COLOR_TOAST_BORDER = _T["TOAST_BORDER"]
COLOR_TOAST_TEXT = _T["TOAST_TEXT"]

# 滚动条 / 文本选中
COLOR_SCROLL_HANDLE = _T["SCROLL_HANDLE"]
COLOR_SCROLL_HANDLE_HOVER = _T["SCROLL_HANDLE_HOVER"]
COLOR_SELECTION_BG = _T["SELECTION_BG"]

# ---------- 间距 ----------
SPACE_S = 8
SPACE_M = 16
SPACE_L = 24
SPACE_XL = 32
PAGE_PAD = 20       # 页面内边距（需求指定）
CARD_GAP = 12       # 卡片间距（需求指定）

# ---------- 字号（三档） ----------
FONT_TITLE = 17
FONT_BODY = 15
FONT_SMALL = 12
FONT_LAYER = 17
FONT_EN_LABEL = 9          # 导航英文小标签
FONT_EN_LABEL_LARGE = 10   # 顶栏 / 设置页英文小标签
FONT_NUM = 11              # 列表两位编号（等宽）
LETTER_SPACING_EN = 1.5    # 英文标签字距（px）

# ---------- 细线 / 编号 / 状态小标签 ----------
HAIRLINE = 1
LIST_NUM_WIDTH = 30        # 编号列宽，保证所有条目左边缘对齐
TAG_RADIUS = 10
TAG_PAD_H = 9
TAG_PAD_V = 2
TAG_FONT = 11

# ---------- 尺寸 ----------
WIN_W, WIN_H = 1000, 680
WIN_MIN_W, WIN_MIN_H = 800, 560
TOP_BAR_H = 52
BOTTOM_NAV_H = 66
CARD_RADIUS = 14
BTN_RADIUS = 12
INPUT_RADIUS = 12
DIALOG_RADIUS = 18
MENU_RADIUS = 10
PILL_RADIUS = 16
ICON_SIZE = 22
NAV_ICON_SIZE = 24

# ---------- 动画时长（ms，设计目标） ----------
ANIM_PAGE = 200        # 页面切换（淡入 + 8px 上浮）
ANIM_PANEL = 220       # 面板出现
ANIM_SWEEP = 260       # 切页扫光
SLIDE_PX = 8           # 页面入场上浮距离
ANIM_PRESS = 100       # 按钮按下
ANIM_RELEASE = 140     # 按钮松开回弹
ANIM_JELLY = 300       # 图标果冻（不超过 300）
ANIM_TOOLTIP = 150     # 悬浮提示
ANIM_TOAST_IN = 160    # 提示淡入
ANIM_TOAST_OUT = 220   # 提示淡出

# ---------- 阴影 ----------
SHADOW_BLUR = 40
SHADOW_OFFSET_X = 0
SHADOW_OFFSET_Y = 8
SHADOW_ALPHA = 34

# 悬浮窗默认
FLOAT_DEFAULT_SIZE = 64
FLOAT_DEFAULT_COLOR = COLOR_PRIMARY
FLOAT_DEFAULT_OPACITY = 0.95

# 悬浮球外观：auto 跟随主题（浅底渐变蓝 / 深底墨球），也可强制 gradient / ink
FLOAT_BALL_STYLE = "auto"
FLOAT_BALL_GRADIENT = ("#7AA4FF", "#2E6BE6", "#0B337F")   # 左上 -> 右下（三档）
FLOAT_BALL_INK = "#1E2430"
FLOAT_MARK_LIGHT = "#FFFFFF"      # 深底球上的标记色
FLOAT_MARK_DARK = "#1A5FE8"       # 浅底球上的标记色

# 字体族（按平台回退）
# 这里只能写「一个个单族名」，别写成 "A, B, C, sans-serif" 那种逗号串：
# Qt 会把整串当成一个不存在的族名，画第一个中文就多花 60MB 去凑回退字体。
FONT_FAMILY_CANDIDATES = (
    "Microsoft YaHei UI",   # Windows 10/11 的中文界面字
    "Microsoft YaHei",
    "PingFang SC",          # macOS
    "Noto Sans CJK SC",     # Linux
    "WenQuanYi Zen Hei",
)
FONT_FAMILY_CN = FONT_FAMILY_CANDIDATES[0]
FONT_FAMILY_MONO = "JetBrains Mono, Menlo, Consolas, monospace"

# 励志短句（入口页每次进入换一句）
QUOTES = [
    "记录，是思考的开始。",
    "今天记下的，明天会发光。",
    "灵感稍纵即逝，快记把它留下。",
    "积少成多，每一条都算数。",
    "不积跬步，无以至千里。",
    "好记性不如烂笔头，何况是快记。",
    "让知识有迹可循。",
    "专注当下，其余交给快记。",
]

QUOTES_EN = [
    "Writing is where thinking begins.",
    "What you note today shines tomorrow.",
    "Ideas fade fast — KuaiJi keeps them.",
    "Small notes add up. Every one counts.",
    "A thousand miles starts with one step.",
    "A short note beats a long memory.",
    "Give every insight a place to live.",
    "Stay focused — let KuaiJi remember.",
]
