"""Get the documents of another system, from a program that the operator allowed or from a folder with pages that were exported."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import os
from pathlib import Path
import shutil
import tempfile
import time

from ..assist.process import Program, environment
from ..domain import records as r
from ..domain.errors import Cancelled, Incomplete, InvalidInput, NotPermitted
from ..domain.wire import digest_bytes, utc_text
from ..permissions import Connection
from ..project import Project, Source
from ..sources import files
from ..sources.connector import LARGEST, Foreign, Page, Request, read_page, write_request
from ..sources.feed import Reading, Stopped, as_of, compose
from ..sources.manifest import Manifest
from ..storage.feeds import Feed
from ..storage.store import Store
from .waiting import ENDED, attend, go_on, rest, stopped

AGAIN = 3  # tries for one request if the program fails, because a network can fail for a moment
PATIENCE = 6  # times that the system may ask to wait before the next capture goes on
LONGEST = 86_400  # seconds that a system can ask to wait
ENDING = 5  # seconds that a program gets to end after a stop


def _printable(text: str) -> str:
    return "".join(c for c in " ".join(text.split()) if c.isprintable())[-300:]


class Folder:
    """Pages that somebody exported. The names of the files mean nothing, and the newest answer to a request counts."""

    def __init__(self, root: Path, known: Callable[[str], int]):
        """`known` tells the position up to which a scope was read."""
        self._known = known
        self._pages: dict[tuple[str, str, str | None], tuple[int, Path, str, bool]] = {}
        self.broken: list[str] = []
        self.told: list[str] = []
        try:
            info = root.lstat()
            if files.is_link(info) or not root.is_dir():
                raise Incomplete(f"the folder {root.name} is a link or no folder")
            names = sorted(x.name for x in root.iterdir() if x.suffix.casefold() == ".json")
        except OSError as error:
            raise Incomplete(f"cannot read the folder {root.name}: {error.strerror or type(error).__name__}") from None
        self._twice: dict[tuple[str, str, str | None], str] = {}  # requests with two different answers of the same age
        for name in names:
            self._learn(root / name)
        self.broken += self._twice.values()

    def _learn(self, path: Path) -> None:
        try:
            page = read_page(data := files.plain_file(path, LARGEST))
            if page.position is None:
                raise InvalidInput("a page with an error needs a position in a folder, so that a newer one can replace it")
        except Foreign:
            return self.told.append(f"{path.name} was left out, because it is no page")
        except InvalidInput as error:
            return self.broken.append(f"{path.name}: {error}")
        key, mark = (page.scope, page.ask, page.cursor), digest_bytes(data)
        old = self._pages.get(key)
        if old is not None and old[0] == page.position and old[2] != mark:
            self._twice[key] = f"{old[1].name} and {path.name} answer the same request in two ways"
        if old is None or page.position > old[0]:
            self._twice.pop(key, None)
            self._pages[key] = page.position, path, mark, page.error == "denied"

    def __call__(self, request: Request) -> Page | None:
        if (key := (request.scope, request.ask, request.cursor)) in self._twice:  # One of them can hide what the other one shows.
            return Page(*key, error="failed", detail=self._twice[key])
        found = self._pages.get(key)
        if request.ask == "changes" and (whole := self._pages.get((request.scope, "full", None))) is not None:
            if whole[3] and whole[0] > max(self._known(request.scope), found[0] if found else 0):
                return Page(request.scope, request.ask, request.cursor, error="denied")
            if found is None and whole[0] > self._known(request.scope):  # A new list came instead of the changes.
                return Page(request.scope, request.ask, request.cursor, error="expired")
        if found is not None:
            try:
                data = files.plain_file(found[1], LARGEST)
                if digest_bytes(data) != found[2]:
                    raise InvalidInput("it changed while the folder was read")
                return read_page(data)
            except InvalidInput as error:
                return Page(request.scope, request.ask, request.cursor, error="failed", detail=f"{found[1].name}: {error}")
        if self.broken:
            return Page(request.scope, request.ask, request.cursor, error="failed", detail="; ".join(self.broken[:3]))
        return None


class Asking:
    """A program that is started once for each request. It counts the requests and the time of one capture."""

    def __init__(self, rule: Connection, now: datetime, *, clock: Callable[[], float] | None = None, sleep: Callable[[float], None] | None = None, again: int = AGAIN):
        self.again = again
        self.rule, self.now, self._clock, self._sleep = rule, now, clock or time.monotonic, sleep or rest
        self.requests = 0
        self.told: list[str] = []
        self._began, self._last = self._clock(), None
        self._folder = Path(tempfile.mkdtemp(prefix="kazproof-connect-"))  # An empty place, so that a file of the project is never found by its bare name.

    def __enter__(self) -> Asking:
        return self

    def __exit__(self, *_: object) -> None:
        shutil.rmtree(self._folder, ignore_errors=True)

    def _left(self) -> float:
        return self.rule.minutes * 60 - (self._clock() - self._began)

    def _wait(self, seconds: float) -> bool:
        """Whether there was time to wait."""
        if seconds >= self._left():
            return False
        if seconds > 0:
            self._sleep(seconds)
        return True

    def _tell(self, why: str, said: bytes = b"") -> None:
        words = _printable(said.decode("utf-8", "replace"))
        told = f"{self.rule.name}: {why}" + (f". It said: {words}" if words else "")
        if told not in self.told and len(self.told) < 5:
            self.told.append(told)

    def _once(self, request: Request) -> Page | None:
        seconds = min(self.rule.seconds, max(1.0, self._left()))
        program = Program(self.rule.command, seconds=seconds, limit=LARGEST, env=environment(*self.rule.keys), cwd=self._folder)
        done, ended = attend(lambda: program.run(write_request(request)), program.stop, ending=ENDING, cancelled=stopped)
        if ended:
            raise Cancelled(ENDED)
        if isinstance(done, BaseException):
            raise done
        if done.missing:
            self._tell(f"the program did not start ({done.missing})")
            raise Stopped("failed")
        if done.stopped:
            self._tell(f"the program gave no answer within {seconds:g} seconds" if done.stopped == "time" else f"the answer of the program is larger than {LARGEST >> 20} MiB")
        elif done.code != 0:
            self._tell(f"the program ended with code {done.code}", done.err)
        else:
            try:
                return read_page(done.out)
            except InvalidInput as error:
                self._tell(str(error), done.err)
                raise Stopped("failed") from None  # It would say the same again.
        return None

    def __call__(self, request: Request) -> Page:
        failed, busy, told = 0, 0, len(self.told)
        while True:
            go_on()
            pause = 0.0 if self._last is None or not self.rule.rate else self._last + 60 / self.rule.rate - self._clock()
            if self.requests >= self.rule.requests or not self._wait(pause):
                raise Stopped("limit")
            self.requests, self._last = self.requests + 1, self._clock()
            page = self._once(request)
            if page is None:
                failed += 1
                if failed >= self.again or not self._wait(2 ** failed):
                    raise Stopped("failed")
            elif page.error == "busy":
                busy += 1
                seconds = min(2 ** busy if page.retry_after is None else page.retry_after, LONGEST)
                if busy >= PATIENCE or not self._wait(seconds):
                    raise Stopped("busy", utc_text(self.now + timedelta(seconds=round(self._clock() - self._began) + seconds)))
            else:
                del self.told[told:]  # What went well in the end is no trouble.
                return page


@dataclass(frozen=True)
class Handed:
    """What is known of another system after it was asked. `at` tells until when that is true."""

    manifest: Manifest
    at: str
    told: tuple[str, ...]
    counts: Counter[str]


def allowed(project: Project, source: Source, now: datetime) -> Connection:
    if project.permissions is None:
        raise NotPermitted("reading another system needs a permission file with a table [[connection]], name it with --permissions")
    rule = project.permissions.to_connect(source.id, source.scopes, now)
    if lacking := [x for x in rule.keys if not os.environ.get(x)]:
        raise NotPermitted(f"{rule.name} needs the environment variable {lacking[0]}, which is not set")
    return rule


def _due(feed: Feed, scope: str, days: int, now: datetime) -> bool:
    """Whether everything has to be listed again. A change that was lost is found by nothing else."""
    whole = feed.progress(scope).whole_at
    return whole is not None and now - datetime.fromisoformat(whole) > timedelta(days=days)


def gather(store: Store, project: Project, source: Source, now: datetime, *, full: bool = False) -> Handed:
    """Bring a source up to date and compose what it holds now. Each page is kept at once, so an interruption costs one page."""
    feed = Feed(store, r.named_id("source", source.id))
    moment, language = utc_text(now), project.languages[0]
    if source.by_program:
        with Asking(allowed(project, source, now), now) as ask:
            reading = Reading(source, language, feed, ask, store.blobs.put, moment, looks=True)
            for scope in source.scopes:
                reading.read(scope, full or _due(feed, scope, source.relist_days, now))
    else:
        ask = Folder(source.root, lambda scope: feed.progress(scope).position)
        reading = Reading(source, language, feed, ask, store.blobs.put, moment, looks=False, follows=True)
        for scope in source.scopes:
            reading.read(scope, full)
            if ask.broken and not (known := feed.progress(scope)).trouble:  # It can be newer than all that was read, and hide a document.
                feed.write(scope, {}, replace(known, trouble="damaged"))
        ask.told += [x for x in ask.broken[:3] if not any(x in told for told in reading.told)]
    return Handed(compose(source, feed, moment), as_of(source, feed, moment), tuple(_printable(x) for x in (*ask.told, *reading.told)), reading.counts)
