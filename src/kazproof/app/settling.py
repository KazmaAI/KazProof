"""Which of two language versions fits the document that decides. A difference between them blames neither page. Only what governs can tell, and only if it was compared with one of them."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
import re
from typing import Any

from ..compare.matching import measure
from ..compare.translated import shared
from ..domain import records as r
from ..domain.wire import plain
from ..evidence import judged
from ..evidence.links import PAIRED, TRANSLATED
from ..evidence.points import Point, key, points_of
from ..extract.quantities import counted, facts, named, rhythms
from ..storage.store import Store
from .findings import WAITS
from .reader import quick
from .waiting import go_on

FITS, DIFFERS = ("same", "agrees"), ("conflict", "outdated")
KINDS = ("value", "meaning", "scope")  # differences that a statement of another document can settle. It says nothing about the name of a button or a link
WHOLE = 0.65  # share of the words of a sentence that a rule has to have before it contradicts the sentence for certain
MARK = "deciding"  # in `extra` of a finding, what the evaluation found out


@dataclass(frozen=True)
class Settled:
    """`original` and `version` are fits, differs or empty. `governing` names the statements that decide, `sources` their documents' sources."""

    original: str
    version: str
    governing: tuple[str, ...]
    sources: tuple[str, ...]
    stated: bool = True  # Both pages state what differs. If one only seems to lack it, or words tell the difference, a person has to look.

    @property
    def right(self) -> str:
        """The page that fits while the other one does not: original, version, neither or nothing that anybody can tell."""
        if not self.stated:
            return ""
        one = {"original": self.original, "version": self.version}
        if set(one.values()) == {"differs"}:
            return "neither"
        return next((k for k, x in one.items() if x == "fits" and list(one.values()).count("fits") == 1), "")


def _bare(text: str) -> str:
    return " ".join(re.findall(r"\w+", text)).casefold()


def _statements(store: Store, source: str, path: str, text: str, line: int | None) -> list[r.Occurrence]:
    """What was read from this passage. A sentence can hold two statements, and a cell stands in a longer one. If several places have the same words, the line tells which one it is. What an earlier audit wrote down about it was read here as well, so that is no second statement."""
    passage, whole, near = _bare(text), [], []
    for item in map(store.get, dict.fromkeys((*store.lookup("path", f"{source} {path}", kind="occurrence"), *store.lookup("place", path, kind="occurrence")))):
        if item.source != source or item.method in (*PAIRED, "import") or item.state == "removed" or (item.locator.path or item.path) != path:
            continue
        said = _bare(store.get(item.claim).text)
        if said and passage and (f" {said} " in f" {passage} " or f" {passage} " in f" {said} "):
            (whole if said == passage else near).append(item)
    found = whole or near
    there = [x for x in found if line and x.locator.start_line and x.locator.start_line <= line <= x.locator.end_line]
    found = there or found
    return found if whole or all(_bare(store.get(x.claim).text) in passage for x in found) or len(found) == 1 else []  # Nobody knows which row a cell belongs to.


def _values(text: str, tag: str) -> tuple[set[tuple[Any, ...]], set[tuple[Any, ...]]]:
    """Everything in a text that counts or measures something, in the same units for every language, and how often something happens."""
    found, often = [*facts(text, tag), *(f for _, f in counted(text, tag))], {x.pace for x in rhythms(text, tag) if not x.stated}
    days = {(x.kind, x.name) for x in named(text, tag)}
    return {*((measure(f), str(f.base), str(f.high), f.per) for f in found), *days} or often, often


def _pairs(store: Store, items: Iterable[r.Occurrence]) -> list[r.Comparison]:
    """How these statements stand to those that govern."""
    return [x for item in items for x in store.referrers(item.id, kind="comparison", role="other") if x.rule and x.governing and x.status in ("open", "accepted")]


def _several(store: Store, governing: Iterable[str], mine: tuple[str, str]) -> bool:
    """Whether what governs has more values of the same kind than this text, as a row with two prices has. Then nobody knows which one is meant."""
    claims = [store.get(store.get(i).claim) for i in governing]
    ruling, own = Counter(k for k, *_ in {v for c in claims for v in _values(c.text, c.language)[0]}), Counter(k for k, *_ in _values(*mine)[0])
    return any(ruling[k] > max(1, n) for k, n in own.items())


def _about(store: Store, pair: r.Comparison) -> bool:
    """Whether what governs speaks of the same thing as the whole sentence, and not only of one word in it. `Team, per month: $24` says nothing about what an additional person costs."""
    one, rule = (store.get(store.get(i).claim) for i in (pair.other, pair.governing))
    return shared(one.text, one.language, rule.text, rule.language) >= WHOLE


def _stated(point: Point, mine: tuple[str, str], theirs: tuple[str, str]) -> bool:
    """Whether both sides say for certain what differs: each its own value, or each the opposite of the other. A word that only one of them has proves less."""
    if point.kind != "value":
        return point.opposed
    own, far = _values(*mine)[0], _values(*theirs)[0]
    return bool(own - far) and bool(far - own)


def _one(store: Store, point: Point, mine: tuple[str, str], theirs: tuple[str, str], pairs: list[r.Comparison], others: list[r.Comparison]) -> tuple[str, list[str]]:
    """Whether one side of a difference fits what governs, with the statements that show it. `mine` and `theirs` are the text and the language of both sides.

    A statement can agree with what governs and still differ from the other language in something of which nothing governs, such as a second amount in the same sentence."""
    if against := [x.governing for x in pairs if x.relation in DIFFERS]:
        if point.kind == "value" and _several(store, against, mine) or not any(x.relation in DIFFERS and _about(store, x) for x in pairs):
            return "", []
        return "differs", against
    known = {x.governing for x in others if x.relation != "unclear"}
    good = [x for x in pairs if x.relation in FITS and (x.governing in known or store.get(store.get(x.governing).claim).language != theirs[1])]  # If the page in the language of the rule does not surely speak of the same thing, the other one hardly does.
    if point.kind != "value":  # A denial or a condition holds for the whole sentence, so that one has to be the same, or the other side was found to be different.
        whole = {_bare(mine[0])}
        apart = {x.governing for x in others if x.relation in (*DIFFERS, "qualifier")}
        good = [x for x in good if _bare(store.get(store.get(x.other).claim).text) in whole and (x.relation == "same" or x.governing in apart)]
    else:
        if not good and all(x.relation == "unclear" for x in pairs):  # The other side was compared with what governs, and both sides are one sentence in two languages. So the same document speaks of this side too, although no word of it was known.
            good = [x for x in others if x.relation in DIFFERS]
        (own, often), (far, _) = _values(*mine), _values(*theirs)

        def says(ident: str) -> bool:
            """Whether what governs names each value that only this side has, and none that only the other side has."""
            claim = store.get(store.get(ident).claim)
            ruling, how_often = _values(claim.text, claim.language)
            return own - far <= ruling and not (far - own) & ruling and not (often and how_often and often.isdisjoint(how_often))
        good = [x for x in good if own - far and says(x.governing)]
    return ("fits", [x.governing for x in good]) if good else ("", [])


def weigh(store: Store, original: tuple[str, str], version: tuple[str, str], points: Iterable[Point]) -> Settled | None:
    """`original` and `version` are the source and the path of both pages. Nothing if no document that decides speaks of what differs."""
    states: dict[str, set[str]] = {"original": set(), "version": set()}
    governing: dict[str, list[str]] = {"original": [], "version": []}
    stated = True
    for point in (p for p in points if p.kind in KINDS):
        sides = [_statements(store, *original, point.text, point.line), _statements(store, *version, point.shown, point.shown_line)]
        if not (pairs := [_pairs(store, x) for x in sides]) or not any(pairs):
            for state in states.values():
                state.add("")
            continue
        tongues = [next((x.language for x in side), "") for side in sides]
        texts = [(point.text, tongues[0]), (point.shown, tongues[1])]
        stated = stated and _stated(point, *texts)
        for n, name in enumerate(states):
            state, by = _one(store, point, texts[n], texts[1 - n], pairs[n], pairs[1 - n])
            states[name].add(state)
            governing[name] += by
    one = {k: "differs" if "differs" in x else "fits" if x == {"fits"} else "" for k, x in states.items()}
    if not any(one.values()):
        return None
    if set(one.values()) == {"differs"} and not (both := [x for x in governing["original"] if x in governing["version"]]):
        one["version"] = ""  # Two documents decide here, and each of them speaks of one page only.
    first = "version" if one["original"] != "fits" and one["version"] == "fits" else "original"  # The sentence names the document that shows it.
    named_ = [store.get(i) for i in dict.fromkeys([*(both if set(one.values()) == {"differs"} else ()), *governing[first], *governing["original"], *governing["version"]])]
    return Settled(one["original"], one["version"], tuple(f"{o.source.partition(':')[2]}/{o.locator.label()}" for o in named_), tuple(dict.fromkeys(o.source.partition(":")[2] for o in named_)), stated)


def rules(store: Store, item: r.Finding) -> list[dict[str, str]]:
    """The words of the documents that decide which of two languages is right. Whoever reads “Correct this page” has to see the rule beside it, because KazProof can be wrong."""
    found = []
    for label in ((item.extra or {}).get(MARK) or {}).get("governing", ()):
        source, _, rest = label.partition("/")
        path = max((x for x in (rest, *(rest[:n] for n, c in enumerate(rest) if c in ": "))  if store.lookup("path", f"{r.named_id('source', source)} {x}", kind="occurrence")), key=len, default="")
        for one in map(store.get, store.lookup("path", f"{r.named_id('source', source)} {path}", kind="occurrence") if path else ()):
            if one.state != "removed" and one.locator.label() == rest and one.method not in PAIRED:
                found.append({"place": label, "text": store.get(one.claim).text, "language": one.language})
                break
    return found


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
        return f"{original if settled.original == 'differs' else version} does not say the same as {by}, which decides. Look at both pages."
    if "fits" in (settled.original, settled.version):
        return f"{original if settled.original == 'fits' else version} says the same as {by}, which decides. Look at both pages."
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
    store, result = quick(store), []
    for found in [store.get(i) for status in (*WAITS, "accepted") for i in store.lookup("status", status, kind="finding")]:
        go_on()
        extra = plain(found.extra) or {}
        if not found.type.startswith(f"{TRANSLATED}/") or found.origin is not None or found.suggested_fix and MARK not in extra:
            continue
        if judged.MARKED in extra:
            continue  # The judge said which page has to change.
        settled, original, version = _of(store, found)
        told = sentence(settled, original, version) if settled else ""
        mark = {MARK: {"original": settled.original, "version": settled.version, "right": settled.right, "governing": list(settled.governing), "sources": list(settled.sources)}} if settled and told else {}
        owner = found.owner if "owner" in extra.get("decided", {}) else "docs" if settled and settled.right == "version" else "translation" if found.owner == "docs" and MARK in extra else found.owner
        new = replace(found, suggested_fix=told, owner=owner, extra={**{k: v for k, v in extra.items() if k != MARK}, **mark})
        if new != found:
            result.append(new)
    return result
