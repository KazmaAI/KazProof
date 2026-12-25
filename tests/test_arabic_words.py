"""Values and fixed sentences of the program in Arabic, with the forms that Arabic has for one, two, a few and many."""
from __future__ import annotations

import ast
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/kazproof"
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import comparing
from kazproof.compare import figures
from kazproof.compare.documents import match
from kazproof.compare.values import _SIGN, show
from kazproof.interfaces.window.plain import words
from kazproof.report.advice import COMMANDS, windowed
from kazproof.report.arabic import BLANKS, CHOICES, KINDS, RECORDS, _index, _patterns, loses, pieces, sentence, value
from kazproof.report.explained import EXPLAINED
from kazproof.report.refused import FIELDS, PROBLEMS, REFUSED
from kazproof.report.sentences import ALL, NOTES, REASONS
from kazproof.report.texts import ARABIC_TWO, ARABIC_UNITS, Words
from kazproof.report.view import Value
from kazproof.review.causes import _RULED
from support import wording
from test_compare_documents import NOW, page


def bare(text: str | None) -> str | None:
    """Without the signs that keep a piece in its own direction."""
    return text and re.sub("[\u2066\u2068\u2069]", "", text)


class ValueTests(unittest.TestCase):
    def test_one_two_a_few_and_many(self):
        for english, arabic in (("1 day", "يوم واحد"), ("at most 1 hour", "ساعة واحدة كحد أقصى"), ("at most 2 days", "يومان كحد أقصى"), ("more than 2 days", "أكثر من يومين"), ("3 days", "3 أيام"), ("at least 10 days", "10 أيام كحد أدنى"),
                                ("11 days", "11 يومًا"), ("99 days", "99 يومًا"), ("100 days", "100 يوم"), ("103 days", "103 أيام"), ("2 business days", "يوما عمل"), ("30 to 40 days", "من 30 إلى 40 يومًا"), ("Friday and Sunday", "الجمعة والأحد")):
            self.assertEqual(value(english), arabic, english)

    def test_money_hours_of_work_and_what_costs_nothing(self):
        for amount, unit, english, arabic in (("5", "dinar", "5 dinars", "5 دنانير"), ("2", "dinar", "2 dinars", "ديناران"), ("15", "riyal", "15 riyals", "15 ريالًا"), ("4", "workhour", "4 working hours", "4 ساعات عمل"), ("2", "workhour", "2 working hours", "ساعتا عمل"),
                                              ("0", "price", "free of charge", "مجانًا"), ("0.5", "price", "half the price", "نصف السعر"), ("1", "price", "the full price", "السعر كاملًا")):
            self.assertEqual((show(Decimal(amount), unit), value(show(Decimal(amount), unit))), (english, arabic))

    def test_every_sign_and_every_unit_that_the_reports_know(self):
        for unit in ARABIC_UNITS:
            for sign in _SIGN.values():
                self.assertRegex(value(sign + show(Decimal(7), unit)) or "", "[\u0600-\u06ff°]", unit)
        self.assertLessEqual(set(ARABIC_TWO), set(ARABIC_UNITS))

    def test_the_reports_count_in_the_same_way(self):
        item = Value("number", "2", "day", "le")
        self.assertEqual("".join(str(getattr(x, "text", x)) for x in Words("ar").value(item)), "يومان كحد أقصى")
        self.assertEqual("".join(str(getattr(x, "text", x)) for x in Words("en").value(item)), "at most 2 days")

    def test_words_that_nobody_knows_stay_english(self):
        for text in ("3 widgets", "at most 3 widgets", "Friday and parcels", "see below", ""):
            self.assertIsNone(sentence(text), text)


class SentenceTests(unittest.TestCase):
    def test_a_word_that_is_not_known_stays_in_its_place(self):
        self.assertEqual(sentence("The passage “A” says 3 widgets, the Arabic version says 4 widgets"), "في الأصل، المقطع «\u2068A\u2069»: \u20683 widgets\u2069. وفي النسخة العربية: \u20684 widgets\u2069.")

    def test_what_a_document_says_stays_as_it_is(self):
        self.assertEqual(bare(sentence("The passage “Refunds take 2 days” says at most 2 days, the Arabic version says at most 8 days")), "في الأصل «Refunds take 2 days»: يومان كحد أقصى. وفي النسخة العربية: 8 أيام كحد أقصى")
        self.assertEqual(bare(sentence("“Keep {it}” differs in value: 30 days instead of at most 14 days")), "تختلف هذه العبارة عن «Keep {it}» في القيمة: 30 يومًا بدل 14 يومًا كحد أقصى")
        self.assertEqual(bare(sentence("help/a.md:3: “Keep it” differs in value: 30 days instead of at most 14 days.")), "help/a.md:3: «Keep it». تختلف عنها هذه العبارة في القيمة: 30 يومًا بدل 14 يومًا كحد أقصى.")

    def test_what_was_stated_and_what_was_observed(self):
        """The explanation that stands beside most findings."""
        self.assertEqual(bare(sentence("product/settings.toml retention.days: stated 30 days, observed at most 14 days.")), "product/settings.toml retention.days: تذكر العبارة 30 يومًا، والموجود فعلًا 14 يومًا كحد أقصى.")
        for text in ("days: stated 30 days, observed nobody in the office", "Kim: approval is required", "Kim: the lawyer needs approval", "Kim: it is required and has no default", "It can be repeated", "Approval is required", "The lawyer needs a reason", "The page is wrong; the file is old", "Kim says no.", "It is a draft", "There is no evidence", "It is damaged"):
            self.assertIsNone(sentence(text, True), text)
        for text, said in (("days: stated 30 widgets, observed 14 days.", "days: تذكر العبارة 30 widgets، والموجود فعلًا 14 يومًا."), ("days: stated 1 month, observed 14 days, a unit without an exact conversion.", "days: تذكر العبارة شهر واحد، والموجود فعلًا 14 يومًا، ولا يمكن تحويل الوحدة بدقة."),
                           ("policy/rules.md:5: “We keep them. Records are kept for 1 month” differs in unit: 30 days instead of 1 month. A reviewer has to decide.", "policy/rules.md:5: «We keep them. Records are kept for 1 month». تختلف عنها هذه العبارة في الوحدة: 30 يومًا بدل شهر واحد. يجب أن يقرر شخص."),
                           ("“Refunds” differs in value: 2 days after instead of every 2 weeks", "تختلف هذه العبارة عن «Refunds» في القيمة: يومان بعد الموعد بدل كل أسبوعين"),
                           ("“Titles have at most 80 characters” differs in value: at most 90 characters instead of at most 80 characters", "تختلف هذه العبارة عن «Titles have at most 80 characters» في القيمة: 90 حرفًا كحد أقصى بدل 80 حرفًا كحد أقصى")):
            self.assertEqual(bare(sentence(text, True)), said)

    def test_a_short_reason_of_a_person_is_no_refusal(self):
        """`Missing signature` in a reason says nothing about a setting of that name. As a refusal it does."""
        for text in ("missing signature", "missing reason", "unknown key", "unknown field work", "it became better", "It is stated", "There is no program for this", "There is no command here", "The model said no. It said: ask later", "permissions: ask Omar", "permissions: only for staff"):
            self.assertIsNone(sentence(text, True), text)
        self.assertEqual(bare(sentence("translations[0] {page}.md would hold ar and fr, use {lang} in it")), "translations[0]: ستقع في «{page}.md» لغتان معًا: ar وfr. اكتب {lang} فيه.")
        self.assertEqual(bare(sentence("there is no project file project.toml in that folder. kazproof new FOLDER makes one")), "لا يوجد ملف المشروع «project.toml» في ذلك المجلد. إن نُقل المشروع فافتحه من مكانه الجديد، أو ابدأ فحصًا جديدًا.")
        self.assertEqual(bare(sentence("missing schema")), "ينقص الإعداد schema")
        for text in ("missing internal[0].reason", "permissions: missing folder[0].path", "there is no command records export"):
            self.assertIsNotNone(sentence(text, True), text)

    def test_what_a_verification_found_begins_with_its_first_count(self):
        found = "تبيّن عند التحقق ما يلي. المواضع الصحيحة الآن: 1. المواضع الباقية على حالها السابقة: 2."
        self.assertEqual(bare(sentence("1 place is right now. 2 places still have the former state.", True)), found)
        self.assertEqual(bare(sentence("Read both. 1 place is right now. 2 places still have the former state.", True)), f"Read both. {found}")

    def test_a_remedy_can_quote_the_statement_that_decides(self):
        self.assertEqual(bare(sentence("State “Refunds take 8 days.” in every place, or show why the statement is right.")), "اذكر «Refunds take 8 days.» في كل المواضع، أو بيّن لماذا العبارة هنا صحيحة.")

    def test_every_fixed_remedy_has_words(self):
        for text in _RULED.pattern.replace("\\.", ".").replace(".+", "at most 14 days").split("|"):
            self.assertRegex(sentence(text) or "", "[\u0600-\u06ff]", text)


PATHS = [x.relative_to(SOURCE).as_posix() for x in sorted(SOURCE.rglob("*.py"))]
# Every module is read. These are the only ones whose refusals nobody gets in the window or a report, each with the reason.
CONSOLE = {
    **dict.fromkeys(("app/__init__.py", "domain/ledger.py", "observe/impact.py", "review/pages.py", "sources/bundle.py"), "reads a ledger of the first release, which only the commands summary, find, focus and impact do"),
    **dict.fromkeys(("app/changing.py", "app/commenting.py"), "checks a change in a repository, for a job that nobody watches"),
    **dict.fromkeys(("app/connectors.py", "sources/conformance.py"), "tries a connector for whoever writes one"),
    **dict.fromkeys(("app/executing.py", "execute/bundle.py", "execute/examples.py", "execute/place.py"), "executes examples, which the window never does. What it stores is a result without a sentence"),
    **dict.fromkeys(("app/trialing.py", "assist/trial.py"), "measures a model for whoever chooses one"),
    "app/judge_texts.py": "speaks to the judge", "app/judge_run.py": "speaks to a model and to whoever lets it run", "app/skills.py": "writes a guide for an agent", "interfaces/agent.py": "answers a program and not a person", "assist/tasks.py": "speaks to a model", "app/prompt_texts.py": "speaks to an agent, and its Arabic form stands beside it",
    "interfaces/window/setup.py": "has its own words for the setup, in both languages", "interfaces/window/setup_window.py": "has its own words for the setup, in both languages", "extract/languages/__init__.py": "stops a language pack that a programmer wrote",
}
TOLD = ("problem", "Note", "Malformed", "Gap", "_Gap", "Entry", "Unwritable", "Problem", "_tell", "Region", "Statement", "replace", "Point", "Judgment", "Part", "Ruling", "Resolution", "Found", "Edge", "Scan", "_fail", "_failed")
STORED = ("reason", "reasons", "note", "notes", "detail", "why", "told", "limitations", "impact", "remark")
COLLECTED = ("faults", "problems", "open", "notes", "gaps", "limitations", "reasons")  # lists that a rule fills, one sentence after the other
RETURNING = {"app/authoring.py": None, "app/recognizing.py": None, "extract/pdf_objects.py": None, "app/comparing.py": "_silent"}  # Somebody else raises or stores what these give back, or what the one function gives back.
EXPLAINING = [f"compare/{x}.py" for x in "catalogs figures published translated usage values".split()] + [f"evidence/{x}.py" for x in "assess authority interface points resolve site translation".split()] + [f"observe/{x}.py" for x in ("affected", "graph")] + ["app/proving.py", "assist/checks.py", "assist/prose.py", "domain/scope.py", "extract/commands.py"]
# Not for people in the window, by the reason.
ELSEWHERE = {x: why for why, found in {
    "a page never sends it": ("related limit must be non-negative", "there is no action {}", "{} takes long and has to be started", "the request is no JSON", "a name stands twice", "{} is no number", "explain expects a claim, occurrence, decision or finding ID", "explain expects a claim, occurrence, decision or finding ID. For a comparison or a cause, kazproof next shows both sides and the evidence",
                              "unknown task, there are {}", "a prompt is written in {}", "the example brings its own documents and languages, name nothing else for it"),
    "tells a programmer of a mistake in the program": ("two actions are called {}", "looking never starts {} {}", "this is no second start of KazProof", "unsupported annotation {}", "unsupported union {}", "{} is no field", "every question needs its words", "unsupported schema keyword {}", "the workspace was opened read-only"),
    "is caught where it is raised": ("another form", "too slow", "another computer"),
    "is no sentence": ("{} explain {} ID", "{}linked  {} more", "<p class=\"count\">{}: </p>", "exit code {}", "remaining work", "commit {}", "page {}", "a layout", "the file", "the request", "described for {}"),
    "belongs to a check of a change in a repository, for a job that nobody watches": ("base and head change the same lines, so there is no result to check until somebody merges them: {}", "base and head could not be merged for the check, which needs git 2.38 and the whole history. {}", "nothing is staged in this repository yet", "what is staged cannot be read, for example because of an unfinished merge. {}",
                              "the history between base and head is not complete here, fetch all of it first", "the path of the repository has signs that git cannot borrow objects through", "the path of the repository is not UTF-8"),
    "belongs to questions for a model, which only the console sends": ("no model is asked without a permission. Name a permission file with --permissions, it lies outside of the project", "stopped after {}, the answers so far are kept", "the environment variable {} holds no usable key", "the environment variable {}, which the permission file names for the key, is not set"),
    "tells of an option of the console, which the window sets by itself or asks for with its own words": (
        "--full only applies to sources of the kind feed", "--retry only applies to sources of the kind live", "{} has no recent capture with the same settings that could be completed, capture it without --retry", "name comparisons, or choose them with --relation", "agreements in other words are confirmed by their IDs, after somebody read both sentences. kazproof statements --lacking agrees lists them. Only same, for equal words, takes one answer for all", "name the folder for a dashboard for others with --output, so that it never mixes with your own",
        "name the folder for a report for others with --output, so that it never mixes with your own", "no source has the role publication, translation or obligation, name one with --source", "--limit expects a number from 1 to {}, and --skip one from 0", "--limit expected a number from 1, and --skip one from 0", "--limit expects a number from 1 to {}",
        "--until names a day that is over", "--requests expected a number from 1 to {}", "--limit expects a number from 1 to 100", "--limit expects a number from 0 to {}", "--limit expects a positive number", "--at says where the words of --quote stand, so name both", "--seen expects a record with its revision, such as {}@1", "--as-of expects a UTC time such as 2027-07-01T00:00:00Z, or now", "--decided-by, --language and --place belong to folders with --documents. This project has its own",
        "--earlier belongs to --task earlier", "name a new permission file with --permissions", "name a project file, or folders with --documents", "name the earlier audit with --earlier", "name the new folder for the check with --place", "a report needs no permission file, except with --for", "name the folder for the files with --output",
        "--until belongs to --status accepted or deferred and expects a UTC time such as 2027-07-01T00:00:00Z", "--edit expects a list of changes as JSON", "name a complete new file with --with, or single changes with --edit", "--permissions belongs to folders that stay where they are, name them with --documents or --decided-by",
        "name a new file with --permissions, outside of the project. It says where the folders lie, because a project may not say it", "name at least one folder with --folder SOURCE=PATH", "choose one of --take, --none and --edit", "--pairs yes belongs to folders that are named with --documents, and to two languages. For a folder of the project use kazproof settings pairs when its documents are there", "{} does not wait any more, or not in this selection. Start again without --after", "supply --change or --lines", "expected a number", "expected a number from 1 to 100000",
        "--change and --lines describe a ledger directory, a project configuration is compared with its sources", "expected one line or FIRST-LAST, not {}", "{} expects unique NAME=VALUE pairs", "--for and --permissions belong together, the permission file says what the audience may see"),
    "is an example of the program for its own check of the records": ("Readers expect data that is already deleted.", "Retention is 30 days.", "The settings keep data for 14 days.", "login required"),
}.items() for x in found}
# Pieces that are only known together with what stands beside them, each with a whole sentence.
WHOLE = {
    "{} It said {}.": "The answer cites E7, which it was not shown. It said contradicted.", "{} of {}, and max_age_days is {}": "the last capture is of 2027-01-01, and max_age_days is 30", "{} {}. Approve a state again, or name one with --with, such as {}": "baseline:a1 ended on 2027-01-01T00:00:00Z. Approve a state again, or name one with --with, such as baseline:a2",
    "ended on {}": "baseline:a1 ended on 2027-01-01T00:00:00Z. Approve a state again, or name one with --with, such as baseline:a2", "was taken back by {}: {}": "baseline:a1 was taken back by Omar: it was wrong. Approve a state again, or name one with --with, such as baseline:a0", "{} and {} more changes": "The passage “A” differs: “b” became “c” and 2 more changes",
    "nothing was evaluated {}, run kazproof audit first": "nothing was evaluated yet, run kazproof audit first", "The verifier read {}, because no rule could judge {}": "The verifier read 2 places, because no rule could judge them", "an earlier audit": "an earlier audit found the mistake at 2 places, and no rule repeated that",
    "{} invalid relative directory, expected a folder below the project file such as docs/help{}": "sources[0].root invalid relative directory, expected a folder below the project file such as docs/help", "the permission file allows no execution{}": "the permission file allows no execution in local", "the permission file allows no model{}": "the permission file allows no model helper",
    "the permission file allows several models{}, name one of {}": "the permission file allows several models for judge, name one of a, b",
    **{x: f"1 place {x}." for x in ("has no proof that the check finds the mistake", "has to be read by the verifier", "has to follow in the file of claims", "is no longer read", "is not proven", "is right now", "no longer says it", "rests on somebody who made the correction", "still has the former state", "was changed and is still wrong", "was not changed")},
    # Texts of a program
    "the {} text uses {}{}": "the Arabic text uses “a”, the original has “b”", ", the original has none": "the Arabic text uses “a”, the original has none", ", the original has {}": "the Arabic text uses “a”, the original has “b”", "the {} text {}": "the Arabic text leaves out <b> and adds <i>", "leaves out {}": "the Arabic text leaves out <b>",
    "given twice, and programs use only one of them": "2 Arabic texts are given twice, and programs use only one of them: a, b", "marked as unfinished, so programs show the original": "1 of 3 Arabic text is marked as unfinished, so programs show the original: a", "without an original": "1 Arabic text is without an original: a",
    "still in {}": "2 of 3 Arabic texts are still in English: a, b", "text is": "1 of 3 Arabic text is missing: a", "texts are": "2 of 3 Arabic texts are missing: a, b", "{}: the {} text was translated from {}, the original says {} now": "Save the file: the Arabic text was translated from “a”, the original says “b” now", "{}: the text": "files: the text “A” differs: the denial is missing", "The catalog": "The catalog says that its texts are in fr, they should be in ar",
    # Pages of a site and of a translation
    "The section {} with {} passage{} {}": "The section “A” with 2 passages is not shown", "The passage": "The passage “A” is not shown", "The example": "The example “A” is not shown", "The heading": "The heading “A” has no original", "The cell": "The cell “A” says 3 days, the Arabic version says 4 days", " and {} more changes": "The passage “A” differs: “b” became “c” and 2 more changes", "in print": "“A” is not shown in print, a.css:3 hides it",
    "The cell {}{} says {} in the {} version": "The cell “yes” of “Offline” in “Basic” says “لا” in the Arabic version", "The program {} {}, which this passage does not name": "The program calls “Save” “حفظ”, which this passage does not name", "The section {} with {} passage{} is": "The section “A” with 2 passages is still in English", "{} still in {}": "“A” is still in English",
    "The {} {} has no original": "The row “A” has no original", "The {} {} is still in {}": "The title “A” is still in English", "The {} {} is {} in the {} version": "The warning “A” is only a tip in the Arabic version", "ordinary text": "The warning “A” is ordinary text in the Arabic version", "is missing in the {} version": "The passage “A” is missing in the Arabic version",
    **{x: f"The passage “A” says {x} 3 days, the Arabic version says 4 days" for x in ("at least", "at most", "less than", "more than")}, "the condition “{}” {}": "The passage “A” differs: the condition “if b” is missing",
    "version leaves out": "The passage “A” says 3 days, which the Arabic version leaves out", "which the": "The passage “A” says 3 days, which the Arabic version leaves out", "version says it in {}": "The passage “A” says 3 days, the Arabic version says it in “B”", "{} applies to {}, which the {} version does not say": "The passage “A” applies to basic, which the Arabic version does not say",
    "{} is not the agreed name{}": "“A” is not the agreed name, use “B”", "{} may differ: {}": "The passage “A” may differ: no word says that this is a duty", "{} mentions {}, the {} version does not": "The passage “A” mentions “b.py”, the Arabic version does not", "{} says {}, the {} version says {}": "The passage “A” says 3 days, the Arabic version says 4 days",
    "{} says {}, which the {} version leaves out": "The passage “A” says 3 days, which the Arabic version leaves out", "names the pages of the site": "site/sitemap.xml names the pages of the site", "stands for a written page": "site/a.html stands for a written page", "{}, the page says “{}”: {}": "description is “A”, the page says “B”: “A” became “B”",
    "{}, which the page {}": "description is “A”, which the page does not say", "{}. The site shows the text of {}": "The passage “A” differs: “b” became “c”. The site shows the text of revision 0123abc", "says the same in {} as {}": "a.md says the same in Arabic as b.md", "holds every text of {} in {}": "a.json holds every text of b.json in Arabic", "is the {} version of a page": "a.md is the Arabic version of a page",
    "replaced or archived": "The original is replaced or archived, the Arabic version does not say so", **{x: "2 Arabic texts have not changed since the original did: a from “b” to “c”, d" for x in ("text has", "texts have", "{} {} {} not changed since the original did: {} from {} to {}{}")},
    "{} has a number that could not be compared: {}": "The passage “A” has a number that could not be compared: “three”, “5”", "{} has a date that can be read in two ways, {} or {}: {}": "The passage “A” has a date that can be read in two ways, 2026-03-04 or 2026-04-03: “03/04/2026”", "{} and its {} version name times in two time zones, {} and {}. They were not converted": "The passage “A” and its Arabic version name times in two time zones, UTC and الكويت. They were not converted", "The passage {} could not be matched. At its place the {} version says {}": "The passage “A” could not be matched. At its place the Arabic version says “B”", "The passage {} says {}, the {} version says {}": "The passage “A” says 3 days, the Arabic version says 4 days", "The sentence {} could not be found in the {} version. A sentence beside it can say the same": "The sentence “A” could not be found in the Arabic version. A sentence beside it can say the same",
    # Values, options, scopes, places
    "the words do not stand at {} in {}{}": "the words do not stand at line 5 in a.md", " any more": "the words do not stand at word/document.xml /body/p[6] in a.docx any more", "{}/{}: {}. Name one with --at, as kazproof read shows it, or longer words": "help/a.docx: 2 places match: a.docx line 3, a.docx line 5. Name one with --at, as kazproof read shows it, or longer words",
    "“{}” differs in {}": "a.md: “A” differs in value: 3 days instead of at most 4 widgets", "{}: {} instead of {}": "a.md: “A” differs in value: 3 days instead of at most 4 widgets", "not stated": "a.md: “A” differs in value: not stated instead of 4 days",
    "how many were counted": "", "what it is compared with": "", "when it was measured": "", "which version or environment was measured": "", "whether the day or the month comes first": "",
    "it depends on the command: ": "it depends on the command: a: --b is required; c: --b is optional", "{}; the rest has to be read, the program says {}": "--a is required; the rest has to be read, the program says “b”", " (taken as {})": "stated 3 days, observed 4 (taken as day)", " at revision {}": "stated 3 days, observed 4 days at revision abc", "business day": "stated 3 business days, observed 4 days", "working hour": "stated 3 working hours, observed 4 hours", "half the price": "stated half the price, observed the full price", "the full price": "stated the full price, observed free of charge", "free of charge": "stated free of charge, observed half the price",
    "{}{} without evidence": "new page, 3 statements without evidence", "the command": "helps to define the command records export", "helps to define {} {}": "helps to define the command records export", "the evidence states several values: ": "the evidence states several values: 3 days, 4 days", "new: {}": "new: The passage “A” is not shown", "no longer: {}": "no longer: The passage “A” is not shown",
    **{f"{x} ": f"stated {x} 3 days, observed 4 days" for x in ("at least", "at most", "less than", "more than")}, ", the file is gone": "the statement is no longer in a.md, the file is gone", "it applies to another scope: ": "it applies to another scope: plan basic excludes team", "its scope is not settled: ": "its scope is not settled: evidence does not state its plan",
    "{} expects {}, not {}": "--days expects a whole number, not seven", "a whole number": "--days expects a whole number, not seven", "depends on {}{} in {}": "depends on the list of files in a.md", "the list of ": "depends on the list of files in a.md", "the absence of ": "depends on the absence of a in a.md", "is {} for the question of {}": "is decisive for the question of behavior",
}


def shapes(node: ast.AST) -> list[str]:
    """The sentences that an expression can give, with `{}` for each blank."""
    if isinstance(node, ast.Constant):
        return [node.value] if isinstance(node.value, str) else []
    if isinstance(node, ast.JoinedStr):
        return ["".join(x.value if isinstance(x, ast.Constant) else "{}" for x in node.values)]
    if isinstance(node, ast.IfExp):
        return shapes(node.body) + shapes(node.orelse)
    if isinstance(node, ast.BoolOp):
        return [y for x in node.values for y in shapes(x)]
    if isinstance(node, (ast.Tuple, ast.List)):
        return [y for x in node.elts for y in shapes(x)]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [f"{x}{y}" for x in shapes(node.left)[:4] or ["{}"] for y in shapes(node.right)[:4] or ["{}"]]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "strip":
        return shapes(node.func.value)
    return []


def spoken(node: ast.AST) -> Iterator[ast.AST]:
    """Every text in the code of the rules, without the descriptions of the code and the patterns that read a document."""
    for child in ast.iter_child_nodes(node):
        first = getattr(child, "body", None)
        if isinstance(child, ast.Expr) and isinstance(child.value, ast.Constant) or isinstance(child, ast.Call) and getattr(child.func, "attr", "") in ("compile", "sub", "match", "fullmatch", "search", "split", "findall", "finditer", "encode", "get", "partition"):
            continue
        if isinstance(child, (ast.Constant, ast.JoinedStr)):
            yield child
        if not isinstance(child, ast.JoinedStr) or first:
            yield from spoken(child)
        else:
            yield from (y for x in child.values if isinstance(x, ast.FormattedValue) for y in spoken(x))


def written(path: str, code: str | None = None) -> set[str]:
    found: set[str] = set()
    tree = ast.parse(code if code is not None else (SOURCE / path).read_text(encoding="utf-8"))
    named = {x.targets[0].id: x.value for x in tree.body if isinstance(x, ast.Assign) and isinstance(x.targets[0], ast.Name)}  # A sentence can have a name, because it is said in several places.
    for node in ast.walk(tree):
        given: list[ast.AST] = []
        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
            given = [named.get(x.id, x) if isinstance(x, ast.Name) else x for x in node.exc.args]
        elif isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "GAPS" and isinstance(node.value, ast.Dict):
            given = node.value.values
        elif isinstance(node, ast.Return) and isinstance(node.value, (ast.Tuple, ast.IfExp)) and path == "extract/statements.py":
            given = [z for x in ast.walk(node.value) if isinstance(x, ast.Tuple) for z in x.elts[1:]]
        elif isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in (*STORED, "fault"):
            given = [node.value]
        elif isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "REASONS" and isinstance(node.value, ast.Dict):
            given = node.value.values
        elif isinstance(node, ast.FunctionDef) and path in RETURNING and RETURNING[path] in (None, node.name):
            given = [x.value for x in ast.walk(node) if isinstance(x, ast.Return) and x.value is not None]
        elif isinstance(node, ast.Dict):
            given = [v for k, v in zip(node.keys, node.values, strict=True) if isinstance(k, ast.Constant) and k.value in STORED]
        elif isinstance(node, ast.Call):
            name = getattr(node.func, "id", getattr(node.func, "attr", ""))
            if name in TOLD and (name != "replace" or path == "extract/statements.py"):
                given = [*node.args, *(k.value for k in node.keywords)]
            elif name == "each":  # What long work does now.
                given = [named.get(x.id, x) if isinstance(x, ast.Name) else x for x in node.args[1:2]]
            elif name in ("append", "add") and isinstance(node.func, ast.Attribute) and getattr(node.func.value, "attr", getattr(node.func.value, "id", "")) in COLLECTED:
                given = node.args
            else:
                given = [k.value for k in node.keywords if k.arg in STORED]
        found.update(x for y in given for x in shapes(y))
    if path in EXPLAINING:
        found.update(x for y in spoken(tree) for x in shapes(y))
    return {x for x in (re.sub(r"\{\w+\}", "{}", y) for y in found) if " " in x.strip() and len(re.findall("[A-Za-z]{2,}", x)) > 1 and x not in ELSEWHERE}


KNOWN = {re.sub(r"\{\w+\}", "{}", x) for x in (*ALL, *FIELDS, *PROBLEMS)}
SAMPLES = ("{}", "7", "a.b", "“a”")  # what can stand in a blank


def swallowed(text: str, said: str) -> bool:
    """Whether words of the program stand in a piece that stays English, because a shorter sentence took the whole."""
    own = set(re.findall("[a-z]{2,}", text))
    return any(len(own.intersection(re.findall("[a-z]{2,}", x))) > 2 for x in re.findall("\u2068([^\u2069]*)\u2069", said))


def has_words(text: str) -> bool:
    if text in WHOLE:
        return not WHOLE[text] or (said := sentence(WHOLE[text], True)) is not None and not swallowed(text, said)
    ways = {text, text.strip(), text.strip(" .,;:"), text[:1].lower() + text[1:]}
    return bool(ways & KNOWN) or any((said := sentence(re.sub(r"\{\}", x, y))) is not None and not swallowed(text, said) for y in ways for x in SAMPLES)


class FixedTests(unittest.TestCase):
    def test_every_fixed_sentence_of_the_program_has_words(self):
        self.assertLessEqual({*CONSOLE, *EXPLAINING}, set(PATHS))
        lacking = {path: sorted(x for x in written(path) if not has_words(x)) for path in PATHS if path not in CONSOLE}
        self.assertEqual({k: v for k, v in lacking.items() if v}, {})

    def test_a_sentence_without_words_is_found(self):
        self.assertEqual(written("app/fixing.py", 'raise Conflict(f"{a} is blue")\nraise Conflict("nobody knows this" if a else f"{b} was lost")\nraise Conflict("--limit is wrong")'), {"{} is blue", "nobody knows this", "{} was lost", "--limit is wrong"})
        self.assertEqual(written("app/fixing.py", 'LOST = "all of it was lost"\nraise Conflict(LOST)'), {"all of it was lost"})
        self.assertEqual(written("app/fixing.py", 'out.faults.append("a leaf was lost")\nproblems.add(where, "a branch fell off")\nlines.append("not a sentence for a person")\nreason = "all of it was sold"'), {"a leaf was lost", "a branch fell off", "all of it was sold"})
        self.assertEqual(written("app/authoring.py", 'def _find():\n    return place, "missing", "the leaf was not found"'), {"the leaf was not found"})
        self.assertGreater(len(written("project.py")), 100)
        self.assertIn("{} counts in {}s", written("compare/usage.py"))
        self.assertNotIn("{} is blue", KNOWN)
        self.assertFalse(has_words("there is no earlier house to live in, {} was sold"))  # `there is no {x}` is known.

    def test_a_long_text_is_compared_with_few_sentences(self):
        """Every sentence is found by a word of its own. A page with hundreds of long reasons would take a quarter of a minute otherwise."""
        for which in ("all", "fields", "problems"):
            patterns, (known, rest) = _patterns(which), _index(which)
            self.assertEqual(sorted([*rest, *(n for found in known.values() for n in found)]), list(range(len(patterns))))
            self.assertLessEqual(len(rest), 3)
            self.assertLess(max(map(len, known.values())), 40)
            for number, one in enumerate(patterns):
                for sample in ("7", "a.b", "Its"):
                    if number not in rest:
                        text = sample.join(one.pieces)
                        self.assertTrue(any(number in known.get(word, ()) for word in re.findall("[A-Za-z]+", text)), text)

    def test_each_pair_fits_together(self):
        for english, arabic in [*ALL.items(), *FIELDS.items(), *PROBLEMS.items()]:
            with self.subTest(english):
                blanks = re.findall(r"\{(\w+)\}", english)
                self.assertLessEqual(set(blanks), set(BLANKS))
                self.assertRegex(arabic, "[\u0600-\u06ff]")
                self.assertLessEqual({int(x) for x in re.findall(r"\{(\d+)\}", arabic)}, set(range(len(blanks))))
                self.assertNotRegex(re.sub("\u2066[^\u2069]*\u2069", "", arabic), r"kazproof \w|[,;]|\?(?!\{)")
                if set(blanks) & {"x", "said"} and not set(blanks) & {"id", "day", "n", "word"}:  # Otherwise it would take what a person wrote for its own.
                    self.assertGreaterEqual(len(re.sub(r"\{\w+\}|[^A-Za-z]", "", english)), 5)

    def test_several_sentences_about_several_places(self):
        """Each piece gets its words, and none of them takes the next one for a part of its own."""
        text = "docs/en/delete.md: The passage “Only administrators can delete records.” differs: “Only administrators” became “All users”, the restriction is missing. The passage “We keep them. For 9 days.” says 9, the Arabic version says 5. 2 more could not be checked."
        self.assertEqual(bare(sentence(text, True)), "docs/en/delete.md: يوجد اختلاف في المقطع «Only administrators can delete records.»: «Only administrators» أصبح «All users»، الحصر غير موجود. في الأصل «We keep them. For 9 days.»: 9. وفي النسخة العربية: 5. تعذّر فحص غيرها، وعددها: 2.")
        text = "No applicable evidence. draft: draft is a draft. now: its scope is not settled: statement does not name a version, evidence covers 1, 2."
        self.assertEqual(bare(sentence(text, True)), "لا يوجد دليل ينطبق على هذه العبارة. draft: «draft» مسودة. now: نطاقه غير واضح: لا تذكر العبارة الإصدار، ويشمل الدليل: 1، 2.")
        text = "the archive was not imported, 2 problem(s):\n  pass-1/claims.jsonl:3 needs doc and lang\n  pass-1/claims.jsonl:4 repeats claim C-1, first seen at pass-1/claims.jsonl:2"
        self.assertEqual(bare(sentence(text)), "لم يُستورد التدقيق السابق، وعدد المشكلات فيه: 2. pass-1/claims.jsonl:3: يلزم doc وlang؛ pass-1/claims.jsonl:4: يتكرر claim «C-1»، وورد أول مرة في «pass-1/claims.jsonl:2».")
        self.assertEqual(bare(sentence("sources[0].root expected local path")), "sources[0].root: يلزم هنا مسار على هذا الجهاز")

    def test_the_words_are_those_of_the_window(self):
        """One idea has one word on every page, and no sentence promises that a document is right."""
        wrong = {}
        for texts in (EXPLAINED, FIELDS, PROBLEMS, REFUSED, *CHOICES.values()):
            for english, arabic in texts.items():
                if found := [x for rule in (wording.avoided, wording.spelling, wording.promise, wording.numbers) for x in rule("", "", re.sub("\u2066[^\u2069]*\u2069", "KazProof", arabic))]:
                    wrong[english] = found
        self.assertEqual(wrong, {})
        self.assertTrue([*wording.avoided("", "", "الملف غير كامل")])

    def test_records_have_no_numbers(self):
        self.assertEqual(sentence("fix:0a1b2c3d4e5f60718293a4b5 is proposed, only a proposal can be approved"), "حالة هذا التصحيح: مقترح. لا يمكن الموافقة إلا على تصحيح مقترح.")
        self.assertEqual(sentence("finding:0a1b2c3d4e5f60718293a4b5 is closed"), "حالة هذه الملاحظة: مغلقة. لذلك لم يعد هذا ممكنًا.")
        self.assertEqual(bare(sentence("Rana wrote a part of this correction, somebody else has to approve it")), "شارك «Rana» في كتابة هذا التصحيح. يجب أن يوافق عليه شخص آخر.")
        self.assertEqual(sentence("The sentence states more than one value. The evidence contradicts the statement again."), "تذكر الجملة أكثر من قيمة واحدة. عادت الأدلة تخالف العبارة.")
        self.assertIn("\u20662026-12-24", sentence("Evaluated at 2026-12-24T10:00:00Z"))

    def test_two_documents_that_disagree(self):
        self.assertEqual(sentence("value: at most 21 days / at most 25 days"), f"القيمة: {value('at most 21 days')} / {value('at most 25 days')}")
        self.assertEqual(bare(sentence("statement: Only librarians. / not on help/en/loans.md")), "العبارة: Only librarians. / غير موجودة في help/en/loans.md")

    def test_how_a_pair_was_found(self):
        """The line under `How this was found`, for every pair of the collection and every kind of point."""
        self.assertEqual(bare(sentence("value: at most 9 days, governing: at most 7 days")), "القيمة: 9 أيام كحد أقصى، وفي المستند المرجعي: 7 أيام كحد أقصى")
        self.assertEqual(bare(sentence("value: 9 days, first: 7 days; condition: if it is new; and closed, first: not stated")), "القيمة: 9 أيام، وفي العبارة الأولى: 7 أيام؛ الشرط: if it is new؛ and closed، وفي العبارة الأولى: غير مذكور")
        self.assertEqual(bare(sentence("scope: names no plan, governing: holds for plan basic, not for team")), "النطاق: لا يذكر الباقة، وفي المستند المرجعي: ينطبق على الباقة: basic، ولا ينطبق على: team")
        self.assertIsNone(sentence("mood: good, governing: bad"))
        seen = Counter()
        for name in ("pairs.txt", "pairs-unseen.txt"):
            for line in (Path(__file__).parent / "fixtures" / name).read_text(encoding="utf-8").splitlines():
                if not line.strip() or line.startswith("#"):
                    continue
                _, governing, other = (x.strip() for x in line.split("|"))
                tags = ["ar" if re.search("[\u0600-\u06ff]", x) else "en" for x in (governing, other)]
                for found in match(page(governing, tag=tags[0]), page(other, source="help", tag=tags[1]), NOW).relations:
                    if found.differences:
                        told = "; ".join(comparing.told({"relation": found.kind, "differences": [asdict(d) for d in found.differences]}))
                        said = sentence(told)
                        self.assertIsNotNone(said, told)
                        self.assertNotRegex(re.sub("\u2068[^\u2069]*\u2069|\u2066[^\u2069]*\u2069", "", said), "[A-Za-z]{2}", told)
                        seen[found.kind] += 1
        self.assertGreater(sum(seen.values()), 60, seen)
        lines = [comparing.told({"relation": "basis", "differences": [{"aspect": x} for x in figures.LACKS]})[0], *(comparing.told({"relation": "stale", "differences": [{"aspect": x, "governing": "at most 30 days", "other": "2027-01-01"}]})[0] for x in ("age", "page", "ended"))]
        for told in lines:
            self.assertNotRegex(re.sub("\u2068[^\u2069]*\u2069|\u2066[^\u2069]*\u2069", "", sentence(told) or told), "[A-Za-z]", told)

    def test_what_a_person_wrote_stays(self):
        for text in ("The page is wrong", "It is closed", "Rana is right, because the policy says so", "We agreed on this. The evidence contradicts the statement again.", "The office is open"):
            self.assertIsNone(sentence(text), text)

    def test_the_reason_of_a_person_never_becomes_another_one(self):
        """It can begin like a sentence of the program and go on in another way. Its Arabic words said the opposite once."""
        for text in ("The evidence is clear, the product gives 14 days.", "The place of the statement is a footnote.", "All findings are settled: I asked Kim.", "This rule was not tested by the linked evidence", "Our lawyer agrees. A policy asked for what the statement said, so a person has to confirm that this is settled.",
                     "The capture of the price page is older than 30 days.", "The duty was moved to the policy, the product is the same. A person has to confirm that the duty was lifted."):
            with self.subTest(text):
                self.assertIsNone(sentence(text))
                self.assertIsNone(pieces(text))
                self.assertEqual(words({"reason": text}), {})
        self.assertIn("«I read it»", bare(sentence("Recorded as I read it by the earlier audit.")))
        self.assertIn("Kim read it.", sentence("Changed evidence. Kim read it."))
        for text in ("A lawyer needs a reason", "the file has a mistake: 14 is right"):  # A refusal can leave something out, because its English words stand below it.
            self.assertRegex(words({"error": text})["said"][text][1], "[\u0600-\u06ff]")
            self.assertEqual((words({"reason": text}), pieces(text)), ({}, None))

    def test_reasons_and_notes_leave_nothing_out(self):
        self.assertEqual([x for x, said in {**REASONS, **NOTES, **EXPLAINED}.items() if loses(x, said)], [])
        self.assertTrue(loses("The evidence is {x}.", "لا يكفي الدليل للإجابة."))

    def test_words_that_the_program_chooses(self):
        for text, said in (("The evidence is ambiguous.", "حالة الدليل: محتمل في أكثر من مكان."), ("The duty was removed from the policy, the product is the same. A person has to confirm that the duty was lifted.", "أُزيل الالتزام من السياسة، ولم يتغير المنتج. يجب أن يؤكد شخص أن الالتزام لم يعد ساريًا."),
                           ("a footer cannot be read, the part word/footer1.xml is missing", "تعذّرت قراءة تذييل الصفحة: الجزء «word/footer1.xml» من الملف مفقود."), ("the text of this picture was not recognized", "لم يُتعرَّف على النص في هذه الصورة."),
                           ("All findings are settled: 2 closed, 1 withdrawn.", "حُسمت جميع الملاحظات."), ("Evaluated at 2026-12-24T00:00:00Z", "قُيّمت المستندات على أساس 2026-12-24"), ("Compared at 2026-12-24T10:05:00Z", "قورنت المستندات على أساس 2026-12-24 10:05 UTC")):
            self.assertEqual(bare(sentence(text, True)), said)

    def test_what_a_verification_found(self):
        from kazproof.app import proving, verifying
        for told in proving.TOLD.values():
            for text in (f"1 place {told}.", f"3 places {verifying._plural(told)}."):
                self.assertRegex(sentence(text) or "", "[\u0600-\u06ff].*: [13]\\.$", text)
        self.assertEqual(bare(sentence("Read every page. 3 places are right now. 1 other finding has the same cause.")), "Read every page. تبيّن عند التحقق ما يلي. المواضع الصحيحة الآن: 3. ملاحظات أخرى لها السبب المشترك نفسه: 1.")
        for text in ("2 places are not right now.", "3 places are fine.", "Read 2 places"):
            self.assertIsNone(sentence(text), text)

    def test_a_decision_that_is_not_possible_has_words_too(self):
        """The window names the decision, and the program says why not, by the name of the decision."""
        text = "nobody has looked at the evidence and found that occ:kept-en-records@2 is right. Use kazproof review decide first"
        bare_, arabic = words({"result": {"refused": {"withdraw": text}}})["said"][text]
        self.assertEqual((bare_, bare(arabic)), ("nobody has looked at the evidence and found that this statement is right. Decide on the page “Review” first", "لم يقارن أحد هذه العبارة بالأدلة ويجدها صحيحة. قرر ذلك أولًا."))
        self.assertEqual(words({"withdraw": text}), {})
        by = "comparison:0a1b2c3d4e5f60718293a4b5 changed since you looked at it, by kim on 2026-12-24 18:41 UTC: Same thing. Nothing was recorded, look at it again"
        self.assertEqual(bare(sentence(by)), "غيّر «kim» هذا الاختلاف بعد أن فتحتَ هذه الصفحة، بتاريخ 2026-12-24 18:41 UTC، والسبب المكتوب: Same thing. لم يُسجَّل شيء. افتح الصفحة من جديد.")

    def test_evidence_that_somebody_named_meanwhile_has_words_too(self):
        text = "evidence was named for claim:0a1b2c3d4e5f60718293a4b5 since you looked at it, by kim on 2026-12-24 18:41 UTC: Same thing. Nothing was recorded, look at it again"
        self.assertEqual(bare(sentence(text)), "حدّد «kim» دليلًا آخر بعد أن فتحتَ هذه الصفحة، بتاريخ 2026-12-24 18:41 UTC، والسبب المكتوب: Same thing. لم يُسجَّل شيء. افتح الصفحة من جديد.")

    def test_no_sentence_sends_somebody_from_the_window_to_a_command(self):
        """`kazproof` stays only where the window has nothing that does the same."""
        only = {"reference", "assist run", "example show"}  # tables of a manual out of the code of a program, a model, and what the permission to execute an example names
        said = {x for x in (*ALL, *(y for path in PATHS if path not in CONSOLE for y in written(path))) if "kazproof " in x}
        self.assertGreater(len(said), 40)
        self.assertEqual({x for x in said if "kazproof " in windowed(x) and not any(f"kazproof {y}" in windowed(x) for y in only)} - {"{id} is disputed. {x} Look at the evidence and use kazproof review {x}", "{} is disputed. {} Look at the evidence and use kazproof review {}"}, set())
        for before, after in (("nothing was evaluated yet, run kazproof audit", "nothing was evaluated yet, choose “Check now” on the page “Overview”"), ("sources changed, run kazproof watch or kazproof audit first", "sources changed, choose “Check now” on the page “Overview” first"),
                              ("Use kazproof group list", "Open the page “Corrections”"), ("Decide with kazproof review decide what that means", "Decide on the page “Review” what that means"), ("kazproof workspace status names them", "the page “Care of the project” names them"),
                              ("that is new. kazproof baseline list shows it", "that is new. The page “Approved states” shows it"), ("Look at the evidence and use kazproof review decide or kazproof review withdraw", "Look at the evidence and decide on the page “Review” or “Withdraw the finding” on the page “Review”"),
                              ("so kazproof reference writes it", "so kazproof reference writes it"), ("use kazproof watching", "use kazproof watching"), ("a permission file, name it with --permissions", "a permission file, give it on the page “Settings”")):
            self.assertEqual(windowed(before), after)
        for name in COMMANDS:
            self.assertNotIn("kazproof", windowed(f"Use kazproof {name} now"))
        text = "I ran kazproof watch and it was right"  # a person, who may have meant the terminal
        self.assertEqual((words({"reason": text}), words({"error": text})["said"][text][0]), ({}, "I ran “Check now” on the page “Overview” and it was right"))

    def test_the_kinds_of_records_are_those_of_the_program(self):
        from kazproof.domain import records
        self.assertLessEqual(set(KINDS), {x.kind for x in vars(records).values() if isinstance(x, type) and getattr(x, "kind", "")})
        self.assertEqual(set(RECORDS), {records.prefix(x) for x in KINDS})


if __name__ == "__main__":
    unittest.main()
