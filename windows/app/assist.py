"""这一条：系统直接读，然后把「反思总结」摆出来。

不再问用户问题——问题多余。系统读完这条笔记，给出三行：结果 / 原因 / 下次。
每一行尽量引用原文；原文没写的，标「推断」，不装懂。

纯规则：判类 + 句子抽取 + 少量建议模板，不联网、不加载模型。
"""
from __future__ import annotations

import re

from .dates import parse_due
from .dates import due_label as _due_label
from .i18n import tr

REVIEW_CUES = ("没成", "没做成", "失败", "延期", "返工", "搞砸", "来不及", "结果不如",
               "复盘", "可惜", "崩了", "出问题", "踩坑", "拖到")
PROJECT_CUES = ("下周", "明天", "后天", "周一", "周二", "周三", "周四", "周五",
                "周六", "周日", "周末", "月底", "之前", "待办", "要联系",
                "要发", "要给", "得问", "记得")
OUTPUT_CUES = ("周报", "汇报", "邮件", "总结", "纪要", "方案", "发言", "提纲",
               "发给", "交给", "稿", "PPT")
LEARN_CUES = ("定义", "是指", "原理", "公式", "定理", "概念", "因为", "所以",
              "也就是说", "本质")

RESULT_CUES = ("没成", "没做成", "失败", "延期", "拖到", "来不及", "返工", "上线",
               "交付", "完成", "最后", "结果", "搞砸", "崩")
CAUSE_CUES = ("因为", "所以", "其实", "但是", "但", "问题在", "是因为", "原来",
              "一开始", "导致")
NEXT_CUES = ("下次", "以后", "应该", "得", "先", "改", "注意", "记得", "准备")

CAUSE_KINDS = (
    ("time", ("拖", "来不及", "赶", "晚", "时间", "加班", "忙")),
    ("align", ("返工", "方向", "需求", "没对齐", "沟通", "理解错", "确认")),
    ("quality", ("错", "漏", "bug", "问题", "质量", "返修", "测试")),
    ("exec", ("没做", "忘", "搁置", "停", "放弃", "懒")),
)

ADVICE = {
    "time": ("下次先定死截止和最小交付", "set a hard deadline and a minimal deliverable"),
    "align": ("下次动手前先找人把方向确认一遍", "confirm the direction with someone first"),
    "quality": ("下次先定验收标准再开工", "agree on the acceptance bar before starting"),
    "exec": ("下次拆成一个 15 分钟能开头的动作", "shrink it to a 15-minute first move"),
    "unknown": ("下次先写清「怎么算做成」再动手", "define what “done” means first"),
}

CAUSE_HINT = {
    "time": ("时间没兜住", "time got away from you"),
    "align": ("方向一开始就没对齐", "the direction was never aligned"),
    "quality": ("标准没说清，返工了", "the bar wasn't clear, so it got redone"),
    "exec": ("一直没开头", "it never got started"),
    "unknown": ("你心里大概有数，只是没写下来", "you probably know — it just isn't written down"),
}


def _sentences(text: str) -> list[str]:
    out = []
    for s in re.split(r"(?<=[。！？!?])\s*|\n+", text or ""):
        s = s.strip()
        if len(s) >= 5:
            out.append(s)
    return out


def _clauses(text: str) -> list[str]:
    out = []
    for c in re.split(r"[。！？!?；;\n，,、：:]", text or ""):
        c = c.strip()
        if len(c) >= 4:
            out.append(c)
    return out


def _trim(s: str, n: int = 40) -> str:
    s = (s or "").strip().rstrip("。！？!?；;，,")
    return s if len(s) <= n else s[:n] + "…"


def _strip_lead(s: str) -> str:
    for lead in ("因为", "所以", "其实", "但是", "但", "结果", "最后", "也就是说", "原来"):
        if s.startswith(lead):
            s = s[len(lead):].lstrip("，,：: ")
            break
    return s.strip()


def _pick(text: str, cues: tuple[str, ...], n: int = 40) -> str:
    for s in _sentences(text):
        if any(c in s for c in cues):
            return _trim(s, n)
    return ""


def _pick_clause(text: str, cues: tuple[str, ...], n: int = 26) -> str:
    for c in _clauses(text):
        if any(cue in c for cue in cues):
            return _trim(c, n)
    return ""


def classify(note: dict) -> str | None:
    title = (note.get("title") or "").strip()
    body = (note.get("body") or "").strip()
    text = f"{title}\n{body}".strip()
    if len(text) < 36:
        return None
    score = {"review": 0, "project": 0, "output": 0, "learn": 0}
    for c in REVIEW_CUES:
        score["review"] += text.count(c) * 2
    for c in OUTPUT_CUES:
        score["output"] += text.count(c) * 2
    for c in PROJECT_CUES:
        score["project"] += text.count(c)
    for c in LEARN_CUES:
        score["learn"] += text.count(c)
    terms = len(re.findall(r"[A-Za-z]{3,}", text))
    if len(text) > 240 and terms >= 2:
        score["learn"] += 3
    best = max(score.items(), key=lambda kv: (kv[1], -list(score).index(kv[0])))
    return best[0] if best[1] > 0 else None


def _cause_kind(text: str) -> str:
    for kind, words in CAUSE_KINDS:
        if any(w in text for w in words):
            return kind
    return "unknown"


def summarize(note: dict) -> dict | None:
    """{"kind","title","rows":[(标签, 文本, 是否推断)],"action":{...}}；没内容就 None。"""
    kind = classify(note)
    if not kind:
        return None
    body = note.get("body") or ""
    title = (note.get("title") or "").strip()
    if kind == "review":
        return _sum_review(body, title)
    if kind == "project":
        return _sum_project(body, title)
    if kind == "output":
        return _sum_output(note, title)
    return _sum_learn(body, title)


def _copy_payload(title: str, rows) -> str:
    lines = [f"复盘 · {title}" if title else tr("复盘", "Review")]
    for label, text, _flag in rows:
        lines.append(f"{label}：{text}")
    return "\n".join(lines)


def _sum_review(body: str, title: str) -> dict:
    sents = _sentences(body)
    result = _pick(body, RESULT_CUES, 46) or _trim(sents[0] if sents else "", 46)
    cause_raw = _pick(body, CAUSE_CUES, 46)
    cause_inferred = False
    if cause_raw:
        cause = _trim(_strip_lead(cause_raw), 46)
        cause_label = tr("为什么", "Why")
    else:
        kind = _cause_kind(body)
        hint = CAUSE_HINT.get(kind, CAUSE_HINT["unknown"])
        cause = tr(f"原文没写。我猜是{hint[0]}。", f"Not in the note — I'd guess {hint[1]}.")
        cause_label = tr("看着像", "Looks like")
        cause_inferred = True
    nxt = _pick(body, NEXT_CUES, 46)
    next_inferred = False
    if nxt:
        nxt = _trim(_strip_lead(nxt), 46)
    else:
        kind = _cause_kind(body)
        nxt = tr(ADVICE.get(kind, ADVICE["unknown"])[0],
                 ADVICE.get(kind, ADVICE["unknown"])[1])
        for lead in ("下次先", "下次", "下回", "以后"):
            if nxt.startswith(lead):
                nxt = nxt[len(lead):]
                break
        nxt = nxt.lstrip("，、：: ")
        next_inferred = True
    rows = [(tr("结果", "What happened"), result, False),
            (cause_label, cause, cause_inferred),
            (tr("下次可以", "Could try") if next_inferred else tr("下次", "Next time"),
             nxt, next_inferred)]
    return {"kind": "review", "title": tr("复盘", "a review"),
            "rows": rows,
            "action": {"kind": "copy", "label": tr("复制这段", "Copy"),
                       "payload": _copy_payload(title, rows)}}


def _sum_project(body: str, title: str) -> dict:
    sents = _sentences(body)
    step = _pick_clause(body, PROJECT_CUES, 26) or _trim(sents[0] if sents else "", 26)
    due = parse_due(step) or parse_due(body)
    when = _due_label(due) if due else tr("还没定时间", "no date yet")
    rows = [(tr("记着", "Remember"), step, False),
            (tr("时间", "When"), when, due is None)]
    return {"kind": "project", "title": tr("要推进的事", "something to push"),
            "rows": rows,
            "action": {"kind": "copy", "label": tr("复制", "Copy"),
                       "payload": f"{step}\n{when}"}}


def _sum_output(note: dict, title: str) -> dict:
    draft = build_draft(note, "team")
    rows = [(tr("可以这么发", "Ready to send"), draft, False)]
    return {"kind": "output", "title": tr("可以直接发出去", "ready to send"),
            "rows": rows,
            "action": {"kind": "copy", "label": tr("复制成稿", "Copy draft"),
                       "payload": draft}}


def _sum_learn(body: str, title: str) -> dict | None:
    points = _key_points(body, 3)
    if not points:
        return None
    rows = [(tr("讲了什么", "What it says"), _trim(points[0], 46), False)]
    for p in points[1:]:
        rows.append((tr("要点", "Point"), _trim(_strip_lead(p), 46), False))
    payload = "\n".join(f"- {_trim(p, 60)}" for p in points)
    return {"kind": "learn", "title": tr("几句摘出来的", "the gist"),
            "rows": rows,
            "action": {"kind": "copy", "label": tr("复制要点", "Copy points"),
                       "payload": payload}}


def _key_points(text: str, limit: int = 8) -> list[str]:
    sents = _sentences(text)
    scored = []
    for i, s in enumerate(sents):
        score = 0
        if re.search(r"\d", s):
            score += 3
        if re.search(r"[A-Za-z]{3,}", s):
            score += 2
        if any(c in s for c in LEARN_CUES):
            score += 2
        if 10 <= len(s) <= 60:
            score += 1
        scored.append((score, i, s))
    picked = [s for _, _, s in sorted(scored, key=lambda x: (-x[0], x[1]))[:limit]]
    picked.sort(key=lambda s: sents.index(s))
    return picked or sents[:limit]


# ---------- 日期 ----------
# 日期识别与到期文案统一在 app/dates.py（笔记库、详情页共用同一套说法），
# 这里只做别名，保持本模块原有调用点不变。


# ---------- 成稿 ----------
def build_draft(note: dict, audience: str = "team") -> str:
    title = (note.get("title") or "").strip()
    body = (note.get("body") or "").strip()
    sents = _sentences(body)
    if not title and sents:
        title = _trim(sents[0], 22)
    points = []
    for s in sents:
        s = _trim(s, 46)
        if s and s not in points:
            points.append(s)
        if len(points) >= 3:
            break
    head = {
        "team": tr("同步一下这条：", "Quick sync on this:"),
        "client": tr("您好，把刚才记的整理成三点，方便您过一眼：",
                     "Hello — three points from what I noted:"),
        "public": "",
        "self": "",
    }.get(audience, "")
    lines = [f"【{title}】"] if audience != "self" else [title]
    if head:
        lines.append(head)
    for i, p in enumerate(points, 1):
        lines.append(f"{i}. {p}")
    if audience == "client":
        lines.append(tr("有需要调整的地方，您直接说。", "Let me know what to adjust."))
    elif audience == "public":
        lines.append(tr("以上。", "That's it."))
    return "\n".join([x for x in lines if x != ""])