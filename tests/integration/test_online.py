"""Private library actions, existing paper imports and atomic deduplication."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from backend import ai_client, catalog, online_http, openalex, pmc, sources, store
from backend.main import create_app

URL = "http://127.0.0.1"
ORIGIN = {"Origin": URL}
SEARCH = "/_library/search"
IMPORT = "/_library/import"
ID = {"pmcid": "PMC42"}


@pytest.fixture
def workspace():
    with TemporaryDirectory() as folder:
        yield Path(folder)


@pytest.fixture
def client(workspace, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Unexpected network or model request")

    monkeypatch.setattr(online_http, "HTTPSConnection", unexpected)
    monkeypatch.setattr(ai_client, "extract", unexpected)
    with TestClient(create_app(workspace / "test.db"), base_url=URL) as session:
        yield session


@pytest.fixture
def document():
    buf = BytesIO()
    pdf = Canvas(buf, invariant=1)
    pdf.setTitle("Synthetic PDF title")
    pdf.drawString(48, 640, "Simulated voltage was 40 mV.")
    pdf.save()
    return pmc.Download(buf.getvalue(), "Synthetic article", ["Test A", "Test B"], 2024, 2, "CC BY")


@pytest.mark.parametrize("route,payload", [(IMPORT, ID), (SEARCH, {"query": "sample"})])
@pytest.mark.parametrize(
    "headers,status",
    [
        ({}, 403),
        ({"origin": "https://external.example"}, 403),
        ({**ORIGIN, "Authorization": "Bearer synthetic"}, 400),
        ({**ORIGIN, "Content-Type": "application/problem+json"}, 415),
    ],
)
def test_only_explicit_same_origin_json_without_credentials(
    client, route, payload, headers, status
):
    r = client.post(route, headers=headers, json=payload)
    assert r.status_code == status and r.headers["cache-control"] == "no-store"
    assert "synthetic" not in r.text


@pytest.mark.parametrize(
    "route,payload",
    [
        (SEARCH, {"query": "  "}),
        (SEARCH, {"query": "x" * 241}),
        (SEARCH, {"query": 1}),
        (SEARCH, {"query": "testing", "paper_id": "private"}),
        (SEARCH, {"query": "testing", "source": "other"}),
        (IMPORT, {"pmcid": "PMC42", "openalex_id": "W42"}),
        (IMPORT, {"arxiv_id": "1706.03762", "openalex_id": "W42"}),
        (IMPORT, {"openalex_id": "W0"}),
        (IMPORT, {"openalex_id": "W42", "url": "https://external.example/"}),
        (IMPORT, {"arxiv_id": "1706.03762/../pdf"}),
        (IMPORT, {"arxiv_id": "https://external.example/"}),
        (IMPORT, {"pmcid": "PMC42/../file.pdf"}),
        (IMPORT, {"pmcid": "PMC0"}),
        (IMPORT, {"pmcid": "https://external.example/paper.pdf"}),
        (IMPORT, dict(ID, url="https://external.example/")),
        (IMPORT, dict(ID, title="private")),
    ],
)
def test_no_client_urls_or_injected_bibliographic_data(client, route, payload):
    r = client.post(route, headers=ORIGIN, json=payload)
    assert r.status_code == 422
    assert "external.example" not in r.text and "private" not in r.text


def test_search_does_not_mutate_the_library(client, monkeypatch, workspace):
    db = workspace / "test.db"
    before = db.read_bytes()
    queries = []

    def find(query):
        queries.append(query)
        return {"results": [], "notice": ""}

    monkeypatch.setattr(catalog, "search", find)
    assert not any(k.startswith("/_library") for k in client.get("/openapi.json").json()["paths"])
    r = client.post(SEARCH, json={"query": "  sample  "}, headers=ORIGIN)
    assert r.json() == {"results": [], "notice": ""} and queries == ["sample"]
    assert r.headers["cache-control"] == "no-store" and db.read_bytes() == before


def test_import_review_reimport_and_original_bytes(client, document, monkeypatch, workspace):
    monkeypatch.setattr(pmc, "download", lambda ident: document)
    r = client.post(IMPORT, headers=ORIGIN, json=ID)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert not r.json()["already_present"] and r.json()["version"] == 2
    paper = r.json()["paper"]
    assert paper["title"] == document.title and paper["authors"] == document.authors
    assert paper["year"] == 2024 and not paper["is_demo"]
    assert client.get(paper["storage_ref"]).content == document.pdf
    detail = "/api/papers/" + paper["paper_id"]
    [item] = client.get(detail).json()["parameters"]
    assert item["verification_status"] == "pending_review" and item["value_text"] == "40"
    client.patch(
        "/api/parameters/" + item["parameter_id"], json={"verification_status": "verified"}
    )
    before = client.get(detail).json()
    old = (workspace / "test.db").read_bytes()
    assert client.post(IMPORT, headers=ORIGIN, json=ID).json()["already_present"]
    assert client.post("/api/papers", files={"file": ("copy.pdf", document.pdf)}).json() == paper
    assert client.get(detail).json() == before and (workspace / "test.db").read_bytes() == old
    assert len(client.get("/api/papers").json()) == 2


@pytest.mark.parametrize(("key", "value"), [("openalex_id", "W42"), ("arxiv_id", "2001.12345v1")])
def test_full_text_requires_identity_even_when_already_imported(
    key, value, client, workspace, monkeypatch, document
):
    source = "arXiv" if key == "arxiv_id" else "OpenAlex"
    info = catalog.Entry("Wrong article", ["Example Author"], "2024", "", "")
    item = openalex.Article(info, source, "", value)
    monkeypatch.setattr(openalex, "by_id", lambda ident: item)
    monkeypatch.setattr(sources, "arxiv_by_id", lambda ident: item)
    monkeypatch.setattr(item, "fetch", lambda: document.pdf)
    db = workspace / "test.db"
    before = db.read_bytes()
    payload = {key: value}
    assert client.post(IMPORT, json=payload, headers=ORIGIN).status_code == 502
    assert db.read_bytes() == before
    info.title = "Simulated voltage was 40 mV."
    data = client.post(IMPORT, json=payload, headers=ORIGIN).json()
    assert data[key] == value and not data["already_present"]
    paper = data["paper"]
    assert paper["title"] == info.title and paper["authors"] == info.authors
    assert client.get(paper["storage_ref"]).content == document.pdf
    saved = db.read_bytes()
    assert client.post(IMPORT, json=payload, headers=ORIGIN).json()["already_present"]
    info.title = "Another article"
    assert client.post(IMPORT, json=payload, headers=ORIGIN).status_code == 502
    assert db.read_bytes() == saved


def test_online_copy_never_overwrites_local_metadata(client, monkeypatch, document):
    local = client.post("/api/papers", files={"file": ("local.pdf", document.pdf)}).json()
    monkeypatch.setattr(pmc, "download", lambda ident: document)
    result = client.post(IMPORT, headers=ORIGIN, json=ID).json()
    assert result["already_present"] and result["paper"] == local
    assert local["year"] is None and local["title"] == "Synthetic PDF title"


def test_failed_download_or_pdf_parse_never_inserts_a_record(
    client, workspace, monkeypatch, document
):
    db = workspace / "test.db"
    before = db.read_bytes()

    def fail(ident):
        raise online_http.OnlineError("文件校验未通过。")

    monkeypatch.setattr(pmc, "download", fail)
    assert client.post(IMPORT, headers=ORIGIN, json=ID).status_code == 502
    document.pdf = b"%PDF-not-a-document"
    monkeypatch.setattr(pmc, "download", lambda ident: document)
    assert client.post(IMPORT, headers=ORIGIN, json=ID).status_code == 422
    assert db.read_bytes() == before


def test_download_does_not_lock_sqlite_or_race_a_local_upload(client, document, monkeypatch):
    entered, release = Event(), Event()

    def pause(ident):
        entered.set()
        assert release.wait(6)
        return document

    monkeypatch.setattr(pmc, "download", pause)
    with ThreadPoolExecutor(1) as executor:
        try:
            first = executor.submit(client.post, IMPORT, headers=ORIGIN, json=ID)
            assert entered.wait(4)
            assert client.post(IMPORT, headers=ORIGIN, json=ID).status_code == 409
            local = client.post("/api/papers", files={"file": ("local.pdf", document.pdf)}).json()
        finally:
            release.set()
        result = first.result().json()
    assert result["already_present"] and result["paper"] == local


def test_concurrent_insert_reports_one_new_paper(workspace, document):
    db = workspace / "import.db"
    store.initialize(db)
    with ThreadPoolExecutor(2) as executor:
        rows = list(
            executor.map(lambda _: store.import_document(db, document.pdf, "sample"), range(2))
        )
    assert sorted(duplicate for _, duplicate in rows) == [False, True] and rows[0][0] == rows[1][0]
