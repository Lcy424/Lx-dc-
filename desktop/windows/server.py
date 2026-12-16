"""Private loopback service tied to the lifetime of one desktop window."""

import hmac
import os
import re
import socket
import sys
import threading
from pathlib import Path

import uvicorn
from starlette.responses import PlainTextResponse

from backend.main import create_app
from desktop.windows.credentials import UserVault

HEADER = b"x-paper2lab-session"


def desktop_app(database: Path, secret: bytes, port: int):
    """Authenticate static files and APIs before parsing even a large upload."""
    app = create_app(database)
    # Keep credentials outside the library and its backups. Every WebView
    # uses this same guarded service, even after the localhost port changes.
    root = database.parent.parent if database.parent.name == "data" else database.parent
    app.state.ai_vault = UserVault(root / "private" / "ai-profiles.bin")
    host = f"127.0.0.1:{port}".encode("ascii")

    async def protected(scope, receive, send):
        if scope["type"] == "http":
            headers = scope["headers"]
            keys = [v for k, v in headers if k.lower() == HEADER]
            hosts = [v for k, v in headers if k.lower() == b"host"]
            if hosts != [host] or len(keys) != 1 or not hmac.compare_digest(keys[0], secret):
                denied = PlainTextResponse("Forbidden", 403, headers={"Cache-Control": "no-store"})
                return await denied(scope, receive, send)
            # The app and all of its optional outgoing integrations never need this key.
            scope = dict(scope, headers=[(k, v) for k, v in headers if k.lower() != HEADER])
        return await app(scope, receive, send)

    return protected


def main() -> int:
    # Only the parent process knows this value. Do not accept it from argv or a URL.
    line = sys.stdin.buffer.readline(68)
    if not re.fullmatch(rb"[0-9a-f]{64}\r?\n", line):
        return 2
    root = Path(os.environ["LOCALAPPDATA"])
    if not root.is_absolute():
        return 2
    database = root / "Paper2Lab" / "data" / "paper2lab.sqlite3"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

        class DesktopServer(uvicorn.Server):
            async def startup(self, sockets=None):
                await super().startup(sockets)
                if self.started:
                    print(f"READY {port}", flush=True)

        server = DesktopServer(
            uvicorn.Config(
                desktop_app(database, line.strip(), port),
                host="127.0.0.1",
                ws="none",
                proxy_headers=False,
                access_log=False,
                log_level="error",
                server_header=False,
            )
        )

        def watch_parent():
            # The pipe closes both on normal exit and if the owner process dies.
            try:
                os.read(sys.stdin.fileno(), 1)
            finally:
                server.should_exit = True

        threading.Thread(target=watch_parent, daemon=True).start()
        server.run(sockets=[sock])
        return 0 if server.started else 1


if __name__ == "__main__":
    sys.exit(main())
