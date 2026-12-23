"""Where a captured site shows a written page. Addresses are declared in the project file and never guessed."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
import re

from ..domain.errors import InvalidInput
from . import select

_FIELD = re.compile(r"\{([a-z]+)\}")
LANG, PAGE, TARGET = "lang", "page", "target"


@dataclass(frozen=True)
class Route:
    """`{page}` stands for a path with any number of directories, `{lang}` for a language, any other name for one part of a path."""

    written: str
    shown: str


@dataclass(frozen=True)
class Omission:
    """Text that a site leaves out on purpose."""

    id: str
    reason: str
    pages: tuple[str, ...] = ("**",)
    headings: tuple[str, ...] = ()
    texts: tuple[str, ...] = ()
    views: tuple[str, ...] = ()  # only these, all if empty


@dataclass(frozen=True)
class Site:
    id: str
    source: str
    rendered: str
    routes: tuple[Route, ...]
    languages: Mapping[str, str] = field(default_factory=dict)  # how the site writes a language in its addresses
    views: Mapping[str, str] = field(default_factory=dict)  # further captures of each page, such as one for small screens
    base: str = "/"
    content: str | None = None  # element that holds the text of a page
    strings: tuple[str, ...] = ()  # catalogs with the texts that the site adds
    generated: tuple[str, ...] = ()  # other texts that it adds
    own: tuple[str, ...] = ()  # pages without a written one
    variables: Mapping[str, str] = field(default_factory=dict)
    includes: tuple[str, ...] = ()  # instructions that insert another file, with `{path}`
    outside: tuple[str, ...] = ()  # beginnings of addresses whose style sheets hide no text
    omissions: tuple[Omission, ...] = ()


def fields(pattern: str) -> list[str]:
    return _FIELD.findall(pattern)


def check(pattern: str, known: Iterable[str] | None = None) -> None:
    """`known` are the names that may be used, any name if it is missing."""
    names = fields(pattern)
    if len(set(names)) != len(names):
        raise InvalidInput(f"{pattern} uses a name twice")
    if "{" in _FIELD.sub("", pattern) or "}" in _FIELD.sub("", pattern):
        raise InvalidInput(f"{pattern} expected names such as {{page}} in small letters")
    if known is not None and (unknown := set(names) - set(known)):
        raise InvalidInput(f"{pattern} uses {{{sorted(unknown)[0]}}}, which has no value")
    select.check(_FIELD.sub("x", pattern))


@lru_cache(maxsize=1024)
def _compiled(pattern: str, languages: tuple[str, ...]) -> re.Pattern[str]:
    parts, at = [], 0
    for found in _FIELD.finditer(pattern):
        parts.append(re.escape(pattern[at:found.start()]))
        inner = "|".join(re.escape(x) for x in sorted(languages, key=len, reverse=True)) if found[1] == LANG else ".+" if found[1] == PAGE else "[^/]+"
        parts.append(f"(?P<{found[1]}>{inner})")
        at = found.end()
    return re.compile("".join(parts) + re.escape(pattern[at:]))


def match(pattern: str, path: str, languages: Iterable[str]) -> dict[str, str] | None:
    found = _compiled(pattern, tuple(languages)).fullmatch(path)
    return found.groupdict() if found else None


def fill(pattern: str, values: Mapping[str, str]) -> str:
    return _FIELD.sub(lambda m: values[m[1]], pattern)


@dataclass(frozen=True)
class Address:
    """Where a page is shown and what its path says about it."""

    path: str
    language: str
    values: Mapping[str, str]

    def view(self, pattern: str) -> str:
        return fill(pattern, {**self.values, TARGET: self.path})


def address(site: Site, path: str, language: str, languages: Iterable[str]) -> Address | None:
    """The first route that fits decides. `language` is used if the path does not name one."""
    for route in site.routes:
        values = match(route.written, path, languages)
        if values is not None:
            language = values.get(LANG, language)
            values = {**values, LANG: site.languages.get(language, language)}
            return Address(fill(route.shown, values), language, values)
    return None


def origins(site: Site, path: str, languages: Iterable[str]) -> list[str]:
    """Written pages that would be shown at this address, whether they exist or not."""
    names = {site.languages.get(x, x): x for x in languages}
    found = []
    for route in site.routes:
        values = match(route.shown, path, names)
        if values is not None:
            if LANG in values:
                values[LANG] = names[values[LANG]]
            if set(fields(route.written)) <= values.keys():
                found.append(fill(route.written, values))
    return list(dict.fromkeys(found))
