"""Get the latest accessible PDF from the official PMC Open Data bucket only."""

import re
from dataclasses import dataclass
from hashlib import md5
from urllib.parse import urlencode
from xml.etree import ElementTree

from .catalog import PMCID, clean_text, summaries
from .online_http import (
    DOWNLOAD_TIMEOUT,
    MAX_PDF_DOWNLOAD_BYTES,
    PMC_FILES,
    OnlineError,
    get,
    metadata,
)


@dataclass
class Download:
    pdf: bytes
    title: str
    authors: list[str]
    year: int | None
    version: int
    license: str
    doi: str = ""
    journal: str = ""


def _version(pmcid: str) -> int:
    args = urlencode({"list-type": 2, "prefix": pmcid + ".", "delimiter": "/", "max-keys": 100})
    listing = get(PMC_FILES, "/?" + args)
    if b"<!DOCTYPE" in listing:
        raise OnlineError("PMC 文件目录无效。")
    try:
        root = ElementTree.fromstring(listing)
    except ElementTree.ParseError:
        raise OnlineError("PMC 文件目录无效。") from None
    if root.findtext("{*}IsTruncated") != "false":
        raise OnlineError("PMC 文件版本信息不完整。")
    versions = []
    for node in root.findall("{*}CommonPrefixes/{*}Prefix"):
        match = re.fullmatch(re.escape(pmcid) + r"\.([1-9][0-9]{0,5})/", node.text or "")
        if match:
            versions.append(int(match[1]))
    if not versions:
        raise OnlineError("PMC 暂无开放全文，请打开原文查看。")
    return max(versions)


def download(pmcid: str) -> Download:
    if not re.fullmatch(PMCID, pmcid):
        raise ValueError("请检查 PMC 编号。")
    version = _version(pmcid)
    name = f"{pmcid}.{version}"
    stem = f"/{name}/{name}"
    record = metadata(PMC_FILES, stem + ".json")
    if record.get("pmcid") != pmcid or record.get("version") != version:
        raise OnlineError("PMC 文献版本不一致，请重新检索。")
    if record.get("is_retracted"):
        raise OnlineError("PMC 已标记这篇论文撤稿，请打开原文核对。")
    if record.get("is_pmc_openaccess") is not True:
        raise OnlineError("该文献未列入 PMC 开放获取子集，请打开原文查看。")

    # Never follow an upstream-supplied URL. Compare the identifier and use only
    # the published file checksum to verify transfer integrity, not authentication.
    path = stem + ".pdf"
    reference = re.escape("s3://pmc-oa-opendata" + path)
    checksum = re.fullmatch(reference + r"\?md5=([a-fA-F0-9]{32})", str(record.get("pdf_url", "")))
    if not checksum:
        raise OnlineError("PMC 未提供可核对的开放 PDF，请打开原文查看。")
    pdf = get(PMC_FILES, path, limit=MAX_PDF_DOWNLOAD_BYTES, timeout=DOWNLOAD_TIMEOUT)
    if (
        not pdf.startswith(b"%PDF-")
        or md5(pdf, usedforsecurity=False).hexdigest() != checksum[1].lower()
    ):
        raise OnlineError("PDF 文件校验未通过，未入库。请重新下载。")

    # Bibliographic enrichment is optional. Only trust metadata tied to the same record.
    title = clean_text(record.get("title"))
    authors = []
    year = None
    try:
        details = summaries([pmcid[3:]], available=True)
    except OnlineError:
        details = []
    if details:
        item = details[0]
        if item.doi and record.get("doi") and item.doi != str(record["doi"]).lower():
            raise OnlineError("PMC 书目信息与下载文件不一致，请打开原文核对。")
        title = title or item.title
        authors = item.authors
        year = int(item.year) if item.year else None
    return Download(
        pdf,
        title,
        authors,
        year,
        version,
        clean_text(record.get("license_code"), 80),
        details[0].doi if details else "",
        details[0].journal if details else "",
    )
