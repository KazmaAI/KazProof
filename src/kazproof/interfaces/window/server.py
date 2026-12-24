"""The server behind the window. It listens on this computer only, and it answers nobody who does not know the key of this start."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import secrets
import threading
import time
from typing import Any
from urllib.parse import quote

from ... import __version__
from ...app.outcome import Outcome
from ...domain.errors import InvalidInput, KazProofError, NotFound
from .actions import Action, Context, every
from .home import Home
from .jobs import Jobs, failure, shown

HOST = "127.0.0.1"
WEB = Path(__file__).with_name("web")
KINDS = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".json": "application/json", ".svg": "image/svg+xml"}
BODY = 4_000_000  # bytes of one request
SAFE = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'nonce-{nonce}'; img-src 'self' blob: data:; connect-src 'self'; frame-src blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin", "Cross-Origin-Opener-Policy": "same-origin", "Cache-Control": "no-store",
}


@dataclass(frozen=True)
class Offered:
    path: Path
    name: str


class Window:
    """What the server knows: the settings of the person, the actions, the work under way and the files that may be read."""

    def __init__(self, home: Home, execute: Callable[[Path | None, list[str]], Outcome], actions: Mapping[str, Action] | None = None):
        self.home, self.execute = home, execute
        self.actions = dict(actions) if actions is not None else every()
        self.key = secrets.token_urlsafe(32)
        # A preview from a blob inherits the policy of the page. With this word the page can let the styles of a report through, and nothing else.
        self.safe = {**SAFE, "Content-Security-Policy": SAFE["Content-Security-Policy"].format(nonce=secrets.token_urlsafe(16))}
        self.jobs = Jobs()
        self.files: dict[str, Offered] = {}
        self.seen = time.monotonic()
        self.web = {f"/{p.relative_to(WEB).as_posix()}": p for p in sorted(WEB.rglob("*")) if p.suffix in KINDS}

    def offer(self, path: Path, name: str) -> str:
        token = secrets.token_urlsafe(16)
        self.files[token] = Offered(path, name)
        return token

    def context(self, given: dict[str, Any]) -> Context:
        """`project` in a request is the ID of a known project. The page never names a path for it."""
        project = self.home.path(given["project"]) if isinstance(given.get("project"), str) and given["project"] else None
        return Context(self.home, lambda words: self.execute(project, words), self.offer, project)

    def prepared(self, name: str, given: Any) -> tuple[Action, Callable[[], Any]]:
        action = self.actions.get(name)
        if action is None:
            raise NotFound(f"there is no action {name}")
        action.check(given)
        context = self.context(given)
        return action, lambda: action.call(context, given)

    def ask(self, name: str, given: Any) -> dict[str, Any]:
        action, call = self.prepared(name, given)
        if action.long:
            raise InvalidInput(f"{name} takes long and has to be started")
        return shown(call())

    def start(self, name: str, given: Any) -> dict[str, Any]:
        return {"job": self.jobs.start(name, self.prepared(name, given)[1]).ident}

    def close(self) -> None:
        self.jobs.close()


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version = f"KazProof/{__version__}", "", "HTTP/1.1"
    timeout = 60
    window: Window
    server: ThreadingHTTPServer

    def log_message(self, format: str, *args: Any) -> None:
        """Nothing is written about requests. They hold the texts of documents."""

    def _own(self) -> bool:
        """A page from elsewhere can send requests to this address. It cannot name this host as its own, and it does not know the key."""
        here = f"{HOST}:{self.server.server_port}"
        return self.headers.get("Host") == here and self.headers.get("Origin", f"http://{here}") == f"http://{here}"

    def _known(self) -> bool:
        return hmac.compare_digest(self.headers.get("X-KazProof-Key", "").encode("utf-8", "replace"), self.window.key.encode("ascii"))

    def _send(self, status: int, kind: str, data: bytes, more: Mapping[str, str] = {}) -> None:
        self.send_response(status)
        for name, value in {**self.window.safe, "Content-Type": kind, "Content-Length": str(len(data)), **more}.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, value: Mapping[str, Any], status: int = 200) -> None:
        self._send(status, "application/json; charset=utf-8", json.dumps(value, ensure_ascii=False).encode("utf-8", "replace"))

    def _refuse(self, status: int, text: str) -> None:
        self.close_connection = True  # The rest of the request was not read.
        self._json({"ok": False, "error": text, "code": 2}, status)

    def do_GET(self) -> None:
        path = self.path.partition("?")[0]
        if not self._own():
            return self._refuse(403, "this address belongs to KazProof on this computer")
        if not path.startswith("/api/"):
            file = self.window.web.get("/index.html" if path == "/" else path)
            return self._send(200, f"{KINDS[file.suffix]}; charset=utf-8", file.read_bytes()) if file else self._refuse(404, "there is no such page")
        if not self._known():
            return self._refuse(403, "open KazProof again, this page belongs to an earlier start")
        self.window.seen = time.monotonic()
        parts = path.split("/")[2:]
        try:
            if parts[0] == "jobs" and len(parts) == 2:
                return self._json({"ok": True, **self.window.jobs.find(parts[1]).told()})
            if parts[0] == "files" and len(parts) == 2 and (file := self.window.files.get(parts[1])):
                kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
                return self._send(200, kind, file.path.read_bytes(), {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(file.name)}"})
        except KazProofError as error:
            return self._json({"ok": False, "error": str(error), "code": error.exit_code}, 404)
        except OSError:
            return self._refuse(404, "this file is not there any more")
        self._refuse(404, "there is no such address")

    def do_POST(self) -> None:
        if not self._own() or not self._known():
            return self._refuse(403, "open KazProof again, this page belongs to an earlier start")
        self.window.seen = time.monotonic()
        length = self.headers.get("Content-Length", "")
        if not length.isdecimal() or not length.isascii() or int(length) > BODY:
            return self._refuse(413, f"a request has at most {BODY} bytes and says how many")
        data = self.rfile.read(int(length))
        parts = self.path.split("/")[2:] if self.path.startswith("/api/") else []
        try:
            if len(parts) == 3 and parts[0] == "jobs" and parts[2] == "stop":
                return self._json({"ok": True, **self.window.jobs.stop(parts[1]).told()})
            if len(parts) != 2 or parts[0] not in ("ask", "start"):
                return self._refuse(404, "there is no such address")
            try:
                given = json.loads(data.decode("utf-8")) if data else {}
            except (ValueError, RecursionError):
                raise InvalidInput("the request is no JSON") from None
            self._json({"ok": True, **getattr(self.window, parts[0])(parts[1], given)})
        except (Exception, SystemExit) as problem:  # A failure is an answer with its reason, and never a pass.
            text, code = failure(problem)
            self._json({"ok": False, "error": text, "code": code})


class Local(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # Another program could otherwise take the address of a running window.


def listen(window: Window, port: int = 0) -> Local:
    return Local((HOST, port), type("Bound", (Handler,), {"window": window}))


def address(server: Local, page: str = "/") -> str:
    """The key stands in the fragment, which a browser sends to nobody. The page takes it out of the address at once."""
    return f"http://{HOST}:{server.server_port}/#key={server.RequestHandlerClass.window.key}&page={quote(page, safe='')}"


def serve(window: Window, *, port: int = 0, page: str = "/", show: Callable[[str], None], idle: float | None = None) -> None:
    """Until the person quits, presses Ctrl+C, or closed the page `idle` seconds ago and no work is left."""
    server = listen(window, port)
    thread = threading.Thread(target=server.serve_forever, name="kazproof-window", daemon=True)
    thread.start()
    try:
        show(address(server, page))
        while thread.is_alive():
            thread.join(0.5)
            if idle is not None and time.monotonic() - window.seen > idle and not window.jobs.busy():
                break
    finally:
        server.shutdown()
        server.server_close()
        window.close()
