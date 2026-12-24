"""Freeze a state into a manifest that names every member by digest, and prove it again later."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from .. import __version__
from ..domain import records as r
from ..domain.errors import IntegrityError, InvalidInput, NotFound, UnsupportedSchema
from ..domain.wire import canonical, digest_bytes, loads
from ..storage.store import Store

FORMAT = "kazproof.baseline"
KINDS = ("source", "snapshot", "claim", "occurrence", "selector", "binding", "evidence", "receipt", "decision", "finding", "cause",
         "remediation", "coverage", "packet", "comparison")


@dataclass(frozen=True)
class Frozen:
    """A decoded manifest."""

    basis: dict[str, Any]
    rules: list[dict[str, Any]]
    members: dict[str, dict[str, Any]]
    engine: str

    def listed(self, store: Store) -> Iterator[tuple[str, str, int, str]]:
        for kind, part in self.members.items():
            lines = store.blobs.get(part["blob"]).decode("ascii").splitlines()
            if len(lines) != part["count"]:
                raise IntegrityError(f"the baseline lists {part['count']} {kind} members but holds {len(lines)}")
            for line in lines:
                ident, rev, checksum = line.split(" ")
                yield ident, kind, int(rev), checksum


def freeze(store: Store, basis: dict[str, Any], rules: list[dict[str, Any]]) -> str:
    """Store the manifest of the current state. The same state always gives the same digest."""
    members = {}
    needed = store.ever_referenced("snapshot") | {ident for ident in basis["snapshots"].values() if ident}
    for name in basis.get("captured", ()):  # Earlier captures explain which texts are old.
        needed |= set(store.recorded("snapshot", source=r.named_id("source", name)))
    for kind in KINDS:
        lines = [f"{i} {v} {d}\n" for i, v, d in store.digests(kind) if kind != "snapshot" or i in needed]
        members[kind] = {"count": len(lines), "blob": store.blobs.put("".join(lines).encode("ascii"))}
    return store.blobs.put(canonical({"format": FORMAT, "schema": 1, "project": store.project, "release": __version__, "basis": basis,
                                      "rules": rules, "members": members}).encode("utf-8"))


def open_manifest(store: Store, blob: str) -> Frozen:
    data = loads(store.blobs.get(blob).decode("utf-8"), "baseline manifest")
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise IntegrityError("the baseline manifest is damaged")
    if data.get("schema") != 1:
        raise UnsupportedSchema(f"baseline manifest schema {data.get('schema')} is not supported")
    if data["project"] != store.project:
        raise InvalidInput(f"the baseline belongs to project {data['project']}")
    return Frozen(data["basis"], data["rules"], data["members"], data["basis"]["engine"])


def differences(store: Store, frozen: Frozen) -> list[str]:
    """Members that are missing or no longer match their digest, and content that is gone."""
    found = []
    try:
        members = list(frozen.listed(store))
    except (NotFound, IntegrityError, ValueError) as error:
        return [f"member list: {error}"]
    needed: dict[str, str] = {}
    for ident, kind, rev, checksum in members:
        row = store.body(ident, rev)
        name = "a record that may not be shown any more" if store.hides(ident, rev) else f"{ident}@{rev}"
        if row is None:
            found.append(f"{name} is missing")
        elif digest_bytes(row[0].encode("utf-8")) != checksum or row[1] != checksum:
            found.append(f"{name} was modified")
        elif kind == "snapshot":
            manifest = r.load(row[0]).manifest
            needed[manifest] = f"{ident} manifest"
            try:
                entries, hidden = loads(store.blobs.get(manifest).decode("utf-8"), "snapshot manifest").get("entries", ()), store.withheld.of(r.load(row[0]).source) if store.withheld else ()
                needed.update({e["blob"]: f"{ident} {'a document that may not be shown any more' if e['path'] in hidden else e['path']}" for e in entries if e.get("blob")})
            except (NotFound, IntegrityError) as error:
                found.append(f"{ident}: {error}")
    for blob, name in needed.items():
        try:
            store.blobs.get(blob)
        except (NotFound, IntegrityError) as error:
            found.append(f"{name}: {error}")
    return sorted(set(found))


def counts(store: Store, frozen: Frozen) -> dict[str, int]:
    """Members by kind. What may not be shown any more is not counted."""
    if store.withheld is None:
        return {k: v["count"] for k, v in frozen.members.items() if v["count"]}
    found: dict[str, int] = {}
    for ident, kind, rev, _ in frozen.listed(store):
        if not store.hides(ident, rev):
            found[kind] = found.get(kind, 0) + 1
    return found


def reopen(store: Store, frozen: Frozen) -> Store:
    """Read the workspace as it was when the baseline was frozen."""
    return store.frozen((i, k, v) for i, k, v, _ in frozen.listed(store))


def count_by(items: Iterable[Any], reason: str) -> list[dict[str, Any]]:
    names = sorted(items)
    return [{"reason": reason, "count": len(names), "examples": names[:5]}] if names else []
