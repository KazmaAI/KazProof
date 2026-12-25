"""A short note about a proposed change, to stand beside it. It has a fixed largest size, whatever the change contains."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from ..domain.records import SEVERITIES
from . import markdown
from .compose import Composer, Topic, joined
from .document import Block, Code, Document, Facts, Heading, Items, Name, Paragraph, Row, Table, Text, drop
from .texts import shorten
from .view import HARMLESS, OPEN_KINDS, Open, Place, Report, Spot

ADDED, SETTLED = ("new", "reopened"), ("corrected", "closed", "withdrawn", "accepted")
QUIET = ("agrees", "unlinked", "unclassified", *HARMLESS)  # Nobody has checked these yet, which says nothing against them.
GATE = {"passed": "gate passed", "failed": "gate failed", "undecided": "gate undecided", "off": "gate off"}
ROWS, PLACES, FEW, LONG = 10, 3, 5, 160
SIZE = 60_000  # characters. Services that show such a note refuse a little more.


@dataclass(frozen=True)
class Checked:
    """What was compared. `head` is empty for what is staged."""

    base: str
    head: str
    merged: bool
    policy: str  # the commit of the rules
    changed: tuple[str, ...]  # files with rules that the change edits and that did not count
    complete: bool
    gaps: tuple[tuple[str, str], ...]  # what could not be checked and why
    existing: Mapping[str, int]  # outstanding findings that were there before, by severity
    unplaced: int = 0  # claims that the base itself does not fit
    tables: tuple[str, ...] = ()  # generated tables that no longer fit
    roots: Mapping[str, str] = field(default_factory=dict)  # folders of the sources in the repository
    gate: str = "not_configured"  # what the limits of the project say
    limits: tuple[tuple[str, int, int], ...] = ()  # what is counted, how much was found and how much may pass


def file_of(spot: Spot, roots: Mapping[str, str]) -> str:
    """The path as the repository has it, or that of the source if the repository does not hold it."""
    return roots[spot.source] + spot.path if spot.source in roots else f"{spot.source}/{spot.path}" if spot.path else spot.source


def label(spot: Spot, roots: Mapping[str, str]) -> str:
    where = file_of(spot, roots)
    return f"{where}:{spot.start_line}" if spot.start_line else f"{where} {spot.inside}".rstrip()


def middle(text: str) -> str:
    """A path is known by its beginning and its end."""
    return text if len(text) <= LONG else f"{text[:LONG // 2 - 1]}…{text[-LONG // 2:]}"


class Note:
    def __init__(self, report: Report, about: Checked, language: str):
        """`report` holds only what the change made different."""
        self.composer, self.report, self.about = Composer(report, language), report, about
        self.words = self.composer.words

    def places(self, items: Iterable[Place]) -> Text:
        found = list(dict.fromkeys(middle(label(p.spot, self.about.roots)) for p in items))
        more = [self.words("place more", number=len(found) - PLACES)] if len(found) > PLACES else []
        return joined([*((Code(x),) for x in found[:PLACES]), *more], self.composer.comma)

    def problems(self, topics: list[Topic], rows: int) -> list[Block]:
        c, w = self.composer, self.words
        shown = tuple(Row(((c.severity(t.first.severity),), c.title(t.findings, 100), self.places(c.places[p] for p in t.places), (c.named("owner", t.first.owner),))) for t in topics[:rows])
        blocks: list[Block] = [drop(Table((w("severity"), w("problem"), w("places"), w("who acts")), shown), c.hides("owners", 3))]
        return [*blocks, *self._more(len(topics) - rows)]

    def _more(self, left: int) -> list[Block]:
        return [Paragraph(self.words("rows more", number=left), "note")] if left > 0 else []

    def _question(self, item: Open) -> Text:
        c = self.composer
        text = (Name(shorten(item.text, 100)),) if item.place is None else c.about(c.places[item.place], 100) if item.place in c.places else ()
        return (c.named("open", item.kind), ": ", *text, " ", Code(middle(label(item.spot, self.about.roots))))

    def _gate(self) -> Text:
        c, w, about = self.composer, self.words, self.about
        shown = [x for x in about.limits if x[1] > x[2]] if about.gate == "failed" else about.limits  # What broke a limit is enough.
        name = lambda x: w("asks") if x == "questions" else w("outdated tables") if x == "tables" else (c.named("severity", x),)  # noqa: E731
        rows = joined(((*name(what), " ", *w("limit", found=found, allowed=allowed)) for what, found, allowed in shown), " · ")
        return (*w(GATE[about.gate]), *((": ", *rows) if rows else ()))

    def blocks(self, rows: int) -> list[Block]:
        c, w, about, report = self.composer, self.words, self.about, self.report
        ranked = sorted(self.composer.topics, key=lambda t: (SEVERITIES.index(t.first.severity), -len(t.places), c._order(t.first)))
        added = [t for t in ranked if t.first.since in ADDED]
        altered = [t for t in ranked if t.first.since is None]
        settled = [t for t in c.settled if t.first.since in SETTLED]
        few = min(FEW, rows)
        blocks: list[Block] = []
        if not about.complete:
            blocks.append(Paragraph(w("check incomplete"), "warning"))
        if not added and not altered and not about.tables and all(x.kind in QUIET for x in report.open):
            blocks.append(Paragraph(w("adds nothing shown" if report.shared else "adds nothing" if about.complete else "adds nothing seen"), "lead"))
        asks = Counter(x.kind for x in report.open)
        facts = [(w("added"), (str(sum(len(t.findings) for t in added)),)), *([(w("altered"), (str(sum(len(t.findings) for t in altered)),))] if altered else []), (w("no longer"), (str(sum(len(t.findings) for t in settled)),)),
                 *([(w("asks"), joined(((c.named("open", k), f" {asks[k]}") for k in OPEN_KINDS if k in asks), " · "))] if asks else []),
                 *([(w("outdated tables"), joined([*((Code(middle(x)),) for x in about.tables[:few]), *([w("place more", number=len(about.tables) - few)] if len(about.tables) > few else [])], c.comma))] if about.tables else []),
                 (w("earlier"), joined([*((c.named("severity", s), f" {about.existing[s]}") for s in SEVERITIES if about.existing.get(s)), *([(c.named("open", "place"), f" {about.unplaced}")] if about.unplaced else [])], " · ") or ("0",))]
        if about.gate in GATE:
            facts.append((w("gate"), self._gate()))
        blocks.append(Facts(tuple(facts)))
        if doubted := sum(map(report.doubted, (f for t in (*added, *altered) for f in t.findings))):
            blocks.append(Paragraph(w("not judged", number=str(doubted), whole=str(sum(len(t.findings) for t in (*added, *altered)))), "warning"))
        if added:
            blocks += [Heading(2, w("added")), *self.problems(added, rows)]
        if altered:
            blocks += [Heading(2, w("altered")), *self.problems(altered, few)]
        if report.open:
            rows_ = list(dict.fromkeys(map(self._question, report.open)))  # Several questions can be open about one sentence.
            blocks += [Heading(2, w("asks")), Items(tuple(rows_[:few])), *self._more(len(rows_) - few)]
        if settled:
            blocks += [Heading(2, w("no longer")), *self.problems(settled, few)]
        if about.gaps:
            blocks += [Heading(2, w("not checked")), Items(tuple((Code(middle(where)), " ", *c.told(shorten(why, 200))) for where, why in about.gaps[:few])), *self._more(len(about.gaps) - few)]
        base, head = Code(about.base[:12]), Code(about.head[:12])
        said = w("compares staged", base=base) if not about.head else w("compares merge" if about.merged else "compares", base=base, head=head)
        if report.shared:
            blocks.append(c.audience())
        blocks.append(Paragraph((*said, " ", *w("rules of", commit=Code(about.policy[:12])), " ", *w("gate advice" if about.gate in ("passed", "failed", "undecided") else "advice")), "note"))
        if about.changed:
            files = joined([*((Code(middle(x)),) for x in about.changed[:few]), *([w("place more", number=len(about.changed) - few)] if len(about.changed) > few else [])], c.comma)
            blocks.append(Paragraph(w("rules changed", files=files), "warning"))
        return blocks


def write(report: Report, about: Checked, language: str) -> str:
    """Markdown with nothing in it that a service would act on. Rows go if it would get too long."""
    note = Note(report, about, language)
    title = "".join(x if isinstance(x, str) else x.text for x in note.words("check", project=Name(report.title)))
    for rows in range(ROWS, -1, -1):
        text = markdown.write(Document(language, title, True, tuple(note.blocks(rows))))
        if len(text) <= SIZE:
            break
    return text
