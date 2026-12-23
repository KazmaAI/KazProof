"""Every mistake of one release is corrected on all its surfaces, or on all but one. The second is never verified."""
from __future__ import annotations

from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from support import reference
from test_release import BUILD, SCENARIOS, ReleaseCase
from test_verifying import Steps

FOLDERS = ("guide", "guide-1", "policy", "product", "product-1", "site")


class ClosingCase(Steps, ReleaseCase):
    def wrong(self, scenario: str, folder: str) -> list[str]:
        """Confirmed causes of everything that is wrong in this scenario."""
        self.prepare(name=folder)
        self.step(SCENARIOS[scenario])
        rows = self.result("group", "list", self.config)["proposals"]
        for row in rows:
            self.cli("group", "confirm", self.config, row["id"], "--reason", "Read it", "--actor", "sam")
        return [row["id"] for row in rows]

    def right(self, left: str = "") -> None:
        """Put back what the example says, except for one part."""
        fresh = reference.copy(self.base / f"{self.root.name}-fresh", "one-release")
        kept = {p.relative_to(self.root): p.read_bytes() for p in (self.root / left).rglob("*") if p.is_file()} if left else {}
        for name in FOLDERS:
            shutil.rmtree(self.root / name)
            shutil.copytree(fresh / name, self.root / name)
        shutil.copy(fresh / "claims.toml", self.root / "claims.toml")
        if left:
            shutil.rmtree(self.root / left)
            for path, content in kept.items():
                self.write(f"{self.root.name}/{path.as_posix()}", content)
        self.cli("snapshot", self.config, code=None)
        self.cli("claims", self.config, self.root / "claims.toml", code=None)

    def end(self, cause: str) -> str:
        self.cli("fix", "applied", self.config, cause, "--actor", "lee", code=(0, 1, 2, 3))
        if self.stderr:
            self.assertIn("has changed since it was found wrong", self.stderr)
            return "unchanged"
        return self.fix("verify", cause, code=None)["status"]


def whole(names: list[str]):
    def test(self: ClosingCase) -> None:
        for number, name in enumerate(names):
            with self.subTest(name):
                causes = self.wrong(name, f"r{number}")
                self.right()
                for cause in causes:
                    if self.end(cause) != "verified":  # No rule reads French words, so a person does.
                        open_ = [p for p in self.outcome["result"]["fix"]["places"] if p["state"] != "right"]
                        self.assertEqual({(p["place"], p["state"]) for p in open_}, {("guide/fr/keep.md", "review")})
                        self.cli("review", "decide", self.config, open_[0]["occurrence"], "--question", "translation", "--verdict", "supported", "--reason", "Read both", "--actor", "ann")
                        self.assertEqual(self.fix("verify", cause)["status"], "verified")
                    self.assertEqual((self.record_of(cause).status, self.statuses(cause)), ("resolved", {"closed"}))
    return test


class WholeTests(ClosingCase):
    """The French note that is no longer left out on purpose is a decision of the project and no correction."""

    NAMES = [n for n in SCENARIOS if n not in ("nothing changes", "a comment changes", "the French note for the support team is no longer left out on purpose")]
    test_first = whole(NAMES[::3])


class SecondWholeTests(ClosingCase):
    test_second = whole(WholeTests.NAMES[1::3])


class ThirdWholeTests(ClosingCase):
    test_third = whole(WholeTests.NAMES[2::3])


class PartTests(ClosingCase):
    """What can be verified although one part is still as it was. The numbers were counted by hand."""

    LEFT = [("the default becomes 14 days", "product", ["unchanged"]),
            ("the Arabic version lets all users delete", "guide/ar", ["unchanged"]),
            ("the Arabic version lets all users delete", "site", ["applied"]),
            ("the Arabic version is corrected and the site is not built again", "site", ["awaiting_verification", "unchanged"]),
            ("the English page changes and nobody translates it", "site/en", ["applied"]),
            ("the guide was edited and the product is corrected later", "guide/en", ["applied", "unchanged", "verified"]),  # the promise in the policy is kept again
            ("the claims file follows the new policy", "policy", ["applied", "awaiting_verification", "verified"]),  # the guide agrees with the product again, but not with the policy
            ("an Arabic page is not published", "site/ar", ["unchanged"])]

    def test_one_part_is_left(self):
        for number, (name, part, expected) in enumerate(self.LEFT):
            with self.subTest(name, left=part):
                causes = self.wrong(name, f"p{number}")
                self.right(part)
                self.assertEqual(sorted(self.end(c) for c in causes), expected)

    def test_a_site_in_another_cause(self):
        """Somebody made the late page a cause of its own. The correction of its words still waits for it."""
        text, site = self.wrong("the Arabic version is corrected and the site is not built again", "other")
        if self.members(text)[0].type.startswith("publication"):
            text, site = site, text
        self.fix("applied", text)
        fix = self.fix("verify", text, code=3)
        self.assertEqual([(x["cause"], x["places"]) for x in fix["unpublished"]], [(site, ["site/ar/delete/index.html"])])
        self.assertIn("belongs to another cause and still has to be settled", fix["reason"])
        BUILD(self.root)
        self.fix("applied", site)
        self.assertEqual([self.fix("verify", c)["status"] for c in (text, site)], ["verified", "verified"])


if __name__ == "__main__":
    unittest.main()
