"""Words for what an answer holds: the places in documents and the fixed sentences of the program. The answer itself stays as it is, and the words travel beside it."""
from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from ...report.advice import windowed
from ...report.arabic import nameless, sentence
from ...report.places import split

PLACES = {"place", "places", "at", "was", "where", "detail", "subject", "shown_at"}
SENTENCES = {"error", "reason", "reasons", "note", "notes", "detail", "limitations", "problem", "why", "told", "last", "impact", "set_aside", "refused", "stopped"}
MOST, LONGEST = 1000, 1500  # An answer with more is a long list, and then the rest keeps the words of the program.


def _texts(value: Any, key: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        if (key in PLACES or key in SENTENCES) and 1 < len(value) <= LONGEST:
            yield key, value
    elif isinstance(value, Mapping):
        for name, one in value.items():
            yield from _texts(one, key if key == "refused" else str(name))  # Each decision that is not possible, with the reason.
    elif isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        for one in value:
            yield from _texts(one, key)


def words(answer: Mapping[str, Any]) -> dict[str, Any]:
    """`places` holds the document and the place in it in English and Arabic, `said` a sentence without the numbers of records, with a page or a button in place of a command, and its Arabic words, both by what the answer has."""
    places: dict[str, list[str]] = {}
    said: dict[str, list[str]] = {}
    for key, text in _texts(answer):
        if len(places) + len(said) >= MOST:
            break
        if key in PLACES and text not in places and (found := split(text, "en")):
            places[text] = [*found, (split(text, "ar") or found)[1]]
        elif key in SENTENCES and text not in said and " " in text:
            bare, arabic = nameless(text), sentence(text, key != "error") or ""
            if arabic or key == "error":  # Anything else can be the words of a person, who may have meant the terminal.
                bare = windowed(bare)
            if arabic or bare != text:
                said[text] = [bare, arabic]
    return {k: v for k, v in (("places", places), ("said", said)) if v}
