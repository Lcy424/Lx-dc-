"""Exercise the offline reading path and a single simulated API call in fresh libraries."""

import argparse
import secrets
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas

from backend import ai_client
from scripts.check_ai_browser import configure
from scripts.check_browser import local_server
from scripts.check_group_browser import download, screenshot

ROWS = [
    "We measured a perovskite thin film on a glass substrate.",
    "The sample was examined at room temperature.",
    "The observed voltage was 3.6 mV.",
    "However, calibration was limited by drift.",
    "Controls included an alloy film <b>for comparison</b>.",
]
TITLE = "Perovskite thin film measurements"


def pdf():
    buf = BytesIO()
    doc = Canvas(buf, invariant=1)
    doc.setTitle(TITLE)
    for n, text in enumerate(ROWS):
        doc.drawString(32, 650 - n * 28, text)
    doc.showPage()
    doc.drawString(32, 650, "References")
    doc.drawString(32, 620, "Data from other studies reported 5 mV.")
    doc.showPage()
    for n, line in enumerate(
        [
            "Table 2. Readings",
            "Time (s)       Voltage (v)",
            "1                 4.6",
            "2                 7.2",
            "3                 8.4",
        ]
    ):
        doc.drawString(32, 660 - 24 * n, line)
    doc.save()
    return {"name": "example.pdf", "mimeType": "application/pdf", "buffer": buf.getvalue()}


def check_excerpts(page):
    lines = ["2.1 研究方法", "本研究通过访谈记录", "学生的回答。调查共用了 15 分钟。"]
    lines += [f"We measured {n} mV." for n in range(1, 24)]
    lines += ["However, the sample was", "limited to one region."]
    source = "\n".join(lines)

    def clues(skip):
        return page.evaluate(
            """([text, skip]) => AiReading.clues([{page: 1, text}], null, skip)""",
            [source, skip],
        )

    rows = clues([])
    assert len(rows) == 12 and all(row["quote"] in source for row in rows)
    assert rows[0]["quote"] == "本研究通过访谈记录\n学生的回答。"
    assert (rows[0]["first"], rows[0]["last"]) == (2, 3)
    assert "23 mV." in rows[-2]["quote"]
    assert rows[-1]["quote"] == "\n".join(lines[-2:])
    excluded = clues([{"page": 1, "first": 3, "last": 26}])
    assert not any(row["first"] <= 26 and row["last"] >= 3 for row in excluded)


def exercise(page, url, folder):
    errors, calls = [], []
    secret = secrets.token_hex(18)
    loc = page.locator

    def inspect(request):
        if not request.url.startswith((url + "/", "blob:", "data:")):
            errors.append("external request")
        if request.url.endswith("/_ai/parse"):
            calls.append(request.post_data_json)
        elif request.url == url + "/_ai/models":
            if (
                request.post_data_json != {"provider": "gemini"}
                or request.headers.get("authorization") != "Bearer " + secret
            ):
                errors.append("unexpected model discovery request")
        elif "authorization" in request.headers:
            errors.append("unexpected credentials")
        if secret in request.url or secret.encode() in (request.post_data_buffer or b""):
            errors.append("credentials outside the header")

    def simulated(provider, model, key, lines, *, purpose, discipline):
        assert key == secret and provider == "gemini"
        assert purpose == "science" and discipline == "materials"
        assert lines == [[1, n, text] for n, text in enumerate(ROWS, 1)]
        return {
            "items": [
                {"kind": "method", "page": 1, "first": 1, "last": 1, "point": "测量玻璃上的薄膜。"},
                {"kind": "claim", "page": 1, "first": 2, "last": 2, "point": "电压为 3.6 mV。"},
                {"kind": "claim", "page": 1, "first": 3, "last": 3, "point": "电压为 3.6 V。"},
            ]
        }

    page.set_default_timeout(6500)
    page.on("request", inspect)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url, wait_until="networkidle")
    check_excerpts(page)
    loc("#pdf-file-input").set_input_files(pdf())
    expect(loc("#active-paper-title")).to_have_text(TITLE)
    loc("#btn-ai-parse").click()
    loc("#ai-purpose label").filter(has_text="文献研读").click()
    profile = loc("#ai-profile")
    expect(profile.locator("option").first).to_contain_text("材料与化学")
    expect(loc("#ai-submit")).to_be_disabled()
    loc("#ai-local-clues").click()
    expect(loc("#ai-download-usage")).to_be_hidden()
    clues = loc(".ai-clue")
    expect(clues.first).to_contain_text("第 1 行")
    expect(loc(".ai-clue b")).to_have_count(0)
    screenshot(page, folder, "local")
    clues.first.locator('[data-action="locate"]').click()
    expect(loc(".pdf-sentence").first).to_be_visible()
    loc("#ai-minimized-bar button").first.click()
    clues.first.locator('[data-action="save"]').click()
    loc('#group-project-form [name="name"]').fill("薄膜的测量条件")

    # Reproduce a deferred close from the project dialog while the entry is loading.
    def previous_closed(route):
        page.locator("#group-action").dispatch_event("close")
        route.continue_()

    page.route("**/_ai/methods/read", previous_closed, times=1)
    loc("#group-project-save").click()
    expect(loc("#entry-excerpt")).to_have_value(ROWS[0])
    expect(loc("#entry-why")).to_have_value("")
    loc("#entry-why").fill("比较样品与参照")
    loc("#entry-save").click()
    expect(loc(".group-reading-row")).to_have_count(1)
    expect(loc(".group-reading-row")).not_to_contain_text("AI 辅助")
    loc("#group-back").click()
    loc("#ai-end-page").fill("2")
    loc("#ai-start-page").fill("2")
    loc("#ai-local-clues").click()
    expect(loc("#ai-output")).to_contain_text("未找到原文线索")
    loc("#ai-end-page").fill("3")
    loc("#ai-start-page").fill("3")
    loc("#ai-local-clues").click()
    table = loc(".ai-source-table")
    table.locator("summary").first.click()
    expect(table.locator("svg")).to_be_visible()
    expect(table).to_contain_text("小写单位沿用原表")
    table.get_by_text("对照表格行").click()
    expect(table.locator("tbody tr")).to_have_count(3)
    expect(table.locator("tbody tr").last).to_contain_text("8.4")
    table.get_by_text("交换坐标轴").click()
    expect(table.locator("th").nth(1)).to_have_text("Voltage (v)")
    screenshot(page, folder, "source-chart")
    table.get_by_text("定位首行").click()
    expect(loc("#page-select")).to_have_value("3")
    loc("#ai-minimized-bar button").first.click()
    assert not calls
    loc("#ai-start-page").fill("1")
    loc("#ai-end-page").fill("1")
    # The settings form discovers models when the key field loses focus.
    # Keep the synthetic key and the complete exercise on this server.
    with patch.object(ai_client, "list_models", return_value=[]):
        configure(page, secret)
    loc(".ai-purpose-prompt-summary").click()
    for purpose, choice in [("humanities", "history"), ("science", "materials")]:
        profile.select_option(choice)
        expect(loc(".ai-purpose-prompt-pre")).to_have_text(ai_client.system_prompt(purpose, choice))
    loc(".ai-purpose-prompt-summary").click()
    with patch.object(ai_client, "extract", simulated):
        loc("#ai-submit").click()
        expect(loc("#ai-dialog")).not_to_be_visible()
        expect(loc("#reading-panel")).to_be_visible()
        notes = loc("#reading-list .rr-card")
        expect(notes).to_have_count(3)
    assert len(calls) == 1 and calls[0]["discipline"] == "materials"
    expect(loc("#reading-list")).not_to_contain_text("3.6 V")
    expect(notes.nth(1)).to_contain_text("包含下文并查看参考")
    expect(notes.nth(1).locator("small mark")).to_have_text("3.6 mV")
    expect(notes.last.locator("blockquote mark")).to_have_text("3.6 mV")
    expect(notes.nth(1).locator(".rr-summary")).to_have_count(0)
    details = notes.nth(1).locator("details.rr-quote-details")
    if not details.evaluate("el => el.open"):
        details.locator("summary").click()
    notes.nth(1).locator('input[data-action="toggle-context"]').check()
    expect(notes.nth(1).locator(".rr-context-ref")).to_contain_text("3.6 mV")
    expect(notes.nth(1).locator(".rr-summary")).to_have_count(0)
    notes.nth(1).locator('[data-action="add-group"]').click()
    expect(loc("#entry-excerpt")).to_have_value("\n".join(ROWS[1:3]))
    expect(loc("#entry-why")).to_have_value("")
    loc("#entry-why").fill("电压为 3.6 mV。")
    loc("#entry-save").click()
    expect(loc(".group-reading-row").last).to_contain_text("AI 辅助")
    loc("#group-back").click()
    # Explicitly reopen the AI parse dialog to verify gaps clues, usage download, and profile reset.
    loc("#btn-ai-parse").click()
    expect(loc("#ai-dialog")).to_be_visible()
    loc(".ai-clues-summary").click()
    expect(clues).to_have_count(2)
    expect(clues.first).to_contain_text("限制与分歧")
    expect(clues.first).to_contain_text("第 4 行")
    screenshot(page, folder, "gaps")
    text = download(page, "#ai-download-usage").decode("utf-8-sig")
    assert "材料与化学" in text and "引文之外" in text
    assert secret not in text and ROWS[0] not in text
    profile.select_option("engineering")
    expect(loc("#ai-results-section")).to_be_hidden()
    assert not errors and len(calls) == 1, errors


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--channel", choices=["chrome", "msedge"], default="chrome")
    cli.add_argument("--screenshots", type=Path)
    args = cli.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel, headless=True)
        for width, height in [(1440, 900), (390, 844), (320, 760)]:
            folder = args.screenshots / str(width) if args.screenshots else None
            if folder:
                folder.mkdir(parents=True, exist_ok=True)
            with local_server() as url:
                page = browser.new_page(viewport={"width": width, "height": height})
                try:
                    exercise(page, url, folder)
                    print("PASS", args.channel, width, height, flush=True)
                except Exception:
                    if folder:
                        page.screenshot(path=folder / "failed.png")
                    raise
                finally:
                    page.close()
        browser.close()


if __name__ == "__main__":
    main()
