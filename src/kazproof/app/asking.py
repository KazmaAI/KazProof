"""Every request to a model passes here. It needs a permission, takes out what is private, stays below the limits and leaves a receipt."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
import json
import threading
import time
from typing import Any

from ..assist.budget import Amount, priced, reserve, shortage, spent, written
from ..assist.command import Command
from ..assist.contract import Provider, Question, Reply, Request
from ..assist.prose import addressed
from ..assist.redact import Redactor, texts
from ..assist.shape import read
from ..assist.stub import Stub
from ..domain import records as r
from ..domain.wire import canonical, plain, utc_text
from ..permissions import Assistance
from ..storage.store import Change, RunHandle, Store

PATIENCE = 10  # seconds that a busy provider can ask to wait before the run ends
NAP = 0.1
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
    """Checked while a provider works. Tests replace it."""
    return False


def rest(seconds: float) -> None:
    """Between two attempts. Tests replace it."""
    time.sleep(seconds)


def provider_for(rule: Assistance) -> Provider:
    if rule.kind == "stub":
        return Stub()
    if rule.kind == "command":
        return Command(rule.command, rule.model, key=rule.key, seconds=rule.seconds)
    from ..assist.dialects import Chat, Messages
    from ..assist.remote import Remote  # The only import of the connection, reached with a permission alone.
    dialect = Messages(rule.model, effort=rule.effort) if rule.kind == "messages" else Chat(rule.model, effort=rule.effort, cap=rule.cap)
    return Remote(dialect, rule.address, key=rule.key, private=rule.private, seconds=rule.seconds)


def readable(value: Any) -> str:
    """JSON that keeps every alphabet as it is written."""
    return json.dumps(plain(value), ensure_ascii=False, indent=1)


def prepare(rule: Assistance, question: Question) -> tuple[Request, Redactor, str]:
    """The request as it would be sent, and why it must not be sent, if there is a reason."""
    said = list(texts(question.material))
    found = next((told for text in said if (told := addressed(text))), "")
    redactor = Redactor(rule.words, said)
    request = Request(question.purpose, question.instructions, readable(redactor.apply(question.material)), question.schema, rule.answer, canonical(question.abstention))
    return request, redactor, f"a passage {found}" if found else ""


def _call(provider: Provider, request: Request) -> Reply:
    """The provider works in a thread, so that an interrupt is seen while a connection is silent."""
    box: list[Reply | BaseException] = []

    def work() -> None:
        try:
            box.append(provider.ask(request))
        except BaseException as error:  # noqa: BLE001 - given to the thread that waits
            box.append(error)
    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    try:
        while worker.is_alive():
            worker.join(NAP)
            if cancelled():
                raise KeyboardInterrupt
    except KeyboardInterrupt:
        provider.stop()
        worker.join(ENDING)
        came = box[0] if box and isinstance(box[0], Reply) else Reply("cancelled")
        return replace(came, status="cancelled", detail="stopped by the operator")
    if isinstance(box[0], BaseException):
        return Reply("failed", detail=f"the provider broke off ({type(box[0]).__name__})", final=True)
    return box[0]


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


def ask(store: Store, run: RunHandle, rule: Assistance, permission: str, provider: Provider, question: Question, *, ordinal: int, actor: str, keep: Callable[[Change, Asked], None] = lambda change, asked: None) -> Asked:
    """`keep` writes what follows from the answer in the same change as its receipt, so that nothing is paid for twice."""
    request, redactor, withheld = prepare(rule, question)
    if withheld:
        asked = Asked("withheld", withheld)
        with store.change("assist", actor=actor, reason=f"Not shown to {rule.name}") as change:
            keep(change, asked)
        return asked
    need = reserve(rule, request)
    for last in (False, True):
        run.advance(run.cursor, store.run(run.id).stats)  # The lease outlives the longest answer.
        ident, attempt = _identity(store, run.id, ordinal)
        sent = store.blobs.put(canonical({**request.wire(), "model": rule.model, "kind": rule.kind, **({"effort": rule.effort} if rule.effort else {})}).encode("utf-8"))
        with store.change("assist", actor=actor, reason=f"Asks {rule.name}") as change:
            short = shortage(rule, spent(rule.name, store.heads("usage")), need)  # In the same change, so that two runs cannot share what is left.
            if not short:
                usage = change.save(r.Usage(id=ident, rev=1, project=store.project, run=run.id, ordinal=ordinal, attempt=attempt, provider=rule.name, model=rule.model, purpose=question.purpose, status="sent", request=sent, permission=permission, retention=rule.retention,
                                            started_at=utc_text(store.clock()), input_tokens=need.input_tokens, output_tokens=need.output_tokens, cost=written(need.cost), currency=rule.currency, simulated=rule.simulated, redacted=dict(sorted(redactor.counts.items())), items=question.items))
        if short:
            return Asked("limit", short, final=True)
        reply = _call(provider, request)
        data, problem = read(reply.text, question.schema) if reply.status == "answered" else (None, "")
        status, detail = ("invalid", problem) if problem else (reply.status, reply.detail)
        used, counted = _settled(rule, need, reply)
        final, more = reply.final, status == "busy" and not last and reply.wait <= PATIENCE
        if used.input_tokens > need.input_tokens or used.output_tokens > need.output_tokens:
            final, detail = True, "; ".join(x for x in (detail, "it used more than a request may use") if x)
        if status == "busy" and not more:
            final, detail = True, f"{detail}, {rule.name} asks to wait for {reply.wait} seconds"
        with store.change("assist", actor=actor, reason=f"{rule.name}: {status}") as change:
            usage = change.save(replace(usage, status=status, response=store.blobs.put(reply.raw) if reply.raw or status == "answered" else None, finished_at=utc_text(store.clock()), input_tokens=used.input_tokens, output_tokens=used.output_tokens,
                                        cost=written(used.cost), counted=counted, served_by=redactor.hide(reply.model[:200]).strip() or None, detail=detail[:1000]))
            asked = Asked(status, detail, _shown(redactor, data), usage, final)
            if not more:
                keep(change, asked)
        if not more:
            break
        rest(reply.wait)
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
