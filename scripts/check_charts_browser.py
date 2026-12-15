"""Native chart workflow in a disposable, offline workbench."""

import argparse
import csv
import io
import json
import struct
from pathlib import Path
from xml.etree import ElementTree

from playwright.sync_api import expect, sync_playwright

from scripts.check_browser import local_server

DATA = (
    b"time,signal,temp,data_origin\n1,0.001,-3,simulated\n10,1,0,simulated\n100,1000,12,simulated\n"
)


def exercise(page, url, captures):
    loc = page.locator
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request",
        lambda r: (
            errors.append("remote") if not r.url.startswith((url + "/", "blob:", "data:")) else None
        ),
    )
    page.goto(url, wait_until="networkidle")
    loc(".param-card").filter(has_text="25 °C").locator(".btn-verified").click()
    loc("#nav-step-run").click()
    loc("#btn-select-all-verified").click()
    loc("#btn-run-submit").click()
    expect(loc("#btn-pick-csv")).to_be_visible()
    loc("#csv-file-input").set_input_files(
        {"name": "sample.csv", "mimeType": "text/csv", "buffer": DATA}
    )
    expect(loc("#plot-x-select")).to_have_value("time")
    loc("#btn-series").click()
    loc("#sf-s-1-label").fill("样品 A")
    loc(".sf-add-btn").click()
    expect(loc("#sf-s-2-y")).to_have_value("temp")
    loc("#sf-s-2-label").fill("温度")
    loc("#sf-s-2-side").select_option("right")
    for key in ("x", "left", "right"):
        loc(f"#sf-axis-{key}-scale").select_option("log")
    loc("#sf-axis-x-title").fill("时间 (s)")
    loc("#sf-axis-left-title").fill("归一化发光信号 PL (a.u.)")
    loc("#sf-axis-right-title").fill("温度 (°C)")
    with page.expect_response("**/_charts/*") as rejected:
        loc(".sf-submit-btn").click()
    assert rejected.value.status == 422
    expect(loc(".sf-error")).to_contain_text("曲线 2，CSV 第 2 行")
    expect(loc("#sf-s-1-label")).to_have_value("样品 A")
    expect(loc("#comparison-section")).to_be_hidden()
    loc("#sf-axis-right-scale").select_option("linear")
    if captures:
        page.screenshot(path=captures / "form.png")
    with page.expect_response("**/_charts/*") as created:
        loc(".sf-submit-btn").click()
    assert created.value.ok
    saved = created.value.json()
    expect(loc("#series-dialog")).to_have_count(0)
    chart = loc("#svg-plot-mount")
    expect(chart.locator("[data-series]")).to_have_count(2)
    expect(chart.locator('[data-scale="log"]')).to_have_count(2)
    labels = chart.locator('[data-axis="left"] text').evaluate_all(
        "els=>els.map(el=>el.firstChild.textContent)"
    )
    assert labels[-1] == "归一化发光信号 PL (a.u.)  (log₁₀)"
    assert "10⁻²" in labels and "10²" in labels
    expect(loc("#chart-stats-strip")).to_contain_text("2 条曲线 · 6 点")
    loc("#chart-sources summary").click()
    expect(loc(".chart-source-row")).to_have_count(2)
    # Common x, equal log intervals on x and left, unequal linear intervals on right.
    lines = chart.locator("polyline").evaluate_all("els => els.map(e=>e.getAttribute('points'))")
    left, right = [[[float(v) for v in pair.split(",")] for pair in s.split()] for s in lines]
    assert [x for x, y in left] == [x for x, y in right]
    for j in (0, 1):
        assert abs(2 * left[1][j] - left[0][j] - left[2][j]) < 0.002
    assert abs(right[1][1] - right[2][1] - 4 * (right[0][1] - right[1][1])) < 0.005
    loc('[data-chart-mode="scatter"]').click()
    expect(chart.locator("polyline")).to_have_count(0)
    loc('[data-chart-mode="line"]').click()
    loc("#toggle-chart-grid").uncheck()
    expect(chart.locator("[data-series] polyline")).to_have_count(2)
    expect(chart.locator("[data-axis] [stroke-dasharray]")).to_have_count(0)
    loc("#compare-chart-stage").press("End")
    expect(loc("#chart-point-readout")).to_contain_text("温度 · 右轴")
    loc("#btn-zoom-chart").click()
    loc("#lightbox-img").evaluate("img => img.decode()")
    loc("#btn-lightbox-zoom-in").click()
    assert loc("#lightbox-body").evaluate("e => e.scrollWidth > e.clientWidth")
    page.keyboard.press("Escape")
    expect(loc("#btn-zoom-chart")).to_be_focused()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    if captures:
        page.screenshot(path=captures / "chart.png")

    def export(selector):
        with page.expect_download() as download:
            loc(selector).click()
        return download.value.path().read_bytes()

    assert export("#export-raw-csv-link") == DATA
    long_csv = csv.DictReader(io.StringIO(export("#export-plot-csv-link").decode("utf-8-sig")))
    assert [float(r["y"]) for r in long_csv] == [0.001, 1, 1000, -3, 0, 12]
    assert json.loads(export("#btn-export-json"))["active_plot"] == saved
    assert "温度" in export("#btn-export-md").decode("utf-8-sig")
    svg = export("#btn-export-svg")
    assert b"data-transient" not in svg and b"simulated" in svg
    root = ElementTree.fromstring(svg)
    png = export("#btn-export-png")
    assert png.startswith(b"\x89PNG")
    assert struct.unpack(">II", png[16:24]) == tuple(
        int(root.get(k)) * 2 for k in ("width", "height")
    )
    page.reload(wait_until="networkidle")
    expect(loc("#plot-history-select")).to_have_value(saved["plot_id"])
    loc("#btn-series").click()
    expect(loc("#sf-axis-x-scale")).to_have_value("log")
    expect(loc("#sf-s-2-side")).to_have_value("right")
    loc(".sf-remove-btn").click()
    expect(loc("#sf-axis-right-scale")).to_be_hidden()
    loc(".sf-submit-btn").click()
    expect(loc("#series-dialog")).to_have_count(0)
    expect(chart.locator("[data-series]")).to_have_count(1)
    expect(chart.locator('[data-axis="right"]')).to_have_count(0)
    expect(loc("#plot-history-select option")).to_have_count(2)
    loc("#plot-history-select").select_option(saved["plot_id"])
    expect(chart.locator("[data-series]")).to_have_count(2)
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", choices=["chrome", "msedge"], default="chrome")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel)
        for w, h in ((1440, 960), (390, 844)):
            captures = args.screenshots / str(w) if args.screenshots else None
            if captures:
                captures.mkdir(parents=True, exist_ok=True)
            with local_server() as url:
                page = browser.new_page(viewport={"width": w, "height": h})
                page.set_default_timeout(7000)
                try:
                    exercise(page, url, captures)
                except Exception:
                    if captures:
                        page.screenshot(path=captures / "failure.png")
                    raise
                finally:
                    page.close()
            print(f"{args.channel} {w} charts passed")
        browser.close()


if __name__ == "__main__":
    main()
