# -*- coding: utf-8 -*-
"""记笔记「小工具」的父进程入口：Python 图表 / Excel 表格 / 数学公式。

- 所有渲染都交给独立子进程 tools_runner.py：用户代码写错、死循环、matplotlib 首帧慢，
  都不会卡住或拖垮界面；子进程用安装目录自带的 python，不依赖系统 Python。
- 表格解析（.xlsx/.csv/.tsv、剪贴板 TSV）在这一层做，读出来统一成 list[list[str]]。
"""
from __future__ import annotations

import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .db import data_dir

MAX_TABLE_ROWS = 60
MAX_TABLE_COLS = 12


class ToolError(Exception):
    """给人看的错误：界面直接把 str(e) 显示在状态区。"""


# ============================================================ 进程调用

def app_root() -> Path:
    return Path(__file__).resolve().parent.parent


def python_exe() -> str:
    """找到带 matplotlib 的 python：优先安装目录自带的 python\\python.exe。"""
    exe = Path(sys.executable)
    if exe.name.lower() == "python.exe" and exe.is_file():
        return str(exe)
    cand = app_root() / "python" / "python.exe"
    if cand.is_file():
        return str(cand)
    return str(exe)


def _runner_script() -> Path:
    return Path(__file__).resolve().with_name("tools_runner.py")


def _clip(text: str, limit: int = 1400) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return "…" + text[-limit:]


def _execute(mode: str, suffix: str, payload: bytes, dpi: int, timeout: float) -> bytes:
    """把输入写进临时目录 → 子进程渲染 → 读回 PNG 字节；临时目录用完即删。"""
    work = Path(tempfile.mkdtemp(prefix="kuaiji_tool_"))
    try:
        src = work / f"input{suffix}"
        src.write_bytes(payload)
        out = work / "out.png"
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["MPLBACKEND"] = "Agg"
        try:
            cache = data_dir() / "mplcache"
            cache.mkdir(parents=True, exist_ok=True)
            env["MPLCONFIGDIR"] = str(cache)
        except OSError:
            env["MPLCONFIGDIR"] = str(work)
        cmd = [python_exe(), str(_runner_script()), mode, str(src), str(out),
               str(int(dpi))]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        try:
            proc = subprocess.run(
                cmd, cwd=str(work), env=env, capture_output=True,
                timeout=timeout, creationflags=flags)
        except subprocess.TimeoutExpired:
            raise ToolError(
                f"运行超时（超过 {int(timeout)} 秒）：代码里可能有死循环或计算量太大，先简化一下。"
            ) from None
        except OSError as e:
            raise ToolError(f"启动绘图进程失败：{e}") from None
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", "replace").strip()
            if not err:
                err = f"运行失败（退出码 {proc.returncode}）"
            raise ToolError(_clip(err))
        if not out.is_file() or out.stat().st_size == 0:
            raise ToolError("运行结束了但没有生成图片，检查一下代码里是否画了图（plt.plot / plt.show）。")
        return out.read_bytes()
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_chart_code(code: str, dpi: int = 150, timeout: float = 30.0) -> bytes:
    """跑一段 matplotlib 代码，返回生成图表的 PNG 字节。"""
    if not (code or "").strip():
        raise ToolError("代码是空的，先写几行绘图代码。")
    return _execute("chart", ".py", code.encode("utf-8"), dpi, timeout)


def render_table(rows: list[list[str]], has_header: bool = True, caption: str = "",
                 dpi: int = 150, timeout: float = 25.0) -> bytes:
    """把表格行渲染成蓝白主题 PNG（表头 + 斑马纹），返回字节。"""
    if not rows:
        raise ToolError("表格是空的：先填几格数据，或导入一个 Excel / CSV 文件。")
    payload = {"rows": rows, "has_header": bool(has_header), "caption": caption or ""}
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return _execute("table", ".json", data, dpi, timeout)


# ============================================================ 表格解析（Excel / CSV / 剪贴板）

def _cell_str(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return f"{v:.10g}"
    if hasattr(v, "isoformat"):
        try:
            return v.isoformat(sep=" ") if hasattr(v, "hour") else v.isoformat()
        except TypeError:
            try:
                return v.isoformat()
            except Exception:       # noqa: BLE001
                pass
    return str(v)


def _trim(rows: list[list[str]], truncated: bool = False) -> dict:
    rows = [[" ".join(str(c).split()) for c in r] for r in rows]
    rows = [r for r in rows if any(c for c in r)]
    if not rows:
        return {"rows": [], "truncated": truncated}
    # 去掉每行尾部空单元格，再按最长行补齐
    rows = [r[:] for r in rows]
    for r in rows:
        while r and not r[-1]:
            r.pop()
    ncol = max((len(r) for r in rows), default=0)
    rows = [r + [""] * (ncol - len(r)) for r in rows]
    # 去掉整列都空的列
    keep = [j for j in range(ncol) if any(r[j] for r in rows)]
    rows = [[r[j] for j in keep] for r in rows]
    return {"rows": rows, "truncated": truncated}


def _read_xlsx(p: Path) -> dict:
    try:
        from openpyxl import load_workbook
    except Exception:               # noqa: BLE001
        raise ToolError("缺少读取 Excel 的 openpyxl，确认用的是快记自带的 Python。") from None
    try:
        wb = load_workbook(str(p), read_only=True, data_only=True)
    except Exception as e:          # noqa: BLE001
        raise ToolError(f"这个 Excel 文件打不开：{e}") from None
    try:
        ws = wb.active
        if ws is None:
            raise ToolError("这个 Excel 里没有可读的工作表。")
        rows: list[list[str]] = []
        truncated = False
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= MAX_TABLE_ROWS:
                truncated = True
                break
            cells = [_cell_str(v) for v in row]
            if len(cells) > MAX_TABLE_COLS:
                cells = cells[:MAX_TABLE_COLS]
                truncated = True
            rows.append(cells)
    finally:
        try:
            wb.close()
        except Exception:           # noqa: BLE001
            pass
    res = _trim(rows, truncated)
    if not res["rows"]:
        raise ToolError("这个 Excel 表格是空的（第一个工作表里没读到内容）。")
    return res


def _parse_delimited(text: str) -> dict:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    if not lines:
        return {"rows": [], "truncated": False}
    first = lines[0]
    if "\t" in text:
        raw = [ln.split("\t") for ln in lines]
    else:
        delim = ","
        if first.count(";") > first.count(","):
            delim = ";"
        raw = list(csv.reader(io.StringIO(text), delimiter=delim))
    truncated = False
    if len(raw) > MAX_TABLE_ROWS:
        raw = raw[:MAX_TABLE_ROWS]
        truncated = True
    if raw and max((len(r) for r in raw), default=0) > MAX_TABLE_COLS:
        raw = [r[:MAX_TABLE_COLS] for r in raw]
        truncated = True
    return _trim(raw, truncated)


def _read_csv(p: Path) -> dict:
    raw = None
    for enc in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            raw = p.read_text(encoding=enc)
            break
        except (UnicodeDecodeError, UnicodeError):
            continue
    if raw is None:
        raise ToolError("这个 CSV 文件的编码认不出来（试过 UTF-8 / GBK）。")
    res = _parse_delimited(raw)
    if not res["rows"]:
        raise ToolError("这个 CSV 是空的。")
    return res


def read_table_file(path: str) -> dict:
    """读 .xlsx / .xlsm / .csv / .tsv → {"rows": [[str]], "truncated": bool}。"""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        return _read_xlsx(p)
    if ext in (".csv", ".tsv", ".txt"):
        return _read_csv(p)
    if ext == ".xls":
        raise ToolError("旧版 .xls 不支持：请在 Excel / WPS 里「另存为 .xlsx」或导出 CSV 再导入。")
    raise ToolError("只支持 .xlsx / .xlsm / .csv / .tsv 文件。")


def parse_clipboard_table(text: str) -> list[list[str]]:
    """解析从 Excel / WPS 复制出来的 TSV（或 CSV 文本）→ list[list[str]]。"""
    if not (text or "").strip():
        raise ToolError("剪贴板里没有表格文字：先在 Excel / WPS 里选中区域复制，再点「粘贴 Excel 内容」。")
    res = _parse_delimited(text)
    if not res["rows"]:
        raise ToolError("剪贴板里的内容解析不出表格。")
    return res["rows"]


def rows_to_tsv(rows: list[list[str]]) -> str:
    return "\n".join("\t".join(str(c) for c in r) for r in rows)


# ============================================================ 代码模板

TEMPLATES: list[tuple[str, str]] = [
    ("折线图", r'''months = ["1月", "2月", "3月", "4月", "5月", "6月"]
sales = [32, 45, 41, 58, 64, 72]

fig, ax = plt.subplots(figsize=(7.5, 4.2))
ax.plot(months, sales, color="#1A5FE8", linewidth=2.4, marker="o", markersize=6)
ax.fill_between(range(len(months)), sales, color="#1A5FE8", alpha=0.08)
for i, y in enumerate(sales):
    ax.annotate(str(y), (i, y), textcoords="offset points", xytext=(0, 9),
                ha="center", fontsize=9, color="#1A5FE8")
ax.set_title("上半年销量趋势", fontsize=14, pad=12, fontweight="bold")
ax.set_xlabel("月份")
ax.set_ylabel("销量（件）")
plt.tight_layout()
plt.show()
'''),
    ("柱状图", r'''subjects = ["语文", "数学", "英语", "物理", "化学"]
scores = [112, 131, 126, 85, 90]
colors = ["#1A5FE8", "#3D7BF0", "#5B8FF9", "#8AB4FF", "#B7CFFF"]

fig, ax = plt.subplots(figsize=(7.5, 4.2))
bars = ax.bar(subjects, scores, color=colors, width=0.58)
ax.bar_label(bars, padding=4, fontsize=10, color="#2B3A4D")
ax.set_title("各科成绩对比", fontsize=14, pad=12, fontweight="bold")
ax.set_ylabel("分数")
ax.grid(axis="x", visible=False)
plt.tight_layout()
plt.show()
'''),
    ("散点图 + 拟合线", r'''rng = np.random.default_rng(7)
x = rng.uniform(0, 10, 40)
y = 2.1 * x + 3 + rng.normal(0, 2.2, 40)
k, b = np.polyfit(x, y, 1)

fig, ax = plt.subplots(figsize=(7.5, 4.2))
ax.scatter(x, y, s=30, color="#1A5FE8", alpha=0.75, label="样本点")
xs = np.linspace(0, 10, 100)
ax.plot(xs, k * xs + b, color="#FF7A45", linewidth=2.2,
        label=f"拟合：y = {k:.2f}x + {b:.2f}")
ax.set_title("变量关系与线性拟合", fontsize=14, pad=12, fontweight="bold")
ax.set_xlabel("x")
ax.set_ylabel("y")
ax.legend()
plt.tight_layout()
plt.show()
'''),
    ("饼图 / 环形图", r'''labels = ["学习", "工作", "生活", "运动"]
sizes = [40, 25, 20, 15]
colors = ["#1A5FE8", "#3D7BF0", "#5B8FF9", "#8AB4FF"]

fig, ax = plt.subplots(figsize=(6.4, 4.6))
wedges, texts, autotexts = ax.pie(
    sizes, labels=labels, autopct="%1.0f%%", colors=colors, startangle=90,
    pctdistance=0.77,
    wedgeprops=dict(width=0.42, edgecolor="#FFFFFF", linewidth=2))
for t in autotexts:
    t.set_color("#FFFFFF")
    t.set_fontsize(9.5)
    t.set_fontweight("bold")
ax.set_title("时间分配", fontsize=14, pad=12, fontweight="bold")
plt.tight_layout()
plt.show()
'''),
    ("热力图", r'''data = np.array([[3, 5, 8, 6, 4],
                 [4, 7, 9, 8, 5],
                 [2, 4, 6, 7, 3],
                 [5, 8, 7, 9, 6]])
days = ["周一", "周二", "周三", "周四", "周五"]
weeks = ["第1周", "第2周", "第3周", "第4周"]

fig, ax = plt.subplots(figsize=(6.8, 4.2))
im = ax.imshow(data, cmap="Blues")
ax.set_xticks(range(len(days)))
ax.set_xticklabels(days)
ax.set_yticks(range(len(weeks)))
ax.set_yticklabels(weeks)
ax.grid(False)
for i in range(len(weeks)):
    for j in range(len(days)):
        dark = data[i, j] > data.max() * 0.72
        ax.text(j, i, str(data[i, j]), ha="center", va="center",
                color="#FFFFFF" if dark else "#0D1726", fontsize=10)
fig.colorbar(im, ax=ax, shrink=0.82)
ax.set_title("学习时长热力图（小时）", fontsize=14, pad=12, fontweight="bold")
plt.tight_layout()
plt.show()
'''),
    ("函数曲线", r'''x = np.linspace(-2 * np.pi, 2 * np.pi, 400)

fig, ax = plt.subplots(figsize=(7.5, 4.0))
ax.plot(x, np.sin(x), color="#1A5FE8", linewidth=2.2, label="sin(x)")
ax.plot(x, np.cos(x), color="#FF7A45", linewidth=2.2, label="cos(x)")
ax.axhline(0, color="#8194A8", linewidth=0.9)
ax.set_title("三角函数曲线", fontsize=14, pad=12, fontweight="bold")
ax.legend()
plt.tight_layout()
plt.show()
'''),
    ("数学公式（mathtext）", r'''# 用 matplotlib 自带的 mathtext 写 LaTeX 公式（不用装 TeX）
# r"..." 里的 \frac、\sqrt、\sum、\int 照常写
formula = r"$x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}$"

fig = plt.figure(figsize=(6.4, 1.8))
fig.text(0.5, 0.5, formula, ha="center", va="center", fontsize=30, color="#0D1726")
plt.axis("off")
plt.show()
'''),
    ("空白模板", r'''# 直接在下面写 matplotlib 代码：plt、np 已经准备好，不用 import
# 画完记得 plt.show()，运行时会自动把最后一张图存成 PNG
fig, ax = plt.subplots(figsize=(7.5, 4.2))
ax.plot([1, 2, 3, 4], [2, 4, 3, 5], color="#1A5FE8", linewidth=2)
ax.set_title("标题")
plt.tight_layout()
plt.show()
'''),
]


def template_code(name: str) -> str:
    for n, code in TEMPLATES:
        if n == name:
            return code
    return TEMPLATES[-1][1]