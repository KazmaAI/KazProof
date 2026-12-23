"""What the operator allows, where the file may lie and what a site asks programs to leave alone."""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from kazproof.domain.errors import InvalidInput, NotPermitted
from kazproof.permissions import load_permissions, origin_of
from kazproof.project import load_project
from kazproof.sources.robots import parse_robots
from support.project import ProjectCase, source_toml

NETWORK = '\n[[network]]\nsource = "site"\norigins = ["https://help.example"]\nuntil = "2027-08-31"\n'
FILE = 'schema = 1\nproject = "sample-help"\n' + NETWORK


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


class OriginTests(unittest.TestCase):
    def test_one_spelling(self):
        for text, origin in (("https://Help.Example/docs/", "https://help.example"), ("https://help.example:443", "https://help.example"), ("http://help.example:80/", "http://help.example"), ("http://help.example:8080/x", "http://help.example:8080"),
                             ("https://xn--mgbh0fb.example/", "https://xn--mgbh0fb.example"), ("http://[::1]:8000/", "http://[::1]:8000"), ("http://127.0.0.1:9/", "http://127.0.0.1:9")):
            self.assertEqual(origin_of(text), origin)

    def test_addresses_that_could_mean_another_host(self):
        for text in ("https://user@help.example/", "https://user:secret@help.example/", "https://help.example\\@evil.example/", "https://help.example /", "ftp://help.example/", "//help.example/", "help.example", "https://", "https:///x", "https://hélp.example/",
                     "https://help.example:99999/", "https://help.example:x/", "https://help..example/", "https://help.example%2eevil.example/", "file:///etc/passwd", "https://help.example/دليل/", "https://help.example\n/", None, 5):
            with self.subTest(text), self.assertRaises(InvalidInput):
                origin_of(text)


class PermissionTests(ProjectCase):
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

    def test_a_permission_names_source_place_and_time(self):
        found = self.load(FILE)
        rule = found.to_reach("site", "https://help.example", at("2027-08-31T23:59:59"))
        self.assertEqual((rule.private, rule.ignore_robots, len(found.digest)), (False, False, 64))
        for source, origin, moment, told in (("docs", "https://help.example", "2027-08-01", "does not name the source docs"), ("site", "http://help.example", "2027-08-01", "does not allow http://help.example"),
                                             ("site", "https://help.example:8443", "2027-08-01", "does not allow"), ("site", "https://help.example", "2027-09-01", "ended on 2027-09-01")):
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
