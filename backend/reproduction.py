"""One local planning draft per paper and one independent dossier per saved run."""

import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field, ValidationError, field_validator

from . import method_drafts, store
from . import reproduction_analysis as analysis
from . import reproduction_report as report
from .local_request import require_local_json
from .measurements import parse_csv
from .reproduction_analysis import Advice, Strict

Parameter = Annotated[str, Field(pattern=r"^PARAM-[0-9a-f]{16}$")]
Short = Annotated[str, Field(max_length=500)]
Series = Annotated[str, Field(pattern=r"^PLOT-[0-9a-f]{16}/[1-8]$")]
Key = Annotated[str, Field(pattern=r"^[0-9a-f]{20}$")]
_lock = Lock()


class Scope(Strict):
    paper_id: str = Field(pattern=r"^PAPER-[0-9a-f]{24}$")
    run_id: str = Field(default="", pattern=r"^(?:EXP-[0-9a-f]{16})?$")


class Draft(Strict):
    target: str = Field(default="", max_length=200)
    page: int = Field(default=1, ge=1, le=100)
    selected: list[Parameter] = Field(default_factory=list, max_length=200)
    objective: Short = ""
    apparatus: Short = ""
    control: Short = ""
    repeats: Short = ""
    criterion: Short = ""
    required: str = Field(default="", max_length=800)
    decisions: dict[Key, Short] = Field(default_factory=dict, max_length=500)
    planned: dict[Parameter, Short] = Field(default_factory=dict, max_length=200)
    actual: dict[Parameter, Short] = Field(default_factory=dict, max_length=200)
    advice: list[Advice] = Field(default_factory=list, max_length=24)
    extra: str = Field(default="", max_length=2000)
    pair: list[Series] = Field(default_factory=list, max_length=2)
    comparison: str = Field(default="", max_length=2000)
    limitations: str = Field(default="", max_length=2000)
    conclusion: str = Field(default="", max_length=2000)
    include_notes: bool = False
    include_methods: bool = True

    @field_validator("required")
    @classmethod
    def terms(cls, value):
        if len(value.splitlines()) > 20 or any(len(t) > 64 for t in value.splitlines()):
            raise ValueError("最多 20 个自查词，每行 64 字以内。")
        return value


class Work(Scope):
    draft: Draft
    revision: str = Field(pattern=r"^(?:[a-f0-9]{64})?$")


class Export(Work):
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


def _file(path, scope):
    return path.with_name(path.name + ".reproduction") / (
        scope.paper_id + "-" + (scope.run_id or "plan") + ".json"
    )


def _load(file):
    try:
        if not file.exists():
            return None, ""
        data = file.read_bytes()
        return Draft.model_validate_json(data), hashlib.sha256(data).hexdigest()
    except (OSError, ValidationError):
        raise ValueError("复现草稿无法读取，请保留原文件并检查备份。") from None


def saved_draft(path: Path, scope: Scope) -> Draft | None:
    """Read an explicitly selected draft without creating or auto-filling a plan."""
    return _load(_file(path, scope))[0]


def has_draft(path: Path, scope: Scope) -> bool:
    return _file(path, scope).is_file()


def _persist(file, draft, revision):
    with _lock:
        if _load(file)[1] != revision:
            raise store.Conflict("另一窗口修改了复现草稿。请先保留输入，重新打开后核对。")
        temp = None
        try:
            data = draft.model_dump_json().encode()
            file.parent.mkdir(exist_ok=True)
            with NamedTemporaryFile(dir=file.parent, delete=False) as f:
                temp = Path(f.name)
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, file)
            return hashlib.sha256(data).hexdigest()
        except OSError:
            raise ValueError("保存复现草稿失败，请检查本机空间和写入权限。") from None
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)


def _plan(draft, selected, steps, gaps, run):
    tasks = []

    def task(phase, title, text, refs=None):
        tasks.append({"phase": phase, "title": title, "text": text, "refs": refs or []})

    task(
        "准备",
        "锁定目标",
        draft.objective
        or f"核查第 {draft.page} 页的{draft.target or '目标图表（待填写）'}，确认样本、坐标轴、单位与对照组。",
    )
    task(
        "准备",
        "记录仪器与配置",
        draft.apparatus or "补齐设备型号、量程、校准依据及环境条件，区分标称值与实际读数。",
    )
    for p in selected:
        pid = p["parameter_id"]
        original = p["value_text"] + " " + p["unit"]
        actual = draft.actual.get(pid, "")
        detail = "论文取值 " + original.strip()
        if draft.planned.get(pid):
            detail += "。计划取值 " + draft.planned[pid]
        if actual:
            detail += ("。实际记录 " if run else "。计划取值 ") + actual
            m = re.fullmatch(
                r"([+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([^\s\d.]\S*)", actual
            )
            value = analysis.scalar(m[1], m[2]) if m else None
            source = analysis.numeric(p)
            if source and value and source[0] == value[0]:
                detail += (
                    "。换算后数值相同，仍需核对条件。"
                    if source == value
                    else "。取值有差异，请说明改动及影响。"
                )
            else:
                detail += "。不能直接换算，请核对单位、范围或条件。"
        else:
            detail += (
                "。实际取值未登记，请补充取值和单位。"
                if run
                else "。请写明计划取值和单位，不能默认与论文相同。"
            )
        task(
            "条件",
            p["display_name"] + " · " + pid,
            detail,
            [analysis.evidence(e) for e in p["evidence"]],
        )
    task(
        "对照",
        "确定对照与固定条件",
        draft.control or "写明对照组、变化量和保持不变的条件。若无法控制，请记录偏差。",
    )
    for i, row in enumerate(steps, 1):
        src = row["sources"][0]
        task(
            "方法",
            f"原文步骤 {i} · " + ("已核对原文" if row["checked"] else "待核对原文"),
            row["title"],
            [{"page": src["page"], "quote": src["quote"], "role": "操作表"}],
        )
    for item in draft.advice:
        if item.kind == "method":
            task(
                "方法",
                "AI 选取的操作原句 · 待核对",
                item.question,
                analysis.grounded(item, gaps["lines"]),
            )
    if not steps and not any(a.kind == "method" for a in draft.advice):
        task(
            "方法",
            "补充过程依据",
            "尚未引用操作表。请回查方法页，确认步骤顺序和各步条件后再记录执行过程。",
        )
    if draft.extra:
        task("方法", "研究者补充", draft.extra)
    task(
        "记录",
        "取样与重复",
        draft.repeats or "确定取样间隔、重复次数、原始数据列和异常处理规则，保留每次原始记录。",
    )
    task(
        "分析",
        "判断标准",
        draft.criterion
        or "确定比较对象、指标、单位和允许偏差。缺少判据时只描述结果，不判定复现成功。",
    )
    for finding in gaps["findings"]:
        if finding["kind"] not in ("difference", "scope", "unit"):
            continue
        related = [r for r in finding["refs"] if r.get("parameter_id") in draft.selected]
        if related:
            task("复核", finding["title"], finding["decision"] or finding["detail"], related)
    if draft.advice:
        for item in draft.advice:
            if item.kind not in ("scope", "ambiguity", "gap", "method"):
                task(
                    "复核",
                    "AI 建议 · " + analysis.KINDS[item.kind],
                    item.question,
                    analysis.grounded(item, gaps["lines"]),
                )
    if gaps["open"]:
        task(
            "复核",
            "回查未说明的条件",
            f"尚有 {gaps['open']} 项没有处理说明。按条件分析中的原句核对，无法确认的项目保留为限制。",
        )
    return tasks


def _context(path, scope):
    with store.transaction(path) as db:
        paper, params = store.report_source(db, scope.paper_id)
        pages = json.loads(store.one(db, "SELECT pages FROM papers WHERE id=?", scope.paper_id))
        data = None
        run = None
        plots = []
        if scope.run_id:
            run = json.loads(store.one(db, "SELECT detail FROM runs WHERE id=?", scope.run_id))
            if run["paper_id"] != scope.paper_id:
                raise ValueError("实验记录与当前文献不一致。")
            raw = store.one(db, "SELECT csv FROM runs WHERE id=?", scope.run_id)
            if raw is not None:
                table = parse_csv(raw)
                data = {
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "rows": len(table.rows),
                    "columns": table.columns,
                }
            plots = [
                json.loads(row[0])
                for row in db.execute(
                    "SELECT detail FROM plots WHERE run_id=? ORDER BY rowid", (scope.run_id,)
                )
            ]
    return paper, params, pages, run, data, plots


def build(path, scope, *, save=False):
    paper, params, pages, run, data, plots = _context(path, scope)
    file = _file(path, scope)
    saved, revision = _load(file)
    supplied = isinstance(scope, Work)
    if supplied and revision != scope.revision:
        raise store.Conflict("另一窗口修改了复现草稿。请先保留输入，重新打开后核对。")
    verified = {p["parameter_id"]: p for p in params if p["verification_status"] == "verified"}
    warning = ""
    if supplied:
        draft = scope.draft
    elif saved:
        draft = saved
        if set(draft.selected) - verified.keys():
            draft.selected = [pid for pid in draft.selected if pid in verified]
            draft.actual = {pid: v for pid, v in draft.actual.items() if pid in draft.selected}
            warning = "部分参数的核验状态已变，已从本次方案排除，请重新核对。"
    elif run:
        draft = Draft(
            target=run["target_figure"], page=run["source_page"], selected=run["parameters"]
        )
    else:
        sample = paper["is_demo"] and len(pages) >= 2 and "Figure 1" in pages[1]
        draft = Draft(
            page=2 if sample else 1,
            target="Figure 1" if sample else "",
            selected=list(verified)[:200],
        )
    if run and (draft.target, draft.page, draft.selected) != (
        run["target_figure"],
        run["source_page"],
        run["parameters"],
    ):
        raise store.Conflict("记录的目标、页码与参数必须沿用建档时的内容。")
    if draft.page > len(pages):
        raise ValueError("目标页超出论文范围。")
    if (
        len(set(draft.selected)) != len(draft.selected)
        or not set(draft.selected) <= verified.keys()
    ):
        raise ValueError("只能引用当前文献中已核验且不重复的参数。")
    if (draft.planned and not run) or not (draft.actual.keys() | draft.planned.keys()) <= set(
        draft.selected
    ):
        raise ValueError("补充取值必须对应选用的核验参数。")
    selected = [verified[pid] for pid in draft.selected]
    steps = []
    if draft.include_methods:
        try:
            steps = method_drafts.read(path, scope.paper_id, pages)["steps"]
        except ValueError:
            if supplied:
                raise
            # Still allow the researcher to open the independent draft and opt out.
            draft.include_methods = False
            warning += "操作表无法读取，本次预览已排除操作表，请检查本机备份。"
    findings = analysis.analyze(params, pages, draft)
    open_count = sum(not f["decision"] for f in findings)
    tasks = _plan(
        draft,
        selected,
        steps,
        {
            "open": open_count,
            "findings": findings,
            "lines": analysis.readings(pages) if draft.advice else {},
        },
        run,
    )
    counts = {
        name: sum(p["verification_status"] == name for p in params)
        for name in ["pending_review", "verified", "rejected"]
    }
    if draft.pair and (not run or len(draft.pair) != 2):
        raise ValueError("请选取本记录中可比较的两个序列。")
    blocks = report.compose(paper, run, draft, counts, findings, tasks, data, plots)
    fingerprint = hashlib.sha256(store.encode(blocks).encode()).hexdigest()
    if isinstance(scope, Export) and scope.fingerprint != fingerprint:
        raise store.Conflict("论文、方法或图表已更新。请重新生成预览后导出。")
    if save:
        revision = _persist(file, draft, revision)
    return {
        "draft": draft.model_dump(),
        "revision": revision,
        "warning": warning,
        "fingerprint": fingerprint,
        "findings": findings,
        "tasks": tasks,
        "counts": counts,
        "open": open_count,
        "report": blocks,
        "series": {k: item["label"] for k, item in report.series_index(plots).items()},
        "can_copy": bool(run and _file(path, Scope(paper_id=scope.paper_id)).exists()),
    }


def local(request: Request):
    require_local_json(request)
    if "authorization" in request.headers or "x-api-key" in request.headers:
        raise HTTPException(400, "本机复现分析不接收密钥。")


def router(path: Path):
    ui = APIRouter(
        prefix="/_reviews/reproduction", include_in_schema=False, dependencies=[Depends(local)]
    )

    @ui.post("/read")
    def read(body: Scope):
        return build(path, body)

    @ui.post("/preview")
    def preview(body: Work):
        return build(path, body)

    @ui.post("/save")
    def save(body: Work):
        return build(path, body, save=True)

    @ui.post("/export/{extension}")
    def export(body: Export, extension: Literal["pdf", "docx"]):
        result = build(path, body)
        content, mime = report.export(result["report"], body.paper_id, extension)
        return Response(
            content,
            media_type=mime,
            headers={
                "Content-Disposition": f'attachment; filename="Paper2Lab-{body.run_id or body.paper_id}.{extension}"'
            },
        )

    return ui
