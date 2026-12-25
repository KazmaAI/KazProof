"""A small shop with pages in two languages, and an earlier audit of it that is out of date by now. Everything is invented."""
from __future__ import annotations

import json
from pathlib import Path

from kazproof.app import judge_queue
from kazproof.app.auditing import assessor, evaluated
from kazproof.app.workspace import open_store
from kazproof.project import load_project
from support import archive
from support.project import ProjectCase, rule_toml, source_toml

# old number: page, language, line in October, the sentence of October, line of the evidence, what became of it
SAID = {
    "F-1": ("en/returns.md", "en", 3, "You can return a chair within 30 days.", 3, "stands"),
    "F-2": ("en/returns.md", "en", 5, "A return costs 9 EUR.", 5, "changed"),
    "F-3": ("ar/returns.md", "ar", 3, "يمكنك إعادة الكرسي خلال 30 يومًا.", 3, "changed"),
    "F-4": ("en/sale.md", "en", 3, "In the sale nobody can return a chair.", 3, "gone"),
    "F-5": ("en/delivery.md", "en", 3, "A lamp is packed by hand in our own hall.", 7, "changed"),
    "F-10": ("en/delivery.md", "en", 5, "We deliver every chair within 5 days.", 7, "stands"),
}
NOW = {"F-2": "A return costs 4 EUR.", "F-3": "يمكنك إعادة الكرسي خلال 21 يومًا."}  # The most similar sentence of today.
BESIDE = "Write to us before you send anything."  # What stands at line 3 of the page of F-5. It has nothing to do with it.
FOUND = {k: f"Found by hand, number {k[2:]}." for k in SAID}
PAGES = {
    "policy/rules.md": "# Rules\n\nA chair can be returned within 21 days.\n\nA return costs 4 EUR.\n\nWe deliver every chair within 5 days.\n",
    "help/en/returns.md": f"# Returns\n\n{SAID['F-1'][3]}\n\n{NOW['F-2']}\n\nThe shop sends a label.\n",
    "help/ar/returns.md": f"# الإرجاع\n\n{NOW['F-3']}\n\nيرسل المتجر ملصقًا.\n",
    "help/en/delivery.md": f"# Delivery\n\n{BESIDE}\n\n{SAID['F-10'][3]}\n",
}


def rows(folder: str = "", evidence: str = "", **more: str) -> tuple[list[dict], list[dict]]:
    """The statements and findings of the earlier audit. `folder` stands before each page and `evidence` before each place of the evidence."""
    claims = [archive.claim(f"C{k[1:]}", folder + doc, line, said, "FALSE", [f"{evidence}rules.md:{proof}"], lang, question="obligation", **more) for k, (doc, lang, line, said, proof, _) in SAID.items()]
    return claims, [dict(id=k, claim_id=f"C{k[1:]}", severity="High", fix_in="docs", topic=f"Old point {k[2:]}", actual=FOUND[k], suggested_fix="Look at the rules.") for k in SAID]


def write(target: Path, claims: list[dict], findings: list[dict], withdrawn: tuple[dict, ...] = (), name: str = "october") -> Path:
    files = {"claims.jsonl": archive.jsonl(claims), "findings.jsonl": archive.jsonl(findings), "withdrawn.jsonl": archive.jsonl(list(withdrawn))}
    item = {"id": "october", "performed_at": "2026-10-10T00:00:00Z", "scope": "full", "members": {"claims": "claims.jsonl", "findings": "findings.jsonl", "withdrawals": "withdrawn.jsonl"}}
    return archive.write_folder(target, archive.build(files, archive=name, namespaces={}, owners={}, passes=[item]))


class OldCase(ProjectCase):
    """`self.bring()` imports the audit, `self.check()` reads everything again, and `self.of("F-2")` is the ID of a finding here."""

    MAP = ("--map", "documents=help", "--map", "evidence=policy")

    def setUp(self):
        super().setUp()
        self.shop()

    def shop(self) -> None:
        for name, text in PAGES.items():
            self.write(name, text)
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"'), source_toml("help", extra='locales = { ar = ["ar/**"] }'), rules=rule_toml("shop", "obligation", "all", ["policy"], ["help"], True))
        self.archive = write(self.base / "october", *rows())
        self.cli("init", self.config)
        self.check()

    def check(self) -> None:
        self.cli("audit", self.config, code=None)

    def bring(self, *words: object) -> None:
        self.cli("import", self.config, self.archive, *(words or self.MAP), "--actor", "Rana")

    def earlier(self, *words: str) -> dict:
        return self.result("review", "earlier", self.config, *words, code=None)

    def of(self, number: str) -> str:
        return next(x["id"] for x in self.earlier()["findings"] if x["number"] == number)

    def judge(self, text: str, verdict: str, quote: str = "", **more) -> None:
        """An invented agent answers everything that waits with these words. `quote` stands in the rules."""
        project = load_project(self.config)
        with open_store(project) as store:
            maker = judge_queue.Maker(store, project, assessor(store, project, evaluated(store)["moment"]))
            found = [x for x in map(maker.make, judge_queue.queue(store)) if text in ((x.get("statement") or {}).get("text") or "")]
        self.assertTrue(found, f"{text} does not wait for the judge")
        line = next((n for n, x in enumerate(PAGES["policy/rules.md"].splitlines(), 1) if quote and quote in x), None)
        proof = {"proof": [{"file": "policy/rules.md", "line": line, "quote": quote}]} if quote else {}
        said = [{"id": x["id"], "revision": x["revision"], "verdict": verdict, "reason": f"Looked at it: {verdict}.", **proof, **more} for x in found]
        self.result("judge", "record", self.config, "--answers", json.dumps(said), "--agent", "Claude")

    def seen(self, number: str) -> dict:
        return self.result("review", "show", self.config, self.of(number), code=None)
