"""Split a page into statements that can be checked one by one. Every readable block receives a disposition.

Rules only recognize what a language pack describes. What they cannot classify stays visible as `unclassified`.
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from itertools import accumulate
import re

from . import commands
from .documents import VERSION as DOCUMENTS
from .languages import Language, folded, language, supported
from .quantities import PRICE, Fact, facts, label, rhythms
from .regions import PROSE, Block, Document
from .text import squash

VERSION = f"8.{DOCUMENTS}.{commands.VERSION}"
LONGEST = 4000  # characters of one sentence, longer ones are kept whole and stay unclassified
_SPACE, _STEP = re.compile(r"\s*"), re.compile(r"\s*\d{1,3}")
_END = re.compile(r"(?<![.!?؟。！？])[.!?؟。！？]+[\"'\u201d\u2019\u00bb)\]]*(?=\s|$)")
_OPEN = {"(": ")", "[": "]", "«": "»", "\u201c": "\u201d", '"': '"'}
_NUMBERED = re.compile(r"[^\W\d_][^:=\d]*\s\d[\d.]*")  # a heading that ends with a bare number
_TOKEN = re.compile(r"[^\W_](?:[^\W_]|['\u2019\u0300-\u036f\u064b-\u065f\u0670](?=\w)|[\u064b-\u065f\u0670])*")
_IDENT = re.compile(r"[A-Z]{0,5}-?\d")
_COUNTED = re.compile(r"\d\s?$")
_UNIT = re.compile(r"[\u00b0\u00ba\d][ \u00a0]?[A-Z]$")  # `8 °C`, `5 V` and `10 A`, where the letter is no name
_CODE = re.compile(r"(?<![\w-])--?[A-Za-z][\w-]*|\b[a-z][a-z0-9]*(?:[._][a-z0-9]+)+\b|\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b")
_YES = {"yes", "no", "نعم", "لا"}
INTERFACE = ("label", "alt", "caption", "title", "description")


@dataclass(frozen=True)
class Statement:
    form: str
    text: str  # as a reader sees it, white space collapsed
    start: int  # exact source range
    end: int
    disposition: str = "unclassified"
    why: str = ""
    context: tuple[str, ...] = ()  # headings, table labels and introductions that qualify the text
    headings: int = 0  # how many entries of the context are headings
    modality: str = "is"
    polarity: str = "positive"
    quantifier: str | None = None
    conditions: tuple[str, ...] = ()
    exceptions: tuple[str, ...] = ()
    order: int | None = None
    group: int | None = None  # list or table that the statement belongs to
    language: str = "en"
    codes: tuple[str, ...] = ()
    subject: str = ""  # words of the sentence that a part shares and does not repeat
    since: str | None = None  # first day on which the sentence says it applies
    until: str | None = None  # first day on which it no longer applies
    parts: tuple[Statement, ...] = ()

    @property
    def leaves(self) -> tuple[Statement, ...]:
        return self.parts or (self,)

    @property
    def facts(self) -> list[Fact]:
        return facts(self.text, self.language)


@dataclass(frozen=True)
class Region:
    """A block without statements, and the reason."""

    form: str
    start: int
    end: int
    disposition: str  # context, example, link, excluded, unsupported or malformed
    detail: str = ""
    place: str = ""  # if the file has no lines, and the region no text that could tell where it is


@dataclass
class Reading:
    statements: list[Statement] = field(default_factory=list)
    regions: list[Region] = field(default_factory=list)


class _Clause:
    """A sentence or a part of it with folded text for the patterns and protected spans."""

    def __init__(self, text: str, pack: Language, protected: Iterable[tuple[int, int]] = ()):
        self.text, self.pack = text, pack
        self.plain, self.places = folded(text)
        hidden = bytearray(len(text) + 1)
        for start, end in protected:
            hidden[start:end] = b"\x01" * (end - start)
        for start, end in _enclosed(text):
            hidden[start:end] = b"\x01" * (end - start)
        self.hidden = hidden
        self.masked = "".join("\0" if hidden[self.places[i]] else c for i, c in enumerate(self.plain))

    def find(self, pattern: str) -> Iterator[tuple[int, int]]:
        """Ranges in the original text, outside of quotes, code and brackets."""
        for found in re.finditer(pattern, self.masked):
            if found.end() > found.start():
                yield self.places[found.start()], self.places[found.end() - 1] + 1

    def part(self, start: int, end: int) -> _Clause:
        """The same text and protection, only shorter. A word inside code is no verb."""
        result = _Clause(self.text[start:end], self.pack)
        result.hidden[:end - start] = self.hidden[start:end]
        result.masked = "".join("\0" if result.hidden[result.places[i]] else c for i, c in enumerate(result.plain))
        return result

    @property
    def named(self) -> bool:
        """It starts with code or a quoted name, which is the subject."""
        return self.masked.lstrip().startswith("\0")

    def words(self) -> list[str]:
        return [folded(w)[0] for w in _TOKEN.findall("".join(" " if self.hidden[i] else c for i, c in enumerate(self.text)))]


def _enclosed(text: str) -> Iterator[tuple[int, int]]:
    at = 0
    while at < len(text):
        close = _OPEN.get(text[at])
        end = text.find(close, at + 1) if close else -1
        if end > at:
            yield at, end + 1
            at = end
        at += 1


def _before(text: str, at: int) -> str:
    """The word that ends here, or at the end of the line above. The rest of the text is not looked at, because a long one has many."""
    end = at - 1 if text[at - 1:at] == "\n" else at
    first = end
    while first and (text[first - 1].isalnum() or text[first - 1] in "_."):
        first -= 1
    return text[first:end]


def _titled(text: str, start: int, dot: int, behind: int, pack: Language) -> bool:
    """The word before this full stop is a title, and a name follows. A name is no instruction."""
    word = _TOKEN.match(text, behind)
    return word is not None and folded(word[0])[0] not in pack.imperatives and re.search(pack.title, f"{text[max(start, dot - 80):dot].strip()}. {text[behind:behind + 2]}") is not None


def sentences(text: str, pack: Language, protected: Iterable[tuple[int, int]] = ()) -> list[tuple[int, int]]:
    """Ranges of the sentences. Abbreviations, numbers and code do not end one."""
    inside = sorted(protected)
    begins, ends = [a for a, _ in inside], [*accumulate((b for _, b in inside), max)]

    def behind_code(at: int) -> int:
        """Where the code around this place ends, or the place itself."""
        index = bisect_right(begins, at)
        return max(at, ends[index - 1]) if index else at
    result, start = [], 0
    for found in _END.finditer(text):
        first = behind_code(found.start())
        if first >= found.end() or text[first] not in ".!?؟。！？":
            continue  # A mark behind code that ends with one of its own still counts.
        behind = _SPACE.match(text, found.end()).end()
        after = text[behind:behind + 1]
        code = behind_code(behind) > behind  # A sentence can start with a setting in small letters.
        if text[first] == ".":
            word = _before(text, first)
            name = folded(word)[0] if word else ""
            numbered = name in pack.counted and _IDENT.match(text, behind) and not _COUNTED.search(text, max(0, first - len(word) - 2), first - len(word))
            if name in pack.abbreviations or numbered or _titled(text, start, first, behind, pack) or len(name) == 1 and name.isalpha() and word.isupper() and not _UNIT.search(text, max(0, first - 4), first) or name and not name.isascii() and re.fullmatch(r"(?:[^\W\d_]\.)+[^\W\d_]", name) or after.islower() and not code:
                if after:
                    continue
            if _STEP.fullmatch(text, start, first) and after:
                continue  # The number of a step.
        result.append((start, found.end()))
        start = found.end()
    result.append((start, len(text)))
    trimmed = []
    for a, b in result:
        a += len(text[a:b]) - len(text[a:b].lstrip())
        b -= len(text[a:b]) - len(text[a:b].rstrip())
        if a < b and re.search(r"\w", text[a:b]):
            trimmed.append((a, b))
    return trimmed


def _within(ranges: Iterable[tuple[int, int]]) -> Callable[[int, int], list[tuple[int, int]]]:
    """Gives those that lie in a part of the text, counted from its beginning and in the order of `ranges`. Looking at all of them for every sentence would take minutes on a page with many."""
    known = sorted((start, number, end) for number, (start, end) in enumerate(ranges))
    begins = [x[0] for x in known]

    def found(first: int, last: int) -> list[tuple[int, int]]:
        some = sorted((number, start, end) for start, number, end in known[bisect_left(begins, first):bisect_right(begins, last)] if end <= last)
        return [(start - first, end - first) for _, start, end in some]
    return found


def _verbal(clause: _Clause) -> int | None:
    """Index of the first word that can be a finite verb."""
    words = clause.words()
    return next((i for i in range(len(words)) if _finite(words, i, clause.pack)), None)


def _finite(words: list[str], at: int, pack: Language) -> bool:
    """`may` is no verb in `May 2027`."""
    word = words[at]
    if word in pack.months and any(w[0].isdigit() for w in (*words[max(at - 1, 0):at], *words[at + 1:at + 2])):
        return False
    return pack.has(pack.verbs, word) or re.fullmatch(pack.verb, word) is not None


def _named(words: list[str], pack: Language) -> int:
    """Length of a subject that starts like an instruction, as in `Search and change reports can…`. Zero if there is none."""
    until = next((i for i, w in enumerate(words[:9]) if i and w in pack.auxiliaries), 0)
    if not until or words[0] not in pack.imperatives or any(pack.stem(w) in pack.stop and not re.fullmatch(pack.separator, f" {w} ") for w in words[1:until]):
        return 0
    return until


def _qualifiers(clause: _Clause) -> tuple[list[tuple[int, int, str]], int]:
    """Condition and exception phrases with their range, and where the main clause starts."""
    pack, text = clause.pack, clause.text
    marks = sorted([(a, b, "exception") for a, b in clause.find(pack.exceptions) if not re.match(pack.denying, text[a:])] + [(a, b, "condition") for a, b in clause.find(pack.conditions)])
    commas = [i for i, c in enumerate(text) if c in ",،؛;" and not clause.hidden[i] and not (text[i - 1:i].isdigit() and text[i + 1:i + 2].isdigit())]
    stated, begins = facts(text, pack.tag), label(text, pack.tag)

    def bounds_value(start: int, end: int) -> bool:
        """`after 30 days` and `30 days before the end` belong to a value."""
        return re.match(pack.limits, folded(text[start:])[0]) is not None and any(
            f.start >= start and len(text[end:f.start].split()) <= 1 or f.end <= start and not text[f.end:start].strip() for f in stated)
    marks = [m for m in marks if (m[2] == "exception" or not bounds_value(*m[:2])) and not any(f.start <= m[0] < f.end and (f.unit == PRICE or f.kind == "clock") for f in stated)]  # `Without charge` and `بعد الظهر` are values.
    found: list[tuple[int, int, str]] = []
    lead = 0
    for start, end, kind in marks:
        if found and start < found[-1][1]:
            continue
        stop = next((c for c in commas if c > end), len(text))
        following = next((a for a, _, _ in marks if a > end and a < stop), None)
        if following is not None and text[end:following].strip():
            stop = following
        if text[begins:start].strip() and _verbal(_Clause(text[:start], pack)) is None:  # The main verb may follow behind the phrase.
            words = [(m.start(), folded(m[0])[0]) for m in _TOKEN.finditer(text, end, stop)]
            plain = [w for _, w in words]
            thing = re.fullmatch(pack.names_thing, folded(text[start:end])[0]) is not None and plain[:1] != ["ان"]
            own = next((i for i, w in enumerate(plain) if w in pack.auxiliaries), -1) if plain[:1] and plain[0] in pack.subjects else -1  # `Where it is forbidden` has a verb of its own, and only the next one is the main verb.
            thing |= own >= 0
            stop = next((at for i, (at, word) in enumerate(words) if i > (own + 1 if own >= 0 else 0) and (word in pack.auxiliaries or thing and _finite(plain, i, pack) and not re.search(pack.noun, f"{plain[i - 1]} {word} {(plain[i + 1:] or [''])[0]}"))), stop)
            at = next((i for i, (x, _) in enumerate(words) if x == stop), 0)
            if thing and at > 1 and re.fullmatch(pack.negation, plain[at - 1]):  # In `دون حجز لا يمكن الدخول` the denial belongs to the verb.
                stop = words[at - 1][0]
        answer: object = None
        plain, places = folded(text[end:stop])
        if kind == "condition" and (answer := next((m for m in re.finditer(pack.answer, plain) if plain[:m.start()].strip()), None)):
            stop = end + places[answer.start()]
        if answer is None and kind == "condition" and pack.resumes and not text[begins:start].strip(" ,،") and text[stop:stop + 1] not in (",", "،", ";", "؛") and (again := pack.resumes(folded(text[start:end])[0], plain)):
            answer, stop = True, end + places[again]  # In `If you are late you cannot enter` the whole sentence was a condition, and it agreed with `you can enter`.
        body = text[start:stop].rstrip(" .!;؛،,")
        if pack.joint and not pack.prefixes:  # The word before another phrase, as in `as long as we are open and without an appointment`.
            body = body.removesuffix(f" {pack.joint}")
        if len(body.split()) < 2:
            continue
        families = [{f.family for f in facts(x, pack.tag) if f.unit} for x in (text[:start], body)]
        if families[0] & families[1] and re.match(pack.separator, " " + folded(text[start:])[0]):
            continue  # `Basic keeps 30 days while Pro keeps 60 days` compares two values.
        found.append((start, start + len(body), kind))
        if not text[begins:start].strip(" ,،") and stop < len(text) and (text[stop] in ",،" or answer):
            lead = stop + (text[stop] in ",،")
    return found, lead


def _signals(clause: _Clause) -> tuple[str, str, str | None]:
    """Modality, polarity and quantifier of the words outside conditions and exceptions."""
    pack = clause.pack
    plain = re.sub(pack.neutral, lambda m: "\0" * len(m[0]), clause.masked)
    for start, end in pack.relatives(plain) if pack.relatives else ():
        for pattern in (next((p for p, name in pack.modality if name == "must_not"), r"(?!)"), pack.negation):  # What the clause demands stays, because it often says the rule: `a code that you must enter`.
            plain = plain[:start] + re.sub(pattern, lambda m: "\0" * len(m[0]), plain[start:end]) + plain[end:]
    for pattern in (pack.unlimited, *(p for p, _ in pack.bounds)):  # `must not exceed 10` is an obligation with an upper bound.
        plain = re.sub(rf"(?<!\w)(?:{pattern})(?!\w)", lambda m: "\0" * len(m[0]), plain)
    for phrase, _ in pack.comparators:
        plain = plain.replace(phrase, "\0" * len(phrase)) if " " in phrase else plain
    modality = next((name for pattern, name in pack.modality if re.search(pattern, plain)), "is")
    if modality == "is" and re.search(pack.prohibition, plain.strip()):
        modality = "must_not"
    negative = modality == "must_not" or re.search(pack.negation, plain) is not None or re.search(pack.abstains, plain) is not None
    quantifier = next((name for pattern, name in pack.quantifiers if re.search(pattern, plain)), None)
    return modality, "negative" if negative else "positive", quantifier


def _without(clause: _Clause, spans: Iterable[tuple[int, int]]) -> _Clause:
    text = clause.text
    for start, end in spans:
        text = text[:start] + " " * (end - start) + text[end:]
    return _Clause(text, clause.pack, [(i, i + 1) for i in range(len(text)) if clause.hidden[i]])


def _subject(earlier: str, pack: Language, part: _Clause) -> str:
    """`Members can` for `Members can export reports and delete drafts`, up to the verb that the part replaces."""
    words = [(m.start(), m.end(), folded(m[0])[0]) for m in _TOKEN.finditer(earlier)]
    own = part.words()[:1]
    for index, (start, end, word) in enumerate(words):
        if index and (pack.has(pack.verbs, word) or re.fullmatch(pack.verb, word)):
            if word not in pack.auxiliaries and any(w in pack.auxiliaries for _, _, w in words[index + 1:index + 3]):
                continue  # `Every export is logged`, where `export` is a noun.
            keep = word in pack.auxiliaries and not (own and own[0] in pack.auxiliaries)
            return squash(earlier[:end if keep else start])
    return ""


def _measure(earlier: Statement, part: _Clause) -> str:
    """`Files are kept for` for the second part of `Files are kept for 14 days on Basic and 90 days on Team`."""
    values = [f for f in facts(part.text, part.pack.tag) if f.kind == "number" and f.unit]
    if not values or part.text[:values[0].start].strip():
        return ""
    before = next((f for f in facts(earlier.text, part.pack.tag) if f.kind == "number" and f.unit and f.family == values[0].family), None)
    return squash(f"{earlier.subject} {earlier.text[:before.start]}") if before else ""


def _segments(clause: _Clause, start: int, end: int, phrases: list[tuple[int, int, str]]) -> list[tuple[int, int]]:
    """Independent assertions inside the main clause. When in doubt, the clause stays whole."""
    pack, text = clause.pack, clause.text
    ranges = [f for f in facts(text, pack.tag) if f.high is not None]  # `Between 2 °C and 8 °C` is one value.
    cuts = [(a, b) for a, b in clause.find(pack.separator) if start < a and b < end and not any(a < x < b or x < a < y for x, y, _ in phrases) and not any(f.start < a < f.end for f in ranges)
            and not (text[a:b].strip() == "," and text[a - 1].isdigit() and text[b].isdigit())]
    pieces, at = [], start
    for a, b in cuts:
        pieces.append((at, a))
        at = b
    pieces.append((at, end))
    subject = _named(_Clause(text[start:end], pack).words(), pack)

    def verbal(clause: _Clause) -> int | None:
        """Like `_verbal`, without words that are more likely nouns here."""
        words = clause.words()
        return next((i for i, w in enumerate(words) if _finite(words, i, pack)
                     and not (i and re.search(pack.noun, f"{words[i - 1]} {w} {(words[i + 1:] or [''])[0]}"))), None)

    joined = [a > 0 and re.fullmatch(r"\s*[,،]\s*", text[pieces[i - 1][1]:a]) is not None for i, (a, _) in enumerate(pieces)]
    listed = {i for i, (a, _) in enumerate(pieces) if a > start and len(_Clause(text[start:a], pack).words()) < subject}  # Pieces of an enumeration such as `paths, release rules, pins and writes`.
    for i in range(1, len(pieces)):
        if joined[i] and i not in listed and not re.match(pack.contrast, folded(text[slice(*pieces[i])])[0].strip()):
            last = next((j for j in range(i, len(pieces)) if not joined[j]), len(pieces) - 1)
            run = range(i, last + 1)
            if any(verbal(clause.part(*pieces[j])) is None for j in run) and not any(
                    f.kind == "number" and f.unit for j in run for f in facts(text[slice(*pieces[j])], pack.tag)):
                listed.update(run)
    kept, spoken = [pieces[0]], False
    for number, (a, b) in enumerate(pieces[1:], 1):
        if number in listed:
            kept[-1] = (kept[-1][0], b)
            continue
        first, last = kept[-1]
        left, right = clause.part(first, last), clause.part(a, b)
        if number == 1 and joined[1] and re.match(pack.fronted, left.plain.strip()):
            kept[-1], spoken = (first, b), True
            continue
        if joined[number] and re.match(pack.measures.basis, right.plain.strip()):  # `, measured in July` tells how the first part is known.
            kept[-1] = (first, b)
            continue
        verb, own = verbal(left), verbal(right)
        if own == 0 and right.named:
            own = 1
        if verb is not None and own == 0 and re.search(pack.apart, f"{left.words()[verb]} {right.words()[0]}"):
            own = None
        values = [{f.family for f in facts(x.text, pack.tag) if f.kind == "number" and f.unit} for x in (left, right)]
        split = False
        if verb is not None and own is not None:
            words = left.words()
            started = pack.verb_first and not right.named and pack.has(pack.verbs, (right.words() or [""])[0])
            if own > 0 or started:
                split = True
            else:  # The subject is shared. Without an object of its own, the left side shares that too.
                split = len(words) - verb > (2 if _signals(left)[0] != "is" else 1) and len(right.words()) > 1
        spoken = spoken or verb is not None
        if values[0] & values[1] and spoken:
            split = True
        if pack.nominal and re.match(pack.contrast, right.plain.strip()) and min(len(left.words()), len(right.words())) > 2:
            split = True
        if split:
            kept.append((a, b))
        else:
            kept[-1] = (first, b)
    return kept


def _day(value: str, *, after: bool = False) -> str:
    """First day of a date, month or year, or the day behind it."""
    parts = [int(p) for p in value.split("-")]
    first = date(*parts, *[1] * (3 - len(parts)))
    if after:
        year, month = (first.year + (len(parts) == 1), 1) if len(parts) == 1 else (first.year + first.month // 12, first.month % 12 + 1)
        first = first + timedelta(days=1) if len(parts) == 3 else date(year, month, 1)
    return first.isoformat()


def window(text: str, tag: str) -> tuple[str | None, str | None]:
    """The interval in which a sentence says that it applies. `From 1 July 2027, exports are kept for 14 days.`

    Only a phrase at the start or end of a sentence limits all of it. An end date such as `until 30 June` is included.
    """
    pack = language(tag)
    phrases: list[tuple[int, int, str, str]] = []
    for fact in facts(text, tag):
        if fact.kind not in ("date", "period") or fact.ambiguous:
            continue
        before = folded(text[:fact.start])[0].rstrip()
        for name, pattern in (("since", pack.since), ("until", pack.until), ("before", pack.before)):
            if (found := re.search(rf"(?:^|(?<=[\s(]))(?:{pattern})", before)) and not re.search(pack.attached, before[:found.start()].rstrip()):
                phrases.append((folded(text)[1][found.start()], fact.end, name, str(fact.value)))
                break
        else:
            if phrases and phrases[-1][2] == "since" and re.fullmatch(r"\s*(?:to|-|\u2013|\u0627\u0644\u064a)\s*", folded(text[phrases[-1][1]:fact.start])[0]):
                phrases.append((phrases[-1][1], fact.end, "until", str(fact.value)))
    runs: list[list[tuple[int, int, str, str]]] = []
    for item in phrases:  # `from 1 July until 31 December` is one phrase.
        if runs and not text[runs[-1][-1][1]:item[0]].strip(" ,،"):
            runs[-1].append(item)
        else:
            runs.append([item])
    since = until = None
    for run in runs:
        rest = text[run[-1][1]:].strip()
        if rest.strip(" .!)؛;") and (text[:run[0][0]].strip(" (") or not re.match(r"[,،]|\w{3,}", rest)):
            continue
        for _, _, name, value in run:
            if name == "since":
                since = _day(value)
            else:
                until = _day(value, after=name == "until")
    return (since, until) if not (since and until and since >= until) else (None, None)


def _standing(clause: _Clause) -> tuple[str, str] | None:
    """What a sentence tells instead of a rule of today: how something was, a plan, an example or the words of others."""
    pack, plain, masked = clause.pack, clause.plain.strip(), clause.masked.strip()
    if re.search(pack.shows, plain):
        return "example", "an example"
    if (quoted := re.search("[\"\u201c\u00ab]", plain)) and re.search(pack.repeats, plain[:quoted.start()]):
        return "narrative", "quotes others"
    if re.search(pack.plans, masked):
        return "narrative", "a plan"
    marks, alone, now = pack.former
    if (past := re.search(alone, masked)) or re.search(marks, masked) and re.search(pack.was, masked):
        present = re.search(now, masked)
        if present is None or past and not any(present.start() <= bisect_left(clause.places, f.start) for f in facts(clause.text, pack.tag)):  # `The price was $20 and is now $24` still tells the price.
            return "narrative", "tells how it was"
    return None


def _classify(clause: _Clause, form: str, *, ordered: bool, verb: int | None, signals: tuple[str, str, str | None], qualified: bool,
              values: bool, codes: bool, lead: str) -> tuple[str, str]:
    pack, text = clause.pack, clause.text
    plain = clause.plain.strip()
    words = clause.words()
    if text.rstrip(" \"'\u201d\u00bb)").endswith(("?", "؟")):
        return "narrative", "a question"
    if re.search(pack.narrative, plain):
        return "narrative", "a greeting, a reference or a description of the page"
    first = re.sub(pack.sequence, "", plain).split(" ")[0].strip("\0.,:،")
    if re.search(pack.prohibition, plain) or first in pack.imperatives and not _named(words, pack) and (len(words) > 1 or codes or "\0" in clause.masked):
        return "procedure", "an instruction"
    strong = values or signals != ("is", "positive", None) or qualified
    if form in INTERFACE:
        return ("checkable", "a value or rule in interface text") if values or signals[0] != "is" or signals[1] == "negative" else ("narrative", "interface or image text")
    if ordered and verb is None:
        return "procedure", "a numbered step"
    if strong or codes and verb is not None:
        return "checkable", "a value, rule, condition or setting"
    content = {pack.stem(w) for w in words} - pack.stop
    if verb is not None and (len(content) > 1 or lead):
        return "checkable", "a statement of fact"
    if form == "cell":
        return "checkable", "a table entry"
    if pack.nominal and len(words) > 1 and form in ("paragraph", "list_item", "footnote") and text.rstrip(" \"'\u201d\u00bb)").endswith("."):
        return "checkable", "a statement of fact"
    if lead:
        introduction = _Clause(lead, pack)
        if folded(lead)[0].split(" ")[0] in pack.imperatives:
            return "procedure", "an option of a step"
        if _verbal(introduction) is not None or len(introduction.words()) > 1:
            return "checkable", "completes the introduction of its list"
    return "unclassified", "no rule recognizes a statement"


def analyse(text: str, tag: str, *, form: str = "paragraph", protected: Iterable[tuple[int, int]] = (), ordered: bool = False, lead: str = "") -> Statement:
    """Meaning of one sentence. Positions are relative to `text`."""
    pack = language(tag)
    protected = [*protected]
    codes = tuple(dict.fromkeys([text[a:b].strip() for a, b in protected] + [m[0] for m in _CODE.finditer(text)]))
    base = Statement(form, squash(text), 0, len(text), language=tag, codes=codes)
    if not supported(tag):
        return replace(base, why=f"there is no language pack for {tag}")
    if len(text) > LONGEST:
        return replace(base, why="the sentence is too long for the rules")
    clause = _Clause(text, pack, protected)
    phrases, start = _qualifiers(clause)
    end = len(text.rstrip(" .!;؛"))
    main = _without(clause, [(a, b) for a, b, _ in phrases])
    signals, verb = _signals(main), _verbal(main)
    if verb is None and not signals[2] and phrases and not start:  # A fragment such as "Except on Sundays."
        verb = _verbal(clause)
    disposition, why = _standing(clause) or _classify(clause if not start else main, form, ordered=ordered, verb=verb, signals=signals, qualified=bool(phrases),
                                 values=any(f.kind != "version" for f in facts(text, tag)) or form not in INTERFACE and bool(rhythms(text, tag)), codes=bool(codes), lead=lead)
    conditions = tuple(squash(text[a:b]) for a, b, kind in phrases if kind == "condition")
    exceptions = tuple(squash(text[a:b]) for a, b, kind in phrases if kind == "exception")
    if disposition in ("narrative", "example"):
        return replace(base, disposition=disposition, why=why)
    since, until = window(text, tag)
    whole = replace(base, disposition=disposition, why=why, modality=signals[0], polarity=signals[1], quantifier=signals[2],
                    conditions=conditions, exceptions=exceptions, since=since, until=until)
    if disposition != "checkable" or form in INTERFACE:
        return whole
    # A phrase in front, or one behind the last comma, applies to every part.
    shared = [(a, b, k) for a, b, k in phrases if b <= start or text[:a].rstrip().endswith((",", "،")) and not text[b:].strip(" .!")]
    stop = min([len(text[:a].rstrip(" ,،")) for a, b, _ in shared if b > start] or [end])
    parts = []
    spans = _segments(_without(clause, [(a, b) for a, b, _ in shared]), start, stop, [x for x in phrases if x not in shared])
    if len(spans) < 2:
        return whole
    previous: Statement | None = None
    for a, b in spans:
        a += len(text[a:b]) - len(text[a:b].lstrip())
        piece = _Clause(text[a:b], pack, [(x - a, y - a) for x, y in protected if a <= x and y <= b])
        own, _ = _qualifiers(piece)
        inner = _without(piece, [(x, y) for x, y, _ in own])
        mood = _signals(inner)
        spoken = inner.words()
        own_subject = len(spoken) > 1 and spoken[0] not in pack.auxiliaries and spoken[1] in pack.auxiliaries  # `reports must be kept`
        shares = previous is not None and _verbal(inner) == 0 and not pack.verb_first and not inner.named and not own_subject
        if previous is not None and _verbal(inner) in (0, None) and not pack.verb_first and not inner.named:  # The subject and its modal verb are shared.
            mood = (previous.modality if mood[0] == "is" else mood[0], "negative" if previous.modality == "must_not" else mood[1], mood[2] or
                    (previous.quantifier if previous.quantifier == "only" else None)) if _verbal(inner) == 0 else mood
        lead_in = _measure(previous, piece) if previous is not None and _verbal(inner) is None else ""
        if lead_in:
            mood = previous.modality, previous.polarity, previous.quantifier
        part = Statement(form, squash(text[a:b]), a, b, "checkable", "one assertion of a longer sentence", since=since, until=until,
                         subject=_subject(text[parts[0].start:parts[0].end] if not parts[-1].subject else parts[-1].subject + " " + parts[-1].text, pack, inner) if shares else lead_in, modality=mood[0], polarity=mood[1],
                         quantifier=mood[2], language=tag, codes=tuple(c for c in codes if c in text[a:b]),
                         conditions=tuple(squash(text[x:y]) for x, y, k in shared if k == "condition") + tuple(squash(piece.text[x:y]) for x, y, k in own if k == "condition"),
                         exceptions=tuple(squash(piece.text[x:y]) for x, y, k in own if k == "exception") + tuple(squash(text[x:y]) for x, y, k in shared if k == "exception"))
        parts.append(part)
        previous = part
    return replace(whole, parts=tuple(parts))


def _tag(block: Block, tag: str) -> str:
    own = str(block.attrs.get("language") or "")
    return own if own and block.form != "metadata" else tag


def extract(document: Document, tag: str) -> Reading:
    """All statements and the disposition of every other block, in reading order."""
    reading = Reading()
    leads: dict[int, str] = {}
    items: dict[int, str] = {}
    captions = {b.attrs["table"]: squash(b.text) for b in document.blocks if b.form == "caption" and "table" in b.attrs}
    before = question = ""
    for block in document.blocks:
        form, attrs = block.form, block.attrs
        if block.status != "parsed":
            reading.regions.append(Region(form, block.start, block.end, block.status, block.detail))
            continue
        if form == "code" and (examples := commands.examples(block.text, str(attrs.get("info") or ""))):
            context = (*block.heading, *([s] if (s := attrs.get("summary")) else []))
            for number, line in enumerate(examples):
                start, end = block.source(line.start, line.end)
                reading.statements.append(Statement("command", line.shown, start, end, "example", "a command in an example", tuple(context), len(block.heading),
                                                    order=number + 1 if len(examples) > 1 else None, language=tag))
            continue
        if form not in PROSE or not block.text.strip():
            kind = "example" if form == "code" else "link" if form == "link" else "context" if form in ("metadata", "value") else "excluded"
            detail = "has no text" if form in PROSE else ""
            reading.regions.append(Region(form, block.start, block.end, "context" if attrs.get("missing") else kind, "the image has no description" if attrs.get("missing") else detail))
            continue
        here, shown = _tag(block, tag), squash(block.text)
        pack = language(here)
        context = [*block.heading]
        headings, lead = len(context), ""
        if summary := attrs.get("summary"):
            if summary != shown:
                context.append(summary)
        if term := attrs.get("term"):
            context.append(term)
        if form == "list_item":
            place = attrs.get("list")
            if place not in leads:
                outer = items.get(attrs.get("within")) if attrs.get("within") is not None else before
                leads[place] = outer if outer and outer.rstrip().endswith((":", "：")) else ""
            lead = leads[place]
            items[attrs.get("item", block.start)] = shown
            if lead:
                context.append(lead)
        if form == "cell":
            row, column = attrs.get("row_name", ""), attrs.get("column_name", "")
            if attrs.get("header") or row == shown and column != "" and attrs.get("row"):
                reading.regions.append(Region(form, block.start, block.end, "context", "labels a table"))
                continue
            context += [x for x in (captions.get(attrs.get("table")), row, column) if x]
        if form in ("heading", "title"):
            probe = analyse(shown, here, form=form)
            verb = _verbal(_Clause(shown, pack))
            nameless = verb is not None and (verb > 0 or pack.verb_first)  # It says something. In `Returns in 2027` or `Help 3` the first word only looks like a verb.
            dated = probe.facts and all(f.kind in ("date", "period") for f in probe.facts)
            numbered = len(probe.facts) == 1 and (one := probe.facts[0]).operator == "eq" and (one.kind == "number" and one.unit is None or one.kind == "version" and len(shown[:one.start].split()) == 1) and _NUMBERED.fullmatch(shown)
            if probe.disposition != "checkable" or (dated or numbered) and not nameless or not (probe.facts or probe.polarity == "negative" or probe.modality != "is") or probe.why == "a table entry":
                reading.regions.append(Region(form, block.start, block.end, "context", "heading" if form == "heading" else "page title"))
                question = shown if shown.endswith(("?", "؟")) else ""
                before = ""
                continue
        found_here = sentences(block.text, pack, block.codes)
        if not found_here:
            reading.regions.append(Region(form, block.start, block.end, "excluded", "has no words"))
        codes = _within(block.codes)
        illustrated = False
        for a, b in found_here:
            sentence = block.text[a:b]
            extra = [question] if question and folded(re.match(r"\W*(\w*)", sentence)[1])[0] in _YES and question not in context else []
            found = analyse(sentence, here, form=form, protected=codes(a, b),
                            ordered=bool(attrs.get("ordered")), lead=lead)
            if illustrated or found.disposition == "example":  # An example goes on until its paragraph ends.
                illustrated, found = True, replace(found, disposition="example", why="an example", parts=())
            if attrs.get("area") == "navigation" or attrs.get("area") == "footer" and found.why in ("a statement of fact", "no rule recognizes a statement"):
                found = replace(found, disposition="narrative", why=f"page {attrs['area']}", parts=())
            common = dict(context=tuple([*context, *extra]), headings=headings, order=attrs.get("ordinal"), group=attrs.get("list", attrs.get("table")))
            start, end = block.source(a, b)
            parts = []
            for part in found.parts:
                first, last = block.source(a + part.start, a + part.end)
                parts.append(replace(part, start=first, end=last, **common))
            reading.statements.append(replace(found, start=start, end=end, parts=tuple(parts), **common))
            question = squash(sentence) if sentence.rstrip().endswith(("?", "؟")) else ""
        before = shown
    reading.regions += [Region(p.form, p.start, p.end, p.status, p.detail, str(p.attrs.get("place", ""))) for p in document.problems]
    reading.regions += [Region("text", a, b, "unsupported", "no reader accounts for this text") for a, b in document.unread()]
    return reading
