"""Corrections: numbers that a rule rewrites, patches that other tools understand, and a trial that changes nothing."""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.domain.errors import Conflict, InvalidInput
from kazproof.extract.plurals import form
from kazproof.project import load_project
from kazproof.review import patch
from kazproof.review.causes import unpublished
from kazproof.review.recorded import Restated, revise
from kazproof.review.rewrite import Unwritable, sentence, swap
from kazproof.storage.store import Store
from support.causes import DAYS, REST, TRIAL, CauseCase, claim_toml, selector_toml
from support.project import GIT, rule_toml, source_toml
from test_comparing import ComparingCase
from test_earlier import FIRST, EarlierCase
from test_release import SCENARIOS, ReleaseCase

class SentenceTests(unittest.TestCase):
    def says(self, said: str, old: object, new: object, expected: str, tag: str = "en") -> None:
        with self.subTest(said, new=new):
            start, end, words = sentence(said, tag, Decimal(str(old)), Decimal(str(new)))
            self.assertEqual(said[:start] + words + said[end:], expected)

    def refuses(self, said: str, old: object, new: object, why: str, tag: str = "en") -> None:
        with self.subTest(said, new=new), self.assertRaisesRegex(Unwritable, why):
            sentence(said, tag, Decimal(str(old)), Decimal(str(new)))

    def test_only_the_number_and_its_noun_change(self):
        self.says("The trial lasts 30 days.", 30, 14, "The trial lasts 14 days.")
        self.says("The trial lasts 30 days.", 30, 1, "The trial lasts 1 day.")
        self.says("The trial lasts 1 day.", 1, 14, "The trial lasts 14 days.")
        self.says("A 30-day trial", 30, 14, "A 14-day trial")
        self.says("At most 500 rows are exported.", 500, 400, "At most 400 rows are exported.")
        self.says("Up to 30 % of the rows", 30, 14, "Up to 14 % of the rows")
        self.says("Der Test dauert 30 Tage.", 30, 14, "Der Test dauert 14 Tage.", "de")

    def test_arabic_nouns_follow_their_number(self):
        self.says("تستمر الفترة التجريبية 30 يومًا.", 30, 14, "تستمر الفترة التجريبية 14 يومًا.", "ar")
        self.says("تستمر الفترة التجريبية 30 يومًا.", 30, 7, "تستمر الفترة التجريبية 7 أيام.", "ar")
        self.says("تستمر الفترة التجريبية 30 يوماً.", 30, 3, "تستمر الفترة التجريبية 3 أيام.", "ar")
        self.says("تستمر الفترة التجريبية ٣٠ يومًا.", 30, 14, "تستمر الفترة التجريبية ١٤ يومًا.", "ar")
        self.says("تستمر الفترة التجريبية 7 أيام.", 7, 100, "تستمر الفترة التجريبية 100 يوم.", "ar")
        self.refuses("الحد 30 كائنًا.", 30, 5, "", "ar")

    def test_a_number_keeps_its_way_of_writing(self):
        self.says("An export holds 1,000 rows.", 1000, 12500, "An export holds 12,500 rows.")
        self.says("An export holds 1,000 rows.", 1000, 400, "An export holds 400 rows.")
        self.says("Files up to 1.5 GB are accepted.", "1.5", 2, "Files up to 2 GB are accepted.")
        self.says("Files up to 1.5GB are accepted.", "1.5", "2.25", "Files up to 2.25GB are accepted.")
        self.says("The fee is $1,000.50.", "1000.50", 1200, "The fee is $1,200.00.")
        self.refuses("An export holds 400 rows.", 400, 12500, "separates thousands")
        self.refuses("Wait 30 s.", 30, "0.5", "fraction")

    def test_what_needs_a_writer(self):
        self.refuses("Keep 30 days, then 30 more days.", 30, 14, "2 times")
        self.refuses("Keep 30 days, then 7 more days.", 30, 14, "more than one value")
        self.refuses("Between 10 and 30 days.", 30, 14, "something else")
        self.refuses("The trial lasts thirty days.", 30, 14, "another way")
        self.refuses("It ends on the 22nd day.", 22, 30, "")
        self.refuses("An 8-day trial", 8, 14, "word before")
        self.refuses("A 30-day trial", 30, 11, "word before")
        self.refuses("The trial lasts 1.5 days.", "1.5", 2, "another form")
        self.refuses("Der Test dauert 30 Tage.", 30, 14, "another form", "xx")

    def test_a_named_value_beside_another_one(self):
        """The comparison has named the value that is wrong, so another number of the sentence is no obstacle."""
        def says(said: str, old: int, unit: str | None, new: int, expected: str, tag: str = "en") -> None:
            with self.subTest(said):
                start, end, words = sentence(said, tag, Decimal(old), Decimal(new), named=(unit,))
                self.assertEqual(said[:start] + words + said[end:], expected)
        says("One file can have up to 20,000 rows.", 20000, "row", 10000, "One file can have up to 10,000 rows.")
        says("Keep it for 30 days and check it every 7 hours.", 7, "hour", 9, "Keep it for 30 days and check it every 9 hours.")
        says("Books come back within 3 weeks for 2 readers.", 3, "week", 2, "Books come back within 2 weeks for 2 readers.")
        says("يمكن لكل 3 موظفين حفظ الملفات 90 يومًا.", 90, "day", 30, "يمكن لكل 3 موظفين حفظ الملفات 30 يومًا.", "ar")
        for said, old, unit, why in (("Keep 30 days, then 30 more days.", 30, "day", "2 times"), ("Keep 30 hours, then 30 days.", 30, "day", "2 times"), ("Keep 30 days, then 7 more days.", 14, "day", "another way"), ("One file can have up to twenty thousand rows.", 20000, "row", "another way"), ("3 of 5 rooms are free.", 3, "day", "does not state")):
            with self.subTest(said), self.assertRaisesRegex(Unwritable, why):
                sentence(said, "en", Decimal(old), Decimal(9), named=(unit,))

    def test_the_source_can_have_markup(self):
        raw = "Intro 30.\n\nRecords are kept for **30** days.\n"
        at = raw.index("Records")
        found = swap(raw, at, len(raw) - 1, DAYS, "en", Decimal(30), Decimal(14))
        self.assertEqual(raw[:found.start] + found.text + raw[found.end:], raw.replace("**30**", "**14**"))
        self.assertEqual((found.before, found.after), (DAYS, "Records are kept for 14 days."))
        with self.assertRaisesRegex(Unwritable, "another way than the page"):  # The noun stands behind the markup.
            swap(raw, at, len(raw) - 1, DAYS, "en", Decimal(30), Decimal(1))
        with self.assertRaisesRegex(Unwritable, "2 times"):
            swap("[Records are kept for 30 <b>days</b>](/30)", 0, 42, DAYS, "en", Decimal(30), Decimal(14))

    def test_forms_of_other_languages(self):
        expected = {"ru": {1: "one", 2: "few", 5: "many", 11: "many", 21: "one", 22: "few", 112: "many"}, "pl": {1: "one", 21: "many", 22: "few", 12: "many"}, "cs": {1: "one", 3: "few", 5: "other"},
                    "fr": {0: "one", 1: "one", 2: "other"}, "ar": {0: "zero", 1: "one", 2: "two", 3: "few", 10: "few", 11: "many", 99: "many", 100: "other", 102: "other", 103: "few", 111: "many"}, "ja": {1: "other"}, "he": {2: "two", 3: "other"}}
        for tag, forms in expected.items():
            self.assertEqual({n: form(tag, n) for n in forms}, forms, tag)
        self.assertEqual(form("en-GB", 1), "one")
        self.assertIsNone(form("xx", 1))
        self.assertIsNone(form("en", Decimal("1.5")))


class PatchTests(unittest.TestCase):
    CASES = {"guide.md": ("a\nb\nc\n", "a\nB\nc\n"), "no end.md": ("a\nb", "a\nc"), "end added.md": ("a\nb", "a\nb\n"), "end lost.md": ("a\n", "a"), "crlf.md": ("a\r\nb\r\n", "a\r\nc\r\n"), "new.md": (None, "x\ny\n"),
             "gone.md": ("x\ny\n", None), "دليل/صفحة.md": ("٣٠ يومًا\n", "١٤ يومًا\n"), "first.md": ("", "x\n"), "marks.md": ("--- a\n+++ b\n@@ -1 +1 @@\n", "--- a\n+++ c\n@@ -1 +1 @@\n"), "odd.md": ("a\x0cb\u2028c\nd\n", "a\x0cb\u2028x\nd\n")}

    def apply(self, text: str, before: dict[str, str | None]) -> dict[str, str | None]:
        return {p.path: patch.apply(p, before[p.path]) for p in patch.parse(text)}

    def test_what_is_written_can_be_applied(self):
        text = patch.make_all(self.CASES)
        self.assertEqual(self.apply(text, {n: a for n, (a, _) in self.CASES.items()}), {n: b for n, (_, b) in self.CASES.items()})
        self.assertEqual(patch.make("same.md", "a\n", "a\n"), "")

    def test_names_with_marks(self):
        name = 'say "hello" twice.md'
        text = patch.make(name, "a\n", "b\n")
        self.assertIn('--- "a/say \\042hello\\042 twice.md"\t\n', text)
        self.assertEqual([p.path for p in patch.parse(text)], [name])

    def test_random_changes_survive(self):
        rng = random.Random(8)
        for _ in range(400):
            old = "".join(rng.choice(["a\n", "b\n", "c\r\n", "\n", "٣\n", " x\n"]) for _ in range(rng.randrange(30))) + rng.choice(["", "", "end"])
            rows = patch.lines(old)
            for _ in range(rng.randrange(1, 6)):
                at = rng.randrange(len(rows) + 1)
                rows[at:at + rng.randrange(3)] = [rng.choice(["new\n", "-\n", "+\n", "\\ x\n", "a\n"]) for _ in range(rng.randrange(3))]
            new = "".join(rows)
            if old != new:
                self.assertEqual(self.apply(patch.make("x.md", old, new), {"x.md": old}), {"x.md": new})

    @unittest.skipUnless(GIT, "needs Git")
    def test_git_reads_what_is_written_and_the_other_way_round(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            def git(*args: str) -> bytes:
                done = subprocess.run([GIT, "-c", "core.autocrlf=false", "-c", "user.name=x", "-c", "user.email=x@example.org", *args], cwd=folder, capture_output=True)
                self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
                return done.stdout
            git("init", "-q")
            for path, (old, _) in self.CASES.items():
                if old is not None:
                    (folder / path).parent.mkdir(exist_ok=True)
                    (folder / path).write_bytes(old.encode("utf-8"))
            git("add", "-A")
            git("commit", "-qm", "before")
            (folder / "x.patch").write_bytes(patch.make_all(self.CASES).encode("utf-8"))
            git("apply", "--whitespace=nowarn", "x.patch")
            for path, (_, new) in self.CASES.items():
                file = folder / path
                self.assertEqual(file.read_bytes().decode("utf-8") if file.exists() else None, new, path)
            (folder / "x.patch").unlink()
            git("add", "-A")
            told = git("diff", "--cached", "--no-renames").decode("utf-8")
            self.assertIn('"a/\\330', told)
            self.assertEqual(self.apply(told, {n: a for n, (a, _) in self.CASES.items()}), {n: b for n, (_, b) in self.CASES.items()})

    def test_a_patch_fits_exactly_or_not_at_all(self):
        (item,) = patch.parse(patch.make("a.md", "1\n2\n3\n4\n5\n6\n7\n8\n9\n", "1\n2\n3\n4\nX\n6\n7\n8\n9\n"))
        with self.assertRaisesRegex(Conflict, "does not fit a.md at line 2"):
            patch.apply(item, "0\n1\n2\n3\n4\n5\n6\n7\n8\n9\n")  # Moved by one line. Other tools would guess.
        with self.assertRaisesRegex(Conflict, "end differently"):
            patch.apply(item, "1\n2\n3\n4\n5\n6\n7\n8\n9\n".replace("\n", "\r\n"))
        with self.assertRaisesRegex(Conflict, "does not exist"):
            patch.apply(item, None)
        (back,) = patch.parse("--- a/a.md\n+++ b/a.md\n@@ -2 +2 @@\n-x\n+y\n@@ -1 +1 @@\n-x\n+z\n")
        with self.assertRaisesRegex(Conflict, "at line 1"):
            patch.apply(back, "x\nx\n")  # The second change stands before the first one.
        (new,) = patch.parse(patch.make("a.md", None, "x\n"))
        with self.assertRaisesRegex(Conflict, "exists already"):
            patch.apply(new, "")
        (gone,) = patch.parse("--- a/a.md\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n")
        with self.assertRaisesRegex(Conflict, "leaves a part"):
            patch.apply(gone, "x\ny\n")

    def test_unsafe_and_broken_patches_are_refused(self):
        body = "@@ -1 +1 @@\n-a\n+b\n"
        for text, why in (("words\n", "holds no patch"), (body, "does not name"), (f"--- a/../x\n+++ b/../x\n{body}", "path"), (f"--- /etc/x\n+++ /etc/x\n{body}", "path"), (f"--- a/C:/x\n+++ b/C:/x\n{body}", "path"),
                          (f"--- a/x\n+++ b/y\n{body}", "two different files"), ("--- a/x\n+++ b/x\n", "without a change"), ("--- a/x\n+++ b/x\n@@ -1,2 +1 @@\n-a\n+b\n", "does not belong|ends inside"),
                          ("--- a/x\n+++ b/x\n@@ -1,9 +1 @@\n-a\n", "does not belong|ends inside"), ("rename from a\nrename to b\n", "keep their name"), ("Binary files a/x and b/x differ\n", "text"),
                          (f"--- a/x\n+++ b/x\n{body}--- a/x\n+++ b/x\n{body}", "twice"), (f"--- /dev/null\n+++ /dev/null\n{body}", "two different files"), ("old mode 100644\nnew mode 100755\n", "text")):
            with self.subTest(text), self.assertRaisesRegex(InvalidInput, why):
                patch.parse(text)


class ClaimFileTests(unittest.TestCase):
    RAW = ('# Our claims\nschema = 1\n\n[[selectors]]\nid = "days"\nvalue = 30\n\n[[claims]]\nid = "a"\ntext = "Records are kept for 30 days."  # see policy\noperator = "eq"\nvalue = 30 # days\nunit = "day"\n\n'
           '[[claims.occurrences]]\nid = "a1"\nquote = \'kept for 30 days\'\n\n[[claims.occurrences]]\nid = "a2"\npath = "text = 30"\n\n[[claims]]\nid = "b"\ntext = "Records are kept for 30 days."\nvalue = 30\n')
    CHANGE = Restated({DAYS: "Records are kept for 14 days.", "kept for 30 days": "kept for 14 days"}, Decimal(30), Decimal(14))

    def test_one_claim_changes_and_everything_else_stays(self):
        text = revise(self.RAW, "a", self.CHANGE)
        changed = [(a, b) for a, b in zip(self.RAW.split("\n"), text.split("\n"), strict=True) if a != b]
        self.assertEqual([b for _, b in changed], ['text = "Records are kept for 14 days."  # see policy', "value = 14 # days", "quote = 'kept for 14 days'"])
        self.assertEqual(tomllib.loads(text)["claims"][1], tomllib.loads(self.RAW)["claims"][1])
        self.assertEqual(revise(self.RAW.replace("\n", "\r\n"), "a", self.CHANGE), text.replace("\n", "\r\n"))
        quoted = Restated({DAYS: "It's \"14\" days: C:\\x", "kept for 30 days": "it's 14"}, Decimal(30), Decimal("1.5"))
        self.assertEqual([b for a, b in zip(self.RAW.split("\n"), revise(self.RAW, "a", quoted).split("\n"), strict=True) if a != b],
                         ['text = "It\'s \\"14\\" days: C:\\\\x"  # see policy', "value = 1.5 # days", 'quote = "it\'s 14"'])

    def test_other_ways_of_writing_need_a_person(self):
        for raw in (self.RAW.replace('text = "Records are kept for 30 days."  # see', 'text = """\nRecords are kept for 30 days."""  # see', 1), self.RAW.replace("value = 30 # days", "value = 3_0 # days"),
                    'claims = [{id = "a", text = "Records are kept for 30 days.", value = 30}]\n', self.RAW.replace("Records are", "Records\\u0020are", 1)):
            with self.subTest(raw):
                try:
                    data = tomllib.loads(revise(raw, "a", self.CHANGE))
                except Unwritable:
                    continue
                self.assertEqual((data["claims"][0]["text"], data["claims"][0]["value"]), ("Records are kept for 14 days.", 14))  # Whatever is written is right.
        with self.assertRaisesRegex(Unwritable, "no claim"):
            revise(self.RAW, "c", self.CHANGE)


class FixCase(CauseCase):
    def snapshot(self) -> dict[str, str]:
        """Digests of every file outside of the results."""
        return {p.relative_to(self.base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(self.base.rglob("*")) if p.is_file() and "patches" not in p.parts and not p.name.endswith(("-wal", "-shm"))}

    def sources(self) -> dict[str, str]:
        return {k: v for k, v in self.snapshot().items() if k.startswith(("help/", "product/", "claims.toml"))}

    def confirm(self, text: str = DAYS) -> str:
        return self.group("confirm", self.proposal(text)["id"])[0]["id"]

    def propose(self, cause: str, *args: object, code: int = 0, actor: str = "lee") -> dict:
        before = self.sources()
        found = self.run_json("fix", "propose", self.config, cause, "--actor", actor, *args, code=code)
        self.assertEqual(self.sources(), before, "a source was written")
        self.assertEqual(self.result("workspace", "check", self.config)["problems"], [])
        return found["result"]["fix"]

    def refused(self, *args: object, code: int = 2) -> str:
        before = self.snapshot()
        self.cli("fix", *args, code=code)
        refused = self.stderr
        self.assertEqual(self.snapshot(), before)
        return refused

    def patch_file(self, name: str, changes: dict[str, tuple[str | None, str | None]]) -> Path:
        return self.write(f"mine/{name}.patch", patch.make_all(changes))

    def use(self, folder: Path, name: str = "help", root: str = "help") -> None:
        """Apply a written patch to the files, as a person would."""
        for item in patch.parse((folder / f"{name}.patch").read_bytes().decode("utf-8")):
            path = self.base / root / item.path
            path.write_bytes(patch.apply(item, path.read_bytes().decode("utf-8")).encode("utf-8"))

    @staticmethod
    def states(fix: dict) -> dict[str, tuple[str, str]]:
        return {p["place"]: (p["state"], p["after"]) for p in fix["places"]}


class ProposeTests(FixCase):
    NEW = "Records are kept for 14 days."

    def test_a_patch_for_every_page_and_the_claims(self):
        self.evaluate()
        folder = self.base / "patches"
        fix = self.propose(self.confirm(), "--claims", self.base / "claims.toml", "--output", folder)
        self.assertEqual(self.states(fix), {f"help/page-{n:02}.md:3": ("settled", self.NEW) for n in range(3)})
        self.assertEqual((fix["status"], fix["editor"], fix["opened"], [(c["claim"], c["after"], c["note"]) for c in fix["claims"]]), ("proposed", "lee", [], [("claim:days-30", self.NEW, "")]))
        self.assertEqual([f["path"] for f in fix["files"]], self.names)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["claims.patch", "help.patch", "manifest.json"])
        self.use(folder)
        self.use(folder, "claims", "")
        self.assertEqual({f["path"]: f["after"] for f in fix["files"]}, {n: hashlib.sha256((self.base / "help" / n).read_bytes()).hexdigest() for n in self.names})
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.cli("watch", self.config, code=None)
        with self.store() as store:
            found = [f for f in store.heads("finding") if f.cause == fix["cause"]]
            self.assertEqual({(f.status, store.get(f.decisions[0]).verdict) for f in found}, {("awaiting_verification", "supported")})

    def test_a_dry_run_leaves_no_trace(self):
        self.evaluate()
        cause = self.confirm()
        before = self.snapshot()
        found = self.run_json("fix", "propose", self.config, cause, "--actor", "lee", "--dry-run")["result"]
        self.assertEqual((found["recorded"], found["fix"]["states"]), (False, {"settled": 3}))
        self.assertIn(f"-{DAYS}\n+{self.NEW}\n", found["fix"]["patches"]["help"])
        self.assertEqual(self.snapshot(), before, "neither the state nor the sources")
        self.assertEqual(self.result("fix", "list", self.config)["fixes"], [])

    def test_bytes_that_nobody_asked_about_stay(self):
        kept = "\ufeff# A\r\n\r\nRecords are kept for **30** days.  \r\nSee [30](/30).\r\n\r\n\tcode 30\r\nlast line"
        self.names, self.said = ["page-00.md"], {"page-00.md": 30}
        self.write("help/page-00.md", kept)
        self.claims.append(claim_toml("other-30", "Records are kept for 30 days.", "days", [("help", "page-02.md")]))
        self.evaluate()
        folder = self.base / "patches"
        self.propose(self.confirm(), "--output", folder, code=None)
        self.use(folder)
        self.assertEqual((self.base / "help/page-00.md").read_bytes().decode("utf-8"), kept.replace("**30**", "**14**"))

    def test_what_the_rest_of_the_guide_says_then(self):
        """The trial evaluates everything, so a mistake that the correction would make is known before."""
        self.evaluate()
        cause = self.confirm()
        wrong = self.patch_file("help", {n: ((self.base / "help" / n).read_text(encoding="utf-8"), f"# {n}\n\nRecords are kept for {d} days.\n") for n, d in zip(self.names[:2], (14, 41))})
        fix = self.propose(cause, "--patch", f"help={wrong}", code=1)
        self.assertEqual(self.states(fix), {"help/page-00.md:3": ("settled", self.NEW), "help/page-01.md:3": ("wrong", "Records are kept for 41 days."), "help/page-02.md:3": ("settled", self.NEW)}, "a rule writes what the patch leaves out")
        self.assertEqual([f["by_hand"] for f in fix["files"]], [True, True, False])

    def test_another_wording_of_a_person(self):
        self.evaluate()
        text = (self.base / "help/page-00.md").read_text(encoding="utf-8")
        mine = self.patch_file("help", {"page-00.md": (text, text.replace(DAYS, "We delete old exports every night. Records are kept for two weeks, so export them before.")),
                                        "export.md": ((old := (self.base / "help/export.md").read_text(encoding="utf-8")), old.replace("Export\n", "Exports\n"))})
        fix = self.propose(self.confirm(), "--patch", f"help={mine}")
        self.assertEqual(self.states(fix)["help/page-00.md:3"], ("settled", "Records are kept for two weeks, so export them before."))
        self.assertEqual({f["path"]: f["by_hand"] for f in fix["files"]}, {"export.md": True, "page-00.md": True, "page-01.md": False, "page-02.md": False})
        (claim,) = fix["claims"]
        self.assertIn("not say the same", claim["note"], "the claim has to be divided, because the pages use different words")

    def test_a_statement_that_a_person_deletes(self):
        self.evaluate()
        text = (self.base / "help/page-00.md").read_text(encoding="utf-8")
        mine = self.patch_file("help", {"page-00.md": (text, "# page-00.md\n\nAsk the support team.\n")})
        fix = self.propose(self.confirm(), "--patch", f"help={mine}")
        self.assertEqual(self.states(fix)["help/page-00.md:3"], ("unwritten", ""))
        self.assertIn("does not change it", next(p["note"] for p in fix["places"] if p["state"] == "unwritten"))

    def test_patches_that_do_not_belong(self):
        self.evaluate()
        cause = self.confirm()
        text = (self.base / "help/page-00.md").read_text(encoding="utf-8")
        good = self.patch_file("good", {"page-00.md": (text, text + "x\n")})
        old = self.patch_file("old", {"page-00.md": (text.replace("30", "60"), text)})
        new = self.patch_file("new", {"page-00.md": (None, "x\n")})
        for name, file, why in (("product", good, "help, product|does not exist"), ("site", good, "not site"), ("help", old, "does not fit"), ("help", new, "exists already")):
            with self.subTest(name, file=file.name):
                self.assertRegex(self.refused("propose", self.config, cause, "--actor", "lee", "--patch", f"{name}={file}"), why)
        self.assertIn("overlaps with", self.refused("propose", self.config, cause, "--actor", "lee", "--output", self.base / "help" / "out"))

    def test_a_new_page_is_read_in_its_language(self):
        """A person moves the statement to a page that does not exist yet."""
        self.configure(source_toml("help", extra='locales = { ar = ["ar/**"] }'), source_toml("product", role="behavior"))
        self.evaluate()
        self.cli("extract", self.config, code=None)
        self.cli("audit", self.config, code=None)
        mine = self.patch_file("help", {"ar/page.md": (None, "# صفحة\n\nتُحفظ السجلات لمدة 14 يومًا.\n")})
        fix = self.propose(self.confirm(), "--patch", f"help={mine}", code=None)
        self.assertEqual({f["path"]: f["before"] for f in fix["files"]}["ar/page.md"], None)
        self.assertEqual(fix["states"], {"settled": 3})

    def test_arabic_pages(self):
        said = "تُحفظ السجلات لمدة 30 يومًا."
        self.configure(source_toml("help", extra='locales = { ar = ["arabic.md"] }'), source_toml("product", role="behavior"))
        self.SETTINGS = self.SETTINGS.replace("days = 14", "days = 7")
        self.write("product/settings.toml", self.SETTINGS)
        self.write("help/arabic.md", f"# الحفظ\n\n{said}\n")
        self.claims.append(claim_toml("ar-30", said, "days", [("help", "arabic.md")], 'language = "ar"\n'))
        self.evaluate()
        folder = self.base / "patches"
        fix = self.propose(self.confirm(), "--claims", self.base / "claims.toml", "--output", folder)
        self.assertEqual(self.states(fix)["help/arabic.md:3"], ("settled", "تُحفظ السجلات لمدة 7 أيام."))
        self.use(folder, "claims", "")
        raw = (self.base / "claims.toml").read_text(encoding="utf-8")
        self.assertEqual((tomllib.loads(raw)["claims"][-1]["text"], raw.isascii()), ("تُحفظ السجلات لمدة 7 أيام.", True), "the file had escapes")
        self.assertIn("تُحفظ السجلات لمدة 7 أيام.", self.cli("fix", "show", self.config, fix["id"]))

    def test_a_product_that_shows_no_number(self):
        self.write("product/settings.toml", self.SETTINGS.replace("days = 14", 'days = "forever"').replace("trial = 14", "trial = 14.5"))
        self.evaluate(code=None)
        self.cli("review", "decide", self.config, "claim:days-30", "--question", "behavior", "--verdict", "contradicted", "--reason", "They stay forever", "--actor", "sam")
        fix = self.propose(self.confirm())
        self.assertEqual((set(self.states(fix).values()), fix["patches"]), ({("unwritten", "")}, {}))
        self.assertIn("no single number", fix["places"][0]["note"])
        fix = self.propose(self.confirm(TRIAL))
        self.assertEqual(set(self.states(fix).values()), {("unwritten", "")})
        self.assertIn("The new number has a fraction", fix["places"][0]["note"])

    def test_evidence_that_gives_no_single_answer(self):
        """A rule that picks one of several numbers would only guess."""
        more = {"two": ("Drafts are kept for 30 days.", 30, "eq", ["days", "week"], "shows several numbers"), "less": ("An export has fewer than 400 rows.", 400, "lt", ["rows"], "The number is right, something else is wrong"),
                "split": ("Copies are kept for 14 days.", 14, "eq", ["days", "week"], "the evidence disagrees")}
        self.write("product/settings.toml", self.SETTINGS + "[other]\ndays = 7\n")
        self.selectors.append(selector_toml("week", "other.days"))
        self.write("help/more.md", "# More\n\n" + "\n\n".join(said for said, *_ in more.values()) + "\n")
        for name, (said, value, operator, evidence, _) in more.items():
            row = claim_toml(name, said, "days", [("help", "more.md")], value=value, unit=None if name == "less" else "day")
            self.claims.append(row.replace('operator = "eq"', f'operator = "{operator}"').replace('evidence = ["days"]', f"evidence = {json.dumps(evidence)}"))
        self.evaluate()
        for said, *_, why in more.values():
            with self.subTest(said):
                fix = self.propose(self.confirm(said), code=None)
                self.assertEqual((set(self.states(fix).values()), fix["patches"]), ({("unwritten", "")}, {}))
                self.assertRegex(fix["places"][0]["note"].casefold(), why.casefold())

    def test_two_findings_about_the_same_words(self):
        """The same sentence was recorded twice, and each record has other evidence."""
        self.write("product/settings.toml", self.SETTINGS + "[other]\ndays = 7\n")
        self.selectors.append(selector_toml("week", "other.days"))
        self.claims.append(claim_toml("again", DAYS, "week", [("help", "page-00.md")]))
        self.evaluate()
        with self.store() as store:
            both = [f.id for f in store.heads("finding") if store.get(store.get(f.decisions[0]).occurrence).path == "page-00.md"]
        self.assertEqual(len(both), 2)
        cause = self.group("confirm", *both, "--title", "x", "--mechanism", "y", "--remedy", "z")[0]["id"]
        fix = self.propose(cause)
        self.assertEqual((fix["states"], fix["patches"], {p["note"] for p in fix["places"]}), ({"unwritten": 2}, {}, {"Two findings ask for different words here."}))

    def test_what_only_the_policy_can_settle(self):
        self.evaluate()
        cause = self.confirm()
        self.group("assign", cause, "--owner", "policy")
        fix = self.propose(cause)
        self.assertEqual((fix["states"], fix["patches"]), ({"policy": 3}, {}))

    def test_a_published_copy_is_not_edited(self):
        self.write("site/page-00.html", f"<h1>Keep</h1>\n<p>{DAYS}</p>\n")
        self.configure(source_toml("help"), source_toml("site"), source_toml("product", role="behavior"), rules='\n[[sites]]\nid = "help"\nsource = "help"\nrendered = "site"\npages = [{ from = "{page}.md", to = "{page}.html" }]\n')
        self.said, self.names = {}, []
        self.claims.append(claim_toml("days", DAYS, "days", [("help", "page-00.md"), ("site", "page-00.html")]).replace('id = "days-page-00"\nsource = "site"', 'id = "shown"\nsource = "site"'))
        self.evaluate(code=None)
        fix = self.propose(self.confirm(), code=None)
        self.assertEqual({p["place"].partition(":")[0]: p["state"] for p in fix["places"]}, {"help/page-00.md": "settled", "site/page-00.html": "publish"})
        self.assertEqual(set(fix["patches"]), {"help"})

    def test_a_file_that_was_not_read(self):
        self.evaluate()
        self.write("help/large.md", "x\n" * 2000)
        self.configure(source_toml("help", extra="max_file_bytes = 3000"), source_toml("product", role="behavior"))
        self.cli("watch", self.config, code=3)
        mine = self.patch_file("help", {"large.md": ("x\n" * 2000, "y\n" * 2000)})
        self.assertIn("help/large.md was not read", self.refused("propose", self.config, self.confirm(), "--actor", "lee", "--patch", f"help={mine}"))

    def test_statements_that_were_read_and_not_recorded(self):
        """Their file is the only place where they are written, so no claim has to follow."""
        self.write("claims.toml", REST + self.selectors[0])
        for command in (("snapshot",), ("claims", self.base / "claims.toml"), ("extract",)):
            self.cli(command[0], self.config, *command[1:], code=None)
        found = [x["claim"] for x in self.result("statements", self.config)["statements"] if x["text"] == DAYS]
        for claim in dict.fromkeys(found):
            self.cli("review", "link", self.config, claim, "--question", "behavior", "--source", "product", "--path", "settings.toml", "--key", "retention.days", "--reason", "The setting", "--actor", "sam")
        self.cli("audit", self.config, code=None)
        folder = self.base / "patches"
        fix = self.propose(self.confirm(), "--output", folder)
        self.assertEqual((fix["states"], fix["claims"]), ({"settled": 3}, []))
        self.use(folder)
        self.cli("watch", self.config, code=None)
        with self.store() as store:
            self.assertEqual({f.status for f in store.heads("finding") if f.cause == fix["cause"]}, {"awaiting_verification"})


class OtherPlacesTests(ReleaseCase):
    """Pages of a site, versions in other languages and promises of a policy."""

    def fixes(self, scenario: str) -> list[tuple[str, dict]]:
        """Proposals for every cause of the scenario, with the owner."""
        self.prepare(name=f"r{len(list(self.base.iterdir()))}")
        self.step(SCENARIOS[scenario])
        found = []
        for row in self.result("group", "list", self.config)["proposals"]:
            self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
            found.append((row["owner"], self.run_json("fix", "propose", self.config, row["id"], "--actor", "lee", "--claims", self.root / "claims.toml", code=None)["result"]["fix"]))
        return found

    def test_a_sentence_in_three_languages_and_on_a_site(self):
        ((_, fix),) = self.fixes("the default becomes 14 days")
        self.run_json("fix", "propose", self.config, fix["cause"], "--actor", "lee", code=0)  # A site that waits is no new problem.
        self.assertEqual({p["place"].partition(":")[0]: (p["state"], p["after"]) for p in fix["places"]}, {
            "guide/en/keep.md": ("settled", "Records are kept for 14 days."), "guide/ar/keep.md": ("settled", "تُحفظ السجلات لمدة 14 يومًا."), "guide/fr/keep.md": ("settled", "Les données sont conservées pendant 14 jours."),
            **{f"site/{t}/keep/index.html": ("publish", "") for t in ("en", "ar", "fr")}})
        self.assertEqual({x["kind"] for x in fix["opened"]}, {"unpublished"}, "the versions agree with each other, and the site waits")
        self.assertEqual({c["claim"]: c["note"] for c in fix["claims"]}, {"claim:default": "", "claim:default-ar": "", "claim:default-fr": ""}, "the site repeats what the guide says")

    def test_a_promise_is_no_mistake_of_the_guide(self):
        found = self.fixes("the Regulated plan gets 14 days as well")
        product = [f for owner, f in found if owner == "product"]
        self.assertEqual(sorted(len(f["places"]) for f in product), [1, 6])
        self.assertEqual(({s for f in product for s in f["states"]}, [f["patches"] for f in product]), ({"product"}, [{}, {}]))

    def test_versions_and_hidden_text_need_a_person(self):
        for scenario, way in (("the Arabic version lets all users delete", "unwritten"), ("the warning is hidden on small screens", "publish")):
            with self.subTest(scenario):
                ((_, fix),) = self.fixes(scenario)
                self.assertEqual((set(fix["states"]), fix["patches"], {p["after"] for p in fix["places"]}), ({way}, {}, {""}))
                self.assertTrue(all(p["note"] for p in fix["places"]))

    def test_what_one_version_says_after_the_correction_of_another(self):
        """Only the English page is corrected by hand, wrongly in two ways. The trial names the version that then differs."""
        self.prepare()
        self.step(SCENARIOS["the default becomes 14 days"])
        (row,) = self.result("group", "list", self.config)["proposals"]
        english = [f for f, p in zip(row["findings"], row["places"], strict=True) if p.startswith("guide/en")]
        cause = self.result("group", "confirm", self.config, *english, "--title", "English", "--mechanism", "Old", "--remedy", "Correct it", "--reason", "First this one", "--actor", "sam")["causes"][0]["id"]
        found = self.run_json("fix", "propose", self.config, cause, "--actor", "lee", code=1)["result"]["fix"]
        self.assertEqual(found["states"], {"settled": 1})
        self.assertEqual({p for x in found["opened"] if x["kind"] == "finding" for p in x["places"]}, {"guide/ar/keep.md", "guide/fr/keep.md"})
        (claim,) = self.run_json("fix", "propose", self.config, cause, "--actor", "lee", "--claims", self.root / "claims.toml", code=1)["result"]["fix"]["claims"]
        self.assertIn("1 other place states", claim["note"])

    def test_a_site_that_waits_and_one_that_is_wrong(self):
        for scenario, late in (("the warning is hidden on small screens", {False}), ("the Arabic version is corrected and the site is not built again", {True})):
            with self.subTest(scenario):
                self.prepare(name=f"s{late}")
                self.step(SCENARIOS[scenario])
                with Store.open(load_project(self.config).state, readonly=True) as store:
                    self.assertEqual({unpublished(store, f) for f in store.heads("finding") if store.get(store.get(f.decisions[0]).occurrence).method == "site"}, late)

    def test_a_missing_word_is_written_by_a_person(self):
        self.prepare()
        self.step(SCENARIOS["the Arabic version lets all users delete"])
        (row,) = self.result("group", "list", self.config)["proposals"]
        self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        text = (self.root / "guide/ar/delete.md").read_bytes().decode("utf-8")
        right = (ROOT / "examples/one-release/guide/ar/delete.md").read_bytes().decode("utf-8")
        mine = self.write("mine.patch", patch.make("ar/delete.md", text, right))
        found = self.run_json("fix", "propose", self.config, row["id"], "--actor", "lee", "--patch", f"guide={mine}", code=None)["result"]["fix"]
        self.assertEqual(found["states"], {"settled": 1})


class ComparedTests(ComparingCase):
    def test_what_a_governing_document_says_then(self):
        """The page repeats the policy and the product does something else. With the value of the product, the page contradicts the policy."""
        said = "Chat messages are deleted after 90 days."
        self.policy("retention", [said])
        self.page("data", [said])
        self.write("product/settings.toml", "[retention]\ndays = 30\n")
        self.write("claims.toml", REST + selector_toml("days", "retention.days") + claim_toml("chat", said, "days", [("help", "data.md")], value=90))
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("help"), source_toml("product", role="behavior"), rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.assertEqual({k: v["relation"] for k, v in self.compared("--relation", "same").items()}, {said: "same"})
        self.watch()
        (row,) = self.result("group", "list", self.config)["proposals"]
        self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        found = self.run_json("fix", "propose", self.config, row["id"], "--actor", "lee", code=1)["result"]["fix"]
        self.assertEqual((found["states"], [(x["kind"], x["title"], x["places"]) for x in found["opened"]]), ({"settled": 1}, [("comparison", "Chat messages are deleted after 30 days.", ["help/data.md:3"])]))


class NamedTests(ComparingCase):
    """A sentence with a second number that nothing speaks against. The difference tells which one is wrong."""

    def places(self, rule: str, said: str, *, arabic: bool = False) -> list[tuple[str, str]]:
        self.setUp()
        if arabic:
            self.configure(source_toml("policy", role="obligation", extra='approval = "approved"\nlanguage = "ar"'), source_toml("help", extra='language = "ar"'), rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True))
        self.policy("retention", [rule])
        self.page("data", [said])
        (row,) = self.compared("--relation", "conflict").values()
        self.accept(row["comparison"])
        self.watch()
        (found,) = self.result("group", "list", self.config)["proposals"]
        self.cli("group", "confirm", self.config, found["id"], "--reason", "Read it", "--actor", "sam")
        fix = self.run_json("fix", "propose", self.config, found["id"], "--actor", "lee", code=None)["result"]["fix"]
        return [(x["after"], x["note"]) for x in fix["places"]]

    def test_the_named_number_is_replaced(self):
        for rule, said, after, arabic in (("One file can have up to 10,000 rows.", "One file can have up to 20,000 rows.", "One file can have up to 10,000 rows.", False), ("Deleted files are kept for 14 days for every 2 users.", "Deleted files are kept for 30 days for every 2 users.", "Deleted files are kept for 14 days for every 2 users.", False),
                                           ("تُحفظ الملفات المحذوفة 14 يومًا لكل 2 من المستخدمين.", "تُحفظ الملفات المحذوفة 30 يومًا لكل 2 من المستخدمين.", "تُحفظ الملفات المحذوفة 14 يومًا لكل 2 من المستخدمين.", True)):
            with self.subTest(said):
                self.assertEqual(self.places(rule, said, arabic=arabic), [(after, "")])

    def test_a_second_value_that_only_the_page_has(self):
        """The comparison lists it as well, and nothing speaks against it."""
        for rule, said, after, arabic in (("Each reader may borrow up to 6 books.", "Each reader may borrow up to 9 books for 21 days.", "Each reader may borrow up to 6 books for 21 days.", False), ("يمكن لكل قارئ استعارة 6 كتب.", "يمكن لكل قارئ استعارة 9 كتب لمدة 21 يومًا.", "يمكن لكل قارئ استعارة 6 كتب لمدة 21 يومًا.", True)):
            with self.subTest(said):
                self.assertEqual(self.places(rule, said, arabic=arabic), [(after, "")])

    def test_never_another_number_than_the_wrong_one(self):
        """The wrong value is written as a word, and the only number in digits is right."""
        after, note = self.places("Each reader may borrow up to 6 books.", "Each reader may borrow up to nine books for 21 days.")[0]
        self.assertEqual(after, "")
        self.assertIn("writes the number in another way", note)

    def test_a_number_that_nobody_can_name_is_left_to_a_person(self):
        after, note = self.places("One file can have up to 10,000 rows.", "One file can have up to twenty thousand rows.")[0]
        self.assertEqual(after, "")
        self.assertIn("writes the number in another way", note)


class DecisionTests(FixCase):
    def status(self, cause: str) -> set[str]:
        with self.store() as store:
            return {store.get(f).status for f in store.get(cause).members}

    def test_somebody_else_approves(self):
        self.evaluate()
        cause = self.confirm()
        self.assertIn("nobody proposed", self.refused("approve", self.config, cause, "--reason", "Fine", "--actor", "kim"))
        fix = self.propose(cause)
        self.assertEqual(self.status(cause), {"proposed"})
        for name in ("LEE", "lee ", " Lee", "l\u200bee", "\uff4cee", "lee\u2060", "\u202elee"):  # One person, however the name is typed.
            with self.subTest(ascii(name)):
                self.assertIn("somebody else has to approve", self.refused("approve", self.config, fix["id"], "--reason", "Fine", "--actor", name))
        self.assertIn("name the actor", self.refused("approve", self.config, fix["id"], "--reason", "Fine", "--actor", "\u200b"))
        self.assertIn("needs a reason", self.refused("approve", self.config, cause, "--reason", " ", "--actor", "kim"))
        done = self.result("fix", "approve", self.config, cause, "--reason", "Fine", "--actor", "kim")["fix"]
        self.assertEqual((done["status"], done["approved_by"], done["editor"]), ("approved", "kim", "lee"))
        self.assertIn("only a proposal", self.refused("approve", self.config, cause, "--reason", "Fine", "--actor", "kim"))
        self.assertIn("is approved", self.refused("propose", self.config, cause, "--actor", "lee"))
        self.group("split", cause, self.proposals_of(cause)[0], "--title", "x", "--mechanism", "y", "--remedy", "z", code=2)
        self.assertIn("reject or verify it first", self.stderr)

    def proposals_of(self, cause: str) -> list[str]:
        with self.store() as store:
            return list(store.get(cause).members)

    def test_everybody_who_wrote_a_part_is_an_editor(self):
        self.evaluate()
        cause = self.confirm()
        self.propose(cause, actor="lee")
        again = self.propose(cause, "--summary", "Say it shorter", actor="ann")
        self.assertEqual((again["editor"], again["revision"], again["summary"]), ("ann", 2, "Say it shorter"))
        for name in ("lee", "ann"):
            self.assertIn("wrote a part", self.refused("approve", self.config, cause, "--reason", "Fine", "--actor", name))
        self.cli("fix", "approve", self.config, cause, "--reason", "Fine", "--actor", "kim")
        shown = self.result("fix", "show", self.config, cause)["fix"]
        self.assertEqual([(x["status"], x["actor"]) for x in shown["history"]], [("proposed", "lee"), ("proposed", "ann"), ("approved", "kim")])

    def test_a_rejected_correction_makes_room_for_another(self):
        self.evaluate()
        cause = self.confirm()
        self.propose(cause)
        self.cli("fix", "reject", self.config, cause, "--reason", "Keep 30 days", "--actor", "kim")
        self.assertEqual(self.status(cause), {"triaged"})
        self.assertIn("is rejected", self.refused("reject", self.config, cause, "--reason", "Again", "--actor", "kim"))
        listed = self.result("fix", "list", self.config)
        self.assertEqual(([f["status"] for f in listed["fixes"]], [w["cause"] for w in listed["without"]]), (["rejected"], [cause]))
        self.assertEqual(self.propose(cause)["revision"], 3)
        self.assertEqual(self.result("fix", "list", self.config)["without"], [])

    def test_a_proposal_ends_when_its_files_change(self):
        self.evaluate()
        cause = self.confirm()
        self.propose(cause)
        self.write("help/page-00.md", "# page-00.md\n\nNew.\n\nRecords are kept for 30 days.\n")
        self.cli("snapshot", self.config)
        self.assertIn("changed after the proposal", self.refused("approve", self.config, cause, "--reason", "Fine", "--actor", "kim"))
        self.assertIn("run kazproof watch first", self.refused("propose", self.config, cause, "--actor", "lee"))
        self.cli("watch", self.config, code=None)
        self.assertEqual({p["place"] for p in self.propose(cause)["places"]}, {"help/page-00.md:5", "help/page-01.md:3", "help/page-02.md:3"})
        self.cli("fix", "approve", self.config, cause, "--reason", "Fine", "--actor", "kim")

    def test_only_a_confirmed_cause_is_corrected(self):
        self.evaluate()
        offered = self.proposal(DAYS)["id"]
        self.assertIn(offered, self.refused("propose", self.config, offered, "--actor", "lee"))
        cause = self.confirm()
        self.group("dispute", cause, "--owner", "product")
        self.assertIn("disputed", self.refused("propose", self.config, cause, "--actor", "lee"))
        with Store.open(load_project(self.config).state) as store, store.change("test", actor="test") as change:
            change.save(replace(store.get(cause), status="candidate"))  # as an earlier audit left it
        self.assertIn("is candidate, confirm it first", self.refused("propose", self.config, cause, "--actor", "lee"))
        self.assertIn("name a cause", self.refused("propose", self.config, self.proposals_of(cause)[0], "--actor", "lee"))
        self.assertIn("name a correction", self.refused("show", self.config, self.proposals_of(cause)[0]))

    def test_exceptions_are_no_part_of_the_correction(self):
        self.evaluate()
        cause = self.confirm()
        first, *_ = self.proposals_of(cause)
        self.cli("review", "triage", self.config, first, "--status", "accepted", "--until", "2028-01-01T00:00:00Z", "--reason", "Old page", "--actor", "kim")
        fix = self.propose(cause)
        self.assertEqual(len(fix["places"]), 2)
        self.assertEqual(self.status(cause), {"accepted", "proposed"})
        self.assertIn("1 other place states", fix["claims"][0]["note"])

    def test_the_folder_belongs_to_somebody_else(self):
        self.evaluate()
        self.write("patches/help.patch", "mine")
        cause = self.confirm()
        self.cli("fix", "propose", self.config, cause, "--actor", "lee", "--output", self.base / "patches", code=2)
        self.assertRegex(self.stderr, "somebody else.*is recorded")
        self.assertEqual((self.base / "patches/help.patch").read_text(encoding="utf-8"), "mine")
        self.cli("fix", "show", self.config, cause, "--output", self.base / "patches" / "new")
        self.assertTrue((self.base / "patches/new/help.patch").is_file())


class ImportedTests(EarlierCase):
    """An earlier audit judged the old words. Its verdict says nothing about new ones."""

    def judged(self, said: str, *, option: bool) -> str:
        """The confirmed cause of an imported finding about a sentence of the guide."""
        self.start(said, option=option)
        self.cli("group", "confirm", self.config, FIRST, "--title", "Days", "--mechanism", "Old", "--remedy", "Say 14", "--reason", "Read it", "--actor", "sam")
        with self.store() as store:
            return next(c.id for c in store.heads("cause") if c.members == (FIRST,))

    def tried(self, cause: str, old: str, new: str) -> tuple[str, str]:
        text = (self.base / "help/guide.md").read_text(encoding="utf-8")
        mine = self.write("mine.patch", patch.make("guide.md", text, text.replace(old, new)))
        (place,) = self.run_json("fix", "propose", self.config, cause, "--actor", "lee", "--patch", f"help={mine}", code=None)["result"]["fix"]["places"]
        return place["state"], place["after"]

    def test_new_words_have_to_be_read(self):
        cause = self.judged("Retention is 30 days.", option=False)
        self.assertEqual(self.tried(cause, "30", "14"), ("review", "Retention is 14 days."))

    def test_a_default_that_only_holds_sometimes(self):
        self.USAGE = self.USAGE.replace("{}", "None").replace("args =", "parser.add_argument('--plan')\nargs =") + "if args.days is None:\n    args.days = 14 if args.plan == 'team' else 7\nprint(args.days)\n"
        cause = self.judged(self.SAID, option=True)
        fix = self.run_json("fix", "propose", self.config, cause, "--actor", "lee", code=None)["result"]["fix"]
        self.assertEqual((fix["states"], fix["patches"]), ({"unwritten": 1}, {}))
        self.assertIn("The evidence shows no single number", fix["places"][0]["note"])

    def test_new_words_without_a_number(self):
        said = "`--days` defaults to 30 days."
        cause = self.judged(said, option=True)
        self.assertEqual(self.tried(cause, "30", "14"), ("settled", "--days defaults to 14 days."))
        self.assertEqual(self.tried(cause, "defaults to 30 days", "defaults to the days of the plan"), ("review", "--days defaults to the days of the plan."))
        fix = self.run_json("fix", "propose", self.config, cause, "--actor", "lee")["result"]["fix"]
        self.assertEqual([(p["state"], p["after"]) for p in fix["places"]], [("settled", "`--days` defaults to 14 days.")])


class FractionTests(FixCase):
    """A number with a fraction goes through every command."""

    SETTINGS = "[retention]\ndays = 14\ntrial = 14\nsize = 2.25\n[export]\nrows = 400\n"

    def test_every_command(self):
        said = "A file has at most 1.5 GB."
        self.write("help/size.md", f"# Size\n\n{said}\n\nWe keep 1.5 GB for everybody.\n")
        self.write("copy/size.md", f"# Size\n\n{said.replace('1.5', '2.5')}\n")
        self.configure(source_toml("help"), source_toml("copy"), source_toml("product", role="behavior"))
        self.selectors.append(selector_toml("size", "retention.size"))
        self.claims.append(claim_toml("size", said, "size", [("help", "size.md")], value=1.5, unit="GB").replace('operator = "eq"', 'operator = "le"'))
        self.evaluate()
        self.cli("extract", self.config, code=None)
        for command in (("audit",), ("watch",), ("impact",), ("compare",), ("statements",), ("review", "list"), ("group", "list"), ("report",)):
            with self.subTest(command):
                self.run_json(*command, self.config, code=None)
                self.assertEqual(self.stderr, "")
        fix = self.propose(self.confirm(said), code=None)
        self.assertEqual(self.states(fix), {"help/size.md:3": ("settled", "A file has at most 2.25 GB.")})
        self.assertEqual(fix["places"][0]["value"], {"decimal": "2.25"})
        self.cli("report", self.config, "--output", self.base / "report", *(x for f in ("html", "markdown", "json", "jsonl", "csv", "xlsx", "sarif") for x in ("--format", f)))
        found = self.result("baseline", "freeze", self.config)
        self.assertTrue(found)
        self.cli("baseline", "verify", self.config)
        self.cli("export", self.config, self.base / "all.zip")
        with self.store() as store:
            claim = store.get("claim:size")
        self.assertIn("1.5 GB", self.cli("explain", self.config, claim.id))
        self.write("other/project.toml", (self.base / "project.toml").read_text(encoding="utf-8"))
        self.cli("init", self.base / "other/project.toml")
        self.cli("import", self.base / "other/project.toml", self.base / "all.zip")
        self.cli("workspace", "check", self.base / "other/project.toml")


if __name__ == "__main__":
    unittest.main()
