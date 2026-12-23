"""Run the walkthrough pages. After a deliberate change of the output, `python tests/test_walkthrough.py --write` updates them."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import shlex
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import subprocess
import unittest
from unittest.mock import patch

from kazproof.sources import fetch
from support import reference, reported
from support.project import ProjectCase

PAGES = [ROOT / "docs" / name for name in ("WALKTHROUGH.md", "POLICY-CHANGE.md", "SITES.md", "TRANSLATIONS.md", "LIVE.md", "RELEASE.md", "REPORTS.md")]
# What another day or another run changes: dates of captures and baselines, and digests over them.
DAILY = {r"(?m)(?<=the capture of )[\d-]{10}|(?<=^since )[\d-]{10}": "2027-07-01", r"(?<=baseline:)[0-9a-f]{24}": "5a1f386ccfcd045bea6e1dca", r"(?<=manifest    )[0-9a-f]{64}": "e0b9" * 16}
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


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_: object) -> None:
        pass


class WalkthroughTests(ProjectCase):
    def serve(self, folder: Path) -> str:
        """The command `python -m http.server`, at a free port."""
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(folder)))
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        pause = patch.object(fetch, "PAUSE", 0.0)
        pause.start()
        for clean in (server.server_close, server.shutdown, pause.stop):
            self.addCleanup(clean)
        return f"127.0.0.1:{server.server_address[1]}"

    def played(self, page: str) -> Iterator[tuple[re.Match, str]]:
        """Each console block with the output that its commands give now."""
        root, count, place, here = self.base, 0, "127.0.0.1:8000", ""
        for block in BLOCK.finditer(page):
            kind, body = block.groups()
            if here:
                body = body.replace(place, here)
            if kind == "sh" and "http.server" in body:
                here = self.serve(root / body.split()[-1])
            elif kind == "toml" and body.startswith("# ../"):
                text = re.sub(r'(?m)^until = .*$', f'until = "{date.today() + timedelta(days=30)}"', body)  # The page names a day that will pass.
                (root / body.split()[1]).write_text(text, encoding="utf-8")
            elif kind == "sh" and "examples/" in body:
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
                        self.assertEqual(self.stderr, "", line)
                reported.reconcile(self, root / "project.toml")
                shown = "\n".join(text).replace(here or place, place)
                for pattern, steady in DAILY.items():
                    shown = re.sub(pattern, steady, shown)
                yield block, shown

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

    def test_published_site(self):
        self.shown(PAGES[4], 4)

    def test_release(self):
        self.shown(PAGES[5], 7)

    def test_reports(self):
        self.shown(PAGES[6], 5)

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
