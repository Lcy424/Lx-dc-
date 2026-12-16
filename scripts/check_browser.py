"""Exercise the real front end and API in a throwaway SQLite workspace."""

import argparse
import json
import socket
import threading
import time
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas

from backend.main import create_app


@contextmanager
def local_server():
    with TemporaryDirectory() as temp, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        app = create_app(Path(temp) / "browser.sqlite3")
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Local server failed to start")
                time.sleep(0.05)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(5)


def exercise_upload(page):
    """Start with a new, explicitly synthetic PDF and a local file selection."""
    quote = "The simulated detector gain was 8.5."
    buf = BytesIO()
    pdf = Canvas(buf)
    pdf.setTitle("Synthetic gain example")
    pdf.drawString(48, 735, "Figure 2. Simulated example")
    pdf.drawString(48, 690, quote)
    pdf.save()
    loc = page.locator
    loc("#pdf-file-input").set_input_files(
        {"name": "test.pdf", "mimeType": "application/pdf", "buffer": buf.getvalue()}
    )
    expect(loc("#active-paper-title")).to_have_text("Synthetic gain example")
    expect(loc(".param-card")).to_have_count(0)
    loc("#btn-toggle-manual-param").click()
    loc("#mp-display-name").fill("增益")
    loc("#mp-value-text").fill("8.5")
    loc("#mp-quote").fill(quote)
    loc("#btn-mp-submit").click()
    loc(".param-card .btn-verified").click()
    expect(loc("#count-param-verified")).to_have_text("1")
    loc("#nav-step-run").click()
    loc("#run-target-figure").fill("Figure 2")
    loc("#btn-select-all-verified").click()
    expect(loc('input[name="data_origin"]:checked')).to_have_count(0)
    loc('input[name="data_origin"][value="simulated"]').check()
    loc("#btn-run-submit").click()
    expect(loc("#btn-pick-csv")).to_be_visible()
    loc("#csv-file-input").set_input_files(
        {
            "name": "synthetic.csv",
            "mimeType": "text/csv",
            "buffer": b"t,signal,data_origin\n0,-2,simulated\n1,4,simulated\n",
        }
    )
    expect(loc("#plot-y-select")).to_have_value("signal")
    loc("#btn-create-plot").click()
    expect(loc("#svg-plot-mount svg")).to_be_visible()
    loc("#nav-step-trace").click()
    expect(loc("#trace-detail-panel")).to_be_visible()
    expect(loc("#trace-detail-panel")).to_contain_text("8.5")
    expect(loc("#trace-detail-panel")).to_contain_text("Figure 2")


def exercise_record_switch(page, url):
    """A failed replacement must not bind the previous file to the current record."""
    api = page.request
    paper_id = api.get(f"{url}/api/papers").json()[0]["paper_id"]
    detail = api.get(f"{url}/api/papers/{paper_id}").json()
    previous = detail["runs"][0]
    new = api.post(
        f"{url}/api/runs",
        data={
            "paper_id": paper_id,
            "target_figure": "Figure 1",
            "source_page": 2,
            "parameters": previous["parameters"],
            "data_origin": "simulated",
        },
    ).json()
    loc = page.locator
    page.goto(url + "?latest", wait_until="networkidle")
    loc("#nav-step-compare").click()
    runs = loc("#plot-run-select")
    expect(runs).to_have_value(new["experiment_id"])
    expect(loc("#comparison-content")).to_be_hidden()
    runs.select_option(previous["experiment_id"])
    expect(loc("#svg-plot-mount svg")).to_be_visible()
    runs.select_option(new["experiment_id"])
    expect(loc("#comparison-content")).to_be_hidden()
    loc("#btn-use-demo-csv").click()
    expect(loc("#btn-create-plot")).to_be_enabled()
    with page.expect_response("**/api/csv/preview") as reply:
        loc("#csv-file-input").set_input_files(
            {"name": "bad.csv", "mimeType": "text/csv", "buffer": b"x,y\n0\n"}
        )
    assert reply.value.status == 422
    expect(loc("#csv-error-banner")).to_be_visible()
    expect(loc("#btn-create-plot")).to_be_disabled()
    assert api.get(f"{url}/api/runs/{new['experiment_id']}").json()["data_ref"] is None
    assert api.get(url + previous["data_ref"]).ok
    loc("#btn-use-demo-csv").click()
    expect(loc("#btn-create-plot")).to_be_enabled()

    # Hold one real preview until the other run has loaded its own bound file.
    delayed = []
    page.route("**/api/csv/preview", lambda route: delayed.append(route), times=1)
    with page.expect_request("**/api/csv/preview"):
        loc("#csv-file-input").set_input_files(
            {"name": "delayed.csv", "mimeType": "text/csv", "buffer": b"time,gain\n1,7\n"}
        )
    expect(loc("#btn-create-plot")).to_be_disabled()
    runs.select_option(previous["experiment_id"])
    expect(loc("#plot-x-select")).to_have_value("illuminance_lx")
    with page.expect_response("**/api/csv/preview") as reply:
        delayed[0].continue_()
    assert reply.value.json()["columns"] == ["time", "gain"]
    page.wait_for_load_state("networkidle")
    expect(loc("#plot-x-select")).to_have_value("illuminance_lx")
    expect(loc("#csv-source-status")).not_to_contain_text("delayed.csv")


def check_step(page, step, target):
    """Check the user's landing position before Playwright can auto-scroll to a control."""
    expect(page.locator("nav [aria-current=page]")).to_have_id(f"nav-step-{step}")
    expect(page.locator(target)).to_be_in_viewport()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), step


def exercise_citations(page):
    """The demo's 50 ms setting has independent evidence on two different pages."""
    loc = page.locator
    card = loc(".param-card").filter(has_text="50 ms")
    expect(card.locator("blockquote:visible")).to_have_count(0)
    more = card.locator("details")
    more.locator("summary").click()
    expect(card.locator("blockquote:visible")).to_have_count(2)
    quote = more.locator("blockquote").last.inner_text()
    more.get_by_role("button").last.click()
    expect(loc("#page-select")).to_have_value("1")
    expect(loc("#page-text-section")).to_be_hidden()
    expect(loc(".pdf-reading")).to_be_in_viewport()
    loc('[data-page-display="text"]').click()
    mark = loc("#page-text-content mark")
    expect(mark).to_have_text(quote)
    expect(mark).to_be_in_viewport()
    loc("#btn-collapse-text").click()
    expect(loc("#page-text-section")).to_be_hidden()
    loc("#btn-next-page").click()
    expect(mark).to_have_count(0)
    expect(loc(".pdf-reading")).to_have_count(0)


def exercise(page, url, capture):
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on(
        "console",
        lambda log: errors.append(f"{log.text} {log.location}") if log.type == "error" else None,
    )
    page.on("response", lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None)
    page.set_default_timeout(6000)
    page.goto(url, wait_until="networkidle")
    loc = page.locator
    expect(loc("#page-select")).to_have_value("2")
    expect(loc(".param-card")).to_have_count(4)
    assert loc("#page-image-el").evaluate("e=>e.naturalWidth>0")
    check_step(page, "evidence", "#page-image-el")
    expect(loc("#active-paper-badges")).to_contain_text("模拟")
    expect(loc("#active-paper-badges")).to_contain_text("本地规则")
    for step in ("evidence", "run", "compare", "trace"):
        expect(loc(f"#nav-step-{step}")).to_be_in_viewport(ratio=1)
    capture("evidence")
    exercise_citations(page)
    loc("#btn-prev-page").click()
    expect(loc("#page-select")).to_have_value("1")
    loc("#btn-next-page").click()
    loc("#filter-current-page-only").check()
    expect(loc(".param-card")).to_have_count(2)
    target = loc(".param-card").filter(has_text="25 °C")
    target.locator("summary").click()
    quote = target.locator("blockquote").first
    expect(quote).to_contain_text("25 °C")
    assert target.inner_text().count(quote.inner_text()) == 1
    target.locator(".btn-verified").click()
    expect(loc("#count-param-verified")).to_have_text("1")
    loc("#nav-step-run").click()
    check_step(page, "run", "#run-target-figure")
    capture("run")
    expect(loc("#run-target-figure")).to_have_value("Figure 1")
    expect(loc("#run-source-page")).to_have_value("2")
    loc("#btn-select-all-verified").click()
    loc("#run-change-input").fill("模拟测试 · 调整采样间隔")
    loc("#run-notes").fill("浏览器集成验证")
    loc("#btn-run-submit").click()
    check_step(page, "compare", "#btn-use-demo-csv")
    expect(loc("#comparison-section")).to_be_hidden()
    expect(loc("#traceability-section")).to_be_hidden()
    loc("#btn-use-demo-csv").click()
    expect(loc("#plot-x-select")).to_have_value("illuminance_lx")
    expect(loc("#plot-y-select")).to_have_value("voltage_mV")
    expect(loc("#btn-create-plot")).to_be_in_viewport(ratio=1)
    loc("#btn-create-plot").click()
    expect(loc("#svg-plot-mount svg")).to_be_visible()
    page.wait_for_function("document.querySelector('#compare-page-img').naturalWidth>0")
    expect(loc("#svg-plot-mount svg")).to_be_in_viewport(ratio=0.5)
    expect(loc("#plot-origin-banner")).to_be_visible()
    expect(loc("#plot-origin-banner")).to_contain_text("模拟")
    plot_id = loc("#plot-history-select").input_value()
    run_id = loc("#plot-run-select").input_value()
    assert plot_id and run_id
    capture("comparison")
    for selector, extension in [
        ("#export-plot-csv-link", "csv"),
        ("#btn-export-json", "json"),
        ("#btn-export-svg", "svg"),
        ("#btn-export-png", "png"),
        ("#btn-export-md", "md"),
    ]:
        with page.expect_download() as event:
            loc(selector).click()
        artifact = event.value
        data = artifact.path().read_bytes()
        assert artifact.suggested_filename.endswith("." + extension) and data, selector
        if extension == "png":
            assert data.startswith(b"\x89PNG")
        else:
            content = data.decode("utf-8-sig")
            assert "simulated" in content or "模拟" in content, selector
            if extension == "json":
                assert json.loads(content) and "Figure 1" in content and "25 °C" in content
            if extension == "svg":
                assert plot_id in content and run_id in content
    page.reload(wait_until="networkidle")
    loc("#nav-step-trace").click()
    check_step(page, "trace", "#trace-runs-list")
    expect(loc("#plot-builder-section")).to_be_hidden()
    expect(loc("#comparison-section")).to_be_hidden()
    expect(loc("#trace-detail-panel")).to_contain_text("Figure 1")
    expect(loc("#trace-detail-panel")).to_contain_text("模拟测试")
    expect(loc("#trace-detail-panel")).to_contain_text("25 °C")
    loc("#trace-detail-panel button").filter(has_text="voltage_mV").click()
    check_step(page, "compare", "#comparison-section")
    expect(loc("#plot-history-select")).to_have_value(plot_id)
    expect(loc("#svg-plot-mount svg")).to_be_visible()
    # The negative case deliberately requests an invalid CSV. Isolate its expected 422.
    other = page.context.new_page()
    other.set_default_timeout(6000)
    other.on("pageerror", lambda err: errors.append(str(err)))
    exercise_record_switch(other, url)
    other.close()
    exercise_upload(page)
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", default="chrome", help="Chrome, msedge, or chromium")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel, headless=True)
        for width, height in ((1440, 900), (390, 844)):
            with local_server() as url:
                context = browser.new_context(
                    viewport={"width": width, "height": height},
                    is_mobile=width < 600,
                    has_touch=width < 600,
                )
                page = context.new_page()

                def capture(stage, page=page, width=width):
                    if args.screenshots:
                        args.screenshots.mkdir(exist_ok=True, parents=True)
                        page.screenshot(path=args.screenshots / f"{stage}-{width}.png")

                try:
                    exercise(page, url, capture)
                    print(f"PASS {args.channel} {width}x{height}")
                except Exception:
                    capture("failure")
                    raise
                finally:
                    context.close()
        browser.close()


if __name__ == "__main__":
    main()
