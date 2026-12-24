"""SQLite schema, migrations and connections. Only this package issues SQL."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
import sqlite3

from ..domain.errors import IntegrityError, InvalidInput

FILE = "kazproof.sqlite3"
APPLICATION = 0x4B5A5046  # "KZPF", so other SQLite files are not adopted by accident.

MIGRATIONS = {
    1: """
    CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
    CREATE TABLE event(
        seq INTEGER PRIMARY KEY CHECK(seq > 0), time TEXT NOT NULL, actor TEXT NOT NULL, operation TEXT NOT NULL,
        reason TEXT NOT NULL, subjects INTEGER NOT NULL, content TEXT NOT NULL, previous TEXT, digest TEXT NOT NULL UNIQUE);
    CREATE TABLE identity(
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, event INTEGER NOT NULL REFERENCES event(seq) DEFERRABLE INITIALLY DEFERRED
    ) WITHOUT ROWID;
    CREATE TABLE revision(
        id TEXT NOT NULL REFERENCES identity(id), rev INTEGER NOT NULL CHECK(rev > 0),
        event INTEGER NOT NULL REFERENCES event(seq) DEFERRABLE INITIALLY DEFERRED,
        digest TEXT NOT NULL, body TEXT NOT NULL, UNIQUE(id, rev));
    CREATE INDEX revision_event ON revision(event);
    CREATE TABLE head(id TEXT PRIMARY KEY REFERENCES identity(id), kind TEXT NOT NULL, rev INTEGER NOT NULL) WITHOUT ROWID;
    CREATE INDEX head_kind ON head(kind, id);
    CREATE TABLE reference(
        id TEXT NOT NULL, rev INTEGER NOT NULL, role TEXT NOT NULL, target TEXT NOT NULL, target_rev INTEGER,
        FOREIGN KEY(id, rev) REFERENCES revision(id, rev));
    CREATE INDEX reference_target ON reference(target, role);
    CREATE INDEX reference_owner ON reference(id, rev);
    CREATE TABLE run(
        id TEXT PRIMARY KEY, operation TEXT NOT NULL, input_digest TEXT NOT NULL, engine TEXT NOT NULL, status TEXT NOT NULL,
        attempt INTEGER NOT NULL, cursor INTEGER NOT NULL, predecessor TEXT REFERENCES run(id), owner TEXT,
        lease_until TEXT, started_at TEXT NOT NULL, finished_at TEXT, stats TEXT NOT NULL, diagnostics TEXT NOT NULL
    ) WITHOUT ROWID;
    CREATE INDEX run_operation ON run(operation, status);
    CREATE TRIGGER event_update BEFORE UPDATE ON event BEGIN SELECT RAISE(ABORT, 'event is append only'); END;
    CREATE TRIGGER event_delete BEFORE DELETE ON event BEGIN SELECT RAISE(ABORT, 'event is append only'); END;
    CREATE TRIGGER identity_update BEFORE UPDATE ON identity BEGIN SELECT RAISE(ABORT, 'identity is append only'); END;
    CREATE TRIGGER identity_delete BEFORE DELETE ON identity BEGIN SELECT RAISE(ABORT, 'identity is append only'); END;
    CREATE TRIGGER revision_update BEFORE UPDATE ON revision BEGIN SELECT RAISE(ABORT, 'revision is append only'); END;
    CREATE TRIGGER revision_delete BEFORE DELETE ON revision BEGIN SELECT RAISE(ABORT, 'revision is append only'); END;
    """,
    2: """
    CREATE TABLE stage(
        run TEXT NOT NULL REFERENCES run(id), ordinal INTEGER NOT NULL, id TEXT NOT NULL, rev INTEGER NOT NULL,
        kind TEXT NOT NULL, digest TEXT NOT NULL, body TEXT NOT NULL, origin TEXT,
        PRIMARY KEY(run, ordinal), UNIQUE(run, id, rev));
    CREATE TABLE stage_reference(
        run TEXT NOT NULL REFERENCES run(id), id TEXT NOT NULL, rev INTEGER NOT NULL, role TEXT NOT NULL,
        target TEXT NOT NULL, target_rev INTEGER);
    CREATE INDEX stage_reference_run ON stage_reference(run);
    ALTER TABLE run ADD COLUMN number INTEGER NOT NULL DEFAULT 0;
    """,
    3: """
    CREATE TABLE lookup(
        id TEXT NOT NULL, rev INTEGER NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL,
        FOREIGN KEY(id, rev) REFERENCES revision(id, rev));
    CREATE INDEX lookup_value ON lookup(field, value);
    CREATE INDEX lookup_owner ON lookup(id, rev);
    """,
    4: "",  # Only LOOKUPS changed. Every migration fills that table again.
    5: "",
    6: "",
    7: """
    CREATE TABLE feed_scope(
        source TEXT NOT NULL, scope TEXT NOT NULL, position INTEGER NOT NULL, resume TEXT, at TEXT, whole_at TEXT, denied INTEGER NOT NULL,
        phase TEXT, begun TEXT, next TEXT, "then" TEXT, first INTEGER NOT NULL, moved INTEGER NOT NULL, names_hidden INTEGER NOT NULL, stable INTEGER NOT NULL, number INTEGER NOT NULL,
        not_before TEXT, trouble TEXT NOT NULL, PRIMARY KEY(source, scope)) WITHOUT ROWID;
    CREATE TABLE feed_item(
        source TEXT NOT NULL, scope TEXT NOT NULL, id TEXT NOT NULL, version INTEGER NOT NULL, position INTEGER NOT NULL, state TEXT NOT NULL,
        entry TEXT, path TEXT NOT NULL, seen INTEGER NOT NULL, unread INTEGER NOT NULL, readers TEXT, PRIMARY KEY(source, scope, id)) WITHOUT ROWID;
    CREATE INDEX feed_item_state ON feed_item(state, source);
    CREATE INDEX feed_item_id ON feed_item(source, id);
    CREATE TABLE feed_path(source TEXT NOT NULL, id TEXT NOT NULL, path TEXT NOT NULL, PRIMARY KEY(source, id, path)) WITHOUT ROWID;
    CREATE TABLE withholding(source TEXT PRIMARY KEY, event INTEGER NOT NULL, run INTEGER NOT NULL) WITHOUT ROWID;
    CREATE TABLE closed_place(source TEXT NOT NULL, path TEXT NOT NULL, PRIMARY KEY(source, path)) WITHOUT ROWID;
    """,
}
VERSION = max(MIGRATIONS)

# Fields that are searched backwards, by record kind. A change here needs a new migration, which fills the table again.
_AT = "json_extract(v.body, '$.{}')".format
LOOKUPS = (
    ("path", ("selector", "occurrence"), f"{_AT('source')} || ' ' || {_AT('path')}"),
    ("place", ("evidence", "occurrence"), _AT("locator.path")),
    ("covers", ("coverage",), f"{_AT('source')} || ' ' || {_AT('path')}"),
    ("tree", ("selector",), f"CASE WHEN {_AT('form')} IN ('inventory', 'absence', 'interface', 'invocation', 'counterpart') THEN {_AT('source')} END"),
    ("unsettled", ("evidence",), f"CASE WHEN {_AT('status')} NOT IN ('resolved', 'moved') THEN {_AT('status')} END"),
    ("unsettled", ("occurrence",), f"CASE WHEN {_AT('status')} <> 'resolved' THEN {_AT('status')} END"),
    ("quote", ("occurrence",), _AT("quote_digest")),
    ("subject", ("claim",), _AT("predicate.subject")),
    ("question", ("binding", "decision"), _AT("question")),
    ("due", ("decision",), _AT("expires_at")),
    ("status", ("finding", "packet"), _AT("status")),
    ("disposition", ("claim",), _AT("disposition")),
)


def lookup_rows(*, event: bool) -> str:
    """One statement for a single event and for the whole history, so both always agree."""
    parts = [f"SELECT v.id, v.rev, '{name}' AS field, {value} AS value FROM main.revision v JOIN main.identity i ON i.id=v.id"
             f" WHERE i.kind IN ({', '.join(repr(k) for k in kinds)})" + (" AND v.event=?1" if event else "") for name, kinds, value in LOOKUPS]
    # Evidence that rests on several files names each of them as a dependency, `file:SOURCE PATH`.
    parts.append("SELECT v.id, v.rev, 'reads' AS field, substr(j.key, 6) AS value FROM main.revision v JOIN main.identity i ON i.id=v.id, json_each(v.body, '$.dependencies') j"
                 " WHERE i.kind='evidence' AND substr(j.key, 1, 5)='file:'" + (" AND v.event=?1" if event else ""))
    return "SELECT id, rev, field, value FROM (" + " UNION ALL ".join(parts) + ") WHERE value IS NOT NULL"


def statements(script: str) -> Iterator[str]:
    """Split a script without the implicit commit of sqlite3.executescript."""
    pending = ""
    for piece in script.split(";"):
        pending += piece + ";"
        if sqlite3.complete_statement(pending):
            if pending.strip(" \n;"):
                yield pending
            pending = ""
    if pending.strip(" \n;"):
        yield pending


SYNCHRONOUS = "FULL"  # Every commit reaches the disk before it is reported.
CACHE = 128 * 1024  # KiB of the database that may stay in memory. IDs are spread evenly, so a large workspace is read and written everywhere at once.


def connect(path: Path, *, readonly: bool = False, wait: float = 5.0) -> sqlite3.Connection:
    mode = "ro" if readonly else "rw"
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode={mode}", uri=True, timeout=wait, isolation_level=None)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute(f"PRAGMA synchronous={SYNCHRONOUS}")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute(f"PRAGMA cache_size=-{CACHE}")
    except sqlite3.Error:
        db.close()
        raise
    return db


def hold(path: Path, wait: float) -> sqlite3.Connection | None:
    """A lock on a file, or nothing if another process has it. The system gives it back when the process ends, however it ends. So a run that was killed differs from one that is under way."""
    db = sqlite3.connect(path, timeout=wait, isolation_level=None)
    try:
        db.execute("BEGIN EXCLUSIVE")
        return db
    except sqlite3.OperationalError as error:
        db.close()
        if "locked" in str(error) or "busy" in str(error):
            return None
        raise


def version(db: sqlite3.Connection) -> int:
    """Return the format version after confirming that the file is a KazProof workspace."""
    try:
        application = db.execute("PRAGMA application_id").fetchone()[0]
        number = db.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.DatabaseError:
        raise IntegrityError("the workspace database is damaged, restore a backup") from None
    if application != APPLICATION:
        raise InvalidInput("the state directory holds a database that is not a KazProof workspace")
    return number


def migrate(db: sqlite3.Connection, target: int) -> None:
    """Apply every pending step in one transaction, so an interruption restores the previous version."""
    db.execute("BEGIN IMMEDIATE")
    try:
        start = db.execute("PRAGMA user_version").fetchone()[0]
        for number in range(start + 1, target + 1):
            for statement in statements(MIGRATIONS[number]):
                db.execute(statement)
        if start < target and target >= 3:
            db.execute("DELETE FROM lookup")
            db.execute("INSERT INTO lookup " + lookup_rows(event=False))
        broken = db.execute("PRAGMA foreign_key_check").fetchone()
        if broken:
            raise IntegrityError(f"migration left a broken reference in {broken[0]}")
        db.execute(f"PRAGMA application_id={APPLICATION}")
        db.execute(f"PRAGMA user_version={target}")
        db.execute("COMMIT")
    except BaseException as error:
        if db.in_transaction:
            db.execute("ROLLBACK")
        if isinstance(error, sqlite3.Error):
            raise IntegrityError(f"migration failed and was rolled back: {error}") from error
        raise


def copy(source: sqlite3.Connection, path: Path) -> None:
    """Consistent copy even while another process writes."""
    with closing(sqlite3.connect(path)) as target:
        source.backup(target)
