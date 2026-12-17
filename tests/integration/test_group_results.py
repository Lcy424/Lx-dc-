"""Integration tests for offline group results sharing (v3 contract).

Uses real FastAPI TestClient, SQLite, and synthetic PDFs without network or model calls.
"""

from __future__ import annotations

import csv
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import ZIP_STORED, ZipFile

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from backend import ai_client
from backend.main import create_app

BASE = "http://127.0.0.1"
ORIGIN = {"Origin": BASE}
GROUPS = "/_groups/"
REPRO = "/_reviews/reproduction/"

QUOTE = "Nominal sensor temperature was 23 °C with integration time 50 ms."
PRIVATE_NOTE = "PRIVATE-RUN-NOTE-DO-NOT-LEAK"
PRIVATE_EMAIL = "private-researcher@example.invalid"
PRIVATE_KEY = "sk-synthetic-secret-do-not-leak"
UNSELECTED_COL_HEADER = "secret_internal_col"


@pytest.fixture
def pair(monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("unexpected external model request")

    monkeypatch.setattr(ai_client, "extract", offline)
    with TemporaryDirectory() as root:
        paths = [Path(root) / f"desk{i}.db" for i in range(2)]
        with (
            TestClient(create_app(paths[0]), base_url=BASE) as first,
            TestClient(create_app(paths[1]), base_url=BASE) as second,
        ):
            yield first, second, paths


def gcall(
    client: TestClient, route: str, data: dict | None = None, status: int | tuple[int, ...] = 200
):
    resp = client.post(GROUPS + route, json=data or {}, headers=ORIGIN)
    expected = (status,) if isinstance(status, int) else status
    assert resp.status_code in expected, (
        f"{route} expected {expected}, got {resp.status_code}: {resp.text[:300]}"
    )
    assert resp.headers.get("Cache-Control") == "no-store"
    return resp


def rcall(client: TestClient, action: str, data: dict, status: int = 200):
    resp = client.post(REPRO + action, json=data, headers=ORIGIN)
    assert resp.status_code == status, (
        f"repro/{action} expected {status}, got {resp.status_code}: {resp.text[:300]}"
    )
    return resp.json()


def gupload(client: TestClient, archive: bytes, digest: str | None = None, status: int = 200):
    endpoint = "preview" if digest is None else "import"
    resp = client.post(
        GROUPS + endpoint,
        files={"file": ("handover.zip", archive, "application/zip")},
        data={} if digest is None else {"digest": digest},
        headers=ORIGIN,
    )
    assert resp.status_code == status, (
        f"{endpoint} expected {status}, got {resp.status_code}: {resp.text[:300]}"
    )
    return resp.json()


def synthetic_pdf(label: str = "A") -> bytes:
    stream = BytesIO()
    pdf = Canvas(stream, invariant=1)
    pdf.setTitle(f"Synthetic Sensor Study {label}")
    pdf.setAuthor("QA Author")
    pdf.drawString(20, 520, f"Synthetic paper {label} page 1.")
    pdf.drawString(20, 480, QUOTE)
    pdf.showPage()
    pdf.drawString(20, 520, f"Measured sensor temperature was 25 °C in Figure 1 ({label}).")
    pdf.save()
    return stream.getvalue()


def add_paper(client: TestClient, label: str = "A") -> str:
    resp = client.post(
        "/api/papers",
        files={"file": (f"private-{label}.pdf", synthetic_pdf(label))},
    )
    assert resp.is_success, resp.text
    return resp.json()["paper_id"]


def add_and_verify_param(client: TestClient, paper_id: str, *, verify: bool = True) -> str:
    resp = client.post(
        f"/api/papers/{paper_id}/parameters",
        json={
            "display_name": "Sensor temperature",
            "value_text": "23",
            "unit": "°C",
            "page": 1,
            "quote": QUOTE,
        },
    )
    assert resp.is_success, resp.text
    pid = resp.json()["parameter_id"]
    if verify:
        patch = client.patch(
            f"/api/parameters/{pid}",
            json={"verification_status": "verified"},
        )
        assert patch.is_success, patch.text
    return pid


def save_repro_draft(
    client: TestClient,
    paper_id: str,
    *,
    run_id: str | None = None,
    selected: list[str] | None = None,
    planned: dict[str, str] | None = None,
    actual: dict[str, str] | None = None,
    objective: str = "",
    criterion: str = "",
    conclusion: str = "",
    limitations: str = "",
    pair: list[str] | None = None,
):
    scope = {"paper_id": paper_id}
    if run_id:
        scope["run_id"] = run_id
    current = rcall(client, "read", scope)
    draft = dict(current["draft"])
    if selected is not None:
        draft["selected"] = selected
    if planned is not None:
        draft["planned"] = planned
    if actual is not None:
        draft["actual"] = actual
    if objective:
        draft["objective"] = objective
    if criterion:
        draft["criterion"] = criterion
    if conclusion:
        draft["conclusion"] = conclusion
    if limitations:
        draft["limitations"] = limitations
    if pair is not None:
        draft["pair"] = pair
    return rcall(client, "save", {**scope, "draft": draft, "revision": current["revision"]})


def create_run(
    client: TestClient,
    paper_id: str,
    param_ids: list[str],
    *,
    target: str = "Figure 1",
    origin: str = "simulated",
    notes: str = PRIVATE_NOTE,
    changes: list[str] | None = None,
) -> str:
    resp = client.post(
        "/api/runs",
        json={
            "paper_id": paper_id,
            "target_figure": target,
            "source_page": 2,
            "parameters": param_ids,
            "notes": notes,
            "changes_from_paper": changes if changes is not None else ["调整采样步长"],
            "data_origin": origin,
        },
    )
    assert resp.is_success, resp.text
    return resp.json()["experiment_id"]


def create_simple_plot(
    client: TestClient, run_id: str, csv_bytes: bytes, x: str = "x", y: str = "y"
) -> dict:
    resp = client.post(
        f"/api/runs/{run_id}/plots",
        data={"x": x, "y": y},
        files={"file": ("raw-private-name.csv", csv_bytes)},
    )
    assert resp.is_success, resp.text
    return resp.json()


def create_combo_plot(client: TestClient, run_id: str, config: dict, csv_bytes: bytes) -> dict:
    resp = client.post(
        f"/_charts/{run_id}",
        data={"config": json.dumps(config)},
        files={"file": ("combo-private.csv", csv_bytes)},
        headers=ORIGIN,
    )
    assert resp.is_success, resp.text
    return resp.json()


def create_group_project(
    client: TestClient, paper_ids: list[str], name: str = "传感器复现课题"
) -> dict:
    entries = [
        {
            "id": uuid4().hex,
            "paper_id": pid,
            "page": 1,
            "excerpt": QUOTE,
            "why": "核对传感器设定温度与积分时间。",
            "kind": "evidence",
            "next": "核对图 1 曲线",
            "caution": "注意单位换算",
        }
        for pid in paper_ids
    ]
    project = {
        "id": uuid4().hex,
        "name": name,
        "lead": "林岚",
        "successor": "陈宁",
        "note": "课题交接测试",
        "entries": entries,
    }
    saved = gcall(client, "save", {"project": project, "revision": 0}).json()
    assert saved["revision"] == 1
    return saved


def ver(project_detail: dict) -> dict:
    return {"id": project_detail["project"]["id"], "revision": project_detail["revision"]}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_choices_scope_unsaved_unverified_and_cross_rejections(pair):
    first, _, _ = pair
    paper_in = add_paper(first, "IN")
    paper_out = add_paper(first, "OUT")

    verified_pid = add_and_verify_param(first, paper_in, verify=True)
    unverified_pid = add_and_verify_param(first, paper_in, verify=False)
    out_pid = add_and_verify_param(first, paper_out, verify=True)

    run_in = create_run(first, paper_in, [verified_pid], target="Figure 1")
    run_in_2 = create_run(first, paper_in, [verified_pid], target="Figure 2")
    run_out = create_run(first, paper_out, [out_pid], target="Figure 9")

    plot_in = create_simple_plot(first, run_in, b"x,y\n1,10\n2,20\n")
    plot_in_2 = create_simple_plot(first, run_in_2, b"x,y\n1,5\n2,6\n")
    plot_out = create_simple_plot(first, run_out, b"x,y\n1,1\n2,2\n")

    proj = create_group_project(first, [paper_in])

    # Choices must only contain paper_in; unsaved pre-run plan (run_id="") has has_plan=False or is absent.
    choices = gcall(first, "results/choices", ver(proj)).json()
    items = choices["items"]
    assert all(item["paper_id"] == paper_in for item in items)
    assert all(item["run_id"] != run_out for item in items)
    plan_items = [item for item in items if item["run_id"] == ""]
    assert not plan_items or not plan_items[0]["has_plan"]

    # Unsaved pre-run plan cannot be previewed with include_plan=True.
    gcall(
        first,
        "results/preview",
        {**ver(proj), "paper_id": paper_in, "run_id": "", "include_plan": True},
        status=422,
    )

    # Cross-paper selection rejected.
    gcall(
        first,
        "results/preview",
        {**ver(proj), "paper_id": paper_out, "run_id": run_out, "include_report": True},
        status=422,
    )

    # Cross-paper run_id under valid paper_id rejected.
    gcall(
        first,
        "results/preview",
        {**ver(proj), "paper_id": paper_in, "run_id": run_out, "include_report": True},
        status=422,
    )

    # Cross-run plot_id rejected.
    gcall(
        first,
        "results/preview",
        {
            **ver(proj),
            "paper_id": paper_in,
            "run_id": run_in,
            "plot_ids": [plot_in_2["plot_id"]],
        },
        status=422,
    )
    gcall(
        first,
        "results/preview",
        {
            **ver(proj),
            "paper_id": paper_in,
            "run_id": run_in,
            "plot_ids": [plot_out["plot_id"]],
        },
        status=422,
    )

    # Unverified parameter is excluded from conditions even if paper has it.
    save_repro_draft(
        first, paper_in, run_id=run_in, selected=[verified_pid], actual={verified_pid: "23.1 °C"}
    )
    prev = gcall(
        first,
        "results/preview",
        {
            **ver(proj),
            "paper_id": paper_in,
            "run_id": run_in,
            "include_report": True,
            "plot_ids": [plot_in["plot_id"]],
        },
    ).json()
    assert prev["summary"]["id"]
    assert len(prev["result"]["conditions"]) == 1
    assert unverified_pid not in json.dumps(prev, ensure_ascii=False)


def test_preview_readonly_privacy_plan_actual_separation_and_lesson_only(pair):
    first, _, _ = pair
    paper_id = add_paper(first, "PRIV")
    pid = add_and_verify_param(first, paper_id, verify=True)

    # Save pre-run plan.
    save_repro_draft(
        first,
        paper_id,
        selected=[pid],
        actual={pid: "23 °C"},
        objective="验证 23 °C 标称条件下的稳态响应",
        criterion="相对误差不超过 2%",
    )

    # Create run with private notes (including synthetic email/key) and two plots; one plot has unselected secret column.
    run_id = create_run(
        first,
        paper_id,
        [pid],
        notes=f"{PRIVATE_NOTE} {PRIVATE_EMAIL} {PRIVATE_KEY}",
        changes=["改用低噪声前置放大器"],
    )
    run_csv = f"x,y,z,{UNSELECTED_COL_HEADER}\n1,10.5,777,99999\n2,20.25,888,88888\n".encode()
    selected_plot = create_simple_plot(first, run_id, run_csv, x="x", y="y")
    unselected_plot = create_simple_plot(first, run_id, run_csv, x="x", y="z")

    save_repro_draft(
        first,
        paper_id,
        run_id=run_id,
        selected=[pid],
        planned={pid: "23 °C"},
        actual={pid: "23.4 °C"},
        objective="单次实测复现",
        conclusion="实测趋势一致",
        limitations="环境温度略有漂移",
    )

    proj = create_group_project(first, [paper_id])

    # Pre-run plan cannot include report or plots.
    gcall(
        first,
        "results/preview",
        {
            **ver(proj),
            "paper_id": paper_id,
            "run_id": "",
            "include_plan": True,
            "include_report": True,
        },
        status=422,
    )
    gcall(
        first,
        "results/preview",
        {
            **ver(proj),
            "paper_id": paper_id,
            "run_id": "",
            "include_plan": True,
            "plot_ids": [selected_plot["plot_id"]],
        },
        status=422,
    )

    # Pre-run plan preview is read-only.
    plan_prev = gcall(
        first,
        "results/preview",
        {**ver(proj), "paper_id": paper_id, "run_id": "", "include_plan": True},
    ).json()
    assert plan_prev["result"]["origin"] == "plan"
    assert plan_prev["result"]["plan"] is not None
    assert plan_prev["result"]["report"] is None
    assert plan_prev["result"]["plots"] == []
    assert gcall(first, "read", {"id": proj["project"]["id"]}).json().get("results", []) == []

    # Plan-only vs report-only separation on a run.
    only_plan = gcall(
        first,
        "results/preview",
        {
            **ver(proj),
            "paper_id": paper_id,
            "run_id": run_id,
            "include_plan": True,
            "include_report": False,
        },
    ).json()
    assert only_plan["result"]["plan"] is not None
    assert only_plan["result"]["report"] is None
    assert all(c["planned"] and c["actual"] == "" for c in only_plan["result"]["conditions"])

    only_report = gcall(
        first,
        "results/preview",
        {
            **ver(proj),
            "paper_id": paper_id,
            "run_id": run_id,
            "include_plan": False,
            "include_report": True,
            "plot_ids": [selected_plot["plot_id"]],
        },
    ).json()
    assert only_report["result"]["plan"] is None
    assert only_report["result"]["report"] is not None
    assert all(c["actual"] and c["planned"] == "" for c in only_report["result"]["conditions"])

    # Privacy check: no notes, email, key, unselected column, or unselected plot.
    blob = json.dumps(only_report, ensure_ascii=False)
    for forbidden in (
        PRIVATE_NOTE,
        PRIVATE_EMAIL,
        PRIVATE_KEY,
        UNSELECTED_COL_HEADER,
        "99999",
        "88888",
        unselected_plot["plot_id"],
        "777",
    ):
        assert forbidden not in blob, f"leaked private data: {forbidden}"

    # Failure lesson only is allowed; >600 chars rejected.
    gcall(
        first,
        "results/preview",
        {**ver(proj), "paper_id": paper_id, "run_id": run_id, "lesson": "错" * 601},
        status=422,
    )
    lesson_prev = gcall(
        first,
        "results/preview",
        {
            **ver(proj),
            "paper_id": paper_id,
            "run_id": run_id,
            "lesson": "未预热导致基线漂移。",
            "next_step": "下次开机预热 30 分钟后再采集。",
        },
    ).json()
    assert lesson_prev["summary"]["has_lesson"] is True
    assert lesson_prev["summary"]["has_next"] is True
    assert lesson_prev["result"]["plan"] is None
    assert lesson_prev["result"]["report"] is None
    assert lesson_prev["result"]["plots"] == []


def test_confirmation_stale_preview_duplicate_concurrency_and_archive(pair):
    first, _, _ = pair
    paper_id = add_paper(first, "LOCK")
    pid = add_and_verify_param(first, paper_id, verify=True)
    run_id = create_run(first, paper_id, [pid])
    plot = create_simple_plot(first, run_id, b"x,y\n1,2\n2,4\n")
    save_repro_draft(
        first, paper_id, run_id=run_id, selected=[pid], actual={pid: "23 °C"}, conclusion="初版结论"
    )

    proj = create_group_project(first, [paper_id])
    sel = {
        "paper_id": paper_id,
        "run_id": run_id,
        "include_report": True,
        "plot_ids": [plot["plot_id"]],
    }
    prev = gcall(first, "results/preview", {**ver(proj), **sel}).json()
    preview_id = prev["summary"]["id"]

    # Missing confirmed=True rejected with exact 403.
    gcall(
        first,
        "results/add",
        {**ver(proj), **sel, "preview_id": preview_id, "confirmed": False},
        status=403,
    )

    # Invalid API key / Authorization headers rejected with exact 400.
    for hdr in ({"X-API-Key": PRIVATE_KEY}, {"Authorization": f"Bearer {PRIVATE_KEY}"}):
        resp = first.post(GROUPS + "results/choices", json=ver(proj), headers={**ORIGIN, **hdr})
        assert resp.status_code == 400, f"expected 400 for {hdr}, got {resp.status_code}"

    # Modify underlying run draft -> old preview_id must be rejected with 409.
    save_repro_draft(
        first,
        paper_id,
        run_id=run_id,
        selected=[pid],
        actual={pid: "23 °C"},
        conclusion="修改后结论",
    )
    gcall(
        first,
        "results/add",
        {**ver(proj), **sel, "preview_id": preview_id, "confirmed": True},
        status=409,
    )

    # Refresh preview and test concurrent add (only one succeeds, others 409).
    fresh_prev = gcall(first, "results/preview", {**ver(proj), **sel}).json()
    fresh_id = fresh_prev["summary"]["id"]
    payload = {**ver(proj), **sel, "preview_id": fresh_id, "confirmed": True}

    def attempt():
        return first.post(GROUPS + "results/add", json=payload, headers=ORIGIN).status_code

    with ThreadPoolExecutor(max_workers=3) as pool:
        statuses = list(pool.map(lambda _: attempt(), range(3)))
    assert statuses.count(200) == 1
    assert all(s in (200, 409) for s in statuses)

    after_add = gcall(first, "read", {"id": proj["project"]["id"]}).json()
    assert len(after_add["results"]) == 1
    result_id = after_add["results"][0]["id"]

    # Modifying personal run later does NOT alter saved group result snapshot.
    save_repro_draft(
        first,
        paper_id,
        run_id=run_id,
        selected=[pid],
        actual={pid: "23 °C"},
        conclusion="个人后续修改",
    )
    stored = gcall(first, "results/read", {**ver(after_add), "result_id": result_id}).json()
    assert stored["result"]["report"]["conclusion"] == "修改后结论"

    # Prepare a valid pre-archive lesson preview to test archived add rejection.
    lesson_sel = {
        "paper_id": paper_id,
        "run_id": run_id,
        "lesson": "归档后不可添加",
    }
    pre_archive_prev = gcall(first, "results/preview", {**ver(after_add), **lesson_sel}).json()

    # Unconfirmed remove rejected with exact 403.
    gcall(
        first,
        "results/remove",
        {**ver(after_add), "result_id": result_id, "confirmed": False},
        status=403,
    )

    # Archive project: read & file export still work, choices/preview/add/remove rejected with exact 409.
    archived = gcall(first, "archive", {**ver(after_add), "archived": True}).json()
    gcall(first, "results/read", {**ver(archived), "result_id": result_id}, status=200)
    csv_resp = gcall(
        first,
        "results/file",
        {**ver(archived), "result_id": result_id, "format": "csv", "plot_id": plot["plot_id"]},
        status=200,
    )
    assert "1" in csv_resp.text and "2" in csv_resp.text

    gcall(first, "results/choices", ver(archived), status=409)
    gcall(first, "results/preview", {**ver(archived), **lesson_sel}, status=409)
    gcall(
        first,
        "results/add",
        {
            **ver(archived),
            **lesson_sel,
            "preview_id": pre_archive_prev["summary"]["id"],
            "confirmed": True,
        },
        status=409,
    )
    gcall(
        first,
        "results/remove",
        {**ver(archived), "result_id": result_id, "confirmed": True},
        status=409,
    )


def test_v2_compat_v3_export_tamper_missing_supplement_return_and_exports(pair):
    first, second, _ = pair
    paper_id = add_paper(first, "V3")
    pid = add_and_verify_param(first, paper_id, verify=True)

    run_ref = create_run(first, paper_id, [pid], target="Figure 1", origin="simulated")
    plot_ref = create_simple_plot(first, run_ref, b"x,y\n1,10\n2,100\n")

    run_main = create_run(
        first, paper_id, [pid], target="Figure 1", origin="simulated", notes=PRIVATE_NOTE
    )
    combo_cfg = {
        "axes": {
            "x": {"title": "Time (s)", "scale": "linear"},
            "left": {"title": "Signal (a.u.)", "scale": "linear"},
            "right": {"title": "Power (W)", "scale": "log"},
        },
        "series": [
            {"x": "t", "y": "sig", "label": "Measured", "side": "left"},
            {"x": "t", "y": "pwr", "label": "Power", "side": "right"},
            {"plot_id": plot_ref["plot_id"], "label": "Reference"},
        ],
    }
    combo_csv = (
        f"t,sig,pwr,{UNSELECTED_COL_HEADER}\n1.25,1.234567,10.5,555\n2.75,3.500125,100.25,666\n"
    ).encode()
    combo_plot = create_combo_plot(first, run_main, combo_cfg, combo_csv)

    save_repro_draft(
        first,
        paper_id,
        run_id=run_main,
        selected=[pid],
        planned={pid: "23 °C"},
        actual={pid: "23 °C"},
        objective="复现双轴对数曲线",
        conclusion="与参照序列趋势一致",
    )

    proj = create_group_project(first, [paper_id], name="双轴成果交接")
    sel = {
        "paper_id": paper_id,
        "run_id": run_main,
        "include_plan": True,
        "include_report": True,
        "plot_ids": [combo_plot["plot_id"]],
        "lesson": "高量程段需对数坐标观察。",
        "next_step": "补充 3 秒之后的稳态点。",
    }
    prev = gcall(first, "results/preview", {**ver(proj), **sel}).json()
    proj = gcall(
        first,
        "results/add",
        {**ver(proj), **sel, "preview_id": prev["summary"]["id"], "confirmed": True},
    ).json()
    result_id = proj["results"][0]["id"]

    # 1. Exact v1 (no records) and v2 (with record) compatibility when no result_ids selected.
    v1_zip = gcall(first, "export", {**ver(proj), "include_pdf": False, "may_share": False}).content
    with ZipFile(BytesIO(v1_zip), "r") as zf:
        manifest_v1 = json.loads(zf.read("manifest.json"))
        assert manifest_v1["format"] == "Paper2Lab/group-v1"
        assert "results" not in manifest_v1["document"]
        assert not any(n.startswith("results/") for n in zf.namelist())

    proj["project"]["records"] = [
        {
            "id": uuid4().hex,
            "date": "2026-12-17",
            "author": "林岚",
            "kind": "progress",
            "title": "记录 v2 导出校验",
            "observation": "添加交接记录后应导出 v2。",
            "cause": "",
            "action": "继续核对",
            "pending": True,
            "entry_ids": [proj["project"]["entries"][0]["id"]],
            "updates": [],
        }
    ]
    proj = gcall(first, "save", {"project": proj["project"], "revision": proj["revision"]}).json()
    v2_zip = gcall(first, "export", {**ver(proj), "include_pdf": False, "may_share": False}).content
    with ZipFile(BytesIO(v2_zip), "r") as zf:
        manifest_v2 = json.loads(zf.read("manifest.json"))
        assert manifest_v2["format"] == "Paper2Lab/group-v2"
        assert "results" not in manifest_v2["document"]
        assert not any(n.startswith("results/") for n in zf.namelist())

    # Add a second result (lesson-only) so we can verify selected-subset v3 export.
    lesson_sel = {
        "paper_id": paper_id,
        "run_id": run_main,
        "lesson": "仅保留于本机的第二份成果。",
    }
    prev_extra = gcall(first, "results/preview", {**ver(proj), **lesson_sel}).json()
    proj = gcall(
        first,
        "results/add",
        {**ver(proj), **lesson_sel, "preview_id": prev_extra["summary"]["id"], "confirmed": True},
    ).json()
    extra_result_id = prev_extra["summary"]["id"]
    assert len(proj["results"]) == 2

    # 2. v3 requires confirm_results=True (exact 403); PDF auth remains separate (exact 403).
    gcall(
        first,
        "export",
        {
            **ver(proj),
            "include_pdf": False,
            "may_share": False,
            "result_ids": [result_id],
            "confirm_results": False,
        },
        status=403,
    )
    gcall(
        first,
        "export",
        {
            **ver(proj),
            "include_pdf": True,
            "may_share": False,
            "result_ids": [result_id],
            "confirm_results": True,
        },
        status=403,
    )

    v3_thin = gcall(
        first,
        "export",
        {
            **ver(proj),
            "include_pdf": False,
            "may_share": False,
            "result_ids": [result_id],
            "confirm_results": True,
        },
    ).content
    v3_full = gcall(
        first,
        "export",
        {
            **ver(proj),
            "include_pdf": True,
            "may_share": True,
            "result_ids": [result_id],
            "confirm_results": True,
        },
    ).content

    with ZipFile(BytesIO(v3_thin), "r") as zf:
        manifest_v3 = json.loads(zf.read("manifest.json"))
        assert manifest_v3["format"] == "Paper2Lab/group-v3"
        assert [r["id"] for r in manifest_v3["document"]["results"]] == [result_id]
        res_path = f"results/{result_id}.json"
        assert res_path in zf.namelist()
        assert f"results/{extra_result_id}.json" not in zf.namelist()
        raw_res = zf.read(res_path)
        assert sha256_bytes(raw_res) == result_id
        assert PRIVATE_NOTE.encode("utf-8") not in raw_res
        assert UNSELECTED_COL_HEADER.encode("utf-8") not in raw_res

    # 3. Tampering with results/<sha256>.json rejected with 422 (both raw and with recomputed checksums).
    with ZipFile(BytesIO(v3_thin), "r") as zf:
        files = {n: zf.read(n) for n in zf.namelist()}
    tampered_res = json.loads(files[f"results/{result_id}.json"])
    tampered_res["lesson"] = "已被篡改"
    files[f"results/{result_id}.json"] = json.dumps(tampered_res, ensure_ascii=False).encode(
        "utf-8"
    )
    bad_buf = BytesIO()
    with ZipFile(bad_buf, "w", compression=ZIP_STORED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    gupload(second, bad_buf.getvalue(), status=422)

    # Invalid extra field in result JSON even when SHA256SUMS and result_id are recomputed -> 422.
    with ZipFile(BytesIO(v3_thin), "r") as zf:
        recomp = {n: zf.read(n) for n in zf.namelist()}
    invalid_res = json.loads(recomp.pop(f"results/{result_id}.json"))
    invalid_res["unexpected_extra"] = "forbidden"
    invalid_raw = json.dumps(
        invalid_res, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    new_rid = sha256_bytes(invalid_raw)
    recomp[f"results/{new_rid}.json"] = invalid_raw
    m_recomp = json.loads(recomp["manifest.json"])
    m_recomp["document"]["results"][0]["id"] = new_rid
    recomp["manifest.json"] = json.dumps(
        m_recomp, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    sums = "\n".join(f"{sha256_bytes(recomp[n])}  {n}" for n in sorted(recomp) if n != "SHA256SUMS")
    recomp["SHA256SUMS"] = (sums + "\n").encode("utf-8")
    recomp_buf = BytesIO()
    with ZipFile(recomp_buf, "w", compression=ZIP_STORED) as zf:
        for name, content in recomp.items():
            zf.writestr(name, content)
    gupload(second, recomp_buf.getvalue(), status=422)

    # 4. Receiver imports v3 without PDF: can read result, export CSV/PDF/DOCX, check log & dual-axis.
    p_thin = gupload(second, v3_thin)
    assert len(p_thin["results"]) == 1
    imp_thin = gupload(second, v3_thin, digest=p_thin["digest"])
    assert imp_thin["mode"] == "new" and imp_thin["added"] == 0
    recv_proj = gcall(second, "read", {"id": imp_thin["id"]}).json()
    assert len(recv_proj["missing"]) == 1
    assert len(recv_proj["results"]) == 1

    recv_res = gcall(second, "results/read", {**ver(recv_proj), "result_id": result_id}).json()
    plot_data = recv_res["result"]["plots"][0]
    assert plot_data["axes"]["right"]["scale"] == "log"
    assert len(plot_data["series"]) == 3
    assert plot_data["series"][0]["points"] == [[1.25, 1.234567], [2.75, 3.500125]]

    csv_resp = gcall(
        second,
        "results/file",
        {
            **ver(recv_proj),
            "result_id": result_id,
            "format": "csv",
            "plot_id": combo_plot["plot_id"],
        },
    )
    rows = list(csv.reader(StringIO(csv_resp.text)))
    assert len(rows) >= 7  # header + 3 series * 2 points
    assert UNSELECTED_COL_HEADER not in csv_resp.text and PRIVATE_NOTE not in csv_resp.text

    pdf_resp = gcall(
        second, "results/file", {**ver(recv_proj), "result_id": result_id, "format": "pdf"}
    )
    assert pdf_resp.content.startswith(b"%PDF")

    docx_resp = gcall(
        second, "results/file", {**ver(recv_proj), "result_id": result_id, "format": "docx"}
    )
    with ZipFile(BytesIO(docx_resp.content), "r") as doc:
        xml_bytes = doc.read("word/document.xml")
        ElementTree.fromstring(xml_bytes)
        assert PRIVATE_NOTE not in xml_bytes.decode("utf-8")

    # 5. Supplement PDF via v3_full -> missing becomes empty & locate works.
    p_full = gupload(second, v3_full)
    imp_full = gupload(second, v3_full, digest=p_full["digest"])
    assert imp_full["mode"] == "existing" and imp_full["added"] == 1
    recv_proj = gcall(second, "read", {"id": imp_thin["id"]}).json()
    assert recv_proj["missing"] == []

    # 6. Remove from sender leaves no deleted link and does not affect receiver snapshot.
    after_remove = gcall(
        first,
        "results/remove",
        {**ver(proj), "result_id": result_id, "confirmed": True},
    ).json()
    assert [r["id"] for r in after_remove.get("results", [])] == [extra_result_id]
    gcall(first, "results/read", {**ver(after_remove), "result_id": result_id}, status=404)
    gcall(
        first,
        "export",
        {
            **ver(after_remove),
            "include_pdf": False,
            "may_share": False,
            "result_ids": [result_id],
            "confirm_results": True,
        },
        status=409,
    )
    assert len(gcall(second, "read", {"id": imp_thin["id"]}).json()["results"]) == 1

    # 7. Receiver modifies project, re-upload of v3_thin keeps local edits, and return v3 reply creates copy on sender.
    recv_proj["project"]["entries"][0]["checked"] = True
    recv_proj = gcall(
        second,
        "save",
        {"project": recv_proj["project"], "revision": recv_proj["revision"]},
    ).json()
    reup = gupload(second, v3_thin, digest=p_thin["digest"])
    assert reup["mode"] == "existing"
    assert (
        gcall(second, "read", {"id": imp_thin["id"]}).json()["project"]["entries"][0]["checked"]
        is True
    )

    reply_zip = gcall(
        second,
        "export",
        {
            **ver(recv_proj),
            "include_pdf": False,
            "may_share": False,
            "result_ids": [result_id],
            "confirm_results": True,
        },
    ).content
    p_reply = gupload(first, reply_zip)
    assert p_reply["mode"] == "copy" and len(p_reply["results"]) == 1
    imp_reply = gupload(first, reply_zip, digest=p_reply["digest"])
    assert imp_reply["mode"] == "copy" and imp_reply["id"] != proj["project"]["id"]
    copy_detail = gcall(first, "read", {"id": imp_reply["id"]}).json()
    assert len(copy_detail["results"]) == 1
    assert copy_detail["results"][0]["id"] == result_id


def test_search_shared_results_lifecycle(pair):
    first, _, _ = pair
    paper_id = add_paper(first, "SRCH")
    pid = add_and_verify_param(first, paper_id, verify=True)
    run_id = create_run(
        first,
        paper_id,
        [pid],
        target="Table 3",
        origin="public",
        notes=f"{PRIVATE_NOTE} {PRIVATE_EMAIL}",
    )
    plot = create_simple_plot(
        first,
        run_id,
        f"x,y,{UNSELECTED_COL_HEADER}\n1.5,2.25,999\n".encode(),
    )
    save_repro_draft(
        first,
        paper_id,
        run_id=run_id,
        selected=[pid],
        actual={pid: "23 °C"},
        conclusion="公开复算核对完成",
    )

    proj_a = create_group_project(first, [paper_id], name="检索课题甲")
    proj_b = create_group_project(first, [paper_id], name="检索课题乙")
    lesson_token = "公开失败经验唯一检索词"
    sel = {
        "paper_id": paper_id,
        "run_id": run_id,
        "include_report": True,
        "plot_ids": [plot["plot_id"]],
        "lesson": f"{lesson_token}：未预热导致读数偏低。",
        "next_step": "预热后复测。",
    }

    # Unshared preview is not indexed; private notes/columns are never indexed.
    prev_a = gcall(first, "results/preview", {**ver(proj_a), **sel}).json()
    result_id = prev_a["summary"]["id"]
    for query in (lesson_token, PRIVATE_NOTE, PRIVATE_EMAIL, UNSELECTED_COL_HEADER):
        assert gcall(first, "search", {"text": query, "mode": "all"}).json()["results"] == []

    # Confirm into both projects -> public failure hits appear with result ID.
    proj_a = gcall(
        first,
        "results/add",
        {**ver(proj_a), **sel, "preview_id": result_id, "confirmed": True},
    ).json()
    prev_b = gcall(first, "results/preview", {**ver(proj_b), **sel}).json()
    proj_b = gcall(
        first,
        "results/add",
        {**ver(proj_b), **sel, "preview_id": prev_b["summary"]["id"], "confirmed": True},
    ).json()

    for mode in ("failure", "experience", "all"):
        hits = gcall(first, "search", {"text": lesson_token, "mode": mode}).json()["results"]
        matched = [h for h in hits if h.get("result") == result_id]
        assert {h["id"] for h in matched} == {proj_a["project"]["id"], proj_b["project"]["id"]}
    assert gcall(first, "search", {"text": PRIVATE_NOTE, "mode": "all"}).json()["results"] == []

    # Archived project remains searchable.
    proj_a = gcall(first, "archive", {**ver(proj_a), "archived": True}).json()
    arch_hits = gcall(first, "search", {"text": lesson_token, "mode": "failure"}).json()["results"]
    assert any(
        h["id"] == proj_a["project"]["id"] and h.get("result") == result_id and h["archived"]
        for h in arch_hits
    )

    # Unarchive and remove from proj_a -> proj_a hit disappears, proj_b ref stays safe.
    proj_a = gcall(first, "archive", {**ver(proj_a), "archived": False}).json()
    proj_a = gcall(
        first,
        "results/remove",
        {**ver(proj_a), "result_id": result_id, "confirmed": True},
    ).json()
    after_a = gcall(first, "search", {"text": lesson_token, "mode": "failure"}).json()["results"]
    assert {h["id"] for h in after_a if h.get("result") == result_id} == {proj_b["project"]["id"]}
    assert (
        gcall(first, "results/read", {**ver(proj_b), "result_id": result_id}).json()["summary"][
            "id"
        ]
        == result_id
    )

    # Remove last reference from proj_b -> search hits disappear completely.
    gcall(
        first,
        "results/remove",
        {**ver(proj_b), "result_id": result_id, "confirmed": True},
    )
    assert gcall(first, "search", {"text": lesson_token, "mode": "failure"}).json()["results"] == []
    assert gcall(first, "search", {"text": lesson_token, "mode": "all"}).json()["results"] == []
