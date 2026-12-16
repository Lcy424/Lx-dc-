from io import BytesIO

import pytest
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas

from backend.demo import demo_pdf
from backend.literature import (
    extract_candidates,
    manual_candidate,
    page_png,
    parse_pdf,
)


def test_reproducible_demo_keeps_quotes_and_different_values():
    data = demo_pdf()
    assert data == demo_pdf()
    paper, pages = parse_pdf(data, "demo", is_demo=True)
    assert paper["authors"] == ["Paper2Lab"]
    assert paper["page_count"] == 2 and paper["year"] is None
    items = extract_candidates(paper["paper_id"], pages)
    temps = [p for p in items if p["name"] == "temperature"]
    assert [t["value_text"] for t in temps] == ["23", "25"]
    assert all(t["notes"] and t["verification_status"] == "pending_review" for t in temps)
    assert temps[1]["evidence"][0]["location"] == "图注"
    time = next(p for p in items if p["unit"] == "ms")
    assert [e["page"] for e in time["evidence"]] == [1, 2]
    for item in items:
        for e in item["evidence"]:
            assert e["quote"] in pages[e["page"] - 1]
    assert page_png(data, 2).startswith(b"\x89PNG")
    with pytest.raises(ValueError, match="页码"):
        page_png(data, 0)


def test_missing_unit_not_invented():
    quote = "反应时间为 45，未给出单位。"
    assert extract_candidates("P", [quote]) == []
    item = manual_candidate("P", [quote], 1, quote, "时间", "45", "")
    assert item["unit"] == "" and item["verification_status"] == "pending_review"
    with pytest.raises(ValueError, match="单位"):
        manual_candidate("P", [quote], 1, quote, "时间", "45", "min")
    with pytest.raises(ValueError, match="参数值"):
        manual_candidate("P", [quote], 1, quote, "时间", "5", "")


def test_extraction_preserves_chinese_text():
    quote = "图 3 所用浓度为 0.5 mg/L，温度为 25℃。"
    items = extract_candidates("P", [quote])
    assert [p["unit"] for p in items] == ["mg/L", "℃"]
    assert all(p["evidence"][0]["quote"] == quote for p in items)


def test_chinese_metadata_and_caption_from_pdf_bytes():
    buf = BytesIO()
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    canvas = Canvas(buf, invariant=1)
    canvas.setTitle("模拟光照曲线")
    canvas.setAuthor("演示甲；演示乙")
    canvas.setFont("STSong-Light", 16)
    quote = "图 2 光照强度 100 lx，积分时间 30 ms。"
    canvas.drawString(30, 750, quote)
    canvas.save()
    paper, pages = parse_pdf(buf.getvalue(), "sample.pdf")
    assert paper["title"] == "模拟光照曲线" and paper["authors"] == ["演示甲", "演示乙"]
    assert pages == [quote]
    candidates = extract_candidates(paper["paper_id"], pages)
    assert [(p["value_text"], p["unit"]) for p in candidates] == [("100", "lx"), ("30", "ms")]
    for p in candidates:
        assert p["evidence"] == [
            {"page": 1, "paper_id": paper["paper_id"], "location": "图注", "quote": quote}
        ]


@pytest.mark.parametrize(
    "value", ["1-10", "0.5–1.0", "-0.2 to 2.1", "1,000", "1.20 ± 0.15", "1e-3", "−12", "1 至 3"]
)
def test_measurement_is_not_reduced_to_its_last_number(value):
    quote = f"读数为 {value} mV。"
    items = extract_candidates("P", [quote])
    assert [p["value_text"] for p in items] == [value]
    assert items[0]["evidence"][0]["quote"] == quote


@pytest.mark.parametrize("encrypt", ["secret", ""])
def test_missing_text_or_protected_document(encrypt):
    buf = BytesIO()
    c = Canvas(buf, encrypt=encrypt or None)
    c.showPage()
    c.save()
    with pytest.raises(ValueError, match="加密" if encrypt else "OCR"):
        parse_pdf(buf.getvalue(), "sample")
