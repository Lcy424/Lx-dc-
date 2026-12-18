"""Two offline browser sessions for creating, transferring and taking over a reading path."""

import argparse
import secrets
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas

from backend import ai_client
from scripts.check_ai_browser import configure
from scripts.check_browser import local_server

QUOTE = "An archive holds two translations of a historical letter."
POINT = "比较同一封信的两个译本。"
WHY = "对照日期 <b>避免混淆</b>"
TITLE = "Synthetic history of translation"


def example_pdf(edition="A"):
    buf = BytesIO()
    pdf = Canvas(buf, invariant=1)
    pdf.setTitle(TITLE)
    pdf.setAuthor("Demo")
    pdf.drawString(30, 600, QUOTE)
    pdf.drawString(30, 574, "Edition " + edition)
    pdf.save()
    return {"name": "reading.pdf", "mimeType": "application/pdf", "buffer": buf.getvalue()}


def screenshot(page, folder, name):
    assert page.evaluate("""() => [document.documentElement,
       ...document.querySelectorAll('dialog[open]')].every(el => el.scrollWidth <= el.clientWidth + 1)
    """), name
    if folder:
        page.screenshot(path=folder / (name + ".png"), animations="disabled")


def download(page, selector):
    with page.expect_download() as event:
        page.locator(selector).click()
    return event.value.path().read_bytes()


def get_package(page, *, attach=False):
    loc = page.locator
    loc("#group-export").click()
    expect(loc("#group-attach")).not_to_be_checked()
    if attach:
        loc("#group-attach").check()
        expect(loc("#group-rights")).to_have_attribute("required", "")
        loc("#group-rights").check()
    return download(page, "#group-download")


def preview(page, data):
    page.locator("#group-file").set_input_files(
        {"name": "handover.zip", "mimeType": "application/zip", "buffer": data}
    )
    expect(page.locator("#group-preview")).to_be_visible()


def exercise(page, other, urls, folder):
    start, target = urls
    errors = []
    calls = []
    key = secrets.token_hex(18)

    def model(provider, model, credential, lines, *, purpose):
        assert provider == "gemini" and credential == key and purpose == "humanities"
        assert lines[0] == [1, 1, QUOTE]
        calls.append(purpose)
        return {"items": [{"kind": "method", "page": 1, "first": 1, "last": 1, "point": POINT}]}

    def inspect(request):
        if not request.url.startswith((start + "/", target + "/", "blob:", "data:")):
            errors.append("External request")
        if key.encode() in (request.post_data_buffer or b"") or key in request.url:
            errors.append("key in URL or body")
        path = urlsplit(request.url).path
        if request.url == start + "/_ai/parse" and request.method == "POST":
            if request.headers.get("authorization") != "Bearer " + key:
                errors.append(f"unexpected authorization: {path}")
        elif request.url == start + "/_ai/models" and request.method == "POST":
            if request.headers.get(
                "authorization"
            ) != "Bearer " + key or request.post_data_json != {"provider": "gemini"}:
                errors.append(f"unexpected model discovery request: {path}")
        elif "authorization" in request.headers:
            errors.append(f"unnecessary authorization: {path}")

    for tab in (page, other):
        tab.set_default_timeout(6500)
        tab.on("request", inspect)
        tab.on("pageerror", lambda error: errors.append(str(error)))
    loc = page.locator
    page.goto(start + "/#group=library", wait_until="networkidle")
    expect(loc("#group-welcome")).to_be_visible()
    screenshot(page, folder, "welcome")
    loc("#group-try").click()
    expect(loc("#group-preview-list li")).to_have_count(2)
    screenshot(page, folder, "preview")
    loc("#group-confirm").click()
    rows = loc(".group-reading-row")
    expect(rows).to_have_count(3)
    expect(rows.nth(0).locator("input")).to_be_checked()
    expect(loc("#group-progress")).to_contain_text("1 / 3")
    screenshot(page, folder, "example")
    loc("#group-filter").select_option("pending")
    expect(rows).to_have_count(2)
    expect(loc('[data-action="up"]')).to_have_count(0)
    rows.first.locator('[data-action="open"]').click()
    expect(loc("#group-page")).to_be_hidden()
    expect(loc(".pdf-sentence").first).to_be_visible()
    expect(loc("#page-select")).to_have_value("2")
    screenshot(page, folder, "located")
    loc("#btn-group-library").click()
    expect(rows).to_have_count(3)
    rows.nth(1).locator('[data-action="accept"]').check()
    expect(loc("#group-progress")).to_contain_text("2 / 3")
    rows.last.locator('[data-action="up"]').click()
    expect(rows.nth(1)).to_contain_text("Reading a sensor notebook")
    loc("#group-create").click()
    loc('#group-project-form [name="name"]').fill("书信校勘")
    loc('#group-project-form [name="goal"]').fill("辨认原信日期和转录日期")
    loc('#group-project-form [name="lead"]').fill("李")
    loc('#group-project-form [name="successor"]').fill("王")
    loc("#group-project-save").click()
    expect(loc("#group-name")).to_have_text("书信校勘")
    loc("#group-back").click()
    loc("#pdf-file-input").set_input_files(example_pdf())
    expect(loc("#active-paper-title")).to_have_text(TITLE)
    loc("#btn-ai-parse").click()
    configure(page, key)
    loc("#ai-purpose label").filter(has_text="文献研读").click()
    expect(loc("#ai-profile option").first).to_contain_text("人文社科")
    loc(".ai-purpose-prompt-summary").click()
    prompt = loc(".ai-purpose-prompt-pre")
    expect(prompt).to_have_text(ai_client.system_prompt("humanities", "literature"))
    loc("#ai-profile").select_option("science")
    expect(prompt).to_have_text(ai_client.system_prompt("science"))
    loc("#ai-profile").select_option("humanities")
    expect(prompt).to_have_text(ai_client.system_prompt("humanities"))
    loc(".ai-purpose-prompt-summary").click()
    with patch.object(ai_client, "extract", model):
        loc("#ai-submit").click()
        expect(loc("#ai-dialog")).not_to_be_visible()
        expect(loc("#reading-panel")).to_be_visible()
        card = loc("#reading-list .rr-card").first
        expect(card).to_contain_text(POINT)
    details = card.locator("details.rr-quote-details")
    if not details.evaluate("el=>el.open"):
        details.locator("summary").click()
    expect(details.locator("blockquote")).to_have_text(QUOTE)
    screenshot(page, folder, "humanities")
    card.locator('[data-action="locate"]').click()
    expect(loc(".pdf-sentence").first).to_be_visible()
    expect(loc("#reading-panel")).to_be_visible()
    if not details.evaluate("el=>el.open"):
        details.locator("summary").click()
    expect(details.locator("small")).to_have_text("下文 · Edition A")
    details.locator('input[data-action="toggle-context"]').check()
    card.locator('[data-action="add-group"]').click()
    expect(loc("#entry-why")).to_have_value(POINT)
    expect(loc("#entry-excerpt")).to_have_value(QUOTE + "\nEdition A")
    loc("#entry-caution").fill(WHY)
    loc("#entry-next").fill("补原信")
    screenshot(page, folder, "entry")
    loc("#entry-save").click()
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text(WHY)
    expect(rows.first.locator("b")).to_have_count(0)
    expect(rows.first).to_contain_text("AI 辅助")
    loc("#group-back").click()
    loc("#btn-group-library").click()
    expect(loc("#group-name")).to_have_text("书信校勘")
    loc("#group-add").click()
    expect(loc("#entry-paper option:checked")).to_contain_text(TITLE)
    loc("#entry-pick").select_option(index=1)
    expect(loc("#entry-excerpt")).to_have_value(QUOTE)
    loc("#entry-why").fill("另一项任务")
    loc("#entry-successor").fill("高")
    loc("#entry-save").click()
    expect(rows).to_have_count(2)
    loc("#group-search").fill("高")
    expect(rows).to_have_count(1)
    loc("#group-search").fill("")
    path = page.url
    page.reload(wait_until="networkidle")
    expect(loc("#group-name")).to_have_text("书信校勘")
    assert page.url == path
    expect(rows).to_have_count(2)
    report = download(page, "#group-report").decode("utf-8-sig")
    assert QUOTE in report and WHY in report and key not in report
    brief = get_package(page)
    full = get_package(page, attach=True)
    for data in (brief, full):
        with ZipFile(BytesIO(data)) as pack:
            assert not any(key.encode() in pack.read(name) for name in pack.namelist())
    loc2 = other.locator
    other.goto(target, wait_until="networkidle")
    loc2("#btn-group-library").click()
    expect(loc2("#group-welcome")).to_be_visible()
    preview(other, brief)
    expect(loc2("#group-preview-list")).to_contain_text("缺原文")
    loc2("#group-confirm").click()
    expect(loc2("#group-warning")).to_contain_text("1 篇缺原文")
    screenshot(other, folder, "missing")
    loc2("#group-original").set_input_files(example_pdf("B"))
    expect(loc2("#group-status")).to_contain_text("指纹不同")
    loc2("#group-original").set_input_files(example_pdf())
    expect(loc2("#group-absent")).to_be_hidden()
    loc2(".group-reading-check").first.check()
    expect(loc2("#group-progress")).to_contain_text("1 / 2")
    preview(other, full)
    expect(loc2("#group-preview-mode")).to_contain_text("保留本机修改")
    loc2("#group-confirm").click()
    expect(loc2("#group-preview")).to_be_hidden()
    expect(loc2("#group-progress")).to_contain_text("1 / 2")
    expect(loc2("#group-projects button")).to_have_count(1)
    loc2(".group-reading-row").first.locator('[data-action="edit"]').click()
    loc2("#entry-next").fill("日期已找到，准备校对")
    loc2("#entry-save").click()
    expect(loc2("#group-progress")).to_contain_text("0 / 2")
    back = get_package(other, attach=True)
    preview(page, back)
    expect(loc("#group-preview-mode")).to_contain_text("另存副本")
    loc("#group-confirm").click()
    expect(loc("#group-origin")).to_contain_text("导入副本")
    expect(rows.first).to_contain_text("准备校对")
    screenshot(page, folder, "returned")
    loc("#group-pending").click()
    expect(loc("#group-hits button").first).to_be_visible()
    loc("#group-find").fill("原始日志")
    expect(loc("#group-hits button")).to_have_count(1)
    loc("#group-hits button").first.click()
    expect(loc("#group-name")).to_contain_text("传感器曲线")
    loc("#group-cautions").click()
    loc("#group-find").fill("避免混淆")
    expect(loc("#group-hits button")).to_have_count(2)
    expect(loc("#group-hits b")).to_have_count(0)
    screenshot(page, folder, "search")
    loc("#group-search-close").click()
    loc("#group-projects button").filter(has_text="副本").click()
    expect(loc("#group-origin")).to_contain_text("导入副本")
    loc("#group-edit").click()
    loc("#group-archive").click()
    expect(loc("#group-restore")).to_be_visible()
    expect(rows.first.locator("input")).to_be_disabled()
    loc("#group-restore").click()
    expect(rows.first.locator("input")).to_be_enabled()
    assert calls == ["humanities"]
    assert not errors, errors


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
                folder.mkdir(exist_ok=True, parents=True)
            with local_server() as first, local_server() as second:
                tabs = [
                    browser.new_page(viewport={"width": width, "height": height}) for _ in range(2)
                ]
                try:
                    with patch.object(ai_client, "list_models", return_value=[]):
                        exercise(*tabs, (first, second), folder)
                    print("PASS", args.channel, width, height, flush=True)
                except Exception:
                    if folder:
                        for i, tab in enumerate(tabs):
                            tab.screenshot(path=folder / f"failed-{i}.png")
                    raise
                finally:
                    for tab in tabs:
                        tab.close()
        browser.close()


if __name__ == "__main__":
    main()
