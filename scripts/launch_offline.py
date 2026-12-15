"""Start a loopback-only, disposable competition workspace independent of PAPER2LAB_DB."""

import argparse
import socket
import webbrowser
from pathlib import Path

import uvicorn

from backend import group_example, group_library, group_package, store
from backend.main import create_app


def prepare(directory, receiver=False):
    name = "receiver" if receiver else "sender"
    database = directory / f"demo-{name}.sqlite3"
    first_start = not database.exists()
    store.initialize(database)
    if first_start and not receiver:
        with group_example.example() as source:
            group_package.receive(database, source, group_library.digest(source))
    return database


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--receiver", action="store_true", help="Start a separate receiving library")
    cli.add_argument("--no-browser", action="store_true", help="Only print the page address")
    args = cli.parse_args()
    database = prepare(Path(__file__).resolve().parents[1] / "storage", args.receiver)

    class DemoServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets)
            if not self.started:
                return
            role = "接收端" if args.receiver else "交接端"
            print(f"研迹 Paper2Lab · 模拟演示 · {role}", flush=True)
            print("关闭服务请按 Ctrl+C。浏览器未自动打开时请复制下方地址。", flush=True)
            print(url, flush=True)
            if not args.no_browser:
                webbrowser.open(url)

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/#group=library"
        server = DemoServer(
            uvicorn.Config(create_app(database), log_level="warning", access_log=False)
        )
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
