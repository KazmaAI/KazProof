"""Bring earlier audits and portable exports into a workspace: stage, reconcile, activate once."""
from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import replace
import io
from itertools import islice
from pathlib import Path
from typing import Any
import zipfile

from .. import __version__
from ..domain import records as r
from ..domain.errors import Cancelled, Conflict, InvalidInput, NotPermitted, UnsupportedSchema
from ..domain.records import _relative as is_relative
from ..domain.wire import canonical, digest, digest_bytes, loads, plain
from ..evidence.assess import decision_id
from ..project import Project, load_project
from ..sources import audit as a
from ..sources.archive import Archive
from ..sources.local import settled
from ..storage.blobs import write_atomic
from ..storage.store import Change, Clock, Store, diverged, system_clock
from . import fitting
from .capture import source_record
from .findings import UNTOLD
from .outcome import Outcome, count, table
from .waiting import stopped
from .workspace import open_store, outside

BATCH = 2000
IMPORTER = "2"
EXPORT_FORMAT = "kazproof.export"
EXPORT = "export"  # stands in place of the name of an audit
DOCUMENTS, EVIDENCE = "documents", "evidence"
NOTHING = ("found no earlier audit here. KazProof reads a folder or a ZIP file that holds archive.json, claims.jsonl or export.json. A table such as CSV or Excel and a written report have to be put into the simple form first, "
           "which is claims.jsonl with findings.jsonl beside it. Audit archive in docs/FORMATS.md explains every field, and the folder examples/old-findings is a complete small example")
TABLES = (".csv", ".tsv", ".xlsx", ".xls", ".ods", ".md", ".txt", ".html", ".htm", ".docx", ".doc", ".pdf", ".json", ".jsonl")  # what other tools and people write their findings into


def cancelled() -> bool:
    """Checked before each batch, which is a durable boundary."""
    return stopped()


def _activated() -> None:
    """Last step inside the activation transaction."""


def _target(value: str, configured: Mapping[str, Any]) -> tuple[str, str]:
    """The source of a mapping, and the folder in it that stands for the beginning on the side of the audit."""
    name, _, folder = value.partition("/")
    folder = folder.rstrip("/")
    if name not in configured:
        raise InvalidInput(f"--map names the unknown source {name}, configured sources are {', '.join(configured)}")
    if folder and not is_relative(folder):
        raise InvalidInput(f"--map expects a folder inside of the source {name}, not {folder}")
    return name, f"{folder}/" if folder else ""


def used(audit: a.Audit) -> Iterator[tuple[str, str]]:
    """Every path that the audit names, with the name that says where it lies."""
    for item in audit.passes:
        for row in item.claims:
            yield DOCUMENTS, row.data["doc"]
            for token in row.data.get("evidence", ()):
                space, path, *_ = a.citation(token)
                yield space or EVIDENCE, path
            for path in row.data.get("evidence_files", ()):
                space, relative = a.namespace(path)
                yield space or EVIDENCE, relative


class Converter:
    """Deterministic record sequence for an audit. The same archive always yields the same revisions."""

    def __init__(self, audit: a.Audit, project: Project, mapping: Mapping[str, str], blobs: Mapping[str, str]):
        self.audit, self.project, self.blobs, self.given = audit, project, blobs, mapping
        self.heads: dict[str, r.Record] = {}
        self.sources: dict[str, r.SourceRecord] = {}
        self.groups: dict[str, str] = {}  # finding to group, as far as the passes were read
        self.notes: list[str] = []
        configured = {s.id: s for s in project.sources}
        self.targets = {name: _target(value, configured) for name, value in mapping.items()}
        self.mapping = {**{k: v for k, v in audit.namespaces.items() if v in configured}, **mapping}
        self.targets = {**{k: (v, "") for k, v in audit.namespaces.items() if v in configured}, **self.targets}
        self.configured = configured
        self.folders = sorted((k for k in mapping if k.endswith("/")), key=len, reverse=True)  # The longest beginning of a path says most about it.
        self._reached(mapping)

    def anew(self) -> Converter:
        """The same once more. A converter counts revisions, so it reads its audit only once."""
        return Converter(self.audit, self.project, self.given, self.blobs)

    def id(self, kind: str, *parts: Any) -> str:
        return r.make_id(kind, self.audit.name, *parts)

    def source(self, namespace: str) -> str:
        """Configured source for a namespace, otherwise a placeholder that has no captured content."""
        if namespace not in self.sources:
            if namespace in self.targets:
                record = source_record(self.project, self.configured[self.targets[namespace][0]])
            else:
                name = f"{self.audit.name}.{namespace}"
                role = "publication" if namespace == DOCUMENTS else "behavior"
                record = r.SourceRecord(id=r.named_id("source", name), rev=1, project=self.project.project, name=name,
                                        connector="archive", role=role)
            self.sources[namespace] = record
        return self.sources[namespace].id

    def _reached(self, mapping: Mapping[str, str]) -> None:
        """A folder that begins no path of the audit is a mistake. A name that nothing uses is told, because an archive can bring it for another project."""
        paths = [(space, path) for space, path in used(self.audit)]
        for name in self.folders:
            if not is_relative(name[:-1]):
                raise InvalidInput(f"--map expects the beginning of a path such as Help/, not {name}")
            if not any(space in (DOCUMENTS, EVIDENCE) and path.startswith(name) for space, path in paths):
                raise InvalidInput(f"--map names the folder {name}, and no path of the earlier audit begins with it")
        spaces = {space for space, _ in paths}
        self.notes += [f"--map names {name}, which this earlier audit does not use." for name in mapping if not name.endswith("/") and name not in spaces and name not in (DOCUMENTS, EVIDENCE)]

    def at(self, namespace: str, path: str) -> tuple[str, str]:
        """The source that holds a path of the audit, and the path in it. A folder of the audit counts before the name of the whole."""
        key = next((x for x in self.folders if path.startswith(x)), None) if namespace in (DOCUMENTS, EVIDENCE) else None
        source = self.source(key or namespace)
        return source, self.targets.get(key or namespace, ("", ""))[1] + path.removeprefix(key or "")

    def emit(self, record: r.Record, *, ignore_origin: bool = False) -> r.Record | None:
        """Number the revision. Return None if nothing changed since the previous pass."""
        prior = self.heads.get(record.id)
        if prior is not None:
            if type(prior) is not type(record):
                raise InvalidInput(f"{record.id} has two kinds")
            keep = {"origin": prior.origin} if ignore_origin and hasattr(record, "origin") else {}
            same = replace(record, rev=prior.rev, **keep)
            if same == prior:
                return None
            record = replace(record, rev=prior.rev + 1)
        self.heads[record.id] = record
        return record

    def origin(self, row: a.Row, ident: str, item: a.Pass) -> r.Origin:
        return r.Origin(namespace=self.audit.name, id=ident, raw=self.blobs[row.member], row=row.line, run=item.id)

    def records(self) -> Iterator[r.Record]:
        for item in self.audit.passes:
            for record, ignore in self._pass(item):
                saved = self.emit(record, ignore_origin=ignore)
                if saved is not None:
                    yield saved

    def _groups(self, item: a.Pass) -> dict[str, str]:
        """A finding has one group, the first that names it. A group that a pass does not repeat keeps whatever no other group took."""
        now: dict[str, str] = {}
        for row in item.groups:
            for name in row.data["members"]:
                if (first := now.setdefault(name, row.data["id"])) != row.data["id"]:
                    self.notes.append(f"{item.id} lists {name} in the groups {first} and {row.data['id']}. It is kept in {first}.")
        repeated = {row.data["id"] for row in item.groups}
        self.groups = {**{name: group for name, group in self.groups.items() if group not in repeated}, **now}
        return self.groups

    def _members(self, group: str, names: Iterable[str]) -> dict[str, Any]:
        held = [name for name in names if self.groups.get(name) == group]
        if held:
            return {"members": tuple(self.id("finding", name) for name in held)}
        return {"members": tuple(self.id("finding", name) for name in names), "status": "merged", "reason": "Other groups of the earlier audit hold all of its findings."}

    def _moved(self, item: a.Pass) -> Iterator[tuple[r.Record, bool]]:
        """Findings and groups that this pass does not repeat, but whose membership it changed."""
        repeated = {row.data["id"] for row in item.groups}
        for prior in list(self.heads.values()):
            if prior.kind == "finding" and prior.cause != (cause := self.id("cause", self.groups[prior.origin.id]) if prior.origin.id in self.groups else None):
                yield replace(prior, cause=cause), True
            elif prior.kind == "cause" and prior.origin.id not in repeated and prior.status != "merged":
                names = {self.id("finding", name): name for name in self.groups}
                left = tuple(m for m in prior.members if self.groups.get(names.get(m, "")) == prior.origin.id)
                if left != prior.members:
                    yield replace(prior, **({"members": left} if left else {"status": "merged"}), reason=f"Pass {item.id} lists findings of this group in another one."), True

    def _pass(self, item: a.Pass) -> Iterator[tuple[r.Record, bool]]:
        common = dict(rev=1, project=self.project.project)
        findings = {a.finding_claim(f): f for f in reversed(item.findings)}
        withdrawn = {w.data["id"]: w for w in item.withdrawals}
        groups = self._groups(item)
        for row in item.claims:
            data = row.data
            name = data["id"]
            extra = {k: v for k, v in data.items() if k not in a.CLAIM_FIELDS}
            ident = self.id("claim", name)
            yield r.Claim(id=ident, text=data["claim"], language=data["lang"], origin=self.origin(row, name, item),
                          extra=extra or None, disposition="unclassified", **common), True
            claim_ref = self.heads[ident].ref
            lines = [None if n is None else int(n) for n in (data.get("line"), *data.get("also_at", []))]
            documents, page = self.at(DOCUMENTS, data["doc"])
            for position, line in enumerate(lines):
                related = {"translation_of": "english_claim_id", "copy_of": "repo_claim_id"}
                yield r.Occurrence(
                    id=self.id("occurrence", name, position), claim=claim_ref, source=documents, path=page,
                    locator=r.Locator(start_line=line, end_line=line), language=data["lang"], state="unknown", method="import",
                    edition=data.get("edition"), origin=self.origin(row, name, item),
                    **{k: self.id("occurrence", data[v], 0) for k, v in related.items() if v in data}, **common), True
            position = len(lines)
            while (gone := self.heads.get(self.id("occurrence", name, position))) is not None:
                yield replace(gone, state="removed"), True
                position += 1
            question = data.get("question", "behavior")
            cited = [a.citation(token) for token in data.get("evidence", [])]
            spots = sorted({(space or EVIDENCE, path) for space, path, *_ in cited} | {(DOCUMENTS, data["doc"])})
            read_at = {self.at(space, path)[0]: item.revisions[space] for space, path in spots if space in item.revisions}
            for space, path, start, end in dict.fromkeys(cited):
                yield from self._selector(ident, question, space, path, "lines", (start, end))
            for path in dict.fromkeys(data.get("evidence_files", [])):
                space, relative = a.namespace(path)
                yield from self._selector(ident, question, space, relative, "file", ())
            finding = findings.get(name)
            reason = str(finding.data.get("actual") or "") if finding else ""
            for position in range(len(lines)):
                decision = self.id("decision", name, position)
                prior = self.heads.get(decision)
                verdict = self.audit.verdicts[data["verdict"].upper()]
                yield r.Decision(
                    id=decision, occurrence=self.heads[self.id("occurrence", name, position)].ref, question=question,
                    verdict=verdict, reason=reason.strip() or f"Recorded as {data['verdict']} by the earlier audit.",
                    method="import", actor=f"archive:{self.audit.name}", role="earlier audit", decided_at=item.performed_at,
                    basis="imported", citations=tuple(dict.fromkeys(data.get("evidence", []))),
                    policy="imported" if verdict == "out_of_scope" else None,
                    supersedes=prior.ref if prior is not None and prior.verdict != verdict else None,
                    origin=self.origin(row, name, item), extra={"verdict": data["verdict"], "scope": item.scope, "revisions": read_at}, **common), False
        yield from self._findings(item, withdrawn, groups, common)
        for row in item.groups:
            data = row.data
            yield r.Cause(id=self.id("cause", data["id"]), title=str(data.get("title") or data["id"]),
                          mechanism=str(data.get("mechanism") or "Grouped by the earlier audit without a stated mechanism."),
                          **self._members(data["id"], data["members"]),
                          remedy=str(data.get("remedy") or UNTOLD),
                          owner=a.owner(self.audit, data.get("owner")), origin=self.origin(row, data["id"], item), **common), True
        yield from self._moved(item)
        for row in item.coverage:
            data = row.data
            sample = a.flag(data.get("sample"))
            status = data["status"].lower()
            unread = str(data.get("remaining_work") or "")
            yield r.Coverage(
                id=self.id("coverage", data["doc"], data["lang"]), **dict(zip(("source", "path"), self.at(DOCUMENTS, data["doc"]))), method="import",
                status="partial" if sample and status == "checked" else status, sample=sample, language=data["lang"],
                completed=(str(data["review_range"]),) if data.get("review_range") else (),
                excluded=(r.Gap(subject=data["doc"], reason="remaining work", detail=unread),) if unread else (),
                origin=self.origin(row, data["doc"], item), extra=dict(data), **common), False

    def _selector(self, claim: str, question: str, space: str | None, path: str, form: str,
                  lines: tuple[int, ...]) -> Iterator[tuple[r.Record, bool]]:
        common = dict(rev=1, project=self.project.project)
        source, path = self.at(space or EVIDENCE, path)
        ident = r.make_id("selector", source, form, path, *lines)
        yield r.Selector(id=ident, source=source, form=form, path=path, lines=lines,
                         dependency="value" if lines else "context", **common), True
        yield r.Binding(id=r.make_id("binding", claim, ident, question), claim=claim, selector=ident, question=question,
                        role="decisive" if lines else "context", **common), True

    def _findings(self, item: a.Pass, withdrawn: Mapping[str, a.Row], groups: Mapping[str, str],
                  common: Mapping[str, Any]) -> Iterator[tuple[r.Record, bool]]:
        claims = {row.data["id"]: row for row in item.claims}
        present = set()
        for row in item.findings:
            data, name = row.data, row.data["id"]
            present.add(name)
            claim = a.finding_claim(row)
            places = 1 + len(claims[claim].data.get("also_at", []))
            gone = withdrawn.get(name)
            raw_owner = data.get("fix_in", data.get("owner"))
            yield r.Finding(
                id=self.id("finding", name), decisions=tuple(self.id("decision", claim, n) for n in range(places)),
                type=str(data.get("type") or "imported"), severity=a.SEVERITIES[str(data["severity"]).casefold()],
                title=str(data.get("topic") or claims[claim].data["claim"]),
                impact=str(data.get("impact") or UNTOLD), owner=a.owner(self.audit, raw_owner),
                status="withdrawn" if gone else "open", reason=str(gone.data["reason"]) if gone else "",
                actual=str(data.get("actual") or ""), suggested_fix=str(data.get("suggested_fix") or ""),
                cause=self.id("cause", groups[name]) if name in groups else None, origin=self.origin(row, name, item),
                extra=dict(data), **common), True
        # A later pass can record the claim as true and simply stop listing the finding.
        for ident, prior in list(self.heads.items()):
            if prior.kind != "finding" or prior.origin.id in present or prior.status != "open":
                continue
            row = claims.get(a.finding_claim(a.Row("", 0, prior.extra)))
            if row is not None and self.audit.verdicts[row.data["verdict"].upper()] == "supported":
                yield replace(prior, status="closed", origin=self.origin(row, prior.origin.id, item),
                              reason=f"Pass {item.id} records the claim as {row.data['verdict']}. Not verified here."), False


def describe(audit: a.Audit, converter: Converter) -> dict[str, Any]:
    """Reconciliation by identity, computed from the rows and not from the written records."""
    unique = {"claims": {c.data["id"] for p in audit.passes for c in p.claims},
              "findings": {f.data["id"] for p in audit.passes for f in p.findings},
              "withdrawn": {w.data["id"] for p in audit.passes for w in p.withdrawals},
              "documents": {(c.data["doc"], c.data["lang"]) for p in audit.passes for c in (*p.coverage, *p.claims)},
              "groups": {g.data["id"] for p in audit.passes for g in p.groups}}
    missing, prior, passes = {}, set(), []
    for item in audit.passes:
        names = {c.data["id"] for c in item.claims}
        if prior - names:
            missing[item.id] = sorted(prior - names)
        prior |= names
        passes.append({"id": item.id, "performed_at": item.performed_at, "scope": item.scope, "limits": list(item.limits),
                       "revisions": dict(item.revisions), **a.totals(audit, item)})
    findings = {a.finding_claim(f) for p in audit.passes[-1:] for f in p.findings}
    silent = sorted(c.data["id"] for p in audit.passes[-1:] for c in p.claims
                    if audit.verdicts[c.data["verdict"].upper()] in ("contradicted", "partial", "conflict") and c.data["id"] not in findings)
    return {"archive": audit.name, "format": audit.form, "unique": {k: len(v) for k, v in unique.items()}, "passes": passes,
            "not_repeated": missing, "repeated_text": a.repeated_text(audit), "without_finding": silent,
            "sources": {k: v.id for k, v in sorted(converter.sources.items())}, "notes": [*audit.notes, *converter.notes]}


def _pull(store: Store, run, items: Iterable[r.Record]) -> int:
    """Stage records in batches. A resumed run skips what is already durable."""
    source = enumerate(items)
    for _ in islice(source, run.cursor):
        pass
    while True:
        if cancelled():
            raise Cancelled(f"stopped after {run.cursor} staged records, repeat the command to continue")
        batch = list(islice(source, BATCH))
        if not batch:
            return run.cursor
        run.stage(batch, batch[-1][0] + 1, {"staged": batch[-1][0] + 1})


def _activate(store: Store, run, report: dict[str, Any], sources: Iterable[r.SourceRecord], *, actor: str,
              keep_local: bool) -> dict[str, Any]:
    with store.change("import", actor=actor, reason=f"Imported {report['archive']}", run=run) as change:
        for record in sources:
            if store.find(record.id) is None:
                change.save(record)
        written = change.adopt(run.id, keep_local=keep_local)
        report = {**report, "activated": True, "records": written["written"], "kept_local": written["kept_local"]}
        run.finish("completed", report)
        _activated()
    return report


# The same audit with other sources ------------------------------------------------------------------------------------------

def _last(store: Store, name: str) -> r.Run | None:
    """The import of an audit with this name that counts now."""
    return next((x for x in reversed(store.runs("import")) if x.status == "completed" and x.stats.get("archive") == name), None)


def _said(record: r.Record) -> dict[str, Any]:
    """What an audit says in a record, without the place where its document or its evidence lies and without the numbers of revisions, which every move raises."""
    told = r.to_wire(record)
    for name, ident, rev, _ in r.references(record):
        if rev is not None:
            told[name] = ident
    for name in ("rev", *(("source", "path") if record.kind in ("occurrence", "coverage") else ())):
        told.pop(name)
    if record.kind == "decision" and told.get("extra"):
        told["extra"].pop("revisions", None)
    return told


def _recorded(store: Store, new: r.Record) -> r.Record | None:
    """The newest revision here that says what this one says. Whoever changed it afterwards was no import."""
    told = _said(new)
    return next((x for x in reversed(store.history(new.id)) if _said(x) == told), None) if store.find(new.id) is not None else None


def _known(store: Store, converter: Converter) -> bool:
    """Whether the project has everything that the audit says, wherever its documents and its evidence lie."""
    for _ in converter.records():
        pass
    return all(x.kind in ("selector", "binding") or _recorded(store, x) is not None for x in converter.heads.values())


def _written(store: Store, ref: str) -> str:
    """What an import wrote a revision: `audit`, `export` for the history of another computer, in which nobody can tell any more who wrote what, or nothing for a person or a rule."""
    _, _, operation, reason = store.event_of(ref)
    return "" if operation != "import" else "audit" if reason.startswith("Imported ") and reason != f"Imported {EXPORT}" else "export"


def _cited(converter: Converter) -> dict[str, set[tuple[str, tuple[int, ...]]]]:
    """The places that the audit names for each statement, by the end of their path. The source and the folder before it can be others now."""
    found: dict[str, set[tuple[str, tuple[int, ...]]]] = {}
    for item in converter.audit.passes:
        for row in item.claims:
            spots = found.setdefault(converter.id("claim", row.data["id"]), set())
            spots |= {(path, (start, end)) for _, path, start, end in map(a.citation, row.data.get("evidence", ()))}
            spots |= {(a.namespace(path)[1], ()) for path in row.data.get("evidence_files", ())}
    return found


def _of_audit(store: Store, link: r.Binding, spots: Iterable[tuple[str, tuple[int, ...]]]) -> bool:
    """Whether the audit made this link and no person did."""
    if (by := _written(store, f"{link.id}@1")) != "export":
        return by == "audit"
    selector = store.get(link.selector)
    ends = lambda one, other: f"/{one}".endswith(f"/{other}")  # noqa: E731
    return selector.origin is None and selector.quote is None and selector.at is None and selector.form in ("lines", "file") and any(
        tuple(selector.lines) == lines and (ends(selector.path, path) or ends(path, selector.path)) for path, lines in spots)


def _differs(store: Store, now: r.Record, new: r.Record) -> bool:
    """Whether this import has to change a link of an earlier one. A link that somebody took away here stays away."""
    return now.role != new.role and now.method is None and _written(store, now.ref) == "audit"


def _elsewhere(store: Store, converter: Converter) -> int:
    """How many statements or their evidence would lie elsewhere now."""
    moved = set()
    for new in converter.heads.values():
        now = store.find(new.id)
        if new.kind == "occurrence" and (now.source, now.path) != (new.source, new.path):
            moved.add(r.split_ref(new.claim)[0])
        elif new.kind == "binding" and (now is None or new.role != "none" and _differs(store, now, new)):
            moved.add(new.claim)
    return len(moved)


def _earlier(audit: a.Audit, passes: int) -> a.Audit:
    return replace(audit, passes=audit.passes[:passes])


def _go_on(store: Store, change: Change, before: Converter, converter: Converter, *, keep_local: bool) -> tuple[int, list[str]]:
    """Write what the further passes of an audit say, on top of what is here. `before` has read the passes that are here already."""
    pins: dict[str, str] = {}  # The archive counts the revisions of its own rows, and a move is one more here.
    said = dict(before.heads)  # what the audit said last about each record
    written, apart, passed = 0, [], {x.ref for x in before.anew().records()}

    def pinned(ref: str) -> str:
        if ref not in pins and (old := said.get(r.split_ref(ref)[0])) is not None and (here := _recorded(store, old)) is not None:
            pins[ref] = here.ref
        return pins.get(ref, ref)
    for new in converter.records():
        if new.ref in passed:
            continue
        now, old = store.find(new.id), said.get(new.id)
        if now is not None and _said(now) != _said(new) and (old is None or _said(now) != _said(old)):
            apart.append(new.origin.id if getattr(new, "origin", None) else new.id)
            continue
        fields = {name: pinned(f"{ident}@{rev}") for name, ident, rev, _ in r.references(new) if rev is not None}
        said[new.id] = new
        saved = change.save(replace(new, rev=now.rev if now else 1, **fields))
        pins[new.ref] = saved.ref
        written += now is None or saved.ref != now.ref
    if apart and not keep_local:
        raise diverged(apart)
    return written, apart


def _move(store: Store, run: Any, report: dict[str, Any], converter: Converter, *, actor: str, further: Converter | None = None, keep_local: bool = False) -> dict[str, Any]:
    """Look for the statements in the sources that were named now. What people decided here stays, and so does a statement whose words somebody corrected here.
    `further` has read the whole archive if it has more passes than what is here."""
    written, kept, placed = 0, [], {}
    with store.change("import", actor=actor, reason=f"Imported {report['archive']} again with other sources", run=run) as change:
        for source in {**converter.sources, **(further.sources if further else {})}.values():
            if store.find(source.id) is None:
                change.save(source)
        for new in converter.heads.values():
            now = store.find(new.id)
            if new.kind in ("selector", "binding"):
                if now is None or new.kind == "binding" and _differs(store, now, new):
                    written += change.save(new if now is None else replace(now, role=new.role)).rev > 0
            elif new.kind == "occurrence" and (now.source, now.path) != (new.source, new.path):
                if r.split_ref(now.claim)[0] != r.split_ref(new.claim)[0]:
                    kept.append(new.origin.id)
                    continue
                placed[new.id] = change.save(replace(now, source=new.source, path=new.path, locator=new.locator, snapshot=None, quote_digest=None, page=None, status=new.status, state="removed" if now.state == "removed" else new.state))
            elif new.kind == "coverage" and (now.source, now.path) != (new.source, new.path):
                change.save(replace(now, source=new.source, path=new.path))
                written += 1
            elif new.kind == "decision" and (place := placed.get(r.split_ref(now.occurrence)[0])) is not None:
                answer = store.find(decision_id(place.id, now.question))
                if answer is None or answer.basis == "imported":  # The next evaluation takes the old answer over once more, now with the evidence that is meant. What a person said stays.
                    change.save(replace(now, occurrence=place.ref, extra={**now.extra, "revisions": new.extra["revisions"]}))
                    written += 1
        cited = _cited(converter)
        for claim in [x.id for x in converter.heads.values() if x.kind == "claim"]:
            for link in store.referrers(claim, kind="binding", role="claim"):
                if link.id not in converter.heads and link.role != "none" and link.method is None and _of_audit(store, link, cited.get(claim, ())):
                    change.save(replace(link, role="none"))  # It named a place in a source that is not meant any more.
                    written += 1
        if further is not None:
            more, apart = _go_on(store, change, converter, further, keep_local=keep_local)
            written, kept = written + more, [*kept, *apart]
        report = {**report, "activated": True, "records": written + len(placed), "kept_local": sorted(set(kept))}
        run.finish("completed", report)
    return report


def _finished(report: Mapping[str, Any], run: str, *, repeated: bool = False, fit: Mapping[str, Any] | None = None) -> Outcome:
    """`fit` tells whether the audit belongs to the chosen sources. It is about this moment, so no run keeps it."""
    result = {**plain(report), "already_imported": repeated, **({"fit": plain(fit)} if fit else {})}
    lines = ["This input was imported before. Nothing changed." if repeated else
             f"Imported {report['archive']}." if report.get("activated") else "Dry run. Nothing was written."]
    if report.get("moved") and not repeated:
        lines.append(f"This audit was imported before with other sources. {count(report['moved'], 'statement')} {'lie' if report.get('activated') else 'would lie'} in the chosen ones now, and what was decided here stays.")
    if (kept := report.get("kept_local")) and not repeated:
        lines.append(f"{count(len(kept), 'record')} {'stays as it is' if len(kept) == 1 else 'stay as they are'} here, because somebody or a check changed {'it' if len(kept) == 1 else 'them'} since: {', '.join(kept[:10])}")
    lines += table(report["unique"].items())
    for item in report.get("passes", ()):
        lines.append(f"{item['id']}  {item['scope']}  {count(item['claims'], 'claim')}, {count(item['findings'], 'finding')}, {item['withdrawn']} withdrawn")
    for name, missing in report.get("not_repeated", {}).items():
        lines.append(f"{name} did not repeat {len(missing)} earlier claims. Their last known result is kept.")
    if report.get("without_finding"):
        lines.append(f"{len(report['without_finding'])} incorrect claims have no finding in the archive.")
    lines += list(report.get("notes", ()))
    lines += fitting.lines(fit) if fit else ()
    lines.append("Imported verdicts are attributed to the earlier audit. They are not verified by this workspace.")
    return Outcome("import", result, lines, run=run)


def run_import(config: Path, source: Path, *, mapping: Mapping[str, str] | None = None, name: str = "ledger", dry_run: bool = False,
               keep_local: bool = False, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    mapping = dict(mapping or {})
    settled(source)
    if source.suffix.casefold() in TABLES and source.is_file():
        raise InvalidInput(NOTHING)
    with Archive(source) as archive, open_store(project, readonly=dry_run, clock=clock) as store:
        if archive.has("export.json"):
            return _import_export(store, archive, dry_run=dry_run, actor=actor)
        if archive.has("archive.json"):
            audit = a.read_archive(archive)
        elif archive.has("claims.jsonl"):
            audit = a.read_flat(archive, name)
        else:
            raise InvalidInput(NOTHING)
        blobs = {member: digest_bytes(data) for member, data in audit.members.items()}
        converter = Converter(audit, project, mapping, blobs)
        key = digest([IMPORTER, audit.name, audit.form, sorted(blobs.items()), sorted(converter.mapping.items()), keep_local,
                      plain(archive.read_digests.get("archive.json"))])
        last, moved, before = _last(store, audit.name), 0, None
        if last is not None and last.input_digest != key:
            here = [x["id"] for x in last.stats["passes"]]
            if len(audit.passes) > len(here) and [x.id for x in audit.passes[:len(here)]] == here:  # The audit went on since.
                early = _earlier(audit, len(here))
                before = Converter(early, project, {k: v for k, v in mapping.items() if not k.endswith("/") or any(path.startswith(k) for _, path in used(early))}, blobs)
                if _known(store, before) and any(store.find(x.ref) != x for x in before.anew().records()):
                    moved = _elsewhere(store, before)
                else:
                    before = None  # Nothing lies elsewhere, so the archive only adds to what is here.
            elif _known(store, converter):
                moved = _elsewhere(store, converter)
            converter = converter.anew()
        if dry_run:
            found = sum(1 for _ in converter.records())
            return _finished({**describe(audit, converter), "activated": False, "records": found, **({"moved": moved} if moved else {})}, "", fit=fitting.look(store, project, audit, converter.targets))
        if (done := store.completed_run("import", key)) and not moved:
            return _finished(done.stats, done.id, repeated=True)
        for data in audit.members.values():
            store.blobs.put(data)
        if moved or before is not None:
            for _ in converter.records():
                pass
            with store.together():  # A refusal leaves no run that waits to go on.
                run = store.start_run("import", key, owner=actor)
                report = _move(store, run, {**describe(audit, converter), **({"moved": moved} if moved else {})}, before or converter, actor=actor, further=converter.anew() if before else None, keep_local=keep_local)
            return _finished(report, run.id, fit=fitting.look(store, project, audit, converter.targets))
        run = store.start_run("import", key, owner=actor)
        _pull(store, run, converter.records())
        report = _activate(store, run, describe(audit, converter), converter.sources.values(), actor=actor, keep_local=keep_local)
        return _finished(report, run.id, fit=fitting.look(store, project, audit, converter.targets))


# Portable export ---------------------------------------------------------------------------


def export(config: Path, target: Path, *, state_dir: Path | None = None, permissions: Path | None = None) -> Outcome:
    """Write every revision and all needed content to one ZIP file with reproducible bytes."""
    project = load_project(config, state_dir=state_dir, permissions=permissions)
    if target.exists():
        raise InvalidInput(f"{target.name} already exists, choose a new file")
    outside(project, target)  # A file with the text of all documents must not become a document.
    with open_store(project) as store:
        if store.withheld:
            raise NotPermitted("an export holds everything that was ever recorded, and some documents may not be read any more. A backup is possible, keep it as safe as the workspace")
        members: dict[str, bytes] = {}
        counts: dict[str, int] = {}
        for kind in store.kinds():
            lines = list(store.bodies(kind))  # In written order, which tells the newest snapshot of a source.
            counts[kind] = len(lines)
            members[f"records/{kind}.jsonl"] = ("\n".join(lines) + "\n").encode("utf-8")
        members["events.jsonl"] = "".join(r.dump(e) + "\n" for e in store.events()).encode("utf-8")
        members["runs.jsonl"] = "".join(r.dump(x) + "\n" for x in store.runs() if x.status not in ("running", "staged")).encode("utf-8")
        for name in sorted(store.referenced_blobs()):
            members[f"blobs/{name}"] = store.blobs.get(name)
        sequence, head = store.last_event()
    meta = {"format": EXPORT_FORMAT, "schema": 1, "project": project.project, "engine": __version__, "records": counts,
            "events": sequence, "last_event": head,
            "members": {n: {"bytes": len(b), "sha256": digest_bytes(b)} for n, b in members.items()}}
    members["export.json"] = canonical(meta).encode("utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(members):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type, info.create_system, info.external_attr = zipfile.ZIP_DEFLATED, 3, 0o600 << 16
            archive.writestr(info, members[name])
    write_atomic(target, buffer.getvalue())
    result = {"records": counts, "events": sequence, "content": sum(n.startswith("blobs/") for n in members),
              "sha256": digest_bytes(buffer.getvalue())}
    return Outcome("export", result, [f"Exported {count(sum(counts.values()), 'revision')} and {count(result['content'], 'content file')}.",
                                      "The file contains full source text. Share it only with people who may read every source."],
                   artifacts=[target.name])


def _import_export(store: Store, archive: Archive, *, dry_run: bool, actor: str) -> Outcome:
    raw = archive.read("export.json")
    meta = loads(raw.decode("utf-8", "replace"), "export.json")
    if not isinstance(meta, dict) or meta.get("format") != EXPORT_FORMAT or not isinstance(meta.get("members"), dict):
        raise InvalidInput("export.json is not a KazProof export")
    if meta.get("schema") != 1:
        raise UnsupportedSchema("export.json uses an unsupported schema")
    if meta.get("project") != store.project:
        raise InvalidInput(f"the export belongs to project {meta.get('project')}, this workspace is {store.project}")
    key = digest(["export", digest_bytes(raw)])
    content: dict[str, bytes] = {}
    for name, pin in sorted(meta["members"].items()):
        data = archive.read(name)
        if not isinstance(pin, dict) or (pin.get("bytes"), pin.get("sha256")) != (len(data), digest_bytes(data)):
            raise InvalidInput(f"archive member {name} does not match its declared digest and size")
        if name.startswith("blobs/") and name.removeprefix("blobs/") != digest_bytes(data):
            raise InvalidInput(f"archive member {name} is stored under the wrong digest")
        if not name.startswith("blobs/"):
            try:
                data.decode("utf-8")
            except UnicodeDecodeError as error:
                raise InvalidInput(f"archive member {name} is not UTF-8 at byte {error.start}") from None
        content[name] = data

    def records() -> Iterator[r.Record]:
        for name in sorted(n for n in content if n.startswith("records/")):
            for number, line in enumerate(content[name].decode("utf-8").splitlines(), 1):
                record = r.load(line, f"{name}:{number}")
                if record.project != store.project or r.dump(record) != line:
                    raise InvalidInput(f"{name}:{number} is not a canonical record of this project")
                needed = [d for d in r.blobs(record) if f"blobs/{d}" not in content]
                if needed:
                    raise InvalidInput(f"{name}:{number} needs the missing content {needed[0]}")
                yield record

    counts: dict[str, int] = {}
    for record in records():
        counts[record.kind] = counts.get(record.kind, 0) + 1
    if counts != meta.get("records"):
        raise InvalidInput("the export does not contain the declared number of records")
    done = store.completed_run("import", key)
    if done is None and any((stored := store.body(x.id, x.rev)) and stored[0] != r.dump(x) for x in records()):  # A preview has to say it too, or it promises what the import refuses.
        raise Conflict("this project holds other data than the export, which only goes on from the same history. Put the project file into a new folder, start it there and import the export into that one")
    report = {"archive": EXPORT, "format": EXPORT_FORMAT, "unique": counts, "events": meta.get("events"),
              "last_event": meta.get("last_event"), "activated": False}
    if dry_run:
        return _finished(report, "")
    if done:
        return _finished(done.stats, done.id, repeated=True)
    for name, data in content.items():
        if name.startswith("blobs/") or name == "events.jsonl":
            store.blobs.put(data)
    past = []
    for number, line in enumerate(content.get("runs.jsonl", b"").decode("utf-8").splitlines(), 1):
        item = r.load(line, f"runs.jsonl:{number}")
        if item.kind != "run" or item.project != store.project:
            raise InvalidInput(f"runs.jsonl:{number} is not a run of this project")
        past.append(item)
    store.adopt_runs(past)
    run = store.start_run("import", key, owner=actor)
    _pull(store, run, records())
    return _finished(_activate(store, run, report, (), actor=actor, keep_local=False), run.id)
