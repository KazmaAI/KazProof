"""Pictures of pages. Another program recognizes their characters, and this module only decides what becomes of its answer."""
from __future__ import annotations

from collections.abc import Callable

from .layout import Sheet, compose
from .transcript import Scribe, Transcript

VERSION = "1"
SCANS = ("image/png", "image/jpeg", "image/tiff", "image/bmp", "image/gif", "image/webp")
WAITING = "the text of this picture was not recognized"

Recognize = Callable[[bytes], list[Sheet]]  # of a picture that is stored as one of `SCANS`


class Unrecognized(Exception):
    """Why a program found out nothing about a picture. The text is stored, so it holds no path and nothing that the program said."""


def read_scan(data: bytes, recognize: Recognize | None = None) -> Transcript:
    scribe = Scribe("scan", VERSION, unit="page")
    why = ""
    try:
        sheets = recognize(data) if recognize is not None else None
    except Unrecognized as error:
        sheets, why = None, f", because {error}"
    if sheets is None:
        scribe.pictures = 1
        scribe.problem("unsupported", WAITING + why)
        return scribe.done()
    compose(scribe, sheets)
    scribe.leave("page without any recognized text", sum(not s.words for s in sheets))
    return scribe.done(len(sheets))
