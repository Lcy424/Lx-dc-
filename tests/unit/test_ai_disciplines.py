"""Scoring uses synthetic text here. The real PDF set stays outside the repository."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from backend.ai_evidence import source_lines
from scripts.check_ai_disciplines import MANIFEST, reference, sample, score


def test_manifest_is_pinned_and_checkpoints_are_distinct():
    cases = json.loads(MANIFEST.read_bytes())
    assert len({c["id"] for c in cases}) == len({c["sha256"] for c in cases}) == len(cases)
    assert any(not case["expected"] for case in cases)
    for case in cases:
        assert re.fullmatch(r"[a-z]+", case["id"])
        assert re.fullmatch(r"[0-9a-f]{64}", case["sha256"])
        assert case["url"].startswith("https://")
        start, end = case["lines"]
        assert case["page"] > 0 and 0 < start <= end
        checks = case["expected"]
        assert len(checks) == len({tuple(entry) for entry in checks})
        assert all(start <= i <= end and value for i, value, unit in checks)


def test_reference_rejects_other_editions():
    case = json.loads(MANIFEST.read_bytes())[0]
    with TemporaryDirectory() as directory:
        (Path(directory) / (case["id"] + ".pdf")).write_bytes(b"wrong version")
        with pytest.raises(ValueError, match="edition"):
            sample(case, Path(directory))


def test_score_distinguishes_field_repairs_drops_wrong_rows_and_extra_candidates():
    pages = ["Yield 7.10%.\nControl 7.10%.\nError 4 mm.\nLength 10 m."]
    lines = source_lines(pages, 1, 1)
    case = {
        "page": 1,
        "sha256": "a" * 64,
        "expected": [[1, "7.10", "%"], [2, "7.10", "%"], [3, "4", "mm"]],
    }
    answer = reference(case)
    rows = answer["items"]
    rows[0]["value"] += "%"
    rows[1]["line"] = 1
    rows[1]["unit"] = "m"
    rows[2]["untrusted"] = "extra"
    rows.append(dict(rows[0], line=4, value="10", unit="m"))
    result = score(case, pages, lines, answer)
    assert (result["expected"], result["raw"], result["kept"]) == (3, 1, 1)
    assert result["accepted"] == 2 and result["proposed"] == 4
    assert result["recovered"] == [1] and result["filtered"] == [3]
    assert result["missing"] == [2, 3]
