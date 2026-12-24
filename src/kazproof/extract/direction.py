"""From the order in which a line stands on paper to the order in which it is read.

A page holds signs from left to right. Arabic runs to the left, while numbers and foreign words inside of it run to the right, so the order of reading has to be found again.
That is the way back from the rules of Unicode Annex 9. Two different sentences can look the same on paper, for example `3 GB` and `GB 3` in an Arabic line.
How the program drew the line can tell them apart. Without that, a known unit follows its number, and everything else is marked as unsure.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
import re
import unicodedata

RIGHT = re.compile("[\u0590-\u08ff\u200f\ufb1d-\ufdff\ufe70-\ufefc\U00010800-\U00010fff\U0001e800-\U0001efff]")
UNITS = frozenset("""b kb mb gb tb pb kib mib gib tib bit kbit mbit gbit bps kbps mbps gbps b/s kb/s mb/s gb/s ns ms µs μs us s sec min h hr hrs d mm cm dm m km µm nm in ft mi mg g kg t ml cl l hz khz mhz ghz
w kw mw kwh wh v mv a ma mah k c f °c °f px pt em rem dpi ppi fps rpm am pm usd eur gbp sar aed egp jod kwd qar omr bhd iqd lbp syp chf jpy cny inr try dollars euros days hours minutes seconds
bytes requests users x""".split())
_OPENING, _CLOSING = "([{<«‹⟨", ")]}>»›⟩"
_NUMBERED = frozenset("version chapter figure phase build rfc iso".split())  # They stand before their number. A word that people also count, such as `page`, is not among them.
TURNED = str.maketrans(_OPENING + _CLOSING, _CLOSING + _OPENING)
_AFTER = "%٪‰"
_QUOTED = "\"'"
_BEFORE = "-@$~="  # They begin a name or an option, and never end one.
_CLOSES = "…,;:!?"
_STOPS = (",", ";", ":", "،", "؛", "؟")
_DOTTED = re.compile("[A-Z]+|[a-z]{1,12}")  # .NET, .env
_SIGNS = ("-", "\u2212", "+")
_OPENS, _ENDS = "([{«“", ")]}»”"
_ALONE = re.compile(" [·–—:;,،؛←→•-] ")  # what stands between two texts and belongs to none of them
_SINGLE = re.compile(r" [«“]?[^\w\s][»”]? ")
_NEUTRAL = ("ON", "ES", "CS")
_STRONG = ("L", "R", "AL", "EN", "AN")
_BRACKETS = frozenset(_OPENING + _CLOSING)
_NUMBERS = ("EN", "AN")
_LEFTWARD = ("R", "AL")
_RIGHTWARD = ("L", "EN", "AN")
_BACKWARD = ("R", "AL", "AN")


@dataclass(slots=True)
class Sign:
    """A sign, or a whole word whose letters are already in the order of reading. `part` names what was drawn in one go from left to right, or nothing if that is not known."""

    text: str
    kind: str
    word: int
    part: int = 0
    whole: bool = False


@lru_cache(8192)
def kind(sign: str) -> str:
    found = unicodedata.bidirectional(sign)
    return "L" if found == "" else "R" if found in ("RLE", "RLO", "RLI") else found


@lru_cache(8192)
def nature(word: str) -> str:
    """The direction of a word as a whole."""
    kinds = [kind(x) for x in word]
    for wanted in ("AL", "R", "L", "AN", "EN"):
        if wanted in kinds:
            return wanted
    return "ON"


class Reader:
    """`unsure` holds the words whose order could be another one. `turned` says that brackets have their shape on the page as their letter, and not the one that was written."""

    def __init__(self, signs: Sequence[Sign], turned: bool = False):
        self.signs, self.turned = signs, turned
        self.unsure: list[int] = []
        self.come = self.go = -1  # where foreign words come from the line before, and where they go on
        self.mixed = {s.part for s in signs if s.kind in _LEFTWARD}  # A whole line in one go says nothing about its order.
        parts = Counter(s.part for s in signs)
        self.single = {part for part, count in parts.items() if count == 1}  # Nor do signs that were all drawn one by one.

    def _blind(self, sign: Sign) -> bool:
        """Whether the drawing of a sign tells nothing about its order. A word that is known as a whole has no such signs."""
        return not sign.whole and (sign.part == 0 or sign.part in self.mixed)

    def doubt(self, found: Sequence[Sign], right: bool, come: bool, onward: bool) -> list[int]:
        """The words of a finished reading that could stand in another order. Only lines whose drawing tells nothing need this look back.
        A bracket that hugs the wrong word shows a wrong order. Between two passages against the line, nothing tells which one comes first.
        A sign alone beside a passage that comes from the line before or goes on in the next one can belong to it."""
        blind = [self._blind(s) for s in found]
        if True not in blind:
            return []
        others = _RIGHTWARD if right else _BACKWARD
        words: list[int] = []
        strong = [n for n, s in enumerate(found) if s.kind in _STRONG]
        for n, sign in enumerate(found):
            before, after = found[n - 1].text if n else " ", found[n + 1].text if n + 1 < len(found) else " "
            if blind[n] and (sign.text in _OPENS and before.isalnum() and after == " " or sign.text in _ENDS and (before == " " or before in _OPENS or after.isalnum())
                             or sign.text in _STOPS and not before.isalnum() and before not in _ENDS and after.isalnum() or sign.text == "." and before in _OPENS and kind(after) in _LEFTWARD):
                words += [sign.word, found[n - 1 if n and before != " " else min(n + 1, len(found) - 1)].word]
        ways = [found[n].kind in others for n in strong]
        first = next((k for k, way in enumerate(ways) if not way), len(ways))  # where the passage from the line before ends
        last = next((k for k in range(len(ways) - 1, -1, -1) if not ways[k]), -1)
        if (come or onward) and strong and len(found) > 2:
            for end, near, way in ((0, 1, ways[0]), (-1, -2, ways[-1])):
                if way and blind[end] and found[end].kind in _NEUTRAL and found[near].text == " ":
                    words += [found[end].word, found[strong[end]].word]
        for k, (a, b) in enumerate(zip(strong, strong[1:])):
            if b - a < 2 or True not in blind[a:b + 1]:
                continue
            gap = "".join(s.text for s in found[a + 1:b])
            if ways[k] and ways[k + 1]:
                back = found[b].word < found[a].word if right else found[b].word > found[a].word
                doubtful = found[a].kind != "EN" and back or not found[a].kind == found[b].kind == "EN" and _ALONE.search(gap)
            else:
                doubtful = (come and k + 1 == first or onward and k == last) and _SINGLE.search(gap)
            if doubtful:
                words += [found[a].word, found[b].word]
        return words

    # Lines to the left -----------------------------------------------------------------------

    def left(self, low: int, high: int, context: str, onward: bool = False, inner: bool = False) -> tuple[list[Sign], str]:
        """The signs in the order of reading, and the direction of the last letter. That decides how a number on the next line would stand.
        `onward` says that the next line begins with a foreign letter. Foreign words that go on from line to line keep the signs at the ends of their lines. An `inner` part stands in a line to the right."""
        signs, found, at = self.signs, [], high - 1
        self.come, self.go = high if context == "L" and high == len(signs) and low == 0 and not inner else -1, low if onward else -1
        if (self.come >= 0 or onward) and not any(s.kind in _BACKWARD for s in signs[low:high]) and (any(s.kind == "L" for s in signs[low:high]) or self.come >= 0 and self._ended(high)) \
                and not any(self._against(n) for n in range(low + 1, high - 1)):
            start, stop = low + self._loose(low, high, low), high - self._loose(low, high, high - 1)
            # A sign alone at the end of such words, for example a dash, stands among them or beside them.
            alone = low if self.come >= 0 and not onward else high - 1 if onward and self.come < 0 else -1
            for end, step in ((low, 1), (high - 1, -1)) if high - low > 2 else ():
                if signs[end].kind in _NEUTRAL and signs[end + step].text == " " and (end == alone or self._blind(signs[end])):
                    self.unsure += [signs[end].word, signs[end + 2 * step].word]
            return [*map(self._turn, reversed(signs[stop:high])), *signs[start:stop], *map(self._turn, reversed(signs[low:start]))], "L"
        while at >= low:
            if signs[at].kind in _LEFTWARD:
                found.append(signs[at])
                context = signs[at].kind
                at -= 1
                continue
            start = at
            while start > low and signs[start - 1].kind not in _LEFTWARD:
                start -= 1
            more, context = self._zone(start, at + 1, context)
            found += more
            at = start - 1
        return found, context

    def _zone(self, low: int, high: int, context: str) -> tuple[list[Sign], str]:
        """Signs without a letter of a script to the left: foreign words, numbers and what stands around them."""
        signs, found = self.signs, []
        atoms: list[tuple[int, int]] = []
        for n in range(low, high):
            if signs[n].kind in _RIGHTWARD:
                if atoms and atoms[-1][1] == n:
                    atoms[-1] = (atoms[-1][0], n + 1)
                else:
                    atoms.append((n, n + 1))
        joins, foreign = self._joins(atoms, low, high)
        at, last = high, len(atoms) - 1
        while last >= 0:
            first = last
            while first and (joins[first - 1] if joins[first - 1] is not None else self._number(atoms[first - 1][1], atoms[first][0], context)):
                first -= 1
            start, stop = self._edges(atoms[first - 1][1] if first else low, atoms[first][0], atoms[last][1], at, context, bool(first))
            if foreign[last] or any(foreign[first:last]):
                stop = at - self._loose(low, high, at - 1) if at == self.come and not any(map(self._against, range(stop, at))) else stop
                start = low + self._loose(low, high, low) if not first and low == self.go and not any(map(self._against, range(low, start))) else start
            found += [self._turn(s) for s in reversed(signs[stop:at])]
            found += signs[start:stop]
            if foreign[last] or any(foreign[first:last]):
                context = "L"
            at, last = start, first - 1
        return found + [self._turn(s) for s in reversed(signs[low:at])], context

    def _loose(self, low: int, high: int, at: int) -> bool:
        """Whether a bracket at the end of foreign words has no partner among them. Then it belongs to the text around them.
        So does an Arabic comma that hugs their left side: no word begins with one, so in a line to the left it stands behind them."""
        sign = self.signs[at].text
        if self._against(at) or sign == "،" and at == low and low + 1 < high and self.signs[low + 1].text != " ":
            return True
        if self.signs[at].whole or sign not in _BRACKETS or sign in "<>" or not self.turned and sign in (_OPENING if at == low else _CLOSING):
            return False
        texts = [s.text for s in self.signs[low:high]]
        return texts.count(sign) > texts.count(sign.translate(TURNED))

    def _joins(self, atoms: Sequence[tuple[int, int]], low: int, high: int) -> tuple[list[bool | None], list[bool]]:
        """Whether each foreign word or number comes before its right neighbour. `None` leaves two numbers to the sign between them. Also, which of them stand among foreign letters."""
        signs = self.signs
        joins: list[bool | None] = []
        foreign: list[bool] = []
        for n, (start, stop) in enumerate(atoms):
            own = any(s.kind == "L" for s in signs[start:stop])
            if not n:
                foreign.append(own)
                continue
            before = atoms[n - 1][1]
            here, there = signs[start].kind, signs[before - 1].kind
            split = self._split(atoms[0][0] if self.turned else low, before, start, high)
            gap = "".join(s.text for s in signs[before:start])
            if here == "L" and gap[-2:-1] == " " and gap[-1] in _STOPS and not self._together(start - 1, start):
                split = True  # The end of a sentence to the left, and what follows it stands on its left.
            elif here == "L" and gap[-2:] == " ." and self._apart(before - 1, start) is None and not _DOTTED.fullmatch(self._ahead(start)):
                self.unsure += [signs[before - 1].word, signs[start].word]
            more = high == self.come or any(s.kind == "L" for s in signs[start:atoms[-1][1]])
            joined: bool | None
            if all(self._together(k, k + 1) for k in range(before - 1, start)):
                joined = True
            elif "AN" in (here, there):
                joined = None if here == there else False
            elif here == "L":
                apart = self._apart(before - 1, start)
                joined = not split if apart is None else not apart
            elif more and not split and self._apart(before - 1, start) is None:
                joined = True  # A number with foreign words on its right runs with them.
            elif foreign[-1]:
                apart = self._apart(before - 1, start)
                near = not any(s.text == " " for s in signs[before:start])  # One name, such as `plan-7`.
                joined = not (apart if apart is not None else split or self._unit(before) and not near)
                if apart is None and joined and not near and not self._name(before):
                    self.unsure += [signs[before - 1].word, signs[start].word]
            else:
                joined = None
            joins.append(joined)
            foreign.append(own or bool(joined) and foreign[-1])
        return joins, foreign

    def _split(self, low: int, before: int, start: int, high: int) -> bool:
        """Whether a bracket between two signs has its other half in a text to the left. Then the two do not belong together."""
        signs, word = self.signs, self.signs[start]
        if word.whole:
            return any(word.text.count(b) > word.text.count(a) for a, b in zip(_OPENING, _CLOSING))
        if not any(s.text == " " for s in signs[before:start]):  # One word, such as `<b>/docs`.
            return False
        for n in range(before, start):
            sign = signs[n].text
            if self._against(n):
                return True
            if signs[n - 1].text == signs[n + 1].text == " ":  # It stands alone, as in `a > b`.
                continue
            if sign in _OPENING and not any(s.text == _CLOSING[_OPENING.index(sign)] for s in signs[start:high]):
                return True
            if sign in _CLOSING and not self._opened(low, before, _OPENING[_CLOSING.index(sign)], sign):
                return True
        return False

    def _ended(self, high: int) -> bool:
        """Whether the last sign but for quotation marks can only stand at an end, as in `10).`, so that a line without letters runs to the right."""
        n = high - 1
        while n > 0 and self.signs[n].text in _QUOTED + "«»":
            n -= 1
        return self.signs[n].text in _CLOSES or self.signs[n].text == "."

    def _against(self, n: int) -> bool:
        """Whether a quotation mark hugs the words that a line to the right would have on its other side."""
        opening, closing = "»«" if self.turned else "«»"
        sign, before, after = self.signs[n].text, self.signs[n - 1].text if n else " ", self.signs[n + 1].text if n + 1 < len(self.signs) else " "
        return sign == opening and before != " " and after == " " or sign == closing and before == " " and after != " "

    def _together(self, a: int, b: int) -> bool:
        """Whether two signs were drawn in one go to the right."""
        part = self.signs[a].part
        return part != 0 and part == self.signs[b].part and part not in self.mixed

    def _apart(self, a: int, b: int) -> bool | None:
        """Whether what stands between two signs was drawn on its own. That happens where the direction changes, and a blank shows it best."""
        between = self.signs[a + 1:b]
        parts = [s.part for s in self.signs[a:b + 1]]
        if 0 in parts or self.mixed.intersection(parts) or parts[0] in self.single and parts[-1] in self.single:
            return None
        return any(s.part not in (parts[0], parts[-1]) for s in [x for x in between if x.text == " "] or between)

    def _other(self, a: int, b: int) -> bool:
        """Whether two signs were surely drawn in different goes."""
        a, b = self.signs[a].part, self.signs[b].part
        return a != b and 0 not in (a, b) and not self.mixed.intersection((a, b))

    def _word(self, stop: int) -> str:
        signs, start = self.signs, stop - 1
        while not signs[start].whole and start and signs[start - 1].kind == "L":
            start -= 1
        return "".join(s.text for s in signs[start:stop]).strip(".,;:()،؛")

    def _ahead(self, start: int) -> str:
        """The word that begins here."""
        stop = start
        while stop < len(self.signs) and self.signs[stop].text != " ":
            stop += 1
        return "".join(s.text for s in self.signs[start:stop]).strip(".,;:()،؛")

    def _unit(self, stop: int) -> bool:
        """Whether the word that ends here is a unit, such as `GB`."""
        return self._word(stop).casefold() in UNITS

    def _name(self, stop: int) -> bool:
        """Whether that word is a name, such as `Windows`. A number behind a name is its version, and nobody counts names."""
        word = self._word(stop)
        return word.casefold() in _NUMBERED or word[:1].isupper() and any(x.islower() for x in word) and len(word) > 2

    def _number(self, start: int, stop: int, context: str) -> bool:
        """Whether the sign between two numbers belongs to them. Behind Arabic letters, a date is written from right to left."""
        if stop - start != 1:
            return False
        found = kind(self.signs[start].text)
        return found == "CS" or found == "ES" and context != "AL" and self.signs[stop].kind == "EN"

    def _edges(self, low: int, start: int, stop: int, high: int, context: str, more: bool) -> tuple[int, int]:
        """What stands beside foreign words and numbers and is read with them, as in `API (REST)`, `30%` and `-5`."""
        signs = self.signs
        first, last = signs[start].kind, signs[stop - 1].kind
        while stop < high and self._together(stop - 1, stop):
            stop += 1
        while start > low and not self.turned and signs[start - 1].text in _OPENING:  # In a text to the left, such a pair would be closed first.
            end = self._closed(start, high, signs[start - 1].text)
            if end > stop:
                break
            start, stop = start - 1, max(stop, end + 1)
        while stop < high:
            text = signs[stop].text
            opening = _OPENING[_CLOSING.index(text)] if text in _CLOSING else ""
            if text in _QUOTED and stop + 1 < high and signs[stop + 1].text in _CLOSING and self._opened(start, stop, _OPENING[_CLOSING.index(signs[stop + 1].text)], signs[stop + 1].text):
                stop += 2
                continue
            if text in _AFTER and last in _NUMBERS or opening and self._opened(start, stop, opening, text) or kind(text[:1]) == "ET" and last == "EN" and context != "AL":
                stop += 1
            elif last == "L" and (text in _CLOSES or text == "." and sum(s.text == " " for s in signs[start:stop]) > 1) and (stop + 1 == high or signs[stop + 1].text == " " or signs[stop + 1].text in _BRACKETS) \
                    and not self._other(stop - 1, stop):  # No text begins with it, so it ends the foreign words.
                stop += 1
                break
            else:
                break
        while start > low and self._together(start - 1, start):
            start -= 1
        if first == "L" or any(s.kind == "L" for s in signs[start:stop]):
            while start > low and signs[start - 1].text in _BEFORE and not self._other(start - 1, start):
                start -= 1
        while start > low and first in _NUMBERS:
            text = signs[start - 1].text
            alone = start - 1 == low and not more or start - 1 > low and signs[start - 2].text == " "
            alone = alone and not (stop - start > 1 and self._together(start, stop - 1) and signs[start - 1].part not in (0, signs[start].part))  # Drawn apart, it is the end of `123-`.
            if text in _SIGNS and alone or kind(text[:1]) == "ET" and text not in _AFTER and context != "AL" and first == "EN":
                start -= 1
            else:
                break
        return start, stop

    def _closed(self, start: int, high: int, opening: str) -> int:
        """Where a bracket ends that stands before this sign. Without an end, the answer is far away."""
        closing, depth = _CLOSING[_OPENING.index(opening)], 1
        for n in range(start, min(high, start + 200)):
            depth += (self.signs[n].text == opening) - (self.signs[n].text == closing)
            if not depth:
                return n
        return high + 1

    def _opened(self, start: int, stop: int, opening: str, closing: str) -> bool:
        """Whether a bracket was opened among these signs. If only its shape is known, it counts behind the first letter."""
        depth, letters = 0, not self.turned
        for sign in self.signs[start:stop]:
            letters = letters or sign.kind == "L"
            if letters:
                depth += (sign.text == opening) - (sign.text == closing)
        return depth > 0

    def _turn(self, sign: Sign) -> Sign:
        if self.turned and not sign.whole and sign.text in _BRACKETS:
            return Sign(sign.text.translate(TURNED), sign.kind, sign.word, sign.part)
        return sign

    # Lines to the right ----------------------------------------------------------------------

    def right(self, low: int, high: int, come: bool = False, onward: bool = False) -> tuple[list[Sign], str]:
        """The same for a line to the right with words that run to the left. A passage of such words can `come` from the line before, or go `onward` in the next one. Then its signs at that end of the line run with it."""
        signs, found, at, context = self.signs, [], low, "L"
        first = high
        if come:  # A line without any letter belongs to the passage as well.
            first = next((n for n in range(low, high) if signs[n].kind in ("L", *_BACKWARD)), next((n for n in range(low, high) if signs[n].kind == "EN"), high))
        while at < high:
            sign = signs[at]
            passage = at == low and first < high and signs[first].kind != "L"
            start = first if passage else self._tail(at, high) if sign.kind == "EN" else self._bracket(low, at, high) if sign.text in _BRACKETS else self._stop(low, at, high) if sign.text in _CLOSES or sign.text == "." else at
            if signs[start].kind not in _BACKWARD and not passage:
                found.append(sign)
                context = "L" if sign.kind == "L" else context
                at += 1
                continue
            end = n = start
            while n < high and signs[n].kind != "L":
                if signs[n].kind in _BACKWARD:
                    end = n
                elif signs[n].text in _BRACKETS and not self._inside(start, n, high):
                    break
                n += 1
            if end + 1 < high and signs[end + 1].text in _BRACKETS and self._inside(start, end + 1, high):
                end += 1
            stop = next((k for k in range(end + 1, high) if signs[k].kind == "L"), high)
            if onward and stop == high:
                end = high - 1
            elif passage:  # A number on the right of a passage that began on the line before comes first on this line.
                number = max((k for k in range(end + 1, stop) if signs[k].kind in _NUMBERS), default=end)
                if number > end and stop < high:
                    self.unsure += [signs[end].word, signs[number].word]
                end = number
            inner, context = self.left(at, end + 1, "R" if passage else "L", inner=True)
            found += inner
            at = end + 1
        return found, context

    def _begin(self, at: int) -> int:
        """Where the word begins that holds a sign."""
        while at and self.signs[at - 1].text != " ":
            at -= 1
        return at

    def _tail(self, at: int, high: int) -> int:
        """A number to the left of such words can be what they end with. Then the blank between them runs to the left as well."""
        signs, stop = self.signs, at
        if any(s.kind == "L" for s in signs[self._begin(at):at]):  # It belongs to a name, such as `plan-7`.
            return at
        while stop < high and signs[stop].kind not in ("L", *_BACKWARD):
            stop += 1
        if stop == high or signs[stop].kind == "L" or not any(s.text == " " for s in signs[at:stop]):
            return at
        blank = next(s for s in signs[at:stop] if s.text == " ")
        if blank.part and blank.part == signs[stop].part:
            return stop
        if not blank.part or blank.part in self.mixed:
            self.unsure += [signs[at].word, signs[stop].word]
        return at

    def _bracket(self, low: int, at: int, high: int) -> int:
        """The first letter of words to the left that end with a bracket, or the same place. Seen from the left, such a pair is closed before it is opened."""
        signs, sign = self.signs, self.signs[at]
        if self.turned or sign.whole or sign.text not in _CLOSING:
            return at
        opening = _OPENING[_CLOSING.index(sign.text)]
        if sum((s.text == opening) - (s.text == sign.text) for s in signs[max(low, at - 200):at]) > 0:
            return at
        for n in range(at + 1, min(high, at + 200)):
            if signs[n].text == opening:
                return next((k for k in range(at + 1, n) if signs[k].kind in _BACKWARD), at)
            if signs[n].text == sign.text or signs[n].kind == "L":
                break
        return at

    def _stop(self, low: int, at: int, high: int) -> int:
        """The first letter of words to the left that end with this full stop or comma, or the same place. No text begins with one."""
        signs = self.signs
        if signs[at].whole or at > low and signs[at - 1].text != " " or at + 1 == high or signs[at + 1].text == " " or signs[at + 1].kind in _NUMBERS:
            return at
        return next((n if signs[n].kind != "L" else at for n in range(at + 1, high) if signs[n].kind in ("L", *_BACKWARD)), at)

    def _inside(self, low: int, at: int, high: int) -> bool:
        """Whether a bracket among words to the left was drawn with them. Its pair would be behind it, seen from the left."""
        signs, sign = self.signs, self.signs[at]
        if not self.turned and not sign.whole and sign.text in _CLOSING:
            stop = next((n for n in range(at + 1, high) if signs[n].kind == "L"), high)
            return any(s.text == _OPENING[_CLOSING.index(sign.text)] for s in signs[at + 1:stop])
        if sign.part:
            return any(n in range(low, high) and signs[n].part == sign.part and signs[n].kind in _BACKWARD for n in (*range(at - 1, max(low, at - 40) - 1, -1), *range(at + 1, min(high, at + 40))))
        return True
