"""One page with its versions in other languages as a package for the judge. Everything stands in it once: the texts, what decides, and the sentences as a numbered list. Looking changes nothing."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import html
import re

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import digest
from ..evidence.links import PAIRED
from ..evidence.view import View
from ..extract.text import squash
from ..project import Project
from ..storage.store import Store
from . import comparing, judge_texts
from .auditing import assessor
from .judge_queue import KIND_OF, Line, Maker, Wait, joined, page_of

TOGETHER = 40_000  # characters of all texts that decide, up to which each package shows them whole
LONG, EACH = 50_000, 267  # characters of one part of a page, and for how many of them one sentence counts
SAID = 400  # characters of a sentence that stands on another page
PASSED = ("behavior", "measurement")  # roles of sources whose files are too large and too strange to be shown whole
File = tuple[str, str]  # source and path


# The words of a file ----------------------------------------------------------------------------------------------

_LEFT_OUT = re.compile(r"(?is)<!--.*?-->|<(script|style|template)\b.*?</\1\s*>")
_CELLS = re.compile(r"(?i)</t[dh]>[^\S\n]*<t[dh]\b[^>]*>")
_PICTURE = re.compile(r"(?is)<img\b[^>]*?\balt=(\"[^\"]*\"|'[^']*')[^>]*>")
_TAG = re.compile(r"(?s)</?[a-zA-Z!][^>]*>")


def _plain(text: str) -> str:
    """An HTML file without its marks. Every line keeps its number."""
    breaks = lambda m: "\n" * m[0].count("\n")  # noqa: E731
    text = _CELLS.sub(" | ", _LEFT_OUT.sub(breaks, text))
    return html.unescape(_TAG.sub(breaks, _PICTURE.sub(lambda m: f"[picture: {m[1][1:-1]}]" + breaks(m), text)))


def lines_of(view: View, path: str) -> list[tuple[int, str]]:
    """The lines with words and their numbers, as a package shows them."""
    text = view.text(path).text
    if view.media_type(path) == "text/html" and view.transcript(path) is None:
        text = _plain(text)
    return [(n, x.rstrip()) for n, x in enumerate(re.split(r"\r\n|\r|\n", text), 1) if x.strip()]


def displayed(view: View, path: str, quote: str) -> list[int]:
    """Lines of an HTML file in which a package shows these words, such as several cells of one row."""
    if view.media_type(path) != "text/html" or view.transcript(path) is not None:
        return []
    wanted = re.compile(rf"(?<!\w){re.escape(squash(quote))}(?!\w)")
    return [n for n, x in lines_of(view, path) if wanted.search(squash(x))]


# Questions --------------------------------------------------------------------------------------------------------

@dataclass
class Hung:
    """A question about two texts that is answered with the sentences it speaks of. `lacks` is the page that is said to lack something, and then only the word `different` says that it does."""

    wait: str
    about: str
    told: str
    page: File  # of `statement` in the question of its own
    other: File | None
    related: tuple[str, ...] = ()  # sentences on both sides
    lacks: File | None = None
    alone: bool = False  # nothing on the page stands for it, so it has a number of its own
    beside: str = ""
    loose: bool = False  # two sentences that a rule put side by side, which can have nothing to do with each other


@dataclass
class Asked:
    name: str  # Q1
    file: File
    line: int | None
    text: str
    occurrence: r.Occurrence | None = None
    revision: str = ""
    hung: list[Hung] = field(default_factory=list)


@dataclass
class Sheet:
    """A page group with all of its sentences, the same for the same texts whoever has judged them already."""

    name: str
    files: list[File]
    asked: list[Asked]
    parts: list[dict[File, tuple[int, int]]]  # the lines of each file that a part shows
    texts: dict[File, list[tuple[int, str]]]
    unread: dict[File, str]

    def letter(self, file: File) -> str:
        n = self.files.index(file)
        return chr(65 + n) if n < 26 else f"P{n + 1}"

    def inside(self, part: int) -> list[Asked]:
        """The questions of one part. What has no line belongs to the last one."""
        last = len(self.parts) - 1

        def at(q: Asked) -> int:
            return next((n for n, x in enumerate(self.parts) if q.file in x and q.line is not None and x[q.file][0] <= q.line <= x[q.file][1]), last)
        return [q for q in self.asked if at(q) == part] if last else self.asked

    def title(self, part: int) -> str:
        return self.name + (f"#{part + 1}" if len(self.parts) > 1 else "")

    def package(self, part: int) -> str:
        """The name that an answer gives back. It changes with every sentence, every line beside one and every number."""
        return f"{self.title(part)}@{digest([[q.name, q.revision, *sorted(h.wait for h in q.hung)] for q in self.inside(part)])[:12]}"

    def by_name(self) -> dict[str, Asked]:
        return {q.name: q for q in self.asked}


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold()))


def _covers(passage: str, sentence: str) -> bool:
    """Whether a sentence is a part of a passage, or the other way round. A sentence can begin with words of the line above it."""
    a, b = squash(passage).casefold(), squash(sentence).casefold()
    if not a or not b:
        return False
    one, two = _words(a), _words(b)
    return a in b or b in a or len(one & two) >= 0.6 * max(1, min(len(one), len(two)))


class Book:
    """All pages of a project with the questions about them."""

    def __init__(self, store: Store, project: Project, maker: Maker):
        self.store, self.project = store, project
        self._begin(maker)

    def _begin(self, maker: Maker) -> None:
        store, project = self.store, self.project
        self.maker, self.line = maker, Line.of(store)
        self._seen = self.line.reads, len(self.line.changes)
        self.languages = {tag: n for n, tag in enumerate(project.languages)}
        pairs = []
        self.compared: dict[str, tuple[File, File]] = {}  # the two pages of a statement about whole pages
        for item in self.line.places.values():
            if item.method in PAIRED and (found := self.line.pages(item.id)) is not None:
                self.compared[item.id] = found
                pairs.append(found)
        self.groups = joined(pairs)
        self._hung: dict[str, list[tuple[r.Record, Wait]]] | None = None
        self._sheets: dict[str, Sheet] = {}
        self._order: dict[str, int] | None = None
        self._decides: tuple[list[File], bool] | None = None
        self._mark: str | None = None

    def look(self) -> Book:
        """The same with everything that changed since. Only the pages that it is about are put together again."""
        line = Line.of(self.store)
        if line is not self.line or line.reads != self._seen[0]:
            self._begin(Maker(self.store, self.project, assessor(self.store, self.project, self.maker.worker.moment)))
            return self
        changed = {i for x in line.changes[self._seen[1]:] for i in x}
        self._seen = line.reads, len(line.changes)
        if changed:
            self.maker = Maker(self.store, self.project, assessor(self.store, self.project, self.maker.worker.moment), self.maker.near)  # What was read about a statement can be another now, but the words of the files are the same.
        if self._hung is None:
            return self
        asked = {i for i in changed if KIND_OF.get(i.partition(":")[0]) in ("finding", "comparison")} | {f for i in changed for f in line.naming(i)}  # The words of a difference stand in the evidence of its decision.
        for name, rows in [*self._hung.items()]:
            if any(x.id in asked for x, _ in rows):
                self._sheets.pop(name, None)
                self._hung[name] = [x for x in rows if x[0].id not in asked]
        for ident in sorted(asked):
            self._ask(line.findings.get(ident) or line.comparisons.get(ident))
        self._hung = defaultdict(list, {k: v for k, v in self._hung.items() if v})
        return self

    # Pages -------------------------------------------------------------------------------------------------------

    def language(self, file: File) -> int:
        view = self.maker.view(file[0])
        if view is None or file[1] not in view.entries:
            return len(self.languages) + 1
        return self.languages.get(view.entries[file[1]].language or self.project.languages[0], len(self.languages))

    def files(self, file: File) -> list[File]:
        """A page with its versions, the first language first."""
        return sorted(self.groups.get(file, {file}), key=lambda f: (self.language(f), f))

    def name(self, file: File) -> str:
        return "/".join(self.files(file)[0])

    def pages(self) -> list[str]:
        """Every page with statements by its name, whether something waits there or not. So a share of them stays the same while others judge."""
        found = {(s.partition(":")[2], where or path) for _, s, path, where in self.store.values("occurrence", "source", "path", "locator.path")}
        return sorted({self.name(f) for f in found if f[0] in self.maker.roles})

    def belongs(self, name: str, one: int, of: int) -> bool:
        """Whether a page is in this part of all pages. The parts do not move while others judge."""
        if of == 1:
            return True
        if self._order is None:
            self._order = {x: n for n, x in enumerate(self.pages())}
        return self._order[name] % of == one - 1

    def _about_two(self) -> dict[str, list[tuple[r.Record, Wait]]]:
        """Differences between two pages and between two sentences, by the page where they are asked. Also those that somebody answered, because the numbers must not depend on that."""
        if self._hung is None:
            self._hung = defaultdict(list)
            for x in (*self.line.findings.values(), *self.line.comparisons.values()):
                self._ask(x)
        return self._hung

    def _ask(self, x: r.Finding | r.Comparison | None) -> None:
        """Put one of them to its page, if it is asked at all."""
        if x is None or x.status == "closed":
            return
        places = self.line.places
        if x.kind == "finding":
            place = self.line.shown(x) if x.status not in ("awaiting_verification", "uncompared") else ""
            wait = Wait(x.id, "pair", "languages", place, finding=x)
        else:
            sides = [i for i in (x.other, x.governing) if i]
            if x.relation not in comparing.WORK or x.rule and x.governing and x.other and x.relation in comparing.PAIRED or any(i not in places for i in sides):
                return
            place, wait = sides[0], Wait(x.id, "pair", "pair", sides[0], comparisons=[x])
        if place in places:
            name = self.name(page_of(places[place]))
            self._hung[name].append((x, wait))
            self._sheets.pop(name, None)

    def sheet(self, name: str) -> Sheet:
        """Raises for a page that does not exist."""
        if name in self._sheets:
            return self._sheets[name]
        source, _, path = name.partition("/")
        files = self.files((source, path))
        if "/".join(files[0]) != name:
            raise InvalidInput(f"{name} is no page of the project")
        asked, texts, unread = [], {}, {}
        for file in files:
            view = self.maker.view(file[0])
            try:
                if view is None or (why := view.unread(file[1])):
                    raise InvalidInput(why if view else "its source was not captured")
                texts[file] = lines_of(view, file[1]) if file[1] in view.entries else []
                if file[1] not in view.entries:
                    unread[file] = "this file does not exist"
            except InvalidInput as error:
                texts[file], unread[file] = [], str(error)
            for item, claim in self.maker.near.on_page(*file):
                asked.append(Asked(f"Q{len(asked) + 1}", file, item.locator.start_line, claim.text, item, self.maker.revised(Wait(item.id, "", "", item.id))))
        if not asked and name not in self._about_two() and not any(f[1] in view.entries for f in files if (view := self.maker.view(f[0])) is not None):
            raise InvalidInput(f"{name} is no page of the project")
        found = Sheet(name, files, asked, [], texts, unread)
        for record, wait in sorted(self._about_two().get(name, ()), key=lambda x: x[0].id):
            self._hang(found, record, wait)
        for ident, (one, other) in sorted(self.compared.items()):
            if one in files and not self.line.unread(ident):
                self._add(found, Hung(ident, "page", judge_texts.QUESTIONS["page"], one, other, alone=True), one, None, "")
        found.parts = _parts(found)
        self._sheets[name] = found
        return found

    # Differences -------------------------------------------------------------------------------------------------

    def _add(self, sheet: Sheet, hung: Hung, file: File, line: int | None, text: str) -> None:
        sheet.asked.append(Asked(f"Q{len(sheet.asked) + 1}", file, line, text, None, digest([hung.wait, hung.told, text])[:16], [hung]))

    def _at(self, sheet: Sheet, file: File, line: int | None, text: str) -> list[Asked]:
        """The sentences that a passage consists of."""
        here = [q for q in sheet.asked if q.occurrence is not None and q.file == file]
        near = [q for q in here if line is not None and q.line is not None and q.line <= line <= (q.occurrence.locator.end_line or q.line)]
        found = [q for q in near if _covers(text, q.text)] or near
        if found or not text:
            return found
        exact = [q for q in here if squash(text) in squash(q.text) or len(q.text) > 12 and squash(q.text) in squash(text)]
        return exact if len(exact) < 6 else []

    def _hang(self, sheet: Sheet, record: r.Record, wait: Wait) -> None:
        if record.kind == "comparison":
            self._hang_comparison(sheet, record, wait)
            return
        decision = self.store.get(record.extra.get("shows") or next(iter(record.extra["members"])))
        found = next(iter(self.maker.points(decision, record.extra["members"].get(decision.id, ()))), None)
        page = page_of(self.store.get(r.split_ref(decision.occurrence)[0]))
        if found is None:
            other = self.compared.get(r.split_ref(decision.occurrence)[0], (page, None))[1]
            self._add(sheet, Hung(wait.id, "finding", record.actual or record.title, page, other, alone=True), page, None, "")
            return
        one, point = found
        selector = self.store.get(one.selector)
        other = (selector.source.partition(":")[2], selector.path)
        extra = point.kind == "added" or point.text == point.shown and point.line is None and bool(point.shown)
        lost = not extra and (not point.shown or re.search(r"\bmissing in the\b", point.told) is not None or point.kind == "page")
        mine = [] if lost else self._at(sheet, page, point.shown_line, point.shown)
        theirs = [] if extra else self._at(sheet, other, point.line, point.text)
        hung = Hung(wait.id, "finding", point.told, page, other, tuple(q.name for q in (*mine, *theirs)), other if extra else page if lost else None)
        shown = (mine or theirs)[:1]
        if not shown or point.kind == "page":
            hung.alone, hung.related = True, ()
            self._add(sheet, hung, other if lost else page, point.line if lost else point.shown_line, point.text if lost else point.shown or point.text)
            return
        if mine and theirs:
            hung.beside = theirs[0].name
        shown[0].hung.append(hung)

    def _hang_comparison(self, sheet: Sheet, record: r.Comparison, wait: Wait) -> None:
        places = [i for i in (record.other, record.governing) if i]
        here = {q.occurrence.id: q for q in sheet.asked if q.occurrence is not None}
        shown = here.get(places[0])
        page = page_of(self.store.get(places[0]))
        other, beside = None, ""
        if len(places) > 1 and places[1] != places[0]:
            item = self.store.get(places[1])
            other = page_of(item)
            beside = here[item.id].name if item.id in here else f"{'/'.join(other)}{f':{item.locator.line}' if item.locator.line else ''} “{squash(self.store.get(item.claim).text)[:SAID]}”"
        asks = {"missing": "missing", "extra": "missing", "order": "missing"}.get(record.relation, "")
        lacks = (record.page or "").removeprefix("source:").partition(" ")[::2] if asks and record.page else None
        told = f"{record.relation}: {'; '.join(comparing.told(comparing.row(self.store, record)))}".rstrip(": ") + (f". {'/'.join(lacks)} does not have it. Does it have to?" if lacks else "")
        hung = Hung(wait.id, "comparison", told, page, other, tuple(here[i].name for i in places if i in here), lacks or (page if asks else None), beside=beside, loose=not asks)
        if shown is None:
            hung.alone = True
            self._add(sheet, hung, page, None, self.store.get(self.store.get(places[0]).claim).text)
        else:
            shown.hung.append(hung)

    # What decides ------------------------------------------------------------------------------------------------

    def deciding(self) -> tuple[list[File], bool]:
        """The documents that decide, and whether they are small enough to stand in every package."""
        if self._decides is not None:
            return self._decides
        found, size = [], 0
        for name in sorted(self.maker.near.deciding):
            if self.maker.roles.get(name) in PASSED or (view := self.maker.view(name)) is None:
                continue
            old = {}
            for item in self.store.referrers(r.named_id("source", name), kind="occurrence", role="source"):
                path = item.locator.path or item.path
                old[path] = old.get(path, True) and item.state in ("archived", "draft", "removed")
            for path in sorted(view.entries):
                if old.get(path) or view.unread(path):
                    continue
                try:
                    size += sum(len(x) + 1 for _, x in lines_of(view, path))
                except InvalidInput:
                    continue
                found.append((name, path))
        self._decides = found, size <= TOGETHER
        return self._decides


    def mark(self) -> str:
        """The same as long as these documents have the same words."""
        if self._mark is None:
            self._mark = "D" + digest([["/".join(f), lines_of(self.maker.view(f[0]), f[1])] for f in self.deciding()[0]]).partition(":")[2][:12]
        return self._mark

    def left_out(self) -> list[str]:
        """Files beside the documents that decide which the project file leaves out. A reader who opens the folder sees them."""
        chosen = {s.id: s.exclude for s in self.project.sources if s.id in self.maker.near.deciding and s.role not in PASSED}
        return [f"{name}/{x.path}" for name in sorted(chosen) if (view := self.maker.view(name)) is not None for x in view.manifest.ignored if x.rule in chosen[name] or x.rule == "not included"]


def _cuts(rows: list[tuple[int, str]], asked: list[Asked], wanted: int, like: tuple[list[int], int] | None) -> tuple[list[int], tuple[list[int], int]]:
    """The first line of each part but the first, and which of how many headings these are."""
    heads: list[int] = []
    before: tuple[str, ...] | None = None
    last, load = 0, defaultdict(int)
    for q in asked:
        if q.line is None:
            continue
        under = q.occurrence.locator.heading
        if before is not None and under != before and q.line > last:
            heads.append(next((n for n, _ in rows if n > last), q.line))
        before, last = under, max(last, q.occurrence.locator.end_line or q.line)
        load[q.line] += EACH
    heads = sorted(set(heads)) or [n for n, _ in rows[1:]]
    if like is not None and like[1] == len(heads):
        return [heads[i] for i in like[0]], like
    at, done = {}, 0
    for n, x in rows:
        at[n] = done
        done += len(x) + 1 + load[n]
    chosen = sorted({min(range(len(heads)), key=lambda i: abs(at.get(heads[i], 0) - done * k / wanted)) for k in range(1, wanted)}) if heads else []
    return [heads[i] for i in chosen], (chosen, len(heads))


def _parts(sheet: Sheet) -> list[dict[File, tuple[int, int]]]:
    """A page that is too long for one package is cut at its headings, and its versions at the same ones."""
    size = sum(len(x) + 1 for rows in sheet.texts.values() for _, x in rows) + EACH * len(sheet.asked)
    wanted, cuts, like = -(-size // LONG), {}, None
    for file in sheet.files:
        cuts[file], like = _cuts(sheet.texts[file], [q for q in sheet.asked if q.file == file and q.occurrence is not None], wanted, like)
    count = max(len(x) for x in cuts.values()) + 1
    if wanted < 2 or count == 1:
        return [{}]
    end = 10**9
    return [{file: ((x[n - 1] if n else 1) if n <= len(x) else end, x[n] - 1 if n < len(x) else end) for file, x in cuts.items()} for n in range(count)]
