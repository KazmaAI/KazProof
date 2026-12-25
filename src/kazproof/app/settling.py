"""Which of two language versions fits the document that decides. A difference between them blames neither page. Only what governs can tell, and only if it was compared with one of them."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
import re
from typing import Any

from ..domain import records as r
from ..domain.wire import plain
from ..evidence.links import PAIRED, TRANSLATED
from ..evidence.points import Point, key, points_of
from ..storage.store import Store
from .findings import WAITS

FITS, DIFFERS = ("same", "agrees"), ("conflict", "outdated")
KINDS = ("value", "meaning", "scope")  # differences that a statement of another document can settle. It says nothing about the name of a button or a link
MARK = "deciding"  # in `extra` of a finding, what the evaluation found out


@dataclass(frozen=True)
class Settled:
    """`original` and `version` are fits, differs or empty. `governing` names the statements that decide, `sources` their documents' sources."""

    original: str
    version: str
    governing: tuple[str, ...]
    sources: tuple[str, ...]

    @property
    def right(self) -> str:
        """The page that fits while the other one does not: original, version, neither or nothing that anybody can tell."""
        one = {"original": self.original, "version": self.version}
        if set(one.values()) == {"differs"}:
            return "neither"
        return next((k for k, x in one.items() if x == "fits" and list(one.values()).count("fits") == 1), "")


def _bare(text: str) -> str:
    return " ".join(re.findall(r"\w+", text)).casefold()


def _statements(store: Store, source: str, path: str, text: str) -> Iterator[r.Occurrence]:
    """What was read from this passage. A passage can hold several sentences, and only those that stand in it count."""
    passage = _bare(text)
    for item in map(store.get, dict.fromkeys((*store.lookup("path", f"{source} {path}", kind="occurrence"), *store.lookup("place", path, kind="occurrence")))):
        if item.source != source or item.method in PAIRED or item.state == "removed" or (item.locator.path or item.path) != path:
            continue
        said = _bare(store.get(item.claim).text)
        if said and passage and (said in passage or passage in said):
            yield item


def _side(store: Store, items: Iterable[r.Occurrence]) -> tuple[str, list[str]]:
    """Whether the statements of one passage fit what governs. One that does not is enough."""
    found: dict[str, list[str]] = {"fits": [], "differs": []}
    for item in items:
        for pair in store.referrers(item.id, kind="comparison", role="other"):
            if pair.rule and pair.governing and pair.status in ("open", "accepted") and (state := "fits" if pair.relation in FITS else "differs" if pair.relation in DIFFERS else ""):
                found[state].append(pair.governing)
    state = "differs" if found["differs"] else "fits" if found["fits"] else ""
    return state, found[state] if state else []


def weigh(store: Store, original: tuple[str, str], version: tuple[str, str], points: Iterable[Point]) -> Settled | None:
    """`original` and `version` are the source and the path of both pages. Nothing if no document that decides speaks of these passages."""
    states: dict[str, set[str]] = {"original": set(), "version": set()}
    governing: list[str] = []
    for point in (p for p in points if p.kind in KINDS):
        for name, (source, path), text in (("original", original, point.text), ("version", version, point.shown)):
            state, by = _side(store, _statements(store, source, path, text))
            states[name].add(state)
            governing += by
    one = {k: "differs" if "differs" in x else "fits" if "fits" in x else "" for k, x in states.items()}
    if not any(one.values()):
        return None
    named = [store.get(i) for i in dict.fromkeys(governing)]
    return Settled(one["original"], one["version"], tuple(f"{o.source.partition(':')[2]}/{o.locator.label()}" for o in named), tuple(dict.fromkeys(o.source.partition(":")[2] for o in named)))


def sentence(settled: Settled, original: str, version: str) -> str:
    """What to correct, in words. A page is only named as wrong if something decides that."""
    by = settled.governing[0]
    if settled.right == "version":
        return f"Correct {original}. {version} says the same as {by}, which decides."
    if settled.right == "original":
        return f"Correct {version}. {original} says the same as {by}, which decides."
    if settled.right == "neither":
        return f"Correct both pages. Neither says the same as {by}, which decides."
    if "differs" in (settled.original, settled.version):
        return f"{original if settled.original else version} does not say the same as {by}, which decides. Look at both pages."
    return ""


def _of(store: Store, found: r.Finding) -> tuple[Settled | None, str, str]:
    """What decides about one finding, with the names of the original and of the version."""
    extra = found.extra or {}
    members: Mapping[str, Any] = extra.get("members") or {}
    if len(members) != 1:  # A defect of many pages, such as a name of the program, is no question of one passage.
        return None, "", ""
    decision = store.get(next(iter(members)))
    page = store.get(r.split_ref(decision.occurrence)[0])
    for ref in decision.evidence:
        proof = store.get(ref)
        if isinstance(proof.observed, Mapping) and "points" in proof.observed:
            other = store.get(proof.selector)
            points = [p for p in points_of(proof.observed) if key(p)[:16] in members[decision.id] and not p.open]
            return weigh(store, (other.source, other.path), (page.source, page.path), points), f"{other.source.partition(':')[2]}/{other.path}", f"{page.source.partition(':')[2]}/{page.path}"
    return None, "", ""


def changes(store: Store) -> list[r.Finding]:
    """Findings between two languages whose words about the right page are not those of now."""
    result = []
    for found in [store.get(i) for status in (*WAITS, "accepted") for i in store.lookup("status", status, kind="finding")]:
        extra = plain(found.extra) or {}
        if not found.type.startswith(f"{TRANSLATED}/") or found.origin is not None or found.suggested_fix and MARK not in extra:
            continue
        settled, original, version = _of(store, found)
        told = sentence(settled, original, version) if settled else ""
        mark = {MARK: {"original": settled.original, "version": settled.version, "right": settled.right, "governing": list(settled.governing), "sources": list(settled.sources)}} if settled and told else {}
        owner = found.owner if "owner" in extra.get("decided", {}) else "docs" if settled and settled.right == "version" else "translation" if found.owner == "docs" and MARK in extra else found.owner
        new = replace(found, suggested_fix=told, owner=owner, extra={**{k: v for k, v in extra.items() if k != MARK}, **mark})
        if new != found:
            result.append(new)
    return result
