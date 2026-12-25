"""Reports for people: every count leads to its rows, both languages say the same, and text from sources stays text."""
from __future__ import annotations

from base64 import b64encode
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import findings, upcoming
from kazproof.app.approving import LABELS
from kazproof.compare.catalogs import compare_catalogs
from kazproof.domain import records as r
from kazproof.evidence.comparisons import IMPACT
from kazproof.extract.catalogs import Message, Messages
from kazproof.report import advice, board, document as d, html, markdown, pages, texts, view
from kazproof.report.compose import Composer, anchor
from kazproof.report.machine import visible
from kazproof.report.select import select
from support import invented
from test_report import Cases

TAGS = set("html head meta title style body header main nav h1 h2 h3 h4 p ul li a dl dt dd div table thead tbody tr th td span strong code bdi pre article fieldset legend label select option wbr".split())
ATTRIBUTES = set("lang dir charset http-equiv content name id class href hreflang scope role tabindex aria-label selected autocomplete data-id".split())


class Page(HTMLParser):
    """A strict reader. Whatever a browser would have to guess is an error."""

    def __init__(self, text: str):
        super().__init__(convert_charrefs=True)
        self.open: list[str] = []
        self.tags: Counter[str] = Counter()
        self.ids: list[str] = []
        self.links: list[str] = []
        self.rows: list[dict[str, str]] = []
        self.shown: list[str] = []
        self.wrong: list[str] = []
        self.style = ""
        self.policy = ""
        self.languages: set[tuple[str, str]] = set()
        self.feed(text)
        self.close()
        if self.open:
            self.wrong.append(f"never closed {self.open}")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        about = {k: v or "" for k, v in attrs}
        self.tags[tag] += 1
        self.wrong += [f"tag {tag}"] if tag not in TAGS else []
        self.wrong += [f"attribute {k} of {tag}" for k in about if k not in ATTRIBUTES and not re.fullmatch(r"data-c\d", k)]
        if len(about) != len(attrs):
            self.wrong.append(f"an attribute twice in {tag}")
        self.ids += [about["id"]] if "id" in about else []
        self.links += [about["href"]] if "href" in about else []
        if about.get("http-equiv") == "Content-Security-Policy":
            self.policy = about["content"]
        if tag in ("tr", "article"):
            self.rows.append(about)
        if tag == "bdi" and "lang" in about:
            self.languages.add((about["lang"], about["dir"]))
        if tag not in ("meta", "wbr"):
            self.open.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if not self.open or self.open.pop() != tag:
            self.wrong.append(f"{tag} closed out of order")

    def handle_data(self, data: str) -> None:
        if self.open[-1:] == ["style"]:
            self.style += data
        else:
            self.shown.append(data)

    def handle_comment(self, data: str) -> None:
        self.wrong.append("a comment")

    @property
    def text(self) -> str:
        return "".join(self.shown)


def tables(blocks: tuple[d.Block, ...]) -> Iterator[d.Table]:
    for block in blocks:
        if isinstance(block, d.Table):
            yield block
        elif isinstance(block, d.Card):
            yield from tables(block.blocks)


def said(text: d.Text) -> str:
    return "".join(x if isinstance(x, str) else said(x.parts) if isinstance(x, (d.Strong, d.Link)) else x.text for x in text)


def written(report: view.Report, *languages: str) -> dict[str, str]:
    return {**pages.html(report, languages or ("en", "ar")), **pages.markdown(report, languages or ("en", "ar"))}


class CountTests(unittest.TestCase):
    """Whoever clicks a number arrives at exactly as many rows."""

    def leads(self, report: view.Report, language: str = "en") -> int:
        composer = Composer(report, language)
        brief, detailed = composer.brief(), composer.detailed()
        anchors = d.anchors(detailed)
        self.assertEqual(len(anchors), len(set(anchors)))
        rows = [r for t in tables(detailed.blocks) for r in t.rows]
        at = {a: n for n, r in enumerate(rows) for a in r.anchors}
        sections: dict[str, d.Table] = {}
        above = ""
        for block in detailed.blocks:
            if isinstance(block, d.Heading):
                above = block.anchor
            elif isinstance(block, d.Table):
                sections.setdefault(above, block)
        sections.setdefault("findings", d.Table((), ()))
        cards = {b.anchor: b for b in detailed.blocks if isinstance(b, d.Card)}
        checked = 0
        for document in (brief, detailed):
            for link in d.links(document):
                self.assertIn(link.anchor, anchors)
                self.assertEqual(link.detailed, document.brief)
                if not (number := said(link.parts)).isdecimal():
                    continue
                checked += 1
                kind, _, rest = link.anchor.partition("-")
                if kind == "g":
                    owner, severity = [*rest.split("-"), ""][:2] if rest.split("-")[0] in r.OWNERS else ["", rest]
                    fits = [x for x in sections["findings"].rows if (not owner or x.tags["owner"] == (owner,)) and (not severity or x.tags["severity"][0].casefold() == severity)]
                    self.assertEqual(len({x.ident for x in fits}), int(number), link.anchor)
                    self.assertIs(rows[at[link.anchor]], fits[0])
                elif kind == "c":
                    self.assertEqual(len(next(tables(cards[link.anchor].blocks)).rows), int(number))
                elif link.anchor == "changes":
                    self.assertIn(int(number), Counter(x.tags["since"] for x in sections["changes"].rows).values())
                elif link.anchor == "findings":
                    self.assertIn(int(number), (len(sections["findings"].rows), len({x.ident for x in sections["findings"].rows})))
                else:
                    self.assertEqual(len(sections[link.anchor].rows), int(number), link.anchor)
        return checked

    def test_every_number_leads_to_its_rows(self):
        for report in (invented.report(), invented.report(90, places=3, sources=9, shared=4), invented.report(1), invented.report(0), invented.report(compared=False)):
            for language in texts.LANGUAGES:
                with self.subTest(findings=len(report.findings), language=language):
                    self.assertGreater(self.leads(report, language), 40 if len(report.findings) > 1 else -1)

    def test_every_number_of_a_selection_leads_to_its_rows(self):
        report = invented.report(120)
        for wanted in ({"severity": ["High"]}, {"owner": ["policy", "docs"]}, {"source": ["source-1"]}, {"language": ["ar"]}, {"since": ["new"]}, {"status": ["closed"]}, {"question": ["translation"]}):
            with self.subTest(wanted=wanted):
                self.leads(select(report, wanted))

    def test_numbers_are_those_of_the_view(self):
        report = invented.report(100)
        matrix = next(tables(Composer(report, "en").brief().blocks))
        shown = {said(row.cells[0]): [said(c) for c in row.cells[1:-1]] for row in matrix.rows}
        owners, severities = (report.total("outstanding", by).counts for by in ("owner", "severity"))
        self.assertEqual({k: v[-1] for k, v in shown.items() if k != "Total"}, {texts.VALUES["owner"][k][0]: str(n) for k, n in owners.items()})
        self.assertEqual(shown["Total"], [*(str(severities[s]) for s in r.SEVERITIES), str(report.count("outstanding"))])

    def test_every_record_is_in_the_detailed_report(self):
        report = invented.report(80, shared=3)
        detailed = Composer(report, "en").detailed()
        shown = {x.ident for t in tables(detailed.blocks) for x in t.rows} | {i for b in detailed.blocks if isinstance(b, d.Card) for i in b.idents}
        for rows in (report.findings, report.answers, report.proofs, report.open, [p for p in report.places if p.standing != "decided"]):
            self.assertEqual({x.id for x in rows} - shown, set())
        for proof in report.proofs:
            self.assertIn(anchor("e", proof.id), d.anchors(detailed))

    def test_a_shared_mistake_is_told_once(self):
        alone, shared = (Composer(invented.report(60, places=1, shared=n), "en").topics for n in (1, 60))
        self.assertGreater(len(alone), len(shared))
        for topic in shared:
            self.assertEqual(len({(f.owner, f.severity, f.status, f.type, f.since) for f in topic.findings}), 1)
        self.assertTrue(all(len(t.findings) == 1 for t in shared if t.first.differences))


class ToldTests(unittest.TestCase):
    """What the documents say in cases that an example rarely has."""

    def alike(self, *changes: dict[str, object], pages_only: bool = False) -> view.Report:
        """Findings that differ only in what is given, and that rest on the same evidence."""
        report = invented.report(40, places=1)
        chosen = [f for f in report.findings if bool(f.differences) == pages_only][:len(changes)]
        same = dict(type=chosen[0].type, owner="docs", severity="High", status="open", since=None, cause=None, questions=chosen[0].questions, origin=None)
        cited = next(a for a in report.answers if a.id == chosen[0].answers[0]).evidence
        answers = tuple(replace(a, evidence=cited) if a.id in {i for f in chosen for i in f.answers} else a for a in report.answers)
        return view.verify(view.counted(replace(report, answers=answers, causes=(), findings=tuple(replace(f, **{**same, **change}) for f, change in zip(chosen, changes)))))

    def facts(self, card: d.Card) -> list[tuple[str, str]]:
        return [(said(k), said(v)) for b in card.blocks if isinstance(b, d.Facts) for k, v in b.rows]

    def cards(self, report: view.Report, language: str = "en") -> list[d.Card]:
        return [b for b in Composer(report, language).detailed().blocks if isinstance(b, d.Card)]

    def test_differences_between_pages_are_explained_one_by_one(self):
        self.assertEqual(len(self.cards(self.alike({}, {}))), 1)
        self.assertEqual(len(self.cards(self.alike({}, {}, pages_only=True))), 2)

    def test_each_explanation_is_told_once(self):
        told = lambda *texts: [v for k, v in self.facts(self.cards(self.alike(*({"detail": x} for x in texts)))[0]) if k == "Explanation"]  # noqa: E731
        self.assertEqual(told("Stated 30.", "Stated 30. The policy agrees."), ["Stated 30. The policy agrees."])
        self.assertEqual(told("Stated 30.", "Stated 30."), ["Stated 30."])
        self.assertEqual(told("Stated 30.", "Stated 31."), ["Stated 30.", "Stated 31."])

    def test_a_cause_does_not_repeat_the_explanation(self):
        for mechanism, told in (("Stated 30.", "A cause"), ("Something else.", "A cause. Something else.")):
            alone = self.alike({"detail": "Stated 30."})
            found = next(f for f in alone.findings if f.detail == "Stated 30.")
            composer = Composer(alone, "en")
            composer.causes = {"cause:1": view.Cause("cause:1", "A cause", mechanism, "Correct it", "docs", "confirmed", (found.id,), ("evidence:1",))}
            card = composer.card(replace(composer._topics([replace(found, cause="cause:1")])[0]))
            self.assertEqual([v for k, v in self.facts(card) if k == "Common cause"], [told])

    def test_an_imported_finding_keeps_its_title(self):
        for origin, expected in ((None, False), ("origin:1", True)):
            card = self.cards(self.alike({"type": "contradiction", "origin": origin, "title": "A title of its own"}))[0]
            self.assertEqual(said(card.title) == "A title of its own", expected)

    def test_what_closes_a_finding(self):
        for status, expected in (("open", "Correct the statement"), ("awaiting_verification", "Somebody other than the author has to verify"), ("closed", None), ("withdrawn", None)):
            facts = dict(self.facts(self.cards(self.alike({"status": status, "reason": "Because."}))[0]))
            self.assertEqual("To close it" in facts, expected is not None, status)
            self.assertIn(expected or "", facts.get("To close it", ""))
            self.assertIn("finding:", facts["Reference"])

    def test_the_most_urgent_comes_first(self):
        report = invented.report(100)
        urgent = list(tables(Composer(report, "en").brief().blocks))[1]
        self.assertEqual([said(x.cells[0]) for x in urgent.rows], ["Critical"] * 5)
        order = [r.SEVERITIES.index(x.tags["severity"][0]) for t in tables(Composer(report, "en").detailed().blocks) for x in t.rows if any(a.startswith("f-") for a in x.anchors) and x.tags["status"][0] not in r.IDLE]
        self.assertEqual(order, sorted(order))

    def test_what_was_corrected_is_not_told_as_a_mistake(self):
        """The documents are right already. Only the verification is missing, and it is not the gravest thing to do."""
        report = self.alike({"severity": "Critical", "status": "awaiting_verification", "title": "Done", "origin": "origin:1"}, {"severity": "Low", "title": "Left", "origin": "origin:2"})
        for language, corrected in (("en", "Not wrong now, not verified"), ("ar", "ليست خطأ الآن ولم يُتحقق منها")):
            brief = Composer(report, language).brief()
            rows = [said(x.cells[1]) for x in list(tables(brief.blocks))[1].rows]
            self.assertEqual((rows[0], rows[1].startswith("Done"), rows[1].endswith(corrected)), ("Left", True, True))
            self.assertIn(said(Composer(report, language).words("corrected of these", number="1")), [said(b.text) for b in brief.blocks if isinstance(b, d.Paragraph)])

    def lines(self, report: view.Report, brief: bool = True) -> str:
        composer = Composer(report, "en")
        return "\n".join(said(b.text) for b in (composer.brief() if brief else composer.detailed()).blocks if isinstance(b, (d.Paragraph, d.Heading)))

    def test_the_brief_tells_what_it_leaves_to_the_other_file(self):
        few, many = invented.report(3, sources=2), invented.report(100, sources=9)
        self.assertNotIn("detailed report", self.lines(few))
        topics = len(Composer(many, "en").topics)
        self.assertIn(f"{topics - 5} more in the detailed report", self.lines(many))
        self.assertIn("3 more sources in the detailed report", self.lines(many))

    def test_which_state_is_shown(self):
        report = invented.report(20)
        frozen = replace(report, baseline=view.State("baseline:7", "audit", "2026-12-24T00:00:00Z", "2026-12-24T00:00:00Z"))
        for brief in (True, False):
            self.assertIn("This is the state that baseline:7 keeps. It was frozen on 2026-12-24.", self.lines(frozen, brief))
            self.assertNotIn("frozen", self.lines(report, brief))
            self.assertIn("The audit is incomplete.", self.lines(report, brief))
            self.assertIn("The audit is complete.", self.lines(invented.report(20, complete=True), brief))
        self.assertNotIn("no earlier state", self.lines(report, False))
        self.assertIn("There is no earlier state to compare with.", self.lines(invented.report(20, compared=False), False))
        still = view.counted(replace(report, findings=tuple(replace(f, since=None) for f in report.findings)))
        self.assertIn("No finding changed since the state of 2026-12-01.", self.lines(still, False))

    def test_both_sides_keep_their_language(self):
        report = self.alike({}, pages_only=True)
        place = next(p for p in report.places if p.id == report.findings[0].places[0])
        other = next(p for p in report.places if p.language not in (place.language, "x"))
        for kind, expected in (("version", other.language), ("page", place.language)):
            places = tuple(replace(p, kind=kind, translation_of=other.id) if p is place else p for p in report.places)
            quotes = [x for x in Composer(replace(report, places=places), "en").title(list(report.findings)) if isinstance(x, d.Quote)]
            self.assertEqual([q.language for q in quotes], [expected, place.language])


class HtmlTests(unittest.TestCase):
    report = invented.report(160, sources=5)

    def test_text_from_sources_stays_text(self):
        for name, text in pages.html(self.report, ("en", "ar")).items():
            with self.subTest(name=name):
                page = Page(text)
                self.assertEqual(page.wrong, [])
                self.assertEqual(len(page.ids), len(set(page.ids)))
                self.assertNotRegex(text, "[\u202a-\u202e\u2066-\u2069\u200b\u0000-\u0008]")
                self.assertTrue(all(re.fullmatch(r"((brief|report)\.(en|ar)\.html)?(#[\w-]+)?", x) for x in page.links), set(page.links))
                own = {x[1:] for x in page.links if x.startswith("#")}
                self.assertLessEqual(own, set(page.ids))

    def test_nothing_that_was_said_is_lost(self):
        page = Page(pages.html(self.report, ("en",))["report.en.html"])
        shown = " ".join(page.text.split())
        for item in self.report.findings:
            for text in (item.detail, item.impact, item.fix, *(s.reason for s in item.history)):
                if text:
                    self.assertIn(" ".join(visible(text).replace("\u200b", "[U+200B]").split()), shown)
        for answer in self.report.answers:
            if answer.basis != "verified":
                self.assertIn(f"because{answer.id.rpartition(':')[2]}q", shown)
        for proof in self.report.proofs:
            for text in proof.limitations:
                self.assertIn(" ".join(visible(text).replace("\u200b", "[U+200B]").split()), shown)
        for place in self.report.places:
            self.assertIn(f"said{place.id.rpartition(':')[2]}q" if place.kind == "statement" else place.spot.path, shown)

    def test_the_brief_leads_into_the_detailed_file(self):
        files = pages.html(self.report, ("en", "ar"))
        for language in ("en", "ar"):
            ids = set(Page(files[f"report.{language}.html"]).ids)
            for name in ("brief", "report"):
                other, twin = "ar" if language == "en" else "en", "report" if name == "brief" else "brief"
                self.assertLessEqual({f"{name}.{other}.html", f"{twin}.{language}.html"}, set(Page(files[f"{name}.{language}.html"]).links))
            for link in Page(files[f"brief.{language}.html"]).links:
                file, _, target = link.partition("#")
                self.assertIn(file, files)
                self.assertTrue(not target or file == f"report.{language}.html" and target in ids, link)

    def test_a_page_loads_nothing(self):
        for text in pages.html(self.report, ("en", "ar")).values():
            page = Page(text)
            self.assertIn(f"style-src 'sha256-{b64encode(sha256(page.style.encode('utf-8')).digest()).decode()}'", page.policy)
            self.assertTrue(page.policy.startswith("default-src 'none'"))
            self.assertNotRegex(page.style, r"(?i)url\(|@import|expression|https?:")
            for word in invented.HOSTILE:
                self.assertNotIn(word, page.style)

    def test_directions(self):
        page = Page(pages.html(self.report, ("ar",))["report.ar.html"])
        self.assertLessEqual({("ar", "rtl"), ("en", "ltr"), ("fr", "ltr"), ("zh-Hant", "ltr")}, page.languages)
        self.assertIn('<html lang="ar" dir="rtl">', pages.html(self.report, ("ar",))["report.ar.html"])
        self.assertNotRegex(html.STYLE, r"(?<![\w-])(margin|padding|border)-(left|right)|text-align:right|float")

    def test_a_language_is_only_named_if_it_is_one(self):
        writer = html.Writer(d.Document("en", "x", True, ()))
        self.assertEqual(writer.inline(d.Quote("t", "zh-Hant")), '“<bdi lang="zh-Hant" dir="ltr">t</bdi>”')
        for language in ("", "x", '"><b>', "en us"):
            self.assertEqual(writer.inline(d.Quote("t", language)), '“<bdi dir="auto">t</bdi>”')

    def test_names_break_at_slashes(self):
        writer = html.Writer(d.Document("en", "x", True, ()))
        self.assertEqual(writer.inline(d.Code("a/<b>")), '<code dir="ltr">a/<wbr>&lt;b&gt;</code>')
        self.assertIn('class="long"', writer.inline(d.Code("a/" + "b" * 60)))

    def test_filters_hide_exactly_what_does_not_fit(self):
        text = pages.html(self.report, ("en",))["report.en.html"]
        page = Page(text)
        document = Composer(self.report, "en").detailed()
        rows = [x for x in page.rows if any(k.startswith("data-c") for k in x)]
        wanted = [x.tags for b in document.blocks for x in ([b] if isinstance(b, d.Card) else b.rows if isinstance(b, d.Table) else []) if x.tags]
        self.assertEqual(len(rows), len(wanted))
        names = [c.name for c in document.choices]
        self.assertEqual(names, ["severity", "owner", "status", "since", "verdict", "question", "source", "language"])
        for number, choice in enumerate(document.choices):
            for value, (ident, _) in enumerate(choice.values):
                rule = f'body:has(#c{number} option:nth-child({value + 2}):checked) [data-c{number}]:not([data-c{number}~="{value}"]){{display:none}}'
                self.assertIn(rule, page.style)
                kept = [str(value) in x.get(f"data-c{number}", str(value)).split() for x in rows]
                self.assertEqual(kept, [ident in x.get(choice.name, (ident,)) for x in wanted])

    def test_colours_can_be_read(self):
        def light(colour: str) -> float:
            colour = colour if len(colour) == 7 else "#" + "".join(c * 2 for c in colour[1:])
            parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            return sum(w * (p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4) for w, p in zip((0.2126, 0.7152, 0.0722), parts))
        found = [dict(re.findall(r"--(\w+):(#\w+)", x)) for x in re.findall(r":root\{([^}]*)\}", html.STYLE)]
        self.assertEqual(len(found), 3)  # light, dark and paper
        for palette in found:
            for name in ("ink", "soft", "link", "critical", "high", "medium", "low", "good", "open"):
                for ground in ("page", "band", *(("mark",) if "mark" in palette and name in ("ink", "link") else ())):
                    first, second = sorted((light(palette[name]), light(palette[ground])), reverse=True)
                    self.assertGreaterEqual((first + 0.05) / (second + 0.05), 4.5, f"{name} on {ground}")

    def test_without_values_there_are_no_filters(self):
        text = pages.html(invented.report(0, sources=1), ("en",))["report.en.html"]
        self.assertNotIn("<fieldset", text)
        self.assertEqual(Page(text).wrong, [])


class MarkdownTests(unittest.TestCase):
    report = HtmlTests.report

    def test_every_table_keeps_its_shape(self):
        for name, text in pages.markdown(self.report, ("en", "ar")).items():
            columns, fence = 0, ""
            for line in text.splitlines():
                if line.startswith("```"):
                    fence = "" if fence and line == fence else fence or re.match("`+", line)[0]
                    continue
                if fence:
                    continue
                if line.startswith("|"):
                    cells = len(re.findall(r"(?<!\\)\|", line)) - 1
                    columns = columns or cells
                    self.assertEqual(cells, columns, f"{name}: {line}")
                else:
                    columns = 0
            self.assertEqual(fence, "")

    def test_text_opens_nothing(self):
        for text in invented.HOSTILE:
            for whole in (text, f"x {text}"):
                shown = markdown.plain(whole)
                bare = re.sub(r"\\.", "", shown.replace("<!-- -->", ""))
                self.assertNotRegex(bare, r"[<>`*_\[\]|~$&]")
                self.assertNotRegex(shown, r"(?i)https?:|www\.|[@#]\w")
                self.assertNotRegex(shown, r"^([-+=#]|\d+[.)])")
        self.assertEqual(markdown.plain("1. one"), "1\\. one")
        self.assertEqual(markdown.plain("# title"), "\\# title")
        self.assertEqual(markdown.plain("write to @team about #12"), "write to @<!-- -->team about #<!-- -->12")

    def test_code_keeps_its_ticks_and_bars(self):
        self.assertEqual(markdown.code("a`b|c", True), "``a`b\\|c``")
        self.assertEqual(markdown.code("`x`"), "`` `x` ``")
        self.assertEqual(markdown.code("\u202ex"), "`[U+202E]x`")
        self.assertEqual(list(markdown.Writer(d.Document("en", "x", True, ())).lines(d.Excerpt("````\n# x\n```"))), ["`````text\n````\n# x\n```\n`````"])

    def test_links_stay_inside_the_files(self):
        files = pages.markdown(self.report, ("en", "ar"))
        ids = {name: set(re.findall(r'<a id="([\w-]+)"></a>', text)) for name, text in files.items()}
        for name, text in files.items():
            prose = re.sub(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)", "", re.sub(r"(?ms)^(`{3,})text$.*?^\1$", "", text))
            links = re.findall(r"(?<!\\)\]\(([^)]*)\)", prose)
            self.assertGreater(len(links), 20)
            for link in links:
                file, _, target = link.partition("#")
                self.assertIn(file or name, files)
                self.assertTrue(not target or target in ids[file or name], link)

    def test_arabic_is_wrapped(self):
        text = pages.markdown(self.report, ("ar",))["report.ar.md"]
        self.assertTrue(text.startswith('<div dir="rtl">\n\n# '))
        self.assertTrue(text.endswith("\n\n</div>\n"))
        self.assertEqual(text.count(markdown.ISOLATE), text.count(markdown.END))
        self.assertGreater(text.count(markdown.ISOLATE), 100)


class WordTests(unittest.TestCase):
    def catalog(self, column: int) -> Messages:
        rows = [*texts.TEXTS.items(), *((f"{g}.{k}", v) for g, names in texts.VALUES.items() for k, v in names.items()), *((f"sentence.{n}", pair) for n, pair in enumerate(texts.SENTENCES.items()))]
        found = Messages(language=texts.LANGUAGES[column])
        for line, (name, pair) in enumerate(rows, 1):
            found.add(Message(name, pair[column], line))
        return found

    def test_both_languages_say_the_same(self):
        english, arabic = self.catalog(0), self.catalog(1)
        self.assertEqual([(p.kind, p.told) for p in compare_catalogs(english, arabic, ("en", "ar")).points], [])
        arabic.items["limit support"] = Message("limit support", "مدعومة.", 1)
        self.assertNotEqual(compare_catalogs(english, arabic, ("en", "ar")).points, ())

    def test_no_word_is_left_over_or_missing(self):
        code = "".join((ROOT / "src/kazproof/report" / name).read_text(encoding="utf-8") for name in ("compose.py", "pages.py", "texts.py", "pdf.py", "xlsx.py", "change.py", "board.py"))
        for name in texts.TEXTS:
            self.assertGreater(len(re.findall(f'"{re.escape(name)}"', code)), 1, name)
        for first, second in texts.TEXTS.values():
            self.assertEqual(Counter(re.findall(r"\{\w+\}", first)), Counter(re.findall(r"\{\w+\}", second)))

    def test_the_window_has_what_a_report_sends_people_to(self):
        """A report names the button or the page beside a command, in the words that stand there."""
        folder = ROOT / "src/kazproof/interfaces/window/web/texts"
        for column, language in enumerate(texts.LANGUAGES):
            shown = {k: v for file in folder.glob(f"*.{language}.json") for k, v in json.loads(file.read_text(encoding="utf-8")).items()}
            page = {x: shown[f"{x}.title"] for x in ("review", "correct", "approve", "reports")}
            wanted = {**{k: [v] for k, v in page.items()}, "care": [shown["approve.care"]], "settings": [shown["reports.set.title"]], "needs": [shown["needs.title"]], "new": [shown["start.new"]], "check": [shown["results.check"], shown["results.title"]]}
            quoted = lambda text: re.findall("“(.+?)”|«(.+?)»", text)  # noqa: E731
            self.assertEqual({k: ["".join(x) for x in quoted(v[column])] for k, v in texts.VALUES["window"].items()}, wanted)
            self.assertEqual(["".join(x) for x in quoted(texts.TEXTS["waits window"][column])], [page["review"], page["correct"]])

    def test_no_command_stands_alone(self):
        """Whoever only knows the window cannot type a command."""
        report = invented.report(48)
        for language, said in (("en", " (in the window: "), ("ar", " (في النافذة: ")):
            page = pages.markdown(report, (language,))[f"report.{language}.md"].translate({0x2068: None, 0x2069: None})
            found = re.findall(r"`kazproof [a-z ]+`(.{0,20})", page)
            self.assertGreater(len(found), 4)
            self.assertEqual({x[:len(said)] for x in found}, {said})

    def test_a_stored_reason_with_a_command_names_the_page_too(self):
        """Such reasons were stored by earlier versions, and a person can write one."""
        report = invented.report(48)
        first = next(f for f in report.findings if f.outstanding)
        report = replace(report, findings=tuple(replace(f, reason="Look again with kazproof review decide, then run kazproof fix show") if f.id == first.id else f for f in report.findings))
        for language, said in (("en", "(in the window: the page “Review”, the page “Corrections”)"), ("ar", "(في النافذة: صفحة «المراجعة»، صفحة «التصحيحات»)")):
            page = pages.markdown(report, (language,))[f"report.{language}.md"].translate({0x2068: None, 0x2069: None})
            self.assertIn(said, page)

    def test_every_button_that_a_sentence_names_is_there(self):
        folder, own = ROOT / "src/kazproof/interfaces/window/web/texts", {"check": "results", "review": "review", "correct": "correct", "approve": "approve", "care": "approve", "reports": "reports", "new": "start", "settings": "reports"}
        for command, (page, button) in advice.COMMANDS.items():
            with self.subTest(command):
                self.assertIn(page, texts.VALUES["window"])
                self.assertIn(button, {"", *json.loads((folder / f"{own[page]}.en.json").read_text(encoding="utf-8")).values()})

    def test_every_value_has_a_name(self):
        for group, values in (("owner", r.OWNERS), ("severity", r.SEVERITIES), ("status", r.STATUSES), ("question", r.QUESTIONS), ("role", r.QUESTIONS), ("since", view.SINCE), ("work", upcoming.KINDS), ("side", (board.REVIEW,)), ("kept", ("audit", *LABELS)), ("kept standing", ("current", "expired", "superseded", "revoked")), ("open", view.OPEN_KINDS), ("settles", view.OPEN_KINDS), ("action", r.OWNERS)):
            self.assertEqual(set(texts.VALUES[group]), set(values), group)
        used = {kind for sentences in IMPACT.values() for kind in sentences if kind}
        for file in (ROOT / "src/kazproof/compare").glob("*.py"):
            used |= set(re.findall(r'\bPart\(\s*"(\w+)"', file.read_text(encoding="utf-8")))
        self.assertGreater(len(used), 30)
        self.assertLessEqual(used, set(texts.VALUES["difference"]))

    def test_effects_are_told_in_arabic(self):
        for sentences in IMPACT.values():
            self.assertLessEqual(set(sentences.values()), set(texts.SENTENCES))
        composer = Composer(invented.report(1), "ar")
        self.assertEqual(composer.told("Readers meet two names for one thing."), ("يجد القرّاء اسمين لشيء واحد.",))
        self.assertEqual(composer.told("Something else."), (d.Quote("Something else.", "en"),))

    def test_fixed_sentences_keep_the_words_of_documents_apart(self):
        told = Composer(invented.report(1), "ar").told("The passage “Refunds take 2 days” says at most 2 days, the Arabic version says at most 8 days")
        self.assertEqual(told, ("في الأصل «", d.Name("Refunds take 2 days"), "»: يومان كحد أقصى. وفي النسخة العربية: 8 أيام كحد أقصى"))
        self.assertEqual(Composer(invented.report(1), "en").told("Decide which of the sources is right."), (d.Name("Decide which of the sources is right."),))

    def test_arabic_passages_run_to_the_left(self):
        """Code and tables do not, whatever words are in them."""
        for text, side in (("تُعاد الكتب خلال 14 يومًا.\n\n- من تاريخ الاستعارة", "rtl"), ("name = 1\nسنة", "ltr"), ("| الاسم | 1 |", "ltr"), ('"اسم": {"a": 1}', "ltr"), ("Two days", "ltr"), ("14", "ltr")):
            self.assertEqual(d.reading(text), side, text)
            self.assertIn(f'<pre dir="{side}">', html.Writer(d.Document("ar", "T", False, ()), "", "").block(d.Excerpt(text)))

    def test_values_are_counted_as_the_language_does(self):
        for language, item, expected in (
            ("en", view.Value("number", "1", "day"), "1 day"), ("en", view.Value("number", "30", "day", "le"), "at most 30 days"), ("en", view.Value("number", "2", "workday"), "2 business days"),
            ("ar", view.Value("number", "3", "day"), "3 أيام"), ("ar", view.Value("number", "30", "day"), "30 يومًا"), ("ar", view.Value("number", "100", "day"), "100 يوم"), ("ar", view.Value("number", "105", "day"), "105 أيام"),
            ("ar", view.Value("number", "1.5", "hour"), "1.5 ساعة"), ("ar", view.Value("number", "5", "GB/s"), "5 GB/s"), ("ar", view.Value("number", "5", "day", "ge"), "5 أيام كحد أدنى"),
            ("ar", view.Value("truth", "true"), "نعم"), ("en", view.Value("truth", "false"), "no"), ("ar", view.Value("nothing", "nothing"), "لا شيء"), ("en", view.Value("text", "a  b"), "a b"), ("en", view.Value("list", "a, b"), "a, b"),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(said(texts.Words(language).value(item)), expected)

    def test_long_texts_end_between_words(self):
        self.assertEqual(texts.shorten("one two three four", 12), "one two…")
        self.assertEqual(texts.shorten("x" * 20, 12), "x" * 12 + "…")
        self.assertEqual(texts.shorten("one two", 12), "one two")


class RealTests(Cases):
    def test_a_report_of_a_real_audit(self):
        self.changed()
        folder = self.root / "out"
        self.run_json("report", self.config, "--output", folder, "--in", "en", "--in", "ar", "--format", "html", "--format", "markdown")
        self.assertEqual({p.name for p in folder.iterdir()} - {"manifest.json"}, {f"{n}.{x}.{e}" for n in ("brief", "report") for x in ("en", "ar") for e in ("html", "md")})
        text = {p.name: p.read_text(encoding="utf-8") for p in folder.iterdir()}
        for name in ("report.en.html", "report.ar.html"):
            self.assertEqual(Page(text[name]).wrong, [])
        shown = " ".join(Page(text["brief.en.html"]).text.split())
        self.assertIn("“Records on the Regulated plan are kept for 30 days.” Found: 14 days", shown)
        self.assertIn("الموجود فعلًا: 14 يومًا", Page(text["brief.ar.html"]).text)
        self.assertNotIn(findings.UNRATED, text["report.en.html"])
        self.assertIn("Nobody has rated the effect.", text["report.en.html"])

    def test_a_limit_is_told_as_a_limit(self):
        claims = self.root / "claims.toml"
        text = claims.read_text(encoding="utf-8")
        claims.write_text(text.replace('operator = "eq"', 'operator = "le"'), encoding="utf-8", newline="\n")
        self.cli("claims", self.config, claims)
        self.cli("audit", self.config, code=None)
        stated = [p.stated for p in self.view().places if p.stated and p.stated.form == "number"]
        self.assertEqual({x.relation for x in stated}, {"le"})
        self.assertEqual(said(texts.Words("en").value(stated[0])), "at most 30 days")

    def test_a_folder_alone_gives_pages(self):
        folder = self.root / "out"
        self.run_json("report", self.config, "--output", folder)
        self.assertEqual({p.name for p in folder.iterdir()}, {"manifest.json", "brief.en.html", "report.en.html"})

    def test_a_selection_is_told_on_top(self):
        self.changed()
        report = select(self.view(), {"owner": ["product"], "language": ["en"]})
        for language, expected in (("en", "This is only a part of the audit: Responsible: Product; Language: English. Left out:"), ("ar", "هذا جزء من التدقيق فقط: الجهة المسؤولة: المنتج؛ اللغة: الإنجليزية.")):
            for document in (Composer(report, language).brief(), Composer(report, language).detailed()):
                self.assertTrue(any(isinstance(b, d.Paragraph) and b.tone == "warning" and said(b.text).startswith(expected) for b in document.blocks))


if __name__ == "__main__":
    unittest.main()
