"""相关笔记：不调模型，只看字面重合。

思路很简单——两篇笔记共同出现的词越多、各自词量越接近，就越像。
中文按二元组切（「周报」「王工」都是二元组），英文/数字按整词；
单字不参与（「的」「了」这种切出来全是噪音），另外压掉一批高频二元组。
同一标签额外加分，因为标签是用户自己下的判断，比字面更可信。
"""
from __future__ import annotations

import math
import re

_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_+#.\-]{1,}|\d{2,}")
_CJK = re.compile(r"[\u4e00-\u9fff]+")

# 二元组黑名单：这些词几乎每篇都有，留着会让不相干的两条也"相关"。
_STOP = {
    "今天", "明天", "昨天", "现在", "时候", "上午", "下午", "晚上", "下周", "上周",
    "可以", "没有", "已经", "还是", "这样", "那么", "这个", "那个", "一个", "一下",
    "什么", "怎么", "如果", "因为", "所以", "但是", "而且", "然后", "就是", "不是",
    "我们", "你们", "他们", "自己", "东西", "事情", "问题", "地方", "感觉",
    "需要", "应该", "可能", "一定", "有点", "非常", "比较", "大概",
}

_CACHE: dict[int, tuple[str, set[str]]] = {}
_CACHE_MAX = 2000


def tokens(text: str) -> set[str]:
    """把一段文字切成可比较的词集合。"""
    s = (text or "").lower()
    out: set[str] = set()
    for w in _WORD.findall(s):
        out.add(w)
    for run in _CJK.findall(s):
        if len(run) < 2:
            continue
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in _STOP:
                out.add(bg)
    return out


def _fingerprint(note: dict) -> str:
    return "|".join((
        str(note.get("updated_at") or note.get("created_at") or ""),
        str(len(note.get("title") or "") + len(note.get("body") or "")),
    ))


def note_tokens(note: dict) -> set[str]:
    """带缓存：笔记没改就不重切。"""
    nid = note.get("id")
    fp = _fingerprint(note)
    if nid is not None:
        hit = _CACHE.get(int(nid))
        if hit and hit[0] == fp:
            return hit[1]
    got = tokens(f"{note.get('title') or ''}\n{note.get('body') or ''}")
    if nid is not None:
        if len(_CACHE) > _CACHE_MAX:
            _CACHE.clear()
        _CACHE[int(nid)] = (fp, got)
    return got


def clear_cache():
    _CACHE.clear()


def overlap(a: set[str], b: set[str]) -> float:
    """余弦式重合度：共同词 / sqrt(两边词量)。"""
    if not a or not b:
        return 0.0
    inter = a & b
    if not inter:
        return 0.0
    return len(inter) / math.sqrt(len(a) * len(b))


# 展示用的黑名单：切出来的二元组里，很多是跨词边界的碎片（「报里」「就也」），
# 参与打分无所谓，摆给人看太难看，所以只在展示时滤掉。
_DISPLAY_BAD = set("的了着过是和与把被给里就也都还又才再个这那些么非常很")


def shared_words(a: set[str], b: set[str], limit: int = 2,
                 titles: tuple = ()) -> list[str]:
    """挑几个共同词给人看：标题里出现过的优先，其次长的（短的更容易是偶然撞上）。"""
    both = [w for w in (a & b)
            if len(w) >= 2 and not (_DISPLAY_BAD & set(w))]
    head = " ".join(t for t in titles if t).lower()
    both.sort(key=lambda w: (0 if w in head else 1, -len(w), w))
    return both[:limit]


def related(notes: list[dict], note: dict, limit: int = 3,
            min_score: float = 0.05) -> list[dict]:
    """从 notes 里挑出和 note 最像的几条。

    返回 [{"note": dict, "score": float, "words": [...], "tags": [...]}, ...]
    """
    me = note_tokens(note)
    my_tags = set(note.get("tags") or [])
    my_id = note.get("id")
    scored = []
    for other in notes:
        if other.get("id") == my_id:
            continue
        theirs = note_tokens(other)
        base = overlap(me, theirs)
        words = shared_words(me, theirs,
                             titles=(note.get("title") or "", other.get("title") or ""))
        tags = sorted(my_tags & set(other.get("tags") or []))
        score = base + 0.12 * min(len(tags), 2)      # 同标签是最强的信号
        if score < min_score and not words and not tags:
            continue
        if score < min_score:
            continue
        scored.append({"note": other, "score": score, "words": words, "tags": tags})
    scored.sort(key=lambda x: (-x["score"], -len(x["words"]), str(x["note"].get("id"))))
    return scored[:limit]


def suggest(db, note: dict, limit: int = 3) -> list[dict]:
    """给一篇笔记找相关笔记（库小的时候也不报错，直接给空）。"""
    if db is None:
        return []
    try:
        pool = db.list_notes()
    except Exception:  # noqa: BLE001
        return []
    return related(pool, note, limit=limit)