"""How Excel shows a stored number: the formats for numbers, dates, times and fractions.

The rules were asked from Excel itself. What is not certain is said to be so, and then the stored value counts.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Context, Decimal
from functools import lru_cache
import math
import re

LONGEST = 255  # characters of a format, as in Excel
LAST_DAY = 2_958_465  # 31 December 9999
_EXACT = Context(prec=2000, Emax=5000, Emin=-5000)
_FIFTEEN = Context(prec=15, rounding=ROUND_HALF_UP, Emax=2000, Emin=-2000)

BUILT_IN = {0: "General", 1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00", 9: "0%", 10: "0.00%", 11: "0.00E+00", 12: "# ?/?", 13: "# ??/??", 14: "[$-F800]", 15: "d-mmm-yy", 16: "d-mmm", 17: "mmm-yy", 18: "h:mm AM/PM", 19: "h:mm:ss AM/PM",
            20: "h:mm", 21: "h:mm:ss", 22: "[$-F800]yyyy h:mm", 37: "#,##0_);(#,##0)", 38: "#,##0_);[Red](#,##0)", 39: "#,##0.00_);(#,##0.00)", 40: "#,##0.00_);[Red](#,##0.00)", 41: '_(* #,##0_);_(* (#,##0);_(* "-"_);_(@_)',
            43: '_(* #,##0.00_);_(* (#,##0.00);_(* "-"??_);_(@_)', 45: "mm:ss", 46: "[h]:mm:ss", 47: "mm:ss.0", 48: "##0.0E+0", 49: "@"}

_MONTHS = "January February March April May June July August September October November December".split()
_DAYS = "Sunday Monday Tuesday Wednesday Thursday Friday Saturday".split()


@dataclass(frozen=True)
class _Names:
    months: list[str]
    short: list[str]
    days: list[str]
    brief: list[str]
    noon: tuple[str, str] = ("AM", "PM")


def _names(months: str, short: str, days: str, brief: str, noon: str = "AM PM") -> _Names:
    split = lambda text: [x.replace("~", "\u00a0") for x in text.split()]  # noqa: E731
    before, after = noon.split()
    return _Names(split(months), split(short or months), split(days), split(brief or days), (before, after))


_ENGLISH = _Names(_MONTHS, [x[:3] for x in _MONTHS], _DAYS, [x[:3] for x in _DAYS])
_ARABIC_DAYS = "\u0627\u0644\u0623\u062d\u062f \u0627\u0644\u0625\u062b\u0646\u064a\u0646 \u0627\u0644\u062b\u0644\u0627\u062b\u0627\u0621 \u0627\u0644\u0623\u0631\u0628\u0639\u0627\u0621 \u0627\u0644\u062e\u0645\u064a\u0633 \u0627\u0644\u062c\u0645\u0639\u0629 \u0627\u0644\u0633\u0628\u062a"
_GULF = _names("\u064a\u0646\u0627\u064a\u0631 \u0641\u0628\u0631\u0627\u064a\u0631 \u0645\u0627\u0631\u0633 \u0623\u0628\u0631\u064a\u0644 \u0645\u0627\u064a\u0648 \u064a\u0648\u0646\u064a\u0648 \u064a\u0648\u0644\u064a\u0648 \u0623\u063a\u0633\u0637\u0633 \u0633\u0628\u062a\u0645\u0628\u0631 \u0623\u0643\u062a\u0648\u0628\u0631 \u0646\u0648\u0641\u0645\u0628\u0631 \u062f\u064a\u0633\u0645\u0628\u0631",
               "", _ARABIC_DAYS, "", "\u0635 \u0645")
_LEVANT = _names("\u0643\u0627\u0646\u0648\u0646~\u0627\u0644\u062b\u0627\u0646\u064a \u0634\u0628\u0627\u0637 \u0622\u0630\u0627\u0631 \u0646\u064a\u0633\u0627\u0646 \u0623\u064a\u0627\u0631 \u062d\u0632\u064a\u0631\u0627\u0646 \u062a\u0645\u0648\u0632 \u0622\u0628 \u0623\u064a\u0644\u0648\u0644 \u062a\u0634\u0631\u064a\u0646~\u0627\u0644\u0623\u0648\u0644 \u062a\u0634\u0631\u064a\u0646~\u0627\u0644\u062b\u0627\u0646\u064a \u0643\u0627\u0646\u0648\u0646~\u0627\u0644\u0623\u0648\u0644",
                 "", _ARABIC_DAYS, "", "\u0635 \u0645")
_GERMAN = "Januar Februar M\u00e4rz April Mai Juni Juli August September Oktober November Dezember"
_GERMAN_DAYS = "Sonntag Montag Dienstag Mittwoch Donnerstag Freitag Samstag", "So Mo Di Mi Do Fr Sa"
_FRENCH = _names("janvier f\u00e9vrier mars avril mai juin juillet ao\u00fbt septembre octobre novembre d\u00e9cembre", "janv. f\u00e9vr. mars avr. mai juin juil. ao\u00fbt sept. oct. nov. d\u00e9c.", "dimanche lundi mardi mercredi jeudi vendredi samedi", "dim. lun. mar. mer. jeu. ven. sam.")
_SPANISH = _names("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre", "ene. feb. mar. abr. may. jun. jul. ago. sep. oct. nov. dic.", "domingo lunes martes mi\u00e9rcoles jueves viernes s\u00e1bado", "do. lu. ma. mi. ju. vi. s\u00e1.")
_ITALIAN = _names("gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre", "gen feb mar apr mag giu lug ago set ott nov dic", "domenica luned\u00ec marted\u00ec mercoled\u00ec gioved\u00ec venerd\u00ec sabato", "dom lun mar mer gio ven sab")
_PORTUGUESE = _names("janeiro fevereiro mar\u00e7o abril maio junho julho agosto setembro outubro novembro dezembro", "jan fev mar abr mai jun jul ago set out nov dez", "domingo segunda-feira ter\u00e7a-feira quarta-feira quinta-feira sexta-feira s\u00e1bado", "dom seg ter qua qui sex s\u00e1b")
_DUTCH = _names("januari februari maart april mei juni juli augustus september oktober november december", "jan feb mrt apr mei jun jul aug sep okt nov dec", "zondag maandag dinsdag woensdag donderdag vrijdag zaterdag", "zo ma di wo do vr za")
_TURKISH = _names("Ocak \u015eubat Mart Nisan May\u0131s Haziran Temmuz A\u011fustos Eyl\u00fcl Ekim Kas\u0131m Aral\u0131k", "Oca \u015eub Mar Nis May Haz Tem A\u011fu Eyl Eki Kas Ara", "Pazar Pazartesi Sal\u0131 \u00c7ar\u015famba Per\u015fembe Cuma Cumartesi", "Paz Pzt Sal \u00c7ar Per Cum Cmt", "\u00d6\u00d6 \u00d6S")
# The names of months and days by the number of a language. Languages that are not listed have no names here that are known for sure.
LANGUAGES: dict[int, _Names] = {
    **{x: _ENGLISH for x in (0, 1, 9, *(n * 0x400 + 9 for n in range(1, 19)))},
    **{x: _GULF for x in (0x401, 0xC01, 0x1001, 0x1401, 0x1801, 0x1C01, 0x2001, 0x2401, 0x3401, 0x3801, 0x3C01, 0x4001)}, **{x: _LEVANT for x in (0x801, 0x2801, 0x2C01, 0x3001)},
    **{x: _names(_GERMAN, "Jan Feb Mrz Apr Mai Jun Jul Aug Sep Okt Nov Dez", *_GERMAN_DAYS) for x in (7, 0x407)}, **{x: _names(_GERMAN, "Jan Feb M\u00e4r Apr Mai Jun Jul Aug Sep Okt Nov Dez", *_GERMAN_DAYS) for x in (0x807, 0x1407)},
    0xC07: _names(_GERMAN.replace("Januar", "J\u00e4nner"), "J\u00e4n Feb M\u00e4r Apr Mai Jun Jul Aug Sep Okt Nov Dez", *_GERMAN_DAYS), **{x: _FRENCH for x in (0x40C, 0x80C, 0xC0C, 0x100C, 0x140C)}, **{x: _SPANISH for x in (0x40A, 0xC0A)},
    **{x: _ITALIAN for x in (0x410, 0x810)}, **{x: _PORTUGUESE for x in (0x416, 0x816)}, **{x: _DUTCH for x in (0x413, 0x813)}, 0x41F: _TURKISH}
_TAGS = {**dict.fromkeys(("ar", *(f"ar-{x}" for x in "sa ae bh dz eg kw ly ma om qa tn ye".split())), 0x401), **dict.fromkeys((f"ar-{x}" for x in "iq jo lb sy".split()), 0x801), "de": 7, "de-de": 7, "de-ch": 0x807, "de-lu": 0x1407, "de-at": 0xC07,
         **dict.fromkeys(("fr", *(f"fr-{x}" for x in "fr be ca ch lu".split())), 0x40C), "es": 0xC0A, "es-es": 0xC0A, "it": 0x410, "it-it": 0x410, "it-ch": 0x410, "pt-br": 0x416, "pt-pt": 0x816, "nl": 0x413, "nl-nl": 0x413, "nl-be": 0x413, "tr": 0x41F, "tr-tr": 0x41F}
DIGITS = {2: "\u0660\u0661\u0662\u0663\u0664\u0665\u0666\u0667\u0668\u0669", 3: "\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9", 6: "\u0a66\u0a67\u0a68\u0a69\u0a6a\u0a6b\u0a6c\u0a6d\u0a6e\u0a6f"}

_TOKEN = re.compile(r"""(?P<quoted>"[^"]*"?)|\\(?P<escaped>.)|_(?P<space>.)|\*(?P<fill>.)|\[(?P<bracket>[^\]]*)\]|(?P<general>General)|(?P<noon>AM/PM|A/P)|(?P<exponent>E[+-])|(?P<calendar>B[12])
    |(?P<date>y+|m+|d+|h+|s+|b+|g+|e+)|(?P<digit>[0#?])|(?P<plain>.)""", re.I | re.S | re.X)
_COLOR = re.compile(r"(?:black|blue|cyan|green|magenta|red|white|yellow|color ?\d{1,2})", re.I)
_CONDITION = re.compile(r"(<=|>=|<>|<|>|=)\s*([+-]?[0-9]+(?:\.[0-9]+)?(?:E[+-]?[0-9]{1,3})?)", re.I)
_ELAPSED = re.compile("h+|m+|s+", re.I)


_NUMBER = re.compile(r"[+-]?(?=\.?[0-9])[0-9]{0,400}\.?[0-9]{0,400}(?:E[+-]?[0-9]{1,3})?", re.I)


class Unknown(Exception):
    """The format means something that is not known here for sure."""


@dataclass
class _Section:
    items: list[tuple[str, str]] = field(default_factory=list)  # what kind, and which text
    condition: tuple[str, Decimal] | None = None
    language: int = 0
    system: bool = False  # The computer decides how it looks.
    digits: str = ""
    calendar: int = 0
    odd: bool = False

    def has(self, *kinds: str) -> bool:
        return any(kind in kinds for kind, _ in self.items)

    @property
    def dated(self) -> bool:
        return self.system or self.has("date", "elapsed", "noon")


@dataclass(frozen=True)
class Shown:
    text: str
    certain: bool = True  # Otherwise the text is the stored value.


def general(value: Decimal) -> str:
    """A number without a format. Excel shows at most eleven characters. Whole numbers with more digits are written out here, because the short form would say something else."""
    if not value:
        return "0"
    size = abs(value).adjusted()
    if size >= 15 or size < -4 and -_least(value) > 9:
        return _short(value)
    places = max(0, 10 - max(1, size + 1))
    if size >= 11:
        places = max(0, 14 - size)
    found = _round(value, places)
    return _bare(f"{found:f}") if found else _short(value)


def _round(value: Decimal, places: int) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP, context=_EXACT)


def _least(value: Decimal) -> int:
    return value.normalize(_EXACT).as_tuple().exponent


def _bare(text: str) -> str:
    return text.rstrip("0").rstrip(".") if "." in text else text


def _short(value: Decimal) -> str:
    size = abs(value).adjusted()
    head = _round(value.scaleb(-size, _EXACT), 5)
    if abs(head) >= 10:
        head, size = head / 10, size + 1
    return f"{_bare(f'{head:f}')}E{'-' if size < 0 else '+'}{abs(size):02d}"


def number(text: str) -> Decimal | None:
    """A stored number, with the fifteen digits that Excel works with."""
    if not _NUMBER.fullmatch(text.strip()):
        return None
    value = Decimal(text.strip())
    return _FIFTEEN.plus(value) if abs(value.adjusted()) <= 400 else None


class Format:
    """One format of numbers, taken apart."""

    def __init__(self, code: str):
        self.known = len(code) <= LONGEST
        self.sections = _sections(code) if self.known else []
        last = self.sections[-1] if self.sections else None
        self.text = self.sections.pop() if len(self.sections) > 3 or last is not None and len(self.sections) > 1 and last.has("text") and not last.has("digit", "date") else None
        if last is not None and len(self.sections) == 1 and self.text is None and last.has("text"):
            self.text, self.sections = last, [_Section([("general", "")])]
        self.known = self.known and len(self.sections) <= 3 and not any(x.odd for x in (*self.sections, *([self.text] if self.text else [])))

    @property
    def dated(self) -> bool:
        return any(x.dated for x in self.sections)

    def words(self, text: str) -> str:
        """A text that stands in a cell with this format."""
        if self.text is None or not self.known or self.text.has("digit", "date", "elapsed", "noon"):
            return text
        return "".join(text if kind == "text" else said for kind, said in self.text.items if kind in ("text", "said"))

    def show(self, stored: str, *, late: bool = False) -> Shown:
        """What Excel shows for a stored number. `late` says that days are counted from 1904."""
        value = number(stored)
        if value is None:
            return Shown(stored, False)
        try:
            if not self.known:
                raise Unknown
            negative = value < 0
            section, value, minus = self._choose(value)
            if section is None:
                return Shown(("-" if minus else "") + general(value))
            if section.dated:
                if negative:  # There is no day before the first one.
                    raise Unknown
                return Shown(_dated(section, value, 1462 * late))
            return Shown(_numbered(section, value, minus))
        except Unknown:
            value = number(stored)
            if self.dated and 0 <= value + 1462 * late < LAST_DAY + 1:
                return Shown(_iso(value + 1462 * late), False)
            return Shown(general(value), False)

    def _choose(self, value: Decimal) -> tuple[_Section | None, Decimal, bool]:
        """The section for a value, the value without its sign, and whether the sign is shown."""
        parts = self.sections
        if not parts:
            return None, abs(value), value < 0
        first, second = parts[0].condition, parts[1].condition if len(parts) > 1 else None
        if len(parts) == 1:
            if first and not _holds(first, value):
                if self.text is not None:
                    raise Unknown
                return None, abs(value), value < 0
            return parts[0], abs(value), value < 0 and (first is None or _holds_positive(first, True))
        if _holds(first or (">" if len(parts) == 3 else ">=", Decimal(0)), value):
            return parts[0], abs(value), value < 0 and (first is None or _holds_positive(first, True))
        if len(parts) == 2 and second is None:  # everything else
            if first and first[1] < 0 and value < 0:
                raise Unknown
            return parts[1], abs(value), value < 0 and first is not None and (first[0] == "=" or first[0] in (">", ">=") and first[1] > 0)
        if _holds(second or ("<", Decimal(0)), value):
            return parts[1], abs(value), value < 0 and second is not None and _holds_positive(second, True)
        if len(parts) == 2 or value < 0 and first and first[1] < 0:
            raise Unknown
        return parts[2], abs(value), value < 0


def _holds(condition: tuple[str, Decimal], value: Decimal) -> bool:
    sign, limit = condition
    return {"<": value < limit, ">": value > limit, "<=": value <= limit, ">=": value >= limit, "=": value == limit, "<>": value != limit}[sign]


def _holds_positive(condition: tuple[str, Decimal], zero: bool) -> bool:
    """Whether numbers without a minus can have this section too. Only then Excel shows the minus."""
    sign, limit = condition
    return sign in (">", ">=", "<>") or limit > 0 or zero and limit == 0 and sign in ("<=", "=")


@lru_cache(maxsize=2000)
def compiled(code: str) -> Format:
    return Format(code)


def _sections(code: str) -> list[_Section]:
    found, marked = [_Section()], [False]
    for match in _TOKEN.finditer(code):
        kind, text = match.lastgroup, match[match.lastgroup]
        section = found[-1]
        add = section.items.append
        if kind == "plain" and text == ";":
            found.append(_Section())
            marked.append(False)
        elif kind in ("quoted", "escaped"):
            add(("said", text.strip('"') if kind == "quoted" else text))
        elif kind == "space":
            add(("said", " "))
        elif kind == "fill":
            add(("said", " " if text == " " else ""))
        elif kind == "bracket":
            _bracket(section, text)
            marked[-1] = marked[-1] or not text.startswith("$")
        elif kind == "calendar":
            section.calendar = 6 if text[1] == "2" else 0
        elif kind == "plain" and text == "@":
            add(("text", ""))
        elif kind == "plain" and text in ".,%/":
            add((text, text))
        elif kind == "plain":
            section.odd = section.odd or text.isascii() and text.isalpha() and text not in "TtZz"
            add(("said", text))
        else:
            add((kind, text))
    for section, part in zip(found, marked):
        if part and not section.items:  # Only a colour is named.
            section.items.append(("general", ""))
            section.odd = section.odd or section.condition is not None
    for section in found[1:]:  # The language that the first section names counts for all of them, and only that one.
        section.language, section.digits, section.calendar = found[0].language, found[0].digits, found[0].calendar
    return found


def _bracket(section: _Section, text: str) -> None:
    if text.startswith("$"):
        said, _, about = text[1:].partition("-")
        if said:
            section.items.append(("said", said))
        tag, _, code = about.partition(",")
        if tag.casefold() in ("f800", "f400", "x-sysdate", "x-systime"):
            section.system = True
        elif re.fullmatch("[0-9A-Fa-f]{1,8}", tag):
            number = int(tag, 16)
            section.language, section.calendar, section.digits = number & 0xFFFF, section.calendar or number >> 16 & 0xFF, _digits(section, number >> 24)
        elif tag and re.fullmatch("[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", tag):
            section.language = 9 if tag.casefold().partition("-")[0] == "en" else _TAGS.get(tag.casefold(), -1)
        if code and re.fullmatch("[0-9A-Fa-f]{1,4}", code):
            section.calendar, section.digits = section.calendar or int(code, 16) & 0xFF, _digits(section, int(code, 16) >> 8)
    elif found := _CONDITION.fullmatch(text.strip()):
        section.condition = found[1], Decimal(found[2])
    elif _ELAPSED.fullmatch(text):
        section.items.append(("elapsed", text.casefold()))
    elif not _COLOR.fullmatch(text):
        section.odd = True


def _digits(section: _Section, number: int) -> str:
    if number > 1 and number not in DIGITS:
        section.odd = True
    return DIGITS.get(number, "")


# Numbers ------------------------------------------------------------------------------------

def _numbered(section: _Section, value: Decimal, minus: bool) -> str:
    kinds = [kind for kind, _ in section.items]
    if "general" in kinds:
        if "digit" in kinds:
            raise Unknown
        text = "".join(general(value) if kind == "general" else said for kind, said in section.items)
        return ("-" if minus and value else "") + _dressed(text, section)
    if "digit" not in kinds:
        return ("-" if minus else "") + _dressed("".join(said for _, said in section.items), section)
    percent = kinds.count("%")
    if percent:
        if "/" in kinds or "exponent" in kinds:
            raise Unknown
        value = value.scaleb(2 * percent, _EXACT)
    if "/" in kinds:
        text, zero = _fraction(section.items, value)
    elif "exponent" in kinds:
        text, zero = _scientific(section.items, value)
    else:
        text, zero = _decimal(section.items, value)
    return ("-" if minus and not zero else "") + _dressed(text, section)


def _dressed(text: str, section: _Section) -> str:
    if section.digits and any(kind == "said" and re.search("[0-9]", said) for kind, said in section.items):
        raise Unknown  # Excel leaves the digits as they are that the format itself holds.
    return text.translate(str.maketrans("0123456789", section.digits)) if section.digits else text


def _decimal(items: list[tuple[str, str]], value: Decimal) -> tuple[str, bool]:
    """Digits fill the places from the point to both sides. What stands between the places stays there."""
    point = next((n for n, (kind, _) in enumerate(items) if kind == "."), len(items))
    before, after = items[:point], items[point + 1:]
    if any(kind == "." for kind, _ in after) and any(kind == "digit" for kind, _ in after):
        raise Unknown
    places = [n for n, (kind, _) in enumerate(before) if kind == "digit"]
    ends = [n for n, (kind, _) in enumerate(items) if kind == "digit"]
    scale = 0
    for n in range(ends[-1] + 1, len(items)) if ends else ():
        if items[n][0] != ",":
            break
        scale += 1
    if places and point < len(items) and places[-1] + 1 < point and all(kind == "," for kind, _ in before[places[-1] + 1:]):
        scale += len(before) - places[-1] - 1
    if places and any(kind == "," for kind, _ in before[:places[0]]):
        raise Unknown
    grouped = bool(places) and any(kind == "," for kind, _ in before[places[0]:places[-1]])
    value = value.scaleb(-3 * scale, _EXACT)
    count = sum(kind == "digit" for kind, _ in after)
    rounded = _round(value, count)
    whole, _, rest = f"{rounded:f}".partition(".")
    return _whole(before, whole.lstrip("0"), grouped) + ("." if point < len(items) else "") + _rest(after, rest), not rounded


def _whole(items: list[tuple[str, str]], digits: str, grouped: bool = False) -> str:
    """The part before the point, filled from the right. The first place takes all digits that are left."""
    left = sum(kind == "digit" for kind, _ in items)
    parts, at = [], 0
    for kind, said in reversed(items):
        if kind == "digit":
            left -= 1
            taken = 1 if left else max(1, len(digits) - at)
            for _ in range(taken):
                char = digits[-1 - at] if at < len(digits) else {"0": "0", "?": " "}.get(said, "")
                if char and grouped and at and at % 3 == 0:
                    parts.append("," if char != " " else " ")
                parts.append(char)
                at += 1
        elif kind not in (",", "."):
            parts.append(said[::-1])
    return "".join(parts)[::-1]


def _rest(items: list[tuple[str, str]], digits: str) -> str:
    """The part behind the point, filled from the left."""
    parts, at, needed = [], 0, len(digits.rstrip("0"))
    for kind, said in items:
        if kind == "digit":
            parts.append(digits[at] if at < needed or said == "0" else " " if said == "?" else "")
            at += 1
        elif kind != ",":
            parts.append(said)
    return "".join(parts)


def _scientific(items: list[tuple[str, str]], value: Decimal) -> tuple[str, bool]:
    at = next(n for n, (kind, _) in enumerate(items) if kind == "exponent")
    head, tail = items[:at], items[at + 1:]
    end = next((n for n, (kind, _) in enumerate(tail) if kind != "digit"), len(tail))
    power, rest = tail[:end], tail[end:]
    point = next((n for n, (kind, _) in enumerate(head) if kind == "."), len(head))
    size, count = (sum(kind == "digit" for kind, _ in x) for x in (head[:point], head[point:]))
    if not power or not size or any(kind in ("digit", "exponent", ".", ",") for kind, _ in rest) or any(kind == "," for kind, _ in head):
        raise Unknown
    exponent = value.adjusted() // size * size if value else 0
    rounded = _round(value.scaleb(-exponent, _EXACT), count)
    if rounded >= 10**size:
        exponent += size
        rounded = _round(value.scaleb(-exponent, _EXACT), count)
    whole, _, after = f"{rounded:f}".partition(".")
    text = _whole(head[:point], whole.lstrip("0") if value else "0" * size) + ("." if point < len(head) else "") + _rest(head[point + 1:], after)
    sign = items[at][1][0] + ("-" if exponent < 0 else "+" if items[at][1][1] == "+" else "")
    return text + sign + _whole(power, str(abs(exponent)).lstrip("0")) + "".join(said for _, said in rest), not value


_FRACTION = re.compile("(?P<lead>s*)(?:(?P<whole>[dz][dzc]*)(?P<gap>s+))?(?P<top>[dz]+)/(?P<low>[dz]+|n[nz]*)(?P<tail>s*)")


def _fraction(items: list[tuple[str, str]], value: Decimal) -> tuple[str, bool]:
    """One letter for every item, so that the shape can be compared as a text."""
    letters = "".join({"digit": "z" if said == "0" else "d", "said": "n" if said.isdigit() and len(said) == 1 else "s", "/": "/", ",": "c"}.get(kind, "x") for kind, said in items)
    shape = _FRACTION.fullmatch(letters)
    if shape is None:
        raise Unknown
    part = lambda name: items[shape.start(name):shape.end(name)] if shape[name] is not None else []  # noqa: E731
    low, mixed, places = part("low"), shape["whole"] is not None, len(part("low"))
    whole = int(value.to_integral_value(ROUND_FLOOR)) if mixed else 0
    given = letters[shape.start("low")] == "n"
    if given:
        under = int("".join(said for _, said in low))
        top = int(((value - whole) * under).to_integral_value(ROUND_HALF_UP)) if under and value < 10**12 else 10**4
        if top >= 10**4:
            raise Unknown
    else:
        if places > 3 or value >= 10**12:
            raise Unknown
        top, under = _near(float(value) - whole if mixed else float(value), 10**places - 1)
    if mixed and top == under:
        whole, top = whole + 1, 0
    said = lambda name: "".join(x for _, x in part(name))  # noqa: E731
    text = said("lead")
    if mixed:
        must = any(x == "0" for _, x in part("top"))
        shown = _whole(part("whole"), str(whole) if whole or not top and not must else "", "c" in shape["whole"])
        text += shown + said("gap") if shown.strip() else ""
        if not top and not must:  # The places of the fraction stay free.
            free = any(x == "?" for _, x in (*part("top"), *low)) or given
            return text.rstrip() + (" " if free and said("tail") else "") + said("tail"), False
    below = str(under) if given else _whole(low, str(under)) if any(x == "0" for _, x in low) else str(under).ljust(places)
    return text + _whole(part("top"), str(top) if top else "0") + "/" + below + said("tail"), not mixed and not top


def _near(value: float, most: int) -> tuple[int, int]:
    """The fraction that Excel finds: a continued fraction, with the rounding of binary numbers that belongs to it."""
    before, top, below, under = 0, 1, 1, 0
    rest = value
    while True:
        step = math.floor(rest)
        next_top, next_under = step * top + before, step * under + below
        if next_under > most:
            return top, under
        before, top, below, under = top, next_top, under, next_under
        if rest - step < 5e-8 or under >= most:
            return top, under
        rest = 1 / (rest - step)


# Dates --------------------------------------------------------------------------------------

def _day(serial: int) -> tuple[int, int, int]:
    """Excel counts from the first of January 1900 and believes that this year had a 29th of February."""
    if serial == 60:
        return 1900, 2, 29
    if serial == 0:
        return 1900, 1, 0
    found = date(1899, 12, 31 if serial < 60 else 30) + timedelta(days=serial)
    return found.year, found.month, found.day


def _iso(value: Decimal, day: bool = True, time: bool | None = None) -> str:
    """A date that every reader understands in the same way."""
    seconds = int(_round(value * 86400, 0))
    serial, seconds = divmod(seconds, 86400)
    parts = ["{:04d}-{:02d}-{:02d}".format(*_day(min(serial, LAST_DAY)))] if day and (serial or not seconds) else []
    if seconds if time is None else time:
        parts.append(f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}" + (f":{seconds % 60:02d}" if seconds % 60 else ""))
    return " ".join(parts)


def _dated(section: _Section, value: Decimal, later: int = 0) -> str:
    """`later` days lie between the first day of the usual count and the first one of this file. Hours that run on do not know them."""
    value += later
    if not 0 <= value < LAST_DAY + 1:
        raise Unknown
    if section.system:  # The display follows the settings of each computer, so the form that is the same everywhere is taken.
        times = any(kind in ("date", "elapsed") and said[0].casefold() in "hs" for kind, said in section.items)
        days = not section.items or any(kind == "date" and said[0].casefold() in "yd" for kind, said in section.items)
        return _iso(value, days, times)
    items, places = _timed(section.items)
    if section.calendar > 1 or any(kind in ("digit", "general", "exponent", "%", "text") for kind, _ in items):
        raise Unknown
    names = LANGUAGES.get(section.language)
    if names is None and any(kind == "noon" or kind == "date" and said[0] in "md" and len(said) > 2 for kind, said in items):
        raise Unknown
    unit = 10**places
    ticks = int(_round(value * 86400 * unit, 0))
    serial, inside = divmod(ticks, 86400 * unit)
    if serial > LAST_DAY:
        raise Unknown
    year, month, day = _day(serial)
    seconds, part = divmod(inside, unit)
    hour, minute, second = seconds // 3600, seconds // 60 % 60, seconds % 60
    half = any(kind == "noon" for kind, _ in items)
    parts = []
    for kind, said in items:
        size, first = len(said), said[:1]
        if kind == "elapsed":
            total = ticks // unit - later * 86400
            parts.append(str(total // {"h": 3600, "m": 60, "s": 1}[first]).zfill(size))
        elif kind == "part":
            parts.append("." + str(part).zfill(places))
        elif kind == "noon":
            before, after = names.noon if len(said) > 3 else ("A", "P")
            parts.append(before if hour < 12 else after)
        elif kind == "minute":
            parts.append(str(minute).zfill(min(size, 2)))
        elif kind != "date":
            parts.append(said)
        elif first == "y":
            parts.append(f"{year % 100:02d}" if size < 3 else str(year))
        elif first == "e":
            parts.append(str(year))
        elif first == "b":
            parts.append(f"{(year + 543) % 100:02d}" if size < 3 else str(year + 543))
        elif first == "g":
            raise Unknown
        elif first == "m":
            parts.append(str(month).zfill(size) if size < 3 else names.short[month - 1] if size == 3 else names.months[month - 1][:1] if size == 5 else names.months[month - 1])
        elif first == "d":
            parts.append(str(day).zfill(size) if size < 3 else (names.brief if size == 3 else names.days)[(serial - 1) % 7])
        elif first == "h":
            parts.append(str((hour - 1) % 12 + 1 if half else hour).zfill(min(size, 2)))
        else:
            parts.append(str(second).zfill(min(size, 2)))
    return _dressed("".join(parts), section)


def _timed(items: list[tuple[str, str]]) -> tuple[list[tuple[str, str]], int]:
    """The first short m after an hour or a second is a minute, and so is one right before a second. Any other one is a month. Zeros after the point of a second are parts of it."""
    found: list[tuple[str, str]] = []
    places, at = 0, 0
    before, clock, given = "", False, False
    while at < len(items):
        kind, said = items[at]
        said = said.casefold() if kind in ("date", "elapsed") else said
        if kind in ("date", "elapsed"):
            following = next((x.casefold() for k, x in items[at + 1:] if k in ("date", "elapsed")), "")
            if kind == "date" and said[0] == "m" and len(said) < 3 and (before == "h" or clock and not given or following[:1] == "s"):
                kind, given = "minute", True
            clock, given = clock or said[0] in "hs", given or kind == "elapsed" and said[0] == "m"
            before = said[0]
        elif kind == ".":
            end = at + 1
            while end < len(items) and items[end] == ("digit", "0"):
                end += 1
            if end > at + 1 and before == "s" and not places and end - at < 5:
                places = end - at - 1
                found.append(("part", ""))
                at = end
                continue
        found.append((kind, said))
        at += 1
    kinds = {kind for kind, _ in found}
    first = next((kind for kind, said in found if kind in ("date", "elapsed", "minute")), "")
    if "noon" in kinds and sum(kind == "date" and said[0] == "h" for kind, said in found) > 1 or "elapsed" in kinds and (first != "elapsed" or "noon" in kinds or any(kind == "date" and said[0] not in "hs" for kind, said in found)):
        raise Unknown  # Excel counts such hours in a way of its own.
    return found, places
