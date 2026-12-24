"""Compare written pages with what a site shows, page by page. Labelled sets measure it, single cases explain it."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from kazproof.domain.wire import digest_bytes, plain
from kazproof.evidence.past import SCHEMA, Past
from kazproof.evidence.site import shared, site_from
from kazproof.sources import routes
from kazproof.sources.routes import Omission, Route, Site
from support.site import capture, differences, page, publication, told

EN = "# Export\n\nChoose a format.\n"


class LabelledTests(unittest.TestCase):
    def test_first_set(self):
        self.assertEqual(differences("sites.toml"), ([], 41, 41))

    def test_second_set(self):
        self.assertEqual(differences("sites-check.toml"), ([], 37, 26))

    def test_third_set(self):
        wrong, cases, labels = differences("sites-unseen.toml")
        self.assertEqual(([w[0] for w in wrong], cases, labels), (["a paragraph shown twice"], 33, 25))


class RouteTests(unittest.TestCase):
    def site(self, *pairs: tuple[str, str], **more) -> Site:
        return Site("s", "docs", "site", tuple(Route(*p) for p in pairs), **more)

    def test_first_fitting_route_decides(self):
        site = self.site(("{lang}/index.md", "{lang}/index.html"), ("{lang}/{page}/index.md", "{lang}/{page}/index.html"), ("{lang}/{page}.md", "{lang}/{page}/index.html"), ("{page}.md", "{page}.html"),
                         languages={"pt-BR": "br"})
        shown = {p: a.path for p in ("en/index.md", "en/a/b/index.md", "en/a/b.md", "pt-BR/a.md", "de/a.md", "a.txt") if (a := routes.address(site, p, "en", ("en", "pt-BR")))}
        self.assertEqual(shown, {"en/index.md": "en/index.html", "en/a/b/index.md": "en/a/b/index.html", "en/a/b.md": "en/a/b/index.html", "pt-BR/a.md": "br/a/index.html", "de/a.md": "de/a.html"})
        self.assertEqual(routes.origins(site, "br/a/index.html", ("en", "pt-BR")), ["pt-BR/a/index.md", "pt-BR/a.md", "br/a/index.md"])
        self.assertEqual(routes.origins(site, "en/a.txt", ("en",)), [])

    def test_names_stand_for_one_part(self):
        site = self.site(("{lang}/{version}/{page}.md", "{version}/{lang}/{page}.html"))
        self.assertEqual(routes.address(site, "en/v2/a/b.md", "en", ("en",)).path, "v2/en/a/b.html")
        self.assertIsNone(routes.address(site, "en/a.md", "en", ("en",)))
        self.assertEqual(routes.address(site, "en/v2/a.md", "en", ("en",)).view("print/{version}/{target}"), "print/v2/v2/en/a.html")

    def test_language_of_the_file_is_used_if_the_path_has_none(self):
        site = self.site(("{page}.md", "{lang}/{page}.html"))
        self.assertEqual(routes.address(site, "a.md", "ar", ("en", "ar")).path, "ar/a.html")


def homed(written: dict, shown: dict, **options):
    """With the start page that every page links to."""
    return publication(written, {"en/index.html": page(""), **shown}, **options)


class PageTests(unittest.TestCase):
    def points(self, written: dict, shown: dict, path: str = "en/export.md", **options) -> list[str]:
        return told(homed(written, shown, **options).examine(path))

    def test_absent_page_draft_and_shared_address(self):
        good = {"en/export/index.html": page("<h1>Export</h1><p>Choose a format.</p>", title="Export")}
        self.assertEqual(self.points({"en/export.md": EN}, good), [])
        self.assertEqual(self.points({"en/export.md": EN}, {}), ["High page: The site has no page for en/export.md. It belongs at en/export/index.html"])
        draft = {"en/export.md": "---\ndraft: true\n---\n" + EN}
        self.assertEqual(self.points(draft, {}), [])
        self.assertEqual(self.points(draft, good), ["High draft: en/export.md is a draft or was replaced, and the site shows it at en/export/index.html"])
        both = {"en/export.md": EN, "en/export/index.md": EN}
        ways = (Route("{lang}/{page}/index.md", "{lang}/{page}/index.html"), Route("{lang}/{page}.md", "{lang}/{page}/index.html"))
        self.assertEqual(self.points(both, good, routes=ways), ["High address: en/export.md and en/export/index.md have the same address en/export/index.html"])

    def test_a_written_page_that_cannot_be_read_is_an_open_question(self):
        self.assertEqual(self.points({"en/export.md": "# Export\0"}, {"en/export/index.html": page("<h1>Export</h1>", title="Export")}),
                         ["open Medium page: en/export.md cannot be read: the file has the name of a text format and binary content"])

    def test_alternate_views(self):
        written = {"en/export.md": EN + "\nExports must not be shared.\n"}
        full = page("<h1>Export</h1><p>Choose a format.</p><p>Exports must not be shared.</p>", title="Export")
        short = page("<h1>Export</h1><p>Choose a format.</p>", title="Export")
        views = {"small": "small/{target}"}
        self.assertEqual(self.points(written, {"en/export/index.html": full, "small/en/export/index.html": full}, views=views), [])
        found = homed(written, {"en/export/index.html": full, "small/en/export/index.html": short}, views=views).examine("en/export.md")
        self.assertEqual([(p.view, p.kind, p.text) for p in found.points], [("small", "missing", "Exports must not be shared.")])
        self.assertEqual([x.partition(". ")[0] for x in self.points(written, {"en/export/index.html": full}, views=views)], ["High page: The view small has no page for en/export.md"])
        found = homed(written, {"en/export/index.html": short, "small/en/export/index.html": short}, views=views).examine("en/export.md")
        self.assertEqual([p.view for p in found.points], [""], "the same loss in a further view says nothing new")

    def test_omissions_cover_only_what_they_name(self):
        written = {"en/export.md": EN + "\n## Inside\n\nCall 100.\n\n## Limits\n\nExports must be small.\n", "en/other.md": "# Other\n\n## Inside\n\nCall 200.\n"}
        shown = {"en/export/index.html": page("<h1>Export</h1><p>Choose a format.</p>", title="Export"), "en/other/index.html": page("<h1>Other</h1>", title="Other")}
        rule = Omission("inside", "for the team", headings=("Inside",), pages=("en/export.md",))
        site = homed(written, shown, omissions=(rule,))
        self.assertEqual([(n, p.text) for n, p in site.examine("en/export.md").omitted], [("inside", "Inside")])
        self.assertEqual([p.text for p in site.examine("en/export.md").points], ["Limits"])
        self.assertEqual([p.text for p in site.examine("en/other.md").points], ["Inside"])
        small = Omission("inside", "too long", headings=("Inside",), views=("small",))
        views = {"small": "small/{target}"}
        both = {**shown, "small/en/export/index.html": shown["en/export/index.html"], "small/en/index.html": page("")}
        found = homed(written, both, omissions=(small,), views=views).examine("en/export.md")
        self.assertEqual((sorted((p.view, p.text) for p in found.points), found.omitted), ([("", "Inside"), ("", "Limits")], []), "the rule is for the other view")
        by_text = homed(written, shown, omissions=(Omission("small", "said elsewhere", texts=("Exports must be *",)),))
        self.assertEqual([p.text for p in by_text.examine("en/export.md").points], ["Limits", "Inside"], "a lost section is more than its text")
        changed = dict(shown, **{"en/export/index.html": page("<h1>Export</h1><p>Choose a format.</p><h2>Inside</h2><p>Call 900.</p><h2>Limits</h2><p>Exports must be small.</p>", title="Export")})
        self.assertEqual([p.kind for p in homed(written, changed, omissions=(rule,)).examine("en/export.md").points], ["value"], "a wrong value is no omission")

    def test_included_files_stand_at_their_place(self):
        written = {"en/export.md": "# Export\n\n{% include \"parts/limit.md\" %}\n\nChoose a format.\n", "parts/limit.md": "At most 500 rows.\n"}
        shown = {"en/export/index.html": page("<h1>Export</h1><p>At most 50 rows.</p><p>Choose a format.</p>", title="Export")}
        rule = '{% include "{path}" %}'
        found = homed(written, shown, includes=(rule,)).examine("en/export.md")
        self.assertEqual(([p.kind for p in found.points], "file:source:docs parts/limit.md" in found.reads), (["value"], True))
        self.assertEqual({p.open for p in homed(written, shown).examine("en/export.md").points}, {True}, "without the rule nobody knows what belongs there")

    def test_style_sheets_that_cannot_be_read_leave_a_doubt(self):
        head = '<link rel="stylesheet" href="{}">'
        body = "<h1>Export</h1><p>Choose a format.</p>"
        for link, files, wanted in (("/a.css", {}, "a.css: a.css was not read (absent)"), ("https://cdn.example.test/x.css", {}, "https://cdn.example.test/x.css is outside of the capture"),
                                    ("/b.css", {"b.css": '@import "c.css";'}, "c.css: c.css was not read (absent)")):
            with self.subTest(link=link):
                found = self.points({"en/export.md": EN}, {"en/export/index.html": page(body, title="Export", head=head.format(link)), **files})
                self.assertEqual(found, [f"open Medium style: Whether the page hides text could not be checked. {wanted}"])
        shown = {"en/export/index.html": page(body, title="Export", head=head.format("https://cdn.example.test/x.css"))}
        self.assertEqual(self.points({"en/export.md": EN}, shown, outside=("https://cdn.example.test/",)), [])

    def test_pictures(self):
        written = {"en/export.md": EN + "\n![Exports per day](chart.png)\n", "en/chart.png": "x"}
        body = "<h1>Export</h1><p>Choose a format.</p>"
        for picture, files, wanted in (('<img src="/a/chart-1f2e.png" alt="Exports per day">', ["a/chart-1f2e.png"], []),
                                       ('<img src="/a/chart.png" alt="Exports per day">', [], ["Medium image: The file of the picture /a/chart.png is missing"]),
                                       ('<img src="/a/chart.png" alt="Exports per day"><img src="/a/logo.svg">', ["a/chart.png", "a/logo.svg"], ["Low image: The picture /a/logo.svg has no description for readers who cannot see it"]),
                                       ('<img src="/a/chart.png" alt="Exports per day"><img src="/a/logo.svg" alt="">', ["a/chart.png", "a/logo.svg"], []),
                                       ('<img src="/a/chart.png" alt="Imports per day">', ["a/chart.png"], ["Medium image: The description of the picture chart.png differs: “Exports” became “Imports”"]),
                                       ("", [], ["Medium image: The picture chart.png is not shown"])):
            with self.subTest(picture=picture):
                self.assertEqual(self.points(written, {"en/export/index.html": page(body + picture, title="Export"), **dict.fromkeys(files, "x")}), wanted)

    def test_long_lists_of_differences_end(self):
        written = {"en/export.md": "# Export\n\n" + "\n\n".join(f"Passage number {n} ends." for n in range(500)) + "\n"}
        shown = {"en/export/index.html": page("<h1>Export</h1>" + "".join(f"<p>Passage number {n} {'ends' if n % 2 else 'stops'}.</p>" for n in range(500)), title="Export")}
        found = homed(written, shown).examine("en/export.md").points
        self.assertEqual((len(found), found[-1].kind, found[-1].told), (201, "more", "en/export.md has 50 more differences"))

    def test_newest_revision_with_the_old_text_is_named(self):
        text = EN + "\nWait {} minutes for the file.\n"
        written, shown = {"en/export.md": text.format(9)}, {"en/export/index.html": page("<h1>Export</h1><p>Choose a format.</p><p>Wait 5 minutes for the file.</p>", title="Export")}
        found, = self.points(written, shown, before=[{"en/export.md": text.format(n) + f"\nEdition {e}.\n"} for e, n in enumerate((5, 7, 5, 8))])
        self.assertTrue(found.endswith("The site shows the text of revision r3"), found)

    def test_text_without_a_voice(self):
        shown = {"en/export/index.html": page('<h1>Export</h1><p aria-hidden="true">Choose a format.</p>', title="Export")}
        self.assertEqual(self.points({"en/export.md": EN}, shown), ["Low hidden: “Choose a format.” is hidden from assistive technology"])

    def test_what_an_amount_is_for(self):
        written = {"en/export.md": "# Limits\n\nEach key can send 100 requests per minute.\n"}
        for unit, expected in (("minute", []), ("hour", ["High value"])):
            shown = {"en/export/index.html": page(f"<h1>Limits</h1><p>Each key can send 100 requests per {unit}.</p>", title="Limits")}
            self.assertEqual([x.partition(":")[0] for x in self.points(written, shown)], expected)

    def test_every_character_of_an_example_counts(self):
        written = {"en/export.md": "# Export\n\n```\nkit export --days 5 -- \"all\"\n```\n"}
        self.assertEqual(self.points(written, {"en/export/index.html": page("<h1>Export</h1><pre>kit export --days 5 -- &quot;all&quot;</pre>", title="Export")}), [])
        found = self.points(written, {"en/export/index.html": page("<h1>Export</h1><pre>kit export --days 5 -- “all”</pre>", title="Export")})
        self.assertEqual([x.partition(":")[0] for x in found], ["Medium spelling"])

    def test_look_of_a_warning(self):
        written = {"en/export.md": "# Export\n\n> [!WARNING]\n> The file is public.\n\nChoose a format.\n"}

        def kinds(warning: str, rest: str = "<p>Choose a format.</p>") -> list[str]:
            return [x.partition(": ")[0] for x in self.points(written, {"en/export/index.html": page(f"<h1>Export</h1>{warning}{rest}", title="Export")})]
        plain = "<p>The file is public.</p>"
        self.assertEqual(kinds(plain), ["Medium notice"])
        self.assertEqual(kinds(f'<div class="callout-tip">{plain}</div>'), ["High notice"])
        for good in (f'<div class="warning">{plain}</div>', f'<div class="box-7">{plain}</div>', f"<aside>{plain}</aside>", f"<p>Warning</p>{plain}", "<p>⚠️ The file is public.</p>",
                     f'<div class="callout-tip danger">{plain}</div>', f'<div role="alert">{plain}</div>'):
            with self.subTest(good=good):
                self.assertEqual(kinds(good), [])
        around = '<div class="page-info">{}</div>'
        self.assertEqual(kinds(around.format(plain + "<p>Choose a format.</p>"), ""), ["Medium notice"], "a class that every passage has says nothing")

    def test_examples_are_compared_with_examples(self):
        written = {"en/export.md": "# Export\n\n```\nkit export records now\n```\n"}
        found = homed(written, {"en/export/index.html": page("<h1>Export</h1><p>kit export records later</p>", title="Export")}).examine("en/export.md").points
        self.assertEqual([p.kind for p in found], ["missing", "added"])

    def test_the_most_similar_passage_is_found_among_many(self):
        many = [f"The {a} list of {b} records opens in the {c} window." for a in ("red", "blue", "green") for b in ("old", "new", "open") for c in ("left", "right", "upper")]
        written = {"en/export.md": "# Export\n\n" + "\n\n".join(many) + "\n"}
        shown = {"en/export/index.html": page("<h1>Export</h1>" + "".join(f"<p>{x.replace('opens', 'appears').replace('window', 'area')}</p>" for x in reversed(many)), title="Export")}
        found = homed(written, shown).examine("en/export.md").points
        self.assertEqual((len(found), all(p.shown == p.text.replace("opens", "appears").replace("window", "area") for p in found)), (len(many), True))

    def test_same_words_in_another_order_are_another_passage(self):
        written = {"en/export.md": "# Export\n\nFirst open the old list and then close every new window\n"}
        shown = {"en/export/index.html": page("<h1>Export</h1><p>Window new every close then and list old the open first</p><p>First open the old list and then close each new window</p>", title="Export")}
        self.assertEqual([(p.kind, p.shown) for p in homed(written, shown).examine("en/export.md").points if p.kind != "added"], [("wording", "First open the old list and then close each new window")])

    def test_later_sheets_win_over_imported_ones(self):
        written = {"en/export.md": EN + "\n:::note\nTake care.\n:::\n"}
        body = '<h1>Export</h1><p>Choose a format.</p><div class="note"><p>Take care.</p></div>'
        shown = {"en/export/index.html": page(body, title="Export", head='<link rel="stylesheet" href="/a.css">'), "b.css": "p{color:red}\np{color:blue}\n.note{display:none}", "a.css": '@import "b.css";\n.note{display:block}'}
        self.assertEqual(self.points(written, shown), [])
        shown.update({"b.css": "p{color:red}\n.note{display:block}", "a.css": '@import "b.css";\n.note{display:none}'})
        self.assertIn("a.css:2 hides it", self.points(written, shown)[0])

    def test_link_with_the_old_name_of_a_page(self):
        now = {"en/export.md": EN, "en/keep.md": "# Keep records\n\nText.\n"}
        shown = {"en/export/index.html": page('<h1>Export</h1><p>Choose a format.</p></main><aside><a href="/en/keep/">Store records</a></aside><main>', title="Export"), "en/keep/index.html": page("", title="x")}
        found = self.points(now, shown, before=[{**now, "en/keep.md": "# Store records\n\nText.\n"}])
        self.assertEqual(found, ["Medium string: A link to en/keep.md still says “Store records”. The page is called “Keep records” now"])
        self.assertEqual(self.points(now, shown), [], "an unknown text in a menu is no finding")

    def test_damaged_addresses(self):
        """They are no reason to stop. Readers can neither follow such a link nor see such a picture."""
        for address in ("http://[x/a.png", "//[", "http://a:b/", "http://[::1", "//]"):
            with self.subTest(address):
                written = {"en/index.md": "# Home\n", "en/export.md": f"# Export\n\n![Chart]({address})\n\nSee [the guide]({address}).\n"}
                shown = {"en/index.html": page("<h1>Home</h1>"), "en/export/index.html": page(f'<h1>Export</h1><p><img src="{address}" alt="Chart"></p><p>See <a href="{address}">the guide</a>.</p>', title="Export")}
                self.assertEqual(self.points(written, shown), [f"Medium image: The file of the picture {address} is missing", f"Medium link: The link “the guide” has the address {address}, which is not valid"])

    def test_strays_and_lists_of_pages(self):
        written = {"en/export.md": EN, "en/keep.md": "# Keep\n"}
        shown = {"en/export/index.html": page(""), "en/keep/index.html": page(""), "en/old/index.html": page("<h1>Old</h1>"), "tags/index.html": page("<h1>Tags</h1>"),
                 "sitemap.xml": "<urlset><url><loc>https://help.example.test/en/export/</loc></url><url><loc>https://help.example.test/en/gone/</loc></url><url><loc>https://other.example.test/x/</loc></url></urlset>",
                 "llms.txt": "# Help\n\n- [Export](/en/export/): files\n- [Keep](https://help.example.test/en/keep/)\n", "search.json": '[{"url":"/en/export/"},{"url":"/en/keep/#x"}]'}
        site = publication(written, shown, base="https://help.example.test/", own=("tags/**",), before=[{**written, "en/old.md": "# Old\n"}])
        self.assertEqual((site.strays(), site.indexes()), (["en/old/index.html"], ["llms.txt", "search.json", "sitemap.xml"]))
        self.assertEqual(told(site.stray("en/old/index.html")), ["Medium stray: The site shows en/old/index.html, but en/old.md was removed"])
        self.assertEqual({p: told(site.index(p)) for p in site.indexes()}, {"llms.txt": [], "search.json": [], "sitemap.xml": [
            "Medium index: sitemap.xml names en/gone/index.html, which does not exist", "Low index: sitemap.xml names 1 of 2 pages. Not en/keep/index.html"]})

    def test_addresses_under_a_path(self):
        site = publication({"en/export.md": EN}, {"en/export/index.html": page(""), "a.png": "x"}, base="https://help.example.test/docs/")
        cases = {"/docs/a.png": "a.png", "../../a.png": "a.png", "https://help.example.test/docs/en/export": "en/export/index.html", "//help.example.test/docs/a.png": "a.png", "#x": "en/export/index.html", "/docs": "index.html"}
        self.assertEqual({h: (site.shown.resolve("en/export/index.html", h) or ("",))[0] for h in cases}, cases)
        self.assertEqual([site.shown.resolve("en/export/index.html", h) for h in ("/other/a.png", "https://example.test/", "mailto:a@example.test", "javascript:void(0)")], [None] * 4)

    def test_descriptions_survive_storage(self):
        site = Site("help", "docs", "site", (Route("{page}.md", "{page}.html"),), views={"small": "m/{target}"}, omissions=(Omission("a", "b", headings=("c",)),), variables={"{{ v }}": "1"})
        self.assertEqual(site_from(json.loads(json.dumps(plain(site)))), site)

    def test_difference_keeps_its_identity_while_the_page_changes(self):
        def digest(written: str, body: str) -> str:
            return publication({"en/export.md": written}, {"en/export/index.html": page(body, title="Export")}).examine("en/export.md").content()
        lost = digest(EN + "\nExports end.\n", "<h1>Export</h1><p>Choose a format.</p>")
        self.assertEqual(lost, digest(EN + "\nAnother passage.\n\nExports end.\n", "\n\n<h1>Export</h1><p>Choose a format.</p><p>Another passage.</p>"))
        self.assertNotEqual(lost, digest(EN + "\nExports stay.\n", "<h1>Export</h1><p>Choose a format.</p>"))

    def test_what_concerns_every_page(self):
        written, shown = {"en/export.md": EN, "en/keep.md": "# Keep\n"}, {"en/export/index.html": page("")}
        old = publication(written, shown)
        def changed(left: dict, right: dict) -> bool:
            new = publication(left, right)
            return shared(new.site, new.source, new.rendered, (old.source, old.rendered))
        self.assertFalse(changed({**written, "en/export.md": EN + "\nMore.\n"}, {"en/export/index.html": page("x")}))
        self.assertTrue(changed({**written, "en/export.md": EN.replace("Export", "Save")}, shown))
        self.assertTrue(changed({"en/export.md": EN}, shown))
        self.assertTrue(changed(written, {**shown, "a.html": ""}))


class PastTests(unittest.TestCase):
    def history(self, *states: str) -> Past:
        past, blobs = Past(), {}
        for number, state in enumerate(states, 1):
            past.add(f"snapshot:{state}", number, capture("docs", {"a.md": state, "b.md": "same"}, blobs, f"r-{state}"))
        return past

    def test_latest_content_comes_first_and_once(self):
        past = self.history("one", "two", "one")
        self.assertEqual([(c.revision, c.entry.blob, c.since) for c in past.contents["a.md"]], [("r-one", digest_bytes(b"one"), 3), ("r-two", digest_bytes(b"two"), 2)])
        self.assertEqual(past.captures, [("snapshot:one", 1), ("snapshot:two", 2), ("snapshot:one", 3)])
        self.assertEqual([(c.revision, c.since) for c in past.contents["b.md"]], [("r-one", 1)])  # It never changed.
        self.assertEqual(Past.decode(past.encode()), past)

    def test_a_summary_of_another_schema_is_built_again(self):
        said = self.history("one").encode()
        self.assertEqual(Past.decode(said), self.history("one"))
        for other in (SCHEMA - 1, SCHEMA + 1):
            self.assertIsNone(Past.decode(said.replace(b'"schema":%d' % SCHEMA, b'"schema":%d' % other)))


if __name__ == "__main__":
    unittest.main()
