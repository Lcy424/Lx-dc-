"""Exercise the real sidebar and local storage with simulated catalog services."""

import argparse
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas

from backend import catalog, openalex, pmc, sources
from backend.online_http import OnlineError
from scripts.check_browser import local_server

TITLE = "Simulated optical measurements"
AUTHORS = ["A. Author", "B. Author", "C. Author", "D. Example"]


def document(name):
    buf = BytesIO()
    pdf = Canvas(buf, invariant=1)
    pdf.setTitle(name)
    pdf.drawString(36, 760, f"{name}. The simulated power was 12 mW.")
    pdf.showPage()
    pdf.drawString(36, 760, "Test page for navigation.")
    pdf.save()
    return pmc.Download(buf.getvalue(), name, AUTHORS, 2024, 1, "test")


def results():
    records = [
        catalog.Entry(TITLE, AUTHORS, "2024", "Test", "10.1234/a", "PMC42", True).display(),
        catalog.Entry("Link only", [], "", "", "10.1234/abc").display(),
        {"title": '<img src="bad">', "link": "javascript:bad()", "can_download": False},
        {"title": "Invalid source", "link": "https://example.org/", "pmcid": "../42"},
    ]
    for i in range(6):
        records.append(catalog.Entry("x" * 240, [], "", "", "10.1234/" + str(i)).display())
    records.append(catalog.Entry("Simulated second paper", [], "", "", "", "PMC43", True).display())
    return {"results": records, "notice": "模拟部分来源不可用。"}


def geometry(page, folder, label):
    assert page.evaluate("""() => {
        const d = document.querySelector('#online-dialog');
        const list = d.querySelector('#online-results');
        return d.open && d.getBoundingClientRect().right <= innerWidth + 1 &&
          d.scrollWidth <= d.clientWidth + 1 && list.scrollWidth <= list.clientWidth + 1 &&
          list.scrollHeight > list.clientHeight &&
          d.querySelector('#online-status').getBoundingClientRect().top > 0;
    }"""), label
    if folder:
        page.screenshot(path=folder / (label + ".png"), animations="disabled")


def exercise(page, url, folder):
    waiting, resume = Event(), Event()
    fetching, finish = Event(), Event()
    errors, requests, imports = [], [], []

    def search(term):
        if term == "offline":
            raise OnlineError("模拟断网，请导入本地 PDF。")
        if term == "empty":
            return {"results": [], "notice": ""}
        if term == "late":
            waiting.set()
            assert resume.wait(10)
        return results()

    def download(pmcid):
        imports.append(pmcid)
        if len(imports) == 1:
            raise OnlineError("模拟文件不完整。")
        if pmcid == "PMC43":
            fetching.set()
            assert finish.wait(10)
            return document("Simulated second paper")
        return document(TITLE)

    def watch(request):
        if not request.url.startswith((url + "/", "blob:", "data:")):
            errors.append("unexpected remote browser request")
        if "/_ai/parse" in request.url or "authorization" in request.headers:
            errors.append("unexpected AI access")
        if "/_library/" in request.url:
            requests.append(request.post_data_json)

    loc = page.locator
    narrow = page.viewport_size["width"] < 600

    def open_dialog():
        if narrow and loc("#btn-toggle-sidebar").get_attribute("aria-expanded") != "true":
            loc("#btn-toggle-sidebar").click()
        loc("#btn-online-search").click()
        expect(loc("#online-dialog")).to_be_visible()

    def submit(term):
        loc("#online-query").fill(term)
        loc("#online-query").press("Enter")

    with patch.object(catalog, "search", search), patch.object(pmc, "download", download):
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", watch)
        page.goto(url, wait_until="networkidle")
        if narrow:
            loc("#btn-toggle-sidebar").click()
        loc("#paper-search-input").fill("模拟 本机")
        open_dialog()
        query, status = loc("#online-query"), loc("#online-status")
        expect(query).to_have_value("模拟 本机")
        submit(" ")
        expect(status).to_contain_text("请输入")
        assert not requests
        submit("offline")
        expect(status).to_contain_text("模拟断网")
        submit("empty")
        expect(status).to_contain_text("没有匹配")
        try:
            submit("late")
            assert waiting.wait(4)
            expect(loc("#btn-online-submit")).to_be_disabled()
            query.fill("changed")
            expect(status).to_be_empty()
            expect(loc("#btn-online-submit")).to_be_enabled()
            loc("#btn-online-close").focus()
            page.keyboard.press("Escape")
            expect(loc("#online-dialog")).to_be_hidden()
            expect(loc("#btn-online-search")).to_be_in_viewport()
        finally:
            resume.set()
        open_dialog()
        expect(loc(".online-result")).to_have_count(0)
        submit("first")
        expect(status).to_contain_text("模拟部分来源")
        expect(loc(".online-result")).to_have_count(11)
        expect(loc(".online-result img")).to_have_count(0)
        expect(loc(".online-import")).to_have_count(2)
        expect(loc(".online-ext-link")).to_have_count(9)
        expect(loc(".online-ext-link").nth(1)).to_have_attribute(
            "href", "https://doi.org/10.1234/abc"
        )
        expect(loc(".online-ext-link").first).to_have_attribute("rel", "noopener noreferrer")
        expect(loc(".online-ext-link").first).to_have_attribute("referrerpolicy", "no-referrer")
        first = loc('button[data-pmcid="PMC42"]')
        geometry(page, folder, "results")
        first.click()
        expect(status).to_contain_text("文件不完整")
        expect(first).to_be_enabled()
        expect(loc("#library-count")).to_contain_text("/1")
        first.click()
        expect(loc("#online-dialog")).to_be_hidden()
        expect(loc("#active-paper-title")).to_have_text(TITLE)
        expect(loc("#paper-search-input")).to_have_value("")
        expect(loc("#count-param-pending")).to_have_text("1")
        expect(loc("#active-paper-meta")).to_contain_text("等")
        expect(loc("#active-paper-meta")).not_to_contain_text(AUTHORS[-1])
        loc("#reader-info-tab").click()
        expect(loc("#paper-info")).to_contain_text(AUTHORS[-1])
        if loc("#paper-info dd summary").count():
            loc("#paper-info dd summary").click()
        expect(loc("#paper-info").get_by_text(AUTHORS[-1], exact=True)).to_be_visible()
        loc("#reader-review-tab").click()
        loc(".param-card .btn-verified").click()
        expect(loc("#count-param-verified")).to_have_text("1")
        open_dialog()
        submit("repeat")
        first.click()
        expect(loc("#online-dialog")).to_be_hidden()
        expect(loc("#library-count")).to_have_text("2 篇")
        expect(loc("#count-param-verified")).to_have_text("1")

        open_dialog()
        submit("second")
        try:
            loc('button[data-pmcid="PMC43"]').click()
            assert fetching.wait(4)
            expect(query).to_be_disabled()
            expect(first).to_be_disabled()
            geometry(page, folder, "busy")
            loc("#btn-online-close").click()
            if narrow:
                loc("#btn-close-sidebar").click()
            loc("#btn-next-page").click()
            expect(loc("#page-select")).to_have_value("2")
            selected = page.url
        finally:
            finish.set()
        expect(loc("#library-count")).to_have_text("3 篇")
        expect(loc("#page-select")).to_have_value("2")
        expect(loc("#active-paper-title")).to_have_text(TITLE)
        assert page.url == selected

        # Opening saved library links in the current tab only changes the fragment.
        papers = page.request.get(url + "/api/papers").json()
        other = next(p for p in papers if p["title"] == "Simulated second paper")
        second = url + "/#paper=" + other["paper_id"] + "&page=1&view=evidence&tab=params"
        page.goto(second)
        expect(loc("#active-paper-title")).to_have_text(other["title"])
        expect(loc("#page-select")).to_have_value("1")
        page.go_back()
        expect(loc("#active-paper-title")).to_have_text(TITLE)
        expect(loc("#page-select")).to_have_value("2")
        expect(loc("#count-param-verified")).to_have_text("1")
        page.go_forward()
        expect(loc("#active-paper-title")).to_have_text(other["title"])
        page.goto(second.replace("tab=params", "tab=run"))
        loc("#run-target-figure").fill("Simulated draft")
        page.goto(page.url.replace("page=1", "page=2"))
        expect(loc("#page-select")).to_have_value("2")
        expect(loc("#run-target-figure")).to_have_value("Simulated draft")
        page.goto(url + "/#workspace-main")
        expect(loc("#run-target-figure")).to_have_value("Simulated draft")

        if narrow:
            loc("#btn-toggle-sidebar").click()
        loc("#paper-search-input").fill(AUTHORS[-1])
        expect(loc("#library-count")).to_have_text("2/3")
        assert imports == ["PMC42", "PMC42", "PMC42", "PMC43"]
        assert [r["pmcid"] for r in requests if "pmcid" in r] == imports
        assert [r["query"] for r in requests if "query" in r] == [
            "offline",
            "empty",
            "late",
            "first",
            "repeat",
            "second",
        ]
        # Source changes invalidate results but keep the term. Only the ID is
        # sent back to the service even for a valid, downloadable record.
        info = catalog.Entry(TITLE, AUTHORS, "2024", "Test", "10.1234/a")
        item = openalex.Article(info, "OpenAlex", "https://openalex.org/W42", "W42", ("test", "/"))
        row = item.display()
        records = [row, dict(row, pmcid="PMC43"), dict(row, openalex_id="../bad", link="data:x")]
        with (
            patch.object(sources, "search", return_value={"results": records, "notice": ""}),
            patch.object(openalex, "by_id", return_value=item),
            patch.object(item, "fetch", return_value=document(TITLE).pdf),
        ):
            open_dialog()
            loc("#online-source").select_option("zh")
            submit("光谱")
            expect(loc(".online-import")).to_have_count(1)
            loc("#online-source").select_option("doaj")
            expect(query).to_have_value("光谱")
            expect(loc(".online-result")).to_have_count(0)
            loc("#online-source").select_option("openalex")
            submit("W42")
            expect(loc(".online-ext-link")).to_have_count(2)
            loc('[data-openalex-id="W42"]').click()
            expect(loc("#online-dialog")).to_be_hidden()
            expect(loc("#active-paper-title")).to_have_text(TITLE)
            assert requests[-3:] == [
                {"query": "光谱", "source": "zh"},
                {"query": "W42", "source": "openalex"},
                {"openalex_id": "W42"},
            ]
        assert not errors, errors


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--channel", choices=["chrome", "msedge"], default="chrome")
    cli.add_argument("--screenshots", type=Path)
    args = cli.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel, headless=True)
        for w, h in [(1440, 900), (390, 844)]:
            with local_server() as url:
                page = browser.new_page(viewport={"width": w, "height": h})
                folder = args.screenshots / str(w) if args.screenshots else None
                if folder:
                    folder.mkdir(exist_ok=True, parents=True)
                try:
                    exercise(page, url, folder)
                    print("PASS", args.channel, w, h, flush=True)
                finally:
                    page.close()
        browser.close()


if __name__ == "__main__":
    main()
