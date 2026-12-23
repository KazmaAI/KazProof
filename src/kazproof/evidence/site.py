"""What readers of a captured site get for each written page: text, metadata, pictures, links, generated texts and hidden parts."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field, fields, replace
from difflib import SequenceMatcher
from functools import cached_property
import json
import posixpath
import re
from typing import Any
from urllib.parse import unquote, urljoin, urlsplit

from ..compare.published import VERSION as COMPARISON
from ..compare.published import Compared, Point, Unit, compare, contrast, failed, gravity, noisy, placeholder, root_of, shown, tidy, written
from ..compare.values import Judgment
from ..domain.errors import InvalidInput
from ..domain.records import Part
from ..domain.wire import digest, plain
from ..extract import css
from ..extract.html import Element, Page, hidden
from ..extract.languages import language
from ..extract.quantities import facts
from ..extract.text import squash
from ..sources import routes, select
from ..sources.routes import Address, Omission, Route, Site
from .past import Earlier, Past
from .stated import page_info
from .view import View

VERSION = f"1.{COMPARISON}"
SHOWN, STANDS, LISTS = "page", "origin", "index"  # what a pair says: a written page is shown, a shown page was written, a list names every page
EARLIER, FORMER = 50, 1000  # earlier contents of a page and of a text catalog in which the origin of an old text is looked for
LIMIT, TOLD = 200, 5  # differences of one page that are kept one by one, and that its answer names
_FILLED = re.compile(r"\{\{.*?\}\}|\$\{.*?\}|%\(\w+\)[sd]|%\{\w+\}|\{[\w., ]*\}|%[sd]")
_KEY = re.compile(r"[A-Za-z][\w-]*(?:[.:][\w-]+)+")
_ORDER = ("High", "Medium", "Low")
_LISTED = {"xml": re.compile(r"<loc>\s*(?:<!\[CDATA\[)?\s*([^<\s\]]+)"), "json": re.compile(r'"(?:url|href|loc|permalink|location|path|uri)"\s*:\s*"([^"]+)"'),
           "txt": re.compile(r"(?:\]\(|<|(?<![\w\"'(/]))((?:https?:/)?/[^\s\"'<>()]+)")}

IMPACT = {
    "": "Readers do not get what was written.",
    "value": "Readers act on another value than the one that was written.",
    "meaning": "Readers understand the opposite or another duty than the one that was written.",
    "wording": "Readers get another wording than the one that was written.",
    "spelling": "The site shows other characters than the page has.",
    "missing": "Readers do not get this passage at all.",
    "section": "Readers do not get this section at all.",
    "hidden": "Some readers do not see this passage, although it is in the page.",
    "notice": "Readers do not see that this passage warns them.",
    "order": "Readers follow the steps in another order.",
    "layout": "Commands or lists read differently from how they were written.",
    "page": "Readers find no usable page at this address.",
    "address": "Only one of the pages can be reached.",
    "error": "Readers get an error instead of the page.",
    "fallback": "Readers get the page in another language without being told.",
    "content": "Readers get the text of something else.",
    "draft": "Readers take a text for valid that was not released or was replaced.",
    "stale": "Readers still get a text that was removed.",
    "added": "Readers get a text that no written page explains.",
    "string": "Readers get an old, foreign or unfinished label.",
    "placeholder": "Readers see an unfinished expression.",
    "comment": "Readers see a remark that was not meant for them.",
    "image": "Readers miss a picture or its description.",
    "link": "Readers do not arrive where the page sends them.",
    "title": "Search results and browser tabs name the page wrongly.",
    "description": "Search results and previews describe the page wrongly.",
    "metadata": "Search engines treat the page differently from what was intended.",
    "language": "Browsers, search engines and screen readers handle the text wrongly.",
    "stray": "Readers still reach a page that nobody maintains.",
    "index": "Readers and search engines miss pages or are sent to missing ones.",
}


def site_from(data: Mapping[str, Any]) -> Site:
    values = dict(data)
    values["routes"] = tuple(Route(**x) for x in values["routes"])
    values["omissions"] = tuple(Omission(**{k: tuple(v) if isinstance(v, (list, tuple)) else v for k, v in x.items()}) for x in values["omissions"])
    return Site(**{f.name: tuple(v) if isinstance(v := values[f.name], list) else v for f in fields(Site)})


@dataclass
class Examined:
    """`reads` names every file that the answer rests on, with its content or nothing if it is absent."""

    points: list[Point] = field(default_factory=list)
    omitted: list[tuple[str, Point]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    reads: dict[str, str | None] = field(default_factory=dict)
    written: int = 0
    found: int = 0

    def content(self) -> str:
        """Equal for equal differences. Line numbers and explanations do not count."""
        return digest([[key(p), p.severity, p.open] for p in self.points])

    def wire(self) -> dict[str, Any]:
        return {"passages": self.written, "shown": self.found, "points": [{k: v for k, v in plain(p).items() if v not in ("", [], None, False)} for p in self.points],
                "omitted": [{"omission": i, "kind": p.kind, "text": p.text[:300]} for i, p in self.omitted], "notes": self.notes}


def key(point: Point) -> str:
    """Identity of a difference while the page around it changes."""
    return digest([point.kind, point.view, point.cause, "" if point.cause and point.kind != "hidden" else tidy(point.text), tidy(point.shown)])


def point_from(data: Mapping[str, Any]) -> Point:
    return Point(**{**data, "heading": tuple(data.get("heading", ()))})


def points_of(observed: Mapping[str, Any]) -> list[Point]:
    return [point_from(p) for p in observed["points"]]


def judge(observed: Mapping[str, Any]) -> Judgment:
    """Any difference contradicts that the page is shown as written. What could not be checked leaves it open."""
    points = points_of(observed)
    sure, doubt = [p for p in points if not p.open], [p for p in points if p.open]
    told = lambda items: ". ".join(p.told.rstrip(".") for p in items[:TOLD]) + (f". And {len(items) - TOLD} more" if len(items) > TOLD else "")  # noqa: E731
    parts = tuple(Part(subject=(p.text or p.kind)[:300], verdict="insufficient" if p.open else "contradicted", reason=p.told) for p in points)
    if sure:
        return Judgment("disagrees", told(sure) + (f". {len(doubt)} more could not be checked" if doubt else ""), parts=parts)
    if doubt:
        return Judgment("unknown", told(doubt), parts=parts)
    return Judgment("agrees", f"readers get what was written, {observed['shown']} of {observed['passages']} passages were compared" if observed["passages"] else "nothing differs", complete=True)


def news(old: Mapping[str, Any], new: Mapping[str, Any]) -> list[str]:
    """Differences that came or went."""
    before, after = ({key(p): p for p in points_of(x)} for x in (old, new))
    return [f"new: {p.told}" for k, p in after.items() if k not in before] + [f"no longer: {p.told}" for k, p in before.items() if k not in after] or ["the way it was compared changed"]


class Catalog:
    """Texts that a site adds to its pages, such as the label of a button."""

    def __init__(self, entries: Iterable[tuple[str, str]]):
        self.entries = [(k, tidy(re.sub(r"<[^>]+>", " ", v))) for k, v in entries if v.strip()]
        self.exact = {}
        for name, value in self.entries:
            self.exact.setdefault(value, name)
        self.patterns = [(re.compile("(?:.{1,80}?)".join(re.escape(x) for x in _FILLED.split(value))), name) for name, value in self.entries if _FILLED.search(value) and _FILLED.sub("", value).strip()]
        self.keys = {k for k, _ in self.entries}

    def name(self, text: str) -> str | None:
        return self.exact.get(text) or next((n for p, n in self.patterns if p.fullmatch(text)), None)


class Publication:
    """One site at one time. `past` holds what the written files said in every capture so far."""

    def __init__(self, site: Site, source: View, rendered: View, languages: Iterable[str], past: Callable[[], Past] = Past):
        self.site, self.source, self.rendered, self._past = site, source, rendered, past
        self.languages = tuple(languages)
        self.titles: dict[str, tuple[str, ...]] = {}
        self._sheets: dict[tuple[str, str], tuple[css.Sheet, list[str]]] = {}
        self._catalogs: dict[tuple[str, str], Catalog] = {}
        self._formers: dict[str, list[tuple[Catalog, str, str]]] = {}
        self._former_titles: dict[str, dict[str, str]] = {}
        self._former_texts: dict[str, dict[str, str]] = {}
        self._own = [re.compile(".*".join(map(re.escape, tidy(x).split("*")))) for x in site.generated]
        base = urlsplit(site.base)
        self.host, self.prefix = base.netloc, base.path if base.path.endswith("/") else base.path + "/"

    # Addresses ----------------------------------------------------------------------------------------------

    def address(self, path: str) -> Address | None:
        entry = self.source.entry(path)
        return routes.address(self.site, path, (entry.language if entry else None) or self.languages[0], self.languages)

    @cached_property
    def pages(self) -> dict[str, Address]:
        """Every written page that has an address."""
        return {p: found for p in self.source.entries if self.source.is_document(p) and (found := self.address(p)) is not None}

    @cached_property
    def origins(self) -> dict[str, list[str]]:
        """Written pages by the path at which the site shows them, in every view."""
        found: dict[str, list[str]] = {}
        for path, place in self.pages.items():
            for target in (place.path, *(place.view(v) for v in self.site.views.values())):
                found.setdefault(target, []).append(path)
        return found

    def strays(self) -> list[str]:
        """Pages of the site that nobody wrote and that the project does not explain."""
        return [p for p, e in self.rendered.entries.items() if e.media_type == "text/html" and p not in self.origins and not select.first(self.site.own, p)]

    def indexes(self) -> list[str]:
        """Lists of pages for machines."""
        return [p for p in self.rendered.entries if p.rpartition("/")[2] in ("sitemap.xml", "llms.txt", "search.json", "search_index.json", "index.json", "search-index.json") and not select.first(self.site.own, p)]

    def _absent(self, path: str) -> str:
        """Why a path that is not in the capture may exist nevertheless."""
        if why := self.rendered.hidden(path):
            return why
        rule = next((i.rule for i in self.rendered.manifest.ignored if i.path == path or i.path.endswith("/") and path.startswith(i.path)), "")
        return f"the project leaves {path} out ({rule})" if rule else ""

    def resolve(self, page: str, href: str) -> tuple[str, str] | None:
        """File and fragment behind a link of the site, or nothing if it leads elsewhere."""
        try:
            parts = urlsplit(urljoin(f"http://site.invalid{self.prefix}{page}", href.strip()))
        except ValueError:
            return "", href
        if parts.scheme not in ("http", "https") or parts.netloc not in ("site.invalid", self.host) or not parts.path.startswith(self.prefix) and parts.path + "/" != self.prefix:
            return None
        path = unquote(parts.path)[len(self.prefix):]
        options = [path + "index.html"] if path == "" or path.endswith("/") else [path, f"{path}.html", f"{path}/index.html"]
        return next((o for o in options if o in self.rendered.entries), options[-1] if "." not in path.rpartition("/")[2] or path.endswith("/") else options[0]), unquote(parts.fragment)

    # Files --------------------------------------------------------------------------------------------------

    def _read(self, result: Examined, view: View, path: str) -> None:
        entry = view.entry(path)
        result.reads[f"file:{view.source} {path}"] = entry.blob if entry else None

    def _sheet(self, path: str, medium: str) -> tuple[css.Sheet, list[str]]:
        """The rules of a style sheet and of all that it imports, and what could not be read."""
        if (path, medium) not in self._sheets:
            rules, missing, seen = css.Sheet(), [], set()

            def load(name: str, media: str) -> None:
                if name in seen or len(seen) > 64:
                    return
                seen.add(name)
                try:
                    part = css.read_sheet(self.rendered.text(name).text, name, media)
                except InvalidInput as error:
                    missing.append(f"{name}: {error}")
                    return
                for link in part.imports:
                    if (target := self.resolve(name, link)) is not None:
                        load(target[0], media)
                    else:
                        missing.append(f"{link} is outside of the capture")
                rules.rules += part.rules
            load(path, medium)
            rules.rules = [replace(x, order=order) for order, x in enumerate(rules.rules)]  # Imported rules stand first.
            self._sheets[path, medium] = rules, missing
        return self._sheets[path, medium]

    def _styles(self, result: Examined, target: str, page: Page) -> tuple[list[css.Sheet], list[str]]:
        sheets, missing = [], []
        for node in page.elements:
            sheet = None
            if node.tag == "style":
                sheet = css.read_sheet(node.text(), target, node.attrs.get("media", ""), first=page.source.count("\n", 0, node.inner) + 1)
            elif node.tag == "link" and "stylesheet" in node.attrs.get("rel", "").casefold().split() and "alternate" not in node.attrs.get("rel", "").casefold() and "disabled" not in node.attrs:
                found = self.resolve(target, node.attrs.get("href", ""))
                if found is None:
                    if not node.attrs.get("href", "").startswith(self.site.outside):
                        missing.append(f"{node.attrs.get('href')} is outside of the capture")
                    continue
                self._read(result, self.rendered, found[0])
                sheet, unread = self._sheet(found[0], node.attrs.get("media", ""))
                missing += unread
            if sheet is not None:
                sheets.append(sheet)
        return sheets, missing

    def _strings(self, tag: str, paths: Iterable[str] | None = None) -> list[str]:
        """Catalogs of one language."""
        names = tuple(x for pattern in self.site.strings for x in ([pattern] if "{lang}" not in pattern else [pattern.replace("{lang}", n) for n in dict.fromkeys((tag, self.site.languages.get(tag, tag)))]))
        return [p for p in (self.source.entries if paths is None else paths) if select.first(names, p)] if names else []

    def _former(self, tag: str) -> list[tuple[Catalog, str, str]]:
        """Earlier contents of the catalogs, with their path and revision."""
        if tag not in self._formers:
            found = []
            for path in self._strings(tag, self.past.paths()):
                for view, when in self.past.of(path, FORMER):
                    try:
                        found.append((self._load(view, path), path, when[:20]))
                    except InvalidInput:
                        continue  # An earlier version was not readable. It is no text that the site could show.
            self._formers[tag] = found
        return self._formers[tag]

    def _load(self, view: View, path: str) -> Catalog:
        name = (view.snapshot, path)
        if name not in self._catalogs:
            self._catalogs[name] = Catalog((k.replace('"', ""), str(n.value)) for k, n in view.node(path).leaves() if n.kind == "scalar" and isinstance(n.value, str))
        return self._catalogs[name]

    @cached_property
    def past(self) -> Earlier:
        return Earlier(self._past(), self.source, self.source.content)

    @cached_property
    def families(self) -> dict[Any, list[tuple[str, Address]]]:
        """Pages that say the same in different languages, by the parts of their address without the language."""
        found: dict[Any, list[tuple[str, Address]]] = {}
        for path, place in self.pages.items():
            found.setdefault(_family(place), []).append((path, place))
        return found

    # Written pages ------------------------------------------------------------------------------------------

    def _titles(self, view: View, path: str) -> tuple[str, ...]:
        """Names of a page: the title in its settings and its first heading."""
        try:
            blocks = view.document(path).blocks
        except InvalidInput:
            return ()
        found = [next((b.text for b in blocks if b.form == "title"), ""), next((b.text for b in blocks if b.form == "heading" and b.attrs["level"] == 1), "")]
        found += [b.text for b in blocks if b.form == "metadata" and b.attrs.get("key") in ("sidebar_label", "nav_title", "linkTitle", "short_title", "menu_title")]
        return tuple(dict.fromkeys(t for x in found if (t := tidy(x))))

    def title(self, path: str) -> tuple[str, ...]:
        if path not in self.titles:
            self.titles[path] = self._titles(self.source, path)
        return self.titles[path]

    def _units(self, view: View, path: str) -> list[Unit]:
        """The text of a written page. What it includes from other files stands at its place."""
        units = written(view.document(path), self.site.variables)
        if not self.site.includes:
            return units
        found = []
        for unit in units:
            inserted = next((m[1] for p in self.site.includes for m in [re.fullmatch(re.escape(squash(p)).replace(re.escape("{path}"), "(.+?)"), unit.template or squash(unit.text))] if m), None)
            where = next((x for x in (posixpath.normpath(posixpath.join(posixpath.dirname(path), inserted)), posixpath.normpath(inserted)) if x in view.entries and x != path), None) if inserted else None
            found += [replace(u, line=unit.line, start=unit.start, heading=(*unit.heading, *u.heading)) for u in written(view.document(where), self.site.variables)] if where else [unit]
        return found

    def _included(self, result: Examined, path: str) -> None:
        for unit in written(self.source.document(path), self.site.variables):
            for pattern in self.site.includes:
                if found := re.fullmatch(re.escape(squash(pattern)).replace(re.escape("{path}"), "(.+?)"), unit.template or squash(unit.text)):
                    for name in (posixpath.normpath(posixpath.join(posixpath.dirname(path), found[1])), posixpath.normpath(found[1])):
                        self._read(result, self.source, name)

    # Examination --------------------------------------------------------------------------------------------

    def examine(self, path: str) -> Examined:
        """Everything that readers of the site get differently from what the written page says."""
        result = Examined()
        self._read(result, self.source, path)
        place = self.address(path)
        if place is None:
            return Examined([Point("address", "Medium", path, f"No route of the site {self.site.id} covers {path}", open=True)])
        try:
            document, tag = self.source.document(path), (self.source.entry(path).language or self.languages[0])
        except InvalidInput as error:
            result.points.append(Point("page", "Medium", path, f"{path} cannot be read: {error}", open=True))
            return result
        self._included(result, path)
        draft = page_info(document, tag).state != "current"
        units = self._units(self.source, path)
        result.written = len(units)
        name = (self.title(path) or (path,))[0]
        if others := [p for p in self.origins[place.path] if p != path]:
            result.points.append(Point("address", "High", name, f"{path} and {others[0]} have the same address {place.path}", cause=f"address {place.path}"))
        for view, target in (("", place.path), *((v, place.view(p)) for v, p in self.site.views.items())):
            self._read(result, self.rendered, target)
            entry = self.rendered.entry(target)
            if entry is None:
                if draft:
                    continue
                if why := self._absent(target):
                    result.points.append(Point("page", "Medium", name, f"{target} was not captured: {why}", view=view, open=True))
                elif not view or result.found:
                    told = f"The site has no page for {path}. It belongs at {target}" if not view else f"The view {view} has no page for {path}. It belongs at {target}"
                    result.points.append(Point("page", "High", name, told, view=view))
            elif draft:
                result.points.append(Point("draft", "High", name, f"{path} is a draft or was replaced, and the site shows it at {target}", view=view))
            else:
                self._compare(result, path, target, view, tag, units, place)
        # A view that has the same difference as the page itself adds nothing.
        plain_ = {key(replace(p, view="")) for p in result.points if not p.view}
        points = [p for p in result.points if p.view not in self.site.views or key(replace(p, view="")) not in plain_]
        result.points = []
        for point in dict.fromkeys(points):
            rule = next((o for o in self.site.omissions if self._omits(o, path, point)), None)
            if rule is not None:
                result.omitted.append((rule.id, point))
            else:
                result.points.append(point)
        result.points.sort(key=lambda p: (p.open, _ORDER.index(p.severity), bool(p.view), p.line or 0))
        if len(result.points) > LIMIT:
            rest = result.points[LIMIT:]
            result.points[LIMIT:] = [Point("more", rest[0].severity, name, f"{path} has {len(rest)} more differences", open=all(p.open for p in rest))]
        return result

    @staticmethod
    def _omits(rule: Omission, path: str, point: Point) -> bool:
        if point.kind not in ("missing", "section", "hidden", "page", "image", "unread") or not select.first(rule.pages, path):
            return False
        if rule.views and (point.view or "page") not in rule.views:
            return False
        named = {tidy(h).casefold() for h in rule.headings}
        if named & {tidy(h).casefold() for h in (*point.heading, *([point.text] if point.kind == "section" else []))}:
            return True
        text = tidy(point.text)
        return any(re.fullmatch(".*".join(map(re.escape, tidy(t).split("*"))), text) for t in rule.texts) or not rule.headings and not rule.texts

    def _compare(self, result: Examined, path: str, target: str, view: str, tag: str, units: list[Unit], place: Address) -> None:
        name = (self.title(path) or (path,))[0]
        add = result.points.append
        try:
            page = self.rendered.page(target)
            text = self.rendered.text(target)
        except InvalidInput as error:
            add(Point("page", "Medium", name, f"{target} cannot be read: {error}", view=view, open=True))
            return
        titles = [b.text for b in page.blocks if b.status == "parsed" and (b.form == "title" and not b.attrs.get("name") or b.form == "heading" and b.attrs["level"] == 1)]
        if (wrong := failed(titles, tag)) and not failed(self.title(path), tag):
            add(Point("error", "High", name, f"The site shows the error page “{squash(wrong)[:120]}” at {target}", view=view, shown=wrong))
            return
        moved = next((n.attrs.get("content", "") for n in page.elements if n.tag == "meta" and n.attrs.get("http-equiv", "").casefold() == "refresh" and "url=" in n.attrs.get("content", "").casefold()), None)
        if moved is not None:
            goal = re.split("(?i)url=", moved)[1].strip(" \"'")[:160]
            add(Point("page", "High", name, f"{target} only sends readers to {goal}", view=view, shown=moved))
            return
        root = root_of(page, self.site.content)
        if root is None:
            add(Point("page", "Medium", name, f"{target} has no element {self.site.content}, so its text could not be compared", view=view, open=True, cause=f"content {self.site.content}"))
            return
        sheets, missing = self._styles(result, target, page)
        content, frame = shown(page, root, css.hidden(page, sheets), text.line_of)
        found = compare(units, content, tag, view, frame)
        found.frame = frame
        if units and not found.found and not any(u.gone for u in content) and sum(len(u.plain.split()) for u in content) < 20 and any(n.tag == "script" for n in page.elements):
            add(Point("page", "Medium", name, f"{target} has no text without its scripts. Capture it after they ran", view=view, open=True))
            return
        if not view:
            result.found = found.found
        if missing:
            add(Point("style", "Medium", missing[0], f"Whether the page hides text could not be checked. {missing[0]}", view=view, open=True, cause=f"style {missing[0]}"))
        if len(units) >= 3 and found.found < 0.2 * len(units) and (other := self._instead(path, target, content, place)):
            add(replace(other, view=view, text=name))
            return
        result.points += [self._explained(p, path) for p in found.points]
        self._added(result, path, target, view, tag, found, units, page)
        if view:
            return
        self._images(result, path, target, page, root, tag)
        self._links(result, path, target, page, root, tag)
        self._metadata(result, path, target, tag, page, place, units)

    def _instead(self, path: str, target: str, content: list[Unit], place: Address) -> Point | None:
        """What a page shows if it is not the text that was written for it."""
        seen = {u.plain for u in content if len(u.plain) > 12}
        for other, at in self.families[_family(place)]:
            if at.language != place.language and seen:
                texts = {u.plain for u in self._units(self.source, other) if len(u.plain) > 12}
                if len(texts & seen) >= 0.5 * len(seen):
                    return Point("fallback", "High", "", f"{target} shows the text of {other}, which is in {at.language} and not in {place.language}")
        return Point("content", "High", "", f"{target} shows another text. Almost nothing of {path} is there")

    def _explained(self, point: Point, path: str) -> Point:
        """Tell if the site shows what the page said earlier."""
        if point.shown and not point.open and (when := self._earlier(path, tidy(point.shown))):
            return replace(point, told=f"{point.told}. The site shows the text of {when}", note=when)
        return point

    def _earlier(self, path: str, text: str) -> str:
        """The last revision in which a page had this passage."""
        if path not in self._former_texts:
            found: dict[str, str] = {}
            for view, when in self.past.of(path, EARLIER):
                try:
                    units = written(view.document(path), self.site.variables)
                except InvalidInput:
                    continue  # An earlier version was not readable, so the text is not from there.
                for unit in units:
                    found.setdefault(unit.plain, f"revision {when[:20]}")
            self._former_texts[path] = found
        return self._former_texts[path].get(text, "")

    # Texts that nobody wrote on the page --------------------------------------------------------------------

    def _generated(self, text: str) -> bool:
        return any(p.fullmatch(text) for p in self._own)

    def _string(self, text: str, tag: str) -> Point | None:
        """An old, foreign or unresolved text of the interface."""
        for path in self._strings(tag):
            catalog = self._load(self.source, path)
            if text in catalog.keys and _KEY.fullmatch(text):
                return Point("string", "Medium", text, f"The site shows the key {text} instead of its text from {path}", shown=text, cause=f"string {text}")
        for catalog, path, when in self._former(tag):
            if (name := catalog.name(text)) is not None:
                now = next((v for p in self._strings(tag) for k, v in self._load(self.source, p).entries if k == name), None)
                told = f"{path} says “{now[:120]}” now" if now else f"{path} no longer has this text"
                return Point("string", "High" if gravity(text, tag) == "High" else "Medium", text, f"The site still shows “{text[:120]}”. {told}", shown=text, cause=f"string {text}", note=when)
        for other in self.languages:
            if other != tag:
                for path in self._strings(other):
                    name = self._load(self.source, path).name(text)
                    if name is not None and re.search(r"[^\W\d_]{2}", text):
                        return Point("string", "Medium", text, f"The site shows “{text[:120]}” in {other}, from {path}", shown=text, cause=f"string {tag} {text}")
        words = text.split()
        for path in self._strings(tag):
            for name, value in self._load(self.source, path).entries:
                if len(words) > 1 and value.split() and value != text and _near(value, text):
                    _, severity, told = contrast(value, text, tag)
                    return Point("string", severity, value, f"The site shows “{text[:120]}”, {path} says “{value[:120]}”: {told}", shown=text, cause=f"string {text}")
        return None

    def _added(self, result: Examined, path: str, target: str, view: str, tag: str, found: Compared, units: list[Unit], page: Page) -> None:
        """Text around the page and text in it that the written page does not explain."""
        catalogs = []
        for other in self.languages:
            for name in self._strings(other):
                self._read(result, self.source, name)
                try:
                    catalog = self._load(self.source, name)
                except InvalidInput as error:
                    note = Point("string", "Medium", name, f"{name} cannot be read: {error}", open=True, cause=f"catalog {name}")
                    if note not in result.points:
                        result.points.append(note)
                    return
                if other == tag:
                    catalogs.append(catalog)
        known = {*self.title(path)}
        links = [(n.start, n.end, tidy(n.text()), t) for n in page.elements if n.tag == "a" and not n.attrs.get("href", "#").startswith("#") and (t := self.resolve(target, n.attrs["href"])) is not None]
        uncertain = next((u.template for u in units if u.template), "")
        try:
            comments = {tidy(b.text) for b in self.source.document(path).blocks if b.form == "comment" and b.text.strip()}
        except InvalidInput:
            comments = set()
        for unit, inside in [*((u, True) for u in found.extra), *((u, False) for u in found.frame if not u.gone)]:
            text = unit.plain
            if text in known or any(c.name(text) for c in catalogs) or self._generated(text):
                continue
            base = dict(shown=unit.text, shown_line=unit.line, view=view)
            if left := placeholder(unit.text):
                result.points.append(Point("placeholder", "Medium", left, f"{target} shows the unfinished expression {left}", cause=f"placeholder {left}", **base))
                continue
            origin = next((o for a, b, t, (goal, _) in links if a <= unit.start < b or unit.start <= a and b <= unit.end if t == text for o in self.origins.get(goal, ())), None)
            if origin is not None:
                if text in self.title(origin):
                    continue
                if when := self._renamed(origin, text):
                    now = (self.title(origin) or (origin,))[0]
                    result.points.append(Point("string", "Medium", text, f"A link to {origin} still says “{text[:120]}”. The page is called “{now[:120]}” now", cause=f"title {origin} {text}", note=when, **base))
                    continue
            if text in comments:
                result.points.append(Point("comment", "High", unit.text, f"The site shows a comment that was meant for editors: “{unit.text[:120]}”", **base))
            elif (point := self._string(text, tag)) is not None:
                result.points.append(replace(point, shown_line=unit.line, view=view))
            elif inside and (when := self._earlier(path, text)):
                result.points.append(Point("stale", gravity(unit.text, tag, unit.attrs.get("notice", "")), unit.text, f"The site still shows “{unit.text[:160]}”, which {path} no longer says", note=when, **base))
            elif inside and uncertain:
                result.points.append(Point("unread", "Medium", unit.text, f"“{unit.text[:120]}” may come from {uncertain}, which was not expanded", open=True, cause=f"unread {uncertain}", **base))
            elif inside:
                short = len(text.split()) <= 4 and not facts(text, tag) and gravity(text, tag) != "High"
                result.points.append(Point("added", "Low" if short else gravity(unit.text, tag, unit.attrs.get("notice", "")), unit.text, f"The site shows “{unit.text[:160]}”, which nobody wrote on this page",
                                           cause=f"added {text}", **base))

    def _renamed(self, path: str, text: str) -> str:
        return self.former_titles(path).get(text, "")

    def former_titles(self, path: str) -> dict[str, str]:
        """What a page was called before, with the last revision that did so."""
        if path not in self._former_titles:
            found: dict[str, str] = {}
            for view, when in self.past.of(path, FORMER):
                for title in self._titles(view, path):
                    found.setdefault(title, when[:20])
            self._former_titles[path] = found
        return self._former_titles[path]

    # Pictures and links -------------------------------------------------------------------------------------

    def _images(self, result: Examined, path: str, target: str, page: Page, root: Element, tag: str) -> None:
        stem = lambda src: posixpath.splitext(posixpath.basename(urlsplit(src).path))[0]  # noqa: E731
        shown_ = [n for n in root.walk() if n.tag == "img" and not hidden(n)]
        free = list(shown_)
        line = self.rendered.text(target).line_of
        for block in self.source.document(path).blocks:
            if block.form != "alt" or block.status != "parsed" or not (src := block.attrs.get("src")):
                continue
            same = [n for n in free if stem(n.attrs.get("src", "")).startswith(stem(src))]
            node = next((n for n in same if tidy(n.attrs.get("alt", "")) == tidy(block.text)), None) or next(iter(same), None)
            place = dict(line=self.source.document(path).text.line_of(block.start), heading=block.heading)
            if node is None:
                result.points.append(Point("image", "Medium", block.text or src, f"The picture {src} is not shown", **place))
                continue
            free.remove(node)
            alt = node.attrs.get("alt", "")
            if tidy(alt) != tidy(block.text):
                told = contrast(tidy(block.text), tidy(alt), tag)[2] if alt.strip() else "it is missing"
                result.points.append(Point("image", gravity(block.text, tag), block.text or src, f"The description of the picture {src} differs: {told}", shown=alt, shown_line=line(node.start), **place))
        for node in free:
            if "alt" not in node.attrs:
                src = node.attrs.get("src", "")
                result.points.append(Point("image", "Low", src, f"The picture {src[:160]} has no description for readers who cannot see it", shown_line=line(node.start), cause=f"image {src}"))
        for node in shown_:
            goal = self.resolve(target, node.attrs.get("src", "")) if node.attrs.get("src", "").strip() and not node.attrs["src"].startswith("data:") else None
            if goal and goal[0] not in self.rendered.entries and not self._absent(goal[0]):
                self._read(result, self.rendered, goal[0])
                result.points.append(Point("image", "Medium", node.attrs["src"], f"The file of the picture {node.attrs['src'][:160]} is missing", shown_line=line(node.start), cause=f"file {goal[0]}"))

    def _anchors(self, path: str) -> set[str]:
        return {v for n in self.rendered.page(path).elements for v in (n.attrs.get("id"), n.attrs.get("name") if n.tag == "a" else None) if v}

    def _links(self, result: Examined, path: str, target: str, page: Page, root: Element, tag: str) -> None:
        line, inner = self.rendered.text(target).line_of, []
        for node in page.elements:
            href = node.attrs.get("href", "").strip() if node.tag == "a" else ""
            if not href or href == "#" or hidden(node) or noisy(node):
                continue
            goal, inside = self.resolve(target, href), root.start <= node.start < root.end
            text = squash(node.text()) or href
            if inside:
                inner.append((tidy(node.text()), goal[0] if goal else href))
            if goal is None:
                continue
            if goal[0] not in self.rendered.entries:
                if not self._absent(goal[0]):
                    self._read(result, self.rendered, goal[0])
                    result.points.append(Point("link", "Medium", text, f"The link “{text[:80]}” leads to {goal[0]}, which does not exist", shown=href, shown_line=line(node.start), cause=f"link {goal[0]}"))
            elif goal[1] and inside and self.rendered.entries[goal[0]].media_type == "text/html":
                self._read(result, self.rendered, goal[0])
                try:
                    known = self._anchors(goal[0])
                except InvalidInput:
                    continue
                if goal[1] not in known and goal[1] != "top":
                    result.points.append(Point("link", "Low", text, f"The link “{text[:80]}” leads to #{goal[1]}, which {goal[0]} does not have", shown=href, shown_line=line(node.start), cause=f"link {goal[0]}#{goal[1]}"))
        document = self.source.document(path)
        for block in document.blocks:
            href = str(block.attrs.get("href", ""))
            if block.form != "link" or block.status != "parsed" or block.attrs.get("definition") or not href or href.startswith("#"):
                continue
            leads = [g for t, g in inner if t == tidy(block.text)]
            wanted = self._wanted(path, href)
            if leads and wanted and wanted not in {g.rstrip("/") for g in leads}:
                place = dict(line=document.text.line_of(block.start), heading=block.heading)
                result.points.append(Point("link", "Medium", block.text, f"The link “{block.text[:80]}” leads to {leads[0]} and not to {wanted}", shown=leads[0], **place))

    def _wanted(self, path: str, href: str) -> str:
        """Where a link of a written page should lead, if that is known."""
        href = _fill_all(href, self.site.variables)
        parts = urlsplit(href)
        if parts.scheme in ("http", "https"):
            goal = self.resolve("index.html", href)
            return goal[0] if goal else href.rstrip("/")
        if parts.scheme or not parts.path or "{" in href:
            return ""
        name = posixpath.normpath(posixpath.join(posixpath.dirname(path), unquote(parts.path))) if not parts.path.startswith("/") else unquote(parts.path).lstrip("/")
        place = self.pages.get(name)
        return place.path if place else ""

    # Metadata -----------------------------------------------------------------------------------------------

    def _metadata(self, result: Examined, path: str, target: str, tag: str, page: Page, place: Address, units: list[Unit]) -> None:
        blocks = [b for b in page.blocks if b.status == "parsed"]
        document, line = self.source.document(path), self.rendered.text(target).line_of
        add = result.points.append
        titles = self.title(path)
        heads = [("title", b.text, b.start) for b in blocks if b.form == "title" and not b.attrs.get("name")]
        heads += [(b.attrs["name"], b.text, b.start) for b in blocks if b.form == "title" and b.attrs.get("name")]
        about = [(b.attrs.get("name", "description"), b.text, b.start) for b in blocks if b.form == "description"]
        for block in blocks:
            if block.form == "metadata" and not block.attrs.get("name"):
                for name, value in _summary(block.text):
                    (about if name == "description" else heads).append((f"the {name} for search engines", value, block.start))
        if titles and not any(n == "title" for n, *_ in heads):
            add(Point("title", "Medium", titles[0], f"{target} has no title"))
        for name, value, start in heads:
            if titles and not any(t.casefold() in tidy(value).casefold() for t in titles):
                when = next((x for t, x in self.former_titles(path).items() if t.casefold() in tidy(value).casefold()), "")
                add(Point("title", "Medium", titles[0], f"{name} is “{squash(value)[:160]}”, the page is called “{titles[0][:160]}”" + (f". It is the title of revision {when}" if when else ""),
                          shown=value, shown_line=line(start), note=when))
        stated = next((b.text for b in document.blocks if b.form == "description" and b.status == "parsed"), "")
        everything = " ".join(u.plain for u in units)
        if stated and not any(n == "description" for n, *_ in about):
            add(Point("description", "Low", stated, f"The description “{squash(stated)[:120]}” is not in the page"))
        for name, value, start in about:
            text = tidy(value)
            told = f"{name} is “{squash(value)[:160]}”"
            if stated and text != tidy(stated) and not (text.endswith("...") and tidy(stated).startswith(text[:-3].rstrip())):
                kind, severity, change = contrast(tidy(stated), text, tag)
                add(Point("description", "High" if kind in ("value", "meaning") else "Low" if kind == "spelling" else "Medium", stated, f"{told}, the page says “{squash(stated)[:160]}”: {change}", shown=value, shown_line=line(start)))
            elif not stated and text.rstrip(". ") not in everything:
                when = next((x[:20] for view, x in self.past.of(path, EARLIER) if text.rstrip(". ") in " ".join(u.plain for u in self._units(view, path))), "")
                add(Point("description", "Medium", value, f"{told}, which the page {f'no longer says since revision {when}' if when else 'does not say'}", shown=value, shown_line=line(start), note=when))
        self._language(result, target, tag, page, place)
        self._addresses(result, path, target, tag, page, place)

    def _language(self, result: Examined, target: str, tag: str, page: Page, place: Address) -> None:
        top = next((n for n in page.elements if n.tag == "html"), None)
        stated = top.attrs.get("lang", "") if top else ""
        names = {tag.casefold(), self.site.languages.get(tag, tag).casefold()}
        if not stated:
            result.points.append(Point("language", "Medium", tag, f"{target} does not say that it is in {tag}", cause=f"language {tag}"))
        elif stated.casefold().replace("_", "-") not in names and (stated.casefold().partition("-")[0] != tag.casefold().partition("-")[0] or "-" in tag and "-" in stated):
            result.points.append(Point("language", "Medium", tag, f"{target} says that it is in {stated}, the page is in {tag}", shown=stated, cause=f"language {tag} {stated}"))
        if language(tag).direction == "rtl":
            root = root_of(page, self.site.content)
            around = [root, *root.ancestors()] if root else []
            styled = any("rtl" in re.sub(r"\s", "", n.attrs.get("style", "")).partition("direction:")[2][:4] for n in around)
            if not styled and next((n.attrs["dir"].casefold() for n in around if n.attrs.get("dir")), "ltr") != "rtl":
                result.points.append(Point("language", "Medium", tag, f"{target} is not set from right to left", cause=f"direction {tag}"))

    def _addresses(self, result: Examined, path: str, target: str, tag: str, page: Page, place: Address) -> None:
        document, line, others = self.source.document(path), self.rendered.text(target).line_of, {}
        settings = {str(b.attrs.get("key") or b.attrs.get("name")).casefold(): b.text.casefold() for b in document.blocks if b.form == "metadata"}
        for node in page.elements:
            if node.tag == "meta" and node.attrs.get("name", "").casefold() in ("robots", "googlebot") and re.search(r"\b(?:noindex|none)\b", node.attrs.get("content", "").casefold()):
                if not any(k in ("noindex", "robots", "search", "unlisted", "hidden", "sitemap") for k in settings):
                    result.points.append(Point("metadata", "Medium", "robots", f"{target} asks search engines to leave it out, the written page does not", shown=node.attrs["content"], shown_line=line(node.start), cause="robots"))
            if node.tag != "link" or not node.attrs.get("href"):
                continue
            kinds, goal = node.attrs.get("rel", "").casefold().split(), self.resolve(target, node.attrs["href"])
            if "canonical" in kinds and (goal is None or goal[0] != target):
                where = goal[0] if goal else node.attrs["href"]
                if goal is not None or self.host:
                    result.points.append(Point("metadata", "Medium", "canonical", f"{target} names {where} as its proper address", shown=node.attrs["href"], shown_line=line(node.start)))
            elif "alternate" in kinds and node.attrs.get("hreflang") and goal is not None:
                others[node.attrs["hreflang"].casefold()] = goal[0]
        siblings = {at.language: at.path for _, at in self.families[_family(place)]}
        if not others:
            return
        for other, goal in siblings.items():
            named = others.get(other.casefold(), others.get(self.site.languages.get(other, other).casefold(), others.get(other.casefold().partition("-")[0])))
            if named is None:
                result.points.append(Point("metadata", "Low", other, f"{target} does not name its page in {other}", cause=f"alternate {other}"))
            elif named != goal:
                result.points.append(Point("metadata", "Medium", other, f"{target} names {named} as its page in {other}, that is {goal}", shown=named))

    # Pages without a written one, and lists of pages --------------------------------------------------------

    def stray(self, path: str) -> Examined:
        """A page of the site that no written page explains."""
        result = Examined()
        self._read(result, self.rendered, path)
        for name in (options := routes.origins(self.site, path, self.languages)):
            self._read(result, self.source, name)
        if path not in self.rendered.entries or path not in self.strays():
            return result
        try:
            blocks = self.rendered.page(path).blocks
        except InvalidInput as error:
            result.points.append(Point("stray", "Medium", path, f"{path} cannot be read: {error}", open=True))
            return result
        name = next((squash(b.text) for b in blocks if b.form in ("heading", "title") and b.status == "parsed"), path)
        gone = next((when[:20] for o in options for _, when in self.past.of(o, 1)), "")
        blocked = next((why for o in options if (why := self.source.hidden(o))), "")
        why = f"{options[0]} was removed" if gone else f"there is no {options[0]}" if options else "no route leads to it"
        result.points.append(Point("stray", "Medium", name, f"The site shows {path}, but {why if not blocked else blocked}", shown=path, open=bool(blocked), note=gone))
        return result

    def index(self, path: str) -> Examined:
        """A list such as a sitemap that misses pages or names pages that do not exist."""
        result = Examined()
        self._read(result, self.rendered, path)
        try:
            text = self.rendered.text(path).text
        except InvalidInput as error:
            result.points.append(Point("index", "Medium", path, f"{path} cannot be read: {error}", open=True))
            return result
        named = {goal[0] for m in _LISTED[path.rpartition(".")[2]].finditer(text) if (goal := self.resolve(path, m[1])) is not None}
        expected = {a.path: p for p, a in self.pages.items() if a.path in self.rendered.entries}
        known = [p for p in expected if p in named]
        if not known:
            result.notes.append(f"{path} names no page of the site")
            return result
        base = posixpath.dirname(path)
        absent = [p for p in expected if p not in named and (not base or p.startswith(base + "/"))]
        for goal in sorted(g for g in named if g not in self.rendered.entries and not self._absent(g))[:20]:
            result.points.append(Point("index", "Medium", goal, f"{path} names {goal}, which does not exist", shown=goal))
        if absent:
            more = f" and {len(absent) - 3} more" if len(absent) > 3 else ""
            result.points.append(Point("index", "Low", path, f"{path} names {len(known)} of {len(known) + len(absent)} pages. Not {', '.join(sorted(absent)[:3])}{more}", cause=f"index {path}"))
        result.written, result.found = len(expected), len(known)
        return result


def _family(place: Address) -> Any:
    return tuple(sorted((k, v) for k, v in place.values.items() if k != routes.LANG))


def _near(left: str, right: str) -> bool:
    return SequenceMatcher(None, left.casefold().split(), right.casefold().split(), autojunk=False).ratio() >= 0.6


def _fill_all(text: str, variables: Mapping[str, str]) -> str:
    for name, value in variables.items():
        text = text.replace(name, value)
    return text


def _summary(text: str) -> Iterator[tuple[str, str]]:
    """Title and description in structured data."""
    try:
        pending = [json.loads(text)]
    except (ValueError, RecursionError):
        return
    while pending:
        item = pending.pop()
        if isinstance(item, list):
            pending += item
        elif isinstance(item, dict):
            if item.get("@type") in ("Article", "TechArticle", "WebPage", "HowTo", "NewsArticle", "BlogPosting", "FAQPage"):
                yield from ((k, item[n]) for n, k in (("headline", "title"), ("description", "description")) if isinstance(item.get(n), str) and item[n].strip())
            pending += [v for k, v in item.items() if k == "@graph"]


def shared(site: Site, source: View, rendered: View, before: tuple[View, View]) -> bool:
    """Whether something changed that every page of a site depends on: which files exist and what the pages are called."""
    old_source, old_rendered = before
    if source.entries.keys() != old_source.entries.keys() or rendered.entries.keys() != old_rendered.entries.keys():
        return True
    now, then = Publication(site, source, rendered, ("en",)), Publication(site, old_source, old_rendered, ("en",))
    return any(now.title(p) != then.title(p) for p, e in source.entries.items() if e.blob != old_source.entries[p].blob and source.is_document(p))
