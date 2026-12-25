"""Which pages and program texts are versions of each other in another language. The project file declares it, nothing is guessed."""
from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field

from ..domain.wire import Structure, Text
from . import select
from .routes import LANG, fields, fill, match


@dataclass(frozen=True)
class Term(Structure):
    """A name that has one meaning in all documents, and what it limits, such as a plan. `gender` helps to check the words around it."""

    id: Text
    names: Mapping[str, tuple[str, ...]]
    scope: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    avoid: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    gender: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Way(Structure):
    """`written` finds an original, `version` says where its versions are. Without `written` the version holds its original itself, as some catalogs do."""

    version: Text
    written: str = ""


@dataclass(frozen=True)
class Labels(Structure):
    """Catalogs of the program that the pages describe. A field such as `{release}` takes its value from the path of the page."""

    source: Text
    path: Text

    def at(self, tag: str, values: Mapping[str, str], spec: Translation) -> str:
        return fill(self.path, {**values, LANG: spec.name(tag)})


@dataclass(frozen=True)
class Exemption(Structure):
    """A version that differs on purpose."""

    id: Text
    reason: Text
    pages: tuple[str, ...] = ("**",)
    headings: tuple[str, ...] = ()
    texts: tuple[str, ...] = ()
    languages: tuple[str, ...] = ()  # only these, all if empty
    kinds: tuple[str, ...] = ()  # the same for kinds of differences


@dataclass(frozen=True)
class Translation(Structure):
    id: Text
    source: Text
    versions: Text  # the source that holds the versions, often the same one
    original: Text
    languages: tuple[str, ...]
    known: tuple[str, ...]  # every other language of the project, so that no version is taken for an original
    pages: tuple[Way, ...] = ()
    catalogs: tuple[Way, ...] = ()
    names: Mapping[str, str] = field(default_factory=dict)  # how paths write a language
    fallback: Mapping[str, str] = field(default_factory=dict)  # language to the one that readers get if a page is missing
    labels: tuple[Labels, ...] = ()
    variables: Mapping[str, str] = field(default_factory=dict)
    base: str = "/"  # address of captured pages
    content: str | None = None  # element that holds the text of a captured page
    exceptions: tuple[Exemption, ...] = ()
    terms: tuple[Term, ...] = ()
    review: bool = False  # nothing counts as proven until a person who knows the language confirmed it

    def name(self, tag: str) -> str:
        return self.names.get(tag, tag)


@dataclass(frozen=True)
class Place:
    """One version and its original. `values` is what the path says."""

    original: str
    path: str
    language: str
    values: Mapping[str, str]


def _version(way: Way, path: str, tags: Mapping[str, str], only: str = "") -> tuple[str, dict[str, str]] | None:
    """Language and fields of a path at which a version can be. `only` is the language of a way that names none."""
    values = match(way.version, path, tags)
    if values is None:
        return None
    if LANG not in values:
        return (tag, values) if (tag := only or (next(iter(tags.values())) if len(tags) == 1 else "")) else None
    return tags[values[LANG]], values


def places(spec: Translation, ways: Iterable[Way], paths: Iterable[str], there: Collection[str] = (), spoken: Callable[[str], str | None] = lambda path: None) -> Iterator[Place]:
    """Every version that the originals among `paths` should have. The first way that fits decides, unless only a later one leads to a version that is `there`.

    `spoken` tells in which language a path is read. One in another language of the project is no original, if others are read in the language of the originals."""
    tags, ways = {spec.name(t): t for t in spec.known}, [w for w in ways if w.written]
    only = spec.languages[0] if len(spec.languages) == 1 else ""
    found: list[tuple[str, list[tuple[Way, Mapping[str, str]]]]] = []
    for path in paths:
        if spec.source == spec.versions and any(_version(w, path, tags, only) for w in ways):
            continue  # It is a version itself.
        if fitting := [(w, values) for w in ways if (values := match(w.written, path, (spec.name(spec.original),))) is not None]:
            found.append((path, fitting))
    sure = any(spoken(path) == spec.original for path, _ in found)
    for path, fitting in found:
        if sure and (tag := spoken(path)) != spec.original and tag in spec.known:
            continue
        for tag in spec.languages:
            options = [Place(path, fill(w.version, {**values, LANG: spec.name(tag)}), tag, values) for w, values in fitting]
            yield next((x for x in options if x.path in there), options[0])


def origins(spec: Translation, ways: Iterable[Way], path: str) -> Iterator[Place]:
    """Where originals of a version would be, by each way that fits."""
    tags = {spec.name(t): t for t in spec.languages}
    for way in ways:
        if (found := _version(way, path, tags)) is not None:
            tag, values = found
            yield Place(fill(way.written, {**values, LANG: spec.name(spec.original)}) if way.written else path, path, tag, values)


def origin(spec: Translation, ways: Iterable[Way], path: str) -> Place | None:
    """Where the original of a version would be, whether it exists or not."""
    return next(origins(spec, ways, path), None)


def alone(spec: Translation, ways: Iterable[Way], paths: Iterable[str]) -> Iterator[Place]:
    """Versions that hold their original themselves."""
    ways = [w for w in ways if not w.written]
    return (place for path in paths if (place := origin(spec, ways, path)) is not None)


def missing_fields(way: Way) -> set[str]:
    """Fields that only one side has. Without them, two originals could share one version."""
    return ({*fields(way.written)} ^ {*fields(way.version)}) - {LANG} if way.written else set()


def exempts(rule: Exemption, path: str, tag: str, kind: str, headings: Iterable[str], texts: Iterable[str]) -> bool:
    """`headings` and `texts` are what a difference is about, folded in the same way as the words of the rule."""
    if not select.first(rule.pages, path) or rule.languages and tag not in rule.languages or rule.kinds and kind not in rule.kinds:
        return False
    return not rule.headings and not rule.texts or bool({*rule.headings} & {*headings}) or any(t in texts for t in rule.texts)
