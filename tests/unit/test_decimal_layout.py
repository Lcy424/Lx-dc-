"""Generated inter-glyph blanks, real spaces, and column gaps are different evidence."""

from contextlib import closing
from io import BytesIO

import pypdfium2 as pdf
import pytest
from reportlab.pdfgen.canvas import Canvas

from backend.ai_evidence import Selection, preview, source_lines, validated
from backend.literature import extract_candidates, parse_pdf
from backend.reader import page_anchors


def document(*lines, size=12, gap=3):
    out = BytesIO()
    canvas = Canvas(out, pagesize=(595, 842))
    canvas.setFont("Helvetica", size)
    for i, line in enumerate(lines):
        x = 42
        for part in line.split("|"):
            canvas.drawString(x, 800 - 20 * i, part)
            x += canvas.stringWidth(part, "Helvetica", size) + gap
    canvas.save()
    return out.getvalue()


def parse(data):
    paper, pages = parse_pdf(data, "simulated.pdf")
    items = extract_candidates(paper["paper_id"], pages)
    return pages[0], [(p["value_text"], p["unit"]) for p in items]


@pytest.mark.parametrize("size", [8, 12, 18])
def test_generated_space_fix_preserves_sign_precision_and_pdf_locations(size):
    data = document(
        "Bias -4.|070 eV, delay 3.|2 ns.", "Gain 0.|5 to 3.|0 V.", size=size, gap=size / 4
    )
    with pdf.PdfDocument(data) as doc, closing(doc[0]) as page, closing(page.get_textpage()) as t:
        assert "4. 070" in t.get_text_bounded()
    text, pairs = parse(data)
    assert pairs == [("-4.070", "eV"), ("3.2", "ns"), ("0.5 to 3.0", "V")]
    items = extract_candidates("test", [text])
    assert all(item["evidence"][0]["quote"] in text for item in items)
    anchors = page_anchors(data, 1, items)
    a, b, c = [anchor["occurrences"][0] for anchor in anchors]
    assert a["lines"] == b["lines"] and a["readings"][0][0] < b["readings"][0][0]
    assert c["readings"][0][1] > a["readings"][0][1]


def test_grouped_digits_require_a_decimal_and_tight_three_digit_groups():
    data = document("Length 3|456.|789|12 nm", "Mass 0.|000|7 g", "Readings 2|5 ms")
    assert parse(data)[1] == [("3456.78912", "nm"), ("0.0007", "g"), ("5", "ms")]


def test_tolerance_sign_and_uncertainty_are_retained():
    data = document("Tolerance ±0.|043 g, reading 3.|6 ± 0.|2 mV.")
    assert parse(data)[1] == [("±0.043", "g"), ("3.6 ± 0.2", "mV")]


@pytest.mark.parametrize("exponent", ["2", "3"])
def test_a_raised_exponent_cannot_turn_area_or_volume_into_length(exponent):
    out = BytesIO()
    canvas = Canvas(out)
    line = "Simulated result 18.137 cm"
    canvas.setFont("Helvetica", 12)
    canvas.drawString(55, 700, line)
    canvas.setFont("Helvetica", 8)
    canvas.drawString(55 + canvas.stringWidth(line, "Helvetica", 12), 708, exponent)
    canvas.save()
    assert ("18.137", "cm") not in parse(out.getvalue())[1]


@pytest.mark.parametrize("label", ["Fig. 4.", "Table 2.", "Step 1.", "Eq. 3.", "Item 4."])
def test_caption_or_step_before_a_reading_is_not_a_decimal(label):
    text, pairs = parse(document(label + "|25 ms"))
    assert text == label + " 25 ms"
    assert pairs == [("25", "ms")]


def test_keep_explicit_spaces_and_large_table_gaps():
    text, _ = parse(document("Run 4. 25 ms", "9.|20 V", "0.123|456 nm", gap=24))
    assert text.splitlines() == ["Run 4. 25 ms", "9. 20 V", "0.123 456 nm"]


def test_wrapped_concentration_is_not_a_mass_and_does_not_swallow_other_lines():
    data = document("The solution contained 3.|5 mg", "mL-1 of the dye.", "Power 7 mW.")
    text, pairs = parse(data)
    assert text.splitlines() == ["The solution contained 3.5 mg mL-1 of the dye.", "Power 7 mW."]
    assert pairs == [("3.5", "mg mL-1"), ("7", "mW")]
    refs = page_anchors(data, 1, extract_candidates("test", [text]))
    assert len(refs[0]["occurrences"][0]["readings"]) == 2
    assert len(refs[1]["occurrences"][0]["readings"]) == 1


def test_other_column_cannot_supply_unit_or_complete_a_number():
    data = document("The solution contained 3.|5 mg", "                 mL-1", "2.", "7 mV")
    text, pairs = parse(data)
    assert "3.5 mg\n" in text
    assert pairs == [("3.5", "mg"), ("7", "mV")]


def test_ai_cannot_reintroduce_the_truncated_fraction_or_duplicate_the_sign():
    text, _ = parse(document("Bias -7.|38 eV."))
    text += "\nBias −7.38 eV.\nBias 7.38 eV.\nBias −7.380 eV."
    items = extract_candidates("test", [text])
    assert len(items) == 3 and len(items[0]["evidence"]) == 2
    row = {"page": 1, "line": 2, "value": "−7.38", "unit": "eV", "label": "Bias"}
    response = {"items": [row, dict(row, value="38")]}
    result = preview("test", [text], source_lines([text], 1, 1), items, response)
    assert result["discarded"] == 1 and result["items"][0]["existing"] is True
    with pytest.raises(ValueError):
        validated(
            "test",
            [text],
            Selection(
                page=1, value_text="38", unit="eV", display_name="Bias", quote=text.splitlines()[0]
            ),
        )
