"""Exercise desktop multi-tab browser contracts in a throwaway SQLite workspace."""

import argparse
import re
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas

from scripts.check_browser import local_server

TAG_TITLE = '<b><img src=x onerror="window.__xss=1"></b> ' + "Long synthetic title " * 6
EXCERPT = "The nominal sensor temperature was 23 °C."
PAPER_RE = r"PAPER-[0-9a-f]{24}"


def sample_pdf(title, author, pages=1):
    buf = BytesIO()
    pdf = Canvas(buf, invariant=1)
    pdf.setTitle(title)
    pdf.setAuthor(author)
    for n in range(1, pages + 1):
        if n > 1:
            pdf.showPage()
        pdf.drawString(40, 720, f"Synthetic page {n} value {n * 10} ms.")
    pdf.save()
    return {"name": "synthetic.pdf", "mimeType": "application/pdf", "buffer": buf.getvalue()}


def open_page(browser, url, size, errors, pane=None, routes=None):
    page = browser.new_page(viewport=size)
    page.set_default_timeout(7500)
    if pane:
        page.add_init_script(
            f"if(self===top&&location.pathname==='/')"
            f"Object.defineProperty(window,'__paperPane',{{value:'{pane}'}});"
        )
    allowed = (url + "/", "blob:", "data:")
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    page.on("request", lambda q: None if q.url.startswith(allowed) else errors.append(q.url))
    if routes is not None:
        page.route(
            "**/_desktop/**", lambda r: (routes.append(r.request.url), r.fulfill(status=204))
        )
    return page


def snap(page, folder, name=None):
    assert page.evaluate(
        "() => [document.documentElement,"
        "...document.querySelectorAll('dialog[open],#paper-catalog:not([hidden])')]"
        ".every(e => e.scrollWidth <= e.clientWidth + 1)"
    ), name
    if folder and name:
        folder.mkdir(exist_ok=True, parents=True)
        page.screenshot(path=folder / f"{name}.png", animations="disabled")


def routed(page, trigger):
    with page.expect_request("**/_desktop/**") as req:
        trigger()
    return req.value.url


def check_reader_geometry(rdr, label, narrow=False):
    metrics = rdr.evaluate(
        """() => {
            const tb = document.querySelector('.topbar').getBoundingClientRect();
            const vh = document.querySelector('.viewer-header').getBoundingClientRect();
            const vp = document.querySelector('.page-viewer-panel').getBoundingClientRect();
            const shEl = document.getElementById('reader-side-head');
            const sh = shEl ? shEl.getBoundingClientRect() : null;
            const tabs = shEl
                ? [...shEl.querySelectorAll('button, [role="tab"]')].map(el => {
                      const r = el.getBoundingClientRect();
                      return {
                          id: el.id || el.textContent.trim(),
                          visible: r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden',
                          top: r.top,
                          bottom: r.bottom,
                      };
                  })
                : [];
            const img = [...document.querySelectorAll('[aria-label="PDF 连续阅读"] img')].find(
                i => i.complete && i.naturalWidth > 0
            );
            const ir = img ? img.getBoundingClientRect() : null;
            return {
                gap: vh.top - tb.bottom,
                vpBottom: vp.bottom,
                vpCenterX: (vp.left + vp.right) / 2,
                shTop: sh ? sh.top : null,
                shHeight: sh ? sh.height : 0,
                tabs,
                imgWidth: ir ? ir.width : null,
                imgCenterX: ir ? (ir.left + ir.right) / 2 : null,
            };
        }"""
    )
    gap = metrics["gap"]
    assert 0 <= gap <= 3, f"{label}: viewer-header.top - topbar.bottom = {gap:.2f}px"
    if narrow:
        assert metrics["shTop"] is not None and metrics["shHeight"] > 0, (
            f"{label}: missing #reader-side-head"
        )
        assert metrics["shTop"] >= metrics["vpBottom"] - 1, (
            f"{label}: #reader-side-head occluded (top={metrics['shTop']:.2f}, vpBottom={metrics['vpBottom']:.2f})"
        )
        assert metrics["tabs"] and all(t["visible"] for t in metrics["tabs"]), (
            f"{label}: verification tabs not visible: {metrics['tabs']}"
        )
    print(f"GEOM {label}: gap={gap:.2f}px imgW={metrics['imgWidth']}", flush=True)
    return metrics


def exercise_desktop(lib, rdr, url, folder):
    loc, rloc, w = lib.locator, rdr.locator, lib.viewport_size["width"]
    narrow = w <= 920
    lib.goto(url + "/#view=library", wait_until="networkidle")
    expect(loc(".topbar")).to_be_hidden()
    expect(loc("#paper-catalog")).to_be_visible()
    expect(loc("#btn-ai-settings span")).to_be_visible()
    assert lib.title() == "我的文库"
    for sel, dlg, close in (
        ("#btn-ai-settings", "#ai-settings-page", "#ai-settings-back"),
        ('[data-action="online"]', "#online-dialog", "#btn-online-close"),
    ):
        loc(sel).click()
        expect(loc(dlg)).to_be_visible()
        snap(lib, None, dlg)
        loc(close).click()
    demo_id = loc("tr.pc-row").first.get_attribute("data-paper-id")
    assert re.fullmatch(PAPER_RE, demo_id or "")
    with lib.expect_request("**/_desktop/**") as imp_req:
        with lib.expect_file_chooser() as fc:
            loc('[data-action="importPdf"]').click()
        fc.value.set_files(sample_pdf(TAG_TITLE, "Zed, A.", pages=3))
    hit = re.fullmatch(rf"/_desktop/tab/({PAPER_RE})", urlsplit(imp_req.value.url).path)
    assert hit and hit.group(1) != demo_id, imp_req.value.url
    imp_id, row = hit.group(1), loc(f'tr.pc-row[data-paper-id="{hit.group(1)}"]')
    expect(loc("#paper-catalog img, #paper-catalog b")).to_have_count(0)
    assert lib.evaluate("!window.__xss") and row.locator(".pc-title-text").evaluate(
        "e => getComputedStyle(e).textOverflow==='ellipsis' && e.scrollWidth>e.clientWidth"
    )
    expect(row.locator(".pc-title-text")).to_have_text(TAG_TITLE.strip())
    snap(lib, folder, f"library-{w}")
    for filt, n in (("real", 1), ("demo", 1), ("all", 2)):
        loc(f'#paper-catalog [data-filter="{filt}"]').click()
        expect(loc("tr.pc-row")).to_have_count(n)
    loc(".pc-search-input").fill("Long synthetic")
    expect(loc("tr.pc-row")).to_have_count(1)
    loc(".pc-search-clear").click()
    loc('button[data-sort="title"]').click()
    asc = loc("tr.pc-row").evaluate_all("rs => rs.map(r => r.dataset.paperId)")
    loc('button[data-sort="title"]').click()
    assert loc("tr.pc-row").evaluate_all("rs => rs.map(r => r.dataset.paperId)") == asc[::-1]
    loc('button[data-sort="page_count"]').click()
    assert loc("tr.pc-row").first.get_attribute("data-paper-id") == imp_id
    loc(f'tr.pc-row[data-paper-id="{demo_id}"]').click()
    row.click()
    expect(row).to_have_attribute("aria-selected", "true")
    if narrow:
        loc(".pc-detail-toggle").click()
        snap(lib, folder, f"library-drawer-{w}")
        loc(".pc-detail-close").click()
    assert urlsplit(routed(lib, row.dblclick)).path == f"/_desktop/tab/{imp_id}"
    btn = loc(
        ".pc-compact-actions .pc-btn-secondary" if narrow else '[data-detail-action="detach"]'
    )
    assert urlsplit(routed(lib, btn.click)).path == f"/_desktop/window/{imp_id}"
    loc('[data-action="group"]').click()
    snap(lib, None, "group")
    loc("#group-try").click()
    loc("#group-confirm").click()
    grp_url = routed(lib, loc(".group-reading-row").first.locator('[data-action="open"]').click)
    grp = urlsplit(grp_url)
    g = re.fullmatch(rf"/_desktop/tab/{demo_id}/1/([1-9][0-9]*)", grp.path)
    assert g and not grp.query and not grp.fragment, grp_url
    assert all(tok not in grp_url.lower() for tok in ("nominal", "temperature", "sensor"))
    key = int(g.group(1))
    assert lib.evaluate("k => window.PaperDesktop.takeQuote(k)", key) == EXCERPT
    assert lib.evaluate("k => window.PaperDesktop.takeQuote(k)", key) == ""
    rdr.goto(f"{url}/#paper={demo_id}", wait_until="networkidle")
    rdr.wait_for_function(
        "() => [...document.querySelectorAll('[aria-label=\"PDF 连续阅读\"] img')]"
        ".some(i => i.complete && i.naturalWidth > 0)"
    )
    expect(rloc("#paper-catalog")).to_be_hidden()
    expect(rloc("#btn-refresh-all")).to_be_hidden()
    expect(rloc("#btn-toggle-sidebar")).to_be_visible()
    expect(rloc("#btn-toggle-sidebar")).to_have_attribute("aria-expanded", "false")
    assert rdr.evaluate(
        "() => { const s = document.getElementById('library-sidebar');"
        " const r = s.getBoundingClientRect();"
        " return getComputedStyle(s).display === 'none' || r.width === 0 || r.right <= 0; }"
    )
    rloc("#btn-prev-page").click()
    if not narrow:
        expect(rloc("#reader-inspector")).to_be_visible()
        check_reader_geometry(rdr, f"reader-open-{w}")
        snap(rdr, folder, f"reader-inspector-open-{w}")
        rloc("#btn-toggle-inspector").click()
        expect(rloc("#reader-inspector")).to_be_hidden()
        expect(rloc("#page-select")).to_have_value("1")
        closed_m = check_reader_geometry(rdr, f"reader-closed-{w}")
        assert closed_m["imgWidth"] is not None and 950 <= closed_m["imgWidth"] <= 1160, closed_m
        assert abs(closed_m["imgCenterX"] - closed_m["vpCenterX"]) <= 20, closed_m
        snap(rdr, folder, f"reader-inspector-closed-{w}")
        rloc("#btn-zoom-in").click()
        rdr.wait_for_timeout(200)
        zoomed_w = rdr.evaluate(
            "() => ([...document.querySelectorAll('[aria-label=\"PDF 连续阅读\"] img')]"
            ".find(i => i.complete && i.naturalWidth > 0)?.getBoundingClientRect().width) ?? 0"
        )
        assert zoomed_w > closed_m["imgWidth"], (closed_m["imgWidth"], zoomed_w)
        expect(rloc("#page-select")).to_have_value("1")
        print(f"ZOOM closed-{w}: {closed_m['imgWidth']:.1f}px -> {zoomed_w:.1f}px", flush=True)
        rloc("#btn-zoom-out").click()
        rloc("#btn-toggle-inspector").click()
        expect(rloc("#reader-inspector")).to_be_visible()
        expect(rloc("#page-select")).to_have_value("1")
    else:
        check_reader_geometry(rdr, f"reader-{w}", narrow=True)
        snap(rdr, folder, f"reader-{w}")
    rloc("#nav-step-run").click()
    rloc("#run-target-figure").fill("Draft Figure 9")
    rloc("#btn-toggle-sidebar").click()
    card = rloc(".paper-card").filter(has_text="Long synthetic title")
    assert urlsplit(routed(rdr, card.click)).path == f"/_desktop/tab/{imp_id}"
    expect(rloc("#active-paper-title")).to_have_text("Light response of a model sensor")
    expect(rloc("#page-select")).to_have_value("1")
    expect(rloc("#run-target-figure")).to_have_value("Draft Figure 9")
    assert f"paper={demo_id}" in rdr.url
    if w == 1440:
        rdr.set_viewport_size({"width": 1366, "height": 768})
        rdr.goto("about:blank")
        rdr.goto(f"{url}/#paper={imp_id}", wait_until="networkidle")
        rdr.wait_for_function(
            "() => [...document.querySelectorAll('[aria-label=\"PDF 连续阅读\"] img')]"
            ".some(i => i.complete && i.naturalWidth > 0)"
        )
        expect(rloc("#active-paper-title")).to_have_text(TAG_TITLE.strip())
        snap(rdr, folder, "reader-long-title-1366")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="chrome", help="Chrome, msedge, or chromium")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        with local_server() as url:
            errors = []
            base = open_page(browser, url, {"width": 1440, "height": 900}, errors)
            try:
                base.goto(url, wait_until="networkidle")
                expect(base.locator(".topbar")).to_be_visible()
                expect(base.locator("#paper-catalog")).to_be_hidden()
                assert base.evaluate("window.PaperDesktop === undefined")
                base.locator("#pdf-file-input").set_input_files(sample_pdf("Normal", "Lin"))
                expect(base.locator("#active-paper-title")).to_have_text("Normal")
                base.locator(".paper-card").filter(has_text="Light response").click()
                expect(base.locator("#active-paper-title")).to_have_text(
                    "Light response of a model sensor"
                )
                assert not errors, errors
            finally:
                base.close()
        for width, height in ((1440, 900), (720, 820)):
            with local_server() as url:
                errors, routes, size = [], [], {"width": width, "height": height}
                lib = open_page(browser, url, size, errors, "library", routes)
                rdr = open_page(browser, url, size, errors, "reader", [])
                try:
                    exercise_desktop(lib, rdr, url, args.screenshots)
                    assert len(routes) == 4 and not errors, (routes, errors)
                    print(f"PASS {args.channel} tabs {width}x{height}", flush=True)
                except Exception:
                    snap(lib, args.screenshots, f"failure-library-{width}")
                    raise
                finally:
                    lib.close()
                    rdr.close()
        browser.close()


if __name__ == "__main__":
    main()
