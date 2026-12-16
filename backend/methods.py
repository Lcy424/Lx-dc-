"""Select reported operations from the local PDF. No generated procedure is stored."""

import hashlib
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .ai_client import MAX_ITEMS
from .units import UNIT, UNIT_END, VALUE


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    page: int = Field(ge=1)
    action: str = Field(min_length=1, max_length=36)
    subject: str = Field(default="", max_length=64)


class Proposal(Reference):
    begin: str = Field(min_length=2, max_length=120)
    end: str = Field(min_length=2, max_length=120)


class Step(Reference):
    start: int = Field(ge=0)
    stop: int = Field(gt=0)
    note: str = Field(default="", max_length=1200)
    checked: bool = False
    category: Literal["", "deviation", "alternative", "higher", "lower"] = ""


CATEGORIES = {
    "": "批注",
    "deviation": "操作偏差",
    "alternative": "方法调整",
    "higher": "收率偏高",
    "lower": "收率偏低",
}
MAX_SPAN = 720
# One display grammar for the browser and Word. No inference or conversions.
CONDITION = re.compile(
    r"(?<![a-zA-Z0-9_.+−±-])(?<!\d,)(?:[≈~<>≤≥]\s*)?"
    rf"(?:\d+(?:\.\d+)?(?:\s*[:：]\s*\d+(?:\.\d+)?)+"
    rf"|{VALUE.pattern}\s*(?:{UNIT.pattern}|rpm|天|毫秒){UNIT_END})"
)


def highlights(text):
    """Return alternating plain and highlighted substrings without changing the text."""
    pieces = []
    cursor = 0
    for match in CONDITION.finditer(text):
        pieces.extend([text[cursor : match.start()], match[0]])
        cursor = match.end()
    pieces.append(text[cursor:])
    return pieces


def compact(text):
    return "".join(text.split())


def readable(text):
    # Undo layout spaces within CJK text only. Never glue spaced numeric tokens.
    text = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff，。、；：）])", "", text)
    text = re.sub(r"(?<=[，。、；：（])\s+(?=[\u3400-\u9fff])", "", text)
    text = re.sub(r"\s+(?=[，。、；：）])", "", text)
    return " ".join(text.split())


def _label(quote, label):
    """Use the PDF spelling, including spaces between otherwise adjacent numbers."""
    key = compact(label)
    start = compact(quote).find(key)
    if not key or start < 0:
        return ""
    offsets = [i for i, c in enumerate(quote) if not c.isspace()]
    return readable(quote[offsets[start] : offsets[start + len(key) - 1] + 1])


def _action(quote, action):
    text = compact(quote)
    target = compact(action)
    if not any(c.isalpha() for c in target):
        raise ValueError("缺少操作动作。")
    if target in text:
        return _label(quote, action)
    # The model may label two adjacent actions as one compound Chinese title.
    if re.fullmatch(r"[\u3400-\u9fff]{4,10}", target):
        for split in range(2, len(target) - 1):
            a, b = target[:split], target[split:]
            if a in text and b in text.partition(a)[2]:
                return a + "、" + b
    raise ValueError("步骤的动作无法在原文定位。")


def _resolve(page, item):
    plain = compact(page)
    start, end = compact(item.begin), compact(item.end)
    if len(start) < 2 or len(end) < 2:
        raise ValueError("缺少操作起止引文。")
    positions = []
    cursor = 0
    while (a := plain.find(start, cursor)) >= 0:
        cursor = a + 1
        # Count possible pairs. A repeated end can change the conditions attributed
        # to a step. Do not select the shortest (or the longest) by guesswork.
        start_at = max(a, a + len(start) - len(end))
        b = plain.find(end, start_at, a + MAX_SPAN)
        if b < 0:
            continue
        if positions or plain.find(end, b + 1, a + MAX_SPAN) >= 0:
            raise ValueError("步骤起止引文不唯一。")
        positions.append((a, b + len(end)))
    if len(positions) != 1:
        raise ValueError("步骤起止引文不唯一。")
    a, b = positions[0]
    offsets = [i for i, c in enumerate(page) if not c.isspace()]
    first, last = offsets[a], offsets[b - 1] + 1
    if last - first > MAX_SPAN:
        raise ValueError("引文过长。")
    subject = item.subject if compact(item.subject) in plain[a:b] else ""
    return Step(page=item.page, start=first, stop=last, subject=subject, action=item.action)


def _bridge(previous, current, text):
    """Keep short intervening context, e.g. a shared atmosphere or cooling condition."""
    if previous.page != current.page or not 0 < current.start - previous.stop <= 96:
        return current
    gap = text[previous.stop : current.start]
    if not gap.strip() or re.search(r"\n\s*\n|(?:^|\n)\s*(?:\d+\.\d+|[A-Z]\.)\s", gap):
        return current
    if re.search(r"[。！？.!?]", gap) and not re.search(
        r"后续|步骤|环境|条件|温度|气氛|冷却|\b(?:conditions|thereafter|subsequent|atmosphere)\b",
        gap,
        re.IGNORECASE,
    ):
        return current
    if current.stop - previous.stop <= MAX_SPAN:
        return current.model_copy(update={"start": previous.stop + len(gap) - len(gap.lstrip())})
    return current


def rows(pages, steps):
    result = []
    last_page = last_end = 0
    for step in sorted(steps, key=lambda x: (x.page, x.start)):
        if not 1 <= step.page <= len(pages) or not 0 < step.stop - step.start <= MAX_SPAN:
            raise ValueError("请核对操作页码和引文范围。")
        text = pages[step.page - 1]
        if step.stop > len(text) or (last_page == step.page and last_end > step.start):
            raise ValueError("步骤原文重叠或已改变，请重新核对。")
        quote = text[step.start : step.stop]
        plain = compact(quote)
        if len(plain) < 4 or (step.subject and compact(step.subject) not in plain):
            raise ValueError("步骤对象无法定位。")
        action = _action(quote, step.action)
        title = " · ".join(part for part in (_label(quote, step.subject), action) if part)
        anchor = f"{step.page}|{step.start}|{step.stop}|{quote}"
        key = hashlib.sha256(anchor.encode()).hexdigest()[:20]
        description = readable(quote)
        result.append(
            {
                "id": key,
                "title": title,
                "description": description,
                "highlights": highlights(description),
                "sources": [{"page": step.page, "quote": quote, "id": key}],
                "ref": step.model_dump(exclude={"checked", "category", "note"}),
                "checked": step.checked,
                "note": step.note,
                "category": step.category,
            }
        )
        last_page, last_end = step.page, step.stop
    return result


def preview(pages, start_page, end_page, result):
    proposals = result["items"]
    matches = []
    for raw in proposals[:MAX_ITEMS]:
        try:
            item = Proposal.model_validate(raw)
            if start_page <= item.page <= end_page:
                step = _resolve(pages[item.page - 1], item)
                rows(pages, [step])
                matches.append(step)
        except ValueError:
            continue
    keep = []
    for step in sorted(matches, key=lambda x: (x.page, x.start, x.stop)):
        if keep and keep[-1].page == step.page:
            if step.start < keep[-1].stop:
                continue
            step = _bridge(keep[-1], step, pages[step.page - 1])
        keep.append(step)
    return {
        "items": [],
        "steps": rows(pages, keep),
        "discarded": len(proposals) - len(keep),
        "limited": result.get("limited", False) or len(proposals) > MAX_ITEMS,
    }
