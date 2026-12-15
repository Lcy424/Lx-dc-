"""Independent sample grids, provenance, exports, and failed chart transactions."""

import csv
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app

URL = "http://127.0.0.1"
DATA = b"time,signal,temp,data_origin\n1,1e-6,-5,simulated\n2,1,0,simulated\n8,100,20,simulated"
MAIN = {"x": "time", "y": "signal", "label": "光强"}
AUX = {"x": "time", "y": "temp", "side": "right", "label": "温度"}
AXES = {"left": {"scale": "log", "title": "光强"}, "x": {"scale": "log"}}


@pytest.fixture
def client():
    with (
        TemporaryDirectory() as folder,
        TestClient(create_app(Path(folder) / "plots.db"), base_url=URL) as session,
    ):
        yield session


def run(client, origin="simulated", paper=None):
    key = paper or client.get("/api/papers").json()[0]["paper_id"]
    detail = client.get("/api/papers/" + key).json()
    pid = detail["parameters"][0]["parameter_id"]
    if detail["parameters"][0]["verification_status"] != "verified":
        assert client.patch(
            f"/api/parameters/{pid}", json={"verification_status": "verified"}
        ).is_success
    res = client.post(
        "/api/runs",
        json={
            "paper_id": key,
            "target_figure": "Synthetic figure",
            "source_page": 1,
            "parameters": [pid],
            "data_origin": origin,
        },
    )
    assert res.is_success, res.text
    return res.json()["experiment_id"]


def submit(client, key, series, axes=AXES, raw=DATA, headers=None):
    return client.post(
        "/_charts/" + key,
        data={"config": json.dumps({"series": series, "axes": axes})},
        files={"file": ("example.csv", raw)},
        headers={"Origin": URL} if headers is None else headers,
    )


def read_rows(client, plot):
    result = client.get(plot["csv_url"])
    assert result.is_success
    return list(csv.DictReader(StringIO(result.content.decode("utf-8-sig"))))


def test_dual_axes_round_trip_with_raw_numbers_and_labels(client):
    key = run(client)
    res = submit(client, key, [MAIN, AUX])
    assert res.status_code == 200 and res.headers["cache-control"] == "no-store"
    plot = res.json()
    assert plot["points"] == [[1, 1e-6], [2, 1], [8, 100]]
    cfg = plot["plot_config"]
    assert cfg["x"] == "time" and cfg["y"] == "signal"
    chart = cfg["chart"]
    assert chart["axes"]["x"]["scale"] == "log"
    assert chart["axes"]["right"]["scale"] == "linear"
    assert chart["series"][1]["points"] == [[1, -5], [2, 0], [8, 20]]
    assert client.get("/api/plots/" + plot["plot_id"]).json() == plot
    assert client.get(plot["data_ref"]).content == DATA
    rows = read_rows(client, plot)
    assert len(rows) == 6
    assert rows[0]["y_scale"] == "log" and rows[0]["label"] == "光强"
    assert rows[-1]["label"] == "温度" and rows[-1]["y_axis"] == "right"
    assert all(r["data_origin"] == "simulated" and r["experiment_id"] == key for r in rows)
    assert [float(r["y"]) for r in rows] == [1e-6, 1, 100, -5, 0, 20]
    assert submit(client, key, [MAIN, AUX], raw=DATA + b"\n").status_code == 409
    assert client.get(plot["data_ref"]).content == DATA


def test_different_grid_no_padding_or_interpolation(client):
    other = run(client)
    raw = b"time,signal\n0.1,4\n0.3,5"
    src = client.post(
        f"/api/runs/{other}/plots",
        data={"x": "time", "y": "signal"},
        files={"file": ("other.csv", raw)},
    ).json()
    dest = run(client)
    saved = {"plot_id": src["plot_id"], "label": "=2+5", "side": "right"}
    plot = submit(client, dest, [MAIN, saved]).json()
    line = plot["plot_config"]["chart"]["series"][1]
    assert line["experiment_id"] == other and line["plot_id"] == src["plot_id"]
    assert line["points"] == src["points"] and len(line["points"]) == 2
    assert client.get(line["data_ref"]).content == raw
    rows = read_rows(client, plot)
    assert len(rows) == 5 and rows[-1]["label"] == "'=2+5"
    assert rows[-1]["source_plot_id"] == src["plot_id"] and rows[-1]["experiment_id"] == other
    assert client.get("/api/plots/" + src["plot_id"]).json() == src
    assert submit(client, dest, [MAIN, {"plot_id": plot["plot_id"]}]).status_code == 422
    assert submit(client, other, [MAIN, saved], raw=raw).status_code == 422


@pytest.mark.parametrize(
    "axis,series,number,column",
    [
        ("x", [{"x": "temp", "y": "signal"}], 2, "temp"),
        ("left", [{"x": "time", "y": "temp"}], 2, "temp"),
        ("right", [MAIN, AUX], 2, "temp"),
        ("left", [MAIN, dict(AUX, side="left")], 2, "temp"),
    ],
)
def test_nonpositive_log_never_binds_a_file(client, axis, series, number, column):
    key = run(client)
    for raw in (DATA, DATA.replace(b"-5", b"0")):
        r = submit(client, key, series, {axis: {"scale": "log"}}, raw)
        assert r.status_code == 422
        assert all(
            part in r.json()["detail"] for part in ("曲线", f"第 {number} 行", column, "正数")
        )
        assert client.get("/api/runs/" + key).json()["data_ref"] is None
    assert submit(client, key, series, {}).is_success


@pytest.mark.parametrize(
    "bad",
    [
        [],
        [MAIN] * 9,
        [AUX],
        [MAIN, MAIN],
        [MAIN, dict(AUX, label="光强")],
        [MAIN, dict(AUX, x="signal")],
        [MAIN, dict(AUX, y="no-such")],
        [MAIN, dict(AUX, points=[[1, 2]])],
        [MAIN, dict(AUX, plot_id="PLOT-" + "0" * 16)],
        [MAIN, {"plot_id": "PLOT-" + "0" * 16}],
        [MAIN, dict(AUX, label="a" * 65)],
        [MAIN, dict(AUX, side="other")],
        [MAIN, dict(AUX, y="data_origin")],
    ],
)
def test_bad_inputs_never_write_partial_plot(client, bad):
    key = run(client)
    assert submit(client, key, bad).status_code == 422
    assert client.get(f"/api/runs/{key}/data.csv").status_code == 404
    assert not client.get("/api/papers/" + client.get("/api/papers").json()[0]["paper_id"]).json()[
        "plots"
    ]


def test_alternate_x_requires_common_title_and_each_axis_is_checked(client):
    key = run(client)
    line = dict(AUX, x="signal")
    assert submit(client, key, [MAIN, line]).status_code == 422
    assert submit(client, key, [MAIN, line], {"x": {"title": "X"}}).is_success
    assert submit(client, key, [MAIN, AUX], {"left": {"scale": "symlog"}}).status_code == 422
    assert submit(client, key, [MAIN, AUX], raw=DATA.replace(b"-5", b"nan")).status_code == 422


@pytest.mark.parametrize("headers", [{}, {"Origin": "https://unrelated.example"}])
def test_chart_requires_local_origin(client, headers):
    key = run(client)
    r = submit(client, key, [MAIN, AUX], headers=headers)
    assert r.status_code == 403 and r.headers["cache-control"] == "no-store"
    assert not any(p.startswith("/_charts/") for p in client.get("/openapi.json").json()["paths"])


def test_no_cross_paper_or_mixed_origin_saved_curves(client):
    from io import BytesIO

    from reportlab.pdfgen.canvas import Canvas

    sample = BytesIO()
    c = Canvas(sample)
    c.drawString(10, 700, "Synthetic power was 12 mW.")
    c.save()
    other = client.post("/api/papers", files={"file": ("example.pdf", sample.getvalue())}).json()
    key = run(client, "public", other["paper_id"])
    real = run(client, "real", other["paper_id"])
    demo = next(p for p in client.get("/api/papers").json() if p["is_demo"])
    original = run(client, paper=demo["paper_id"])
    raw = b"time,signal\n1,4\n2,8"
    for foreign in [real, original]:
        src = submit(client, foreign, [MAIN], raw=raw).json()
        res = submit(client, key, [MAIN, {"plot_id": src["plot_id"]}], raw=raw)
        assert res.status_code == 422
        assert client.get("/api/runs/" + key).json()["data_ref"] is None


def test_eight_curves_and_preserved_extreme_values(client):
    columns = ["x"] + [f"s{i}" for i in range(8)]
    data = (
        ",".join(columns) + "\n" + ",".join(["1e-296"] * 9) + "\n" + ",".join(["1e290"] * 9)
    ).encode()
    spec = [{"x": "x", "y": y} for y in columns[1:]]
    r = submit(client, run(client), spec, raw=data)
    assert r.is_success and len(read_rows(client, r.json())) == 16
