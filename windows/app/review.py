"""复习：哪些笔记要「记住」，哪些只想「看一眼」。

两条池子，互不打扰：
- review 池：按间隔排期（明天 → 3 → 7 → 21 → 60 → 180 天），每天最多翻 3 条。
- line 池：就是首页那一句，从正文里挑一句完整的，同一天内不变。

判定顺序（越靠前越优先）：
1. 这篇笔记自己标了「不进复习」→ 什么都不进
2. 这篇笔记自己标了「加入复习」→ 进 review
3. 标签命中 settings.review_tags（默认 学习/科研/读书/教程）→ 进 review
4. 标签命中 settings.line_tags（默认 诗词/摘抄/灵感）或分类是「灵光一现」→ 进 line
5. 其余 → 什么都不进，安静躺着

用户的标签不在默认词表里也没关系：标签上右键就能把它划进哪一边，规则存在 settings 里，
不用改代码。默认词表只是「不用配置也能用」的起步值。
"""
from __future__ import annotations

import re
import zlib
from datetime import date, timedelta

from .defaults import SPARK_CATEGORY

# 拿到「记得」之后往下走的间隔（天）。答「没记住」永远退回明天。
LADDER = (1, 3, 7, 21, 60, 180)
DAY_LIMIT = 3          # 每天最多翻几条：多了就是功课，不是回顾

POOL_REVIEW = "review"
POOL_LINE = "line"


def _as_list(value) -> list[str]:
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if str(v).strip()]
    return []


def rules(db) -> tuple[set[str], set[str]]:
    """当前生效的两张词表。"""
    s = db.get_settings() if db is not None else {}
    return set(_as_list(s.get("review_tags"))), set(_as_list(s.get("line_tags")))


def pool_of(note: dict, review_tags: set[str], line_tags: set[str]) -> str:
    """这篇笔记属于哪一边（'' / 'review' / 'line'）。"""
    pick = (note.get("review_pick") or "").strip()
    if pick == "off":
        return ""
    if pick == "on":
        return POOL_REVIEW
    tags = set(note.get("tags") or [])
    if tags & review_tags:
        return POOL_REVIEW
    if tags & line_tags or note.get("category") == SPARK_CATEGORY:
        return POOL_LINE
    if note.get("category") in line_tags:      # 分类名直接就是「诗词」这种
        return POOL_LINE
    return ""


def _today() -> date:
    return date.today()


def schedule(note: dict, ok: bool, today: date | None = None) -> dict:
    """算下一次该看的日子。返回要写库的字段。"""
    today = today or _today()
    step = int(note.get("review_step") or 0)
    if ok:
        step = min(step + 1, len(LADDER) - 1)
        gap = LADDER[step]
    else:
        step = max(0, step - 1)
        gap = 1 if step == 0 else LADDER[max(0, step - 1)]
    return {"review_step": step, "review_at": (today + timedelta(days=gap)).isoformat()}


def due(notes: list[dict], review_tags: set[str], line_tags: set[str],
        today: date | None = None, limit: int = DAY_LIMIT) -> list[dict]:
    """今天该翻的：没排过期的（第一次）排最前，其余按到期日。"""
    today = today or _today()
    iso = today.isoformat()
    batch = []
    for n in notes:
        if pool_of(n, review_tags, line_tags) != POOL_REVIEW:
            continue
        when = (n.get("review_at") or "").strip()
        if when and when > iso:
            continue
        if not (n.get("body") or n.get("title")):
            continue
        batch.append(n)
    batch.sort(key=lambda n: ((n.get("review_at") or ""), n.get("created_at") or "", n.get("id") or 0))
    return batch[:max(1, min(limit, 5))]


def queue_size(notes: list[dict], review_tags: set[str], line_tags: set[str]) -> int:
    """排进 review 池的总条数（用来解释「后面还有多少」）。"""
    return sum(1 for n in notes if pool_of(n, review_tags, line_tags) == POOL_REVIEW)


# ---------- 首页那一句 ----------
_SENT_SPLIT = re.compile(r"[。！？!?；;\n]+")
_CLAUSE_SPLIT = re.compile(r"[，,、：:]+")

# 截图 OCR 常把界面上那行提示、截图当时的时间一起存进来。这类不配当「今天的一句」。
_NOISE = re.compile(r"^(还没有|暂无|这里还空着|点右下角)|点右下角的加号")
_TIME_ONLY = re.compile(
    r"^(今天|昨天|前天|周[一二三四五六日天]|星期[一二三四五六日天])?\s*"
    r"\d{0,4}[-/月.]?\d{0,2}[-/月.日]?\s*\d{1,2}[:：]\s*\d{2}$")


def _noise(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return True
    return bool(_NOISE.search(t) or _TIME_ONLY.match(t))


_CJK = re.compile(r"[\u4e00-\u9fff]")


def _ok_line(text: str) -> bool:
    """像一句人写的话：不是界面提示/时间戳，汉字得占多数。

    截图 OCR 里经常混进 `cd /workspace/kuaiji`、`pip install PySide6` 这种命令行，
    它们不该出现在首页。
    """
    t = (text or "").strip()
    if _noise(t):
        return False
    chars = [c for c in t if not c.isspace()]
    if not chars:
        return False
    cjk = len(_CJK.findall(t))
    return cjk >= 4 and cjk / len(chars) >= 0.5


def sentence(note: dict, max_len: int = 44) -> str:
    """从正文里挑一句完整的话：先按句号切，太长再按逗号切一条。

    挑不出像样的一句（空、只有界面提示、只有时间）就返回空——首页那段直接不出现，
    不要拿截图里蹭进来的「点右下角的加号」当鸡汤。
    """
    body = (note.get("body") or "").strip()
    title = (note.get("title") or "").strip()
    if not body:
        return title if _ok_line(title) else ""
    picks = []
    for part in _SENT_SPLIT.split(body):
        part = part.strip(" 　\t\"'“”‘’")
        if len(part) >= 6 and _ok_line(part):
            picks.append(part)
    if not picks:
        return ""
    for p in picks:
        if len(p) <= max_len:
            return p
    # 太长了：退一步按逗号切，取第一个像样的短句
    for p in picks:
        for clause in _CLAUSE_SPLIT.split(p):
            clause = clause.strip(" 　\t")
            if 6 <= len(clause) <= max_len and _ok_line(clause):
                return clause
    head = picks[0]
    return head[:max_len] + "…"


def line_note(notes: list[dict], review_tags: set[str], line_tags: set[str],
              today: date | None = None) -> dict | None:
    """今天那一句：同一天内固定，不同天换一条。"""
    today = today or _today()
    pool = [n for n in notes
            if pool_of(n, review_tags, line_tags) == POOL_LINE
            and _ok_line(n.get("body") or "")]
    if not pool:
        return None
    pool.sort(key=lambda n: zlib.crc32(f"{today.isoformat()}:{n.get('id')}".encode()))
    return pool[0]


def snapshot(db, today: date | None = None) -> dict:
    """首页需要的一整套：今天几条、池里几条、那一句是哪条。"""
    today = today or _today()
    try:
        notes = db.list_notes()
    except Exception:  # noqa: BLE001
        notes = []
    rt, lt = rules(db)
    batch = due(notes, rt, lt, today)
    pick = line_note(notes, rt, lt, today)
    return {
        "batch": batch,
        "due_count": len(batch),
        "pool_count": queue_size(notes, rt, lt),
        "line": pick,
        "line_text": sentence(pick) if pick else "",
    }