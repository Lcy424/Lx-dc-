"""A photograph supplies candidates, never fabricated readings."""

import io
import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from backend import experiment_tools as tools
from backend import photo_table as table
from scripts.origin_worker import legend_lines, literal, measurement


def cell(s, col, row, confidence=1, slope=0):
    x = col * 120 + 70
    y = 20 + row * 38
    box = [
        [a - slope * b, b + slope * a]
        for a, b in ((x - 28, y - 9), (x + 28, y - 9), (x + 28, y + 9), (x - 28, y + 9))
    ]
    return (s, confidence, box)


def readings(rows, slope=0):
    return [
        cell(s, i, j, slope=slope)
        for j, row in enumerate(rows)
        for i, s in enumerate(row)
        if s is not None
    ][::-1]


@pytest.mark.parametrize("slope", [0, 0.07, -0.12])
def test_deskew_without_shifting_or_filling(slope):
    boxes = readings(
        [["t (s)", "A", "B"], ["0", "0.100", "−3"], ["1", None, "4.25"], ["2", "1.2", "6"]], slope
    )
    x = table.reconstruct(boxes)
    assert x["columns"] == ["t (s)", "A", "B"]
    assert x["rows"] == [["0", "0.100", "-3"], ["1", "", "4.25"], ["2", "1.2", "6"]]
    assert x["uncertain"] == [[0, 2], [1, 1]]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("−1.20E−03", "-1.20E-03"),
        ("2.6×10⁻³", "2.6e-3"),
        ("5×10^4", "5e4"),
        ("＋０．２５", "+0.25"),
        ("4.807 2 × 10−2", "4.8072e-2"),
        ("1\u202f500", "1500"),
        ("1 234 567.024 00", "1234567.02400"),
        ("0.6", "0.6"),
        (".35", ".35"),
    ],
)
def test_explicit_numbers_preserve_sign_and_significance(raw, expected):
    assert table.numeric_text(raw) == expected
    assert table.is_number(expected)


@pytest.mark.parametrize(
    "raw",
    [
        "NaN",
        "1e400",
        "",
        "21 mV",
        "B.1",
        "0,14",
        "1×103",
        "10²",
        "3 1",
        "1e-2×10-3",
        "3 + 4",
        "①",
        "—",
    ],
)
def test_ambiguous_cell_is_not_silently_accepted(raw):
    assert not table.is_number(table.numeric_text(raw))


def test_merged_and_overlapping_boxes_need_review_even_with_high_scores():
    boxes = readings([["X", "Y", "Z"], ["1", "2", "3"], ["4", "5", "6"]])
    # Misread digits can spill in from another column or row.
    boxes[0] = ("6", 1, [(209, 84), (346, 84), (346, 108), (209, 108)])
    boxes[1] = ("5", 1, [(160, 84), (220, 84), (220, 108), (160, 108)])
    boxes[2] = ("4", 1, [(50, 76), (90, 76), (90, 116), (50, 116)])
    x = table.reconstruct(boxes)
    assert x["rows"][1] == ["4", "5", "6"]
    assert x["uncertain"] == [[1, 0], [1, 1], [1, 2]]


def test_header_looks_numeric_and_low_confidence_value_is_retained():
    boxes = readings(
        [["样品", "0", "Ta", "温度(C)"], ["0", "2.50", "3", "4"], ["1", "4.10", "4", "5"]]
    )
    boxes[0] = cell("5", 3, 2, 0.56)
    x = table.reconstruct(boxes)
    assert x["columns"] == ["样品", "0", "Ta", "温度(C)"]
    assert x["review_headers"] == [1, 3]
    assert len(x["rows"]) == 2
    assert x["rows"][1][3] == "5"
    assert x["uncertain"] == [[1, 3]]


def test_numbers_without_headers_are_never_consumed_as_column_names():
    x = table.reconstruct(readings([["420", "460", "520"], ["0.4", "0.5", "0.6"]]))
    assert x["columns"] == ["", "", ""]
    assert x["rows"][0] == ["420", "460", "520"]
    assert x["review_headers"] == [0, 1, 2]


def test_entire_missing_column_is_not_folded_into_neighbor():
    x = table.reconstruct(readings([["t", "before", "after"], ["1", None, "7"], ["2", None, "8"]]))
    assert x["columns"] == ["t", "before", "after"]
    assert x["rows"] == [["1", "", "7"], ["2", "", "8"]]
    assert x["uncertain"] == [[0, 1], [1, 1]]


def test_single_values_at_table_edges_and_interior_gaps_are_retained():
    x = table.reconstruct(
        readings([["X", "Y"], ["1", None], ["2", "4"], ["3", "5"], [], ["5", "7"], [None, "8"]])
    )
    assert x["rows"] == [["1", ""], ["2", "4"], ["3", "5"], ["5", "7"], ["", "8"]]
    assert any("漏行" in note for note in x["warnings"])


def test_do_not_merge_nearby_numbers_detected_in_separate_boxes():
    x = table.reconstruct(
        readings([["X", "Y", "Z"], ["1", "2", "3"], ["4", "5", "6"]]) + [cell("100", 1.15, 2)]
    )
    assert [1, 1] in x["uncertain"]
    assert x["rows"][1][1] == "5 100"


@pytest.mark.parametrize(
    "rows", [[], [["photo"], ["only"]], [["X", "Y"], ["1", "?"]], [["1", "2"]] * 201, [["1"] * 13]]
)
def test_empty_or_oversized_structure_is_rejected(rows):
    with pytest.raises(ValueError):
        table.reconstruct(readings(rows))


def jpeg():
    image = Image.new("RGB", (160, 120), "white")
    meta = Image.Exif()
    meta[274] = 6
    meta[270] = "private inscription"
    stream = io.BytesIO()
    image.save(stream, "JPEG", exif=meta)
    return stream.getvalue()


def test_pixels_only_orientation_applied_before_worker(monkeypatch):
    def worker(tool, payload, timeout):
        assert tool == "ocr" and timeout > 0
        assert b"private inscription" not in payload
        with Image.open(io.BytesIO(payload)) as image:
            assert image.size == (120, 160) and image.format == "PNG"
            assert not image.getexif()
        return json.dumps(readings([["t", "u"], ["1", "2"]])).encode()

    monkeypatch.setattr(tools, "_worker", worker)
    assert tools.recognize(jpeg())["rows"] == [["1", "2"]]


def test_only_tight_uncertain_crops_are_read_twice_and_disagreements_marked(monkeypatch):
    raw = readings([["t", "A"], ["1", "30.5"], ["2", "0.7"]])
    # The last box is clipped by the right edge.
    raw[2] = cell("30.5", 1, 1, confidence=0.7)
    second = readings([["t", "B"], ["1", "0.5"], ["2", "0.7"]])
    sizes = []

    def worker(tool, payload, timeout):
        with Image.open(io.BytesIO(payload)) as image:
            sizes.append(image.size)
        return json.dumps(raw if len(sizes) == 1 else second).encode()

    monkeypatch.setattr(tools, "_worker", worker)
    x = tools.recognize(jpeg())
    assert len(sizes) == 2 and sizes[1][0] > sizes[0][0]
    assert x["rows"] == [["1", "0.5"], ["2", "0.7"]]
    assert x["uncertain"] == [[0, 1]] and x["review_headers"] == [1]
    assert any("差异" in w for w in x["warnings"])
    raw[2] = cell("30.5", 1, 1)
    sizes.clear()
    assert tools.recognize(jpeg())["rows"][0][1] == "30.5"
    assert len(sizes) == 1


def test_joined_rows_must_be_detected_again_and_reviewed(monkeypatch):
    batches = iter(
        [readings([["9.0 0.33"], ["5.30.14"]]), readings([["9.0", "0.33"], ["5.3", "0.14"]])]
    )
    monkeypatch.setattr(tools, "_boxes", lambda _: next(batches))
    x = tools.recognize(jpeg())
    assert x["rows"] == [["9.0", "0.33"], ["5.3", "0.14"]]
    assert x["uncertain"] == [[0, 0], [0, 1], [1, 0], [1, 1]]
    assert "粘连" in x["warnings"][-1]


@pytest.mark.parametrize(
    "data",
    [
        [["9.0", "0.33"]],
        [["9.0", "0.33"], ["5.3", "0.15"]],
        [["9.0", "0.33"], ["5.3", None]],
    ],
)
def test_joined_rows_are_never_split_by_guessing(monkeypatch, data):
    batches = iter([readings([["9.0 0.33"], ["5.30.14"]]), readings(data)])
    monkeypatch.setattr(tools, "_boxes", lambda _: next(batches))
    with pytest.raises(ValueError, match="列间距"):
        tools.recognize(jpeg())


def test_misaligned_repeat_never_replaces_rows():
    first = table.reconstruct(readings([["x", "y"], ["1", "2"], ["3", "4"]]))
    second = table.reconstruct(readings([["x", "y"], ["1", "2"]]))
    result = table.compare_readings(first, second)
    assert len(result["rows"]) == 2
    assert "行列数" in result["warnings"][-1]


def test_size_limits_and_corrupt_images_are_checked_before_ocr(monkeypatch):
    monkeypatch.setattr(tools, "MAX_PIXELS", 100)
    for raw in (b"%PDF-1.5", jpeg(), b"\x89PNG\r\n"):
        with pytest.raises(ValueError):
            tools.image_bytes(raw)


def test_worker_errors_do_not_echo_paths_or_secrets(monkeypatch):
    interpreter = Path(__file__)
    monkeypatch.setattr(tools, "interpreter", lambda _: interpreter)
    monkeypatch.setenv("MODEL_API_KEY", "example-secret")

    def fail(command, **kw):
        assert "MODEL_API_KEY" not in kw["env"]
        assert "-I" in command and "-B" in command and "example-secret" not in str(command)
        assert kw["input"] == b"pixels"
        raise subprocess.TimeoutExpired(command, 1, stderr="example-secret")

    monkeypatch.setattr(tools.subprocess, "run", fail)
    with pytest.raises(tools.ToolError, match="超时") as exc:
        tools._worker("ocr", b"pixels", 1)
    assert "example-secret" not in str(exc.value)
    monkeypatch.setattr(tools, "interpreter", lambda _: Path(__file__).with_suffix(".missing"))
    with pytest.raises(tools.ToolError, match="可选组件"):
        tools._worker("ocr", b"", 1)


def test_native_labels_are_literal_and_units_are_kept():
    assert measurement("温度 (°C)") == ("温度", "°C")
    assert measurement("面积 / cm²") == ("面积", "cm²")
    assert measurement("浓度 / mol/L") == ("浓度", "mol/L")
    assert measurement("强度 (%)") == ("强度", "%")
    assert measurement("pressure") == ("pressure", "")
    safe = literal("图例\\x; %(a) $(b)\n%s")
    assert all(token not in safe for token in ("\\", ";", "%(", "$(", "\n", "%s"))
    entries = [("", "abcde" * 8), ("", "e" * 34)]
    lines = legend_lines(entries, "模拟数据")
    assert len(lines) > 1 and "模拟数据" in lines[-1]


def test_project_uses_only_saved_coordinates(monkeypatch):
    monkeypatch.setattr(tools, "has_origin", lambda: False)
    with pytest.raises(tools.ToolError, match="Origin"):
        tools.project({}, "line", False)
    seen = []

    def worker(tool, payload, timeout, folder):
        assert tool == "origin"
        seen.append(json.loads(payload))
        (Path(folder) / "chart.opju").write_bytes(b"x" * 1500)

    monkeypatch.setattr(tools, "_worker", worker)
    monkeypatch.setattr(tools, "has_origin", lambda: True)
    plot = {
        "data_origin": "real",
        "experiment_id": "r1",
        "plot_id": "p1",
        "points": [[1, 2]],
        "plot_config": {"x": "A", "y": "B"},
    }
    assert len(tools.project(plot, "line", False)) == 1500
    plot["plot_config"]["chart"] = {
        "axes": {},
        "series": [
            {"x": "A", "y": "B", "label": "one", "side": "left"},
            {
                "x": "C",
                "y": "D",
                "label": "two",
                "side": "right",
                "points": [[9, 6]],
                "experiment_id": "r2",
            },
        ],
    }
    tools.project(plot, "scatter", True)
    assert seen[0]["series"][0]["points"] == [[1, 2]]
    assert seen[1]["series"][1]["points"] == [[9, 6]]
    assert seen[1]["series"][1]["experiment"] == "r2"
    assert seen[1]["mode"] == "scatter" and seen[1]["grid"] is True
