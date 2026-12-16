"""The source bytes and their derived records share a single SQLite transaction."""

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from . import charts
from .demo import demo_pdf
from .literature import extract_candidates, manual_candidate, paper_key, parse_pdf
from .measurements import Table


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def encode(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def timestamp() -> str:
    return datetime.now(UTC).isoformat()


@contextmanager
def transaction(path: Path, *, write=False):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        # Validate references and commit changes against the same snapshot.
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


def one(db, query, key):
    row = db.execute(query, (key,)).fetchone()
    if row is None:
        raise NotFound("未找到指定的文献、参数、记录或文件。")
    return row[0]


def initialize(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with transaction(path, write=True) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS papers (
                id TEXT PRIMARY KEY, paper TEXT NOT NULL, pages TEXT NOT NULL, pdf BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS parameters (
                id TEXT PRIMARY KEY, paper_id TEXT NOT NULL REFERENCES papers, detail TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY, paper_id TEXT NOT NULL REFERENCES papers, detail TEXT NOT NULL,
                csv BLOB
            );
            CREATE TABLE IF NOT EXISTS run_parameters (
                run_id TEXT NOT NULL REFERENCES runs, parameter_id TEXT NOT NULL REFERENCES parameters,
                PRIMARY KEY (run_id, parameter_id)
            );
            CREATE TABLE IF NOT EXISTS plots (
                id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs, detail TEXT NOT NULL
            );
        """)
        has_demo = db.execute(
            "SELECT 1 FROM papers WHERE json_extract(paper,'$.is_demo')=1"
        ).fetchone()
    if not has_demo:
        import_paper(path, demo_pdf(), "demo.pdf", is_demo=True)


def save_parameter(db, paper_id, item):
    db.execute(
        "INSERT INTO parameters VALUES (?,?,?)", (item["parameter_id"], paper_id, encode(item))
    )
    return item


def import_paper(path: Path, data: bytes, filename: str, *, is_demo=False) -> dict:
    paper, _ = import_document(path, data, filename, is_demo=is_demo)
    return paper


def import_document(
    path: Path,
    data: bytes,
    filename: str,
    *,
    is_demo=False,
    title: str = "",
    authors: list[str] | None = None,
    year: int | None = None,
    check_front_page: Callable[[str], None] | None = None,
    on_insert: Callable[[sqlite3.Connection, str], None] | None = None,
) -> tuple[dict, bool]:
    """Return (paper, already_present). Only a new document can receive catalog metadata."""
    key = paper_key(data)
    with transaction(path) as db:
        existing = db.execute("SELECT paper FROM papers WHERE id=?", (key,)).fetchone()
        if existing and check_front_page:
            check_front_page(json.loads(one(db, "SELECT pages FROM papers WHERE id=?", key))[0])
    if existing:
        return json.loads(existing[0]), True
    paper, pages = parse_pdf(data, filename, is_demo=is_demo)
    if check_front_page:
        check_front_page(pages[0])
    if title:
        paper["title"] = title
    if authors:
        paper["authors"] = authors
    if year:
        paper["year"] = year
    candidates = extract_candidates(key, pages)
    with transaction(path, write=True) as db:
        saved, existing = insert_document(db, data, paper, pages, candidates)
        if on_insert and not existing:
            on_insert(db, key)
        return saved, existing


def insert_document(db, data, paper, pages, candidates):
    """Insert prepared data as part of the caller's transaction. Preserve any local record."""
    key = paper["paper_id"]
    inserted = db.execute(
        "INSERT OR IGNORE INTO papers VALUES (?,?,?,?)",
        (key, encode(paper), encode(pages), data),
    )
    if not inserted.rowcount:
        return json.loads(one(db, "SELECT paper FROM papers WHERE id=?", key)), True
    for item in candidates:
        save_parameter(db, key, item)
    return paper, False


def report_source(db, paper_id: str) -> tuple[dict, list[dict]]:
    paper = json.loads(one(db, "SELECT paper FROM papers WHERE id=?", paper_id))
    rows = db.execute("SELECT detail FROM parameters WHERE paper_id=? ORDER BY rowid", (paper_id,))
    return paper, [json.loads(row[0]) for row in rows]


def paper_detail(db, paper_id: str) -> dict:
    paper, parameters = report_source(db, paper_id)
    pages = json.loads(one(db, "SELECT pages FROM papers WHERE id=?", paper_id))

    def items(query):
        return [json.loads(row[0]) for row in db.execute(query, (paper_id,))]

    return {
        "paper": paper,
        "pages": [
            {"page": i, "text": text, "image_url": f"/api/papers/{paper_id}/pages/{i}.png"}
            for i, text in enumerate(pages, 1)
        ],
        "parameters": parameters,
        "runs": items("SELECT detail FROM runs WHERE paper_id=? ORDER BY rowid DESC"),
        "plots": items(
            "SELECT p.detail FROM plots p JOIN runs r ON p.run_id=r.id "
            "WHERE r.paper_id=? ORDER BY p.rowid DESC"
        ),
    }


def add_parameter(db, paper_id: str, fields: dict) -> dict:
    pages = json.loads(one(db, "SELECT pages FROM papers WHERE id=?", paper_id))
    return save_parameter(db, paper_id, manual_candidate(paper_id, pages, **fields))


def review(db, parameter_id: str, status: str) -> dict:
    item = json.loads(one(db, "SELECT detail FROM parameters WHERE id=?", parameter_id))
    if (
        status != "verified"
        and db.execute(
            "SELECT 1 FROM run_parameters WHERE parameter_id=?", (parameter_id,)
        ).fetchone()
    ):
        raise Conflict("该参数已用于确认记录，不能撤销核验。")
    item["verification_status"] = status
    db.execute("UPDATE parameters SET detail=? WHERE id=?", (encode(item), parameter_id))
    return item


def create_run(db, fields: dict) -> dict:
    paper_id = fields["paper_id"]
    paper = json.loads(one(db, "SELECT paper FROM papers WHERE id=?", paper_id))
    if not 1 <= fields["source_page"] <= paper["page_count"]:
        raise ValueError("目标页不在该文献内。")
    if paper["is_demo"] and fields["data_origin"] != "simulated":
        raise ValueError("模拟文献只接受模拟数据。")
    params = fields["parameters"]
    if len(set(params)) != len(params):
        raise ValueError("同一参数不能重复选择。")
    for param_id in params:
        row = db.execute(
            "SELECT detail FROM parameters WHERE id=? AND paper_id=?", (param_id, paper_id)
        ).fetchone()
        if not row or json.loads(row[0])["verification_status"] != "verified":
            raise ValueError("只可选择该文献中已核验的参数。")
    run_id = "EXP-" + uuid4().hex[:16]
    run = {
        **fields,
        "schema_version": "1.0",
        "experiment_id": run_id,
        "status": "confirmed",
        "data_ref": None,
        "created_at": timestamp(),
    }
    db.execute(
        "INSERT INTO runs (id,paper_id,detail) VALUES (?,?,?)", (run_id, paper_id, encode(run))
    )
    db.executemany("INSERT INTO run_parameters VALUES (?,?)", [(run_id, pid) for pid in params])
    return run


def create_plot(db, run_id: str, raw: bytes, table: Table, x: str, y: str) -> dict:
    run = json.loads(one(db, "SELECT detail FROM runs WHERE id=?", run_id))
    points = table.points(x, y, run["data_origin"])
    return _save_plot(db, run, raw, {"x": x, "y": y}, points)


def create_chart(db, run_id: str, raw: bytes, table: Table, chart: charts.Chart) -> dict:
    run = json.loads(one(db, "SELECT detail FROM runs WHERE id=?", run_id))
    resolved, points = charts.resolve(db, run, table, chart)
    first = resolved["series"][0]
    config = {"x": first["x"], "y": first["y"], "chart": resolved}
    return _save_plot(db, run, raw, config, points)


def _save_plot(db, run, raw, config, points):
    run_id = run["experiment_id"]
    origin = run["data_origin"]
    if run["data_ref"] is not None:
        if one(db, "SELECT csv FROM runs WHERE id=?", run_id) != raw:
            raise Conflict("记录已绑定另一份 CSV，请新建记录或使用原文件。")
    else:
        run["data_ref"] = f"/api/runs/{run_id}/data.csv"
        db.execute("UPDATE runs SET detail=?,csv=? WHERE id=?", (encode(run), raw, run_id))
    plot_id = "PLOT-" + uuid4().hex[:16]
    plot = {
        "schema_version": "1.0",
        "plot_id": plot_id,
        "experiment_id": run_id,
        "data_ref": run["data_ref"],
        "source_figure_ref": f"{run['paper_id']} · p.{run['source_page']} · {run['target_figure']}",
        "plot_config": config,
        "points": points,
        "created_at": timestamp(),
        "data_origin": origin,
        "csv_url": f"/api/plots/{plot_id}/export.csv",
    }
    db.execute("INSERT INTO plots VALUES (?,?,?)", (plot_id, run_id, encode(plot)))
    return plot
