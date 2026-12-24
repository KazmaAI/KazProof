"""Read published sites. Apart from the connection to a permitted model in `assist/remote.py` this is the only module that opens one, and it sends nothing but the address of a page.

There are no cookies, no credentials and no proxy from the environment. The host is looked up once, the address is checked, and every request goes to that address.
"""
from __future__ import annotations

from collections.abc import Callable
import http.client
import ipaddress
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit
import zlib

from ..domain.errors import Incomplete, NotPermitted
from .live import Answer

AGENT = "KazProof"
WAIT = 15.0  # seconds without any byte
LONGEST = 60.0  # seconds for one answer
PAUSE = 0.1  # seconds between two requests
PATIENCE = 10  # seconds that a busy site can ask to wait
BUSY = (429, 502, 503, 504)
_NAT64, _GLOBAL = ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("2000::/3")


def public(address: str) -> bool:
    """Whether an address is reachable for everybody. Addresses that carry another one inside count as that one."""
    ip = ipaddress.ip_address(address.partition("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo or (None, None))[1] or (ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF) if ip in _NAT64 else None)
        if inner is None and ip not in _GLOBAL:
            return False  # Python calls some old forms global that carry a private address, such as ::127.0.0.1.
        ip = inner or ip
    return ip.is_global and not ip.is_multicast


def look_up(host: str, port: int, private: bool) -> tuple[str, ...]:
    """Every address of a host. One that others cannot reach is enough to refuse all of them."""
    try:
        found = tuple(dict.fromkeys(str(x[4][0]) for x in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)))
    except (OSError, UnicodeError):
        raise Incomplete(f"{host} has no address") from None
    if not private and (inner := next((a for a in found if not public(a)), None)):
        raise NotPermitted(f"{host} is {inner}, which only this computer or its network can reach. Set private = true in the permission file if this is intended")
    return found


class Connection(http.client.HTTPConnection):
    """Connects to an address that was checked, whatever the name leads to by now."""

    def __init__(self, host: str, port: int, addresses: tuple[str, ...], context: ssl.SSLContext | None, wait: float = WAIT):
        super().__init__(host, port, timeout=wait)
        self.addresses, self.context = addresses, context
        self.default_port = 443 if context else 80  # which the Host header leaves out
        self.line: socket.socket | None = None  # The base class forgets its own while an answer is still being read.

    def connect(self) -> None:
        for address in self.addresses:
            try:
                self.sock = self.line = socket.create_connection((address, self.port), self.timeout)
                break
            except OSError:
                if address == self.addresses[-1]:
                    raise
        if self.context is not None:
            # An end without a closing message could be a text that somebody cut off.
            self.sock = self.line = self.context.wrap_socket(self.sock, server_hostname=self.host, suppress_ragged_eofs=False, do_handshake_on_connect=False)
            self.sock.do_handshake()


def _unpacked(data: bytes, limit: int) -> bytes | None:
    """The content of a gzip answer, or nothing if it is damaged or larger than allowed."""
    worker = zlib.decompressobj(31)
    try:
        text = worker.decompress(data, limit + 1)
    except zlib.error:
        return None
    return text if worker.eof and len(text) <= limit else None


class Client:
    """Asks one origin, one request after the other."""

    def __init__(self, origin: str, *, private: bool = False, pause: float | None = None, before: Callable[[], None] = lambda: None):
        """`before` is called before each request, and may end the work."""
        parts = urlsplit(origin)
        secure = parts.scheme == "https"
        self.origin, self.pause, self.before = origin, PAUSE if pause is None else pause, before
        self.host, self.port = parts.hostname or "", parts.port or (443 if secure else 80)
        self.addresses = look_up(self.host, self.port, private)
        self.context = ssl.create_default_context() if secure else None
        self._open: Connection | None = None
        self._last = 0.0
        self._late = False  # whether the last answer took too long

    def close(self) -> None:
        if self._open is not None:
            self._open.close()
            self._open = None

    def __enter__(self) -> Client:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def ask(self, target: str, *, language: str = "", limit: int) -> Answer:
        """`target` is a path. One more attempt is made if the site is busy or the connection breaks."""
        answer = self._once(target, language, limit)
        if not answer.failure and answer.status not in BUSY or answer.too_large or self._late:
            return answer
        wait = answer.headers.get("retry-after", "1").strip()
        seconds = int(wait) if wait.isdecimal() and len(wait) < 6 else 1
        if seconds > PATIENCE:
            return Answer(answer.status, answer.headers, failure=f"the site asks to wait for {seconds} seconds")
        time.sleep(seconds if self.pause else 0)
        return self._once(target, language, limit)

    def _once(self, target: str, language: str, limit: int) -> Answer:
        time.sleep(max(0.0, self._last + self.pause - time.monotonic()))
        self.before()
        reused = self._open is not None
        connection = self._open or Connection(self.host, self.port, self.addresses, self.context)
        self._open, late = None, threading.Event()

        def stop() -> None:
            late.set()
            try:
                if connection.line is not None:
                    socket.socket.shutdown(connection.line, socket.SHUT_RDWR)  # Below the encryption, which another thread is using.
            except OSError:
                pass  # It was closed already.
        timer = threading.Timer(LONGEST, stop)
        timer.daemon = True
        timer.start()
        try:
            headers = {"User-Agent": AGENT, "Accept": "text/html, text/*, */*;q=0.5", "Accept-Encoding": "identity", **({"Accept-Language": language} if language else {})}
            connection.request("GET", target, headers=headers)
            answer = self._read(connection.getresponse(), connection, limit)
        except ssl.SSLCertVerificationError as error:
            connection.close()
            answer = Answer(0, failure=f"the certificate of {self.host} is not valid: {error.verify_message}")
        except (OSError, http.client.HTTPException, ValueError) as error:
            connection.close()
            if reused and not late.is_set() and isinstance(error, (ConnectionError, http.client.RemoteDisconnected)):
                return self._once(target, language, limit)  # The site closed an idle connection.
            answer = Answer(0, failure=f"no complete answer ({type(error).__name__})")
        finally:
            timer.cancel()
            self._last = time.monotonic()
        self._late = late.is_set()
        if self._late:
            connection.close()
            self._open = None
            return Answer(0, failure=f"no complete answer within {LONGEST:.0f} seconds")
        return answer

    def _read(self, response: http.client.HTTPResponse, connection: Connection, limit: int) -> Answer:
        headers: dict[str, str] = {}
        for name, value in response.getheaders():
            name = name.casefold()
            headers[name] = f"{headers[name]}, {value}" if name in headers else value
        length = headers.get("content-length", "")
        expected = int(length) if length.isdecimal() and len(length) < 16 and not response.chunked else None
        chunks, size = [], 0
        while size <= limit and (chunk := response.read(min(65536, limit + 1 - size))):
            chunks.append(chunk)
            size += len(chunk)
        if size > limit:
            connection.close()
            return Answer(response.status, headers, too_large=True)
        if expected is not None and size < expected:
            connection.close()
            return Answer(response.status, headers, failure=f"the answer stopped after {size} of {expected} bytes")
        if response.will_close:
            connection.close()
        else:
            self._open = connection
        body = b"".join(chunks)
        coding = headers.get("content-encoding", "identity").strip().casefold()
        if coding in ("gzip", "x-gzip"):
            unpacked = _unpacked(body, limit)
            return Answer(response.status, headers, unpacked) if unpacked is not None else Answer(response.status, headers, failure="the compressed answer is damaged or too large")
        if coding not in ("", "identity"):
            return Answer(response.status, headers, failure=f"the answer is packed as {coding[:40]}, which was not asked for")
        return Answer(response.status, headers, body)
