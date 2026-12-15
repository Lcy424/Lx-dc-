"""Small text-only Word document with editable runs and page furniture."""

import io
import re
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from .review_report import MUTED, TEAL, Text, report_lines

WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
OFFICE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACK = "http://schemas.openxmlformats.org/package/2006/relationships"
MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml"
RIGHT = '<w:tabs><w:tab w:val="right" w:pos="9620"/></w:tabs>'
TAB = "<w:r><w:tab/></w:r>"
# Half-points for text, twentieths of a point for paragraph spacing.
STYLES = {
    "title": (34, 0, 90),
    "source": (19, 0, 140),
    "counts": (22, 0, 80),
    "section": (25, 180, 90),
    "reading": (23, 110, 40),
    "quote": (20, 0, 45),
    "note": (19, 240, 40),
}


def _run(span, size):
    text = escape(re.sub(r"[\x00-\x08\x0b-\x1f\ud800-\udfff\ufffe\uffff]", " ", span.value))
    text = text.replace("\t", "    ").replace("\n", " ")
    props = '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="微软雅黑"/>'
    if span.bold:
        props += "<w:b/>"
    if span.strike:
        props += "<w:strike/>"
    props += f'<w:color w:val="{span.color}"/><w:sz w:val="{size}"/>'
    if span.fill:
        props += f'<w:shd w:val="clear" w:fill="{span.fill}"/>'
    return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{text}</w:t></w:r>'


def _paragraph(line):
    size, before, after = STYLES[line.kind]
    props = "" if line.kind in ("quote", "note") else "<w:keepNext/>"
    if line.kind == "section":
        props += '<w:pBdr><w:bottom w:val="single" w:sz="6" w:space="4" w:color="C0D4D7"/></w:pBdr>'
    if line.status:
        props += RIGHT
    props += f'<w:spacing w:before="{before}" w:after="{after}" w:line="263" w:lineRule="auto"/>'
    if line.kind == "quote":
        props += '<w:ind w:left="250"/>'
    if line.kind in ("title", "section"):
        props += f'<w:outlineLvl w:val="{int(line.kind == "section")}"/>'
    runs = "".join(_run(s, size) for s in line.spans)
    if line.status:
        runs += TAB + _run(line.status, 20)
    return f"<w:p><w:pPr>{props}</w:pPr>{runs}</w:p>"


def _furniture(tag, left, right):
    return (
        f'<w:{tag} xmlns:w="{WORD}"><w:p><w:pPr>{RIGHT}</w:pPr>'
        + _run(left, 18)
        + TAB
        + right
        + f"</w:p></w:{tag}>"
    )


def _rels(parts):
    items = "".join(
        f'<Relationship Id="rId{i}" Type="{OFFICE}/{kind}" Target="{target}"/>'
        for i, (kind, target) in enumerate(parts, 1)
    )
    return f'<Relationships xmlns="{PACK}">{items}</Relationships>'


def docx_bytes(paper, parameters):
    paragraphs = "".join(_paragraph(line) for line in report_lines(paper, parameters))
    return word_document(paper["paper_id"], "实验核验报告", paragraphs)


def word_document(paper_id, title, paragraphs):
    document = f"""<w:document xmlns:w="{WORD}" xmlns:r="{OFFICE}"><w:body>{paragraphs}
        <w:sectPr><w:headerReference w:type="default" r:id="rId1"/>
        <w:footerReference w:type="default" r:id="rId2"/>
        <w:pgSz w:w="11906" w:h="16838"/>
        <w:pgMar w:top="1320" w:right="1134" w:bottom="1250" w:left="1134"
          w:header="640" w:footer="630" w:gutter="0"/>
        </w:sectPr></w:body></w:document>"""
    types = f"""<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
        <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
        <Default Extension="xml" ContentType="application/xml"/>
        <Override PartName="/word/document.xml" ContentType="{MIME}.document.main+xml"/>
        <Override PartName="/word/header.xml" ContentType="{MIME}.header+xml"/>
        <Override PartName="/word/footer.xml" ContentType="{MIME}.footer+xml"/></Types>"""
    header = _furniture("hdr", Text("Paper2Lab", TEAL, bold=True), _run(Text(title, TEAL), 18))
    page = '<w:fldSimple w:instr="PAGE"><w:r><w:t>1</w:t></w:r></w:fldSimple>'
    footer = _furniture("ftr", Text(paper_id, MUTED), page)
    buf = io.BytesIO()
    with ZipFile(buf, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", types)
        archive.writestr("_rels/.rels", _rels([("officeDocument", "word/document.xml")]))
        archive.writestr("word/document.xml", document)
        archive.writestr("word/header.xml", header)
        archive.writestr("word/footer.xml", footer)
        archive.writestr(
            "word/_rels/document.xml.rels",
            _rels([("header", "header.xml"), ("footer", "footer.xml")]),
        )
    return buf.getvalue()


def worksheet(paper_id, opening, end):
    """An editable record table with no literature data in the measurement cells."""
    labels = ("样品或组别", "计划设定", "本人实测", "单位", "备注")
    borders = "".join(
        f'<w:{side} w:val="single" w:sz="5" w:color="B3CAD0"/>'
        for side in ("top", "bottom", "left", "right", "insideH", "insideV")
    )
    grid = '<w:gridCol w:w="1920"/>' * len(labels)

    def row(header):
        shade = '<w:shd w:fill="E7F1F2"/>' if header else ""
        cells = []
        for label in labels:
            content = _run(Text(label, TEAL, bold=True), 20) if header else ""
            cells.append(
                f'<w:tc><w:tcPr><w:tcW w:type="dxa" w:w="1920"/>{shade}</w:tcPr>'
                f'<w:p><w:pPr><w:jc w:val="center"/></w:pPr>{content}</w:p></w:tc>'
            )
        props = "<w:tblHeader/>" if header else ""
        return (
            f'<w:tr><w:trPr><w:cantSplit/><w:trHeight w:val="520"/>{props}</w:trPr>'
            + "".join(cells)
            + "</w:tr>"
        )

    table = (
        f"<w:tbl><w:tblPr><w:tblBorders>{borders}</w:tblBorders></w:tblPr>"
        f"<w:tblGrid>{grid}</w:tblGrid>{row(True)}{row(False) * 3}</w:tbl>"
    )
    body = "".join(map(_paragraph, opening)) + table + "".join(map(_paragraph, end))
    return word_document(paper_id, "预实验报告 · 草稿", body)
