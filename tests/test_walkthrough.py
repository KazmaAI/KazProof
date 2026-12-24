"""Run the walkthrough pages. After a deliberate change of the output, `python tests/test_walkthrough.py --write` updates them."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import sys
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

import subprocess
import unittest
from unittest.mock import patch

from kazproof.sources import fetch
from kazproof.storage import store as storage
from support import reference, reported
from support.project import GIT, ProjectCase

PAGES = [ROOT / "docs" / name for name in ("WALKTHROUGH.md", "POLICY-CHANGE.md", "SITES.md", "TRANSLATIONS.md", "LIVE.md", "RELEASE.md", "REPORTS.md", "BACKLOG.md", "ASSISTANCE.md", "AGENT-ACCESS.md", "CHECKS.md", "CONNECTORS.md", "TEAM.md", "FILES.md")]
# What another day or another run changes: dates of captures, baselines and approvals, and digests over them.
DAILY = {r"(?m)(?<=the capture of )[\d-]{10}|(?<= since )[\d-]{10}(?=, 0 days)|(?<=^since )[\d-]{10}|(?<= by )(\w+ on )[\d-]{10}": r"\g<1>2027-07-01", r"(?<= USD until )[\d-]{10}": "2027-08-31", r"(?m)^[\d-]{10}T[\d:]{8}Z(?=  )|(?<=  known until )[\d-]{10}T[\d:]{8}Z|(?<=  listed )[\d-]{10}T[\d:]{8}Z|(?<=  made )[\d-]{10}T[\d:]{8}Z": "2027-07-01T09:00:00Z", r"(?m)^(manifest +)[0-9a-f]{64}": r"\g<1>" + "e0b9" * 16}
FROZEN = ("5a1f386ccfcd045bea6e1dca", "91c07d35be2246f8a03d61b2", "d84b20f6715a9cce3f0e7a18", "2e6f9b1047cd83a5f1b2906c")  # stand for the baselines of a page, in their order
UNTIL = re.compile(r"(?<=--until )\S+")
ELSEWHERE = "/home/kim/wiki/"  # The reader of a page moves this folder out of the project.
BLOCK = re.compile(r"^```(\w+)\n(.*?)^```\n", re.M | re.S)
DAY = re.compile(r"^<!-- (\d{4}-\d\d-\d\d) -->$", re.M)  # A page with such marks is played on these days.


def edit(root: Path, block: str) -> None:
    """For each file apply `--- old`, an optional `+++ new`, and single replaced lines."""
    if len(files := re.split(r"(?m)^(?=--- )", block)) > 2:
        for part in files[1:]:
            edit(root, part)
        return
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
        known, until = {}, []
        later = f"{date.today() + timedelta(days=30)}T00:00:00Z"
        days = [(m.start(), datetime.fromisoformat(f"{m[1]}T09:00:00+00:00")) for m in DAY.finditer(page)]
        if days:
            calendar = patch.object(storage, "datetime", wraps=datetime)
            clock = calendar.start()
            self.addCleanup(calendar.stop)
        for block in BLOCK.finditer(page):
            if days:
                clock.now.side_effect = lambda zone, now=max(x for x in days if x[0] < block.start())[1]: now
            kind, body = block.groups()
            if here:
                body = body.replace(place, here)
            if kind == "sh" and "http.server" in body:
                here = self.serve(root / body.split()[-1])
            elif kind == "toml" and body.startswith("# ../"):
                text = re.sub(r'(?m)^until = .*$', f'until = "{date.today() + timedelta(days=30)}"', body)  # The page names a day that will pass.
                for shown_path, real in {"/usr/bin/python3": sys.executable, "/home/kim/reader.py": str(ROOT / "examples" / "assisted" / "reader.py")}.items():
                    text = text.replace(json.dumps(shown_path), json.dumps(real))
                text = text.replace(ELSEWHERE, f"{self.base.as_posix()}/wiki/")
                (root / body.split()[1]).write_text(text, encoding="utf-8")
            elif kind == "sh" and "examples/" in body:
                count += 1
                root = reference.copy(self.base / f"copy-{count}", re.search(r"examples/([\w-]+)", body)[1])
                if (root / "wiki").is_dir():
                    (root / "wiki").rename(self.base / "wiki")
            elif kind == "diff":
                edit(root, body.replace(ELSEWHERE, "../wiki/"))
            elif kind == "console":
                os.chdir(root)
                text, until = [], ([] if days else UNTIL.findall(body) or until)
                for line in body.splitlines():
                    if line.startswith("$ kazproof "):
                        # A refusal is a part of the story. An unexpected one differs from the page.
                        asked = re.sub(r"\$\(git ([^)]*)\)", lambda m: self.git(root, *m[1].split()), line[11:])
                        out = self.cli(*shlex.split(asked if days else UNTIL.sub(later, asked)), code=(0, 1, 2, 3))
                        text.append(f"{line}\n{(out + self.stderr).rstrip()}\n")
                    elif line.startswith("$ git "):  # with a fixed author and time, so that commits have the same names every day
                        text.append(f"{line}\n{self.git(root, *shlex.split(line[6:]))}".rstrip() + "\n")
                    elif line.startswith("$ mv "):
                        old, new = shlex.split(line[5:])
                        (root / old).rename(root / new)
                        text.append(f"{line}\n")
                    elif line.startswith("$ python "):
                        with patch.object(sys, "argv", shlex.split(line[9:])):
                            runpy.run_path(str(root / sys.argv[0]), run_name="__main__")
                        text.append(f"{line}\n")
                reported.reconcile(self, root / "project.toml")
                shown = "\n".join(text).replace(here or place, place)
                shown = shown.replace(later, until[0]) if until else shown
                for pattern, steady in () if days else DAILY.items():
                    shown = re.sub(pattern, steady, shown)
                shown = re.sub(r"(?<=baseline:)[0-9a-f]{24}", lambda m: known.setdefault(m[0], FROZEN[min(len(known), len(FROZEN) - 1)]), shown)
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

    def test_backlog(self):
        self.shown(PAGES[7], 9)

    def test_assistance(self):
        self.shown(PAGES[8], 6)

    def test_agent_access(self):
        self.shown(PAGES[9], 5)

    @unittest.skipUnless(GIT, "needs git")
    def test_checks_of_changes(self):
        self.shown(PAGES[10], 6)

    def test_connectors(self):
        self.shown(PAGES[11], 6)

    def test_team(self):
        self.shown(PAGES[12], 5)

    def test_files_without_lines(self):
        self.shown(PAGES[13], 4)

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
