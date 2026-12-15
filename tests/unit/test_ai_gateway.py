"""Domain, resolved IP and TLS identity are independent checks. No real network access."""

import socket
from unittest.mock import Mock

import pytest

from backend.ai_gateway import Gateway, GatewayConnection, destination

HOST = "gateway.example.com"


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://gateway.example.com", "/v1/chat/completions"),
        ("https://Gateway.Example.com:443/", "/v1/chat/completions"),
        ("https://gateway.example.com/v1/", "/v1/chat/completions"),
        ("https://gateway.example.com/api/v1", "/api/v1/chat/completions"),
        ("https://gateway.example.com/a_b/.v2-alpha/~v", "/a_b/.v2-alpha/~v/chat/completions"),
        ("https://gateway.example.com/chat/completions", "/chat/completions"),
        ("https://gateway.example.com/v1/chat/completions/", "/v1/chat/completions"),
    ],
)
def test_endpoint(url, expected):
    assert destination(url, HOST) == Gateway(HOST, expected)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://gateway.example.com",
        "//gateway.example.com",
        "https://localhost",
        "https://foo.local",
        "https://foo.internal",
        "https://127.0.0.1",
        "https://[::1]",
        "https://10.0.0.2",
        "https://gateway.example.com:8443",
        "https://gateway.example.com:0443",
        "https://gateway.example.com.",
        "https://gateway.example.com@other.example.com",
        "https://user@demo.example.com",
        "https://-bad.example.com",
        "https://bad..example.com",
        "https://汉字.example.com",
        "https://gateway.example.com?a=b",
        "https://gateway.example.com/#",
        "https://gateway.example.com/../test",
        "https://gateway.example.com/foo/.",
        "https://gateway.example.com/x//y",
        "https://gateway.example.com/x%20y",
        "https://gateway.example.com/a b",
        "https://gateway.example.com\r\n/",
        "https://gateway.example.com\\path",
        "https://" + "a" * 64 + ".com",
        "https://gateway.example.com/" + "v" * 512,
    ],
)
def test_no_ambiguous_destination(url):
    # Even when the submitted host agrees, the grammar must hold.
    with pytest.raises(ValueError):
        destination(url, url.split("//")[-1].split("/")[0])


def resolution(ip):
    if ":" in ip:
        return (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (ip, 443, 0, 0))
    return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "0.0.0.0",
        "10.1.2.3",
        "192.168.1.1",
        "169.254.1.2",
        "100.64.1.1",
        "224.0.0.1",
        "192.0.2.1",
        "::",
        "::1",
        "fc00::1",
        "fe80::1",
        "ff02::1",
        "2001:db8::1",
        "::ffff:127.0.0.1",
        "64:ff9b::a00:1",
        "2002:7f00:1::1",
    ],
)
def test_any_non_public_answer_blocks_before_connection(monkeypatch, ip):
    conn = GatewayConnection(Gateway(HOST, "/v1/chat/completions"), timeout=1)
    monkeypatch.setattr(
        socket, "getaddrinfo", Mock(return_value=[resolution("8.8.8.8"), resolution(ip)])
    )
    dial = Mock(side_effect=AssertionError("forbidden connection"))
    monkeypatch.setattr(socket, "socket", dial)
    with pytest.raises(ValueError):
        conn.connect()
    dial.assert_not_called()


@pytest.mark.parametrize("ip", ["8.8.8.8", "2606:4700:4700::1111"])
def test_single_lookup_and_original_tls_name(monkeypatch, ip):
    conn = GatewayConnection(Gateway(HOST, "/v1/chat/completions"), timeout=7)
    assert conn._context.check_hostname
    answer = resolution(ip)
    lookup = Mock(return_value=[answer])
    raw = Mock()
    wrap = Mock()
    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr(socket, "socket", Mock(return_value=raw))
    monkeypatch.setattr(conn._context, "wrap_socket", wrap)
    conn.connect()
    lookup.assert_called_once_with(HOST + ".", 443, type=socket.SOCK_STREAM)
    raw.connect.assert_called_once_with(answer[4])
    raw.settimeout.assert_called_once_with(7)
    wrap.assert_called_once_with(raw, server_hostname=HOST)
    assert conn.sock is wrap.return_value
    conn.close()


def test_virtual_dns_only_for_exact_fixed_routes():
    from backend.ai_gateway import PRESETS, _allowed

    for fixed in PRESETS:
        assert _allowed("198.18.0.1", fixed)
        assert not _allowed("127.0.0.1", fixed)
        assert not _allowed("192.168.1.12", fixed)
        assert not _allowed("198.18.0.1", Gateway(fixed.host, "/other" + fixed.path))
        assert not _allowed("198.18.0.1", Gateway("other." + fixed.host, fixed.path))
        assert not _allowed("198.18.0.1", Gateway(fixed.host + ".example.com", fixed.path))
    assert not _allowed("198.18.0.1", Gateway(HOST, "/v1/chat/completions"))
