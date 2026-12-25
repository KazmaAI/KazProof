"""Values and fixed sentences of the program in Arabic. Whatever is not known here stays English, and whoever shows it says so."""
from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
import re

from .document import Inline, Name, Text, visible
from .sentences import ALL, REFUSALS
from .texts import ARABIC_UNITS, SENTENCES, VALUES, amount

_UNITS = {"business day": "workday", "°C": "celsius", "°F": "fahrenheit", "feet": "foot", "inches": "inch"}
_SIGNS = {"": "{}", "at most ": "{} كحد أقصى", "at least ": "{} كحد أدنى", "less than ": "أقل من {}", "more than ": "أكثر من {}", "about ": "نحو {}", "not ": "غير {}"}
_AMOUNT = re.compile(rf"(?P<sign>{'|'.join(x for x in _SIGNS if x)}|)(?P<number>-?\d[\d.,]*)(?: to (?P<high>\d[\d.,]*))?(?: (?P<unit>[A-Za-z°][A-Za-z ]*?))??(?: per (?P<per>[a-z]+))?")
_MOMENT = re.compile(rf"({'|'.join(x for x in _SIGNS if x)}|)“(\d{{4}}-\d\d(?:-\d\d)?|\d\d?:\d\d)”")
_WORDS = {"unlimited": "بلا حد", "not stated": "غير مذكور", "nothing": "لا شيء", "stated": "إثبات", "denied": "نفي", "all": "الكل", "some": "البعض", "only": "حصرًا", "is": "وصف فقط", "none": "لا أحد", "must": "واجب", "must_not": "ممنوع", "should": "مستحسن", "may": "جائز", "can": "ممكن",
          "Monday": "الاثنين", "Tuesday": "الثلاثاء", "Wednesday": "الأربعاء", "Thursday": "الخميس", "Friday": "الجمعة", "Saturday": "السبت", "Sunday": "الأحد", "January": "يناير", "February": "فبراير", "March": "مارس", "April": "أبريل", "May": "مايو", "June": "يونيو",
          "July": "يوليو", "August": "أغسطس", "September": "سبتمبر", "October": "أكتوبر", "November": "نوفمبر", "December": "ديسمبر"}
_ASPECTS = {"value": "القيمة", "currency": "العملة", "polarity": "الإثبات أو النفي", "unit": "الوحدة", "plan": "الباقة", "version": "الإصدار", "quantifier": "الكل أو البعض فقط", "strength": "الوجوب أو الجواز", "condition": "الشرط", "exception": "الاستثناء", "date": "التاريخ",
            "period": "الشهر أو السنة", "clock": "وقت اليوم", "wording": "الصياغة", "rate": "المعدل", "scope": "النطاق", "code": "الأمر أو الاسم",
            "step": "الخطوة", "edition": "الطبعة", "start": "يبدأ في", "statement": "العبارة", "population": "عدد ما جرى إحصاؤه", "reference": "ما يُقارن به", "revision": "الإصدار الذي جرى قياسه", "ended": "آخر يوم", "age": "عمر الرقم"}


def _apart(text: str) -> str:
    """Figures with Latin letters or signs read from left to right, also between Arabic words."""
    return f"\u2066{text}\u2069"


def value(text: str) -> str | None:
    """One value of a comparison, such as `at most 30 days`, or nothing if it has words that are not known."""
    if text in _WORDS:
        return _WORDS[text]
    if " and " in text or ", " in text:
        parts = [value(x) for x in re.split(r" and |, ", text)]
        return None if None in parts else (" و" if " and " in text else "، ").join(x for x in parts if x)
    if moment := _MOMENT.fullmatch(text):
        return _SIGNS[moment[1]].format(_apart(moment[2]))
    found = _AMOUNT.fullmatch(text)
    if found is None:
        return None
    unit, after = found["unit"] or "", found["sign"] in ("less than ", "more than ", "about ", "not ")
    name = _UNITS.get(unit, unit if unit in ARABIC_UNITS else _UNITS.get(unit.removesuffix("s"), unit.removesuffix("s")))
    if unit == "percent":
        said = _apart(f"{found['number']}%")
    elif not unit or re.fullmatch(r"[A-Z]{3}", unit):
        said = text.removeprefix(found["sign"]).partition(" per ")[0].replace(" to ", "–")
        said = _apart(said)
    elif name not in ARABIC_UNITS:
        return None
    else:
        said = f"من {found['number']} إلى {amount(found['high'], name, after=True)}" if found["high"] else amount(found["number"], name, after=after)
    if found["per"]:
        if found["per"] not in ARABIC_UNITS:
            return None
        said += f" لكل {ARABIC_UNITS[found['per']][0]}"
    return _SIGNS[found["sign"]].format(said)


def _language(name: str) -> str | None:
    return next((arabic for english, arabic in VALUES["language"].values() if english == name), None)


def _differs(told: str) -> str | None:
    parts = []
    for piece in told.split("; "):
        found = re.fullmatch(r"(\w+): (.+) instead of (.+)", piece)
        if not found or found[1] not in _ASPECTS or (mine := value(found[2])) is None or (theirs := value(found[3])) is None:
            return None
        parts.append(f"{_ASPECTS[found[1]]}: {mine} بدل {theirs}")
    return "؛ ".join(parts)


def _contrasts(told: str) -> str | None:
    """What two documents say about one thing, such as `value: at most 21 days / at most 25 days`."""
    parts = []
    for piece in told.split("; "):
        found = re.fullmatch(r"(\w+): (.+) / (.+)", piece, re.S)
        if not found or found[1] not in _ASPECTS:
            return None
        absent = found[3].removeprefix("not on ")
        parts.append(f"{_ASPECTS[found[1]]}: {value(found[2]) or _same(found[2])} / {value(found[3]) or (_same(absent) if absent == found[3] else f'غير موجودة في {_same(absent)}')}")
    return "؛ ".join(parts)


def _same(text: str) -> str | None:
    """What a document says keeps its own direction."""
    return f"\u2068{visible(text)}\u2069"


# Each sentence with its blanks, and how each blank is read. A quoted piece of a document stays as it is.
_PATTERNS: tuple[tuple[str, str, tuple[Callable[[str], str | None], ...]], ...] = (
    (r"State “(.+)” in every place, or show why the statement is right\.", "اذكر «{}» في كل المواضع، أو بيّن لماذا العبارة هنا صحيحة.", (_same,)),
    (r"State (.+) in every place, or show why the statement is right\.", "يجب أن يُذكر في كل المواضع: {}. وإلا فبيّن لماذا العبارة صحيحة.", (value,)),
    (r"Correct the statement in every place, or show why it is right\.", "صحّح العبارة في كل المواضع، أو بيّن لماذا هي صحيحة.", ()),
    (r"Decide which of the sources is right\.", "قرر أي المصادر هو الصحيح.", ()),
    (r"Change the product back, or withdraw the promise where it was made\.", "أعد المنتج إلى ما كان عليه، أو اسحب التعهد حيث ورد.", ()),
    (r"Decide what the policy says from now on\.", "قرر ما تنص عليه السياسة من الآن فصاعدًا.", ()),
    (r"Correct the version, or confirm that both say the same\.", "صحّح الترجمة، أو أكّد أن النصين يقولان الشيء نفسه.", ()),
    (r"Correct the page that is wrong, or confirm that both say the same\.", "صحّح الصفحة الخاطئة، أو أكّد أن الصفحتين تقولان الشيء نفسه.", ()),
    (r"(\S.*?) says the same\. Nobody confirmed that both speak of the same thing\.", "يقول {} الشيء نفسه. ولم يؤكد أحد أن العبارتين عن الشيء نفسه.", (_same,)),
    (r"Correct both pages\. Neither says the same as (.+), which decides\.", "صحّح الصفحتين. كلتاهما لا تقول ما يقوله المرجع {}.", (_same,)),
    (r"Correct (.+?)\. (\S.*?) says the same as (.+), which decides\.", "صحّح {}. أما {} فتقول ما يقوله المرجع {}.", (_same,) * 3),
    (r"(\S.*?) does not say the same as (.+), which decides\. Look at both pages\.", "لا تقول {} ما يقوله المرجع {}. اطّلع على الصفحتين.", (_same,) * 2),
    (r"Correct the site so that readers get what was written, publish it and capture it\.", "صحّح الموقع حتى يصل إلى القرّاء ما كُتب، ثم انشره واطلب قراءته من جديد.", ()),
    (r"The site (\S+) shows earlier texts", "يعرض الموقع {} نصوصًا سابقة", (_same,)),
    (r"The written pages changed and the site was not published again\.", "تغيّرت الصفحات المكتوبة ولم يُنشر الموقع من جديد.", ()),
    (r"Publish the site again and capture it\.", "انشر الموقع من جديد، ثم اطلب قراءته.", ()),
    (r"(.+) changed and a version did not follow", "تغيّر {} ولم تتبعه إحدى الترجمات", (_same,)),
    (r"The original of “(.+)” changed later than its version\.", "تغيّر أصل المقطع «{}» بعد ترجمته.", (_same,)),
    (r"Translate the passage again in every language that is named\.", "ترجم المقطع من جديد بكل لغة مذكورة.", ()),
    (r"The (?:passage|sentence|title|heading) “(.+)” says (.+), the ([A-Z]\w+) version says (.+)", "في الأصل «{}»: {}. وفي النسخة {}: {}", (_same, value, _language, value)),
    (r"The (?:passage|sentence|title|heading) “(.+)” says (.+), which the ([A-Z]\w+) version leaves out", "في الأصل «{}»: {}. ولا يُذكر هذا في النسخة {}", (_same, value, _language)),
    (r"The ([A-Z]\w+) version of “(.+)” adds (.+)", "تضيف النسخة {} إلى «{}»: {}", (_language, _same, value)),
    (r"“(.+)” differs in (.+?)", "تختلف هذه العبارة عن «{}» في {}", (_same, _differs)),
    (r"(\S.*?): “(.+)” differs in (.+?)", "{}: «{}». تختلف عنها هذه العبارة في {}", (_same, _same, _differs)),
    (r"([^\s:“”][^:“”]*): stated ([^:;]+?), observed ([^:;]+?)", "{}: تذكر العبارة {}، والموجود فعلًا {}", (_same, value, value)),
    (r"the governing statement says the same: “(.+)”", "تقول عبارة المستند المرجعي الشيء نفسه: «{}»", (_same,)),
    (r"(\S+) lists (\S+) in the groups (\S+) and (\S+)\. It is kept in (\S+)\.", "في الجزء {} من التدقيق، تنتمي الملاحظة {} إلى السببين المشتركين {} و{}. وتبقى لدى {}.", (_same,) * 5),
    (r"a person confirmed that “(.+)” says the same", "أكّد شخص أن العبارة «{}» تقول الشيء نفسه", (_same,)),
)
_KNOWN = [(re.compile(pattern, re.S), said, blanks) for pattern, said, blanks in _PATTERNS]

# Records and their states inside of a sentence. Nobody in front of the window knows their numbers.
RECORDS = {"fix": "هذا التصحيح", "cause": "هذا السبب المشترك", "finding": "هذه الملاحظة", "occ": "هذه العبارة", "claim": "هذه العبارة", "decision": "هذه الإجابة", "baseline": "هذه الحالة", "comparison": "هذا الاختلاف", "evidence": "هذا الدليل", "selector": "هذا الدليل",
           "proposal": "هذا الاقتراح", "packet": "هذا العمل"}
KINDS = {"remediation": "تصحيح", "cause": "سبب مشترك", "finding": "ملاحظة", "occurrence": "عبارة", "claim": "عبارة", "decision": "إجابة", "baseline": "حالة مجمّدة", "comparison": "اختلاف", "evidence": "دليل", "selector": "دليل", "proposal": "اقتراح", "packet": "عمل ينتظر قرارًا"}
STATES = {**{k: v[1] for name in ("cause", "status", "correction") for k, v in VALUES[name].items()}, "accepted": "مقبولة كما هي", "dismissed": "مستبعد", "unanswered": "بلا إجابة", "outdated": "قديم", "answered": "أُجيب عنه"}
_ID = r"[a-z_]+:[A-Za-z0-9][\w.:#/+-]*(?:@\d+)?"


def _kind(text: str) -> str:
    return KINDS.get(text, "شيء آخر")


def _record(text: str) -> str:
    return RECORDS.get(text.partition(":")[0], "هذا")


# What is true at the places of a correction. `app/proving.py` and `app/verifying.py` write these after a number.
RESULTS = {r"places? (?:is|are) right now": "المواضع الصحيحة الآن", r"places? no longer says? it": "المواضع التي لم تعد تقول ذلك", r"places? (?:was|were) changed and (?:is|are) still wrong": "المواضع التي تغيّرت وما زالت خاطئة", r"places? still ha(?:s|ve) the former state": "المواضع الباقية على حالها السابقة",
           r"places? ha(?:s|ve) to follow in the file of claims": "المواضع التي تنتظر تغيير ملف العبارات", r"places? (?:is|are) no longer read": "المواضع التي لم تعد تُقرأ", r"places? rests? on somebody who made the correction": "المواضع التي تستند إلى من كتب التصحيح",
           r"places? (?:was|were) not changed": "المواضع التي لم تتغير", r"places? (?:is|are) not proven": "المواضع غير المثبتة", r"places? ha(?:s|ve) to be read by the verifier": "المواضع التي يجب أن يقرأها من يتحقق", r"places? ha(?:s|ve) no proof that the check finds the mistake": "المواضع التي لم يثبت فيها أن الفحص يجد الخطأ",
           r"findings? about (?:a )?published pages? belongs? to another cause and still has to be settled": "ملاحظات عن صفحات منشورة تنتظر الحسم في سبب مشترك آخر", r"other findings? ha(?:s|ve) the same cause": "ملاحظات أخرى لها السبب المشترك نفسه",
           r"other documents? contradicts? the new words": "مستندات أخرى تخالف الكلمات الجديدة", r"new mistakes? stands? on the corrected pages": "أخطاء جديدة في الصفحات المصحَّحة"}
_RESULT = rf"\d+ (?:{'|'.join(RESULTS)})"
_FOUND = re.compile(rf"(?:(.+?)\. )?({_RESULT}(?:\. {_RESULT})*)\.", re.S)


def _result(text: str) -> str:
    number, _, said = text.partition(" ")
    return f"{next(arabic for english, arabic in RESULTS.items() if re.fullmatch(english, said))}: {number}"


def _verified(text: str) -> str | None:
    """What a person wrote at a verification, and behind it what was found."""
    if not (found := _FOUND.fullmatch(text)):
        return None
    return f"{f'{_quoted(found[1])}. ' if found[1] else ''}تبيّن عند التحقق ما يلي. {'. '.join(map(_result, found[2].split('. ')))}."


def _day(text: str) -> str:
    """As the reports write it: the day, and the minute if it is not the beginning of the day."""
    day, _, hour = text.rstrip("Z").replace("T", " ").partition(" ")
    return _apart(day if hour[:8] in ("", "00:00", "00:00:00") else f"{day} {hour[:5]} UTC")


def _quoted(text: str) -> str:
    return sentence(text, True) or f"\u2068{visible(text)}\u2069"


BLANKS: dict[str, tuple[str, Callable[[str], str]]] = {
    "id": (_ID, _record), "state": ("|".join(map(re.escape, sorted(STATES, key=len, reverse=True))), STATES.__getitem__), "kind": (r"[a-z_]+", _kind), "n": (r"-?\d[\d.,]*", str), "s": (r"[A-Za-z ]*", str),
    "day": (r"\d{4}-\d\d-\d\d(?:[T ][\d:.]+Z?)?", _day), "when": (r"\d{4}-\d\d-\d\d \d\d:\d\d", _day), "told": (r"(?:: .+)?", lambda x: x and f"، والسبب المكتوب: {_same(x[2:])}"), "name": (r"[^\s]+(?:, [^\s]+)*", _quoted), "said": (r".+?", _quoted), "x": (r".*?", _quoted),
    "others": (r"\d+ other places? states?", lambda x: x.partition(" ")[0]),
    "counts": (r"\d+ [a-z]+(?:, \d+ [a-z]+)*", str), "words": (r"(?: in [\d,]+ words)?", str), "because": (r"(?:, because .+)?", lambda x: x and f"، والسبب: {_quoted(x.removeprefix(', because '))}")}
# What a blank can say if the program chooses from a few words. Anything else was written by a person.
CHOICES = {
    "lost": {"resolved": "موجود", "moved": "انتقل إلى مكان آخر", "missing": "لم يُعثر عليه", "ambiguous": "محتمل في أكثر من مكان", "unresolved": "لم يُحدَّد", "inaccessible": "تعذّر الوصول إليه"},
    "part": {"condition": "الشرط", "exception": "الاستثناء"}, "note": {"footnote": "حاشية سفلية", "endnote": "حاشية ختامية"}, "edge": {"header": "رأس الصفحة", "footer": "تذييل الصفحة"},
    "duty": {"removed from": "أُزيل الالتزام من", "changed in": "تغيّر الالتزام في"}, "same": {"The statement was removed, the product is the same": "أُزيلت العبارة ولم يتغير المنتج", "The product is the same as before": "لم يتغير المنتج"},
    "piece": {"the styles, which say how numbers look,": "تنسيقات الأرقام", "the texts of the cells": "نصوص الخلايا", "the numbers of lists": "أرقام القوائم", "the styles, which say what is a heading,": "الأنماط التي تحدد العناوين", "the comments": "التعليقات", "footnotes": "الحواشي السفلية", "endnotes": "الحواشي الختامية"},
}
BLANKS.update({name: ("|".join(map(re.escape, words)), words.__getitem__) for name, words in CHOICES.items()})
OPEN = {"x", "said", "name"}  # What stands there can be anything, also the words of a person.


def loses(english: str, arabic: str) -> bool:
    """Whether the Arabic words leave out something that only this sentence says."""
    return any(kind in OPEN and f"{{{n}}}" not in arabic for n, kind in enumerate(re.findall(r"\{(\w+)\}", english)))


NAMES = {"fix": "correction", "occ": "statement", "claim": "statement", "decision": "answer", "comparison": "difference", "selector": "evidence", "proposal": "suggestion", "packet": "piece of work"}


def nameless(text: str) -> str:
    """An English sentence that says "this correction" instead of the number of the record."""
    kinds = "|".join(RECORDS)
    said = re.sub(rf"(?<![\w:/])({kinds}):(?:[0-9a-f]{{24}}(?:@\d+)?|[A-Za-z0-9][\w.-]*@\d+)(?![\w@])", lambda x: f"this {NAMES.get(x[1], x[1])}", text)
    return said if said[:1] == text[:1] else said[0].upper() + said[1:]  # Otherwise it begins as the program wrote it.


def _compiled(english: str) -> re.Pattern[str]:
    parts = re.split(r"\{(\w+)\}", english)
    return re.compile("".join(f"({BLANKS[x][0]})" if n % 2 else re.escape(x) for n, x in enumerate(parts)), re.S)


# The longest first, so that a sentence with few words of its own never takes one that has more.
@lru_cache(1)
def _all() -> list[tuple[re.Pattern[str], list[Callable[[str], str]], str, bool]]:
    return [(_compiled(x), [BLANKS[k][1] for k in re.findall(r"\{(\w+)\}", x)], said, x in REFUSALS and loses(x, said)) for x, said in sorted(ALL.items(), key=lambda x: -len(re.sub(r"\{\w+\}", "", x[0]))) if "{" in x]


def _fixed(text: str, stored: bool) -> str | None:
    if (said := ALL.get(text)) is not None:
        return said
    for pattern, blanks, said, lossy in _all():
        if not (stored and lossy) and (match := pattern.fullmatch(text)):
            return said.format(*(read(x) for read, x in zip(blanks, match.groups(), strict=True)))
    return None


def _several(text: str, stored: bool) -> str | None:
    """Fixed sentences that follow each other, such as why no rule could write a passage and what is wrong with it."""
    parts = re.split(r"(?<=[.!?]) (?=[A-Z“])", text)
    if len(parts) < 2:
        return None
    said = [sentence(x, stored) for x in parts]
    return None if None in said else " ".join(f"{x.rstrip('.')}." for x in said if x)


@lru_cache(4096)
def sentence(text: str, stored: bool = False) -> str | None:
    """A fixed sentence or a value of the program, or nothing if somebody else wrote it. What is `stored` can be the reason of a person, so it is never read as a refusal that would leave out a part of it."""
    if (found := SENTENCES.get(text) or value(text)) is not None:
        return found
    for pattern, said, blanks in _KNOWN:
        for one in (text, text.removesuffix(".")):
            if match := pattern.fullmatch(one):
                parts = [read(x) for read, x in zip(blanks, match.groups(), strict=True)]
                if None not in parts:
                    return said.format(*parts) + ("" if one == text or said.endswith(".") else ".")
    lower = text[:1].lower() + text[1:]  # Some begin a line, and some stand behind a colon.
    for one in dict.fromkeys((text, lower, text.removesuffix("."), lower.removesuffix("."))):
        if (found := _fixed(one, stored)) is not None:
            return found
    return _contrasts(text) or _verified(text) or _several(text, stored)


def pieces(text: str) -> Text | None:
    """The same for a report, where words of a document are a `Name` and never plain text."""
    said = sentence(text, True)
    if said is None:
        return None
    parts = re.split("[\u2066\u2068]([^\u2069]*)\u2069", said)
    found: list[Inline] = [Name(x) if n % 2 else x for n, x in enumerate(parts) if x]
    return tuple(found)
