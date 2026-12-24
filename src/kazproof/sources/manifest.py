"""What one capture of a source contained, left out or could not read."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields
import mimetypes
from typing import Any, Literal

from ..domain.errors import InvalidInput, UnsupportedSchema
from ..domain.records import Blob, Gap, RelativePath
from ..domain.wire import Count, Structure, Text, build, canonical, digest_bytes, loads, plain
from ..extract.api import api_type

FORMAT = "kazproof.snapshot-manifest"
SCHEMA = 1
Status = Literal["captured", "binary", "link", "too_large", "unreadable", "changed_while_reading", "submodule",
                 "pointer", "denied", "unavailable"]
READ = ("captured", "binary")
Sink = Callable[[bytes], str]
_TYPES = {**dict.fromkeys((".md", ".markdown", ".mdx", ".mdown", ".mkd", ".mkdn", ".mkdown", ".mdwn"), "text/markdown"), ".rst": "text/x-rst", ".txt": "text/plain",
          ".html": "text/html", ".htm": "text/html", ".xhtml": "text/html", ".json": "application/json",
          ".jsonl": "application/jsonl", ".toml": "application/toml", ".yaml": "application/yaml", ".yml": "application/yaml",
          ".csv": "text/csv", ".tsv": "text/tab-separated-values", ".ini": "text/x-ini", ".cfg": "text/x-ini",
          ".properties": "text/x-java-properties", ".env": "text/x-env", ".py": "text/x-python", ".xml": "application/xml",
          ".pdf": "application/pdf", ".hocr": "text/vnd.hocr+html", ".sh": "text/x-shellscript",
          **{f".{end}": f"application/vnd.openxmlformats-officedocument.{kind}" for end, kind in (
              ("docx", "wordprocessingml.document"), ("dotx", "wordprocessingml.template"), ("xlsx", "spreadsheetml.sheet"), ("xltx", "spreadsheetml.template"),
              ("pptx", "presentationml.presentation"), ("potx", "presentationml.template"), ("ppsx", "presentationml.slideshow"))},
          **{f".{end}": f"application/vnd.ms-{kind}.macroenabled.12" for end, kind in (
              ("docm", "word.document"), ("dotm", "word.template"), ("xlsm", "excel.sheet"), ("xltm", "excel.template"), ("xlsb", "excel.sheet.binary"),
              ("pptm", "powerpoint.presentation"), ("potm", "powerpoint.template"), ("ppsm", "powerpoint.slideshow"))},
          ".doc": "application/msword", ".xls": "application/vnd.ms-excel", ".ppt": "application/vnd.ms-powerpoint",
          **{f".{end}": f"application/vnd.oasis.opendocument.{kind}" for end, kind in (
              ("odt", "text"), ("ott", "text-template"), ("ods", "spreadsheet"), ("ots", "spreadsheet-template"), ("odp", "presentation"), ("otp", "presentation-template"))},
          ".rtf": "application/rtf", ".epub": "application/epub+zip", ".adoc": "text/asciidoc", ".asciidoc": "text/asciidoc", ".asc": "text/asciidoc", ".tex": "application/x-tex",
          ".org": "text/x-org", ".textile": "text/x-textile", ".wiki": "text/x-wiki", ".mediawiki": "text/x-wiki", ".ipynb": "application/x-ipynb+json", ".eml": "message/rfc822",
          ".msg": "application/vnd.ms-outlook", ".pages": "application/vnd.apple.pages", ".numbers": "application/vnd.apple.numbers"}
_NAMES = dict.fromkeys(("readme", "changelog", "contributing"), "text/plain")  # Many projects write them without an ending.
UNKNOWN = "application/octet-stream"


def media_type(path: str) -> str:
    """Use a fixed table first, so a result does not depend on the registry of one machine."""
    name = path.rpartition("/")[2].casefold()
    dot = name.rfind(".")
    if dot < 0:
        return _NAMES.get(name, UNKNOWN)
    return _TYPES.get(name[dot:]) or mimetypes.types_map.get(name[dot:], UNKNOWN)


@dataclass(frozen=True)
class Entry(Structure):
    path: RelativePath
    status: Status
    blob: Blob | None = None
    size: Count | None = None
    media_type: Text | None = None
    language: Text | None = None
    detail: str = ""
    address: Text | None = None  # where a site shows it, if the path does not say so
    readers: tuple[Text, ...] | None = None  # who may read it, if the system that it comes from tells
    transcript: Blob | None = None  # the text that was read out of a file without lines, with its places

    def check(self) -> None:
        if (self.status in READ) != (self.blob is not None) or self.transcript is not None and self.blob is None:
            raise InvalidInput(f"manifest entry {self.path} status does not match its content")

    @property
    def content(self) -> Blob | None:
        """What statements and places rest on. A later version can read the same file differently."""
        return self.transcript or self.blob


@dataclass(frozen=True)
class Ignored(Structure):
    path: Text
    rule: Text


@dataclass(frozen=True)
class Manifest(Structure):
    source: Text
    adapter: Text
    adapter_version: Text
    revision: Text
    policy: Mapping[str, Any]
    entries: tuple[Entry, ...]
    ignored: tuple[Ignored, ...] = ()
    gaps: tuple[Gap, ...] = ()
    absent: tuple[Text, ...] | None = None  # Asked for and not there. If it is set, no other missing path was looked for.
    redirects: Mapping[str, Text] | None = None  # further addresses, and the page or the place outside that readers get there

    def check(self) -> None:
        paths = [e.path for e in self.entries]
        if paths != sorted(set(paths)):
            raise InvalidInput("manifest entries must be unique and sorted by path")

    @property
    def completeness(self) -> str:
        return "partial" if self.gaps else "complete"

    def encode(self) -> bytes:
        """Fields that only some adapters use are left out if they are empty."""
        rows = [{k: v for k, v in plain(e).items() if v is not None or k not in ("address", "readers", "transcript")} for e in self.entries]
        return canonical({"format": FORMAT, "schema": SCHEMA,
                          **{f.name: value for f in fields(self) if (value := getattr(self, f.name)) is not None}, "entries": rows}).encode("utf-8")

    @classmethod
    def decode(cls, data: bytes) -> Manifest:
        value = loads(data.decode("utf-8", "strict"), "manifest")
        if not isinstance(value, dict) or value.get("format") != FORMAT:
            raise InvalidInput("not a snapshot manifest")
        if value.get("schema") != SCHEMA:
            raise UnsupportedSchema("unsupported snapshot manifest schema")
        return build(cls, {k: v for k, v in value.items() if k not in ("format", "schema")}, "manifest")

    def leads(self, path: str) -> str:
        """Where a further address ends."""
        for _ in range(8):
            if path not in (self.redirects or ()):
                break
            path = self.redirects[path]
        return path

    def by_path(self) -> dict[str, Entry]:
        return {e.path: e for e in self.entries}


def content_entry(path: str, data: bytes, language: str, sink: Sink, media: str | None = None) -> Entry:
    """Store the bytes and classify them. Pointer files stand for content that is not here. `media` is a known type that the name does not show."""
    if data.startswith(b"version https://git-lfs.github.com/spec/"):
        return Entry(path=path, status="pointer", size=len(data), detail="large file pointer without its content")
    wide = data.startswith((b"\xff\xfe", b"\xfe\xff"))
    status = "binary" if b"\0" in data[:8192] and not wide else "captured"
    return Entry(path=path, status=status, blob=sink(data), size=len(data), media_type=api_type(data, media or media_type(path)), language=language)


def entry_gaps(entries: list[Entry]) -> list[Gap]:
    return [Gap(subject=e.path, reason=e.status, detail=e.detail) for e in entries if e.status not in READ]


def content_revision(entries: list[Entry]) -> str:
    return "content:" + digest_bytes(canonical([[e.path, e.status, e.blob] for e in entries]).encode())[:16]


@dataclass(frozen=True)
class Difference:
    """`unknown` lists earlier files that an incomplete capture cannot confirm as deleted."""

    added: tuple[str, ...]
    removed: tuple[str, ...]
    modified: tuple[str, ...]
    renamed: tuple[tuple[str, str], ...]
    ambiguous: tuple[tuple[str, tuple[str, ...]], ...]
    unknown: tuple[str, ...]

    @property
    def changed(self) -> bool:
        return any(getattr(self, f.name) for f in fields(self))


def diff(old: Manifest, new: Manifest) -> Difference:
    """Compare by path, then pair moved files by identical content where exactly one pairing exists."""
    before, after = old.by_path(), new.by_path()
    same = before.keys() & after.keys()
    unknown = {p for p in same if after[p].status not in READ and before[p].status in READ}
    modified = {p for p in same - unknown if (before[p].content, before[p].status) != (after[p].content, after[p].status)}
    removed, added = before.keys() - after.keys(), after.keys() - before.keys()
    listed = not any(g.subject == "*" or g.subject.endswith("/") for g in new.gaps)
    gone, fresh = defaultdict(list), defaultdict(list)
    for path in sorted(removed):
        if before[path].blob:
            gone[before[path].blob].append(path)
    for path in sorted(added):
        if after[path].blob:
            fresh[after[path].blob].append(path)
    renamed, ambiguous = [], []
    for blob, sources in gone.items():
        targets = fresh.get(blob, [])
        if len(sources) == len(targets) == 1:
            renamed.append((sources[0], targets[0]))
        elif targets:
            ambiguous += [(path, tuple(targets)) for path in sources]
    removed -= {a for a, _ in renamed}
    added -= {b for _, b in renamed}
    if not listed:
        prefixes = tuple(g.subject for g in new.gaps if g.subject.endswith("/"))
        hidden = removed if any(g.subject == "*" for g in new.gaps) else {p for p in removed if p.startswith(prefixes)}
        unknown |= hidden
        removed -= hidden
    if new.absent is not None:  # Only what was asked for can be known to be gone.
        sure = {p for p in removed if p in new.absent or p in (new.redirects or ())}
        unknown |= removed - sure
        removed = sure
    return Difference(added=tuple(sorted(added)), removed=tuple(sorted(removed)), modified=tuple(sorted(modified)),
                      renamed=tuple(sorted(renamed)), ambiguous=tuple(sorted(ambiguous)), unknown=tuple(sorted(unknown)))
