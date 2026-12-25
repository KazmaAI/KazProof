"""What has to happen at each place of a cause. A rule writes a new number, everything else is told to a person."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal

from ..compare import usage
from ..compare.values import as_number, key_unit
from ..domain import records as r
from ..domain.errors import InvalidInput
from ..evidence.assess import answer
from ..evidence.links import SITE_PAGE, TRANSLATED
from ..evidence.resolve import wording
from ..evidence.view import View
from ..extract.quantities import convert, facts, tidy, unit_name
from ..extract.text import squash
from ..storage.store import Store
from .generated import regions
from .rewrite import Swap, Unwritable, swap

LOCAL = ("files", "git")  # sources whose files somebody can edit


@dataclass(frozen=True)
class Place:
    """One affected statement, what it needs, and the part of its file that a rule can change."""

    occurrence: r.Occurrence
    finding: r.Finding
    edit: r.Edit
    swap: Swap | None = None

    @property
    def file(self) -> tuple[str, str]:
        return self.occurrence.source, self.occurrence.locator.path or self.occurrence.path


def _shown(store: Store, evidence: r.Evidence, tag: str) -> tuple[Decimal, str | None]:
    """The one value that a piece of evidence gives, with its unit if it names one."""
    selector, value = store.get(evidence.selector), evidence.observed
    if selector.form in ("interface", "invocation") and isinstance(value, Mapping):
        rows = value.get("default") or ()
        if len(rows) == 1 and "when" not in rows[0] and (found := as_number(rows[0]["value"])) is not None:
            return found, usage.unit_of(value)
    elif isinstance(value, Mapping) and (found := as_number(value.get("value"))) is not None:
        return found, unit_name(str(value.get("unit") or "")) or value.get("unit")
    elif (found := as_number(value)) is not None:
        return found, key_unit(selector.key)
    elif isinstance(value, str):
        stated = {(f.value, f.unit) for f in facts(value, tag) if f.kind == "number" and f.high is None and not f.ambiguous}
        if len(stated) == 1:
            return stated.pop()
    raise Unwritable("the evidence shows no single number")


def _stated(claim: r.Claim, said: str, tag: str) -> tuple[Decimal, str | None]:
    if claim.predicate is not None and (value := as_number(claim.predicate.value)) is not None:
        return value, claim.predicate.unit
    found = [f for f in facts(said, tag) if f.kind == "number" and f.high is None and not f.ambiguous]
    if claim.predicate is not None or len(found) != 1:
        raise Unwritable("the sentence states no single number")
    return found[0].value, found[0].unit


def _right(store: Store, decision: r.Decision, unit: str | None, tag: str) -> Decimal:
    """The value that the evidence gives, in the unit of the sentence."""
    if decision.verdict == "conflict":
        raise Unwritable("the evidence disagrees, so somebody has to decide what is right")
    values = set()
    for ref in decision.evidence:
        value, seen = _shown(store, store.get(ref), tag)
        value = convert(value, seen, unit) if seen and unit else value
        if value is None:
            raise Unwritable(f"{seen} cannot be converted into {unit} exactly")
        values.add(tidy(value))
    if len(values) != 1:
        raise Unwritable("the evidence shows several numbers" if values else "nothing shows the right number")
    return values.pop()


def whole(value: Decimal) -> int | Decimal:
    """A number as a file of claims has it."""
    return int(value) if value == value.to_integral_value() else value


def _standing(view: View, item: r.Occurrence) -> tuple[str, int, int, str]:
    """The text of a file, where a statement begins and ends in it, and its words as a reader sees them."""
    if item.status != "resolved" or item.locator.start_byte is None:
        raise Unwritable(f"the statement is {item.status}, its place is not known exactly")
    try:
        text, said = view.text(item.locator.path), wording(view, item.locator, item.quote_digest)
    except InvalidInput as error:
        raise Unwritable(str(error)) from None
    if item.locator.reader:
        raise Unwritable("the file has no lines that a patch could change, so it has to be corrected with the program that wrote it")
    first = text.position_of(item.locator.start_byte)
    if table := next((x for x in regions(view.document(item.locator.path))[0] if x.start <= first < x.end), None):
        raise Unwritable(f"it stands in the generated table {table.id}, so kazproof reference writes it")
    return text.text, first, text.position_of(item.locator.end_byte), said


def _differences(store: Store, item: r.Occurrence, decision: r.Decision) -> tuple[set[tuple[str, str, str]], int]:
    """What a comparison names on both sides, between the sentence and the documents that the decision rests on, with the number of these documents. A value that only one of them states, such as a second number, is nothing that the other one speaks against."""
    governing = {selector.statement for ref in decision.evidence if (selector := store.get(store.get(ref).selector)).statement}
    return {(d.aspect, d.other, d.governing) for c in store.referrers(item.id, kind="comparison", role="other") if c.status != "closed" and c.governing in governing for d in c.differences if d.aspect != "value" or d.other and d.governing}, len(governing)


def _named(text: str) -> tuple[Decimal, str | None] | None:
    """The one number of a side. A comparison writes both sides in one way, whatever the language of the page is."""
    found = facts(text, "en")
    return (found[0].value, found[0].unit) if len(found) == 1 and found[0].kind == "number" and found[0].high is None and not found[0].ambiguous else None


def _differing(found: set[tuple[str, str, str]], decision: r.Decision) -> tuple[Decimal, str | None, Decimal] | None:
    """The wrong value with its unit, and the right one in the same unit, if one value is all in which the sentence differs."""
    if len(found) != 1 or decision.verdict == "conflict":
        return None
    (aspect, other, governing), = found
    if aspect != "value" or (wrong := _named(other)) is None or (right := _named(governing)) is None:
        return None
    value = convert(*right, wrong[1]) if right[1] and wrong[1] else right[0]
    return None if value is None else (*wrong, tidy(value))


def _rewritten(store: Store, view: View, item: r.Occurrence, claim: r.Claim, decision: r.Decision) -> tuple[Swap, Decimal]:
    raw, first, last, said = _standing(view, item)
    found, sides = _differences(store, item, decision)
    differing, stated = _differing(found, decision) if sides == 1 else None, [f for f in facts(said, item.language) if f.kind != "version"]
    if differing is not None and [f.value for f in stated] != [differing[0]]:
        old, unit, new = differing
        return swap(raw, first, last, said, item.language, old, new, (unit,)), new
    old, unit = _stated(claim, said, item.language)
    if (wrong := [x for aspect, other, _ in found if aspect == "value" and (x := _named(other)) is not None]) and not any(value == old or unit and of and convert(value, of, unit) == old for value, of in wrong):
        raise Unwritable("the sentence does not state the value that the comparison names")  # The number that it does state is not the wrong one.
    new = _right(store, decision, unit, item.language)
    if new == old:
        raise Unwritable("the number is right, something else is wrong")
    return swap(raw, first, last, said, item.language, old, new), new


def _needed(store: Store, view: View | None, item: r.Occurrence, found: r.Finding, decision: r.Decision, published: Collection[str]) -> tuple[r.Edit, Swap | None]:
    source, claim = store.get(item.source), store.get(item.claim)
    paired = item.method in (SITE_PAGE, TRANSLATED)
    told = dict(occurrence=item.id, decision=decision.ref, before="" if paired else claim.text)
    why = (decision.reason if paired else found.actual or decision.reason)[:1000]  # A finding about pages can join several, each has its own words.
    if found.owner in ("product", "policy"):
        return r.Edit(way=found.owner, note=why, **told), None
    if item.method == SITE_PAGE or source.connector not in LOCAL or source.name in published:
        return r.Edit(way="publish", note=why, **told), None
    if paired or view is None:
        return r.Edit(way="text", note=why, **told), None
    try:
        change, value = _rewritten(store, view, item, claim, decision)
    except Unwritable as error:
        return r.Edit(way="text", note=f"{str(error)[0].upper()}{str(error)[1:]}. {why}", **told), None
    return r.Edit(way="text", **{**told, "before": change.before}, after=change.after, value=whole(value)), change


def plan(store: Store, members: Iterable[r.Finding], current: Mapping[str, View | None], placed: Mapping[str, r.Occurrence], published: Collection[str]) -> list[Place]:
    """Every place of these findings once. `placed` tells where the statements stand now, `published` names the sources that a site is captured into."""
    result: dict[str, Place] = {}
    for found in members:
        for decision in (answer(store, d) for d in found.decisions):
            item = placed[r.split_ref(decision.occurrence)[0]]
            if item.id not in result:
                result[item.id] = Place(item, found, *_needed(store, current.get(item.source), item, found, decision, published))
    places = sorted(result.values(), key=lambda p: (p.file, p.occurrence.locator.start_byte or 0, p.occurrence.id))
    return _apart(places)


def _apart(places: list[Place]) -> list[Place]:
    """Two changes of the same words have to be the same change."""
    by_file: dict[tuple[str, str], list[Place]] = defaultdict(list)
    for place in places:
        if place.swap:
            by_file[place.file].append(place)
    clash = {p.occurrence.id for group in by_file.values() for p in group for o in group
             if p.swap.start < o.swap.end and o.swap.start < p.swap.end and (p.swap.start, p.swap.end, p.swap.text) != (o.swap.start, o.swap.end, o.swap.text)}
    return [replace(p, swap=None, edit=replace(p.edit, after="", value=None, note="Two findings ask for different words here.")) if p.occurrence.id in clash else p for p in places]


def passage(view: View | None, item: r.Occurrence) -> str:
    """A statement as its file writes it, with its markup. Empty if nobody can write other words for it here."""
    try:
        raw, first, last, _ = _standing(view, item) if view is not None else ("", 0, 0, "")
    except Unwritable:
        return ""
    return raw[first:last]


def with_words(places: Iterable[Place], words: Mapping[str, str], current: Mapping[str, View | None]) -> list[Place]:
    """Places with the words that a person wrote for them, as they have to stand in the file. They count for every finding about the same sentence."""
    places, own = list(places), {}
    known = {p.occurrence.id for p in places}
    if unknown := [x for x in words if x not in known]:
        raise InvalidInput(f"{unknown[0]} is no place of this correction")
    for place in places:
        if place.occurrence.id in words:
            own[place.occurrence.id] = _worded(place, words[place.occurrence.id], current.get(place.occurrence.source))
    taken = [(p.file, p.swap) for p in own.values()]
    covered = lambda p: p.swap and any(p.file == file and p.swap.start < o.end and o.start < p.swap.end for file, o in taken)  # noqa: E731
    return _apart([own.get(p.occurrence.id) or (replace(p, swap=None, edit=replace(p.edit, after="", value=None)) if covered(p) else p) for p in places])


def _worded(place: Place, said: str, view: View | None) -> Place:
    ident = place.occurrence.id
    if place.edit.way != "text" or view is None:
        raise InvalidInput(f"new words do not settle {ident}. {place.edit.note}".strip())
    try:
        raw, first, last, seen = _standing(view, place.occurrence)
    except Unwritable as error:
        raise InvalidInput(f"no words can be written for {ident}, {error}") from None
    said = said.replace("\r\n", "\n").strip()
    if not said:
        raise InvalidInput(f"write the new words for {ident}. A sentence that has to go is deleted in its document")
    if "\r\n" in raw:
        said = said.replace("\n", "\r\n")
    if said == raw[first:last]:
        raise InvalidInput(f"the words for {ident} are those that stand there already")
    return replace(place, swap=Swap(first, last, said, squash(seen), squash(said)), edit=replace(place.edit, before=squash(seen), after=squash(said), value=None, note=""))


def written(places: Iterable[Place], current: Mapping[str, View | None]) -> Iterator[tuple[tuple[str, str], bytes]]:
    """The changed content of each file. Everything else in it stays, also its marks and line ends."""
    by_file: dict[tuple[str, str], dict[tuple[int, int], str]] = defaultdict(dict)
    for place in places:
        if place.swap:
            by_file[place.file][place.swap.start, place.swap.end] = place.swap.text
    for (source, path), changes in sorted(by_file.items()):
        text = current[source].text(path)
        raw = text.text
        for (start, end), new in sorted(changes.items(), reverse=True):
            raw = raw[:start] + new + raw[end:]
        yield (source, path), current[source].data(path)[:text.offset] + raw.encode(text.encoding)
