"""Small Word document with editable runs and page furniture."""

import io
import re
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from .methods import CATEGORIES
from .review_report import MUTED, TEAL, Line, Text, report_lines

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


def structured_docx(paper_id, title, lines):
    paragraphs, images = [], []
    for line in lines:
        if not isinstance(line, bytes):
            paragraphs.append(_paragraph(line))
            continue
        images.append(line)
        i = len(images)
        # Image IDs follow the header and footer relationships.
        paragraphs.append(f"""<w:p><w:r><w:drawing>
        <wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
          xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
          xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">
        <wp:extent cx="5400000" cy="1620000"/><wp:docPr id="{i}" name="数据图 {i}"/>
        <a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
        <pic:pic><pic:nvPicPr><pic:cNvPr id="{i}" name="curve{i}.png"/><pic:cNvPicPr/></pic:nvPicPr>
        <pic:blipFill><a:blip r:embed="rId{i + 2}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
        <pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="5400000" cy="1620000"/></a:xfrm>
        <a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>
        </a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>""")
    return word_document(paper_id, title, "".join(paragraphs), images)


def word_document(paper_id, title, paragraphs, images=()):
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
    parts = [("header", "header.xml"), ("footer", "footer.xml")]
    if images:
        types = types.replace(
            "</Types>", '<Default Extension="png" ContentType="image/png"/></Types>'
        )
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
        for i, data in enumerate(images, 1):
            parts.append(("image", f"media/curve{i}.png"))
            archive.writestr(f"word/media/curve{i}.png", data)
        archive.writestr("word/_rels/document.xml.rels", _rels(parts))
    return buf.getvalue()


def _cell(width, paragraphs, fill):
    props = f'<w:tcW w:w="{width}" w:type="dxa"/><w:shd w:val="clear" w:fill="{fill}"/>'
    content = "".join(
        '<w:p><w:pPr><w:spacing w:after="26" w:line="250" w:lineRule="auto"/></w:pPr>'
        + "".join(_run(span, size) for span, size in paragraph)
        + "</w:p>"
        for paragraph in paragraphs
    )
    return f"<w:tc><w:tcPr>{props}</w:tcPr>{content}</w:tc>"


def method_document(paper, steps):
    """Export paper text and local reviewer notes in separate, editable cells."""
    title = "预实验报告"
    info = ["、".join(paper.get("authors") or []), str(paper.get("year") or "")]
    if paper.get("is_demo"):
        info.insert(0, "模拟文献 · 模拟数据")
    checked = sum(row["checked"] for row in steps)
    body = _paragraph(Line("title", (Text(paper["title"], bold=True),)))
    body += _paragraph(Line("source", (Text("  ·  ".join(filter(None, info)), MUTED),)))
    body += _paragraph(
        Line(
            "counts",
            (
                Text("实验操作与批注", TEAL, bold=True),
                Text(f"     {len(steps)} 步    已核对原文 {checked} 步", MUTED),
            ),
        )
    )
    left, right = 6000, 3600
    borders = "".join(
        f'<w:{name} w:val="single" w:sz="5" w:color="CCDDE0"/>'
        for name in ("top", "left", "bottom", "right", "insideH", "insideV")
    )
    margins = "".join(
        f'<w:{name} w:w="{n}" w:type="dxa"/>'
        for name, n in (("top", 84), ("left", 140), ("bottom", 74), ("right", 140))
    )
    body += (
        '<w:tbl><w:tblPr><w:tblW w:w="9600" w:type="dxa"/>'
        f'<w:tblBorders>{borders}</w:tblBorders><w:tblLayout w:type="fixed"/>'
        f"<w:tblCellMar>{margins}</w:tblCellMar></w:tblPr>"
        f'<w:tblGrid><w:gridCol w:w="{left}"/><w:gridCol w:w="{right}"/></w:tblGrid>'
        "<w:tr><w:trPr><w:tblHeader/></w:trPr>"
        + _cell(left, [[(Text("论文操作", "FFFFFF", bold=True), 21)]], TEAL)
        + _cell(right, [[(Text("研究人员批注", "FFFFFF", bold=True), 21)]], TEAL)
        + "</w:tr>"
    )
    for i, row in enumerate(steps, 1):
        page = row["ref"]["page"]
        state = "已核对原文" if row["checked"] else "待核对"
        color = "146841" if row["checked"] else TEAL
        accent = "D0F1DC" if row["checked"] else "FFF0C7"
        source = [
            [
                (Text(f"{i:02}   {row['title']}", color, bold=True), 21),
                (Text(f"     第 {page} 页 · {state}", color if row["checked"] else MUTED), 17),
            ],
            [
                (Text(part, fill=accent if j % 2 else ""), 20)
                for j, part in enumerate(row["highlights"])
                if part
            ],
        ]
        notes = []
        if row["category"]:
            notes.append([(Text(CATEGORIES[row["category"]], TEAL, bold=True), 20)])
        notes.extend([(Text(line), 20)] for line in row["note"].split("\n"))
        body += (
            "<w:tr><w:trPr><w:cantSplit/></w:trPr>"
            + _cell(left, source, "EBF7F0" if row["checked"] else "F4F8FA")
            + _cell(right, notes, "FFFFFF")
            + "</w:tr>"
        )
    body += "</w:tbl>"
    note = "左栏摘自论文。核对仅表示已与原文比对。右栏由研究人员记录实际操作和差异。"
    body += _paragraph(Line("note", (Text(note, MUTED),)))
    return word_document(paper["paper_id"], title, body)
