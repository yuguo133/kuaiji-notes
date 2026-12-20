# -*- coding: utf-8 -*-
"""小工具运行器（独立子进程）：把 matplotlib 代码 / 表格数据渲染成 PNG。

只依赖标准库 + matplotlib（+ numpy），不 import app 包内任何模块，父进程可以把它当脚本直接跑：

    python tools_runner.py chart <code.py> <out.png> [dpi]
    python tools_runner.py table <data.json> <out.png> [dpi]

退出码 0 成功；非 0 失败，stderr 是一段给人看的报错（中文说明或用户代码的 traceback）。
"""
from __future__ import annotations

import json
import sys
import traceback
import unicodedata
import warnings


def _setup_matplotlib():
    """Agg 后端 + 蓝白主题默认样式 + 中文字体，返回 pyplot。"""
    import matplotlib
    matplotlib.use("Agg", force=True)
    warnings.filterwarnings("ignore")
    from matplotlib import rcParams
    rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Microsoft YaHei", "Microsoft YaHei UI", "SimHei",
                            "DengXian", "Arial Unicode MS", "DejaVu Sans"],
        "axes.unicode_minus": False,
        "figure.facecolor": "#FFFFFF",
        "savefig.facecolor": "#FFFFFF",
        "axes.facecolor": "#FFFFFF",
        "axes.edgecolor": "#C9D6E8",
        "axes.linewidth": 0.9,
        "axes.labelcolor": "#2B3A4D",
        "axes.titlecolor": "#0D1726",
        "xtick.color": "#5A6B7F",
        "ytick.color": "#5A6B7F",
        "text.color": "#2B3A4D",
        "grid.color": "#E3EAF3",
        "grid.linestyle": "--",
        "grid.linewidth": 0.8,
        "axes.grid": True,
        "axes.axisbelow": True,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "legend.frameon": False,
        "font.size": 11,
        "figure.dpi": 110,
        "savefig.dpi": 150,
    })
    import matplotlib.pyplot as plt
    return plt


def run_chart(code_path: str, out_path: str, dpi: int) -> int:
    """执行用户写的 matplotlib 代码，把最后一张图存成 PNG。"""
    plt = _setup_matplotlib()
    import numpy as np

    # 不弹窗：plt.show()/plt.pause() 都变空操作，运行结束统一保存最后一张图
    plt.show = lambda *a, **k: None
    plt.pause = lambda *a, **k: None

    with open(code_path, "r", encoding="utf-8-sig") as f:
        code = f.read()
    if not code.strip():
        sys.stderr.write("代码是空的，先写几行绘图代码。\n")
        return 1

    ns = {"__name__": "__main__", "__file__": code_path,
          "plt": plt, "np": np, "numpy": np}
    try:
        import pandas as pd          # 装了就能直接用 pd；没装不影响
    except Exception:                # noqa: BLE001
        pass
    else:
        ns["pd"] = pd

    try:
        compiled = compile(code, "你的代码.py", "exec")
        exec(compiled, ns)
    except SystemExit as e:          # noqa: BLE001
        code_val = e.code
        if code_val not in (0, None):
            sys.stderr.write(f"代码里调用了 exit({code_val!r})，中途退出，没有生成图像。\n")
        # exit(0) 继续走下面的「有没有图」判断
    except BaseException:            # noqa: BLE001
        etype, evalue, tb = sys.exc_info()
        frames = [fr for fr in traceback.extract_tb(tb)
                  if not str(fr.filename).replace("\\", "/").endswith("tools_runner.py")]
        if frames:
            sys.stderr.write("Traceback (most recent call last):\n")
            sys.stderr.write("".join(traceback.format_list(frames)))
        sys.stderr.write("".join(traceback.format_exception_only(etype, evalue)))
        return 1

    try:
        fignums = plt.get_fignums()
        if not fignums:
            sys.stderr.write(
                "没有生成任何图像：代码里要用 plt.figure() / plt.subplots() 画图，"
                "比如 plt.plot([1, 2, 3]) 再 plt.show()。\n")
            return 1
        fig = plt.figure(fignums[-1])
        fig.savefig(out_path, dpi=dpi, bbox_inches="tight", pad_inches=0.18,
                    facecolor=fig.get_facecolor() or "#FFFFFF")
        plt.close("all")
    except Exception:                # noqa: BLE001
        etype, evalue, tb = sys.exc_info()
        frames = [fr for fr in traceback.extract_tb(tb)
                  if not str(fr.filename).replace("\\", "/").endswith("tools_runner.py")]
        if frames:
            sys.stderr.write("保存图像时出错：\n")
            sys.stderr.write("".join(traceback.format_list(frames)))
        sys.stderr.write("".join(traceback.format_exception_only(etype, evalue)))
        return 1
    return 0


# ============================================================ Excel 表格 → PNG

def _dlen(s) -> int:
    """显示宽度：中文/全角算 2，其它算 1。"""
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in str(s))


def run_table(data_path: str, out_path: str, dpi: int) -> int:
    """把 JSON 里的表格渲染成蓝白主题 PNG。"""
    plt = _setup_matplotlib()
    try:
        with open(data_path, "r", encoding="utf-8") as f:
            payload = json.load(f)
    except Exception as e:           # noqa: BLE001
        sys.stderr.write(f"表格数据读不出来：{e}\n")
        return 1

    raw_rows = payload.get("rows") or []
    has_header = bool(payload.get("has_header", True))
    caption = str(payload.get("caption") or "").strip()

    # 清洗：单元格转字符串、压掉换行；丢掉全空的行 / 列
    grid: list[list[str]] = []
    for r in raw_rows:
        cells = [" ".join(str(c if c is not None else "").split()) for c in (r or [])]
        if any(c for c in cells):
            grid.append(cells)
    if not grid:
        sys.stderr.write("表格是空的：先填几格数据，或导入一个 Excel / CSV 文件。\n")
        return 1
    ncol = max(len(r) for r in grid)
    grid = [r + [""] * (ncol - len(r)) for r in grid]
    keep = [j for j in range(ncol) if any(r[j] for r in grid)]
    grid = [[r[j] for j in keep] for r in grid]
    ncol = len(grid[0]) if grid else 0

    if len(grid) > 60:
        sys.stderr.write(f"表格行数太多（{len(grid)} 行），一张图最多 60 行，先删掉多余的行使。\n")
        return 1
    if ncol > 12:
        sys.stderr.write(f"表格列数太多（{ncol} 列），一张图最多 12 列，先删掉多余的列。\n")
        return 1
    if has_header and len(grid) < 2:
        has_header = False           # 只有一行时不分表头，整行当数据画出来

    header = grid[0] if has_header else None
    data = grid[1:] if has_header else grid

    # 列宽：按每列最长文字的显示宽度分配，最少 4 个单位
    units = [max(4, min(36, max(_dlen(r[j]) for r in grid))) for j in range(ncol)]
    fig_w = max(4.6, min(12.0, sum(units) * 0.105 + 0.8))
    total_rows = len(data) + (1 if header else 0)
    fig_h = max(2.0, total_rows * 0.42 + (0.72 if caption else 0) + 0.32)

    fig = plt.figure(figsize=(fig_w, fig_h), dpi=dpi)
    if caption:
        fig.text(0.5, 0.982, caption, ha="center", va="top", fontsize=14.5,
                 fontweight="bold", color="#0D1726")
        top_frac = 1.0 - (0.68 / fig_h)
    else:
        top_frac = 0.985
    bottom = 0.02
    ax = fig.add_axes([0.02, bottom, 0.96, max(0.25, top_frac - bottom)])
    ax.axis("off")

    tbl = ax.table(cellText=data, colLabels=header, cellLoc="center", loc="center",
                   colWidths=[u / sum(units) for u in units])
    tbl.auto_set_font_size(False)
    fs = 11.5 if ncol <= 5 else (10.0 if ncol <= 8 else 8.8)
    tbl.set_fontsize(fs)
    row_h = (1.0 / total_rows) * 0.94
    for (r, c), cell in tbl.get_celld().items():
        cell.set_edgecolor("#D5E0EE")
        cell.set_linewidth(0.9)
        cell.set_height(row_h)
        if header and r == 0:
            cell.set_facecolor("#E8F0FF")
            cell.set_text_props(color="#1A5FE8", fontweight="bold")
        else:
            data_idx = r - (1 if header else 0)
            cell.set_facecolor("#FFFFFF" if data_idx % 2 == 0 else "#F6F9FE")
            cell.set_text_props(color="#2B3A4D")

    fig.savefig(out_path, dpi=dpi, bbox_inches="tight", pad_inches=0.22, facecolor="#FFFFFF")
    plt.close("all")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 4:
        sys.stderr.write("用法：tools_runner.py chart|table <输入文件> <输出 PNG> [dpi]\n")
        return 2
    mode, src, out = argv[1], argv[2], argv[3]
    try:
        dpi = int(argv[4]) if len(argv) > 4 else 150
    except ValueError:
        dpi = 150
    dpi = max(72, min(300, dpi))
    if mode == "chart":
        return run_chart(src, out, dpi)
    if mode == "table":
        return run_table(src, out, dpi)
    sys.stderr.write(f"不认识的模式：{mode}\n")
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except SystemExit:
        raise
    except Exception:                # noqa: BLE001
        traceback.print_exc()
        sys.exit(1)