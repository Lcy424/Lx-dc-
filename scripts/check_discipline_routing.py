"""Run the actual browser suggestion function against pinned public PDFs, fully offline."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from backend.disciplines import catalog
from backend.reader import page_anchors
from scripts.check_ai_disciplines import MANIFEST, load_pdf
from scripts.check_reading_samples import cases

FRONTEND = MANIFEST.parents[2] / "frontend" / "ai-reading.js"


def check(tab, papers, directory):
    rows = []
    for case in papers:
        paper, pages = load_pdf(case, directory)
        number = case["page"]
        choice = tab.evaluate(
            """({title, pages}) => {
              const field = AiReading.suggest(fields, title, pages);
              return {id: field.id, family: field.family,
                      quotes: AiReading.clues(pages, fields[field.id])};
            }""",
            {"title": paper["title"], "pages": [{"page": number, "text": pages[number - 1]}]},
        )
        quotes = choice.pop("quotes")
        text = pages[number - 1]
        parameters = []
        for index, item in enumerate(quotes):
            first, last, quote = item["first"], item["last"], item["quote"]
            span = "\n".join(text.splitlines()[first - 1 : last])
            if item["page"] != number or quote not in text or quote not in span:
                raise ValueError(f"{case['id']}: quote outside indicated page or lines")
            parameters.append(
                {
                    "parameter_id": str(index),
                    "value_text": "",
                    "unit": "",
                    "verification_status": "pending_review",
                    "evidence": [{"page": number, "quote": quote, "location": "研读摘录"}],
                }
            )
        data = (directory / (case["id"] + ".pdf")).read_bytes()
        choice["clues"] = len(quotes)
        choice["anchors"] = len(page_anchors(data, number, parameters))
        rows.append({"paper": case["id"], "expected": case["discipline"], "suggestion": choice})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf-dir", type=Path, required=True, help="Pinned <id>.pdf files")
    parser.add_argument("--additional-pdf-dir", type=Path, help="Optional routing-only PDFs")
    parser.add_argument("--channel", default="chrome")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel=args.channel, headless=True)
        tab = browser.new_page(offline=True)
        tab.add_script_tag(path=FRONTEND)
        tab.evaluate("fields => { window.fields = fields; }", catalog())
        report = {"reading": check(tab, cases(True), args.pdf_dir)}
        if args.additional_pdf_dir:
            extra = json.loads(MANIFEST.with_name("workflow.json").read_bytes())["routing_only"]
            source = {row["id"]: row for row in json.loads(MANIFEST.read_bytes())}
            papers = [{**source[key], "discipline": field} for key, field in extra.items()]
            report["routing_only"] = check(tab, papers, args.additional_pdf_dir)
        browser.close()
    for name, rows in report.items():
        body = [row for row in rows if row["expected"]]
        matched = sum(row["suggestion"]["id"] == row["expected"] for row in body)
        general = sum(not row["suggestion"]["id"] for row in body)
        print(
            name,
            f"{matched}/{len(body)} exact, {general} broad, {len(body) - matched - general} other",
        )
        anchors = sum(row["suggestion"]["anchors"] for row in rows)
        clues = sum(row["suggestion"]["clues"] for row in rows)
        print(f"PDF anchors {anchors}/{clues}")
        for row in rows:
            if not row["expected"] and (row["suggestion"]["id"] or row["suggestion"]["clues"]):
                raise ValueError(f"{row['paper']}: unexpected suggestion on reference page")
    if args.report:
        args.report.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
