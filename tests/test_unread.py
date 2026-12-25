"""What cannot be read is neither right nor wrong nor gone. Comparisons of whole pages with places that nobody could read."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from kazproof.app import listing
from kazproof.evidence.points import file_at
from kazproof.evidence.rendered import Rendered
from kazproof.evidence.site import SHOWN, STANDS
from kazproof.evidence.translation import CATALOG, ORIGIN, PAGE
from kazproof.sources.routes import Route
from kazproof.sources.translations import Way
from support.office import docx, par
from support.project import ProjectCase, rule_toml, source_toml
from support.site import page, publication, told
from support.translation import translated
from support.unread import asked, lock, recalled, site, translation

EN = "# Keep\n\nRecords are kept for 30 days.\n"
HOME = {"en/index.html": page("<h1>Home</h1>", title="Home")}
KEEP = "<h1>Keep</h1><p>Records are kept for 30 days.</p>"
LISTED = "<urlset>" + "".join(f"<url><loc>/en/{x}/</loc></url>" for x in ("keep", "lost")) + "</urlset>"


class SiteTests(unittest.TestCase):
    def checked(self, before, kind: str, path: str, docs=(), shown=()) -> list[str]:
        """Differences that stay open while some places are locked. Nothing may be told twice."""
        then, now = before.check(kind, path), site(before, docs, shown).check(kind, path)
        found = recalled(then, now)
        self.assertEqual(len(told(now)), len(set(told(now))))
        self.assertTrue(all(f"file:{r}" in now.reads for p in now.points if p.recalled for r in p.rests), "a change of these files has to be noticed")
        again = before.check(kind, path)
        again.recall(now.points)
        self.assertEqual(told(again), told(then), "with everything readable nothing old remains")
        return found

    def both(self, more: dict | None = None, body: str = "", head: str = "", **options):
        return publication({"en/keep.md": EN, "en/plans.md": "# Plans\n\nTwo plans.\n", **(more or {})},
                           {"en/keep/index.html": page(KEEP + body, title="Keep", head=head), "en/plans/index.html": page("<h1>Plans</h1><p>Two plans.</p>", title="Plans"), **HOME}, **options)

    def test_only_known_pairs_that_cannot_be_seen_are_unseen(self):
        now = site(self.both({"notes.txt": "Notes."}, own=("en/own/**",)), docs=("en/keep.md", "notes.txt", "en/folder/"), shown=("en/plans/index.html", "en/old/", "en/own/"))
        self.assertEqual([bool(now.unseen(SHOWN, p)) for p in ("en/keep.md", "en/folder/a.md", "en/plans.md", "en/gone.md", "notes.txt")], [True, True, False, False, False])
        self.assertEqual([bool(now.unseen(STANDS, p)) for p in ("en/old/index.html", "en/own/a.html", "en/plans/index.html", "en/gone/index.html")], [True, False, False, False])

    def test_a_broken_page_keeps_all_that_was_wrong_with_it(self):
        before = publication({"en/keep.md": EN}, {"en/keep/index.html": page(KEEP.replace("30", "14"), title="Keep"), **HOME})
        for places in ({"shown": ("en/keep/index.html",)}, {"shown": ("en/",)}, {"docs": ("en/keep.md",)}, {"docs": ("en/",)}):
            with self.subTest(places):
                found = self.checked(before, SHOWN, "en/keep.md", **places)
                self.assertEqual((len(found), "14" in found[0]), (1, True))
        later = site(before, shown=("en/keep/index.html",)).examine("en/keep.md")
        later.recall(before.examine("en/keep.md").points)
        third = site(before, docs=("en/keep.md",)).examine("en/keep.md")
        self.assertEqual(len(recalled(later, third)), 1, "it is remembered while other files are missing, but the reasons of the time before are not")
        self.assertEqual(sum("cannot be read" in x for x in told(third)), 1)

    def test_a_page_with_binary_content_is_not_read_either(self):
        before = publication({"en/keep.md": EN}, {"en/keep/index.html": page(KEEP.replace("30", "14"), title="Keep"), "sitemap.xml": LISTED, **HOME})
        now = publication({"en/keep.md": EN}, {"en/keep/index.html": "<h1>Keep</h1>\0", "sitemap.xml": LISTED + "\0"})
        self.assertEqual(now.rendered.unread("en/keep/index.html"), "it has binary content")
        self.assertEqual((len(recalled(before.examine("en/keep.md"), now.examine("en/keep.md"))), len(recalled(before.index("sitemap.xml"), now.index("sitemap.xml")))), (1, 1))

    def test_a_view_that_cannot_be_read_says_nothing_about_the_page(self):
        shows = lambda days: page(KEEP.replace("30", str(days)), title="Keep").replace('<a href="/en/">Home</a>', "")  # noqa: E731
        options = {"views": {"print": "print/{target}"}}
        before = publication({"en/keep.md": EN}, {"en/keep/index.html": shows(14), "print/en/keep/index.html": shows(7)}, **options)
        fixed = publication({"en/keep.md": EN}, {"en/keep/index.html": shows(30), "print/en/keep/index.html": shows(30)}, **options)
        found = recalled(before.examine("en/keep.md"), site(fixed, shown=("print/",)).examine("en/keep.md"))
        self.assertEqual((len(found), "7" in found[0]), (1, True))
        found = recalled(before.examine("en/keep.md"), site(fixed, shown=("en/",)).examine("en/keep.md"))
        self.assertEqual((len(found), "14" in found[0]), (1, True))

    def test_a_text_that_is_included_from_another_file(self):
        """Without the included file nobody knows what the page should say."""
        written = {"en/keep.md": "# Keep\n\n{{ include parts/days.md }}\n", "en/parts/days.md": "Records are kept for 30 days.\n"}
        before = publication(written, {"en/keep/index.html": page(KEEP.replace("30", "14"), title="Keep"), **HOME}, includes=("{{ include {path} }}",))
        self.assertEqual(["14" in x for x in told(before.examine("en/keep.md"))], [True])
        for place in ("en/parts/", "en/parts/days.md"):
            with self.subTest(place):
                self.assertEqual(["14" in x for x in self.checked(before, SHOWN, "en/keep.md", docs=(place,))], [True])

    def test_the_text_of_another_language(self):
        """Whose text a page shows is only known while that other page can be read."""
        english = "# Keep\n\nRecords are kept for 30 days.\n\nOpen the list of records.\n\nChoose the records first.\n"
        written = {"en/keep.md": english, "ar/keep.md": "# الحفظ\n\nتُحفظ السجلات لمدة 30 يومًا.\n\nافتح قائمة السجلات.\n\nاختر السجلات أولًا.\n"}
        shown = page("<h1>Keep</h1><p>Records are kept for 30 days.</p><p>Open the list of records.</p><p>Choose the records first.</p>", title="Keep")
        before = publication(written, {"en/keep/index.html": shown, "ar/keep/index.html": shown, **HOME})
        now = before.examine("ar/keep.md")
        self.assertEqual([p.kind for p in now.points], ["fallback"])
        self.assertIn("file:" + file_at(before.source, "en/keep.md"), now.reads)
        for place in ("en/", "en/keep.md"):
            with self.subTest(place):
                self.assertEqual(["shows the text of en/keep.md" in x for x in self.checked(before, SHOWN, "ar/keep.md", docs=(place,))], [True])
        self.assertEqual([p.kind for p in site(before, docs=("en/keep.md",)).examine("ar/keep.md").points], ["content"], "that it is another text is certain")
        parts = {**written, "en/keep.md": english.replace("Records are kept for 30 days.", "{{ include parts/days.md }}"), "parts/days.md": "Records are kept for 30 days.\n"}
        now = publication(parts, {"en/keep/index.html": shown, "ar/keep/index.html": shown, **HOME}, includes=("{{ include {path} }}",)).examine("ar/keep.md")
        self.assertEqual(([p.kind for p in now.points], "file:" + file_at(before.source, "parts/days.md") in now.reads), (["fallback"], True))

    def test_links_and_pictures(self):
        body = '<p><a href="/en/lost/">Lost</a> <a href="/en/more/#part">More</a> <img src="/en/box.png" alt="Box"></p>'
        before = self.both(body=body)
        before = publication({p: before.source.text(p).text for p in before.source.entries}, {**{p: before.rendered.text(p).text for p in before.rendered.entries}, "en/more/index.html": page("<h1>More</h1>")}, own=("en/more/**",))
        self.assertEqual(sum("does not exist" in x or "is missing" in x or "does not have" in x for x in told(before.examine("en/keep.md"))), 3)
        for place, part in (("en/lost/", "leads to en/lost"), ("en/more/index.html", "#part"), ("en/box.png", "")):
            with self.subTest(place):
                found = self.checked(before, SHOWN, "en/keep.md", shown=(place,))
                self.assertEqual([part in x for x in found], [True] if part else [])
        self.assertEqual(self.checked(before, SHOWN, "en/keep.md", shown=("en/plans/", "en/other/")), [])
        without = self.both()
        self.assertEqual(recalled(before.examine("en/keep.md"), site(without, shown=("en/lost/", "en/more/")).examine("en/keep.md")), [], "the links are gone, so nobody has to know where they led")

    def test_a_link_to_another_page_than_the_written_one(self):
        written = {"en/keep.md": EN + "\nSee [the plans](plans.md) and [the shop](https://shop.example/).\n"}
        wrong = self.both(written, body='<p>See <a href="/en/">the plans</a> and <a href="https://shop.example/">the shop</a>.</p>')
        self.assertEqual([x.partition(":")[0] for x in told(wrong.examine("en/keep.md"))], ["Medium link"])
        for places in ({"shown": ("en/plans/",)}, {"docs": ("en/plans.md",)}, {"shown": ("en/plans/index.html",)}):
            with self.subTest(places):
                self.assertEqual(len(self.checked(wrong, SHOWN, "en/keep.md", **places)), 1)
        # The address of the page has no slash at its end, so the site alone tells which file answers.
        right = publication({"en/keep.md": "# Keep\n\nSee [the plans](plans.md).\n", "en/plans.md": "# Plans\n"}, {"en/keep.html": page('<h1>Keep</h1><p>See <a href="/en/plans">the plans</a>.</p>', title="Keep"), "en/plans.html": page("<h1>Plans</h1>"), **HOME},
                            routes=(Route("{lang}/{page}.md", "{lang}/{page}.html"),))
        self.assertEqual(told(right.examine("en/keep.md")), [])
        self.assertEqual(told(site(right, shown=("en/plans.html",)).examine("en/keep.md")), [])
        hidden = publication({"en/keep.md": "# Keep\n\nSee [the plans](plans.md).\n", "en/plans.md": "# Plans\n"}, {"en/keep.html": right.rendered.text("en/keep.html").text, **HOME}, routes=(Route("{lang}/{page}.md", "{lang}/{page}.html"),))
        hidden.rendered = asked(hidden.rendered, ("robots.txt",))
        hidden.shown = Rendered(hidden.rendered, hidden.site.base, hidden.site.outside)
        self.assertEqual(told(hidden.examine("en/keep.md")), [], "nobody asked for the address, so nobody knows which file answers")

    def test_an_outside_address_is_compared_although_nobody_asked_for_it(self):
        pages = {"en/keep.md": EN + "\nOpen [the shop](https://help.example/other/).\n"}
        wrong = publication(pages, {"en/keep/index.html": page(KEEP + '<p>Open <a href="/en/">the shop</a>.</p>', title="Keep"), **HOME})
        self.assertEqual([x.partition(":")[0] for x in told(wrong.examine("en/keep.md"))], ["Medium link"])
        wrong.rendered = asked(wrong.rendered, ("robots.txt",))
        wrong.shown = Rendered(wrong.rendered, wrong.site.base, wrong.site.outside)
        self.assertEqual([x.partition(":")[0] for x in told(wrong.examine("en/keep.md"))], ["Medium link"])

    def test_the_page_in_another_language(self):
        ar = "# الحفظ\n\nتُحفظ السجلات.\n"
        head = '<link rel="alternate" hreflang="en" href="/en/keep/">'
        for more, count in (("", 1), ('<link rel="alternate" hreflang="ar" href="/ar/other/">', 1), ('<link rel="alternate" hreflang="ar" href="/ar/keep/">', 0)):
            before = self.both({"ar/keep.md": ar}, head=head + more)
            now = before.examine("en/keep.md")
            self.assertEqual(sum(x.startswith(("Low metadata", "Medium metadata")) for x in told(now)), count, told(now))
            self.assertIn(f"file:{file_at(before.source, 'ar/keep.md')}", now.reads)
            self.assertEqual(len(self.checked(before, SHOWN, "en/keep.md", docs=("ar/",))), count)

    def test_an_old_title_in_a_link(self):
        old = {"en/keep.md": EN, "en/plans.md": "# Offers\n\nTwo plans.\n"}
        now = {**old, "en/plans.md": "# Plans\n\nTwo plans.\n"}
        before = publication(now, {"en/keep/index.html": page(KEEP, title="Keep").replace("<footer>", '<footer><a href="/en/plans/">Offers</a> '), "en/plans/index.html": page("<h1>Plans</h1>"), **HOME}, before=[old])
        self.assertEqual([x.partition(" still")[0] for x in told(before.examine("en/keep.md"))], ["Medium string: A link to en/plans.md"])
        self.assertEqual(len(self.checked(before, SHOWN, "en/keep.md", docs=("en/plans.md",))), 1)

    def test_lists_of_pages(self):
        lists = {"sitemap.xml": LISTED}
        pages = {f"en/{x}/index.html": page(f"<h1>{x}</h1>") for x in ("keep", "plans")}
        before = publication({"en/keep.md": EN, "en/plans.md": "# Plans\n"}, {**pages, **lists})
        self.assertEqual(sorted(x.partition(".")[0] for x in told(before.index("sitemap.xml"))), ["Low index: sitemap", "Medium index: sitemap"])
        for places, open_, sure in (({"shown": ("en/lost/",)}, "which does not exist", "names 1 of 2"), ({"shown": ("en/plans/",)}, "names 1 of 2", "does not exist"), ({"shown": ("en/plans/index.html",)}, "names 1 of 2", "does not exist"), ({"docs": ("en/plans.md",)}, "names 1 of 2", "does not exist"),
                                    ({"shown": ("en/keep/",)}, "", "does not exist"), ({"shown": ("en/keep/index.html",)}, "", "does not exist")):
            with self.subTest(places):
                found, now = self.checked(before, "index", "sitemap.xml", **places), told(site(before, **places).index("sitemap.xml"))
                self.assertEqual([open_ in x for x in found], [True] if open_ else [])
                self.assertTrue(any(sure in x for x in now), now)
        self.assertEqual(len(self.checked(before, "index", "sitemap.xml", docs=("en/",))), 2)
        self.assertEqual(len(self.checked(before, "index", "sitemap.xml", shown=("sitemap.xml",))), 2)
        other = publication({"en/keep.md": EN}, {"en/keep/index.html": page("<h1>Keep</h1>"), "sitemap.xml": "<urlset><url><loc>/shop/</loc></url></urlset>"})
        self.assertEqual(recalled(before.index("sitemap.xml"), other.index("sitemap.xml")), [], "everything was read, and it lists nothing of this site any more")
        self.assertEqual(told(site(other, docs=("en/keep.md",)).index("sitemap.xml")), [])


class TranslationTests(unittest.TestCase):
    TREE = (Way("{lang}/{page}.md", "{lang}/{page}.md"), Way("{lang}/{part}/{page}.md", "{lang}/{part}/{page}.md"))
    TEXTS = {"en/keep.md": EN, "ar/keep.md": "# الحفظ\n\nتُحفظ السجلات لمدة 14 يومًا.\n"}

    def test_only_known_pairs_that_cannot_be_seen_are_unseen(self):
        known = translated({**self.TEXTS, "ar/old.md": "# قديم\n", "ar/new.md": "# جديد\n"}, catalogs=(Way("{lang}/app.po"), Way("i18n/{lang}.json", "i18n/{lang}.json")))
        now = translation(known, docs=("en/keep.md", "ar/keep.md", "ar/old.md", "ar/app.po", "i18n/en.json"))
        self.assertEqual([bool(now.unseen(k, p)) for k, p in ((PAGE, "ar/keep.md"), (PAGE, "ar/new.md"), (ORIGIN, "ar/old.md"), (ORIGIN, "ar/keep.md"), (ORIGIN, "ar/new.md"), (CATALOG, "ar/app.po"), (CATALOG, "i18n/ar.json"))],
                         [True, False, True, False, False, False, False])
        self.assertTrue(translation(translated({"ar/app.po": ""}, {"ar/app.po": ""}, pages=(), catalogs=(Way("{lang}/app.po"),)), versions=("ar/",)).unseen(CATALOG, "ar/app.po"))
        self.assertFalse(translation(translated({"ar/app.po": ""}, {"ar/app.po": ""}, pages=(), catalogs=(Way("{lang}/app.po"),)), docs=("ar/",)).unseen(CATALOG, "ar/app.po"))

    def test_links(self):
        """A link is only wrong or right if it is known where it leads on both sides."""
        docs = {"en/start.md": "# Start\n\nRead [the page](part/more.md) and [the list](part/list.md).\n", "ar/start.md": "# البداية\n\nاقرأ [الصفحة](part/more.md) و[القائمة](part/list.md).\n",
                **{f"{tag}/part/{name}.md": f"# {text}\n" for tag, name, text in (("en", "more", "More"), ("ar", "more", "المزيد"), ("en", "list", "List"), ("ar", "list", "القائمة"))}}
        right = translated(docs, pages=self.TREE)
        lost = translated({**docs, "ar/start.md": "# البداية\n\nاقرأ [الصفحة](part/more.md) والقائمة.\n"}, pages=self.TREE)
        self.assertEqual((told(right.page("ar/start.md")), [x.partition(":")[0] for x in told(lost.page("ar/start.md"))]), ([], ["Medium link"]))
        for places in (("en/part/",), ("ar/part/",), ("en/part/more.md",), ("ar/part/more.md",), ("en/part/", "ar/part/"), ("en/part/list.md",)):
            with self.subTest(places):
                self.assertEqual(told(translation(right, docs=places).page("ar/start.md")), [])
                now = translation(lost, docs=places).page("ar/start.md")
                links = recalled(lost.page("ar/start.md"), now) + [x for x in told(now) if x.startswith("Medium link")]
                self.assertEqual((len(links), len(now.points)), (1, 1), told(now))
        both = {"en/start.md": "# Start\n\nRead [the page](part/more.md) and [the list](https://list.example/) and [the shop](https://shop.example/).\n", "ar/start.md": "# البداية\n\nاقرأ [الصفحة](part/more.md) والقائمة والمتجر.\n",
                "en/part/more.md": "# More\n", "ar/part/more.md": "# المزيد\n"}
        self.assertEqual(sum("link" in x for x in told(translated(both, pages=self.TREE).page("ar/start.md"))), 2)
        self.assertEqual(sum("link" in x for x in told(translation(translated(both, pages=self.TREE), docs=("ar/part/",)).page("ar/start.md"))), 2, "one unknown link explains at most one missing one")

    def test_links_of_a_published_version(self):
        """Such a site knows only what it asked for. A page that answered with nothing is really missing."""
        tree = (Way("{lang}/{page}.html", "{lang}/{page}.md"),)
        shown = '<!doctype html><html lang="ar" dir="rtl"><head><title>البداية</title></head><body><main><h1>البداية</h1><p>اقرأ <a href="/shop.html">الصفحة</a>.</p></main></body></html>'
        found = translated({"en/start.md": "# Start\n\nRead [the page](more.md).\n", "en/more.md": "# More\n"}, {"ar/start.html": shown}, pages=tree)
        self.assertIn("Medium link", [x.partition(":")[0] for x in told(found.page("ar/start.html"))])
        found.versions = asked(found.versions, ("shop.html",))
        now = found.page("ar/start.html")
        self.assertIn("Medium link", [x.partition(":")[0] for x in told(now)])
        self.assertEqual({r.partition(" ")[2] for p in now.points if p.kind == "link" for r in p.rests if "versions" in r}, {"shop.html"})
        found.versions = asked(found.versions, ("robots.txt",))
        self.assertNotIn("Medium link", [x.partition(":")[0] for x in told(found.page("ar/start.html"))])
        more = translated({"en/start.md": "# Start\n\nRead [the page](more.md) and [the list](https://list.example/).\n", "en/more.md": "# More\n"}, {"ar/start.html": shown}, pages=tree)
        more.versions = asked(more.versions, ("robots.txt",))
        self.assertEqual([x.partition(":")[0] for x in told(more.page("ar/start.html"))].count("Medium link"), 1, "one unknown link explains at most one missing one")

    def test_names_of_the_program(self):
        app = {f"strings/{tag}.json": json.dumps(x, ensure_ascii=False) for tag, x in (("en", {"save": "Save"}), ("ar", {"save": "حفظ"}))}
        before = translated({"en/a.md": "# Save\n\nClick **Save** to keep the record.\n", "ar/a.md": "# الحفظ\n\nانقر على **تخزين** للاحتفاظ بالسجل.\n"}, labels=app)
        self.assertEqual([x.partition(":")[0] for x in told(before.page("ar/a.md"))], ["Medium label"])
        now = translated({"en/a.md": "# Save\n\nClick **Save** to keep the record.\n", "ar/a.md": "# الحفظ\n\nانقر على **تخزين** للاحتفاظ بالسجل.\n"}, labels=app)
        now.labels = {"app": lock(now.labels["app"], ("strings/ar.json",))}
        found = now.page("ar/a.md")
        self.assertEqual(len(recalled(before.page("ar/a.md"), found)), 1, told(found))


PNG = b"\x89PNG\r\n\x1a\n" + bytes(40)


class FileTests(ProjectCase):
    """Files that nobody read stand by name wherever the unread documents stand, each once and with the reason."""

    def setUp(self):
        super().setUp()
        self.configure(source_toml("rules", role="obligation", extra='approval = "approved"'), source_toml("site"), rules=rule_toml("shop", "obligation", "all", ["rules"], ["site"], True))
        self.write("rules/keep.md", EN)
        self.write("site/keep.md", EN)

    def check(self) -> dict[str, dict]:
        """Every file by its path, as the list of the documents has it."""
        if not (self.base / ".kazproof").exists():
            self.cli("init", self.config)
        self.cli("compare", self.config, code=None)
        self.cli("audit", self.config, code=None)
        found = self.result("documents", self.config, *(x for k in listing.STATES for x in ("--state", k)), code=None)["documents"]
        self.assertEqual(len({(x["source"], x["path"]) for x in found}), len(found))
        return {x["path"]: x for x in found if x["source"] == "site" or not x["path"].startswith("keep")}

    def states(self) -> dict[str, tuple[str, list[str]]]:
        return {k: (x["state"], [w["detail"] for w in x["why"]]) for k, x in self.check().items()}

    def reported(self, language: str = "en") -> tuple[dict, str]:
        target = self.base / f"out-{language}"
        shutil.rmtree(target, ignore_errors=True)
        self.cli("report", self.config, "--format", "json", "--format", "markdown", "--in", language, "--output", target, code=None)
        return json.loads((target / "report.json").read_text(encoding="utf-8")), (target / f"report.{language}.md").read_text(encoding="utf-8")

    def test_a_picture_can_hold_text(self):
        self.write("site/plans.png", PNG)
        self.write("site/board.jpg", PNG)
        self.write("site/a.html", '<header><img src="logo.png" alt="Shop"></header><p>Our plans.</p><img src="plans.png" alt="Plans"><img src="line.gif" alt="">')
        self.write("site/b.html", '<link rel="icon" href="icon.png"><p>Our plans again.</p><img src="./plans.png?v=2" alt="Plans">')
        for name in ("logo.png", "line.gif", "icon.png", "back.png"):
            self.write(f"site/{name}", PNG)
        self.write("site/look.css", "body { background: url('back.png') }")
        found = self.states()
        self.assertEqual({k: v for k, v in found.items() if v[0] != "read"}, {"plans.png": ("picture", ["a.html", "b.html"]), "board.jpg": ("picture", []), **dict.fromkeys(("logo.png", "line.gif", "icon.png", "back.png", "look.css"), ("other", []))})
        seen = self.result("status", self.config, code=None)
        self.assertEqual((seen["unread"], {x["path"] for x in seen["listed"]}, seen["next"]), (2, {"plans.png", "board.jpg"}, "judge" if seen["judge"]["waiting"]["total"] else "review" if seen["waiting"]["total"] else "report"))
        self.assertIn("site/plans.png  a picture, so nobody read what stands in it, shown on a.html", self.cli("status", self.config, code=None))
        for language, words in (("en", "It is a picture and stands on a.html, b.html. Nobody read what is in it."), ("ar", "لم يقرأ أحد ما فيها")):
            data, told = self.reported(language)
            self.assertIn(words, told)
            self.assertEqual({(x["spot"]["path"], x["detail"]) for x in data["open"] if x["kind"] == "unseen"}, {("plans.png", "picture"), ("board.jpg", "picture")})
            self.assertEqual({x["name"]: x["completeness"] for x in data["sources"]}, {"rules": "complete", "site": "complete"})  # Every document was read.

    def test_nothing_stands_in_it(self):
        self.write("site/form.md", "")
        self.write("site/blank.html", "<html><head><title></title></head><body> </body></html>")
        self.write("site/letter.docx", docx(par("")))
        self.write("site/title.md", "# Only a title\n")
        self.write("site/shown.html", '<img src="plan.png" alt="">')
        self.write("site/plan.png", PNG)
        self.write("site/.gitkeep", "")
        self.write("site/code/__init__.py", "")
        found = self.states()
        self.assertEqual({k for k, v in found.items() if v[0] == "empty"}, {"form.md", "blank.html", "letter.docx"})
        self.assertEqual({found[k][0] for k in (".gitkeep", "code/__init__.py")}, {"other"})
        self.assertEqual({found[k][0] for k in ("title.md", "shown.html")}, {"read"})
        self.assertIn("Nothing stands in it.", self.reported()[1])
        self.assertIn("لا يوجد فيه شيء", self.reported("ar")[1])
        self.assertIn("site/form.md  nothing stands in it", self.cli("documents", self.config, code=None))

    def test_a_link_to_a_file_that_is_not_there(self):
        self.write("site/en/a.html", '<p>See <a href="../files/terms.pdf#page=2">the terms</a>, <a href="../ar/a.html">Arabic</a>, <a href="b.html">more</a>, <a href="https://x.example/z.pdf">z</a>, <a href="//x.example/y.pdf">y</a>, <a href="/z.pdf">z</a>, <a href="#top">up</a>, <a href="mailto:a@x.example">mail</a>, <a href="../../out.pdf">out</a>, <a href="../plans/">plans</a>, <a href="{{ base }}/q.pdf">q</a></p>')
        self.write("site/ar/a.html", '<p>انظر <a href="../files/terms.pdf">الشروط</a>، و<a href="%D9%82%D8%A7%D8%A6%D9%85%D8%A9.pdf">القائمة</a>، و<a href="../left/old.pdf">القديمة</a>.</p>')
        self.write("site/ar/قائمة.pdf", b"%PDF-1.4 damaged")
        self.write("site/en/b.md", "Read [the list](list.md), [the plans](a.md) and ![a box](box.png).\n")
        self.write("site/left/old.pdf", b"%PDF-1.4")
        config = (self.base / "project.toml").read_text(encoding="utf-8")
        self.write("project.toml", config.replace('id = "site"', 'id = "site"\nexclude = ["left/**"]'))
        found = self.states()
        self.assertEqual({k: v[1] for k, v in found.items() if v[0] == "missing"}, {"files/terms.pdf": ["ar/a.html", "en/a.html"], "en/list.md": ["en/b.md"], "en/box.png": ["en/b.md"]})
        self.assertIn("It is linked on ar/a.html, en/a.html, and it is not there.", self.reported()[1])
        self.write("site/files/terms.pdf", b"%PDF-1.4 damaged")
        self.assertEqual(self.states()["files/terms.pdf"][0], "refused")  # Although no page changed.

    def test_what_only_looks_like_a_missing_file(self):
        """An address without its protocol, a folder, and a file whose name is written in other letters. On many computers that one opens."""
        self.write("site/a.html", '<p>See <a href="www.x.example">x</a>, <a href="desk@x.example">mail</a>, <a href="desk@x.example?subject=Hi">mail</a>, <a href="v1.2/">old</a>, <a href="Plans.PDF">plans</a>, <a href="cafe\u0301.md">coffee</a>, <a href="old/B.html">b</a> and <a href="prices@2027.pdf">prices</a>.</p>')
        self.write("site/plans.pdf", b"%PDF-1.4 damaged")
        self.write("site/caf\u00e9.md", "# Coffee\n\nIt is hot.\n")
        self.write("site/old/b.md", "# B\n\nIt is old.\n")
        self.assertEqual({k for k, v in self.states().items() if v[0] == "missing"}, {"prices@2027.pdf"})

    def test_a_site_that_counts_from_its_root(self):
        """`/img/a.png` is a picture of this site if it is there, and nothing is known if it is not."""
        for name in ("logo.png", "back.png", "plan.png", "favicon.png"):
            self.write(f"site/img/{name}", PNG)
        self.write("site/look.css", "body { background: url(/img/back.png) }")
        self.write("site/a.html", '<header><img src="/img/logo.png" alt="Shop"></header><p>Our plans.</p><img src="/img/plan.png" alt="Plans"><img src="/img/none.png" alt="None">')
        found = self.states()
        self.assertEqual({k: v for k, v in found.items() if k.startswith("img/")}, {"img/plan.png": ("picture", ["a.html"]), **{f"img/{x}.png": ("other", []) for x in ("logo", "back", "favicon")}})
        self.assertNotIn("missing", {v[0] for v in found.values()})

    def test_a_drawing_with_words(self):
        for name, inside in (("plan.svg", "<text>Open 9 to 5</text>"), ("star.svg", '<path d="M0 0"/>')):
            self.write(f"site/{name}", f'<svg xmlns="http://www.w3.org/2000/svg">{inside}</svg>')
        self.write("site/later.html", "<!-- Somebody has to write this. -->")
        found = self.states()
        self.assertEqual([found[x][0] for x in ("plan.svg", "star.svg", "later.html")], ["picture", "other", "empty"])

    def test_a_document_that_decides_and_that_nobody_read(self):
        """A page can say something else than it, and no list shows that."""
        self.write("rules/partner.doc", b"\xd0\xcf\x11\xe0" + bytes(600))
        self.write("site/old.doc", b"\xd0\xcf\x11\xe0" + bytes(600))
        found = self.check()
        self.assertEqual({k: (x["state"], x["decides"]) for k, x in found.items() if k.endswith(".doc")}, {"partner.doc": ("refused", True), "old.doc": ("refused", False)})
        said = "It is among the documents that decide. What it says was not compared with any page"
        for words in (("documents",), ("status",)):
            told = self.cli(*words, self.config, code=None)
            self.assertEqual(told.count(said), 1)
            self.assertIn("rules/partner.doc", told[:told.index(said)].splitlines()[-1 if words == ("status",) else -3])
        for language, words in (("en", said), ("ar", "هذا من المستندات المرجعية. لم يُقارن ما يقوله بأي صفحة")):
            data, told = self.reported(language)
            self.assertEqual(told.count(words), 1)
            self.assertEqual({x["name"]: x["completeness"] for x in data["sources"]}, {"rules": "partial", "site": "partial"})  # Everything was captured, and not everything was read.


if __name__ == "__main__":
    unittest.main()
