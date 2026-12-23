"""What the operator allows a run to do. The file lies outside of everything that the project can change."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import re
import tomllib
from urllib.parse import urlsplit

from .domain.errors import InvalidInput, NotPermitted
from .domain.wire import digest_bytes

LIMIT = 256 * 1024
# What a report for others can hold besides the statements of the listed sources and what is wrong with them.
DETAILS = ("conclusions", "explanations", "evidence", "remarks", "people", "owners", "scopes", "revisions", "ids", "open", "settled")


@dataclass(frozen=True)
class Network:
    """One source may ask these places until then."""

    source: str
    origins: tuple[str, ...]
    until: datetime
    private: bool = False  # addresses that only this computer or its network can reach
    ignore_robots: bool = False


@dataclass(frozen=True)
class Sharing:
    """One audience may see statements of these sources until then, and of the details only those in `show`."""

    audience: str
    title: str  # instead of the name of the project
    sources: tuple[str, ...]
    until: datetime
    show: tuple[str, ...] = ()


@dataclass(frozen=True)
class Permissions:
    project: str
    digest: str
    network: tuple[Network, ...] = ()
    sharing: tuple[Sharing, ...] = ()

    def to_share(self, audience: str, now: datetime) -> Sharing:
        rule = next((x for x in self.sharing if x.audience == audience), None)
        if rule is None:
            raise NotPermitted(f"the permission file allows no report for {audience}")
        if now >= rule.until:
            raise NotPermitted(f"the permission to share a report with {audience} ended on {rule.until:%Y-%m-%d}")
        return rule

    def to_reach(self, source: str, origin: str, now: datetime) -> Network:
        """The rule that lets a source ask an origin, or why there is none."""
        mine = [n for n in self.network if n.source == source]
        if not mine:
            raise NotPermitted(f"the permission file does not name the source {source}")
        if not (fitting := [n for n in mine if origin in n.origins]):
            raise NotPermitted(f"the permission file does not allow {origin} for {source}")
        if not (valid := [n for n in fitting if now < n.until]):
            raise NotPermitted(f"the permission of {source} for {origin} ended on {max(n.until for n in fitting):%Y-%m-%d}")
        return max(valid, key=lambda n: n.until)


def origin_of(address: str) -> str:
    """Scheme, host and port of a web address in one spelling. Anything that could hide another host is refused."""
    if not isinstance(address, str) or not address.isascii() or not address.isprintable() or re.search(r"[\s\\]", address):
        raise InvalidInput("expected an address such as https://help.example/docs/, other alphabets in the form xn-- or %D8")
    try:
        parts = urlsplit(address)
        port = parts.port
    except ValueError:
        raise InvalidInput(f"{address} is no valid address") from None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise InvalidInput(f"{address} expected http:// or https:// and a host")
    if "@" in parts.netloc:
        raise InvalidInput("an address cannot contain a user name or password")
    if not re.fullmatch(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*|\[[0-9a-f:.]+\]", host := parts.netloc.casefold().removesuffix(f":{port}" if port is not None else "")):
        raise InvalidInput(f"{address} has no valid host")
    usual = {"http": 80, "https": 443}[parts.scheme]
    return f"{parts.scheme}://{host}{f':{port}' if port not in (None, usual) else ''}"


def _table(value: object, where: str, required: Iterable[str], optional: Iterable[str] = ()) -> dict:
    if not isinstance(value, dict):
        raise InvalidInput(f"permissions: {where} expected a table")
    required, optional = tuple(required), tuple(optional)
    if unknown := next((k for k in value if k not in required and k not in optional), None):
        raise InvalidInput(f"permissions: unknown key {where}.{ascii(unknown)[1:-1]}")
    if missing := next((k for k in required if k not in value), None):
        raise InvalidInput(f"permissions: missing {where}.{missing}")
    return value


def _until(value: object, where: str) -> datetime:
    """The end of a day, or an exact time."""
    if isinstance(value, str):
        try:
            if re.fullmatch(r"\d{4}-\d\d-\d\d", value):
                return datetime.fromisoformat(value).replace(tzinfo=timezone.utc) + timedelta(days=1)
            if re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value):
                return datetime.fromisoformat(value)
        except (ValueError, OverflowError):
            pass
    raise InvalidInput(f"permissions: {where}.until expected a day such as \"2027-08-31\" or a UTC time ending in Z")


def _network(rows: object) -> Iterable[Network]:
    if not isinstance(rows, list) or len(rows) > 256:
        raise InvalidInput("permissions: network expected at most 256 tables")
    for index, row in enumerate(rows):
        where = f"network[{index}]"
        _table(row, where, ("source", "origins", "until"), ("private", "ignore_robots"))
        origins = row["origins"]
        if not isinstance(origins, list) or not 1 <= len(origins) <= 256:
            raise InvalidInput(f"permissions: {where}.origins expected a nonempty list of addresses")
        found = []
        for value in origins:
            try:
                origin = origin_of(value)
                if urlsplit(value).path not in ("", "/") or "?" in value or "#" in value:
                    raise InvalidInput(f"{value} expected a scheme and a host without a path")
            except InvalidInput as error:
                raise InvalidInput(f"permissions: {where}.origins {error}") from None
            found.append(origin)
        for key in ("private", "ignore_robots"):
            if type(row.get(key, False)) is not bool:
                raise InvalidInput(f"permissions: {where}.{key} expected boolean")
        if not isinstance(row["source"], str) or not row["source"]:
            raise InvalidInput(f"permissions: {where}.source expected the name of a source")
        yield Network(row["source"], tuple(dict.fromkeys(found)), _until(row["until"], where), row.get("private", False), row.get("ignore_robots", False))


def _names(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not 1 <= len(value) <= 256 or not all(isinstance(x, str) and x.strip() for x in value):
        raise InvalidInput(f"permissions: {where} expected a nonempty list of names")
    return tuple(dict.fromkeys(value))


def _sharing(rows: object) -> Iterable[Sharing]:
    if not isinstance(rows, list) or len(rows) > 256:
        raise InvalidInput("permissions: sharing expected at most 256 tables")
    seen: set[str] = set()
    for index, row in enumerate(rows):
        where = f"sharing[{index}]"
        _table(row, where, ("audience", "title", "sources", "until"), ("show",))
        for key in ("audience", "title"):
            if not isinstance(row[key], str) or not row[key].strip() or len(row[key]) > 200:
                raise InvalidInput(f"permissions: {where}.{key} expected a short text")
        if row["audience"] in seen:
            raise InvalidInput(f"permissions: {where} repeats the audience {ascii(row['audience'])[1:-1]}")
        seen.add(row["audience"])
        show = _names(row["show"], f"{where}.show") if row.get("show", []) != [] else ()
        if unknown := next((x for x in show if x not in DETAILS), None):
            raise InvalidInput(f"permissions: {where}.show has no detail {ascii(unknown)[1:-1]}, only {', '.join(DETAILS)}")
        yield Sharing(row["audience"], row["title"], _names(row["sources"], f"{where}.sources"), _until(row["until"], where), show)


def _steps(given: Path) -> Iterable[Path]:
    """Every place that decides which file is read: the name itself, and each link on the way."""
    for _ in range(40):
        given = Path(os.path.abspath(given))  # Without `..`, so that a file beside the project does not seem to lie in it.
        yield given
        given = given.parent.resolve() / given.name
        yield given
        if not given.is_symlink():
            return
        given = given.parent / given.readlink()


def _outside(given: Path, path: Path, base: Path) -> None:
    """A change to the project must not be able to change what it may do."""
    base = base.resolve()
    tops = [base, *(p for p in base.parents if (p / ".git").exists())]
    for place in (*_steps(given), path):
        if any(place.is_relative_to(top) for top in tops):
            raise InvalidInput("the permission file must lie outside of the project folder and its Git repository, because a change to the project could change it")


def load_permissions(path: Path, project: str, base: Path) -> Permissions:
    """`base` is the folder of the project file."""
    try:
        real = path.resolve(strict=True)
        with real.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
    except (OSError, RuntimeError):
        raise InvalidInput("cannot read the permission file") from None
    _outside(path, real, base)
    if len(raw) > LIMIT:
        raise InvalidInput("the permission file exceeds 256 KiB")
    try:
        data = tomllib.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise InvalidInput("the permission file is no valid UTF-8 TOML") from None
    _table(data, "file", ("schema", "project"), ("network", "sharing"))
    if type(data["schema"]) is not int or data["schema"] != 1:
        raise InvalidInput("permissions: unsupported schema, expected 1")
    if data["project"] != project:
        raise NotPermitted(f"the permission file belongs to another project, this one is {project}")
    return Permissions(project, digest_bytes(raw), tuple(_network(data.get("network", []))), tuple(_sharing(data.get("sharing", []))))
