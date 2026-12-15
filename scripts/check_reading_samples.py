"""Replay selected source lines. Counts measure location coverage, never semantic correctness."""

import argparse
import json
from pathlib import Path

from backend import reading
from backend.ai_client import messages
from scripts.check_ai_disciplines import sample

MANIFEST = Path(__file__).resolve().parents[1] / "tests/fixtures/reading.json"


def cases(workflow):
    base = json.loads(MANIFEST.read_bytes())
    if not workflow:
        return base
    study = json.loads(MANIFEST.with_name("workflow.json").read_bytes())
    return [{**case, "discipline": study["reading"][case["id"]]} for case in base] + study[
        "additional"
    ]


def evaluate(case, pages, lines, answer):
    if not isinstance(answer, dict) or not isinstance(answer.get("items"), list):
        raise TypeError(f"{case['id']}: expected an items list")
    result = reading.preview(pages, lines, answer, case["profile"])
    rows = result["passages"]
    targets = [line for _, line in case["targets"]]

    def hits(group):
        return sum(any(r["first"] <= n <= r["last"] for r in group) for n in targets)

    regular = [r for r in rows if not r["broad"]]
    with_point = [r for r in rows if r["point"]]
    # A second, hypothetical measure only. Never count adjacent text as a raw hit.
    offers = [row for row in rows if row.get("context_side")]
    extended = []
    for row in offers:
        available = [n for p, n in lines if p == row["page"]]
        if row["context_side"] == "before":
            first = max(n for n in available if n < row["first"])
            extended.append({**row, "first": first})
        else:
            last = min(n for n in available if n > row["last"])
            extended.append({**row, "last": last})
    return {
        "proposed": len(answer["items"]),
        "short": len(regular),
        "long": len(rows) - len(regular),
        "points": len(with_point),
        "targets": len(targets),
        "short_hits": hits(regular),
        "all_hits": hits(rows),
        "point_hits": hits(with_point),
        "context_offers": len(offers),
        "possible_with_context": hits(with_point + extended),
        "unexpected_on_negative": int(not targets and bool(rows)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, required=True, help="Local <id>.pdf files")
    parser.add_argument("--responses", type=Path, help="Private <id>.json reply objects to replay")
    parser.add_argument(
        "--requests", type=Path, help="Write prompt and excerpts to a private folder"
    )
    parser.add_argument("--report", type=Path, help="Write counts only")
    parser.add_argument(
        "--workflow",
        action="store_true",
        help="Use fixed discipline choices and additional excerpts",
    )
    args = parser.parse_args()
    if args.requests:
        args.requests.mkdir(parents=True, exist_ok=True)
    report = {}
    for case in cases(args.workflow):
        name = case["id"]
        pages, lines = sample(case, args.pdf_dir)
        selection = [[p, n, t] for (p, n), t in lines.items()]
        if args.requests:
            prompt = messages(
                selection, purpose=case["profile"], discipline=case.get("discipline", "")
            )
            with (args.requests / (name + ".json")).open("x", encoding="utf-8") as output:
                json.dump(prompt, output, ensure_ascii=False, indent=2)
        if args.responses:
            answer = json.loads((args.responses / (name + ".json")).read_bytes())
        else:
            answer = {
                "items": [
                    {
                        "page": case["page"],
                        "kind": "material",
                        "first": n,
                        "last": n,
                        "point": "原文定位",
                    }
                    for _, n in case["targets"]
                ]
            }
        result = evaluate(case, pages, lines, answer)
        if not args.responses and result["targets"] != result["all_hits"]:
            raise ValueError(f"{name}: invalid reference lines")
        report[name] = result
    keys = next(iter(report.values()))
    counts = {k: sum(row[k] for row in report.values()) for k in keys}
    mode = "replay" if args.responses else "reference"
    print(mode, len(report), "papers", counts)
    if args.report:
        args.report.write_text(
            json.dumps({"mode": mode, "counts": counts, "cases": report}, indent=2),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
