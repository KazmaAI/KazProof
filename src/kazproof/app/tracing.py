"""Show what depends on a file, statement or piece of evidence, with the reason for every step."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..domain import records as r
from ..domain.errors import InvalidInput, NotFound
from ..domain.wire import plain
from ..observe.graph import DIRECT, RELATED, Edge, Graph, is_record, path_node
from ..project import Project, load_project
from ..storage.store import Store
from .capture import latest_snapshot, manifest_of
from .outcome import Outcome
from .workspace import open_store


def start_node(store: Store, project: Project, value: str) -> str:
    """`source/path` names a file. Everything else is a record ID."""
    name, sep, path = value.partition("/")
    if sep and name in {s.id for s in project.sources}:
        source = r.named_id("source", name)
        node = path_node(source, path)
        snapshot = latest_snapshot(store, source)
        known = snapshot is not None and path in manifest_of(store, snapshot).by_path()
        if not known and not Graph(store).outgoing(node):
            raise NotFound(f"{path} is neither in the newest snapshot of {name} nor used by a record")
        return node
    if value.startswith("path:"):
        raise InvalidInput("write a file as SOURCE/PATH")
    return store.get(value).id


def title(store: Store, node: str) -> str:
    if node.startswith("path:"):
        return node.partition(":")[2].replace(" ", "/", 1)
    if not is_record(node):
        return "the same text" if node.startswith("text:") else node.partition(":")[2]
    record = store.get(node)
    if record.kind == "selector":
        file = f"{record.source.partition(':')[2]}/{record.path}"
        return f"{file} {record.at}" if record.at else f"{file} {record.key or record.quote or ''}".strip()[:160]  # Half the name of a place names none.
    if record.kind == "occurrence":
        at = record.locator
        return f"{record.source.partition(':')[2]}/{at.label() if at.path else f'{record.path}:{at.start_line}' if at.start_line else record.path}"
    if record.kind == "decision":
        return f"{record.question}: {record.verdict}"
    return getattr(record, "text", None) or getattr(record, "title", None) or getattr(record, "name", node)


def steps(store: Store, edges: tuple[Edge, ...]) -> list[dict[str, Any]]:
    return [{**plain(e), "title": title(store, e.target)} for e in edges]


def uses(config: Path, value: str, *, related: bool = False, limit: int | None = None, state_dir: Path | None = None) -> Outcome:
    if limit is not None and limit < 1:
        raise InvalidInput("--limit expects a positive number")
    project = load_project(config, state_dir=state_dir)
    with open_store(project) as store:
        node = start_node(store, project, value)
        graph = Graph(store)
        found = graph.walk([node], kinds=DIRECT | RELATED if related else DIRECT)
        rows = [{"id": n, "title": title(store, n), "distance": len(edges), "direct": all(e.direct for e in edges),
                 "path": steps(store, edges)} for n, edges in found.items() if edges and is_record(n)]
    lines = [f"{title_line(value)} has {len(rows)} dependents"]
    more = max(0, len(rows) - limit) if limit is not None else 0
    rows = rows[:limit]
    for row in rows:
        lines.append(f"{'  ' * row['distance']}{row['title']}  {row['id']}  {row['path'][-1]['reason']}")
    if more:
        lines.append(f"{more} more with a higher --limit")
    return Outcome("uses", {"start": node, "dependents": rows, **({"more": more} if limit is not None else {})}, lines, suppressed=more)


def title_line(value: str) -> str:
    return value if len(value) < 120 else value[:117] + "..."
