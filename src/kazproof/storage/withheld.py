"""What of a workspace can be seen while documents may not be read any more.

History is never rewritten, so everything that was once known about such a document is still stored. As long as it may not be read, every connection
to the database hides the records that rest on it. The next evaluation then says what holds without it.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
import sqlite3

from ..domain.records import Gap
from ..domain.wire import build, digest, loads
from ..sources.feed import CLOSED, Known, standing, withheld_gap
from ..sources.manifest import Entry, Manifest

# These only name another record. If that one cannot be seen, the name is left out and the rest stays.
LOOSE = ("cause", "copy_of", "translation_of", "supersedes", "parent", "exceptions")
STATED = ("claim", "occurrence", "selector", "binding")  # what somebody says, and not what a run found out
SUMMARIES = ("inventory",)  # methods of coverage that speak about many documents at once
WHOLE = ""  # instead of a path
_TABLES = ("withheld", "fresh", "hidden_place", "earlier")
_VIEWS = ("head", "revision", "reference")


@dataclass(frozen=True)
class Withheld:
    places: Mapping[str, frozenset[str]]  # paths by source, and WHOLE for a source of which nothing may be seen
    events: Mapping[str, int]  # by source, the last event that could still rest on them
    run: int  # number of the last run that could
    mark: str  # different for different places, and useless to check a guess

    def of(self, source: str) -> frozenset[str]:
        return self.places.get(source, frozenset())

    def hides(self, source: str, path: str) -> bool:
        return not self.of(source).isdisjoint((path, WHOLE))

    def gaps(self, given: Iterable[Gap], source: str) -> tuple[Gap, ...]:
        told, hidden = withheld_gap(source.partition(":")[2]), self.of(source)
        return tuple(sorted({told, *(g for g in given if g.subject not in hidden)}, key=lambda g: (g.subject, g.reason)))

    def without(self, manifest: Manifest, source: str) -> Manifest:
        """A capture that was made while the documents could still be read, without them."""
        hidden = self.of(source)
        return replace(manifest, entries=tuple(e for e in manifest.entries if e.path not in hidden), ignored=tuple(x for x in manifest.ignored if x.path not in hidden),
                       gaps=self.gaps(manifest.gaps, source))


def entry_of(text: str | None) -> Entry | None:
    return build(Entry, loads(text), "entry") if text else None


def _closed(db: sqlite3.Connection) -> Iterator[tuple[str, str]]:
    """Source and ID of documents that may not be read in at least one scope."""
    marks = ", ".join(f"'{x}'" for x in CLOSED)
    yield from db.execute(f"SELECT source, id FROM main.feed_item WHERE state IN ({marks}) UNION SELECT i.source, i.id FROM main.feed_scope s"
                          " JOIN main.feed_item i ON i.source=s.source AND i.scope=s.scope WHERE s.denied ORDER BY 1, 2")


def transitions(db: sqlite3.Connection) -> list[tuple[str, int, int]]:
    """When documents of each source were last withdrawn."""
    return db.execute("SELECT source, event, run FROM main.withholding ORDER BY source").fetchall()


def close(db: sqlite3.Connection, places: Mapping[str, Iterable[str]]) -> None:
    """Hide these places as well, by source, from now on. This is for a copy that somebody gets who may see less, and never for a workspace itself."""
    db.execute("BEGIN IMMEDIATE")
    try:
        db.executemany("INSERT OR IGNORE INTO main.closed_place VALUES(?,?)", [(source, path) for source, paths in sorted(places.items()) for path in sorted(paths)])
        db.executemany("INSERT OR REPLACE INTO main.withholding SELECT ?, (SELECT coalesce(max(seq), 0) FROM main.event), (SELECT coalesce(max(number), 0) FROM main.run)", [(source,) for source in sorted(places)])
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def find(db: sqlite3.Connection) -> Withheld | None:
    places: dict[str, set[str]] = defaultdict(set)
    for source, path in db.execute("SELECT source, path FROM main.closed_place"):
        places[source].add(path)
    wanted: dict[str, list[str]] = defaultdict(list)
    for source, ident in _closed(db):
        wanted[source].append(ident)
    for source, idents in wanted.items():
        denied = [row[0] for row in db.execute("SELECT scope FROM main.feed_scope WHERE source=? AND denied", (source,))]
        rows = [(scope, ident, Known(version, position, state, unread=unread)) for ident in idents for scope, version, position, state, unread in db.execute(
            "SELECT scope, version, position, state, unread FROM main.feed_item WHERE source=? AND id=?", (source, ident))]
        for ident in standing(rows, denied)[1]:
            places[source].update(row[0] for row in db.execute("SELECT path FROM main.feed_path WHERE source=? AND id=?", (source, ident)))
    since = {source: (event, run) for source, event, run in transitions(db)}
    found = {source: frozenset(paths) for source, paths in sorted(places.items()) if paths}
    if not found:
        return None
    salt = {s: db.execute("SELECT digest FROM main.event WHERE seq=?", (since[s][0],)).fetchone()[0] for s in found}
    return Withheld(found, {s: since[s][0] for s in found}, max(since[s][1] for s in found), digest([{s: sorted(p) for s, p in found.items()}, salt]))


def clear(db: sqlite3.Connection) -> None:
    kinds = {name: kind for kind, name in db.execute("SELECT type, name FROM temp.sqlite_master")}
    for name in _VIEWS:
        if kinds.get(name) == "view":
            db.execute(f"DROP VIEW temp.{name}")
    for name in _TABLES:
        db.execute(f"DROP TABLE IF EXISTS temp.{name}")


def apply(db: sqlite3.Connection, withheld: Withheld | None) -> None:
    """Hide these places and everything that rests on them from this connection. The names of the hidden tables stay reachable as `main.`"""
    clear(db)
    if withheld is None:
        return
    inside = db.in_transaction
    if not inside:
        db.execute("BEGIN")
    try:
        _mark(db, withheld)
        if db.execute("SELECT 1 FROM temp.sqlite_master WHERE name='head'").fetchone():  # A frozen state has its own.
            hidden = "EXISTS (SELECT 1 FROM temp.withheld w WHERE w.id=head.id AND w.rev=head.rev)"
            seen = "(SELECT max(v.rev) FROM main.revision v WHERE v.id=head.id AND v.rev<head.rev AND NOT EXISTS (SELECT 1 FROM temp.withheld w WHERE w.id=v.id AND w.rev=v.rev))"
            db.execute(f"UPDATE temp.head SET rev={seen} WHERE kind='claim' AND {hidden} AND {seen} IS NOT NULL")
            db.execute(f"DELETE FROM temp.head WHERE {hidden}")
        else:
            db.execute("CREATE TEMP VIEW head AS SELECT id, kind, CASE WHEN EXISTS (SELECT 1 FROM temp.withheld w WHERE w.id=h.id AND w.rev=h.rev) THEN (SELECT e.rev FROM temp.earlier e WHERE e.id=h.id) ELSE rev END AS rev"
                       " FROM main.head h WHERE NOT EXISTS (SELECT 1 FROM temp.withheld w WHERE w.id=h.id AND w.rev=h.rev) OR EXISTS (SELECT 1 FROM temp.earlier e WHERE e.id=h.id)")
        db.execute("CREATE TEMP VIEW revision AS SELECT rowid, id, rev, event, digest, body FROM main.revision v WHERE NOT EXISTS (SELECT 1 FROM temp.withheld w WHERE w.id=v.id AND w.rev=v.rev)")
        db.execute("CREATE TEMP VIEW reference AS SELECT id, rev, role, target, target_rev FROM main.reference f WHERE NOT EXISTS (SELECT 1 FROM temp.withheld w WHERE w.id=f.id AND w.rev=f.rev)")
        if not inside:
            db.execute("COMMIT")
    except BaseException:
        if not inside and db.in_transaction:
            db.execute("ROLLBACK")
        raise


def _mark(db: sqlite3.Connection, withheld: Withheld) -> None:
    """Find every revision that rests on a hidden place."""
    db.execute("CREATE TEMP TABLE withheld(id TEXT NOT NULL, rev INTEGER NOT NULL, PRIMARY KEY(id, rev)) WITHOUT ROWID")
    db.execute("CREATE TEMP TABLE fresh(id TEXT NOT NULL, rev INTEGER NOT NULL, PRIMARY KEY(id, rev)) WITHOUT ROWID")
    db.execute("CREATE TEMP TABLE hidden_place(value TEXT PRIMARY KEY, source TEXT NOT NULL, path TEXT NOT NULL) WITHOUT ROWID")
    db.executemany("INSERT INTO temp.hidden_place VALUES(?,?,?)", [(f"{s} {p}", s, p) for s, paths in withheld.places.items() for p in sorted(paths) if p != WHOLE])
    begin = "INSERT OR IGNORE INTO temp.fresh "
    db.executemany(begin + "SELECT id, rev FROM main.revision WHERE id=?", [(s,) for s, paths in withheld.places.items() if WHOLE in paths])
    db.execute(begin + "SELECT l.id, l.rev FROM temp.hidden_place p CROSS JOIN main.lookup l ON l.field IN ('path', 'covers', 'reads') AND l.value=p.value")
    db.execute(begin + "SELECT l.id, l.rev FROM temp.hidden_place p CROSS JOIN main.lookup l ON l.field='place' AND l.value=p.path JOIN main.reference s ON s.id=l.id AND s.rev=l.rev AND s.role='snapshot'"
                       " JOIN main.reference o ON o.id=s.target AND o.role='source' AND o.target=p.source")
    for source, event in withheld.events.items():  # What was counted or searched for in the whole source.
        db.execute(begin + "SELECT f.id, f.rev FROM main.lookup t CROSS JOIN main.reference f ON f.target=t.id AND f.role='selector' JOIN main.identity i ON i.id=f.id AND i.kind='evidence'"
                           " JOIN main.revision v ON v.id=f.id AND v.rev=f.rev WHERE t.field='tree' AND t.value=? AND v.event<=?", (source, event))
    db.execute(begin + "SELECT v.id, v.rev FROM main.head h CROSS JOIN main.revision v ON v.id=h.id WHERE h.kind='comparison' AND v.event<=? AND json_extract(v.body, '$.page') IS NULL"
                       " AND json_extract(v.body, '$.relation') IN ('missing', 'outdated')", (max(withheld.events.values()),))  # An earlier version named the other document only in its text.
    db.execute(begin + "SELECT v.id, v.rev FROM main.head h CROSS JOIN main.revision v ON v.id=h.id WHERE h.kind='coverage' AND v.event<=?"
                       f" AND json_extract(v.body, '$.method') IN ({', '.join('?' * len(SUMMARIES))})", (max(withheld.events.values()), *SUMMARIES))
    while db.execute("SELECT 1 FROM temp.fresh LIMIT 1").fetchone():
        db.execute("INSERT INTO temp.withheld SELECT id, rev FROM temp.fresh")
        found = {(ident, rev) for query in _RESTS for ident, rev in db.execute(query)}
        db.execute("DELETE FROM temp.fresh")
        db.executemany("INSERT INTO temp.fresh SELECT ?1, ?2 WHERE NOT EXISTS (SELECT 1 FROM temp.withheld WHERE id=?1 AND rev=?2)", sorted(found))
    db.execute("INSERT OR IGNORE INTO temp.withheld SELECT v.id, v.rev FROM main.head h CROSS JOIN main.revision v ON v.id=h.id JOIN json_each(v.body, '$.items') j ON 1"
               " WHERE h.kind='packet' AND EXISTS (SELECT 1 FROM temp.withheld w WHERE w.id=substr(j.value, 1, instr(j.value || '@', '@') - 1)"
               " AND (instr(j.value, '@')=0 OR w.rev=CAST(substr(j.value, instr(j.value, '@') + 1) AS INTEGER)))")


    # A hidden document can repeat a sentence in another form, which is a new revision of the same statement. The one before it still belongs to the other places.
    db.execute("CREATE TEMP TABLE earlier(id TEXT PRIMARY KEY, rev INTEGER NOT NULL) WITHOUT ROWID")
    db.execute("INSERT INTO temp.earlier SELECT h.id, max(v.rev) FROM temp.withheld x JOIN main.head h ON h.id=x.id AND h.rev=x.rev JOIN main.revision v ON v.id=h.id"
               " WHERE h.kind='claim' AND NOT EXISTS (SELECT 1 FROM temp.withheld w WHERE w.id=v.id AND w.rev=v.rev) GROUP BY h.id")


_SEEN = "NOT EXISTS (SELECT 1 FROM temp.withheld x WHERE x.id=g.id AND x.rev=g.rev)"
_RESTS = (
    # Records that refer to a hidden revision. A reference without a number means the one that was the newest then.
    "SELECT f.id, f.rev FROM temp.fresh w CROSS JOIN main.reference f ON f.target=w.id"
    f" WHERE f.role NOT IN ({', '.join(repr(x) for x in LOOSE)}) AND (f.target_rev=w.rev OR f.target_rev IS NULL AND w.rev=(SELECT max(n.rev) FROM main.revision n"
    " WHERE n.id=f.target AND n.event<=(SELECT o.event FROM main.revision o WHERE o.id=f.id AND o.rev=f.rev)))",
    # Statements that stand nowhere else. Their words are the words of the document.
    "SELECT f.target, f.target_rev FROM temp.fresh w CROSS JOIN main.reference f ON f.id=w.id AND f.rev=w.rev AND f.role='claim' AND f.target_rev IS NOT NULL"
    f" WHERE NOT EXISTS (SELECT 1 FROM main.reference g WHERE g.target=f.target AND g.role='claim' AND g.target_rev=f.target_rev AND {_SEEN})",
    # Later revisions of such a statement that no place names, for example because somebody classified it.
    "SELECT v.id, v.rev FROM temp.fresh w CROSS JOIN main.identity i ON i.id=w.id AND i.kind='claim' JOIN main.revision v ON v.id=w.id AND v.rev>w.rev"
    " WHERE NOT EXISTS (SELECT 1 FROM main.reference g WHERE g.target=w.id AND g.role='claim' AND g.target_rev>w.rev AND g.target_rev<=v.rev)",
    # Selectors that were only made for such a statement can repeat its words.
    "SELECT s.id, s.rev FROM temp.fresh w CROSS JOIN main.identity i ON i.id=w.id AND i.kind='binding' JOIN main.reference f ON f.id=w.id AND f.rev=w.rev AND f.role='selector'"
    " JOIN main.revision s ON s.id=f.target WHERE NOT EXISTS (SELECT 1 FROM main.reference g JOIN main.identity b ON b.id=g.id AND b.kind='binding'"
    f" WHERE g.target=f.target AND g.role='selector' AND {_SEEN})",
)
