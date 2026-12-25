"""An answer about one page, taken apart into answers about single questions. Nothing is checked or stored here: each of them passes the same checks as an answer of its own."""
from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
import re
from typing import Any

from ..domain.errors import InvalidInput
from ..evidence import judged
from ..extract.text import squash
from ..storage.store import Store
from . import judge_fields, judge_texts
from .judge_code import AGAIN, Programs
from .judge_package import open_in, waits_by_place
from .judge_queue import Wait
from .judge_sheets import Asked, Book, File, Hung, Sheet

LISTS = ("wrong", "supported", "partial", "no_claim", "undecided")
FIELDS = ("package", *LISTS, "look", "looked")
SAID = {"supported": "supported", "partial": "partial", "no_claim": "no_claim", "undecided": "insufficient"}
WRONG = ("contradicted", "different", "conflict")
MOST = 2000  # sentences that one answer can name
CHANGED = "the page or its questions changed since the package was made. Take the package again"
TWICE = "it stands in more than one place of the answer. Only different can stand beside contradicted or conflict"


@dataclass
class Entry:
    """One member of the answer, for one or several sentences."""

    names: tuple[str, ...]
    verdict: str
    row: Mapping[str, Any]
    notes: tuple[str, ...] = ()  # what in its small fields could not be used


@dataclass
class Given:
    """An answer about one question, in the form that every question has."""

    ident: str
    row: dict[str, Any]
    name: str = ""  # Q3
    needs: tuple[str, ...] = ()  # other answers without which this one says nothing
    versions: bool = False  # two versions of one page differ, and nothing that decides is quoted
    lacks: tuple[str, ...] = ()  # pages that do not have the sentence at all
    beside: bool = False  # nothing decides it, and its other language lacks it or says something else
    quiet: bool = False  # a consequence of another answer, which is not refused by itself
    notes: tuple[str, ...] = ()


@dataclass
class Read:
    given: list[Given] = field(default_factory=list)
    refused: list[tuple[str, str]] = field(default_factory=list)  # name and reason
    missing: list[str] = field(default_factory=list)
    again: list[str] = field(default_factory=list)  # undecided sentences for which the judge asks for more files
    files: list[File] = field(default_factory=list)  # these files
    package: str = ""


def is_page(row: Any) -> bool:
    return isinstance(row, Mapping) and "package" in row


def opened(book: Book, name: Any) -> tuple[Sheet, int]:
    """The page that a package was about, if it still has the same questions."""
    title, _, _ = name.rpartition("@") if isinstance(name, str) else ("", "", "")
    if not title:
        raise InvalidInput('"package" is the name at the head of the package, copied as it stands')
    part = 0
    try:
        sheet = book.sheet(title)
    except InvalidInput:
        title, _, number = title.rpartition("#")
        if not number.isdecimal():
            raise InvalidInput(CHANGED) from None
        try:
            sheet, part = book.sheet(title), int(number) - 1
        except InvalidInput:
            raise InvalidInput(CHANGED) from None
    if not 0 <= part < len(sheet.parts) or sheet.package(part) != name:
        raise InvalidInput(CHANGED)
    return sheet, part


def names(value: Any) -> tuple[str, ...]:
    """`Q3`, or a list of them."""
    found = [value] if isinstance(value, str) else list(value) if isinstance(value, (list, tuple)) else []
    if not found or len(found) > MOST or any(not isinstance(x, str) or not re.fullmatch(r"\s*\[?[Qq]\d{1,6}\]?\s*", x) for x in found):
        raise InvalidInput('"q" is the number of a sentence such as "Q3", or a list of them')
    return tuple(dict.fromkeys(x.strip().strip("[]").upper() for x in found))


class Reader:
    def __init__(self, store: Store, book: Book, waits: Iterable[Wait], every: Iterable[Wait], agent: str):
        self.store, self.book, self.maker = store, book, book.maker
        self.waits, self.every = waits_by_place(waits), waits_by_place(every)

    def read(self, data: Mapping[str, Any], *, looked: Iterable[File], hung: set[str] | None = None, programs: Programs | None = None) -> Read:
        """Raises if the answer as a whole is about another state of the page. `hung` are the differences that the judge saw, if it did not see all. `programs` has the files that the judge can still ask for."""
        sheet, part = opened(self.book, data.get("package"))
        result = Read(package=data["package"])
        named = sheet.by_name()
        entries = self._entries(sheet, named, data, result)
        looked = list(looked)
        result.files = self._wanted(data, programs, looked, result) if programs is not None else []
        if result.files:
            result.again = [n for n, said in entries.items() if [e.verdict for e in said] == [SAID["undecided"]]]
            result.files = result.files if result.again else []
            entries = {n: said for n, said in entries.items() if n not in result.again}
        read = [f"{s}/{p}" for s, p in looked]
        more = data.get("looked")
        if isinstance(more, list) and all(isinstance(x, str) for x in more):
            letters = {sheet.letter(f): f for f in sheet.files}
            more = ["/".join(f) if (f := judge_fields.page(x, letters)) is not None else x for x in more]
            read = list(dict.fromkeys([*more, *read]))
        elif more is not None:
            result.refused.append(("looked", "looked is a list with names of files"))
        one = _One(self, sheet, named, entries, read, hung, {*result.again})
        result.given = one.all()
        answered = {*entries, *result.again, *(n for n, _ in result.refused), *one.settled}
        result.missing = [q.name for q in open_in(sheet, part, self.waits) if q.name not in answered]
        return result

    @staticmethod
    def _wanted(data: Mapping[str, Any], programs: Programs, looked: Collection[File], result: Read) -> list[File]:
        """Files that the judge asks for and did not see. A name that is none is no reason to refuse anything."""
        named = data.get("look")
        if named is not None and not isinstance(named, list):
            result.refused.append(("look", "look is a list with names of files"))
            return []
        found = [tuple(x.strip().replace("\\", "/").removeprefix("./").split("/", 1)) for x in named or () if isinstance(x, str) and "/" in x]
        return [f for f in dict.fromkeys(found) if f not in looked and programs.has(f)][:AGAIN]

    def _entries(self, sheet: Sheet, named: Mapping[str, Asked], data: Mapping[str, Any], result: Read) -> dict[str, list[Entry]]:
        found: dict[str, list[Entry]] = {}
        result.refused += [(str(k)[:40], f"there is no field {ascii(str(k))[1:-1][:40]}. The fields are {', '.join(FIELDS)}") for k in data if k not in FIELDS]
        for place in LISTS:
            rows = data.get(place)
            if rows is None:
                continue
            if not isinstance(rows, list):
                result.refused.append((place, f"{place} is no list"))
                continue
            for n, row in enumerate(rows, 1):
                plain_ = isinstance(row, str)
                try:
                    if plain_ and place in ("wrong", "partial"):
                        raise InvalidInput(f'an entry of {place} is an object with "q", "reason" and "proof"')
                    if not plain_ and not isinstance(row, Mapping):
                        raise InvalidInput("an entry is the number of a sentence or an object")
                    said = names(row if plain_ else row.get("q"))
                    body = {} if plain_ else {k: v for k, v in row.items() if k != "q"}
                    verdict = body.pop("verdict", None) if place == "wrong" else SAID[place]
                    if place == "wrong" and verdict not in WRONG:
                        raise InvalidInput(f"verdict expects one of {', '.join(WRONG)}, not {judge_fields.told(verdict)}")
                    if place != "wrong" and body.pop("verdict", verdict) not in (verdict, place):
                        raise InvalidInput(f"an entry of {place} needs no verdict")
                except InvalidInput as error:
                    known = [] if plain_ or not isinstance(row, Mapping) else [row["q"]] if isinstance(row.get("q"), str) else row["q"] if isinstance(row.get("q"), list) else []
                    result.refused += [(x, str(error)) for x in known if isinstance(x, str) and x in named] or [(f"{place} {n}", str(error))]
                    continue
                body, notes = judge_fields.tidied(body, place == "wrong")
                entry = Entry(said, verdict, body, tuple(notes))
                for name in said:
                    if name not in named:
                        result.refused.append((name, "this package has no such sentence"))
                    else:
                        found.setdefault(name, []).append(entry)
        for name, said in list(found.items()):
            distinct = [e for i, e in enumerate(said) if not any(e.verdict == x.verdict and e.row == x.row for x in said[:i])]
            if len(distinct) > 1 and not (len(distinct) == 2 and sorted(e.verdict == "different" for e in distinct) == [False, True] and all(e.verdict in WRONG for e in distinct)):
                result.refused.append((name, TWICE))
                del found[name]
            else:
                found[name] = sorted(distinct, key=lambda e: e.verdict == "different")
        return found


class _One:
    """The answers about one page."""

    def __init__(self, reader: Reader, sheet: Sheet, named: Mapping[str, Asked], entries: Mapping[str, list[Entry]], looked: list[str], seen: set[str] | None, again: set[str]):
        self.reader, self.store, self.maker, self.sheet, self.named, self.entries, self.looked, self.seen, self.again = reader, reader.store, reader.maker, sheet, named, entries, looked, seen, again
        self.letters = {sheet.letter(f): f for f in sheet.files}
        self.told: dict[int, list[Hung]] = {}  # differences that an entry decided, by the entry
        self.settled: set[str] = set()  # sentences that were left out and belong to another one

    # Files ---------------------------------------------------------------------------------------------------------

    def file(self, name: Any) -> File | None:
        """A page by its letter, by its name, or by both as the package shows them."""
        return judge_fields.page(name, self.letters) if isinstance(name, str) else None

    def proof(self, entry: Entry) -> Any:
        """The quotations with the names of the files. Whatever is wrong with them is said by the check."""
        rows = entry.row.get("proof")
        if not isinstance(rows, list):
            return rows
        result = []
        for x in rows:
            file = self.file(x.get("file")) if isinstance(x, Mapping) else None
            if file is None:
                result.append(x)
            elif entry.verdict != "different" or file not in self.sheet.unread and str(x.get("quote") or "").strip():  # Of a page that does not have the words, nothing can be quoted.
                result.append({**x, "file": "/".join(file), **self._line(entry, file, x)})
        return result

    def _line(self, entry: Entry, file: File, row: Mapping[str, Any]) -> dict[str, int]:
        """Words that stand on a page more than once are those in the line of the sentence that the answer is about."""
        if row.get("line") is not None or not isinstance(row.get("quote"), str) or not (words := squash(row["quote"])):
            return {}
        lines = {n: squash(x) for n, x in self.sheet.texts[file] if words in squash(x)}
        own = [q for name in entry.names if (q := self.named.get(name)) is not None]
        near = {q.line for q in (*own, *(self.named[n] for q in own for h in q.hung for n in h.related)) if q.file == file} & lines.keys()
        if len(lines) > 1 and not near and entry.verdict == "different":  # A whole page is missing elsewhere, and any of its words show that it is here.
            near = lines.keys()
        return {"line": min(near)} if len(lines) > 1 and near else {}

    def quoted(self, entry: Entry) -> set[File]:
        rows = self.proof(entry)
        return {f for x in rows if isinstance(x, Mapping) and (f := self.file(x.get("file"))) is not None} if isinstance(rows, list) else set()

    def decisive(self, entry: Entry) -> list[Any]:
        """Quotations from texts that decide."""
        rows = self.proof(entry)
        return [x for x in rows if isinstance(x, Mapping) and isinstance(x.get("file"), str) and self.file(x["file"]) is None and x["file"].partition("/")[0] in self.maker.near.deciding] if isinstance(rows, list) else []

    def change(self, entry: Entry, q: Asked) -> tuple[frozenset[File], str]:
        """The pages that have to change, or else `other`, `rule`, `code` or `none`."""
        files, word, _ = judge_fields.pages(entry.row.get("change"), self.letters)
        if word == "page":
            return frozenset({q.file}), ""
        if word == "other" and len(self.sheet.files) == 2:
            return frozenset(f for f in self.sheet.files if f != q.file), ""
        return files, word

    def _notes(self, entry: Entry) -> tuple[str, ...]:
        said = entry.row.get("change")
        clear = judge_fields.pages(said, self.letters)[2]
        return entry.notes if clear or entry.verdict not in WRONG else (*entry.notes, f"change {judge_fields.told(said)} names no page, rule or code, so none is stored")

    # Answers -------------------------------------------------------------------------------------------------------

    def all(self) -> list[Given]:
        own, other = self.reader.every
        waits = self.reader.waits
        hung = [(q, h) for q in self.sheet.asked for h in q.hung if h.wait in other and (self.seen is None or h.wait in self.seen)]
        later: list[Given] = []
        plans: list[tuple[Asked, Hung, Entry, Asked]] = []  # confirmed differences, each with the entry and the sentence of it
        for q, h in hung:
            if h.alone:
                if q.name in self.entries:
                    later.append(self._alone(q, h, self.entries[q.name][0]))
                continue
            related = [self.named[n] for n in h.related]
            if not any(x.name in self.entries for x in related):
                continue
            entry = self._confirming(h, related)
            if entry is not None:
                plans.append((q, h, *entry))
                continue
            if any(x.name not in self.entries and x.occurrence.id in waits[0] for x in related):
                continue  # The other side was left out, so nobody compared both.
            if not h.lacks and not h.loose and (stored := self._stored(related)) is not None:
                later.append(stored(q, h))
                continue
            unasked = [e for x in related if x.occurrence is not None and x.occurrence.id not in waits[0] for e in self.entries.get(x.name, ())]
            quoted = [p for e in unasked for p in self.proof(e) or ()] if all(isinstance(self.proof(e), (list, type(None))) for e in unasked) else []  # Nothing else checks what is quoted for such a sentence.
            agreed = any(self._agrees(e, h) for x in related for e in self.entries.get(x.name, ()))
            there = self._told_there(h, related)
            later.append(self._given(q, h, "same", {"reason": f"{judge_texts.REASONS['again']} {self._reason(there)}".strip() if there else judge_texts.REASONS["both" if agreed else "same"], **({"proof": quoted} if quoted else {})}, related))
        chosen = self._chosen(plans)
        for (q, h, entry, by), first in zip(plans, chosen, strict=True):
            self.told.setdefault(id(entry), []).append(h)
            later.append(self._different(q, h, entry, by) if first else self._given(q, h, "same", {"reason": f"{judge_texts.REASONS['again']} {self._reason(entry)}".strip()}, (by,)))
        result = []
        for name, said in self.entries.items():
            q = self.named[name]
            if q.occurrence is None:
                continue
            if q.occurrence.id not in waits[0] and (any(h.wait in waits[1] for h in q.hung) or q.hung and q.occurrence.id not in own):
                continue  # Only the difference was asked, because the sentence was judged before or says nothing that could be judged.
            result.append(self._sentence(q, said[0]))
        for name in self.settled:
            result.append(self._sentence(self.named[name], next(e for h in self._around(name) for x in h.related if x in self.entries for e in self.entries[x] if e.verdict == "different")))
        order = {q.name: n for n, q in enumerate(self.sheet.asked)}
        return sorted([*result, *later], key=lambda g: (order.get(g.name, 0), bool(g.needs)))

    def _reason(self, entry: Entry) -> str:
        said = entry.row.get("reason")
        return said if isinstance(said, str) else ""

    def _around(self, name: str) -> list[Hung]:
        return [h for q in self.sheet.asked for h in q.hung if name in h.related]

    def _confirming(self, h: Hung, related: list[Asked]) -> tuple[Entry, Asked] | None:
        """The entry that says that there is a difference. If something is said to be missing, only the word itself says that."""
        for x in related:
            if (found := next((e for e in self.entries.get(x.name, ()) if e.verdict == "different"), None)) is not None:
                if h.lacks:  # Sentences of a passage that is missing elsewhere need no answer of their own. The package says that.
                    self.settled |= {y.name for y in related if y.name not in self.entries and y.name not in self.again and y.occurrence.id in self.reader.waits[0]}
                return found, x
        for x in related if h.lacks else ():  # Rules did not find the sentence on the other page. If a text that decides proves only this one wrong, the other page says something else or nothing, as anywhere else.
            for e in self.entries.get(x.name, ()):
                if self._only_here(e, x, h):
                    return e, x
        for x in related if not h.lacks else ():
            for e in self.entries.get(x.name, ()):
                if e.verdict in ("contradicted", "conflict") and not self._agrees(e, h) and (not h.loose or e.verdict == "conflict" or self._speaks_of(e, [y for y in related if y is not x], h)):
                    return e, x
        return None

    def _shares(self, one: Entry, other: Entry) -> bool:
        """Whether both quote the same words of a text that decides."""
        rows = [[(str(x["file"]), squash(str(x.get("quote") or ""))) for x in self.decisive(e)] for e in (one, other)]
        return any(f == g and a and b and (a in b or b in a) for f, a in rows[0] for g, b in rows[1])

    def _wrong_on(self, page: File) -> list[Entry]:
        """What was said to be wrong on one page by a text that decides."""
        return list({id(e): e for name, said in self.entries.items() if self.named[name].file == page for e in said if e.verdict == "contradicted" and self.decisive(e)}.values())

    def _only_here(self, entry: Entry, x: Asked, h: Hung) -> bool:
        if entry.verdict != "contradicted" or not self.decisive(entry):
            return False
        files, word = self.change(entry, x)
        cause = lambda row: squash(str(row.get("cause") or "")).casefold()  # noqa: E731
        if h.lacks in files or word in ("other", "rule", "code"):
            return False
        if any(e is entry or self._shares(e, entry) or cause(e.row) and cause(e.row) == cause(entry.row) for e in self._wrong_on(h.lacks)):
            return False
        before = [d for q in self.sheet.asked if q.file == h.lacks and q.occurrence is not None and q.name not in self.entries for d in self.store.referrers(q.occurrence.id, kind="decision", role="occurrence")]
        return not any(d.method in judged.SPOKEN and d.verdict == "contradicted" and cause(d.extra or {}) == cause(entry.row) for d in before)

    def _told_there(self, h: Hung, related: list[Asked]) -> Entry | None:
        """The mistake on the other page that this right sentence was compared with, by the same words that decide."""
        said = [e for x in related for e in self.entries.get(x.name, ()) if e.verdict == "supported"]
        return next((w for w in self._wrong_on(h.lacks) for e in said if self._shares(e, w)), None) if h.lacks and said else None

    def _agrees(self, entry: Entry, h: Hung) -> bool:
        """Whether one entry says the same of both sides: both are wrong for the same reason, or texts that decide disagree about both. If a page is quoted, one side is held against the other."""
        rows = entry.row.get("proof")
        if entry.verdict not in ("contradicted", "conflict") or h.other is None or not isinstance(rows, list) or not rows:
            return False
        sides = {self.named[n].file for n in entry.names if n in h.related and n in self.named}
        pages = {name for f in self.sheet.files for name in ("/".join(f), f[1])}
        quoted = any(isinstance(x, Mapping) and (self.file(x.get("file")) is not None or str(x.get("file")).strip().replace("\\", "/").removeprefix("./") in pages) for x in rows)
        return {h.page, h.other} <= sides and not quoted

    def _speaks_of(self, entry: Entry, others: list[Asked], h: Hung) -> bool:
        """Whether a proof quotes the other one of two sentences that a rule put side by side."""
        rows = self.proof(entry)
        words = " ".join([*(x.text for x in others), h.beside]).casefold()
        return isinstance(rows, list) and any(isinstance(x, Mapping) and isinstance(x.get("quote"), str) and x["quote"].strip().casefold() in words for x in rows if isinstance(x, Mapping) and str(x.get("quote", "")).strip())

    def _stored(self, related: list[Asked]) -> Any:
        """One side was judged wrong before, so both do not say the same."""
        for x in related:
            if x.name in self.entries or x.occurrence is None:
                continue
            for d in self.store.referrers(x.occurrence.id, kind="decision", role="occurrence"):
                if d.basis in ("reviewed", "judged") and d.verdict in ("contradicted", "conflict"):
                    extra = d.extra or {}
                    entry = Entry((x.name,), d.verdict, {"reason": d.reason, "severity": extra.get("severity") or "Medium", "change": "page", "cause": extra.get("cause") or "", "proof": [{"file": "/".join(x.file), "quote": x.text}]})
                    return lambda q, h, entry=entry, x=x: self._different(q, h, entry, x)
        return None

    def _chosen(self, plans: list[tuple[Asked, Hung, Entry, Asked]]) -> list[bool]:
        """If both sides are quoted, nothing is missing, so rules that called the passage missing on each side told one difference twice."""
        result, taken = [], set()
        order = sorted(range(len(plans)), key=lambda i: (bool(plans[i][1].lacks), i))
        first = {}
        for i in order:
            _, h, entry, _ = plans[i]
            both = h.other is not None and {h.page, h.other} <= self.quoted(entry)
            key = (id(entry), h.page, h.other)
            first[i] = not (both and key in taken and h.lacks)
            taken.add(key)
        result = [first[i] for i in range(len(plans))]
        return result

    def _given(self, q: Asked, h: Hung, verdict: str, row: Mapping[str, Any], related: Iterable[Asked]) -> Given:
        needs = tuple(x.occurrence.id for x in related if x.occurrence is not None and x.name in self.entries and x.occurrence.id in self.reader.waits[0])
        return Given(h.wait, {**row, "verdict": verdict}, q.name, needs, quiet=True)

    def _different(self, q: Asked, h: Hung, entry: Entry, by: Asked) -> Given:
        """The page that has to change is named as seen from the page of the difference."""
        files, word = self.change(entry, by)
        named = bool(judge_fields.pages(entry.row.get("change"), self.letters)[0])
        both = h.other is not None and {h.page, h.other} <= self.quoted(entry)
        if h.lacks and entry.verdict == "contradicted":  # This sentence is wrong. Nothing has to be added elsewhere.
            files, word = frozenset({by.file}), ""
        elif h.lacks and not both and (h.lacks in files or not named and word not in ("rule", "code")):
            files, word = frozenset({h.lacks}), ""  # Whatever else was said, the page without the passage lacks it.
        said = word if not files else "page" if h.page in files else "other"
        proof = self.proof(entry)
        if proof == [] and h.lacks and entry.row.get("proof"):  # Only the page without the passage was named, and there is nothing to quote in it.
            has = h.page if h.page != h.lacks else h.other
            proof = [{"file": "/".join(has), "quote": squash(x), "line": n} for n, x in self.sheet.texts.get(has, ())[:1]]
        row = {k: v for k, v in entry.row.items() if k in ("reason", "severity", "cause")} | {"proof": proof, "change": said}
        given = self._given(q, h, "different", row, (by,) if by.occurrence is not None and entry.verdict != "different" else ())
        given.lacks = ("/".join(h.lacks),) if h.lacks and not both and files == {h.lacks} else ()
        given.notes = self._notes(entry)
        return given

    def _alone(self, q: Asked, h: Hung, entry: Entry) -> Given:
        """A question with a number of its own."""
        if entry.verdict in WRONG:
            given = self._different(q, h, entry, q)
        else:
            verdict = {"supported": "same", "no_claim": "unrelated", "partial": "insufficient"}.get(entry.verdict, entry.verdict)
            given = self._given(q, h, verdict, {"reason": self._reason(entry) or judge_texts.REASONS["insufficient" if verdict == "insufficient" else "same"], **({"looked": self._looked(q)} if verdict == "insufficient" else {})}, ())
        given.quiet = False
        return given

    def _looked(self, q: Asked) -> list[str]:
        return self.looked or ["/".join(q.file)]

    def _sentence(self, q: Asked, entry: Entry) -> Given:
        ident, row = q.occurrence.id, {k: v for k, v in entry.row.items() if k != "proof"} | {"proof": self.proof(entry)}
        if entry.verdict == "different":
            return self._differs(q, entry, row)
        if "change" in row:
            files, word = self.change(entry, q)
            both = entry.verdict == "contradicted" and len(files) == 1 and any(self.named[n].file in files for n in entry.names if n in self.named)  # The same mistake on several pages, of which one letter was named. Each of them has to change.
            row["change"] = word if not files else "page" if q.file in files or both else "other"
        row.setdefault("reason", judge_texts.REASONS.get(entry.verdict, ""))
        if entry.verdict == "insufficient":
            row["looked"] = self._looked(q)
        if entry.verdict in ("no_claim", "insufficient"):
            row = {k: v for k, v in row.items() if k in ("reason", "looked")}
        aside = [f"change names only {judge_fields.letters_of(files, self.letters)}, and this sentence of {self.sheet.letter(q.file)} is called wrong as well"] if entry.verdict == "contradicted" and row.get("change") == "other" and files else []
        return Given(ident, {**row, "verdict": entry.verdict}, q.name, notes=(*self._notes(entry), *aside))

    def _differs(self, q: Asked, entry: Entry, row: dict[str, Any]) -> Given:
        """What a difference between two versions says about one of its sentences."""
        files, _ = self.change(entry, q)
        notes = self._notes(entry)
        ident, decisive = q.occurrence.id, self.decisive(entry)
        told = self.told.get(id(entry), ())
        covered = any(q.name in h.related for h in told) or bool(told) and not any(self.named[n].file == q.file and any(n in h.related for h in told) for n in entry.names if n in self.named)
        if decisive and files:
            if q.file not in files:
                return Given(ident, {"verdict": "supported", "reason": row.get("reason"), "proof": decisive}, q.name, notes=notes)
            return Given(ident, {**row, "verdict": "contradicted", "change": "page"}, q.name, notes=notes)
        if covered:
            return Given(ident, {"verdict": "insufficient", "reason": row.get("reason"), "looked": self._looked(q)}, q.name, beside=True, notes=notes)
        lacks = tuple("/".join(f) for f in self.sheet.files if f != q.file) if self.quoted(entry) <= {q.file} else ()
        return Given(ident, {**row, "verdict": "conflict", "change": "none" if not files else "page" if q.file in files else "other"}, q.name, versions=True, lacks=lacks, notes=notes)
