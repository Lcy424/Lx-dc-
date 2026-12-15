"""The image and annotation must use the same page, crop and orientation."""

from io import BytesIO

import pypdfium2 as pdf
import pytest
from PIL import Image, ImageOps
from reportlab.pdfgen.canvas import Canvas

from backend import reader
from backend.literature import extract_candidates, page_png, parameter, parse_pdf
from backend.reader import page_anchors


def document(*lines, rotation=0):
    buf = BytesIO()
    canvas = Canvas(buf, pagesize=(480, 330))
    canvas.setPageRotation(rotation)
    canvas.setFont("Helvetica", 14)
    for i, line in enumerate(lines):
        canvas.drawString(60, 210 - i * 30, line)
    canvas.save()
    return buf.getvalue()


def readings(data):
    paper, pages = parse_pdf(data, "synthetic.pdf")
    return extract_candidates(paper["paper_id"], pages)


def evidence(quote, value, unit, location="人工补录"):
    ref = {"page": 1, "location": location, "quote": quote}
    return parameter("manual", "模拟", value, unit, [ref])


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("crop", [False, True])
def test_anchor_agrees_with_rendered_ink(rotation, crop):
    data = document("5 ms", rotation=rotation)
    if crop:
        with pdf.PdfDocument(data) as doc:
            doc[0].set_cropbox(30, 45, 280, 300)
            out = BytesIO()
            doc.save(out)
            data = out.getvalue()
    (anchor,) = page_anchors(data, 1, readings(data))
    (hit,) = anchor["occurrences"]
    assert hit["lines"] == hit["readings"]
    x, y, w, h = hit["readings"][0]
    with Image.open(BytesIO(page_png(data, 1))) as image:
        # Compare against the actual raster, independent of the coordinate transform.
        ink = ImageOps.invert(image.convert("L")).getbbox()
        assert ink is not None
        corners = [
            value * image.size[i % 2] / 10000 for i, value in enumerate((x, y, x + w, y + h))
        ]
        assert corners == pytest.approx(ink, abs=2.1)


def test_off_page_figure_rows_cannot_hide_a_later_sentence():
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=(480, 330))
    canvas.drawString(60, 210, "Prior to the figure.")
    canvas.drawString(60, -45, "Phantom 7 V.")
    canvas.drawString(60, 90, "Measured 26 V here.")
    canvas.save()
    data = stream.getvalue()
    with pdf.PdfDocument(data) as doc:
        text = doc[0].get_textpage()
        assert "Phantom" in text.get_text_range() and "Phantom" not in text.get_text_bounded()
    item = evidence("Measured 26 V here.", "26", "V", "研读摘录")
    (anchor,) = page_anchors(data, 1, [item])
    (box,) = anchor["occurrences"][0]["lines"]
    assert 60 < box[1] / 100 < 75
    assert not page_anchors(data, 1, [evidence("Phantom 7 V.", "7", "V")])


def test_duplicate_figure_labels_exclude_substrings_and_opposite_signs():
    data = document("300 mV", "-300 mV", "1300 mV", "300 mV")
    params = readings(data)
    labels = {p["parameter_id"]: p["value_text"] for p in params}
    hits = {labels[a["id"]]: a["occurrences"] for a in page_anchors(data, 1, params)}
    assert {key: len(value) for key, value in hits.items()} == {"300": 2, "-300": 1, "1300": 1}
    first, last = hits["300"]
    assert first["lines"][0][1] < hits["-300"][0]["lines"][0][1] < last["lines"][0][1]


def test_distinct_numeric_spacing_must_not_create_duplicate_locations():
    data = document("11.18%", "11. 18%", "2 5 ms", "25 ms")
    hits = page_anchors(data, 1, readings(data))
    assert len(hits) == 4
    assert all(len(h["occurrences"]) == 1 for h in hits)
    positions = [h["occurrences"][0]["lines"][0][1] for h in hits]
    assert len(set(positions)) == 4
    assert positions == sorted(positions)


def test_multiline_quote_matches_without_highlighting_the_gap():
    data = document("The delay was", "12 ms at this point.")
    item = evidence("The delay was\n12 ms at this point.", "12", "ms")
    hit = page_anchors(data, 1, [item])[0]["occurrences"][0]
    assert len(hit["lines"]) == 2
    assert len(hit["readings"]) == 1
    assert hit["readings"][0][1] > hit["lines"][0][1] + hit["lines"][0][3]


def test_passage_disambiguates_only_a_unique_exact_whole_line():
    quote = "A note on two sources"
    item = evidence(quote, "", "", "研读摘录")
    data = document("A note on two", "sources", quote)
    (anchor,) = page_anchors(data, 1, [item])
    (hit,) = anchor["occurrences"]
    assert hit["lines"][0][1] > 4800
    for other in (quote, quote + " and more"):
        assert not page_anchors(document(quote, other), 1, [item])


def test_exact_passage_beyond_an_index_gap_is_rechecked_for_clipping(monkeypatch):
    quote = "Identical text."
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=(480, 330))
    canvas.saveState()
    clip = canvas.beginPath()
    clip.rect(20, 280, 100, 35)
    canvas.clipPath(clip, stroke=0)
    canvas.drawString(60, 210, quote)
    canvas.restoreState()
    canvas.drawString(60, 90, quote)
    canvas.save()
    original = reader.indexed_text

    def interrupted(textpage):
        text, offsets = original(textpage)
        return text, offsets[:2]

    monkeypatch.setattr(reader, "indexed_text", interrupted)
    item = evidence(quote, "", "", "研读摘录")
    (anchor,) = page_anchors(stream.getvalue(), 1, [item])
    (hit,) = anchor["occurrences"]
    assert 60 < hit["lines"][0][1] / 100 < 75
    assert not page_anchors(document(quote, quote), 1, [item])


def test_same_passage_marks_only_the_requested_value():
    data = document("The sample was 2 cm by 3 cm.")
    a, b = [v["occurrences"][0] for v in page_anchors(data, 1, readings(data))]
    assert a["lines"] == b["lines"]
    assert a["readings"][0][0] < b["readings"][0][0]


def test_ambiguous_fragment_and_missing_quote_do_not_get_guessed_coordinates():
    data = document("11 ms was good.", "Also 11 ms later.")
    items = [evidence("11 ms", "11", "ms"), evidence("Not on this page", "11", "ms")]
    assert page_anchors(data, 1, items) == []


def test_repeated_table_values_only_mark_the_row():
    data = document("A     5     10     5")
    row = evidence("A\t5\t10\t5", "5", "ms", "表 1 · 读数")
    hit = page_anchors(data, 1, [row])[0]["occurrences"][0]
    assert hit["lines"] and not hit["readings"]
