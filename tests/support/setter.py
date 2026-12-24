"""Sets invented text on pages, as words with boxes. The order of the words in a line follows the rules of Unicode, so Arabic stands as on a real page."""
from __future__ import annotations

import random

from kazproof.extract.layout import Sheet, Word
from kazproof.report import bidi


def wide(text: str, size: float) -> float:
    return sum(0.28 if c in " .,:ilj'" else 0.72 if c.isupper() else 0.5 for c in text) * size


def visual(text: str, base: int) -> list[tuple[int, int]]:
    """The places of the letters from left to right, each with its level."""
    levels = bidi.levels(text, base)
    return [(i, levels[i]) for i in bidi.order(levels)]


class Page:
    """`right` pages begin at the right edge. `exact` words know how they were drawn, like those of a program that wrote the page, and others know only their text."""

    def __init__(self, width: float = 595, height: float = 842, right: bool = False, exact: bool = True):
        self.width, self.height, self.right, self.exact = width, height, right, exact
        self.words: list[Word] = []
        self.rules: list[tuple[float, float, float, float]] = []
        self.pictures: list[tuple[float, float, float, float]] = []

    def line(self, text: str, x: float, y: float, size: float = 10, base: int | None = None, whole: bool = False, **more: object) -> float:
        """One line on the height `y`. `x` is where reading begins. The answer is its other end."""
        base = int(self.right) if base is None else base
        total = wide(text, size)
        at = x - total if self.right else x
        if whole:
            self.words.append(Word(text, (at, y - 0.95 * size, at + total, y + 0.25 * size), size, **more))
            return at if self.right else at + total
        found: list[tuple[float, float, list[tuple[int, int]]]] = []
        apart = True
        blanks: list[int] = []
        for i, level in visual(text, base):
            step = wide(text[i], size)
            if text[i] == " ":
                apart = True
                blanks.append(level)
            elif apart:
                found.append((at, at + step, [(i, level)]))
                apart = False
            else:
                left, _, inside = found.pop()
                found.append((left, at + step, [*inside, (i, level)]))
            at += step
        for n, (left, end, inside) in enumerate(found):
            tied = ((found[n - 1][2][-1][1] == blanks[n - 1]) + 2 * (inside[0][1] == blanks[n - 1]) or 4) if n else 0
            drawn, last = [""], inside[0][1]
            for i, level in inside:
                if level != last:
                    drawn.append("")
                    last = level
                drawn[-1] += text[i]
            known = {"base": y, "drawn": tuple(drawn), "tied": tied} if self.exact else {}
            self.words.append(Word("".join(text[i] for i, _ in sorted(inside)), (left, y - 0.95 * size, end, y + 0.25 * size), size, **{**known, **more}))
        return at - total if self.right else at

    def text(self, text: str, x: float, y: float, width: float, size: float = 10, lead: float = 1.3, **more: object) -> float:
        """Lines as long as the width allows. The answer is the height for the next line."""
        held: list[str] = []
        for word in text.split(" "):
            if held and wide(" ".join([*held, word]), size) > width:
                self.line(" ".join(held), x, y, size, **more)
                held, y = [], y + lead * size
            held.append(word)
        self.line(" ".join(held), x, y, size, **more)
        return y + lead * size

    def table(self, rows: list[tuple[str, ...]], xs: tuple[float, ...], y: float, step: float = 16, **more: object) -> float:
        for row in rows:
            for text, x in zip(row, xs):
                if text:
                    self.line(text, x, y, **more)
            y += step
        return y

    def grid(self, xs: tuple[float, ...], ys: tuple[float, ...]) -> None:
        self.rules += [(min(xs), y - 0.25, max(xs), y + 0.25) for y in ys] + [(x - 0.25, min(ys), x + 0.25, max(ys)) for x in xs]

    def sheet(self) -> Sheet:
        return Sheet(self.width, self.height, tuple(self.words), tuple(self.rules), tuple(self.pictures))


def scanned(page: Page, seed: int = 1, scale: float = 300 / 72, noise: int = 3, lean: float = 0.0) -> Sheet:
    """The same page as a recognition program tells it: whole pixels, boxes that differ by some pixels, sizes that differ by some percent, words in no order."""
    chance = random.Random(seed)
    sizes: dict[float, float] = {}
    words = []

    def near(value: float) -> int:
        return round(value) + chance.randint(-noise, noise)
    for word in page.words:
        left, top, right, bottom = (x * scale for x in word.box)
        fall, unit = lean * left, word.size * scale
        top += 0 if word.text[:1].isupper() else 0.12 * unit
        bottom -= 0 if any(x in "gjpqyءحجخعغمو" for x in word.text) else 0.2 * unit
        words.append(Word(word.text, (near(left), near(top + fall), near(right), near(bottom + fall)), unit * sizes.setdefault(word.box[1], chance.uniform(0.95, 1.05)), chance.randint(60, 99)))
    chance.shuffle(words)
    return Sheet(round(page.width * scale), round(page.height * scale), tuple(words), tuple(tuple(near(x * scale) for x in rule) for rule in page.rules))
