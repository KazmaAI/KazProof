"""What an example is made of, and whether it did what its page says. Nothing is executed here."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
import posixpath
import re
from typing import Any

from ..assist.process import Done
from ..domain.errors import Conflict
from ..domain.wire import digest, digest_bytes, plain
from ..evidence.view import View
from ..extract.commands import session
from ..extract.regions import Block, Document
from ..extract.text import squash
from ..project import Control, Example, Expected
from .bundle import Broken, unpack
from .place import Facts

LARGEST = 64 * 1024 * 1024  # bytes of all files that an example gets
MOST = 4096  # files
KEPT = 16_000  # characters of an output that are kept


@dataclass(frozen=True)
class Plan:
    """Everything that decides a run. Two runs with the same digest execute the same."""

    example: Example
    line: int
    sample: str  # what a reader types
    printed: str  # what the page shows as the output, if it does
    files: Mapping[str, bytes]  # in the folder of the example, with the sample
    snapshots: Mapping[str, str]  # by source

    @property
    def digest(self) -> str:
        x = self.example
        return digest([x.id, x.source, x.path, x.run, plain(x.expect), plain(x.controls), self.printed, {k: digest_bytes(v) for k, v in self.files.items()}])


def _sample(document: Document, words: str, where: str) -> Block:
    found = [b for b in document.blocks if b.form == "code" and words in b.text]
    if len(found) != 1:
        raise Conflict(f"{where}: {'no sample has' if not found else f'{len(found)} samples have'} the words “{' '.join(words.split())[:80]}”")
    return found[0]


def _language(block: Block) -> str:
    return str(block.attrs.get("info") or "").split(" ")[0]


def plan(example: Example, view_of: Callable[[str], View | None]) -> Plan:
    """Read everything from captures, never from a folder that somebody can change meanwhile."""
    views: dict[str, View] = {}

    def view(source: str) -> View:
        if source not in views:
            found = view_of(source)
            if found is None:
                raise Conflict(f"{example.id}: nothing was captured from {source}, run kazproof snapshot first")
            views[source] = found
        return views[source]
    page = view(example.source)
    if unread := page.unread(example.path) or ("" if example.path in page.entries else "there is no such page"):
        raise Conflict(f"{example.id}: {example.source}/{example.path} cannot be read: {unread}")
    document = page.document(example.path)
    block = _sample(document, example.block, example.id)
    sample, below = session(block.text, _language(block))
    printed = ""
    if example.expect.shown:
        other = _sample(document, example.expect.shown, example.id)
        printed = below if other is block else session(other.text, _language(other))[1] or other.text
        if not printed.strip():
            raise Conflict(f"{example.id}: the sample with the words “{example.expect.shown[:80]}” shows no output")
    files: dict[str, bytes] = {}
    for given in example.files:
        files.update(_given(example, view(given.source), given.source, given.path, given.to, files))
    if example.file in files:
        raise Conflict(f"{example.id}: {example.file} is a given file and the sample at once")
    files[example.file] = (sample if sample.endswith("\n") else sample + "\n").encode("utf-8")
    if len(files) > MOST or sum(map(len, files.values())) > LARGEST:
        raise Conflict(f"{example.id} gets more than {MOST} files or {LARGEST // 1024 // 1024} MiB")
    if clash := next((a for a in files for b in files if b.startswith(a + "/")), None):
        raise Conflict(f"{example.id}: {clash} is a file and a folder at once")
    for control in example.controls:
        changed(example, sample, files, control)
    return Plan(example, document.text.line_of(block.start), sample, printed, files, {k: v.snapshot for k, v in views.items()})


def _given(example: Example, view: View, source: str, path: str, to: str, known: Mapping[str, bytes]) -> dict[str, bytes]:
    names = {path: to or posixpath.basename(path)} if path in view.entries else {p: posixpath.join(to, p.removeprefix(path).lstrip("/")) for p in view.entries if not path or p.startswith(path + "/")}
    if not names:
        raise Conflict(f"{example.id}: {source} holds no {path}")
    folder = f"{path}/" if path else ""
    if path not in view.entries and (gap := next((g for g in view.manifest.gaps if g.subject == "*" or g.subject.startswith(folder) or g.subject.endswith("/") and folder.startswith(g.subject)), None)):
        raise Conflict(f"{example.id}: {source}/{gap.subject} was not read ({gap.reason}), so nobody knows whether something is missing")
    found = {}
    for name, target in names.items():
        if view.entries[name].blob is None:
            raise Conflict(f"{example.id}: {source}/{name} cannot be read: {view.unread(name)}")
        if target in known:
            raise Conflict(f"{example.id}: two given files want to be {target}")
        found[target] = view.data(name)
    return found


def changed(example: Example, sample: str, files: Mapping[str, bytes], control: Control) -> dict[str, bytes]:
    """The files with the one mistake of a control."""
    if control.without:
        if control.without not in files or control.without == example.file:
            raise Conflict(f"{example.id}: the control {control.id} leaves out {control.without}, which is no given file")
        return {k: v for k, v in files.items() if k != control.without}
    if sample.count(control.replace) != 1:
        raise Conflict(f"{example.id}: the words of the control {control.id} occur {sample.count(control.replace)} times in the sample, and once is needed")
    return {**files, example.file: (sample.replace(control.replace, control.by).rstrip("\n") + "\n").encode("utf-8")}


def bundled(files: Mapping[str, bytes], expect: Expected) -> dict[str, bytes]:
    """With the list of files that should come back."""
    return {**{f"in/{k}": v for k, v in files.items()}, "keep": "".join(f"{k}\n" for k in expect.files).encode("utf-8")}


@dataclass(frozen=True)
class Attempt:
    """One run. `broken` tells why nothing can be said about the example."""

    broken: str = ""
    code: int | None = None
    out: str = ""
    err: str = ""
    files: Mapping[str, str] | None = None
    facts: Facts = Facts(())
    seconds: Decimal = Decimal(0)


STOPPED = {"time": "it did not end within {0.seconds} seconds", "size": "it returned more than {0.output} KiB", "request": "the operator stopped it"}


def attempt(done: Done, rule: Any, seconds: Decimal, *, looked: bool = False) -> Attempt:
    """What came back. `looked` is a run without an example, to see whether the place holds."""
    if done.missing:
        return Attempt(f"it could not be started ({done.missing})", seconds=seconds)
    if done.stopped:
        return Attempt(STOPPED[done.stopped].format(rule), seconds=seconds)
    told = re.sub(r"[^\x20-\x7e]", "?", (done.err.decode("utf-8", "replace").strip().splitlines() or ["no message"])[-1])[:300]
    try:
        back = unpack(done.out)
    except Broken as error:
        return Attempt(f"{error}, exit code {done.code}: {told}", seconds=seconds)
    texts = {k.removeprefix("out/"): v.decode("utf-8", "replace").replace("\r\n", "\n") for k, v in back.items()}
    facts = Facts.read(texts.get("facts", ""))
    if done.code != 0 or "facts" not in texts:
        return Attempt(f"the place broke off with exit code {done.code}: {told}", facts=facts, seconds=seconds)
    if not looked and not re.fullmatch(r"\d{1,3}\n", texts.get("code", "")):
        return Attempt("its exit code did not come back, most likely because its storage was full", facts=facts, seconds=seconds)
    return Attempt("", None if looked else int(texts["code"]), texts.get("stdout", ""), texts.get("stderr", ""), {k.removeprefix("files/"): v for k, v in texts.items() if k.startswith("files/")}, facts, seconds)


def unmet(expect: Expected, printed: str, found: Attempt) -> list[str]:
    """Everything that did not happen as the project says it should."""
    told, output = [], squash(f"{found.out}\n{found.err}")
    if found.code != expect.code:
        told.append(f"the exit code is {found.code} and not {expect.code}")
    told += [f"the output has no “{x}”" for x in expect.output if squash(x) not in output]
    told += [f"the output has “{x}”" for x in expect.absent if squash(x) in output]
    if missing := _first_missing(printed, f"{found.out}\n{found.err}"):
        told.append(f"the page shows “{missing[:200]}”, which the output does not have there")
    for name, texts in expect.files.items():
        if name not in (found.files or {}):
            told.append(f"there is no file {name}")
            continue
        told += [f"the file {name} has no “{x}”" for x in texts if squash(x) not in squash(found.files[name])]
    return told


def _first_missing(printed: str, output: str) -> str:
    """The first line of a shown output that does not follow in the real one. A page may leave lines out."""
    lines = iter([squash(x) for x in output.splitlines()])
    for line in printed.splitlines():
        wanted = squash(line)
        if wanted.strip("… .") and wanted not in lines:  # `in` moves on to the line that was found.
            return wanted
    return ""


@dataclass(frozen=True)
class Verdict:
    outcome: str  # passed, failed or error
    reason: str


def verdict(as_written: Attempt, problems: list[str], controls: Mapping[str, tuple[Attempt, list[str], tuple[str, ...]]]) -> Verdict:
    """`controls` hold for each mistake what happened, what was unmet, and the texts that should have been in the output."""
    if as_written.broken:
        return Verdict("error", f"Nothing can be said: {as_written.broken}.")
    if problems:
        return Verdict("failed", f"As written, {'; '.join(problems)}.")
    for name, (found, missed, because) in controls.items():
        if found.broken:
            return Verdict("error", f"The control {name} says nothing: {found.broken}.")
        if not missed:
            return Verdict("error", f"The mistake {name} was not noticed, so the expectation proves nothing.")
        if silent := next((x for x in because if squash(x) not in squash(f"{found.out}\n{found.err}")), None):
            return Verdict("error", f"The mistake {name} failed for another reason, its output has no “{silent}”.")
    return Verdict("passed", f"As written it does what the project expects, and {len(controls)} planted mistake{'s were' if len(controls) != 1 else ' was'} noticed.")


def kept(found: Attempt) -> dict[str, Any]:
    """An attempt for the record. Long texts are cut."""
    def cut(text: str) -> str:
        return text if len(text) <= KEPT else f"{text[:KEPT]}\n[{len(text) - KEPT} more characters]"
    return {"broken": found.broken, "code": found.code, "out": cut(found.out), "err": cut(found.err), "files": {k: cut(v) for k, v in (found.files or {}).items()}, "seconds": found.seconds}


def without_facts(found: Attempt, wrong: list[str]) -> Attempt:
    """A run whose place did not hold says nothing."""
    return replace(found, broken=found.broken or f"the place did not hold, {wrong[0]}") if wrong else found
