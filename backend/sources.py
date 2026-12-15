"""Opt-in sources and Chinese full-text discovery for the local library."""

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Literal
from urllib.parse import quote, urlencode
from xml.etree import ElementTree

from . import catalog, openalex
from . import online_http as http
from .catalog import Entry, clean_text
from .openalex import Article, as_dict, as_list, normal, year

Source = Literal["all", "zh", "openalex", "arxiv", "doaj", "pmc", "crossref"]
ARXIV_ID = r"[0-9]{4}\.[0-9]{4,5}(?:v[1-9][0-9]{0,3})?"
_HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]")


def doaj(query, doi):
    clause = f'bibjson.identifier.id:"{doi}"' if doi else "bibjson.title:" + query
    path = "/api/search/articles/" + quote(clause, safe=":") + "?pageSize=10"
    items = http.metadata(http.DOAJ, path).get("results")
    if not isinstance(items, list):
        raise http.OnlineError("DOAJ 题录格式异常。")
    result = []
    for row in items[:10]:
        ident = as_dict(row).get("id")
        bib = as_dict(as_dict(row).get("bibjson"))
        title = clean_text(bib.get("title"))
        if not title or not isinstance(ident, str) or not re.fullmatch("[0-9a-f]{32}", ident):
            continue
        names = [clean_text(as_dict(a).get("name"), 120) for a in as_list(bib.get("author"))[:5]]
        found = next(
            (
                catalog.parse_doi(i.get("id"))
                for i in as_list(bib.get("identifier"))
                if as_dict(i).get("type") == "doi"
            ),
            "",
        )
        if doi and doi != found:
            continue
        journal = clean_text(as_dict(bib.get("journal")).get("title"), 160)
        entry = Entry(title, list(filter(None, names)), year(bib.get("year")), journal, found)
        result.append(Article(entry, "DOAJ", "https://doaj.org/article/" + ident, ident).display())
    return result


def arxiv(query="", ident=""):
    if ident and not re.fullmatch(ARXIV_ID, ident):
        raise ValueError("arXiv 编号无效。")
    args = (
        {"id_list": ident, "max_results": 1}
        if ident
        else {"search_query": "ti:" + query, "start": 0, "max_results": 8}
    )
    feed = http.get(http.ARXIV, "/api/query?" + urlencode(args, safe=":"))
    try:
        # Parse only UTF-8 Atom without DTDs, external entities or supplied XML encodings.
        text = feed.decode("utf-8")
        if "<!DOCTYPE" in text or "\x00" in text:
            raise ValueError
        root = ElementTree.fromstring(text)
        if root.tag != "{http://www.w3.org/2005/Atom}feed":
            raise ValueError
    except (ValueError, ElementTree.ParseError):
        raise http.OnlineError("arXiv 题录格式异常。") from None
    for node in root.findall("{*}entry")[:8]:
        mid = re.fullmatch(
            r"https?://arxiv\.org/abs/(" + ARXIV_ID + ")", node.findtext("{*}id") or ""
        )
        title = clean_text(node.findtext("{*}title"))
        if not mid or not title:
            continue
        key = mid[1]
        if ident and ident not in (key, key.split("v")[0]):
            continue
        names = [clean_text(a.text, 120) for a in node.findall("{*}author/{*}name")[:100]]
        doi = catalog.parse_doi(node.findtext("{*}doi"))
        pub = year(clean_text(node.findtext("{*}published"), 4))
        entry = Entry(title, list(filter(None, names)), pub, "预印本", doi)
        item = Article(entry, "arXiv", "https://arxiv.org/abs/" + key, key)
        item.version = key.partition("v")[2]
        for link in node.findall("{*}link"):
            if link.get("type") == "application/pdf" and re.fullmatch(
                r"https?://arxiv\.org/pdf/" + re.escape(key) + r"(?:\.pdf)?", link.get("href", "")
            ):
                item.file = http.ARXIV_FILES, "/pdf/" + key
        yield item


def arxiv_by_id(ident):
    item = next(arxiv(ident=ident), None)
    if not item:
        raise http.Missing("未找到匹配的 arXiv 版本。")
    return item


def _rank(rows, query):
    # Prefer a checked download for the same DOI. Preserve the source's relative
    # order within each group, and keep distinct papers without a DOI.
    unique = {}
    for item in rows:
        key = item["doi"] or item["link"]
        if key not in unique or (item["can_download"] and not unique[key]["can_download"]):
            unique[key] = item
    terms = [normal(t) for t in query.split()]

    def rank(row):
        title = normal(row["title"])
        return (title != normal(query), sum(t not in title for t in terms), not row["can_download"])

    return sorted(unique.values(), key=rank)


def search(raw: str, source: Source):
    if source == "arxiv":
        ident = re.sub(r"^(?:arxiv:\s*|https?://arxiv\.org/abs/)", "", raw, flags=re.IGNORECASE)
        if re.fullmatch(ARXIV_ID, ident):
            rows = [a.display() for a in arxiv(ident=ident)]
        else:
            query, doi, _ = catalog.parse_query(raw)
            if doi:
                raise ValueError("请在 arXiv 输入预印本编号或标题关键词。")
            rows = [a.display() for a in arxiv(query=query)]
        return {"results": rows, "notice": ""}
    query, doi, pmcid = catalog.parse_query(raw)
    if source in ("crossref", "pmc"):
        return catalog.search(raw, source=source)
    if source == "doaj":
        return {"results": doaj(query, doi), "notice": ""}
    chinese = bool(_HAN.search(query))
    if source in ("zh", "openalex"):
        rows = openalex.search(query, doi, chinese=source == "zh")
        return {"results": _rank(rows, query), "notice": ""}
    if pmcid or not (doi or chinese):
        return catalog.search(raw)

    # Chinese titles are often absent in PMC. Keep the Crossref/PMC results
    # when OpenAlex has no record or its anonymous quota is exhausted.
    failed = []
    rows = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        extra = pool.submit(openalex.search, query, doi, chinese=not doi)
        try:
            classic = catalog.search(raw)
            rows.extend(classic["results"])
            if classic["notice"]:
                failed.append(classic["notice"])
        except http.OnlineError:
            failed.append("PMC 和 Crossref 暂不可用。")
        try:
            rows.extend(extra.result())
        except http.OnlineError:
            if failed and not rows:
                raise http.OnlineError("检索来源暂不可用，仍可导入本地 PDF。") from None
            failed.append("OpenAlex 暂不可用。")
    return {"results": _rank(rows, query), "notice": " ".join(failed)}
