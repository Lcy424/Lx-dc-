"""Local collections and bibliographic records. The paper and experiment schema is unchanged."""

import json
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal
from unicodedata import normalize
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import store
from .literature import parse_pdf
from .local_request import require_local_json
from .review_pdf import document_pdf

ItemID = Annotated[str, Field(pattern=r"^(PAPER|ITEM)-[a-f0-9]{24}$")]
Identifier = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
Name = Annotated[str, Field(min_length=1, max_length=512)]
FieldText = Annotated[str, Field(max_length=512)]


class Input(BaseModel):
    model_config = ConfigDict(strict=True, str_strip_whitespace=True, extra="forbid")


class Folder(Input):
    name: str = Field(min_length=1, max_length=80)
    folder_id: Identifier | None = None


class FolderID(Input):
    folder_id: Identifier


class Item(Input):
    item_id: ItemID


class Metadata(Input):
    title: str = Field(min_length=1, max_length=2000)
    authors: list[Name] = Field(default_factory=list, max_length=500)
    kind: Literal[
        "期刊文章",
        "会议论文",
        "学位论文",
        "图书",
        "图书章节",
        "预印本",
        "报告",
        "网页",
        "数据集",
        "研究笔记",
        "自建文档",
        "PDF 文献",
        "其他",
    ] = "期刊文章"
    year: int | None = Field(default=None, ge=1, le=9999)
    journal: FieldText = ""
    abbreviation: FieldText = ""
    date: FieldText = ""
    volume: FieldText = ""
    issue: FieldText = ""
    pages: FieldText = ""
    publisher: FieldText = ""
    place: FieldText = ""
    doi: FieldText = ""
    url: str = Field(default="", max_length=2048)
    language: FieldText = ""
    issn: FieldText = ""
    isbn: FieldText = ""
    accessed: FieldText = ""
    archive: FieldText = ""
    call_number: FieldText = ""
    tags: str = Field(default="", max_length=2048)
    abstract: str = Field(default="", max_length=12000)
    notes: str = Field(default="", max_length=50000)

    @field_validator("url")
    @classmethod
    def public_url(cls, value):
        if value:
            from urllib.parse import urlsplit

            try:
                parsed = urlsplit(value)
                valid = (
                    parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username
                )
                if not valid or "@" in parsed.netloc or any(c.isspace() for c in value):
                    raise ValueError
            except ValueError:
                raise ValueError("网址请填写不含用户名和密码的 HTTP 或 HTTPS 地址。") from None
        return value


class Membership(Input):
    folders: list[Identifier] = Field(default_factory=list, max_length=200)


class Save(Membership):
    item_id: ItemID | None = None
    revision: Identifier | None = None
    metadata: Metadata
    attachment: str | None = Field(default=None, pattern=r"^PAPER-[a-f0-9]{24}$")


class NewDocument(Membership):
    title: str = Field(min_length=1, max_length=500)
    authors: list[Name] = Field(default_factory=list, max_length=40)
    body: str = Field(default="", max_length=40000)


def _sidecar(path: Path) -> Path:
    return Path(str(path) + ".catalog.sqlite3")


def initialize(path: Path):
    # Finish the catalog schema before any reader can open a deferred transaction.
    with store.transaction(_sidecar(path), write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS folders (
                      id TEXT PRIMARY KEY, name TEXT NOT NULL, normalized TEXT UNIQUE)""")
        db.execute("""CREATE TABLE IF NOT EXISTS entries (
                      id TEXT PRIMARY KEY, metadata TEXT NOT NULL, added TEXT NOT NULL,
                      modified TEXT NOT NULL, revision TEXT NOT NULL, origin TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS members (
                      entry TEXT REFERENCES entries ON DELETE CASCADE,
                      folder TEXT REFERENCES folders ON DELETE CASCADE, PRIMARY KEY(entry,folder))""")
        db.execute("""CREATE TABLE IF NOT EXISTS sources (
                      id TEXT PRIMARY KEY, added TEXT NOT NULL, source TEXT NOT NULL)""")


def import_source(
    path: Path,
    source: str,
    *,
    identifier="",
    version="",
    license_name="",
    url="",
    doi="",
    journal="",
):
    """Record available provenance on first import without changing the public Paper format."""
    info = {
        "name": source,
        "identifier": identifier,
        "version": version,
        "license": license_name,
        "metadata": {k: v for k, v in (("url", url), ("doi", doi), ("journal", journal)) if v},
    }

    def insert(db, key):
        db.execute("ATTACH DATABASE ? AS shelf", (str(_sidecar(path)),))
        db.execute(
            "INSERT OR IGNORE INTO shelf.sources VALUES(?,?,?)",
            (key, store.timestamp(), store.encode(info)),
        )

    return insert


@contextmanager
def _catalog(path: Path, *, write=False):
    # A single connection makes the PDF and its separately stored catalog row atomic.
    with store.transaction(path, write=write) as db:
        db.execute("ATTACH DATABASE ? AS shelf", (str(_sidecar(path)),))
        yield db


def _entry(db, item_id):
    row = db.execute(
        "SELECT metadata,added,modified,revision,origin FROM shelf.entries WHERE id=?",
        (item_id,),
    ).fetchone()
    if not row:
        if item_id.startswith("ITEM-"):
            raise store.NotFound("该条目已关联到 PDF 或不再存在，请刷新文库。")
        return {"item_id": item_id, "metadata": {}, "folders": [], "revision": None}
    return {
        "item_id": item_id,
        "metadata": json.loads(row[0]),
        "added": row[1],
        "modified": row[2],
        "revision": row[3],
        "origin": row[4],
        "folders": [
            f for (f,) in db.execute("SELECT folder FROM shelf.members WHERE entry=?", (item_id,))
        ],
    }


def _folders(db):
    return [
        {"folder_id": fid, "name": name}
        for fid, name in db.execute("SELECT id,name FROM shelf.folders ORDER BY normalized")
    ]


def _index(db):
    members = {}
    for entry, folder in db.execute("SELECT entry,folder FROM shelf.members"):
        members.setdefault(entry, []).append(folder)
    entries = []
    for item_id, metadata, origin in db.execute(
        "SELECT id,metadata,origin FROM shelf.entries ORDER BY added DESC"
    ):
        fields = json.loads(metadata)
        entries.append(
            {
                "item_id": item_id,
                "folders": members.get(item_id, []),
                "origin": origin,
                "metadata": {
                    k: fields[k]
                    for k in ("kind", "title", "authors", "year", "journal", "doi", "tags")
                    if k in fields
                },
            }
        )
    for item_id, source in db.execute(
        """SELECT id,source FROM shelf.sources
           WHERE NOT EXISTS (SELECT 1 FROM shelf.entries WHERE entries.id=sources.id)
           AND json_extract(source,'$.identifier')<>''"""
    ):
        info = json.loads(source)
        entries.append(
            {
                "item_id": item_id,
                "folders": [],
                "origin": info["name"],
                "metadata": info["metadata"],
            }
        )
    return {"folders": _folders(db), "entries": entries}


def _paper_details(db, result):
    item_id = result["item_id"]
    row = db.execute(
        """SELECT paper,length(pdf),substr(json_extract(pages,'$[0]'),1,6000)
           FROM papers WHERE id=?""",
        (item_id,),
    ).fetchone()
    if not row:
        raise store.NotFound("未找到原文。")
    result.update(paper=json.loads(row[0]), size=row[1], front=row[2] or "")
    source = db.execute("SELECT added,source FROM shelf.sources WHERE id=?", (item_id,)).fetchone()
    if source:
        result["source"] = json.loads(source[1])
        result["imported"] = source[0]
        if not result["revision"]:
            result["metadata"] = result["source"]["metadata"]
    counts = db.execute(
        """SELECT count(*), count(*) FILTER (WHERE json_extract(detail,'$.verification_status')='verified')
           FROM parameters WHERE paper_id=?""",
        (item_id,),
    ).fetchone()
    result["review"] = {"count": counts[0], "verified": counts[1]}
    result["runs"] = db.execute(
        "SELECT count(*) FROM runs WHERE paper_id=?", (item_id,)
    ).fetchone()[0]


def _save(db, data: Save, *, origin=""):
    item_id = data.item_id or "ITEM-" + uuid4().hex[:24]
    prior = _entry(db, item_id) if data.item_id else {}
    if prior.get("revision") != data.revision:
        raise store.Conflict("条目已在其他窗口更新，请关闭编辑框并重新打开。")
    if data.attachment:
        if not data.item_id or not item_id.startswith("ITEM-"):
            raise ValueError("只能为无附件的手工条目补充 PDF。")
        if _entry(db, data.attachment)["revision"]:
            raise store.Conflict("该 PDF 已有独立题录，未覆盖。原手工条目仍保留。")
        db.execute("DELETE FROM shelf.entries WHERE id=?", (item_id,))
        item_id = data.attachment
        origin = "补充附件"
    if item_id.startswith("PAPER-"):
        store.one(db, "SELECT id FROM papers WHERE id=?", item_id)
    folders = set(data.folders)
    if not folders.issubset({row[0] for row in db.execute("SELECT id FROM shelf.folders")}):
        raise store.Conflict("所选分类已变更，请刷新文库。")
    now = store.timestamp()
    revision = uuid4().hex
    db.execute(
        """INSERT INTO shelf.entries VALUES(?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET metadata=excluded.metadata,
           modified=excluded.modified, revision=excluded.revision""",
        (
            item_id,
            store.encode(data.metadata.model_dump()),
            prior.get("added", now),
            now,
            revision,
            origin or ("手工录入" if item_id.startswith("ITEM-") else "PDF"),
        ),
    )
    db.execute("DELETE FROM shelf.members WHERE entry=?", (item_id,))
    db.executemany("INSERT INTO shelf.members VALUES(?,?)", [(item_id, f) for f in folders])
    return {"item_id": item_id, "revision": revision}


def _local(request: Request):
    require_local_json(request)
    if "authorization" in request.headers:
        raise HTTPException(400, "本机文库不接收密钥。")


def router(path: Path, importing):
    routes = APIRouter(prefix="/_library/catalog", include_in_schema=False)

    @routes.post("/index")
    def index(request: Request):
        _local(request)
        with _catalog(path) as db:
            return _index(db)

    @routes.post("/folder")
    def folder(body: Folder, request: Request):
        _local(request)
        fid = body.folder_id or uuid4().hex
        label = normalize("NFKC", body.name).casefold()
        with _catalog(path, write=True) as db:
            if body.folder_id:
                store.one(db, "SELECT id FROM shelf.folders WHERE id=?", fid)
            if db.execute(
                "SELECT 1 FROM shelf.folders WHERE normalized=? AND id<>?", (label, fid)
            ).fetchone():
                raise store.Conflict("已有同名分类。")
            db.execute(
                """INSERT INTO shelf.folders VALUES(?,?,?) ON CONFLICT(id)
                   DO UPDATE SET name=excluded.name,normalized=excluded.normalized""",
                (fid, body.name, label),
            )
            return {"folder_id": fid}

    @routes.post("/remove-folder")
    def remove_folder(body: FolderID, request: Request):
        _local(request)
        with _catalog(path, write=True) as db:
            db.execute("DELETE FROM shelf.folders WHERE id=?", (body.folder_id,))
            return {"removed": body.folder_id}

    @routes.post("/detail")
    def detail(body: Item, request: Request):
        _local(request)
        with _catalog(path) as db:
            result = _entry(db, body.item_id)
            result["collections"] = _folders(db)
            if body.item_id.startswith("PAPER-"):
                _paper_details(db, result)
            return result

    @routes.post("/save")
    def save(body: Save, request: Request):
        _local(request)
        with _catalog(path, write=True) as db:
            return _save(db, body)

    @routes.post("/pdf")
    def pdf(body: NewDocument, request: Request):
        _local(request)
        if len(body.body.splitlines()) > 1500:
            raise ValueError("正文段落过多，请分成多份文档。")
        with importing:
            raw = document_pdf(body.title, body.authors, body.body)
            paper, pages = parse_pdf(raw, body.title)
            paper.update(title=body.title, authors=body.authors)
            item_id = paper["paper_id"]
            with _catalog(path, write=True) as db:
                _, duplicate = store.insert_document(db, raw, paper, pages, [])
                if duplicate:
                    raise store.Conflict("相同 PDF 已在文库中。")
                fields = Metadata(title=body.title, authors=body.authors, kind="自建文档")
                return _save(
                    db,
                    Save(item_id=item_id, metadata=fields, folders=body.folders),
                    origin="自建 PDF",
                )

    return routes
