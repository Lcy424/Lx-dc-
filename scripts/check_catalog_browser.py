import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

from scripts.check_browser import local_server

FOLDER, TITLE = "风力发电（模拟）", "模拟研究：海上风力发电叶片气动降载"
AUTHOR1, AUTHOR2 = "张明（模拟）", "李华（模拟）"
JOURNAL, TAG, PDF_TITLE = "虚拟新能源学报（模拟）", "模拟标签风电", "模拟自建论文：风机控制摘要"


def new_ctx(browser, w, h, ext_reqs):
    ctx = browser.new_context(viewport={"width": w, "height": h})
    ctx.set_default_timeout(8000)

    def on_route(route):
        u = route.request.url
        if u.startswith(("http://127.0.0.1", "http://localhost", "data:", "blob:")):
            route.continue_()
        else:
            ext_reqs.append(u)
            route.abort()

    ctx.route("**/*", on_route)
    return ctx


def open_new(page, action):
    page.locator("#pc-new").click()
    page.locator(f'[data-ctx-action="{action}"]').click()


def fill_all(page, fields):
    for sel, val in fields:
        page.fill(sel, val)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", default="msedge")
    ap.add_argument("--screenshots", default="")
    args = ap.parse_args()
    shot = Path(args.screenshots) if args.screenshots else None
    if shot:
        shot.mkdir(parents=True, exist_ok=True)
    ext_reqs = []

    with local_server() as url, sync_playwright() as p:
        browser = p.chromium.launch(headless=True, channel=args.channel or None)
        try:
            page = new_ctx(browser, 1440, 900, ext_reqs).new_page()
            page.add_init_script("Object.defineProperty(window,'__paperPane',{value:'library'})")
            page.goto(url, wait_until="networkidle")
            page.locator("#pc-new").wait_for(state="visible")

            open_new(page, "folder")
            page.fill("#bib-name", FOLDER)
            page.locator("#bib-save").click()
            page.locator("#bib-name").wait_for(state="hidden")
            page.locator(".pc-folders [data-filter].is-active", has_text=FOLDER).wait_for(
                state="visible"
            )

            open_new(page, "entry")
            fill_all(
                page,
                [
                    ("#bib-title", TITLE),
                    ("#bib-authors", f"{AUTHOR1}\n{AUTHOR2}"),
                    ("#bib-year", "2024"),
                    ("#bib-journal", JOURNAL),
                    ("#bib-doi", "10.0000/mock-wind-2024"),
                    ("#bib-notes", "模拟笔记：文库验收样本。"),
                ],
            )
            page.locator("#bib-save").click()
            page.locator("#bib-title").wait_for(state="hidden")

            row = page.locator('.pc-row[aria-selected="true"]', has_text=TITLE)
            row.wait_for(state="visible")
            page.locator(".pc-detail .bib-inspector", has_text=AUTHOR1).wait_for(state="visible")
            page.locator(".pc-detail .bib-inspector", has_text=JOURNAL).wait_for(state="visible")
            if shot:
                page.screenshot(path=str(shot / "catalog.png"))

            row.click(button="right")
            edit_btn = page.locator('[data-ctx-action="edit"]')
            edit_btn.wait_for(state="visible")
            if shot:
                page.screenshot(path=str(shot / "context.png"))
            edit_btn.click()
            page.fill("#bib-tags", TAG)
            with page.expect_response(
                lambda r: "/_library/catalog/save" in r.url and r.status == 200
            ):
                page.locator("#bib-save").click()
            page.locator("#bib-tags").wait_for(state="hidden")

            page.reload(wait_until="networkidle")
            saved = page.locator(".pc-row", has_text=TITLE)
            saved.wait_for(state="visible")
            saved.click()
            page.locator(".pc-detail .bib-inspector", has_text=AUTHOR1).wait_for(state="visible")
            if TAG not in page.locator("#paper-catalog").inner_text():
                saved.click(button="right")
                page.locator('[data-ctx-action="edit"]').click()
                assert TAG in page.locator("#bib-tags").input_value(), (
                    "tag not persisted after reload"
                )
                page.locator("#bib-save").click()
                page.locator("#bib-tags").wait_for(state="hidden")

            open_new(page, "pdf")
            fill_all(
                page,
                [
                    ("#bib-title", PDF_TITLE),
                    ("#bib-body", "模拟正文：用于验证浏览器端生成真实本地 PDF。"),
                ],
            )
            page.locator("#bib-save").click()
            page.locator("#bib-title").wait_for(state="hidden")
            pdf_row = page.locator('.pc-row[data-paper-id^="PAPER-"]', has_text=PDF_TITLE)
            pdf_row.wait_for(state="visible")
            if pdf_row.get_attribute("aria-selected") != "true":
                pdf_row.click()
            page.locator(".pc-detail", has_text=PDF_TITLE).wait_for(state="visible")
            page.locator(".pc-detail", has_text="自建 PDF").wait_for(state="visible")

            mpage = new_ctx(browser, 390, 844, ext_reqs).new_page()
            mpage.goto(url, wait_until="networkidle")
            mpage.locator("#btn-toggle-sidebar").click()
            mpage.locator("#btn-view-catalog").click()
            mpage.locator("#pc-new").wait_for(state="visible")
            assert (
                mpage.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                <= 1
            ), "mobile horizontal overflow"
            open_new(mpage, "note")
            mpage.locator("#bib-save").wait_for(state="visible")
            assert mpage.locator("#bib-title, #bib-notes, #bib-body").first.is_visible(), (
                "note input missing"
            )
            if mpage.locator("#bib-title").is_visible():
                mpage.fill("#bib-title", "模拟窄屏速记")
            note_sel = "#bib-notes" if mpage.locator("#bib-notes").is_visible() else "#bib-body"
            mpage.fill(note_sel, "模拟窄屏笔记正文")
            with mpage.expect_response(lambda r: "/_library/catalog/" in r.url and r.status == 200):
                mpage.locator("#bib-save").click()
            mpage.locator("#bib-save").wait_for(state="hidden")
            assert (
                mpage.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                <= 1
            ), "mobile overflow after note"
            assert not ext_reqs, f"unexpected external requests: {ext_reqs}"
        finally:
            browser.close()
    print("PASS catalog-browser")


if __name__ == "__main__":
    main()
