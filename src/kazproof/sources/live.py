"""Read the pages of a published site. Whatever was not asked, not answered or not shown stays a named gap."""
from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Callable, Collection, Iterable, Mapping
import codecs
from dataclasses import dataclass, field, replace
import re
import time
from typing import Protocol
from urllib.parse import parse_qsl, quote, unquote

from ..domain.errors import Incomplete, InvalidInput
from ..domain.records import Gap
from ..extract import css
from ..extract.documents import TRANSCRIBERS
from ..extract.html import Page
from ..extract.text import Text, squash
from ..extract.xml import parse_xml
from ..project import Source
from . import select
from .address import INDEX, SAFE, Place, based, origin, same_page, split, stem
from .files import language_of, policy_of
from .manifest import READ, Entry, Ignored, Manifest, Sink, content_entry, content_revision, entry_gaps, media_type
from .robots import EVERYTHING, parse_robots
from .robots import LIMIT as ROBOTS_LIMIT

VERSION = "2"
LONGEST = 30 * 60  # seconds for one capture
TOTAL = 1024 ** 3  # bytes of one capture
GIVE_UP = 5  # pages in a row without any answer
AGAIN = 5  # pages that are asked twice, to see whether the site changed meanwhile, and forms of a query for each page
SITEMAPS = 50
HOPS = 5
NOT_ASKED = "not asked, "
NOWHERE = "no-such-page-kazproof"
MISSING, CLOSED = (404, 410), (401, 403, 407, 451)
MOVED, FOR_NOW = (301, 302, 303, 307, 308), (302, 303, 307)
_SIGN = r"(?:log-?in|log-?on|sign-?in|sso|auth|authorize|oauth2?|saml2?|idp|cas)"
_LOGIN = re.compile(rf"(?i)(?:^|[/_.-]){_SIGN}(?:$|[/_.-])")  # in an address outside
_LOGIN_PAGE = re.compile(rf"(?i)(?:.*/)?{_SIGN}(?:\.\w+|/{INDEX})?")  # a page of the site, where a guide can have such a word in its name
_GONE = re.compile(r"(?i)\b404\b|not (?:be )?found|does(?: not|n[’']t) exist|no longer (?:here|exists)|غير موجود|لم (?:يتم العثور|نعثر|نجد)|لا توجد (?:هذه )?(?:ال)?صفحة")
_SHELL = ("root", "app", "__next", "__nuxt", "gatsby", "svelte", "q-app")
_TYPES = {"text/html": "text/html", "application/xhtml+xml": "text/html", "text/css": "text/css", "application/json": "application/json", "text/markdown": "text/markdown", "text/plain": "text/plain"}
_LEFT_OUT = ("image/", "audio/", "video/", "font/", "application/")


@dataclass(frozen=True)
class Answer:
    status: int  # 0 if there was none
    headers: Mapping[str, str] = field(default_factory=dict)  # names in small letters
    body: bytes = b""
    failure: str = ""  # why the answer is missing or not complete
    too_large: bool = False


class Asker(Protocol):
    def ask(self, target: str, *, language: str = "", limit: int) -> Answer: ...


def _header(value: str) -> tuple[str, str]:
    """Media type and character set."""
    kind, _, rest = value.partition(";")
    found = re.search(r"(?i)charset\s*=\s*\"?([\w.:-]+)", rest)
    return kind.strip().casefold(), found[1] if found else ""


def _type(path: str, kind: str, body: bytes) -> str:
    """The media type of an answer. A server calls many texts plain and many files unknown, their name says more. Without any type a browser looks at the content."""
    named = media_type(path)
    if kind == "text/plain" and named.startswith("text/") and named != "text/html":
        return named
    if not kind and re.match(rb"(?i)(?:\xef\xbb\xbf)?\s*<(?:!doctype html|html|head|body)\b", body[:1024]):
        return "text/html"
    return _TYPES.get(kind) or (kind if named == "application/octet-stream" else named)


def converted(body: bytes, named: str) -> tuple[bytes, str]:
    """Text in UTF-8, and what it was before. What cannot be converted stays as it is, and its reader says so."""
    if not named and (found := re.search(rb"(?i)<meta[^>]{0,200}?charset\s*=\s*[\"']?([\w.:-]+)", body[:4096])):
        named = found[1].decode("ascii", "replace")
    try:
        name = codecs.lookup(named).name if named else "utf-8"
        if name in ("utf-8", "ascii", "utf-16", "utf-8-sig") or body.startswith((b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff")):
            return body, ""
        return body.decode(name).encode("utf-8"), f"converted from {name}"
    except (UnicodeError, LookupError):  # Also raised for codecs that do not read text.
        return body, ""


class Reading:
    """What an answer is good for as evidence of what readers see."""

    def __init__(self, answer: Answer, path: str):
        kind, charset = _header(answer.headers.get("content-type", ""))
        self.media = _type(path, kind, answer.body)
        self.body, self.note = converted(answer.body, charset) if self.media.startswith("text/") else (answer.body, "")
        self.page: Page | None = None
        self.words = ""
        if self.media == "text/html":
            try:
                self.page = Page(Text(self.body).text)
            except InvalidInput:
                return  # The reader of the page tells why.
            self.words = " ".join(squash(b.text) for b in self.page.blocks if b.status == "parsed" and b.form not in ("title", "metadata"))

    def locked(self) -> bool:
        """A form that asks for a password, and next to nothing else."""
        return self.page is not None and any(n.tag == "input" and n.attrs.get("type", "").casefold() == "password" for n in self.page.elements) and len(self.words.split()) < 60

    def scripted(self) -> bool:
        return self.page is not None and any(n.tag == "script" for n in self.page.elements)

    def empty(self) -> bool:
        """The frame of a page whose text only appears once its scripts ran."""
        if not self.scripted():
            return False
        count = len(self.words.split())
        return not count or count < 20 and any(n.tag == "noscript" and re.search(r"(?i)script|\bjs\b", n.text()) or n.attrs.get("id") in _SHELL and not squash(n.text()) for n in self.page.elements)

    def links(self) -> Iterable[tuple[str, bool]]:
        """Addresses of further pages, and of style sheets."""
        for node in self.page.elements if self.page else ():
            kinds = node.attrs.get("rel", "").casefold().split()
            if node.tag == "meta" and node.attrs.get("http-equiv", "").casefold() == "refresh":
                if found := re.search(r"(?i)url\s*=\s*[\"']?([^\"']+)", node.attrs.get("content", "")):
                    yield found[1], False
            elif not node.attrs.get("href"):
                continue
            elif node.tag in ("a", "area") or node.tag == "link" and ({"next", "prev"} & {*kinds} or "alternate" in kinds and "hreflang" in node.attrs):
                yield node.attrs["href"], False
            elif node.tag == "link" and "stylesheet" in kinds:
                yield node.attrs["href"], True

    def base(self) -> str:
        return next((n.attrs["href"] for n in self.page.elements if n.tag == "base" and n.attrs.get("href")), "") if self.page else ""


class Capture:
    def __init__(self, source: Source, default: str, sink: Sink, client: Asker, last: Manifest | None, others: Iterable[str], clock: Callable[[], float]):
        self.source, self.default, self.sink, self.client, self.clock = source, default, sink, client, clock
        self.place = Place(source.address or "")
        self.last = last if last is not None and last.policy.get("address") == source.address else None
        self.others = tuple(others)  # languages of the project, to see whether an address answers in several
        self.start = tuple(source.start) or (INDEX,)
        self.entries: dict[str, Entry] = {}
        self.ignored: dict[str, str] = {}
        self.absent: set[str] = set()
        self.moved: dict[str, str] = {}
        self.for_now: set[str] = set()  # what leads elsewhere only for the time being
        self.texts: dict[str, str] = {}  # what the pages said, to see whether it is still the same at the end
        self.queries: dict[str, dict[tuple[str, ...], str]] = defaultdict(dict)  # one address for each set of names after a question mark
        self.gaps: list[Gap] = []
        self.waiting: deque[str] = deque()
        self.known: set[str] = set()
        self.wanted: dict[str, bool] = {}  # pages that the project expects, and whether another one can stand for them
        self.robots, self.robots_state = EVERYTHING, "obeyed"
        self.nowhere: Reading | str | None = None  # what the site answers if there is no page
        self.asked = self.silent = self.size = 0
        self.end = clock() + LONGEST
        self.stopped = self.since = ""

    # Addresses ----------------------------------------------------------------------------------------------

    def add(self, path: str, *, named: bool = False) -> None:
        """`named` paths were asked for by the project or the site, so that their form does not matter."""
        if path in self.known:
            return
        self.known.add(path)
        rule = select.ignored(path, self.source.exclude) or (None if select.first(self.source.include, path) else "not included")
        if rule is None and not named and self.source.include == ("**",) and (kind := media_type(path)) not in _TYPES.values() and kind.startswith(_LEFT_OUT) and kind != "application/octet-stream" and kind not in TRANSCRIBERS:
            rule = "no page"
        if rule is not None:
            self.ignored[path] = rule
        else:
            self.waiting.append(path)

    def follow(self, address: str, page: str, sheet: bool = False) -> None:
        path, special = self.place.of(address, page)
        if path is not None:
            self.add(path)
            if special == "query" and not sheet:
                query = split(address, page).query
                forms = self.queries[path]
                if len(forms) < AGAIN:
                    forms.setdefault(tuple(sorted({k for k, _ in parse_qsl(query, keep_blank_values=True)})), quote(query, safe=SAFE + "?%"))
        elif special == "unusable":
            self.ignored.setdefault(squash(address)[:300] or "?", "no usable address")

    # Answers ------------------------------------------------------------------------------------------------

    def ask(self, path: str, language: str = "", query: str = "") -> Answer:
        return self.client.ask(self.place.target(path) + (f"?{query}" if query else ""), language=language or language_of(self.source, path, self.default), limit=self.source.max_file_bytes)

    def fail(self, path: str, status: str, detail: str) -> None:
        self.entries[path] = Entry(path=path, status=status, detail=detail)

    def visit(self, path: str) -> None:
        if not self.robots.allows(self.place.target(path)):
            self.fail(path, "denied", "robots.txt of the site does not allow programs here")
            return
        self.asked += 1
        answer = self.ask(path)
        self.silent = 0 if answer.status else self.silent + 1
        if answer.too_large:
            self.fail(path, "too_large", f"limit {self.source.max_file_bytes} bytes")
        elif answer.failure:
            self.fail(path, "unavailable", answer.failure)
        elif answer.status in MISSING:
            self.absent.add(path)
        elif answer.status in CLOSED:
            self.fail(path, "denied", f"the site answered with {answer.status}")
        elif answer.status in MOVED:
            self._move(path, answer)
        elif answer.status != 200:
            self.fail(path, "unavailable", f"the site answered with {answer.status}")
        else:
            self._keep(path, Reading(answer, path), "accept-language" in answer.headers.get("vary", "").casefold())

    def _goal(self, path: str, answer: Answer) -> tuple[str, str]:
        """Where a redirect leads: a path or an address outside, and why it cannot be followed."""
        here, location = self.place.origin + self.place.target(path), answer.headers.get("location", "")
        goal, special = self.place.of(location, here)
        if not location.strip() or special == "unusable":
            return "", "the site redirects to no valid address"
        parts = split(location, here)
        shown = goal or f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}{parts.path}"[:300]
        if _LOGIN_PAGE.fullmatch(goal) and not same_page(path, goal) if goal else _LOGIN.search(f"{parts.hostname}{parts.path}"):
            return shown, f"the site asks for a sign-in at {shown}"
        return shown, f"the site leads readers to {goal} with a query, which was not asked" if special == "query" else ""

    def _move(self, path: str, answer: Answer) -> None:
        goal, why = self._goal(path, answer)
        if why:
            self.fail(path, "denied" if "sign-in" in why else "unavailable", why)
            return
        self.moved[path] = goal
        if answer.status in FOR_NOW:
            self.for_now.add(path)
        if "://" not in goal:
            self.add(goal, named=True)

    def _keep(self, path: str, found: Reading, varies: bool = False) -> None:
        if found.locked():
            self.fail(path, "denied", "the page asks for a password")
            return
        if isinstance(self.nowhere, Reading) and found.words and found.words == self.nowhere.words and path not in self.start:
            if not found.scripted() or _GONE.search(found.words):
                self.absent.add(path)
            else:
                self.fail(path, "unavailable", "shows the same text as an address that does not exist, so the page is missing or its text needs scripts, which are never run")
            return
        self.size += len(found.body)
        language = language_of(self.source, path, self.default)
        entry = content_entry(path, found.body, language, self.sink, found.media)
        if entry.status == "binary" and found.media.startswith("text/"):
            self.fail(path, "unreadable", "the site calls it a text, but the content is binary")
            return
        self.entries[path] = replace(entry, detail=found.note) if found.note and entry.status == "captured" else entry
        if entry.status != "captured":
            return
        here = self.place.origin + self.place.target(path)
        if found.page is not None:
            self.texts[path] = found.words
            if found.empty():
                self.gaps.append(Gap(subject=path, reason="unrendered", detail="shows no text without its scripts, which are never run"))
            if varies:
                self._other_language(path, language)
            for address, sheet in found.links():
                self.follow(address, based(found.base(), here), sheet)
        elif found.media == "text/css":
            try:
                for address in css.read_sheet(Text(found.body).text, path, "").imports:
                    self.follow(address, here, True)
            except InvalidInput:
                pass  # The comparison that needs this style sheet tells that it cannot be read.

    def _other_language(self, path: str, language: str) -> None:
        """One address that answers in several languages shows this capture only one of them."""
        if (other := next((x for x in self.others if x != language), None)) is None:
            return
        if self._now(path, other) != self.texts[path]:
            self.gaps.append(Gap(subject=path, reason="negotiated", detail=f"the address answers readers in {other} differently, only {language} was captured"))

    def _now(self, path: str, language: str = "", query: str = "") -> str | None:
        """What a page says if it is asked for again, or nothing if it does not answer."""
        answer = self.ask(path, language, query)
        self.silent = 0 if answer.status else self.silent + 1
        return Reading(answer, path).words if answer.status == 200 and not answer.failure and not answer.too_large else None

    # Lists of pages -----------------------------------------------------------------------------------------

    def rules(self) -> None:
        """What the site asks programs to leave alone. If it cannot tell, nothing is asked."""
        target = "/robots.txt"
        for _ in range(HOPS + 1):
            answer = self.client.ask(target, limit=ROBOTS_LIMIT)
            if answer.status == 200 and not answer.failure and not answer.too_large:
                self.robots = parse_robots(answer.body)
                return
            if answer.status in MOVED:
                parts = split(answer.headers.get("location", ""), self.place.origin + target)
                if parts is not None and origin(parts) == self.place.origin and not parts.query:
                    target = parts.path or "/"
                    continue
            elif 400 <= answer.status < 500 and answer.status != 429:
                return  # There are no rules.
            break
        raise Incomplete(f"{self.place.origin} does not tell which pages programs may read, robots.txt: {answer.failure or ('it is too large' if answer.too_large else f'the site answered with {answer.status}')}")

    def sitemaps(self) -> None:
        """Pages that the site itself lists. A site without such a list is read from link to link."""
        waiting = deque((x, True) for x in self.robots.sitemaps) or deque([("/sitemap.xml", False)])
        seen: set[str] = set()
        while waiting and len(seen) < SITEMAPS:
            address, named = waiting.popleft()
            parts = split(address, self.place.origin + "/")
            if parts is None or parts.path in seen or origin(parts) != self.place.origin or parts.query or not self.robots.allows(parts.path):
                continue
            seen.add(parts.path)
            answer = self.client.ask(quote(unquote(parts.path), safe=SAFE), limit=self.source.max_file_bytes)
            why = answer.failure or ("it is too large" if answer.too_large else f"the site answered with {answer.status}" if answer.status != 200 else "")
            if not why:
                try:
                    root = parse_xml(answer.body)
                except InvalidInput as error:
                    why = str(error)
                else:
                    for item in root.all("loc"):
                        if root.tag == "sitemapindex":
                            waiting.append((item.text.strip(), True))
                        else:
                            self.follow(item.text, self.place.base)
                    path, _ = self.place.of(address, self.place.origin + "/")
                    if path is not None and path not in self.known:  # The comparison of a site also reads its lists.
                        self.add(path, named=True)
                        if self.waiting and self.waiting[-1] == path:
                            self._keep(self.waiting.pop(), Reading(answer, path))
            if why and named:
                self.gaps.append(Gap(subject=parts.path.strip("/") or "sitemap", reason="unreadable", detail=f"the list of pages could not be read: {why}"))
        if waiting:
            self.gaps.append(Gap(subject="*", reason="limit", detail=f"stopped after {SITEMAPS} lists of pages"))

    # The whole capture --------------------------------------------------------------------------------------

    def full(self) -> str:
        """Why no further page is asked for."""
        if self.asked >= self.source.max_pages:
            return f"the limit is {self.source.max_pages} pages"
        if self.size >= TOTAL:
            return f"the limit is {TOTAL} bytes"
        if self.clock() >= self.end:
            return f"the limit is {LONGEST // 60} minutes"
        return f"the site did not answer {GIVE_UP} times in a row" if self.silent >= GIVE_UP else ""

    def keep(self, since: str) -> None:
        """Take over what the last capture got, and ask again for the rest.

        That a page was gone or led elsewhere can be older than that capture. It is asked for again as soon as anything mentions it.
        """
        last, self.since = self.last, since
        again = {g.subject for g in last.gaps if g.reason == "changed_while_reading"}
        self.entries = {e.path: e for e in last.entries if e.status in READ and e.path not in again}
        self.ignored = {i.path: i.rule for i in last.ignored if not i.rule.startswith(NOT_ASKED)}
        self.gaps = [g for g in last.gaps if g.subject in self.entries]
        self.moved = {p: g for p, g in last.redirects.items() if g in self.entries and same_page(p, g)}  # Another address of a page that is kept.
        self.known = {*self.entries, *self.moved, *self.ignored}
        for path in sorted({*again, *(e.path for e in last.entries if e.status not in READ), *(i.path for i in last.ignored if i.rule.startswith(NOT_ASKED))}):
            self.add(path, named=True)

    def learn(self) -> None:
        """Ask for a page that cannot exist. Many sites answer with a friendly text or with their first page."""
        if not self.robots.allows(self.place.target(NOWHERE)):
            return
        answer = self.ask(NOWHERE)
        if answer.status == 200 and not answer.failure:
            found = Reading(answer, NOWHERE)
            self.nowhere = found if not found.empty() else None
        elif answer.status in MOVED:
            goal, why = self._goal(NOWHERE, answer)
            self.nowhere = goal if not why else None

    def run(self, wanted: Callable[[Collection[str]], Mapping[str, bool]]) -> None:
        def expect() -> None:
            for path, strict in sorted(wanted(self.entries.keys()).items()):
                self.wanted.setdefault(path, strict)
                self.add(path, named=True)
        self.learn()
        for path in self.start:
            self.add(path, named=True)
        expect()
        for entry in self.last.entries if self.last else ():
            self.add(entry.path, named=True)
        self.sitemaps()
        while self.waiting and not self.stopped:
            while self.waiting and not (why := self.full()):
                self.visit(self.waiting.popleft())
            if self.waiting:
                self.stopped = why
            else:
                expect()

    def variants(self) -> None:
        """Addresses with a query belong to one page, unless they show another text. Then there are pages that nobody read."""
        for path in sorted(p for p in self.queries if p in self.texts):
            other = [names for names, query in sorted(self.queries[path].items()) if self.robots.allows(f"{self.place.target(path)}?{query}")
                     and (self.silent >= GIVE_UP or self.clock() >= self.end or self._now(path, query=query) != self.texts[path])]
            if other:
                self.gaps.append(Gap(subject=path, reason="query", detail=f"addresses with ?{', ?'.join('&'.join(x) for x in other)} show something else and were not captured"))

    def check_again(self) -> None:
        """Ask some pages a second time. A site that was published meanwhile would be a mixture of two states. Pages with another text at every request say nothing about that."""
        pages = sorted(self.texts)
        for path in pages[::max(1, -(-len(pages) // AGAIN))]:
            if self.silent < GIVE_UP and (now := self._now(path)) != self.texts[path] and self._now(path) == now:
                self.gaps.append(Gap(subject=path, reason="changed_while_reading", detail="the page showed another text at the end of the capture"))

    # What the answers mean ----------------------------------------------------------------------------------

    def leads(self, path: str) -> str:
        """Where a redirect ends, or nothing if it goes round in a circle."""
        for _ in range(HOPS + 1):
            if path not in self.moved:
                return path
            path = self.moved[path]
        return ""

    def settle(self) -> None:
        """A redirect is only harmless if readers still get the same page, or if nobody expected this one."""
        had = {e.path for e in self.last.entries} if self.last else set()
        for path, goal in sorted(self.moved.items()):
            end = self.leads(path)
            state = self.entries.get(end)
            if not end:
                self.fail(path, "unavailable", "the redirects lead round in a circle or are too many")
            elif end in self.absent or goal == self.nowhere and path not in self.start and state is not None and state.status in READ:
                self.absent.add(path)
            elif state is not None and state.status not in READ:
                self.fail(path, state.status, f"the site leads readers to {end}: {state.detail}"[:500])
            elif not same_page(path, end) and (self.wanted.get(path) or path in had and path in self.for_now or path in self.start and "://" in end):
                self.fail(path, "unavailable", f"the site leads readers to {end}")
        self.moved = {p: g for p, g in self.moved.items() if p not in self.absent and p not in self.entries}

    def names(self) -> None:
        """A page can have several addresses, such as `guide`, `guide/` and `guide.html`. It gets the one that the project expects."""
        renamed: dict[str, str] = {}
        had = {e.path for e in self.last.entries} if self.last else set()  # A page keeps its name, whatever links lead to it now.
        for path in sorted(p for p in self.moved if p in self.wanted):
            end = self.leads(path)
            if same_page(path, end) and end in self.texts and end not in self.wanted and end not in renamed:
                del self.moved[path]
                self.entries[path] = replace(self.entries.pop(end), path=path, address=end)
                self.texts[path] = self.texts.pop(end)
                renamed[end] = path
        families = defaultdict(list)
        for path in sorted(self.texts):
            families[stem(path), self.texts[path]].append(path)
        for members in families.values():
            best = min(members, key=lambda p: (p not in self.wanted, p not in had, not p.endswith("/" + INDEX), "." not in p, p))
            for path in members:
                if path != best:
                    del self.entries[path]
                    renamed[path] = best
        self.moved |= renamed
        self.gaps = [replace(g, subject=renamed.get(g.subject, g.subject)) for g in self.gaps]

    def manifest(self) -> Manifest:
        if self.last is not None:  # What was gone and is not mentioned any more did not come back.
            self.absent |= {p for p in self.last.absent or () if p not in self.known}
            self.moved = {**{p: g for p, g in (self.last.redirects or {}).items() if p not in self.known}, **self.moved}
        self.gaps += [Gap(subject=p, reason="missing", detail="the capture should begin at this page, and the site does not have it") for p in self.source.start if p in self.absent]
        for path in self.waiting:
            self.ignored[path] = f"{NOT_ASKED}{self.stopped}"
        if self.stopped:
            self.gaps.append(Gap(subject="*", reason="limit" if "limit" in self.stopped else "unavailable", detail=f"{len(self.waiting)} known addresses were not asked: {self.stopped}"))
        entries = [self.entries[p] for p in sorted(self.entries)]
        source = self.source
        gaps = sorted(dict.fromkeys([*self.gaps, *entry_gaps(entries)]), key=lambda g: (g.subject, g.reason, g.detail))
        return Manifest(source=source.id, adapter="live", adapter_version=VERSION, revision=content_revision(entries), policy=policy(source, self.robots_state, self.since),
                        entries=tuple(entries), ignored=tuple(Ignored(path=p, rule=r) for p, r in sorted(self.ignored.items())), gaps=tuple(gaps),
                        absent=tuple(sorted(self.absent)), redirects=dict(sorted(self.moved.items())))


def policy(source: Source, robots: str = "obeyed", since: str = "") -> dict[str, object]:
    return {**policy_of(source), "address": source.address, "start": source.start, "max_pages": source.max_pages, "robots": robots, "scripts": "not run", "cookies": "none", **({"since": since} if since else {})}


def capture(source: Source, default_language: str, sink: Sink, client: Asker, *, wanted: Callable[[Collection[str]], Mapping[str, bool]] = lambda _: {}, last: Manifest | None = None,
            since: str = "", others: Iterable[str] = (), ignore_robots: bool = False, clock: Callable[[], float] = time.monotonic) -> Manifest:
    """Read the site from its first pages, its own lists and the pages that the project expects, from link to link.

    `wanted` names the expected pages, given those that were found, and tells whether each must be there itself. `last` is the capture before, so that a page that is gone is noticed.
    With `since`, the time of its oldest page, that capture is completed instead of repeated.
    """
    work = Capture(source, default_language, sink, client, last, others, clock)
    if ignore_robots:
        work.robots_state = "ignored with permission"
    else:
        work.rules()
    if since:
        work.keep(since)
    work.run(wanted)
    work.variants()
    work.check_again()
    work.settle()
    work.names()
    if not any(e.status in READ for e in work.entries.values()):
        first = next((work.entries[p].detail for p in (*work.start, *sorted(work.entries)) if p in work.entries), "the site does not have the page at which the capture begins")
        raise Incomplete(f"no page of {source.address} could be read: {first}")
    return work.manifest()
