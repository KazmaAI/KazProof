"""A real browser without a window, driven over its debugging port with the standard library. For tests of pages only."""
from __future__ import annotations

import base64
import errno
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import random
import secrets
import shutil
import socket
import struct
import subprocess
import tempfile
import time
from typing import Any
from urllib.parse import urlsplit

from kazproof.interfaces.window.program import prepare

PLACES = ("C:/Program Files/Google/Chrome/Application/chrome.exe", "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
          "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
CHROME = next((p for p in (*PLACES, *(shutil.which(n) or "" for n in ("google-chrome", "chromium", "chromium-browser"))) if p and Path(p).is_file()), None)

# Whether the former page still stands there. A browser changes the address first and tells the page about it a moment later. In between, that page looks finished, and it has the address of the next one.
COMING = "(document.querySelector('#page > [inert]') || document.body?.dataset.entry && document.body.dataset.entry !== history.state?.entry)"


def understood(data: str | bytes, asked: str) -> Any:
    """What JSON says. If it is none, the message tells who answered what, because the place of a character tells nothing."""
    try:
        return json.loads(data)
    except ValueError as problem:
        raise AssertionError(f"no JSON ({problem}) but {data[:500]!r}, {len(data)} long, as the answer to {asked}") from problem


def free() -> int:
    """A port for the server of a test, below those that a system gives to whoever connects. Such a number can have belonged to a caller a moment ago, and if the server of that connection ended it first, Windows keeps the pair for two minutes and refuses it to the next caller (error 10048)."""
    for _ in range(200):
        with socket.socket() as line:
            if exclusive := getattr(socket, "SO_EXCLUSIVEADDRUSE", None):
                line.setsockopt(socket.SOL_SOCKET, exclusive, 1)
            try:
                line.bind(("127.0.0.1", port := random.SystemRandom().randrange(20_000, 32_000)))
                return port
            except OSError:
                pass  # Somebody else has it, or the system keeps it.
    raise AssertionError("no free port")


def connected(port: int, seconds: float = 30) -> socket.socket:
    """A connection to a server that chose its port itself. The server never hears of a try that the system refuses with "in use", see `free`, so the next try hides nothing."""
    for left in reversed(range(20)):
        try:
            line = socket.create_connection(("127.0.0.1", port), timeout=seconds)
            line.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            return line
        except OSError as problem:
            if problem.errno != errno.EADDRINUSE or not left:
                raise
    raise AssertionError


def loaded(path: Path, seconds: float = 30) -> bytes:
    """What a browser stored. The name can be there before the content is, and while the browser writes, nobody else may open the file."""
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        try:
            if data := path.read_bytes():
                return data
        except OSError:
            pass
        time.sleep(0.05)
    raise AssertionError(f"{path.name} never came")


class Line:
    """Just enough of a web socket to talk to the browser on this computer."""

    def __init__(self, url: str):
        at = urlsplit(url)
        self.socket = connected(at.port)
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        self.socket.sendall(f"GET {at.path} HTTP/1.1\r\nHost: {at.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        self.data = b""
        while b"\r\n\r\n" not in self.data:
            self.data += self.socket.recv(65536)
        self.data = self.data.partition(b"\r\n\r\n")[2]

    def _take(self, count: int) -> bytes:
        while len(self.data) < count:
            more = self.socket.recv(1 << 20)
            if not more:
                raise ConnectionError("the browser is gone")
            self.data += more
        taken, self.data = self.data[:count], self.data[count:]
        return taken

    def send(self, text: str) -> None:
        data, mask = text.encode(), secrets.token_bytes(4)
        size = len(data)
        head = bytes([0x81]) + (bytes([0x80 | size]) if size < 126 else bytes([0xFE]) + struct.pack(">H", size) if size < 65536 else bytes([0xFF]) + struct.pack(">Q", size))
        self.socket.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def receive(self) -> str:
        whole = b""
        while True:
            first, second = self._take(2)
            size = second & 0x7F
            size = struct.unpack(">H", self._take(2))[0] if size == 126 else struct.unpack(">Q", self._take(8))[0] if size == 127 else size
            data = self._take(size)
            if first & 0x0F in (0, 1, 2):
                whole += data
                if first & 0x80:
                    return whole.decode()


class Browser:
    """`with Browser() as b: b.open(url); b.wait("document.body.dataset.ready"); b.click("button.primary")`"""

    def __init__(self, *, width: int = 1280, height: int = 900, dark: bool = True):
        assert CHROME, "no browser"
        self.profile = tempfile.mkdtemp(prefix="kp-browser-")
        prepare(Path(self.profile))  # Without it, each new profile costs the account of this person one wrong password at Windows.
        self.process = subprocess.Popen([CHROME, "--headless=new", "--remote-debugging-port=0", f"--user-data-dir={self.profile}", "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
                                         "--disable-component-update", "--disable-sync", "--disable-extensions", "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1", *(["--no-sandbox"] if hasattr(os, "geteuid") and os.geteuid() == 0 else []), "about:blank"],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        told = Path(self.profile, "DevToolsActivePort")
        try:
            self.port = self._port(told)
            self._begin(width, height, dark)
        except BaseException:  # Nobody would end it later.
            self.process.kill()
            self.process.wait()
            raise

    def _begin(self, width: int, height: int, dark: bool) -> None:
        asking = HTTPConnection("127.0.0.1", int(self.port), timeout=30)
        asking.sock = connected(int(self.port))
        asking.request("PUT", "/json/new?about:blank")
        with asking.getresponse() as answer:
            self.line = Line(understood(answer.read(), f"a new tab, status {answer.status}, {dict(answer.headers)}")["webSocketDebuggerUrl"])
        asking.close()
        self.count, self.errors, self.asked = 0, [], []
        for name in ("Page", "Runtime", "Network", "Log"):
            self.do(f"{name}.enable")
        self.size(width, height)
        self.dark(dark)

    def tab(self, *, width: int = 1280, height: int = 900, dark: bool = True) -> Browser:
        """A second tab of the same person. It ends together with the browser."""
        other = object.__new__(Browser)
        other.port, other.profile, other.process = self.port, self.profile, self.process
        other._begin(width, height, dark)
        return other

    @staticmethod
    def _port(told: Path) -> str:
        for _ in range(300):
            try:
                if "\n" in (text := told.read_text()):
                    return text.split("\n")[0]
            except OSError:
                pass  # It is not there yet, or the browser still writes it.
            time.sleep(0.1)
        raise AssertionError("the browser did not start")

    def do(self, method: str, **given: Any) -> Any:
        self.count += 1
        self.line.send(json.dumps({"id": self.count, "method": method, "params": given}))
        while True:
            told = understood(self.line.receive(), method)
            if told.get("id") == self.count:
                if "error" in told:
                    raise RuntimeError(told["error"]["message"])
                return told["result"]
            self._hear(told)

    def _hear(self, told: dict[str, Any]) -> None:
        method, given = told.get("method"), told.get("params", {})
        if method == "Runtime.exceptionThrown":
            self.errors.append(given["exceptionDetails"].get("exception", {}).get("description") or given["exceptionDetails"]["text"])
        elif method == "Runtime.consoleAPICalled" and given["type"] == "error":
            self.errors.append(" ".join(str(a.get("value", a.get("description"))) for a in given["args"]))
        elif method == "Log.entryAdded" and given["entry"]["level"] == "error":
            self.errors.append(given["entry"]["text"])
        elif method == "Network.requestWillBeSent":
            self.asked.append(given["request"]["url"])

    def size(self, width: int, height: int = 900) -> None:
        self.do("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)

    def dark(self, yes: bool, **more: str) -> None:
        """The look of the system, and other settings of it: `page.dark(True, forced_colors="active", prefers_reduced_motion="reduce")`."""
        self.do("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark" if yes else "light"}, *({"name": k.replace("_", "-"), "value": v} for k, v in more.items())])

    def open(self, url: str) -> None:
        """Always loads the page, also if only the part after # is another one."""
        self.do("Page.navigate", url="about:blank")
        self.do("Page.navigate", url=url)

    def js(self, code: str) -> Any:
        told = self.do("Runtime.evaluate", expression=code, awaitPromise=True, returnByValue=True, userGesture=True)
        if "exceptionDetails" in told:
            raise RuntimeError(told["exceptionDetails"].get("exception", {}).get("description", "failed"))
        return told["result"].get("value")

    def wait(self, code: str, seconds: float = 20, *, early: bool = False) -> Any:
        """Until this is true on the page that the address names. The former page stays for a moment while the next one comes, and only `early` looks at it. See `COMING`."""
        settled = "" if early else f"{COMING} ? false : "
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            try:
                if found := self.js(f"new Promise((r) => setTimeout(r)).then(() => {settled}((x) => x instanceof Node || x)({code}))"):
                    return found
            except RuntimeError:
                pass  # The page is changing.
            time.sleep(0.05)
        raise AssertionError(f"never true: {code}\n{self.errors}\n{self.text()[:1500]}")

    def text(self, where: str = "body") -> str:
        return self.js(f"document.querySelector({json.dumps(where)})?.innerText ?? ''")

    def click(self, where: str = "button", text: str | None = None) -> None:
        """The first visible element that fits, with this text if one is named."""
        find = f"[...document.querySelectorAll({json.dumps(where)})].find(e => e.offsetParent !== null || e.closest('dialog') ? {'true' if text is None else f'e.innerText.trim() === {json.dumps(text)}'} : false)"
        self.wait(f"!!({find}) && !({find}).disabled")
        self.js(f"((e) => {{ e.focus(); e.click(); }})({find})")

    def fill(self, where: str, value: str) -> None:
        self.wait(f"!!document.querySelector({json.dumps(where)})")
        self.js(f"(() => {{ const e = document.querySelector({json.dumps(where)}); e.focus(); e.value = {json.dumps(value)}; e.dispatchEvent(new Event('input', {{bubbles: true}})); e.dispatchEvent(new Event('change', {{bubbles: true}})); }})()")

    def press(self, key: str) -> None:
        """One key, as a person presses it. `Shift+Tab` goes back."""
        shift, key = key.startswith("Shift+"), key.removeprefix("Shift+")
        code = {"Tab": 9, "Enter": 13, "Escape": 27, "ArrowDown": 40, "ArrowUp": 38, "ArrowLeft": 37, "ArrowRight": 39, "Home": 36, "End": 35, " ": 32}.get(key, 0)
        text = {"Enter": "\r", " ": " "}.get(key)
        for kind in ("keyDown", "keyUp"):
            self.do("Input.dispatchKeyEvent", type=kind, key=key, code="Space" if key == " " else key, windowsVirtualKeyCode=code, modifiers=8 if shift else 0, **({"text": text} if text and kind == "keyDown" else {}))

    def picture(self, path: Path | str, *, whole: bool = True) -> None:
        """`whole` makes the window as high as the page for a moment. What sticks to an edge then stands where a person sees it."""
        width, height, needed = self.js("[innerWidth, innerHeight, Math.min(document.documentElement.scrollHeight, 8000)]")
        if whole and needed > height:
            self.size(width, needed)
        told = self.do("Page.captureScreenshot", format="png")
        Path(path).write_bytes(base64.b64decode(told["data"]))
        if whole and needed > height:
            self.size(width, height)

    def close(self) -> None:
        """Only this tab."""
        try:
            self.do("Page.close")
        except (OSError, RuntimeError):
            pass
        self.line.socket.close()

    def __enter__(self) -> Browser:
        return self

    def __exit__(self, *_: Any) -> None:
        try:
            self.do("Browser.close")
        except (OSError, RuntimeError):
            pass
        self.line.socket.close()
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        for _ in range(20):  # Its helpers let go of the folder a moment later.
            shutil.rmtree(self.profile, ignore_errors=True)
            if not Path(self.profile).exists():
                break
            time.sleep(0.2)
