"""Resolve OpenAlex records to a small set of public, publisher-hosted PDFs."""

import re
from dataclasses import dataclass
from unicodedata import normalize
from urllib.parse import quote, unquote, urlencode, urlsplit

from . import online_http as http
from .catalog import Entry, clean_text, parse_doi
from .literature import MAX_PDF_BYTES

WORK = r"W[1-9][0-9]{0,14}"
_FIELDS = (
    "id,title,doi,publication_year,best_oa_location,language,is_retracted,"
    "open_access,authorships,primary_location"
)


def normal(text):
    return re.sub(r"[\W_]", "", normalize("NFKC", text).casefold())


def as_dict(value):
    return value if isinstance(value, dict) else {}


def as_list(value):
    return value if isinstance(value, list) else []


def year(value):
    return str(value) if re.fullmatch("[12][0-9]{3}", str(value)) else ""


@dataclass
class Article:
    entry: Entry
    source: str
    link: str
    identifier: str
    file: tuple[str, str] | None = None
    license: str = ""
    version: str = ""

    def display(self):
        data = self.entry.display()
        data.update(source=self.source, link=self.link, can_download=self.file is not None)
        data[self.source.lower() + "_id"] = self.identifier
        return data

    def verify(self, first_page: str):
        # A download endpoint may return a generic PDF or a different article.
        # Only compare front matter, never a DOI buried in the bibliography.
        header = normalize("NFKC", first_page[:5000]).casefold()
        header = re.split(r"(?:^|\n)\s*(?:references|参考文献)\s*[:：]?\s*\n", header)[0]
        title = normal(self.entry.title)
        if len(title) >= 6 and title in normal(header):
            return
        doi = self.entry.doi
        if doi and re.search(
            r"(?<![\w.])" + re.escape(doi) + r"(?![a-z0-9_/-]|\.[a-z0-9])", header
        ):
            return
        raise http.OnlineError("下载文件首页未能匹配题名或 DOI，未入库。请打开原文核对。")

    def fetch(self):
        if not self.file:
            raise http.Missing("未找到可核验的开放文件，请打开原文。")
        data = http.get(*self.file, limit=MAX_PDF_BYTES, timeout=http.DOWNLOAD_TIMEOUT)
        if not data.startswith(b"%PDF-"):
            raise http.OnlineError("期刊未返回有效 PDF，请打开原文查看。")
        return data


def publisher_file(raw, doi):
    """Construct a supported path from validated components, never request a supplied URL."""
    if not isinstance(raw, str) or len(raw) > 1600 or not raw.isprintable():
        return None
    try:
        u = urlsplit(raw)
        path = unquote(u.path, errors="strict")
    except ValueError:
        return None
    if u.scheme != "https" or u.fragment or (u.query and u.netloc != http.SIOC):
        return None
    if (
        not path.isprintable()
        or any(c in path for c in "\\%?#")
        or re.search(r"%2f", u.path, re.IGNORECASE)
    ):
        return None
    if u.netloc in (http.CJL, http.YGXB) and re.fullmatch(
        r"/rc-pub/front/front-article/download/[1-9][0-9]{0,14}/lowqualitypdf/[^/<>]{1,320}\.pdf",
        path,
    ):
        return u.netloc, quote(path, safe="/-._()")
    if (
        u.netloc == http.HEP
        and re.fullmatch(
            r"/[0-9]{4}-[0-9]{3}[0-9X]/CN/PDF/10\.[0-9]{4,9}/[A-Za-z0-9._()-]{1,200}", path
        )
        and doi
        and path.split("/PDF/")[1].lower() == doi
    ):
        return http.HEP, path
    if u.netloc == http.HEP and re.fullmatch(
        r"/[0-9]{4}-[0-9]{3}[0-9X]/CN/PDF/Y[12][0-9]{3}/V[0-9]{1,4}/I[0-9]{1,4}/[0-9]{1,6}", path
    ):
        return http.HEP, path
    if (
        u.netloc == http.SIOC
        and re.fullmatch(r"/Jwk_[a-zA-Z0-9]{1,20}/CN/article/downloadArticleFile\.do", path)
        and re.fullmatch(r"attachType=PDF&id=[1-9][0-9]{0,11}", u.query)
    ):
        return http.SIOC, path + "?" + u.query
    if u.netloc in http.OJS_FILES and re.fullmatch(
        r"/index\.php/[A-Za-z0-9_-]{1,40}/article/(?:view|download)/[1-9][0-9]{0,11}/[1-9][0-9]{0,11}",
        path,
    ):
        return u.netloc, path.replace("/view/", "/download/")
    return None


def article(data):
    record = as_dict(data)
    title = clean_text(record.get("title"))
    work = re.fullmatch(r"https://openalex\.org/(" + WORK + ")", str(record.get("id")))
    if not work or not title or record.get("is_retracted") is True:
        return None
    doi = parse_doi(clean_text(record.get("doi")).removeprefix("https://doi.org/"))
    names = []
    for row in as_list(record.get("authorships"))[:100]:
        author = as_dict(as_dict(row).get("author"))
        name = clean_text(author.get("display_name"), 120)
        if name:
            names.append(name)
    primary = as_dict(record.get("primary_location"))
    location = as_dict(record.get("best_oa_location"))
    source = as_dict(primary.get("source")) or as_dict(location.get("source"))
    entry = Entry(
        title,
        names,
        year(record.get("publication_year")),
        clean_text(source.get("display_name"), 160),
        doi,
    )
    link = "https://doi.org/" + quote(doi, safe="/") if doi else work[0]
    item = Article(entry, "OpenAlex", link, work[1])
    if (
        record.get("is_retracted") is False
        and as_dict(record.get("open_access")).get("is_oa") is True
        and location.get("is_oa") is True
    ):
        item.file = publisher_file(location.get("pdf_url"), doi)
        item.license = clean_text(location.get("license"), 80)
        item.version = clean_text(location.get("version"), 40)
    return item


def by_id(ident):
    if not re.fullmatch(WORK, ident):
        raise ValueError("OpenAlex 编号无效。")
    record = article(http.metadata(http.OPENALEX, f"/works/{ident}?select={_FIELDS}"))
    if not record or record.identifier != ident:
        raise http.Missing("OpenAlex 记录不匹配或已撤回。")
    return record


def search(query, doi, *, chinese):
    if doi or re.fullmatch(WORK, query.upper()):
        key = "https://doi.org/" + quote(doi, safe="/") if doi else query.upper()
        try:
            record = http.metadata(http.OPENALEX, f"/works/{key}?select={_FIELDS}")
        except http.Missing:
            return []
        records = [record]
    else:
        params = {"search": query, "per_page": 18, "select": _FIELDS}
        if chinese:
            params["filter"] = "language:zh,is_oa:true,has_pdf_url:true"
        records = http.metadata(http.OPENALEX, "/works?" + urlencode(params)).get("results")
        if not isinstance(records, list):
            raise http.OnlineError("OpenAlex 题录格式异常。")
    result = []
    for raw in records[:18]:
        item = article(raw)
        if item is None or (doi and doi != item.entry.doi):
            continue
        if re.fullmatch(WORK, query.upper()) and query.upper() != item.identifier:
            continue
        if chinese and (
            raw.get("language") != "zh" or as_dict(raw.get("open_access")).get("is_oa") is not True
        ):
            continue
        if chinese and normalize("NFKC", item.entry.title).endswith("(英文)"):
            continue
        result.append(item.display())
    return result
