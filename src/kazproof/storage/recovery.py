"""Consistent backup of database and content, verified before it is published or activated."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from typing import Any

from .. import __version__
from ..domain.errors import IntegrityError, InvalidInput, KazProofError
from ..domain.wire import canonical, digest_bytes, loads, utc_text
from . import database
from .blobs import BlobStore, write_atomic
from .store import Clock, Store, system_clock

MANIFEST = "backup.json"
FORMAT = "kazproof.backup"


def _new_place(target: Path, prefix: str) -> Path:
    if target.exists():
        raise InvalidInput(f"{target.name} already exists, choose a new directory")
    target.parent.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(dir=target.parent, prefix=prefix))


def _copy_blobs(source: BlobStore, target: BlobStore, wanted: list[str]) -> None:
    for digest in wanted:
        try:
            target.put(source.get(digest))
        except KazProofError as error:
            raise IntegrityError(f"backup is incomplete: {error}") from None


def backup(store: Store, target: Path) -> dict[str, Any]:
    """Write a complete copy or nothing. Unreferenced content is left out."""
    temporary = _new_place(target, ".kazproof-backup-")
    try:
        database.copy(store.db, temporary / database.FILE)
        with database_view(temporary, store.clock) as view:
            copied, view.blobs = view.blobs, store.blobs  # Manifests name further content, and only the original has them yet.
            wanted = sorted(view.referenced_blobs())
            _copy_blobs(store.blobs, copied, wanted)
            view.blobs = copied
            problems = view.problems()
            if problems:
                raise IntegrityError(f"the copy is not sound, nothing was saved: {problems[0]}")
            sequence, head = view.last_event()
        report = {"format": FORMAT, "schema": 1, "project": store.project, "engine": __version__,
                  "created_at": utc_text(store.clock()), "database": digest_bytes((temporary / database.FILE).read_bytes()),
                  "blobs": wanted, "events": sequence, "last_event": head}
        write_atomic(temporary / MANIFEST, canonical(report).encode("utf-8"))
        os.rename(temporary, target)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    return {**report, "blobs": len(wanted)}


def database_view(root: Path, clock: Clock = system_clock) -> Store:
    return Store.open(root, readonly=True, clock=clock)


def _described(source: Path) -> dict[str, Any]:
    """What a saved copy says about itself."""
    try:
        meta = loads((source / MANIFEST).read_text(encoding="utf-8"), MANIFEST)
    except FileNotFoundError as error:
        raise IntegrityError(f"backup is incomplete: {Path(error.filename).name} is missing") from None
    if not isinstance(meta, dict) or meta.get("format") != FORMAT or not isinstance(meta.get("blobs"), list):
        raise IntegrityError("backup manifest is damaged")
    if meta.get("schema") != 1:
        raise InvalidInput("backup uses an unsupported schema")
    return meta


def departures(store: Store, source: Path) -> list[str]:
    """Whether the history still begins with everything that an earlier copy holds. A chain alone cannot tell that its end was cut off or that all of it was made anew."""
    meta = _described(source)
    if meta.get("project") != store.project:
        raise InvalidInput(f"the copy belongs to project {meta.get('project')}")
    saved, events = meta.get("events"), store.last_event()[0]
    if not isinstance(saved, int) or saved > events:
        return [f"the saved copy ends with event {saved}, this history already with event {events}"]
    return [] if store.event_digest(saved) == meta.get("last_event") else [f"event {saved} is another one than in the saved copy"]


def restore(source: Path, target: Path, *, clock: Clock = system_clock) -> Store:
    """Rebuild a workspace at a new place. Nothing appears there unless every check passes."""
    meta = _described(source)
    try:
        data = (source / database.FILE).read_bytes()
    except FileNotFoundError as error:
        raise IntegrityError(f"backup is incomplete: {Path(error.filename).name} is missing") from None
    if digest_bytes(data) != meta.get("database"):
        raise IntegrityError("backup database does not match its manifest")
    temporary = _new_place(target, ".kazproof-restore-")
    try:
        write_atomic(temporary / database.FILE, data)
        write_atomic(temporary / ".gitignore", b"# Local audit state. Never commit it.\n*\n")
        (temporary / "blobs").mkdir()
        _copy_blobs(BlobStore(source / "blobs"), BlobStore(temporary / "blobs"), meta["blobs"])
        try:
            with database_view(temporary, clock) as view:
                problems = view.problems()
                if list(view.last_event()) != [meta.get("events"), meta.get("last_event")]:
                    problems.append("the event history does not end where the manifest says")
        except sqlite3.Error as error:
            raise IntegrityError(f"backup database is damaged: {error}") from None
        if problems:
            raise IntegrityError("backup failed verification: " + problems[0])
        os.rename(temporary, target)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    return Store.open(target, clock=clock)
