"""Check the opt-in UI and real local API with a synthetic provider and disposable key."""

import argparse
import json
import re
import secrets
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import patch
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas

from backend import ai_client
from scripts.check_browser import local_server


def sample():
    buf = BytesIO()
    pdf = Canvas(buf, invariant=1)
    pdf.setTitle("Synthetic optical readings")
    pdf.drawString(36, 760, "Local only. Simulated first page.")
    pdf.showPage()
    pdf.drawString(36, 760, "The simulated rotor speed was 1430 rpm.")
    pdf.drawString(36, 730, "The simulated power was 12 mW.")
    pdf.drawString(36, 700, "The simulated scale factor was 0.72.")
    pdf.save()
    return {"name": "simulated.pdf", "mimeType": "application/pdf", "buffer": buf.getvalue()}


def check(page, path, stage):
    assert page.evaluate("""() => {
        const dialog = document.getElementById('ai-dialog');
        const body = dialog.querySelector('.ai-dialog-body');
        return document.documentElement.scrollWidth <= innerWidth + 1 &&
          (!dialog.open || (dialog.getBoundingClientRect().right <= innerWidth + 1 &&
          body.scrollWidth <= body.clientWidth + 1));
    }"""), stage
    if path:
        page.screenshot(path=path / f"{stage}.png", animations="disabled")


def verify_export(page, key):
    loc = page.locator
    item = loc(".param-card").filter(has_text="1430")
    expect(item).to_contain_text("AI 提取")
    item.locator(".btn-verified").click()
    expect(loc("#count-param-verified")).to_have_text("1")
    loc("#nav-step-run").click()
    loc("#run-target-figure").fill("Figure 2")
    loc("#btn-select-all-verified").click()
    loc('input[name="data_origin"][value="simulated"]').check()
    loc("#btn-run-submit").click()
    loc("#btn-use-demo-csv").click()
    expect(loc("#plot-y-select")).to_have_value("voltage_mV")
    loc("#btn-create-plot").click()
    expect(loc("#svg-plot-mount svg")).to_be_visible()
    for fmt in ("json", "md"):
        with page.expect_download() as event:
            loc("#btn-export-" + fmt).click()
        data = event.value.path().read_text(encoding="utf-8-sig")
        assert key not in data and "1430" in data and "AI 提取" in data
        if fmt == "json":
            bundle = json.loads(data)
            assert bundle["extraction_method"] == "ai_assisted_extraction_with_human_verification"
            [record] = bundle["verified_parameters"]
            assert record["name"] == "ai" and record["verification_status"] == "verified"
    page.reload(wait_until="networkidle")
    loc("#nav-step-trace").click()
    expect(loc("#trace-detail-panel")).to_contain_text("1430")


def select_service(page, want):
    sel = page.locator("#ai-parse-service")
    expect(sel).to_be_visible()
    value = sel.evaluate(
        """(el, want) => {
            const opts = [...el.options];
            const isGemini = o => /gemini/i.test((o.textContent || '') + ' ' + (o.value || ''));
            const hit = want === 'gemini' ? opts.find(isGemini) : opts.find(o => !isGemini(o));
            return hit ? hit.value : '';
        }""",
        want,
    )
    assert value, f"missing service option: {want}"
    sel.select_option(value)


def configure(page, key, model="test-model"):
    loc = page.locator
    loc("#ai-configure").click()
    expect(loc("#ai-settings-page")).to_be_visible()
    expect(loc("#ai-settings-form")).to_be_visible()
    expect(loc("#ai-provider")).to_be_visible()
    loc("#ai-provider").select_option("gemini")
    expect(loc("#ai-model")).to_be_visible()
    loc("#ai-model").fill(model)
    expect(loc("#ai-key")).to_have_value("")
    if loc("#ai-settings-save").is_disabled():
        loc("#ai-key").fill(key)
        loc("#ai-model").fill(model)
        expect(loc("#ai-settings-save")).to_be_enabled()
    loc("#ai-settings-save").click()
    expect(loc("#ai-settings-page")).to_be_hidden()
    expect(loc("#ai-key")).to_have_value("")
    if loc("#ai-parse-service").is_visible():
        select_service(page, "gemini")
    else:
        expect(loc("#ai-connection-name")).to_be_visible()
        expect(loc("#ai-connection-name")).to_contain_text(re.compile("gemini", re.IGNORECASE))
    expect(loc("#ai-parse-model")).to_have_value(model)


def custom_form(page, path, key):
    loc = page.locator
    provider = loc("#ai-provider")
    url = loc("#ai-base-url")
    trust = loc("#ai-trust-host")
    submit = loc("#ai-submit")
    loc("#ai-configure").click()
    expect(loc("#ai-settings-page")).to_be_visible()
    expect(loc("#ai-settings-form")).to_be_visible()
    expect(provider).to_be_visible()
    expect(url).to_be_hidden()
    expect(trust).to_be_hidden()
    loc("#ai-key").fill(key)
    provider.select_option("custom")
    expect(loc("#ai-key")).to_have_value("")
    expect(loc("#ai-model")).to_have_value("")
    expect(url).to_be_visible()
    expect(loc('#ai-gateways option[value="https://openrouter.ai/api/v1"]')).to_have_count(1)
    expect(loc("#ai-settings-save")).to_be_disabled()
    for invalid in (
        "http://gateway.example.com",
        "https://127.0.0.1",
        "https://gateway.example.com/a/../b",
        "https://gateway.example.com/?q=test",
    ):
        url.fill(invalid)
        expect(loc("#ai-base-url-error")).to_be_visible()
        expect(loc("#ai-settings-save")).to_be_disabled()
    url.fill("https://gateway.example.com")
    expect(loc("#ai-base-url-hint")).to_have_text("请求路径 /v1/chat/completions")
    expect(loc("#ai-settings-save")).to_be_disabled()
    loc("#ai-key").fill(key)
    url.fill("https://Gateway.Example.com:443/api/v1/")
    expect(trust).not_to_be_checked()
    expect(loc("#ai-key")).to_have_value("")
    expect(loc("#ai-base-url-hint")).to_have_text("请求路径 /api/v1/chat/completions")
    loc("#ai-model").fill("org/model:tag")
    loc("#ai-key").fill(key)
    page.evaluate(
        """() => {
            window.__aiSettingsClosed = false;
            document.getElementById('ai-settings-page').addEventListener(
                'close',
                () => { window.__aiSettingsClosed = true; },
                { once: true },
            );
        }"""
    )
    loc("#ai-settings-save").click()
    expect(loc("#ai-settings-page")).to_be_hidden()
    page.wait_for_function("() => window.__aiSettingsClosed === true")
    expect(loc("#ai-parse-service")).to_be_visible()
    expect(loc("#ai-parse-model")).to_have_value("org/model:tag")
    expect(loc("#ai-target-host")).to_have_text("gateway.example.com/api/v1/chat/completions")
    expect(loc("#ai-trust-host-name")).to_have_text("gateway.example.com")
    expect(submit).to_be_disabled()
    trust.focus()
    page.keyboard.press("Space")
    expect(submit).to_be_enabled()
    check(page, path, "custom")
    with page.expect_request("**/_ai/parse") as request:
        submit.click()
    data = request.value.post_data_json
    assert (data["provider"], data["trusted_host"]) == ("custom", "gateway.example.com")
    assert data["base_url"] == "https://Gateway.Example.com:443/api/v1/"
    expect(loc("#ai-key")).to_have_value("")
    expect(trust).not_to_be_checked()
    expect(loc(".ai-item-card")).to_have_count(3)
    expect(submit).to_be_disabled()
    loc("#ai-configure").click()
    expect(loc("#ai-settings-page")).to_be_visible()
    expect(loc("#ai-settings-form")).to_be_visible()
    expect(url).to_be_visible()
    url.fill("https://other.example.com/chat/completions")
    expect(loc("#ai-settings-save")).to_be_disabled()
    expect(loc("#ai-base-url-hint")).to_have_text("请求路径 /chat/completions")
    loc("#ai-key").fill(key)
    provider.select_option("gemini")
    expect(loc("#ai-key")).to_have_value("")
    expect(trust).not_to_be_checked()
    expect(url).to_be_hidden()
    loc("#ai-settings-back").click()
    expect(loc("#ai-settings-page")).to_be_hidden()
    expect(loc("#ai-target-host")).to_have_text("gateway.example.com/api/v1/chat/completions")
    expect(submit).to_be_disabled()


def check_guide(page, path, key, requests, calls):
    loc = page.locator
    box = loc("#ai-instruction")
    submit = loc("#ai-submit")
    assert box.input_value() == ""
    before = (list(requests), list(calls))
    box.fill(key)
    expect(loc(".ai-guide-warning")).to_contain_text("密钥")
    expect(submit).to_be_disabled()
    assert (requests, calls) == before

    # Do not let an earlier response overwrite a subsequent preference.
    pending = []
    page.route("**/_ai/guide", lambda route: pending.append(route), times=1)
    with page.expect_request("**/_ai/guide"):
        box.fill("优先功率")
    expect(submit).to_be_disabled()
    box.fill("只看转速，排除转速")
    expect(loc(".ai-guide-warning")).to_contain_text("同时")
    expect(submit).to_be_disabled()
    with page.expect_response("**/_ai/guide"):
        pending[0].continue_()
    expect(loc(".ai-guide-warning")).to_contain_text("同时")
    loc(".ai-guide-btn-clear").click()
    expect(loc(".ai-guide-preview")).to_be_hidden()
    loc(".ai-guide-btn").first.click()
    expect(loc(".ai-guide-preview")).to_contain_text("退火温度")
    instruction = "请帮我只看转速，略过参考文献"
    box.fill(instruction)
    expect(loc(".ai-guide-item")).to_have_text(["转速", "参考文献"])
    expect(submit).to_be_enabled()
    expect(submit).to_be_in_viewport()
    assert calls == before[1]
    check(page, path, "organized")
    configure(page, key, "guided")
    with page.expect_request("**/_ai/parse") as request:
        submit.click()
    assert request.value.post_data_json["instruction"] == instruction
    expect(loc("#ai-key")).to_have_value("")
    expect(loc("#ai-results-list")).to_contain_text("1430")
    with page.expect_download() as event:
        loc("#ai-download-usage").click()
    record = event.value.path().read_text(encoding="utf-8-sig")
    assert "合计  138" in record and "guided" in record and "人工要求" in record
    assert all(s not in record for s in [key, instruction, "1430 rpm", "Simulated"])
    box.fill("转速")
    expect(loc("#ai-results-section")).to_be_hidden()
    loc("#ai-close").click()
    expect(box).to_have_value("")
    assert instruction not in page.evaluate("JSON.stringify([localStorage,sessionStorage])")
    loc("#btn-ai-parse").click()
    loc("#ai-end-page").fill("2")
    loc("#ai-start-page").fill("2")
    expect(box).to_have_value("")
    expect(loc(".ai-guide-preview")).to_be_hidden()


def check_purposes(page, path, send):
    loc = page.locator
    label = loc("#ai-purpose label")
    label.filter(has_text="预实验报告").click()
    prompt = loc(".ai-purpose-prompt-pre")
    loc(".ai-purpose-prompt-summary").click()
    expect(prompt).to_have_text(ai_client.system_prompt("prelab"))
    check(page, path, "prompt")
    loc(".ai-purpose-prompt-summary").click()
    send("prelab")
    output = loc("#ai-output")
    expect(output).to_contain_text("rotor")
    expect(loc("#ai-results-list")).to_be_hidden()
    check(page, path, "prelab")
    output.get_by_role("button", name="加入操作表").click()
    expect(loc("#method-panel")).to_be_visible()
    expect(loc(".method-step-desc")).to_contain_text("1430 rpm.")
    loc(".method-source-btn").click()
    expect(loc(".pdf-sentence").first).to_be_visible()
    loc(".method-category-select").select_option("alternative")
    loc(".method-note-input").fill("本地对照批注 <&>")
    loc(".method-check-input").check()
    expect(loc(".method-row-checked")).to_have_count(1)
    check(page, path, "methods")
    with page.expect_download() as event:
        loc("#method-export").click()
    with ZipFile(event.value.path()) as archive:
        report = archive.read("word/document.xml").decode("utf-8")
        assert "方法调整" in report and "1430" in report and "本地对照批注" in report
    expect(loc("#method-status")).to_have_text("已保存到本机")
    page.reload(wait_until="networkidle")
    expect(loc("#method-panel")).to_be_visible()
    expect(loc(".method-note-input")).to_have_value("本地对照批注 <&>")
    expect(loc(".method-category-select")).to_have_value("alternative")
    expect(loc(".method-check-input")).to_be_checked()
    loc("#method-generate").click()
    expect(loc("#ai-purpose input:checked")).to_have_value("prelab")
    send("prelab")
    output.get_by_role("button", name="加入操作表").click()
    expect(loc("#ai-dialog")).to_be_hidden()
    expect(loc(".method-row")).to_have_count(1)
    expect(loc(".method-note-input")).to_have_value("本地对照批注 <&>")
    loc("#reader-review-tab").click()
    loc("#btn-ai-parse").click()
    loc("#ai-end-page").fill("2")
    loc("#ai-start-page").fill("2")
    label.filter(has_text="论文绘图").click()
    expect(output).to_be_hidden()
    expect(loc("#ai-results-section")).to_be_hidden()
    send("plot")
    expect(output).to_contain_text("缺少可配对")
    expect(output.locator("svg")).to_have_count(0)
    check(page, path, "plot-empty")
    loc("#ai-close").click()
    loc("#btn-ai-parse").click()
    expect(loc("#ai-purpose input:checked")).to_have_value("extract")
    expect(prompt).to_be_hidden()
    loc("#ai-end-page").fill("2")
    loc("#ai-start-page").fill("2")


def exercise(page, url, path):
    loc = page.locator
    errors, requests, calls = [], [], []
    entered, release = Event(), Event()
    key = secrets.token_hex(18)
    page.set_default_timeout(6500)
    page.on(
        "pageerror",
        lambda error: errors.append("key in pageerror" if key in str(error) else str(error)),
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
                if "authorization" in request.headers:
                    errors.append(f"unexpected authorization: {endpoint}")
                body = request.post_data or ""
                if "instruction" in body or "只看转速" in body or "退火温度" in body:
                    errors.append(f"instruction in {endpoint}")
                return
            if endpoint == "reading/read":
                if "authorization" in request.headers or "x-api-key" in request.headers:
                    errors.append(f"unexpected auth header: {endpoint}")
                try:
                    payload = request.post_data_json
                except (ValueError, TypeError):
                    payload = None
                if (
                    request.method != "POST"
                    or not isinstance(payload, dict)
                    or set(payload.keys()) != {"paper_id"}
                    or not isinstance(payload.get("paper_id"), str)
                    or not payload["paper_id"]
                ):
                    errors.append(f"invalid payload: {endpoint}")
                return
            if "/_ai/methods/" not in request.url:
                requests.append(endpoint)
            if endpoint == "parse" and request.post_data and "本地对照批注" in request.post_data:
                errors.append("note sent to provider")
            if endpoint not in {"parse", "models"} and "authorization" in request.headers:
                errors.append(f"unexpected authorization: {endpoint}")
        elif "authorization" in request.headers:
            errors.append("unexpected authorization")

    page.on("request", observe)

    def model(provider, name, credential, lines, *, preferences=None, purpose="extract"):
        if name == "org/model:tag":
            assert provider == ai_client.Gateway("gateway.example.com", "/api/v1/chat/completions")
        else:
            assert provider == "gemini"
        assert credential == key
        assert len(lines) == 3 and {line[0] for line in lines} == {2}
        assert "Local only" not in str(lines)
        assert purpose == (name if name in {"prelab", "plot"} else "extract")
        calls.append(name)
        if name == "fail":
            raise ai_client.InferenceError("请检查模型名称。")
        if name == "empty":
            return {"items": []}
        if name == "delayed":
            entered.set()
            assert release.wait(timeout=8)
        item = {"page": 2, "line": 1, "label": "speed", "value": "1430", "unit": "rpm"}
        if name == "guided":
            assert preferences == [
                {"label": "仅提取", "items": ["转速"]},
                {"label": "排除", "items": ["参考文献"]},
            ]
            return {"items": [item], "usage": {"total_tokens": 138}}
        assert preferences is None
        power = dict(item, line=2, label="power", value="12", unit="mW")
        if name == "prelab":
            return {
                "items": [
                    {
                        "page": 2,
                        "begin": "The simulated rotor",
                        "end": "1430 rpm.",
                        "subject": "rotor",
                        "action": "simulated",
                    }
                ]
            }
        if name in {"again", "plot"}:
            return {"items": [power, item]}
        return {
            "items": [
                power,  # Already known. Moving it must not change which item is saved.
                item,
                dict(item, line=3, label="scale factor", value="0.72", unit=""),
                dict(item, value="1999"),
                dict(item, page=1),
            ]
        }

    def send(name):
        configure(page, key, name)
        loc("#ai-submit").click()
        expect(loc("#ai-key")).to_have_value("")

    with (
        patch.object(ai_client, "extract", model),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        page.goto(url, wait_until="networkidle")
        loc("#pdf-file-input").set_input_files(sample())
        expect(loc("#active-paper-title")).to_have_text("Synthetic optical readings")
        expect(loc(".param-card")).to_have_count(1)
        expect(loc("#btn-ai-parse")).to_be_enabled()
        assert not calls and not requests
        check(page, path, "start")
        loc("#btn-ai-parse").click()
        expect(loc("#ai-dialog")).to_be_visible()
        expect(loc("#ai-start-page")).to_have_value("1")
        expect(loc("#ai-end-page")).to_have_value("1")
        expect(loc("#ai-key")).to_have_attribute("type", "password")
        expect(loc("#ai-key")).to_have_attribute("autocomplete", "off")
        expect(loc("#ai-dialog #ai-key")).to_have_count(0)
        expect(loc("#ai-submit")).to_be_disabled()
        loc("#ai-configure").click()
        expect(loc("#ai-settings-page")).to_be_visible()
        expect(loc("#ai-settings-form")).to_be_visible()
        expect(loc("#ai-settings-page #ai-key")).to_be_visible()
        check(page, path, "settings")
        loc("#ai-key").fill(key)
        page.keyboard.press("Escape")
        expect(loc("#ai-settings-page")).not_to_be_visible()
        expect(loc("#ai-key")).to_have_value("")
        configure(page, key)
        expect(loc("#ai-parse-service")).to_be_hidden()
        loc("#ai-close").click()
        loc("#btn-ai-parse").click()
        expect(loc("#ai-target-host")).to_have_text("generativelanguage.googleapis.com")
        expect(loc("#ai-submit")).to_be_enabled()
        loc("#ai-range-all").click()
        expect(loc("#ai-end-page")).to_have_value("2")
        loc("#ai-start-page").fill("3")
        expect(loc("#ai-submit")).to_be_disabled()
        loc("#ai-start-page").fill("2")
        loc("#ai-text-preview-summary").click()
        expect(loc("#ai-text-preview-body")).to_contain_text("1430 rpm")
        expect(loc("#ai-text-preview-body")).not_to_contain_text("Local only")
        loc("#ai-text-preview-summary").click()
        assert (
            not calls
            and "config" in requests
            and set(requests) <= {"config", "profiles", "profiles/save", "models"}
        )
        check(page, path, "form")
        custom_form(page, path, key)
        assert (
            requests.count("parse") == 1
            and "save" not in requests
            and set(requests) <= {"config", "profiles", "profiles/save", "models", "parse"}
            and calls == ["org/model:tag"]
        )
        send("fail")
        expect(loc("#ai-parse-error")).to_be_visible()
        assert calls == ["org/model:tag", "fail"]
        send("empty")
        expect(loc("#ai-results-section")).to_be_visible()
        expect(loc(".ai-item-card")).to_have_count(0)
        send("chosen-model")
        expect(loc(".ai-item-card")).to_have_count(3)
        old = loc(".ai-item-card.is-existing")
        group = loc("#ai-results-list details").filter(has=old)
        expect(old.locator("input")).to_be_disabled()
        expect(old).to_be_hidden()
        expect(loc(".ai-item-card").first).to_contain_text("1430")
        summary = group.locator(":scope > summary")
        expect(summary).to_contain_text("1")
        summary.focus()
        page.keyboard.press("Enter")
        expect(old).to_be_visible()
        expect(loc("#ai-results-notices")).to_contain_text("2")
        expect(loc("#ai-results-list")).not_to_contain_text("1999")
        expect(loc("#ai-results-list input:checked")).to_have_count(0)
        loc("#ai-select-all-new").click()
        expect(loc("#ai-results-list input:checked")).to_have_count(2)
        loc("#ai-clear-all-new").click()
        expect(loc("#ai-save-btn")).to_be_disabled()
        expect(old).to_be_visible()
        loc("#ai-results-list input").first.check()
        old.locator("button").click()
        expect(loc("mark").first).to_contain_text("12 mW")
        loc("#ai-minimized-bar button").first.click()
        expect(old).to_be_visible()
        expect(loc("#ai-results-list input:checked")).to_have_count(1)
        summary.click()
        expect(old).to_be_hidden()
        check(page, path, "results")
        loc("#ai-results-list button").first.click()
        expect(loc("#ai-minimized-bar")).to_be_visible()
        expect(loc("mark").first).to_contain_text("1430")
        loc("#ai-minimized-bar button").first.click()
        expect(loc("#ai-dialog")).to_be_visible()
        expect(loc("#ai-results-list input:checked")).to_have_count(1)
        loc("#ai-save-btn").click()
        expect(loc("#ai-dialog")).not_to_be_visible()
        expect(loc("#count-param-pending")).to_have_text("2")
        expect(loc("#active-paper-badges")).to_contain_text("含 AI 提取")
        expect(loc("#parameter-list")).to_contain_text("1430")
        expect(loc("#parameter-list")).not_to_contain_text("0.72")
        assert requests.count("parse") == 4 and requests.count("save") == 1
        assert key not in page.evaluate(
            "() => JSON.stringify([localStorage,sessionStorage,location.href,document.cookie])"
        )
        page.reload(wait_until="networkidle")
        expect(loc("#parameter-list")).to_contain_text("1430")
        loc("#btn-ai-parse").click()
        expect(loc("#ai-key")).to_have_value("")
        expect(loc("#ai-parse-service")).to_be_visible()
        select_service(page, "custom")
        expect(loc("#ai-parse-model")).to_have_value("org/model:tag")
        select_service(page, "gemini")
        expect(loc("#ai-parse-model")).to_have_value("chosen-model")
        expect(loc("#ai-submit")).to_be_enabled()
        loc("#ai-end-page").fill("2")
        loc("#ai-start-page").fill("2")
        check_guide(page, path, key, requests, calls)
        check_purposes(page, path, send)
        send("again")
        expect(old).to_have_count(2)
        expect(summary).to_contain_text("2")
        expect(old.first).to_be_hidden()
        expect(loc("#ai-results-list input:checked")).to_have_count(0)
        expect(loc("#ai-save-btn:visible:enabled")).to_have_count(0)
        summary.click()
        expect(old.first).to_be_visible()
        try:
            send("delayed")
            assert entered.wait(timeout=4)
            expect(loc("#ai-abort")).to_have_count(0)
            expect(loc(".ai-footer-actions button:visible")).to_have_count(1)
            expect(loc("#ai-cancel-btn")).to_have_text("后台继续")
            loc("#ai-cancel-btn").click()
        finally:
            release.set()
        expect(loc("#ai-dialog")).not_to_be_visible()
        expect(loc("#ai-minimized-bar")).to_contain_text("完成")
        expect(loc("#count-param-pending")).to_have_text("2")
        loc("#btn-ai-settings").click()
        expect(loc("#ai-settings-page")).to_be_visible()
        expect(loc("#ai-settings-form")).to_be_visible()
        expect(loc("#ai-settings-clear")).to_be_visible()
        dialogs = []
        page.once("dialog", lambda d: (dialogs.append(d.message), d.accept()))
        loc("#ai-settings-clear").click()
        assert dialogs and key not in dialogs[-1], "expected confirm dialog on multi-service clear"
        expect(loc("#ai-settings-save")).to_be_disabled()
        loc("#ai-settings-back").click()
        expect(loc("#ai-settings-page")).to_be_hidden()
        verify_export(page, key)
        assert calls == [
            "org/model:tag",
            "fail",
            "empty",
            "chosen-model",
            "guided",
            "prelab",
            "prelab",
            "plot",
            "again",
            "delayed",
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
