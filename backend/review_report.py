"""Read-only manuscript-style review of saved literature evidence."""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby

from .units import UNIT_END, is_currency

INK = "192F39"
TEAL = "12586A"
MUTED = "465E66"
STATES = {
    "pending_review": ("待核验", "75470C", "FFE8AB"),
    "verified": ("已核验", "14563B", "C7F0D7"),
    "rejected": ("已剔除", "536069", "E7EBEE"),
}
DIFFERENT = "同类量有不同数值，可能对应不同条件，请核对原文。"


@dataclass(frozen=True)
class Text:
    value: str
    color: str = INK
    fill: str = ""
    bold: bool = False
    strike: bool = False


@dataclass(frozen=True)
class Line:
    kind: str
    spans: tuple[Text, ...]
    status: Text | None = None


def _marked(text, state):
    _, color, fill = STATES[state]
    return Text(text, color, fill, bold=True, strike=state == "rejected")


def _reading(item, table):
    value = item["value_text"]
    if not value:
        return None
    number = re.sub(r"\\-|−", "[-−]", re.escape(value))
    if table:
        return re.compile(r"(?<![^\s|])" + number + r"(?![^\s|])")
    if value[0] in "0123456789.-+−±":
        number = r"(?<![a-zA-Z0-9_.+−±-])(?<!\d,)" + number
    if value[-1].isdigit():
        number += r"(?!\d|[.,]\d)"
    if is_currency(item["unit"]):
        symbol = re.escape(item["unit"])
        space = r"[^\S\t\r\n]*"
        return re.compile(rf"{symbol}{space}{number}{UNIT_END}|{number}{space}{symbol}{UNIT_END}")
    if item["unit"]:
        number += r"[^\S\t\r\n]*" + re.escape(item["unit"]) + UNIT_END
    return re.compile(number)


def _matches(item, ref):
    table = ref["location"].startswith("表 ")
    pattern = _reading(item, table)
    matches = list(pattern.finditer(ref["quote"])) if pattern else []
    # A row alone cannot identify which of several equal cells belongs to a header.
    return [] if table and len(matches) > 1 else matches


def _passage(items, ref):
    quote = ref["quote"]
    spans = []
    for item in items:
        matches = _matches(item, ref)
        if not matches:
            return ()
        spans.extend((m.start(), m.end(), item["verification_status"]) for m in matches)
    runs = []
    start = 0
    for left, right, state in sorted(spans):
        if left < start:
            return ()
        if left > start:
            runs.append(Text(quote[start:left], MUTED))
        runs.append(_marked(quote[left:right], state))
        start = right
    if start < len(quote):
        runs.append(Text(quote[start:], MUTED))
    return tuple(runs)


def quote_spans(item, ref):
    return _passage([item], ref) or (Text(ref["quote"], MUTED),)


def _label(item):
    # Qualify the reading only when the source explicitly supplies the context.
    name = item["name"]
    for ref in item["evidence"]:
        prefix, sep, _ = ref["quote"].partition(item["value_text"])
        if not sep:
            continue
        prefix = prefix.strip()
        if name == "time" and re.search(r"\bintegration time (was|is|of)$", prefix, re.IGNORECASE):
            return "积分时间"
        if name == "temperature" and re.search(
            r"\bnominal (sensor )?temperature (was|is|of)$", prefix, re.IGNORECASE
        ):
            return "标称温度"
        if name == "length" and re.search(r"\bdistance of$", prefix, re.IGNORECASE):
            return "测量距离"
    label = item["display_name"] or name
    if item["evidence"] and item["evidence"][0]["location"] == "图注":
        return "图注中的" + label
    return label


def sections(parameters):
    common = []
    differences = {}
    for item in parameters:
        if item.get("notes") == DIFFERENT:
            key = (item["display_name"], item["unit"])
            differences.setdefault(key, []).append(item)
        else:
            common.append(item)
    if common:
        yield "实验条件与读数", common
    for (name, unit), items in differences.items():
        yield f"{name}（{unit}） · 不同取值，分别核验", items


def _place(ref):
    place = f"第 {ref['page']} 页"
    if ref["location"] not in ("", "正文", "页面文本"):
        place += " · " + ref["location"]
    return Text(place + "    ", TEAL)


def _entry(item, shared=False):
    state = item["verification_status"]
    status, color, _ = STATES[state]
    reading = " ".join(s for s in (item["value_text"], item["unit"]) if s)
    source = {"ai": "AI 提取", "manual": "人工补录"}.get(item["name"])
    head = [Text(_label(item) + "为  "), _marked(reading, state)]
    if source:
        head.append(Text("    " + source, MUTED))
    unique = {}
    for ref in item["evidence"]:
        unique.setdefault((ref["page"], ref["quote"].strip()), ref)
    refs = list(unique.values())
    if len(refs) > (1 if shared else 2):
        pages = "、".join(str(p) for p in sorted({e["page"] for e in refs[1:]}))
        head.append(Text(f"    另有 {len(refs) - 1} 处原文见第 {pages} 页", TEAL))
        refs = refs[:1]
    yield Line("reading", tuple(head), Text(status, color, bold=True))
    if not shared:
        for ref in refs:
            yield Line("quote", (_place(ref), *quote_spans(item, ref)))


def _entries(items):
    for ref, consecutive in groupby(items, lambda item: next(iter(item["evidence"]), None)):
        batch = list(consecutive)
        shared = _passage(batch, ref) if ref and len(batch) > 1 else ()
        for item in batch:
            yield from _entry(item, bool(shared))
        if shared:
            yield Line("quote", (_place(ref), *shared))


def report_lines(paper, parameters):
    if not parameters:
        raise ValueError("本篇还没有可导出的参数，请先提取或补录。")
    stats = Counter(p["verification_status"] for p in parameters)
    yield Line("title", (Text(paper["title"], INK, bold=True),))
    info = ["、".join(paper.get("authors") or []), str(paper.get("year") or "")]
    if paper.get("is_demo"):
        info.insert(0, "模拟文献 · 模拟数据")
    info.extend(
        [
            f"共 {paper['page_count']} 页",
            datetime.now().astimezone().strftime("导出于 %Y-%m-%d %H:%M"),
        ]
    )
    yield Line("source", (Text("    ".join(x for x in info if x), MUTED),))
    counts = [Text(f"共 {len(parameters)} 项    ", TEAL, bold=True)]
    for key in ("verified", "pending_review", "rejected"):
        label, color, _ = STATES[key]
        counts.append(Text(f"{label} {stats[key]}    ", color, bold=True))
    yield Line("counts", tuple(counts))
    for index, (heading, items) in enumerate(sections(parameters), 1):
        yield Line("section", (Text(f"{index:02d}    {heading}", TEAL, bold=True),))
        yield from _entries(items)
    yield Line("note", (Text("本报告记录文献核验结果。建档时仅可选用已核验项。", MUTED),))
