"""Single-user, same-origin Paper2Lab API."""

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal

from fastapi import FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import (
    ai_local,
    catalog,
    charts,
    experiment_tools,
    group_local,
    group_package,
    inquiry_local,
    library_catalog,
    method_drafts,
    openalex,
    pmc,
    reproduction,
    sources,
    store,
)
from .demo import DEMO_CSV
from .literature import MAX_PDF_BYTES, page_png
from .local_request import require_local_json
from .measurements import MAX_CSV_BYTES, export_csv, parse_csv
from .online_http import OnlineError
from .reader import page_anchors
from .review_docx import MIME as WORD_MIME
from .review_docx import docx_bytes
from .review_pdf import pdf_bytes

ROOT = Path(__file__).resolve().parents[1]
Name = Annotated[str, Field(min_length=1, max_length=200)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Search(Input):
    query: str = Field(min_length=1, max_length=240)
    source: sources.Source = "all"


class ImportPMC(Input):
    pmcid: str = Field(pattern=f"^{catalog.PMCID}$")


class ImportOpenAlex(Input):
    openalex_id: str = Field(pattern=f"^{openalex.WORK}$")


class ImportArxiv(Input):
    arxiv_id: str = Field(pattern=f"^{sources.ARXIV_ID}$")


class OriginOptions(Input):
    mode: Literal["line", "line-scatter", "scatter"] = "line-scatter"
    grid: bool = True


class ManualEvidence(Input):
    display_name: Name
    value_text: Name
    unit: str = Field(default="", max_length=50)
    page: int
    quote: str = Field(min_length=1, max_length=2000)


class Review(Input):
    verification_status: Literal["verified", "pending_review", "rejected"]


class Experiment(Input):
    paper_id: Name
    target_figure: Name
    source_page: int
    parameters: list[Name] = Field(min_length=1, max_length=200)
    changes_from_paper: list[Annotated[str, Field(max_length=1000)]] = Field(
        default_factory=list, max_length=100
    )
    notes: str = Field(default="", max_length=4000)
    data_origin: Literal["simulated", "public", "real"]


def read_file(file: UploadFile, limit: int) -> bytes:
    if file.size is not None and file.size > limit:
        raise HTTPException(413, f"文件超过 {limit // 1024**2} MiB 限制。")
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"文件超过 {limit // 1024**2} MiB 限制。")
    return data


def download(data: bytes, filename: str) -> Response:
    return Response(
        data,
        media_type="application/pdf" if filename.endswith(".pdf") else "text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def create_app(database: Path | None = None) -> FastAPI:
    path = database or Path(os.environ.get("PAPER2LAB_DB", ROOT / "storage/paper2lab.sqlite3"))

    @asynccontextmanager
    async def lifespan(_app):
        store.initialize(path)
        library_catalog.initialize(path)
        yield

    app = FastAPI(
        title="Paper2Lab", version="0.1.0", lifespan=lifespan, docs_url=None, redoc_url=None
    )
    importing = Lock()
    searching = Lock()
    downloading = Lock()
    recognizing = Lock()
    exporting = Lock()
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            if origin and origin != str(request.base_url).rstrip("/"):
                return JSONResponse(
                    {"detail": "仅允许同源操作。"}, 403, headers={"Cache-Control": "no-store"}
                )
            length = request.headers.get("content-length")
            # Allow room for the multipart envelope. Also check each file when reading it.
            limit = {
                "/api/papers": MAX_PDF_BYTES,
                "/_groups/preview": group_package.MAX_PACKAGE,
                "/_groups/import": group_package.MAX_PACKAGE,
                "/_groups/save": group_package.MAX_INDEX,
                "/_measurements/photo": experiment_tools.MAX_PHOTO_BYTES,
            }.get(request.url.path, MAX_CSV_BYTES)
            if length and int(length) > limit + 65536:
                return JSONResponse(
                    {"detail": "请求内容过大。"}, 413, headers={"Cache-Control": "no-store"}
                )
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
        if request.url.path.startswith(
            (
                "/api/",
                "/_ai/",
                "/_groups/",
                "/_library/",
                "/_charts/",
                "/_measurements/",
                "/_reviews/",
            )
        ):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        if request.url.path.startswith("/_reviews/reproduction/"):
            return JSONResponse({"detail": "请检查文献、记录、页码、字段长度或引用格式。"}, 422)
        if request.url.path.startswith("/_groups/"):
            return JSONResponse({"detail": "请检查课题、文件和交接记录的格式。"}, 422)
        if request.url.path.startswith("/_ai/"):
            return JSONResponse({"detail": "请检查模型、页码和参数格式。"}, 422)
        if request.url.path.startswith("/_library/catalog/"):
            first = exc.errors()[0]
            if first["loc"][-1] == "url":
                return JSONResponse({"detail": "请检查网址，请勿附带用户名或密码。"}, 422)
            return JSONResponse({"detail": "请检查题名、作者、年份、字段长度或分类。"}, 422)
        if request.url.path.startswith("/_library/"):
            return JSONResponse(
                {"detail": "请检查搜索词、来源或文献编号（PMC、OpenAlex、arXiv）。"}, 422
            )
        field = exc.errors()[0]["loc"][-1]
        return JSONResponse({"detail": f"请检查必填项、类型和取值范围（{field}）。"}, 422)

    @app.exception_handler(store.NotFound)
    @app.exception_handler(store.Conflict)
    @app.exception_handler(ValueError)
    async def domain_error(_, exc):
        code = (
            404
            if isinstance(exc, store.NotFound)
            else 409
            if isinstance(exc, store.Conflict)
            else 422
        )
        return JSONResponse({"detail": str(exc)}, code)

    @app.exception_handler(OnlineError)
    async def online_error(_, exc):
        return JSONResponse({"detail": str(exc)}, 502)

    def library_request(request: Request):
        require_local_json(request)
        if "authorization" in request.headers:
            raise HTTPException(400, "联网找论文不需要 API 密钥。")

    @app.post("/_library/search", include_in_schema=False)
    def search(body: Search, request: Request):
        library_request(request)
        if not searching.acquire(blocking=False):
            raise HTTPException(409, "上次检索仍在进行，请稍后重试。")
        try:
            return sources.search(body.query, body.source)
        finally:
            searching.release()

    @app.post("/_library/import", include_in_schema=False)
    def import_online(body: ImportPMC | ImportOpenAlex | ImportArxiv, request: Request):
        library_request(request)
        if not downloading.acquire(blocking=False):
            raise HTTPException(409, "已有下载正在进行，请稍后重试。")
        try:
            if not isinstance(body, ImportPMC):
                item = (
                    openalex.by_id(body.openalex_id)
                    if isinstance(body, ImportOpenAlex)
                    else sources.arxiv_by_id(body.arxiv_id)
                )
                paper, existing = store.import_document(
                    path,
                    item.fetch(),
                    item.identifier,
                    title=item.entry.title,
                    authors=item.entry.authors,
                    year=int(item.entry.year) if item.entry.year else None,
                    check_front_page=item.verify,
                    on_insert=library_catalog.import_source(
                        path,
                        item.source,
                        identifier=item.identifier,
                        version=item.version,
                        license_name=item.license,
                        url=item.link,
                        doi=item.entry.doi,
                        journal=item.entry.journal,
                    ),
                )
                return {
                    "paper": paper,
                    "already_present": existing,
                    item.source.lower() + "_id": item.identifier,
                    "version": item.version,
                    "license": item.license,
                }
            doc = pmc.download(body.pmcid)
            paper, existing = store.import_document(
                path,
                doc.pdf,
                body.pmcid,
                title=doc.title,
                authors=doc.authors,
                year=doc.year,
                on_insert=library_catalog.import_source(
                    path,
                    "PMC",
                    identifier=body.pmcid,
                    version=str(doc.version),
                    license_name=doc.license,
                    url=f"https://pmc.ncbi.nlm.nih.gov/articles/{body.pmcid}/",
                    doi=doc.doi,
                    journal=doc.journal,
                ),
            )
            return {
                "paper": paper,
                "already_present": existing,
                "pmcid": body.pmcid,
                "version": doc.version,
                "license": doc.license,
            }
        finally:
            downloading.release()

    @app.get("/api/papers")
    def list_papers():
        with store.transaction(path) as db:
            return [
                json.loads(row[0])
                for row in db.execute("SELECT paper FROM papers ORDER BY rowid DESC")
            ]

    @app.post("/api/papers")
    def import_paper(file: UploadFile):
        name = Path((file.filename or "").replace("\\", "/")).stem
        # Serialize before reading spooled uploads so multiple large PDF copies
        # do not occupy memory at the same time during parsing and SQLite insertion.
        with importing:
            paper, _ = store.import_document(
                path,
                read_file(file, MAX_PDF_BYTES),
                name,
                on_insert=library_catalog.import_source(path, "本机 PDF"),
            )
            return paper

    @app.get("/api/papers/{paper_id}")
    def detail(paper_id: str):
        with store.transaction(path) as db:
            return store.paper_detail(db, paper_id)

    def get_pdf(paper_id: str) -> bytes:
        with store.transaction(path) as db:
            return store.one(db, "SELECT pdf FROM papers WHERE id=?", paper_id)

    @app.get("/api/papers/{paper_id}/pdf")
    def paper_file(paper_id: str):
        return download(get_pdf(paper_id), f"{paper_id}.pdf")

    @app.get("/api/papers/{paper_id}/pages/{number}.png")
    def page_image(paper_id: str, number: int):
        return Response(page_png(get_pdf(paper_id), number), media_type="image/png")

    @app.post("/api/papers/{paper_id}/parameters")
    def add_evidence(paper_id: str, body: ManualEvidence):
        with store.transaction(path, write=True) as db:
            return store.add_parameter(db, paper_id, body.model_dump())

    @app.patch("/api/parameters/{parameter_id}")
    def review(parameter_id: str, body: Review):
        with store.transaction(path, write=True) as db:
            return store.review(db, parameter_id, body.verification_status)

    @app.get("/_reviews/{paper_id}/pages/{number}.json", include_in_schema=False)
    def reader_page(paper_id: str, number: int, request: Request):
        if request.headers.get("sec-fetch-site") not in (None, "same-origin"):
            raise HTTPException(403, "请从本机工作台查看原文。")
        with store.transaction(path) as db:
            _, parameters = store.report_source(db, paper_id)
            data = store.one(db, "SELECT pdf FROM papers WHERE id=?", paper_id)
            pages = json.loads(store.one(db, "SELECT pages FROM papers WHERE id=?", paper_id))
        parameters.extend(method_drafts.evidence(path, paper_id, pages, number))
        return page_anchors(data, number, parameters)

    @app.get("/_reviews/{paper_id}/review.{extension}", include_in_schema=False)
    def export_review(paper_id: str, extension: Literal["pdf", "docx"], request: Request):
        if request.headers.get("sec-fetch-site") not in (None, "none", "same-origin"):
            raise HTTPException(403, "请从本机工作台导出报告。")
        with store.transaction(path) as db:
            paper, parameters = store.report_source(db, paper_id)
        filename = f"{paper['paper_id']}-review.{extension}"
        if extension == "pdf":
            return download(pdf_bytes(paper, parameters), filename)
        return Response(
            docx_bytes(paper, parameters),
            media_type=WORD_MIME + ".document",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.post("/api/runs")
    def create_run(body: Experiment):
        with store.transaction(path, write=True) as db:
            return store.create_run(db, body.model_dump())

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        with store.transaction(path) as db:
            return json.loads(store.one(db, "SELECT detail FROM runs WHERE id=?", run_id))

    @app.get("/api/demo.csv")
    def demo_csv():
        return download(DEMO_CSV.read_bytes(), DEMO_CSV.name)

    @app.post("/api/csv/preview")
    def preview(file: UploadFile):
        return parse_csv(read_file(file, MAX_CSV_BYTES)).preview()

    @app.post("/api/runs/{run_id}/plots")
    def plot(run_id: str, file: UploadFile, x: Annotated[str, Form()], y: Annotated[str, Form()]):
        raw = read_file(file, MAX_CSV_BYTES)
        table = parse_csv(raw)
        with store.transaction(path, write=True) as db:
            return store.create_plot(db, run_id, raw, table, x, y)

    @app.exception_handler(experiment_tools.ToolError)
    async def tool_error(_, exc):
        return JSONResponse({"detail": str(exc)}, 503)

    @app.post("/_measurements/photo", include_in_schema=False)
    def photo(request: Request, file: list[UploadFile]):
        if request.headers.getlist("origin") != [str(request.base_url).rstrip("/")]:
            raise HTTPException(403, "请从本机工作台识别照片。")
        if "authorization" in request.headers:
            raise HTTPException(400, "本机识别无需密钥。")
        if len(file) != 1:
            raise HTTPException(422, "请每次只选择一张照片。")
        if not recognizing.acquire(blocking=False):
            raise HTTPException(409, "上一张照片仍在识别，请稍后再试。")
        try:
            return experiment_tools.recognize(read_file(file[0], experiment_tools.MAX_PHOTO_BYTES))
        finally:
            recognizing.release()

    @app.post("/_charts/{plot_id}/origin", include_in_schema=False)
    def origin_project(plot_id: str, options: OriginOptions, request: Request):
        require_local_json(request)
        if "authorization" in request.headers:
            raise HTTPException(400, "本机导出无需密钥。")
        if not exporting.acquire(blocking=False):
            raise HTTPException(409, "正在生成 Origin 工程，请稍后再试。")
        try:
            plot = get_plot(plot_id)
            data = experiment_tools.project(plot, options.mode, options.grid)
            name = f"{plot['plot_id']}_{plot['data_origin']}.opju"
            return Response(
                data,
                media_type="application/octet-stream",
                headers={"Content-Disposition": f'attachment; filename="{name}"'},
            )
        finally:
            exporting.release()

    @app.post("/_charts/{run_id}", include_in_schema=False)
    def chart(
        run_id: str,
        request: Request,
        file: UploadFile,
        config: Annotated[str, Form(max_length=16384)],
    ):
        if request.headers.getlist("origin") != [str(request.base_url).rstrip("/")]:
            raise HTTPException(403, "请从本机工作台创建图表。")
        spec = charts.Chart.parse(config)
        raw = read_file(file, MAX_CSV_BYTES)
        table = parse_csv(raw)
        with store.transaction(path, write=True) as db:
            return store.create_chart(db, run_id, raw, table, spec)

    @app.get("/api/runs/{run_id}/data.csv")
    def raw_data(run_id: str):
        with store.transaction(path) as db:
            data = store.one(db, "SELECT csv FROM runs WHERE id=?", run_id)
            if data is None:
                raise store.NotFound("记录尚未绑定 CSV。")
            origin = json.loads(store.one(db, "SELECT detail FROM runs WHERE id=?", run_id))[
                "data_origin"
            ]
            return download(data, f"{run_id}-{origin}.csv")

    @app.get("/api/plots/{plot_id}")
    def get_plot(plot_id: str):
        with store.transaction(path) as db:
            return json.loads(store.one(db, "SELECT detail FROM plots WHERE id=?", plot_id))

    @app.get("/api/plots/{plot_id}/export.csv")
    def export(plot_id: str):
        item = get_plot(plot_id)
        return download(export_csv(item), f"{plot_id}-{item['data_origin']}.csv")

    app.include_router(ai_local.router(path))
    app.include_router(library_catalog.router(path, importing))
    app.include_router(reproduction.router(path))
    app.include_router(group_local.router(path, importing))
    app.include_router(inquiry_local.router(path))
    app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
    return app


app = create_app()
