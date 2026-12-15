"""On-demand coordinates of saved evidence on a rendered original PDF page."""

from collections import defaultdict
from contextlib import closing
from math import isfinite

import pypdfium2 as pdf

from .literature import _pdf_lock
from .pdf_text import indexed_text, raw_line_indices
from .review_report import quote_spans


def _merge(boxes):
    """Combine adjacent fragments on a baseline without bridging a column gap."""
    merged = []
    for left, bottom, right, top in boxes:
        if not all(map(isfinite, (left, bottom, right, top))) or left >= right or bottom >= top:
            continue
        if merged:
            x0, y0, x1, y1 = merged[-1]
            overlap = min(y1, top) - max(y0, bottom)
            gap = max(left - x1, x0 - right)
            if overlap >= 0.4 * min(y1 - y0, top - bottom) and gap <= max(y1 - y0, top - bottom):
                merged[-1] = min(x0, left), min(y0, bottom), max(x1, right), max(y1, top)
                continue
        merged.append((left, bottom, right, top))
    return merged


def _boxes(textpage, converter, indices, start, end):
    if start >= end or end > len(indices):
        return []
    first, last = indices[start], indices[end - 1]
    count = textpage.count_rects(first, last - first + 1)
    boxes = _merge(textpage.get_rect(i) for i in range(count))
    result = []
    for left, bottom, right, top in boxes:
        # The same PDFium page transform as the PNG accounts for crop and rotation.
        x0, y0 = converter.to_bitmap(left, top)
        x1, y1 = converter.to_bitmap(right, bottom)
        x0, x1 = max(0, min(x0, x1)), min(10000, max(x0, x1))
        y0, y1 = max(0, min(y0, y1)), min(10000, max(y0, y1))
        if x1 > x0 and y1 > y0:
            result.append([x0, y0, x1 - x0, y1 - y0])
    return result


def _compact(text):
    # Table layout and PDF line breaks can replace spaces with tabs or newlines.
    return "".join(text.split())


def _line_starts(text):
    # A short figure label such as "300 mV" also occurs inside "-300 mV".
    # Rule-derived evidence is a whole line, including when two panels repeat it.
    starts = defaultdict(list)
    cursor = 0
    for line in text.splitlines():
        key = _compact(line)
        if key:
            # Keep internal spaces. "2 5 ms" and "25 ms" are different evidence.
            starts[line.strip()].append(cursor)
            cursor += len(key)
    return starts


def page_anchors(data, number, parameters):
    """Return only geometry, keyed by parameter and saved evidence index."""
    anchors = []
    with _pdf_lock, pdf.PdfDocument(data) as doc:
        if not 1 <= number <= len(doc):
            raise ValueError("页码超出文献范围。")
        with closing(doc[number - 1]) as page, closing(page.get_textpage()) as textpage:
            text, offsets = indexed_text(textpage)
            indices = [i for char, i in zip(text, offsets) if not char.isspace()]
            plain = _compact(text)
            starts = _line_starts(text)
            # Integer units are 1/100 of a percent, independent of viewport and zoom.
            converter = pdf.PdfPosConv(page, (0, 0, 10000, 10000, 0))
            for item in parameters:
                for index, ref in enumerate(item["evidence"]):
                    if ref["page"] != number:
                        continue
                    key = _compact(ref["quote"])
                    if not key:
                        continue
                    quote = ref["quote"].strip()
                    whole = starts.get(quote)
                    mapping = indices
                    positions = None
                    if ref["location"] in ("页面文本", "图注"):
                        positions = whole
                    elif ref["location"] == "研读摘录" and whole and text.count(quote) == 1:
                        # A heading may also be reprinted with different line breaks.
                        positions = whole
                        if whole[0] + len(key) > len(indices):
                            mapping = raw_line_indices(textpage, quote)
                            positions = [0]
                    if not positions:
                        start = plain.find(key)
                        if start < 0 or plain.find(key, start + 1) >= 0:
                            continue  # Never choose between ambiguous fragments.
                        positions = [start]
                    spans = quote_spans(item, ref)
                    occurrences = []
                    for start in positions:
                        lines = _boxes(textpage, converter, mapping, start, start + len(key))
                        if not lines:
                            continue
                        readings = []
                        cursor = start
                        for span in spans:
                            stop = cursor + len(_compact(span.value))
                            if span.fill:
                                readings.extend(_boxes(textpage, converter, mapping, cursor, stop))
                            cursor = stop
                        occurrences.append({"lines": lines, "readings": readings})
                    if occurrences:
                        anchors.append(
                            {"id": item["parameter_id"], "index": index, "occurrences": occurrences}
                        )
    return anchors
