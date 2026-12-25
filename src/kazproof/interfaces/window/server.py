"""The server behind the window. It listens on this computer only, and it answers nobody who does not know the key of this start."""
from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
import hashlib
import hmac
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import math
import mimetypes
import os
from pathlib import Path
import re
import secrets
import socket
import socketserver
import sys
import threading
import time
from typing import Any
from urllib.parse import quote, unquote

from ...app.outcome import Outcome
from ...domain.errors import Conflict, InvalidInput, KazProofError, NotFound, NotPermitted
from .actions import Action, Context, every
from .door import FILES
from .home import Home
from .jobs import Jobs, failure, shown
from .plain import words

HOST = "127.0.0.1"
WEB = Path(__file__).with_name("web")
KINDS = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".json": "application/json", ".svg": "image/svg+xml"}
BODY = 4_000_000  # bytes of one request
PART = 1 << 18  # bytes of a file that are in memory at a time
LOOK = 0.5  # seconds after which a reader looks whether its connection still has its place
IDLE, HEAD, READ, WRITE = 60.0, 10.0, 30.0, 60.0  # seconds for the next request, its head, its body, and one part of the answer
LINES, STRANGERS = 64, 48  # connections at a time, and how many of them may belong to callers who did not show the key yet
OFFERED, OFFERED_FOR = 200, 8 * 3600.0  # files that the page may fetch, and for how many seconds
SHOWN, SHOWN_FOR = 20, 600.0  # the same for reports that a frame of the page shows
SLEEPY = 150.0  # A browser lets a hidden page speak only about once a minute.
LEFT = 90.0  # after a page said that it closes. Another one that is still open speaks within this time
FRESH = 120.0  # seconds in which an address that works once has to be opened
DOOR, NOTE = ("enter", "knock"), 100_000  # what somebody may ask who does not have the key yet, and the bytes for it
TABLE = Path("/proc/net/tcp")  # every connection with its account. Only Linux has it
ACCOUNT = getattr(os, "getuid", lambda: None)()
ROOT = 0
ONCE = ("Host", "Origin", "Content-Length", "Content-Type", "Expect", "X-KazProof-Key", "X-KazProof-Title", "X-KazProof-Place", "Sec-Fetch-Site", "Sec-Fetch-Mode", "Sec-Fetch-Dest")
POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'; frame-src 'self' blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
REPORT = "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'self'"  # A report runs no script and reaches nobody.
SAFE = {
    "Content-Security-Policy": POLICY, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin", "Cache-Control": "no-store",
}
SAID = {400: "this request cannot be understood", 405: "this address takes GET, HEAD and POST", 414: "this address is too long", 431: "the head of this request is too large", 505: "this version of HTTP is not spoken here"}


@dataclass(frozen=True)
class Offered:
    path: Path
    name: str
    since: float = field(default_factory=time.monotonic)


class Shelf:
    """Files that may be read for a while under an address that nobody can guess. The oldest one makes room."""

    def __init__(self, most: int, seconds: float):
        self.most, self.seconds = most, seconds
        self.files: OrderedDict[str, Offered] = OrderedDict()
        self.lock = threading.Lock()

    def put(self, path: Path, name: str) -> str:
        token = secrets.token_urlsafe(16)
        with self.lock:
            self.files[token] = Offered(path, name)
            while self.files and (len(self.files) > self.most or time.monotonic() - next(iter(self.files.values())).since >= self.seconds):
                self.files.popitem(last=False)
        return token

    def get(self, token: str) -> Offered:
        with self.lock:
            found = self.files.get(token)
        if found is None or time.monotonic() - found.since >= self.seconds:
            raise NotFound("this file is not offered any more, make it again")
        return found


class Window:
    """What the server knows: the settings of the person, the actions, the work under way and the files that may be read."""

    def __init__(self, home: Home, execute: Callable[[Path | None, list[str]], Outcome], actions: Mapping[str, Action] | None = None):
        self.home, self.execute = home, execute
        self.actions = dict(actions) if actions is not None else every()
        self.key = secrets.token_urlsafe(32)
        # A preview from a blob inherits the policy of the page. With this word the page can let the styles of a report through, and nothing else.
        self.safe = {**SAFE, "Content-Security-Policy": POLICY.replace("style-src 'self'", f"style-src 'self' 'nonce-{secrets.token_urlsafe(16)}'")}
        self.jobs = Jobs()
        self.files, self.views = Shelf(OFFERED, OFFERED_FOR), Shelf(SHOWN, SHOWN_FOR)
        self.seen = time.monotonic()
        self.beats = False  # whether a page says from time to time that it is still open
        self.over = threading.Event()
        self.secret = secrets.token_urlsafe(32)  # proves to a second start that this is the window it looks for
        self.words: OrderedDict[str, float] = OrderedDict()  # Each one opens the page one time, until this moment.
        self.port, self.entered, self.left = 0, 0, 0.0
        self.door = 0  # the port that a browser asks first if a person chose the other one, see `door.py`
        self.web = {f"/{p.relative_to(WEB).as_posix()}": p for p in sorted(WEB.rglob("*")) if p.suffix in KINDS}

    def offer(self, path: Path, name: str) -> str:
        return self.files.put(path, name)

    def context(self, given: dict[str, Any]) -> Context:
        """`project` in a request is the ID of a known project. The page never names a path for it."""
        project = self.home.path(given["project"]) if isinstance(given.get("project"), str) and given["project"] else None
        return Context(self.home, lambda words: self.execute(project, words), self.offer, project, self.jobs.tell)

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

    def start(self, name: str, given: Any, *, label: str = "", place: str = "") -> dict[str, Any]:
        call = self.prepared(name, given)[1]
        return {"job": self.jobs.start(name, call, label=label, place=place, project=given.get("project", "")).ident}

    def quit(self, anyway: bool) -> dict[str, Any]:
        """Work is only given up if the person said so."""
        if self.jobs.busy() and not anyway:
            raise Conflict("work is still running")
        return {}

    def page(self, path: str) -> tuple[str, bytes] | None:
        """A file of the page. All texts of a language come in one piece, because a request for each area would take longer."""
        for language in ("en", "ar"):
            if path == f"/texts/{language}.json":
                texts: dict[str, str] = {}
                for name, file in self.web.items():
                    if name.startswith("/texts/") and name.endswith(f".{language}.json"):
                        texts |= json.loads(file.read_text(encoding="utf-8"))
                return KINDS[".json"], json.dumps(texts, ensure_ascii=False).encode("utf-8")
        file = self.web.get("/index.html" if path == "/" else path)
        return (KINDS[file.suffix], file.read_bytes()) if file else None

    def fragment(self, first: str, page: str) -> str:
        """Look and language stand in it only if they were chosen, so that the first picture is right."""
        return f"http://{HOST}:{self.port}/#{self._told(first, page)}"

    def _told(self, first: str, page: str) -> str:
        chosen = "".join(f"&{k}={quote(v, safe='')}" for k, v in (("look", self.home.look), ("language", self.home.language)) if v and v != "system")
        return f"{first}&page={quote(page, safe='')}{chosen}"

    def address(self, page: str = "/", *, patient: bool = False, direct: bool = False) -> str:
        """An address that opens the page one time. The command line of a program, a terminal and the history of a browser keep it, and there it is worth nothing afterwards.

        It has to be opened soon. A `patient` one waits as long as the window is open, for a person who reads it in a terminal. That one always names the port that the person chose, because it can be the only one that leads here, for example through a tunnel."""
        word = secrets.token_urlsafe(32)
        self.words[word] = math.inf if patient else time.monotonic() + FRESH
        while len(self.words) > OFFERED:
            del self.words[next(w for w, until in self.words.items() if until != math.inf)]
        if self.door and not (patient or direct):
            return f"http://{HOST}:{self.door}/#{self._told(f'once={word}', page)}&at={self.port}"
        return self.fragment(f"once={word}", page)

    def enter(self, given: Any) -> dict[str, Any]:
        """The key of this start for a word that works once. Who may ask is decided before, see `Handler._stranger`."""
        made = self.words.pop(given["once"], None) if isinstance(given, dict) and isinstance(given.get("once"), str) else None
        if made is None or time.monotonic() > made:
            raise NotPermitted("this address was used already or is too old, open KazProof again")
        self.entered += 1
        return {"key": self.key}

    def knock(self, given: Any) -> dict[str, Any]:
        """A second start asks for an address. Both sides prove that they know the secret of the note, and neither one says it."""
        nonce, project, proof = (given.get(k) if isinstance(given, dict) else None for k in ("nonce", "project", "proof"))
        if not (isinstance(nonce, str) and isinstance(project, str) and isinstance(proof, str) and proof.isascii()) or not hmac.compare_digest(proof, proven(self.secret, "ask", nonce, project)):
            raise NotPermitted("this is no second start of KazProof")
        found = self.address(f"/project/{self.home.remember(Path(project))['id']}" if project else "/", direct=given.get("direct") is True)
        return {"address": found, "proof": proven(self.secret, "answer", nonce, found)}

    def close(self, wait: float = 5.0) -> bool:
        return self.jobs.close(wait)


def owner(caller: tuple[str, int], here: tuple[str, int], table: Path = TABLE) -> int | None:
    """The account on Linux that holds the end `caller` of a connection to `here`. None if nobody can say it. The number of the port alone does not name a connection, because this computer has more than one address of its own."""
    try:
        ends = [f"{int.from_bytes(socket.inet_aton(at), sys.byteorder):08X}:{port:04X}" for at, port in (caller, here)]
        return next((int(x[7]) for x in map(str.split, table.read_text(encoding="ascii").splitlines()[1:]) if x[1:3] == ends), None)
    except (OSError, ValueError, IndexError):
        return None


def proven(secret: str, *words: str) -> str:
    return hmac.new(secret.encode("utf-8"), json.dumps(words).encode("ascii"), hashlib.sha256).hexdigest()


def knock(port: int, secret: str, project: str = "", *, direct: bool = False, wait: float = 5.0) -> str | None:
    """The address that the open window gives to a second start, `direct` for a person who opens it, or None if nobody answers who knows the secret. Another program can have the port by now, and it learns nothing that it could use."""
    nonce = secrets.token_urlsafe(16)
    line = HTTPConnection(HOST, port, timeout=wait)
    try:
        line.request("POST", "/api/knock", json.dumps({"nonce": nonce, "project": project, "proof": proven(secret, "ask", nonce, project), "direct": direct}))
        told = json.loads(line.getresponse().read(NOTE))
        address, proof = (told.get(k) if isinstance(told, dict) else None for k in ("address", "proof"))
        fits = isinstance(address, str) and isinstance(proof, str) and proof.isascii() and hmac.compare_digest(proof, proven(secret, "answer", nonce, address))
        return address if fits and re.match(rf"http://{re.escape(HOST)}:\d+/#", address) else None
    except (OSError, HTTPException, ValueError, RecursionError):
        return None
    finally:
        line.close()


class Patient(io.RawIOBase):
    """The bytes of one connection until a point in time. A caller who sends one byte a minute would otherwise keep its place for ever."""

    def __init__(self, line: socket.socket, stays: Callable[[], bool]):
        self.line, self.stays, self.until = line, stays, 0.0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        while self.stays():  # On Windows, a reader that waits already does not see that somebody else shut its connection.
            left = self.until - time.monotonic()
            if left <= 0:
                raise TimeoutError("too slow")
            self.line.settimeout(min(left, LOOK))
            try:
                return self.line.recv_into(buffer)
            except TimeoutError:
                pass
        return 0


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version, protocol_version = "KazProof", "", "HTTP/1.1"
    timeout = WRITE
    disable_nagle_algorithm = True
    wbufsize = 1 << 16  # Head and answer leave together. The second of two small writes could wait for the receipt of the first.
    window: Window
    server: Local

    # The connection ---------------------------------------------------------------------------

    def setup(self) -> None:
        super().setup()
        self.rfile.close()
        self.slow = Patient(self.connection, lambda: self.connection in self.server.lines)
        self.rfile = io.BufferedReader(self.slow)
        self.answered = self.unread = self.expects = False

    def handle_one_request(self) -> None:
        self.answered = self.expects = False
        self.slow.until = time.monotonic() + IDLE
        self.server.mark(self.connection, busy=False)
        super().handle_one_request()

    def parse_request(self) -> bool:
        self.server.mark(self.connection, busy=True)
        self.slow.until = time.monotonic() + HEAD
        try:
            if not super().parse_request():
                self.close_connection = True
                return False
        except TimeoutError:
            self._refuse(408, "this request came too slowly")
            return False
        if problem := self._unclear():
            self._refuse(400, problem)
            return False
        return True

    def _unclear(self) -> str:
        """Why two readers could understand this request in two ways. What one of them takes for its end is the beginning of another request for the other one."""
        if self.request_version == "HTTP/0.9":
            return SAID[400]
        heads = self.headers
        if heads.defects or heads.get_payload() or any("\r" in x or "\n" in x for x in heads.values()):
            return "the head of this request is broken"
        if repeated := next((x for x in ONCE if len(heads.get_all(x, [])) > 1), None):
            return f"{repeated} stands in this request more than once"
        if "Transfer-Encoding" in heads:
            return "a request says how long it is"
        if self.command != "POST" and heads.get("Content-Length", "0").strip() != "0":
            return f"{self.command} brings nothing with it" if self.command in ("GET", "HEAD") else SAID[405]
        return ""

    def handle_expect_100(self) -> bool:
        self.expects = True  # The caller is only told to go on after the key was checked.
        return True

    def finish(self) -> None:
        """A caller who is still sending would lose the answer if the connection simply ended, so the rest is taken for a moment and thrown away."""
        if self.unread:
            try:
                self.wfile.flush()
                self.connection.shutdown(socket.SHUT_WR)
                self.slow.until, taken = time.monotonic() + 2, 0
                while taken < 2 * BODY and (some := self.rfile.read1(PART)):
                    taken += len(some)
            except (OSError, ValueError):
                pass
        super().finish()

    def log_message(self, format: str, *args: Any) -> None:
        """Nothing is written about requests. They hold the texts of documents."""

    def version_string(self) -> str:
        return self.server_version

    # Who asks ---------------------------------------------------------------------------------

    def _own(self) -> bool:
        """A page from elsewhere can send requests to this address. It cannot name this host as its own, and it does not know the key. A link on it may open the first page, which knows nothing."""
        here, heads = f"{HOST}:{self.server.server_port}", self.headers
        if heads.get("Host") != here or heads.get("Origin", f"http://{here}") != f"http://{here}":
            return False
        followed = self.command == "GET" and self.path.partition("?")[0] == "/" and (heads.get("Sec-Fetch-Mode"), heads.get("Sec-Fetch-Dest")) == ("navigate", "document")
        return heads.get("Sec-Fetch-Site", "none") in ("same-origin", "none") or followed

    def _from_door(self) -> bool:
        here = f"http://{HOST}"
        return bool(self.window.door) and self.headers.get("Host") == f"{HOST}:{self.server.server_port}" and self.headers.get("Origin") == f"{here}:{self.window.door}"

    def _known(self) -> bool:
        known = hmac.compare_digest(self.headers.get("X-KazProof-Key", "").encode("utf-8", "replace"), self.window.key.encode("ascii"))
        if known:
            self.window.seen = time.monotonic()
            self.server.mark(self.connection, busy=True, known=True)
        return known

    def _stranger(self) -> bool:
        """Whether another account of this computer asks. Linux shows the command line of the browser, with the word in it, to everybody. Root can read the key itself, and it also hands on what comes from outside, for example from a browser of Windows to a Linux below it."""
        return owner(self.client_address[:2], self.server.server_address[:2]) not in (None, ROOT, ACCOUNT)

    # Answers ----------------------------------------------------------------------------------

    def _head(self, status: int, kind: str, size: int, more: Mapping[str, str] = {}) -> None:
        self.answered = True
        if self.request_version == "HTTP/0.9":  # What the library calls a request until it has read the version. Some releases of Python also refuse it under this name, and an answer to it has no status and no head.
            self.request_version = "HTTP/1.0"
        self.connection.settimeout(WRITE)
        self.send_response(status)
        for name, value in {**self.window.safe, "Content-Type": kind, "Content-Length": str(size), **({"Connection": "close"} if self.close_connection else {}), **more}.items():
            self.send_header(name, value)

    def _send(self, status: int, kind: str, data: bytes, more: Mapping[str, str] = {}) -> None:
        self._head(status, kind, len(data), more)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, value: Mapping[str, Any], status: int = 200) -> None:
        if found := words(value):
            value = {**value, "words": found}
        self._send(status, "application/json; charset=utf-8", json.dumps(value, ensure_ascii=False).encode("utf-8", "replace"))

    def _refuse(self, status: int, text: str, more: Mapping[str, str] = {}) -> None:
        self.close_connection = self.unread = True  # The rest of the request was not read.
        data = json.dumps({"ok": False, "error": text, "code": 2}, ensure_ascii=False).encode("utf-8", "replace")
        self._send(status, "application/json; charset=utf-8", data, more)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """What the library refuses by itself. Its own answers are pages that repeat the request."""
        code = 405 if int(code) == 501 else int(code)
        self._refuse(code, SAID.get(code, SAID[400]), {"Allow": "GET, HEAD, POST"} if code == 405 else {})

    def _file(self, offered: Offered, more: Mapping[str, str]) -> None:
        """In parts, because a report can be larger than the memory that is left."""
        try:
            source = offered.path.open("rb")
        except OSError:
            return self._json({"ok": False, "error": "this file is not there any more", "code": 2}, 404)
        kind = mimetypes.guess_type(offered.name)[0] or "application/octet-stream"
        with source:
            left = os.fstat(source.fileno()).st_size
            self._head(200, f"{kind}; charset=utf-8" if kind.startswith("text/") else kind, left, more)
            self.end_headers()
            while self.command != "HEAD" and left and (some := source.read(min(left, PART))):
                self.wfile.write(some)
                left -= len(some)
        if left and self.command != "HEAD":
            self.close_connection = True  # The file became shorter. The browser sees that something is missing.

    # Requests ---------------------------------------------------------------------------------

    def do_GET(self) -> None:
        self._guarded(self._get)

    def do_POST(self) -> None:
        self._guarded(self._post)

    do_HEAD = do_GET

    def _guarded(self, work: Callable[[], None]) -> None:
        """A failure is an answer with its reason, and never a pass. Somebody without the key learns only that there was one."""
        try:
            return work()
        except (Exception, SystemExit) as problem:
            if self.answered:
                raise  # The answer has begun, or the caller is gone.
            text, code = failure(problem) if self._known() else ("this did not work", 4)
            status = (404 if isinstance(problem, NotFound) and self.command != "POST" else 200) if isinstance(problem, KazProofError) or self.command == "POST" else 500
        self._json({"ok": False, "error": text, "code": code}, status)

    def _get(self) -> None:
        path = self.path.partition("?")[0]
        if path == "/fresh" and self._from_door():
            return self._send(200, "text/plain", b"", {"Access-Control-Allow-Origin": self.headers["Origin"], "Access-Control-Allow-Credentials": "true", "Cross-Origin-Resource-Policy": "cross-origin",
                                                       **({} if self.window.entered else {"Clear-Site-Data": '"storage"'})})  # Later it would take the key from an open page.
        if not self._own():
            return self._refuse(403, "this address belongs to KazProof on this computer")
        if path.startswith("/shown/"):  # A frame cannot send the key. Its address is a secret of its own for a few minutes.
            return self._file(self.window.views.get(path.split("/")[2]), {"Content-Security-Policy": REPORT})
        if not path.startswith("/api/"):
            found = self.window.page(path)
            return self._send(200, f"{found[0]}; charset=utf-8", found[1]) if found else self._refuse(404, "there is no such page")
        if not self._known():
            return self._refuse(403, "open KazProof again, this page belongs to an earlier start")
        parts = path.split("/")[2:]
        if parts == ["jobs"]:
            self.window.beats = True
            return self._json({"ok": True, "jobs": self.window.jobs.every()})
        if parts[0] == "jobs" and len(parts) == 2:
            return self._json({"ok": True, **self.window.jobs.find(parts[1]).told()})
        if parts[0] == "files" and len(parts) == 2:
            offered = self.window.files.get(parts[1])
            return self._file(offered, {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(offered.name, safe='')}"})
        self._refuse(404, "there is no such address")

    def _post(self) -> None:
        parts = self.path.split("/")[2:] if self.path.startswith("/api/") else []
        door = len(parts) == 1 and parts[0] in DOOR
        if not self._own() or not self._known() and not door:
            return self._refuse(403, "open KazProof again, this page belongs to an earlier start")
        length, most = self.headers.get("Content-Length", ""), NOTE if door else BODY
        if not length.isdecimal() or not length.isascii() or len(length) > 12 or int(length) > most:
            return self._refuse(413, f"a request has at most {most} bytes and says how many")
        if len(parts) not in (1, 2, 3):
            return self._refuse(404, "there is no such address")
        if self.expects:
            self.send_response_only(100)
            self.end_headers()
            self.wfile.flush()
        self.slow.until = time.monotonic() + READ
        try:
            data = self.rfile.read(int(length))
        except TimeoutError:
            return self._refuse(408, "this request came too slowly")
        if len(data) != int(length):
            return self._refuse(400, "this request was cut off")  # What came could mean something else than the whole.
        if door and self._stranger():
            return self._refuse(403, "this address belongs to another account")  # The word stays good for whom it was made.
        given = _read(data)
        if door:
            try:
                return self._json({"ok": True, **getattr(self.window, parts[0])(given)})
            except KazProofError as problem:  # They cannot have the key yet, and this sentence is for them.
                return self._refuse(403, str(problem))
        if parts == ["bye"]:
            self.window.left = self.window.seen
            return self._json({"ok": True})
        if parts == ["quit"]:
            self.close_connection = True
            self._json({"ok": True, **self.window.quit(isinstance(given, dict) and given.get("anyway") is True)})
            self.wfile.flush()
            return self.window.over.set()
        if len(parts) == 3 and parts[0] == "jobs" and parts[2] == "stop":
            return self._json({"ok": True, **self.window.jobs.stop(parts[1]).brief()})
        if len(parts) == 3 and parts[0] == "files" and parts[2] == "show":
            offered = self.window.files.get(parts[1])
            return self._json({"ok": True, "address": f"/shown/{self.window.views.put(offered.path, offered.name)}/{quote(offered.name, safe='')}"})
        if len(parts) == 2 and parts[0] == "ask":
            return self._json({"ok": True, **self.window.ask(parts[1], given)})
        if len(parts) == 2 and parts[0] == "start":
            return self._json({"ok": True, **self.window.start(parts[1], given, label=self._told("X-KazProof-Title"), place=self._told("X-KazProof-Place"))})
        self._refuse(404, "there is no such address")

    def _told(self, name: str) -> str:
        """A text that the page gave with a piece of work, to find it again after it was loaded anew."""
        return "".join(x for x in unquote(self.headers.get(name, "")) if x.isprintable())[:300]


class Door(Handler):
    """The first stop of a browser if a person chose the port. It has one page and nothing else, see `door.py`."""

    def _get(self) -> None:
        found = FILES.get(self.path.partition("?")[0])
        if not self._own() or found is None:
            return self._refuse(404, "there is no such page")
        kind, data = found
        self._send(200, f"{kind}; charset=utf-8", data, {"Content-Security-Policy": f"default-src 'none'; script-src 'self'; connect-src http://{HOST}:{self.window.port}; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})

    def _post(self) -> None:
        self._refuse(404, "there is no such address")


def _read(data: bytes) -> Any:
    def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        found = dict(pairs)
        if len(found) != len(pairs):
            raise ValueError("a name stands twice")
        return found

    def never(text: str) -> None:
        raise ValueError(f"{text} is no number")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=once, parse_constant=never) if data else {}
    except (ValueError, RecursionError, MemoryError):
        raise InvalidInput("the request is no JSON") from None


@dataclass
class Line:
    busy: bool = True
    known: bool = False


class Local(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"  # On Windows another program could otherwise take the address of a running window. Elsewhere it only allows to start again at once.
    request_queue_size = LINES

    def __init__(self, *given: Any):
        self.lines: OrderedDict[socket.socket, Line] = OrderedDict()
        self.lock = threading.Lock()
        super().__init__(*given)

    def server_bind(self) -> None:
        """Without the name of this computer, which the library would look up in the network."""
        if exclusive := getattr(socket, "SO_EXCLUSIVEADDRUSE", None):
            self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def mark(self, line: socket.socket, *, busy: bool, known: bool | None = None) -> None:
        with self.lock:
            if found := self.lines.get(line):
                found.busy = busy
                found.known = found.known or bool(known)

    def process_request(self, request: socket.socket, client_address: Any) -> None:
        """A new caller gets the place of a connection that only waits, or else of the oldest one that is still asking without the key. Otherwise any program of this computer could keep the person out with requests that never end. If all of them know the key and are in use, it is told to come back."""
        with self.lock:
            strangers = [x for x, line in self.lines.items() if not line.known]
            full = len(strangers) >= STRANGERS or len(self.lines) >= LINES
            some = strangers if len(strangers) >= STRANGERS else [*strangers, *self.lines]  # Too many callers without the key make room among themselves.
            waits = next((x for x in some if not self.lines[x].busy), next(iter(strangers), None)) if full else None
            if waits is not None:
                del self.lines[waits]
                try:
                    waits.shutdown(socket.SHUT_RDWR)  # Its thread finds that it has no place any more, and closes it.
                except OSError:
                    pass
            if not full or waits is not None:
                self.lines[request] = Line()
        if request in self.lines:
            return super().process_request(request, client_address)
        try:
            request.settimeout(0.05)
            text = b'{"ok": false, "error": "too many connections, try again in a moment", "code": 2}'
            request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json\r\nContent-Length: %d\r\nRetry-After: 1\r\nConnection: close\r\n\r\n" % len(text) + text)
            request.shutdown(socket.SHUT_WR)
            request.recv(1 << 16)
        except OSError:
            pass
        self.shutdown_request(request)

    def shutdown_request(self, request: Any) -> None:
        with self.lock:
            self.lines.pop(request, None)
        super().shutdown_request(request)

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A browser that leaves before the answer has ended is no failure. Anything else is one line without the content of the request."""
        problem = sys.exc_info()[1]
        if not isinstance(problem, (ConnectionError, TimeoutError)) and sys.stderr is not None:
            print(f"kazproof: a request could not be answered, {type(problem).__name__}", file=sys.stderr)


def door(window: Window) -> Local:
    server = Local((HOST, 0), type("Bound", (Door,), {"window": window}))
    window.door = server.server_port
    return server


def listen(window: Window, port: int = 0) -> Local:
    server = Local((HOST, port), type("Bound", (Handler,), {"window": window}))
    window.port = server.server_port
    return server


def serve(window: Window, *, port: int = 0, page: str = "/", show: Callable[[str], None], idle: float | None = None, tell: Callable[[str], Any] = lambda text: None, wait: float = 15.0) -> None:
    """Until the person quits, presses Ctrl+C, or closed the page `idle` seconds ago and no work is left. It ends sooner if the page could say that it closes."""
    server = listen(window, port)
    first = door(window) if port else None
    thread = threading.Thread(target=server.serve_forever, args=(0.1,), name="kazproof-window", daemon=True)
    thread.start()
    if first:
        threading.Thread(target=first.serve_forever, args=(0.1,), name="kazproof-door", daemon=True).start()
    try:
        show(window.address(page, patient=True))
        before = time.monotonic()
        while thread.is_alive() and not window.over.wait(0.5):
            now = time.monotonic()
            if now - before > 10:
                window.seen = now  # The computer slept, and the page could not speak.
            before = now
            closed = window.left == window.seen and now - window.left > LEFT  # Nobody has asked for anything since the page went.
            if idle is not None and (closed or now - window.seen > (max(idle, SLEEPY) if window.beats else idle)) and not window.jobs.busy():
                break
    finally:
        try:
            if window.jobs.busy():
                tell("KazProof ends after the current step. Everything that is stored is kept. Press Ctrl+C again to end at once.")
            window.close(wait)  # The page can still ask how its work ended.
        finally:
            for one in (server, first):
                if one:
                    one.shutdown()
                    one.server_close()
