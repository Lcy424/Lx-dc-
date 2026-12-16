"""Fixed literature upstreams. Never follow arbitrary links or send credentials."""

import json
import re
from contextlib import closing
from http.client import HTTPException, HTTPSConnection
from threading import Lock
from time import monotonic, sleep
from urllib.parse import urlsplit

NCBI = "eutils.ncbi.nlm.nih.gov"
CROSSREF = "api.crossref.org"
PMC_FILES = "pmc-oa-opendata.s3.amazonaws.com"
OPENALEX = "api.openalex.org"
DOAJ = "doaj.org"
ARXIV = "export.arxiv.org"
ARXIV_FILES = "arxiv.org"
CJL = "cjl.lightpublishing.cn"
HEP = "cjournal.hep.com.cn"
HEP_FILES = "jf2.hep.com.cn"
SIOC = "sioc-journal.cn"
FRONT = "cn.front-sci.com"
VISER = "journals.viserdata.com"
YGXB = "www.ygxb.ac.cn"
OMNI = "ojs.omniscient.sg"
GMSM = "www.geol-miner-sm.com"
EEP = "www.ecol-env-prot.com"
BTR = "www.build-tech-res.com"
OJS_FILES = (FRONT, VISER, OMNI, GMSM, EEP, BTR)
MAX_METADATA = 1024 * 1024
MAX_PDF_DOWNLOAD_BYTES = 12 * 1024**2
SEARCH_TIMEOUT = 12
DOWNLOAD_TIMEOUT = 40  # Connection or idle socket timeout, not the entire transfer.
MAX_TRANSFER_SECONDS = 180

# Respect the anonymous API limits even if more than one local tab is open.
_INTERVAL = {
    NCBI: 0.35,
    CROSSREF: 1.05,
    PMC_FILES: 0,
    OPENALEX: 0.5,
    DOAJ: 1.05,
    ARXIV: 3.1,
    ARXIV_FILES: 3.1,
    CJL: 1.05,
    HEP: 1.05,
    HEP_FILES: 1.05,
    SIOC: 1.05,
    YGXB: 1.05,
    **dict.fromkeys(OJS_FILES, 1.05),
}
_LOCK = {host: Lock() for host in _INTERVAL}
_NEXT = dict.fromkeys(_INTERVAL, 0.0)


class OnlineError(Exception):
    """Only fixed, user-safe messages cross the local API boundary."""


class Missing(OnlineError):
    pass


def get(host: str, path: str, *, limit=MAX_METADATA, timeout=SEARCH_TIMEOUT) -> bytes:
    if host not in _INTERVAL or not path.startswith("/") or path.startswith("//"):
        raise ValueError("检索来源无效。")
    with _LOCK[host]:
        delay = _NEXT[host] - monotonic()
        if delay > 0:
            sleep(delay)
        _NEXT[host] = monotonic() + _INTERVAL[host]
        try:
            with closing(HTTPSConnection(host, timeout=timeout)) as conn:
                deadline = monotonic() + (MAX_TRANSFER_SECONDS if limit > MAX_METADATA else timeout)
                conn.request("GET", path, headers={"User-Agent": "Paper2Lab/0.1"})
                with closing(conn.getresponse()) as response:
                    if host == HEP and response.status == 302:
                        # HEP supplies a PDF object name plus a display filename. Discard
                        # the latter. The file host cannot redirect again.
                        dest = urlsplit(response.getheader("Location") or "")
                        if (
                            dest.scheme != "https"
                            or dest.netloc != HEP_FILES
                            or not re.fullmatch(r"/[0-9a-fA-F]{32}\.pdf", dest.path)
                        ):
                            raise OnlineError("期刊文件地址未通过校验，请打开原文。")
                        return get(HEP_FILES, dest.path, limit=limit, timeout=timeout)
                    return _read(response, limit, deadline)
        except TimeoutError:
            raise OnlineError("文献服务响应或传输超时，请稍后重试或打开原文。") from None
        except (HTTPException, OSError, ValueError):
            raise OnlineError("无法连接文献服务，请检查网络或稍后重试。") from None


def _read(response, limit, deadline):
    if response.status in {404, 410}:
        raise Missing("该来源暂未提供可下载的开放文件。")
    if response.status == 429:
        raise OnlineError("文献服务请求频繁，请稍后再试。")
    if response.status != 200:
        raise OnlineError("文献服务暂时不可用，请稍后再试。")
    expected = response.length
    too_large = (
        "文件超过本机大小限制。"
        if limit == MAX_METADATA
        else f"PDF 超过 {limit // 1024**2} MiB 限制。"
    )
    if expected is not None and expected > limit:
        raise OnlineError(too_large)
    data = bytearray()
    while len(data) <= limit:
        if monotonic() > deadline:
            raise TimeoutError
        chunk = response.read1(min(65536, limit + 1 - len(data)))
        if monotonic() > deadline:
            raise TimeoutError
        if not chunk:
            if expected is not None and len(data) != expected:
                raise OnlineError("收到的文件不完整，请重新下载。")
            return bytes(data)
        data.extend(chunk)
    raise OnlineError(too_large)


def metadata(host: str, path: str) -> dict:
    try:
        result = json.loads(get(host, path))
        if not isinstance(result, dict):
            raise TypeError
        return result
    except (ValueError, TypeError, RecursionError):
        raise OnlineError("文献服务返回的书目信息格式异常。") from None
