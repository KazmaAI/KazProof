"""Try the rules that a capture relies on with real requests, before a connector is trusted. Nothing is recorded.

A connector that breaks one of them can make a capture miss a change, call a document deleted or never end. What it promises about itself cannot be tried from outside.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Literal

from ..domain.errors import InvalidInput
from ..domain.wire import digest_bytes
from .connector import Item, Page, Request, fits
from .feed import REASONS, Stopped

RULES = {
    "list": "the list of all documents ends, and every page answers its request",
    "now": "lists and single documents tell what is true now, and not when something changed last",
    "limit": "no page holds more documents than were asked for",
    "position": "the position of lists and single documents never falls, and neither does the one of changes on their way to the last page",
    "version": "one version of a document always has the same content",
    "path": "every path belongs to one document",
    "again": "a second list with smaller pages names the same documents",
    "content": "single documents can be asked for, and their content is the same as in the list",
    "unknown": "a document that does not exist is left out, or called deleted or hidden",
    "changes": "the changes since the list end, and asking again gives the same ones",
    "cursor": "a cursor that is not known is called expired",
}
NOBODY = "kazproof-no-such-document"
NOWHERE = "kazproof-no-such-cursor"
PAGES = 200  # of one pass. A longer one is not read to its end
SAMPLE = 20  # documents whose content is asked for
Result = Literal["ok", "failed", "not tested"]


@dataclass(frozen=True)
class Tried:
    scope: str
    rule: str
    result: Result
    detail: str = ""


@dataclass(frozen=True)
class _Seen:
    """What a page said about a document, without its content."""

    version: int
    state: str
    path: str | None
    mark: str | None  # digest of the content, if it was handed over
    at: int  # position at which this was true

    def agrees(self, other: _Seen) -> bool:
        return (self.version, self.state, self.path) == (other.version, other.state, other.path) and (None in (self.mark, other.mark) or self.mark == other.mark)


@dataclass
class _Pass:
    pages: int = 0
    first: int = 0
    last: int = 0
    whole: bool = False
    resume: str | None = None

    def __post_init__(self) -> None:
        self.documents: dict[str, _Seen] = {}

    @property
    def still(self) -> bool:
        """Whether nothing happened in the system while it was read."""
        return self.first == self.last


class _Broken(Exception):
    def __init__(self, rule: str, detail: str):
        super().__init__(detail)
        self.rule, self.detail = rule, detail


class _Unable(Exception):
    """Nothing more can be tried in this scope. That is not the fault of a rule."""


class Trial:
    """`ask` is what a capture would ask. `single` tells whether it answers any request, or only those whose pages were exported."""

    def __init__(self, ask: Callable[[Request], Page | None], *, single: bool = True, limit: int = 500, pages: int = PAGES):
        self._ask, self.single, self.limit, self.pages = ask, single, limit, pages
        self.tried: list[Tried] = []
        self.requests = 0
        self.unable: dict[str, str] = {}  # why a scope could not be tried to its end
        self._scope, self._reached = "", {"full": 0, "changes": 0}

    def __call__(self, scopes: Iterable[str]) -> list[Tried]:
        for scope in (scopes := tuple(scopes)):
            self._scope = scope
            if not self.single:
                self._reached["full"] = 0  # The scopes can be exported on different days.
            try:
                self._run()
            except _Unable as error:
                self.unable[scope] = str(error)
            for rule in RULES:
                if not any((x.scope, x.rule) == (scope, rule) for x in self.tried):
                    self._tell(rule, "not tested", self.unable.get(scope) or "an earlier rule failed")
        order = list(RULES)
        return sorted(self.tried, key=lambda x: (scopes.index(x.scope), order.index(x.rule)))

    def _tell(self, rule: str, result: Result, detail: str = "") -> None:
        if result == "failed":
            self.tried = [x for x in self.tried if (x.scope, x.rule) != (self._scope, rule)]
        elif any((x.scope, x.rule) == (self._scope, rule) for x in self.tried):
            return  # The first word counts, and only a failure is worse.
        self.tried.append(Tried(self._scope, rule, result, detail))

    def _try(self, rule: str, step: Callable[[], str]) -> bool:
        """One step, which can break its own rule or another one. What it returns is why it could not be tried."""
        try:
            lacking = step()
        except _Broken as error:
            self._tell(error.rule, "failed", error.detail)
            return False
        self._tell(rule, "not tested" if lacking else "ok", lacking)
        return not lacking

    # Requests -------------------------------------------------------------------------------

    def _get(self, request: Request, rule: str, *, errors: tuple[str, ...] = ()) -> Page | None:
        self.requests += 1
        try:
            page = self._ask(request)
        except Stopped as stop:
            if stop.code == "failed":
                raise _Broken(rule, REASONS["failed"]) from None
            raise _Unable(REASONS[stop.code]) from None
        if page is None:
            return None
        if why := fits(page, request):
            raise _Broken(rule, why)
        if page.error == "denied":
            raise _Unable("the connector may not read this scope")
        if page.error is not None:
            if page.error in errors:
                return page
            raise _Broken(rule, f"the answer was {page.error}" + (f": {page.detail}" if page.detail else ""))
        kind = "changes" if request.ask == "changes" else "full"  # Changes begin in the past and catch up.
        if page.position < self._reached[kind]:
            raise _Broken("position", f"it was {self._reached[kind]} and then {page.position}")
        self._reached[kind] = page.position
        if len(page.items) > request.limit and self.single and request.ask != "content":
            raise _Broken("limit", f"{len(page.items)} documents came where {request.limit} were asked for")
        return page

    def _seen(self, item: Item, position: int) -> _Seen:
        try:
            data = item.content()
        except InvalidInput as error:
            raise _Broken("content", str(error)) from None
        return _Seen(item.version, item.state, item.path, None if data is None else digest_bytes(data), position if item.position is None else item.position)

    def _same(self, ident: str, one: _Seen, other: _Seen) -> None:
        if one.version == other.version and None not in (one.mark, other.mark) and one.mark != other.mark:
            raise _Broken("version", f"version {one.version} of {ident} came with two contents")

    def _pass(self, ask: Literal["full", "changes"], rule: str, start: str | None = None, limit: int = 0) -> _Pass | None:
        """Every page of a list or of changes. Nothing if a folder has no such pages."""
        found, cursor, cursors = _Pass(), start, {start}
        if ask == "changes":
            self._reached["changes"] = 0
        while found.pages < self.pages:
            page = self._get(Request(self._scope, ask, cursor=cursor, limit=limit or self.limit), rule)
            if page is None:
                if found.pages:
                    raise _Broken(rule, f"page {found.pages + 1} is missing")
                return None
            found.pages += 1
            found.first = found.first if found.pages > 1 else page.position
            found.last = page.position
            for item in page.items:
                seen = self._seen(item, page.position)
                if ask == "full" and seen.at < found.first:
                    raise _Broken("now", f"{item.id} is told as it was at position {seen.at}, although the list began at {found.first}. Leave that position out, otherwise a document that comes back can stay hidden")
                if (before := found.documents.get(item.id)) is not None:
                    self._same(item.id, before, seen)
                if before is None or seen.at >= before.at:
                    found.documents[item.id] = seen
            if page.next is None:
                found.whole, found.resume = True, page.resume
                return found
            if page.next in cursors:
                raise _Broken(rule, "its pages go round in a circle")
            cursors.add(page.next)
            cursor = page.next
        return found

    # Steps ----------------------------------------------------------------------------------

    def _run(self) -> None:
        listed: list[_Pass] = []
        if not self._try("list", lambda: self._list(listed)):
            return
        whole = listed[0]
        alone = "" if self.single else "a folder only answers with the pages that were exported"
        self._try("path", lambda: self._paths(whole))
        self._try("again", lambda: alone or self._again(whole))
        self._try("content", lambda: alone or self._content(whole))
        self._try("unknown", lambda: alone or self._unknown())
        self._try("changes", lambda: self._changes(whole))
        self._try("cursor", lambda: alone or self._cursor(whole))
        for rule in ("limit", "now", "position", "version"):  # Every page was looked at for these.
            self._tell(rule, "not tested" if alone and rule == "limit" else "ok", alone if rule == "limit" else "")

    def _list(self, listed: list[_Pass]) -> str:
        found = self._pass("full", "list")
        if found is None:
            raise _Unable("no list of this scope was exported")
        if not found.whole:
            raise _Unable(f"the list has more than {self.pages} pages")
        listed.append(found)
        return ""

    def _paths(self, whole: _Pass) -> str:
        paths: dict[str, str] = {}
        for ident, seen in whole.documents.items():
            if seen.state == "present" and paths.setdefault(seen.path, ident) != ident:
                raise _Broken("path", f"{seen.path} belongs to {paths[seen.path]} and to {ident}")
        return "" if paths else "the list is empty"

    def _again(self, whole: _Pass) -> str:
        if not whole.documents:
            return "the list is empty"
        found = self._pass("full", "again", limit=max(1, len(whole.documents) // 5))
        if not found.whole:
            return f"with smaller pages the list has more than {self.pages} of them"
        for ident, seen in found.documents.items():
            if (before := whole.documents.get(ident)) is not None:
                self._same(ident, before, seen)
        if not (whole.still and found.still and whole.first == found.first):
            return "the system changed in the meantime"
        if len(found.documents) != len(whole.documents) or any(k not in whole.documents or not v.agrees(whole.documents[k]) for k, v in found.documents.items()):
            raise _Broken("again", f"the lists name {len(whole.documents)} and {len(found.documents)} documents, or say something else about one of them, although nothing changed")
        return ""

    def _content(self, whole: _Pass) -> str:
        there = [k for k, v in whole.documents.items() if v.state == "present"]
        if not there:
            return "the list names no document that can be read"
        ids = tuple(there[n * len(there) // SAMPLE] for n in range(SAMPLE)) if len(there) > SAMPLE else tuple(there)
        page = self._get(Request(self._scope, "content", ids=ids), "content")
        found = {x.id: self._seen(x, page.position) for x in page.items}
        if late := next((k for k, v in found.items() if v.at < whole.last), None):
            raise _Broken("now", f"{late} is told as it was at position {found[late].at}, although the list ended at {whole.last}")
        for ident in ids:
            before, now = whole.documents[ident], found.get(ident)
            if now is None or now.state != "present":
                if page.position == whole.last:
                    raise _Broken("content", f"{ident} was in the list and cannot be asked for, although nothing changed")
                continue
            if now.mark is None:
                raise _Broken("content", f"{ident} came without content, although it was asked for")
            self._same(ident, before, now)
        return ""

    def _unknown(self) -> str:
        page = self._get(Request(self._scope, "content", ids=(NOBODY,)), "unknown")
        if any(x.state == "present" for x in page.items):
            raise _Broken("unknown", "it handed over a document that does not exist")
        return ""

    def _changes(self, whole: _Pass) -> str:
        if whole.resume is None:
            return "the list does not say where changes begin, so every capture lists everything"
        one = self._pass("changes", "changes", whole.resume)
        if one is None:
            return "no changes since the list were exported"
        if not one.whole:
            return f"the changes have more than {self.pages} pages"
        for ident, seen in one.documents.items():
            if (before := whole.documents.get(ident)) is not None:
                self._same(ident, before, seen)
        if not self.single:
            return ""
        other = self._pass("changes", "changes", whole.resume)
        if one.last == other.last and self._news(one, whole).keys() != self._news(other, whole).keys():
            raise _Broken("changes", "the same question got two answers, although nothing changed")
        self._pass("changes", "changes", one.resume)  # A later capture begins there.
        return ""

    @staticmethod
    def _news(changes: _Pass, whole: _Pass) -> dict[tuple[str, int, str], _Seen]:
        """What the list did not say yet. Old news can be repeated at any time."""
        found = {}
        for ident, seen in changes.documents.items():
            before = whole.documents.get(ident)
            if seen.at > whole.first and (seen.state == "present" if before is None else seen.version >= before.version and not seen.agrees(before)):
                found[ident, seen.version, seen.state] = seen
        return found

    def _cursor(self, whole: _Pass) -> str:
        if whole.resume is None:
            return "the list does not say where changes begin, so there is no cursor to lose"
        if self._get(Request(self._scope, "changes", cursor=NOWHERE), "cursor", errors=("expired",)).error != "expired":
            raise _Broken("cursor", "it answered with a page, so changes could be lost without a word")
        return ""
