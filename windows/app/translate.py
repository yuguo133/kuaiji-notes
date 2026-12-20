"""本地离线翻译：CTranslate2 + SentencePiece，英→中 / 中→英 双向。

流水线（v2）：

1. **规整输入**：全角数字/字母转半角、NBSP 归一、行内空白折叠。
2. **保护不可翻片段**：URL、邮箱、行内代码、路径、版本号、带货币/百分号的数字、
   下划线标识符、常见技术名词，先换成 `@n@` 占位，翻完再换回来。占位符万一被
   模型丢了，这一块就退回"不保护"重翻 —— 宁可让模型看到原文，也不吞内容。
3. **按长度切块**（不再按句号切）：切点优先段落 → 句末 → 逗号 → 空格，且不切
   URL、括号、缩写（Dr./e.g./a.m.）、小数。整句进模型的效果明显好于拆句，
   v1 里 "Dr. Smith"→"医生。史密斯" 这类问题就是切句切的。
4. **一次 batch 送进 CT2**：beam 5 / length_penalty .9 / repetition_penalty 1.05 /
   no_repeat_ngram 3，压掉复读与幻觉。
5. **分方向后处理**：中文侧补全角标点、清 CJK 间距、修 `9: 30`；英文侧补半角与
   句首大写、修 `word ,` 这类空格。后处理在还原占位符**之前**做，免得动到 URL。
6. **LRU 缓存**：同一段原文再翻直接命中。

- 全程离线，不访问网络；
- 模型懒加载，第一次翻译时才读入内存；
- 后台线程封装 TranslationWorker，避免阻塞界面。
"""
from __future__ import annotations

import re
import threading
from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .i18n import tr

MODEL_ROOT = Path(__file__).resolve().parent / "models"
DIRECTIONS = ("en_zh", "zh_en")

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
_LATIN_RE = re.compile(r"[A-Za-z]")

_cache: dict[str, tuple] = {}
_cache_lock = threading.Lock()
# 正在跑的翻译次数。卸载模型前必须确认它是 0，否则会出现「一边翻一边 unload」——
# ctranslate2 的 Translator 支持多线程并发翻译，但不保证卸载时还有线程在用它。
# 锁的获取顺序固定为 _use_lock → _cache_lock，别反过来。
_use_lock = threading.Lock()
_in_flight = 0
_active_workers: set["TranslationWorker"] = set()

# ---- 解码参数 ----
BEAM_SIZE = 5
LENGTH_PENALTY = 0.9
REPETITION_PENALTY = 1.05
NO_REPEAT_NGRAM = 3
MAX_BATCH = 16

# ---- 切块 ----
MAX_CHUNK_CHARS = 260      # 一块最多多少字符
MIN_CHUNK_CHARS = 24       # 太短的块并到前一块，别把 "OK." 单独送模型

# ---- 译文缓存 ----
CACHE_SIZE = 256


class TranslateError(RuntimeError):
    """翻译失败（模型缺失、加载失败、推理异常等）。"""


# ======================================================================
# 一、不可翻片段保护
# ======================================================================
# 顺序敏感：URL 在路径前，邮箱在"@"占位前。
_PROTECT_PATTERNS = [
    ("url", re.compile(r"(?:https?|ftp)://[^\s，。；、）】」』》\"'<>]+")),
    ("email", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("code", re.compile(r"`[^`\n]+`")),
    ("winpath", re.compile(r"[A-Za-z]:\\[^\s，。；、）】」』》\"'<>，,;!?]*")),
    ("unixpath", re.compile(r"(?<![\w:])/(?:[\w.@+-]+/)+[\w.@+-]*")),
    ("version", re.compile(r"\bv\d+(?:\.\d+)+[-\w]*", re.IGNORECASE)),
    ("ident", re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b")),
    ("money", re.compile(r"[$¥€£]\s?\d[\d,]*(?:\.\d+)?")),
    ("yuan", re.compile(r"\d[\d,]*(?:\.\d+)?\s?(?:元|美元|欧元|块)")),
    ("percent", re.compile(r"\d[\d,]*(?:\.\d+)?\s?%")),
]
# 常见技术名词：保留原样比翻成中文更好读（"sentencepiece" 曾被翻成 "句子"）
KEEP_TERMS = [
    "python", "pyside6", "pyside", "pyqt", "ctranslate2", "sentencepiece",
    "argos", "ocr", "pdf", "api", "url", "json", "yaml", "markdown", "sql",
    "git", "docker", "linux", "windows", "macos", "android", "ios", "ffmpeg",
    "numpy", "pandas", "matplotlib", "qt",
]
_TERM_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(t) for t in KEEP_TERMS) + r")\b", re.IGNORECASE)

# 中文侧的高频术语：模型猜得离谱（"复读"→ repeat reading、"一次性"→ sex），
# 直接按词换成英文，只在 中→英 时生效。
GLOSSARY_ZH = {
    "一次性": "one-time",
    "占位符": "placeholder",
    "复读": "repetition",
    "切块": "chunking",
    "悬浮球": "floating ball",
    "深色模式": "dark mode",
    "蓝白配色": "blue-white palette",
    "截图识别": "screenshot OCR",
    "闪卡": "flashcard",
    "笔记库": "note library",
}
_GLOSSARY_RE = re.compile(
    "|".join(re.escape(k) for k in sorted(GLOSSARY_ZH, key=len, reverse=True)))

# 占位符：实测 Q0q 这种"字母-数字-字母"的小词在双向里几乎都能原样活下来
# （@0@ / [[0]] / <0> / %0% 在中→英里会被吃成 0、[0]、% 之类）。
# 三种写法轮着用：正文里本来就写着 Q0q 时换 Z0z，免得把用户原文当成占位符还原掉。
_MARK_STYLES = (("Q", "q"), ("Z", "z"), ("X", "x"))


def _mark_re(mark) -> re.Pattern:
    a, b = mark
    return re.compile(rf"(?<![A-Za-z0-9]){a}(\d+){b}(?![A-Za-z0-9])")


def _pick_mark(text: str):
    for mark in _MARK_STYLES:
        if not _mark_re(mark).search(text):
            return mark
    return _MARK_STYLES[0]
_ABBREV = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "etc", "inc",
    "ltd", "co", "no", "fig", "eq", "ref", "al", "approx", "dept", "est",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct",
    "nov", "dec", "mon", "tue", "wed", "thu", "fri", "sat", "sun",
    "e.g", "i.e", "a.m", "p.m", "u.s", "u.k", "ph.d",
}

# 全角 → 半角（只处理数字/字母/全角空格，避免动中文正文）
_FULLWIDTH_MAP = {
    ord("０"): "0", ord("１"): "1", ord("２"): "2", ord("３"): "3", ord("４"): "4",
    ord("５"): "5", ord("６"): "6", ord("７"): "7", ord("８"): "8", ord("９"): "9",
    ord("Ａ"): "A", ord("Ｂ"): "B", ord("Ｃ"): "C", ord("Ｄ"): "D", ord("Ｅ"): "E",
    ord("　"): " ",
}


def normalize_input(text: str) -> str:
    """统一换行、去 NBSP、全角数字转半角、折叠行内空白（保留换行结构）。"""
    s = (text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    s = s.translate(_FULLWIDTH_MAP)
    lines = [re.sub(r"[ \t]{2,}", " ", line).strip() for line in s.split("\n")]
    return "\n".join(lines).strip()


_CUR_MAP = {"元": "yuan", "块": "yuan", "美元": "dollars", "欧元": "euros"}


def _protect(text: str, spans: list[str], direction: str = "", mark=("Q", "q")) -> str:
    """把不可翻片段换成 Q0q，按出现顺序追加到 spans。

    中→英时金额单位顺手换成英文词，否则模型会把 "128 元" 直接吐成 "$128"。
    """
    out = text
    a, b = mark

    def _put(value):
        spans.append(value)
        return f"{a}{len(spans) - 1}{b}"

    if direction == "zh_en":
        out = _GLOSSARY_RE.sub(lambda m: _put(GLOSSARY_ZH[m.group(0)]), out)
    for name, pat in _PROTECT_PATTERNS + [("term", _TERM_RE)]:
        def _sub(m, _name=name):
            raw = m.group(0)
            if _name == "yuan" and direction == "zh_en":
                unit = raw[-2:] if raw[-2:] in _CUR_MAP else raw[-1:]
                num = raw[:-len(unit)].strip()
                return _put(f"{num} {_CUR_MAP.get(unit, unit)}")
            return _put(raw)
        out = pat.sub(_sub, out)
    return out


def _restore(text: str, spans: list[str], mark=("Q", "q")) -> str:
    """把 Q0q 换回原文。"""
    def _sub(m):
        i = int(m.group(1))
        return spans[i] if 0 <= i < len(spans) else m.group(0)
    return _mark_re(mark).sub(_sub, text)


def _lost_markers(masked: str, translated: str, mark=("Q", "q")) -> bool:
    rx = _mark_re(mark)
    want = {int(x) for x in rx.findall(masked)}
    got = {int(x) for x in rx.findall(translated)}
    return bool(want - got)


# ======================================================================
# 二、切块
# ======================================================================
def _is_abbrev(word: str) -> bool:
    w = word.lower().strip("(").strip()
    return w in _ABBREV or (len(w) <= 3 and w.replace(".", "") in _ABBREV)


def _sentence_ends(s: str) -> list[int]:
    """返回可切位置（在标点之后），跳过缩写与小数。"""
    ends: list[int] = []
    n = len(s)
    for i, ch in enumerate(s):
        if ch in "。！？!?；;":
            ends.append(i + 1)
            continue
        if ch != ".":
            continue
        prev = s[i - 1] if i else ""
        nxt = s[i + 1] if i + 1 < n else ""
        if prev.isdigit() and nxt.isdigit():
            continue
        j = i - 1
        while j >= 0 and not s[j].isspace():
            j -= 1
        if _is_abbrev(s[j + 1:i]):
            continue
        if nxt and not nxt.isspace() and nxt not in "”’\")]}":
            continue
        ends.append(i + 1)
    return ends


def _cut_points(s: str):
    strong = set(_sentence_ends(s))
    soft = {i + 1 for i, ch in enumerate(s) if ch in "，,、：:"}
    spaces = {i + 1 for i, ch in enumerate(s) if ch == " "}
    return sorted(strong | soft | spaces), strong


def split_chunks(text: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    """切成若干块：尽量句末断开，其次逗号，最后空格。"""
    s = text.strip()
    if not s:
        return []
    if len(s) <= limit:
        return [s]
    points, strong = _cut_points(s)
    chunks: list[str] = []
    start = 0
    while start < len(s):
        if len(s) - start <= limit:
            chunks.append(s[start:].strip())
            break
        cand = [p for p in points if start < p <= start + limit]
        if not cand:
            space = s.rfind(" ", start + MIN_CHUNK_CHARS, start + limit)
            cut = space + 1 if space > start else start + limit
        else:
            strong_cand = [p for p in cand if p in strong]
            cut = (strong_cand or cand)[-1]
        piece = s[start:cut].strip()
        if piece:
            chunks.append(piece)
        start = cut
        while start < len(s) and s[start].isspace():
            start += 1
    merged: list[str] = []
    for c in chunks:
        if merged and len(c) < MIN_CHUNK_CHARS and len(merged[-1]) + len(c) <= limit * 1.4:
            glued = "" if c[:1] in "，。！？；：,.;:!?）】" else " "
            merged[-1] = merged[-1] + glued + c
        else:
            merged.append(c)
    return merged


def split_sentences(text: str) -> list[str]:
    """按句切分（给外部/测试用）。"""
    text = (text or "").strip()
    if not text:
        return []
    out, start = [], 0
    for e in _sentence_ends(text):
        piece = text[start:e].strip()
        if piece:
            out.append(piece)
        start = e
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return out


# ======================================================================
# 三、后处理（在还原占位符之前做）
# ======================================================================
_PUNCT_TO_FW = {",": "，", ";": "；", ":": "：", "?": "？", "!": "！"}

# 模型的高频误译，按词修一下（都在中文侧，且只改明确的代码语境）
_ZH_FIX = [
    (re.compile(r"光束搜索"), "束搜索"),
    (re.compile(r"梁搜索"), "束搜索"),
    (re.compile(r"呼叫(?=使用|该|这个|此|函数|方法|接口)"), "调用"),
]


def _collapse_repeats(s: str, min_len: int = 6, max_len: int = 40) -> str:
    """折叠整段复读（模型偶尔会连吐同一句十几次）。"""
    for size in range(min_len, min(max_len, len(s) // 3) + 1):
        i = 0
        while i + size * 3 <= len(s):
            unit = s[i:i + size]
            k = 1
            while s[i + size * k:i + size * (k + 1)] == unit:
                k += 1
            if k >= 3:
                s = s[:i] + unit + s[i + size * k:]
            else:
                i += 1
    return s


def _tidy_zh(s: str) -> str:
    """中文侧：全角标点、CJK 间距、时间/小数空格、括号成对。"""
    s = s.replace("<unk>", "")
    for pat, rep in _ZH_FIX:
        s = pat.sub(rep, s)
    s = re.sub(r"(?<=\d)\s*([:：])\s*(?=\d)", r"\1", s)
    s = re.sub(r"(?<=\d)\s+\.\s*(?=\d)", ".", s)
    # URL / 邮箱里面的标点一律不动（重翻兜底时模型会直接吐出原文链接）
    locked = [False] * len(s)
    for m in re.finditer(r"(?:https?|ftp)://\S+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+", s):
        for k in range(m.start(), m.end()):
            locked[k] = True
    chars = []
    for i, ch in enumerate(s):
        prev = next((c for c in reversed(s[:i]) if not c.isspace()), "")
        nxt = s[i + 1] if i + 1 < len(s) else ""
        if locked[i]:
            chars.append(ch)
        elif ch in _PUNCT_TO_FW and (
            _CJK_RE.match(prev or "") or _CJK_RE.match(nxt or "")
            or (ch in ",;" and not (prev.isdigit() and nxt.isdigit()))
        ):
            chars.append(_PUNCT_TO_FW[ch])
        elif ch == "." and _CJK_RE.match(prev or "") and (not nxt or nxt.isspace()):
            chars.append("。")
        else:
            chars.append(ch)
    s = "".join(chars)
    s = re.sub(r"\(([^()]*[\u4e00-\u9fff][^()]*)\)", r"（\1）", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", s)
    s = re.sub(r"\s+(?=[，。！？；：、）】》”’])", "", s)
    s = re.sub(r"(?<=[（【《“‘])\s+", "", s)
    # 中英之间留一个空格（数字不拆，避免 "3 秒"）
    s = re.sub(r"(?<=[\u4e00-\u9fff])(?=[A-Za-z])", " ", s)
    s = re.sub(r"(?<=[A-Za-z])(?=[\u4e00-\u9fff])", " ", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    # "report_final(2). pdf" → "report_final(2).pdf"
    s = re.sub(
        r"(?<=[)\w])\.\s+(pdf|docx?|xlsx?|pptx?|png|jpe?g|gif|zip|txt|csv|md|json|exe|py|mp4|wav)\b",
        r".\1", s, flags=re.IGNORECASE)
    s = re.sub(r'(?<=["”])\s+(?=[\u4e00-\u9fff])', "", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\.(?=\s*$)", "。", s)
    if s and s[-1] == "." and _CJK_RE.search(s):
        s = s[:-1] + "。"
    return s.strip()


def _tidy_en(s: str) -> str:
    """英文侧：半角标点、标点后空格、句首大写、引号清理。"""
    s = s.replace("<unk>", "")
    s = (s.replace("，", ", ").replace("。", ". ").replace("；", "; ")
          .replace("：", ": ").replace("？", "? ").replace("！", "! ")
          .replace("（", " (").replace("）", ")").replace("、", ", "))
    s = s.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    s = re.sub(r"\b([ap])\s*\.\s*[mM]\s*\.", r"\1.m.", s)
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    s = re.sub(r"(?<![\d])([,;])(?![\s\d\"”’')])", r"\1 ", s)
    s = re.sub(r"(?<![\d])([.!?:])(?=[A-Za-z(])", r"\1 ", s)
    s = re.sub(r"\s+'(?=[,.;])", "'", s)
    s = re.sub(r"[ \t]{2,}", " ", s)
    # 收尾引号前的多余空格：'...tomorrow, " and' → '...tomorrow," and'
    # （只在引号后面还是小写/标点时动手，避免动到 'He said, "Let's'）
    s = re.sub(r'([,.;:!?])\s+(["”])(?=\s*[a-z,.;:!?])', r"\1\2", s)

    def _cap(m):
        # 句首大写，但跳过 Dr. / e.g. / p. 这类缩写后面
        before = s[:m.start(2)].rstrip()
        word = re.split(r"[\s(]", before[:-1])[-1].lower() if before.endswith(".") else ""
        if word in _ABBREV or (len(word) == 1 and word.isalpha()):
            return m.group(1) + m.group(2)
        return m.group(1) + m.group(2).upper()
    s = re.sub(r"(^|[.!?]\s+)([a-z])", _cap, s)
    s = re.sub(r"\b([apAP])\s*\.\s*([mM])\s*\.", lambda m: "a.m." if m.group(1).lower() == "a" else "p.m.", s)
    s = re.sub(r"\b([eEiI])\.\s*([gG])\.", lambda m: m.group(1).lower() + ".g.", s)
    s = re.sub(r"\b([eEiI])\.\s*([eE])\.", lambda m: m.group(1).lower() + ".e.", s)
    s = re.sub(r"\b([A-Za-z])\.\s*([A-Za-z])\.\s*([A-Za-z])\b\.", r"\1.\2.\3.", s)
    return s.strip()


def post_edit(text: str, direction: str) -> str:
    text = _collapse_repeats(text)
    return _tidy_zh(text) if direction == "en_zh" else _tidy_en(text)


_NUM_RE = re.compile(r"\d+(?:[.,]\d+)*")


def _repair_numbers(src: str, out: str) -> str:
    """把译文里的数字按顺序改回原文数字（模型常把 99.9 写成 999、9:30 写成 9: 30）。"""
    s_nums = _NUM_RE.findall(src or "")
    o_nums = _NUM_RE.findall(out or "")
    if not s_nums or len(s_nums) != len(o_nums):
        return out
    if s_nums == o_nums:
        return out
    it = iter(s_nums)
    return _NUM_RE.sub(lambda m: next(it), out)


def _tidy_final(text: str, direction: str = "en_zh", src: str = "") -> str:
    """还原占位符之后的收尾：清空白、补中英间距、按原文补句末标点。"""
    lines = [re.sub(r"[ \t]{2,}", " ", ln).strip() for ln in text.split("\n")]
    s = "\n".join(lines).strip()
    if not s:
        return s
    # 占位符还原后才露出来的文件名/扩展名，补一次去空格（"x(2). pdf" → "x(2).pdf"）
    s = re.sub(
        r"(?<=[)\w])\.\s+(pdf|docx?|xlsx?|pptx?|png|jpe?g|gif|zip|txt|csv|md|json|exe|py|mp4|wav)\b",
        r".\1", s, flags=re.IGNORECASE)
    if direction == "en_zh":
        # 中文旁边贴 URL / 邮箱时补一个空格（占位符还原发生在标点整理之后）
        s = re.sub(r"(?<=[\u4e00-\u9fff])(?=(?:https?|ftp)://|[\w.+-]+@)", " ", s)
        s = re.sub(
            r"((?:https?|ftp)://[^\s，。；、）】」』》\"'<>]+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+)"
            r"(?=[\u4e00-\u9fff])", r"\1 ", s)
    tail = (src or "").rstrip()[-1:]
    if direction == "en_zh" and s.endswith(".") and not s.endswith("..") and _CJK_RE.search(s):
        s = s[:-1] + "。"
    elif tail in "。！？.!?；;" and s[-1] not in "。！？.!?！？）】」』》\"'":
        s = s + ("。" if direction == "en_zh" else ".")
    return s


# ======================================================================
# 四、方向判断与模型加载
# ======================================================================
def model_dir(direction: str) -> Path:
    return MODEL_ROOT / direction


def models_available(direction: str | None = None) -> bool:
    dirs = [direction] if direction in DIRECTIONS else list(DIRECTIONS)
    for d in dirs:
        base = model_dir(d)
        if not (base / "model" / "model.bin").is_file():
            return False
        if not (base / "sentencepiece.model").is_file():
            return False
    return True


def _text_only(text: str) -> str:
    """去掉 URL/代码段再做语种判断，免得一条链接把方向带偏。"""
    s = text
    for name, pat in _PROTECT_PATTERNS:
        if name in ("url", "email", "code", "winpath", "unixpath", "version", "ident"):
            s = pat.sub(" ", s)
    return s


def detect_direction(text: str) -> str:
    """汉字占比 ≥30% 判为中文；两边都没文字返回空串。"""
    s = _text_only(text or "")
    cjk = len(_CJK_RE.findall(s))
    latin = len(_LATIN_RE.findall(s))
    if cjk == 0 and latin == 0:
        return ""
    return "zh_en" if cjk >= (cjk + latin) * 0.3 else "en_zh"


def direction_label(direction: str) -> str:
    if direction == "en_zh":
        return tr("英 → 中", "English → Chinese")
    if direction == "zh_en":
        return tr("中 → 英", "Chinese → English")
    return ""


def _load(direction: str):
    if direction not in DIRECTIONS:
        raise TranslateError(tr("不支持的翻译方向", "Unsupported translation direction"))
    with _cache_lock:
        hit = _cache.get(direction)
        if hit is not None:
            return hit
        base = model_dir(direction)
        if not models_available(direction):
            raise TranslateError(tr(
                "翻译模型未安装，无法离线翻译",
                "Translation model is not installed"))
        try:
            import ctranslate2
            import sentencepiece as spm
        except Exception as e:  # noqa: BLE001
            raise TranslateError(tr(
                f"翻译组件加载失败：{e}", f"Translation engine failed: {e}")) from e
        try:
            import json
            with open(base / "model" / "config.json", "r", encoding="utf-8") as f:
                cfg = json.load(f)
            translator = ctranslate2.Translator(
                str(base / "model"), device="cpu", compute_type="int8")
            # 直接把模型字节交给 SentencePiece：它在 Windows 下用 ANSI 接口打开
            # 路径，安装目录含中文时 model_file= 会报 "Not found ... Error #2"。
            with open(base / "sentencepiece.model", "rb") as spf:
                sp = spm.SentencePieceProcessor(model_proto=spf.read())
        except Exception as e:  # noqa: BLE001
            raise TranslateError(tr(
                f"翻译模型加载失败：{e}", f"Failed to load translation model: {e}")) from e
        _cache[direction] = (translator, sp, cfg)
        return _cache[direction]


def _encode(sp, cfg: dict, sentence: str) -> list[str]:
    """和 Argos 一致：补 source BOS 与 EOS（config 里 add_source_eos 为 true）。"""
    tokens = sp.encode(sentence, out_type=str)
    if cfg.get("add_source_bos") and cfg.get("bos_token"):
        tokens = [cfg["bos_token"]] + tokens
    if cfg.get("add_source_eos") and cfg.get("eos_token"):
        tokens = tokens + [cfg["eos_token"]]
    return tokens


def _decode(tokens: list[str]) -> str:
    # sentencepiece 的 ▁ 表示词首空格；直接拼接再替换，避免标点旁多出空格。
    return "".join(tokens).replace("▁", " ").strip()


# ======================================================================
# 五、主流程
# ======================================================================
def _run_batch(chunks: list[str], direction: str) -> list[str]:
    global _in_flight
    # 先登记再取模型：这样 release_models() 一定能看见「有人要用」，
    # 不会在加载到一半或推理途中把模型拆掉。
    with _use_lock:
        _in_flight += 1
    try:
        translator, sp, cfg = _load(direction)
        batch = [_encode(sp, cfg, c) for c in chunks]
        try:
            results = translator.translate_batch(
                batch,
                beam_size=BEAM_SIZE,
                max_batch_size=MAX_BATCH,
                length_penalty=LENGTH_PENALTY,
                repetition_penalty=REPETITION_PENALTY,
                no_repeat_ngram_size=NO_REPEAT_NGRAM,
            )
        except Exception as e:  # noqa: BLE001
            raise TranslateError(tr(f"翻译失败：{e}", f"Translation failed: {e}")) from e
        return [_decode(r.hypotheses[0]) if r.hypotheses else "" for r in results]
    finally:
        with _use_lock:
            _in_flight = max(0, _in_flight - 1)


def _switch_mark(text: str, src, dst) -> str:
    """把一种占位符写法整体换成另一种（Q0q → Z0z）。"""
    a, b = src
    c, d = dst

    def _sub(m):
        return f"{c}{m.group(1)}{d}"
    return _mark_re(src).sub(_sub, text)


def _retry_chunk(chunk: str, direction: str, mark):
    """占位符被模型吃掉时的补救阶梯，返回新的模型输出（仍带 mark），失败返回 None。

    1. 换一种占位符写法重翻（模型对不同写法宽容度不同）；
    2. 按句拆开逐句翻（一句里塞太多占位符最容易被吞）；
    3. 都不行才交给调用方"不保护"重翻。
    """
    for style in _MARK_STYLES:
        if style == mark:
            continue
        alt = _switch_mark(chunk, mark, style)
        try:
            out = _run_batch([alt], direction)[0]
        except TranslateError:
            return None
        if not _lost_markers(alt, out, style):
            return _switch_mark(out, style, mark)

    parts = split_sentences(chunk)
    if len(parts) > 1:
        try:
            outs = _run_batch(parts, direction)
        except TranslateError:
            return None
        if all(not _lost_markers(p, o, mark) for p, o in zip(parts, outs)):
            return ("" if direction == "en_zh" else " ").join(outs)
    return None


def _translate_paragraph(para: str, direction: str) -> str:
    spans: list[str] = []
    mark = _pick_mark(para)
    masked = _protect(para, spans, direction, mark)
    chunks = split_chunks(masked)
    if not chunks:
        return ""

    outs = _run_batch(chunks, direction)

    # 占位符丢了：先换写法/拆句补救，实在不行才退回"不保护"重翻
    retried: set[int] = set()
    for i, (c, o) in enumerate(zip(chunks, outs)):
        if not _lost_markers(c, o, mark):
            continue
        fixed = _retry_chunk(c, direction, mark)
        if fixed is not None:
            outs[i] = fixed
            continue
        try:
            outs[i] = _run_batch([_restore(c, spans, mark)], direction)[0]
            retried.add(i)
        except TranslateError:
            pass

    pieces = []
    for i, (c, o) in enumerate(zip(chunks, outs)):
        edited = post_edit(o, direction)          # 先修标点，再还原文
        piece = edited if i in retried else _restore(edited, spans, mark)
        piece = _repair_numbers(_restore(c, spans, mark), piece)
        if piece.strip():
            pieces.append(piece.strip())
    joiner = "" if direction == "en_zh" else " "
    return joiner.join(pieces)


_tr_lock = threading.Lock()
_TR_CACHE: "OrderedDict[tuple[str, str], str]" = OrderedDict()


def _cache_get(key):
    with _tr_lock:
        return _TR_CACHE.get(key)


def _cache_put(key, value):
    with _tr_lock:
        _TR_CACHE[key] = value
        _TR_CACHE.move_to_end(key)
        while len(_TR_CACHE) > CACHE_SIZE:
            _TR_CACHE.popitem(last=False)


def translate_text(text: str, direction: str | None = None) -> tuple[str, str]:
    """返回 (译文, 实际使用方向)。空文本返回 ("", direction)。"""
    raw = normalize_input(text)
    direction = direction or detect_direction(raw)
    if not raw:
        return "", direction or ""
    if direction not in DIRECTIONS:
        raise TranslateError(tr("没有可翻译的文字", "Nothing to translate"))

    key = (direction, raw)
    hit = _cache_get(key)
    if hit is not None:
        return hit, direction

    lines: list[str] = []
    for para in raw.split("\n"):
        para = para.strip()
        lines.append(_translate_paragraph(para, direction) if para else "")

    result = _tidy_final("\n".join(lines), direction, raw)
    _cache_put(key, result)
    return result, direction


def clear_cache() -> None:
    with _tr_lock:
        _TR_CACHE.clear()


class TranslationWorker(QThread):
    """在后台执行一次翻译；失败只回报文本，不影响调用方状态。"""

    ok = Signal(str, str)       # 译文, 方向
    failed = Signal(str)        # 失败原因

    def __init__(self, text: str, direction: str | None = None, parent=None):
        super().__init__(parent)
        self._text = text
        self._direction = direction

    def run(self):
        try:
            text, direction = translate_text(self._text, self._direction)
            self.ok.emit(text, direction)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


def models_loaded() -> bool:
    with _cache_lock:
        return bool(_cache)


def release_models() -> bool:
    """卸载已加载的翻译模型并清空缓存，下次翻译时重新加载。

    有翻译正在跑就直接放弃（返回 False）。调用方多半是「闲置 5 分钟自动卸载」，
    晚一轮再卸没有任何损失；反过来，在别人用模型时 unload，性质是原生层崩溃。
    """
    with _use_lock:
        if _in_flight > 0:
            return False
        with _cache_lock:
            items = list(_cache.values())
            _cache.clear()
    for translator, _sp, _cfg in items:
        try:
            translator.unload_model()
        except Exception:  # noqa: BLE001
            pass
    del items
    import gc

    gc.collect()
    return True


def start_translation(text: str, direction: str | None = None) -> TranslationWorker:
    worker = TranslationWorker(text, direction)
    _active_workers.add(worker)
    worker.finished.connect(lambda: _active_workers.discard(worker))
    worker.start()
    return worker


def shutdown_translation(wait_ms: int = 5000):
    """退出前等待后台翻译结束，避免 QThread 被销毁时仍在运行。"""
    for w in list(_active_workers):
        try:
            w.wait(wait_ms)
        except RuntimeError:
            pass
    _active_workers.clear()
    release_models()