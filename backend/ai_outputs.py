"""Evidence-only local outputs. No model response is executable or written to a run."""

import math
import re
from collections import Counter, defaultdict
from itertools import combinations, islice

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
    wanted = {_key(i["page"], i["quote"], i["value_text"], i["unit"]) for i in items}
    return list(
        _paired_tables(pages, sorted({key[0] for key in wanted}), wanted, _excluded(parameters))
    )


# The local reader does not rely on a model proposal. Bound the number of possible
# column pairs, not the number of rows per series, to avoid drawing partial curves.
MAX_SOURCE_CHARTS = 24
# Some publishers lower-case table headings. Keep the original axis text, never
# normalize a lone variable or use these spellings to admit parameter proposals.
_LITERAL_LABELS = {
    "v": r"(?:(?:input|output|rated|peak|open[- ]circuit)\s+)?voltage|(?:输入|输出|额定|峰值|开路)?(?:电压|電壓)",
    "w": r"(?:(?:input|output|rated|peak|net|electrical|mechanical|wind|solar)\s+)?power"
    r"|(?:输入|输出|额定|峰值|净|电|机械|风|太阳能)?功率",
}
_SOURCE_UNIT = re.compile(_TABLE_UNIT.pattern + r"|(?P<literal>[vw])")


def _source_cell(reading):
    if reading.unit not in _LITERAL_LABELS:
        return True
    label = _LITERAL_LABELS[reading.unit]
    return bool(
        re.fullmatch(
            rf"(?i:{label})\s*(?:\({reading.unit}\)|\[{reading.unit}\]|（{reading.unit}）)",
            reading.cell.header,
        )
    )


def source_charts(pages, start, end, parameters):
    pairs = _paired_tables(pages, range(start, end + 1), None, _excluded(parameters))
    results = list(islice(pairs, MAX_SOURCE_CHARTS + 1))
    return {"charts": results[:MAX_SOURCE_CHARTS], "limited": len(results) > MAX_SOURCE_CHARTS}


def _paired_tables(pages, selected, wanted, excluded):
    for page in selected:
        text = pages[page - 1]
        group = defaultdict(lambda: defaultdict(dict))
        anchors = {}
        grammar = _SOURCE_UNIT if wanted is None else _TABLE_UNIT
        readings = [
            r
            for r in table_readings(text, grammar=grammar)
            if r.cell and (wanted is not None or _source_cell(r))
        ]
        counts = Counter((r.quote, r.value, r.unit) for r in readings)
        for reading in readings:
            c = reading.cell
            key = _key(page, reading.quote, reading.value, reading.unit)
            if key in excluded or (wanted is not None and key not in wanted) or not _scalar(key[2]):
                continue
            if counts[(reading.quote, reading.value, reading.unit)] != 1:
                continue
            # A unit-only header could describe several different quantities.
            if not any(ch.isalpha() for ch in c.header.replace(reading.unit, "")):
                continue
            columns = group[(c.table, c.block, c.group)]
            columns[c.column, c.header][c.row] = key[2]
            if wanted is None:
                anchors[c.table, c.block, c.group, c.row] = reading.quote
        for (table, block, section), columns in group.items():
            names = Counter(label for _, label in columns)
            for a, b in combinations(sorted(columns), 2):
                if names[a[1]] != 1 or names[b[1]] != 1:
                    continue
                x, y = columns[a], columns[b]
                rows = sorted(x.keys() & y.keys())
                if len({float(x[row]) for row in rows}) < 2:
                    continue
                chart = {
                    "page": page,
                    "table": table,
                    "group": section,
                    "x": a[1],
                    "y": b[1],
                    "rows": rows,
                    "points": [[x[i], y[i]] for i in rows],
                }
                if wanted is None:
                    if any(re.search(r"[\[(（][vw][\])）]$", label) for label in (a[1], b[1])):
                        chart["literal_units"] = True
                    anchor = anchors[table, block, section, rows[0]]
                    if text.count(anchor) == 1:
                        chart["anchor"] = anchor
                yield chart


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
