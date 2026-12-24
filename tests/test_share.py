"""What others get to see: only what a permission names, in every format, and no sign of the rest."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, fields, replace
from datetime import datetime, timedelta, timezone
from itertools import combinations
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app.reporting import FORMATS, WRITERS
from kazproof.domain.errors import IntegrityError, InvalidInput, NotPermitted
from kazproof.permissions import DETAILS, Permissions, Sharing
from kazproof.report import view
from kazproof.report.select import select
from kazproof.report.share import LONG, only, share
from support import invented, papers, typeface
import test_report

LATER = datetime(2100, 1, 1, tzinfo=timezone.utc)
SOURCES = ("product", "product-1", "policy", "guide", "guide-1", "site")


def rule(sources: Iterable[str], show: Iterable[str] = (), audience: str = "public") -> Sharing:
    return Sharing(audience, "Help center", tuple(sources), LATER, tuple(show))


def everything(report: view.Report, formats: Iterable[str] = FORMATS) -> str:
    with tempfile.TemporaryDirectory() as folder:
        given = typeface.save(Path(folder))
        return "\n".join(papers.everything(name, x if isinstance(x, bytes) else x.encode("utf-8")) for form in formats for name, x in WRITERS[form](report, ("en", "ar"), given).items())


class DetailTests(unittest.TestCase):
    """Every kind of detail has words of its own. They are there with the permission and nowhere without it."""

    report = invented.report(72, sources=3)
    names = tuple(s.name for s in report.sources)
    WORDS = {
        "explanations": ("detail", "told", "why", "limit"), "evidence": ("excerpt",), "remarks": ("impact", "fix", "title", "cause", "mechanism", "remedy"), "people": ("actor", "person"), "revisions": ("revision",),
        "scopes": (), "owners": (), "ids": (), "open": ("why",), "settled": (), "conclusions": (),
    }

    def seen(self, text: str) -> set[str]:
        return set(re.findall(r"(?<![a-z])([a-z]+)\d+q", text))

    def test_every_detail_is_left_out_on_its_own(self):
        full = self.seen(everything(share(self.report, rule(self.names, DETAILS))))
        self.assertLessEqual({w for words in self.WORDS.values() for w in words} | {"because", "reason", "step", "limit", "value"}, full)
        self.assertEqual(set(self.WORDS), set(DETAILS))
        for detail in DETAILS:
            with self.subTest(detail=detail):
                # The texts of an earlier audit are remarks, whatever field they stand in.
                report = self.report if detail != "explanations" else replace(self.report, findings=tuple(replace(f, origin=None) for f in self.report.findings))
                left = share(report, rule(self.names, [d for d in DETAILS if d != detail]))
                self.assertEqual(left.shared.hidden, (detail,))
                self.assertEqual(self.seen(everything(left)) & set(self.WORDS[detail]), set())
                self.assertEqual(view.read(view.dumps(left)), left)

    def test_every_detail_is_shown_on_its_own(self):
        for detail in DETAILS:
            with self.subTest(detail=detail):
                wanted = {detail, "open", "evidence"} if detail == "explanations" else {detail}
                shown = share(self.report, rule(self.names, wanted))
                self.assertLessEqual(set(self.WORDS[detail]), self.seen(everything(shown)) | ({"why"} if detail == "open" else set()))
        self.assertEqual(self.seen(view.dumps(share(self.report, rule(self.names)))) - {"said", "written", "shown", "page", "value"}, set())

    def test_fields_without_words_of_their_own(self):
        bare, full = share(self.report, rule(self.names)), share(self.report, rule(self.names, DETAILS))
        self.assertEqual(({f.owner for f in bare.findings}, {s.owner for s in bare.sources}), ({"unassigned"}, {None}))
        self.assertGreater(len({f.owner for f in full.findings}), 3)
        self.assertEqual((bare.open, [f for f in bare.findings if not f.outstanding], bare.causes, bare.proofs), ((), [], (), ()))
        self.assertEqual((len(full.open), len(full.findings), len(full.causes), len(full.proofs)), (len(self.report.open), len(self.report.findings), len(self.report.causes), len(self.report.proofs)))
        self.assertTrue(all(not p.scope.dims and p.edition is None for p in bare.places) and all(not s.scope.dims and not s.scope.effective_from for s in bare.sources))
        self.assertTrue(any(p.scope.dims for p in full.places) and any(s.scope.dims for s in full.sources))
        self.assertTrue(all((s.revision, s.snapshot, s.captured_at, s.files, s.readers) == (None, None, None, 0, ()) for s in bare.sources))
        self.assertTrue(all((a.actor, a.decided_at, a.revision, a.history, a.policy, a.reason) == ("", None, 1, (), None, "") for a in bare.answers))
        self.assertTrue(all((f.history, f.supersedes, f.origin, f.revision, f.detail, f.reason) == ((), None, None, 1, "", "") for f in bare.findings))
        self.assertNotIn("a type of", view.dumps(bare))
        self.assertIn("a type of", view.dumps(full))

    def test_who_approved_a_state(self):
        """That an approval was taken back is for everybody. Who gave it and what they said is not."""
        said = "Dana Q. wants it"
        report = replace(self.report, baseline=view.State("baseline:9", "clean", "2026-12-01T00:00:00Z", "2026-12-01T00:00:00Z", view.Approval("2026-12-02T00:00:00Z", None, "revoked", "2026-12-03T00:00:00Z", "Dana Q.", said)))
        for show, by, reason in (((), "", ""), (("people",), "Dana Q.", ""), (("remarks",), "", ""), (("people", "remarks"), "Dana Q.", said)):
            with self.subTest(show=show):
                given = share(report, rule(self.names, show)).baseline.approval
                self.assertEqual((given.by, given.reason, given.standing, given.revoked_at), (by, reason, "revoked", "2026-12-03T00:00:00Z"), "a remark can name a person")
        plain = replace(report, baseline=replace(report.baseline, approval=replace(report.baseline.approval, reason="Too early")))
        self.assertEqual(share(plain, rule(self.names, ["remarks"])).baseline.approval.reason, "Too early")

    def test_records_get_new_names(self):
        ids = {x.id for table in (self.report.places, self.report.answers, self.report.findings, self.report.proofs) for x in table} | {"baseline:<b>1", "origin:1", "snapshot:0"}
        odd = replace(self.report, findings=tuple(replace(f, id=f"{f.id}-hush") for f in self.report.findings), causes=(), places=tuple(replace(p, claim=f"{p.claim}-hush") for p in self.report.places))
        odd = view.counted(replace(odd, findings=tuple(replace(f, cause=None) for f in odd.findings)))
        self.assertIn("-hush", view.dumps(share(odd, rule(self.names, ["ids"]))))
        self.assertNotIn("hush", everything(share(odd, rule(self.names, [d for d in DETAILS if d != "ids"]))))
        shared = share(self.report, rule(self.names, [d for d in DETAILS if d != "ids"]))
        self.assertEqual([f.id for f in shared.findings], [f"finding:{n}" for n in range(1, len(shared.findings) + 1)])
        self.assertEqual((shared.since.id, {f.origin for f in shared.findings}), ("baseline:1", {None}))
        kept = share(self.report, rule(self.names, DETAILS))
        self.assertLessEqual({x.id for table in (kept.places, kept.answers, kept.findings, kept.proofs) for x in table}, ids)

    def test_numbers_are_those_of_the_shared_rows(self):
        for sources in (self.names[:1], self.names[1:], self.names):
            for show in ((), ("conclusions",), ("conclusions", "settled", "open"), DETAILS):
                shared = share(self.report, rule(sources, show))
                self.assertEqual(shared.count("outstanding"), sum(f.outstanding for f in shared.findings))
                self.assertEqual({p.spot.source for p in shared.places} - set(sources), set())
                self.assertEqual({s.name for s in shared.sources}, set(sources))
                self.assertNotIn("left_out", {k for k, x in view.to_wire(shared).items() if x and k == "left_out"})

    def test_a_conclusion_comes_without_its_reason(self):
        """The invented answers all rest on the first source."""
        name = [self.names[1]]
        self.assertEqual(share(self.report, rule(name, [d for d in DETAILS if d != "conclusions"])).findings, ())
        shared = share(self.report, rule(name, DETAILS))
        self.assertGreater(len(shared.findings), 10)
        self.assertEqual(self.seen(view.dumps(shared)) & {"because", "detail", "impact", "reason", "fix", "title", "step", "cause", "why"}, set())
        self.assertEqual({r for a in shared.answers for r in a.rests_on}, set())

    def test_rows_that_rest_on_other_sources_stay_away(self):
        """The invented answers rest on the first source. Here each kind of row says so as well, and only the second one is shared."""
        first, second = self.names[:2]
        both = (first, second)
        asked = share(self.report, rule([second], DETAILS)).open
        self.assertTrue(asked and all(o.rests_on == () for o in asked), "the questions rest on the first source, whose name is not told")
        places = tuple(replace(p, copy_of=self.report.places[3].id, translation_of=self.report.places[1].id) if n == 4 else p for n, p in enumerate(self.report.places))  # 1 and 4 lie in the second source, 3 in the first
        crossed = view.verify(replace(self.report, places=places, answers=tuple(replace(a, policy="decision:policy-hush") for a in self.report.answers),
                                      proofs=tuple(replace(p, rests_on=both) if p.spot.source == second and n % 2 else p for n, p in enumerate(self.report.proofs))))
        shared = share(crossed, rule([second], DETAILS))
        self.assertEqual({(o.spot.source, o.place is None) for o in shared.open}, {(second, False)}, "an open question about more than the listed source")
        self.assertTrue(any(o.spot.source == second and o.place is None for o in crossed.open))
        self.assertEqual((shared.causes, [a.policy for a in shared.answers if a.policy], {f.cause for f in shared.findings}), ((), [], {None}))
        self.assertTrue(shared.proofs and all(p.rests_on == (second,) for p in shared.proofs))
        self.assertLess(len(shared.proofs), sum(p.spot.source == second and p.id in {e for a in crossed.answers for e in a.evidence} for p in crossed.proofs))
        copy = next(p for p in shared.places if p.id == places[4].id)
        self.assertEqual((copy.copy_of, copy.translation_of), (None, places[1].id))
        # Without conclusions nobody learns that there is an answer which is not shown.
        closed = share(crossed, rule([second], [d for d in DETAILS if d != "conclusions"]))
        self.assertEqual((closed.answers, closed.proofs, closed.findings), ((), (), ()))
        self.assertTrue(all(p.standing != "decided" or p.id in {o.place for o in closed.open} for p in closed.places))
        self.assertEqual(share(crossed, rule([second])).places, ())

    def test_evidence_only_with_an_answer_that_uses_it(self):
        shared = share(self.report, rule(self.names[:1], DETAILS))
        self.assertEqual({p.id for p in shared.proofs}, {e for a in shared.answers for e in a.evidence})
        self.assertLess(len(shared.proofs), sum(p.spot.source == self.names[0] for p in self.report.proofs))

    def test_a_field_that_nobody_decided_about(self):
        """A later version may add something to a row. Until somebody decides about it, nothing is exported at all."""
        @dataclass(frozen=True)
        class Later(view.Proof):
            internal: str = "the reviewer's notebook"

        proof = self.report.proofs[0]
        own = " ".join(f.name for f in fields(proof) if f.name != "excerpt")
        self.assertEqual(only(proof, own, excerpt="other"), replace(proof, excerpt="other"))
        with self.assertRaisesRegex(IntegrityError, r"nobody decided whether an audience may see Later\.internal"):
            only(Later(**{f.name: getattr(proof, f.name) for f in fields(proof)}), own, excerpt="other")

    def test_how_an_answer_was_found(self):
        methods = lambda *show: {a.method for a in share(self.report, rule(self.names, ("conclusions", *show))).answers}  # noqa: E731
        self.assertEqual((methods(), methods("explanations")), ({"[…]"}, {a.method for a in self.report.answers}))
        written = replace(self.report, findings=tuple(replace(f, person=True) for f in self.report.findings), open=tuple(replace(o, person=True) for o in self.report.open))
        for show, told in (((), False), (("remarks",), True)):
            shared = share(written, rule(self.names, ("conclusions", "open", *show)))
            self.assertEqual({x.person for x in (*shared.findings, *shared.open)}, {told}, "whether somebody wrote a remark that is not shown")

    def test_what_only_a_configuration_says(self):
        """The owner and the readers of a source, and the edition of a page."""
        full = replace(self.report, sources=tuple(replace(s, owner="team-blue", readers=("public",)) for s in self.report.sources), places=tuple(replace(p, edition="7.3") for p in self.report.places))
        found = lambda *show: (lambda r: ({s.owner for s in r.sources}, {s.readers for s in r.sources}, {p.edition for p in r.places}))(share(full, rule(self.names, ("conclusions", *show))))  # noqa: E731
        self.assertEqual([found(), found("owners"), found("scopes")], [({None}, {()}, {None}), ({"team-blue"}, {()}, {None}), ({None}, {()}, {"7.3"})])

    def test_advice_for_those_who_can_follow_it(self):
        advised = lambda *show: "kazproof watch" in WRITERS["markdown"](share(self.report, rule(self.names, ("conclusions", *show))), ("en",), ())["report.en.md"]  # noqa: E731
        self.assertEqual([advised(), advised("owners"), advised("explanations"), advised("owners", "explanations")], [False, False, False, True])

    def test_the_words_of_a_correction(self):
        """Somebody wrote them, and they tell what is still being worked on."""
        seen = lambda *show: {"before", "after"} & self.seen(everything(share(self.report, rule(self.names, ("conclusions", *show)))))  # noqa: E731
        self.assertEqual([seen("remarks"), seen("open"), seen(*(x for x in DETAILS if x != "remarks")), seen("remarks", "open")], [set(), set(), set(), {"before", "after"}])
        full = [c for c in self.report.causes if c.correction and c.correction.words]
        self.assertGreater(len(full), 2)
        some = share(self.report, rule(self.names[1:], DETAILS))  # Whoever may not know one of the sources gets no word about it.
        self.assertLess(sum(bool(c.correction and c.correction.words) for c in some.causes), len(full))

    def test_the_words_of_a_correction_name_nobody(self):
        """New words are a text like every other: a name, an ID or another source in them is not told."""
        cause = next(c for c in self.report.causes if c.correction and c.correction.words)
        person, hidden = cause.correction.editor, self.names[1]

        def words(text: str, sources: list[str], *without: str) -> list[str]:
            fix = replace(cause.correction, words=(replace(cause.correction.words[0], after=text),))
            changed = replace(self.report, causes=tuple(replace(c, correction=fix) if c is cause else c for c in self.report.causes))
            shown = share(changed, rule(sources, [x for x in DETAILS if x not in without]))
            return [x.after for c in shown.causes if c.correction for x in c.correction.words if x.after.startswith("Ask")]
        self.assertEqual((words(f"Ask {person}.", self.names), words(f"Ask {person}.", self.names, "people")), ([f"Ask {person}."], []))
        self.assertEqual(words("Ask finding:0123456789ab.", self.names), ["Ask finding:0123456789ab."])
        self.assertNotIn("finding:0123456789ab", " ".join(words("Ask finding:0123456789ab.", self.names, "ids")))
        others = [x for x in self.names if x != hidden]
        self.assertEqual((words("Ask.", others), words(f"Ask {hidden}/a.md.", others)), (["Ask."], []))

    def test_the_name_of_the_folder_stays_inside(self):
        self.assertNotIn("folder-inside", everything(share(replace(self.report, name="folder-inside"), rule(self.names, DETAILS))))

    def test_the_last_moment(self):
        given = Permissions("p", "d", (), (rule(["guide"]),))
        self.assertEqual(given.to_share("public", LATER - timedelta(seconds=1)).title, "Help center")
        with self.assertRaisesRegex(NotPermitted, "ended on 2099-12-31"):
            given.to_share("public", LATER)

    def test_a_part_of_a_shared_report(self):
        shared = share(self.report, rule(self.names[:2], ["owners"]))
        part = select(shared, {"owner": ["docs"]})
        self.assertEqual(part.shared, shared.shared)
        self.assertEqual(part.left_out, {"findings": len(shared.findings) - len(part.findings)})
        for wrong in (part, shared):
            with self.assertRaisesRegex(InvalidInput, "only a complete report"):
                share(wrong, rule(self.names[:2]))

    def test_nobody_learns_who_is_responsible_from_the_order(self):
        shared = share(self.report, rule(self.names, ["conclusions"]))
        owners = {f.title: f.owner for f in self.report.findings}
        first = {p.id: p for p in shared.places}
        order = [(view_severity(f), *min((first[p].spot.source, first[p].spot.path) for p in f.places)) for f in shared.findings]
        self.assertEqual(order, sorted(order))
        self.assertGreater(len(set(owners.values())), 3)


def view_severity(item: view.Finding) -> int:
    return ("Critical", "High", "Medium", "Low").index(item.severity)


class WordTests(unittest.TestCase):
    """A rule can repeat what somebody wrote, and its own words can name a file, a revision or a record."""

    def told(self, detail: str, show: Iterable[str], **about: object) -> str:
        report = invented.report(12, places=1, sources=2)
        item = next(f for f in report.findings if f.type == "contradiction" and f.outstanding)
        answers = tuple(replace(a, **about) if a.id in item.answers else a for a in report.answers)
        report = view.counted(replace(report, answers=answers, findings=tuple(replace(f, detail=detail) if f is item else f for f in report.findings)))
        shared = share(report, rule([report.sources[0].name], ["conclusions", *show]))
        texts = {p.text for p in report.places if p.id in item.places}
        places = {p.id: p.text for p in shared.places}
        return next(f for f in shared.findings if places[f.places[0]] in texts).detail

    def test_words_of_people(self):
        remark = dict(basis="reviewed", reason="The chief said so.", actor="zoe")
        self.assertEqual(self.told("Stated 30. The chief said so.", ["explanations"], **remark), "")
        self.assertEqual(self.told("Stated 30. The chief said so.", ["explanations", "remarks"], **remark), "Stated 30. The chief said so.")
        self.assertEqual(self.told("Stated 30.", ["explanations"], **remark), "Stated 30.")
        self.assertEqual(self.told("ok", ["explanations"], **{**remark, "reason": "ok"}), "")
        self.assertLess(len("ok"), LONG)
        self.assertEqual(self.told("Booked 30.", ["explanations"], **{**remark, "reason": "ok"}), "Booked 30.")

    def test_names_of_people(self):
        self.assertEqual(self.told("zoe dismissed it", ["explanations"], actor="zoe"), "")
        self.assertEqual(self.told("zoe dismissed it", ["explanations", "people"], actor="zoe"), "zoe dismissed it")
        self.assertEqual(self.told("zoelle dismissed it", ["explanations"], actor="zoe"), "zoelle dismissed it")

    def test_names_of_other_sources(self):
        self.assertEqual(self.told("see source-1/plans.json", ["explanations"]), "")
        self.assertEqual(self.told("see page-1/plans.json", ["explanations"]), "see page-1/plans.json")

    def test_revisions_and_records(self):
        text = "The site shows revision content:cf8323032a9e of claim:retention@2 and deadbeefdeadbeef, 1234567 bytes."
        self.assertEqual(self.told(text, ["explanations"]), "The site shows revision […] of […] and […], 1234567 bytes.")
        self.assertEqual(self.told(text, ["explanations", "ids"]), "The site shows revision […] of claim:retention@2 and […], 1234567 bytes.")
        self.assertEqual(self.told(text, ["explanations", "ids", "revisions"]), text)


class SourceTests(test_report.Origins):
    """Every source states numbers of its own. They are looked for in everything that is written."""

    plus = 70000

    def number_of(self, text: str) -> set[str]:
        return {test_report.NUMBERS[int(n) - self.plus] for n in re.findall(r"(?<![0-9a-zA-Z])70\d{3}(?![0-9a-zA-Z])", text) if int(n) - self.plus in test_report.NUMBERS}

    def setUp(self):
        super().setUp()
        for item in self.result("review", "list", self.config)["items"]:
            if item["kind"] == "uncertain":
                self.cli("review", "decide", self.config, item["occurrence"], "--question", "translation", "--verdict", "contradicted" if "keep" in item["place"] else "supported", "--reason", f"Zanzibar read the page of {self.plus + 45} days", "--actor", "quilla", code=None)
        self.number("product/plans.json", self.plus + 42, self.plus + 46)
        self.cli("watch", self.config, code=None)
        self.report = view.from_wire(self.result("report", self.config)["report"])

    def test_no_source_shows_through(self):
        whole = view.dumps(self.report)
        self.assertEqual(self.number_of(whole), set(SOURCES))
        self.assertTrue("Zanzibar" in whole and "quilla" in whole)
        seen: set[str] = set()
        for size in range(1, len(SOURCES)):
            for chosen in combinations(SOURCES, size):
                for show in ((), DETAILS, [d for d in DETAILS if d != "conclusions"], ("conclusions", "explanations")):
                    shared = share(self.report, rule(chosen, show))
                    text = view.dumps(shared)
                    self.assertLessEqual(self.number_of(text) - ({"policy"} if "Zanzibar" in text else set()), set(chosen), (chosen, show))
                    seen |= self.number_of(text)
                    for name in set(SOURCES) - set(chosen):
                        self.assertNotRegex(text, rf"(?<![\w-]){name}/", (chosen, show))
                    named = {x.spot.source for table in (shared.places, shared.proofs, shared.open) for x in table} | {s for table in (shared.places, shared.proofs, shared.open, shared.answers, shared.findings, shared.causes) for x in table for s in x.rests_on}
                    self.assertLessEqual(named | {s.name for s in shared.sources}, set(chosen))
                    self.assertTrue("remarks" in show or "Zanzibar" not in text)
                    self.assertTrue("people" in show or "quilla" not in text)
        self.assertEqual(seen, set(SOURCES))

    def test_no_format_shows_more(self):
        for chosen, show in ((("guide",), ()), (("guide", "site"), ("conclusions", "explanations", "open")), (("site", "policy"), DETAILS)):
            shared = share(self.report, rule(chosen, show))
            for form in FORMATS:
                text = everything(shared, [form])
                self.assertLessEqual(self.number_of(text) - ({"policy"} if "Zanzibar" in text else set()), set(chosen), form)
                self.assertNotIn("one-release", text)

    def permit(self, *lines: str, audience: str = "public", sources: Iterable[str] = ("guide", "site"), until: str = "2099-12-31") -> Path:
        path = self.base / "permissions.toml"
        path.write_text("\n".join(['schema = 1', 'project = "one-release"', "[[sharing]]", f'audience = "{audience}"', 'title = "Help center"', f"sources = {json.dumps(list(sources))}", f'until = "{until}"', *lines]), encoding="utf-8")
        return path

    def test_the_command(self):
        folder = self.base / "public"
        formats = [x for form in FORMATS for x in ("--format", form)]
        result = self.run_json("report", self.config, "--for", "public", "--permissions", self.permit('show = ["conclusions"]'), "--output", folder, "--in", "en", "--in", "ar", *formats, *(x for font in typeface.save(self.base) for x in ("--font", font)))
        files = {p.name: papers.everything(p.name, p.read_bytes()) for p in folder.iterdir()}
        self.assertGreater(len(files), 20)
        self.assertEqual(result["result"]["manifest"]["audience"], "public")
        for name, text in files.items():
            self.assertNotRegex(text, r"one-release|Zanzibar|quilla|plans\.json|support\.md|product-1|guide-1", name)
            self.assertLessEqual(self.number_of(text), {"guide", "site"}, name)
        shown = files["brief.en.html"]
        self.assertIn("Audit summary: <bdi>Help center</bdi>" if "<bdi>Help" in shown else "Audit summary: Help center", shown)
        self.assertIn("Prepared for: <bdi>public</bdi>. Left out: explanations, evidence, remarks of people, who decided and when, who is responsible, scopes, revisions, the original reference numbers, open questions, settled findings.", shown)
        self.assertNotIn("Responsible", shown)
        self.assertNotIn("Responsible", files["report.en.html"].replace("Who is responsible", ""))
        self.assertEqual({f["owner"] for f in json.loads(files["report.json"])["findings"]}, {"unassigned"})

    def test_the_console_tells_no_more(self):
        out = self.cli("report", self.config, "--for", "public", "--permissions", self.permit('show = ["conclusions"]'), "--output", self.base / "public")
        self.assertIn("Prepared for public, without explanations, evidence", out)
        self.assertNotRegex(out, "unassigned|open questions")

    def test_what_is_refused(self):
        folder = ("--output", self.base / "public")
        good = self.permit()
        for args, expected in ((("--for", "public", *folder), "needs a permission file"), (("--for", "public", "--permissions", good), "name the folder"), (("--permissions", good, *folder), "except with --for"),
                               (("--for", "press", "--permissions", good, *folder), "allows no report for press")):
            self.cli("report", self.config, *args, code=2)
            self.assertIn(expected, self.stderr)
        for change, expected in ((dict(until="2020-01-01"), "ended on 2020-01-01"), (dict(sources=("guide", "wiki")), "names the source wiki")):
            self.cli("report", self.config, "--for", "public", "--permissions", self.permit(**change), *folder, code=2)
            self.assertIn(expected, self.stderr)
        self.assertFalse((self.base / "public").exists())

    def test_the_doctor_shows_who_may_see_what(self):
        found = json.loads(self.cli("doctor", self.config, "--permissions", self.permit('show = ["owners", "ids"]')))
        self.assertEqual((found["permissions"], found["sharing"]), ([], [{"audience": "public", "title": "Help center", "sources": ["guide", "site"], "until": "2100-01-01T00:00:00+00:00", "show": ["owners", "ids"]}]))
        self.assertNotIn("sharing", json.loads(self.cli("doctor", self.config)))

    def test_a_source_that_is_kept_for_others(self):
        folder = ("--output", self.base / "public")
        text = self.config.read_text(encoding="utf-8")
        self.cli("baseline", "freeze", self.config)
        kept = self.result("report", self.config)["report"]
        self.assertEqual({s["name"]: s["readers"] for s in kept["sources"]}["guide"], [])
        at = text.index('id = "guide"')
        self.config.write_text(text[:at] + 'readers = ["staff"]\n' + text[at:], encoding="utf-8", newline="\n")
        ident = self.result("baseline", "list", self.config)["baselines"][0]["id"]
        self.cli("report", self.config, "--baseline", ident, "--for", "public", "--permissions", self.permit(), *folder, code=2)
        self.assertIn("keeps the source guide for staff, so it cannot be shared with public", self.stderr)
        self.cli("report", self.config, "--baseline", ident, "--for", "staff", "--permissions", self.permit(audience="staff"), *folder)

    def test_a_source_that_was_kept_for_others(self):
        guarded = replace(self.report, sources=tuple(replace(s, readers=("staff",)) if s.name == "site" else s for s in self.report.sources))
        with self.assertRaisesRegex(NotPermitted, "keeps the source site for staff"):
            share(guarded, rule(["site"]))
        share(guarded, rule(["site"], audience="staff"))
        share(guarded, rule(["guide"]))


if __name__ == "__main__":
    unittest.main()
