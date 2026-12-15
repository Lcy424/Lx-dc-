"""Photo review in disposable workspaces, with synthetic video and stubbed tools."""

import argparse
import csv
import io
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from backend import experiment_tools
from scripts.check_browser import local_server

# Never request a physical camera. Include a delayed resolution after cancellation.
CAMERA = """
  window.calls = 0;
  window.streams = [];
  window.access = 'denied';
  Object.defineProperty(navigator, 'mediaDevices', { value: {
    getUserMedia: async options => {
      window.calls++;
      if (options.audio) throw new Error('unexpected microphone access');
      if (access === 'denied') throw new DOMException('denied','NotAllowedError');
      if (access === 'pending') await new Promise(done => window.ready = done);
      const canvas = document.createElement('canvas');
      canvas.width = 640;
      canvas.height = 480;
      const ctx = canvas.getContext('2d');
      const stream = canvas.captureStream(8);
      streams.push(stream);
      const timer = setInterval(() => {
        if (!stream.active) {
          document.documentElement.dataset.stopped = streams.filter(s=>!s.active).length;
          return clearInterval(timer);
        }
        ctx.fillStyle = '#f8f8f8';
        ctx.fillRect(0,0,640,480);
        ctx.fillStyle = '#071f2c';
        ctx.font = '26px Arial';
        ctx.fillText('Time      Control      Sample', 95,86);
        ctx.fillText('   0           1.00            2.50',95,145);
        ctx.fillText('   5           1.50            3.38',95,205);
      }, 50);
      return stream;
    }
  }});
"""
PREVIEW = {
    "columns": ["时间 (s)", "对照组 (mV)", "实验组 (mV)", "温度(C)"],
    "rows": [["0", "12.50", "13.10", "24"], ["1", "14.22", "", "25"], ["2", "16.0", "1O", "26"]],
    "uncertain": [[1, 2], [2, 2]],
    "review_headers": [3],
    "warnings": ["请核对标记列的名称、单位和符号。"],
}


def camera(page):
    loc = page.locator
    assert page.evaluate("calls") == 0
    loc("#btn-open-camera").click()
    expect(loc(".ph-error")).to_contain_text("权限")
    page.evaluate("access='pending'")
    loc("#btn-open-camera").click()
    expect(loc("#photo-camera-dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(loc("#photo-camera-dialog")).to_have_count(0)
    page.evaluate("ready()")
    expect(loc("html")).to_have_attribute("data-stopped", "1")
    page.evaluate("access='granted'")
    loc("#btn-open-camera").click()
    loc("#camera-shutter").click()
    expect(loc("html")).to_have_attribute("data-stopped", "2")
    expect(loc(".ph-img")).to_be_visible()
    assert loc(".ph-img").evaluate("el=>el.naturalWidth===640")


def exercise(page, url, captures, phone):
    loc = page.locator
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request",
        lambda r: (
            errors.append("remote") if not r.url.startswith((url + "/", "blob:", "data:")) else None
        ),
    )
    page.add_init_script(CAMERA)
    page.goto(url, wait_until="networkidle")
    loc(".param-card").filter(has_text="25 °C").locator(".btn-verified").click()
    loc("#nav-step-run").click()
    loc("#btn-select-all-verified").click()
    loc("#btn-run-submit").click()
    expect(loc("#btn-photo")).to_be_visible()
    expect(loc("#btn-photo")).to_be_enabled()
    run = loc("#plot-run-select").input_value()
    assert run

    def unbound():
        assert not page.request.get(url + "/api/runs/" + run).json().get("data_ref")

    def download(selector):
        with page.expect_download() as dl:
            loc(selector).click()
        return dl.value.path().read_bytes()

    def data(r, c):
        return loc(f'#photo-table tbody input[data-row="{r}"][data-col="{c}"]')

    photo = {"name": "grid.png", "mimeType": "image/png", "buffer": loc("#btn-photo").screenshot()}
    loc("#btn-photo").click()
    expect(loc("#photo-confirm")).to_be_disabled()
    page.get_by_role("button", name="手动录表").click()
    heads = loc("#photo-table thead input")
    heads.nth(0).fill("=wrong")
    heads.nth(1).fill("V")
    loc("#photo-reviewed").check()
    loc("#photo-confirm").click()
    expect(loc(".ph-error")).to_contain_text("列名称")
    heads.nth(0).fill("t")
    expect(loc("#photo-reviewed")).not_to_be_checked()
    loc("#photo-dialog").get_by_text("+ 列", exact=True).click()
    expect(heads).to_have_count(3)
    loc(".ph-del-col").last.click()
    loc(".ph-del-row").last.click()
    for i in range(2):
        data(i, 0).fill(str(i))
        data(i, 1).fill(str(i + 20))
    loc("#photo-reviewed").check()
    loc("#photo-confirm").click()
    expect(loc("#sf-s-1-y")).to_have_value("V")
    page.keyboard.press("Escape")
    unbound()
    loc("#btn-photo").click()
    expect(data(0, 1)).to_have_value("20")
    if phone:
        expect(loc("#photo-capture")).to_have_attribute("capture", "environment")
        loc("#photo-capture").set_input_files(photo)
    else:
        camera(page)
    expect(data(0, 1)).to_have_value("")
    loc("#photo-recognize").click()
    expect(loc("#photo-table th.is-uncertain")).to_have_count(1)
    expect(loc("#photo-table td.is-uncertain")).to_have_count(2)
    expect(data(1, 2)).to_have_value("")
    loc(".ph-flag-uncertain").click()
    expect(heads.nth(3)).to_be_focused()
    loc(".ph-flag-empty").click()
    expect(data(1, 2)).to_be_focused()
    loc("#photo-file").set_input_files(photo)
    expect(heads).to_have_count(2)
    expect(data(0, 1)).to_have_value("")
    loc("#photo-recognize").click()
    expect(heads).to_have_count(4)
    loc(".ph-img").click()
    expect(loc(".ph-zoom-val")).to_have_text("250%")
    loc(".ph-zoom-val").click()
    if captures:
        page.screenshot(path=captures / "review.png")
    assert loc("#photo-dialog").evaluate("e=>e.clientWidth>=e.scrollWidth-1")
    if not phone:
        assert loc(".ph-table-wrap").evaluate("e=>e.clientWidth>=e.scrollWidth-1")
    loc("#photo-reviewed").check()
    loc("#photo-confirm").click()
    expect(loc(".ph-error")).to_contain_text("第 2 行")
    data(1, 2).fill("19.15")
    expect(loc("#photo-confirm")).to_be_disabled()
    loc("#photo-reviewed").check()
    loc("#photo-confirm").click()
    expect(loc(".ph-error")).to_contain_text("第 3 行")
    heads.nth(3).fill("温度 (°C)")
    data(2, 2).fill("22.00")
    loc("#photo-reviewed").check()
    loc("#photo-confirm").click()
    expect(loc("#sf-s-3-side")).to_have_value("right")
    expect(loc("#sf-axis-left-title")).to_have_value("mV")
    expect(loc("#sf-s-2-side")).to_have_value("left")
    page.keyboard.press("Escape")
    unbound()
    csv_bytes = download("#btn-photo-download")
    values = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8-sig"))))
    assert values[0][-2:] == ["温度 (°C)", "data_origin"]
    assert values[1][1] == "12.50" and values[2][2] == "19.15" and values[3][2] == "22.00"
    assert all(row[-1] == "simulated" for row in values[1:])
    loc("#btn-series").click()
    loc("#sf-axis-left-title").fill("电压 (mV)")
    with page.expect_response("**/_charts/*") as created:
        loc(".sf-submit-btn").click()
    assert created.value.ok
    plot = created.value.json()
    assert plot["data_origin"] == "simulated" and plot["plot_config"]["chart"]["series"][1][
        "points"
    ][1] == [1, 19.15]
    expect(loc("#photo-dialog")).to_have_count(0)
    expect(loc("#btn-photo")).to_be_disabled()
    expect(loc("#svg-plot-mount [data-series]")).to_have_count(3)
    if captures:
        page.screenshot(path=captures / "plot.png")
    assert download("#export-raw-csv-link") == csv_bytes
    assert b"simulated" in download("#btn-export-svg")
    loc('[data-chart-mode="scatter"]').click()
    loc("#toggle-chart-grid").uncheck()
    assert download("#btn-export-origin") == b"opju-test"
    experiment_tools.project.assert_called_with(plot, "scatter", False)
    page.reload(wait_until="networkidle")
    expect(loc("#plot-history-select")).to_have_value(plot["plot_id"])
    expect(loc("#svg-plot-mount [data-series]")).to_have_count(3)
    expect(loc("#btn-photo")).to_be_disabled()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", choices=["chrome", "msedge"], default="chrome")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel)
        for width, height in ((1440, 960), (390, 844)):
            captures = args.screenshots / str(width) if args.screenshots else None
            if captures:
                captures.mkdir(parents=True, exist_ok=True)
            phone = width < 600
            with (
                local_server() as url,
                patch.object(experiment_tools, "recognize", return_value=PREVIEW),
                patch.object(experiment_tools, "project", return_value=b"opju-test"),
            ):
                page = browser.new_page(
                    viewport={"width": width, "height": height}, has_touch=phone
                )
                page.set_default_timeout(7000)
                try:
                    exercise(page, url, captures, phone)
                except Exception:
                    if captures:
                        page.screenshot(path=captures / "failure.png")
                    raise
                finally:
                    page.close()
            print(args.channel, width, "photo passed")
        browser.close()


if __name__ == "__main__":
    main()
