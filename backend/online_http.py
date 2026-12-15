"""Fixed upstreams for public literature. No user-supplied URLs, cookies or redirects."""

import json
from contextlib import closing
from http.client import HTTPException, HTTPSConnection
from threading import Lock
from time import monotonic, sleep

NCBI = "eutils.ncbi.nlm.nih.gov"
CROSSREF = "api.crossref.org"
PMC_FILES = "pmc-oa-opendata.s3.amazonaws.com"
MAX_METADATA = 1024 * 1024
SEARCH_TIMEOUT = 12
DOWNLOAD_TIMEOUT = 40

# Respect the anonymous API limits even if more than one local tab is open.
_INTERVAL = {NCBI: 0.35, CROSSREF: 1.05, PMC_FILES: 0}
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
                deadline = monotonic() + timeout
                conn.request("GET", path, headers={"User-Agent": "Paper2Lab/0.1"})
                with closing(conn.getresponse()) as response:
                    return _read(response, limit, deadline)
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
