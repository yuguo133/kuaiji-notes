"""模糊搜索 + 图片信息搜索核心（纯 Python，不依赖 Qt）。

与安卓版的 SearchUtil 保持同一套规则：
- 多关键词（空格分开）AND 搜索，词序无关；
- 精确包含 → 去标点包含 → 顺序缩写（如「数分」→「数据分析」，限短跨度）→ 编辑距离容错；
- 相关度排序：标题 > 标签 > 图片信息 > 正文 > 译文；精确 > 模糊；同分按置顶、更新时间、id；
- fields 可取 title / body / tags / image，留空 = 全部一起搜；
- 「大概信息」也能定位：有图 / 图中文字 / 图表 / 表格 / 公式 / 截图等类型词直接命中图片信息域；
- 图片信息包括：原图与附带图片文件名、OCR 过滤/低置信行、图表代码、表格内容、公式代码。
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field as dc_field

SCOPE_ALL = "all"
SCOPE_TITLE = "title"
SCOPE_BODY = "body"
SCOPE_TAGS = "tags"
SCOPE_IMAGE = "image"
SCOPES = (SCOPE_ALL, SCOPE_TITLE, SCOPE_BODY, SCOPE_TAGS, SCOPE_IMAGE)

IMAGE_KEYWORDS = "图片 原图 有图 照片 截图 图像 image photo picture screenshot"
_WS = re.compile(r"\s+")
_NON_WORD = re.compile(r"[\W_]+", re.UNICODE)


@dataclass
class SearchHit:
    """一条搜索命中：笔记 + 相关度 + 「为什么搜到它」。"""

    note: dict
    score: float = 0.0
    field: str = ""              # 最佳命中域：title / body / tags / image
    image_kind: str = ""         # ocr / chart / formula / table / image
    image_snippet: str = ""      # 命中图片信息时的展示片段（带「图中文字：」等前缀）
    fuzzy: bool = False          # 是否用到了模糊（缩写/错别字）匹配
    image_labels: list[str] = dc_field(default_factory=list)


@dataclass
class SearchImagePart:
    kind: str
    label: str
    text: str
    keywords: str = ""


@dataclass
class SearchImageInfo:
    parts: list[SearchImagePart] = dc_field(default_factory=list)
    labels: list[str] = dc_field(default_factory=list)
    has_image: bool = False
    has_ocr: bool = False
    tool_kind: str = ""


@dataclass
class _Field:
    key: str
    text: str
    weight: float
    kind: str = ""
    label: str = ""
    display: str = ""
    normalized: str = ""
    compact: str = ""

    def __post_init__(self):
        if not self.kind:
            self.kind = self.key
        if not self.display:
            self.display = self.text
        self.normalized = normalize(self.text)
        self.compact = compact(self.normalized)


@dataclass
class _TokenMatch:
    quality: float
    exact: bool
    fuzzy: bool
    index: int


# ------------------------------------------------------------------ 入口

def search(notes, query: str = "", fields=None, scope: str | None = None) -> list[SearchHit]:
    """在给定笔记里搜索。

    fields / scope 指定搜索范围（可多选）；不传则全部字段一起搜。
    query 为空时按传入顺序返回全部，score=0，但仍带上图片标签供界面展示。
    """
    toks = tokens(query)
    if scope is not None and fields is None:
        sc = scope if scope in SCOPES else SCOPE_ALL
        fields = None if sc == SCOPE_ALL else (sc,)
    selected = _resolve_fields(fields)
    if not toks:
        return [SearchHit(note=n, score=0.0, image_labels=image_info(n).labels) for n in notes]

    out: list[SearchHit] = []
    for note in notes:
        info = image_info(note)
        flds = _build_fields(note, info, selected)
        if not any((f.text or "").strip() for f in flds):
            continue
        hit = _score_note(note, info, flds, toks)
        if hit is not None:
            out.append(hit)
    out.sort(key=_sort_key, reverse=True)
    return out


def _sort_key(h: SearchHit):
    n = h.note
    return (
        float(h.score),
        int(n.get("pinned") or 0) if not isinstance(n.get("pinned"), bool)
        else (1 if n.get("pinned") else 0),
        str(n.get("updated_at") or n.get("updatedAt") or ""),
        int(n.get("id") or 0),
    )


def tokens(query: str) -> list[str]:
    raw = normalize((query or "").strip())
    return list(dict.fromkeys(t for t in _WS.split(raw) if t))


def keyword_of(query: str) -> str:
    """当前输入里的关键词（去掉 #标签 项）。"""
    parts = [p for p in _WS.split((query or "").strip()) if p and not p.startswith("#")]
    return " ".join(parts)


def tag_terms_of(query: str) -> list[str]:
    out = []
    for p in _WS.split((query or "").strip()):
        if p.startswith("#") and len(p) > 1:
            term = p[1:].strip()
            if term and term not in out:
                out.append(term)
    return out


def _resolve_fields(fields) -> set[str]:
    if fields is None:
        return {SCOPE_TITLE, SCOPE_TAGS, SCOPE_BODY, SCOPE_IMAGE}
    if isinstance(fields, str):
        fields = (fields,)
    picked: set[str] = set()
    for raw in fields:
        key = str(raw or "").strip().lower()
        if key in ("all", ""):
            return {SCOPE_TITLE, SCOPE_TAGS, SCOPE_BODY, SCOPE_IMAGE}
        if key in (SCOPE_TITLE, SCOPE_BODY, SCOPE_TAGS, SCOPE_IMAGE):
            picked.add(key)
        elif key == "category":
            picked.add(SCOPE_TAGS)
        elif key in ("translation", "text", "content"):
            picked.add(SCOPE_BODY)
    return picked


# ------------------------------------------------------------------ 图片 / 小工具信息

def image_info(note: dict) -> SearchImageInfo:
    """从 note.image_path + meta（OCR / tool / extra_images）抽出图片侧可搜索文本和展示标签。"""
    parts: list[SearchImagePart] = []
    labels: list[str] = []
    path = str(note.get("image_path") or note.get("imagePath") or "").strip()
    has_image = bool(path)
    has_ocr = False
    tool_kind = ""

    if has_image:
        _add_label(labels, "有图")
        parts.append(SearchImagePart("image", "图片：", _image_file_text(path), IMAGE_KEYWORDS))

    meta = _meta_of(note)
    try:
        ocr = meta.get("ocr")
        if isinstance(ocr, dict):
            lines: list[str] = []
            _append_array_text(lines, ocr.get("filtered"))
            _append_array_text(lines, ocr.get("low_marks"))
            ocr_text = "\n".join(lines).strip()
            if ocr_text:
                has_ocr = True
                parts.append(SearchImagePart(
                    "ocr", "图中文字：", ocr_text,
                    "图中文字 OCR 文字识别 扫描件"))
            src = str(ocr.get("source_image") or "").strip()
            if src:
                has_image = True
                parts.append(SearchImagePart("image", "图片：", _image_file_text(src), IMAGE_KEYWORDS))

        extras = meta.get("extra_images")
        if isinstance(extras, list):
            for p in extras:
                sp = str(p or "").strip()
                if sp:
                    has_image = True
                    parts.append(SearchImagePart(
                        "image", "图片：", _image_file_text(sp), IMAGE_KEYWORDS))

        tool = meta.get("tool")
        if isinstance(tool, dict):
            kind = str(tool.get("kind") or "").strip()
            tool_kind = kind
            cap = str(tool.get("caption") or "").strip()
            code = str(tool.get("code") or "").strip()
            keywords = {
                "chart": "图表 折线图 柱状图 饼图 散点图 热力图 可视化 图表代码 python matplotlib plot",
                "formula": "公式 数学公式 方程 函数 latex mathtext",
                "table": "表格 excel 数据表 表头 csv xlsx",
            }.get(kind, "小工具")
            label = {"chart": "图表", "formula": "公式", "table": "表格"}.get(kind, "小工具")
            chunks: list[str] = []
            if cap:
                chunks.append(cap)
            if code:
                chunks.append(code)
            if kind == "table":
                _append_table_rows(chunks, tool.get("rows"))
            tool_text = "\n".join(chunks).strip()
            if kind:
                has_image = True
            if tool_text or keywords:
                parts.append(SearchImagePart(
                    kind or "image", f"{label}：", tool_text, keywords))
    except Exception:  # noqa: BLE001 —— meta 结构异常就只按有图 / 文件名搜索
        pass

    if has_image:
        _add_label(labels, "有图")
    if has_ocr:
        _add_label(labels, "图中文字")
    if tool_kind == "chart":
        _add_label(labels, "图表")
    elif tool_kind == "formula":
        _add_label(labels, "公式")
    elif tool_kind == "table":
        _add_label(labels, "表格")

    seen: set[tuple[str, str]] = set()
    uniq: list[SearchImagePart] = []
    for p in parts:
        if not (p.text.strip() or p.keywords.strip()):
            continue
        key = (p.kind, p.text)
        if key in seen:
            continue
        seen.add(key)
        uniq.append(p)
    return SearchImageInfo(
        parts=uniq, labels=labels, has_image=has_image,
        has_ocr=has_ocr, tool_kind=tool_kind)


def image_labels(note: dict) -> list[str]:
    return image_info(note).labels


def _add_label(labels: list[str], label: str):
    if label and label not in labels:
        labels.append(label)


def _meta_of(note: dict) -> dict:
    meta = note.get("meta")
    if isinstance(meta, dict):
        return meta
    if isinstance(meta, str) and meta.strip():
        try:
            parsed = json.loads(meta)
            return parsed if isinstance(parsed, dict) else {}
        except (TypeError, ValueError):
            return {}
    return {}


def _image_file_text(path: str) -> str:
    name = re.split(r"[/\\]", str(path or "").strip())[-1].strip()
    stem = name.rsplit(".", 1)[0] if "." in name else name
    if name and stem and stem != name:
        return f"{name} {stem}"
    return name


def _append_array_text(out: list[str], arr):
    if not isinstance(arr, list):
        return
    for item in arr:
        if isinstance(item, str):
            s = item.strip()
        elif isinstance(item, dict):
            s = str(item.get("text") or "").strip()
        else:
            s = ""
        if s:
            out.append(s)


def _append_table_rows(out: list[str], rows):
    if not isinstance(rows, list):
        return
    for row in rows:
        if not isinstance(row, (list, tuple)):
            continue
        cells = [str(c).strip() for c in row if str(c).strip()]
        if cells:
            out.append(" ".join(cells))


# ------------------------------------------------------------------ 字段与打分

def _build_fields(note: dict, info: SearchImageInfo, selected: set[str]) -> list[_Field]:
    out: list[_Field] = []
    if SCOPE_TITLE in selected:
        out.append(_Field(SCOPE_TITLE, str(note.get("title") or ""), 3.0))
    if SCOPE_TAGS in selected:
        tags = note.get("tags") or []
        if isinstance(tags, str):
            try:
                tags = json.loads(tags)
            except (TypeError, ValueError):
                tags = [tags]
        pieces = [str(note.get("category") or "")]
        pieces += [str(t) for t in tags] if isinstance(tags, (list, tuple)) else []
        tag_text = " ".join(p for p in pieces if p.strip())
        out.append(_Field(SCOPE_TAGS, tag_text, 2.2))
    if SCOPE_BODY in selected:
        out.append(_Field(SCOPE_BODY, str(note.get("body") or ""), 1.0))
        trans = str(note.get("translation_text") or note.get("translationText") or "")
        if trans.strip():
            out.append(_Field(SCOPE_BODY, trans, 0.85, kind="translation"))
    if SCOPE_IMAGE in selected:
        for p in info.parts:
            combined = p.text if not p.keywords.strip() else p.text + "\n" + p.keywords
            out.append(_Field(
                SCOPE_IMAGE, combined, 1.7,
                kind=p.kind, label=p.label, display=p.text))
    return out


def _score_note(note: dict, info: SearchImageInfo, fields: list[_Field],
                toks: list[str]) -> SearchHit | None:
    total = 0.0
    best_field = ""
    best_score = -1.0
    best_fuzzy = False
    best_image_kind = ""
    best_image_snippet = ""
    best_image_score = -1.0
    used_fuzzy = False
    exact_title_tokens = 0
    hit_field_keys: set[str] = set()

    for tok in toks:
        tok_best_score = -1.0
        tok_best_field: _Field | None = None
        tok_best_match: _TokenMatch | None = None
        for f in fields:
            if not f.text.strip():
                continue
            m = _match_token(tok, f.normalized, f.compact)
            if m is None:
                continue
            s = m.quality * f.weight
            if s > tok_best_score:
                tok_best_score = s
                tok_best_field = f
                tok_best_match = m
            if f.key == SCOPE_IMAGE and s > best_image_score:
                best_image_score = s
                best_image_kind = "image" if f.kind == SCOPE_IMAGE else f.kind
                part_label = f.label or "图片："
                best_image_snippet = _make_snippet(part_label, f.display, tok, m)
        if tok_best_field is None or tok_best_match is None:
            return None
        total += tok_best_score
        hit_field_keys.add(tok_best_field.key)
        if tok_best_field.key == SCOPE_TITLE and tok_best_match.exact:
            exact_title_tokens += 1
        if tok_best_match.fuzzy:
            used_fuzzy = True
        if tok_best_score > best_score:
            best_score = tok_best_score
            best_field = tok_best_field.key
            best_fuzzy = tok_best_match.fuzzy

    # 多域同时命中加一点分；标题整词精确命中再加一点
    if len(hit_field_keys) > 1:
        total += 0.18 * (len(hit_field_keys) - 1)
    if exact_title_tokens > 0:
        total += 0.35 * exact_title_tokens

    return SearchHit(
        note=note,
        score=total,
        field=best_field,
        image_kind=best_image_kind if best_image_snippet else "",
        image_snippet=best_image_snippet,
        fuzzy=used_fuzzy or best_fuzzy,
        image_labels=list(info.labels),
    )


# ------------------------------------------------------------------ 匹配算法

def _match_token(token: str, n_text: str, c_text: str) -> _TokenMatch | None:
    n_tok = normalize(token)
    if not n_tok:
        return None
    # 1) 原样包含（忽略大小写/全半角）
    plain = n_text.find(n_tok)
    if plain >= 0:
        return _TokenMatch(1.0, True, False, plain)

    c_tok = compact(n_tok)
    if not c_tok:
        return None
    # 2) 去标点/空格后包含（「数据 分析」也能中「数据-分析」「数据\n分析」）
    c_idx = c_text.find(c_tok)
    if c_idx >= 0:
        return _TokenMatch(0.94, True, False, c_idx)

    # 3) 顺序缩写 / 跳字：「数分」→「数据分析」，限制在短跨度内避免满篇乱配
    if len(c_tok) >= 2:
        span = subsequence_span(c_tok, c_text)
        if 0 < span <= len(c_tok) * 5 + 3:
            density = len(c_tok) / max(span, len(c_tok))
            return _TokenMatch(0.62 + 0.10 * density, False, True, -1)

    # 4) 错别字 / 漏字 / 多字容错：对 3 字以上词做近似子串匹配（距离 1；7 字以上允许 2）
    if len(c_tok) >= 3:
        max_dist = 2 if len(c_tok) >= 7 else 1
        d = approx_substring_distance(c_text, c_tok, max_dist)
        if d <= max_dist:
            return _TokenMatch(0.74 if d <= 1 else 0.66, False, True, -1)
    return None


def subsequence_span(needle: str, hay: str) -> int:
    """子序列匹配，返回最短跨度的字符长度（找不到返回 -1）。"""
    if not needle or len(needle) > len(hay):
        return -1
    best = None
    first = needle[0]
    start = hay.find(first)
    while start >= 0:
        ni = 1
        hi = start + 1
        while ni < len(needle) and hi < len(hay):
            if hay[hi] == needle[ni]:
                ni += 1
            hi += 1
        if ni < len(needle):
            break
        span = hi - start
        if best is None or span < best:
            best = span
        if best == len(needle):
            break
        start = hay.find(first, start + 1)
    return -1 if best is None else best


def approx_substring_distance(text: str, token: str, max_dist: int) -> int:
    """近似子串匹配：token 与 text 任意子串的最小编辑距离（Sellers 算法）。"""
    m = len(token)
    if m == 0:
        return 0
    if max_dist < 0:
        return max_dist + 1
    if len(text) < m - max_dist:
        return max_dist + 1
    prev = list(range(m + 1))
    cur = [0] * (m + 1)
    best = max_dist + 1
    for i in range(1, len(text) + 1):
        cur[0] = 0
        ch = text[i - 1]
        for j in range(1, m + 1):
            cost = 0 if ch == token[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
        if cur[m] < best:
            best = cur[m]
        if best == 0:
            return 0
        prev, cur = cur, prev
    return best


# ------------------------------------------------------------------ 文本处理与片段

def normalize(raw: str) -> str:
    try:
        nfkc = unicodedata.normalize("NFKC", raw or "")
    except Exception:  # noqa: BLE001
        nfkc = raw or ""
    return nfkc.lower()


def compact(raw: str) -> str:
    return _NON_WORD.sub("", normalize(raw))


def _make_snippet(prefix: str, display: str, token: str, match: _TokenMatch) -> str:
    flat = _WS.sub(" ", str(display or "")).strip()
    if not flat:
        return ""
    n_flat = normalize(flat)
    n_tok = normalize(token)
    max_len = 52
    center = n_flat.find(n_tok)
    if center < 0:
        c_flat = compact(n_flat)
        ci = c_flat.find(compact(n_tok))
        if ci >= 0:
            ratio = 0.0 if not c_flat else ci / len(c_flat)
            center = int(ratio * len(flat))
            center = max(0, min(center, len(flat)))
    if center < 0 or (match.fuzzy and n_flat.find(n_tok) < 0):
        if len(flat) > max_len:
            snippet = flat[:max_len].rstrip() + "…"
        else:
            snippet = flat
    else:
        frm = max(0, center - 14)
        to = min(len(flat), center + max_len - 14)
        snippet = (("…" if frm > 0 else "") + flat[frm:to].strip()
                   + ("…" if to < len(flat) else ""))
    return prefix + snippet