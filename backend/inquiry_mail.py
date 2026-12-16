"""Single-recipient SMTP submission and local extraction of an explicitly chosen reply."""

import re
import smtplib
import socket
import ssl
from contextlib import closing, suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from email import policy
from email.errors import MessageError
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import format_datetime
from html.parser import HTMLParser
from ipaddress import ip_address, ip_network

MAX_EML = 1024 * 1024
SMTP_TIMEOUT = 15
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", re.ASCII | re.IGNORECASE)
MAILBOX = re.compile(
    r"[a-z0-9!#$%&'*+/=?^_~|-]+(?:\.[a-z0-9!#$%&'*+/=?^_~|-]+)*", re.ASCII | re.IGNORECASE
)
PRESETS = {"qq.com": "smtp.qq.com", "163.com": "smtp.163.com", "gmail.com": "smtp.gmail.com"}
PUBLIC_V6 = ip_network("2000::/3")
PROXY_DNS = ip_network("198.18.0.0/15")


def domain(name: str) -> str:
    labels = name.split(".")
    if (
        len(name) > 253
        or len(labels) < 2
        or not all(LABEL.fullmatch(s) for s in labels)
        or not re.fullmatch("[a-zA-Z]{2,63}", labels[-1])
    ):
        raise ValueError("请填写完整域名。")
    return name.lower()


def mailbox(value: str) -> str:
    part, _, host = value.partition("@")
    if len(value) > 254 or len(part) > 64 or not MAILBOX.fullmatch(part):
        raise ValueError("请填写一个完整的邮箱地址，不含姓名或其他收件人。")
    return part + "@" + domain(host)


def server(value: str) -> str:
    host = domain(value)
    if host.split(".")[-1] in {
        "internal",
        "local",
        "localhost",
        "lan",
        "test",
        "invalid",
        "home",
        "arpa",
        "localdomain",
        "example",
        "onion",
    }:
        raise ValueError("请使用邮箱服务提供的公网 SMTP 域名。")
    return host


def message(sender, recipient, subject, body, mid):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = mailbox(sender)
    msg["To"] = mailbox(recipient)
    msg["Message-ID"] = mid
    msg["Date"] = format_datetime(datetime.now(UTC))
    msg.set_content(body, cte="quoted-printable")
    return msg


def allowed(host, address):
    ip = ip_address(address)
    # As with the model gateway, a DNS proxy may synthesize addresses for known services.
    if host in PRESETS.values() and ip in PROXY_DNS:
        return True
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        return False
    return ip.version == 4 or (
        ip in PUBLIC_V6 and not ip.scope_id and ip.sixtofour is None and ip.teredo is None
    )


def connect_public(host, port, timeout):
    addresses = socket.getaddrinfo(host + ".", port, type=socket.SOCK_STREAM)
    if not addresses or any(
        family not in (socket.AF_INET, socket.AF_INET6) or not allowed(host, addr[0])
        for family, _, _, _, addr in addresses
    ):
        raise OSError("SMTP address unavailable")
    # Use exactly the address we checked. TLS still authenticates the requested hostname.
    family, kind, proto, _, address = addresses[0]
    conn = socket.socket(family, kind, proto)
    try:
        conn.settimeout(timeout)
        conn.connect(address)
        return conn
    except BaseException:
        conn.close()
        raise


class Submission(smtplib.SMTP):
    def __init__(self, host, port):
        self.context = ssl.create_default_context()
        super().__init__(host, port, local_hostname="[127.0.0.1]", timeout=SMTP_TIMEOUT)

    def _get_socket(self, host, port, timeout):
        conn = connect_public(host, port, timeout)
        if port == 587:
            return conn
        try:
            return self.context.wrap_socket(conn, server_hostname=host)
        except BaseException:
            conn.close()
            raise


@dataclass(frozen=True)
class Result:
    status: str
    notice: str


def deliver(host, port, code, msg):
    """No automatic retries. A lost acknowledgment after DATA can mean a sent message."""
    started = False
    try:
        with closing(Submission(server(host), port)) as client:
            if port == 587:
                client.starttls(context=client.context)
            client.login(str(msg["From"]), code)
            started = True
            client.send_message(msg)
            # The final DATA reply is authoritative, even if the server closes before QUIT.
            with suppress(OSError, ValueError):
                client.quit()
            return Result("accepted", "发件服务器已接受，尚不能确认对方收到。")
    except smtplib.SMTPAuthenticationError:
        return Result("failed", "认证未通过。请核对发件邮箱、SMTP 授权码和服务开通状态。")
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError):
        return Result("failed", "服务器拒绝了地址或邮件。请核对收发邮箱与发送限制。")
    except smtplib.SMTPNotSupportedError:
        return Result("failed", "服务器不支持所选的加密方式或授权码登录。")
    except ssl.SSLCertVerificationError:
        return Result("failed", "服务器证书核验失败，请核对 SMTP 域名。")
    except (OSError, ValueError, RuntimeError):
        if started:
            return Result("uncertain", "未获得最终回执，可能已经发出。请先核实，避免重复发送。")
        return Result("failed", "无法安全连接或登录。请检查服务器域名、网络及加密端口。")


class PlainHTML(HTMLParser):
    """Display-only text from HTML-only replies. No browser document or remote resources."""

    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script", "head", "template"):
            self.hidden += 1
        if tag in ("p", "div", "br", "li", "tr", "blockquote"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("style", "script", "head", "template") and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def reply_text(raw: bytes, parent: str, recipient: str) -> str:
    """Require a direct thread match. Header matching does not authenticate the author."""
    if not raw or len(raw) > MAX_EML:
        raise ValueError("请选择不超过 1 MiB 的 .eml，或手动摘录。")
    try:
        mail = BytesParser(policy=policy.default).parsebytes(raw)
        sender = mail["From"]
        if len(mail.get_all("From", [])) != 1 or sender.defects or len(sender.addresses) != 1:
            raise ValueError
        if sender.addresses[0].addr_spec.casefold() != recipient.casefold():
            raise ValueError
        parents = mail.get_all("In-Reply-To", [])
        chain = mail.get_all("References", [])
        if parents:
            if len(parents) != 1 or str(parents[0]).strip() != parent:
                raise ValueError
        elif len(chain) != 1 or str(chain[0]).split()[-1] != parent:
            raise ValueError
        part = mail.get_body(preferencelist=("plain", "html"))
        if part is None or part.is_attachment() or part.get_filename():
            raise ValueError
        if part.get_content_type() not in ("text/plain", "text/html"):
            raise ValueError
        text = part.get_content()
        if part.get_content_type() == "text/html":
            parser = PlainHTML()
            parser.feed(text)
            parser.close()
            text = re.sub("\n{3,}", "\n\n", "".join(parser.parts))
        if not text.strip() or "\x00" in text:
            raise ValueError
        return text.strip()
    except (
        MessageError,
        LookupError,
        ValueError,
        AttributeError,
        RecursionError,
        TypeError,
        AssertionError,
        OverflowError,
    ):
        # Parsing third-party MIME can raise many library-specific errors. Don't echo a header.
        raise ValueError("无法匹配原询问或读取正文。请核对发件人、回复关系，或手动摘录。") from None
