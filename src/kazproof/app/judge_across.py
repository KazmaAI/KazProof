"""The last question: which of the statements that nothing decides contradict each other, on whatever page they stand."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from math import log
from typing import Any

from ..assist import prose
from ..compare.matching import concepts
from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.wire import canonical, digest
from ..storage.store import Store
from . import judge_fields, judge_texts
from .judge_queue import ACROSS, BESIDE, page_of, pages_with_versions, undecided
from .judge_reading import CHANGED, names
from .nearby import numbers

ROOM = 120_000  # characters of all sentences of one request
NEAR = 10  # statements beside each one that is asked again after a change
MANY = 0.2  # share of the statements that nobody compared yet, from which on all of them are shown again
FIELDS = ("package", "wrong")
EVERY = "wrong "  # how an entry is called that names no sentence
MEMBERS = ("q", "verdict", "reason", "severity", "cause", "change", "proof")


@dataclass
class Together:
    """The sentences of one request."""

    name: str
    shown: list[r.Occurrence]  # Q1 is the first one
    asked: set[str]  # those that nobody has compared yet
    others: int  # undecided statements that do not stand here
    text: str
    texts: list[str]
    whole: bool  # nothing is left to compare after this one
    sources: Collection[str] | None = None  # what the reader may see
    guarded: bool = False

    @property
    def waits(self) -> set[str]:
        return {ACROSS}

    def numbered(self) -> dict[str, r.Occurrence]:
        return {f"Q{n}": o for n, o in enumerate(self.shown, 1)}


@dataclass
class Conflict:
    """Statements of which each one contradicts the others."""

    places: tuple[r.Occurrence, ...]
    named: tuple[str, ...]  # Q1, Q7
    reason: str
    severity: str
    cause: str
    notes: tuple[str, ...] = ()


class _Alike:
    """How much two statements speak of the same, by the words that both have in any language. A rare word counts more."""

    def __init__(self, claims: Mapping[str, r.Claim]):
        self.words = {i: concepts(c.text, c.language)[0] | numbers(c.text) for i, c in claims.items()}
        self.holding: dict[str, list[str]] = defaultdict(list)
        for ident, words in self.words.items():
            for word in words:
                self.holding[word].append(ident)
        self.most = max(30, len(claims) // 20)  # A word that stands nearly everywhere joins nothing.

    def near(self, ident: str) -> list[tuple[float, str]]:
        scores: Counter[str] = Counter()
        for word in self.words[ident]:
            if len(held := self.holding[word]) <= self.most:
                for other in held:
                    scores[other] += log(1 + len(self.words) / len(held))
        del scores[ident]
        return sorted(((-score, other) for other, score in scores.items()))


def _chosen(claims: Mapping[str, r.Claim], fresh: set[str], size: Mapping[str, int]) -> set[str]:
    """All of them if there is room. Otherwise each new one stands beside those that speak most of the same, as many as find room."""
    if sum(size.values()) <= ROOM and len(fresh) >= MANY * len(claims):
        return set(claims)
    alike, chosen, room = _Alike(claims), set(), ROOM
    waiting, order = dict.fromkeys(sorted(fresh)), []  # First those that are close to what is chosen already.
    while waiting:
        ident = next((x for x in order if x in waiting), None) or next(iter(waiting))
        near = [x for _, x in alike.near(ident)[:NEAR]]
        more = {ident, *near} - chosen
        if chosen and sum(size[x] for x in more) > room:
            break
        chosen |= more
        room -= sum(size[x] for x in more)
        del waiting[ident]
        order = [x for x in (*order, *near) if x in waiting]
    return chosen if len(chosen) > 1 else {*chosen, *sorted(claims.keys() - chosen)[:NEAR]}


def build(store: Store, *, sources: Collection[str] | None = None, guarded: bool = False) -> Together | None:
    """`sources` are those that the reader may see. With `guarded` no sentence is shown that speaks to a model."""
    found, fresh = undecided(store)
    claims = {i: c for i, o in found.items() if (sources is None or page_of(o)[0] in sources) for c in [store.get(o.claim)] if not (guarded and prose.addressed(c.text))}
    fresh &= claims.keys()
    if not fresh or len(claims) < 2:
        return None
    told_ = {r.split_ref(d.occurrence)[0] for d in store.heads("decision", basis="judged") if (d.extra or {}).get(BESIDE)}
    rows = {i: _row(c) + (f"  ({judge_texts.TOLD})" if i in told_ else "") for i, c in claims.items()}
    chosen = _chosen(claims, fresh, {i: len(x) + 8 for i, x in rows.items()})
    shown = sorted((found[i] for i in chosen), key=lambda o: (page_of(o), o.locator.start_byte or 0, o.id))
    lines, at = [], None
    for n, o in enumerate(shown, 1):
        if page_of(o) != at:
            at = page_of(o)
            lines.append(f"--- {'/'.join(at)}")
        lines.append(f"[Q{n}] {rows[o.id]}")
    name = f"{ACROSS}@{digest([[o.id, rows[o.id], *page_of(o)] for o in shown])[:12]}"
    return Together(name, shown, fresh & chosen, len(found) - len(chosen), "\n".join(lines), [claims[o.id].text for o in shown], not fresh - chosen and len(claims) == len(found), sources, guarded)


def known(store: Store, name: str) -> bool:
    """Whether the answer to this package was stored already."""
    return any(((d.extra or {}).get(ACROSS) or {}).get("package") == name for d in store.heads("decision"))


def _row(claim: r.Claim) -> str:
    holds = canonical({k: v for k, v in claim.scope.dims.items() if v}) if claim.scope.dims else ""
    return f'"{" ".join(claim.text.split())}"' + (f"  holds for {holds}" if holds else "")


def told(package: Together, *, instructions: str = judge_texts.ACROSS) -> str:
    left = [f"({package.others} more undecided sentences do not stand here, because they speak of other things or found no room.)"] if package.others else []
    return "\n".join([*([instructions] if instructions else []), f"package: {package.name}", *left, "", package.text])


def sides(store: Store, places: Iterable[r.Occurrence], languages: Sequence[str]) -> dict[str, list[str]]:
    """The first statement of each side, with those that say the same in another language of the same page. If all stand on one page and its versions, each is a side of its own."""
    rank = {tag: n for n, tag in enumerate(languages)}
    versions, places = pages_with_versions(store), sorted(places, key=lambda o: rank.get(o.language, len(rank)))
    pages: dict[tuple[str, str], list[r.Occurrence]] = defaultdict(list)
    for o in places:
        pages[min(versions.get(page_of(o), {page_of(o)}))].append(o)
    if len(pages) < 2:
        return {o.id: [] for o in places}
    found: dict[str, list[str]] = {}
    for here in pages.values():
        first = page_of(here[0])
        leads = [o.id for o in here if page_of(o) == first]
        found |= {i: [o.id for o in here if page_of(o) != first] if i == leads[0] else [] for i in leads}
    return found


def is_across(row: Any) -> bool:
    return isinstance(row, Mapping) and isinstance(row.get("package"), str) and row["package"].startswith(f"{ACROSS}@")


def read(row: Mapping[str, Any], package: Together | None) -> tuple[list[Conflict], list[tuple[str, str]]]:
    """What the answer says, and what in it is refused with the reason. Raises if the sentences are not those of the package."""
    if package is None or package.name != row["package"]:
        raise InvalidInput(CHANGED)
    named, found = package.numbered(), []
    refused = [(str(k)[:40], f"there is no field {ascii(str(k))[1:-1][:40]}. The fields are {', '.join(FIELDS)}") for k in row if k not in FIELDS]
    if not isinstance(row.get("wrong"), list):
        raise InvalidInput("wrong is a list with the sentences that contradict each other. An empty one is an answer as well")
    for n, entry in enumerate(row["wrong"], 1):
        said: tuple[str, ...] = ()
        try:
            if not isinstance(entry, Mapping):
                raise InvalidInput('an entry of wrong is an object with "q", "reason" and "severity"')
            said = names(entry.get("q"))
            if odd := next((k for k in entry if k not in MEMBERS), None):
                raise InvalidInput(f"there is no field {ascii(str(odd))[1:-1][:40]}. The fields are {', '.join(MEMBERS)}")
            if missing := [x for x in said if x not in named]:
                raise InvalidInput(f"this package has no {', '.join(missing[:5])}")
            if len(said) < 2:
                raise InvalidInput("a contradiction names at least two sentences")
            if entry.get("verdict", "conflict") != "conflict":
                raise InvalidInput("here the verdict is always conflict, because nothing decides which sentence is right")
            reason = " ".join(x.split()) if isinstance(x := entry.get("reason"), str) else ""
            if not reason or len(reason) > 4000:
                raise InvalidInput("a verdict needs a reason")
            (grade, first), (cause, second) = judge_fields.severity(entry.get("severity")), judge_fields.cause(entry.get("cause"))
            found.append(Conflict(tuple(named[x] for x in said), said, reason, grade, cause or reason[:300], tuple(x for x in (first, second) if x)))
        except InvalidInput as error:
            refused += [(x, str(error)) for x in said if x in named] or [(f"{EVERY}{n}", str(error))]
    return found, refused
