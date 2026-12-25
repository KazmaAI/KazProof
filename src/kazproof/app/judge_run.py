"""Ask a permitted model for verdicts. It gets the same page as any other agent, its answers pass the same checks, and what it costs passes the same limits as every request to a model."""
from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
import itertools
from pathlib import Path
import queue as queues
import re
import threading
import time
from typing import Any

from ..assist.contract import Provider, Question, Reply
from ..domain.errors import Cancelled, Conflict, InvalidInput
from ..domain.wire import digest
from ..permissions import Assistance
from ..project import Project, load_project
from ..storage.store import Clock, RunHandle, Store, system_clock
from . import judge_across, judge_answers, judge_package, judge_queue, judge_reading, judge_sheets, judge_texts
from .asking import ENDING, Asked, Sent, begin, cancelled, finish, interrupted, prepare, provider_for, totals
from .assisting import TOLD, _told, allowed
from .auditing import assessor
from .following import last_evaluation
from .judge_across import Together
from .judge_package import Package
from .judge_sheets import File
from .judging import OFF, recorded
from .outcome import Outcome, count
from .waiting import NAP
from .workspace import open_store

REQUESTS, JOBS, MOST_JOBS = 100, 4, 16  # pages of one run, and requests at the same time


def _text(told: str) -> dict[str, Any]:
    return {"type": "string", "description": told}


def _object(**members: Any) -> dict[str, Any]:
    return {"type": "object", "properties": members, "required": list(members), "additionalProperties": False}


def _list(items: Mapping[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": items}


_NAMES = _list(_text("The number of a sentence, such as Q1"))
_PROOF = _list(_object(file=_text("The file, or the letter of a page"), line={"type": "integer", "description": "Its line if the words stand there more than once, or 0"}, quote=_text("Exact words of the file")))
SCHEMA = _object(
    package=_text("The name at the head of the package"),
    wrong=_list(_object(q=_NAMES, reason=_text("Why, in one plain sentence"), verdict={"type": "string", "enum": list(judge_reading.WRONG)}, proof=_PROOF, change=_text("The letter of the page that has to be corrected, or several such as A, B, or rule, code or none"),
                        severity={"type": "string", "enum": list(judge_answers.r.SEVERITIES)}, cause=_text("Why it is wrong, in a few words, or nothing"))),
    supported=_list(_object(q=_NAMES, proof=_PROOF)),
    partial=_list(_object(q=_NAMES, reason=_text("Why, in one plain sentence"), proof=_PROOF, parts=_list(_object(subject=_text("Words of the sentence"), verdict={"type": "string", "enum": list(judge_answers.STATEMENT)}, reason=_text("Why"))))),
    no_claim=_NAMES, undecided=_NAMES)


LAST = _object(
    package=_text("The name at the head of the sentences"),
    wrong=_list(_object(q=_NAMES, reason=_text("Why, in one plain sentence"), verdict={"type": "string", "enum": ["conflict"]}, severity={"type": "string", "enum": list(judge_answers.r.SEVERITIES)})))


def question(package: Package | Together) -> Question:
    """One page as a request, or all undecided sentences. The names of records stay here."""
    if isinstance(package, Together):
        return Question("judge", judge_texts.ACROSS, judge_across.told(package, instructions=""), LAST, {"package": package.name, "wrong": []}, tuple(o.id for o in package.shown), tuple(package.texts), True)
    nothing = {"package": package.name, "wrong": [], "supported": [], "partial": [], "no_claim": [], "undecided": []}
    schema = SCHEMA
    if package.can_ask:
        nothing["look"], schema = [], _object(**SCHEMA["properties"], look=_list(_text("A file of ALL FILES")))
    return Question("judge", f"{judge_texts.sheet(package.program, package.can_ask)}\n{judge_texts.LONELY}\n", judge_package.told(package, brief=True), schema, nothing, tuple(q.occurrence.id if q.occurrence is not None else q.hung[0].wait for q in package.asked), tuple(package.texts), True)


def _answer(data: Mapping[str, Any], package: Package | Together) -> dict[str, Any]:
    """In the form of every other agent. The name of the package is ours, whatever the model made of it."""
    if isinstance(package, Together):
        return {**data, "package": package.name}
    def lined(proof: Any) -> Any:
        return {k: v for k, v in proof.items() if k != "line" or type(v) is not int or v > 0} if isinstance(proof, Mapping) else proof  # 0 is no line.
    entry = lambda x: {**x, "proof": [lined(p) for p in x["proof"]]} if isinstance(x, Mapping) and isinstance(x.get("proof"), (list, tuple)) else x  # noqa: E731
    return {**data, "package": package.name, **{k: [entry(x) for x in data[k]] for k in ("wrong", "supported", "partial") if isinstance(data.get(k), (list, tuple))}}


@dataclass
class _Pages:
    """The pages that this model may see, the gravest first. Each comes once in a run."""

    store: Store
    project: Project
    rule: Assistance
    moment: str
    kind: str | None
    left_out: set[str] = field(default_factory=set)  # questions that it may not see
    kept_back: dict[str, None] = field(default_factory=dict)  # pages, documents and sources of these pages that it does not get
    book: judge_sheets.Book | None = None
    compared: set[str] = field(default_factory=set)  # statements that were compared across the pages in this run
    names: set[str] = field(default_factory=set)  # pages that were handed out
    unsent: set[str] = field(default_factory=set)  # questions of a request that did not leave this computer

    def second(self, package: Package, names: Collection[str], files: Iterable[str]) -> Package | None:
        """The undecided sentences of a page once more, with the files that the model asked for."""
        writer = judge_package.Writer(self.book.look(), judge_queue.queue(self.store))
        found = writer.write(package.sheet, package.part, sources=self.rule.sources, guarded=True, files=[tuple(x.split("/", 1)) for x in files], only=names)
        found.before, found.can_ask = package.look, False
        return found if found.asked and (found.whole or found.places) else None

    def open(self, package: Package) -> dict[str, bool]:
        """The sentences of this package that still wait, and whether it is the sentence itself or only the difference with the one beside it."""
        waits = {w.id for w in judge_queue.queue(self.store)} & package.waits
        own = {q.name: q.occurrence is not None and q.occurrence.id in waits for q in package.asked}
        return {q.name: own[q.name] for q in package.asked if own[q.name] or any(h.wait in waits for h in q.hung)}

    def again(self, package: Package, refused: Mapping[str, str], first: Iterable[File]) -> Package | None:
        """The sentences for which nothing could be stored, each with the reason."""
        found = judge_package.Writer(self.book.look(), judge_queue.queue(self.store)).write(package.sheet, package.part, sources=self.rule.sources, guarded=True, refused=refused, ahead=first)
        found.before, found.can_ask = package.look, False
        return found if found.asked else None

    def _all_asked(self, found: Iterable[Wait]) -> bool:
        """Whether this run asked about everything that waits, so that only refused or unanswered questions are left."""
        return self.kind is None and self.book is not None and all(w.id not in self.left_out | self.unsent and self.book.name(judge_queue.page_of(self.book.line.places[w.occurrence])) in self.names for w in found)

    def last(self) -> Together | None:
        """The question across all pages, when nothing else waits or every page was asked. Each statement is asked once in a run, whatever became of the answer."""
        found = judge_queue.queue(self.store)
        if self.kind not in (None, judge_queue.ACROSS) or not any(w.id == judge_queue.ACROSS for w in found) and not (found and self._all_asked(found)):
            return None
        package = judge_across.build(self.store, sources=self.rule.sources, guarded=True)
        if package is None or package.asked <= self.compared:
            self.left_out |= judge_queue.undecided(self.store)[1] - self.compared
            return None
        self.compared |= package.asked
        return package

    def __iter__(self) -> Iterator[Package]:
        maker = judge_queue.Maker(self.store, self.project, assessor(self.store, self.project, self.moment))
        book = self.book = judge_sheets.Book(self.store, self.project, maker)
        found = judge_queue.queue(self.store)
        names = judge_package.Writer(book, found).pages(w for w in found if self.kind in (None, w.kind))
        for name in names:
            for part in range(len(book.look().sheet(name).parts)):
                writer = judge_package.Writer(book.look(), judge_queue.queue(self.store))  # Others can have judged it meanwhile.
                if part not in writer.ready(name):
                    continue
                everything = writer.write(book.sheet(name), part)
                package = writer.write(book.sheet(name), part, sources=self.rule.sources, guarded=True)
                self.left_out |= everything.waits - package.waits
                self.kept_back |= dict.fromkeys(package.kept_back)
                if package.asked:
                    self.names.add(name)
                    yield package


@dataclass
class _Work:
    package: Package | Together
    ordinal: int
    question: Question
    provider: Provider | None = None
    sent: Sent | None = None
    refused: dict[str, str] = field(default_factory=dict)  # sentences of this page for which nothing could be stored, with the reason
    owed: list[dict[str, Any]] = field(default_factory=list)  # what was told about them
    files: tuple[File, ...] = ()  # that the model asked for
    once_more: bool = False  # this is the one request more about them
    tries: int = 0
    due: float = 0.0  # when a busy provider can be asked again


class _Pool:
    """Requests at the same time. Threads only wait for the provider. Everything else happens here, one after the other."""

    def __init__(self, store: Store, project: Project, rule: Assistance, run: RunHandle, *, jobs: int, limit: int, actor: str, pages: _Pages):
        self.pages, self.numbers = pages, itertools.count(1)
        self.shared: Provider | None = None  # one that takes several requests at the same time, and that counts how many of them failed
        self.store, self.project, self.rule, self.run, self.jobs, self.limit, self.actor = store, project, rule, run, jobs, limit, actor
        self.came: queues.Queue[tuple[_Work, Reply]] = queues.Queue()
        self.running: list[_Work] = []
        self.told: list[dict[str, Any]] = []
        self.unsure: list[str] = []
        self.asked, self.stopped, self.ended = 0, "", False
        self.again = self.corrected = 0  # sentences that were asked once more, and those of them for which something could be stored then

    def go(self, pages: Iterator[Package]) -> None:
        """All pages, and when every answer about them is there, the question across them."""
        again: list[_Work] = []
        ordinal, held, full = 0, None, False
        while True:
            while not self.ended and not full and len(self.running) < self.jobs:
                work = next((x for x in again if x.due <= time.monotonic()), None)
                if work is not None:
                    again.remove(work)
                elif held is not None:
                    work, held = held, None
                elif ordinal < self.limit and (package := next(pages, None)) is not None:
                    ordinal += 1
                    work = _Work(package, next(self.numbers), question(package))
                else:
                    break
                if not self._send(work):
                    held, full = work, True  # An answer that is still to come can use less than was taken from the limits for it.
            if self.ended:
                again, held = [], None
            if not self.running and not again and held is None:
                if self.ended or ordinal >= self.limit or (package := self.pages.last()) is None:
                    return
                ordinal, held = ordinal + 1, _Work(package, next(self.numbers), question(package))
                continue
            if (done := self._next()) is not None:
                full = False
                again += self._store(*done)

    def _send(self, work: _Work) -> bool:
        sent = begin(self.store, self.run, self.rule, self.project.permissions.digest, work.question, ordinal=work.ordinal, actor=self.actor)
        if isinstance(sent, Asked):
            if sent.status == "limit" and self.running:
                return False
            self.pages.unsent |= work.package.waits
            self._nothing(work, sent)
            return True
        work.sent, work.provider, work.tries = sent, self.shared or provider_for(self.rule), work.tries + 1
        self.shared = work.provider if getattr(work.provider, "several", False) else None
        self.asked += work.tries == 1
        self.running.append(work)
        threading.Thread(target=self._call, args=(work, work.provider, sent), daemon=True).start()
        return True

    def _call(self, work: _Work, provider: Provider, sent: Sent) -> None:
        try:
            reply = provider.ask(sent.request)
        except BaseException as error:  # noqa: BLE001 - the thread that waits is told
            reply = Reply("failed", detail=f"the provider broke off ({type(error).__name__})", final=True)
        self.came.put((work, reply))

    def _next(self) -> tuple[_Work, Reply] | None:
        """An answer, or nothing for a moment. A stop ends every request, and what had been answered is kept."""
        try:
            if cancelled():
                raise KeyboardInterrupt
            return self.came.get(timeout=NAP)
        except queues.Empty:
            return None
        except KeyboardInterrupt:
            self._stop()
            raise Cancelled(f"stopped after {count(self.asked, 'request')}, the verdicts so far are kept") from None

    def _stop(self) -> None:
        self.ended = True  # Whatever still comes in is kept, and nothing is asked because of it.
        for work in self.running:
            work.provider.stop()
        until = time.monotonic() + ENDING
        while self.running:
            try:
                work, reply = self.came.get(timeout=max(0.0, until - time.monotonic()))
            except queues.Empty:
                break
            self._store(work, reply if reply.status == "answered" else replace(reply, status="cancelled", detail="stopped by the operator"))
        for work in list(self.running):
            self._store(work, Reply("cancelled", detail="stopped by the operator"))

    def _store(self, work: _Work, reply: Reply) -> list[_Work]:
        """The receipt and the verdicts in one step, so that nothing is paid for twice. What comes back has to be asked: the same again if the provider was busy, the second round of a page, or once more what was refused."""
        self.running.remove(work)
        last = work.tries > 1 or self.ended
        told: list[dict[str, Any]] = []
        try:
            with self.store.together():
                asked, wait = finish(self.store, self.rule, work.sent, reply, actor=self.actor, last=last)
                if asked.status == "answered":
                    told = judge_answers.keep(self.store, self.project, [_answer(asked.data, work.package)], f"{self.rule.name}: {self.rule.model}", package=work.package, joined=True, book=self.pages.book)
        except (Conflict, InvalidInput) as error:  # What was judged is not what stands there now. The receipt is kept all the same.
            asked, wait = finish(self.store, self.rule, work.sent, reply, actor=self.actor, last=True)
            self.ended, self.stopped, told = True, str(error), []
        if wait is not None:
            work.due = time.monotonic() + wait
            return [work]
        if asked.status != "answered" or asked.final:
            self._nothing(work, asked)
        if isinstance(work.package, Together):
            self.told += told
            return []
        lost = [x for x in told if x["state"] in ("refused", "missing")]
        names = {x["q"] for x in told if x["state"] == "open"}
        still = {n: own for n, own in self.pages.open(work.package).items() if n not in names} if asked.status == "answered" else {}
        if work.once_more:
            self._corrected(work, told, still, asked.status == "answered")
            return []
        work.refused |= _reasons(still, lost)
        work.owed += lost
        files = next((tuple(tuple(f.split("/", 1)) for f in x["look"]) for x in told if x["state"] == "open"), work.files)
        if names and not self.ended and (package := self.pages.second(work.package, names, ["/".join(f) for f in files])) is not None:
            self.told += [x for x in told if x["state"] != "open"]
            return [_Work(package, next(self.numbers), question(package), refused=work.refused, owed=work.owed, files=files)]
        self.told += told
        if not work.refused or self.ended or (package := self.pages.again(work.package, work.refused, files)) is None:
            return []
        self.again += len(package.asked)
        return [_Work(package, next(self.numbers), question(package), owed=work.owed, once_more=True)]

    def _corrected(self, work: _Work, told: list[dict[str, Any]], still: Collection[str], answered: bool) -> None:
        """The second answer about refused sentences takes the place of the first one. A sentence that it leaves out keeps its reason."""
        if not answered:
            return
        self.corrected += len(work.package.asked) - len(still)
        before = {x["q"]: x for x in work.owed if x["state"] == "refused" and "q" in x}
        self.told = [x for x in self.told if not any(x is y for y in work.owed)] + [before.get(x["q"], x) if x["state"] == "missing" else x for x in told]

    def _nothing(self, work: _Work, asked: Asked) -> None:
        if asked.status in TOLD:
            self.unsure += [] if work.once_more else work.question.items  # Those are told as refused already.
            self.stopped = TOLD[asked.status].format(asked.detail or "no reason was given")
        if asked.final:
            self.stopped, self.ended = asked.detail, True


def _reasons(names: Mapping[str, bool], lost: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """Why nothing could be stored for each of these sentences."""
    found = {n: list(dict.fromkeys(x["reason"] for x in lost if x.get("q") == n and x["reason"])) for n in names}
    entries = list(dict.fromkeys(x["reason"] for x in lost if x["state"] == "refused" and not re.fullmatch(r"Q\d+", x.get("q", ""))))[:3]  # of entries that name no sentence, so it can be about any that is missing
    return {n: ". ".join(said or ([judge_texts.LEFT_OUT, *entries] if names[n] else [judge_texts.BESIDE_OPEN])) for n, said in found.items()}


def run(config: Path, *, permissions: Path | None, provider: str | None = None, limit: int = REQUESTS, jobs: int = JOBS, kind: str | None = None, dry_run: bool = False, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    """Each answer is kept at once, so whatever stops the run loses nothing."""
    if not 1 <= jobs <= MOST_JOBS:
        raise InvalidInput(f"--jobs expects a number from 1 to {MOST_JOBS}")
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    if not project.judge:
        raise Conflict(OFF)
    rule = allowed(project, provider, "judge", clock)
    shown: list[dict[str, Any]] = []
    pool = None
    with open_store(project, readonly=dry_run, clock=clock) as store:
        pages = _Pages(store, project, rule, last_evaluation(store)["moment"], kind)
        each = iter(pages)
        before = {u.ref for u in store.heads("usage")}
        first = None if dry_run else next(each, None)
        ready = first is not None or not dry_run and any(w.id == judge_queue.ACROSS for w in judge_queue.queue(store))
        for package in itertools.islice(itertools.chain(each, (x for x in [pages.last()] if x is not None)), limit) if dry_run else ():
            prepared, redactor, withheld = prepare(rule, question(package))
            shown.append({"package": package.name, "items": sorted(package.waits), "questions": len(package.shown) if isinstance(package, Together) else len(package.asked), "withheld": withheld, "instructions": prepared.instructions, "material": prepared.material, "redacted": dict(sorted(redactor.counts.items()))})
        if ready:
            work = store.start_run("assist", digest(["judge", rule.name, store.last_event()[0]]), owner=actor)
            interrupted(store, actor=actor)
            pool = _Pool(store, project, rule, work, jobs=jobs, limit=limit, actor=actor, pages=pages)
            try:
                pool.go(itertools.chain([first], each) if first is not None else each)
            except Cancelled:
                work.finish("cancelled", {"asked": pool.asked})
                raise
            work.finish("completed", {"asked": pool.asked, **({"stopped": pool.stopped} if pool.stopped else {})})
        used = totals([u for u in store.heads("usage") if u.ref not in before and u.provider == rule.name]).get(rule.name) if not dry_run else None
        left = judge_queue.counted(judge_queue.queue(store))
    left_out = len(pages.left_out)
    about = [f"{count(left_out, 'question')} not shown to {rule.name}, because the permission does not name the source, or because a text speaks to a model. An agent or a person looks at them"] if left_out else []
    kept_back = list(pages.kept_back)
    about += [f"Left out and not sent: {', '.join(kept_back[:20])}" + (f" and {len(kept_back) - 20} more" if len(kept_back) > 20 else "")] if kept_back else []
    if dry_run:
        lines = [f"{count(len(shown), 'request')} would go to {rule.name} ({rule.model}). Nothing was sent", *about, *(["", "Instructions", *shown[0]["instructions"].splitlines()] if shown else [])]
        lines += [y for x in shown for y in ("", f"Not sent, it holds {x['withheld']}: {x['package']}" if x["withheld"] else f"Request about {x['package']}", *([] if x["withheld"] else x["material"].splitlines()))]
        return Outcome("judge run", {"provider": rule.name, "model": rule.model, "dry_run": True, "requests": shown, "not_shown": left_out, "kept_back": kept_back, "left": left}, lines)
    asked, unsure, stopped, again, corrected = (pool.asked, pool.unsure, pool.stopped, pool.again, pool.corrected) if pool is not None else (0, [], "", 0, 0)
    outcome = recorded("judge run", pool.told if pool is not None else [], left, f"{rule.name}: {rule.model}", provider=rule.name, model=rule.model, simulated=rule.simulated, requests=asked, unclear=unsure, not_shown=left_out, kept_back=kept_back, asked_again=again, stored_then=corrected, stopped=stopped or None, usage=used)
    outcome.lines = [f"Asked {rule.name} ({rule.model}) with {count(asked, 'request')}" if asked else "Nothing was asked", *outcome.lines, *([f"{count(len(unsure), 'question')} without a usable answer"] if unsure else []), *([f"Asked once more about {count(again, 'sentence')} without a stored answer. {corrected:,} of them {'has' if corrected == 1 else 'have'} one now"] if again else []), *about, *([f"Stopped: {stopped}"] if stopped else []), *([_told(rule.name, used)] if used else []),
                     *(["No model gave these answers"] if rule.simulated else [])]
    outcome.status = "incomplete" if stopped else outcome.status
    return outcome
