"""Explicit, immutable selections for an offline lab. Never hydrate the recipient's private runs."""

import hashlib
import json
import re
from typing import Annotated, Literal

from pydantic import Field, FiniteFloat, field_validator, model_validator

from . import charts, measurements, reproduction, reproduction_report, store
from . import group_library as lab

MAX_BYTES = 8 * 1024 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_PLOTS = 24
MAX_SERIES = 32
Point = Annotated[list[FiniteFloat], Field(min_length=2, max_length=2)]
Column = Annotated[str, Field(min_length=1, max_length=512)]
Prose = Annotated[str, Field(max_length=2000)]
# XML 1.0 text must remain safe when a received result is rendered as DOCX.
INVALID_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


class Selection(lab.Fields):
    id: lab.Id
    revision: int = Field(ge=1)
    paper_id: lab.PaperId
    run_id: lab.RunId | Literal[""] = ""
    include_plan: bool = False
    include_report: bool = False
    plot_ids: list[lab.PlotId] = Field(default_factory=list, max_length=MAX_PLOTS)
    lesson: lab.Text = ""
    next_step: lab.Text = ""

    @model_validator(mode="after")
    def selected(self):
        if not any(
            (self.include_plan, self.include_report, self.plot_ids, self.lesson, self.next_step)
        ):
            raise ValueError("请先选择一项成果。")
        if not self.run_id and (self.include_report or self.plot_ids):
            raise ValueError("建档前方案不能附带实测记录。")
        if len(set(self.plot_ids)) != len(self.plot_ids):
            raise ValueError("图表不能重复选择。")
        return self


class Confirm(Selection):
    preview_id: lab.Digest
    confirmed: bool = False


class Plan(lab.Fields):
    objective: reproduction.Short
    apparatus: reproduction.Short
    control: reproduction.Short
    repeats: reproduction.Short
    criterion: reproduction.Short
    extra: Prose


class Report(lab.Fields):
    changes: list[Annotated[str, Field(max_length=1000)]] = Field(max_length=100)
    comparison: Prose
    limitations: Prose
    conclusion: Prose
    pairing: list[Prose] = Field(max_length=4)


class Condition(lab.Fields):
    name: Column
    paper: Prose
    page: int = Field(ge=1, le=lab.MAX_PAGES)
    planned: reproduction.Short
    actual: reproduction.Short


class Series(lab.Fields):
    x: Column
    y: Column
    label: str = Field(min_length=1, max_length=540)
    side: Literal["left", "right"]
    run_id: lab.RunId
    plot_id: lab.PlotId
    points: list[Point] = Field(min_length=1, max_length=measurements.MAX_ROWS)

    @field_validator("x", "y")
    @classmethod
    def safe_column(cls, value):
        if value.startswith(("=", "+", "-", "@")) or "\n" in value or "\r" in value:
            raise ValueError("请使用不含公式或换行的 CSV 列名。")
        return value


class Plot(lab.Fields):
    plot_id: lab.PlotId
    axes: charts.Axes
    series: list[Series] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def check_axes(self):
        if self.series[0].side != "left" or self.series[0].plot_id != self.plot_id:
            raise ValueError("请核对首条曲线及其来源。")
        for curve in self.series:
            y_axis = self.axes.left if curve.side == "left" else self.axes.right
            if curve.x == curve.y:
                raise ValueError("曲线的 X 与 Y 须来自不同列。")
            if self.axes.x.scale == "log" and any(p[0] <= 0 for p in curve.points):
                raise ValueError("对数横轴要求正数。")
            if y_axis.scale == "log" and any(p[1] <= 0 for p in curve.points):
                raise ValueError("对数纵轴要求正数。")
        return self

    def csv_bytes(self, origin):
        """Use the normal plot CSV dialect, preserving all points and independent X grids."""
        first = self.series[0]
        config = {"x": first.x, "y": first.y}
        if len(self.series) > 1:
            lines = [
                {**curve.model_dump(exclude={"run_id"}), "experiment_id": curve.run_id}
                for curve in self.series
            ]
            config["chart"] = {"axes": self.axes.model_dump(), "series": lines}
        return measurements.export_csv(
            {
                "plot_id": self.plot_id,
                "plot_config": config,
                "points": first.points,
                "data_origin": origin,
            }
        )


class Result(lab.Fields):
    paper_id: lab.PaperId
    run_id: lab.RunId | Literal[""]
    page: int = Field(ge=1, le=lab.MAX_PAGES)
    target: str = Field(max_length=200)
    origin: lab.Origin
    plan: Plan | None
    report: Report | None
    conditions: list[Condition] = Field(max_length=200)
    plots: list[Plot] = Field(max_length=MAX_PLOTS)
    lesson: lab.Text
    next_step: lab.Text

    @model_validator(mode="after")
    def validate_scope(self):
        if (not self.run_id) != (self.origin == "plan"):
            raise ValueError("来源标记和实验编号不一致。")
        if not self.run_id and (self.report or self.plots):
            raise ValueError("计划不能标注为实测。")
        if not any((self.plan, self.report, self.plots, self.lesson, self.next_step)):
            raise ValueError("没有选择可交接的内容。")
        if self.conditions and not (self.plan or self.report):
            raise ValueError("没有选择对应方案或报告。")
        for item in self.conditions:
            if (not self.plan and item.planned) or (not self.report and item.actual):
                raise ValueError("取值和分享范围不一致。")
        if len({item.plot_id for item in self.plots}) != len(self.plots):
            raise ValueError("图表编号重复。")
        if any(plot.series[0].run_id != self.run_id for plot in self.plots):
            raise ValueError("图表不属于指定实验。")
        if sum(len(p.series) for p in self.plots) > MAX_SERIES:
            raise ValueError("请分批交接，每份成果最多 32 条曲线。")
        return self

    def encode(self):
        content = self.model_dump()
        check_text(content)
        raw = json.dumps(
            content, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
        if len(raw) > MAX_BYTES:
            raise ValueError("单份成果超过 8 MiB，请减少所选图表并分批交接。")
        return raw

    def summary(self, raw):
        lines = [curve for plot in self.plots for curve in plot.series]
        return lab.ResultRef(
            id=hashlib.sha256(raw).hexdigest(),
            paper_id=self.paper_id,
            run_id=self.run_id,
            page=self.page,
            target=self.target,
            origin=self.origin,
            has_plan=self.plan is not None,
            has_report=self.report is not None,
            has_lesson=bool(self.lesson),
            has_next=bool(self.next_step),
            plot_count=len(self.plots),
            series_count=len(lines),
            point_count=sum(len(line.points) for line in lines),
        )


def check_text(value):
    if isinstance(value, str):
        if INVALID_TEXT.search(value):
            raise ValueError("分享内容含无效控制字符。")
    elif isinstance(value, dict):
        for key, obj in value.items():
            if key != "points":
                check_text(obj)
    elif isinstance(value, list):
        for obj in value:
            check_text(obj)


def decode(raw: bytes, ref: lab.ResultRef, source: lab.Source) -> Result:
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != ref.id:
        raise ValueError("成果指纹不符，请重新导出。")
    data = Result.model_validate_json(raw)
    if data.encode() != raw or data.summary(raw) != ref:
        raise ValueError("成果内容与清单不一致。")
    if any(row.page > source.pages for row in data.conditions):
        raise ValueError("实验依据页码超出文献范围。")
    return data


def _catalog_item(paper_id, source, run_id, target, page, origin, saved, plots):
    return {
        "paper_id": paper_id,
        "title": source.title,
        "run_id": run_id,
        "target": target,
        "page": page,
        "origin": origin,
        "has_plan": saved,
        "has_report": bool(run_id),
        "plots": plots,
    }


def _curves(plot):
    config = plot["plot_config"]
    for curve in config.get("chart", {}).get("series", [config]):
        yield curve, curve.get("points", plot["points"])


def choices(db, path, doc):
    items = []
    for key, source in doc.sources.items():
        scope = reproduction.Scope(paper_id=key)
        if reproduction.has_draft(path, scope):
            draft = reproduction.saved_draft(path, scope)
            if draft:
                items.append(
                    _catalog_item(key, source, "", draft.target, draft.page, "plan", True, [])
                )
        for run_id, raw in db.execute(
            "SELECT id, detail FROM runs WHERE paper_id=? ORDER BY rowid DESC", (key,)
        ):
            run = json.loads(raw)
            plots = []
            for pid, content in db.execute(
                "SELECT id, detail FROM plots WHERE run_id=? ORDER BY rowid", (run_id,)
            ):
                series = list(_curves(json.loads(content)))
                plots.append(
                    {
                        "plot_id": pid,
                        "labels": [line.get("label") or line["y"] for line, _ in series],
                        "point_count": sum(len(pts) for _, pts in series),
                    }
                )
            scope = reproduction.Scope(paper_id=key, run_id=run_id)
            items.append(
                _catalog_item(
                    key,
                    source,
                    run_id,
                    run["target_figure"],
                    run["source_page"],
                    run["data_origin"],
                    reproduction.has_draft(path, scope),
                    plots,
                )
            )
    return {"items": items}


def _public_plot(plot):
    return Plot(
        plot_id=plot["plot_id"],
        axes=plot["plot_config"].get("chart", {}).get("axes", {}),
        series=[
            Series(
                x=c["x"],
                y=c["y"],
                label=c.get("label") or c["y"],
                side=c.get("side", "left"),
                run_id=c.get("experiment_id", plot["experiment_id"]),
                plot_id=c.get("plot_id", plot["plot_id"]),
                points=pts,
            )
            for c, pts in _curves(plot)
        ],
    )


def _parameters(db, body, run, draft):
    if not (body.include_plan or body.include_report):
        return []
    _, params = store.report_source(db, body.paper_id)
    verified = {p["parameter_id"]: p for p in params if p["verification_status"] == "verified"}
    rows = []
    for pid in run["parameters"] if run else draft.selected:
        if pid not in verified:
            raise store.Conflict("参数核验状态已改变，请重新核对方案。")
        p = verified[pid]
        plan = draft.planned if run else draft.actual
        rows.append(
            Condition(
                name=p["display_name"],
                paper=(p["value_text"] + " " + p["unit"]).strip(),
                page=p["evidence"][0]["page"],
                planned=plan.get(pid, "") if body.include_plan else "",
                actual=draft.actual.get(pid, "") if body.include_report else "",
            )
        )
    return rows


def build(db, path, doc, body: Selection):
    source = doc.sources.get(body.paper_id)
    if not source:
        raise ValueError("请先将论文加入本课题的阅读任务。")
    if not db.execute("SELECT 1 FROM papers WHERE id=?", (body.paper_id,)).fetchone():
        raise ValueError("请先补齐本机原文。")
    run = None
    if body.run_id:
        run = json.loads(store.one(db, "SELECT detail FROM runs WHERE id=?", body.run_id))
        if run["paper_id"] != body.paper_id:
            raise ValueError("实验与本课题所选论文不一致。")
    draft = None
    if body.include_plan or body.include_report or not run:
        scope = reproduction.Scope(paper_id=body.paper_id, run_id=body.run_id)
        draft = reproduction.saved_draft(path, scope)
    if (body.include_plan or not run) and not draft:
        raise ValueError("请先在本机保存复现方案。")
    if (
        run
        and draft
        and (draft.selected, draft.target, draft.page)
        != (run["parameters"], run["target_figure"], run["source_page"])
    ):
        raise store.Conflict("实验与复现草稿不一致，请核对后再分享。")
    if not draft:
        draft = reproduction.Draft()
    plots = []
    for pid in body.plot_ids:
        row = db.execute(
            "SELECT detail FROM plots WHERE id=? AND run_id=?", (pid, body.run_id)
        ).fetchone()
        if not row:
            raise ValueError("所选图表不属于这条实验。")
        plots.append(json.loads(row[0]))
    report = None
    if body.include_report:
        pair = draft.pair
        pairing = []
        if len(pair) == 2 and all(item.split("/")[0] in body.plot_ids for item in pair):
            pairing = reproduction_report._comparison(plots, pair)
        report = Report(
            changes=run["changes_from_paper"],
            comparison=draft.comparison,
            limitations=draft.limitations,
            conclusion=draft.conclusion,
            pairing=pairing,
        )
    result = Result(
        paper_id=body.paper_id,
        run_id=body.run_id,
        origin=run["data_origin"] if run else "plan",
        target=run["target_figure"] if run else draft.target,
        page=run["source_page"] if run else draft.page,
        plan=Plan(**draft.model_dump(include=set(Plan.model_fields)))
        if body.include_plan
        else None,
        report=report,
        plots=[_public_plot(plot) for plot in plots],
        conditions=_parameters(db, body, run, draft),
        lesson=body.lesson,
        next_step=body.next_step,
    )
    if result.page > source.pages or any(p.page > source.pages for p in result.conditions):
        raise ValueError("实验引用页码超出论文范围。")
    raw = result.encode()
    return result, raw, result.summary(raw)


def find(doc, result_id):
    for ref in doc.results:
        if ref.id == result_id:
            return ref
    raise store.NotFound("本课题中未找到这份成果。")


def payload(db, ref):
    raw = store.one(db, "SELECT payload FROM lab.shared_results WHERE id=?", ref.id)
    if hashlib.sha256(raw).hexdigest() != ref.id:
        raise ValueError("已保存的实验成果校验失败，请检查备份。")
    return raw


def remember(db, ref, raw):
    # Only content validated by the preview or package reader may reach this table.
    db.execute("INSERT OR IGNORE INTO lab.shared_results(id,payload) VALUES (?, ?)", (ref.id, raw))
    if payload(db, ref) != raw:
        raise store.Conflict("同一成果的本机内容不一致，请检查备份。")


def _write(db, doc, results):
    updated = lab.Document(project=doc.project, sources=doc.sources, results=results)
    db.execute(
        "UPDATE lab.projects SET revision=revision+1,updated=?,document=? WHERE id=?",
        (store.timestamp(), updated.model_dump_json(), doc.project.id),
    )
    return lab.detail(db, doc.project.id)


def add(db, path, body: Confirm):
    doc, info = lab.read(db, body.id, body.revision)
    if info["archived"]:
        raise store.Conflict("请先恢复已归档的课题。")
    _, raw, ref = build(db, path, doc, body)
    if ref.id != body.preview_id:
        raise store.Conflict("成果在预览后有变化，请重新预览并确认。")
    if any(item.id == ref.id for item in doc.results):
        raise store.Conflict("这份成果已加入课题，无需重复添加。")
    if len(doc.results) >= lab.MAX_RESULTS:
        raise ValueError("每个课题最多 24 份成果，请分阶段整理。")
    total = sum(
        store.one(db, "SELECT length(payload) FROM lab.shared_results WHERE id=?", item.id)
        for item in doc.results
    )
    if total + len(raw) > MAX_TOTAL:
        raise ValueError("课题成果合计超过 32 MiB，请分阶段整理。")
    remember(db, ref, raw)
    return _write(db, doc, [*doc.results, ref])


def remove(db, body):
    doc, info = lab.read(db, body.id, body.revision)
    if info["archived"]:
        raise store.Conflict("请先恢复已归档的课题。")
    ref = find(doc, body.result_id)
    detail = _write(db, doc, [item for item in doc.results if item.id != ref.id])
    # Shared by reference across cohorts. Remove bytes only after the last reference.
    db.execute(
        """DELETE FROM lab.shared_results WHERE id=? AND NOT EXISTS (
              SELECT 1 FROM lab.projects p, json_each(p.document, '$.results') r
              WHERE json_extract(r.value, '$.id')=?
           )""",
        (ref.id, ref.id),
    )
    return detail


def for_export(doc, ids):
    if len(ids) != len(set(ids)):
        raise ValueError("请勿重复选择成果。")
    chosen = set(ids)
    refs = [ref for ref in doc.results if ref.id in chosen]
    if len(refs) != len(ids):
        raise store.Conflict("成果清单已变化，请重新选择。")
    return lab.Document(project=doc.project, sources=doc.sources, results=refs)


def sections(data: Result, title: str):
    """Build the portable report only from selected values; no recipient-side lookups."""
    blocks = []

    def add(style, text):
        blocks.append({"style": style, "text": text})

    add("title", "课题交接 · 实验成果")
    add("reading", title)
    origin = reproduction_report.ORIGINS.get(data.origin, "建档前方案")
    add("source", f"{data.paper_id}　第 {data.page} 页　{data.target}")
    add("counts", f"{origin}　{data.run_id}")
    if data.plan:
        add("section", "复现方案")
        for key, label in (
            ("objective", "目标"),
            ("apparatus", "设备"),
            ("control", "对照"),
            ("repeats", "重复"),
            ("criterion", "判据"),
            ("extra", "补充"),
        ):
            value = getattr(data.plan, key)
            if value:
                add("quote", f"{label}　{value}")
    if data.conditions:
        add("section", "条件核对")
        for row in data.conditions:
            values = [f"{row.name}　论文 {row.paper}（第 {row.page} 页）"]
            if data.plan:
                values.append("计划 " + (row.planned or "未填"))
            if data.report:
                values.append("实际记录 " + (row.actual or "未填"))
            add("quote", "　".join(values))
    if data.report:
        add("section", "单次实验结果")
        for change in data.report.changes:
            add("quote", "相对论文的改动　" + change)
        for line in data.report.pairing:
            add("quote", line)
        if data.report.comparison:
            add("quote", "结果对照　" + data.report.comparison)
        if data.report.limitations:
            add("quote", "局限　" + data.report.limitations)
        add("reading", "结论　" + (data.report.conclusion or "未填写"))
    for i, plot in enumerate(data.plots, 1):
        add("section", f"图 {i}　{plot.plot_id}")
        for curve in plot.series:
            x = plot.axes.x
            y = plot.axes.left if curve.side == "left" else plot.axes.right
            side = "左 Y" if curve.side == "left" else "右 Y"
            add("reading", f"{curve.label}　{len(curve.points)} 个数据点")
            add("source", f"{curve.run_id}　{curve.plot_id}")
            for name, axis, col in (("X", x, curve.x), (side, y, curve.y)):
                scale = "对数" if axis.scale == "log" else "线性"
                add("quote", f"{name}　{axis.title or col}　{scale}　原列 {col}")
            blocks[-1]["png"] = reproduction_report._scatter(
                curve.points, x.scale == "log", y.scale == "log"
            )
    if data.lesson or data.next_step:
        add("section", "经验与跟进")
        if data.lesson:
            add("quote", "失败经验　" + data.lesson)
        if data.next_step:
            add("quote", "下一步　" + data.next_step)
    add("note", "本报告仅含逐项确认的交接内容。曲线按各自坐标展示。复算请导出对应图的 CSV。")
    return blocks
