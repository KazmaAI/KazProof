"""Write a report view as a document, brief or in detail. What it says is decided here, once for all formats that people read."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from hashlib import sha256
from typing import Any

from ..domain.records import OWNERS, SEVERITIES
from ..domain.scope import Scope
from .advice import pages
from .arabic import pieces
from .document import Block, Card, Choice, Code, Document, Excerpt, Facts, Heading, Inline, Items, Later, Link, Mark, Name, Paragraph, Quote, Row, Strong, Table, Text, drop, marked
from .places import inside
from .texts import VALUES, Words, shorten
from .view import BECAME, DECISIONS, HARMLESS, LIVE, NONE, OPEN_KINDS, PARTS, SINCE, Answer, Difference, Finding, Open, Place, Proof, Report, Spot, State, Today, decisions, explained, numbered

URGENT, FEW_SOURCES, FEW = 5, 6, 12  # problems and sources that a page of paper has room for, and lines that a card repeats from its evidence
VERDICTS = ("contradicted", "conflict", "partial", "insufficient", "out_of_scope", "no_claim", "supported")
STANDINGS = ("agrees", "differs", "unlinked", "unclassified", "set aside", "governs", "asserts nothing")
APPROVED = {"clean": "approved clean", "exceptions": "approved exceptions", "provisional": "approved provisional"}
STEPS = {"dispute": ("decide owner", "kazproof group assign", "correct"), "approve": ("decide words", "kazproof fix approve", "correct"), "verify": ("decide closing", "kazproof fix verify", "correct"),
         "triage": ("decide finding", "kazproof group confirm", "review")}  # what to do, the command, and the page of the window
TONES = {"Critical": "critical", "High": "high", "Medium": "medium", "Low": "low"}
FILTERS = ("severity", "owner", "status", "since", "verdict", "question", "source", "language")


def anchor(kind: str, ident: str) -> str:
    """Short, equal in every report, and safe whatever the ID contains."""
    return f"{kind}-{sha256(ident.encode('utf-8')).hexdigest()[:12]}"


def joined(items: Iterable[Text], mark: str) -> Text:
    parts: list[Inline] = []
    for item in items:
        parts += [mark, *item] if parts else item
    return tuple(parts)


@dataclass
class Topic:
    """Findings of one side that rest on the same evidence, or one finding about whole pages."""

    findings: list[Finding] = field(default_factory=list)

    @property
    def first(self) -> Finding:
        return self.findings[0]

    @property
    def places(self) -> list[str]:
        return list(dict.fromkeys(p for f in self.findings for p in f.places))


class Composer:
    def __init__(self, report: Report, language: str):
        self.report, self.words, self.language = report, Words(language), language
        self.comma, self.semicolon = (x + " " for x in self.words.text("marks"))
        self.places = {p.id: p for p in report.places}
        self.answers = {a.id: a for a in report.answers}
        self.proofs = {p.id: p for p in report.proofs}
        self.causes = {c.id: c for c in report.causes}
        self.at: dict[str, list[Answer]] = defaultdict(list)
        for answer in report.answers:
            if answer.current:
                self.at[answer.place].append(answer)
        self.wrong: dict[str, list[Finding]] = defaultdict(list)
        for item in report.findings:
            for ident in item.answers:
                self.wrong[ident].append(item)
        self.topics = self._topics(f for f in report.findings if f.outstanding)
        self.settled = self._topics(f for f in report.findings if not f.outstanding)

    # Order and groups ----------------------------------------------------------------------------------------------

    def _order(self, item: Finding) -> tuple[Any, ...]:
        first = self.places[item.places[0]]
        return SEVERITIES.index(item.severity), OWNERS.index(item.owner), first.spot.source, first.spot.path, first.spot.start_line or 0, item.id

    def _topics(self, items: Iterable[Finding]) -> list[Topic]:
        found: dict[tuple[Any, ...], Topic] = {}
        for item in sorted(items, key=self._order):
            found.setdefault((item.owner, item.severity, item.status, item.since, item.judged, *explained(self.answers, item)), Topic()).findings.append(item)
        return sorted(found.values(), key=lambda t: (self.report.doubted(t.first), SEVERITIES.index(t.first.severity), OWNERS.index(t.first.owner), -len(t.places), self._order(t.first)))

    # Words ----------------------------------------------------------------------------------------------------------

    def named(self, group: str, value: str) -> Inline:
        return self.words.name(group, value) or Name(value)

    def told(self, text: str) -> Text:
        """A sentence of the tool. It is shown as an English quotation if this language has no words for it."""
        told: Text = (Name(text),) if self.language == "en" else pieces(text) or (Quote(text, "en"),)
        if (self.language == "en" or isinstance(told[0], Quote)) and (named := pages(text)):  # A reason that was stored earlier can name a command alone. Who reads it may only know the window.
            return (*told, " (", *self.words("in the window", page=joined(((self.named("window", x),) for x in named), self.comma)), ")")
        return told

    def command(self, typed: str, page: str) -> Text:
        """A command, and beside it where the window does the same. Who reads a report may never have seen a terminal."""
        return (Code(typed), " (", *self.words("in the window", page=self.named("window", page)), ")")

    def date(self, moment: str | None) -> Inline:
        return Name(moment[:10]) if moment else "–"

    def moment(self) -> Inline:
        text = self.report.moment
        return Name(f"{text[:10]} {text[11:16]} UTC")

    def severity(self, value: str) -> Inline:
        return Mark(str(self.named("severity", value)), TONES[value])

    def scope(self, item: Scope) -> Text:
        parts: list[Text] = [(Name(f"{k} {', '.join(v)}"),) for k, v in sorted(item.dims.items())]
        if item.effective_from:
            parts.append(self.words("from", date=Name(item.effective_from.removesuffix("T00:00:00Z"))))
        if item.effective_to:
            parts.append(self.words("until", date=Name(item.effective_to.removesuffix("T00:00:00Z"))))
        return joined(parts, self.comma)

    def where(self, item: Place) -> Text:
        return self.spot(item.spot)

    def spot(self, item: Spot, exact: bool = False) -> Text:
        """The document, and the place in it in words. The exact place stands behind them where somebody looks it up."""
        file = f"{item.source}/{item.path}" if item.path else item.source
        stored = item.label().removeprefix(file)
        said = inside(stored.strip(), self.language) if stored else None
        return (Code(item.label()),) if said is None else (Code(file), self.comma, said, *((" (", Code(item.inside), ")") if exact and item.inside else ()))

    def about(self, item: Place, size: int = 140) -> Text:
        """The statement itself, or the two pages that belong together."""
        if item.kind == "statement":
            return (Quote(shorten(item.text, size), item.language), *((" (", self.named("lost", item.today.became), ")") if item.today else ()))
        return self.words("page as written" if item.kind == "page" else "version as original", page=Code(item.spot.path))

    def difference(self, item: Difference, size: int = 90) -> Text:
        place = self.places[item.place]
        sides = [Quote(shorten(text, size), language) for text, language in ((item.written, self.original(place)), (item.shown, place.language)) if text]
        arrow = " ← " if self.words.column else " → "
        return (*((self.named("difference", item.kind),) + (((": ",) + joined(((x,) for x in sides), arrow)) if sides else ())),)

    def original(self, place: Place) -> str:
        """The language of the page that this one is compared with."""
        if place.kind == "page":
            return place.language
        other = self.places.get(place.translation_of or "")
        return other.language if other else ""

    def title(self, items: list[Finding], size: int = 140) -> Text:
        """What is wrong, in the words of the reader's own language if one of the places has them."""
        first = items[0]
        if first.differences:
            return self.difference(first.differences[0], size // 2)
        if first.type not in VALUES["type"] or first.origin:
            return (Name(shorten(first.title, size)),)
        shown = [self.places[p] for f in items for p in f.places]
        found = dict.fromkeys(self.words.value(e.observed) for e in self.cited(self.answers[a] for f in items for a in f.answers) if e.observed)
        best = self.about(next((p for p in shown if p.language == self.language), shown[0]), size)
        return (*best, " ", *self.words("instead", value=joined(list(found)[:2], self.comma))) if found else best

    def cited(self, answers: Iterable[Answer]) -> list[Proof]:
        return [self.proofs[e] for e in dict.fromkeys(e for a in answers for e in a.evidence)]

    def found(self, answers: Iterable[Answer], links: bool = True) -> Text:
        """What the evidence shows, with the way to it."""
        rows = []
        for item in self.cited(answers)[:FEW]:
            place: Text = self.spot(item.spot)
            place = (Link(place, anchor("e", item.id)),) if links else place
            rows.append((*self.words.value(item.observed), " ", *place) if item.observed and item.observed.form != "nothing" else place)
        return joined(rows, self.semicolon)

    def tags(self, findings: Iterable[Finding] = (), answer: Answer | None = None, places: Iterable[str] = ()) -> Mapping[str, tuple[str, ...]]:
        """What a row can be filtered by."""
        found: dict[str, dict[str, None]] = defaultdict(dict)
        for item in findings:
            for name, value in (("severity", item.severity), ("owner", item.owner), ("status", item.status), ("since", item.since), *(("question", q) for q in item.questions)):
                if value:
                    found[name][value] = None
        if answer:
            found |= {"question": {answer.question: None}, "verdict": {answer.verdict: None}}
        for ident in places:
            found["source"][self.places[ident].spot.source] = found["language"][self.places[ident].language] = None
        return {k: tuple(v) for k, v in found.items()}

    def hides(self, detail: str, *columns: int) -> tuple[int, ...]:
        """The columns to leave out if a report for others does not hold this detail."""
        return columns if self.report.hides(detail) else ()

    # Parts -----------------------------------------------------------------------------------------------------------

    def opening(self) -> list[Block]:
        report, w = self.report, self.words
        blocks: list[Block] = [Paragraph(w("state", moment=self.moment()), "note")]
        if report.baseline:
            blocks.append(Paragraph(w("kept", baseline=Code(report.baseline.id), date=self.date(report.baseline.created_at)), "note"))
            blocks += self.approval(report.baseline)
        if report.shown_to:
            blocks.append(self.rights())
        if report.shared:
            blocks.append(self.audience())
        if report.selection:
            chosen = joined(((w.name("property", k) or k, ": ", *joined(((self._choice(k, x),) for x in values), self.comma)) for k, values in report.selection.items()), self.semicolon)
            left = joined(((w.name("row", k) or k, " ", str(n)) for k, n in report.left_out.items()), self.comma) or w("nothing left")
            blocks.append(Paragraph(w("selected", selection=chosen, left=left), "warning"))
        if report.unjudged:
            blocks.append(Paragraph(w("not judged", number=str(report.unjudged), whole=str(report.count("outstanding"))), "warning"))
        blocks.append(Paragraph(w("complete" if report.whole else "waiting" if report.complete else "incomplete"), "plain" if report.whole else "warning"))
        return blocks

    def rights(self) -> Paragraph:
        """Whose rights decided what was evaluated."""
        return Paragraph(self.words("shown to", names=joined(((Name(x),) for x in self.report.shown_to), self.comma)), "note")

    def audience(self) -> Paragraph:
        """Whom this version is for and what it leaves out."""
        shared = self.report.shared
        names = joined(((self.named("hidden", x),) for x in shared.hidden), self.comma)
        return Paragraph(self.words("for", audience=Name(shared.audience)) + ((". ", *self.words("hidden", details=names)) if names else ()), "note")

    def approval(self, state: State) -> Iterator[Block]:
        """What the approval says, and what became of it."""
        if (item := state.approval) is None:
            return
        w, ends = self.words, {"until": self.date(item.until)} if item.until else {}
        said = [w(APPROVED[state.label], date=self.date(item.at), **ends), *([w("approved by", name=Name(item.by))] if item.by else [])]
        if item.standing != "current":
            said.append(w("taken back", date=self.date(item.revoked_at)) if item.revoked_at else w("superseded"))
        if item.reason:
            said.append(w("reason given", reason=self.told(item.reason)))
        yield Paragraph(joined(said, " "), "note" if item.standing == "current" else "warning")

    def _choice(self, name: str, value: str) -> Inline:
        return self.named(name, value) if name in VALUES else Name(value)

    def link(self, parts: Text, target: str, brief: bool) -> Text:
        return (Link(parts, target, detailed=brief),)

    def _judged(self, by: str) -> Inline:
        """Who said it. What only a rule said is no fact while the judge has the last word."""
        return self.named("judged", "none" if by == "rules" and self.report.judge else by)

    def _by(self, item: Finding) -> list[Text]:
        """The same beside one finding. Without the judge nothing is added to what a rule or a person said."""
        return [(self._judged(item.judged),)] if self.report.doubted(item) or item.judged == "ai" or self.report.judge and item.outstanding else []

    def matrix(self, brief: bool) -> list[Block]:
        """Outstanding findings by side and severity. Each number leads to its rows."""
        w, count = self.words, Counter((f.owner, f.severity) for f in self.report.findings if f.outstanding)
        if not count:
            return [Paragraph(w("clean"), "lead")]
        shown = [s for s in SEVERITIES if any(k[1] == s for k in count)]
        rows = []
        for owner in (o for o in OWNERS if any(k[0] == o for k in count)):
            cells = [self.link((str(n),), f"g-{owner}-{s.casefold()}", brief) if (n := count[owner, s]) else ("–",) for s in shown]
            total = sum(n for (o, _), n in count.items() if o == owner)
            rows.append(Row(((self.named("owner", owner),), *cells, self.link((str(total),), f"g-{owner}", brief), (self.named("action", owner),))))
        rows = [] if self.report.hides("owners") else rows
        rows.append(Row((w("total"), *(self.link((str(sum(n for (_, x), n in count.items() if x == s)),), f"g-{s.casefold()}", brief) for s in shown), self.link((str(sum(count.values())),), "findings", brief), ())))
        size = len(shown)
        table = Table((w("who acts"), *((self.severity(s),) for s in shown), w("total"), w("to do")), tuple(rows), widths=(20, *(9,) * (size + 1), 80 - 9 * (size + 1)), totals=True, numbers=tuple(range(1, size + 2)))
        fixed = sum(f.status == "awaiting_verification" for f in self.report.findings)
        return [drop(table, self.hides("owners", 0, size + 2)), *([Paragraph(w("corrected of these", number=str(fixed)), "note")] if fixed else [])]

    def figures(self, brief: bool) -> Block:
        """What was looked at and with which result, what is open and what changed."""
        w, report = self.words, self.report
        verdicts = report.total("answers", "verdict").counts
        opened = report.total("open", "kind").counts
        became = Counter(f.became for f in report.findings if f.earlier)
        carried = report.total("answers", "basis").counts.get("imported", 0)
        rows = [(w("affected"), self.link((str(report.count("affected")),), "findings", brief)),
                *([(w("earlier audit"), joined(((self.named("became", k), " ", *self.link((str(became[k]),), "earlier", brief)) for k in BECAME if became[k]), " · "))] if became else []),
                (w("answers"), joined(((self.named("verdict", v), " ", *self.link((str(verdicts[v]),), f"v-{v}", brief)) for v in VERDICTS if v in verdicts), " · ") + ((". ", *w("carried", number=carried)) if carried else ()) or ("0",)),
                *([] if report.hides("open") else [(w("unknown"), joined(((self.named("open", k), " ", *self.link((str(opened[k]),), f"o-{k}", brief)) for k in OPEN_KINDS if k in opened), " · ") or w("open none"))])]
        if report.judge or report.total("answers", "basis").counts.get("judged") or any(f.judged == "ai" for f in report.findings):
            for name, table, by, group in (("judged by", "outstanding", "judged", "judged"), ("answered by", "answers", "basis", "basis")):
                if (counts := report.total(table, by).counts):
                    rows.append((w(name), joined(((self._judged(k) if group == "judged" else self.named(group, k), f" {n}") for k, n in counts.items()), " · ")))
        for table, by, group, order in (("causes", "status", "cause", LIVE), ("decisions", "kind", "decision", DECISIONS)):
            if report.count(table):
                counts = report.total(table, by).counts
                rows.append((w(table), (*self.link((str(report.count(table)),), table, brief), ": ", *joined(((self.named(group, s), f" {counts[s]}") for s in order if s in counts), " · "))))
        if report.since:
            told = report.total("changes", "since").counts
            rows.append((w("changed since", date=self.date(report.since.created_at)),
                         joined(((self.named("since", s), " ", *self.link((str(told[s]),), "changes", brief)) for s in SINCE if s in told), " · ") or w("unchanged", date=self.date(report.since.created_at))))
            told = {k: n for k, n in report.total("causes", "since").counts.items() if k != NONE}
            if told:
                rows.append((w("causes since"), joined(((self.named("changed cause", k), f" {n}") for k, n in told.items()), " · ")))
        return Facts(tuple(rows))

    def urgent(self) -> list[Block]:
        """The gravest problems, each with the way to its explanation. What the documents say right by now comes last, because it only waits for its verification."""
        corrected = lambda t: all(f.status == "awaiting_verification" for f in t.findings)  # noqa: E731
        ranked = sorted(self.topics, key=lambda t: (corrected(t), self.report.doubted(t.first), SEVERITIES.index(t.first.severity), -len(t.places), self._order(t.first)))
        if not ranked:
            return []
        rows = tuple(Row(((self.severity(t.first.severity),), (*self.link(self.title(t.findings, 100), anchor("c", t.first.id), True), *((" · ", self.named("status", t.first.status)) if corrected(t) else ()), *(x for y in self._by(t.first) for x in (" · ", *y))), self.link((str(len(t.places)),), anchor("c", t.first.id), True), (self.named("owner", t.first.owner),))) for t in ranked[:URGENT])
        w = self.words
        blocks: list[Block] = [Heading(2, w("urgent")), drop(Table((w("severity"), w("problem"), w("places"), w("who acts")), rows, widths=(12, 58, 10, 20), numbers=(2,)), self.hides("owners", 3))]
        if len(ranked) > URGENT:
            blocks.append(Paragraph(self.link(w("more", number=len(ranked) - URGENT), "details", True), "note"))
        return blocks

    def sources(self, few: int = 0) -> list[Block]:
        w, rows = self.words, []
        for s in self.report.sources[:few or None]:
            tone = {"complete": "good", "missing": "open"}.get(s.completeness, "medium")
            cells: list[Text] = [(Code(s.name),), (self.named("role", s.role),), (Code(shorten(s.revision, 24)),) if s.revision and few else (Code(s.revision),) if s.revision else ("–",), (self.date(s.captured_at),),
                                 (Mark(str(self.named("completeness", s.completeness)), tone),)]
            if not few:
                cells += [(str(s.files),), self.scope(s.scope) or ("–",), (self.named("approval", s.approval),)]
            rows.append(Row(tuple(cells), (anchor("s", s.name),) if not few else ()))
        columns = [w("source"), w("role"), w("revision"), w("captured"), w("coverage")] + ([] if few else [w("files"), w("scope"), w("approval")])
        table = Table(tuple(columns), tuple(rows), widths=(18, 24, 28, 15, 15) if few else (13, 16, 22, 11, 11, 7, 12, 8), numbers=() if few else (5,))
        blocks: list[Block] = [Heading(2, w("sources"), "" if few else "sources"), drop(table, (*self.hides("revisions", 2, 3, *(() if few else (5,))), *(() if few else self.hides("scopes", 6))))]
        if few and len(self.report.sources) > few:
            blocks.append(Paragraph(self.link(w("more sources", number=len(self.report.sources) - few), "sources", True), "note"))
        return blocks

    def limits(self, brief: bool) -> list[Block]:
        w = self.words
        rows = [w("limit shared" if self.report.shared else "limit sources"), w("limit support"), *([w("limit judge")] if any(a.basis == "judged" for a in self.report.answers) or any(f.judged == "ai" for f in self.report.findings) else []), *([] if brief or self.report.hides("owners") else [w("limit owner")]), *([] if brief else [w("limit rules", engine=Code(self.report.engine), release=Name(self.report.release))])]
        return [Heading(2, w("limits"), "" if brief else "limits"), Items(tuple(rows))]

    def shared_causes(self) -> list[Block]:
        """Each cause once, with what people do about it. Findings without a common cause are not repeated here."""
        w, rows = self.words, []
        found: dict[str | None, list[Finding]] = {}
        for finding in sorted(self.report.findings, key=self._order):
            found.setdefault(finding.cause, []).append(finding)
        live = [(c, found.get(c.id, [])) for c in self.report.causes if c.status in LIVE and c.findings]
        for item, members in sorted(live, key=lambda x: (x[0].status == "resolved", *(self._order(x[1][0]) if x[1] else ()))):  # What still needs somebody comes first.
            places = list(dict.fromkeys(p for f in members for p in f.places))  # The same report has the same bytes, whatever order a set has.
            done, cell = item.correction, ("–",)
            if done:
                people = [w("done by", role=self.named("part", k), name=Name(name)) for k in PARTS if (name := getattr(done, k))]
                left = [w("still open", number=str(len(done.outstanding)))] if done.outstanding else []
                cell = joined([(self.named("correction", done.status),), *people, *left], " · ")
            state = (self.named("cause", item.status),) + ((" · ", self.named("changed cause", item.since)) if item.since else ())
            rows.append(Row((self.link((Name(shorten(item.title, 140)),), anchor("f", members[0].id), False) if members else (Name(shorten(item.title, 140)),), (self.named("owner", item.owner),), state, (str(len(places)),), cell),
                            (anchor("k", item.id),), self.tags(members, places=places), item.id))
        if not rows:
            return []
        table = Table((w("cause"), w("who acts"), w("status"), w("places"), w("correction")), tuple(rows), widths=(38, 13, 14, 9, 26), numbers=(3,))
        return [Heading(2, w("causes"), "causes"), Paragraph(w("causes intro"), "note"), drop(table, self.hides("owners", 1))]

    def next_steps(self) -> list[Block]:
        """What only a person can decide, and with which command."""
        w, rows = self.words, []
        if self.report.hides("open") or self.report.hides("remarks"):
            return []
        steps = list(decisions(self.report))
        blocks: list[Block] = [Heading(2, w("decisions"), "decisions")]
        if not steps:
            return [*blocks, Paragraph(w("decisions none"))]
        for step in sorted(steps, key=lambda s: (DECISIONS.index(s.kind), min(map(self._order, s.findings)))):
            found = sorted(step.findings, key=self._order)
            title = (Name(shorten(step.cause.title, 140)),) if step.cause else self.title(found, 110)
            rows.append(Row(((self.named("decision", step.kind),), self.link(title, anchor("f", found[0].id), False), (str(len(found)),), (self.named("owner", step.owner),), w(STEPS[step.kind][0], command=self.command(*STEPS[step.kind][1:]))),
                            tags=self.tags(found, places=[p for f in found for p in f.places]), ident=found[0].id))
        return [*blocks, drop(Table((w("decision"), w("problem"), w("findings"), w("who acts"), w("to do")), tuple(rows), widths=(16, 34, 9, 13, 28), numbers=(2,)), self.hides("owners", 3))]

    def changes(self) -> list[Block]:
        w, report = self.words, self.report
        blocks: list[Block] = [Heading(2, w("changes"), "changes")]
        moved = [f for f in report.findings if f.since]
        if report.since is None or not moved:
            return [*blocks, Paragraph(w("not compared") if report.since is None else w("unchanged", date=self.date(report.since.created_at)))]
        blocks.append(Paragraph((*w("changed since", date=self.date(report.since.created_at)), " ", Code(report.since.id)), "note"))
        rows = tuple(Row(((self.named("since", f.since),), self.link(self.title([f]), anchor("f", f.id), False), (self.named("owner", f.owner),), self.told(f.reason) if f.reason else ("–",)), tags=self.tags([f], places=f.places), ident=f.id)
                     for f in sorted(moved, key=lambda f: (SINCE.index(f.since), self._order(f))))
        return [*blocks, drop(Table((w("change"), w("problem"), w("who acts"), w("reason")), rows, widths=(16, 44, 14, 26)), self.hides("owners", 2))]

    # Findings ----------------------------------------------------------------------------------------------------------

    def findings(self) -> list[Block]:
        w = self.words
        blocks: list[Block] = [Heading(2, w("findings"), "findings")]
        outstanding = [f for t in self.topics for f in t.findings]
        if not outstanding:
            blocks.append(Paragraph(w("clean")))
        else:
            rows, seen = [], set()
            for topic in self.topics:
                for item in topic.findings:
                    for number, ident in enumerate(item.places):
                        place = self.places[ident]
                        marks = [x for x in ((anchor("f", item.id),) if number == 0 else ()) + (f"g-{item.owner}", f"g-{item.severity.casefold()}", f"g-{item.owner}-{item.severity.casefold()}") if x not in seen]
                        seen.update(marks)
                        rows.append(Row(((self.severity(item.severity),), (self.named("owner", item.owner),), self.link(self._row_title(item, place), anchor("c", topic.first.id), False), self.where(place), (self.named("status", item.status), *(x for y in self._by(item) for x in (" · ", *y)))),
                                        tuple(marks), self.tags([item], places=[ident]), item.id))
            blocks += [Paragraph(w("findings intro"), "note"), drop(Table((w("severity"), w("who acts"), w("statement"), w("place"), w("status")), tuple(rows), widths=(11, 14, 38, 25, 12)), self.hides("owners", 1)),
                       Heading(2, w("details"), "details"), *([] if self.language == "en" else [Paragraph(w("tool words"), "note")])]
            blocks += [self.card(t) for t in self.topics]
        if self.settled:
            rows = [Row(((self.named("status", f.status),), self.link(self.title([f]), anchor("c", t.first.id), False), joined((self.where(self.places[p]) for p in f.places[:FEW]), self.semicolon), self.told(f.reason) if f.reason else ("–",)),
                        (anchor("f", f.id),), self.tags([f], places=f.places), f.id) for t in self.settled for f in t.findings]
            blocks += [Heading(2, w("settled"), "settled"), Paragraph(w("settled intro"), "note"), Table((w("status"), w("statement"), w("place"), w("reason")), tuple(rows), widths=(14, 36, 24, 26))]
            blocks += [self.card(t) for t in self.settled]
        return blocks

    def _row_title(self, item: Finding, place: Place) -> Text:
        if item.differences:
            return self.difference(next((d for d in item.differences if d.place == place.id), item.differences[0]), 70)
        return self.about(place, 110)

    def card(self, topic: Topic) -> Card:
        w, first = self.words, topic.first
        blocks: list[Block] = [self._standing(first)]
        blocks += self._where(topic) + self._became(topic) + self._differences(topic) + self._words(topic)
        facts: list[tuple[Text, Text]] = []
        told = list(dict.fromkeys(f.detail for f in topic.findings if f.detail))
        for text in [x for x in told if not any(y != x and y.startswith(x) for y in told)][:FEW]:
            facts.append((w("explanation"), self.told(text)))
        for text in dict.fromkeys(f.impact for f in topic.findings):
            if text or not self.report.shared:
                facts.append((w("impact"), self.told(text) if text else w("unrated")))
        facts += [(w("fix"), self.told(text)) for text in dict.fromkeys(f.fix for f in topic.findings if f.fix)]
        facts += [(w("reason"), self.told(text)) for text in dict.fromkeys(f.reason for f in topic.findings if f.reason)]
        if first.cause and first.cause in self.causes:
            cause = self.causes[first.cause]
            why = [] if cause.mechanism in told else [cause.mechanism]  # It may stand above already.
            facts.append((w("cause"), joined((self.told(x) for x in (cause.title, *why)), ". ")))
            if cause.correction and cause.correction.reason:
                facts.append((w("correction"), (self.named("correction", cause.correction.status), ": ", *self.told(cause.correction.reason))))
        blocks.append(Facts(tuple(facts)))
        blocks += self._also(topic) + self._evidence(topic) + self._history(topic)
        advise = first.outstanding and not any(map(self.report.hides, ("owners", "explanations")))
        settle = w("verify") if first.status == "awaiting_verification" else ((self.named("action", first.owner), " ") + w("check again", command=self.command("kazproof watch", "check")))
        blocks.append(Facts((*(((w("next"), settle),) if advise else ()), (w("reference"), joined(((Code(f.id),) for f in topic.findings), " ")))))
        return Card(self.title(topic.findings), tuple(blocks), anchor("c", first.id), TONES[first.severity], tuple(f.id for f in topic.findings), self.tags(topic.findings, places=topic.places))

    def _standing(self, item: Finding) -> Block:
        parts: list[Text] = [(self.severity(item.severity),), *([] if self.report.hides("owners") else [(Strong((self.named("owner", item.owner),)),)]), (self.named("status", item.status),), *self._by(item), joined(((self.named("question", q),) for q in item.questions), self.comma)]
        if item.type not in VALUES["type"] and "/" not in item.type:
            parts.append((Name(item.type),))
        if item.since:
            parts.append((self.named("since", item.since),))
        return Paragraph(joined(parts, " · "), "note")

    def _where(self, topic: Topic) -> list[Block]:
        w, rows = self.words, []
        for item in topic.findings:
            for ident in item.places:
                place, mine = self.places[ident], [self.answers[a] for a in item.answers if self.answers[a].place == ident]
                rows.append(Row((self.where(place), (self.named("language", place.language),), self.scope(place.scope) or ("–",), w.value(place.stated) if place.stated else self.about(place, 90), self.found(mine) or ("–",)), ident=item.id))
        return [drop(Table((w("place"), w("language"), w("scope"), w("stated"), w("observed")), tuple(rows), widths=(26, 11, 15, 20, 28)), (*self.hides("scopes", 2), *self.hides("evidence", 4)))]

    def _became(self, topic: Topic) -> list[Block]:
        """What an earlier audit had read, and what stands there now. Nobody judges anything here."""
        w, rows = self.words, []
        for item in topic.findings:
            for x in item.earlier:
                place = self.places[x.place]
                rows.append(Row(((Name(item.origin),) if item.origin else ("–",), self.where(place), (Quote(shorten(x.said, 400), place.language),), self.today(x.now, place)), ident=item.id))
        if not rows:
            return []
        table = Table((w("old number"), w("place"), w("audit read"), w("today")), tuple(rows), widths=(12, 20, 32, 36))
        return [Heading(4, w("became")), drop(table, () if any(f.origin for f in topic.findings) else (0,))]

    def today(self, now: Today, place: Place, size: int = 400) -> Text:
        """What became of a sentence that somebody recorded, with the words of today."""
        said = (self.named("became", now.became),)
        if not now.text:
            return said
        where = self.words("in a longer one" if now.became == "unread" else "their correction" if now.corrected else "most similar" if now.near else "same value" if now.valued else "at its line", line=now.line or "–")
        return (*said, ". ", *where, ": ", Quote(shorten(now.text, size), place.language))

    def earlier(self) -> list[Block]:
        """Every finding of an earlier audit by its own number, with what became of it."""
        w, rows = self.words, []
        for item in sorted((f for f in self.report.findings if f.earlier), key=lambda f: (f.audit or "", numbered(f.origin or ""), f.id)):
            first = next(x for x in item.earlier if x.now.became == item.became)
            place, target = self.places[first.place], anchor("f", item.id)
            rows.append(Row(((Name(item.origin),) if item.origin else ("–",), self.link((Name(shorten(item.title, 140)),), target, False), (*self.where(place), *((" ", *w("and more", number=len(item.earlier) - 1)) if len(item.earlier) > 1 else ())), self.today(first.now, place, 160), (self.named("status", item.status),)),
                            tags=self.tags([item], places=item.places), ident=item.id))
        if not rows:
            return []
        table = Table((w("old number"), w("problem"), w("place"), w("became"), w("status")), tuple(rows), widths=(10, 26, 20, 32, 12))
        return [Heading(2, w("earlier audit"), "earlier"), Paragraph(w("earlier intro"), "note"), drop(table, () if any(f.origin for f in self.report.findings) else (0,))]

    def _differences(self, topic: Topic) -> list[Block]:
        w, rows = self.words, []
        several = len(topic.places) > 1

        def side(text: str, line: int | None, language: str) -> Text:
            return (*((Quote(shorten(text, 400), language),) if text else ("–",)), *((" (", *w("line", line=line), ")") if line else ()))
        for item in (d for f in topic.findings for d in f.differences):
            place = self.places[item.place]
            label = ((self.named("difference", item.kind),) + ((" (", *w("view", view=Name(item.view)), ")") if item.view else ()))
            rows.append(Row((label, side(item.written, item.line, self.original(place)), side(item.shown, item.shown_line, place.language), *((self.where(place),) if several else ()))))
        if not rows:
            return []
        page = self.places[topic.places[0]].kind == "page"
        columns = (w("kind"), w("written" if page else "original"), w("shown" if page else "version"), *((w("place"),) if several else ()))
        return [Heading(4, w("differences")), Table(columns, tuple(rows), widths=(18, 30, 30, 22) if several else (20, 40, 40))]

    def _words(self, topic: Topic) -> list[Block]:
        """The old and the new words of the correction, and how far it got."""
        w, cause = self.words, self.causes.get(topic.first.cause or "")
        found = {x.place: x for x in cause.correction.words} if cause and cause.correction else {}
        rows = [Row((self.where(place), (Quote(x.before, place.language),) if x.before else ("–",), (Quote(x.after, place.language), *((" ", *w("still left")) if place.id in cause.correction.outstanding else ())))) for ident in topic.places if (x := found.get(ident)) for place in [self.places[ident]]]
        if not rows:
            return []
        return [Heading(4, (*w("reworded"), ": ", self.named("correction", cause.correction.status))), Table((w("place"), w("words before"), w("words after")), tuple(rows), widths=(24, 38, 38))]

    def _also(self, topic: Topic) -> list[Block]:
        """Other answers about the same places. The side that has to act can follow from them."""
        w, own = self.words, {a for f in topic.findings for a in f.answers}
        rows = {}
        for ident in topic.places:
            for answer in self.at[ident]:
                if answer.id not in own:
                    row = ((self.named("question", answer.question),), (self.named("verdict", answer.verdict), *((" (", self.named("basis", answer.basis), ")") if answer.basis in ("imported", "judged") else ())), self.found([answer]) or ("–",))
                    rows.setdefault(row, Row(row))
        return [Heading(4, w("also decided")), Table((w("question"), w("answer"), w("evidence")), tuple(list(rows.values())[:FEW]), widths=(35, 25, 40))] if rows else []

    def _evidence(self, topic: Topic) -> list[Block]:
        shown = [p for p in self.cited(self.answers[a] for f in topic.findings if not f.differences for a in f.answers) if p.excerpt.strip()]
        return [x for p in shown[:FEW] for x in (Paragraph((*self.words("excerpt"), ": ", Link(self.spot(p.spot), anchor("e", p.id))), "note"), Excerpt(p.excerpt))]

    def _history(self, topic: Topic) -> list[Block]:
        w = self.words
        rows = [Row(((self.date(s.at),), (self.named("status", s.status),), (Name(s.actor) if s.actor else "–",), self.told(s.reason) if s.reason else ("–",)), ident=f.id) for f in topic.findings for s in f.history]
        return [Heading(4, w("history")), Table((w("date"), w("status"), w("person"), w("reason")), tuple(rows), widths=(14, 24, 16, 46))] if rows else []

    # What is open, and everything that was looked at -------------------------------------------------------------------------

    def open_rows(self) -> list[Block]:
        w, report = self.words, self.report
        blocks: list[Block] = [Heading(2, w("open"), "open")]
        if report.hides("open"):
            return []
        if not report.open:
            return [*blocks, Paragraph(w("open none"))]
        for kind in OPEN_KINDS:
            chosen = [o for o in report.open if o.kind == kind]
            if not chosen:
                continue
            blocks += [Heading(3, (self.named("open", kind), f" ({len(chosen)})"), f"o-{kind}"), Paragraph((self.named("settles", kind),), "plain" if kind in HARMLESS else "note")]
            blocks.append(Table((w("statement"), w("place"), w("question"), w("why open")), Later(chosen, self._open_row, self._open_tags), widths=(32, 22, 14, 32)))
        return blocks

    def _open_tags(self, item: Open) -> Mapping[str, tuple[str, ...]]:
        place = self.places.get(item.place or "")
        return {**(self.tags(places=[place.id]) if place else {"source": (item.spot.source,)}), **({"question": (item.question,)} if item.question else {})}

    def _open_row(self, item: Open) -> Row:
        place = self.places.get(item.place or "")
        what: Text = self.about(place, 160) if place else (Quote(shorten(item.text, 160)),) if item.text else ("–",)
        return Row((what, self.spot(item.spot, exact=True), (self.named("question", item.question),) if item.question else ("–",), self.told(item.reason) if item.reason else ("–",)), tags=self._open_tags(item), ident=item.id)

    def statements(self) -> list[Block]:
        w, report = self.words, self.report
        blocks: list[Block] = [Heading(2, w("statements"), "statements"), Paragraph(w("statements intro"), "note")]
        current = [a for a in report.answers if a.current]
        order = {p.id: n for n, p in enumerate(report.places)}
        for verdict in VERDICTS:
            chosen = sorted((a for a in current if a.verdict == verdict), key=lambda a: (order[a.place], a.question))
            if not chosen:
                continue
            blocks.append(Heading(3, (self.named("verdict", verdict), f" ({len(chosen)})"), f"v-{verdict}"))
            blocks.append(Table((w("statement"), w("place"), w("question"), w("evidence"), w("basis")), Later(chosen, self._answer_row, lambda x: self.tags(answer=x, places=[x.place])), widths=(32, 20, 14, 22, 12)))
        silent = [p for p in report.places if p.standing in STANDINGS]
        if silent:
            blocks.append(Heading(3, (*w("without answer"), f" ({len(silent)})"), "without"))
            rows = Later(sorted(silent, key=lambda p: (STANDINGS.index(p.standing), order[p.id])), lambda p: Row(((self.named("standing", p.standing),), self.about(p), self.spot(p.spot, exact=True)), tags=self.tags(places=[p.id]), ident=p.id),
                         lambda p: self.tags(places=[p.id]))
            blocks.append(Table((w("reason"), w("statement"), w("place")), rows, widths=(26, 46, 28)))
        return blocks

    def _answer_row(self, item: Answer) -> Row:
        w, place = self.words, self.places[item.place]
        what = self.about(place)
        if wrong := self.wrong.get(item.id):
            what = self.link(what, anchor("f", wrong[0].id), False)
        basis = w("by", basis=(self.named("basis", item.basis),), person=Name(item.actor)) if item.basis != "verified" and item.actor else (self.named("basis", item.basis),)
        before = (" (", *w("before", verdict=(self.named("verdict", item.before),)), ")") if item.before and item.before != item.verdict else ()
        return Row((what, self.spot(place.spot, exact=True), (self.named("question", item.question),), self._why(item), (*basis, *before)), tags=self.tags(answer=item, places=[place.id]), ident=item.id)

    def _why(self, item: Answer) -> Text:
        """The evidence, and what a person wrote about it."""
        parts = [x for x in (self.found([item]), self.told(item.reason) if item.reason else ()) if x]
        return joined(parts[:1] if item.basis == "verified" else parts, " – ") or ("–",)

    def evidence(self) -> list[Block]:
        w, captures = self.words, {s.snapshot: s for s in self.report.sources}
        if not self.report.proofs:
            return []
        rows = []
        for item in sorted(self.report.proofs, key=lambda p: (p.spot.source, p.spot.path, p.spot.start_line or 0, p.id)):
            capture = captures.get(item.snapshot)
            shown = w.value(item.observed) if item.observed else ()
            excerpt: Text = (Code(shorten(item.excerpt, 300)),) if item.excerpt.strip() else ("–",)
            limits = joined((self.told(x) for x in item.limitations), " ") or ("–",)
            rows.append(Row((self.spot(item.spot, exact=True), shown or ("–",), excerpt, limits, (Code(shorten(capture.revision, 24)),) if capture and capture.revision else (Code(item.snapshot),)), (anchor("e", item.id),),
                            {"source": (item.spot.source,)}, item.id))
        return [Heading(2, w("evidence"), "evidence"), Paragraph(w("evidence intro"), "note"), Table((w("place"), w("observed"), w("excerpt"), w("limitations"), w("capture")), tuple(rows), widths=(22, 16, 30, 16, 16))]

    # Whole documents ------------------------------------------------------------------------------------------------------------

    def choices(self, blocks: Iterable[Block]) -> tuple[Choice, ...]:
        used: dict[str, set[str]] = defaultdict(set)
        for block in blocks:
            for tags in marked(block.rows) if isinstance(block, Table) else ():
                for name, values in tags.items():
                    used[name].update(values)
        order = {"severity": SEVERITIES, "owner": OWNERS, "since": SINCE, "verdict": VERDICTS}
        found = []
        for name in FILTERS:
            if len(used[name]) > 1:
                chosen = sorted(used[name], key=lambda v: (order[name].index(v) if name in order else 0, v))
                found.append(Choice(name, self.words.name("property", name) or name, tuple((v, self._label(name, v)) for v in chosen)))
        return tuple(found)

    def _label(self, name: str, value: str) -> str:
        found = self._choice(name, value)
        return found if isinstance(found, str) else found.text

    def brief(self) -> Document:
        w = self.words
        blocks = [*self.opening(), Heading(2, w("outstanding")), *self.matrix(True), self.figures(True), *self.urgent(), *self.sources(FEW_SOURCES), *self.limits(True)]
        return Document(self.language, self._title("brief"), True, tuple(blocks))

    def detailed(self) -> Document:
        w = self.words
        blocks = [*self.opening(), Heading(2, w("summary"), "summary"), *self.matrix(False), self.figures(False), *self.next_steps(), *self.shared_causes(), *self.findings(), *self.earlier(), *self.open_rows(), *self.changes(), *self.statements(), *self.evidence(), *self.sources(), *self.limits(False)]
        return Document(self.language, self._title("report"), False, tuple(blocks), self.choices(blocks), w.text("contents"), w.text("skip"))

    def _title(self, key: str) -> str:
        return "".join(x if isinstance(x, str) else x.text for x in self.words(key, project=Name(self.report.title)))
