"""Values and fixed sentences of the program in Arabic. Whatever is not known here stays English, and whoever shows it says so."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import lru_cache
import re

from .document import Inline, Name, Text, visible
from .explained import EXPLAINED
from .places import inside
from .refused import FIELDS, PROBLEMS, REFUSED
from .sentences import ALL, REFUSALS
from .texts import ARABIC_UNITS, SENTENCES, VALUES, amount

_UNITS = {"business day": "workday", "working hour": "workhour", "°C": "celsius", "°F": "fahrenheit", "feet": "foot", "inches": "inch", "copies": "copy"}
_SIGNS = {"": "{}", "at most ": "{} كحد أقصى", "at least ": "{} كحد أدنى", "less than ": "أقل من {}", "more than ": "أكثر من {}", "about ": "نحو {}", "not ": "غير {}"}
_AMOUNT = re.compile(rf"(?P<sign>{'|'.join(x for x in _SIGNS if x)}|)(?P<number>-?\d[\d.,]*)(?: to (?P<high>\d[\d.,]*))?(?: (?P<unit>[A-Za-z°][A-Za-z ]*?))??(?: per (?P<per>[a-z]+))?")
_MOMENT = re.compile(rf"({'|'.join(x for x in _SIGNS if x)}|)“(\d{{4}}-\d\d(?:-\d\d)?|\d\d?:\d\d)”")
_WORDS = {"unlimited": "بلا حد", "not set": "غير محددة", "not stated": "غير مذكور", "nothing": "لا شيء", "stated": "إثبات", "denied": "نفي", "denied of a part": "نفي في جزء من الجملة", "free of charge": "مجانًا", "half the price": "نصف السعر", "the full price": "السعر كاملًا", "two statements that decide disagree": "عبارتان مرجعيتان لا تتفقان", "all": "الكل", "some": "البعض", "only": "حصرًا", "is": "وصف فقط", "none": "لا أحد", "must": "واجب", "must_not": "ممنوع", "should": "مستحسن", "may": "جائز", "can": "ممكن",
          "Monday": "الاثنين", "Tuesday": "الثلاثاء", "Wednesday": "الأربعاء", "Thursday": "الخميس", "Friday": "الجمعة", "Saturday": "السبت", "Sunday": "الأحد", "January": "يناير", "February": "فبراير", "March": "مارس", "April": "أبريل", "May": "مايو", "June": "يونيو",
          "July": "يوليو", "August": "أغسطس", "September": "سبتمبر", "October": "أكتوبر", "November": "نوفمبر", "December": "ديسمبر"}
_ASPECTS = {"value": "القيمة", "currency": "العملة", "polarity": "الإثبات أو النفي", "unit": "الوحدة", "plan": "الباقة", "version": "الإصدار", "quantifier": "الكل أو البعض فقط", "strength": "الوجوب أو الجواز", "condition": "الشرط", "exception": "الاستثناء", "date": "التاريخ",
            "period": "الشهر أو السنة", "clock": "وقت اليوم", "wording": "الصياغة", "rate": "المعدل", "scope": "النطاق", "code": "الأمر أو الاسم",
            "step": "الخطوة", "edition": "الطبعة", "start": "يبدأ في", "statement": "العبارة", "population": "عدد ما جرى إحصاؤه", "reference": "ما يُقارن به", "revision": "الإصدار الذي جرى قياسه", "ended": "آخر يوم", "over": "انتهت المدة", "notation": "أي الرقمين هو اليوم وأيهما الشهر", "age": "عمر الرقم"}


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
    if side := re.fullmatch(r"(before|until|after|from) (.+)|(.+) (before|after)", text):  # Before a time, or so long before something.
        said = value(side[2] or side[3])
        return said and (f"{ {'before': 'قبل', 'until': 'حتى', 'after': 'بعد', 'from': 'من'}[side[1]]} {said}" if side[1] else f"{said} {'قبل' if side[4] == 'before' else 'بعد'} الموعد")
    if day := re.fullmatch(r"(first|last) day (\d{4}-\d\d-\d\d)", text):
        return f"{'أول' if day[1] == 'first' else 'آخر'} يوم هو {_apart(day[2])}"
    if every := re.fullmatch(r"every (?:(\d+) )?([a-z ]+)", text):
        unit = _UNITS.get(every[2], every[2] if every[1] is None else every[2].removesuffix("s"))
        return f"كل {amount(every[1], unit, after=True) if every[1] else ARABIC_UNITS[unit][0]}" if unit in ARABIC_UNITS else None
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
        if not found or found[1] not in _ASPECTS:
            return None
        parts.append(f"{_ASPECTS[found[1]]}: {_shown(found[2])} بدل {_shown(found[3])}")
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


_LACKS = {"how many were counted": "عدد ما جرى إحصاؤه", "when it was measured": "تاريخ القياس", "what it is compared with": "ما يُقارن به", "which version or environment was measured": "الإصدار أو البيئة التي جرى قياسها",
          "whether the day or the month comes first": "هل يأتي اليوم أولًا أم الشهر"}
# What the program says about a side in its own words. Anything else are the words of a document.
_ASIDE = re.compile(r"not on \S.*|is stated as current|repeats an earlier edition|step \d+(?:, after governing step \d+|: .+)?|not in the steps on \S.*|names no \w+|holds for .+, not for .+", re.S)


def _side(text: str) -> str:
    return value(text) or (sentence(text) if _ASIDE.fullmatch(text) else None) or _shown(text)


def _sides(told: str) -> str | None:
    """What a statement says and what the other side says, such as `value: at most 9 days, governing: at most 7 days`. The reason of a pair in the list is made this way."""
    parts = []
    for piece in re.split(rf"; (?=(?:{'|'.join(_ASPECTS)}): )", told):
        found = re.fullmatch(r"(\w+): (.+), (governing|first): (.+)", piece, re.S)
        if not found or found[1] not in _ASPECTS:
            return None
        parts.append(f"{_ASPECTS[found[1]]}: {_side(found[2])}، {'وفي المستند المرجعي' if found[3] == 'governing' else 'وفي العبارة الأولى'}: {_side(found[4])}")
    return "؛ ".join(parts)


def _lacking(told: str) -> str | None:
    parts = [_LACKS.get(x) for x in told.split(", ")]
    return None if None in parts else "، ".join(x for x in parts if x)


def _same(text: str) -> str:
    """What a document says keeps its own direction."""
    return f"\u2068{visible(text)}\u2069"


def _split(text: str, sign: str) -> list[str]:
    """The pieces between signs that do not stand inside of a quotation."""
    pieces, depth, first = [], 0, 0
    for found in re.finditer(rf"[“”]|{sign}", text, re.S):
        if found[0] in "“”":
            depth = depth + 1 if found[0] == "“" else max(depth - 1, 0)
        elif not depth:
            pieces.append(text[first:found.start()])
            first = found.end()
    return [*pieces, text[first:]]


def _goes_on(text: str) -> bool:
    """Whether another sentence begins in it."""
    return len(_split(text, r"(?<=[^.\s]{2})[.] |(?<=[^.\s])[.] (?=[A-Z“]|\d+ more )")) > 1


def _closed(text: str) -> bool:
    """Whether one quotation holds this and not the end of one and the beginning of the next. Names in a list are quotations of their own."""
    depth = 0
    for sign in re.findall("[“”]", re.sub("”(?:, | and | or | in )“", "", text)):
        depth += 1 if sign == "“" else -1
        if depth < 0:
            return False
    return True


def _quotes(text: str) -> str:
    """Quoted texts, with the words that join them."""
    parts = re.split(r"(?<=”)(, | and | or | in )(?=“)", text)
    joins = {", ": "، ", " and ": " و", " or ": " أو ", " in ": " في "}
    return "".join(joins[x] if n % 2 else f"«{_same(x[1:-1])}»" for n, x in enumerate(parts))


def _shown(text: str) -> str:
    """A value, also one with a word that is not known here, which then stays as it is."""
    if (known := value(text)) is not None:
        return known
    if len(parts := _split(text, "; ")) > 1:
        return "؛ ".join(map(_shown, parts))
    if found := re.fullmatch(r"([^“”]+?|“.*”)(?: if ([^“”]+?))?(?: from ([^“”]+))?", text, re.S):
        if found[2] or found[3]:
            return _shown(found[1]) + (f" إذا كان {_apart(found[2].replace(' is not ', ' ≠ ').replace(' is ', ' = '))}" if found[2] else "") + (f" من {_same(found[3])}" if found[3] else "")
    sign = next((x for x in _SIGNS if x and text.startswith(x)), "")
    rest = text.removeprefix(sign)
    if re.fullmatch(r"“.*”", rest, re.S):
        return _SIGNS[sign].format(_quotes(rest))
    if len(parts := _split(rest, ", | and ")) > 1 and all(value(x) or x.startswith("“") for x in parts):
        return _SIGNS[sign].format("، ".join(map(_shown, parts)))
    return _SIGNS[sign].format(_same(rest))


def _valued(text: str) -> bool:
    """Whether this can be a value. What a person writes there has several words and no figure."""
    return " " not in text or text[0] in "{[(“" or "“" in text or any(x.isdigit() for x in text) or value(text) is not None or all(" " not in x for x in re.split(", | and ", text))


def _listed(text: str) -> str:
    """Names one after the other. How many more there are stands at the end."""
    names, _, more = text.partition(" and ") if re.search(r" and \d+ more$", text) else (text, "", "")
    return "، ".join(_same(x) for x in _split(names, ", ")) + (f"، وعدد غيرها: {_apart(more.split(' ')[0])}" if more else "")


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
    (r"Add to (.+?) what (.+?) says\. (.+)", "أضف إلى {} ما تقوله الصفحة {}. {}", (_same,) * 3),
    (r"Correct (.+?)\. (\S.*?) says the same as (.+), which decides\.", "صحّح {}. أما {} فتقول ما يقوله المرجع {}.", (_same,) * 3),
    (r"(\S.*?) does not say the same as (.+), which decides\. Look at both pages\.", "لا تقول {} ما يقوله المرجع {}. اطّلع على الصفحتين.", (_same,) * 2),
    (r"(\S.*?) says the same as (.+), which decides\. Look at both pages\.", "تقول {} ما يقوله المرجع {}. اطّلع على الصفحتين.", (_same,) * 2),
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
    (r"([^\s:“”](?:(?![.;,] )[^:“”])*): stated ([^:;]+?), observed ([^:;]+?)", "{}: تذكر العبارة {}، والموجود فعلًا {}", (_same, value, value)),
    (r"(\w+: .+, (?:governing|first): .+)", "{}", (_sides,)),
    (r"does not say ((?:how|when|what|which|whether) .+)", "لا تذكر العبارة: {}", (_lacking,)),
    (r"rests on (\d{4}-\d\d-\d\d), allowed is (.+)", "تستند العبارة إلى رقم من {}، والمسموح به: {}", (_same, value)),
    (r"it ended on (\d{4}-\d\d-\d\d) and reads as current", "انتهت مدة العبارة في {}، وما زالت تبدو سارية", (_same,)),
    (r"the page ended on (\d{4}-\d\d-\d\d) and reads as current", "انتهت مدة الصفحة في {}، وما زالت تبدو سارية", (_same,)),
    (r"holds for (\w+) (.+), not for (.+)", "ينطبق على {}: {}، ولا ينطبق على: {}", (lambda x: _ASPECTS.get(x) or _same(x), _same, _same)),
    (r"the governing statement says the same: “(.+)”", "تقول عبارة المستند المرجعي الشيء نفسه: «{}»", (_same,)),
    (r"--map names (\S+), which this earlier audit does not use\.", "حُدّد مصدر للاسم {}، ولا يستخدمه هذا التدقيق السابق.", (_same,)),
    (r"(\S+) lists (\S+) in the groups (\S+) and (\S+)\. It is kept in (\S+)\.", "في الجزء {} من التدقيق، تنتمي الملاحظة {} إلى السببين المشتركين {} و{}. وتبقى لدى {}.", (_same,) * 5),
    (r"a person confirmed that “(.+)” says the same", "أكّد شخص أن العبارة «{}» تقول الشيء نفسه", (_same,)),
)
_KNOWN = [(re.compile(pattern, re.S), said, blanks) for pattern, said, blanks in _PATTERNS]

# Records and their states inside of a sentence. Nobody in front of the window knows their numbers.
RECORDS = {"fix": "هذا التصحيح", "cause": "هذا السبب المشترك", "finding": "هذه الملاحظة", "occ": "هذه العبارة", "claim": "هذه العبارة", "decision": "هذه الإجابة", "baseline": "هذه الحالة", "comparison": "هذا الاختلاف", "evidence": "هذا الدليل", "selector": "هذا الدليل",
           "proposal": "هذا الاقتراح", "packet": "هذا العمل"}
KINDS = {"remediation": "تصحيح", "cause": "سبب مشترك", "finding": "ملاحظة", "occurrence": "عبارة", "claim": "عبارة", "decision": "إجابة", "baseline": "حالة مجمّدة", "comparison": "اختلاف", "evidence": "دليل", "selector": "دليل", "proposal": "اقتراح", "packet": "عمل ينتظر قرارًا"}
STATES = {**{k: v[1] for name in ("cause", "status", "correction") for k, v in VALUES[name].items()}, "merged": "دُمج في سبب مشترك آخر", "split": "قُسّم", "accepted": "مقبولة كما هي", "dismissed": "مستبعد", "unanswered": "بلا إجابة", "outdated": "قديم", "answered": "أُجيب عنه"}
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
_FOUND = re.compile(rf"(?:(.+?)\. )??({_RESULT}(?:\. {_RESULT})*)\.", re.S)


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
    return sentence(text, True) or _same(text)


BETWEEN = r", (?!it has \d)| and (?=\d+ more changes)"  # what stands between the changes of one passage


def _tongue(text: str) -> str:
    """A language by its English name or its tag."""
    name, _, region = text.partition(" (")
    said = _language(name) or (VALUES["language"][name][1] if name in VALUES["language"] else _apart(name))
    return f"{said} ({_apart(region.rstrip(')'))})" if region else said


MEANT = ("question", "verdict", "correction", "kept", "status", "relation", "standing", "disposition")


def _meant(text: str) -> str:
    """A word of the program for a question, an answer or a state."""
    return next((VALUES[x][text][1] for x in MEANT if text in VALUES.get(x, {})), None) or _WORDY.get(text) or _apart(text)


_WORDY = {"new": "جديدة", "changed": "تغيّرت", "removed": "أُزيلت", "clean": "معتمدة ولا شيء مفتوح", "exceptions": "معتمدة مع استثناءات", "provisional": "معتمدة مؤقتًا", "number": "رقم", "date": "تاريخ", "path": "مسار", "text": "نص", "flag": "خيار بلا قيمة", "an integer": "عدد صحيح", "boolean": "\u2066true / false\u2069", "integer": "عدد صحيح", "object": "عنصر له حقول مسماة", "array": "قائمة", "string": "نص",
          "checkable": "يمكن فحصها", "procedure": "تعليمات", "narrative": "شرح", "example": "مثال", "unclassified": "غير مصنّفة", "unclear": "غير واضح", "translation": "ترجمة", "copy": "نسخة", "variant": "صياغة أخرى"}


def _titled(text: str) -> str:
    """What a page tells browsers and search engines about itself."""
    name, _, engines = text.removeprefix("the ").partition(" for ")
    said = {"title": "عنوان الصفحة", "description": "وصف الصفحة"}.get(name) or f"الحقل {_apart(name)}"
    return f"{said} لمحركات البحث" if engines else said


def _screens(text: str) -> str:
    """Where a passage is not seen."""
    if text == "in print":
        return "عند الطباعة"
    if text.startswith("when "):
        return f"عندما ينطبق هذا الشرط: {_apart(text.removeprefix('when '))}"
    parts = []
    for one in text.split(" and "):
        low, high = re.search(r"from ([\d.]+)", one), re.search(r"to ([\d.]+)", one)
        wide = f"من {low[1]} إلى {high[1]}" if low and high else f"{low[1]} أو أكثر" if low else f"حتى {high[1]}" if high else ""
        parts.append(f"على شاشات عرضها {wide} بكسل" if wide else _same(one))
    return " و".join(parts)


def _wrong(text: str) -> str:
    """The lines of an earlier audit that cannot be read, each with what is wrong there."""
    found = []
    for line in filter(str.strip, map(str.lstrip, text.splitlines())):
        if more := re.fullmatch(r"and (\d+) more", line):
            found.append(f"وعدد غيرها: {more[1]}")
            continue
        where, _, told = line.partition(" ")
        said = _among(told, which="problems") or _same(told)
        found.append(f"{_apart(where)}: {said}" if told else _same(line))
    return "؛ ".join(found)


def _spot(text: str) -> str:
    """A place in a file, as `kazproof read` names it."""
    return inside(re.sub(r"\Aline (?=\d+\Z)", ":", text), "ar") or _same(text)


BLANKS: dict[str, tuple[str, Callable[[str], str]]] = {
    "id": (_ID, _record), "state": ("|".join(map(re.escape, sorted(STATES, key=len, reverse=True))), STATES.__getitem__), "kind": (r"[a-z_]+", _kind), "n": (r"-?\d[\d.,]*", str), "s": (r"[A-Za-z ]*", str),
    "day": (r"\d{4}-\d\d-\d\d(?:[T ][\d:.]+Z?)?", _day), "when": (r"\d{4}-\d\d-\d\d \d\d:\d\d", _day), "told": (r"(?:: .+)?", lambda x: x and f"، والسبب المكتوب: {_same(x[2:])}"), "name": (r"[^\s]+(?:, [^\s]+)*", _quoted), "said": (r".+?", _quoted), "x": (r".*?", _quoted),
    "others": (r"\d+ other places? states?", lambda x: x.partition(" ")[0]),
    "counts": (r"\d+ [a-z]+(?:, \d+ [a-z]+)*", str), "words": (r"(?: in [\d,]+ words)?", str), "because": (r"(?:, because .+)?", lambda x: x and f"، والسبب: {_quoted(x.removeprefix(', because '))}")}
THINGS = {"passage": "المقطع", "sentence": "الجملة", "title": "العنوان", "heading": "العنوان", "example": "المثال", "table row": "صف الجدول", "label": "التسمية", "caption": "التعليق", "cell": "الخلية", "description": "الوصف", "summary": "الملخص", "text": "النص"}
# What a blank can say if the program chooses from a few words. Anything else was written by a person.
CHOICES = {
    "lost": {"resolved": "موجود", "moved": "انتقل إلى مكان آخر", "missing": "لم يُعثر عليه", "ambiguous": "محتمل في أكثر من مكان", "unresolved": "لم يُحدَّد", "inaccessible": "تعذّر الوصول إليه"},
    "part": {"condition": "الشرط", "exception": "الاستثناء"}, "note": {"footnote": "حاشية سفلية", "endnote": "حاشية ختامية"}, "edge": {"header": "رأس الصفحة", "footer": "تذييل الصفحة"},
    "duty": {"removed from": "أُزيل الالتزام من", "changed in": "تغيّر الالتزام في"}, "same": {"The statement was removed, the product is the same": "أُزيلت العبارة ولم يتغير المنتج", "The product is the same as before": "لم يتغير المنتج"},
    "outcome": {"passed": "نجح", "failed": "لم ينجح", "skipped": "لم يُنفَّذ", "error": "توقف بسبب خطأ", "measured": "قاس قيمة"}, "lacking": {"date": "التاريخ", "revision": "النسخة", "date and revision": "التاريخ والنسخة"},
    "dimension": {"product": "المنتج", "plan": "الباقة", "version": "الإصدار", "edition": "الطبعة", "region": "المنطقة", "jurisdiction": "البلد الذي يسري قانونه", "language": "اللغة", "audience": "الفئة", "tenant": "العميل", "platform": "النظام"},
    "status": {"captured": "قُرئ", "binary": "محتواه ليس نصًا", "link": "مجرد رابط", "too_large": "أكبر من الحد", "unreadable": "تعذّرت قراءته", "changed_while_reading": "تغيّر أثناء القراءة", "submodule": "مستودع Git آخر", "pointer": "مؤشر إلى ملف كبير", "denied": "قراءته غير مسموحة", "unavailable": "غير متاح", "absent": "غير موجود"},
    "pairing": {"site": "الموقع", "translation": "الترجمة"}, "pairkind": {"page": "صفحة", "catalog": "نصوص برنامج"}, "state_": {"a draft": "مسودة", "an archive": "نسخة قديمة محفوظة", "replaced or archived": "مستبدل أو محفوظ كنسخة قديمة"}, "size": {"largest": "أكبر قيمة", "smallest": "أصغر قيمة"}, "takes": {"no value": "لا قيمة", "a number": "رقمًا"},
    "required": {"required": "إلزامي", "optional": "اختياري"}, "duty_": {"recommendation": "توصية", "possibility": "جائزًا"}, "isare": {"is": "", "are": ""}, "itthem": {"it": "", "them": ""}, "howmany": {"no": "لا شيء", "several places for": "أكثر من واحد"},
    "notice": {"warning": "التحذير", "danger": "التنبيه من الخطر", "caution": "التنبيه", "important": "التنبيه المهم", "alert": "التنبيه العاجل", "critical": "التنبيه الحرج", "error": "تنبيه الخطأ", "attention": "لفت الانتباه", "tip": "نصيحة", "hint": "تلميح", "info": "معلومة", "note": "تعليق", "success": "رسالة نجاح"},
    "gained": {"The row": "الصف", "The column": "العمود", "The table": "الجدول", "The heading": "العنوان", "The passage": "المقطع", "the passage": "المقطع", "the heading": "العنوان"}, "program": {"asks a model": "يسأل نموذجًا", "recognizes text": "يتعرّف على النص", "reads another system": "يقرأ من نظام آخر"},
    "catalog": {"missing": "غير موجودة", "marked as unfinished, so programs show the original": "مذكورة على أنها غير مكتملة، فتعرض البرامج الأصل", "without an original": "بلا أصل", "given twice, and programs use only one of them": "مكررة، ولا تستخدم البرامج إلا واحدًا منها"},
    "piece": {"the styles, which say how numbers look,": "تنسيقات الأرقام", "the texts of the cells": "نصوص الخلايا", "the numbers of lists": "أرقام القوائم", "the styles, which say what is a heading,": "الأنماط التي تحدد العناوين", "the comments": "التعليقات", "footnotes": "الحواشي السفلية", "endnotes": "الحواشي الختامية"},
}
BLANKS.update({name: ("|".join(map(re.escape, sorted(words, key=len, reverse=True))), words.__getitem__) for name, words in CHOICES.items()})
BLANKS.update({
    "at": (r"[^\s“”]+", _apart), "both": (r".+?", lambda x: " و".join(map(_apart, x.split(" and ")))), "command": (r"[\w.-]+(?: [\w.<>*:-]+)*", _apart), "path": (r".+?", _same), "spot": (r".+?", _spot), "quoted": (r"“.*?”", _quotes), "value": (r".+?", _shown), "list": (r".+?", _listed), "changes": (r".+?", _same), "order": (r".+?", lambda x: " ثم ".join(map(_apart, x.split(" before ")))),
    "language": (r"[^\s“”:,]+(?: [A-Z][^\s“”:,]*)*(?: \([^()]*\))?", _tongue), "word": ("|".join(map(re.escape, sorted({"{}", *_WORDY, *(k for x in MEANT for k in VALUES.get(x, {}))}, key=len, reverse=True))), _meant), "unit": (r"[A-Za-z ]+?", lambda x: ARABIC_UNITS[x][0] if x in ARABIC_UNITS else "النسبة المئوية" if x == "percent" else _apart(x)), "meta": (r"(?:the )?[\w:.-]+(?: for search engines)?", _titled),
    "thing": (rf"(?:The|the) (?:{'|'.join(THINGS)}|[\w:]+_\w+|\w+:\w+|linkTitle)|[^“”]{{1,80}}: the text", lambda x: THINGS.get(x[4:]) or (f"الحقل {_apart(x[4:])}" if ": the text" not in x else f"النص {_same(x.removesuffix(': the text'))}")),
    "screens": (r"in print|(?:on screens|when) .+?", _screens), "also": (r"(?:, .+?)?", lambda x: x and f"، {_quoted(x[2:])}"), "problems": (r".*", _wrong),
})
OPEN = {"x", "said", "name", "at", "command", "both", "path", "spot", "quoted", "value", "list", "changes", "order", "language", "word", "unit", "meta", "also", "problems"}  # What stands there can be anything, also the words of a person.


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


@dataclass(frozen=True)
class _About:
    """Where a sentence stands, which tells who can have written it."""

    stored: bool  # a person can have written it as a reason
    place: str = ""  # what stands before it, such as a file or a command
    loose: bool = False  # a piece without words stays English inside of the others. First every other way to read it is tried.


@dataclass(frozen=True)
class _Pattern:
    pieces: tuple[str, ...]  # the words between the blanks, also where nothing stands
    fixed: tuple[str, ...]  # those that say something, which are looked for first
    regex: re.Pattern[str]
    blanks: tuple[str, ...]
    said: str
    lossy: bool  # leaves out something that only this sentence says
    vague: tuple[int, ...]  # blanks that take only a name, or a sentence of the program, in a stored reason, because the sentence has few words of its own
    bare: tuple[int, ...]  # blanks that end with their sentence, because they do not stand in quotation marks
    program: bool  # about a command or an option, which reads like a sentence of a person if nothing stands before it
    sure: bool  # nobody but the program begins like this, so what follows is about a program or a file too

    def read(self, text: str, about: _About) -> str | None:
        stored, place = about.stored, about.place
        at = 0
        for part in self.fixed:
            if (at := text.find(part, at) + 1) == 0:
                return None
        if stored and self.lossy or not (match := self.regex.fullmatch(text)) or stored and any(self.blanks[n] != "said" and not _named(match[n + 1], place) for n in self.vague):
            return None
        if any(match[n + 1].endswith(".") and not match[n + 1].endswith("..") or _goes_on(match[n + 1]) or (n == 0 or self.blanks[n] != "value") and len(_split(match[n + 1], ": ")) > 1 for n in self.bare):
            return None
        if stored and (self.blanks[0] in ("at", "value", "path") and match[1].casefold() in ("it", "this", "that", "everything", "nothing") or self.blanks[0] == "command" and match[1].casefold().partition(" ")[0] in _LINKING):  # A person speaks like this.
            return None
        if stored and self.program and not re.search(r"\A[-<]|[._/()]", match[1]) and not re.search(r"[./:<-]", place) or any(k == "value" and not _valued(x) for k, x in zip(self.blanks, match.groups(), strict=True)):
            return None
        if any(not _closed(x if k == "path" else x[1:-1]) for n, (k, x) in enumerate(zip(self.blanks, match.groups(), strict=True)) if k == "quoted" or k == "path" and n not in self.bare):
            return None
        inside, parts = _About(True, place or ("program:" if self.sure else ""), about.loose), []
        for n, (kind, x) in enumerate(zip(self.blanks, match.groups(), strict=True)):
            if kind == "changes":
                known = [_one(y, inside) or (_same(y) if about.loose else None) for y in _split(x, BETWEEN)]
                said = None if None in known else "، ".join(filter(None, known))
            else:
                said = (_one(x, inside) or _several(x, inside) or (_same(x) if about.loose and not (stored and n in self.vague) else None)) if kind == "said" else BLANKS[kind][1](x)
            if said is None:
                return None
            parts.append(said)
        return _filled(self.said, parts)


_LINKING = ("for", "here", "that", "which", "to", "in", "with", "yet", "now", "this", "left", "of", "and", "or", "as", "at", "on")  # `There is no program for this` names none.
_SIGN = re.compile("[\u2066-\u2069]")


def _named(text: str, place: str) -> bool:
    """Whether this can be the name of a file, a source or a setting. `It is a draft` is what a person writes."""
    return "/" in text and not re.search("[“”]|, ", text) or " " not in text and re.search(r"[\W\d_]", text + place) is not None


PERSONAL = {"{path} verified the correction by {path}. {said}", "The earlier audit said: {said}", "The model cannot tell. {said}", "The earlier audit cannot be confirmed. {said}", "The verifier read it. {said}"}  # A person, a model or another tool goes on.


def _filled(said: str, parts: list[str]) -> str:
    """The Arabic words with what stands in the blanks. A blank inside of an isolated piece needs no signs of its own, and a full stop never stands twice."""
    def put(found: re.Match[str]) -> str:
        if found[1] is not None:
            return _apart(re.sub(r"[{](\d+)[}]", lambda x: _SIGN.sub("", parts[int(x[1])]), found[1]))
        text = parts[int(found[2])]
        return text.rstrip(".") + found[3] if found[3] else text
    return re.sub(r"\u2066([^\u2069]*)\u2069|[{](\d+)[}]([.:،؛]?)", put, said)


# The longest first, so that a sentence with few words of its own never takes one that has more.
@lru_cache(16)
def _patterns(which: str) -> list[_Pattern]:
    found = []
    for english, said in {"all": ALL, "fields": FIELDS, "problems": PROBLEMS}[which].items():
        if "{" not in english:
            continue
        pieces, blanks = re.split(r"\{\w+\}", english), tuple(re.findall(r"\{(\w+)\}", english))
        short = len(re.findall("[A-Za-z]", "".join(pieces))) < 15 and (english in EXPLAINED or english in REFUSED)
        vague = tuple(n for n, k in enumerate(blanks) if short and (k in ("x", "path") or english in REFUSED and k in ("at", "said")) and not pieces[n].endswith(("“", "`")))
        found.append(_Pattern(tuple(pieces), tuple(filter(None, pieces)), _compiled(english), blanks, said, (english in REFUSALS or english in REFUSED) and loses(english, said), vague,
                              tuple(n for n, k in enumerate(blanks) if k in ("path", "value", "list", "order", "at", "command", "language", "changes") and not pieces[n].endswith(("“", "`"))),
                              blanks[0] in ("at", "command") and not pieces[0] and english in EXPLAINED and len(re.findall("[A-Za-z]", "".join(pieces))) < 24, (english in EXPLAINED or english in REFUSED or english in REFUSALS) and english not in PERSONAL))
    return sorted(found, key=lambda x: -sum(map(len, x.fixed)))


_LETTERS = re.compile("[A-Za-z]+")


@lru_cache(16)
def _index(which: str) -> tuple[dict[str, list[int]], list[int]]:
    """The sentences by a word that each of them always has, and those without one. A long text of a person would otherwise be compared with every sentence, many times."""
    known: dict[str, list[int]] = {}
    rest: list[int] = []
    for number, one in enumerate(_patterns(which)):
        whole = [x[0] for n, piece in enumerate(one.pieces) for x in _LETTERS.finditer(piece) if (x.start() or n == 0) and (x.end() < len(piece) or n == len(one.pieces) - 1)]  # A letter beside a blank can belong to a longer word.
        known.setdefault(max(whole, key=len), []).append(number) if whole else rest.append(number)
    return known, rest


def _among(text: str, about: _About = _About(False, loose=True), which: str = "all") -> str | None:
    if (said := {"all": ALL, "fields": FIELDS, "problems": PROBLEMS}[which].get(text)) is not None:
        return said
    patterns, (known, rest) = _patterns(which), _index(which)
    numbers = sorted({*rest, *(n for word in set(_LETTERS.findall(text)) for n in known.get(word, ()))})  # The longest sentence still comes first.
    return next((x for n in numbers if (x := patterns[n].read(text, about)) is not None), None)


def _fixed(text: str, about: _About) -> str | None:
    """Some sentences begin a line, and some stand behind a colon."""
    ways = [end for one in dict.fromkeys((text, text[:1].lower() + text[1:], text[:1].upper() + text[1:])) for end in dict.fromkeys((one, one.removesuffix(".")))]
    found = next((ALL[x] for x in ways if x in ALL), None) or next((said for x in ways if (said := _among(x, about)) is not None), None)
    return f"{found}." if found and text.endswith(".") and not found.endswith((".", "؟")) else found


def _field(text: str, stored: bool) -> str | None:
    """What a setting, a value or a line of a file has to hold, behind its name. A name can stand in another one."""
    name, _, told = text.partition(" ")
    if not told or name and not re.fullmatch(r"[\w@+-]+(?:[.:][\w@+-]+|\[\d+\])*:?", name):
        return None
    sure = re.search(r"[.\[]", name) is not None or name in ("", "JSON")
    if stored and not sure and not told.startswith("expected ") or (said := _among(told, which="fields") or ((_field(told, stored) or _among(told)) if sure else None)) is None:
        return None
    return f"\u2066{visible(name.rstrip(':'))}\u2069: {said}" if name else said


_BEGINNINGS = {x.partition(": {")[0] for x in ALL if ": {" in x}  # These are no places.


def _placed(text: str, about: _About) -> str | None:
    """A place, a name or a text of a program, and behind it what is said about it. Only a whole sentence counts there, because a person writes `my answer: 5 days` too."""
    place, sign, told = text.partition(": ")
    if not sign or place in _BEGINNINGS or re.search(r"“|[.;!?] ", place) or len(place) > 300 or len(told.split()) < 3 or value(told.removesuffix(".")) is not None or (said := _one(told, replace(about, place=f"{about.place}: {place}" if about.place else place))) is None:
        return None
    return f"{ {'new': 'الجديد', 'no longer': 'لم يعد قائمًا'}.get(place) or _same(place)}: {said}"


def _clauses(text: str, about: _About) -> str | None:
    parts = _split(text, "; ")
    said = [_one(x, about) for x in parts] if len(parts) > 1 else [None]
    return None if None in said else "؛ ".join(x.removesuffix(".") for x in said if x) + ("." if text.endswith(".") else "")


def _several(text: str, about: _About) -> str | None:
    """Sentences that follow each other, such as why no rule could write a passage and what is wrong with it. The fewest pieces win, because some of them hold a full stop."""
    parts = _split(text, r"(?<=[.!?]) ")
    if not 1 < len(parts) <= 24:
        return None
    best: list[list[str] | None] = [[]]
    for end in range(1, len(parts) + 1):
        ways = [[*best[k], said] for k in range(end) if best[k] is not None and (k, end) != (0, len(parts)) and (said := _one(" ".join(parts[k:end]), about)) is not None]
        best.append(min(ways, key=len, default=None))
    return None if best[-1] is None else " ".join(f"{x.rstrip('.')}." for x in best[-1])


@lru_cache(4096)
def sentence(text: str, stored: bool = False) -> str | None:
    """A fixed sentence or a value of the program, or nothing if somebody else wrote it. What is `stored` can be the reason of a person, so it is never read as a refusal that would leave out a part of it."""
    strict, loose = _About(stored), _About(stored, loose=True)
    return _one(text, strict) or _several(text, strict) or _one(text, loose) or _several(text, loose)


@lru_cache(4096)
def _one(text: str, about: _About) -> str | None:
    if (found := SENTENCES.get(text) or value(text)) is not None:
        return found
    for pattern, said, blanks in _KNOWN:
        for one in dict.fromkeys((text.removesuffix("."), text)):
            if (match := pattern.fullmatch(one)) and all(_closed(match[n]) and (one[match.start(n) - 1:match.start(n)] == "“" or not _goes_on(match[n])) for n in range(1, match.re.groups + 1)):
                parts = [read(x) for read, x in zip(blanks, match.groups(), strict=True)]
                if None not in parts:
                    return said.format(*parts) + ("" if one == text or said.endswith(".") else ".")
    if "; " in text and text.removesuffix(".") not in ALL and (found := _clauses(text, about)):
        return found
    return _fixed(text, about) or _contrasts(text) or _verified(text) or _field(text, about.stored) or _placed(text, about)


def pieces(text: str) -> Text | None:
    """The same for a report, where words of a document are a `Name` and never plain text."""
    said = sentence(text, True)
    if said is None:
        return None
    parts = re.split("[\u2066\u2068]([^\u2069]*)\u2069", said)
    found: list[Inline] = [Name(x) if n % 2 else x for n, x in enumerate(parts) if x]
    return tuple(found)
