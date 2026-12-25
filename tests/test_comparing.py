"""Policies compared with published pages in a workspace: what a person accepts, dismisses and what later edits do to it."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import random
import shutil
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import comparing, extracting
from kazproof.evidence.stated import Glossary
from kazproof.project import load_project
from kazproof.storage.store import Store
from support.project import ProjectCase, rule_toml, source_toml

HEAD = "---\ndocument_id: RET-1\neffective_date: {since}\nversion: {number}\n---\n# Retention policy\n\n"
POLICY = ["Invoices are kept for 7 years.", "Chat messages are deleted after 30 days.", "Customers can export their data at any time.", "Backups must be encrypted."]
HELP = ["We keep invoices for 7 years.", "Chat messages are deleted after 90 days.", "Customers can export their data at any time.", "All backups are encrypted."]


class ComparingCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.policy("retention", POLICY)
        self.page("data", HELP)
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("help"),
                       rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True))
        self.cli("init", self.config)

    def policy(self, name: str, lines: list[str], since: str = "2027-01-01", number: int = 1) -> None:
        self.write(f"policy/{name}.md", HEAD.format(since=since, number=number) + "\n\n".join(lines) + "\n")

    def page(self, name: str, lines: list[str]) -> None:
        self.write(f"help/{name}.md", "# Your data\n\n" + "\n\n".join(lines) + "\n")

    def compared(self, *args) -> dict[str, dict]:
        """Comparisons by the text of the page, or of the policy if the page says nothing."""
        return {(x["other"] or x["governing"])["text"]: x for x in self.result("compare", self.config, *args, code=None)["comparisons"]}

    def every(self) -> dict[str, dict]:
        return self.compared(*(a for k in ("conflict", "outdated", "disagreement", "upcoming", "unclear", "qualifier", "missing", "agrees", "same") for a in ("--relation", k)))

    def accept(self, *idents: str) -> None:
        self.cli("review", "accept", self.config, *idents, "--reason", "same subject", "--actor", "rana")

    def agree(self) -> None:
        """What somebody does who read the list: equal words with one answer, everything else by its ID."""
        listed = [x["agrees_with"] for x in self.result("statements", self.config, "--lacking", "agrees")["statements"]]
        self.accept(*(x["comparison"] for x in listed if not x["confirmed"]))

    def dismiss(self, *idents: str) -> None:
        self.cli("review", "dismiss", self.config, *idents, "--reason", "another product", "--actor", "rana")

    def watch(self, *args) -> dict:
        return self.result("watch", self.config, *args, code=None)

    def verdicts(self) -> dict[str, str]:
        with Store.open(load_project(self.config).state) as store:
            return {store.get(store.get(d.occurrence.partition("@")[0]).claim).text: d.verdict for d in store.heads("decision")}

    def problems(self) -> list:
        with Store.open(load_project(self.config).state) as store:
            return store.problems()


class ProposalTests(ComparingCase):
    def test_a_comparison_proposes_and_never_decides(self):
        found = self.every()
        self.assertEqual({k: v["relation"] for k, v in found.items()}, {HELP[0]: "agrees", HELP[1]: "conflict", HELP[2]: "same", HELP[3]: "agrees"})
        conflict = found[HELP[1]]
        self.assertEqual([(d["aspect"], d["governing"], d["other"]) for d in conflict["differences"]], [("value", "30 days", "90 days")])
        self.assertEqual((conflict["governing"]["path"], conflict["governing"]["line"], conflict["other"]["line"]), ("retention.md", 10, 5))
        self.watch()
        self.assertEqual(self.verdicts(), {})
        state = self.result("audit", self.config, code=3)["state"]
        self.assertEqual((state["comparisons"], state["findings"], state["unlinked"], state["agreeing"], state["differing"]), ({"conflict": 1}, {}, 0, 3, 1))

    def test_what_the_program_says_about_pairs_of_pages_is_no_statement(self):
        """KazProof writes down that a page says the same in Arabic. Two such sentences name files with other numbers, and nobody wrote either of them."""
        for n in (12, 13):
            self.write(f"help/hall-{n}.md", f"# Hall {n}\n\nThe lift is on the left.\n")
            self.write(f"help/hall-{n}.ar.md", f"# القاعة {n}\n\nالمصعد على اليسار.\n")
        with self.config.open("a", encoding="utf-8") as stream:
            stream.write('\n[[translations]]\nid = "halls"\nsource = "help"\nlanguages = ["ar"]\npages = [{ from = "{page}.md", to = "{page}.ar.md" }]\n')
        before = self.every()
        self.cli("audit", self.config, code=None)
        self.write("help/more.md", "# More\n\nThe lift is slow.\n")  # So that everything is compared again.
        found = self.every()
        self.assertEqual({k for k in found if "says the same in" in k}, set())
        self.assertEqual({k: v["relation"] for k, v in found.items()}, {k: v["relation"] for k, v in before.items()})

    def test_what_counts_as_without_evidence(self):
        """Only what no document that decides speaks of. What agrees waits for a person and keeps the check incomplete."""
        self.page("data", [*HELP, "The office has 12 rooms."])
        self.every()
        state = lambda: {k: v for k, v in self.result("audit", self.config, code=None)["state"].items() if k in ("unlinked", "agreeing", "differing", "verdicts")}  # noqa: E731
        self.assertEqual(state(), {"unlinked": 1, "agreeing": 3, "differing": 1, "verdicts": {}})
        listed = lambda what: [x["text"] for x in self.result("statements", self.config, "--lacking", what)["statements"]]  # noqa: E731
        self.assertEqual((listed("evidence"), listed("agrees")), (["The office has 12 rooms."], [HELP[0], HELP[2], HELP[3]]))
        told = self.cli("statements", self.config, "--lacking", "agrees")
        self.assertIn("agrees with policy/retention.md:8  Invoices are kept for 7 years.", told)
        self.assertEqual((told.count("has the same words as"), told.count("waits for somebody who compares both sentences")), (1, 3))
        self.cli("baseline", "freeze", self.config, "--reason", "x", "--actor", "rana")
        blocked = {x["reason"]: x["count"] for x in self.result("baseline", "verify", self.config, code=None)["blockers"]}
        self.assertEqual((blocked["statements without evidence"], blocked["statements that agree with a document that decides, not confirmed"]), (1, 3))
        self.dismiss(self.every()[HELP[2]]["comparison"])
        self.assertEqual(state(), {"unlinked": 2, "agreeing": 2, "differing": 1, "verdicts": {}}, "a person said that it is about something else")
        self.agree()
        self.assertEqual(state(), {"unlinked": 2, "agreeing": 0, "differing": 1, "verdicts": {"supported": 2}})
        self.page("data", ["We keep invoices for 9 years.", "The office has 12 rooms."])
        self.assertEqual([state()[k] for k in ("unlinked", "agreeing", "differing")], [1, 0, 0])

    def test_an_agreement_that_nobody_confirmed_keeps_every_place_from_saying_complete(self):
        """Command, page and report ask the same function, and it counts the agreements that wait for a person."""
        self.page("data", [HELP[0]])
        self.policy("retention", [POLICY[0]])
        self.compared()

        def said() -> list[object]:
            audit, status = self.run_json("audit", self.config, code=None), self.run_json("status", self.config, code=None)
            return [audit["result"]["state"]["agreeing"], audit["completeness"], status["result"]["reach"], status["result"]["complete"], status["completeness"], self.result("report", self.config, code=None)["report"]["complete"]]
        self.assertEqual(said(), [1, "partial", "partial", False, "partial", False])
        self.agree()
        self.assertEqual(said(), [0, "complete", "complete", True, "complete", True])

    def test_one_answer_for_many_leaves_out_what_another_document_contradicts(self):
        """With two rules a statement can agree with one document that decides and differ from another one."""
        self.write("contract/a.md", "---\neffective_from: 2027-01-01\n---\n# Contract\n\nInvoices are kept for 10 years.\n")
        self.page("data", [POLICY[0], *HELP[1:3], POLICY[3]])
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("contract", role="obligation", extra='approval = "approved"'), source_toml("help"),
                       rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True) + rule_toml("contract", "obligation", "all", ["contract"], ["help"], True))
        self.compared()
        self.result("audit", self.config, code=None)
        listed = [x["agrees_with"]["comparison"] for x in self.result("statements", self.config, "--lacking", "agrees")["statements"]]
        told = self.cli("review", "accept", self.config, "--relation", "same", "--reason", "the same", "--actor", "rana")
        self.assertIn("another document that decides says something else: 1", told)
        with Store.open(load_project(self.config).state, readonly=True) as store:
            self.assertEqual({c.id for c in store.heads("comparison") if c.status == "accepted"}, set(listed))
            rows = list(store.heads("comparison"))
            for order in (rows, rows[::-1]):  # One difference counts more than any agreement, whichever is stored first.
                with patch.object(store, "heads", lambda kind, order=order, **_: iter(order)):
                    self.assertEqual({store.get(store.get(k).claim).text: v.relation for k, v in comparing.beside(store).items()}[POLICY[0]], "conflict")
        self.assertEqual(len(listed), 2)

    def test_a_contradiction_comes_before_what_is_only_unclear(self):
        """By place alone it would be the last one."""
        self.write("help/access.md", "# Access\n\nCustomers can export their data at any time if they pay for it.\n")
        self.write("help/zone.md", "# Zone\n\nChat messages are deleted after 90 days.\n")
        self.page("data", HELP[:1])
        self.cli("compare", self.config, code=None)
        self.cli("audit", self.config, code=None)
        found = [(x["comparison"]["relation"], x["statement"]["place"].partition(":")[0]) for x in self.result("next", self.config, "--limit", "10", code=None)["items"]]
        self.assertEqual(found[0], ("conflict", "help/zone.md"))
        self.assertIn("help/access.md", {place for _, place in found[1:]})
        urgency = [comparing.WORK.index(kind) for kind, _ in found]
        self.assertEqual(urgency, sorted(urgency))

    def test_accepted_pairs_are_decided_by_rule(self):
        found = self.every()
        self.accept(*(x["comparison"] for x in found.values()))
        report = self.watch()
        self.assertEqual(self.verdicts(), {HELP[0]: "supported", HELP[1]: "contradicted", HELP[2]: "supported", HELP[3]: "supported"})
        wrong = next(x for x in report["direct"] if x["after"] == "contradicted")
        self.assertIn("policy/retention.md:10: “Chat messages are deleted after 30 days” differs in value: 90 days instead of 30 days", wrong["reason"])
        self.assertEqual(report["standing"]["findings"], {"open": 1})
        self.assertEqual(self.watch()["direct"], [])
        self.assertEqual(self.problems(), [])

    def test_a_policy_that_later_holds_for_some_plans_only(self):
        self.accept(self.every()[HELP[0]]["comparison"])
        self.watch()
        self.assertEqual(self.verdicts(), {HELP[0]: "supported"})
        for line, verdict in (("Invoices are kept for 7 years on paid plans.", "insufficient"), ("Invoices are kept for 7 years.", "supported"), ("Invoices of version 3 are kept for 7 years.", "insufficient")):
            self.policy("retention", [line, *POLICY[1:]])
            self.watch()
            self.assertEqual(self.verdicts(), {HELP[0]: verdict}, line)
        with Store.open(load_project(self.config).state) as store:
            self.assertIn("differs in version: not stated instead of version 3", next(iter(store.heads("decision"))).reason)

    def test_a_declared_plan_is_compared_as_a_scope(self):
        """Page and policy hold for the same plan, and only the policy says so in its sentence."""
        term = '[[terms]]\nid = "plan.basic"\nnames = { en = ["Basic plan"] }\nscope = { plan = "basic" }\n'
        self.write("help/data.md", "---\nplan: basic\n---\n# Your data\n\n" + HELP[0] + "\n")
        self.policy("retention", ["Invoices are kept for 7 years."])
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("help"), rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True) + "\n" + term)
        self.accept(self.every()[HELP[0]]["comparison"])
        self.policy("retention", ["Invoices on the Basic plan are kept for 7 years."])
        self.watch()
        self.assertEqual(self.verdicts(), {HELP[0]: "supported"})

    def test_the_version_of_a_source_counts_for_its_pages(self):
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"\nscope = { version = "*" }'), source_toml("help", extra='scope = { version = "3" }'), rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True))
        self.accept(self.every()[HELP[0]]["comparison"])
        for number, verdict in ((3, "supported"), (4, "insufficient")):
            self.policy("retention", [f"Invoices of version {number} are kept for 7 years."])
            self.watch()
            self.assertEqual(self.verdicts(), {HELP[0]: verdict}, number)

    def test_one_answer_for_all_is_only_for_equal_words(self):
        """An agreement in other words is confirmed by its ID, because a wrong one would hide a mistake for good."""
        found = self.every()
        for kinds in (("agrees",), ("same", "agrees")):
            told = self.failure("review", "accept", self.config, *(a for k in kinds for a in ("--relation", k)), "--reason", "read them all", "--actor", "rana")
            self.assertIn("confirmed by their IDs", told)
        self.cli("review", "accept", self.config, "--relation", "same", "--reason", "read them all", "--actor", "rana")
        self.watch()
        self.assertEqual(sorted(self.verdicts()), [HELP[2]])
        self.accept(found[HELP[0]]["comparison"], found[HELP[3]]["comparison"])
        self.watch()
        self.assertEqual(sorted(self.verdicts()), sorted((HELP[0], HELP[2], HELP[3])))

    def test_the_agreements_that_wait_are_named_with_the_work(self):
        self.every()
        told = self.cli("audit", self.config, code=None)
        self.assertIn("kazproof statements --lacking agrees shows both sentences", told)
        self.assertNotIn("--relation agrees", told)
        self.assertIn("Waiting for somebody who compares both sentences: 3 statements that agree with a document that decides", self.cli("next", self.config, code=None))

    def test_an_answered_comparison_waits_no_longer(self):
        found = self.every()
        self.cli("audit", self.config, code=None)
        waits = lambda: self.result("next", self.config, "--kind", "comparison", code=None)["waiting"]  # noqa: E731
        before = waits()
        self.dismiss(found[HELP[1]]["comparison"])
        self.assertEqual(waits(), before - 1)

    def test_dismissed_pairs_stay_quiet_until_a_statement_changes(self):
        self.dismiss(self.every()[HELP[1]]["comparison"])
        self.assertEqual(self.compared(), {})
        self.page("data", ["Something else is said first here.", *HELP])
        self.assertEqual(self.compared(), {})  # Only its line changed.
        self.page("data", [HELP[0], "Chat messages are deleted after 60 days.", *HELP[2:]])
        again = self.compared()["Chat messages are deleted after 60 days."]
        self.assertEqual((again["status"], again["reason"]), ("open", "rana dismissed an earlier version: another product"))

    def test_invalid_answers(self):
        found = self.every()
        ident = found[HELP[1]]["comparison"]
        self.assertIn("reason", self.failure("review", "dismiss", self.config, ident, "--reason", " ", "--actor", "rana"))
        self.assertIn("name comparisons", self.failure("review", "accept", self.config, "--reason", "x", "--actor", "rana"))
        self.assertIn("name comparisons", self.failure("review", "accept", self.config, ident, "--relation", "same", "--reason", "x", "--actor", "rana"))
        self.assertIn("is no comparison", self.failure("review", "accept", self.config, found[HELP[1]]["other"]["claim"], "--reason", "x", "--actor", "rana"))
        self.page("data", HELP[:1])
        gone = self.compared()
        self.assertEqual(sorted(x["relation"] for x in gone.values()), [])
        self.assertIn("no longer exists", self.failure("review", "accept", self.config, ident, "--reason", "x", "--actor", "rana"))

    def failure(self, *args) -> str:
        self.cli(*args, code=2)
        return self.stderr

    def test_a_missing_statement_can_only_be_dismissed(self):
        self.page("data", HELP[:3])
        ident = self.compared()[POLICY[3]]["comparison"]
        self.cli("audit", self.config, code=None)
        shown = self.cli("next", self.config, "--kind", "comparison", "--limit", "9", code=None).partition(ident)[2]
        self.assertIn(f"  {POLICY[3]}\n    missing  not on help/data.md\n", shown)
        self.assertEqual((shown.count(POLICY[3]), shown.count("review accept"), shown.count("review dismiss")), (1, 0, 1))
        self.assertIn("no pair", self.failure("review", "accept", self.config, ident, "--reason", "x", "--actor", "rana"))
        self.dismiss(ident)
        self.assertEqual(list(self.compared()), [HELP[1]])

    def test_an_acceptance_can_be_taken_back(self):
        ident = self.every()[HELP[1]]["comparison"]
        self.accept(ident)
        self.watch()
        self.dismiss(ident)
        self.watch()
        self.assertEqual(self.verdicts(), {HELP[1]: "insufficient"})


class NearestTests(ComparingCase):
    """What found no rule is not buried, and what was set aside is told."""

    def listed(self) -> list[dict]:
        self.cli("compare", self.config, code=None)
        self.cli("audit", self.config, code=None)
        return self.result("statements", self.config, "--lacking", "evidence")["statements"]

    def test_the_nearest_rule_stands_beside_a_statement_without_one(self):
        self.page("data", ["Blue is a calm colour for a room.", "Whoever leaves us gets the invoices of the last 9 years.", "The office has a small garden."])
        found = self.listed()
        self.assertEqual(found[0]["text"], "Whoever leaves us gets the invoices of the last 9 years.", "a value comes before a greeting")
        near = found[0]["closest"]
        self.assertEqual((near["path"], near["text"]), ("retention.md", POLICY[0]))
        self.assertGreaterEqual(float(near["score"]["decimal"]), 0.25)
        self.assertTrue(all("closest" not in x for x in found[1:]))
        self.assertEqual(self.result("status", self.config, code=None)["standing"]["stated"], 1)
        self.assertIn("could not tell whether both speak of the same thing", self.cli("statements", self.config, "--lacking", "evidence"))
        self.assertEqual(self.result("audit", self.config, code=None)["state"]["findings"], {}, "it is no finding")

    def test_an_arabic_statement_meets_a_rule_by_value_and_known_words(self):
        self.write("help/ar.md", "# بياناتك\n\nأهلًا بكم في صفحتنا.\n\nتبقى الدردشات القديمة عندنا 30 يومًا.\n")
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("help", extra='locales = { ar = ["ar.md"] }'),
                       rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True))
        found = {x["text"]: x.get("closest", {}).get("text") for x in self.listed()}
        self.assertEqual(found.get("تبقى الدردشات القديمة عندنا 30 يومًا."), POLICY[1])

    def test_pages_that_were_set_aside_are_named(self):
        self.write("policy/old.md", "---\nstatus: archived\n---\n# Old rules\n\nInvoices are kept for 5 years.\n")
        self.write("help/draft.md", "---\ndraft: true\n---\n# Plans\n\nInvoices are kept for 3 years.\n")
        told = self.cli("compare", self.config, code=None)
        self.assertIn("Set aside, and compared with nothing: 2 pages", told)
        found = self.result("compare", self.config, code=None)["aside"]
        self.assertEqual([(x["source"], x["path"], x["state"], x["governs"]) for x in found], [("policy", "old.md", "archived", True), ("help", "draft.md", "draft", False)])
        self.assertEqual(self.result("status", self.config, code=None)["aside"], found)
        self.assertEqual(self.compared()[HELP[1]]["governing"]["path"], "retention.md")

    def test_nothing_is_set_aside_without_a_reason(self):
        self.assertEqual(self.result("compare", self.config, code=None)["aside"], [])


class OwnSentenceTests(ComparingCase):
    def test_the_sentences_of_the_program_are_never_compared(self):
        """An audit stores one statement about each whole page and its version, such as `a.md says the same in Arabic as b.md`. Nobody wrote them."""
        for tag, lines in (("en", HELP), ("ar", ["نحتفظ بالفواتير لمدة 7 سنوات.", "تُحذف رسائل الدردشة بعد 90 يومًا."])):
            for n in range(3):
                self.write(f"help/{tag}/page-{n}.md", f"# {n}\n\n" + "\n\n".join(lines) + "\n")
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("help", extra='locales = { ar = ["ar/**"] }'),
                       rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True) + '\n[[translations]]\nid = "help"\nsource = "help"\npages = [{ from = "en/{page}.md", to = "{lang}/{page}.md" }]\n')
        self.every()
        self.cli("audit", self.config, code=None)
        self.every()
        with Store.open(load_project(self.config).state, readonly=True) as store:
            own = {o.id for o in store.heads("occurrence") if o.method in ("site", "translation")}
            self.assertTrue(own, "the audit stored statements about whole pages")
            sides = {i for c in store.heads("comparison") for i in (c.governing, c.other, c.also) if i}
            self.assertEqual(sides & own, set())
            last = comparing.compared(store).stats
            self.assertEqual({i for ids in last["unmatched"].values() for i in ids} & own, set())


class ChangeTests(ComparingCase):
    def setUp(self):
        super().setUp()
        self.accept(*(x["comparison"] for x in self.every().values()))
        self.watch()

    def test_an_edit_of_the_policy_reaches_the_page(self):
        self.policy("retention", [POLICY[0].replace("7", "10"), POLICY[1].replace("30", "90"), *POLICY[2:]])
        before = self.verdicts()
        preview = self.result("impact", self.config, code=None)
        self.assertEqual(self.verdicts(), before)
        report = self.watch()
        self.assertEqual({x["text"]: (x["before"], x["after"]) for x in report["direct"]},
                         {HELP[0]: ("supported", "contradicted"), HELP[1]: ("contradicted", "supported")})
        self.assertEqual([(x["text"], x["after"]) for x in preview["direct"]], [(x["text"], x["after"]) for x in report["direct"]])
        self.assertEqual(report["standing"]["findings"], {"open": 1, "awaiting_verification": 1})  # Nothing closes by itself.

    def test_new_words_on_the_page_keep_the_pair(self):
        self.page("data", ["We store all invoices for 7 years.", *HELP[1:]])
        self.watch()
        self.assertEqual(self.verdicts()["We store all invoices for 7 years."], "supported")

    def test_removing_the_governing_sentence_leaves_the_page_unproven(self):
        self.policy("retention", POLICY[1:])
        report = self.watch()
        self.assertEqual([(x["text"], x["after"]) for x in report["direct"]], [(HELP[0], "insufficient")])
        self.assertIn("the statement was removed", report["direct"][0]["reason"])

    def test_a_draft_policy_governs_nothing(self):
        self.write("policy/retention.md", (self.base / "policy/retention.md").read_text(encoding="utf-8").replace("version: 1", "version: 1\nstatus: draft"))
        self.watch()
        self.assertEqual(set(self.verdicts().values()), {"insufficient"})

    def test_a_confirmed_pair_without_a_value_asks_again_after_an_edit(self):
        self.policy("retention", [*POLICY[:3], "Backups must be stored on two continents."])
        self.watch()
        self.assertEqual(self.verdicts()[HELP[3]], "insufficient")

    def test_the_next_edition_keeps_what_it_repeats(self):
        """Only the changed sentence needs a person, and only from its date on."""
        self.policy("retention-2", [POLICY[0].replace("7", "10"), *POLICY[1:]], since="2027-09-01", number=2)
        report = self.watch()
        self.assertEqual((report["direct"], report["standing"]["findings"]), ([], {"open": 1}))
        self.assertEqual([(x["relation"], x["other"]["text"], x["since"]) for x in report["comparisons"]], [("upcoming", HELP[0], "2027-09-01T00:00:00Z")])
        self.accept(report["comparisons"][0]["comparison"])
        self.watch("--as-of", "2027-08-31T23:59:59Z")
        self.assertEqual(self.verdicts()[HELP[0]], "supported")
        self.watch("--as-of", "2027-09-01T00:00:00Z")
        self.watch("--as-of", "2027-09-01T00:00:00Z")
        self.assertEqual(self.verdicts(), {HELP[0]: "contradicted", HELP[1]: "contradicted", HELP[2]: "supported", HELP[3]: "supported"})
        self.assertEqual(self.problems(), [])

    def test_a_baseline_with_comparisons_can_be_verified(self):
        self.page("data", [HELP[0], "Chat messages are deleted after 30 days.", *HELP[2:]])
        self.watch()
        self.cli("baseline", "freeze", self.config)
        self.assertTrue(self.result("baseline", "verify", self.config)["verified"])
        self.policy("retention", [POLICY[0].replace("7", "10"), *POLICY[1:]])
        self.watch()
        self.assertTrue(self.result("baseline", "verify", self.config)["verified"])


class GroupTests(ComparingCase):
    """A general rule with a rule for a narrower group in the same section."""

    RULES = ["Customers can return a product within 30 days.", "Business customers can return a product within 14 days."]

    def disagree(self, *lines: str) -> int:
        self.policy("returns", [*lines])
        return len([x for x in self.result("compare", self.config, "--relation", "disagreement", code=None)["comparisons"]])

    def test_only_two_rules_for_the_same_group_disagree(self):
        self.assertEqual(self.disagree(*self.RULES), 0)
        self.assertEqual(self.disagree(self.RULES[0], self.RULES[1].replace("Business customers", "Clients")), 1)
        self.assertEqual(self.disagree("This policy is for companies.", *self.RULES), 1)
        self.assertEqual(self.disagree(*self.RULES), 0)

    def test_a_page_is_still_held_against_the_rule_for_its_group(self):
        self.policy("returns", self.RULES)
        self.page("data", [self.RULES[0], self.RULES[1].replace("14", "30")])
        self.assertEqual({k: x["relation"] for k, x in self.every().items() if "return" in k}, {self.RULES[0]: "same", self.RULES[1].replace("14", "30"): "conflict"})


class RecordedTests(ComparingCase):
    """Statements that a person recorded stay on record after their page says something else. Nothing can disagree with them then."""

    def setUp(self):
        super().setUp()
        self.write("claims.toml", f'schema = 1\n[[claims]]\nid = "chat"\ntext = "{HELP[1]}"\nquestion = "obligation"\n[[claims.occurrences]]\nsource = "help"\npath = "data.md"\n')
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.assertEqual(self.every()[HELP[1]]["relation"], "conflict")

    def now(self, *lines: str) -> set[tuple[str, str]]:
        self.page("data", [HELP[0], *lines, *HELP[2:]])
        return {(x["relation"], text) for text, x in self.every().items() if "hat" in text or x["relation"] == "disagreement"}

    def test_a_corrected_sentence_does_not_disagree_with_its_old_words(self):
        said = "Chat messages are deleted after 30 days."
        self.assertEqual(self.now(said), {("same", said)})
        self.assertEqual(self.now(HELP[1]), {("conflict", HELP[1])})  # The old words are there again.

    def test_a_sentence_that_was_removed_is_compared_no_more(self):
        self.assertEqual({x for x, _ in self.now()}, {"missing"})

    def test_a_sentence_that_comes_back_is_compared_again(self):
        """Nothing else changes then, and the record of the person never did."""
        waiting = lambda: self.cli("review", "list", self.config, code=None)  # noqa: E731
        for lines, wanted in (([HELP[0], *HELP[2:]], False), (HELP, True), ([HELP[0], *HELP[2:]], False), (HELP, True)):
            self.page("data", lines)
            self.cli("watch", self.config, code=None)
            with self.subTest(wanted):
                self.assertEqual(f"conflict  {POLICY[1]}" in waiting(), wanted)

    def test_a_recorded_sentence_whose_page_is_gone(self):
        """A person decides what becomes of it, but nothing disagrees with it any more."""
        waiting = lambda: [x for x in self.result("compare", self.config, code=None)["comparisons"] if (x["governing"] or {}).get("text") == POLICY[1]]  # noqa: E731
        self.assertTrue(waiting())
        (self.base / "help/data.md").unlink()
        self.write("help/other.md", "# Other\n\nThe shop opens at 9 in the morning.\n")
        self.cli("watch", self.config, code=None)
        self.assertEqual([x["relation"] for x in waiting() if x["other"]], [])

    def test_a_recorded_sentence_whose_capture_nobody_has(self):
        """An imported list names no capture. If the sentence was not found, its words are no part of the page either."""
        def conflicts() -> list[str]:
            return [x["other"]["path"] for x in self.result("compare", self.config, "--relation", "conflict", code=None)["comparisons"]]
        self.page("data", [HELP[0], *HELP[2:]])
        self.cli("compare", self.config, code=None)
        self.assertEqual(conflicts(), [])
        with Store.open(load_project(self.config).state, readonly=False) as store:
            known = next(x for x in store.heads("occurrence") if x.method != extracting.METHOD)
            for status, wanted in (("resolved", ["old.md"]), ("missing", [])):
                with store.change("import", actor="rana", reason="An earlier audit") as change:
                    known = replace(known, rev=known.rev + 1, snapshot=None, status=status, path="old.md", locator=replace(known.locator, path="old.md"))
                    change.put(known)
                with self.subTest(status):
                    self.assertEqual({x.path for x in comparing.Collection(store, load_project(self.config), Glossary(())).of(["help"]) if x.text == HELP[1]}, set(wanted))

    def test_a_sentence_that_only_moved_is_still_compared(self):
        self.assertEqual(self.now("News come first.", HELP[1]), {("conflict", HELP[1])})


class CoverageTests(ComparingCase):
    def test_an_arabic_page_is_compared_with_an_english_policy(self):
        self.write("help/ar/data.md", "# بياناتك\n\nتُحذف رسائل الدردشة بعد 30 يومًا.\n\nنحتفظ بالفواتير لمدة 5 سنوات.\n")
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("help", extra='locales = { ar = ["ar/**"] }'),
                       rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True))
        found = {k: v["relation"] for k, v in self.every().items() if v["other"] and v["other"]["language"] == "ar"}
        self.assertEqual(sorted(found.values()), ["agrees", "conflict"], found)

    def test_words_of_the_project_connect_two_languages(self):
        """Nobody knows every noun. The answer says how many sentences found nothing in the other language, and what helps."""
        self.policy("retention", ["Lanterns burn for 30 days.", *POLICY])
        self.page("data", ["Lanterns burn for 30 days.", *HELP])
        self.write("help/ar/data.md", "# الفوانيس\n\nتشتعل الفوانيس لمدة 10 أيام.\n")
        rules = rule_toml("policy", "obligation", "all", ["policy"], ["help"], True)
        help_, policy = source_toml("help", extra='locales = { ar = ["ar/**"] }'), source_toml("policy", role="obligation", extra='approval = "approved"')
        hint = "1 of them in ar. Between languages, only words connect that KazProof knows or that [[terms]] lists"
        self.configure(policy, help_, rules=rules)
        for _ in range(2):  # The second one repeats what the first one kept.
            self.assertIn(hint, self.cli("compare", self.config, code=None))
        found = self.result("compare", self.config, code=None)
        self.assertEqual((found["foreign"], found["totals"]["policy"]["unmatched"]), ({"policy": {"ar": 1}}, 1))
        with Store.open(load_project(self.config).state, readonly=False) as store:  # A version before kept no such number.
            last = comparing.compared(store)
            run = store.start_run("compare", "b" * 64, owner="rana")
            run.finish("completed", {k: v for k, v in last.stats.items() if k != "foreign"})
        self.assertNotIn(hint, self.cli("compare", self.config, code=None))
        self.configure(policy, help_, rules=rules + '\n[[terms]]\nid = "lantern"\nnames = { en = ["lantern", "lanterns"], ar = ["فانوس", "فوانيس"] }\n')
        self.assertNotIn("[[terms]]", self.cli("compare", self.config, code=None))
        found = self.result("compare", self.config, code=None)
        self.assertEqual(([x["relation"] for x in found["comparisons"] if x["other"]["path"] == "ar/data.md"], found["foreign"]), (["unclear"], {}))  # Nobody listed the verb

    def test_which_statements_count_as_without_words(self):
        """Only those that a rule covers, for this rule alone, and none if the document that should govern is no authority."""
        self.write("help/ar/data.md", "# الفوانيس\n\nتشتعل الفوانيس لمدة 10 أيام.\n")
        help_, policy = source_toml("help", extra='locales = { ar = ["ar/**"] }'), source_toml("policy", role="obligation", extra='approval = "approved"')
        every, narrow = rule_toml("every", "obligation", "all", ["policy"], ["help"], True), rule_toml("narrow", "obligation", "billing", ["policy"], ["help"], True)
        self.configure(policy, help_, rules=every + narrow)
        self.assertEqual(self.result("compare", self.config, code=None)["foreign"], {"every": {"ar": 1}})
        self.assertEqual([self.result("compare", self.config, "--rule", x, code=None)["foreign"] for x in ("every", "narrow")], [{"every": {"ar": 1}}, {}])
        self.configure(policy.replace('"approved"', '"draft"'), help_, rules=every)
        found = self.result("compare", self.config, code=None)
        self.assertEqual((found["totals"]["every"]["unmatched"] > 0, found["foreign"]), (True, {}))

    def test_a_policy_in_both_languages_needs_no_words(self):
        """The Arabic page has no counterpart because nothing governs its subject, not because of its language."""
        self.write("policy/ar/more.md", "# سياسة\n\nيجب تشفير النسخ الاحتياطية.\n")
        self.write("help/ar/data.md", "# الفوانيس\n\nتشتعل الفوانيس لمدة 10 أيام.\n")
        both = 'locales = { ar = ["ar/**"] }'
        self.configure(source_toml("policy", role="obligation", extra=f'approval = "approved"\n{both}'), source_toml("help", extra=both), rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True))
        found = self.result("compare", self.config, code=None)
        self.assertIn("تشتعل الفوانيس لمدة 10 أيام.", [x["text"] for x in found["unmatched"]["policy"]])
        self.assertEqual(found["foreign"], {})

    def test_a_sentence_that_only_shares_words_counts_as_one_without_a_rule(self):
        self.page("data", [*HELP, "Customers can export their invoices as a table at the counter."])
        found = self.result("compare", self.config, code=None)
        self.assertEqual([x["text"] for x in found["unmatched"]["policy"]], ["Customers can export their invoices as a table at the counter."])
        counts = found["totals"]["policy"]
        self.assertEqual((counts["unmatched"], counts.get("similar")), (1, None))
        self.assertEqual(sum(v for k, v in counts.items() if k not in ("uncovered", "missing")), 5)  # Every sentence of the page counts once.

    def test_an_unapproved_policy_is_reported_and_not_used(self):
        self.configure(source_toml("policy", role="obligation"), source_toml("help"), rules=rule_toml("policy", "obligation", "all", ["policy"], ["help"], True))
        report = self.run_json("compare", self.config, code=3)
        self.assertEqual((report["result"]["comparisons"], [d["reason"] for d in report["diagnostics"]]), ([], ["not_approved"]))

    def test_a_rule_can_cover_a_part(self):
        self.write("policy/other.md", "# Prices\n\nThe Pro plan costs $29 per month.\n")
        self.page("prices", ["The Pro plan costs $39 per month."])
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("help"),
                       rules=rule_toml("prices", "obligation", "prices", ["policy"], ["help"], True))
        self.assertEqual(list(self.compared()), ["The Pro plan costs $39 per month."])  # The conflict about messages is outside of the rule.

    def test_code_is_no_governing_document(self):
        self.write("code/settings.json", '{"days": 30}\n')
        self.configure(source_toml("code", role="behavior"), source_toml("help"), rules=rule_toml("defaults", "behavior", "all", ["code"], ["help"]))
        report = self.result("compare", self.config, code=None)
        self.assertEqual((report["totals"], report["uncovered"]), ({}, {}))  # The pages are only compared with each other.
        self.assertIn("No document governs these pages", self.cli("compare", self.config, code=None))
        self.configure(source_toml("code", role="behavior"))
        self.cli("compare", self.config, code=2)
        self.assertIn("nothing to compare", self.stderr)

    def test_two_files_are_still_compared_by_line(self):
        self.write("a.txt", "one 1\n")
        self.write("b.txt", "one 2\n")
        self.assertIn("1", self.cli("compare", self.base / "a.txt", self.base / "b.txt"))
        self.cli("compare", self.base / "a.txt", self.base / "b.txt", "--rule", "x", code=2)

    def test_an_unchanged_state_is_not_compared_again(self):
        self.every()
        with Store.open(load_project(self.config).state) as store:
            runs = [x for x in store.runs() if x.operation == "compare"]
        self.every()
        self.watch()
        with Store.open(load_project(self.config).state) as store:
            self.assertEqual([x for x in store.runs() if x.operation == "compare"], runs)

    def test_edits_give_the_same_comparisons_as_a_fresh_workspace(self):
        chance = random.Random(11)
        subjects = ["Invoices", "Chat messages", "Exports", "Backups", "Access logs"]
        for seed in range(4):
            lines = {name: [f"{s} are kept for {chance.choice((7, 30, 90))} days." for s in subjects] for name in ("policy", "help")}
            for _ in range(4):
                side = chance.choice(("policy", "help"))
                body = lines[side]
                if chance.random() < 0.3 and len(body) > 2:
                    body.pop(chance.randrange(len(body)))
                else:
                    body[chance.randrange(len(body))] = f"{chance.choice(subjects)} are kept for {chance.choice((7, 30, 90))} days."
                body[:] = list(dict.fromkeys(body))
                self.policy("retention", lines["policy"])
                self.page("data", lines["help"])
                self.every()
            fresh = self.write(f"fresh-{seed}.toml", self.config.read_text(encoding="utf-8").replace("schema = 1", f'schema = 1\nstate = "fresh-{seed}"'))
            self.cli("init", fresh)
            pairs = lambda config: sorted((x["relation"], (x["governing"] or {}).get("line", 0), (x["other"] or {}).get("line", 0), str(x["differences"]))  # noqa: E731
                                          for x in self.result("compare", config, *(a for k in ("conflict", "disagreement", "unclear", "missing", "agrees", "same") for a in ("--relation", k)),
                                                               code=None)["comparisons"])
            self.assertEqual(pairs(self.config), pairs(fresh), seed)
            shutil.rmtree(self.base / f"fresh-{seed}")
        self.assertEqual(self.problems(), [])


if __name__ == "__main__":
    unittest.main()
