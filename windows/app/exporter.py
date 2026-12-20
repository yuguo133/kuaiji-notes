"""单篇笔记导出：纯文本 / PDF / Markdown / 网页 HTML / Word(docx) / 印象笔记(enex)（含标题、日期、标签、可选原图）。

除 PDF / TXT 外的新格式都是纯 Python 拼装（docx 就是一个 zip + 几段 XML），
不依赖额外第三方库，安装包里自带的 Python 直接能跑。
"""
from __future__ import annotations

import base64
import hashlib
import html
import io
import os
import pathlib
import re
import shutil
import zipfile
from datetime import datetime, timezone
from xml.sax.saxutils import escape as _xml_escape

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QUrl
from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPdfWriter, QTextDocument

from .db import format_when
from .i18n import language, tr


def note_heading(note: dict) -> str:
    title = (note.get("title") or "").strip()
    if title:
        return title
    body = (note.get("body") or "").strip()
    first = body.splitlines()[0] if body else ""
    return first[:24] + ("…" if len(first) > 24 else "") or tr("无标题", "Untitled")


def note_meta_line(note: dict) -> str:
    meta = format_when(note.get("created_at", ""))
    tags = note.get("tags") or []
    if tags:
        meta += " · " + " ".join(f"#{t}" for t in tags)
    if note.get("spark"):
        meta += " · " + tr("灵光一现", "Spark")
    return meta


def _translation_text(note: dict) -> str:
    return (note.get("translation_text") or "").strip()


def note_plain_text(note: dict, bilingual: bool = False) -> str:
    parts = [note_heading(note), note_meta_line(note), "", (note.get("body") or "").strip()]
    translated = _translation_text(note)
    if bilingual and translated:
        parts += ["", tr("译文", "Translation"), translated,
                  tr("机器翻译，仅供参考", "Machine translation, for reference only")]
    return "\n".join(parts).rstrip() + "\n"


def safe_filename(s: str, max_len: int = 48) -> str:
    """标题 → 可用作默认文件名：去掉 Windows 非法字符与首尾的点/空格。"""
    s = " ".join((s or "").split())
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", s).strip(" .")
    s = s[:max_len].rstrip(" .")
    return s or tr("无标题", "Untitled")


def _html(note: dict, bilingual: bool = False, image_width_px: int | None = None) -> str:
    """生成排版用 HTML。

    PDF 走 QPdfWriter（默认 1200 DPI），Qt 把 CSS 里的 px 当**设备像素**解释，
    15px 落到纸上只有 1/80 英寸——正文会缩成看不见的小点。所以字号统一用 pt，
    图片宽度按打印区域的设备像素算好再塞进去。
    """
    title = html.escape(note_heading(note))
    body = html.escape(note.get("body") or "").replace("\n", "<br>")
    meta = html.escape(note_meta_line(note))
    img_html = ""
    path = note.get("image_path")
    if path and os.path.exists(path):
        src = html.escape(QUrl.fromLocalFile(os.path.abspath(path)).toString())
        width_attr = f' width="{int(image_width_px)}"' if image_width_px else ""
        img_html = f'<p><img src="{src}"{width_attr}></p>'
    trans_html = ""
    translated = _translation_text(note)
    if bilingual and translated:
        trans_body = html.escape(translated).replace("\n", "<br>")
        trans_html = f"""
      <div style="border-top:1px solid #E6EAF0; margin:20px 0 14px 0;"></div>
      <div style="color:#8A94A6; font-size:9pt; margin-bottom:8px;">{html.escape(tr("译文", "Translation"))}</div>
      <div style="font-size:11pt; line-height:150%; color:#3A4658;">{trans_body}</div>
      <div style="color:#8A94A6; font-size:9pt; margin-top:12px;">{html.escape(tr("机器翻译，仅供参考", "Machine translation, for reference only"))}</div>
        """
    return f"""
    <html><body style="font-family:'Noto Sans CJK SC','Microsoft YaHei',sans-serif; color:#1F2733;">
      <h2 style="margin:0 0 4px 0; font-size:18pt;">{title}</h2>
      <div style="color:#8A94A6; font-size:9pt; margin-bottom:16px;">{meta}</div>
      {img_html}
      <div style="font-size:11pt; line-height:150%;">{body}</div>
      {trans_html}
    </body></html>
    """


# ============================================================ 通用小工具

_XML_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _x(s: str) -> str:
    """XML / ENML 文本转义，并去掉 XML 1.0 不允许的控制字符。"""
    return _xml_escape(_XML_BAD.sub("", s or ""))


def _stamp(iso: str) -> str:
    """导出文件里统一用绝对时间（不跟着「今天 / 昨天」变）。"""
    iso = (iso or "").strip()
    if not iso:
        return ""
    try:
        return datetime.strptime(iso[:19], "%Y-%m-%d %H:%M:%S").strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso[:16].replace("T", " ")


def _tags(note: dict) -> list[str]:
    return [str(t).strip() for t in (note.get("tags") or []) if str(t).strip()]


def _category(note: dict) -> str:
    return (note.get("category") or "").strip()


def _due(note: dict) -> str:
    return (note.get("due_at") or note.get("due") or "").strip()


def _translation_lang(note: dict) -> str:
    return (note.get("translation_lang") or "").strip()


def _body_text(note: dict) -> str:
    """正文原样，只收掉首尾多余空行，不破坏段内缩进。"""
    return (note.get("body") or "").strip("\n")


def _png_bytes(note: dict) -> tuple[bytes, int, int] | None:
    """把原图解码后统一转成 PNG 字节（HTML / docx / enex 都内嵌这份），失败返回 None。"""
    path = note.get("image_path")
    if not path or not os.path.exists(path):
        return None
    img = QImage(path)
    if img.isNull():
        return None
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    ok = img.save(buf, "PNG")
    buf.close()
    if not ok:
        return None
    data = bytes(buf.data())
    return (data, img.width(), img.height()) if data else None


def local_image_href(note: dict) -> str | None:
    """剪贴板 Markdown 用：指向本机原图的 file:/// 链接。"""
    path = note.get("image_path")
    if not path or not os.path.exists(path):
        return None
    try:
        return pathlib.Path(os.path.abspath(path)).as_uri()
    except ValueError:
        return None


# ============================================================ Markdown（Obsidian / Notion / Typora / Logseq / 思源）

def _yaml_str(s: str) -> str:
    s = " ".join(str(s or "").split())
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _md_target(rel: str) -> str:
    """Markdown 链接目标：空格 / 括号转义，中文原样保留，外层尖括号避免被截断。"""
    t = rel.replace("\\", "/").replace(" ", "%20").replace("(", "%28").replace(")", "%29")
    return f"<{t}>"


def note_markdown(note: dict, bilingual: bool = False, image_href: str | None = None) -> str:
    """Markdown 文本：YAML front matter（Obsidian 的属性面板能读到）+ 标题 + 引用元信息 + 正文。

    image_href 有值时插入 `![原图](...)`；正文与译文都原样输出，不改写用户写的字。
    """
    heading = note_heading(note)
    tags = _tags(note)
    cat = _category(note)
    created = (note.get("created_at") or "").strip()
    updated = (note.get("updated_at") or "").strip()
    due = _due(note)

    lines = ["---", f"title: {_yaml_str(heading)}"]
    if created:
        lines.append(f"created: {_yaml_str(created[:19])}")
    if updated and updated[:19] != created[:19]:
        lines.append(f"updated: {_yaml_str(updated[:19])}")
    if cat:
        lines.append(f"category: {_yaml_str(cat)}")
    if tags:
        lines.append("tags:")
        lines += [f"  - {_yaml_str(t)}" for t in tags]
    if due:
        lines.append(f"due: {_yaml_str(due)}")
        lines.append("done: " + ("true" if note.get("todo_done") else "false"))
    lines += ["source: 快记", "---", "", f"# {heading}", ""]

    meta_bits = []
    stamp = _stamp(created)
    if stamp:
        meta_bits.append(stamp)
    if cat:
        meta_bits.append(cat)
    if due:
        meta_bits.append(tr("到期 ", "Due ") + due + ("（已完成）" if note.get("todo_done") else ""))
    tag_text = " ".join("#" + t.replace(" ", "-") for t in tags)
    if tag_text:
        meta_bits.append(tag_text)
    if meta_bits:
        lines.append("> " + " · ".join(meta_bits))
        lines.append("")

    if image_href:
        lines.append(f"![{tr('原图', 'Original image')}]({_md_target(image_href)})")
        lines.append("")

    lines.append(_body_text(note))

    translated = _translation_text(note)
    if bilingual and translated:
        lang = _translation_lang(note)
        head = tr("译文", "Translation") + (f"（{lang}）" if lang else "")
        lines += ["", "---", "", f"## {head}", "", translated.strip(), "",
                  f"> {tr('机器翻译，仅供参考', 'Machine translation, for reference only')}"]
    return "\n".join(lines).rstrip() + "\n"


def _write_md_asset(note: dict, md_path: str) -> str | None:
    """把原图复制到与 md 同级的 `<文件名>_assets/image.<ext>`，返回相对链接。"""
    src = note.get("image_path")
    if not src or not os.path.exists(src):
        return None
    stem = os.path.splitext(os.path.basename(md_path))[0]
    folder = stem + "_assets"
    dest_dir = os.path.join(os.path.dirname(os.path.abspath(md_path)), folder)
    try:
        os.makedirs(dest_dir, exist_ok=True)
    except OSError:
        return None
    ext = os.path.splitext(src)[1].lower()
    if re.fullmatch(r"\.[a-z0-9]{2,5}", ext or ""):
        dest = os.path.join(dest_dir, "image" + ext)
        try:
            if os.path.abspath(src) != os.path.abspath(dest):
                shutil.copyfile(src, dest)
            return f"{folder}/image{ext}"
        except OSError:
            return None
    png = _png_bytes(note)
    if not png:
        return None
    try:
        with open(os.path.join(dest_dir, "image.png"), "wb") as f:
            f.write(png[0])
    except OSError:
        return None
    return f"{folder}/image.png"


def export_markdown(note: dict, path: str, bilingual: bool = False) -> str:
    href = _write_md_asset(note, path)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(note_markdown(note, bilingual=bilingual, image_href=href))
    return path


# ============================================================ 网页 HTML（单文件自包含，图片内嵌）

_HTML_PAGE_CSS = """
html,body{margin:0;padding:0;background:#F4F7FB;}
body{padding:32px 16px;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif;}
.note{max-width:760px;margin:0 auto;background:#FFFFFF;border:1px solid #E3EAF3;border-radius:16px;padding:36px 40px 40px;box-shadow:0 6px 24px rgba(26,95,232,.06);}
@media (max-width:640px){body{padding:0;}.note{border:0;border-radius:0;padding:24px 18px;}}
@media print{body{padding:0;background:#fff;}.note{border:0;box-shadow:none;max-width:none;padding:0;}}
"""


def _text_blocks_html(text: str) -> str:
    """纯文本正文 → 段落 HTML（空行分段，段内换行用 <br>）。"""
    blocks = re.split(r"\n\s*\n", (text or "").strip("\n"))
    out = []
    for b in blocks:
        b = b.rstrip("\n")
        if not b.strip():
            continue
        lines = [html.escape(line) for line in b.split("\n")]
        out.append('<p style="margin:0 0 12px;">' + "<br>\n".join(lines) + "</p>")
    return "\n".join(out)


def _html_inner(note: dict, bilingual: bool = False, image_data_uri: str | None = None) -> str:
    """正文片段（全部内联样式：复制到剪贴板再粘进 Notion / 印象笔记也不会掉样式）。"""
    heading = html.escape(note_heading(note))
    cat = _category(note)
    tags = _tags(note)
    created = _stamp(note.get("created_at") or note.get("updated_at") or "")
    meta_bits = []
    if created:
        meta_bits.append(html.escape(created))
    if cat:
        meta_bits.append(html.escape(cat))
    due = _due(note)
    if due:
        meta_bits.append(html.escape(tr("到期 ", "Due ") + due + ("（已完成）" if note.get("todo_done") else "")))
    chips = "".join(
        '<span style="display:inline-block;padding:1px 9px;border-radius:999px;'
        'background:#E8F0FF;color:#1A5FE8;font-size:12px;">#' + html.escape(t) + "</span> "
        for t in tags)
    meta_html = " · ".join(meta_bits) + ((" " if meta_bits else "") + chips if chips else "")

    parts = [
        f'<h1 style="margin:0 0 10px;font-size:26px;line-height:1.35;color:#0D1726;font-weight:700;">{heading}</h1>',
        f'<p style="margin:0 0 18px;font-size:13px;color:#5A6B7F;line-height:1.6;">{meta_html}</p>',
    ]
    if image_data_uri:
        parts.append(
            f'<img src="{image_data_uri}" alt="{html.escape(tr("原图", "Original image"))}" '
            'style="display:block;max-width:100%;height:auto;margin:0 0 20px;border-radius:12px;border:1px solid #E3EAF3;">')
    body_html = _text_blocks_html(_body_text(note))
    if body_html:
        parts.append('<div style="font-size:16px;line-height:1.8;color:#2B3A4D;word-break:break-word;">'
                     + body_html + "</div>")
    translated = _translation_text(note)
    if bilingual and translated:
        lang = _translation_lang(note)
        t_head = tr("译文", "Translation") + (f"（{lang}）" if lang else "")
        parts.append('<hr style="border:0;border-top:1px solid #E3EAF3;margin:26px 0 18px;">')
        parts.append(f'<h2 style="margin:0 0 12px;font-size:18px;color:#0D1726;font-weight:700;">{html.escape(t_head)}</h2>')
        parts.append('<div style="font-size:15px;line-height:1.8;color:#3A4658;">'
                     + _text_blocks_html(translated) + "</div>")
        parts.append(f'<p style="margin:14px 0 0;font-size:12px;color:#8194A8;">{html.escape(tr("机器翻译，仅供参考", "Machine translation, for reference only"))}</p>')
    return "\n".join(parts)


def _data_uri(note: dict) -> str | None:
    png = _png_bytes(note)
    if not png:
        return None
    return "data:image/png;base64," + base64.b64encode(png[0]).decode("ascii")


def note_html(note: dict, bilingual: bool = False) -> str:
    """单文件网页：样式与图片都内嵌，双击就能在浏览器看；也能直接拖进印象笔记 / 语雀 / Word。"""
    title = html.escape(note_heading(note))
    lang = "zh-CN" if language() == "zh" else "en"
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{_HTML_PAGE_CSS}</style>
</head>
<body>
<article class="note">
{_html_inner(note, bilingual=bilingual, image_data_uri=_data_uri(note))}
</article>
</body>
</html>
"""


def note_html_clipboard(note: dict, bilingual: bool = False) -> str:
    """剪贴板富文本片段：粘进 Notion / 印象笔记 / Word 时保留标题、标签、图、译文。"""
    return ('<div style="font-family:\'Microsoft YaHei\',\'PingFang SC\',sans-serif;color:#2B3A4D;">'
            + _html_inner(note, bilingual=bilingual, image_data_uri=_data_uri(note)) + "</div>")


# ============================================================ Word (.docx)

_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"


def _w3c(iso: str) -> str:
    try:
        dt = datetime.strptime((iso or "")[:19], "%Y-%m-%d %H:%M:%S").astimezone()
    except ValueError:
        dt = datetime.now().astimezone()
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _w_run(text: str, size: int = 22, bold: bool = False, color: str = "") -> str:
    rpr = ('<w:rFonts w:ascii="Microsoft YaHei" w:hAnsi="Microsoft YaHei" '
           'w:eastAsia="Microsoft YaHei" w:cs="Microsoft YaHei"/>')
    if bold:
        rpr += "<w:b/><w:bCs/>"
    if color:
        rpr += f'<w:color w:val="{color}"/>'
    rpr += f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    return f'<w:r><w:rPr>{rpr}</w:rPr><w:t xml:space="preserve">{_x(text)}</w:t></w:r>'


def _w_p(inner: str = "", *, after: int = 100, line: int = 340) -> str:
    return (f'<w:p><w:pPr><w:spacing w:after="{after}" w:line="{line}" w:lineRule="auto"/></w:pPr>'
            f'{inner}</w:p>')


def _w_image_paragraph(px_w: int, px_h: int, rid: str = "rIdImg") -> str:
    # 96 DPI 估算显示尺寸；等比缩到不超过 6.0 × 4.2 英寸（A4 正文栏装得下）
    w_in = max(px_w, 1) / 96.0
    h_in = max(px_h, 1) / 96.0
    scale = min(1.0, 6.0 / w_in, 4.2 / h_in)
    cx = int(w_in * scale * 914400)
    cy = int(h_in * scale * 914400)
    return (
        '<w:p><w:pPr><w:spacing w:after="160"/></w:pPr><w:r><w:drawing>'
        '<wp:inline distT="0" distB="0" distL="0" distR="0">'
        f'<wp:extent cx="{cx}" cy="{cy}"/>'
        '<wp:effectExtent l="0" t="0" r="0" b="0"/>'
        '<wp:docPr id="1" name="Original image"/>'
        '<wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>'
        f'<a:graphic><a:graphicData uri="{_PIC_NS}">'
        '<pic:pic><pic:nvPicPr><pic:cNvPr id="1" name="image1.png"/><pic:cNvPicPr/></pic:nvPicPr>'
        f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
        f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
        '</a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'
    )


def note_docx_bytes(note: dict, bilingual: bool = False) -> bytes:
    """生成最小可用的 .docx（Word / WPS / Notion 导入都能直接打开）。"""
    heading = note_heading(note)
    body_parts = [_w_p(_w_run(heading, 40, bold=True, color="0D1726"), after=80, line=300)]

    meta_bits = []
    created = _stamp(note.get("created_at") or note.get("updated_at") or "")
    if created:
        meta_bits.append(created)
    cat = _category(note)
    if cat:
        meta_bits.append(cat)
    tags = _tags(note)
    if tags:
        meta_bits.append(" ".join("#" + t for t in tags))
    due = _due(note)
    if due:
        meta_bits.append(tr("到期 ", "Due ") + due + ("（已完成）" if note.get("todo_done") else ""))
    if meta_bits:
        body_parts.append(_w_p(_w_run(" · ".join(meta_bits), 18, color="5A6B7F"), after=180))

    png = _png_bytes(note)
    if png:
        body_parts.append(_w_image_paragraph(png[1], png[2]))

    for line in _body_text(note).split("\n"):
        body_parts.append(_w_p(_w_run(line, 22, color="2B3A4D") if line else ""))

    translated = _translation_text(note)
    if bilingual and translated:
        lang = _translation_lang(note)
        body_parts.append(_w_p("", after=40))
        body_parts.append(_w_p(_w_run("—— " + tr("译文", "Translation") + (f"（{lang}）" if lang else "") + " ——",
                                      20, bold=True, color="8194A8"), after=120))
        for line in translated.strip().split("\n"):
            body_parts.append(_w_p(_w_run(line, 21, color="3A4658") if line else ""))
        body_parts.append(_w_p(_w_run(tr("机器翻译，仅供参考", "Machine translation, for reference only"),
                                      17, color="8194A8"), after=0))

    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{_W_NS}" xmlns:r="{_R_NS}" xmlns:wp="{_WP_NS}" xmlns:a="{_A_NS}" xmlns:pic="{_PIC_NS}">'
        "<w:body>" + "".join(body_parts) +
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" '
        'w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>'
        "</w:body></w:document>"
    )

    ct = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '<Override PartName="/docProps/core.xml" '
        'ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        '<Override PartName="/docProps/app.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
        "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
        "</Relationships>"
    )
    doc_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + ('<Relationship Id="rIdImg" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.png"/>' if png else "")
        + "</Relationships>"
    )
    core = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"<dc:title>{_x(heading)}</dc:title><dc:creator>快记</dc:creator><cp:lastModifiedBy>快记</cp:lastModifiedBy>"
        f'<dcterms:created xsi:type="dcterms:W3CDTF">{_w3c(note.get("created_at") or "")}</dcterms:created>'
        f'<dcterms:modified xsi:type="dcterms:W3CDTF">{_w3c(note.get("updated_at") or note.get("created_at") or "")}</dcterms:modified>'
        "</cp:coreProperties>"
    )
    app = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        "<Application>快记</Application></Properties>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("word/document.xml", document)
        z.writestr("word/_rels/document.xml.rels", doc_rels)
        z.writestr("docProps/core.xml", core)
        z.writestr("docProps/app.xml", app)
        if png:
            z.writestr("word/media/image1.png", png[0])
    return buf.getvalue()


# ============================================================ 印象笔记 / Evernote (.enex)

def _enex_time(iso: str | None = None) -> str:
    """ENEX 时间戳：yyyyMMdd'T'HHmmss'Z'（UTC）。"""
    if iso:
        try:
            dt = datetime.strptime(iso[:19], "%Y-%m-%d %H:%M:%S").astimezone()
        except ValueError:
            dt = datetime.now().astimezone()
    else:
        dt = datetime.now().astimezone()
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def note_enex(note: dict, bilingual: bool = False) -> str:
    """印象笔记 / Evernote 的 .enex 导出（单条）；原图作为 resource 内嵌（MD5 对应 en-media）。"""
    heading = note_heading(note)
    created = _enex_time(note.get("created_at") or note.get("updated_at") or None)
    updated = _enex_time(note.get("updated_at") or note.get("created_at") or None)
    png = _png_bytes(note)
    img_hash = hashlib.md5(png[0]).hexdigest() if png else ""

    inner = []
    meta_bits = []
    stamp = _stamp(note.get("created_at") or note.get("updated_at") or "")
    if stamp:
        meta_bits.append(stamp)
    cat = _category(note)
    if cat:
        meta_bits.append(cat)
    tags = _tags(note)
    if tags:
        meta_bits.append(" ".join("#" + t for t in tags))
    due = _due(note)
    if due:
        meta_bits.append(tr("到期 ", "Due ") + due + ("（已完成）" if note.get("todo_done") else ""))
    if meta_bits:
        inner.append(f'<div style="font-size:13px;color:#5A6B7F;">{_x(" · ".join(meta_bits))}</div>')
    if img_hash:
        inner.append(f'<div><en-media type="image/png" hash="{img_hash}"/></div>')
    body = _body_text(note)
    if body:
        inner.append('<div style="font-size:16px;line-height:1.7;color:#2B3A4D;">'
                     + "<br/>".join(_x(line) for line in body.split("\n")) + "</div>")

    translated = _translation_text(note)
    if bilingual and translated:
        lang = _translation_lang(note)
        inner.append("<hr/>")
        inner.append(f'<div style="font-size:17px;font-weight:bold;">{_x(tr("译文", "Translation") + (f"（{lang}）" if lang else ""))}</div>')
        inner.append('<div style="font-size:15px;line-height:1.7;color:#3A4658;">'
                     + "<br/>".join(_x(line) for line in translated.strip().split("\n")) + "</div>")
        inner.append(f'<div style="font-size:12px;color:#8194A8;">{_x(tr("机器翻译，仅供参考", "Machine translation, for reference only"))}</div>')

    en_note = ('<?xml version="1.0" encoding="UTF-8"?>\n'
               '<!DOCTYPE en-note SYSTEM "http://xml.evernote.com/pub/enml2.dtd">\n'
               "<en-note>" + "".join(inner) + "</en-note>")
    # CDATA 里不能出现 "]]>"，按标准做法拆开
    content = en_note.replace("]]>", "]]]]><![CDATA[>")
    tags_xml = "".join(f"<tag>{_x(t)}</tag>" for t in tags)
    res = ""
    if png:
        b64 = base64.b64encode(png[0]).decode("ascii")
        b64_wrapped = "\n".join(b64[i:i + 76] for i in range(0, len(b64), 76))
        res = ('<resource><data encoding="base64">\n' + b64_wrapped + "\n</data>"
               "<mime>image/png</mime>"
               "<resource-attributes><file-name>image.png</file-name></resource-attributes>"
               "</resource>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE en-export SYSTEM "http://xml.evernote.com/pub/evernote-export3.dtd">\n'
            f'<en-export export-date="{_enex_time()}" application="Kuaiji" version="1.0">'
            "<note>"
            f"<title>{_x(heading)}</title>"
            f"<created>{created}</created>"
            f"<updated>{updated}</updated>"
            f"{tags_xml}"
            f"<content><![CDATA[{content}]]></content>"
            f"{res}"
            "</note>"
            "</en-export>\n")


# ============================================================ 入口

def export_note(note: dict, path: str, fmt: str, bilingual: bool = False) -> str:
    """把笔记写到 path（fmt 为 pdf / txt / md / html / docx / enex），返回实际路径。

    bilingual=True 且存在译文时，原文在上、译文在下，并附机器翻译说明。
    """
    fmt = (fmt or "").lower().lstrip(".")
    if fmt == "txt":
        with open(path, "w", encoding="utf-8-sig") as f:
            f.write(note_plain_text(note, bilingual=bilingual))
        return path
    if fmt == "pdf":
        writer = QPdfWriter(path)
        writer.setPageSize(QPageSize(QPageSize.A4))
        writer.setPageMargins(QMarginsF(18, 18, 18, 18), QPageLayout.Millimeter)
        writer.setTitle(note_heading(note))
        doc = QTextDocument()
        # 打印区域宽度（设备像素），图片按这个宽度铺满正文栏
        rect = writer.pageLayout().paintRectPixels(writer.resolution())
        doc.setHtml(_html(note, bilingual=bilingual, image_width_px=rect.width()))
        doc.print_(writer)
        return path
    if fmt == "md":
        return export_markdown(note, path, bilingual=bilingual)
    if fmt == "html":
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(note_html(note, bilingual=bilingual))
        return path
    if fmt == "docx":
        with open(path, "wb") as f:
            f.write(note_docx_bytes(note, bilingual=bilingual))
        return path
    if fmt == "enex":
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(note_enex(note, bilingual=bilingual))
        return path
    raise ValueError(f"不支持的导出格式：{fmt}")