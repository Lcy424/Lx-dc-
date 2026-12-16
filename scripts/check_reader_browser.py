"""Check on-page evidence and metadata in a temporary library, including stale replies."""

import argparse
from io import BytesIO

from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas

from .check_browser import local_server


def sample():
    output = BytesIO()
    doc = Canvas(output, pagesize=(520, 800))
    doc.setTitle("Reader test <img>")
    doc.setAuthor("Family, Given; Lee; Nguyen")
    doc.drawString(40, 720, "DOI: 10.1234/reader-test")
    doc.drawString(40, 670, "Simulated value 11. 18%")
    doc.drawString(40, 600, "300 mV")
    doc.drawString(40, 510, "-300 mV")
    doc.drawString(40, 125, "300 mV")
    doc.showPage()
    doc.drawString(398, 56, "Delay 95 ms")
    doc.save()
    return output.getvalue()


def exercise(page, url):
    loc = page.locator
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(7500)
    page.goto(url, wait_until="networkidle")
    loc("#pdf-file-input").set_input_files(
        {"name": "simulation.pdf", "mimeType": "application/pdf", "buffer": sample()}
    )
    expect(loc("#active-paper-title")).to_have_text("Reader test <img>")
    loc("#reader-info-tab").click()
    expect(loc("#paper-info img")).to_have_count(0)
    expect(loc("#paper-info")).to_contain_text("10.1234/reader-test")
    expect(loc("#paper-info dd div").first).to_have_text("Family, Given")
    expect(loc("#paper-info dd div")).to_have_count(3)
    loc("#reader-info-tab").press("ArrowLeft")
    expect(loc("#reader-review-tab")).to_be_focused()
    expect(loc("#paper-info")).to_be_hidden()
    expect(loc(".review-decimal")).to_have_count(1)
    loc(".review-row:has(.review-decimal) summary").click()
    expect(loc(".review-extra-item .review-note:visible")).to_contain_text("11. 18%")
    loc(".review-row:has(.review-decimal) summary").click()

    def row(label):
        return loc(".review-row").filter(has=page.get_by_text(label, exact=True))

    # The page-2 request completes after the user has selected a different source.
    pending = []
    page.route("**/_reviews/*/pages/2.json", lambda route: pending.append(route), times=1)
    with page.expect_request("**/_reviews/*/pages/2.json"):
        row("95 ms").locator(".review-lead").click()
    expect(loc("#page-select")).to_have_value("2")
    row("300 mV").locator(".review-value-trigger").click()
    expect(loc("#page-select")).to_have_value("1")
    target = loc(".pdf-reading")
    expect(target).to_be_in_viewport()
    expect(loc("#page-text-section")).to_be_hidden()
    before = target.evaluate("e => e.style.top")
    with page.expect_response("**/_reviews/*/pages/2.json"):
        pending[0].continue_()
    page.wait_for_load_state("networkidle")
    expect(loc("#page-context-message")).to_have_text("同页 1 / 2 处")
    assert target.evaluate("e => e.style.top") == before
    loc("#btn-next-occurrence").click()
    expect(loc("#page-context-message")).to_have_text("同页 2 / 2 处")
    expect(target).to_be_in_viewport()
    assert target.evaluate("e => e.style.top") != before
    loc('[data-page-display="text"]').click()
    mark = loc("#page-text-content .quote-highlight")
    expect(mark).to_have_text("300 mV")
    assert "-300 mV" in mark.evaluate("e => e.previousSibling.textContent")
    loc('[data-page-display="image"]').click()
    loc("#btn-clear-quote-highlight").click()
    expect(target).to_have_count(0)

    # Missing geometry leaves the original page available for manual inspection.
    page.route("**/_reviews/*/pages/2.json", lambda route: route.fulfill(status=503), times=1)
    delay = row("95 ms").locator(".review-value-trigger")
    delay.click()
    expect(loc("#page-context-message")).to_contain_text("无法精确定位")
    expect(target).to_have_count(0)
    delay.click()
    expect(target).to_be_in_viewport()
    width = target.bounding_box()["width"]
    loc("#btn-zoom-in").click()
    expect(target).to_be_in_viewport()
    assert target.bounding_box()["width"] > 1.15 * width
    expect(loc("#page-text-section")).to_be_hidden()
    expect(loc(".pdf-sentence")).to_be_in_viewport()
    expect(target).to_have_count(0, timeout=7000)
    expect(loc(".pdf-sentence")).to_have_count(0)
    expect(loc("#page-select")).to_have_value("2")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel)
        for width, height in [(1440, 900), (745, 824), (390, 844)]:
            with local_server() as url:
                page = browser.new_page(viewport={"width": width, "height": height})
                try:
                    exercise(page, url)
                    print("PASS", args.channel, "reader", width, height, flush=True)
                finally:
                    page.close()
        browser.close()


if __name__ == "__main__":
    main()
