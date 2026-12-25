"""Find figures that rest on nothing a reader can check, and statements whose date has passed. The text is judged, not the number."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
import re
from typing import Any

from ..extract.languages import Language, folded, language
from ..extract.quantities import Fact, facts
from ..extract.statements import window
from .documents import Difference, Relation
from .matching import Passage

VERSION = "3"
NEEDS = {"share": ("population", "date"), "score": ("population", "date"), "change": ("reference", "date"), "performance": ("revision", "date")}
LACKS = {"population": "how many were counted", "date": "when it was measured", "reference": "what it is compared with", "revision": "which version or environment was measured"}


@dataclass(frozen=True)
class Basis:
    """What a sentence says about how a figure was measured."""

    size: bool = False
    group: str = ""  # stem of what was counted
    dates: tuple[str, ...] = ()
    revision: bool = False
    reference: bool = False


def _first(fact: Fact) -> str:
    return (str(fact.value) + "-01-01")[:10] if len(str(fact.value)) == 4 else (str(fact.value) + "-01")[:10]


def _last(fact: Fact) -> str:
    """The last day of a date, month or year."""
    parts = [int(x) for x in str(fact.value).split("-")]
    if len(parts) == 3:
        return str(fact.value)
    year, month = parts[0], parts[1] if len(parts) == 2 else 12
    following = date(year + month // 12, month % 12 + 1, 1)
    return (following - timedelta(days=1)).isoformat()


def _later(day: str, days: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def _group(plain: str, at: int, pack: Language) -> str:
    """The group that a share is a part of. An amount, such as a price or a limit, is no group."""
    own = pack.measures
    words = re.match(r"(?:\s+(?:\d[\d.,]*\d|[^\s.,;:!?()،؛؟]+)){1,6}", plain[at:])
    skipping, left = True, 3
    for word in words[0].split() if words else ():
        if skipping and re.fullmatch(own.skipped, word):
            continue
        skipping, left = False, left - 1
        if word in pack.stop or re.fullmatch(own.things, word) or left < 0:
            return ""
        if re.fullmatch(own.group, word):
            return word
    return ""


def measured(passage: Passage) -> tuple[str, str, int]:
    """The kind of a measured result, the group it counts and where its share ends. Targets, settings and prices are none."""
    pack = language(passage.tag)
    own, (plain, places) = pack.measures, folded(passage.main)
    if passage.modality == "must_not" or re.search(own.promised, plain):
        return "", "", 0
    if re.search(own.change, plain):
        return "change", "", 0
    for found in re.finditer(own.share, plain):
        if group := _group(plain, found.end(), pack):
            return "share", group, places[found.end()]
    labels = " ".join([folded(" ".join(passage.context))[0], plain]) if passage.form == "cell" else plain
    if re.search(own.promised, labels):
        return "", "", 0
    if re.search(own.score, labels) and any(f.family == "ratio" for f in passage.values):
        return "score", "", 0
    if re.search(own.performance, labels) and any(f.kind == "number" and f.unit and f.family not in ("ratio", "money", "calendar") for f in passage.values):
        return "performance", "", 0
    return "", "", 0


def _counts(found: Iterable[Fact], behind: int) -> list[Fact]:
    """Numbers of counted things, which are no result by themselves."""
    return [f for f in found if f.kind == "number" and (f.family.startswith("count:") or f.unit is None) and f.family != "count:time" and f.value > 1 and f.start >= behind]


def basis(passage: Passage, *, own: bool, behind: int = 0) -> Basis:
    """`own` tells that the sentence states the figure itself. Counts before `behind` belong to the share, as in `three out of four`."""
    pack = language(passage.tag)
    plain, found = folded(passage.text)[0], facts(passage.text, passage.tag)
    marked = re.search(pack.measures.basis, plain) is not None
    counts = _counts(found, behind)
    group = ""
    for fact in counts:
        words = [w for w in re.findall(r"[^\W\d_]{2,}", folded(passage.text[fact.end:fact.end + 40])[0]) if w not in pack.stop]
        group = group or (str(fact.unit) if fact.unit else words[0] if words else "")
    group = pack.concept(group) if group else ""
    revision = bool(passage.scope.dims.get("version")) or any(f.kind == "version" for f in found) or re.search(pack.measures.environment, plain) is not None
    return Basis(bool(counts) and (marked or own), group, tuple(_last(f) for f in found if f.kind in ("date", "period") and not f.ambiguous), revision,
                 re.search(pack.measures.reference, plain) is not None)


def unlike(passage: Passage, run: Mapping[str, Any]) -> str:
    """Why a recorded run measured something else than the statement tells, or an empty text. An equal value alone proves nothing."""
    kind, _, behind = measured(passage)
    own, plain, found = language(passage.tag).measures, folded(passage.text)[0], facts(passage.text, passage.tag)
    if not kind and not re.search(own.basis, plain) and not _dated(passage, own.asof):
        return ""
    dates = [f for f in found if f.kind in ("date", "period") and not f.ambiguous]
    day = str(run.get("performed_at") or "")[:10]
    if dates and day and not min(map(_first, dates)) <= day <= max(map(_last, dates)):
        return f"the statement tells of {passage.text[dates[0].start:dates[-1].end]}, the recorded run is of {day}"
    versions = [str(f.value) for f in found if f.kind == "version"]
    if versions and not (kind == "change" and len(versions) == 1):  # A single version in `40% faster than version 2` is the reference.
        tested = (run.get("scope") or {}).get("version") or run.get("revision") or ""
        tested = [str(x).lower().removeprefix("v") for x in (tested if isinstance(tested, (list, tuple)) else [tested])]
        if not any(t == v or t.startswith(v + ".") for t in tested for v in versions):
            return f"the statement tells of version {', '.join(versions)}, the recorded run is of {', '.join(tested) or 'an unknown one'}"
    counts = _counts(found, behind) if kind in ("share", "score") else []
    if counts:
        people = str(run.get("population") or "")
        seen = {f.value for tag in (passage.tag, "en") for f in facts(people, tag) if f.kind == "number"}
        if not seen.intersection(f.value for f in counts):
            return f"the statement counts {passage.text[counts[0].start:counts[0].end]}, the recorded run {people or 'names no population'}"
    return ""


def _alike(group: str, known: Basis, tag: str) -> bool:
    """People who were asked prove nothing about requests."""
    return not group or not known.group or known.group == language(tag).concept(group)


def _around(passages: Sequence[Passage]) -> Iterable[tuple[Passage, str, str, list[Basis]]]:
    """Each measured statement of a page with everything that says how it was measured."""
    kinds = {p.id: measured(p) for p in passages}
    notes: list[tuple[int, Passage, Basis]] = []
    for number, passage in enumerate(passages):
        if not kinds[passage.id][0] and passage.form != "cell" and re.search(language(passage.tag).measures.basis, folded(passage.text)[0]):
            notes.append((number, passage, basis(passage, own=False)))
    for number, passage in enumerate(passages):
        kind, group, behind = kinds[passage.id]
        if kind:
            near = [b for n, p, b in notes if (n < number or n == number + 1) and passage.context[:len(p.context)] == p.context]
            yield passage, kind, group, [basis(passage, own=True, behind=behind), *(b for b in near if kind not in ("share",) or _alike(group, b, passage.tag))]


def _lacks(passage: Passage, kind: str, known: Sequence[Basis]) -> list[str]:
    plenty = {"population": any(b.size for b in known), "date": any(b.dates for b in known), "reference": known[0].reference, "revision": any(b.revision for b in known)}
    if kind in ("share", "score") and known[0].size:  # `82% of 1,200 requests` counts them. A second share in the sentence does not.
        plenty["population"] = True
    return [n for n in NEEDS[kind] if not plenty[n]]


def _numbered(passage: Passage) -> bool:
    return any(c.isdigit() for c in passage.text)


def _dated(passage: Passage, pattern: str) -> list[Fact]:
    """Dates that follow a phrase."""
    pack, found = language(passage.tag), []
    for fact in facts(passage.text, passage.tag) if _numbered(passage) else ():
        before = folded(passage.text[:fact.start])[0].rstrip()
        phrase = re.search(pattern, before)
        if fact.kind in ("date", "period") and not fact.ambiguous and phrase and not re.search(pack.attached, before[:phrase.start()].rstrip()):
            found.append(fact)
    return found


def _ends(passage: Passage) -> str | None:
    """The day after the last one of a statement that is written as if it applied."""
    own = language(passage.tag).measures
    if not _numbered(passage) or re.search(own.past, folded(passage.main)[0]):
        return None
    until = window(passage.text, passage.tag)[1]
    days = [until] if until else [(date.fromisoformat(_last(f)) + timedelta(days=1)).isoformat() for f in _dated(passage, own.ends)]
    return max(days, default=None)


def inspect(passages: Iterable[Passage], moment: str, *, max_age: int | None = None, proven: frozenset[str] = frozenset(),
            replaced: frozenset[str] = frozenset()) -> tuple[list[Relation], str | None]:
    """Doubts about the figures and dates of published pages by place, and when time alone adds the next one.

    `proven` names statements whose recorded run is judged instead, `replaced` those of a page that a later edition ended.
    """
    pages: dict[tuple[str, str], list[Passage]] = defaultdict(list)
    for passage in passages:
        if passage.state == "current" and passage.id not in replaced:
            pages[passage.source, passage.path].append(passage)
    result: list[Relation] = []
    ahead: list[str] = []

    def due(day: str) -> bool:
        """Whether the day has begun. If not, it is remembered."""
        start = f"{day}T00:00:00Z"
        if start > moment:
            ahead.append(start)
        return start <= moment

    def stale(passage: Passage, aspect: str, limit: str, last: str, since: str) -> None:
        result.append(Relation("stale", None, passage, (Difference(aspect, limit, last),), since=f"{since}T00:00:00Z"))

    for name in sorted(pages):
        members = sorted(pages[name], key=lambda p: (p.place, p.id))
        closed, old = False, set()
        for passage in members:
            if not passage.said:
                continue
            end = _ends(passage)
            if end is not None:
                if due(end):
                    stale(passage, "ended", "", _later(end, -1), end)
            elif not closed and passage.scope.effective_to and passage.scope.effective_to <= moment and window(passage.text, passage.tag)[1] is None:
                closed, end = True, passage.scope.effective_to[:10]  # The whole page ended. One entry says so.
                stale(passage, "page", "", _later(end, -1), end)
        for passage, kind, _, known in _around(members):
            if not passage.said or passage.id in proven:
                continue
            if lacks := _lacks(passage, kind, known):
                result.append(Relation("basis", None, passage, tuple(Difference(n, "", "") for n in lacks)))
            day = max(known[0].dates or [d for b in known for d in b.dates], default=None)
            told = re.search(language(passage.tag).measures.past, folded(passage.main)[0])
            if max_age is not None and day and not told:
                old.add(passage.id)
                if due(since := _later(day, max_age + 1)):
                    stale(passage, "age", f"at most {max_age} days", day, since)
        for passage in members if max_age is not None else ():
            if passage.said and passage.values and passage.id not in old and passage.id not in proven:
                day = max((_last(f) for f in _dated(passage, language(passage.tag).measures.asof)), default=None)
                if day and due(since := _later(day, max_age + 1)):
                    stale(passage, "age", f"at most {max_age} days", day, since)
    return sorted(result, key=lambda x: (x.other.source, x.other.path, x.other.place, x.other.id, x.kind)), min(ahead, default=None)
