"""Compare the statements of governing documents with those of other pages, check figures and dates, and keep what a person decided about each."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..compare import figures
from ..compare.documents import VERSION, Difference, Relation, closest, duplicates, match, peers, states
from ..compare.matching import Passage
from ..domain import records as r
from ..domain.errors import Conflict, InvalidInput
from ..domain.wire import digest, plain
from ..evidence.authority import Authority, next_boundary
from ..evidence.links import PAIRED as WHOLE_PAGES
from ..evidence.stated import Glossary, passage_of
from ..extract.statements import LONGEST
from ..observe import affected
from ..project import Project, Rule, load_project
from ..storage.store import Change, Clock, Store, system_clock
from . import extracting, pairing
from .capture import completeness, current_view, dated, latest_snapshot, source_record, take
from .following import Captures, followed
from .meanwhile import untouched
from .outcome import Outcome, count, unread_line
from .policy import moment_of, policy_digest
from .reader import Quick, quick
from .waiting import each
from .workspace import open_store

BATCH = 1000
SHOWN = 10
WORK = ("conflict", "outdated", "disagreement", "stale", "upcoming", "unclear", "qualifier", "basis", "missing", "extra", "order")  # What a person has to look at, most urgent first.
AGREES = ("same", "agrees")
STATED = ("claim", "occurrence")  # what somebody links to a statement does not change its words
PAIRED = (*AGREES, "conflict", "outdated", "upcoming", "unclear", "qualifier")
FIGURES = ("basis", "stale")  # About one statement alone.
SAVED = ("totals", "pages", "skipped", "unmatched", "uncovered", "duplicates", "notes", "foreign", "closest", "aside")


@dataclass
class Compared:
    """What this comparison found. `changed` holds the records that are new or say something else than before."""

    changed: list[r.Comparison] = field(default_factory=list)
    totals: dict[str, dict[str, int]] = field(default_factory=dict)
    pages: dict[str, int] = field(default_factory=dict)  # what the published pages show without any governing document
    skipped: dict[str, dict[str, int]] = field(default_factory=dict)
    unmatched: dict[str, list[str]] = field(default_factory=dict)
    uncovered: dict[str, list[str]] = field(default_factory=dict)
    duplicates: list[list[str]] = field(default_factory=list)
    notes: list[dict[str, str]] = field(default_factory=list)
    foreign: dict[str, dict[str, int]] = field(default_factory=dict)  # statements without a governing one by language, if nothing that governs is in it

    closest: dict[str, dict[str, list[Any]]] = field(default_factory=dict)  # by rule and statement, the nearest one that governs and how near it is, for what has no counterpart
    aside: list[dict[str, Any]] = field(default_factory=list)  # pages that call themselves replaced, a draft or an archive, so that nobody compared them

    @property
    def opened(self) -> list[r.Comparison]:
        return [c for c in self.changed if c.status == "open" and c.relation in WORK]


def compared(store: Store) -> r.Run | None:
    """The newest finished comparison. Once there is one, it is repeated with every evaluation."""
    return store.latest("compare")


def _lost(store: Store, items: Iterable[r.Occurrence]) -> set[str]:
    """Statements that a person or an import recorded and that their page does not say any more. A person decides what becomes of them, but nothing can disagree with words that are gone."""
    seen, changed, lost = Captures(store), [], set()
    for item in items:
        now, then, path = seen.now(item.source), seen.then(item), item.locator.path or item.path
        if now is None or then is None:
            lost |= {item.id} if item.status == "missing" else set()
        elif getattr(now.entry(path), "content", None) != getattr(then.entry(path), "content", None):
            changed.append(item)
    return lost | {x.id for x in followed(store, changed) if x.status == "missing"}


def _passages(store: Store, project: Project, name: str, glossary: Glossary, followed_: set[str]) -> Iterator[tuple[Passage, r.Claim, bool]]:
    """`True` marks a statement of a page that has a later edition."""
    source = source_record(project, next(s for s in project.sources if s.id == name))
    items = [x for x in store.referrers(source.id, kind="occurrence", role="source") if x.state != "removed" and x.method not in WHOLE_PAGES and (x.status == "resolved" or x.status == "missing" and x.method != extracting.METHOD)]
    recorded = [x for x in items if x.method != extracting.METHOD]  # One that was lost can be back. The evaluation notices that later than this comparison.
    if recorded:
        followed_.add(name)
    lost = _lost(store, recorded)
    for item in each(items, f"Collecting the statements of {name}"):
        if item.id in lost:
            continue
        claim = store.get(item.claim)
        passage = passage_of(item.id, claim, glossary, source=name, path=item.locator.path or item.path, place=item.locator.start_byte or 0, outer=source.scope, state=item.state)
        if item.ended:
            scope = passage.scope
            until = min(filter(None, (scope.effective_to, item.ended)))
            passage = replace(passage, state="archived") if scope.effective_from and scope.effective_from >= until else replace(passage, scope=replace(scope, effective_to=until))
        yield passage, claim, bool(item.ended)


def _name(rule: Rule | None, relation: Relation) -> str:
    """A pair keeps its ID while its relation changes. What concerns a whole list or page has its own."""
    detail = relation.differences[0].other if relation.kind == "missing" else "age" if relation.kind == "stale" and relation.differences[0].aspect == "age" else ""
    alone = None if relation.kind in PAIRED else [relation.kind, detail]
    return r.make_id("comparison", rule.id if rule else None, alone, *(p.id if p else None for p in (relation.governing, relation.other)))


def _contrast(item: Difference) -> r.Contrast:
    return r.Contrast(aspect=item.aspect, governing=item.governing[:400], other=item.other[:400])


def _said(claim: r.Claim) -> list[Any]:
    # The dates of an edition are left out, so that an answer also holds for the next edition with the same sentence.
    return [claim.text, *(plain(getattr(claim, n)) for n in r.MATERIAL if n != "scope"), plain(claim.scope.dims)]


def _same_words(store: Store, seen: Captures, known: r.Comparison, claims: Mapping[str, r.Claim]) -> bool:
    """Whether nobody changed the statements of an answered pair, although another version of kazproof reads something else in them."""
    event = store.order(known.ref)
    for ident in filter(None, (known.governing, known.other, known.also)):
        then, now = store.until(ident, event), claims.get(ident)
        if then is None or now is None or (claim := store.get(then.claim)).text != now.text:
            return False
        if (claim.context != now.context or plain(claim.scope.dims) != plain(now.scope.dims)) and not _same_file(seen, then):
            return False
    return True


def _same_file(seen: Captures, then: r.Occurrence) -> bool:
    path = then.locator.path or then.path
    before, after = (view.entry(path) if view is not None else None for view in (seen.then(then), seen.now(then.source)))
    return before is not None and after is not None and before.blob == after.blob


def _answer(known: r.Comparison, new: r.Comparison, updated: bool) -> str:
    """What the answer about the relation of then says about the one of now, or nothing. `updated` allows another word of kazproof for how two sentences agree or differ. The same version changes it only if a date or an edition did.

    The judge says whether the sentences agree. If kazproof held them for equal then and does not any more, the same answer accepts what it dismissed, and the other way round."""
    if updated and known.relation in PAIRED and new.relation in PAIRED and "upcoming" not in (known.relation, new.relation):
        if (known.relation in AGREES) == (new.relation in AGREES):
            return known.status
        if known.role is None or known.status == "open":
            return ""  # Whether a person meant that they agree, only that person knows.
        return "accepted" if known.status == "dismissed" and known.reason.partition(": ")[0] in ("supported", "contradicted", "conflict") else "dismissed"
    same = known.relation == new.relation and known.also == new.also and known.since == new.since and (known.relation not in FIGURES or known.differences == new.differences)
    return known.status if same else ""


def _record(project: Project, rule: Rule | None, relation: Relation, claims: dict[str, r.Claim], known: r.Comparison | None, same: Callable[[r.Comparison, r.Comparison], str] = lambda known, new: "") -> r.Comparison:
    """An answer holds until one of the statements says something else or the relation changes. An accepted pair is judged by the evaluation from then on. `same` gives the answer again if only kazproof reads something else."""
    governing, other, also = (p.id if p else None for p in (relation.governing, relation.other, relation.also))
    said = [_said(c) if (c := claims.get(i)) else None for i in (governing, other, also)]
    since = relation.since if relation.kind == "upcoming" else None
    detail = relation.differences[0].other if relation.kind == "missing" else [plain(d) for d in map(_contrast, relation.differences)] if relation.kind in FIGURES else None
    question = rule.question if rule else "measurement" if relation.kind == "basis" or detail and relation.differences[0].aspect == "age" else "publication"
    new = r.Comparison(id=_name(rule, relation), rev=1, project=project.project, rule=rule.id if rule else None, question=question, relation=relation.kind,
                       key=digest([relation.kind, since, said, detail]), governing=governing, other=other, also=also, since=relation.since,
                       differences=tuple(map(_contrast, relation.differences)), page=f"{r.named_id('source', relation.page[0])} {relation.page[1]}" if relation.page else None)
    if known is None or known.status == "closed":
        return new
    if known.status == "accepted" and known.role is None or known.key == new.key:
        return replace(new, status=known.status, actor=known.actor, reason=known.reason, role=known.role)
    if (known.role is not None or known.status == "dismissed") and (known.governing, known.other) == (governing, other) and (status := same(known, new)):
        return replace(new, status=status, actor=known.actor, reason=known.reason, role=known.role)
    if known.role is not None:  # The judge saw other words.
        return new
    if known.status == "dismissed":
        return replace(new, reason=f"{known.actor} dismissed an earlier version: {known.reason}")
    return new


def _elsewhere(store: Store, versions: list[tuple[int, str]], item: r.Comparison, engine: str) -> bool:
    """Whether another version of the comparison had found what this answer is about."""
    event = store.order(item.ref)
    return next((name for at, name in reversed(versions) if at <= event), engine) != engine


def _removed(store: Store, item: r.Comparison) -> bool:
    return any(store.get(i).state == "removed" for i in (item.governing, item.other) if i)


def governed(store: Store, project: Project) -> list[Rule]:
    """Rules whose authority is a document. Statements about behavior are checked against code and settings instead."""
    read = set(extracting.extracted(store))
    pages = {s.id for s in project.sources if s.role in extracting.ROLES or r.named_id("source", s.id) in read}
    return [x for x in project.rules if pages.intersection(x.authority)]


def published(project: Project) -> list[str]:
    """Sources that readers see. What a policy demands is no measured figure."""
    return [s.id for s in project.sources if s.role in extracting.ROLES and s.role != "obligation"]


@dataclass
class Collection:
    """Statements of the sources, read once for all rules."""

    store: Store
    project: Project
    glossary: Glossary
    known: dict[str, list[Passage]] = field(default_factory=dict)
    claims: dict[str, r.Claim] = field(default_factory=dict)
    asides: dict[str, list[Passage]] = field(default_factory=dict)  # sentences that assert nothing, but may tell how a figure was measured
    replaced: set[str] = field(default_factory=set)
    followed: set[str] = field(default_factory=set)  # sources whose next capture can change the answer, although nobody recorded anything

    def of(self, names: Iterable[str]) -> list[Passage]:
        for name in names:
            if name not in self.known:
                found = list(_passages(self.store, self.project, name, self.glossary, self.followed))
                self.known[name] = [p for p, _, _ in found if p.said]
                self.asides[name] = [p for p, _, _ in found if not p.said and p.form != "command" and len(p.text) <= LONGEST]  # Nobody looked into a longer one before either.
                self.claims.update((p.id, c) for p, c, _ in found)
                self.replaced.update(p.id for p, _, ended in found if ended)
        return [p for n in names for p in self.known[n]]


def _silent(store: Store, name: str) -> str:
    """Why nothing is known from a source."""
    ident = r.named_id("source", name)
    if current_view(store, ident) is None:
        return "it was not captured yet, run kazproof snapshot"
    if extracting.bare(store, [ident]):
        return "it holds no page"
    return "no statement was found on its pages" if ident in extracting.extracted(store) else "its pages were not read yet, run kazproof extract"


def _misread(store: Store, relation: Relation) -> bool:
    """Whether one of the two pages is not written in the language that it was read in. Then nobody knows what it lacks."""
    places = ((relation.governing.source, relation.governing.path), relation.page) if relation.governing and relation.page else ()
    found = (store.find(r.make_id("coverage", extracting.METHOD_COVERAGE, r.named_id("source", name), path)) for name, path in places)
    return any(g.reason == "language" for x in found if x is not None for g in x.inaccessible)


def _apply(rule: Rule, pages: Collection, result: Compared, moment: str) -> tuple[list[Relation], set[str]]:
    """The relations under one rule, and the statements of its targets that no document covers."""
    sources = {s.id: s for s in pages.project.sources}
    barred = [n for n in rule.authority if sources[n].approval == "draft" or rule.require_approval and sources[n].approval != "approved"]
    for name in barred:
        result.notes.append({"source": name, "subject": f"rule {rule.id}", "reason": "not_approved", "detail": "it is not marked as approved and governs nothing"})
    for name in (*rule.authority, *rule.targets):
        if name not in barred and not pages.of([name]):
            result.notes.append({"source": name, "subject": f"rule {rule.id}", "reason": "no_statements", "detail": _silent(pages.store, name)})
            pages.followed.add(name)  # Another capture can have a page.
    mine, theirs = pages.of([n for n in rule.authority if n not in barred]), pages.of(rule.targets)
    covered = {p.id for p in (*mine, *theirs) if Authority.covers(rule, pages.claims[p.id])}
    found = match(mine, theirs, moment)
    lost = [x for x in found.relations if x.kind == "missing" and _misread(pages.store, x)]
    found = replace(found, relations=[x for x in found.relations if x not in lost], uncovered=[*found.uncovered, *(x.governing for x in lost if x.governing)])
    alike = [x for x in found.relations if x.kind == "similar"]  # Words in common are no counterpart, so both sides count as having none.
    paired = {x.governing.id for x in found.relations if x.kind != "similar" and x.governing}
    unmatched = sorted([*found.unmatched, *(x.other for x in alike if x.other)], key=lambda p: p.at)
    uncovered = sorted({p.id: p for p in (*found.uncovered, *(x.governing for x in alike if x.governing and x.governing.id not in paired))}.values(), key=lambda p: p.at)
    beside = [p for n in (*rule.authority, *rule.targets) for p in (*pages.of([n]), *pages.asides[n])]
    relations = [*(x for x in found.relations if x.kind != "similar"), *(replace(x, kind="disagreement") for x in (*_together(peers(mine, moment, beside), found.clashes), *peers(unmatched, moment, beside)))]
    relations = [x for x in relations if any(p and p.id in covered for p in (x.governing, x.other))]
    result.unmatched[rule.id] = [p.id for p in unmatched if p.id in covered]
    result.closest[rule.id] = {ident: [near.id, Decimal(str(score))] for ident, (near, score) in closest(found.index, [p for p in unmatched if p.id in covered and states(p)]).items()} if found.index else {}
    result.uncovered[rule.id] = [p.id for p in uncovered if p.id in covered]
    spoken = {p.tag.partition("-")[0] for p in mine}
    result.foreign[rule.id] = dict(sorted(Counter(p.tag for p in unmatched if spoken and p.id in covered and p.tag.partition("-")[0] not in spoken).items()))
    result.skipped[rule.id] = dict(sorted(found.skipped.items()))
    result.totals[rule.id] = {**dict(sorted(Counter(x.kind for x in relations).items())), "unmatched": len(result.unmatched[rule.id]), "uncovered": len(result.uncovered[rule.id])}
    return relations, {p.id for p in unmatched}


def _measured(store: Store) -> set[str]:
    """Statements whose figure rests on a recorded run."""
    receipts = set(store.ids("selector", form="receipt"))
    return {claim for _, claim, selector in store.values("binding", "claim", "selector", role="decisive") if selector in receipts} if receipts else set()


def _gone(store: Store) -> list[str]:
    """Statements that `_passages` leaves out because the evaluation did not find them on their page. It writes that down after the comparison, and changes no statement with it."""
    return [ident for ident, method, status, state in store.values("occurrence", "method", "status", "state") if state != "removed" and status != "resolved" and (status != "missing" or method == extracting.METHOD)]


def _together(*lists: Iterable[Relation]) -> list[Relation]:
    """Each pair once."""
    return list({(x.governing.id, x.other.id): x for found in reversed(lists) for x in found}.values())


def _alone(pages: Collection, result: Compared, moment: str, governed_: list[tuple[Rule, set[str]]], paired: set[frozenset[str]], decided: Iterable[str] = ()) -> tuple[list[Relation], str | None]:
    """What published pages show by themselves: contradictions that no rule covers, figures without a basis, and dates that have passed."""
    store, project, names = pages.store, pages.project, published(pages.project)
    ruling = {n for rule, _ in governed_ for n in rule.authority}
    loose = [p for n in names if n not in ruling for p in pages.of([n]) if all(p.id in open_ for rule, open_ in governed_ if n in rule.targets)]
    relations = [replace(x, kind="disagreement") for x in peers(loose, moment, [p for n in names for p in (*pages.of([n]), *pages.asides[n])]) if frozenset((x.governing.id, x.other.id)) not in paired]
    measured = _measured(store)
    everything = [*pages.of(names), *(p for n in names for p in pages.asides[n])]
    doubts, until = figures.inspect(everything, moment, max_age=project.max_age_days, replaced=frozenset(pages.replaced), decided=frozenset(decided),
                                    proven=frozenset(p.id for p in everything if pages.claims[p.id].id in measured))
    result.pages = dict(sorted(Counter(x.kind for x in (*relations, *doubts)).items()))
    return [*relations, *doubts], until


def _aside(store: Store, project: Project, moment: str) -> list[dict[str, Any]]:
    """Pages that hold no more or not yet, by what they say about themselves, by a later edition or by their date. Nothing on them was compared, and whoever expects that has to hear it."""
    found, deciding = [], {n for rule in governed(store, project) for n in rule.authority}
    for name in sorted({*deciding, *(n for rule in governed(store, project) for n in rule.targets), *published(project)}):
        for page in store.referrers(r.named_id("source", name), kind="coverage"):
            if page.method != extracting.METHOD_COVERAGE or page.status not in ("checked", "partial"):
                continue
            extra = page.extra or {}
            state, until = extra.get("state") or "current", min(filter(None, (extra.get("ends"), (extra.get("scope") or {}).get("effective_to"))), default=None)
            if state == "current":
                state = "archived" if extra.get("ends") == "" else "ended" if until and until <= moment else state
            if state != "current":
                found.append({"source": name, "path": page.path, "state": state, "told": extra.get("told") or "", "governs": name in deciding})
    return sorted(found, key=lambda x: (not x["governs"], x["source"], x["path"]))


ASIDE = {"archived": "holds no more", "draft": "is a draft", "ended": "ended"}


def aside_lines(found: Iterable[dict[str, Any]]) -> list[str]:
    found = [*found]
    lines = [f"  {x['source']}/{x['path']}  {ASIDE.get(x['state'], x['state'])}{' and decides nothing' if x['governs'] else ''}" + (f": {x['told'][:160]}" if x["told"] else "") for x in found[:SHOWN]]
    return [f"Set aside, and compared with nothing: {count(len(found), 'page')}", *lines, *([f"  {len(found) - SHOWN} more in --json"] if len(found) > SHOWN else [])] if found else []


def _captures(store: Store, names: Iterable[str]) -> dict[str, str | None]:
    """A recorded statement counts as long as its page has it. So another capture can change the answer, although nobody recorded anything."""
    return {name: found.id if (found := latest_snapshot(store, r.named_id("source", name))) else None for name in sorted(names)}


def refresh(store: Store, project: Project, moment: str, *, actor: str) -> Compared:
    """Compare again if a statement, a rule, a name or a date changed anything. Otherwise nothing is compared, and only an answer that somebody gave since is carried over to an equal pair."""
    result, glossary = Compared(), Glossary(project.terms)
    basis = {"engine": f"{VERSION}.{figures.VERSION}", "policy": policy_digest(project), "terms": digest(glossary.wire), "statements": store.last_change(STATED, ignoring=(*affected.EVALUATION, pairing.OPERATION)), "measured": digest(sorted(_measured(store))), "gone": digest(_gone(store)), "withheld": store.mark}
    last = compared(store)
    if last is not None and all(plain(last.stats.get(k)) == v for k, v in basis.items()) and _captures(store, plain(last.stats.get("captures") or {})) == plain(last.stats.get("captures")) and last.stats["moment"] <= moment and (last.stats["until"] is None or moment < last.stats["until"]):
        for name in SAVED:
            if name in last.stats:  # An earlier version kept less.
                setattr(result, name, plain(last.stats[name]))
        _carry(store, result, actor)
        return result
    run = store.start_run("compare", digest([basis, moment]), owner=actor)
    run.advance(run.cursor, {"moment": moment})
    pages = Collection(store, project, glossary)
    known = {c.id: c for c in store.heads("comparison")}
    answered = {(c.rule, c.other, c.key): c for c in known.values() if c.status in ("accepted", "dismissed") and c.role is None}
    pending: dict[str, r.Comparison] = {}
    seen, versions = Captures(store), [(x.stats.get("event") or store.event_at(x.finished_at), x.stats["engine"]) for x in store.runs("compare") if x.status == "completed" and x.stats and "engine" in x.stats]
    carried: list[r.Comparison] = []
    applied = [(rule, *_apply(rule, pages, result, moment)) for rule in governed(store, project)]
    paired = {frozenset(p.id for p in (x.governing, x.other) if p) for _, found, _ in applied for x in found}
    alone, passing = _alone(pages, result, moment, [(rule, open_) for rule, _, open_ in applied], paired, {x.other.id for _, found, _ in applied for x in found if x.other and x.governing and x.kind in PAIRED})
    for rule, found in (*((rule, found) for rule, found, _ in applied), (None, alone)):
        for relation in each(found, "Noting the differences"):
            name = _name(rule, relation)
            item = _record(project, rule, relation, pages.claims, known.get(name), lambda x, new: _answer(x, new, _elsewhere(store, versions, x, str(basis["engine"]))) if _same_words(store, seen, x, pages.claims) else "")
            if item.status == "open" and (before := answered.get((item.rule, item.other, item.key))):
                item = replace(item, status=before.status, role=None, actor=before.actor, reason=before.reason)
                carried += [item] if item.status == "accepted" else []
            pending[name] = item
    result.aside = _aside(store, project, moment)
    result.duplicates = [[p.id for p in group] for group in duplicates(p for name in sorted(pages.known) for p in pages.known[name])]
    for item in known.values():  # An answer outlives a pair that is only out of sight, such as while a page is a draft.
        if item.id not in pending and item.status == "open" and item.role is not None and not _removed(store, item) and _elsewhere(store, versions, item, str(basis["engine"])) and _same_words(store, seen, item, pages.claims):
            continue  # The judge confirmed it. That another version does not see it any more is no reason to forget that.
        if item.id not in pending and item.status != "closed" and (item.status == "open" or _removed(store, item)):
            pending[item.id] = replace(item, status="closed")
    records = [pending[i] for i in sorted(pending)]
    for start in range(0, len(records), BATCH):
        with store.change("compare", actor=actor, reason=f"Compared at {moment}") as change:
            for record in each(records[start:start + BATCH], "Noting the differences", start, len(records)):
                saved = change.save(record)
                if record.id not in known or saved.rev != known[record.id].rev:
                    result.changed.append(saved)
    _linked(store, carried, actor)
    until = min(filter(None, (next_boundary((p.scope for passages in pages.known.values() for p in passages), moment), passing)), default=None)
    run.finish("completed", {**basis, "captures": _captures(store, pages.followed), "moment": moment, "until": until, "event": store.last_event()[0], **{n: getattr(result, n) for n in SAVED}})
    return result


def _linked(store: Store, carried: Iterable[r.Comparison], actor: str) -> None:
    if carried:
        with store.change("compare", actor=actor, reason="The next edition says the same") as change:
            for item in carried:
                _link(store, change, item)


def _carry(store: Store, result: Compared, actor: str) -> None:
    """An answer counts for every pair with the same words under the same rule, also for one that was open when somebody gave it."""
    answered = {(rule, other, key): (status, who, reason) for _, rule, other, key, status, who, reason, role in store.values("comparison", "rule", "other", "key", "status", "actor", "reason", "role", status=("accepted", "dismissed")) if role is None}  # The judge looks at each pair itself.
    alike = [i for i, rule, other, key in store.values("comparison", "rule", "other", "key", status="open") if (rule, other, key) in answered] if answered else []
    if not alike:
        return
    with store.change("compare", actor=actor, reason="Somebody gave the answer for an equal pair") as change:
        for item in map(store.get, alike):
            status, who, reason = answered[item.rule, item.other, item.key]
            result.changed.append(change.save(replace(item, status=status, role=None, actor=who, reason=reason)))
    _linked(store, [x for x in result.changed if x.status == "accepted"], actor)


def follow(store: Store, project: Project, moment: str, *, actor: str) -> Compared:
    """Repeat the comparison with every evaluation, once somebody asked for one. That holds as well if nobody may go on from its results, because documents were withdrawn since."""
    return refresh(store, project, moment, actor=actor) if store.ran("compare") else Compared()


# Showing and answering --------------------------------------------------------------------------------------

def place(store: Store, ident: str | None) -> dict[str, Any] | None:
    if ident is None:
        return None
    item = store.get(ident)
    claim = store.get(item.claim)
    return {"occurrence": ident, "claim": claim.id, "source": item.source.partition(":")[2], "path": item.locator.path or item.path, "line": item.locator.line, "at": item.locator.inside,
            "language": item.language, "text": claim.text, "heading": list(item.locator.heading)}


def row(store: Store, item: r.Comparison) -> dict[str, Any]:
    return {"comparison": item.id, "rule": item.rule, "question": item.question, "relation": item.relation, "status": item.status, "since": item.since, "reason": item.reason,
            "differences": plain(item.differences), "governing": place(store, item.governing), "other": place(store, item.other), "also": place(store, item.also)}


def spot(store: Store, ident: str) -> str:
    """Where a statement stands, as `at` says it for a whole row."""
    item = store.get(ident)
    return at({"source": item.source.partition(":")[2], "path": item.locator.path or item.path, "at": item.locator.inside})


def at(side: dict[str, Any]) -> str:
    return f"{side['source']}/{side['path']}{'' if side['at'].startswith(':') else ' '}{side['at']}".rstrip()


def told(item: dict[str, Any]) -> list[str]:
    """One line for each difference, or one for everything that a figure or a date lacks."""
    found = item["differences"]
    if item["relation"] == "basis":
        return [f"does not say {', '.join(figures.LACKS[d['aspect']] for d in found)}"]
    if item["relation"] == "stale":
        aspect, limit, last = found[0]["aspect"], found[0]["governing"], found[0]["other"]
        if aspect == "over":
            return [f"this period is over, it lasted from {limit} to {last}"]
        return [f"rests on {last}, allowed is {limit}" if aspect == "age" else f"{'the page' if aspect == 'page' else 'it'} ended on {last} and reads as current"]
    side = "first" if item["relation"] == "disagreement" else "governing"
    return [f"{d['aspect']}: {d['other'] or 'not stated'}, {side}: {d['governing'] or 'not stated'}" for d in found[:4]]


def grouped(rows: list[dict[str, Any]], shown: int | None = SHOWN) -> tuple[list[str], int]:
    """One entry for each governing statement and relation, because one correction usually settles all of its places."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in rows:
        anchor = item["governing"] or item["other"]
        groups.setdefault((item["relation"], anchor["occurrence"]), []).append(item)
    order = sorted(groups.items(), key=lambda x: (urgency(x[0][0], x[1][0]["differences"]), -len(x[1]), at(x[1][0]["governing"] or x[1][0]["other"])))
    lines = []
    for (relation, _), members in order[:shown]:
        first = members[0]
        if relation in FIGURES:
            lines += [f"{relation}  {first['other']['text'][:160]}", *(x for m in members for x in (f"  {at(m['other'])}  {m['comparison']}", *(f"    {t}" for t in told(m))))]
            continue
        side = first["governing"]
        since = f"  from {first['since'][:10]}" if first["since"] and relation in ("upcoming", "outdated") else ""
        lines.append(f"{relation}  {side['text'][:160]}  ({at(side)}){since}" if side else f"{relation}  {first['other']['text'][:160]}")
        for item in members[:5]:
            if item["other"]:
                lines.append(f"  {at(item['other'])}  {item['other']['text'][:160]}  {item['comparison']}")
            else:
                lines.append(f"  {item['comparison']}")
            lines += [f"    {x}" for x in told(item)]
        if len(members) > 5:
            lines.append(f"  and {len(members) - 5} more places")
    return lines, max(0, len(order) - (shown if shown is not None else len(order)))


def urgency(relation: str, differences: Iterable[Any]) -> int:
    """The place of a comparison in the list, the most urgent first. A notice whose own period is over misleads nobody."""
    over = relation == "stale" and any((d["aspect"] if isinstance(d, dict) else d.aspect) == "over" for d in differences)
    return len(WORK) if over or relation not in WORK else WORK.index(relation)


def stage(relation: str) -> str:
    """One of `upcoming.STAGES`."""
    return "rule" if relation in ("conflict", "outdated") else "sure" if relation in ("disagreement", "stale") else "question"


def work(store: Store) -> list[r.Comparison]:
    """Comparisons that wait for a person."""
    return list(quick(store).heads("comparison", status="open", relation=WORK))


def is_beside(item: r.Comparison) -> bool:
    """Whether it shows a statement beside one that governs, and nobody said that they do not belong together."""
    return bool(item.rule and item.governing and item.other) and item.relation in PAIRED and (item.status == "open" or item.status == "accepted" and item.relation in AGREES)


def beside(store: Store) -> dict[str, r.Comparison]:
    """Statements that were compared with one that governs, with the pair that tells most. They are not without evidence: one side of the pair is it, and what is missing is a person who confirms that both speak of the same thing."""
    found: dict[str, r.Comparison] = {}
    for item in quick(store).heads("comparison", relation=PAIRED, status=("open", "accepted")):
        if not is_beside(item):
            continue
        known = found.get(item.other)
        if known is None or known.relation in AGREES and item.relation not in AGREES:  # One difference counts more than any agreement.
            found[item.other] = item
    return found


def nearest(store: Store) -> dict[str, tuple[str, Decimal]]:
    """For statements without a counterpart, the governing one that comes nearest, as the last comparison found it. KazProof could not tell whether both speak of the same thing."""
    last, found = compared(store), {}
    for rows in (last.stats.get("closest") or {}).values() if last is not None else ():
        for ident, (near, score) in rows.items():
            if ident not in found or found[ident][1] < score:
                found[ident] = near, score
    return found


def aside(store: Store) -> list[dict[str, Any]]:
    """What the last comparison set aside."""
    last = compared(store)
    return plain(last.stats.get("aside")) or [] if last is not None else []


def telling(claim: r.Claim) -> bool:
    """Whether a statement gives a value, denies something, or says a duty or a limit. If nothing decides about it, somebody has to know."""
    return states(passage_of("", claim, Glossary(()), source="", path=""))


def tellings(store: Store, claims: Iterable[str]) -> dict[str, bool]:
    """The same for many statements. The window keeps it, because each of them has to be read as a whole."""
    known, result = quick(store).memory("telling"), {}
    for ident in claims:
        if ident not in known:
            known[ident] = (), telling(store._store.get(ident) if isinstance(store, Quick) else store.get(ident))
        result[ident] = known[ident][1]
    return result


def compare(config: Path, *, as_of: str | None = None, capture: bool = True, rule: str | None = None, relations: Iterable[str] = (), state_dir: Path | None = None,
            actor: str = "operator", clock: Clock = system_clock, permissions: Path | None = None) -> Outcome:
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    moment, wanted = moment_of(project, as_of, clock), tuple(relations) or WORK
    if rule is not None and rule not in {x.id for x in project.rules}:
        raise InvalidInput(f"rule {rule} is not configured")
    with open_store(project, readonly=False, clock=clock) as store:
        ruled = governed(store, project)
        if not ruled and not published(project):
            raise InvalidInput("no source has the role publication or translation, and no rule names a document as authority, so there is nothing to compare")
        reports = take(store, project, project.sources, actor=actor, capture=capture)
        used = {n for x in ruled for n in (*x.authority, *x.targets)} | set(published(project))
        pages = [r.named_id("source", s.id) for s in project.sources if s.id in used and s.role in extracting.ROLES]
        wide = sorted({*extracting.extracted(store), *pages})
        read = extracting.unread(store, extracting.refresh(store, project, wide, actor=actor), wide)
        done = refresh(store, project, moment, actor=actor)
        empty = extracting.bare(store, pages)
        many = quick(store)
        rows = [row(many, c) for c in many.heads("comparison", relation=wanted) if c.status != "closed" and rule in (None, c.rule) and (relations or c.status == "open")]
        rows.sort(key=lambda x: (urgency(x["relation"], x["differences"]), at(x["other"] or x["governing"]), x["comparison"]))
        same = [[place(many, i) for i in group] for group in done.duplicates]
        lost = {name: {k: [place(many, i) for i in v] for k, v in getattr(done, name).items() if rule in (None, k)} for name in ("unmatched", "uncovered")}
    known = {(g["source"], g["detail"]) for g in done.notes}
    gaps = [{"source": x["source"], **g} for x in reports for g in x["gaps"]] + read + done.notes + [g for g in empty if len(empty) == len(pages) and (g["source"], g["detail"]) not in known]
    lines = [] if ruled else ["No document governs these pages. They are compared with each other only."]
    for name, totals in done.totals.items():
        if rule in (None, name):
            shown = [f"{n} {k}" for k, n in totals.items() if n and k not in ("unmatched", "uncovered")]
            lines.append(f"{name}  {', '.join(shown) or 'nothing matches'}")
            lines.append(f"  {count(totals['unmatched'], 'statement')} without a governing one, {totals['uncovered']} governing without a page")
            lines += [f"    {n} of them in {tag}. Between languages, only words connect that KazProof knows or that [[terms]] lists" for tag, n in done.foreign.get(name, {}).items()]
            lines += [f"  not compared: {n}, {why}" for why, n in done.skipped[name].items()]
    lines += aside_lines(done.aside) if rule is None else []
    if empty and len(empty) < len(pages):
        lines.append(f"No page was found in {', '.join(g['source'] for g in empty)}")
    if rule is None and done.pages:
        lines.append(f"published pages  {', '.join(f'{n} {k}' for k, n in done.pages.items())}")
    if same:
        lines.append(f"{count(len(same), 'sentence')} repeated at {sum(map(len, same))} places")
    listed, hidden = grouped(rows)
    lines += ["", *listed] if listed else []
    if hidden:
        lines.append(f"{hidden} more groups in --json. After an audit, kazproof next hands out one after the other and kazproof inbox lists all of them")
    lines += [unread_line(g) for g in gaps[:SHOWN]]
    result = {"moment": moment, "totals": {k: v for k, v in done.totals.items() if rule in (None, k)}, "pages": done.pages if rule is None else {}, "skipped": done.skipped, "foreign": {k: v for k, v in done.foreign.items() if v and rule in (None, k)}, "comparisons": rows, "duplicates": same, "aside": done.aside, **lost}
    return dated(Outcome("compare", result, lines, "findings" if any(x["status"] == "open" and x["relation"] in WORK for x in rows) else "ok",
                         completeness="partial" if gaps or completeness(reports) != "complete" else "complete",
                         revisions={x["source"]: x["revision"] for x in reports if x["revision"]}, diagnostics=gaps, suppressed=hidden + max(0, len(gaps) - SHOWN)), reports)


def _links(store: Store, claim: str, question: str) -> Iterator[tuple[r.Binding, r.Selector]]:
    for binding in store.referrers(claim, kind="binding"):
        selector = store.get(binding.selector)
        if binding.question == question and selector.form == "statement":
            yield binding, selector


def _link(store: Store, change: Change, item: r.Comparison) -> None:
    """The governing statement becomes evidence. The next evaluation decides, and follows both statements from then on."""
    other, wanted = store.get(store.get(item.other).claim), [i for i in (item.governing, item.also) if i]
    for ident in wanted:
        governing = store.get(ident)
        name = r.make_id("selector", "statement", ident)
        if store.find(name) is None:
            change.save(r.Selector(id=name, rev=1, project=store.project, source=governing.source, form="statement", path=governing.path, statement=ident))
        agreed = r.pair_digest(store.get(governing.claim), other) if item.relation in ("same", "agrees") else None
        change.save(r.Binding(id=r.make_id("binding", other.id, name, item.question), rev=1, project=store.project, claim=other.id, selector=name,
                              question=item.question, agreed=agreed))
    for binding, selector in _links(store, other.id, item.question):
        if selector.statement not in wanted and store.get(selector.statement).state != "current":
            change.save(replace(binding, role="context", agreed=None))  # What it named is gone, and this pair takes its place.


def _unlink(store: Store, change: Change, item: r.Comparison) -> None:
    for binding, selector in _links(store, r.split_ref(store.get(item.other).claim)[0], item.question):
        if selector.statement in (item.governing, item.also):
            change.save(replace(binding, role="context", agreed=None))


def alike(store: Store, item: r.Comparison) -> list[r.Comparison]:
    """The same pair at the other places of an identical statement. Evidence belongs to the statement, so all of them get one answer."""
    if item.other is None:
        return [item]
    claim = r.split_ref(store.get(item.other).claim)[0]
    places = store.referrers(claim, kind="occurrence", role="claim")
    return [c for o in places for c in store.referrers(o.id, kind="comparison", role="other") if (c.governing, c.rule) == (item.governing, item.rule) and c.status != "closed"]


def answerable(item: r.Comparison, *, accept: bool) -> None:
    if item.status == "closed":
        raise Conflict(f"{item.id} no longer exists, its statements changed")
    if accept and item.relation not in PAIRED:
        raise Conflict(f"{item.id} has no pair of statements to link. Correct a document, or dismiss it")


def answer(config: Path, idents: Iterable[str], *, accept: bool, reason: str, actor: str, relations: Iterable[str] = (), rule: str | None = None, seen: Iterable[str] = (),
           state_dir: Path | None = None, clock: Clock = system_clock) -> Outcome:
    """Accept pairs as being about the same subject, or dismiss them until one of their statements changes."""
    project = load_project(config, state_dir=state_dir)
    idents, relations, name = list(idents), tuple(relations), "accept" if accept else "dismiss"
    if not reason.strip():
        raise InvalidInput(f"to {name} a comparison needs a reason")
    if bool(idents) == bool(relations):
        raise InvalidInput("name comparisons, or choose them with --relation")
    if accept and "agrees" in relations:  # A wrong agreement would hide a mistake for good, and one answer for all reads none of them.
        raise InvalidInput("agreements in other words are confirmed by their IDs, after somebody read both sentences. kazproof statements --lacking agrees lists them. Only same, for equal words, takes one answer for all")
    apart = 0
    with open_store(project, readonly=False, clock=clock) as store, untouched(store, seen):
        if idents:
            items = [store.get(i) for i in dict.fromkeys(idents)]
        else:
            items = [c for c in store.heads("comparison") if c.status == "open" and c.relation in relations and rule in (None, c.rule)]
            if accept:  # Where another document that decides says something else, one answer for many would hide that.
                known = beside(store)
                chosen = [c for c in items if c.relation not in AGREES or c.other not in known or known[c.other].relation in AGREES]
                items, apart = chosen, len(items) - len(chosen)
        for item in items:
            if item.kind != "comparison":
                raise InvalidInput(f"{item.id} is no comparison")
            answerable(item, accept=accept)
        done = "accepted" if accept else "dismissed"
        with store.change(name, actor=actor, reason=reason.strip()) as change:
            for item in items:
                if accept:
                    _link(store, change, item)
                elif item.status == "accepted" and item.other:
                    _unlink(store, change, item)
                for place_ in alike(store, item) if accept or item.status == "accepted" else [item]:
                    change.save(replace(place_, status=done, actor=actor, reason=reason.strip()))
        rows = [row(store, store.get(i.id)) for i in items]
    lines = [f"{done}  {x['comparison']}  {at(x['other'] or x['governing'])}  {(x['other'] or x['governing'])['text'][:120]}" for x in rows[:20]]
    if len(rows) > 20:
        lines.append(f"{len(rows)} in total")
    if accept and rows:
        lines.append("Run kazproof watch to decide them.")
    if apart:
        lines.append(f"Left out, because another document that decides says something else: {apart}. Decide each of them by its ID")
    return Outcome(f"review {name}", {"comparisons": rows}, lines or ["Nothing matches."], suppressed=max(0, len(rows) - 20))
