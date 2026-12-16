"""Exercise continuous PDF reading (scroll, lazy pages, lightbox, text mode) on a synthetic PDF."""

import argparse
from io import BytesIO
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen.canvas import Canvas

from scripts.check_browser import local_server
from scripts.check_tabs_browser import open_page, snap

PAGES, WIDE = 10, 6
TITLE = "Continuous scroll sample"
SENTENCE = "The integration time was 34 ms."


def sample_pdf():
    buf = BytesIO()
    pdf = Canvas(buf, invariant=1)
    pdf.setTitle(TITLE)
    for n in range(1, PAGES + 1):
        w, h = landscape(A4) if n == WIDE else A4
        pdf.setPageSize((w, h))
        pdf.setFillColorRGB(0.10, 0.25, 0.55)
        pdf.rect(0, h - 56, w, 56, stroke=0, fill=1)
        pdf.rect(0, 0, w, 44, stroke=0, fill=1)
        pdf.setFillColorRGB(1, 1, 1)
        pdf.setFont("Helvetica-Bold", 22)
        pdf.drawString(40, h - 38, f"PAGE {n} / {PAGES}")
        pdf.setFont("Helvetica", 13)
        pdf.drawRightString(w - 40, h - 36, "Simulated paper for reader testing")
        pdf.setFont("Helvetica-Bold", 20)
        pdf.drawString(40, 15, f"PAGE {n} / {PAGES}")
        pdf.setFont("Helvetica", 13)
        pdf.drawRightString(w - 40, 16, "Mock figure, no real data")
        pdf.setFillColorRGB(0.10, 0.25, 0.55)
        pdf.setFont("Helvetica-Bold", 120)
        pdf.drawString(60, h - 180, str(n))
        colors = ((0.9, 0.3, 0.2), (0.95, 0.65, 0.1), (0.2, 0.65, 0.4), (0.2, 0.5, 0.85))
        for i, rgb in enumerate(colors):
            pdf.setFillColorRGB(*rgb)
            pdf.rect(60 + i * 70, 110, 50, 30 + ((n + i) % 4) * 25, stroke=0, fill=1)
        pdf.setStrokeColorRGB(0.10, 0.25, 0.55)
        pdf.line(50, 105, 340, 105)
        pdf.setFillColorRGB(0, 0, 0)
        pdf.setFont("Helvetica", 14)
        pdf.drawString(60, h - 240, f"Synthetic paragraph {n}. {SENTENCE}")
        pdf.drawString(60, h - 270, f"Second paragraph on page {n}: simulated data only.")
        pdf.showPage()
    pdf.save()
    return {"name": "scroll.pdf", "mimeType": "application/pdf", "buffer": buf.getvalue()}


def step(msg):
    print(f"ok   {msg}", flush=True)


def current(page):
    return int(page.locator("#page-select").input_value())


def scroll_to(page, container, n, align="top"):
    """Scroll `container` so that sheet n's top (or bottom) lands mid-viewport."""
    page.evaluate(
        """([c, n, align]) => {
            const box = document.querySelector(c), s = box.querySelector(
                `.pdf-sheet[data-pdf-page="${n}"]`);
            const r = s.getBoundingClientRect(), b = box.getBoundingClientRect();
            const edge = align === "top" ? r.top
                : align === "center" ? (r.top + r.bottom) / 2 : r.bottom;
            box.scrollTop += edge - (b.top + b.height / 2);
        }""",
        [container, n, align],
    )


def wait_page(page, n):
    page.wait_for_function(
        "n => document.querySelector('#page-select').value === String(n)"
        " && location.hash.includes(`page=${n}`)",
        arg=n,
    )


def loaded(page, container):
    return page.evaluate(
        "c => [...document.querySelectorAll(c + ' .pdf-sheet img.page-image')]"
        ".filter(i => i.complete && i.naturalWidth > 0).length",
        container,
    )


def both_visible(page, container, a, b):
    return page.evaluate(
        """([c, a, b]) => {
            const box = document.querySelector(c).getBoundingClientRect();
            const vis = n => {
                const r = document.querySelector(`${c} .pdf-sheet[data-pdf-page="${n}"]`)
                    .getBoundingClientRect();
                return Math.min(r.bottom, box.bottom) - Math.max(r.top, box.top) > 20;
            };
            return vis(a) && vis(b);
        }""",
        [container, a, b],
    )


def ready(page, container, pages):
    """Wait for each listed page's img: decoded, natural width, has-image applied."""
    page.wait_for_function(
        """([c, pages]) => pages.every(n => {
            const s = document.querySelector(`${c} .pdf-sheet[data-pdf-page="${n}"]`);
            const i = s && s.querySelector('img.page-image');
            return i && i.complete && i.naturalWidth > 0 && (
                s.classList.contains('has-image') || i.classList.contains('has-image'));
        })""",
        arg=[container, pages],
    )
    page.evaluate(
        """([c, pages]) => Promise.all(pages.map(n => document.querySelector(
            `${c} .pdf-sheet[data-pdf-page="${n}"] img.page-image`).decode()))""",
        [container, pages],
    )


def mounted(page, container):
    return page.locator(f"{container} .pdf-sheet img.page-image").count()


def wheel(page, container, dy, steps=1):
    box = page.locator(container).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    for _ in range(steps):
        page.mouse.wheel(0, dy)
        page.wait_for_timeout(30)


def exercise(page, url, folder, tag):
    stage = "#page-image-stage"
    page.goto(url, wait_until="networkidle")
    page.locator("#pdf-file-input").set_input_files(sample_pdf())
    expect(page.locator("#active-paper-title")).to_have_text(TITLE)
    expect(page.locator(f'{stage} .pdf-sheet[data-pdf-page="1"] img.page-image')).to_be_visible()
    assert page.locator(f"{stage} .pdf-sheet").count() == PAGES
    step(f"{tag} import: {PAGES} sheets")
    ready(page, stage, [1])
    assert mounted(page, stage) < PAGES, f"too many mounted imgs: {mounted(page, stage)}"
    assert loaded(page, stage) < PAGES, "all pages were eagerly loaded"
    step(f"{tag} lazy: {loaded(page, stage)}/{PAGES} images loaded")

    # Wheel down across pages without paging buttons.
    for _ in range(60):
        wheel(page, stage, 400)
        if current(page) > 1:
            break
    page.wait_for_function("() => Number(document.querySelector('#page-select').value) > 1")
    reached = current(page)
    wait_page(page, reached)
    step(f"{tag} wheel down -> page {reached}, hash follows")
    for _ in range(60):
        if current(page) == 1:
            break
        wheel(page, stage, -400)
    wait_page(page, 1)
    step(f"{tag} wheel up -> page 1")

    # Boundary between a portrait page and the landscape page shows both.
    scroll_to(page, stage, WIDE, "top")
    expect(
        page.locator(f'{stage} .pdf-sheet[data-pdf-page="{WIDE}"] img.page-image')
    ).to_be_visible()
    ready(page, stage, [WIDE - 1, WIDE])
    assert both_visible(page, stage, WIDE - 1, WIDE), "pages 5 and 6 not both >20px visible"
    assert mounted(page, stage) < PAGES, f"too many mounted imgs: {mounted(page, stage)}"
    snap(page, folder, f"junction-{tag}")
    step(f"{tag} junction {WIDE - 1}/{WIDE} both visible (screenshot saved)")

    # Jump to the middle, bottom, then back up: neighbours load and stay in sync.
    scroll_to(page, stage, 5, "center")
    wait_page(page, 5)
    expect(page.locator("#page-image-el")).to_be_visible()
    assert loaded(page, stage) < PAGES, "far pages loaded after a jump"
    page.locator(stage).evaluate("e => e.scrollTop = e.scrollHeight")
    wait_page(page, PAGES)
    wheel(page, stage, -400, 30)
    page.wait_for_function(f"() => Number(document.querySelector('#page-select').value) < {PAGES}")
    step(f"{tag} jump middle/bottom/up stays continuous (page {current(page)})")

    # Zoom must keep the reading page.
    scroll_to(page, stage, 3, "center")
    wait_page(page, 3)
    zoom = page.locator("#btn-zoom-in")
    if zoom.count() and zoom.is_visible():
        zoom.click()
        page.wait_for_timeout(200)
        assert current(page) == 3, f"zoom changed page to {current(page)}"
        step(f"{tag} zoom keeps page 3")
    else:
        print("skip zoom: #btn-zoom-in missing", flush=True)

    # Lightbox mirrors sheets and syncs the page back.
    page.locator("#btn-open-lightbox").click()
    body = "#lightbox-body"
    expect(page.locator(f"{body} .pdf-sheet").first).to_be_visible()
    assert page.locator(f"{body} .pdf-sheet").count() == PAGES
    scroll_to(page, body, 8, "center")
    page.locator("#btn-close-lightbox").click()
    expect(page.locator(body)).to_be_hidden()
    wait_page(page, 8)
    step(f"{tag} lightbox scroll to 8 syncs reader")

    # Text mode scrolls through all pages.
    page.locator("[data-page-display=text]").click()
    text = "#page-text-content"
    expect(page.locator(f"{text} [data-text-page]").first).to_be_visible()
    assert page.locator(f"{text} [data-text-page]").count() > 1, "text mode shows one page"
    page.locator(text).evaluate("e => e.scrollTop = e.scrollHeight")
    page.wait_for_function(
        "t => [...document.querySelectorAll(t + ' [data-text-page]')]"
        ".some(e => e.textContent.includes('Synthetic paragraph 10'))",
        arg=text,
    )
    wait_page(page, PAGES)
    step(f"{tag} text mode continuous, page synced to {PAGES}")
    snap(page, folder, f"text-{tag}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="chrome", help="Chrome, msedge, or chromium")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        for width, height in ((1440, 900), (390, 780)):
            with local_server() as url:
                errors = []
                page = open_page(browser, url, {"width": width, "height": height}, errors)
                try:
                    exercise(page, url, args.screenshots, f"{width}x{height}")
                    assert not errors, errors
                    print(f"PASS {args.channel} continuous reader {width}x{height}", flush=True)
                except Exception:
                    snap(page, args.screenshots, f"failure-{width}")
                    raise
                finally:
                    page.close()
        browser.close()
    print("NOTE highlight/scroll-away: run python -m scripts.check_reader_browser", flush=True)


if __name__ == "__main__":
    main()
