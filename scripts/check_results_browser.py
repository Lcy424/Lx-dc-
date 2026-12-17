"""End-to-end browser acceptance for shared experiment results and offline v3 handover."""

import argparse
import csv
import io
import json
import secrets
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright
from reportlab.pdfgen.canvas import Canvas

from scripts.check_browser import local_server
from scripts.check_group_browser import download, preview, screenshot

TITLE = "Synthetic dual-axis photoluminescence study"
QUOTE = "Figure 2. Simulated detector response at 23 C under pulsed excitation."
PRIVATE_NOTE = "PRIVATE_INTERNAL_NOTE_DO_NOT_SHARE_9918"
SECRET_COL = "secret_unselected_col"
LESSON = "低温漂移导致基线抬升 <b>需预热</b>"
NEXT_STEP = "补测 300 K 对照并复核暗电流。"
NEXT_STEP_DRAFT = "临时草稿，改动后应使旧确认失效。"


def _synthetic_pdf() -> bytes:
    buf = io.BytesIO()
    pdf = Canvas(buf, invariant=1)
    pdf.setTitle(TITLE)
    pdf.setAuthor("QA Synthetic")
    pdf.drawString(40, 720, "Figure 2. Simulated dual-axis benchmark")
    pdf.drawString(40, 690, QUOTE)
    pdf.save()
    return buf.getvalue()


def _post_local_json(api, url: str, path: str, payload: dict):
    resp = api.post(
        url + path,
        headers={"Origin": url, "Content-Type": "application/json"},
        data=json.dumps(payload),
    )
    assert resp.ok, f"POST {path} failed: {resp.status} {resp.text()}"
    return resp.json()


def seed_workbench(page, url: str) -> dict:
    """Prepare mock paper, verified parameter, plan, archived run, dual-Y/log plots, report, and group."""
    api = page.request
    pdf_bytes = _synthetic_pdf()

    # 1. Upload synthetic paper
    paper_resp = api.post(
        f"{url}/api/papers",
        multipart={
            "file": {
                "name": "synthetic_results.pdf",
                "mimeType": "application/pdf",
                "buffer": pdf_bytes,
            }
        },
    )
    assert paper_resp.ok, f"Upload paper failed: {paper_resp.status} {paper_resp.text()}"
    paper = paper_resp.json()
    paper_id = paper["paper_id"]

    # 2. Add and verify a parameter
    param_resp = api.post(
        f"{url}/api/papers/{paper_id}/parameters",
        data={
            "display_name": "样品温度",
            "value_text": "23",
            "unit": "C",
            "page": 1,
            "quote": QUOTE,
        },
    )
    assert param_resp.ok, f"Create parameter failed: {param_resp.status} {param_resp.text()}"
    param = param_resp.json()
    param_id = param["parameter_id"]

    verify_resp = api.patch(
        f"{url}/api/parameters/{param_id}",
        data={"verification_status": "verified"},
    )
    assert verify_resp.ok, f"Verify parameter failed: {verify_resp.status} {verify_resp.text()}"

    # 3. Save a pre-archive reproduction plan (run_id == "")
    plan_draft = {
        "target": "Figure 2",
        "page": 1,
        "selected": [param_id],
        "objective": "复现双轴对数模拟响应曲线",
        "apparatus": "模拟光电探测器 + 温控台",
        "control": "暗场零点对照",
        "repeats": "3 次独立采样",
        "criterion": "对数斜率偏差 < 5%",
        "actual": {param_id: "296.15 K (计划)"},
        "extra": "建档前计划说明",
    }
    _post_local_json(
        api,
        url,
        "/_reviews/reproduction/save",
        {"paper_id": paper_id, "run_id": "", "draft": plan_draft, "revision": ""},
    )

    # 4. Create a reference run (for Plot 1) and the main archived run (with a private note that must never leak)
    ref_run_resp = api.post(
        f"{url}/api/runs",
        data={
            "paper_id": paper_id,
            "target_figure": "Figure 2 ref",
            "source_page": 1,
            "parameters": [param_id],
            "data_origin": "simulated",
            "notes": PRIVATE_NOTE,
        },
    )
    assert ref_run_resp.ok, f"Create ref run failed: {ref_run_resp.status} {ref_run_resp.text()}"
    ref_run_id = ref_run_resp.json()["experiment_id"]

    run_resp = api.post(
        f"{url}/api/runs",
        data={
            "paper_id": paper_id,
            "target_figure": "Figure 2",
            "source_page": 1,
            "parameters": [param_id],
            "data_origin": "simulated",
            "notes": PRIVATE_NOTE,
        },
    )
    assert run_resp.ok, f"Create run failed: {run_resp.status} {run_resp.text()}"
    run = run_resp.json()
    run_id = run["experiment_id"]

    # 5. Create Plot 1 on ref_run_id (reference curve on X=[1, 10, 100, 1000] + unselected secret column)
    csv_ref = (
        f"time_s,ref_temp,{SECRET_COL},data_origin\n"
        "1,-2.5,99901,simulated\n"
        "10,0.5,99902,simulated\n"
        "100,6.0,99903,simulated\n"
        "1000,14.5,99904,simulated\n"
    ).encode()
    p1_resp = api.post(
        f"{url}/api/runs/{ref_run_id}/plots",
        multipart={
            "x": "time_s",
            "y": "ref_temp",
            "file": {"name": "ref.csv", "mimeType": "text/csv", "buffer": csv_ref},
        },
    )
    assert p1_resp.ok, f"Create plot 1 failed: {p1_resp.status} {p1_resp.text()}"
    plot1 = p1_resp.json()
    plot1_id = plot1["plot_id"]

    # 6. Create Plot 2: dual-Y, log X + log left Y + linear right Y, different X sampling [2, 20, 200]
    #    combined with Saved reference to Plot 1 (X=[1, 10, 100, 1000]) + unselected secret column
    csv_dual = (
        f"time_s,pl_signal,{SECRET_COL},data_origin\n"
        "2,0.01,88801,simulated\n"
        "20,1.25,88802,simulated\n"
        "200,150.0,88803,simulated\n"
    ).encode()
    chart_config = {
        "axes": {
            "x": {"title": "时间 (s)", "scale": "log"},
            "left": {"title": "归一化信号 (a.u.)", "scale": "log"},
            "right": {"title": "参考温度 (°C)", "scale": "linear"},
        },
        "series": [
            {"x": "time_s", "y": "pl_signal", "label": "模拟信号 A", "side": "left"},
            {"plot_id": plot1_id, "label": "参考温度 B", "side": "right"},
        ],
    }
    p2_resp = api.post(
        f"{url}/_charts/{run_id}",
        headers={"Origin": url},
        multipart={
            "config": json.dumps(chart_config),
            "file": {"name": "dual.csv", "mimeType": "text/csv", "buffer": csv_dual},
        },
    )
    assert p2_resp.ok, f"Create dual-Y plot failed: {p2_resp.status} {p2_resp.text()}"
    plot2 = p2_resp.json()
    plot2_id = plot2["plot_id"]

    # 7. Save single-run report with planned + actual values, comparison, limitations, conclusion
    run_draft = {
        **plan_draft,
        "planned": {param_id: "296.15 K (计划)"},
        "actual": {param_id: "296.40 K (实测)"},
        "comparison": "双轴对数曲线趋势一致，低频段存在轻微漂移。",
        "limitations": "仅使用模拟采样点，未含真实器件噪声。",
        "conclusion": "模拟复现通过，可作为课题基线交付。",
    }
    _post_local_json(
        api,
        url,
        "/_reviews/reproduction/save",
        {"paper_id": paper_id, "run_id": run_id, "draft": run_draft, "revision": ""},
    )

    # 8. Create a group project with a reading task linked to this paper
    project_id = secrets.token_hex(16)
    entry_id = secrets.token_hex(16)
    project = {
        "id": project_id,
        "name": "双轴模拟复现课题",
        "goal": "验证实验成果共享与离线 v3 交接",
        "lead": "张同学",
        "successor": "李同学",
        "note": "课题交接验收",
        "entries": [
            {
                "id": entry_id,
                "paper_id": paper_id,
                "page": 1,
                "excerpt": QUOTE,
                "kind": "method",
                "why": "核对 Figure 2 的温度条件与双轴曲线。",
                "caution": "注意区分计划与实测温度。",
                "next": "核对实验成果并导出交接包。",
                "owner": "张同学",
                "successor": "李同学",
                "origin": "manual",
                "checked": False,
                "accepted_at": "",
            }
        ],
    }
    _post_local_json(api, url, "/_groups/save", {"project": project, "revision": 0})

    return {
        "paper_id": paper_id,
        "paper_title": paper["title"],
        "param_id": param_id,
        "run_id": run_id,
        "plot1_id": plot1_id,
        "plot2_id": plot2_id,
        "project_id": project_id,
    }


def _assert_no_leaks(text: str, context: str):
    assert PRIVATE_NOTE not in text, f"Private note leaked in {context}"
    assert SECRET_COL not in text, f"Unselected column name leaked in {context}"
    for marker in ("99901", "88801", "88802", "88803"):
        assert marker not in text, f"Unselected column value {marker} leaked in {context}"


def _assert_zip_no_leaks(raw: bytes, context: str):
    with ZipFile(io.BytesIO(raw)) as zf:
        for name in zf.namelist():
            blob = zf.read(name)
            assert PRIVATE_NOTE.encode() not in blob, f"Private note leaked in {context}:{name}"
            assert SECRET_COL.encode() not in blob, f"Unselected col leaked in {context}:{name}"
            for marker in (b"99901", b"88801", b"88802", b"88803"):
                assert marker not in blob, f"Unselected value leaked in {context}:{name}"


def _export_package(
    page,
    *,
    select_results: bool,
    expected_count: int = 1,
    attach_pdf: bool = False,
    check_export_ux: bool = False,
    folder=None,
    snap=None,
) -> bytes:
    loc = page.locator
    loc("#group-export").click()
    expect(loc("#group-delivery")).to_be_visible()
    expect(loc("#group-attach")).not_to_be_checked()
    expect(loc("#group-export-results")).to_be_visible()
    expect(loc("#group-export-result-preview")).to_be_hidden()
    boxes = loc('#group-export-results-list input[name="export_result"]')
    expect(boxes).to_have_count(expected_count)
    for i in range(expected_count):
        expect(boxes.nth(i)).not_to_be_checked()
    expect(loc("#group-export-results-confirm-label")).to_be_hidden()
    expect(loc("#group-export-results-hint")).to_be_hidden()
    expect(loc("#group-export-scope")).to_contain_text("仅导出清单与记录")

    if select_results:
        boxes.first.check()
        expect(loc("#group-export-results-heading")).to_contain_text("已选 1")
        expect(loc("#group-export-results-hint")).to_be_visible()
        expect(loc("#group-export-results-hint")).to_contain_text("v3")
        expect(loc("#group-export-scope")).to_contain_text("实验成果")
        expect(loc("#group-export-scope")).not_to_contain_text("仅导出清单与记录")
        expect(loc("#group-export-results-confirm-label")).to_be_visible()
        expect(loc("#group-export-results-confirm")).to_have_attribute("required", "")
        expect(loc("#group-export-results-confirm")).not_to_be_checked()
        loc("#group-export-results-confirm").check()

        if check_export_ux and expected_count >= 2:
            # Inline per-item preview must show real content without losing draft selection/approval
            preview_btn = loc('.export-result-row [data-action="export-preview"]').first
            preview_btn.click()
            preview_box = loc("#group-export-result-preview")
            expect(preview_box).to_be_visible()
            expect(loc("#group-export-result-preview-title")).to_have_text("成果预览")
            expect(preview_box).to_contain_text("记录值")
            expect(preview_box).not_to_contain_text("实测取值")
            expect(preview_box).to_contain_text("296.15 K (计划)")
            expect(preview_box).to_contain_text("296.40 K (实测)")
            expect(preview_box).to_contain_text(LESSON)
            expect(preview_box).to_contain_text("模拟复现通过，可作为课题基线交付。")
            expect(preview_box.locator(".result-plot-svg svg")).to_be_visible()
            _assert_no_leaks(preview_box.inner_text(), "export-inline-preview")
            assert loc("#group-action").evaluate("e => e.scrollWidth <= e.clientWidth + 1"), (
                "Export dialog with inline preview overflows horizontally"
            )
            expect(boxes.first).to_be_checked()
            expect(loc("#group-export-results-confirm")).to_be_checked()
            if snap:
                screenshot(page, folder, snap)
            loc("#group-export-result-preview-close").click()
            expect(preview_box).to_be_hidden()

            # Changing selection after confirming must invalidate approval both on add and remove
            boxes.nth(1).check()
            expect(loc("#group-export-results-confirm")).not_to_be_checked()
            loc("#group-export-results-confirm").check()
            boxes.nth(1).uncheck()
            expect(loc("#group-export-results-confirm")).not_to_be_checked()
            loc("#group-export-results-confirm").check()
        elif snap:
            screenshot(page, folder, snap)
    if attach_pdf:
        loc("#group-attach").check()
        expect(loc("#group-rights")).to_have_attribute("required", "")
        loc("#group-rights").check()

    return download(page, "#group-download")


def exercise(left, right, url: str, target: str, folder: Path | None):
    errors = []
    for page, base in ((left, url), (right, target)):
        page.set_default_timeout(8000)
        page.on("pageerror", lambda err: errors.append(f"pageerror: {err}"))
        page.on(
            "request",
            lambda req, origin=base: (
                None
                if req.url.startswith((origin + "/", "blob:", "data:"))
                else errors.append(f"unexpected external request: {req.url}")
            ),
        )

    seed = seed_workbench(left, url)
    x, y = left.locator, right.locator

    # Open sender and receiver group libraries
    left.goto(url + "/#group=library", wait_until="networkidle")
    right.goto(target + "/#group=library", wait_until="networkidle")
    expect(x("#group-name")).to_have_text("双轴模拟复现课题")
    expect(y("#group-welcome")).to_be_visible()

    # 1. Switch to 实验成果 tab
    x("#group-tab-results").click()
    expect(x("#group-shared-view")).to_be_visible()
    expect(x("#shared-results-count")).to_contain_text("暂无共享实验成果")

    # 2. Open add-result dialog and verify default-unshared state
    x("#shared-result-add").click()
    expect(x("#result-add-form")).to_be_visible()
    expect(x("#result-choices-fields")).to_be_visible()

    # Select the archived run candidate (which has plan, report, and plots)
    run_idx = x("#result-choice-select option").evaluate_all(
        "(opts, rid) => opts.findIndex(o => o.textContent.includes(rid))",
        seed["run_id"],
    )
    assert run_idx >= 0, "Archived run candidate not found in #result-choice-select"
    x("#result-choice-select").select_option(str(run_idx))

    expect(x("#result-opt-plan")).not_to_be_checked()
    expect(x("#result-opt-report")).not_to_be_checked()
    plot_boxes = x('#result-opt-plots input[name="plot_id"]')
    expect(plot_boxes).to_have_count(1)
    expect(plot_boxes.first).not_to_be_checked()
    expect(x("#result-add-confirm")).to_be_disabled()
    expect(x("#result-add-submit")).to_be_disabled()

    # Negative check: generating preview with nothing selected must not enable confirm/submit
    x("#result-preview-btn").click()
    expect(x("#result-preview-box")).to_be_hidden()
    expect(x("#result-add-submit")).to_be_disabled()

    # 3. Check items one by one (plan + report + dual-Y/log plot + lesson + next step)
    x("#result-opt-plan").check()
    x("#result-opt-report").check()
    dual_box = x(f'#result-opt-plots input[value="{seed["plot2_id"]}"]')
    dual_box.check()
    x("#result-opt-lesson").fill(LESSON)
    x("#result-opt-next").fill(NEXT_STEP_DRAFT)

    # Generate preview and verify content + no leaks
    x("#result-preview-btn").click()
    expect(x("#result-preview-box")).to_be_visible()
    expect(x("#result-preview-box")).to_contain_text("296.15 K (计划)")
    expect(x("#result-preview-box")).to_contain_text("296.40 K (实测)")
    expect(x("#result-preview-box")).to_contain_text(LESSON)
    expect(x("#result-preview-box b")).to_have_count(0)
    _assert_no_leaks(x("#result-preview-box").inner_text(), "add-preview")
    screenshot(left, folder, "add-preview")

    # Confirm checkbox becomes enabled; checking it enables submit
    expect(x("#result-add-confirm")).to_be_enabled()
    x("#result-add-confirm").check()
    expect(x("#result-add-submit")).to_be_enabled()

    # Negative check: changing any option invalidates the previous preview & confirmation
    x("#result-opt-next").fill(NEXT_STEP)
    expect(x("#result-preview-box")).to_be_hidden()
    expect(x("#result-add-confirm")).not_to_be_checked()
    expect(x("#result-add-confirm")).to_be_disabled()
    expect(x("#result-add-submit")).to_be_disabled()

    # Re-generate preview, re-confirm, and submit
    x("#result-preview-btn").click()
    expect(x("#result-preview-box")).to_be_visible()
    expect(x("#result-preview-box")).to_contain_text(NEXT_STEP)
    x("#result-add-confirm").check()
    x("#result-add-submit").click()

    expect(x("#result-add-form")).to_be_hidden()
    expect(x("#shared-results-count")).to_contain_text("共 1 份实验成果")
    expect(x(".result-row")).to_have_count(1)

    # 4. View result: verify planned/actual, lesson, dual-Y/log SVG, full curves, CSV/PDF/DOCX
    x('.result-row [data-action="view"]').click()
    expect(x("#result-view-form")).to_be_visible()
    view_body = x("#result-view-body")
    expect(view_body).to_contain_text("模拟")
    expect(view_body).to_contain_text("296.15 K (计划)")
    expect(view_body).to_contain_text("296.40 K (实测)")
    expect(view_body).to_contain_text("模拟复现通过，可作为课题基线交付。")
    expect(view_body).to_contain_text(LESSON)
    expect(view_body).to_contain_text(NEXT_STEP)
    expect(view_body.locator("b")).to_have_count(0)
    _assert_no_leaks(view_body.inner_text(), "sender-view")

    plot_card = view_body.locator(f'.result-plot-card[data-plot-id="{seed["plot2_id"]}"]')
    expect(plot_card).to_be_visible()
    expect(plot_card).to_contain_text("双纵轴")
    expect(plot_card).to_contain_text("X 对数")
    expect(plot_card).to_contain_text("左 Y 对数")
    expect(plot_card.locator(".result-plot-svg svg")).to_be_visible()

    # Expand full curves & data points (different X sampling: [2, 20, 200] vs [1, 10, 100, 1000])
    details = plot_card.locator(".result-points-details")
    details.locator("summary").click()
    expect(details).to_contain_text("模拟信号 A")
    expect(details).to_contain_text("参考温度 B")
    expect(details).to_contain_text("150")
    expect(details).to_contain_text("1000")
    expect(details).to_contain_text("14.5")
    _assert_no_leaks(details.inner_text(), "sender-full-points")
    screenshot(left, folder, "sender-view-plot")

    # Download CSV per plot
    csv_bytes = download(
        left, f'.result-plot-card[data-plot-id="{seed["plot2_id"]}"] [data-action="download-csv"]'
    )
    csv_text = csv_bytes.decode("utf-8-sig")
    _assert_no_leaks(csv_text, "result-csv")
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    assert len(rows) == 7, f"Expected 7 total points across 2 curves, got {len(rows)}"

    # Download PDF
    pdf_bytes = download(left, "#result-download-pdf")
    assert pdf_bytes.startswith(b"%PDF"), "Result PDF download did not start with %PDF"

    # Download DOCX
    docx_bytes = download(left, "#result-download-docx")
    _assert_zip_no_leaks(docx_bytes, "result-docx")
    with ZipFile(io.BytesIO(docx_bytes)) as doc:
        xml_text = doc.read("word/document.xml").decode("utf-8")
        assert "模拟复现通过" in xml_text
        assert "低温漂移" in xml_text

    x("#group-cancel").click()
    expect(x("#result-view-form")).to_be_hidden()

    # 4b. Add a second shared result (pre-archive plan) to test multi-result export approval invalidation
    x("#shared-result-add").click()
    expect(x("#result-add-form")).to_be_visible()
    plan_idx = x("#result-choice-select option").evaluate_all(
        "(opts) => opts.findIndex(o => o.textContent.includes('建档前方案'))"
    )
    assert plan_idx >= 0, "Pre-archive plan candidate not found in #result-choice-select"
    x("#result-choice-select").select_option(str(plan_idx))
    x("#result-opt-plan").check()
    x("#result-preview-btn").click()
    expect(x("#result-preview-box")).to_be_visible()
    x("#result-add-confirm").check()
    x("#result-add-submit").click()
    expect(x("#result-add-form")).to_be_hidden()
    expect(x("#shared-results-count")).to_contain_text("共 2 份实验成果")
    expect(x(".result-row")).to_have_count(2)

    # 5. Export v1 (no records & no results checked) vs v3 (results checked & confirmed, without PDF)
    v1_pkg = _export_package(left, select_results=False, expected_count=2, attach_pdf=False)
    _assert_zip_no_leaks(v1_pkg, "export-v1")
    with ZipFile(io.BytesIO(v1_pkg)) as zf:
        manifest_v1 = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest_v1.get("format") == "Paper2Lab/group-v1", (
            f"Expected Paper2Lab/group-v1 for no records/results, got {manifest_v1.get('format')}"
        )
        assert not any(n.startswith("results/") for n in zf.namelist())

    v3_pkg = _export_package(
        left,
        select_results=True,
        expected_count=2,
        attach_pdf=False,
        check_export_ux=True,
        folder=folder,
        snap="export-v3",
    )
    _assert_zip_no_leaks(v3_pkg, "export-v3")
    with ZipFile(io.BytesIO(v3_pkg)) as zf:
        manifest_v3 = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest_v3.get("format") == "Paper2Lab/group-v3", (
            f"Expected Paper2Lab/group-v3, got {manifest_v3.get('format')}"
        )
        result_files = [
            n for n in zf.namelist() if n.startswith("results/") and n.endswith(".json")
        ]
        assert len(result_files) == 1

    # 6. Fresh receiver DB: preview v3 without PDF, cancel import -> nothing written
    preview(right, v3_pkg)
    expect(y("#group-preview-list")).to_contain_text("缺原文")
    expect(y("#group-preview-results")).to_be_visible()
    expect(y("#group-preview-results-title")).to_contain_text("1 份")
    screenshot(right, folder, "import-preview")

    y("#group-cancel").click()
    expect(y("#group-preview")).to_be_hidden()
    expect(y("#group-welcome")).to_be_visible()
    listed = _post_local_json(right.request, target, "/_groups/list", {})
    assert listed == [], f"Cancelling import must not write any project, got {listed!r}"

    # 7. Confirm import of v3 without PDF -> still view full results, curves, and export files
    preview(right, v3_pkg)
    y("#group-confirm").click()
    expect(y("#group-preview")).to_be_hidden()
    expect(y("#group-warning")).to_contain_text("缺原文")

    y("#group-tab-results").click()
    expect(y("#shared-results-count")).to_contain_text("共 1 份实验成果")
    y('.result-row [data-action="view"]').click()
    expect(y("#result-view-form")).to_be_visible()
    r_body = y("#result-view-body")
    expect(r_body).to_contain_text("296.15 K (计划)")
    expect(r_body).to_contain_text("296.40 K (实测)")
    expect(r_body).to_contain_text(LESSON)
    expect(r_body.locator(".result-plot-svg svg")).to_be_visible()
    r_details = r_body.locator(".result-points-details")
    r_details.locator("summary").click()
    expect(r_details).to_contain_text("150")
    expect(r_details).to_contain_text("14.5")
    _assert_no_leaks(r_body.inner_text(), "receiver-view")
    screenshot(right, folder, "receiver-view-no-pdf")

    # Receiver can still export CSV without original PDF or local run
    r_csv = download(right, '.result-plot-card [data-action="download-csv"]').decode("utf-8-sig")
    _assert_no_leaks(r_csv, "receiver-csv")
    assert len(list(csv.DictReader(io.StringIO(r_csv)))) == 7
    y("#group-cancel").click()
    expect(y("#result-view-form")).to_be_hidden()

    # 7b. Exercise "全组检索" by shared failure lesson on receiver and click through to exact result
    y("#group-find").fill("低温漂移")
    expect(y("#group-results")).to_be_visible()
    result_hit = y("#group-hits button[data-result-id]")
    expect(result_hit).to_have_count(1)
    expect(result_hit).to_contain_text(seed["paper_title"])
    expect(result_hit).to_contain_text("模拟")
    expect(result_hit).to_contain_text("失败经验")
    expect(result_hit).to_contain_text("低温漂移")
    _assert_no_leaks(y("#group-hits").inner_text(), "receiver-search")
    result_hit.click()
    expect(y("#group-shared-view")).to_be_visible()
    expect(y("#result-view-form")).to_be_visible()
    expect(y("#result-view-body")).to_contain_text(LESSON)
    y("#group-cancel").click()
    expect(y("#result-view-form")).to_be_hidden()

    # 8. Duplicate import on receiver preserves local state without duplicating project
    preview(right, v3_pkg)
    expect(y("#group-preview-mode")).to_contain_text("保留本机修改")
    y("#group-confirm").click()
    expect(y("#group-preview")).to_be_hidden()
    expect(y("#group-projects button")).to_have_count(1)

    # 9. Return-trip preview: receiver edits task, re-exports v3, sender previews return copy
    y("#group-tab-reading").click()
    y('.group-reading-row [data-action="edit"]').first.click()
    expect(y("#group-entry-form")).to_be_visible()
    y("#entry-next").fill("收件端已复核曲线，回传确认。")
    y("#entry-save").click()
    expect(y("#group-entry-form")).to_be_hidden()
    returned_v3 = _export_package(right, select_results=True, attach_pdf=False)
    preview(left, returned_v3)
    expect(x("#group-preview-mode")).to_contain_text("另存副本")
    expect(x("#group-preview-results")).to_be_visible()
    expect(x("#group-preview-results-title")).to_contain_text("1 份")
    x("#group-cancel").click()

    assert not errors, errors


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--channel", choices=["chrome", "msedge"], default="chrome")
    cli.add_argument("--screenshots", type=Path)
    args = cli.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        for width, height in [(1440, 900), (390, 844), (320, 760)]:
            folder = args.screenshots / str(width) if args.screenshots else None
            if folder:
                folder.mkdir(exist_ok=True, parents=True)
            with local_server() as a, local_server() as b:
                pages = [
                    browser.new_page(viewport={"width": width, "height": height}) for _ in (a, b)
                ]
                try:
                    exercise(*pages, a, b, folder)
                    print("PASS", args.channel, width, height, flush=True)
                except Exception:
                    if folder:
                        for i, page in enumerate(pages):
                            page.screenshot(path=folder / f"failed-{i}.png")
                    raise
                finally:
                    for page in pages:
                        page.close()
        browser.close()


if __name__ == "__main__":
    main()
