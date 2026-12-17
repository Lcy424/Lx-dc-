"""Real SQLite, report encoders and local HTTP requests. No external model calls."""

import json
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend import ai_client, method_drafts, methods
from backend import reproduction_analysis as analysis
from backend.literature import extract_candidates
from backend.main import create_app
from backend.reproduction import Draft
from backend.reproduction_report import _comparison, _scatter

ROOT = "/_reviews/reproduction/"
URL = "http://127.0.0.1"
ORIGIN = {"origin": URL}
NOTES = "本机备注不默认分享"


@pytest.fixture
def db(tmp_path):
    return tmp_path / "workspace.sqlite3"


@pytest.fixture
def client(db, monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("unexpected model request")

    monkeypatch.setattr(ai_client, "extract", offline)
    with TestClient(create_app(db), base_url=URL, headers=ORIGIN) as c:
        yield c


@pytest.fixture
def scope(client):
    return {"paper_id": client.get("/api/papers").json()[0]["paper_id"]}


def post(client, action, body):
    response = client.post(ROOT + action, json=body)
    assert response.status_code == 200, response.text[:400]
    assert response.headers["cache-control"] == "no-store"
    return response.json()


def work(scope, response):
    return dict(scope, draft=response["draft"], revision=response["revision"])


def export(scope, response):
    return {**work(scope, response), "fingerprint": response["fingerprint"]}


def verify(client, scope):
    detail = client.get("/api/papers/" + scope["paper_id"]).json()
    param = next(p for p in detail["parameters"] if p["value_text"] == "23")
    key = param["parameter_id"]
    assert client.patch(
        "/api/parameters/" + key, json={"verification_status": "verified"}
    ).is_success
    return key


def create_run(client, scope, pid):
    response = client.post(
        "/api/runs",
        json=dict(
            scope,
            target_figure="Figure 1",
            source_page=2,
            parameters=[pid],
            notes=NOTES,
            changes_from_paper=["变更量程"],
            data_origin="simulated",
        ),
    )
    assert response.is_success
    return dict(scope, run_id=response.json()["experiment_id"])


def plot(client, scope, content=b"x,y\n1,-1\n2,2\n"):
    response = client.post(
        f"/api/runs/{scope['run_id']}/plots",
        data={"x": "x", "y": "y"},
        files={"file": ("data.csv", content)},
    )
    assert response.is_success
    return response.json()


def report_text(response):
    return "\n".join(b["text"] for b in response["report"])


def test_evidence_decisions_and_current_selection(client, scope):
    result = post(client, "read", scope)
    assert not result["draft"]["selected"]
    difference = next(f for f in result["findings"] if f["kind"] == "scope")
    assert [(r["page"], r["role"], r["reading"]) for r in difference["refs"]] == [
        (1, "设定", "23 °C"),
        (2, "图注", "25 °C"),
    ]
    body = work(scope, result)
    body["draft"].update(
        required="sensor\n未提及的条件\nsensor", decisions={difference["id"]: "保留两处读数"}
    )
    checked = post(client, "preview", body)
    custom = [f for f in checked["findings"] if f["kind"] == "custom"]
    assert len(custom) == 2 and custom[0]["refs"] and not custom[1]["refs"]
    assert "保留两处读数" in report_text(checked)
    assert not post(client, "read", scope)["revision"]
    pid = verify(client, scope)
    body["draft"].update(selected=[pid], actual={pid: "296.15 K"})
    saved = post(client, "save", body)
    assert "换算后数值相同" in report_text(saved) and "保留两处读数" in report_text(saved)
    assert client.post(ROOT + "save", json=body).status_code == 409
    client.patch("/api/parameters/" + pid, json={"verification_status": "rejected"})
    reloaded = post(client, "read", scope)
    assert not reloaded["draft"]["selected"] and not reloaded["draft"]["actual"]
    assert reloaded["warning"] and "保留两处读数" not in report_text(reloaded)
    assert client.post(ROOT + "preview", json=work(scope, saved)).status_code == 422


@pytest.mark.parametrize(
    "a,unit,b,other",
    [
        ("50", "ms", "0.05", "s"),
        ("-20", "℃", "253.15", "K"),
        ("2e-6", "m", "2", "µm"),
        ("0.01", "kHz", "10", "Hz"),
        ("1.02", "g", "1020", "mg"),
        ("10", "mV", "0.01", "V"),
    ],
)
def test_exact_equivalence(a, unit, b, other):
    assert analysis.scalar(a, unit) == analysis.scalar(b, other) is not None


@pytest.mark.parametrize(
    "first,second,kinds",
    [
        ("Integration time was 50 ms.", "Integration time was 0.05 s.", []),
        ("Integration time was about 50 ms.", "Integration time was 0.05 s.", ["unit"]),
        ("Integration time was 20–50 ms.", "Integration time was 10 ms.", ["unit"]),
        ("Integration time was 50 ms.", "Exposure time was 100 ms.", []),
        ("Integration time was 50 ms.", "Integration time was 0.06 s.", ["difference"]),
        ("Nominal sensor temperature 23 °C.", "Measured sensor temperature 24 °C.", ["scope"]),
        ("Sensor temperature 23 °C.", "Ambient temperature 24 °C.", []),
    ],
)
def test_semantics(first, second, kinds):
    pages = [first, second]
    params = extract_candidates("sample", pages)
    assert len(params) == 2
    assert [
        f["kind"] for f in analysis.analyze(params, pages, Draft()) if f["kind"] != "gap"
    ] == kinds


def test_read_and_preview_reject_unsafe_inputs(client, scope):
    assert (
        client.post(ROOT + "read", json=scope, headers={"origin": "http://example.com"}).status_code
        == 403
    )
    assert (
        client.post(
            ROOT + "read", json=scope, headers={"authorization": "Bearer synthetic"}
        ).status_code
        == 400
    )
    response = client.post(ROOT + "read", json=dict(scope, run_id="../../other", notes=NOTES))
    assert response.status_code == 422 and NOTES not in response.text
    assert ROOT not in str(client.get("/openapi.json").json())
    body = work(scope, post(client, "read", scope))
    for bad in (
        {"page": 3},
        {"selected": ["PARAM-" + "a" * 16]},
        {"required": "x\n" * 21},
        {"planned": {"PARAM-" + "a" * 16: "25 °C"}},
        {"required": "n" * 65},
    ):
        response = client.post(ROOT + "preview", json={**body, "draft": bad})
        assert response.status_code == 422
    assert not post(client, "read", scope)["revision"]


def test_ai_candidates_cannot_add_uncited_numbers_or_other_pages(client, scope, monkeypatch):
    requests = []

    def synthetic(provider, model, key, lines, *, purpose):
        requests.append(lines)
        assert purpose == "reproduction"
        a, b = [{"page": p, "line": n} for p, n, t in lines if "23 °C" in t or "50 ms" in t]
        item = {"kind": "scope", "question": "两处设定是否对应同一组？", "refs": [a, b]}
        return {
            "items": [
                item,
                item,
                dict(item, refs=[a]),
                dict(item, refs=[a, a]),
                dict(item, question="是否应设为 66 °C？"),
                dict(item, refs=[a, {"page": 2, "line": 1}]),
                dict(item, question="已复现成功。"),
                dict(item, kind="method", refs=[b], question="如何复核 50 ms 的适用对象？"),
            ]
        }

    monkeypatch.setattr(ai_client, "extract", synthetic)
    headers = {"Authorization": "Bearer test-only-value"}
    body = dict(scope, provider="gemini", model="example", start_page=1, end_page=1, consent=False)

    def ask(**extra):
        return client.post("/_ai/reproduction", json={**body, **extra}, headers=headers)

    assert ask().status_code == 403
    assert ask(consent=True, end_page=5).status_code == 422
    assert ask(consent=True, notes=NOTES).status_code == 422
    assert not requests
    result = ask(consent=True).json()
    assert len(requests) == 1 and {row[0] for row in requests[0]} == {1}
    assert result["discarded"] == 6
    assert [c["item"]["kind"] for c in result["candidates"]] == ["scope", "method"]
    assert "test-only-value" not in str(result)
    body = work(scope, post(client, "read", scope))
    assert not body["draft"]["advice"]
    body["draft"]["advice"] = [c["item"] for c in result["candidates"]]
    preview = post(client, "preview", body)
    assert "两处设定" in report_text(preview) and "AI 选取的操作原句" in report_text(preview)
    body["draft"]["advice"][0]["refs"][0]["line"] = 999
    assert client.post(ROOT + "save", json=body).status_code == 422
    assert not post(client, "read", scope)["draft"]["advice"]


def test_private_methods_are_cited_without_notes(client, db, scope):
    pages = [p["text"] for p in client.get("/api/papers/" + scope["paper_id"]).json()["pages"]]
    quote = "The sensor was positioned at a distance of 10 cm from the source."
    start = pages[0].index(quote)
    initial = post(client, "read", scope)
    method_drafts.save(
        db,
        scope["paper_id"],
        pages,
        [
            methods.Step(
                page=1,
                start=start,
                stop=start + len(quote),
                action="positioned",
                subject="sensor",
                note="研究者私有笔记",
                checked=True,
            )
        ],
        "",
    )
    assert client.post(ROOT + "export/pdf", json=export(scope, initial)).status_code == 409
    result = post(client, "read", scope)
    text = report_text(result)
    assert quote in text and "已核对原文" in text and "研究者私有笔记" not in text
    body = work(scope, result)
    body["draft"]["include_methods"] = False
    assert "已核对原文" not in report_text(post(client, "preview", body))


def test_run_isolation_no_invented_results_and_stale_export(client, scope):
    pid = verify(client, scope)
    run = create_run(client, scope, pid)
    other = create_run(client, scope, pid)
    result = post(client, "read", run)
    text = report_text(result)
    assert "尚未绑定 CSV" in text and "尚未填写结论" in text and NOTES not in text
    body = work(run, result)
    body["draft"].update(
        criterion="判据待定",
        conclusion="仅作演示",
        actual={pid: "24 °C"},
        planned={pid: "23 °C"},
        target="Figure 2",
    )
    assert client.post(ROOT + "save", json=body).status_code == 409
    body["draft"]["target"] = "Figure 1"
    saved = post(client, "save", body)
    assert "取值有差异" in report_text(saved) and "计划取值 23 °C" in report_text(saved)
    assert "仅作演示" not in report_text(post(client, "read", other))
    assert "判据待定" not in report_text(post(client, "read", scope))
    plot(client, other)
    assert post(client, "read", run)["fingerprint"] == saved["fingerprint"]
    plot(client, run)
    assert client.post(ROOT + "export/pdf", json=export(run, saved)).status_code == 409
    body = work(run, saved)
    body["draft"]["include_notes"] = True
    assert NOTES in report_text(post(client, "preview", body))
    assert NOTES not in report_text(post(client, "read", run))


def test_real_multi_axis_docx_pdf_and_pairing(client, scope):
    run = create_run(client, scope, verify(client, scope))
    config = {
        "axes": {"right": {"scale": "log", "title": "right & left"}},
        "series": [{"x": "x", "y": "base"}, {"x": "x", "y": "measured", "side": "right"}],
    }
    response = client.post(
        "/_charts/" + run["run_id"],
        data={"config": json.dumps(config)},
        files={"file": ("data.csv", b"x,base,measured\n1,1,2\n2,4,3\n")},
    )
    assert response.is_success
    result = post(client, "read", run)
    body = work(run, result)
    body["draft"].update(pair=list(result["series"]), conclusion="<仅供演示> & 待复核")
    result = post(client, "preview", body)
    text = report_text(result)
    for phrase in (
        "平均偏差 0",
        "MAE 1",
        "RMSE 1",
        "原文件 SHA-256",
        "模拟数据",
        "右 Y",
        "对数",
        "变更量程",
    ):
        assert phrase in text
    payload = export(run, result)
    word = client.post(ROOT + "export/docx", json=payload)
    assert word.headers["content-type"].endswith("wordprocessingml.document")
    with ZipFile(BytesIO(word.content)) as doc:
        for filename in doc.namelist():
            if filename.endswith((".xml", ".rels")):
                ElementTree.fromstring(doc.read(filename))
        assert doc.read("word/media/curve1.png").startswith(b"\x89PNG")
        assert doc.read("word/media/curve2.png").startswith(b"\x89PNG")
        xml = doc.read("word/document.xml").decode()
        assert NOTES not in xml and "&lt;仅供演示&gt; &amp; 待复核" in xml
        assert 'r:embed="rId4"' in xml
    pdf = client.post(ROOT + "export/pdf", json=payload)
    assert pdf.headers["content-type"] == "application/pdf"
    with pdfium.PdfDocument(pdf.content) as doc:
        assert len(doc) > 1
        assert (
            sum(len(list(page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]))) for page in doc)
            == 2
        )
    payload["draft"]["pair"] = ["PLOT-0000000000000000/1"] * 2
    assert client.post(ROOT + "export/pdf", json=payload).status_code == 422


@pytest.mark.parametrize("xs", [[1, 1], [3, 4]])
def test_no_ambiguous_or_interpolated_pairs(xs):
    plots = [
        {
            "plot_id": "a",
            "experiment_id": "r",
            "plot_config": {"x": "x", "y": "a"},
            "points": [[1, 2], [2, 3]],
        },
        {
            "plot_id": "b",
            "experiment_id": "r",
            "plot_config": {"x": "x", "y": "b"},
            "points": [[xs[0], 1], [xs[1], 2]],
        },
    ]
    with pytest.raises(ValueError):
        _comparison(plots, ["a/1", "b/1"])


def test_flat_singleton_and_extreme_charts():
    from base64 import b64decode

    for points in ([[1, 2]], [[-1e308, 2], [1e308, 2]]):
        png = b64decode(_scatter(points, False, False))
        with Image.open(BytesIO(png)) as panel:
            assert panel.size == (1200, 360)


def test_ai_cannot_reassign_a_number_to_another_unit():
    lines = {(1, 1): "Measured 23 °C and 50 ms."}
    candidate = {
        "kind": "verify",
        "question": "确认 23 ms 的记录吗？",
        "refs": [{"page": 1, "line": 1}],
    }
    assert not analysis.advice_preview({"items": [candidate]}, lines)["candidates"]


def test_same_paper_required_and_pair_partial_coverage(client, scope):
    from reportlab.pdfgen.canvas import Canvas

    run = create_run(client, scope, verify(client, scope))
    raw = BytesIO()
    pdf = Canvas(raw)
    pdf.drawString(60, 550, "Separate simulated paper")
    pdf.save()
    paper = client.post("/api/papers", files={"file": ("sample.pdf", raw.getvalue())}).json()
    foreign = {**run, "paper_id": paper["paper_id"]}
    assert client.post(ROOT + "read", json=foreign).status_code == 422
    plot_a = plot(client, run)
    other = create_run(client, scope, verify(client, scope))
    plot_b = plot(client, other, b"x,y\n1,1\n3,2\n")
    cfg = {"axes": {}, "series": [{"x": "x", "y": "y"}, {"plot_id": plot_b["plot_id"]}]}
    response = client.post(
        "/_charts/" + run["run_id"],
        data={"config": json.dumps(cfg)},
        files={"file": ("data.csv", b"x,y\n1,-1\n2,2\n")},
    )
    assert response.is_success
    result = post(client, "read", run)
    body = work(run, result)
    first, same, overlay = result["series"]
    assert first == plot_a["plot_id"] + "/1"
    body["draft"]["pair"] = [first, same]
    assert client.post(ROOT + "preview", json=body).status_code == 422
    body["draft"]["pair"] = [first, overlay]
    text = report_text(post(client, "preview", body))
    assert other["run_id"] in text and "叠加来源" in text
    assert "配对 1 组" in text and "参照未匹配 1 点" in text and "平均偏差 2" in text


def test_broken_private_method_file_does_not_block_reproduction(client, scope, db):
    src = method_drafts._file(db, scope["paper_id"])
    src.parent.mkdir()
    src.write_text("damaged", encoding="utf-8")
    result = post(client, "read", scope)
    assert not result["draft"]["include_methods"] and result["warning"]
    assert client.post(ROOT + "export/docx", json=export(scope, result)).is_success
    assert src.read_text(encoding="utf-8") == "damaged"
