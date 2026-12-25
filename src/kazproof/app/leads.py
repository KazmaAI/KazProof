"""Where pages lead: files of the same source that they link to or show. So a file that is linked and not there gets a name, and a picture stands with the page that shows it."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
import json
import posixpath
import re
from typing import Any
import unicodedata
from urllib.parse import unquote

from ..domain.errors import InvalidInput
from ..evidence.view import View
from ..extract.regions import Document
from ..extract.scans import SCANS
from ..storage.store import Store

VERSION = "leads-1"  # Part of the key of each page. Raise it when a page is asked for something else.
LINKS, SHOWS, WEARS = "links", "shows", "wears"
FRAME = ("navigation", "header", "footer")  # parts of a page that every page of a site has. A picture there is a logo or a sign
PAGES = (".md", ".markdown", ".mdx", ".html", ".htm", ".rst", ".adoc", ".php")  # A site shows a page that was written as `plans.md` as `plans.html`.
_ELSEWHERE = re.compile(r"[a-z][a-z0-9+.-]*:|[/\\#?]|.*(?:\{\{|\{%|<%|\$\{)", re.I)  # another protocol, a place of the whole site, a part of the same page or a name that a program fills in
_ADDRESS = re.compile(r"www\.|[^/?#]+@[a-z][^/?#]*\.[a-z]{2,}(?:[?#]|$)", re.I)  # written without its protocol
_USUAL = re.compile(r"(?:favicon|apple-touch-icon)\b[^/]*", re.I)  # Every browser asks for these, and no page names them.
_USED = re.compile(r"url\(\s*[\"']?([^\"')]+)[\"']?\s*\)", re.I)


def goal(page: str, address: str, *, rooted: bool = False) -> str:
    """The file inside of the source that a relative address means, or nothing if it means anything else. `rooted` also takes a place of the whole site, with its sign in front, because nobody knows whether the source is the whole site."""
    address = address.strip()
    if rooted and address[:1] == "/" and (name := goal("", address[1:])):
        return f"/{name}"
    if not address or _ELSEWHERE.match(address) or re.split(r"[?#]", address)[0].endswith("/"):
        return ""
    found = posixpath.normpath(posixpath.join(posixpath.dirname(page), unquote(re.split(r"[?#]", address)[0]).replace("\\", "/")))
    return "" if found in (".", "..") or found.startswith("../") or "." not in posixpath.basename(found).strip(".") else found


def of(document: Document, path: str) -> dict[str, list[str]]:
    """What is kept of a page when it is read."""
    found: dict[str, set[str]] = defaultdict(set)
    for block in document.blocks:
        if block.form == "link" and block.status == "parsed":
            address = str(block.attrs.get("href") or "").strip()
            found[LINKS].add("" if _ADDRESS.match(address) else goal(path, address))
        elif block.form == "metadata" and "icon" in str(block.attrs.get("name") or "").casefold():
            found[WEARS].add(goal(path, block.text, rooted=True))
        elif block.form == "alt" and block.attrs.get("src") and document.form != "html":
            found[SHOWS].add(goal(path, str(block.attrs["src"]), rooted=True))
    for source, area, plain in document.pictures:
        found[WEARS if plain or area in FRAME else SHOWS].add(goal(path, source, rooted=True))
    return {k: sorted(v - {""}) for k, v in sorted(found.items()) if v - {""}}


def empty(document: Document) -> bool:
    """Whether nothing stands in it for a reader, not even a picture. What could not be read is something else."""
    return not document.problems and not document.pictures and not any(b.status != "parsed" and b.form != "comment" or b.status == "parsed" and b.form not in ("metadata", "link", "comment") and (b.text.strip() or b.form in ("alt", "embedded")) for b in document.blocks)


@dataclass
class Leads:
    """What the pages of one source lead to, by the file."""

    links: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    shows: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    wears: set[str] = field(default_factory=set)

    def add(self, path: str, told: Mapping[str, Any]) -> None:
        for name in told.get(LINKS, ()):
            self.links[name].append(path)
        for name in told.get(SHOWS, ()):
            self.shows[name].append(path)
        self.wears.update(told.get(WEARS, ()))

    def showing(self, path: str) -> tuple[str, ...]:
        """The pages that show this picture."""
        return tuple(sorted({*self.shows.get(path, ()), *self.shows.get(f"/{path}", ())}))


def known(store: Store, method: str) -> dict[str, Leads]:
    """By source, from what was kept of each page."""
    found: dict[str, Leads] = defaultdict(Leads)
    for _, source, path, told, status in store.values("coverage", "source", "path", "extra.leads", "status", method=method):
        if told and status != "not_inspected":
            found[source].add(path, json.loads(told) if isinstance(told, str) else told)
    return found


def lost(view: View, leads: Leads) -> dict[str, list[str]]:
    """Files that a page links to or shows and that are not in the source, with these pages. A file that was left out by a rule is there, and so is a page under another ending."""
    entries = {_plain(x) for x in view.entries}
    there = {posixpath.splitext(x)[0] for x in entries if x.endswith(PAGES)}
    out = [_plain(x.path.rstrip("/")) for x in view.manifest.ignored]
    folders = {p for x in entries for p in _above(x)}

    def is_there(name: str) -> bool:
        plain = _plain(name)
        return name[0] == "/" or plain in entries or plain in folders or plain.endswith(PAGES) and posixpath.splitext(plain)[0] in there or bool(view.hidden(name)) or any(plain == x or plain.startswith(f"{x}/") for x in out)
    return {name: sorted({*leads.links.get(name, ()), *leads.shows.get(name, ())}) for name in sorted({*leads.links, *leads.shows}) if not is_there(name)}


def _plain(path: str) -> str:
    """Many computers open a file whatever the size of the letters in its name is, and some store a letter and its mark apart. Such a file is no missing one."""
    return unicodedata.normalize("NFC", path).casefold()


def _above(path: str) -> Iterable[str]:
    while path := posixpath.dirname(path):
        yield path


def is_picture(view: View, path: str) -> bool:
    """Whether text can stand in it that nobody read. A drawing says itself whether it has any."""
    entry = view.entries[path]
    if entry.media_type != "image/svg+xml" or entry.blob is None:
        return entry.media_type in SCANS
    try:
        return "<text" in view.text(path).text
    except InvalidInput:
        return False


def worn(view: View, leads: Leads) -> set[str]:
    """Pictures that only dress a site: those that a style sheet uses, and logos and signs that stand around the pages."""
    found = {x for x in view.entries if _USUAL.fullmatch(posixpath.basename(x))} | leads.wears
    for path, entry in view.entries.items():
        if entry.media_type == "text/css" and entry.blob is not None:
            try:
                found.update(goal(path, x, rooted=True) for x in _USED.findall(view.text(path).text))
            except InvalidInput:
                continue
    return {x.removeprefix("/") for x in found if not leads.showing(x.removeprefix("/"))}
