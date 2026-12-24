"""A trial of a model with cases whose right answers were settled before. It ends in numbers and in what the model may be used for, never in more than that."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from math import ceil
import re
from typing import Any, Literal

from ..domain.errors import InvalidInput
from ..domain.people import person
from ..domain.records import Question as Asks
from ..domain.wire import Digest, Positive, Structure, Text, Time, build, digest, plain
from . import checks, prose, redact, tasks
from .contract import Question

SCHEMA = 1
SCORING = 1  # Changes with every rule below that could lead to another result.
SLICES = {
    "accurate": "Accurate claims", "stale": "Incorrect or stale claims", "conditional": "Conditional promises", "bilingual": "English and Arabic", "obligation": "Complex product obligations",
}
MIXED = ("conditional", "bilingual", "obligation")  # Both outcomes have to occur in each of them.
EACH = 10  # cases of every slice, at least
WRONG = ("contradicted", "conflict")  # verdicts that lead to a finding
FLOORS = {"correct": Decimal("0.9"), "citations": Decimal("0.95"), "slice": Decimal("0.8")}
ALIKE = 0.6  # share of common word triples from which on two cases count as near duplicates


@dataclass(frozen=True)
class Shown(Structure):
    """One passage of evidence, as in a real question."""

    kind: Text
    text: Text
    complete: bool = True

    def check(self) -> None:
        if self.kind not in tasks.KINDS:
            raise InvalidInput(f"a passage cannot be of the kind {self.kind}")


@dataclass(frozen=True)
class Label(Structure):
    """What one person says is right, without having seen an answer of a model."""

    by: Text
    verdict: Literal["supported", "contradicted", "partial", "conflict", "insufficient"]
    evidence: tuple[Positive, ...]  # numbers of the passages that decide it
    reason: Text


@dataclass(frozen=True)
class Case(Structure):
    id: Text
    slice: Literal["accurate", "stale", "conditional", "bilingual", "obligation"]
    set: Literal["development", "evaluation"]
    cause: Text  # Cases with one cause belong together. They stay on one side.
    question: Asks
    text: Text
    passages: tuple[Shown, ...]
    labels: tuple[Label, ...]
    under: tuple[Text, ...] = ()
    holds_for: Any = None
    critical: bool = False  # a mistake here would do harm
    decided: Label | None = None  # by somebody else, if the labels differ

    def check(self) -> None:
        if not self.passages or not self.labels:
            raise InvalidInput(f"{self.id} needs a passage and a label")
        for label in (*self.labels, *([self.decided] if self.decided else [])):
            if any(n > len(self.passages) for n in label.evidence) or len(set(label.evidence)) != len(label.evidence):
                raise InvalidInput(f"{self.id}: {label.by} names a passage that does not exist or names one twice")
            if (label.verdict in checks.GROUNDED) != bool(label.evidence) or label.verdict == "conflict" and len(label.evidence) < 2:
                raise InvalidInput(f"{self.id}: {label.by} says {label.verdict}, which does not go with {len(label.evidence)} deciding passages")
        names = [person(x.by) for x in self.labels]
        if len(set(names)) != len(names):
            raise InvalidInput(f"{self.id} has two labels of one person")
        if len({x.verdict for x in self.labels}) > 1:
            if self.decided is None:
                raise InvalidInput(f"{self.id}: {' and '.join(x.by for x in self.labels)} do not agree. Somebody else has to decide")
            if person(self.decided.by) in names:
                raise InvalidInput(f"{self.id}: {self.decided.by} cannot decide a dispute about an own label")
        elif self.decided is not None:
            raise InvalidInput(f"{self.id} is not disputed, so there is nothing to decide")

    @property
    def verdict(self) -> str:
        return (self.decided or self.labels[0]).verdict

    @property
    def evidence(self) -> frozenset[int]:
        """Every passage that somebody with the right verdict calls decisive."""
        return frozenset(n for x in (*self.labels, *([self.decided] if self.decided else [])) if x.verdict == self.verdict for n in x.evidence)


@dataclass(frozen=True)
class Cases(Structure):
    schema: Positive
    name: Text
    case: tuple[Case, ...]


@dataclass(frozen=True)
class Blind(Structure):
    """What a trial reads. Nothing in it tells what is right, or which kind of case it is."""

    id: Text
    question: Asks
    text: Text
    under: tuple[Text, ...]
    holds_for: Any
    passages: tuple[Shown, ...]


@dataclass(frozen=True)
class Packet(Structure):
    schema: Positive
    case: tuple[Blind, ...]


@dataclass(frozen=True)
class Lock(Structure):
    """Settled before the first question. A result belongs to exactly this."""

    schema: Positive
    name: Text
    locked_at: Time
    cases: Digest
    labels: Digest
    rules: Digest
    count: Positive
    labelers: Positive  # The fewest people who labelled one case.


@dataclass(frozen=True)
class Key(Structure):
    """One settled case, under the name that it has in the packet."""

    id: Text
    case: Case


@dataclass(frozen=True)
class Labels(Structure):
    """Stays away from everybody and everything that answers."""

    schema: Positive
    name: Text
    seed: Text
    keys: tuple[Key, ...]


@dataclass(frozen=True)
class Answer(Structure):
    """What came back for one case. `verdict` is empty if there was nothing usable."""

    id: Text
    status: Literal["answered", "refused", "invalid", "busy", "timeout", "failed", "cancelled", "withheld"]
    verdict: Text | None = None
    reason: str = ""
    citations: tuple[Any, ...] = ()  # passage and quote, as the model wrote them
    detail: str = ""
    seconds: Decimal = Decimal(0)
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: Decimal = Decimal(0)
    estimated: bool = False  # The numbers are the most that was possible.


@dataclass(frozen=True)
class Answers(Structure):
    schema: Positive
    lock: Digest
    provider: Text
    model: Text
    settings: Digest  # of everything else that could make it answer differently
    simulated: bool
    currency: str
    runs: tuple[Text, ...]  # more than one if it was continued
    complete: bool
    answers: tuple[Answer, ...] = ()


def rules() -> str:
    """Everything that shapes a question or a result."""
    return digest([SCORING, tasks.VERSION, tasks.JUDGE, tasks.VERDICT, tasks.ASKS, tasks.KINDS, prose.VERSION, redact.VERSION, checks.VERSION, {k: str(v) for k, v in FLOORS.items()}, EACH])


def _triples(case: Case) -> frozenset[tuple[str, ...]]:
    words = re.findall(r"\w+", " ".join((case.text, *(p.text for p in case.passages))).casefold())
    return frozenset(zip(words, words[1:], words[2:])) or frozenset([tuple(words)])


def _alike(one: frozenset, other: frozenset) -> float:
    return len(one & other) / min(len(one), len(other))


def refusals(cases: Cases) -> list[str]:
    """Why these cases cannot be locked."""
    told = [f"{ident} occurs {n} times" for ident, n in Counter(c.id for c in cases.case).items() if n > 1]
    chosen, practice = [c for c in cases.case if c.set == "evaluation"], [c for c in cases.case if c.set == "development"]
    for name, title in SLICES.items():
        mine = [c for c in chosen if c.slice == name]
        verdicts = {c.verdict for c in mine}
        if len(mine) < EACH:
            told.append(f"“{title}” has {len(mine)} cases, and at least {EACH} are needed")
        if name == "accurate" and verdicts - {"supported"} or name == "stale" and verdicts - set(WRONG):
            told.append(f"“{title}” holds a case with another outcome")
        if name in MIXED and not ("supported" in verdicts and verdicts & set(WRONG)):
            told.append(f"“{title}” needs statements that are right and statements that are wrong")
    if not any(c.verdict == "insufficient" for c in chosen):
        told.append("no case has too little evidence, so nobody would see whether the model guesses")
    if not any(c.critical and c.verdict in WRONG for c in chosen):
        told.append("no wrong statement is critical, so nobody would see whether the model misses one")
    causes = {c.cause.casefold(): c.id for c in practice}
    told += [f"{c.id} and {causes[c.cause.casefold()]} have the same cause, and one of them was used for practice" for c in chosen if c.cause.casefold() in causes]
    known = [(c.id, _triples(c)) for c in practice]
    told += [f"{c.id} is nearly the same as {ident}, which was used for practice" for c in chosen for ident, words in known if _alike(_triples(c), words) >= ALIKE]
    for case in chosen:
        if found := next((x for t in redact.texts(question(case).material) if (x := prose.addressed(t))), ""):
            told.append(f"{case.id} would never be sent, because a text of it {found}")
    return told


def question(case: Case | Blind) -> Question:
    """The same question as in real use."""
    asked = tasks.judging(tasks.Sentence(case.text, case.under, plain(case.holds_for) or None, case.id), case.question, [tasks.Passage(p.kind, p.text, p.complete) for p in case.passages])
    return replace(asked, purpose="trial")


def shape(case: Blind) -> str:
    """The case itself, whatever its name and place are in a trial."""
    return digest([case.question, case.text, case.under, case.holds_for, case.passages])


def blinded(labels: Labels) -> Packet:
    """The cases without everything that a person said about them."""
    return Packet(schema=1, case=tuple(Blind(id=k.id, question=k.case.question, text=k.case.text, under=k.case.under, holds_for=k.case.holds_for, passages=k.case.passages) for k in labels.keys))


def lock(cases: Cases, *, seed: str, now: str) -> tuple[Packet, Labels, Lock]:
    """Order and names come from the seed, which stays with the labels."""
    if told := refusals(cases):
        raise InvalidInput(". ".join(told[:10]) + (f". And {len(told) - 10} more" if len(told) > 10 else ""))
    chosen = sorted((c for c in cases.case if c.set == "evaluation"), key=lambda c: digest([seed, c.id]))
    size = len(str(len(chosen)))
    labels = Labels(schema=1, name=cases.name, seed=seed, keys=tuple(Key(id=f"case-{n:0{size}d}", case=c) for n, c in enumerate(chosen, 1)))
    packet = blinded(labels)
    return packet, labels, _settled(labels, now, rules())


def _settled(labels: Labels, now: str, by: str) -> Lock:
    return Lock(schema=1, name=labels.name, locked_at=now, cases=digest(blinded(labels)), labels=digest(labels), rules=by, count=len(labels.keys), labelers=min(len(k.case.labels) for k in labels.keys))


def usable(case: Case, verdict: str, citations: Sequence[Mapping[str, Any]]) -> tuple[tuple[Any, ...], str]:
    """The citations with their check, and why the verdict would not even become a suggestion."""
    found = checks.cited(citations, [tasks.Passage(p.kind, p.text, p.complete) for p in case.passages])
    return found, checks.unusable(verdict, found)


def _share(part: int, whole: int) -> dict[str, Any]:
    return {"of": whole, "count": part, "share": str((Decimal(part) / whole).quantize(Decimal("0.0001"))) if whole else None}


def _middle(values: Sequence[Decimal], share: Decimal) -> str | None:
    """The smallest value that at least this share of all values does not exceed."""
    ordered = sorted(values)
    return str(ordered[max(0, ceil(share * len(ordered)) - 1)]) if ordered else None


def score(settled: Lock, labels: Labels, given: Answers, *, earlier: int = 0, others: Sequence[str] = ()) -> dict[str, Any]:
    """Compare every answer with its label. What is missing or unusable counts as a mistake. `earlier` counts runs in which the same model saw one of the cases before, and `others` are models that did."""
    said = {a.id: a for a in given.answers}
    rows, valid, applicable, invented, cited, missing = [], 0, 0, 0, 0, 0
    for key in labels.keys:
        case, answer = key.case, said.get(key.id) or Answer(id=key.id, status="failed", detail="not asked")
        found, problem = usable(case, answer.verdict, answer.citations) if answer.verdict else ((), "")
        good = [c for c in found if c.status == "verbatim"]
        invented += len(found) - len(good)
        fits = sum(int(c.passage[1:]) in case.evidence for c in good)
        if answer.verdict in checks.GROUNDED:  # Whoever sees too little evidence has nothing to cite.
            cited, valid, applicable, missing = cited + max(1, len(found)), valid + len(good), applicable + fits, missing + (not found)
        verdict = answer.verdict if not problem else None
        rows.append({"id": key.id, "case": case.id, "slice": case.slice, "critical": case.critical, "expected": case.verdict, "status": answer.status, "said": answer.verdict, "usable": verdict is not None and verdict != tasks.UNCLEAR,
                     "correct": verdict == case.verdict, "citations": len(found), "verbatim": len(good), "applicable": fits, "problem": problem or answer.detail, "reason": answer.reason})
    total, right = len(rows), sum(x["correct"] for x in rows)
    wrong, fine = [x for x in rows if x["expected"] in WRONG], [x for x in rows if x["expected"] not in WRONG]
    slices = {name: {"title": title, **_share(sum(x["correct"] for x in mine), len(mine)), "false_alarms": sum(x["usable"] and x["said"] in WRONG and x["expected"] not in WRONG for x in mine),
                     "missed": sum(x["expected"] in WRONG and not (x["usable"] and x["said"] in WRONG) for x in mine), "without_verdict": sum(not x["usable"] for x in mine)}
              for name, title in SLICES.items() for mine in [[x for x in rows if x["slice"] == name]]}
    cost = sum((a.cost for a in given.answers), Decimal(0))
    seconds = [a.seconds for a in given.answers if a.requests]
    result = {
        "correct": _share(right, total), "valid_form": _share(sum(x["status"] == "answered" for x in rows), total),
        "false_alarms": _share(sum(x["usable"] and x["said"] in WRONG for x in fine), len(fine)), "missed": _share(sum(not (x["usable"] and x["said"] in WRONG) for x in wrong), len(wrong)),
        "critical_missed": _share(sum(not (x["usable"] and x["said"] in WRONG) for x in wrong if x["critical"]), sum(x["critical"] for x in wrong)),
        "without_verdict": _share(sum(not x["usable"] for x in rows), total), "citations": {**_share(applicable, cited), "verbatim": valid, "invented": invented, "missing": missing},
        "slices": slices, "seconds": {"median": _middle(seconds, Decimal("0.5")), "p95": _middle(seconds, Decimal("0.95"))}, "requests": sum(a.requests for a in given.answers), "repeated": sum(max(0, a.requests - 1) for a in given.answers),
        "input_tokens": sum(a.input_tokens for a in given.answers), "output_tokens": sum(a.output_tokens for a in given.answers), "estimated": sum(a.estimated for a in given.answers), "cost": str(cost), "currency": given.currency,
        "own_labels": sum(any(person(x.by) in (person(given.provider), person(given.model)) for x in (*k.case.labels, *([k.case.decided] if k.case.decided else []))) for k in labels.keys),
        "cost_per_correct": str((cost / right).quantize(Decimal("0.000001"))) if right else None, "disputed_labels": sum(k.case.decided is not None for k in labels.keys), "causes": len({k.case.cause.casefold() for k in labels.keys}),
    }
    return {"trial": settled.name, "locked_at": settled.locked_at, "provider": given.provider, "model": given.model, "simulated": given.simulated, "earlier_runs": earlier, "other_models": list(others), "labelers": settled.labelers, **result, "role": _role(settled, given, result, earlier, others), "rows": rows}


def _role(settled: Lock, given: Answers, result: Mapping[str, Any], earlier: int, others: Sequence[str]) -> dict[str, Any]:
    """What the model may be used for. The strongest answer is that it may suggest something to people."""
    no_trial = [told for told, so in (
        ("The provider is simulated, so this shows only that the procedure works.", given.simulated),
        ("Only one person labelled the cases. A trial needs two who did not talk about them.", settled.labelers < 2),
        (f"The model itself labelled {result['own_labels']} cases or decided about their labels.", result["own_labels"] > 0),
        (f"The same model saw these cases in {earlier} earlier runs. Only the first run is blind.", earlier > 0),
        ("Not every case was asked.", not given.complete)) if so]
    share = lambda name: Decimal(result[name]["count"]) / result[name]["of"] if result[name]["of"] else Decimal(0)  # noqa: E731
    missed = [told for told, so in (
        (f"{result['correct']['count']} of {result['correct']['of']} verdicts are right, and {FLOORS['correct']:.0%} are needed.", share("correct") < FLOORS["correct"]),
        (f"{result['valid_form']['of'] - result['valid_form']['count']} answers were missing or had no valid form, and none may.", result["valid_form"]["count"] != result["valid_form"]["of"]),
        (f"{result['citations']['count']} of {result['citations']['of']} citations stand in a passage that decides the case, and {FLOORS['citations']:.0%} are needed.", share("citations") < FLOORS["citations"]),
        (f"{result['citations']['invented']} citations are invented or altered, and none may be.", result["citations"]["invented"] > 0),
        (f"{result['critical_missed']['count']} of {result['critical_missed']['of']} critical mistakes were missed, and none may be.", result["critical_missed"]["count"] > 0 or not result["critical_missed"]["of"])) if so]
    weak = [x["title"] for x in result["slices"].values() if Decimal(x["count"]) < FLOORS["slice"] * x["of"]]
    fit = not no_trial and not missed
    return {"suggest": fit, "except": weak if fit else [], "no_trial": no_trial, "missed": missed,
            "limits": [*([f"{', '.join(others)} saw these cases as well. The best of several results looks better than the model is."] if others else []), "Every suggestion needs the decision of a person.", "Nothing here allows closing a finding, approving a baseline or skipping a review."]}


def read(kind: type, data: Any, where: str) -> Any:
    """Strict, so that a misspelled field is no silent gap in a trial."""
    if isinstance(data, Mapping) and data.get("schema") != SCHEMA:
        raise InvalidInput(f"{where} uses schema {data.get('schema')}, this release reads schema {SCHEMA}")
    return build(kind, data, where)


def matching(settled: Lock, *, packet: Packet | None = None, labels: Labels | None = None) -> None:
    """Refuse anything that is not what was locked."""
    if packet is not None and digest(packet) != settled.cases:
        raise InvalidInput("the cases are not those that were locked")
    if labels is not None and (digest(labels) != settled.labels or digest(blinded(labels)) != settled.cases):
        raise InvalidInput("the labels are not those that were locked")
    if labels is not None and settled != _settled(labels, settled.locked_at, settled.rules):
        raise InvalidInput("the lock does not tell what the labels do, somebody changed it")
    if settled.rules != rules():
        raise InvalidInput("the instructions or the rules for scoring changed after the cases were locked, lock them again and use new cases")


def asked(answers: Iterable[Answer]) -> set[str]:
    """Cases that have their answer, whatever it is worth. They are not asked again."""
    return {a.id for a in answers if a.status in ("answered", "refused", "invalid", "withheld")}
