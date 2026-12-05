#!/usr/bin/env python3
"""Zero-dependency Markdown to Microsoft Word (.docx) converter.

Designed for E2E QA checklists and E2E QA reports:
- Headings (# .. ####) with keepNext and clean typography
- GitHub alerts (> [!CAUTION], [!WARNING], [!IMPORTANT], [!TIP], [!NOTE]) & blockquotes
- Markdown tables with styled headers, zebra stripes, and PASS/FAIL/PARTIAL badges
- Fenced code blocks in shaded monospace panels
- Bullet lists, numbered lists, nested lists, and task checkboxes ([ ] / [x])
- Inline bold, italic, inline code, and markdown links
- Embedded PNG and JPEG images (`![caption](path)`) scaled to page width with captions

Usage:
    python3 md_to_docx.py <input.md> [output.docx]
"""

from __future__ import annotations

import os
import re
import struct
import sys
import zipfile
from pathlib import Path
from typing import List, Optional, Tuple
from xml.sax.saxutils import escape

# Page geometry: Letter (8.5 x 11 in) with 0.85 in margins -> 6.8 in content width
EMU_PER_INCH = 914400
MAX_IMG_WIDTH_IN = 6.5
MAX_IMG_HEIGHT_IN = 7.2
TABLE_WIDTH_TWIPS = 9792  # 6.8 in * 1440 twips/in

ALERT_STYLES = {
    "CAUTION": ("FEE2E2", "DC2626", "CAUTION"),
    "WARNING": ("FEF3C7", "D97706", "WARNING"),
    "IMPORTANT": ("EDE9FE", "7C3AED", "IMPORTANT"),
    "TIP": ("DCFCE7", "15803D", "TIP"),
    "NOTE": ("DBEAFE", "2563EB", "NOTE"),
}

INLINE_RE = re.compile(
    r"(`[^`]+`)"
    r"|(\*\*[^*]+\*\*)"
    r"|(\*[^*\n]+\*)"
    r"|(\[[^\]]+\]\([^)]+\))"
)


def xml_escape(text: str) -> str:
    return escape(text, {'"': "&quot;", "'": "&apos;"})


def get_image_size(path: Path) -> Optional[Tuple[int, int, str]]:
    """Return (width_px, height_px, ext) for PNG or JPEG without external libraries."""
    try:
        data = path.read_bytes()
    except OSError:
        return None

    # PNG signature
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        w, h = struct.unpack(">II", data[16:24])
        if w > 0 and h > 0:
            return (w, h, "png")

    # JPEG signature
    if len(data) >= 4 and data[:2] == b"\xff\xd8":
        i = 2
        n = len(data)
        while i + 9 < n:
            if data[i] != 0xFF:
                i += 1
                continue
            while i < n and data[i] == 0xFF:
                i += 1
            if i >= n:
                break
            marker = data[i]
            i += 1
            if marker in (0xD8, 0xD9):
                continue
            if i + 2 > n:
                break
            seg_len = struct.unpack(">H", data[i : i + 2])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if i + 7 <= n:
                    h, w = struct.unpack(">HH", data[i + 3 : i + 7])
                    if w > 0 and h > 0:
                        return (w, h, "jpeg")
                break
            if seg_len < 2:
                break
            i += seg_len

    return None


def make_run(
    text: str,
    *,
    bold: bool = False,
    italic: bool = False,
    code: bool = False,
    color: Optional[str] = None,
    size_half_pt: Optional[int] = None,
    font: Optional[str] = None,
) -> str:
    if not text:
        return ""
    rpr = []
    if font:
        rpr.append(f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>')
    elif code:
        rpr.append('<w:rFonts w:ascii="Menlo" w:hAnsi="Menlo" w:cs="Courier New"/>')
    if bold:
        rpr.append("<w:b/>")
    if italic:
        rpr.append("<w:i/>")
    if color:
        rpr.append(f'<w:color w:val="{color}"/>')
    if size_half_pt is not None:
        rpr.append(f'<w:sz w:val="{size_half_pt}"/><w:szCs w:val="{size_half_pt}"/>')
    if code:
        rpr.append('<w:shd w:val="clear" w:color="auto" w:fill="F1F5F9"/>')
        if color is None:
            rpr.append('<w:color w:val="0F172A"/>')
        if size_half_pt is None:
            rpr.append('<w:sz w:val="18"/><w:szCs w:val="18"/>')

    rpr_xml = f"<w:rPr>{''.join(rpr)}</w:rPr>" if rpr else ""
    parts = text.split("\n")
    inner = "<w:br/>".join(f'<w:t xml:space="preserve">{xml_escape(p)}</w:t>' for p in parts)
    return f"<w:r>{rpr_xml}{inner}</w:r>"


def render_inline(
    text: str,
    *,
    base_bold: bool = False,
    base_italic: bool = False,
    base_color: Optional[str] = None,
    base_size: Optional[int] = None,
) -> str:
    runs: List[str] = []
    pos = 0
    for m in INLINE_RE.finditer(text):
        if m.start() > pos:
            runs.append(
                make_run(
                    text[pos : m.start()],
                    bold=base_bold,
                    italic=base_italic,
                    color=base_color,
                    size_half_pt=base_size,
                )
            )
        token = m.group(0)
        if m.group(1):  # `code`
            runs.append(
                make_run(
                    token[1:-1],
                    bold=base_bold,
                    code=True,
                    color=base_color if base_color == "FFFFFF" else None,
                    size_half_pt=base_size - 2 if base_size and base_size > 16 else 18,
                )
            )
        elif m.group(2):  # **bold**
            inner = token[2:-2]
            runs.append(
                render_inline(
                    inner,
                    base_bold=True,
                    base_italic=base_italic,
                    base_color=base_color,
                    base_size=base_size,
                )
            )
        elif m.group(3):  # *italic*
            inner = token[1:-1]
            runs.append(
                render_inline(
                    inner,
                    base_bold=base_bold,
                    base_italic=True,
                    base_color=base_color,
                    base_size=base_size,
                )
            )
        elif m.group(4):  # [label](url)
            lm = re.match(r"^\[([^\]]+)\]\(([^)]+)\)$", token)
            if lm:
                label, url = lm.group(1), lm.group(2)
                link_color = base_color if base_color == "FFFFFF" else "1D4ED8"
                runs.append(
                    make_run(
                        label,
                        bold=base_bold,
                        italic=base_italic,
                        color=link_color,
                        size_half_pt=base_size,
                    )
                )
                if url.startswith(("http://", "https://")) and url != label:
                    runs.append(
                        make_run(
                            f" ({url})",
                            italic=True,
                            color="64748B",
                            size_half_pt=17,
                        )
                    )
        pos = m.end()

    if pos < len(text):
        runs.append(
            make_run(
                text[pos:],
                bold=base_bold,
                italic=base_italic,
                color=base_color,
                size_half_pt=base_size,
            )
        )
    return "".join(runs)


class DocxBuilder:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.body_parts: List[str] = []
        self.media: List[Tuple[str, bytes, str]] = []  # (zip_name, bytes, ext)
        self.rels: List[Tuple[str, str, str]] = []  # (rId, type, target)
        self.next_rid = 2  # rId1 reserved for styles.xml
        self.next_docpr_id = 1

    def add_heading(self, level: int, text: str) -> None:
        cfg = {
            1: (32, "1B365D", 280, 140, True),
            2: (26, "1E40AF", 260, 100, True),
            3: (22, "0F766E", 200, 80, False),
            4: (20, "334155", 160, 60, False),
        }.get(level, (20, "334155", 140, 60, False))
        size_hp, color, before, after, bottom_border = cfg
        border_xml = (
            '<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="4" w:color="CBD5E1"/></w:pBdr>'
            if bottom_border
            else ""
        )
        ppr = (
            f"<w:pPr>"
            f'<w:pStyle w:val="Heading{min(level, 4)}"/>'
            f"<w:keepNext/>"
            f'<w:spacing w:before="{before}" w:after="{after}"/>'
            f"{border_xml}"
            f"</w:pPr>"
        )
        runs = render_inline(text, base_bold=True, base_color=color, base_size=size_hp)
        self.body_parts.append(f"<w:p>{ppr}{runs}</w:p>")

    def add_paragraph(
        self,
        text: str,
        *,
        before: int = 40,
        after: int = 100,
        left_indent: int = 0,
        italic: bool = False,
        color: Optional[str] = None,
        size_half_pt: int = 20,
        align: Optional[str] = None,
    ) -> None:
        ind = f'<w:ind w:left="{left_indent}"/>' if left_indent else ""
        jc = f'<w:jc w:val="{align}"/>' if align else ""
        ppr = f'<w:pPr><w:spacing w:before="{before}" w:after="{after}" w:line="260" w:lineRule="auto"/>{ind}{jc}</w:pPr>'
        runs = render_inline(text, base_italic=italic, base_color=color, base_size=size_half_pt)
        self.body_parts.append(f"<w:p>{ppr}{runs}</w:p>")

    def add_hr(self) -> None:
        self.body_parts.append(
            '<w:p><w:pPr>'
            '<w:spacing w:before="120" w:after="120"/>'
            '<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="CBD5E1"/></w:pBdr>'
            '</w:pPr></w:p>'
        )

    def add_list_item(self, text: str, level: int, marker: str) -> None:
        indent = 360 + (level * 320)
        ppr = (
            f"<w:pPr>"
            f'<w:spacing w:before="30" w:after="60" w:line="250" w:lineRule="auto"/>'
            f'<w:ind w:left="{indent}" w:hanging="240"/>'
            f"</w:pPr>"
        )
        marker_color = "15803D" if marker == "☑" else ("2563EB" if marker == "☐" else "475569")
        m_run = make_run(f"{marker} ", bold=(marker in ("☐", "☑")), color=marker_color, size_half_pt=20)
        t_runs = render_inline(text, base_size=20)
        self.body_parts.append(f"<w:p>{ppr}{m_run}{t_runs}</w:p>")

    def add_code_block(self, code_lines: List[str], lang: str = "") -> None:
        lang_bar = (
            f'<w:p><w:pPr><w:spacing w:before="0" w:after="40"/></w:pPr>'
            f'{make_run(lang.upper(), bold=True, color="64748B", size_half_pt=15)}</w:p>'
            if lang
            else ""
        )
        paras = [lang_bar] if lang_bar else []
        for line in code_lines:
            display = line if line else " "
            paras.append(
                '<w:p><w:pPr><w:spacing w:before="0" w:after="20" w:line="220" w:lineRule="auto"/></w:pPr>'
                + make_run(display, font="Menlo", color="0F172A", size_half_pt=17)
                + "</w:p>"
            )
        tbl = (
            "<w:tbl><w:tblPr>"
            f'<w:tblW w:w="{TABLE_WIDTH_TWIPS}" w:type="dxa"/>'
            '<w:tblBorders>'
            '<w:top w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
            '<w:left w:val="single" w:sz="18" w:space="0" w:color="94A3B8"/>'
            '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
            '<w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
            '</w:tblBorders>'
            '<w:tblCellMar>'
            '<w:top w:w="100" w:type="dxa"/><w:left w:w="160" w:type="dxa"/>'
            '<w:bottom w:w="100" w:type="dxa"/><w:right w:w="140" w:type="dxa"/>'
            '</w:tblCellMar>'
            "</w:tblPr>"
            f'<w:tblGrid><w:gridCol w:w="{TABLE_WIDTH_TWIPS}"/></w:tblGrid>'
            "<w:tr><w:tc>"
            f'<w:tcPr><w:tcW w:w="{TABLE_WIDTH_TWIPS}" w:type="dxa"/>'
            '<w:shd w:val="clear" w:color="auto" w:fill="F8FAFC"/></w:tcPr>'
            f"{''.join(paras)}"
            "</w:tc></w:tr></w:tbl>"
        )
        self.body_parts.append(tbl)
        self.body_parts.append('<w:p><w:pPr><w:spacing w:before="0" w:after="60"/></w:pPr></w:p>')

    def add_blockquote(self, lines: List[str]) -> None:
        alert_kind: Optional[str] = None
        cleaned: List[str] = []
        for idx, line in enumerate(lines):
            if idx == 0:
                m = re.match(r"^\[!(CAUTION|WARNING|IMPORTANT|TIP|NOTE)\]\s*(.*)$", line.strip())
                if m:
                    alert_kind = m.group(1)
                    if m.group(2):
                        cleaned.append(m.group(2))
                    continue
            cleaned.append(line)

        if alert_kind:
            fill, accent, label = ALERT_STYLES[alert_kind]
        else:
            fill, accent, label = ("F8FAFC", "64748B", "")

        paras: List[str] = []
        if label:
            paras.append(
                '<w:p><w:pPr><w:spacing w:before="0" w:after="60"/></w:pPr>'
                + make_run(label, bold=True, color=accent, size_half_pt=20)
                + "</w:p>"
            )
        for line in cleaned:
            if not line.strip():
                continue
            paras.append(
                '<w:p><w:pPr><w:spacing w:before="20" w:after="40" w:line="240" w:lineRule="auto"/></w:pPr>'
                + render_inline(line, base_size=19, base_color="1E293B")
                + "</w:p>"
            )
        if not paras:
            paras.append("<w:p/>")

        tbl = (
            "<w:tbl><w:tblPr>"
            f'<w:tblW w:w="{TABLE_WIDTH_TWIPS}" w:type="dxa"/>'
            '<w:tblBorders>'
            f'<w:left w:val="single" w:sz="24" w:space="0" w:color="{accent}"/>'
            '<w:top w:val="none"/><w:bottom w:val="none"/><w:right w:val="none"/>'
            '</w:tblBorders>'
            '<w:tblCellMar>'
            '<w:top w:w="100" w:type="dxa"/><w:left w:w="180" w:type="dxa"/>'
            '<w:bottom w:w="100" w:type="dxa"/><w:right w:w="140" w:type="dxa"/>'
            '</w:tblCellMar>'
            "</w:tblPr>"
            f'<w:tblGrid><w:gridCol w:w="{TABLE_WIDTH_TWIPS}"/></w:tblGrid>'
            "<w:tr><w:tc>"
            f'<w:tcPr><w:tcW w:w="{TABLE_WIDTH_TWIPS}" w:type="dxa"/>'
            f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/></w:tcPr>'
            f"{''.join(paras)}"
            "</w:tc></w:tr></w:tbl>"
        )
        self.body_parts.append(tbl)
        self.body_parts.append('<w:p><w:pPr><w:spacing w:before="0" w:after="80"/></w:pPr></w:p>')

    def add_table(self, header: List[str], rows: List[List[str]]) -> None:
        ncols = max(len(header), *(len(r) for r in rows)) if rows else len(header)
        if ncols <= 0:
            return
        col_w = TABLE_WIDTH_TWIPS // ncols
        widths = [col_w] * ncols
        widths[-1] += TABLE_WIDTH_TWIPS - sum(widths)

        grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
        tr_xml: List[str] = []

        # Header row
        h_cells = []
        for idx in range(ncols):
            val = header[idx] if idx < len(header) else ""
            h_cells.append(
                f'<w:tc><w:tcPr><w:tcW w:w="{widths[idx]}" w:type="dxa"/>'
                f'<w:shd w:val="clear" w:color="auto" w:fill="1B365D"/>'
                f'<w:vAlign w:val="center"/></w:tcPr>'
                f'<w:p><w:pPr><w:spacing w:before="40" w:after="40"/></w:pPr>'
                f'{render_inline(val, base_bold=True, base_color="FFFFFF", base_size=18)}</w:p></w:tc>'
            )
        tr_xml.append(f'<w:tr><w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>{"".join(h_cells)}</w:tr>')

        # Body rows
        for r_idx, row in enumerate(rows):
            default_fill = "FFFFFF" if r_idx % 2 == 0 else "F8FAFC"
            cells = []
            for c_idx in range(ncols):
                val = row[c_idx] if c_idx < len(row) else ""
                upper = val.upper()
                fill = default_fill
                text_color: Optional[str] = "0F172A"
                if "FAIL" in upper and ("**FAIL" in upper or upper.strip().startswith("FAIL")):
                    fill = "FEE2E2"
                    text_color = "B91C1C"
                elif "PARTIAL" in upper and ("**PARTIAL" in upper or upper.strip().startswith("PARTIAL")):
                    fill = "FEF3C7"
                    text_color = "B45309"
                elif upper.strip() in ("PASS", "**PASS**") or upper.strip().startswith("**PASS**"):
                    fill = "DCFCE7"
                    text_color = "15803D"

                cells.append(
                    f'<w:tc><w:tcPr><w:tcW w:w="{widths[c_idx]}" w:type="dxa"/>'
                    f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>'
                    f'<w:vAlign w:val="top"/></w:tcPr>'
                    f'<w:p><w:pPr><w:spacing w:before="40" w:after="40" w:line="230" w:lineRule="auto"/></w:pPr>'
                    f'{render_inline(val, base_color=text_color, base_size=18)}</w:p></w:tc>'
                )
            tr_xml.append(f'<w:tr><w:trPr><w:cantSplit/></w:trPr>{"".join(cells)}</w:tr>')

        tbl = (
            "<w:tbl><w:tblPr>"
            f'<w:tblW w:w="{TABLE_WIDTH_TWIPS}" w:type="dxa"/>'
            '<w:tblBorders>'
            '<w:top w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
            '<w:left w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
            '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="CBD5E1"/>'
            '<w:right w:val="single" w:sz="4" w:space="0" w:color="CBD5E1"/>'
            '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
            '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="E2E8F0"/>'
            '</w:tblBorders>'
            '<w:tblCellMar>'
            '<w:top w:w="70" w:type="dxa"/><w:left w:w="110" w:type="dxa"/>'
            '<w:bottom w:w="70" w:type="dxa"/><w:right w:w="110" w:type="dxa"/>'
            '</w:tblCellMar>'
            "</w:tblPr>"
            f"<w:tblGrid>{grid}</w:tblGrid>"
            f"{''.join(tr_xml)}"
            "</w:tbl>"
        )
        self.body_parts.append(tbl)
        self.body_parts.append('<w:p><w:pPr><w:spacing w:before="0" w:after="80"/></w:pPr></w:p>')

    def add_image(self, caption: str, raw_path: str) -> None:
        cleaned = raw_path.strip()
        if cleaned.startswith("file://"):
            cleaned = cleaned[len("file://") :]
        img_path = Path(cleaned)
        if not img_path.is_absolute():
            img_path = (self.base_dir / img_path).resolve()

        info = get_image_size(img_path)
        if info is None:
            self.add_paragraph(
                f"[Image not found or unsupported format: {caption} ({raw_path})]",
                italic=True,
                color="B91C1C",
                size_half_pt=18,
            )
            return

        w_px, h_px, ext = info
        img_bytes = img_path.read_bytes()
        img_num = len(self.media) + 1
        file_ext = "png" if ext == "png" else "jpg"
        zip_name = f"media/image{img_num}.{file_ext}"
        rid = f"rId{self.next_rid}"
        self.next_rid += 1
        docpr_id = self.next_docpr_id
        self.next_docpr_id += 1

        self.media.append((zip_name, img_bytes, file_ext))
        self.rels.append(
            (
                rid,
                "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image",
                zip_name,
            )
        )

        # Scale proportionally to fit page content box
        aspect = h_px / float(w_px)
        w_in = min(MAX_IMG_WIDTH_IN, w_px / 96.0)
        if w_in < 4.5 and w_px >= 600:
            w_in = MAX_IMG_WIDTH_IN
        h_in = w_in * aspect
        if h_in > MAX_IMG_HEIGHT_IN:
            h_in = MAX_IMG_HEIGHT_IN
            w_in = h_in / aspect

        cx = int(w_in * EMU_PER_INCH)
        cy = int(h_in * EMU_PER_INCH)
        safe_cap = xml_escape(caption or img_path.name)

        drawing_p = (
            '<w:p><w:pPr><w:keepNext/><w:jc w:val="center"/>'
            '<w:spacing w:before="100" w:after="40"/></w:pPr>'
            "<w:r><w:drawing>"
            '<wp:inline distT="0" distB="0" distL="0" distR="0">'
            f'<wp:extent cx="{cx}" cy="{cy}"/>'
            '<wp:effectExtent l="0" t="0" r="0" b="0"/>'
            f'<wp:docPr id="{docpr_id}" name="Picture {docpr_id}" descr="{safe_cap}"/>'
            '<wp:cNvGraphicFramePr>'
            '<a:graphicFrameLocks xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" noChangeAspect="1"/>'
            "</wp:cNvGraphicFramePr>"
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            "<pic:nvPicPr>"
            f'<pic:cNvPr id="{docpr_id}" name="{xml_escape(img_path.name)}"/>'
            "<pic:cNvPicPr/>"
            "</pic:nvPicPr>"
            "<pic:blipFill>"
            f'<a:blip r:embed="{rid}"/>'
            "<a:stretch><a:fillRect/></a:stretch>"
            "</pic:blipFill>"
            "<pic:spPr>"
            f'<a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>'
            '<a:ln w="9525"><a:solidFill><a:srgbClr val="CBD5E1"/></a:solidFill></a:ln>'
            "</pic:spPr>"
            "</pic:pic>"
            "</a:graphicData>"
            "</a:graphic>"
            "</wp:inline>"
            "</w:drawing></w:r></w:p>"
        )
        self.body_parts.append(drawing_p)
        if caption:
            self.add_paragraph(
                f"Figure {img_num}: {caption}",
                before=20,
                after=140,
                italic=True,
                color="475569",
                size_half_pt=17,
                align="center",
            )

    def write(self, out_path: Path) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        has_png = any(ext == "png" for _, _, ext in self.media)
        has_jpg = any(ext == "jpg" for _, _, ext in self.media)

        ct_defaults = [
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
            '<Default Extension="xml" ContentType="application/xml"/>',
        ]
        if has_png:
            ct_defaults.append('<Default Extension="png" ContentType="image/png"/>')
        if has_jpg:
            ct_defaults.append('<Default Extension="jpg" ContentType="image/jpeg"/>')

        content_types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            f"{''.join(ct_defaults)}"
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
            "</Types>"
        )

        root_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            "</Relationships>"
        )

        doc_rel_items = [
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        ]
        for rid, rtype, target in self.rels:
            doc_rel_items.append(f'<Relationship Id="{rid}" Type="{rtype}" Target="{target}"/>')
        doc_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{''.join(doc_rel_items)}"
            "</Relationships>"
        )

        styles_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:docDefaults><w:rPrDefault><w:rPr>"
            '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/>'
            '<w:sz w:val="20"/><w:szCs w:val="20"/>'
            '<w:color w:val="0F172A"/>'
            "</w:rPr></w:rPrDefault></w:docDefaults>"
            '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
            '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="1"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="2"/></w:pPr></w:style>'
            '<w:style w:type="paragraph" w:styleId="Heading4"><w:name w:val="heading 4"/><w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="3"/></w:pPr></w:style>'
            "</w:styles>"
        )

        document_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document '
            'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
            "<w:body>"
            f"{''.join(self.body_parts)}"
            "<w:sectPr>"
            '<w:pgSz w:w="12240" w:h="15840"/>'
            '<w:pgMar w:top="1080" w:right="1224" w:bottom="1080" w:left="1224" w:header="720" w:footer="720" w:gutter="0"/>'
            "</w:sectPr>"
            "</w:body></w:document>"
        )

        with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", content_types)
            zf.writestr("_rels/.rels", root_rels)
            zf.writestr("word/_rels/document.xml.rels", doc_rels)
            zf.writestr("word/styles.xml", styles_xml)
            zf.writestr("word/document.xml", document_xml)
            for zip_name, img_bytes, _ in self.media:
                zf.writestr(f"word/{zip_name}", img_bytes)


def expand_real_home(raw: str) -> Path:
    if raw == "~" or raw.startswith("~/"):
        home = os.environ.get("HOME", str(Path.home()))
        if "/.antigravity-profiles/" in home:
            home = home.split("/.antigravity-profiles/")[0]
        return Path(home) / raw[2:] if raw.startswith("~/") else Path(home)
    return Path(os.path.expanduser(raw))


def split_table_row(line: str) -> List[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|") and not stripped.endswith(r"\|"):
        stripped = stripped[:-1]
    return [cell.strip().replace(r"\|", "|") for cell in re.split(r"(?<!\\)\|", stripped)]


def is_table_separator(line: str) -> bool:
    cells = split_table_row(line)
    return bool(cells) and all(re.match(r"^:?-{2,}:?$", c) for c in cells)


def convert_markdown(md_path: Path, docx_path: Path) -> Tuple[int, int]:
    lines = md_path.read_text(encoding="utf-8").splitlines()
    builder = DocxBuilder(md_path.parent)

    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code block
        fence_m = re.match(r"^\s*```(.*)$", line)
        if fence_m:
            lang = fence_m.group(1).strip()
            code_lines: List[str] = []
            i += 1
            while i < n and not re.match(r"^\s*```\s*$", lines[i]):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                i += 1
            builder.add_code_block(code_lines, lang)
            continue

        # Horizontal rule
        if re.match(r"^(\s*[-*_]\s*){3,}$", stripped) and "|" not in stripped:
            builder.add_hr()
            i += 1
            continue

        # Headings
        hm = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if hm:
            builder.add_heading(len(hm.group(1)), hm.group(2).strip())
            i += 1
            continue

        # Standalone image line: ![caption](path)
        img_m = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", stripped)
        if img_m:
            builder.add_image(img_m.group(1).strip(), img_m.group(2).strip())
            i += 1
            continue

        # Blockquote / GitHub alert
        if stripped.startswith(">"):
            q_lines: List[str] = []
            while i < n and lines[i].strip().startswith(">"):
                q_lines.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            builder.add_blockquote(q_lines)
            continue

        # Markdown table
        if "|" in stripped and i + 1 < n and "|" in lines[i + 1] and is_table_separator(lines[i + 1]):
            header = split_table_row(line)
            i += 2
            rows: List[List[str]] = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                rows.append(split_table_row(lines[i]))
                i += 1
            builder.add_table(header, rows)
            continue

        # Checklist / bullet / numbered list item
        cb_m = re.match(r"^(\s*)[-*+]\s+\[([ xX])\]\s+(.*)$", line)
        if cb_m:
            level = len(cb_m.group(1)) // 2
            marker = "☑" if cb_m.group(2).lower() == "x" else "☐"
            builder.add_list_item(cb_m.group(3).strip(), level, marker)
            i += 1
            continue

        ul_m = re.match(r"^(\s*)[-*+]\s+(.*)$", line)
        if ul_m:
            level = len(ul_m.group(1)) // 2
            builder.add_list_item(ul_m.group(2).strip(), level, "•")
            i += 1
            continue

        ol_m = re.match(r"^(\s*)(\d+\.)\s+(.*)$", line)
        if ol_m:
            level = len(ol_m.group(1)) // 2
            builder.add_list_item(ol_m.group(3).strip(), level, ol_m.group(2))
            i += 1
            continue

        # Normal paragraph (coalesce consecutive plain lines)
        para_lines = [stripped]
        i += 1
        while i < n:
            nxt = lines[i]
            ns = nxt.strip()
            if (
                not ns
                or ns.startswith(("#", ">", "```", "!["))
                or re.match(r"^(\s*[-*_]\s*){3,}$", ns)
                or re.match(r"^\s*([-*+]|\d+\.)\s+", nxt)
                or ("|" in ns and i + 1 < n and is_table_separator(lines[i + 1]))
            ):
                break
            para_lines.append(ns)
            i += 1
        builder.add_paragraph(" ".join(para_lines))

    builder.write(docx_path)
    return (len(builder.body_parts), len(builder.media))


def main() -> int:
    if len(sys.argv) < 2 or len(sys.argv) > 3:
        print("Usage: python3 md_to_docx.py <input.md> [output.docx]", file=sys.stderr)
        return 2

    md_path = expand_real_home(sys.argv[1]).resolve()
    if not md_path.is_file():
        print(f"Error: input file not found: {md_path}", file=sys.stderr)
        return 1

    if len(sys.argv) == 3:
        docx_path = expand_real_home(sys.argv[2]).resolve()
    else:
        docx_path = md_path.with_suffix(".docx")

    blocks, images = convert_markdown(md_path, docx_path)
    print(f"OK: wrote {docx_path} ({blocks} blocks, {images} embedded images)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
