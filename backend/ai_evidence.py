"""Convert untrusted model line references into locally verifiable candidates."""

import re
from unicodedata import category

from pydantic import BaseModel, ConfigDict, Field

from .ai_client import MAX_CHARS, MAX_ITEMS
from .literature import parameter
from .tables import selected_cell, table_readings
from .units import MEASUREMENT, UNIT, UNIT_END, UNITS, VALUE, is_currency, value_key

MAX_QUOTE = 2000
# Explicit table headers can establish a derived unit even when inline rules
# do not extract it. Keep this grammar out of the default import path.
_SYMBOL = r"[fpnuμµmcdkMGT]?(?:m|s|g|A|K|mol|cd|Hz|N|Pa|J|W|C|V|F|Ω|S|T|H|lx|L|Wh|rad)"
_FACTOR = rf"(?:{_SYMBOL}|h)(?:[²³]|\^[23])?"
_TABLE_UNIT = re.compile(
    UNIT.pattern + rf"|(?P<derived>rpm|fps|dB|ppm|ppb|{_FACTOR}(?:/{_FACTOR})?)"
)

# An identifier's final digit cannot start a range and consume the reading after it.
_NUMBER_TOKEN = re.compile(r"(?<![A-Za-z0-9_.+−±-])(?<!\d,)" + VALUE.pattern)


# Classify only explicit comparisons and attributed claims. The full quotation
# remains the evidence and the numeric field never gains an inferred value.
_BOUNDS = {
    "<": "上界，不含",
    ">": "下界，不含",
    "≤": "上界，含",
    "≥": "下界，含",
    "<=": "上界，含",
    ">=": "下界，含",
    "at least": "下界，含",
    "at most": "上界，含",
    "more than": "下界，不含",
    "less than": "上界，不含",
}
_BOUND = re.compile(r"(?:" + "|".join(map(re.escape, _BOUNDS)) + r")\s*$", re.IGNORECASE)
_ATTRIBUTION = re.compile(
    r"\bet al\.\s*(?:\[\d+(?:[,–\- ]+\d+)*\]|\(\d{4}[a-z]?\))\s+"
    r"(?:reported|found|observed|showed|estimated|measured|recorded|obtained|"
    r"used|experimented|demonstrated|determined)\b",
    re.IGNORECASE,
)
_NEW_CLAUSE = re.compile(r"[。！？!?;；]|\.(?=\s|$)|\b(?:we|our|here|this study)\b", re.IGNORECASE)
_COUNT = re.compile(r"(?:[a-zA-Z]{3,} )?[a-zA-Z]{3,}s")


def _evidence_context(previous, quote, value):
    bounds = set()
    for token in _NUMBER_TOKEN.finditer(quote):
        if token[0] != value:
            continue
        before = quote[: token.start()]
        prefix = (previous[-240:] + " " + before)[-300:]
        if any(not _NEW_CLAUSE.search(prefix[m.end() :]) for m in _ATTRIBUTION.finditer(prefix)):
            raise ValueError("原文明确引用他人的研究结果，请核对数据归属。")
        before = before.rstrip()
        if before and is_currency(before[-1]):
            before = before[:-1].rstrip()
        marker = _BOUND.search(before)
        approximate = before.endswith(("~", "≈", "约"))
        bounds.add(_BOUNDS[marker[0].strip().lower()] if marker else ("约" if approximate else ""))
    if len(bounds) > 1:
        raise ValueError("同一读数有不同限定条件，请核对原文。")
    bound = next(iter(bounds), "")
    return f"（{bound}）" if bound else ""


class Fields(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    page: int = Field(ge=1)
    unit: str = Field(max_length=50)


class Proposal(Fields):
    line: int = Field(ge=1)
    label: str = Field(max_length=100)
    value: str = Field(min_length=1, max_length=100)


class Selection(Fields):
    quote: str = Field(min_length=1, max_length=MAX_QUOTE)
    display_name: str = Field(min_length=1, max_length=100)
    value_text: str = Field(min_length=1, max_length=100)


def source_lines(pages: list[str], start: int, end: int) -> dict:
    if not 1 <= start <= end <= len(pages):
        raise ValueError("请检查起止页码。")
    selected = pages[start - 1 : end]
    if sum(map(len, selected)) > MAX_CHARS:
        raise ValueError("所选文字过长，请缩小页码范围。")
    lines = {
        (page, number): line.strip()
        for page, text in enumerate(selected, start)
        for number, line in enumerate(text.splitlines(), 1)
        if line.strip()
    }
    if not lines:
        raise ValueError("所选页没有可解析的文字。")
    return lines


def existing_keys(parameters: list[dict]) -> set:
    return {
        (e["page"], e["quote"], value_key(p["value_text"]), p["unit"])
        for p in parameters
        for e in p["evidence"]
    }


def _label(label: str, quote: str, unit: str) -> str:
    # Unverifiable model prose cannot become a label or an instruction in the UI.
    if label and label in quote and label.isprintable() and not re.search(r"[<>{}]", label):
        return label
    if unit == "rpm":
        return "转速"
    match = UNIT.fullmatch(unit)
    return UNITS[match.lastgroup][0] if match else "文献参数"


def _valid_unit(unit):
    # Retain printed compound units including non-breaking spaces. The model
    # can also find single units outside the local grammar, e.g. rpm and cd/m².
    if not unit or is_currency(unit) or _COUNT.fullmatch(unit):
        return True
    if any(not c.isprintable() and category(c) != "Zs" for c in unit):
        return False
    return UNIT.fullmatch(unit) or (
        re.fullmatch(r"[\w°℃℉%％‰·⋅/⁻−^*-]+", unit)
        and any(c.isalpha() or c in "%％‰" for c in unit)
    )


def _inline_pair(quote, value, unit):
    # Tokenise the whole expression before comparing. Searching for the
    # proposed substring alone would accept "250 mA" in "1,250 mA".
    for field in quote.split("\t"):
        for token in _NUMBER_TOKEN.finditer(field):
            if token[0] != value:
                continue
            tail = field[token.end() :]
            prefix = field[: token.start()].rstrip()
            if prefix and is_currency(prefix[-1]):
                # Never turn a price into a unitless value or drop a sign before a symbol.
                if (
                    prefix[-1] == unit
                    and not re.search(r"[+\-−±]\s*$", prefix[:-1])
                    and re.match(UNIT_END, tail)
                ):
                    return True
                continue
            if unit:
                if re.match(r"\s*" + re.escape(unit) + UNIT_END, tail):
                    return True
            elif re.match(r"$|[;,，；)）。]|\.(?!\d)|\s*之\s*[间間]", tail):
                return True
    return False


def validated(paper_id: str, pages: list[str], item: Selection) -> dict:
    """Repeat the evidence checks on save. Do not trust the browser's preview."""
    value, unit, quote = item.value_text, item.unit, item.quote
    if not VALUE.fullmatch(value) or not 1 <= item.page <= len(pages):
        raise ValueError("请核对页码和数值。")
    if not _valid_unit(unit):
        raise ValueError("请核对单位。")
    text = pages[item.page - 1]
    rows = text.splitlines()
    positions = [i for i, line in enumerate(rows) if line.strip() == quote]
    if len(positions) != 1:
        raise ValueError("引文必须唯一定位到本页的一整行。")
    row = positions[0]
    suffix = _evidence_context(rows[row - 1] if row else "", quote, value)
    # A bare final number can inherit a column unit, even in a flattened
    # table where PDF extraction replaced the cell boundaries with spaces.
    if not unit and (
        "\t" in quote
        or "|" in quote
        or any(
            c.quote == quote and c.value == value for c in table_readings(text, grammar=_TABLE_UNIT)
        )
    ):
        raise ValueError("请核对表头单位。")
    location = "AI 摘录"
    label_source = quote
    if not _inline_pair(quote, value, unit):
        # Mixed rows (e.g. a frame rate beside an exposure) need the same grammar.
        cell = (
            selected_cell(text, quote, value, unit, grammar=_TABLE_UNIT, allow_shared_row=True)
            if unit
            else None
        )
        if cell is None:
            raise ValueError("请核对引文中的数值与单位。")
        location = cell.location
        # A column label may occur only in the header. Require the exact
        # printed name in both the source and this cell's verified location.
        if item.display_name in text and item.display_name in location:
            label_source = location
    evidence = [{"paper_id": paper_id, "page": item.page, "location": location, "quote": quote}]
    label = _label(item.display_name.removesuffix(suffix), label_source, unit)
    if label == unit and _COUNT.fullmatch(unit):
        label = "文献参数"
    label += suffix
    return parameter("ai", label, value, unit, evidence, "AI 提取，需人工对照原页。")


def _fields(p: Proposal, quote: str) -> tuple[str, str]:
    """Repair only field boundaries inside a verbatim, single numeric expression."""
    if not p.unit and p.value.isdigit():
        noun = p.label.removeprefix("number of ")
        if _COUNT.fullmatch(noun) and _inline_pair(quote, p.value, noun):
            return p.value, noun
    if p.value not in quote or VALUE.fullmatch(p.value):
        return p.value, p.unit
    for marker in _BOUNDS:
        if p.value.lower().startswith(marker):
            number = p.value[len(marker) :].lstrip()
            if VALUE.fullmatch(number):
                return number, p.unit
    # Some structured responses repeat the same literal unit in both fields.
    # validated() still checks the complete numeric token and unit in context.
    if p.unit and p.value.endswith(p.unit):
        number = p.value.removesuffix(p.unit).rstrip()
        if VALUE.fullmatch(number):
            return number, p.unit
    if p.unit and not re.search(
        re.escape(p.value) + r"[^\S\t\r\n]*" + re.escape(p.unit) + UNIT_END, quote
    ):
        return p.value, p.unit
    value = re.sub(r"^(?:约为?|≈|~|about\s+|approximately\s+)\s*(?=[+−±.\d-])", "", p.value)
    if not p.unit and (match := MEASUREMENT.fullmatch(value)):
        return match["number"], match[match.lastgroup]
    return value, p.unit


def _readings(p: Proposal, quote: str, previous: str):
    """Recover a joined range only when each endpoint has its own printed unit."""
    if p.unit and p.value not in quote:
        parts = re.split(r"\s*(?:至|到|to|[–—])\s*", p.value)
        if len(parts) == 2:
            a, b = (v.lstrip("~≈").strip() for v in parts)
            if a != b and VALUE.fullmatch(a) and VALUE.fullmatch(b):
                unit = re.escape(p.unit)
                space = r"[^\S\t\r\n]*"

                def literal(number):
                    v = re.escape(number)
                    pair = unit + space + v if is_currency(p.unit) else v + space + unit
                    return rf"[~≈]?{space}{pair}{UNIT_END}"

                left, right = literal(a), literal(b)
                span = (
                    rf"(?:{left}{space}(?:to|至|到|[–—])|\b[Bb]etween +{left} +and){space}{right}"
                )
                # A connective may wrap. The values and units must remain in the same quote.
                lead = "between " if re.search(r"\b[Bb]etween$", previous) else ""
                if re.search(span, lead + quote):
                    return [(a, p.unit), (b, p.unit)]
    return [_fields(p, quote)]


def preview(paper_id, pages, lines, parameters, result):
    known = existing_keys(parameters)
    items = []
    seen = set()
    proposals = result["items"]
    limited = result.get("limited", False) or len(proposals) > MAX_ITEMS
    accepted = 0
    for raw in proposals[:MAX_ITEMS]:
        try:
            p = Proposal.model_validate(raw)
            quote = lines[p.page, p.line]
            additions = {}
            previous = lines.get((p.page, p.line - 1), "")
            for value, unit in _readings(p, quote, previous):
                selection = Selection(
                    page=p.page,
                    quote=quote,
                    display_name=p.label or "文献参数",
                    value_text=value,
                    unit=unit,
                )
                checked = validated(paper_id, pages, selection)
                selection.display_name = checked["display_name"]
                key = (p.page, quote, value_key(value), unit)
                if key not in seen:
                    additions[key] = {**selection.model_dump(), "existing": key in known}
        except (KeyError, ValueError):
            continue
        if len(items) + len(additions) > MAX_ITEMS:
            limited = True
            continue
        if additions:
            accepted += 1
            seen.update(additions)
            items.extend(additions.values())
    return {"items": items, "discarded": len(proposals) - accepted, "limited": limited}
