"""Local photo previews and native exports cannot change the data source."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from fastapi.testclient import TestClient

from backend import experiment_tools as tools
from backend.main import create_app

URL = "http://127.0.0.1"
PHOTO = "/_measurements/photo"
HEADERS = {"Origin": URL}
FILE = {"file": ("table.jpg", b"example pixels", "image/jpeg")}


@pytest.fixture
def client():
    with (
        TemporaryDirectory() as folder,
        TestClient(create_app(Path(folder) / "experimental.db"), base_url=URL) as session,
    ):
        yield session


def experiment(client):
    key = client.get("/api/papers").json()[0]["paper_id"]
    paper = client.get("/api/papers/" + key).json()
    pid = paper["parameters"][0]["parameter_id"]
    assert client.patch(
        f"/api/parameters/{pid}", json={"verification_status": "verified"}
    ).is_success
    result = client.post(
        "/api/runs",
        json={
            "paper_id": key,
            "source_page": 1,
            "target_figure": "Control",
            "parameters": [pid],
            "data_origin": "simulated",
        },
    )
    assert result.is_success, result.text
    return result.json()["experiment_id"]


def test_no_persistence_until_explicit_save_and_same_origin_export(client, monkeypatch):
    run = experiment(client)
    path = "/api/runs/" + run
    before = client.get(path).json()
    assert not before.get("data_ref")
    result = {
        "columns": ["t", "A", "B"],
        "rows": [["0", "2", ""], ["1", "3", "4"]],
        "uncertain": [[0, 2]],
        "review_headers": [],
        "warnings": [],
    }
    monkeypatch.setattr(
        tools, "recognize", lambda data: result if data == b"example pixels" else {}
    )
    response = client.post(PHOTO, files=FILE, headers=HEADERS)
    assert response.json() == result and response.headers["cache-control"] == "no-store"
    assert client.get(path).json() == before
    raw = b"t,A,B,data_origin\n0,2,2.5,simulated\n1,3,4,simulated\n"
    config = {"axes": {}, "series": [{"x": "t", "y": "A"}, {"x": "t", "y": "B", "side": "right"}]}
    saved = client.post(
        "/_charts/" + run,
        headers=HEADERS,
        files={"file": ("test.csv", raw)},
        data={"config": json.dumps(config)},
    )
    assert saved.is_success, saved.text
    plot = saved.json()
    endpoint = "/_charts/" + plot["plot_id"] + "/origin"
    calls = []

    def export(obj, mode, grid):
        calls.append((obj, mode, grid))
        return b"native bytes"

    monkeypatch.setattr(tools, "project", export)
    assert client.post(endpoint, json={}).status_code == 403
    assert client.post(endpoint, json={"path": "C:/base"}, headers=HEADERS).status_code == 422
    assert client.post(endpoint, json={"mode": "formula"}, headers=HEADERS).status_code == 422
    assert (
        client.post(
            endpoint, json={}, headers={**HEADERS, "Authorization": "Bearer dummy"}
        ).status_code
        == 400
    )
    assert (
        client.post(
            endpoint, content="{}", headers={**HEADERS, "Content-Type": "text/plain"}
        ).status_code
        == 422
    )
    assert client.post("/_charts/unknown/origin", json={}, headers=HEADERS).status_code == 404
    assert calls == []
    obj = client.post(endpoint, json={"mode": "scatter", "grid": False}, headers=HEADERS)
    assert obj.content == b"native bytes"
    assert calls == [(plot, "scatter", False)]
    assert obj.headers["cache-control"] == "no-store"
    assert "_simulated.opju" in obj.headers["content-disposition"]
    assert client.get(plot["data_ref"]).content == raw
    assert client.get("/api/plots/" + plot["plot_id"]).json() == plot
    assert PHOTO not in client.app.openapi()["paths"]
    assert not any(route.endswith("/origin") for route in client.app.openapi()["paths"])


@pytest.mark.parametrize(
    ("headers", "code"),
    [
        ({}, 403),
        ({"Origin": "https://example.org"}, 403),
        ({**HEADERS, "Authorization": "Bearer dummy"}, 400),
    ],
)
def test_local_operations_do_not_accept_credentials_or_cross_origin(
    client, monkeypatch, headers, code
):
    monkeypatch.setattr(tools, "recognize", lambda _: pytest.fail("worker called"))
    assert client.post(PHOTO, headers=headers, files=FILE).status_code == code


def test_invalid_photo_and_payload_size_do_not_start_ocr(client, monkeypatch):
    monkeypatch.setattr(tools, "_worker", lambda *args: pytest.fail("worker called"))
    response = client.post(PHOTO, headers=HEADERS, files=FILE)
    assert response.status_code == 422 and "JPEG" in response.text
    assert client.post(PHOTO, headers=HEADERS).status_code == 422
    assert client.post(PHOTO, headers=HEADERS, files=list(FILE.items()) * 2).status_code == 422
    monkeypatch.setattr(tools, "MAX_PHOTO_BYTES", 6)
    assert client.post(PHOTO, headers=HEADERS, files=FILE).status_code == 413
    assert (
        client.post(PHOTO, headers=HEADERS, files={"file": ("x", b"z" * 67000)}).status_code == 413
    )


def test_unavailable_tool_is_actionable_and_releases_lock(client, monkeypatch):
    def error(data):
        raise tools.ToolError("请先安装本机识别组件")

    monkeypatch.setattr(tools, "recognize", error)
    for _ in range(2):
        response = client.post(PHOTO, headers=HEADERS, files=FILE)
        assert response.status_code == 503 and "本机识别" in response.text
        assert response.headers["cache-control"] == "no-store"
        assert "example pixels" not in response.text
