"""自动打标签：只从「你自己用过的标签」里挑，不发明新词。

做法：把库里所有标签当成词表，看正文/标题里有没有原样出现；
出现次数多的排前面，库里用得多的标签略加权。最多给 3 个。
新词一个都不造——所以第一版库是空的就什么都不加，标签体系仍然归用户。
"""
from __future__ import annotations

import json
from collections import Counter

MIN_LEN = 2          # 单字标签（「书」「图」）匹配太滥，不参与


def vocabulary(db) -> Counter:
    """库里每个标签被用过多少次。"""
    counter: Counter = Counter()
    try:
        rows = db.conn.execute("SELECT tags FROM notes").fetchall()
    except Exception:  # noqa: BLE001
        return counter
    for row in rows:
        try:
            tags = json.loads(row["tags"] or "[]")
        except Exception:  # noqa: BLE001
            continue
        for t in tags or []:
            if isinstance(t, str) and t.strip():
                counter[t.strip()] += 1
    return counter


def suggest(db, title: str = "", body: str = "", existing=None,
            limit: int = 3) -> list[str]:
    """正文里出现过的已有标签，按「出现次数 × 库里常用度」排序。"""
    have = {t for t in (existing or []) if isinstance(t, str)}
    vocab = vocabulary(db)
    if not vocab:
        return []
    text = f"{title or ''}\n{body or ''}".lower()
    if not text.strip():
        return []
    hits = []
    for tag, used in vocab.items():
        if tag in have or len(tag) < MIN_LEN:
            continue
        n = text.count(tag.lower())
        if n <= 0:
            continue
        hits.append((n * (1 + min(used, 9) * 0.12), n, used, tag))
    hits.sort(key=lambda x: (-x[0], -x[1], x[3]))
    return [h[3] for h in hits[:limit]]