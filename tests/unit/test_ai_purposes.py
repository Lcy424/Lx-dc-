"""Purpose-specific system messages and local provenance gates."""

import pytest

from backend.ai_client import SYSTEM, prompts, system_prompt
from backend.ai_outputs import MAX_SOURCE_CHARTS, plot_options, source_charts


def test_purposes_are_bounded():
    values = prompts()
    assert set(values) == {"extract", "prelab", "plot", "humanities", "science"}
    assert values["extract"] == SYSTEM
    assert "留空" in values["prelab"] and "文献依据" in values["prelab"]
    assert "同组同行" in values["plot"] and "禁止插值" in values["plot"]
    assert all("不替人核验" in v for v in values.values())
    assert all("不推测数据" in values[p] for p in ("extract", "plot"))
    assert "不推算" in values["prelab"] and "研究人员批注留空" in values["prelab"]
    with pytest.raises(ValueError):
        system_prompt("custom prompt text")


def table(rows, num=1, header="Time (s)\tSignal (mV)"):
    return "\n".join([f"Table {num}. Synthetic readings", header, *rows])


def values(rows, page=1):
    return [
        {"page": page, "quote": row, "value_text": v, "unit": unit}
        for row in rows
        for v, unit in zip(row.split("\t"), ("s", "mV"), strict=True)
        if v
    ]


def test_plot_requires_two_distinct_pairs_with_complete_evidence():
    rows = ["0\t3.00", "1\t4.25", "2\t5"]
    items = values(rows)
    [option] = plot_options([table(rows)], items[:3] + items[4:])
    assert (option["x"], option["y"]) == ("Time (s)", "Signal (mV)")
    assert option["points"] == [["0", "3.00"], ["2", "5"]]
    assert option["rows"] == [1, 3]
    assert option["page"] == 1
    assert plot_options([table(rows)], items[1:5]) == []
    assert plot_options([table(rows)], [{**a, "quote": "forged"} for a in items]) == []
    assert plot_options([table(rows)], [{**a, "unit": "mA"} for a in items]) == []


@pytest.mark.parametrize(
    "rows",
    [
        ["1\t4", "1\t5"],
        ["1\t4", "2\t4 ± 1"],
        ["1\t4", "2\t3–5"],
        ["1\t4", "2\t"],
        ["1\t4", "2\t1e999"],
        ["1\t4", "2\tNaN"],
        ["1\t4", "1\t4"],
    ],
)
def test_no_invented_or_unsafe_point(rows):
    assert plot_options([table(rows)], values(rows)) == []
    assert not source_charts([table(rows)], 1, 1, [])["charts"]


def test_no_cross_page_table_or_group_join():
    rows = ["1\t3", "2\t6"]
    assert plot_options([table(rows)] * 2, values(rows[:1]) + values(rows[1:], 2)) == []
    separate = table(rows[:1]) + "\n" + table(rows[1:], num=2)
    assert plot_options([separate], values(rows)) == []
    assert plot_options([table(["Control", rows[0], "Target", rows[1]])], values(rows)) == []
    assert plot_options([table(rows, header="(s)\t(mV)")], values(rows)) == []
    assert plot_options(["1 s, 3 mV.\n2 s, 6 mV."], values(rows)) == []


@pytest.mark.parametrize("header", ["Group", "组别", "Treatment", "样品"])
def test_plot_separates_explicit_group_columns_and_ignores_unlabelled_rows(header):
    rows = ["A\t1\t4", "B\t2\t3", "A\t2\t5", "B\t1\t8", "\t3\t9"]
    text = table(rows, header=header + "\tTime (s)\tLevel (mV)")
    picks = [
        {"page": 1, "quote": row.strip(), "value_text": value, "unit": unit}
        for row in rows
        for value, unit in zip(row.split("\t")[1:], ["s", "mV"], strict=True)
    ]
    options = plot_options([text], picks)
    assert [(chart["group"], chart["rows"]) for chart in options] == [
        (f"{header} A", [1, 3]),
        (f"{header} B", [2, 4]),
    ]
    assert plot_options([text], picks[:4]) == []


def test_rejected_table_values_never_enter_a_chart():
    rows = ["1\t4", "2\t5"]
    rejected = {
        "verification_status": "rejected",
        "value_text": "4",
        "unit": "mV",
        "evidence": [{"page": 1, "quote": rows[0]}],
    }
    assert plot_options([table(rows)], values(rows), [rejected]) == []


def test_offline_pairs_respect_selection_rejections_and_original_rows():
    rows = ["0\t3.00", "1\t4.25", "2\t5"]
    pages = [table(rows, 1), table(rows, 2)]
    reject = {
        "evidence": [{"page": 2, "quote": rows[1]}],
        "unit": "mV",
        "value_text": "4.25",
        "verification_status": "rejected",
    }
    [chart] = source_charts(pages, 2, 2, [reject])["charts"]
    assert chart["table"] == "2" and chart["page"] == 2 and chart["anchor"] == rows[0]
    assert chart["points"] == [["0", "3.00"], ["2", "5"]] and chart["rows"] == [1, 3]


@pytest.mark.parametrize("tables", [("1(a)", "1(b)"), ("24（a）", "24（b）")])
def test_plots_preserve_subtable_labels_and_do_not_mix_conditions(tables):
    a, b = ["1\t2", "2\t3"], ["1\t6", "2\t7"]
    text = table(a, tables[0]) + "\n" + table(b, tables[1])
    for charts in (
        source_charts([text], 1, 1, [])["charts"],
        plot_options([text], values(a + b)),
    ):
        assert [c["table"] for c in charts] == list(tables)
        assert [c["points"][0] for c in charts] == [["1", "2"], ["1", "6"]]


def test_source_charts_limit_complete_pairs_instead_of_truncating_rows():
    pages = [table(["1\t3", "2\t5", "3\t7"])] * (MAX_SOURCE_CHARTS + 1)
    summary = source_charts(pages, 1, len(pages), [])
    assert summary["limited"] and len(summary["charts"]) == MAX_SOURCE_CHARTS
    assert all(len(c["points"]) == 3 for c in summary["charts"])


@pytest.mark.parametrize(
    "column",
    [
        "Voltage (v)",
        "POWER [w]",
        "电压（v）",
        "功率 (w)",
        "输出功率（w）",
        "Input voltage (v)",
        "Mechanical power (w)",
        "额定电压 [v]",
    ],
)
def test_publisher_case_is_retained_only_for_labelled_preview(column):
    rows = ["1\t4", "2\t6"]
    text = table(rows, header="Time (s)\t" + column)
    [chart] = source_charts([text], 1, 1, [])["charts"]
    assert chart["literal_units"] and chart["y"] == column
    assert not plot_options([text], values(rows))


@pytest.mark.parametrize(
    "column",
    [
        "Speed (v)",
        "Duration (w)",
        "Voltage (w)",
        "V (v)",
        "量 (v)",
        "Power per area (w)",
        "Relative power (w)",
        "Power (v)",
        "功率密度（w）",
        "Normalized voltage (v)",
    ],
)
def test_lower_case_variables_do_not_acquire_units(column):
    text = table(["1\t4", "2\t6"], header="Time (s)\t" + column)
    assert not source_charts([text], 1, 1, [])["charts"]
