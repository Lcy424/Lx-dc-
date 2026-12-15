"""Paper operations are anchored excerpts. Synthetic examples from unrelated fields."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

import pytest

from backend import method_drafts as drafts
from backend import methods, review_docx, store


def item(begin, end, action, subject="", page=1):
    return {"begin": begin, "end": end, "action": action, "subject": subject, "page": page}


def preview(text, *items):
    return methods.preview([text], 1, 1, {"items": items})


def test_optics_reorders_spans_keeps_conditions_and_discards_duplicates():
    first = "We aligned the two mirrors at 15.5 mm."
    second = "We recorded the signal for 0.50 s."
    a = item("We aligned", "15.5 mm.", "aligned", "two mirrors")
    b = item("We recorded", "0.50 s.", "recorded", "signal")
    result = preview(first + "\n" + second, b, a, a)
    assert result["discarded"] == 1
    x, y = result["steps"]
    assert x["description"] == first and y["description"] == second
    assert y["highlights"][1::2] == ["0.50 s"]
    assert y["ref"]["start"] == len(first) + 1
    assert all(not s["note"] and not s["checked"] for s in result["steps"])
    assert x["id"] == preview(first, a)["steps"][0]["id"]


def test_ceramic_treatment_includes_shared_condition_without_guessing_extra_actions():
    text = "样片切割为三组。所有后续步骤均在室温进行。\n对第 1 组 试 样 进 行 抛 光， 取 下 并 测 量 厚 度。"
    a = item("样片切割", "为三组。", "切割", "样片")
    b = item("第 1 组试样", "测量厚度。", "抛光测量", "试样")
    _, step = preview(text, b, a)["steps"]
    assert step["title"] == "试样 · 抛光、测量"
    assert step["description"].startswith("所有后续步骤均在室温进行。")
    assert "取下并测量厚度。" in step["description"]
    assert step["sources"][0]["quote"] == text.split("。", 1)[1]
    assert preview(text, dict(b, action="测量抛光"))["steps"] == []


@pytest.mark.parametrize("prefix", ["另一组得到 98%。", "2.3 结论\n\n", "References.\n"])
def test_unrelated_results_not_included(prefix):
    result = preview(
        "先拍摄正面。" + prefix + "随后对相片编码。",
        item("先拍摄", "正面。", "拍摄"),
        item("随后对", "相片编码。", "编码"),
    )
    assert result["steps"][1]["description"] == "随后对相片编码。"


def test_data_analysis_preserves_layout_spacing_digits_and_selected_page():
    text = "Rows 2 3 were classified manually."
    a = item("Rows 23", "manually.", "classified", "Rows 23", 2)
    result = methods.preview([text, text], 2, 2, {"items": [dict(a, page=1), a]})
    assert result["discarded"] == 1
    [row] = result["steps"]
    assert row["title"] == "Rows 2 3 · classified"
    assert row["sources"][0]["page"] == 2 and row["description"] == text


@pytest.mark.parametrize(
    "alter",
    [
        {"page": 2},
        {"action": "invented"},
        {"action": "350"},
        {"end": "3.50 nm."},
        {"note": "model generated opinion"},
        {"checked": True},
        {"stop": 2},
        {"begin": " "},
        {"page": True},
    ],
)
def test_invalid_evidence_and_model_supplied_comments_cannot_be_imported(alter):
    a = item("The scanner", "350 nm.", "used")
    result = preview("The scanner used 350 nm.", dict(a, **alter))
    assert not result["steps"] and result["discarded"] == 1


def test_number_only_response_does_not_turn_into_instructions():
    result = preview(
        "Signal was 100 mV.",
        {"page": 1, "line": 1, "label": "signal", "value": "100", "unit": "mV"},
    )
    assert result["steps"] == [] and result["items"] == []


def test_ambiguous_or_overlapping_anchors_do_not_make_multiple_steps():
    a = item("作者记录", "分钟。", "记录")
    assert not preview("作者记录 3 分钟。作者记录 4 分钟。", a)["steps"]
    assert not preview("作者记录 3 分钟。之后调整 5 分钟。", a)["steps"]
    b = item("记录 3", "分钟。", "记录")
    assert preview("作者记录 3 分钟。", a, b)["discarded"] == 1


def test_highlights_are_lossless_and_do_not_turn_into_new_parameter_rows():
    raw = (
        "传动比 1:0.28，1500 rpm，压力 < 2×10-4 Pa。0.1 mg mL-1，时长 0.20 s，厚度≈20 nm、≈20 nm。"
    )
    parts = methods.highlights(raw)
    assert "".join(parts) == raw
    assert parts[1::2] == [
        "1:0.28",
        "1500 rpm",
        "< 2×10-4 Pa",
        "0.1 mg mL-1",
        "0.20 s",
        "≈20 nm",
        "≈20 nm",
    ]


@pytest.fixture
def scratch():
    with TemporaryDirectory() as directory:
        yield Path(directory)


def test_draft_survives_failed_writes_bad_input_and_stale_revisions(scratch):
    db = scratch / "a.sqlite"
    paper = "demo"
    first = "Recorded water depth."
    pages = [first + " Recorded slope."]
    a = methods.Step(start=0, stop=len(first), page=1, action="Recorded", note="my note")
    b = methods.Step(start=len(first) + 1, stop=len(pages[0]), page=1, action="Recorded")
    current = drafts.save(db, paper, pages, [a], "")
    assert drafts.read(db, "unrelated", pages)["steps"] == []
    assert drafts.read(scratch / "b.sqlite", paper, pages)["steps"] == []
    with pytest.raises(store.Conflict):
        drafts.save(db, paper, pages, [b], current["revision"])
    with patch("backend.method_drafts.os.replace", side_effect=OSError), pytest.raises(ValueError):
        drafts.save(db, paper, pages, [a, b], current["revision"])
    assert drafts.read(db, paper, pages) == current
    added = drafts.save(db, paper, pages, [a, b], current["revision"])
    assert added["steps"][0]["note"] == "my note"
    assert len(drafts.evidence(db, paper, pages, 1)) == 2
    [file] = (scratch / "a.sqlite.methods").iterdir()
    file.write_text("{", "utf8")
    with pytest.raises(ValueError):
        drafts.read(db, paper, pages)
    assert drafts.evidence(db, paper, pages, 1) == []


def test_demo_report_is_labeled_and_uses_source_for_highlights():
    [row] = preview("We scanned for 0.50 s.", item("We scanned", "0.50 s.", "scanned"))["steps"]
    data = review_docx.method_document(
        {"paper_id": "demo", "title": "Sample", "is_demo": True}, [row]
    )
    with ZipFile(BytesIO(data)) as doc:
        text = doc.read("word/document.xml").decode()
    assert "模拟文献 · 模拟数据" in text and "待核对" in text
    assert "FFF0C7" in text and "0.50 s" in text and "研究人员批注" in text
