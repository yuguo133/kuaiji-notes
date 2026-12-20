"""版面规则：把 OCR 文本块排成阅读顺序、过滤页眉页脚、自动成文。

这里只使用几何与置信度信息，不做任何语义猜测；拿不准的块一律保留。
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re


@dataclass
class TextBlock:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    score: float = 1.0
    index: int = 0
    column: int = 0
    kind: str = "body"
    reason: str = ""

    @property
    def w(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def h(self) -> float:
        return max(0.0, self.y1 - self.y0)

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2.0

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2.0

    def box(self) -> list[int]:
        return [round(self.x0), round(self.y0), round(self.x1), round(self.y1)]

    def as_dict(self) -> dict:
        return {
            "text": self.text,
            "box": self.box(),
            "score": round(float(self.score), 4),
            "column": self.column,
            "kind": self.kind,
            "reason": self.reason,
        }


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    data = sorted(values)
    mid = len(data) // 2
    if len(data) % 2:
        return data[mid]
    return (data[mid - 1] + data[mid]) / 2.0


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def build_blocks(txts, boxes, scores, scale: float = 1.0) -> list[TextBlock]:
    """把 RapidOCR 的输出转成原图像素坐标的文本块。"""
    if not txts:
        return []
    scale = float(scale) if scale else 1.0
    out: list[TextBlock] = []
    for i, text in enumerate(txts):
        text = (text or "").strip()
        if not text:
            continue
        box = boxes[i] if boxes is not None and i < len(boxes) else None
        if box is None:
            continue
        xs = [float(p[0]) / scale for p in box]
        ys = [float(p[1]) / scale for p in box]
        score = float(scores[i]) if scores is not None and i < len(scores) else 1.0
        out.append(TextBlock(
            text=text, x0=min(xs), y0=min(ys), x1=max(xs), y1=max(ys),
            score=score, index=i,
        ))
    return out


def filter_blocks(blocks: list[TextBlock], page_w: float,
                  page_h: float) -> tuple[list[TextBlock], list[TextBlock]]:
    """按版面位置去掉页眉、页脚、页码；其余全部保留。"""
    if len(blocks) <= 2:
        return blocks, []

    body_h = _median([b.h for b in blocks if b.h > 1]) or 10.0
    kept: list[TextBlock] = []
    filtered: list[TextBlock] = []

    for b in blocks:
        reason = ""
        # 置信度太低的块不参与过滤，避免把模糊正文当装饰删掉。
        if b.score >= 0.4:
            small = b.h <= body_h * 0.82
            edge_small = b.h <= body_h * 1.05
            if b.y1 <= page_h * 0.05 and edge_small:
                reason = "页眉"
            elif (b.y0 >= page_h * 0.88 and b.h <= body_h and len(b.text) <= 12
                  and re.fullmatch(r"[\d\s\-–—/第页頁Pp.．·]+", b.text or "")):
                reason = "页码"
            elif (b.y0 >= page_h * 0.92 and b.h <= body_h * 0.8
                  and b.w <= page_w * 0.4):
                reason = "页脚"
            elif b.y0 >= page_h * 0.95 and edge_small:
                reason = "页脚"
            elif (small and len(b.text) <= 12
                  and (b.x1 <= page_w * 0.045 or b.x0 >= page_w * 0.955)):
                reason = "页边装饰"
        if reason:
            b.kind = "filtered"
            b.reason = reason
            filtered.append(b)
        else:
            kept.append(b)

    # 安全阀：一页块很多却过滤掉近半，说明规则可能误判，宁可全部保留。
    if len(blocks) >= 8 and kept and len(kept) < len(blocks) * 0.6:
        for b in filtered:
            b.kind = "body"
            b.reason = ""
        return blocks, []
    if not kept:
        for b in filtered:
            b.kind = "body"
            b.reason = ""
        return blocks, []
    return kept, filtered


def _column_starts(blocks: list[TextBlock], page_w: float,
                   body_h: float) -> list[float]:
    """用文本块左边界聚类判断分栏；找不到可靠分栏就返回空列表。"""
    narrow = [b for b in blocks if b.w < page_w * 0.62]
    if len(narrow) < 6:
        return []
    starts = sorted(b.x0 for b in narrow)
    tol = max(6.0, page_w * 0.028, body_h * 0.8)
    clusters: list[list[float]] = [[starts[0]]]
    for x in starts[1:]:
        if x - clusters[-1][-1] <= tol:
            clusters[-1].append(x)
        else:
            clusters.append([x])

    # 只保留有足够样本的列，避免把缩进、居中标题当成新列。
    min_count = max(3, round(len(narrow) * 0.16))
    big = [c for c in clusters if len(c) >= min_count]
    if len(big) < 2:
        return []
    centers = [_median(c) for c in big]
    # 相邻列之间必须有明显距离。
    for a, b in zip(centers, centers[1:]):
        if b - a < page_w * 0.18:
            return []
    return centers


def _rows(blocks: list[TextBlock], body_h: float) -> list[list[TextBlock]]:
    """把同一视觉行的块聚在一起，再按 x 排序。"""
    if not blocks:
        return []
    ordered = sorted(blocks, key=lambda b: (b.cy, b.x0))
    rows: list[list[TextBlock]] = [[ordered[0]]]
    for b in ordered[1:]:
        row = rows[-1]
        row_cy = sum(x.cy for x in row) / len(row)
        if abs(b.cy - row_cy) <= max(1.0, body_h * 0.55):
            row.append(b)
        else:
            rows.append([b])
    for row in rows:
        row.sort(key=lambda b: b.x0)
    return rows


def reading_order(blocks: list[TextBlock], page_w: float,
                  page_h: float) -> list[TextBlock]:
    """先分栏再排序：左栏读完再读右栏，跨栏块作为分隔。"""
    if not blocks:
        return []
    body_h = _median([b.h for b in blocks if b.h > 1]) or 10.0
    starts = _column_starts(blocks, page_w, body_h)

    if not starts:
        out: list[TextBlock] = []
        for row in _rows(blocks, body_h):
            out.extend(sorted(row, key=lambda b: b.x0))
        for i, b in enumerate(out):
            b.column = 0
        return out

    columns: list[list[TextBlock]] = [[] for _ in starts]
    # 用栏首位置划出每栏水平范围；相邻栏以中点为界，避免跨栏标题污染。
    ranges = []
    for i, start in enumerate(starts):
        lo = max(0.0, start - page_w * 0.04)
        hi = page_w if i + 1 >= len(starts) else (start + starts[i + 1]) / 2.0
        ranges.append((lo, hi))

    separators: list[TextBlock] = []
    for b in blocks:
        hits = [i for i, (lo, hi) in enumerate(ranges)
                if b.x1 > lo and b.x0 < hi and hi > lo]
        if len(hits) >= 2:
            separators.append(b)
        else:
            col = hits[0] if hits else min(
                range(len(starts)), key=lambda i: abs(b.x0 - starts[i]))
            b.column = col
            columns[col].append(b)
    for col in columns:
        col.sort(key=lambda b: (b.y0, b.x0))

    # 栏底以下、隔着大段空白的块（图注、跨栏段落）单独放到最后读。
    bottoms = [max(b.y1 for b in col) for col in columns if col]
    common_bottom = _median(bottoms) if bottoms else 0.0
    tail: list[TextBlock] = []
    trimmed = []
    for col in columns:
        keep = []
        for b in col:
            if b.y0 > common_bottom + body_h * 2.2:
                tail.append(b)
            else:
                keep.append(b)
        trimmed.append(keep)
    columns = trimmed
    tail.sort(key=lambda b: (b.y0, b.x0))

    # 跨栏块作为分隔：分别处理它上方、下方的内容。
    separators.sort(key=lambda b: b.y0)
    result: list[TextBlock] = []
    cursor_y = float("-inf")
    for sep in separators:
        for col in columns:
            result.extend([b for b in col if b.y1 <= sep.y0 and b.y0 >= cursor_y])
        sep.column = 0
        result.append(sep)
        cursor_y = sep.y1
    for col in columns:
        result.extend([b for b in col if b.y0 >= cursor_y])
    result.extend(tail)
    return result


def _is_heading(block: TextBlock, body_h: float, page_w: float) -> bool:
    return block.h >= body_h * 1.32 and block.w >= page_w * 0.12


def _dedupe(ordered: list[TextBlock]) -> tuple[list[TextBlock], list[TextBlock]]:
    """连续出现且完全相同的块只留一个；不合并相似内容。"""
    kept: list[TextBlock] = []
    dropped: list[TextBlock] = []
    last_norm = None
    for b in ordered:
        n = _norm(b.text)
        if n and n == last_norm:
            b.kind = "duplicate"
            b.reason = "重复"
            dropped.append(b)
            continue
        kept.append(b)
        last_norm = n
    return kept, dropped


def compose(ordered: list[TextBlock], page_w: float) -> tuple[str, str]:
    """生成标题与正文；不改写原文，不补充原文没有的信息。"""
    blocks, _ = _dedupe(ordered)
    if not blocks:
        return "", ""
    body_h = _median([b.h for b in blocks if b.h > 1]) or 10.0

    title_block = None
    for b in blocks:
        if _is_heading(b, body_h, page_w):
            title_block = b
            break

    title = ""
    if title_block is not None:
        title = _norm(title_block.text)
    else:
        first = blocks[0]
        title = _norm(first.text)
        if len(first.text) <= 34:
            title_block = first
    title = re.sub(r"[。．.；;，,、]+$", "", title).strip()
    if len(title) > 34:
        title = title[:34].rstrip()

    body_parts: list[str] = []
    prev: TextBlock | None = None
    for b in blocks:
        if title_block is not None and b is title_block and len(b.text) <= 34:
            prev = b
            continue
        text = b.text.strip()
        if not text:
            continue
        if prev is None:
            body_parts.append(text)
        else:
            if b.column != prev.column:
                gap = 99.0
            else:
                gap = b.y0 - prev.y1
            sep = "\n\n" if gap > body_h * 1.35 else "\n"
            body_parts.append(sep)
            body_parts.append(text)
        prev = b
    body = "".join(body_parts).strip()
    return title, body


def confidence(blocks: list[TextBlock],
               sharpness: float | None = None) -> tuple[str, float, list[dict]]:
    """返回 (等级, 平均置信度, 需要下划线标记的低置信块)。"""
    if not blocks:
        return "low", 0.0, []
    scores = [float(b.score) for b in blocks]
    avg = sum(scores) / len(scores)
    low = [s for s in scores if s < 0.86]
    low_ratio = len(low) / len(scores)
    if avg < 0.72 or low_ratio > 0.3:
        level = "low"
    elif avg < 0.9 or low_ratio > 0.12:
        level = "medium"
    else:
        level = "high"
    # 图像本身很糊时，即使模型自信也提示可能不全。
    if sharpness is not None:
        if sharpness < 30:
            level = "low"
        elif sharpness < 120 and level == "high":
            level = "medium"
    marks = [
        {"text": b.text, "score": round(float(b.score), 3)}
        for b in blocks if float(b.score) < 0.9
    ]
    return level, avg, marks


def process(txts, boxes, scores, scale: float, page_w: float,
            page_h: float, sharpness: float | None = None) -> dict:
    """完整的版面处理：分块 → 过滤 → 排序 → 成文 → 置信度。"""
    blocks = build_blocks(txts, boxes, scores, scale)
    kept, filtered = filter_blocks(blocks, page_w, page_h)
    ordered = reading_order(kept, page_w, page_h)
    title, body = compose(ordered, page_w)
    level, avg, marks = confidence(ordered, sharpness)
    return {
        "title": title,
        "body": body,
        "text": body,
        "level": level,
        "avg_score": round(avg, 4),
        "marks": marks,
        "blocks": [b.as_dict() for b in blocks],
        "filtered": [b.as_dict() for b in filtered],
        "kept_count": len(ordered),
        "filtered_count": len(filtered),
    }
