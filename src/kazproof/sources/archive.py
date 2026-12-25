"""Read members of a supplied directory or ZIP file. Nothing is extracted and no link is followed."""
from __future__ import annotations

import os
from pathlib import Path
import stat
import struct
import zipfile
import zlib

from ..domain.errors import InvalidInput
from ..domain.records import _relative as is_relative
from ..domain.wire import digest_bytes
from .local import settled, there

MEMBER_LIMIT = 512 * 1024 * 1024
TOTAL_LIMIT = 4 * 1024 * 1024 * 1024
MEMBER_COUNT = 1_000_000
RATIO = 200
_DAMAGE = (zipfile.BadZipFile, zlib.error, struct.error, NotImplementedError, RuntimeError, EOFError, OSError, ValueError, OverflowError)


class Archive:
    """Bounded access by exact member name. Every byte that is used can be listed with its digest."""

    def __init__(self, path: Path):
        self.read_digests: dict[str, str] = {}
        self._total = 0
        self._zip: zipfile.ZipFile | None = None
        settled(path)
        if path.is_dir():
            self.root = path.resolve(strict=True)
        elif path.is_file():
            try:
                self._zip = zipfile.ZipFile(path)
            except _DAMAGE:
                raise InvalidInput("the archive is neither a directory nor a readable ZIP file") from None
            self._check_zip(self._zip)
        else:
            raise InvalidInput("the archive path does not exist")

    @staticmethod
    def _check_zip(handle: zipfile.ZipFile) -> None:
        members = handle.infolist()
        if len(members) > MEMBER_COUNT:
            raise InvalidInput(f"the archive has more than {MEMBER_COUNT} members")
        seen = set()
        for item in members:
            name = item.filename
            if not is_relative(name.rstrip("/")) or name.casefold() in seen:
                raise InvalidInput(f"the archive has an unsafe or repeated member name {ascii(name)}")
            seen.add(name.casefold())
            if stat.S_ISLNK(item.external_attr >> 16):
                raise InvalidInput(f"the archive member {ascii(name)} is a link")
            if item.flag_bits & 1:
                raise InvalidInput(f"the archive member {ascii(name)} is encrypted")
            if item.file_size > 1024 * 1024 and item.file_size > RATIO * max(1, item.compress_size):
                raise InvalidInput(f"the archive member {ascii(name)} is compressed beyond the ratio {RATIO}")

    def __enter__(self) -> Archive:
        return self

    def __exit__(self, *_: object) -> None:
        if self._zip:
            self._zip.close()

    def has(self, name: str) -> bool:
        if self._zip:
            return name in self._zip.NameToInfo
        return is_relative(name) and there(self.root / name)

    def read(self, name: str) -> bytes:
        """Return the whole member after size and location checks."""
        if not is_relative(name):
            raise InvalidInput(f"unsafe archive member {ascii(name)}")
        if self._zip:
            if name not in self._zip.NameToInfo:
                raise InvalidInput(f"missing archive member {name}")
            size = self._zip.NameToInfo[name].file_size
            if size > MEMBER_LIMIT:
                raise InvalidInput(f"archive member {name} is larger than {MEMBER_LIMIT} bytes")
            try:
                with self._zip.open(name) as stream:
                    data = stream.read(size + 1)
            except _DAMAGE:
                raise InvalidInput(f"archive member {name} is damaged") from None
        else:
            path = self.root
            for part in name.split("/"):
                path = path / part
                if path.is_symlink():
                    raise InvalidInput(f"archive member {name} is a link")
            if not path.is_file() or not path.resolve().is_relative_to(self.root):
                raise InvalidInput(f"missing archive member {name}")
            with path.open("rb") as stream:
                # The requested length is reserved in memory, so ask for the real size and one more byte.
                size = os.fstat(stream.fileno()).st_size
                if size > MEMBER_LIMIT:
                    raise InvalidInput(f"archive member {name} is larger than {MEMBER_LIMIT} bytes")
                data = stream.read(size + 1)
            if len(data) != size:
                raise InvalidInput(f"archive member {name} changed while it was read")
        self._total += len(data)
        if self._total > TOTAL_LIMIT:
            raise InvalidInput(f"archive member {name} exceeds the size limit")
        self.read_digests[name] = digest_bytes(data)
        return data
