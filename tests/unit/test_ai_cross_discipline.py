"""General evidence checks using invented measurements, never excerpts from the benchmark."""

import pytest

from backend.ai_evidence import Selection, preview, source_lines, validated
from backend.review_report import quote_spans


def extract(line, value, unit):
    result = {"items": [{"page": 1, "line": 1, "label": "", "value": value, "unit": unit}]}
    return preview("example", [line], source_lines([line], 1, 1), [], result)["items"]


@pytest.mark.parametrize(
    "line,raw,unit,expected",
    [
        ("Control accounted for 8.10% of total.", "8.10%", "%", "8.10"),
        ("Beam length 10.5 mm.", "10.5 mm", "mm", "10.5"),
        ("Fitted shift ±4.0 mas.", "±4.0 mas", "mas", "±4.0"),
        ("吸光度在 0.13~0.29 之 间变化。", "0.13~0.29", "", "0.13~0.29"),
        ("指数在 1.12 到 1.25 之间。", "1.12 到 1.25", "", "1.12 到 1.25"),
    ],
)
def test_verbatim_recovery(line, raw, unit, expected):
    [item] = extract(line, raw, unit)
    assert (item["value_text"], item["unit"], item["quote"]) == (expected, unit, line)


@pytest.mark.parametrize(
    "line,value,unit",
    [
        ("Threshold 7.00 kHz", "7.00 kHz", "Hz"),
        ("Difference ±4.0 mas", "4.0 mas", "mas"),
        ("Area 10 cm²", "10 cm", "cm"),
        ("Length 17.25 mm", "7.25 mm", "mm"),
        ("Depth 1.2–2.3 m 之间", "1.2–2.3", ""),
        ("Price 6.1% in one group, 4.1 W in another", "6.1%", "W"),
        ("Angles 1.2, …, 9.8 deg", "1.2, …, 9.8", "deg"),
        ("Measured 3.20 ± 0.04 K.", "0.04 K", "K"),
        ("Measured 3.20 ± 0.04 K.", "± 0.04 K", "K"),
    ],
)
def test_ambiguous_fragments_stay_excluded(line, value, unit):
    assert extract(line, value, unit) == []


@pytest.mark.parametrize(
    "line,value,unit",
    [
        ("Mean contribution ~€6.25 per response.", "6.25", "€"),
        ("Cost £ 3.80, amount 54.", "3.80", "£"),
        ("Median ₹15.30.", "15.30", "₹"),
        ("票价为 ￥ 12.40。", "12.40", "￥"),
        ("Reported cost 4.60 €.", "4.60", "€"),
    ],
)
def test_currency_must_border_the_same_complete_number(line, value, unit):
    [item] = extract(line, value, unit)
    item.pop("existing")
    parsed = validated("example", [line], Selection(**item))
    highlighted = [t.value for t in quote_spans(parsed, parsed["evidence"][0]) if t.fill]
    assert len(highlighted) == 1 and unit in highlighted[0] and value in highlighted[0]


@pytest.mark.parametrize(
    "line,value,unit",
    [
        ("Cost €15.30.", "5.30", "€"),
        ("Cost €15.30.", "15.30", ""),
        ("Cost £15.30, changed to €19.", "15.30", "€"),
        ("Cost €15.30/kg.", "15.30", "€"),
        ("Cost -€15.30.", "15.30", "€"),
        ("Cost €\t15.30.", "15.30", "€"),
    ],
)
def test_currency_never_detaches_from_its_value(line, value, unit):
    assert not extract(line, value, unit)


def test_horizontal_header_with_equal_values_is_one_row_reference_only():
    page = "Table 4. Cameras\nFrame rate [fps]\t25\t60\nExposure [µs]\t8\t8"
    result = {
        "items": [
            {"page": 1, "line": i, "label": "", "value": v, "unit": u}
            for i, v, u in [(2, "25", "fps"), (2, "60", "fps"), (3, "8", "µs"), (3, "8", "µs")]
        ]
    }
    items = preview("sample", [page], source_lines([page], 1, 1), [], result)["items"]
    assert [i["value_text"] for i in items] == ["25", "60", "8"]
    items[-1].pop("existing")
    checked = validated("sample", [page], Selection(**items[-1]))
    assert "同值" in checked["evidence"][0]["location"]
    mixed = page.replace("60", "60\t90").replace("8\t8", "8\t8\t9")
    check = preview("sample", [mixed], source_lines([mixed], 1, 1), [], result)
    assert all(i["unit"] != "µs" for i in check["items"])


@pytest.mark.parametrize("phrase", ["< .03", ">= 7", "≤ 2.5", "at least 6", "more than 9"])
def test_bound_is_verbatim_and_remains_a_bound_on_save(phrase):
    value = phrase.split()[-1]
    line = f"Observed threshold {phrase}."
    [item] = extract(line, phrase, "")
    assert item["value_text"] == value
    assert "界" in item["display_name"]
    item.pop("existing")
    checked = validated("example", [line], Selection(**item))
    assert checked["display_name"] == item["display_name"]
    assert not extract("Measured 7.", ">= 7", "")


def test_cited_result_is_not_our_measurement_even_across_a_line_break():
    page = "Earlier, Zhao et al. [22] measured the signal\nat 0.35 mA, while we measured 0.41 mA."
    line = page.splitlines()[1]
    cited = Selection(page=1, quote=line, value_text="0.35", unit="mA", display_name="电流")
    with pytest.raises(ValueError, match="他人"):
        validated("sample", [page], cited)
    own = cited.model_copy(update={"value_text": "0.41"})
    assert validated("sample", [page], own)["value_text"] == "0.41"
    assert not extract("Wang et al. (2019) reported 5.4 ms.", "5.4", "ms")
    assert extract("Wang et al. [2] reported 5.4 ms. Our delay was 4 ms.", "4", "ms")
    assert extract("Following Lee et al. [3], we tested 80 mV.", "80", "mV")


def test_count_noun_needs_the_same_literal_evidence():
    page = "There were 17 independent readings, with 5 batches."
    submitted = {
        "items": [
            {"page": 1, "line": 1, "label": label, "value": value, "unit": ""}
            for label, value in [
                ("independent readings", "17"),
                ("number of batches", "5"),
                ("number of seconds", "5"),
                ("calculated samples", "17"),
            ]
        ]
    }
    result = preview("sample", [page], source_lines([page], 1, 1), [], submitted)
    assert [(i["value_text"], i["unit"]) for i in result["items"]] == [
        ("17", "independent readings"),
        ("5", "batches"),
    ]
    assert all(i["quote"] == page for i in result["items"])


@pytest.mark.parametrize(
    "line,raw,unit",
    [
        ("Signal from 1.20 mV to 6.30 mV.", "1.20 至 6.30", "mV"),
        ("Cost between ~£1.20 and ~£6.30.", "~1.20 至 ~6.30", "£"),
        ("检测范围从 1.20 ms 到 6.30 ms。", "1.20–6.30", "ms"),
    ],
)
def test_explicit_range_endpoints_each_need_their_own_exact_unit(line, raw, unit):
    items = extract(line, raw, unit)
    assert [(i["value_text"], i["unit"]) for i in items] == [("1.20", unit), ("6.30", unit)]
    assert all(i["quote"] == line for i in items)


@pytest.mark.parametrize(
    "line",
    [
        "Signal from 1.20 to 6.30 mV.",
        "Between 1.20 V and 6.30 mV.",
        "Values 1.20 mV and 6.30 mV.",
        "Range 1.20 mV\tto 6.30 mV.",
        "Range 1.20 mV to 6.30 mV/s.",
        "Signal from 11.20 mV to 6.30 mV.",
    ],
)
def test_never_repair_a_range_by_adding_a_missing_unit_or_gluing_values(line):
    assert not extract(line, "1.20 至 6.30", "mV")


def test_shared_unit_range_stays_whole_and_expansion_respects_limit(monkeypatch):
    from backend import ai_evidence

    assert extract("Signal 1.20–6.30 mV.", "1.20–6.30", "mV")[0]["value_text"] == "1.20–6.30"
    line = "Signal from 1.20 mV to 6.30 mV."
    reply = {"items": [{"page": 1, "line": 1, "label": "", "unit": "mV", "value": "1.20–6.30"}]}
    original = preview("sample", [line], source_lines([line], 1, 1), [], reply)
    assert original["discarded"] == 0 and len(original["items"]) == 2
    monkeypatch.setattr(ai_evidence, "MAX_ITEMS", 1)
    result = preview("sample", [line], source_lines([line], 1, 1), [], reply)
    assert result["limited"] and not result["items"]


def test_range_marker_can_wrap_but_the_two_explicit_endpoints_cannot():
    page = "The response varied between\n~€5.40 and ~€6.70."
    reply = {"items": [{"page": 1, "line": 2, "label": "", "unit": "€", "value": "~5.40 至 ~6.70"}]}
    lines = source_lines([page], 1, 1)
    result = preview("example", [page], lines, [], reply)
    assert [i["value_text"] for i in result["items"]] == ["5.40", "6.70"]
    assert all("约" in i["display_name"] and i["quote"] == lines[1, 2] for i in result["items"])
    split = "The response varied between ~€5.40\nand ~€6.70."
    assert not preview("example", [split], source_lines([split], 1, 1), [], reply)["items"]
