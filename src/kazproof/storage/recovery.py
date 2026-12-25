"""Consistent backup of database and content, verified before it is published or activated."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import sqlite3
import time
from typing import Any

from .. import __version__
from ..domain.errors import Cancelled, Conflict, IntegrityError, InvalidInput, KazProofError, NotFound
from ..domain.wire import canonical, digest_bytes, loads, utc_text
from ..sources.local import settled, straight
from . import database
from .blobs import BlobStore, write_atomic
from .leftover import folder_beside
from .store import Clock, Store, system_clock

MANIFEST = "backup.json"
FORMAT = "kazproof.backup"
ASIDE = "-before-restore-"  # stands in the name of a state that made room for another one, before its number
Stopped = Callable[[], bool]
_MOMENT = re.compile(r"[12][0-9]{3}-[01][0-9]-[0-3][0-9]T[0-2][0-9]:[0-5][0-9]:[0-5][0-9]Z")


def _new_place(target: Path, kind: str) -> Path:
    if target.exists():
        raise InvalidInput(f"{target.name} already exists, choose a new directory")
    target.parent.mkdir(parents=True, exist_ok=True)
    return folder_beside(target.parent, kind)


def _go_on(stopped: Stopped) -> None:
    if stopped():
        raise Cancelled("stopped, so nothing was written")


def _copy_blobs(source: BlobStore, target: BlobStore, wanted: list[str], stopped: Stopped) -> None:
    for digest in wanted:
        _go_on(stopped)
        try:
            target.put(source.get(digest))
        except KazProofError as error:
            raise IntegrityError(f"backup is incomplete: {error}") from None


def size(path: Path) -> int:
    """Bytes of a file, or of everything in a folder. Links are not followed, and what cannot be read counts as nothing."""
    try:
        if path.is_file():
            return path.stat().st_size
        with os.scandir(path) as found:
            return sum(size(Path(x.path)) if x.is_dir(follow_symlinks=False) else x.stat(follow_symlinks=False).st_size for x in found)
    except OSError:
        return 0


def backup(store: Store, target: Path, *, stopped: Stopped = lambda: False) -> dict[str, Any]:
    """Write a complete copy or nothing. Unreferenced content is left out."""
    temporary = _new_place(target, "backup")
    try:
        database.copy(store.db, temporary / database.FILE)
        with database_view(temporary, store.clock) as view:
            copied, view.blobs = view.blobs, store.blobs  # Manifests name further content, and only the original has them yet.
            wanted = sorted(view.referenced_blobs())
            _copy_blobs(store.blobs, copied, wanted, stopped)
            view.blobs = copied
            problems = view.problems()
            if problems:
                raise IntegrityError(f"the copy is not sound, nothing was saved: {problems[0]}")
            sequence, head = view.last_event()
        report = {"format": FORMAT, "schema": 1, "project": store.project, "engine": __version__,
                  "created_at": utc_text(store.clock()), "database": digest_bytes((temporary / database.FILE).read_bytes()),
                  "blobs": wanted, "events": sequence, "last_event": head}
        write_atomic(temporary / MANIFEST, canonical(report).encode("utf-8"))
        written = size(temporary)
        _go_on(stopped)
        os.rename(temporary, target)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise
    return {**report, "blobs": len(wanted), "bytes": written}


def database_view(root: Path, clock: Clock = system_clock) -> Store:
    return Store.open(root, readonly=True, clock=clock)


def _described(source: Path) -> dict[str, Any]:
    """What a saved copy says about itself."""
    for folder in ("", "blobs"):
        straight(settled(source / folder))
    try:
        meta = loads((source / MANIFEST).read_text(encoding="utf-8"), MANIFEST)
    except FileNotFoundError as error:
        raise IntegrityError(f"backup is incomplete: {Path(error.filename).name} is missing") from None
    if not isinstance(meta, dict) or meta.get("format") != FORMAT or not isinstance(meta.get("blobs"), list):
        raise IntegrityError("backup manifest is damaged")
    if meta.get("schema") != 1:
        raise InvalidInput("backup uses an unsupported schema")
    if not (type(meta.get("events")) is int and all(type(meta.get(x)) is str for x in ("project", "last_event", "database", "engine")) and _MOMENT.fullmatch(str(meta.get("created_at")))):
        raise IntegrityError("backup manifest is damaged")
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


def _database(source: Path, meta: dict[str, Any]) -> bytes:
    try:
        data = (source / database.FILE).read_bytes()
    except FileNotFoundError as error:
        raise IntegrityError(f"backup is incomplete: {Path(error.filename).name} is missing") from None
    if digest_bytes(data) != meta.get("database"):
        raise IntegrityError("backup database does not match its manifest")
    return data


def looked_at(source: Path, *, stopped: Stopped = lambda: False) -> dict[str, Any]:
    """What a saved copy says about itself, and everything that is wrong with it. Nothing is written."""
    meta, problems, number = _described(source), [], None
    try:
        _database(source, meta)
        number = condition(source)[1]
    except IntegrityError as error:
        problems.append(str(error))
    if not problems and number is None:
        problems.append("backup database is damaged")
    kept = BlobStore(source / "blobs")
    for digest in meta["blobs"]:
        _go_on(stopped)
        try:
            kept.get(digest)
        except (KazProofError, OSError) as error:
            problems.append(str(error))
    if not problems and number == database.VERSION:  # An older one has to be converted before its records can be read.
        with database_view(source) as view:
            problems += view.problems(content=False)
    return {**{k: meta.get(k) for k in ("project", "created_at", "engine", "events", "last_event")}, "format": number, "blobs": len(meta["blobs"]), "bytes": size(source), "problems": problems}


def condition(root: Path) -> tuple[str, int | None]:
    """Whether the database of a state can be opened by this release, and the number of its format."""
    path = root / database.FILE
    if not path.is_file():
        return "missing", None
    try:
        with database.explaining():
            db = database.connect(path, readonly=True)
            try:
                number = database.version(db)
            finally:
                db.close()
    except IntegrityError:
        return "damaged", None
    except InvalidInput:
        return "another", None
    return "older" if number < database.VERSION else "newer" if number > database.VERSION else "ready", number


def _patient_move(source: Path, target: Path) -> None:
    """Windows moves no folder in which another program has a file open. A look at the state ends at once, a second window does not."""
    for pause in (0.05, 0.1, 0.3, 0.6, 1.0, None):
        try:
            return os.rename(source, target)
        except PermissionError:
            if pause is None:
                raise Conflict("another program is using this workspace. Close it there, or wait until it has ended, and try again") from None
            time.sleep(pause)


def _unused(root: Path) -> None:
    """Other systems than Windows would move a state away from under a program that is at work in it."""
    for path in (root / database.FILE, *sorted((root / "running").glob("*.lock"))):
        try:
            held = database.hold(path, 0) if path.is_file() else None
        except sqlite3.DatabaseError:
            continue  # Nobody can work with a damaged one.
        if held is not None:
            held.close()
        elif path.is_file():
            raise Conflict("another program is using this workspace. Close it there, or wait until it has ended, and try again")


def aside_name(root: Path) -> Path:
    number = 1
    while (place := root.with_name(f"{root.name}{ASIDE}{number}")).exists():
        number += 1
    return place


def exchange(ready: Path, root: Path) -> Path | None:
    """Put a state that is ready in the place of the present one, which is kept beside it under a new name. If that fails, everything is where it was."""
    if not root.exists():
        os.rename(ready, root)
        return None
    _unused(root)
    kept = aside_name(root)
    _patient_move(root, kept)
    try:
        _patient_move(ready, root)
    except BaseException:
        os.rename(kept, root)
        raise
    return kept


def begin_anew(root: Path, project: str, *, actor: str, clock: Clock = system_clock) -> Path | None:
    """An empty workspace in the place of a state that nothing can be done with any more. That one is kept beside it."""
    place = _new_place(aside_name(root), "restore")
    try:
        Store.create(place / "state", project, actor=actor, clock=clock).close()
        return exchange(place / "state", root)
    finally:
        shutil.rmtree(place, ignore_errors=True)


def mend(store: Store, source: Path, *, stopped: Stopped = lambda: False) -> tuple[int, list[str]]:
    """Bring back content that is missing or altered. Its name is the digest of what it holds, so nothing else can come in that way."""
    meta, saved, mended = _described(source), BlobStore(source / "blobs"), 0
    if meta.get("project") != store.project:
        raise InvalidInput(f"the copy belongs to project {meta.get('project')}")
    while True:  # A list of content that came back can name more of it.
        before, left = mended, []
        for digest in sorted(store.referenced_blobs([]) | set(store.blobs)):
            _go_on(stopped)
            try:
                store.blobs.get(digest)
            except (NotFound, IntegrityError):
                try:
                    store.blobs.put(saved.get(digest))
                    mended += 1
                except KazProofError:
                    left.append(digest)
        if mended == before:
            return mended, left


@contextmanager
def _rebuilt(source: Path, beside: Path, clock: Clock, project: str | None, stopped: Stopped) -> Iterator[Path]:
    """A workspace that passed every check, in a folder that is removed unless the block moves it away."""
    meta = _described(source)
    data = _database(source, meta)
    temporary = _new_place(beside, "restore")
    try:
        write_atomic(temporary / database.FILE, data)
        write_atomic(temporary / ".gitignore", b"# Local audit state. Never commit it.\n*\n")
        (temporary / "blobs").mkdir()
        _copy_blobs(BlobStore(source / "blobs"), BlobStore(temporary / "blobs"), meta["blobs"], stopped)
        form = condition(temporary)[0]
        if form == "damaged":
            raise IntegrityError("backup database is damaged")
        if form == "older":
            Store.upgrade(temporary)
        try:
            with database_view(temporary, clock) as view:
                if project is not None and view.project != project:
                    raise Conflict(f"this backup belongs to project {view.project}")
                problems = view.problems()
                if list(view.last_event()) != [meta.get("events"), meta.get("last_event")]:
                    problems.append("the event history does not end where the manifest says")
        except sqlite3.Error as error:
            raise IntegrityError(f"backup database is damaged: {error}") from None
        if problems:
            raise IntegrityError("backup failed verification: " + problems[0])
        _go_on(stopped)
        yield temporary
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


def restore(source: Path, target: Path, *, clock: Clock = system_clock, project: str | None = None, stopped: Stopped = lambda: False) -> Store:
    """Rebuild a workspace at a new place. Nothing appears there unless every check passes."""
    with _rebuilt(source, target, clock, project, stopped) as ready:
        os.rename(ready, target)
    return Store.open(target, clock=clock)


def restore_aside(source: Path, root: Path, *, clock: Clock = system_clock, project: str | None = None, stopped: Stopped = lambda: False) -> Path | None:
    """The same in the place of a state that is there already. It makes room and is kept, see `exchange`."""
    with _rebuilt(source, aside_name(root), clock, project, stopped) as ready:
        return exchange(ready, root)
