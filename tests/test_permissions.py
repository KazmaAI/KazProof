"""What the operator allows, where the file may lie and what a site asks programs to leave alone."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from kazproof.domain.errors import InvalidInput, NotPermitted
from kazproof import permissions
from kazproof.permissions import load_permissions, origin_of
from kazproof.project import load_project
from kazproof.sources.robots import parse_robots
from support.project import ProjectCase, source_toml

NETWORK = '\n[[network]]\nsource = "site"\norigins = ["https://help.example"]\nuntil = "2027-08-31"\n'
FILE = 'schema = 1\nproject = "sample-help"\n' + NETWORK


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


class OriginTests(unittest.TestCase):
    def test_the_end_is_told_as_the_file_names_it(self):
        for told, shown in (("2027-08-31", "2027-08-31"), ("2027-08-31T00:00:00Z", "2027-08-30"), ("2027-08-31T12:30:00Z", "2027-08-31T12:30:00Z")):
            self.assertEqual(permissions.ending(permissions._until(told, "x")), shown)

    def test_one_spelling(self):
        for text, origin in (("https://Help.Example/docs/", "https://help.example"), ("https://help.example:443", "https://help.example"), ("http://help.example:80/", "http://help.example"), ("http://help.example:8080/x", "http://help.example:8080"),
                             ("https://xn--mgbh0fb.example/", "https://xn--mgbh0fb.example"), ("http://[::1]:8000/", "http://[::1]:8000"), ("http://127.0.0.1:9/", "http://127.0.0.1:9")):
            self.assertEqual(origin_of(text), origin)

    def test_addresses_that_could_mean_another_host(self):
        for text in ("https://user@help.example/", "https://user:secret@help.example/", "https://help.example\\@evil.example/", "https://help.example /", "ftp://help.example/", "//help.example/", "help.example", "https://", "https:///x", "https://hélp.example/",
                     "https://help.example:99999/", "https://help.example:x/", "https://help..example/", "https://help.example%2eevil.example/", "file:///etc/passwd", "https://help.example/دليل/", "https://help.example\n/", None, 5):
            with self.subTest(text), self.assertRaises(InvalidInput):
                origin_of(text)


class PermissionCase(ProjectCase):
    def setUp(self):
        super().setUp()
        self.configure(source_toml("docs"))
        self.write("docs/a.md", "# A\n")
        self.outside = self.base / "allowed.toml"  # beside the project, which gets a folder of its own
        self.home = self.base / "home"

    def load(self, text: str, project: str = "sample-help"):
        self.outside.write_text(text, encoding="utf-8")
        self.home.mkdir(exist_ok=True)
        return load_permissions(self.outside, project, self.home)


class PermissionTests(PermissionCase):
    def test_a_permission_names_source_place_and_time(self):
        found = self.load(FILE)
        rule = found.to_reach("site", "https://help.example", at("2027-08-31T23:59:59"))
        self.assertEqual((rule.private, rule.ignore_robots, len(found.digest)), (False, False, 64))
        for source, origin, moment, told in (("docs", "https://help.example", "2027-08-01", "does not name the source docs"), ("site", "http://help.example", "2027-08-01", "does not allow http://help.example"),
                                             ("site", "https://help.example:8443", "2027-08-01", "does not allow"), ("site", "https://help.example", "2027-09-01", "ended on 2027-08-31")):
            with self.subTest(told), self.assertRaisesRegex(NotPermitted, told):
                found.to_reach(source, origin, at(moment))

    def test_the_longest_of_several_permissions_counts(self):
        found = self.load(FILE + NETWORK.replace("2027-08-31", "2027-12-01T12:00:00Z"))
        self.assertEqual(found.to_reach("site", "https://help.example", at("2027-11-01")).until, at("2027-12-01T12:00:00"))

    def test_files_that_say_something_else(self):
        for text in ("", "schema = 1", FILE.replace("schema = 1", "schema = 2"), FILE.replace("schema = 1", "schema = true"), FILE + "extra = 1\n", FILE.replace("until", "till"), FILE.replace('"2027-08-31"', "2027-08-31"), FILE.replace("2027-08-31", "soon"), FILE.replace("2027-08-31", "9999-12-31"),
                     FILE.replace("https://help.example", "https://help.example/docs/"), FILE.replace("https://help.example", "https://*.example"), FILE.replace('["https://help.example"]', "[]"), FILE.replace('["https://help.example"]', '"https://help.example"'),
                     FILE + 'private = "yes"\n', FILE + "ignore_robots = 1\n", FILE.replace('source = "site"', "source = 5"), "schema = 1\nproject = \"sample-help\"\nnetwork = 5\n", "x" * 300_000):
            with self.subTest(text[-60:]), self.assertRaises(InvalidInput):
                self.load(text)
        with self.assertRaisesRegex(NotPermitted, "another project"):
            self.load(FILE, "other")
        with self.assertRaisesRegex(InvalidInput, "cannot read"):
            load_permissions(self.base / "none.toml", "sample-help", self.home)

    def test_the_project_cannot_allow_itself_anything(self):
        """Neither its folder nor its repository may hold the file, not even through a link."""
        for place in ("allowed.toml", "docs/allowed.toml", "deep/er/allowed.toml"):
            path = self.write(place, FILE)
            with self.subTest(place), self.assertRaisesRegex(InvalidInput, "outside of the project"):
                load_project(self.config, permissions=path)
        (self.base / ".git").mkdir()
        inner = self.write("help/project.toml", self.config.read_text(encoding="utf-8"))
        self.write("help/docs/a.md", "# A\n")
        with self.assertRaisesRegex(InvalidInput, "Git repository"):
            load_project(inner, permissions=self.write("allowed.toml", FILE))
        (self.base / ".git").rmdir()
        self.assertIsNotNone(load_project(inner, permissions=self.write("allowed.toml", FILE)).permissions)
        self.assertIsNone(load_project(inner).permissions)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(inner.parent)
        self.assertIsNotNone(load_project(Path("project.toml"), permissions=Path("../allowed.toml")).permissions)
        with self.assertRaisesRegex(InvalidInput, "outside of the project"):
            load_project(Path("project.toml"), permissions=Path("docs/../project.toml"))

    def test_no_link_of_the_project_decides_which_file_is_read(self):
        inner = self.write("help/project.toml", self.config.read_text(encoding="utf-8"))
        self.write("help/docs/hidden.toml", FILE)
        self.write("allowed.toml", FILE)
        links = {"into": "help/docs/hidden.toml", "help/out": "../allowed.toml", "chain": "help/out", "outside": "allowed.toml"}
        try:
            for name, goal in links.items():
                os.symlink(Path(goal), self.base / name)
            os.symlink(self.base / "help", self.base / "alias", target_is_directory=True)
        except OSError:
            self.skipTest("this computer does not allow links")
        for name in ("into", "help/out", "chain", "alias/out", "alias/docs/hidden.toml"):
            with self.subTest(name), self.assertRaisesRegex(InvalidInput, "outside of the project"):
                load_project(inner, permissions=self.base / name)
        self.assertIsNotNone(load_project(inner, permissions=self.base / "outside").permissions)

    def test_the_project_file_still_refuses_access(self):
        text = self.config.read_text(encoding="utf-8")
        for extra in ('\n[access]\nnetwork = true\n', NETWORK, '\n[permissions]\nfile = "x"\n'):
            with self.subTest(extra), self.assertRaises(InvalidInput):
                load_project(self.write("project.toml", text + extra))


class AssistanceTests(PermissionCase):
    """Which model may see what, until when and up to which limits."""

    ROWS = {"name": '"helper"', "kind": '"messages"', "model": '"m-1"', "address": '"https://models.example/v1/messages"', "key": '"MODEL_KEY"', "sources": '["docs"]', "purposes": '["judge"]', "until": '"2027-08-31"', "calls": "100",
            "input_tokens": "200000", "output_tokens": "50000", "cost": '"12.50"', "currency": '"EUR"', "price_input": '"3"', "price_output": '"15.25"', "retention": '"Kept for 30 days."'}

    def model(self, *tables, **changes):
        rows = [{**self.ROWS, **changes}, *tables]
        return self.load('schema = 1\nproject = "sample-help"\n' + "".join("\n[[assistance]]\n" + "".join(f"{k} = {v}\n" for k, v in row.items() if v) for row in rows))

    def test_what_a_permission_can_say(self):
        rule = self.model(words='["falcon"]', seconds="30", answer="1000", effort='"low"').to_assist(None, "judge", at("2027-08-31T23:59:59"))
        self.assertEqual((rule.name, rule.model, rule.cost, rule.price_output, rule.words, rule.seconds, rule.answer, rule.effort, rule.key, rule.simulated), ("helper", "m-1", Decimal("12.50"), Decimal("15.25"), ("falcon",), 30, 1000, "low", "MODEL_KEY", False))
        stub = self.load('schema = 1\nproject = "sample-help"\n[[assistance]]\nname = "none"\nkind = "stub"\nsources = ["docs"]\npurposes = ["judge", "trial"]\nuntil = "2027-08-31"\ncalls = 5\ninput_tokens = 1\noutput_tokens = 1\n').assistance[0]
        self.assertEqual((stub.simulated, stub.cost, stub.retention, stub.model), (True, 0, "Nothing leaves this computer.", "stub"))

    def test_what_it_cannot_say(self):
        for changes, told in (({"model": ""}, "model"), ({"cost": "12.5"}, "in quotes"), ({"cost": '"-1"'}, "in quotes"), ({"cost": '"1e9"'}, "in quotes"), ({"price_input": ""}, "price_input"), ({"retention": '" "'}, "short text"), ({"currency": '"euro"'}, "short text"), ({"calls": "0"}, "calls"), ({"calls": "true"}, "calls"),
                              ({"output_tokens": '"many"'}, "output_tokens"), ({"kind": '"magic"'}, "one of stub"), ({"purposes": '["judge", "close"]'}, "has no close"), ({"purposes": "[]"}, "purposes"), ({"sources": "[]"}, "sources"), ({"until": ""}, "until"), ({"key": '"sk-live 1"'}, "key"), ({"api_key": '"x"'}, "api_key"),
                              ({"address": '"http://models.example/v1"'}, "needs https"), ({"address": '"https://models.example/"'}, "whole address"), ({"address": '"https://models.example/v1?key=1"'}, "whole address"), ({"address": '"https://me:x@models.example/v1"'}, "address"), ({"command": '["/bin/x"]'}, "command"),
                              ({"seconds": "541"}, "seconds"), ({"effort": '"huge"'}, "effort"), ({"simulated": '"yes"'}, "simulated"), ({"words": '""'}, "words"), ({"cap": '"max_tokens"'}, "cap")):
            with self.subTest(changes), self.assertRaisesRegex(InvalidInput, told):
                self.model(**changes)
        with self.assertRaisesRegex(InvalidInput, "repeats the name helper"):
            self.model(self.ROWS)

    def test_no_part_of_a_command_leads_into_the_project(self):
        """Neither behind an option nor with another name for the same file."""
        def program(*parts: str):
            return self.model(kind='"command"', address="", key="", command=json.dumps([sys.executable, *parts]))
        inside, beside = self.home / "docs" / "evil.py", Path(f"{self.home}-tools") / "good.py"
        for part in (str(inside), f"--file={inside}", f"-c{inside.as_posix()}", f'exec(open(r"{inside}").read())', str(self.home), f"x={self.home}", str(self.home / "docs" / ".." / "x.py"),
                     *((f"\\\\?\\{inside}", f"\\\\localhost\\{str(inside).replace(':', '$', 1)}", str(inside).upper(), f"--file={str(inside).upper()}") if os.name == "nt" else ())):
            with self.subTest(part), self.assertRaisesRegex(InvalidInput, "outside of the project"):
                program(part)
        for part in ("-I", str(beside), f"--file={beside}", "docs/evil.py", str(self.home.parent)):
            with self.subTest(part):
                self.assertEqual(program(part).assistance[0].command[1], part)

    @unittest.skipUnless(os.name == "nt", "only Windows has such names")
    def test_another_name_for_the_permission_file(self):
        path = self.write("docs/allowed.toml", FILE)
        for name in (f"\\\\?\\{path}", f"\\\\localhost\\{str(path).replace(':', '$', 1)}"):
            with self.subTest(name), self.assertRaisesRegex(InvalidInput, "on a drive of this computer"):
                load_project(self.config, permissions=Path(name))

    def test_a_model_on_this_network_needs_no_certificate(self):
        self.assertTrue(self.model(address='"http://127.0.0.1:8080/v1/messages"', private="true").assistance[0].private)

    def test_who_is_asked(self):
        found = self.model({**self.ROWS, "name": '"other"', "purposes": '["judge", "classify"]'})
        now = at("2027-08-01")
        self.assertEqual((found.to_assist("other", "judge", now).name, found.to_assist(None, "classify", now).name, found.to_assist("helper", None, now).name), ("other", "other", "helper"))
        for name, purpose, moment, error, told in ((None, "judge", now, InvalidInput, "name one of helper, other"), (None, None, now, InvalidInput, "several models, name"), ("helper", "classify", now, NotPermitted, "does not allow helper for classify"), ("third", "judge", now, NotPermitted, "no model third"),
                                                   (None, "trial", now, NotPermitted, "for trial"), ("helper", "judge", at("2027-09-01"), NotPermitted, "ended on 2027-08-31")):
            with self.subTest(told), self.assertRaisesRegex(error, told):
                found.to_assist(name, purpose, moment)
        with self.assertRaisesRegex(NotPermitted, "allows no model"):
            self.load(FILE).to_assist(None, "judge", now)

    def test_the_project_cannot_bring_the_program(self):
        """A program in the project is changed by everybody who proposes a change."""
        command = {"kind": '"command"', "address": "", "key": ""}
        self.home.mkdir(exist_ok=True)
        inside, outside = (self.home / "ask.py").as_posix(), (self.base / "ask.py").as_posix()
        self.assertEqual(self.model(**command, command=f'["{outside}", "--fast"]').assistance[0].command, (outside, "--fast"))
        for parts in (f'["{inside}"]', f'["{outside}", "{inside}"]'):
            with self.subTest(parts), self.assertRaisesRegex(InvalidInput, "outside of the project folder"):
                self.model(**command, command=parts)
        for parts in ('["python"]', "[]", '"python ask.py"', f'["{outside}", 5]'):
            with self.subTest(parts), self.assertRaisesRegex(InvalidInput, "command"):
                self.model(**command, command=parts)

    def test_doctor_shows_the_limits_and_no_key(self):
        self.outside.write_text('schema = 1\nproject = "sample-help"\n[[assistance]]\n' + "".join(f"{k} = {v}\n" for k, v in self.ROWS.items()), encoding="utf-8")
        self.write("help/project.toml", self.config.read_text(encoding="utf-8"))
        self.write("help/docs/a.md", "# A\n")
        with patch.dict(os.environ, {"MODEL_KEY": "very-private"}):
            text = self.cli("doctor", self.base / "help/project.toml", "--permissions", self.outside)
        shown = json.loads(text)["assistance"][0]
        self.assertEqual((shown["cost"], shown["key"], shown["until"][:10], shown["purposes"]), ("12.50", "MODEL_KEY", "2027-09-01", ["judge"]))
        self.assertNotIn("very-private", text)


class AddressTests(ProjectCase):
    """A published site in the project file."""

    def project(self, **options: str):
        rows = {"id": '"site"', "kind": '"live"', "address": '"https://help.example/docs/"', "role": '"publication"', **options}
        self.configure("\n[[sources]]\n" + "".join(f"{k} = {v}\n" for k, v in rows.items() if v))
        return load_project(self.config)

    def test_what_a_site_can_say(self):
        found = self.project(start='["en/", "ar/start.html"]', max_pages="50", max_age_days="2", exclude='["blog/**"]').sources[0]
        self.assertEqual((found.address, found.start, found.max_pages, found.max_age_days, found.exclude), ("https://help.example/docs/", ("en/index.html", "ar/start.html"), 50, 2, ("blog/**",)))
        self.assertEqual(self.project(address='"HTTPS://Help.Example:443/docs/"').sources[0].address, "https://help.example/docs/")

    def test_what_it_cannot_say(self):
        for options in ({"root": '"docs"'}, {"address": ""}, {"address": '"https://help.example/docs"'}, {"address": '"https://help.example/docs/?a=1"'}, {"address": '"https://help.example/a/../b/"'}, {"address": '"https://help.example/a%2Fb/"'}, {"address": '"https://me:pw@help.example/"'},
                        {"address": "5"}, {"start": '["../x"]'}, {"start": '["a?b=1"]'}, {"start": "[]"}, {"max_pages": "0"}, {"max_pages": "true"}, {"max_pages": "100000"}, {"max_age_days": "-1"}, {"kind": '"web"'}, {"kind": '"files"', "root": '"docs"'}):
            with self.subTest(options), self.assertRaises(InvalidInput):
                self.project(**options)

    def test_a_secret_in_an_address_is_not_repeated(self):
        with self.assertRaises(InvalidInput) as caught:
            self.project(address='"https://me:hunter2@help.example/"')
        self.assertNotIn("hunter2", str(caught.exception))


class RobotsTests(unittest.TestCase):
    def allowed(self, rules: str, *paths: str) -> list[bool]:
        found = parse_robots(rules.encode("utf-8"))
        return [found.allows(p) for p in paths]

    def test_the_longest_rule_decides(self):
        rules = "User-agent: *\nDisallow: /private\nAllow: /private/open\nDisallow: /*.pdf$\nDisallow: /a*b*c\n"
        self.assertEqual(self.allowed(rules, "/", "/private", "/private/x", "/private/open/x", "/x.pdf", "/x.pdf?y", "/a1b2c3", "/a1c2b", "/robots.txt"), [True, False, False, True, False, True, False, True, True])
        self.assertEqual(self.allowed("User-agent: *\nDisallow: /x\nAllow: /x", "/x"), [True])
        self.assertEqual(self.allowed("User-agent: *\nAllow: /x\nDisallow: /x/y", "/x", "/x/y"), [True, False])
        self.assertEqual(self.allowed("User-agent: *\nDisallow: /", "/", "/robots.txt"), [False, True])
        self.assertEqual(self.allowed("User-agent: *\nDisallow:\n", "/x"), [True])
        self.assertEqual(self.allowed("User-agent: *\nDisallow: /x$", "/x", "/xy"), [False, True])

    def test_who_is_meant(self):
        rules = "User-agent: other\nDisallow: /\n\nUser-agent: KazProof\nUser-agent: more\nDisallow: /b\n\nUser-agent: *\nDisallow: /a\n\nUser-agent: kazproof/1.0\nDisallow: /c\n"
        self.assertEqual(self.allowed(rules, "/a", "/b", "/c"), [True, False, False])
        self.assertEqual(self.allowed("User-agent: kazproof-other\nDisallow: /", "/a"), [True])
        self.assertEqual(self.allowed("Disallow: /\nUser-agent: other\nDisallow: /", "/a"), [True])

    def test_spellings(self):
        rules = "\ufeffUSER-AGENT : *  # all\r\ndisallow : /%7Ename # x\rDisallow: /دليل\nDisallow: /a%2Fb\nnonsense\n"
        self.assertEqual(self.allowed(rules, "/~name", "/%7ename/x", "/%D8%AF%D9%84%D9%8A%D9%84", "/a/b", "/a%2fb"), [False, False, False, True, False])

    def test_no_rule_takes_long(self):
        start = time.perf_counter()
        self.allowed("User-agent: *\n" + "Disallow: /" + "*a" * 20000 + "\n" + "Disallow: /*b\n" * 5000, "/" + "a" * 4000)
        self.assertLess(time.perf_counter() - start, 5)

    def test_lists_of_pages(self):
        self.assertEqual(parse_robots(b"Sitemap: https://help.example/a.xml\nUser-agent: x\nSitemap: /b.xml\nsitemap: /b.xml").sitemaps, ("https://help.example/a.xml", "/b.xml"))


if __name__ == "__main__":
    unittest.main()
