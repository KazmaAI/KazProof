"""Programs of the fixtures: as the static reader sees them, as running them shows them, and what labelled text says about them."""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable
import contextlib
import importlib
import io
from pathlib import Path
import random
import shlex
import sys
import tomllib
from typing import Any

from kazproof.compare.usage import judge
from kazproof.evidence.interface import Interface
from kazproof.evidence.stated import Glossary, passage_of, read_page
from kazproof.extract.commands import check, lines, program_of
from kazproof.extract.documents import read
from kazproof.extract.interface import Program
from kazproof.extract.symbolic import First
from support.views import view

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / "tests/fixtures/programs"
NAMES = ("records", "parcels", "ferry")


def faces(files: dict[str, str]) -> Interface:
    return view(files).interface()


def source(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8") for p in sorted(folder.rglob("*")) if p.is_file() and p.suffix in (".py", ".toml", ".json")}


def fixtures() -> list[Interface]:
    return [faces(source(FOLDER / name)) for name in NAMES]


# Labels ----------------------------------------------------------------------------------------------------

def said(text: str, tag: str, known: list[Interface]) -> list[tuple[str, str, str, str]]:
    """Statement, key, state and reason of everything a page says about these programs."""
    document = read(text.encode("utf-8"), "text/markdown", "page.md")
    page, plain, result = read_page(document, tag, Glossary(()), "p"), Glossary(()), []
    items = [(i.claim, bisect_right([b.start for b in document.blocks], i.statement.start) - 1) for i in page.items]
    for face in known:
        for claim, links in face.page(document, items):
            for link in links:
                found = face.describe(link.key) if link.form == "interface" else face.try_command(link.key)
                judgment = judge(passage_of("c", claim, plain, source="", path=""), found.observed) if found.observed is not None else None
                result.append((claim.text, link.key, judgment.state if judgment else found.status, judgment.reason if judgment else found.detail))
    return result


def sentence_state(rows: list[tuple[str, str, str, str]]) -> str:
    states = {x[2] for x in rows}
    return "none" if not states else "no" if "disagrees" in states else "yes" if "agrees" in states else "open"


def command_state(text: str, known: list[Interface]) -> tuple[str, str]:
    every = [p for face in known for p in face.programs]
    checks = [check(line, *found) for line in lines(text) if (found := program_of(line, every))]
    if not checks:
        return "none", ""
    worst = max((c.state for c in checks), key=["accepted", "open", "refused"].index)
    return {"refused": "no", "open": "open", "accepted": "yes"}[worst], "; ".join(x for c in checks for x in (*c.problems, *c.open))


def differences(name: str) -> tuple[list[str], int]:
    """Labels that the rules miss, and the number of labels."""
    data, known, missed = tomllib.loads((ROOT / "tests/fixtures" / name).read_text(encoding="utf-8")), fixtures(), []
    for case in data["command"]:
        state, why = command_state(case["text"], known)
        if state != case["is"] or case.get("because", "") not in why:
            missed.append(f"{case['text']}: {state} instead of {case['is']}. {why}")
    for case in data["sentence"]:
        rows = said(f"# {case['about']}\n\n{case['text']}\n", case.get("lang", "en"), known)
        state, why = sentence_state(rows), "; ".join(x[3] for x in rows if x[2] != "agrees")
        if state != case["is"] or state != "yes" and case.get("because", "") not in why:
            missed.append(f"{case['about']}: {case['text']}: {state} instead of {case['is']}. {why}")
    return missed, len(data["command"]) + len(data["sentence"])


# The real parser -------------------------------------------------------------------------------------------

class _Stop(Exception):
    pass


def captured(run: Callable[[], Any]) -> argparse.ArgumentParser:
    """The parser that a program builds when it starts. It never gets to do anything else."""
    seen, original = [], argparse.ArgumentParser.parse_known_args

    def grab(self: argparse.ArgumentParser, *_: Any, **__: Any) -> Any:
        seen.append(self)
        raise _Stop
    argparse.ArgumentParser.parse_known_args = grab
    try:
        run()
    except _Stop:
        pass
    finally:
        argparse.ArgumentParser.parse_known_args = original
    return seen[0]


def fixture_parser(folder: Path, module: str, function: str) -> argparse.ArgumentParser:
    """Import a program of the fixtures and let it build its parser."""
    before, kept = set(sys.modules), sys.dont_write_bytecode
    sys.path.insert(0, str(folder))
    sys.dont_write_bytecode = True
    try:
        return getattr(importlib.import_module(module), function)()
    finally:
        sys.path.remove(str(folder))
        sys.dont_write_bytecode = kept
        for name in set(sys.modules) - before:
            if str(getattr(sys.modules[name], "__file__", "") or "").startswith(str(folder)):
                del sys.modules[name]


def built(parser: argparse.ArgumentParser, path: tuple[str, ...] = ()) -> dict[tuple[str, ...], dict[str, Any]]:
    """Names, requirement, choices and default of every option by command."""
    result: dict[tuple[str, ...], dict[str, Any]] = {path: {}}
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, inner in {id(p): (n, p) for n, p in reversed(action.choices.items())}.values():
                result |= built(inner, (*path, name))
            continue
        result[path][action.dest] = (tuple(sorted(action.option_strings)), action.required if action.option_strings else None,
                                     tuple(map(str, action.choices)) if action.choices is not None else None,
                                     None if action.default in (None, argparse.SUPPRESS, False) else str(action.default))
    return result


def static(program: Program) -> dict[tuple[str, ...], dict[str, Any]]:
    """The same from the source. A default that starts with an environment variable counts as if that was not set."""
    def default(value: Any) -> str | None:
        value = value.values[-1] if isinstance(value, First) else value
        return None if value in (None, False) else str(value)
    return {tuple(x.name for x in c.chain[1:]): {
        o.dest: (tuple(sorted((*o.names, *o.off))), o.required if o.names else None, tuple(map(str, o.choices)) if o.choices is not None else None,
                 default(o.default)) for o in c.options} for c in program.commands}


def _words(parser: argparse.ArgumentParser, rng: random.Random) -> list[str]:
    """A command line that is mostly right."""
    actions = parser._actions
    inner = next((a for a in actions if isinstance(a, argparse._SubParsersAction)), None)
    options = [a for a in actions if a.option_strings and (a.dest not in ("help", "version") or rng.random() < 0.02)]

    def value(action: argparse.Action) -> str:
        if action.choices is not None:
            return rng.choice([*map(str, action.choices)] + ["zzz"] * (rng.random() < 0.3))
        return rng.choice(["1", "7", "07", "-3", "x", "3.5"] if action.type is int else ["1", "2.5", "x", "1e3"] if action.type is float else ["out.csv", "a b", "7", "-", "list"])
    parts = []
    for action in options:
        if not (action.required and rng.random() < 0.9 or rng.random() < 0.25):
            continue
        name = rng.choice(action.option_strings)
        if name.startswith("--") and rng.random() < 0.15:
            name = name[:rng.randint(4, len(name))]
        name += "s" if rng.random() < 0.04 else ""
        if action.nargs == 0:
            parts.append([name] if rng.random() < 0.96 else [name + "=1"])
            continue
        given, style = value(action), rng.random()
        parts.append([f"{name}={given}"] if style < 0.3 and name.startswith("--") else [name + given] if style < 0.4 and not name.startswith("--") else [name, given] if style < 0.95 else [name])
    for action in actions:
        if action.option_strings or action is inner:
            continue
        low, high = {None: (1, 1), "?": (0, 1), "*": (0, 3), "+": (1, 3)}.get(action.nargs, (0, 2))
        parts += [[value(action)] for _ in range(max(0, rng.randint(low, high) + (rng.random() < 0.05) - (rng.random() < 0.05)))]
    rng.shuffle(parts)
    result = [w for part in parts for w in part]
    if inner is not None:
        name = rng.choice([*inner.choices] + ["nope"] * (rng.random() < 0.2))
        result += [name, *(_words(inner.choices[name], rng) if name in inner.choices else [])]
    return result


def _loses_words() -> bool:
    """Whether this argparse forgets a word that can be left out if an option stands before it. Early releases of Python 3.11 do, and later ones take it."""
    trial = argparse.ArgumentParser(add_help=False)
    trial.add_argument("first")
    trial.add_argument("second", nargs="?")
    trial.add_argument("--option")
    return bool(trial.parse_known_args(["a", "--option=1", "b"])[1])


def attempts(parser: argparse.ArgumentParser, program: Program, number: int, seed: int, parse: Callable[..., Any] = argparse.ArgumentParser.parse_args) -> tuple[Counter[str], list[str]]:
    """Random command lines for the real parser and for the static check. Returns totals and commands that only one of them accepts. `parse` is how the program uses its parser."""
    rng, totals, unlike, loses = random.Random(seed), Counter(), [], _loses_words()
    for _ in range(number):
        words = _words(parser, rng)
        text = " ".join([program.root.name, *map(shlex.quote, words)])
        said = io.StringIO()
        try:
            with contextlib.redirect_stderr(said), contextlib.redirect_stdout(io.StringIO()):
                parse(parser, words)
            real = "accepted"
        except SystemExit as stop:
            real = "refused" if stop.code else "accepted"
        line = lines(text)[0]
        found = check(line, *program_of(line, [program]))
        totals[f"{real}, {found.state}"] += 1
        if found.state != real and not (loses and real == "refused" and "unrecognized arguments" in said.getvalue()):
            unlike.append(f"{text}: {real} by the parser, {found.state} here: {'; '.join([*found.problems, *found.open])}")
    return totals, unlike
