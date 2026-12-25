"""Sentences become statements with their meaning and place. Nothing readable disappears without a reason."""
from __future__ import annotations

from pathlib import Path
import re
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.compare.published import gravity
from kazproof.domain.records import Claim
from kazproof.evidence.stated import Glossary, page_info, read_page
from kazproof.extract.documents import read
from kazproof.extract.languages import Language, language, register
from kazproof.extract.quantities import facts
from kazproof.extract.statements import Reading, Statement, analyse, extract, sentences
from kazproof.extract.text import squash

FIXTURES = ROOT / "tests" / "fixtures"
TYPES = {".md": "text/markdown", ".html": "text/html", ".txt": "text/plain"}
PLAIN = {"modality": "is", "polarity": "positive", "quantifier": None, "conditions": [], "exceptions": [], "facts": []}


def fact(item) -> str:
    return f"{item.operator} {item.value}{'-' + str(item.high) if item.high is not None else ''} {item.unit or ''}"


def shape(item: Statement) -> dict:
    return {"text": item.text.rstrip(".!؛"), "modality": item.modality, "polarity": item.polarity, "quantifier": item.quantifier,
            "conditions": list(item.conditions), "exceptions": list(item.exceptions), "facts": [fact(f) for f in item.facts if f.kind == "number"]}


def differences(name: str) -> tuple[list[str], int]:
    """Labelled sentences whose analysis differs, and the number of sentences. Backquotes in a label mark code."""
    found, total = [], 0
    for tag, rows in tomllib.loads((FIXTURES / name).read_text(encoding="utf-8")).items():
        for row in rows:
            total += 1
            raw, plain = row["text"], row["text"].replace("`", "")
            item = analyse(plain, tag, protected=[(raw.index("`"), raw.rindex("`") - 1)] if "`" in raw else ())
            got = {**shape(item), "is": item.disposition, "parts": [shape(p) for p in item.parts]}
            wanted = {**PLAIN, **row, "text": plain.rstrip(".!؛"), "parts": [{**PLAIN, **p} for p in row.get("parts", [])]}
            found += [f"{plain}: {k} expected {wanted[k]!r}, got {got[k]!r}" for k in wanted if wanted[k] != got[k]]
    return found, total


def reading(name: str, tag: str = "en") -> tuple[Reading, object]:
    path = FIXTURES / "pages" / name
    document = read(path.read_bytes(), TYPES[path.suffix], name)
    return extract(document, tag), document


def page(text: str, kind: str = ".md", tag: str = "en") -> Reading:
    return extract(read(text.encode("utf-8"), TYPES[kind]), tag)


class MeaningTests(unittest.TestCase):
    maxDiff = None

    def test_labelled_sentences(self):
        for name, size in (("statements.toml", 51), ("statements-check.toml", 45)):
            found, total = differences(name)
            self.assertEqual((found, total), ([], size))

    def test_third_set_keeps_its_result(self):
        found, total = differences("statements-unseen.toml")
        self.assertEqual((len(found), total), (4, 40), "\n".join(found))

    def test_noun_that_looks_like_an_instruction(self):
        for text, expected in (("Backup files are encrypted.", "checkable"), ("Search history can be cleared.", "checkable"), ("Export jobs will stop after an hour.", "checkable"),
                               ("Check that the box is ticked.", "procedure"), ("Select the plan that is active.", "procedure"), ("Search the list.", "procedure")):
            self.assertEqual(analyse(text, "en").disposition, expected, text)

    def test_lists_of_nouns_are_not_split(self):
        """Words such as `release`, `tests` or `work` are nouns in a list of objects."""
        for text in ("Drop fixed paths, pins, release rules, source discovery and writes.", "The task has its deliverable, relevant tests, negative controls and a clear handoff.",
                     "This is a backup and restore tool.", "The app supports export and import of files.", "Finish with task ID, outcome, branch, work, event commits and tests.",
                     "Search, sort and filter settings can be saved."):
            with self.subTest(text=text):
                item = analyse(text, "en")
                self.assertEqual(([p.text for p in item.parts], item.disposition in ("checkable", "procedure")), ([], True))
        self.assertEqual(analyse("Search, sort and filter settings can be saved.", "en").disposition, "checkable")
        for text, parts in (("Users can open reports and process them.", ["Users can open reports", "process them"]),
                            ("The console prints every place and logs errors.", ["The console prints every place", "logs errors"]),
                            ("Exports are encrypted, links expire after 7 days, and drafts stay private.", ["Exports are encrypted", "links expire after 7 days", "drafts stay private"])):
            with self.subTest(text=text):
                self.assertEqual([p.text for p in analyse(text, "en").parts], parts)

    def test_code_can_be_the_subject(self):
        text = "It is reported, and sample remove confirms it. days_kept is 30."
        document = read(b"It is reported, and `sample remove` confirms it. `days_kept` is 30.\n", "text/markdown", "a.md")
        found = extract(document, "en").statements
        self.assertEqual([s.text for s in found], [text[:46], text[47:]])
        self.assertEqual([(p.text, p.subject) for p in found[0].parts], [("It is reported", ""), ("sample remove confirms it", "")])

    def test_a_word_inside_code_is_no_verb(self):
        """`purge` belongs to the name of the option, so nothing is asserted before `and`."""
        for text in ("`records purge --yes` and `records purge --dry-run` cannot be combined.", "`export start` and `export stop` need a name."):
            with self.subTest(text):
                self.assertEqual(analyse(text, "en", protected=[m.span() for m in re.finditer(r"`[^`]*`", text)]).parts, ())
        text = "`export start` writes a file and `export stop` deletes it."
        self.assertEqual(len(analyse(text, "en", protected=[m.span() for m in re.finditer(r"`[^`]*`", text)]).parts), 2)

    def test_contrast_without_a_verb(self):
        item = analyse("خطة الفريق متاحة للجميع، أما خطة الأعمال فهي للشركات.", "ar")
        self.assertEqual(len(item.parts), 2)
        self.assertEqual(analyse("الدعم متاح بالعربية، والإنجليزية.", "ar").parts, ())

    def test_shared_condition_reaches_every_part(self):
        item = analyse("If the plan is Basic, exports are limited to 100 rows and links expire after 7 days.", "en")
        self.assertEqual([p.conditions for p in item.parts], [("If the plan is Basic",)] * 2)
        self.assertEqual([[fact(f) for f in p.facts] for p in item.parts], [["le 100 row"], ["eq 7 day"]])
        item = analyse("Members can export reports and delete drafts, except on trial plans.", "en")
        self.assertEqual([(p.modality, p.exceptions) for p in item.parts], [("can", ("except on trial plans",))] * 2)

    def test_a_second_value_keeps_what_it_measures(self):
        for text, tag, wanted in (
                ("Files are kept for 14 days on Basic and 90 days on Team.", "en", [("", "is", "positive"), ("Files are kept for", "is", "positive")]),
                ("Files are not kept longer than 14 days on Basic, 30 days on Pro and 90 days on Team.", "en", [("", "is", "positive")] + [("Files are not kept longer than", "is", "positive")] * 2),
                ("Files must be kept for 14 days and reports must be kept for 90 days.", "en", [("", "must", "positive"), ("", "must", "positive")])):
            with self.subTest(text):
                self.assertEqual([(p.subject, p.modality, p.polarity) for p in analyse(text, tag).parts], wanted)

    def test_the_month_of_may_permits_nothing(self):
        for text, expected in (("Guests in May 2027 stayed for 3 days.", "is"), ("Prices of 3 May apply.", "is"), ("May 2027 brought 3 changes.", "is"), ("You may export 3 files.", "may"),
                               ("You may not export 3 files.", "must_not"), ("Reports may be kept.", "may")):
            self.assertEqual(analyse(text, "en").modality, expected, text)

    def test_how_something_was_measured_stays_with_the_figure(self):
        for text, parts in (("Measured on version 3.1 in May 2027, an export takes 9 seconds.", 0), ("Version 7.2 needs 30% less storage than version 7.1, measured in July 2027.", 0),
                            ("Exports take 9 seconds, imports take 4 seconds.", 2)):
            self.assertEqual(len(analyse(text, "en").parts), parts, text)

    def test_a_title_with_a_date_asserts_nothing(self):
        for text, tag, said in (("Returns in 2025", "en", False), ("Prices of May 2027", "en", False), ("The offer ends on 1 May 2027", "en", True), ("Free for 30 days", "en", True),
                                ("الأسعار في 2027", "ar", False), ("ينتهي العرض في 1 مايو 2027", "ar", True)):
            found = extract(read(f"# {text}\n".encode(), "text/markdown", "page.md"), tag)
            self.assertEqual(bool(found.statements), said, text)

    def test_a_heading_with_its_number_is_a_name(self):
        for tag, heading, says in (("en", "Chapter 3", False), ("en", "Rules for guests 4.2", False), ("en", "Annex 12", False), ("en", "Help 3", False), ("en", "Release 4", False), ("en", "The plan includes 3", True), ("en", "Requires version 3", True), ("en", "Version 3 is supported", True), ("en", "Version 4 only", True), ("ar", "الفصل 3", False), ("ar", "الملحق ٤", False),
                                   ("en", "Files: 20", True), ("en", "Files per project = 20", True), ("en", "20 files", True), ("en", "At most 3 projects", True), ("en", "Exports are kept for 30 days", True), ("en", "Trial 14 days", True), ("en", "Price € 30", True), ("en", "Up to 5", True)):
            with self.subTest(heading):
                self.assertEqual([x.text for x in page(f"# {heading}\n", tag=tag).statements], [heading] if says else [])

    def test_a_heading_with_a_number_before_it(self):
        """`8. Changes of these terms` once agreed with a rule about changes of the terms."""
        for tag, heading, says in (("en", "8. Changes of these terms", False), ("en", "7. Sign-in", False), ("en", "6. Closed accounts", False), ("en", "8.2 Medical certificates", False), ("ar", "٨-٢ الشهادات الطبية", False), ("ar", "٨. تغيير الشروط", False), ("en", "The flu campaign 2026-2027", False), ("en", "1.1 Opening hours", False),
                                   ("en", "Refunds are not possible", True), ("en", "8. Refunds are not possible", True), ("en", "3 working days", True), ("en", "2.5 litres of water", True), ("ar", "٣ أيام عمل", True), ("ar", "٨. الاسترداد غير ممكن", True)):
            with self.subTest(heading):
                self.assertEqual([x.text for x in page(f"# {heading}\n", tag=tag).statements], [heading] if says else [])
        self.assertEqual([(s.text, s.order) for s in page("1. Open the door.\n2. Wait 5 minutes.\n").statements], [("Open the door.", 1), ("Wait 5 minutes.", 2)])

    def test_a_mark_behind_code_that_ends_with_one(self):
        text = "Write to Who?. Then wait. Run a.b now."
        self.assertEqual([text[a:b] for a, b in sentences(text, language("en"), [(9, 13), (30, 33)])], ["Write to Who?.", "Then wait.", "Run a.b now."])

    def test_units_of_two_words(self):
        for text, unit in (("180 مللي ثانية", "millisecond"), ("5 ميغا بايت", "megabyte"), ("5 ثوان", "second")):
            self.assertEqual([f.unit for f in facts(text, "ar")], [unit], text)

    def test_a_denial_inside_a_clause_belongs_to_the_clause(self):
        for tag, positive, negative in (
                ("en", ("A device that has not been used for 14 days is signed out.", "A device nobody uses for 14 days is signed out.", "A device that nobody uses for 14 days is signed out.", "We keep a booking that was not paid for 15 minutes.", "An account that was not used is deleted.", "A fine that is unpaid is doubled.", "We delete an account that was not used and not paid.",
                        "A customer who does not agree can cancel.", "A person who cannot walk can call us.", "Bookings not paid within 2 days are cancelled.", "A room that you no longer need can be given back.", "Items which have never been opened can be returned.", "If nobody answers, we close the request.", "A product the customer did not order is taken back.",
                        "Approval no. 0000-0000 is valid until 14 May.", "Approval no. HC-12 is valid.", "Rule No. 5 applies.", "Order no 4711 was sent.", "The fee is not only for adults.", "A fast connection is needed."),
                 ("You cannot cancel a device that was used.", "Nobody may enter.", "No one may enter.", "Nothing is stored.", "No.", "Messages that expired are not returned.", "Files that are too large cannot be sent.", "A dog that barks cannot enter.", "An order that has been sent can no longer be changed.", "An order that was not paid cannot be sent.", "We regret that dogs are not allowed.",
                  "Please note that the fee is not refunded.", "Make sure that the door is not open.", "It is a fact that tickets are not refunded.", "The deposit, which is not refunded, is 50 dinars.", "Smoking not allowed.", "Children who are ill do not come to school.", "There is no 24-hour service.", "The plan has no 5 GB limit.", "Adults go without food for 10 hours.", "Patients refrain from eating.", "Adults fast for 10 hours.",
                  "Remember that we do not open on Friday.", "The rule that guests cannot smoke applies to all.", "On the Start plan nobody can be added beyond the people who are included.", "In spring nobody works where it is cold.")),
                ("ar", ("الجهاز الذي لم يُستخدم لمدة 14 يومًا يُسجَّل خروجه.", "نحذف الحساب الذي لم يُستعمل لمدة 24 شهرًا.", "قاعة الانتظار مفتوحة لمن لا يحمل تذكرة.", "الغرامة التي لم تُدفع تتضاعف.", "نحتفظ بحجز لم يُدفع ثمنه 15 دقيقة.", "كل طلب لم يُدفع يُلغى.", "إن لم تنطلق آخر رحلة، فإننا ندفع أجرة الفندق.", "إذا لم يستخدمه أحد فإنه يخرج من الحساب.", "الموافقة رقم 0000 سارية.",
                        "ويُسمح لكم بشرب الماء غير الغازي."),
                 ("لا يمكنك إلغاء الجهاز الذي استُخدم.", "الرسائل التي انتهت صلاحيتها لا تُعاد.", "التذكرة التي لا تُقرأ غير صالحة.", "لا يُسمح لأحد بالدخول.", "لا.", "الخدمة غير متاحة.", "من غير المسموح التدخين.", "يمتنع البالغون عن الطعام 8 ساعات.", "يصوم البالغون 10 ساعات.", "مكتب دبي لا يفتح يوم الجمعة.", "الموظف لم يحضر.", "الرسوم، التي لا تُرد، تبلغ 50 دينارًا.", "رسوم الحجز لا تُسترد.", "من دون حجز لا يمكن الدخول.", "كل موظف لا يحضر.", "المستخدمون الذين لا يدفعون لا يدخلون."))):
            for text, polarity in (*((x, "positive") for x in positive), *((x, "negative") for x in negative)):
                with self.subTest(text):
                    item = analyse(text, tag)
                    self.assertEqual((item.polarity, item.modality == "must_not" and polarity == "positive"), (polarity, False))

    def test_only_the_denial_of_the_clause_is_left_out(self):
        """`الضيف الذي لا يملك تذكرة لا يدخل` was read as if he may enter, and `the app is not free` as if it were."""
        for tag, positive, negative in (
                ("en", ("We keep cards that nobody collected.", "The order that was not paid is deleted.", "This page is about services that do not run.", "A report that nobody read is deleted.", "Old cards that nobody used are deleted.", "Items you do not need can be returned.", "Meals that contain no meat are marked green.", "Whoever has not paid by Friday is told by mail.", "What is not used is thrown away.", "The no-show fee is 20 dollars."),
                 ("We do not keep cards that nobody collected.", "Items you do not need cannot be returned.", "The author claims that nobody came.", "A gold ticket is a ticket that cannot be refunded.", "There are rooms that nobody can book.", "The council regrets that no money is left.", "The house rules state that nobody may smoke.", "The council decided that no dog may enter.", "This year you do not pay for what is included.", "What is not used is not thrown away.", "The app is not free.", "The app isn't free.", "Parking is not always free.", "This is a no-smoking area.",
                  "The first month you do not need a card that is valid.", "Meals that contain no meat are not marked.")),
                ("ar", ("الضيف الذي لا يملك تذكرة يدفع عند المكتب.", "كل ما لا يُستخدم يُرمى.", "الضيف الذي يملك تذكرة لم تُستخدم يدخل مرة أخرى.", "لا يزال المكتب مفتوحًا."),
                 ("الضيف الذي لا يملك تذكرة لا يدخل.", "الضيف الذي لا يملك بطاقة لا يستلم تذكرة.", "العضو الذي لا يحضر الدرس لا يستطيع أن يسترد المبلغ.", "من يحمل بطاقة لا يدفع.", "كل ضيف يحمل بطاقة لا يدفع.", "يُسمح لمن يحمل بطاقة ولا يدفع.", "كل ما لا يُستخدم لا يُرمى.", "الدراجة التي لا تُستخدم 30 يومًا لا تُزال."))):
            for text, polarity in (*((x, "positive") for x in positive), *((x, "negative") for x in negative)):
                with self.subTest(text):
                    self.assertEqual(analyse(text, tag).polarity, polarity)

    def test_once_a_year_is_no_condition(self):
        for text, condition in (("We practise the evacuation once a year.", None), ("Read it once a day and write it down.", None), ("Rooms are cleaned once per shift.", None), ("It can be changed once.", None), ("It works only once.", None), ("Count the shelf once more.", None), ("Call at once, at any time.", None),
                                ("The link works once and only for an hour.", None), ("Tax is rounded once on the total.", None), ("Once a week we meet.", None), ("The museum was once a prison.", None), ("It is serviced once a season.", None), ("Once inside, take off your shoes.", "Once inside"), ("Once again, press the key.", None), ("Once every hour it saves.", None),
                                ("Once you have paid, we send it.", "Once you have paid"), ("We send it once the order is sent.", "once the order is sent"), ("We send it once a request is approved.", "once a request is approved"), ("Once payment is received, we ship.", "Once payment is received"),
                                ("Once opened, the milk keeps for 3 days.", "Once opened"), ("It starts once every member has agreed.", "once every member has agreed")):
            with self.subTest(text):
                self.assertEqual(analyse(text, "en").conditions, (condition,) if condition else ())

        self.assertEqual([analyse("We practise the evacuation once a year.", "en", form=x).disposition for x in ("paragraph", "label")], ["checkable", "narrative"])

    def test_a_range_is_no_two_assertions(self):
        self.assertEqual(analyse("Vaccines are kept between 2 °C and 8 °C.", "en").parts, ())
        self.assertEqual(len(analyse("Vaccines are kept for 2 days and drugs for 8 days.", "en").parts), 2)

    def test_a_title_belongs_to_the_name_behind_it(self):
        """`Ask at the desk for Ms.` was one statement and `Haddad` another. The bar shows where a sentence really ends."""
        for tag, texts in (
                ("en", ("Ask at the desk for Ms. Haddad.", "Ask Mr. Benaissa, Mrs. Toubal or Prof. Dr. Smith.", "Written by Prof. Haddad.|She works here.", "The fee is 5 dinars.|Ms. Haddad knows it.", "Bring a card, e.g. Visa.", "The last day, i.e. Friday, is free.", "It takes approx. 5 minutes.", "See Fig. 3 and Figs. 4 and 5.", "See Fig. A.",
                        "See p. 5, pp. 7 to 9 and vol. 2.", "Rule No. 5 applies.", "The room is on floor No. 3.|Ask there.", "The answer takes 5 ms.|Ask there.", "She has MS.|Ask there.", "Ask the prof.|Then go home.", "Eat a fig.|Ask there.", "It costs 50 p.|3 people paid.", "Is it open?|No.|It is closed.",
                        "Vaccines are kept between 2 °C and 8 °C.|Read the thermometer once a day and write the value on the sheet.")),
                ("ar", ("اسأل عن د. سامي حداد.", "د. سامي يعمل هنا.", "تكلم مع د. علي حسن.", "راجع أ.د. سامي حداد.", "راجع أ. د. سامي حداد.", "يعمل هنا د. سامي ود. ليلى.", "الموعد مع (د. سامي حداد) غدًا.", "اتصل بنا.|د. سامي يجيب.", "انتظر 5 د.|ثم اسأل.", "العيادة في المبنى د.|اسأل هناك.", "القاعة أ.|اسأل هناك.", "فيتامين د.|تناوله يوميًا.",
                        "الخيارات هي أ، ب، ج، د.|الجواب في الصفحة التالية.", "نرحب بكم بكل ود.|فريقنا ينتظركم.", "لا بد.|سنعود غدًا.", "الطابق رقم 3.|اسأل هناك.", "د.|افتح النافذة."))):
            for text in texts:
                with self.subTest(text):
                    plain = text.replace("|", " ")
                    self.assertEqual("|".join(plain[a:b] for a, b in sentences(plain, language(tag))), text)
        self.assertEqual([analyse(x, "en").parts for x in ("Vaccines are kept between 2 °C and 8 °C.", "Read the thermometer once a day and write the value on the sheet.")], [(), ()])

    def test_a_sentence_ends_behind_a_unit_of_one_letter(self):
        for text, tag, pieces in (("Keep it at 2 to 8 °C. Do not freeze it.", "en", 2), ("Up to 46 °F. It is cold.", "en", 2), ("Use 5 V. Do not use more.", "en", 2), ("A fuse of 10 A. Never bridge it.", "en", 2), ("Ask J. Smith about it.", "en", 1), ("It is sold in the U.S. and here.", "en", 1), ("Take vitamin C. difficile is a germ.", "en", 1),
                                  ("احفظه في حرارة 8 °م. لا تجمده.", "ar", 2), ("Approval no. HC-12 is valid. It ends soon.", "en", 2), ("Is it open? No. It is closed.", "en", 3)):
            with self.subTest(text):
                self.assertEqual(len(sentences(text, language(tag))), pieces, [text[a:b] for a, b in sentences(text, language(tag))])

    def test_the_answer_behind_an_arabic_condition(self):
        item = analyse("إذا وصلت حافلتك متأخرة 60 دقيقة على الأقل فإننا نرد إليك نصف الثمن.", "ar")
        self.assertEqual(item.conditions, ("إذا وصلت حافلتك متأخرة 60 دقيقة على الأقل",))
        for text, condition in (("إذا طلبت المساعدة فاحضر إلى نقطة اللقاء.", "إذا طلبت المساعدة"), ("إن لم تزورونا من قبل فابدؤوا بهذه الصفحة.", "إن لم تزورونا من قبل"), ("إذا كانت الخزانة مكسورة فأبلغنا خلال 24 ساعة.", "إذا كانت الخزانة مكسورة")):
            self.assertEqual(analyse(text, "ar").conditions, (condition,))
        self.assertEqual(analyse("عند الدفع في فرع المدينة يُطلب فحص البطاقة.", "ar").conditions, ("عند الدفع في فرع المدينة",))

    def test_a_condition_without_a_comma_ends_where_the_main_clause_begins(self):
        """The whole sentence was a condition, and `if you are late you cannot enter` agreed with `if you are late you can enter`."""
        for tag, table in {
                "en": {"If you are late | you cannot enter the hall.": "negative", "When the lamp is red | the door must stay closed.": "positive", "If the card is in the box | it can be used.": "positive", "If the door is open | do not enter.": "negative", "Without a ticket | nobody may enter.": "negative", "If you have questions | we help you.": "positive",
                       "When the hall that the club uses is closed | the pool is not open.": "negative", "If you think you can win": "", "If you want to change the date of your visit": "", "If the order you have is late": "", "After the lamp in the hall is red": "", "If the bus is late and does not come": ""},
                "ar": {"إذا تأخرت 15 دقيقة | لا يُلغى الموعد.": "negative", "إذا كانت لديك بطاقة | لا تنتظر في الصف.": "negative", "إذا كنت لا تستطيع الحضور | يمكنك الإلغاء.": "positive", "إذا كان الجهاز لا يعمل | نستبدله خلال يومين.": "positive", "إذا كان الجهاز مغلقًا | لا يصل التنبيه.": "negative", "إذا دفعت 5 يورو | نرسل لك البطاقة.": "positive",
                       "بعد أن يصل الطلب | نرسل لك رسالة.": "positive", "عندما يصل الباص | لا تفتح البوابة.": "negative", "إذا تعطل الجهاز الذي تستخدمه | يبدله المكتب.": "positive", "بدون بطاقة | لا يمكنك الدخول.": "negative", "إذا أردت أن تغير الموعد": "", "قبل أن تدخل القاعة": "", "إذا كان الجهاز لا يعمل": "", "إذا ظهر طفح لا يختفي": "", "بعد ذلك أعد البضاعة بعملية نقل ثانية": ""}}.items():
            for text, polarity in table.items():
                condition, _, rest = text.partition(" | ")
                with self.subTest(text):
                    item = analyse(text.replace(" | ", " "), tag)
                    self.assertEqual((item.conditions, item.polarity if rest else ""), ((condition,), polarity))

    def test_what_was_is_planned_or_only_an_example(self):
        """`Until September 2026 the free trial lasted 14 days` was compared with the rule of today."""
        for tag, table in {
                "en": {"tells how it was": ("Until September 2026 the free trial lasted 14 days.", "It used to be once a day.", "Before, they ended after 24 hours.", "In those days routine blood results took five working days.", "For passwords from before this change 8 were enough.", "A password with 6 characters was enough at that time.",
                                            "Until the end of 2022 another rule applied: “A large locker costs 3 dinars for each day.”", "Previously, exports were kept for 14 days.", "The building dates from 1891 and used to be a market.", "Back then it cost 5 dinars.", "The deposit was 10 dinars before 2024.", "Years ago the deposit was 10 dinars.", "An earlier version of this page said that towels cost 2 dinars."),
                       "an example": ("Example: Karim packs a suitcase of 11 kilograms for the coach.", "Example – your appointment is on Tuesday at 10:00.", "SAMPLE – Approval no. 0000-0000, valid until 14 May.", "Example 2: the member pays 6 dinars."),
                       "a plan": ("We are considering keeping the clinic open until 17:00 on Saturdays.", "We are planning to open at 7:00.", "The clinic is thinking about closing at 18:00.", "It is planned to open at 6:00."),
                       "quotes others": ("Older leaflets from 2022 still say: “Refunds are paid within 15 working days.”", "An old page says “Exports are kept for 14 days”."),
                       "": ("After your trial has ended, we keep the data for 60 days.", "Example pages are deleted after 30 days.", "We consider a request within 5 days.", "The price was raised and is now $24.", "Bookings that were made before 2026 stay valid for 12 months.", "Before the 2027 season starts, book your locker within 5 days.", "Before the appointment, adults do not eat for 10 hours.", "Until September 2026 the free trial lasts 14 days.", "The tool used to delete files needs 5 minutes.",
                            "Customers are used to 14 days.", "If you are considering a change, tell us 5 days before.", "Exports that were kept for 14 days are deleted.", "Last year we reached 99.9%.", "Measured in May 2027, an export took 9 seconds.", "In the past year we sold 500 tickets.", "For example, exports are kept for 30 days.", "Older versions are deleted after 30 days.", "The page says “Saved” after 5 seconds.",
                            "Until 2030 we keep the records.")},
                "ar": {"tells how it was": ("كانت مدة التجربة المجانية 14 يومًا حتى سبتمبر 2026، وقد زادت الآن أسبوعًا.", "حتى نهاية عام 2019 كانت القاعدة مختلفة: «تُحذف تسجيلات الكاميرات بعد 48 ساعة.»", "وكانت نتائج تحاليل الدم المعتادة تستغرق آنذاك خمسة أيام عمل.", "كانت أجرة الاستشارة 18 دينارًا.", "كان الإيداع 10 دنانير قبل عام 2024.", "حتى عام 2024 كانت تذكرة اليوم تكلف 3 دنانير.", "وكان في السابق سوقًا للتمر."),
                       "an example": ("مثال: وصلت حافلة لينا متأخرة 75 دقيقة، فاستردت نصف الثمن.", "نموذج – الموافقة رقم 0000 سارية حتى 14 مايو.", "مثلًا: يحجز عضو الملعب 90 دقيقة.", "مثال 2: يدفع العضو 6 دنانير."), "a plan": ("يناقش المجلس فرض رسم قدره 3 دنانير.", "ونحن ندرس إبقاء العيادة مفتوحة حتى الساعة ١٧:٠٠.", "نخطط لفتح فرع خلال 6 أشهر."),
                       "quotes others": ("لا تزال منشورات قديمة من عام 2020 تقول: «تسدد الشركات فواتيرنا خلال 14 يومًا.»", "يقول المنشور القديم: «المناشف مجانية».", "كتيب قديم يقول: «المناشف مجانية»."),
                       "": ("إذا كانت الرسوم 5 دنانير فادفعها نقدًا.", "بعد انتهاء التجربة نحفظ البيانات 60 يومًا.", "كان السعر 20 دولارًا وأصبح الآن 24 دولارًا.", "كان السعر 20 دولارًا وهو اليوم 24 دولارًا.", "ندرس كل طلب خلال 5 أيام.", "ندرس التقرير خلال يومين.", "يناقش المدير التقارير خلال 3 أيام.", "تُحذف الأمثلة بعد 30 يومًا.")}}.items():
            for why, texts in table.items():
                for text in texts:
                    with self.subTest(text):
                        item = analyse(text, tag)
                        self.assertEqual((item.why if item.why in ("tells how it was", "an example", "a plan", "quotes others") else "", item.disposition in ("checkable", "procedure")), (why, not why))

    def test_an_example_goes_on_to_the_end_of_its_paragraph(self):
        found = {s.text: s.disposition for s in page("Example: Mrs. Aziz has an invoice of 120 dinars. She pays 40 dinars each month.\n\nInvoices are due within 30 days.\n").statements}
        self.assertEqual([*found.values()], ["example", "example", "checkable"])

    def test_an_end_without_a_year_leaves_a_doubt(self):
        doubt = lambda text, tag="en": [f.ambiguous for f in facts(text, tag) if f.kind == "number"]  # noqa: E731
        self.assertEqual(doubt("Until the end of September, Start costs $7 and Team $20 a month."), [True, True])
        self.assertEqual((doubt("The price is $7 until the end of May."), doubt("حتى نهاية سبتمبر تبلغ التكلفة 7 دولارات.", "ar")), ([True], [True]))
        for text in ("Until 30 September 2026, Start costs $7.", "Until the end of September 2026, Start costs $7.", "Start costs $7 in September.", "Wait until 5 pm for 3 days."):
            self.assertEqual({*doubt(text)}, {False}, text)

    def test_what_costs_nothing_is_no_denial(self):
        for text, tag, polarity in (("Each passenger can bring 2 suitcases at no cost.", "en", "positive"), ("We charge nothing for children.", "en", "positive"), ("It is included without charge.", "en", "positive"), ("There is no charge for returns.", "en", "positive"),
                                    ("لا تدفعون شيئًا عن أول ساعتين.", "ar", "positive"), ("التوصيل بدون رسوم.", "ar", "positive"), ("Parking is not free of charge.", "en", "negative"), ("Travel at no cost is not possible.", "en", "negative"),
                                    ("Delivery is not possible without an address.", "en", "negative"), ("لا يسافر أحد مجانًا.", "ar", "negative")):
            with self.subTest(text):
                item = analyse(text, tag)
                self.assertEqual((item.polarity, any("charge" in x or "رسوم" in x for x in item.conditions)), (polarity, False))
        self.assertEqual(analyse("السبت من التاسعة صباحًا إلى الثانية بعد الظهر.", "ar").conditions, ())
        self.assertEqual([gravity(x, "en") for x in ("It comes at no cost.", "Approval no. 0000 is valid.", "It is not free.")], ["Medium", "Medium", "High"])

    def test_an_exception_ends_before_the_verb(self):
        self.assertEqual(analyse("Everyone except students pays the full fee.", "en").exceptions, ("except students",))
        self.assertEqual(analyse("Everyone except trial users can export.", "en").exceptions, ("except trial users",))
        self.assertEqual(analyse("Exports are free except support plans.", "en").exceptions, ("except support plans",))
        self.assertEqual([analyse(x, "ar").conditions for x in ("السفر دون تذكرة سارية يكلف 60 دينارًا.", "من دون حجز لا يمكن الدخول.", "ضعوا علامة إذا كنت لا تستطيع البيع الآن.")], [("دون تذكرة سارية",), ("دون حجز",), ("إذا كنت لا",)])
        self.assertEqual(analyse("Whoever travels without a valid ticket pays 60 dinars.", "en").conditions, ("without a valid ticket",))
        self.assertEqual([analyse(x, "en").conditions for x in ("Whoever smokes where it is forbidden pays 25 dinars.", "If you smoke where it is forbidden, you pay 40 dinars.")], [("where it is forbidden",), ("If you smoke", "where it is forbidden")])
        for text in ("Tell us if you take medicines that thin the blood.", "2.4 If a patient is more than 15 minutes late, somebody else is called."):
            self.assertRegex(analyse(text, "en").conditions[0], "blood|late", text)

    def test_opposite_sentences_differ(self):
        for tag, positive, negative in (("en", "Owners can delete exports.", "Owners cannot delete exports."),
                                        ("ar", "يمكن للمالكين حذف الملفات.", "لا يمكن للمالكين حذف الملفات.")):
            left, right = analyse(positive, tag), analyse(negative, tag)
            self.assertEqual((left.polarity, right.polarity, right.modality), ("positive", "negative", "must_not"), tag)

    def test_language_without_a_pack_is_left_to_a_person(self):
        item = analyse("Exporte enthalten höchstens 5000 Zeilen.", "de")
        self.assertEqual((item.disposition, item.why), ("unclassified", "there is no language pack for de"))
        self.addCleanup(language.cache_clear)
        from kazproof.extract import languages
        self.addCleanup(languages._PACKS.pop, "de", None)
        register(Language("de", verbs=frozenset({"enthalten"}), units={"zeilen": "row"}, comparators=(("hochstens", "le"),)))
        item = analyse("Exporte enthalten höchstens 5000 Zeilen.", "de")
        self.assertEqual((item.disposition, [fact(f) for f in item.facts]), ("checkable", ["le 5000 row"]))


def told(text: str, tag: str = "en", kind: str = "text/markdown") -> list[Claim]:
    """The claims of a page, as they are stored."""
    return [x.claim for x in read_page(read(text.encode("utf-8"), kind, "a.md"), tag, Glossary(()), "sample").items]


class PageTests(unittest.TestCase):
    def test_a_setting_cannot_hold_that_something_is_free(self):
        found = [x.predicate and (x.predicate.value, x.predicate.unit) for x in told("Orders above $50 ship for free.\n\nParking is free.\n\nDogs travel at half price.\n\nA ticket costs 5 dinars.\n")]
        self.assertEqual(found, [(50, "USD"), None, None, (5, "dinar")])

    def state(self, text: str, tag: str = "en") -> tuple[str, str]:
        info = page_info(read(text.encode("utf-8"), "text/markdown", "a.md"), tag)
        return info.state, info.told

    def test_a_document_that_says_what_it_is(self):
        """Prices of a draft and of a replaced list were compared like valid ones, because only front matter was read."""
        for tag, state, lines in (
                ("en", "archived", ("**No longer valid. Replaced on 1 October 2026 by the current price list.**", "- Status: withdrawn", "Withdrawn.", "Archive. This page was published on 9 January 2012 and is kept as it was. It does not say what applies today.", "A few pages from our album. Everything here is history.",
                                    "This page was replaced by the rules of 2026.", "**Kept for the archive only.**", "This document is no longer in force.", "This page has expired.", "These rules no longer apply.", "Note: this page is outdated.", "These opening hours were valid until 2025.", "Status: replaced since 1 May 2026")),
                ("en", "draft", ("Status: draft for the meeting in January. Not decided, not for customers.", "- Status: draft", "Draft, not decided.", "**Draft**", "This is a draft.", "This page is only a proposal for the meeting.", "Draft of 3 May 2026", "Proposal, not yet approved.", "Preliminary version.", "- Nobody has approved this page")),
                ("en", "current", ("An old card is no longer valid.", "Drafts are deleted after 30 days.", "This page replaces the price list of 2025.", "Status: approved", "Valid from 1 October 2026. This list replaces the price list of 2025.", "Here you see how a draft is saved.", "Draft emails are kept.", "Withdrawn money is shown.", "- **Draft**: The order was not sent yet.",
                                   "Replaced parts are kept for 30 days.", "Archive", "If this page is no longer valid, tell us.", "A withdrawn page is not deleted.", "Is this page a draft?", "Nobody has approved the order yet.", "This page is not a draft.",
                                   "Not approved requests are returned.", "This document does not say what applies to dogs.", "This page no longer applies to dogs.", "Example: this page is outdated.", "Draft beer costs 3 dinars.", "Expired tickets are not accepted.", "Everything here is made by hand.")),
                ("ar", "archived", ("**لم تعد سارية. حلت محلها قائمة الأسعار الحالية في 1 أكتوبر 2026.**", "- الحالة: ملغاة", "أرشيف. نُشرت هذه الصفحة في 9 يناير 2012، وهي لا تذكر ما يسري اليوم.", "صفحات من ألبومنا. كل ما هنا من الماضي، أما المعمول به اليوم فتجدونه في الصفحات الأخرى.", "هذه الوثيقة لم تعد صالحة.", "هذه القائمة قديمة ولم تعد صالحة.", "انتهت صلاحية هذه الصفحة.", "لا تسري هذه القواعد بعد الآن.", "ملاحظة: هذه الصفحة ملغاة.", "محفوظة للأرشيف فقط.")),
                ("ar", "draft", ("- الحالة: مسودة", "مسودة، لم يُبت فيها.", "هذه الصفحة مسودة.")),
                ("ar", "current", ("البطاقة القديمة لم تعد صالحة.", "تُحذف المسودات بعد 30 يومًا.", "تحل هذه الصفحة محل قائمة أسعار 2025.", "لا تسري هذه القواعد على الأطفال.", "انتهت صلاحية بطاقتك؟", "تُحفظ المسودة كل 5 دقائق.", "الحالة: معتمدة"))):
            for line in lines:
                with self.subTest(line):
                    found, told = self.state(f"# Prices\n\n{line}\n\n## Plans\n\nStart costs $7.\n", tag)
                    self.assertEqual((found, bool(told)), (state, state != "current"))
                    self.assertTrue(told in line.replace("*", ""), told)
        self.assertEqual(self.state("# Price list 2027 (draft)\n\nStart costs $7.\n")[0], "draft")
        self.assertEqual(self.state("# Draft: Refunds from 2027\n\nStart costs $7.\n")[0], "draft")
        self.assertEqual([self.state(f"# {title}\n\nStart costs $7.\n")[0] for title in ("Rules 2028 – draft", "Withdrawn: what it means for a request", "Expired - what now?", "Drafts", "Archive: rules of 2019")], ["draft", "current", "current", "current", "archived"])
        self.assertEqual(self.state("# How to save a draft\n\nPress Save.\n")[0], "current")
        self.assertEqual(self.state("# Prices\n\nStart costs $7.\n\n## Notes\n\nNo longer valid.\n")[0], "current")  # Behind the second heading it speaks of its part.
        self.assertEqual(self.state("---\nstatus: withdrawn\n---\n\n# Prices\n"), ("archived", "status: withdrawn"))

    def test_from_one_day_to_another(self):
        for text, tag in (("In force from 1 January 2021 to 31 December 2025", "en"), ("Valid from 1 January 2021 until 31 December 2025.", "en"), ("سارية من 1 يناير 2021 إلى 31 ديسمبر 2025", "ar"), ("تسري من 1 يناير 2021 حتى 31 ديسمبر 2025.", "ar"),
                          ("These rules apply from 1 January 2021 until 31 December 2025.", "en"), ("تسري هذه القواعد من 1 يناير 2021 إلى 31 ديسمبر 2025.", "ar")):
            with self.subTest(text):
                scope = page_info(read(f"# Rules\n\n- {text}\n\nA fee is due.\n".encode(), "text/markdown", "a.md"), tag).scope
                self.assertEqual((scope.effective_from, scope.effective_to), ("2021-01-01T00:00:00Z", "2026-01-01T00:00:00Z"))
        scope = page_info(read(b"# Rules\n\nThe offer ran from 1 January 2021 to 31 December 2025.\n", "text/markdown", "a.md"), "en").scope
        self.assertEqual((scope.effective_from, scope.effective_to), (None, None))

    def test_every_block_has_a_disposition(self):
        for name, tag in (("export.md", "en"), ("export.html", "en"), ("limits.ar.md", "ar"), ("broken.md", "en"), ("notes.txt", "en")):
            found, document = reading(name, tag)
            spans = [(s.start, s.end) for s in found.statements] + [(x.start, x.end) for x in found.regions]
            for block in (*document.blocks, *document.problems):
                self.assertTrue(any(a < block.end and block.start < b or (a, b) == (block.start, block.end) for a, b in spans), (name, block))
            self.assertTrue(all(s.why for s in found.statements), name)
            self.assertFalse([x for x in found.regions if x.form == "text"], name)
            self.assertTrue([s for s in found.statements if s.disposition == "checkable"], name)

    def test_places_are_exact(self):
        for name, tag in (("export.md", "en"), ("export.html", "en"), ("limits.ar.md", "ar"), ("notes.txt", "en")):
            found, document = reading(name, tag)
            source = document.text.text
            for item in (x for s in found.statements for x in (s, *s.parts)):
                blocks = [b for b in document.blocks if b.start <= item.start and item.end <= b.end and b.status == "parsed"]
                self.assertIn(item.text, [squash(b.shown(item.start, item.end)) for b in blocks] + [squash(source[item.start:item.end])], (name, item.text))

    def test_table_cell_keeps_its_labels(self):
        found = page("# Plans\n\nTable: Limits\n\n| Plan | Rows | Price |\n|---|---|---|\n| Basic | 100 | $10 |\n| Pro | 5,000 | $25 |\n")
        cells = {s.text: s.context for s in found.statements if s.form == "cell"}
        self.assertEqual(cells["5,000"][-2:], ("Pro", "Rows"))
        self.assertEqual(cells["$10"][-2:], ("Basic", "Price"))
        self.assertEqual({x.detail for x in found.regions if x.form == "cell"}, {"labels a table"})

    def test_list_items_keep_introduction_and_order(self):
        found = page("# Delete\n\nOwners can delete:\n\n- projects\n- exports\n\nTo delete a project:\n\n1. Open Settings.\n2. Select Delete.\n")
        items = [s for s in found.statements if s.form == "list_item"]
        self.assertEqual([(s.text, s.context[-1], s.disposition) for s in items[:2]],
                         [("projects", "Owners can delete:", "checkable"), ("exports", "Owners can delete:", "checkable")])
        self.assertEqual([(s.order, s.disposition) for s in items[2:]], [(1, "procedure"), (2, "procedure")])
        self.assertEqual(len({s.group for s in items}), 2)

    def test_answer_keeps_its_question(self):
        found = page("## Can I export deleted records?\n\nNo. They are gone after 30 days.\n")
        answer = next(s for s in found.statements if s.text == "No.")
        self.assertIn("Can I export deleted records?", answer.context)

    def test_examples_and_hidden_text_are_no_statements(self):
        found = page("Run it.\n\n```\nexport --days 90\n```\n\n<!-- Exports keep 14 days. -->\n")
        self.assertEqual([(s.text, s.form, s.disposition) for s in found.statements if "90" in s.text or "14" in s.text], [("export --days 90", "command", "example")])
        self.assertEqual({x.disposition for x in found.regions}, {"excluded"})

    def test_only_commands_of_a_sample_are_kept(self):
        """A sample can show output, code or a dialog. Its commands are examples and never count as a statement that needs evidence."""
        found = page("# Export\n\n```console\n$ export --days 90 \\\n    --json\nwrote 90 rows\n$ KEY=a export | wc -l\n```\n\n```python\nexport(days=90)\n```\n\n```\n{\n  \"days\": 90\n}\n```\n")
        self.assertEqual([(s.text, s.order, s.context) for s in found.statements], [("export --days 90 --json", 1, ("Export",)), ("export", 2, ("Export",)), ("wc -l", 3, ("Export",))])
        self.assertEqual({s.disposition for s in found.statements}, {"example"})
        self.assertEqual([x.disposition for x in found.regions if x.form == "code"], ["example", "example"])

    def test_navigation_is_not_checked(self):
        found = page("<nav><p>Exports keep 30 days</p></nav><main><p>Exports keep 30 days.</p></main>", ".html")
        self.assertEqual([s.disposition for s in found.statements], ["narrative", "checkable"])


if __name__ == "__main__":
    unittest.main()
