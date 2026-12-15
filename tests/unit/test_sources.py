"""Public-index responses are untrusted. No live requests in this suite."""

from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest

from backend import catalog, openalex, sources
from backend import online_http as http

CJL_PATH = "/rc-pub/front/front-article/download/42/lowqualitypdf/"
DOI = "10.1234/example.1"
HEP_PATH = "/1000-162X/CN/PDF/" + DOI


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("Unexpected network request")

    monkeypatch.setattr(http, "HTTPSConnection", reject)


@pytest.fixture
def work():
    return {
        "id": "https://openalex.org/W42",
        "title": "光谱分析与实验对照",
        "language": "zh",
        "publication_year": 2025,
        "doi": "https://doi.org/" + DOI,
        "is_retracted": False,
        "open_access": {"is_oa": True},
        "authorships": [None, {"author": {"display_name": "Test Author"}}],
        "best_oa_location": {
            "is_oa": True,
            "pdf_url": "https://" + http.CJL + CJL_PATH + "试验.pdf",
            "source": {"display_name": "Example Journal"},
            "license": "cc-by",
        },
    }


def test_chinese_search_filter_and_exact_work_lookup(monkeypatch, work):
    def fake(host, path):
        assert host == http.OPENALEX
        if path.startswith("/works?"):
            args = parse_qs(urlsplit(path).query)
            assert args["search"] == ["光谱 实验"]
            assert args["filter"] == ["language:zh,is_oa:true,has_pdf_url:true"]
            return {
                "results": [
                    None,
                    dict(work, language="en"),
                    dict(work, title="英文报告（英文）"),
                    work,
                ]
            }
        assert path.startswith("/works/W42?")
        return work

    monkeypatch.setattr(http, "metadata", fake)
    [row] = sources.search("光谱 实验", "zh")["results"]
    assert row["can_download"] and row["openalex_id"] == "W42" and row["authors"] == "Test Author"
    assert row["link"] == "https://doi.org/" + DOI and row["journal"] == "Example Journal"
    assert not {"pdf_url", "file"} & row.keys()
    record = openalex.by_id("W42")
    assert record.file == (http.CJL, CJL_PATH + "%E8%AF%95%E9%AA%8C.pdf")
    assert record.license == "cc-by"


def test_composite_prefers_download_for_same_doi(monkeypatch, work):
    crossref = catalog.Entry("光谱分析", [], "", "", DOI).display()
    monkeypatch.setattr(catalog, "search", lambda q: {"results": [crossref], "notice": ""})
    monkeypatch.setattr(http, "metadata", lambda host, path: {"results": [work]})
    [row] = sources.search("光谱分析", "all")["results"]
    assert row["openalex_id"] == "W42"

    def fail(*args, **kwargs):
        raise http.OnlineError()

    monkeypatch.setattr(http, "metadata", fail)
    data = sources.search("光谱分析", "all")
    assert data["results"] == [crossref] and "OpenAlex" in data["notice"]
    monkeypatch.setattr(catalog, "search", fail)
    with pytest.raises(http.OnlineError):
        sources.search("光谱分析", "all")
    monkeypatch.setattr(http, "metadata", lambda *args: {"results": [work]})
    data = sources.search("光谱分析", "all")
    assert len(data["results"]) == 1 and "Crossref" in data["notice"]


@pytest.mark.parametrize(
    "change",
    [
        {"is_retracted": True},
        {"is_retracted": None},
        {"open_access": None},
        {"open_access": {"is_oa": 1}},
        {"id": "https://other.example/W42"},
        {"id": "https://openalex.org/W12"},
        {"best_oa_location": {"is_oa": False, "pdf_url": "https://" + http.HEP + HEP_PATH}},
    ],
)
def test_identifier_and_open_access_rechecked(monkeypatch, work, change):
    monkeypatch.setattr(http, "metadata", lambda host, path: dict(work, **change))
    with pytest.raises(http.OnlineError):
        openalex.by_id("W42").fetch()


@pytest.mark.parametrize(
    "url",
    [
        "http://" + http.CJL + CJL_PATH + "x.pdf",
        "https://" + http.CJL + ".example" + CJL_PATH + "x.pdf",
        "https://user@" + http.CJL + CJL_PATH + "x.pdf",
        "https://" + http.CJL + ":443" + CJL_PATH + "x.pdf",
        "https://" + http.CJL + CJL_PATH + "x.pdf?other=1",
        "https://" + http.CJL + CJL_PATH + "x.pdf#note",
        "https://" + http.CJL + CJL_PATH + "../x.pdf",
        "https://" + http.CJL + CJL_PATH + "..%2fx.pdf",
        "https://" + http.CJL + CJL_PATH + "%255cx.pdf",
        "https://" + http.CJL + CJL_PATH + "%00x.pdf",
        "https://" + http.HEP + HEP_PATH + "2",
        "https://" + http.HEP_FILES + "/" + "a" * 32 + ".pdf",
        "https://"
        + http.SIOC
        + "/Jwk_hxxb/CN/article/downloadArticleFile.do?attachType=PDF&id=42&x=2",
        "https://" + http.FRONT + "/index.php/abc/article/view/42/1?x=2",
        None,
        [],
        42,
        "https://[",
    ],
)
def test_untrusted_paths_are_link_only(url):
    assert openalex.publisher_file(url, DOI) is None


@pytest.mark.parametrize(
    ("host", "path"),
    [
        (http.HEP, HEP_PATH),
        (http.HEP, "/1001-1234/CN/PDF/Y2025/V2/I04/12"),
        (http.FRONT, "/index.php/abc/article/view/42/1"),
        (http.VISER, "/index.php/ec/article/download/7/9"),
        (http.OMNI, "/index.php/MCET/article/download/7/9"),
        (http.EEP, "/index.php/eep/article/view/7/9"),
        (http.BTR, "/index.php/btr/article/view/7/9"),
        (http.GMSM, "/index.php/gmsm/article/download/7/9"),
        (http.YGXB, CJL_PATH + "example.pdf"),
        (http.SIOC, "/Jwk_hxxb/CN/article/downloadArticleFile.do?attachType=PDF&id=42"),
    ],
)
def test_supported_file_paths(host, path):
    assert openalex.publisher_file("https://" + host + path, DOI) == (
        host,
        path.replace("/view/", "/download/"),
    )


@pytest.mark.parametrize(
    "dest",
    [
        "https://jf2.hep.com.cn/",
        "https://another.example/",
        "https://jf2.hep.com.cn/extra/",
        "http://jf2.hep.com.cn/",
    ],
)
def test_only_named_hep_objects_and_no_disposition_forwarding(monkeypatch, dest):
    calls = []
    filename = "a" * 32 + ".pdf"

    class Reply(BytesIO):
        length = None

        def getheader(self, key):
            return dest + filename + "?response-content-disposition=example"

    class Connection:
        def __init__(self, host, timeout):
            self.host = host

        def request(self, method, path, headers):
            calls.append((self.host, path))

        def getresponse(self):
            r = Reply(b"sample")
            r.status = 302 if self.host == http.HEP else 200
            return r

        def close(self):
            pass

    monkeypatch.setattr(http, "HTTPSConnection", Connection)
    monkeypatch.setattr(http, "sleep", lambda delay: None)
    if dest == "https://jf2.hep.com.cn/":
        assert http.get(http.HEP, HEP_PATH) == b"sample"
        assert calls == [(http.HEP, HEP_PATH), (http.HEP_FILES, "/" + filename)]
    else:
        with pytest.raises(http.OnlineError):
            http.get(http.HEP, HEP_PATH)
        assert len(calls) == 1


@pytest.mark.parametrize(("seconds", "success"), [(65, True), (185, False)])
def test_active_transfer_can_span_multiple_socket_timeouts(monkeypatch, seconds, success):
    now = [0]
    monkeypatch.setattr(http, "monotonic", lambda: now[0])
    monkeypatch.setitem(http._NEXT, http.CJL, 0)

    class Reply(BytesIO):
        status = 200
        length = 5

        def read1(self, size):
            now[0] += seconds / 5
            return self.read(1)

    class Connection:
        def __init__(self, host, timeout):
            assert host == http.CJL and timeout == 40

        def request(self, method, path, headers):
            pass

        def getresponse(self):
            return Reply(b"12345")

        def close(self):
            pass

    monkeypatch.setattr(http, "HTTPSConnection", Connection)
    if success:
        assert http.get(http.CJL, "/file", limit=2 * http.MAX_METADATA, timeout=40) == b"12345"
    else:
        with pytest.raises(http.OnlineError, match="超时"):
            http.get(http.CJL, "/file", limit=2 * http.MAX_METADATA, timeout=40)


def test_pdf_front_matter_normalization_and_references(work):
    rec = openalex.article(work)
    rec.verify("光谱分　析与\n实 验 对照")
    rec.verify("Another heading\nDOI: 10.1234/EXAMPLE.1.")
    for text in ["other article", DOI + "2", "text\nReferences\n" + DOI, "其他\n参考文献\n" + DOI]:
        with pytest.raises(http.OnlineError):
            rec.verify(text)


def test_doaj_exposes_only_an_article_link(monkeypatch):
    ident = "a" * 32

    def fake(host, path):
        assert host == http.DOAJ and "%E5%85%89" in path
        return {
            "results": [
                None,
                {
                    "id": ident,
                    "bibjson": {
                        "title": "<b>光谱</b>与材料",
                        "author": [{"name": "王"}],
                        "link": [{"url": "https://other.example"}],
                        "identifier": [{"type": "doi", "id": DOI}],
                    },
                },
            ]
        }

    monkeypatch.setattr(http, "metadata", fake)
    [item] = sources.search("光谱", "doaj")["results"]
    assert not item["can_download"] and item["link"] == "https://doaj.org/article/" + ident
    assert item["doi"] == DOI and item["title"] == "光谱与材料"


ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
 <id>http://arxiv.org/abs/2001.12345v2</id><title>Signal and noise</title>
 <author><name>Test</name></author><published>2020-01-10</published>
 <link type="application/pdf" href="https://arxiv.org/pdf/2001.12345v2"/>
</entry></feed>"""


def test_arxiv_exact_versions_only(monkeypatch):
    def get(host, path, **kw):
        if host == http.ARXIV:
            assert path.startswith("/api/query?")
            return ATOM
        assert (host, path) == (http.ARXIV_FILES, "/pdf/2001.12345v2")
        return b"%PDF-example"

    monkeypatch.setattr(http, "get", get)
    [item] = sources.search("arXiv:2001.12345", "arxiv")["results"]
    assert item["arxiv_id"] == "2001.12345v2" and item["can_download"]
    assert sources.arxiv_by_id(item["arxiv_id"]).fetch() == b"%PDF-example"
    for wrong in ["2001.12345v1", "2001.12346"]:
        with pytest.raises(http.Missing):
            sources.arxiv_by_id(wrong)
    monkeypatch.setattr(
        http, "get", lambda host, path: ATOM.replace(b"https://arxiv.org", b"https://other.example")
    )
    assert not sources.search("signal", "arxiv")["results"][0]["can_download"]


@pytest.mark.parametrize(
    "data", [b"<!DOCTYPE feed>" + ATOM, b"not atom", b"<other/>", b"\xfe\xff\x00\x00"]
)
def test_invalid_arxiv_responses(monkeypatch, data):
    monkeypatch.setattr(http, "get", lambda *args: data)
    with pytest.raises(http.OnlineError):
        sources.search("example", "arxiv")
