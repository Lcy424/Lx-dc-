"""Read explicitly labelled, numbered tables from the stored page text."""

import re
from dataclasses import dataclass

from .units import UNIT, VALUE

CAPTION = re.compile(
    r"^(?:Table|Tab\.?|表)\s*(\d+(?![a-z0-9])(?:\([a-z]\)|（[a-z]）)?)", re.IGNORECASE
)
END = re.compile(
    r"^(?:Fig(?:ure)?\.?\s*\d|图\s*\d|Notes?\b|Source:|注[：:]|\[[a-z]\])", re.IGNORECASE
)
_TAG = re.compile(r"[\[(（]\s*([^\[\]()（）]{1,24}?)\s*[\])）](?:[a-z]\))?\s*$")
_COMMA = re.compile(r"[,，]\s*([^,，]{1,20}?)\s*$")
_SLASH = re.compile(r"^([^/]+?)/\s*([^/]{1,20})$")
_SEPARATOR = re.compile(r" {2,}")
MAX_LINE = 600
MAX_HEADER_LINES = 24
_GROUP_HEADER = re.compile(
    r"(?:groups?|treatment|condition|sample|specimen|series|cohort|组别|分组|组|处理|条件|样品|样本|系列)"
    r"(?:\s*(?:id|no\.?|name|编号|名称))?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ColumnCell:
    """Coordinates within one labelled table. Never inferred from a display label."""

    table: str
    block: int
    group: str
    header: str
    column: int
    row: int


@dataclass(frozen=True)
class Reading:
    name: str
    value: str
    unit: str
    quote: str
    location: str
    cell: ColumnCell | None = None


def header_unit(cell, grammar=UNIT):
    tag = _TAG.search(cell)
    if not tag and (slash := _SLASH.fullmatch(cell)):
        # A physical quantity divided by a unit is a common header notation.
        # Do not mistake the denominator of mg/L or a rate like m/s for it.
        words = slash[1].split()
        if (
            not words
            or len(words[-1]) < 2
            or grammar.fullmatch(words[-1])
            or grammar.fullmatch(cell)
        ):
            return None
        if not any(c.isalpha() for c in words[-1]) or any(c in cell for c in "()[]"):
            return None
        return grammar.fullmatch(slash[2])
    if not tag:
        tag = _COMMA.search(cell)
        # A single capital after a comma can be a factor or variable label.
        if not tag or re.fullmatch(r"[A-Z]", tag[1]):
            return None
    # Adjacent headings can be joined by the text layer. A second unit or a
    # compound dimension in the same field makes inheritance unsafe.
    for earlier in re.findall(r"[\[(（]([^\[\]()（）]+)[\])）]", cell[: tag.start()]):
        if grammar.fullmatch(earlier.strip()) or re.search(r"[/⋅%°⁻]", earlier):
            return None
    return grammar.fullmatch(tag[1])


def _columns(line):
    # Tabs preserve empty cells, including blanks in the middle of a row.
    if "\t" in line:
        return [s.strip() for s in line.split("\t")]
    if "|" in line:
        return [s.strip() for s in line.strip("|").split("|")]
    return _SEPARATOR.split(line.strip())


def _flat_header(line):
    # Without a layout, accept only one-word labels with adjacent unit tags.
    # Every row must have exactly the same width. Do not right-align short rows.
    return re.split(r" +(?![\[(（])", line)


def group_label(line):
    """A single short heading between a table header and aligned data rows."""
    return (
        0 < len(line) <= 64
        and len(line.split()) <= 6
        and not CAPTION.match(line)
        and not END.match(line)
        and re.fullmatch(r"[\w \-–—]+", line)
        and any(ch.isalpha() for ch in line)
    )


def _column_readings(number, lines, index, grammar):
    header = _columns(lines[index])
    flat = len(header) == 1
    if flat:
        header = _flat_header(lines[index])
    if len(header) < 2:
        return
    units = {i: m for i, field in enumerate(header) if (m := header_unit(field, grammar))}
    if not units:
        return

    group_columns = [i for i, title in enumerate(header) if _GROUP_HEADER.fullmatch(title)]
    rows = []
    group = ""
    block = index
    for i in range(index + 1, len(lines)):
        line = lines[i]
        if not line or len(line) > MAX_LINE or CAPTION.match(line) or END.match(line):
            break
        if not flat and group_label(line) and i + 1 < len(lines) and "\t" in lines[i + 1]:
            group = f"{line} · "
            block = i
            continue
        cells = line.split() if flat else _columns(line)
        if len(cells) != len(header):
            break
        matches = [(i, m) for i, m in units.items() if VALUE.fullmatch(cells[i])]
        if flat and len(matches) != len(units):
            break
        if not matches and not any(VALUE.fullmatch(s) for s in cells):
            break
        rows.append((line, cells, matches, group, block))
    # One row is sufficient only with explicit separators and multiple unit columns.
    if len(rows) < 2 and (flat or len(units) < 2):
        return
    for row, (line, cells, matches, group, block) in enumerate(rows, 1):
        # Keep categories separate even when data for different groups are interleaved.
        labels = [f"{header[i]} {cells[i]}" for i in group_columns]
        series = " · ".join([group.removesuffix(" · "), *labels]).strip(" ·")
        identified = all(
            cells[i].casefold() not in {"", "-", "–", "—", "na", "n/a"} for i in group_columns
        )
        for i, m in matches:
            location = f"表 {number} · {group}{header[i]} · 第 {row} 行"
            cell = ColumnCell(number, block, series, header[i], i, row) if identified else None
            yield Reading(m.lastgroup, cells[i], m[0], line.strip(), location, cell)


def _row_readings(number, lines, index, grammar):
    # A unit on a row label applies horizontally. Require repeated labelled
    # rows with explicit separators so ordinary prose cannot start a table.
    width = len(_columns(lines[index]))
    if width < 2:
        return
    rows = []
    for i in range(index, len(lines)):
        line = lines[i]
        cells = _columns(line)
        if len(line) > MAX_LINE or len(cells) != width or END.match(line) or CAPTION.match(line):
            break
        m = header_unit(cells[0], grammar)
        if not m or not any(VALUE.fullmatch(s) for s in cells[1:]):
            break
        rows.append((line, cells, m))
    if len(rows) >= 2:
        for line, cells, m in rows:
            for i, value in enumerate(cells[1:], 2):
                if VALUE.fullmatch(value):
                    location = f"表 {number} · {cells[0]} · 第 {i} 列"
                    yield Reading(m.lastgroup, value, m[0], line.strip(), location)


def table_readings(text, *, grammar=UNIT):
    lines = [line.strip(" \r") for line in text.splitlines()]
    number = None
    for i, line in enumerate(lines):
        if caption := CAPTION.match(line):
            number = caption[1]
            start = i
        elif number and (END.match(line) or i - start > MAX_HEADER_LINES):
            number = None
        elif number and len(line) <= MAX_LINE and any(ch in line for ch in "[(（,，/"):
            cells = list(_row_readings(number, lines, i, grammar)) or list(
                _column_readings(number, lines, i, grammar)
            )
            if cells:
                yield from cells
                number = None


def selected_cell(text, quote, value, unit, *, grammar=UNIT, allow_shared_row=False):
    # A repeated row alone cannot disambiguate different tables on the same page.
    if text.count(quote) != 1:
        return None
    lines = [s.strip() for s in quote.splitlines()]
    matches = [
        cell
        for cell in table_readings(text, grammar=grammar)
        if cell.quote in lines and cell.value == value and cell.unit == unit
    ]
    if len(matches) == 1 and [s.strip() for s in text.splitlines()].count(matches[0].quote) == 1:
        return matches[0]
    # A horizontal label can attest to the whole row when every value is identical.
    # Never assign it to a single column or expose a plottable coordinate.
    if allow_shared_row and len(lines) == 1 and len(matches) > 1:
        cells = _columns(quote)
        if (
            header_unit(cells[0], grammar)
            and all(m.cell is None for m in matches)
            and cells[1:] == [value] * len(matches)
        ):
            first = matches[0]
            location = first.location.rsplit(" · ", 1)[0] + " · 各列同值"
            return Reading(first.name, value, unit, quote, location)
    return None
