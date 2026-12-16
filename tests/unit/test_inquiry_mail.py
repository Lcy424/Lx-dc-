"""Submission never reaches a real SMTP host during tests."""

import smtplib
import socket
import ssl
from email import policy
from email.message import EmailMessage

import pytest

from backend import inquiry_mail as mail

PARENT = "<unit@example.org>"
TO = "graduate@example.org"


@pytest.mark.parametrize(
    "address",
    [
        "::1",
        "::",
        "127.0.0.1",
        "10.0.0.1",
        "169.254.0.1",
        "0.0.0.0",
        "172.17.10.1",
        "fe80::1",
        "ff02::2",
        "::ffff:127.0.0.1",
        "198.18.0.5",
    ],
)
def test_custom_server_must_resolve_to_public_address(address):
    assert not mail.allowed("smtp.example.org", address)


def test_reject_mixed_dns_before_connect(monkeypatch):
    def resolve(name, port, **kw):
        return [
            (socket.AF_INET, socket.SOCK_STREAM, 0, "", (addr, port))
            for addr in ("8.8.8.8", "127.0.0.1")
        ]

    monkeypatch.setattr(mail.socket, "getaddrinfo", resolve)
    monkeypatch.setattr(mail.socket, "socket", lambda *args: pytest.fail("unexpected connection"))
    with pytest.raises(OSError):
        mail.connect_public("smtp.example.org", 465, 1)


@pytest.mark.parametrize(
    ("port", "failure", "expected"),
    [
        (465, None, "accepted"),
        (587, None, "accepted"),
        (465, "quit", "accepted"),
        (587, "tls", "failed"),
        (465, "auth", "failed"),
        (587, "reject", "failed"),
        (465, "no response", "uncertain"),
        (465, "certificate", "failed"),
    ],
)
def test_no_secret_disclosure_or_unsafe_retry(monkeypatch, port, failure, expected):
    events = []
    secret = "simulated-only"

    class Server:
        context = object()

        def __init__(self, host, value):
            assert host == "smtp.example.org" and value == port
            if failure == "certificate":
                raise ssl.SSLCertVerificationError(secret)

        def starttls(self, *, context):
            events.append("tls")
            if failure == "tls":
                raise smtplib.SMTPNotSupportedError(secret)

        def login(self, name, value):
            assert port == 465 or events == ["tls"]
            assert name == "new@example.org" and value == secret
            events.append("auth")
            if failure == "auth":
                raise smtplib.SMTPAuthenticationError(535, secret.encode())

        def send_message(self, msg):
            events.append("submit")
            if failure == "no response":
                raise TimeoutError(secret)
            if failure == "reject":
                raise smtplib.SMTPDataError(555, secret.encode())

        def quit(self):
            if failure == "quit":
                raise OSError(secret)

        def close(self):
            events.append("close")

    monkeypatch.setattr(mail, "Submission", Server)
    msg = mail.message("new@example.org", TO, "请问", "正文", PARENT)
    result = mail.deliver("smtp.example.org", port, secret, msg)
    assert result.status == expected and secret not in str(result)
    assert events.count("submit") == int(failure not in ("auth", "tls", "certificate"))
    if failure == "tls":
        assert "auth" not in events


def reply():
    msg = EmailMessage()
    msg["From"] = TO
    msg["In-Reply-To"] = PARENT
    msg.set_content("这条尚待核实。")
    return msg


def test_reply_references_and_plain_html():
    msg = reply()
    del msg["In-Reply-To"]
    msg["References"] = "<other@example.org> " + PARENT
    msg.set_content(
        '<head><style>ignored</style></head><p>数据 &amp; 记录</p><img src="https://example.org/a"><script>ignored</script>',
        subtype="html",
    )
    assert mail.reply_text(msg.as_bytes(), PARENT, TO) == "数据 & 记录"


@pytest.mark.parametrize(
    "case",
    [
        "unrelated",
        "address",
        "duplicate",
        "unsigned",
        "attachment",
        "references",
        "empty",
        "limit",
        "garbage",
    ],
)
def test_reject_unrelated_replies_and_attachments(case):
    msg = reply()
    if case == "unrelated":
        msg.replace_header("In-Reply-To", "<other@example.org>")
    if case == "address":
        msg.replace_header("From", "someone@example.org")
    if case == "duplicate":
        msg.replace_header("From", TO + ", other@example.org")
    if case == "unsigned":
        del msg["From"]
    if case == "attachment":
        msg.add_header("Content-Disposition", "attachment", filename="private.txt")
    if case == "references":
        msg.replace_header("In-Reply-To", "<other@example.org>")
        msg["References"] = PARENT
    if case == "empty":
        msg.set_content(" ")
    data = msg.as_bytes(policy=policy.SMTP)
    if case == "limit":
        data += b"x" * mail.MAX_EML
    if case == "garbage":
        data = b"\xfe\xffnot-mail"
    with pytest.raises(ValueError):
        mail.reply_text(data, PARENT, TO)
