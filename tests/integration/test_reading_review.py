"""Contract tests for background AI reading auto-save, local review, and retry."""

import json
import re
import secrets
import time
from io import BytesIO
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from backend import ai_client
from backend.main import create_app

URL = "http://127.0.0.1"
ORIGIN = {"Origin": URL}
FIRST = "Simulated power was 12 mW."
SECOND = "Simulated rotor speed was 1430 rpm."
THIRD = "Simulated scale factor was 0.72."
HEX64 = re.compile(r"^[0-9a-f]{64}$")


@pytest.fixture
def database(tmp_path):
    return tmp_path / "review.db"


@pytest.fixture
def client(database, monkeypatch):
    calls = []

    def offline(*args, **kwargs):
        calls.append((args, kwargs))
        pytest.fail("Unexpected model request")

    monkeypatch.setattr(ai_client, "extract", offline)
    with TestClient(create_app(database), base_url=URL) as session:
        yield session
    assert calls == []


@pytest.fixture
def paper(client):
    return _upload_paper(client, "example.pdf", [FIRST, SECOND, THIRD])


def _upload_paper(client, filename: str, lines: list[str]) -> str:
    buf = BytesIO()
    pdf = Canvas(buf, invariant=1)
    pdf.setTitle("Local paper")
    pdf.drawString(30, 600, "First page local text.")
    pdf.showPage()
    for index, text in enumerate(lines):
        pdf.drawString(30, 600 - index * 25, text)
    pdf.save()
    res = client.post("/api/papers", files={"file": (filename, buf.getvalue())})
    assert res.status_code == 200
    return res.json()["paper_id"]


def _auth():
    return {**ORIGIN, "Authorization": "Bearer " + secrets.token_hex(18)}


def _parse(client, paper_id: str, headers=None, **extra):
    body = {
        "paper_id": paper_id,
        "provider": "gemini",
        "model": "chosen-model",
        "start_page": 2,
        "end_page": 2,
        "consent": True,
        **extra,
    }
    return client.post("/_ai/parse", json=body, headers=headers or _auth())


def _status(client, paper_id: str, include_result: bool = False):
    res = client.post(
        "/_ai/parse/status",
        json={"paper_id": paper_id, "include_result": include_result},
        headers=ORIGIN,
    )
    assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
    return res


def _read(client, paper_id: str):
    return client.post("/_ai/reading/read", json={"paper_id": paper_id}, headers=ORIGIN)


def _update(client, paper_id: str, revision: str, note_id: str, action: str, **extra):
    payload = {"paper_id": paper_id, "revision": revision, "id": note_id, "action": action, **extra}
    return client.post("/_ai/reading/update", json=payload, headers=ORIGIN)


def _retry(client, paper_id: str, task_id: str):
    return client.post(
        "/_ai/reading/retry", json={"paper_id": paper_id, "task_id": task_id}, headers=ORIGIN
    )


def _by_id(snapshot: dict, note_id: str) -> dict:
    return next(n for n in snapshot["notes"] if n["id"] == note_id)


def _wait_task_done(client, paper_id: str, include_result: bool = True, timeout: float = 3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        res = _status(client, paper_id, include_result=include_result)
        task = res.json()["task"]
        if task is not None and task["state"] != "running":
            return res
        time.sleep(0.01)
    pytest.fail(f"Background task for {paper_id} did not finish within {timeout}s")


def _wait_saved_notes(client, paper_id: str, min_count: int = 1, timeout: float = 3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        res = _read(client, paper_id)
        assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
        data = res.json()
        if len(data["notes"]) >= min_count:
            return data
        time.sleep(0.01)
    pytest.fail(f"Auto-saved reading notes for {paper_id} did not appear within {timeout}s")


def _reading_files(database: Path) -> list[Path]:
    return sorted(database.parent.glob("*.readings/*.json"))


def test_background_reading_auto_saves_without_polling_persists_across_restart_and_isolates_papers(
    client, paper, database, monkeypatch
):
    other_paper = _upload_paper(client, "other.pdf", ["Simulated voltage was 5.0 V."])
    original_db = database.read_bytes()
    headers = _auth()
    secret = headers["Authorization"].split()[1]
    instruction = "只看功率与转速"
    finished = Event()

    def simulated(provider, model, key, lines, **kwargs):
        assert kwargs.get("purpose") == "science"
        finished.set()
        return {
            "items": [
                {"kind": "claim", "page": 2, "first": 1, "last": 1, "point": "测得功率 12 mW。"}
            ]
        }

    monkeypatch.setattr(ai_client, "extract", simulated)
    submit = _parse(
        client, paper, headers=headers, purpose="science", background=True, instruction=instruction
    )
    assert submit.status_code == 202 and submit.headers["cache-control"] == "no-store"
    assert finished.wait(timeout=3.0)

    # Without calling /_ai/parse/status first, the server must auto-save on completion.
    snapshot = _wait_saved_notes(client, paper, min_count=1)
    assert snapshot["paper_id"] == paper and HEX64.fullmatch(snapshot["revision"])
    assert len(snapshot["notes"]) == 1
    note = snapshot["notes"][0]
    assert HEX64.fullmatch(note["id"]) and note["purpose"] == "science"
    assert (note["page"], note["first"], note["last"]) == (2, 1, 1)
    assert note["kind"] == "claim" and note["quote"] == FIRST
    assert note["point"] == "测得功率 12 mW。" and note["text"] == "测得功率 12 mW。"
    assert note["edited"] is False and note["status"] == "pending_review"
    assert isinstance(note["broad"], bool) and note["label"]

    # include_result=False omits result body while exposing reading_saved=True.
    brief = _wait_task_done(client, paper, include_result=False).json()["task"]
    assert brief["reading_saved"] is True and "result" not in brief

    # include_result=True carries reading_review and passages without leaking secrets.
    status_res = _status(client, paper, include_result=True)
    assert secret not in status_res.text and instruction not in status_res.text
    task = status_res.json()["task"]
    assert task["reading_saved"] is True
    assert task["result"]["reading_review"] == {"saved": True, "ids": [note["id"]]}
    assert task["result"]["passages"][0]["quote"] == FIRST

    # Stored in <db>.readings/*.json without mutating SQLite, isolated per paper.
    assert _reading_files(database)
    assert database.read_bytes() == original_db
    other_read = _read(client, other_paper)
    assert other_read.status_code == 200
    assert other_read.json() == {"paper_id": other_paper, "revision": "", "notes": []}

    # Restarting the app on the same database path reads back the exact saved snapshot.
    with TestClient(create_app(database), base_url=URL) as restarted:
        reloaded = _read(restarted, paper)
        assert reloaded.status_code == 200 and reloaded.json() == snapshot


def test_sync_preview_and_non_reading_background_do_not_auto_save(
    client, paper, database, monkeypatch
):
    original_db = database.read_bytes()

    def simulated(provider, model, key, lines, **kwargs):
        if kwargs.get("purpose", "extract") in {"science", "humanities"}:
            return {
                "items": [
                    {"kind": "claim", "page": 2, "first": 1, "last": 1, "point": "功率 12 mW"}
                ]
            }
        return {"items": [{"page": 2, "line": 2, "label": "speed", "value": "1430", "unit": "rpm"}]}

    monkeypatch.setattr(ai_client, "extract", simulated)

    # Synchronous science and humanities previews must not auto-save.
    for purpose in ("science", "humanities"):
        res = _parse(client, paper, purpose=purpose)
        assert res.status_code == 200 and res.json()["passages"]

    # Background extract must not auto-save and must omit reading_saved.
    bg_extract = _parse(client, paper, purpose="extract", background=True)
    assert bg_extract.status_code == 202
    extract_id = bg_extract.json()["task"]["task_id"]
    extract_brief = _wait_task_done(client, paper, include_result=False).json()["task"]
    assert "reading_saved" not in extract_brief and "result" not in extract_brief
    extract_full = _status(client, paper, include_result=True).json()["task"]
    assert "reading_saved" not in extract_full

    # Background science with empty passages must not create notes and must omit reading_saved.
    monkeypatch.setattr(ai_client, "extract", lambda *a, **kw: {"items": []})
    bg_empty = _parse(client, paper, purpose="science", background=True, replace_task_id=extract_id)
    assert bg_empty.status_code == 202
    empty_brief = _wait_task_done(client, paper, include_result=False).json()["task"]
    assert "reading_saved" not in empty_brief and "result" not in empty_brief
    empty_full = _status(client, paper, include_result=True).json()["task"]
    assert "reading_saved" not in empty_full

    read = _read(client, paper)
    assert read.status_code == 200
    assert read.json() == {"paper_id": paper, "revision": "", "notes": []}
    assert not _reading_files(database)
    assert database.read_bytes() == original_db


def test_reading_review_lifecycle_guards_and_conflict(client, paper, monkeypatch):
    def simulated(provider, model, key, lines, **kwargs):
        assert kwargs.get("purpose") == "humanities"
        return {
            "items": [
                {"kind": "claim", "page": 2, "first": 1, "last": 1, "point": "报告功率 12 mW。"},
                {"kind": "method", "page": 2, "first": 2, "last": 2, "point": "转速 9999 rpm。"},
            ]
        }

    monkeypatch.setattr(ai_client, "extract", simulated)
    assert _parse(client, paper, purpose="humanities", background=True).status_code == 202
    _wait_task_done(client, paper, include_result=True)

    snap = _read(client, paper).json()
    rev = snap["revision"]
    by_line = {n["first"]: n for n in snap["notes"]}
    valid_note, guarded_note = by_line[1], by_line[2]
    assert valid_note["point"] == "报告功率 12 mW。" and valid_note["text"] == "报告功率 12 mW。"
    assert guarded_note["point"] == "" and guarded_note["text"] == ""

    # Empty text (guarded unsupported number) cannot be verified directly.
    bad_verify = _update(client, paper, rev, guarded_note["id"], "verify")
    assert bad_verify.status_code in {409, 422} and bad_verify.json().get("detail")

    # Reject empty/null/overlong edits, unknown actions, text/null on non-edit, and read-only edits.
    base = {"paper_id": paper, "revision": rev, "id": valid_note["id"]}
    for bad_payload in (
        {**base, "action": "edit", "text": "   "},
        {**base, "action": "edit", "text": None},
        {**base, "action": "edit", "text": "x" * 601},
        {**base, "action": "edit"},
        {**base, "action": "verify", "text": "extra"},
        {**base, "action": "verify", "text": None},
        {**base, "action": "reopen", "text": None},
        {**base, "action": "delete"},
        {**base, "action": "edit", "text": "ok", "quote": "forged"},
        {**base, "action": "edit", "text": "ok", "page": 1},
        {**base, "action": "edit", "text": "ok", "first": 2},
        {**base, "action": "edit", "text": "ok", "last": 3},
        {**base, "action": "edit", "text": "ok", "point": "forged"},
        {**base, "action": "edit", "text": "ok", "status": "verified"},
        {**base, "action": "edit", "text": "ok", "edited": False},
    ):
        err = client.post("/_ai/reading/update", json=bad_payload, headers=ORIGIN)
        assert err.status_code == 422 and err.json().get("detail")

    # Edit trims text, sets edited=True, keeps pending_review, and preserves read-only fields.
    edited = _update(client, paper, rev, valid_note["id"], "edit", text="  人工修订：功率 12 mW  ")
    assert edited.status_code == 200
    snap2 = edited.json()
    assert snap2["revision"] != rev
    n1 = _by_id(snap2, valid_note["id"])
    assert n1["text"] == "人工修订：功率 12 mW" and n1["edited"] is True
    assert n1["status"] == "pending_review"
    assert n1["quote"] == FIRST and n1["point"] == valid_note["point"]

    # Stale revision returns 409 with detail and does not overwrite.
    stale = _update(client, paper, rev, valid_note["id"], "edit", text="旧版本覆盖")
    assert stale.status_code == 409 and stale.json().get("detail")
    assert _read(client, paper).json() == snap2

    # Verify -> edit reverts to pending_review -> verify -> reopen -> reject -> reopen -> reset.
    verified = _update(client, paper, snap2["revision"], n1["id"], "verify").json()
    assert _by_id(verified, n1["id"])["status"] == "verified"

    re_edited = _update(
        client, paper, verified["revision"], n1["id"], "edit", text="二次修订"
    ).json()
    assert _by_id(re_edited, n1["id"])["status"] == "pending_review"

    verified2 = _update(client, paper, re_edited["revision"], n1["id"], "verify").json()
    reopened = _update(client, paper, verified2["revision"], n1["id"], "reopen").json()
    assert _by_id(reopened, n1["id"])["status"] == "pending_review"

    rejected = _update(client, paper, reopened["revision"], n1["id"], "reject").json()
    assert _by_id(rejected, n1["id"])["status"] == "rejected"

    edit_rejected = _update(
        client, paper, rejected["revision"], n1["id"], "edit", text="剔除后直接编辑"
    )
    assert edit_rejected.status_code in {409, 422} and edit_rejected.json().get("detail")

    restored = _update(client, paper, rejected["revision"], n1["id"], "reopen").json()
    assert _by_id(restored, n1["id"])["status"] == "pending_review"

    reset = _update(client, paper, restored["revision"], n1["id"], "reset").json()
    n1_reset = _by_id(reset, n1["id"])
    assert n1_reset["text"] == valid_note["point"] and n1_reset["edited"] is False
    assert n1_reset["status"] == "pending_review"

    # Guarded empty-point note can be manually edited and then verified.
    g_edit = _update(
        client, paper, reset["revision"], guarded_note["id"], "edit", text="人工补充：转速 1430 rpm"
    ).json()
    g_verify = _update(client, paper, g_edit["revision"], guarded_note["id"], "verify").json()
    g_final = _by_id(g_verify, guarded_note["id"])
    assert g_final["text"] == "人工补充：转速 1430 rpm" and g_final["status"] == "verified"


def test_wrong_unit_and_context_dependent_notes_keep_empty_point_across_restart_until_manual_edit(
    client, paper, database, monkeypatch
):
    monkeypatch.setattr(
        ai_client,
        "extract",
        lambda *a, **kw: {
            "items": [
                {"kind": "claim", "page": 2, "first": 1, "last": 1, "point": "测得功率 12 W。"},
                {"kind": "method", "page": 2, "first": 2, "last": 2, "point": "比例系数 0.72。"},
            ]
        },
    )
    assert _parse(client, paper, purpose="science", background=True).status_code == 202
    _wait_task_done(client, paper, include_result=True)

    # Restart app and verify wrong-unit and context-dependent notes keep empty point & context.
    with TestClient(create_app(database), base_url=URL) as restarted:
        snap = _read(restarted, paper).json()
        by_line = {n["first"]: n for n in snap["notes"]}
        unit_note, ctx_note = by_line[1], by_line[2]

        assert unit_note["quote"] == FIRST
        assert unit_note["point"] == "" and unit_note["text"] == ""
        assert "context_point" not in unit_note

        assert ctx_note["quote"] == SECOND
        assert ctx_note["point"] == "" and ctx_note["text"] == ""
        assert (
            ctx_note["context_point"] == "比例系数 0.72。" and ctx_note["context_side"] == "after"
        )

        # Neither can be verified before manual editing.
        for note in (unit_note, ctx_note):
            err = _update(restarted, paper, snap["revision"], note["id"], "verify")
            assert err.status_code in {409, 422} and err.json().get("detail")

        # Manual edit enables verification for both.
        rev = snap["revision"]
        for note, manual in (
            (unit_note, "人工更正：功率 12 mW"),
            (ctx_note, "结合下文：系数 0.72"),
        ):
            ed = _update(restarted, paper, rev, note["id"], "edit", text=manual).json()
            vf = _update(restarted, paper, ed["revision"], note["id"], "verify").json()
            rev = vf["revision"]
            saved = _by_id(vf, note["id"])
            assert saved["text"] == manual and saved["status"] == "verified"


def test_reparse_same_anchor_preserves_human_decision_and_merges_new_notes(
    client, paper, monkeypatch
):
    monkeypatch.setattr(
        ai_client,
        "extract",
        lambda *a, **kw: {
            "items": [{"kind": "claim", "page": 2, "first": 1, "last": 1, "point": "初始功率解读"}]
        },
    )
    first = _parse(client, paper, purpose="science", background=True)
    assert first.status_code == 202
    first_task_id = first.json()["task"]["task_id"]
    _wait_task_done(client, paper, include_result=True)

    snap = _read(client, paper).json()
    note_id = snap["notes"][0]["id"]
    edited = _update(
        client, paper, snap["revision"], note_id, "edit", text="人工定稿：功率 12 mW"
    ).json()
    verified = _update(client, paper, edited["revision"], note_id, "verify").json()
    assert verified["notes"][0]["status"] == "verified"

    # Re-parse same anchor (line 1) with new AI text + a new anchor (line 2).
    monkeypatch.setattr(
        ai_client,
        "extract",
        lambda *a, **kw: {
            "items": [
                {"kind": "claim", "page": 2, "first": 1, "last": 1, "point": "新的AI功率解读"},
                {"kind": "method", "page": 2, "first": 2, "last": 2, "point": "转速 1430 rpm"},
            ]
        },
    )
    second = _parse(
        client, paper, purpose="science", background=True, replace_task_id=first_task_id
    )
    assert second.status_code == 202
    _wait_task_done(client, paper, include_result=True)

    merged = _read(client, paper).json()
    assert len(merged["notes"]) == 2
    by_line = {n["first"]: n for n in merged["notes"]}
    assert by_line[1]["id"] == note_id and by_line[1]["text"] == "人工定稿：功率 12 mW"
    assert by_line[1]["edited"] is True and by_line[1]["status"] == "verified"
    assert by_line[2]["quote"] == SECOND and by_line[2]["status"] == "pending_review"


def test_disk_failure_keeps_preview_and_original_file_and_retry_recovers_without_model(
    client, paper, database, monkeypatch
):
    from backend import reading_drafts

    monkeypatch.setattr(
        ai_client,
        "extract",
        lambda *a, **kw: {
            "items": [{"kind": "claim", "page": 2, "first": 1, "last": 1, "point": "功率 12 mW"}]
        },
    )
    first = _parse(client, paper, purpose="science", background=True)
    assert first.status_code == 202
    first_id = first.json()["task"]["task_id"]
    _wait_task_done(client, paper, include_result=True)
    files = _reading_files(database)
    assert len(files) == 1
    original_file_bytes = files[0].read_bytes()

    # Simulate atomic replace failure on disk during second background parse.
    def fail_replace(src, dst):
        raise OSError("simulated disk error")

    with monkeypatch.context() as patch:
        patch.setattr(reading_drafts.os, "replace", fail_replace)
        patch.setattr(
            ai_client,
            "extract",
            lambda *a, **kw: {
                "items": [
                    {"kind": "method", "page": 2, "first": 2, "last": 2, "point": "转速 1430 rpm"}
                ]
            },
        )
        headers = _auth()
        secret = headers["Authorization"].split()[1]
        instruction = "只看转速"
        second = _parse(
            client,
            paper,
            headers=headers,
            purpose="science",
            background=True,
            replace_task_id=first_id,
            instruction=instruction,
        )
        assert second.status_code == 202
        second_id = second.json()["task"]["task_id"]

        brief = _wait_task_done(client, paper, include_result=False).json()["task"]
        assert brief["reading_saved"] is False and "result" not in brief

        status_res = _status(client, paper, include_result=True)
        assert secret not in status_res.text and instruction not in status_res.text
        task = status_res.json()["task"]
        assert task["reading_saved"] is False
        result = task["result"]
        assert result["passages"][0]["quote"] == SECOND
        assert result["reading_review"]["saved"] is False
        assert (
            isinstance(result["reading_review"]["error"], str) and result["reading_review"]["error"]
        )
        assert files[0].read_bytes() == original_file_bytes

    # os.replace is restored; forbid any model call and verify retry recovers locally.
    retry_calls = []

    def forbid_model(*a, **kw):
        retry_calls.append((a, kw))
        pytest.fail("Retry called model")

    monkeypatch.setattr(ai_client, "extract", forbid_model)

    bad_retry = _retry(client, paper, "0" * 32)
    assert bad_retry.status_code in {404, 409, 422} and bad_retry.json().get("detail")

    recovered = _retry(client, paper, second_id)
    assert recovered.status_code == 200 and recovered.headers["cache-control"] == "no-store"
    data = recovered.json()
    assert data["paper_id"] == paper and HEX64.fullmatch(data["revision"])
    assert {n["first"] for n in data["notes"]} == {1, 2}
    assert _read(client, paper).json() == data
    assert retry_calls == []

    # After retry recovery, status reports reading_saved=True (both with and without result).
    after_brief = _status(client, paper, include_result=False).json()["task"]
    assert after_brief["reading_saved"] is True and "result" not in after_brief
    after_full = _status(client, paper, include_result=True).json()["task"]
    assert after_full["reading_saved"] is True
    assert after_full["result"]["reading_review"]["saved"] is True


def test_reading_endpoints_enforce_origin_and_forbid_credentials(client, paper):
    cases = (
        ("/_ai/reading/read", {"paper_id": paper}),
        (
            "/_ai/reading/update",
            {"paper_id": paper, "revision": "", "id": "0" * 64, "action": "reopen"},
        ),
        ("/_ai/reading/retry", {"paper_id": paper, "task_id": "0" * 32}),
    )
    for path, payload in cases:
        assert client.post(path, json=payload).status_code == 403
        assert (
            client.post(
                path, json=payload, headers={"Origin": "https://example.invalid"}
            ).status_code
            == 403
        )
        assert client.post(path, json=payload, headers=_auth()).status_code == 400
        assert (
            client.post(
                path, json=payload, headers={**ORIGIN, "x-api-key": "sk-test-12345678"}
            ).status_code
            == 400
        )
        assert (
            client.post(path, json={**payload, "api_key": "nope"}, headers=ORIGIN).status_code
            == 422
        )


def test_corrupted_invalid_and_mismatched_source_drafts_fail_safely_without_data_loss(
    client, paper, database, monkeypatch
):
    monkeypatch.setattr(
        ai_client,
        "extract",
        lambda *a, **kw: {
            "items": [{"kind": "claim", "page": 2, "first": 1, "last": 1, "point": "功率 12 mW"}]
        },
    )
    first = _parse(client, paper, purpose="science", background=True)
    assert first.status_code == 202
    first_id = first.json()["task"]["task_id"]
    _wait_task_done(client, paper, include_result=True)
    draft_file = _reading_files(database)[0]
    valid_payload = json.loads(draft_file.read_text(encoding="utf-8"))

    # 1) Corrupted JSON: read fails 422, background parse reports saved=False, file stays untouched.
    corrupt_bytes = b"{not-valid-json"
    draft_file.write_bytes(corrupt_bytes)
    bad_read = _read(client, paper)
    assert bad_read.status_code == 422 and bad_read.json().get("detail")
    assert draft_file.read_bytes() == corrupt_bytes

    second = _parse(client, paper, purpose="science", background=True, replace_task_id=first_id)
    assert second.status_code == 202
    task = _wait_task_done(client, paper, include_result=True).json()["task"]
    assert task["reading_saved"] is False
    assert task["result"]["reading_review"]["saved"] is False
    assert task["result"]["reading_review"]["error"]
    assert draft_file.read_bytes() == corrupt_bytes

    # 2) Invalid draft schema, duplicate entries, and source mismatch fail 422 without overwriting.
    for broken in (
        [{"invalid": True}],
        [valid_payload[0], valid_payload[0]],
        [{**valid_payload[0], "source": "0" * 64}],
    ):
        raw = json.dumps(broken).encode("utf-8")
        draft_file.write_bytes(raw)
        err = _read(client, paper)
        assert err.status_code == 422 and err.json().get("detail")
        assert draft_file.read_bytes() == raw
