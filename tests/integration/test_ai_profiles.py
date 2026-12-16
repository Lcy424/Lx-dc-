import json
import secrets
import sys

import pytest
from fastapi.testclient import TestClient

from backend import ai_client
from backend.ai_gateway import destination
from desktop.windows.server import desktop_app

PORT = 59731
BASE = f"http://127.0.0.1:{PORT}"
SECRET = f"tok-{secrets.token_hex(16)}"
BODY = {
    "provider": "custom",
    "model": "org/m1",
    "models": ["org/m1", "org/m2"],
    "base_url": "https://gateway.example.com/v1",
    "trusted_host": "gateway.example.com",
}
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")


def make_client(tmp_path):
    app = desktop_app(tmp_path / "test.db", b"a" * 64, PORT)
    return TestClient(
        app,
        base_url=BASE,
        headers={"Origin": BASE, "X-Paper2Lab-Session": "a" * 64},
    )


def auth(key=SECRET):
    return {"Authorization": f"Bearer {key}"}


@windows_only
def test_save_restore_models_clear(tmp_path, monkeypatch):
    monkeypatch.setattr(ai_client, "list_models", lambda p, k: ["org/m1", "org/m2"])
    with make_client(tmp_path) as c:
        r = c.post("/_ai/profiles/save", json=BODY, headers=auth())
        assert r.status_code == 200 and SECRET not in r.text
        pid = r.json()["profiles"][0]["profile_id"]
    for f in tmp_path.rglob("*"):
        if f.is_file():
            assert SECRET.encode() not in f.read_bytes()

    with make_client(tmp_path) as c:  # same path: restored
        r = c.post("/_ai/profiles", json={})
        assert r.json()["profiles"][0]["profile_id"] == pid
        assert SECRET not in r.text
        ok = {k: BODY[k] for k in ("provider", "base_url", "trusted_host")}
        assert c.post("/_ai/models", json={**ok, "profile_id": pid}).status_code == 200
        bad = [
            {**ok, "base_url": "https://evil.example.com/v1"},
            {**ok, "base_url": "https://gateway.example.com/other/v1"},
            {**ok, "trusted_host": "evil.example.com"},
        ]
        for b in bad:
            r = c.post("/_ai/models", json={**b, "profile_id": pid})
            assert r.status_code >= 400 and SECRET not in r.text
        # mixing credential header with a stored profile must fail
        r = c.post("/_ai/models", json={**ok, "profile_id": pid}, headers={"X-Api-Key": "x"})
        assert r.status_code >= 400

        assert c.post("/_ai/profiles/clear", json={}).status_code == 200
        assert c.post("/_ai/profiles", json={}).json()["profiles"] == []
        r = c.post("/_ai/models", json={**ok, "profile_id": pid})
        assert r.status_code >= 400


@windows_only
def test_clear_single_profile_keeps_sibling(tmp_path, monkeypatch):
    k1, k2 = f"tok-{secrets.token_hex(16)}", f"tok-{secrets.token_hex(16)}"
    monkeypatch.setattr(
        ai_client, "list_models", lambda p, k: ["org/m1"] if k == k1 else ["org/m2"]
    )
    b1 = {
        "provider": "custom",
        "model": "org/m1",
        "models": ["org/m1"],
        "base_url": "https://gw1.example.com/v1",
        "trusted_host": "gw1.example.com",
    }
    b2 = {
        "provider": "custom",
        "model": "org/m2",
        "models": ["org/m2"],
        "base_url": "https://gw2.example.com/v1",
        "trusted_host": "gw2.example.com",
    }
    with make_client(tmp_path) as c:
        r1 = c.post("/_ai/profiles/save", json=b1, headers=auth(k1))
        assert r1.status_code == 200 and k1 not in r1.text
        pid1 = r1.json()["profiles"][0]["profile_id"]

        r2 = c.post("/_ai/profiles/save", json=b2, headers=auth(k2))
        assert r2.status_code == 200 and k1 not in r2.text and k2 not in r2.text
        pids = [p["profile_id"] for p in r2.json()["profiles"]]
        assert len(pids) == 2 and pid1 in pids
        pid2 = next(p for p in pids if p != pid1)

        rc = c.post("/_ai/profiles/clear", json={"profile_id": pid1})
        assert rc.status_code == 200 and k1 not in rc.text and k2 not in rc.text

    with make_client(tmp_path) as c:
        rem = c.post("/_ai/profiles", json={}).json()["profiles"]
        assert [p["profile_id"] for p in rem] == [pid2]
        ok1 = {k: b1[k] for k in ("provider", "base_url", "trusted_host")}
        ok2 = {k: b2[k] for k in ("provider", "base_url", "trusted_host")}
        assert c.post("/_ai/models", json={**ok1, "profile_id": pid1}).status_code >= 400
        rm2 = c.post("/_ai/models", json={**ok2, "profile_id": pid2})
        assert rm2.status_code == 200 and rm2.json()["models"] == ["org/m2"]
        assert k1 not in rm2.text and k2 not in rm2.text

    for f in tmp_path.rglob("*"):
        if f.is_file():
            raw = f.read_bytes()
            assert k1.encode() not in raw and k2.encode() not in raw


def test_models_rejects_official_rewrite_and_paper(tmp_path, monkeypatch):
    monkeypatch.setattr(ai_client, "list_models", lambda p, k: ["x"])
    with make_client(tmp_path) as c:
        for extra in (
            {"base_url": "https://evil.example.com/v1"},
            {"paper": "text"},
            {"url": "https://evil.example.com/"},
        ):
            r = c.post("/_ai/models", json={"provider": "openai", **extra}, headers=auth())
            assert r.status_code >= 400 and SECRET not in r.text


class FakeResp:
    def __init__(self, status=200, body=b"", headers=None):
        self.status, self.headers, self._b = status, headers or {}, body

    def getheader(self, name, default=None):
        return self.headers.get(name, default)

    def read1(self, n=-1):
        out, self._b = self._b[:n] if n >= 0 else self._b, self._b[n:] if n >= 0 else b""
        return out

    read = read1

    def close(self):
        pass


def fake_conn(monkeypatch, resp, calls):
    resps = iter(resp) if isinstance(resp, (list, tuple)) else None

    class Conn:
        def __init__(self, *a, **k):
            calls.append(("init", a, k))

        def request(self, method, path, *a, **k):
            calls.append((method, path, k.get("headers") or (a[1] if len(a) > 1 else {})))

        def getresponse(self):
            return next(resps) if resps is not None else resp

        def close(self):
            pass

    monkeypatch.setattr(ai_client, "HTTPSConnection", Conn)
    monkeypatch.setattr(ai_client, "GatewayConnection", Conn, raising=False)


def payload(ids):
    return json.dumps({"data": [{"id": i} for i in ids]}).encode()


def reqs(calls):
    return [c for c in calls if c[0] != "init"]


def test_official_list_models_get_v1_models(monkeypatch):
    calls = []
    fake_conn(monkeypatch, FakeResp(body=payload(["a", "b", "a", "b"])), calls)
    assert ai_client.list_models("openai", SECRET) == ["a", "b"]
    ((m, path, _),) = reqs(calls)
    assert (m, path) == ("GET", "/v1/models")


def test_gateway_list_models_prefix(monkeypatch):
    calls = []
    fake_conn(monkeypatch, FakeResp(body=payload(["org/m1"])), calls)
    gw = destination("https://gateway.example.com/prefix/v1", "gateway.example.com")
    assert ai_client.list_models(gw, SECRET) == ["org/m1"]
    ((m, path, _),) = reqs(calls)
    assert (m, path) == ("GET", "/prefix/v1/models")


def test_unsafe_ids_filtered(monkeypatch):
    ids = ["ok/m", "", None, "bad id\n", "x" * 5000, "<script>"]
    body = json.dumps({"data": [{"id": i} for i in ids] + [{"name": "n"}, "str"]}).encode()
    fake_conn(monkeypatch, FakeResp(body=body), [])
    assert ai_client.list_models("openai", SECRET) == ["ok/m"]


@pytest.mark.parametrize(
    "status,hdr",
    [
        (301, {"Location": "https://evil.example.com/v1/models"}),
        (302, {"Location": "/elsewhere"}),
        (401, {}),
        (500, {}),
    ],
)
def test_redirect_and_error_rejected_without_echo(monkeypatch, status, hdr):
    fake_conn(monkeypatch, FakeResp(status, f"echo {SECRET}".encode(), hdr), [])
    with pytest.raises(Exception) as e:
        ai_client.list_models("openai", SECRET)
    assert SECRET not in str(e.value) and "evil.example.com" not in str(e.value)


def test_bailian_catalog_list_models(monkeypatch):
    token = f"tok-{secrets.token_hex(16)}"
    host = "ws01.cn-beijing.maas.aliyuncs.com"
    gw = destination(f"https://{host}/api/v1/models", host)
    assert gw.host == host and gw.path == "/compatible-mode/v1/chat/completions"

    pages = [
        FakeResp(
            body=json.dumps(
                {
                    "output": {
                        "page_no": 1,
                        "page_size": 1,
                        "total": 2,
                        "next": "https://evil.example.com/api/v1/models?page_no=2",
                        "models": [{"model": "qwen-max"}],
                    },
                    "next": "https://evil.example.com/next",
                }
            ).encode()
        ),
        FakeResp(
            body=json.dumps(
                {
                    "output": {
                        "page_no": 2,
                        "page_size": 1,
                        "total": 2,
                        "next": "https://evil.example.com/api/v1/models?page_no=3",
                        "models": [{"model": "qwen-max"}, {"model": "qwen-plus"}],
                    },
                    "next": "https://evil.example.com/next2",
                }
            ).encode()
        ),
    ]
    calls = []
    fake_conn(monkeypatch, pages, calls)
    assert ai_client.list_models(gw, token) == ["qwen-max", "qwen-plus"]
    inits = [c for c in calls if c[0] == "init"]
    assert len(inits) == 2 and gw.host == host and all(c[1] == (gw,) for c in inits)
    assert [(m, path) for m, path, _ in reqs(calls)] == [
        ("GET", "/api/v1/models?page_no=1&page_size=100"),
        ("GET", "/api/v1/models?page_no=2&page_size=100"),
    ]
    assert all("evil.example.com" not in str(c) for c in calls)
