"""Compare what a model says with the passages that it was shown and with what rules know. A check can only take trust away."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import re
from typing import Any

from ..domain.records import Cited, Claim
from ..extract.quantities import UNITS, Fact, convert, facts
from .tasks import Passage

VERSION = 2  # Part of what is settled before a trial.
GROUNDED = ("supported", "contradicted", "partial", "conflict")  # verdicts that need words to rest on
_SPACE = re.compile(r"\s+")
_JOINED = "\u2060"
_THOUSANDS = re.compile(r"(?<=\d)[\u00a0\u202f](?=\d{3}(?!\d))")  # A space that nobody may break belongs to the number.


def _stands(fact: Fact, shown: Sequence[Fact]) -> bool:
    """Whether a passage has this number, also in another unit. Code often names no unit at all."""
    if fact.kind != "number":
        return any((fact.kind, fact.value) == (x.kind, x.value) for x in shown)
    values = {fact.value, *(v for unit in UNITS if (v := convert(fact.value, fact.unit, unit)) is not None)}
    return any(x.kind == "number" and (x.base == fact.base if None not in (x.unit, fact.unit) and x.family == fact.family else None in (x.unit, fact.unit) and x.value in values) for x in shown)


def _numbers(claim: Claim) -> list[Fact]:
    return [f for f in facts(claim.text, claim.language) if f.kind != "unlimited"]


def _words(claim: Claim, items: Iterable[Fact]) -> str:
    return ", ".join(dict.fromkeys(claim.text[f.start:f.end] for f in items))


def _found(quote: str, text: str) -> bool:
    """Whether the words stand there. Only line breaks and other space may differ, and no word or number may be cut: neither 1 nor 500 stands in 1,500, and 5 does not stand in -5."""
    quote, text = (_SPACE.sub(" ", _THOUSANDS.sub(_JOINED, x)).strip() for x in (quote, text))
    if not re.search(r"\w", quote):
        return False
    before, after = r"(?<!\w)" if re.match(r"\w", quote) else "", r"(?!\w)" if re.search(r"\w\Z", quote) else ""
    if re.match(r"\d", quote):
        before += r"(?<!\d[.,٫٬'’])(?<!\d\u2060)(?<![^\w)][-−])(?<!^[-−])"
    if re.search(r"\d\Z", quote):
        after += r"(?![.,٫٬'’]\d)(?!\u2060\d)"
    return re.search(before + re.sub(r"\\ |\u2060", f"[ {_JOINED}]", re.escape(quote)) + after, text) is not None


def cited(citations: Iterable[Mapping[str, Any]], passages: Sequence[Passage]) -> tuple[Cited, ...]:
    """Every citation with the place that it names, if its words are there."""
    named = {f"E{n}": p for n, p in enumerate(passages, 1)}
    result = []
    for item in citations:
        passage = named.get(item["passage"])
        status = "unknown" if passage is None else "verbatim" if _found(item["quote"], passage.text) else "altered"
        result.append(Cited(passage=item["passage"].strip()[:80] or "none", quote=item["quote"], status=status, evidence=(passage.ref or None) if passage else None))
    return tuple(result)


def unusable(verdict: str, found: Sequence[Cited]) -> str:
    """Why nobody should look at this verdict, or an empty text."""
    if wrong := next((c for c in found if c.status != "verbatim"), None):
        return f"The answer cites {wrong.passage}, which it was not shown." if wrong.status == "unknown" else f"The answer cites words that are not in {wrong.passage}: “{wrong.quote[:200]}”."
    if verdict in GROUNDED and not found:
        return f"The answer says {verdict} and cites nothing."
    if verdict == "conflict" and len({c.passage for c in found}) < 2:
        return "The answer says that two passages are in conflict and cites only one."
    return ""


def against(verdict: str, claim: Claim, passages: Sequence[Passage], found: Sequence[Cited], *, differs: Sequence[str] = (), earlier: tuple[str, str] | None = None) -> tuple[str, ...]:
    """What speaks against a verdict that has its citations. `differs` lists what rules found different, and `earlier` who decided what about the former evidence."""
    told = []
    if verdict == "supported":
        told += [f"By rule there is a difference: {x}" for x in differs]
        shown = {c.passage for c in found}
        known = [f for n, p in enumerate(passages, 1) if f"E{n}" in shown for f in facts(p.text, claim.language)]
        if missing := [f for f in _numbers(claim) if not _stands(f, known)]:
            told.append(f"The statement says {_words(claim, missing)}, and no cited passage does.")
    if earlier is not None and earlier[1] != verdict:
        told.append(f"{earlier[0]} decided {earlier[1]} on the former evidence.")
    if part := [f"E{n}" for n, p in enumerate(passages, 1) if not p.complete]:
        told.append(f"Only the first part of {', '.join(part)} was shown.")
    return tuple(told)


def _equal(one: Fact, other: Fact) -> bool:
    """A day can lack its year, and an amount can lie in a range."""
    if one.kind == "date":
        return other.kind == "date" and (str(one.value).endswith(str(other.value).lstrip("-")) or str(other.value).endswith(str(one.value).lstrip("-")))
    return _stands(one, [other]) or other.high is not None and one.family == other.family and other.unit == one.unit and other.value <= one.value <= other.high


def differing(claim: Claim, quotes: Iterable[str], languages: Iterable[str]) -> str:
    """A day or an amount of the statement, if the quotations have one other of the same kind in its place, or an empty text. A value that merely is not quoted says nothing, because whoever judged has read the documents.
    A quotation can be in any language of the project, so it is read in each."""
    tags = tuple(dict.fromkeys((claim.language, *languages)))
    comparable = lambda f: f.kind == "date" or f.kind == "number" and f.unit is not None and not f.family.startswith("count:")  # noqa: E731
    mine = [f for f in _numbers(claim) if comparable(f)]
    shown = [f for q in quotes for tag in tags for f in facts(q, tag) if f.kind in ("date", "number")]
    values = lambda f: {x.base for x in shown if comparable(x) and x.family == f.family}  # noqa: E731
    wrong = [f for f in mine if not any(_equal(f, x) for x in shown) and len(values(f)) == 1]  # With several values, such as a row of prices, the statement can follow from them.
    return f"The statement says {_words(claim, wrong)}, and no cited passage does." if wrong else ""


def doubts(kind: str, claim: Claim) -> tuple[str, ...]:
    """What speaks against calling a sentence something that needs no evidence."""
    if kind not in ("narrative", "example"):
        return ()
    told = []
    if claim.modality != "is":
        told.append(f"The sentence says what {claim.modality.replace('_', ' ')} be.")
    if claim.polarity == "negative":
        told.append("The sentence denies something.")
    if numbers := _numbers(claim):
        told.append(f"The sentence states {_words(claim, numbers)}.")
    return tuple(told)


def quoted(quote: str, sentence: str) -> bool:
    """Whether the words that can be checked stand in the sentence itself."""
    return _found(quote, sentence)
