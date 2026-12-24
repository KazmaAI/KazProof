"""Published sites: what is asked, what may be asked and what stays a gap. Every server runs on this computer."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import gzip
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from kazproof.app.auditing import audit
from kazproof.app.baselines import freeze
from kazproof.app.capture import snapshot
from kazproof.app.reporting import report
from kazproof.app.workspace import open_store
from kazproof.domain.errors import Incomplete, InvalidInput, NotPermitted
from kazproof.evidence.links import PAIRED
from kazproof.evidence.points import Examined
from kazproof.evidence.rendered import Rendered
from kazproof.evidence.view import View
from kazproof.project import Source, load_project
from kazproof.sources import fetch, files, live
from kazproof.sources.address import Place, decoded
from kazproof.sources.live import Answer
from kazproof.sources.manifest import Manifest, diff
from support.project import ProjectCase, source_toml
from support.rich import transcribed
from support.web import HTML, Web, moved, page

NOW = datetime(2027, 7, 2, tzinfo=timezone.utc)
SITEMAP = '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{}</urlset>'


class Pages:
    """Answers from a table, without any connection. What is not in it does not exist."""

    def __init__(self, pages: dict, base: str = "/"):
        self.pages, self.base, self.asked = pages, base, []

    def ask(self, target: str, *, language: str = "", limit: int) -> Answer:
        self.asked.append(target)
        found = self.pages.get(target, 404)
        if callable(found):
            found = found(language)
        if isinstance(found, int):
            return Answer(found, failure="" if found else "no complete answer")
        if isinstance(found, Answer):
            return found
        status, headers, body = found if isinstance(found, tuple) else (200, HTML, found)
        body = body.encode("utf-8") if isinstance(body, str) else body
        return Answer(status, {k.casefold(): v for k, v in headers.items()}, too_large=True) if len(body) > limit else Answer(status, {k.casefold(): v for k, v in headers.items()}, body)


class LiveCase(unittest.TestCase):
    def source(self, **options) -> Source:
        return Source("site", "live", Path("."), "publication", **{"address": "https://help.example/", **options})

    def read(self, pages: dict, wanted: dict[str, bool] | None = None, last: Manifest | None = None, languages=("en", "ar"), **options) -> Manifest:
        extra = {k: options.pop(k) for k in ("since", "ignore_robots", "clock") if k in options}
        self.blobs, self.client = getattr(self, "blobs", {}), Pages(pages)

        def keep(data: bytes) -> str:
            from kazproof.domain.wire import digest_bytes
            self.blobs[digest_bytes(data)] = data
            return digest_bytes(data)
        found = live.capture(self.source(**options), "en", keep, self.client, wanted=lambda _: wanted or {}, last=last, others=languages, **extra)
        self.assertEqual(Manifest.decode(found.encode()), found)
        return found

    def states(self, found: Manifest) -> dict[str, str]:
        return {e.path: e.status for e in found.entries}

    def gaps(self, found: Manifest) -> list[tuple[str, str]]:
        return [(g.subject, g.reason) for g in found.gaps]


HOME = page("Help", '<p>Welcome.</p><a href="/guide">Guide</a> <a href="https://other.example/x">Other</a> <a href="mailto:a@example.com">Mail</a>')
GUIDE = page("Guide", '<p>Records are kept for 30 days.</p><a href="/">Home</a>')
SITE = {"/": HOME, "/guide": GUIDE}


class CrawlTests(LiveCase):
    def test_a_site_is_read_from_link_to_link(self):
        found = self.read(SITE)
        self.assertEqual(self.states(found), {"guide": "captured", "index.html": "captured"})
        self.assertEqual((found.completeness, found.gaps, found.redirects), ("complete", (), {}))
        self.assertEqual({e.media_type for e in found.entries}, {"text/html"})
        self.assertFalse([x for x in self.client.asked if "other" in x])

    def test_the_same_site_gives_the_same_capture(self):
        self.assertEqual(self.read(SITE).encode(), self.read(SITE).encode())

    def test_only_the_folder_of_the_address_is_read(self):
        pages = {"/docs/": page("Docs", '<a href="a/">A</a> <a href="/shop/">Shop</a> <a href="/shop/cart">Cart</a> <a href="../blog/">Blog</a> <a href="/docs/b.html">B</a>'), "/docs/a/": page("A", '<a href="../c">C</a>'), "/docs/b.html": page("B", "x"), "/docs/c": page("C", "x"), "/shop/": page("Shop", "x")}
        found = self.read(pages, address="https://help.example/docs/")
        self.assertEqual(sorted(self.states(found)), ["a/index.html", "b.html", "c", "index.html"])
        self.assertEqual(found.absent, ())
        self.assertFalse([x for x in self.client.asked if not x.startswith("/docs/") and x not in ("/robots.txt", "/sitemap.xml")])

    def test_linked_files_that_have_a_reader(self):
        """Readers of a site open its PDF files as well. An archive says nothing."""
        pages = {"/": page("Help", '<a href="/guide.pdf">Guide</a> <a href="/all.zip">All</a> <a href="/gone.pdf">Old</a>'), "/guide.pdf": (200, {"content-type": "application/pdf"}, "%PDF")}
        with transcribed():
            found = self.read(pages)
        self.assertEqual({e.path: e.media_type for e in found.entries}, {"guide.pdf": "application/pdf", "index.html": "text/html"})
        self.assertEqual(({i.path: i.rule for i in found.ignored}, found.absent), ({"all.zip": "no page"}, ("gone.pdf",)))

    def test_a_folder_in_another_alphabet(self):
        """Links spell it as they like."""
        base = "/%D8%AF%D9%84%D9%8A%D9%84/"
        pages = {base: page("دليل", '<a href="/دليل/a">A</a><a href="/%d8%af%d9%84%d9%8a%d9%84/b">B</a>', "ar"), base + "a": page("A", "x"), base + "b": page("B", "x")}
        for address in (f"https://help.example{base}", f"https://help.example{base.lower()}"):
            self.assertEqual(sorted(self.states(self.read(pages, address=address))), ["a", "b", "index.html"])

    def test_lists_of_pages(self):
        pages = {**SITE, "/robots.txt": (200, {}, "User-agent: *\nDisallow: /private\nSitemap: https://help.example/maps.xml\nSitemap: https://other.example/maps.xml"),
                 "/maps.xml": (200, {}, '<sitemapindex><sitemap><loc>https://help.example/one.xml</loc></sitemap><sitemap><loc>/gone.xml</loc></sitemap></sitemapindex>'),
                 "/one.xml": (200, {}, SITEMAP.format("<url><loc>https://help.example/alone</loc></url><url><loc>https://help.example/private</loc></url>")), "/alone": page("Alone", "x")}
        found = self.read(pages)
        self.assertEqual(self.states(found), {"alone": "captured", "guide": "captured", "index.html": "captured", "maps.xml": "captured", "one.xml": "captured", "private": "denied"})
        self.assertEqual(self.gaps(found), [("gone.xml", "unreadable"), ("private", "denied")])
        self.assertNotIn("/private", self.client.asked)

    def test_a_list_that_nobody_announced_can_be_missing_or_broken(self):
        self.assertEqual(self.gaps(self.read({**SITE, "/sitemap.xml": (200, {}, "<html>")})), [])
        self.assertEqual(self.states(self.read({**SITE, "/sitemap.xml": (200, {}, SITEMAP.format("<url><loc>https://help.example/b</loc></url>")), "/b": page("B", "b")}))["b"], "captured")

    def test_what_the_project_expects_is_asked_for(self):
        found = self.read({**SITE, "/lost/": page("Lost", "x")}, {"lost/index.html": True, "gone.html": True})
        self.assertEqual(self.states(found)["lost/index.html"], "captured")
        self.assertIn("gone.html", found.absent)
        self.assertEqual(found.completeness, "complete")  # That it is missing is known for sure.

    def test_rules_of_the_project(self):
        pages = {"/": page("Help", '<a href="/a.html">A</a><a href="/old/b.html">B</a><a href="/logo.png">Logo</a><a href="/file.zip">File</a>'), "/a.html": page("A", "x"), "/old/b.html": page("B", "x"), "/logo.png": (200, {"Content-Type": "image/png"}, b"\x89PNG\0")}
        found = self.read(pages, exclude=("old/**",))
        self.assertEqual(sorted(self.states(found)), ["a.html", "index.html"])
        self.assertEqual({i.path: i.rule for i in found.ignored}, {"old/b.html": "old/**", "logo.png": "no page", "file.zip": "no page"})
        self.assertEqual(self.states(self.read(pages, include=("**", "*.png")))["logo.png"], "binary")
        found = self.read(pages, include=("index.html", "old/**"))
        self.assertEqual((sorted(self.states(found)), {i.rule for i in found.ignored}), (["index.html", "old/b.html"], {"not included"}))

    def test_other_ways_to_name_a_page(self):
        head = '<link rel="alternate" hreflang="ar" href="/ar/"><link rel="next" href="/two"><link rel="alternate" type="application/rss+xml" href="/feed"><meta http-equiv="Refresh" content="5; URL=\'/new\'"><meta name="x" content="url=/none">'
        found = self.read({"/": page("Help", '<map><area href="/part"></map>', head=head), **{x: page(x, x) for x in ("/ar/", "/two", "/new", "/part", "/feed", "/none")}})
        self.assertEqual(sorted(self.states(found)), ["ar/index.html", "index.html", "new", "part", "two"])

    def test_lists_are_read_once_and_only_where_it_is_allowed(self):
        rules = "User-agent: *\nDisallow: /closed\nSitemap: /maps.xml\nSitemap: https://other.example/two.xml\nSitemap: /closed.xml\nSitemap: /maps.xml?all=1"
        self.read({**SITE, "/robots.txt": (200, {}, rules), "/maps.xml": (200, {}, "<sitemapindex><sitemap><loc>/maps.xml</loc></sitemap><sitemap><loc>/a.xml</loc></sitemap><sitemap><loc>/a.xml</loc></sitemap></sitemapindex>"), "/a.xml": (200, {}, SITEMAP.format(""))})
        self.assertEqual([x for x in self.client.asked if x.endswith(".xml") or "?" in x], ["/maps.xml", "/a.xml"])

    def test_another_address_is_another_site(self):
        first = self.read({**SITE, "/old": page("Old", "x"), "/": page("Help", '<a href="/old">Old</a>')})
        found = self.read({"/docs/": page("Docs", "x")}, last=first, address="https://help.example/docs/")
        self.assertEqual((self.states(found), found.absent), ({"index.html": "captured"}, ()))
        self.assertNotIn("/docs/old", self.client.asked)

    def test_style_sheets_and_what_they_import(self):
        pages = {"/": page("Help", "x", head='<link rel="stylesheet" href="/css/a.css?v=3">'), "/css/a.css": (200, {"Content-Type": "text/css"}, '@import "b.css"; p { color: red }'), "/css/b.css": (200, {"Content-Type": "text/css"}, ".x { display: none }")}
        found = self.read(pages)
        self.assertEqual(sorted(self.states(found)), ["css/a.css", "css/b.css", "index.html"])
        self.assertEqual(found.completeness, "complete")

    def test_addresses_in_every_spelling(self):
        pages = {"/": page("Help", '<a href="/%D8%AF%D9%84%D9%8A%D9%84/">Arabic</a><a href="/دليل/">Again</a><a href="/a%20b.html">Space</a><a href="/x/%2e%2e/%2e%2e/etc">Up</a><a href="/a%2Fb">Slash</a><a href="/HELP.example">Name</a><a href="HTTPS://HELP.EXAMPLE:443/port#part">Host</a><a href="/a//b">Empty</a><a href="https://help.example:8443/other">Port</a>'),
                 "/%D8%AF%D9%84%D9%8A%D9%84/": page("دليل", "x", "ar"), "/a%20b.html": page("Space", "x"), "/port": page("Port", "x")}
        found = self.read(pages)
        self.assertEqual(sorted(self.states(found)), ["a b.html", "index.html", "port", "دليل/index.html"])
        self.assertEqual({i.path: i.rule for i in found.ignored}, {x: "no usable address" for x in ("/a%2Fb", "/a//b", "/x/%2e%2e/%2e%2e/etc")})
        self.assertEqual(found.absent, ("HELP.example",))
        self.assertFalse({"/a/b", "/other", "/a%2Fb"} & set(self.client.asked))


class RedirectTests(LiveCase):
    def test_a_redirect_is_no_page(self):
        pages = {**SITE, "/old": moved("/guide"), "/away": moved("https://other.example/x?token=1", 301), "/": page("Help", '<a href="/old">Old</a><a href="/away">Away</a>')}
        found = self.read(pages)
        self.assertEqual(self.states(found), {"guide": "captured", "index.html": "captured"})
        self.assertEqual(found.redirects, {"old": "guide", "away": "https://other.example/x"})
        self.assertEqual(found.completeness, "complete")  # Nobody expected these two.

    def test_an_expected_page_that_leads_elsewhere_is_a_gap(self):
        for goal in ("/guide", "https://other.example/x"):
            for status in (301, 302):
                found = self.read({**SITE, "/plans.html": moved(goal, status)}, {"plans.html": True})
                self.assertEqual(self.gaps(found), [("plans.html", "unavailable")])
                self.assertIn("leads readers to", found.gaps[0].detail)
        found = self.read({**SITE, "/plans.html": moved("/guide?part=2")}, {"plans.html": False})
        self.assertEqual((self.gaps(found), found.gaps[0].detail), ([("plans.html", "unavailable")], "the site leads readers to guide with a query, which was not asked"))
        self.assertEqual(self.gaps(self.read({**SITE, "/plans.html": moved("/guide")}, {"plans.html": False})), [])  # Another language can stand for it.

    def test_the_addresses_of_one_page_are_one_page(self):
        for expected, shown in (("guide.html", "/guide"), ("guide/index.html", "/guide"), ("guide.html", "/guide/"), ("guide/index.html", "/guide.html")):
            with self.subTest(expected=expected, shown=shown):
                found = self.read({"/": HOME, shown: GUIDE, Place("https://help.example/").target(expected): moved(shown, 308), "/guide" if shown != "/guide" else "/x": moved(shown, 308)}, {expected: True})
                self.assertEqual(sorted(self.states(found)), sorted([expected, "index.html"]))
                self.assertEqual(found.completeness, "complete")
                self.assertEqual(next(e.address for e in found.entries if e.path == expected), decoded(shown[1:]))
                self.assertEqual(found.leads(decoded(shown[1:])), expected)

    def test_a_page_under_several_addresses_counts_once(self):
        found = self.read({**SITE, "/guide/": GUIDE, "/guide.html": GUIDE, "/": page("Help", '<a href="/guide">1</a><a href="/guide/">2</a><a href="/guide.html">3</a>')})
        self.assertEqual(sorted(self.states(found)), ["guide/index.html", "index.html"])
        other = self.read({**SITE, "/guide/": page("Guides", "Another text."), "/": page("Help", '<a href="/guide">1</a><a href="/guide/">2</a>')})
        self.assertEqual(sorted(self.states(other)), ["guide", "guide/index.html", "index.html"])

    def test_a_page_keeps_its_name(self):
        first = self.read(SITE)
        later = {**SITE, "/guide/": GUIDE, "/": page("Help", '<a href="/guide/">1</a>')}
        self.assertEqual(sorted(self.states(self.read(later))), ["guide/index.html", "index.html"])
        found = self.read(later, last=first)
        self.assertEqual((sorted(self.states(found)), diff(first, found).removed), (["guide", "index.html"], ()))

    def test_a_circle(self):
        found = self.read({"/": page("Help", '<a href="/a">A</a>'), "/a": moved("/b"), "/b": moved("/a")})
        self.assertEqual(self.gaps(found), [("a", "unavailable"), ("b", "unavailable")])
        self.assertEqual(self.gaps(self.read({"/": page("Help", '<a href="/a">A</a>'), "/a": moved("/a")})), [("a", "unavailable")])

    def test_a_redirect_to_a_page_that_is_gone_or_closed(self):
        found = self.read({**SITE, "/a.html": moved("/gone"), "/b.html": moved("/inner"), "/inner": 403}, {"a.html": True, "b.html": True})
        self.assertIn("a.html", found.absent)
        self.assertEqual({k: v for k, v in self.states(found).items() if v != "captured"}, {"b.html": "denied", "inner": "denied"})

    def test_a_site_that_sends_missing_pages_to_its_first_one(self):
        class Home(dict):
            def get(self, key, default=None):
                return super().get(key) or (404 if key in ("/robots.txt", "/sitemap.xml") else moved("/"))
        found = self.read(Home(SITE), {"plans.html": True})
        self.assertEqual((list(found.absent), found.completeness), (["plans.html"], "complete"))

    def test_a_friendly_text_instead_of_a_missing_page(self):
        class Friendly(dict):
            text = ""

            def get(self, key, default=None):
                return super().get(key) or (404 if key in ("/robots.txt", "/sitemap.xml") else self.text)
        links = "".join(f"<a href='/{n}'>Part {n} of the handbook</a> " for n in range(8))
        for text, gone in (("<p>This page does not exist.</p><script>count()</script>", True), ("<p>لم يتم العثور على الصفحة.</p><script>count()</script>", True), ("<p>Look at the start page.</p>", True), (f"<nav>{links}</nav><script>show()</script>", False)):
            with self.subTest(text[:40]):
                site = Friendly(SITE)
                site.text = page("Help", text)
                found = self.read(site, {"plans.html": True})
                self.assertEqual("plans.html" in found.absent, gone)
                self.assertEqual(self.states(found).get("plans.html"), None if gone else "unavailable")
                self.assertEqual(self.states(found)["guide"], "captured")

    def test_the_first_page_can_lead_on(self):
        found = self.read({"/": moved("/en/"), "/en/": page("Help", "x")})
        self.assertEqual((self.states(found), found.completeness), ({"en/index.html": "captured"}, "complete"))
        with self.assertRaisesRegex(Incomplete, "leads readers to https://new.example/"):
            self.read({"/": moved("https://new.example/", 301)})

    def test_a_page_that_leads_elsewhere_for_now_is_not_gone(self):
        first = self.read(SITE)
        for status, state in ((302, "unavailable"), (301, None)):
            found = self.read({**SITE, "/guide": moved("/maintenance", status), "/maintenance": page("Maintenance", "Back soon.")}, last=first)
            self.assertEqual(self.states(found).get("guide"), state)
            self.assertEqual((diff(first, found).unknown, diff(first, found).removed), (("guide",), ()) if state else ((), ("guide",)))
            again = self.read({**SITE, "/guide": moved("/maintenance", status), "/maintenance": page("Maintenance", "Back soon.")}, last=found)
            self.assertEqual(again.encode(), found.encode())


class AccessTests(LiveCase):
    def test_pages_behind_a_sign_in(self):
        form = page("Welcome", '<form><input name="user"><input type="password" name="pass"></form>')
        for name, answer in (("status", 401), ("forbidden", 403), ("away", moved("https://login.example/start?back=1")), ("path", moved("https://help.example/account/login?next=/guide")), ("inside", moved("/signin")), ("form", form)):
            with self.subTest(name):
                found = self.read({**SITE, "/guide": answer, "/signin": page("Welcome", "Choose an account.")})
                self.assertEqual(self.states(found)["guide"], "denied")
                self.assertEqual(found.completeness, "partial")
        guide = page("Accounts", '<p>Read this before you sign in for the first time.</p>' + "<p>Many words explain how an account works and what you can do with it.</p>" * 8 + '<input type="password">')
        found = self.read({"/": page("Help", '<a href="/how-to-login">x</a><a href="/log-in">x</a>'), "/how-to-login": moved("/log-in/"), "/log-in": moved("/log-in/"), "/log-in/": guide})
        self.assertEqual(self.states(found)["log-in/index.html"], "captured")  # A guide about it is a page like any other.

    def test_a_page_that_is_closed_later_is_not_deleted(self):
        first = self.read(SITE)
        later = self.read({**SITE, "/guide": 403}, last=first)
        self.assertEqual((diff(first, later).unknown, diff(first, later).removed), (("guide",), ()))
        gone = self.read({"/": page("Help", "Welcome."), "/guide": 410}, last=first)
        self.assertEqual((diff(first, gone).unknown, diff(first, gone).removed, gone.completeness), ((), ("guide",), "complete"))
        after = self.read({"/": page("Help", "Welcome.")}, last=gone)
        self.assertEqual(after.encode(), gone.encode())
        self.assertNotIn("/guide", self.client.asked)

    def test_robots(self):
        rules = "User-agent: *\nDisallow: /guide"
        found = self.read({**SITE, "/robots.txt": (200, {}, rules)})
        self.assertEqual((self.states(found)["guide"], self.gaps(found)), ("denied", [("guide", "denied")]))
        self.assertNotIn("/guide", self.client.asked)
        found = self.read({**SITE, "/robots.txt": (200, {}, rules)}, ignore_robots=True)
        self.assertEqual((self.states(found)["guide"], found.policy["robots"]), ("captured", "ignored with permission"))
        self.assertNotIn("/robots.txt", self.client.asked)
        for answer in (500, 0, 429, moved("https://other.example/robots.txt"), moved("//["), moved("/robots.txt"), moved("")):
            with self.subTest(answer), self.assertRaisesRegex(Incomplete, "robots.txt"):
                self.read({**SITE, "/robots.txt": answer})
            self.assertEqual(set(self.client.asked), {"/robots.txt"})
        self.assertEqual(self.read({**SITE, "/robots.txt": moved("/r.txt"), "/r.txt": (200, {}, rules)}).completeness, "partial")
        self.assertEqual(self.read({**SITE, "/robots.txt": 403}).completeness, "complete")


class RenderingTests(LiveCase):
    def test_a_page_without_text_before_its_scripts(self):
        for body in ('<div id="root"></div><script src="/app.js"></script>', '<noscript>Turn on JavaScript, please.</noscript><div id="main"></div><script>x()</script>', '<noscript>You need to enable JavaScript to run this app.</noscript><div id="app"></div><script>x()</script>'):
            shell = f"<!doctype html><title>Help</title><body>{body}</body>"
            found = self.read({"/": shell, "/guide": shell}, {"guide": True})
            self.assertEqual(self.gaps(found), [("guide", "unrendered"), ("index.html", "unrendered")])
        self.assertEqual(self.read({**SITE, "/guide": page("Guide", '<p>Records are kept for 30 days.</p><script>x()</script><noscript>Turn on JavaScript for the search.</noscript>' + "<p>More text stands here, so the page can be read.</p>" * 3)}).completeness, "complete")

    def test_an_address_that_answers_in_several_languages(self):
        def guide(language: str):
            return 200, {**HTML, "Vary": "Accept-Encoding, Accept-Language"}, GUIDE if language != "ar" else page("دليل", "تُحفظ السجلات 30 يومًا.", "ar")
        found = self.read({**SITE, "/guide": guide})
        self.assertEqual(self.gaps(found), [("guide", "negotiated")])
        self.assertIn("only en was captured", found.gaps[0].detail)
        self.assertEqual(self.gaps(self.read({**SITE, "/guide": (200, {**HTML, "Vary": "Accept-Language"}, GUIDE)})), [])
        self.assertEqual(self.gaps(self.read({**SITE, "/guide": guide}, languages=("en",))), [])

    def test_pages_behind_a_query(self):
        links = '<a href="/guide?tab=2">Tab</a><a href="/guide?tab=3">Tab</a>'
        found = self.read({**SITE, "/": page("Help", links), "/guide?tab=2": GUIDE})
        self.assertEqual((sorted(self.states(found)), self.gaps(found)), (["guide", "index.html"], []))
        self.assertNotIn("/guide?tab=3", self.client.asked)
        found = self.read({**SITE, "/": page("Help", links), "/guide?tab=2": page("Guide", "Another text.")})
        self.assertEqual(self.gaps(found), [("guide", "query")])
        self.assertIn("?tab ", found.gaps[0].detail)

    def test_another_character_set(self):
        text = page("دليل", "تحفظ السجلات 30 يوما.", "ar")
        for headers, body in (({"Content-Type": "text/html; charset=windows-1256"}, text.encode("windows-1256")), ({"Content-Type": "text/html"}, text.replace("<head>", '<head><meta charset="windows-1256">').encode("windows-1256"))):
            found = self.read({**SITE, "/guide": (200, headers, body)})
            entry = next(e for e in found.entries if e.path == "guide")
            self.assertEqual(entry.detail, "converted from cp1256")
            self.assertIn("تحفظ السجلات", self.blobs[entry.blob].decode("utf-8"))
        wrong = next(e for e in self.read({**SITE, "/guide": (200, {"Content-Type": "text/html; charset=nothing"}, GUIDE)}).entries if e.path == "guide")
        self.assertEqual((wrong.status, wrong.detail), ("captured", ""))

    def test_a_text_with_binary_content(self):
        found = self.read({**SITE, "/guide": GUIDE.replace("30", "3\0")})
        self.assertEqual((self.states(found)["guide"], self.gaps(found)), ("unreadable", [("guide", "unreadable")]))

    def test_damaged_addresses(self):
        """In links, in the base of a page, in redirects and in lists of pages. The rest of the site is still read."""
        for bad in ("//[", "http://[x", "http://a:b/", "%ff", "../..//", "\\\\x", "javascript:x()", " ", "?", "//", "http:", "%2e%2e/%2e%2e/x"):
            with self.subTest(bad):
                pages = {"/": page("Help", f'<a href="{bad}">x</a><a href="/guide">Guide</a><a href="/old">Old</a>', head=f'<base href="{bad}">'), "/guide": GUIDE, "/old": moved(bad),
                         "/robots.txt": (200, {}, f"Sitemap: {bad}\nSitemap: /maps.xml"), "/maps.xml": (200, {}, SITEMAP.format(f"<url><loc>{bad}</loc></url><url><loc>/alone</loc></url>")), "/alone": page("Alone", "x")}
                self.assertLessEqual({"alone", "guide", "index.html"}, {e.path for e in self.read(pages).entries if e.status == "captured"})
                self.assertEqual(self.client.asked[0], "/robots.txt")

    def test_types_of_answers(self):
        pages = {"/": page("Help", '<a href="/a.md">A</a><a href="/b">B</a><a href="/c.html">C</a>'), "/a.md": (200, {"Content-Type": "text/plain"}, "# A\n"), "/b": (200, {"Content-Type": "application/xhtml+xml"}, GUIDE), "/c.html": (200, {}, GUIDE)}
        self.assertEqual({e.path: e.media_type for e in self.read(pages).entries}, {"a.md": "text/markdown", "b": "text/html", "c.html": "text/html", "index.html": "text/html"})
        found = self.read({"/": page("Help", '<a href="/a">A</a><a href="/f">F</a>'), "/a": (200, {}, "\n" + page("A", '<a href="/b">B</a>')), "/b": page("B", "x"), "/f": (200, {}, "no page")})
        self.assertEqual({e.path: e.media_type for e in found.entries}, {"a": "text/html", "b": "text/html", "f": "application/octet-stream", "index.html": "text/html"})


class LimitTests(LiveCase):
    LONG = {"/": page("Help", "".join(f'<a href="/p{n}">{n}</a>' for n in range(9))), **{f"/p{n}": page(f"P{n}", f"Text {n}.") for n in range(9)}}

    def test_a_sample_is_never_complete(self):
        found = self.read(self.LONG, max_pages=4)
        self.assertEqual((len(found.entries), found.completeness, self.gaps(found)), (4, "partial", [("*", "limit")]))
        self.assertIn("6 known addresses were not asked", found.gaps[0].detail)
        self.assertEqual(sum(i.rule.startswith("not asked") for i in found.ignored), 6)
        self.assertEqual(self.read(self.LONG, max_pages=10).completeness, "complete")

    def test_time_and_size(self):
        ticks = iter(range(0, 10 ** 6, 400))
        found = self.read(self.LONG, clock=lambda: next(ticks))
        self.assertIn("30 minutes", found.gaps[0].detail)
        with patch.object(live, "TOTAL", 500):
            self.assertIn("500 bytes", self.read(self.LONG).gaps[0].detail)
        self.assertEqual(self.states(self.read({**SITE, "/guide": page("Guide", "x" * 5000)}, max_file_bytes=2000)), {"guide": "too_large", "index.html": "captured"})

    def test_a_site_that_stops_answering(self):
        found = self.read({**self.LONG, **{f"/p{n}": 0 for n in range(1, 9)}})
        self.assertEqual(self.gaps(found)[0], ("*", "unavailable"))
        self.assertEqual(sum(e.status == "unavailable" for e in found.entries), 5)
        for answer in (0, 500, 404):
            with self.subTest(answer), self.assertRaises(Incomplete):
                self.read({"/": answer})

    def test_too_many_lists(self):
        many = "".join(f"<sitemap><loc>/s{n}.xml</loc></sitemap>" for n in range(60))
        found = self.read({**SITE, "/sitemap.xml": (200, {}, f"<sitemapindex>{many}</sitemapindex>"), **{f"/s{n}.xml": (200, {}, SITEMAP.format("")) for n in range(60)}})
        self.assertEqual(self.gaps(found), [("*", "limit")])

    def test_a_site_that_is_published_meanwhile(self):
        count = iter(range(9))
        found = self.read({**SITE, "/guide": lambda _: GUIDE if next(count) == 0 else page("Guide", "Records are kept for 14 days.")})
        self.assertEqual(self.gaps(found), [("guide", "changed_while_reading")])
        clock = iter(range(99))
        self.assertEqual(self.gaps(self.read({**SITE, "/guide": lambda _: page("Guide", f"Visitor {next(clock)}.")})), [])  # It is different every time.


class RetryTests(LiveCase):
    def test_a_capture_is_completed(self):
        shell = '<title>P0</title><div id="root"></div><script>x()</script>'
        broken = {**LimitTests.LONG, "/p0": shell, "/p3": 500, "/p4": 403}
        first = self.read(broken, max_pages=8)
        self.assertEqual(first.completeness, "partial")
        found = self.read({**LimitTests.LONG, "/p4": 403}, max_pages=8, last=first, since="2027-07-01T00:00:00Z")
        self.assertEqual({k: v for k, v in self.states(found).items() if v != "captured"}, {"p4": "denied"})
        self.assertEqual(self.gaps(found), [("p0", "unrendered"), ("p4", "denied")])  # What is known about a kept page stays known.
        self.assertEqual((len(found.entries), found.policy["since"]), (10, "2027-07-01T00:00:00Z"))
        self.assertFalse({"/p0", "/p1", "/p2"} & set(self.client.asked))
        found = replace(found, gaps=tuple(g for g in found.gaps if g.subject != "p0"))
        whole = self.read(LimitTests.LONG, last=found, since="2027-07-01T00:00:00Z")
        self.assertEqual((whole.completeness, set(self.client.asked) & {f"/p{n}" for n in range(9)}), ("complete", {"/p4"}))

    def test_a_page_that_is_back_is_found_by_a_page_that_was_down(self):
        """That it was gone is known from an earlier capture, and nobody asked for it in the one that is completed."""
        first = self.read({**SITE, "/guide": page("Guide", '<a href="/plans">Plans</a>'), "/plans": 404})
        self.assertEqual(first.absent, ("plans",))
        second = self.read({**SITE, "/guide": 500, "/plans": page("Plans", "x")}, last=first)
        self.assertEqual((second.absent, "/plans" in self.client.asked), (("plans",), False))
        found = self.read({**SITE, "/guide": page("Guide", '<a href="/plans">Plans</a>'), "/plans": page("Plans", "x")}, last=second, since="2027-07-01T00:00:00Z")
        self.assertEqual((self.states(found)["plans"], found.absent, found.completeness), ("captured", (), "complete"))

    def test_a_page_with_several_addresses_is_completed(self):
        pages = {**SITE, "/guide.html": GUIDE, "/down": 500, "/": page("Help", '<a href="/guide">1</a><a href="/guide.html">2</a><a href="/down">3</a>')}
        first = self.read(pages, {"guide.html": True})
        self.assertEqual(first.redirects, {"guide": "guide.html"})
        found = self.read({**pages, "/down": page("Down", '<a href="/guide">1</a>')}, {"guide.html": True}, last=first, since="2027-07-01T00:00:00Z")
        self.assertEqual((sorted(self.states(found)), found.redirects), (["down", "guide.html", "index.html"], {"guide": "guide.html"}))

    def test_a_page_that_changed_meanwhile_is_asked_again(self):
        count = iter(range(9))
        first = self.read({**SITE, "/guide": lambda _: GUIDE if next(count) == 0 else page("Guide", "Records are kept for 14 days.")})
        found = self.read({**SITE, "/guide": page("Guide", "Records are kept for 14 days.")}, last=first, since="2027-07-01T00:00:00Z")
        self.assertEqual(found.completeness, "complete")
        self.assertIn(b"14 days", self.blobs[next(e.blob for e in found.entries if e.path == "guide")])


class ConnectionTests(unittest.TestCase):
    """The reader itself against a real server on this computer."""

    def serve(self, pages: dict) -> Web:
        web = Web(pages)
        self.addCleanup(web.close)
        return web

    def client(self, web: Web, **options) -> fetch.Client:
        client = fetch.Client(web.address, private=True, pause=0, **options)
        self.addCleanup(client.close)
        return client

    def test_the_work_can_end_before_each_request(self):
        web = self.serve({"/a": "<p>One</p>"})
        left = [None, None]
        client = self.client(web, before=lambda: left.pop())
        for _ in range(2):
            self.assertEqual(client.ask("/a", limit=100).status, 200)
        with self.assertRaises(IndexError):
            client.ask("/a", limit=100)

    def test_an_ordinary_answer(self):
        web = self.serve({"/a": "<p>One</p>"})
        client = self.client(web)
        for _ in range(3):
            answer = client.ask("/a", language="ar", limit=100)
            self.assertEqual((answer.status, answer.body, answer.failure), (200, b"<p>One</p>", ""))
        told = web.requests[0][1]
        self.assertEqual({k: told[k] for k in ("user-agent", "accept-language", "accept-encoding", "host")}, {"user-agent": "KazProof", "accept-language": "ar", "accept-encoding": "identity", "host": web.address.partition("//")[2]})
        self.assertFalse({"cookie", "authorization", "referer", "from"} & told.keys())

    def test_cookies_and_redirects_are_not_followed(self):
        web = self.serve({"/a": (302, {"Location": "/b", "Set-Cookie": "x=1"}, b""), "/b": "B"})
        client = self.client(web)
        self.assertEqual((client.ask("/a", limit=10).status, client.ask("/b", limit=10).status, web.asked()), (302, 200, ["/a", "/b"]))
        self.assertNotIn("cookie", web.requests[1][1])

    def test_answers_that_are_not_complete(self):
        def short(handler):
            handler.send_response(200)
            handler.send_header("Content-Length", "100")
            handler.end_headers()
            handler.wfile.write(b"half")
            handler.close_connection = True

        def broken(handler):
            handler.send_response(200)
            handler.send_header("Transfer-Encoding", "chunked")
            handler.end_headers()
            handler.wfile.write(b"5\r\nhello\r\nff\r\nend")
            handler.close_connection = True

        def nothing(handler):
            handler.close_connection = True
        web = self.serve({"/short": short, "/broken": broken, "/nothing": nothing, "/ok": "fine"})
        client = self.client(web)
        for path in ("/short", "/broken", "/nothing"):
            with self.subTest(path):
                answer = client.ask(path, limit=1000)
                self.assertTrue(answer.failure)
                self.assertEqual(answer.body, b"")
                self.assertGreaterEqual(web.asked().count(path), 2)
        self.assertEqual(client.ask("/ok", limit=10).body, b"fine")

    def test_size_and_packing(self):
        pack = lambda data: (200, {"Content-Encoding": "gzip"}, data)  # noqa: E731
        web = self.serve({"/big": "x" * 5000, "/zip": pack(gzip.compress(b"small")), "/bomb": pack(gzip.compress(b"0" * 10 ** 6)), "/bad": pack(b"no gzip"), "/half": pack(gzip.compress(b"half of it")[:-6]), "/br": (200, {"Content-Encoding": "br"}, b"..")})
        client = self.client(web)
        self.assertTrue(client.ask("/big", limit=1000).too_large)
        self.assertEqual(len(client.ask("/big", limit=5000).body), 5000)
        self.assertEqual(client.ask("/zip", limit=1000).body, b"small")
        for path in ("/bomb", "/bad", "/half", "/br"):
            self.assertTrue(client.ask(path, limit=5000).failure, path)

    def test_a_busy_site_gets_one_more_chance(self):
        states = iter((503, 200))
        web = self.serve({"/a": lambda _: (next(states), {"Retry-After": "0"}, b"a"), "/b": (503, {"Retry-After": "3600"}, b""), "/c": (500, {}, b"")})
        client = self.client(web)
        self.assertEqual(client.ask("/a", limit=10).status, 200)
        self.assertIn("3600 seconds", client.ask("/b", limit=10).failure)
        self.assertEqual((client.ask("/c", limit=10).status, web.asked()), (500, ["/a", "/a", "/b", "/c"]))

    def test_an_endless_answer_ends(self):
        def drip(handler):
            handler.send_response(200)
            handler.end_headers()
            for _ in range(400):
                handler.wfile.write(b".")
                handler.wfile.flush()
                time.sleep(0.02)
        web = self.serve({"/drip": drip})
        with patch.object(fetch, "LONGEST", 0.3):
            start = time.monotonic()
            self.assertIn("no complete answer within", self.client(web).ask("/drip", limit=10 ** 6).failure)
            self.assertLess(time.monotonic() - start, 5)
        self.assertEqual(web.asked(), ["/drip"])  # A second attempt would only take as long again.

    def test_a_site_that_is_silent(self):
        with socket.create_server(("127.0.0.1", 0)) as server, patch.object(fetch, "WAIT", 0.2):
            client = fetch.Client(f"http://127.0.0.1:{server.getsockname()[1]}", private=True, pause=0)
            self.assertIn("no complete answer", client.ask("/", limit=10).failure)
        self.assertIn("no complete answer", client.ask("/", limit=10).failure)  # Nobody listens any more.

    def test_the_next_address_is_tried(self):
        web = self.serve({"/a": "a"})
        port = int(web.address.rpartition(":")[2])
        with patch.object(fetch.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.2" if sys.platform != "darwin" else "127.0.0.1", port)), (2, 1, 6, "", ("127.0.0.1", port))]):
            client = fetch.Client(f"http://help.example:{port}", private=True, pause=0)
        self.addCleanup(client.close)
        with patch.object(fetch, "WAIT", 0.5):
            self.assertEqual(client.ask("/a", limit=10).body, b"a")

    def test_no_proxy_of_this_computer_is_used(self):
        web, other = self.serve({"/a": "right"}), self.serve({"/a": "wrong"})
        with patch.dict("os.environ", {"http_proxy": other.address, "HTTP_PROXY": other.address, "ALL_PROXY": other.address}):
            self.assertEqual(self.client(web).ask("/a", limit=10).body, b"right")
        self.assertEqual(other.requests, [])

    def test_private_addresses_need_a_permission_of_their_own(self):
        web = self.serve({"/a": "a"})
        with self.assertRaisesRegex(NotPermitted, "private = true"):
            fetch.Client(web.address)
        self.assertEqual(web.requests, [])
        for address in ("127.0.0.1", "10.0.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "fe80::1%eth0", "fd00::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::", "::", "255.255.255.255",
                        "::127.0.0.1", "::ffff:0:127.0.0.1", "fec0::1", "ff02::1", "ff0e::1", "5f00::1", "2001:db8::1", "64:ff9b:1::808:808", "2001:0:4136:e378:8000:63bf:80ff:fffe"):
            self.assertFalse(fetch.public(address), address)
        for address in ("93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946", "64:ff9b::5db8:d822", "::ffff:93.184.216.34", "2002:5db8:d822::1"):
            self.assertTrue(fetch.public(address), address)

    def test_one_private_address_among_public_ones_is_enough_to_refuse(self):
        rows = [(2, 1, 6, "", ("93.184.216.34", 80)), (2, 1, 6, "", ("10.0.0.1", 80))]
        with patch.object(fetch.socket, "getaddrinfo", return_value=rows), self.assertRaisesRegex(NotPermitted, "10.0.0.1"):
            fetch.look_up("help.example", 80, False)
        with patch.object(fetch.socket, "getaddrinfo", return_value=[*rows[:1], (23, 1, 6, "", ("::1", 80, 0, 0))]):
            self.assertEqual(fetch.look_up("help.example", 80, True), ("93.184.216.34", "::1"))
        with patch.object(fetch.socket, "getaddrinfo", side_effect=OSError), self.assertRaisesRegex(Incomplete, "has no address"):
            fetch.look_up("help.example", 80, False)

    def test_the_address_that_was_checked_is_the_one_that_is_asked(self):
        """The name leads to this computer once and elsewhere afterwards. The request must not follow it."""
        web = self.serve({"/a": "a"})
        port = int(web.address.rpartition(":")[2])
        with patch.object(fetch.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", port))]):
            client = fetch.Client(f"http://help.example:{port}", private=True, pause=0)
        self.addCleanup(client.close)
        with patch.object(fetch.socket, "getaddrinfo", side_effect=lambda host, *_, **__: [(2, 1, 6, "", (host, port))] if host == "127.0.0.1" else self.fail(f"{host} was looked up again")):
            self.assertEqual(client.ask("/a", limit=10).body, b"a")
        self.assertEqual(web.requests[0][1]["host"], f"help.example:{port}")

    def test_an_encrypted_site_needs_a_valid_certificate(self):
        """Without a certificate that this computer trusts, nothing is asked. The name that is checked is the one of the address."""
        with patch.object(fetch.socket, "getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            client = fetch.Client("https://help.example", private=True, pause=0)
        self.assertTrue(client.context.check_hostname)
        self.assertEqual(client.context.verify_mode, fetch.ssl.CERT_REQUIRED)
        names = []

        def refuse(sock, server_hostname=None, **options):
            names.append((server_hostname, options.get("suppress_ragged_eofs")))
            error = fetch.ssl.SSLCertVerificationError(1, "refused")
            error.verify_message = "self-signed certificate"
            raise error
        with socket.create_server(("127.0.0.1", 0)) as server, patch.object(client, "port", server.getsockname()[1]), patch.object(client.context, "wrap_socket", refuse):
            answer = client.ask("/", limit=10)
        self.assertEqual((answer.failure, set(names)), ("the certificate of help.example is not valid: self-signed certificate", {("help.example", False)}))


class ShownTests(LiveCase):
    """Links in captured pages lead where they led readers."""

    def shown(self, pages: dict, wanted: dict | None = None) -> Rendered:
        found = self.read(pages, wanted)
        return Rendered(View("source:site", "snapshot:site", found, self.blobs.__getitem__), "/")

    def test_links_start_from_the_address_that_readers_had(self):
        pages = {"/": page("Help", '<a href="/a/guide">Guide</a>'), "/a/guide/": 404, "/a/guide/index.html": 404, "/a/guide": page("Guide", '<a href="next">Next</a>'), "/a/next": page("Next", "x")}
        pages["/a/guide/"] = moved("/a/guide", 301)
        found = self.shown(pages, {"a/guide/index.html": True})
        self.assertEqual(found.resolve("a/guide/index.html", "next"), ("a/next", ""))  # From the file name it would be a/guide/next.
        self.assertEqual(found.resolve("index.html", "/a/guide#top"), ("a/guide/index.html", "top"))

    def test_links_follow_redirects(self):
        found = self.shown({**SITE, "/": page("Help", '<a href="/old">1</a><a href="/away">2</a><a href="/lost">3</a>'), "/old": moved("/older"), "/older": moved("/guide"), "/away": moved("https://other.example/")})
        self.assertEqual([found.resolve("index.html", x) for x in ("/old#a", "/away", "/lost")], [("guide", "a"), None, ("lost/index.html", "")])

    def test_links_obey_the_base_of_a_page(self):
        found = self.shown({"/": page("Help", '<a href="b/x">X</a>', head='<base href="/a/">'), "/a/b/x": page("X", '<a href="y">Y</a>', head='<base href="//[">')})
        self.assertEqual(found.resolve("index.html", "b/x"), ("a/b/x", ""))
        self.assertEqual(found.resolve("a/b/x", "y"), ("a/b/y/index.html", ""))


class LiveProjectCase(ProjectCase):
    """A project whose site is published by a server on this computer."""

    def setUp(self):
        super().setUp()
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        self.allowed = Path(outside.name) / "allowed.toml"
        self.web = Web({"/": moved("/en/"), "/en/": page("Help", '<p>All pages.</p><a href="/en/keep/">Keep</a>'), "/en/keep/": page("Keep", "<p>Records are kept for 30 days.</p>")})
        self.addCleanup(self.web.close)
        self.write("docs/en/index.md", "# Help\n\nAll pages.\n\n[Keep](keep.md)\n")
        self.write("docs/en/keep.md", "# Keep\n\nRecords are kept for 30 days.\n")
        self.project()
        self.permit()
        self.cli("init", self.config)
        pause = patch.object(fetch, "PAUSE", 0.0)
        pause.start()
        self.addCleanup(pause.stop)

    def project(self, extra: str = "", folder: str = "", more: str = "", sites: bool = True) -> None:
        site = f'\n[[sources]]\nid = "site"\nkind = "live"\naddress = "{self.web.address}/{folder}"\nrole = "publication"\n{extra}\n'
        ways = '\n[[sites]]\nid = "help"\nsource = "docs"\nrendered = "site"\npages = [{from = "{lang}/index.md", to = "{lang}/index.html"}, {from = "{lang}/{page}.md", to = "{lang}/{page}/index.html"}]\n'
        self.configure(source_toml("docs", extra='[sources.locales]\nen = ["en/**"]\nar = ["ar/**"]\n'), site, ways if sites else "", more)

    def permit(self, until: str = "", origin: str = "", extra: str = "private = true\n", source: str = "site") -> None:
        until = until or (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%d")
        self.allowed.write_text(f'schema = 1\nproject = "sample-help"\n\n[[network]]\nsource = "{source}"\norigins = ["{origin or self.web.address}"]\nuntil = "{until}"\n{extra}', encoding="utf-8")

    def gaps(self, found, source: str = "site") -> list[str]:
        return [g["reason"] for g in (found.diagnostics if hasattr(found, "diagnostics") else found["diagnostics"]) if g["source"] == source]

    def later(self, days: int):
        moment = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=days, minutes=-5)  # The captures of a test take some seconds.
        return lambda: moment


class PermittedTests(LiveProjectCase):
    def test_without_a_permission_nothing_is_asked(self):
        for command in ("snapshot", "audit", "watch", "site"):
            with self.subTest(command):
                found = self.run_json(command, self.config, code=3)
                self.assertEqual(found["completeness"], "partial")
        self.assertEqual([g["reason"] for x in self.result("snapshot", self.config, code=3)["sources"] for g in x["gaps"]], ["not_permitted"])
        self.assertEqual(self.web.requests, [])

    def test_with_a_permission_the_site_is_compared(self):
        found = self.run_json("snapshot", self.config, "--permissions", self.allowed)
        self.assertEqual(found["completeness"], "complete")
        self.cli("site", self.config, "--permissions", self.allowed)
        self.web.pages["/en/keep/"] = page("Keep", "<p>Records are kept for 14 days.</p>")
        told = self.cli("site", self.config, "--permissions", self.allowed, code=1)
        self.assertIn("“30” became “14”", told)

    def test_the_last_capture_stands_as_long_as_it_is_recent(self):
        self.cli("snapshot", self.config, "--permissions", self.allowed)
        self.assertRegex(self.cli("audit", self.config), r"(?m)^site was not read now, this is the capture of \d{4}-\d\d-\d\d$")  # Complete: that is today.
        self.assertEqual([x["source"] for x in self.result("watch", self.config, "--no-snapshot")["not_read"]], ["site"])
        self.assertNotIn("not_read", self.result("audit", self.config, "--permissions", self.allowed))
        asked = len(self.web.requests)
        self.assertIn("not read, the last capture stands", self.cli("snapshot", self.config, code=3))
        for days, gaps in ((7, []), (8, ["too_old"])):
            for reading in (True, False):
                found = audit(self.config, capture=reading, clock=self.later(days))
                self.assertEqual((self.gaps(found), found.completeness), (gaps, "partial" if gaps else "complete"), days)
        self.assertEqual(len(self.web.requests), asked)

    def test_a_site_that_is_read_again_is_as_new_as_that(self):
        """Nothing changed and nothing is compared again, but the capture is no longer the old one."""
        self.permit(until=(datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%d"))
        audit(self.config, permissions=self.allowed)
        again = snapshot(self.config, permissions=self.allowed, clock=self.later(6))
        self.assertFalse(any(x["changed"] for x in again.result["sources"]))
        found = audit(self.config, clock=self.later(12))
        self.assertEqual((self.gaps(found), found.result["not_read"][0]["captured"][:10]), ([], f"{datetime.now(timezone.utc) + timedelta(days=6, minutes=-5):%Y-%m-%d}"))
        self.assertTrue(self.result("watch", self.config)["quiet"])
        with open_store(load_project(self.config)) as store:
            self.assertEqual(len(store.captures("source:site")), 1)

    def test_a_clean_baseline_needs_a_recent_and_complete_capture(self):
        def reasons(days: int) -> list[str]:
            return [x["reason"] for x in freeze(self.config, clock=self.later(days)).result["blockers"] if "captur" in x["reason"] or "gaps" in x["reason"]]
        audit(self.config, permissions=self.allowed)
        self.assertEqual((reasons(7), reasons(8)), ([], ["published sites whose last capture is too old"]))
        self.web.pages["/en/keep/"] = (500, {}, b"")
        audit(self.config, permissions=self.allowed)
        self.assertEqual(reasons(1), ["sources with gaps"])

    def test_a_permission_that_does_not_fit_is_a_gap(self):
        self.cli("snapshot", self.config, "--permissions", self.allowed)
        asked = len(self.web.requests)
        for change, told in (({"until": "2020-01-01"}, "ended"), ({"origin": "https://help.example"}, "does not allow"), ({"source": "other"}, "does not name"), ({"extra": ""}, "private = true")):
            with self.subTest(told):
                self.permit(**change)
                found = self.run_json("audit", self.config, "--permissions", self.allowed, code=3)
                self.assertEqual(self.gaps(found), ["not_permitted"])
                self.assertIn(told, json.dumps(found))
        self.permit(extra="private = true\nunknown = 1\n")
        self.cli("audit", self.config, "--permissions", self.allowed, code=2)
        self.assertEqual(len(self.web.requests), asked)

    def test_a_permission_that_ends_later_is_checked_at_the_time_of_the_run(self):
        self.permit(until=(datetime.now(timezone.utc) + timedelta(days=20)).strftime("%Y-%m-%d"))
        self.assertEqual(snapshot(self.config, permissions=self.allowed, clock=self.later(10)).completeness, "complete")
        self.assertEqual(snapshot(self.config, permissions=self.allowed, clock=self.later(30)).completeness, "partial")

    def test_a_page_that_was_written_after_the_capture_is_not_missing(self):
        self.cli("snapshot", self.config, "--permissions", self.allowed)
        self.write("docs/en/plans.md", "# Plans\n\nEverybody can export records.\n")
        found = self.run_json("site", self.config, code=3)
        self.assertIn("nobody asked the site for it", json.dumps(found))
        self.assertEqual(found["status"], "ok")
        self.assertIn("plans.md", self.cli("site", self.config, "--permissions", self.allowed, code=1))

    def test_a_site_in_a_folder(self):
        """A link from the top of the host leads to the same page as one from the folder."""
        self.web.pages = {f"/help{k}": v for k, v in self.web.pages.items()}
        self.web.pages.update({"/help/": moved("/help/en/"), "/help/en/": page("Help", '<p>All pages.</p><a href="/help/en/keep/">Keep</a>')})
        self.project(folder="help/")
        self.cli("site", self.config, "--permissions", self.allowed)
        self.web.pages["/help/en/"] = page("Help", f'<p>All pages.</p><a href="{self.web.address}/help/en/lost/">Keep</a>')
        self.assertIn("en/lost/index.html", self.cli("site", self.config, "--permissions", self.allowed, code=1))

    def test_versions_that_the_project_expects_are_asked_for(self):
        """Nobody links to the Arabic page. A page that a fallback can stand for may lead readers elsewhere."""
        self.write("docs/en/plans.md", "# Plans\n\nEverybody can export records.\n")
        self.web.pages.update({"/en/plans/": page("Plans", "<p>Everybody can export records.</p>"), "/ar/keep/": page("الحفظ", "<p>تُحفظ السجلات 30 يومًا.</p>", "ar"), "/ar/plans/": moved("/en/plans/"), "/ar/": moved("/en/")})
        for source, ways, fallback, gaps in (("site", '{from = "{lang}/{page}/index.html", to = "{lang}/{page}/index.html"}', '{ar = "en"}', []), ("docs", '{from = "{lang}/{page}.md", to = "{lang}/{page}/index.html"}', '{ar = "en"}', []),
                                             ("docs", '{from = "{lang}/{page}.md", to = "{lang}/{page}/index.html"}', "", ["unavailable"])):
            with self.subTest(source=source, fallback=fallback):
                self.project(more=f'\n[[translations]]\nid = "versions"\nsource = "{source}"\nversions = "site"\npages = [{ways}]\n' + (f"fallback = {fallback}\n" if fallback else ""), sites=source == "site")
                found = self.run_json("snapshot", self.config, "--permissions", self.allowed, code=3 if gaps else 0)
                self.assertEqual([g["reason"] for x in found["result"]["sources"] for g in x["gaps"]], gaps)
                self.assertIn("/ar/keep/", self.web.asked())
                self.web.requests.clear()

    def test_the_history_names_the_permission_and_not_its_content(self):
        self.cli("snapshot", self.config, "--permissions", self.allowed)
        with open_store(load_project(self.config)) as store:
            reasons = [row[0] for row in store.db.execute("SELECT reason FROM event WHERE reason LIKE 'Captured site%'")]
        self.assertEqual(len(reasons), 1)
        self.assertRegex(reasons[0], r"^Captured site with the permissions [0-9a-f]{16}$")

    def test_what_the_doctor_shows(self):
        found = json.loads(self.cli("doctor", self.config, "--permissions", self.allowed))
        self.assertIn(self.web.address, json.dumps(found))
        self.assertEqual(self.web.requests, [])


class UnavailableTests(LiveProjectCase):
    def test_a_site_that_is_down_deletes_nothing(self):
        self.cli("audit", self.config, "--permissions", self.allowed)
        for answer in ((500, {}, b""), (302, {"Location": "https://login.example/"}, b"")):
            self.web.pages.update(dict.fromkeys(("/", "/en/", "/en/keep/"), answer))
            found = self.run_json("watch", self.config, "--permissions", self.allowed, code=3)
            self.assertEqual(self.gaps(found), ["source_unavailable"])
            self.assertEqual((found["status"], found["result"]["changes"]), ("ok", []))

    def test_an_expected_page_without_a_link_is_missing_and_an_unread_one_is_not(self):
        self.write("docs/en/plans.md", "# Plans\n\nEverybody can export records.\n")
        self.web.pages["/en/plans/"] = (403, {}, b"")
        closed = self.run_json("site", self.config, "--permissions", self.allowed, code=3)
        self.assertIn("denied", self.gaps(closed))
        self.assertNotIn("is not on the site", json.dumps(closed))
        del self.web.pages["/en/plans/"]
        gone = self.cli("site", self.config, "--permissions", self.allowed, code=1)
        self.assertIn("plans", gone)

    def test_a_partial_capture_never_becomes_complete_by_not_reading(self):
        self.web.pages["/en/keep/"] = (500, {}, b"")
        self.cli("snapshot", self.config, "--permissions", self.allowed, code=3)
        for command in (("audit",), ("watch",), ("site",), ("audit", "--no-snapshot"), ("watch", "--no-snapshot"), ("site", "--no-snapshot"), ("compare", "--no-snapshot")):
            with self.subTest(command):
                self.assertEqual(self.run_json(command[0], self.config, *command[1:], code=None)["completeness"], "partial")
        self.cli("audit", self.config, "--no-snapshot", code=3)

    def test_only_what_is_missing_is_asked_again(self):
        self.web.pages["/en/keep/"] = (500, {}, b"")
        self.cli("snapshot", self.config, "--permissions", self.allowed, code=3)
        self.web.pages["/en/keep/"] = page("Keep", "<p>Records are kept for 30 days.</p>")
        self.web.requests.clear()
        self.cli("snapshot", self.config, "--source", "site", "--retry", "--permissions", self.allowed)
        self.assertEqual({x for x in self.web.asked() if x.startswith("/en")}, {"/en/keep/"})
        self.cli("site", self.config)
        self.project('max_pages = 5')
        self.assertIn("without --retry", self.cli("snapshot", self.config, "--retry", "--permissions", self.allowed, code=2) + self.stderr)
        self.cli("snapshot", self.config, "--source", "docs", "--retry", code=2)

    def test_the_age_of_a_completed_capture_is_that_of_its_oldest_page(self):
        self.permit(until=(datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%d"))
        self.web.pages["/en/keep/"] = (500, {}, b"")
        snapshot(self.config, permissions=self.allowed)
        self.web.pages["/en/keep/"] = page("Keep", "<p>Records are kept for 30 days.</p>")
        found = snapshot(self.config, ["site"], permissions=self.allowed, retry=True, clock=self.later(5))
        self.assertEqual(found.completeness, "complete")
        self.assertEqual(self.gaps(audit(self.config, clock=self.later(9))), ["too_old"])
        shown = report(self.config, clock=self.later(9)).result["report"]
        self.assertEqual((shown["complete"], [(o["kind"], o["detail"], o["spot"]["source"]) for o in shown["open"] if o["kind"] == "gap"]), (False, [("gap", "too_old", "site")]))
        self.assertTrue(report(self.config, clock=self.later(6)).result["report"]["complete"], "the report was asked for earlier")
        with self.assertRaisesRegex(InvalidInput, "without --retry"):
            snapshot(self.config, ["site"], permissions=self.allowed, retry=True, clock=self.later(9))


class PartialFilesTests(ProjectCase):
    """The same rule for sources that are read from files. It was broken until live captures needed it."""

    def test_a_file_that_was_too_large_stays_a_gap(self):
        self.configure(source_toml("docs", extra="max_file_bytes = 1024"), source_toml("product", role="behavior"))
        self.write("docs/en/a.md", "# A\n\nRecords are kept for 30 days.\n")
        self.write("product/settings.toml", "keep_days = 30\n")
        self.write("claims.toml", 'schema = 1\n[[selectors]]\nid = "keep"\nsource = "product"\npath = "settings.toml"\nkey = "keep_days"\n[[claims]]\nid = "retention"\ntext = "Records are kept for 30 days."\nsubject = "retention"\noperator = "eq"\nvalue = 30\nunit = "day"\nevidence = ["keep"]\n[[claims.occurrences]]\nsource = "docs"\npath = "en/a.md"\n')
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.cli("claims", self.config, self.base / "claims.toml")
        self.cli("audit", self.config)
        self.cli("audit", self.config, "--no-snapshot")
        self.write("docs/en/b.md", "word " * 1000)
        for command in (("snapshot",), ("audit",), ("audit", "--no-snapshot"), ("watch", "--no-snapshot"), ("watch",)):
            with self.subTest(command):
                self.cli(command[0], self.config, *command[1:], code=3)

    @contextmanager
    def locked(self, *folders: str):
        """Folders that this account may not list any more."""
        scandir = os.scandir

        def refuse(path):
            if Path(path).as_posix().endswith(folders):
                raise PermissionError(13, "denied")
            return scandir(path)
        with patch.object(os, "scandir", refuse):
            yield

    def state(self) -> tuple[dict[str, str], dict[str, str]]:
        """Verdicts of the statements about pages and the status of their findings."""
        with open_store(load_project(self.config)) as store:
            places = {o.id: f"{o.source[7:]}/{o.path}" for o in store.heads("occurrence") if o.method in PAIRED and o.state != "removed"}
            return ({places[i]: d.verdict for d in store.heads("decision") if (i := d.occurrence.partition("@")[0]) in places}, {f.type.partition("/")[2]: f.status for f in store.heads("finding")})

    def outage(self, folders: tuple[str, ...], unknown: list[str]) -> None:
        """A locked folder makes statements unknown and clears no finding, step by step and with a full check."""
        before = self.state()
        for options in ((), ("--full",)):
            with self.subTest(folders=folders, options=options), self.locked(*folders):
                self.cli("watch", self.config, *options, code=None)
                verdicts, findings = self.state()
                self.assertEqual(sorted(k for k, v in verdicts.items() if v == "insufficient"), unknown)
                self.assertEqual((verdicts.keys(), findings), (before[0].keys(), before[1]))
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.state(), before)

    def test_a_locked_folder_of_a_site_clears_nothing(self):
        self.configure(source_toml("docs"), source_toml("site", kind="html"),
                       '\n[[sites]]\nid = "help"\nsource = "docs"\nrendered = "site"\npages = [{from = "{lang}/{page}.md", to = "{lang}/{page}/index.html"}]\n')
        self.write("docs/en/keep.md", "# Keep\n\nRecords are kept for 30 days.\n")
        self.write("docs/en/plans.md", "# Plans\n\nThere are two plans.\n")
        self.write("site/en/keep/index.html", page("Keep", "<p>Records are kept for 14 days.</p>"))
        self.write("site/en/plans/index.html", page("Plans", "<p>There are two plans.</p>"))
        self.write("site/en/old/index.html", page("Old", "<p>Old.</p>"))
        self.write("site/lists/sitemap.xml", "<urlset><url><loc>/en/keep/</loc></url><url><loc>/en/lost/</loc></url></urlset>")
        self.cli("init", self.config)
        self.cli("audit", self.config, code=1)
        self.assertEqual(self.state(), ({"docs/en/keep.md": "contradicted", "docs/en/plans.md": "supported", "site/en/old/index.html": "contradicted", "site/lists/sitemap.xml": "contradicted"},
                                        {"value": "open", "stray": "open", "index": "open"}))
        self.outage(("site/en/old",), ["site/en/old/index.html"])
        self.outage(("site/lists",), ["site/lists/sitemap.xml"])
        self.outage(("site/en/keep",), ["docs/en/keep.md"])
        self.outage(("docs/en",), sorted(self.state()[0]))
        with self.locked("site/en/old", "docs/en"):
            table = self.run_json("site", self.config, code=None)["result"]
            self.assertEqual({(x["page"], x["status"]) for x in table["pages"]}, {("docs/en/keep.md", "not proven"), ("docs/en/plans.md", "not proven"), ("site/en/old/index.html", "not proven"), ("site/lists/sitemap.xml", "not proven")})
        (self.base / "site/en/old/index.html").unlink()
        self.cli("watch", self.config, code=None)
        self.assertEqual((self.state()[0].get("site/en/old/index.html"), self.state()[1]["stray"]), (None, "awaiting_verification"))

    def test_a_page_is_compared_again_when_its_included_file_is_back(self):
        self.configure(source_toml("docs"), source_toml("site", kind="html"),
                       '\n[[sites]]\nid = "help"\nsource = "docs"\nrendered = "site"\npages = [{from = "{lang}/{page}.md", to = "{lang}/{page}/index.html"}]\nincludes = ["{{ include {path} }}"]\n')
        self.write("docs/en/keep.md", "# Keep\n\n{{ include parts/days.md }}\n")
        self.write("docs/parts/days.md", "Records are kept for 30 days.\n")
        self.write("site/en/keep/index.html", page("Keep", "<p>Records are kept for 14 days.</p>"))
        self.cli("init", self.config)
        self.assertIn("Note: docs site help (no_address) 1 written page without a route, such as parts/days.md", self.cli("audit", self.config, code=1))
        before, read = self.state(), files._read
        self.assertEqual(before, ({"docs/en/keep.md": "contradicted"}, {"value": "open"}))

        def refuse(path, limit):
            if path.as_posix().endswith("days.md"):
                raise PermissionError(13, "denied")
            return read(path, limit)
        for options in ((), ("--full",)):
            with patch.object(files, "_read", refuse):
                self.cli("watch", self.config, *options, code=None)
                self.assertEqual(self.state(), ({"docs/en/keep.md": "insufficient"}, {"value": "open"}))
                self.assertEqual(self.run_json("site", self.config, code=None)["result"]["pages"][0]["status"], "not proven")
            self.cli("watch", self.config, code=None)
            self.assertEqual(self.state(), before)

    def two_views(self) -> None:
        """A page and its version for printing. Both show a wrong number."""
        self.configure(source_toml("docs"), source_toml("site", kind="html"),
                       '\n[[sites]]\nid = "help"\nsource = "docs"\nrendered = "site"\npages = [{from = "{lang}/{page}.md", to = "{lang}/{page}/index.html"}]\nviews = { print = "print/{target}" }\n')
        self.write("docs/en/keep.md", "# Keep\n\nRecords are kept for 30 days.\n\nExports have 9 rows.\n")
        self.shows("site/en/keep/index.html", 14, 9)
        self.shows("site/print/en/keep/index.html", 30, 5)
        self.cli("init", self.config)
        self.cli("audit", self.config, code=1)

    def shows(self, path: str, days: int, rows: int) -> None:
        self.write(path, page("Keep", f"<p>Records are kept for {days} days.</p><p>Exports have {rows} rows.</p>"))

    def by_number(self) -> dict[str, str]:
        with open_store(load_project(self.config)) as store:
            return {next(n for n in ("14", "5") if f"“{n}”" in f.actual): f.status for f in store.heads("finding")}

    def test_a_view_that_cannot_be_read_holds_only_its_own_findings(self):
        self.two_views()
        self.assertEqual(self.by_number(), {"14": "open", "5": "open"})
        self.shows("site/en/keep/index.html", 30, 9)
        with self.locked("site/print/en/keep"):
            self.cli("watch", self.config, code=None)
            self.assertEqual(self.by_number(), {"14": "awaiting_verification", "5": "open"})
        self.shows("site/print/en/keep/index.html", 30, 9)
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.by_number(), {"14": "awaiting_verification", "5": "awaiting_verification"})

    def test_a_state_that_did_not_remember_differences_clears_nothing(self):
        """Evidence of earlier versions says only that a page could not be read, not what was wrong with it."""
        self.two_views()
        with self.locked("site/en/keep"), patch.object(Examined, "recall", lambda self, before: None):
            self.cli("watch", self.config, code=None)
        with self.locked("site/en/keep"):
            self.cli("watch", self.config, "--full", code=None)
            self.assertEqual(self.by_number()["14"], "open")

    def test_a_locked_folder_brings_nothing_back_and_mixes_no_sites(self):
        way = '\n[[sites]]\nid = "{0}"\nsource = "docs"\nrendered = "{0}"\npages = [{{from = "{{lang}}/{{page}}.md", to = "{{lang}}/{{page}}.html"}}]\n'
        self.configure(source_toml("docs"), source_toml("site", kind="html"), source_toml("print", kind="html"), way.format("site") + way.format("print"))
        for name in ("keep", "plans"):
            self.write(f"docs/en/{name}.md", f"# {name.title()}\n\nThis is the page {name}.\n")
            for site in ("site", "print"):
                self.write(f"{site}/en/{name}.html", page(name.title(), f"<p>This is the page {name}.</p>"))
        self.cli("init", self.config)
        self.cli("audit", self.config)
        for path in ("docs/en/plans.md", "site/en/plans.html", "print/en/plans.html"):
            (self.base / path).unlink()
        self.cli("watch", self.config)

        def statements() -> list[tuple[str, str, str]]:
            with open_store(load_project(self.config)) as store:
                return sorted((o.path, o.state, store.get(o.claim).text) for o in store.heads("occurrence"))
        before = statements()
        self.assertEqual([x[:2] for x in before], [("en/keep.md", "current"), ("en/keep.md", "current"), ("en/plans.md", "removed"), ("en/plans.md", "removed")])
        with self.locked("docs/en"):
            self.cli("watch", self.config, code=None)
            self.assertEqual(statements(), before)
            self.assertEqual(len(self.run_json("site", self.config, code=None)["result"]["pages"]), 2)

    def test_a_dead_link_is_gone_when_its_target_was_seen_or_the_link_was_removed(self):
        """While the folder of the target is locked, nobody knows. Without the link, nobody has to."""
        self.configure(source_toml("docs"), source_toml("site", kind="html"),
                       '\n[[sites]]\nid = "help"\nsource = "docs"\nrendered = "site"\npages = [{from = "{lang}/{page}.md", to = "{lang}/{page}/index.html"}]\nown = ["en/more/**"]\n')
        self.write("docs/en/keep.md", "# Keep\n\nRead [more](https://other.example/) in the list.\n")
        self.write("docs/en/plans.md", "# Plans\n\n![Two boxes](boxes.png)\n")
        shows = lambda link: page("Keep", '<p>Read <a href="https://other.example/">more</a> in the list.</p>' + link)  # noqa: E731
        self.write("site/en/keep/index.html", shows('<nav><a href="/en/more/lost/">Lost</a><a href="/en/more/here/#part">Here</a></nav>'))
        self.write("site/en/plans/index.html", page("Plans", '<img src="/en/more/boxes.png" alt="Two boxes">'))
        self.write("site/en/more/here/index.html", page("Here", "<p>Here.</p>"))
        self.cli("init", self.config)
        self.cli("audit", self.config, code=1)
        self.assertEqual(self.state(), ({"docs/en/keep.md": "contradicted", "docs/en/plans.md": "contradicted"}, {"link": "open", "image": "open"}))
        self.outage(("site/en/more",), ["docs/en/keep.md", "docs/en/plans.md"])
        self.outage(("site/en/keep",), ["docs/en/keep.md"])
        with self.locked("site/en/keep"):
            self.cli("watch", self.config, code=None)
        with self.locked("site/en/more"):  # The page is back, what it leads to is not.
            self.cli("watch", self.config, code=None)
            self.assertEqual(self.state()[1], {"link": "open", "image": "open"})
            self.write("site/en/keep/index.html", shows(""))
            self.cli("watch", self.config, code=None)
            self.assertEqual(self.state(), ({"docs/en/keep.md": "supported", "docs/en/plans.md": "insufficient"}, {"link": "awaiting_verification", "image": "open"}))
        self.write("site/en/more/boxes.png", "picture")
        self.cli("watch", self.config, code=None)
        self.assertEqual(self.state(), ({"docs/en/keep.md": "supported", "docs/en/plans.md": "supported"}, {"link": "awaiting_verification", "image": "awaiting_verification"}))

    def test_a_single_file_that_cannot_be_read_clears_nothing(self):
        self.configure(source_toml("docs", extra='[sources.locales]\nen = ["en/**"]\nar = ["ar/**"]\n'), source_toml("site", kind="html"),
                       '\n[[sites]]\nid = "help"\nsource = "docs"\nrendered = "site"\npages = [{from = "{lang}/{page}.md", to = "{lang}/{page}/index.html"}]\n',
                       '\n[[translations]]\nid = "help"\nsource = "docs"\npages = [{from = "{lang}/{page}.md", to = "{lang}/{page}.md"}]\n')
        self.write("docs/en/keep.md", "# Keep\n\nRecords are kept for 30 days.\n")
        self.write("docs/ar/keep.md", "# الحفظ\n\nتُحفظ السجلات لمدة 14 يومًا.\n")
        self.write("docs/ar/old.md", "# قديم\n\nنص قديم.\n")
        self.write("site/en/keep/index.html", page("Keep", "<p>Records are kept for 7 days.</p>"))
        self.write("site/en/old/index.html", page("Old", "<p>Old.</p>"))
        self.cli("init", self.config)
        self.cli("audit", self.config, code=1)
        before, read = self.state(), files._read
        self.assertEqual(before[0]["docs/ar/keep.md"], "contradicted")
        for name in ("docs/en/keep.md", "docs/ar/keep.md", "docs/ar/old.md", "site/en/keep/index.html", "site/en/old/index.html"):
            def refuse(path, limit, name=name):
                if path.as_posix().endswith(name):
                    raise PermissionError(13, "denied")
                return read(path, limit)
            for options in ((), ("--full",)):
                with self.subTest(name, options=options), patch.object(files, "_read", refuse):
                    self.cli("watch", self.config, *options, code=None)
                    self.assertEqual((self.state()[0].keys(), self.state()[1]), (before[0].keys(), before[1]))
                    self.assertIn("insufficient", self.state()[0].values())
            self.cli("watch", self.config, code=None)
            self.assertEqual(self.state(), before)

    def test_a_locked_folder_of_a_translation_clears_nothing(self):
        self.configure(source_toml("docs", extra='[sources.locales]\nen = ["en/**"]\nar = ["ar/**"]\n'),
                       '\n[[translations]]\nid = "help"\nsource = "docs"\npages = [{from = "{lang}/{page}.md", to = "{lang}/{page}.md"}, {from = "{lang}/{part}/{page}.md", to = "{lang}/{part}/{page}.md"}]\ncatalogs = [{from = "{lang}/texts/{name}.json", to = "{lang}/texts/{name}.json"}]\n')
        for path, text in {"en/keep.md": "# Keep\n\nRecords are kept for 30 days.\n", "ar/keep.md": "# الحفظ\n\nتُحفظ السجلات لمدة 14 يومًا.\n",
                           "en/start.md": "# Start\n\nRead [the page](part/more.md).\n", "ar/start.md": "# البداية\n\nاقرأ [الصفحة](part/more.md).\n",
                           "en/part/more.md": "# More\n\nOpen the list.\n", "ar/part/more.md": "# المزيد\n\nافتح القائمة.\n", "ar/old/page.md": "# قديم\n\nنص قديم.\n",
                           "en/texts/app.json": '{"save": "Save", "open": "Open"}', "ar/texts/app.json": '{"save": "حفظ"}'}.items():
            self.write(f"docs/{path}", text)
        self.cli("init", self.config)
        self.cli("audit", self.config, code=1)
        before = self.state()
        self.assertEqual({k for k, v in before[0].items() if v == "contradicted"}, {"docs/ar/keep.md", "docs/ar/old/page.md", "docs/ar/texts/app.json"})
        self.assertEqual({k for k, v in before[0].items() if v != "contradicted"}, {"docs/ar/start.md", "docs/ar/part/more.md"})
        self.assertEqual(set(before[1].values()), {"open"})
        self.outage(("docs/ar/old",), ["docs/ar/old/page.md"])
        self.outage(("docs/en/texts",), ["docs/ar/texts/app.json"])
        self.outage(("docs/ar/texts",), ["docs/ar/texts/app.json"])
        self.outage(("docs/en/part",), ["docs/ar/part/more.md"])
        self.outage(("docs/ar/part",), ["docs/ar/part/more.md"])
        self.outage(("docs/en",), sorted(before[0]))
        self.outage(("docs/ar",), sorted(before[0]))
        (self.base / "docs/ar/old/page.md").unlink()
        self.cli("watch", self.config, code=None)
        self.assertEqual((before[0].keys() - self.state()[0].keys(), self.state()[1]["origin"]), ({"docs/ar/old/page.md"}, "awaiting_verification"))

    def test_nothing_captured_yet(self):
        self.configure(source_toml("docs"))
        self.write("docs/en/a.md", "# A\n")
        self.cli("init", self.config)
        for command in ("audit", "watch"):
            self.assertIn("no_snapshot", self.cli(command, self.config, "--no-snapshot", "--json", code=3))


if __name__ == "__main__":
    unittest.main()
