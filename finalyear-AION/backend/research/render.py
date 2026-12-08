"""Render an AION research paper (see synthesis.build_paper) to PDF or DOCX.

The PDF follows the familiar IEEE conference layout: full-width title block,
two justified columns in a serif face, roman-numeral section headings,
"Abstract—" / "Index Terms—" lead-ins, a source table and numbered references.
"""

from __future__ import annotations

import os
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]
LETTERS = "ABCDEFGHIJ"


def _cites(numbers: list[int]) -> str:
    return ", ".join(f"[{n}]" for n in numbers)


def paragraph_text(segments: list[dict[str, Any]], markup: bool = True) -> str:
    parts = []
    for seg in segments:
        text = escape(seg["text"]) if markup else seg["text"]
        if seg.get("cite"):
            text = f"{text} {_cites(seg['cite'])}"
        parts.append(text)
    return " ".join(parts)


# ------------------------------------------------------------------- fonts

_FONT_CACHE: dict[str, str] | None = None


def _fonts() -> dict[str, str]:
    """Use Times New Roman (full Unicode) when available, else the built-in Times."""
    global _FONT_CACHE
    if _FONT_CACHE is not None:
        return _FONT_CACHE
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    font_dir = Path(os.environ.get("WINDIR", "C:\\Windows")) / "Fonts"
    files = {"AIONSerif": "times.ttf", "AIONSerif-Bold": "timesbd.ttf",
             "AIONSerif-Italic": "timesi.ttf", "AIONSerif-BoldItalic": "timesbi.ttf"}
    try:
        if all((font_dir / f).is_file() for f in files.values()):
            for name, file in files.items():
                pdfmetrics.registerFont(TTFont(name, str(font_dir / file)))
            addMapping("AIONSerif", 0, 0, "AIONSerif")
            addMapping("AIONSerif", 1, 0, "AIONSerif-Bold")
            addMapping("AIONSerif", 0, 1, "AIONSerif-Italic")
            addMapping("AIONSerif", 1, 1, "AIONSerif-BoldItalic")
            _FONT_CACHE = {"regular": "AIONSerif", "bold": "AIONSerif-Bold",
                           "italic": "AIONSerif-Italic", "bolditalic": "AIONSerif-BoldItalic",
                           "unicode": "1"}
            return _FONT_CACHE
    except Exception:
        pass
    _FONT_CACHE = {"regular": "Times-Roman", "bold": "Times-Bold", "italic": "Times-Italic",
                   "bolditalic": "Times-BoldItalic", "unicode": ""}
    return _FONT_CACHE


def _safe(text: str, unicode_ok: bool) -> str:
    if unicode_ok:
        return text
    table = {"\u2013": "-", "\u2014": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'}
    text = "".join(table.get(c, c) for c in text)
    return text.encode("cp1252", errors="replace").decode("cp1252")


# --------------------------------------------------------------------- PDF

def render_pdf(paper: dict[str, Any]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Frame, FrameBreak, KeepTogether,
                                    NextPageTemplate, PageTemplate, Paragraph, Spacer, Table,
                                    TableStyle)

    f = _fonts()
    uni = bool(f["unicode"])
    page_w, page_h = letter
    margin_x, margin_top, margin_bottom, gap = 0.625 * inch, 0.75 * inch, 0.8 * inch, 0.25 * inch
    col_w = (page_w - 2 * margin_x - gap) / 2
    body_h = page_h - margin_top - margin_bottom
    # Title block height follows the title length (one line per ~48 characters).
    title_lines = max(1, -(-len(paper["title"]) // 48))
    header_h = (0.62 + 0.37 * title_lines) * inch

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(f["regular"], 8)
        canvas.drawCentredString(page_w / 2, 0.45 * inch, str(doc.page))
        if doc.page > 1:
            canvas.drawString(margin_x, page_h - 0.5 * inch, _safe(paper["title"][:110], uni))
            canvas.setStrokeColor(colors.HexColor("#888888"))
            canvas.setLineWidth(0.4)
            canvas.line(margin_x, page_h - 0.55 * inch, page_w - margin_x, page_h - 0.55 * inch)
        canvas.restoreState()

    first = PageTemplate(id="first", onPage=footer, frames=[
        Frame(margin_x, page_h - margin_top - header_h, page_w - 2 * margin_x, header_h, id="head",
              leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0),
        Frame(margin_x, margin_bottom, col_w, body_h - header_h - 6, id="c1",
              leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0),
        Frame(margin_x + col_w + gap, margin_bottom, col_w, body_h - header_h - 6, id="c2",
              leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0),
    ])
    later = PageTemplate(id="later", onPage=footer, frames=[
        Frame(margin_x, margin_bottom, col_w, body_h, id="l1",
              leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0),
        Frame(margin_x + col_w + gap, margin_bottom, col_w, body_h, id="l2",
              leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0),
    ])

    buffer = BytesIO()
    doc = BaseDocTemplate(buffer, pagesize=letter, title=paper["title"][:200], author="AION",
                          subject=paper.get("topic", ""), creator="AION research workflow")
    doc.addPageTemplates([first, later])

    title = ParagraphStyle("t", fontName=f["regular"], fontSize=22, leading=26, alignment=TA_CENTER,
                           spaceAfter=10)
    byline = ParagraphStyle("b", fontName=f["italic"], fontSize=10, leading=12, alignment=TA_CENTER)
    date = ParagraphStyle("d", fontName=f["regular"], fontSize=9, leading=11, alignment=TA_CENTER,
                          textColor=colors.HexColor("#444444"))
    abstract = ParagraphStyle("a", fontName=f["bold"], fontSize=9, leading=10.8, alignment=TA_JUSTIFY,
                              spaceAfter=6)
    heading = ParagraphStyle("h", fontName=f["regular"], fontSize=10, leading=12, alignment=TA_CENTER,
                             spaceBefore=9, spaceAfter=5)
    subheading = ParagraphStyle("sh", fontName=f["italic"], fontSize=10, leading=12, alignment=TA_LEFT,
                                spaceBefore=5, spaceAfter=3)
    body = ParagraphStyle("p", fontName=f["regular"], fontSize=10, leading=12, alignment=TA_JUSTIFY,
                          firstLineIndent=12, spaceAfter=3)
    caption = ParagraphStyle("c", fontName=f["regular"], fontSize=8, leading=9.5, alignment=TA_CENTER,
                             spaceBefore=6, spaceAfter=4)
    cell = ParagraphStyle("cell", fontName=f["regular"], fontSize=7.5, leading=9)
    reference = ParagraphStyle("r", fontName=f["regular"], fontSize=8, leading=9.6, leftIndent=18,
                               firstLineIndent=-18, alignment=TA_LEFT, spaceAfter=2.5)

    def para(text: str, style) -> Paragraph:
        return Paragraph(_safe(text, uni), style)

    story: list[Any] = [
        para(escape(paper["title"]), title),
        para(escape(paper["byline"]), byline),
        para(escape(paper["date"]), date),
        NextPageTemplate("later"),
        FrameBreak(),
        para("<i>Abstract</i>\u2014" + paragraph_text(paper["abstract"]), abstract),
        para("<i>Index Terms</i>\u2014" + escape(", ".join(paper["index_terms"])) + ".", abstract),
    ]

    headings = [s["heading"] for s in paper["sections"]]
    matrix_after = "Related Work" if "Related Work" in headings else "Discussion"
    for i, section in enumerate(paper["sections"]):
        story.append(CondPageBreak(0.6 * inch))
        story.append(para(f"{ROMAN[i]}. {escape(section['heading'].upper())}", heading))
        for paragraph in section.get("paragraphs", []):
            story.append(para(paragraph_text(paragraph), body))
        if section["heading"] == "Methodology" and paper.get("source_table"):
            rows = [[para("<b>Ref.</b>", cell), para("<b>Type</b>", cell), para("<b>Title</b>", cell),
                     para("<b>Year</b>", cell)]]
            for row in paper["source_table"]:
                rows.append([para(f"[{row['number']}]", cell), para(escape(row["type"]), cell),
                             para(escape(row["title"][:140]), cell), para(escape(str(row["year"])), cell)])
            table = Table(rows, colWidths=[0.38 * inch, 0.72 * inch, col_w - 1.5 * inch, 0.4 * inch],
                          repeatRows=1)
            table.setStyle(TableStyle([
                ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black),
                ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
                ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ]))
            # Caption and table stay together (never split across columns).
            story += [KeepTogether([para("TABLE I<br/>SOURCES CITED IN THIS REVIEW", caption), table]),
                      Spacer(1, 6)]
        for j, sub in enumerate(section.get("subsections", [])):
            story.append(para(f"{LETTERS[j]}. {escape(sub['heading'])}", subheading))
            for paragraph in sub["paragraphs"]:
                story.append(para(paragraph_text(paragraph), body))
        if section["heading"] == matrix_after and paper.get("literature_matrix"):
            rows = [[para("<b>Ref.</b>", cell), para("<b>Source</b>", cell), para("<b>Key statement</b>", cell)]]
            for row in paper["literature_matrix"]:
                rows.append([para(f"[{row['number']}]", cell),
                             para(escape(row["source"]) + "<br/><i>" + escape(row["type"]) + "</i>", cell),
                             para(escape(row["statement"] or "-"), cell)])
            table = Table(rows, colWidths=[0.38 * inch, 0.95 * inch, col_w - 1.33 * inch], repeatRows=1)
            table.setStyle(TableStyle([
                ("LINEABOVE", (0, 0), (-1, 0), 0.8, colors.black),
                ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
                ("LINEBELOW", (0, -1), (-1, -1), 0.8, colors.black),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ]))
            story += [Spacer(1, 4), para("TABLE II<br/>LITERATURE REVIEW MATRIX", caption), table, Spacer(1, 6)]

    story.append(CondPageBreak(0.8 * inch))
    story.append(para("REFERENCES", heading))
    for ref in paper["references"]:
        text = f"[{ref['number']}]&nbsp;&nbsp;"
        if ref["authors"]:
            text += escape(ref["authors"]) + ", "
        text += f"\u201c{escape(ref['title'])},\u201d "
        if ref["venue"]:
            text += f"<i>{escape(ref['venue'])}</i>, "
        text += escape(ref["details"])
        story.append(para(text, reference))

    doc.build(story)
    pdf = buffer.getvalue()
    if not pdf.startswith(b"%PDF-"):
        raise RuntimeError("PDF generation did not produce a valid PDF document")
    return pdf


# -------------------------------------------------------------------- DOCX

def render_docx(paper: dict[str, Any]) -> bytes:
    from docx import Document
    from docx.enum.section import WD_SECTION
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    document = Document()
    document.core_properties.title = paper["title"][:200]
    document.core_properties.author = "AION"
    normal = document.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(10)

    def add(text: str, size: float = 10, bold=False, italic=False, align=None, space_after=4):
        p = document.add_paragraph()
        run = p.add_run(text)
        run.font.size, run.bold, run.italic = Pt(size), bold, italic
        if align is not None:
            p.alignment = align
        p.paragraph_format.space_after = Pt(space_after)
        return p

    add(paper["title"], 22, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=8)
    add(paper["byline"], 10, italic=True, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=2)
    add(paper["date"], 9, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=10)

    section = document.add_section(WD_SECTION.CONTINUOUS)
    cols = OxmlElement("w:cols")
    cols.set(qn("w:num"), "2")
    cols.set(qn("w:space"), "360")
    section._sectPr.append(cols)

    def lead_in(label: str, text: str) -> None:
        p = document.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        r = p.add_run(label + "\u2014")
        r.bold, r.italic, r.font.size = True, True, Pt(9)
        r = p.add_run(text)
        r.bold, r.font.size = True, Pt(9)

    lead_in("Abstract", paragraph_text(paper["abstract"], markup=False))
    lead_in("Index Terms", ", ".join(paper["index_terms"]) + ".")

    for i, sec in enumerate(paper["sections"]):
        add(f"{ROMAN[i]}. {sec['heading'].upper()}", 10, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=4)
        for paragraph in sec.get("paragraphs", []):
            add(paragraph_text(paragraph, markup=False), align=WD_ALIGN_PARAGRAPH.JUSTIFY)
        if sec["heading"] == "Methodology" and paper.get("source_table"):
            add("TABLE I. SOURCES CITED IN THIS REVIEW", 8, align=WD_ALIGN_PARAGRAPH.CENTER)
            table = document.add_table(rows=1, cols=4)
            table.style = "Table Grid"
            for cell, label in zip(table.rows[0].cells, ["Ref.", "Type", "Title", "Year"]):
                cell.text = label
            for row in paper["source_table"]:
                cells = table.add_row().cells
                for cell, value in zip(cells, [f"[{row['number']}]", row["type"], row["title"][:140],
                                               str(row["year"])]):
                    cell.text = value
        for j, sub in enumerate(sec.get("subsections", [])):
            add(f"{LETTERS[j]}. {sub['heading']}", 10, italic=True, space_after=2)
            for paragraph in sub["paragraphs"]:
                add(paragraph_text(paragraph, markup=False), align=WD_ALIGN_PARAGRAPH.JUSTIFY)
        names = [s["heading"] for s in paper["sections"]]
        if sec["heading"] == ("Related Work" if "Related Work" in names else "Discussion") and paper.get("literature_matrix"):
            add("TABLE II. LITERATURE REVIEW MATRIX", 8, align=WD_ALIGN_PARAGRAPH.CENTER)
            matrix = document.add_table(rows=1, cols=3)
            matrix.style = "Table Grid"
            for cell, label in zip(matrix.rows[0].cells, ["Ref.", "Source", "Key statement"]):
                cell.text = label
            for row in paper["literature_matrix"]:
                cells = matrix.add_row().cells
                for cell, value in zip(cells, [f"[{row['number']}]", f"{row['source']} ({row['type']})",
                                               row["statement"] or "-"]):
                    cell.text = value

    add("REFERENCES", 10, align=WD_ALIGN_PARAGRAPH.CENTER)
    for ref in paper["references"]:
        p = document.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        head = f"[{ref['number']}] " + (f"{ref['authors']}, " if ref["authors"] else "") + \
            f"\u201c{ref['title']},\u201d "
        p.add_run(head).font.size = Pt(8)
        if ref["venue"]:
            r = p.add_run(ref["venue"] + ", ")
            r.italic, r.font.size = True, Pt(8)
        p.add_run(ref["details"]).font.size = Pt(8)

    buffer = BytesIO()
    document.save(buffer)
    data = buffer.getvalue()
    if not data.startswith(b"PK\x03\x04"):
        raise RuntimeError("DOCX generation did not produce a valid document")
    return data
