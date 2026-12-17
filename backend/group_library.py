"""Local reading paths. Keep the public paper database and verification statuses unchanged."""

import hashlib
import json
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from . import store
from .literature import MAX_PAGES
from .reading import MAX_QUOTE

Id = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
PaperId = Annotated[str, Field(pattern=r"^PAPER-[a-f0-9]{24}$")]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Person = Annotated[str, Field(max_length=64)]
Text = Annotated[str, Field(max_length=600)]
MAX_ENTRIES = 150
MAX_SOURCES = 80
MAX_RESULTS = 24
RunId = Annotated[str, Field(pattern=r"^EXP-[0-9a-f]{16}$")]
PlotId = Annotated[str, Field(pattern=r"^PLOT-[0-9a-f]{16}$")]
Origin = Literal["plan", "real", "simulated", "public"]
KIND = {"intro": "入门", "method": "方法", "evidence": "证据", "debate": "争议"}


class Fields(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)


class Entry(Fields):
    id: Id
    paper_id: PaperId
    page: int = Field(ge=1, le=MAX_PAGES)
    excerpt: str = Field(default="", max_length=MAX_QUOTE)
    kind: Literal["intro", "method", "evidence", "debate"]
    why: str = Field(min_length=1, max_length=600)
    caution: Text = ""
    next: Text = ""
    owner: Person = ""
    successor: Person = ""
    origin: Literal["manual", "reading", "method", "review"] = "manual"
    checked: bool = False
    accepted_at: str = Field(
        default="", pattern=r"^(|\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{6})?\+00:00)$"
    )


RECORD_KIND = {
    "progress": "研究进展",
    "decision": "研究决定",
    "question": "问题",
    "experience": "实验经验",
    "failure": "失败记录",
}
STATES = {"open": "待跟进", "resolved": "已解决", "recorded": "已记录"}


def calendar_day(value):
    # A day entered by the researcher, independent of either computer's time zone.
    return date.fromisoformat(value).isoformat()


Day = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"), AfterValidator(calendar_day)]


class FollowUp(Fields):
    date: Day
    author: Person = ""
    note: str = Field(min_length=1, max_length=600)
    resolved: bool


class Record(Fields):
    id: Id
    date: Day
    kind: Literal["progress", "decision", "question", "experience", "failure"]
    title: str = Field(min_length=1, max_length=120)
    author: Person = ""
    observation: str = Field(min_length=1, max_length=1000)
    cause: Text = ""
    action: Text = ""
    pending: bool = False
    entry_ids: list[Id] = Field(default_factory=list, max_length=6)
    updates: list[FollowUp] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def chronology(self):
        if len(self.entry_ids) != len(set(self.entry_ids)):
            raise ValueError("请勿重复选择同一条依据。")
        last = self.date
        for follow in self.updates:
            if follow.date < last:
                raise ValueError("跟进日期不能早于原记录或上次跟进。")
            last = follow.date
        return self

    @property
    def status(self):
        if self.updates:
            return "resolved" if self.updates[-1].resolved else "open"
        return "open" if self.pending else "recorded"


class Project(Fields):
    id: Id
    name: str = Field(min_length=1, max_length=96)
    goal: Text = ""
    lead: Person = ""
    successor: Person = ""
    note: str = Field(default="", max_length=1600)
    entries: list[Entry] = Field(default_factory=list, max_length=MAX_ENTRIES)
    # Keep V1 fingerprints and serialized documents identical for projects without research notes.
    records: list[Record] = Field(
        default_factory=list, max_length=200, exclude_if=lambda rows: not rows
    )

    @model_validator(mode="after")
    def unique_rows(self):
        if len({item.id for item in self.entries}) != len(self.entries):
            raise ValueError("同一课题的条目编号不可重复。")
        if len({item.paper_id for item in self.entries}) > MAX_SOURCES:
            raise ValueError("单个课题最多关联 80 篇文献。")
        if len({r.id for r in self.records}) != len(self.records):
            raise ValueError("课题内的研究记录编号不可重复。")
        if sum(len(r.updates) for r in self.records) > 400:
            raise ValueError("本课题已达 400 条跟进，请拆分为阶段课题。")
        entry_ids = {entry.id for entry in self.entries}
        if any(not entry_ids.issuperset(r.entry_ids) for r in self.records):
            raise ValueError("研究记录引用的阅读条目不存在。")
        return self


class Source(Fields):
    sha256: Digest
    title: str = Field(min_length=1, max_length=1000)
    authors: list[Annotated[str, Field(max_length=200)]] = Field(max_length=100)
    year: int | None = Field(default=None, ge=1, le=9999)
    demo: bool
    pages: int = Field(ge=1, le=MAX_PAGES)


class ResultRef(Fields):
    """Only public, bounded metadata travels with the editable project."""

    id: Digest
    paper_id: PaperId
    run_id: RunId | Literal[""]
    page: int = Field(ge=1, le=MAX_PAGES)
    target: str = Field(max_length=200)
    origin: Origin
    has_plan: bool
    has_report: bool
    has_lesson: bool
    has_next: bool
    plot_count: int = Field(ge=0, le=24)
    series_count: int = Field(ge=0, le=32)
    point_count: int = Field(ge=0, le=320_000)


class Document(Fields):
    project: Project
    sources: dict[PaperId, Source] = Field(max_length=MAX_SOURCES)
    # A v1/v2 project must serialize exactly as before. Private drafts never live here.
    results: list[ResultRef] = Field(
        default_factory=list, max_length=MAX_RESULTS, exclude_if=lambda items: not items
    )

    @model_validator(mode="after")
    def references(self):
        if set(self.sources) != {item.paper_id for item in self.project.entries}:
            raise ValueError("交接书目和阅读路径不一致。")
        for key, source in self.sources.items():
            if key != "PAPER-" + source.sha256[:24]:
                raise ValueError("原文编号和指纹不一致。")
        for item in self.project.entries:
            if item.page > self.sources[item.paper_id].pages:
                raise ValueError("摘录超出文献页码范围。")
            if item.checked != bool(item.accepted_at):
                raise ValueError("请检查条目的接手记录。")
        if len({item.id for item in self.results}) != len(self.results):
            raise ValueError("请勿重复加入同一份实验成果。")
        for result in self.results:
            paper = self.sources.get(result.paper_id)
            if not paper or result.page > paper.pages:
                raise ValueError("实验成果须保留对应的阅读文献和有效页码。")
            if paper.demo and result.origin not in ("simulated", "plan"):
                raise ValueError("模拟文献只可附带模拟实验或计划。")
        return self

    def fingerprint(self):
        raw = json.dumps(self.model_dump(), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()


@contextmanager
def session(path: Path, *, write=False):
    """ATTACH makes an import one SQLite commit without adding tables to the public schema."""
    sidecar = path.with_name(path.name + ".groups.sqlite3")
    with store.transaction(path, write=write) as db:
        if not write and not sidecar.exists():
            yield None
            return
        db.execute("ATTACH DATABASE ? AS lab", (str(sidecar),))
        if (
            not write
            and not db.execute(
                "SELECT 1 FROM lab.sqlite_master WHERE type='table' AND name='projects'"
            ).fetchone()
        ):
            yield None
            return
        if write:
            db.execute("""CREATE TABLE IF NOT EXISTS lab.projects (
                id TEXT PRIMARY KEY, revision INTEGER NOT NULL, updated TEXT NOT NULL,
                document TEXT NOT NULL, archived INTEGER NOT NULL, provenance TEXT NOT NULL
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS lab.received (
                fingerprint TEXT PRIMARY KEY, local_id TEXT NOT NULL REFERENCES projects
            )""")
            # Only index approved prose. Searching must not load every point on every keypress.
            db.execute("""CREATE TABLE IF NOT EXISTS lab.shared_results (
                id TEXT PRIMARY KEY, payload BLOB NOT NULL,
                terms TEXT GENERATED ALWAYS AS (json_extract(CAST(payload AS TEXT),
                    '$.lesson', '$.next_step', '$.plan.objective', '$.report.conclusion')) STORED
            )""")
        yield db


def lookup(db, project_id):
    if db is not None:
        row = db.execute(
            "SELECT document,revision,updated,archived,provenance FROM lab.projects WHERE id=?",
            (project_id,),
        ).fetchone()
        if row:
            doc = Document.model_validate_json(row[0])
            return doc, {
                "revision": row[1],
                "updated": row[2],
                "archived": bool(row[3]),
                "provenance": row[4],
            }
    return None, {"revision": 0}


def read(db, project_id, revision=None):
    doc, info = lookup(db, project_id)
    if doc is None:
        raise store.NotFound("未找到此课题。")
    if revision is not None and info["revision"] != revision:
        raise store.Conflict("另一窗口更新了此课题，请刷新课题后重试。")
    return doc, info


def catalog(db):
    if db is None:
        return []
    rows = db.execute("""SELECT id,revision,updated,archived,provenance,
          json_extract(document,'$.project.name'), json_extract(document,'$.project.goal'),
          json_extract(document,'$.project.lead'), json_extract(document,'$.project.successor'),
          json_array_length(document,'$.project.entries'),
          COALESCE(json_array_length(document,'$.project.records'),0)
          FROM lab.projects ORDER BY updated DESC""")
    names = [
        "id",
        "revision",
        "updated",
        "archived",
        "provenance",
        "name",
        "goal",
        "lead",
        "successor",
        "count",
        "record_count",
    ]
    return [dict(zip(names, row, strict=True)) for row in rows]


def search(db, text, mode):
    """Search only explicitly shared fields. Archived experience stays discoverable."""
    hits = []
    if db is None:
        return {"results": [], "limited": False}
    query = text.casefold()

    def find(fields):
        for label, value in fields:
            pos = value.casefold().find(query)
            if value and pos >= 0:
                start = max(pos - 30, 0)
                end = start + len(text) + 100
                part = ("…" if start else "") + value[start:end] + ("…" if len(value) > end else "")
                return f"{label} · {part}"
        return ""

    for raw, archived in db.execute(
        "SELECT document,archived FROM lab.projects ORDER BY updated DESC"
    ):
        if mode == "pending" and archived:
            continue
        doc = Document.model_validate_json(raw)
        p = doc.project
        base = {"id": p.id, "name": p.name, "archived": bool(archived)}
        if mode == "all" and text:
            detail = find(
                [
                    ("课题", p.name),
                    ("研究问题", p.goal),
                    ("交接留言", p.note),
                    ("交接人", p.lead),
                    ("接手人", p.successor),
                ]
            )
            if detail:
                hits.append({**base, "detail": detail})
        if mode in {"all", "experience", "failure", "unresolved"}:
            entries = {entry.id: entry for entry in p.entries}
            for record in reversed(p.records):
                if mode == "experience" and record.kind not in {"experience", "failure"}:
                    continue
                if mode == "failure" and record.kind != "failure":
                    continue
                if mode == "unresolved" and record.status != "open":
                    continue
                fields = [
                    ("观察", record.observation),
                    ("标题", record.title),
                    ("可能原因", record.cause),
                    ("处理", record.action),
                    ("记录人", record.author),
                    ("日期", record.date),
                    ("类型", RECORD_KIND[record.kind]),
                    ("状态", STATES[record.status]),
                    ("课题", p.name),
                ]
                for update in reversed(record.updates):
                    fields.extend(
                        [
                            ("跟进", update.note),
                            ("跟进人", update.author),
                            ("跟进日期", update.date),
                        ]
                    )
                for item_id in record.entry_ids:
                    entry = entries[item_id]
                    fields.extend(
                        [("文献", doc.sources[entry.paper_id].title), ("原文", entry.excerpt)]
                    )
                detail = find(fields)
                if detail:
                    hits.append(
                        {
                            **base,
                            "record": record.id,
                            "title": record.title,
                            "detail": detail,
                            "kind": RECORD_KIND[record.kind],
                            "status": STATES[record.status],
                            "date": record.date,
                            "author": record.author,
                        }
                    )
                    if len(hits) > 80:
                        return {"results": hits[:80], "limited": True}
        if mode in {"all", "experience", "failure"}:
            for ref in reversed(doc.results):
                if mode != "all" and not ref.has_lesson:
                    continue
                terms = store.one(db, "SELECT terms FROM lab.shared_results WHERE id=?", ref.id)
                paper = doc.sources[ref.paper_id]
                fields = [
                    (label, value or "")
                    for label, value in zip(
                        ("失败经验", "下一步", "方案目的", "结论"), json.loads(terms), strict=True
                    )
                ]
                fields.extend([("目标", ref.target), ("文献", paper.title), ("课题", p.name)])
                detail = find(fields)
                if detail:
                    hits.append(
                        {
                            **base,
                            "result": ref.id,
                            "title": paper.title,
                            "page": ref.page,
                            "kind": "失败经验" if ref.has_lesson else "实验成果",
                            "origin": ref.origin,
                            "demo": paper.demo or ref.origin == "simulated",
                            "detail": detail,
                        }
                    )
                    if len(hits) > 80:
                        return {"results": hits[:80], "limited": True}
        if mode in {"experience", "failure", "unresolved"}:
            continue
        for entry in p.entries:
            if mode == "pending" and entry.checked:
                continue
            if mode == "caution" and not entry.caution:
                continue
            paper = doc.sources[entry.paper_id]
            owner = entry.owner or p.lead
            successor = entry.successor or p.successor
            fields = [
                ("下一步", entry.next),
                ("注意事项", entry.caution),
                ("阅读理由", entry.why),
                ("原文", entry.excerpt),
                ("交接人", owner),
                ("接手人", successor),
                ("作者", "、".join(paper.authors)),
                ("文献", paper.title),
            ]
            if mode == "caution":
                fields[0], fields[1] = fields[1], fields[0]
            if mode != "all":
                fields.append(("课题", p.name))
            detail = find(fields)
            if not detail:
                continue
            hits.append(
                {
                    **base,
                    "entry": entry.id,
                    "title": paper.title,
                    "page": entry.page,
                    "successor": successor,
                    "checked": entry.checked,
                    "demo": paper.demo,
                    "detail": detail,
                    "action": entry.caution if mode == "caution" else entry.next,
                }
            )
            if len(hits) > 80:
                return {"results": hits[:80], "limited": True}
        if len(hits) > 80:
            return {"results": hits[:80], "limited": True}
    return {"results": hits, "limited": False}


def digest(stream):
    value = hashlib.sha256()
    while chunk := stream.read(1024 * 1024):
        value.update(chunk)
    return value.hexdigest()


def local_source(db, key):
    row = db.execute("SELECT rowid,paper FROM papers WHERE id=?", (key,)).fetchone()
    if not row:
        return None
    paper = json.loads(row[1])
    with db.blobopen("papers", "pdf", row[0], readonly=True) as data:
        sha = digest(data)
    return Source(
        sha256=sha,
        title=paper["title"][:1000],
        authors=[a[:200] for a in paper["authors"][:100]],
        year=paper["year"],
        demo=paper["is_demo"],
        pages=paper["page_count"],
    )


def match_source(local, expected):
    if local.sha256 != expected.sha256 or local.pages != expected.pages:
        raise ValueError("PDF 与记录的指纹或页数不符，请核对文献版本。")
    if local.demo and not expected.demo:
        raise ValueError("模拟文献不能作为真实文献导入。")


def verify_entries(db, doc, *, verify_hash=False):
    """Missing originals are explicit. A newly attached source must match the page and quote."""
    missing = []
    unmatched = []
    for key, source in doc.sources.items():
        row = db.execute("SELECT pages FROM papers WHERE id=?", (key,)).fetchone()
        if not row:
            missing.append(key)
            continue
        if verify_hash:
            match_source(local_source(db, key), source)
        pages = json.loads(row[0])
        for item in doc.project.entries:
            if item.paper_id == key and (
                item.page > len(pages) or item.excerpt not in pages[item.page - 1]
            ):
                unmatched.append(item.id)
    return missing, unmatched


def detail(db, project_id):
    doc, info = read(db, project_id)
    missing, unmatched = verify_entries(db, doc)
    return {**info, **doc.model_dump(), "missing": missing, "unmatched": unmatched}


def create(db, doc, provenance=""):
    db.execute(
        "INSERT INTO lab.projects VALUES (?,1,?,?,0,?)",
        (doc.project.id, store.timestamp(), doc.model_dump_json(), provenance),
    )


def save(db, project, revision):
    old, info = lookup(db, project.id)
    if revision != info["revision"]:
        raise store.Conflict("另一窗口更新了此课题，请刷新课题后重试。")
    if info.get("archived"):
        raise store.Conflict("请先恢复已归档的课题。")
    if old and old.project.records:
        if "records" not in project.model_fields_set:
            raise store.Conflict("当前页面缺少研究记录，请刷新后重试。")
        previous_records = {r.id: r for r in old.project.records}
        for record in project.records:
            before = previous_records.get(record.id)
            if before and record.updates[: len(before.updates)] != before.updates:
                raise store.Conflict("既有跟进不能改写，请追加新的跟进。")
    protected = {key for r in project.records for key in r.entry_ids}
    previous = {item.id: item for item in old.project.entries} if old else {}
    sources = {}
    for item in project.entries:
        formerly = previous.get(item.id)
        key = item.paper_id
        if (
            formerly
            and item.id in protected
            and (item.paper_id, item.page, item.excerpt)
            != (formerly.paper_id, formerly.page, formerly.excerpt)
        ):
            raise store.Conflict("研究记录引用了该原文。请先解除关联，或新建阅读条目。")
        if key not in sources:
            source = old.sources.get(key) if old else None
            sources[key] = source or local_source(db, key)
            if not sources[key]:
                raise ValueError("请从本机文献库选择论文。")
        if not db.execute("SELECT 1 FROM papers WHERE id=?", (key,)).fetchone() and (
            not formerly
            or (item.paper_id, item.page, item.excerpt)
            != (formerly.paper_id, formerly.page, formerly.excerpt)
        ):
            raise ValueError("请先补齐同一版本的 PDF，再修改原文依据。")
        # A change to the reading task or its recipient requires a fresh acknowledgement.
        recipient_same = formerly and (
            (formerly.successor or old.project.successor) == (item.successor or project.successor)
        )
        stable = recipient_same and (
            formerly.model_dump(exclude={"checked", "accepted_at"})
            == item.model_dump(exclude={"checked", "accepted_at"})
        )
        item.checked = bool(stable and item.checked)
        item.accepted_at = (formerly.accepted_at or store.timestamp()) if item.checked else ""
    results = old.results if old else []
    if any(item.paper_id not in sources for item in results):
        raise store.Conflict("该文献关联了实验成果，请先移除关联成果或保留一条阅读任务。")
    doc = Document(project=project, sources=sources, results=results)
    _, unmatched = verify_entries(db, doc)
    if unmatched:
        raise ValueError("摘录与指定页原文不一致，请重新选取原句。")
    if not old:
        create(db, doc)
    else:
        db.execute(
            "UPDATE lab.projects SET revision=revision+1,updated=?,document=? WHERE id=?",
            (store.timestamp(), doc.model_dump_json(), project.id),
        )
    return detail(db, project.id)
