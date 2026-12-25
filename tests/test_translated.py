"""Compare pages with their versions in another language. Labelled sets measure it, single cases explain it."""
from __future__ import annotations

from collections.abc import Sequence
from itertools import permutations
import json
from pathlib import Path
import random
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from kazproof.compare import translated as pairing
from kazproof.compare.published import Point
from kazproof.compare.translated import Scale, Sense, name_of
from kazproof.evidence.points import key, written
from kazproof.extract.text import blanked
from kazproof.sources.translations import Exemption, Labels, Term, Translation, Way, alone, missing_fields, origin, places
from support.site import page, told
from support.translation import differences, examined, parts, together, translated

EN = "# Delete records\n\nOnly administrators can delete records.\n\nRecords are kept for 30 days.\n"
AR = "# حذف السجلات\n\nيمكن للمسؤولين فقط حذف السجلات.\n\nتُحفظ السجلات لمدة 30 يومًا.\n"


class LabelledTests(unittest.TestCase):
    def test_first_set(self):
        self.assertEqual(differences("translations.toml"), ([], 55, 60))

    def test_second_set(self):
        self.assertEqual(differences("translations-check.toml"), ([], 30, 24))

    def test_times(self):
        self.assertEqual(differences("translations-times.toml"), ([], 37, 24))

    def test_third_set(self):
        self.assertEqual(differences("translations-unseen.toml"), ([], 36, 31))


class PlaceTests(unittest.TestCase):
    def spec(self, *pages: tuple[str, str], versions: str = "docs", languages: tuple[str, ...] = ("ar", "pt-BR"), **more) -> Translation:
        return Translation("t", "docs", versions, "en", languages, more.pop("known", languages), tuple(Way(version, written) for written, version in pages), **more)

    def found(self, spec: Translation, *paths: str) -> list[tuple[str, str, str]]:
        return [(p.original, p.path, p.language) for p in places(spec, spec.pages, paths)]

    def test_every_original_has_a_place_for_each_language(self):
        spec = self.spec(("{lang}/{page}.md", "{lang}/{page}.md"), names={"pt-BR": "pt_br"})
        self.assertEqual(self.found(spec, "en/a/b.md", "ar/x.md", "de/y.md", "en/c.txt"), [("en/a/b.md", "ar/a/b.md", "ar"), ("en/a/b.md", "pt_br/a/b.md", "pt-BR")])

    def test_originals_without_a_language_in_their_path(self):
        spec = self.spec(("{page}.md", "{page}.{lang}.md"))
        self.assertEqual(self.found(spec, "a.md", "a.ar.md", "b/c.md")[:2], [("a.md", "a.ar.md", "ar"), ("a.md", "a.pt-BR.md", "pt-BR")])
        self.assertEqual([x[0] for x in self.found(spec, "a.md", "a.ar.md", "a.fr.md")], ["a.md", "a.md", "a.fr.md", "a.fr.md"])  # `fr` is unknown here,
        self.assertEqual([x[0] for x in self.found(self.spec(("{page}.md", "{page}.{lang}.md"), known=("ar", "pt-BR", "fr")), "a.md", "a.ar.md", "a.fr.md")], ["a.md", "a.md"])  # and here it is not.

    def test_origin_of_a_version(self):
        spec = self.spec(("{lang}/{page}.md", "{lang}/{page}.md"), names={"pt-BR": "pt_br"})
        self.assertEqual([(x.original, x.language) if (x := origin(spec, spec.pages, p)) else None for p in ("pt_br/a.md", "ar/b/c.md", "en/a.md", "fr/a.md")], [("en/a.md", "pt-BR"), ("en/b/c.md", "ar"), None, None])

    def test_versions_that_hold_their_original(self):
        spec = self.spec(("", "{lang}/app.po"))
        self.assertEqual([(p.original, p.path, p.language) for p in alone(spec, spec.pages, ("ar/app.po", "en/app.po", "ar/b.po"))], [("ar/app.po", "ar/app.po", "ar")])

    def test_fields_that_only_one_side_has(self):
        self.assertEqual(missing_fields(Way("{lang}/{page}.md", "{version}/{page}.md")), {"version"})
        self.assertEqual(missing_fields(Way("{lang}.po")), set())


class PageTests(unittest.TestCase):
    def one(self, docs, path: str = "ar/a.md", **options) -> list[str]:
        return told(translated(docs, **options).page(path))

    def test_the_same_page_is_proven_with_its_measure(self):
        found = translated({"en/a.md": EN, "ar/a.md": AR}).page("ar/a.md")
        self.assertEqual((told(found), found.says), ([], "3 of 3 passages have the same figures, denials and conditions in the Arabic version"))
        self.assertEqual({*found.reads}, {"file:source:docs en/a.md", "file:source:docs ar/a.md"})

    def test_both_directions(self):
        self.assertEqual(self.one({"en/a.md": EN, "ar/a.md": AR}, "en/a.md", original="ar", languages=("en",)), [])
        found = self.one({"en/a.md": EN.replace("Only administrators", "All users"), "ar/a.md": AR}, "en/a.md", original="ar", languages=("en",))
        self.assertEqual([x.partition(":")[0] for x in found], ["High scope"])

    def test_a_missing_page(self):
        self.assertEqual(self.one({"en/a.md": EN}), ["Medium page: There is no Arabic version of en/a.md. It belongs at ar/a.md"])
        self.assertEqual(self.one({"en/a.md": EN}, fallback={"ar": "en"}), ["Low page: There is no Arabic version of en/a.md. Readers get it in English, as the project declares"])
        self.assertEqual(self.one({"en/a.md": EN}, "fr/a.md", languages=("fr",)), ["Medium page: There is no French version of en/a.md. It belongs at fr/a.md"])

    def test_drafts_and_old_pages_need_no_version(self):
        self.assertEqual(self.one({"en/a.md": f"---\ndraft: true\n---\n{EN}"}), [])
        self.assertEqual(self.one({"en/a.md": f"---\nstatus: archived\n---\n{EN}"}), [])
        self.assertEqual(self.one({"en/a.md": EN.replace("\n\n", "\n\nNo longer valid. This page is kept for the record.\n\n", 1)}), [])
        self.assertEqual(self.one({"en/a.md": EN + "\nAn old card is no longer valid.\n"}), ["Medium page: There is no Arabic version of en/a.md. It belongs at ar/a.md"])
        self.assertEqual(self.one({"en/a.md": f"---\ndraft: true\n---\n{EN}", "ar/a.md": AR}), ["High draft: The original is a draft, the Arabic version does not say so"])
        self.assertEqual(self.one({"en/a.md": EN, "ar/a.md": f"---\ndraft: true\n---\n{AR.replace('30', '14')}"}), ["Medium draft: The Arabic version is a draft, the original is valid"])

    def test_what_cannot_be_read_is_open(self):
        self.assertTrue(self.one({"en/a.md": EN, "ar/a.md": b"\xff\xfe\x00"})[0].startswith("open Medium page: ar/a.md cannot be read"))
        self.assertTrue(self.one({"en/a.md": b"\xc3\x28", "ar/a.md": AR})[0].startswith("open Medium page: en/a.md cannot be read"))
        self.assertEqual(self.one({"en/a.md": EN, "ar/a.md": AR}, "ar/b.md"), ["open Medium page: No original belongs to ar/b.md any more"])

    def test_a_language_without_vocabulary(self):
        fr = "# Supprimer\n\nSeuls les administrateurs peuvent supprimer.\n\nConservé pendant 14 jours.\n"
        found = self.one({"en/a.md": EN, "fr/a.md": fr}, "fr/a.md", languages=("fr",))
        self.assertEqual([x.partition(":")[0] for x in found], ["High value", "open Medium unread"])

    def test_versions_in_a_source_of_their_own(self):
        found = translated({"en/a.md": EN, "en/b.md": EN}, {"a.md": AR.replace("30", "14")}, pages=(Way("{page}.md", "en/{page}.md"),))
        self.assertEqual({p: [x.partition(":")[0] for x in told(found.page(p))] for p in found.pages}, {"a.md": ["High value"], "b.md": ["Medium page"]})

    def test_links_can_name_pages_that_do_not_exist_yet(self):
        docs = {"en/a.md": "# A\n\nRead [the guide](b.md) first.\n", "en/b.md": EN, "ar/a.md": "# أ\n\nاقرأ [الدليل](b.md) أولًا.\n"}
        found = translated(docs)
        self.assertEqual(told(found.page("ar/a.md")), [])
        self.assertEqual([x.partition(":")[0] for x in told(found.page("ar/b.md"))], ["Medium page"])
        docs |= {"ar/a.md": docs["ar/a.md"].replace("b.md", "../en/b.md"), "ar/b.md": AR}
        self.assertEqual([x.partition(":")[0] for x in self.one(docs)], ["Low link"])

    def test_captured_pages(self):
        body = "<h1>Delete records</h1><p>Only administrators can delete records.</p><p class='x'>Kept for 30 days.</p>"
        other = "<h1>حذف السجلات</h1><p>يمكن للمسؤولين فقط حذف السجلات.</p><p class='x'>تُحفظ لمدة 30 يومًا.</p>"
        ways = {"pages": (Way("{lang}/{page}.html", "{lang}/{page}.html"),), "content": "main"}
        self.assertEqual(self.one({"en/a.html": page(body), "ar/a.html": page(other, "ar")}, "ar/a.html", **ways), [])
        hidden = page(other, "ar", head='<link rel="stylesheet" href="/a.css">')
        self.assertEqual([x.partition(":")[0] for x in self.one({"en/a.html": page(body), "ar/a.html": hidden, "a.css": ".x { display: none }"}, "ar/a.html", **ways)], ["Medium missing"])
        self.assertEqual([x.partition(":")[0] for x in self.one({"en/a.html": page(body), "ar/a.html": hidden}, "ar/a.html", **ways)], ["open Medium unread"])
        self.assertEqual(self.one({"en/a.html": page(body), "ar/a.html": page(other, "ar").replace('lang="ar"', 'lang="en"')}, "ar/a.html", **ways), ["Medium language: ar/a.html says that it is in en, it should be in ar"])
        self.assertTrue(self.one({"en/a.html": page(body), "ar/a.html": page(other, "ar")}, "ar/a.html", **{**ways, "content": "#text"})[0].startswith("open Medium page: en/a.html"))

    def test_an_error_page_is_no_translation(self):
        self.assertEqual([x.partition(":")[0] for x in self.one({"en/a.md": EN, "ar/a.md": "# الصفحة غير موجودة\n\nتعذر العثور على الصفحة.\n"})], ["High page"])

    def test_a_version_without_an_original(self):
        spec = translated([{"en/a.md": EN, "en/b.md": EN, "ar/a.md": AR, "ar/b.md": AR}, {"en/a.md": EN, "ar/a.md": AR, "ar/b.md": AR, "ar/c.md": AR}])
        self.assertEqual({p: told(spec.stray(p)) for p in spec.strays}, {
            "ar/b.md": ["Medium origin: The original en/b.md was removed, the Arabic version ar/b.md is still there"], "ar/c.md": ["Low origin: There is no original for ar/c.md. It belongs at en/c.md"]})
        self.assertEqual({p.kind for p in spec.pairs()}, {"page", "origin"})

    def test_a_person_has_to_confirm_if_the_project_asks_for_it(self):
        found = translated({"en/a.md": EN, "ar/a.md": AR}, review=True)
        self.assertEqual(told(found.page("ar/a.md")), ["open Medium review: Nobody who knows Arabic has confirmed ar/a.md yet. Record it with kazproof review decide"])
        wrong = translated({"en/a.md": EN, "ar/a.md": AR.replace("30", "14")}, review=True)
        self.assertEqual([x.partition(":")[0] for x in told(wrong.page("ar/a.md"))], ["High value"])


class CombinedTests(unittest.TestCase):
    """Sections of labelled pages in random company. What is told about one must not depend on the others."""

    def setUp(self):
        self.right, self.wrong = parts("translations.toml", "translations-check.toml", "translations-unseen.toml")

    def test_right_sections_stay_right_in_any_order(self):
        chance = random.Random(11)
        for _ in range(60):
            sections = chance.sample(self.right, chance.randrange(2, 6))
            order = chance.sample(range(len(sections)), len(sections))
            with self.subTest(order=order, sections=[x.partition("\n")[0] for x, _ in sections]):
                self.assertEqual(together(sections, order), [])

    def test_sections_with_few_common_words_find_each_other(self):
        lunch = "## Lunch\n\nLunch is served at 1:15 pm.", "## الغداء\n\nيُقدَّم الغداء في الساعة 1:15."
        season = "## Season\n\nThe pool is open in July and August.", "## الموسم\n\nالمسبح مفتوح في تموز وآب."
        for sections in ([lunch, season], [season, lunch]):
            self.assertEqual(together(sections, [1, 0]), [])
        access = "## Access\n\nOnly administrators can delete a workspace.", "## الوصول\n\nلا يمكن لأحد حذف مساحة العمل إلا المسؤولون."
        found = together([access, (lunch[0], season[1])])  # An unrelated section stands in the same place.
        self.assertEqual([x.partition(":")[0] for x in found], ["Medium section", "Low added", "Low added"])
        self.assertIn("“Lunch”", " ".join(found))

    def test_sections_without_a_vocabulary_stay_in_their_place(self):
        """A wrong figure leaves two passages without anything in common."""
        english = "# Office\n\n## Lunch\n\nLunch takes 45 minutes.\n\n## Parking\n\nThere are 20 places.\n"
        french = "# Bureau\n\n## Déjeuner\n\nLe déjeuner dure 60 minutes.\n\n## Stationnement\n\nIl y a 20 places.\n"
        found = told(translated({"en/a.md": english, "fr/a.md": french}, languages=("fr",)).page("fr/a.md"))
        self.assertEqual([x for x in found if "vocabulary" not in x], ["High value: The passage “Lunch takes 45 minutes.” says 45 minutes, the French version says 60"])

    def test_sections_that_are_nearly_equal(self):
        """Tables and short sections with the same words and other figures, in the order of the languages' alphabets."""
        def page(names: Sequence[str], text: str, order: Sequence[int]) -> str:
            return "\n\n".join(("# P", *(f"## {names[n]}\n\n{text.format(5 * n + 5, 10 * n + 10)}" for n in order))) + "\n"
        english = ("Seats", "Projects", "Keys", "Guests"), "| Plan | Number |\n| --- | --- |\n| Basic | {0} |\n| Team | {1} |"
        arabic = ("المقاعد", "المشاريع", "المفاتيح", "الضيوف"), "| الخطة | العدد |\n| --- | --- |\n| الأساسية | {0} |\n| الفريق | {1} |"
        for order in permutations(range(4)):
            self.assertEqual(told(examined({"original": page(*english, range(4)), "version": page(*arabic, order)})), [], order)
        wrong = page(*arabic, (2, 0, 3, 1)).replace("| 15 |", "| 16 |")
        self.assertEqual([x for x in told(examined({"original": page(*english, range(4)), "version": wrong})) if "16" not in x], [])
        self.assertTrue(any("High value" in x and "16" in x for x in told(examined({"original": page(*english, range(4)), "version": wrong}))))

    def test_sections_of_unknown_words_keep_their_figures(self):
        original = "# P\n\n## Season\n\nThe pool is open in July and August.\n\n## Children\n\nChildren under 16 need a companion.\n"
        version = "# ص\n\n## الأطفال\n\nيحتاج الأطفال دون سن 16 عامًا إلى مرافق.\n\n## الموسم\n\nالمسبح مفتوح في يوليو وأغسطس.\n"
        self.assertEqual(told(examined({"original": original, "version": version})), [])

    def test_a_section_in_the_place_of_another_one(self):
        original = "# P\n\n## Season\n\nThe pool is open in July and August.\n\n## Billing\n\nWe send the invoice on the first day of the month.\n"
        version = "# ص\n\n## الخطط\n\n| الخطة | السعر |\n| --- | --- |\n| الأساسية | 5 |\n\n## الفوترة\n\nنرسل الفاتورة في اليوم الأول من الشهر.\n"
        reports = told(examined({"original": original, "version": version}))
        self.assertTrue(any("section: The section “Season”" in x for x in reports), reports)
        self.assertTrue(any("added" in x and "الخطط" in x for x in reports), reports)
        self.assertFalse(any("Billing" in x or "invoice" in x for x in reports), reports)

    def test_a_lost_section_names_its_picture(self):
        original = "# P\n\n## Start\n\n![The start button](start.png)\n\nPress the button to start the engine.\n\n## Billing\n\nWe send the invoice by mail.\n"
        version = "# ص\n\n## الفوترة\n\nنرسل الفاتورة بالبريد.\n"
        reports = told(examined({"original": original, "version": version}))
        self.assertEqual([x.partition(":")[0] for x in reports], ["Medium section"], reports)

    def test_a_defect_is_told_the_same_way_everywhere(self):
        chance = random.Random(12)
        for defect in self.wrong:
            near = chance.sample(self.right, 3)
            place = chance.randrange(4)
            with self.subTest(defect[0].partition("\n")[0], near=[x.partition("\n")[0] for x, _ in near]):
                self.assertEqual(sorted(together([*near[:place], defect, *near[place:]])), sorted(together([defect])))


class ScaleTests(unittest.TestCase):
    """How alike two passages are, before anything is said about them."""

    def alike(self, english: str, arabic: str) -> float:
        return Scale([]).alike(Sense(english, "en", "ar"), Sense(arabic, "ar", "en"))

    def test_the_same_word_that_nobody_knows(self):
        self.assertEqual(self.alike("zorvex", "zorvex"), 1.0)
        self.assertLess(self.alike("zorvex", "quillo"), 0.4)

    def test_amounts_and_days_speak_for_a_pair(self):
        day = self.alike("Kept for one day.", "يُحفظ لمدة 24 ساعة.")
        self.assertGreater(day, self.alike("Kept for three days.", "يُحفظ لمدة 24 ساعة."))
        self.assertGreater(day, 0.5)
        self.assertEqual(day, self.alike("Kept for 24 hours.", "يُحفظ لمدة يوم واحد."))
        self.assertGreater(self.alike("Lunch is at 1:15 pm.", "الغداء في الساعة 1:15."), self.alike("Lunch is at 1:20 pm.", "الغداء في الساعة 1:15.") + 0.05)
        self.assertGreater(self.alike("We send it on Monday.", "نرسله يوم الاثنين."), self.alike("We send it on Monday.", "نرسله يوم الثلاثاء.") + 0.05)

    def test_a_sentence_too_many_makes_a_merged_passage_unlikely(self):
        one, two = (Sense(f"احفظ الملف {x}", "ar", "en") for x in ("زوي", "زوي" * 10))
        file, scale = Sense("Save the file.", "en", "ar"), Scale([])
        self.assertEqual(scale.gain(file, one, 2), scale.gain(file, two, 2))
        self.assertGreater(scale.gain(file, one, 3), scale.gain(file, two, 3) + 0.1)


class RuleTests(unittest.TestCase):
    """One small page for each rule that the labelled sets do not decide."""

    def one(self, original: str, version: str, tag: str = "ar") -> list[str]:
        return told(translated({"en/a.md": original, f"{tag}/a.md": version}, languages=(tag,)).page(f"{tag}/a.md"))

    def test_words_are_quoted_as_they_stand_on_the_page(self):
        """A reader looks for them there. Rules compare them without accents and with one form of each letter."""
        self.assertEqual(self.one("Members can restore records.", "يمكن للمسؤولين استعادة السجلات."),
                         ["High scope: The passage “Members can restore records.” differs: “Members” became “للمسؤولين”"])

    def test_sentences_are_joined_and_split(self):
        for original, version in (
                ("Open the file. Choose a format. Click Save.", "افتح الملف واختر التنسيق ثم انقر فوق حفظ."),
                ("Exports are kept for 30 days and are deleted after that, so download them early.", "تُحفظ ملفات التصدير لمدة 30 يومًا. ثم تُحذف. لذلك نزّلها مبكرًا.")):
            with self.subTest(original):
                self.assertEqual(self.one(original, version), [])

    def test_a_neighbour_does_not_hide_a_missing_sentence(self):
        plans = "The basic plan has 5 seats, the large plan has 25 seats.", "تشمل الخطة الأساسية 5 مقاعد، وتشمل الخطة الكبيرة 25 مقعدًا."
        self.assertEqual(self.one(plans[0] + " Choose a format.", plans[1]), ["Medium missing: The sentence “Choose a format.” is missing in the Arabic version"])
        self.assertEqual(self.one("Open `config/server.yaml` and set the port: Download links expire after 24 hours. The office is open every day except Friday.",
                                  "افتح `config/server.yaml` وعيّن المنفذ: تنتهي صلاحية روابط التنزيل بعد يوم واحد."),
                         ["High missing: The sentence “The office is open every day except Friday.” is missing in the Arabic version"])

    def test_a_figure_that_moved_is_a_question(self):
        self.assertEqual(self.one("Exports are deleted. Administrators can restore them within 30 days.", "تُحذف ملفات التصدير بعد 30 يومًا. ويمكن للمسؤولين استعادتها."),
                         ["open Medium value: The passage “Administrators can restore them within 30 days.” says 30 days, the Arabic version says it in “تُحذف ملفات التصدير بعد 30 يومًا.”"])
        found = self.one("The files are deleted after 30 days, and only administrators can restore them.\n\nEvery member can read the files.",
                         "تُحذف الملفات، ولا يمكن استعادتها إلا للمسؤولين.\n\nخلال 30 يومًا يمكن لكل عضو قراءة الملفات.")
        self.assertEqual([x.partition(":")[0] for x in found], ["open Medium value"])

    def test_a_doubt_is_no_certain_difference(self):
        self.assertEqual(self.one("To add a policy, your organization must verify the domain.", "لإضافة سياسة، على مؤسستك إثبات ملكية النطاق."),
                         ["open Medium meaning: The passage “To add a policy, your organization must verify the domain.” may differ: no word says that this is a duty"])

    def test_unknown_words_prove_nothing(self):
        names = (("quorl", "bandrix", "flims"), ("tresk", "nubble", "gorps"), ("plinth", "cromlech", "tarries"), ("zither", "mandrel", "squeaks"))
        version = "تطنّ السدفة في الدجى.\n\nيخفق النجاد على العتبة.\n\nتهمس الأسنّة للغدير.\n\nيرتجّ الخوان من القعقعة."
        found = self.one("\n\n".join(f"The {a} of the {b} {c}." for a, b, c in names), version)
        self.assertEqual(found, ["open Medium unread: KazProof compared the numbers, denials and conditions here, not the words. 4 of 4 passages share too few words to tell whether both say the same: “The quorl of the bandrix flims.”, “The tresk of the nubble gorps.”, “The plinth of the cromlech tarries.”, “The zither of the mandrel squeaks.”"])

    def test_figures_and_lengths_pair_passages_of_an_unknown_language(self):
        found = self.one("Exports are kept for 30 days.\n\nOnly administrators can delete them.\n\nAsk them.", "Les exports sont conservés pendant 30 jours.\n\nDemandez-leur.", "fr")
        self.assertEqual(found, ["open High missing: The passage “Only administrators can delete them.” is missing in the French version",
                                 "open Medium unread: There is no vocabulary for French, so only figures, code, links and the number of passages were compared"])

    def test_a_long_warning_is_one_report(self):
        self.assertEqual(self.one("> [!WARNING]\n> Deleted records cannot be restored.\n>\n> Export the records first.\n", "لا يمكن استعادة السجلات المحذوفة.\n\nصدّر السجلات أولًا.\n"),
                         ["Medium notice: The warning “Deleted records cannot be restored.” is ordinary text in the Arabic version"])

    def test_code_and_examples(self):
        self.assertEqual(self.one("Run `records export --days 30`.", "شغّل `30 records export --days`."), ["High direction: “records export --days 30” reads “30 records export --days”, its parts changed places"])
        self.assertEqual(self.one("Run `records export`.", "شغّل `records \u200fexport`."), ["High direction: “records export” contains characters that nobody sees, so a copy of it does not work"])
        self.assertEqual(self.one('```sh\necho "The export is finished"\n```', '```sh\necho "انتهى التصدير"\n```'), [])
        self.assertEqual(self.one('```sh\necho "The export is finished"\n```', '```sh\necho "OK"\n```'), [])
        self.assertEqual([x.partition(":")[0] for x in self.one('```sh\nkit export "csv"\n```', '```sh\nkit export "جدول"\n```')], ["High code"])  # One word can be a value.
        self.assertEqual([x.partition(":")[0] for x in self.one('```sh\necho "The export is finished"\n```', '```sh\nprint "انتهى التصدير"\n```')], ["High code"])
        self.assertEqual([x.partition(":")[0] for x in self.one("The message is `3 files`.", "الرسالة هي `3 ملف`.")], ["High code"])  # The grammar of code is nobody's business.

    def test_thousands_of_code_pieces_in_one_paragraph(self):
        """A long list of names in both languages, once the same and once with other names. The first ones that differ are told, and the page is not looked at for minutes."""
        written = lambda name, and_: and_.join(f"`{name}-{n}`" for n in range(1500))  # noqa: E731
        began = time.perf_counter()
        self.assertEqual(self.one(f"Use {written('limit', ', ')} together.", f"استخدم {written('limit', '، ')} معًا."), [])
        with patch.object(pairing, "SequenceMatcher", side_effect=pairing.SequenceMatcher) as compared:
            found = self.one(f"Use {written('limit', ', ')} together.", f"استخدم {written('depth', '، ')} معًا.")
        self.assertLess(time.perf_counter() - began, 60)
        self.assertLess(compared.call_count, 1500 * 50)  # With every other one it would be more than two million.
        self.assertEqual({x.partition(":")[0] for x in found}, {"High code", "High more"})
        one = self.one(f"Use {written('limit', ', ')} together.", f"استخدم {written('limit', '، ').replace('`limit-700`', '`limits-700`')} معًا.")
        self.assertEqual(one, ["High code: “limit-700” became “limits-700”"])

    def test_tables(self):
        table = "| Plan | Seats |\n|---|---|\n| Basic | 5 |\n| Medium | 10 |\n| Large | 25 |\n"
        self.assertEqual(self.one(table, "| الخطة | المقاعد |\n|---|---|\n| الأساسية | 5 |\n| الكبيرة | 25 |\n"), ["Medium missing: The table row “Medium | 10” is missing in the Arabic version"])
        self.assertEqual(self.one("| Role | What it can do |\n|---|---|\n| Administrator | Delete all records |\n| Member | Read the records |\n",
                                  "| الدور | ما يمكنه فعله |\n|---|---|\n| Administrator | Delete all records |\n| العضو | قراءة السجلات |\n"),
                         ["Medium untranslated: “Administrator | Delete all records” is still in English"])

    def test_what_only_the_table_of_a_version_has(self):
        head, rule = "| Plan | Days |\n|---|---|\n", "| الخطة | الأيام |\n|---|---|\n"
        english, arabic = head + "| Basic | 30 |\n| Team | 60 |\n", rule + "| الأساسية | 30 |\n| الفريق | 60 |\n"
        self.assertEqual(self.one(english, arabic), [])
        self.assertEqual(self.one(english, arabic + "| الضيوف | 7 |\n"), ["Medium added: The row “الضيوف | 7” has no original"])
        self.assertEqual(self.one("| Role | Page |\n|---|---|\n| Administrator | Settings |\n| Member | Files |\n", "| الدور | الصفحة |\n|---|---|\n| المسؤول | الإعدادات |\n| العضو | الملفات |\n| الضيف | الصور |\n"),
                         ["Low added: The row “الضيف | الصور” has no original"])
        wide = "| الخطة | الأيام | السعر |\n|---|---|---|\n| الأساسية | 30 | 5 |\n| الفريق | 60 | 9 |\n"
        self.assertEqual(self.one(english, wide), ["Medium added: The column “السعر | 5 | 9” has no original"])
        self.assertEqual(self.one(english, arabic + "\n" + "| الدور | الحد |\n|---|---|\n| المسؤول | 5 |\n"), ["Medium added: The table “الدور | الحد | المسؤول | 5” has no original"])

    def test_a_full_hour_in_words(self):
        for english, arabic, wrong in (
                ("The office opens at nine.", "يفتح المكتب الساعة 9 صباحًا.", "يفتح المكتب الساعة 10 صباحًا."), ("The office opens at 9.", "يفتح المكتب الساعة 9 صباحًا.", "يفتح المكتب الساعة 8 صباحًا."),
                ("The office opens at 9 am.", "يفتح المكتب في التاسعة.", "يفتح المكتب عند 8."), ("The office opens at 9:30 am.", "يفتح المكتب الساعة 9:30 صباحًا.", "يفتح المكتب في التاسعة.")):
            with self.subTest(english):
                self.assertEqual(self.one(english + "\n", arabic + "\n"), [])
                self.assertEqual([x.partition(":")[0] for x in self.one(english + "\n", wrong + "\n")], ["High value"])

    def test_forever_can_be_said_in_many_ways(self):
        self.assertEqual(self.one("Records are kept forever.\n", "تُحفظ السجلات دائمًا.\n"), [])
        self.assertEqual([x.partition(":")[0] for x in self.one("There is no limit for files.\n", "توجد ملفات.\n")], ["open Medium meaning"])

    def test_what_nobody_translated(self):
        self.assertEqual(self.one(EN, EN), ["Medium untranslated: The page is still in English"])
        warning = "\n\n> [!WARNING]\n> Deleted records cannot be restored by anyone.\n"
        self.assertEqual(self.one("Export the records." + warning, "صدّر السجلات." + warning), ["High untranslated: “Deleted records cannot be restored by anyone.” is still in English"])

    def test_links(self):
        link = "[price list](https://example.com/prices)"
        self.assertEqual(self.one(f"Export the records.\n\nRead the {link} before you order.\n", "صدّر السجلات.\n"), ["Medium missing: The passage “Read the price list before you order.” is missing in the Arabic version"])
        self.assertEqual(self.one(f"Read the {link}.\n\nThe {link} changes every year.\n", "اقرأ [قائمة الأسعار](https://example.com/prices).\n\nتتغير قائمة الأسعار كل عام.\n"),
                         ["Medium link: The link “price list” to https://example.com/prices is missing in the Arabic version"])

    def test_pictures_and_settings(self):
        self.assertEqual(self.one("Open the menu.\n\n![The menu](menu-en.png)\n", "افتح القائمة.\n\n![القائمة](menu-ar.png)\n"), [])
        self.assertEqual(self.one("Open the menu.\n\n![The menu](menu.png)\n", "افتح القائمة.\n\n![](menu.png)\n"), ["Low image: The picture “The menu” has no description in the Arabic version"])
        self.assertEqual(self.one("---\ntitle: Prices\ndescription: What our plans cost\n---\nExport the records.\n", "---\ntitle: الأسعار\n---\nصدّر السجلات.\n"),
                         ["Low description: The description “What our plans cost” is missing in the Arabic version"])


class SaidTests(unittest.TestCase):
    """What two sentences say in numbers, bounds, denials and restrictions. Each line has its near cases beside it, because a question is better than a wrong statement, and silence is as bad."""

    def one(self, english: str, arabic: str) -> list[str]:
        return [x.partition(": The passage")[0].removesuffix(":") + (" " + x.partition("” ")[2] if "”" in x else "") for x in told(translated({"en/a.md": english, "ar/a.md": arabic}).page("ar/a.md"))]

    def check(self, *cases: tuple[str, str, str | None]) -> None:
        """`wanted` is nothing, or how the report begins and words that it has. None means that nothing is told for certain."""
        for english, arabic, wanted in cases:
            with self.subTest(english, arabic=arabic):
                found = self.one(english, arabic)
                if wanted is None:
                    self.assertEqual([x for x in found if not x.startswith("open")], [])
                    continue
                self.assertEqual(len(found), bool(wanted), found)
                if wanted:
                    kind, _, words = wanted.partition(": ")
                    self.assertTrue(found[0].startswith(kind), found)
                    self.assertIn(words, found[0])

    def test_a_number_in_words_counts_like_any_other(self):
        self.check(("The room is for up to three people.", "الغرفة تتسع لخمسة أشخاص على الأكثر.", "High value: says 3, the Arabic version says 5"), ("The room is for up to three people.", "الغرفة تتسع لثلاثة أشخاص على الأكثر.", ""),
                   ("You can pay in up to six instalments.", "يمكنك الدفع على أربعة أقساط على الأكثر.", "High value: says 6, the Arabic version says 4"),
                   ("Everyone gets three keys.", "يحصل الجميع على مفاتيح.", "open Medium value: “three”"), ("We keep the files for two years.", "نحفظ الملفات سنة.", "open Medium value: “two years”"), ("We keep the files for two years.", "نحفظ الملفات سنتين.", ""),
                   ("You can use it twice.", "يمكنك استخدامه مرتين.", ""), ("Choose one of them.", "اختر أحدها.", ""), ("A visit is free within two weeks.", "الزيارة مجانية خلال ١٤ يومًا.", ""), ("Links work for a day.", "تعمل الروابط 24 ساعة.", ""), ("I am not satisfied.", "لست راضيًا.", ""))

    def test_one_word_stands_for_one_time_only(self):
        self.check(("Doors close at eight in the evening.", "تغلق الأبواب الساعة 8:00 صباحًا.", "High value: says 20:00, the Arabic version says “08:00”"), ("Doors close at eight in the evening.", "تغلق الأبواب الساعة 20:00.", ""),
                   ("Open 8:00 am – 8:00 pm.", "مفتوح من الثامنة صباحًا إلى السابعة مساءً.", "High value: says “20:00”"), ("Open 8:00 am – 8:00 pm.", "مفتوح من الثامنة صباحًا إلى الثامنة مساءً.", ""), ("Open 9:00 am – 2:00 pm.", "مفتوح من التاسعة صباحًا إلى الثانية بعد الظهر.", ""))

    def test_numbers_are_paired_by_what_they_count(self):
        self.check(("One file can have up to 20,000 rows.", "يتسع الملف الواحد لما يصل إلى 10,000 صف.", "High value: says 20000 rows, the Arabic version says 10000 rows"), ("Team includes 8 and Business 25.", "تشمل باقة الفريق 8 أشخاص وباقة الأعمال 25 شخصًا.", ""),
                   ("Rooms hold 8 beds and 8 chairs.", "تتسع الغرف لـ 8 أسرّة و6 كراسي.", "High value: says 8, the Arabic version says 6"), ("It locks itself after 5 minutes, but a lot can happen in five minutes.", "يُقفل بعد 5 دقائق، ويمكن أن يحدث الكثير.", ""))

    def test_a_bound_can_be_said_in_two_ways(self):
        self.check(("A suitcase may weigh at most 20 kilograms.", "يجب ألا يزيد وزن الحقيبة على 20 كيلوغرامًا.", ""), ("Return your ticket at least 24 hours before departure.", "أعد التذكرة حتى 24 ساعة قبل الانطلاق.", ""),
                   ("Children under 2 years are not seen by video.", "لا نقدم استشارة الفيديو للأطفال دون سن السنتين.", ""), ("Do not use more than 5 files.", "استخدم 5 ملفات على الأكثر.", ""),
                   ("Children who are younger than 12 need an adult.", "لا يجوز للأطفال الذين تقل أعمارهم عن 12 سنة السفر إلا برفقة شخص بالغ.", ""),
                   ("Up to 6 people fit into the lift.", "يتسع المصعد لستة أشخاص على الأقل.", "High value: says at most 6"), ("At least three people sign.", "يوقع ثلاثة أشخاص على الأكثر.", "High value: says at least 3"), ("At least three people sign.", "يوقع ثلاثة أشخاص على الأقل.", ""),
                   ("Use at least 20 characters.", "استخدم 20 حرفًا على الأكثر.", "High value: says at least 20 characters, the Arabic version says at most 20 characters"), ("You may add a message.", "يجب أن تضيف رسالة.", "High meaning: a possibility became a duty"))

    def test_a_denial_among_words_that_nobody_knows_is_a_question(self):
        self.check(("The office keeps your passport safe.", "يحفظ المكتب جواز سفرك في خزانة لا تفتح.", "open Medium meaning: may differ: a denial was added"), ("Only members of the library varnish the lute with shellac on Monday.", "يطلي أعضاء المكتبة العود بالورنيش اللك يوم الاثنين.", "open Medium scope: may differ: the restriction is missing"))

    def test_a_denial_beside_a_bound(self):
        """A group of which something is denied keeps its bound, and the same rule can be said the other way round."""
        self.check(("Nobody under 18 may enter.", "لا يُسمح بالدخول لمن هم دون 18 عامًا.", ""), ("Nobody under 18 may enter.", "يجب أن يكون عمرك 18 عامًا على الأقل.", ""), ("Nobody under 18 may enter.", "يُسمح بالدخول لمن هم دون 18 عامًا.", "High meaning: the denial is missing"),
                   ("Files larger than 10 MB cannot be sent.", "لا يمكن إرسال ملفات أكبر من 10 ميغابايت.", ""), ("Files larger than 10 MB cannot be sent.", "يمكنك إرسال ملفات حتى 10 ميغابايت.", ""),
                   ("Files larger than 10 MB cannot be sent.", "لا يمكن إرسال ملفات أقل من 10 ميغابايت.", "High value: says more than 10 megabytes, the Arabic version says less than 10 megabytes"), ("Files with more than 100 rows cannot be sent.", "لا يمكن إرسال ملفات فيها أكثر من 100 صف.", ""),
                   ("The file must not be larger than 10 MB.", "يجب ألا يكون الملف أكبر من 10 ميغابايت.", ""), ("The file must not be larger than 10 MB.", "يجب أن يكون الملف أكبر من 10 ميغابايت.", "High value: says at most 10 megabytes, the Arabic version says more than 10 megabytes"),
                   ("Dogs over 25 kilograms are not allowed.", "لا يُسمح بالكلاب التي يزيد وزنها على 25 كيلوغرامًا.", ""), ("Dogs over 25 kilograms are not allowed.", "لا يُسمح بالكلاب التي يقل وزنها عن 25 كيلوغرامًا.", "High value: says more than 25 kilograms, the Arabic version says less than 25 kilograms"),
                   ("We never keep files for more than 30 days.", "نحتفظ بالملفات 30 يومًا على الأكثر.", ""), ("A parcel must not weigh less than 2 kilograms.", "يجب ألا يكون وزن الطرد أكثر من 2 كيلوغرام.", "High value: says at least 2 kilograms, the Arabic version says more than 2 kilograms"))

    def test_the_latest_time_before_something(self):
        self.check(("Cancel no later than 3 days before arrival.", "ألغِ الحجز قبل الوصول بثلاثة أيام على الأقل.", ""), ("Cancel no later than 3 days before arrival.", "ألغِ الحجز قبل الوصول بثلاثة أيام على الأكثر.", "High value: says at least 3 days, the Arabic version says at most 3 days"),
                   ("Applications sent after 31 May are not considered.", "لا يُنظر في الطلبات التي تصل قبل 31 مايو.", "High meaning: “after” became “قبل”"), ("Applications sent after 31 May are not considered.", "لا يُنظر في الطلبات التي تصل بعد 31 مايو.", ""), ("Applications sent after 31 May are not considered.", "أرسل طلبك قبل 31 مايو.", None),
                   ("Cancel at most 3 days before arrival.", "ألغِ الحجز قبل الوصول بثلاثة أيام على الأكثر.", ""), ("You cannot cancel within 5 days before arrival.", "يمكنك الإلغاء قبل الوصول بخمسة أيام على الأقل.", ""))

    def test_two_ordinals_that_differ(self):
        self.check(("You find it on the fifth floor.", "تجده في الطابق الثالث.", "open Medium value: “fifth”, “الثالث”"), ("You find it on the fifth floor.", "تجده في الطابق الخامس.", ""), ("First, open the box.", "افتح الصندوق.", ""), ("The first and the last page are blue.", "الصفحة الأولى والأخيرة زرقاوان.", ""))

    def test_every_hour_of_the_day(self):
        self.check(("It is open 24 hours a day.", "مفتوح على مدار الساعة.", ""), ("Our phone is answered 24/7.", "نرد على الهاتف على مدار الساعة طوال الأسبوع.", ""), ("It is open 24 hours a day and costs 5 dollars.", "مفتوح على مدار الساعة ويكلف 6 دولارات.", "High value: says 5 USD"),
                   ("The file stays for 24 hours.", "يبقى الملف 20 ساعة.", "High value: says 24 hours, the Arabic version says 20 hours"))

    def test_for_six_is_no_denial(self):
        self.check(("Up to 6 people fit into the lift.", "يتسع المصعد لستة أشخاص على الأكثر.", ""), ("The card is valid for six years.", "البطاقة صالحة لست سنوات.", ""), ("Up to 6 people fit into the lift.", "يتسع المصعد لسبعة أشخاص على الأكثر.", "High value: says 6"), ("I am satisfied.", "لست راضيًا.", "open Medium meaning: a denial was added"))

    def test_a_date_that_can_be_read_in_two_ways(self):
        self.check(("The rota applies from 03/04/2026.", "يسري الجدول من ٤ مارس ٢٠٢٦.", "open Medium value: 2026-03-04 or 2026-04-03: “03/04/2026”"), ("The rota applies from 03/04/2026.", "يسري الجدول من ٥ مارس ٢٠٢٦.", "High value: 2026-03-05"),
                   ("The rota applies from 25/12/2026.", "يسري الجدول من ٢٤ ديسمبر ٢٠٢٦.", "High value: 2026-12-24"), ("The rota applies from 05/05/2026.", "يسري الجدول من ٥ مايو ٢٠٢٦.", ""),
                   ("Open from 1 October 2026 to 31 January 2027.", "مفتوح من الأول من أكتوبر ٢٠٢٦ حتى نهاية يناير ٢٠٢٧.", ""), ("Open until 30 January 2027.", "مفتوح حتى نهاية يناير ٢٠٢٧.", "High value: 2027-01"))

    def test_two_time_zones_are_not_converted(self):
        self.check(("Open from 5:00 to 15:00 GMT.", "مفتوح من الثامنة صباحًا حتى السادسة مساءً بتوقيت الكويت.", "open Medium value: UTC and الكويت"), ("Open from 5:00 to 15:00 GMT.", "مفتوح من 5:00 إلى 15:00 بتوقيت غرينتش.", ""),
                   ("Open from 8:00 to 17:00 Kuwait time.", "مفتوح من 8:00 إلى 18:00 بتوقيت الكويت.", "High value: says “17:00”"))

    def test_a_restriction_in_other_words(self):
        self.check(("Only the name and the price are required.", "الاسم والسعر وحدهما مطلوبان.", ""), ("Children may only travel together with an adult.", "يحتاج كل طفل إلى مرافق بالغ في الرحلة.", ""), ("Send a message when only a few pieces are left.", "أرسل رسالة عندما تبقى قطع قليلة.", ""),
                   ("Members only.", "للجميع.", "High scope: the restriction is missing"), ("Only administrators can delete records.", "يمكن للمسؤولين حذف السجلات.", "High scope: the restriction is missing"),
                   ("The app on your phone is only as new as its last update.", "أما التطبيق على هاتفك فهو حديث بقدر آخر تحديث ثبّتّه.", ""))

    def test_a_condition_in_other_words(self):
        self.check(("Without a card you pay 5 dollars.", "إذا لم تكن لديك بطاقة فادفع 5 دولارات.", ""), ("Should your data be lost, we call you.", "إذا ضاعت بياناتك اتصلنا بك.", ""), ("Whoever loses the card pays 5 dollars.", "إذا فقدت البطاقة فادفع 5 دولارات.", ""),
                   ("Our network works without registration.", "يمكنك استعمال شبكتنا بعد التسجيل فقط.", "High meaning: “without registration” is missing"), ("Our network works without registration.", "تعمل شبكتنا بلا تسجيل.", ""))

    def test_a_denial_that_only_one_word_shows_is_a_question(self):
        found = self.one("The message sometimes lands in the spam folder.", "ابحث عنها في البريد غير المرغوب فيه إن لم تجدها.")
        self.assertTrue(found and all(x.startswith("open Medium") for x in found), found)
        self.check(("The fee is not refunded.", "تُسترد الرسوم.", "High meaning: the denial is missing"),
                   ("It is allowed to eat hot meals.", "تناول الوجبات الساخنة غير مسموح به.", "High meaning: a denial was added"), ("Save the file before you close the window.", "احفظ الملف بعد إغلاق النافذة.", "High meaning: “before” became “بعد”"))

    def test_countries_and_plans_have_a_name_in_each_language(self):
        self.check(("We store the data in data centres in the European Union.", "نحفظ البيانات في مراكز بيانات في الولايات المتحدة.", "High scope: “European Union” became “الولايات المتحدة”"), ("We store the data in data centres in the European Union.", "نحفظ البيانات في مراكز بيانات في الاتحاد الأوروبي.", ""),
                   ("Everyone can call us, whatever plan they have.", "الاتصال بالهاتف متاح لعملاء باقتي الفريق والأعمال.", "open Medium scope: “باقتي الفريق والأعمال” was added"))


class PlacedTests(unittest.TestCase):
    """Sentences at the same place, joined ones and those that nobody translated."""

    def one(self, english: str, arabic: str) -> list[str]:
        return told(translated({"en/a.md": english, "ar/a.md": arabic}).page("ar/a.md"))

    def test_two_sentences_in_one_are_there(self):
        around = "Open the list.\n\n{}\n\nClose the list.\n", "افتح القائمة.\n\n{}\n\nأغلق القائمة.\n"
        for english, arabic, wanted in (("Do not throw anything away. The maker decides what can be used.", "لا ترموا شيئًا، فالشركة هي التي تقرر ما يصلح للاستعمال.", []), ("Do not write to us. We cannot delete files.", "لا تكتب إلينا، فنحن لا نستطيع حذف الملفات.", []),
                                        ("The bus stop is 93 metres away. A covered path leads to the hall.", "يوصلك ممر مسقوف طوله 93 مترًا إلى الصالة.", ["open Medium missing"])):  # Nobody can tell this one without the words.
            with self.subTest(english):
                self.assertEqual([x.partition(":")[0] for x in self.one(around[0].format(english), around[1].format(arabic))], wanted)

    def test_what_stands_at_the_same_place_is_one_question(self):
        """Nobody can tell without the words. A sentence is only missing if nothing is left for it."""
        unknown = ["The quorl of the bandrix flims.", "The tresk of the nubble gorps.", "The plinth of the cromlech tarries.", "The zither of the mandrel squeaks."]
        page = lambda *rows: "# Rules\n\nYou can delete files.\n\n" + "".join(f"{x}\n\n" for x in rows) + "Close the list.\n"  # noqa: E731
        version = lambda *rows: "# القواعد\n\nيمكنك حذف الملفات.\n\n" + "".join(f"{x}\n\n" for x in rows) + "أغلق القائمة.\n"  # noqa: E731
        found = self.one(page(*unknown), version("تطنّ السدفة في الدجى ويخفق النجاد على العتبة."))
        self.assertEqual([x.partition(":")[0] for x in found], ["open Medium missing"], found)
        self.assertIn("could not be matched. At its place the Arabic version says “تطنّ السدفة", found[0])
        self.assertEqual([x.partition(":")[0] for x in self.one(page(*unknown[:2]), version())], ["Medium missing", "Medium missing"])

    def test_a_sentence_without_common_words_is_always_named(self):
        found = self.one("You can delete files. The quorl bandrix flims every tresk of nubble gorps.\n\nClose the list.\n", "يمكنك حذف الملفات. تطنّ السدفة في الدجى ويخفق النجاد على العتبة.\n\nأغلق القائمة.\n")
        self.assertEqual([x.partition(":")[0] for x in found], ["open Medium unread"], found)
        self.assertIn("1 of 3 passages share too few words to tell whether both say the same: “The quorl bandrix flims every tresk of nubble gorps.”", found[0])

    def test_the_only_values_of_both_sentences_are_compared(self):
        found = self.one("# Files\n\nOpen the list.\n\nThe quorl flims at most 20,000 rows. If it tarries, split it.\n\nClose the list.\n", "# الملفات\n\nافتح القائمة.\n\nتطنّ السدفة عند 10,000 صف، وإن زادت على ذلك فقسّمها.\n\nأغلق القائمة.\n")
        self.assertEqual([x.partition(":")[0] for x in found if not x.startswith("open")], ["High value"], found)
        self.assertIn("20000 rows", found[0])

    def test_a_sentence_that_nobody_translated(self):
        first, last = "يمكنك حذف الملفات.", "تُحفظ لمدة 30 يومًا."
        english = "You can delete files. The café closes half an hour before the ferry arrives. They are kept for 30 days.\n"
        found = self.one(english, f"{first} The café closes half an hour before the ferry arrives. {last}\n")
        self.assertEqual(found, ["Medium untranslated: “The café closes half an hour before the ferry arrives.” is still in English"])
        for kept in ("Khan Murjan Terminal 2.", "`records export --days 7`.", "https://example.com/the/way/to/the/list.html."):
            with self.subTest(kept):
                self.assertEqual([x for x in self.one(f"You can delete files. {kept} They are kept for 30 days.\n", f"{first} {kept} {last}\n") if "untranslated" in x], [])
        self.assertEqual([x for x in self.one("The sign says: “You can leave at any time.”\n", "تقول اللافتة: “You can leave at any time.” أي يمكنك المغادرة في أي وقت.\n") if "untranslated" in x], [])

    def test_figures_that_changed_places(self):
        """Both pages have the same figures, but not at the same things."""
        for english, arabic, wrong in (("Adults pay 9 dollars.\n\nChildren pay 4 dollars.\n", "يدفع البالغون 4 دولارات.\n\nيدفع الأطفال 9 دولارات.\n", 2), ("Adults pay 9 dollars.\n\nPlease bring change.\n\nChildren pay 4 dollars.\n", "يدفع البالغون 4 دولارات.\n\nأحضر معك فكة من فضلك.\n\nيدفع الأطفال 9 دولارات.\n", 2),
                                       ("Adults pay 9 dollars.\n\nChildren pay 4 dollars.\n", "يدفع الأطفال 4 دولارات.\n\nيدفع البالغون 9 دولارات.\n", 0), ("- Monday: 8:00\n- Friday: 9:00\n", "- الاثنين: 9:00\n- الجمعة: 8:00\n", 2), ("- Monday: 8:00\n- Friday: 9:00\n", "- الجمعة: 9:00\n- الاثنين: 8:00\n", 0)):
            with self.subTest(arabic):
                self.assertEqual([x.partition(":")[0] for x in self.one(english, arabic)], ["High value"] * wrong)

    def test_a_warning_stands_for_no_ordinary_passage(self):
        found = self.one("# Oven\n\nPut the bread in the oven.\n\n> [!WARNING]\n> The door gets hot. Do not touch it.\n\nWait 20 minutes.\n", "# الفرن\n\nضع الخبز في الفرن.\n\nانتظر 20 دقيقة.\n")
        self.assertEqual(found, ["High missing: The passage “The door gets hot. Do not touch it.” is missing in the Arabic version"])

    def test_commands_and_whole_sentences_in_english(self):
        around = "# Rules\n\nYou can delete files.\n\n{}\n", "# القواعد\n\nيمكنك حذف الملفات.\n\n{}\n"
        for text, kept in (("- `files list --all`\n- `open file`\n- `delete`", 0), ("- Blue Harbour Hotel\n- North Star Ferries Ltd", 0), ("Please wash your hands before you eat.", 1)):
            with self.subTest(text):
                self.assertEqual(len(self.one(around[0].format(text), around[1].format(text))), kept)

    def test_a_page_without_text_is_not_compared(self):
        for docs in ({"en/a.md": EN, "ar/a.md": "\n"}, {"en/a.md": "<!-- nothing -->\n", "ar/a.md": AR}):
            found = translated(docs).page("ar/a.md")
            self.assertEqual([x.partition(":")[0] for x in told(found)], ["open Medium page"])
            self.assertIn("has no text that could be read", told(found)[0])
            self.assertEqual((found.says, found.blind), ("", {None}))

    def test_words_of_the_version_are_never_those_of_the_original(self):
        found, = translated({"en/a.md": EN, "ar/a.md": AR + "\nنتمنى لك يومًا سعيدًا في المكتبة الجديدة.\n"}).page("ar/a.md").points
        self.assertEqual((found.kind, found.text, written(found), found.shown), ("added", "", "", "نتمنى لك يومًا سعيدًا في المكتبة الجديدة."))
        self.assertEqual(key(found), key(Point("added", "Low", found.shown, "", shown=found.shown)), "what was decided about it before still counts")


class WayTests(unittest.TestCase):
    """The faster ways give the same result as the plain ones."""

    def test_the_best_way_through_two_lists(self):
        def plain(rows, columns, score, steps, band):
            """With the whole table."""
            best, back, slope = [[0.0] * (columns + 1) for _ in range(rows + 1)], {}, columns / rows if rows else 0
            for i in range(rows + 1):
                for j in range(columns + 1):
                    if i or j:
                        top, way = max(((best[i - a][j - b], (a, b)) for a, b in ((1, 0), (0, 1)) if i >= a and j >= b), key=lambda x: x[0])
                        for a, b in steps if abs(i * slope - j) <= band else ():
                            if i >= a and j >= b and (gain := score(i - a, a, j - b, b)) > 0 and best[i - a][j - b] + gain > top + 1e-9:
                                top, way = best[i - a][j - b] + gain, (a, b)
                        best[i][j], back[i, j] = top, way
            found, i, j = [], rows, columns
            while i or j:
                a, b = back[i, j]
                found += [(i - a, a, j - b, b)] if a and b else []
                i, j = i - a, j - b
            return found[::-1]
        dice, met = random.Random(3), 0
        for _ in range(1500):
            rows, columns, known = dice.randrange(14), dice.randrange(14), {}
            score = lambda *at: known.setdefault(at, dice.choice((-1, 0, 0.1, 0.2, 0.5)))  # noqa: B023, E731
            band, steps = dice.choice((1, 2, 3, 12)) + abs(rows - columns) * dice.randrange(2), dice.choice((pairing.MERGED, ((1, 1),)))
            found = pairing._path(rows, columns, score, steps, band)
            self.assertEqual(found, plain(rows, columns, score, steps, band), (rows, columns, band, steps))
            met += bool(found)
        self.assertGreater(met, 500)

    def test_thousands_of_sentences_need_no_table_of_millions(self):
        began, asked = time.perf_counter(), []
        found = pairing._path(3000, 3000, lambda i, a, j, b: asked.append(1) or float(i == j), ((1, 1),), 12)
        self.assertEqual(found, [(n, 1, n, 1) for n in range(3000)])
        self.assertLess(len(asked), 3000 * 26)
        self.assertLess(time.perf_counter() - began, 5)

    def test_a_name_is_taken_out_of_a_text(self):
        for text, code, left in (("default a", "a", "default #"), ("files", "file", "#s"), ("a-a a_a a", "a", "#-# a_a #"), ("aa", "a", "##"), ("aba ba", "a", "aba ba".replace("a", "#")), ("ba a", "a", "ba #"), ("x", "", "x"), ("", "a", ""), ("é.a.", "a", "é.#."), ("مa", "a", "م#")):
            self.assertEqual(blanked(text, code, "#"), left, (text, code))


class StaleTests(unittest.TestCase):
    def one(self, *states: tuple[str, str], **options) -> list[str]:
        return told(translated([{"en/a.md": en, "ar/a.md": ar} for en, ar in states], **options).page("ar/a.md"))

    def test_a_change_that_the_version_does_not_have(self):
        new = EN.replace("Records are kept for 30 days.", "Records are kept for 30 days in the archive.")
        found = self.one((EN, AR), (new, AR))
        self.assertEqual(found, ["open Medium stale: The original changed from “Records are kept for 30 days.” to “Records are kept for 30 days in the archive.”, the Arabic version did not change since"])

    def test_the_version_followed(self):
        new, version = EN.replace("30 days", "30 days in the archive"), AR.replace("يومًا", "يومًا في الأرشيف")
        self.assertEqual(self.one((EN, AR), (new, AR), (new, version)), [])
        self.assertEqual(self.one((EN, AR), (new, version)), [])  # Both changed between two captures.

    def test_a_version_that_was_right_before_its_original(self):
        self.assertEqual(self.one((EN.replace("30", "14"), AR), (EN, AR)), [])

    def test_an_original_that_was_written_anew(self):
        new = EN.replace("Records are kept for 30 days.", "We delete each of them after 30 days.")
        self.assertEqual(self.one((EN, AR), (new, AR)), ["open Medium stale: The original “We delete each of them after 30 days.” is newer than its Arabic version"])

    def test_the_right_value_does_not_hide_another_change(self):
        new = EN.replace("Records are kept for 30 days.", "Records are kept for 14 days in the archive.")
        self.assertEqual([x.partition(":")[0] for x in self.one((EN, AR.replace("30", "14")), (new, AR.replace("30", "14")))], ["open Medium stale"])

    def test_a_changed_value_is_one_difference_with_its_reason(self):
        spec = translated([{"en/a.md": EN, "ar/a.md": AR}, {"en/a.md": EN.replace("30", "14"), "ar/a.md": AR}])
        points = spec.page("ar/a.md").points
        self.assertEqual([(p.severity, p.kind, p.open, p.note) for p in points], [("High", "value", False, "the original changed later")])

    def test_marks_and_letters_need_no_translation(self):
        self.assertEqual(self.one((EN, AR), (EN.replace("Records are kept for 30 days.", "Records are kept, for 30 Days"), AR)), [])

    def test_a_version_that_came_later_follows_what_it_was_made_from(self):
        new, last = EN.replace("30 days", "30 days in the archive"), EN.replace("30 days", "30 days in the old archive")
        found = self.one((EN, "# حذف\n"), (new, AR), (last, AR))
        self.assertEqual(len(found), 1)
        self.assertIn("changed from “Records are kept for 30 days in the archive.”", found[0])

    def test_an_earlier_content_that_could_not_be_read_says_nothing(self):
        states = [{"en/a.md": b"\xc3\x28", "ar/a.md": AR}, {"en/a.md": EN, "ar/a.md": AR}]
        self.assertEqual(told(translated(states).page("ar/a.md")), [])

    def test_an_original_that_came_back_is_not_new(self):
        new = EN.replace("30 days", "30 days in the archive")
        self.assertEqual(len(self.one((EN, AR), (new, AR), (EN, AR))), 0)


class DeclaredTests(unittest.TestCase):
    def one(self, version: str, *rules: Exemption, original: str = EN) -> tuple[list[str], list[str]]:
        found = translated({"en/a.md": original, "ar/a.md": version}, exceptions=rules).page("ar/a.md")
        return [x.partition(":")[0] for x in told(found)], [r for r, _ in found.omitted]

    def test_an_exception_covers_what_it_names_and_no_more(self):
        original = EN + "\n## Legal notice\n\nA local office answers within 5 days.\n"
        self.assertEqual(self.one(AR, original=original)[1], [])
        self.assertEqual(self.one(AR, Exemption("law", "Another law applies", headings=("Legal notice",)), original=original), ([], ["law"]))
        self.assertEqual(self.one(AR.replace("30", "14"), Exemption("law", "x", headings=("Legal notice",)), original=original)[0], ["High value"])
        self.assertEqual(self.one(AR.replace("30", "14"), Exemption("days", "x", texts=("Records are kept*",))), ([], ["days"]))
        for other in (Exemption("x", "x", texts=("Records are lost*",)), Exemption("x", "x", pages=("en/b.md",)), Exemption("x", "x", languages=("fr",)), Exemption("x", "x", kinds=("scope",))):
            with self.subTest(other):
                self.assertEqual(self.one(AR.replace("30", "14"), other), (["High value"], []))

    def test_an_exception_never_covers_what_could_not_be_compared(self):
        found = translated({"en/a.md": EN, "fr/a.md": "# Supprimer\n\nPhrase.\n\nConservé pendant 30 jours.\n"}, languages=("fr",), exceptions=(Exemption("all", "x"),)).page("fr/a.md")
        self.assertEqual([x.partition(":")[0] for x in told(found)], ["open Medium unread"])

    def test_names_of_the_program_come_from_the_edition_of_the_page(self):
        app = {f"{version}/{tag}.json": json.dumps({"save": name}, ensure_ascii=False) for version, tag, name in (("v1", "en", "Save"), ("v1", "ar", "حفظ"), ("v2", "en", "Save"), ("v2", "ar", "تخزين"))}
        docs = {f"{tag}/{version}/a.md": text for version in ("v1", "v2") for tag, text in (("en", "# Edit\n\nClick **Save**.\n"), ("ar", "# تعديل\n\nانقر على **حفظ**.\n"))}
        found = translated(docs, labels=app, shown=(Labels("app", "{version}/{lang}.json"),), pages=(Way("{lang}/{version}/{page}.md", "{lang}/{version}/{page}.md"),))
        self.assertEqual({p: [x.partition(":")[0] for x in told(found.page(p))] for p in found.pages}, {"ar/v1/a.md": [], "ar/v2/a.md": ["Medium label"]})
        gone = translated(docs, labels={"v1/en.json": app["v1/en.json"]}, shown=(Labels("app", "{version}/{lang}.json"),), pages=(Way("{lang}/{version}/{page}.md", "{lang}/{version}/{page}.md"),))
        self.assertIn("open Medium unread", [x.partition(":")[0] for x in told(gone.page("ar/v1/a.md"))])

    def test_terms_belong_to_the_project(self):
        terms = (Term("workspace", {"en": ("workspace",), "ar": ("مساحة العمل",)}, avoid={"ar": ("بيئة العمل",)}, gender={"ar": "f"}),)
        docs = {"en/a.md": "# Share\n\nOpen the workspace.\n", "ar/a.md": "# مشاركة\n\nافتح بيئة العمل.\n"}
        self.assertEqual([x.partition(":")[0] for x in told(translated(docs, terms=terms).page("ar/a.md"))], ["Medium term"])
        self.assertEqual(told(translated({**docs, "ar/a.md": "# مشاركة\n\nافتح مساحة العمل.\n"}, terms=terms).page("ar/a.md")), [])


class CatalogTests(unittest.TestCase):
    WAYS = {"pages": (), "catalogs": (Way("i18n/{lang}.json", "i18n/{lang}.json"),)}

    def files(self, original: dict, version: dict | None) -> dict[str, str]:
        return {f"i18n/{tag}.json": json.dumps(x, ensure_ascii=False) for tag, x in (("en", original), ("ar", version)) if x is not None}

    def test_catalogs_are_compared_and_missed(self):
        self.assertEqual(told(translated(self.files({"a": "Save"}, {"a": "حفظ"}), **self.WAYS).catalog("i18n/ar.json")), [])
        self.assertEqual(told(translated(self.files({"a": "Save"}, None), **self.WAYS).catalog("i18n/ar.json")), ["Medium page: There is no Arabic version of i18n/en.json. It belongs at i18n/ar.json"])
        broken = translated({**self.files({"a": "Save"}, None), "i18n/ar.json": "{"}, **self.WAYS)
        self.assertTrue(told(broken.catalog("i18n/ar.json"))[0].startswith("open Medium page: i18n/ar.json cannot be read"))

    def test_texts_whose_original_changed(self):
        one, two = {"a": "Save", "b": "Records are deleted after 30 days"}, {"a": "حفظ", "b": "تُحذف السجلات بعد 30 يومًا"}
        new = {"a": "Save", "b": "Records are deleted from the archive after 30 days"}
        found = told(translated([self.files(one, two), self.files(new, two)], **self.WAYS).catalog("i18n/ar.json"))
        self.assertEqual([x.partition(":")[0] for x in found], ["open Medium stale"])
        self.assertIn("1 Arabic text has not changed since the original did: b from", found[0])
        fixed = {**two, "b": "تُحذف السجلات من الأرشيف بعد 30 يومًا"}
        self.assertEqual(told(translated([self.files(one, two), self.files(new, two), self.files(new, fixed)], **self.WAYS).catalog("i18n/ar.json")), [])

    def test_catalogs_that_hold_their_original(self):
        entry = lambda en, ar, mark="": f'{mark}msgid "{en}"\nmsgstr "{ar}"\n\n'  # noqa: E731
        text = entry("Save", "حفظ") + entry("Delete after %d days", "احذف بعد %d أيام") + entry("Never share it", "شاركه") + entry("Open", "") + entry("Close", "أغلق", "#, fuzzy\n")
        found = translated({"ar/app.po": text}, pages=(), catalogs=(Way("{lang}/app.po"),))
        self.assertEqual([p.kind for p in found.pairs()], ["catalog"])
        self.assertEqual([x.partition(":")[0] for x in told(found.catalog("ar/app.po"))], ["High meaning", "Medium missing", "Medium draft"])


class NameTests(unittest.TestCase):
    def test_languages_are_named(self):
        self.assertEqual([name_of(t) for t in ("ar", "en-GB", "pt_BR", "zh-Hant", "xx")], ["Arabic", "English (GB)", "Portuguese (BR)", "Chinese (Hant)", "xx"])


if __name__ == "__main__":
    unittest.main()
