"""Local UI extension. A preview never mutates the paper or verifies a parameter."""

import json
import re
from pathlib import Path
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from . import (
    ai_client,
    ai_gateway,
    ai_outputs,
    disciplines,
    method_drafts,
    methods,
    reading,
    reproduction_analysis,
    review_docx,
    store,
)
from .ai_evidence import Selection, existing_keys, preview, source_lines, validated
from .ai_guide import MAX_INSTRUCTION, organize
from .local_request import require_local_json
from .units import value_key


class LocalRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    paper_id: str = Field(pattern=r"^PAPER-[0-9a-f]{24}$")


class SelectionRange(LocalRequest):
    start_page: int
    end_page: int


class Target(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    provider: str = Field(min_length=1, max_length=32)
    base_url: str = Field(default="", max_length=512)
    trusted_host: str = Field(default="", max_length=253)
    profile_id: str = Field(default="", pattern=r"^[0-9a-f]{32}$")


ModelName = Annotated[str, Field(pattern=ai_client.MODEL_ID)]


class Profile(Target):
    model: ModelName
    models: list[ModelName] = Field(default_factory=list, max_length=ai_client.MAX_MODELS)


class ClearProfiles(BaseModel):
    model_config = ConfigDict(extra="forbid")
    profile_id: str = Field(default="", pattern=r"^[0-9a-f]{32}$")


class Parse(SelectionRange, Target):
    model: ModelName
    consent: bool
    instruction: str = Field(default="", max_length=MAX_INSTRUCTION)
    discipline: str = Field(default="", max_length=32)
    purpose: Literal["extract", "prelab", "plot", "humanities", "science"] = "extract"


class ReproductionReview(SelectionRange, Target):
    model: ModelName
    consent: bool


class Guide(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    instruction: str = Field(max_length=MAX_INSTRUCTION)


class Save(LocalRequest):
    items: list[Selection] = Field(min_length=1, max_length=ai_client.MAX_ITEMS)


class Draft(LocalRequest):
    steps: list[methods.Step] = Field(min_length=1, max_length=ai_client.MAX_ITEMS)
    revision: str = Field(pattern=r"^(?:[0-9a-f]{64})?$")


def _read_paper(db, paper_id):
    pages = json.loads(store.one(db, "SELECT pages FROM papers WHERE id=?", paper_id))
    rows = db.execute("SELECT detail FROM parameters WHERE paper_id=?", (paper_id,))
    return pages, [json.loads(row[0]) for row in rows]


def _vault(request):
    vault = getattr(request.app.state, "ai_vault", None)
    if vault is None:
        raise HTTPException(403, "本机密钥仅供研迹桌面版使用。")
    return vault


def _credentials(body, request):
    if "x-api-key" in request.headers:
        raise ValueError("请只使用一种密钥来源。")
    provider = body.provider
    if provider == "custom":
        provider = ai_gateway.destination(body.base_url, body.trusted_host)
    elif provider not in ai_client.PROVIDERS:
        raise ValueError("请选择已支持的服务商。")
    elif {"base_url", "trusted_host"} & body.model_fields_set:
        raise ValueError("官方接口使用固定地址。")
    credentials = request.headers.getlist("authorization")
    if body.profile_id and not credentials:
        key = _vault(request).resolve(body.profile_id, body.provider, body.base_url)
    elif (
        not body.profile_id
        and len(credentials) == 1
        and (match := re.fullmatch(r"Bearer ([!-~]{8,2048})", credentials[0]))
    ):
        key = match[1]
    else:
        raise ValueError("请使用有效的 API 密钥。")
    fields = [body.base_url, getattr(body, "model", ""), getattr(body, "instruction", "")]
    fields.extend(getattr(body, "models", []))
    if any(key.lower() in value.lower() for value in fields):
        raise ValueError("密钥只能填在 API 密钥栏，请检查输入。")
    return provider, key


def router(path: Path) -> APIRouter:
    routes = APIRouter(prefix="/_ai", include_in_schema=False)
    running = Lock()
    listing = Lock()

    @routes.get("/config")
    def config(request: Request):
        return {
            "desktop_vault": hasattr(request.app.state, "ai_vault"),
            "providers": [
                {"id": key, "name": spec.name, "host": spec.host, "model": spec.model}
                for key, spec in ai_client.PROVIDERS.items()
            ]
            + [{"id": "custom", "name": "第三方（OpenAI 兼容）", "host": "", "model": ""}],
            "gateways": [
                {
                    "name": name,
                    "url": "https://" + spec.host + spec.path.removesuffix("/chat/completions"),
                }
                for spec, name in ai_gateway.PRESETS.items()
            ],
            "prompts": ai_client.prompts(),
            "disciplines": disciplines.catalog(),
            "max_chars": ai_client.MAX_CHARS,
            "max_items": ai_client.MAX_ITEMS,
        }

    @routes.post("/profiles")
    def profiles(request: Request):
        require_local_json(request)
        return {"profiles": _vault(request).profiles()}

    @routes.post("/profiles/save")
    def save_profile(body: Profile, request: Request):
        require_local_json(request)
        vault = _vault(request)
        _, key = _credentials(body, request)
        return {
            "profiles": vault.save(
                provider=body.provider,
                base_url=body.base_url,
                model=body.model,
                models=list(dict.fromkeys(body.models)),
                key=key,
                previous_id=body.profile_id,
            )
        }

    @routes.post("/profiles/clear")
    def clear_profiles(body: ClearProfiles, request: Request):
        require_local_json(request)
        return {"profiles": _vault(request).clear(body.profile_id)}

    @routes.post("/models")
    def models(body: Target, request: Request):
        require_local_json(request)
        provider, key = _credentials(body, request)
        if not listing.acquire(blocking=False):
            raise HTTPException(409, "正在读取模型列表，请稍后刷新。")
        try:
            return {"models": ai_client.list_models(provider, key)}
        except ai_client.InferenceError as exc:
            raise HTTPException(502, str(exc)) from None
        finally:
            listing.release()

    @routes.post("/guide")
    def guide(body: Guide, request: Request):
        require_local_json(request)
        if "authorization" in request.headers:
            raise HTTPException(400, "本地整理无需密钥。")
        return organize(body.instruction)

    @routes.post("/source-charts")
    def source_charts(body: SelectionRange, request: Request):
        require_local_json(request)
        if "authorization" in request.headers:
            raise HTTPException(400, "本机原表绘图无需密钥。")
        with store.transaction(path) as db:
            pages, parameters = _read_paper(db, body.paper_id)
        source_lines(pages, body.start_page, body.end_page)
        return {
            **body.model_dump(),
            **ai_outputs.source_charts(pages, body.start_page, body.end_page, parameters),
        }

    @routes.post("/reproduction")
    def review_conditions(body: ReproductionReview, request: Request):
        require_local_json(request)
        if not body.consent:
            raise HTTPException(403, "请先确认接收方和选页内容。")
        provider, key = _credentials(body, request)
        with store.transaction(path) as db:
            pages = json.loads(store.one(db, "SELECT pages FROM papers WHERE id=?", body.paper_id))
        lines = source_lines(pages, body.start_page, body.end_page)
        if not running.acquire(blocking=False):
            raise HTTPException(409, "已有解析任务正在进行，请稍后再试。")
        try:
            result = ai_client.extract(
                provider,
                body.model,
                key,
                [[p, n, text] for (p, n), text in lines.items()],
                purpose="reproduction",
            )
        except ai_client.InferenceError as exc:
            raise HTTPException(502, str(exc)) from None
        finally:
            running.release()
        return reproduction_analysis.advice_preview(result, lines)

    @routes.post("/parse")
    def parse(body: Parse, request: Request):
        require_local_json(request)
        if not body.consent:
            raise HTTPException(403, "请先确认所选页和接收方。")
        provider, key = _credentials(body, request)

        # Rebuild the guide independently of the preview. The user controls
        # preferences, never the system role, paper scope or evidence checks.
        guide = organize(body.instruction)
        if guide["blocked"]:
            raise ValueError("请先修改提取要求，或清空后按默认规则解析。")
        options = {"preferences": guide["sections"]} if guide["sections"] else {}
        if body.purpose != "extract":
            options["purpose"] = body.purpose
        if body.discipline:
            disciplines.supplement(body.discipline, body.purpose)
            options["discipline"] = body.discipline
        with store.transaction(path) as db:
            pages, parameters = _read_paper(db, body.paper_id)
        lines = source_lines(pages, body.start_page, body.end_page)
        if not running.acquire(blocking=False):
            raise HTTPException(409, "已有解析任务正在进行，请稍后再试。")
        try:
            result = ai_client.extract(
                provider,
                body.model,
                key,
                [[p, n, text] for (p, n), text in lines.items()],
                **options,
            )
        except ai_client.InferenceError as exc:
            raise HTTPException(502, str(exc)) from None
        finally:
            running.release()
        if body.purpose in reading.PROFILES:
            content = reading.preview(pages, lines, result, body.purpose)
            for note in content["passages"]:
                note["highlights"] = {
                    part: marks
                    for part in ("quote", "before", "after")
                    if part in note and len(marks := methods.highlights(note[part])) > 1
                }
        elif body.purpose == "prelab":
            content = methods.preview(pages, body.start_page, body.end_page, result)
        else:
            content = preview(body.paper_id, pages, lines, parameters, result)
        response = {
            "paper_id": body.paper_id,
            "start_page": body.start_page,
            "end_page": body.end_page,
            **content,
        }
        if body.purpose == "plot":
            response["charts"] = ai_outputs.plot_options(pages, response["items"], parameters)
        elif body.purpose == "extract" and not guide["sections"]:
            # A discipline guides interpretation. Only user filters narrow the scope.
            others = ai_outputs.uncovered(
                response["items"], parameters, body.start_page, body.end_page
            )
            if others:
                response["other_count"] = len(others)
                response["other_readings"] = others[: ai_client.MAX_ITEMS]
        if result.get("usage"):
            response["usage"] = result["usage"]
        return response

    def draft_sources(body, request):
        require_local_json(request)
        if "authorization" in request.headers:
            raise HTTPException(400, "本地操作表无需密钥。")
        with store.transaction(path) as db:
            paper = json.loads(store.one(db, "SELECT paper FROM papers WHERE id=?", body.paper_id))
            pages = json.loads(store.one(db, "SELECT pages FROM papers WHERE id=?", body.paper_id))
        return paper, pages

    @routes.post("/methods/read")
    def read_draft(body: LocalRequest, request: Request):
        _, pages = draft_sources(body, request)
        return method_drafts.read(path, body.paper_id, pages)

    @routes.post("/methods/save")
    def save_draft(body: Draft, request: Request):
        _, pages = draft_sources(body, request)
        return method_drafts.save(path, body.paper_id, pages, body.steps, body.revision)

    @routes.post("/prelab")
    def prelab(body: LocalRequest, request: Request):
        paper, pages = draft_sources(body, request)
        draft = method_drafts.read(path, body.paper_id, pages)
        if not draft["steps"]:
            raise ValueError("请先生成操作表。")
        return Response(
            review_docx.method_document(paper, draft["steps"]),
            media_type=review_docx.MIME + ".document",
            headers={"Content-Disposition": 'attachment; filename="Paper2Lab-prelab.docx"'},
        )

    @routes.post("/save")
    def save(body: Save, request: Request):
        require_local_json(request)
        if "authorization" in request.headers:
            raise ValueError("加入待核验时不需要密钥。")
        added = 0
        with store.transaction(path, write=True) as db:
            pages, parameters = _read_paper(db, body.paper_id)
            known = existing_keys(parameters)
            for item in body.items:
                data = validated(body.paper_id, pages, item)
                key = (item.page, item.quote, value_key(item.value_text), item.unit)
                if key not in known:
                    store.save_parameter(db, body.paper_id, data)
                    known.add(key)
                    added += 1
        return {"paper_id": body.paper_id, "added": added, "skipped": len(body.items) - added}

    return routes
