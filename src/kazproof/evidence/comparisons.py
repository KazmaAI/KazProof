"""Every kind of comparison between whole pages, chosen by what describes it."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from ..domain.records import named_id
from ..sources.routes import Site
from ..sources.translations import Translation
from . import site, translation
from .links import SITE_PAGE, TRANSLATED
from .past import Past
from .points import Comparison
from .view import View

VERSION = f"{site.VERSION}.{translation.VERSION}"
IMPACT = {SITE_PAGE: site.IMPACT, TRANSLATED: translation.IMPACT}
Spec = Site | Translation


def method(spec: Spec) -> str:
    return SITE_PAGE if isinstance(spec, Site) else TRANSLATED


def sources(spec: Spec) -> tuple[str, ...]:
    """Names of all sources that are read: the one with the originals, the other side, and further ones."""
    return (spec.source, spec.rendered) if isinstance(spec, Site) else (spec.source, spec.versions, *(x.source for x in spec.labels))


def historic(spec: Spec) -> tuple[str, ...]:
    """Sources whose earlier captures explain something."""
    return (spec.source,) if isinstance(spec, Site) else tuple(dict.fromkeys((spec.source, spec.versions)))


def reasons(spec: Spec) -> dict[str, str]:
    """Why something differs on purpose, by the name of the rule."""
    return {x.id: x.reason for x in (spec.omissions if isinstance(spec, Site) else spec.exceptions)}


def spec_from(data: Mapping[str, Any]) -> Spec:
    if data["method"] == SITE_PAGE:
        return site.site_from(data)
    return translation.translation_from({k: v for k, v in data.items() if k != "method"})


def shared(spec: Spec, views: Sequence[View], before: Sequence[View]) -> bool:
    """Whether something changed that every pair depends on without naming it as a file."""
    return isinstance(spec, Site) and site.shared(spec, *views[:2], list(before[:2]))


def build(spec: Spec, view: Callable[[str], View | None], languages: Callable[[str], Iterable[str]], past: Callable[[str], Past]) -> Comparison | None:
    """Nothing if one of the two sides was never captured."""
    names = [named_id("source", x) for x in sources(spec)]
    left, right = view(names[0]), view(names[1])
    if left is None or right is None:
        return None
    if isinstance(spec, Site):
        return site.Publication(spec, left, right, languages(names[0]), lambda: past(names[0]))
    return translation.Translated(spec, left, right, {x.source: view(named_id("source", x.source)) for x in spec.labels}, past)
