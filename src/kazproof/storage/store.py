"""Transactional record store. One writer at a time, readers keep the last committed view."""
from __future__ import annotations

from collections.abc import Callable, Container, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
import shutil
import sqlite3
from typing import Any

from .. import __version__
from ..domain import records as r
from ..domain.errors import Conflict, IntegrityError, InvalidInput, NotFound
from ..domain.people import person
from ..domain.wire import canonical, digest, digest_bytes, loads, utc_text
from ..sources.manifest import Manifest
from . import database, leftover, withheld
from .blobs import BlobStore, Layered, write_atomic

Clock = Callable[[], datetime]
LEASE = timedelta(minutes=10)
LISTENERS: list[Callable[[str], None]] = []  # Hear the reason of every change after it was stored.
ACTIVE = ("running", "staged")
NUMBERS = "stored_from_to"  # where a run keeps the newest event before it and the last one of its time, beside its results


def system_clock() -> datetime:
    return datetime.now(timezone.utc)


def _having(fields: Mapping[str, str | tuple[str, ...]]) -> tuple[str, list[str]]:
    """Conditions on fields of a record as it is stored. Every field is written, also one with its usual value."""
    values = [(name, (v,) if isinstance(v, str) else v) for name, v in fields.items()]
    if bad := [name for name, _ in values if not name.isidentifier()]:
        raise ValueError(f"{bad[0]} is no field")
    return "".join(f" AND json_extract(v.body, '$.{name}') IN ({', '.join('?' * len(found))})" for name, found in values), [x for _, found in values for x in found]


def _members(kind: str, manifest: bytes) -> set[str]:
    """Content that the list of a capture or of a frozen state names."""
    listed = loads(manifest.decode("utf-8"), f"{kind} manifest")
    if kind == "baseline":
        return {m["blob"] for m in listed["members"].values()}
    return {e[k] for e in listed.get("entries", ()) for k in ("blob", "transcript") if e.get(k)}


@lru_cache(maxsize=8)  # One page asks for the newest captures many times, and a large one takes a tenth of a second. The bytes themselves are read and proven each time.
def _manifest(data: bytes) -> Manifest:
    return Manifest.decode(data)


def _event_digest(sequence: int, time: str, actor: str, operation: str, reason: str, subjects: int,
                  content: str, previous: str | None) -> str:
    return digest([sequence, time, actor, operation, reason, subjects, content, previous])


def diverged(names: list[str]) -> Conflict:
    """An import would write over what was decided here."""
    return Conflict(f"{len(names)} records changed in this workspace since the earlier import: {', '.join(names[:10])}. Review them, or repeat with --keep-local to keep the local history of these records")


@dataclass
class RunHandle:
    """A leased unit of work. The attempt number fences off a worker that lost its lease."""

    store: Store
    id: str
    attempt: int
    cursor: int
    operation: str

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
                         (cursor, status, until, self._with_numbers(stats)))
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
        inside = self.store.changing  # The event of a change that is still open comes next.
        with self.store.writing():
            self._update("status=?, finished_at=?, lease_until=NULL, owner=NULL, stats=?, diagnostics=?",
                         (status, utc_text(self.store.clock()), self._with_numbers(stats, last=self.store.last_event()[0] + inside),
                          canonical(list(diagnostics))))
        if inside:
            self.store._ended.append(self.id)
        self.store.let_go(self.operation)

    def _with_numbers(self, stats: Any, last: int | None = None) -> str:
        """The results, and beside them which events belong to the time of this run. Times have only whole seconds."""
        stats, first = {} if stats is None else stats, self.store.numbers(self.id)[0]
        if first is None or not isinstance(stats, Mapping):
            return canonical(stats)
        return canonical({**stats, NUMBERS: [first, last]})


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
        record = self._following(record)
        body = r.dump(record)
        checksum = digest_bytes(body.encode("utf-8"))
        db = store.db
        row = db.execute("SELECT rev FROM main.head WHERE id=?", (record.id,)).fetchone()
        current = row[0] if row else 0
        if record.rev <= current and store.hides(record.id, current):
            store.renumbered[record.id, record.rev] = current + 1  # Whoever wrote it could not see that there were earlier ones.
            record = replace(record, rev=current + 1)
            body = r.dump(record)
            checksum = digest_bytes(body.encode("utf-8"))
        if record.rev != current + 1:
            raise Conflict(f"{record.id} is at revision {current}, cannot write revision {record.rev}")
        if not current:
            db.execute("INSERT INTO identity VALUES(?,?,?)", (record.id, record.kind, self.sequence))
        db.execute("INSERT INTO main.revision(id, rev, event, digest, body) VALUES(?,?,?,?,?)",
                   (record.id, record.rev, self.sequence, checksum, body))
        db.execute("INSERT INTO main.head VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET rev=excluded.rev",
                   (record.id, record.kind, record.rev))
        for role, target, rev, _ in r.references(record):
            db.execute("INSERT INTO main.reference VALUES(?,?,?,?,?)", (record.id, record.rev, role, target, rev))
            self._targets.setdefault((target, rev), f"{record.ref} {role}")
        self.written.append((record.ref, checksum))
        return record

    def save(self, record: r.Record, *, again: bool = False) -> r.Record:
        """Append a revision unless the newest one already says the same. `again` records a repeated observation of its own."""
        record = self._following(record)
        row = self.store.db.execute(
            "SELECT h.rev, v.body FROM head h JOIN revision v ON v.id=h.id AND v.rev=h.rev WHERE h.id=?",
            (record.id,)).fetchone()
        if row is None:
            return self._again(record) or self.put(replace(record, rev=1) if record.rev != 1 else record)
        candidate = replace(record, rev=row[0]) if record.rev != row[0] else record
        if self.store.withheld:
            candidate = self._kept(candidate, row[1])
        if r.dump(candidate) == row[1] and not again:
            return candidate
        return self.put(replace(candidate, rev=row[0] + 1))

    def _again(self, record: r.Record) -> r.Record | None:
        """The same words about a hidden document that somebody wrote before, for example in a file with claims. They are not stored again and again."""
        if self.store.withheld is None or record.kind not in withheld.STATED:
            return None
        row = self.store.db.execute("SELECT v.rev, v.body FROM temp.withheld w JOIN main.head h ON h.id=w.id AND h.rev=w.rev JOIN main.revision v ON v.id=h.id AND v.rev=h.rev"
                                    " WHERE w.id=?", (record.id,)).fetchone()
        if row is None or r.dump(candidate := replace(record, rev=row[0])) != row[1]:
            return None
        self.store.db.execute("DELETE FROM temp.withheld WHERE id=? AND rev=?", (record.id, row[0]))
        self.store.renumbered[record.id, 1] = candidate.rev
        return candidate

    def _following(self, record: r.Record) -> r.Record:
        """With the numbers that hidden records really got, because whoever wrote this counted them from 1."""
        fields: dict[str, Any] = {}
        for role, target, rev, _ in r.references(record) if self.store.renumbered else ():
            if rev is not None and (number := self.store.renumbered.get((target, rev), rev)) != rev:
                value, old, new = fields.get(role, getattr(record, role)), f"{target}@{rev}", f"{target}@{number}"
                fields[role] = tuple(new if x == old else x for x in value) if isinstance(value, tuple) else new
        return replace(record, **fields) if fields else record

    def _kept(self, record: r.Record, body: str) -> r.Record:
        """Whoever wrote this revision could not see that it names a hidden record. The name stays, so that nothing is lost."""
        old = r.load(body)
        lost = {k for k, v in self.store.loose(old).items() if getattr(record, k) == v}
        if "cause" not in lost:
            lost.discard("status")  # Somebody found another cause for it.
        return replace(record, **{k: getattr(old, k) for k in lost}) if lost else record

    def adopt(self, run: str, *, keep_local: bool = False) -> dict[str, Any]:
        """Activate staged revisions. Existing history must be a prefix of the staged history."""
        if not self.open:
            raise InvalidInput("this change already ended, start a new one")
        db = self.store.db
        apart = db.execute(
            "SELECT DISTINCT s.id, coalesce(s.origin, s.id) FROM stage s JOIN main.revision v ON v.id=s.id AND v.rev=s.rev"
            " WHERE s.run=? AND v.digest<>s.digest ORDER BY s.id", (run,)).fetchall()
        if apart and not keep_local:
            raise diverged([name for _, name in apart])
        db.execute("CREATE TEMP TABLE IF NOT EXISTS adopted(id TEXT, rev INTEGER, PRIMARY KEY(id, rev)) WITHOUT ROWID")
        db.execute("DELETE FROM adopted")
        kept = [ident for ident, _ in apart]
        db.execute("INSERT INTO adopted SELECT s.id, s.rev FROM stage s LEFT JOIN main.head h ON h.id=s.id"
                   " WHERE s.run=?1 AND s.rev > coalesce(h.rev, 0) AND s.id NOT IN (SELECT value FROM json_each(?2))",
                   (run, json.dumps(kept)))
        gap = db.execute("SELECT a.id FROM adopted a LEFT JOIN main.head h ON h.id=a.id GROUP BY a.id"
                         " HAVING min(a.rev)<>coalesce(max(h.rev), 0)+1 OR max(a.rev)-min(a.rev)+1<>count(*) LIMIT 1").fetchone()
        if gap:
            raise InvalidInput(f"{gap[0]} has a gap in its staged revisions")
        db.execute("INSERT INTO identity SELECT DISTINCT s.id, s.kind, ?2 FROM stage s JOIN adopted a ON a.id=s.id AND a.rev=s.rev"
                   " WHERE s.run=?1 AND NOT EXISTS (SELECT 1 FROM identity i WHERE i.id=s.id)", (run, self.sequence))
        db.execute("INSERT INTO main.revision(id, rev, event, digest, body) SELECT s.id, s.rev, ?2, s.digest, s.body FROM stage s"
                   " JOIN adopted a ON a.id=s.id AND a.rev=s.rev WHERE s.run=?1 ORDER BY s.ordinal", (run, self.sequence))
        db.execute("INSERT INTO main.reference SELECT s.id, s.rev, s.role, s.target, s.target_rev FROM stage_reference s"
                   " JOIN adopted a ON a.id=s.id AND a.rev=s.rev WHERE s.run=?", (run,))
        db.execute("INSERT INTO main.head SELECT s.id, max(s.kind), max(s.rev) FROM stage s JOIN adopted a ON a.id=s.id AND a.rev=s.rev"
                   " WHERE s.run=? GROUP BY s.id ON CONFLICT(id) DO UPDATE SET rev=excluded.rev", (run,))
        broken = db.execute(
            "SELECT f.id, f.rev, f.role, f.target, f.target_rev FROM stage_reference f JOIN adopted a ON a.id=f.id AND a.rev=f.rev"
            " WHERE f.run=?1 AND NOT EXISTS (SELECT 1 FROM main.revision v WHERE v.id=f.target"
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
        return {"written": dict(sorted(counts.items())), "kept_local": [name for _, name in apart]}

    def check(self) -> None:
        for (target, rev), owner in self._targets.items():
            if target.startswith("run:"):  # Runs live in their own table because their progress changes.
                self.store.run(target)
                continue
            query = "SELECT 1 FROM main.revision WHERE id=? AND (? IS NULL OR rev=?) LIMIT 1" if owner.rpartition(" ")[2] in withheld.LOOSE else "SELECT 1 FROM revision WHERE id=? AND (? IS NULL OR rev=?) LIMIT 1"
            if not self.store.db.execute(query, (target, rev, rev)).fetchone():
                raise InvalidInput(f"{owner} points to missing {target}{'' if rev is None else f'@{rev}'}")


class Store:
    def __init__(self, root: Path, db: sqlite3.Connection, *, readonly: bool, clock: Clock, below: BlobStore | None = None, wait: float = 5.0):
        """`below` is the content of the workspace that this one was forked from."""
        self.root = root
        self.db = db
        self.readonly = readonly
        self.clock = clock
        self.below = below
        self.blobs = BlobStore(root / "blobs") if below is None else Layered(root / "blobs", below)
        self._depth = 0
        self.changing = False  # A change is open and has no event yet.
        self._ended: list[str] = []  # Runs that ended in it.
        self._outer = False  # Changes are parts of a longer transaction.
        self.past = False  # A frozen state. The same history has other newest revisions there.
        self._within = False  # A trial is under way.
        self.wait = wait
        self._locks: dict[str, sqlite3.Connection] = {}  # by operation, for the runs of this process
        self.withheld: withheld.Withheld | None = None
        self._held: dict[str, int] = {}  # Files of captures from before, by manifest.
        self.renumbered: dict[tuple[str, int], int] = {}  # Revisions that were written as the first one of a hidden record.
        self.look_again()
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
        temporary = leftover.folder_beside(root.parent, "init")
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
    def open(cls, root: Path, *, readonly: bool = False, clock: Clock = system_clock, wait: float = 5.0, below: Path | None = None) -> Store:
        """`below` is the folder of the workspace that this one was forked from."""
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
            return cls(root, db, readonly=readonly, clock=clock, below=None if below is None else BlobStore(below / "blobs"), wait=wait)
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
            found = Store(self.root, db, readonly=True, clock=self.clock, below=self.below)
            found.past = True
            return found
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

    def close_places(self, places: Mapping[str, Iterable[str]]) -> None:
        """Hide these paths by source, or WHOLE sources, with everything that rests on them. Only a fork may be told so."""
        if self.below is None or self.readonly:
            raise InvalidInput("only a copy for others can hide more than its workspace")
        withheld.close(self.db, places)
        self.look_again()

    def look_again(self) -> None:
        """Hide what rests on documents that may not be read now. This is needed whenever another system was asked."""
        self.withheld, self._held, self._seen, self.renumbered = withheld.find(self.db), {}, withheld.transitions(self.db), {}
        withheld.apply(self.db, self.withheld)

    @property
    def mark(self) -> dict[str, str]:
        """A part of everything that a result depends on."""
        return {"withheld": self.withheld.mark} if self.withheld else {}

    def close(self) -> None:
        for operation in list(self._locks):
            self.let_go(operation)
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
            if self._outer:
                self.db.execute("RELEASE change")
            else:
                database.commit(self.db)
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
            database.commit(self.db)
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
        if not person(actor):
            raise InvalidInput("name the actor responsible for this change")
        with self.writing():
            if withheld.transitions(self.db) != self._seen:
                raise Conflict("some documents may not be read any more since this began, so its results are not kept. Start it again")
            row = self.db.execute("SELECT seq, digest FROM event ORDER BY seq DESC LIMIT 1").fetchone()
            sequence, previous = (row[0] + 1, row[1]) if row else (1, None)
            change, self.changing, self._ended = Change(self, sequence), True, []
            try:
                yield change
            finally:
                change.open = self.changing = False
            change.check()
            if not change.written and sequence > 1:
                self.db.executemany(f"UPDATE run SET stats=json_set(stats, '$.{NUMBERS}[1]', ?1 - 1) WHERE id=?2 AND json_extract(stats, '$.{NUMBERS}[1]')=?1", [(sequence, x) for x in self._ended])  # They counted on this number.
                return
            self.db.execute("INSERT INTO lookup " + database.lookup_rows(event=True), (sequence,))
            time = utc_text(self.clock())
            content = digest(sorted(change.written))
            values = (sequence, time, actor, operation, reason, len(change.written), content, previous)
            self.db.execute("INSERT INTO event VALUES(?,?,?,?,?,?,?,?,?)", (*values, _event_digest(*values)))
        for listen in LISTENERS:
            listen(reason or operation)

    # Reading -------------------------------------------------------------------------------

    @staticmethod
    def _checked(body: str, checksum: str, ref: str) -> r.Record:
        if digest_bytes(body.encode("utf-8")) != checksum:
            raise IntegrityError(f"{ref} was altered after it was written")
        return r.load(body, ref)

    def _decode(self, body: str, checksum: str, ref: str) -> r.Record:
        record = self._checked(body, checksum, ref)
        if self.withheld is None:
            return record
        if record.kind == "snapshot" and self._from_before(record):
            if record.manifest not in self._held:
                self._held[record.manifest] = len(self.manifest(record).entries)
            record = replace(record, artifacts=self._held[record.manifest], completeness="partial", gaps=self.withheld.gaps(record.gaps, record.source))
        return replace(record, **lost) if (lost := self.loose(record)) else record

    def _from_before(self, snapshot: r.Snapshot) -> bool:
        """Whether a capture was written while documents could be read that are hidden now."""
        if self.withheld is None or not self.withheld.of(snapshot.source):
            return False
        written = self.db.execute("SELECT event FROM main.revision WHERE id=? AND rev=?", (snapshot.id, snapshot.rev)).fetchone()
        return written is not None and written[0] <= self.withheld.events[snapshot.source]

    def from_before(self, ref: str) -> bool:
        """Whether figures in this record can count documents that are hidden now."""
        return self.withheld is not None and self.order(ref) <= max(self.withheld.events.values())

    def loose(self, record: r.Record) -> dict[str, Any]:
        """Fields that name a hidden record, without that name. A finding whose correction is hidden waits for one."""
        found: dict[str, Any] = {}
        for role, target, rev, _ in r.references(record):
            if role in withheld.LOOSE and not self.db.execute("SELECT 1 FROM revision WHERE id=?1 AND (?2 IS NULL OR rev=?2) LIMIT 1", (target, rev)).fetchone():
                value = getattr(record, role)
                found[role] = tuple(x for x in found.get(role, value) if r.split_ref(x)[0] != target) if isinstance(value, tuple) else None
        if record.kind == "finding" and "cause" in found and record.status in ("proposed", "applied"):
            found["status"] = "triaged"
        if record.kind == "usage" and any(map(self._unseen, record.items)):
            found["items"] = tuple(x for x in record.items if not self._unseen(x))
        return found

    def _unseen(self, ident: str) -> bool:
        return self.db.execute("SELECT 1 FROM main.identity i WHERE i.id=? AND NOT EXISTS (SELECT 1 FROM head h WHERE h.id=i.id)", (ident,)).fetchone() is not None

    def manifest(self, snapshot: r.Snapshot) -> Manifest:
        """What a capture held, without documents that may not be read any more."""
        manifest = _manifest(self.blobs.get(snapshot.manifest))
        return self.withheld.without(manifest, snapshot.source) if self._from_before(snapshot) else manifest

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

    def heads(self, kind: str, *, without: Container[str] = (), **fields: str | tuple[str, ...]) -> Iterator[Any]:
        """Newest revision of every record of a kind, ordered by ID, `without` these IDs. With `fields` only those with this value, or one of these values. The others are not decoded, which counts in a large workspace."""
        clause, values = _having(fields)
        rows = self.db.execute("SELECT v.body, v.digest, v.id, v.rev FROM head h JOIN revision v ON v.id=h.id AND v.rev=h.rev"
                               f" WHERE h.kind=?{clause} ORDER BY h.id", (kind, *values))
        for body, checksum, ident, rev in rows:
            if ident not in without:
                yield self._decode(body, checksum, f"{ident}@{rev}")

    def ids(self, kind: str, **fields: str | tuple[str, ...]) -> list[str]:
        clause, values = _having(fields)
        joined = " JOIN revision v ON v.id=h.id AND v.rev=h.rev" if fields else ""
        return [row[0] for row in self.db.execute(f"SELECT h.id FROM head h{joined} WHERE h.kind=?{clause} ORDER BY h.id", (kind, *values))]

    def distinct(self, kind: str, field: str, **fields: str | tuple[str, ...]) -> list[str]:
        """The values of one field in the newest records of a kind, sorted."""
        clause, values = _having(fields)
        _having({field: ()})
        return [row[0] for row in self.db.execute(f"SELECT DISTINCT json_extract(v.body, '$.{field}') AS x FROM head h JOIN revision v ON v.id=h.id AND v.rev=h.rev"
                                                  f" WHERE h.kind=?{clause} AND x IS NOT NULL ORDER BY x", (kind, *values))]

    def values(self, kind: str, *names: str, **fields: str | tuple[str, ...]) -> Iterator[tuple[Any, ...]]:
        """ID and these fields of the newest record of a kind, such as `locator.path`, ordered by ID. No record is decoded, so a list of many thousands is there at once. What is shown of one record is read with `get`, which also proves that nobody altered it."""
        clause, given = _having(fields)
        _having({part: () for name in names for part in name.split(".")})
        parts = "".join(f", json_extract(v.body, '$.{name}')" for name in names)
        yield from self.db.execute(f"SELECT h.id{parts} FROM head h JOIN revision v ON v.id=h.id AND v.rev=h.rev WHERE h.kind=?{clause} ORDER BY h.id", (kind, *given))

    def proven(self, kind: str, *names: str) -> Iterator[tuple[Any, ...]]:
        """The same for every newest record of a kind, and each one is held against its digest first. So whoever shows what comes knows that nobody altered it."""
        _having({part: () for name in names for part in name.split(".")})
        parts = "".join(f", json_extract(v.body, '$.{name}')" for name in names)
        for body, checksum, ident, *found in self.db.execute(f"SELECT v.body, v.digest, h.id{parts} FROM head h JOIN revision v ON v.id=h.id AND v.rev=h.rev WHERE h.kind=? ORDER BY h.id", (kind,)):
            if digest_bytes(body.encode("utf-8")) != checksum:
                raise IntegrityError(f"{ident} was altered after it was written")
            yield (ident, *found)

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
            "SELECT DISTINCT v.id FROM event e CROSS JOIN revision v ON v.event=e.seq CROSS JOIN identity i ON i.id=v.id WHERE e.seq>?1"  # Few events are new, and the kinds alone would lead through every record.
            " AND i.kind IN (SELECT value FROM json_each(?2)) AND e.operation NOT IN (SELECT value FROM json_each(?3)) ORDER BY v.id",
            (event, json.dumps(list(kinds)), json.dumps(list(ignoring))))]

    def touched(self, event: int) -> tuple[set[str], set[str]]:
        """Every record that was written after an event, and every one that these name."""
        changed = {row[0] for row in self.db.execute("SELECT v.id FROM event e CROSS JOIN revision v ON v.event=e.seq WHERE e.seq>?", (event,))}
        return changed, {row[0] for row in self.db.execute("SELECT f.target FROM event e CROSS JOIN revision v ON v.event=e.seq CROSS JOIN reference f ON f.id=v.id AND f.rev=v.rev WHERE e.seq>?", (event,))}

    def written(self, ref: str) -> tuple[str, str]:
        """Actor and time of the event that wrote a revision."""
        ident, rev = r.split_ref(ref)
        return self.db.execute("SELECT e.actor, e.time FROM revision v JOIN event e ON e.seq=v.event WHERE v.id=? AND v.rev=?", (ident, rev or 1)).fetchone()

    def event_of(self, ref: str) -> tuple[str, str, str, str]:
        """Actor, time, operation and reason of the event that wrote a revision. The record itself does not always hold the words of the person. For the reason see `newest_events`."""
        ident, rev = r.split_ref(ref)
        return self.db.execute("SELECT e.actor, e.time, e.operation, CASE WHEN e.seq<=? THEN '' ELSE e.reason END FROM revision v JOIN event e ON e.seq=v.event WHERE v.id=? AND v.rev=?", (self._until_hidden, ident, rev or 1)).fetchone()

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
        """Stored text and digest without interpretation, to prove that nothing was changed. It also finds what is hidden, see `hides`."""
        return self.db.execute("SELECT body, digest FROM main.revision WHERE id=? AND rev=?", (ident, rev)).fetchone()

    def hides(self, ident: str, rev: int) -> bool:
        return self.withheld is not None and self.db.execute("SELECT 1 FROM temp.withheld WHERE id=? AND rev=?", (ident, rev)).fetchone() is not None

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

    def pointing(self, kind: str, role: str) -> list[tuple[str, str]]:
        """Which newest record of a kind points to which identity in this field, sorted and without decoding any record."""
        return self.db.execute("SELECT DISTINCT f.id, f.target FROM head h JOIN reference f ON f.id=h.id AND f.rev=h.rev WHERE h.kind=? AND f.role=? ORDER BY f.id, f.target", (kind, role)).fetchall()

    def by_place(self, only: Iterable[str] | None = None) -> list[str]:
        """Statements, those of one page beside each other. The place where each one was first seen counts, so that a run which moves statements finds the same order when it is continued."""
        chosen = None if only is None else sorted(set(only))
        found = [row[0] for row in self.db.execute("SELECT h.id FROM head h LEFT JOIN revision v ON v.id=h.id AND v.rev=1 WHERE h.kind='occurrence'"
                                                   + (" AND h.id IN (SELECT value FROM json_each(?))" if chosen is not None else "")
                                                   + " ORDER BY json_extract(v.body, '$.source'), json_extract(v.body, '$.path'), h.id", () if chosen is None else (json.dumps(chosen),))]
        if chosen is not None and len(found) != len(chosen):
            raise NotFound(f"{sorted(set(chosen) - set(found))[0]} does not exist in this workspace")
        return found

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

    @property
    def _until_hidden(self) -> int:
        """Number of the last event from the time when hidden documents could still be read, 0 if nothing is hidden."""
        return max(self.withheld.events.values()) if self.withheld else 0

    def newest_events(self, *, before: int | None = None, limit: int = 1) -> list[r.Event]:
        """The newest events, or those before a number, newest first. Reasons from the time when hidden documents could still be read are left out, because they can name them. Only what can be seen is counted there, or the difference would tell how much is hidden."""
        rows = self.db.execute("SELECT seq, time, actor, operation, CASE WHEN seq<=?3 THEN '' ELSE reason END, CASE WHEN seq<=?3 THEN (SELECT count(*) FROM revision v WHERE v.event=seq) ELSE subjects END, content, previous"
                               " FROM event WHERE ?1 IS NULL OR seq<?1 ORDER BY seq DESC LIMIT ?2", (before, limit, self._until_hidden))
        return [r.Event(id=f"event:{seq}", rev=1, project=self.project, sequence=seq, operation=operation, actor=actor, time=time, content=content, subjects=subjects, reason=reason, previous=previous)
                for seq, time, actor, operation, reason, subjects, content, previous in rows]

    def written_by(self, number: int, limit: int) -> list[tuple[str, int, str]]:
        """ID, revision and kind of what an event wrote and what can be seen, in the order it was written."""
        return self.db.execute("SELECT v.id, v.rev, i.kind FROM revision v JOIN identity i ON i.id=v.id WHERE v.event=? ORDER BY v.rowid LIMIT ?", (number, limit)).fetchall()

    def events_of(self, ident: str) -> list[int]:
        """Numbers of the events that were stored while a run was under way. One of an earlier version, or from another workspace, knows only its times."""
        run, (first, last) = self.run(ident), self.numbers(ident)
        return [row[0] for row in self.db.execute("SELECT seq FROM event WHERE CASE WHEN ?1 IS NULL THEN time>=?2 ELSE seq>?1 END AND CASE WHEN ?3 IS NULL THEN ?4 IS NULL OR time<=?4 ELSE seq<=?3 END ORDER BY seq",
                                                  (first, run.started_at, last, run.finished_at))]

    def numbers(self, ident: str) -> tuple[int | None, int | None]:
        """The newest event before a run and the last one of its time, as far as they are known."""
        return self.db.execute(f"SELECT json_extract(stats, '$.{NUMBERS}[0]'), json_extract(stats, '$.{NUMBERS}[1]') FROM run WHERE id=?", (ident,)).fetchone()

    def last_event(self) -> tuple[int, str]:
        return self.db.execute("SELECT seq, digest FROM event ORDER BY seq DESC LIMIT 1").fetchone()

    def event_at(self, time: str) -> int:
        """Number of the newest event that was written until this time."""
        return self.db.execute("SELECT coalesce(max(seq), 0) FROM event WHERE time<=?", (time,)).fetchone()[0]

    def until(self, ident: str, event: int) -> r.Record | None:
        """The revision that was the newest one when an event was written, or nothing if the record is younger."""
        row = self.db.execute("SELECT max(v.rev) FROM revision v JOIN head h ON h.id=v.id AND v.rev<=h.rev WHERE v.id=? AND v.event<=?", (ident, event)).fetchone()
        return self.get(f"{ident}@{row[0]}") if row[0] else None

    def event_digest(self, number: int) -> str | None:
        row = self.db.execute("SELECT digest FROM event WHERE seq=?", (number,)).fetchone()
        return row[0] if row else None

    # Runs ----------------------------------------------------------------------------------

    def start_run(self, operation: str, input_digest: str, *, owner: str, predecessor: str | None = None) -> RunHandle:
        """Resume an interrupted run for the same input, otherwise start a linked new one. One that is still under way in another process is never taken over."""
        self._hold(operation)
        now = utc_text(self.clock())
        until = utc_text(self.clock() + LEASE)
        with self.writing():
            newest = self.last_event()[0]
            for ident, found, attempt, cursor, holder, lease, count in self.db.execute(
                    "SELECT id, input_digest, attempt, cursor, owner, lease_until, number FROM run"
                    " WHERE operation=? AND status IN ('running','staged') ORDER BY number", (operation,)).fetchall():
                if lease and lease > now and holder != owner:
                    raise Conflict(f"{operation} is already running for {holder} until {lease}")
                if found == input_digest and not self._before(count):
                    self.db.execute("UPDATE run SET attempt=attempt+1, owner=?, lease_until=? WHERE id=?",
                                    (owner, until, ident))
                    return RunHandle(self, ident, attempt + 1, cursor, operation)
                self.db.execute("DELETE FROM stage_reference WHERE run=?", (ident,))
                self.db.execute("DELETE FROM stage WHERE run=?", (ident,))
                self.db.execute(f"UPDATE run SET status='abandoned', finished_at=?, owner=NULL, lease_until=NULL, stats=CASE WHEN json_valid(stats) AND stats LIKE '%{NUMBERS}%' THEN json_set(stats, '$.{NUMBERS}[1]', ?) ELSE stats END WHERE id=?",
                                (now, newest, ident))
                predecessor = predecessor or ident
            number = self.db.execute("SELECT count(*) FROM run").fetchone()[0] + 1
            ident = r.make_id("run", operation, input_digest, number)
            self.db.execute("INSERT INTO run VALUES(?,?,?,?,'running',1,0,?,?,?,?,NULL,?,'[]',?)",
                            (ident, operation, input_digest, __version__, predecessor, owner, until, now, canonical({NUMBERS: [newest, None]}), number))
        return RunHandle(self, ident, 1, 0, operation)

    def _hold(self, operation: str) -> None:
        if operation in self._locks or self._within:  # A trial stores nothing, so it takes nothing away.
            return
        folder = self.root / "running"
        folder.mkdir(exist_ok=True)
        lock = database.hold(folder / f"{operation}.lock", 0 if self.db.in_transaction else self.wait)  # The other process may need to write before it can end.
        if lock is None:
            raise Conflict(f"{operation} is already running in another window or for another program. Wait until it has ended, or stop it there")
        self._locks[operation] = lock
        leftover.clear_state(self.root, once=True)

    def under_way(self, operation: str) -> bool:
        """Whether a process works on such a run now. One that was ended by force does not hold its lock any more."""
        path = self.root / "running" / f"{operation}.lock"
        if operation in self._locks or not path.is_file():
            return operation in self._locks
        if (lock := database.hold(path, 0)) is None:
            return True
        lock.close()
        return False

    def let_go(self, operation: str) -> None:
        if operation in self._locks:
            self._locks.pop(operation).close()

    def run(self, ident: str) -> r.Run:
        row = self.db.execute("SELECT operation, input_digest, engine, status, attempt, cursor, predecessor, started_at,"
                              " finished_at, stats, diagnostics, number FROM run WHERE id=?", (ident,)).fetchone()
        if row is None:
            raise NotFound(f"{ident} does not exist in this workspace")
        operation, source, engine, status, attempt, cursor, predecessor, started, finished, stats, diagnostics, number = row
        if self._before(number):  # What it counted and noted can speak about documents that are hidden now.
            stats, diagnostics = "{}", "[]"
        results = loads(stats)
        if isinstance(results, dict):
            results.pop(NUMBERS, None)
        return r.Run(id=ident, rev=1, project=self.project, operation=operation, input_digest=source, engine=engine,
                     status=status, started_at=started, attempt=attempt, cursor=cursor, finished_at=finished,
                     predecessor=predecessor, stats=results,
                     diagnostics=tuple(r.Gap(**d) for d in json.loads(diagnostics)))

    def _before(self, number: int) -> bool:
        return self.withheld is not None and number <= self.withheld.run

    def adopt_runs(self, items: Iterable[r.Run]) -> None:
        """Keep the finished runs of an imported workspace, because its records name them."""
        with self.writing():
            known = {row[0] for row in self.db.execute("SELECT id FROM run")}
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
        row = self.db.execute("SELECT id FROM run WHERE operation=? AND input_digest=? AND status='completed' AND number>?"
                              " ORDER BY number DESC LIMIT 1", (operation, input_digest, self.withheld.run if self.withheld else -1)).fetchone()
        return self.run(row[0]) if row else None

    def runs(self, operation: str | None = None, *, before: str | None = None, limit: int = -1) -> list[r.Run]:
        """Oldest first, with a `limit` the newest ones. Runs from the time when hidden documents could still be read are left out, so that nobody goes on from their results."""
        rows = self.db.execute("SELECT id FROM run WHERE (?1 IS NULL OR operation=?1) AND number>?2 AND (?3 IS NULL OR number<(SELECT number FROM run WHERE id=?3)) ORDER BY number DESC, id DESC LIMIT ?4",
                               (operation, self.withheld.run if self.withheld else -1, before, limit)).fetchall()
        return [self.run(row[0]) for row in reversed(rows)]

    def ended(self, *operations: str, limit: int) -> list[r.Run]:
        """The newest ones of these runs that came to their end, the last one first. The others are not read, because the results of each can be large."""
        rows = self.db.execute("SELECT id FROM run WHERE operation IN (SELECT value FROM json_each(?)) AND status='completed' AND number>? ORDER BY number DESC, id DESC LIMIT ?",
                               (json.dumps(operations), self.withheld.run if self.withheld else -1, limit)).fetchall()
        return [self.run(row[0]) for row in rows]

    def latest(self, *operations: str) -> r.Run | None:
        return next(iter(self.ended(*operations, limit=1)), None)

    def unfinished(self, *, since: str | None = None) -> list[r.Run]:
        """Runs that have not come to their end, oldest first. With `since` only those that began later than this one."""
        rows = self.db.execute("SELECT id FROM run WHERE status IN ('running', 'staged') AND number>?1 AND (?2 IS NULL OR number>(SELECT number FROM run WHERE id=?2)) ORDER BY number, id",
                               (self.withheld.run if self.withheld else -1, since)).fetchall()
        return [self.run(row[0]) for row in rows]

    def ran(self, operation: str) -> bool:
        """Whether such a run was ever completed, also before documents were withdrawn. What it found is not told."""
        return self.db.execute("SELECT 1 FROM main.run WHERE operation=? AND status='completed' LIMIT 1", (operation,)).fetchone() is not None

    # Integrity -----------------------------------------------------------------------------

    def _derived(self) -> tuple[dict[str, tuple[str, int]], set[tuple[Any, ...]], list[str]]:
        heads: dict[str, tuple[str, int]] = {}
        links: set[tuple[Any, ...]] = set()
        damaged = []
        for ident, rev, checksum, body, kind in self.db.execute(
                "SELECT v.id, v.rev, v.digest, v.body, i.kind FROM main.revision v JOIN identity i ON i.id=v.id ORDER BY v.id, v.rev"):
            try:
                record = self._checked(body, checksum, f"{ident}@{rev}")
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

    def _stale_indexes(self, heads: dict[str, tuple[str, int]], links: set[tuple[Any, ...]]) -> Iterator[str]:
        if heads != {i: (k, v) for i, k, v in self.db.execute("SELECT id, kind, rev FROM main.head")}:
            yield "head"
        if links != set(self.db.execute("SELECT id, rev, role, target, target_rev FROM main.reference")):
            yield "reference"
        columns = "SELECT id, rev, field, value FROM"
        derived = f"{columns} ({database.lookup_rows(event=False)})"
        if (self.db.execute(f"SELECT 1 FROM ({derived} EXCEPT {columns} lookup) LIMIT 1").fetchone()
                or self.db.execute(f"SELECT 1 FROM ({columns} lookup EXCEPT {derived}) LIMIT 1").fetchone()
                or self.db.execute("SELECT count(*) FROM lookup").fetchone() != self.db.execute(f"SELECT count(*) FROM ({derived})").fetchone()):
            yield "lookup"

    def problems(self, *, content: bool = True) -> list[str]:
        """Every detected inconsistency. An empty list means the workspace is sound."""
        found: list[str] = []
        needed: set[str] = set()
        unread: list[str] = []
        parts: list[Callable[[], Iterable[str]]] = [self._structure, self._history, self._results]
        if content:
            parts.append(lambda: needed.update(self.referenced_blobs(unread)) or ())
        own = not self.db.in_transaction
        if own:
            self.db.execute("BEGIN")  # All parts see the same state, also while another process writes.
        try:
            for part in parts:
                try:
                    found += part()
                except sqlite3.DatabaseError as error:  # It cannot be read further, and the other parts can still tell more.
                    if not isinstance(database.explained(error), IntegrityError):
                        raise
                    found.append(database.DAMAGED)
        finally:
            if own and self.db.in_transaction:
                self.db.execute("ROLLBACK")
        if content:
            found += [f"missing content {d}" for d in sorted(needed) if not self.blobs.has(d)]
            found += self.blobs.problems()
            if unread:
                found.append("more content can be missing, because what names it is damaged")
        if self.withheld:
            unseen = "a record that may not be shown any more is damaged"
            found = [unseen if any(self._unseen(x.partition("@")[0].rstrip(":")) for x in told.split()) else told for told in found]
        return list(dict.fromkeys(found))

    def _structure(self) -> Iterable[str]:
        found = [f"database {line}" for row in self.db.execute("PRAGMA integrity_check") if row[0] != "ok" for line in row[0].splitlines()]
        return found or [f"broken reference in {row[0]}" for row in self.db.execute("PRAGMA foreign_key_check")]

    def _results(self) -> Iterator[str]:
        """Runs and what other systems told are no part of the history, so no digest protects them. At least they have to be readable."""
        for (ident,) in self.db.execute("SELECT id FROM main.run ORDER BY number").fetchall():
            try:
                self.run(ident)
            except (ValueError, TypeError, KeyError):
                yield f"{ident} is damaged, restore a backup"
        for (source,) in self.db.execute("SELECT DISTINCT source FROM main.feed_item WHERE NOT json_valid(ifnull(entry, '{}')) OR NOT json_valid(ifnull(readers, '[]')) ORDER BY source"):
            yield f"what the connector told about a document of {source} is damaged, restore a backup"

    def _history(self) -> Iterable[str]:
        heads, links, damaged = self._derived()
        found = list(damaged)
        if damaged:  # They follow from the history, so there is nothing to hold them against.
            found.append("the indexes were not checked, because records are damaged")
        else:
            found += [f"the {name} index differs from history, run kazproof workspace rebuild" for name in self._stale_indexes(heads, links)]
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
                "SELECT id, rev, digest FROM main.revision WHERE event=?", (number,))]
            if (number != seq or prior != previous or subjects != len(written) or body != digest(sorted(written))
                    or checksum != _event_digest(number, time, actor, operation, reason, subjects, body, prior)):
                found.append(f"event {number} does not match its content or predecessor")
            previous = checksum
        return found

    def rebuild(self) -> None:
        """Recreate derived tables from the durable history."""
        with self.writing():
            heads, links, damaged = self._derived()
            if damaged:
                raise IntegrityError("history is damaged, restore a backup: " + damaged[0])
            self.db.execute("DELETE FROM main.head")
            self.db.execute("DELETE FROM main.reference")
            self.db.execute("DELETE FROM lookup")
            self.db.execute("INSERT INTO lookup " + database.lookup_rows(event=False))
            self.db.executemany("INSERT INTO main.head VALUES(?,?,?)", [(i, k, v) for i, (k, v) in sorted(heads.items())])
            self.db.executemany("INSERT INTO main.reference VALUES(?,?,?,?,?)", sorted(links, key=str))

    def referenced_blobs(self, unread: list[str] | None = None) -> set[str]:
        """Content that history needs, including the members listed in snapshot and baseline manifests. Damage is an error, unless `unread` collects it."""
        whole = "main.revision" if unread is None else "(SELECT id, body FROM main.revision WHERE json_valid(body))"
        needed = {row[0] for row in self.db.execute(f"SELECT DISTINCT json_extract(body, '$.origin.raw') AS x FROM {whole} WHERE x IS NOT NULL")}
        for (body,) in self.db.execute("SELECT v.body FROM main.revision v JOIN identity i ON i.id=v.id WHERE i.kind IN (SELECT value FROM json_each(?))", (json.dumps(r.WITH_CONTENT),)):
            try:
                record = r.load(body)
                needed.update(r.blobs(record))
                if record.kind in ("snapshot", "baseline") and self.blobs.has(record.manifest):
                    needed.update(_members(record.kind, self.blobs.get(record.manifest)))
            except (IntegrityError, InvalidInput) as error:
                if unread is None:
                    raise
                unread.append(str(error))
        return needed
