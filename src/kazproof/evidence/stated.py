"""Records for statements that were read from a page: their meaning, where they apply and a stable identity.

Equal text in an equal context and scope is one claim, wherever it appears. A person's classification stays with it.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
import re
from typing import Any

from ..compare.matching import Passage, likeness, stems
from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.scope import DIMENSIONS, Scope
from ..domain.wire import canonical
from ..extract.languages import GENERIC, folded, language
from ..extract.quantities import PRICE, facts, label_unit, tidy
from ..extract.regions import PROSE, Document
from ..extract.statements import VERSION as STATEMENTS
from ..extract.statements import Reading, Statement, extract, sentences, window
from ..extract.text import squash
from ..project import Term

VERSION = f"3.{STATEMENTS}"
METHOD = "extracted"
SIMILAR = 0.6
_LATIN = re.compile("[A-Za-z\u00c0-\u024f]")
NEEDS_EVIDENCE = ("checkable", "procedure", "unclassified")
_SINCE = ("effective", "effective_date", "effective_from", "valid_from", "applies_from")
_UNTIL = ("effective_to", "effective_until", "valid_until", "valid_to", "expires", "expires_on", "expiry", "expiry_date")
_NAMED = {"document_id": "document", "doc_id": "document", "policy_id": "document", "id": "id", "supersedes": "supersedes", "replaces": "supersedes"}
SHORT, OPENING = 160, 8  # characters of a sentence in which a document speaks of itself, and blocks at its beginning


@dataclass(frozen=True)
class PageInfo:
    """What a page says about all of its statements."""

    scope: Scope = field(default_factory=Scope)
    state: str = "current"
    edition: str | None = None
    document: str | None = None  # an ID that several editions of one document share
    supersedes: str | None = None
    told: str = ""  # the words of the document that led to its state, if it is not current


@dataclass(frozen=True)
class Stated:
    """One statement with the claim it makes. Only statements without parts have a place of their own."""

    claim: r.Claim
    statement: Statement


@dataclass
class PageStatements:
    info: PageInfo
    reading: Reading
    wholes: list[r.Claim]  # sentences that were split, their parts name them as parent
    items: list[Stated]


# Where a statement applies ---------------------------------------------------------------------------------

class Glossary:
    """Finds configured names in text. A name with a capital letter only matches with one."""

    def __init__(self, terms: Iterable[Term]):
        self.terms = {t.id: t for t in terms}
        self._patterns: dict[tuple[str, str], list[tuple[re.Pattern[str], str, str]]] = {}

    def _names(self, tag: str, table: str) -> list[tuple[re.Pattern[str], str, str]]:
        if (tag, table) not in self._patterns:
            pack, found = language(tag), []
            glue = "|".join(sorted(map(re.escape, pack.prefixes), key=len, reverse=True))
            for term in self.terms.values():
                words = getattr(term, table)
                own = words.get(tag) or words.get(tag.partition("-")[0]) or ()
                for name in own:
                    cased = name != name.lower()
                    text = name if cased else folded(name)[0]
                    found.append((re.compile(rf"(?<!\w)(?:{glue})?{re.escape(text)}(?!\w)" if glue else rf"(?<!\w){re.escape(text)}(?!\w)"), term.id, name))
            self._patterns[tag, table] = sorted(found, key=lambda x: -len(x[2]))
        return self._patterns[tag, table]

    def find(self, text: str, tag: str, table: str = "names") -> list[tuple[int, int, str, str]]:
        """Start, end, term and name. A longer name hides the shorter ones inside it."""
        plain, places = folded(text)
        found: list[tuple[int, int, str, str]] = []
        for pattern, term, name in self._names(tag, table):
            cased = name != name.lower()
            for match in pattern.finditer(text if cased else plain):
                start, end = match.span() if cased else (places[match.start()], places[match.end() - 1] + 1)
                if not any(a < end and start < b for a, b, *_ in found):
                    found.append((start, end, term, name))
        return sorted(found)

    def dims(self, text: str, tag: str) -> dict[str, tuple[str, ...]]:
        dims: dict[str, list[str]] = defaultdict(list)
        for _, _, term, _ in self.find(text, tag):
            for name, values in self.terms[term].scope.items():
                dims[name] += [v for v in values if v not in dims[name]]
        return {k: tuple(v) for k, v in dims.items()}

    @property
    def wire(self) -> list[Any]:
        return [[t.id, sorted(t.names.items()), sorted(t.scope.items()), sorted(t.avoid.items())] for t in self.terms.values()]


def _instant(day: str | None) -> str | None:
    return f"{day}T00:00:00Z" if day else None


def _date(text: str, tag: str) -> str | None:
    found = [f for f in facts(text, tag) if f.kind == "date" and not f.ambiguous]
    return str(found[0].value) if len(found) == 1 else None


def _after(day: str) -> str:
    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


def _status(value: str, tag: str) -> str | None:
    """What the word behind `Status:` says, also with something behind it, as in `draft for the meeting`."""
    for pack in dict.fromkeys((language(tag), language("en"))):
        plain = folded(value)[0].strip(" .*_")
        for word in sorted(pack.status, key=len, reverse=True):
            if plain == word or plain.startswith(word) and re.match(r"[.,;(]| (?:for|on|since|by|from|as of|until|منذ|في|من|ل\w+)\b", plain[len(word):]):
                return pack.status[word]
    return None


def standing(document: Document, tag: str) -> tuple[str, str] | None:
    """What a document says about itself at its beginning, before its second heading, and in which words: `No longer valid`, `Status: draft`. What it says about something else, such as an old card, is none of it."""
    headings, seen = 0, 0
    packs = [*dict.fromkeys((language(tag), language("en")))]
    for block in document.blocks:
        if block.status != "parsed" or block.form not in PROSE or not block.text.strip() or block.attrs.get("area") in ("navigation", "footer"):
            continue
        if block.form in ("heading", "title"):
            headings += block.form == "heading"
            if headings > 1:
                break
            for pack in packs:
                if (found := re.search(pack.entitled, folded(squash(block.text))[0])) and (state := pack.status.get(next(x for x in found.groups() if x))):
                    return state, squash(block.text)
            continue
        if (seen := seen + 1) > OPENING or block.form == "cell":
            break
        pieces = sentences(block.text, packs[0], block.codes)
        for start, end in pieces:
            text = squash(block.text[start:end])
            if len(text) > SHORT or text.endswith(("?", "\u061f")):
                continue
            plain = folded(text)[0].strip()
            for pack in packs:
                if (warned := re.match(rf"(?:{pack.notices})\s*[:!]\s+", plain)) and not re.search(pack.shows, plain):  # `Note: this page is outdated`
                    plain = plain[warned.end():]
                if (label := re.search(pack.standing, plain)) and (state := _status(label["value"], tag)):
                    return state, text
                for pattern, state in pack.speaks:
                    if (found := re.search(pattern, plain)) and not (block.form == "list_item" and found.end() == len(plain.rstrip(" .:")) and len(plain.split()) == 1):
                        return state, text
    return None


def page_info(document: Document, tag: str) -> PageInfo:
    """Settings and lines such as `Effective: 1 July 2027`. Contradictory intervals are not used."""
    pack, values = language(tag), {}
    settings: list[tuple[str, str]] = [(k, str(n.value)) for k, n in document.data.leaves() if n.kind == "scalar" and n.value is not None] if (
        document.data is not None and document.form == "markdown") else []
    settings += [(str(b.attrs.get("name", "")), b.text) for b in document.blocks if b.form == "metadata" and b.attrs.get("name")]
    dims: dict[str, tuple[str, ...]] = {}
    for name, value in settings:
        name, value = re.sub(r"[\s.:-]+", "_", name.strip()).casefold(), squash(value)
        if name in _SINCE and (day := _date(value, tag)):
            values.setdefault("since", day)
        elif name in _UNTIL and (day := _date(value, tag)):
            values.setdefault("until", _after(day))
        elif name in ("status", "state") and (state := _status(value, tag)):
            values["state"], values["told"] = state, f"{name}: {value}"
        elif name == "draft" and value.casefold() == "true":
            values["state"], values["told"] = "draft", f"{name}: {value}"
        elif name in _NAMED and re.fullmatch(r"[\w./:#-]{2,100}", value):
            values.setdefault(_NAMED[name], value)
        elif name in DIMENSIONS and name != "language" and value and len(value) <= 100:
            dims.setdefault(name, tuple(x.strip() for x in value.split(",") if x.strip()))
    for block in document.blocks:
        if block.status != "parsed" or block.form not in ("paragraph", "list_item") or len(block.text) > 300:
            continue
        text = squash(block.text)
        if not (day := _date(text, tag)):
            days = [f for f in facts(text, tag) if f.kind == "date" and not f.ambiguous]
            if len(days) == 2 and len(text[days[1].end:].split()) <= 4 and (re.search(pack.document, folded(text)[0]) or any(side == "since" and re.fullmatch(pattern, folded(text[:days[0].start])[0].strip(" :")) for pattern, side in pack.declared)):  # `In force from 1 January 2021 to 31 December 2025`
                since, until = window(text, tag)
                if since and until:
                    values.setdefault("since", since)
                    values.setdefault("until", until)
            continue
        at = next(f.start for f in facts(text, tag) if f.kind == "date")
        label, rest = folded(text[:at])[0].strip(" :"), text[at:]
        named = next((side for pattern, side in pack.declared if re.fullmatch(pattern, label)), None)
        if named and len(rest.split()) <= 4:
            values.setdefault(named, day if named == "since" else _after(day))
        elif re.search(pack.document, folded(text)[0]):
            since, until = window(text, tag)
            if since or until or re.search(rf"\b(?:on|في|من)\s*$", folded(text[:at])[0]):
                values.setdefault("since", since or (day if not until else None))
                values.setdefault("until", until)
    if "state" not in values and (said := standing(document, tag)):
        values["state"], values["told"] = said
    since, until = values.get("since"), values.get("until")
    if since and until and since >= until:
        since = until = None
    controlled = values.get("document") or (values.get("id") if since or until or values.get("supersedes") else None)  # Any site generator uses a plain ID.
    edition = dims.get("edition", (None,))[0]
    if controlled and "version" in dims:  # It counts the editions of this document and says nothing about a version of the product.
        edition = ", ".join(dims.pop("version"))
    try:
        scope = Scope(dims=dims, effective_from=_instant(since), effective_to=_instant(until))
    except InvalidInput:  # Such as a version range that nobody can read.
        scope = Scope(effective_from=_instant(since), effective_to=_instant(until))
    return PageInfo(scope, values.get("state", "current"), edition, controlled, values.get("supersedes"), values.get("told", ""))


def _heading_scope(heading: str, tag: str, glossary: Glossary) -> Scope:
    dims = glossary.dims(heading, tag)
    versions = [f for f in facts(heading, tag) if f.kind == "version"]
    if len(versions) == 1:
        dims.setdefault("version", (str(versions[0].value),))
    since, until = window(heading, tag)
    return Scope(dims=dims, effective_from=_instant(since), effective_to=_instant(until))


def scope_of(item: Statement, whole: Statement, page: PageInfo, tag: str, glossary: Glossary) -> Scope:
    """The innermost mention wins. An exception never says where a statement applies."""
    def plain(statement: Statement) -> str:
        text = " ".join([statement.text, *statement.conditions])
        for phrase in statement.exceptions:
            text = text.replace(phrase, " ")
        return text
    result = Scope(dims=glossary.dims(plain(item), tag), effective_from=_instant(item.since), effective_to=_instant(item.until))
    if item is not whole:
        text = plain(whole)
        intro = re.split(r"[,،]", text)[0] if re.search(r"[,،]", text) and squash(item.text) != squash(text) else ""
        shared = [x for x in (item.subject, intro if not (whole.parts and intro in whole.parts[0].text and whole.parts[0].text == intro) else "") if x]
        for source in shared:
            result = result.inherit(Scope(dims=glossary.dims(source, tag)))
    labels, headings = item.context[item.headings:], item.context[:item.headings]
    joined: dict[str, tuple[str, ...]] = {}
    for label in labels:
        for name, values in glossary.dims(label, tag).items():
            joined.setdefault(name, values)
    result = result.inherit(Scope(dims=joined))
    for heading in reversed(headings):
        result = result.inherit(_heading_scope(heading, tag, glossary))
    return result.inherit(page.scope)


# What a statement says -------------------------------------------------------------------------------------

def _outside(item: Statement) -> list[Any]:
    """Values of the assertion itself. A value in a condition says when, not what."""
    spans = []
    for phrase in (*item.conditions, *item.exceptions):
        at = item.text.find(phrase)
        if at >= 0:
            spans.append((at, at + len(phrase)))
    return [f for f in facts(item.text, item.language) if not any(a <= f.start and f.end <= b for a, b in spans)]


def shown(item: Statement) -> str:
    """The statement with the words it relies on, so that it can be read alone."""
    labels = item.context[item.headings:]
    if item.form == "command":
        return item.text
    if item.form == "cell":
        return squash(" › ".join(labels[-2:]) + ": " + item.text) if labels else item.text
    if item.subject:
        return f"[{item.subject}] {item.text}"
    if labels and (labels[-1].endswith(("?", "؟")) and len(item.text.split()) <= 4 or labels[-1].endswith((":", "：")) and len(item.text.split()) <= 12):
        return f"{labels[-1]} {item.text}"
    return item.text


def predicate_of(item: Statement) -> r.Predicate | None:
    """Only a sentence with exactly one value can be compared by rule. That something is free or costs half is no value that a setting could hold."""
    if item.disposition not in ("checkable", "procedure") or item.polarity == "negative":
        return None
    values = [f for f in _outside(item) if f.kind != "period" and f.unit != PRICE and not (f.kind == "date" and (item.since or item.until))]
    if len(values) != 1:
        return None
    fact = values[0]
    if fact.kind == "unlimited" or fact.ambiguous or fact.high is not None or fact.operator == "approx":
        return None
    labels = item.context[item.headings:]
    if fact.kind == "number" and fact.unit is None:
        if item.form == "cell" and labels:
            fact = replace(fact, unit=label_unit(labels[-1], item.language))
        elif not item.codes and item.form != "cell":
            return None
    subject = squash(f"{item.text[:fact.start]}…{item.text[fact.end:]}".rstrip(" .!؛;"))
    subject = " › ".join([*labels[-2:], subject]) if item.form == "cell" else subject
    value: Any = fact.value
    if isinstance(value, Decimal):
        value = tidy(value)
        value = int(value) if value == value.to_integral_value() else value
    unit = fact.unit if fact.kind == "number" else fact.kind
    return r.Predicate(subject=subject[:300], operator=fact.operator, value=value, unit=unit)


def _claim(item: Statement, scope: Scope, project: str, parent: r.Claim | None) -> r.Claim:
    text, context = shown(item), item.context
    ident = r.make_id("claim", METHOD, item.language, text, item.text, list(context), item.order, canonical(scope), parent.id if parent else None)
    extra = {k: v for k, v in (("form", item.form), ("why", item.why), ("said", item.text if text != item.text else None),
                               ("codes", list(item.codes) or None)) if v}
    return r.Claim(id=ident, rev=1, project=project, text=text, language=item.language, predicate=predicate_of(item) if not item.parts else None,
                   modality=item.modality, polarity=item.polarity, quantifier=item.quantifier, conditions=item.conditions, exceptions=item.exceptions,
                   scope=scope, context=context, disposition=item.disposition, parent=parent.id if parent else None, order=item.order, extra=extra)


def read_page(document: Document, tag: str, glossary: Glossary, project: str) -> PageStatements:
    info, reading = page_info(document, tag), extract(document, tag)
    wholes, items = [], []
    for statement in reading.statements:
        scope = scope_of(statement, statement, info, statement.language, glossary)
        whole = _claim(statement, scope, project, None)
        if not statement.parts:
            items.append(Stated(whole, statement))
            continue
        wholes.append(whole)
        items += [Stated(_claim(part, scope_of(part, statement, info, part.language, glossary), project, whole), part) for part in statement.parts]
    return PageStatements(info, reading, wholes, items)


def passage_of(ident: str, claim: r.Claim, glossary: Glossary, *, source: str, path: str, place: int = 0, outer: Scope | None = None, state: str = "current",
               document: str | None = None) -> Passage:
    """What a comparison needs to know about a statement. Statements that assert nothing have no words to compare."""
    extra = claim.extra or {}
    said = str(extra.get("said") or claim.text) if claim.disposition in ("checkable", "procedure") else ""
    text = claim.text
    if text.startswith("[") and "] " in text:
        text = text[1:].replace("] ", " ", 1)
    return Passage(id=ident, source=source, path=path, text=text, said=said, tag=claim.language, place=place, scope=claim.scope.inherit(outer or Scope()),
                   context=claim.context, modality=claim.modality, polarity=claim.polarity, quantifier=claim.quantifier, conditions=claim.conditions,
                   exceptions=claim.exceptions, form=str(extra.get("form", "paragraph")), procedure=claim.disposition == "procedure", order=claim.order,
                   codes=tuple(extra.get("codes", ())), terms={n: t for _, _, t, n in glossary.find(text, claim.language)},
                   headed={n: t for label in claim.context for _, _, t, n in glossary.find(label, claim.language)}, document=document, state=state)


def merged(known: r.Claim | None, claim: r.Claim) -> r.Claim:
    """The claim to store. What a person classified and where it came from is kept."""
    if known is None:
        return claim
    keep = {k: known.extra[k] for k in ("classified_by", "classified_as", "severity", "impact") if known.extra and k in known.extra}
    result = replace(claim, lineage=known.lineage, extra={**(claim.extra or {}), **keep} or None)
    return replace(result, disposition=known.disposition) if "classified_by" in keep else result


# Which stored statement is which on the changed page ------------------------------------------------------

def align(olds: Sequence[tuple[r.Occurrence, r.Claim]], news: Sequence[Stated], digest_of: Any) -> dict[int, r.Occurrence]:
    """Stored occurrence for each new statement, by index. Anything that is not certain stays unmatched."""
    left = {o.id: (o, c) for o, c in olds}
    result: dict[int, r.Occurrence] = {}

    def pair(name_old: Any, name_new: Any, *, strict: bool) -> None:
        by_old, by_new = defaultdict(list), defaultdict(list)
        for ident, (occurrence, claim) in left.items():
            by_old[name_old(occurrence, claim)].append(ident)
        for index, item in enumerate(news):
            if index not in result:
                by_new[name_new(item)].append(index)
        for name, places in by_new.items():
            known = sorted(by_old.get(name, ()), key=lambda i: (left[i][0].locator.start_byte or 0, i))
            if strict and len(known) != len(places):
                continue
            for index, ident in zip(places, known):
                result[index] = left.pop(ident)[0]
    pair(lambda o, c: c.id, lambda s: s.claim.id, strict=False)
    pair(lambda o, c: (o.quote_digest, c.context), lambda s: (digest_of(s.statement.text), s.claim.context), strict=True)
    pair(lambda o, c: o.quote_digest, lambda s: digest_of(s.statement.text), strict=True)
    open_new = [i for i in range(len(news)) if i not in result and news[i].claim.disposition != "narrative"]
    scores = []
    for ident, (occurrence, claim) in left.items():
        mine = stems(claim.text, claim.language)
        for index in open_new:
            item = news[index]
            score = likeness(mine, stems(item.claim.text, item.claim.language))
            if score >= SIMILAR and claim.extra and claim.extra.get("form") == item.statement.form:
                scores.append((score + (0.1 if claim.context == item.claim.context else 0), ident, index))
    best_old: dict[str, list[float]] = defaultdict(list)
    best_new: dict[int, list[float]] = defaultdict(list)
    for score, ident, index in scores:
        best_old[ident].append(score)
        best_new[index].append(score)
    for score, ident, index in sorted(scores, key=lambda x: -x[0]):
        clear = all(sorted(group)[-1] == score and (len(group) == 1 or sorted(group)[-2] < score) for group in (best_old[ident], best_new[index]))
        if clear and ident in left and index not in result:
            result[index] = left.pop(ident)[0]
    return result


def other_script(reading: Reading, tag: str, *, assumed: bool = True) -> str | None:
    """Why a page cannot be in this language, if most of its letters belong to another script. Languages without a pack say nothing about it.

    Names in Latin letters stand in texts of every script, so a few of them tell nothing. Letters of another script do not stand alone on a page in this language, however short it is.
    A language that somebody wrote down is only doubted in this certain case.
    """
    own = re.compile(language(tag).letters)
    if own.pattern == GENERIC.letters:
        return None
    letters = [c for s in reading.statements for c in s.text if c.isalpha()]
    mine = sum(bool(own.match(c)) for c in letters)
    certain = bool(letters) and not mine and not any(_LATIN.match(c) for c in letters)
    few = 1 if own.match("a") else 20  # Texts in Arabic hold Latin names. The other way round, one word says enough.
    if not certain and (not assumed or len(letters) < few or mine * 2 >= len(letters)):
        return None
    return f"most of it is not written in the letters of {tag}, name its language in the project file with languages and locales"


def coverage(reading: Reading, document: Document) -> tuple[Mapping[str, int], tuple[r.Gap, ...], tuple[r.Gap, ...]]:
    """Number of statements and regions by disposition, regions that were left out, and those that could not be read."""
    counts: Counter[str] = Counter(x.disposition for s in reading.statements for x in s.leaves)
    counts.update(f"region:{x.disposition}" for x in reading.regions)
    where = lambda x: x.place or document.where(x.start, x.end)  # noqa: E731
    unread = tuple(r.Gap(subject=where(x), reason=x.disposition, detail=x.detail or x.form) for x in reading.regions if x.disposition in ("unsupported", "malformed"))
    left_out = (*(r.Gap(subject="the file", reason="excluded", detail=f"{number} {kind}") for kind, number in document.left_out.items()),
                *(r.Gap(subject=where(x), reason=x.disposition, detail=x.detail or x.form) for x in reading.regions if x.disposition in ("excluded", "example")))
    return dict(sorted(counts.items())), left_out[:200], unread[:200]
