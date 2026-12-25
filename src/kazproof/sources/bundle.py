"""Read a local, flat audit export. Never open paths supplied inside records."""
from __future__ import annotations

import csv
from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
from typing import Any

from ..domain.ledger import Ledger, Row, required, strings, unique
from .local import settled

REQUIRED = ("claims.jsonl", "findings.jsonl", "withdrawn.jsonl", "coverage.csv")
OPTIONAL = ("dependencies.json", "evidence.json", "facts.jsonl", "hints.jsonl")


def _object(pairs: list[tuple[str, Any]]) -> Row:
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate JSON key")
    return dict(pairs)


def _invalid_number(_: str) -> None:
    raise ValueError("non-finite JSON number")


def parse(text: str, where: str) -> Row:
    try:
        value = json.loads(text, object_pairs_hook=_object, parse_constant=_invalid_number)
    except (ValueError, RecursionError) as error:
        raise ValueError(f"{where} requires valid JSON") from error
    if not isinstance(value, dict):
        raise ValueError(f"{where} requires an object")
    return value


def _rows(data: str, name: str):
    for number, line in enumerate(data.split("\n"), 1):
        if line.strip():
            yield parse(line, f"{name}:{number}")


def _coverage(data: str):
    reader = csv.DictReader(io.StringIO(data, newline=""), strict=True)
    fields = reader.fieldnames or []
    if not fields or len(fields) != len(set(fields)):
        raise ValueError("missing or duplicate coverage header")
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"malformed coverage row {reader.line_num}")
        yield row


def _edges(data: str, name: str) -> dict[str, list[str]]:
    return {key: strings(values, name) for key, values in parse(data, name).items()}


@dataclass
class Bundle:
    ledger: Ledger
    links: dict[str, list[str]]
    evidence: dict[str, list[str]]
    facts: dict[str, Row]
    hints: list[Row]
    manifest: str


def read_bundle(folder: Path) -> Bundle:
    """Only consume allowlisted inputs. Match digests on those exact bytes."""
    root = settled(folder).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("expected a ledger directory")
    files = {}
    for name in (*REQUIRED, *OPTIONAL, "manifest.json"):
        path = root / name
        if path.is_symlink() or path.resolve().parent != root:
            raise ValueError(f"unsafe ledger member {name}")
        if path.is_file():
            files[name] = path
        elif name in REQUIRED or path.exists():
            raise ValueError(f"missing or invalid ledger member {name}")

    pins = {}
    digests = None
    if "manifest.json" in files:
        meta = parse(files["manifest.json"].read_text(encoding="utf-8-sig"), "manifest.json")
        digests = meta.get("files")
        if not isinstance(digests, dict):
            raise ValueError("manifest requires a files object")
        if any(n in digests and n not in files for n in OPTIONAL):
            raise ValueError("missing optional member recorded in manifest")
        pins = {k: required(meta, k) for k in meta if k.endswith("_sha")}

    def read(name: str, default: str = "") -> str:
        if name not in files:
            return default
        data = files[name].read_bytes()
        if digests is not None and digests.get(name) != hashlib.sha256(data).hexdigest():
            raise ValueError(f"digest mismatch for {name}")
        return data.decode("utf-8-sig")

    ledger = Ledger(
        claims=unique(_rows(read("claims.jsonl"), "claims.jsonl"), "id"),
        findings=unique(_rows(read("findings.jsonl"), "findings.jsonl"), "id"),
        withdrawn=unique(_rows(read("withdrawn.jsonl"), "withdrawn.jsonl"), "id"),
        pages=unique(_coverage(read("coverage.csv")), "doc"),
    )
    ledger.validate()
    collections = (ledger.claims, ledger.findings, ledger.pages)
    for collection in collections:
        for row in collection.values():
            for field in row:
                if field.endswith("_sha") and field not in pins:
                    pins[field] = required(row, field)
    for collection in collections:
        for row in collection.values():
            if any(row.get(k) != v for k, v in pins.items()):
                raise ValueError("mixed or missing pinned revision")
    links = _edges(read("dependencies.json", "{}"), "dependencies.json")
    evidence = _edges(read("evidence.json", "{}"), "evidence.json")
    facts = unique(_rows(read("facts.jsonl"), "facts.jsonl"), "truth_id")
    hints = list(_rows(read("hints.jsonl"), "hints.jsonl"))
    for row in facts.values():
        refs = strings(row.get("occurrences"), "occurrences")
        if any(key not in ledger.claims for key in refs):
            raise ValueError("fact points to an absent claim")
    for hint in hints:
        required(hint, "doc")
        if required(hint, "truth_id") not in facts:
            raise ValueError("hint points to an absent fact")
    if any(i not in ledger.claims for ids in evidence.values() for i in ids):
        raise ValueError("evidence index points to an absent claim")
    return Bundle(ledger, links, evidence, facts, hints,
                  "matched" if digests is not None else "absent")
