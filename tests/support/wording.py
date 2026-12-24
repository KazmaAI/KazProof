"""The words of the window: which word belongs to which idea, and the rules for every text. `test_window_words.py` holds a sample for each entry here."""
from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path
import re
import sys

from kazproof.report.texts import TEXTS, VALUES

Pair = tuple[str, str]
LETTER = "[\u0621-\u064a]"
MARKS = re.compile("[\u064b-\u0652\u0670\u200e\u200f\u2066-\u2069]")
SHADDA = "\u0651"


def plain(arabic: str) -> str:
    """Without vowel signs and marks of direction."""
    return MARKS.sub("", arabic)


# One idea has one word ---------------------------------------------------------------------------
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
    ("open question", r"open questions?", "سؤال مفتوح", "سؤال\\S* \\S*مفتوح|أسئلة \\S*مفتوحة"),
    ("incomplete check", r"incomplete checks?|checks? (?:is|was) incomplete", "فحص غير مكتمل", "مكتمل|يكتمل"),
    ("severity", r"severity", "خطورة", "خطور"),
    ("decision", r"decisions?", "قرار", "قرار"),
    ("confirm", r"confirm(?:ed|s)?", "تأكيد، مؤكدة", "أكيد|أكد|ؤكد"),
    ("accept for a time", r"accept(?:s|ed|ing)?(?! (?:\w+ )?terms)", "قبول مؤقت", "قبل|قبول"),
    ("postpone", r"postpon\w+", "تأجيل، مؤجلة", "أجل|ؤجل|أجيل"),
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
    ("version", r"versions?", "نسخة، إصدار", "نسخ|إصدار"),
    ("project", r"projects?", "مشروع", "مشروع|مشاريع"),
    ("folder", r"folders?", "مجلد", "مجلد"),
    ("file", r"(?<!PDF )files?", "ملف", "ملف"),
    ("report", r"reports?(?! (?:them|it|this))", "تقرير", "تقرير|تقارير"),
    ("summary", r"summary", "ملخص", "ملخص"),
    ("dashboard", r"dashboards?", "لوحة المتابعة", "لوح\\w* المتابعة"),
    ("overview", r"overview", "نظرة عامة", "نظرة عامة|النظرة العامة"),
    ("history", r"history", "سجل", "سجل"),
    ("limits", r"(?:the|these|new|own|no) limits?", "حدود", "(?<!وا)حد"),
    ("scope", r"scopes?", "نطاق", "نطاق"),
    ("computer", r"computers?", "جهاز", "جهاز|أجهزة"),
    ("download", r"download\w*", "تنزيل", "نزي?ل"),
    ("install", r"install\w*", "تثبيت", "ثبي?ت"),
    ("delete", r"delet\w+", "حذف", "حذف|حذوف"),
    ("terminal", r"terminals?", "طرفية", "طرفي"),
    ("scanned page", r"scanned", "ممسوحة ضوئيًا", "ممسوح"),
)
# Words that another one replaces, with the right use of the same word, if there is one. Whole words, in any case.
AVOID = (
    (r"govern\w*|authorit(?:y|ies|ative)", "document that decides", ""), (r"inputs?|corpus|corpora", "source", ""), (r"claims?|assertions?", "statement", ""), (r"snippets?|chunks?", "passage", ""),
    (r"locations?", "place", ""), (r"proofs?", "evidence", r"no proof"), (r"verdicts?", "answer", ""), (r"scan|scans", "check", ""), (r"issues?|bugs?|defects?", "finding", ""),
    (r"diffs?|deltas?", "difference", ""), (r"priorit(?:y|ies)", "severity", ""), (r"judge?ments?", "decision", ""), (r"triag\w+", "confirm", ""), (r"waiv\w+|snooz\w+|suppress\w*|ignor(?:e|es|ed|ing)", "accept for a time", ""),
    (r"defer\w*", "postpone", ""), (r"revok\w+", "withdraw, or take back", ""), (r"root causes?", "cause", ""), (r"assignees?|actors?|users?", "the person, or the name", ""), (r"remed\w+|patch(?:es)?|fix|fixes", "correction", ""),
    (r"declin\w+", "reject", ""), (r"validat\w+", "verify", ""), (r"deploy\w*", "apply, or install", ""), (r"baselines?|snapshots?", "state", ""), (r"promot(?:e|ed|ing|ion)", "approve", ""),
    (r"roll\w* ?back|revert\w*", "go back to an earlier state", ""), (r"dumps?|archives?", "backup", ""), (r"recover\w*", "restore", ""), (r"preferences?|configur\w+", "settings", ""), (r"glossar\w+|terms? lists?", "words in several languages", ""),
    (r"builds?|revisions?", "version", ""), (r"workspaces?", "project", ""), (r"director(?:y|ies)", "folder", ""), (r"logs?", "history", ""), (r"thresholds?", "limit", ""), (r"machines?|hosts?", "this computer", ""),
    (r"fetch\w*", "download", ""), (r"shells?|consoles?", "the window where commands are typed", ""), (r"OCR", "scanned page", ""), (r"invalid|fail\w*|(?:unknown|unexpected|internal) errors?", "what happened, and what to do", ""),
    (r"please|sorry|oops|simply|just|easy|easily|obviously", "nothing", ""),
)
AVOID_ARABIC = (
    ("وثيقة|وثائق", "مستند", ""), ("حاكم|حاكمة|مستند معتمد|المستند المعتمد", "مرجعي", ""), ("القول|أقوال|ادعاء|ادعاءات|بيان", "عبارة", "بيان (?:سبب|أن|ما|كيف) .*"), ("فقرة|فقرات|قطعة|قطع", "مقطع", ""), ("برهان|براهين|إثبات|إثباتات", "دليل", "الإثبات أو النفي"),
    ("جواب|أجوبة|حكم|أحكام", "إجابة، أو قرار", ""), ("فرق|فروق|فروقات|تباين|تباينات", "اختلاف", ""), ("تناقض|تناقضات", "تعارض", "التناقض(?:ات)?"), ("معلق|معلقة", "مفتوح", ""),
    ("غير كامل|غير كاملة|غير منته|غير منتهية|ناقص|ناقصة", "غير مكتمل", ""), ("أهمية|شدة|أولوية", "خطورة", ""), ("[متين]?تجاهل", "قبول مؤقت، أو استبعاد", ""), ("مبرر|مبررات", "السبب", ""), ("جذر المشكلة|السبب الجذري|أصل المشكلة", "السبب المشترك", ""),
    ("المالك|للمالك|مكلف", "الجهة المسؤولة", ""), ("إصلاح|إصلاحات|ترقيع", "تصحيح", ""), ("تصديق", "الموافقة، أو الاعتماد", ""), ("نفذ|نفذت", "طبق", ""), ("لقطة|لقطات", "حالة", ""), ("ترقية|موافقة على (?:هذه )?(?:ال)?حالة", "اعتماد", ""), ("تراجع|استرجاع", "رجوع، أو استعادة", ""),
    ("رخصة|رخص|صلاحية|صلاحيات|تصريح|تصاريح", "إذن", ""), ("تكوين|تكوينات|ضبط", "إعدادات", "بالضبط"), ("مسرد", "المصطلحات بعدة لغات", ""), ("لوحة القيادة|لوحة التحكم", "لوحة المتابعة", ""), ("عتبة|عتبات", "حد", ""), ("حاسوب|حواسيب|كمبيوتر|كومبيوتر", "جهاز", ""),
    ("تحميل", "تنزيل", ""), ("تنصيب", "تثبيت", ""), ("حذف التثبيت|إلغاء التثبيت", "إزالة", ""), ("فشل|فشلت|يفشل|خطأ غير (?:معروف|متوقع)", "ما حدث، وما يلزم عمله", ""), ("سيرفر|توكن|كاش|باكاب|أوكي|لينك", "كلمة عربية", ""), ("ببساطة|بكل سهولة|بسهولة|من فضلك|رجاء|عذرا|نأسف|آسف", "لا شيء", ""),
)
# The same for a text that says nothing else, such as a title or a button.
ALONE = (
    (r"problems(?:: .*)?", "findings"), (r"errors?(?:: .*)?", "what happened, and what to do"), (r"(?-i:OK|Okay|Submit|Yes)", "the verb of what happens"),
    ("(?:ال)?مشكلات(?:: .*)?", "الملاحظات"), ("(?:ال)?خطأ(?:: .*)?", "ما حدث، وما يلزم عمله"), ("السبب المذكور", "السبب"), ("موافق|حسنا", "اسم ما يحدث"),
)

# Nothing says that documents are right ------------------------------------------------------------
BAD = r"(?:errors?|mistakes?|problems?|faults?|contradictions?|differences?)"
READ = r"(?:checked|compared|read|examined|looked at)"
# These words say how far a sentence goes. Only then may it say that nothing was found.
SCOPE = re.compile(rf"\bin (?:what|(?:\w+ ){{1,3}}(?:that|which)) (?:\w+ ){{1,2}}{READ}\b|\bthat these rules\b", re.I)
WELL = r"(?:right|correct|true|fine|good|ok|okay|in order|accurate|reliable|consistent|sound|trustworthy)"
THING = r"(?:everything|all|both|each|documents?|files?|pages?|texts?|translations?|statements?|results?|answers?|projects?|sources?|figures?)"
PROMISE = re.compile(
    rf"\b{BAD}[- ]free\b|\b(?:free|clear) (?:of|from) (?:\w+ )?{BAD}|\b(?:without|zero|0) (?:any )?{BAD}\b"
    rf"|(?P<none>(?<!\bit is )(?<!\bthis is )(?<!\bthat is )\bno (?:\w+ )?{BAD}\b|\bnothing (?:\w+ )?(?:wrong|incorrect|false)\b)|\bnothing (?:left )?to (?:correct|worry about)\b"
    rf"|\b{THING}(?: (?!wh)\w+){{0,3}}? (?:is|are|was|were|looks?|seems?|must be|will be|stays?) (?:(?:\w+ly|now|all|also|both|still|quite) )*{WELL}\b"
    r"|\bguarante\w+|\bperfect\w*|\bflawless\w*|\bfaultless\w*|\b100 ?%|\ball (?:good|clear|fine|right|set)\b|\bverified (?:documents?|pages?)\b|\bclean\b|\byou can (?:trust|rely on)\b|\b(?:safe|ready) to publish\b"
    r"|\bKazProof (?:(?:can|will|may|also|then|always|itself) )*(?:decid|judg|correct|improv)(?:es?|s)?\b|\b(?:decided|corrected|judged) by KazProof\b", re.I)
# A sentence may name such a promise to deny it or to ask, but only if the denial belongs to it: "not all pages are right", never "if the list is empty, all is right".
APART = re.compile(r"[,;]|\b(?:and|but|so|then|because|\w+ means)\b", re.I)
ARTICLES = r"(?:(?:that|the|a|an|your|these|those|this|every|any|two|some|one|of|its|their) ){0,4}"
SAYING = r"(?:mean|sa(?:y|id)|prove|proof|show|call|promise|know|tell|claim|guarantee|confirm|judge|sign|decide)\w*"
DENIED = re.compile(rf"\b(?:not|no|whether|if|unless|until|which) {ARTICLES}$|\b(?:not|never|cannot|nobody|no one|nothing) (?:\w+ ){{0,3}}?{SAYING}\b.*$|\bno (?:{SAYING})\b.*$", re.I)

BAD_ARABIC = "(?:أخطاء|خطأ|مشكلات|مشكلة|مشاكل|عيوب|عيب|تعارض|تعارضات|تناقض|تناقضات|اختلافات)"
SCOPE_ARABIC = re.compile("(?:فيما|في ما|في كل ما|في \\S+ (?:التي|الذي)) (?:أمكن )?(?:فحص|قورن|قرئ)|لهذه القواعد")
WELL_ARABIC = "(?:صحيح|سليم|مضبوط|جيد|دقيق|نظيف|موثوق|متسق)(?:ة|ا|ان|تان)?|تمام|على ما يرام"
THING_ARABIC = "(?:كل شيء|كلها|كله|جميعها|كلاهما|مستند|مستندات|صفحة|صفحات|ملفات|نصوص|نص|ترجمة|ترجمات|عبارات|نتيجة|نتائج|إجابات|مصادر|مشروع)(?:ك|كم|ه|ها|نا)?"
ARABIC_PROMISE = re.compile(
    rf"(?<!\w)(?:خال|خالي|خالية) (?:\w+ )?من (?:أي |كل )?(?:ال)?{BAD_ARABIC}|(?<!\w)(?:بلا|بدون|دون) (?:أي )?{BAD_ARABIC}(?!\w)"
    rf"|(?P<none>(?<!\w)(?:لا (?:يوجد |توجد |وجود ل)?|لم (?:يعثر على|تظهر|يظهر|يوجد|توجد|نجد|يجد KazProof) )(?:أي )?{BAD_ARABIC}(?!\w))"
    rf"|{THING_ARABIC} (?:(?!غير|ليس|لا |لم |لن )\S+ ){{0,3}}?(?:{WELL_ARABIC})(?!\w)|(?<!\w)مضمونة?(?!\w)|(?<!\w)[نيت]ضمن(?!\w)|(?<!\w)مثالية?(?!\w)|(?:جاهزة?|آمنة?) للنشر"
    "|(?<!\\w)[وف]?(?:يقرر|يصحح|يحسم) KazProof|KazProof (?:يقرر|يصحح|يحسم)(?!\\w)")
APART_ARABIC = re.compile("[،؛]|(?<!\\w)(?:لذلك|لأن|لكن|ولكن|بل|إذن|(?:و?هذا|مما|ما|و?ذلك) يعني)(?!\\w)")
ARTICLES_ARABIC = "(?:(?:أن|إن|كل|كلتا|جميع|هذه|هذا|تلك|بعض|من|هي|هو|ما زالت?) ){0,3}(?:ال)?"
SAYING_ARABIC = "[ولبف]?(?:ال)?[يتنأ]?(?:عني|قول|قل|ثبت|ظهر|صف|عد|ضمن|ؤكد|دل|علم|عرف|زعم|حكم|بين|دليلا?|وعدا?)"
ARABIC_DENIED = re.compile(
    rf"(?<!\w)[وف]?(?:لا|لم|لن|ليس|ليست|هل|ما لم تكن|(?:ما )?(?:إذا|إن) كانت?|حتى تكون|حتى تصبح|أي) {ARTICLES_ARABIC}$|(?<!\w)[وف]?(?:لا|لم|لن|ليس|ليست) (?:\S+ ){{0,2}}?{SAYING_ARABIC}(?:ه|ها|هم)?(?!\w).*$")

# Signs, spelling, words of programmers ------------------------------------------------------------
DEVELOPER = re.compile(
    r"\b(?:null|undefined|NaN|none type|API|URL|URI|HTTP|CLI|JSON|IDs?|UUID|SHA|hash|jobs?|tokens?|payload|cache|server|localhost|boolean|regex|stack ?trace|debug|stdout|stderr|exit code|repository|repo|commits?"
    r"|selectors?|bindings?|artifacts?|receipts?|occurrences?|disposition|locale|parse[rd]?|timeout|backend|frontend|endpoint|callback|config|params?|args?|TODO|FIXME|XXX|TBD|lorem|ipsum|foo|asdf)\b", re.I)
SHAPES = re.compile(r"\b[a-z]+_[a-z_]+\b|\b[a-z]+[A-Z]\w*")
MARKUP = re.compile(r"</?[a-z][^>]*>|\$\{|\{\{|%[sd]\b|\{\}|\[object")
# Letters that are easily left out or mixed up in Arabic, and English as the reports write it.
SPELLING = {
    "الى": "إلى", "او": "أو", "اي": "أي", "ان": "أن، إن", "اذا": "إذا", "انت": "أنت", "الان": "الآن", "لان": "لأن", "فى": "في", "علي": "على", "إلي": "إلى", "حتي": "حتى", "التى": "التي", "الذى": "الذي", "هذة": "هذه", "لاكن": "لكن",
    "شئ": "شيء", "شىء": "شيء", "اضافة": "إضافة", "الغاء": "إلغاء", "ايقاف": "إيقاف", "اغلاق": "إغلاق", "اعدادات": "إعدادات", "الاعدادات": "الإعدادات", "اعادة": "إعادة", "ازالة": "إزالة", "انشاء": "إنشاء", "انهاء": "إنهاء",
    "اظهار": "إظهار", "ادخال": "إدخال", "اجابة": "إجابة", "الاجابة": "الإجابة", "الادلة": "الأدلة", "اخطاء": "أخطاء", "الاخطاء": "الأخطاء", "ابدا": "أبدًا", "اولا": "أولًا", "مسئول": "مسؤول", "المسئولة": "المسؤولة", "إختيار": "اختيار",
    "إستعادة": "استعادة", "إستخدام": "استخدام", "إعتماد": "اعتماد", "إقتراح": "اقتراح", "الإختلاف": "الاختلاف", "الإعتماد": "الاعتماد",
}
BRITISH = r"colours?|behaviours?|centres?|catalogues?|licences?|\w+(?:ganis|gnis|alis|aris)(?:e|es|ed|ing)|analyse[ds]?|programmes?|grey|judgements?"
NAMES = {"kazproof", "winget", "pip", "bubblewrap", "app", "ar", "en", "fr"}  # lower case, and not a word of a language
SENTENCE, TEXT, LABEL = 28, 75, 14  # words
# (language, what is searched, what is said about it)
SIGNS = (
    ("en", r"\"|(?<!\w)'|'(?!\w)", "straight quotes, write “…”"), ("en", r"[،؛؟«»]", "a sign of Arabic"), ("en", r"\s[–—-]\s", "a dash, write two sentences"),
    ("en", r"n['’]t\b|\b(?:it|that|there|you|we|they|i|what|who)['’](?:s|re|ll|ve|d|m)\b", "a short form, write both words"),
    ("ar", r"[\"“”]", "write «…»"), ("ar", rf"(?:{LETTER}|[»\u064b-\u0652])\s*[,;?]|[,;?]\s*{LETTER}", "a sign of English, write ، ؛ ؟"), ("ar", r"[٠-٩۰-۹]", "write the digits 0 to 9"),
    ("ar", rf"ـ(?!\s?[A-Za-z0-9{{«\u200e]|$)|{LETTER}{{2}}ـ", "a stretched word"), ("ar", r"(?<!\S)و\s", "“و” stands without a space"),
    ("both", r"!", "no “!”"), ("both", r"\.\.\.", "three dots, write “…”"), ("both", r"\S\s{2,}\S", "two spaces"), ("both", r"^\s", "a space at the start"), ("both", r"\s$", "a space at the end"), ("both", r"\S\s[.,;:?،؛؟](?=\s|$)", "a space before a sign"),
)
PAIRED = ("«»", "“”", "()")
ENDS = {".": ".", "?": "؟", ":": ":", "…": "…"}

# Buttons and numbers ------------------------------------------------------------------------------
# Orders that builders put on buttons, and the noun that belongs there. Written with the signs that tell them from other words.
ORDERS = {
    "احفظ": "حفظ", "افتح": "فتح", "اختر": "اختيار", "أضف": "إضافة", "اعرض": "عرض", "أظهر": "عرض", "أخفِ": "إخفاء", "انسخ": "نسخ", "ألصق": "لصق", "احذف": "حذف", "أزل": "إزالة", "ألغ": "إلغاء", "أغلق": "إغلاق", "أوقف": "إيقاف", "أنهِ": "إنهاء",
    "ابدأ": "بدء", "افحص": "فحص", "حاول": "إعادة المحاولة", "أعد": "إعادة", "كرّر": "تكرار", "اذهب": "الانتقال", "انتقل": "الانتقال", "ارجع": "الرجوع", "عد": "الرجوع", "استمر": "متابعة", "واصل": "متابعة", "تابع": "متابعة", "تخطَّ": "التخطي", "تخطى": "التخطي", "انتظر": "الانتظار",
    "اكتب": "كتابة", "اقرأ": "قراءة", "انظر": "عرض", "شاهد": "عرض", "استعرض": "عرض", "اطّلع": "الاطلاع", "استخدم": "استخدام", "استعمل": "استخدام", "استبعد": "استبعاد", "اقبل": "قبول", "ارفض": "رفض", "وافق": "الموافقة", "أوافق": "الموافقة", "اعتمد": "اعتماد", "اسحب": "سحب",
    "اقترح": "اقتراح", "أجّل": "تأجيل", "صنّف": "تصنيف", "صفِّ": "تصفية", "رشّح": "تصفية", "رتّب": "ترتيب", "افرز": "ترتيب", "اشرح": "شرح", "وضّح": "توضيح", "أكمل": "إكمال", "قرّر": "تحديد", "احسم": "حسم", "قيّم": "تقييم", "لخّص": "تلخيص", "علّق": "إضافة تعليق",
    "جمّد": "تجميد", "قارن": "مقارنة", "حدّد": "تحديد", "أنشئ": "إنشاء", "اصنع": "إنشاء", "أدخل": "إدخال", "أدرج": "إدراج", "أحضر": "استيراد", "استورد": "استيراد", "ثبّت": "تثبيت", "نزّل": "تنزيل", "حمّل": "تنزيل", "شغّل": "تشغيل", "فعّل": "تفعيل", "عطّل": "تعطيل", "أطلق": "بدء",
    "جرّب": "تجربة", "استعد": "استعادة", "استرجع": "استعادة", "استبدل": "استبدال", "بدّل": "تبديل", "أعدّ": "إعداد", "جهّز": "إعداد", "خصّص": "تخصيص", "عيّن": "تحديد", "سمِّ": "تسمية", "دع": "ترك", "ضع": "وضع", "اجعل": "جعل", "اسمح": "السماح", "امنع": "منع", "اترك": "ترك", "أبقِ": "إبقاء", "احتفظ": "الاحتفاظ",
    "خذ": "أخذ", "حوّل": "تحويل", "تحقق": "التحقق", "تأكد": "التأكد", "راجع": "مراجعة", "عدّل": "تعديل", "غيّر": "تغيير", "حدّث": "تحديث", "انقل": "نقل", "ارفع": "رفع", "اربط": "ربط", "افصل": "فصل", "اقسم": "تقسيم", "ادمج": "ضم", "اجمع": "جمع", "وزّع": "توزيع", "ترجم": "ترجمة", "احسب": "حساب",
    "اعترض": "الاعتراض", "تخلَّ": "التخلي", "أكّد": "تأكيد", "ابحث": "البحث", "صدّر": "تصدير", "اطبع": "طباعة", "سجّل": "تسجيل", "املأ": "ملء", "صحّح": "تصحيح", "طبّق": "تطبيق", "أرسل": "إرسال", "شارك": "مشاركة", "انشر": "نشر", "قل": "تحديد", "اسأل": "السؤال", "اطلب": "طلب", "أجب": "الإجابة", "اضغط": "الضغط", "انقر": "النقر",
    "ادخل": "الدخول", "اخرج": "الخروج", "نظّف": "إزالة", "وسّع": "توسيع", "كبّر": "تكبير", "صغّر": "تصغير", "تعرّف": "التعرف", "افهم": "فهم", "اتبع": "اتباع", "استخرج": "استخراج",
}
# Without these signs some of them are other words: سجل is a history, حول means "about". So they count only if the English text begins with a verb of a button.
VERBS = re.compile(
    r"(?:accept|add|adjust|allow|answer|apply|approve|arrange|ask|assign|back up|begin|bring|cancel|change|check|choose|classify|clear|close|collect|combine|compare|complete|confirm|connect|continue|convert|copy|correct|count|create|decide|define|delete|describe|dismiss|download"
    r"|edit|enter|exclude|explain|export|extend|fill|filter|find|finish|follow|freeze|give|go|hide|import|improve|include|install|join|keep|leave|let|link|list|load|look|make|mark|merge|move|name|open|order|paste|pick|postpone|prepare|press|print|propose|protect|publish|put"
    r"|quit|rate|read|record (?:the|this|an?)|refresh|reject|remove|rename|repair|repeat|replace|request|reset|restore|resume|retry|review|run|save|say|search|see|select|send|set|settle|share|show|skip|sort|split|start|stop|store|suggest|switch|take|test|tick|translate|try|turn|type"
    r"|undo|unlink|update|upgrade|use|verify|view|wait|withdraw|write)\b", re.I)
UNMARKED = {plain(order): noun for order, noun in ORDERS.items() if order != plain(order)}
# Any other order: اقترح has no alif before its last letter, the noun اقتراح has one. رتّب has the doubled letter in the middle, the noun ترتيب has none.
ORDER = re.compile(r"ا(?!ل)[^ا\W]{3,5}|أ(?!خذ|ول|حد|كثر|قل|مر|صل|هم)[^ا\W]{2,3}(?<![ةى])|[^تماأإ\W][^ا\W]" + SHADDA + r"[^اةء\W]")
ASKED = re.compile(r"(?:is|are|do|does|did|has|have|can|was|were|should|may|will|which|what|who|where|when|how|until|why|in|with)\b", re.I)
# Blanks that hold a number. A blank with the name of several things, such as {pages}, holds one too.
NUMBERS = r"n|count|number|total|open|unknown|left|size|amount|sum|rest|more|many"
NOT_NUMBERS = r"names|words|was|is|languages|others|this|terms"

# The names of states come from the reports --------------------------------------------------------
# Which names belong to which part of a key.
STATES = {"status": ("status", "correction", "cause"), "state": ("status", "correction", "cause"), "finding": ("status",), "severity": ("severity",), "owner": ("owner",), "since": ("since", "changed cause"),
          "verdict": ("verdict",), "answer": ("verdict",), "correction": ("correction",), "cause": ("cause", "changed cause"), "standing": ("kept standing", "standing")}
# Kinds of differences between documents and kinds of statements. The reports do not name them one by one.
RELATIONS = {
    "conflict": ("Contradiction", "تعارض"), "outdated": ("Repeats an earlier wording", "تكرار صياغة سابقة"), "disagreement": ("Two statements disagree", "عبارتان غير متفقتين"), "stale": ("Date or figure is too old", "تاريخ أو رقم قديم"),
    "upcoming": ("Changes on a known day", "تغيير في يوم معروف"), "unclear": ("Not clear whether they fit", "توافق غير واضح"), "qualifier": ("Other condition or limit", "شرط أو حد آخر"), "basis": ("No measurement is named", "قياس غير مذكور"),
    "missing": ("Not on the page", "غير موجودة في الصفحة"), "extra": ("Additional step", "خطوة زائدة"), "order": ("Other order of the steps", "ترتيب آخر للخطوات"),
}
KINDS = {"checkable": ("Can be checked", "يمكن فحصها"), "procedure": ("Instruction", "تعليمات"), "narrative": ("Explanation", "شرح"), "example": ("Example", "مثال"), "unclassified": ("Not classified", "غير مصنّفة")}
# Kinds of approved states, as in the reports. The first one was called "clean" there, which sounds as if the documents were right.
APPROVALS = {"clean": ("Approved, nothing open", "معتمدة ولا شيء مفتوح"), **{kind: VALUES["kept"][kind] for kind in ("exceptions", "provisional", "audit")}}
FIXED = {"label": ("kind of approval", APPROVALS), "state": ("kind of approval", APPROVALS), "relation": ("difference", RELATIONS), "sort": ("kind of statement", KINDS), "disposition": ("kind of statement", KINDS)}
SAID: dict[str, set[str]] = {}
for group in sorted({x for groups in STATES.values() for x in groups}):
    for name, name_arabic in VALUES[group].values():
        SAID.setdefault(name.casefold(), set()).add(plain(name_arabic))
# One English text for two things. Each Arabic text here is right for one of them, as is what the reports have. All others have one Arabic text on all pages.
SEVERAL = {
    "open": ("فتح",),  # a button, and not only a state
    "version": ("النسخة", "الإصدار"),  # of a document, and of a program
    "approved by": ("وافق عليه", "اعتمدها"),  # a correction, and a state
    "places": ("الأماكن", "الأقسام"),  # on the computer, and in the window, and not only those of statements
}
REPORTED = {k: set(v) for k, v in SEVERAL.items()}  # with every Arabic text that the reports have for the same English one
for name, name_arabic in [*TEXTS.values(), *(pair for names in VALUES.values() for pair in names.values())]:
    REPORTED.setdefault(name.casefold(), set()).add(name_arabic)

BLANK = re.compile(r"\{\w+\}")
LITERAL = re.compile(r"\S*[\\/]\S*|(?<!\w)--?[a-z][\w-]*|(?<!\w)\.?[\w-]+\.[a-z]\w{1,5}\b|<[^>]*>")


def spoken(text: str) -> str:
    """Without blanks, paths, names of files and options."""
    return LITERAL.sub(" ", BLANK.sub(" ", text))


def sentences(text: str) -> list[str]:
    return [x for x in re.split(r"(?<=[.!?؟:])\s+", text) if x.strip()]


def alike(arabic: str) -> str:
    """Without the article and the endings that follow the noun before."""
    return " ".join(re.sub(r"^ال|(?:ة|ها|ه|ت|ى)$", "", w) for w in re.split(r"\W+", plain(arabic)) if w)


# The rules ----------------------------------------------------------------------------------------
def words(key: str, english: str, arabic: str) -> Iterator[str]:
    """One idea has one word."""
    said, told = spoken(english), plain(arabic)
    for idea, wanted, example, forms in WORDS:
        if re.search(rf"\b(?:{wanted})\b", said, re.I) and not re.search(forms, told):
            yield f"“{idea}” is “{example}”"
    if "ملاحظ" in told and re.search(r"\b(?:notes?|hints?|comments?)\b", said, re.I) and not re.search(r"\bfindings?\b", said, re.I):
        yield "“ملاحظة” is a finding and nothing else"
    if "تدقيق" in told and not re.search(r"\baudits?\b", said, re.I):
        yield "“تدقيق” is an earlier audit and nothing else, a check is “فحص”"
    if re.search(r"\baudits?\b", said, re.I) and not re.search(r"\bearlier\b|\bimport|\baudit (?:report|summary)\b", said, re.I):
        yield "“audit” is one that somebody imports, write check"


def avoided(key: str, english: str, arabic: str) -> Iterator[str]:
    """Words that another one replaces."""
    said, told = spoken(english).strip(), plain(arabic).strip()
    for bad, good, right in AVOID:
        if found := re.search(rf"\b(?:{bad})\b", re.sub(rf"\b(?:{right})\b", " ", said, flags=re.I) if right else said, re.I):
            yield f"“{found[0]}”, write {good}"
    for bad, good, right in AVOID_ARABIC:
        if found := re.search(rf"(?<!\w)[وف]?(?:[بكل]?ال|لل|[بكل])?(?:{bad})(?:ه|ها|هم|ك|كم|ي|ا)?(?!\w)", re.sub(rf"(?<!\w)(?:{right})(?!\w)", " ", told) if right else told):
            yield f"“{found[0]}”, write {good}"
    for bad, good in ALONE:
        for text in (english, plain(arabic)):
            if re.fullmatch(bad, text, re.I):
                yield f"“{text}” alone, write {good}"
    if re.search(r"(?<!\w)[وف]?قم ب", told):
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
    for text, promised, scope, apart, denied in ((english, PROMISE, SCOPE, APART, DENIED), (plain(arabic), ARABIC_PROMISE, SCOPE_ARABIC, APART_ARABIC, ARABIC_DENIED)):
        for sentence in sentences(text):
            for hit in promised.finditer(sentence):
                if not (hit["none"] and scope.search(sentence)) and not denied.search(apart.split(sentence[:hit.start()])[-1]):
                    yield f"“{hit[0]}” promises too much"


def signs(key: str, english: str, arabic: str) -> Iterator[str]:
    """Punctuation of each language."""
    for language, text in (("en", english), ("ar", arabic)):
        for where, found, told in SIGNS:
            if where in (language, "both") and re.search(found, text, re.I):
                yield told
        for first, last in PAIRED:
            if text.count(first) != text.count(last):
                yield f"one of {first}{last} is missing"
    if ENDS.get(english.rstrip()[-1:]) != (arabic.rstrip()[-1:] if arabic.rstrip()[-1:] in ENDS.values() else None):
        yield "one text ends with a sign and the other does not"


def translated(key: str, english: str, arabic: str) -> Iterator[str]:
    """Both are there, and each in its own language."""
    if not re.search(LETTER, arabic):
        yield "both texts are equal" if english == arabic else "no Arabic letter"
    if re.search(LETTER, english):
        yield "Arabic letters in the English text"
    apart = re.sub(rf"«(?:(?!{LETTER})[^»])*»|\((?:(?!{LETTER})[^)])*\)|\[\[.*?\]\]", " ", plain(arabic))  # words that somebody types or finds in another program
    for word in re.findall(r"(?<![\w.])[A-Za-z][A-Za-z]+", spoken(apart)):
        if word not in english:
            yield f"“{word}” is not in the English text"
        elif word.islower() and word not in NAMES:
            yield f"“{word}” is not translated"


def length(key: str, english: str, arabic: str) -> Iterator[str]:
    """Short enough to be read at once."""
    if longest := [len(s.split()) for s in sentences(english) if len(s.split()) > SENTENCE]:
        yield f"a sentence of {max(longest)} words"
    if len(english.split()) > TEXT:
        yield f"{len(english.split())} words"
    if english[-1:] not in ".?:" and len(english.split()) > LABEL:
        yield f"{len(english.split())} words without a full stop"


def developer(key: str, english: str, arabic: str) -> Iterator[str]:
    """Nothing that only programmers read."""
    without = re.sub(r"\S*\.[a-z]\w{1,5}\b|--[\w-]+|\S*[\\/]\w\S*(?<!>)", " ", BLANK.sub(" ", english))
    for hit in sorted({m[0] for found, text in ((DEVELOPER, without), (SHAPES, without), (MARKUP, english)) for m in found.finditer(text)}):
        yield f"“{hit}” is a word of programmers"


def numbers(key: str, english: str, arabic: str) -> Iterator[str]:
    """A noun after a number changes its form, so the noun stands first."""
    blank = rf"\{{(?:{NUMBERS}|(?!(?:{NOT_NUMBERS})\}})\w+s)\}}"
    if hit := re.search(rf"{blank} (?!(?:more|of|to|s|at|was|were|is|are|has|have|and|or|in|on|by|from|may|can|KB|MB|GB)\b)[a-z]+", english, re.I):
        yield f"“{hit[0]}”, write the noun first and a colon"
    if hit := re.search(rf"{blank} (?!(?:من|أخرى|إلى|على|في|أو|\w*بايت|و\S*|ال\S+)(?:\W|$)){LETTER}\S+", plain(arabic)):
        yield f"“{hit[0]}”, write the noun first and a colon"


def ordered(english: str, first: str) -> str | None:
    """The noun for an order at the start of an Arabic text, or an empty text for an order without a known noun."""
    alone = re.sub(r"(?:هما|هم|ها|ه)$", "", first)
    for word in (first, alone):
        if word in ORDERS or plain(word) in ORDERS and SHADDA not in word:
            return ORDERS.get(word) or ORDERS[plain(word)]
    if VERBS.match(english):
        for word in (first, alone):
            if noun := UNMARKED.get(plain(word)):
                return noun
        if ORDER.fullmatch(re.sub(r"[\u064b-\u0650\u0652]", "", first)):
            return ""
    return None


def orders(key: str, english: str, arabic: str) -> Iterator[str]:
    """What stands on a button is a noun in Arabic, and a question asks what the person wants."""
    first = arabic.split()[0].strip("«…:") if arabic.split() else ""
    if arabic[-1:] not in ".؟:" and ": {" not in arabic and not english.endswith(" by") and not re.search("[\u064b-\u064d\u064f]", first):  # with these signs it says what was done, or is a noun
        if (noun := ordered(english, first)) is not None:
            yield f"“{first}” is an order, write " + (f"“{noun}”" if noun else "the noun")
    if english.endswith("?") and re.match(r"هل ت(?!ريد)", plain(arabic)) and not ASKED.match(english):
        yield "a question before an action begins with “هل تريد”"


def states(key: str, english: str, arabic: str) -> Iterator[str]:
    """A state has the name that the reports give it."""
    *before, last = key.split(".")
    part = before[-1] if before else ""
    name = english.casefold().removesuffix(" yet")
    names = {VALUES[group][last][0].casefold() for group in STATES.get(part, ()) if last in VALUES[group]}
    if names and english[-1:] not in ".?:" and name not in names:
        yield f"the reports call it “{' or '.join(sorted(names))}”"
    if name in SAID and alike(arabic).removesuffix(" بعد") not in {alike(x) for x in SAID[name] | REPORTED[name]}:
        yield f"the reports say “{' or '.join(sorted(SAID[name]))}”"
    what, fixed = FIXED.get(part, ("", {}))
    if last in fixed and (english, arabic) != fixed[last]:
        yield f"this {what} is “{fixed[last][0]}”, “{fixed[last][1]}”"


RULES = (words, avoided, spelling, promise, signs, translated, length, developer, numbers, orders, states)


def broken(texts: dict[str, Pair]) -> dict[tuple[str, str], list[str]]:
    """What breaks the rules, by key and rule."""
    found = {(key, rule.__name__): told for key, pair in texts.items() for rule in RULES if (told := list(rule(key, *pair)))}
    first: dict[str, tuple[str, str]] = {}
    for key, (english, arabic) in texts.items():
        said = english.casefold()
        former = first.setdefault(said, (key, arabic))
        if alike(former[1]) != alike(arabic) and not {alike(former[1]), alike(arabic)} <= {alike(x) for x in REPORTED.get(said, ())}:
            found[key, "same"] = [f"“{english}” is “{arabic}” here and “{former[1]}” at {former[0]}"]
    return found


def read(folder: Path) -> dict[str, Pair]:
    found: dict[str, Pair] = {}
    for path in sorted(folder.glob("*.en.json")):
        english, other = json.loads(path.read_text(encoding="utf-8")), path.with_name(path.name.replace(".en.", ".ar."))
        arabic = json.loads(other.read_text(encoding="utf-8")) if other.is_file() else {}
        found |= {key: (text, arabic.get(key, "")) for key, text in english.items()}
    return found


def lines(found: dict[tuple[str, str], list[str]], texts: dict[str, Pair]) -> list[str]:
    return [f"{key} ({rule}): {'. '.join(told)}\n    {texts[key][0]}\n    {texts[key][1]}" for (key, rule), told in sorted(found.items())]


# Texts that break a rule for a reason, by key and rule, and words that a page may write itself, by file. An entry that is not needed any more has to go.
EXCEPTIONS = {
    ("correct.own.hint", "developer"): "it shows a sign of HTML, because the person sees such signs in the field",
    ("agents.place.default", "check"): "the name of a folder. In Arabic letters, its path is shown in another order than it has",
    ("settings.js", "سجل"): "an example of a table with words in two languages",
    ("settings.js", "parcel, parcels"): "the same example",
    ("settings.js", "طرد، طرود"): "the same example",
}


# Words that a page writes itself ------------------------------------------------------------------
# These look the same in every language: names of programs, of languages in their own language, and what is printed on keys.
SAME = {"KazProof", "Python", "Git", "Tesseract", "Docker", "English", "العربية", "Tab", "Enter", "Space", "Esc", "Escape", "Ctrl"}
SPEAKS = re.compile(rf"[A-Za-z]{{2,}},? [A-Za-z]{{2,}}|^\W*[A-Z][a-z]{{2,}}\W*$|{LETTER}{{2,}}|\0 [a-z]{{3,}}|[a-z]{{3,}} \0")
CODE = re.compile(r"kazproof [a-z\0-]+.*|<.*|\S*[\w\]][.:#\[]\w\S*( \S+)*", re.S)  # a command, markup, or places of a page such as "fieldset.entry input"
SHOWN = re.compile(r"(?<![\w.])(?:\w+\.)*(?:(?:text|title|head|muted|button|primary|link|to|unseen|field|card)\(|\w+\.say\(|state\([^(),]*,\s*)$")
LABELS = {"aria-label", "placeholder", "title", "alt", "textContent", "label"}
SILENT = {"class", "className", "rel", "href", "style", "id", "data", "pattern", "name"}
QUIET = re.compile(r"(?:\bError|\bconsole\.\w+|\b(?:querySelector|querySelectorAll|closest|matches|includes|startsWith|endsWith|indexOf|split|replace|replaceAll)(?:\?\.)?)\($")

COMMENT = re.compile(r"//[^\n]*|/\*(?:[^*]|\*(?!/))*(?:\*/)?")


def literals(code: str, at: int = 0, inner: bool = False) -> tuple[list[tuple[int, str, str, str]], int]:
    """Every text in a script: its place, its words with a sign for each value in it, the code before it without other texts, and the code right after it."""
    found: list[tuple[int, str, str, str]] = []
    before, depth = "", 0
    while at < len(code):
        sign = code[at]
        if comment := COMMENT.match(code, at):
            at = comment.end()
        elif sign in "\"'`" or sign == "/" and re.search(r"(?:^|[=(,:;!&|?{}\[>]|\breturn)\s*$", before[-20:]):  # a division follows a value
            start, text, at, group = at, "", at + 1, False
            while at < len(code) and (code[at] != sign or group):
                if sign == "`" and code.startswith("${", at):
                    more, at = literals(code, at + 2, True)
                    found += [(where, words_, before + "`" + own, after) for where, words_, own, after in more]
                    text += "\0"
                    continue
                if sign == "/":
                    group = code[at] == "[" or group and code[at] != "]"
                step = 2 if code[at] == "\\" else 1
                text += code[at + step - 1:at + step]
                at += step
            at += 1
            if sign != "/":
                found.append((start, text, before, code[at:at + 8]))
            before += f"'{text}'" if re.fullmatch(r"[\w-]+", text) else "''"
        else:
            depth += (sign == "{") - (sign == "}")
            if inner and depth < 0:
                return found, at + 1
            before, at = before + sign, at + 1
    return found, at


def around(before: str) -> tuple[str, str]:
    """Where a text stands: the code up to the bracket around it, and what stands between the last comma and the text."""
    depth, comma = 0, -1
    for at in range(len(before) - 1, -1, -1):
        sign = before[at]
        if sign in ")]}":
            depth += 1
        elif sign in "([{`" and depth:
            depth -= 1
        elif sign in "([{`;":
            return before[:at + 1], before[max(at, comma) + 1:].strip()
        elif sign == "," and not depth and comma < 0:
            comma = at
    return "", before[comma + 1:].strip()


def bare(code: str) -> list[str]:
    """Words that a page shows without a text of its own, so nobody can translate them."""
    found = []
    for _, text, before, after in sorted(literals(code)[0]):
        said = " ".join(x for x in re.split(r"(\W+)", text) if x not in SAME)
        if CODE.fullmatch(text.strip()) or not re.search(rf"[A-Za-z]{{2}}|{LETTER}{{2}}", said):
            continue
        outer, own = around(before)
        name = re.match(r"(?:.*\.)?'?([\w-]*)'?\s*[:=](?!=)|", own)[1] or (re.search(r"\.setAttribute\('([\w-]+)',[^;]*$", before) or [""] * 2)[1]
        statement = re.split(r";\s*|\n(?=\S)", before)[-1]
        if not (SPEAKS.search(text) or name in LABELS or SHOWN.search(before)):
            continue  # one word in small letters is a name, unless it stands where people read
        if name in SILENT or QUIET.search(outer) or re.search(r"(?:[=!]==?|\bfrom|\bimport)\s*$", before):
            continue  # it is never shown, only for programmers, or compared with something
        if re.match(r"\s*:", after) and not re.search(r"\?[^:]*$", own):
            continue  # it is a name in a list
        if re.search(r"\bconst SAID = ", statement) or re.search(r"\bconst [A-Z_]+ = ", statement) and any(text in x for x in VALUES.values()):
            continue  # it is a sentence or a value of the program
        found.append(re.sub(r"\s+", " ", text.replace("\0", "{}")).strip())
    return found


def texts_of(place: Path) -> Path | None:
    """The folder with texts, given itself, the folder `web` or a whole tree."""
    return next((x for x in (place, place / "texts", place / "src/kazproof/interfaces/window/web/texts") if any(x.glob("*.en.json"))), None)


def look(places: list[str]) -> int:
    """Tell what breaks the rules in other folders. 0: nothing does. 1: something does. 2: there are no texts, so nothing was looked at."""
    sys.stdout.reconfigure(encoding="utf-8")
    ended = 0
    for place in places:
        folder = texts_of(Path(place))
        if folder is None:
            print(f"{place}: no texts there. Name the folder web/texts or a tree that has one.")
            ended = 2
            continue
        texts = read(folder)
        told = lines({at: why for at, why in broken(texts).items() if at not in EXCEPTIONS}, texts)
        pages = sorted(folder.parent.rglob("*.js")) if folder.name == "texts" else []
        told += [f"{path.name} shows words of its own: {text}" for path in pages for text in bare(path.read_text(encoding="utf-8")) if (path.name, text) not in EXCEPTIONS]
        print(*told, f"{folder.as_posix()}: {len(texts)} texts and {len(pages)} scripts, {len(told)} break a rule", sep="\n")
        ended = max(ended, 1 if told else 0)
    return ended
