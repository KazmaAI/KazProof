"""A guide with many pages that repeat a few statements about two settings."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
import json

from kazproof.domain import records as r
from kazproof.project import load_project
from kazproof.review import causes
from kazproof.storage.store import Store
from support.project import ProjectCase, source_toml

PAGES = 30
DAYS, LIMIT, TRIAL = "Records are kept for 30 days.", "An export has at most 500 rows.", "Records on the trial plan are kept for 30 days."
REST = 'project = "sample-help"\nschema = 1\n'


def claim_toml(name: str, text: str, evidence: str, places: list[tuple[str, str]], extra: str = "", value: object = 30, unit: str | None = "day") -> str:
    told = f"value = {json.dumps(value)}\n" + (f'unit = "{unit}"\n' if unit else "")
    return (f'\n[[claims]]\nid = "{name}"\ntext = {json.dumps(text)}\nsubject = "{name}"\noperator = "eq"\n{told}question = "behavior"\nevidence = ["{evidence}"]\n{extra}'
            + "".join(f'\n[[claims.occurrences]]\nid = "{name.partition("-")[0]}-{p.partition(".")[0].replace("/", "-")}"\nsource = "{s}"\npath = "{p}"\n' for s, p in places))


def selector_toml(name: str, key: str, source: str = "product", extra: str = "") -> str:
    return f'\n[[selectors]]\nid = "{name}"\nsource = "{source}"\npath = "settings.toml"\nkey = "{key}"\n{extra}'


class CauseCase(ProjectCase):
    """The product keeps records for 14 days and exports 400 rows. The guide says 30 days on every page."""

    SETTINGS = "[retention]\ndays = 14\ntrial = 14\n[export]\nrows = 400\n"
    pages = 3

    def setUp(self):
        super().setUp()
        self.configure(source_toml("help"), source_toml("product", role="behavior"))
        self.write("product/settings.toml", self.SETTINGS)
        self.names = [f"page-{n:02}.md" for n in range(self.pages)]
        for name in self.names:
            self.write(f"help/{name}", f"# {name}\n\n{DAYS}\n")
        self.write("help/export.md", f"# Export\n\n{LIMIT}\n\n{TRIAL}\n")
        self.said = {name: 30 for name in self.names}
        self.claims = [claim_toml("rows", LIMIT, "rows", [("help", "export.md")], value=500, unit=None),
                       claim_toml("trial", TRIAL, "trial", [("help", "export.md")], 'scope = { plan = "trial" }\n')]
        self.selectors = [selector_toml("days", "retention.days"), selector_toml("rows", "export.rows"), selector_toml("trial", "retention.trial", extra='scope = { plan = "trial" }\n')]
        self.cli("init", self.config)

    def evaluate(self, *args: str, code: int | None = 1) -> None:
        said = [claim_toml(f"days-{n}", f"Records are kept for {n} days.", "days", [("help", p) for p, x in self.said.items() if x == n], value=n) for n in sorted(set(self.said.values()))]
        self.write("claims.toml", REST + "".join([*self.selectors, *said, *self.claims]))
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.cli("audit", self.config, *args, code=code)

    def correct(self, *names: str, days: int = 14) -> None:
        """Somebody edits these pages, and the file with the claims."""
        for name in names:
            self.said[name] = days
            self.write(f"help/{name}", f"# {name}\n\nRecords are kept for {days} days.\n")

    @contextmanager
    def store(self):
        with Store.open(load_project(self.config).state, readonly=True) as store:
            yield store

    def group(self, action: str, *args: str, code: int = 0, actor: str = "sam", reason: str = "Read all of them") -> list[dict]:
        """Changed causes. The totals have to add up after every step."""
        words = ("group", action, self.config, *args, "--reason", reason, "--actor", actor)
        if code:
            self.cli(*words, code=code)
            refused = self.stderr
            self.totals()
            self.stderr = refused
            return []
        found = self.result(*words)["causes"]
        self.totals()
        return found

    def listed(self, *args: str) -> dict:
        return self.result("group", "list", self.config, *args)

    def totals(self) -> dict[str, list[str]]:
        """Every outstanding finding is in exactly one cause or proposal."""
        found = self.listed()
        with self.store() as store:
            self.assertEqual([*store.problems(), *causes.problems(store)], [])
            outstanding = {f.id: f for f in store.heads("finding") if f.status not in r.CLOSED}
        held = [f for c in found["causes"] if c["status"] in causes.ACTIVE for f in c["findings"] if f in outstanding]
        waiting = [f for p in found["proposals"] for f in p["findings"]]
        self.assertEqual(Counter([*held, *waiting]), Counter(outstanding.keys()))
        self.assertEqual((found["open"], found["in_causes"], found["in_proposals"]), (len(outstanding), len(held), len(waiting)))
        return {c["id"]: c["findings"] for c in [*found["causes"], *found["proposals"]]}

    def proposal(self, text: str) -> dict:
        (found,) = [p for p in self.listed()["proposals"] if p["title"] == text]
        return found

    def fixing(self, cause: str, status: str, editor: str = "lee") -> None:
        with Store.open(load_project(self.config).state) as store, store.change("test", actor="test") as change:
            change.save(r.Remediation(id="fix:test", rev=1, project=store.project, cause=cause, status=status, editor=editor, summary="Say 14 days", approved_by="kim" if status == "approved" else None, reason="Not now"))

    def finding(self, ident: str) -> r.Finding:
        with self.store() as store:
            return store.get(ident)

    def head(self, ident: str) -> r.Record:
        with self.store() as store:
            return store.get(ident)
