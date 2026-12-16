"""Offline reading checks. No network, database, credentials or model dependencies."""

import argparse
import hashlib
import json
from pathlib import Path

from backend import methods
from backend.ai_client import messages
from backend.ai_evidence import preview, source_lines
from backend.ai_guide import organize
from backend.literature import parse_pdf

MANIFEST = Path(__file__).resolve().parents[1] / "tests/fixtures/ai_disciplines.json"


def load_pdf(case, pdf_dir):
    data = (pdf_dir / (case["id"] + ".pdf")).read_bytes()
    if hashlib.sha256(data).hexdigest() != case["sha256"]:
        raise ValueError(f"{case['id']}: PDF differs from the pinned edition")
    return parse_pdf(data, case["id"])


def sample(case, pdf_dir):
    _, pages = load_pdf(case, pdf_dir)
    page = case["page"]
    start, end = case["lines"]
    lines = {
        key: text for key, text in source_lines(pages, page, page).items() if start <= key[1] <= end
    }
    if not lines:
        raise ValueError(f"{case['id']}: empty selection")
    return pages, lines


def reference(case):
    return {
        "items": [
            {"page": case["page"], "line": i, "label": "", "value": value, "unit": unit}
            for i, value, unit in case["expected"]
        ]
    }


def score(case, pages, lines, answer):
    """Measure literal replies and accepted readings separately. Do not grade extra values."""
    if not isinstance(answer, dict) or not isinstance(answer.get("items"), list):
        raise TypeError(f"{case['id']}: expected an object with an items list")
    proposed = answer["items"]
    result = preview("PAPER-" + case["sha256"][:24], pages, lines, [], answer)
    accepted = result["items"]
    page = case["page"]
    raw, kept = [], []
    for index, (line, value, unit) in enumerate(case["expected"], 1):
        if any(
            isinstance(row, dict)
            and type(row.get("page")) is int
            and type(row.get("line")) is int
            and (row["page"], row["line"], row.get("value"), row.get("unit"))
            == (page, line, value, unit)
            for row in proposed
        ):
            raw.append(index)
        if any(
            (row["page"], row["quote"], row["value_text"], row["unit"])
            == (page, lines[page, line], value, unit)
            for row in accepted
        ):
            kept.append(index)
    return {
        "expected": len(case["expected"]),
        "raw": len(raw),
        "kept": len(kept),
        "proposed": len(proposed),
        "accepted": len(accepted),
        "limited": result["limited"],
        "missing": [i for i in range(1, len(case["expected"]) + 1) if i not in kept],
        "recovered": [i for i in kept if i not in raw],
        "filtered": [i for i in raw if i not in kept],
    }


def check_methods(case, pages, lines, reply):
    """Check exact source spans. Never treat a successful replay as model recall."""
    page = case["page"]
    reference = {"items": [{"page": page, **case["operation"]}]}
    target = methods.preview(pages, page, page, reference)["steps"]
    excerpt = methods.compact("".join(lines.values()))
    if len(target) != 1 or methods.compact(target[0]["description"]) not in excerpt:
        raise ValueError(f"{case['id']}: reference operation has lost its source")
    answer = reference if reply is None else reply
    rows = methods.preview(pages, page, page, answer)["steps"]
    return {
        "anchors": 1,
        "matched": int(any(r["id"] == target[0]["id"] for r in rows)),
        "proposed": len(answer["items"]),
        "accepted": len(rows),
    }


def main():
    cases = json.loads(MANIFEST.read_bytes())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, required=True, help="Local PDFs named <id>.pdf")
    parser.add_argument("--case", nargs="+", choices=[case["id"] for case in cases])
    parser.add_argument(
        "--responses", type=Path, help="Model JSON directory, default: reference test"
    )
    parser.add_argument("--prefix", default="", help="Response file prefix before <id>.json")
    parser.add_argument("--requests", type=Path, help="Write prompts with excerpts here (private)")
    parser.add_argument("--purpose", choices=("extract", "prelab", "plot"), default="extract")
    parser.add_argument("--instruction", default="", help="Optional local extraction preferences")
    parser.add_argument("--report", type=Path, help="Save counts and checkpoint indexes as JSON")
    args = parser.parse_args()
    operations = args.purpose == "prelab"
    if operations:
        cases = [case for case in cases if "operation" in case]
        if set(args.case or []) - {case["id"] for case in cases}:
            parser.error("Prelab reference cases: " + ", ".join(case["id"] for case in cases))
    guide = organize(args.instruction)
    if guide["blocked"]:
        parser.error("Ambiguous instruction, please revise it")
    if args.requests:
        args.requests.mkdir(exist_ok=True, parents=True)
    report = {}
    for case in cases:
        name = case["id"]
        if args.case and name not in args.case:
            continue
        pages, lines = sample(case, args.pdf_dir)
        if args.requests:
            prompt = messages(
                [[p, i, t] for (p, i), t in lines.items()],
                purpose=args.purpose,
                preferences=guide["sections"],
            )
            with (args.requests / f"{name}.json").open("x", encoding="utf-8") as out:
                json.dump(prompt, out, ensure_ascii=False, indent=2)
        answer = None
        if args.responses:
            answer = json.loads((args.responses / f"{args.prefix}{name}.json").read_bytes())
        if operations:
            report[name] = check_methods(case, pages, lines, answer)
        else:
            expected = reference(case)
            if score(case, pages, lines, expected)["missing"]:
                raise ValueError(f"{name}: reference rejected, inspect parser or evidence rules")
            report[name] = score(case, pages, lines, expected if answer is None else answer)
    keys = (
        ("anchors", "matched", "proposed", "accepted")
        if operations
        else ("expected", "raw", "kept", "proposed", "accepted")
    )
    counts = {key: sum(row[key] for row in report.values()) for key in keys}
    mode = "replay" if args.responses else "reference"
    print(mode, len(report), "papers", counts)
    if args.report:
        args.report.write_text(
            json.dumps({"mode": mode, "counts": counts, "cases": report}, indent=2) + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
