"""Map line spans to the local PDF. Never present ungrounded wording as a source."""

import pytest

from backend import reading
from backend.ai_evidence import source_lines


def note(**fields):
    return dict({"page": 1, "first": 1, "last": 1, "kind": "claim", "point": "评注"}, **fields)


def read(items, text="作者认为译者保留了意象。\n\n另一译者选择替换。", *, lines=None):
    pages = [text]
    return reading.preview(
        pages,
        source_lines(pages, 1, 1) if lines is None else lines,
        {"items": items},
        "humanities",
    )


def test_only_original_text_including_blank_lines_is_quoted():
    result = read([note(last=3), note(last=3, point="重复"), note(kind="material")])
    assert result["discarded"] == 1
    assert result["passages"][0]["quote"] == "作者认为译者保留了意象。\n\n另一译者选择替换。"
    assert result["passages"][0]["label"] == "作者观点"
    assert result["items"] == []


@pytest.mark.parametrize(
    "fields",
    [
        {"page": 2},
        {"page": True},
        {"first": "1"},
        {"first": 3},
        {"first": 2, "last": 2},
        {"kind": "experiment"},
        {"quote": "伪造的引文"},
        {"checked": True},
        {"point": ""},
    ],
)
def test_invalid_or_extra_fields(fields):
    assert read([note(**fields)])["discarded"] == 1


def test_discontinuous_selection_rejected():
    rows = {(1, 1): "A", (1, 3): "B"}
    assert read([note(last=3)], "A\nexcluded\nB", lines=rows)["discarded"] == 1


def test_unsupported_numbers_and_long_spans_do_not_carry_claims():
    text = "Measured 3.6 mV."
    first, second = read([note(point="测得 3.6 mV"), note(kind="method", point="测得 6 mV")], text)[
        "passages"
    ]
    assert first["point"] == "测得 3.6 mV"
    assert second["point"] == "" and second["quote"] == text
    many = "\n".join(["Line"] * 17)
    r = read([note(last=8), note(last=9), note(last=17)], many)
    assert r["discarded"] == 1
    short, long = r["passages"]
    assert not short["broad"] and short["point"]
    assert long["broad"] and not long["point"] and long["quote"].count("\n") == 8
    assert read([note()], "x" * 901)["passages"][0]["broad"]
    assert not read([note()], "x" * 1801)["passages"]


def test_references_and_truncated_response():
    assert not read([])["passages"]
    result = read([note()] * 11)
    assert result["limited"] and result["discarded"] == 10


def test_context_never_extends_the_measured_span_and_round_trips_exact_text():
    text = "Before   \n\n  Original  \n  After"
    passage = read([note(first=3, last=3)], text)["passages"][0]
    assert passage["first"] == passage["last"] == 3 and passage["quote"] == "Original"
    assert passage["before"] + passage["quote"] + passage["after"] == text
    limited = read([note(first=3, last=3)], text, lines={(1, 3): "Original"})["passages"][0]
    assert "before" not in limited and "after" not in limited
    long = read([note()], "Excerpt\n" + "A" * 1800)["passages"][0]
    assert "after" not in long


@pytest.mark.parametrize(
    "text,point",
    [
        ("Observed 3.6 mV.", "读数为 3.6 V。"),
        ("Yield 23% at 40 °C.", "收率40%，温度23 °C。"),
        ("The threshold was p < .05.", "p > .05"),
        ("p was at least 0.5.", "p 至多 0.5"),
        ("An estimated 1.4–1.7 mm.", "直径1.7 mm。"),
        ("Pressure: 2×10−4 Pa.", "压强2 Pa。"),
        ("The path was 10 ± 2 m.", "距离为 10 m。"),
        ("More than 880 000 observations.", "有 880 个观察。"),
        ("The baseline was 3.6 mV.\nControl 3.6 V.", "电压为3.6 V。"),
    ],
)
def test_reading_does_not_reassign_digits_or_drop_limits(text, point):
    entry = read([note(point=point)], text)["passages"][0]
    assert not entry["point"] and "context_point" not in entry
    assert entry["quote"] == text.splitlines()[0]


@pytest.mark.parametrize(
    "text,point",
    [
        ("A reading of 3.6 mV.", "3.6 mV"),
        ("p < .05", "p 小于 .05"),
        ("Stability 9 × 10−6 at 1 s.", "1 秒时为 9×10⁻⁶。"),
        ("More than 880 000 observations.", "超过880 000次。"),
        ("Reported 2.50 µm at 20 ℃.", "20 °C 下为 2.50 μm。"),
        ("Flow rate 2 m s−1.", "2 m s-1"),
    ],
)
def test_reading_preserves_matching_quantities_across_equivalent_glyphs(text, point):
    entry = read([note(point=point)], text)["passages"][0]
    assert entry["point"] == point and entry["quote"] == text


def test_context_suggestion_never_expands_an_anchor_or_crosses_an_unselected_line():
    rows = [note(point="厚度为 23 mm。", first=2, last=2)]
    text = "Thickness 23 mm\nAt the measurement site.\nNo estimate elsewhere."
    row = read(rows, text)["passages"][0]
    assert row["first"] == row["last"] == 2
    assert row["quote"] == "At the measurement site." and row["point"] == ""
    assert row["context_side"] == "before" and row["context_point"] == rows[0]["point"]
    restricted = read(rows, text, lines={(1, 2): row["quote"]})["passages"][0]
    assert not restricted["point"] and "context_point" not in restricted
    broad = read(rows, "23 mm\n" + "T" * 899)["passages"][0]
    assert not broad["point"] and "context_point" not in broad


def test_context_overlap_can_suggest_nearby_words_but_not_assert_a_correction():
    result = read(
        [note(point="比较唐代与明代建筑风格。")], "首先梳理史料。\n比较唐代与明代建筑风格。"
    )
    row = result["passages"][0]
    assert row["context_side"] == "after" and not row["point"]
    assert row["quote"] == "首先梳理史料。"
