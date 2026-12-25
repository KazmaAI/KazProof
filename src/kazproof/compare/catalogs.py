"""Compare the texts of a program in two languages: missing and unfinished ones, expressions, forms for each number, meaning and grammar."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
import re

from ..domain.wire import digest
from ..extract.catalogs import Message, Messages, Slot, bare, categories, markup, slots, spread
from ..extract.languages import GENERIC, language
from ..extract.statements import sentences
from ..extract.text import squash
from .published import Compared, Point, Unit, gravity, quote, tidy
from .translated import WORD, Comparison, Context, Sense, Version, foreign, name_of

VERSION = "2"
NAMED = 5  # keys that the text of a point names
SMALL = {"zero": 0, "one": 1, "two": 2, "=0": 0, "=1": 1, "=2": 2}  # forms that can say their number with a word or not at all
_TOLD = {"missing": "missing", "untranslated": "still in {original}", "draft": "marked as unfinished, so programs show the original", "added": "without an original", "twice": "given twice, and programs use only one of them"}


@dataclass
class Group:
    """Texts with the same defect. A catalog with a hundred missing texts has one defect and not a hundred."""

    severity: str = "Low"
    items: list[tuple[str, int | None, int | None]] = field(default_factory=list)

    def add(self, severity: str, key: str, line: int | None, shown: int | None) -> None:
        self.items.append((key, line, shown))
        self.severity = min(self.severity, severity, key=("High", "Medium", "Low").index)


def _forms(message: Message, tag: str) -> dict[str, str]:
    """Variants by category. Some formats only number them, in the order of the plural rules."""
    if not message.forms:
        return {"": message.text}
    if not all(name.isdigit() for name, _ in message.forms):
        return dict(message.forms)
    names = categories(tag)
    names = names if len(names) == len(message.forms) else names[:-1] if len(names) - 1 == len(message.forms) else ()
    return dict(zip(names, (text for _, text in message.forms))) if names else dict(message.forms)


def _wanted(form: str, theirs: Mapping[str, str]) -> str:
    """The original variant that a form stands for."""
    return next((theirs[n] for n in (form, "other", "") if n in theirs), next(reversed(theirs.values())))


def _single(counted: Mapping[str, Message], other: dict[str, Message]) -> None:
    """A language with one form for every number only has `files_other`. Without its partner this looks like a key of its own."""
    for name, message in counted.items():
        if message.forms and name not in other and (key := next((f"{name}{x}other" for x in "_.#" if f"{name}{x}other" in other), None)):
            other[name] = replace(other.pop(key), key=name)


class Catalogs:
    def __init__(self, left: Messages, right: Messages, tags: tuple[str, str], context: Context, name: str):
        self.left, self.right, self.tags, self.name = left, right, tags, name
        self.rules = Comparison(Version(tags[0], []), Version(tags[1], []), context)
        self.points = self.rules.result.points
        self.groups: dict[str, Group] = {}
        self.version = name_of(tags[1])

    def _group(self, kind: str, severity: str, key: str, line: int | None = None, shown: int | None = None) -> None:
        self.groups.setdefault(kind, Group()).add(severity, key, line, shown)

    def _add(self, kind: str, severity: str, told: str, one: Unit, two: Unit, **more: object) -> None:
        self.rules.add(kind, severity, f"{one.heading[0]}: {told}", one, two, **more)

    def run(self) -> Compared:
        left = {k: m.own for k, m in self.left.items.items() if m.own.text.strip()}
        right = dict(self.right.items)
        _single(left, right)
        _single(right, left)
        found = 0
        for key, one in left.items():
            two = right.get(key)
            if two is None or not any(x.strip() for x in (two.text, *(t for _, t in two.forms))):
                self._group("missing", gravity(bare(one.text), self.tags[0]), key, one.line, two.line if two else None)
                continue
            found += 1
            self._pair(one, two)
        for key, two in right.items():
            if key not in left and two.text.strip():
                self._group("added", "Low", key, None, two.line)
        for message in self.right.twice:
            self._group("twice", "Medium", message.key, None, message.line)
        for kind, group in self.groups.items():
            self._tell(kind, group, len(left))
        if (said := self.right.language) and said.replace("_", "-").casefold().partition("-")[0] != self.tags[1].casefold().partition("-")[0]:
            self.points.append(Point("language", "Medium", said, f"{self.name} says that its texts are in {said}, they should be in {self.tags[1]}", shown=said))
        if self.rules.blind:
            other = self.tags[1] if language(self.tags[1]) is GENERIC else self.tags[0]
            self.points.append(Point("unread", "Medium", other, f"There is no vocabulary for {name_of(other)}, so only keys, expressions, figures and plural forms were compared", open=True, cause=f"unread {other}"))
        return Compared(self.points, written=len(left), found=found)

    def _tell(self, kind: str, group: Group, total: int) -> None:
        keys = [k for k, *_ in group.items]
        listed = ", ".join(k if len(k) <= 60 else f"{k[:59]}\u2026" for k in keys[:NAMED]) + (f" and {len(keys) - NAMED} more" if len(keys) > NAMED else "")
        verb = "text is" if len(keys) == 1 else "texts are"
        of = f" of {total}" if kind in ("missing", "untranslated", "draft") else ""
        told = f"{len(keys)}{of} {self.version} {verb} {_TOLD[kind].format(original=name_of(self.tags[0]))}: {listed}"
        shown = "; ".join(k[:80] for k in keys[:20]) + (f"; {len(keys) - 20} more {digest(keys)[:8]}" if len(keys) > 20 else "")
        self.points.append(Point(kind, group.severity, keys[0], told, group.items[0][1], shown, group.items[0][2], cause=f"{kind} {self.name}"))

    # One text -----------------------------------------------------------------------------------------------

    def _pair(self, one: Message, two: Message) -> None:
        mine, theirs = ({m.key: m for m in spread(x)} for x in (one, two))
        if two.state:
            self._group("draft", "Medium", two.key, one.line, two.line)
        said = two.source[-1][1] if two.source else ""
        if said and not two.state and squash(said) != squash(one.text) and squash(two.source[0][1]) != squash(one.text) and self.left is not self.right:
            self.points.append(Point("stale", "Medium", one.text, f"{two.key}: the {self.version} text was translated from {quote(said)}, the original says {quote(one.text)} now", one.line, two.text, two.line, (two.key,)))
        for key, message in theirs.items():
            self._variants(mine.get(key) or mine.get(re.sub(r"\[\w+\]$", "[other]", key)) or next(iter(mine.values())), message)
        if lost := [k for k in mine if k not in theirs and len(theirs) > 1 and not k.endswith("[other]")]:
            unit = self._unit(one, one.text)
            self._add("plural", "Medium", f"the {self.version} text has no variant for {', '.join(re.findall(r'[[]([^]]*)[]]$', k)[0] for k in lost)}", unit, self._unit(two, two.text))

    @staticmethod
    def _unit(message: Message, text: str) -> Unit:
        words = bare(text)
        return Unit("text", words, tidy(words), message.line, 0, (message.key,), end=len(words))

    def _variants(self, one: Message, two: Message) -> None:
        left, right = _forms(one, self.tags[0]), _forms(two, self.tags[1])
        self._counted(one, two, left, right)
        original = self._unit(one, one.text)
        whole = [t for t in right.values() if t.strip()]
        if whole and all(foreign(bare(t), self.tags[1], self.tags[0], bare(_wanted(n, left))) for n, t in right.items() if t.strip()):
            if not two.state:
                self._group("untranslated", gravity(original.text, self.tags[0]), two.key, one.line, two.line)
            return
        for form in sorted(right, key=lambda n: n not in ("other", "")):  # The general form first. The same defect in another one adds nothing.
            text = right[form]
            if not text.strip():
                continue
            wanted, before = _wanted(form, left), len(self.points)
            small = SMALL.get(form)
            self._slots(self._unit(one, wanted), self._unit(two, text), slots(wanted), slots(text), small is not None or self._one(wanted, text))
            self._markup(self._unit(one, wanted), self._unit(two, text), wanted, text)
            self._words(two, form, text)
            if small is None or form in left:
                self._meaning(self._unit(one, wanted), self._unit(two, text), small)
            if len(self.points) > before:
                break

    def _counted(self, one: Message, two: Message, left: Mapping[str, str], right: Mapping[str, str]) -> None:
        """Forms that the language needs and the text does not have."""
        if len(left) < 2:
            return
        needed = categories(self.tags[1])
        units = self._unit(one, one.text), self._unit(two, two.text)
        if "" in right:
            if len(needed) > 1:
                self._add("plural", "Medium", f"the {self.version} text has one form for every number, {self.version} needs {', '.join(needed)}", *units)
            return
        numbered = all(n.isdigit() for n in right)
        lost = [f"form {n}" for n, t in right.items() if not t.strip()] if numbered else [n for n in needed if not right.get(n, "").strip() and not (n in ("zero", "one", "two") and right.get(f"={SMALL[n]}", "").strip())]
        if numbered and self.right.forms and len(right) != self.right.forms:
            lost.append(f"{self.right.forms} forms as the file promises, it has {len(right)}")
        if lost:
            self._add("plural", "Medium", f"the {self.version} text has no form for {', '.join(lost)}" if not numbered else f"the {self.version} text lacks {', '.join(lost)}", *units)

    def _slots(self, one: Unit, two: Unit, left: list[Slot], right: list[Slot], small: bool) -> None:
        """An expression that the program does not know shows up as it is written or stops the program."""
        mine, theirs = Counter((s.name, s.kind) for s in left), Counter((s.name, s.kind) for s in right)
        lost, extra = [k for k in mine if k not in theirs], [k for k in theirs if k not in mine]
        tell = lambda k: quote(f"%{k[0]}${k[1]}" if k[1] and k[0].isdigit() else k[0])  # noqa: E731
        for name in list(extra):
            if near := next((k for k in lost if k[0] == name[0]), None):
                self._add("placeholder", "High", f"the program fills in {tell(near)}, the {self.version} text expects {tell(name)}", one, two, text=tell(near), shown=tell(name))
                lost.remove(near)
                extra.remove(name)
        if extra:
            known = f", the original has {', '.join(map(tell, mine))}" if mine else ", the original has none"
            self._add("placeholder", "High", f"the {self.version} text uses {', '.join(map(tell, extra))}{known}", one, two, text=tell(extra[0]), shown=two.text)
        elif lost and not (small and len(lost) == 1):
            self._add("placeholder", "Medium", f"the {self.version} text leaves out {', '.join(map(tell, lost))}", one, two, text=tell(lost[0]), shown=two.text)

    def _one(self, original: str, text: str) -> bool:
        """Whether an original for one thing, as `{n} file`, became `one file`."""
        near, far, found = language(self.tags[0]), language(self.tags[1]), slots(original)
        noun = re.match(r"\s+(?:\w+\s+)?([^\W\d_]+)", original[found[0].end:]) if len(found) == 1 else None
        return noun is not None and near.single(noun[1]) and any(far.word(far.numbers, w) == 1 for w in WORD.findall(text))

    def _markup(self, one: Unit, two: Unit, left: str, right: str) -> None:
        mine, theirs = Counter(markup(left)), Counter(markup(right))
        mine.pop("br", None), theirs.pop("br", None)
        if mine != theirs:
            lost, extra = [f"<{x}>" for x in (mine - theirs)], [f"<{x}>" for x in (theirs - mine)]
            told = " and ".join([*([f"leaves out {', '.join(lost)}"] if lost else []), *([f"adds {', '.join(extra)}"] if extra else [])])
            self._add("placeholder", "Medium", f"the {self.version} text {told}", one, two, text=", ".join(lost + extra), shown=right)

    def _words(self, two: Message, form: str, text: str) -> None:
        """Terms and grammar. The number of a form stands in the place where the program writes it."""
        tag = self.tags[1]
        number = SMALL.get(form, language(tag).counts.get(form)) if form else None
        filled = slots(text)
        if number is not None and len(filled) == 1:
            text = f"{text[:filled[0].start]}{number}{text[filled[0].end:]}"
        unit, before = self._unit(two, text), len(self.points)
        self.rules._language(unit)
        self.points[before:] = [replace(p, told=f"{two.key}: {p.told}") for p in self.points[before:]]

    def _meaning(self, one: Unit, two: Unit, small: int | None) -> None:
        before = len(self.points)
        what = f"{one.heading[0]}: the text"
        if max(len(sentences(one.text, language(self.tags[0]), ())), len(sentences(two.text, language(self.tags[1]), ()))) > 1 and not self.rules.blind:
            inner = Comparison(replace(self.rules.left, units=[one]), replace(self.rules.right, units=[two]), self.rules.context).run()
            self.points += [replace(p, told=f"{one.heading[0]}: {p.told[0].lower()}{p.told[1:]}", line=one.line, shown_line=two.line, open=p.open or p.kind in ("missing", "added")) for p in inner.points if p.kind not in ("term", "agreement", "untranslated") and (p.kind, p.text) != ("unread", "place") and (p.kind, p.severity) != ("added", "Low")]
        else:
            self.rules.compare(Sense(one.text, self.tags[0], self.tags[1]), Sense(two.text, self.tags[1], self.tags[0]), one, two, what)
        if small is not None:  # `One file` and `a file` are the same.
            self.points[before:] = [p for p in self.points[before:] if p.kind != "value"]


def compare_catalogs(left: Messages, right: Messages, tags: tuple[str, str], context: Context | None = None, name: str = "The catalog") -> Compared:
    """`left` holds the originals, `right` the same texts in another language."""
    return Catalogs(left, right, tags, context or Context(), name).run()
