"""Scientific evidence belongs to a specific page, row and entire numeric expression."""

import pytest

from backend.ai_client import MAX_CHARS, MAX_ITEMS
from backend.ai_evidence import Selection, preview, source_lines, validated


def select(text, value, unit, *, line=None):
    item = Selection(
        page=1, quote=line or text, value_text=value, unit=unit, display_name="Reading"
    )
    return validated("test", [text], item)


@pytest.mark.parametrize(
    "text,value,unit",
    [
        ("Reading 1,250 mA", "250", "mA"),
        ("Reading 1.3e5 W", "5", "W"),
        ("Reading 20–50 mV", "50", "mV"),
        ("Reading 4 ± 1 mm.", "1", "mm"),
        ("Reading 1,234", "1", ""),
        ("Reading 10 mW then 50 mW.", "10", "mW then 50 mW"),
        ("Reading 3.8 µM", "3.8", "mM"),
        ("Reading 3.8 nm", "3.8", "nM"),
        ("Reading 3.8 nM", "3.8", "nm"),
        ("Reading 3.8 mM", "3.8", "mm"),
        ("Reading 3.8 mM", "3.8", "m"),
        ("Reading 4 cm²", "4", "cm"),
        ("Reading 10 m/s", "10", "m"),
        ("Reading 8.4 V.", "8.4", ""),
        ("Reading 1,250 mA and gain 250.", "250", "mA"),
    ],
)
def test_do_not_shorten_or_recombine_a_quantity(text, value, unit):
    with pytest.raises(ValueError):
        select(text, value, unit)


@pytest.mark.parametrize(
    "value,unit",
    [
        ("1,250", "mA"),
        ("1.3e5", "W"),
        ("20–50", "mV"),
        ("4 ± 1", "mm"),
        ("1,234", ""),
        ("0.23", ""),
        ("−9.0", "μM"),
        ("3.8", "nm"),
        ("31", "mg\u00a0mL−1"),
        ("12", "mg\u202fmL−1"),
        ("4.1", "kΩ"),
        ("1.8", "cd/m²"),
        ("3.1", "rpm"),
        ("1.4 × 10−3", "s"),
    ],
)
def test_keep_exact_source_spellings(value, unit):
    text = f"Reading {value} {unit}".strip() + "."
    item = select(text, value, unit)
    assert item["value_text"] == value and item["unit"] == unit
    assert item["evidence"][0]["quote"] == text


def test_identifier_before_a_quantity_cannot_start_a_numeric_range():
    assert select("Output of sensor S3 to 16%.", "16", "%")["value_text"] == "16"
    with pytest.raises(ValueError):
        select("Output of sensor S3 to 16%.", "3 to 16", "%")


def test_row_and_header_must_identify_one_cell():
    page = "Table 1\nLabel\tSize (nm)\tLevel [nM]\nA\t4\t9\nB\t5\t8"
    assert select(page, "4", "nm", line="A\t4\t9")["evidence"][0]["location"].startswith("表 1 ")
    for value, unit in [("4", "nM"), ("9", "nm"), ("4", ""), ("8", "nM")]:
        with pytest.raises(ValueError):
            select(page, value, unit, line="A\t4\t9")
    with pytest.raises(ValueError):
        select(page + "\nA\t4\t9", "4", "nm", line="A\t4\t9")


@pytest.mark.parametrize("separator", ["\t", " | ", "   ", " "])
def test_explicit_table_unit_cannot_be_dropped(separator):
    header = separator.join(["Test", "Level (%)", "Power (mW)"])
    row = separator.join(["A", "25", "98"])
    page = "\n".join(["Table 6. Results", header, row, separator.join(["B", "37", "19"])])
    assert select(page, "98", "mW", line=row)["unit"] == "mW"
    with pytest.raises(ValueError):
        select(page, "98", "", line=row)


@pytest.mark.parametrize("unit", ["km²", "m/s", "rpm", "dB", "N", "W/m²", "cm^3", "kJ/mol"])
def test_explicit_derived_units_require_matching_table_header(unit):
    row = "A\t42.1\t0.8"
    header = f"Test\tReading ({unit})\tIntensity (%)"
    page = f"Table 2\n{header}\n{row}\nB\t38.1\t0.7"
    item = select(page, "42.1", unit, line=row)
    assert item["evidence"][0]["location"] == f"表 2 · Reading ({unit}) · 第 1 行"
    for wrong_value, wrong_unit in [("42.1", "%"), ("0.8", unit), ("42.1", "")]:
        with pytest.raises(ValueError):
            select(page, wrong_value, wrong_unit, line=row)
    # An unrelated parenthesised note does not establish a unit.
    with pytest.raises(ValueError):
        select(page.replace(f"({unit})", "(baseline)"), "42.1", "baseline", line=row)


def test_table_label_must_come_from_the_matching_header_or_row():
    page = "Table 3\nID\tArea (cm²)\tPower (mW)\nA\t45.1\t1.3\nB\t31.4\t1.1"
    reading = {"page": 1, "line": 3, "label": "Area", "value": "45.1", "unit": "cm²"}
    lines = source_lines([page], 1, 1)
    result = preview("sample", [page], lines, [], {"items": [reading]})
    [candidate] = result["items"]
    assert candidate.pop("existing") is False
    assert candidate["display_name"] == "Area"
    assert validated("sample", [page], Selection(**candidate))["display_name"] == "Area"
    candidate["display_name"] = "Power"
    assert validated("sample", [page], Selection(**candidate))["display_name"] == "文献参数"


def test_no_inline_unit_invented_from_unrelated_column():
    row = "A\t5\t5"
    page = f"Table 2\nID\tFirst (m/s)\tSecond (m/s)\n{row}\nB\t7\t9"
    with pytest.raises(ValueError):
        select(page, "5", "m/s", line=row)


def test_request_and_result_bounds():
    for pages in [[" "], ["", "x" * MAX_CHARS], ["x" * (MAX_CHARS + 1)]]:
        with pytest.raises(ValueError):
            source_lines(pages, 1, 1)
    assert source_lines([" x\n\n y "], 1, 1) == {(1, 1): "x", (1, 3): "y"}
    pages = ["Reading 10 mW"]
    item = {"page": 1, "line": 1, "label": "Reading", "unit": "mW", "value": "10"}
    result = preview(
        "test", pages, source_lines(pages, 1, 1), [], {"items": [item] * (MAX_ITEMS + 2)}
    )
    assert result["limited"] and result["discarded"] == MAX_ITEMS + 1 and len(result["items"]) == 1


@pytest.mark.parametrize(
    "quote,value,unit,expected",
    [
        ("溶液浓度为 2.75 mg mL-1。", "2.75 mg mL-1", "", ("2.75", "mg mL-1")),
        ("波长变化约 6.0 nm。", "约 6.0", "nm", ("6.0", "nm")),
        ("The voltage was approximately 2.4 V.", "approximately 2.4 V", "", ("2.4", "V")),
        ("浓度 1.1 mg mL-1。", "1.1 mg", "", None),
        ("约 8.5 nm 和 8.5 eV。", "约 8.5", "eV", None),
        ("测得 10.52 µm", "0.52 µm", "", None),
        ("坐标为 0.5，0.8", "0.5，0.8", "", None),
        ("偏压 1.4 至 4.5 V", "4.5 V", "", None),
        ("数据 1.3 mA", "约 1.3", "mA", None),
    ],
)
def test_only_repair_verbatim_field_boundaries(quote, value, unit, expected):
    row = {"page": 1, "line": 1, "label": "", "value": value, "unit": unit}
    data = preview("test", [quote], source_lines([quote], 1, 1), [], {"items": [row]})
    if expected is None:
        assert data["discarded"] == 1 and not data["items"]
    else:
        [item] = data["items"]
        assert (item["value_text"], item["unit"]) == expected
        assert item["quote"] == quote
        item.pop("existing")
        assert (
            validated("test", [quote], Selection(**item))["verification_status"] == "pending_review"
        )
