"""Conservative condition checks on local evidence and opt-in, line-grounded AI review."""

import hashlib
import json
import re
from collections import defaultdict
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .units import MEASUREMENT, UNIT, UNITS

# Exact comparisons only. Unknown units, ranges, bounds and uncertainty stay visible.
SCALES = {
    "time": {
        "ns": 1,
        "μs": 1000,
        "ms": 10**6,
        "s": 10**9,
        "秒": 10**9,
        "min": 60 * 10**9,
        "分钟": 60 * 10**9,
        "h": 3600 * 10**9,
        "小时": 3600 * 10**9,
    },
    "length": {"nm": 1, "μm": 1000, "mm": 10**6, "cm": 10**7, "m": 10**9},
    "mass": {"ng": 1, "μg": 1000, "mg": 10**6, "g": 10**9, "kg": 10**12},
    "volume": {"μL": 1, "mL": 1000, "L": 10**6},
    "frequency": {"Hz": 1, "kHz": 1000, "MHz": 10**6, "GHz": 10**9},
    "current": {"μA": 1, "mA": 1000, "A": 10**6},
    "voltage": {"mV": 1, "V": 1000},
    "power": {"mW": 1, "W": 1000},
    "pressure": {"Pa": 1, "kPa": 1000, "MPa": 10**6, "GPa": 10**9},
}
SCALAR = re.compile(r"[+-]?(?:\d{1,24}(?:\.\d{1,24})?|\.\d{1,24})(?:[eE][+-]?\d{1,2})?")
BOUND = re.compile(
    r"(?:(?:[<>]=?|[≥≤~≈])|不超过|至少|至多|大约|约|at least|at most|less than|more than|about)\s*$",
    re.IGNORECASE,
)
ROLES = [
    ("图注", r"^(?:fig(?:ure)?\.?\s*\d|图\s*\d)"),
    ("表格", r"^(?:table\s*\d|表\s*\d)"),
    ("设定", r"\b(?:nominal|setpoint|target|preset|set to)\b|设定|标称|目标值"),
    ("实测", r"\b(?:measured|actual|observed|recorded)\b|实测|测得|实际值"),
    ("对照", r"\b(?:control|baseline|reference)\b|对照组|基线"),
]
# Narrow terms avoid treating all durations, lengths or temperatures as interchangeable.
SUBJECTS = [
    ("time", "积分时间", r"integration time|积分时间"),
    ("time", "暴露时间", r"exposure time|曝光时间|暴露时间"),
    ("time", "采样间隔", r"sampling interval|采样间隔"),
    ("length", "波长", r"wavelength|波长"),
    ("length", "距离", r"distance|距离|间距"),
    ("length", "厚度", r"thickness|厚度"),
    ("temperature", "传感器温度", r"sensor temperature|传感器温度"),
    ("temperature", "环境温度", r"ambient temperature|环境温度|室温"),
    ("voltage", "输入电压", r"input voltage|输入电压"),
    ("voltage", "输出电压", r"output voltage|输出电压"),
]
CONTEXT_FIELDS = {
    "apparatus": ("仪器与配置", r"\binstrument\b|\bapparatus\b|\bsensor\b|仪器|型号|设备|传感器"),
    "control": ("对照与固定条件", r"\b(?:control|baseline|reference)\b|对照|基线|固定条件"),
    "repeats": (
        "重复次数与取样",
        r"\breplicates?\b|\brepeated\b|\btrials?\b|重复|平行测量|抽样次数",
    ),
    "criterion": ("判断标准", r"\b(?:tolerance|criterion|threshold)\b|容差|判据|阈值|允许误差"),
}
KINDS = {
    "scope": "适用范围不同",
    "ambiguity": "条件表述有歧义",
    "gap": "信息待补",
    "method": "操作依据",
    "control": "对照设计",
    "sampling": "采集与重复",
    "compare": "结果对照",
    "verify": "复核步骤",
}


class Strict(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)


class Pointer(Strict):
    page: int = Field(ge=1, le=100)
    line: int = Field(ge=1, le=1_000_000)


class Advice(Strict):
    kind: Literal["scope", "ambiguity", "gap", "method", "control", "sampling", "compare", "verify"]
    question: str = Field(min_length=4, max_length=180, pattern=r"^[^\x00-\x1f<>]+[？?]$")
    refs: list[Pointer] = Field(min_length=1, max_length=2)

    @model_validator(mode="after")
    def paired(self):
        if len({(r.page, r.line) for r in self.refs}) != len(self.refs):
            raise ValueError("引用重复。")
        if self.kind in ("scope", "ambiguity") and len(self.refs) != 2:
            raise ValueError("语义对照需要两处依据。")
        return self


def readings(pages):
    return {
        (i, j): line.strip()
        for i, t in enumerate(pages, 1)
        for j, line in enumerate(t.splitlines(), 1)
        if line.strip()
    }


def grounded(item, lines):
    refs = []
    for p in item.refs:
        text = lines.get((p.page, p.line), "")
        if not text or len(text) > 2000:
            raise ValueError("问句所指原文不存在或过长。")
        refs.append({"page": p.page, "quote": text, "role": f"第 {p.line} 行"})

    # Numbers in a suggested question must already occur in its own cited lines.
    def numbers(text):
        return set(re.findall(r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?", text))

    if not numbers(item.question) <= numbers(" ".join(r["quote"] for r in refs)):
        raise ValueError("问句中有无法从对应原句找到的数值。")

    # Prevent moving an existing number to a different unit in the same question.
    def measurements(text):
        return {"".join(m[0].split()) for m in MEASUREMENT.finditer(text)}

    sources = set().union(*(measurements(ref["quote"]) for ref in refs))
    if not measurements(item.question) <= sources:
        raise ValueError("请保持数字与单位的原文组合。")
    return refs


def advice_preview(result, lines):
    candidates = []
    seen = set()
    for raw in result["items"][:24]:
        try:
            item = Advice.model_validate(raw)
            evidence = grounded(item, lines)
        except (ValueError, ValidationError):
            continue
        if item.question not in seen:
            seen.add(item.question)
            candidates.append(
                {"item": item.model_dump(), "label": KINDS[item.kind], "evidence": evidence}
            )
    return {
        "candidates": candidates,
        "discarded": len(result["items"]) - len(candidates),
        "limited": result.get("limited", False),
        "usage": result.get("usage", {}),
    }


def scalar(value, unit):
    val = value.strip().replace("−", "-")
    u = unit.replace(" ", "").replace("µ", "μ").replace("℃", "°C").replace("％", "%")
    if not u or not SCALAR.fullmatch(val):
        return None
    number = Fraction(val)
    if u in ("°C", "K"):
        return "temperature", number + (Fraction(27315, 100) if u == "°C" else 0)
    if u.startswith("u") and u[1:] in ("s", "m", "g", "L", "A"):
        u = "μ" + u[1:]
    for dim, scales in SCALES.items():
        if u in scales:
            return dim, number * scales[u]
    return "unit:" + u, number


def evidence(ref):
    text = ref["quote"]
    role = next(
        (name for name, pattern in ROLES if re.search(pattern, text, re.IGNORECASE)),
        ref["location"],
    )
    return {"page": ref["page"], "role": role, "quote": text}


def category(param):
    match = UNIT.fullmatch(param["unit"])
    family = match.lastgroup if match else param["name"]
    label = UNITS.get(family, (param["display_name"],))[0]
    names = set()
    for dimension, name, pattern in SUBJECTS:
        if family == dimension and re.search(
            pattern,
            param["display_name"] + " " + " ".join(e["quote"] for e in param["evidence"]),
            re.IGNORECASE,
        ):
            names.add(name)
    if len(names) == 1:
        return family, next(iter(names))
    if family in ("manual", "ai") or (
        param["name"] in ("ai", "manual") and param["display_name"] != label
    ):
        return family, param["display_name"]
    return family, label


def numeric(param):
    for ref in param["evidence"]:
        quote = ref["quote"]
        i = quote.find(param["value_text"])
        if i >= 0 and BOUND.search(quote[:i]):
            return None
    return scalar(param["value_text"], param["unit"])


def finding(kind, title, detail, refs, decisions):
    # A pending reading becoming verified should not detach its explanation.
    basis = [{k: v for k, v in ref.items() if k != "status"} for ref in refs]
    key = hashlib.sha256(
        json.dumps([kind, title, detail, basis], sort_keys=True).encode()
    ).hexdigest()[:20]
    return {
        "id": key,
        "kind": kind,
        "title": title,
        "detail": detail,
        "refs": refs,
        "decision": decisions.get(key, ""),
    }


def context_hint(pages, pattern):
    for n, text in enumerate(pages, 1):
        for line in text.splitlines():
            if 0 < len(line.strip()) <= 600 and re.search(pattern, line, re.IGNORECASE):
                return [{"page": n, "role": "文字线索", "quote": line.strip()}]
    return []


def analyze(params, pages, draft):
    groups = defaultdict(list)
    findings = []
    usable = [p for p in params if p["verification_status"] != "rejected"]

    def add(kind, title, detail, refs):
        findings.append(finding(kind, title, detail, refs, draft.decisions))

    if not draft.target:
        add("gap", "缺少复现目标", "写明目标图、表或要复核的结果，并核对对应页。", [])
    if not draft.selected:
        add(
            "gap",
            "尚未选用核验参数",
            "先回到实验核验对照原句。建档必须选用至少一项已核验参数。",
            [],
        )
    for p in usable:
        groups[category(p)].append(p)
        if not p["unit"]:
            add(
                "unit",
                p["display_name"] + " · 单位待核对",
                "若为无量纲数，请说明定义。否则回查表头或原句，不能自行补单位。",
                [evidence(p["evidence"][0])],
            )
    for (_, name), items in groups.items():
        if len(items) < 2:
            continue
        numbers = [numeric(row) for row in items]
        same_dim = all(numbers) and len({n[0] for n in numbers}) == 1
        if same_dim and len(set(numbers)) == 1:
            continue
        refs = []
        for row in items:
            for source in row["evidence"]:
                ref = evidence(source)
                ref["reading"] = (row["value_text"] + " " + row["unit"]).strip()
                ref["status"] = row["verification_status"]
                ref["parameter_id"] = row["parameter_id"]
                refs.append(ref)
        roles = {ref["role"] for ref in refs}
        if not same_dim:
            kind, text = "unit", "含范围、限定词或不可换算的单位。逐条确认口径，不直接比较大小。"
        elif len(roles) > 1:
            kind, text = (
                "scope",
                "出处或语义角色不同。确认目标图对应的对象、阶段和设定值，不要把两处读数直接合并。",
            )
        else:
            kind, text = "difference", "同类读数存在差异。请检查是否对应不同组别、批次或测量阶段。"
        add(kind, name + " · 多处取值", text, refs)
    for field, (label, pattern) in CONTEXT_FIELDS.items():
        if getattr(draft, field):
            continue
        refs = context_hint(pages, pattern)
        add(
            "gap",
            label + "待补充",
            "原文有相关字样，请确认适用范围并写入方案。"
            if refs
            else "当前文字层未检出常见表述。请检查图表、补充材料或询问作者。",
            refs,
        )
    for term in dict.fromkeys(t.strip() for t in draft.required.splitlines() if t.strip()):
        refs = context_hint(pages, re.escape(term))
        add(
            "custom",
            "自查 · " + term,
            "找到文字线索，请核实对应条件。" if refs else "未找到相同字样，请核查同义表述或图表。",
            refs,
        )
    if draft.advice:
        lines = readings(pages)
        for item in draft.advice:
            if item.kind in ("scope", "ambiguity", "gap"):
                add("ai", "AI 建议 · " + KINDS[item.kind], item.question, grounded(item, lines))
    return findings
