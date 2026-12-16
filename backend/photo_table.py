"""Recover a rectangular set of readings from local OCR boxes without filling gaps."""

import math
import re
import unicodedata
from dataclasses import dataclass
from itertools import pairwise
from statistics import median

MAX_COLUMNS = 12
MAX_ROWS = 200
NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
EXPONENT = re.compile(r"(.+?)\s*[×xX·*]\s*10\s*(\^[+-]?[0-9]+|[+-][0-9]+|[⁺⁻]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)")
# Thin spaces can separate groups of three on either side of the decimal.
GROUPED = re.compile(
    r"[+-]?(?:[0-9]{1,3}(?: [0-9]{3})+|[0-9]+)(?:\.[0-9]{3}(?: [0-9]{3})* [0-9]{1,3}|\.[0-9]+)?"
)


def numeric_text(raw):
    # Preserve spelling and significant zeros. A decimal comma, an ambiguous
    # letter or a unit in a cell needs explicit review rather than guessing.
    text = raw.strip().replace("−", "-").replace("－", "-")
    suffix = ""
    if match := EXPONENT.fullmatch(text):
        suffix = "e" + match[2].lstrip("^").translate(SUPERSCRIPTS)
        text = match[1]
    # NFKC would turn ambiguous 10² into 102 and ③ into 3.
    text = re.sub(r"[０-９＋．Ｅｅ]", lambda m: unicodedata.normalize("NFKC", m[0]), text)
    text = re.sub(r"[\u00a0\u2009\u202f]", " ", text)
    if GROUPED.fullmatch(text):
        text = text.replace(" ", "")
    if suffix and not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", text):
        return raw.strip()
    return text + suffix


def is_number(text):
    return bool(NUMBER.fullmatch(text)) and math.isfinite(float(text))


@dataclass
class Cell:
    text: str
    score: float
    x: float
    y: float
    height: float
    width: float
    slope: float | None
    ambiguous: bool = False

    @classmethod
    def read(cls, raw):
        text, score, box = raw
        x, y = zip(*box)
        dx = (x[1] + x[2] - x[0] - x[3]) / 2
        dy = (y[1] + y[2] - y[0] - y[3]) / 2
        h = max(1, (y[2] + y[3] - y[0] - y[1]) / 2)
        return cls(
            text.strip(), score, sum(x) / 4, sum(y) / 4, h, dx, dy / dx if dx >= 1.5 * h else None
        )

    @property
    def number(self):
        return is_number(numeric_text(self.text))


def _lines(cells):
    # Align rows before sorting. Printed lines in slanted photos frequently arrive
    # in reverse column order. A median ignores a few badly detected corners.
    angles = [c.slope for c in cells if c.slope is not None and abs(c.slope) < 0.4]
    slope = median(angles) if angles else 0
    for c in cells:
        c.x, c.y = c.x + slope * c.y, c.y - slope * c.x
    height = median(c.height for c in cells)
    lines = []
    for cell in sorted(cells, key=lambda c: c.y):
        if not lines or cell.y - median(c.y for c in lines[-1]) > height * 0.65:
            lines.append([])
        lines[-1].append(cell)
    for line in lines:
        line.sort(key=lambda c: c.x)
        # OCR confidence describes the text inside a box, not whether the box
        # includes a digit from the next column or spans two rows.
        for cell in line:
            cell.ambiguous = cell.height > height * 1.5
        for left, right in pairwise(line):
            overlap = left.x + left.width / 2 - (right.x - right.width / 2)
            if overlap > 0.06 * min(left.width, right.width):
                left.ambiguous = right.ambiguous = True
    return lines


def _align(line, centers):
    slots = [[] for _ in centers]
    for c in line:
        i = min(range(len(centers)), key=lambda j: abs(c.x - centers[j]))
        slots[i].append(c)
    return slots


def _anchors(lines, numeric, header):
    # Prefer a complete row. A wider, regular header can expose an entirely
    # empty column. It can also disambiguate a split OCR box within a column.
    anchor = max(
        (lines[i] for i in numeric), key=lambda line: (sum(c.number for c in line), len(line))
    )
    centers = [c.x for c in anchor]
    if len(header) >= 2 and len(header) != len(centers) and not any(c.number for c in header):
        positions = [c.x for c in header]
        gaps = [b - a for a, b in pairwise(positions)]
        if min(gaps) > 0.5 * median(gaps) and all(
            min(abs(c.x - x) for x in positions) < 0.4 * min(gaps)
            for i in numeric
            for c in lines[i]
        ):
            return positions
    return centers


def compare_readings(first, second):
    # Choose one intact reading. Do not mix cells from incompatible layouts.
    if len(first["columns"]) != len(second["columns"]) or len(first["rows"]) != len(second["rows"]):
        first["warnings"].append("两次识别的行列数不同，请检查错位或漏行。")
        return first

    def quality(result):
        numeric = sum(is_number(x) for row in result["rows"] for x in row)
        return numeric, -len(result["uncertain"])

    best = max((first, second), key=quality)
    changes = {
        (r, c)
        for r, row in enumerate(first["rows"])
        for c, value in enumerate(row)
        if value != second["rows"][r][c]
    }
    # Preserve review flags even if the alternative has a higher score.
    uncertain = changes | {tuple(p) for res in (first, second) for p in res["uncertain"]}
    heads = {i for i, col in enumerate(first["columns"]) if col != second["columns"][i]}
    result = dict(best)
    result["uncertain"] = [list(p) for p in sorted(uncertain)]
    result["review_headers"] = sorted(
        heads | set(first["review_headers"]) | set(second["review_headers"])
    )
    result["warnings"] = list(best["warnings"])
    if changes or heads:
        result["warnings"].append("两次识别有差异，请核对标记项。")
    return result


class JoinedRows(ValueError):
    """Multiple decimal values in a single bounding box on every line."""

    def __init__(self, lines):
        super().__init__("列间距过小，请拍清完整表格或手动录入。")
        self.lines = lines

    def check(self, result):
        rows = result["rows"]
        # A second detection can distinguish the columns. Never split a digit
        # string ourselves or accept different digits or a missing row.
        if ["".join(row) for row in rows] != self.lines or not all(
            is_number(s) for row in rows for s in row
        ):
            raise self
        result["uncertain"] = [[i, j] for i, row in enumerate(rows) for j in range(len(row))]
        result["warnings"].append("初次识别时列有粘连，请逐行核对分列和小数点。")
        return result


def reconstruct(raw):
    if len(raw) > (MAX_ROWS + 2) * MAX_COLUMNS:
        raise ValueError("图片内容过多，请分表拍摄。")
    cells = [Cell.read(item) for item in raw if item[0].strip()]
    if not cells:
        raise ValueError("没有识别到文字，请拍清表格或手动录入。")
    lines = _lines(cells)
    numeric = [i for i, line in enumerate(lines) if sum(c.number for c in line) >= 2]
    if not numeric:
        if 2 <= len(lines) <= MAX_ROWS and all(len(line) == 1 for line in lines):
            joined = ["".join(numeric_text(line[0].text).split()) for line in lines]
            if all(s.count(".") > 1 and re.fullmatch(r"[0-9.+-]+", s) for s in joined):
                raise JoinedRows(joined)
        raise ValueError("没有定位到两列数值，请拍清完整表格或手动录入。")
    first, last = numeric[0], numeric[-1]
    # A lone value in an otherwise textual header can be a unit exponent
    # or an OCR confusion such as O / 0. Retain sparse numeric rows.
    while first > 0 and any(c.number for c in lines[first - 1]):
        if sum(not c.number for c in lines[first - 1]) >= 2:
            break
        first -= 1
    while last + 1 < len(lines) and any(c.number for c in lines[last + 1]):
        last += 1
    if last - first + 1 > MAX_ROWS:
        raise ValueError("行数超过 200，请分表拍摄。")
    warnings = []
    header = lines[first - 1] if first else []
    centers = _anchors(lines, numeric, header)
    if len(centers) > MAX_COLUMNS:
        raise ValueError("列数超过 12，请分表拍摄。")
    heads = _align(header, centers)
    if first >= 2 and not all(heads):
        above = _align(lines[first - 2], centers)
        if sum(bool(group) for group in above) >= 2 and not any(c.number for c in lines[first - 1]):
            heads = [top + low for top, low in zip(above, heads, strict=True)]
    if sum(bool(group) for group in heads) < 2:
        heads = [[] for _ in centers]
    columns = [" ".join(c.text for c in group) for group in heads]
    suspect = [
        i
        for i, (col, group) in enumerate(zip(columns, heads, strict=True))
        if (
            not col
            or len(group) != 1
            or group[0].score < 0.95
            or re.search(
                r"^(?:[0-9]+(?:\s*[（(]|$))|(?:温度|temperature).*[（(]\s*C\s*[)）]",
                col,
                re.IGNORECASE,
            )
            or col.count("(") != col.count(")")
            or col.count("（") != col.count("）")
            or columns.count(col) > 1
        )
    ]
    if not any(columns):
        warnings.append("未定位到列名，请检查首行是否为表头。")
    elif suspect:
        warnings.append("请核对标记列的名称、单位和符号。")

    rows, uncertain = [], []
    heights = []
    for r, line in enumerate(lines[first : last + 1]):
        heights.append(median(c.y for c in line))
        row = []
        for j, group in enumerate(_align(line, centers)):
            original = " ".join(c.text for c in group)
            value = numeric_text(original) if len(group) == 1 else original
            if (
                len(group) != 1
                or group[0].score < 0.95
                or group[0].ambiguous
                or not is_number(value)
                or original != value
            ):
                uncertain.append([r, j])
            row.append(value)
        rows.append(row)
    intervals = [b - a for a, b in pairwise(heights)]
    if intervals and max(intervals) > 1.6 * median(intervals):
        warnings.append("行距不均，请检查是否有漏行。")
    if uncertain:
        warnings.append("标记的单元格需要核对，缺失值未补零。")
    return {
        "columns": columns,
        "rows": rows,
        "uncertain": uncertain,
        "review_headers": suspect,
        "warnings": warnings,
    }
