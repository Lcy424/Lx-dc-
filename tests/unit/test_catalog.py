"""No real endpoints are used. Mixed-source search and retrieval of a synthetic PDF."""

from hashlib import md5
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest

from backend import catalog, online_http, pmc
from backend.literature import MAX_PDF_BYTES
from backend.online_http import CROSSREF, NCBI, PMC_FILES, OnlineError


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Unexpected network access")

    monkeypatch.setattr(online_http, "HTTPSConnection", unexpected)
    monkeypatch.setattr(online_http, "_INTERVAL", dict.fromkeys(online_http._INTERVAL, 0))


def summary(uid="42", doi="10.1234/abc"):
    return {
        "uid": uid,
        "title": "Simulated <i>optical</i> test",
        "pubdate": "2023 Oct 1",
        "authors": [{"name": "A"}, {"name": "B"}],
        "source": "Example",
        "articleids": [{"idtype": "pmcid", "value": "PMC" + uid}, {"idtype": "doi", "value": doi}],
    }


def work(doi="10.1234/abc", title="Simulated optical test"):
    return {
        "DOI": doi,
        "title": [title],
        "author": [{"given": "A", "family": "B"}],
        "published": {"date-parts": [[2024, 1]]},
        "container-title": ["Example"],
    }


@pytest.fixture
def sources(monkeypatch):
    calls = []

    def fake(host, path):
        parsed = urlsplit(path)
        args = parse_qs(parsed.query)
        calls.append((host, parsed.path, args))
        if host == NCBI:
            assert args["db"] == ["pmc"]
            if path.startswith("/entrez/eutils/esearch.fcgi?"):
                assert '"has pdf"[filter]' in args["term"][0]
                assert '"open access"[filter]' in args["term"][0]
                return {"esearchresult": {"idlist": ["42", "43"]}}
            assert path.startswith("/entrez/eutils/esummary.fcgi?")
            return {
                "result": {
                    "uids": ["42", "43"],
                    "42": summary(),
                    "43": summary("43", "10.1234/ref"),
                }
            }
        assert host == CROSSREF
        if args:
            assert args["filter"] == ["type:journal-article"]
            return {
                "message": {"items": [work("10.1234/ABC"), work("10.1234/else", "Other article")]}
            }
        return {"message": work()}

    monkeypatch.setattr(catalog, "metadata", fake)
    return calls


@pytest.mark.parametrize("query", ["10.1234/abc", "doi:10.1234/ABC", "https://doi.org/10.1234/abc"])
def test_doi_is_exact_and_prefers_open_copy(sources, query):
    data = catalog.search(query)
    [record] = data["results"]
    assert record["pmcid"] == "PMC42" and record["can_download"]
    assert record["title"] == "Simulated optical test" and record["year"] == "2023"
    assert record["link"] == "https://pmc.ncbi.nlm.nih.gov/articles/PMC42/"
    assert not data["notice"] and len(sources) == 3


def test_exact_title_precedes_fuzzy_matches_and_preserves_source_order(sources):
    items = catalog.search("Other article")["results"]
    assert len(items) == 3 and items[0]["title"] == "Other article"
    assert items[0]["link"] == "https://doi.org/10.1234/else"
    assert items[0]["authors"] == "A B" and items[0]["year"] == "2024"
    assert not items[0]["can_download"] and not items[0]["pmcid"]
    assert [r["pmcid"] for r in items[1:]] == ["PMC42", "PMC43"]


def test_pmc_id_only_queries_ncbi(sources):
    [item] = catalog.search("pmc42")["results"]
    assert item["pmcid"] == "PMC42"
    assert all(host == NCBI for host, _, _ in sources)
    assert sources[1][2]["id"] == ["42"]


@pytest.mark.parametrize(
    "query",
    ["https://unknown.example/", "doi:123", "...", "10.1234/../id", "https://doi.org/missing"],
)
def test_invalid_queries_do_not_contact_services(sources, query):
    with pytest.raises(ValueError):
        catalog.search(query)
    assert not sources


def test_one_source_can_fail_without_losing_the_other(monkeypatch):
    def partial(host, path):
        if host == NCBI:
            raise OnlineError("internal")
        return {"message": {"items": [work()]}}

    monkeypatch.setattr(catalog, "metadata", partial)
    result = catalog.search("testing")
    assert "PMC" in result["notice"] and "internal" not in result["notice"]
    assert len(result["results"]) == 1 and not result["results"][0]["can_download"]
    monkeypatch.setattr(catalog, "metadata", lambda *args: {})
    with pytest.raises(OnlineError):
        catalog.search("testing")


def test_crossref_no_record_and_empty_pmc_are_not_outages(monkeypatch):
    def empty(host, path):
        if host == CROSSREF:
            raise online_http.Missing()
        return {"esearchresult": {"idlist": []}}

    monkeypatch.setattr(catalog, "metadata", empty)
    assert catalog.search("10.1234/unknown") == {"results": [], "notice": ""}


@pytest.fixture
def files(monkeypatch):
    pdf = b"%PDF-synthetic-checksum-test"
    digest = md5(pdf, usedforsecurity=False).hexdigest()
    state = {
        "record": {
            "pmcid": "PMC42",
            "version": 12,
            "is_pmc_openaccess": True,
            "title": "Example title",
            "doi": "10.1234/abc",
            "license_code": "CC BY",
            "pdf_url": "s3://pmc-oa-opendata/PMC42.12/PMC42.12.pdf?md5=" + digest,
        },
        "pdf": pdf,
        "calls": [],
        "listing": b'<ListBucketResult xmlns="urn:bucket"><IsTruncated>false</IsTruncated>'
        b"<CommonPrefixes><Prefix>PMC42.2/</Prefix></CommonPrefixes>"
        b"<CommonPrefixes><Prefix>PMC42.12/</Prefix></CommonPrefixes>"
        b"<CommonPrefixes><Prefix>PMC420.13/</Prefix></CommonPrefixes></ListBucketResult>",
    }

    def read(host, path, **kwargs):
        assert host == PMC_FILES
        state["calls"].append(path)
        if path.startswith("/?"):
            assert parse_qs(urlsplit(path).query)["prefix"] == ["PMC42."]
            return state["listing"]
        assert path == "/PMC42.12/PMC42.12.pdf"
        assert kwargs["limit"] == MAX_PDF_BYTES
        return state["pdf"]

    def meta(host, path):
        assert (host, path) == (PMC_FILES, "/PMC42.12/PMC42.12.json")
        state["calls"].append(path)
        return state["record"]

    monkeypatch.setattr(pmc, "get", read)
    monkeypatch.setattr(pmc, "metadata", meta)
    monkeypatch.setattr(
        catalog, "metadata", lambda *args: {"result": {"uids": ["42"], "42": summary()}}
    )
    return state


def test_newest_numeric_version_and_checked_metadata(files):
    result = pmc.download("PMC42")
    assert (result.version, result.year, result.authors) == (12, 2023, ["A", "B"])
    assert result.pdf == files["pdf"] and len(files["calls"]) == 3


@pytest.mark.parametrize(
    "changes",
    [
        {"pmcid": "PMC420"},
        {"version": 1},
        {"is_pmc_openaccess": False},
        {"is_pmc_openaccess": "true"},
        {"is_retracted": True},
        {"pdf_url": "https://external.example/anything.pdf"},
        {"pdf_url": "s3://pmc-oa-opendata/PMC42.2/PMC42.2.pdf?md5=" + "0" * 32},
        {"pdf_url": None},
    ],
)
def test_validate_metadata_before_fetching_any_pdf(files, changes):
    files["record"].update(changes)
    with pytest.raises(OnlineError):
        pmc.download("PMC42")
    assert len(files["calls"]) == 2


@pytest.mark.parametrize(
    "bad",
    [
        b"not xml",
        b"<!DOCTYPE root><root/>",
        b"<root><IsTruncated>true</IsTruncated></root>",
        b"<root><IsTruncated>false</IsTruncated></root>",
    ],
)
def test_bad_or_missing_listing_is_never_guessed(files, bad):
    files["listing"] = bad
    with pytest.raises(OnlineError):
        pmc.download("PMC42")
    assert len(files["calls"]) == 1


@pytest.mark.parametrize("bad", [b"%PDF-wrong-checksum", b"<html>permission denied</html>"])
def test_mismatched_files_rejected(files, bad):
    files["pdf"] = bad
    with pytest.raises(OnlineError):
        pmc.download("PMC42")


def test_enrichment_outage_uses_no_invented_year(files, monkeypatch):
    def fail(*args, **kwargs):
        raise OnlineError()

    monkeypatch.setattr(pmc, "summaries", fail)
    doc = pmc.download("PMC42")
    assert doc.title == "Example title" and doc.year is None and not doc.authors


def test_mismatched_doi_blocks_import(files):
    files["record"]["doi"] = "10.1234/another"
    with pytest.raises(OnlineError):
        pmc.download("PMC42")


class Response(BytesIO):
    status = 200
    length = None


@pytest.mark.parametrize("status", [301, 302, 307, 308, 400, 403, 404, 429, 500, 503])
def test_no_redirect_retry_or_error_body_disclosure(status, monkeypatch):
    calls = []
    reply = Response(b"upstream private detail")
    reply.status = status

    class Connection:
        def __init__(self, host, timeout):
            assert host == NCBI and timeout > 0

        def request(self, method, path, headers):
            calls.append((method, path))
            assert set(headers) == {"User-Agent"}

        def getresponse(self):
            return reply

        def close(self):
            pass

    monkeypatch.setattr(online_http, "HTTPSConnection", Connection)
    with pytest.raises(OnlineError) as error:
        online_http.get(NCBI, "/example")
    assert reply.closed and calls == [("GET", "/example")] and "private" not in str(error.value)


@pytest.mark.parametrize("length", [None, 3, 40])
def test_size_limit_also_applies_without_correct_content_length(length):
    res = Response(b"12345")
    res.length = length
    with pytest.raises(OnlineError):
        online_http._read(res, 4, float("inf"))


@pytest.mark.parametrize("payload", [b"[]", b"{", b"\xff\xff", b"null"])
def test_bad_json_is_a_service_error(monkeypatch, payload):
    monkeypatch.setattr(online_http, "get", lambda *args: payload)
    with pytest.raises(OnlineError):
        online_http.metadata(NCBI, "/example")


def test_allowlist_and_short_read():
    for host, path in [
        ("other.example", "/path"),
        (PMC_FILES, "//other.example"),
        (CROSSREF, "http://x"),
    ]:
        with pytest.raises(ValueError):
            online_http.get(host, path)
    reply = Response(b"data")
    reply.length = 5
    with pytest.raises(OnlineError):
        online_http._read(reply, 32, float("inf"))
    assert online_http._read(Response(b"1234"), 4, float("inf")) == b"1234"


def test_filter_only_translation_cannot_surface_whole_pmc_subset(monkeypatch):
    def fake(host, path):
        if host == CROSSREF:
            return {"message": {"items": []}}
        assert "esearch.fcgi" in path
        return {
            "esearchresult": {
                "idlist": ["42"],
                "querytranslation": '"open access"[Filter] AND "has pdf"[Filter]',
            }
        }

    monkeypatch.setattr(catalog, "metadata", fake)
    assert catalog.search("data")["results"] == []


def test_chinese_titles_use_exact_doi_for_pmc_without_losing_source_text(monkeypatch):
    terms = []

    def fake(host, path):
        if host == CROSSREF:
            assert parse_qs(urlsplit(path).query)["query.bibliographic"] == ["示例 光谱"]
            return {
                "message": {"items": [work("10.1234/no", "示例"), work("10.1234/abc", "示例光谱")]}
            }
        if "esearch" in path:
            terms.append(parse_qs(urlsplit(path).query)["term"][0])
            return {"esearchresult": {"idlist": ["42", "43"]}}
        return {
            "result": {
                "uids": ["42", "43"],
                "42": summary(),
                "43": summary("43", "10.1234/citation"),
            }
        }

    monkeypatch.setattr(catalog, "metadata", fake)
    a, b = catalog.search("示例 光谱")["results"]
    assert len(terms) == 1 and '"10.1234/abc"[doi]' in terms[0] and "示例" not in terms[0]
    assert a["pmcid"] == "PMC42" and a["title"] == "示例光谱" and a["can_download"]
    assert b["title"] == "示例" and not b["can_download"]


def test_chinese_titles_remain_available_when_pmc_fails(monkeypatch):
    def fake(host, path):
        if host == CROSSREF:
            return {"message": {"items": [work(title="模拟数据")]}}
        raise OnlineError("timeout")

    monkeypatch.setattr(catalog, "metadata", fake)
    res = catalog.search("模拟数据")
    assert res["results"][0]["title"] == "模拟数据" and "PMC" in res["notice"]


def test_damaged_field_and_duplicate_chinese_author_do_not_break_results(monkeypatch):
    def fake(host, path):
        if host == NCBI:
            return {"esearchresult": {"idlist": []}}
        item = work(title="模拟<sub>2</sub>\ud800")
        item["author"] = [{"given": "示例", "family": "示例"}]
        return {"message": {"items": [item, work("10.1234/../bad"), work("10.1234/good")]}}

    monkeypatch.setattr(catalog, "metadata", fake)
    a, b = catalog.search("模拟")["results"]
    assert a["authors"] == "示例" and a["title"] == "模拟2\ufffd"
    assert b["doi"] == "10.1234/good"


def test_pmc_title_preserves_inequality_and_repairs_damaged_unicode(files):
    files["record"].update({"title": "x < 10 and y > 20 &amp; <i>z</i>", "license_code": "\udfff"})
    doc = pmc.download("PMC42")
    assert doc.title == "x < 10 and y > 20 & z" and doc.license == "\ufffd"
