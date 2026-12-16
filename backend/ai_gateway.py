"""Resolve one user-confirmed Chat Completions endpoint for a single TLS connection."""

import re
import socket
from dataclasses import dataclass
from http.client import HTTPSConnection
from ipaddress import ip_address, ip_network

_BASE = re.compile(
    r"https://([a-z0-9.-]{1,253})(?::443)?((?:/[a-z0-9._~\-]+)*/?)", re.ASCII | re.IGNORECASE
)
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_LOCAL = {
    "localhost",
    "local",
    "localdomain",
    "internal",
    "home",
    "lan",
    "arpa",
    "onion",
    "invalid",
    "test",
    "example",
}
_V6_UNICAST = ip_network("2000::/3")
_VIRTUAL_DNS = ip_network("198.18.0.0/15")


@dataclass(frozen=True)
class Gateway:
    host: str
    path: str


PRESETS = {
    Gateway("openrouter.ai", "/api/v1/chat/completions"): "OpenRouter",
    Gateway("api.siliconflow.cn", "/v1/chat/completions"): "硅基流动",
}


def bailian_host(host: str) -> bool:
    return host in {
        "dashscope.aliyuncs.com",
        "dashscope-us.aliyuncs.com",
        "dashscope-intl.aliyuncs.com",
    } or bool(re.fullmatch(r"[a-z0-9-]+\.[a-z0-9-]+\.maas\.aliyuncs\.com", host))


def destination(base_url: str, trusted_host: str) -> Gateway:
    """Validate the original spelling before any URL normalization or DNS lookup."""
    match = _BASE.fullmatch(base_url)
    if not match or len(base_url) > 512:
        raise ValueError("请填写公网 HTTPS 地址，不含账号、查询参数或片段。")
    host = match[1].lower()
    labels = host.split(".")
    if (
        len(labels) < 2
        or not all(_LABEL.fullmatch(part) for part in labels)
        or not re.fullmatch("[a-z]{2,63}", labels[-1])
        or labels[-1] in _LOCAL
        or any(part in {".", ".."} for part in match[2].split("/"))
    ):
        raise ValueError("请检查第三方域名和接口路径。")
    if trusted_host != host:
        raise ValueError("请重新确认接收密钥与文字的域名。")
    path = match[2].removesuffix("/") or "/v1"
    path = path.removesuffix("/models")
    if path == "/api/v1" and bailian_host(host):
        path = "/compatible-mode/v1"
    suffix = "/chat/completions"
    return Gateway(host, path if path.endswith(suffix) else path + suffix)


def _allowed(address: str, endpoint: Gateway) -> bool:
    ip = ip_address(address)
    # Some DNS proxies return synthetic addresses for external domains. Only the
    # exact built-in host/path pairs can use them, with the same TLS checks.
    if endpoint in PRESETS and ip in _VIRTUAL_DNS:
        return True
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        return False
    # Exclude IPv4 transition mechanisms and scoped / local addresses as well.
    return ip.version == 4 or (
        ip in _V6_UNICAST and not ip.scope_id and ip.sixtofour is None and ip.teredo is None
    )


class GatewayConnection(HTTPSConnection):
    """Pin a checked address. Retain the original DNS name for Host, SNI and TLS verification."""

    def __init__(self, endpoint: Gateway, **kwargs):
        super().__init__(endpoint.host, **kwargs)
        self.endpoint = endpoint

    def connect(self):
        # Absolute DNS name avoids OS search suffixes. Never resolve the name a second time.
        addresses = socket.getaddrinfo(self.host + ".", 443, type=socket.SOCK_STREAM)
        if not addresses or any(
            family not in (socket.AF_INET, socket.AF_INET6) or not _allowed(addr[0], self.endpoint)
            for family, _, _, _, addr in addresses
        ):
            raise ValueError("第三方地址必须解析到公网。")
        family, kind, protocol, _, address = addresses[0]
        raw = socket.socket(family, kind, protocol)
        try:
            raw.settimeout(self.timeout)
            raw.connect(address)
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise
