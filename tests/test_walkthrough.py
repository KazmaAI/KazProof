"""Run the walkthrough pages. After a deliberate change of the output, `python tests/test_walkthrough.py --write` updates them."""
from __future__ import annotations

from collections.abc import Iterator
import os
from pathlib import Path
import re
import shlex
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import subprocess
import unittest
from unittest.mock import patch

from support import reference
from support.project import ProjectCase

PAGES = [ROOT / "docs" / name for name in ("WALKTHROUGH.md", "POLICY-CHANGE.md", "SITES.md", "TRANSLATIONS.md")]
BLOCK = re.compile(r"^```(\w+)\n(.*?)^```\n", re.M | re.S)


def edit(root: Path, block: str) -> None:
    """Apply `--- old`, an optional `+++ new`, and single replaced lines."""
    lines = block.splitlines()
    path = root / next(x[4:] for x in lines if x.startswith("--- "))
    target = root / next((x[4:] for x in lines if x.startswith("+++ ")), str(path.relative_to(root)))
    old = "\n".join(x[1:] for x in lines if x.startswith("-") and not x.startswith("---"))
    new = "\n".join(x[1:] for x in lines if x.startswith("+") and not x.startswith("+++"))
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, block
    path.unlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


class WalkthroughTests(ProjectCase):
    def played(self, page: str) -> Iterator[tuple[re.Match, str]]:
        """Each console block with the output that its commands give now."""
        root, count = self.base, 0
        for block in BLOCK.finditer(page):
            kind, body = block.groups()
            if kind == "sh":
                count += 1
                root = reference.copy(self.base / f"copy-{count}", re.search(r"examples/([\w-]+)", body)[1])
            elif kind == "diff":
                edit(root, body)
            elif kind == "console":
                os.chdir(root)
                text = []
                for line in body.splitlines():
                    if line.startswith("$ kazproof "):
                        text.append(f"{line}\n{self.cli(*shlex.split(line[11:]), code=None).rstrip()}\n")
                yield block, "\n".join(text)

    def shown(self, page: Path, least: int) -> None:
        self.addCleanup(os.chdir, os.getcwd())
        self.maxDiff = None
        blocks = 0
        for block, actual in self.played(page.read_text(encoding="utf-8")):
            self.assertEqual(block[2], actual)
            blocks += 1
        self.assertGreaterEqual(blocks, least)

    def test_product_change(self):
        self.shown(PAGES[0], 9)

    def test_policy_change_needs_no_other_program(self):
        with patch.object(subprocess, "Popen", side_effect=AssertionError("a program was started")):
            self.shown(PAGES[1], 7)

    def test_site(self):
        self.shown(PAGES[2], 4)

    def test_translations(self):
        self.shown(PAGES[3], 5)

    def test_examples_are_untouched(self):
        self.assertEqual([str(p) for p in reference.ROOT.parent.rglob(".kazproof")], [])


def write() -> None:
    for page in PAGES:
        rewrite(page)


def rewrite(path: Path) -> None:
    case, here = WalkthroughTests("test_product_change"), os.getcwd()
    case.setUp()
    page, parts, end = path.read_text(encoding="utf-8"), [], 0
    try:
        for block, actual in case.played(page):
            parts += [page[end:block.start()], f"```console\n{actual}```\n"]
            end = block.end()
    finally:
        os.chdir(here)
        case.doCleanups()
    path.write_text("".join(parts) + page[end:], encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write() if sys.argv[1:] == ["--write"] else unittest.main()
