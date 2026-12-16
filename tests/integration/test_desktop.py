"""Exercise the Windows host protocol without a browser, mail server or real library."""

import os
import secrets
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import experiment_tools
from desktop.windows.server import desktop_app


def test_desktop_requires_exact_host_and_one_secret(tmp_path):
    token = secrets.token_hex(32)
    origin = "http://127.0.0.1:59731"
    app = desktop_app(tmp_path / "test.db", token.encode(), 59731)
    header = ("X-Paper2Lab-Session", token)
    with TestClient(app, base_url=origin) as client:
        for path in ("/", "/api/papers", "/_groups/list"):
            for headers in ([], [(header[0], "no")], [header, header], [header, ("Host", "evil")]):
                denied = client.get(path, headers=headers)
                assert denied.status_code == 403
                assert token not in denied.text
                assert denied.headers["Cache-Control"] == "no-store"
        page = client.get("/", headers=[header])
        assert page.status_code == 200 and token not in page.text
        assert client.get("/api/papers", headers=[header]).status_code == 200
        rejected = client.post("/api/papers", headers=[header, ("Origin", "https://example.org")])
        assert rejected.status_code == 403


def test_packaged_workers_need_matching_runtime(tmp_path, monkeypatch):
    root = tmp_path / "app"
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    monkeypatch.setattr(experiment_tools, "ROOT", root)
    exe = runtime / "python.exe"
    (runtime / "python312._pth").write_text("Lib\n", encoding="ascii")
    assert experiment_tools.interpreter("ocr").is_relative_to(root / "storage")
    monkeypatch.setattr(sys, "executable", str(exe))
    assert experiment_tools.interpreter("ocr") == experiment_tools.interpreter("origin") == exe
    assert experiment_tools.interpreter("unrelated") != exe


@pytest.mark.parametrize("valid", [False, True])
def test_service_uses_private_data_and_stops_on_pipe_close(tmp_path, valid):
    home = tmp_path / "本机 用户"
    other = tmp_path / "other.db"
    token = secrets.token_hex(32) if valid else "invalid"
    command = [sys.executable, "-X", "utf8", "-m", "desktop.windows.server"]
    with (
        subprocess.Popen(
            command,
            cwd=Path(__file__).resolve().parents[2],
            env={**os.environ, "LOCALAPPDATA": str(home), "PAPER2LAB_DB": str(other)},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as proc,
        ThreadPoolExecutor(1) as pool,
    ):
        try:
            proc.stdin.write(f"{token}\r\n".encode())
            proc.stdin.flush()
            ready = pool.submit(proc.stdout.readline).result(timeout=30)
            if valid:
                assert ready.startswith(b"READY ") and token.encode() not in ready
                port = int(ready.split()[1])
                connection = HTTPConnection("127.0.0.1", port, timeout=10)
                try:
                    connection.request("GET", "/")
                    denied = connection.getresponse()
                    assert denied.status == 403
                    denied.read()
                    connection.request("GET", "/", headers={"X-Paper2Lab-Session": token})
                    page = connection.getresponse()
                    assert page.status == 200 and b"Paper2Lab" in page.read()
                finally:
                    connection.close()
            else:
                assert not ready
            proc.stdin.close()
            assert proc.wait(timeout=10) == (0 if valid else 2)
            assert token.encode() not in proc.stderr.read()
        finally:
            if proc.poll() is None:
                proc.kill()
    assert not other.exists()
    assert (home / "Paper2Lab/data/paper2lab.sqlite3").is_file() is valid
