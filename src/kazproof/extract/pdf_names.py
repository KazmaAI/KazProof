"""What the codes and glyph names of old PDF fonts mean. Only names with one meaning are listed, everything else stays unknown."""
from __future__ import annotations

from functools import lru_cache
import re
import unicodedata

_ACCENTS = {"grave": "\u0300", "acute": "\u0301", "circumflex": "\u0302", "tilde": "\u0303", "macron": "\u0304", "breve": "\u0306", "dotaccent": "\u0307", "dieresis": "\u0308", "ring": "\u030a",
            "hungarumlaut": "\u030b", "caron": "\u030c", "dotbelow": "\u0323", "commaaccent": "\u0327", "cedilla": "\u0327", "ogonek": "\u0328"}
_LIST = """space   nbspace   exclam ! quotedbl " numbersign # dollar $ percent % ampersand & quotesingle ' parenleft ( parenright ) asterisk * plus + comma , hyphen - period . slash /
zero 0 one 1 two 2 three 3 four 4 five 5 six 6 seven 7 eight 8 nine 9 colon : semicolon ; less < equal = greater > question ? at @ bracketleft [ backslash \\ bracketright ] asciicircum ^
underscore _ grave ` braceleft { bar | braceright } asciitilde ~ exclamdown ¡ cent ¢ sterling £ currency ¤ yen ¥ brokenbar ¦ section § dieresis ¨ copyright © ordfeminine ª guillemotleft «
guillemotright » logicalnot ¬ registered ® macron ¯ degree ° plusminus ± twosuperior ² threesuperior ³ acute ´ mu µ mu1 µ paragraph ¶ periodcentered · middot · cedilla ¸ onesuperior ¹ ordmasculine º
onequarter ¼ onehalf ½ threequarters ¾ questiondown ¿ multiply × divide ÷ AE Æ ae æ OE Œ oe œ Oslash Ø oslash ø Eth Ð eth ð Thorn Þ thorn þ germandbls ß dotlessi ı dotlessj ȷ Lslash Ł lslash ł
Dcroat Đ dcroat đ Hbar Ħ hbar ħ Tbar Ŧ tbar ŧ Eng Ŋ eng ŋ kgreenlandic ĸ longs ſ florin ƒ circumflex ˆ caron ˇ breve ˘ dotaccent ˙ ring ˚ ogonek ˛ tilde ˜ hungarumlaut ˝
endash – emdash — quoteleft ‘ quoteright ’ quotesinglbase ‚ quotedblleft “ quotedblright ” quotedblbase „ quotereversed ‛ dagger † daggerdbl ‡ bullet • ellipsis … perthousand ‰ guilsinglleft ‹ guilsinglright ›
fraction ⁄ Euro € euro € trademark ™ minute ′ second ″ minus − asteriskmath ∗ lessequal ≤ greaterequal ≥ notequal ≠ approxequal ≈ equivalence ≡ similar ∼ congruent ≅ proportional ∝ infinity ∞ element ∈
notelement ∉ suchthat ∋ intersection ∩ union ∪ propersubset ⊂ propersuperset ⊃ reflexsubset ⊆ reflexsuperset ⊇ notsubset ⊄ emptyset ∅ logicaland ∧ logicalor ∨ universal ∀ existential ∃ therefore ∴
summation ∑ product ∏ integral ∫ radical √ partialdiff ∂ gradient ∇ perpendicular ⊥ angle ∠ circleplus ⊕ circlemultiply ⊗ dotmath ⋅ lozenge ◊ arrowleft ← arrowup ↑ arrowright → arrowdown ↓ arrowboth ↔
arrowdblleft ⇐ arrowdblup ⇑ arrowdblright ⇒ arrowdbldown ⇓ arrowdblboth ⇔ carriagereturn ↵ club ♣ diamond ♦ heart ♥ spade ♠ aleph ℵ Ifraktur ℑ Rfraktur ℜ weierstrass ℘ angleleft ⟨ angleright ⟩
theta1 ϑ phi1 ϕ sigma1 ς omega1 ϖ Upsilon1 ϒ epsilon1 ϵ Delta Δ Omega Ω increment ∆ Ohm Ω ff ﬀ fi ﬁ fl ﬂ ffi ﬃ ffl ﬄ st ﬆ checkmark ✓ openbullet ◦ filledbox ■ H18533 ■ H22073 □ circle ○ blackcircle ●
square □ blacksquare ■ numero № estimated ℮ servicemark ℠ nonbreakingspace   uni00A0   sfthyphen \u00ad softhyphen \u00ad hyphenminus - visiblespace ␣ a19 ✓ a20 ✔"""
NAMES = {a: b for a, b in re.findall(r"(\S+) (\S+|\s)(?:\s+|$)", _LIST)}
NAMES |= {letter: letter for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"}
for _name in "Alpha Beta Gamma Epsilon Zeta Eta Theta Iota Kappa Lambda Mu Nu Xi Omicron Pi Rho Sigma Tau Upsilon Phi Chi Psi".split():
    _spelled = _name.upper().replace("LAMBDA", "LAMDA")
    NAMES[_name], NAMES[_name.lower()] = unicodedata.lookup(f"GREEK CAPITAL LETTER {_spelled}"), unicodedata.lookup(f"GREEK SMALL LETTER {_spelled}")
NAMES |= {"mu": "µ", "delta": "δ", "omega": "ω"}
_FOREIGN = {57388: "،", 57403: "؛", 57407: "؟", 10023: "Ё", 10071: "ё", 57636: "₪", 61352: "№", 8941: "₤"}  # the numbers of afii names that do not follow the order of the letters
_SPANS = ((57392, 57401, 0x660), (57409, 57434, 0x621), (57440, 57458, 0x640), (10017, 10022, 0x410), (10024, 10049, 0x416), (10065, 10070, 0x430), (10072, 10097, 0x436))
_WHOLE = re.compile(r"uni((?:[0-9A-F]{4})+)|u([0-9A-F]{4,6})|afii(\d{4,5})")


@lru_cache(4096)
def letters(name: str) -> str | None:
    """The letters behind the name of a glyph. A name such as `g27` or `cid_9` says nothing."""
    if name in NAMES:
        return NAMES[name]
    stem = name.partition(".")[0]
    if not stem:
        return None
    if "_" in stem:
        parts = [letters(x) for x in stem.split("_")]
        return "".join(parts) if all(parts) else None
    if stem != name:
        return letters(stem)
    if found := _WHOLE.fullmatch(name):
        if found[1]:
            codes = [int(found[1][n:n + 4], 16) for n in range(0, len(found[1]), 4)]
        elif found[2]:
            codes = [int(found[2], 16)]
        else:
            number = int(found[3])
            return _FOREIGN.get(number) or next((chr(code + number - low) for low, high, code in _SPANS if low <= number <= high), None)
        return "".join(map(chr, codes)) if all(0 < x < 0xD800 or 0xDFFF < x < 0x110000 for x in codes) else None
    if len(name) > 1 and name[0].isascii() and name[0].isalpha() and name[1:] in _ACCENTS:
        both = unicodedata.normalize("NFC", ("ı" if name[0] == "ı" else name[0]) + _ACCENTS[name[1:]])
        return both if len(both) == 1 else None
    return None


# Codes ----------------------------------------------------------------------------------------------------------------


def _pairs(start: int, signs: str) -> dict[int, str]:
    return {start + n: sign for n, sign in enumerate(signs) if sign != "\0"}


_PLAIN = {n: chr(n) for n in range(0x20, 0x7F)}
STANDARD = {**_PLAIN, 0x27: "’", 0x60: "‘", **_pairs(0xA1, "¡¢£⁄¥ƒ§¤'“«‹›ﬁﬂ\0–†‡·\0¶•‚„”»…‰\0¿\0`´ˆ˜¯˘˙¨\0˚¸\0˝˛ˇ—"), 0xE1: "Æ", 0xE3: "ª", **_pairs(0xE8, "ŁØŒº"), 0xF1: "æ", 0xF5: "ı", **_pairs(0xF8, "łøœß")}
WINDOWS = {**_PLAIN, 0x7F: "•", **{n: bytes((n,)).decode("cp1252", "ignore") or "•" for n in range(0x80, 0x100)}, 0xA0: " ", 0xAD: "-"}
MAC = {**_PLAIN, **{n: bytes((n,)).decode("mac_roman") for n in range(0x80, 0x100)}, 0xCA: " ", 0xDB: "¤"}
MAC.pop(0xF0)  # the mark of a company, which has no letter
SYMBOL = {0x20: " ", **_pairs(0x21, "!∀#∃%&∋()∗+,−./0123456789:;<=>?≅ΑΒΧΔΕΦΓΗΙϑΚΛΜΝΟΠΘΡΣΤΥςΩΞΨΖ[∴]⊥_\0αβχδεφγηιϕκλμνοπθρστυϖωξψζ{|}∼"),
          **_pairs(0xA0, "€ϒ′≤⁄∞ƒ♣♦♥♠↔←↑→↓°±″≥×∝∂•÷≠≡≈…\0\0↵ℵℑℜ℘⊗⊕∅∩∪⊃⊇⊄⊂⊆∈∉∠∇®©™∏√⋅¬∧∨⇔⇐⇑⇒⇓◊⟨®©™∑"), 0xF1: "⟩", 0xF2: "∫"}
DINGBATS = {0x20: " ", **{n: chr(0x2701 + n - 0x21) for n in range(0x21, 0x7F)}, 0x25: "☎", 0x2A: "☛", 0x2B: "☞", 0x48: "★", 0x6C: "●", 0x6E: "■", 0x73: "▲", 0x74: "▼", 0x75: "◆", 0x77: "◗",
            **{n: chr(0x2761 + n - 0xA1) for n in range(0xA1, 0xA8)}, **_pairs(0xA8, "♣♦♥♠"), **{n: chr(0x2460 + n - 0xAC) for n in range(0xAC, 0xB6)},
            **{n: chr(0x2776 + n - 0xB6) for n in range(0xB6, 0xFF) if n != 0xF0}, 0xD5: "→", 0xD6: "↔", 0xD7: "↕"}
WINGDINGS = {0x20: " ", 0x4A: "☺", 0x6C: "●", 0x6E: "■", 0x71: "❑", 0x72: "❒", 0x75: "◆", 0x76: "❖", 0x9E: "·", 0x9F: "•", 0xA7: "▪", 0xA8: "◻", 0xD8: "➢", 0xDF: "←", 0xE0: "→", 0xE1: "↑", 0xE2: "↓",
             0xE8: "➔", 0xFB: "✘", 0xFC: "✔", 0xFD: "☒", 0xFE: "☑"}
CODES = {"StandardEncoding": STANDARD, "WinAnsiEncoding": WINDOWS, "MacRomanEncoding": MAC}
# Encodings of East Asian fonts whose codes are letters in a character set that Python knows.
CHARACTER_SETS = {"90ms-RKSJ": "cp932", "90msp-RKSJ": "cp932", "90pv-RKSJ": "cp932", "EUC": "euc_jp", "GBK-EUC": "gbk", "GBKp-EUC": "gbk", "GBK2K": "gb18030", "GB-EUC": "gb2312", "ETen-B5": "cp950", "ETenms-B5": "cp950",
                  "B5pc": "cp950", "KSCms-UHC": "cp949", "KSCms-UHC-HW": "cp949", "KSC-EUC": "euc_kr"}

# Widths of the fonts that every program knows, in thousandths, from the blank to the tilde. Files need not repeat them.
_WIDTHS = {
    "Helvetica": "278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556 1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778 722 667 611 722 667 944 667 667 611 278 278 278 469 556 333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500 278 556 500 722 500 500 500 334 260 334 584",
    "Helvetica-Bold": "278 333 474 556 556 889 722 238 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 333 333 584 584 584 611 975 722 722 722 722 667 611 778 722 278 556 722 611 833 722 778 667 778 722 667 611 722 667 944 667 667 611 333 278 333 584 556 333 556 611 556 611 556 333 611 611 278 278 556 278 889 611 611 611 611 389 556 333 611 556 778 556 556 500 389 280 389 584",
    "Times-Roman": "250 333 408 500 500 833 778 180 333 333 500 564 250 333 250 278 500 500 500 500 500 500 500 500 500 500 278 278 564 564 564 444 921 722 667 667 722 611 556 722 722 333 389 722 611 889 722 722 556 722 667 556 611 722 722 944 722 722 611 333 278 333 469 500 333 444 500 444 500 444 333 500 500 278 278 500 278 778 500 500 500 500 333 389 278 500 500 722 500 500 444 480 200 480 541",
    "Times-Bold": "250 333 555 500 500 1000 833 278 333 333 500 570 250 333 250 278 500 500 500 500 500 500 500 500 500 500 333 333 570 570 570 500 930 722 667 722 722 667 611 778 778 389 500 778 667 944 722 778 611 778 722 556 667 722 722 1000 722 722 667 333 278 333 581 500 333 500 556 444 556 444 333 500 556 278 333 556 278 833 556 500 556 556 444 389 333 556 500 722 500 500 444 394 220 394 520"}
_MORE = {"•": 350, "–": 556, "—": 1000, "‘": 222, "’": 222, "“": 333, "”": 333, "…": 1000, "€": 556, "·": 278, "«": 556, "»": 556, "°": 400, "×": 584, "ß": 611, "ﬁ": 500, "ﬂ": 500}
# How far the letters reach above and below the line, in the same fonts.
REACH = {"Courier": (0.629, -0.157), "Courier-Bold": (0.626, -0.142), "Helvetica": (0.718, -0.207), "Helvetica-Bold": (0.718, -0.207), "Times-Roman": (0.683, -0.217), "Times-Bold": (0.676, -0.205),
         "Times-Italic": (0.683, -0.205), "Times-BoldItalic": (0.699, -0.205), "Symbol": (1.01, -0.293), "ZapfDingbats": (0.82, -0.143)}


def common(name: str) -> str:
    """The name of one of the fonts that every program knows, or nothing."""
    plain = name.partition("+")[2] if re.match(r"[A-Z]{6}\+", name) else name
    if plain in REACH:
        return plain
    found = re.fullmatch(r"(Arial|Helvetica|TimesNewRoman|Times|CourierNew|Courier)(?:PS)?(?:MT)?(?:[-,](Bold|Italic|Oblique|BoldItalic|BoldOblique|Roman|Regular))?(?:MT)?", plain)
    if not found:
        return ""
    family = {"A": "Helvetica", "H": "Helvetica", "T": "Times", "C": "Courier"}[found[1][0]]
    bold, slanted = "Bold" in (found[2] or ""), re.search("Italic|Oblique", found[2] or "")
    if family == "Times":
        return "Times-" + (("BoldItalic" if slanted else "Bold") if bold else "Italic" if slanted else "Roman")
    return family + "-Bold" * bold


@lru_cache(64)
def widths(name: str) -> dict[str, int]:
    """By letter. Italic letters of Times are close to the upright ones, and the place of a word needs no more."""
    row = [int(x) for x in _WIDTHS["Times-Bold" if name == "Times-BoldItalic" else "Times-Roman" if name == "Times-Italic" else name].split()]
    return {**_MORE, **{chr(0x20 + n): x for n, x in enumerate(row)}}


def width(name: str, sign: str) -> int:
    if name.startswith("Courier"):
        return 600
    if name not in REACH or name in ("Symbol", "ZapfDingbats"):
        return 600 if name else 500
    known = widths(name)
    return known.get(sign) or known.get(unicodedata.normalize("NFD", sign)[:1]) or 556
