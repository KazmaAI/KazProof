"""Results for people who may not read everything: nothing of the rest is shown, counted or used, and no copy outlives the rights that it was made with."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import viewing
from kazproof.app.waiting import stoppable
from kazproof.domain.errors import Cancelled, InvalidInput
from kazproof.interfaces import agent
from kazproof.interfaces.cli import parser
from kazproof.project import SHOWN, load_project
from kazproof.storage.store import Store
from support import reference
from support.project import ProjectCase, rule_toml, source_toml
from test_withheld import CLAIMS, SECRET, SECRET_CLAIMS, WithheldCase, telling

MORE_CLAIMS = '''[[claims.occurrences]]
id = "planned"
source = "nightjar"
path = "plan.md"
quote = "Records are kept for 30 days."
'''


class ViewCase(WithheldCase):
    """One document of the wiki and a whole source are only for `legal`, and a second document only for `sales`."""

    def setUp(self):
        super().setUp()
        self.world.put("s1", SECRET, path="plans/nightjar.md", readers=("legal", "board"))
        self.world.put("s2", "# Prices\n\nCuckoo costs 7 euros.\n", path="cuckoo.md", readers=("sales",))
        self.write("nightjar/plan.md", "# Nightjar\n\nRecords are kept for 30 days.\n\nNightjar lists must be kept for 14 days.\n")
        self.write("claims.toml", CLAIMS.format(more="", secret=MORE_CLAIMS + SECRET_CLAIMS))
        self.project('readers = ["legal", "sales", "support"]')

    def project(self, extra: str = "", scopes: str = '["help"]', secret: bool = True) -> None:
        wiki = f'\n[[sources]]\nid = "wiki"\nkind = "feed"\nscopes = {scopes}\nrole = "publication"\nowner = "Docs"\n{extra}\n'
        plan = [source_toml("nightjar", role="obligation") + 'readers = ["legal"]\n'] if secret else []
        self.configure(wiki, source_toml("product", role="behavior"), *plan, rules=rule_toml("limits", "behavior", "help", ["product"], ["wiki", *(["nightjar"] if secret else [])]))

    def begin(self) -> None:
        self.sync(code=0)
        self.cli("snapshot", self.config, "--source", "product", *(["--source", "nightjar"] if "nightjar" in self.config.read_text(encoding="utf-8") else []))
        self.cli("extract", self.config, code=None)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.judge()

    def shared(self, *names: str) -> dict[str, tuple]:
        """Every command that takes --as."""
        c, who = self.config, [x for n in names for x in ("--as", n)]
        return {"sources": ("sources", c, *who), "entries": ("sources", c, "--entries", *who), "statements": ("statements", c, *who), "read": ("read", c, "wiki", "keep.md", *who), "review list": ("review", "list", c, *who), "review search": ("review", "search", c, "--state", "all", "--limit", "200", *who),
                "group list": ("group", "list", c, "--all", *who), "fix list": ("fix", "list", c, "--all", *who), "next": ("next", c, "--limit", "10", *who), "inbox": ("inbox", c, *who), "dashboard": ("dashboard", c, "--output", self.base / f"page-{'-'.join(names)}", *who), "report": ("report", c, *who),
                "baseline list": ("baseline", "list", c, *who), "uses": ("uses", c, "product/limits.json", "--related", *who)}

    def said(self, *names: str) -> dict[str, str]:
        found = {}
        for name, words in self.shared(*names).items():
            for form in ((), ("--json",)):
                found[" ".join((name, *form))] = self.cli(*words, *form, code=(0, 1, 2, 3)) + self.stderr
        return found

    def copy(self, name: str) -> Store:
        """The copy that a person gets."""
        root = viewing.prepared(self.config, [name])
        store = Store.open(root, readonly=True, below=root.parent.parent)
        self.addCleanup(store.close)
        return store

    @property
    def copies(self) -> list[Path]:
        folder = load_project(self.config).state / viewing.FOLDER
        return sorted(folder.iterdir()) if folder.is_dir() else []


class SightTests(ViewCase):
    def test_nothing_that_is_closed_is_shown(self):
        baseline = self.work()
        ids = {x.id for kind in ("claim", "occurrence", "finding", "cause", "decision", "evidence", "source", "remediation") for x in self.store.heads(kind)}
        whole = self.said("legal")
        self.assertLessEqual({f"{x} --json" for x in ("sources", "entries", "statements", "group list", "fix list", "next", "inbox", "report", "baseline list")}, {k for k, v in whole.items() if telling(v)} | {"baseline list --json"})
        for name in ("support", "sales"):
            store = self.copy(name)
            gone = ids - {x.id for kind in store.kinds() for x in store.heads(kind)}
            self.assertGreater(len(gone), 15)
            answers = self.said(name)
            answers |= {f"lacking {x}": self.cli("statements", self.config, "--lacking", x, "--json", "--as", name, code=None) for x in ("evidence", "proof")}
            answers |= {f"explain {x}": self.cli("explain", self.config, x, "--json", "--as", name, code=None) for x in sorted(ids - gone) if x.partition(":")[0] in ("claim", "occ", "finding", "decision")}
            answers |= {f"review show {x}": self.cli("review", "show", self.config, x, "--json", "--as", name, code=(0, 2, 3)) for x in sorted(ids - gone) if x.partition(":")[0] in ("claim", "occ", "finding", "decision")}
            listed = self.result("group", "list", self.config, "--all", "--as", name)
            answers |= {f"group show {x['id']}": self.cli("group", "show", self.config, x["id"], *form, "--as", name) for x in (*listed["causes"], *listed["proposals"]) for form in ((), ("--json",))}
            answers |= {f"fix show {x['id']}": self.cli("fix", "show", self.config, x["id"], "--json", "--as", name, code=None) for x in self.result("fix", "list", self.config, "--all", "--as", name)["fixes"]}
            folder = self.outside / name
            self.cli("report", self.config, "--as", name, "--output", folder, *(x for f in ("html", "markdown", "xlsx", "json", "jsonl", "csv", "sarif") for x in ("--format", f)), code=None)
            answers |= {f"file {p.name}": p.read_bytes() for p in folder.iterdir() if p.suffix != ".xlsx"}
            for key, text in answers.items():
                with self.subTest(name, command=key):
                    data = text if isinstance(text, bytes) else text.encode()
                    self.assertFalse(telling(data), data[:3000])
                    self.assertEqual([x for x in gone if x.encode() in data], [])
                    self.assertEqual(b"cuckoo" in data.lower(), name == "sales" and b"cuckoo" in data.lower())
            for ident in sorted(x for x in gone if x.partition(":")[0] in ("claim", "finding", "decision"))[:6]:
                told = [(self.cli("explain", self.config, x, "--as", name, code=2), self.stderr.replace(x, "ID")) for x in (ident, f"{ident.partition(':')[0]}:{'0' * 24}")]
                self.assertEqual(told[0], told[1])
                told = [(self.cli("review", "show", self.config, x, "--as", name, code=2), self.stderr.replace(x, "ID")) for x in (ident, f"{ident.partition(':')[0]}:{'0' * 24}")]
                self.assertEqual(told[0], told[1])
            for ident in sorted(x for x in gone if x.startswith("cause:")):
                told = [(self.cli("group", "show", self.config, x, "--as", name, code=2), self.stderr.replace(x, "ID")) for x in (ident, f"cause:{'0' * 24}")]
                self.assertEqual(told[0], told[1])
            self.cli("report", self.config, "--as", name, "--baseline", baseline, code=2)
        self.assertIn("cuckoo", self.said("sales")["statements"].lower())

    def test_asking_by_name_tells_nothing(self):
        """What is closed is answered like something that does not exist."""
        self.begin()
        for command, name, unknown in (("read wiki {}", "plans/nightjar.md", "plans/nothing.md"), ("uses {}", "wiki/plans/nightjar.md", "wiki/plans/nothing.md"), ("uses {}", "nightjar/plan.md", "nothing/plan.md"), ("read {} plan.md", "nightjar", "nothing"),
                                       ("sources {}", "nightjar", "nothing"), ("sources {}", "source:nightjar", "source:nothing"), ("statements --source {}", "nightjar", "nothing"), ("statements --path {}", "plans/nightjar.md", "plans/nothing.md"),
                                       ("report --source {}", "nightjar", "nothing"), ("review search --document {}", "wiki/plans/nightjar.md", "wiki/plans/nothing.md"), ("review search --text {}", "nightjar", "nothing"), ("next --after {}", next(x.id for x in self.store.heads("finding") if "days" in x.title), "finding:" + "0" * 24)):
            with self.subTest(command, name=name):
                first, *rest = command.split()
                told = []
                for word in (name, unknown):
                    out = self.cli(first, self.config, *(x.format(word) for x in rest), "--as", "support", code=(0, 1, 2, 3)) + self.stderr
                    told.append(out.replace(word, "NAME").replace(word.rpartition("/")[2], "NAME").replace(word.partition("/")[0], "NAME"))
                self.assertEqual(*told)
                self.assertFalse(telling(told[0].encode()), told[0])

    def test_it_looks_as_if_the_rest_had_never_been_there(self):
        """Counts, texts and answers are those of a project without the closed source and documents, apart from one gap that says that something may be missing."""
        self.begin()
        twin = ViewCase()
        twin.setUp()
        self.addCleanup(twin.doCleanups)
        for ident in ("s1", "s2"):
            twin.world.documents.pop(ident)
        twin.world.log = [x for x in twin.world.log if x[1] not in ("s1", "s2")]
        twin.world.events = [x for x in twin.world.events if x[0] not in ("s1", "s2")]
        twin.project('readers = ["legal", "sales", "support"]', secret=False)
        twin.write("claims.toml", CLAIMS.format(more="", secret=""))
        twin.begin()

        def plain(text: str) -> Counter:
            found = json.loads(text)
            if "report" in found.get("result", {}):  # There the gap is a question of its own.
                told = found["result"]["report"]
                told["open"] = [x for x in told["open"] if x["detail"] != "withheld"]
                told["totals"] = [x for x in told["totals"] if x["table"] != "open"]
            text = json.dumps(found.get("result", found), indent=1, sort_keys=True, ensure_ascii=False)
            return Counter(x.strip(" ,") for x in re.sub(r'"(run|snapshot):[0-9a-f]+"|"\d{4}-\d\d-\d\dT[\d:]+Z"|"[0-9a-f]{64}"|"content:[0-9a-f]+"|"bytes": \d+', '"X"', text).splitlines())
        gap = {'"detail": "some documents may not be read, and nothing that rests on them is shown"', '"reason": "withheld"', '"source": "wiki"', '"subject": "wiki"', '"completeness": "partial"', '"complete": false', '"gaps": 1', '"gaps": ['}
        for name, words in self.shared("support").items():
            with self.subTest(name):
                mine, other = (plain(case.cli(*words[:1], *(case.base / x.relative_to(self.base) if isinstance(x, Path) else x for x in words[1:]), "--json", code=(0, 1, 2, 3))
                                     .replace(json.dumps(str(case.config))[1:-1], "project.toml")) for case in (self, twin))
                self.assertEqual({x for x in mine - other if x not in "[]{}" and x not in gap}, set())
        mine, other = (Counter(re.findall(r">([^<>]+)<", (case.base / "page-support" / "dashboard.en.html").read_text(encoding="utf-8"))) for case in (self, twin))
        self.assertEqual((set(mine - other), set(other - mine)), ({"1/2", "in part"}, {"2/2", "complete"}))

    def test_what_is_wrong_for_one_can_be_open_for_another(self):
        """The answer rests only on what somebody may read. Without the setting nobody can say that the page is wrong."""
        text = self.config.read_text(encoding="utf-8").replace('root = "product"', 'root = "product"\nreaders = ["legal"]')
        self.config.write_text(text, encoding="utf-8")
        self.begin()
        verdicts = {n: self.copy(n) for n in ("legal", "support")}
        verdicts = {n: Counter(d.verdict for d in s.heads("decision")) for n, s in verdicts.items()}
        self.assertGreater(verdicts["legal"]["contradicted"], 0)
        self.assertEqual(verdicts["support"]["contradicted"] + verdicts["support"]["supported"], 0)
        self.assertNotIn("limits.json", self.said("support")["next --json"])

    def test_several_groups_see_together_what_each_may_read(self):
        self.begin()
        paths = lambda *names: {x.path for x in self.copied(names).heads("occurrence") if x.source == "source:wiki"}  # noqa: E731
        self.assertEqual((paths("support"), paths("sales"), paths("legal", "sales")), ({"keep.md", "share.md"}, {"keep.md", "share.md", "cuckoo.md"}, {"keep.md", "share.md", "cuckoo.md", "plans/nightjar.md"}))
        self.assertEqual(paths("board"), set())  # May read the document, but not the source that it lies in.

    def copied(self, names: tuple[str, ...]) -> Store:
        root = viewing.prepared(self.config, names)
        store = Store.open(root, readonly=True, below=root.parent.parent)
        self.addCleanup(store.close)
        return store


class AgeTests(ViewCase):
    """A copy counts only as long as nothing changed that it rests on."""

    def shown(self, name: str) -> str:
        return self.cli("statements", self.config, "--json", "--as", name)

    def test_a_copy_is_used_again_until_something_changes(self):
        self.begin()
        self.assertFalse(telling(self.shown("support")))
        first = self.copies
        self.assertEqual(len(first), 1)
        self.shown("support")
        self.assertEqual(self.copies, first)
        self.judge()  # Nothing is new, but another evaluation could have been one of another day.
        self.cli("claims", self.config, self.write("more.toml", 'schema = 1\n[[claims]]\nid = "more"\ntext = "A list can be shared with 5 people."\nsubject = "share"\noperator = "eq"\nvalue = 5\n[[claims.occurrences]]\nid = "more"\nsource = "wiki"\npath = "share.md"\n'))
        self.assertIn("claim:more", self.shown("support"))
        self.assertEqual(len(self.copies), 1)
        self.assertNotEqual(self.copies, first)

    def test_rights_that_end(self):
        self.begin()
        self.assertTrue(telling(self.shown("legal")))
        self.world.put("s1", SECRET, path="plans/nightjar.md", readers=("board",))
        self.sync(code=0)
        self.judge()
        self.assertNotIn("plans/nightjar.md", self.shown("legal"))
        self.config.write_text(self.config.read_text(encoding="utf-8").replace('readers = ["legal"]', 'readers = ["board"]'), encoding="utf-8")
        self.judge()
        self.assertFalse(telling(self.shown("legal")))
        self.assertEqual(len(self.copies), 1)

    def test_new_rights_count_at_once(self):
        """Nobody has to evaluate anything first. The project file and the system of today decide."""
        self.begin()
        self.assertTrue(telling(self.shown("legal")))
        text = self.config.read_text(encoding="utf-8")
        self.config.write_text(text.replace('readers = ["legal"]', 'readers = ["board"]'), encoding="utf-8")
        self.assertNotIn('"source": "nightjar"', self.shown("legal"))
        self.config.write_text(text, encoding="utf-8")
        self.assertIn('"source": "nightjar"', self.shown("legal"))
        self.world.put("s1", SECRET, path="plans/nightjar.md", readers=("board",))
        self.sync(code=0)
        self.assertNotIn("plans/nightjar.md", self.shown("legal"))
        self.world.put("s1", SECRET, path="plans/nightjar.md", readers=())
        self.sync(code=0)
        for name in ("legal", "board"):  # A system that names nobody lets nobody read.
            self.assertNotIn("plans/nightjar.md", self.shown(name))

    def test_a_source_that_the_project_does_not_name_any_more_stays_closed(self):
        self.begin()
        self.project('readers = ["legal", "sales", "support"]', secret=False)
        self.assertFalse(telling(self.shown("support")))
        self.assertEqual([self.copy(name).find("source:nightjar") is not None for name in ("support", "legal")], [False, True])

    def test_other_rules_ask_for_another_copy(self):
        """The rules of today are used, as if somebody had evaluated the part that is shown just now."""
        self.begin()
        self.assertEqual(self.run_json("next", self.config, "--as", "support", code=None)["completeness"], "complete")
        self.config.write_text(self.config.read_text(encoding="utf-8").replace("require_approval = false", "require_approval = true"), encoding="utf-8")
        self.assertEqual(self.run_json("next", self.config, code=None)["completeness"], "partial")
        self.assertEqual(self.run_json("next", self.config, "--as", "support", code=None)["completeness"], "complete")

    def test_another_release_makes_its_own_copy(self):
        self.begin()
        first = viewing.prepared(self.config, ["support"])
        with mock.patch.object(viewing, "__version__", "99"):
            self.assertNotEqual(viewing.prepared(self.config, ["support"]), first)

    def test_two_people_with_the_same_rights_have_a_copy_each(self):
        """Each one names whom it is for."""
        self.begin()
        for name in ("support", "kim", "support"):
            self.assertEqual(self.result("report", self.config, "--as", name, code=None)["report"]["shown_to"], [name])

    def test_rights_that_were_never_there_stay_away_after_a_deletion(self):
        """A deleted document is told with its last readers and not with none."""
        self.begin()
        self.world.delete("s1")
        self.sync(code=0)
        self.judge()
        self.assertTrue(telling(self.cli("report", self.config, "--json", code=None) + self.cli("statements", self.config, "--json")))
        for name in ("support", "sales"):
            self.assertFalse(telling(self.shown(name) + self.cli("next", self.config, "--json", "--as", name, code=None)))

    def test_what_a_system_withdraws_from_everybody(self):
        self.begin()
        self.hide()
        self.judge()
        self.assertNotIn("plans/nightjar.md", self.shown("legal"))
        self.assertNotIn('"source": "nightjar"', self.shown("support"))

    def test_old_and_unfinished_copies_are_removed(self):
        self.begin()
        self.shown("support")
        self.shown("sales")
        old, folder = self.copies, self.copies[0].parent
        for path in old:
            about = json.loads((path / SHOWN).read_text(encoding="utf-8"))
            if about["shown_to"] == ["support"]:
                (path / SHOWN).write_text(json.dumps({**about, "made_at": "2020-01-01T00:00:00Z"}), encoding="utf-8")
                forgotten = path
        left = [folder / f"{viewing.PART}{n}" for n in ("new", "old")]
        for path in left:
            path.mkdir()
        os.utime(left[1], (0, 0))
        self.shown("sales")
        self.assertEqual({p.name for p in old if p != forgotten} | {left[0].name}, {p.name for p in self.copies})
        self.assertEqual(self.result("access", self.config, "--clear")["removed"], 2)
        self.assertEqual(self.copies, [])


class WorkTests(ViewCase):
    """Making a copy is work that can end at any moment."""

    def test_the_workspace_itself_never_changes(self):
        self.begin()
        state = load_project(self.config).state
        before = {p: p.read_bytes() for p in state.rglob("*") if p.is_file()}
        for name in ("support", "legal"):
            self.said(name)
        self.assertEqual({p: p.read_bytes() for p in state.rglob("*") if p.is_file() and viewing.FOLDER not in p.relative_to(state).parts}, before)
        self.assertEqual(self.store.problems(), [])

    def test_a_stop_leaves_nothing_behind(self):
        self.begin()
        with stoppable(lambda: True), self.assertRaises(Cancelled):
            viewing.prepared(self.config, ["support"])
        self.assertEqual(self.copies, [])
        for place in ("reevaluate", "write_atomic"):
            with self.subTest(place), mock.patch.object(viewing, place, side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
                viewing.prepared(self.config, ["support"])
            self.assertEqual(self.copies, [])
        self.assertFalse(telling(self.cli("statements", self.config, "--json", "--as", "support")))

    def test_several_at_once(self):
        self.begin()
        with ThreadPoolExecutor(6) as pool:
            found = list(pool.map(lambda name: viewing.prepared(self.config, [name]), ["support", "sales", "legal"] * 2))
        self.assertEqual(len(set(found)), 3)
        self.assertEqual(sorted(set(found)), self.copies)
        for path in found:
            store = Store.open(path, readonly=True, below=path.parent.parent)
            self.assertEqual(store.problems(content=False), [])
            store.close()

    def test_somebody_writes_while_a_copy_is_made(self):
        """The copy is named after what it really holds."""
        self.begin()
        fork = Store.fork

        def late(store: Store, *args: object) -> Store:
            copy, store_ = fork(store, *args), Store.open(load_project(self.config).state)
            with store_, store_.change("note", actor="test") as change:
                change.save(viewing.r.Claim(id="claim:late", rev=1, project="sample-help", text="Later.", language="en"))
            return copy
        with mock.patch.object(Store, "fork", late):
            made = viewing.prepared(self.config, ["support"])
        self.assertEqual(self.copies, [made])
        self.assertNotEqual(viewing.prepared(self.config, ["support"]), made)
        self.assertTrue(self.copy("support").find("claim:late"))

    def test_a_copy_is_only_read(self):
        self.begin()
        root = viewing.prepared(self.config, ["support"])
        for words in (("audit", self.config, "--no-snapshot"), ("claims", self.config, self.base / "claims.toml"), ("snapshot", self.config), ("baseline", "freeze", self.config)):
            self.cli(*words, "--state-dir", root, code=2)
            self.assertIn("is only read", self.stderr)
        self.cli("statements", self.config, "--as", "legal", "--state-dir", root, code=2)
        self.assertIn("copy for others already", self.stderr)
        self.cli("access", self.config, "--state-dir", root, code=2)
        self.cli("report", self.config, "--as", "support", "--format", "json", code=2)
        self.assertIn("--output", self.stderr)
        (root / SHOWN).write_text("{}", encoding="utf-8")
        self.cli("statements", self.config, "--state-dir", root, code=2)
        self.assertIn(SHOWN, self.stderr)

    def test_only_a_copy_can_hide_more(self):
        self.begin()
        with Store.open(load_project(self.config).state) as store, self.assertRaises(InvalidInput):
            store.close_places({"source:wiki": {""}})

    def test_before_the_first_evaluation(self):
        self.sync(code=0)
        self.cli("next", self.config, "--as", "support", code=2)
        self.assertIn("run kazproof audit first", self.stderr)
        self.assertEqual(self.copies, [])


class WholeSourceTests(ProjectCase):
    """Rules, sites and translations can name a source that somebody may not know of."""

    def test_what_needs_a_closed_source_is_left_out(self):
        project = load_project(ROOT / "examples" / "one-release" / "project.toml")
        without = project.without({"site"})
        self.assertEqual((len(project.sites), without.sites, len(without.sources)), (1, (), len(project.sources) - 1))
        self.assertEqual([(x.id, x.targets) for x in without.rules], [("support-policy", ("guide",))])
        self.assertEqual(project.without({"policy"}).rules, ())  # Nothing is left that it could rest on.
        self.assertEqual(project.without({"guide", "site"}).rules, ())
        self.assertEqual(project.without(()), project)

    def test_a_closed_site_is_never_mentioned(self):
        self.config = reference.copy(self.base / "copy", "one-release") / "project.toml"
        text = self.config.read_text(encoding="utf-8")
        self.assertEqual(text.count('id = "site"\n'), 1)
        self.config.write_text(text.replace('id = "site"\n', 'id = "site"\nreaders = ["web"]\n'), encoding="utf-8")
        (self.config.parent / "product" / "settings.toml").write_text("[retention]\ndays = 14\n", encoding="utf-8")
        for step in (("init", self.config), ("snapshot", self.config), ("claims", self.config, self.config.parent / "claims.toml"), ("audit", self.config)):
            self.cli(*step, code=None)
        for name, seen in (("web", True), ("writer", False)):
            for command in ("report", "next", "inbox", "sources"):
                with self.subTest(command, name=name):
                    told = self.cli(command, self.config, "--json", "--as", name, code=None)
                    self.assertEqual('site/' in told or '"site"' in told, seen and command != "inbox")  # The inbox names the first place and counts the others.
        self.assertEqual([self.run_json("inbox", self.config, "--as", name, code=None)["result"]["items"][0]["places"] for name in ("web", "writer")], [6, 3])  # Three languages, each with a page of the guide and one of the site.


class TeamTests(ProjectCase):
    """The sample for teams, whose drafts are closed for the writers, with one page more in them. The word Zebra stands only there."""

    TERMS = ("Customers can return a parcel within 30 days.", "A lost parcel is refunded within 10 days.", "A damaged parcel is refunded within 20 days.")

    def setUp(self):
        super().setUp()
        self.root = reference.copy(self.base / "team", "team")
        self.config = self.root / "project.toml"

    def put(self, path: str, title: str, *lines: str) -> None:
        (self.root / path).write_text(f"# {title}\n\n" + "\n\n".join(lines) + "\n", encoding="utf-8")

    def evaluate(self) -> None:
        for command in (("init",), ("snapshot",), ("claims", self.root / "claims.toml"), ("extract",), ("compare",), ("audit",)):
            self.cli(command[0], self.config, *command[1:], code=None)

    def told(self, *names: str, more: tuple = ()) -> dict[str, str]:
        """Everything that these readers can get, by command, also the files."""
        who = [x for n in names for x in ("--as", n)]
        found = {}
        for number, words in enumerate((("next", "--limit", "10"), ("inbox",), ("review", "list"), ("group", "list", "--all"), ("fix", "list", "--all"), ("statements",), ("sources",), ("baseline", "list"), ("uses", "product/settings.toml"), *more)):
            at = 2 if words[0] in ("review", "group", "fix", "baseline") else 1
            for form in ((), ("--json",)):
                found[" ".join(map(str, (*words, *form)))] = self.cli(*words[:at], self.config, *words[at:], *form, *who, code=(0, 1, 3)) + self.stderr
        folder = self.base / f"out-{len(list(self.base.glob('out-*')))}"
        self.cli("dashboard", self.config, *who, "--output", folder / "page", code=None)
        self.cli("report", self.config, *who, "--output", folder / "report", *(x for f in ("html", "markdown", "json", "jsonl", "csv", "sarif") for x in ("--format", f)), code=None)
        return found | {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8") for p in folder.rglob("*") if p.is_file()}

    def closed(self, *more: tuple) -> None:
        self.assertTrue(any(re.search("zebra", x, re.I) for x in self.told(more=more).values()), "the control names it")
        for command, text in self.told("writers", more=more).items():
            with self.subTest(command):
                self.assertNotRegex(text, "(?i)zebra")

    def test_a_trial_that_touches_a_closed_page(self):
        settings = self.root / "product/settings.toml"
        keep = re.search(r"keep_days *= *(\d+)", settings.read_text(encoding="utf-8"))[1]
        self.put("drafts/zebra.md", "Zebra", f"Zebra parcels are tracked for {keep} days after the move.")
        self.evaluate()
        claim = next(x["claim"] for x in self.result("statements", self.config, "--source", "drafts")["statements"] if "Zebra" in x["text"])
        self.cli("review", "link", self.config, claim, "--source", "product", "--path", "settings.toml", "--key", "tracking.keep_days", "--reason", "Fits", "--actor", "kim", code=None)
        self.cli("audit", self.config, code=None)
        cause = re.search(r"cause:[0-9a-f]{24}", self.cli("group", "list", self.config))[0]
        self.cli("group", "confirm", self.config, cause, "--reason", "One", "--actor", "kim")
        line = f"keep_days = {keep}"
        self.assertIn(line, (text := settings.read_text(encoding="utf-8")))
        number = text.splitlines().index(line) + 1
        (self.root / "days.patch").write_text(f"--- a/settings.toml\n+++ b/settings.toml\n@@ -{number} +{number} @@\n-{line}\n+keep_days = 90\n", encoding="utf-8", newline="\n")
        fix = self.result("fix", "propose", self.config, cause, "--actor", "lee", "--patch", f"product={self.root / 'days.patch'}", code=None)["fix"]["id"]
        self.closed(("fix", "show", fix))

    def test_a_closed_page_that_lacks_a_statement(self):
        self.put("policy/terms-2027.md", "Terms", "## Parcels", *self.TERMS)
        self.put("drafts/zebra.md", "Terms", "## Parcels", *self.TERMS[:2])
        self.evaluate()
        self.closed()

    def test_a_closed_page_that_repeats_an_open_sentence_in_another_form(self):
        self.put("help/size.md", "Parcels", "- A parcel weighs at most 20 kilograms.")
        self.evaluate()
        before = self.told("writers")
        self.put("drafts/size.md", "Parcels", "A parcel weighs at most 20 kilograms.")
        self.cli("watch", self.config, code=None)
        after = self.told("writers")
        self.assertEqual(before["statements"], after["statements"])
        self.assertIn("A parcel weighs at most 20 kilograms.", after["statements"])
        self.assertNotIn("drafts", "".join(after.values()))


class AccessTests(ViewCase):
    def test_the_operator_sees_who_may_read_what(self):
        self.begin()
        found = self.result("access", self.config)
        self.assertEqual({x["source"]: (x["readers"], x["documents_with_readers"]) for x in found["sources"]}, {"nightjar": (["legal"], 0), "product": ([], 0), "wiki": (["legal", "sales", "support"], 2)})
        found = self.result("access", self.config, "support", "kim")
        self.assertEqual({x["source"]: (x["open"], x["closed_paths"]) for x in found["sources"]}, {"nightjar": (False, []), "product": (True, []), "wiki": (True, ["cuckoo.md", "plans/nightjar.md"])})
        self.assertEqual(found["unknown"], ["kim"])
        self.assertIn("names kim as a reader", self.cli("access", self.config, "kim"))
        for wrong in ("", " ", "a\nb", "x" * 300):
            with self.assertRaises(InvalidInput):
                viewing.prepared(self.config, [wrong])

    def test_reports_and_agents_say_whose_rights_count(self):
        self.begin()
        folder = self.outside / "for sales"
        self.cli("report", self.config, "--as", "support", "--as", "sales", "--output", folder, *(x for f in ("html", "markdown", "json", "sarif") for x in ("--format", f)), "--in", "en", "--in", "ar", code=None)
        for name in ("brief.en.html", "report.en.md"):
            self.assertIn("Limited to what may be read by: ", (folder / name).read_text(encoding="utf-8"))
        self.assertIn("ما يجوز أن يقرأه", (folder / "report.ar.html").read_text(encoding="utf-8"))
        report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        self.assertEqual((report["shown_to"], json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["shown_to"]), (["sales", "support"],) * 2)
        self.assertEqual(json.loads((folder / "report.sarif").read_text(encoding="utf-8"))["runs"][0]["properties"]["shownTo"], ["sales", "support"])
        self.assertNotIn("shown_to", self.result("report", self.config, code=None)["report"])
        self.assertEqual(self.run_json("next", self.config, "--as", "sales", code=None)["shown_to"], ["sales"])
        self.assertNotIn("shown_to", self.run_json("next", self.config, code=None))

    def test_an_agent_gets_only_what_was_named_for_it(self):
        self.begin()
        seen = {}

        def serve(run, *, limited: bool = False, judge: bool = False) -> None:
            seen[limited] = (sorted(agent.Server(run, lambda data: None, limited=limited, judge=judge).tools), json.dumps(run(["next", "--limit", "10"]).envelope()), json.dumps(run(["uses", "product/limits.json"]).envelope()))
        with mock.patch.object(agent, "serve", serve):
            self.cli("agent", "serve", self.config)
            self.cli("agent", "serve", self.config, "--as", "support")
        self.assertEqual({k: v[0] for k, v in seen.items()}, {False: ["explain", "impact", "judge_next", "judge_record", "next", "uses"], True: ["explain", "next", "uses"]})  # impact reads the sources themselves, and whoever may not see everything cannot judge it.
        self.assertEqual({k: [telling(x) for x in v[1:]] for k, v in seen.items()}, {False: [True, True], True: [False, False]})

    def test_which_commands_can_show_what_others_may_read(self):
        """A new one is added here on purpose, after it was tried in SightTests."""
        def commands(root: argparse.ArgumentParser, name: str = ""):
            groups = [a for a in root._actions if isinstance(a, argparse._SubParsersAction)]
            if not groups:
                yield name, root
            for group in groups:
                for word, child in group.choices.items():
                    yield from commands(child, f"{name} {word}".strip())
        found = {name for name, one in commands(parser()) if any("--as" in a.option_strings for a in one._actions if a.dest == "shown_to")}
        self.assertEqual(found, set(self.shared("x")) - {"entries"} | {"explain", "review show", "group show", "fix show", "agent serve"})


if __name__ == "__main__":
    unittest.main()
