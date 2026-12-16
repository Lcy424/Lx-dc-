"""Search PMC for available PDFs and Crossref for journal metadata."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html import unescape
from urllib.parse import quote, urlencode

from .online_http import CROSSREF, NCBI, Missing, OnlineError, metadata

PMCID = r"PMC[1-9][0-9]{0,11}"
_DOI = re.compile(r"10\.[0-9]{4,9}/[^\s\x00-\x1f\x7f?#\\\"<>]{1,230}", re.ASCII)
_LIMIT = 6
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff]")


def clean_text(value, size=500):
    if not isinstance(value, str):
        return ""
    plain = unescape(re.sub(r"</?[a-zA-Z][^<>]*>", "", value))
    text = " ".join(plain.split())[:size]
    # Invalid Unicode in one source field must not break the full JSON response.
    return re.sub(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]", "\ufffd", text)


def parse_doi(value):
    if not isinstance(value, str) or not value.isprintable() or not _DOI.fullmatch(value):
        return ""
    if any(part in (".", "..", "") for part in value.split("/")):
        return ""
    return value.lower()


def _rows(value):
    return value if isinstance(value, list) else []


@dataclass
class Entry:
    title: str
    authors: list[str]
    year: str
    journal: str
    doi: str
    pmcid: str = ""
    can_download: bool = False

    def display(self):
        names = ", ".join(self.authors[:3]) + (" 等" if len(self.authors) > 3 else "")
        return {
            "title": self.title,
            "authors": names,
            "year": self.year,
            "journal": self.journal,
            "doi": self.doi,
            "pmcid": self.pmcid,
            "can_download": self.can_download,
            "source": "PMC" if self.pmcid else "Crossref",
            "link": (
                f"https://pmc.ncbi.nlm.nih.gov/articles/{self.pmcid}/"
                if self.pmcid
                else "https://doi.org/" + quote(self.doi, safe="/")
            ),
        }


def _ncbi(operation, **fields):
    args = urlencode({"db": "pmc", "retmode": "json", **fields})
    return metadata(NCBI, f"/entrez/eutils/{operation}.fcgi?{args}")


def summaries(ids: list[str], *, available: bool) -> list[Entry]:
    data = _ncbi("esummary", id=",".join(ids)).get("result")
    if not isinstance(data, dict) or not isinstance(data.get("uids"), list):
        raise OnlineError("PMC 未能返回文献信息。")
    entries = []
    for uid in ids:
        item = data.get(uid)
        if not isinstance(item, dict) or item.get("uid") != uid:
            continue
        identifiers = {
            i.get("idtype"): i.get("value")
            for i in _rows(item.get("articleids"))
            if isinstance(i, dict) and isinstance(i.get("idtype"), str)
        }
        pmcid = "PMC" + uid
        title = clean_text(item.get("title"))
        if identifiers.get("pmcid") != pmcid or not title:
            continue
        authors = [
            clean_text(a.get("name"), 120)
            for a in _rows(item.get("authors"))
            if isinstance(a, dict)
        ]
        year = clean_text(item.get("pubdate"), 4)
        entries.append(
            Entry(
                title,
                [n for n in authors if n],
                year if re.fullmatch("[0-9]{4}", year) else "",
                clean_text(item.get("fulljournalname") or item.get("source"), 160),
                parse_doi(identifiers.get("doi")),
                pmcid,
                available,
            )
        )
    return entries


def _pmc(query: str, identifiers: list[str], pmcid: str = ""):
    term = " OR ".join(f'"{doi}"[doi]' for doi in identifiers) or query
    if pmcid:
        term = f"{pmcid[3:]}[uid]"
    payload = _ncbi(
        "esearch",
        term=f'({term}) AND "open access"[filter] AND "has pdf"[filter]',
        sort="relevance",
        retmax=_LIMIT,
    )
    result = payload.get("esearchresult")
    if not isinstance(result, dict) or not isinstance(result.get("idlist"), list):
        raise OnlineError("PMC 检索服务暂时不可用。")
    # ESearch can silently drop unsupported terms and return the entire OA subset.
    translated = result.get("querytranslation")
    if isinstance(translated, str) and not re.sub(
        r'"(?:open access|has pdf)"\[filter\]|\bAND\b|[\s()]', "", translated, flags=re.IGNORECASE
    ):
        return []
    ids = [
        v
        for v in result["idlist"][:_LIMIT]
        if isinstance(v, str) and re.fullmatch(PMCID, "PMC" + v)
    ]
    if pmcid:
        return summaries([pmcid[3:]], available=pmcid[3:] in ids)
    if not ids:
        return []
    # A DOI can occur in another article's reference list. Require an exact record match.
    return [p for p in summaries(ids, available=True) if not identifiers or p.doi in identifiers]


def _first(values, default=""):
    return values[0] if isinstance(values, list) and values else default


def _crossref(query: str, doi: str):
    if doi:
        path = "/works/" + quote(doi, safe="/")
    else:
        path = "/works?" + urlencode(
            {
                "query.bibliographic": query,
                "filter": "type:journal-article",
                "rows": _LIMIT,
                "select": "DOI,title,author,container-title,published",
            }
        )
    try:
        message = metadata(CROSSREF, path).get("message")
    except Missing:
        if doi:
            return []
        raise
    if not isinstance(message, dict):
        raise OnlineError("Crossref 检索服务暂时不可用。")
    items = [message] if doi else message.get("items")
    if not isinstance(items, list):
        raise OnlineError("Crossref 返回格式异常。")
    entries = []
    for item in items[:_LIMIT]:
        if not isinstance(item, dict):
            continue
        identifier = parse_doi(item.get("DOI"))
        title = clean_text(_first(item.get("title")))
        if not title or not identifier or (doi and doi != identifier):
            continue
        authors = []
        for author in _rows(item.get("author"))[:4]:
            if isinstance(author, dict):
                given, family = (clean_text(author.get(k), 90) for k in ("given", "family"))
                full = given if given == family else f"{given} {family}".strip()
                if name := full or clean_text(author.get("name"), 120):
                    authors.append(name)
        pub = item.get("published")
        year = str(_first(_first(pub.get("date-parts")))) if isinstance(pub, dict) else ""
        entries.append(
            Entry(
                title,
                authors,
                year if re.fullmatch("[0-9]{4}", year) else "",
                clean_text(_first(item.get("container-title")), 160),
                identifier,
            )
        )
    return entries


def _cjk_titles(query: str):
    # Preserve Crossref's original-language titles. Only check their exact DOIs in PMC.
    records = _crossref(query, "")
    if not records:
        return [], []
    failed = []
    try:
        checked = _pmc("", [row.doi for row in records])
    except OnlineError:
        checked = []
        failed.append("PMC")
    available = {item.doi: item.pmcid for item in checked}
    for item in records:
        if item.doi in available:
            item.pmcid = available[item.doi]
            item.can_download = True
    terms = query.casefold().split()
    records.sort(key=lambda item: sum(t not in item.title.casefold() for t in terms))
    return records, failed


def parse_query(query: str) -> tuple[str, str, str]:
    query = " ".join(query.split())
    stripped = re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", query, flags=re.IGNORECASE)
    doi = parse_doi(stripped)
    pmcid = query.upper() if re.fullmatch(PMCID, query.upper()) else ""
    if not doi and (
        stripped != query or "://" in query or query.startswith("10.") and "/" in query
    ):
        raise ValueError("请填写完整 DOI 或论文标题。")
    if not doi and not pmcid:
        query = " ".join(re.findall(r"[\w]+(?:[-'][\w]+)*", query))
        if not query:
            raise ValueError("请填写标题、关键词、DOI 或 PMC 编号。")

    return query, doi, pmcid


def search(query: str, *, source: str = "all") -> dict:
    query, doi, pmcid = parse_query(query)
    entries = []
    failed = []
    if source == "crossref":
        entries = [] if pmcid else _crossref(query, doi)
    elif pmcid:
        entries = _pmc("", [], pmcid)
    elif source == "pmc":
        entries = _pmc(query, [doi] if doi else [])
    elif not doi and _CJK.search(query):
        entries, failed = _cjk_titles(query)
    else:
        with ThreadPoolExecutor(max_workers=2) as pool:
            sources = {
                "PMC": pool.submit(_pmc, query, [doi] if doi else []),
                "Crossref": pool.submit(_crossref, query, doi),
            }
            for provider, future in sources.items():
                try:
                    entries.extend(future.result())
                except OnlineError:
                    failed.append(provider)
        if len(failed) == len(sources):
            raise OnlineError("在线检索暂不可用，请稍后重试。仍可导入本地 PDF。")
    unique = {}
    for item in entries:
        unique.setdefault(item.doi or item.pmcid, item)

    # Preserve each source's rank while prioritizing exact titles over fuzzy matches.
    def key(title):
        return re.sub(r"\W", "", title.casefold())

    ordered = sorted(unique.values(), key=lambda p: key(p.title) != key(query))
    return {
        "results": [item.display() for item in ordered],
        "notice": ("、".join(failed) + " 暂不可用，结果可能不完整。") if failed else "",
    }
