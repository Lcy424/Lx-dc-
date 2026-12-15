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
