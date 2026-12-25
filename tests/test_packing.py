"""Every check of a release has to refuse a release that is wrong in this way."""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests"), str(ROOT / "tools")]

import guide
import release

VERSION = "9.9.9"
INFO = f"kazproof-{VERSION}.dist-info/"
HEAD = f"Metadata-Version: 2.4\nName: kazproof\nVersion: {VERSION}\nClassifier: Private :: Do Not Upload\nRequires-Python: >=3.11\n\n# KazProof\nRequires-Dist: is only a word here\n"


class ReleaseCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.code = {"kazproof/__init__.py": b"import json\n\nfrom .app import skills\nfrom kazproof import domain\n", "kazproof/app/skill/SKILL.md": b"# Skill\n"}
        self.head = HEAD
        self.guides = {"docs/README.md": b"# Guides\n\n[Begin](FIRST.md#1-a-kazproof-new) with [samples](../examples/one) [below](#guides)\n", "docs/FIRST.md": b"# First\n\n```sh\n# no heading\n```\n\n## 1. A `kazproof new`\n", "examples/one/project.toml": b"schema = 1\n"}
        people = patch.object(release, "people", return_value={"Robin Doe"})
        people.start()
        self.addCleanup(people.stop)

    def wheel(self) -> dict[str, bytes]:
        held = {**self.code, INFO + "METADATA": self.head.encode(), INFO + "WHEEL": b"Wheel-Version: 1.0\n", INFO + "entry_points.txt": b"", INFO + "top_level.txt": b"kazproof\n"}
        rows = [f"{n},sha256={base64.urlsafe_b64encode(hashlib.sha256(d).digest()).rstrip(b'=').decode()},{len(d)}" for n, d in held.items()]
        return {**held, INFO + "RECORD": "\n".join([*rows, INFO + "RECORD,,"]).encode()}

    def make(self, wheel: dict[str, bytes] | None = None) -> dict:
        files = {f"kazproof-{VERSION}-py3-none-any.whl": release.archive(wheel or self.wheel(), 1_800_000_000), f"kazproof-{VERSION}-guides.zip": release.archive(self.guides, 1_800_000_000)}
        self.about = {"version": VERSION, "commit": "0" * 40, "files": {n: {"bytes": len(d), "sha256": release.sha256(d)} for n, d in files.items()}}
        files[release.ABOUT] = json.dumps(self.about).encode()
        files[release.SUMS] = "".join(f"{release.sha256(d)}  {n}\n" for n, d in files.items()).encode()
        for name, data in files.items():
            (self.folder / name).write_bytes(data)
        return self.about

    def refused(self, action, words: str) -> None:
        with self.assertRaisesRegex(release.Failure, words):
            action(self.folder, self.make())


class ContentTests(ReleaseCase):
    def test_a_sound_release(self):
        about = self.make()
        self.assertEqual(release.sums(self.folder), about)
        self.assertIn("2 files", release.package(self.folder, about))
        self.assertIn("3 links", release.guides(self.folder, about))
        self.assertIn("files read", release.private(self.folder, about))
        self.assertIn("not compared", release.origin(self.folder, about))

    def test_checksums(self):
        for change, words in ((lambda: (self.folder / "note.txt").write_text("x"), "differ in"), (lambda: (self.folder / release.ABOUT).unlink(), "differ in"), (lambda: next(self.folder.glob("*.whl")).write_bytes(b"x"), "other content")):
            with self.subTest(words):
                for old in self.folder.iterdir():
                    old.unlink()
                self.make()
                change()
                with self.assertRaisesRegex(release.Failure, words):
                    release.sums(self.folder)

    def test_a_description_of_other_files(self):
        about = self.make()
        about["files"][f"kazproof-{VERSION}-guides.zip"]["sha256"] = "0" * 64
        data = json.dumps(about).encode()
        (self.folder / release.ABOUT).write_bytes(data)
        lines = [x for x in (self.folder / release.SUMS).read_text().splitlines() if release.ABOUT not in x]
        (self.folder / release.SUMS).write_text("\n".join([*lines, f"{release.sha256(data)}  {release.ABOUT}"]) + "\n")
        with self.assertRaisesRegex(release.Failure, "release.json and SHA256SUMS differ"):
            release.sums(self.folder)

    def test_what_does_not_belong_into_the_package(self):
        for name in ("kazproof/notes.txt", "kazproof/report.md", "tests/test_a.py", INFO + "direct_url.json"):
            with self.subTest(name):
                self.code[name] = b""
                self.refused(release.package, "the package holds")
                del self.code[name]

    def test_other_packages(self):
        self.head = HEAD.replace("\n\n", "\nRequires-Dist: requests\n\n", 1)
        self.refused(release.package, "needs other packages")
        self.head = HEAD
        for line in (b"import requests\n", b"def f():\n    from yaml import load\n"):
            self.code["kazproof/more.py"] = line
            self.refused(release.package, "more.py imports")

    def test_a_package_that_could_be_published(self):
        self.head = HEAD.replace("Classifier: Private :: Do Not Upload\n", "")
        self.refused(release.package, "public index")

    def test_another_version(self):
        self.head = HEAD.replace(VERSION, "9.9.8")
        self.refused(release.package, "another version")

    def test_a_record_that_does_not_fit(self):
        held = self.wheel()
        held["kazproof/__init__.py"] += b"\n"
        about = self.make(held)
        with self.assertRaisesRegex(release.Failure, "does not fit kazproof/__init__"):
            release.package(self.folder, about)
        held = {n: d for n, d in self.wheel().items() if not n.endswith("SKILL.md")}
        about = self.make(held)
        with self.assertRaisesRegex(release.Failure, "names other files"):
            release.package(self.folder, about)

    def test_what_does_not_belong_into_the_guides(self):
        for name in ("docs/notes.txt", "docs/images/notes.txt", "docs/images/Desk 1.png", "docs/picture.png", "examples/one/.kazproof/state.json", "examples/one/run.exe", "examples/one/.env.txt", "work/README.md", "examples/one/.hidden"):
            with self.subTest(name):
                self.guides[name] = b""
                self.refused(release.guides, "the guides hold")
                del self.guides[name]

    def test_links_that_end_nowhere(self):
        for link, words in (("PLAN.md", "not in the guides"), ("../work/README.md", "not in the guides"), ("FIRST.md#2-more", "no such heading"), ("FIRST.md#no-heading", "no such heading"), ("#first", "no such heading")):
            with self.subTest(link):
                self.guides["docs/MORE.md"] = f"[x]({link})\n".encode()
                self.refused(release.guides, words)

    def test_private_texts(self):
        for text, words in (("ask robin doe", "a name, robin doe"), ("C:/Users/" + "sam/x", "PATH"), ("write to sam@" + "firm.com", "EMAIL"), ("https://wiki." + "firm.com/a", "an address"), ("key ghp_" + "a1B2" * 9, "SECRET"), ("host build7." + "corp", "HOST")):
            for place in ("docs/MORE.md", "examples/one/table.csv"):
                with self.subTest(text, place=place):
                    self.guides[place] = text.encode()
                    self.refused(release.private, words)
                    del self.guides[place]
        self.guides["examples/one/list.xlsx"] = release.archive({"xl/a.xml": b"<t>sam@firm.com</t>"}, 1_800_000_000)
        self.refused(release.private, "list.xlsx/xl/a.xml: EMAIL")

    def test_invented_people_and_places(self):
        self.guides["docs/MORE.md"] = b"/home/kim/wiki, sam@help.example, https://help.example/a, http://www.w3.org/2000/svg, http://127.0.0.1:8000\n"
        release.private(self.folder, self.make())

    def test_pages_of_the_makers(self):
        """Public addresses are allowed in the one file that offers these programs, and no other address there."""
        place = "kazproof/interfaces/window/needs.py"
        maker, other = b'A = "https://git-scm.com/downloads"\n', b'A = "https://wiki.' + b'firm.com/a"\n'
        about = self.make({**self.wheel(), place: maker})
        self.assertIn("files read", release.private(self.folder, about))
        for name, text in ((place, other), ("kazproof/interfaces/needs.py", maker), ("kazproof/other.py", maker)):
            with self.subTest(name, text=text):
                self.make({**self.wheel(), name: text})
                with self.assertRaisesRegex(release.Failure, "an address"):
                    release.private(self.folder, self.about)

    def test_a_module_is_no_computer(self):
        said = lambda name, text: list(release.disclosures(name, text, set()))  # noqa: E731
        line = "from ..sources.local import settled\n"
        self.assertEqual(said("a.whl/kazproof/app/viewing.py", line), [])
        for name, text in (("a.whl/kazproof/app/viewing.py", "open('//sources.local/files')\n"), ("a.whl/kazproof/app/viewing.py", "from ..files.local import settled\n"), ("guides/README.md", line)):
            self.assertEqual(len(said(name, text)), 1, text)

    def test_nothing_private_in_this_checkout(self):
        """The same look as at a finished release, so that nobody learns it only there."""
        found, names, read = [], release.people(), 0
        for path in sorted([*(ROOT / "src/kazproof").rglob("*"), *(ROOT / "docs").glob("*.md"), *ROOT.glob("README*.md")]):
            if path.suffix in (".py", ".js", ".css", ".html", ".json", ".md", ".toml", ".txt", ".svg"):
                read += 1
                found += release.disclosures("release/" + path.relative_to(ROOT / "src" if path.is_relative_to(ROOT / "src") else ROOT.parent).as_posix(), path.read_text(encoding="utf-8"), names)
        self.assertGreater(read, 200)
        self.assertEqual(found, [])

    def test_a_name_is_a_whole_word(self):
        self.guides["docs/MORE.md"] = b"Robin Doering\n"
        release.private(self.folder, self.make())


class ArchiveTests(unittest.TestCase):
    def test_the_same_bytes(self):
        one = release.archive({"b": b"2", "a-1.dist-info/RECORD": b"", "a": b"1"}, 1_800_000_000)
        two = release.archive({"a": b"1", "b": b"2", "a-1.dist-info/RECORD": b""}, 1_800_000_000)
        self.assertEqual(one, two)
        self.assertEqual(release.sha256(one), "a6b824507d3f2803a7f666044476710cc9a74c0a6f9514555a1e31b7c3caba7e")
        self.assertNotEqual(one, release.archive({"b": b"2", "a-1.dist-info/RECORD": b"", "a": b"1"}, 1_800_000_010))


class PlayTests(unittest.TestCase):
    """The installed program is played by one that answers what the test wants."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.samples = Path(temp.name) / "samples"
        (self.samples / "docs").mkdir(parents=True)
        (self.samples / "examples/one").mkdir(parents=True)
        (self.samples / "examples/one/a.md").write_text("old\n", encoding="utf-8")
        (self.samples / "docs/A.md").write_text("# A\n\n```sh\ncp -r examples/one sample\ncd sample\n```\n\n```bash\nnot played\n```\n\n```console\n$ kazproof -c \"print(open('a.md').read().strip())\"\nold\n\n$ python -c \"\"\n```\n\n```diff\n--- a.md\n-old\n+new\n```\n\n```console\n$ kazproof -c \"print(open('a.md').read().strip())\"\nnew\n```\n", encoding="utf-8")
        self.place = Path(temp.name) / "place"
        self.place.mkdir()

    def play(self):
        return release.play(type("Here", (), {"program": sys.executable, "python": sys.executable}), self.samples, "A.md", self.place)

    def test_a_page_that_is_right(self):
        root, count = self.play()
        self.assertEqual((root.name, count, (root / "a.md").read_text()), ("sample", 3, "new\n"))

    def test_a_page_that_shows_something_else(self):
        path = self.samples / "docs/A.md"
        path.write_text(path.read_text().replace("\nold\n\n$", "\nolder\n\n$"))
        with self.assertRaisesRegex(release.Failure, "A.md shows"):
            self.play()


class IndexTests(unittest.TestCase):
    def test_every_guide_is_listed(self):
        """In the list of its own language."""
        pages = {name: (ROOT / "docs" / name).read_text(encoding="utf-8") for name in ("README.md", "README.ar.md")}
        for path in (ROOT / "docs").glob("*.md"):
            if path.name not in (*release.FOR_BUILDERS, *pages):
                self.assertIn(f"]({path.name})", pages["README.ar.md" if path.name.endswith(".ar.md") else "README.md"])

    def test_the_name_of_a_heading(self):
        for heading, name in (("2. Save it, and bring it back", "2-save-it-and-bring-it-back"), ("The `[gate]` table", "the-gate-table"), ("قراءة الصفحات ببرنامجٍ، ثم ضوئيًا", "قراءة-الصفحات-ببرنامجٍ-ثم-ضوئيًا")):
            self.assertEqual(release.anchors(f"# {heading}\n\n```sh\n# no heading\n```\n"), {name})

    def test_the_first_guide_can_be_played(self):
        """Only the release tool plays the block that copies the sample, so nothing else may stand in such a block."""
        steps = list(guide.steps((ROOT / "docs/FIRST-STEPS.md").read_text(encoding="utf-8")))
        self.assertEqual([body for kind, body in steps if kind == "sh"], ["cp -r examples/journey sample\ncd sample\n"])
        kinds = [kind for kind, _ in steps]
        self.assertEqual((kinds[0], "diff" in kinds), ("sh", True))
        self.assertGreater(kinds.count("console"), 10)

    def test_the_links_of_the_guides_in_this_checkout(self):
        held = {p.relative_to(ROOT).as_posix(): p.read_bytes() for folder in ("docs", "examples") for p in (ROOT / folder).rglob("*") if p.is_file() and p.name not in release.FOR_BUILDERS and not {"__pycache__", ".kazproof"} & set(p.parts)}
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / f"kazproof-{VERSION}-guides.zip").write_bytes(release.archive(held, 1_800_000_000))
            self.assertIn("lead to a place", release.guides(Path(folder), {"version": VERSION}))


if __name__ == "__main__":
    unittest.main()
