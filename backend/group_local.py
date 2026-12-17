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

from . import (
    group_example,
    group_handover,
    group_package,
    group_results,
    reproduction_report,
    store,
)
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
    result_ids: list[lab.Digest] = Field(default_factory=list, max_length=lab.MAX_RESULTS)
    confirm_results: bool = False


class ResultRef(Version):
    result_id: lab.Digest


class RemoveResult(ResultRef):
    confirmed: bool = False


class ResultFile(ResultRef):
    format: Literal["csv", "pdf", "docx"]
    plot_id: lab.PlotId | Literal[""] = ""


class Archive(Version):
    archived: bool


class Passage(lab.Fields):
    paper_id: lab.PaperId
    page: int = Field(ge=1, le=lab.MAX_PAGES)
    excerpt: str = Field(min_length=1, max_length=lab.MAX_QUOTE)


def local(request: Request):
    if request.headers.getlist("origin") != [str(request.base_url).rstrip("/")]:
        raise HTTPException(403, "请从本机工作台打开课题组。")
    if "authorization" in request.headers or "x-api-key" in request.headers:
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

    @routes.post("/results/choices")
    def result_choices(body: Version):
        with operation(), lab.session(path) as db:
            doc, info = lab.read(db, body.id, body.revision)
            if info["archived"]:
                raise store.Conflict("请先恢复已归档的课题。")
            return group_results.choices(db, path, doc)

    @routes.post("/results/preview")
    def result_preview(body: group_results.Selection):
        with operation(), lab.session(path) as db:
            doc, info = lab.read(db, body.id, body.revision)
            if info["archived"]:
                raise store.Conflict("请先恢复已归档的课题。")
            result, _, summary = group_results.build(db, path, doc, body)
            return {"summary": summary, "result": result}

    @routes.post("/results/add")
    def add_result(body: group_results.Confirm):
        if not body.confirmed:
            raise HTTPException(403, "请预览并确认要加入课题的内容。")
        with operation(), lab.session(path, write=True) as db:
            return group_results.add(db, path, body)

    def selected(body):
        with operation(), lab.session(path) as db:
            doc, _ = lab.read(db, body.id, body.revision)
            ref = group_results.find(doc, body.result_id)
            source = doc.sources[ref.paper_id]
            result = group_results.decode(group_results.payload(db, ref), ref, source)
            return ref, result, source.title

    @routes.post("/results/read")
    def read_result(body: ResultRef):
        ref, result, _ = selected(body)
        return {"summary": ref, "result": result}

    @routes.post("/results/remove")
    def remove_result(body: RemoveResult):
        if not body.confirmed:
            raise HTTPException(403, "移除前请确认选中的实验成果。")
        with operation(), lab.session(path, write=True) as db:
            return group_results.remove(db, body)

    @routes.post("/results/file")
    def result_file(body: ResultFile):
        ref, result, title = selected(body)
        name = "Paper2Lab-" + ref.id[:12]
        if body.format == "csv":
            plot = next((p for p in result.plots if p.plot_id == body.plot_id), None)
            if not plot:
                raise ValueError("请从本份成果选择要导出的图表。")
            data, mime = plot.csv_bytes(result.origin), "text/csv"
            name += "-" + plot.plot_id
        else:
            if body.plot_id:
                raise ValueError("仅导出 CSV 时需要指定图表。")
            data, mime = reproduction_report.export(
                group_results.sections(result, title), ref.paper_id, body.format
            )
        return Response(
            data,
            media_type=mime,
            headers={"Content-Disposition": f'attachment; filename="{name}.{body.format}"'},
        )

    @routes.post("/export")
    def export(body: Export):
        if body.include_pdf and not body.may_share:
            raise HTTPException(403, "附带 PDF 前请确认拥有分享权限。")
        if body.result_ids and not body.confirm_results:
            raise HTTPException(403, "请单独确认允许交接所选成果。")
        with operation(), importing, lab.session(path) as db:
            doc, _ = lab.read(db, body.id, body.revision)
            outgoing = group_results.for_export(doc, body.result_ids)
            return package_response(group_package.export(db, outgoing, body.include_pdf))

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
