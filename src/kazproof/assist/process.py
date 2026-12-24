"""Run one program with limits. Used only for programs that the operator named."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
from typing import IO

from ..sources.programs import of_windows, unseen

# What programs need to start at all. Everything else in the environment could be a secret of something else.
BASIC = ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "TMPDIR", "HOME", "USERPROFILE", "LANG", "LC_ALL")


@dataclass(frozen=True)
class Done:
    code: int | None  # none if it was stopped
    out: bytes
    err: bytes
    stopped: str = ""  # time, size or request
    missing: str = ""  # why it did not start


def environment(*names: str) -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k.upper() in BASIC or k in names}


def _end(process: subprocess.Popen[bytes]) -> None:
    """The program and everything that it started."""
    try:
        if sys.platform == "win32":
            if process.poll() is not None:
                return  # `taskkill` finds nothing by the number of a program that is gone, also not what it started, and takes most of a second for it.
            subprocess.run([of_windows("taskkill"), "/T", "/F", "/PID", str(process.pid)], stdin=subprocess.DEVNULL, capture_output=True, timeout=30, check=False, creationflags=unseen())
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except (OSError, subprocess.TimeoutExpired):
        pass  # It ended in the meantime.
    process.kill()


class Program:
    """One run of a command. `stop` ends it from another thread."""

    def __init__(self, command: Sequence[str], *, seconds: float, limit: int, env: Mapping[str, str], cwd: Path):
        self.command, self.seconds, self.limit, self.env, self.cwd = list(command), seconds, limit, dict(env), cwd
        self._ended, self._why = threading.Event(), ""
        self._lock = threading.Lock()

    def _stop(self, why: str) -> None:
        with self._lock:
            self._why = self._why or why
        self._ended.set()

    def stop(self) -> None:
        self._stop("request")

    def run(self, data: bytes = b"") -> Done:
        group = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | unseen()} if sys.platform == "win32" else {"start_new_session": True}
        try:
            process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.env, cwd=self.cwd, **group)
        except (OSError, ValueError) as error:
            return Done(None, b"", b"", missing=type(error).__name__)
        parts: dict[str, bytearray] = {"out": bytearray(), "err": bytearray()}

        def read(name: str, stream: IO[bytes]) -> None:
            while chunk := stream.read1(65536):
                room = self.limit - len(parts[name])
                parts[name] += chunk[:max(0, room)]
                if len(chunk) > room and name == "out":
                    return self._stop("size")

        def write() -> None:
            try:
                process.stdin.write(data)
                process.stdin.close()
            except OSError:
                pass  # It did not want to read everything. Its answer tells whether that is a fault.

        def wait() -> None:
            process.wait()
            self._ended.set()
        readers = [threading.Thread(target=read, args=(n, s), daemon=True) for n, s in (("out", process.stdout), ("err", process.stderr))]
        others = [threading.Thread(target=write, daemon=True), threading.Thread(target=wait, daemon=True)]
        for thread in (*readers, *others):
            thread.start()
        try:
            if not self._ended.wait(self.seconds):
                self._stop("time")
        finally:
            _end(process)  # Also what it left running behind it.
            process.wait()
            for thread, stream in zip(readers, (process.stdout, process.stderr)):
                thread.join(5)
                if not thread.is_alive():  # Something that got away could still hold the other end.
                    stream.close()
        return Done(None if self._why else process.returncode, bytes(parts["out"]), bytes(parts["err"]), stopped=self._why)
