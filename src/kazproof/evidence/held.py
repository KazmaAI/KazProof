"""Whether an answer that somebody gave still holds. A person or a judge read a sentence, its evidence and the rules that decide, and not how a version of kazproof read them.

So an answer holds as long as these are the same. If kazproof was updated since, what it reads differently in files that nobody changed is no change of the documents.
An earlier version wrote its own version into the key of an answer. That key is built again from the history, to see that nothing else differs.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..domain import records as r
from ..domain.errors import IntegrityError, InvalidInput, NotFound
from ..domain.scope import Scope
from ..domain.wire import digest, plain
from ..project import Rule
from ..storage.store import Store
from .authority import Authority, scope_key
from .links import DERIVED, PAIRED
from .view import View

RUNS = ("audit", "watch", "anchor")  # They keep the version, the rules and the captures that every decision until the next one rests on.
BEFORE = "assess-3."  # Versions that wrote themselves into the key of every answer.
PROGRAM = ("interface", "invocation")  # evidence that several files of a source define together
WHOLE = ("inventory", "absence")  # evidence that rests on many files of a source
WORKED_OUT = ("counterpart", *PROGRAM, *WHOLE)  # Nobody can read this in a file. A program works it out, and another version does it differently.
OTHER = "the scope, rules or effective dates changed"
UPDATED = "KazProof was updated and cannot tell any more whether the rules, the settings and the dates are the ones of this answer"


def surroundings(evidence: r.Evidence) -> dict[str, str]:
    """What the meaning of a passage depends on. The files behind a program only tell when to look again."""
    return {k: v for k, v in evidence.dependencies.items() if not k.startswith("file:")}


@dataclass(frozen=True)
class Row:
    """One piece of evidence of a statement, with everything that decides what it says."""

    selector: r.Selector
    binding: r.Binding
    evidence: r.Evidence | None
    source: r.SourceRecord
    scope: Scope
    at: str
    old: bool = False
    governing: tuple[r.Occurrence, r.Claim] | None = None
    text: str | None = None  # digest of what stands in a whole file

    @property
    def status(self) -> str:
        """A place that moved with unchanged content proves the same as before."""
        status = self.evidence.status if self.evidence else "unavailable"
        return "resolved" if status == "moved" else status

    @property
    def settings(self) -> list[Any]:
        return [self.source.name, self.source.role, self.source.approval]

    @property
    def holds(self) -> Any:
        return scope_key(self.scope, self.at)

    @property
    def said(self) -> list[Any]:
        """What a person decided about this link."""
        return [*([self.binding.agreed] if self.binding.agreed else []), *(["old"] if self.old else []), *([self.selector.limit] if self.selector.limit else [])]

    @property
    def around(self) -> Any:
        return plain(surroundings(self.evidence)) if self.evidence else None

    @property
    def ruled(self) -> list[Any]:
        """For a rule. Every version wrote it like this."""
        return [self.selector.id, self.binding.role, self.status, self.evidence.content_digest if self.evidence else None, self.around, *self.settings, self.holds, *self.said]

    @property
    def content(self) -> Any:
        """What somebody reads there."""
        if self.evidence is None or self.evidence.content_digest is None:
            return None
        if self.governing is not None:
            claim = self.governing[1]
            return [self.evidence.observed, *([claim.disposition] if "classified_by" in (claim.extra or {}) else [])]
        return self.text or self.evidence.content_digest

    @property
    def read(self) -> list[Any]:
        return [self.selector.id, self.binding.role, self.status, self.content, self.around, *self.settings, self.holds, *self.said]


@dataclass(frozen=True)
class Seen:
    """One question with everything that its answer rests on."""

    occurrence: r.Occurrence
    claim: r.Claim
    question: str
    rules: Any
    target: r.SourceRecord
    products: list[Scope]
    imported: str | None
    unsure: list[str]
    rows: list[Row]
    more: tuple[Any, ...] = ()  # what else decides, and only stands in the key if there is something

    @property
    def place(self) -> list[Any]:
        return [self.target.name, self.target.role, plain(self.target.scope)]

    @property
    def _products(self) -> list[Any]:
        return [[plain(s) for s in self.products]] if self.products else []

    def ruled(self, engine: str) -> str:
        """The key of a decision by rules. Another version can decide differently."""
        o, c = self.occurrence, self.claim
        statement = [c.text, *(plain(getattr(c, n)) for n in r.MATERIAL), list(c.context), o.source, o.edition, o.state]
        return digest([engine, statement, self.question, self.rules, self.place, [x.ruled for x in self.rows], self.imported, *self._products, *([["unsure", *self.unsure]] if self.unsure else []), *self.more])

    def read(self) -> str:
        """The key of an answer by somebody who read it."""
        o, c = self.occurrence, self.claim
        return digest(["read", [c.text, plain(c.scope), list(c.context), o.source, o.edition, o.state], self.question, self.rules, self.place, [x.read for x in self.rows], self.imported, *self._products, *self.more])


@dataclass(frozen=True)
class Verdict:
    """`reasons` say what changed since the answer. Without any, the same version decided and the records tell it."""

    holds: bool
    reasons: tuple[str, ...] = ()


@dataclass
class Held:
    """Compares what an answer rested on with what is there now. `then` builds what the evaluation of that time saw."""

    store: Store
    engine: str
    moment: str
    view: Callable[[str], View | None]
    old_view: Callable[[str], View]
    build: Callable[..., Seen]
    changed: Callable[..., tuple[str, ...]]
    runs: Iterable[Mapping[str, Any]] | None = None
    _runs: list[Mapping[str, Any]] | None = None
    _same: dict[tuple[str, str, int], bool] = field(default_factory=dict)
    _captures: dict[str, list[tuple[str, int]]] = field(default_factory=dict)

    # History ----------------------------------------------------------------------------------

    @property
    def evaluations(self) -> list[Mapping[str, Any]]:
        if self._runs is None:
            self._runs = list(evaluations(self.store) if self.runs is None else self.runs)
        return self._runs

    def run_at(self, event: int) -> Mapping[str, Any] | None:
        """The evaluation that an answer of this moment rests on."""
        return next((x for x in reversed(self.evaluations) if x["event"] <= event), None)

    def untouched(self, source: str, path: str | None, event: int) -> bool:
        """Whether a file has the same bytes as when an event was written, or without a path every file of the source."""
        name = (source, path or "", event)
        if name not in self._same:
            self._same[name] = self._compare_bytes(source, path, event)
        return self._same[name]

    def _compare_bytes(self, source: str, path: str | None, event: int) -> bool:
        if source not in self._captures:
            self._captures[source] = self.store.captures(source)
        before, now = next((s for s, n in reversed(self._captures[source]) if n <= event), None), self.view(source)
        if before is None or now is None:
            return False
        if before == now.snapshot:
            return True
        try:
            then = self.old_view(before)
        except (NotFound, IntegrityError):
            return False
        bytes_of = lambda view, name: (e.blob, e.status) if (e := view.entries.get(name)) is not None else None  # noqa: E731
        if path is None:
            return then.entries.keys() == now.entries.keys() and all(bytes_of(then, p) == bytes_of(now, p) for p in now.entries)
        return bytes_of(then, path) == bytes_of(now, path)

    def _unchanged_files(self, row: Row, other: Row | None, event: int) -> bool:
        """Whether nobody changed a file that this evidence rests on."""
        if row.selector.form in WHOLE:
            return self.untouched(row.selector.source, None, event)
        found = [x.evidence for x in (row, other) if x is not None and x.evidence is not None]
        files = {tuple(k.removeprefix("file:").split(" ", 1)) for e in found for k in e.dependencies if k.startswith("file:")}
        files |= {(row.selector.source, e.locator.path) for e in found if e.locator is not None and e.locator.path}
        return bool(files) and all(self.untouched(source, path, event) for source, path in files)

    def reread(self, event: int, rows: Iterable[Row]) -> bool:
        """Whether only kazproof is new since an event, and not one of the files that this evidence rests on."""
        run = self.run_at(event)
        return run is not None and run["engine"] != self.engine and all(self._unchanged_files(x, None, event) for x in rows)

    # Comparing --------------------------------------------------------------------------------

    def judge(self, decision: r.Decision, now: Seen) -> Verdict:
        """Whether an answer holds, although its key is not the one of now."""
        event = self.store.order(decision.ref)
        run = self.run_at(event)
        engine = run["engine"] if run else None
        then, own = self._then(decision, now, event, run)
        if then is None:
            return Verdict(False)
        if decision.dependency_key == then.read():
            known, updated = True, engine != self.engine
        else:
            known, updated = own is not None, (own or engine) != self.engine
        if not updated:
            return Verdict(False)
        reasons = self._apart(decision, then, now, event)
        if reasons or known:
            return Verdict(not reasons, reasons)
        return Verdict(False, (UPDATED if engine is None or engine.startswith(BEFORE) else OTHER,))

    def _then(self, decision: r.Decision, now: Seen, event: int, run: Mapping[str, Any] | None) -> tuple[Seen | None, str | None]:
        """What the question rested on, with the rules and the day of the evaluation of that time if they are known, and the version whose key it has."""
        authority = Authority([Rule(**{**x, "authority": tuple(x["authority"]), "targets": tuple(x["targets"])}) for x in plain(run["rules"])]) if run and "rules" in run else None
        first = None
        for moment in dict.fromkeys((run["moment"] if run else self.moment, self.moment)):
            try:
                then = self.build(decision, event, moment, authority)
            except (NotFound, IntegrityError, InvalidInput, KeyError):
                return None, None
            if decision.dependency_key == then.read():
                return then, None
            if own := next((x["engine"] for x in reversed(self.evaluations) if then.ruled(x["engine"]) == decision.dependency_key), None):
                return then, own
            first = first or then
        return first, None

    def _apart(self, decision: r.Decision, then: Seen, now: Seen, event: int) -> tuple[str, ...]:
        """What differs, in terms a reviewer can inspect. What only this version reads differently is left out."""
        reasons, a, b = [], then.occurrence, now.occurrence
        if then.claim.text == now.claim.text and then.claim.context != now.claim.context and not self.untouched(b.source, b.locator.path or b.path, event):
            reasons.append("the headings above the statement changed")
        if plain(then.claim.scope) != plain(now.claim.scope) and not (then.claim.text == now.claim.text and self.untouched(b.source, b.locator.path or b.path, event)):  # Whoever answered read the words. Another version can take more or less of them for the scope.
            reasons.append("the scope of the statement changed")
        if (a.source, a.edition, a.state) != (b.source, b.edition, b.state):
            reasons.append("the edition or the state of the page changed")
        if then.rules != now.rules:
            reasons.append("the rules that decide changed")
        if then.place != now.place or [plain(s) for s in then.products] != [plain(s) for s in now.products]:
            reasons.append("the settings of the sources changed")
        if then.imported != now.imported:
            reasons.append("the verdict of the earlier audit changed")
        if then.more != now.more:
            reasons.append("what a person said about single differences changed")
        before, after, same = {x.selector.id: x for x in then.rows}, {x.selector.id: x for x in now.rows}, set()
        for ident in sorted(before.keys() | after.keys()):
            old, new = before.get(ident), after.get(ident)
            row = new or old
            if old is None or new is None:
                same.add(r.make_id("evidence", ident))
                if row.binding.method in (DERIVED, *PAIRED) and self._unchanged_files(row, None, event):
                    continue  # Another version finds more or less in the same files.
                reasons.append(f"{_label(row)}: evidence was added" if old is None else f"{_label(row)}: evidence was removed")
                continue
            told = []
            if old.settings != new.settings or old.binding.role != new.binding.role or old.said != new.said:
                told.append("the settings of the sources changed" if old.settings != new.settings else f"{_label(new)}: what it is used for changed")
            if (scope_key(old.scope, new.at) if self._reader_alone(old, new, event) else new.holds) != old.holds:
                told.append(f"{_label(new)}: what it holds for changed" if plain(old.scope) != plain(new.scope) else "the effective dates changed")
            if self._reads_alike(old, new, event):
                same.add(r.make_id("evidence", ident))
            reasons += told
        reasons = [*self.changed(decision, now.claim, [x.evidence for x in now.rows if x.evidence is not None], same), *reasons]
        return tuple(dict.fromkeys(reasons))

    def _reader_alone(self, old: Row, new: Row, event: int) -> bool:
        """Whether only another version reads another scope in the same files."""
        return plain(old.scope) != plain(new.scope) and plain(old.source.scope) == plain(new.source.scope) and self._unchanged_files(new, old, event)

    def _reads_alike(self, old: Row, new: Row, event: int) -> bool:
        """Whether somebody reads the same there, and in the same surroundings."""
        if (old.status, old.content, old.around) == (new.status, new.content, new.around):
            return True
        if new.selector.form in WORKED_OUT:
            return self._unchanged_files(new, old, event)
        if new.governing is not None or (old.status, old.content) != (new.status, new.content):
            return False
        return self._unchanged_files(new, old, event)

    def same_words(self, now: Row, content: str, row: Callable[[r.Evidence, int], Row]) -> bool:
        """Whether evidence that had this content when somebody named it still says the same."""
        before = next((e for e in reversed(self.store.history(now.evidence.id)) if (e.content_digest or e.status) == content), None)
        if before is None:
            return False
        event = self.store.order(before.ref)
        old = row(before, event)
        return old.status == now.status and (old.content == now.content or now.selector.form in WORKED_OUT and self._unchanged_files(now, old, event))


def evaluations(store: Store) -> list[dict[str, Any]]:
    """Finished evaluations with their inputs, oldest first."""
    return [{"engine": x.stats["engine"], "moment": x.stats["moment"], "event": x.stats.get("event") or store.event_at(x.finished_at), **({"rules": x.stats["rules"]} if "rules" in x.stats else {})}
            for x in store.runs() if x.operation in RUNS and x.status == "completed" and x.stats and "engine" in x.stats and "moment" in x.stats]


def words(view: View | None, path: str | None) -> str | None:
    """Digest of what stands in a whole file, or nothing if it has no text. Another way to end a line is no other text."""
    if view is None or not path or path not in view.entries:
        return None
    try:
        return digest(view.text(path).text.splitlines())
    except InvalidInput:
        return None


def _label(row: Row) -> str:
    return row.evidence.locator.label() if row.evidence is not None and row.evidence.locator is not None else row.selector.path or row.selector.id
