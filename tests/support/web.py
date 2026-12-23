"""A small site on this computer, which answers as a test tells it to."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
from typing import Any

HTML = {"Content-Type": "text/html; charset=utf-8"}
Reply = tuple[int, Mapping[str, str], bytes]


def page(title: str, body: str, language: str = "en", head: str = "") -> str:
    return f'<!doctype html><html lang="{language}"><head><title>{title}</title>{head}</head><body><main><h1>{title}</h1>{body}</main></body></html>'


class Web:
    """`pages` maps a path to a text, to a whole reply or to a function of the request. Everything else is missing."""

    def __init__(self, pages: Mapping[str, Any]):
        self.pages: dict[str, Any] = dict(pages)
        self.requests: list[tuple[str, dict[str, str]]] = []
        self.bodies: list[bytes] = []  # of requests that sent something
        web = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self) -> None:
                web.bodies.append(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                self.do_GET()

            def do_GET(self) -> None:
                web.requests.append((self.path, {k.casefold(): v for k, v in self.headers.items()}))
                found = web.pages.get(self.path)
                if isinstance(found, Callable):
                    found = found(self)
                    if found is None:
                        return  # The function wrote its own answer.
                if found is None:
                    found = 404, HTML, b"<title>Not found</title>"
                status, headers, body = found if isinstance(found, tuple) else (200, HTML, found)
                body = body.encode("utf-8") if isinstance(body, str) else body
                self.send_response(status)
                for name, value in {"Content-Length": str(len(body)), **headers}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: Any) -> None:
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *_: None  # A client that hangs up is part of some tests.
        self.address = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def asked(self) -> list[str]:
        return [path for path, _ in self.requests]


def moved(target: str, status: int = 302) -> Reply:
    return status, {"Location": target}, b""
