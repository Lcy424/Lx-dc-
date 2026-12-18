"""Browser E2E tests for local AI reading review, persistence, conflicts, and retry."""

import argparse
import re
import secrets
from io import BytesIO
from pathlib import Path
from threading import Event
from unittest.mock import patch

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas

from backend import ai_client, reading_drafts
from scripts.check_ai_browser import configure
from scripts.check_browser import local_server

PAPER1_TITLE = "Synthetic reading review study"
PAPER2_TITLE = "Light response of a model sensor"
ROWS = [
    "We measured a perovskite thin film on a glass substrate.",
    "The sample was examined at room temperature.",
    "The observed voltage was 3.6 mV.",
    "However, calibration was limited by thermal drift.",
]
TEN_P1_ROWS = [
    "Optical absorption was recorded across the visible band.",
    "Film thickness was controlled by spin coating speed.",
    "Surface roughness remained below two nanometers.",
    "Annealing was carried out in dry nitrogen gas.",
    "Reference baselines were collected before each run.",
]
TEN_P2_ROWS = [
    "Photocurrent rose linearly with illumination intensity.",
    "Response time stayed under twelve milliseconds.",
    "Dark current remained stable after repeated cycles.",
    "Second page target sentence confirms steady thermal stability.",
    "Remaining drift was attributed to ambient humidity.",
]
POINT_OK = "测量玻璃衬底上的钙钛矿薄膜。"
POINT_BAD_UNIT = "实测电压为 3.6 V。"
EDITED_SUMMARY = "实测电压为 3.6 mV，已对照原文核对。"
REVISED_OK = "在室温条件下测量玻璃衬底上的钙钛矿薄膜。"


def reading_sample():
    buf = BytesIO()
    pdf = Canvas(buf, invariant=1)
    pdf.setTitle(PAPER1_TITLE)
    for idx, line in enumerate(ROWS):
        pdf.drawString(36, 740 - idx * 28, line)
    pdf.showPage()
    pdf.drawString(36, 740, "Second page synthetic appendix.")
    pdf.save()
    return {"name": "reading_review.pdf", "mimeType": "application/pdf", "buffer": buf.getvalue()}


def ten_items_sample():
    buf = BytesIO()
    pdf = Canvas(buf, invariant=1)
    pdf.setTitle("Ten-item reading stability study")
    for idx, line in enumerate(TEN_P1_ROWS):
        pdf.drawString(36, 740 - idx * 32, line)
    pdf.showPage()
    for idx, line in enumerate(TEN_P2_ROWS):
        pdf.drawString(36, 740 - idx * 32, line)
    pdf.save()
    return {"name": "ten_items.pdf", "mimeType": "application/pdf", "buffer": buf.getvalue()}


def check_layout(page, shots, name):
    assert page.evaluate("""() => {
        const docOk = document.documentElement.scrollWidth <= innerWidth + 1;
        const panel = document.getElementById('reading-panel');
        const panelOk = !panel || panel.hidden || (
            panel.getBoundingClientRect().right <= innerWidth + 1 &&
            panel.scrollWidth <= panel.clientWidth + 1
        );
        const dialog = document.getElementById('ai-dialog');
        const body = dialog && dialog.querySelector('.ai-dialog-body');
        const dialogOk = !dialog || !dialog.open || (
            dialog.getBoundingClientRect().right <= innerWidth + 1 &&
            (!body || body.scrollWidth <= body.clientWidth + 1)
        );
        return docOk && panelOk && dialogOk;
    }"""), f"layout overflow at {name}"
    if shots:
        page.screenshot(path=shots / f"{name}.png", animations="disabled")


def _attach_observers(page, url, key, errors, requests):
    page.set_default_timeout(7000)
    page.on(
        "pageerror",
        lambda err: errors.append("key in pageerror" if key in str(err) else str(err)),
    )
    page.on("console", lambda msg: errors.append("key logged") if key in msg.text else None)

    def observe(request):
        if not request.url.startswith((url + "/", "blob:", "data:")):
            errors.append(f"external request: {request.url}")
        if key in request.url or (
            request.post_data_buffer and key.encode() in request.post_data_buffer
        ):
            errors.append("key in URL or body")
        if "/_ai/" in request.url:
            endpoint = request.url.split("/_ai/")[-1].split("?")[0]
            requests.append(endpoint)
            if endpoint not in {"parse", "models"} and "authorization" in request.headers:
                errors.append(f"unexpected authorization: {endpoint}")
        elif "authorization" in request.headers:
            errors.append("unexpected authorization")

    page.on("request", observe)


def _open_reading_dialog(page, url, key):
    errors, requests = [], []
    _attach_observers(page, url, key, errors, requests)
    page.goto(url, wait_until="networkidle")
    page.locator("#pdf-file-input").set_input_files(reading_sample())
    expect(page.locator("#active-paper-title")).to_have_text(PAPER1_TITLE)
    page.locator("#btn-ai-parse").click()
    expect(page.locator("#ai-dialog")).to_be_visible()
    configure(page, key, "reading-model")
    page.locator("#ai-purpose label").filter(has_text="文献研读").click()
    page.locator("#ai-profile").select_option("science")
    page.locator("#ai-start-page").fill("1")
    page.locator("#ai-end-page").fill("1")
    return errors, requests


def _make_reading_model(key, calls, *, entered=None, release=None, finished=None):
    def model(provider, name, credential, lines, *, preferences=None, purpose="science", **_kw):
        assert provider == "gemini"
        assert credential == key
        assert purpose in {"science", "humanities"}
        calls.append((name, purpose))
        if entered:
            entered.set()
        if release:
            assert release.wait(timeout=8), "timed out waiting for release"
        try:
            return {
                "items": [
                    {"kind": "method", "page": 1, "first": 1, "last": 1, "point": POINT_OK},
                    {"kind": "claim", "page": 1, "first": 3, "last": 3, "point": POINT_BAD_UNIT},
                ],
                "usage": {"total_tokens": 180},
            }
        finally:
            if finished:
                finished.set()

    return model


def _select_paper(page, title):
    loc = page.locator
    item = page.get_by_role("listitem").filter(has_text=title)
    toggle = loc("#btn-toggle-sidebar")
    if toggle.is_visible() and toggle.get_attribute("aria-expanded") != "true":
        toggle.click()
    item.click()
    expect(loc("#active-paper-title")).to_have_text(title)


def _ensure_reading_panel(page):
    loc = page.locator
    if not loc("#reading-panel").is_visible():
        loc("#reader-reading-tab").click()
    expect(loc("#reading-panel")).to_be_visible()


def _click_more_action(card, action):
    more = card.locator(".rr-more")
    if more.get_attribute("aria-expanded") != "true":
        more.click()
    btn = card.locator(f'[data-action="{action}"]')
    expect(btn).to_be_visible()
    btn.click()


def scenario_main_reading_flow(page, url, shots):
    key, calls = secrets.token_hex(18), []
    with (
        patch.object(ai_client, "extract", _make_reading_model(key, calls)),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        errors, requests = _open_reading_dialog(page, url, key)
        loc = page.locator
        with page.expect_response("**/_ai/parse") as resp_info:
            loc("#ai-submit").click()
        assert resp_info.value.status == 202

        # Dialog auto-closes; PDF and right-rail #reading-panel are visible simultaneously.
        expect(loc("#ai-dialog")).not_to_be_visible()
        expect(loc("#reader-reading-tab")).to_have_attribute("aria-selected", "true")
        expect(loc("#reading-panel")).to_be_visible()
        cards = loc("#reading-list .rr-card")
        expect(cards).to_have_count(2)
        expect(loc("#reading-counts")).to_have_text("已核验 0 · 待核验 2")

        card_ok = cards.nth(0)
        card_need_edit = cards.nth(1)
        expect(card_ok).to_have_attribute("data-status", "pending_review")
        expect(card_ok.locator(".rr-summary")).to_have_text(POINT_OK)
        expect(card_need_edit).to_have_attribute("data-status", "pending_review")
        expect(card_need_edit.locator(".rr-empty-hint")).to_be_visible()
        expect(card_need_edit.locator(".rr-summary")).to_have_count(0)
        expect(card_need_edit.locator('[data-action="verify"]')).to_be_disabled()
        check_layout(page, shots, "reading_initial")

        # Locate original page keeps right rail open.
        card_ok.locator('[data-action="locate"]').click()
        expect(loc(".pdf-sentence").first).to_be_visible()
        expect(loc("#reading-panel")).to_be_visible()
        check_layout(page, shots, "reading_locate")

        # Inspect read-only original quote.
        quote_details = card_ok.locator("details.rr-quote-details")
        if not quote_details.evaluate("el => el.open"):
            quote_details.locator("summary").click()
        expect(quote_details.locator("blockquote")).to_have_text(ROWS[0])

        # Edit and cancel does not send update or mutate summary.
        updates_before = requests.count("reading/update")
        card_ok.locator('[data-action="edit"]').click()
        card_ok.locator("textarea.rr-textarea").fill("临时草稿，准备取消")
        card_ok.locator('[data-action="cancel"]').click()
        expect(card_ok.locator(".rr-summary")).to_have_text(POINT_OK)
        assert requests.count("reading/update") == updates_before

        # Edit and save on item that needed manual summary; stays pending_review, enables verify.
        card_need_edit.locator('[data-action="edit"]').click()
        card_need_edit.locator("textarea.rr-textarea").fill(EDITED_SUMMARY)
        check_layout(page, shots, "reading_edit")
        card_need_edit.locator('[data-action="save"]').click()
        expect(card_need_edit.locator(".rr-summary")).to_have_text(EDITED_SUMMARY)
        expect(card_need_edit.locator(".rr-badge-edited")).to_have_text("已修改")
        expect(card_need_edit).to_have_attribute("data-status", "pending_review")
        expect(card_need_edit.locator('[data-action="verify"]')).to_be_enabled()

        # Verify item 1 -> green verified state.
        card_ok.locator('[data-action="verify"]').click()
        expect(card_ok).to_have_attribute("data-status", "verified")
        expect(card_ok.locator(".rr-badge-verified")).to_have_text("已核验")
        expect(loc("#reading-counts")).to_have_text("已核验 1 · 待核验 1")
        check_layout(page, shots, "reading_verified")

        # Editing a verified item reverts it to pending_review.
        card_ok.locator('[data-action="edit"]').click()
        card_ok.locator("textarea.rr-textarea").fill(REVISED_OK)
        card_ok.locator('[data-action="save"]').click()
        expect(card_ok).to_have_attribute("data-status", "pending_review")
        expect(card_ok.locator(".rr-summary")).to_have_text(REVISED_OK)
        # Reset restores original AI point and clears manual edit.
        _click_more_action(card_ok, "reset")
        expect(card_ok.locator(".rr-summary")).to_have_text(POINT_OK)
        expect(card_ok.locator(".rr-badge-edited")).to_have_count(0)
        expect(card_ok).to_have_attribute("data-status", "pending_review")

        # Verify item 1 again, then reject and reopen item 2.
        card_ok.locator('[data-action="verify"]').click()
        expect(card_ok).to_have_attribute("data-status", "verified")
        _click_more_action(card_need_edit, "reject")
        expect(card_need_edit).to_have_attribute("data-status", "rejected")
        expect(card_need_edit.locator(".rr-rejected-hint")).to_be_visible()
        expect(card_need_edit.locator('[data-action="edit"]')).to_have_count(0)
        card_need_edit.locator('[data-action="reopen"]').click()
        expect(card_need_edit).to_have_attribute("data-status", "pending_review")

        # Reload preserves local state.
        page.reload(wait_until="networkidle")
        expect(loc("#active-paper-title")).to_have_text(PAPER1_TITLE)
        _ensure_reading_panel(page)
        expect(cards).to_have_count(2)
        expect(cards.nth(0)).to_have_attribute("data-status", "verified")
        expect(cards.nth(1).locator(".rr-summary")).to_have_text(EDITED_SUMMARY)

        # Switch paper isolation and switch back.
        _select_paper(page, PAPER2_TITLE)
        _ensure_reading_panel(page)
        expect(cards).to_have_count(0)
        expect(loc("#reading-list .rr-empty")).to_be_visible()

        _select_paper(page, PAPER1_TITLE)
        _ensure_reading_panel(page)
        expect(cards).to_have_count(2)
        expect(cards.nth(1).locator(".rr-summary")).to_have_text(EDITED_SUMMARY)

        # No automatic group addition; manual add brings saved edited text.
        loc("#btn-group-library").click()
        expect(loc("#group-welcome")).to_be_visible()
        loc("#group-create").click()
        loc('#group-project-form [name="name"]').fill("钙钛矿研读核验")
        loc("#group-project-save").click()
        expect(loc("#group-name")).to_have_text("钙钛矿研读核验")
        loc("#group-back").click()
        _ensure_reading_panel(page)
        _click_more_action(cards.nth(1), "add-group")
        expect(loc("#entry-why")).to_have_value(EDITED_SUMMARY)
        expect(loc("#entry-excerpt")).to_have_value(ROWS[2])
        loc("#entry-save").click()
        expect(loc(".group-reading-row")).to_have_count(1)
        expect(loc(".group-reading-row").first).to_contain_text(EDITED_SUMMARY)
        loc("#group-back").click()

        # Reopen AI parse dialog -> usage record available, no extra model calls.
        loc("#btn-ai-parse").click()
        expect(loc("#ai-dialog")).to_be_visible()
        expect(loc("#ai-download-usage")).to_be_visible()
        with page.expect_download() as dl_info:
            loc("#ai-download-usage").click()
        usage_text = dl_info.value.path().read_text(encoding="utf-8-sig")
        assert "180" in usage_text and key not in usage_text
        loc("#ai-close").click()

        assert len(calls) == 1, f"expected 1 model call, got {len(calls)}"
        assert "reading/read" in requests and "reading/update" in requests
        assert key not in page.evaluate(
            "() => JSON.stringify([localStorage,sessionStorage,location.href,document.cookie])"
        )
        assert not errors, errors


def scenario_background_complete_tab_reopen(browser, viewport, url, shots):
    key, calls = secrets.token_hex(18), []
    entered, release, finished = Event(), Event(), Event()
    model = _make_reading_model(key, calls, entered=entered, release=release, finished=finished)
    with (
        patch.object(ai_client, "extract", model),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        page1 = browser.new_page(viewport=viewport)
        errors, requests = [], []
        try:
            errors, requests = _open_reading_dialog(page1, url, key)
            with page1.expect_response("**/_ai/parse") as resp_info:
                page1.locator("#ai-submit").click()
            assert resp_info.value.status == 202
            assert entered.wait(timeout=5)
            page1.locator("#ai-cancel-btn").click()
            expect(page1.locator("#ai-dialog")).not_to_be_visible()
            page1.close()
        finally:
            release.set()
            if not page1.is_closed():
                page1.close()
        assert finished.wait(timeout=5)

        page2 = browser.new_page(viewport=viewport)
        try:
            _attach_observers(page2, url, key, errors, requests)
            page2.goto(url, wait_until="networkidle")
            if page2.locator("#active-paper-title").inner_text().strip() != PAPER1_TITLE:
                page2.get_by_role("listitem").filter(has_text=PAPER1_TITLE).click()
                expect(page2.locator("#active-paper-title")).to_have_text(PAPER1_TITLE)
            _ensure_reading_panel(page2)
            expect(page2.locator("#reading-list .rr-card")).to_have_count(2)
            expect(page2.locator("#reading-list .rr-card").first).to_have_attribute(
                "data-status", "pending_review"
            )
            check_layout(page2, shots, "bg_tab_reopen")
            assert len(calls) == 1, f"expected 1 model call, got {len(calls)}"
            assert not errors, errors
        finally:
            page2.close()


def scenario_conflict_409_preserves_draft(page, url, shots):
    key, calls = secrets.token_hex(18), []
    with (
        patch.object(ai_client, "extract", _make_reading_model(key, calls)),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        errors, _requests = _open_reading_dialog(page, url, key)
        loc = page.locator
        loc("#ai-submit").click()
        expect(loc("#reading-list .rr-card")).to_have_count(2)

        card = loc("#reading-list .rr-card").first
        note_id = card.get_attribute("data-note-id")
        assert note_id
        card.locator('[data-action="edit"]').click()
        draft_text = "冲突时必须保留的手稿内容"
        card.locator("textarea.rr-textarea").fill(draft_text)

        # Advance server revision out-of-band to trigger a genuine 409 conflict.
        with page.expect_response("**/_ai/reading/read") as read_ev:
            page.reload(wait_until="networkidle")
        paper_id = read_ev.value.json()["paper_id"]
        _ensure_reading_panel(page)
        card = loc("#reading-list .rr-card").first
        card.locator('[data-action="edit"]').click()
        card.locator("textarea.rr-textarea").fill(draft_text)
        read_resp = page.request.post(
            f"{url}/_ai/reading/read",
            data={"paper_id": paper_id},
            headers={"Origin": url},
        )
        assert read_resp.ok
        snap = read_resp.json()
        upd_resp = page.request.post(
            f"{url}/_ai/reading/update",
            data={
                "paper_id": paper_id,
                "revision": snap["revision"],
                "id": note_id,
                "action": "verify",
            },
            headers={"Origin": url},
        )
        assert upd_resp.ok

        card.locator('[data-action="save"]').click()
        expect(loc("#reading-error-banner.is-conflict")).to_be_visible()
        expect(card.locator("textarea.rr-textarea")).to_have_value(draft_text)
        check_layout(page, shots, "conflict_409")

        # Refresh updates revision while keeping the draft; saving now succeeds.
        loc('[data-action="refresh-conflict"]').click()
        expect(loc("#reading-error-banner")).to_have_count(0)
        expect(card.locator("textarea.rr-textarea")).to_have_value(draft_text)
        card.locator('[data-action="save"]').click()
        expect(card.locator(".rr-summary")).to_have_text(draft_text)
        assert len(calls) == 1
        assert not errors, errors


def scenario_dialog_retry_local_only(page, url, shots):
    key, calls = secrets.token_hex(18), []
    real_record = reading_drafts.record
    failed_once = []

    def flaky_record(*args, **kwargs):
        if not failed_once:
            failed_once.append(True)
            raise ValueError("模拟本机研读保存失败，请点击重试。")
        return real_record(*args, **kwargs)

    with (
        patch.object(ai_client, "extract", _make_reading_model(key, calls)),
        patch.object(ai_client, "list_models", return_value=[]),
        patch.object(reading_drafts, "record", flaky_record),
    ):
        errors, requests = _open_reading_dialog(page, url, key)
        loc = page.locator
        loc("#ai-submit").click()
        expect(loc("#ai-dialog")).to_be_visible()
        expect(loc("#ai-dialog")).to_contain_text("模拟本机研读保存失败")
        retry_btn = loc("#ai-dialog").get_by_role("button", name=re.compile(r"重试"))
        expect(retry_btn).to_be_visible()
        check_layout(page, shots, "dialog_retry_local")

        with page.expect_response("**/_ai/reading/retry") as retry_resp:
            retry_btn.click()
        assert retry_resp.value.ok
        expect(loc("#ai-dialog")).not_to_be_visible()
        expect(loc("#reading-panel")).to_be_visible()
        expect(loc("#reading-list .rr-card")).to_have_count(2)
        assert len(calls) == 1, f"retry must not call model again: {len(calls)}"
        assert requests.count("parse") == 1 and requests.count("reading/retry") == 1
        assert not errors, errors


def _make_ten_items_model(key, calls):
    items = [
        {
            "kind": "question",
            "page": 1,
            "first": 1,
            "last": 1,
            "point": "在可见光波段记录了光吸收光谱。",
        },
        {"kind": "method", "page": 1, "first": 2, "last": 2, "point": "通过旋涂转速控制薄膜厚度。"},
        {
            "kind": "material",
            "page": 1,
            "first": 3,
            "last": 3,
            "point": "表面粗糙度保持在两纳米以下。",
        },
        {
            "kind": "method",
            "page": 1,
            "first": 4,
            "last": 4,
            "point": "在干燥氮气环境中进行退火处理。",
        },
        {
            "kind": "material",
            "page": 1,
            "first": 5,
            "last": 5,
            "point": "每次测试前均采集参考基线。",
        },
        {
            "kind": "claim",
            "page": 2,
            "first": 1,
            "last": 1,
            "point": "光电流随光照强度呈线性上升。",
        },
        {
            "kind": "material",
            "page": 2,
            "first": 2,
            "last": 2,
            "point": "响应时间保持在十二毫秒以内。",
        },
        {"kind": "claim", "page": 2, "first": 3, "last": 3, "point": "多次循环后暗电流保持稳定。"},
        {
            "kind": "claim",
            "page": 2,
            "first": 4,
            "last": 4,
            "point": "第二页目标句证实了稳定的热稳定性。",
        },
        {
            "kind": "limit",
            "page": 2,
            "first": 5,
            "last": 5,
            "point": "剩余漂移归因于环境湿度影响。",
        },
    ]

    def model(provider, name, credential, lines, *, preferences=None, purpose="science", **_kw):
        assert provider == "gemini"
        assert credential == key
        assert purpose == "science"
        calls.append((name, purpose))
        return {"items": items, "usage": {"total_tokens": 420}}

    return model


def _assert_card_in_view(page, card_index, stage):
    info = page.evaluate(
        """(idx) => {
            const panel = document.getElementById('reading-panel');
            const cards = document.querySelectorAll('#reading-list .rr-card');
            const card = cards[idx];
            if (!panel || !card) return { ok: false, reason: 'missing' };
            const pr = panel.getBoundingClientRect();
            const cr = card.getBoundingClientRect();
            const topVis = cr.top < pr.bottom - 10 && cr.bottom > pr.top + 10;
            const winVis = cr.top < window.innerHeight - 10 && cr.bottom > 10;
            const firstTop = cards[0].getBoundingClientRect().top;
            return {
                ok: topVis && winVis,
                scrollTop: panel.scrollTop,
                cardTop: cr.top,
                cardBottom: cr.bottom,
                panelTop: pr.top,
                panelBottom: pr.bottom,
                firstTop,
            };
        }""",
        card_index,
    )
    assert info["ok"], f"{stage}: card {card_index + 1} not in view: {info}"
    assert info["firstTop"] < info["panelTop"] - 20, f"{stage}: jumped back to item 1: {info}"


def scenario_ten_items_scroll_and_direct_group(page, url, shots):
    key, calls = secrets.token_hex(18), []
    with (
        patch.object(ai_client, "extract", _make_ten_items_model(key, calls)),
        patch.object(ai_client, "list_models", return_value=[]),
    ):
        errors, requests = [], []
        _attach_observers(page, url, key, errors, requests)
        loc = page.locator
        page.goto(url, wait_until="networkidle")
        loc("#pdf-file-input").set_input_files(ten_items_sample())
        expect(loc("#active-paper-title")).to_have_text("Ten-item reading stability study")
        loc("#btn-ai-parse").click()
        expect(loc("#ai-dialog")).to_be_visible()
        configure(page, key, "reading-ten-model")
        loc("#ai-purpose label").filter(has_text="文献研读").click()
        loc("#ai-profile").select_option("science")
        loc("#ai-start-page").fill("1")
        loc("#ai-end-page").fill("2")
        with page.expect_response("**/_ai/parse") as resp_info:
            loc("#ai-submit").click()
        assert resp_info.value.status == 202

        expect(loc("#ai-dialog")).not_to_be_visible()
        expect(loc("#reading-panel")).to_be_visible()
        cards = loc("#reading-list .rr-card")
        expect(cards).to_have_count(10)

        # Scroll to 9th item (index 8, page 2 line 4), edit, save, and verify without jumping back.
        card9 = cards.nth(8)
        card9.scroll_into_view_if_needed()
        edited_9 = "第 9 条人工核对：第二页目标句确认热稳定性良好。"
        card9.locator('[data-action="edit"]').click()
        card9.locator("textarea.rr-textarea").fill(edited_9)
        card9.locator('[data-action="save"]').click()
        expect(card9.locator(".rr-summary")).to_have_text(edited_9)
        expect(card9).to_have_attribute("data-status", "pending_review")
        _assert_card_in_view(page, 8, "after_save_item9")

        card9.locator('[data-action="verify"]').click()
        expect(card9).to_have_attribute("data-status", "verified")
        expect(card9.locator(".rr-badge-verified")).to_have_text("已核验")
        _assert_card_in_view(page, 8, "after_verify_item9")

        # Click 9th item's page link -> PDF jumps to page 2 sentence, right rail stays on item 9.
        card9.locator('[data-action="locate"]').click()
        expect(loc("#page-select")).to_have_value("2")
        expect(loc(".pdf-sentence").first).to_be_visible()
        expect(loc("#reading-panel")).to_be_visible()
        _assert_card_in_view(page, 8, "after_locate_item9")
        check_layout(page, shots, "ten_items_verified_locate")

        # Directly click "加入课题" when no group exists -> create group -> verify carry-over, not auto-saved.
        _click_more_action(card9, "add-group")
        expect(loc("#group-project-form")).to_be_visible()
        loc('#group-project-form [name="name"]').fill("十条研读直达课题")
        loc("#group-project-save").click()
        expect(loc("#entry-why")).to_be_visible()
        expect(loc("#entry-why")).to_have_value(edited_9)
        expect(loc("#entry-excerpt")).to_have_value(TEN_P2_ROWS[3])
        expect(loc("#entry-save")).to_be_visible()
        expect(loc(".group-reading-row")).to_have_count(0)

        assert len(calls) == 1, f"expected 1 model call, got {len(calls)}"
        assert not errors, errors


DESKTOP_SCENARIOS = [
    ("main_reading_flow", scenario_main_reading_flow),
    ("ten_items_scroll_and_direct_group", scenario_ten_items_scroll_and_direct_group),
    ("conflict_409_preserves_draft", scenario_conflict_409_preserves_draft),
    ("dialog_retry_local_only", scenario_dialog_retry_local_only),
]

NARROW_SCENARIOS = [
    ("main_reading_flow", scenario_main_reading_flow),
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
                            "background_complete_tab_reopen",
                            label,
                            failures,
                            scenario_background_complete_tab_reopen,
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
