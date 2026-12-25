"""Causes and corrections in the window: the whole path of a correction, what the program refuses, and the pages in a real browser."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from typing import get_args, get_type_hints
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import fixing, proving
from kazproof.domain import records as r
from kazproof.interfaces.cli import main
from kazproof.interfaces.window import server
from kazproof.project import load_project
from kazproof.report.texts import VALUES
from kazproof.storage.store import Store
from support.browser import CHROME, Browser, loaded
from support.desk import DeskCase
from support.project import CONFIG, source_toml
from support.window import WindowCase
from test_release import SCENARIOS, ReleaseCase

LONG = "Every export holds the name, the address, the telephone number and the notes of each customer, " * 12
FILES = {
    "product/settings.toml": "[retention]\ndays = 14\n[export]\nrows = 400\nsize = 20\n",
    "help/en/keep.md": "# Keep records\n\nRecords are kept for **30** days.\n",
    "help/en/questions.md": "# Questions\n\n## How long do you keep my records?\n\nRecords are kept for 30 days.\n",
    "help/ar/keep.md": "# حفظ السجلات\n\nتُحفظ السجلات لمدة 30 يومًا.\n",
    "help/ar/questions.md": "# أسئلة\n\n## كم تبقى سجلاتي؟\n\nتُحفظ السجلات لمدة شهر كامل.\n",
    "help/en/export.html": '<!doctype html><html lang="en"><body><h1>Export &amp; share</h1>\n<p>An export has at most <b>500</b> rows.</p>\n<p>A file &lt;img src=x onerror=alert(1)&gt; has at most twenty-five MB.</p></body></html>\n',
    "help/en/details.md": f"# Details\n\n{LONG}and an export has at most 500 rows.\n",
}
PLANNED = [x for x in fixing.WAYS if x not in ("changed", "open")]  # what a trial says about a place
FOUND = list(proving.TOLD)  # what a look at the changed documents says
DAYS, ROWS, SIZE = "retention.days", "export.rows", "export.size"


def console(*args: object) -> tuple[int, dict]:
    """What the console answers. A refusal has no result."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main([*map(str, args), "--json"])
    return code, json.loads(out.getvalue()).get("result", {}) if out.getvalue() else {"error": err.getvalue()}


def linked(config: Path) -> None:
    """Every statement gets its setting. No rule can compare all of them, so a person did it once."""
    for said in console("statements", config)[1]["statements"]:
        key = DAYS if "are kept for" in said["text"] or "تُحفظ" in said["text"] else ROWS if "500" in said["text"] else SIZE if "MB" in said["text"] else ""
        if key:
            code, told = console("review", "link", config, said["claim"], "--question", "behavior", "--source", "product", "--path", "settings.toml", "--key", key, *(["--limit", "maximum"] if key != DAYS else []), "--reason", "The setting", "--actor", "sam")
            assert code != 4, told


class CorrectCase(WindowCase):
    """The product keeps records for 14 days and exports 400 rows. The help says something else in Markdown, in HTML and in Arabic."""

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(temp.cleanup)
        cls.ready = Path(temp.name) / "ready"
        for name, text in FILES.items():
            path = cls.ready / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
        config = cls.ready / "project.toml"
        config.write_text(CONFIG.format(sources=source_toml("help", extra='locales = { ar = ["ar/**"] }') + source_toml("product", role="behavior"), rules=""), encoding="utf-8", newline="\n")
        for command in ("init", "snapshot", "extract"):
            code, told = console(command, config)
            assert code in (0, 1, 3), told
        linked(config)
        for command in (("audit", config), *(("review", "decide", config, x["claim"], "--verdict", "contradicted", "--reason", "It says something else in words", "--actor", "sam")
                                            for x in console("statements", config)[1]["statements"] if "MB" in x["text"] or "شهر" in x["text"]), ("audit", config)):
            code, told = console(*command)
            assert code in (0, 1, 3), told

    def setUp(self):
        super().setUp()
        shutil.copytree(self.ready, self.base, dirs_exist_ok=True)
        self.other = self.base / "console" / "project.toml"
        shutil.copytree(self.ready, self.other.parent)
        self.project = self.known()
        self.person("Sam")

    def person(self, name: str) -> None:
        self.ask("person.set", person=name)

    def see(self, what: str, **given) -> dict:
        return self.ask(f"correct.{what}", project=self.project, **given)

    def do(self, what: str, **given) -> dict:
        return self.job(f"correct.{what}", project=self.project, **given)["outcome"]["result"]

    def refused(self, what: str, **given) -> str:
        """The sentence of the program. Nothing may be recorded."""
        before = records(self.config)
        told = self.job(f"correct.{what}", state="failed", project=self.project, **given)
        self.assertEqual(records(self.config), before)
        self.assertNotEqual(told["code"], 4, told)
        return told["error"]

    def proposal(self, key: str) -> dict:
        (found,) = [p for p in self.see("list")["proposals"] if key in p["title"] or key in p["mechanism"]]
        return found

    def cause(self, key: str = DAYS) -> str:
        return self.do("confirm", ids=[self.proposal(key)["id"]], reason="Read all of them")["causes"][0]["id"]

    def fix(self, key: str = DAYS, editor: str = "Lee") -> dict:
        cause = self.cause(key)
        self.person(editor)
        return self.do("propose", cause=cause)["fix"]

    def approved(self, key: str = DAYS) -> dict:
        fix = self.fix(key)
        self.person("Kim")
        return self.do("approve", fix=fix["id"], revision=1, reason="Good words")["fix"]

    def edit(self, name: str, old: str, new: str) -> None:
        for base in (self.base, self.other.parent):
            text = (base / name).read_bytes().decode("utf-8")
            self.assertIn(old, text)
            (base / name).write_bytes(text.replace(old, new).encode("utf-8"))

    def change(self) -> None:
        """A person puts the words about the days into the documents."""
        self.edit("help/en/keep.md", "**30**", "**14**")
        self.change_rest()

    def change_rest(self) -> None:
        self.edit("help/en/questions.md", "30 days", "14 days")
        self.edit("help/ar/keep.md", "30 يومًا", "14 يومًا")
        self.edit("help/ar/questions.md", "شهر كامل", "14 يومًا")


def timeless(text: str) -> str:
    """The two copies are changed one after the other, so a second can lie between them."""
    return re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z?", "TIME", text)


def records(config: Path) -> list[str]:
    """Everything that is stored, without the moment."""
    with Store.open(load_project(config).state, readonly=True) as store:
        said = [json.dumps([x.to_dict() if hasattr(x, "to_dict") else repr(x) for x in store.history(ident)], ensure_ascii=False, sort_keys=True) for kind in store.kinds() for ident in store.ids(kind)]
    return sorted(map(timeless, said))


class PathTests(CorrectCase):
    """The same step in the window and on the console, in two copies of one project. Both have the same records afterwards."""

    def both(self, what: str, given: dict, *words: object) -> dict:
        done = self.do(what, **given)
        code, told = console(*words[:2], self.other, *words[2:], "--actor", self.home.person)
        self.assertIn(code, (0, 1, 3), told)
        self.assertEqual(*(json.loads(timeless(json.dumps(x))) for x in (told, done)))
        self.assertEqual(records(self.config), records(self.other))
        self.assertEqual(self.see("list")["causes"] != [], True)
        return done

    def test_from_a_finding_to_a_verified_correction(self):
        found = self.proposal(DAYS)["id"]
        cause = self.both("confirm", {"ids": [found], "reason": "Read all of them"}, "group", "confirm", found, "--reason", "Read all of them")["causes"][0]["id"]
        self.assertEqual(self.see("cause", cause=cause)["cause"]["status"], "confirmed")
        self.person("Lee")
        fix = self.both("propose", {"cause": cause, "summary": "Say 14 days"}, "fix", "propose", cause, "--summary", "Say 14 days")["fix"]
        self.assertEqual((fix["status"], fix["states"]), ("proposed", {"settled": 3}))
        self.person("Kim")
        self.both("approve", {"fix": fix["id"], "revision": 1, "reason": "Good words"}, "fix", "approve", fix["id"], "--revision", 1, "--reason", "Good words")
        self.assertEqual((self.base / "help/en/keep.md").read_text(encoding="utf-8"), FILES["help/en/keep.md"])  # KazProof changed nothing.
        self.edit("help/en/keep.md", "**30**", "**14**")
        first = self.both("applied", {"id": fix["id"]}, "fix", "applied", fix["id"])["fix"]
        self.assertEqual((first["status"], first["approved_by"], first["states"]), ("applied", "Kim", {"right": 1, "waits": 2}))
        self.edit("help/en/questions.md", "30 days", "14 days")
        self.edit("help/ar/keep.md", "30 يومًا", "14 يومًا")
        self.assertEqual(self.both("applied", {"id": fix["id"], "summary": "All pages"}, "fix", "applied", fix["id"], "--summary", "All pages")["fix"]["status"], "awaiting_verification")
        self.assertEqual({m["status"] for m in self.see("cause", cause=cause)["cause"]["members"]}, {"awaiting_verification"})  # Only a verification closes them.
        self.person("Ann")
        done = self.both("verify", {"fix": fix["id"], "reason": "Read every page"}, "fix", "verify", fix["id"], "--reason", "Read every page")
        self.assertEqual((done["verified"], done["fix"]["verifier"]), (True, "Ann"))
        found = self.see("cause", cause=cause)["cause"]
        self.assertEqual((found["status"], {m["status"] for m in found["members"]}, found["fix"]["id"]), ("resolved", {"closed"}, fix["id"]))
        (proof,) = self.see("fix", fix=fix["id"])["fix"]["verifications"]
        self.assertEqual((proof["outcome"], proof["verifier"], [(p["before"], p["after"], p["control"]) for p in proof["places"]][0]),
                         ("verified", "Ann", ("تُحفظ السجلات لمدة 30 يومًا.", "تُحفظ السجلات لمدة 14 يومًا.", "contradicted")))
        self.assertTrue(proof["receipts"])

    def test_reading_is_what_the_console_shows(self):
        fix = self.fix()
        list_ = self.see("list")
        self.assertEqual({k: v for k, v in console("group", "show", self.config, fix["cause"])[1]["cause"].items()}, {k: v for k, v in self.see("cause", cause=fix["cause"])["cause"].items() if k not in ("partial", "own", "busy", "fix")})
        self.assertEqual(console("fix", "show", self.config, fix["id"])[1]["fix"], {k: v for k, v in self.see("fix", fix=fix["id"])["fix"].items() if k != "own"})
        self.assertEqual(console("group", "list", self.config, "--all")[1]["proposals"], list_["proposals"])
        self.assertEqual([c["fix"]["id"] for c in list_["causes"]], [fix["id"]])

    def test_changes_of_a_cause(self):
        days, rows, size = (self.proposal(x) for x in (DAYS, ROWS, "MB"))
        alone = self.proposal("شهر")["id"]
        said = {"title": "سبب <b>واحد</b>", "mechanism": "The setting was changed later", "remedy": "Say the present value", "owner": "translation"}
        told = [f"--{k}={v}" for k, v in said.items()]
        one = self.both("confirm", {"ids": days["findings"][:2], **said, "reason": "-x"}, "group", "confirm", *days["findings"][:2], *told, "--reason=-x")["causes"][0]["id"]
        self.both("join", {"cause": one, "findings": [days["findings"][2], alone], "reason": "Same"}, "group", "join", one, days["findings"][2], alone, "--reason", "Same")
        self.assertEqual(len(self.see("cause", cause=one)["cause"]["members"]), 4)
        self.both("confirm", {"ids": [one], "title": "Records", "mechanism": "Old", "remedy": "Say 14", "reason": "Clearer"}, "group", "confirm", one, "--title", "Records", "--mechanism", "Old", "--remedy", "Say 14", "--reason", "Clearer")
        apart = self.both("split", {"cause": one, "findings": [days["findings"][0]], **said, "reason": "Other"}, "group", "split", one, days["findings"][0], *told, "--reason", "Other")["causes"]
        self.assertEqual(self.see("cause", cause=one)["cause"]["status"], "split")
        two = self.both("confirm", {"ids": [rows["id"]], "reason": "Read"}, "group", "confirm", rows["id"], "--reason", "Read")["causes"][0]["id"]
        joined = self.both("merge", {"causes": [apart[0]["id"], two], **said, "reason": "One"}, "group", "merge", apart[0]["id"], two, *told, "--reason", "One")["causes"][0]["id"]
        self.both("withdraw", {"cause": joined, "reason": "No"}, "group", "withdraw", joined, "--reason", "No")
        self.assertEqual(self.see("cause", cause=joined)["cause"]["status"], "withdrawn")
        self.both("confirm", {"ids": [size["id"]], "reason": "Read"}, "group", "confirm", size["id"], "--reason", "Read")

    def test_who_acts_and_when(self):
        cause = self.proposal(DAYS)["id"]
        self.both("confirm", {"ids": [cause], "reason": "Read"}, "group", "confirm", cause, "--reason", "Read")
        self.both("owner", {"cause": cause, "owner": "translation", "dispute": False, "reason": "The Arabic page"}, "group", "assign", cause, "--owner", "translation", "--reason", "The Arabic page")
        self.both("owner", {"cause": cause, "owner": "product", "dispute": True, "reason": "It should keep 30"}, "group", "dispute", cause, "--owner", "product", "--reason", "It should keep 30")
        found = self.see("cause", cause=cause)["cause"]
        self.assertEqual((found["status"], found["owner"], found["partial"]), ("disputed", "translation", True))
        self.assertIn("took part", self.refused("owner", cause=cause, owner="docs", dispute=False, reason="Mine"))
        self.person("Kim")
        self.assertFalse(self.see("cause", cause=cause)["cause"]["partial"])
        self.both("owner", {"cause": cause, "owner": "docs", "dispute": False, "reason": "The guide is wrong"}, "group", "assign", cause, "--owner", "docs", "--reason", "The guide is wrong")
        self.both("wait", {"cause": cause, "until": "2099-05-01", "reason": "Next book"}, "review", "triage", cause, "--status", "deferred", "--until", "2099-05-01T00:00:00Z", "--reason", "Next book")
        self.assertEqual(self.see("cause", cause=cause)["cause"]["until"], "2099-05-01T00:00:00Z")
        self.assertEqual([c["until"] for c in self.see("list")["causes"]], ["2099-05-01T00:00:00Z"])
        self.both("wait", {"cause": cause, "reason": "Now"}, "review", "triage", cause, "--status", "triaged", "--reason", "Now")
        self.assertFalse(self.see("cause", cause=cause)["cause"]["until"])

    def test_rejecting_and_own_words(self):
        cause = self.cause("MB")
        console("group", "confirm", self.other, cause, "--reason", "Read all of them", "--actor", "Sam")
        self.person("Lee")
        fix = self.both("propose", {"cause": cause}, "fix", "propose", cause)["fix"]
        self.assertEqual([p["state"] for p in fix["places"]], ["unwritten"])
        (place,) = self.see("fix", fix=fix["id"])["fix"]["places"]
        self.assertIn("&lt;img src=x", place["passage"])
        self.both("reject", {"fix": fix["id"], "revision": 1, "reason": "No words"}, "fix", "reject", fix["id"], "--revision", 1, "--reason", "No words")
        ident, new = place["occurrence"].partition("@")[0], "A file <i>of any kind</i> has at most 20 MB = small."
        fix = self.both("propose", {"cause": cause, "words": [{"place": ident, "text": new}]}, "fix", "propose", cause, "--words", f"{ident}={new}")["fix"]
        self.assertEqual((fix["places"][0]["after"], fix["places"][0]["words"]), ("A file of any kind has at most 20 MB = small.", new))
        self.assertIn(f"+<p>{new}</p>", fix["patches"]["help"])
        self.assertEqual((self.base / "help/en/export.html").read_bytes().decode(), FILES["help/en/export.html"])


class ConsoleTests(CorrectCase):
    """What the console got for the window."""

    def words(self, *own: str, code: int = 0) -> dict:
        got, told = console("fix", "propose", self.config, self.found, *(x for w in own for x in ("--words", w)), "--actor", "Lee")
        self.assertEqual(got, code, told)
        return told

    def test_own_words_for_a_place(self):
        """A trial says what is known about them: a rule can judge the first ones, nobody the second ones, and the third ones are still wrong."""
        self.found = self.cause()
        places = console("fix", "show", self.config, self.words()["fix"]["id"])[1]["fix"]["places"]
        (ident,) = [p["occurrence"].partition("@")[0] for p in places if p["place"] == "help/en/keep.md:3"]
        self.assertEqual({p["place"]: p["passage"] for p in places}["help/en/keep.md:3"], "Records are kept for **30** days.")
        for said, after, state in (("Records are kept for *14* days.", "Records are kept for 14 days.", "settled"), ("We delete your records after two weeks.", "We delete your records after two weeks.", "review"), ("Records are kept for **15** days.", "Records are kept for 15 days.", "wrong")):
            with self.subTest(said):
                fix = self.words(f"{ident}={said}", code=int(state == "wrong"))["fix"]
                (place,) = [p for p in fix["places"] if p["occurrence"].startswith(ident)]
                self.assertEqual((place["after"], place["words"], place["state"]), (after, said, state))
                self.assertEqual(sorted(p["state"] for p in fix["places"]), sorted(["settled", "settled", state]))  # The rules still write the others.
                self.assertIn(f"+{said}\n", fix["patches"]["help"])

    def test_own_words_that_do_not_fit(self):
        self.found = self.cause("MB")
        ident = self.words()["fix"]["places"][0]["occurrence"].partition("@")[0]
        before = records(self.config)
        for own, why in ((f"{ident}=", "--words"), (f"{ident}=  \n ", "write the new words"), (f"{ident}={FILES['help/en/export.html'].split('<p>')[2].partition('</p>')[0]}", "stand there already"), ("occ:0=x", "no place of this correction"), (ident, "--words")):
            self.assertIn(why, self.words(own, code=2)["error"], own)
        self.assertEqual(records(self.config), before)

    def test_line_ends_of_the_file_stay(self):
        path = self.base / "help/en/keep.md"
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        console("watch", self.config)
        self.found = self.cause()
        ident = next(p["occurrence"] for p in self.words()["fix"]["places"] if p["place"] == "help/en/keep.md:3").partition("@")[0]
        self.assertIn("+Records are kept\r\n+for 14 days.\r\n", self.words(f"{ident}=Records are kept\nfor 14 days.")["fix"]["patches"]["help"])

    def test_a_cause_with_everything(self):
        found = self.proposal(DAYS)["id"]
        shown = console("group", "show", self.config, found)[1]["cause"]
        self.assertEqual((shown["status"], shown["history"], len(shown["members"])), ("proposal", [], 3))
        self.assertIn({"occurrence": shown["members"][2]["places"][0]["occurrence"], "place": "help/ar/keep.md:3", "language": "ar", "text": "تُحفظ السجلات لمدة 30 يومًا."}, [m["places"][0] for m in shown["members"]])
        cause = self.cause()
        self.assertEqual([(h["status"], h["actor"], h["reason"]) for h in console("group", "show", self.config, cause)[1]["cause"]["history"]], [("confirmed", "Sam", "Read all of them")])
        text = self.cli("group", "show", self.config, cause)
        for said in ("help/ar/keep.md:3  تُحفظ السجلات لمدة 30 يومًا.", "confirmed by Sam", "3 findings"):
            self.assertIn(said, text)
        for bad in ("cause:nothing", shown["findings"][0]):
            self.assertEqual(console("group", "show", self.config, bad)[0], 2)

    def test_an_earlier_revision_decides_nothing(self):
        fix = self.fix()
        console("fix", "reject", self.config, fix["id"], "--reason", "No", "--actor", "Kim")
        before = records(self.config)
        for words in (("fix", "approve", f"{fix['id']}@1"), ("fix", "applied", f"{fix['id']}@1"), ("group", "withdraw", f"{fix['cause']}@1") if self.see("cause", cause=fix["cause"])["cause"]["history"][1:] else ("fix", "verify", f"{fix['id']}@1")):
            code, told = console(*words[:2], self.config, words[2], *(["--reason", "x"] if words[1] != "applied" else []), "--actor", "Kim")
            self.assertEqual(code, 2)
            self.assertIn("earlier revision", told["error"])
        self.assertEqual(records(self.config), before)


class RefusalTests(CorrectCase):
    """The program refuses, and the page gets its sentence. Nothing is recorded, and nobody gets around it."""

    def test_nobody_approves_or_verifies_own_words(self):
        fix = self.fix()
        self.assertTrue(self.see("fix", fix=fix["id"])["fix"]["own"])  # The page says it before the click.
        for name in ("Lee", " lee ", "LEE"):
            self.person(name)
            self.assertIn("wrote a part", self.refused("approve", fix=fix["id"], revision=1, reason="Mine"))
        self.person("Kim")
        self.assertFalse(self.see("fix", fix=fix["id"])["fix"]["own"])
        self.do("approve", fix=fix["id"], revision=1, reason="Good")
        self.change()
        self.do("applied", id=fix["id"])
        self.person("Lee")
        self.assertIn("wrote a part", self.refused("verify", fix=fix["id"], reason="Mine"))
        self.person("Ann")
        self.assertTrue(self.do("verify", fix=fix["id"], reason="Read")["verified"])

    def test_whoever_writes_other_words_than_approved_is_a_writer(self):
        fix = self.approved()
        self.change()
        self.edit("help/en/keep.md", "Records are kept for **14** days.", "We keep your records for **14** days.")
        done = self.do("applied", id=fix["id"])["fix"]
        self.assertEqual((done["approved_by"], done["editor"]), (None, "Kim"))
        self.assertTrue(self.see("fix", fix=fix["id"])["fix"]["own"])
        self.assertIn("wrote a part", self.refused("verify", fix=fix["id"], reason="Mine"))

    def test_without_a_name_nothing_is_decided(self):
        fix, found = self.fix(), self.proposal(ROWS)["id"]
        self.person("")
        cause = fix["cause"]
        for what, given in (("confirm", {"ids": [found], "reason": "x"}), ("join", {"cause": cause, "findings": [found], "reason": "x"}), ("merge", {"causes": [cause, found], "reason": "x"}), ("split", {"cause": cause, "findings": [found], "reason": "x"}),
                            ("withdraw", {"cause": cause, "reason": "x"}), ("owner", {"cause": cause, "owner": "docs", "dispute": False, "reason": "x"}), ("wait", {"cause": cause, "reason": "x"}), ("propose", {"cause": cause}),
                            ("approve", {"fix": fix["id"], "revision": 1, "reason": "x"}), ("reject", {"fix": fix["id"], "revision": 1, "reason": "x"}), ("applied", {"id": cause}), ("verify", {"fix": fix["id"], "reason": "x"})):
            with self.subTest(what):
                self.assertIn("say who you are first", self.refused(what, **given))
        self.assertEqual(self.see("list")["person"], "")  # Reading needs no name.

    def test_a_correction_that_changed_since_it_was_shown(self):
        fix = self.fix()
        (place, *_) = self.see("fix", fix=fix["id"])["fix"]["places"]
        self.do("propose", cause=fix["cause"], words=[{"place": place["occurrence"].partition("@")[0], "text": "تُحفظ السجلات لمدة 14 يومًا فقط."}])
        self.person("Kim")
        for what in ("approve", "reject"):
            self.assertIn("has changed since revision 1", self.refused(what, fix=fix["id"], revision=1, reason="Good"))
        self.do("approve", fix=fix["id"], revision=2, reason="Good")
        self.assertIn("revision", self.refused("approve", fix=fix["id"], revision=2, reason="Again"))

    def test_an_earlier_revision_cannot_be_named(self):
        fix = self.fix()
        self.person("Kim")
        self.do("reject", fix=fix["id"], revision=1, reason="No")
        for what in ("approve", "verify"):
            self.assertIn("earlier revision", self.refused(what, fix=f"{fix['id']}@1", reason="x", **({"revision": 1} if what == "approve" else {})))

    def test_a_document_that_changed_after_the_proposal(self):
        fix = self.fix()
        self.edit("help/en/keep.md", "# Keep records", "# Keep all records")
        console("watch", self.config)
        self.person("Kim")
        self.assertIn("help/en/keep.md changed after the proposal", self.refused("approve", fix=fix["id"], revision=1, reason="Good"))
        again = self.do("propose", cause=fix["cause"])["fix"]
        self.assertIn("# Keep all records", again["patches"]["help"])
        self.assertIn("Kim wrote a part", self.refused("approve", fix=fix["id"], revision=again["revision"], reason="Good"))

    def test_documents_that_were_read_but_not_compared(self):
        cause = self.cause()
        self.edit("help/en/keep.md", "**30**", "**31**")
        console("snapshot", self.config)
        self.assertIn("kazproof watch", self.refused("propose", cause=cause))

    def test_nothing_was_changed(self):
        fix = self.fix()
        self.assertIn("only proposed", self.refused("applied", id=fix["id"]))
        self.person("Kim")
        self.do("approve", fix=fix["id"], revision=1, reason="Good")
        self.refused("applied", id=fix["id"])
        self.refused("verify", fix=fix["id"], reason="Read")

    def test_what_a_correction_blocks(self):
        fix = self.fix()
        self.assertTrue(self.see("cause", cause=fix["cause"])["cause"]["busy"])
        found = self.see("cause", cause=fix["cause"])["cause"]["findings"]
        self.refused("withdraw", cause=fix["cause"], reason="x")
        self.refused("split", cause=fix["cause"], findings=found[:1], title="a", mechanism="b", remedy="c", reason="x")
        self.assertTrue(self.see("cause", cause=fix["cause"])["cause"]["own"])
        self.refused("wait", cause=fix["cause"], until="2099-01-01", reason="Later")  # A writer cannot lay the own mistake aside.

    def test_requests_that_do_not_fit(self):
        cause = self.cause()
        for given in ({"until": "tomorrow"}, {"until": "2001-01-01"}):
            self.refused("wait", cause=cause, reason="x", **given)
        self.refused("approve", fix="--json", revision=1, reason="x")
        self.refused("confirm", ids=["finding:nothing"], reason="x")
        self.refused("withdraw", cause=cause, reason="  ")
        for what, given in (("owner", {"cause": cause, "owner": "me", "dispute": False, "reason": "x"}), ("propose", {"cause": cause, "actor": "Kim"}), ("approve", {"fix": "x", "reason": "x"})):  # Nobody acts under another name.
            self.assertEqual(self.call(f"/api/start/correct.{what}", project=self.project, **given)["code"], 2)

    def test_the_second_of_two_equal_requests(self):
        fix = self.fix()
        self.person("Kim")
        told = [self.call("/api/start/correct.approve", project=self.project, fix=fix["id"], revision=1, reason="Good")["job"] for _ in range(2)]
        ended = []
        for ident in told:
            while (now := json.loads(self.send("GET", f"/api/jobs/{ident}")[2]))["state"] in ("waiting", "running"):
                pass
            ended.append(now["state"])
        self.assertEqual(ended, ["done", "failed"])
        self.assertEqual([h["status"] for h in self.see("fix", fix=fix["id"])["fix"]["history"]], ["proposed", "approved"])


class FileTests(CorrectCase):
    """The change as a file is the one of the console, and it does what the page says."""

    def patch(self, fix: dict) -> str:
        (file,) = self.see("files", fix=fix["id"], revision=fix["revision"])["files"]
        self.assertEqual(file["name"], "help.patch")
        status, _, data = self.send("GET", f"/api/files/{file['token']}")
        self.assertEqual(status, 200)
        folder = self.base / "out"
        shutil.rmtree(folder, ignore_errors=True)
        self.assertEqual(console("fix", "show", self.config, fix["id"], "--output", folder)[0], 0)
        self.assertEqual(data, (folder / "help.patch").read_bytes())
        return data.decode("utf-8")

    def test_arabic_words(self):
        text = self.patch(self.fix())
        self.assertIn("-تُحفظ السجلات لمدة 30 يومًا.\n+تُحفظ السجلات لمدة 14 يومًا.\n", text)
        self.assertIn("+Records are kept for **14** days.\n", text)

    def test_markup_and_very_long_lines(self):
        fix = self.fix(ROWS)
        text = self.patch(fix)
        self.assertIn("+<p>An export has at most <b>400</b> rows.</p>\n", text)
        self.assertIn(f"+{LONG}and an export has at most 400 rows.\n", text)
        self.person("Kim")
        self.do("approve", fix=fix["id"], revision=1, reason="Good")
        self.edit("help/en/export.html", "<b>500</b>", "<b>400</b>")
        self.edit("help/en/details.md", "500 rows", "400 rows")
        self.assertEqual(self.do("applied", id=fix["id"])["fix"]["states"], {"right": 2})

    def test_twice_and_only_for_this_correction(self):
        fix = self.fix()
        self.assertEqual(self.patch(fix), self.patch(fix))
        self.assertEqual(self.send("GET", "/api/files/nothing")[0], 404)
        self.assertEqual(self.ask("correct.files", ok=False, project=self.project, fix="fix:nothing", revision=1)["code"], 2)


class AfterwardsTests(CorrectCase):
    def test_a_mistake_that_comes_back(self):
        fix = self.approved()
        self.change()
        self.do("applied", id=fix["id"])
        self.person("Ann")
        self.do("verify", fix=fix["id"], reason="Read")
        self.edit("help/en/keep.md", "**14**", "**30**")
        console("watch", self.config)
        found = self.see("list")["causes"][0]
        self.assertEqual((found["status"], found["fix"]["status"]), ("confirmed", "reopened"))
        self.person("Lee")
        again = self.do("propose", cause=found["id"])["fix"]
        self.assertEqual([p["place"] for p in again["places"]], ["help/en/keep.md:3"])

    def test_still_wrong(self):
        fix = self.approved()
        self.change()
        self.edit("help/en/keep.md", "**14**", "**15**")
        states = self.do("applied", id=fix["id"])["fix"]["states"]
        self.assertEqual(states, {"right": 2, "wrong": 1})
        self.person("Ann")
        done = self.do("verify", fix=fix["id"], reason="Read")
        self.assertEqual((done["verified"], done["fix"]["status"]), (False, "failed"))
        found = self.see("cause", cause=fix["cause"])["cause"]
        self.assertEqual(({m["status"] for m in found["members"]} & {"closed"}, found["fix"]["status"]), (set(), "failed"))
        self.assertEqual([v["outcome"] for v in self.see("fix", fix=fix["id"])["fix"]["verifications"]], ["failed"])

    def test_a_place_that_somebody_has_to_read(self):
        """No rule can judge the new words, and a verification alone does not make them right."""
        fix = self.approved("MB")
        self.edit("help/en/export.html", "at most twenty-five MB", "at most twenty MB")
        found = self.do("applied", id=fix["id"])["fix"]
        self.person("Ann")
        self.assertEqual(found["places"][0]["state"], "review")
        self.assertFalse(self.do("verify", fix=fix["id"], reason="Read")["verified"])


@unittest.skipUnless(CHROME, "needs Chrome or Edge")
class ReadingTests(WindowCase, ReleaseCase):
    """The product breaks a promise of the policy, and somebody deletes the promise. No rule can say whether nobody promises it any more."""

    def test_whoever_verifies_says_what_they_read(self):
        self.prepare()
        self.step(SCENARIOS["only the Regulated plan gets 14 days"])
        project = self.known(self.config)
        self.ask("person.set", person="Sam")
        row = next(x for x in self.ask("correct.list", project=project)["proposals"] if x["places"] == ["policy/support.md:3"])
        self.job("correct.confirm", project=project, ids=[row["id"]], reason="Read it")
        policy, claims = self.root / "policy/support.md", self.root / "claims.toml"
        policy.write_text(policy.read_text(encoding="utf-8").replace("Records on the Regulated plan are kept for 30 days.", "Ask us about the Regulated plan."), encoding="utf-8", newline="\n")
        parts = claims.read_text(encoding="utf-8").split("\n[[claims]]\n")
        claims.write_text("\n[[claims]]\n".join(p for p in parts if not p.startswith('id = "duty"')), encoding="utf-8", newline="\n")
        self.cli("snapshot", self.config, code=None)
        self.cli("claims", self.config, claims, code=None)
        self.ask("person.set", person="Lee")
        fix = self.job("correct.applied", project=project, id=row["id"])["outcome"]["result"]["fix"]
        self.assertEqual(fix["states"], {"inspect": 1})
        self.ask("person.set", person="Ann")
        with Browser() as page:
            page.open(self.address(f"/project/{project}/correct/fix/{fix['id']}"))
            page.wait("document.querySelector('.decision > .field textarea')")
            page.fill(".decision > .field textarea", "Read the policy")
            page.click("button.primary", "Verify the correction")
            page.wait("document.getElementById('page').innerText.includes('Places that only a person can check')")
            self.assertNotEqual(self.ask("correct.fix", project=project, fix=fix["id"])["fix"]["status"], "verified")  # Nobody said yet that they read it.
            page.fill(".decision > .field textarea", "Read the policy, nothing promises it")
            page.click(".decision fieldset label")
            page.click("button.primary", "Verify the correction")
            page.wait("document.getElementById('page').innerText.includes('Places that no rule could check and a person read: 1')")
            self.assertEqual(page.errors, [])
        done = self.ask("correct.fix", project=project, fix=fix["id"])["fix"]
        self.assertEqual((done["status"], done["verifier"], done["verifications"][-1]["places"][0]["verdict"]), ("verified", "Ann", "inspected"))


class TextTests(unittest.TestCase):
    """Every state that the program can answer has a name, and the names are those of the reports."""

    def test_every_state_has_its_words(self):
        for column, language in enumerate(("en", "ar")):
            texts = json.loads((server.WEB / "texts" / f"correct.{language}.json").read_text(encoding="utf-8"))
            self.assertNotIn("KazProof", texts["correct.next.one"])  # An earlier audit may have found it.
            for ours, theirs in (("owner", "owner"), ("severity", "severity"), ("finding", "status"), ("cause", "cause"), ("fix", "correction")):
                for key, names in VALUES[theirs].items():
                    self.assertEqual(texts[f"correct.{ours}.{key}"], names[column])
            statuses = {kind: get_args(get_type_hints(kind)["status"]) for kind in (r.Cause, r.Remediation)}
            for prefix, keys in (("cause", (*statuses[r.Cause], "proposal")), ("fix", statuses[r.Remediation]), ("finding", r.STATUSES), ("owner", r.OWNERS), ("severity", r.SEVERITIES),
                                 ("next", (*(x for x in statuses[r.Remediation]), "one", "none", "proposal", "disputed", "resolved", "merged", "split", "withdrawn")),
                                 ("place", PLANNED), ("place", ("changed", "open")), ("found", FOUND), ("found", [f"{x}.next" for x in FOUND if x not in ("right", "gone")]), ("place", [f"{x}.next" for x in PLANNED])):
                self.assertEqual([k for k in keys if f"correct.{prefix}.{k}" not in texts], [], prefix)


@unittest.skipUnless(CHROME, "needs Chrome or Edge")
class PageTests(CorrectCase):
    def setUp(self):
        super().setUp()
        self.page = self.enterContext(Browser())

    def open(self, rest: str = "") -> None:
        self.page.open("about:blank")
        self.page.open(self.address(f"/project/{self.project}/correct{rest}"))
        self.page.wait("document.body.dataset.ready")

    def says(self, text: str) -> None:
        self.page.wait(f"document.getElementById('page').innerText.includes({json.dumps(text)})")

    def calm(self) -> None:
        """No failure in the page, and nothing was asked from anywhere else."""
        self.assertEqual(self.page.errors, [])
        self.assertEqual([x for x in self.page.asked if not x.startswith((f"http://127.0.0.1:{self.port}/", "about:", "data:", "blob:"))], [])

    def test_the_whole_path_with_the_mouse(self):
        page = self.page
        self.open()
        page.click(".item button", "Show the cause")
        page.fill(".decision > .field textarea", "Read all of them")
        page.click("button.primary", "Confirm the cause")
        self.says("The cause is confirmed.")
        self.says("You, Sam, count as the writer.")  # before the click
        page.click("button.primary", "Propose a correction")
        self.says("You wrote a part of this correction, so somebody else has to approve it.")
        self.assertNotIn("Approve the correction", page.js("[...document.querySelectorAll('button')].map(b => b.innerText).join('|')"))
        fix = self.see("list")["causes"][0]["fix"]["id"]
        self.assertTrue(page.js("decodeURIComponent(location.hash)").endswith(f"/correct/fix/{fix}"))
        self.person("Kim")
        self.open(f"/fix/{fix}")
        page.click("button.primary", "Approve the correction")
        self.says("Fill in the marked field first.")
        page.fill(".decision > .field textarea", "Good words")
        page.js("(() => { const b = document.querySelector('.decision button.primary'); b.click(); b.click(); b.click(); })()")  # A hasty hand.
        self.says("Now a person changes the documents.")
        self.says("KazProof never changes your documents.")
        self.assertEqual([h["status"] for h in self.see("fix", fix=fix)["fix"]["history"]], ["proposed", "approved"])
        self.assertEqual(len([x for x in page.asked if x.endswith("/api/start/correct.approve")]), 1)  # The program would refuse the others. They were never sent.
        page.click("button.primary", "Read the documents again")
        self.says("The old words are still in the documents")  # The usual mistake: nothing was changed or saved yet.
        self.says("has changed since it was found wrong")
        self.change()
        page.click("button.primary", "Read the documents again")
        self.says("What KazProof found when it read again")
        self.person("Sam")
        self.open(f"/fix/{fix}")
        self.says("You wrote a part of this correction, so somebody else has to verify it.")
        self.assertNotIn("Verify the correction", page.js("[...document.querySelectorAll('button')].map(b => b.innerText).join('|')"))
        self.person("Ann")
        self.open(f"/fix/{fix}")
        page.fill(".decision > .field textarea", "Read every page")
        page.click("button.primary", "Verify the correction")
        self.says("The same check finds the mistake there")
        self.says("What was not checked")
        page.click(".crumb a")
        page.click(".stages button[data-step=done]")
        self.says("Records are kept for 30 days.")
        self.assertEqual({m["status"] for m in self.see("cause", cause=self.see("list")["causes"][0]["id"])["cause"]["members"]}, {"closed"})
        self.calm()

    def test_a_refusal_is_the_sentence_of_the_program(self):
        """Somebody else was faster. The page shows why it was refused, and what was typed is still there."""
        fix = self.fix()
        self.person("Kim")
        self.open(f"/fix/{fix['id']}")
        self.do("reject", fix=fix["id"], revision=1, reason="Not now")
        self.page.fill(".decision > .field textarea", "Good words")
        self.page.click("button.primary", "Approve the correction")
        self.says("has changed since revision 1")
        self.says("Nothing was changed.")
        self.assertEqual(self.page.js("document.querySelector('.decision > .field textarea').value"), "Good words")
        self.assertFalse(self.page.js("document.querySelector('.decision button.primary').disabled"))
        self.calm()

    def test_a_refusal_in_arabic(self):
        """The reason itself has words of the window, and no number of a record stands in them."""
        fix = self.fix()
        self.home.set(language="ar", person="Kim")
        self.open(f"/fix/{fix['id']}")
        self.do("reject", fix=fix["id"], revision=1, reason="Not now")
        self.page.fill(".decision > .field textarea", "صحيح")
        self.page.click(".decision button.primary")
        self.page.wait("document.querySelector('.refused .k-program')")
        if out := os.environ.get("SHOTS"):
            self.page.picture(f"{out}/refused-ar.png")
        shown = self.page.text(".refused .k-program p")
        self.assertRegex(shown, "[\u0600-\u06ff]{3}")
        self.assertNotRegex(self.page.text(".refused"), "fix:[0-9a-f]{8}")
        self.assertEqual(self.page.js("document.querySelector('.refused .k-program p:last-child').lang"), "en")
        self.calm()

    def test_both_languages_narrow_and_wide(self):
        """HTML of a document stays text, nothing runs over the edge, and every field has a name."""
        page, days = self.page, self.fix()
        rows, size = self.fix(ROWS), self.fix("MB")
        one = self.proposal("شهر")["id"]
        for language, look, width in (("en", "dark", 1280), ("ar", "light", 1280), ("ar", "dark", 400), ("en", "light", 400)):
            self.ask("person.set", language=language, look=look)
            page.size(width)
            for rest in ("", f"/cause/{one}", f"/cause/{days['cause']}", f"/fix/{days['id']}", f"/fix/{rows['id']}", f"/fix/{size['id']}"):
                with self.subTest(rest, language=language, width=width):
                    self.open(rest)
                    page.js("document.querySelectorAll('details').forEach(d => { d.open = true; })")
                    self.assertEqual(page.js("document.documentElement.dir"), "rtl" if language == "ar" else "ltr")
                    self.assertLessEqual(page.js("document.documentElement.scrollWidth"), width)
                    self.assertEqual(page.js("[...document.querySelectorAll('.card, .change, .side, .words, .patch, .line, .stages button, .way li')].filter(x => x.scrollWidth > x.clientWidth + 1).map(x => x.className + ': ' + x.innerText.slice(0, 60))"), [])  # Nothing is cut off.
                    self.assertEqual(page.js("[...document.querySelectorAll('#page input, #page select, #page textarea')].filter(x => !x.labels.length).length"), 0)
                    self.assertEqual(page.js("[...document.querySelectorAll('#page button')].filter(x => !x.innerText.trim() && !x.ariaLabel && x.offsetParent).length"), 0)
                    self.assertEqual(page.js("document.querySelectorAll('#page img, #page b, #page script').length"), 0)
                    self.assertNotIn("correct.", page.text("#page"))
                    self.assertNotRegex(page.text("#page"), r"\{\w+\}|undefined|null|\[object")
        self.assertIn("<img src=x onerror=alert(1)>", page.text("#page"))
        self.calm()

    def test_sentences_of_the_program_in_arabic(self):
        """What has fixed words is said in Arabic, and the original stays below it."""
        cause = self.see("cause", cause=self.cause())["cause"]
        self.assertRegex(cause["remedy"], "^State .+ in every place")
        self.ask("person.set", language="ar")
        self.open(f"/cause/{cause['id']}")
        self.says("يجب أن يُذكر في كل المواضع")
        self.assertNotIn("كتب KazProof هذا العنوان", self.page.text("#page"))  # It can be a sentence of a document.
        self.assertIn(cause["remedy"], self.page.js("[...document.querySelectorAll('#page [lang=en]')].map(x => x.innerText)"))
        self.assertEqual(self.page.js("[...document.querySelectorAll('#page p:not([lang=en], [lang=en] *)')].map(x => x.innerText).filter(x => /^[A-Za-z]/.test(x) && !/[\\u0600-\\u06ff]/.test(x))"), [])
        self.calm()

    def test_a_finding_that_was_confirmed_is_not_asked_about_again(self):
        one = self.proposal("شهر")
        self.open(f"/cause/{one['id']}")
        self.says("Read this finding. If it has to be corrected, confirm its cause.")
        words = {x: {y: json.loads((server.WEB / "texts" / f"{y}.{x}.json").read_text(encoding="utf-8")) for y in ("correct", "review")} for x in ("en", "ar")}
        self.assertEqual(self.page.text(".decision button.primary"), words["en"]["correct"]["correct.agree"])  # The finding is confirmed in Review. Two buttons with one name would be two answers to one question.
        for x in words.values():
            self.assertNotIn(x["review"]["review.say.confirm"], x["correct"].values())
        self.cli("review", "triage", self.config, one["findings"][0], "--status", "triaged", "--reason", "It is wrong", "--actor", "sam", code=None)
        self.open(f"/cause/{one['id']}")
        self.says("This finding is confirmed.")
        self.assertNotIn("Not confirmed", self.page.text("#page"))
        self.page.fill(".decision > .field textarea", "Read it")
        self.page.click("button.primary", "Begin the correction")
        self.says("Now a correction can be proposed.")
        self.calm()

    def test_nobody_is_sent_to_a_field_that_is_not_there(self):
        fix = self.fix("شهر")
        self.assertEqual({x["state"] for x in fix["places"]}, {"unwritten"})
        self.open(f"/fix/{fix['id']}")
        self.says("Write them below, or directly in the document.")
        self.person("Kim")
        self.do("approve", fix=fix["id"], revision=1, reason="It is wrong")
        self.open(f"/fix/{fix['id']}")
        self.says("Now a person changes the documents.")
        self.says("somebody writes the right words into the document itself")
        self.assertNotIn("Write them below", self.page.text("#page"))
        self.page.click("#page .card button, #page .card a", "Open the finding")
        self.page.wait("location.hash.includes('/review/finding/')")
        self.calm()

    def test_old_and_new_words(self):
        """Marked with a sign, a word and a line, and each text runs in its own direction."""
        self.open(f"/fix/{self.fix()['id']}")
        seen = self.page.js("[...document.querySelectorAll('.change .side')].map(s => [s.dataset.kind, s.querySelector('.sign').innerText, s.querySelector('.label').innerText, s.querySelector('del, ins').tagName + s.querySelector('del, ins').innerText, getComputedStyle(s.querySelector('.words')).direction])")
        self.assertEqual(sorted(seen)[:2] + sorted(seen)[-2:], [["new", "+", "After", "INS14", "ltr"], ["new", "+", "After", "INS14", "ltr"], ["old", "−", "Before", "DEL30", "ltr"], ["old", "−", "Before", "DEL30", "rtl"]])
        self.page.js("document.querySelectorAll('details').forEach(d => { d.open = true; })")
        lines = self.page.js("[...document.querySelectorAll('.patch .line')].map(l => [l.dataset.kind, l.children[0].innerText, l.children[1].textContent, getComputedStyle(l.children[1]).direction])")
        self.assertIn(["new", "+", "تُحفظ السجلات لمدة 14 يومًا.", "rtl"], lines)
        self.assertIn(["old", "−", "Records are kept for **30** days.", "ltr"], lines)

    def test_words_of_a_person_run_in_their_own_direction(self):
        """An Arabic reason in the English window, and an English one in the Arabic window."""
        cause = self.cause()
        self.do("owner", cause=cause, owner="product", dispute=False, reason="ننتظر الإصدار 5.")
        for language in ("en", "ar"):
            self.ask("person.set", language=language)
            self.open(f"/cause/{cause}")
            self.page.js("document.querySelectorAll('details').forEach(d => { d.open = true; })")
            seen = self.page.js("[...document.querySelectorAll('.past p')].map(p => [p.textContent, getComputedStyle(p).direction])")
            self.assertEqual(seen, [["ننتظر الإصدار 5.", "rtl"], ["Read all of them", "ltr"]])

    def test_dates_keep_their_order_in_arabic(self):
        """After Arabic letters a browser would turn 2099-01-31 around and show 31-01-2099."""
        cause = self.cause()
        self.do("wait", cause=cause, until="2099-01-31", reason="Later")
        self.ask("person.set", language="ar")
        self.addCleanup(self.ask, "person.set", language="en")
        self.open(f"/cause/{cause}")
        self.page.js("document.querySelectorAll('details').forEach(d => { d.open = true; })")
        seen = self.page.js("""(() => {
          const found = [], walk = document.createTreeWalker(document.getElementById('page'), NodeFilter.SHOW_TEXT);
          for (let node = walk.nextNode(); node; node = walk.nextNode()) for (const x of node.data.matchAll(/\\d{4}-\\d\\d-\\d\\d/g)) {
            const at = (from, to) => { const r = document.createRange(); r.setStart(node, x.index + from); r.setEnd(node, x.index + to); return r.getBoundingClientRect().left; };
            found.push([x[0], at(0, 4) < at(5, 7) && at(5, 7) < at(8, 10)]);
          }
          return found; })()""")
        self.assertGreater(len(seen), 4)  # the head, every finding, and the history
        self.assertIn("2099-01-31", [x for x, _ in seen])
        self.assertEqual([x for x, right in seen if not right], [])

    def test_what_a_verification_proves(self):
        """A check that finds the old mistake proves something. The page says so for the former state, and never the opposite."""
        fix = self.approved()
        self.change()
        self.edit("help/en/keep.md", "**14**", "**15**")
        self.do("applied", id=fix["id"])
        self.open(f"/fix/{fix['id']}")
        bad = "[...document.querySelectorAll('.item')].find(x => x.innerText.includes('help/en/keep.md')).innerText"
        self.assertNotIn("Not changed", self.page.js(bad))  # It was changed, and not well.
        self.assertIn("Still open", self.page.js(bad))
        told = "[...document.querySelectorAll('details dt')].filter(x => ['New state', 'Former state'].includes(x.textContent)).map(x => [x.textContent, x.nextElementSibling.firstChild.textContent])"
        self.person("Ann")
        self.do("verify", fix=fix["id"], reason="Read")
        self.open(f"/fix/{fix['id']}")
        self.assertEqual(self.page.js(told), [["New state", "Did not pass its verification"], ["Former state", "The same check finds the mistake there"]])
        self.edit("help/en/keep.md", "**15**", "**14**")
        self.person("Lee")
        again = self.do("applied", id=fix["cause"], summary="Now right")["fix"]
        self.person("Ann")
        self.assertTrue(self.do("verify", fix=again["id"], reason="Read")["verified"])
        self.open(f"/fix/{again['id']}")
        self.assertEqual(self.page.js(told)[:2], [["New state", "Verified"], ["Former state", "The same check finds the mistake there"]])

    def test_an_arabic_sentence_that_begins_with_the_words_of_a_person_runs_from_the_right(self):
        """A browser takes the direction from the first letter, here from “Read both”, and then the count at the end stands at the wrong side."""
        fix = self.approved()
        self.change()
        self.do("applied", id=fix["id"])
        self.person("Ann")
        self.do("verify", fix=fix["id"], reason="Read both pages")
        self.ask("person.set", language="ar")
        self.addCleanup(self.ask, "person.set", language="en")
        seen = "[...document.querySelectorAll('main p, main bdi')].filter(x => x.textContent.includes('Read both pages')).map(x => [x.textContent.includes('تبيّن'), getComputedStyle(x).direction])"
        self.open(f"/fix/{fix['id']}")
        self.page.js("document.querySelectorAll('details').forEach(d => { d.open = true; })")
        self.assertEqual({*map(tuple, self.page.js(seen))}, {(True, "rtl")})
        self.page.open(self.address(f"/project/{self.project}/care/history"))
        self.page.wait("document.querySelector('main bdi')")
        self.says("Read both pages")
        self.assertIn([True, "rtl"], self.page.js(seen))
        self.assertEqual([x for x in self.page.js(seen) if x[1] != "rtl"], [])
        self.assertEqual(self.page.js("import('/parts.js').then(({ sense }) => ['Read both', 'اقرأ', '\u2068Kim\u2069: ok'].map(sense))"), ["auto"] * 3)  # What a person wrote keeps its own direction.
        self.calm()

    def test_a_long_text_is_folded_and_not_cut(self):
        """What stays the same in a very long sentence is folded, and one click shows all of it."""
        said = f"Records of {'very ' * 200}old customers are kept for 30 days."
        self.write("help/en/long.md", f"# Old customers\n\n{said}\n")
        for command in ("snapshot", "extract"):
            console(command, self.config)
        linked(self.config)
        console("audit", self.config)
        fix = self.fix()
        self.open(f"/fix/{fix['id']}")
        side = "[...document.querySelectorAll('.side[data-kind=old] .words')].find(w => w.innerText.includes('old customers'))"
        self.assertLess(len(self.page.js(f"{side}.innerText")), 120)
        self.assertEqual(self.page.js(f"(() => {{ const w = {side}; w.querySelector('button').click(); return w.textContent; }})()"), said)
        self.assertLessEqual(self.page.js("document.documentElement.scrollWidth"), 1280)

    def test_download_and_copy(self):
        fix, folder = self.approved(ROWS), self.base / "down"
        folder.mkdir()
        self.page.do("Page.setDownloadBehavior", behavior="allow", downloadPath=str(folder))
        self.open(f"/fix/{fix['id']}")
        self.assertEqual(list(folder.iterdir()), [])  # Nothing without a click.
        self.page.click("button", "Download the change")
        self.page.wait("document.getElementById('said').innerText.includes('help.patch')")
        self.assertEqual(loaded(folder / "help.patch").decode("utf-8").replace("\r\n", "\n"), self.see("fix", fix=fix["id"])["fix"]["patches"]["help"])
        gap = "(() => { const b = [...document.querySelectorAll('.item button')].find(x => x.innerText.includes('Copy the new words')), [sign, words] = b.children; return words.getBoundingClientRect().left - sign.getBoundingClientRect().right; })()"
        self.assertGreater(self.page.js(gap), 4)  # The sign does not touch the words.
        self.page.click("button", "Copy the new words")
        self.page.wait("[...document.querySelectorAll('.item button')].some(b => ['Copied', 'Not copied'].includes(b.innerText.trim()))")
        self.calm()

    def test_words_of_a_person(self):
        fix = self.fix("MB")
        self.open(f"/fix/{fix['id']}")
        self.says("A person has to write these words")
        self.page.click("button", "Propose my words")
        self.says("Write other words for at least one place first.")
        self.page.fill(".item textarea", "A file <b>of any kind</b> has at most 20 MB.")
        self.page.click("button", "Propose my words")
        self.says("A file of any kind has at most 20 MB.")
        (place,) = self.see("fix", fix=fix["id"])["fix"]["places"]
        self.assertEqual(place["words"], "A file <b>of any kind</b> has at most 20 MB.")
        self.calm()

    def test_a_new_name_beside_words_that_were_typed(self):
        """What somebody typed stays, and the sentence that names the writer follows the name."""
        fix, page = self.fix("MB"), self.page
        for language, saved in (("en", "What you typed is still here."), ("ar", "ما كتبته ما زال هنا.")):
            self.home.set(person="Lee", language=language)
            self.open(f"/fix/{fix['id']}")
            self.assertIn("Lee", page.text(".content [data-person]"))
            page.fill(".item textarea", "Words of my own")
            page.click("#own")
            page.fill("#person", "Rana <b>")
            self.says("Rana <b>")
            self.assertNotIn("Lee", page.text(".content [data-person]"))
            self.assertIn(saved, page.text("#said"))
            self.assertEqual(page.js("document.querySelector('.item textarea').value"), "Words of my own")
            page.fill("#person", "")
            page.wait("[...document.querySelectorAll('.content [data-person]')].every((x) => x.offsetParent === null)")  # No sentence about a person without a name.
            page.fill("#person", "Mona")
            page.wait("document.querySelector('.content [data-person]').innerText.includes('Mona')")
            self.calm()

    def test_signs_that_turn_a_text_around(self):
        """Whoever agrees with a change has to see what it writes, and not what a hidden sign makes of it."""
        fix = self.fix("MB")
        self.open(f"/fix/{fix['id']}")
        self.page.fill(".item textarea", "A file has at most 20\u202e MB.\u202c")
        self.page.click("button", "Propose my words")
        self.says("at most 20 MB")
        self.assertIn("at most 20\u202e MB.\u202c", self.see("fix", fix=fix["id"])["fix"]["patches"]["help"])
        self.assertIn("at most 20[U+202E] MB.[U+202C]", self.page.js("document.querySelector('.patch').textContent"))
        self.assertNotRegex(self.page.js("document.querySelector('#page').textContent"), "[\u202a-\u202e]")
        self.calm()

    def test_choosing_from_the_list(self):
        self.fix()
        self.open()
        page = self.page
        self.assertEqual(page.js("[...document.querySelectorAll('.stages button')].map(b => b.querySelector('strong').innerText)"), ["3", "0", "1", "0", "0"])
        page.click(".stages button[data-step=approve]")
        self.assertEqual(page.js("[document.querySelectorAll('.item').length, document.activeElement.dataset.step, document.activeElement.ariaPressed]"), [1, "approve", "true"])
        page.click(".filters input")  # Lee wrote it, so there is nothing for Lee in this step.
        self.says("Nothing here fits what you chose.")
        page.click(".card button", "Show everything")
        page.wait("document.querySelectorAll('.item').length === 4")
        self.calm()

    def test_without_a_name(self):
        """The page asks for the name of this person. It never offers to act as somebody else."""
        cause = self.proposal(DAYS)["id"]
        self.person("")
        self.open(f"/cause/{cause}")
        self.says("Your name is needed first")
        self.page.fill(".decision input", "Rana")
        self.page.click("button.primary", "Save")
        self.page.wait("!!document.querySelector('fieldset')")
        self.assertEqual(self.home.person, "Rana")
        self.calm()

    def test_documents_that_somebody_corrected_already(self):
        """The newest check found the mistake no more. Nobody has to correct it, and nobody has verified it."""
        gone, changed, ahead = ("The last check did not find this mistake any more. " + x for x in ("Confirm the cause", "Have the documents read again", "Reject this correction"))
        self.change()
        console("watch", self.config)
        self.open()
        self.says(gone)
        cause = self.do("confirm", ids=[next(p for p in self.see("list")["proposals"] if p["statuses"] == {"awaiting_verification": 3})["id"]], reason="Read all of them")["causes"][0]["id"]
        self.open(f"/cause/{cause}")
        self.says(changed)
        self.assertNotIn("Now a correction can be proposed", self.page.text("#page"))
        self.assertEqual(self.page.js("[...document.querySelectorAll('.way li')].map(x => x.dataset.state)"), ["past", "later", "later", "now", "later"])  # Nobody proposed or approved anything here.
        self.open()
        self.says("If the documents were changed already, KazProof reads them again.")
        self.assertNotIn("The words are approved.", self.page.text("#page"))
        self.open(f"/cause/{cause}")
        self.page.click("button.primary", "Read the documents again")
        self.says("What KazProof found when it read again")
        self.assertEqual(self.see("cause", cause=cause)["cause"]["fix"]["status"], "awaiting_verification")
        self.assertIn(ahead, json.loads((server.WEB / "texts" / "correct.en.json").read_text(encoding="utf-8"))["correct.next.ahead"])
        self.calm()

    def test_a_correction_on_its_way_and_documents_that_are_right(self):
        for status, told in (("proposed", "Reject this correction, then have the documents read again."), ("approved", "Have the documents read again.")):  # Nobody can approve words for a text that is gone.
            with self.subTest(status):
                fix = self.fix() if status == "proposed" else self.fix(ROWS)
                self.person("Kim")
                if status == "proposed":
                    self.edit("help/en/keep.md", "**30**", "**14**")
                    console("watch", self.config)
                    self.open()
                    self.says("Corrected, not verified: 1")  # The other pages are still wrong.
                    self.assertNotIn(told, self.page.text("#page"))
                    self.change_rest()
                else:
                    self.do("approve", fix=fix["id"], revision=1, reason="Good words")
                    self.edit("help/en/export.html", "<b>500</b>", "<b>400</b>")
                    self.edit("help/en/details.md", "at most 500 rows", "at most 400 rows")
                console("watch", self.config)
                for rest in ("", f"/cause/{fix['cause']}", f"/fix/{fix['id']}"):
                    self.open(rest)
                    self.says(told)
                    self.assertNotIn("Now a person changes the documents.", self.page.text("#page"))
                    self.assertNotIn("Replace the old words with the new ones", self.page.text("#page"))
        self.calm()

    def test_nothing_to_correct(self):
        shutil.rmtree(self.base / ".kazproof", ignore_errors=True)
        self.edit("product/settings.toml", "rows = 400", "rows = 401")
        state = load_project(self.config).state
        shutil.rmtree(state, ignore_errors=True)
        console("init", self.config)
        self.open()
        self.says("Nothing was checked yet")
        self.assertNotIn("No correction is needed", self.page.text("#page"))
        self.calm()


@unittest.skipUnless(CHROME, "needs Chrome or Edge")
class BeforeTests(WindowCase, DeskCase):
    """Differences between documents become corrections only after somebody accepted them and the next check ran. Without this the page says that nothing has to be done."""

    def test_what_has_to_happen_first(self):
        self.home.set(person="Rana")
        self.project, page = self.known(), self.enterContext(Browser())
        def open_() -> str:
            page.open("about:blank")
            page.open(self.address(f"/project/{self.project}/correct"))
            page.wait("document.body.dataset.ready")
            return page.text("#page")
        self.assertEqual(self.ask("correct.list", project=self.project)["first"], {"checked": True, "decided": False, "differences": 4})
        self.assertIn("Differences that wait in Review: 4.", open_())
        self.say("accept", self.of("conflict"))
        told = open_()
        self.assertIn("Differences that wait in Review: 3.", told)
        self.assertIn("Somebody decided something since the last check.", told)
        before = self.ask("correct.list", project=self.project)["proposals"]
        page.click(".card button", "Check again")  # The way to the correction leads over no other page.
        page.wait("!document.querySelector('#page').innerText.includes('since the last check') && !!document.querySelector('.item')", 60)
        self.assertGreater(len(self.ask("correct.list", project=self.project)["proposals"]), len(before))
        self.assertIn(f"/project/{self.project}/correct", page.js("location.hash"))
        for item in self.search("--limit", "50")["items"]:
            if item["kind"] == "comparison":
                self.say("dismiss", item["id"])
        self.cli("audit", self.config, code=None)
        self.assertNotIn("wait in Review", open_())
        self.assertEqual(page.errors, [])


if __name__ == "__main__":
    unittest.main()
