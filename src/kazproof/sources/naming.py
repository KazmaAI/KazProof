"""How the names of folders and files tell a language, and which pages belong together by these names. This is a proposal: a person looks at it, and only then it stands in the project file."""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
import re
from typing import Any

from .routes import LANG, PAGE

# How people call a language in a name. The tag itself, also with a region such as `ar-SA`, counts for every language.
SPELLED = {
    "en": ("English", "Eng", "إنجليزي", "إنجليزية", "الإنجليزي", "الإنجليزية", "انجليزي", "انجليزية", "الانجليزية", "بالإنجليزية"),
    "ar": ("Arabic", "Ara", "عربي", "عربية", "العربي", "العربية", "بالعربية", "عربى"),
    "fr": ("French", "Français", "Francais"), "de": ("German", "Deutsch"), "es": ("Spanish", "Español", "Espanol"), "it": ("Italian", "Italiano"), "pt": ("Portuguese", "Português", "Portugues"), "nl": ("Dutch", "Nederlands"),
    "tr": ("Turkish", "Türkçe", "Turkce"), "ru": ("Russian", "Русский"), "uk": ("Ukrainian", "Українська"), "pl": ("Polish", "Polski"), "fa": ("Persian", "Farsi", "فارسی"), "ur": ("Urdu", "اردو"), "he": ("Hebrew", "עברית"),
    "hi": ("Hindi", "हिन्दी"), "id": ("Indonesian",), "zh": ("Chinese", "中文"), "ja": ("Japanese", "日本語"), "ko": ("Korean", "한국어"),
}
SCRIPTS = "Arab|Cyrl|Deva|Grek|Hans|Hant|Hebr|Latn"  # `ar-Arab` names a language, `AR-Rent` does not
ABOVE = ("one", "two", "three", "four", "five", "six")  # fields for the folders above the one that names the language
NAME = "name"  # one name without folders
# Words in the name of a folder that often mean: what lies here does not count any more, or not yet. `Archive policy` has one of them as well, so a name is only a reason to ask.
PAST = frozenset("old older archive archives archived obsolete superseded outdated withdrawn deprecated expired former previous replaced retired legacy historical historic backup backups أرشيف ارشيف أرشفة ارشفة مؤرشف مؤرشفة قديم قديمة قديمه سابق سابقة سابقه ملغى ملغاة ملغي ملغية لاغي لاغية منتهية منسوخ منسوخة مستبدل مستبدلة احتياطي احتياطية".split())
UNFINISHED = frozenset("draft drafts unfinished incomplete unpublished unapproved wip مسودة مسوده مسودات".split())
NOT_YET = re.compile(r"(?i)(?<![^\W_])(?:not?[ _-]+(?:longer[ _-]+|yet[ _-]+)?(?:in[ _-]+(?:force|use)|valid|approved|final|finished|complete|published)|in[ _-]+progress|do[ _-]+not[ _-]+use)(?![^\W_])|(?:غير[ _-]+(?:ال)?(?:ساري|معتمد|نافذ|مكتمل|نهائي|منشور|مستخدم)|لم[ _-]+(?:تعد|يعد)[ _-]+(?:ساري|صالح|نافذ|مستخدم))(?:ة|ه|ا|ًا)?(?!\w)|قيد[ _-]+(?:ال)?(?:إعداد|اعداد|مراجعة|مراجعه|إنشاء|انشاء|تحرير|كتابة|كتابه|عمل)(?!\w)")
FOLDER, WHOLE, START, END = "folder", "whole", "start", "end"
MOST = 256  # ways of one pair of folders. A collection that needs more has no common names


def set_aside(name: str) -> bool:
    """Whether the name of a folder says that its documents are old or unfinished."""
    words = [x.removeprefix("و").removeprefix("ال") if x[0] in "وا" else x for x in re.findall(r"[^\W\d_]+", re.sub("[\u064b-\u0652\u0640]", "", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)).casefold())]
    return any(x in PAST or x in UNFINISHED for x in words) or NOT_YET.search(name) is not None


@dataclass(frozen=True)
class Slot:
    """Where a name says a language. `sure` is a folder or a `.ar` of its own. Letters in another place, such as `x_ar`, only count beside their counterpart."""

    start: int
    end: int
    kind: str
    sure: bool
    low: int  # of the part of the path that would be missing if the name did not say the language
    high: int


@dataclass(frozen=True)
class Folder:
    """One source with the paths of its pages. `language` is the one of everything in it, if somebody said so."""

    source: str
    paths: tuple[str, ...]
    language: str | None = None


@dataclass
class Found:
    """Rows for `translations`, and patterns that tell the language of the pages, by source and language."""

    rows: list[dict[str, Any]] = field(default_factory=list)
    locales: dict[str, dict[str, list[str]]] = field(default_factory=dict)


@lru_cache(maxsize=256)
def _form(tag: str) -> str:
    base = tag.partition("-")[0]
    region = "" if "-" in tag else rf"(?:[-_](?:[A-Za-z]{{2}}|{SCRIPTS}|\d{{3}}))?"
    words = "|".join(map(re.escape, sorted(SPELLED.get(base, ()), key=len, reverse=True)))
    return f"(?:{'[-_]'.join(map(re.escape, tag.split('-')))}{region}{'|' if words else ''}{words})"


@lru_cache(maxsize=256)
def _patterns(tag: str) -> tuple[re.Pattern[str], ...]:
    form = _form(tag)
    return tuple(re.compile(f"(?i:{x})") for x in (f"(?P<t>{form})", rf"(?P<gap>[._ -]+|[._ -]*[(\[])(?P<t>{form})(?P<shut>[)\]]?)$", rf"^(?P<open>[(\[]?)(?P<t>{form})(?P<gap>[)\]]?[._ -]+)(?=.)"))


def slots(path: str, tag: str) -> tuple[Slot, ...]:
    """Every place in a path that names this language."""
    whole, end, start = _patterns(tag)
    found, at, parts = [], 0, path.split("/")
    for index, part in enumerate(parts):
        last = index == len(parts) - 1
        stem = part[:part.rfind(".")] if last and part.rfind(".") > 0 else part
        if whole.fullmatch(stem):
            found.append(Slot(at, at + len(stem), WHOLE if last else FOLDER, not last, at, at + len(stem) + (not last)))
        elif (m := end.search(stem)) and m.start() > 0:
            found.append(Slot(at + m.start("t"), at + m.end("t"), END if last else FOLDER, last and m["gap"] == ".", at + m.start(), at + len(stem)))
        elif m := start.match(stem):
            found.append(Slot(at + m.start("t"), at + m.end("t"), START if last else FOLDER, False, at, at + m.end()))
        at += len(part) + 1
    return tuple(found)


def language_of_folder(parts: Sequence[str], tags: Iterable[str] = SPELLED) -> str:
    """The language that the last two names of a whole path tell, or nothing."""
    for part in reversed(parts[-2:]):
        for tag in tags:
            if any(x.fullmatch(part) if n == 0 else x.search(part) for n, x in enumerate(_patterns(tag)[:2])) and not re.fullmatch(r"[a-z]:.*", part, re.I):
                return tag
    return ""


def _ending(path: str) -> str:
    name = path.rpartition("/")[2]
    return name[name.rfind("."):] if name.rfind(".") > 0 else ""


def _pattern(path: str, slot: Slot, said: bool, general: bool, last: Slot | None = None) -> str:
    """A pattern for this path and all others of its kind. `said` keeps the language in it. `last` is a second place, at the end of the name, which stays as it is written."""
    ending = _ending(path)
    before = path[:path.rfind("/", 0, slot.start) + 1]  # folders above the part that names the language
    if general and before and before.count("/") <= len(ABOVE):
        before = "".join(f"{{{x}}}/" for x in ABOVE[:before.count("/")])
    lang = f"{{{LANG}}}"
    if slot.kind == FOLDER:
        close = path.index("/", slot.end)
        start = path.rfind("/", 0, slot.start) + 1
        part = path[start:slot.start] + lang + path[slot.end:close] if said else path[start:slot.low] + path[slot.high:close] if (slot.low, slot.high) != (slot.start, slot.end + 1) else ""
        tail = path[last.low:len(path) - len(ending)] if last else ""
        return f"{before}{part}{'/' if part else ''}{{{PAGE}}}{tail}{ending}"
    if slot.kind == END:
        return f"{{{PAGE}}}{path[slot.low:slot.start] + lang + path[slot.end:slot.high] if said else ''}{ending}"
    if slot.kind == START:
        return f"{before}{path[slot.low:slot.start] + lang + path[slot.end:slot.high] if said else ''}{{{NAME}}}{ending}"
    return f"{{{PAGE}}}/{lang}{ending}" if "/" in path else f"{lang}{ending}"


def _template(path: str, chosen: Sequence[Slot]) -> str:
    for slot in reversed(chosen):
        path = f"{path[:slot.start]}\0{path[slot.end:]}"
    return path


def _choices(path: str, tag: str) -> Iterable[tuple[Slot, ...]]:
    """One place, or a folder and the end of the name together."""
    found = slots(path, tag)
    yield from ((x,) for x in found)
    if len(found) == 2 and found[0].kind == FOLDER and found[1].kind == END:
        yield found


def _locale(path: str, chosen: Sequence[Slot]) -> str:
    """The pattern with which all pages with the same sign are read in this language."""
    slot = chosen[0]
    if slot.kind == FOLDER:
        return f"**/{path[path.rfind('/', 0, slot.start) + 1:path.index('/', slot.end)]}/**"
    sign = path[slot.low:slot.high]
    return f"**/*{sign}.*" if slot.kind == END else f"**/{sign}*" if slot.kind == START else f"**/{sign}.*"


class _Pages:
    """The pages of one folder by what their names say."""

    def __init__(self, folder: Folder, main: str, tags: Sequence[str]):
        self.folder, self.main = folder, main
        self.all = frozenset(folder.paths)
        self.said = {tag: {p: found for p in folder.paths if (found := slots(p, tag))} for tag in tags} if folder.language is None else {tag: {p: slots(p, tag) for p in folder.paths} if tag == folder.language else {} for tag in tags}
        mine = folder.language in (None, main)
        others = {p for tag in tags if tag != main for p, found in self.said[tag].items() if any(x.sure for x in found)}
        self.named: dict[str, tuple[str, str, tuple[Slot, ...]]] = {}  # by the path without its language
        for path in folder.paths if mine else ():
            for chosen in _choices(path, main) if path not in others or slots(path, main) else ():
                self.named.setdefault(_template(path, chosen), (path, path[chosen[0].start:chosen[0].end], chosen))
        self.plain = frozenset(p for p in folder.paths if p not in others) if mine else frozenset()


Match = tuple[str, str, str, str, str]  # original, how it writes its language, how the version does, and both patterns


def _partner(path: str, tag: str, own: _Pages, other: _Pages) -> tuple[Match, tuple[Slot, ...]] | None:
    """The original of a page that names its language, in the same folder or in another one."""
    options = tuple(_choices(path, tag))
    for chosen in options:
        if (found := other.named.get(_template(path, chosen))) is not None and (own is not other or found[0] != path):
            original, spelled, slots_ = found
            last, main_last = (chosen[1], slots_[1]) if len(chosen) > 1 and len(slots_) > 1 else (None, None)
            return (original, spelled, path[chosen[0].start:chosen[0].end], _pattern(original, slots_[0], True, True, main_last), _pattern(path, chosen[0], True, True, last)), chosen
    for chosen in options:
        slot = chosen[0]
        if len(chosen) == 1 and slot.kind != WHOLE and (original := path[:slot.low] + path[slot.high:]) in other.plain and (own is not other or original != path):
            return (original, "", path[slot.start:slot.end], _pattern(path, slot, False, False), _pattern(path, slot, True, False)), chosen
    return None


class Alone:
    """Pages of which only some letters in the name tell the language, as in `bazar_ar`, while no page is there of which they would be the version. Then nobody knows whether the letters mean a language."""

    def __init__(self, paths: Iterable[str], main: str):
        self.paths, self.main = tuple(paths), main
        self._pages: dict[str, _Pages] = {}

    def __call__(self, path: str, tag: str, pattern: str | None) -> bool:
        """`pattern` is the one of the project file that gave the page its language. If somebody named the folder or the file, the letters do not count."""
        found = slots(path, tag)
        if tag == self.main or any(x.sure for x in found) or pattern not in {_locale(path, (x,)) for x in found}:
            return False
        if tag not in self._pages:
            self._pages[tag] = _Pages(Folder("", self.paths), self.main, (self.main, tag))
        return _partner(path, tag, self._pages[tag], self._pages[tag]) is None


def propose(folders: Sequence[Folder], languages: Sequence[str]) -> Found:
    """Which pages belong together by their names. The first language is the one of the originals."""
    main, others, result = languages[0], sorted(languages[1:], key=len, reverse=True), Found()
    pages = [_Pages(x, main, languages) for x in folders]
    made: dict[tuple[str, str, str, str, str], Counter[tuple[str, str]]] = defaultdict(Counter)  # by both folders, the language and how both are written
    for own in pages:
        taken: set[str] = set()
        for tag in others:
            whole = own.folder.language == tag
            mine = [p for p in own.said[tag] if p not in taken]
            left = []
            for path in mine:
                if (found := None if whole else _partner(path, tag, own, own)) is None:
                    left.append(path)
                    continue
                (_, spelled, written, there, here), chosen = found
                made[own.folder.source, own.folder.source, tag, spelled, written][there, here] += 1
                _add(result, own, tag, _locale(path, chosen))
                taken.add(path)
            for path in () if whole else left:
                for slot in slots(path, tag):
                    if slot.sure:
                        _add(result, own, tag, _locale(path, (slot,)))
                        taken.add(path)
            best: dict[tuple[str, str, str, str, str], Counter[tuple[str, str]]] = {}
            for other in pages:  # The originals can lie in a folder of their own. The one with the most of them counts.
                if other is own or other.folder.language not in (None, main) or not left:
                    continue
                here: dict[tuple[str, str, str, str, str], Counter[tuple[str, str]]] = defaultdict(Counter)
                for path in left:
                    if (found := _partner(path, tag, own, other)) is not None:
                        (_, spelled, written, there, version), _ = found
                        here[other.folder.source, own.folder.source, tag, spelled, written][there, version] += 1
                    elif whole and path in other.plain:
                        same = f"{{{PAGE}}}{_ending(path)}"
                        here[other.folder.source, own.folder.source, tag, "", ""][same, same] += 1
                if sum(map(Counter.total, here.values())) > sum(map(Counter.total, best.values())):
                    best = here
            for key, ways in best.items():
                made[key].update(ways)
    result.rows = _rows(made, main, languages)
    return result


def _add(result: Found, own: _Pages, tag: str, pattern: str) -> None:
    known = result.locales.setdefault(own.folder.source, {}).setdefault(tag, [])
    if pattern not in known:
        known.append(pattern)


def _depth(way: tuple[str, str]) -> tuple[bool, int, str]:
    """A path that names its language on both sides comes first, then the one that is written out furthest."""
    return way[0] != way[1], -len(re.sub(r"\{[a-z]+\}", "", way[0])), way[1]


def _rows(made: Mapping[tuple[str, str, str, str, str], Counter[tuple[str, str]]], main: str, languages: Sequence[str]) -> list[dict[str, Any]]:
    joined: dict[tuple[str, str, str, str, str], Counter[tuple[str, str]]] = {}
    for key in sorted(made, key=lambda k: (k[3] == "", *k)):  # One without a sign for the main language fits beside every other one.
        same = next((k for k in joined if (k[:3], k[4]) == (key[:3], key[4])), None) if not key[3] else None
        joined[same or key] = joined.get(same or key, Counter()) + made[key]
    rows: list[dict[str, Any]] = []
    usual: dict[tuple[str, str, str], list[tuple[str, str, Counter[tuple[str, str]]]]] = {}
    for (*about, spelled, written), ways in joined.items():
        usual.setdefault(tuple(about), []).append((spelled, written, Counter({w: n for w, n in ways.items() if "{" not in re.sub(r"\{[a-z]+\}", "", w[0] + w[1])})))
    lang = f"{{{LANG}}}"
    for (source, versions, tag), kinds in usual.items():
        kinds = [x for x in kinds if x[2]]
        if not kinds:
            continue
        if len(kinds) > 1:  # One entry can write a language in one way only. So the patterns hold the names themselves, and one document never counts as missing because another entry looks for it elsewhere.
            ways = sorted(((*_depth(w), w[0].replace(lang, spelled or main), w[1].replace(lang, written or tag)) for spelled, written, all_ in kinds for w in all_), key=lambda x: x[:-2])
            pages = [{"from": a, "to": b} for a, b in dict.fromkeys((x[-2], x[-1]) for x in ways)][:MOST]
            rows.append({"source": source, "versions": versions, "languages": [tag], "names": {}, "pages": pages})
            continue
        (spelled, written, ways), = kinds
        pages = [{"from": a, "to": b} for a, b in sorted(ways, key=_depth)][:MOST]
        names = {**({main: spelled} if spelled not in ("", main) else {}), **({tag: written} if written not in ("", tag) else {})}
        twin = next((x for x in rows if (x["source"], x["versions"], x["pages"]) == (source, versions, pages) and {k: v for k, v in x["names"].items() if k == main} == {k: v for k, v in names.items() if k == main}), None)
        if twin and all(lang in x["to"] for x in pages):
            twin["languages"].append(tag)
            twin["names"] |= names
        else:
            rows.append({"source": source, "versions": versions, "languages": [tag], "names": names, "pages": pages})
    taken: set[str] = set()
    result = []
    for row in rows:
        ident, number = row["versions"] if row["versions"] == row["source"] else f"{row['source']}-{row['versions']}", 2
        stem = ident
        while ident in taken:
            ident, number = f"{stem}-{number}", number + 1
        taken.add(ident)
        chosen = [x for x in languages if x in row["languages"]]
        result.append({"id": ident, "source": row["source"], **({"versions": row["versions"]} if row["versions"] != row["source"] else {}), **({"languages": chosen} if len(chosen) < len(languages) - 1 else {}), "pages": row["pages"],
                       **({"names": row["names"]} if row["names"] else {})})
    return result
