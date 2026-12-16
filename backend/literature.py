"""PDF ingestion, page previews, and conservative, traceable measurement candidates."""

import re
from contextlib import closing
from hashlib import sha256
from io import BytesIO
from math import isfinite
from threading import Lock
from uuid import uuid4

import pypdfium2 as pdf

from .pdf_text import page_text
from .tables import MAX_LINE, Reading, selected_cell, table_readings
from .units import MEASUREMENT, UNIT_END, UNITS, value_key

MAX_PDF_BYTES = 256 * 1024**2
MAX_PAGES = 100
MAX_CHARS = 1_000_000
MAX_CANDIDATES = 200
MAX_PREVIEW_EDGE = 1600
# PDFium calls (even for different documents) cannot overlap in a single process.
_pdf_lock = Lock()


def paper_key(data: bytes) -> str:
    return "PAPER-" + sha256(data).hexdigest()[:24]


def parse_pdf(data: bytes, filename: str, *, is_demo: bool = False) -> tuple[dict, list[str]]:
    if not data.startswith(b"%PDF-"):
        raise ValueError("文件没有 PDF 标识，请选择有效的 PDF。")
    pages = []
    total = 0
    try:
        with _pdf_lock, pdf.PdfDocument(data) as document:
            if pdf.raw.FPDF_GetSecurityHandlerRevision(document) != -1:
                raise ValueError("请先提供未加密的 PDF。")
            if not 1 <= len(document) <= MAX_PAGES:
                raise ValueError(f"请提供 1 至 {MAX_PAGES} 页的 PDF。")
            meta = document.get_metadata_dict()
            for i in range(len(document)):
                with closing(document[i]) as page, closing(page.get_textpage()) as textpage:
                    total += textpage.count_chars()
                    if total > MAX_CHARS:
                        raise ValueError("文档文字过多，请按章节拆分后再导入。")
                    pages.append(page_text(textpage))
    except pdf.PdfiumError as exc:
        raise ValueError("无法解析 PDF，请检查文件是否加密或损坏。") from exc
    if not any(pages):
        raise ValueError("未发现可提取的文字，请先对扫描件进行 OCR。")
    paper_id = paper_key(data)
    authors = [name.strip() for name in re.split("[;；]", meta.get("Author", "")) if name.strip()]
    # CreationDate can be the date of a scan or re-export, not the publication year.
    return {
        "schema_version": "1.0",
        "paper_id": paper_id,
        "title": meta.get("Title", "").strip() or filename or "未命名文献",
        "authors": authors,
        "year": None,
        "storage_ref": f"/api/papers/{paper_id}/pdf",
        "status": "parsed",
        "is_demo": is_demo,
        "page_count": len(pages),
    }, pages


def page_png(data: bytes, page_number: int) -> bytes:
    with _pdf_lock, pdf.PdfDocument(data) as document:
        if not 1 <= page_number <= len(document):
            raise ValueError("页码超出文献范围。")
        with closing(document[page_number - 1]) as page:
            width, height = page.get_size()
            if not (isfinite(width) and isfinite(height) and min(width, height) > 0):
                raise ValueError("该页尺寸无效，无法生成预览。")
            scale = MAX_PREVIEW_EDGE / max(width, height)
            output = BytesIO()
            with closing(page.render(scale=scale)) as bitmap:
                bitmap.to_pil().save(output, format="PNG")
            return output.getvalue()


_FIGURE = re.compile(r"^(?:fig(?:ure)?\.?\s*\d|图\s*\d)", re.IGNORECASE)


_AUTHOR_ENTRY = re.compile(
    r"^\d+\s+(?:[A-Z]\.\s+)+[A-Z][a-zA-Z'’-]+(?:,\s+[A-Z]\.| et al\.| and [A-Z]\.|$)"
)


def parameter(name, label, value, unit, evidence, notes="") -> dict:
    return {
        "schema_version": "1.0",
        "parameter_id": "PARAM-" + uuid4().hex[:16],
        "name": name,
        "display_name": label,
        "value_text": value,
        "unit": unit,
        "condition_context": evidence[0]["quote"],
        "evidence": evidence,
        "verification_status": "pending_review",
        "notes": notes,
    }


def _readings(text: str):
    for raw in text.splitlines():
        quote = raw.strip()
        if len(quote) > MAX_LINE:
            continue
        location = "图注" if _FIGURE.match(quote) else "页面文本"
        # A tab can separate two columns. Do not pair a number with the next cell.
        for field in quote.split("\t"):
            for match in MEASUREMENT.finditer(field):
                name = match.lastgroup
                unit = match[name]
                # Bibliography entries can start with a number and an author's initial.
                if not match.start() and len(unit) == 1 and _AUTHOR_ENTRY.match(field):
                    continue
                yield Reading(name, match["number"], unit, quote, location)
    yield from table_readings(text)


def extract_candidates(paper_id: str, pages: list[str]) -> list[dict]:
    """Keep the source line for each match. Never synthesize a quote."""
    found = {}
    for page, text in enumerate(pages, 1):
        for reading in _readings(text):
            key = (reading.name, value_key(reading.value), reading.unit)
            if key not in found and len(found) >= MAX_CANDIDATES:
                continue
            _, evidence = found.setdefault(key, (reading.value, []))
            item = {
                "paper_id": paper_id,
                "page": page,
                "location": reading.location,
                "quote": reading.quote,
            }
            if len(evidence) < 10 and item not in evidence:
                evidence.append(item)

    candidates = []
    for (name, normalized, unit), (value, evidence) in found.items():
        differs = any(n == name and u == unit and v != normalized for n, v, u in found)
        note = "同类量有不同数值，可能对应不同条件，请核对原文。" if differs else ""
        candidates.append(parameter(name, UNITS[name][0], value, unit, evidence, note))
    return candidates


def manual_candidate(
    paper_id: str,
    pages: list[str],
    page: int,
    quote: str,
    display_name: str,
    value_text: str,
    unit: str,
) -> dict:
    if not 1 <= page <= len(pages):
        raise ValueError("页码超出文献范围。")
    if quote not in pages[page - 1]:
        raise ValueError("引文与所选页不一致，请直接复制该页文字。")
    value_pattern = re.escape(value_text)
    if value_text[0].isdigit():
        value_pattern = r"(?<![\d.+−±-])" + value_pattern
    if value_text[-1].isdigit():
        value_pattern += r"(?!\d|\.\d)"
    if not re.search(value_pattern, quote):
        raise ValueError("参数值必须出现在引文中。")
    location = "人工摘录"
    if unit and not re.search(value_pattern + r"[^\S\t\r\n]*" + re.escape(unit) + UNIT_END, quote):
        cell = selected_cell(pages[page - 1], quote, value_text, unit)
        if cell is None:
            raise ValueError("请核对引文中的数值与单位。")
        location = cell.location
    evidence = [{"paper_id": paper_id, "page": page, "location": location, "quote": quote}]
    return parameter("manual", display_name, value_text, unit, evidence, "人工补录，待核验。")
