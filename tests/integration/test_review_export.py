"""The report is a snapshot of all saved decisions for the requested paper."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import fromstring
from zipfile import ZipFile

import pypdfium2 as pdf
import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.review_docx import MIME, WORD


@pytest.fixture
def workspace():
    with (
        TemporaryDirectory() as folder,
        TestClient(create_app(Path(folder) / "work.db"), base_url="http://127.0.0.1") as c,
    ):
        paper_id = c.get("/api/papers").json()[0]["paper_id"]
        yield c, f"/api/papers/{paper_id}", f"/_reviews/{paper_id}/review."


def get_word(c, base):
    response = c.get(base + "docx")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-type"] == MIME + ".document"
    assert response.headers["content-disposition"].endswith('-review.docx"')
    with ZipFile(BytesIO(response.content)) as z:
        assert z.testzip() is None
        for name in z.namelist():
            fromstring(z.read(name))
        document = fromstring(z.read("word/document.xml"))
        assert "实验核验报告" in z.read("word/header.xml").decode()
    return document


def marked_runs(root):
    ns = {"w": WORD}
    for run in root.findall(".//w:r", ns):
        fill = run.find("w:rPr/w:shd", ns)
        if fill is not None:
            yield (
                run.find("w:t", ns).text,
                fill.attrib["{" + WORD + "}fill"],
                run.find("w:rPr/w:strike", ns) is not None,
            )


def test_report_uses_only_persisted_decisions_and_never_changes_them(workspace):
    c, source, base = workspace
    before = c.get(source).json()
    ids = {r["value_text"]: r["parameter_id"] for r in before["parameters"]}
    assert len(ids) == 4
    assert all(color == "FFE8AB" for _, color, _ in marked_runs(get_word(c, base)))
    assert c.get(source).json() == before
    for value, state in [("25", "verified"), ("23", "rejected")]:
        assert (
            c.patch(
                "/api/parameters/" + ids[value], json={"verification_status": state}
            ).status_code
            == 200
        )
    saved = c.get(source).json()
    document = get_word(c, base)
    text = "".join(document.itertext())
    assert "已核验 1" in text and "待核验 2" in text and "已剔除 1" in text
    assert "模拟数据" in text and "分别核验" in text and "第 2 页 · 图注" in text
    runs = list(marked_runs(document))
    assert runs.count(("25 °C", "C7F0D7", False)) == 2
    assert runs.count(("23 °C", "E7EBEE", True)) == 2
    assert runs.count(("50 ms", "FFE8AB", False)) == 3
    response = c.get(base + "pdf")
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-disposition"].endswith('-review.pdf"')
    with pdf.PdfDocument(response.content) as doc:
        assert len(doc) == 1
        page = doc[0]
        text = "".join(page.get_textpage().get_text_range().split())
        for token in ("23", "25", "10", "50", "Paper2Lab", "PAPER-"):
            assert token in text
    assert c.get(source).json() == saved
    assert (
        c.patch(
            "/api/parameters/" + ids["25"], json={"verification_status": "pending_review"}
        ).status_code
        == 200
    )
    assert all(color != "C7F0D7" for _, color, _ in marked_runs(get_word(c, base)))


def test_only_supported_formats_and_same_site(workspace):
    c, _, base = workspace
    assert c.get(base + "html").status_code == 422
    assert c.get("/_reviews/UNKNOWN/review.docx").status_code == 404
    assert c.get(base + "pdf", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert c.get(base + "docx", headers={"Sec-Fetch-Site": "same-site"}).status_code == 403
    assert all("/_reviews/" not in path for path in c.app.openapi()["paths"])
