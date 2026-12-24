"""How another system hands over its documents: a page at a time, each document with its version, and also what is gone or may no longer be read.

A connector is a program that reads one request and writes one page, or a folder with such pages. It can be written in any language. `serve` does the reading and writing for one in Python.
"""
from __future__ import annotations

import base64
import binascii
from collections.abc import Callable
from dataclasses import dataclass, fields
import sys
from typing import IO, Any, Literal

from ..domain.errors import InvalidInput, UnsupportedSchema
from ..domain.records import RelativePath
from ..domain.wire import Count, Positive, Structure, Text, Time, build, canonical, loads, plain

REQUEST = "kazproof.connector-request"
PAGE = "kazproof.connector-page"
SCHEMA = 1
LARGEST = 64 * 1024 * 1024  # bytes of one page
MOST = 1000  # documents of one page
CURSOR = 4096  # characters
HIGHEST = 2 ** 63 - 1  # of versions and positions

Ask = Literal["full", "changes", "content"]


@dataclass(frozen=True)
class Request(Structure):
    """`full` lists every document of a scope, `changes` what happened since a cursor, `content` hands over the documents with these IDs as they are now."""

    scope: Text
    ask: Ask
    cursor: Text | None = None  # what `next` or `resume` of an earlier page said
    ids: tuple[Text, ...] = ()  # only for `content`
    limit: Positive = 500  # documents of one page

    def check(self) -> None:
        if (self.ask == "content") != bool(self.ids) or self.ids and self.cursor:
            raise InvalidInput("a request for content names documents and no cursor, every other one names none")


@dataclass(frozen=True)
class Item(Structure):
    """One document as it is at the position of its page. Its content can be left out, it is then asked for if it is not known."""

    id: Text  # stays the same if the document is moved or renamed
    version: Count  # rises with every change of the content
    state: Literal["present", "deleted", "hidden"] = "present"  # `hidden` may no longer be read, or nobody can tell whether it still exists
    path: RelativePath | None = None
    media_type: Text | None = None
    language: Text | None = None
    address: Text | None = None  # where people read it
    readers: tuple[Text, ...] | None = None  # who may read it, if the system tells
    text: str | None = None
    base64: str | None = None
    position: Count | None = None  # if it was seen earlier than the rest of the page

    def check(self) -> None:
        told = [f.name for f in fields(self) if f.name not in ("id", "version", "state", "position") and getattr(self, f.name) is not None]
        if self.state != "present" and told:
            raise InvalidInput(f"a document that is {self.state} is only named with its ID, version and position, and not with its {told[0]}")
        if self.state == "present" and self.path is None:
            raise InvalidInput("a document that is present needs a path")
        if max(self.version, self.position or 0) > HIGHEST:
            raise InvalidInput("a version or position is too large")
        if self.text is not None and self.base64 is not None:
            raise InvalidInput("a document has either text or base64")

    def content(self) -> bytes | None:
        if self.base64 is None:
            return None if self.text is None else self.text.encode("utf-8")
        try:
            return base64.b64decode(self.base64, validate=True)
        except (binascii.Error, ValueError):
            raise InvalidInput(f"the content of {self.path} is no base64") from None


@dataclass(frozen=True)
class Page(Structure):
    """The answer to one request. It repeats what was asked, so that a late answer is never taken for another one."""

    scope: Text
    ask: Ask
    cursor: Text | None = None
    position: Count | None = None  # number of the state of the system that the page speaks about. It never falls, and it is the same for all scopes
    items: tuple[Item, ...] = ()
    next: Text | None = None  # there is more
    resume: Text | None = None  # only on the last page: where the changes since the beginning of this pass start
    names_hidden: bool = False  # a full list also names what may not be read. What is missing in it was deleted
    stable: bool = False  # a full list names every document that did not change while it was read, whatever else changed. One that goes on after the last ID does, one that counts places does not
    error: Literal["busy", "expired", "denied", "failed"] | None = None  # `expired` is a cursor, `denied` the whole scope
    retry_after: Count | None = None  # seconds, for `busy`
    detail: str = ""  # for the operator. It is shown and never kept
    at: Time | None = None  # when the system was in this state, if that is not now. A folder of pages needs it, because nobody could tell its age otherwise

    def check(self) -> None:
        if self.error is not None:
            if self.items or self.next or self.resume:
                raise InvalidInput("a page with an error holds nothing else")
            return
        if self.position is None:
            raise InvalidInput("a page needs its position")
        if self.position > HIGHEST:
            raise InvalidInput("a version or position is too large")
        if self.next and self.resume:
            raise InvalidInput("a page has either next or resume")
        if self.ask == "content" and (self.next or self.resume):
            raise InvalidInput("a page with content is always the only one")
        if self.ask == "changes" and not (self.next or self.resume):
            raise InvalidInput("the last page of changes needs resume, so that the next changes can be asked for")
        if len(self.items) > MOST:
            raise InvalidInput(f"a page holds at most {MOST} documents")
        for cursor in (self.next, self.resume):
            if cursor and len(cursor) > CURSOR:
                raise InvalidInput(f"a cursor has at most {CURSOR} characters")
        if late := next((x for x in self.items if x.position is not None and x.position > self.position), None):
            raise InvalidInput(f"the document {late.id} is newer than its page")


class Foreign(InvalidInput):
    """Something else than what was expected, and not a damaged one."""


def _open(data: bytes, form: str, what: str) -> dict[str, Any]:
    if len(data) > LARGEST:
        raise InvalidInput(f"{what} is larger than {LARGEST >> 20} MiB")
    try:
        value = loads(data.decode("utf-8-sig"), what)
    except UnicodeDecodeError:
        raise InvalidInput(f"{what} is no UTF-8") from None
    if not isinstance(value, dict) or value.get("format") != form:
        raise Foreign(f"{what} has not the format {form}")
    if value.get("schema") != SCHEMA:
        raise UnsupportedSchema(f"{what} has not the schema {SCHEMA}")
    return {k: v for k, v in value.items() if k not in ("format", "schema")}


def _close(form: str, value: Any) -> bytes:
    """Without the fields that say nothing."""
    def filled(row: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in row.items() if v not in (None, "", False) and (k == "readers" or v != [])}
    row = filled(plain(value))
    if "items" in row:
        row["items"] = [{k: v for k, v in x.items() if v is not None} for x in row["items"]]
    return canonical({"format": form, "schema": SCHEMA, **row}).encode("utf-8")


def read_page(data: bytes) -> Page:
    return build(Page, _open(data, PAGE, "the page"), "page")


def write_page(page: Page) -> bytes:
    return _close(PAGE, page)


def read_request(data: bytes) -> Request:
    return build(Request, _open(data, REQUEST, "the request"), "request")


def write_request(request: Request) -> bytes:
    return _close(REQUEST, request)


def fits(page: Page, request: Request) -> str:
    """Why a page is no answer to a request, or nothing."""
    if (page.scope, page.ask, page.cursor) != (request.scope, request.ask, request.cursor):
        return "the page answers another request"
    if request.ask == "content" and (strange := next((x.id for x in page.items if x.id not in request.ids), None)):
        return f"the page holds the document {strange}, which was not asked for"
    if page.next is not None and page.next == request.cursor:
        return "the next page would be the same one again"
    return ""


def serve(answer: Callable[[Request], Page], stdin: IO[bytes] | None = None, stdout: IO[bytes] | None = None) -> None:
    """Read one request, let `answer` find the page and write it. An exception ends the program, and the operator sees its message."""
    request = read_request((stdin or sys.stdin.buffer).read())
    page = answer(request)
    if why := fits(page, request):
        raise InvalidInput(why)
    out = stdout or sys.stdout.buffer
    out.write(write_page(page))
    out.flush()
