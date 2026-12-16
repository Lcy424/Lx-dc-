"""A status belongs to the selected reading, not every number in the sentence."""

from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

import pypdfium2 as pdf
import pytest

from backend.literature import parameter
from backend.review_docx import docx_bytes
from backend.review_pdf import pdf_bytes
from backend.review_report import quote_spans, report_lines

PAPER = {
    "paper_id": "PAPER-test",
    "title": "方法与对照 <a> & 读数",
    "authors": ["A & B"],
    "page_count": 9,
}


def reading(value, unit, quote, location="页面文本"):
    refs = [{"page": 3, "quote": quote, "location": location}]
    return parameter("manual", "试验", value, unit, refs, "人工补录，待核验。")


@pytest.mark.parametrize(
    "value,unit,quote,location,expected",
    [
        (
            "5",
            "ms",
            "25 ms  5 ms  5 msec  5.5 ms  5.0 ms  -5 ms  0.5 ms  5ms",
            "正文",
            ["5 ms", "5ms"],
        ),
        ("2", "cm", "2 cm × 3 cm × 0.1 cm", "正文", ["2 cm"]),
        ("4", "m", "4 ms 4 m/s 4 m s⁻¹ 4 m² 4 m", "图注", ["4 m"]),
        ("−1.50", "μM", "-1.50 μM 和 −1.50 μM", "正文", ["-1.50 μM", "−1.50 μM"]),
        ("2.6×10⁻³", "g/L", "浓度为2.6×10⁻³ g/L。", "页面文本", ["2.6×10⁻³ g/L"]),
        ("50", "ms", "50\t3\t500", "表 4 · 时间 · 第 1 行", ["50"]),
        ("50", "ms", "50\t3\t50", "表 4 · 时间 · 第 1 行", []),
        ("10", "°C", "10\t°C", "页面文本", []),
        ("3.2", "", "3.21，其次为 3.2。", "人工摘录", ["3.2"]),
        ("a+b", "(x)", "a+b (x)", "人工摘录", ["a+b (x)"]),
    ],
)
def test_precise_reading(value, unit, quote, location, expected):
    item = reading(value, unit, quote, location)
    spans = list(quote_spans(item, item["evidence"][0]))
    assert "".join(s.value for s in spans) == quote
    assert [s.value for s in spans if s.fill] == expected


def test_one_passage_retains_independent_decisions_for_three_readings():
    quote = "Dimensions measured 2 cm × 3 cm × 0.1 cm."
    items = [reading(n, "cm", quote) for n in ("2", "3", "0.1")]
    items[1]["verification_status"] = "verified"
    items[2]["verification_status"] = "rejected"
    lines = list(report_lines(PAPER, items))
    refs = [line for line in lines if line.kind == "quote"]
    assert len(refs) == 1
    assert "".join(span.value for span in refs[0].spans).endswith(quote)
    assert [(s.value, s.fill, s.strike) for s in refs[0].spans if s.fill] == [
        ("2 cm", "FFE8AB", False),
        ("3 cm", "C7F0D7", False),
        ("0.1 cm", "E7EBEE", True),
    ]
    assert len([line for line in lines if line.kind == "reading"]) == 3


def test_overlapping_or_different_sources_are_never_combined():
    first = reading("8", "ms", "Time 8 ms.")
    second = reading("8", "", "Time 8 ms.")
    other = reading("8", "ms", "Time 8 ms.")
    other["evidence"][0]["page"] = 4
    lines = list(report_lines(PAPER, [first, second, other]))
    assert len([line for line in lines if line.kind == "quote"]) == 3


def test_many_citations_are_indexed_once_with_all_other_pages():
    item = reading("10", "ms", "pulse 10 ms")
    ref = item["evidence"][0]
    item["evidence"] += [ref, dict(ref, page=7), dict(ref, page=8)]
    lines = list(report_lines(PAPER, [item]))
    text = "".join(span.value for line in lines for span in line.spans)
    assert text.count("pulse 10 ms") == 1
    assert "另有 2 处原文见第 7、8 页" in text
    assert "人工补录" in text and "人工补录，待核验" not in text


@pytest.mark.parametrize("export", [pdf_bytes, docx_bytes])
def test_no_blank_report(export):
    with pytest.raises(ValueError, match="没有可导出"):
        export(PAPER, [])


def test_untrusted_evidence_is_plain_text_in_editable_and_printable_reports():
    item = reading("2", "cm", '<img src="file:///missing"/> <b> & 2 cm\x01')
    item["name"] = "ai"
    item["verification_status"] = "verified"
    item["display_name"] = "A & B <tag>"
    with ZipFile(BytesIO(docx_bytes(PAPER, [item]))) as z:
        xml = z.read("word/document.xml")
        root = ElementTree.fromstring(xml)
        text = "".join(root.itertext())
        assert "<img" in text and b"<img" not in xml and "AI 提取" in text
        assert "A & B <tag>" in text
        assert all(b'TargetMode="External"' not in z.read(n) for n in z.namelist())
    with pdf.PdfDocument(pdf_bytes(PAPER, [item])) as doc:
        assert len(doc) == 1
        page = doc[0]
        assert pdf.raw.FPDFPage_GetAnnotCount(page) == 0
        assert "<img" in page.get_textpage().get_text_range()


def test_many_readings_and_long_source_lines_paginate():
    items = [reading(str(i), "ms", f"Trial {i} ms. " + ("time " * 20)) for i in range(80)]
    items[-1]["evidence"][0]["quote"] += "x" * 1600
    with pdf.PdfDocument(pdf_bytes(PAPER, items)) as doc:
        assert len(doc) >= 3
        text = "".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
        assert "79" in text and "Trial" in text
        assert text.count(PAPER["paper_id"]) == len(doc)
