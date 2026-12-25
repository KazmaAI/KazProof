"""Whether each page and each catalog of a program says the same in another language, and which side changed last."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import replace
from functools import cached_property
import posixpath
import re
from typing import Any
from urllib.parse import unquote

from ..compare import catalogs
from ..compare.catalogs import compare_catalogs
from ..compare.matching import unvalued
from ..compare.published import Point, Unit, contrast, failed, gravity, quote, root_of, shown, tidy
from ..compare.translated import VERSION as COMPARISON
from ..compare.translated import Comparison as Pages
from ..compare.translated import Context, Labels, Sense, Version, name_of, read_version
from ..domain.errors import InvalidInput
from ..domain.wire import build, digest
from ..extract import css
from ..extract.catalogs import Message, Messages, bare
from ..sources.address import split
from ..sources.translations import Place, Translation, alone, exempts, origin, origins, places
from .links import TRANSLATED
from .past import Earlier, Past
from .points import Examined, Pair, file_at
from .rendered import Rendered
from .stated import Glossary, page_info
from .view import View

VERSION = f"3.{COMPARISON}.{catalogs.VERSION}"
PAGE, CATALOG, ORIGIN = "page", "catalog", "origin"  # what a pair says: a version says the same as its original, or it has one
History = list[tuple[int, Mapping[str, str] | None]]
EARLIER = 50  # earlier contents of a file in which the origin of a passage is looked for
_STATES = {"draft": "a draft", "archived": "replaced or archived"}

IMPACT = {
    "": "Readers of this language do not get what the original says.",
    "page": "Readers of this language do not get this page.",
    "draft": "Readers of only one language get a page that is not valid.",
    "missing": "Readers of this language do not learn this.",
    "section": "Readers of this language do not get this section.",
    "untranslated": "Readers get text in a language that they did not choose.",
    "added": "Readers of this language are told something that the original does not say.",
    "value": "Readers of the two languages act on different values.",
    "meaning": "Readers of the two languages understand different duties or conditions, or the opposite.",
    "scope": "Readers of the two languages take the statement for valid for different people or cases.",
    "term": "Readers meet two names for one thing.",
    "label": "Readers look for a button or menu that the program calls differently.",
    "code": "Readers copy a command or name that does not work.",
    "placeholder": "The program shows an unfinished text or stops.",
    "plural": "The program shows a wrong form for some numbers.",
    "agreement": "The words of the sentence do not fit together.",
    "order": "Readers follow the steps in another order.",
    "notice": "Readers of this language do not see that this passage warns them.",
    "direction": "Commands, paths or numbers are shown in a misleading order.",
    "language": "Programs handle the text as another language.",
    "title": "Search results and navigation name the page wrongly or in another language.",
    "description": "Search results describe the page wrongly or in another language.",
    "image": "Readers of this language miss a picture or its description.",
    "link": "Readers of this language do not arrive where the original sends them.",
    "stale": "Readers of this language still get what the original said earlier.",
    "twice": "The program ignores one of the two texts.",
    "origin": "Nobody can tell whether this page is still right.",
}


def translation_from(data: Mapping[str, Any]) -> Translation:
    return build(Translation, data, "translation")


class Translated:
    """One pair of sources at one time. `pasts` holds what the originals and their versions said in every capture so far."""

    def __init__(self, spec: Translation, source: View, versions: View, labels: Mapping[str, View | None], pasts: Callable[[str], Past] = lambda source: Past()):
        self.spec, self.source, self.versions, self.labels, self._pasts = spec, source, versions, labels, pasts
        self.glossary = Glossary(spec.terms)
        self._read: dict[tuple[bool, str], tuple[Version, bytes]] = {}

    # Statements ---------------------------------------------------------------------------------------------

    @cached_property
    def pages(self) -> dict[str, Place]:
        """Every version that should exist, by its path."""
        found: dict[str, Place] = {}
        for place in places(self.spec, self.spec.pages, (p for p in self.source.entries if self.source.is_document(p)), self.versions.entries, lambda p: self.source.entries[p].language):
            found.setdefault(place.path, place)
        return found

    @cached_property
    def catalogs(self) -> dict[str, Place]:
        found: dict[str, Place] = {}
        for place in (*places(self.spec, self.spec.catalogs, self.source.entries), *alone(self.spec, self.spec.catalogs, self.versions.entries)):
            found.setdefault(place.path, place)
        return found

    @cached_property
    def strays(self) -> dict[str, Place]:
        """Versions without an original."""
        found = {}
        for path in self.versions.entries:
            for ways, known in ((self.spec.pages, self.pages), (self.spec.catalogs, self.catalogs)):
                if path not in known and (ways is self.spec.catalogs or self.versions.is_document(path)) and (place := origin(self.spec, ways, path)) is not None and not any(x.original in self.source.entries for x in origins(self.spec, ways, path)):
                    found.setdefault(path, place)
        return found

    def _version_of(self, original: str, tag: str) -> str | None:
        return next((p for p, x in self.pages.items() if x.original == original and x.language == tag), None)

    def pairs(self) -> Iterator[Pair]:
        spec = self.spec
        for kind, known, told in ((PAGE, self.pages, "says the same in {language} as {original}"), (CATALOG, self.catalogs, "holds every text of {original} in {language}"), (ORIGIN, self.strays, "is the {language} version of a page")):
            for path, place in known.items():
                yield Pair(TRANSLATED, spec.id, kind, spec.versions, path, spec.source, place.original, place.language,
                           f"{spec.versions}/{path} " + told.format(language=name_of(place.language), original=f"{spec.source}/{place.original}"), "translation")

    def unseen(self, kind: str, path: str) -> str:
        if kind == ORIGIN:
            place = next((x for ways in (self.spec.pages, self.spec.catalogs) if (x := origin(self.spec, ways, path)) is not None), None)
            return self.versions.unread(path) if place is not None and place.original not in self.source.entries else ""
        place = origin(self.spec, self.spec.pages if kind == PAGE else self.spec.catalogs, path)
        if place is None or path in (self.pages if kind == PAGE else self.catalogs):
            return ""
        holds = kind == CATALOG and next(alone(self.spec, self.spec.catalogs, (path,)), None) is not None  # Two folders of their own can use the same names.
        return (self.versions if holds and place.original == path else self.source).unread(place.original)

    def _unknown(self, kind: str, path: str) -> Examined:
        """A known pair whose original cannot be seen any more."""
        result, place = Examined(), origin(self.spec, self.spec.pages if kind == PAGE else self.spec.catalogs, path)
        if place is not None:
            result.needs(self.source, place.original)
            result.needs(self.versions, path)
        why = self.unseen(kind, path)
        result.shut(Point("page", "Medium", path, f"{place.original} was not captured: {why}" if place and why else f"No original belongs to {path} any more", open=True))
        return result

    def check(self, kind: str, path: str) -> Examined:
        return {PAGE: self.page, CATALOG: self.catalog, ORIGIN: self.stray}[kind](path)

    def notes(self) -> list[dict[str, str]]:
        """What the description leaves open."""
        spec, found = self.spec, []
        for name, ways, known in (("page", spec.pages, self.pages), ("catalog", spec.catalogs, self.catalogs)):
            if ways and not known:
                found.append({"source": spec.source, "subject": f"translation {spec.id}", "reason": f"no_{name}", "detail": f"{spec.source} has no {name} at {ways[0].written or ways[0].version}"})
        return found

    def unused(self, used: set[str]) -> Iterator[dict[str, str]]:
        return ({"source": self.spec.versions, "subject": f"exception {x.id}", "reason": "covers_nothing", "detail": "nothing that it names differs any more"} for x in self.spec.exceptions if x.id not in used)

    # Pages --------------------------------------------------------------------------------------------------

    def _units(self, result: Examined, view: View, path: str) -> list[Unit] | None:
        """Passages that readers of a captured page see. A written page tells them itself."""
        if view.media_type(path) != "text/html":
            return None
        page, site = view.page(path), Rendered(view, self.spec.base)
        root = root_of(page, self.spec.content)
        if root is None:
            raise InvalidInput(f"{path} has no element {self.spec.content}")
        sheets, missing = site.styles(result, path, page)
        if missing:
            result.points.append(Point("unread", "Medium", missing[0], f"Whether {path} hides text could not be checked. {missing[0]}", open=True, cause=f"style {missing[0]}"))
        return [u for u in shown(page, root, css.hidden(page, sheets), view.text(path).line_of)[0] if not u.gone]

    def _version(self, result: Examined, view: View, path: str, tag: str) -> Version:
        return read_version(view.document(path), tag, self.spec.variables, self._units(result, view, path))

    def page(self, path: str) -> Examined:
        place, result = self.pages.get(path), Examined()
        if place is None:
            return self._unknown(PAGE, path)
        spec, tag, name = self.spec, place.language, name_of(place.language)
        result.needs(self.source, place.original)
        result.needs(self.versions, path)
        try:
            document = self.source.document(place.original)
            left = self._version(result, self.source, place.original, spec.original)
        except InvalidInput as error:
            result.shut(Point("page", "Medium", place.original, f"{place.original} cannot be read: {error}", open=True))
            return result
        result.written = len(left.units)
        title = next((b.text for b in document.blocks if b.status == "parsed" and (b.form == "title" or b.form == "heading" and b.attrs["level"] == 1)), place.original)
        state = page_info(document, spec.original).state
        if path not in self.versions.entries:
            self._absent(result, place, title, state)
            return self._settled(result, place, title)
        try:
            other = page_info(self.versions.document(path), tag).state
            right = self._version(result, self.versions, path, tag)
        except InvalidInput as error:
            result.shut(Point("page", "Medium", title, f"{path} cannot be read: {error}", open=True))
            return result
        if state != other:
            told = f"The original is {_STATES[state]}, the {name} version does not say so" if state != "current" else f"The {name} version is {_STATES[other]}, the original is valid"
            result.points.append(Point("draft", "High" if state != "current" else "Medium", title, told, shown=other))
        heads = [u.text for u in right.units if u.form == "heading"][:1]
        if (wrong := failed(heads, tag)) and not failed([title], spec.original):
            result.points.append(Point("page", "High", title, f"{path} is the error page {quote(wrong)}", shown=wrong))
            return self._settled(result, place, title)
        if other != "current" and state == "current":  # Readers do not get it, so its text does not matter yet.
            return self._settled(result, place, title)
        if why := next((f"{path_} has no text that could be read" for path_, side in ((place.original, left), (path, right)) if not side.units), ""):
            result.shut(Point("page", "Medium", title, why, open=True))
            return self._settled(result, place, title)
        for view, seen in ((self.source, place.original), (self.versions, path)):
            if count := (read_.pictures if (read_ := view.transcript(seen)) else 0):
                result.points.append(Point("unread", "Medium", seen, f"{seen} holds pictures of text that nobody recognized, so nothing in them was compared. There are {count}", open=True, cause=f"pictures {seen}"))
        labels, links = set(), set()  # further files that decide what a button is called and where a link leads
        rules = Pages(left, right, self._context(result, place, labels, links))
        found = rules.run()
        rests = {"label": tuple(sorted(labels)), "link": tuple(sorted(links))}
        result.points += [replace(p, rests=rests.get(p.kind, ())) for p in found.points]
        result.found = found.found
        self._stale(result, place, rules)
        self._declared(result, path, tag)
        result.basis = digest([[u.plain, u.form] for u in (*left.units, *right.units)])
        return self._settled(result, place, title, f"{found.found} of {found.written} passages have the same figures, denials and conditions in the {name} version")

    def _absent(self, result: Examined, place: Place, title: str, state: str) -> None:
        name = name_of(place.language)
        if state != "current":
            result.says = f"the original is {_STATES[state]} and needs no {name} version"
        elif why := Rendered(self.versions).absent(place.path):
            result.shut(Point("page", "Medium", title, f"{place.path} was not captured: {why}", open=True))
        elif (other := self.spec.fallback.get(place.language)) is not None:
            result.points.append(Point("page", "Low", title, f"There is no {name} version of {place.original}. Readers get it in {name_of(other)}, as the project declares"))
        else:
            result.points.append(Point("page", "Medium", title, f"There is no {name} version of {place.original}. It belongs at {place.path}"))

    def _declared(self, result: Examined, path: str, tag: str) -> None:
        """What a captured page says about its language."""
        if self.versions.media_type(path) != "text/html":
            return
        top = next((n for n in self.versions.page(path).elements if n.tag == "html"), None)
        said = top.attrs.get("lang", "") if top else ""
        if said and said.replace("_", "-").casefold().partition("-")[0] != tag.casefold().partition("-")[0]:
            result.points.append(Point("language", "Medium", tag, f"{path} says that it is in {said}, it should be in {tag}", shown=said, cause=f"language {tag} {said}"))

    def _settled(self, result: Examined, place: Place, name: str, says: str = "") -> Examined:
        """Set aside what the project declares, and ask for a person if it wants one."""
        points, result.points = result.points, []
        for point in dict.fromkeys(points):
            rule = None if point.open and point.kind == "unread" else next((x for x in self.spec.exceptions if self._exempt(x, place, point)), None)
            if rule is not None:
                result.omitted.append((rule.id, point))
            else:
                result.points.append(point)
        result.says = result.says or says
        if self.spec.review and result.basis and not any(not p.open for p in result.points):
            result.points.append(Point("review", "Medium", name, f"Nobody who knows {name_of(place.language)} has confirmed {place.path} yet. Record it with kazproof review decide", open=True))
        result.settle(name, place.path)
        return result

    def _exempt(self, rule: Any, place: Place, point: Point) -> bool:
        fold = lambda text: tidy(text).casefold()  # noqa: E731
        texts = [fold(t) for t in (point.text, point.shown) if t]
        folded = replace(rule, headings=tuple(map(fold, rule.headings)), texts=tuple(t for x in rule.texts for t in texts if re.fullmatch(".*".join(map(re.escape, fold(x).split("*"))), t)))
        if rule.texts and not folded.texts and not rule.headings:
            return False
        return any(exempts(folded, path, place.language, point.kind, (*map(fold, point.heading), *(texts if point.kind == "section" else ())), texts) for path in (place.original, place.path))

    # What the comparison needs to know ----------------------------------------------------------------------

    def _context(self, result: Examined, place: Place, labels: set[str], links: set[str]) -> Context:
        spec, tag = self.spec, place.language
        own = lambda words: words.get(tag) or words.get(tag.partition("-")[0]) or ()  # noqa: E731
        return Context(find=self.glossary.find, avoided=lambda text, other: self.glossary.find(text, other, "avoid"), preferred={t.id: own(t.names)[0] for t in spec.terms if own(t.names)},
                       scoped=frozenset(t.id for t in spec.terms if t.scope), genders=tuple((n, t.gender[tag]) for t in spec.terms if tag in t.gender for n in own(t.names)),
                       labels=self._labels(result, place, labels), target=lambda href, version: self._target(result, place, href, version, links))

    def _labels(self, result: Examined, place: Place, rests: set[str]) -> Labels:
        """Texts of the program that belong to the edition of this page. If it has none in this language, readers see those of the declared fallback."""
        sides: list[dict[str, str]] = []
        for tag in (self.spec.original, place.language):
            found: dict[str, str] = {}
            for number, item in enumerate(self.spec.labels):
                view = self.labels.get(item.source)
                spoken, path = tag, item.at(tag, place.values, self.spec)
                try:
                    if view is None:
                        raise InvalidInput(f"{item.source} was not captured")
                    result.read(view, path)
                    rests.add(file_at(view, path))
                    if (other := self.spec.fallback.get(tag)) and view.entry(path) is None and not view.hidden(path):
                        spoken, path = other, item.at(other, place.values, self.spec)
                        result.read(view, path)
                        rests.add(file_at(view, path))
                    found |= {f"{number}:{key}": bare(text) for key, text in view.messages(path, spoken).texts()}
                except InvalidInput as error:
                    result.points.append(Point("unread", "Medium", path, f"The names in the program could not be compared. {error}", open=True, cause=f"labels {path}"))
            sides.append(found)
        return Labels(*sides)

    def _target(self, result: Examined, place: Place, href: str, version: bool, rests: set[str]) -> tuple[str, bool]:
        """What a link names, without the language, and whether it leaves the language although it need not. Nothing if that cannot be read now."""
        view, path = (self.versions, place.path) if version else (self.source, place.original)
        parts = split(href)
        if parts is None:
            return href, False
        if parts.scheme or parts.netloc or not parts.path:
            return self._neutral(href), False
        goal = unquote(parts.path)
        name = goal.lstrip("/") if goal.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(path), goal))
        stem = name.rstrip("/")
        options = tuple(dict.fromkeys((stem, f"{stem}.md", f"{stem}/index.md", f"{stem}/README.md", f"{stem}.html", f"{stem}/index.html", re.sub(r"\.html$", ".md", stem))))
        for option in options:
            if version and option in self.pages:  # Whether that page exists already is its own question.
                return f"page:{self.pages[option].original}", False
            if version and (known := origin(self.spec, self.spec.pages, option)) is not None and self.source.unread(known.original):
                return f"page:{known.original}", False
            result.read(view, option)
            if not view.unread(option):
                rests.add(file_at(view, option))
            if option not in view.entries:
                continue
            if view is self.source or view.source == self.source.source:
                there = version and (other := self._version_of(option, place.language)) is not None
                if there:
                    result.read(self.versions, other)
                    rests.add(file_at(self.versions, other))
                return f"page:{option}", there and other in self.versions.entries
            return self._neutral(option), False
        asked = {*(view.manifest.absent or ()), *(view.manifest.redirects or ())}
        return "" if any(map(view.hidden, options)) and asked.isdisjoint(options) else self._neutral(name), False

    def _neutral(self, address: str) -> str:
        """An address in any language."""
        names = {self.spec.name(t).casefold() for t in (self.spec.original, *self.spec.known)}
        return "/".join("{lang}" if part.casefold() in names else part for part in re.sub(r"[?#].*", "", address).split("/")).rstrip("/")

    # History ------------------------------------------------------------------------------------------------

    @cached_property
    def _earlier(self) -> tuple[Earlier, Earlier]:
        return tuple(Earlier(self._pasts(v.source), v, v.content) for v in (self.source, self.versions))

    def _history(self, side: int, path: str, read: Callable[[View], Mapping[str, str]]) -> History:
        """What the file said and since when, the present first. Nothing can be said about a content that was not readable."""
        found: History = []
        for start, view in self._earlier[side].periods(path, EARLIER):
            try:
                found.append((start, read(view)))
            except InvalidInput:
                found.append((start, None))
        return found

    @staticmethod
    def _source_of(text: str, originals: History, versions: History) -> Mapping[str, str]:
        """What the original said when the version got this passage."""
        since = 0
        for start, texts in versions:
            if texts is None or text not in texts:
                break
            since = start
        return next((texts for start, texts in originals if start <= since), originals[-1][1]) or {}

    def _stale(self, result: Examined, place: Place, rules: Pages) -> None:
        """Passages whose original changed later than they did."""
        spec, tag, name = self.spec, place.language, name_of(place.language)
        read = lambda language: lambda path: lambda view: {u.plain: u.text for u in read_version(view.document(path), language, spec.variables).units if u.form != "code"}  # noqa: E731
        before = self._history(0, place.original, read(spec.original)(place.original))
        if len(before) < 2:
            return
        own = self._history(1, place.path, read(tag)(place.path))
        known = {tidy(p.text) for p in result.points if not p.open and p.kind in ("value", "meaning", "scope")}
        for index, target in rules.stands.items():
            unit, other = rules.left.units[index], rules.right.units[target]
            if unit.form == "code" or target in rules.foreign:
                continue
            texts = self._source_of(other.plain, before, own)
            if not texts or unit.plain in texts:
                continue
            old = _nearest(unit.plain, texts)
            if old is not None and not self._matters(old, unit.text, other.text, tag, rules.context):
                continue
            told = f"The original changed from {quote(old, 120)} to {quote(unit.text, 120)}, the {name} version did not change since" if old else f"The original {quote(unit.text, 120)} is newer than its {name} version"
            if tidy(unit.text) in known or any(tidy(t) in tidy(unit.text) for t in known if t):
                result.points = [replace(p, note="the original changed later") if not p.open and p.text and tidy(p.text) in tidy(unit.text) and p.kind in ("value", "meaning", "scope") else p for p in result.points]
                continue
            result.points.append(Point("stale", "Medium", unit.text, told, unit.line, other.text, other.line, unit.heading, open=True))

    def _matters(self, old: str, new: str, version: str, tag: str, context: Context) -> bool:
        """Whether a change of the original concerns its version, and the version does not have it already."""
        kind = contrast(tidy(old), tidy(new), self.spec.original)[0]
        if kind == "spelling":
            return False
        plain = [tidy(unvalued(x, self.spec.original)) for x in (old, new)]
        if kind == "wording" or kind == "value" and contrast(*plain, self.spec.original)[0] != "spelling":
            return True  # The version can have the new value and still miss the other change.
        return not (self._differs(old, version, tag, context) and not self._differs(new, version, tag, context))

    def _differs(self, text: str, version: str, tag: str, context: Context) -> bool:
        rules = Pages(Version(self.spec.original, []), Version(tag, []), context)
        rules.compare(Sense(text, self.spec.original, tag), Sense(version, tag, self.spec.original), None, None)
        return any(not p.open for p in rules.result.points)

    # Catalogs -----------------------------------------------------------------------------------------------

    def _messages(self, view: View, path: str, tag: str, inside: bool) -> Messages:
        """The originals. Some catalogs carry them beside their translations."""
        found = view.messages(path, tag)
        return Messages({k: replace(m, text="", forms=()) for k, m in found.items.items() if m.source}) if inside else found

    def catalog(self, path: str) -> Examined:
        place, result = self.catalogs.get(path), Examined()
        if place is None:
            return self._unknown(CATALOG, path)
        tag, name = place.language, name_of(place.language)
        inside = place.original == path and self.source.source == self.versions.source
        if not inside:
            result.needs(self.source, place.original)
        result.needs(self.versions, path)
        if path not in self.versions.entries:
            self._absent(result, place, place.original, "current")
            return self._settled(result, place, path)
        try:
            left, right = self._messages(self.source, place.original, self.spec.original, inside), self.versions.messages(path, tag)
        except InvalidInput as error:
            result.shut(Point("page", "Medium", path, f"{path} cannot be read: {error}", open=True))
            return result
        found = compare_catalogs(left, right, (self.spec.original, tag), self._context_of_texts(tag), path)
        result.points += found.points
        result.written, result.found = found.written, found.found
        if not inside:
            self._stale_texts(result, place, left, right)
        result.basis = digest([[k, m.text, m.forms] for side in (left, right) for k, m in side.items.items()])
        return self._settled(result, place, path, f"every text has its {name} version, {found.found} of {found.written} were compared")

    def _context_of_texts(self, tag: str) -> Context:
        return replace(self._context(Examined(), Place("", "", tag, {}), set(), set()), labels=Labels(), target=lambda href, version: (href, False))

    def _stale_texts(self, result: Examined, place: Place, left: Messages, right: Messages) -> None:
        spec, tag = self.spec, place.language
        texts = lambda messages: {f"{k}\0{m.own.text}\0{m.own.forms}": m.own.text for k, m in messages.items.items()}  # noqa: E731
        before = self._history(0, place.original, lambda view: texts(view.messages(place.original, spec.original)))
        if len(before) < 2:
            return
        own = self._history(1, place.path, lambda view: texts(view.messages(place.path, tag)))
        told: list[tuple[str, Message, Message]] = []
        sure = {p.heading[0] for p in result.points if not p.open and p.heading and p.kind in ("value", "meaning", "scope", "placeholder")}
        context = self._context_of_texts(tag)
        for key, one in left.items.items():
            two = right.items.get(key)
            if two is None or not two.text.strip() or two.state or key in sure:
                continue
            source = self._source_of(f"{key}\0{two.own.text}\0{two.own.forms}", before, own)
            old = next((t for k, t in source.items() if k.split("\0", 1)[0] == key), None)
            if old is None or f"{key}\0{one.own.text}\0{one.own.forms}" in source or not self._matters(bare(old), bare(one.own.text), bare(two.text), tag, context):
                continue
            told.append((old, one.own, two))
        if told:
            old, one, two = told[0]
            verb = "text has" if len(told) == 1 else "texts have"
            more = "" if len(told) == 1 else f", {', '.join(m.key for _, m, _ in told[1:5])}" + (f" and {len(told) - 5} more" if len(told) > 5 else "")
            result.points.append(Point("stale", "High" if any(gravity(bare(m.text), spec.original) == "High" for _, m, _ in told) else "Medium", one.key,
                                       f"{len(told)} {name_of(tag)} {verb} not changed since the original did: {one.key} from {quote(old, 80)} to {quote(one.text, 80)}{more}", one.line,
                                       "; ".join(m.key for _, m, _ in told[:20]), two.line, open=True, cause=f"stale {place.path}"))

    # Versions without an original ---------------------------------------------------------------------------

    def stray(self, path: str) -> Examined:
        place, result = self.strays.get(path), Examined()
        result.needs(self.versions, path)
        if why := self.unseen(ORIGIN, path):
            result.read(self.source, next(x for ways in (self.spec.pages, self.spec.catalogs) if (x := origin(self.spec, ways, path)) is not None).original)
            result.shut(Point("origin", "Medium", path, f"{path} was not captured: {why}", open=True))
            return result
        if place is None:
            result.says = "it has an original"
            return result
        result.read(self.source, place.original)
        name = name_of(place.language)
        if why := Rendered(self.source).absent(place.original):
            result.points.append(Point("origin", "Low", path, f"{place.original} was not captured: {why}", open=True))
        elif place.original in dict(self._pasts(self.source.source).contents):
            result.points.append(Point("origin", "Medium", path, f"The original {place.original} was removed, the {name} version {path} is still there"))
        else:
            result.points.append(Point("origin", "Low", path, f"There is no original for {path}. It belongs at {place.original}"))
        return self._settled(result, place, path)


def _nearest(text: str, texts: Iterable[str]) -> str | None:
    """The earlier wording of a passage, or nothing if the passage is new."""
    split = lambda x: set(re.findall(r"\w+", x.casefold()))  # noqa: E731
    words, best, found = split(text), 0.4, None
    for other in texts:
        theirs = split(other)
        near = len(words & theirs) / max(1, len(words | theirs)) if words and theirs else 0
        if near >= best and other != text:
            best, found = near, other
    return found
