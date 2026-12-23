"""Web addresses below a published folder, and the paths that they have in a capture."""
from __future__ import annotations

import re
from urllib.parse import SplitResult, quote, unquote, unquote_to_bytes, urljoin, urlsplit

INDEX = "index.html"
SAFE = "/!$&'()*+,;=:@~"  # what a path can hold as it is


def split(address: str, page: str = "") -> SplitResult | None:
    """The parts of an address that stands on a page, or nothing if it is damaged."""
    try:
        parts = urlsplit(urljoin(page, address.strip()))
        parts.port  # noqa: B018  It is only read here, and can raise.
    except ValueError:
        return None
    return parts


def spelled(path: str) -> str:
    """One spelling for each address. An encoded slash stays encoded, since it separates nothing."""
    return "".join("%2F" if n % 2 else quote(unquote_to_bytes(x), safe=SAFE + "?") for n, x in enumerate(re.split("(%2[fF])", path)))


def based(own: str, page: str) -> str:
    """The address from which the links of a page lead on. `own` is the base that it names itself, which only counts if it is a web address."""
    parts = split(own, page) if own.strip() else None
    return parts.geturl() if parts is not None and parts.scheme in ("http", "https") and parts.hostname else page


def origin(parts: SplitResult) -> str:
    """Scheme, host and port in one spelling."""
    host = f"[{parts.hostname}]" if ":" in (parts.hostname or "") else parts.hostname or ""
    return f"{parts.scheme}://{host}" + (f":{parts.port}" if parts.port not in (None, {"http": 80, "https": 443}.get(parts.scheme)) else "")


class Place:
    """Where an address leads: a path below the address of the source, or a reason why it is none."""

    def __init__(self, base: str):
        parts = urlsplit(base)
        self.origin, self.prefix = f"{parts.scheme}://{parts.netloc}", spelled(parts.path)
        self.base = self.origin + self.prefix

    def of(self, address: str, page: str = "") -> tuple[str | None, str]:
        """The path, and what is special: `outside`, `query` or `unusable`. `page` is the address that holds the link."""
        parts = split(address, page or self.base)
        if parts is None:
            return None, "unusable"
        if parts.scheme not in ("http", "https") or origin(parts) != self.origin:
            return None, "outside"
        path = spelled(parts.path or "/")
        if not path.startswith(self.prefix):
            if path + "/" != self.prefix:
                return None, "outside"
            path = self.prefix
        found = decoded(path[len(self.prefix):])
        return (found, "query" if parts.query else "") if found is not None else (None, "unusable")

    def target(self, path: str) -> str:
        """What the site is asked for. A server shows the index of a folder at the address of the folder."""
        if path == INDEX or path.endswith("/" + INDEX):
            path = path[:-len(INDEX)]
        return self.prefix + quote(path, safe=SAFE)


def decoded(path: str) -> str | None:
    """The path of a file for the path of an address, or nothing if it could be read in two ways."""
    if len(path) > 4096:
        return None
    parts = []
    for part in path.split("/"):
        try:
            text = unquote(part, errors="strict")
        except UnicodeDecodeError:
            return None
        if "/" in text or "\\" in text or not text.isprintable() or text in (".", ".."):
            return None
        parts.append(text)
    if parts[-1] == "":
        parts[-1] = INDEX
    return "/".join(parts) if "" not in parts and not re.match(r"[A-Za-z]:", parts[0]) else None


def stem(path: str) -> str:
    """What the addresses of one page have in common."""
    return path[:-len(INDEX)].rstrip("/") if path == INDEX or path.endswith("/" + INDEX) else re.sub(r"\.html?$", "", path)


def same_page(path: str, other: str) -> bool:
    """`guide`, `guide/` and `guide.html` are three addresses of one page."""
    return stem(path) == stem(other)
