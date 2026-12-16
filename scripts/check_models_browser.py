import argparse
import json
import secrets
from pathlib import Path

from playwright.sync_api import sync_playwright

from scripts.check_browser import local_server

PAPER_KEYS = {
    "paper_id",
    "paper",
    "doc_id",
    "title",
    "pages",
    "start_page",
    "end_page",
    "text",
    "content",
    "pdf",
}
TIMEOUT_MS = 8000


def req_json(req) -> dict:
    data = req.post_data_json
    return data if isinstance(data, dict) else {}


def assert_no_secret(page, ctx, tokens: list[str]) -> None:
    store = page.evaluate(
        "() => JSON.stringify([Object.entries(localStorage), Object.entries(sessionStorage)])"
    )
    blobs = (page.url, store, json.dumps(ctx.cookies()))
    assert all(t not in b for t in tokens for b in blobs), "secret leaked in url/storage/cookie"


def save_shot(page, ctx, shot: Path | None, name: str, tokens: list[str]) -> None:
    if not shot:
        return
    assert_no_secret(page, ctx, tokens)
    assert page.locator("#ai-key").input_value() == "", "#ai-key must stay blank before screenshot"
    visible = page.evaluate(
        "() => (document.body?.innerText || '') + '\\n' + "
        "[...document.querySelectorAll('input,textarea')].map(e => e.value || '').join('\\n')"
    )
    assert all(t not in visible for t in tokens), "secret visible before screenshot"
    assert not any(m in visible for m in ("C:\\Users\\", "/Users/", "/home/")), (
        "identifiable path visible before screenshot"
    )
    page.screenshot(path=str(shot / name))


def wait_settings_ready(page) -> None:
    page.locator("#ai-settings-page").wait_for(state="visible", timeout=TIMEOUT_MS)
    page.locator("#ai-settings-form").wait_for(state="visible", timeout=TIMEOUT_MS)
    page.locator("#ai-provider").wait_for(state="visible", timeout=TIMEOUT_MS)


def open_settings(page) -> None:
    page.locator("#btn-ai-settings").click()
    wait_settings_ready(page)


def close_settings(page) -> None:
    page.locator("#ai-settings-back").click()
    page.locator("#ai-settings-page").wait_for(state="hidden", timeout=TIMEOUT_MS)


def goto_clean(page, url: str) -> None:
    page.goto(url, wait_until="domcontentloaded", timeout=TIMEOUT_MS)
    page.locator("#btn-ai-settings").wait_for(state="visible", timeout=TIMEOUT_MS)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel", default="msedge")
    ap.add_argument("--screenshots", default="")
    args = ap.parse_args()
    shot = Path(args.screenshots) if args.screenshots else None
    if shot:
        shot.mkdir(parents=True, exist_ok=True)
    tokens = [secrets.token_hex(20), secrets.token_hex(20)]
    key, key2 = tokens
    m_reqs, p_reqs, ext_reqs, dialogs, leak_errs = [], [], [], [], []

    try:
        with local_server() as url, sync_playwright() as p:
            browser = p.chromium.launch(headless=True, channel=args.channel or None)
            try:
                ctx = browser.new_context(viewport={"width": 1400, "height": 950})
                ctx.set_default_timeout(TIMEOUT_MS)
                ctx.set_default_navigation_timeout(TIMEOUT_MS)

                def on_any(route):
                    u = route.request.url
                    route.continue_() if u.startswith(
                        ("http://127.0.0.1", "http://localhost", "data:", "blob:")
                    ) else (ext_reqs.append(u), route.abort())

                def on_models(route):
                    req, raw, body = (
                        route.request,
                        route.request.post_data or "",
                        req_json(route.request),
                    )
                    prov = body.get("provider")
                    exp = key if prov == "openai" else key2
                    m_reqs.append(
                        {
                            "method": req.method,
                            "body": body,
                            "auth_ok": req.headers.get("authorization", "") == f"Bearer {exp}",
                            "has_key": any(t in raw for t in tokens),
                            "has_paper": bool(PAPER_KEYS & set(body)),
                        }
                    )
                    if prov == "openai":
                        models = ["model-a", "model-b"]
                    elif prov == "custom":
                        models = ["custom-a", "custom-b"]
                    else:
                        models = []
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({"models": models}),
                    )

                def on_parse(route):
                    req, raw, body = (
                        route.request,
                        route.request.post_data or "",
                        req_json(route.request),
                    )
                    p_reqs.append(
                        {
                            "method": req.method,
                            "body": body,
                            "has_key": any(t in raw for t in tokens),
                        }
                    )
                    reply = {k: body.get(k) for k in ("paper_id", "start_page", "end_page")} | {
                        "items": []
                    }
                    route.fulfill(
                        status=200, content_type="application/json", body=json.dumps(reply)
                    )

                def watch_page(pg) -> None:
                    pg.set_default_timeout(TIMEOUT_MS)
                    pg.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
                    pg.on(
                        "console",
                        lambda msg: (
                            leak_errs.append("key logged")
                            if any(t in msg.text for t in tokens)
                            else None
                        ),
                    )
                    pg.on(
                        "pageerror",
                        lambda err: (
                            leak_errs.append("key in pageerror")
                            if any(t in str(err) for t in tokens)
                            else None
                        ),
                    )

                ctx.route("**/*", on_any)
                ctx.route("**/_ai/models", on_models)
                ctx.route("**/_ai/parse", on_parse)

                page = ctx.new_page()
                watch_page(page)
                goto_clean(page, url)
                open_settings(page)
                page.select_option("#ai-provider", "openai")
                with page.expect_response(lambda r: "/_ai/models" in r.url):
                    page.fill("#ai-key", key)
                    page.locator("#ai-key").blur()
                m0 = m_reqs[-1]
                assert (
                    m0["method"] == "POST"
                    and m0["body"].get("provider") == "openai"
                    and m0["auth_ok"]
                    and not m0["has_key"]
                    and not m0["has_paper"]
                )
                page.wait_for_function(
                    "() => [...document.querySelectorAll('#ai-model-choice option')].some(o => o.value === 'model-a')"
                )
                page.select_option("#ai-model-choice", "model-a")
                page.locator("#ai-settings-save").click()
                page.locator("#ai-settings-page").wait_for(state="hidden")

                goto_clean(page, url)
                open_settings(page)
                page.wait_for_function(
                    "() => document.querySelector('#ai-provider')?.value === 'openai'"
                )
                page.locator("#ai-settings-clear").wait_for(state="visible")
                assert page.locator("#ai-key").input_value() == "", "#ai-key must stay blank"
                save_shot(page, ctx, shot, "settings.png", tokens)

                close_settings(page)
                goto_clean(page, url)
                page.locator("#btn-ai-parse").click()
                page.wait_for_function(
                    "() => document.querySelector('#ai-parse-model')?.value === 'model-a'"
                )
                page.select_option("#ai-parse-model", "model-b")
                save_shot(page, ctx, shot, "parse.png", tokens)
                with page.expect_response(lambda r: "/_ai/parse" in r.url):
                    page.locator("#ai-submit").click()
                p0 = p_reqs[-1]
                assert (
                    p0["method"] == "POST"
                    and p0["body"].get("model") == "model-b"
                    and not p0["has_key"]
                )
                page.locator("#ai-close").click()
                page.locator("#ai-dialog").wait_for(state="hidden")

                page2 = ctx.new_page()
                watch_page(page2)
                goto_clean(page2, url)
                page2.locator("#btn-ai-parse").click()
                page2.wait_for_function(
                    "() => document.querySelector('#ai-parse-model')?.value === 'model-a'"
                )
                assert_no_secret(page, ctx, tokens)
                assert_no_secret(page2, ctx, tokens)

                goto_clean(page2, url)
                open_settings(page2)
                page2.wait_for_function(
                    "() => document.querySelector('#ai-provider')?.value === 'openai'"
                )
                assert page2.locator("#ai-key").input_value() == "", (
                    "#ai-key must stay blank on page2"
                )
                n0 = len(m_reqs)
                page2.select_option("#ai-provider", "custom")
                page2.fill("#ai-base-url", "https://gateway.example.com/v1")
                page2.fill("#ai-key", key2)
                page2.locator("#ai-key").blur()
                page2.wait_for_timeout(400)
                assert not page2.locator("#ai-list-consent").is_checked() and len(m_reqs) == n0, (
                    "custom queried without consent"
                )
                with page2.expect_response(lambda r: "/_ai/models" in r.url):
                    page2.locator("#ai-list-consent").check()
                mc = m_reqs[-1]
                assert (
                    mc["body"].get("provider") == "custom"
                    and "https://gateway.example.com/v1" in json.dumps(mc["body"])
                    and mc["auth_ok"]
                    and not mc["has_key"]
                    and not mc["has_paper"]
                )
                page2.fill("#ai-base-url", "https://other.example.net/v1")
                page2.locator("#ai-base-url").blur()
                page2.wait_for_function(
                    "() => !document.querySelector('#ai-key')?.value && !document.querySelector('#ai-list-consent')?.checked"
                )

                close_settings(page2)
                goto_clean(page2, url)
                open_settings(page2)
                page2.wait_for_function(
                    "() => document.querySelector('#ai-provider')?.value === 'openai'"
                )
                page2.locator("#ai-settings-clear").wait_for(state="visible")
                assert page2.locator("#ai-key").input_value() == "", (
                    "#ai-key must stay blank before clear"
                )
                page2.locator("#ai-settings-clear").click()
                page2.wait_for_function(
                    "() => (document.querySelector('#ai-settings-status')?.textContent || '').includes('已清除')"
                )
                assert not dialogs, "unexpected dialog on single-config clear"
                close_settings(page2)
                goto_clean(page2, url)
                page2.locator("#btn-ai-parse").click()
                page2.locator("#ai-submit").wait_for(state="visible")
                page2.wait_for_function(
                    "() => document.querySelector('#ai-submit')?.disabled === true"
                )
                page2.locator("#ai-close").click()
                page2.locator("#ai-dialog").wait_for(state="hidden")

                # Manual model quick-save and cross-tab clear
                goto_clean(page, url)
                open_settings(page)
                page.select_option("#ai-provider", "gemini")
                page.locator("#ai-model").wait_for(state="visible")
                page.fill("#ai-key", key2)
                page.fill("#ai-model", "manual-model")
                page.wait_for_function(
                    "() => !document.querySelector('#ai-settings-save')?.disabled"
                )
                page.locator("#ai-settings-save").click()
                page.locator("#ai-settings-page").wait_for(state="hidden")
                page.locator("#btn-ai-parse").click()
                page.wait_for_function(
                    "() => document.querySelector('#ai-parse-model')?.value === 'manual-model' && !document.querySelector('#ai-submit')?.disabled"
                )
                page.locator("#ai-close").click()
                page.locator("#ai-dialog").wait_for(state="hidden")

                goto_clean(page2, url)
                page2.locator("#btn-ai-parse").click()
                page2.wait_for_function(
                    "() => document.querySelector('#ai-parse-model')?.value === 'manual-model'"
                )
                page2.locator("#ai-close").click()
                page2.locator("#ai-dialog").wait_for(state="hidden")

                open_settings(page2)
                page2.wait_for_function(
                    "() => document.querySelector('#ai-provider')?.value === 'gemini'"
                )
                page2.locator("#ai-settings-clear").wait_for(state="visible")
                page2.locator("#ai-settings-clear").click()
                page2.wait_for_function(
                    "() => (document.querySelector('#ai-settings-status')?.textContent || '').includes('已清除')"
                )
                assert not dialogs, "unexpected dialog on manual single-config clear"
                close_settings(page2)
                goto_clean(page2, url)
                page2.locator("#btn-ai-parse").click()
                page2.locator("#ai-submit").wait_for(state="visible")
                page2.wait_for_function(
                    "() => document.querySelector('#ai-submit')?.disabled === true"
                )

                open_settings(page)
                page.wait_for_function(
                    "() => document.querySelector('#ai-settings-save')?.disabled === true"
                )
                assert page.locator("#ai-key").input_value() == "", (
                    "#ai-key must stay blank after cross-tab clear"
                )
                close_settings(page)
                goto_clean(page, url)
                page.locator("#btn-ai-parse").click()
                page.locator("#ai-submit").wait_for(state="visible")
                page.wait_for_function(
                    "() => document.querySelector('#ai-submit')?.disabled === true"
                )

                assert_no_secret(page, ctx, tokens)
                assert_no_secret(page2, ctx, tokens)
                assert not leak_errs, leak_errs
                assert all(not r["has_key"] and not r["has_paper"] for r in m_reqs), (
                    "secret or paper sent to /_ai/models"
                )
                assert all(not r["has_key"] for r in p_reqs), "secret sent to /_ai/parse"
                assert not [
                    u
                    for u in ext_reqs
                    if any(h in u for h in ("example.", "openai", "google", "aliyun"))
                ], "external AI request attempted"
            finally:
                browser.close()
    except Exception as exc:
        msg = str(exc)
        if any(t in msg for t in tokens):
            for t in tokens:
                msg = msg.replace(t, "[REDACTED]")
            raise RuntimeError(msg) from None
        raise
    print(f"PASS models-ui (models={len(m_reqs)}, parse={len(p_reqs)})")


if __name__ == "__main__":
    main()
