"""A connector for the invented system, started as a program: `python connected.py STATE`. The state is a file that holds what happened in it."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.sources.connector import Page, Request, serve, write_page
from support.world import World


def save(world: World, path: Path, **behavior: object) -> None:
    """`behavior` tells the program what to do wrong."""
    path.write_text(json.dumps({"options": {k: getattr(world, k) for k in ("size", "full_content", "names_hidden", "changes", "stable")}, "events": world.events,
                                "denied": sorted(world.denied), "oldest": world.oldest, **behavior}), encoding="utf-8")


def load(told: dict) -> World:
    world = World(**told["options"])
    for ident, text, more in told["events"]:
        world.put(ident, text, **{k: tuple(v) if isinstance(v, list) else v for k, v in more.items()})
    world.denied, world.oldest = set(told["denied"]), told["oldest"]
    for ident in told.get("lost", ()):  # It vanished, and the system never says so.
        del world.documents[ident]
        world.log = [x for x in world.log if x[1] != ident]
    return world


def export(world: World, folder: Path, prefix: str, ask: str = "full", cursor: str | None = None, scope: str = "help", at: str | None = None) -> str | None:
    """Write the pages of one pass as files. Returns where the next changes begin."""
    folder.mkdir(parents=True, exist_ok=True)
    number = 0
    while True:
        page = world(Request(scope, ask, cursor=cursor))
        number += 1
        if at is not None:
            page = Page(**{**{k: getattr(page, k) for k in page.__dataclass_fields__}, "at": at})
        (folder / f"{prefix}-{number}.json").write_bytes(write_page(page))
        if page.next is None:
            return page.resume
        cursor = page.next


def main() -> None:
    state = Path(sys.argv[1])
    told = json.loads(state.read_text(encoding="utf-8"))
    asked = state.with_suffix(".asked")
    number = len(asked.read_text(encoding="utf-8").splitlines()) if asked.exists() else 0
    with asked.open("a", encoding="utf-8") as out:
        out.write(f"{number}\n")
    if wanted := told.get("key"):
        if os.environ.get(wanted) != "invented":
            sys.exit("the key is wrong")
    time.sleep(told.get("sleep", 0))
    if number in told.get("fails", ()):
        sys.exit("the network is away")
    if number in told.get("busy", {}).values():
        serve(lambda x: Page(x.scope, x.ask, x.cursor, error="busy", retry_after=told["busy"]["seconds"]))
    elif told.get("says"):
        sys.stdin.buffer.read()
        sys.stdout.write(told["says"])
    else:
        serve(load(told))


if __name__ == "__main__":
    main()
