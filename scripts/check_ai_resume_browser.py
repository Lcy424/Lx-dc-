"""Browser regression checks for async AI parse resume, reload, paper switch, and tab recovery."""

import argparse
import re
import secrets
from pathlib import Path
from threading import Event
from unittest.mock import patch

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect, sync_playwright

from backend import ai_client
from scripts.check_ai_browser import check, configure, sample
from scripts.check_browser import local_server

RANGE_RE = re.compile(r"(第\s*2\s*页|2\s*[-–~]\s*2|页码\s*[:：]?\s*2)")
ELAPSED_RE = re.compile(r"(\d+\s*(秒|s\b)|\d+:\d{2})")
PAPER1_TITLE = "Synthetic optical readings"
PAPER2_TITLE = "Light response of a model sensor"


def _attach_observers(page, url, key, errors, requests, status_reqs):
    page.set_default_timeout(6500)
    page.on(
        "pageerror",
        lambda err: errors.append("key in pageerror" if key in str(err) else str(err)),
    )
    page.on("console", lambda msg: errors.append("key logged") if key in msg.text else None)

    def observe(request):
        if not request.url.startswith((url + "/", "blob:", "data:")):
            errors.append("external request")
        if key in request.url or (
            request.post_data_buffer and key.encode() in request.post_data_buffer
        ):
            errors.append("key in URL or body")
        if "/_ai/" in request.url:
            endpoint = request.url.split("/_ai/")[-1].split("?")[0]
            if endpoint in {"parse/status", "parse/clear"}:
                status_reqs.append(endpoint)
                if "authorization" in request.headers:
                    errors.append(f"unexpected authorization: {endpoint}")
                body = request.post_data or ""
                if "instruction" in body:
                    errors.append(f"instruction in {endpoint}")
                return
            if "/_ai/methods/" not in request.url:
                requests.append(endpoint)
            if endpoint not in {"parse", "models"} and "authorization" in request.headers:
                errors.append(f"unexpected authorization: {endpoint}")
        elif "authorization" in request.headers:
            errors.append("unexpected authorization")

    page.on("request", observe)


def _setup_page(page, url, key):
    errors, requests, status_reqs = [], [], []
    _attach_observers(page, url, key, errors, requests, status_reqs)
    page.goto(url, wait_until="networkidle")
    page.locator("#pdf-file-input").set_input_files(sample())
    expect(page.locator("#active-paper-title")).to_have_text(PAPER1_TITLE)
    expect(page.locator("#count-param-pending")).to_have_text("1")
    page.locator("#btn-ai-parse").click()
    expect(page.locator("#ai-dialog")).to_be_visible()
    configure(page, key, "resume-model")
    page.locator("#ai-end-page").fill("2")
    page.locator("#ai-start-page").fill("2")
    return errors, requests, status_reqs


def _make_model(key, calls, entered, release, finished, *, fail=False):
    def model(provider, name, credential, lines, *, preferences=None, purpose="extract"):
        assert provider == "gemini"
        assert credential == key
        assert len(lines) == 3 and {line[0] for line in lines} == {2}
        calls.append(name)
        entered.set()
        assert release.wait(timeout=8), "timed out waiting for test to release model"
        try:
            if fail:
                raise ai_client.InferenceError("请检查模型名称。")
            return {
                "items": [
                    {"page": 2, "line": 1, "label": "speed", "value": "1430", "unit": "rpm"},
                    {"page": 2, "line": 3, "label": "scale factor", "value": "0.72", "unit": ""},
                ]
            }
        finally:
            finished.set()

    return model


def _submit_async(page, entered):
    with page.expect_response("**/_ai/parse") as resp_info:
        page.locator("#ai-submit").click()
    assert resp_info.value.status == 202, f"expected 202, got {resp_info.value.status}"
    assert entered.wait(timeout=5), "parse request never reached ai_client.extract"


def _assert_in_flight(page, requests, calls, shots=None, shot_name=None):
    loc = page.locator
    expect(loc("#ai-dialog")).to_be_visible()
    expect(loc("#ai-running-panel")).to_be_visible()
    expect(loc("#ai-running-stage")).to_be_visible()
    expect(loc("#ai-running-pages")).to_contain_text(RANGE_RE)
    expect(loc("#ai-running-elapsed")).to_contain_text(ELAPSED_RE)
    expect(loc("#ai-running-purpose")).to_be_visible()
    expect(loc("#ai-running-model")).to_contain_text("resume-model")
    panel_text = loc("#ai-running-panel").inner_text().strip()
    assert "%" not in panel_text, f"must not fabricate percentage: {panel_text!r}"
    expect(loc("#ai-abort")).to_have_count(0)
    expect(loc(".ai-footer-actions button:visible")).to_have_count(1)
    expect(loc("#ai-cancel-btn")).to_be_visible()
    expect(loc("#ai-cancel-btn")).to_have_text("后台继续")
    if loc("#ai-submit").is_visible():
        expect(loc("#ai-submit")).to_be_disabled()
    assert requests.count("parse") == 1, f"expected 1 /_ai/parse, got {requests.count('parse')}"
    assert len(calls) == 1, f"expected 1 extract call, got {len(calls)}"
    if shots and shot_name:
        check(page, shots, shot_name)


def _assert_completed(page, requests, calls, shots=None, shot_name=None):
    loc = page.locator
    expect(loc("#ai-dialog")).to_be_visible()
    expect(loc("#ai-results-section")).to_be_visible()
    expect(loc("#ai-results-list")).to_contain_text("1430")
    expect(loc("#ai-results-list input:checked")).to_have_count(0)
    expect(loc("#ai-cancel-btn")).to_have_text("关闭")
    assert requests.count("parse") == 1, f"parse count={requests.count('parse')}"
    assert requests.count("save") == 0, f"save count={requests.count('save')}"
    assert len(calls) == 1, f"extract calls={len(calls)}"
    expect(loc("#count-param-pending")).to_have_text("1")
    if shots and shot_name:
        check(page, shots, shot_name)


def _close_dialog(page, method):
    loc = page.locator
    if method == "x":
        loc("#ai-close").click()
    elif method == "footer":
        loc("#ai-cancel-btn").click()
    elif method == "esc":
        page.keyboard.press("Escape")
    elif method == "backdrop":
        box = loc("#ai-dialog").bounding_box()
        assert box, "ai-dialog bounding box missing"
        page.mouse.click(4 if box["x"] > 8 else 1, 4 if box["y"] > 8 else 1)
    else:
        raise ValueError(method)
    expect(loc("#ai-dialog")).not_to_be_visible()


def scenario_hide_reopen_in_flight(page, url, shots):
    key, calls = secrets.token_hex(18), []
    entered, release, finished = Event(), Event(), Event()
    with (
        patch.object(ai_client, "extract", _make_model(key, calls, entered, release, finished)),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        errors, requests, status_reqs = _setup_page(page, url, key)
        try:
            _submit_async(page, entered)
            _close_dialog(page, "x")
            page.locator("#btn-ai-parse").click()
            _assert_in_flight(page, requests, calls, shots, "hide_x_in_flight")
        finally:
            release.set()
        assert finished.wait(timeout=5)
        _assert_completed(page, requests, calls)
        assert "parse/status" in status_reqs
        assert not errors, errors


def scenario_complete_while_hidden(page, url, close_method, shots):
    key, calls = secrets.token_hex(18), []
    entered, release, finished = Event(), Event(), Event()
    with (
        patch.object(ai_client, "extract", _make_model(key, calls, entered, release, finished)),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        errors, requests, status_reqs = _setup_page(page, url, key)
        try:
            _submit_async(page, entered)
            _close_dialog(page, close_method)
        finally:
            release.set()
        assert finished.wait(timeout=5)
        page.locator("#btn-ai-parse").click()
        _assert_completed(page, requests, calls, shots, f"hidden_complete_{close_method}")
        assert "parse/status" in status_reqs
        assert not errors, errors


def scenario_error_while_hidden(page, url, close_method, shots):
    key, calls = secrets.token_hex(18), []
    entered, release, finished = Event(), Event(), Event()
    model = _make_model(key, calls, entered, release, finished, fail=True)
    with (
        patch.object(ai_client, "extract", model),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        errors, requests, status_reqs = _setup_page(page, url, key)
        try:
            _submit_async(page, entered)
            _close_dialog(page, close_method)
        finally:
            release.set()
        assert finished.wait(timeout=5)
        page.locator("#btn-ai-parse").click()
        expect(page.locator("#ai-dialog")).to_be_visible()
        expect(page.locator("#ai-parse-error")).to_be_visible()
        expect(page.locator("#ai-cancel-btn")).to_have_text("关闭")
        err_text = page.locator("#ai-parse-error").inner_text()
        assert "请检查模型名称" in err_text, f"unexpected error text: {err_text!r}"
        assert key not in err_text, "key leaked in error text"
        assert requests.count("parse") == 1, f"parse count={requests.count('parse')}"
        assert requests.count("save") == 0, f"save count={requests.count('save')}"
        assert len(calls) == 1, f"extract calls={len(calls)}"
        expect(page.locator("#count-param-pending")).to_have_text("1")
        if shots:
            check(page, shots, f"hidden_error_{close_method}")
        assert "parse/status" in status_reqs
        assert not errors, errors


def scenario_reload_in_flight(page, url, shots):
    key, calls = secrets.token_hex(18), []
    entered, release, finished = Event(), Event(), Event()
    with (
        patch.object(ai_client, "extract", _make_model(key, calls, entered, release, finished)),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        errors, requests, status_reqs = _setup_page(page, url, key)
        try:
            _submit_async(page, entered)
            page.reload(wait_until="networkidle")
            expect(page.locator("#active-paper-title")).to_have_text(PAPER1_TITLE)
            page.locator("#btn-ai-parse").click()
            _assert_in_flight(page, requests, calls, shots, "reload_in_flight")
        finally:
            release.set()
        assert finished.wait(timeout=5)
        _assert_completed(page, requests, calls)
        assert "parse/status" in status_reqs
        assert not errors, errors


def scenario_switch_paper_isolation(page, url, shots):
    key, calls = secrets.token_hex(18), []
    entered, release, finished = Event(), Event(), Event()
    with (
        patch.object(ai_client, "extract", _make_model(key, calls, entered, release, finished)),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        errors, requests, status_reqs = _setup_page(page, url, key)
        try:
            _submit_async(page, entered)
            _close_dialog(page, "footer")
            page.get_by_role("listitem").filter(has_text=PAPER2_TITLE).click()
            expect(page.locator("#active-paper-title")).to_have_text(PAPER2_TITLE)
            page.locator("#btn-ai-parse").click()
            expect(page.locator("#ai-dialog")).to_be_visible()
            expect(page.locator("#ai-running-panel")).to_be_hidden()
            expect(page.locator("#ai-results-section")).to_be_hidden()
            expect(page.locator("#ai-cancel-btn")).to_have_text("关闭")
            _close_dialog(page, "x")
            page.get_by_role("listitem").filter(has_text=PAPER1_TITLE).click()
            expect(page.locator("#active-paper-title")).to_have_text(PAPER1_TITLE)
            page.locator("#btn-ai-parse").click()
            _assert_in_flight(page, requests, calls, shots, "switch_paper_back")
        finally:
            release.set()
        assert finished.wait(timeout=5)
        _assert_completed(page, requests, calls)
        assert "parse/status" in status_reqs
        assert not errors, errors


def scenario_reopen_tab_recovery(browser, viewport, url, shots):
    key, calls = secrets.token_hex(18), []
    entered, release, finished = Event(), Event(), Event()
    with (
        patch.object(ai_client, "extract", _make_model(key, calls, entered, release, finished)),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        page1 = browser.new_page(viewport=viewport)
        errors, requests, status_reqs = [], [], []
        try:
            errors, requests, status_reqs = _setup_page(page1, url, key)
            _submit_async(page1, entered)
            page1.close()
        finally:
            release.set()
            if not page1.is_closed():
                page1.close()
        assert finished.wait(timeout=5)
        page2 = browser.new_page(viewport=viewport)
        try:
            _attach_observers(page2, url, key, errors, requests, status_reqs)
            page2.goto(url, wait_until="networkidle")
            if page2.locator("#active-paper-title").inner_text().strip() != PAPER1_TITLE:
                page2.get_by_role("listitem").filter(has_text=PAPER1_TITLE).click()
                expect(page2.locator("#active-paper-title")).to_have_text(PAPER1_TITLE)
            page2.locator("#btn-ai-parse").click()
            _assert_completed(page2, requests, calls, shots, "reopen_tab_completed")
            assert "parse/status" in status_reqs
            assert not errors, errors
        finally:
            page2.close()


def scenario_status_poll_retry(page, url, shots):
    key, calls = secrets.token_hex(18), []
    entered, release, finished = Event(), Event(), Event()
    failed_once = []

    def fail_first_status(route):
        if not failed_once:
            failed_once.append(True)
            route.fulfill(status=503, content_type="application/json", body="{}")
        else:
            route.continue_()

    with (
        patch.object(ai_client, "extract", _make_model(key, calls, entered, release, finished)),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        errors, requests, status_reqs = _setup_page(page, url, key)
        page.route("**/_ai/parse/status", fail_first_status)
        try:
            _submit_async(page, entered)
            release.set()
            assert finished.wait(timeout=5)
            expect(page.locator("#ai-parse-status")).to_be_visible()
            expect(page.locator("#ai-retry-status")).to_be_visible()
            if shots:
                check(page, shots, "status_poll_503")
            page.locator("#ai-retry-status").click()
        finally:
            release.set()
        _assert_completed(page, requests, calls, shots, "status_poll_retry")
        assert failed_once, "expected at least one intercepted status failure"
        assert "parse/status" in status_reqs
        assert not errors, errors


def scenario_delayed_202_hide_reopen(page, url, shots):
    key, calls = secrets.token_hex(18), []
    entered, release, finished = Event(), Event(), Event()
    held = []

    with (
        patch.object(ai_client, "extract", _make_model(key, calls, entered, release, finished)),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        errors, requests, status_reqs = _setup_page(page, url, key)
        page.route("**/_ai/parse", lambda route: held.append(route), times=1)
        try:
            with page.expect_request("**/_ai/parse"):
                page.locator("#ai-submit").click()
            _close_dialog(page, "x")
            page.locator("#btn-ai-parse").click()
            expect(page.locator("#ai-dialog")).to_be_visible()
            expect(page.locator("#ai-running-panel")).to_be_visible()
            if page.locator("#ai-submit").is_visible():
                expect(page.locator("#ai-submit")).to_be_disabled()
            assert requests.count("parse") == 1, f"parse count={requests.count('parse')}"
            with page.expect_response("**/_ai/parse") as resp_info:
                held[0].continue_()
            assert resp_info.value.status == 202, f"expected 202, got {resp_info.value.status}"
            assert entered.wait(timeout=5)
            _assert_in_flight(page, requests, calls, shots, "delayed_202_in_flight")
        finally:
            if held:
                try:
                    held[0].continue_()
                except PlaywrightError:
                    pass
            release.set()
        assert finished.wait(timeout=5)
        _assert_completed(page, requests, calls)
        assert "parse/status" in status_reqs
        assert not errors, errors


DESKTOP_SCENARIOS = [
    ("hide_x_reopen_in_flight", scenario_hide_reopen_in_flight),
    (
        "hide_footer_complete_hidden",
        lambda page, url, shots: scenario_complete_while_hidden(page, url, "footer", shots),
    ),
    (
        "hide_esc_complete_hidden",
        lambda page, url, shots: scenario_complete_while_hidden(page, url, "esc", shots),
    ),
    (
        "hide_backdrop_error_hidden",
        lambda page, url, shots: scenario_error_while_hidden(page, url, "backdrop", shots),
    ),
    ("reload_in_flight", scenario_reload_in_flight),
    ("switch_paper_isolation", scenario_switch_paper_isolation),
    ("status_poll_retry", scenario_status_poll_retry),
    ("delayed_202_hide_reopen", scenario_delayed_202_hide_reopen),
]

NARROW_SCENARIOS = [
    ("hide_x_reopen_in_flight", scenario_hide_reopen_in_flight),
    ("reload_in_flight", scenario_reload_in_flight),
]


def _run_case(name, label, failures, fn, *args):
    try:
        fn(*args)
        print(f"PASS {label} {name}", flush=True)
    except (AssertionError, PlaywrightError) as exc:
        msg = str(exc).splitlines()[0] if str(exc) else repr(exc)
        print(f"FAIL {label} {name}: {msg}", flush=True)
        failures.append((f"{label} {name}", msg))


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--channel", choices=["chrome", "msedge"], default="msedge")
    cli.add_argument("--screenshots", type=Path)
    args = cli.parse_args()
    failures = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel, headless=True)
        try:
            for w, h, scenarios in [
                (1440, 900, DESKTOP_SCENARIOS),
                (390, 844, NARROW_SCENARIOS),
            ]:
                label = f"{w}x{h}"
                shots = args.screenshots / str(w) if args.screenshots else None
                if shots:
                    shots.mkdir(exist_ok=True, parents=True)
                for name, fn in scenarios:
                    with local_server() as url:
                        page = browser.new_page(viewport={"width": w, "height": h})
                        try:
                            _run_case(name, label, failures, fn, page, url, shots)
                        finally:
                            page.close()
                if w == 1440:
                    with local_server() as url:
                        _run_case(
                            "reopen_tab_recovery",
                            label,
                            failures,
                            scenario_reopen_tab_recovery,
                            browser,
                            {"width": w, "height": h},
                            url,
                            shots,
                        )
        finally:
            browser.close()
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
