"""Immutable content addressed by SHA-256. A digest is checked on every read."""
from __future__ import annotations

from collections.abc import Callable, Iterator
import os
from pathlib import Path
import re
import time
from typing import TypeVar

from ..domain.errors import IntegrityError, InvalidInput, NotFound
from ..domain.wire import digest_bytes
from ..sources.local import linked
from .leftover import file_beside

T = TypeVar("T")

_DIGEST = re.compile(r"[0-9a-f]{64}")


def sync_directory(path: Path) -> None:
    """Persist a rename. Windows has no directory handles for this and commits the entry itself."""
    if os.name == "nt":
        return
    handle = os.open(path, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)


def _patiently(action: Callable[[], T], path: Path) -> T:
    """Windows refuses to replace a file that another program reads, and to read one that is being replaced. A second command or a virus scanner does that, and it usually ends at once."""
    for pause in (0.01, 0.03, 0.1, 0.3, 0.6, None):
        try:
            return action()
        except PermissionError as error:
            if pause is None or path.is_dir():
                raise PermissionError(error.errno, error.strerror, str(path)) from None  # The person knows this name and not that of the temporary file.
            time.sleep(pause)
    raise AssertionError("unreachable")


def write_atomic(path: Path, data: bytes) -> None:
    """Readers see the old file or the complete new file, never a mixture."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = file_beside(path)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        _patiently(lambda: os.replace(temporary, path), path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    sync_directory(path.parent)


def _own(path: Path) -> Path:
    """This path if neither the file nor its folder is a link. KazProof makes none here, so one can only have come with a project from somewhere else, and it could lead to another computer."""
    for place in (path.parent, path):
        try:
            if linked(place):
                raise IntegrityError(f"content {path.parent.name}{path.name} was altered on disk")
        except FileNotFoundError:
            break
    return path


class BlobStore:
    """Content that stays."""

    def __init__(self, root: Path):
        self.root = root

    def path(self, digest: str) -> Path:
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            raise InvalidInput("expected a lowercase SHA-256 digest")
        return self.root / digest[:2] / digest[2:]

    def has(self, digest: str) -> bool:
        try:
            return _own(self.path(digest)).is_file()
        except IntegrityError:
            return False

    def put(self, data: bytes) -> str:
        digest = digest_bytes(data)
        path = self.path(digest)
        try:
            # Damaged bytes are replaced by the correct ones, even if the size still fits.
            if _own(path).stat().st_size == len(data) and digest_bytes(_patiently(path.read_bytes, path)) == digest:
                return digest
        except FileNotFoundError:
            pass
        except IntegrityError:
            if linked(path.parent):
                raise  # The new file takes the place of a link, but nothing is written behind one.
        write_atomic(path, data)
        return digest

    def get(self, digest: str) -> bytes:
        path = self.path(digest)
        try:
            data = _patiently(_own(path).read_bytes, path)
        except FileNotFoundError:
            raise NotFound(f"missing content {digest}") from None
        if digest_bytes(data) != digest:
            raise IntegrityError(f"content {digest} was altered on disk")
        return data

    def __iter__(self) -> Iterator[str]:
        if not self.root.is_dir():
            return
        for folder in sorted(self.root.iterdir()):
            if folder.is_dir() and len(folder.name) == 2:
                for path in sorted(folder.iterdir()):
                    if _DIGEST.fullmatch(folder.name + path.name):
                        yield folder.name + path.name

    def staged(self) -> _Staged:
        """The same content, and room for more that is forgotten."""
        return _Staged(self)

    def problems(self) -> list[str]:
        found = []
        for digest in self:
            try:
                self.get(digest)
            except (IntegrityError, NotFound, OSError) as error:
                found.append(str(error))
        return found


class Layered(BlobStore):
    """Content of its own above that of another store, which is only read."""

    def __init__(self, root: Path, below: BlobStore):
        super().__init__(root)
        self._below = below

    def has(self, digest: str) -> bool:
        return super().has(digest) or self._below.has(digest)

    def put(self, data: bytes) -> str:
        digest = digest_bytes(data)
        try:
            self._below.get(digest)
        except (NotFound, IntegrityError):
            super().put(data)
        return digest

    def get(self, digest: str) -> bytes:
        return super().get(digest) if super().has(digest) else self._below.get(digest)


class _Staged(BlobStore):
    def __init__(self, below: BlobStore):
        super().__init__(below.root)
        self._below, self._new = below, dict[str, bytes]()

    def has(self, digest: str) -> bool:
        return digest in self._new or self._below.has(digest)

    def put(self, data: bytes) -> str:
        digest = digest_bytes(data)
        try:
            self._below.get(digest)
        except (NotFound, IntegrityError):  # Damaged content is replaced like in the store itself.
            self._new[digest] = bytes(data)
        return digest

    def keep(self) -> None:
        """Store what was only kept in memory."""
        for data in self._new.values():
            self._below.put(data)
        self._new.clear()

    def get(self, digest: str) -> bytes:
        return self._new[digest] if digest in self._new else self._below.get(digest)
