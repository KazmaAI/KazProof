"""Files of a captured site as a browser combines them: addresses, and style sheets that can hide text."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from urllib.parse import unquote, urlsplit

from ..domain.errors import InvalidInput
from ..extract import css
from ..extract.html import Page
from ..sources.address import based, split
from .points import Examined
from .view import View


class Rendered:
    """`base` is the address of the captured directory, `outside` the beginnings of addresses whose style sheets hide no text."""

    def __init__(self, view: View, base: str = "/", outside: Sequence[str] = ()):
        self.view, self.outside = view, tuple(outside)
        parts = urlsplit(base)
        self.host, self.prefix = parts.netloc, parts.path if parts.path.endswith("/") else parts.path + "/"
        self._sheets: dict[tuple[str, str], tuple[css.Sheet, list[str]]] = {}
        self._places: dict[str, str] = {}

    def absent(self, path: str) -> str:
        """Why a path that is not in the capture may exist nevertheless."""
        if why := self.view.hidden(path):
            return why
        rule = next((i.rule for i in self.view.manifest.ignored if i.path == path or i.path.endswith("/") and path.startswith(i.path)), "")
        return f"the project leaves {path} out ({rule})" if rule else ""

    def _place(self, page: str) -> str:
        """The address from which the links of a page lead on."""
        if page not in self._places:
            entry = self.view.entry(page)
            place = f"http://site.invalid{self.prefix}{entry.address if entry and entry.address else page}"
            if entry is not None and entry.media_type == "text/html":
                try:
                    place = based(next((n.attrs["href"] for n in self.view.page(page).elements if n.tag == "base" and n.attrs.get("href")), ""), place)
                except InvalidInput:
                    pass  # The comparison of the page tells that it cannot be read.
            self._places[page] = place
        return self._places[page]

    def resolve(self, page: str, href: str) -> tuple[str, str] | None:
        """File and fragment behind a link of the site, or nothing if it leads elsewhere."""
        parts = split(href, self._place(page))
        if parts is None:
            return "", href
        if parts.scheme not in ("http", "https") or parts.netloc not in ("site.invalid", self.host) or not parts.path.startswith(self.prefix) and parts.path + "/" != self.prefix:
            return None
        path = unquote(parts.path)[len(self.prefix):]
        options = [path + "index.html"] if path == "" or path.endswith("/") else [path, f"{path}.html", f"{path}/index.html"]
        target = next((o for o in options if o in self.view.entries), None)
        if target is None and (moved := next((o for o in options if o in (self.view.manifest.redirects or ())), None)) is not None:
            target = self.view.manifest.leads(moved)
            if "://" in target:
                return None
        return target or (options[-1] if "." not in path.rpartition("/")[2] or path.endswith("/") else options[0]), unquote(parts.fragment)

    def _sheet(self, path: str, medium: str) -> tuple[css.Sheet, list[str]]:
        """The rules of a style sheet and of all that it imports, and what could not be read."""
        if (path, medium) not in self._sheets:
            rules, missing, seen = css.Sheet(), [], set()

            def load(name: str, media: str) -> None:
                if name in seen or len(seen) > 64:
                    return
                seen.add(name)
                try:
                    part = css.read_sheet(self.view.text(name).text, name, media)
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

    def styles(self, result: Examined, target: str, page: Page) -> tuple[list[css.Sheet], list[str]]:
        sheets, missing = [], []
        for node in page.elements:
            sheet = None
            if node.tag == "style":
                sheet = css.read_sheet(node.text(), target, node.attrs.get("media", ""), first=page.source.count("\n", 0, node.inner) + 1)
            elif node.tag == "link" and "stylesheet" in node.attrs.get("rel", "").casefold().split() and "alternate" not in node.attrs.get("rel", "").casefold() and "disabled" not in node.attrs:
                found = self.resolve(target, node.attrs.get("href", ""))
                if found is None:
                    if not node.attrs.get("href", "").startswith(self.outside):
                        missing.append(f"{node.attrs.get('href')} is outside of the capture")
                    continue
                result.read(self.view, found[0])
                sheet, unread = self._sheet(found[0], node.attrs.get("media", ""))
                missing += unread
            if sheet is not None:
                sheets.append(sheet)
        return sheets, missing
