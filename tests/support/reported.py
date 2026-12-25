"""Hold a report against the totals that an audit counts by itself."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from unittest import TestCase

from kazproof.app.auditing import evaluated, standing
from kazproof.app.projecting import Frame, Projection
from kazproof.project import load_project
from kazproof.report import view
from kazproof.report.select import select
from kazproof.storage.store import Store


def current(store: Store, since: Frame | None = None) -> view.Report | None:
    basis = evaluated(store)
    return Projection(Frame(store, basis, basis["engine"]), since).report() if basis else None


def reconcile(case: TestCase, config: Path) -> view.Report | None:
    """Every number of the report equals the number that `audit` prints, whatever state the workspace is in."""
    project = load_project(config)
    if not project.state.exists():
        return None
    with Store.open(project.state, readonly=True) as store:
        report = current(store)
        if report is None:
            return None
        told = standing(store)
    count = lambda rows: dict(sorted(Counter(rows).items()))  # noqa: E731
    statements = [p for p in report.places if p.kind == "statement" and p.standing != "removed"]
    opened = {k: [o for o in report.open if o.kind == k] for k in view.OPEN_KINDS}
    for table in ("statements", "pages", "versions"):
        case.assertEqual(report.total(table, "verdict").counts, told["verdicts" if table == "statements" else table], table)
    case.assertEqual(report.total("statements", "basis").counts, told["basis"])
    case.assertEqual(count(p.found for p in statements), told["occurrences"])
    case.assertEqual(sum(p.standing in ("unlinked", "unclassified") for p in statements), told["unlinked"])
    case.assertEqual([sum(p.standing == x for p in statements) for x in ("agrees", "differs")], [told["agreeing"], told["differing"]])
    case.assertEqual(sum(p.standing == "set aside" for p in statements), told["set_aside"])
    case.assertEqual(report.total("findings", "status").counts, told["findings"])
    for by, name in (("severity", "severity"), ("owner", "owners")):
        case.assertEqual(report.total("outstanding", by).counts, told[name])
    case.assertEqual(count(o.detail for o in opened["comparison"]), told["comparisons"])
    case.assertEqual({k: len(opened[k]) for k in ("recheck", "undecided", "unclassified", "undocumented", "duty")},
                     {"recheck": told["review"], "undecided": told["undecided"], "unclassified": told["unclassified"], "undocumented": told["undocumented"], "duty": told["duties"]})
    case.assertEqual(sum(v for k, v in told["evidence"].items() if k not in ("resolved", "moved")), len({o.id for o in opened["evidence"]}))
    case.assertEqual(view.read(view.dumps(report)), report)
    # Each row belongs to exactly one source, so the parts of a report add up to the whole.
    parts = [select(report, {"source": [s.name]}) for s in report.sources]
    for table in ("places", "answers", "affected", "statements"):
        case.assertEqual(sum(p.count(table) for p in parts), report.count(table), table)
    for by, names in (("owner", {f.owner for f in report.findings}), ("severity", {f.severity for f in report.findings}), ("status", {f.status for f in report.findings})):
        parts = [select(report, {by: [n]}) for n in names]
        case.assertEqual(sum(p.count("outstanding") for p in parts), report.count("outstanding"), by)
        case.assertTrue(all(p.count("places") == report.count("places") for p in parts))
    return report
