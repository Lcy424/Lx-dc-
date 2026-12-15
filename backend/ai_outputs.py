"""Evidence-only local outputs. No model response is executable or written to a run."""

import math
import re
from collections import Counter, defaultdict
from itertools import combinations

from .ai_evidence import _TABLE_UNIT, existing_keys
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
