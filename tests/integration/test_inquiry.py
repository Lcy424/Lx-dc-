"""Same-origin, two independent libraries, no external mailbox or network."""

import base64
import io
import json
from email import policy
from email.message import EmailMessage
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from backend import group_example, group_library, group_package, inquiry_mail, store
from backend.main import create_app

URL = "http://127.0.0.1"
ORIGIN = {"Origin": URL}
PREFIX = "/_groups/inquiry/"
REF = {"id": "72b3ff94719f48db99f52d374e9e667e"}
VERSION = {**REF, "revision": 1}
CONTACT = {"name": "林同学", "address": "graduate@example.org"}
DRAFT = {
    **VERSION,
    "entry": "1" * 32,
    "source": "excerpt",
    "selection": "temperature was 23 °C",
    "person": CONTACT["name"],
    "recipient": CONTACT["address"],
    "author": "周同学",
    "sender": "incoming@example.org",
    "host": "smtp.example.org",
    "port": 465,
    "subject": "请教 · 温度记录",
    "question": "请问当时实测温度记录在哪一列？",
}


def post(client, route, data, status=200):
    r = client.post(PREFIX + route, json=data, headers=ORIGIN)
    assert r.status_code == status, r.text[:150]
    assert r.headers["Cache-Control"] == "no-store"
    return r.json()


def package(db, raw):
    stream = io.BytesIO(raw)
    store.initialize(db)
    return group_package.receive(db, stream, group_library.digest(stream))


def archive(client, version=VERSION):
    res = client.post("/_groups/export", json=version, headers=ORIGIN)
    assert res.status_code == 200
    return res.content


def archive_contents(raw):
    # ZIP timestamps change between exports. Keep duplicate entries and private metadata visible.
    with ZipFile(io.BytesIO(raw)) as z:
        return z.comment, [
            (item.filename, item.comment, item.extra, z.read(item)) for item in z.infolist()
        ]


@pytest.fixture(scope="module")
def sample():
    with group_example.example() as fp:
        return fp.read()


@pytest.fixture
def desk(monkeypatch, sample):
    sent = []

    def accept(host, port, code, mail):
        assert host == "smtp.example.org" and port == 465 and code
        sent.append(mail)
        return inquiry_mail.Result("accepted", "ok")

    monkeypatch.setattr(inquiry_mail, "deliver", accept)
    with TemporaryDirectory() as temp:
        db = Path(temp) / "lab.db"
        package(db, sample)
        with TestClient(create_app(db), base_url=URL) as c:
            yield c, db, sent


def proposal(client, draft=DRAFT):
    v = post(client, "preview", draft)
    return {**REF, "ticket": v["ticket"]}


def confirm(ref):
    return {**ref, "code": token_hex(16), "confirm": True}


def test_ask_receive_and_handover(desk, sample):
    c, db, sent = desk
    assert PREFIX not in json.dumps(c.app.openapi())
    before = archive_contents(archive(c))
    post(c, "contact", {**VERSION, **CONTACT})
    post(c, "contact", {**VERSION, **CONTACT})
    people = post(c, "list", REF)["contacts"]
    assert len(people) == 1
    view = post(c, "preview", {**DRAFT, "contact": people[0]["id"]})
    assert "第 1 页" in view["body"] and DRAFT["selection"] in view["body"]
    assert all(
        word not in view["body"] for word in ("25 °C", "127.0.0.1", "标称值", "nominal", "PAPER-")
    )
    target = {**REF, "ticket": view["ticket"]}
    send = confirm(target)
    assert not sent and not post(c, "list", REF)["history"]
    post(c, "send", {**send, "confirm": False}, 400)
    post(c, "send", {**send, "recipient": "different@example.org"}, 422)
    assert post(c, "send", send)["status"] == "accepted"
    post(c, "send", send, 409)
    assert len(sent) == 1
    m = sent[0]
    assert m["To"] == CONTACT["address"] and m["From"] == DRAFT["sender"]
    assert m.get_content().rstrip() == view["body"] and not m.is_multipart()
    assert m["Subject"] == DRAFT["subject"] and not m["Cc"] and not m["Bcc"]
    assert archive_contents(archive(c)) == before
    # Re-open the app to verify that only the private outbox survives, not the send token.
    with TestClient(create_app(db), base_url=URL) as other:
        post(other, "send", send, 409)
        saved = post(other, "read", target)
        assert saved["status"] == "accepted" and saved["body"] == view["body"]
        answer = EmailMessage()
        answer["From"] = m["To"]
        answer["In-Reply-To"] = m["Message-ID"]
        answer.set_content("附件和签名留在邮箱。原始记录在第九列。")
        answer.add_attachment(b"private_attachment", maintype="application", subtype="octet-stream")
        raw = answer.as_bytes(policy=policy.SMTP)
        content = post(other, "reply", {**target, "eml": base64.b64encode(raw).decode()})
        assert "第九列" in content["text"] and "private_attachment" not in content["text"]
        assert archive_contents(archive(other)) == before
        app = {
            **target,
            "revision": 1,
            "observation": view["quote"],
            "note": "来信提到第九列，待查。",
        }
        record = post(other, "archive", app)["record"]
        post(other, "archive", {**app, "revision": 2}, 409)
        assert post(other, "read", target)["archived_as"] == record
        raw = archive(other, {**REF, "revision": 2})
        with ZipFile(io.BytesIO(raw)) as z:
            content = b"".join(z.read(k) for k in z.namelist())
            assert all(
                word not in content
                for word in [
                    b"@example.org",
                    b"Message-ID",
                    b"private_attachment",
                    b"smtp.example.org",
                    target["ticket"].encode(),
                    "附件和签名".encode(),
                ]
            )
            assert "来信提到第九列".encode() in content
        dest = db.parent / "other.db"
        package(dest, sample)
        new_id = package(dest, raw)["id"]
        with TestClient(create_app(dest), base_url=URL) as new:
            inbox = post(new, "list", {"id": new_id})
            assert not inbox["history"] and not inbox["contacts"]
        with group_library.session(dest) as connection:
            item = group_library.read(connection, new_id)[0].project.records[-1]
            assert item.entry_ids == [DRAFT["entry"]] and item.status == "open"
        post(other, "remove", {**target, "revision": 2})
        assert not post(other, "list", REF)["history"]
        assert archive_contents(archive(other, {**REF, "revision": 2})) == archive_contents(raw)
    assert all(
        send["code"].encode() not in f.read_bytes() for f in db.parent.iterdir() if f.is_file()
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("recipient", "a@x.org,b@y.org"),
        ("recipient", "one <a@x.org>"),
        ("recipient", "one@x.org\r\nBcc: a@x.org"),
        ("subject", "subject\nX-Header: next"),
        ("host", "127.0.0.1"),
        ("host", "localhost"),
        ("host", "https://smtp.example.org"),
        ("host", "office.lan"),
        ("port", 25),
        ("port", True),
        ("selection", "elsewhere"),
        ("record", "a" * 32),
        ("source", "row-999"),
        ("entry", ""),
        ("recipient", "x..z@example.org"),
    ],
)
def test_bad_input_does_not_submit(desk, field, value):
    c, _, sent = desk
    r = c.post(PREFIX + "preview", json={**DRAFT, field: value}, headers=ORIGIN)
    assert r.status_code in (409, 422)
    assert not sent


def test_origin_privacy_and_reconfirmation(desk):
    c, _, sent = desk
    for origin in ("http://outside.invalid", None):
        req = c.post(PREFIX + "preview", headers={"Origin": origin} if origin else {}, json=DRAFT)
        assert req.status_code == 403
    assert (
        c.post(
            PREFIX + "list", headers={**ORIGIN, "Authorization": "Bearer simulated"}, json=REF
        ).status_code
        == 400
    )
    assert c.post(PREFIX + "list", headers=ORIGIN, data=REF).status_code == 415
    post(c, "contact", {**VERSION, **CONTACT})
    key = post(c, "list", REF)["contacts"][0]["id"]
    stale = proposal(c, {**DRAFT, "contact": key})
    post(c, "remove-contact", {**VERSION, "ticket": key})
    post(c, "send", confirm(stale), 409)
    ref = proposal(c)
    project = c.post("/_groups/read", headers=ORIGIN, json=REF).json()["project"]
    project["name"] = "组会后调整"
    assert (
        c.post(
            "/_groups/save", json={"revision": 1, "project": project}, headers=ORIGIN
        ).status_code
        == 200
    )
    post(c, "send", confirm(ref), 409)
    assert not sent


def test_one_row_only_and_retains_empty(desk):
    c, _, _ = desk
    project = c.post("/_groups/read", headers=ORIGIN, json=REF).json()["project"]
    row = project["records"][0]
    row["observation"] = "索引\t原值\t复算值\nA\t0.010\t0.0102\nB\t\t0.000"
    assert (
        c.post(
            "/_groups/save", json={"revision": 1, "project": project}, headers=ORIGIN
        ).status_code
        == 200
    )
    draft = {**DRAFT, "revision": 2, "record": row["id"], "source": "row-2", "selection": ""}
    quote = post(c, "preview", draft)["quote"]
    assert "0.000" in quote and "〔空白〕" in quote and "0.010" not in quote
    post(c, "preview", {**draft, "entry": "2" * 32}, 422)
    post(c, "preview", {**draft, "source": "observation"}, 409)


def test_result_unknown_no_automatic_retry_or_credential_echo(desk, monkeypatch):
    c, _, _ = desk
    calls = []

    def uncertain(*args):
        calls.append(1)
        return inquiry_mail.Result("uncertain", "请核对")

    monkeypatch.setattr(inquiry_mail, "deliver", uncertain)
    ref = proposal(c)
    send = confirm(ref)
    r = post(c, "send", send)
    assert r["status"] == "uncertain" and send["code"] not in str(r)
    post(c, "send", send, 409)
    assert len(calls) == 1
    assert post(c, "read", ref)["status"] == "uncertain"
    error = post(c, "send", {**send, "other": send["code"]}, 422)
    assert send["code"] not in str(error)
