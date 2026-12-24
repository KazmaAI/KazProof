"""Domain records, scopes and the versioned wire format. Fictional data only."""
from __future__ import annotations

from dataclasses import FrozenInstanceError, replace
from decimal import Decimal
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from kazproof.domain import records as r
from kazproof.domain.people import person, same_person
from kazproof.domain.errors import InvalidInput, UnsupportedSchema
from kazproof.domain.scope import Scope
from kazproof.domain.wire import canonical, digest, loads

T0 = "2027-07-01T00:00:00Z"
T1 = "2027-07-02T00:00:00Z"
SHA = "a" * 64


def claim(**changes) -> r.Claim:
    base = dict(id="claim:retention", rev=1, project="sample-help", text="Retention is 30 days.",
                language="en", predicate=r.Predicate(subject="retention.days", operator="eq", value=30, unit="day"),
                scope=Scope(dims={"plan": ("basic",), "version": ("2",)}))
    return r.Claim(**{**base, **changes})


def occurrence(**changes) -> r.Occurrence:
    base = dict(id="occ:help-en-8", rev=1, project="sample-help", claim="claim:retention@1",
                source="source:help", path="guide.md", locator=r.Locator(start_line=2, end_line=2),
                language="en")
    return r.Occurrence(**{**base, **changes})


def evidence(**changes) -> r.Evidence:
    base = dict(id="evidence:defaults", rev=1, project="sample-help", selector="selector:defaults",
                snapshot="snapshot:v2", status="resolved", locator=r.Locator(path="settings.toml", start_line=2, end_line=2),
                content_digest=SHA, observed=14)
    return r.Evidence(**{**base, **changes})


def decision(**changes) -> r.Decision:
    base = dict(id="decision:17", rev=1, project="sample-help", occurrence="occ:help-en-8@1", question="behavior",
                evidence=("evidence:defaults@1",), verdict="contradicted",
                reason="The basic plan ships with 14 days. No override applies.", policy="behavior@1",
                method="structured-equality", actor="rule:defaults@1", decided_at=T0)
    return r.Decision(**{**base, **changes})


def support() -> list[r.Record]:
    source = r.SourceRecord(id="source:help", rev=1, project="sample-help", name="help", connector="files",
                            role="publication")
    snap = r.Snapshot(id="snapshot:v2", rev=1, project="sample-help", source="source:help", revision="2",
                      manifest=SHA, retrieved_at=T0, adapter="files", adapter_version="1", completeness="complete")
    sel = r.Selector(id="selector:defaults", rev=1, project="sample-help", source="source:help", form="key",
                     path="settings.toml", key="retention.days")
    return [source, snap, sel]


class WireTests(unittest.TestCase):
    def test_canonical_is_stable_and_exact(self):
        self.assertEqual(canonical({"b": 1, "a": [None, True, "ي"]}), '{"a":[null,true,"ي"],"b":1}')
        self.assertEqual(canonical({"price": Decimal("19.90")}), '{"price":{"decimal":"19.90"}}')
        self.assertEqual(loads(canonical({"price": Decimal("19.90")})), {"price": Decimal("19.90")})
        self.assertEqual(loads('{"x":1.10}')["x"], Decimal("1.10"))
        self.assertNotEqual(digest({"a": 1}), digest({"a": "1"}))

    def test_canonical_refuses_ambiguous_values(self):
        for bad in (1.5, float("nan"), {1: "x"}, "\ud800", Decimal("NaN"), object(), {"decimal": "1"}):
            with self.subTest(bad=repr(bad)), self.assertRaises(InvalidInput):
                canonical({"v": bad})
        for text in ('{"a":1,"a":2}', "NaN", "{", '{"v":{"decimal":"x"}}', "[" * 100000):
            with self.subTest(text=text[:20]), self.assertRaises(InvalidInput):
                loads(text)

    def test_round_trip_every_kind_in_english_and_arabic(self):
        arabic = claim(id="claim:retention-ar", text="مدة الاحتفاظ ٣٠ يومًا للمشرفين فقط.", language="ar",
                       conditions=("للمشرفين فقط",), context=("الإعدادات", "الاحتفاظ"))
        samples = [claim(), arabic, occurrence(), occurrence(id="occ:ar", language="ar", path="دليل.md",
                   translation_of="occ:help-en-8"), evidence(), decision(), *support(), *r.examples(T0)]
        kinds = {type(s) for s in samples}
        self.assertEqual(kinds, set(r.KINDS.values()), "every record kind needs a round trip sample")
        for item in samples:
            with self.subTest(kind=item.kind, id=item.id):
                text = r.dump(item)
                again = r.load(text)
                self.assertEqual(again, item)
                self.assertEqual(r.dump(again), text)
                self.assertEqual(loads(text)["schema"], 1)
        self.assertIn("مدة الاحتفاظ ٣٠ يومًا", r.dump(arabic))
        naming = {s.kind for s in samples if set(r.blobs(replace(s, origin=None) if hasattr(s, "origin") else s))}
        self.assertLessEqual({"snapshot", "usage", "baseline"}, naming)
        self.assertLessEqual(naming, set(r.WITH_CONTENT))

    def test_unknown_fields_versions_and_kinds_fail(self):
        data = loads(r.dump(claim()))
        for change, error in [({"schema": 2}, UnsupportedSchema), ({"schema": 0}, UnsupportedSchema),
                              ({"schema": True}, InvalidInput), ({"schema": "1"}, InvalidInput),
                              ({"kind": "verdict"}, InvalidInput), ({"surprise": 1}, InvalidInput),
                              ({"rev": 0}, InvalidInput), ({"rev": True}, InvalidInput),
                              ({"text": ""}, InvalidInput), ({"id": "occ:x"}, InvalidInput),
                              ({"id": "claim:a b"}, InvalidInput), ({"language": 3}, InvalidInput)]:
            with self.subTest(change=change), self.assertRaises(error):
                r.load(canonical({**data, **change}))
        with self.assertRaisesRegex(InvalidInput, "claim.text"):
            r.load(canonical({k: v for k, v in data.items() if k != "text"}))
        with self.assertRaisesRegex(InvalidInput, "schema"):
            r.load(canonical({k: v for k, v in data.items() if k != "schema"}))

    def test_an_error_names_the_field_inside_of_a_field(self):
        data = r.to_wire(claim())
        for change, name in (({"scope": {"dims": {"plan": ["basic", 5]}}}, r"scope\.dims\.plan\[1\] expected text"), ({"scope": {"dims": {"plan": "basic"}}}, r"scope\.dims\.plan expected a list"), ({"predicate": {"subject": "x", "operator": "eq", "value": {"decimal": "1"}}}, r"predicate\.value"),
                             ({"lineage": [{"relation": "moved", "source": " "}]}, r"lineage\.source expected non-empty text"), ({"scope": {"plans": []}}, r"unknown field claim\.scope\.plans"), ({"text": "a\ud800"}, r"unpaired surrogate")):
            with self.subTest(name), self.assertRaisesRegex(InvalidInput, name):
                r.from_wire({**data, **change})

    def test_records_are_immutable(self):
        item = claim()
        with self.assertRaises(FrozenInstanceError):
            item.text = "changed"
        with self.assertRaises(TypeError):
            item.scope.dims["plan"] = ("pro",)


class DomainRuleTests(unittest.TestCase):
    def test_verdicts_need_positive_evidence(self):
        for verdict in ("supported", "contradicted"):
            with self.subTest(verdict=verdict), self.assertRaisesRegex(InvalidInput, "evidence"):
                decision(verdict=verdict, evidence=())
        with self.assertRaisesRegex(InvalidInput, "two"):
            decision(verdict="conflict")
        with self.assertRaisesRegex(InvalidInput, "breakdown"):
            decision(verdict="partial")
        with self.assertRaisesRegex(InvalidInput, "policy"):
            decision(verdict="out_of_scope", evidence=(), policy=None)
        with self.assertRaises(InvalidInput):
            decision(verdict="true")
        with self.assertRaises(InvalidInput):
            decision(reason=" ")
        self.assertEqual(decision(verdict="insufficient", evidence=()).verdict, "insufficient")
        imported = decision(basis="imported", evidence=(), citations=("settings.toml:2",))
        self.assertEqual(imported.basis, "imported")

    def test_labels_of_a_baseline(self):
        """Each label is whole, and nothing that contradicts it can be stored."""
        end = dict(approved_by="rita", expires_at=T1)
        def item(label: str, **fields) -> r.Baseline:
            return r.Baseline(id="baseline:one", rev=1, project="sample-help", label=label, manifest=SHA, snapshots=(), engine="1", policy=SHA, created_at=T0, **fields)
        rest = dict(left_open=(r.Remainder("pages that nobody reviewed", 2),))
        item("audit", open_findings=3)
        item("clean", approved_by="rita", revoked_by="olga", revoked_at=T1)
        item("exceptions", exceptions=("finding:one",), **end)
        item("provisional", open_findings=1, **rest, **end)
        for label, fields in (("clean", {}), ("clean", {**rest, "approved_by": "rita"}), ("clean", {"approved_by": "rita", "unknowns": 1}), ("clean", {"approved_by": "rita", "exceptions": ("finding:one",)}),
                              ("exceptions", end), ("exceptions", {"exceptions": ("finding:one",), "approved_by": "rita"}), ("exceptions", {"exceptions": ("finding:one",), **rest, **end}),
                              ("provisional", {"approved_by": "rita"}), ("provisional", {"expires_at": T1}), ("clean", {"approved_by": "rita", "revoked_by": "olga"}), ("clean", {"approved_by": "rita", "revoked_at": T1}),
                              ("audit", {"revoked_by": "olga", "revoked_at": T1})):
            with self.subTest(label=label, fields=sorted(fields)), self.assertRaises(InvalidInput):
                item(label, **fields)

    def test_reference_checks(self):
        good = [*support(), claim(), occurrence(), evidence(), decision()]
        r.check_references(good)
        for dropped, label in [(claim(), "claim:retention@1"), (evidence(), "evidence:defaults@1"),
                               (support()[1], "snapshot:v2")]:
            with self.subTest(label=label), self.assertRaisesRegex(InvalidInput, label):
                r.check_references([g for g in good if g.id != dropped.id])
        with self.assertRaisesRegex(InvalidInput, "claim:retention@2"):
            r.check_references([*good[:-1], decision(), replace(occurrence(), rev=2, claim="claim:retention@2")])
        with self.assertRaisesRegex(InvalidInput, "duplicate"):
            r.check_references([*good, claim(text="Other")])
        with self.assertRaises(InvalidInput):
            occurrence(claim="snapshot:v2@1")
        with self.assertRaises(InvalidInput):
            occurrence(claim="claim:retention")

    def test_revision_materiality(self):
        old = claim()
        self.assertEqual(r.claim_change(old, claim(rev=2)), "unchanged")
        self.assertEqual(r.claim_change(old, claim(rev=2, text="We keep data for 30 days.")), "wording")
        self.assertEqual(r.claim_change(old, claim(rev=2, conditions=("only when online",))), "material")
        self.assertEqual(r.claim_change(old, claim(rev=2, scope=Scope())), "material")
        self.assertEqual(r.claim_change(old, claim(rev=2, polarity="negative")), "material")

    def test_ids_are_deterministic_and_keep_origin(self):
        first = r.make_id("claim", "legacy", "guide.ar.md#f0630f55d9ef377b")
        self.assertEqual(first, r.make_id("claim", "legacy", "guide.ar.md#f0630f55d9ef377b"))
        self.assertNotEqual(first, r.make_id("claim", "other", "guide.ar.md#f0630f55d9ef377b"))
        self.assertNotEqual(first.split(":")[1], r.make_id("finding", "legacy", "guide.ar.md#f0630f55d9ef377b").split(":")[1])
        self.assertTrue(first.startswith("claim:"))
        item = claim(origin=r.Origin(namespace="legacy", id="دليل المستخدم.md#0", raw=SHA, row=3))
        self.assertEqual(r.load(r.dump(item)).origin.id, "دليل المستخدم.md#0")

    def test_locator_needs_ordered_ranges(self):
        for bad in (dict(start_line=3, end_line=2), dict(start_line=0, end_line=1), dict(start_byte=5, end_byte=1),
                    dict(end_line=4), dict(path="../secret"), dict(path="/etc/passwd"), dict(path="C:/x"), dict(path="a//b")):
            with self.subTest(bad=bad), self.assertRaises(InvalidInput):
                r.Locator(**bad)


class ScopeTests(unittest.TestCase):
    def test_missing_scope_is_unknown(self):
        basic, silent = Scope(dims={"plan": ("basic",)}), Scope()
        self.assertEqual(basic.applies_to(basic).state, "yes")
        self.assertEqual(silent.applies_to(silent).state, "yes")
        self.assertEqual(silent.applies_to(basic).state, "unknown")
        self.assertEqual(basic.applies_to(silent).state, "unknown")
        self.assertEqual(Scope(dims={"plan": ("*",)}).applies_to(basic).state, "yes")
        self.assertEqual(Scope(dims={"plan": ("pro",)}).applies_to(basic).state, "no")
        wide = Scope(dims={"plan": ("basic", "pro")})
        self.assertEqual(wide.applies_to(basic).state, "yes")
        self.assertEqual(basic.applies_to(wide).state, "unknown")
        self.assertIn("plan", basic.applies_to(wide).reasons[0])
        # One certain exclusion decides, whatever else is unknown.
        self.assertEqual(Scope(dims={"plan": ("pro",)}).applies_to(Scope(dims={"plan": ("basic",), "region": ("eu",)})).state, "no")

    def test_version_ranges(self):
        def state(evidence, target):
            return Scope(dims={"version": (evidence,)}).applies_to(Scope(dims={"version": (target,)})).state

        self.assertEqual(state(">=2 <3", "2"), "yes")
        self.assertEqual(state(">=2 <3", "2.9.1"), "yes")
        self.assertEqual(state(">=2 <3", "3"), "no")
        self.assertEqual(state("2.x", "2.4"), "yes")
        self.assertEqual(state("2", "2.0.0"), "yes")
        self.assertEqual(state("2.10", "2.9"), "no")
        self.assertEqual(state("2", ">=2 <3"), "unknown")
        self.assertEqual(state("<2", ">=2"), "no")
        self.assertEqual(state("release-a", "release-a"), "yes")
        self.assertEqual(state("release-a", "release-b"), "no")
        for bad in (">=", ">2 >=", ">=3 <2", "=>2"):
            with self.subTest(bad=bad), self.assertRaises(InvalidInput):
                Scope(dims={"version": (bad,)})

    def test_effective_interval_is_half_open(self):
        window = Scope(effective_from=T0, effective_to=T1)
        self.assertTrue(window.effective(T0))
        self.assertFalse(window.effective(T1))
        self.assertFalse(window.effective("2027-06-30T23:59:59Z"))
        self.assertTrue(Scope().effective(T1))
        with self.assertRaises(InvalidInput):
            Scope(effective_from=T1, effective_to=T0)
        with self.assertRaises(InvalidInput):
            Scope(effective_from="2027-07-01")
        with self.assertRaises(InvalidInput):
            Scope(dims={"planet": ("mars",)})

    def test_merge_keeps_the_narrower_statement(self):
        page = Scope(dims={"version": ("2",), "plan": ("*",)})
        merged = Scope(dims={"plan": ("basic",)}).inherit(page)
        self.assertEqual(dict(merged.dims), {"plan": ("basic",), "version": ("2",)})


class PeopleTests(unittest.TestCase):
    """The four eyes of a rule belong to two people, not to two spellings."""

    def test_one_person_in_many_spellings(self):
        for name, others in {
            "lee": ("Lee", "lee ", "\tlee", "l\u200bee", "le\u00ade", "lee\ufeff", "\uff4c\uff45\uff45", "\u2066lee\u2069", "lee\u3164", "lee\ufe0f"),
            "Zo\u00eb Kim": ("Zoe\u0308 Kim", "ZOE\u0308  KIM", "zo\u00eb\u00a0kim", "zo\u00eb\u3000kim"),
            "\u0623\u062d\u0645\u062f": ("\u0627\u0654\u062d\u0645\u062f", "\u200f\u0623\u062d\u0645\u062f", "\ufe83\u062d\u0645\u062f"),
            "Stra\u00dfe": ("STRASSE", "strasse"),
        }.items():
            for other in others:
                with self.subTest(ascii(name), other=ascii(other)):
                    self.assertTrue(same_person(name, other))

    def test_different_people(self):
        for one, other in (("lee", "leo"), ("lee", "lee k"), ("zoe", "zo\u00eb"), ("kim lee", "kimlee"), ("\u0633\u0627\u0645\u064a", "\u0633\u0627\u0645\u0631")):
            with self.subTest(ascii(one), other=ascii(other)):
                self.assertFalse(same_person(one, other))

    def test_a_name_that_nobody_can_see_is_none(self):
        self.assertEqual([person(x) for x in ("", " \t", "\u200b", "\u3164\ufe0f", "\u202e ")], [""] * 5)


if __name__ == "__main__":
    unittest.main()
