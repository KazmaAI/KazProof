"""Agreement in Arabic: counted nouns with their number, and words with the gender of a name. Only certain cases are reported."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
import re

from . import Slip, folded, key

# Gender, singular, the singular behind 11 to 99 if it is written differently, and the plurals.
_NOUNS = """
m يوم يوما أيام
m أسبوع أسبوعا أسابيع
m شهر شهرا أشهر شهور
f سنة - سنوات سنين
m عام عاما أعوام
f ساعة - ساعات
f دقيقة - دقائق
f ثانية - ثوان ثواني
m ملف ملفا ملفات
m مجلد مجلدا مجلدات
m مستخدم مستخدما مستخدمين مستخدمون
m مشروع مشروعا مشاريع
f صفحة - صفحات
m صف صفا صفوف
m عمود عمودا أعمدة
m عضو عضوا أعضاء
f مرة - مرات
f نسخة - نسخ
m حرف حرفا أحرف حروف
m دولار دولارا دولارات
m ريال ريالا ريالات
m درهم درهما دراهم
m طلب طلبا طلبات
f رسالة - رسائل
m مقعد مقعدا مقاعد
m ضيف ضيفا ضيوف
m جهاز جهازا أجهزة
m سجل سجلا سجلات
f محاولة - محاولات
m عنصر عنصرا عناصر
f خطوة - خطوات
f لغة - لغات
f صورة - صور
m تقرير تقريرا تقارير
m فريق فريقا فرق
m رابط رابطا روابط
f فاتورة - فواتير
m عميل عميلا عملاء
m موظف موظفا موظفين موظفون
m حساب حسابا حسابات
m نوع نوعا أنواع
f كلمة - كلمات
m خيار خيارا خيارات
m خطأ - أخطاء
m خادم خادما خوادم
f مجموعة - مجموعات
m تعليق تعليقا تعليقات
m إشعار إشعارا إشعارات
f نتيجة - نتائج
m تطبيق تطبيقا تطبيقات
f دولة - دول
m متر مترا أمتار
"""
_ROWS = [line.split() for line in _NOUNS.strip().splitlines()]
_GENDER = {key(x): row[0] for row in _ROWS for x in row[1:] if x != "-"}
_SINGLE = {key(x): [key(y) for y in row[3:]] for row in _ROWS for x in row[1:3] if x != "-"}
_ACCUSATIVE = {key(row[2]): key(row[1]) for row in _ROWS if row[2] != "-"}
_PLURAL = {key(x): key(row[2] if row[2] != "-" else row[1]) for row in _ROWS for x in row[3:]}
_FIRST = {key(x): key(row[1]) for row in _ROWS for x in row[3:]}
# Numerals from three to ten take the gender that the noun does not have.
_NUMERALS = {"ثلاثة": "ثلاث", "أربعة": "أربع", "خمسة": "خمس", "ستة": "ست", "سبعة": "سبع", "ثمانية": "ثماني", "تسعة": "تسع", "عشرة": "عشر"}
_WITH_M, _WITH_F = {key(a): key(b) for a, b in _NUMERALS.items()}, {key(b): key(a) for a, b in _NUMERALS.items()} | {"ثمان": "ثمانية"}
_WEEKDAYS = frozenset(key(x) for x in "الأحد الاثنين الإثنين الثلاثاء الأربعاء الخميس الجمعة السبت".split())
_NUMBERED = r"(?:^|\s)[وفبلك]?(?:ال)?(?:ساعة|اصدار|خطوة|صفحة|رقم|مادة|بند|فقرة|قسم|جدول|شكل|مرحلة|مستوي|فصل|طابق|منفذ|يوم|شهر|سنة|عام|باب|ملحق)$|[a-z]$"
_COUNT = re.compile(r"(?<![\w.,:/٫٬-])(\d+)\s+(?:ال)?(\w+)")
_WRITTEN = re.compile(rf"(?<!\w)[وفبلك]?({'|'.join(sorted(map(re.escape, [*_WITH_M, *_WITH_F]), key=len, reverse=True))})\s+(\w+)")

_BEFORE_TEN = rf"(?<!\w)\w{{0,2}}?(?:{'|'.join(map(re.escape, [*_WITH_M, *_WITH_F]))}|احد|احدي|اثنا|اثني|اثنتا|اثنتي|ثماني)\s+$"  # `Twelve` and its like have two words.
_START = r"(?:^|(?<=[.!?؟:؛،\n]))\s*(?:(?:ان|بان|لان|لكن|كما|حيث|و)\s+)?[وف]?"
_VERBS = """يدعم يشفر يعمل يحفظ يحذف يصدر يرسل يستقبل يعرض يخزن يقرأ يكتب يحتوي يتضمن يشمل يوفر يتيح يسمح يمنع يحمي يخطط ينشئ يفتح يغلق يبدأ يتوقف يستخدم يحتاج يتطلب يقبل يرفض
    يساعد يدير يراقب يحلل يقارن ينسخ يستعيد يتصل يزامن يحدث يولد يترجم يبحث يعيد يحتفظ يستورد يفحص يتحقق يعالج ينفذ يشغل يقدم يجمع يحول يرتب يعد يقوم يتعلم يفهم يجيب يرد
    يستطيع يضيف يزيل يظهر يخبر ينبه يستغرق يسجل يقيس يحسب يكتشف يصل يتعامل يتوفر يتكون يهدف يتجاهل يعتمد يضم يصبح يبقى يأتي يعتبر""".split()
_MASCULINE = "|".join(key(v) for v in _VERBS)
_FEMININE = "|".join("ت" + key(v)[1:] for v in _VERBS)
_ADJECTIVES = "|".join(key(v) for v in """مجاني متاح متوفر مفتوح مغلق آمن سريع جديد قديم مشفر محمي مناسب متوافق قادر جاهز مدعوم مخصص قابل مصمم موثوق خفيف بسيط سهل قوي مرن مستقل متكامل محدود
    مفعل معطل نشط مثبت متصل مبني مكتوب معتمد مزود ذكي""".split())
_DESCRIBED = re.compile(rf"(?:{_START}|(?<!\w)(?:في|من|الي|علي|عن|هذه|هذا|تلك|ذلك|عبر|مع)\s+)ال(\w+)\s+ال((?:{_ADJECTIVES})ة?)(?!\w)")
_NATURAL = frozenset(key(x) for x in "خليفة طلبة قادة سادة أساتذة علامة داعية عباقرة إخوة أخوة أجهزة أنظمة أدوية أسئلة أمثلة أفئدة أعمدة أبنية".split())  # men, or plurals
_POINTS = re.compile(r"(?<!\w)([وفبلك]?)(هذا|هذه)\s+(ال(\w+))")
_OWN = frozenset(key(x) for x in "وجه وفقه وتوجيه وانتباه ومياه وشبيه وهذه وله وبه وفيه ومنه وعنه وعليه وإليه وإليها ولها وبها وفيها ومنها وعنها وعليها وكله وكلها ونفسه ونفسها ومعه ومعها وأنه وأنها ولأنه ولأنها ولكنه ولكنها".split())


def _counted(plain: str) -> Iterator[Slip]:
    for found in _COUNT.finditer(plain):
        digits, noun = found[1], found[2]
        size, rest = int(digits), int(digits) % 100
        after = plain[found.end():].split()
        if noun not in _GENDER or re.search(_NUMBERED, plain[:found.start()].rstrip()) or noun in ("يوم", "يوما") and after and after[0] in _WEEKDAYS:
            continue
        wanted = ""
        if 3 <= rest <= 10 and noun in _SINGLE and noun not in _PLURAL:
            wanted = _SINGLE[noun][0]
        elif 11 <= rest <= 99 and noun in _PLURAL and noun not in _SINGLE:
            wanted = _PLURAL[noun]
        elif rest == 0 and size and (noun in _PLURAL and noun not in _SINGLE or noun in _ACCUSATIVE):
            wanted = _FIRST.get(noun) or _ACCUSATIVE[noun]
        if wanted:
            yield found.start(), found.end(), f"{digits} {_written(wanted)}"
    for found in _WRITTEN.finditer(plain):
        numeral, noun = found[1], found[2]
        gender = _GENDER.get(noun)
        if gender is None or re.match(r"\s+عشر", plain[found.end(1):]) or re.search(_BEFORE_TEN, plain[:found.start()]):
            continue
        right = _WITH_F.get(numeral, numeral) if gender == "m" else _WITH_M.get(numeral, numeral)
        plural = noun if noun in _PLURAL else _SINGLE[noun][0]
        if (right, plural) != (numeral, noun):
            yield found.start(1), found.end(), f"{_written(right)} {_written(plural)}"


_SPELLED = {key(x): x for row in _ROWS for x in row[1:] if x != "-"} | {key(x): x for pair in _NUMERALS.items() for x in pair}


def _written(word: str) -> str:
    """The usual spelling of a folded word."""
    return _SPELLED.get(word, word)


def _pointed(plain: str) -> Iterator[Slip]:
    """`This` with a noun of the other gender."""
    for found in _POINTS.finditer(plain):
        noun = found[4]
        if found[2] == "هذا" and (noun.endswith("ة") and noun not in _NATURAL and _GENDER.get(noun) != "m"):
            yield found.start(2), found.end(), f"هذه {found[3]}"
        elif found[2] == "هذه" and noun in _SINGLE and _GENDER[noun] == "m":
            yield found.start(2), found.end(), f"هذا {found[3]}"


def _described(plain: str) -> Iterator[Slip]:
    """`The new page` with an adjective of the other gender. After another noun the adjective could belong to that one."""
    for found in _DESCRIBED.finditer(plain):
        gender, word = _GENDER.get(found[1]), found[2]
        if found[1] in _SINGLE and gender == ("m" if word.endswith("ة") else "f"):
            yield found.start(1) - 2, found.end(), f"ال{_written(found[1])} ال{word[:-1] if gender == 'm' else word + 'ة'}"


def _named(plain: str, name: str, feminine: bool) -> Iterator[Slip]:
    """Words directly beside a name that show the other gender."""
    word = rf"(?<!\w){re.escape(key(name))}(?!\w)"
    verbs, other = (_MASCULINE, "ت") if feminine else (_FEMININE, "ي")
    wrong = (("هذا|ذلك", "الذي", "هو") if feminine else ("هذه|تلك", "التي", "هي"))
    right = {"هذا": "هذه", "ذلك": "تلك", "الذي": "التي", "هو": "هي"}
    right |= {b: a for a, b in right.items()}
    for pattern in (rf"{_START}(?P<bad>{verbs})\s+{word}", rf"{_START}{word}\s+(?P<bad>{verbs})(?!\w)"):
        for found in re.finditer(pattern, plain):
            yield min(found.start("bad"), found.end() - 1), found.end(), other + found["bad"][1:]
    for found in re.finditer(rf"(?<!\w)(?P<bad>{wrong[0]})\s+{word}", plain):
        yield found.start("bad"), found.end(), right[found["bad"]]
    for found in re.finditer(rf"{word}\s+(?P<bad>{wrong[1]}|{wrong[2]})(?!\w)", plain):
        yield found.start(), found.end(), right[found["bad"]]
    ending = r"(?P<bad>" + (rf"(?:{_ADJECTIVES})" if feminine else rf"(?:{_ADJECTIVES})ة") + r")(?!\w)"
    for found in re.finditer(rf"{_START}{word}\s+{ending}", plain):
        yield found.start() + len(found[0]) - len(found[0].lstrip()), found.end(), found["bad"] + "ة" if feminine else found["bad"][:-1]
    for found in re.finditer(rf"{word}\s+(?P<bad>[وف]\w{{3,}}{'ه' if feminine else 'ها'})(?!\w)", plain):
        if found["bad"] not in _OWN:
            yield found.start(), found.end(), found["bad"] + "ا" if feminine else found["bad"][:-1]


def check(text: str, names: Iterable[tuple[str, str]] = ()) -> Iterator[Slip]:
    """Places in the text with the words that would agree. `names` come with their gender."""
    plain, places = folded("".join(str(int(c)) if c.isdigit() and c.isdecimal() else c for c in text))
    found = [*_counted(plain), *_pointed(plain), *_described(plain)]
    for name, gender in names:
        if gender in ("feminine", "masculine"):
            found += _named(plain, name, gender == "feminine")
    for start, end, right in sorted(set(found)):
        while start < end and plain[start].isspace():
            start += 1
        yield places[start], places[end - 1] + 1, right
