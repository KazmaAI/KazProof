"""A provider behind an AI program that is installed on this computer and that a person permitted. It works with the plan of this person, so it needs no key and has no price."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import shutil
import threading
from typing import Any

from ..domain.wire import canonical, plain
from ..storage import leftover
from . import known
from .contract import LARGEST, Reply, Request
from .process import Done, Program, environment
from .redact import Redactor

ROOM = 8 * LARGEST  # what a program may write around an answer, such as its thoughts
WAIT = 5  # seconds until a busy service is asked once more
PATIENCE = 3  # questions one after another without an answer. Then the next one would hardly get any
SHORT = 200  # characters of the words of a program that a person sees
FORM = "\n\nAnswer with one JSON object of this form and with nothing else, no text before or after it. Give every member that is required here, and no other one:\n"


def begin(path: str) -> list[str]:
    """How the program is started. Tests put a stand-in here."""
    return [path]


def shortened(words: str) -> str:
    """The first words of a program in one line, without names, folders and keys."""
    said = " ".join(Redactor().hide(words[:4000]).split()).rstrip(" .")
    return said if len(said) <= SHORT else said[:SHORT - 1].rstrip() + "…"


def cut_out(text: str, needed: tuple[str, ...]) -> str:
    """The JSON object in an answer that has other words around it, or nothing. The last one that fits counts, because an example can stand before it."""
    try:
        if isinstance(json.loads(text), dict):
            return text
    except (ValueError, RecursionError):
        pass
    reader, found, at, tries = json.JSONDecoder(), "", 0, 0
    while (at := text.find("{", at)) >= 0 and tries < 200:
        tries += 1
        try:
            value, end = reader.raw_decode(text, at)
        except (ValueError, RecursionError):
            at += 1
            continue
        if isinstance(value, dict) and all(x in value for x in needed):
            found = text[at:end]
        at = end
    return found


def fitted(value: Any, schema: Mapping[str, Any]) -> Any:
    """Without members that the form does not have. Nothing makes a program keep to a form, and a model likes to add a remark of its own. Whatever is missing or wrong stays so, and the check of the answer refuses it."""
    if isinstance(value, dict) and isinstance(known_ := schema.get("properties"), Mapping):
        closed = schema.get("additionalProperties") is False
        return {k: fitted(v, known_.get(k, {})) for k, v in value.items() if k in known_ or not closed}
    if isinstance(value, list):
        return [fitted(x, schema.get("items", {})) for x in value]
    return value


class Installed:
    """Several questions can run at the same time, each one in folders of its own."""

    def __init__(self, program: str, path: str, model: str, *, effort: str = "", seconds: float = 540):
        self.known, self.path, self.model, self.effort, self.seconds = known.BY_NAME[program], path, model, effort, seconds
        self._lock = threading.Lock()
        self._running: set[Program] = set()
        self._stopped, self._silent = False, 0

    def stop(self) -> None:
        with self._lock:
            self._stopped, running = True, list(self._running)
        for one in running:
            one.stop()

    def ask(self, request: Request) -> Reply:
        reply = self._ask(request)
        with self._lock:
            self._silent = 0 if reply.status in ("answered", "refused") else self._silent + 1
            tired = self._silent >= PATIENCE and not reply.final and reply.status != "cancelled"
        return replace(reply, status="failed" if reply.status == "busy" else reply.status, final=True, detail=f"{reply.detail}. {self.known.title} gave no usable answer {PATIENCE} times one after another, so the run ended") if tired else reply

    def _ask(self, request: Request) -> Reply:
        folder = leftover.folder("ask")
        try:
            place = known.Place(folder / "run", folder / "given", folder / "own")
            for one in (place.run, place.given, place.own):
                one.mkdir()
            (place.given / known.INSTRUCTIONS).write_bytes((request.instructions + FORM + json.dumps(plain(request.schema), ensure_ascii=False)).encode("utf-8"))
            (place.given / known.MATERIAL).write_bytes(request.material.encode("utf-8"))
            call = self.known.call(place, self.model, self.effort, request.answer)
            roads = [y for x in known.ROADS for y in (x, x.lower())]
            program = Program([*begin(self.path), *call.options], seconds=self.seconds, limit=ROOM, env={**environment(*roads), **dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(place.own)), **call.env}, cwd=place.run)
            with self._lock:
                if self._stopped:
                    return Reply("cancelled", detail="stopped before it started", free=True)
                self._running.add(program)
            try:
                done = program.run(call.data)
            finally:
                with self._lock:
                    self._running.discard(program)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        return self._read(done, request.schema)

    def _read(self, done: Done, schema: Mapping[str, Any]) -> Reply:
        title = self.known.title
        if done.missing:
            return Reply("failed", detail=f"{title} did not start ({done.missing}). If it was moved or removed, allow it again", free=True, final=True)
        if done.stopped:
            status, told = {"time": ("timeout", f"{title} gave no answer within {self.seconds:g} seconds"), "size": ("invalid", f"{title} wrote more than {ROOM // LARGEST} MiB"), "request": ("cancelled", "stopped by the operator")}[done.stopped]
            return Reply(status, detail=told)
        said = self.known.read(done.out)
        if said is None or said.problem or done.code != 0 and not said.text:
            return self._refused(said.problem if said and said.problem else "\n".join(x.decode("utf-8", "replace") for x in (done.err, done.out) if x.strip()), done.code, said)
        used = dict(model=said.model, input_tokens=said.input_tokens, output_tokens=said.output_tokens, raw=canonical({"text": said.text, "model": said.model}).encode("utf-8", "replace"))  # Not everything that it wrote, because folders and numbers of its account stand there.
        if said.tools is None:
            return Reply("failed", detail=f"this version of {title} does not say which tools the model has, so its answer is not used", final=True, **used)
        if said.tools:
            return Reply("failed", detail=f"this version of {title} gives the model tools that KazProof does not know ({known.listed(said.tools)}), so its answer is not used", final=True, **used)
        if said.model and self.model.casefold() not in said.model.casefold():
            return Reply("invalid", detail=f"{title} answered with the model {said.model[:80]} and not with {self.model}, so its answer is not used", final=True, **used)
        if said.ended == "refusal":
            return Reply("refused", detail="the model declined", **used)
        if said.ended:
            return Reply("invalid", detail="the answer was cut off at its longest length" if said.ended in ("max_tokens", "length") else f"the answer ended with {said.ended[:60]}", **used)
        if len(said.text.encode("utf-8", "replace")) > LARGEST:
            return Reply("invalid", detail="the answer is larger than 1 MiB", **{**used, "raw": b""})
        if text := cut_out(said.text, tuple(schema.get("required", ()))):
            value = json.loads(text)
            return Reply("answered", text if (left := fitted(value, schema)) == value else json.dumps(left, ensure_ascii=False), **used)  # As it was written if nothing is left out, so that the check sees all of it, also a member that stands twice.
        if len(said.text) <= 2 * SHORT and known.kind_of(said.text) in ("limit", "signed out"):  # Some versions say this as if it were an answer.
            return self._refused(said.text, done.code, said)
        return Reply("invalid", detail="the answer holds no JSON object of the form that was asked for", **used)

    def _refused(self, words: str, code: int | None, said: known.Said | None) -> Reply:
        """There is no answer, and the words of the program tell why."""
        kind, own = known.kind_of(words), shortened(words)
        used = dict(input_tokens=said.input_tokens, output_tokens=said.output_tokens) if said and said.input_tokens else {}
        if not kind:
            return Reply("failed", detail=f"{self.known.title} ended without an answer ({own or f'code {code}'})", **used)
        told = known.sentence(self.known, kind, self.model, own)
        if kind == "busy":
            return Reply("busy", detail=told, wait=WAIT, free=not used, **used)
        return Reply("refused" if kind == "declined" else "failed", detail=told, free=not used, final=kind != "declined", **used)


def version(path: str) -> str:
    """What the program says about itself, or nothing. It is not asked anything else."""
    try:
        about = os.stat(path)
    except OSError:
        return ""
    return _version(path, about.st_mtime_ns, about.st_size)


@lru_cache(maxsize=64)
def _version(path: str, changed: int, size: int) -> str:
    """Asked once for each state of the file."""
    folder = leftover.folder("ask")
    try:
        done = Program([*begin(path), "--version"], seconds=20, limit=4096, env=environment(), cwd=Path(folder)).run()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    found = re.search(r"\d+(?:\.\d+)+[\w.-]*", done.out.decode("utf-8", "replace")) if done.code == 0 else None
    return found[0][:40] if found else ""
