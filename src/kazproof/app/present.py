"""What stands today where somebody recorded a sentence. An old sentence is never told as the text of a page that does not hold it.

Nothing here judges. Words that are gone can have been corrected, moved or put in another way, and only a person can say which."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Container, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from difflib import SequenceMatcher
from functools import cached_property
import re
from typing import Any

from ..compare.matching import concepts, unvalued
from ..domain import records as r
from ..domain.errors import IntegrityError, InvalidInput, NotFound
from ..evidence.links import PAIRED
from ..evidence.resolve import cut, quotes, wording
from ..evidence.view import Row, View
from ..extract.languages import key, language, sought
from ..extract.quantities import convert, facts
from ..extract.regions import PROSE
from ..extract.statements import sentences
from ..extract.text import find, squash
from .capture import current_view, view_of

STANDS, CHANGED, GONE, UNREAD = "stands", "changed", "gone", "unread"
SETTLED = ("supported", "out_of_scope")  # verdicts of an earlier audit that ask for nothing
BECAME = (STANDS, UNREAD, CHANGED, GONE)  # what needs somebody most comes first, and a finding with several places is told by the first that fits
ALIKE = 0.6  # share of the words that a sentence has to have in common with the old one, so that it is shown as the most similar one
ABOUT, NEXT = 0.5, 0.4  # shares of the words that name a subject: of the shorter sentence for the most similar one, and of both for what stands at the old line
TITLES = ("heading", "title", "caption", "label", "alt", "description")  # They name what stands below them, and none of them takes the place of a sentence.
WHOLE = 600  # characters of a paragraph that is shown as a whole
LONGEST, SHOWN, AROUND = 2000, 300, 2  # characters that are compared, characters of a passage that is only shown, passages before and after it
UNMAPPED = "the import did not say which source of the project holds this page"
LONGER = "the page has these words only in a longer sentence"
_MARKS = re.compile(r"[*_`\"'\u2018-\u201f\u00ab\u00bb]")
_WORD = re.compile(r"\w+")
_BAR = re.compile("[|\u00a6\t]")


@dataclass(frozen=True)
class Now:
    """`became` is `stands`, `changed` for a page without these words, `gone` for a missing page or `unread` if nobody can tell. `text` is what the page says there now.
    The words can also stand in a longer sentence. A "not" or a condition beside them can make it another one, so that is `unread` as well, and `text` is that sentence."""

    became: str
    text: str = ""
    near: bool = False  # it is the most similar sentence of the page. Otherwise it only stands at the old line, and nothing of it is like the old one
    at: r.Locator | None = None
    path: str = ""
    why: str = ""  # nobody can tell
    unmapped: bool = False  # because the import did not name the source
    corrected: bool = False  # `text` is what the earlier audit itself recorded there later
    valued: bool = False  # nothing is like the old sentence, and `text` is the only sentence of the page with the same value
    before: tuple[str, ...] = ()
    after: tuple[str, ...] = ()

    @property
    def line(self) -> int | None:
        return self.at.line if self.at else None

    def wire(self, source: str) -> dict[str, Any]:
        place = f"{source}/{self.at.label()}" if self.at and self.at.path else f"{source}/{self.path}"
        return {"became": self.became, "text": self.text, "near": self.near, "line": self.line, "place": place, "why": self.why, "unmapped": self.unmapped, "corrected": self.corrected, "valued": self.valued, "before": list(self.before), "after": list(self.after)}


def told(now: Mapping[str, Any]) -> list[str]:
    """The same for somebody at a console, as far as the old sentence is not there any more."""
    if now["became"] == STANDS:
        return []
    if now["became"] == UNREAD and now["text"]:
        return [f"Nobody can tell whether it still stands there: {now['why']}: “{' '.join(now['text'].split())[:SHOWN]}” ({now['place']})"]
    if now["became"] == UNREAD:
        return [f"Nobody can tell whether it still stands there: {now['why']}"]
    if now["became"] == GONE:
        return ["Not in the source now: the page itself"]
    if not now["text"]:
        return ["Not on the page now: this sentence. KazProof found none that is like it"]
    found = "The correction of the earlier audit stands there" if now["corrected"] else "The most similar sentence" if now["near"] else "KazProof found no sentence that is like it. Only this one has the same value and can be the old one in other words" if now["valued"] else "KazProof found no sentence that is like it. At the old place stands now"
    return [f"Not on the page now. {found}: “{' '.join(now['text'].split())[:SHOWN]}” ({now['place']})"]


@dataclass(frozen=True)
class _Passage:
    text: str
    start: int
    end: int
    block: int
    at: int = 0  # where it begins in the text of its block
    form: str = ""
    row: Row | None = None  # the cells of a table side by side. Each of them is a passage of its own as well

    @cached_property
    def bare(self) -> str:
        return _bare(self.text)

    @cached_property
    def squashed(self) -> str:
        return squash(self.text)


@dataclass
class Today:
    """`view` gives the capture of a source that counts, the newest one if nothing else is said."""

    store: Any
    view: Callable[[str], View | None]
    _passages: dict[tuple[str, str, str], list[_Passage]] = field(default_factory=dict)
    known: dict[tuple[str, str, str], frozenset[str]] = field(default_factory=dict)  # sentences by capture, page and language, which never change
    _then: dict[str, View] = field(default_factory=dict)  # former captures, by snapshot

    def of(self, item: r.Occurrence, said: str = "") -> Now:
        """`said` are the words to look for, those that are recorded now if nothing else is given."""
        view, path, recorded = self.view(item.source), item.page or item.locator.path or item.path, self.store.get(item.claim).text
        if view is None:
            unmapped = self.store.get(item.source).connector == "archive"
            return Now(UNREAD, path=path, why=UNMAPPED if unmapped else "the source has no snapshot", unmapped=unmapped)
        followed = item.status == "resolved" and said in ("", recorded)
        carried = item.method == "import" and (said or recorded) in (self.said(item.id), last := self.corrected(item.id))  # Nobody here has seen the page of that time, so its first capture does not tell whether the sentence was the same.
        if item.method in PAIRED or followed and not carried and item.snapshot == view.snapshot:
            return Now(STANDS, path=path, at=item.locator)
        if why := view.unread(path):
            return Now(UNREAD, path=path, why=why)
        if view.entry(path) is None:
            return Now(GONE, path=path)
        try:
            known: Container[str] | None = () if carried else None
            if followed and not carried and item.snapshot and item.locator.start_byte is not None:  # What was read there, because a record can say it in fewer words.
                if (then := self._then.get(item.snapshot)) is None:
                    then = self._then[item.snapshot] = view_of(self.store, self.store.get(item.snapshot))
                if (old := then.entry(path)) is not None and old.blob == view.entries[path].blob:
                    return Now(STANDS, path=path, at=item.locator)
                said = wording(then, item.locator, item.quote_digest)
                known = {_bare(p.text) for p in self.longer(then, path, said, item.language) or ()} if old is not None else None
            found = self._look(view, path, said or recorded, item, known)
            if found.became == CHANGED and carried and last not in ("", said or recorded) and (at := self.holds(view, path, last, item.language, item.locator.start_line or 0)) is not None:
                return Now(CHANGED, squash(last)[:LONGEST], True, at, path, corrected=True)
            return found
        except (InvalidInput, NotFound, IntegrityError, KeyError) as error:
            return Now(UNREAD, path=path, why=str(error))

    def _look(self, view: View, path: str, said: str, item: r.Occurrence, known: Container[str] | None = None) -> Now:
        """`known` are the longer sentences in which the words stood when somebody here read them. Without them nobody looks for a longer one."""
        line, text = item.locator.start_line, view.text(path)
        passages = self.passages(view, path, item.language)
        if (at := self.holds(view, path, said, item.language, line or 0)) is not None:
            longer = [p for p in self.longer(view, path, said, item.language) or () if _bare(p.text) not in known] if known is not None else []
            if not longer:
                return Now(STANDS, path=path, at=at)
            found = min(longer, key=lambda p: abs(text.line_of(p.start) - (line or 0)))
            return self._beside(view, path, passages, found, UNREAD, True)
        found, near = _nearest(passages, said, item.language, lambda p: abs(text.line_of(p.start) - (line or 0))), True
        if found is None and (valued := _valued(passages, said, item.language)) is not None:
            return replace(self._beside(view, path, passages, valued, CHANGED, False), valued=True)
        if found is None and line and view.transcript(path) is None:
            found, near = self._at_line(view, path, passages, said, item), False
        if found is None:
            return Now(CHANGED, path=path)
        return self._beside(view, path, passages, found, CHANGED, near)

    def _at_line(self, view: View, path: str, passages: Iterable[_Passage], said: str, item: r.Occurrence) -> _Passage | None:
        """What stands at the old line, as long as it is still the same part of the page. Other old sentences of the page tell that by where they stand now, and without them the subject does."""
        text, line = view.text(path), item.locator.start_line
        here = [p for p in passages if p.form not in TITLES and text.line_of(p.start) <= line <= text.line_of(max(p.start, p.end - 1))]
        if any(p.row for p in here):
            here = [p for p in here if p.row or p.form != "cell"]
        if not here:
            return None
        moved, found = self._moved(view, path, item), max(here, key=lambda p: _shared(said, p.text, item.language)[1])
        if moved or moved is None and _shared(said, found.text, item.language)[1] < NEXT:
            return None
        return next((p for p in reversed(here) if p.block == found.block and len(p.text) <= WHOLE), found)  # Nobody can say which sentence of a line took the place of the old one, so all of them are shown.

    def _moved(self, view: View, path: str, item: r.Occurrence) -> int | None:
        """By how many lines the page has moved around an old sentence, as the nearest ones above and below it tell. Nothing if no other sentence of an earlier audit tells it."""
        text, line, shifts = view.text(path), item.locator.start_line, {}
        for old, said, tag in self._read_there.get((item.source, item.path), ()):
            if old == line or (at := self.holds(view, path, said, tag, old)) is None or at.start_line is None:
                continue
            side = old > line
            if side not in shifts or abs(old - line) < shifts[side][0]:
                shifts[side] = abs(old - line), at.start_line - old
        before, after = (shifts[x][1] if x in shifts else None for x in (False, True))
        return before or after  # Only one below the line proves that nothing came in above it.

    @cached_property
    def _read_there(self) -> dict[tuple[str, str], list[tuple[int, str, str]]]:
        """The lines at which earlier audits had read their sentences, by source and page."""
        found = defaultdict(list)
        for _, ref, method in self.store.values("decision", "occurrence", "method"):
            if method == "import" and (then := self.store.get(ref)).locator.start_line:
                found[then.source, then.path].append((then.locator.start_line, self.store.get(then.claim).text, then.language))
        return found

    def _beside(self, view: View, path: str, passages: Iterable[_Passage], found: _Passage, became: str, near: bool) -> Now:
        """A passage of today with its neighbours."""
        if found.row:  # The neighbours of a row are rows and paragraphs, and none of its own cells.
            passages = [p for p in passages if p.row or p.form != "cell"]
        whole = {p.block: p for p in passages if p.block != found.block and (found.row or not p.row)}  # The last passage of a block stands for it, which is all that its neighbours need.
        beside = lambda blocks: tuple(squash(whole[b].text)[:SHOWN] for b in blocks)  # noqa: E731
        return Now(became, squash(found.text)[:LONGEST], near, view.locate(path, found.start, found.end), path, LONGER if became == UNREAD else "",
                   before=beside(sorted(b for b in whole if b < found.block)[-AROUND:]), after=beside(sorted(b for b in whole if b > found.block)[:AROUND]))

    def holds(self, view: View, path: str, said: str, tag: str, line: int = 0) -> r.Locator | None:
        """Where a page has these words, the place closest to the line. Another quotation mark or a missing full stop is no correction."""
        text = view.text(path)
        if hits := [h for h in quotes(view, path, said) if not cut(text.text, h.start, h.end)]:
            hit = min(hits, key=lambda h: abs(text.line_of(h.start) - line))
            return view.locate(path, hit.start, hit.end, heading=hit.chain)
        plain = _bare(said)
        same = min((p for p in self.passages(view, path, tag) if p.bare == plain or p.row and p.row.is_said(_bare(said))), key=lambda p: abs(text.line_of(p.start) - line), default=None)
        return view.locate(path, same.start, same.end) if same else None

    def longer(self, view: View, path: str, said: str, tag: str) -> list[_Passage] | None:
        """The sentences that hold these words and more, or nothing if a sentence has them alone. A file that is no document has no sentences."""
        if not view.is_document(path):
            return None
        found, plain, wanted = [], _bare(said), squash(said)
        blocks: dict[int, list[_Passage]] = defaultdict(list)
        for p in self.passages(view, path, tag):
            if p.bare == plain or p.row and p.row.is_said(plain):
                return None
            if not p.row:
                blocks[p.block].append(p)
        for *parts, whole in blocks.values():
            for a, b in find(whole.text, said) if wanted in whole.squashed else ():
                if cut(whole.text, a, b):
                    continue
                around = [p for p in parts if p.at < b and a < p.at + len(p.text)] or [whole]
                if not _WORD.search(whole.text[around[0].at:a] + " " + whole.text[b:around[-1].at + len(around[-1].text)]):
                    return None
                found.append(around[0] if len(around) == 1 else whole)
        return found

    def alone(self, item: r.Occurrence, text: str) -> bool:
        """Whether the page has these words as a sentence of their own. This is the quick answer for most of thousands of statements, and `of` is asked for the others."""
        view, path = self.view(item.source), item.page or item.locator.path or item.path
        if view is None or view.entry(path) is None or view.unread(path) or not view.is_document(path):
            return False
        name = (view.snapshot, path, item.language)
        try:
            if name not in self.known:
                self.known[name] = frozenset(p.bare for p in self.passages(view, path, item.language))
        except (InvalidInput, NotFound, IntegrityError, KeyError):
            return False
        return _bare(text) in self.known[name]

    def beside(self, item: r.Occurrence) -> dict[str, Any]:
        """What has to stand beside the recorded words of a statement if its page does not have them now, and nothing otherwise."""
        now = self.of(item)
        return {} if now.became == STANDS else {"today": now.wire(item.source.partition(":")[2])}

    def passages(self, view: View, path: str, tag: str) -> list[_Passage]:
        """Every sentence of a document, and each paragraph as a whole behind its sentences. A file that is no document has its lines."""
        name = (view.snapshot, path, tag)
        if name not in self._passages:
            self._passages[name] = list(_read(view, path, tag))
        return self._passages[name]

    # An earlier audit ----------------------------------------------------------------------------------------------

    def audited(self, occurrence: str) -> r.Decision | None:
        """What the earlier audit wrote down about a place, whoever answered since."""
        return next((d for d in self.store.referrers(occurrence, kind="decision", role="occurrence") if d.method == "import"), None)

    def said(self, occurrence: str) -> str:
        """The sentence that the earlier audit had read there. The record itself follows its page after a correction.
        If a later pass of that audit found the sentence corrected, this is the one that an earlier pass had called wrong. One that a later pass called wrong again counts as that pass had read it."""
        found = self.audited(occurrence)
        if found is None:
            return ""
        wrong = found if found.verdict not in SETTLED else next((d for d in reversed(self.store.history(found.id)) if d.verdict not in SETTLED), found)
        return self._words(wrong)

    def corrected(self, occurrence: str) -> str:
        """What the earlier audit itself recorded there later in place of the wrong sentence, or nothing."""
        found = self.audited(occurrence)
        last = self._words(found) if found is not None else ""
        return "" if last == self.said(occurrence) else last

    def _words(self, decision: r.Decision) -> str:
        return self.store.get(self.store.get(decision.occurrence).claim).text

    @cached_property
    def _equal(self) -> dict[str, list[str]]:
        """Places by the words that KazProof read there itself."""
        words = {ident: squash(text) for ident, text in self.store.values("claim", "text")}
        found = defaultdict(list)
        for ident, claim, state, status, method in self.store.values("occurrence", "claim", "state", "status", "method"):
            if state != "removed" and status == "resolved" and method not in PAIRED:
                found[words[r.split_ref(claim)[0]]].append(ident)
        return found

    def elsewhere(self, item: r.Occurrence, said: str) -> list[r.Occurrence]:
        """Other documents that say the same, word for word. A page that got another name is found this way."""
        found = [o for o in map(self.store.get, self._equal.get(squash(said), ())) if o.id != item.id and (o.source, o.locator.path) != (item.source, item.page or item.locator.path or item.path)]
        return [o for o in found if self.of(o).became == STANDS]


def same(one: str, other: str) -> bool:
    """Whether two sentences have the same words, whatever marks and quotation signs stand around them."""
    return bool(_bare(one)) and _bare(one) == _bare(other)


def _bare(text: str) -> str:
    return squash(_MARKS.sub("", sought(text))).strip(" .。")


def _read(view: View, path: str, tag: str) -> Iterator[_Passage]:
    if not view.is_document(path):
        text, at = view.text(path).text, 0
        for number, line in enumerate(text.splitlines(keepends=True)):
            if line.strip():
                yield _Passage(line, at, at + len(line.rstrip("\r\n")), number)
            at += len(line)
        return
    rows = {x.blocks[-1]: x for x in view.rows(path)}
    inside = {n for x in rows.values() for n in x.blocks}
    for number, block in enumerate(view.document(path).blocks):
        if block.status != "parsed" or block.form not in PROSE or not block.text.strip():
            continue
        ranges, form = sentences(block.text, language(str(block.attrs.get("language") or "") or tag), block.codes), "cell" if number in inside else block.form
        yield from (_Passage(block.text[a:b], *block.source(a, b), number, a, form) for a, b in ranges if len(ranges) > 1)
        yield _Passage(block.text, block.start, block.end, number, form=form)
        if (row := rows.get(number)) is not None:
            yield _Passage(row.text, row.start, row.end, number, form="row", row=replace(row, cells=tuple(map(_bare, row.cells))))


def _subject(text: str, tag: str) -> frozenset[str]:
    """The words that name what a sentence is about. A verb such as `stay` fits everything, so it only counts if nothing else is left."""
    pack, text = language(tag), unvalued(text, tag)
    named = _WORD.sub(lambda x: " " if pack.has(pack.verbs, key(x[0])) else x[0], text)
    return concepts(named, tag)[0] or concepts(text, tag)[0]


def _shared(one: str, other: str, tag: str) -> tuple[float, float]:
    """How much two sentences have in common of the words that name a subject: the share of the shorter one, and that of both together. Numbers, units and small words name none."""
    left, right = (_subject(x[:LONGEST], tag) for x in (one, other))
    common = len(left & right)
    return (common / min(len(left), len(right)) if left and right else float(left == right)), 2 * common / (len(left) + len(right) or 1)


def values(text: str, tag: str) -> list[tuple[Decimal, str]]:
    """The amounts of a sentence with their units. A bare number is on too many places of a page to say anything."""
    return [(f.value, f.unit) for f in facts(text, tag) if f.unit and f.value is not None and f.high is None and not f.ambiguous]


def shares(one: Iterable[tuple[Decimal, str]], other: Iterable[tuple[Decimal, str]]) -> bool:
    """Whether an amount stands on both sides. Two weeks and 14 days are one."""
    return any(convert(value, unit, to) == amount for value, unit in one for amount, to in other)


def _valued(passages: Iterable[_Passage], said: str, tag: str) -> _Passage | None:
    """The sentence that has the old value, if the page has only one."""
    wanted, found = values(said[:LONGEST], tag), {}
    for item in passages if wanted else ():
        if not (item.row or item.form in TITLES) and shares(wanted, values(item.text[:LONGEST], tag)):
            found.setdefault(item.bare, item)
    alone = [x for x in found.values() if not any(o is not x and o.block == x.block and o.start >= x.start and o.end <= x.end for o in found.values())]  # A sentence counts, and not its paragraph as well.
    return alone[0] if len(alone) == 1 else None


def _nearest(passages: list[_Passage], said: str, tag: str, away: Callable[[_Passage], int]) -> _Passage | None:
    """The passage about the same subject that has most words in common with the old sentence, and of equal ones the closest."""
    wanted, cells = _WORD.findall(sought(said[:LONGEST])), [x for x in map(_bare, _BAR.split(said)) if x]
    counted, best, found = Counter(wanted), (ALIKE, -10 ** 9), None
    plain = _bare(said)
    label = max((x for p in passages if p.row and plain.startswith(x := p.row.cells[0]) and not plain[len(x):len(x) + 1].isalnum()), key=len, default=None)
    for item in passages:
        if label is not None and (item.row.cells[0] != label if item.row else item.bare == label != plain):
            continue  # The old row still has a place of its own. Another one with the same values is about something else, and its name alone says nothing.
        words = _WORD.findall(sought(item.text[:LONGEST]))
        same = item.row is not None and len(cells) == len(item.row.cells) and cells[0] == item.row.cells[0]  # The first cell names what a row is about, and the others are its values.
        if not words or not same and 2 * sum((counted & Counter(words)).values()) / (len(words) + len(wanted)) < best[0]:
            continue  # Its ratio cannot be better, whatever the order of the words is.
        ratio = SequenceMatcher(None, wanted, words, autojunk=False).ratio()
        rank = max(ratio, ALIKE) if same else ratio, -away(item)
        if rank > best and (same or _shared(said, item.text, tag)[0] >= ABOUT):
            best, found = rank, item
    return found


def newest(store: Any) -> Today:
    """The newest capture of each source."""
    kept: dict[str, View | None] = {}

    def view(source: str) -> View | None:
        if source not in kept:
            kept[source] = current_view(store, source)
        return kept[source]
    return Today(store, view)


def whole(found: Iterable[Now]) -> str:
    """What became of a finding with several places: it is still there as long as one of them has the old words."""
    states = {x.became for x in found}
    return next((x for x in BECAME if x in states), UNREAD)
