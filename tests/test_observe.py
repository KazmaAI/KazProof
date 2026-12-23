"""Observer: an independent oracle over random histories, noise, interruption, damage and imported audits."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import random
import shutil
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import auditing
from kazproof.app.observing import observe
from kazproof.domain import records as r
from kazproof.observe.graph import Graph
from kazproof.project import load_project
from kazproof.storage.store import Store
from support import archive, reference, reported
from support.project import GIT, ProjectCase, source_toml


class World:
    """A product with settings and pages about them. The expected state is computed from the model, never from KazProof."""

    def __init__(self, case: ProjectCase, seed: int, roots: list[Path]):
        self.case, self.random, self.roots = case, random.Random(seed), roots
        self.settings = {f"k{i}": 10 + i for i in range(6)}
        self.stated = {(f"p{p}", key): self.settings[key] for p in range(5) for key in self.random.sample(sorted(self.settings), 3)}
        self.present = set(self.stated)
        self.paths = {f"p{p}": f"p{p}.md" for p in range(5)}
        self.above = Counter()
        self.comment, self.extra = 0, 0
        self.save()
        claims = ["schema = 1"]
        for key, value in self.settings.items():
            claims.append(f'[[selectors]]\nid = "{key}"\nsource = "product"\npath = "settings.toml"\nkey = "limits.{key}"')
        for key in self.settings:
            pages = sorted(p for p, k in self.stated if k == key)
            if pages:
                claims.append(f'[[claims]]\nid = "{key}"\ntext = "{self.sentence(key, self.settings[key])}"\nsubject = "limits.{key}"\noperator = "eq"\n'
                              f'value = {self.settings[key]}\nquestion = "behavior"\nevidence = ["{key}"]')
                claims += [f'[[claims.occurrences]]\nid = "{p}-{key}"\nsource = "help"\npath = "{p}.md"' for p in pages]
        self.claims = "\n\n".join(claims) + "\n"

    @staticmethod
    def sentence(key: str, value: int) -> str:
        return f"The limit {key} is {value}."

    def save(self) -> None:
        for root in self.roots:
            for folder in ("product", "help"):
                for path in sorted((root / folder).glob("*")) if (root / folder).exists() else ():
                    path.unlink()
                (root / folder).mkdir(exist_ok=True)
            (root / "product" / "settings.toml").write_text(
                f"# note {self.comment}\n[limits]\n" + "".join(f"{k} = {v}\n" for k, v in self.settings.items() if v is not None), encoding="utf-8")
            for page, name in self.paths.items():
                body = [f"# Page {page}", *(f"Line {i} above on {page}." for i in range(self.above[page]))]
                body += [self.sentence(k, v) for (p, k), v in sorted(self.stated.items()) if p == page and (p, k) in self.present]
                (root / "help" / name).write_text("\n\n".join(body) + "\n", encoding="utf-8")
            for i in range(self.extra):
                (root / "product" / f"other-{i}.toml").write_text(f"unrelated_{i} = {i}\n", encoding="utf-8")

    def edit(self) -> str:
        """Change one thing. A page is either renamed or edited in one step, because both together are ambiguous."""
        kind = self.random.choice(("value", "value", "value", "missing", "remove", "return", "above", "rename", "comment", "extra"))
        key, page = self.random.choice(sorted(self.settings)), self.random.choice([p for p in self.paths if p not in self.touched] or ["p0"])
        if kind in ("remove", "return", "above", "rename"):
            if page in self.touched:
                return "nothing"
            self.touched.add(page)
        if kind == "value":
            self.settings[key] = self.random.choice([10 + int(key[1]), 99, 100])
        elif kind == "missing":
            self.settings[key] = None
        elif kind in ("remove", "return"):
            rows = sorted(x for x in self.stated if x[0] == page and (x in self.present) == (kind == "remove"))
            if rows:
                (self.present.discard if kind == "remove" else self.present.add)(self.random.choice(rows))
        elif kind == "above":
            self.above[page] += 1
        elif kind == "rename":
            self.paths[page] = f"{page}-{self.random.randrange(1000)}.md"
        elif kind == "comment":
            self.comment += 1
        else:
            self.extra += 1
        return kind

    def step(self) -> list[str]:
        self.touched: set[str] = set()
        kinds = [self.edit() for _ in range(self.random.choice((1, 1, 2, 3)))]
        self.save()
        return kinds

    def expected(self) -> dict[str, tuple[str, int | None]]:
        result = {}
        for (page, key), value in self.stated.items():
            now = self.settings[key]
            verdict = "gone" if (page, key) not in self.present else "insufficient" if now is None else "supported" if now == value else "contradicted"
            result[f"occ:{page}-{key}"] = verdict, now if verdict == "contradicted" else None
        return result


class OracleTests(ProjectCase):
    def workspace(self, root: Path, claims: str) -> Path:
        config = root / "project.toml"
        config.write_text('schema = 1\nproject = "sample-help"\nlanguages = ["en"]\nas_of = "2027-07-02T00:00:00Z"\n'
                          + source_toml("product", role="behavior") + source_toml("help"), encoding="utf-8")
        (root / "claims.toml").write_text(claims, encoding="utf-8")
        self.cli("init", config)
        self.cli("snapshot", config)
        self.cli("claims", config, root / "claims.toml")
        self.run_json("watch", config)
        return config

    def observed(self, config: Path) -> tuple[dict[str, str], set[str]]:
        with Store.open(load_project(config).state, readonly=True) as store:
            verdicts = {}
            for decision in store.heads("decision"):
                place = store.get(decision.occurrence.partition("@")[0])
                verdicts[place.id] = "gone" if place.status == "missing" else decision.verdict
            wrong = {store.get(f.decisions[0]).occurrence.partition("@")[0] for f in store.heads("finding") if f.status == "open"}
        return verdicts, wrong

    def replay(self, seed: int) -> None:
        quick, full = self.base / "quick", self.base / "full"
        quick.mkdir()
        full.mkdir()
        world = World(self, seed, [quick, full])
        left, right = self.workspace(quick, world.claims), self.workspace(full, world.claims)
        before, state, wrong = world.expected(), {}, set()
        for step in range(8):
            edits = world.step()
            with self.subTest(step=step, edits=edits):
                now = world.expected()
                wanted = {k: (before[k][0], v[0]) for k, v in now.items() if v != before[k]}
                code = 1 if any(b in ("contradicted", "insufficient", "gone") for _, b in wanted.values()) else 0
                report = self.run_json("watch", left, code=code)["result"]
                self.assertEqual({x["occurrence"]: (x["before"], "gone" if x["state"] == "gone" else x["after"]) for x in report["direct"]}, wanted)
                verdicts, findings = self.observed(left)
                self.assertEqual(verdicts, {k: v[0] for k, v in now.items()})
                # Lost evidence neither proves nor clears a finding.
                wrong = {k for k, v in now.items() if v[0] == "contradicted" or v[0] == "insufficient" and k in wrong}
                self.assertEqual(findings, wrong)
                other = self.run_json("watch", right, "--full", code=code)
                self.assertEqual((other["completeness"], [x for x in other["result"]["direct"] if x["unexplained"]]), ("complete", []))
                state = reference.state(left)
                self.assertEqual(state, reference.state(right))
                reported.reconcile(self, left)
            before = now
        self.assertEqual(self.run_json("watch", left, "--full")["result"]["direct"], [], "a full recheck repeats nothing")
        self.assertEqual(reference.state(left), state)

    def test_statement_returns_after_its_page_was_renamed(self):
        """Found by a random history. The page moves while the statement is missing."""
        root = self.base / "work"
        root.mkdir()
        world = World(self, 1, [root])
        config, (page, key) = self.workspace(root, world.claims), min(world.present)
        place = f"occ:{page}-{key}"
        world.present.discard((page, key))
        world.save()
        self.assertEqual([x["state"] for x in self.run_json("watch", config, code=1)["result"]["direct"]], ["gone"])
        world.paths[page] = "renamed.md"
        world.save()
        self.assertEqual(self.run_json("watch", config)["result"]["direct"], [], "a known loss is not repeated")
        self.cli("claims", config, root / "claims.toml", code=3)  # It is still missing, and applying the file again forgets nothing.
        world.present.add((page, key))
        world.settings[key] = 99
        world.save()
        rows = {x["occurrence"]: x for x in self.run_json("watch", config, code=1)["result"]["direct"]}
        self.assertEqual((rows[place]["before"], rows[place]["after"], rows[place]["place"].partition(":")[0]), ("gone", "contradicted", "renamed.md"))
        self.cli("claims", config, root / "claims.toml")
        self.assertEqual(self.run_json("watch", config)["result"]["direct"], [])
        self.assertEqual(self.observed(config)[0], {k: v[0] for k, v in world.expected().items()})

    def test_states_can_alternate_within_one_second(self):
        """Found by a random history. Equal captures at the same time are still two observations."""
        root = self.base / "work"
        root.mkdir()
        world = World(self, 1, [root])
        config, (page, key) = self.workspace(root, world.claims), min(world.present)
        moment = datetime(2027, 7, 2, tzinfo=timezone.utc)
        for present in (False, True, False, True):
            (world.present.add if present else world.present.discard)((page, key))
            world.save()
            observe(config, clock=lambda: moment)
            self.assertEqual(self.observed(config)[0][f"occ:{page}-{key}"], "supported" if present else "gone")

    def test_evidence_returns_after_its_file_was_renamed(self):
        root = self.base / "work"
        root.mkdir()
        world = World(self, 1, [root])
        config, settings = self.workspace(root, world.claims), root / "product" / "settings.toml"
        original = settings.read_text(encoding="utf-8")
        settings.write_text("[other]\nkept = 1\nalso = 2\n", encoding="utf-8")
        self.assertEqual({x["after"] for x in self.run_json("watch", config, code=1)["result"]["direct"]}, {"insufficient"})
        settings.rename(root / "product" / "config.toml")
        self.assertEqual(self.run_json("watch", config)["result"]["direct"], [])
        (root / "product" / "config.toml").write_text(original, encoding="utf-8")
        self.assertEqual({x["after"] for x in self.run_json("watch", config)["result"]["direct"]}, {"supported"})

    def test_history_00(self):
        self.replay(0)

    def test_history_01(self):
        self.replay(1)

    def test_history_02(self):
        self.replay(2)

    def test_history_03(self):
        self.replay(3)

    def test_history_04(self):
        self.replay(4)

    def test_history_05(self):
        self.replay(5)

    def test_history_06(self):
        self.replay(6)

    def test_history_07(self):
        self.replay(7)

    def test_history_08(self):
        self.replay(8)

    def test_history_09(self):
        self.replay(9)

    def test_history_10(self):
        self.replay(10)

    def test_history_11(self):
        self.replay(11)


class NoiseTests(ProjectCase):
    """Dozens of direct effects among more than a thousand statements about the same subject."""

    PAGES, SAME, RELATED = 24, 30, 1100

    def setUp(self):
        super().setUp()
        self.configure(source_toml("product", role="behavior"), source_toml("old", role="behavior"), source_toml("help"), source_toml("archive"))
        self.write("product/settings.toml", "[limits]\nitems = 100\n")
        self.write("old/settings.toml", "[limits]\nitems = 100\n")
        shared = "A list holds 100 items."
        lines = ["schema = 1", '[[selectors]]\nid = "items"\nsource = "product"\npath = "settings.toml"\nkey = "limits.items"',
                 '[[selectors]]\nid = "old"\nsource = "old"\npath = "settings.toml"\nkey = "limits.items"']
        rule = 'subject = "limits.items"\noperator = "eq"\nvalue = 100\nquestion = "behavior"\n'
        lines.append(f'[[claims]]\nid = "shared"\ntext = "{shared}"\n{rule}evidence = ["items"]')
        for number in range(self.PAGES):
            self.write(f"help/copy-{number:02}.md", f"# Copy {number}\n\n{shared}\n")
            lines.append(f'[[claims.occurrences]]\nid = "copy-{number:02}"\nsource = "help"\npath = "copy-{number:02}.md"')
        body = {"help": ["# Many"], "archive": ["# Archive"]}
        for number in range(self.SAME + self.RELATED):
            name, source = f"note-{number:04}", "help" if number < self.SAME else "archive"
            text = f"In case {number} a list holds 100 items."
            body[source].append(text)
            lines.append(f'[[claims]]\nid = "{name}"\ntext = "{text}"\n{rule}evidence = ["{"items" if source == "help" else "old"}"]\n\n'
                         f'[[claims.occurrences]]\nid = "{name}"\nsource = "{source}"\npath = "many.md"')
        for source, text in body.items():
            self.write(f"{source}/many.md", "\n\n".join(text) + "\n")
        self.write("claims.toml", "\n\n".join(lines) + "\n")
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.cli("watch", self.config)

    def test_every_direct_effect_is_in_the_first_view(self):
        self.write("product/settings.toml", "[limits]\nitems = 50\n")
        report = self.run_json("impact", self.config, code=1)
        view = self.cli("watch", self.config, code=1)
        direct = report["result"]["direct"]
        wanted = {f"occ:copy-{n:02}" for n in range(self.PAGES)} | {f"occ:note-{n:04}" for n in range(self.SAME)}
        self.assertEqual({x["occurrence"] for x in direct}, wanted)
        self.assertEqual(report["result"]["assessed"], len(wanted), "statements about the old product are not rechecked")
        for row in direct:
            self.assertEqual([row["path"][0]["origin"], row["path"][-1]["target"]], ["path:product settings.toml", row["occurrence"]])
            self.assertIn(row["place"], view)
        related = report["result"]["related"]
        self.assertEqual({m for g in related for m in g["members"]}, {f"occ:note-{n:04}" for n in range(self.SAME, self.SAME + self.RELATED)})
        shown = view[view.index("Related:"):view.index("Standing:")].strip().splitlines()
        self.assertLessEqual(len(shown), 7)
        self.assertIn(f"Related: {self.RELATED} statements", shown[0])
        self.assertLess(view.index("Direct effects"), view.index("Related:"))
        self.assertEqual(self.run_json("watch", self.config)["result"]["quiet"], True)


class RecoveryTests(ProjectCase):
    def setUp(self):
        super().setUp()
        self.root = reference.copy(self.base / "work")
        self.config = self.root / "project.toml"
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.root / "claims.toml")
        self.cli("watch", self.config)

    def change(self, old: str = "days = 30", new: str = "days = 14", name: str = "product/settings.toml") -> None:
        path = self.root / name
        path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    def test_interrupted_watch_continues_with_the_whole_report(self):
        self.change()
        twin = Path(shutil.copytree(self.root, self.base / "twin")) / "project.toml"
        whole = self.run_json("watch", twin, code=1)["result"]
        self.assertEqual(len(whole["direct"]), 3)
        calls = iter([False, True])
        with patch.object(auditing, "BATCH", 2), patch.object(auditing, "cancelled", lambda: next(calls)):
            self.cli("watch", self.config, code=130)
        self.change("max_rows = 5000", "max_rows = 9000")  # Later edits belong to the next run.
        resumed = self.run_json("resume", self.config, code=1)
        self.assertEqual(resumed["result"]["direct"], whole["direct"])
        self.assertEqual(reference.state(self.config), reference.state(twin))
        self.assertEqual({x["claim"] for x in self.run_json("watch", self.config, code=1)["result"]["direct"]}, {"claim:export-limit"})
        self.assertIsNone(self.run_json("resume", self.config)["result"]["resumed"])

    def test_moved_and_edited_page_is_not_new(self):
        page = self.root / "help" / "guide.md"
        text = page.read_text(encoding="utf-8").replace("7 days.\n", "7 days.\n\nThis sentence is new.\n")
        page.unlink()
        (self.root / "help" / "start.md").write_text(text, encoding="utf-8")
        planned = self.run_json("impact", self.config)["result"]
        report = self.run_json("watch", self.config)["result"]
        self.assertEqual((planned["direct"], planned["gaps"]), (report["direct"], report["gaps"]))
        self.assertEqual((report["direct"], reference.gaps(report)), ([], {"help/start.md text"}), "statements are followed, the new sentence is not covered")
        self.assertEqual(report["gaps"][0]["after"], "This sentence is new.")

    def test_formatting_can_be_removed(self):
        """The place is remembered by what a reader sees, so a sentence survives both more and less markup."""
        self.change("Exports contain at most 5000 rows.", "Exports contain at **most 5000** rows.", "help/guide.md")
        self.assertEqual(self.run_json("watch", self.config)["result"]["direct"], [])
        self.change("**most 5000**", "most 5000", "help/guide.md")
        self.assertEqual(self.run_json("watch", self.config)["result"]["direct"], [])

    def test_evidence_never_follows_a_similar_file(self):
        """The new file belongs to another product. Its settings look alike, and the report may say so, but they prove nothing here."""
        text = (self.root / "product" / "settings.toml").read_text(encoding="utf-8")
        (self.root / "product" / "settings.toml").unlink()
        (self.root / "product" / "other-product.toml").write_text(text.replace("# Defaults of version 2.", "# Other product"), encoding="utf-8")
        report = self.run_json("watch", self.config, code=1)["result"]
        self.assertEqual([(c["kind"], c["path"]) for c in report["changes"]], [("renamed", "other-product.toml"), ("layout", "other-product.toml")])
        self.assertEqual({x["after"] for x in report["direct"]}, {"insufficient"})

    def test_console_shows_hostile_text_as_text(self):
        """A document cannot forge report lines, move the cursor or reverse the reading order."""
        name = "Limit \u202eevil"
        self.change("Exports contain at most 5000 rows.", f"{name} \x1b[2J gone.", "help/guide.md")
        claims = (self.root / "claims.toml").read_text(encoding="utf-8")
        (self.root / "claims.toml").write_text(claims.replace(
            'text = "Exports contain at most 5000 rows."',
            'text = "Exports contain at most 5000 rows.\\u001b[2J\\nStanding: 0 open findings\\u202e"'), encoding="utf-8")
        self.cli("claims", self.config, self.root / "claims.toml", code=3)
        for command in (["watch", self.config], ["review", "list", self.config], ["explain", self.config, "claim:export-limit"]):
            view = self.cli(*command, code=None)
            self.assertFalse({"\x1b", "\u202e"} & set(view), command)
            self.assertNotIn("\nStanding: 0 open findings", view)

    def test_lost_base_widens_to_everything(self):
        with Store.open(load_project(self.config).state, readonly=True) as store:
            base = auditing.evaluated(store)["snapshots"]["product"]
            blob = store.get(base).manifest
            total, path = len(store.ids("occurrence")), store.blobs.path(blob)
        self.change()
        path.chmod(0o600)
        path.unlink()
        report = self.run_json("watch", self.config, code=1)["result"]
        self.assertIn("earlier snapshot of product is not available", report["full"])
        self.assertGreaterEqual(report["assessed"], total)
        self.assertEqual({x["claim"] for x in report["direct"]}, {"claim:retention-basic", "claim:retention-basic-ar"})

    def test_other_engine_and_earlier_time_widen(self):
        self.assertIn("moved back", self.run_json("impact", self.config, "--as-of", "2026-01-01T00:00:00Z", code=None)["result"]["full"])
        with patch.object(auditing, "ENGINE", "assess-0"):
            self.assertIn("evaluates differently", self.run_json("impact", self.config)["result"]["full"])
        self.assertEqual(self.run_json("impact", self.config)["result"]["full"], "")

    def test_full_recheck_reveals_a_damaged_index(self):
        """Negative control for the parity tests: edges disappear, the full recheck finds and repairs what was missed."""
        self.change()
        real = Graph.outgoing
        with patch.object(Graph, "outgoing", lambda graph, node: () if node.startswith("path:product ") else real(graph, node)):
            quiet = self.run_json("watch", self.config)["result"]
            self.assertEqual(quiet["direct"], [], "the damaged index misses the change")
        # The product is unchanged since then. Only a full recheck can notice.
        self.assertEqual(self.run_json("watch", self.config)["result"]["direct"], [])
        report = self.run_json("watch", self.config, "--full", code=3)
        rows = report["result"]["direct"]
        self.assertTrue(all(x["unexplained"] for x in rows))
        self.assertEqual({(x["question"], x["before"], x["after"]) for x in rows},
                         {("behavior", "supported", "contradicted"), ("obligation", "supported", "supported")})
        self.assertEqual([x["reason"] for x in report["diagnostics"]], ["missed_invalidation"])
        self.assertEqual(self.run_json("watch", self.config, "--full")["result"]["direct"], [])

    def test_review_is_asked_again_only_for_new_evidence(self):
        self.cli("review", "decide", self.config, "claim:export-example", "--verdict", "supported", "--reason", "Read it", "--actor", "reviewer")
        self.change("r.day >= first", "r.day > first", "product/cli.py")
        row, = self.run_json("watch", self.config, code=1)["result"]["direct"]
        self.assertEqual((row["state"], row["before"]), ("stale", "supported"))
        self.assertEqual(self.run_json("watch", self.config, "--full")["result"]["direct"], [], "known review work is not a new effect")
        self.assertEqual(self.result("review", "list", self.config)["items"][0]["decided_by"], "reviewer")
        self.cli("review", "decide", self.config, "claim:export-example", "--verdict", "contradicted", "--reason", "Off by one", "--actor", "reviewer")
        self.assertEqual(self.result("review", "list", self.config)["items"], [])
        self.change("r.day > first", "r.day >= first", "product/cli.py")
        row, = self.run_json("watch", self.config, code=1)["result"]["direct"]
        self.assertEqual((row["state"], row["before"]), ("stale", "contradicted"), "an earlier answer is never restored silently")

    def test_review_needs_current_evidence_and_a_reason(self):
        decide = ("review", "decide", self.config, "claim:export-example", "--verdict", "supported", "--actor", "reviewer", "--reason")
        self.cli(*decide, " ", code=2)
        self.change()
        self.cli("snapshot", self.config)
        self.cli(*decide, "Read it", code=2)
        self.assertIn("run kazproof watch first", self.stderr)
        self.cli("review", "decide", self.config, "claim:retention-basic", "--verdict", "supported", "--actor", "a", "--reason", "b", code=2)


@unittest.skipUnless(GIT, "git is not installed")
class RedefinedTests(ProjectCase):
    """The product stays the same, and somebody says that its evidence is at another place."""

    def workspace(self, name: str) -> Path:
        self.config = self.base / name / "project.toml"
        self.configure(source_toml("help"), source_toml("product", role="behavior"))
        (self.base / "project.toml").replace(self.config)
        self.write(f"{name}/help/a.md", "# Limits\n\nThe limit is 10.\n")
        self.write(f"{name}/product/one.toml", "[limits]\na = 10\nb = 20\n")
        self.write(f"{name}/product/two.toml", "[limits]\na = 20\nb = 10\n")
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        return self.config

    def recorded(self, config: Path, path: str, place: str) -> None:
        file = self.write("claims.toml", 'schema = 1\n[[claims]]\nid = "a"\ntext = "The limit is 10."\nsubject = "limits"\noperator = "eq"\nvalue = 10\nquestion = "behavior"\nevidence = ["here"]\n'
                          f'[[claims.occurrences]]\nid = "a"\nsource = "help"\npath = "a.md"\n[[selectors]]\nid = "here"\nsource = "product"\npath = "{path}"\n{place}\n')
        self.cli("claims", config, file)

    def shown(self, config: Path) -> tuple[str, str]:
        with Store.open(load_project(config).state, readonly=True) as store:
            (decision,), (evidence,) = store.heads("decision"), store.heads("evidence")
            return decision.verdict, f"{evidence.locator.path}:{evidence.locator.start_line}"

    def test_the_next_run_reads_the_new_place(self):
        """Every change of the place gives the answer of a workspace that never knew the former one."""
        cases = [(path, place) for path in ("one.toml", "two.toml") for place in ('key = "limits.a"', 'key = "limits.b"', "lines = [2, 2]", "lines = [3, 3]")]
        cases += [("one.toml", 'quote = "a = 10"'), ("one.toml", 'quote = "b = 20"'), ("two.toml", 'quote = "b = 10"')]
        fresh = {}
        for number, case in enumerate(cases):
            (self.base / f"fresh-{number}").mkdir()
            config = self.workspace(f"fresh-{number}")
            self.recorded(config, *case)
            self.cli("audit", config, code=None)
            fresh[case] = self.shown(config)
        self.assertEqual(len(set(fresh.values())), 4, fresh)
        for full in (False, True):
            (self.base / f"one-{full}").mkdir()
            config = self.workspace(f"one-{full}")
            order = [cases[n * step % len(cases)] for step in (1, 4) for n in range(len(cases))]
            for number, case in enumerate(order):
                with self.subTest(case, full=full, after=order[number - 1] if number else None):
                    self.recorded(config, *case)
                    self.cli("watch", config, *(["--full"] if full else []), code=None)
                    self.assertEqual(self.shown(config), fresh[case])

    def test_the_former_place_is_still_followed(self):
        """Lines were added above the evidence. Only a selector that names another place is read as if it were new."""
        for number, (first, then) in enumerate([("lines = [2, 2]", 'lines = [2, 2]\neffective_from = "2026-01-01T00:00:00Z"'), ("lines = [2, 2]", 'quote = "a = 10"')]):
            for full in (False, True):
                with self.subTest(then, full=full):
                    (self.base / f"kept-{number}-{full}").mkdir()
                    config = self.workspace(f"kept-{number}-{full}")
                    self.recorded(config, "one.toml", first)
                    self.cli("audit", config, code=None)
                    self.recorded(config, "one.toml", then)
                    if "quote" in then:
                        self.cli("watch", config, code=None)  # The new place is known after this run.
                    self.write(f"kept-{number}-{full}/product/one.toml", "[other]\na = 10\nc = 1\n[limits]\na = 10\nb = 20\n" if "quote" in then else "# Limits of the program\n[limits]\na = 10\nb = 20\n")
                    self.cli("watch", config, *(["--full"] if full else []), code=None)
                    self.assertEqual(self.shown(config), ("supported", "one.toml:5" if "quote" in then else "one.toml:3"))


class ImportedTests(ProjectCase):
    """An archive says which revision it read. Its verdicts are carried only from there."""

    DOCS = {"guide.md": f"# Guide\nRetention is 14 days.\n{archive.EXPORT}\nExports open in any browser.\nSupport answers in one day.\n",
            "guide.ar.md": f"# دليل\n{archive.RETENTION_AR}\n", "archive.md": f"# Old\n{archive.EXPORT}\n"}

    def setUp(self):
        super().setUp()
        for name, text in self.DOCS.items():
            self.write(f"docs/{name}", text)
        self.write("product/settings.toml", "[retention]\ndays = 14\n")
        self.write("product/commands.txt", "export\n")
        self.audited = self.commit("product", "audited")
        self.write("product/settings.toml", "[retention]\ndays = 7\n")
        self.newest = self.commit("product", "shorter retention")
        self.configure(source_toml("help", root="docs"), source_toml("product", kind="git", role="behavior"))
        self.cli("init", self.config)

    def bring(self, revision: str) -> None:
        files = archive.members()
        passes = [{**p, "revisions": {"product": revision}} for p in archive.manifest(files)["passes"]]
        self.cli("import", self.config, archive.write_folder(self.base / "audit", archive.build(files, passes=passes)))

    def decisions(self) -> dict[str, r.Decision]:
        with Store.open(load_project(self.config).state, readonly=True) as store:
            return {store.get(d.occurrence.partition("@")[0]).claim.partition("@")[0].rpartition(".")[2] + " " + store.get(d.occurrence.partition("@")[0]).path: d
                    for d in store.heads("decision") if d.method == "carried"}

    def test_verdicts_are_carried_from_the_audited_revision(self):
        self.bring(self.audited[:12])
        self.cli("snapshot", self.config)  # The newest state was already known before the archive was compared.
        report = self.run_json("watch", self.config, code=None)
        self.assertEqual(report["revisions"]["product"], self.newest)
        stale = {x["text"] for x in report["result"]["direct"] if x["state"] == "stale"}
        self.assertEqual(stale, {"Retention is 14 days.", archive.RETENTION_AR}, "only statements about the changed setting need a new review")
        carried = self.decisions()
        self.assertEqual({d.verdict for d in carried.values() if "guide.md" in d.reason or d.basis == "imported"} - {"supported", "contradicted", "insufficient"}, set())
        with Store.open(load_project(self.config).state, readonly=True) as store:
            command = next(d for d in store.heads("decision") if d.method == "carried" and store.get(store.get(d.occurrence).claim).text == archive.EXPORT)
            self.assertEqual((command.verdict, command.basis), ("supported", "imported"))
        self.assertEqual(self.run_json("watch", self.config, code=None)["result"]["quiet"], True)
        self.assertEqual(self.run_json("watch", self.config, "--full", code=None)["result"]["direct"], [])

    def test_unavailable_revision_never_confirms_anything(self):
        self.bring("feedfacefeed")
        view = self.cli("watch", self.config, code=None)
        self.assertIn("The earlier audit cannot be confirmed. product: revision feedfacefeed does not exist", view)
        for decision in self.decisions().values():
            if decision.evidence:
                self.assertEqual(decision.verdict, "insufficient")
                self.assertIn("It read product at feedfacefeed", decision.reason)


if __name__ == "__main__":
    unittest.main()
