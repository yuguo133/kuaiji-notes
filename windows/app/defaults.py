"""应用默认配置（持久化到 SQLite settings 表）。"""
from __future__ import annotations

from .config import (
    FONT_FAMILY_CN, FLOAT_DEFAULT_SIZE, FLOAT_DEFAULT_COLOR, FLOAT_DEFAULT_OPACITY,
)

DEFAULT_SETTINGS = {
    # 外观
    "font_size": "medium",
    "font_family": FONT_FAMILY_CN,
    "language": "中英混合",
    "ui_language": "简体中文",
    # 笔记库
    "show_thumbnails": True,
    # 复习：哪些标签算「要记住的」，哪些算「只想看一眼的」
    "review_tags": ["学习", "科研", "读书", "教程"],
    "line_tags": ["诗词", "摘抄", "灵感"],
    # 截图
    "preview_before_save": False,
    # 悬浮窗
    "float_enabled": True,
    "float_size": FLOAT_DEFAULT_SIZE,
    "float_color": FLOAT_DEFAULT_COLOR,
    "float_opacity": FLOAT_DEFAULT_OPACITY,
    "float_style": "gradient",
    "float_x": None,
    "float_y": None,
    # 全局快捷键（四个入口，各管一件事）
    "hotkey_enabled": True,
    "hotkey": "Ctrl+Shift+A",          # 截图
    "hotkey_quick_enabled": True,
    "hotkey_quick": "Ctrl+Alt+N",      # 随手写：按了就写，不打开主界面
    "hotkey_clip_enabled": True,
    "hotkey_clip": "Ctrl+Alt+V",       # 剪贴板直接存一条
    "hotkey_search_enabled": True,
    "hotkey_search": "Ctrl+Alt+K",     # 把窗口叫出来并浮搜索面板
}

# 预置示例标签（可删可加）
SEED_TAGS = ["学习", "科研", "灵感", "待办"]

# 灵光一现：直接进库的默认分类
SPARK_CATEGORY = "灵光一现"
