"""Offline handover & v3 results acceptance script for Paper2Lab.

Runs four isolated stages against a single ``--folder`` directory using FastAPI's
``TestClient`` and ``create_app(path)`` over real same-origin ``/_groups/*`` APIs:

    python -m scripts.check_offline_exchange --folder /work --stage sender
    python -m scripts.check_offline_exchange --folder /work --stage receiver
    python -m scripts.check_offline_exchange --folder /work --stage return
    python -m scripts.check_offline_exchange --folder /work --stage check-receiver
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections.abc import Callable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from io import BytesIO, StringIO
from pathlib import Path
from typing import Any
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import ZIP_STORED, ZipFile

from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from backend import group_package, store
from backend.main import create_app
from scripts.graduation_case import STUDIES, checked_rows

BASE = "http://127.0.0.1"
ORIGIN = {"Origin": BASE}
GROUPS = "/_groups/"
REPRO = "/_reviews/reproduction/"

HANDOVER_NAME = "微风发电 · 离线交接演练"
HANDOVER_LEAD = "林岚"
SUCCESSOR_A = "陈宁"
SUCCESSOR_B = "许舟"
HANDOVER_ACTION = "逐项核对原页表格、复算口径与实验成果，记录待跟进事项后回传。"

REVIEW_TITLE = "表 3 复算末位差异复查"
REVIEW_OBS = "3.78 V × 86 mA = 0.32508 W，高于表列 0.3250 W 计 0.00008 W。"
REVIEW_ACTION = "保留原表数值，待后续核对未舍入原始读数，并查核模拟任务缺失的第 4 步。"
FOLLOWUP_NOTE = "已确认接手并对照第 12 页表 3 与第 9 页表 4 核对原单位，保留表值并继续跟进。"

SIM_QUOTE = "Simulated benchmark curve: reference temperature 23 °C, load step 1 to 4."
PRIVATE_NOTE = "PRIVATE-LAB-NOTE-DO-NOT-SHARE"
PRIVATE_COL = "secret_internal_col"
SIM_LESSON = "【模拟任务，非实测】任务说明为步进 1 至 4，但当前曲线仅含步进 1 至 3，缺少第 4 步；未做插值补点，也不推测原因。"
SIM_NEXT = (
    "【模拟任务】请核对原始记录或补测第 4 步数据；真实风机部分仍按第 12 页表 3 复核原始读数。"
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def call(
    client: TestClient,
    route: str,
    data: dict[str, Any] | None = None,
    status: int | tuple[int, ...] = 200,
):
    resp = client.post(GROUPS + route, json=data or {}, headers=ORIGIN)
    expected = (status,) if isinstance(status, int) else status
    assert resp.status_code in expected, (
        f"{route} expected {expected}, got {resp.status_code}: {resp.text[:300]}"
    )
    assert resp.headers.get("Cache-Control") == "no-store", (
        f"{route} missing Cache-Control: no-store"
    )
    return resp


def rcall(
    client: TestClient, action: str, data: dict[str, Any], status: int = 200
) -> dict[str, Any]:
    resp = client.post(REPRO + action, json=data, headers=ORIGIN)
    assert resp.status_code == status, (
        f"repro/{action} expected {status}, got {resp.status_code}: {resp.text[:300]}"
    )
    return resp.json()


def upload(
    client: TestClient,
    archive: bytes,
    digest: str | None = None,
    status: int = 200,
    filename: str = "handover.zip",
) -> dict[str, Any]:
    endpoint = "preview" if digest is None else "import"
    resp = client.post(
        GROUPS + endpoint,
        files={"file": (filename, archive, "application/zip")},
        data={} if digest is None else {"digest": digest},
        headers=ORIGIN,
    )
    assert resp.status_code == status, (
        f"{endpoint} expected {status}, got {resp.status_code}: {resp.text[:300]}"
    )
    return resp.json()


def inspect_zip(
    data: bytes,
    expected_attached: int,
    *,
    expected_sources: int = 2,
    expected_results: int = 0,
) -> dict[str, Any]:
    with ZipFile(BytesIO(data), "r") as zf:
        names = set(zf.namelist())
        assert group_package.BASE_NAMES <= names, f"missing base files in zip: {names}"
        manifest = json.loads(zf.read(group_package.MANIFEST))
        expected_fmt = "Paper2Lab/group-v3" if expected_results > 0 else "Paper2Lab/group-v2"
        assert manifest["format"] == expected_fmt, f"unexpected format: {manifest['format']}"
        assert len(manifest["attached"]) == expected_attached, (
            f"expected {expected_attached} attached PDFs, got {len(manifest['attached'])}"
        )
        assert len(manifest["document"]["sources"]) == expected_sources, (
            f"expected {expected_sources} sources, got {len(manifest['document']['sources'])}"
        )
        if expected_attached == 0:
            assert all(not zf.read(n).startswith(b"%PDF") for n in names)
        else:
            for key in manifest["attached"]:
                pdf_bytes = zf.read(group_package.pdf_name(key))
                assert sha256_bytes(pdf_bytes) == manifest["document"]["sources"][key]["sha256"]

        if expected_results == 0:
            assert "results" not in manifest["document"]
            assert not any(n.startswith("results/") for n in names)
        else:
            res_list = manifest["document"].get("results", [])
            assert len(res_list) == expected_results, (
                f"expected {expected_results} results in manifest, got {len(res_list)}"
            )
            for summary in res_list:
                res_id = summary["id"]
                member = f"results/{res_id}.json"
                assert member in names, f"missing result file {member}"
                raw = zf.read(member)
                assert sha256_bytes(raw) == res_id, f"result sha mismatch for {member}"
                text = raw.decode("utf-8")
                assert PRIVATE_NOTE not in text, "private note leaked into v3 zip"
                assert PRIVATE_COL not in text, "unselected column leaked into v3 zip"
        return manifest


def write_evidence(folder: Path, stage: str, payload: dict[str, Any]) -> Path:
    out = folder / f"evidence-{stage}.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def synthetic_sim_pdf() -> bytes:
    stream = BytesIO()
    pdf = Canvas(stream, invariant=1)
    pdf.setTitle("Simulated Curve Verification Task")
    pdf.setAuthor("QA Simulation")
    pdf.drawString(20, 520, "Explicitly marked simulated task for curve handover.")
    pdf.drawString(20, 480, SIM_QUOTE)
    pdf.save()
    return stream.getvalue()


def verify_tables_and_arithmetic(
    client: TestClient, db_path: Path, project_detail: dict[str, Any]
) -> dict[str, Any]:
    """Verify public Table 3 & Table 4 using graduation_case helpers and exact passages."""
    sources = project_detail["sources"]
    by_sha = {meta["sha256"]: paper_id for paper_id, meta in sources.items()}
    study_a, study_b = STUDIES
    assert study_a["sha"] in by_sha, f"Missing public study {study_a['file']} ({study_a['sha']})"
    assert study_b["sha"] in by_sha, f"Missing public study {study_b['file']} ({study_b['sha']})"
    t3_paper_id = by_sha[study_a["sha"]]
    t4_paper_id = by_sha[study_b["sha"]]

    with store.transaction(db_path) as db:
        pages_a = json.loads(store.one(db, "SELECT pages FROM papers WHERE id=?", t3_paper_id))
        pages_b = json.loads(store.one(db, "SELECT pages FROM papers WHERE id=?", t4_paper_id))

    lines_a = pages_a[study_a["page"] - 1].splitlines()
    lines_b = pages_b[study_b["page"] - 1].splitlines()

    t3_rows, t3_header, t3_first = checked_rows(lines_a, 3, 5)
    t4_rows, t4_header, t4_first = checked_rows(lines_b, 4, 7)

    assert [row[0] for row in t3_rows] == ["1", "2", "3", "4", "5"]
    assert all(all(row) for row in t3_rows)
    assert [row[0] for row in t4_rows] == ["2.80", "3.50", "4.50", "5.50", "6.50", "7.50", "8.50"]
    assert all(all(row) for row in t4_rows[:4])
    assert all([i for i, cell in enumerate(row) if not cell] == [2, 5, 7] for row in t4_rows[4:])

    t3_passage = "\n".join(lines_a[t3_header : t3_first + 5])
    t4_filled_passage = "\n".join(lines_b[t4_header - 1 : t4_first + 4])
    t4_missing_passage = "\n".join(lines_b[t4_first + 4 : t4_first + 7])
    t4_statement = next(
        line for line in lines_b[:t4_first] if "8.5 m/s" in line and "14.28 W" in line
    ).split(", showing")[0]

    for label, pid, page, excerpt in (
        ("Table 3 passage", t3_paper_id, study_a["page"], t3_passage),
        ("Table 4 filled rows", t4_paper_id, study_b["page"], t4_filled_passage),
        ("Table 4 missing rows", t4_paper_id, study_b["page"], t4_missing_passage),
        ("Table 4 body statement", t4_paper_id, study_b["page"], t4_statement),
    ):
        loc = call(client, "locate", {"paper_id": pid, "page": page, "excerpt": excerpt}).json()
        assert loc and loc[0]["occurrences"] and loc[0]["occurrences"][0]["lines"], (
            f"Failed to locate {label} on page {page}"
        )

    t3_calc_rows: list[dict[str, str]] = []
    t3_matches: list[str] = []
    t3_residuals: list[str] = []
    for row in t3_rows:
        _, _, speed, voltage, current_ma, stated_w = row
        recalc = Decimal(voltage) * (Decimal(current_ma) / Decimal(1000))
        diff = recalc - Decimal(stated_w)
        rounded = recalc.quantize(Decimal(stated_w), rounding=ROUND_HALF_UP)
        (t3_matches if rounded == Decimal(stated_w) else t3_residuals).append(speed)
        t3_calc_rows.append(
            {
                "speed": speed,
                "voltage": voltage,
                "current_ma": current_ma,
                "stated_w": stated_w,
                "recalculated_w": str(recalc),
                "diff_w": str(diff),
                "rounded_w": str(rounded),
            }
        )
    assert len(t3_matches) == 3 and t3_residuals == ["3.06", "5.68"], (
        f"Unexpected Table 3 matches/residuals: {t3_matches} / {t3_residuals}"
    )
    for item in t3_calc_rows:
        if item["speed"] in ("3.06", "5.68"):
            assert Decimal(item["diff_w"]) == Decimal("0.00008"), (
                f"Expected 0.00008 W diff at {item['speed']} m/s, got {item['diff_w']}"
            )

    t4_checked = 0
    for row in t4_rows[:4]:
        _, _, current_a, voltage, mechanical_w, stated_w = row[:6]
        recalc = Decimal(voltage) * Decimal(current_a)
        rounded = recalc.quantize(Decimal(stated_w), rounding=ROUND_HALF_UP)
        assert rounded == Decimal(stated_w), (
            f"Table 4 mismatch at {row[0]} m/s: {recalc} vs {stated_w}"
        )
        assert Decimal(mechanical_w) < Decimal(stated_w), (
            f"Expected mechanical < electrical at {row[0]} m/s"
        )
        t4_checked += 1

    target_idx = next(i for i, row in enumerate(t3_rows) if row[2] == "3.06")
    t3_row_quote = lines_a[t3_first + target_idx]
    row_loc = call(
        client,
        "locate",
        {"paper_id": t3_paper_id, "page": study_a["page"], "excerpt": t3_row_quote},
    ).json()
    assert row_loc and row_loc[0]["occurrences"] and row_loc[0]["occurrences"][0]["lines"], (
        "Failed to locate Table 3 row quote on page 12"
    )

    return {
        "table3_page": study_a["page"],
        "table3_paper_id": t3_paper_id,
        "table3_row_quote": t3_row_quote,
        "table3_row_speed": t3_rows[target_idx][2],
        "table3_row_voltage": t3_rows[target_idx][3],
        "table3_row_current_ma": t3_rows[target_idx][4],
        "table3_rows": t3_calc_rows,
        "table3_residuals": t3_residuals,
        "table4_page": study_b["page"],
        "table4_paper_id": t4_paper_id,
        "table4_filled_checked": t4_checked,
        "table4_missing_speeds": [row[0] for row in t4_rows[4:]],
        "table4_missing_columns": [2, 5, 7],
        "table4_body_statement": t4_statement,
    }


def locate_all_entries(client: TestClient, project_detail: dict[str, Any]) -> list[dict[str, Any]]:
    results = []
    for idx, entry in enumerate(project_detail["project"]["entries"], 1):
        payload = {
            "paper_id": entry["paper_id"],
            "page": entry["page"],
            "excerpt": entry["excerpt"],
        }
        anchors = call(client, "locate", payload).json()
        lines = (
            anchors[0]["occurrences"][0]["lines"]
            if anchors and anchors[0].get("occurrences")
            else []
        )
        assert lines, f"Entry {idx} failed to anchor on page {entry['page']}"
        results.append(
            {
                "index": idx,
                "paper_id": entry["paper_id"],
                "page": entry["page"],
                "line_count": len(lines),
            }
        )
    return results


def save_draft(
    client: TestClient,
    paper_id: str,
    *,
    run_id: str | None = None,
    selected: list[str] | None = None,
    planned: dict[str, str] | None = None,
    actual: dict[str, str] | None = None,
    objective: str = "",
    conclusion: str = "",
) -> dict[str, Any]:
    scope: dict[str, Any] = {"paper_id": paper_id}
    if run_id:
        scope["run_id"] = run_id
    cur = rcall(client, "read", scope)
    draft = dict(cur["draft"])
    if selected is not None:
        draft["selected"] = selected
    if planned is not None:
        draft["planned"] = planned
    if actual is not None:
        draft["actual"] = actual
    if objective:
        draft["objective"] = objective
    if conclusion:
        draft["conclusion"] = conclusion
    return rcall(client, "save", {**scope, "draft": draft, "revision": cur["revision"]})


def add_group_result(
    client: TestClient, project_detail: dict[str, Any], selection: dict[str, Any]
) -> tuple[dict[str, Any], str]:
    ver = {"id": project_detail["project"]["id"], "revision": project_detail["revision"]}
    prev = call(client, "results/preview", {**ver, **selection}).json()
    blob = json.dumps(prev, ensure_ascii=False)
    assert PRIVATE_NOTE not in blob, "private note leaked in preview"
    assert PRIVATE_COL not in blob, "unselected column leaked in preview"
    preview_id = prev["summary"]["id"]
    updated = call(
        client,
        "results/add",
        {**ver, **selection, "preview_id": preview_id, "confirmed": True},
    ).json()
    return updated, preview_id


def run_sender(folder: Path) -> dict[str, Any]:
    demo_path = folder / "demo.zip"
    assert demo_path.is_file(), f"Missing input package: {demo_path}"
    demo_bytes = demo_path.read_bytes()
    inspect_zip(demo_bytes, expected_attached=2, expected_sources=2, expected_results=0)

    db_path = folder / "sender.db"
    with TestClient(create_app(db_path), base_url=BASE) as client:
        # 1. Preview and cancel: verify fresh DB has no project/import data and zero writes.
        projects_before = call(client, "list").json()
        papers_before = client.get("/api/papers").json()
        assert projects_before == [], "sender DB must start with no projects"
        assert all(p.get("is_demo") for p in papers_before), (
            "sender DB must not contain imported papers before preview"
        )
        preview = upload(client, demo_bytes, filename="demo.zip")
        assert preview["mode"] == "new", f"expected new mode, got {preview['mode']}"
        assert preview["count"] == 4, f"expected 4 entries, got {preview['count']}"
        assert preview["record_count"] == 10, f"expected 10 records, got {preview['record_count']}"
        assert len(preview["sources"]) == 2, f"expected 2 sources, got {len(preview['sources'])}"
        assert call(client, "list").json() == projects_before, "preview must not write projects"
        assert client.get("/api/papers").json() == papers_before, "preview must not write papers"

        # 2. Confirm import.
        imported = upload(client, demo_bytes, digest=preview["digest"], filename="demo.zip")
        assert imported["mode"] == "new" and imported["added"] == 2, (
            f"unexpected import result: {imported}"
        )
        demo_id = imported["id"]

        detail = call(client, "read", {"id": demo_id}).json()
        assert len(detail["sources"]) == 2
        assert len(detail["project"]["entries"]) == 4
        assert len(detail["project"]["records"]) == 10
        assert detail["missing"] == [] and detail["unmatched"] == []

        # 3. Verify page numbers, original sentence locations, and Table 3 / Table 4 / arithmetic.
        entry_locations = locate_all_entries(client, detail)
        wrong_page = 1 if detail["project"]["entries"][0]["page"] != 1 else 2
        call(
            client,
            "locate",
            {
                "paper_id": detail["project"]["entries"][0]["paper_id"],
                "page": wrong_page,
                "excerpt": detail["project"]["entries"][0]["excerpt"],
            },
            status=422,
        )
        table_check = verify_tables_and_arithmetic(client, db_path, detail)

        # 4. Create a data_origin="public" local record anchored to real Table 3 row + public plot.
        t3_paper_id = table_check["table3_paper_id"]
        t3_current_ma = table_check["table3_row_current_ma"]
        t3_param_resp = client.post(
            f"/api/papers/{t3_paper_id}/parameters",
            json={
                "display_name": "Table 3 Current (3.06 m/s)",
                "value_text": t3_current_ma,
                "unit": "mA",
                "page": table_check["table3_page"],
                "quote": table_check["table3_row_quote"],
            },
        )
        assert t3_param_resp.is_success, t3_param_resp.text
        t3_pid = t3_param_resp.json()["parameter_id"]
        assert client.patch(
            f"/api/parameters/{t3_pid}", json={"verification_status": "verified"}
        ).is_success

        public_run_resp = client.post(
            "/api/runs",
            json={
                "paper_id": t3_paper_id,
                "target_figure": "Table 3",
                "source_page": table_check["table3_page"],
                "parameters": [t3_pid],
                "notes": PRIVATE_NOTE,
                "changes_from_paper": ["按原文第 12 页表 3 公开数值复算功率"],
                "data_origin": "public",
            },
        )
        assert public_run_resp.is_success, public_run_resp.text
        public_run_id = public_run_resp.json()["experiment_id"]

        t3_csv_buf = StringIO(newline="")
        t3_writer = csv.writer(t3_csv_buf)
        t3_writer.writerow(
            [
                "Wind speed (m/s)",
                "Voltage (V)",
                "Current (mA)",
                "Stated Power (W)",
                PRIVATE_COL,
            ]
        )
        for idx, row in enumerate(table_check["table3_rows"], 1):
            t3_writer.writerow(
                [row["speed"], row["voltage"], row["current_ma"], row["stated_w"], idx * 111]
            )
        t3_csv_bytes = t3_csv_buf.getvalue().encode("utf-8")
        public_vi_config = {
            "axes": {
                "x": {"title": "Wind speed (m/s)", "scale": "linear"},
                "left": {"title": "Voltage (V)", "scale": "linear"},
                "right": {"title": "Current (mA)", "scale": "linear"},
            },
            "series": [
                {
                    "x": "Wind speed (m/s)",
                    "y": "Voltage (V)",
                    "label": "Voltage (V)",
                    "side": "left",
                },
                {
                    "x": "Wind speed (m/s)",
                    "y": "Current (mA)",
                    "label": "Current (mA)",
                    "side": "right",
                },
            ],
        }
        public_vi_resp = client.post(
            f"/_charts/{public_run_id}",
            data={"config": json.dumps(public_vi_config)},
            files={"file": ("table3-public.csv", t3_csv_bytes)},
            headers=ORIGIN,
        )
        assert public_vi_resp.is_success, public_vi_resp.text
        public_vi_plot_id = public_vi_resp.json()["plot_id"]

        public_power_config = {
            "axes": {
                "x": {"title": "Wind speed (m/s)", "scale": "linear"},
                "left": {"title": "Stated Power (W)", "scale": "linear"},
            },
            "series": [
                {
                    "x": "Wind speed (m/s)",
                    "y": "Stated Power (W)",
                    "label": "Stated Power (W)",
                    "side": "left",
                },
            ],
        }
        public_power_resp = client.post(
            f"/_charts/{public_run_id}",
            data={"config": json.dumps(public_power_config)},
            files={"file": ("table3-public.csv", t3_csv_bytes)},
            headers=ORIGIN,
        )
        assert public_power_resp.is_success, public_power_resp.text
        public_power_plot_id = public_power_resp.json()["plot_id"]

        save_draft(
            client,
            t3_paper_id,
            run_id=public_run_id,
            selected=[t3_pid],
            planned={t3_pid: f"{t3_current_ma} mA"},
            actual={t3_pid: f"{t3_current_ma} mA"},
            objective="核对公开表 3 电压与电流乘积",
            conclusion=REVIEW_OBS,
        )

        # 5. Add an explicitly marked simulated paper & run in the same project for v3 curve demo.
        sim_paper_resp = client.post(
            "/api/papers",
            files={"file": ("simulated-curve-task.pdf", synthetic_sim_pdf())},
        )
        assert sim_paper_resp.is_success, sim_paper_resp.text
        sim_paper_id = sim_paper_resp.json()["paper_id"]
        sim_param_resp = client.post(
            f"/api/papers/{sim_paper_id}/parameters",
            json={
                "display_name": "Simulated Reference Temperature",
                "value_text": "23",
                "unit": "°C",
                "page": 1,
                "quote": SIM_QUOTE,
            },
        )
        assert sim_param_resp.is_success, sim_param_resp.text
        sim_pid = sim_param_resp.json()["parameter_id"]
        assert client.patch(
            f"/api/parameters/{sim_pid}", json={"verification_status": "verified"}
        ).is_success

        # Append simulated reading entry to project (preserving the 4 real entries).
        detail["project"]["entries"].append(
            {
                "id": uuid4().hex,
                "paper_id": sim_paper_id,
                "page": 1,
                "excerpt": SIM_QUOTE,
                "why": "【模拟任务】演示曲线、方案与经验交接（非真实风机实测）。",
                "kind": "evidence",
                "next": "无原文 PDF 时先导出曲线数据核对，再查核或补测缺失的第 4 步。",
                "caution": "模拟数据，非真实风机实测。",
            }
        )
        detail = call(
            client,
            "save",
            {"project": detail["project"], "revision": detail["revision"]},
        ).json()
        assert len(detail["sources"]) == 3
        assert len(detail["project"]["entries"]) == 5

        # Save pre-run plan + simulated run with curve (including unselected private column).
        save_draft(
            client,
            sim_paper_id,
            selected=[sim_pid],
            actual={sim_pid: "23 °C"},
            objective="模拟任务：建档前复现方案",
        )
        sim_run_resp = client.post(
            "/api/runs",
            json={
                "paper_id": sim_paper_id,
                "target_figure": "Simulated Curve 1",
                "source_page": 1,
                "parameters": [sim_pid],
                "notes": PRIVATE_NOTE,
                "changes_from_paper": ["模拟步进采样（明确标注模拟任务）"],
                "data_origin": "simulated",
            },
        )
        assert sim_run_resp.is_success, sim_run_resp.text
        sim_run_id = sim_run_resp.json()["experiment_id"]
        sim_csv = f"x,y,{PRIVATE_COL}\n1,10.5,999\n2,21.0,888\n3,31.5,777\n".encode()
        sim_plot_resp = client.post(
            f"/api/runs/{sim_run_id}/plots",
            data={"x": "x", "y": "y"},
            files={"file": ("sim-private.csv", sim_csv)},
        )
        assert sim_plot_resp.is_success, sim_plot_resp.text
        sim_plot_id = sim_plot_resp.json()["plot_id"]
        save_draft(
            client,
            sim_paper_id,
            run_id=sim_run_id,
            selected=[sim_pid],
            planned={sim_pid: "23 °C"},
            actual={sim_pid: "23.2 °C"},
            conclusion="【模拟任务】已记录步进 1 至 3 线性数据，第 4 步缺失待查核或补测。",
        )

        # 6. Share plan, public single-run report, and simulated full curve + lesson into project.
        detail, plan_res_id = add_group_result(
            client,
            detail,
            {"paper_id": sim_paper_id, "run_id": "", "include_plan": True},
        )
        detail, public_res_id = add_group_result(
            client,
            detail,
            {
                "paper_id": t3_paper_id,
                "run_id": public_run_id,
                "include_plan": True,
                "include_report": True,
                "plot_ids": [public_vi_plot_id, public_power_plot_id],
            },
        )
        detail, curve_res_id = add_group_result(
            client,
            detail,
            {
                "paper_id": sim_paper_id,
                "run_id": sim_run_id,
                "include_report": True,
                "plot_ids": [sim_plot_id],
                "lesson": SIM_LESSON,
                "next_step": SIM_NEXT,
            },
        )
        result_ids = [plan_res_id, public_res_id, curve_res_id]
        assert len(detail["results"]) == 3

        # 7. Create new handover (graduate) preserving confirmed results.
        entries = detail["project"]["entries"]
        assignments = {
            row["id"]: {
                "owner": row["successor"] or detail["project"]["lead"] or HANDOVER_LEAD,
                "successor": SUCCESSOR_A if i < 2 else SUCCESSOR_B,
            }
            for i, row in enumerate(entries)
        }
        handover_req = {
            "id": demo_id,
            "revision": detail["revision"],
            "name": HANDOVER_NAME,
            "lead": HANDOVER_LEAD,
            "successor": SUCCESSOR_A,
            "assignments": assignments,
            "action": HANDOVER_ACTION,
        }
        handover = call(client, "graduate", handover_req).json()
        handover_id = handover["project"]["id"]
        assert handover_id != demo_id
        assert handover["revision"] == 1
        assert len(handover["project"]["entries"]) == 5
        assert all(
            not r["checked"] and not r["accepted_at"] for r in handover["project"]["entries"]
        )
        assert len(handover["project"]["records"]) == 11
        assert len(handover["results"]) == 3

        # 8. Export v3 no-pdf.zip and full.zip (and verify auth gates).
        ver = {"id": handover_id, "revision": handover["revision"]}
        call(
            client,
            "export",
            {
                **ver,
                "include_pdf": True,
                "may_share": False,
                "result_ids": result_ids,
                "confirm_results": True,
            },
            status=403,
        )
        call(
            client,
            "export",
            {
                **ver,
                "include_pdf": False,
                "may_share": False,
                "result_ids": result_ids,
                "confirm_results": False,
            },
            status=403,
        )
        no_pdf_bytes = call(
            client,
            "export",
            {
                **ver,
                "include_pdf": False,
                "may_share": False,
                "result_ids": result_ids,
                "confirm_results": True,
            },
        ).content
        full_bytes = call(
            client,
            "export",
            {
                **ver,
                "include_pdf": True,
                "may_share": True,
                "result_ids": result_ids,
                "confirm_results": True,
            },
        ).content

        m_thin = inspect_zip(
            no_pdf_bytes, expected_attached=0, expected_sources=3, expected_results=3
        )
        m_full = inspect_zip(
            full_bytes, expected_attached=3, expected_sources=3, expected_results=3
        )
        assert m_thin["document"]["project"] == m_full["document"]["project"]

        (folder / "no-pdf.zip").write_bytes(no_pdf_bytes)
        (folder / "full.zip").write_bytes(full_bytes)

    return {
        "stage": "sender",
        "ok": True,
        "demo_digest": sha256_bytes(demo_bytes),
        "preview_cancelled_clean": True,
        "demo_project_id": demo_id,
        "handover_project_id": handover_id,
        "handover_revision": handover["revision"],
        "sources_count": 3,
        "entries_count": 5,
        "demo_records_count": 10,
        "handover_records_count": len(handover["project"]["records"]),
        "entry_locations": entry_locations,
        "table_and_arithmetic": table_check,
        "public_run_id": public_run_id,
        "public_plot_ids": [public_vi_plot_id, public_power_plot_id],
        "sim_paper_id": sim_paper_id,
        "sim_run_id": sim_run_id,
        "sim_plot_id": sim_plot_id,
        "result_ids": {
            "plan": plan_res_id,
            "public": public_res_id,
            "curve": curve_res_id,
        },
        "outputs": {
            "no-pdf.zip": {"size": len(no_pdf_bytes), "sha256": sha256_bytes(no_pdf_bytes)},
            "full.zip": {"size": len(full_bytes), "sha256": sha256_bytes(full_bytes)},
        },
    }


def run_receiver(folder: Path) -> dict[str, Any]:
    no_pdf_path = folder / "no-pdf.zip"
    full_path = folder / "full.zip"
    assert no_pdf_path.is_file(), f"Missing input package: {no_pdf_path}"
    assert full_path.is_file(), f"Missing input package: {full_path}"
    no_pdf_bytes = no_pdf_path.read_bytes()
    full_bytes = full_path.read_bytes()
    inspect_zip(no_pdf_bytes, expected_attached=0, expected_sources=3, expected_results=3)
    inspect_zip(full_bytes, expected_attached=3, expected_sources=3, expected_results=3)

    db_path = folder / "receiver.db"
    with TestClient(create_app(db_path), base_url=BASE) as client:
        # 1. Verify fresh DB has no project/import data (only auto-seeded demo paper).
        projects_before = call(client, "list").json()
        papers_before = client.get("/api/papers").json()
        assert projects_before == [], "receiver DB must start with no projects"
        assert all(p.get("is_demo") for p in papers_before), (
            "receiver DB must not contain imported papers before preview"
        )

        # 2. Import no-pdf.zip (v3): verify preview is read-only, missing PDFs, and full result access.
        p_thin = upload(client, no_pdf_bytes, filename="no-pdf.zip")
        assert call(client, "list").json() == projects_before, (
            "receiver preview must not write projects"
        )
        assert client.get("/api/papers").json() == papers_before, (
            "receiver preview must not write papers"
        )
        assert p_thin["mode"] == "new"
        assert len(p_thin["results"]) == 3
        assert all(s["state"] == "missing" for s in p_thin["sources"])
        r_thin = upload(client, no_pdf_bytes, digest=p_thin["digest"], filename="no-pdf.zip")
        assert r_thin["mode"] == "new" and r_thin["added"] == 0
        project_id = r_thin["id"]

        after_thin = call(client, "read", {"id": project_id}).json()
        assert len(after_thin["missing"]) == 3, (
            f"expected 3 missing PDFs, got {after_thin['missing']}"
        )
        assert len(after_thin["results"]) == 3
        first_entry = after_thin["project"]["entries"][0]
        locate_missing_resp = client.post(
            GROUPS + "locate",
            json={
                "paper_id": first_entry["paper_id"],
                "page": first_entry["page"],
                "excerpt": first_entry["excerpt"],
            },
            headers=ORIGIN,
        )
        assert locate_missing_resp.status_code in (404, 422), (
            f"expected 404/422 when PDF missing, got {locate_missing_resp.status_code}"
        )

        # Verify reading, CSV export, arithmetic recalculation, and PDF/DOCX export WITHOUT PDFs.
        ver_thin = {"id": project_id, "revision": after_thin["revision"]}
        result_ids = [r["id"] for r in after_thin["results"]]
        public_summary = next(r for r in after_thin["results"] if r["origin"] == "public")
        curve_summary = next(r for r in after_thin["results"] if r["origin"] == "simulated")
        assert public_summary["id"] != curve_summary["id"]
        assert public_summary["plot_count"] == 2 and public_summary["point_count"] == 15
        assert curve_summary["plot_count"] == 1

        curve_detail = call(
            client, "results/read", {**ver_thin, "result_id": curve_summary["id"]}
        ).json()
        public_detail = call(
            client, "results/read", {**ver_thin, "result_id": public_summary["id"]}
        ).json()
        for blob in (
            json.dumps(curve_detail, ensure_ascii=False),
            json.dumps(public_detail, ensure_ascii=False),
        ):
            assert PRIVATE_NOTE not in blob, "private note leaked to receiver"
            assert PRIVATE_COL not in blob, "unselected column leaked to receiver"

        # Public Table 3 separated into dual-Y (V, mA) + single curve (W): 10 + 5 = 15 points.
        assert len(public_detail["result"]["plots"]) == 2
        vi_plot = next(p for p in public_detail["result"]["plots"] if len(p["series"]) == 2)
        power_plot = next(p for p in public_detail["result"]["plots"] if len(p["series"]) == 1)
        assert vi_plot["axes"]["left"]["title"] == "Voltage (V)"
        assert vi_plot["axes"]["right"]["title"] == "Current (mA)"
        assert power_plot["axes"]["left"]["title"] == "Stated Power (W)"
        assert all(len(s["points"]) == 5 for s in vi_plot["series"])
        assert len(power_plot["series"][0]["points"]) == 5

        vi_csv_resp = call(
            client,
            "results/file",
            {
                **ver_thin,
                "result_id": public_summary["id"],
                "format": "csv",
                "plot_id": vi_plot["plot_id"],
            },
        )
        assert PRIVATE_COL not in vi_csv_resp.text and PRIVATE_NOTE not in vi_csv_resp.text
        vi_csv_rows = list(csv.DictReader(StringIO(vi_csv_resp.text.lstrip("\ufeff"))))
        assert len(vi_csv_rows) == 10, f"expected 10 dual-Y CSV rows, got {len(vi_csv_rows)}"
        assert all(row["data_origin"] == "public" for row in vi_csv_rows)

        power_csv_resp = call(
            client,
            "results/file",
            {
                **ver_thin,
                "result_id": public_summary["id"],
                "format": "csv",
                "plot_id": power_plot["plot_id"],
            },
        )
        assert PRIVATE_COL not in power_csv_resp.text and PRIVATE_NOTE not in power_csv_resp.text
        power_csv_rows = list(csv.reader(StringIO(power_csv_resp.text.lstrip("\ufeff"))))
        assert power_csv_rows[0] == ["Wind speed (m/s)", "Stated Power (W)", "data_origin"]
        assert len(power_csv_rows) == 6, (
            f"expected header + 5 power rows, got {len(power_csv_rows)}"
        )
        assert all(r[2] == "public" for r in power_csv_rows[1:])

        by_col: dict[str, dict[Decimal, Decimal]] = {"Stated Power (W)": {}}
        for row in vi_csv_rows:
            assert row["x_column"] == "Wind speed (m/s)"
            by_col.setdefault(row["y_column"], {})[Decimal(row["x"])] = Decimal(row["y"])
        for row in power_csv_rows[1:]:
            by_col["Stated Power (W)"][Decimal(row[0])] = Decimal(row[1])
        assert set(by_col) == {"Voltage (V)", "Current (mA)", "Stated Power (W)"}
        assert all(len(pts) == 5 for pts in by_col.values())
        public_csv_total_rows = len(vi_csv_rows) + (len(power_csv_rows) - 1)
        assert public_csv_total_rows == 15

        expected_t3 = {
            Decimal("3.06"): (Decimal("0.32508"), Decimal("0.3250"), Decimal("0.00008")),
            Decimal("3.57"): (Decimal("0.67570"), Decimal("0.6757"), Decimal("0.00000")),
            Decimal("4.13"): (Decimal("0.58500"), Decimal("0.5850"), Decimal("0.00000")),
            Decimal("5.36"): (Decimal("1.24740"), Decimal("1.2474"), Decimal("0.00000")),
            Decimal("5.68"): (Decimal("2.77488"), Decimal("2.7748"), Decimal("0.00008")),
        }
        recomputed_t3: list[dict[str, str]] = []
        assert set(by_col["Voltage (V)"]) == set(expected_t3)
        for speed in sorted(expected_t3):
            v_val = by_col["Voltage (V)"][speed]
            c_ma = by_col["Current (mA)"][speed]
            stated = by_col["Stated Power (W)"][speed]
            recalc = v_val * (c_ma / Decimal(1000))
            diff = recalc - stated
            exp_recalc, exp_stated, exp_diff = expected_t3[speed]
            assert recalc == exp_recalc, f"speed {speed}: expected {exp_recalc}, got {recalc}"
            assert stated == exp_stated, (
                f"speed {speed}: expected stated {exp_stated}, got {stated}"
            )
            assert diff == exp_diff, f"speed {speed}: expected diff {exp_diff}, got {diff}"
            recomputed_t3.append(
                {
                    "speed": str(speed),
                    "voltage_v": str(v_val),
                    "current_ma": str(c_ma),
                    "stated_w": str(stated),
                    "recalculated_w": str(recalc),
                    "diff_w": str(diff),
                }
            )

        # Simulated plot CSV: keep clearly separate and verify exact 3 X,Y pairs.
        plot_id = curve_detail["result"]["plots"][0]["plot_id"]
        csv_resp = call(
            client,
            "results/file",
            {**ver_thin, "result_id": curve_summary["id"], "format": "csv", "plot_id": plot_id},
        )
        csv_rows = list(csv.reader(StringIO(csv_resp.text.lstrip("\ufeff"))))
        assert csv_rows[0] == ["x", "y", "data_origin"], f"unexpected sim header: {csv_rows[0]}"
        assert len(csv_rows) == 4, f"expected header + 3 points, got {len(csv_rows)}"
        sim_pairs = [(Decimal(r[0]), Decimal(r[1])) for r in csv_rows[1:]]
        assert sim_pairs == [
            (Decimal(1), Decimal("10.5")),
            (Decimal(2), Decimal("21.0")),
            (Decimal(3), Decimal("31.5")),
        ], f"unexpected simulated X,Y pairs: {sim_pairs}"
        assert all(r[2] == "simulated" for r in csv_rows[1:])
        assert PRIVATE_COL not in csv_resp.text and PRIVATE_NOTE not in csv_resp.text

        pdf_resp = call(
            client,
            "results/file",
            {**ver_thin, "result_id": public_summary["id"], "format": "pdf"},
        )
        assert pdf_resp.content.startswith(b"%PDF")

        docx_resp = call(
            client,
            "results/file",
            {**ver_thin, "result_id": curve_summary["id"], "format": "docx"},
        )
        with ZipFile(BytesIO(docx_resp.content), "r") as doc:
            xml_bytes = doc.read("word/document.xml")
            ElementTree.fromstring(xml_bytes)
            assert PRIVATE_NOTE not in xml_bytes.decode("utf-8")

        # 3. Import full.zip: supplement PDFs and verify reading evidence.
        p_full = upload(client, full_bytes, filename="full.zip")
        assert p_full["mode"] == "existing"
        assert all(s["state"] == "new" for s in p_full["sources"])
        r_full = upload(client, full_bytes, digest=p_full["digest"], filename="full.zip")
        assert r_full["mode"] == "existing" and r_full["id"] == project_id and r_full["added"] == 3

        after_full = call(client, "read", {"id": project_id}).json()
        assert after_full["missing"] == [] and after_full["unmatched"] == []
        entry_locations = locate_all_entries(client, after_full)

        # 4. Write traceable review & follow-up, accept all reading tasks.
        for row in after_full["project"]["entries"]:
            row["checked"] = True

        target_record = next(
            (r for r in after_full["project"]["records"] if r.get("status") == "open"),
            after_full["project"]["records"][0],
        )
        target_record_id = target_record["id"]
        target_record.setdefault("updates", []).append(
            {
                "date": date.today().isoformat(),
                "author": SUCCESSOR_A,
                "note": FOLLOWUP_NOTE,
                "resolved": False,
            }
        )

        new_record_id = uuid4().hex
        after_full["project"]["records"].append(
            {
                "id": new_record_id,
                "date": date.today().isoformat(),
                "author": SUCCESSOR_A,
                "kind": "progress",
                "title": REVIEW_TITLE,
                "observation": REVIEW_OBS,
                "cause": "表列数值按四位小数舍入。",
                "action": REVIEW_ACTION,
                "pending": True,
                "entry_ids": [row["id"] for row in after_full["project"]["entries"]],
                "updates": [],
            }
        )

        saved = call(
            client,
            "save",
            {"project": after_full["project"], "revision": after_full["revision"]},
        ).json()
        assert all(r["checked"] and r["accepted_at"] for r in saved["project"]["entries"])

    # 5. Reopen receiver in a fresh app instance, verify persistence, and export v3 reply.zip.
    with TestClient(create_app(db_path), base_url=BASE) as reopened:
        projects = call(reopened, "list").json()
        assert len(projects) == 1 and projects[0]["id"] == project_id
        current = call(reopened, "read", {"id": project_id}).json()
        assert current["missing"] == [] and current["unmatched"] == []
        assert len(current["results"]) == 3
        assert all(r["checked"] and r["accepted_at"] for r in current["project"]["entries"])
        assert any(
            r["id"] == new_record_id
            and r["title"] == REVIEW_TITLE
            and r["action"] == REVIEW_ACTION
            and r.get("pending") is True
            for r in current["project"]["records"]
        )
        updated_rec = next(r for r in current["project"]["records"] if r["id"] == target_record_id)
        assert any(u["note"] == FOLLOWUP_NOTE for u in updated_rec["updates"])

        reply_bytes = call(
            reopened,
            "export",
            {
                "id": project_id,
                "revision": current["revision"],
                "include_pdf": False,
                "may_share": False,
                "result_ids": result_ids,
                "confirm_results": True,
            },
        ).content
        inspect_zip(reply_bytes, expected_attached=0, expected_sources=3, expected_results=3)
        (folder / "reply.zip").write_bytes(reply_bytes)

    return {
        "stage": "receiver",
        "ok": True,
        "project_id": project_id,
        "missing_before_full": 3,
        "locate_missing_status": locate_missing_resp.status_code,
        "without_pdf_results_checked": True,
        "without_pdf_public_csv_rows": public_csv_total_rows,
        "without_pdf_public_vi_rows": len(vi_csv_rows),
        "without_pdf_public_power_rows": len(power_csv_rows) - 1,
        "without_pdf_public_recomputed": recomputed_t3,
        "without_pdf_sim_csv_rows": len(csv_rows),
        "without_pdf_sim_pairs": [[str(x), str(y)] for x, y in sim_pairs],
        "without_pdf_pdf_size": len(pdf_resp.content),
        "without_pdf_docx_size": len(docx_resp.content),
        "missing_after_full": 0,
        "entry_locations": entry_locations,
        "new_record_id": new_record_id,
        "followup_record_id": target_record_id,
        "reopened_verified": True,
        "result_ids": result_ids,
        "outputs": {
            "reply.zip": {"size": len(reply_bytes), "sha256": sha256_bytes(reply_bytes)},
        },
    }


def tamper_zip(original: bytes, mode: str) -> bytes:
    with ZipFile(BytesIO(original), "r") as zf:
        files = {name: zf.read(name) for name in zf.namelist()}
    if mode == "manifest":
        data = json.loads(files[group_package.MANIFEST])
        data["document"]["project"]["name"] += "（已篡改）"
        files[group_package.MANIFEST] = json.dumps(data, ensure_ascii=False).encode("utf-8")
    elif mode == "report":
        files[group_package.REPORT] = b"tampered report"
    elif mode == "extra":
        files["../evil.txt"] = b"unauthorized"
    elif mode == "pdf":
        pdf_key = next(k for k in files if k.endswith(".pdf"))
        files[pdf_key] += b"tampered"
    elif mode == "result":
        res_key = next(k for k in files if k.startswith("results/") and k.endswith(".json"))
        res_data = json.loads(files[res_key])
        res_data["lesson"] = "已篡改成果"
        files[res_key] = json.dumps(res_data, ensure_ascii=False).encode("utf-8")
    else:
        raise ValueError(f"unknown tamper mode: {mode}")

    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_STORED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return out.getvalue()


def run_return(folder: Path) -> dict[str, Any]:
    reply_path = folder / "reply.zip"
    no_pdf_path = folder / "no-pdf.zip"
    full_path = folder / "full.zip"
    sender_ev_path = folder / "evidence-sender.json"
    assert reply_path.is_file(), f"Missing return package: {reply_path}"
    assert no_pdf_path.is_file(), f"Missing original no-pdf.zip: {no_pdf_path}"
    assert full_path.is_file(), f"Missing original full.zip: {full_path}"
    assert sender_ev_path.is_file(), f"Missing sender evidence: {sender_ev_path}"

    reply_bytes = reply_path.read_bytes()
    no_pdf_bytes = no_pdf_path.read_bytes()
    full_bytes = full_path.read_bytes()
    sender_ev = json.loads(sender_ev_path.read_text(encoding="utf-8"))
    handover_id = sender_ev["handover_project_id"]

    db_path = folder / "sender.db"
    with TestClient(create_app(db_path), base_url=BASE) as client:
        before_list = call(client, "list").json()
        assert len(before_list) == 2, f"expected 2 projects before return, got {len(before_list)}"
        original_handover = call(client, "read", {"id": handover_id}).json()

        # 1. Preview reply.zip: verify diff, v3 results, and no write.
        preview = upload(client, reply_bytes, filename="reply.zip")
        assert preview["mode"] == "copy", f"expected copy mode, got {preview['mode']}"
        assert len(preview["results"]) == 3
        diff_text = "\n".join(preview["differences"])
        assert preview["differences"], "expected non-empty return differences"
        assert REVIEW_TITLE in diff_text, f"missing review title in diff: {diff_text}"
        assert FOLLOWUP_NOTE in diff_text, f"missing follow-up note in diff: {diff_text}"
        assert len(call(client, "list").json()) == 2, "preview must not create copy"

        # 2. Import reply.zip: saved as copy, original unchanged.
        imported = upload(client, reply_bytes, digest=preview["digest"], filename="reply.zip")
        assert imported["mode"] == "copy" and imported["id"] != handover_id
        copy_id = imported["id"]
        assert len(call(client, "list").json()) == 3
        assert call(client, "read", {"id": handover_id}).json() == original_handover
        copy_detail = call(client, "read", {"id": copy_id}).json()
        assert copy_detail["missing"] == []
        assert len(copy_detail["results"]) == 3
        assert all(r["checked"] and r["accepted_at"] for r in copy_detail["project"]["entries"])
        assert any(
            r["title"] == REVIEW_TITLE and r["action"] == REVIEW_ACTION and r.get("pending") is True
            for r in copy_detail["project"]["records"]
        )

        # 3. Duplicate import: idempotent.
        dup = upload(client, reply_bytes, digest=preview["digest"], filename="reply.zip")
        assert dup["mode"] == "existing" and dup["id"] == copy_id and dup["added"] == 0
        assert len(call(client, "list").json()) == 3

    # 4. Restart and re-import: still idempotent, no duplicate.
    with TestClient(create_app(db_path), base_url=BASE) as restarted:
        assert len(call(restarted, "list").json()) == 3
        again = upload(restarted, reply_bytes, digest=preview["digest"], filename="reply.zip")
        assert again["mode"] == "existing" and again["id"] == copy_id and again["added"] == 0
        assert len(call(restarted, "list").json()) == 3

        # 5. Swap (digest mismatch) rejected with 409.
        upload(
            restarted, no_pdf_bytes, digest=preview["digest"], status=409, filename="swapped.zip"
        )

        # 6. Tampered packages rejected with 422 without side effects.
        tamper_results = {}
        for mode, source_bytes in (
            ("manifest", reply_bytes),
            ("report", reply_bytes),
            ("extra", reply_bytes),
            ("result", reply_bytes),
            ("pdf", full_bytes),
        ):
            bad = tamper_zip(source_bytes, mode)
            upload(restarted, bad, status=422, filename=f"tampered-{mode}.zip")
            upload(
                restarted,
                bad,
                digest=sha256_bytes(bad),
                status=422,
                filename=f"tampered-{mode}.zip",
            )
            tamper_results[mode] = 422

        assert len(call(restarted, "list").json()) == 3
        assert call(restarted, "read", {"id": handover_id}).json() == original_handover

    return {
        "stage": "return",
        "ok": True,
        "handover_project_id": handover_id,
        "copy_project_id": copy_id,
        "original_unchanged": True,
        "returned_results_count": 3,
        "differences_count": len(preview["differences"]),
        "duplicate_import_idempotent": True,
        "restart_import_idempotent": True,
        "swap_rejected_status": 409,
        "tamper_rejected_statuses": tamper_results,
    }


def run_check_receiver(folder: Path) -> dict[str, Any]:
    db_path = folder / "receiver.db"
    assert db_path.is_file(), f"Missing receiver DB: {db_path}"
    ev_path = folder / "evidence-receiver.json"
    prev_ev = json.loads(ev_path.read_text(encoding="utf-8")) if ev_path.is_file() else None

    with TestClient(create_app(db_path), base_url=BASE) as client:
        projects = call(client, "list").json()
        assert len(projects) == 1, f"expected 1 project in receiver DB, got {len(projects)}"
        project_id = projects[0]["id"]
        if prev_ev:
            assert project_id == prev_ev["project_id"]

        detail = call(client, "read", {"id": project_id}).json()
        assert detail["missing"] == [] and detail["unmatched"] == []
        assert len(detail["project"]["entries"]) == 5
        assert len(detail["results"]) == 3
        assert all(r["checked"] and r["accepted_at"] for r in detail["project"]["entries"])
        assert any(r["title"] == REVIEW_TITLE for r in detail["project"]["records"])
        assert any(
            any(u["note"] == FOLLOWUP_NOTE for u in r.get("updates", []))
            for r in detail["project"]["records"]
        )
        entry_locations = locate_all_entries(client, detail)

        reply_matches = None
        reply_path = folder / "reply.zip"
        if reply_path.is_file():
            p_reply = upload(client, reply_path.read_bytes(), filename="reply.zip")
            assert p_reply["mode"] == "existing", (
                f"expected reply.zip to match receiver DB, got {p_reply['mode']}"
            )
            reply_matches = True

    return {
        "stage": "check-receiver",
        "ok": True,
        "project_id": project_id,
        "projects_count": 1,
        "missing_count": 0,
        "unmatched_count": 0,
        "checked_entries": 5,
        "results_count": len(detail["results"]),
        "entry_locations": entry_locations,
        "reply_zip_matches_db": reply_matches,
    }


STAGES: dict[str, Callable[[Path], dict[str, Any]]] = {
    "sender": run_sender,
    "receiver": run_receiver,
    "return": run_return,
    "check-receiver": run_check_receiver,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Paper2Lab offline handover & v3 results QA script"
    )
    parser.add_argument("--folder", type=Path, required=True, help="Sole read/write directory")
    parser.add_argument("--stage", choices=list(STAGES), required=True, help="Acceptance stage")
    args = parser.parse_args(argv)

    folder = args.folder.resolve()
    assert folder.is_dir(), f"--folder must be an existing directory: {folder}"

    evidence = STAGES[args.stage](folder)
    out = write_evidence(folder, args.stage, evidence)
    print(f"PASS [{args.stage}] -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
