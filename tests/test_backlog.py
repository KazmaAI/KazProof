"""Findings of an old audit on the way to an approved release: one link for many places, unproven statements, limits and what stays after a rollback."""
from __future__ import annotations

from collections.abc import Callable
import hashlib
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app.verifying import _backed
from kazproof.domain import records as r
from kazproof.domain.scope import Scope
from kazproof.project import load_project
from kazproof.storage.store import Store
from support import reference
from support.project import ProjectCase

DAYS, ROWS, SPEED = "cause:818793e87c089de7a943c49b", "cause:a486f7e679afe0a39d93366c", "cause:57e49641d9a452c4273b42eb"
SETTING = ("--source", "product", "--path", "settings.toml", "--key")


class BacklogCase(ProjectCase):
    """The example, after its old audit was imported and compared with the pages of today."""

    def setUp(self):
        super().setUp()
        self.root = reference.copy(self.base / "help", "backlog")
        self.config = self.root / "project.toml"
        self.prepare()
        for command in (("init",), ("import", self.root / "audit"), ("snapshot",)):
            self.cli(command[0], self.config, *command[1:])
        self.cli("audit", self.config, code=3)

    def prepare(self) -> None:
        """Changes of the example before it is read."""

    def audit_rows(self, name: str, change: Callable[[list[dict]], object]) -> None:
        path, about = self.root / f"audit/{name}.jsonl", self.root / "audit/archive.json"
        rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
        change(rows)
        path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8", newline="\n")
        data, content = json.loads(about.read_text(encoding="utf-8")), path.read_bytes()
        data["files"][path.name] = {"bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()}
        data["passes"][0]["declared"][name] = len(rows)
        about.write_text(json.dumps(data), encoding="utf-8")

    def edit(self, path: str, old: str, new: str) -> None:
        text = (self.root / path).read_text(encoding="utf-8")
        self.assertEqual(text.count(old), 1, old)
        (self.root / path).write_text(text.replace(old, new), encoding="utf-8", newline="\n")

    def publish(self) -> None:
        with patch.object(sys, "argv", ["build.py", str(self.root)]):
            runpy.run_path(str(self.root / "build.py"), run_name="__main__")

    def confirm(self, *causes: str) -> None:
        for cause in causes:
            self.cli("group", "confirm", self.config, cause, "--reason", "It is one mistake", "--actor", "kim")

    def link(self, *what: str, key: str = "export.days", more: tuple[str, ...] = (), code: int = 0) -> str:
        return self.cli("review", "link", self.config, *what, *SETTING, key, *more, "--reason", "This setting decides it", "--actor", "kim", code=code)

    def fix(self, action: str, cause: str, *args: str, actor: str = "", code: int | None = 0) -> dict:
        reason = ("--reason", "Read every page") if action == "verify" else ()
        return self.run_json("fix", action, self.config, cause, "--actor", actor or ("ann" if action == "verify" else "lee"), *reason, *args, code=code)["result"]["fix"]

    def store(self) -> Store:
        return Store.open(load_project(self.config).state, readonly=True)

    def head(self, ident: str) -> r.Record:
        with self.store() as store:
            return store.get(ident)

    def members(self, cause: str) -> list[r.Finding]:
        with self.store() as store:
            return [store.get(f) for f in store.get(cause).members]

    def said(self, words: str) -> r.Claim:
        with self.store() as store:
            return next(c for c in store.heads("claim") if words in c.text)

    def answers(self, words: str) -> set[tuple[str, str]]:
        """Verdict and basis of the current answers about statements with these words."""
        from kazproof.evidence.links import decisions
        with self.store() as store:
            return {(d.verdict, d.basis) for d in decisions(store) if words in store.get(store.get(d.occurrence).claim).text}

    def places(self, fix: dict) -> dict[str, str]:
        return {p["place"]: p["state"] for p in fix["places"]}


class OwnWordsTests(BacklogCase):
    def prepare(self) -> None:
        self.audit_rows("claims", lambda rows: rows[2].update(claim="files are kept for 30 days."))

    def test_the_old_audit_used_its_own_words(self):
        """A part of a sentence can lack what makes it true, so the meaning of the whole one is not used."""
        (claim,) = self.claims("files are kept for 30 days.")
        with self.store() as store:
            self.assertEqual([o.status for o in store.referrers(claim.id, kind="occurrence", role="claim")], ["resolved"])
        self.link(claim.id)
        self.assertIsNone(self.head(claim.id).predicate)

    def claims(self, text: str) -> list[r.Claim]:
        with self.store() as store:
            return [c for c in store.heads("claim") if c.text == text]


class LinkTests(BacklogCase):
    def used(self) -> dict[str, list[tuple[str, str]]]:
        """The evidence that counts for each statement."""
        with self.store() as store:
            return {c.text: sorted((store.get(b.selector).form, b.role) for b in store.referrers(c.id, kind="binding") if b.role != "none") for c in store.heads("claim")}

    def test_one_link_for_every_place_of_a_cause(self):
        self.confirm(DAYS)
        self.assertEqual({(c, d) for c, d in self.answers("30")}, {("contradicted", "imported")})
        text = self.link(DAYS)
        self.assertEqual((text.count("linked  Export files are kept for 30 days."), text.count("linked  تُحفظ ملفات التصدير لمدة 30 يومًا.")), (2, 2))
        self.assertEqual({k: v for k, v in self.used().items() if "30" in k}, dict.fromkeys(["Export files are kept for 30 days.", "تُحفظ ملفات التصدير لمدة 30 يومًا."], [("key", "decisive")]), "the bare line of the old audit is not needed any more")
        for words in ("kept for 30", "لمدة 30"):
            claim = self.said(words)
            self.assertEqual((claim.predicate.value, claim.predicate.unit, claim.origin.namespace, claim.rev), (30, "day", "winter-audit", 2))
        self.cli("audit", self.config, code=3)
        self.assertEqual({(c, d) for c, d in self.answers("30")}, {("contradicted", "verified")}, "a rule says it now")
        self.assertEqual({f.status for f in self.members(DAYS)}, {"triaged"}, "the finding stays the one that somebody confirmed")
        self.assertEqual(self.result("workspace", "check", self.config)["problems"], [])

    def test_what_can_be_named(self):
        self.confirm(DAYS)
        claim, finding = self.said("kept for 30").id, self.members(DAYS)[0].id
        with self.store() as store:
            place = store.referrers(claim, kind="occurrence", role="claim")[0].id
        for what, number in (((claim,), 1), ((place,), 1), ((finding,), 1), ((claim, place, finding), 1), ((DAYS, claim), 4)):
            with self.subTest(what=what):
                found = self.result("review", "link", self.config, *what, *SETTING, "export.days", "--reason", "x", "--actor", "kim")
                self.assertEqual(len(set(found["claims"])), len(found["claims"]))
                self.assertEqual(len(found["claims"]), number if len(what) < 3 else len(set(found["claims"])))
        self.cli("review", "link", self.config, ROWS, *SETTING, "export.rows", "--reason", "x", "--actor", "kim", code=2)
        self.assertIn("does not exist", self.stderr, "nobody confirmed that cause")

    def test_words_that_the_page_no_longer_has(self):
        """What the page says today is no reading of the old words."""
        self.edit("guide/en/export.md", "An export has at most 500 rows.", "An export has at most 600 rows.")
        self.cli("snapshot", self.config)
        self.cli("audit", self.config, code=3)
        claim = self.said("at most 500")
        self.link(claim.id, key="export.rows")
        self.assertIsNone(self.said("at most 500").predicate)

    def test_the_words_of_the_page_decide_and_not_a_number_in_them(self):
        """The heading above and the condition beside a value belong to it."""
        self.edit("guide/en/export.md", "An export has at most 500 rows.", "If you use a trial, an export has at most 500 rows.")
        self.audit_rows("claims", lambda rows: rows[4].update(claim="If you use a trial, an export has at most 500 rows."))
        other = self.base / "again"
        self.cli("init", self.config, "--state-dir", other)
        for command in (("import", self.root / "audit"), ("snapshot",)):
            self.cli(command[0], self.config, *command[1:], "--state-dir", other)
        self.cli("audit", self.config, "--state-dir", other, code=3)
        with Store.open(other, readonly=True) as store:
            claim = next(c for c in store.heads("claim") if "trial" in c.text)
        self.cli("review", "link", self.config, claim.id, *SETTING, "export.rows", "--reason", "x", "--actor", "kim", "--state-dir", other)
        with Store.open(other, readonly=True) as store:
            linked = store.get(claim.id)
        self.assertEqual((linked.predicate.value, linked.predicate.operator, len(linked.conditions), linked.context), (500, "le", 1, ("Export files",)))

    def test_the_project_says_what_a_name_means(self):
        (self.root / "project.toml").write_text((self.root / "project.toml").read_text(encoding="utf-8") + '\n[[terms]]\nid = "plan.trial"\nnames = { en = ["Trial"] }\nscope = { plan = "trial" }\n', encoding="utf-8")
        self.edit("guide/en/export.md", "# Export files", "# Export files on Trial")
        self.cli("snapshot", self.config)
        self.cli("audit", self.config, code=3)
        claim = self.said("at most 500")
        self.link(claim.id, key="export.rows")
        self.assertEqual(self.said("at most 500").scope, Scope({"plan": ("trial",)}))

    def test_a_statement_that_a_person_wrote_keeps_its_meaning(self):
        """Whoever wrote the claims file left the value out on purpose, or forgot it. Both are for them to change."""
        (self.root / "claims.toml").write_text('schema = 1\n[[claims]]\nid = "files"\ntext = "Export files are kept for 30 days."\n[[claims.occurrences]]\nsource = "guide"\npath = "en/questions.md"\n', encoding="utf-8")
        self.cli("claims", self.config, self.root / "claims.toml")
        self.link("claim:files")
        self.assertIsNone(self.head("claim:files").predicate)

    def test_which_earlier_evidence_is_replaced(self):
        """Only what the new evidence says better. Another file, another line or another value can still matter."""
        claim = self.said("kept for 30")
        (self.root / "product/other.toml").write_text("[export]\ndays = 14\n", encoding="utf-8")
        self.cli("snapshot", self.config)

        def used() -> list[tuple[str, str, object]]:
            with self.store() as store:
                found = [store.get(b.selector) for b in store.referrers(claim.id, kind="binding") if b.role != "none"]
                return sorted((s.path, s.form, s.key or s.quote or s.lines) for s in found)

        def link(path: str, *what: str) -> None:
            self.cli("review", "link", self.config, claim.id, "--source", "product", "--path", path, *what, "--reason", "x", "--actor", "kim")
        bare = ("settings.toml", "lines", (2, 2))
        self.assertEqual(used(), [bare])
        link("other.toml", "--key", "export.days")
        other = ("other.toml", "key", "export.days")
        self.assertEqual(used(), [other, bare], "the same line of another file")
        link("settings.toml", "--key", "export.rows")
        rows = ("settings.toml", "key", "export.rows")
        self.assertEqual(used(), [other, rows, bare], "another line of the same file")
        link("settings.toml", "--key", "export.days")
        days = ("settings.toml", "key", "export.days")
        self.assertEqual(used(), [other, days, rows], "the value in that line")
        link("settings.toml", "--quote", "days = 14")
        link("settings.toml", "--quote", "rows = 500")
        self.assertEqual(used(), [other, days, rows, ("settings.toml", "quote", "days = 14"), ("settings.toml", "quote", "rows = 500")])

    def test_an_example_is_checked_once_it_has_evidence(self):
        path = self.root / "guide/en/export.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n```sh\nexport --days 30\n```\n", encoding="utf-8", newline="\n")
        self.cli("snapshot", self.config)
        self.cli("extract", self.config, "--source", "guide")
        claim = self.said("export --days 30")
        self.assertEqual(claim.disposition, "example")
        self.link(claim.id)
        self.assertEqual(self.head(claim.id).disposition, "checkable")

    def test_context_changes_nothing(self):
        claim = self.said("at most 500")
        self.cli("review", "link", self.config, claim.id, *SETTING, "export.rows", "--context", "--reason", "x", "--actor", "kim")
        self.assertIsNone(self.head(claim.id).predicate, "nobody decides with it")
        self.assertEqual(self.used()[claim.text], [("key", "context"), ("lines", "decisive")])


class LimitTests(BacklogCase):
    """`rows = 300` can be any number. Only its name or a person says that it is the most."""

    WORDS = "at most 500"

    def judged(self, rows: int, *more: str) -> tuple[str, str]:
        self.edit("product/settings.toml", "rows = 500", f"rows = {rows}")
        text = self.link(self.said(self.WORDS).id, key="export.rows", more=more)
        self.assertEqual("can be any value by its name" in text, not more)
        self.cli("audit", self.config, code=None)
        (answer,) = self.answers(self.WORDS)
        self.edit("product/settings.toml", f"rows = {rows}", "rows = 500")
        return answer

    def test_what_a_person_says_about_the_value(self):
        self.assertEqual(self.judged(300), ("supported", "verified"), "the control, 300 rows are within 500")
        self.assertEqual(self.judged(300, "--limit", "maximum"), ("contradicted", "verified"))
        self.assertEqual(self.judged(700, "--limit", "maximum"), ("contradicted", "verified"))
        self.assertEqual(self.judged(500, "--limit", "maximum"), ("supported", "verified"))
        self.assertEqual(self.judged(300, "--limit", "minimum"), ("insufficient", "verified"), "the least says nothing about the most")
        with self.store() as store:
            self.assertEqual([store.get(b.selector).limit for b in store.referrers(self.said(self.WORDS).id, kind="binding") if b.role != "none"], ["minimum"], "one link to the same value")
        self.assertEqual(self.judged(300), ("supported", "verified"), "and it can be taken back")

    def test_the_hint_is_only_given_where_it_matters(self):
        self.assertNotIn("any value", self.link(self.said("kept for 30").id))
        text = self.cli("review", "link", self.config, self.said(self.WORDS).id, "--source", "product", "--path", "settings.toml", "--lines", "3", "--reason", "x", "--actor", "kim")
        self.assertNotIn("any value", text, "a person reads the line")
        self.edit("product/settings.toml", "rows = 500", "max_rows = 500")
        self.cli("snapshot", self.config)
        self.assertNotIn("any value", self.link(self.said(self.WORDS).id, key="export.max_rows"))

    def test_only_a_single_value_can_be_a_limit(self):
        self.cli("review", "link", self.config, self.said(self.WORDS).id, "--source", "product", "--path", "settings.toml", "--lines", "3", "--limit", "maximum", "--reason", "x", "--actor", "kim", code=2)
        self.assertIn("only a single value can be a maximum", self.stderr)

    def test_a_limit_in_a_claims_file(self):
        self.edit("product/settings.toml", "rows = 500", "rows = 300")
        self.cli("snapshot", self.config)
        claims = self.root / "claims.toml"
        text = "\n".join(["schema = 1", '[[selectors]]\nid = "rows"\nsource = "product"\npath = "settings.toml"\nkey = "export.rows"\n',
                          '[[claims]]\nid = "rows"\ntext = "An export has at most 500 rows."\nsubject = "rows"\noperator = "le"\nvalue = 500\nevidence = ["rows"]\n[[claims.occurrences]]\nsource = "guide"\npath = "en/export.md"\n'])
        for limit, verdict in (("", "supported"), ('limit = "maximum"\n', "contradicted"), ("", "supported")):
            claims.write_text(text.replace('key = "export.rows"\n', f'key = "export.rows"\n{limit}'), encoding="utf-8")
            self.cli("claims", self.config, claims)
            self.cli("audit", self.config, code=None)
            with self.store() as store:
                self.assertEqual({d.verdict for o in store.referrers("claim:rows", kind="occurrence", role="claim") for d in store.referrers(o.id, kind="decision", role="occurrence")}, {verdict})


class DoubtTests(BacklogCase):
    """An old audit also objects to statements that it did not call wrong."""

    def prepare(self) -> None:
        self.edit("product/settings.toml", "rows = 500", "rows = 500\nseconds = 40")

        def praise(rows: list[dict]) -> None:
            rows[4]["verdict"] = "TRUE"
        self.audit_rows("claims", praise)

    def test_a_sentence_that_nobody_could_prove_is_deleted(self):
        self.confirm(SPEED)
        self.assertIn("no place of", self.refused("applied", SPEED), "nothing was corrected yet")
        self.edit("guide/en/export.md", "\nMost exports are ready within a minute.\n", "")
        fix = self.fix("applied", SPEED)
        self.assertEqual((self.places(fix)["guide/en/export.md:7"], fix["status"]), ("gone", "applied"), "the site still says it")
        self.edit("guide/ar/export.md", "\nتكون معظم ملفات التصدير جاهزة خلال دقيقة.\n", "")
        self.publish()
        self.assertEqual(self.fix("applied", SPEED)["status"], "awaiting_verification")
        with self.store() as store:
            self.assertEqual(sum(p.status == "open" for p in store.heads("packet")), 1, "somebody has to say whether the statement was lost")
        self.cli("fix", "verify", self.config, SPEED, "--actor", "ann", "--reason", "Gone from every page")
        self.assertEqual({f.status for f in self.members(SPEED)}, {"closed"})
        with self.store() as store:
            self.assertEqual([p.status for p in store.heads("packet")], ["answered"])
            gone = next(o for o in store.heads("occurrence") if "within a minute" in store.get(o.claim).text)
            self.assertEqual((gone.state, store.author(gone.ref)), ("removed", "ann"))

    def refused(self, action: str, cause: str) -> str:
        self.cli("fix", action, self.config, cause, "--actor", "lee", code=2)
        return self.stderr

    def proven(self, by: str) -> dict:
        self.confirm(SPEED)
        self.cli("review", "link", self.config, SPEED, *SETTING, "export.seconds", "--reason", "Measured for a week", "--actor", by)
        self.cli("audit", self.config, code=1)
        return self.fix("applied", SPEED)

    def test_who_found_the_mistake(self):
        def told(*who: str) -> str:
            return _backed([SimpleNamespace(witness=w) for w in who])
        self.assertEqual(told("", ""), "The check finds the mistake in the former state of every place, and in none now")
        self.assertEqual(told("an earlier audit", "ann", "ann"), "The mistake in the former state was found by an earlier audit at 1 place and ann at 2 places. No rule could repeat that")
        self.assertEqual(told("ann", ""), "The mistake in the former state was found by ann at 1 place and by the check at the others. No rule could repeat that")

    def test_a_proof_that_was_missing(self):
        self.assertEqual(self.places(self.proven("sam")), {"guide/en/export.md:7": "right"})
        text = self.cli("fix", "verify", self.config, SPEED, "--actor", "ann", "--reason", "Saw the numbers")
        self.assertIn("The mistake in the former state was found by an earlier audit at 1 place. No rule could repeat that", text)

    def test_a_proof_by_whoever_corrected_it(self):
        self.assertEqual(self.places(self.proven("lee")), {"guide/en/export.md:7": "own"})

    def test_an_objection_to_a_statement_that_is_right(self):
        """No rule knows what was wrong with it. Whoever verifies the correction has to read it."""
        self.confirm(ROWS)
        self.link(ROWS, key="export.rows")
        self.assertIn("no place of", self.refused("applied", ROWS), "a proof does not settle an objection to something else")
        self.edit("guide/en/export.md", "An export has at most 500 rows.", "One export has at most 500 rows.")
        self.publish()
        fix = self.fix("applied", ROWS)
        self.assertEqual(self.places(fix), {"guide/en/export.md:5": "inspect"})
        self.assertIn("objected to something else than the facts", fix["places"][0]["note"])
        self.assertEqual(self.fix("verify", ROWS, code=3)["status"], "awaiting_verification")
        self.assertEqual(self.fix("verify", ROWS, "--inspected", fix["places"][0]["occurrence"])["status"], "verified")


class ReleaseTests(BacklogCase):
    """From the import to an approval and back."""

    def settled(self) -> None:
        self.confirm(DAYS, ROWS, SPEED)
        self.link(DAYS)
        self.link(ROWS, key="export.rows", more=("--limit", "maximum"))
        self.cli("audit", self.config, code=3)
        for page in ("export", "questions"):
            self.edit(f"guide/en/{page}.md", "30 days", "14 days")
            self.edit(f"guide/ar/{page}.md", "30 يومًا", "14 يومًا")
        self.edit("guide/en/export.md", "\nMost exports are ready within a minute.\n", "")
        self.edit("guide/ar/export.md", "\nتكون معظم ملفات التصدير جاهزة خلال دقيقة.\n", "")
        self.publish()
        for cause in (DAYS, ROWS, SPEED):
            self.fix("applied", cause)
            self.assertEqual(self.fix("verify", cause)["status"], "verified")

    def complete(self) -> None:
        self.settled()
        self.cli("extract", self.config, "--source", "guide")
        self.link(self.said("500 صف").id, key="export.rows", more=("--limit", "maximum"))
        self.cli("audit", self.config)

    def freeze(self) -> str:
        return self.result("baseline", "freeze", self.config, "--actor", "finn")["baseline"]["id"]

    def test_every_copy_is_accounted_for(self):
        """The old audit knew four copies. The four pages of the site follow them, and none closes on its own."""
        self.settled()
        found = self.members(DAYS)
        self.assertEqual(({f.status for f in found}, len(found)), ({"closed"}, 4))
        with self.store() as store:
            fix = next(f for f in store.referrers(DAYS, kind="remediation", role="cause"))
            shown = {store.get(e.occurrence).path for e in fix.places}
            new, former = (store.get(c) for c in fix.checks)
            self.assertEqual((new.population, new.outcome, former.population, former.outcome), ("4 places", "passed", "4 places", "passed"))
        self.assertEqual(shown, {"en/export.md", "en/questions.md", "ar/export.md", "ar/questions.md"})
        with self.store() as store:
            self.assertEqual([f.status for f in store.heads("finding") if f.status not in r.CLOSED], [])

    def test_the_old_audit_did_not_read_everything(self):
        """Closed findings are not enough for a clean label. The pages have to be read as a whole."""
        self.settled()
        self.cli("audit", self.config)
        self.freeze()
        said = self.result("baseline", "promote", self.config, "--approver", "rita", code=1)
        self.assertEqual({b["reason"]: b["count"] for b in said["blockers"]}, {"pages that nobody reviewed": 2})
        self.cli("extract", self.config, "--source", "guide")
        self.cli("audit", self.config, code=3)
        self.freeze()
        said = self.result("baseline", "promote", self.config, "--approver", "rita", code=1)
        self.assertEqual({b["reason"]: b["count"] for b in said["blockers"]}, {"statements without evidence": 1}, "the Arabic page has a sentence that the old audit had missed")

    def test_a_rollback_keeps_the_audit_and_every_decision(self):
        self.complete()
        self.freeze()
        first = self.result("baseline", "promote", self.config, "--approver", "rita")["baseline"]
        self.assertEqual((first["label"], first["standing"]), ("clean", "current"))
        self.edit("product/settings.toml", "rows = 500", "rows = 300")
        self.cli("audit", self.config, code=1)
        self.freeze()
        self.assertEqual(self.result("baseline", "promote", self.config, "--approver", "rita", code=1)["promoted"], False)
        self.cli("baseline", "promote", self.config, "--approver", "rita", "--label", "provisional", "--until", "2090-01-01T00:00:00Z", "--reason", "The page follows")

        def everything() -> dict[str, list[str]]:
            with self.store() as store:
                return {kind: [r.dump(old) for item in store.heads(kind) for old in store.history(item.id)] for kind in r.KINDS if kind not in ("baseline", "event")}
        before = everything()
        self.assertTrue(all(before[k] for k in ("decision", "finding", "cause", "remediation", "receipt", "evidence", "packet")))
        back = self.result("baseline", "rollback", self.config, "--reason", "Readers would get a wrong limit", "--actor", "olga")
        self.assertEqual((back["current"]["id"], back["problems"]), (first["id"], []))
        self.assertEqual(everything(), before)
        for ident in ("approved", back["revoked"][0]["id"]):
            self.assertTrue(self.result("baseline", "verify", self.config, ident)["verified"])
        self.assertEqual(self.result("workspace", "check", self.config)["problems"], [])

    def test_a_cause_that_returns_has_the_words_of_today(self):
        """The old audit said 400 rows. That advice is wrong once the product stops at 300."""
        self.confirm(ROWS)
        self.link(ROWS, key="export.rows", more=("--limit", "maximum"))
        self.assertEqual((self.head(ROWS).mechanism, self.head(ROWS).remedy), ("The product stops after 400 rows.", "Say 400 rows, or raise the limit."))
        self.edit("product/settings.toml", "rows = 500", "rows = 300")
        self.cli("audit", self.config, code=3)
        cause, (finding,) = self.head(ROWS), self.members(ROWS)
        self.assertEqual((cause.title, cause.mechanism, cause.remedy), ("Size of an export", "product/settings.toml export.rows: stated at most 500 rows, observed at most 300 rows.", "State 300 rows in every place, or show why the statement is right."))
        self.assertEqual(finding.suggested_fix, "")
        self.assertIn("The earlier audit said: The product stops after 400 rows.", finding.actual)
        self.edit("product/settings.toml", "rows = 300", "rows = 500")
        self.fix("applied", ROWS)
        self.assertEqual(self.fix("verify", ROWS)["status"], "verified")
        self.edit("product/settings.toml", "rows = 500", "rows = 200")
        self.cli("audit", self.config, code=3)
        cause = self.head(ROWS)
        self.assertEqual((cause.status, cause.remedy), ("confirmed", "State 200 rows in every place, or show why the statement is right."))

    def test_advice_without_a_value_never_gets_old(self):
        """The control for advice that names a value which is wrong by now."""
        self.edit("product/settings.toml", "rows = 500", "rows = 500\nseconds = 90")
        self.cli("snapshot", self.config)
        self.link(self.said("within a minute").id, key="export.seconds", more=("--limit", "maximum"))
        self.cli("audit", self.config, code=1)
        self.assertEqual({d for d in self.answers("within a minute")}, {("contradicted", "verified")})
        self.assertEqual(self.finding("within a minute").suggested_fix, "Measure it, or remove the promise.")

    def test_advice_stays_if_a_person_decides(self):
        """The reason of a person can leave the value out, so it says nothing against the advice."""
        claim = self.said("at most 500")
        self.cli("review", "decide", self.config, claim.id, "--verdict", "contradicted", "--reason", "I tried it and it stops earlier", "--actor", "kim")
        self.assertEqual(self.finding("at most 500").suggested_fix, "Say 400 rows, or raise the limit.")

    def finding(self, words: str) -> r.Finding:
        with self.store() as store:
            return next(f for f in store.heads("finding") if any(words in store.get(store.get(r.split_ref(store.get(d).occurrence)[0]).claim).text for d in f.decisions))

    def test_advice_that_still_holds_and_words_of_a_person_stay(self):
        self.cli("group", "confirm", self.config, DAYS, "--mechanism", "Somebody copied an old table.", "--remedy", "Say 14 days and tell support.", "--reason", "x", "--actor", "kim")
        self.link(DAYS)
        self.cli("audit", self.config, code=3)
        self.assertEqual({f.suggested_fix for f in self.members(DAYS)}, {"Say 14 days."})
        self.edit("product/settings.toml", "days = 14", "days = 7")
        self.cli("audit", self.config, code=3)
        self.assertEqual({f.suggested_fix for f in self.members(DAYS)}, {""})
        self.assertEqual((self.head(DAYS).mechanism, self.head(DAYS).remedy), ("Somebody copied an old table.", "Say 14 days and tell support."))

    def test_the_report_of_the_release(self):
        self.complete()
        self.freeze()
        self.cli("baseline", "promote", self.config, "--approver", "rita", "--reason", "The old findings are settled")
        self.cli("report", self.config, "--baseline", "approved", "--format", "markdown", "--output", self.base / "out", "--in", "en")
        page = (self.base / "out/report.en.md").read_text(encoding="utf-8")
        for text in ("with nothing open at that time", "How long export files are kept", "Size of an export", "Speed of an export"):
            self.assertIn(text, page)


if __name__ == "__main__":
    unittest.main()
