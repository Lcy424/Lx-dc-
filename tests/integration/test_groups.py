"""Two independent workbenches, synthetic papers and no model or cloud calls."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from backend import group_package, store
from backend.main import create_app

BASE = "http://127.0.0.1"
ORIGIN = {"Origin": BASE}
URL = "/_groups/"
QUOTE = "The register cites a letter from the same archive."
WHY = "对照原信和登记簿，区分写信与登记日期。"


@pytest.fixture
def pair():
    with TemporaryDirectory() as root:
        paths = [Path(root) / f"desk{i}.db" for i in range(2)]
        with (
            TestClient(create_app(paths[0]), base_url=BASE) as first,
            TestClient(create_app(paths[1]), base_url=BASE) as second,
        ):
            yield first, second, paths


def call(client, route, data=None, status=200):
    response = client.post(URL + route, json=data or {}, headers=ORIGIN)
    assert response.status_code == status, response.text[:200]
    assert response.headers["Cache-Control"] == "no-store"
    return response


def upload(client, archive, digest=None, status=200, headers=ORIGIN):
    response = client.post(
        URL + ("preview" if digest is None else "import"),
        files={"file": ("sample.zip", archive, "application/zip")},
        data={} if digest is None else {"digest": digest},
        headers=headers,
    )
    assert response.status_code == status, response.text[:200]
    return response.json()


def transfer(client, archive):
    draft = upload(client, archive)
    return upload(client, archive, draft["digest"])


def synthetic(label="A"):
    stream = BytesIO()
    pdf = Canvas(stream, invariant=1)
    pdf.setTitle("Synthetic archive study")
    pdf.setAuthor("Demo")
    pdf.drawString(20, 500, "First page is unrelated.")
    pdf.showPage()
    pdf.drawString(20, 500, QUOTE)
    pdf.drawString(20, 460, "Edition " + label)
    pdf.save()
    return stream.getvalue()


def paper(client, label="A"):
    return client.post(
        "/api/papers", files={"file": ("private-filename.pdf", synthetic(label))}
    ).json()["paper_id"]


def setup(client, *, two=False):
    rows = [
        {
            "id": uuid4().hex,
            "paper_id": paper(client, label),
            "page": 2,
            "excerpt": QUOTE,
            "why": WHY,
            "kind": "evidence",
            "next": "回查信封",
            "caution": "日期有异议",
        }
        for label in ("AB" if two else "A")
    ]
    project = {
        "name": "历史档案",
        "lead": "周",
        "successor": "林",
        "note": "先读登记簿",
        "id": uuid4().hex,
        "entries": rows,
    }
    saved = call(client, "save", {"project": project, "revision": 0}).json()
    assert saved["revision"] == 1 and saved["missing"] == []
    return saved


def version(current):
    return {"id": current["project"]["id"], "revision": current["revision"]}


def save(client, current, status=200):
    return call(
        client, "save", {key: current[key] for key in ("project", "revision")}, status=status
    ).json()


def export(client, current, *, full=False):
    return call(
        client, "export", {**version(current), "include_pdf": full, "may_share": full}
    ).content


def study(current, kind="failure"):
    record = {
        "id": uuid4().hex,
        "date": "2024-02-29",
        "author": "校对员甲",
        "kind": kind,
        "title": "复刻件日期不一致",
        "observation": "两个版本相差一天。<img src=x>",
        "cause": "可能抄录了收件日期。",
        "action": "查验信封邮戳。",
        "pending": True,
        "entry_ids": [entry["id"] for entry in current["project"]["entries"]],
        "updates": [],
    }
    current["project"]["records"] = [record]
    return record


def graduation(data):
    return {
        **version(data),
        "name": "档案校勘 · 新一届",
        "lead": "林",
        "successor": "章",
        "assignments": {
            row["id"]: {"owner": row["successor"], "successor": "乙" if i else ""}
            for i, row in enumerate(data["project"]["entries"])
        },
        "action": "分别核对发件、收件记录。",
    }


def test_graduation_reassigns_explicit_recipients_and_preserves_archive(pair):
    first, second, _ = pair
    data = setup(first, two=True)
    for i, entry in enumerate(data["project"]["entries"]):
        entry["successor"] = "王" if i else ""
    data = save(first, data)
    study(data)["updates"].append(
        {"date": "2024-03-01", "author": "林", "note": "待查", "resolved": False}
    )
    for entry in data["project"]["entries"]:
        entry["checked"] = True
    data = save(first, data)
    assert all(r["accepted_at"] for r in data["project"]["entries"])
    archived = call(first, "archive", {**version(data), "archived": True}).json()
    request = graduation(archived)
    request["assignments"][archived["project"]["entries"][0]["id"]]["next"] = "核实收信人"
    fresh = call(first, "graduate", request).json()
    project = fresh["project"]
    assert fresh["revision"] == 1 and not fresh["archived"]
    assert project["id"] != archived["project"]["id"]
    assert fresh["sources"] == archived["sources"]
    assert project["note"] == archived["project"]["note"]
    assert project["entries"][0]["next"] == "核实收信人"
    assert project["entries"][1]["next"] == archived["project"]["entries"][1]["next"]
    assert "调整 1 项" in project["records"][-1]["observation"]
    assert project["records"][:-1] == archived["project"]["records"]
    event = project["records"][-1]
    assert event["action"] == request["action"] and "2/2" in event["observation"]
    assert [r["id"] for r in project["entries"]] == project["records"][0]["entry_ids"]
    assert [r["successor"] or project["successor"] for r in project["entries"]] == ["章", "乙"]
    assert [r["owner"] or project["lead"] for r in project["entries"]] == ["林", "王"]
    assert all(not r["checked"] and not r["accepted_at"] for r in project["entries"])
    assert call(first, "read", {"id": request["id"]}).json() == archived

    thin, full = export(first, fresh), export(first, fresh, full=True)
    assert upload(second, thin)["differences"] == []
    assert transfer(second, thin)["added"] == 0
    without = call(second, "read", {"id": project["id"]}).json()
    assert len(without["missing"]) == 2
    again = call(second, "graduate", {**graduation(without), "name": "第三届"}).json()
    assert again["missing"] == without["missing"]
    assert again["project"]["records"][:-1] == project["records"]
    assert transfer(second, full)["added"] == 2
    assert not call(second, "read", {"id": again["project"]["id"]}).json()["missing"]


def test_graduation_validates_source_revision_and_complete_assignment(pair):
    first, _, _ = pair
    data = setup(first)
    request = graduation(data)
    assert first.post(URL + "graduate", json=request).status_code == 403
    call(first, "graduate", {**request, "name": data["project"]["name"]}, 422)
    call(first, "graduate", {**request, "successor": "  "}, 422)
    call(first, "graduate", {**request, "assignments": {}}, 409)
    call(first, "graduate", {**request, "records": []}, 422)
    data["project"]["name"] += "修订"
    current = save(first, data)
    call(first, "graduate", request, 409)
    assert len(call(first, "list").json()) == 1
    assert call(first, "read", {"id": request["id"]}).json() == current


def test_return_preview_identifies_work_without_silently_merging(pair):
    first, second, _ = pair
    data = setup(first, two=True)
    study(data)
    data = save(first, data)
    ref = {"id": data["project"]["id"]}
    transfer(second, export(first, data, full=True))
    other = call(second, "read", ref).json()
    study(other)["updates"].append(
        {"date": "2024-03-01", "author": "林", "note": "已查收件戳", "resolved": True}
    )
    other["project"]["entries"][0]["checked"] = True
    other["project"]["records"].append(
        {**other["project"]["records"][0], "id": uuid4().hex, "updates": [], "title": "<新问题>"}
    )
    returned = export(second, save(second, other))
    draft = upload(first, returned)
    assert draft["mode"] == "copy"
    difference = "\n".join(draft["differences"])
    assert "第 1 项 · 林 · 已接手" in difference and "第 2 项" not in difference
    assert "已解决" in difference and "已查收件戳" in difference and "<新问题>" in difference
    assert len(call(first, "list").json()) == 1
    copy = transfer(first, returned)
    assert copy["id"] != ref["id"]
    assert call(first, "read", ref).json() == data
    assert transfer(first, returned)["id"] == copy["id"]
    assert len(call(first, "list").json()) == 2


def test_return_comparison_does_not_treat_parallel_reviews_as_new_work(pair):
    first, second, _ = pair
    data = setup(first)
    study(data)
    data = save(first, data)
    transfer(second, export(first, data, full=True))
    other = call(second, "read", {"id": data["project"]["id"]}).json()
    for student, snapshot in [("甲", data), ("乙", other)]:
        snapshot["project"]["records"][0]["updates"].append(
            {"date": "2024-03-01", "author": student, "note": "未查到", "resolved": False}
        )
    save(first, data)
    other["project"]["successor"] = "新生"
    draft = upload(first, export(second, save(second, other)))
    difference = "\n".join(draft["differences"])
    assert "跟进历史不一致" in difference and "未查到" not in difference
    assert "第 1 项 · 新生 · 分工不同" in difference


def test_records_preserve_sources_and_review_history(pair):
    first, second, _ = pair
    data = setup(first, two=True)
    project = data["project"]
    for entry in project["entries"]:
        entry["checked"] = True
    row = study(data)
    persisted = save(first, data)
    assert persisted["project"] == {**project, "entries": persisted["project"]["entries"]}
    assert all(entry["checked"] for entry in persisted["project"]["entries"])
    save(first, data, 409)
    assert call(first, "list").json()[0]["record_count"] == 1
    pid = project["id"]
    early = export(first, persisted)
    with ZipFile(BytesIO(early)) as z:
        assert json.loads(z.read("manifest.json"))["format"] == "Paper2Lab/group-v2"
        assert "阅读依据  01、02" in z.read(group_package.REPORT).decode()
        assert not any(key.endswith(".pdf") for key in z.namelist())
    draft = upload(second, early)
    assert draft["unresolved"] == draft["record_count"] == 1
    assert transfer(second, early)["added"] == 0
    remote = call(second, "read", {"id": pid}).json()
    assert len(remote["missing"]) == 2
    notes = remote["project"]["records"][0]["updates"]
    notes.append(
        {"date": "2024-03-01", "author": "接手人乙", "note": "邮戳已核对。", "resolved": True}
    )
    remote = save(second, remote)
    assert call(second, "search", {"mode": "unresolved"}).json()["results"] == []
    result = call(second, "search", {"text": "邮戳已核对"}).json()["results"][0]
    assert (result["record"], result["status"]) == (row["id"], "已解决")
    full = export(first, persisted, full=True)
    assert transfer(second, full) == {"mode": "existing", "id": pid, "added": 2}
    remote = call(second, "read", {"id": pid}).json()
    assert remote["project"]["records"][0]["updates"] == notes
    notes = remote["project"]["records"][0]["updates"]
    notes.append({"date": "2024-03-03", "note": "发现另一封信，重新核对。", "resolved": False})
    updated = save(second, remote)
    assert all(entry["checked"] for entry in updated["project"]["entries"])
    hit = call(second, "search", {"mode": "unresolved"}).json()["results"][0]
    assert hit["status"] == "待跟进"
    text = call(second, "report", version(updated)).text
    assert text.index("2024-02-29") < text.index("2024-03-01") < text.index("2024-03-03")
    assert "接手人乙" in text and "可能原因" in text
    notes[0]["note"] = "改写第一次复查"
    remote["revision"] = updated["revision"]
    save(second, remote, 409)
    remote["project"].pop("records")
    save(second, remote, 409)
    revised = export(second, updated, full=True)
    imported = transfer(first, revised)
    assert imported["mode"] == "copy" and imported["added"] == 0
    assert transfer(first, revised)["id"] == imported["id"]
    assert call(first, "read", {"id": pid}).json()["project"] == persisted["project"]


def test_legacy_format_without_records_and_record_only_project(pair):
    first, second, _ = pair
    current = setup(first)
    key = current["project"]["id"]
    blob = export(first, current)
    with ZipFile(BytesIO(blob)) as z:
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["format"] == "Paper2Lab/group-v1"
        assert "records" not in manifest["document"]["project"]
        assert "研究历程" not in z.read(group_package.REPORT).decode()
    assert transfer(second, blob)["mode"] == "new"
    data = call(second, "read", {"id": key}).json()
    rolling = study(data, kind="experience")
    updated = save(second, data)
    assert transfer(second, blob)["mode"] == "existing"
    assert call(second, "read", {"id": key}).json()["revision"] == updated["revision"]
    standalone = {"project": {"id": uuid4().hex, "entries": [], "name": "野外访谈"}, "revision": 0}
    note = study(standalone, kind="question")
    assert not note["entry_ids"] and rolling["entry_ids"]
    sample = save(second, standalone)
    package = export(second, sample)
    assert upload(first, package)["sources"] == []
    assert transfer(first, package)["added"] == 0
    assert len(call(first, "search", {"mode": "unresolved"}).json()["results"]) == 1


def test_records_search_archives_and_protect_referenced_evidence(pair):
    first, _, _ = pair
    current = setup(first)
    row = study(current)
    current = save(first, current)
    project = current["project"]
    for term in ("校对员甲", "2024-02-29", "收件日期", "信封邮戳", "Synthetic archive", QUOTE):
        hit = call(first, "search", {"mode": "experience", "text": term}).json()["results"][0]
        assert hit["record"] == row["id"]
    entry = project["entries"].pop()
    save(first, current, 422)
    project["entries"].append(entry)
    entry["excerpt"] = ""
    save(first, current, 409)
    entry["excerpt"] = QUOTE
    pid = project["id"]
    call(first, "archive", {**version(current), "archived": True})
    hit = call(first, "search", {"mode": "failure"}).json()["results"][0]
    assert hit["archived"] and hit["id"] == pid
    archived = call(first, "read", {"id": pid}).json()
    save(first, archived, 409)


@pytest.mark.parametrize(
    "bad",
    [
        {"date": "2025-02-29"},
        {"date": "2025-1-1"},
        {"date": "20250201"},
        {"entry_ids": ["0" * 32]},
        {"observation": "   "},
        {"title": "字" * 121},
        {"cause": "长" * 601},
        {"kind": "unknown"},
        {"api_key": "fake"},
        {"pending": 1},
        {"updates": [{"date": "2024-02-28", "note": "过早", "resolved": False}]},
        {
            "updates": [
                {"date": "2024-03-11", "note": "先", "resolved": True},
                {"date": "2024-03-10", "note": "后", "resolved": False},
            ]
        },
        {"updates": [{"date": "2024-03-11", "note": " ", "resolved": True}]},
    ],
)
def test_invalid_records_never_change_project(pair, bad):
    first, _, _ = pair
    data = setup(first)
    study(data).update(bad)
    save(first, data, 422)
    data = call(first, "read", {"id": data["project"]["id"]}).json()
    assert "records" not in data["project"] and data["revision"] == 1


def test_duplicate_study_data_rejected_and_version_not_downgraded(pair):
    first, second, _ = pair
    data = setup(first)
    row = study(data)
    data["project"]["records"].append(row)
    save(first, data, 422)
    data["project"]["records"].pop()
    row["entry_ids"] *= 2
    save(first, data, 422)
    row["entry_ids"].pop()
    package = export(first, save(first, data), full=True)
    with ZipFile(BytesIO(package)) as z:
        files = {name: z.read(name) for name in z.namelist()}
    raw = files["manifest.json"].replace(b"group-v2", b"group-v1")
    files["SHA256SUMS"] = files["SHA256SUMS"].replace(
        hashlib.sha256(files["manifest.json"]).hexdigest().encode(),
        hashlib.sha256(raw).hexdigest().encode(),
    )
    files["manifest.json"] = raw
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    assert "版本" in str(upload(second, stream.getvalue(), status=422))
    assert call(second, "list").json() == []


def test_handover_limit_includes_zip_directory_and_all_attachments(pair, monkeypatch):
    first, second, _ = pair
    current = setup(first, two=True)
    archive = export(first, current, full=True)
    # Use the actual length of this small archive so the one-byte boundary runs in CI.
    monkeypatch.setattr(group_package, "MAX_PACKAGE", len(archive) - 1)
    body = {**version(current), "include_pdf": True, "may_share": True}
    assert "512 MiB" in call(first, "export", body, 422).text
    assert "512 MiB" in str(upload(second, archive, status=422))
    assert call(second, "list").json() == []

    monkeypatch.setattr(group_package, "MAX_PACKAGE", len(archive))
    exact = export(first, current, full=True)
    assert len(exact) == len(archive)
    assert transfer(second, exact)["added"] == 2


def test_no_side_effects_or_credentials_in_private_routes(pair):
    first, _, paths = pair
    assert not any("/_groups" in path for path in first.app.openapi()["paths"])
    assert first.post(URL + "list", json={}).status_code == 403
    assert (
        first.post(
            URL + "list", json={}, headers={"origin": "https://elsewhere.example"}
        ).status_code
        == 403
    )
    headers = {**ORIGIN, "Authorization": "Bearer test-only"}
    assert first.post(URL + "list", json={}, headers=headers).status_code == 400
    upload(first, b"test", headers=headers, status=400)
    upload(first, b"test", headers={}, status=403)
    call(first, "read", {"id": "bad", "api_key": "not-shared"}, 422)
    assert call(first, "list").json() == []
    assert not paths[0].with_name("desk0.db.groups.sqlite3").exists()
    data = setup(first)
    call(first, "export", {**version(data), "include_pdf": True}, 403)
    data["project"]["entries"][0]["excerpt"] = "not in the actual paper"
    save(first, data, 422)
    data["project"]["entries"][0]["page"] = 3
    save(first, data, 422)
    data["project"]["entries"][0]["paper_id"] = "PAPER-" + "0" * 24
    save(first, data, 422)


def test_revisions_handover_and_source_coordinates(pair):
    first, _, paths = pair
    data = setup(first)
    prior = paths[0].read_bytes()
    row = data["project"]["entries"][0]
    info = {k: row[k] for k in ("paper_id", "page", "excerpt")}
    assert call(first, "locate", info).json()[0]["occurrences"][0]["lines"]
    call(first, "locate", {**info, "page": 1}, 422)
    row["checked"] = True
    current = save(first, data)
    stamp = current["project"]["entries"][0]["accepted_at"]
    assert stamp
    save(first, data, 409)
    call(first, "export", version(data), 409)
    current["project"]["note"] = "留言变化不影响任务"
    current = save(first, current)
    assert current["project"]["entries"][0]["accepted_at"] == stamp
    current["project"]["successor"] = "赵"
    current = save(first, current)
    assert not current["project"]["entries"][0]["checked"]
    current["project"]["entries"][0]["checked"] = True
    current = save(first, current)
    current["project"]["entries"][0]["next"] = "补录日期"
    current = save(first, current)
    assert not current["project"]["entries"][0]["checked"]
    archived = call(first, "archive", {**version(current), "archived": True}).json()
    save(first, archived, 409)
    assert (
        call(first, "archive", {**version(archived), "archived": False}).json()["archived"] is False
    )
    assert paths[0].read_bytes() == prior


def test_portability_missing_documents_and_new_versions(pair):
    first, second, paths = pair
    source = setup(first)
    pid = source["project"]["id"]
    key = source["project"]["entries"][0]["paper_id"]
    blob = export(first, source)
    full = export(first, source, full=True)
    assert "日期有异议" in call(first, "report", version(source)).text
    with ZipFile(BytesIO(blob)) as z:
        assert set(z.namelist()) == group_package.BASE_NAMES
        assert WHY in z.read(group_package.REPORT).decode()
        assert "private-filename" not in z.read(group_package.MANIFEST).decode()
        assert all(not z.read(f).startswith(b"%PDF") for f in z.namelist())
    with ZipFile(BytesIO(full)) as z:
        assert z.read(group_package.pdf_name(key)) == synthetic()
    assert paper(second, "different") != key
    before = paths[1].read_bytes()
    draft = upload(second, blob)
    assert draft["sources"][0]["state"] == "missing"
    assert paths[1].read_bytes() == before and call(second, "list").json() == []
    upload(second, full, draft["digest"], 409)
    assert transfer(second, blob) == {"id": pid, "mode": "new", "added": 0}
    data = call(second, "read", {"id": pid}).json()
    assert data["missing"] == [key]
    data["project"]["entries"][0]["excerpt"] = "changing uncheckable quote"
    save(second, data, 422)
    data = call(second, "read", {"id": pid}).json()
    data["project"]["entries"][0]["next"] = "本机新任务"
    data = save(second, data)
    assert transfer(second, full) == {"id": pid, "mode": "existing", "added": 1}
    data = call(second, "read", {"id": pid}).json()
    assert data["missing"] == [] and data["project"]["entries"][0]["next"] == "本机新任务"
    assert transfer(second, full)["added"] == 0
    assert len(call(second, "list").json()) == 1
    source["project"]["entries"][0]["why"] = "发送人更新了重点"
    updated = export(first, save(first, source), full=True)
    assert upload(second, updated)["mode"] == "copy"
    copy = transfer(second, updated)
    assert copy["id"] != pid and copy["added"] == 0
    assert transfer(second, updated)["id"] == copy["id"]
    assert call(second, "read", {"id": pid}).json()["project"] == data["project"]
    assert len(call(second, "list").json()) == 2


def test_manual_relink_and_demo(pair):
    first, second, _ = pair
    data = setup(first)
    summary = transfer(second, export(first, data))
    assert call(second, "read", {"id": summary["id"]}).json()["missing"]
    paper(second)
    assert not call(second, "read", {"id": summary["id"]}).json()["missing"]
    sample = call(second, "example").content
    result = transfer(second, sample)
    assert result["added"] == 1
    doc = call(second, "read", {"id": result["id"]}).json()
    assert len(doc["project"]["entries"]) == 3 and len(doc["sources"]) == 2
    assert (
        not doc["missing"]
        and not doc["unmatched"]
        and all(r["demo"] for r in doc["sources"].values())
    )
    assert transfer(second, call(second, "example").content)["mode"] == "existing"


def test_atomic_import_failure_does_not_leave_papers(pair, monkeypatch):
    first, second, _ = pair
    archive = export(first, setup(first, two=True), full=True)
    draft = upload(second, archive)
    original = second.get("/api/papers").json()
    inserted = []
    insert = store.insert_document

    def fail_second(*args):
        if inserted:
            raise ValueError("simulated failure on the second document")
        inserted.append(True)
        return insert(*args)

    with monkeypatch.context() as isolated:
        isolated.setattr(store, "insert_document", fail_second)
        upload(second, archive, draft["digest"], 422)
    assert inserted and second.get("/api/papers").json() == original
    assert not call(second, "list").json()
    assert transfer(second, archive)["added"] == 2


def test_delivery_concurrency(pair):
    first, second, _ = pair
    archive = export(first, setup(first), full=True)
    digest = hashlib.sha256(archive).hexdigest()
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: upload(second, archive, digest), range(2)))
    assert sorted(r["added"] for r in results) == [0, 1]
    assert len(call(second, "list").json()) == 1


@pytest.mark.parametrize(
    "problem",
    [
        "extra",
        "pdf",
        "truncated",
        "compressed",
        "wrong-report",
        "bad-version",
        "private-field",
        "duplicate",
        "bad-geometry",
    ],
)
def test_bad_packages_rejected_without_side_effects(pair, problem):
    first, second, paths = pair
    blob = export(first, setup(first), full=True)
    with ZipFile(BytesIO(blob)) as z:
        files = {name: z.read(name) for name in z.namelist()}
    if problem == "extra":
        files["../a.pdf"] = b"not allowed"
    if problem == "pdf":
        files[next(k for k in files if k.endswith(".pdf"))] += b"changed"
    if problem == "wrong-report":
        files[group_package.REPORT] = b"substituted text"
    if problem in {"bad-version", "private-field", "bad-geometry"}:
        changed = json.loads(files[group_package.MANIFEST])
        if problem == "bad-version":
            changed["format"] = "unsupported"
        elif problem == "private-field":
            changed["document"]["project"]["api_key"] = "unknown field"
        else:
            changed["document"]["project"]["entries"][0]["page"] = 9999
        files[group_package.MANIFEST] = json.dumps(changed).encode()
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED if problem == "compressed" else 0) as z:
        for k, v in files.items():
            z.writestr(k, v)
        if problem == "duplicate":
            with pytest.warns(UserWarning):
                z.writestr(group_package.MANIFEST, b"{}")
    before = paths[1].read_bytes()
    invalid = out.getvalue()[:-3] if problem == "truncated" else out.getvalue()
    upload(second, invalid, status=422)
    upload(second, invalid, hashlib.sha256(invalid).hexdigest(), 422)
    assert not call(second, "list").json() and paths[1].read_bytes() == before


def test_archived_group_experience_and_open_assignments(pair):
    first, _, _ = pair
    doc = setup(first)
    other = setup(first)
    call(first, "archive", {**version(other), "archived": True})

    def search(mode, text):
        return call(first, "search", {"mode": mode, "text": text}).json()["results"]

    cautions = search("caution", "日期")
    assert len(cautions) == 2 and {r["archived"] for r in cautions} == {True, False}
    assert len(search("all", "SYNTHETIC ARCHIVE")) == 2
    assert len(search("all", "登记簿")) == 4
    pending = search("pending", "林")
    assert len(pending) == 1 and pending[0]["id"] == doc["project"]["id"]
    doc["project"]["entries"][0]["checked"] = True
    save(first, doc)
    assert not search("pending", "")
    assert not search("all", "private-filename.pdf")
    assert not search("caution", "unrelated")
    call(first, "search", {"text": "a" * 101}, 422)


def test_offline_sender_and_receiver_start_independently():
    from scripts.launch_offline import prepare

    with TemporaryDirectory() as directory:
        root = Path(directory)
        send = prepare(root, False)
        receive = prepare(root, True)
        assert send != receive
        with TestClient(create_app(send), base_url=BASE) as first:
            assert len(call(first, "list").json()) == 1
            data = setup(first)
        assert prepare(root, False) == send
        with (
            TestClient(create_app(send), base_url=BASE) as first,
            TestClient(create_app(receive), base_url=BASE) as second,
        ):
            assert len(call(first, "list").json()) == 2
            assert call(second, "list").json() == []
            assert transfer(second, export(first, data, full=True))["added"] == 1


def test_rehearsal_isolated_restarts_and_keeps_feedback(pair):
    from scripts.launch_offline import prepare_rehearsal

    sender, _, paths = pair
    tmp_path = paths[0].parent
    data = setup(sender)
    outgoing = tmp_path / "out.zip"
    returned = tmp_path / "back.zip"
    outgoing.write_bytes(export(sender, data, full=True))
    data["project"]["entries"][0]["checked"] = True
    returned.write_bytes(export(sender, save(sender, data)))
    before, old_id = prepare_rehearsal(tmp_path, outgoing)
    after, new_id = prepare_rehearsal(tmp_path, outgoing, returned)
    assert before != after and old_id != new_id
    with TestClient(create_app(after), base_url=BASE) as desk:
        snapshot = call(desk, "read", {"id": new_id}).json()
        assert not snapshot["missing"] and snapshot["project"]["entries"][0]["checked"]
        snapshot["project"]["name"] += "已复核"
        edited = save(desk, snapshot)
    assert prepare_rehearsal(tmp_path, outgoing, returned) == (after, new_id)
    with TestClient(create_app(after), base_url=BASE) as desk:
        assert len(call(desk, "list").json()) == 2
        assert call(desk, "read", {"id": new_id}).json() == edited
