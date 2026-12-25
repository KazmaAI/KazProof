"""Normalize earlier audits: a versioned multi-pass archive or the flat ledger of the preview.

Rows are checked and located here, but never corrected. A row that cannot be interpreted is a
reported problem with its member and line, and any problem keeps the import from being activated.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Iterator, Mapping
import csv
from dataclasses import dataclass, field
import io
import re
from typing import Any

from ..domain.errors import InvalidInput, UnsupportedSchema
from ..domain.ledger import normalize
from ..domain.records import _relative as is_relative
from ..domain.wire import is_time, loads
from .archive import Archive

FORMAT = "kazproof.audit-archive"
SCHEMA = 1
VERDICTS = {
    "TRUE": "supported", "ACCURATE": "supported", "CORRECT": "supported", "SUPPORTED": "supported",
    "FALSE": "contradicted", "INCORRECT": "contradicted", "STALE": "contradicted", "OUTDATED": "contradicted",
    "CONTRADICTED": "contradicted", "PARTIAL": "partial", "PARTLY_TRUE": "partial", "MISLEADING": "partial",
    "UNVERIFIED": "insufficient", "UNVERIFIABLE": "insufficient", "UNKNOWN": "insufficient", "INSUFFICIENT": "insufficient",
    "CONFLICT": "conflict", "NOT_CHECKABLE": "out_of_scope", "OUT_OF_SCOPE": "out_of_scope",
}
OWNERS = ("docs", "product", "publication", "translation", "policy", "unassigned")
SEVERITIES = {s.casefold(): s for s in ("Critical", "High", "Medium", "Low")}
CITATION = re.compile(r"(.*\S.*):(\d{1,9})(?:-(\d{1,9}))?")
MAX_PROBLEMS = 200
CLAIM_FIELDS = {"id", "doc", "lang", "line", "also_at", "claim", "verdict", "evidence", "evidence_files", "english_claim_id",
                "repo_claim_id", "question", "edition"}


@dataclass(frozen=True)
class Row:
    member: str
    line: int
    data: Mapping[str, Any]

    @property
    def where(self) -> str:
        return f"{self.member}:{self.line}"


@dataclass
class Pass:
    id: str
    performed_at: str | None
    scope: str
    limits: tuple[str, ...]
    revisions: Mapping[str, str]
    predecessor: str | None
    declared: Mapping[str, Any]
    claims: list[Row] = field(default_factory=list)
    findings: list[Row] = field(default_factory=list)
    withdrawals: list[Row] = field(default_factory=list)
    coverage: list[Row] = field(default_factory=list)
    groups: list[Row] = field(default_factory=list)


@dataclass
class Audit:
    name: str
    form: str
    namespaces: Mapping[str, str]
    verdicts: Mapping[str, str]
    owners: Mapping[str, str]
    passes: list[Pass]
    members: dict[str, bytes]
    notes: list[str] = field(default_factory=list)


class Problems:
    """Collect located problems so that one run shows everything that needs correction."""

    def __init__(self) -> None:
        self.items: list[str] = []

    def add(self, where: str, message: str) -> None:
        self.items.append(f"{where} {message}")
        if len(self.items) >= MAX_PROBLEMS:
            self.stop()

    def stop(self) -> None:
        if self.items:
            shown = "\n  ".join(self.items[:20])
            more = f"\n  and {len(self.items) - 20} more" if len(self.items) > 20 else ""
            raise InvalidInput(f"the archive was not imported, {len(self.items)} problem(s):\n  {shown}{more}")


def rows(member: str, data: bytes, problems: Problems) -> Iterator[Row]:
    """Parse JSON Lines or CSV with stable row numbers. Bad rows are reported and skipped."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        line = data[:error.start].count(b"\n") + 1
        problems.add(f"{member}:{line}", "is not valid UTF-8")
        return
    if member.endswith(".csv"):
        reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
        names = reader.fieldnames or []
        if not names or len(set(names)) != len(names):
            problems.add(f"{member}:1", "needs a header with unique names")
            return
        try:
            for item in reader:
                if None in item or None in item.values():
                    problems.add(f"{member}:{reader.line_num}", "has a different number of cells than the header")
                else:
                    yield Row(member, reader.line_num, {k: v for k, v in item.items() if v != ""})
        except csv.Error as error:
            problems.add(f"{member}:{reader.line_num}", f"is not valid CSV ({error})")
        return
    for number, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            value = loads(line, "row")
        except InvalidInput as error:
            problems.add(f"{member}:{number}", str(error))
            continue
        if isinstance(value, dict):
            yield Row(member, number, value)
        else:
            problems.add(f"{member}:{number}", "expected an object")


def _keys(value: Any, where: str, required: tuple[str, ...], optional: tuple[str, ...] = ()) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise InvalidInput(f"{where} expected an object")
    for key in value:
        if key not in required and key not in optional:
            raise InvalidInput(f"unknown field {where}.{ascii(key)[1:-1]}")
    for key in required:
        if key not in value:
            raise InvalidInput(f"missing field {where}.{key}")
    return value


def _texts(value: Any, where: str) -> Mapping[str, str]:
    if not isinstance(value, dict) or any(not isinstance(v, str) or not v.strip() for v in value.values()):
        raise InvalidInput(f"{where} expected an object of text values")
    return value


def _rename(items: Iterator[Row], names: Mapping[str, str]) -> Iterator[Row]:
    """Apply a declared field map of the form {"text": "claim"}: expected name to archive name."""
    back = {theirs: ours for ours, theirs in names.items()}
    for item in items:
        yield Row(item.member, item.line, {back.get(k, k): v for k, v in item.data.items()}) if back else item


def read_archive(source: Archive) -> Audit:
    meta = _keys(loads(source.read("archive.json").decode("utf-8-sig", "replace"), "archive.json"), "archive.json",
                 ("format", "schema", "archive", "passes", "files"),
                 ("languages", "namespaces", "verdicts", "owners", "fields", "notes"))
    if meta["format"] != FORMAT:
        raise InvalidInput(f"archive.json format is not {FORMAT}")
    if meta["schema"] != SCHEMA:
        raise UnsupportedSchema(f"archive.json uses an unsupported schema, this release reads schema {SCHEMA}")
    if not isinstance(meta["archive"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", meta["archive"]):
        raise InvalidInput("archive.json archive expected a short ASCII name")
    files = meta["files"]
    if not isinstance(files, dict):
        raise InvalidInput("archive.json files expected an object")
    verdicts = {**VERDICTS, **{k.upper(): v for k, v in _texts(meta.get("verdicts", {}), "archive.json verdicts").items()}}
    if not set(verdicts.values()) <= set(VERDICTS.values()):
        raise InvalidInput("archive.json verdicts maps to an unknown verdict")
    owners = _texts(meta.get("owners", {}), "archive.json owners")
    if not set(owners.values()) <= set(OWNERS):
        raise InvalidInput(f"archive.json owners must map to {', '.join(OWNERS)}")
    field_maps = meta.get("fields", {})
    if not isinstance(field_maps, dict):
        raise InvalidInput("archive.json fields expected an object")
    problems, content = Problems(), {}

    def member(name: Any, where: str) -> bytes:
        if not isinstance(name, str) or name not in files:
            raise InvalidInput(f"{where} names a member without an entry in files")
        if name not in content:
            data = source.read(name)
            pin = files[name] if isinstance(files[name], dict) else {}
            if (pin.get("bytes"), pin.get("sha256")) != (len(data), source.read_digests[name]):
                raise InvalidInput(f"archive member {name} does not match its declared digest and size")
            content[name] = data
        return content[name]

    if not isinstance(meta["passes"], list) or not meta["passes"]:
        raise InvalidInput("archive.json passes expected a nonempty list")
    passes: list[Pass] = []
    for index, raw in enumerate(meta["passes"]):
        where = f"passes[{index}]"
        _keys(raw, where, ("id", "scope", "members"),
              ("performed_at", "revisions", "predecessor", "limits", "declared", "question"))
        known = [p.id for p in passes]
        if not isinstance(raw["id"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", raw["id"]) or raw["id"] in known:
            raise InvalidInput(f"{where}.id expected a unique short ASCII name")
        if raw["scope"] not in ("full", "sample"):
            raise InvalidInput(f"{where}.scope expected full or sample")
        if raw.get("performed_at") is not None and not is_time(raw["performed_at"]):
            raise InvalidInput(f"{where}.performed_at expected a UTC time")
        previous = raw.get("predecessor")
        if previous != (known[-1] if known else None):
            raise InvalidInput(f"{where}.predecessor must name the pass before it, {known[-1] if known else 'none'}")
        parts = _keys(raw["members"], f"{where}.members", ("claims",), ("findings", "withdrawals", "coverage", "groups"))
        item = Pass(raw["id"], raw.get("performed_at"), raw["scope"], tuple(raw.get("limits", ())),
                    _texts(raw.get("revisions", {}), f"{where}.revisions"), previous, raw.get("declared", {}))
        for name in ("claims", "findings", "withdrawals", "coverage", "groups"):
            if name in parts:
                names = _texts(field_maps.get(name, {}), f"fields.{name}")
                data = member(parts[name], f"{where}.members.{name}")
                getattr(item, name).extend(_rename(rows(parts[name], data, problems), names))
        if "question" in raw:
            for claim in item.claims:
                claim.data.setdefault("question", raw["question"])
        passes.append(item)
    problems.stop()
    unused = sorted(set(files) - set(content))
    if unused:
        raise InvalidInput(f"archive.json lists {unused[0]}, which no pass uses")
    audit = Audit(meta["archive"], FORMAT, _texts(meta.get("namespaces", {}), "archive.json namespaces"), verdicts, owners,
                  passes, content)
    validate(audit)
    return audit


def read_flat(source: Archive, name: str) -> Audit:
    """Adapt the flat ledger. Its own invariants are checked by the preview reader as well. An audit that took nothing back and did not list its pages has only statements and findings."""
    problems = Problems()
    content = {n: source.read(n) for n in ("claims.jsonl", "findings.jsonl", "withdrawn.jsonl", "coverage.csv") if n in ("claims.jsonl", "findings.jsonl") or source.has(n)}
    item = Pass("ledger", None, "full", (), {}, None, {})
    for target, member in (("claims", "claims.jsonl"), ("findings", "findings.jsonl"), ("withdrawals", "withdrawn.jsonl"),
                           ("coverage", "coverage.csv")):
        getattr(item, target).extend(rows(member, content[member], problems) if member in content else ())
    problems.stop()
    audit = Audit(name, "flat-ledger", {}, VERDICTS, {}, [item], content,
                  ["This earlier audit does not say when it was made. It gives no totals either, so KazProof cannot tell whether something is missing from it."])
    validate(audit)
    return audit


def citation(token: Any) -> tuple[str | None, str, int, int] | None:
    """Split `namespace:path:line` or `path:start-end`. URLs keep their scheme in the path."""
    found = CITATION.fullmatch(token) if isinstance(token, str) else None
    if not found:
        return None
    start, end = int(found[2]), int(found[3] or found[2])
    if not 1 <= start <= end:
        return None
    space, path = namespace(found[1])
    return space, path, start, end


def namespace(path: str) -> tuple[str | None, str]:
    head, sep, rest = path.partition(":")
    if sep and rest and not rest.startswith("//") and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{1,99}", head):
        return head, rest
    return None, path


def owner(audit: Audit, value: Any) -> str:
    """An owner without a mapping stays unassigned. Its original name is kept with the record."""
    if isinstance(value, str) and value in audit.owners:
        return audit.owners[value]
    return value if value in OWNERS else "unassigned"


def flag(value: Any) -> bool:
    return value is True or isinstance(value, str) and value.strip().casefold() in ("yes", "true", "1", "sample")


def _index(items: list[Row], problems: Problems, label: str, key: Callable[[Row], Any] = lambda x: x.data.get("id")) -> dict[Any, Row]:
    result: dict[Any, Row] = {}
    for item in items:
        ident = key(item)
        if not isinstance(ident, (str, tuple)) or not ident or isinstance(ident, str) and not ident.strip():
            problems.add(item.where, f"has no {label} ID")
        elif ident in result:
            problems.add(item.where, f"repeats {label} {ident}, first seen at {result[ident].where}")
        else:
            result[ident] = item
    return result


def finding_claim(item: Row) -> Any:
    return item.data.get("claim_id", item.data.get("id"))


def active(item: Pass) -> list[Row]:
    gone = {w.data.get("id") for w in item.withdrawals}
    return [f for f in item.findings if f.data.get("id") not in gone]


def totals(audit: Audit, item: Pass) -> dict[str, Any]:
    live = active(item)
    return {"claims": len(item.claims), "findings": len(item.findings), "withdrawn": len(item.withdrawals),
            "documents": len({(c.data["doc"], c.data["lang"]) for c in item.coverage or item.claims}), "groups": len(item.groups),
            "verdicts": dict(sorted(Counter(str(c.data["verdict"]) for c in item.claims).items())),
            "severity": dict(sorted(Counter(SEVERITIES[str(f.data["severity"]).casefold()] for f in live).items())),
            "owner": dict(sorted(Counter(owner(audit, f.data.get("fix_in", f.data.get("owner"))) for f in live).items()))}


def _claim(item: Row, audit: Audit, problems: Problems) -> None:
    data = item.data
    for name in ("claim", "doc", "lang", "verdict"):
        if not isinstance(data.get(name), str) or not data[name].strip():
            problems.add(item.where, f"needs text in {name}")
            return
    if not is_relative(data["doc"]) and "://" not in data["doc"]:
        problems.add(item.where, "has an unsafe document path")
    if data["verdict"].upper() not in audit.verdicts:
        problems.add(item.where, f"uses the verdict {data['verdict']}, map it under verdicts in archive.json")
    others = data.get("also_at", [])
    first = data.get("line")  # An audit that did not count lines leaves it out. Nobody makes one up for it.
    numbers = [*([] if first is None else [first]), *(others if isinstance(others, list) else [None])]
    if any(type(n) is not int and not (isinstance(n, str) and n.isdecimal() and len(n) < 10) or int(n) < 1 for n in numbers):
        problems.add(item.where, "needs positive line numbers")
    cited = data.get("evidence", [])
    if not isinstance(cited, list) or any(citation(t) is None for t in cited):
        problems.add(item.where, "has invalid evidence, expected PATH:LINE or PATH:START-END")
    files = data.get("evidence_files", [])
    if not isinstance(files, list) or any(not isinstance(f, str) or not f.strip() for f in files):
        problems.add(item.where, "has invalid evidence_files")
    if data.get("question", "behavior") not in ("behavior", "obligation", "publication", "measurement", "translation"):
        problems.add(item.where, "has an unknown question")


NAMES = ("id", "claim_id", "doc", "lang", "english_claim_id", "repo_claim_id", "inherited_from")


def _names(item: Pass, problems: Problems) -> None:
    """Fields used as references must be text before anything looks them up."""
    for row in (*item.claims, *item.findings, *item.withdrawals, *item.coverage, *item.groups):
        for name in NAMES:
            if row.data.get(name) is not None and not isinstance(row.data[name], str):
                problems.add(row.where, f"needs text in {name}")
    for row in item.groups:
        members = row.data.get("members")
        if isinstance(members, list) and not all(isinstance(m, str) for m in members):
            problems.add(row.where, "needs text in members")
    problems.stop()


def validate(audit: Audit) -> None:
    problems = Problems()
    seen: dict[str, tuple[str, str]] = {}
    earlier: set[str] = set()
    for item in audit.passes:
        _names(item, problems)
        claims = _index(item.claims, problems, "claim")
        for row in item.claims:
            _claim(row, audit, problems)
        problems.stop()
        for ident, row in claims.items():
            place = (row.data["doc"], row.data["lang"])
            text = normalize(row.data["claim"])
            if ident in seen and seen[ident][0] != str(place) and seen[ident][1] != text:
                problems.add(row.where, f"reuses claim {ident} for another text in another document")
            seen[ident] = (str(place), text)
            source = row.data.get("inherited_from")
            if source is not None and source not in earlier:
                problems.add(row.where, f"inherits from the unknown pass {source}")
            for link in ("english_claim_id", "repo_claim_id"):
                if link in row.data and (row.data[link] not in claims or row.data[link] == ident):
                    problems.add(row.where, f"{link} points to an absent claim")
        covered = _index(item.coverage, problems, "coverage", lambda x: (x.data.get("doc"), x.data.get("lang")))
        for row in item.coverage:
            if not isinstance(row.data.get("doc"), str) or not isinstance(row.data.get("lang"), str):
                problems.add(row.where, "needs doc and lang")
            if str(row.data.get("status", "")).upper() not in ("CHECKED", "PARTIAL", "NOT_INSPECTED", "INACCESSIBLE"):
                problems.add(row.where, "needs a status of CHECKED, PARTIAL, NOT_INSPECTED or INACCESSIBLE")
        if item.coverage:
            for ident, row in claims.items():
                if (row.data["doc"], row.data["lang"]) not in covered:
                    problems.add(row.where, f"has no coverage row for {row.data['doc']} in {row.data['lang']}")
        findings = _index(item.findings, problems, "finding")
        for ident, row in findings.items():
            if finding_claim(row) not in claims:
                problems.add(row.where, f"finding {ident} points to the absent claim {finding_claim(row)}")
            if str(row.data.get("severity", "")).casefold() not in SEVERITIES:
                problems.add(row.where, f"finding {ident} needs a severity of Critical, High, Medium or Low")
        for ident, row in _index(item.withdrawals, problems, "withdrawal").items():
            if ident not in findings:
                problems.add(row.where, f"withdraws the absent finding {ident}")
            if not str(row.data.get("reason", "")).strip():
                problems.add(row.where, f"withdrawal {ident} needs a reason")
        for ident, row in _index(item.groups, problems, "group").items():
            members = row.data.get("members")
            if not isinstance(members, list) or not members:
                problems.add(row.where, f"group {ident} needs members")
            else:
                for name in members:
                    if name not in findings:
                        problems.add(row.where, f"group {ident} contains the absent finding {name}")
        problems.stop()
        found = totals(audit, item)
        if not isinstance(item.declared, Mapping):
            problems.add(item.id, "declared totals expected an object")
        else:
            for name, value in item.declared.items():
                if name not in found:
                    problems.add(item.id, f"declares the unknown total {name}")
                elif found[name] != value:
                    problems.add(item.id, f"declares {name} {value}, the rows contain {found[name]}")
        earlier.add(item.id)
    problems.stop()


def repeated_text(audit: Audit) -> int:
    """Number of wordings that occur in more than one claim. Each occurrence stays separate."""
    latest: dict[str, tuple[str, str]] = {}
    for item in audit.passes:
        for row in item.claims:
            latest[row.data["id"]] = (row.data["lang"], normalize(row.data["claim"]))
    groups = defaultdict(int)
    for key in latest.values():
        groups[key] += 1
    return sum(count > 1 for count in groups.values())
