"""Exercise the report, status changes and actual downloads in a disposable library."""

import argparse
import re
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pypdfium2 as pdf
from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas

from .check_browser import local_server


def check_formats(page, paper_id):
    loc = page.locator
    for fmt in ("pdf", "docx"):
        loc("#btn-export-review").click()
        expect(loc("#review-export-scope")).to_contain_text("整篇文献共 4 项")
        with page.expect_download() as event:
            loc(f'[data-report-format="{fmt}"]').click()
        file = event.value
        assert file.suggested_filename.startswith("实验核验报告-模拟文献-")
        assert file.suggested_filename.endswith("." + fmt)
        if fmt == "pdf":
            with pdf.PdfDocument(file.path()) as doc:
                assert len(doc) == 1
                text = doc[0].get_textpage().get_text_range()
                assert paper_id in text
                flat = re.sub(r"\s+", "", text)
                for key in ("23", "25", "50", "10"):
                    assert key in flat
        else:
            with ZipFile(file.path()) as z:
                body = z.read("word/document.xml").decode()
                assert body.count("C7F0D7") == 2
                assert body.count("E7EBEE") == 2
                assert "已核验 1" in body and "已剔除 1" in body and "待核验 2" in body
                assert "模拟文献" in body
        expect(loc("#review-export-dialog")).to_be_hidden()


def check_shared_passage(page, capture):
    buf = BytesIO()
    source = Canvas(buf)
    source.setTitle("Simulated dimensions")
    quote = "Simulated dimensions were 2 cm by 3 cm by 0.1 cm."
    source.drawString(45, 680, quote)
    source.save()
    loc = page.locator
    loc("#pdf-file-input").set_input_files(
        {"name": "simulated.pdf", "mimeType": "application/pdf", "buffer": buf.getvalue()}
    )
    expect(loc("#active-paper-title")).to_have_text("Simulated dimensions")
    expect(loc(".review-quote:visible")).to_have_count(0)
    rows = loc(".review-row")
    expect(rows).to_have_count(3)
    rows.nth(1).locator(".btn-verified").click()
    expect(loc(".status-verified .review-value")).to_have_text("3 cm")
    rows.nth(2).locator(".btn-danger-soft").click()
    expect(loc(".status-rejected .review-value")).to_have_text("0.1 cm")
    expect(loc(".status-pending_review .review-value")).to_have_text("2 cm")
    rows.nth(1).locator("summary").click()
    expect(loc(".review-quote:visible")).to_have_text(quote)
    expect(loc(".review-quote:visible mark")).to_have_text("3 cm")
    rows.nth(1).locator(".review-value-trigger").click()
    expect(loc("#page-text-section")).to_be_hidden()
    expect(loc(".pdf-reading")).to_be_in_viewport()
    expect(loc("#page-highlights")).to_have_attribute("data-status", "verified")
    expect(loc("#page-text-content .source-reading")).to_have_text("3 cm")
    expect(loc("#page-text-content .source-reading")).to_have_css(
        "background-color", "rgb(199, 240, 215)"
    )
    capture("mixed")
    loc('[data-param-filter="verified"]').click()
    expect(rows).to_have_count(1)
    expect(loc(".review-quote-primary mark")).to_have_text("3 cm")


def exercise(page, url, capture):
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on(
        "request",
        lambda req: (
            errors.append(req.url)
            if not req.url.startswith((url + "/", "blob:", "data:"))
            else None
        ),
    )
    page.set_default_timeout(7000)
    paper = page.request.get(url + "/api/papers").json()[0]["paper_id"]
    page.goto(f"{url}/#paper={paper}&page=2&view=evidence&tab=params", wait_until="networkidle")
    loc = page.locator
    rows = loc("#parameter-list .review-row")
    expect(rows).to_have_count(4)
    expect(loc(".review-section-title").first).to_have_text("第 2 页")
    expect(loc(".review-section").first.locator(".review-row")).to_have_count(2)
    expect(loc(".review-quote:visible")).to_have_count(0)
    expect(loc(".review-quote-primary mark")).to_have_count(4)
    expect(loc(".review-quote-primary mark").first).to_have_text("50 ms")
    assert loc(".review-report").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth + 1")
    results = page.evaluate("""() => [
      ['2 cm × 3 cm × 0.1 cm', '2', 'cm', '正文'],
      ['5 ms, 15 ms, 5 ms/s, 5 msec, -5 ms, 5.5 ms', '5', 'ms', '正文'],
      ['5 mm, 5 mM, 5 m s⁻¹', '5', 'm', '正文'],
      ['-1.5 μM', '−1.5', 'μM', '正文'],
      ['5\\t30\\t50', '5', 'ms', '表 1 · 时间'],
      ['5\\t30\\t5', '5', 'ms', '表 1 · 时间'],
      ['<img src=bad> 5 ms', '5', 'ms', '正文']
    ].map(([text,value,unit,place])=>{
      const el=document.createElement('div');
      el.append(window.Paper2LabReview.highlight(text,{value,unit},{place},true));
      if (el.textContent!==text || el.querySelector('img')) throw new Error('unsafe quote');
      return Array.from(el.querySelectorAll('.source-reading'),node=>node.textContent);
    })""")
    assert results == [["2 cm"], ["5 ms"], [], ["-1.5 μM"], ["5"], [], ["5 ms"]]
    capture("before")

    target = rows.filter(has_text="25 °C")
    other = rows.filter(has_text="23 °C")
    value = target.locator(".review-value")
    base = value.evaluate("e => getComputedStyle(e).backgroundColor")
    verify = target.locator(".btn-verified")
    target.locator(".review-value-trigger").click()
    expect(loc(".pdf-reading")).to_be_in_viewport()
    expect(loc("#page-text-section")).to_be_hidden()
    expect(loc("#page-text-content mark")).to_have_text(
        target.locator("blockquote").first.text_content()
    )
    # Real clicks with an explicit server failure must leave the original state intact.
    page.route(
        "**/api/parameters/*",
        lambda route: route.fulfill(status=503, json={"detail": "本次未保存，请重试。"}),
        times=1,
    )
    verify.click()
    expect(page.get_by_text("本次未保存，请重试。")).to_be_visible()
    expect(verify).to_be_enabled()
    expect(value).to_have_css("background-color", base)
    expect(loc("#count-param-verified")).to_have_text("0")
    verify.click()
    expect(target.locator(".review-status-verified")).to_contain_text("已核验")
    expect(loc("#page-highlights")).to_have_attribute("data-status", "verified")
    expect(value).to_have_css("background-color", "rgb(199, 240, 215)")
    expect(target.locator("blockquote mark")).to_have_css(
        "background-color", "rgba(114, 188, 151, 0.24)"
    )
    matched = loc("#page-text-content mark.status-verified .source-reading")
    expect(matched).to_have_text("25 °C")
    expect(matched).to_have_css("background-color", "rgb(199, 240, 215)")
    expect(other.locator(".review-value")).to_have_css("background-color", base)
    expect(loc("#count-param-verified")).to_have_text("1")
    page.reload(wait_until="networkidle")
    expect(target.locator(".review-status-verified")).to_be_visible()
    expect(value).to_have_css("background-color", "rgb(199, 240, 215)")
    capture("approved")
    target.locator(".review-act-undo").click()
    expect(value).to_have_css("background-color", base)
    expect(loc("#count-param-verified")).to_have_text("0")
    verify.click()
    expect(loc("#count-param-verified")).to_have_text("1")
    other.locator(".btn-danger-soft").click()
    expect(other.locator(".review-status-rejected")).to_have_text("已剔除")
    expect(other.locator(".review-value")).to_have_css("text-decoration-line", "line-through")
    loc('[data-param-filter="verified"]').click()
    expect(rows).to_have_count(1)
    check_formats(page, paper)
    loc('[data-param-filter="all"]').click()
    other.locator(".review-act-undo").click()
    expect(loc("#count-param-rejected")).to_have_text("0")
    loc("#nav-step-run").click()
    loc("#btn-select-all-verified").click()
    loc("#btn-run-submit").click()
    expect(loc("#btn-use-demo-csv")).to_be_visible()
    loc("#nav-step-evidence").click()
    expect(target.locator(".review-locked-tag")).to_be_visible()
    expect(target.locator(".review-act")).to_have_count(0)
    check_shared_passage(page, capture)
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="chrome")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel, headless=True)
        for width, height in ((1978, 1361), (1280, 881), (390, 844)):
            with local_server() as url:
                page = browser.new_page(
                    viewport={"width": width, "height": height},
                    is_mobile=width < 600,
                    has_touch=width < 600,
                )

                def capture(stage, page=page, width=width):
                    if args.screenshots:
                        args.screenshots.mkdir(exist_ok=True, parents=True)
                        page.screenshot(
                            path=args.screenshots / f"{stage}-{width}.png", animations="disabled"
                        )

                try:
                    exercise(page, url, capture)
                    print(f"PASS {args.channel} review {width}x{height}")
                except Exception:
                    capture("failure")
                    raise
                finally:
                    page.close()
        browser.close()


if __name__ == "__main__":
    main()
