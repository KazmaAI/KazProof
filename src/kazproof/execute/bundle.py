"""Files on their way into the isolated place and back. Nothing that comes back is written to a disk."""
from __future__ import annotations

from collections.abc import Mapping
import io
import tarfile

MOST = 4096  # files that can come back


class Broken(ValueError):
    """What came back cannot be read. The example can write to the same pipe, so this proves nothing about it."""


def pack(files: Mapping[str, bytes]) -> bytes:
    """The same files give the same bytes."""
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for name in sorted(files):
            item = tarfile.TarInfo(name)
            item.size, item.mode = len(files[name]), 0o755
            archive.addfile(item, io.BytesIO(files[name]))
    return stream.getvalue()


def unpack(data: bytes) -> dict[str, bytes]:
    """Ordinary files by name. Links, devices and everything else are left out."""
    found: dict[str, bytes] = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
            for item in archive:
                if len(found) >= MOST:
                    raise Broken("too many files came back")
                item.name.encode("utf-8")  # Every name can be kept as text.
                if item.isreg() and not item.issparse():  # A sparse file could claim to be larger than what was sent.
                    found[item.name.removeprefix("./")] = archive.extractfile(item).read()
    except (tarfile.TarError, EOFError, OSError, ValueError, OverflowError, RecursionError) as error:
        raise error if isinstance(error, Broken) else Broken("what came back is no archive") from None
    return found
