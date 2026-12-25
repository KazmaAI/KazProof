"""Values and fixed sentences of the program in Arabic, with the forms that Arabic has for one, two, a few and many."""
from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.compare.values import _SIGN, show
from kazproof.interfaces.window.plain import words
from kazproof.report.advice import COMMANDS, windowed
from kazproof.report.arabic import BLANKS, KINDS, RECORDS, loses, pieces, sentence, value
from kazproof.report.sentences import ALL, NOTES, REASONS
from kazproof.report.texts import ARABIC_TWO, ARABIC_UNITS, Words
from kazproof.report.view import Value
from kazproof.review.causes import _RULED


def bare(text: str | None) -> str | None:
    """Without the signs that keep a piece in its own direction."""
    return text and re.sub("[\u2066\u2068\u2069]", "", text)


class ValueTests(unittest.TestCase):
    def test_one_two_a_few_and_many(self):
        for english, arabic in (("1 day", "يوم واحد"), ("at most 1 hour", "ساعة واحدة كحد أقصى"), ("at most 2 days", "يومان كحد أقصى"), ("more than 2 days", "أكثر من يومين"), ("3 days", "3 أيام"), ("at least 10 days", "10 أيام كحد أدنى"),
                                ("11 days", "11 يومًا"), ("99 days", "99 يومًا"), ("100 days", "100 يوم"), ("103 days", "103 أيام"), ("2 business days", "يوما عمل"), ("30 to 40 days", "من 30 إلى 40 يومًا"), ("Friday and Sunday", "الجمعة والأحد")):
            self.assertEqual(value(english), arabic, english)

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
        for text in ("3 widgets", "at most 3 widgets", "Friday and parcels", "see below", "", "The passage “A” says 3 widgets, the Arabic version says 4 widgets"):
            self.assertIsNone(sentence(text), text)


class SentenceTests(unittest.TestCase):
    def test_what_a_document_says_stays_as_it_is(self):
        self.assertEqual(bare(sentence("The passage “Refunds take 2 days” says at most 2 days, the Arabic version says at most 8 days")), "في الأصل «Refunds take 2 days»: يومان كحد أقصى. وفي النسخة العربية: 8 أيام كحد أقصى")
        self.assertEqual(bare(sentence("“Keep {it}” differs in value: 30 days instead of at most 14 days")), "تختلف هذه العبارة عن «Keep {it}» في القيمة: 30 يومًا بدل 14 يومًا كحد أقصى")
        self.assertEqual(bare(sentence("help/a.md:3: “Keep it” differs in value: 30 days instead of at most 14 days.")), "help/a.md:3: «Keep it». تختلف عنها هذه العبارة في القيمة: 30 يومًا بدل 14 يومًا كحد أقصى.")

    def test_what_was_stated_and_what_was_observed(self):
        """The explanation that stands beside most findings."""
        self.assertEqual(bare(sentence("product/settings.toml retention.days: stated 30 days, observed at most 14 days.")), "product/settings.toml retention.days: تذكر العبارة 30 يومًا، والموجود فعلًا 14 يومًا كحد أقصى.")
        for text in ("days: stated 30 widgets, observed 14 days.", "days: stated 1 month, observed 14 days, a unit without an exact conversion.", "days: stated 30 days, observed nobody in the office"):
            self.assertIsNone(sentence(text), text)

    def test_a_remedy_can_quote_the_statement_that_decides(self):
        self.assertEqual(bare(sentence("State “Refunds take 8 days.” in every place, or show why the statement is right.")), "اذكر «Refunds take 8 days.» في كل المواضع، أو بيّن لماذا العبارة هنا صحيحة.")

    def test_every_fixed_remedy_has_words(self):
        for text in _RULED.pattern.replace("\\.", ".").replace(".+", "at most 14 days").split("|"):
            self.assertRegex(sentence(text) or "", "[\u0600-\u06ff]", text)


# Code whose sentences reach somebody in the window or a report: what is refused there, what is stored as a reason, and what is told about files that could not be read.
REFUSING = [f"app/{x}.py" for x in "answering approving auditing baselines fixing grouping keeping linking listing meanwhile prompting proving reading reporting reviewing searching settings showing starting verifying workspace".split()] + ["storage/recovery.py", "storage/database.py", "extract/html.py", "extract/markdown.py", "review/edits.py", "review/recorded.py", "review/rewrite.py", "interfaces/cli.py"] \
    + [f"interfaces/window/{x}.py" for x in ("home", "jobs", "needs", "server", *(f"actions/{y}" for y in "__init__ agents approve correct needs reports results review start".split()))]
STORING = [f"app/{x}.py" for x in "auditing authoring capture comparing extracting findings fixing grouping importing linking observing pairing projecting proving rehearsing reviewing surface verifying".split()] + ["evidence/assess.py", "evidence/authority.py", "storage/store.py"]
READING = [f"extract/{x}.py" for x in "documents drawing layout markdown office pdf scans sheets slides transcript word".split()] + [f"sources/{x}.py" for x in "files live manifest transcripts".split()] + ["evidence/stated.py", "extract/statements.py"]
TOLD = ("problem", "Note", "Malformed", "Gap", "_Gap", "Entry", "Unwritable", "Problem", "_tell", "Region", "Statement", "replace")
# Not for people in the window: requests that a page never sends, defects, and words that are no sentence.
ELSEWHERE = {"related limit must be non-negative", "there is no action {}", "{} takes long and has to be started", "the request is no JSON", "a name stands twice", "{} is no number", "two actions are called {}", "another form", "too slow", "this is no second start of KazProof", "looking never starts {} {}",
             "explain expects a claim, occurrence, decision or finding ID", "explain expects a claim, occurrence, decision or finding ID. For a comparison or a cause, kazproof next shows both sides and the evidence", "unknown task, there are {}", "a prompt is written in {}", "remaining work", "commit {}", "{} {}", "{}: {}", "{}{}. {}", "page {}", "{}. {}", "{}/{}: {}", "{}{}", "a layout", "the file", "the request", "described for {}", "the example brings its own documents and languages, name nothing else for it"}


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
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [f"{x}{y}" for x in shapes(node.left)[:1] or ["{}"] for y in ["{}"] if x != "{}"]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "strip":
        return shapes(node.func.value)
    return []


def written(path: str, code: str | None = None) -> set[str]:
    found: set[str] = set()
    tree = ast.parse(code if code is not None else (ROOT / "src/kazproof" / path).read_text(encoding="utf-8"))
    named = {x.targets[0].id: x.value for x in tree.body if isinstance(x, ast.Assign) and isinstance(x.targets[0], ast.Name)}  # A sentence can have a name, because it is said in several places.
    for node in ast.walk(tree):
        given: list[ast.AST] = []
        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call) and path in REFUSING:
            given = [named.get(x.id, x) if isinstance(x, ast.Name) else x for x in node.exc.args[:1]]
        elif isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "GAPS" and isinstance(node.value, ast.Dict):
            given = node.value.values
        elif isinstance(node, ast.Return) and isinstance(node.value, (ast.Tuple, ast.IfExp)) and path == "extract/statements.py":
            given = [z for x in ast.walk(node.value) if isinstance(x, ast.Tuple) for z in x.elts[1:]]
        elif isinstance(node, ast.Call):
            name = getattr(node.func, "id", getattr(node.func, "attr", ""))
            if name in TOLD and (name != "replace" or path == "extract/statements.py") and path not in STORING or name == "Unwritable":
                given = [*node.args, *(k.value for k in node.keywords)]
            elif path in STORING:
                given = [k.value for k in node.keywords if k.arg in ("reason", "note")]
        found.update(x for y in given for x in shapes(y))
    return {x for x in (re.sub(r"\{\w+\}", "{}", y) for y in found) if " " in x.strip() and "--" not in x and x not in ELSEWHERE}


KNOWN = {re.sub(r"\{\w+\}", "{}", x) for x in ALL}


class FixedTests(unittest.TestCase):
    def test_every_fixed_sentence_of_the_program_has_words(self):
        lacking = {path: sorted(x for x in written(path) if x not in KNOWN and x.rstrip(".") not in KNOWN and x[:1].lower() + x[1:] not in KNOWN and sentence(x) is None) for path in dict.fromkeys((*REFUSING, *STORING, *READING))}
        self.assertEqual({k: v for k, v in lacking.items() if v}, {})

    def test_a_sentence_without_words_is_found(self):
        self.assertEqual(written("app/fixing.py", 'raise Conflict(f"{a} is blue")\nraise Conflict("nobody knows this" if a else f"{b} was lost")\nraise Conflict("--limit is wrong")'), {"{} is blue", "nobody knows this", "{} was lost"})
        self.assertEqual(written("app/fixing.py", 'LOST = "all of it was lost"\nraise Conflict(LOST)'), {"all of it was lost"})
        self.assertGreater(sum(len(written(x)) for x in REFUSING), 100)
        self.assertNotIn("{} is blue", KNOWN)

    def test_each_pair_fits_together(self):
        for english, arabic in ALL.items():
            with self.subTest(english):
                blanks = re.findall(r"\{(\w+)\}", english)
                self.assertLessEqual(set(blanks), set(BLANKS))
                self.assertRegex(arabic, "[\u0600-\u06ff]")
                self.assertLessEqual({int(x) for x in re.findall(r"\{(\d+)\}", arabic)}, set(range(len(blanks))))
                self.assertNotRegex(arabic, r"kazproof \w|[,;]|\?(?!\{)")
                if set(blanks) & {"x", "said"} and not set(blanks) & {"id", "day", "n"}:  # Otherwise it would take what a person wrote for its own.
                    self.assertGreaterEqual(len(re.sub(r"\{\w+\}|[^A-Za-z]", "", english)), 5)

    def test_records_have_no_numbers(self):
        self.assertEqual(sentence("fix:0a1b2c3d4e5f60718293a4b5 is proposed, only a proposal can be approved"), "حالة هذا التصحيح: مقترح. لا يمكن الموافقة إلا على تصحيح مقترح.")
        self.assertEqual(sentence("finding:0a1b2c3d4e5f60718293a4b5 is closed"), "حالة هذه الملاحظة: مغلقة. لذلك لم يعد هذا ممكنًا.")
        self.assertEqual(bare(sentence("Rana wrote a part of this correction, somebody else has to approve it")), "شارك «Rana» في كتابة هذا التصحيح. يجب أن يوافق عليه شخص آخر.")
        self.assertEqual(sentence("The sentence states more than one value. The evidence contradicts the statement again."), "تذكر الجملة أكثر من قيمة واحدة. عادت الأدلة تخالف العبارة.")
        self.assertIn("\u20662026-12-24", sentence("Evaluated at 2026-12-24T10:00:00Z"))

    def test_two_documents_that_disagree(self):
        self.assertEqual(sentence("value: at most 21 days / at most 25 days"), f"القيمة: {value('at most 21 days')} / {value('at most 25 days')}")
        self.assertEqual(bare(sentence("statement: Only librarians. / not on help/en/loans.md")), "العبارة: Only librarians. / غير موجودة في help/en/loans.md")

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
        self.assertEqual([x for x, said in {**REASONS, **NOTES}.items() if loses(x, said)], [])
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

    def test_no_sentence_sends_somebody_from_the_window_to_a_command(self):
        """`kazproof` stays only where the window has nothing that does the same."""
        only = {"reference", "assist run"}  # tables of a manual out of the code of a program, and a model
        said = {x for x in (*ALL, *(y for path in dict.fromkeys((*REFUSING, *STORING, *READING)) for y in written(path))) if "kazproof " in x}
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
