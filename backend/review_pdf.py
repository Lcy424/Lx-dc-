"""Render the same saved readings as the editable report, without an office app."""

import io
import os
import re
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from threading import Lock
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFError, TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Table, TableStyle

from .review_report import MUTED, TEAL, Text, report_lines

# ReportLab keeps glyph subsets per document on shared font instances.
_rendering = Lock()

# Size, leading, before, after.
STYLE = {
    "title": (18, 25, 0, 6),
    "source": (9.5, 15, 0, 8),
    "counts": (11, 17, 0, 5),
    "section": (12.5, 19, 11, 3),
    "reading": (11.5, 17, 8, 3),
    "quote": (10, 15, 0, 3),
    "note": (9, 15, 15, 0),
}


@lru_cache(maxsize=1)
def _fonts():
    # Prefer local Chinese fonts with a math fallback for scientific units.
    folders = []
    if os.name == "nt":
        win = Path(os.environ["WINDIR"]) / "Fonts"
        folders.append([win / name for name in ("msyh.ttc", "msyhbd.ttc", "seguisym.ttf")])
    folders.extend(
        [
            [Path("/System/Library/Fonts/PingFang.ttc")],
            [Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc")],
        ]
    )
    fonts = []
    for paths in folders:
        for i, path in enumerate(paths):
            if not path.is_file():
                continue
            try:
                font = TTFont(f"ReadingFont{i}", str(path))
            except (OSError, TTFError):
                continue
            pdfmetrics.registerFont(font)
            fonts.append(font)
        if fonts:
            break
    cid = UnicodeCIDFont("STSong-Light")
    pdfmetrics.registerFont(cid)
    return fonts, cid.fontName


def _markup(span):
    fonts, fallback = _fonts()

    def choose(char):
        if span.bold and len(fonts) > 1 and ord(char) in fonts[1].face.charWidths:
            return fonts[1].fontName
        return next((f.fontName for f in fonts if ord(char) in f.face.charWidths), fallback)

    # No markup, links or image references from the source document are trusted.
    text = re.sub(r"[\x00-\x1f\ud800-\udfff\ufffe\uffff]", " ", span.value)
    if span.fill:
        text = text.replace(" ", "\xa0")
    bg = f' backColor="#{span.fill}"' if span.fill else ""
    body = "".join(
        f'<font name="{name}" color="#{span.color}"{bg}>{escape("".join(chars))}</font>'
        for name, chars in groupby(text, choose)
    )
    return f"<strike>{body}</strike>" if span.strike else body


def _draw(paper_id, title, lines):
    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        title=title,
        author="Paper2Lab",
        leftMargin=50,
        rightMargin=50,
        topMargin=63,
        bottomMargin=57,
    )
    fonts, fallback = _fonts()
    face = fonts[0].fontName if fonts else fallback

    def furniture(canvas, _doc):
        w, h = A4
        canvas.setFont(face, 10)
        canvas.setFillColor(colors.HexColor("#" + TEAL))
        canvas.drawString(56, h - 42, "Paper2Lab")
        canvas.drawRightString(w - 56, h - 42, title)
        canvas.setStrokeColor(colors.HexColor("#AFC8CD"))
        canvas.setLineWidth(0.7)
        canvas.line(56, h - 51, w - 56, h - 51)
        canvas.setFillColor(colors.HexColor("#" + MUTED))
        canvas.setFont(face, 9)
        canvas.drawString(56, 32, paper_id)
        canvas.drawRightString(w - 56, 32, f"第 {canvas.getPageNumber()} 页")

    styles = {
        kind: ParagraphStyle(
            kind,
            fontSize=size,
            fontName=face,
            leading=leading,
            spaceBefore=before,
            spaceAfter=after,
            leftIndent=12 if kind == "quote" else 0,
            wordWrap="CJK",
            allowWidows=0,
            keepWithNext=kind in ("title", "source", "counts", "section"),
        )
        for kind, (size, leading, before, after) in STYLE.items()
    }
    right = ParagraphStyle("status", parent=styles["quote"], alignment=2, leftIndent=0)
    row_style = TableStyle(
        [
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            *(
                (side + "PADDING", (0, 0), (-1, -1), 0)
                for side in ("TOP", "BOTTOM", "LEFT", "RIGHT")
            ),
        ]
    )
    story = []
    for line in lines:
        if isinstance(line, bytes):
            story.append(Image(io.BytesIO(line), width=450, height=135))
            continue
        style = styles[line.kind]
        body = Paragraph("".join(_markup(s) for s in line.spans), style)
        if line.status:
            status = Paragraph(_markup(line.status), right)
            body = Table(
                [[body, status]],
                colWidths=[doc.width - 72, 60],
                style=row_style,
                spaceBefore=style.spaceBefore,
                spaceAfter=style.spaceAfter,
            )
            body.keepWithNext = True
        story.append(body)
    doc.build(story, onFirstPage=furniture, onLaterPages=furniture)
    return out.getvalue()


def pdf_bytes(paper, parameters):
    return structured_pdf(paper["paper_id"], "实验核验报告", report_lines(paper, parameters))


def structured_pdf(paper_id, title, lines):
    with _rendering:
        return _draw(paper_id, title, lines)


def document_pdf(title: str, authors: list[str], body: str) -> bytes:
    """Typeset explicit user input only. Never insert private catalog fields into a PDF."""
    with _rendering:
        output = io.BytesIO()
        document = SimpleDocTemplate(
            output,
            pagesize=A4,
            title=title,
            author="; ".join(authors),
            leftMargin=56,
            rightMargin=56,
            topMargin=56,
            bottomMargin=60,
        )
        fonts, fallback = _fonts()
        face = fonts[0].fontName if fonts else fallback

        def paragraph(text, size, color, bold=False):
            style = ParagraphStyle(
                "document",
                fontName=face,
                fontSize=size,
                leading=size * 1.65,
                spaceAfter=10,
                wordWrap="CJK",
            )
            return Paragraph(_markup(Text(text, color, bold=bold)), style)

        def footer(canvas, _doc):
            canvas.setFont(face, 9)
            canvas.setFillColor(colors.HexColor("#" + MUTED))
            canvas.drawString(56, 32, "Paper2Lab   /   自建文档")
            canvas.drawRightString(A4[0] - 56, 32, str(canvas.getPageNumber()))

        story = [paragraph(title, 18, TEAL, True)]
        if authors:
            story.append(paragraph(" · ".join(authors), 10, MUTED))
        story.extend(paragraph(line, 11, "192F39") for line in body.splitlines() if line.strip())
        document.build(story, onFirstPage=footer, onLaterPages=footer)
        return output.getvalue()
