"""The words of the window. One idea has one word on every page and in the reports, and no text promises that documents are right.

To see what breaks the rules in another folder of texts: `python -B tests/test_window_words.py FOLDER…`
"""
from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from kazproof.app import comparing
from kazproof.interfaces.window import server
from kazproof.report.texts import SENTENCES, TEXTS, VALUES

FOLDER = server.WEB / "texts"
Pair = tuple[str, str]

MARKS = re.compile("[\u064b-\u0652\u0670\u200e\u200f\u2066-\u2069]")


def plain(arabic: str) -> str:
    """Without vowel signs and marks of direction."""
    return MARKS.sub("", arabic)


# An English text with this word needs an Arabic text with one of these forms. Vowel signs do not count.
WORDS = (
    ("document", r"documents?", "مستند", "مستند"),
    ("document that decides", r"documents? that decides?", "مستند مرجعي", "مرجعي|يحسم|تحسم"),
    ("source", r"sources?", "مصدر", "مصدر|مصادر"),
    ("statement", r"statements?", "عبارة", "عبار"),
    ("passage", r"passages?", "مقطع", "مقطع|مقاطع"),
    ("evidence", r"evidence", "دليل، أدلة", "دليل|أدل"),
    ("answers", r"answers(?! for)", "إجابة", "جاب|جيب"),
    ("check again", r"(?:first|last|new|next|every|each|this|incomplete) checks?|checks? (?:now|again|once more)|(?<!can be )checked", "فحص", "فحص|فحوص"),
    ("earlier audit", r"audits?", "تدقيق", "تدقيق"),
    ("finding", r"findings?", "ملاحظة", "ملاحظ"),
    ("problem", r"problems?", "مشكلة", "مشكل"),
    ("difference", r"differences?", "اختلاف", "ختلا?ف"),
    ("contradict", r"contradict\w*", "تخالف، تعارض", "خالف|تعارض|تناقض"),
    ("incomplete check", r"incomplete checks?|checks? (?:is|was) incomplete", "فحص غير مكتمل", "مكتمل|يكتمل"),
    ("severity", r"severity", "خطورة", "خطور"),
    ("decision", r"decisions?", "قرار", "قرار"),
    ("confirm", r"confirm(?:ed|s)?", "تأكيد، مؤكدة", "أكيد|أكد|ؤكد"),
    ("dismiss", r"dismiss\w*", "استبعاد", "ستبع"),
    ("withdraw", r"withdr[ae]w\w*|approvals? (?:was|is) taken back|take (?:the|this) approval back", "سحب", "سحب|سحوب"),
    ("reason", r"reasons?", "سبب", "سبب|أسباب"),
    ("cause", r"causes?", "سبب", "سبب|أسباب"),
    ("responsible", r"responsible", "الجهة المسؤولة", "مسؤول"),
    ("correction", r"corrections?|corrected", "تصحيح", "صحيح|صحح"),
    ("proposal", r"propos\w+", "اقتراح", "قتر"),
    ("approve a correction", r"approv\w+ (?:\w+ ){0,2}(?:corrections?|words|proposals?)", "الموافقة على التصحيح", "وافق"),
    ("approve a state", r"approv\w+ (?:\w+ ){0,2}states?", "اعتماد الحالة", "عتمد|عتما"),
    ("reject", r"reject\w*", "رفض", "رفض|رفوض"),
    ("verify", r"verif(?:y|ied|ies|ication)", "التحقق من", "حقق"),
    ("freeze", r"fr[eo]ez\w*|frozen|froze", "تجميد", "جمي?د"),
    ("exception", r"exceptions?", "استثناء", "ستثن"),
    ("go back to an earlier state", r"go back to an? (?:earlier|former)", "الرجوع إلى", "رجوع|رجع"),
    ("backup", r"backups?", "نسخة احتياطية", "احتياط|نسخ"),
    ("restore", r"restor\w+", "استعادة", "ستعاد|ستعيد|ستعد"),
    ("permission", r"permissions?", "إذن، أذونات", "إذن|أذون"),
    ("settings", r"settings", "إعدادات", "إعداد"),
    ("language", r"languages?", "لغة", "لغ"),
    ("translation", r"translations?", "ترجمة", "ترجم"),
    ("project", r"projects?", "مشروع", "مشروع|مشاريع"),
    ("folder", r"folders?", "مجلد", "مجلد"),
    ("report", r"reports?(?! (?:them|it|this))", "تقرير", "تقرير|تقارير"),
    ("summary", r"summary", "ملخص", "ملخص"),
    ("dashboard", r"dashboards?", "لوحة المتابعة", "لوح\\w* المتابعة"),
    ("overview", r"overview", "نظرة عامة", "نظرة عامة|النظرة العامة"),
    ("history", r"history", "سجل", "سجل"),
    ("scope", r"scopes?", "نطاق", "نطاق"),
    ("computer", r"computers?", "جهاز", "جهاز|أجهزة"),
    ("download", r"download\w*", "تنزيل", "نزي?ل"),
    ("install", r"install\w*", "تثبيت", "ثبي?ت"),
    ("delete", r"delet\w+", "حذف", "حذف|حذوف"),
    ("terminal", r"terminals?", "طرفية", "طرفي"),
    ("scanned page", r"scanned", "ممسوحة ضوئيًا", "ممسوح"),
)
# Words that another one replaces. The first column is searched as whole words.
AVOID = (
    (r"govern\w*", "document that decides"), (r"claims?|assertions?", "statement"), (r"baselines?|snapshots?", "state"), (r"workspaces?", "project"),
    (r"triag\w+", "confirm"), (r"promot(?:e|ed|ing|ion)", "approve"), (r"roll\w* ?back", "go back to an earlier state"), (r"verdicts?", "answer"),
    (r"defer\w*", "postpone"), (r"waiv\w+|snooz\w+", "accept for a time"), (r"glossar\w+", "words in several languages"), (r"root causes?", "cause"),
    (r"remed\w+", "correction"), (r"director(?:y|ies)", "folder"), (r"assignees?|actors?", "the name of the person"), (r"invalid", "say what is wrong"),
    (r"please|sorry|oops", "nothing"), (r"simply|just|easy|easily|obviously", "nothing"),
)
AVOID_ARABIC = (
    ("وثيقة|وثائق", "مستند"), ("القول|أقوال|ادعاء|ادعاءات", "عبارة"), ("حاسوب|حواسيب|كمبيوتر", "جهاز"), ("حاكم|حاكمة", "مرجعي"), ("جواب|أجوبة", "إجابة"),
    ("تنصيب", "تثبيت"), ("تباين|تباينات", "اختلاف"), ("مسرد", "المصطلحات بعدة لغات"), ("لقطة|لقطات", "حالة"), ("غير كامل|غير كاملة|غير منته", "غير مكتمل"),
    ("سيرفر|توكن|كاش|باكاب|أوكي|لينك", "كلمة عربية"), ("ببساطة|بكل سهولة|بسهولة|من فضلك|رجاء|عذرا|نأسف|آسف", "لا شيء"),
)
# Whoever reads one of these thinks that the documents are right. A sentence that denies it is fine.
SCOPE = r"(?!.*\b(?:checked|compared|read|known|these rules)\b)"
PROMISE = re.compile(
    r"\b(?:error|mistake|fault|problem)[- ]free\b|\bfree (?:of|from) (?:any |all )?(?:errors?|mistakes?|problems?|faults?|contradictions?)\b"
    r"|\bno (?:more |other |further |new )?(?:errors?|mistakes?|problems?|contradictions?)\b" + SCOPE + r"|\bnothing(?: is)? wrong\b" + SCOPE +
    r"|\b(?:everything|all|documents?|pages?|texts?|translations?)(?: (?!wh)\w+){0,2} (?:is|are) (?:now |all )?(?:right|correct|true|fine|good|perfect|ok|okay|in order|accurate|clean|reliable)\b"
    r"|\bguarante\w+|\bperfect\w*|\bflawless\w*|\b100 ?%|\ball (?:good|clear)\b|\bverified documents?\b", re.I)
DENIED = re.compile(r"\b(?:not|never|no proof|cannot|whether|if|unless|until|which)\b", re.I)
ARABIC_SCOPE = r"(?!.*(?:فيما|ما فحص|ما قورن|ما قرئ|هذه القواعد))"
ARABIC_PROMISE = re.compile(
    r"خالي?ا?ة? (?:تماما )?من (?:أي )?(?:ال)?(?:أخطاء|خطأ|مشكلات|مشاكل|عيوب|تناقض)|(?:بلا|بدون|دون) (?:أي )?(?:أخطاء|خطأ)"
    r"|لا (?:يوجد |توجد )?(?:أي )?(?:أخطاء|خطأ|مشكلات|مشاكل|تناقضات)" + ARABIC_SCOPE +
    r"|(?:كل شيء|كلها|جميعها|المستندات|مستنداتك|الصفحات|الترجمات) (?:\S+ )?(?:صحيحة?|سليمة?|مضبوطة?|جيدة?|تمام|على ما يرام)(?!\w)|مضمونة?(?!\w)|نضمن|يضمن|مثالية?(?!\w)")
ARABIC_DENIED = re.compile(r"(?<!\w)[وف]?(?:لا|ليس|ليست|لم|لن|هل|إن|إذا|ما لم)(?!\w)")
DEVELOPER = re.compile(
    r"\b(?:null|undefined|NaN|none type|API|URL|URI|HTTP|CLI|IDs?|UUID|SHA|hash|tokens?|payload|cache|server|localhost|boolean|regex|stack ?trace|debug|stdout|stderr|exit code|repository|repo|commits?"
    r"|selectors?|bindings?|artifacts?|receipts?|occurrences?|disposition|locale|parse[rd]?|timeout|backend|frontend|endpoint|callback|config|params?|args?|TODO|FIXME|XXX|TBD|lorem|ipsum|foo|asdf)\b")
SHAPES = re.compile(r"\b[a-z]+_[a-z_]+\b|\b[a-z]+[A-Z]\w*")
MARKUP = re.compile(r"</?[a-z][^>]*>|\$\{|\{\{|%[sd]\b|\{\}|\[object")
# Orders that builders put on buttons, and the noun that belongs there.
ORDERS = {
    "احفظ": "حفظ", "افتح": "فتح", "اختر": "اختيار", "أضف": "إضافة", "اعرض": "عرض", "أظهر": "عرض", "انسخ": "نسخ", "احذف": "حذف", "أزل": "إزالة", "ألغ": "إلغاء", "أغلق": "إغلاق", "أوقف": "إيقاف",
    "ابدأ": "بدء", "افحص": "فحص", "حاول": "إعادة المحاولة", "أعد": "إعادة", "اذهب": "الانتقال", "انتقل": "الانتقال", "ارجع": "الرجوع", "عد": "الرجوع", "اكتب": "كتابة", "اقرأ": "قراءة", "انظر": "عرض",
    "استخدم": "استخدام", "استبعد": "استبعاد", "اقبل": "قبول", "ارفض": "رفض", "وافق": "الموافقة", "أوافق": "الموافقة", "اعتمد": "اعتماد", "اسحب": "سحب", "جمّد": "تجميد", "قارن": "مقارنة", "حدّد": "تحديد",
    "أنشئ": "إنشاء", "أدخل": "إدخال", "أحضر": "استيراد", "استورد": "استيراد", "ثبّت": "تثبيت", "نزّل": "تنزيل", "حمّل": "تنزيل", "شغّل": "تشغيل", "جرّب": "تجربة", "استعد": "استعادة", "أعدّ": "إعداد", "تابع": "متابعة",
    "دع": "ترك", "ضع": "وضع", "اجعل": "جعل", "اسمح": "السماح", "اترك": "ترك", "خذ": "أخذ", "حوّل": "تحويل", "تحقق": "التحقق", "راجع": "مراجعة", "عدّل": "تعديل", "غيّر": "تغيير",
    "اقسم": "تقسيم", "ضمّ": "ضم", "اعترض": "الاعتراض", "تخلَّ": "التخلي", "أكّد": "تأكيد", "ابحث": "البحث", "صدّر": "تصدير", "اطبع": "طباعة", "سجّل": "تسجيل", "املأ": "ملء", "صحّح": "تصحيح", "أرسل": "إرسال", "قل": "تحديد",
}
UNMARKED = {order: noun for order, noun in ORDERS.items() if order == plain(order)}
# Letters that are easily left out or mixed up in Arabic, and English as the reports write it.
SPELLING = {
    "الى": "إلى", "او": "أو", "اي": "أي", "ان": "أن، إن", "اذا": "إذا", "انت": "أنت", "الان": "الآن", "لان": "لأن", "فى": "في", "علي": "على", "إلي": "إلى", "حتي": "حتى", "التى": "التي", "الذى": "الذي", "هذة": "هذه", "لاكن": "لكن",
    "شئ": "شيء", "شىء": "شيء", "اضافة": "إضافة", "الغاء": "إلغاء", "ايقاف": "إيقاف", "اغلاق": "إغلاق", "اعدادات": "إعدادات", "الاعدادات": "الإعدادات", "اعادة": "إعادة", "ازالة": "إزالة", "انشاء": "إنشاء", "انهاء": "إنهاء",
    "اظهار": "إظهار", "ادخال": "إدخال", "اجابة": "إجابة", "الاجابة": "الإجابة", "الادلة": "الأدلة", "اخطاء": "أخطاء", "الاخطاء": "الأخطاء", "ابدا": "أبدًا", "اولا": "أولًا", "مسئول": "مسؤول", "المسئولة": "المسؤولة", "إختيار": "اختيار",
    "إستعادة": "استعادة", "إستخدام": "استخدام", "إعتماد": "اعتماد", "إقتراح": "اقتراح", "الإختلاف": "الاختلاف", "الإعتماد": "الاعتماد",
}
BRITISH = r"colours?|behaviours?|centres?|catalogues?|licences?|\w+(?:ganis|gnis|alis|aris)(?:e|es|ed|ing)|analyse[ds]?|programmes?|grey|judgements?"
NUMBERS = "n|count|number|total|places|findings|statements|documents|files|open|unknown|events|days|minutes|hours|steps|left|size"
NAMES = {"kazproof", "winget", "pip", "bubblewrap", "app", "ar", "en", "fr"}  # lower case, and not a word of a language
SEVERAL = {"open", "approved", "approved by", "changed", "done", "finished", "ended", "evidence", "places"}  # one English text for two things, such as a button and a state
SENTENCE, TEXT, LABEL = 28, 75, 14  # words

BLANK = re.compile(r"\{\w+\}")
LITERAL = re.compile(r"\S*[\\/]\S*|(?<!\w)--?[a-z][\w-]*|(?<!\w)\.?[\w-]+\.[a-z]\w{1,5}\b|<[^>]*>|\*\*")
LETTER = "[\u0621-\u064a]"


def spoken(text: str) -> str:
    """Without blanks, paths, names of files and options."""
    return LITERAL.sub(" ", BLANK.sub(" ", text))


def sentences(text: str) -> list[str]:
    return [x for x in re.split(r"(?<=[.!?؟:])\s+", text) if x.strip()]


def words(key: str, english: str, arabic: str) -> Iterator[str]:
    """One idea has one word."""
    said, told = spoken(english), plain(arabic)
    for idea, wanted, example, forms in WORDS:
        if re.search(rf"\b(?:{wanted})\b", said, re.I) and not re.search(forms, told):
            yield f"“{idea}” is “{example}”"
    if "ملاحظ" in told and re.search(r"\b(?:notes?|hints?|comments?)\b", said, re.I) and not re.search(r"\bfindings?\b", said, re.I):
        yield "“ملاحظة” is a finding and nothing else"


def avoided(key: str, english: str, arabic: str) -> Iterator[str]:
    """Words that another one replaces."""
    for bad, good in AVOID:
        if found := re.search(rf"\b(?:{bad})\b", spoken(english), re.I):
            yield f"“{found[0]}”, write {good}"
    for bad, good in AVOID_ARABIC:
        if found := re.search(rf"(?<!\w)[وف]?(?:[بكل]?ال|لل|[بكل])?(?:{bad})(?:ه|ها|هم|ك|كم|ي|ا)?(?!\w)", plain(arabic)):
            yield f"“{found[0]}”, write {good}"
    if re.search(r"(?<!\w)[وف]?قم ب", plain(arabic)):
        yield "“قم بـ”, write the order itself"


def spelling(key: str, english: str, arabic: str) -> Iterator[str]:
    """Hamza, dots and the place of tanwin. English as in the reports."""
    for word in re.findall(rf"{LETTER}+", plain(arabic)):
        if good := SPELLING.get(word) or SPELLING.get(word[1:] if word[0] in "وف" else ""):
            yield f"“{word}”, write {good}"
    if hit := re.search(rf"{LETTER}*ا\u064b", arabic):
        yield f"“{hit[0]}”, the sign stands before the alif"
    if hit := re.search(rf"\b(?:{BRITISH})\b", english, re.I):
        yield f"“{hit[0]}”, write it as the reports do"


def promise(key: str, english: str, arabic: str) -> Iterator[str]:
    """Nothing says that documents are right."""
    for text, found, denied in ((english, PROMISE, DENIED), (plain(arabic), ARABIC_PROMISE, ARABIC_DENIED)):
        for sentence in sentences(text):
            if (hit := found.search(sentence)) and not denied.search(sentence.replace(hit[0], " ", 1)):
                yield f"“{hit[0]}” promises too much"


def signs(key: str, english: str, arabic: str) -> Iterator[str]:
    """Punctuation of each language."""
    for text, found, told in (
        (english, r"\"|(?<!\w)'|'(?!\w)", "straight quotes, write “…”"), (english, r"[،؛؟«»]", "a sign of Arabic"), (english, r"\s[–—-]\s", "a dash, write two sentences"),
        (english, r"n['’]t\b|\b(?:it|that|there|you|we|they|i|what|who)['’](?:s|re|ll|ve|d|m)\b", "a short form, write both words"),
        (arabic, r"[\"“”]", "write «…»"), (arabic, rf"(?:{LETTER}|[»\u064b-\u0652])\s*[,;?]|[,;?]\s*{LETTER}", "a sign of English, write ، ؛ ؟"), (arabic, r"[٠-٩۰-۹]", "write the digits 0 to 9"),
        (arabic, rf"ـ(?!\s?[A-Za-z0-9{{«\u200e]|[:…]?$)|{LETTER}{{2}}ـ", "a stretched word"), (arabic, r"(?<!\S)و\s", "“و” stands without a space"),
    ):
        if re.search(found, text, re.I):
            yield told
    for text in (english, arabic):
        if hit := re.search(r"!|\.\.\.|\S\s{2,}\S|^\s|\s$|\s[.,;:?،؛؟](?=\s|$)", text):
            yield f"“{hit[0]}” does not belong there"
        if text.count("«") != text.count("»") or text.count("“") != text.count("”") or text.count("(") != text.count(")"):
            yield "a quote or bracket is open"
    ends = {".": ".", "?": "؟", ":": ":", "…": "…"}
    if ends.get(english[-1:]) != (arabic[-1:] if arabic[-1:] in ends.values() else None):
        yield "one text ends with a sign and the other does not"


def translated(key: str, english: str, arabic: str) -> Iterator[str]:
    """Both are there, and each in its own language."""
    if not re.search(LETTER, arabic):
        yield "both texts are equal" if english == arabic else "no Arabic letter"
    if re.search(LETTER, english):
        yield "Arabic letters in the English text"
    apart = re.sub(rf"«(?:(?!{LETTER})[^»])*»|\((?:(?!{LETTER})[^)])*\)|\[\[.*?\]\]", " ", plain(arabic))  # words that somebody types or finds in another program
    for word in re.findall(r"(?<![\w.])[A-Za-z][A-Za-z]+", spoken(apart)):
        if word not in english or word.islower() and word not in NAMES:
            yield f"“{word}” is not translated"


def length(key: str, english: str, arabic: str) -> Iterator[str]:
    """Short enough to be read at once."""
    if longest := [len(s.split()) for s in sentences(english) if len(s.split()) > SENTENCE]:
        yield f"a sentence of {max(longest)} words"
    if len(english.split()) > TEXT:
        yield f"{len(english.split())} words"
    if english[-1:] not in ".?:" and "(" not in english and len(english.split()) > LABEL:
        yield f"{len(english.split())} words without a full stop"


def developer(key: str, english: str, arabic: str) -> Iterator[str]:
    """Nothing that only programmers read."""
    without = re.sub(r"\S*\.[a-z]\w{1,5}\b|--[\w-]+|\S*[\\/]\w\S*(?<!>)", " ", BLANK.sub(" ", english))
    for hit in sorted({m[0] for found, text in ((DEVELOPER, without), (SHAPES, without), (MARKUP, english)) for m in found.finditer(text)}):
        yield f"“{hit}” is a word of programmers"


def numbers(key: str, english: str, arabic: str) -> Iterator[str]:
    """A noun after a number changes its form, so the noun stands first."""
    if hit := re.search(rf"\{{(?:{NUMBERS})\}} (?!(?:more|of|to|s|at|was|is|are)\b)[a-z]+", english):
        yield f"“{hit[0]}”, write the noun first and a colon"
    if hit := re.search(rf"\{{(?:{NUMBERS})\}} (?!(?:من|أخرى|ث|إلى|على|في|\w*بايت|و\S*|ال\S+)(?:\W|$)){LETTER}\S+", plain(arabic)):
        yield f"“{hit[0]}”, write the noun first and a colon"


def orders(key: str, english: str, arabic: str) -> Iterator[str]:
    """What stands on a button is a noun in Arabic, and a question asks what the person wants."""
    first = arabic.split()[0].strip("«…:") if arabic.split() else ""
    if arabic[-1:] not in ".؟:" and ": {" not in arabic and not english.endswith(" by") and "\u064f" not in first:  # with that sign it says what was done
        alone = re.sub(r"(?:هما|هم|ها|ه)$", "", first)
        if noun := ORDERS.get(first) or ORDERS.get(alone) or UNMARKED.get(plain(first)) or UNMARKED.get(plain(alone)):
            yield f"“{first}” is an order, write “{noun}”"
    if english.endswith("?") and re.match(r"هل ت(?!ريد)", plain(arabic)) and not re.match(r"(?:is|are|do|does|did|has|have|can|was|were|should|may|will|which|what|who|where|when|how|until|why|in|with)\b", english, re.I):
        yield "a question before an action begins with “هل تريد”"


# Which names of the reports belong to which part of a key.
STATES = {"status": ("status", "correction", "cause"), "state": ("status", "correction", "cause"), "finding": ("status",), "severity": ("severity",), "owner": ("owner",), "since": ("since", "changed cause"),
          "verdict": ("verdict",), "answer": ("verdict",), "correction": ("correction",), "cause": ("cause", "changed cause"), "standing": ("kept standing", "standing")}
# Kinds of differences between documents. The reports do not name them one by one.
RELATIONS = {
    "conflict": ("Contradiction", "تعارض"), "outdated": ("Repeats an earlier wording", "تكرار صياغة سابقة"), "disagreement": ("Two documents disagree", "مستندان غير متفقين"), "stale": ("Date or figure is too old", "تاريخ أو رقم قديم"),
    "upcoming": ("Changes on a known day", "تغيير في يوم معروف"), "unclear": ("Not clear whether they fit", "توافق غير واضح"), "qualifier": ("Other condition or limit", "شرط أو حد آخر"), "basis": ("No measurement is named", "قياس غير مذكور"),
    "missing": ("Not on the page", "غير موجودة في الصفحة"), "extra": ("Additional step", "خطوة زائدة"), "order": ("Other order of the steps", "ترتيب آخر للخطوات"),
}
SAID: dict[str, set[str]] = {}
for group in sorted({x for groups in STATES.values() for x in groups}):
    for name, name_arabic in VALUES[group].values():
        SAID.setdefault(name.casefold(), set()).add(plain(name_arabic))


def alike(arabic: str) -> str:
    """Without the article and the endings that follow the noun before."""
    return " ".join(re.sub(r"^ال|(?:ة|ها|ه)$", "", w) for w in re.split(r"\W+", plain(arabic)) if w)


def states(key: str, english: str, arabic: str) -> Iterator[str]:
    """A state has the name that the reports give it."""
    *before, last = key.split(".")
    name = english.casefold().removesuffix(" yet")
    names = {VALUES[group][last][0].casefold() for group in STATES.get(before[-1] if before else "", ()) if last in VALUES[group]}
    if names and english[-1:] not in ".?:" and name not in names:
        yield f"the reports call it “{' or '.join(sorted(names))}”"
    if name in SAID and name not in SEVERAL and alike(arabic).removesuffix(" بعد") not in {alike(x) for x in SAID[name]}:
        yield f"the reports say “{' or '.join(sorted(SAID[name]))}”"
    if before and before[-1] == "relation" and last in RELATIONS and (english, arabic) != RELATIONS[last]:
        yield f"this difference is “{RELATIONS[last][0]}”, “{RELATIONS[last][1]}”"


RULES = (words, avoided, spelling, promise, signs, translated, length, developer, numbers, orders, states)
# Texts that break a rule for a reason. An entry that is not needed any more has to go.
EXCEPTIONS: dict[tuple[str, str], str] = {
    ("app.home", "orders"): "the area of the frame changes it",
    ("app.skip", "orders"): "the area of the frame changes it",
    ("app.again", "orders"): "the area of the frame changes it",
    ("correct.own.hint", "developer"): "it shows a sign of HTML, because the person sees such signs in the field",
}


def read(folder: Path) -> dict[str, Pair]:
    found: dict[str, Pair] = {}
    for path in sorted(folder.glob("*.en.json")):
        english = json.loads(path.read_text(encoding="utf-8"))
        arabic = json.loads(path.with_name(path.name.replace(".en.", ".ar.")).read_text(encoding="utf-8"))
        found |= {key: (text, arabic.get(key, "")) for key, text in english.items()}
    return found


def broken(texts: dict[str, Pair]) -> dict[tuple[str, str], list[str]]:
    """What breaks the rules, by key and rule."""
    found = {(key, rule.__name__): told for key, pair in texts.items() for rule in RULES if (told := list(rule(key, *pair)))}
    first: dict[str, tuple[str, str]] = {}
    for key, (english, arabic) in texts.items():
        said = english.casefold()
        former = first.setdefault(said, (key, arabic))
        if said not in SEVERAL and alike(former[1]) != alike(arabic) and not {plain(former[1]), plain(arabic)} <= SAID.get(said, set()):
            found[key, "same"] = [f"“{english}” is “{arabic}” here and “{former[1]}” at {former[0]}"]
    return found


def lines(found: dict[tuple[str, str], list[str]], texts: dict[str, Pair]) -> list[str]:
    return [f"{key} ({rule}): {'. '.join(told)}\n    {texts[key][0]}\n    {texts[key][1]}" for (key, rule), told in sorted(found.items())]


def bare(code: str) -> list[str]:
    """Words that a page shows without a text of its own, so nobody can translate them."""
    shown = r"\b(?:text|title|head|muted|button|primary|link|tag|say|field|summary|state|code)\((?:\"(?:ok|warn|error|off|busy)\", )?"
    named = r"(?:\"aria-label\"|\bplaceholder|\btitle|\balt|\btextContent)\s*[:=]\s*"
    inside = r"\bel\(\"\w+\", (?:\{[^{}]*\}, )?"
    return [m[1] for m in re.finditer(rf"(?:{shown}|{named}|{inside})[\"'`]([^\"'`]*(?:[A-Za-z]{{2,}} [A-Za-z]{{2,}}|[A-Z][a-z]{{2,}}(?=[\"'`])|{LETTER}{{2,}})[^\"'`]*)[\"'`]", code)]


# Each one breaks exactly this rule.
CONTROLS = {
    "words": [("This finding is new.", "هذه المشكلة جديدة."), ("The note is kept.", "تبقى الملاحظة محفوظة."), ("Approve the correction", "اعتماد التصحيح"), ("Approve this state", "الموافقة على هذه الحالة")],
    "avoided": [("The governing document", "المستند الحاكم"), ("Every claim counts.", "كل عبارة مهمة."), ("Choose a directory.", "اختر مجلدًا."), ("Please choose a folder.", "اختر مجلدًا."), ("It is easy.", "الأمر واضح."),
                ("Triage", "تأكيد"), ("The next machine", "الحاسوب التالي"), ("Every statement", "كل عبارة وكل الأقوال"), ("Choose a folder.", "قم باختيار مجلد."), ("Two documents", "وثيقتان: وثيقة ومستند")],
    "spelling": [("Go to the folder.", "انتقل الى المجلد."), ("Nothing was changed.", "لم يتغير شئ."), ("For example this one.", "مثلاً هذا."), ("The colour of the page", "لون الصفحة"), ("And if it is empty.", "واذا كان فارغًا.")],
    "promise": [("Your documents are correct.", "قُرئت مستنداتك."), ("Everything is right.", "انتهى العمل."), ("The page is free of errors.", "قُرئت الصفحة."), ("No problems were found.", "لم تظهر أي مشكلة."), ("All good", "انتهى"),
                ("The result is 100% sure.", "هذه هي النتيجة."), ("All was read.", "كل شيء صحيح."), ("The pages were read.", "الصفحات خالية من الأخطاء."), ("The end.", "لا توجد أخطاء."), ("All documents were read.", "مستنداتك سليمة."),
                ("This is the result.", "النتيجة مضمونة."), ("Nothing is wrong.", "انتهى العمل.")],
    "signs": [("Choose, then go on.", "اختر, ثم تابع."), ("Which one?", "أيها?"), ("Choose “Open”.", "اختر \"فتح\"."), ("Choose \"Open\".", "اختر «فتح»."), ("Done!", "انتهى!"), ("It doesn’t end.", "لا ينتهي."), ("Read it – then go on.", "اقرأه ثم تابع."),
              ("Stop", "إيقـــاف"), ("Pages: 12", "الصفحات: ١٢"), ("It is kept.", "يبقى محفوظًا"), ("Which one?", "أيها."), ("It is  kept.", "يبقى محفوظًا."), ("It is kept .", "يبقى محفوظًا."), ("Wait...", "انتظر…"), ("It (KazProof is kept.", "يبقى محفوظًا."),
              ("You and KazProof", "أنت و KazProof")],
    "translated": [("KazProof", "KazProof"), ("Open", "Open"), ("Page 1", "1"), ("Choose a page.", "اختر page."), ("Choose one.", "اختر برنامج Docker."), ("فتح", "فتحه")],
    "length": [(" ".join(["word"] * 30) + ".", "جملة."), ("One two three four five. " * 16 + "End.", "جملة."), (" ".join(["word"] * 15), "عنوان")],
    "developer": [("The token is missing.", "الرمز غير موجود."), ("Set max_size.", "حدّد الحجم."), ("Set maxSize.", "حدّد الحجم."), ("A <b>big</b> sign", "علامة كبيرة"), ("TODO", "لاحقًا"), ("Your ID", "رقمك"), ("It is undefined.", "هو غير معروف."), ("Use ${name}.", "استخدم الاسم.")],
    "numbers": [("{count} pages", "الصفحات: {count}"), ("Pages: {count}", "{count} صفحات")],
    "orders": [("Save", "احفظ"), ("Try again", "حاول مرة أخرى"), ("Change it", "غيّره"), ("Choose a folder…", "اختر مجلدًا…"), ("Close the page?", "هل تغلق الصفحة؟")],
    "states": [("Important", "مهمة"), ("High", "كبيرة")],  # of x.severity.High
}
GOOD = [
    ("No finding is open in what was checked.", "لا توجد ملاحظات مفتوحة فيما فُحص."), ("This does not mean that your documents are right.", "لا يعني هذا أن مستنداتك صحيحة."), ("KazProof never calls a document free of errors.", "لا يصف KazProof أي مستند أبدًا بأنه خالٍ من الأخطاء."),
    ("No mistakes were found in what was compared.", "لا توجد أخطاء فيما قورن."), ("Findings: {count}", "الملاحظات: {count}"), ("Show {count} more", "عرض {count} أخرى"), ("{number} of {total}", "{number} من {total}"), ("Delete this backup?", "هل تريد حذف هذه النسخة الاحتياطية؟"),
    ("Is this the right folder?", "هل هذا هو المجلد الصحيح؟"), ("Choose a folder. Then press “Check now”.", "اختر مجلدًا. ثم اضغط «الفحص الآن»."), ("Save", "حفظ"), ("Stopped", "أُوقف"), ("Approved by", "وافق عليه"), ("You allow KazProof to read it.", "أنت تسمح لـ KazProof بقراءته."),
    ("Type “winget search git” there.", "اكتب «winget search git» هناك."), ("It holds the file archive.json or a path such as C:\\ or /.", "فيه الملف archive.json أو مسار مثل C:\\ أو /."), ("Approve the correction", "الموافقة على التصحيح"), ("Approve this state", "اعتماد هذه الحالة"),
    ("A file with the option --no-index", "ملف مع الخيار \u200e--no-index\u200e"), ("KazProof’s own folder", "مجلد KazProof نفسه"), ("Fill in this field: {name}", "املأ هذا الحقل: {name}"),
]


class RuleTests(unittest.TestCase):
    """Every rule finds what it is for, and leaves good texts alone."""

    def test_each_control_breaks_its_own_rule_only(self):
        self.assertEqual(list(CONTROLS), [r.__name__ for r in RULES])
        for rule, pairs in CONTROLS.items():
            for english, arabic in pairs:
                with self.subTest(rule, english=english, arabic=arabic):
                    key = "x.severity.High" if rule == "states" else "x.y"
                    self.assertEqual([name for _, name in broken({key: (english, arabic)})], [rule])

    def test_good_texts_pass(self):
        for number, pair in enumerate(GOOD):
            with self.subTest(pair):
                self.assertEqual(broken({f"x.{number}": pair}), {})

    def test_every_word_of_the_list(self):
        for idea, wanted, example, forms in WORDS:
            with self.subTest(idea):
                self.assertIn(f"“{idea}” is “{example}”", list(words("x", f"The {idea}.", "نص آخر.")))
                for form in example.split("، "):
                    self.assertNotIn(f"“{idea}” is “{example}”", list(words("x", f"The {idea}.", form)))

    def test_the_kinds_of_differences_are_all_named(self):
        self.assertEqual(tuple(RELATIONS), comparing.WORK)
        for kind, pair in RELATIONS.items():
            self.assertEqual(broken({f"x.relation.{kind}": pair}), {})
            self.assertEqual(list(broken({f"x.relation.{kind}": ("Something else", "شيء آخر")})), [(f"x.relation.{kind}", "states")])

    def test_every_word_that_another_one_replaces(self):
        samples = ("governing", "claims", "snapshot", "workspace", "triaged", "promoted", "rolled back", "verdict", "deferred", "waived", "glossary", "root cause", "remediation", "directory", "actor", "invalid", "please", "easily")
        for (_, good), sample in zip(AVOID, samples, strict=True):
            self.assertEqual(list(avoided("x", f"The {sample} here.", "نص.")), [f"“{sample}”, write {good}"])
        for bad, good in AVOID_ARABIC:
            for word in bad.split("|"):
                for shape in (word, f"{word} هنا", f"و{word}"):
                    self.assertTrue(list(avoided("x", "Text.", shape)), shape)
                self.assertEqual(list(avoided("x", "Text.", f"س{word}س")), [], word)
        for bad in SPELLING:
            self.assertTrue(list(spelling("x", "Text.", f"نص {bad} نص.")), bad)

    def test_every_promise(self):
        for phrase in ("An error-free page", "Free from mistakes", "No more errors", "There is nothing wrong", "Everything is fine", "All pages are now correct", "The text is accurate", "This is guaranteed", "A perfect result", "100 % correct", "All clear", "Verified documents"):
            self.assertTrue(list(promise("x", phrase, "نص")), phrase)
        for phrase in ("صفحة خالية من الأخطاء", "نص خالٍ من أي خطأ", "صفحات بلا أخطاء", "لا أخطاء", "لا يوجد أي خطأ", "كل شيء سليم", "المستندات كلها صحيحة", "نتيجة مضمونة", "نضمن النتيجة", "نص مثالي"):
            self.assertTrue(list(promise("x", "Text", phrase)), phrase)
        for denied in ("Nobody can say it: not all pages are correct.", "Whether the text is accurate, only a person can say."):
            self.assertEqual(list(promise("x", denied, "نص.")), [])

    def test_every_order_has_its_noun(self):
        for order, noun in ORDERS.items():
            with self.subTest(order):
                self.assertEqual(list(orders("x", "Do this", f"{order} هذا")), [f"“{order}” is an order, write “{noun}”"])
                self.assertEqual(list(orders("x", "Do this", f"{noun} هذا")), [])
                self.assertEqual(list(orders("x", "Do this.", f"{order} هذا.")), [])

    def test_one_english_text_has_one_arabic_text(self):
        one = {"a.x": ("Main language", "اللغة الأساسية"), "b.x": ("Main language", "اللغة الرئيسية"), "c.x": ("Main language", "اللغة الأساسية")}
        self.assertEqual(list(broken(one)), [("b.x", "same")])
        self.assertEqual(broken({"a.x": ("Finding", "ملاحظة"), "b.x": ("Finding", "الملاحظة"), "c.open": ("Open", "فتح"), "d.x": ("Open", "مفتوحة")}), {})

    def test_the_words_are_those_of_the_reports(self):
        """A person sees a report and the window side by side."""
        said = TEXTS | {f"{group}.{value}": pair for group, names in VALUES.items() for value, pair in names.items()} | {english: (english, arabic) for english, arabic in SENTENCES.items()}
        found = {key for key, pair in said.items() for rule in (words, avoided, spelling, promise) if list(rule(key, *pair))}
        # Two documents that disagree are called وثائق there. The others have a column for the reason beside the cause, restore something by hand, and name a technical column.
        self.assertEqual(found - {"open.comparison", "column.cause", "settles.evidence", "column.snapshot"}, set())
        self.assertIn("finding", {idea for idea, *_ in WORDS})
        self.assertTrue(list(words("x", *TEXTS["findings"][:1], TEXTS["statements"][1])))

    def test_a_page_with_words_of_its_own(self):
        for code in ('title("Two words")', 'button("Save", act)', 'app.say("It is stored.", "ok")', 'state("warn", "Not yet")', 'el("p", {}, "Some words")', 'el("p", { class: "muted" }, `Some words ${x}`)', 'el("a", { "aria-label": "Go there" })', 'head("عنوان")',
                     'el("input", { placeholder: "Your name" })'):
            with self.subTest(code):
                self.assertEqual(len(bare(code)), 1)
        for code in ('title(app.t("review.title"))', 'el("p", { class: "muted small" })', 'el("div", {}, "–")', 'throw new Error("this is for programmers")', 'const SAID = ["what the program said"]', 'el("option", { value: "ar" }, "العربية")'.replace("العربية", "ar")):
            with self.subTest(code):
                self.assertEqual(bare(code), [])


class WindowTextTests(unittest.TestCase):
    maxDiff = None

    def test_every_page_takes_its_words_from_the_texts(self):
        self.assertEqual({path.name: found for path in server.WEB.rglob("*.js") if (found := bare(path.read_text(encoding="utf-8")))}, {})

    def test_every_text_keeps_the_rules(self):
        texts = read(FOLDER)
        self.assertGreater(len(texts), 10)
        found = {at: told for at, told in broken(texts).items() if at not in EXCEPTIONS}
        self.assertEqual(found, {}, "\n" + "\n".join(lines(found, texts)))

    def test_no_exception_is_left_over(self):
        texts = read(FOLDER)
        found = broken(texts)
        self.assertEqual([at for at in EXCEPTIONS if at[0] in texts and at not in found], [], "take these out of EXCEPTIONS")


if __name__ == "__main__":
    if places := [Path(x) for x in sys.argv[1:] if Path(x).is_dir()]:
        sys.stdout.reconfigure(encoding="utf-8")
        for place in places:
            told = read(place)
            print(*lines({at: why for at, why in broken(told).items() if at not in EXCEPTIONS}, told), sep="\n")
    else:
        unittest.main()
