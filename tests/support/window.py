"""A window with its own settings folder and a project, for tests of actions and pages."""
from __future__ import annotations

from functools import partial
import http.client
import json
from pathlib import Path
import socket
import threading
import time
from typing import Any
from unittest.mock import patch

from kazproof.app import skills
from kazproof.app.outcome import Outcome
from kazproof.assist import known
from kazproof.interfaces import cli, commands
from kazproof.interfaces.window import home, server
from kazproof.interfaces.window.actions import PROJECT
from support.browser import connected, free, understood
from support.project import ProjectCase


def execute(project: Path | None, words: list[str]) -> Outcome:
    """Without a person, so also without a permission file. `WindowCase` uses what the window itself uses."""
    return commands.execute(cli.resolve([str(project) if w == PROJECT else w for w in words]))


ALONE = "\n# Here the rules decide alone"  # begins the last part of the example projects, which switches the judge off


def judging(config: Path) -> None:
    """An example with the judge on, as every project has it that says nothing about it."""
    text, found, _ = config.read_text(encoding="utf-8").partition(ALONE)
    assert found, f"{config} says nothing about the judge"
    config.write_text(text, encoding="utf-8")


class WindowCase(ProjectCase):
    """`self.ask("projects.list")`, `self.job("audit.run", project=…)`, `self.address("/")` for a browser."""

    def setUp(self):
        super().setUp()
        nothing = patch.object(known.Known, "find", lambda one: None)  # A test finds no real AI program of this computer. `Pretending` gives it invented ones.
        nothing.start()
        self.addCleanup(nothing.stop)
        account = patch.object(skills, "home", lambda: self.base / "account")  # A test writes no instructions into the folders of the person who runs it.
        account.start()
        self.addCleanup(account.stop)
        self.home = home.Home(self.base / "home")
        self.window = server.Window(self.home, partial(cli.pressed, self.home))
        self.server = server.listen(self.window, free())
        self.port = self.server.server_port
        thread = threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True)
        thread.start()

        def end():
            self.server.shutdown()
            self.server.server_close()
            self.window.close()
            thread.join(10)
        self.addCleanup(end)

    def address(self, page: str = "/") -> str:
        """It holds the key, so that a test can open it again and again. The program gives nobody such an address, see `DoorTests`."""
        return self.window.fragment(f"key={self.window.key}", page)

    def send(self, method: str, path: str, body: bytes | None = None, **headers: str | None) -> tuple[int, dict[str, str], bytes]:
        """One raw request. A header with None is left out."""
        given = {"X-KazProof-Key": self.window.key, "Host": f"127.0.0.1:{self.port}", **{k.replace("_", "-"): v for k, v in headers.items()}}
        line = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        line.sock = connected(self.port)
        try:
            line.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            if body is not None and "Content-Length" not in given:
                given["Content-Length"] = str(len(body))
            for name, value in given.items():
                if value is not None:
                    line.putheader(name, value)
            line.endheaders(body)
            answer = line.getresponse()
            heads, data = dict(answer.getheaders()), answer.read()
            if method != "HEAD" and heads.get("Content-Type", "").startswith("application/json"):
                understood(data, f"{method} {path}, status {answer.status}, {heads}")
            return answer.status, heads, data
        finally:
            line.close()

    def raw(self, *parts: bytes, more: bool = False, seconds: float = 10) -> bytes:
        """Everything that comes back for these bytes until the server ends the connection. `more` leaves our side open, as a caller does who is still sending."""
        with connected(self.port, seconds) as line:
            for part in parts:
                line.sendall(part)
            if not more:
                line.shutdown(socket.SHUT_WR)
            found = b""
            while some := line.recv(1 << 16):
                found += some
            return found

    def head(self, method: str = "POST", path: str = "/api/ask/projects.list", *lines: str) -> bytes:
        """The head of a request that is allowed, with these lines more."""
        return "\r\n".join([f"{method} {path} HTTP/1.1", f"Host: 127.0.0.1:{self.port}", f"X-KazProof-Key: {self.window.key}", *lines, "", ""]).encode("latin-1")

    def call(self, address: str, /, **given: Any) -> dict[str, Any]:
        return json.loads(self.send("POST", address, json.dumps(given).encode("utf-8"))[2])

    def ask(self, name: str, /, *, ok: bool = True, **given: Any) -> Any:
        told = self.call(f"/api/ask/{name}", **given)
        self.assertEqual(told["ok"], ok, told)
        return told.get("outcome", told.get("result")) if ok else told

    def job(self, name: str, /, *, state: str = "done", **given: Any) -> dict[str, Any]:
        told = self.call(f"/api/start/{name}", **given)
        self.assertTrue(told["ok"], told)
        until = time.monotonic() + 60
        while (now := json.loads(self.send("GET", f"/api/jobs/{told['job']}")[2]))["state"] in ("waiting", "running"):
            self.assertLess(time.monotonic(), until, now)
            time.sleep(0.02)
        self.assertEqual(now["state"], state, now)
        return now

    def sample(self, page: Any, path: str = "/sample") -> None:
        """Open the page with every building block. The window itself does not know it."""
        self.window.web["/sample.js"] = Path(__file__).with_name("sample.js")
        page.open(self.address())
        page.wait("document.body.dataset.ready")
        page.js(f"(async () => {{ const {{ app }} = await import('/app.js'), sample = await import('/sample.js'); globalThis.app = app; globalThis.seen = sample.seen; if (!app.pages.includes(sample.pages[0])) app.pages.push(...sample.pages); app.go({json.dumps(path)}); }})()")
        page.wait(f"location.hash === {json.dumps('#' + path)} && document.body.dataset.ready !== '1' && !document.querySelector('#page[aria-busy=true]')")

    def known(self, path: Path | None = None) -> str:
        """The ID of a project that the window knows."""
        return self.ask("projects.open", path=str(path or self.base / "project.toml"))["id"]
