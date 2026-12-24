"""A small library with one piece of every kind that waits for a person: findings, differences between documents in two languages, open questions and sentences that no rule can classify."""
from __future__ import annotations

from html import escape
import json
from typing import Any

from support.causes import REST, claim_toml, selector_toml
from support.project import ProjectCase, rule_toml, source_toml

# What a document can hold to harm a page that shows it: markup, a script and a mark that turns the direction of the text around.
HOSTILE = "<img src=x onerror=\"document.title='broken'\">"
SCRIPT = "<script>document.title='broken'</script>"
TURNED = "\u202elive\u202c"
MARKED = f"The title of a reading {HOSTILE} list has at most 90 characters."
EN, AR = "Return a book within 30 days.", "أعد الكتاب خلال 30 يومًا."
KEPT, NOTED, VAGUE = "Records are kept for 30 days.", "Staff answer every letter.", "Our shelves breathe."


class DeskCase(ProjectCase):
    """`self.show(id)` and `self.search(…)` ask the console, and `self.of("finding")` gives the ID of the first piece of a kind."""

    DOCUMENTS = {
        "policy/lending.md": "# Lending\n\nA book is returned within 21 days.\n\nThe title of a reading list has at most 80 characters.\n\nOnly librarians can delete a member account.\n",
        "help/en/loans.md": f"# Loans\n\nWelcome to the {TURNED} library.\n\n{EN}\n\n{escape(MARKED)}\n",
        "help/ar/loans.md": f"# الاستعارة\n\n{AR}\n",
        "help/en/records.md": f"# Records\n\n{KEPT}\n\n{NOTED}\n",
        "help/en/shelves.md": f"# Shelves\n\n{escape(SCRIPT)} is on every door.\n\n{VAGUE}\n",
        "product/settings.toml": "[retention]\ndays = 14\n[letters]\nanswer = \"some\"\n",
        "product/notes.md": "# Notes\n\nLetters lie in a box.\n",
    }

    def setUp(self):
        super().setUp()
        self.configure(source_toml("policy", role="obligation", extra='approval = "approved"\nowner = "Board"'), source_toml("help", extra='locales = { ar = ["ar/**"] }'), source_toml("product", role="behavior"),
                       rules=rule_toml("lending", "obligation", "all", ["policy"], ["help"], True))
        for name, text in self.DOCUMENTS.items():
            self.write(name, text)
        self.write("claims.toml", REST + selector_toml("days", "retention.days") + '\n[[selectors]]\nid = "letters"\nsource = "product"\npath = "notes.md"\nquote = "Letters lie in a box."\n'
                   + claim_toml("kept", KEPT, "days", [("help", "en/records.md")])
                   + f'\n[[claims]]\nid = "letters"\ntext = {json.dumps(NOTED)}\nquestion = "behavior"\nevidence = ["letters"]\n\n[[claims.occurrences]]\nid = "letters-en"\nsource = "help"\npath = "en/records.md"\n')
        self.cli("init", self.config)
        self.cli("claims", self.config, self.base / "claims.toml", code=None)
        self.cli("extract", self.config, code=None)
        self.cli("compare", self.config, code=None)
        self.cli("audit", self.config, code=None)

    def search(self, *args: str) -> dict[str, Any]:
        return json.loads(self.cli("review", "search", self.config, *args, "--json", code=None))["result"]

    def show(self, ident: str, actor: str = "sam") -> dict[str, Any]:
        return json.loads(self.cli("review", "show", self.config, ident, "--actor", actor, "--json", code=None))["result"]

    def of(self, kind: str, *args: str) -> str:
        found = self.search("--kind", kind, "--limit", "200", *args)["items"]
        self.assertTrue(found, f"nothing of the kind {kind}")
        return found[0]["id"]

    def say(self, *words: str, reason: str = "Read both", actor: str = "sam", code: int | None = 0) -> str:
        """An answer at the console: `self.say("dismiss", ID)`."""
        return self.cli("review", words[0], self.config, *words[1:], "--reason", reason, "--actor", actor, code=code)
