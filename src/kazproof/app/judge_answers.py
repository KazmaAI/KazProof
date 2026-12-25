"""Check the answers of the judge one by one, and store those that stand up to it. A wrong answer is refused with its reason, and the others are kept."""
from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
import re
from typing import Any

from ..assist import checks
from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput
from ..domain.people import person
from ..domain.wire import digest, plain, utc_text
from ..evidence import judged
from ..evidence.assess import Assessment, Assessor, decision_id
from ..evidence.links import PAIRED
from ..evidence.resolve import Hit, cut, quotes
from ..evidence.view import View
from ..extract.text import squash
from ..project import Project
from ..storage.store import Change, Store
from . import comparing, judge_across, judge_code, judge_package, judge_reading, judge_texts, nearby, suggesting
from .auditing import assessor, evaluated, inputs, keep as keep_finding, waiting
from .capture import current_view
from .findings import WRONG, beside, findings_for
from .following import left_out
from .judge_fields import told
from .judge_package import Package
from .judge_queue import ACROSS, BESIDE, OPEN, Maker, Wait, page_of, queue
from .judge_reading import Given
from .judge_sheets import Book, Sheet, displayed

OPERATION = "judge"
STATEMENT = ("supported", "contradicted", "partial", "conflict", "insufficient", "no_claim")
PAIR = ("same", "different", "unrelated", "insufficient")
VERDICTS = tuple(dict.fromkeys((*STATEMENT, *PAIR)))
MEANT = {"supported": "same", "contradicted": "different", "no_claim": "unrelated"}  # what a verdict about a sentence says about two of them
CHANGES = ("page", "other", "rule", "code", "none")
PROVEN = ("supported", "contradicted", "partial", "conflict", "different")
OWNERS = {"page": "docs", "other": "docs", "rule": "policy", "code": "product", "none": "unassigned"}
QUESTION = {"behavior": "behavior", "measurement": "measurement", "obligation": "obligation"}  # by the role of the source with the proof
LONGEST, NAMED, QUOTES, LOOKED = 4000, 120, 12, 100  # characters of a reason and of a name, quotations and files of one answer
KNOWN = ("id", "revision", "verdict", "reason", "proof", "change", "severity", "cause", "parts", "looked", "also")
PUNCTUATION = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u2011": "-"})


class Refusal(Exception):
    """Why this one answer is not stored."""


@dataclass(frozen=True)
class Proof:
    """Words that stand in the captured version of a file."""

    source: str
    path: str
    quote: str
    hit: Hit
    line: int | None  # none for a file without lines
    at: str
    several: bool  # the words stand there more than once, so the place is named by its line
    statement: str = ""  # the recorded statement whose words these are, if they were put together from a table

    @property
    def cited(self) -> str:
        return f"{self.source}/{self.path}{f':{self.line}' if self.line else f' {self.at}' if self.at else ''}: “{squash(self.quote)[:400]}”"


@dataclass
class Answer:
    wait: Wait
    verdict: str
    reason: str
    proofs: tuple[Proof, ...] = ()
    change: str = "none"
    severity: str = ""
    cause: str = ""
    parts: tuple[r.Part, ...] = ()
    looked: tuple[tuple[str, str], ...] = ()  # files that were read
    notes: list[str] = field(default_factory=list)
    versions: bool = False  # two versions of one page differ, and nothing decides which one is right
    lacks: tuple[str, ...] = ()  # pages that do not have the words
    beside: bool = False  # nothing decides it, and its other language lacks it or says something else, which is told at the difference
    across: Mapping[str, Any] = field(default_factory=dict)  # the other undecided statements that it contradicts


# Reading an answer ------------------------------------------------------------------------------------------------

def _text(row: Mapping[str, Any], name: str, longest: int = LONGEST) -> str:
    value = row.get(name)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise Refusal(f"{name} is no text")
    if len(value) > longest:
        raise Refusal(f"{name} has more than {longest} characters")
    if any("\ud800" <= c <= "\udfff" for c in value):
        raise Refusal(f"{name} holds half of a sign")
    return value.strip()


def _list(row: Mapping[str, Any], name: str, most: int) -> list[Any]:
    value = row.get(name)
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > most:
        raise Refusal(f"{name} is no list with at most {most} entries")
    return value


class Files:
    """Every captured file of the project, by any name that an agent can know it by. Of other sources than `sources` nothing is said, because the reasons of a refusal go to the judge."""

    def __init__(self, store: Store, project: Project, sources: Collection[str] | None = None):
        self.views: dict[str, View] = {s.id: v for s in project.sources if (sources is None or s.id in sources) and (v := current_view(store, r.named_id("source", s.id))) is not None}
        self.store = store
        self._composed: dict[tuple[str, str], dict[str, list[r.Occurrence]]] = {}
        self.roots = {s.id: s.root for s in project.sources if s.root is not None and not s.address}

    def _left_out(self, source: str, path: str, name: str) -> str:
        """The rule of the project that leaves this file out, by any of its names."""
        return next((rule for s, p in ((source, path), *((s, name) for s in self.views)) if p and s in self.views and (rule := left_out(self.views[s], p))), "")

    def composed(self, source: str, path: str, quote: str) -> list[r.Occurrence]:
        """Statements of this file with exactly these words. What a package shows of a table names the row and the column with the cell, and no file has that in one piece."""
        if (source, path) not in self._composed:
            known: dict[str, list[r.Occurrence]] = {}
            ident = r.named_id("source", source)
            for item in map(self.store.get, dict.fromkeys((*self.store.lookup("path", f"{ident} {path}", kind="occurrence"), *self.store.lookup("place", path, kind="occurrence")))):
                if item.source == ident and item.state != "removed" and item.status == "resolved" and item.method not in PAIRED and (item.locator.path or item.path) == path:
                    known.setdefault(squash(self.store.get(item.claim).text), []).append(item)
            self._composed[source, path] = known
        return self._composed[source, path].get(squash(quote), [])

    def find(self, name: str) -> tuple[str, str]:
        """The source and the path. `SOURCE/PATH` as in the package, or the file on the disk."""
        plain_name = name.replace("\\", "/").removeprefix("./")
        source, _, path = plain_name.partition("/")
        if source in self.views and path in self.views[source].entries:
            return source, path
        found = {(s, plain_name) for s, view in self.views.items() if plain_name in view.entries}
        for ident, root in self.roots.items():
            for base in (root, *root.parents):
                try:
                    inner = Path(base, name).relative_to(root).as_posix() if not Path(name).is_absolute() else Path(name).relative_to(root).as_posix()
                except ValueError:
                    continue
                if ident in self.views and inner in self.views[ident].entries:
                    found.add((ident, inner))
        if len(found) == 1:
            return found.pop()
        if found:
            raise Refusal(f"{name} is the name of several files: {', '.join(sorted(f'{s}/{p}' for s, p in found))}. Name one of them like this")
        if rule := self._left_out(source, path, plain_name):
            raise Refusal(f"{name} is left out by the project ({rule}), so it proves nothing here. Quote a file that the package shows")
        near = [f"{s}/{p}" for s, view in self.views.items() for p in view.entries if PurePosixPath(p).name.casefold() == PurePosixPath(plain_name).name.casefold()]
        raise Refusal(f"{name} is no captured file of the project" + (f". Did you mean {', '.join(near[:3])}" if near else ". Name it as SOURCE/PATH"))


def _instead(view: View, path: str, quote: str, line: int | None) -> str:
    """What stands there in place of the words, for somebody who copied them wrongly."""
    text, wanted = view.text(path), squash(quote)
    if wanted.translate(PUNCTUATION).casefold() in squash(text.text).translate(PUNCTUATION).casefold():
        return "There they stand with other quotation marks, dashes or capital letters. Copy them exactly"
    if line is not None and line <= text.line_count and (there := squash(text.line(line))):
        return f"In line {line} stands: “{there[:300]}”"
    words, shares = set(re.findall(r"\w+", wanted.casefold())), []
    for n in range(1, min(text.line_count, 20_000) + 1):
        there = set(re.findall(r"\w+", text.line(n).casefold()))
        shares.append((len(words & there) / max(1, len(words)), -len(there), -n))
    share, _, number = max(shares, default=(0, 0, 0))
    where = "" if view.transcript(path) is not None else f" in line {-number}"
    return f"The most similar words{where}: “{squash(text.line(-number))[:300]}”" if share >= 0.5 else "Nothing similar stands there"


def _closest(lines: list[int | None], line: int | None) -> int:
    """Which of several places is meant: the one in this line, or else the one closest to it."""
    return min(range(len(lines)), key=lambda n: (abs((lines[n] or 0) - line), n)) if line is not None else 0


def shown(files: Files, row: Any, *, loose: bool = False) -> tuple[Proof, list[str]]:
    """The place of a quotation. Only spaces and line breaks can differ from the file, and that is told. With `loose`, words that stand there several times are taken without the right line as well."""
    if not isinstance(row, Mapping) or not {"file", "quote"} <= row.keys():
        raise Refusal('a proof is an object with "file", "line" and "quote"')
    name, quote, line = _text(row, "file"), _text(row, "quote"), row.get("line")
    if line is not None and (type(line) is not int or line < 1):
        raise Refusal("line is no line number")
    if not re.search(r"\w", quote):
        raise Refusal(f"the proof from {name} quotes no words")
    source, path = files.find(name)
    view = files.views[source]
    if why := view.unread(path):
        raise Refusal(f"{source}/{path} could not be read, so nothing in it is a proof: {why}")
    try:
        text, whole = view.text(path), view.transcript(path) is not None
        every = quotes(view, path, quote)
        hits = [h for h in every if not cut(text.text, h.start, h.end)]
        if not hits and (made := files.composed(source, path, quote)):
            place = made[_closest([x.locator.line for x in made], line)]
            several = _several(quote, source, path, len(made), place.locator.line) if len(made) > 1 and place.locator.line != line else ""
            if several and not loose:
                raise Refusal(f"“{quote[:200]}” stands {len(made)} times in {source}/{path}. " + ("Name the line" if made[0].locator.line else "Quote more words"))
            at = place.locator
            return Proof(source, path, quote, Hit(0, 0, quote, ""), at.line, at.inside, False, place.id), [several] if several else []
        if not hits and (seen := displayed(view, path, quote)):
            at_ = seen[_closest(seen, line)]
            several = _several(quote, source, path, len(seen), at_) if len(seen) > 1 and line not in seen else ""
            if several and not loose:
                raise Refusal(f"“{quote[:200]}” stands {len(seen)} times in {source}/{path}, in the lines {', '.join(map(str, seen[:10]))}. Name the line")
            return Proof(source, path, quote, Hit(text.starts[at_ - 1], text.ends[at_ - 1], quote, ""), at_, f":{at_}", True), [several] if several else []
        if not hits:
            raise Refusal(f"“{quote[:200]}” is only a part of a longer word or number in {source}/{path}. Quote the whole of it" if every else f"“{quote[:200]}” does not stand in {source}/{path}. {_instead(view, path, quote, line)}")
    except InvalidInput as error:
        raise Refusal(f"{source}/{path} cannot be read: {error}") from None
    notes, lines = [], [(text.line_of(h.start), text.line_of(max(h.start, h.end - 1))) for h in hits]
    if whole:
        line = None  # Its lines are only ours.
    chosen = [n for n, (a, b) in enumerate(lines) if line is not None and a <= line <= b]
    if not chosen and len(hits) > 1 and loose:
        chosen = [_closest([a for a, _ in lines], line)]
        notes.append(_several(quote, source, path, len(hits), None if whole else lines[chosen[0]][0]))
    if not chosen and len(hits) > 1:
        raise Refusal(f"“{quote[:200]}” stands {len(hits)} times in {source}/{path}" + (f", in the lines {', '.join(str(a) for a, _ in lines[:10])}" if not whole else "") + (f", and not in line {line}. Name the line" if not whole and line else ". Name the line" if not whole else ". Quote more words"))
    at = chosen[0] if chosen else 0
    if line is not None and not chosen:
        notes.append(f"“{quote[:80]}” stands in line {lines[at][0]} of {source}/{path} and not in line {line}. The right line is stored")
    hit = hits[at]
    if (there := text.text[hit.start:hit.end]) != quote and squash(there) == squash(quote):
        notes.append(f"“{quote[:80]}” has other spaces or line breaks in {source}/{path}. The words are the same")
    where = view.locate(path, hit.start, hit.end)
    return Proof(source, path, quote, hit, where.line, where.inside, len(every) > 1), notes


def _several(quote: str, source: str, path: str, times: int, line: int | None) -> str:
    return f"“{quote[:80]}” stands {times} times in {source}/{path}. " + (f"Line {line} is stored" if line else "The first place is stored")


def _verdict(wait: Wait, row: Mapping[str, Any]) -> str:
    said = _text(row, "verdict", 40).casefold()
    if said not in VERDICTS:
        raise Refusal(f"verdict expects one of {', '.join(VERDICTS)}, not {told(row.get('verdict'))}")
    if wait.asks in ("statement", "unlinked", "unclassified"):
        if said not in STATEMENT:
            raise Refusal(f"this item asks whether one sentence is right, so {said} is no answer. Use one of {', '.join(STATEMENT)}")
        return said
    said = MEANT.get(said, said)
    if said not in PAIR:
        raise Refusal(f"this item asks about two texts. Use one of {', '.join(PAIR)}")
    return said


def _parts(row: Mapping[str, Any]) -> tuple[r.Part, ...]:
    result = []
    for one in _list(row, "parts", 20):
        one = {"subject": one} if isinstance(one, str) else one
        if not isinstance(one, Mapping):
            raise Refusal('a part is an object with "subject", "verdict" and "reason"')
        subject, verdict = _text(one, "subject") or _text(one, "text"), _text(one, "verdict", 40).casefold() or "undecided"
        verdict = {"undecided": "insufficient", "not shown": "insufficient"}.get(verdict, verdict)
        if not subject or verdict not in STATEMENT:
            raise Refusal("a part names its words in subject, and its verdict is one of supported, contradicted, undecided and no_claim. The part that is shown needs no entry")
        result.append(r.Part(subject=subject, verdict=verdict, reason=_text(one, "reason") or "No reason was given."))
    return tuple(result)


def _own(store: Store, wait: Wait, proof: Proof) -> bool:
    """Whether a quotation is only the sentence itself."""
    place = store.get(wait.occurrence)
    at = place.locator
    if (place.source, at.path or place.path) != (r.named_id("source", proof.source), proof.path) or place.method in PAIRED or at.start_line is None:
        return False
    return squash(proof.quote) in squash(store.get(place.claim).text) or squash(store.get(place.claim).text) in squash(proof.quote) and proof.line in (None, at.start_line)


def understood(store: Store, maker: Maker, files: Files, wait: Wait, row: Mapping[str, Any], given: Given | None = None) -> Answer:
    """The answer, if everything in it can be checked and stands."""
    if strange := next((k for k in row if k not in KNOWN), None):
        raise Refusal(f"there is no field {ascii(strange)[1:-1][:40]}. The fields are {', '.join(KNOWN)}")
    if _text(row, "revision", 80) != maker.revised(wait):
        raise Refusal("the sentence or the lines beside it are not those of the package. Take the item again")
    verdict, reason = _verdict(wait, row), _text(row, "reason")
    if not reason:
        raise Refusal("a verdict needs a reason")
    answer = Answer(wait, verdict, reason, cause=_text(row, "cause", 300), versions=given is not None and given.versions, lacks=given.lacks if given is not None else (), beside=given is not None and given.beside, notes=list(given.notes) if given is not None else [])
    for one in _list(row, "proof", QUOTES):
        proof, notes = shown(files, one, loose=given is not None)
        answer.proofs = (*answer.proofs, *([proof] if proof not in answer.proofs else []))
        answer.notes += notes
    for one in _list(row, "looked", LOOKED):
        if not isinstance(one, str):
            raise Refusal("looked is a list with names of files")
        try:
            answer.looked = tuple(dict.fromkeys((*answer.looked, files.find(one))))
        except Refusal as error:
            answer.notes.append(f"looked: {error}")
    if verdict != "insufficient":
        answer.looked = ()  # Only an answer that found nothing rests on them. A name in another one could tell of a document that somebody may not know.
    if verdict in PROVEN and not answer.proofs:
        raise Refusal(f"{verdict} needs a proof: the exact words that show it, with their file and line")
    if verdict in STATEMENT and verdict != "insufficient" and not answer.versions and answer.proofs and all(_own(store, wait, p) for p in answer.proofs):
        if verdict != "no_claim":
            raise Refusal("the sentence itself is no proof of itself. Quote what shows it")
    if answer.versions:
        others = tuple(p for p in answer.proofs if not _own(store, wait, p))
        if not others and not answer.lacks:
            raise Refusal("different needs the words of the other side as well")
        answer.proofs = others or answer.proofs
    elif verdict == "conflict" and len({(p.source, p.path, p.line, p.at, p.quote) for p in answer.proofs}) < 2:
        raise Refusal("a conflict needs two proofs, one from each side")
    if verdict == "insufficient" and not answer.looked:
        raise Refusal("insufficient needs the files that you read, in looked, as SOURCE/PATH. The verdict waits again when one of them changes")
    if verdict == "partial" and not (parts := _parts(row)):
        raise Refusal("partial needs its parts: the words that are not shown, each with subject, verdict and reason")
    answer.parts = _parts(row)
    wrong = verdict in ("contradicted", "conflict", "different")
    answer.change = _text(row, "change") or "none"
    if given is None and wait.finding is not None and verdict == "different":  # A passage that one page does not have is added there, whatever else was said.
        one, other, _ = maker._between(wait)
        if not one["text"]:
            answer.lacks, answer.change = (one["file"],), "page"
        elif other and not other["text"] and answer.change == "none":
            answer.lacks, answer.change = (other["file"],), "other"
    if answer.change not in CHANGES:
        raise Refusal(f"change expects one of {', '.join(CHANGES)}, not {told(answer.change)}")
    if not wrong and answer.change != "none":
        raise Refusal(f"nothing has to change if the verdict is {verdict}. Use none")
    if verdict == "contradicted" and answer.change == "none" and given is None:  # In an answer about a page, the proof is worth more than this word.
        raise Refusal("something is wrong, so say in change what has to change: page, rule or code")
    if answer.change == "other" and verdict == "contradicted" and given is None:
        raise Refusal("contradicted says that this sentence is wrong, so its page, the rule or the code has to change. If only the other page is wrong, this sentence is supported")
    severity = _text(row, "severity")
    answer.severity = next((s for s in r.SEVERITIES if s.casefold() == severity.casefold()), "")
    if wrong and not answer.severity:
        raise Refusal(f"something is wrong, so severity expects one of {', '.join(r.SEVERITIES)}" + (f", not {told(severity)}" if severity else ""))
    if not wrong:
        answer.severity = ""
    deciding = maker.near.deciding
    if verdict in ("supported", "contradicted") and not any(p.source in deciding for p in answer.proofs):
        answer.notes.append("no proof comes from a source that decides, only from pages")
    if verdict == "supported" and (note := checks.differing(store.get(store.get(wait.occurrence).claim), [p.quote for p in answer.proofs], maker.project.languages)):
        answer.notes.append(note)
    return answer


# Storing ----------------------------------------------------------------------------------------------------------

def refused(store: Store, found: Iterable[Wait]) -> list[dict[str, str]]:
    """Answers that were refused and that nobody has corrected since."""
    waits = {w.id for w in found}
    told: dict[str, dict[str, str]] = {}
    for run in store.runs(OPERATION):
        for x in (run.stats or {}).get("items", ()):
            told.pop(x["id"], None)
            if x["state"] == "refused":
                told[x["id"]] = {"id": x["id"], "reason": x["reason"], "agent": run.stats["agent"]}
    return [x for i, x in told.items() if i in waits]


def _fits(store: Store, project: Project, moment: str) -> None:
    """The answers are about what the last check saw. Evidence that a person named meanwhile is no obstacle, because each statement is looked at anew."""
    now, basis = inputs(store, project, moment), evaluated(store) or {}
    if changed := sorted(k for k in now if k != "statements" and now[k] != basis.get(k, True if k == "judge" else None)):
        raise Conflict(f"{', '.join(changed)} changed since the last check, run kazproof watch first and record the same file again. Items that did not change are taken then")


def _names(row: Any, seen: Mapping[str, str]) -> list[tuple[str, str]]:
    """The items that an answer is for, with their revisions."""
    if not isinstance(row, Mapping):
        raise Refusal(row if isinstance(row, str) else "an answer is an object")
    ident = _text(row, "id", 300)
    if not ident:
        raise Refusal("an answer names its id")
    names = [(ident, _text(row, "revision", 80))]
    for one in _list(row, "also", 200):
        if isinstance(one, Mapping):
            names.append((_text(one, "id", 300), _text(one, "revision", 80)))
        elif isinstance(one, str):
            other, _, revision = one.partition("@")
            names.append((other, revision))
        else:
            raise Refusal("also is a list with ids")
    return names


def keep(store: Store, project: Project, rows: list[Any], agent: str, *, package: Package | judge_across.Together | None = None, joined: bool = False, book: Book | None = None) -> list[dict[str, Any]]:
    """Every answer with what became of it. Nothing is stored of an answer that does not stand. `package` is what the judge saw, if that was not all of a page. `joined` if the caller stores it together with something else. `book` are the pages of a caller that comes again and again, so that nobody has to read them anew."""
    agent = " ".join(agent.split())
    if not person(agent) or len(agent) > NAMED:
        raise InvalidInput(f"--agent expects a name with at most {NAMED} characters")
    moment = (evaluated(store) or {}).get("moment")
    if moment is None:
        raise Conflict("nothing was evaluated yet, run kazproof audit first")
    _fits(store, project, moment)
    run = store.start_run(OPERATION, digest([plain(rows), agent, store.last_event()[0]]), owner=agent)
    try:
        with nullcontext() if joined else store.together():
            taker = _Taker(store, project, agent, moment, package, book)
            told = taker.take(rows)
    except BaseException:
        run.finish("failed", {"agent": agent, "items": []})
        raise
    run.finish("completed", {"agent": agent, "moment": moment, "items": [{k: x[k] for k in ("id", "state", "verdict", "reason")} for x in told if x["state"] not in ("missing", "open")], **({"opened": taker.opened} if taker.opened else {})})
    return told


class _Taker:
    """Takes the answers of one call one by one."""

    def __init__(self, store: Store, project: Project, agent: str, moment: str, package: Package | judge_across.Together | None, book: Book | None = None):
        self.store, self.project, self.agent, self.moment, self.package = store, project, agent, moment, package
        self.waits, self.every = {w.id: w for w in queue(store)}, {w.id: w for w in queue(store, judged_too=True)}
        self.kept = book.look() if book is not None else None
        self.maker, self.files = self.kept.maker if self.kept is not None else Maker(store, project, assessor(store, project, moment)), Files(store, project, package.sources if package is not None else None)
        self.good: dict[str, Answer] = {}
        self.said: dict[str, str] = {}
        self.lost: set[str] = set()  # answers that were refused
        self.told: list[dict[str, Any]] = []
        self.book: Book | None = None
        self.opened: list[dict[str, Any]] = []  # second rounds that somebody asked for
        self.title = ""  # of the page to which the numbers belong

    def take(self, rows: list[Any]) -> list[dict[str, Any]]:
        for number, row in enumerate(rows, 1):
            if judge_across.is_across(row):
                self._across(row)
            elif judge_reading.is_page(row):
                self._page(row)
            else:
                self._single(number, row)
        if self.good:
            Writer(self.store, self.project, self.moment, self.agent).write(list(self.good.values()))
            if self.book is not None:
                self._follow()
        return self.told

    def _across(self, row: Mapping[str, Any]) -> None:
        """Which undecided statements contradict each other. All others of the package are settled with it."""
        seen, name = self.package if isinstance(self.package, judge_across.Together) else None, row["package"]
        package = judge_across.build(self.store, sources=seen.sources if seen else None, guarded=seen.guarded if seen else False)
        if (package is None or package.name != name) and judge_across.known(self.store, name):
            self.told.append(_told(ACROSS, "unchanged", "", ""))
            return
        try:
            conflicts, refused_ = judge_across.read(row, package)
        except InvalidInput as error:
            self.told.append(_told(ACROSS, "refused", "", str(error)))
            return
        named = package.numbered()
        apart = {o.id for x in conflicts for o in x.places}
        again = {named[x].id for x, _ in refused_ if x in named} | ({o.id for o in package.shown} if any(x.startswith(judge_across.EVERY) for x, _ in refused_) else set())  # Nothing is settled that a refused entry may have been about.
        rest = [o.id for o in package.shown if o.id in package.asked - apart - again]
        Writer(self.store, self.project, self.moment, self.agent).across(package, conflicts, rest, self.every)
        if rest:
            self.told.append(_told(ACROSS, "stored", "", f"{len(rest)} compared with {len(package.shown) - 1} others, and nothing speaks against them"))
        self.told += [_told(o.id, "stored", "conflict", "", x.notes, name=q, page=ACROSS) for x in conflicts for q, o in zip(x.named, x.places)]
        self.told += [_told(ACROSS, "refused", "", why, name=q, page=ACROSS) for q, why in refused_]

    def _single(self, number: int, row: Any) -> None:
        try:
            names = _names(row, self.said)
        except Refusal as why:
            self.told.append(_told(f"answer {number}", "refused", "", str(why)))
            return
        for n, (ident, revision) in enumerate(names):
            mine = {k: v for k, v in row.items() if k != "also"} | {"id": ident, "revision": revision}
            try:
                if n and not revision:
                    if ident not in self.every:
                        raise Refusal(_unknown(self.store, ident))
                    mine["revision"] = self.maker.revised(self.every[ident])
                self._one(ident, mine)
            except Refusal as why:
                self._refuse(ident, str(mine.get("verdict") or "")[:40], str(why))

    def _refuse(self, ident: str, verdict: str, why: str, name: str = "") -> None:
        self.lost.add(ident)
        self.told.append(_told(ident, "refused", verdict, why, name=name, page=self.title))

    def _page(self, row: Mapping[str, Any]) -> None:
        """An answer about a page. It is taken apart, and each piece is checked like an answer of its own."""
        self.book = self.book or self.kept or Book(self.store, self.project, self.maker)
        package, self.title = self.package, str(row["package"]).rpartition("@")[0]
        try:
            sheet, part = judge_reading.opened(self.book, row["package"])  # Also if the page was handed out by this process, because the files can have changed since.
            writer = judge_package.Writer(self.book, self.waits.values())
            programs = writer.programs()
            if package is None:
                package = self._shown(writer, sheet, part, row)
                seen = None
                ask = programs  # Whoever has seen a file does not get it again, so this ends.
            else:
                seen = package.hung
                ask = judge_code.Programs(self.maker, [s for s in programs.sources if package.sources is None or s in package.sources]) if package.can_ask else None
            read = judge_reading.Reader(self.store, self.book, self.waits.values(), self.every.values(), self.agent).read(row, looked=package.look, hung=seen, programs=ask)
        except InvalidInput as error:
            self.told.append(_told(str(row["package"])[:300], "refused", "", str(error)))
            return
        for name, why in read.refused:
            q = package.sheet.by_name().get(name)
            self._refuse(q.occurrence.id if q is not None and q.occurrence is not None else name, "", why, name)
        for g in read.given:
            if g.needs and self.lost & set(g.needs):
                continue  # The answer about the sentence has to be corrected first, and then this one is taken with it.
            known = g.ident in self.every
            try:
                self._one(g.ident, {**g.row, "id": g.ident, "revision": self.maker.revised(self.every[g.ident]) if known else ""}, g)
            except Refusal as why:
                self._refuse(g.ident, str(g.row.get("verdict") or "")[:40], str(why), g.name)
        if read.again:
            names = [package.sheet.by_name()[n] for n in read.again]
            self.opened.append({"package": row["package"], "shown": ["/".join(f) for f in package.look], "files": ["/".join(f) for f in read.files]})
            self.told += [{**_told(q.occurrence.id if q.occurrence is not None else q.hung[0].wait, "open", "", "", name=q.name, page=self.title), "look": self.opened[-1]["files"]} for q in names]
        open_ = [q for q in package.asked if q.name in read.missing] if self.package is not None else [package.sheet.by_name()[n] for n in read.missing]
        self.told += [_told(q.occurrence.id if q.occurrence is not None else q.hung[0].wait, "missing", "", "", name=q.name, page=self.title) for q in open_]

    def _shown(self, writer: judge_package.Writer, sheet: Sheet, part: int, row: Mapping[str, Any]) -> Package:
        """What stood in the package that somebody took with `judge next`. It is only made again if an answer rests on it."""
        name = row["package"]
        if not row.get("undecided"):
            return Package(sheet, part, name)
        if first := next((x for run in reversed(list(self.store.runs(OPERATION))) for x in (run.stats or {}).get("opened", ()) if x["package"] == name), None):
            return Package(sheet, part, name, before=[tuple(f.split("/", 1)) for f in (*first["shown"], *first["files"])])
        if writer.programs().sources:
            return writer.write(sheet, part)
        return Package(sheet, part, name, whole=[f for f in self.book.deciding()[0] if f not in sheet.files], pages=[f for f in sheet.files if f not in sheet.unread])

    def _one(self, ident: str, row: dict[str, Any], given: Given | None = None) -> None:
        mark, name = digest(plain(row)), given.name if given else ""
        if ident in self.said:
            if self.said[ident] != mark:
                raise Refusal("this file has two different answers for it. The first one counts")
            return
        if ident not in self.every:
            raise Refusal(_unknown(self.store, ident))
        answer = understood(self.store, self.maker, self.files, self.every[ident], row, given)
        self.said[ident] = mark
        if ident not in self.waits:
            if _same(self.store, self.every[ident], answer):
                self.told.append(_told(ident, "unchanged", answer.verdict, "", answer.notes, name, self.title))
                return
            _first(self.store, self.every[ident], self.agent)
        self.good[ident] = answer
        self.told.append(_told(ident, "stored", answer.verdict, "", answer.notes, name, self.title))

    def _follow(self) -> None:
        """Two pages of which every sentence and every difference was answered say the same, or they do not. Nobody is asked for that."""
        store = self.store
        done = {self.book.name(page_of(store.get(a.wait.occurrence))) for a in self.good.values()}
        left = [w for w in queue(store) if w.asks == "page" and (pages := self.book.compared.get(w.occurrence)) and self.book.name(pages[0]) in done and not any((v := self.maker.view(s)) is None or v.unread(p) for s, p in pages)]
        if left:
            Writer(store, self.project, self.moment, self.agent).follow([(w, self.book.sheet(self.book.name(self.book.compared[w.occurrence][0]))) for w in left])


def _told(ident: str, state: str, verdict: str, reason: str, notes: Iterable[str] = (), name: str = "", page: str = "") -> dict[str, Any]:
    return {**({"q": name, "page": page} if name else {}), "id": ident, "state": state, "verdict": verdict, "reason": reason, "notes": list(notes)}


def _unknown(store: Store, ident: str) -> str:
    """Why an item is not one that waits for the judge."""
    try:
        record = store.find(ident)
    except InvalidInput:
        record = None
    if record is None:
        return "no item has this id. Copy it from the package"
    if record.kind == "occurrence" and any(d.basis == "reviewed" for d in store.referrers(record.id, kind="decision", role="occurrence")):
        return "a person decided this, and the judge never replaces that"
    if getattr(record, "status", "") in ("accepted", "dismissed", "triaged", "deferred"):
        return "a person answered this, and the judge never replaces that"
    return "this does not wait for the judge any more, because the documents changed or a person took it"


def _mine(store: Store, wait: Wait) -> tuple[str, str, str]:
    """Who judged this already, how, and with which reason."""
    if wait.finding is not None:
        mark = wait.finding.extra.get(judged.MARKED) or {}
        return mark.get("by", ""), mark.get("verdict", ""), mark.get("reason", "")
    if alone := next((c for c in wait.comparisons if c.id == wait.id), None):
        return alone.actor or "", (alone.reason.partition(": ")[0]), alone.reason.partition(": ")[2]
    first = next((d for d in wait.decisions if d.basis == judged.BASIS), None)
    if first is None:
        return "", "", ""
    return first.actor, MEANT.get(first.verdict, first.verdict) if wait.asks == "page" else first.verdict, first.reason


def _same(store: Store, wait: Wait, answer: Answer) -> bool:
    _, verdict, reason = _mine(store, wait)
    return (verdict, reason) == (answer.verdict, answer.reason)


def _first(store: Store, wait: Wait, agent: str) -> None:
    """The same agent can correct itself. Between two judges a person decides."""
    by, verdict, _ = _mine(store, wait)
    if not by:
        raise Refusal("nobody asks that now. It follows from the answers about the sentences of the page")
    if person(by) != person(agent):
        raise Refusal(f"{by} judged it already: {verdict}. A person decides between two judges, with kazproof review decide")


class Writer:
    """Everything that follows from the answers of one call, in one change."""

    def __init__(self, store: Store, project: Project, moment: str, agent: str):
        self.store, self.project, self.moment, self.agent = store, project, moment, agent
        self.now = utc_text(store.clock())
        self.packets, self.suggested = waiting(store), suggesting.current(store)
        self.named: dict[int, list[str]] = {}  # evidence of answers about a difference
        self.pages: set[str] = set()  # answers about whole pages of which a difference was judged

    def write(self, answers: list[Answer]) -> None:
        store = self.store
        before = assessor(store, self.project, self.moment)
        plans: list[tuple[Answer, str, str]] = []  # with the place and the question of each verdict
        for a in answers:
            plans += [(a, place, question) for place, question in self._verdicts(a)]
        alarms = {(place, q): self._alarm(before, place, q) for _, place, q in plans}
        with store.change(OPERATION, actor=self.agent, reason=f"{len(answers)} judged by {self.agent}") as change:
            named = {}
            for a, place, question in plans:
                named[id(a), place, question] = self._evidence(change, a, place, question)
            for a in answers:
                if a.wait.finding is not None:
                    self.named[id(a)] = self._evidence(change, a, a.wait.occurrence, store.get(a.wait.finding.decisions[0]).question, mark=True)
            worker = assessor(store, self.project, self.moment)  # Reads the evidence that was just named.
            for a, place, question in plans:
                self._decide(change, worker, a, place, question, named[id(a), place, question], alarms[place, question])
            for a in answers:
                if a.wait.finding is not None:
                    self._difference(change, worker, a)
                self._pairs(change, a)
            for ident in sorted(self.pages):
                self._page(change, worker, ident)

    def across(self, package: judge_across.Together, conflicts: list[judge_across.Conflict], rest: list[str], every: Mapping[str, Wait]) -> None:
        """Each statement of a contradiction shows the others, for a person, because nobody can say from a rule which one is right."""
        store, answers = self.store, []
        by: dict[str, list[judge_across.Conflict]] = {}
        same: dict[str, str] = {}  # sentences that say the same as one of these on the page in another language
        for x in conflicts:
            sides = judge_across.sides(store, x.places, self.project.languages)
            same |= {i: lead for lead, beside_ in sides.items() for i in beside_}
            for lead in sides:
                by.setdefault(lead, []).append(replace(x, places=tuple(o for o in x.places if o.id not in sides[lead])))
        same = {i: lead for i, lead in same.items() if i not in by}
        for ident, found in by.items():
            wait = every[ident]
            mine = [d for d in wait.decisions if d.basis == judged.BASIS and d.verdict in (*OPEN, "conflict")]
            old = next((d for d in mine if d.verdict == "conflict"), None)
            others = list(dict.fromkeys([*(((old.extra or {}).get(ACROSS) or {}).get("with", ()) if old else ()), *(o.id for x in found for o in x.places if o.id != ident)]))
            others = [i for i in others if (o := store.find(i)) is not None and o.state != "removed"]
            severity = min((x.severity for x in found), key=r.SEVERITIES.index)
            proofs = tuple(Proof((page := page_of(o))[0], page[1], text, Hit(0, 0, text, ""), o.locator.line, o.locator.inside, False, i) for i in others for o in [store.get(i)] for text in [store.get(o.claim).text])
            answers.append(Answer(replace(wait, decisions=mine), "conflict", " ".join(dict.fromkeys([*([old.reason] if old else []), *(x.reason for x in found)]))[:4000], proofs, severity=severity, cause=found[0].cause, notes=[f"The page in the other language says the same at {_place(store, i)}" for i, lead in same.items() if lead == ident], across={"with": others, "package": package.name}))
        with store.change(OPERATION, actor=self.agent, reason=f"{len(package.shown)} undecided statements compared by {self.agent}") as change:
            plans = [(a, place, question) for a in answers for place, question in self._verdicts(a)]
            named = [self._evidence(change, a, place, question) for a, place, question in plans]
            worker = assessor(store, self.project, self.moment)
            for (a, place, question), selectors in zip(plans, named):
                self._decide(change, worker, a, place, question, selectors, False)
            told = f"Compared with {len(package.shown) - 1} other statements that nothing decides. None speaks against it"
            for ident in (*rest, *same):
                for d in every[ident].decisions if ident in every else ():
                    if d.basis == judged.BASIS and d.verdict in OPEN:
                        extra, note = plain(d.extra), f"It is part of the contradiction at {_place(store, same[ident])}" if ident in same else told
                        change.put(replace(d, rev=d.rev + 1, extra={**extra, "notes": [*extra.get("notes", ()), note], ACROSS: {"with": [same[ident]] if ident in same else [], "package": package.name, "by": self.agent, "at": self.now}}))

    # Which statements an answer is about -------------------------------------------------------------------------

    def _verdicts(self, a: Answer) -> list[tuple[str, str]]:
        wait = a.wait
        if wait.finding is not None or a.verdict in ("same", "unrelated", "insufficient") and wait.asks in ("pair", "missing", "figure"):
            return []
        if wait.asks in ("missing", "figure") or wait.asks == "pair" and a.change == "none":
            return []
        questions = [d.question for d in wait.decisions] or list(dict.fromkeys(c.question for c in wait.comparisons))
        if wait.asks == "pair":  # Two pages that no document governs. The one that has to change is the wrong one.
            pair = wait.comparisons[0]
            return [(pair.governing if a.change == "other" else wait.occurrence, "publication" if pair.question == "translation" else pair.question)]
        if not questions:
            roles = [s.role for name in (*(p.source for p in a.proofs), *(x for x, _ in a.looked)) for s in self.project.sources if s.id == name]
            questions = [next((QUESTION[x] for x in roles if x in QUESTION), "behavior")]
        return [(wait.occurrence, q) for q in questions]

    def _alarm(self, worker: Assessor, place: str, question: str) -> bool:
        """Whether only rules say now that the statement is wrong, or the judge itself. Then it never was, if the judge says so."""
        prior = self.store.find(decision_id(place, question))
        if prior is None or prior.basis not in ("verified", judged.BASIS) or prior.verdict not in WRONG:
            return False
        return any(x.question == question and x.state == "fresh" for x in worker.assess(place))

    # Evidence -----------------------------------------------------------------------------------------------------

    def _evidence(self, change: Change, a: Answer, place: str, question: str, *, mark: bool = False) -> list[str]:
        """The named places as evidence for this one place of the statement, and not for its copies elsewhere. Rules never decide with it."""
        store, claim = self.store, r.split_ref(self.store.get(place).claim)[0]
        selectors = []
        for p in a.proofs:
            source = r.named_id("source", p.source)
            common = dict(rev=1, project=store.project, source=source, path=p.path)
            if p.statement:
                selectors.append(r.Selector(id=r.make_id("selector", "statement", p.statement), form="statement", statement=p.statement, **common))
            elif not p.several:
                selectors.append(r.Selector(id=r.make_id("selector", judged.METHOD, source, p.path, squash(p.quote)), form="quote", quote=p.quote, **common))
            elif p.line is not None:
                text = current_view(store, source).text(p.path)
                last = text.line_of(max(p.hit.start, p.hit.end - 1))
                selectors.append(r.Selector(id=r.make_id("selector", judged.METHOD, source, p.path, [p.line, last], digest(text.lines(p.line, last))), form="lines", lines=(p.line, last), **common))
            else:
                view = current_view(store, source)
                selectors.append(r.Selector(id=r.make_id("selector", judged.METHOD, source, p.path, squash(p.quote), p.at), form="quote", quote=p.quote, at=view.document(p.path).where(p.hit.start, p.hit.end), **common))
        if a.verdict == "insufficient":  # Another version of what was read can hold the answer.
            selectors += [r.Selector(id=r.make_id("selector", judged.METHOD, r.named_id("source", s), path, "file"), rev=1, project=store.project, source=r.named_id("source", s), path=path, form="file") for s, path in a.looked]
        if (a.versions or a.across) and not mark:  # The sentence itself is the one side. A page that lacks it is the other one, as a whole.
            own = store.get(place)
            selectors.append(r.Selector(id=r.make_id("selector", "statement", place), rev=1, project=store.project, source=own.source, path=own.locator.path or own.path, form="statement", statement=place))
            for source, _, path in (x.partition("/") for x in a.lacks):
                source = r.named_id("source", source)
                selectors.append(r.Selector(id=r.make_id("selector", judged.METHOD, source, path, "file"), rev=1, project=store.project, source=source, path=path, form="file"))
        wanted = {}
        for selector in selectors:
            if store.find(selector.id) is None:
                change.save(selector)
            binding = r.Binding(id=r.make_id("binding", claim, selector.id, question, place), rev=1, project=store.project, claim=claim, selector=selector.id, question=question, role="context", method=judged.METHOD, place=place)
            wanted[binding.id] = binding
            change.save(binding)
        if not mark:
            for old in store.referrers(claim, kind="binding"):
                if old.method == judged.METHOD and old.place == place and old.question == question and old.id not in wanted and old.role != "none":
                    change.save(replace(old, role="none"))
        return list(dict.fromkeys(s.id for s in selectors))

    # Decisions ----------------------------------------------------------------------------------------------------

    def _decide(self, change: Change, worker: Assessor, a: Answer, place: str, question: str, selectors: list[str], alarm: bool) -> None:
        store, item = self.store, worker.about(place, question)
        prior = store.find(decision_id(place, question))
        verdict = {"same": "supported", "different": "contradicted", "unrelated": "no_claim"}.get(a.verdict, a.verdict)
        own = [e.ref for e in item.records if e.kind == "evidence" and e.selector in selectors]
        if item.occurrence.method in PAIRED:
            own = [*own, *(e.ref for e in item.records if e.kind == "evidence" and e.ref not in own)]
        if prior is not None and prior.basis != judged.BASIS:
            before = {"says": prior.verdict if prior.method != "unjudged" else "undecided", "by": judged.who(prior)}  # Its words stay in the history, where they are hidden together with what they quote.
        elif prior is not None:
            before = plain((prior.extra or {}).get("rules"))
        else:
            before = {"says": a.wait.comparisons[0].relation if a.wait.comparisons else "nothing", "by": judged.RULES}
        page = item.occurrence.source
        owner = OWNERS[a.change] if a.change != "page" or store.get(page).role != "translation" else "translation"
        extra = {"rules": before, "change": a.change, "looked": [f"{s}/{p}" for s, p in a.looked], "notes": a.notes, "comparisons": [c.id for c in a.wait.comparisons], **({"versions": True} if a.versions else {}), **({BESIDE: True} if a.beside else {}), **({ACROSS: a.across} if a.across else {}), **({"lacks": list(a.lacks)} if a.lacks else {}), **({"severity": a.severity} if a.severity else {}), **({"cause": a.cause} if a.cause else {}), **({"alarm": True} if alarm and verdict not in WRONG else {})}
        decision = r.Decision(id=decision_id(place, question), rev=prior.rev + 1 if prior else 1, project=store.project, occurrence=item.occurrence.ref, question=question, verdict=verdict, reason=a.reason, method=judged.METHOD, basis=judged.BASIS, role=judged.ROLE,
                              actor=self.agent, decided_at=self.now, evidence=tuple(dict.fromkeys(own)), citations=tuple(p.cited for p in a.proofs), breakdown=a.parts, supersedes=item.decision.supersedes if item.decision else None, dependency_key=item.read,
                              expires_at=item.ruling.expires_at if item.ruling else None, decision_owner=owner if verdict in WRONG else None, extra=extra)
        self._store(change, item, decision)

    def _store(self, change: Change, item: Assessment, decision: r.Decision) -> None:
        store = self.store
        for found in item.records:
            if found.kind != "decision":
                change.save(found)
        change.put(decision)
        for finding in findings_for(store, [replace(item, decision=decision, state="revised"), *beside(store, item)]):
            keep_finding(store, change, finding)
        for packet in self.packets.get(item.occurrence.id, ()):
            if any(i.startswith(decision.id) for i in packet.items):
                change.save(replace(packet, status="answered", assignee=self.agent))
        for other in self.suggested.get((item.occurrence.id, item.question), ()):
            change.save(replace(other, status="outdated", remark=f"{self.agent} judged {decision.verdict}."))

    # Two texts ----------------------------------------------------------------------------------------------------

    def _pairs(self, change: Change, a: Answer) -> None:
        """What two documents say differently is answered with the statement."""
        for item in a.wait.comparisons:
            item = self.store.get(item.id)
            wrong = a.verdict in ("contradicted", "conflict", "different")
            alone = item.id == a.wait.id
            if alone and wrong and (a.change == "none" or a.wait.asks != "pair"):
                status = "open"  # Confirmed, and it goes on waiting for somebody who corrects it.
            elif alone:
                status = "accepted" if wrong else "dismissed"
            else:
                status = "accepted" if wrong == (item.relation not in comparing.AGREES) and a.verdict in ("supported", "contradicted", "conflict") else "dismissed"
            change.save(replace(item, status=status, role=judged.ROLE, actor=self.agent, reason=f"{a.verdict}: {a.reason}"))

    def _difference(self, change: Change, worker: Assessor, a: Answer) -> None:
        """One difference between two languages. The others of the same pages stay as they are."""
        found = self.store.get(a.wait.finding.id)
        extra = plain(found.extra)
        shows = extra.get("shows") or next(iter(extra["members"]))
        item = next(x for x in worker.assess(a.wait.occurrence) if x.decision is not None and x.decision.id == shows)
        for one in item.records:
            if one.kind == "evidence":
                change.save(one)
        store, decision = self.store, self.store.get(shows)
        wrong = a.verdict == "different"
        selector = next((s for e in decision.evidence if (s := store.get(store.get(e).selector)).form == "counterpart"), None)
        version, original = f"{found_source(item.occurrence.source)}/{item.occurrence.path}", f"{found_source(selector.source)}/{selector.path}" if selector else ""
        former = extra.get(judged.MARKED) or {}
        was = former.get("was") or {"severity": found.severity, "owner": found.owner, "suggested_fix": found.suggested_fix, "status": found.status, "reason": found.reason}
        proof = {e.id: e.content_digest or e.status for e in item.records if e.kind == "evidence" and e.selector in self.named[id(a)]}
        mark = {"verdict": a.verdict, "reason": a.reason, "by": self.agent, "at": self.now, "change": a.change, "severity": a.severity, "cause": a.cause, "proof": [p.cited for p in a.proofs], "looked": [f"{s}/{p}" for s, p in a.looked], "notes": a.notes, **({"lacks": list(a.lacks)} if a.lacks else {}), "decision": shows, "members": extra["members"], "evidence": proof, "was": was}
        decides = any(p.source in nearby.deciding(self.project) for p in a.proofs)  # Then the sentence itself is wrong as well, and both are one piece of work for one side.
        owner = {"page": "translation" if store.get(item.occurrence.source).role == "translation" or extra.get("translation") and not decides else "docs", "other": "docs"}.get(a.change, OWNERS[a.change])
        words = f"Add to {a.lacks[0]} what {original if a.lacks[0] == version else version} says. {a.reason}" if a.lacks else {"page": f"Correct {version}. {a.reason}", "other": f"Correct {original}. {a.reason}", "none": f"They differ, and nothing in the project decides which one is right. {a.reason}"}.get(a.change, a.reason)
        chosen = extra.get("decided", {})
        if wrong or a.verdict == "insufficient":
            now = replace(found, status="open", reason="", severity=chosen.get("severity", a.severity or found.severity), owner=chosen.get("owner", owner if wrong else found.owner), suggested_fix=words if wrong else found.suggested_fix)
        else:
            now = replace(found, status="withdrawn", reason=f"{'Both say the same' if a.verdict == 'same' else 'They speak of different things'}. {a.reason}")
        change.save(replace(now, extra={**extra, judged.MARKED: mark}))
        self.pages.update(extra["members"])

    def follow(self, pages: list[tuple[Wait, Sheet]]) -> None:
        """What the answers about all sentences and differences say about two whole pages."""
        store = self.store
        worker = assessor(store, self.project, self.moment)
        with store.change(OPERATION, actor=self.agent, reason=f"{len(pages)} follow from what {self.agent} judged") as change:
            for wait, sheet in pages:
                differ = [reason for q in sheet.asked if q.occurrence is not None for d in store.referrers(q.occurrence.id, kind="decision", role="occurrence") if d.basis == judged.BASIS and (d.extra or {}).get("versions") for reason in [d.reason]]
                marks = [m for h in {h.wait: h for q in sheet.asked for h in q.hung if h.about == "finding"} if (m := (store.get(h).extra or {}).get(judged.MARKED))]
                differ += [m["reason"] for m in marks if m["verdict"] == "different"]
                wrong = {"verdict": "contradicted", "reason": f"{judge_texts.REASONS['differ']} {' '.join(dict.fromkeys(differ))}"[:2000]}
                self._follow(change, worker, wait, **(wrong if differ else {"verdict": "supported", "reason": judge_texts.REASONS["pages"]}))

    def _follow(self, change: Change, worker: Assessor, wait: Wait, verdict: str, reason: str) -> None:
        store = self.store
        for item in worker.assess(wait.occurrence):
            old = store.find(decision_id(wait.occurrence, item.question))
            if old is None or old.basis == "reviewed":
                continue
            before = {"says": old.verdict, "by": judged.who(old)} if old.basis != judged.BASIS else plain((old.extra or {}).get("rules"))
            for one in item.records:
                if one.kind != "decision":
                    change.save(one)
            change.put(replace(old, rev=old.rev + 1, occurrence=item.occurrence.ref, verdict=verdict, reason=reason, method=judged.METHOD, basis=judged.BASIS, role=judged.ROLE, actor=self.agent, decided_at=self.now, dependency_key=item.read, breakdown=(),
                               evidence=tuple(e.ref for e in item.records if e.kind == "evidence"), citations=(), extra={"rules": before, "change": "none", "differences": []}, decision_owner=None))
            for packet in self.packets.get(wait.occurrence, ()):
                change.save(replace(packet, status="answered", assignee=self.agent))
        for c in wait.comparisons:
            change.save(replace(store.get(c.id), status="dismissed", role=judged.ROLE, actor=self.agent, reason=f"{verdict}: {reason}"))

    def _page(self, change: Change, worker: Assessor, ident: str) -> None:
        """A page whose differences are all judged is judged as well."""
        store, old = self.store, self.store.get(ident)
        found = [f for f in store.referrers(ident, kind="finding", role="decisions") if (f.extra or {}).get("members")]
        marks = [(f.extra or {}).get(judged.MARKED) for f in found]
        if old.basis == "reviewed" or not found or not all(m or f.status in r.CLOSED for m, f in zip(marks, found)):
            return
        item = next((x for x in worker.assess(r.split_ref(old.occurrence)[0]) if x.question == old.question), None)
        if item is None or any(p.verdict == "insufficient" for p in (old.breakdown or ())):
            return
        wrong = [m for m in marks if m and m["verdict"] in ("different", "insufficient")]
        verdict = "contradicted" if wrong else "supported"
        reason = ". ".join(dict.fromkeys(m["reason"].rstrip(".") for m in (wrong or [m for m in marks if m])))[:2000] + "."
        before = {"says": old.verdict, "by": judged.who(old)} if old.basis != judged.BASIS else plain((old.extra or {}).get("rules"))
        decision = replace(old, rev=old.rev + 1, occurrence=item.occurrence.ref, verdict=verdict, reason=reason, method=judged.METHOD, basis=judged.BASIS, role=judged.ROLE, actor=self.agent, decided_at=self.now, dependency_key=item.read, breakdown=(),
                           evidence=tuple(e.ref for e in item.records if e.kind == "evidence"), citations=tuple(dict.fromkeys(x for m in marks if m for x in m["proof"])), extra={"rules": before, "change": "none", "differences": [f.id for f in found]}, decision_owner=None)
        for one in item.records:
            if one.kind == "evidence":
                change.save(one)
        change.put(decision)


def _place(store: Store, ident: str) -> str:
    item = store.get(ident)
    return "/".join(page_of(item)) + (f":{item.locator.line}" if item.locator.line else f" {item.locator.inside}" if item.locator.inside else "")


def found_source(ident: str) -> str:
    return ident.partition(":")[2]
