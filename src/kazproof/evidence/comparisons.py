"""Every kind of comparison between whole pages, chosen by what describes it."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

from ..domain.records import named_id
from ..sources.routes import Site
from . import site
from .links import SITE_PAGE
from .past import Past
from .points import Comparison
from .view import View

VERSION = site.VERSION
IMPACT = {SITE_PAGE: site.IMPACT}
Spec = Site


def method(spec: Spec) -> str:
    return SITE_PAGE


def sources(spec: Spec) -> tuple[str, str]:
    """Names of both sides, the one with the original first."""
    return spec.source, spec.rendered


def historic(spec: Spec) -> tuple[str, ...]:
    """Sources whose earlier captures explain something."""
    return (spec.source,)


def reasons(spec: Spec) -> dict[str, str]:
    """Why something differs on purpose, by the name of the rule."""
    return {o.id: o.reason for o in spec.omissions}


def spec_from(data: Mapping[str, Any]) -> Spec:
    return site.site_from(data)


def shared(spec: Spec, left: View, right: View, before: tuple[View, View]) -> bool:
    """Whether something changed that every pair depends on without naming it as a file."""
    return site.shared(spec, left, right, before)


def build(spec: Spec, view: Callable[[str], View | None], languages: Callable[[str], Iterable[str]], past: Callable[[str], Past]) -> Comparison | None:
    """Nothing if one of the sides was never captured."""
    names = [named_id("source", x) for x in sources(spec)]
    views = [view(n) for n in names]
    if None in views:
        return None
    return site.Publication(spec, *views, languages(names[0]), lambda: past(names[0]))
