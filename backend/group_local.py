"""Private same-origin UI for lab groups. It never accepts model credentials or contacts a vendor."""

import json
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import Field, ValidationError
from starlette.background import BackgroundTask

from . import group_example, group_handover, group_package, store
from . import group_library as lab
from .local_request import require_local_json
from .reader import page_anchors


class Search(lab.Fields):
    text: str = Field(default="", max_length=100)
    mode: Literal["all", "pending", "caution", "experience", "failure", "unresolved"] = "all"


class Ref(lab.Fields):
    id: lab.Id


class Version(Ref):
    revision: int = Field(ge=1)


class Save(lab.Fields):
    project: lab.Project
    revision: int = Field(ge=0)


class Export(Version):
    include_pdf: bool = False
    may_share: bool = False


class Archive(Version):
    archived: bool


class Passage(lab.Fields):
    paper_id: lab.PaperId
    page: int = Field(ge=1, le=lab.MAX_PAGES)
    excerpt: str = Field(min_length=1, max_length=lab.MAX_QUOTE)


def local(request: Request):
    if request.headers.getlist("origin") != [str(request.base_url).rstrip("/")]:
        raise HTTPException(403, "请从本机工作台打开课题组。")
    if "authorization" in request.headers:
        raise HTTPException(400, "课题交接不需要 API 密钥。")
    if request.url.path not in {"/_groups/preview", "/_groups/import"}:
        require_local_json(request)


def package_response(stream):
    return StreamingResponse(
        group_package.chunks(stream),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="Paper2Lab-handover.zip"'},
        background=BackgroundTask(stream.close),
    )


def router(path: Path, importing: Lock):
    routes = APIRouter(prefix="/_groups", include_in_schema=False, dependencies=[Depends(local)])

    @contextmanager
    def operation():
        try:
            yield
        except ValidationError:
            raise ValueError("请检查课题、原文页码和交接记录。") from None
        except OSError:
            raise ValueError("本机课题文件读写失败，请检查磁盘空间和权限。") from None

    @routes.post("/list")
    def projects():
        with operation(), lab.session(path) as db:
            return lab.catalog(db)

    @routes.post("/search")
    def search(body: Search):
        with operation(), lab.session(path) as db:
            return lab.search(db, body.text, body.mode)

    @routes.post("/read")
    def detail(body: Ref):
        with operation(), lab.session(path) as db:
            return lab.detail(db, body.id)

    @routes.post("/save")
    def save(body: Save):
        with operation(), lab.session(path, write=True) as db:
            return lab.save(db, body.project, body.revision)

    @routes.post("/graduate")
    def graduate(body: group_handover.Handover):
        with operation(), lab.session(path, write=True) as db:
            return group_handover.graduate(db, body)

    @routes.post("/archive")
    def archive(body: Archive):
        with operation(), lab.session(path, write=True) as db:
            lab.read(db, body.id, body.revision)
            db.execute(
                "UPDATE lab.projects SET archived=?,revision=revision+1,updated=? WHERE id=?",
                (body.archived, store.timestamp(), body.id),
            )
            return lab.detail(db, body.id)

    @routes.post("/locate")
    def locate(body: Passage):
        with store.transaction(path) as db:
            pages = json.loads(store.one(db, "SELECT pages FROM papers WHERE id=?", body.paper_id))
            if body.page > len(pages) or body.excerpt not in pages[body.page - 1]:
                raise ValueError("指定页未找到原句。")
            data = store.one(db, "SELECT pdf FROM papers WHERE id=?", body.paper_id)
        item = {
            "parameter_id": "passage",
            "value_text": "",
            "unit": "",
            "verification_status": "pending_review",
            "evidence": [{"page": body.page, "quote": body.excerpt, "location": "研读摘录"}],
        }
        return page_anchors(data, body.page, [item])

    @routes.post("/report")
    def report(body: Version):
        with operation(), lab.session(path) as db:
            doc, _ = lab.read(db, body.id, body.revision)
            return Response(group_package.report(doc), media_type="text/plain")

    @routes.post("/export")
    def export(body: Export):
        if body.include_pdf and not body.may_share:
            raise HTTPException(403, "附带 PDF 前请确认拥有分享权限。")
        with operation(), importing, lab.session(path) as db:
            doc, _ = lab.read(db, body.id, body.revision)
            return package_response(group_package.export(db, doc, body.include_pdf))

    @routes.post("/example")
    def example():
        with operation(), importing:
            return package_response(group_example.example())

    @routes.post("/preview")
    def preview(file: UploadFile):
        with operation(), importing:
            return group_package.preview(path, file.file)

    @routes.post("/import")
    def receive(file: UploadFile, digest: str = Form(pattern=r"^[0-9a-f]{64}$")):
        with operation(), importing:
            return group_package.receive(path, file.file, digest)

    return routes
