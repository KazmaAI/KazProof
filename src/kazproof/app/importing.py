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
from ..domain.wire import canonical, digest, digest_bytes, loads, plain
from ..project import Project, load_project
from ..sources import audit as a
from ..sources.archive import Archive
from ..storage.blobs import write_atomic
from ..storage.store import Clock, Store, system_clock
from .capture import source_record
from .findings import UNTOLD
from .outcome import Outcome, count, table
from .waiting import stopped
from .workspace import open_store, outside

BATCH = 2000
IMPORTER = "2"
EXPORT_FORMAT = "kazproof.export"
DOCUMENTS, EVIDENCE = "documents", "evidence"


def cancelled() -> bool:
    """Checked before each batch, which is a durable boundary."""
    return stopped()


def _activated() -> None:
    """Last step inside the activation transaction."""


class Converter:
    """Deterministic record sequence for an audit. The same archive always yields the same revisions."""

    def __init__(self, audit: a.Audit, project: Project, mapping: Mapping[str, str], blobs: Mapping[str, str]):
        self.audit, self.project, self.blobs = audit, project, blobs
        self.heads: dict[str, r.Record] = {}
        self.sources: dict[str, r.SourceRecord] = {}
        self.groups: dict[str, str] = {}  # finding to group, as far as the passes were read
        self.notes: list[str] = []
        configured = {s.id: s for s in project.sources}
        for name in mapping.values():
            if name not in configured:
                raise InvalidInput(f"--map names the unknown source {name}, configured sources are {', '.join(configured)}")
        self.mapping = {**{k: v for k, v in audit.namespaces.items() if v in configured}, **mapping}
        self.configured = configured

    def id(self, kind: str, *parts: Any) -> str:
        return r.make_id(kind, self.audit.name, *parts)

    def source(self, namespace: str) -> str:
        """Configured source for a namespace, otherwise a placeholder that has no captured content."""
        if namespace not in self.sources:
            if namespace in self.mapping:
                record = source_record(self.project, self.configured[self.mapping[namespace]])
            else:
                name = f"{self.audit.name}.{namespace}"
                role = "publication" if namespace == DOCUMENTS else "behavior"
                record = r.SourceRecord(id=r.named_id("source", name), rev=1, project=self.project.project, name=name,
                                        connector="archive", role=role)
            self.sources[namespace] = record
        return self.sources[namespace].id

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
            lines = [int(n) for n in (data["line"], *data.get("also_at", []))]
            documents = self.source(DOCUMENTS)
            for position, line in enumerate(lines):
                related = {"translation_of": "english_claim_id", "copy_of": "repo_claim_id"}
                yield r.Occurrence(
                    id=self.id("occurrence", name, position), claim=claim_ref, source=documents, path=data["doc"],
                    locator=r.Locator(start_line=line, end_line=line), language=data["lang"], state="unknown", method="import",
                    edition=data.get("edition"), origin=self.origin(row, name, item),
                    **{k: self.id("occurrence", data[v], 0) for k, v in related.items() if v in data}, **common), True
            position = len(lines)
            while (gone := self.heads.get(self.id("occurrence", name, position))) is not None:
                yield replace(gone, state="removed"), True
                position += 1
            question = data.get("question", "behavior")
            cited = [a.citation(token) for token in data.get("evidence", [])]
            spaces = {space or EVIDENCE for space, *_ in cited} | {DOCUMENTS}
            read_at = {self.source(name): item.revisions[name] for name in sorted(spaces & item.revisions.keys())}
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
                id=self.id("coverage", data["doc"], data["lang"]), source=self.source(DOCUMENTS), path=data["doc"], method="import",
                status="partial" if sample and status == "checked" else status, sample=sample, language=data["lang"],
                completed=(str(data["review_range"]),) if data.get("review_range") else (),
                excluded=(r.Gap(subject=data["doc"], reason="remaining work", detail=unread),) if unread else (),
                origin=self.origin(row, data["doc"], item), extra=dict(data), **common), False

    def _selector(self, claim: str, question: str, space: str | None, path: str, form: str,
                  lines: tuple[int, ...]) -> Iterator[tuple[r.Record, bool]]:
        common = dict(rev=1, project=self.project.project)
        source = self.source(space or EVIDENCE)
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


def _finished(report: Mapping[str, Any], run: str, *, repeated: bool = False) -> Outcome:
    result = {**plain(report), "already_imported": repeated}
    lines = ["This input was imported before. Nothing changed." if repeated else
             f"Imported {report['archive']}." if report.get("activated") else "Dry run. Nothing was written."]
    lines += table(report["unique"].items())
    for item in report.get("passes", ()):
        lines.append(f"{item['id']}  {item['scope']}  {count(item['claims'], 'claim')}, {count(item['findings'], 'finding')}, {item['withdrawn']} withdrawn")
    for name, missing in report.get("not_repeated", {}).items():
        lines.append(f"{name} did not repeat {len(missing)} earlier claims. Their last known result is kept.")
    if report.get("without_finding"):
        lines.append(f"{len(report['without_finding'])} incorrect claims have no finding in the archive.")
    lines += list(report.get("notes", ()))
    lines.append("Imported verdicts are attributed to the earlier audit. They are not verified by this workspace.")
    return Outcome("import", result, lines, run=run)


def run_import(config: Path, source: Path, *, mapping: Mapping[str, str] | None = None, name: str = "ledger", dry_run: bool = False,
               keep_local: bool = False, state_dir: Path | None = None, actor: str = "operator", clock: Clock = system_clock) -> Outcome:
    project = load_project(config, state_dir=state_dir)
    mapping = dict(mapping or {})
    with Archive(source) as archive, open_store(project, readonly=dry_run, clock=clock) as store:
        if archive.has("export.json"):
            return _import_export(store, archive, dry_run=dry_run, actor=actor)
        if archive.has("archive.json"):
            audit = a.read_archive(archive)
        elif archive.has("claims.jsonl"):
            audit = a.read_flat(archive, name)
        else:
            raise InvalidInput("found no archive.json, export.json or claims.jsonl in the archive")
        blobs = {member: digest_bytes(data) for member, data in audit.members.items()}
        converter = Converter(audit, project, mapping, blobs)
        key = digest([IMPORTER, audit.name, audit.form, sorted(blobs.items()), sorted(converter.mapping.items()), keep_local,
                      plain(archive.read_digests.get("archive.json"))])
        if dry_run:
            found = sum(1 for _ in converter.records())
            return _finished({**describe(audit, converter), "activated": False, "records": found}, "")
        if done := store.completed_run("import", key):
            return _finished(done.stats, done.id, repeated=True)
        for data in audit.members.values():
            store.blobs.put(data)
        run = store.start_run("import", key, owner=actor)
        _pull(store, run, converter.records())
        report = _activate(store, run, describe(audit, converter), converter.sources.values(), actor=actor, keep_local=keep_local)
        return _finished(report, run.id)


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
    report = {"archive": "export", "format": EXPORT_FORMAT, "unique": counts, "events": meta.get("events"),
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
