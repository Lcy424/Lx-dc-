"""Private question desk. No mailbox access and no mail data in project serialization."""

import base64
import binascii
import json
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, SecretStr, ValidationError

from . import group_inquiry as inquiry
from . import group_library as lab
from . import inquiry_mail as mail
from . import store
from .group_local import Ref, Version, local

PREVIEW_SECONDS = 600
MAX_PREVIEWS = 96


class Item(Ref):
    ticket: lab.Id


class Remove(Version):
    ticket: lab.Id


class Submit(Item):
    confirm: bool
    code: SecretStr = Field(min_length=1, max_length=512)


class Reply(Item):
    eml: str = Field(min_length=1, max_length=4 * ((mail.MAX_EML + 2) // 3))


def tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS lab.contacts (
        id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(id),
        name TEXT NOT NULL, address TEXT NOT NULL, UNIQUE(project,name,address)
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS lab.inquiries (
        id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES projects(id),
        created TEXT NOT NULL, state TEXT NOT NULL, letter TEXT NOT NULL,
        archived_as TEXT NOT NULL DEFAULT ''
    )""")


@contextmanager
def project(path, body, *, write=False):
    try:
        with lab.session(path, write=write) as db:
            doc, info = lab.read(db, body.id, getattr(body, "revision", None))
            if info["archived"]:
                raise store.Conflict("请先恢复已归档课题。")
            if write:
                tables(db)
            yield db, doc
    except ValidationError:
        raise ValueError("请检查研究记录、跟进长度和本课题记录上限。") from None
    except sqlite3.Error:
        raise HTTPException(503, "无法读写本机询问记录，请检查磁盘空间和权限。") from None


def exists(db, name):
    return bool(
        db.execute(
            "SELECT 1 FROM lab.sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()
    )


def check_contact(db, draft):
    if draft.contact and (
        not exists(db, "contacts")
        or not db.execute(
            "SELECT 1 FROM lab.contacts WHERE project=? AND id=? AND name=? AND address=?",
            (draft.id, draft.contact, draft.person, draft.recipient),
        ).fetchone()
    ):
        raise store.Conflict("联系人已变更，请重新核对收件邮箱。")


def letter(db, body):
    row = None
    if exists(db, "inquiries"):
        row = db.execute(
            "SELECT created,state,letter,archived_as FROM lab.inquiries WHERE project=? AND id=?",
            (body.id, body.ticket),
        ).fetchone()
    if not row:
        raise store.NotFound("本课题中找不到这封询问。")
    return {
        **json.loads(row[2]),
        "ticket": body.ticket,
        "created": row[0],
        "status": row[1],
        "archived_as": row[3],
    }


def message_id(ticket, sender):
    return f"<{ticket}@{sender.rsplit('@', 1)[1]}>"


def router(path: Path):
    routes = APIRouter(
        prefix="/_groups/inquiry", include_in_schema=False, dependencies=[Depends(local)]
    )
    previews = {}
    lock = Lock()
    sending = Lock()

    @routes.post("/list")
    def desk(body: Ref):
        with project(path, body) as (db, _):
            contacts = []
            history = []
            if exists(db, "contacts"):
                contacts = [
                    {"id": key, "name": name, "address": address}
                    for key, name, address in db.execute(
                        "SELECT id,name,address FROM lab.contacts WHERE project=? ORDER BY name,address",
                        (body.id,),
                    )
                ]
            if exists(db, "inquiries"):
                history = [
                    {
                        "ticket": key,
                        "created": created,
                        "status": status,
                        "subject": subject,
                        "person": person,
                        "archived_as": archived,
                    }
                    for key, created, status, subject, person, archived in db.execute(
                        """SELECT id,created,state,json_extract(letter,'$.subject'),json_extract(letter,'$.person'),archived_as
                    FROM lab.inquiries WHERE project=? ORDER BY created DESC""",
                        (body.id,),
                    )
                ]
            return {"contacts": contacts, "history": history, "presets": mail.PRESETS}

    @routes.post("/contact")
    def add(body: inquiry.Contact):
        with project(path, body, write=True) as (db, _):
            db.execute(
                "INSERT OR IGNORE INTO lab.contacts VALUES (?,?,?,?)",
                (uuid4().hex, body.id, body.name, body.address),
            )
        return {"saved": True}

    @routes.post("/remove-contact")
    def remove_contact(body: Remove):
        with project(path, body, write=True) as (db, _):
            db.execute("DELETE FROM lab.contacts WHERE id=? AND project=?", (body.ticket, body.id))
        return {"removed": True}

    @routes.post("/preview")
    def preview(body: inquiry.Draft):
        with project(path, body) as (db, doc):
            check_contact(db, body)
            view = inquiry.compose(doc, body)
            view["anchor"] = inquiry.anchor(doc, view)
        ticket = secrets.token_hex(16)
        with lock:
            now = monotonic()
            for key in [key for key, entry in previews.items() if entry[0] <= now]:
                del previews[key]
            if len(previews) >= MAX_PREVIEWS:
                del previews[next(iter(previews))]
            previews[ticket] = (now + PREVIEW_SECONDS, body, view)
        return {"ticket": ticket, **view}

    @routes.post("/send")
    def submit(body: Submit):
        code = body.code.get_secret_value()
        if not body.confirm or not code.strip() or not code.isascii() or not code.isprintable():
            raise HTTPException(400, "请核对邮件，填写本次 SMTP 授权码并确认发送。")
        if not sending.acquire(blocking=False):
            raise store.Conflict("已有邮件正在发送，请等候结果。")
        try:
            with lock:
                entry = previews.get(body.ticket)
                if not entry or entry[0] <= monotonic() or entry[1].id != body.id:
                    raise store.Conflict("预览已使用或过期，请先查询问记录。")
                _, draft, view = previews.pop(body.ticket)
            mid = message_id(body.ticket, draft.sender)
            msg = mail.message(draft.sender, draft.recipient, draft.subject, view["body"], mid)
            # Commit a reservation before network I/O. A crash leaves an uncertain receipt.
            with project(path, draft, write=True) as (db, doc):
                check_contact(db, draft)
                if inquiry.compose(doc, draft)["body"] != view["body"]:
                    raise store.Conflict("来源已变动，请重新确认邮件。")
                db.execute(
                    "INSERT INTO lab.inquiries(id,project,created,state,letter) VALUES(?,?,?,?,?)",
                    (body.ticket, body.id, store.timestamp(), "uncertain", store.encode(view)),
                )
            result = mail.deliver(draft.host, draft.port, code, msg)
            try:
                with lab.session(path, write=True) as db:
                    db.execute(
                        "UPDATE lab.inquiries SET state=? WHERE project=? AND id=?",
                        (result.status, body.id, body.ticket),
                    )
            except sqlite3.Error:
                raise HTTPException(503, "发送回执未能保存，可能已经发出，请勿重复发送。") from None
            return {"status": result.status, "notice": result.notice}
        finally:
            sending.release()

    @routes.post("/read")
    def read(body: Item):
        with project(path, body) as (db, _):
            return letter(db, body)

    @routes.post("/remove")
    def remove(body: Remove):
        if sending.locked():
            raise store.Conflict("发送期间请暂缓清除本机记录。")
        with project(path, body, write=True) as (db, _):
            db.execute("DELETE FROM lab.inquiries WHERE id=? AND project=?", (body.ticket, body.id))
        return {"removed": True}

    @routes.post("/reply")
    def reply(body: Reply):
        with project(path, body) as (db, _):
            item = letter(db, body)
        try:
            raw = base64.b64decode(body.eml, validate=True)
        except (ValueError, binascii.Error):
            raise ValueError("无法读取邮件，请选择 .eml 或手动摘录。") from None
        return {
            "text": mail.reply_text(raw, message_id(body.ticket, item["sender"]), item["recipient"])
        }

    @routes.post("/archive")
    def archive(body: inquiry.Archive):
        with project(path, body, write=True) as (db, doc):
            view = letter(db, body)
            if view["status"] == "failed" or view["archived_as"]:
                raise store.Conflict("此询问未发出或已归档。请核对询问记录。")
            ident = inquiry.archive(db, doc, body, view)
            db.execute(
                "UPDATE lab.inquiries SET archived_as=? WHERE project=? AND id=?",
                (ident, body.id, body.ticket),
            )
            return {"record": ident}

    return routes
