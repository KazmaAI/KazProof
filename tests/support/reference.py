"""Run the scenarios of the Sample Help reference workspace. Expected results come from its hand-written manifest."""
from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path
import re
import shutil
import tomllib
from typing import Any

from kazproof.domain import records as r
from kazproof.project import load_project
from kazproof.storage.store import Store

TESTS = Path(__file__).resolve().parents[1]
ROOT = TESTS.parent / "examples" / "sample-help"


def scenarios() -> list[dict[str, Any]]:
    return tomllib.loads((TESTS / "fixtures" / "sample-help-scenarios.toml").read_text(encoding="utf-8"))["scenario"]


def copy(target: Path, example: str = "sample-help") -> Path:
    shutil.copytree(ROOT.parent / example, target, ignore=shutil.ignore_patterns(".kazproof"))
    return target


def apply(root: Path, scenario: Mapping[str, Any]) -> None:
    for item in scenario.get("replace", ()):
        path = root / item["file"]
        text = path.read_text(encoding="utf-8")
        assert text.count(item["old"]) == 1, f"{scenario['name']}: {item['old']} appears {text.count(item['old'])} times"
        path.write_text(text.replace(item["old"], item["new"]), encoding="utf-8", newline="\n")
    for item in scenario.get("write", ()):
        path = root / item["file"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(item["text"], encoding="utf-8", newline="\n")
    for item in scenario.get("move", ()):
        (root / item["to"]).parent.mkdir(parents=True, exist_ok=True)
        (root / item["from"]).rename(root / item["to"])
    for name in scenario.get("delete", ()):
        path = root / name
        shutil.rmtree(path) if path.is_dir() else path.unlink()


def effects(report: Mapping[str, Any]) -> set[tuple[str, ...]]:
    """Report rows in the notation of the manifest."""
    found = set()
    for row in report["direct"]:
        after = {"stale": "review", "gone": "gone"}.get(row["state"], row["after"])
        path = re.sub(r":\d+(-\d+)?$", "", row["place"])
        found.add((row["claim"].partition(":")[2], f"{row['source']}/{path}", row["question"], str(row["before"]), after))
    return found


def expected(scenario: Mapping[str, Any]) -> set[tuple[str, ...]]:
    return {tuple(line.split()) for line in scenario["effects"]}


def gaps(report: Mapping[str, Any]) -> set[str]:
    return {f"{x['source']}/{x['path']} {x['name'] if x['entity'] in ('key', 'symbol') else x['entity']}" for x in report["gaps"]}


def state(config: Path) -> dict[str, Any]:
    """Current records without the times and run numbers that differ between two equal evaluations."""
    result = {}
    with Store.open(load_project(config).state, readonly=True) as store:
        assert store.problems() == []
        for kind in ("occurrence", "evidence", "decision", "finding", "packet"):
            for item in store.heads(kind):
                data = json.loads(r.dump(item))
                for name in ("decided_at", "run", "ordinal"):
                    data.pop(name, None)
                result[item.id] = data
    return result
