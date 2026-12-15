"""Evidence-only local outputs. No model response is executable or written to a run."""

import math
import re
from collections import Counter, defaultdict
from itertools import combinations

from . import review_docx
from .ai_evidence import _TABLE_UNIT, existing_keys, validated
from .review_report import MUTED, TEAL, Line, Text, _entries
from .tables import table_readings
from .units import value_key


def _key(page, quote, value, unit):
    return page, quote, value_key(value), unit


def _excluded(parameters):
    return existing_keys([p for p in parameters if p["verification_status"] == "rejected"])


def _scalar(value):
    # Only direct point values, never a range, an uncertainty or a missing cell.
    if not re.fullmatch(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", value):
        return False
    number = float(value)
    if not math.isfinite(number) or abs(number) > 1e100:
        return False
    # Avoid turning underflow into an invented zero.
    return number != 0 or not re.search("[1-9]", value.lower().split("e")[0])


def plot_options(pages, items, parameters=()):
    """Intersect checked proposals with actual cell coordinates, never by list order."""
    wanted = {_key(i["page"], i["quote"], i["value_text"], i["unit"]) for i in items} - _excluded(
        parameters
    )
    options = []
    for page in sorted({key[0] for key in wanted}):
        text = pages[page - 1]
        group = defaultdict(lambda: defaultdict(dict))
        readings = [r for r in table_readings(text, grammar=_TABLE_UNIT) if r.cell]
        counts = Counter((r.quote, r.value, r.unit) for r in readings)
        for reading in readings:
            c = reading.cell
            key = _key(page, reading.quote, reading.value, reading.unit)
            if key not in wanted or not _scalar(key[2]):
                continue
            if counts[(reading.quote, reading.value, reading.unit)] != 1:
                continue
            # A unit-only header could describe several different quantities.
            if not any(ch.isalpha() for ch in c.header.replace(reading.unit, "")):
                continue
            columns = group[(c.table, c.block, c.group)]
            columns[c.column, c.header][c.row] = key[2]
        for (table, _, section), columns in group.items():
            names = Counter(label for _, label in columns)
            for a, b in combinations(sorted(columns), 2):
                if names[a[1]] != 1 or names[b[1]] != 1:
                    continue
                x, y = columns[a], columns[b]
                rows = sorted(x.keys() & y.keys())
                if len({float(x[row]) for row in rows}) < 2:
                    continue
                options.append(
                    {
                        "page": page,
                        "table": table,
                        "group": section,
                        "x": a[1],
                        "y": b[1],
                        "rows": rows,
                        "points": [[x[i], y[i]] for i in rows],
                    }
                )
    return options


def uncovered(items, parameters, start, end):
    """Show other local readings separately. A difference does not establish a miss."""
    matched = {_key(i["page"], i["quote"], i["value_text"], i["unit"]) for i in items}
    others = []
    for p in parameters:
        if p["name"] == "ai" or p["verification_status"] == "rejected":
            continue
        for ref in p["evidence"]:
            if not start <= ref["page"] <= end:
                continue
            key = _key(ref["page"], ref["quote"], p["value_text"], p["unit"])
            if key not in matched:
                matched.add(key)
                others.append(
                    {
                        "page": ref["page"],
                        "quote": ref["quote"],
                        "value_text": p["value_text"],
                        "unit": p["unit"],
                    }
                )
    return others


def prelab_document(paper, pages, parameters, items):
    """Revalidate all citations for a read-only, editable planning worksheet."""
    verified = existing_keys([p for p in parameters if p["verification_status"] == "verified"])
    seen = _excluded(parameters)
    evidence = []
    for item in items:
        candidate = validated(paper["paper_id"], pages, item)
        key = _key(item.page, item.quote, item.value_text, item.unit)
        if key in seen:
            continue
        seen.add(key)
        if key in verified:
            candidate["verification_status"] = "verified"
        evidence.append(candidate)
    if not evidence:
        raise ValueError("没有可引用的候选。请检查原文和已剔除项。")

    def line(kind, title):
        return Line(
            kind, (Text(title, TEAL if kind == "section" else MUTED, bold=kind == "section"),)
        )

    meta = "　".join(
        str(s)
        for s in (
            "模拟文献" if paper.get("is_demo") else "",
            "、".join(paper.get("authors") or []),
            paper.get("year"),
            paper.get("doi"),
        )
        if s
    )
    opening = [
        Line("title", (Text("预实验报告　/　草稿", TEAL, bold=True),)),
        Line("reading", (Text(paper["title"], bold=True),)),
        line("source", meta),
        line("quote", "实验人员　________________　　计划日期　________________"),
        line("section", "01　拟验证的问题"),
        line("quote", "研究问题　________________________________________________________"),
        line("quote", "对照组与比较指标　________________________________________________"),
        line("section", "02　文献依据"),
        line("quote", "下列数据来自论文。核验仅表示已对照原文，实验设定与本人实测需另填。"),
        *_entries(evidence),
        line("section", "03　拟定方案（待确认）"),
        line("quote", "自变量与计划范围　________________________________________________"),
        line("quote", "控制条件与重复次数　______________________________________________"),
        line("quote", "设备、测量方法与待确认事项　______________________________________"),
        line("section", "04　本人实测记录（实验后填写）"),
    ]
    end = [
        line("section", "05　结果与偏差（实验后填写）"),
        line("quote", "与文献比较　______________________________________________________"),
        line("quote", "偏差与结论　______________________________________________________"),
    ]
    return review_docx.worksheet(paper["paper_id"], opening, end)
