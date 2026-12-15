"""Synthetic cross-domain examples. No article text or external files are required."""

from contextlib import closing
from io import BytesIO
from itertools import permutations

import pypdfium2 as pdf
import pytest
from reportlab.pdfgen.canvas import Canvas

from backend import pdf_text
from backend.literature import extract_candidates, manual_candidate, parse_pdf


def readings(text):
    return [(p["name"], p["value_text"], p["unit"]) for p in extract_candidates("P", [text])]


def test_case_sensitive_prefixes_and_compound_units():
    assert readings("2 nm, 3 nM, 4 mm, 5 mM, 6 m, 7 M, 8 μm, 9 µM, 10 uM, 11 pM") == [
        ("length", "2", "nm"),
        ("concentration", "3", "nM"),
        ("length", "4", "mm"),
        ("concentration", "5", "mM"),
        ("length", "6", "m"),
        ("concentration", "7", "M"),
        ("length", "8", "μm"),
        ("concentration", "9", "µM"),
        ("concentration", "10", "uM"),
        ("concentration", "11", "pM"),
    ]
    for u in ["μmol/L", "mg/mL", "µg/L", "mmol/L", "g/L", "g L−1", "mg·mL⁻¹"]:
        assert readings(f"1.2\u202f{u}") == [("concentration", "1.2", u)]


@pytest.mark.parametrize("unit", ["°C", "℃", "° C", "◦C", "∘C", "˚C", "ºC"])
def test_degree_variants_are_traceable(unit):
    quote = f"Offset −3.5\u00a0{unit}."
    assert readings(quote) == [("temperature", "−3.5", unit)]
    assert extract_candidates("P", [quote])[0]["evidence"][0]["quote"] == quote


@pytest.mark.parametrize(
    "text",
    [
        "208C 98C 8 C 8C W",
        "10 mm² 2 m³ 3 mm/s 7 g kg−1 5 m s⁻¹ 15 mW/cm2",
        "X7V 1 μmol 2 mol/L/s 4 mM/min 50 MHz/V 8 kΩ·cm",
        "5 mg / kg 4 m−1 8 cm−2 1 ms-1 34 mA cm−2 2 g·cm⁻¹",
    ],
)
def test_no_guessed_degrees_or_partial_units(text):
    assert readings(text) == []


def test_scientific_notation_and_signs_stay_attached():
    assert readings("1.2 × 10−3 M, 4e−5 µM, −2.1 ± 0.3 mV") == [
        ("concentration", "1.2 × 10−3", "M"),
        ("concentration", "4e−5", "µM"),
        ("voltage", "−2.1 ± 0.3", "mV"),
    ]


def test_table_header_binding_and_evidence_deduplication():
    page = "Table 8. Optical sensor\nSample Delay (ms) Pitch [nm]\nA 4 560\nB 7 560\nNotes: 200"
    items = extract_candidates("P", [page])
    assert {(p["value_text"], p["unit"]) for p in items} == {
        ("4", "ms"),
        ("7", "ms"),
        ("560", "nm"),
    }
    pitch = next(p for p in items if p["unit"] == "nm")
    assert [e["quote"] for e in pitch["evidence"]] == ["A 4 560", "B 7 560"]
    for e in pitch["evidence"]:
        assert e["location"].startswith("表 8") and "Pitch" in e["location"]
        assert e["quote"] in page
    assert all(p["verification_status"] == "pending_review" for p in items)


def test_explicit_columns_with_missing_and_unsupported_cells():
    page = (
        "表 2 测量结果\n样品\t电压 (mV)\t速率 (m/s)\t时间 [ms]\n"
        "A 1\t−3.4\t7\t20\nB 2\t\t8\t21\nC 3\t0.8\t9\t—\n"
        "图 2 见第 14 页\nA 1\t83\t91\t72"
    )
    assert {(v, u) for _, v, u in readings(page)} == {
        ("−3.4", "mV"),
        ("20", "ms"),
        ("21", "ms"),
        ("0.8", "mV"),
    }


@pytest.mark.parametrize(
    "body",
    [
        "The delay (ms) was discussed in Section 2.\n1 2\n2 3",
        "Delay (ms) Pitch (nm)\nA 90\nB 91",
        "Sample Signal (mV) ID\nA 7\nB 9",
        "Sample Signal (mV)\nA 7 9\nB 17 19",
        "Sample Signal (mV)\nA 7\nNote 9",
        "Sample Signal (mV)\nA 7\nTable 3\nB 8",
    ],
)
def test_no_inheritance_for_ambiguous_columns_or_prose(body):
    assert readings("Table 2. Sensor\n" + body) == []


def test_manual_evidence_cannot_borrow_a_unit_from_another_row_or_table():
    page = (
        "Table 2\nID\tDelay (ms)\tPitch (nm)\nA\t2\t500\nB\t3\t600\n"
        "Table 3\nID\tDelay (s)\nC\t8\nD\t9\nReference 500"
    )
    row = "A\t2\t500"
    for quote in [row, "ID\tDelay (ms)\tPitch (nm)\n" + row]:
        p = manual_candidate("P", [page], 1, quote, "Pitch", "500", "nm")
        assert p["verification_status"] == "pending_review"
        assert p["evidence"][0]["quote"] == quote
        assert "表 2" in p["evidence"][0]["location"]
    for quote, value, unit in [
        (row, "500", "ms"),
        (row, "2", "s"),
        ("Reference 500", "500", "nm"),
        ("500", "500", "nm"),
        ("C\t8", "8", "ms"),
    ]:
        with pytest.raises(ValueError, match="单位"):
            manual_candidate("P", [page], 1, quote, "Pitch", value, unit)


def test_plain_font_digits_lengths_and_letters_are_not_reinterpreted():
    stream = BytesIO()
    c = Canvas(stream, invariant=1)
    text = "W 208C 8C 8 mm 8 nm 8 mM 8 nM"
    c.drawString(36, 720, text)
    c.save()
    paper, pages = parse_pdf(stream.getvalue(), "ordinary.pdf")
    assert pages == [text]
    assert [p["unit"] for p in extract_candidates(paper["paper_id"], pages)] == [
        "mm",
        "nm",
        "mM",
        "nM",
    ]


def test_model_identifiers_and_author_initials_are_not_units():
    assert readings("Probe 45120A or Fig. 4A.\n24 M. Costa\n35 A. Allen") == []
    assert readings("2 A, 4 mA, 1.2 A˚") == [
        ("current", "2", "A"),
        ("current", "4", "mA"),
        ("length", "1.2", "A˚"),
    ]


def test_explicit_one_row_table_and_footnote_skip():
    text = (
        "Table 5\nID\tOffset, mV\tTime (min)\nBatch 1\t1.4\t7\n"
        "Table 6\nID\tSize [nm]\n1\t42\n2\t7*\n3\t37"
    )
    assert [(v, u) for _, v, u in readings(text)] == [
        ("1.4", "mV"),
        ("7", "min"),
        ("42", "nm"),
        ("37", "nm"),
    ]


def test_ambiguous_quote_cannot_select_between_tables():
    text = "Table 1\nID\tU (V)\nX\t2\nY\t3\nTable 2\nID\tU (mV)\nX\t2\nZ\t4"
    with pytest.raises(ValueError, match="单位"):
        manual_candidate("P", [text], 1, "X\t2", "U", "2", "mV")
    assert readings("X 3\tmM") == []


@pytest.mark.parametrize(
    "face",
    ["Helvetica", "Times-Roman", "Courier", "Helvetica-Oblique", "Times-Italic", "Courier-Bold"],
)
def test_pdf_glyph_check_distinguishes_upper_and_lowercase(face):
    stream = BytesIO()
    c = Canvas(stream, invariant=1)
    c.setFont(face, 12)
    c.drawString(50, 650, "mMW")
    c.save()
    with (
        pdf.PdfDocument(stream.getvalue()) as d,
        closing(d[0]) as p,
        closing(p.get_textpage()) as text,
    ):
        assert not pdf_text._capital_m(text, 0, "m")
        assert not pdf_text._capital_m(text, 2, "W")
        if face in {"Helvetica", "Times-Roman", "Courier"}:
            assert pdf_text._capital_m(text, 1, "M")


@pytest.mark.parametrize("face", ["Helvetica", "Times-Roman", "Courier"])
def test_legacy_micro_prefix_does_not_change_true_milli_units(monkeypatch, face):
    stream = BytesIO()
    canvas = Canvas(stream, invariant=1)
    canvas.setFont(face, 11)
    canvas.drawString(50, 700, "4 mM, 4 mm, 4 mg, 4 mL, 4 ms, 4 mA, 4 mmol/L")
    canvas.drawString(50, 675, "5 mM, 5 mm, 5 mg, 5 mL, 5 ms, 5 mA, 5 mmol/L")
    canvas.drawString(50, 650, "Table 2")
    canvas.drawString(50, 630, "ID")
    canvas.drawString(120, 630, "Reading (mM)")
    canvas.drawString(260, 630, "Control (mM)")
    canvas.drawString(50, 610, "A")
    canvas.drawString(120, 610, "6")
    canvas.drawString(260, 610, "6")
    canvas.save()

    # Simulate a bad character map with real outlines in the same font. The
    # second line and the right column keep their unmodified printed m.
    original = pdf_text._glyph_points

    def legacy(page, i, char):
        raw = page.get_text_range()
        if raw[:i].endswith(("4 ", "Reading (")):
            char = "µ"
        return original(page, i, char)

    monkeypatch.setattr(pdf_text, "_glyph_points", legacy)
    _, pages = parse_pdf(stream.getvalue(), "units.pdf")
    pairs = {(v, u) for _, v, u in readings(pages[0])}
    for suffix in ("M", "m", "g", "L", "s", "A", "mol/L"):
        assert ("4", "μ" + suffix) in pairs
        assert ("5", "m" + suffix) in pairs
    assert {u for v, u in pairs if v == "6"} == {"μM", "mM"}


def test_unit_only_heading_can_be_a_separate_table_cell():
    stream = BytesIO()
    canvas = Canvas(stream, invariant=1)
    canvas.setFont("Courier", 11)
    canvas.drawString(40, 720, "Table 3")
    rows = [(700, ("ID", "Control", "(mM)")), (680, ("A", "42", "7")), (660, ("B", "26", "9"))]
    for y, row in rows:
        for x, label in zip((40, 110, 180), row, strict=True):
            canvas.drawString(x, y, label)
    canvas.save()
    _, pages = parse_pdf(stream.getvalue(), "columns.pdf")
    assert readings(pages[0]) == [("concentration", "7", "mM"), ("concentration", "9", "mM")]


def test_unknown_and_ambiguous_glyphs_do_not_change_the_prefix():
    assert not pdf_text._micro_prefix([])
    assert not pdf_text._micro_prefix([(0, 0, 0)] * 3)
    # A tail under the right stroke or both strokes is insufficient.
    for tail in [[(4, -2, 0)], [(0, -2, 0), (4, -2, 0)]]:
        assert not pdf_text._micro_prefix([(0, 5, 0), (4, 5, 0), *tail])


def test_font_subsets_do_not_share_control_character_meanings(monkeypatch):
    class Text:
        def __init__(self):
            self.boxes = [(0, 6, 3, 9), (3, 0, 8, 10)]

        def get_charbox(self, i):
            return self.boxes[i]

    text = Text()
    monkeypatch.setattr(pdf.raw, "FPDFText_GetUnicode", lambda _, i: ord("\x01C"[i]))
    monkeypatch.setattr(pdf_text, "_font", lambda *_: b"AdvP4C4E74")
    assert pdf_text._decode(text, 0, "\x01", "77", "C") == "°"
    text.boxes[0] = (0, 2, 6, 2.5)
    assert pdf_text._decode(text, 0, "\x01", "", "5") == "−"
    text.boxes[0] = (0, 2, 6, 6)
    assert pdf_text._decode(text, 0, "\x01", "", " 5") == "≈"
    monkeypatch.setattr(pdf_text, "_font", lambda *_: b"Unknown")
    assert pdf_text._decode(text, 0, "\x01", "", " 5") == "\x01"


def test_pdfium_positions_stop_at_unknown_mismatch():
    class Text:
        def get_text_range(self):
            return "𝜆3\r\n)nm\r\nunrelated"

        def count_chars(self):
            return len(self.get_text_range().encode("utf-16-le")) // 2

    assert pdf_text._indices(Text(), "𝜆3)nm\r\nend") == [0, 2, 5, 6, 7, 8, 9]


def test_pdfium_rejects_visible_or_ambiguous_missing_lines():
    class Text:
        def __init__(self, hidden, top):
            self.raw = "𝜆\r\n" + hidden + "\r\nend"
            self.top = top
            self.page = self

        def get_text_range(self):
            return self.raw

        def count_chars(self):
            return len(self.raw.encode("utf-16-le")) // 2

        def get_bbox(self):
            return 0, 0, 200, 200

        def get_charbox(self, index):
            return 2, -2, 5, self.top

    prefix = [0, 2, 3]
    assert pdf_text._indices(Text("off", 1), "𝜆\r\nend") == prefix
    assert pdf_text._indices(Text("off end", -1), "𝜆\r\nend") == prefix
    assert pdf_text._indices(Text("off𝜆", -1), "𝜆\r\nend") == prefix + [11, 12, 13]


def test_units_can_label_rows_without_being_applied_to_the_next_row():
    page = "Table 4. Overview\nMetric\tA\tB\nPitch [nm]\t380\t430\nSignal (mV)\t6\t11"
    items = extract_candidates("P", [page])
    assert [(p["value_text"], p["unit"]) for p in items] == [
        ("380", "nm"),
        ("430", "nm"),
        ("6", "mV"),
        ("11", "mV"),
    ]
    assert "第 3 列" in items[1]["evidence"][0]["location"]
    with pytest.raises(ValueError, match="单位"):
        manual_candidate("P", [page], 1, "Signal (mV)\t6\t11", "Signal", "6", "nm")


def test_no_crossing_table_or_candidate_limits():
    lines = ["Table 4", "ID\tSample (mm)"] + [f"P{i}\t{i}" for i in range(205)]
    lines.extend(["Table 5", "ID\tSample (mm)"] + [f"X{i}\t1" for i in range(15)])
    items = extract_candidates("P", ["\n".join(lines)])
    assert len(items) == 200
    assert len(next(p for p in items if p["value_text"] == "1")["evidence"]) == 10


def test_capitalized_sentence_after_unit_is_not_an_author_list():
    assert readings(
        "285 K. At higher temperatures the drift increases.\n7 V. The plot follows."
    ) == [("temperature", "285", "K"), ("voltage", "7", "V")]
    assert readings("9 M. R. Valdez, A. H. Li, Journal of Physics") == []


@pytest.mark.parametrize("first_blank", [True, False])
def test_pdf_missing_label_keeps_the_numeric_column(first_blank):
    stream = BytesIO()
    c = Canvas(stream, invariant=1)
    c.drawString(40, 735, "Table 7. Repeated sensor readings")
    for x, caption in [(40, "Setup"), (175, "Delay (ms)"), (320, "Pitch (nm)")]:
        c.drawString(x, 705, caption)
    for i in range(3):
        y = 670 - 28 * i
        if (i == 1) == first_blank:
            c.drawString(40, y, "Board")
        c.drawString(180, y, str(i + 1))
        c.drawString(330, y, str(400 + i))
    c.save()
    _, pages = parse_pdf(stream.getvalue(), "sensor.pdf")
    values = [(v, u) for _, v, u in readings(pages[0])]
    assert values == [(str(i), "ms") if i < 4 else (str(i), "nm") for i in (1, 400, 2, 401, 3, 402)]
    assert all(
        e["quote"] in pages[0] for p in extract_candidates("P", pages) for e in p["evidence"]
    )
    quote = next(line.strip() for line in pages[0].splitlines() if line.endswith("402"))
    assert manual_candidate("P", pages, 1, quote, "Pitch", "402", "nm")["unit"] == "nm"
    with pytest.raises(ValueError, match="单位"):
        manual_candidate("P", pages, 1, quote, "Pitch", "402", "ms")


def test_table_bare_symbol_does_not_define_a_physical_unit():
    assert readings("Table 3. Fit parameters\nCase\tK\te\nX\t15\t0.2\nY\t16\t0.8") == []


def test_invisible_text_entirely_outside_a_pdf_clip_is_not_evidence():
    buf = BytesIO()
    c = Canvas(buf, invariant=1)
    c.saveState()
    clip = c.beginPath()
    clip.rect(36, 690, 210, 50)
    c.clipPath(clip, stroke=0)
    c.drawString(50, 712, "Visible 1 V")
    c.drawString(50, 640, "Hidden 15 mM")
    c.drawString(50, 590, "Table 3. Clipped out")
    c.drawString(50, 560, "ID Delay (ms)")
    c.drawString(50, 535, "A 7")
    c.drawString(50, 510, "B 8")
    c.restoreState()
    c.drawString(50, 460, "Outside scope 16 nm")
    c.save()
    _, pages = parse_pdf(buf.getvalue(), "clip.pdf")
    assert "Hidden" not in pages[0] and "Clipped out" not in pages[0]
    assert [(v, u) for _, v, u in readings(pages[0])] == [("1", "V"), ("16", "nm")]


def test_ambiguous_letter_and_merged_headers_do_not_supply_units():
    page = (
        "Table 9. Factor levels\nID\tFactor, A\tRate (m/s) Max delay (s)\tGap (mm)\n"
        "A\t1\t0.4\t20\nB\t2\t0.7\t25"
    )
    assert [(v, u) for _, v, u in readings(page)] == [("20", "mm"), ("25", "mm")]
    with pytest.raises(ValueError, match="单位"):
        manual_candidate("P", [page], 1, "A\t1\t0.4\t20", "Rate", "0.4", "s")


def test_raised_degree_can_split_a_line_but_cannot_join_unrelated_rows():
    class Page:
        def get_charbox(self, i):
            if i == 0:
                return 18, 60, 23, 68
            return self.next_box

    page = Page()
    line = "7\r\n◦C"
    page.next_box = (30, 60, 36, 68)
    result = pdf_text._temperature_breaks(page, line, range(len(line)))
    assert len(result) == len(line) and readings(result) == [("temperature", "7", "◦C")]
    for box in [(30, 40, 36, 48), (100, 60, 106, 68)]:
        page.next_box = box
        assert pdf_text._temperature_breaks(page, line, range(len(line))) == line


def test_compound_unit_is_not_interpreted_as_a_slash_header():
    text = (
        "Table 4. Detector\nID\tLength/µm\tVoltage / mV\tRate m/s\tmg/L\tN/mm\n"
        "X\t4\t7\t11\t15\t8\nY\t5\t8\t12\t20\t9"
    )
    assert [(v, u) for _, v, u in readings(text)] == [
        ("4", "µm"),
        ("7", "mV"),
        ("5", "µm"),
        ("8", "mV"),
    ]


def test_single_group_heading_between_aligned_rows_keeps_its_context():
    stream = BytesIO()
    c = Canvas(stream, invariant=1)
    c.drawString(45, 750, "Table 6. Display comparison")
    for x, heading in [(45, "Type"), (215, "Latency/ms"), (370, "Power (mW)")]:
        c.drawString(x, 710, heading)
    for y, batch, val in [(680, "Series X", "15"), (620, "Series Y", "18")]:
        c.drawString(45, y, batch)
        c.drawString(45, y - 25, "A")
        c.drawString(222, y - 25, val)
        c.drawString(380, y - 25, "9")
    c.drawString(45, 560, "Figure 7")
    c.drawString(45, 530, "A")
    c.drawString(222, 530, "42")
    c.drawString(380, 530, "33")
    c.save()
    _, pages = parse_pdf(stream.getvalue(), "groups.pdf")
    items = extract_candidates("P", pages)
    assert [(p["value_text"], p["unit"]) for p in items] == [
        ("15", "ms"),
        ("9", "mW"),
        ("18", "ms"),
    ]
    assert "Series X" in items[0]["evidence"][0]["location"]
    assert "Series Y" in items[2]["evidence"][0]["location"]


@pytest.mark.parametrize("syntax", ["{} ({})", "{} [{}]", "{}/{}"])
def test_column_order_does_not_change_quantity_or_unit(syntax):
    fields = [
        ("Pitch", "nm", "25"),
        ("Level", "nM", "25"),
        ("Delay", "ms", "7"),
        ("Offset", "mV", "15"),
    ]
    for order in permutations(fields):
        header = "\t".join(syntax.format(label, unit) for label, unit, _ in order)
        row = "\t".join(value for _, _, value in order)
        items = extract_candidates("P", [f"Table 3. Controls\nID\t{header}\nA\t{row}\nB\t{row}"])
        assert [(p["unit"], p["value_text"]) for p in items] == [(u, v) for _, u, v in order]
        assert all(len(p["evidence"]) == 2 for p in items)


def test_ambiguous_gap_in_a_short_row_does_not_shift_values():
    cell = pdf_text._Cell
    columns = [cell("ID", 0, 10, 80), cell("Size", 30, 50, 80), cell("Time", 60, 80, 80)]
    shifted = [cell("A", 0, 10, 60), cell("12", 52, 58, 60)]
    assert pdf_text._aligned_row(columns, shifted) is None
