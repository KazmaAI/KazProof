"""Keep the documents of another system up to date from the pages that a connector hands over.

Three rules decide everything. An older version never replaces a newer one. A document is only deleted if the system says so. What may no longer be read is neither shown nor taken for deleted.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Protocol

from ..domain.errors import InvalidInput
from ..domain.records import Gap
from ..domain.wire import digest_bytes
from ..project import Source
from . import select
from .connector import Ask, Item, Page, Request, fits
from .files import language_of
from .manifest import Entry, Ignored, Manifest, Sink, content_entry, content_revision, entry_gaps

VERSION = "1"
PRESENT = ("present", "conflict")
CLOSED = ("hidden", "gone")  # What was known of such a document stays withheld, also if it was deleted since
ABSENT = ("deleted", "gone")
INCOMPLETE = "incomplete_sync"
WITHHELD = "withheld"
# Why a scope was not read to its end. Only these words are kept, because a program can say anything.
REASONS = {
    "limit": "the requests or the time of one capture were used up",
    "busy": "the system asked to wait",
    "failed": "the connector gave no usable answer",
    "unsteady": "the system changed while it was listed, so documents can be missing in the list",
    "damaged": "the folder has a page that cannot be used, and nobody knows what it says",
}


@dataclass(frozen=True)
class Known:
    """What is known of one document in one scope. A tombstone stays, so that a late page cannot bring the document back."""

    version: int
    position: int  # of the system when this was true
    state: str = "present"  # or deleted, hidden, conflict, and gone for one that was deleted while it was hidden
    entry: Entry | None = None  # None if its content has not been handed over yet
    path: str = ""  # stays when it cannot be read any more
    seen: int = 0  # number of the last full list that named it
    unread: int = 0  # position at which it was last said to be hidden. That a scope lost it since then says nothing about who may read it
    readers: tuple[str, ...] | None = None  # who may read it, or could at last, if the system tells


@dataclass(frozen=True)
class Progress:
    """How far a scope was read. A capture that was interrupted goes on from here."""

    position: int = 0  # up to which everything is known
    resume: str | None = None  # where the next changes begin
    at: str | None = None  # everything that happened until then is known
    whole_at: str | None = None  # the same, from a full list
    denied: bool = False
    phase: str | None = None  # full, missing or changes while a pass is not finished
    begun: str | None = None  # when this pass began
    next: str | None = None
    then: str | None = None  # where the changes since the beginning of this full list begin. It only counts if the list is whole
    first: int = 0  # position of the first page of this pass
    moved: bool = False  # its pages speak about different states of the system
    names_hidden: bool = False
    stable: bool = False
    number: int = 0  # of the full list
    not_before: str | None = None  # the system asked to wait until then
    trouble: str = ""  # one of REASONS


class Keeper(Protocol):
    """Where the state lies between two captures."""

    def progress(self, scope: str) -> Progress: ...
    def known(self, scope: str, ids: Sequence[str]) -> dict[str, Known]: ...
    def write(self, scope: str, items: Mapping[str, Known], progress: Progress) -> None:
        """All of it or nothing."""
    def missing(self, scope: str, number: int, position: int) -> list[str]:
        """Documents that a full list did not name, although they were there before it began. This includes hidden ones, because they can be deleted by now."""
    def waiting(self, scope: str) -> list[str]:
        """Documents without content."""
    def rows(self) -> Iterable[tuple[str, str, Known]]: ...
    def places(self, ids: Iterable[str]) -> set[str]:
        """Every path that these documents ever had."""


class Stopped(Exception):
    """The capture cannot go on now. `code` is one of REASONS."""

    def __init__(self, code: str, until: str | None = None):
        super().__init__(REASONS[code])
        self.code, self.until = code, until


def decide(known: Known | None, item: Item, position: int, entry: Entry | None, floor: int = 0) -> tuple[str, Known | None]:
    """What an item changes. `position` is the state of the system that it speaks about, `entry` its content if the page holds it, and everything up to `floor` is known."""
    seen = known.seen if known else 0
    if item.state != "present":
        late = known is not None and position < known.position
        unread = max(known.unread if known else 0, position if item.state == "hidden" and not (late and known.state in PRESENT) else 0)
        state = "gone" if item.state == "deleted" and known is not None and known.state in CLOSED else item.state
        if late:  # It was hidden before it was deleted, and only the order of the news was wrong.
            return "delayed", replace(known, unread=unread, state="gone" if known.state == "deleted" and item.state == "hidden" else known.state)
        if known is not None and known.state == state:
            return "duplicate", replace(known, position=position, unread=unread)
        return item.state, Known(max(item.version, known.version if known else 0), position, state, path=known.path if known else "", seen=seen, unread=unread, readers=known.readers if known else None)
    fresh = Known(item.version, position, "present", entry, item.path or "", seen, readers=item.readers)
    if known is None:  # One that was not there at a later time was deleted before anybody saw it.
        return ("new", fresh) if position >= floor else ("delayed", None)
    if known.state not in PRESENT:
        return ("back", fresh) if position > max(known.position, floor) else ("delayed", known)
    if item.version < known.version:
        return "delayed", known
    if known.state == "conflict" and position > known.position:
        return "changed", fresh
    if item.version > known.version:
        if position < known.position:  # The system had an older version at a later time.
            return "conflict", replace(known, state="conflict", version=item.version)
        return "changed", fresh
    if position < known.position:
        return "delayed", known
    if entry is not None and known.entry is not None and entry.blob != known.entry.blob:
        return "conflict", replace(known, state="conflict", position=position)
    # The content is the same. Who may read it, its place and its address can change without a new version.
    kept = replace(fresh, state=known.state, entry=_described(known.entry, item) if entry is None else entry)
    return ("duplicate" if replace(kept, position=known.position) == known else "changed"), kept


def _described(entry: Entry | None, item: Item) -> Entry | None:
    return entry and replace(entry, path=item.path, language=item.language or entry.language, address=item.address, readers=item.readers)


class Reading:
    """Reads the scopes of one source. Every page is kept before the next one is asked for."""

    def __init__(self, source: Source, language: str, keeper: Keeper, ask: Callable[[Request], Page | None], sink: Sink, now: str, *, looks: bool, follows: bool = False):
        """`ask` returns nothing if there is nothing newer. `looks` tells whether single documents can be asked for, and `now` when this capture began.

        The changes that a system tells reach until now. With `follows` they only reach until somebody wrote them down, and there can be later ones.
        """
        self.source, self.language, self.keeper, self._ask, self.sink, self.now, self.looks, self.follows = source, language, keeper, ask, sink, now, looks, follows
        self.counts: Counter[str] = Counter()
        self.told: list[str] = []  # what the operator has to know and what is not kept

    def _page(self, request: Request) -> Page | None:
        page = self._ask(request)
        if page is not None and (why := fits(page, request)):
            raise self._failed(why)
        return page

    def _failed(self, why: str) -> Stopped:
        self.told.append(why)
        return Stopped("failed")

    def _entry(self, item: Item) -> tuple[Entry | None, bytes | None]:
        data = item.content()
        if data is None:
            return None, None
        language = item.language or language_of(self.source, item.path, self.language)
        if len(data) > self.source.max_file_bytes:
            entry = Entry(path=item.path, status="too_large", size=len(data), language=language, detail=f"limit {self.source.max_file_bytes} bytes")
        else:
            entry = content_entry(item.path, data, language, digest_bytes, item.media_type)
        return replace(entry, address=item.address, readers=item.readers), data if entry.blob else None

    def _apply(self, scope: str, page: Page, number: int = 0) -> dict[str, Known]:
        """What the documents of a page change. Content is only stored if it counts, so nothing of a hidden document comes in with a late page."""
        known, floor = self.keeper.known(scope, [x.id for x in page.items]), self.keeper.progress(scope).position
        changed = {}
        for item in page.items:
            try:
                entry, data = self._entry(item)
            except InvalidInput as error:
                raise self._failed(str(error)) from None
            position = page.position if item.position is None else item.position
            what, now = decide(known.get(item.id), item, position, entry, floor)
            self.counts[what] += 1
            if now is None:
                continue
            if data is not None and now.entry is not None and now.entry.blob == entry.blob:
                self.sink(data)
            known[item.id] = changed[item.id] = replace(now, seen=number) if number else now
        return changed

    def _look(self, scope: str, ids: Sequence[str], absent: Callable[[Known], Known] | None = None) -> None:
        """Ask for single documents. With `absent`, those that the answer leaves out are changed too."""
        for at in range(0, len(ids), 100):
            part = tuple(ids[at:at + 100])
            page = self._page(Request(scope, "content", ids=part))
            if page is None or page.error:
                self._refused(scope, page)
            changed = self._apply(scope, page)
            if absent is not None:
                changed |= {k: absent(v) for k, v in self.keeper.known(scope, [x for x in part if x not in changed]).items()}
            self.keeper.write(scope, changed, self.keeper.progress(scope))

    def _refused(self, scope: str, page: Page | None) -> None:
        if page is not None and page.error == "denied":
            raise _Denied
        raise self._failed(f"the answer for {scope} was {page.error}" + (f": {page.detail}" if page.detail else "") if page is not None else f"a page of {scope} is missing")

    def read(self, scope: str, full: bool = False) -> None:
        """Bring a scope up to date. `full` lists everything again, although the changes would be enough."""
        state = self.keeper.progress(scope)
        if state.not_before is not None and state.not_before > self.now:
            return
        if full and state.phase == "changes":
            state = replace(state, phase=None, next=None)
        try:
            self._passes(scope, state, full)
        except _Denied:
            self.keeper.write(scope, {}, replace(self.keeper.progress(scope), denied=True, phase=None, next=None, trouble="", not_before=None))
        except Stopped as stop:
            self.keeper.write(scope, {}, replace(self.keeper.progress(scope), trouble=stop.code, not_before=stop.until))

    def _passes(self, scope: str, state: Progress, full: bool) -> None:
        if self.looks and not state.denied and (waiting := self.keeper.waiting(scope)):
            self._look(scope, waiting)
        restarted, cursors, followed = False, set(), set()  # `cursors` of this pass. Another one may use the same again.
        carried = state.phase is not None  # It began in an earlier capture, and much can have happened since.
        while True:
            if state.phase is None:
                state = replace(state, phase="full" if full or state.resume is None else "changes", next=None, moved=False, begun=self.now)
            if state.phase == "missing":
                state = self._missing(scope, state)
            else:
                ask: Ask = "full" if state.phase == "full" else "changes"
                begins = state.next is None
                if begins and ask == "changes":
                    if self.follows and state.resume in followed:  # Changes that lead to themselves are the last ones.
                        self.keeper.write(scope, {}, replace(state, phase=None))
                        return
                    followed.add(state.resume)
                if begins:
                    cursors.clear()
                page = self._page(Request(scope, ask, cursor=state.next if not begins else state.resume if ask == "changes" else None))
                if page is None:  # Only a folder of pages answers like this.
                    if ask == "full" or not begins:
                        self._refused(scope, None)
                    self.keeper.write(scope, {}, replace(state, phase=None, trouble="", not_before=None))
                    return
                if page.error == "expired" and not restarted and not (ask == "full" and begins):
                    state, restarted, full = replace(state, phase=None, next=None, resume=None), True, True
                    continue
                if page.error:
                    self._refused(scope, page)
                if not begins and page.position < state.first:
                    raise self._failed(f"a page of {scope} is older than the one before it")
                if page.next is not None and page.next in cursors:
                    raise self._failed(f"the pages of {scope} go round in a circle")
                cursors.add(page.next)
                state = self._turn(scope, state, page, begins)
            if state.phase is None and state.trouble:  # A second list is often read in a quieter moment.
                if full == "again":
                    return
                full = "again"
            elif state.phase is None:
                full = False
                if not (state.moved or carried or self.follows) or state.resume is None:
                    return
                state, carried = replace(state, moved=False), False  # What changed while the list was read is in the changes since it began.

    def _turn(self, scope: str, state: Progress, page: Page, begins: bool) -> Progress:
        """Keep one page. A stop after it costs nothing."""
        full = state.phase == "full"
        if begins:
            state = replace(state, first=page.position, begun=min(page.at or self.now, self.now), moved=False, names_hidden=page.names_hidden, stable=page.stable, number=state.number + 1 if full else state.number)
        elif full:
            state = replace(state, moved=state.moved or page.position != state.first, names_hidden=state.names_hidden and page.names_hidden, stable=state.stable and page.stable)
        changed = self._apply(scope, page, state.number if full else 0)
        state = replace(state, next=page.next, trouble="", not_before=None)
        if page.next is None:
            if full:
                state = replace(state, then=page.resume, phase="missing")
            else:
                state = replace(state, resume=page.resume, position=max(state.position, page.position), phase=None, at=state.begun, denied=False)
        self.keeper.write(scope, changed, state)
        if self.looks and (waiting := [k for k, v in changed.items() if v.state == "present" and v.entry is None]):
            self._look(scope, waiting)
        return state

    def _missing(self, scope: str, state: Progress) -> Progress:
        """Decide about documents that the full list did not name. Without a clear word none of them counts as deleted."""
        gone = self.keeper.missing(scope, state.number, state.first)
        after = lambda known, word: replace(known, state=word, position=max(known.position, state.first), entry=None)  # noqa: E731
        hide = lambda known: replace(now := after(known, "hidden"), unread=now.position)  # noqa: E731
        drop = lambda known: after(known, "gone" if known.state in CLOSED else "deleted")  # noqa: E731
        if gone and self.looks:
            self._look(scope, gone, hide)
        elif gone:
            sure = state.names_hidden and not state.moved
            for at in range(0, len(gone), 500):
                part = self.keeper.known(scope, gone[at:at + 500])
                self.counts["deleted" if sure else "hidden"] += len(part)
                self.keeper.write(scope, {k: drop(v) if sure else hide(v) for k, v in part.items()}, state)
        if state.moved and not (state.stable and state.then):  # The changes go on from where they were, or there are none until a list is whole.
            state = replace(state, phase=None, then=None, trouble="unsteady")
        else:
            state = replace(state, phase=None, resume=state.then, then=None, position=max(state.position, state.first), at=state.begun, whole_at=state.begun, denied=False)
        self.keeper.write(scope, {}, state)
        return state


class _Denied(Exception):
    pass


def withheld_gap(source: str) -> Gap:
    """It never tells which documents or how many."""
    return Gap(subject=source, reason=WITHHELD, detail="some documents may not be read, and nothing that rests on them is shown")


def as_of(source: Source, keeper: Keeper, now: str) -> str:
    """Until when everything is known that happened in these scopes. A gap tells about one that was never read to its end."""
    return min([now, *(p.at for scope in source.scopes if (p := keeper.progress(scope)).at and not p.denied)])


def standing(rows: Iterable[tuple[str, str, Known]], denied: Iterable[str]) -> tuple[list[Known], dict[str, bool]]:
    """The documents that can be read now, and the IDs of those that cannot, with whether they still exist as far as anybody knows.

    A document can be in several scopes, and it is there as long as one of them has it.
    """
    closed, by_id = set(denied), defaultdict(list)
    for scope, ident, known in rows:
        by_id[ident].append(replace(known, state="hidden", entry=None, unread=-1) if scope in closed and known.state in PRESENT else known)
    present, hidden = [], {}
    for ident, found in sorted(by_id.items()):
        here = [k for k in found if k.state in PRESENT]
        unread = [k for k in found if k.state in CLOSED]
        best = max(here, key=lambda k: (k.version, k.position), default=None)
        # Whether it may be read is a matter of the document and not of the scope, so the newer word counts.
        if best is not None and all(k.unread <= best.position for k in unread):
            present.append(best)
        elif unread:
            hidden[ident] = best is not None or any(k.state == "hidden" for k in unread)
    return present, hidden


def compose(source: Source, keeper: Keeper, now: str) -> Manifest:
    """The documents of all scopes as one capture. It names what it lacks, and never the documents that may not be read."""
    states = {scope: keeper.progress(scope) for scope in source.scopes}
    rows = [x for x in keeper.rows() if x[0] in states]
    present, hidden = standing(rows, [s for s, p in states.items() if p.denied])
    taken = keeper.places(hidden)
    places: dict[str, list[Known]] = defaultdict(list)
    ignored = []
    for known in present:
        rule = select.ignored(known.path, source.exclude) or ("" if select.first(source.include, known.path) else "not included")
        if rule:
            ignored.append(Ignored(path=known.path, rule=rule))
        else:
            places[known.path].append(known)
    entries = [_shown(path, found, path in taken) for path, found in sorted(places.items())]
    gaps = [*entry_gaps(entries), *_open_ends(source, states, now)]
    if any(hidden.values()) and not source.accept_hidden:
        gaps.append(withheld_gap(source.id))
    policy = {"scopes": source.scopes, "include": source.include, "exclude": source.exclude, "max_file_bytes": source.max_file_bytes}
    return Manifest(source=source.id, adapter="feed", adapter_version=VERSION, revision=content_revision(entries), policy=policy, entries=tuple(entries),
                    ignored=tuple(sorted(set(ignored), key=lambda x: (x.path, x.rule))), gaps=tuple(sorted(gaps, key=lambda g: (g.subject, g.reason))))


def _shown(path: str, found: list[Known], taken: bool) -> Entry:
    if taken:  # Older statements at this place belong to a document that nobody may see.
        return Entry(path=path, status="unavailable", detail="another document had this path before")
    if len(found) > 1:
        return Entry(path=path, status="unavailable", detail=f"{len(found)} documents have this path")
    known = found[0]
    if known.state == "conflict":
        return Entry(path=path, status="unavailable", detail="the system handed over two contents for one version")
    return known.entry or Entry(path=path, status="unavailable", detail="its content was not handed over yet")


def _open_ends(source: Source, states: Mapping[str, Progress], now: str) -> Iterator[Gap]:
    for scope, state in states.items():
        if state.denied:
            yield Gap(subject=scope, reason="denied", detail="the connector may no longer read this scope")
        elif state.whole_at is None:  # Nobody knows yet what else there is.
            yield Gap(subject="*", reason=INCOMPLETE, detail=f"{scope} was never read to its end" + (f", because {REASONS[state.trouble]}" if state.trouble else ""))
        elif state.trouble or state.phase or state.not_before and state.not_before > now:
            yield Gap(subject=scope, reason=INCOMPLETE, detail="changes are missing" + (f", because {REASONS[state.trouble]}" if state.trouble else "") + ". The next capture goes on")
