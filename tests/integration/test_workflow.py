from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas

from backend import main
from backend.literature import MAX_PDF_BYTES
from backend.main import create_app
from backend.measurements import MAX_CSV_BYTES, parse_csv

BASE_URL = "http://127.0.0.1"


@pytest.fixture
def database():
    with TemporaryDirectory() as temp:
        yield Path(temp) / "paper2lab.db"


@pytest.fixture
def client(database):
    with TestClient(create_app(database), base_url=BASE_URL) as session:
        yield session


def demo(client):
    paper = client.get("/api/papers").json()[0]
    return client.get(f"/api/papers/{paper['paper_id']}").json()


def upload_pdf(client):
    buf = BytesIO()
    c = Canvas(buf)
    c.setTitle("Synthetic control")
    c.setAuthor("Test A; Test B")
    c.drawString(50, 500, "Figure 3. Test voltage was 40 mV.")
    c.save()
    return client.post("/api/papers", files={"file": ("control.pdf", buf.getvalue())}).json()


def review(client, key, status="verified"):
    return client.patch(f"/api/parameters/{key}", json={"verification_status": status})


def fields(detail):
    return {
        "paper_id": detail["paper"]["paper_id"],
        "target_figure": "Figure 1",
        "source_page": 2,
        "parameters": [detail["parameters"][-1]["parameter_id"]],
        "data_origin": "simulated",
        "changes_from_paper": ["Synthetic run with a different sampling interval"],
        "notes": "模拟数据",
    }


def create_run(client):
    body = fields(demo(client))
    assert review(client, body["parameters"][0]).status_code == 200
    result = client.post("/api/runs", json=body)
    assert result.status_code == 200, result.text
    return result.json()["experiment_id"]


def plot(client, run, data, x="illuminance_lx", y="voltage_mV"):
    return client.post(
        f"/api/runs/{run}/plots", data={"x": x, "y": y}, files={"file": ("sample.csv", data)}
    )


def test_roundtrip_with_restart_and_source_recovery(database):
    path = database
    with TestClient(create_app(path), base_url=BASE_URL) as client:
        doc = demo(client)
        pdf = client.get(doc["paper"]["storage_ref"])
        assert pdf.content.startswith(b"%PDF-")
        upload = client.post("/api/papers", files={"file": ("renamed.pdf", pdf.content)})
        assert upload.json() == doc["paper"]
        assert client.get(doc["pages"][1]["image_url"]).content.startswith(b"\x89PNG")
        run_id = create_run(client)
        data = client.get("/api/demo.csv").content
        preview = client.post("/api/csv/preview", files={"file": ("sim.csv", data)}).json()
        assert preview["row_count"] == 11 and len(preview["rows"]) == 5
        result = plot(client, run_id, data)
        assert result.status_code == 200, result.text
        expected = result.json()
        assert expected["points"][-1] == [500, 269.6]

    with TestClient(create_app(path), base_url=BASE_URL) as client:
        assert len(client.get("/api/papers").json()) == 1
        result = client.get("/api/plots/" + expected["plot_id"]).json()
        assert result == expected
        run = client.get("/api/runs/" + result["experiment_id"]).json()
        assert run["data_origin"] == result["data_origin"] == "simulated"
        assert run["data_ref"] == result["data_ref"]
        assert client.get(run["data_ref"]).content == data
        exported = client.get(result["csv_url"])
        assert "simulated" in exported.headers["content-disposition"]
        parsed = parse_csv(exported.content)
        assert parsed.columns == ["illuminance_lx", "voltage_mV", "data_origin"]
        assert all(row[-1] == "simulated" for row in parsed.rows)
        detail = client.get("/api/papers/" + run["paper_id"]).json()
        assert detail["plots"] == [result] and detail["runs"] == [run]
        item = next(p for p in detail["parameters"] if p["parameter_id"] in run["parameters"])
        assert item["verification_status"] == "verified"
        source = item["evidence"][0]
        assert source["paper_id"] == run["paper_id"]
        assert source["quote"] in detail["pages"][source["page"] - 1]["text"]
        assert run["changes_from_paper"] == fields(doc)["changes_from_paper"]
        assert item["evidence"] == doc["parameters"][-1]["evidence"]


def test_evidence_is_bound_to_page_and_human_review(client):
    doc = demo(client)
    url = f"/api/papers/{doc['paper']['paper_id']}/parameters"
    evidence = {
        "display_name": "温度",
        "value_text": "23",
        "unit": "°C",
        "page": 1,
        "quote": "The nominal sensor temperature was 23 °C.",
    }
    for change in (
        {"page": 0},
        {"page": 2},
        {"page": 3},
        {"quote": "made up 23 °C"},
        {"value_text": "45"},
        {"unit": "K"},
        {"verification_status": "verified"},
    ):
        response = client.post(url, json=evidence | change)
        assert response.status_code == 422 and isinstance(response.json()["detail"], str)
    item = client.post(url, json=evidence).json()
    assert item["verification_status"] == "pending_review"
    body = fields(doc) | {"parameters": [item["parameter_id"]]}
    assert client.post("/api/runs", json=body).status_code == 422
    assert review(client, item["parameter_id"], "rejected").status_code == 200
    assert client.post("/api/runs", json=body).status_code == 422
    assert review(client, item["parameter_id"]).status_code == 200
    assert client.post("/api/runs", json=body).status_code == 200
    assert review(client, item["parameter_id"], "pending_review").status_code == 409
    assert len(demo(client)["parameters"]) == len(doc["parameters"]) + 1


def test_unverified_or_cross_paper_run_fails(client):
    body = fields(demo(client))
    key = body["parameters"][0]
    review(client, key)
    for change in (
        {"source_page": 3},
        {"parameters": [key, key]},
        {"parameters": []},
        {"data_origin": "real"},
        {"data_origin": "unknown"},
        {"data_origin": None},
        {"parameters": ["unknown"]},
        {"target_figure": "  "},
    ):
        assert client.post("/api/runs", json=body | change).status_code == 422
    other = upload_pdf(client)
    assert other["authors"] == ["Test A", "Test B"] and not other["is_demo"]
    wrong = body | {"paper_id": other["paper_id"], "source_page": 1}
    assert client.post("/api/runs", json=wrong).status_code == 422
    detail = client.get("/api/papers/" + other["paper_id"]).json()
    assert not detail["runs"]
    other_id = detail["parameters"][0]["parameter_id"]
    review(client, other_id)
    public_run = wrong | {"parameters": [other_id], "data_origin": "public"}
    run_id = client.post("/api/runs", json=public_run).json()["experiment_id"]
    assert plot(client, run_id, client.get("/api/demo.csv").content).status_code == 422
    assert plot(client, run_id, b"t,mV\n0,3\n1,4", "t", "mV").status_code == 200


def test_plot_failure_does_not_bind_file(client):
    run = create_run(client)
    assert client.get(f"/api/runs/{run}/data.csv").status_code == 404
    for bad in (b"x,y\n1,no", b"x,y,data_origin\n1,2,real", b"x,y\n1,2\n3,"):
        assert plot(client, run, bad, "x", "y").status_code == 422
    assert client.get("/api/runs/" + run).json()["data_ref"] is None
    assert not demo(client)["plots"]
    data = b"x,y\n1,2\n3,4"
    assert plot(client, run, data, "x", "y").status_code == 200
    assert plot(client, run, data, "y", "x").status_code == 200
    assert plot(client, run, data + b"\n5,6", "x", "y").status_code == 409
    assert client.get(f"/api/runs/{run}/data.csv").content == data
    assert len(demo(client)["plots"]) == 2


def test_two_concurrent_files_cannot_replace_each_other(client):
    run = create_run(client)
    versions = [b"x,y\n1,2", b"x,y\n3,4"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda data: plot(client, run, data, "x", "y"), versions))
    assert sorted(r.status_code for r in responses) == [200, 409]
    saved = client.get(f"/api/runs/{run}/data.csv").content
    assert saved == versions[next(i for i, r in enumerate(responses) if r.status_code == 200)]
    assert len(demo(client)["plots"]) == 1


def test_newest_first_history_keeps_files_and_plots_scoped_to_run(client):
    first = create_run(client)
    a = plot(client, first, b"t,y\n0,3", "t", "y").json()
    second = create_run(client)
    detail = demo(client)
    assert [run["experiment_id"] for run in detail["runs"]] == [second, first]
    assert detail["runs"][0]["data_ref"] is None
    assert [p["experiment_id"] for p in detail["plots"]] == [first]
    b = plot(client, second, b"t,y\n0,8", "t", "y").json()
    assert demo(client)["plots"] == [b, a]
    assert client.get(a["data_ref"]).content == b"t,y\n0,3"
    assert client.get(b["data_ref"]).content == b"t,y\n0,8"


def test_reject_invalid_input_without_changes(client):
    for data in (b"bad", b"%PDF-1.4\nbroken"):
        response = client.post("/api/papers", files={"file": ("bad.pdf", data)})
        assert response.status_code == 422
    assert client.get("/api/papers/unknown").status_code == 404
    assert review(client, "unknown").status_code == 404
    assert (
        client.post(
            "/api/papers", headers={"Content-Length": str(MAX_PDF_BYTES + 65537)}
        ).status_code
        == 413
    )
    assert (
        client.post(
            "/api/csv/preview", files={"file": ("large.csv", b"x" * (MAX_CSV_BYTES + 1))}
        ).status_code
        == 413
    )
    assert client.post("/api/papers", headers={"origin": "https://example.org"}).status_code == 403
    assert len(client.get("/api/papers").json()) == 1


def test_pdf_table_positions_survive_import_and_restart(database):
    buf = BytesIO()
    c = Canvas(buf, invariant=1)
    c.drawString(50, 710, "Table 2. Sensor comparison")
    c.drawString(50, 690, "Group")
    c.drawString(213, 700, "Signal")
    c.drawString(216, 688, "(mV)")
    c.drawString(321, 700, "Delay")
    c.drawString(323, 688, "(ms)")
    for y, label, voltage, delay in [(666, "A (rev 3)", "32", "16"), (650, "B", "48", "12")]:
        c.drawString(50, y, label)
        c.drawString(220, y, voltage)
        c.drawString(330, y, delay)
    c.save()
    data = buf.getvalue()
    with TestClient(create_app(database), base_url=BASE_URL) as session:
        response = session.post("/api/papers", files={"file": ("grid.pdf", data)})
        assert response.status_code == 200, response.text
        url = "/api/papers/" + response.json()["paper_id"]

    with TestClient(create_app(database), base_url=BASE_URL) as session:
        detail = session.get(url).json()
        assert session.get(detail["paper"]["storage_ref"]).content == data
        text = detail["pages"][0]["text"]
        assert "Group\tSignal (mV)\tDelay (ms)" in text
        items = detail["parameters"]
        assert sorted((i["value_text"], i["unit"]) for i in items) == [
            ("12", "ms"),
            ("16", "ms"),
            ("32", "mV"),
            ("48", "mV"),
        ]
        assert all(i["verification_status"] == "pending_review" for i in items)
        assert all(i["evidence"][0]["quote"] in text for i in items)
        row = next(p for p in items if p["value_text"] == "16")["evidence"][0]
        assert row["quote"] == "A (rev 3)\t32\t16"
        assert "表 2" in row["location"] and "Delay" in row["location"]
        body = {
            "page": 1,
            "quote": row["quote"],
            "display_name": "Delay",
            "value_text": "16",
            "unit": "ms",
        }
        assert session.post(url + "/parameters", json={**body, "unit": "mV"}).status_code == 422
        manual = session.post(url + "/parameters", json=body)
        assert manual.status_code == 200
        assert manual.json()["evidence"] == [row]


def test_local_pdf_import_limit_is_inclusive_and_checked_on_file_size(client, monkeypatch):
    assert MAX_PDF_BYTES == 256 * 1024**2
    buf = BytesIO()
    pdf = Canvas(buf, invariant=1)
    pdf.drawString(100, 500, "Calibrated optical sensor.")
    pdf.save()
    data = buf.getvalue()
    # Exercise the exact limit and +1 byte without allocating hundreds of MiB in CI.
    monkeypatch.setattr(main, "MAX_PDF_BYTES", len(data))
    r = client.post("/api/papers", files={"file": ("at-limit.pdf", data)})
    assert r.status_code == 200
    assert client.get(r.json()["storage_ref"]).content == data
    r = client.post("/api/papers", files={"file": ("over-limit.pdf", data + b" ")})
    assert r.status_code == 413
    assert len(client.get("/api/papers").json()) == 2
