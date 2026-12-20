"""日期识别与到期文案。

笔记里随手写的「明天」「下周三」「12月20日」「3天后」都换算成具体日期，
列表和详情页都用同一套文案（今天 / 明天 / 3 天后 / 已过 2 天），
避免一处说「后天」、另一处说「12/17」。
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from .i18n import tr

_WEEK_CHAR = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
_WEEK_NAME = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")

_ISO_RE = re.compile(r"(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})")
_MD_RE = re.compile(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?")
_SLASH_RE = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])")
_PLUS_RE = re.compile(r"(\d{1,3})\s*(天|日|周|星期|礼拜)(?:以后|之后|后)")
_WEEK_RE = re.compile(r"(下下|下|本|这)?\s*(?:周|星期|礼拜)\s*([一二三四五六日天])")
_WEEK_ONLY_RE = re.compile(r"(下下|下|本|这)\s*(?:周|星期|礼拜)")
_MONTH_END_RE = re.compile(r"(本|这|下)?\s*月(?:底|末)")

_ISO_FMT = "%Y-%m-%d"


def _safe(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _in_range(d: date | None, today: date) -> date | None:
    """离谱的日期（去年的新闻、十年后）不当成到期，宁可不提醒。"""
    if d is None:
        return None
    if (d - today).days < -730 or (d - today).days > 1095:
        return None
    return d


def parse_due(text: str, today: date | None = None) -> date | None:
    """从一句话里认出第一个像「日期」的东西；认不出就返回 None。"""
    today = today or date.today()
    t = (text or "").strip()
    if not t:
        return None

    # 大后天 必须排在 后天 前面，否则「大后天」会被当成 +2
    if "大后天" in t:
        return _in_range(today + timedelta(days=3), today)
    if "后天" in t:
        return _in_range(today + timedelta(days=2), today)
    if "明天" in t or "明儿" in t or "明早" in t or "明晚" in t:
        return _in_range(today + timedelta(days=1), today)
    if "今天" in t or "今晚" in t or "今早" in t or "今儿" in t:
        return _in_range(today, today)
    if "昨天" in t or "昨晚" in t:
        return _in_range(today - timedelta(days=1), today)

    m = _ISO_RE.search(t)
    if m:
        d = _safe(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            return _in_range(d, today)

    m = _MD_RE.search(t)
    if m:
        d = _safe(today.year, int(m.group(1)), int(m.group(2)))
        # 写「1月5日」而现在是 12 月，指的是明年
        if d and (today - d).days > 60:
            d = _safe(today.year + 1, int(m.group(1)), int(m.group(2)))
        if d:
            return _in_range(d, today)

    m = _PLUS_RE.search(t)
    if m:
        n = int(m.group(1))
        unit = m.group(2)
        days = n if unit in ("天", "日") else n * 7
        return _in_range(today + timedelta(days=days), today)

    m = _SLASH_RE.search(t)
    if m:
        mo, dd = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12 and 1 <= dd <= 31:
            d = _safe(today.year, mo, dd)
            if d and (today - d).days > 60:
                d = _safe(today.year + 1, mo, dd)
            if d:
                return _in_range(d, today)

    m = _WEEK_RE.search(t)
    if m:
        prefix, ch = m.group(1), m.group(2)
        idx = _WEEK_CHAR[ch]
        monday_this = today - timedelta(days=today.weekday())
        if prefix == "下下":
            return _in_range(monday_this + timedelta(days=14 + idx), today)
        if prefix == "下":
            return _in_range(monday_this + timedelta(days=7 + idx), today)
        if prefix in ("本", "这"):
            return _in_range(monday_this + timedelta(days=idx), today)
        # 光写「周三」：取最近的那个周三，今天就是周三则顺延一周
        return _in_range(today + timedelta(days=(idx - today.weekday()) % 7 or 7), today)

    m = _WEEK_ONLY_RE.search(t)
    if m:
        prefix = m.group(1)
        if prefix in ("本", "这"):
            # 「这周」「本周」只是句模糊的说法，当到期日会天天顶着「已过 1 天」，
            # 干脆不认——真想提醒就得写清是周几。
            return None
        monday_this = today - timedelta(days=today.weekday())
        step = 14 if prefix == "下下" else 7
        return _in_range(monday_this + timedelta(days=step), today)

    m = _MONTH_END_RE.search(t)
    if m:
        if m.group(1) == "下":
            first = date(today.year + (today.month == 12), (today.month % 12) + 1, 1)
            nxt = date(first.year + (first.month == 12), (first.month % 12) + 1, 1)
            return _in_range(nxt - timedelta(days=1), today)
        nxt = date(today.year + (today.month == 12), (today.month % 12) + 1, 1)
        return _in_range(nxt - timedelta(days=1), today)

    return None


def parse_due_iso(text: str, today: date | None = None) -> str:
    d = parse_due(text, today)
    return d.strftime(_ISO_FMT) if d else ""


def as_date(value: str | date | None) -> date | None:
    if isinstance(value, date):
        return value
    if not value:
        return None
    try:
        return datetime.strptime(str(value)[:10], _ISO_FMT).date()
    except ValueError:
        return None


def due_gap(value: str | date | None, today: date | None = None) -> int | None:
    d = as_date(value)
    if d is None:
        return None
    return (d - (today or date.today())).days


def due_label(value: str | date | None, today: date | None = None) -> str:
    """「今天 / 明天 / 3 天后 / 已过 2 天」——列表和详情页共用。"""
    gap = due_gap(value, today)
    if gap is None:
        return tr("还没定时间", "no date yet")
    if gap == 0:
        return tr("今天", "today")
    if gap == 1:
        return tr("明天", "tomorrow")
    if gap == 2:
        return tr("后天", "in two days")
    if gap < 0:
        return tr(f"已过 {-gap} 天", f"{-gap}d late")
    return tr(f"{gap} 天后", f"in {gap}d")


def due_tone(value: str | date | None, today: date | None = None) -> str:
    """给状态标签用的语气：danger 过期 / accent 今天 / neutral 其余。"""
    gap = due_gap(value, today)
    if gap is None:
        return "neutral"
    if gap < 0:
        return "danger"
    if gap == 0:
        return "accent"
    return "neutral"


def due_full(value: str | date | None) -> str:
    """详情页用：12/20 周六。"""
    d = as_date(value)
    if d is None:
        return ""
    return f"{d.month}/{d.day} {_WEEK_NAME[d.weekday()]}"