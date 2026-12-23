"""A provider behind a program of the operator. It reads one JSON object and writes one."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile

from ..domain.errors import InvalidInput
from ..domain.wire import loads, plain
from .contract import LARGEST, SCHEMA, Reply, Request, tokens
from .process import Program, environment

STATUSES = ("answered", "refused", "busy", "failed")


class Command:
    def __init__(self, command: tuple[str, ...], model: str, *, key: str = "", seconds: float = 120):
        self.command, self.model, self.key, self.seconds = command, model, key, seconds
        self._running: Program | None = None
        self._stopped = False

    def stop(self) -> None:
        self._stopped = True
        if self._running is not None:
            self._running.stop()

    def ask(self, request: Request) -> Reply:
        folder = tempfile.mkdtemp(prefix="kazproof-ask-")  # An empty place, so that a file of the project is never found by its bare name.
        try:
            self._running = Program(self.command, seconds=self.seconds, limit=LARGEST, env=environment(*([self.key] if self.key else [])), cwd=Path(folder))
            if self._stopped:
                return Reply("cancelled", detail="stopped before it started", free=True)
            done = self._running.run(json.dumps(plain({**request.wire(), "model": self.model})).encode("ascii"))  # With escapes, because many programs read in the alphabet of the computer.
        finally:
            shutil.rmtree(folder, ignore_errors=True)  # Another program can hold it for a moment. The answer is worth more than an empty folder.
        if done.missing:
            return Reply("failed", detail=f"the program did not start ({done.missing})", free=True, final=True)
        if done.stopped:
            status, told = {"time": ("timeout", f"no answer within {self.seconds:g} seconds"), "size": ("invalid", "the answer is larger than 1 MiB"), "request": ("cancelled", "stopped by the operator")}[done.stopped]
            return Reply(status, detail=told, raw=done.out)
        if done.code != 0:
            return Reply("failed", detail=f"the program ended with code {done.code}", raw=done.out)
        return self._read(done.out)

    @staticmethod
    def _read(raw: bytes) -> Reply:
        try:
            data = loads(raw.decode("utf-8"), "the program")
        except (InvalidInput, UnicodeDecodeError):
            return Reply("invalid", detail="the program wrote no JSON object in UTF-8", raw=raw)
        if not isinstance(data, dict) or data.get("schema") != SCHEMA or data.get("status") not in STATUSES or not all(isinstance(data.get(k, ""), str) for k in ("text", "model", "detail")):
            return Reply("invalid", detail="the program wrote an object of another form", raw=raw)
        used = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        status = data["status"]
        return Reply(status, data.get("text", ""), data.get("model", ""), tokens(used.get("input_tokens")), tokens(used.get("output_tokens")), data.get("detail", ""), wait=min(tokens(data.get("wait")) or 0, 86_400), free=status == "busy", raw=raw)
