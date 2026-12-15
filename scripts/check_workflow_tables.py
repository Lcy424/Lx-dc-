"""Compare local table pairing against the strict cell grammar on pinned public PDFs."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from backend.ai_evidence import _TABLE_UNIT
from backend.ai_outputs import plot_options, source_charts
from backend.tables import table_readings
from scripts.check_ai_disciplines import MANIFEST, load_pdf
from scripts.check_reading_samples import cases


def check_table_page(pages, number):
    text = pages[number - 1]
    items = [
        {"page": number, "quote": r.quote, "unit": r.unit, "value_text": r.value}
        for r in table_readings(text, grammar=_TABLE_UNIT)
        if r.cell
    ]
    strict = plot_options(pages, items)
    result = source_charts(pages, number, number, [])
    charts = result["charts"]
    if result["limited"]:
        raise ValueError("Preview cap reached. Compare full tables separately.")
    common = [
        {k: v for k, v in chart.items() if k != "anchor"}
        for chart in charts
        if not chart.get("literal_units")
    ]
    if common != strict:
        raise ValueError("Original columns, rows or values changed")
    counts = Counter(pages=1, cells=len(items), strict=len(strict), local=len(charts))

    # A controlled change to a copy. Never count it as a second original source.
    def lower_unit(match):
        return match[1] + match[2].lower()

    unit = re.compile(r"((?i:voltage|power|电压|電壓|功率)\s*)(\([VW]\))")
    lowered = unit.sub(lower_unit, text)
    if lowered != text and strict:
        changed = source_charts([lowered], 1, 1, [])["charts"]
        # Two subtables can have the same headers. Keep the exact panel and source order.
        for a, b in zip(charts, changed, strict=True):
            if any(a[k] != b[k] for k in ("table", "group", "rows", "points")):
                raise ValueError("Case-only change altered source rows")
            if any(unit.sub(lower_unit, a[k]) != b[k] for k in ("x", "y")):
                raise ValueError("Case-only change altered source columns")
            if b.get("literal_units") and (a["x"], a["y"]) != (b["x"], b["y"]):
                counts["control_points"] += len(a["points"])
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    extra = json.loads(MANIFEST.with_name("workflow.json").read_bytes())["tables_only"]
    sources = cases(True) + json.loads(MANIFEST.read_bytes()) + extra
    unique = {case["sha256"]: case for case in sources}
    report = {}
    total = Counter()
    for case in unique.values():
        _, pages = load_pdf(case, args.pdf_dir)
        counts = Counter()
        for number in range(1, len(pages) + 1):
            try:
                counts.update(check_table_page(pages, number))
            except ValueError as exc:
                raise ValueError(f"{case['id']} page {number}: {exc}") from exc
        report[case["id"]] = counts
        total.update(counts)
    print(len(unique), "PDFs", dict(total))
    if args.report:
        args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
