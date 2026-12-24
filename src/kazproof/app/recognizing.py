"""Let a program that the operator allowed recognize the text in pictures of pages."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
import shutil
import tempfile

from ..assist.process import Program, environment
from ..domain.errors import NotPermitted
from ..domain.wire import digest
from ..extract.hocr import read_sheets
from ..extract.layout import Sheet
from ..extract.scans import Unrecognized
from ..extract.structured import Malformed
from ..permissions import Recognition
from ..project import Project, Source
from ..sources import select

LARGEST = 64 * 1024 * 1024  # bytes of one answer


class Recognizer:
    """Counts the pictures of one run. `told` holds what the operator has to know and what is not kept, because a program can say anything."""

    def __init__(self, rule: Recognition):
        self.rule, self.left = rule, rule.pictures
        self.name = f"{rule.name} {digest(rule.command)[:12]}"
        self.told: list[str] = []
        self._broken = ""

    def room(self, pictures: int) -> str:
        if pictures > self.rule.pictures:
            return f"the text of its {pictures} pictures was not recognized, because {self.rule.name} may read only {self.rule.pictures} in one run"
        if pictures > self.left:
            return f"the text of its pictures was not recognized yet, because {self.rule.name} may read only {self.rule.pictures} in one run. The next capture goes on"
        return ""

    def _fail(self, why: str, said: bytes = b"", final: bool = False) -> Unrecognized:
        words = " ".join(said.decode("utf-8", "replace").split())
        told = f"{self.rule.name}: {why}" + (f". It said: {''.join(c for c in words if c.isprintable())[-300:]}" if words else "")
        if told not in self.told and len(self.told) < 5:
            self.told.append(told)
        self._broken = why if final else ""
        return Unrecognized(why)

    def __call__(self, picture: bytes) -> list[Sheet]:
        if self._broken:
            raise Unrecognized(self._broken)
        self.left -= 1
        folder = tempfile.mkdtemp(prefix="kazproof-read-")  # An empty place, so that a file of the project is never found by its bare name.
        try:
            done = Program(self.rule.command, seconds=self.rule.seconds, limit=LARGEST, env=environment(), cwd=Path(folder)).run(picture)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        if done.missing:
            raise self._fail(f"the program did not start ({done.missing})", final=True)
        if done.stopped:
            raise self._fail(f"the program gave no answer within {self.rule.seconds} seconds" if done.stopped == "time" else "the answer of the program is larger than 64 MiB")
        if done.code != 0:
            raise self._fail(f"the program ended with code {done.code}", done.err)
        try:
            return read_sheets(done.out)
        except Malformed as error:
            raise self._fail(f"the answer of the program is no hOCR: {error}", done.err) from None


def for_source(project: Project, source: Source, now: datetime) -> tuple[Recognizer | None, str]:
    """The program for the pictures of a source, or why there is none."""
    if project.permissions is None:
        return None, "recognizing text in pictures needs a permission file with a table [[recognition]], name it with --permissions"
    try:
        return Recognizer(project.permissions.to_recognize(source.id, now)), ""
    except NotPermitted as error:
        return None, str(error)


def is_scan(source: Source, path: str) -> bool:
    return any(select.matches(p, path) for p in source.scans)
