"""Send one request to the address that the permission file names, and to no other.

The name is looked up once, the address is checked, and redirects are not followed. The key comes from the environment and appears nowhere else.
"""
from __future__ import annotations

import http.client
import os
import socket
import ssl
import sys
import threading
from urllib.parse import urlsplit

from ..domain.errors import Incomplete, InvalidInput, NotPermitted
from ..domain.wire import canonical, loads
from ..sources.fetch import AGENT, Connection, look_up
from .contract import LARGEST, Reply, Request
from .dialects import Chat, Messages

# What the service refused before a model did any work. Asking again helps only for those that are busy.
BUSY = {429: "the limit of the service is reached", 503: "the service is busy", 529: "the service is busy"}
REFUSED = {400: "the service does not take the request", 401: "the service does not accept the key", 402: "the service asks for a payment", 403: "the service does not allow this", 404: "the service does not know the address or the model", 413: "the request is too large for the service"}


class Remote:
    def __init__(self, dialect: Messages | Chat, address: str, *, key: str = "", private: bool = False, seconds: float = 120):
        self.dialect, self.address, self.key, self.private, self.seconds = dialect, address, self._found(key), private, seconds
        self._line: Connection | None = None
        self._why = ""
        self._lock = threading.Lock()

    @staticmethod
    def _found(name: str) -> str:
        key = os.environ.get(name, "") if name else ""
        if name and not key:
            raise InvalidInput(f"the environment variable {name}, which the permission file names for the key, is not set")
        if not key.isascii() or not key.isprintable() or " " in key:
            raise InvalidInput(f"the environment variable {name} holds no usable key")
        return key

    def _end(self, why: str) -> None:
        with self._lock:
            self._why, line = self._why or why, self._line
        try:
            if line is not None and line.line is not None:
                socket.socket.shutdown(line.line, socket.SHUT_RDWR)  # Below the encryption, which another thread is using.
                if sys.platform == "win32":  # Only the end of the handle wakes a thread there that waits for an answer.
                    socket.close(line.line.detach())
        except OSError:
            pass  # It was closed already.

    def stop(self) -> None:
        self._end("stopped by the operator")

    def ask(self, request: Request) -> Reply:
        parts = urlsplit(self.address)
        secure = parts.scheme == "https"
        port = parts.port or (443 if secure else 80)
        try:
            addresses = look_up(parts.hostname or "", port, self.private)
        except (Incomplete, NotPermitted) as error:
            return Reply("failed", detail=str(error), free=True, final=isinstance(error, NotPermitted))
        self._line = Connection(parts.hostname or "", port, addresses, ssl.create_default_context() if secure else None, wait=self.seconds)
        late = f"no answer within {self.seconds:g} seconds"
        timer = threading.Timer(self.seconds, self._end, (late,))
        timer.daemon = True
        timer.start()
        sent = False
        try:
            if self._why:
                return Reply("cancelled", detail=self._why, free=True)
            self._line.connect()
            headers = {"User-Agent": AGENT, "Content-Type": "application/json", "Accept": "application/json", "Accept-Encoding": "identity", **self.dialect.headers(self.key)}
            sent = True
            self._line.request("POST", parts.path, body=canonical(self.dialect.body(request)).encode("utf-8"), headers=headers)
            reply = self._read(self._line.getresponse())
        except (OSError, http.client.HTTPException, ValueError) as error:
            told = f"the certificate is not valid: {error.verify_message}" if isinstance(error, ssl.SSLCertVerificationError) else f"no complete answer ({type(error).__name__})"
            reply = Reply("timeout", detail=late, free=not sent) if isinstance(error, TimeoutError) else Reply("failed", detail=told, free=not sent, final=isinstance(error, ssl.SSLCertVerificationError))
        finally:
            timer.cancel()
            self._line.close()
        if self._why:
            return Reply("timeout" if self._why.startswith("no answer") else "cancelled", detail=self._why, free=not sent, raw=reply.raw)
        return self._without(self.key, reply)

    @staticmethod
    def _without(key: str, reply: Reply) -> Reply:
        """A service that repeats the key must not bring it into the records."""
        if not key or key.encode("ascii") not in reply.raw and key not in reply.detail:
            return reply
        return Reply("invalid", model=reply.model.replace(key, "[KEY]"), input_tokens=reply.input_tokens, output_tokens=reply.output_tokens, detail="the answer repeated the key, so it was thrown away", raw=b"")

    def _read(self, response: http.client.HTTPResponse) -> Reply:
        raw = response.read(LARGEST + 1)
        if len(raw) > LARGEST:
            return Reply("invalid", detail="the answer is larger than 1 MiB")
        status, wait = response.status, (response.getheader("Retry-After") or "1").strip()
        if status in BUSY:
            return Reply("busy", detail=BUSY[status], wait=int(wait) if wait.isdecimal() and len(wait) < 7 else 1, free=True, raw=raw)
        if status != 200:
            told = REFUSED.get(status) or ("the service sends requests to another address, which is not followed" if 300 <= status < 400 else "the service failed")
            return Reply("failed", detail=f"{told} (HTTP {status})", free=status < 500, final=status < 500, raw=raw)
        try:
            data = loads(raw.decode("utf-8"), "the service")
        except (InvalidInput, UnicodeDecodeError):
            data = None
        if not isinstance(data, dict):
            return Reply("invalid", detail="the service sent no JSON object", raw=raw)
        reply = self.dialect.read(data)
        return Reply(reply.status, reply.text, reply.model, reply.input_tokens, reply.output_tokens, reply.detail, raw=raw)
