"""Exercise the entire reproduction workspace without contacting a provider."""

import argparse
import secrets
from unittest.mock import patch
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from backend import ai_client
from scripts.check_ai_browser import configure
from scripts.check_browser import local_server


def fits(page):
    for selector in ("#rp-body", "#rp-dialog"):
        assert page.locator(selector).evaluate("e => e.scrollWidth <= e.clientWidth + 1"), selector


def exercise(page, url):
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.set_default_timeout(8000)
    page.goto(url, wait_until="networkidle")
    loc = page.locator
    loc("#rp-open").click()
    difference = loc('#rp-body [data-kind="scope"]')
    expect(difference).to_contain_text("23 °C")
    expect(difference).to_contain_text("25 °C")
    fits(page)
    difference.locator("button").first.click()
    expect(loc("#page-select")).to_have_value("1")
    loc(".param-card").filter(has_text="23 °C").first.locator(".btn-verified").click()
    expect(loc("#count-param-verified")).to_have_text("1")

    def review(provider, model, key, lines, *, purpose):
        assert provider == "gemini" and purpose == "reproduction"
        assert {p for p, _, _ in lines} == {1}
        ref = next({"page": p, "line": n} for p, n, text in lines if "23 °C" in text)
        return {
            "items": [{"kind": "control", "question": "怎样区分设定与测量温度？", "refs": [ref]}]
        }

    with (
        patch.object(ai_client, "list_models", return_value=[]),
        patch.object(ai_client, "extract", side_effect=review) as service,
    ):
        loc("#btn-ai-parse").click()
        configure(page, secrets.token_hex(20))
        loc("#ai-close").click()
        loc("#rp-open").click()
        difference.locator("textarea").fill("核对温度对应的组别")
        loc(".rp-ai summary").click()
        loc("#rp-ai-start").click()
        expect(loc("#rp-send")).to_be_disabled()
        loc("#rp-consent").check()
        loc("#rp-to").select_option("2")
        expect(loc("#rp-consent")).not_to_be_checked()
        loc("#rp-to").select_option("1")
        loc("#rp-consent").check()
        assert not service.called
        loc("#rp-send").click()
        loc(".rp-ai").get_by_text("加入方案复核", exact=True).click()
        expect(loc(".rp-ai").get_by_text("已加入", exact=True)).to_be_visible()
        assert service.call_count == 1
    loc("#rp-next").click()
    expect(loc(".rp-step").last).to_be_visible()
    expect(loc("#rp-body")).to_contain_text("怎样区分设定与测量温度")
    loc("#rp-objective").fill("比较不同照度的模拟响应")
    loc('[id^="rp-value-"]').first.fill("296.15 K")
    loc("#rp-refresh").click()
    expect(loc("#rp-body")).to_contain_text("换算后数值相同")
    fits(page)
    loc("#rp-next").click()
    expect(loc("#run-target-figure")).to_have_value("Figure 1")
    expect(loc("#run-verified-counter")).to_contain_text("1/1")
    loc("#btn-run-submit").click()
    expect(loc("#btn-pick-csv")).to_be_visible()
    loc("#csv-file-input").set_input_files(
        {
            "name": "simulated.csv",
            "mimeType": "text/csv",
            "buffer": b"x,voltage_mV,reference_mV,data_origin\n1,10,11,simulated\n2,20,19,simulated\n",
        }
    )
    expect(loc("#plot-y-select")).to_have_value("voltage_mV")
    loc("#btn-create-plot").click()
    expect(loc("#svg-plot-mount svg")).to_be_visible()
    run = loc("#plot-run-select").input_value()
    response = page.request.post(
        url + "/api/runs/" + run + "/plots",
        multipart={
            "x": "x",
            "y": "reference_mV",
            "file": {
                "name": "simulated.csv",
                "mimeType": "text/csv",
                "buffer": b"x,voltage_mV,reference_mV,data_origin\n1,10,11,simulated\n2,20,19,simulated\n",
            },
        },
    )
    assert response.ok
    loc("#nav-step-trace").click()
    loc("#rp-report").click()
    expect(loc("#rp-preview img")).to_have_count(2)
    assert loc("#rp-preview img").first.evaluate("img=>img.naturalWidth===1200")
    loc("#rp-pair").check()
    loc("#rp-series-0").select_option(index=1)
    expect(loc("#rp-pair")).not_to_be_checked()
    loc("#rp-series-1").select_option(index=0)
    loc("#rp-pair").check()
    loc("#rp-refresh").click()
    expect(loc("#rp-preview")).to_contain_text("RMSE 1")
    page.once("dialog", lambda dialog: dialog.accept())
    loc("#rp-copy").click()
    expect(loc("#rp-preview")).to_contain_text("比较不同照度的模拟响应")
    expect(loc("#rp-preview")).to_contain_text("核对温度对应的组别")
    expect(loc("#rp-preview")).to_contain_text("计划取值 296.15 K")
    expect(loc("#rp-preview")).not_to_contain_text("实际记录 296.15 K")
    loc("#rp-conclusion").fill("仅演示模拟数据")
    expect(loc("#rp-word")).to_be_disabled()
    loc("#rp-save").click()
    expect(loc("#rp-preview")).to_contain_text("仅演示模拟数据")
    fits(page)
    for kind in ("pdf", "word"):
        with page.expect_download() as download:
            loc("#rp-" + kind).click()
        path = download.value.path()
        if kind == "pdf":
            assert path.read_bytes().startswith(b"%PDF")
        else:
            with ZipFile(path) as doc:
                assert "仅演示模拟数据" in doc.read("word/document.xml").decode()
                assert "word/media/curve1.png" in doc.namelist()
    loc("#rp-close").click()
    page.reload(wait_until="networkidle")
    loc("#nav-step-trace").click()
    loc("#rp-report").click()
    expect(loc("#rp-conclusion")).to_have_value("仅演示模拟数据")
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel, headless=True)
        for width, height in ((1440, 900), (390, 844), (320, 760)):
            with local_server() as url:
                page = browser.new_page(viewport={"width": width, "height": height})
                try:
                    exercise(page, url)
                    print(f"PASS {width}x{height}")
                finally:
                    page.close()
        browser.close()


if __name__ == "__main__":
    main()
