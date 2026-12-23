"""Run the labelled collections and the examples again and again, each time with another order of Python's sets, and compare the exact results.

    python tools/reproduce.py --runs 8
    python tools/reproduce.py --show "sample-help audit" --seed 3

After a deliberate change of the rules, raise the VERSION of their module and run it with --record. A workspace reads and compares again
only what an older version of the rules had read, so a change without a new version would leave old results standing.
"""
from __future__ import annotations

import argparse
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import random
import re
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

EXAMPLES = ("sample-help", "policy-change", "published-help", "translated-help")
RECORD = ROOT / "tests" / "fixtures" / "results.json"
COMMANDS = ("init", "snapshot", "extract", "compare", "site", "translations", "inventory", "audit", "review list", "watch", "statements", "sources", "runs")


class Noon(datetime):
    """The same time for every run."""

    @classmethod
    def now(cls, tz=None):
        return datetime(2027, 7, 2, 12, tzinfo=timezone.utc)


def labelled() -> Iterator[tuple[str, str]]:
    from kazproof.evidence.stated import Glossary, read_page
    from kazproof.extract.documents import read as document
    from support import collections, programs, site, translation
    read = lambda path: tomllib.loads(path.read_text(encoding="utf-8"))  # noqa: E731
    for examine, names in ((translation.examined, "translations"), (translation.catalogs, "catalogs"), (site.examined, "sites")):
        for path in sorted(collections.FIXTURES.glob(f"{names}*.toml")):
            yield path.stem, "\n".join("\n  ".join([case["name"], *site.told(examine(case))]) for case in read(path)["case"])
    for path in sorted(collections.FIXTURES.glob("comparison*.toml")):
        result = collections.differences(path.name)[2]
        yield path.stem, "\n".join([*map(repr, result.relations), *(repr([p.id for p in x]) for x in (result.unmatched, result.uncovered, *result.duplicates))])
    for path in sorted(collections.FIXTURES.glob("statements*.toml")):
        yield path.stem, "\n".join(repr([x.claim for x in read_page(document(row["text"].encode(), "text/markdown", "a.md"), tag, Glossary(()), "sample").items]) for tag, rows in read(path).items() for row in rows)
    known = programs.fixtures()
    for path in sorted(collections.FIXTURES.glob("programs*.toml")):
        yield path.stem, "\n".join(repr(programs.said(x["text"], x.get("lang", "en"), known)) for x in read(path).get("sentence", ()))


def guessed() -> Iterator[tuple[str, str]]:
    """Random texts of known words. Many of them fit several others equally well."""
    from kazproof.compare.documents import match
    from kazproof.compare.published import Unit
    from kazproof.compare.translated import Version, compare
    from kazproof.compare.matching import Passage
    from kazproof.extract.languages import language
    chance = random.Random(1)
    arabic = {word: names for word, names in language("ar").meanings.items() if len(names) > 1}
    texts, statements = [], []
    near = {word: [w for w in sorted(arabic) if {*arabic[w]} & {*names}] for word, names in arabic.items()}
    crowded = [w for w in sorted(arabic) if len(near[w]) > 5]
    for _ in range(600):
        several = [w for start in chance.sample(crowded, 3) for w in near[start]]
        rows = [[chance.choice(several) for _ in range(chance.randrange(3, 9))] for _ in range(4)]
        pages = " ".join(" ".join(chance.choice(arabic[w]) for w in row).capitalize() + "." for row in rows[:3]), " ".join(" ".join(row) + "." for row in chance.sample(rows, 3))
        found = compare(*(Version(tag, [Unit("paragraph", x, x, 1, 0, end=len(x))]) for tag, x in zip(("en", "ar"), pages)))
        texts += [f"{p.severity} {p.kind} {p.told}" for p in found.points]
    yield "random versions", "\n".join(texts)
    few = sorted({name for names in arabic.values() for name in names})[:9]
    for number in range(900):
        statements.append(Passage(f"{number:03}", "policy" if number % 2 else "help", f"{number % 30}.md", " ".join(chance.sample(few, chance.randrange(3, 7))) + f" {chance.randrange(3, 9)} days.", "en", place=number))
    result = match([p for p in statements if p.source == "policy"], [p for p in statements if p.source == "help"], "2027-07-02T00:00:00Z")
    yield "random statements", "\n".join(f"{x.kind} {x.score} {x.governing and x.governing.id} {x.other and x.other.id} {x.differences}" for x in result.relations)


def played(name: str) -> Iterator[tuple[str, str]]:
    """What every command of an example says, and all events of the state that they leave."""
    from kazproof.interfaces.cli import main as command
    from support import reference
    with tempfile.TemporaryDirectory() as temp:
        root = reference.copy(Path(temp).resolve() / name, name)
        for word in COMMANDS:
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                try:
                    code = command([*word.split(), str(root / "project.toml"), "--json"])
                except SystemExit as stop:
                    code = stop.code
            yield f"{name} {word}", f"{code}\n{re.sub(re.escape(json.dumps(str(root))[1:-1]), 'ROOT', out.getvalue())}"
        with closing(sqlite3.connect(f"file:{next(root.rglob('kazproof.sqlite3')).as_posix()}?mode=ro", uri=True)) as state:
            yield f"{name} state", "\n".join(map(repr, state.execute("SELECT * FROM event ORDER BY 1")))


def everything() -> Iterator[tuple[str, str]]:
    from kazproof.storage import blobs, database, store
    yield from labelled()
    yield from guessed()
    with patch.object(store, "datetime", Noon), patch.object(database, "SYNCHRONOUS", "OFF"), patch.object(blobs.os, "fsync", lambda handle: None):
        for name in EXAMPLES:
            yield from played(name)


def rules() -> str:
    """Versions of everything that reads and compares."""
    from kazproof.evidence import assess, stated
    return f"{assess.ENGINE} {stated.VERSION}"


def record(found: dict[str, list]) -> dict[str, object]:
    """The labelled collections with a digest of their text and of the result."""
    known = {p.stem: hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in RECORD.parent.glob("*.toml")}
    return {"rules": rules(), "results": {name: [known[name], x[1]] for name, x in sorted(found.items()) if name in known}}


def digests(seed: int) -> dict[str, list]:
    """Length and digest of every result, computed by a process of its own."""
    done = subprocess.run([sys.executable, "-B", __file__, "--digests"], env={**os.environ, "PYTHONHASHSEED": str(seed)}, capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise RuntimeError(done.stderr)
    return json.loads(done.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=4)
    parser.add_argument("--seed", type=int, default=1, help="the first of the hash seeds")
    parser.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument("--show", metavar="NAME", help="print one result as it is with --seed")
    parser.add_argument("--record", action="store_true", help="keep the results of the labelled collections for this version of the rules")
    parser.add_argument("--digests", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.digests:
        json.dump({name: [len(text), hashlib.sha256(text.encode()).hexdigest()] for name, text in everything()}, sys.stdout)
        return 0
    if args.show:
        if os.environ.get("PYTHONHASHSEED") != str(args.seed):
            return subprocess.run([sys.executable, "-B", *sys.argv], env={**os.environ, "PYTHONHASHSEED": str(args.seed)}).returncode
        print("\n".join(text for name, text in everything() if name == args.show))
        return 0
    if args.record:
        RECORD.write_text(json.dumps(record(digests(args.seed)), indent=1) + "\n", encoding="utf-8", newline="\n")
        return 0
    seeds = range(args.seed, args.seed + args.runs)
    with ThreadPoolExecutor(args.jobs) as pool:
        found = list(pool.map(digests, seeds))
    wrong = {name: [seed for seed, x in zip(seeds, found) if x[name] != found[0][name]] for name in found[0]}
    for name, others in wrong.items():
        if others:
            print(f"{name} differs between hash seed {args.seed} and {others[0]}")
    print(f"{len(wrong)} results, {sum(map(bool, wrong.values()))} depend on the order of sets, {args.runs} runs")
    return 1 if any(wrong.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
