"""One page for everybody who works with the audit: where it stands, what waits for whom, and how it went. A file that needs no server, no script and no network."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from html import escape
import re
from typing import Literal

from ..domain.records import OWNERS, SEVERITIES
from . import html
from .compose import Composer, joined
from .document import Block, Choice, Code, Document, Heading, Inline, Items, Mark, Name, Paragraph, Quote, Row, Table, Text
from .texts import NAMES, Words, shorten
from .view import Report, Value

MOST = 300  # pieces of work on one page. The console has all of them.
DATES = 30  # rows of the history
REVIEW = "review"  # the side of a question that only needs a decision
KINDS = ("disputed", "correct", "approve", "apply", "record", "verify", "recheck", "undecided", "comparison", "uncertain", "unclassified")


@dataclass(frozen=True)
class Task:
    """One thing that waits, and for whom."""

    id: str
    kind: str
    side: str  # who can act
    owners: tuple[str, ...]  # the owners of the sources that they act on, as the project names them, or the side
    severity: str | None
    text: str
    language: str
    place: str
    places: int
    question: str | None
    person: str | None  # who has to do it
    without: str | None  # who must not do it
    since: str
    commands: tuple[str, ...]
    stage: str = "question"  # how sure it is, one of `upcoming.STAGES`

    def is_for(self, name: str) -> bool:
        return name.casefold() in {x.casefold() for x in (*self.owners, self.side, self.person or "")}


@dataclass(frozen=True)
class Day:
    """What happened to the findings on one date, and how many were outstanding at its end."""

    date: str
    new: int
    settled: int
    left: int


@dataclass(frozen=True)
class Kept:
    """A frozen state, or what somebody made of one."""

    label: str
    at: str
    state: str  # when the state was frozen that this is about
    by: str
    until: str | None
    standing: str
    findings: int | None  # none if it would tell of something that may not be read


@dataclass(frozen=True)
class Board:
    report: Report
    tasks: tuple[Task, ...]
    days: tuple[Day, ...]
    kept: tuple[Kept, ...]  # newest first
    made_at: str
    again: str  # the command that makes this page again


def queues(items: Iterable[Task]) -> dict[str, list[Task]]:
    """The work of every owner. What several own together stands in each of their queues."""
    found: dict[str, list[Task]] = {}
    for item in items:
        for name in item.owners:
            found.setdefault(name, []).append(item)
    return dict(sorted(found.items(), key=lambda x: (-len(x[1]), x[0].casefold(), x[0])))


def days_since(since: str, now: datetime) -> int:
    return max(0, (now - datetime.fromisoformat(since)).days)


# Two blocks that only this page has ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Tile:
    label: str
    value: str
    note: Text
    anchor: str
    tone: Literal["plain", "warning", "good"] = "plain"
    words: bool = False  # the value is no number


@dataclass(frozen=True)
class Tiles:
    rows: tuple[Tile, ...]


@dataclass(frozen=True)
class Trend:
    """How many there were at the end of each day. Between two days nothing changed, so the line has steps."""

    title: str
    points: tuple[tuple[str, int, str], ...]  # date, number and what the reader is told about it


STYLE = """
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(10.5rem,1fr));gap:.8rem;margin:1.2rem 0;padding:0;list-style:none;max-width:none}
.tiles a{display:block;height:100%;border:1px solid var(--line);border-block-start:3px solid var(--soft);border-radius:6px;padding:.7rem .9rem;color:inherit;text-decoration:none}
.tiles a:hover{background:var(--band)}.tiles a.warning{border-block-start-color:var(--medium)}.tiles a.good{border-block-start-color:var(--good)}
.tiles a>span{display:block}.tiles .name,.tiles .more{color:var(--soft);font-size:.9rem}.tiles .value{font-size:2rem;line-height:1.25;font-weight:600}.tiles .value.words{font-size:1.25rem;line-height:1.4;padding-block:.35rem}
td:last-child code{display:block;margin-block-end:.4rem}.date{white-space:nowrap}
.trend{margin:1rem 0;max-width:46rem}.trend figcaption{color:var(--soft);font-size:.9rem;margin-block-end:.4rem}
.plot{display:grid;grid-template-columns:auto 1fr auto;column-gap:.5rem;direction:ltr;font-size:.85rem;color:var(--soft);font-variant-numeric:tabular-nums}
.plot .scale{display:flex;flex-direction:column;justify-content:space-between;text-align:end;line-height:1;margin-block:-.4rem}
.plot svg{display:block;width:100%;height:10rem;overflow:visible}.plot .dates{grid-column:2;display:flex;justify-content:space-between;margin-block-start:.5rem}
.plot .last{align-self:stretch;position:relative;min-width:2.5rem;color:var(--ink);font-weight:600;font-size:1rem}.plot .last svg{position:absolute;inset:0;width:100%}
.grid{stroke:var(--line);stroke-width:1}.area{fill:var(--link);opacity:.1}.line{fill:none;stroke:var(--link);stroke-width:2;stroke-linejoin:round}
.dot{stroke:var(--link);stroke-width:9;stroke-linecap:round}.ring{stroke:var(--page);stroke-width:13;stroke-linecap:round}
.hit{fill:transparent}.hit:hover{fill:var(--ink);fill-opacity:.07}
@media (max-width:40rem){.tiles{grid-template-columns:repeat(auto-fit,minmax(9rem,1fr))}.tiles .value{font-size:1.6rem}}
@media print{.tiles a{border-color:#bbb}.hit{display:none}}
"""
_WIDE, _HIGH = 1000, 100
_DATE = re.compile(r"\d{4}-\d\d-\d\d")


def scale(most: int) -> int:
    """The end of the axis: the next round number whose half is whole as well."""
    step = 2
    while step * 5 < most:
        step *= 10
    return next(n for n in (step, step * 2, step * 5) if n >= most)


class Writer(html.Writer):
    STYLE = html.STYLE + STYLE

    def inline(self, item: Inline) -> str:
        """A date never breaks at the end of a line."""
        text = super().inline(item)
        return f'<span class="date">{text}</span>' if isinstance(item, Name) and _DATE.fullmatch(item.text) else text

    def block(self, block: Block | Tiles | Trend) -> str:
        if isinstance(block, Tiles):
            return f'<ul class="tiles">{"".join(map(self.tile, block.rows))}</ul>'
        if isinstance(block, Trend):
            return self.trend(block)
        return super().block(block)

    def tile(self, item: Tile) -> str:
        words = " words" if item.words else ""
        return (f'<li><a href="#{escape(item.anchor)}" class="{item.tone}"><span class="name">{escape(item.label)}</span><span class="value{words}"><bdi>{self.text(item.value)}</bdi></span>'
                f'<span class="more">{self.line(item.note)}</span></a></li>')

    def trend(self, item: Trend) -> str:
        """The picture is stretched to the page, so all words and dots stand outside of its scale."""
        top = scale(max(n for _, n, _ in item.points))
        first, last = (datetime.fromisoformat(x[0]).toordinal() for x in (item.points[0], item.points[-1]))
        at = [((datetime.fromisoformat(day).toordinal() - first) * _WIDE / (last - first), _HIGH - n * _HIGH / top, told) for day, n, told in item.points]
        line = f"M{at[0][0]:.1f} {at[0][1]:.2f}" + "".join(f"H{x:.1f}V{y:.2f}" for x, y, _ in at[1:])
        ends = [*(x for x, _, _ in at[1:]), _WIDE]
        hits = "".join(f'<rect class="hit" x="{x:.1f}" y="0" width="{max(end - x, 12):.1f}" height="{_HIGH}"><title>{self.text(told)}</title></rect>' for (x, _, told), end in zip(at, ends))
        grid = "".join(f'<path class="grid" vector-effect="non-scaling-stroke" d="M0 {y}H{_WIDE}"/>' for y in (0, _HIGH // 2, _HIGH))
        x, y, _ = at[-1]
        dot = "".join(f'<path class="{name}" vector-effect="non-scaling-stroke" d="M{x:.1f} {y:.2f}h0"/>' for name in ("ring", "dot"))
        label = f'<svg aria-hidden="true"><text x="8" y="{y:.2f}%" dy=".35em" fill="currentColor">{item.points[-1][1]}</text></svg>'
        return (f'<figure class="trend"><figcaption>{escape(item.title)}</figcaption><div class="plot"><div class="scale"><span>{top}</span><span>{top // 2}</span><span>0</span></div>'
                f'<svg viewBox="0 0 {_WIDE} {_HIGH}" preserveAspectRatio="none" role="img" aria-label="{self.text(item.title)}">{grid}<path class="area" d="{line}V{_HIGH}H0Z"/><path class="line" vector-effect="non-scaling-stroke" d="{line}"/>{dot}{hits}</svg>'
                f'<div class="last">{label}</div><div class="dates"><span>{self.text(item.points[0][0])}</span><span>{self.text(item.points[-1][0])}</span></div></div></figure>')


# The page -------------------------------------------------------------------------------------------------------------

class BoardComposer(Composer):
    def __init__(self, board: Board, language: str):
        super().__init__(board.report, language)
        self.board, self.now = board, datetime.fromisoformat(board.made_at)
        self.queues = queues(board.tasks)

    def _said(self, text: Text) -> str:
        return "".join(x if isinstance(x, str) else self._said(x.parts) if hasattr(x, "parts") else x.text for x in text)

    def days(self, since: str) -> Text:
        return self.words.value(Value("number", str(days_since(since, self.now)), "day"))

    def side(self, name: str) -> Inline:
        """An owner as the project names it, or who can act if the project names nobody."""
        return self.named("side", name) if name == REVIEW else self.named("owner", name) if name in OWNERS else Name(name)

    def notes(self) -> list[Block]:
        w, board = self.words, self.board
        made = Name(f"{board.made_at[:10]} {board.made_at[11:16]} UTC")
        blocks = self.opening()
        blocks.insert(1, Paragraph((*w("made", moment=made), " ", *w("make again", command=self.command(board.again, "reports"))), "note"))
        return blocks

    def tiles(self) -> Tiles:
        w, report, tasks = self.words, self.report, self.board.tasks
        left, standing = report.count("outstanding"), report.total("places", "standing").counts
        grave = report.total("outstanding", "severity").counts
        answered = standing.get("decided", 0)
        asked = sum(n for k, n in standing.items() if k in ("decided", "agrees", "differs", "unlinked", "unclassified"))
        whole, read = sum(s.completeness == "complete" for s in report.sources), [s.captured_at for s in report.sources if s.captured_at]
        fixed = report.total("outstanding", "status").counts.get("awaiting_verification", 0)
        told = [joined(((self.named("severity", s), f" {grave[s]}") for s in SEVERITIES if s in grave), self.comma), *([w("corrected of these", number=str(fixed))] if fixed else [])]
        rows = [Tile(w.text("outstanding"), str(left), joined(told, " · ") if left else w("nothing left"), "findings", "warning" if left else "good"),
                Tile(w.text("waits"), str(len(tasks)), w("oldest", age=self.days(min(x.since for x in tasks))) if tasks else w("waits none"), "inbox", "warning" if tasks else "good"),
                Tile(w.text("answered"), f"{answered * 100 // asked}%" if asked else "–", w("part of", part=str(answered), whole=str(asked)), "findings", "good" if answered == asked else "plain"),
                Tile(w.text("read whole"), f"{whole}/{len(report.sources)}", w("oldest", age=self.days(min(read))) if read else ("–",), "sources", "good" if whole == len(report.sources) else "warning"), self.approved()]
        return Tiles(tuple(rows))

    def approved(self) -> Tile:
        """An approval is about the state that was frozen. What came up later was never approved."""
        w, state = self.words, self.report.since
        if state is None or state.approval is None:
            return Tile(w.text("approval"), "–", w("approved none"), "history")
        item, told = state.approval, self.report.total("changes", "since").counts
        later = told.get("new", 0) + told.get("reopened", 0)
        ended = item.until is not None and item.until <= self.board.made_at
        note = (*w("state of day", date=self.date(state.created_at)), *((self.comma, *w("until", date=self.date(item.until))) if item.until else ()), *((self.comma, *w("new since then", number=str(later))) if later else ()))
        value = self.named("kept standing", "expired") if ended else self.named("kept", state.label)
        return Tile(w.text("approval"), str(value), note, "history", "warning" if ended or later else "good", True)

    def inbox(self) -> list[Block]:
        w, tasks = self.words, self.board.tasks
        blocks: list[Block] = [Heading(2, w("waits"), "inbox")]
        if not tasks:
            return [*blocks, Paragraph(w("waits none"), "lead")]
        rows = []
        for name, items in self.queues.items():
            grave = [(self.severity(s), f" {n}") for s in SEVERITIES if (n := sum(x.severity == s for x in items))]
            kinds = [(self.named("work", k), f" {n}") for k in KINDS if (n := sum(x.kind == k for x in items))]
            oldest = min(x.since for x in items)
            rows.append(Row(((self.side(name),), (str(len(items)),), self.days(oldest), joined(grave, " · ") or ("–",), joined(kinds, " · ")), tags={"responsible": (name,)}))
        blocks += [Paragraph(w("waits intro"), "note"), Table((w("who acts"), w("number"), w("waiting for"), w("severity"), w("to do")), tuple(rows), numbers=(1,))]
        commands = not self.report.shown_to  # They write into the workspace itself, which only its operator has.
        if commands:
            blocks.append(Paragraph(w("waits window"), "note"))
        rows = [self.task(x, commands) for x in tasks[:MOST]]
        blocks.append(Table((w("severity"), w("to do"), w("statement"), w("who acts"), w("waiting for"), *((w("command"),) if commands else ())), tuple(rows)))
        if len(tasks) > MOST:
            blocks.append(Paragraph(w("waits more", number=str(len(tasks) - MOST), command=self.command("kazproof inbox", "review")), "note"))
        return blocks

    def task(self, item: Task, commands: bool) -> Row:
        w = self.words
        who = (" (", *w("only by", name=Name(item.person)), ")") if item.person else (" (", *w("not by", name=Name(item.without)), ")") if item.without else ()
        place = (" ", Code(item.place), *((" ", *w("and places", number=str(item.places - 1))) if item.places > 1 else ())) if item.place else ()
        cells = ((self.severity(item.severity),) if item.severity else ("–",), (self.named("work", item.kind), *who), (Quote(shorten(item.text, 160), item.language), *place), joined(((self.side(x),) for x in item.owners), self.comma),
                 (*self.days(item.since), " (", self.date(item.since), ")"), *((joined(((Code(x),) for x in item.commands), " "),) if commands else ()))
        return Row(cells, tags={"responsible": item.owners, "work": (item.kind,), **({"severity": (item.severity,)} if item.severity else {})}, ident=item.id)

    def history(self) -> Iterator[Block | Trend]:
        w, days = self.words, self.board.days
        yield Heading(2, w("history"), "history")
        if len(days) > 1:
            today = self.board.made_at[:10]
            points = days if days[-1].date >= today else (*days, Day(today, 0, 0, days[-1].left))
            yield Trend(w.text("trend"), tuple((x.date, x.left, self._said(w("trend point", date=Name(x.date), left=str(x.left), new=str(x.new), settled=str(x.settled)))) for x in points))
        if days:
            rows = tuple(Row(((Name(x.date),), (str(x.new),), (str(x.settled),), (str(x.left),))) for x in reversed(days[-DATES:]))
            yield Table((w("date"), w("found new"), w("settled then"), w("outstanding then")), rows, numbers=(1, 2, 3))
            if len(days) > DATES:
                yield Paragraph(w("earlier days", number=str(len(days) - DATES)), "note")
        else:
            yield Paragraph(w("history none"))
        yield Heading(3, w("kept states"))
        if not self.board.kept:
            yield Paragraph(w("kept none", command=self.command("kazproof baseline freeze", "approve")))
            return
        rows = tuple(Row(((self.date(x.at),), (self.named("kept", x.label),), (self.date(x.state),), (Name(x.by),) if x.by else ("–",), (self.date(x.until),), self._standing_of(x), (str(x.findings),) if x.findings is not None else ("–",))) for x in self.board.kept[:DATES])
        yield Table((w("date"), w("kind"), w("frozen on"), w("person"), w("valid until"), w("status"), w("outstanding then")), rows, numbers=(6,))

    def _standing_of(self, item: Kept) -> Text:
        return (Mark(str(self.named("kept standing", item.standing)), "good" if item.standing == "current" else "open"),) if item.standing else ("–",)

    def origins(self) -> Iterator[Block]:
        w, rows = self.words, []
        for s in self.report.sources:
            tone = {"complete": "good", "missing": "open"}.get(s.completeness, "medium")
            age = (*self.days(s.captured_at), " (", self.date(s.captured_at), ")") if s.captured_at else ("–",)
            rows.append(Row(((Code(s.name),), (self.named("role", s.role),), (Name(s.owner),) if s.owner else ("–",), age, (Mark(str(self.named("completeness", s.completeness)), tone),), (str(s.files),))))
        yield Heading(2, w("sources"), "sources")
        yield Table((w("source"), w("role"), w("who acts"), w("read before"), w("coverage"), w("files")), tuple(rows), numbers=(5,))

    def document(self) -> Document:
        w, shown = self.words, self.board.tasks[:MOST]
        blocks = [*self.notes(), Heading(2, w("summary"), "summary"), self.tiles(), Heading(2, w("outstanding"), "findings"), *self.matrix(True), *self.inbox(), *self.history(), *self.origins(), Heading(2, w("limits"), "limits"), Items((w("limit moment"), w("limit support")))]
        found = [("responsible", w.text("who acts"), [(x, self._said((self.side(x),))) for x in self.queues]), ("work", w.text("to do"), [(k, str(self.named("work", k))) for k in KINDS if any(x.kind == k for x in shown)]),
                 ("severity", w.text("severity"), [(s, str(self.named("severity", s))) for s in SEVERITIES if any(x.severity == s for x in shown)])]
        return Document(self.language, self._title("dashboard"), False, tuple(blocks), tuple(Choice(k, label, tuple(values)) for k, label, values in found if len(values) > 1), w.text("contents"), w.text("skip"))


def pages(board: Board, languages: Sequence[str]) -> dict[str, str]:
    """The page and the detailed report that it leads to, for each language."""
    found = {}
    for language in languages:
        words = Words(language)
        told = {k: words.text(k) for k in ("all", "filter", "filter note")}
        others = lambda name: [(NAMES[x], x, f"{name}.{x}.html") for x in languages if x != language]  # noqa: B023, E731
        report = f"report.{language}.html"
        found[f"dashboard.{language}.html"] = html.write(BoardComposer(board, language).document(), words=told, detailed=report, others=[(words.text("detailed"), language, report), *others("dashboard")], kind=Writer, above="inbox")
        found[report] = html.write(Composer(board.report, language).detailed(), words=told, others=[(words.text("dashboard short"), language, f"dashboard.{language}.html"), *others("report")])
    return found
