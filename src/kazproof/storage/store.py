"""Transactional record store. One writer at a time, readers keep the last committed view."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from typing import Any

from .. import __version__
from ..domain import records as r
from ..domain.errors import Conflict, IntegrityError, InvalidInput, NotFound
from ..domain.wire import canonical, digest, digest_bytes, loads, utc_text
from . import database
from .blobs import BlobStore, Layered, write_atomic

Clock = Callable[[], datetime]
LEASE = timedelta(minutes=10)
ACTIVE = ("running", "staged")


def system_clock() -> datetime:
    return datetime.now(timezone.utc)


def _event_digest(sequence: int, time: str, actor: str, operation: str, reason: str, subjects: int,
                  content: str, previous: str | None) -> str:
    return digest([sequence, time, actor, operation, reason, subjects, content, previous])


@dataclass
class RunHandle:
    """A leased unit of work. The attempt number fences off a worker that lost its lease."""

    store: Store
    id: str
    attempt: int
    cursor: int

    def _update(self, assignments: str, values: tuple[Any, ...]) -> None:
        db = self.store.db
        row = db.execute("SELECT attempt, status FROM run WHERE id=?", (self.id,)).fetchone()
        if row is None or row[0] != self.attempt or row[1] not in ACTIVE:
            raise Conflict(f"{self.id} lost its lease, another worker continued it")
        db.execute(f"UPDATE run SET {assignments} WHERE id=?", (*values, self.id))

    def advance(self, cursor: int, stats: Any = None, *, status: str = "running") -> None:
        """Persist progress. Inside a change it commits or rolls back with the produced records."""
        until = utc_text(self.store.clock() + LEASE)
        with self.store.writing():
            self._update("cursor=?, status=?, lease_until=?, stats=?",
                         (cursor, status, until, canonical({} if stats is None else stats)))
        self.cursor = cursor

    def stage(self, items: Iterable[tuple[int, r.Record]], cursor: int, stats: Any = None) -> None:
        """Persist one batch outside the active view together with the cursor behind it."""
        rows, links = [], []
        for ordinal, record in items:
            body = r.dump(record)
            origin = getattr(record, "origin", None)
            rows.append((self.id, ordinal, record.id, record.rev, record.kind, digest_bytes(body.encode("utf-8")), body,
                         origin.id if origin else None))
            links += [(self.id, record.id, record.rev, role, target, pin) for role, target, pin, _ in r.references(record)]
        with self.store.writing():
            self.advance(cursor, stats)
            self.store.db.executemany("INSERT INTO stage VALUES(?,?,?,?,?,?,?,?)", rows)
            self.store.db.executemany("INSERT INTO stage_reference VALUES(?,?,?,?,?,?)", links)

    def finish(self, status: str, stats: Any = None, diagnostics: Iterable[r.Gap] = ()) -> None:
        if status not in ("completed", "failed", "cancelled"):
            raise InvalidInput("a run finishes as completed, failed or cancelled")
        with self.store.writing():
            self._update("status=?, finished_at=?, lease_until=NULL, owner=NULL, stats=?, diagnostics=?",
                         (status, utc_text(self.store.clock()), canonical({} if stats is None else stats),
                          canonical(list(diagnostics))))


class Change:
    """Records written by one event. Obtain it from Store.change."""

    def __init__(self, store: Store, sequence: int):
        self.store = store
        self.sequence = sequence
        self.open = True
        self.written: list[tuple[str, str]] = []
        self._targets: dict[tuple[str, int | None], str] = {}

    def put(self, record: r.Record) -> r.Record:
        """Append exactly this revision. The next revision number is required."""
        store = self.store
        if not self.open:
            raise InvalidInput("this change already ended, start a new one")
        if record.project != store.project:
            raise InvalidInput(f"{record.ref} belongs to project {record.project}, workspace is {store.project}")
        if type(record) in (r.Run, r.Event):
            raise InvalidInput("runs and events are written by the store itself")
        body = r.dump(record)
        checksum = digest_bytes(body.encode("utf-8"))
        db = store.db
        row = db.execute("SELECT rev FROM head WHERE id=?", (record.id,)).fetchone()
        current = row[0] if row else 0
        if record.rev != current + 1:
            raise Conflict(f"{record.id} is at revision {current}, cannot write revision {record.rev}")
        if not current:
            db.execute("INSERT INTO identity VALUES(?,?,?)", (record.id, record.kind, self.sequence))
        db.execute("INSERT INTO revision(id, rev, event, digest, body) VALUES(?,?,?,?,?)",
                   (record.id, record.rev, self.sequence, checksum, body))
        db.execute("INSERT INTO head VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET rev=excluded.rev",
                   (record.id, record.kind, record.rev))
        for role, target, rev, _ in r.references(record):
            db.execute("INSERT INTO reference VALUES(?,?,?,?,?)", (record.id, record.rev, role, target, rev))
            self._targets.setdefault((target, rev), f"{record.ref} {role}")
        self.written.append((record.ref, checksum))
        return record

    def save(self, record: r.Record, *, again: bool = False) -> r.Record:
        """Append a revision unless the newest one already says the same. `again` records a repeated observation of its own."""
        row = self.store.db.execute(
            "SELECT h.rev, v.body FROM head h JOIN revision v ON v.id=h.id AND v.rev=h.rev WHERE h.id=?",
            (record.id,)).fetchone()
        if row is None:
            return self.put(replace(record, rev=1) if record.rev != 1 else record)
        candidate = replace(record, rev=row[0]) if record.rev != row[0] else record
        if r.dump(candidate) == row[1] and not again:
            return candidate
        return self.put(replace(record, rev=row[0] + 1))

    def adopt(self, run: str, *, keep_local: bool = False) -> dict[str, Any]:
        """Activate staged revisions. Existing history must be a prefix of the staged history."""
        if not self.open:
            raise InvalidInput("this change already ended, start a new one")
        db = self.store.db
        diverged = db.execute(
            "SELECT DISTINCT s.id, coalesce(s.origin, s.id) FROM stage s JOIN revision v ON v.id=s.id AND v.rev=s.rev"
            " WHERE s.run=? AND v.digest<>s.digest ORDER BY s.id", (run,)).fetchall()
        if diverged and not keep_local:
            names = ", ".join(name for _, name in diverged[:10])
            raise Conflict(f"{len(diverged)} records changed in this workspace since the earlier import: {names}."
                           " Review them, or repeat with --keep-local to keep the local history of these records")
        db.execute("CREATE TEMP TABLE IF NOT EXISTS adopted(id TEXT, rev INTEGER, PRIMARY KEY(id, rev)) WITHOUT ROWID")
        db.execute("DELETE FROM adopted")
        kept = [ident for ident, _ in diverged]
        db.execute("INSERT INTO adopted SELECT s.id, s.rev FROM stage s LEFT JOIN head h ON h.id=s.id"
                   " WHERE s.run=?1 AND s.rev > coalesce(h.rev, 0) AND s.id NOT IN (SELECT value FROM json_each(?2))",
                   (run, json.dumps(kept)))
        gap = db.execute("SELECT a.id FROM adopted a LEFT JOIN head h ON h.id=a.id GROUP BY a.id"
                         " HAVING min(a.rev)<>coalesce(max(h.rev), 0)+1 OR max(a.rev)-min(a.rev)+1<>count(*) LIMIT 1").fetchone()
        if gap:
            raise InvalidInput(f"{gap[0]} has a gap in its staged revisions")
        db.execute("INSERT INTO identity SELECT DISTINCT s.id, s.kind, ?2 FROM stage s JOIN adopted a ON a.id=s.id AND a.rev=s.rev"
                   " WHERE s.run=?1 AND NOT EXISTS (SELECT 1 FROM identity i WHERE i.id=s.id)", (run, self.sequence))
        db.execute("INSERT INTO revision(id, rev, event, digest, body) SELECT s.id, s.rev, ?2, s.digest, s.body FROM stage s"
                   " JOIN adopted a ON a.id=s.id AND a.rev=s.rev WHERE s.run=?1 ORDER BY s.ordinal", (run, self.sequence))
        db.execute("INSERT INTO reference SELECT s.id, s.rev, s.role, s.target, s.target_rev FROM stage_reference s"
                   " JOIN adopted a ON a.id=s.id AND a.rev=s.rev WHERE s.run=?", (run,))
        db.execute("INSERT INTO head SELECT s.id, max(s.kind), max(s.rev) FROM stage s JOIN adopted a ON a.id=s.id AND a.rev=s.rev"
                   " WHERE s.run=? GROUP BY s.id ON CONFLICT(id) DO UPDATE SET rev=excluded.rev", (run,))
        broken = db.execute(
            "SELECT f.id, f.rev, f.role, f.target, f.target_rev FROM stage_reference f JOIN adopted a ON a.id=f.id AND a.rev=f.rev"
            " WHERE f.run=?1 AND NOT EXISTS (SELECT 1 FROM revision v WHERE v.id=f.target"
            " AND (f.target_rev IS NULL OR v.rev=f.target_rev)) AND NOT EXISTS (SELECT 1 FROM run WHERE id=f.target) LIMIT 1",
            (run,)).fetchone()
        if broken:
            ident, rev, role, target, pin = broken
            raise InvalidInput(f"{ident}@{rev} {role} points to missing {target}{'' if pin is None else f'@{pin}'}")
        rows = db.execute("SELECT s.id, s.rev, s.digest, s.kind FROM stage s JOIN adopted a ON a.id=s.id AND a.rev=s.rev"
                          " WHERE s.run=?", (run,)).fetchall()
        self.written += [(f"{i}@{v}", d) for i, v, d, _ in rows]
        db.execute("DELETE FROM stage_reference WHERE run=?", (run,))
        db.execute("DELETE FROM stage WHERE run=?", (run,))
        counts: dict[str, int] = {}
        for *_, kind in rows:
            counts[kind] = counts.get(kind, 0) + 1
        return {"written": dict(sorted(counts.items())), "kept_local": [name for _, name in diverged]}

    def check(self) -> None:
        for (target, rev), owner in self._targets.items():
            if target.startswith("run:"):  # Runs live in their own table because their progress changes.
                self.store.run(target)
                continue
            query = "SELECT 1 FROM revision WHERE id=? AND (? IS NULL OR rev=?) LIMIT 1"
            if not self.store.db.execute(query, (target, rev, rev)).fetchone():
                raise InvalidInput(f"{owner} points to missing {target}{'' if rev is None else f'@{rev}'}")


class Store:
    def __init__(self, root: Path, db: sqlite3.Connection, *, readonly: bool, clock: Clock, below: BlobStore | None = None):
        """`below` is the content of the workspace that this one was forked from."""
        self.root = root
        self.db = db
        self.readonly = readonly
        self.clock = clock
        self.below = below
        self.blobs = BlobStore(root / "blobs") if below is None else Layered(root / "blobs", below)
        self._depth = 0
        self._outer = False  # Changes are parts of a longer transaction.
        self._within = False  # A trial is under way.
        row = db.execute("SELECT value FROM meta WHERE key='project'").fetchone()
        if row is None:
            raise IntegrityError("the workspace has no project name, restore a backup")
        self.project: str = row[0]

    # Opening -------------------------------------------------------------------------------

    @classmethod
    def create(cls, root: Path, project: str, *, actor: str, clock: Clock = system_clock) -> Store:
        """Create a workspace beside its final place and move it in one step."""
        if root.exists() and (not root.is_dir() or any(root.iterdir())):
            raise InvalidInput(f"state directory {root.name} is not empty and holds no workspace")
        root.parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(dir=root.parent, prefix=".kazproof-init-"))
        try:
            (temporary / "blobs").mkdir()
            write_atomic(temporary / ".gitignore", b"# Local audit state. Never commit it.\n*\n")
            sqlite3.connect(temporary / database.FILE).close()
            db = database.connect(temporary / database.FILE)
            try:
                database.migrate(db, database.VERSION)
                db.execute("INSERT INTO meta VALUES('project', ?)", (project,))
                store = cls(temporary, db, readonly=False, clock=clock)
                with store.change("init", actor=actor, reason=f"Created by {__version__}"):
                    pass
            finally:
                db.close()
            if root.exists():
                root.rmdir()
            os.rename(temporary, root)
        except BaseException:
            shutil.rmtree(temporary, ignore_errors=True)
            raise
        return cls.open(root, clock=clock)

    @classmethod
    def open(cls, root: Path, *, readonly: bool = False, clock: Clock = system_clock, wait: float = 5.0) -> Store:
        path = root / database.FILE
        if not path.is_file():
            raise InvalidInput("no workspace found, run kazproof init first")
        try:
            db = database.connect(path, readonly=readonly, wait=wait)
        except sqlite3.Error as error:
            raise IntegrityError(f"cannot open the workspace database: {error}") from None
        try:
            found = database.version(db)
            if found > database.VERSION:
                raise InvalidInput(f"workspace format {found} is newer than this release ({database.VERSION})")
            if found < database.VERSION:
                raise InvalidInput(f"workspace format {found} needs kazproof workspace upgrade")
            return cls(root, db, readonly=readonly, clock=clock)
        except BaseException:
            db.close()
            raise

    @classmethod
    def upgrade(cls, root: Path) -> dict[str, Any]:
        """Back up and migrate. A failed step leaves the previous version in place."""
        path = root / database.FILE
        if not path.is_file():
            raise InvalidInput("no workspace found, run kazproof init first")
        db = database.connect(path)
        try:
            found = database.version(db)
            if found > database.VERSION:
                raise InvalidInput(f"workspace format {found} is newer than this release ({database.VERSION})")
            if found == database.VERSION:
                return {"from": found, "to": found, "backup": None}
            folder = root / "backups"
            folder.mkdir(exist_ok=True)
            name = f"before-format-{found + 1}.sqlite3"
            number = 1
            while (folder / name).exists():
                number += 1
                name = f"before-format-{found + 1}-{number}.sqlite3"
            database.copy(db, folder / name)
            database.migrate(db, database.VERSION)
            return {"from": found, "to": database.VERSION, "backup": f"backups/{name}"}
        finally:
            db.close()

    def frozen(self, members: Iterable[tuple[str, str, int]]) -> Store:
        """The same history with other newest revisions, given as ID, kind and revision. Read only."""
        db = database.connect(self.root / database.FILE, readonly=True)
        try:
            db.execute("BEGIN")
            # A temporary table hides the stored one, so every query of this class sees the frozen state.
            db.execute("CREATE TEMP TABLE head(id TEXT PRIMARY KEY, kind TEXT NOT NULL, rev INTEGER NOT NULL) WITHOUT ROWID")
            db.executemany("INSERT INTO temp.head VALUES(?,?,?)", members)
            db.execute("CREATE INDEX temp.frozen_kind ON head(kind, id)")
            db.execute("COMMIT")
            return Store(self.root, db, readonly=True, clock=self.clock, below=self.below)
        except BaseException:
            db.close()
            raise

    def fork(self, root: Path, clock: Clock | None = None) -> Store:
        """A copy to try things out in. It reads the content of this workspace and never writes to it. It is of no use without this one."""
        root.mkdir()
        database.copy(self.db, root / database.FILE)
        db = database.connect(root / database.FILE)
        try:
            return Store(root, db, readonly=False, clock=clock or self.clock, below=self.blobs)
        except BaseException:
            db.close()
            raise

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # Writing -------------------------------------------------------------------------------

    @contextmanager
    def writing(self) -> Iterator[None]:
        """Join the current transaction or open a short one."""
        if self._depth:
            yield
            return
        if self._outer:
            self.db.execute("SAVEPOINT change")
        else:
            self._begin()
        self._depth = 1
        try:
            yield
            self.db.execute("RELEASE change" if self._outer else "COMMIT")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK TO change" if self._outer else "ROLLBACK")
                if self._outer:
                    self.db.execute("RELEASE change")
            raise
        finally:
            self._depth = 0

    @contextmanager
    def together(self) -> Iterator[None]:
        """All changes of a step with several parts are stored at its end, or none if it is refused, fails or is interrupted. Other writers wait until then."""
        if self._depth or self._outer:
            raise InvalidInput("finish the current change before starting a step")
        self._begin()
        self._outer, blobs = True, self.blobs
        self.blobs = staged = blobs.staged()
        try:
            yield
            staged.keep()
            self.db.execute("COMMIT")
        finally:
            self._outer, self.blobs = False, blobs
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")

    def _begin(self) -> None:
        if self.readonly:
            raise InvalidInput("the workspace was opened read-only")
        try:
            self.db.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            if "locked" in str(error) or "busy" in str(error):
                raise Conflict("another process is writing to this workspace, try again") from None
            raise

    @contextmanager
    def preview(self) -> Iterator[None]:
        """Changes and content inside the block are visible to it and never stored. Other writers wait until it ends."""
        if self._depth or self._within:
            raise InvalidInput("finish the current change before starting a preview")
        if self._outer:  # A trial within a step, which goes on afterwards.
            self.db.execute("SAVEPOINT trial")
        else:
            self._begin()
        outer, blobs = self._outer, self.blobs
        self._outer = self._within = True
        self.blobs = blobs.staged()
        try:
            yield
        finally:
            self._outer, self._within, self.blobs = outer, False, blobs
            if self.db.in_transaction:
                self.db.execute("ROLLBACK TO trial" if outer else "ROLLBACK")
                if outer:
                    self.db.execute("RELEASE trial")

    @contextmanager
    def change(self, operation: str, *, actor: str, reason: str = "", run: RunHandle | None = None) -> Iterator[Change]:
        """All records of the block become visible together, described by one event."""
        if self._depth:
            raise InvalidInput("finish the current change before starting another")
        if not actor.strip():
            raise InvalidInput("name the actor responsible for this change")
        with self.writing():
            row = self.db.execute("SELECT seq, digest FROM event ORDER BY seq DESC LIMIT 1").fetchone()
            sequence, previous = (row[0] + 1, row[1]) if row else (1, None)
            change = Change(self, sequence)
            try:
                yield change
            finally:
                change.open = False
            change.check()
            if not change.written and sequence > 1:
                return
            self.db.execute("INSERT INTO lookup " + database.lookup_rows(event=True), (sequence,))
            time = utc_text(self.clock())
            content = digest(sorted(change.written))
            values = (sequence, time, actor, operation, reason, len(change.written), content, previous)
            self.db.execute("INSERT INTO event VALUES(?,?,?,?,?,?,?,?,?)", (*values, _event_digest(*values)))

    # Reading -------------------------------------------------------------------------------

    def _decode(self, body: str, checksum: str, ref: str) -> r.Record:
        if digest_bytes(body.encode("utf-8")) != checksum:
            raise IntegrityError(f"{ref} was altered after it was written")
        return r.load(body, ref)

    def find(self, ref: str) -> r.Record | None:
        ident, rev = r.split_ref(ref)
        if rev is None:
            row = self.db.execute("SELECT v.body, v.digest FROM head h JOIN revision v ON v.id=h.id AND v.rev=h.rev"
                                  " WHERE h.id=?", (ident,)).fetchone()
        else:
            row = self.db.execute("SELECT body, digest FROM revision WHERE id=? AND rev=?", (ident, rev)).fetchone()
        return self._decode(row[0], row[1], ref) if row else None

    def get(self, ref: str) -> r.Record:
        record = self.find(ref)
        if record is None:
            raise NotFound(f"{ref} does not exist in this workspace")
        return record

    def history(self, ident: str) -> list[r.Record]:
        rows = self.db.execute("SELECT v.body, v.digest, v.rev FROM revision v JOIN head h ON h.id=v.id"
                               " WHERE v.id=? AND v.rev<=h.rev ORDER BY v.rev", (ident,)).fetchall()
        return [self._decode(body, checksum, f"{ident}@{rev}") for body, checksum, rev in rows]

    def heads(self, kind: str) -> Iterator[Any]:
        """Newest revision of every record of a kind, ordered by ID."""
        rows = self.db.execute("SELECT v.body, v.digest, v.id, v.rev FROM head h JOIN revision v ON v.id=h.id AND v.rev=h.rev"
                               " WHERE h.kind=? ORDER BY h.id", (kind,))
        for body, checksum, ident, rev in rows:
            yield self._decode(body, checksum, f"{ident}@{rev}")

    def ids(self, kind: str) -> list[str]:
        return [row[0] for row in self.db.execute("SELECT id FROM head WHERE kind=? ORDER BY id", (kind,))]

    def kinds(self) -> list[str]:
        return [row[0] for row in self.db.execute("SELECT DISTINCT kind FROM head ORDER BY kind")]

    def recorded(self, kind: str, *, source: str | None = None) -> list[str]:
        """IDs in the order their newest revisions were written, oldest first. Times alone could tie."""
        return [row[0] for row in self.db.execute(
            "SELECT h.id FROM head h JOIN revision v ON v.id=h.id AND v.rev=h.rev WHERE h.kind=?1 AND (?2 IS NULL OR EXISTS"
            " (SELECT 1 FROM reference f WHERE f.id=h.id AND f.rev=h.rev AND f.role='source' AND f.target=?2)) ORDER BY v.event, v.rowid",
            (kind, source))]

    def captures(self, source: str) -> list[tuple[str, int]]:
        """Every state of a source with the number of the event that first saw it, oldest first. The numbers order the captures of all sources.

        A state that was only seen once more adds nothing. One that came back after another does.
        """
        rows = [tuple(row) for row in self.db.execute(
            "SELECT v.id, v.event FROM head h JOIN revision v ON v.id=h.id AND v.rev<=h.rev WHERE h.kind='snapshot' AND EXISTS"
            " (SELECT 1 FROM reference f WHERE f.id=h.id AND f.rev=h.rev AND f.role='source' AND f.target=?1) ORDER BY v.event, v.rowid", (source,))]
        return [x for n, x in enumerate(rows) if not n or rows[n - 1][0] != x[0]]

    def last_change(self, kinds: Iterable[str], *, ignoring: Iterable[str] = ()) -> int:
        """Number of the newest event that wrote one of these kinds. Some operations can be left out."""
        return self.db.execute(
            "SELECT coalesce(max(e.seq), 0) FROM event e WHERE e.operation NOT IN (SELECT value FROM json_each(?2)) AND EXISTS"
            " (SELECT 1 FROM revision v JOIN identity i ON i.id=v.id WHERE v.event=e.seq AND i.kind IN (SELECT value FROM json_each(?1)))",
            (json.dumps(list(kinds)), json.dumps(list(ignoring)))).fetchone()[0]

    def changed_since(self, event: int, kinds: Iterable[str], *, ignoring: Iterable[str] = ()) -> list[str]:
        return [row[0] for row in self.db.execute(
            "SELECT DISTINCT v.id FROM event e JOIN revision v ON v.event=e.seq JOIN identity i ON i.id=v.id WHERE e.seq>?1"
            " AND i.kind IN (SELECT value FROM json_each(?2)) AND e.operation NOT IN (SELECT value FROM json_each(?3)) ORDER BY v.id",
            (event, json.dumps(list(kinds)), json.dumps(list(ignoring))))]

    def written(self, ref: str) -> tuple[str, str]:
        """Actor and time of the event that wrote a revision."""
        ident, rev = r.split_ref(ref)
        return self.db.execute("SELECT e.actor, e.time FROM revision v JOIN event e ON e.seq=v.event WHERE v.id=? AND v.rev=?", (ident, rev or 1)).fetchone()

    def order(self, ref: str) -> int:
        """Number of the event that wrote a revision. Everything in one event happened at once."""
        ident, rev = r.split_ref(ref)
        return self.db.execute("SELECT event FROM revision WHERE id=? AND rev=?", (ident, rev or 1)).fetchone()[0]

    def author(self, ref: str) -> str:
        return self.written(ref)[0]

    def digests(self, kind: str) -> list[tuple[str, int, str]]:
        """ID, newest revision and digest of every record of a kind."""
        return self.db.execute("SELECT v.id, v.rev, v.digest FROM head h JOIN revision v ON v.id=h.id AND v.rev=h.rev"
                               " WHERE h.kind=? ORDER BY v.id", (kind,)).fetchall()

    def ever_referenced(self, role: str) -> set[str]:
        """Targets that the visible history names in this role, including earlier revisions."""
        return {row[0] for row in self.db.execute(
            "SELECT DISTINCT f.target FROM reference f JOIN head h ON h.id=f.id AND f.rev<=h.rev WHERE f.role=?", (role,))}

    def body(self, ident: str, rev: int) -> tuple[str, str] | None:
        """Stored text and digest without interpretation."""
        return self.db.execute("SELECT body, digest FROM revision WHERE id=? AND rev=?", (ident, rev)).fetchone()

    def bodies(self, kind: str) -> Iterator[str]:
        """Every revision of a kind as stored, in the order it was written."""
        for (body,) in self.db.execute("SELECT v.body FROM revision v JOIN identity i ON i.id=v.id WHERE i.kind=? ORDER BY v.rowid", (kind,)):
            yield body

    def count(self, kind: str) -> int:
        return self.db.execute("SELECT count(*) FROM head WHERE kind=?", (kind,)).fetchone()[0]

    def referrers(self, ident: str, *, kind: str | None = None, role: str | None = None) -> list[Any]:
        """Newest revisions that point to an identity."""
        rows = self.db.execute(
            "SELECT DISTINCT v.body, v.digest, v.id, v.rev FROM reference f JOIN head h ON h.id=f.id AND h.rev=f.rev"
            " JOIN revision v ON v.id=f.id AND v.rev=f.rev WHERE f.target=?1 AND (?2 IS NULL OR h.kind=?2)"
            " AND (?3 IS NULL OR f.role=?3) ORDER BY v.id", (ident, kind, role)).fetchall()
        return [self._decode(body, checksum, f"{i}@{rev}") for body, checksum, i, rev in rows]

    def placed(self, source: str, *without: str) -> list[r.Occurrence]:
        """Current statements of a source that were not recorded by these methods."""
        rows = self.db.execute(
            "SELECT DISTINCT v.body, v.digest, v.id, v.rev FROM reference f JOIN head h ON h.id=f.id AND h.rev=f.rev"
            " JOIN revision v ON v.id=f.id AND v.rev=f.rev WHERE f.target=? AND h.kind='occurrence' AND f.role='source'"
            " AND ifnull(json_extract(v.body, '$.state'), '')<>'removed'"
            f" AND ifnull(json_extract(v.body, '$.method'), '') NOT IN ({','.join('?' * len(without))}) ORDER BY v.id", (source, *without)).fetchall()
        return [self._decode(body, checksum, f"{i}@{rev}") for body, checksum, i, rev in rows]

    def lookup(self, name: str, value: str, *, kind: str | None = None) -> list[str]:
        """IDs whose newest revision has this value in an indexed field."""
        return [row[0] for row in self.db.execute(
            "SELECT DISTINCT l.id FROM lookup l JOIN head h ON h.id=l.id AND h.rev=l.rev"
            " WHERE l.field=?1 AND l.value=?2 AND (?3 IS NULL OR h.kind=?3) ORDER BY l.id", (name, value, kind))]

    def due(self, moment: str) -> list[str]:
        """Decisions whose evidence can change its answer at or before this instant."""
        return [row[0] for row in self.db.execute(
            "SELECT l.id FROM lookup l JOIN head h ON h.id=l.id AND h.rev=l.rev WHERE l.field='due' AND l.value<=? ORDER BY l.id", (moment,))]

    def events(self) -> Iterator[r.Event]:
        for seq, time, actor, operation, reason, subjects, content, previous, _ in self.db.execute(
                "SELECT * FROM event ORDER BY seq"):
            yield r.Event(id=f"event:{seq}", rev=1, project=self.project, sequence=seq, operation=operation, actor=actor,
                          time=time, content=content, subjects=subjects, reason=reason, previous=previous)

    def last_event(self) -> tuple[int, str]:
        return self.db.execute("SELECT seq, digest FROM event ORDER BY seq DESC LIMIT 1").fetchone()

    # Runs ----------------------------------------------------------------------------------

    def start_run(self, operation: str, input_digest: str, *, owner: str, predecessor: str | None = None) -> RunHandle:
        """Resume an interrupted run for the same input, otherwise start a linked new one."""
        now = utc_text(self.clock())
        until = utc_text(self.clock() + LEASE)
        with self.writing():
            for ident, found, attempt, cursor, holder, lease in self.db.execute(
                    "SELECT id, input_digest, attempt, cursor, owner, lease_until FROM run"
                    " WHERE operation=? AND status IN ('running','staged') ORDER BY number", (operation,)).fetchall():
                if lease and lease > now and holder != owner:
                    raise Conflict(f"{operation} is already running for {holder} until {lease}")
                if found == input_digest:
                    self.db.execute("UPDATE run SET attempt=attempt+1, owner=?, lease_until=? WHERE id=?",
                                    (owner, until, ident))
                    return RunHandle(self, ident, attempt + 1, cursor)
                self.db.execute("DELETE FROM stage_reference WHERE run=?", (ident,))
                self.db.execute("DELETE FROM stage WHERE run=?", (ident,))
                self.db.execute("UPDATE run SET status='abandoned', finished_at=?, owner=NULL, lease_until=NULL WHERE id=?",
                                (now, ident))
                predecessor = predecessor or ident
            number = self.db.execute("SELECT count(*) FROM run").fetchone()[0] + 1
            ident = r.make_id("run", operation, input_digest, number)
            self.db.execute("INSERT INTO run VALUES(?,?,?,?,'running',1,0,?,?,?,?,NULL,'{}','[]',?)",
                            (ident, operation, input_digest, __version__, predecessor, owner, until, now, number))
        return RunHandle(self, ident, 1, 0)

    def run(self, ident: str) -> r.Run:
        row = self.db.execute("SELECT operation, input_digest, engine, status, attempt, cursor, predecessor, started_at,"
                              " finished_at, stats, diagnostics FROM run WHERE id=?", (ident,)).fetchone()
        if row is None:
            raise NotFound(f"{ident} does not exist in this workspace")
        operation, source, engine, status, attempt, cursor, predecessor, started, finished, stats, diagnostics = row
        return r.Run(id=ident, rev=1, project=self.project, operation=operation, input_digest=source, engine=engine,
                     status=status, started_at=started, attempt=attempt, cursor=cursor, finished_at=finished,
                     predecessor=predecessor, stats=loads(stats),
                     diagnostics=tuple(r.Gap(**d) for d in json.loads(diagnostics)))

    def adopt_runs(self, items: Iterable[r.Run]) -> None:
        """Keep the finished runs of an imported workspace, because its records name them."""
        with self.writing():
            known = {x.id for x in self.runs()}
            number = len(known)
            for item in items:
                if item.status in ACTIVE:
                    raise InvalidInput(f"{item.id} was not finished")
                if item.id not in known:
                    number += 1
                    self.db.execute("INSERT INTO run VALUES(?,?,?,?,?,?,?,?,NULL,NULL,?,?,?,?,?)", (
                        item.id, item.operation, item.input_digest, item.engine, item.status, item.attempt, item.cursor, item.predecessor,
                        item.started_at, item.finished_at, canonical(item.stats), canonical(list(item.diagnostics)), number))

    def completed_run(self, operation: str, input_digest: str) -> r.Run | None:
        row = self.db.execute("SELECT id FROM run WHERE operation=? AND input_digest=? AND status='completed'"
                              " ORDER BY number DESC LIMIT 1", (operation, input_digest)).fetchone()
        return self.run(row[0]) if row else None

    def runs(self, operation: str | None = None) -> list[r.Run]:
        rows = self.db.execute("SELECT id FROM run WHERE ?1 IS NULL OR operation=?1 ORDER BY number", (operation,))
        return [self.run(row[0]) for row in rows.fetchall()]

    # Integrity -----------------------------------------------------------------------------

    def _derived(self) -> tuple[dict[str, tuple[str, int]], set[tuple[Any, ...]], list[str]]:
        heads: dict[str, tuple[str, int]] = {}
        links: set[tuple[Any, ...]] = set()
        damaged = []
        for ident, rev, checksum, body, kind in self.db.execute(
                "SELECT v.id, v.rev, v.digest, v.body, i.kind FROM revision v JOIN identity i ON i.id=v.id ORDER BY v.id, v.rev"):
            try:
                record = self._decode(body, checksum, f"{ident}@{rev}")
            except (IntegrityError, InvalidInput) as error:
                damaged.append(str(error))
                heads[ident] = (kind, rev)
                continue
            if (record.id, record.rev, record.kind) != (ident, rev, kind):
                damaged.append(f"{ident}@{rev} is stored under the wrong identity")
            if rev != heads.get(ident, (kind, 0))[1] + 1:
                damaged.append(f"{ident} has a gap before revision {rev}")
            heads[ident] = (kind, rev)
            links.update((ident, rev, role, target, pin) for role, target, pin, _ in r.references(record))
        return heads, links, damaged

    def problems(self, *, content: bool = True) -> list[str]:
        """Every detected inconsistency. An empty list means the workspace is sound."""
        found = [f"database {row[0]}" for row in self.db.execute("PRAGMA integrity_check") if row[0] != "ok"]
        found += [f"broken reference in {row[0]}" for row in self.db.execute("PRAGMA foreign_key_check")]
        heads, links, damaged = self._derived()
        found += damaged
        if heads != {i: (k, v) for i, k, v in self.db.execute("SELECT id, kind, rev FROM head")}:
            found.append("the head index differs from history, run rebuild")
        if links != set(self.db.execute("SELECT id, rev, role, target, target_rev FROM reference")):
            found.append("the reference index differs from history, run rebuild")
        columns = "SELECT id, rev, field, value FROM"
        derived = f"{columns} ({database.lookup_rows(event=False)})"
        if (self.db.execute(f"SELECT 1 FROM ({derived} EXCEPT {columns} lookup) LIMIT 1").fetchone()
                or self.db.execute(f"SELECT 1 FROM ({columns} lookup EXCEPT {derived}) LIMIT 1").fetchone()
                or self.db.execute("SELECT count(*) FROM lookup").fetchone() != self.db.execute(f"SELECT count(*) FROM ({derived})").fetchone()):
            found.append("the lookup index differs from history, run rebuild")
        runs = {row[0] for row in self.db.execute("SELECT id FROM run")}
        for ident, rev, role, target, pin in sorted(links, key=str):
            if target in runs:
                continue
            if target not in heads or pin is not None and pin > heads[target][1]:
                found.append(f"{ident}@{rev} {role} points to missing {target}")
        previous = None
        for seq, (number, time, actor, operation, reason, subjects, body, prior, checksum) in enumerate(
                self.db.execute("SELECT * FROM event ORDER BY seq").fetchall(), 1):
            written = [(f"{i}@{v}", d) for i, v, d in self.db.execute(
                "SELECT id, rev, digest FROM revision WHERE event=?", (number,))]
            if (number != seq or prior != previous or subjects != len(written) or body != digest(sorted(written))
                    or checksum != _event_digest(number, time, actor, operation, reason, subjects, body, prior)):
                found.append(f"event {number} does not match its content or predecessor")
            previous = checksum
        if content:
            found += [f"missing content {d}" for d in sorted(self.referenced_blobs()) if not self.blobs.has(d)]
            found += self.blobs.problems()
        return found

    def rebuild(self) -> None:
        """Recreate derived tables from the durable history."""
        with self.writing():
            heads, links, damaged = self._derived()
            if damaged:
                raise IntegrityError("history is damaged, restore a backup: " + damaged[0])
            self.db.execute("DELETE FROM head")
            self.db.execute("DELETE FROM reference")
            self.db.execute("DELETE FROM lookup")
            self.db.execute("INSERT INTO lookup " + database.lookup_rows(event=False))
            self.db.executemany("INSERT INTO head VALUES(?,?,?)", [(i, k, v) for i, (k, v) in sorted(heads.items())])
            self.db.executemany("INSERT INTO reference VALUES(?,?,?,?,?)", sorted(links, key=str))

    def referenced_blobs(self) -> set[str]:
        """Content that history needs, including the members listed in snapshot and baseline manifests."""
        needed: set[str] = set()
        for (body,) in self.db.execute("SELECT body FROM revision"):
            needed.update(r.blobs(r.load(body)))
        for (body,) in self.db.execute("SELECT v.body FROM revision v JOIN identity i ON i.id=v.id WHERE i.kind='snapshot'"):
            manifest = r.load(body).manifest
            if self.blobs.has(manifest):
                members = loads(self.blobs.get(manifest).decode("utf-8"), "snapshot manifest")
                needed.update(e[k] for e in members.get("entries", ()) for k in ("blob", "transcript") if e.get(k))
        for (body,) in self.db.execute("SELECT v.body FROM revision v JOIN identity i ON i.id=v.id WHERE i.kind='baseline'"):
            manifest = r.load(body).manifest
            if self.blobs.has(manifest):
                needed.update(m["blob"] for m in loads(self.blobs.get(manifest).decode("utf-8"), "baseline manifest")["members"].values())
        return needed
