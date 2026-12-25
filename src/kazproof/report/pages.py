"""The files that people read: a brief and a detailed report for each language. They link to each other."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from typing import TypeVar

from . import html as html_writer, markdown as markdown_writer, pdf as pdf_writer
from .compose import Composer
from .document import Document
from .fonts import Shelf
from .texts import NAMES, Words
from .view import Report

T = TypeVar("T")


def _files(report: Report, languages: Sequence[str], ending: str, write: Callable[[Document, Words, str, list[tuple[str, str, str]]], T]) -> Iterator[tuple[str, T]]:
    for language in languages:
        composer, words = Composer(report, language), Words(language)
        for name in ("brief", "report"):
            document = composer.brief() if name == "brief" else composer.detailed()
            twin = "report" if document.brief else "brief"
            others = [(words.text("detailed" if document.brief else "short"), language, f"{twin}.{language}.{ending}"), *((NAMES[x], x, f"{name}.{x}.{ending}") for x in languages if x != language)]
            yield f"{name}.{language}.{ending}", write(document, words, f"report.{language}.{ending}" if document.brief else "", others)


def html(report: Report, languages: Sequence[str], write: Callable[..., T] = html_writer.write) -> dict[str, T]:
    return dict(_files(report, languages, "html", lambda d, w, detailed, others: write(d, words={k: w.text(k) for k in ("all", "filter", "filter note")}, detailed=detailed, others=others)))


def stored(report: Report, languages: Sequence[str]) -> dict[str, bytes]:
    """The HTML files as they are written to a folder."""
    return html(report, languages, html_writer.encoded)


def markdown(report: Report, languages: Sequence[str]) -> dict[str, str]:
    return dict(_files(report, languages, "md", lambda d, _, detailed, others: markdown_writer.write(d, detailed=detailed, others=others)))


def pdf(report: Report, languages: Sequence[str], shelf: Shelf) -> dict[str, bytes]:
    """Files in the same language only link to each other. Few programs open a second PDF at the right place, so the pages never depend on it."""
    found = {}
    for language in languages:
        composer, words = Composer(report, language), Words(language)
        for name, document in (("brief", composer.brief()), ("report", composer.detailed())):
            found[f"{name}.{language}.pdf"] = pdf_writer.write(document, words=words, shelf=shelf, moment=report.moment, detailed=f"report.{language}.pdf" if document.brief else "")
    return found
