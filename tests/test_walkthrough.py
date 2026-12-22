"""Run docs/WALKTHROUGH.md. After a deliberate change of the output, `python tests/test_walkthrough.py --write` updates the page."""
from __future__ import annotations

from collections.abc import Iterator
import os
from pathlib import Path
import re
import shlex
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import unittest

from support import reference
from support.project import ProjectCase

PAGE = ROOT / "docs" / "WALKTHROUGH.md"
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
                root = reference.copy(self.base / f"copy-{count}")
            elif kind == "diff":
                edit(root, body)
            elif kind == "console":
                os.chdir(root)
                text = []
                for line in body.splitlines():
                    if line.startswith("$ kazproof "):
                        text.append(f"{line}\n{self.cli(*shlex.split(line[11:]), code=None).rstrip()}\n")
                yield block, "\n".join(text)

    def test_page_shows_the_real_output(self):
        self.addCleanup(os.chdir, os.getcwd())
        self.maxDiff = None
        blocks = 0
        for block, actual in self.played(PAGE.read_text(encoding="utf-8")):
            self.assertEqual(block[2], actual)
            blocks += 1
        self.assertGreater(blocks, 8)

    def test_example_is_untouched(self):
        self.assertFalse((reference.ROOT / ".kazproof").exists())


def write() -> None:
    case, here = WalkthroughTests("test_page_shows_the_real_output"), os.getcwd()
    case.setUp()
    page, parts, end = PAGE.read_text(encoding="utf-8"), [], 0
    try:
        for block, actual in case.played(page):
            parts += [page[end:block.start()], f"```console\n{actual}```\n"]
            end = block.end()
    finally:
        os.chdir(here)
        case.doCleanups()
    PAGE.write_text("".join(parts) + page[end:], encoding="utf-8", newline="\n")


if __name__ == "__main__":
    write() if sys.argv[1:] == ["--write"] else unittest.main()
