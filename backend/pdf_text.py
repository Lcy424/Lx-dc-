"""Decode legacy scientific fonts without modifying the stored PDF."""

import ctypes
import re
from dataclasses import dataclass
from itertools import pairwise
from statistics import median

import pypdfium2 as pdf

from .tables import CAPTION, END, MAX_HEADER_LINES, MAX_LINE, group_label, header_unit
from .units import UNIT, UNIT_END, VALUE

# Only inspect characters with a known legacy encoding. Never fold case across the page.
_SUSPECT = re.compile(
    r"[\x01-\x08\uf02d\uf057\uf06d\uf0b0\uf0b1\uf0b4]|[8˝](?=C)|m(?![A-Za-z])"
    r"|(?<![A-Za-z])[aW](?![A-Za-z])|(?<![A-Za-z])m(?=(?:[mMgALs]|mol)\b)|’|(?<=\d)!"
)
_SYMBOL = dict(zip("\uf02d\uf057\uf06d\uf0b0\uf0b1\uf0b4", "−Ωμ°±×", strict=True))


def _off_page_gap(page, raw, start, offset, suffix):
    """Resume only after whole, demonstrably off-page lines and an exact unique tail."""
    end = len(raw) - len(suffix)
    if (
        end <= start
        or (start and raw[start - 1] != "\n")
        or raw[end - 1] != "\n"
        or not raw.endswith(suffix)
        or raw.find(suffix, start) != end
        or not suffix.strip()
    ):
        return None
    left, bottom, right, top = page.page.get_bbox()
    for char in raw[start:end]:
        if not char.isspace():
            x0, y0, x1, y1 = page.get_charbox(offset)
            if not (x1 < left or x0 > right or y1 < bottom or y0 > top):
                return None
        offset += 2 if ord(char) > 0xFFFF else 1
    return end, offset


def _indices(page, text):
    """Translate Python offsets to PDFium UTF-16 indices, only while text agrees."""
    count = page.count_chars()
    if count == len(text) and not re.search(r"[\U00010000-\U0010ffff]", text):
        return range(count)
    raw = page.get_text_range().replace("\ufffe", "\x02")
    if len(raw.encode("utf-16-le")) != count * 2:
        return []
    # Bounded text can omit generated line breaks near superscripts, or exclude
    # off-page material. Never guess indices beyond an unexplained mismatch.
    positions = []
    j = offset = 0
    for ch in text:
        while ch != "\r" and raw.startswith("\r\n", j):
            j += 2
            offset += 2
        if j >= len(raw) or raw[j] != ch:
            resume = _off_page_gap(page, raw, j, offset, text[len(positions) :])
            if resume is None:
                break
            j, offset = resume
        positions.append(offset)
        j += 1
        offset += 2 if ord(ch) > 0xFFFF else 1
    return positions


def _outside_clip(obj):
    """Exclude objects wholly outside a simple PDF clipping path.

    PDFium's text layer can include the rest of a page embedded as a figure.
    Object bounds and clip coordinates are in the same local coordinate system.
    Keep partially visible text and unfamiliar clip shapes.
    """
    clip = pdf.raw.FPDFPageObj_GetClipPath(obj)
    if not clip or pdf.raw.FPDFClipPath_CountPaths(clip) != 1:
        return False
    count = pdf.raw.FPDFClipPath_CountPathSegments(clip, 0)
    if count not in (4, 5):
        return False
    bounds = [ctypes.c_float() for _ in range(4)]
    if not pdf.raw.FPDFPageObj_GetBounds(obj, *(ctypes.byref(v) for v in bounds)):
        return False
    x, y = ctypes.c_float(), ctypes.c_float()
    xs, ys = [], []
    for i in range(count):
        segment = pdf.raw.FPDFClipPath_GetPathSegment(clip, 0, i)
        if not segment or pdf.raw.FPDFPathSegment_GetType(segment) not in (
            pdf.raw.FPDF_SEGMENT_MOVETO,
            pdf.raw.FPDF_SEGMENT_LINETO,
        ):
            return False
        if not pdf.raw.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y)):
            return False
        xs.append(x.value)
        ys.append(y.value)
    left, bottom, right, top = (v.value for v in bounds)
    return right < min(xs) or left > max(xs) or top < min(ys) or bottom > max(ys)


def _mask_clipped(page, text, indices):
    # Check whole words, not isolated digits. A mask keeps subsequent character
    # offsets valid for glyph decoding and table geometry.
    cache = {}

    def hidden(i):
        if i >= len(indices):
            return False
        obj = pdf.raw.FPDFText_GetTextObject(page, indices[i])
        if not obj:
            return False
        key = ctypes.addressof(obj.contents)
        if key not in cache:
            cache[key] = _outside_clip(obj)
        return cache[key]

    def mask(match):
        if all(hidden(i) for i in range(match.start(), match.end())):
            return " " * len(match[0])
        return match[0]

    return re.sub(r"\S+", mask, text)


def raw_line_indices(page, quote):
    """Independently map a unique, unclipped line after a bounded-text index gap."""
    raw = page.get_text_range().replace("\ufffe", "\x02")
    indices = _indices(page, raw)
    if len(indices) != len(raw):
        return []
    visible = _mask_clipped(page, raw, indices)
    if visible.count(quote) != 1 or not any(line.strip() == quote for line in visible.splitlines()):
        return []
    start = visible.index(quote)
    return [indices[start + i] for i, char in enumerate(quote) if not char.isspace()]


def _font(page, i):
    buf = ctypes.create_string_buffer(256)
    flags = ctypes.c_int()
    size = pdf.raw.FPDFText_GetFontInfo(page, i, buf, len(buf), ctypes.byref(flags))
    return buf.value.split(b"+")[-1] if 0 < size <= len(buf) else b""


def _math_glyph(page, i, char, following):
    # The same control code in different subsets can be a minus, a degree or
    # another symbol. Check the glyph's ink box, including its height relative to C.
    left, bottom, right, top = page.get_charbox(i)
    height = top - bottom
    if height <= 0:
        return char
    aspect = (right - left) / height
    if (
        following.startswith("C")
        and 0.8 < aspect < 1.2
        and pdf.raw.FPDFText_GetUnicode(page, i + 1) == ord("C")
    ):
        _, base, _, cap = page.get_charbox(i + 1)
        if bottom > (base + cap) / 2 and height < (cap - base) / 2:
            return "°"
    if char < " " and aspect > 6:
        return "−"
    if char == "\x01" and 1.4 < aspect < 1.7 and following.lstrip()[:1].isdigit():
        return "≈"
    if char == "!" and 2 < aspect < 3 and following[:1].isdigit():
        return "→"
    return char


def _glyph_points(page, i, char):
    obj = pdf.raw.FPDFText_GetTextObject(page, i)
    if not obj:
        return []
    font = pdf.raw.FPDFTextObj_GetFont(obj)
    path = pdf.raw.FPDFFont_GetGlyphPath(font, ord(char), 1) if font else None
    count = pdf.raw.FPDFGlyphPath_CountGlyphSegments(path) if path else 0
    if not 3 <= count <= 256:
        return []
    points = []
    x, y = ctypes.c_float(), ctypes.c_float()
    for j in range(count):
        segment = pdf.raw.FPDFGlyphPath_GetGlyphPathSegment(path, j)
        if not segment or not pdf.raw.FPDFPathSegment_GetPoint(
            segment, ctypes.byref(x), ctypes.byref(y)
        ):
            return []
        points.append((x.value, y.value, pdf.raw.FPDFPathSegment_GetType(segment)))
    return points


def _micro_prefix(points):
    """A printed μ has a left descender and two arms above the baseline.

    Use the font outline in em units, independent of the surrounding text's
    rotation and vertical position. A plain m has no such descender.
    """
    if not points:
        return False
    xs, ys, _ = zip(*points, strict=True)
    left, right = min(xs), max(xs)
    bottom, top = min(ys), max(ys)
    width, height = right - left, top - bottom
    if not 0 < width < height or bottom >= -height / 6 or top <= height / 2:
        return False
    tails = [x for x, y, _ in points if y < -height / 8]
    tips = [x for x, y, _ in points if y > top - height / 8]
    return (
        max(tails) < left + width / 2
        and min(tips) < left + width / 3
        and max(tips) > right - width / 3
    )


def _capital_m(page, i, char):
    """A printed M has two long, straight strokes descending to its centre.

    Some small-caps fonts report a lowercase character for that glyph. Do not
    infer concentration from the font name or from the surrounding article.
    """
    points = _glyph_points(page, i, char)
    if not points:
        return False

    xs, ys, _ = zip(*points, strict=True)
    left, base = min(xs), min(ys)
    w, h = max(xs) - left, max(ys) - base
    if w <= 0 or h <= 0:
        return False
    sides = set()
    for a, b in pairwise(points):
        if b[2] != pdf.raw.FPDF_SEGMENT_LINETO:
            continue
        low, high = sorted((a, b), key=lambda p: p[1])
        if (
            high[1] - low[1] > h / 2
            and low[1] < base + h / 3
            and left + w / 3 < low[0] < left + 2 * w / 3
            and abs(high[0] - low[0]) > w / 6
        ):
            sides.add(high[0] > low[0])
    return len(sides) == 2


def _decode(page, i, char, preceding, following):
    if pdf.raw.FPDFText_GetUnicode(page, i) != ord(char):
        return char
    if char == "\x02" and pdf.raw.FPDFText_IsHyphen(page, i) == 1:
        return "-"
    font = _font(page, i)
    if font in (b"Symbol", b"SymbolMT"):
        return _SYMBOL.get(char, char)
    if font == b"AdvPS_GRTU":
        return {"W": "Ω", "m": "μ", "a": "α"}.get(char, char)
    if char == "m" and re.search(r"(?:\d|[\[(,/])\s*[μµumnp]?$", preceding):
        if following.startswith(("m", "M", "g", "A", "L", "s")):
            return "μ" if _micro_prefix(_glyph_points(page, i, char)) else char
        return "M" if _capital_m(page, i, char) else char
    if font == b"AdvPi1" and char == "’":
        return "′"
    if font == b"AdvSCAS" and char == "\x01" and re.match(r" *\d{4}\b", following):
        return "©"
    if char in "8˝" or font == b"AdvP4C4E74":
        return _math_glyph(page, i, char, following)
    return char


@dataclass
class _Cell:
    text: str
    left: float
    right: float
    bottom: float

    @property
    def center(self):
        return (self.left + self.right) / 2


def _layout_rows(page, indices, offset, line):
    """Separate visually spaced cells, keeping normal word spaces within a label."""
    words = []
    heights = []
    for token in re.finditer(r"\S+", line):
        left, bottom, _, top = page.get_charbox(indices[offset + token.start()])
        _, _, right, _ = page.get_charbox(indices[offset + token.end() - 1])
        if right < left:
            return []
        # In fixed-width text the ink gap before "(unit)" includes the
        # bearings of both letters. Discount one actual space, never a gap
        # generated by PDFium between separately positioned table cells.
        space = 0.0
        before = token.start() - 1
        if (
            before > 0
            and line[before] == " "
            and not line[before - 1].isspace()
            and token[0].startswith(("(", "[", "（"))
            and header_unit(token[0])
        ):
            index = indices[offset + before]
            if pdf.raw.FPDFText_IsGenerated(page, index) == 0:
                start, _, end, _ = page.get_charbox(index)
                space = max(0.0, end - start)
        words.append((_Cell(token[0], left, right, bottom), space))
        heights.append(top - bottom)
    if not words:
        return []
    gap = max(4.0, median(heights))
    rows = [[words[0][0]]]
    for word, space in words[1:]:
        prev = rows[-1][-1]
        if word.left < prev.left:
            # PDFium can concatenate physical rows without inserting a CRLF.
            if prev.bottom - word.bottom < gap:
                return []
            rows.append([word])
        elif word.left - prev.right - space >= gap:
            rows[-1].append(word)
        else:
            prev.text += " " + word.text
            prev.right = word.right
    return rows


# Allow roughly one body-text character of horizontal drift (PDF points).
_COLUMN_SLACK = 8


def _overlaps(a, b):
    return a.left <= b.right + _COLUMN_SLACK and b.left <= a.right + _COLUMN_SLACK


def _aligned_row(columns, row):
    """Retain blanks in a sparse row only when each cell has a unique column."""
    if len(columns) == len(row):
        if all(_overlaps(a, b) for a, b in zip(columns, row, strict=True)):
            return "\t".join(cell.text for cell in row)
        return None
    if len(row) > len(columns):
        return None
    result = [""] * len(columns)
    last = -1
    for cell in row:
        hits = [i for i, col in enumerate(columns) if _overlaps(col, cell)]
        if len(hits) != 1 or hits[0] <= last:
            return None
        last = hits[0]
        result[last] = cell.text
    return "\t".join(result)


def _aligned_header(previous, row):
    """Bind wrapped headings to a column only in left-to-right reading order."""
    header = [""] * len(row)
    boundary = len(row)
    continuation = None
    used = 0
    for cells in reversed(previous):
        if not cells or cells[0].bottom <= row[0].bottom:
            break
        columns = [
            min(range(len(row)), key=lambda i: abs(row[i].center - cell.center)) for cell in cells
        ]
        if columns != sorted(set(columns)) or columns[-1] > boundary:
            break
        if any(
            not _overlaps(cell, row[i])
            and cell.text not in {")", "]", "）"}
            and not (i == boundary and continuation and _overlaps(cell, continuation))
            for i, cell in zip(columns, cells, strict=True)
        ):
            break
        # A superscript may split one heading into two adjacent fragments.
        boundary, continuation = columns[0], cells[0]
        for i, cell in zip(columns, cells, strict=True):
            header[i] = (cell.text + " " + header[i]).strip()
        used += 1
        if boundary == 0 and len(cells) > 1:
            break
    if used and any(header_unit(field) for field in header):
        return used, "\t".join(header)
    return 0, ""


def _table_layout(page, text, indices):
    """Preserve geometry in stored text with tabs. Never invent a missing value."""
    if not re.search(r"^(?:Tab|表)", text, re.IGNORECASE | re.MULTILINE):
        return text
    lines = text.split("\r\n")
    offset = 0
    previous = []
    start = None
    anchor = []
    for n, line in enumerate(lines):
        begin = offset
        if offset + len(line) > len(indices):
            break
        offset += len(line) + 2
        if CAPTION.match(line):
            start = n
            previous = []
            anchor = []
            continue
        if start is None:
            continue
        if END.match(line) or len(line) > MAX_LINE or (not anchor and n - start > MAX_HEADER_LINES):
            start = None
            continue
        rows = _layout_rows(page, indices, begin, line)
        cells = rows[0] if rows else []
        if len(cells) >= 2 and any(VALUE.fullmatch(cell.text) for cell in cells):
            if not anchor and header_unit(cells[0].text):
                anchor = cells
            if not anchor and previous:
                end = n
                block = previous
                if len(previous) > 1 and len(previous[-1]) == 1 and group_label(lines[n - 1]):
                    end -= 1
                    block = previous[:-1]
                last = block[-1]
                if (
                    len(last) > len(cells)
                    and last[0].bottom > cells[0].bottom
                    and any(header_unit(c.text) for c in last)
                    and _aligned_row(last, cells) is not None
                ):
                    # A vertically merged label can leave even the first row short.
                    anchor = last
                    lines[end - 1] = "\t".join(c.text for c in last)
                else:
                    used, header = _aligned_header(block, cells)
                    if used:
                        lines[end - used : end] = [None] * (used - 1) + [header]
                        anchor = cells
            if anchor:
                aligned = [_aligned_row(anchor, row) for row in rows]
                if None not in aligned:
                    lines[n] = "\r\n".join(aligned)
                    continue
        if anchor:
            if len(cells) == 1 and group_label(line):
                continue
            start = None
        else:
            previous.append(cells)
    return "\r\n".join(line for line in lines if line is not None)


def _temperature_breaks(page, text, indices):
    """A raised degree glyph can create a spurious CRLF on the same baseline."""

    def join(match):
        i, j = match.start() - 1, match.end(1) - 1
        if j >= len(indices):
            return match[0]
        _, base, right, top = page.get_charbox(indices[i])
        left, other_base, _, _ = page.get_charbox(indices[j])
        height = top - base
        if 0 <= left - right < 2 * height and abs(base - other_base) < height / 2:
            # Preserve offsets until table geometry has been read.
            return " " * len(match[0])
        return match[0]

    return re.sub(r"(?<=\d) *\r\n *(?=([°◦∘º˚] *C|℃))", join, text)


# PDFium can insert a blank after a narrowly set decimal point. Some journals
# also group *fractional* digits by threes. Never compact an entire page: the
# same blanks can be table boundaries, a list number or a sentence break.
_FRACTION = re.compile(
    r"(?<!\d)(?P<whole>\d{1,3}(?: \d{3}){1,3}|\d+)"
    r"(?P<point> ?\. ?)(?P<digits>\d+)(?: \d{1,3}(?!\d|\. ?\d))*"
)
_ORDINAL = re.compile(
    r"(?:\b(?:fig(?:ure)?|table|eq(?:uation)?|step|item|no|section|ref|part|sample)"
    r"\.?|[图表式第])\s*$",
    re.IGNORECASE,
)


def _tight_number(page, indices, start, end, dot=None):
    """Compare ink gaps to the local digit height, independent of the PDF scale."""
    left, base, right, top = page.get_charbox(indices[start])
    x, y, _, high = page.get_charbox(indices[end])
    height = min(top - base, high - y)
    if height <= 0 or abs(base - y) > height / 5 or x <= left:
        return False
    # A decimal point must be near the baseline and between the two digits.
    # A gap nearly as tall as a digit may separate adjacent table cells.
    if dot is not None:
        a, b, c, d = page.get_charbox(indices[dot])
        if abs(b - base) > height / 4 or d - b > height / 3 or not right <= a < c <= x:
            return False
        if a - right >= height * 0.8:
            return False
        right = c
    return 0 <= x - right < height * 0.8


def _reflow(text, indices, omit, spaces=()):
    if not omit:
        return text, indices
    # The character map is shared by the table layout and PDF highlights.
    return (
        "".join(" " if i in spaces else c for i, c in enumerate(text) if i not in omit),
        [pos for i, pos in enumerate(indices) if i not in omit],
    )


def _decimal_spacing(page, text, indices):
    omit = set()
    for match in _FRACTION.finditer(text):
        if " " not in match[0] or match.end() > len(indices):
            continue
        if _ORDINAL.search(text[max(0, match.start() - 24) : match.start()]):
            continue
        left, right = match.start("point") - 1, match.end("point")
        dot = text.index(".", left, right)
        spaces = [i for i in range(left + 1, right) if i != dot]
        if spaces and (
            not all(pdf.raw.FPDFText_IsGenerated(page, indices[i]) == 1 for i in spaces)
            or not _tight_number(page, indices, left, right, dot)
        ):
            continue
        omit.update(spaces)
        # Reject an entire sequence if a grouping blank is a real separator.
        gaps = [match.start() + i for i, c in enumerate(match["whole"]) if c == " "]
        if len(match["digits"]) == 3:
            gaps.extend(range(match.end("digits"), match.end(), 4))
        if all(
            pdf.raw.FPDFText_IsGenerated(page, indices[i]) == 1
            and _tight_number(page, indices, i - 1, i + 1)
            for i in gaps
        ):
            omit.update(gaps)
    return _reflow(text, indices, omit)


def _raised_exponents(page, text, indices):
    """A raised 2 or 3 after a length changes the dimension. Keep it with the unit."""
    omit = set()
    for m in re.finditer(r"(?<=\d) *(?:[nμµucm]?m)(\r\n)([23])(?!\d)", text):
        if m.end() <= len(indices):
            _, bottom, edge, top = page.get_charbox(indices[m.start(1) - 1])
            x, base, _, cap = page.get_charbox(indices[m.start(2)])
            height = top - bottom
            if (
                height > 0
                and -height / 4 < x - edge < height / 2
                and base > bottom + height / 2
                and cap > top
            ):
                omit.update(range(*m.span(1)))
    return _reflow(text, indices, omit)


_WRAPPED_DECIMAL = re.compile(r"(?<!\d)\d+\.\d+(?: ([mnμµu]?(?:mol|g)))?( *\r\n *)(?=\S)")
_UNIT_START = re.compile(UNIT.pattern + UNIT_END)


def _wrapped_units(page, text, indices):
    """Recover a decimal's unit on the next physical line in the same prose column."""
    omit = set()
    spaces = set()
    for m in _WRAPPED_DECIMAL.finditer(text):
        first = text.rfind("\n", 0, m.start()) + 1
        last, following = m.start(2) - 1, m.end(2)
        if following >= len(indices) or not any(c.isalpha() for c in text[first : m.start()]):
            continue
        # Test the complete unit, e.g. "mg" + "mL-1", not a mass followed
        # by a second unrelated unit. A lone initial is not sufficient.
        unit = _UNIT_START.match((m[1] + " " if m[1] else "") + text[following : following + 64])
        if not unit or len(unit[0]) <= len(m[1] or "") + 1:
            continue
        x, _, _, _ = page.get_charbox(indices[first])
        right, base, _, top = page.get_charbox(indices[last])
        left, below, _, _ = page.get_charbox(indices[following])
        height = top - base
        if (
            height > 0
            and abs(left - x) < 2 * height
            and right - left > 4 * height
            and height < base - below < 3.5 * height
        ):
            spaces.add(last + 1)
            omit.update(range(last + 2, following))
    return _reflow(text, indices, omit, spaces)


def indexed_text(page):
    """Decoded page before table reconstruction, with its PDFium character offsets."""
    text = page.get_text_bounded()
    indices = _indices(page, text)
    if indices:

        def decode(m):
            if m.start() >= len(indices):
                return m[0]
            return _decode(
                page,
                indices[m.start()],
                m[0],
                text[max(0, m.start() - 16) : m.start()],
                text[m.end() : m.end() + 8],
            )

        text = _mask_clipped(page, text, indices)
        text = _SUSPECT.sub(decode, text)
        text = _temperature_breaks(page, text, indices)
        text, indices = _decimal_spacing(page, text, indices)
        text, indices = _raised_exponents(page, text, indices)
        text, indices = _wrapped_units(page, text, indices)
    return text, indices


def page_text(page):
    text, indices = indexed_text(page)
    if indices:
        text = _table_layout(page, text, indices)
    return text.replace("\r\n", "\n").strip()
