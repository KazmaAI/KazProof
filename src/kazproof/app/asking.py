"""Every request to a model passes here. It needs a permission, takes out what is private, stays below the limits and leaves a receipt."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
import json
import os
import time
from typing import Any

from ..assist.budget import Amount, priced, reserve, shortage, spent, written
from ..assist.command import Command
from ..assist.contract import Provider, Question, Reply, Request
from ..assist.installed import Installed
from ..assist.prose import addressed
from ..assist.redact import Redactor, keyless, texts
from ..assist.shape import read
from ..assist.stub import Stub
from ..domain import records as r
from ..domain.wire import canonical, plain, utc_text
from ..permissions import Assistance
from ..storage.store import Change, RunHandle, Store
from .waiting import attend, stopped

PATIENCE = 10  # seconds that a busy provider can ask to wait before the run ends
ENDING = 15  # seconds for a provider that was told to stop


@dataclass(frozen=True)
class Asked:
    """`status` is that of the receipt, or `withheld` or `limit` if nothing was sent."""

    status: str
    detail: str = ""
    data: Any = None  # the answer, with everything private put back
    usage: r.Usage | None = None
    final: bool = False  # the next request would end in the same way


def cancelled() -> bool:
    """Checked while a provider works."""
    return stopped()


def rest(seconds: float) -> None:
    """Between two attempts. Tests replace it."""
    time.sleep(seconds)


def provider_for(rule: Assistance) -> Provider:
    if rule.kind == "stub":
        return Stub()
    if rule.kind == "command":
        return Command(rule.command, rule.model, key=rule.key, seconds=rule.seconds)
    if rule.kind == "program":
        return Installed(rule.program, rule.command[0], rule.model, effort=rule.effort, seconds=rule.seconds)
    from ..assist.dialects import Chat, Messages
    from ..assist.remote import Remote  # The only import of the connection, reached with a permission alone.
    dialect = Messages(rule.model, effort=rule.effort) if rule.kind == "messages" else Chat(rule.model, effort=rule.effort, cap=rule.cap)
    return Remote(dialect, rule.address, key=rule.key, private=rule.private, seconds=rule.seconds)


def readable(value: Any) -> str:
    """JSON that keeps every alphabet as it is written. A text stays one."""
    return value if isinstance(value, str) else json.dumps(plain(value), ensure_ascii=False, indent=1)


def prepare(rule: Assistance, question: Question) -> tuple[Request, Redactor, str]:
    """The request as it would be sent, and why it must not be sent, if there is a reason."""
    said = list(question.texts or texts(question.material))
    found = next((told for text in said if (told := addressed(text))), "")
    redactor = Redactor(rule.words, texts(question.material))
    request = Request(question.purpose, question.instructions, readable(redactor.apply(question.material)), question.schema, rule.answer, canonical(question.abstention))
    return request, redactor, f"a passage {found}" if found else ""


def _call(provider: Provider, request: Request) -> Reply:
    came, stopped = attend(lambda: provider.ask(request), provider.stop, ending=ENDING, cancelled=cancelled)
    if stopped:
        return replace(came if isinstance(came, Reply) else Reply("cancelled"), status="cancelled", detail="stopped by the operator")
    if isinstance(came, BaseException):
        return Reply("failed", detail=f"the provider broke off ({type(came).__name__})", final=True)
    return came


def _whole(reply: Reply) -> Reply:
    """Half of a sign cannot be kept as text. In the answer itself it makes the answer invalid."""
    return replace(reply, model=reply.model.encode("utf-8", "replace").decode("utf-8"), detail=reply.detail.encode("utf-8", "replace").decode("utf-8"))


def _identity(store: Store, run: str, ordinal: int) -> tuple[str, int]:
    """A request that is repeated after an interruption gets a receipt of its own."""
    attempt = 1
    while store.find(ident := r.make_id("usage", run, ordinal, attempt)) is not None:
        attempt += 1
    return ident, attempt


def _settled(rule: Assistance, need: Amount, reply: Reply) -> tuple[Amount, str]:
    """What a request used, and how that is known."""
    if reply.input_tokens is not None and reply.output_tokens is not None:
        return Amount(1, reply.input_tokens, reply.output_tokens, priced(rule, reply.input_tokens, reply.output_tokens)), "report"
    return (Amount(1), "nothing") if reply.free else (need, "reserve")


@dataclass
class Sent:
    """A request that is on its way. Its receipt holds the most that it can use."""

    question: Question
    request: Request
    redactor: Redactor
    need: Amount
    usage: r.Usage


def receipts(store: Store) -> list[r.Usage]:
    """The newest state of every request. A long run asks before each one, so what this store has read and proven already is not read again."""
    known, now = vars(store).get("receipts", {}), {}
    for ident, rev, checksum in store.digests("usage"):
        ref = f"{ident}@{rev}"
        found = known.get(ref)
        now[ref] = found if found is not None and found[0] == checksum else (checksum, store.get(ref))
    vars(store)["receipts"] = now
    return [x for _, x in now.values()]


def begin(store: Store, run: RunHandle, rule: Assistance, permission: str, question: Question, *, ordinal: int, actor: str) -> Sent | Asked:
    """Take what the request can use from the limits. What comes back instead of a request was not sent."""
    request, redactor, withheld = prepare(rule, question)
    if withheld:
        return Asked("withheld", withheld)
    need = reserve(rule, request)
    run.advance(run.cursor, store.run(run.id).stats)  # The lease outlives the longest answer.
    ident, attempt = _identity(store, run.id, ordinal)
    sent = store.blobs.put(canonical({**request.wire(), "model": rule.model, "kind": rule.kind, **({"effort": rule.effort} if rule.effort else {})}).encode("utf-8"))
    with store.change("assist", actor=actor, reason=f"Asks {rule.name}") as change:
        short = shortage(rule, spent(rule.name, receipts(store)), need)  # In the same change, so that two runs cannot share what is left.
        if not short:
            usage = change.save(r.Usage(id=ident, rev=1, project=store.project, run=run.id, ordinal=ordinal, attempt=attempt, provider=rule.name, model=rule.model, purpose=question.purpose, status="sent", request=sent, permission=permission, retention=rule.retention,
                                        started_at=utc_text(store.clock()), input_tokens=need.input_tokens, output_tokens=need.output_tokens, cost=written(need.cost), currency=rule.currency, simulated=rule.simulated, redacted=dict(sorted(redactor.counts.items())), items=question.items))
    return Asked("limit", short, final=True) if short else Sent(question, request, redactor, need, usage)


def finish(store: Store, rule: Assistance, sent: Sent, came: Reply, *, actor: str, last: bool, keep: Callable[[Change, Asked], None] = lambda change, asked: None) -> tuple[Asked, int | None]:
    """The receipt of an answer, and after how many seconds the same can be asked once more, if a busy provider wants that."""
    reply = _whole(keyless(os.environ.get(rule.key, "") if rule.key else "", came))
    data, problem = read(reply.text, sent.question.schema, apart=sent.question.apart) if reply.status == "answered" else (None, "")
    status, detail = ("invalid", problem) if problem else (reply.status, reply.detail)
    used, counted = _settled(rule, sent.need, reply)
    final, more = reply.final, status == "busy" and not last and reply.wait <= PATIENCE
    if used.input_tokens > sent.need.input_tokens or used.output_tokens > sent.need.output_tokens:
        final, detail = True, "; ".join(x for x in (detail, "it used more than a request may use") if x)
    if status == "busy" and not more:
        final, detail = True, f"{detail}, {rule.name} asks to wait for {reply.wait} seconds"
    with store.change("assist", actor=actor, reason=f"{rule.name}: {status}") as change:
        usage = change.save(replace(sent.usage, status=status, response=store.blobs.put(reply.raw) if reply.raw or status == "answered" else None, finished_at=utc_text(store.clock()), input_tokens=used.input_tokens, output_tokens=used.output_tokens,
                                    cost=written(used.cost), counted=counted, served_by=sent.redactor.hide(reply.model[:200]).strip() or None, detail=detail[:1000]))
        asked = Asked(status, detail, _shown(sent.redactor, data), usage, final)
        if not more:
            keep(change, asked)
    return asked, reply.wait if more else None


def ask(store: Store, run: RunHandle, rule: Assistance, permission: str, provider: Provider, question: Question, *, ordinal: int, actor: str, keep: Callable[[Change, Asked], None] = lambda change, asked: None) -> Asked:
    """`keep` writes what follows from the answer in the same change as its receipt, so that nothing is paid for twice."""
    for last in (False, True):
        sent = begin(store, run, rule, permission, question, ordinal=ordinal, actor=actor)
        if isinstance(sent, Asked):
            if sent.status == "withheld":
                with store.change("assist", actor=actor, reason=f"Not shown to {rule.name}") as change:
                    keep(change, sent)
            return sent
        asked, wait = finish(store, rule, sent, _call(provider, sent.request), actor=actor, last=last, keep=keep)
        if wait is None:
            break
        rest(wait)
    return asked


def _shown(redactor: Redactor, value: Any) -> Any:
    if isinstance(value, str):
        return redactor.show(value)
    if isinstance(value, Mapping):
        return {k: _shown(redactor, v) for k, v in value.items()}
    return [_shown(redactor, v) for v in value] if isinstance(value, (list, tuple)) else value


def interrupted(store: Store, *, actor: str) -> int:
    """Requests whose answer nobody waits for any more. They may have cost everything that was reserved for them."""
    found = [u for u in store.heads("usage") if u.status == "sent"]
    if found:
        with store.change("assist", actor=actor, reason="Requests that were interrupted") as change:
            for item in found:
                change.save(replace(item, status="cancelled", finished_at=utc_text(store.clock()), detail="the run ended before an answer came"))
    return len(found)


def totals(usages: Iterable[r.Usage]) -> dict[str, dict[str, Any]]:
    """What was used, for every provider."""
    items = list(usages)
    result = {}
    for name in sorted({u.provider for u in items}):
        mine = [u for u in items if u.provider == name]
        total = spent(name, mine)
        result[name] = {"calls": total.calls, "input_tokens": total.input_tokens, "output_tokens": total.output_tokens, "cost": written(total.cost), "currency": next((u.currency for u in mine if u.currency), ""),
                        "simulated": all(u.simulated for u in mine), "statuses": {s: n for s in r.USAGES if (n := sum(u.status == s for u in mine))}, "estimated": sum(u.counted == "reserve" for u in mine)}
    return result
