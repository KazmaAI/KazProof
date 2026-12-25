"""Open, reopen and move findings with the decisions that they describe. A correction never closes one here.

What a person decided about the owner, the severity or the impact of a finding outlives new evidence.
"""
from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import replace
from typing import Any

from ..domain import records as r
from ..domain.wire import plain
from ..evidence.assess import APART, SEVERITIES, Assessment, answer, decision_id
from ..evidence.authority import responsible
from ..evidence.comparisons import IMPACT
from ..evidence import judged
from ..evidence.links import PAIRED, SITE_PAGE, TRANSLATED, WITHDRAWN
from ..evidence.points import Point, granted, key, points_of, said_of, standing
from ..extract.quantities import facts
from ..review import causes
from ..storage.store import Store

WRONG = ("contradicted", "conflict")
WAITS = ("open", "triaged", "proposed", "applied", "deferred")  # nothing here says yet that it was corrected
UNRATED = "Not stated. Severity is the default until a reviewer sets it."
UNTOLD = "Not stated by the earlier audit."
JUDGED = "Not stated. The AI that judged it chose the severity."
SILENT = (UNRATED, UNTOLD, JUDGED)  # Nobody said what it means for readers.
TYPE = {SITE_PAGE: "publication", TRANSLATED: "translation"}


def decided(found: r.Finding, **values: Any) -> r.Finding:
    """Set what a person decided, and remember that it was a person."""
    extra = plain(found.extra) or {}
    return replace(found, **values, extra={**extra, "decided": {**extra.get("decided", {}), **values}})


def _said(found: r.Finding | None) -> dict[str, Any]:
    return dict(((found.extra if found else None) or {}).get("decided", {}))


def _kept(found: r.Finding | None) -> dict[str, Any]:
    """The part of `extra` that belongs to people."""
    return {k: v for k, v in (plain(found.extra) or {}).items() if k in ("decided", "until")} if found else {}


def timed(found: r.Finding) -> r.Finding:
    """Only an exception and a delay have an end."""
    if found.status in ("accepted", "deferred") or "until" not in (found.extra or {}):
        return found
    return replace(found, extra={k: v for k, v in plain(found.extra).items() if k != "until"})


def lapse(store: Store, moment: str) -> list[r.Finding]:
    """An exception or a delay ends at its time. Whatever is still wrong is open again."""
    result = []
    for found in [store.get(i) for status in ("accepted", "deferred") for i in store.lookup("status", status, kind="finding")]:
        until = (found.extra or {}).get("until")
        if until and until <= moment:
            wrong = any(store.get(d).verdict in WRONG for d in found.decisions)
            result.append(replace(found, status="open" if wrong else "awaiting_verification", reason=f"It was {found.status} until {until[:10]}. {found.reason}"))
    return [timed(f) for f in result]


def regressed(store: Store, found: r.Finding) -> list[r.Record]:
    """A finding that opens again takes its cause and the correction with it. A cause that is still open gets the words of the newest evidence."""
    if found.cause is None or found.status not in WAITS:
        return []
    cause, again = store.get(found.cause), f"{found.id} is wrong again."
    settled = cause.status == "resolved"
    now = replace(replace(cause, status="confirmed", reason=again) if settled else cause, **causes.renewed(store, cause, found))
    fixed = [f for f in store.referrers(cause.id, kind="remediation", role="cause") if f.status == ("verified" if settled else "awaiting_verification")] if found.status == "open" else []
    return [*([now] if now != cause else []), *(replace(f, status="reopened", reason=again) for f in fixed)]


def _rules(store: Store, item: Assessment) -> bool:
    return store.get(item.occurrence.source).role == "obligation"


def _product(store: Store, item: Assessment) -> dict[str, str]:
    """The state of the product that the decision rests on."""
    return {e.id: e.content_digest or e.status for e in item.records if e.kind == "evidence" and store.get(store.get(e.selector).source).role != "obligation"}


def _same_product(store: Store, item: Assessment, found: r.Finding) -> r.Finding | None:
    """A defect of the product stays open if only the policy or the guide was edited. A person has to confirm that the duty was lifted."""
    before = (found.extra or {}).get("product")
    if not before:
        return None
    now = _product(store, item)
    held = {i: now.get(i) or ((e := store.find(i)) and (e.content_digest or e.status)) for i in before}
    if held != dict(before):
        return None
    gone = item.state == "gone"
    if _rules(store, item):
        reason = f"The duty was {'removed from' if gone else 'changed in'} the policy, the product is the same. A person has to confirm that the duty was lifted."
    else:
        reason = f"{'The statement was removed, the product is the same' if gone else 'The product is the same as before'}. A policy asked for what the statement said, so a person has to confirm that this is settled."
    return replace(found, reason=reason if found.status == "open" else found.reason, extra={**plain(found.extra), "key": "policy"})


def _noted(found: r.Finding) -> bool:
    """Whether the reason is the one of `_same_product` and not the words of a person."""
    return found.status == "open" and (found.extra or {}).get("key") == "policy"


def _owner(store: Store, item: Assessment, found: r.Finding | None) -> tuple[str, str]:
    """Who has to act, and a remark if a policy decides that. A guide that repeats a valid promise is right, the product is not."""
    if item.decision.basis == judged.BASIS:
        return item.decision.decision_owner or "docs", ""
    target = store.get(item.occurrence.source)
    owner = item.decision.decision_owner or responsible(item.question, target, item.decision.verdict)
    policy = store.find(decision_id(item.occurrence.id, "obligation")) if owner == "docs" else None
    if policy is None or policy.method == WITHDRAWN:
        return owner, ""
    if policy.verdict == "supported":
        return "product", " The policy asks for what the statement says, so the product has to be looked at first."
    if policy.verdict in ("partial", "insufficient", "conflict") and found is not None and found.owner == "product":
        return "product", " Nobody has confirmed that the policy no longer asks for what the statement says."
    return owner, ""


def beside(store: Store, item: Assessment) -> Iterator[Assessment]:
    """What else was decided about a statement. A new answer about the policy can change who has to act on it."""
    for question in ("behavior", "measurement"):
        if question != item.question and (decision := store.find(decision_id(item.occurrence.id, question))) is not None:
            yield Assessment(item.occurrence, item.claim, question, decision, "fresh", records=[store.get(e) for e in decision.evidence])


def _without(decision: r.Decision) -> str:
    """What a finding becomes when nothing is compared any more. If both pages are still there, nobody corrected anything."""
    return "uncompared" if (decision.extra or {}).get(APART) else "awaiting_verification"


def finding_for(store: Store, item: Assessment) -> r.Finding | None:
    """Open, reopen or move a finding with its decision. A correction never closes it here."""
    decision = item.decision
    ident = r.make_id("finding", decision.id)
    found = store.find(ident)
    extra = plain(item.claim.extra) if item.claim.extra else {}
    waits = found is not None and found.status not in (*r.IDLE, "awaiting_verification")
    if found is not None and found.status == "open" and (over := _never(decision) or _overruled(store, decision)) and item.state != "gone":
        return replace(found, status="withdrawn", reason=over, extra={**(plain(found.extra) or {}), "key": decision.dependency_key})
    if waits and (item.state == "gone" or decision.verdict not in WRONG and decision.method not in judged.SPOKEN) and (kept := _same_product(store, item, found)):
        return kept
    if item.state == "gone":
        if waits:
            # Without the key of the decision, the finding opens again if the same wrong statement returns.
            return replace(found, status="awaiting_verification", reason=item.reasons[0], extra={"key": "gone", **_kept(found)})
        return None
    if decision.method == WITHDRAWN and waits:
        return replace(found, status=_without(decision), reason=decision.reason, extra={"key": decision.dependency_key, **_kept(found)})
    if found is None and item.occurrence.status == "missing" and decision.method not in judged.SPOKEN:
        return None  # Nobody has found this statement on a page yet, so nothing there can be corrected. Its place is an open question.
    if decision.verdict in WRONG:
        owner, remark = _owner(store, item, found)
        duty = owner == "product"  # A policy says so. What a person says is no duty.
        if owner != (chosen := _said(found).get("owner", owner)):
            owner, remark, duty = chosen, "", False
        actual = decision.reason + remark
        if found is not None and found.status == "accepted":
            if (known := (found.extra or {}).get("key")) == decision.dependency_key:
                return None  # Nothing is new.
            if item.unchanged(known):  # Only kazproof is new. What a person accepted stays accepted.
                return replace(found, extra={**plain(found.extra), "key": decision.dependency_key})
        kind = "conflict" if decision.verdict == "conflict" else "contradiction"
        severity = extra.get("severity") if extra.get("severity") in SEVERITIES else "Medium"
        rated = (decision.extra or {}).get("severity") if decision.basis == judged.BASIS else None  # The judge read the page, so its word counts more than what a rule had taken.
        fields = dict(type=kind, severity=rated or severity, title=item.claim.text[:300], owner=owner, actual=actual,
                      impact=extra.get("impact") or (JUDGED if rated else UNRATED),
                      extra={"key": decision.dependency_key, **({"rated": judged.ROLE} if rated else {}), **({"product": _product(store, item)} if duty else {}), **_kept(found)})
        if found is None:
            return r.Finding(id=ident, rev=1, project=store.project, decisions=(decision.id,), status="open", **fields)
        reopened = found.status in (*r.IDLE, "awaiting_verification")
        keep = {k: getattr(found, k) for k in ("severity", "impact")} if (not reopened or found.severity != "Medium") and not rated and "rated" not in (found.extra or {}) else {}
        return replace(found, status="open" if reopened else found.status, reason="The evidence contradicts the statement again." if reopened else "" if _noted(found) else found.reason,
                       **{**fields, **keep, **_said(found)})
    if waits and item.state != "stale" and decision.verdict in ("supported", "partial"):
        return replace(found, status="awaiting_verification", reason="The newest evidence no longer contradicts the statement.",
                       extra={"key": decision.dependency_key, **_kept(found)})
    return None


def _overruled(store: Store, decision: r.Decision) -> str:
    """A person says that the judge was mistaken, and no rule and no earlier audit had said the same. Then nothing was corrected, and nobody else has to look: the decision of a person wins over the judge."""
    if decision.basis != "reviewed" or decision.verdict in WRONG or store.find(decision.id) is None:
        return ""
    before = store.history(decision.id)
    if not any(x.basis == judged.BASIS and x.verdict in WRONG for x in before) or any(x.basis != judged.BASIS and x.verdict in WRONG for x in before):
        return ""
    return f"A person overruled the AI. {decision.reason}"


def _never(decision: r.Decision) -> str:
    """Why something that was reported was no mistake at any time, although no document changed."""
    said = decision.extra or {}
    if decision.basis == judged.BASIS and said.get("alarm"):
        return f"Judged by AI: {decision.verdict.replace('_', ' ')}. {decision.reason}"
    if judged.SILENT in said and decision.verdict not in WRONG:
        return "Only the judge had said that this is wrong, and it is switched off."
    return ""


# Findings of an earlier audit ------------------------------------------------------------------------------------

def _earlier(store: Store, item: Assessment) -> list[r.Finding]:
    """Imported findings about the verdict that this decision replaces."""
    older = item.decision.supersedes
    if older is None or item.decision.id == r.split_ref(older)[0]:
        return []
    own = r.make_id("finding", item.decision.id)
    found = {f.id: f for ident in (r.split_ref(older)[0], item.decision.id) for f in store.referrers(ident, kind="finding", role="decisions")}
    return [f for _, f in sorted(found.items()) if f.id != own]


def _ended(found: r.Finding) -> bool:
    """Whether the earlier audit closed it. What was only settled here can open again."""
    return found.status in ("closed", "withdrawn") and "key" not in (found.extra or {})


def _settled(store: Store, ident: str, now: Mapping[str, Assessment]) -> bool:
    """Whether a decision no longer says that something is wrong."""
    decision = answer(store, ident)
    if (item := now.get(decision.id)) is not None:
        return item.state == "gone" or item.state != "stale" and (item.decision.method == WITHDRAWN or item.decision.verdict in ("supported", "partial"))  # A stale answer was about other words or other evidence.
    place = store.get(r.split_ref(decision.occurrence)[0])
    return place.state == "removed" or place.status == "missing" or decision.method == WITHDRAWN or decision.verdict in ("supported", "partial")


def _outdated(item: Assessment, suggested: str) -> bool:
    """Whether an earlier audit suggested a value that the evidence does not show any more. A rule names the right one then."""
    def values(text: str) -> set[Any]:
        return {f.value for f in facts(text, item.claim.language) if f.kind == "number"}
    return item.decision.method == "structured" and bool(told := values(suggested)) and not told & values(item.decision.reason)


def _taken_over(store: Store, item: Assessment, found: r.Finding, now: Mapping[str, Assessment]) -> r.Finding:
    """An imported finding goes on with the decision that replaced the verdict of the earlier audit. Its title, severity and owner stay."""
    decision, extra = item.decision, plain(found.extra) or {}
    if decision.method != "carried":
        older = r.split_ref(decision.supersedes)[0]
        found = replace(found, decisions=tuple(dict.fromkeys(decision.id if d == older else d for d in found.decisions)))
    if item.state != "gone" and decision.verdict in WRONG:
        if decision.method == "carried" and found.status in WAITS:
            return found  # The earlier audit said it already.
        said, opens = extra.get("actual"), found.status not in WAITS and (found.status != "accepted" or (known := extra.get("key", decision.dependency_key)) != decision.dependency_key and not item.unchanged(known))
        words = decision.reason + (f" The earlier audit said: {said}" if said and said != decision.reason else "")
        return replace(found, status="open" if opens else found.status, reason="The evidence contradicts the statement again." if opens else found.reason, actual=words,
                       suggested_fix="" if _outdated(item, found.suggested_fix) else found.suggested_fix, extra={**extra, "key": decision.dependency_key})
    if found.status in WAITS and all(_settled(store, d, now) for d in found.decisions):
        reason = item.reasons[0] if item.state == "gone" else decision.reason if decision.method == WITHDRAWN else "The newest evidence no longer contradicts the statement."
        return replace(found, status="awaiting_verification", reason=reason, extra={**extra, "key": "gone" if item.state == "gone" else decision.dependency_key})
    return found


# Differences between whole pages ---------------------------------------------------------------------------------

def findings_for(store: Store, items: Iterable[Assessment]) -> list[r.Finding]:
    """New and changed findings of one batch. A pair of pages can have several, and one can concern many pages."""
    result: dict[str, r.Finding] = {}
    items = [i for i in items if i.decision is not None]
    now = {i.decision.id: i for i in items}
    for item in items:
        if item.occurrence.method not in PAIRED:
            earlier = _earlier(store, item)
            going_on = [f for f in earlier if not _ended(f)]
            result |= {f.id: _taken_over(store, item, result.get(f.id, f), now) for f in going_on}
            # An earlier audit that described the place needs no second finding, and what it withdrew does not come back with its own verdict.
            told = going_on or earlier and item.decision.method == "carried"
            if (not told or store.find(r.make_id("finding", item.decision.id)) is not None) and (found := finding_for(store, item)) is not None:
                result[found.id] = found
            continue
        points = _points(item)
        if item.decision.method in judged.SPOKEN and item.decision.verdict in WRONG and not points:
            if (found := finding_for(store, item)) is not None:  # Somebody saw what no rule did.
                result[found.id] = found
        name = _group(item)
        groups: dict[str, list[Point]] = {}
        for point in points:
            groups.setdefault(_ident(item, name, point), []).append(point)
        for ident, members in groups.items():
            result[ident] = _joined(store, result.get(ident) or store.find(ident), item, name, members)
        for found in store.referrers(item.decision.id, kind="finding", role="decisions"):
            listed = result.get(found.id, found)
            if found.id not in groups and _members(listed) is not None and item.decision.id in listed.decisions and not _blind(item, listed) and not _confirmed(store, listed, item):
                result[found.id] = _left(store, listed, item)
    return [timed(f) for f in result.values()]


def _group(item: Assessment) -> str:
    """The site or the translation that describes the pair."""
    return (item.claim.extra or {}).get(item.occurrence.method, "")


def _observed(item: Assessment) -> Mapping[str, Any] | None:
    return next((e.observed for e in item.records if e.kind == "evidence" and isinstance(e.observed, Mapping) and "points" in e.observed), None)


def _points(item: Assessment) -> list[Point]:
    """What the decision holds against the page. A person can decide that all of it is right, or one difference."""
    observed = _observed(item)
    if observed is None or item.decision.verdict not in WRONG:
        return []
    return [p for p in standing(points_of(observed), said_of(item.decision)) if not p.open]


def _ident(item: Assessment, name: str, point: Point) -> str:
    """One defect that many pages share, such as an old label or a rule of a style sheet, is one finding."""
    return r.make_id("finding", item.occurrence.method, name, point.kind, point.cause) if point.cause else r.make_id("finding", item.decision.id, key(point))


def _members(found: r.Finding) -> dict[str, list[str]] | None:
    members = (found.extra or {}).get("members")
    return {k: list(v) for k, v in members.items()} if members is not None else None


def _joined(store: Store, found: r.Finding | None, item: Assessment, name: str, points: list[Point]) -> r.Finding:
    first = min(points, key=lambda p: SEVERITIES.index(p.severity))
    keys = sorted({key(p)[:16] for p in points})
    members = (_members(found) or {}) if found else {}
    if found is not None and found.status in ("awaiting_verification", "uncompared"):
        members = {}  # What the pages had before was gone, so only what is there now counts.
    fresh = not set(keys) <= set(members.get(item.decision.id, ()))
    members[item.decision.id] = keys
    derived = min([first.severity, *([(found.extra or {}).get("severity", first.severity)] if found else [])], key=SEVERITIES.index)
    shows = (found.extra or {}).get("shows") if found else None  # the page whose words describe the defect
    common = dict(decisions=tuple(sorted(members)))
    if shows == item.decision.id or shows not in members:
        shows = item.decision.id
        common.update(title=first.told[:300], actual=first.told)
    method = item.occurrence.method
    extra = {method: name, "difference": first.kind, "cause": first.cause, "severity": derived, "shows": shows, "members": dict(sorted(members.items())), **({"deciding": plain(found.extra)["deciding"]} if found and "deciding" in (found.extra or {}) else {}), **_kept(found)}
    if found is not None and (mark := plain((found.extra or {}).get(judged.MARKED))) is not None:
        if keys and all(k in (said := said_of(item.decision)) for k in keys):  # A person spoke of it, and wins over the judge.
            extra[judged.MARKED] = mark
            if found.status == "withdrawn" and mark["verdict"] in ("same", "unrelated"):
                return replace(found, status="open", reason=said[keys[0]]["reason"], extra=extra, **common)
        elif _stands(mark, item, extra["members"]):
            extra[judged.MARKED] = mark
            if found.status in ("open", "withdrawn"):
                return replace(found, extra=extra, **common)
        else:  # The judge saw another text or another proof, so this waits again.
            found = replace(found, **unmarked(found, mark))
    if found is None:
        return r.Finding(id=_ident(item, name, first), rev=1, project=store.project, type=f"{TYPE[method]}/{first.kind}", severity=derived, owner=item.decision.decision_owner or TYPE[method],
                         impact=IMPACT[method].get(first.kind, IMPACT[method][""]), status="open", extra=extra, **common)
    again = found.status in ("closed", "awaiting_verification", "uncompared")
    wider = found.status in ("accepted", "withdrawn") and fresh
    changed = {"status": "open", "reason": "The page has the same difference again." if again else f"The difference that was {found.status} now also concerns {item.occurrence.path}."} if again or wider else {}
    return replace(found, severity=_said(found).get("severity", derived), extra=extra, **common, **changed)


def _stands(mark: Mapping[str, Any], item: Assessment, members: Mapping[str, list[str]]) -> bool:
    """Whether the judge saw what is there now."""
    if any(set(keys) - set(mark["members"].get(ident, ())) for ident, keys in members.items()):
        return False
    now = {e.id: e.content_digest or e.status for e in item.records if e.kind == "evidence"}
    return mark["decision"] != item.decision.id or all(now.get(i) == x or item.says(i, x) for i, x in mark["evidence"].items())


def unmarked(found: r.Finding, mark: Mapping[str, Any]) -> dict[str, Any]:
    """The finding as the rules had made it. What a person decided since stays."""
    was = mark["was"]
    values = {k: was[k] for k in ("severity", "owner", "suggested_fix") if k not in _said(found)}
    return {**values, **({"status": was["status"], "reason": was["reason"]} if found.status in ("open", "withdrawn") else {}), "extra": {k: v for k, v in (plain(found.extra) or {}).items() if k != judged.MARKED}}


def _words(store: Store, decision: str, keys: list[str]) -> str:
    """How another page describes the defect."""
    for ref in store.get(decision).evidence:
        observed = store.get(r.split_ref(ref)[0]).observed
        if isinstance(observed, Mapping) and "points" in observed:
            return next((p.told for p in points_of(observed) if key(p)[:16] in keys), "")
    return ""


def _left(store: Store, found: r.Finding, item: Assessment) -> r.Finding:
    """The page no longer has the defect. The last page that loses it moves the finding on."""
    members = _members(found) or {}
    members.pop(item.decision.id, None)
    if members:
        extra, words = {**plain(found.extra), "members": members}, {}
        if extra["shows"] == item.decision.id:
            extra["shows"] = min(members)
            if told := _words(store, extra["shows"], members[extra["shows"]]):
                words = dict(title=told[:300], actual=told)
        return replace(found, decisions=tuple(sorted(members)), extra=extra, **words)
    if found.status in (*r.IDLE, "awaiting_verification"):
        return found
    said, keys = said_of(item.decision), (_members(found) or {}).get(item.decision.id, ())
    right = granted(said, keys)
    reason = item.decision.reason if item.decision.method == WITHDRAWN else "A person decided that the page is right." if item.decision.method == "review" or right else f"Judged by AI: the page is right. {item.decision.reason}" if item.decision.method == judged.METHOD else "The page no longer has this difference."
    return replace(found, status=_without(item.decision) if item.decision.method == WITHDRAWN else "awaiting_verification", reason=reason)


def _confirmed(store: Store, found: r.Finding, item: Assessment) -> bool:
    """Whether the judge or a person said that the difference is there, and only another version of kazproof does not see it."""
    extra = found.extra or {}
    if found.status in (*r.IDLE, "awaiting_verification", "open") and not (found.status == "open" and judged.MARKED in extra) or item.decision.method == WITHDRAWN or item.decision.method in judged.SPOKEN and item.decision.verdict not in WRONG:
        return False
    first, mark = found, extra.get(judged.MARKED)
    for before in reversed(store.history(found.id)):  # A later evaluation can have written it again.
        if (before.status, (before.extra or {}).get(judged.MARKED)) != (found.status, mark):
            break
        first = before
    return item.reread(store.order(first.ref))


def _blind(item: Assessment, found: r.Finding) -> bool:
    """Whether the page could not be examined well enough to say that a difference is gone."""
    if item.decision.method == WITHDRAWN or item.decision.method in judged.SPOKEN and item.decision.verdict in ("supported", "partial"):
        return False
    observed = _observed(item)
    return observed is None or unseen(points_of(observed), (found.extra or {}).get("difference"), (_members(found) or {}).get(item.decision.id, []))


def unseen(points: Iterable[Point], kind: str | None, keys: Collection[str]) -> bool:
    """Whether these differences could still be there although nobody lists them."""
    return any(p.kind == "more" or p.open and p.kind == "page" and not p.view or p.open and (p.kind == "style" and kind == "hidden" or p.kind == "string" and kind == "string" or key(p)[:16] in keys) for p in points)
