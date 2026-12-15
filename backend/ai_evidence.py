"""Convert untrusted model line references into locally verifiable candidates."""

import re
from unicodedata import category

from pydantic import BaseModel, ConfigDict, Field

from .ai_client import MAX_CHARS, MAX_ITEMS
from .literature import parameter
from .tables import selected_cell, table_readings
from .units import MEASUREMENT, UNIT, UNIT_END, UNITS, VALUE, value_key

MAX_QUOTE = 2000
# Explicit table headers can establish a derived unit even when inline rules
# do not extract it. Keep this grammar out of the default import path.
_SYMBOL = r"[fpnuμµmcdkMGT]?(?:m|s|g|A|K|mol|cd|Hz|N|Pa|J|W|C|V|F|Ω|S|T|H|lx|L|Wh|rad)"
_FACTOR = rf"(?:{_SYMBOL}|h)(?:[²³]|\^[23])?"
_TABLE_UNIT = re.compile(UNIT.pattern + rf"|(?P<derived>rpm|dB|ppm|ppb|{_FACTOR}(?:/{_FACTOR})?)")

# An identifier's final digit cannot start a range and consume the reading after it.
_NUMBER_TOKEN = re.compile(r"(?<![A-Za-z0-9_.+−±-])(?<!\d,)" + VALUE.pattern)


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
    if not unit:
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
            if unit:
                if re.match(r"\s*" + re.escape(unit) + UNIT_END, tail):
                    return True
            elif re.match(r"$|[;,，；)）。]|\.(?!\d)", tail):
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
    if sum(line.strip() == quote for line in text.splitlines()) != 1:
        raise ValueError("引文必须唯一定位到本页的一整行。")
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
        grammar = UNIT if UNIT.fullmatch(unit) else _TABLE_UNIT
        cell = selected_cell(text, quote, value, unit, grammar=grammar) if unit else None
        if cell is None:
            raise ValueError("请核对引文中的数值与单位。")
        location = cell.location
        # A column label may occur only in the header. Require the exact
        # printed name in both the source and this cell's verified location.
        if item.display_name in text and item.display_name in location:
            label_source = location
    evidence = [{"paper_id": paper_id, "page": item.page, "location": location, "quote": quote}]
    label = _label(item.display_name, label_source, unit)
    return parameter("ai", label, value, unit, evidence, "AI 提取，需人工对照原页。")


def _fields(p: Proposal, quote: str) -> tuple[str, str]:
    """Repair only field boundaries inside a verbatim, single numeric expression."""
    if p.value not in quote or VALUE.fullmatch(p.value):
        return p.value, p.unit
    if p.unit and not re.search(
        re.escape(p.value) + r"[^\S\t\r\n]*" + re.escape(p.unit) + UNIT_END, quote
    ):
        return p.value, p.unit
    value = re.sub(r"^(?:约为?|≈|~|about\s+|approximately\s+)\s*(?=[+−±.\d-])", "", p.value)
    if not p.unit and (match := MEASUREMENT.fullmatch(value)):
        return match["number"], match[match.lastgroup]
    return value, p.unit


def preview(paper_id, pages, lines, parameters, result):
    known = existing_keys(parameters)
    items = []
    seen = set()
    proposals = result["items"]
    for raw in proposals[:MAX_ITEMS]:
        try:
            p = Proposal.model_validate(raw)
            quote = lines[p.page, p.line]
            value, unit = _fields(p, quote)
            selection = Selection(
                page=p.page,
                quote=quote,
                display_name=p.label or "文献参数",
                value_text=value,
                unit=unit,
            )
            checked = validated(paper_id, pages, selection)
            selection.display_name = checked["display_name"]
        except (KeyError, ValueError):
            continue
        key = (p.page, quote, value_key(value), unit)
        if key not in seen:
            seen.add(key)
            items.append({**selection.model_dump(), "existing": key in known})
    return {
        "items": items,
        "discarded": len(proposals) - len(items),
        "limited": result.get("limited", False) or len(proposals) > MAX_ITEMS,
    }
