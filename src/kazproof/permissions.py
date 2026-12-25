"""What the operator allows a run to do. The file lies outside of everything that the project can change."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
import os
from pathlib import Path
import re
import tomllib
from urllib.parse import urlsplit

from .domain.errors import InvalidInput, NotPermitted
from .domain.wire import digest_bytes
from .sources import local

LIMIT = 256 * 1024
# What a report for others can hold besides the statements of the listed sources and what is wrong with them.
DETAILS = ("conclusions", "explanations", "evidence", "remarks", "people", "owners", "scopes", "revisions", "ids", "open", "settled")
MODELS = ("stub", "command", "chat", "messages", "program")  # how a model is asked: not at all, through a program of the operator, with one of two web interfaces, or through a known program for AI
PROGRAMS = ("claude", "grok")  # of the last kind. `assist.known` says how each one is asked
PURPOSES = ("classify", "judge", "trial")  # sentences that the rules left open, statements with evidence, the cases of a trial
EFFORTS = ("low", "medium", "high", "xhigh", "max")
ISOLATIONS = ("docker", "bwrap")  # a container, or a sandbox of Linux
CAPS = ("max_completion_tokens", "max_tokens")  # what a chat service calls the longest answer


@dataclass(frozen=True)
class Network:
    """One source may ask these places until then."""

    source: str
    origins: tuple[str, ...]
    until: datetime
    private: bool = False  # addresses that only this computer or its network can reach
    ignore_robots: bool = False


@dataclass(frozen=True)
class Folder:
    """This source lies in this folder of the computer. Nothing is ever written there."""

    source: str
    path: Path
    until: datetime | None = None


@dataclass(frozen=True)
class Sharing:
    """One audience may see statements of these sources until then, and of the details only those in `show`."""

    audience: str
    title: str  # instead of the name of the project
    sources: tuple[str, ...]
    until: datetime
    show: tuple[str, ...] = ()


@dataclass(frozen=True)
class Assistance:
    """One model may see text of these sources until then, within limits that count everything that was ever asked under this name."""

    name: str
    kind: str
    model: str
    sources: tuple[str, ...]
    purposes: tuple[str, ...]
    until: datetime
    calls: int
    input_tokens: int
    output_tokens: int
    cost: Decimal = Decimal(0)
    currency: str = ""
    price_input: Decimal = Decimal(0)  # for a million tokens
    price_output: Decimal = Decimal(0)
    retention: str = ""  # what the provider does with the text, as the operator found out
    simulated: bool = False  # answers that no model gave
    address: str = ""
    command: tuple[str, ...] = ()
    key: str = ""  # the name of an environment variable, never the key
    private: bool = False
    words: tuple[str, ...] = ()  # that nobody outside may read
    seconds: int = 120  # for one answer
    answer: int = 4096  # tokens of one answer
    effort: str = ""
    cap: str = CAPS[0]
    program: str = ""  # one of PROGRAMS. `command` then holds where it lies


@dataclass(frozen=True)
class Execution:
    """These examples may be executed in an isolated place until then, with files of these sources and within limits."""

    name: str
    isolation: str
    program: str  # that isolates
    examples: tuple[str, ...]
    sources: tuple[str, ...]
    until: datetime
    image: str = ""
    reviewed: tuple[str, ...] = ()  # digests that somebody looked at. If there are any, nothing else is executed
    seconds: int = 60  # for one run
    memory: int = 512  # MiB
    processes: int = 64
    disk: int = 64  # MiB in each of the two folders that can be written
    output: int = 256  # KiB that can come back


@dataclass(frozen=True)
class Recognition:
    """This program may recognize the text in pictures of these sources until then. It gets a picture as its input and answers with hOCR."""

    name: str
    command: tuple[str, ...]
    sources: tuple[str, ...]
    until: datetime
    seconds: int = 60  # for one picture
    pictures: int = 100  # in one run


@dataclass(frozen=True)
class Connection:
    """This program may hand over the documents of these parts of another system until then. It gets a request as its input and answers with a page."""

    name: str
    command: tuple[str, ...]
    source: str
    scopes: tuple[str, ...]
    until: datetime
    keys: tuple[str, ...] = ()  # names of environment variables that the program gets, never the keys
    seconds: int = 60  # for one request
    requests: int = 1000  # in one capture
    minutes: int = 30  # for one capture
    rate: int = 0  # requests in a minute, 0 for as many as there can be


@dataclass(frozen=True)
class Permissions:
    project: str
    digest: str
    network: tuple[Network, ...] = ()
    sharing: tuple[Sharing, ...] = ()
    assistance: tuple[Assistance, ...] = ()
    execution: tuple[Execution, ...] = ()
    recognition: tuple[Recognition, ...] = ()
    connections: tuple[Connection, ...] = ()
    folders: tuple[Folder, ...] = ()

    def to_open(self, source: str, now: datetime) -> Path:
        rule = next((x for x in self.folders if x.source == source), None)
        if rule is None:
            raise NotPermitted(f"the permission file names no folder for {source}")
        if rule.until is not None and now >= rule.until:
            raise NotPermitted(f"the permission for the folder of {source} ended on {ending(rule.until)}")
        return rule.path

    def to_connect(self, source: str, scopes: Iterable[str], now: datetime) -> Connection:
        rule = next((x for x in self.connections if x.source == source), None)
        if rule is None:
            raise NotPermitted(f"the permission file allows no program to read {source}")
        if more := [x for x in scopes if x not in rule.scopes]:
            raise NotPermitted(f"the permission file does not allow {rule.name} to read {', '.join(more)} for {source}")
        if now >= rule.until:
            raise NotPermitted(f"the permission of {rule.name} ended on {ending(rule.until)}")
        return rule

    def to_recognize(self, source: str, now: datetime) -> Recognition:
        rule = next((x for x in self.recognition if source in x.sources), None)
        if rule is None:
            raise NotPermitted(f"the permission file allows no program to recognize text in pictures of {source}")
        if now >= rule.until:
            raise NotPermitted(f"the permission of {rule.name} ended on {ending(rule.until)}")
        return rule

    def to_execute(self, name: str | None, now: datetime) -> Execution:
        """The named place for examples, or the only one."""
        known = [e for e in self.execution if name in (None, e.name)]
        if not known:
            raise NotPermitted(f"the permission file allows no execution{f' in {name}' if name else ''}")
        if len(known) > 1:
            raise InvalidInput(f"the permission file allows several places for examples, name one of {', '.join(e.name for e in known)}")
        if now >= known[0].until:
            raise NotPermitted(f"the permission to execute in {known[0].name} ended on {ending(known[0].until)}")
        return known[0]

    def to_assist(self, name: str | None, purpose: str | None, now: datetime) -> Assistance:
        """The named model, or the only one for this purpose. Without a purpose no text of the project may follow."""
        known = [a for a in self.assistance if name in (None, a.name)]
        if not known:
            raise NotPermitted(f"the permission file allows no model{f' {name}' if name else ''}")
        if not (fitting := [a for a in known if purpose is None or purpose in a.purposes]):
            raise NotPermitted(f"the permission file does not allow {' or '.join(a.name for a in known)} for {purpose}")
        if len(fitting) > 1:
            raise InvalidInput(f"the permission file allows several models{f' for {purpose}' if purpose else ''}, name one of {', '.join(a.name for a in fitting)}")
        if now >= fitting[0].until:
            raise NotPermitted(f"the permission of {fitting[0].name} ended on {ending(fitting[0].until)}")
        return fitting[0]

    def to_share(self, audience: str, now: datetime) -> Sharing:
        rule = next((x for x in self.sharing if x.audience == audience), None)
        if rule is None:
            raise NotPermitted(f"the permission file allows no report for {audience}")
        if now >= rule.until:
            raise NotPermitted(f"the permission to share a report with {audience} ended on {ending(rule.until)}")
        return rule

    def to_reach(self, source: str, origin: str, now: datetime) -> Network:
        """The rule that lets a source ask an origin, or why there is none."""
        mine = [n for n in self.network if n.source == source]
        if not mine:
            raise NotPermitted(f"the permission file does not name the source {source}")
        if not (fitting := [n for n in mine if origin in n.origins]):
            raise NotPermitted(f"the permission file does not allow {origin} for {source}")
        if not (valid := [n for n in fitting if now < n.until]):
            raise NotPermitted(f"the permission of {source} for {origin} ended on {ending(max(n.until for n in fitting))}")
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


def ending(until: datetime) -> str:
    """The last day of a permission, or the exact time if it ends within a day."""
    last = until.astimezone(timezone.utc)
    return f"{last - timedelta(days=1):%Y-%m-%d}" if last.time() == time(0) else f"{last:%Y-%m-%dT%H:%M:%SZ}"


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


def _folders(rows: object) -> Iterable[Folder]:
    if not isinstance(rows, list) or len(rows) > 256:
        raise InvalidInput("permissions: folder expected at most 256 tables")
    seen: set[str] = set()
    for index, row in enumerate(rows):
        where = f"folder[{index}]"
        _table(row, where, ("source", "path"), ("until",))
        source, given = _text(row, "source", where), _text(row, "path", where)
        path = Path(given)
        if source in seen:
            raise InvalidInput(f"permissions: {where}.source repeats {ascii(source)[1:-1]}")
        if not path.is_absolute() or path.drive.startswith("\\") or ".." in path.parts:
            raise InvalidInput(f"permissions: {where}.path expected the whole path of a folder on a drive of this computer, such as {'C:/work/docs' if os.name == 'nt' else '/home/kim/docs'}")
        seen.add(source)
        yield Folder(source, path, _until(row["until"], where) if "until" in row else None)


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


def _count(row: dict, key: str, where: str, low: int, high: int, usual: int | None = None) -> int:
    value = row.get(key, usual)
    if type(value) is not int or not low <= value <= high:
        raise InvalidInput(f"permissions: {where}.{key} expected a whole number from {low} to {high}")
    return value


def _money(value: object, where: str) -> Decimal:
    """An exact amount. TOML numbers with a point are not exact."""
    text = str(value) if type(value) is int else value
    if not isinstance(text, str) or not re.fullmatch(r"\d{1,9}(\.\d{1,6})?", text, re.ASCII):
        raise InvalidInput(f"permissions: {where} expected an amount in quotes such as \"12.50\"")
    return Decimal(text)


def _text(row: dict, key: str, where: str, pattern: str = r"[^\x00-\x1f]{1,500}") -> str:
    value = row.get(key)
    if not isinstance(value, str) or not value.strip() or not re.fullmatch(pattern, value):
        raise InvalidInput(f"permissions: {where}.{key} expected a short text")
    return value


ASKED = ("name", "kind", "sources", "purposes", "until", "calls", "input_tokens", "output_tokens")
PAID = ("model", "retention", "cost", "currency", "price_input", "price_output")  # what has to be known before anything is sent
MORE = ("words", "seconds", "answer")
FREE = ("model", "retention")  # the same for a program that works with the plan of this person, where a request has no price
OWN = {"stub": ((), ()), "command": (("command",), ("key", "simulated")), "chat": (("address",), ("key", "private", "simulated", "effort", "cap")), "messages": (("address",), ("key", "private", "simulated", "effort")), "program": (("program", "path"), ("effort",))}


def _assistance(rows: object) -> Iterable[Assistance]:
    if not isinstance(rows, list) or len(rows) > 64:
        raise InvalidInput("permissions: assistance expected at most 64 tables")
    seen: set[str] = set()
    for index, row in enumerate(rows):
        where = f"assistance[{index}]"
        kind = row.get("kind") if isinstance(row, dict) else None
        if kind not in MODELS:
            raise InvalidInput(f"permissions: {where}.kind expected one of {', '.join(MODELS)}")
        needed, allowed = OWN[kind]
        _table(row, where, (*ASKED, *({"stub": (), "program": FREE}.get(kind, PAID)), *needed), (*MORE, *allowed))
        name = _text(row, "name", where, r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
        if name in seen:
            raise InvalidInput(f"permissions: {where} repeats the name {name}")
        seen.add(name)
        purposes = _names(row["purposes"], f"{where}.purposes")
        if unknown := next((x for x in purposes if x not in PURPOSES), None):
            raise InvalidInput(f"permissions: {where}.purposes has no {ascii(unknown)[1:-1]}, only {', '.join(PURPOSES)}")
        for key in ("private", "simulated"):
            if type(row.get(key, False)) is not bool:
                raise InvalidInput(f"permissions: {where}.{key} expected boolean")
        for key, known in (("effort", EFFORTS), ("cap", CAPS)):
            if key in row and row[key] not in known:
                raise InvalidInput(f"permissions: {where}.{key} expected one of {', '.join(known)}")
        address, private = "", row.get("private", False)
        if "address" in row:
            address = _text(row, "address", where)
            try:
                origin = origin_of(address)
            except InvalidInput as error:
                raise InvalidInput(f"permissions: {where}.address {error}") from None
            if "?" in address or "#" in address or urlsplit(address).path in ("", "/"):
                raise InvalidInput(f"permissions: {where}.address expected the whole address that is asked, without a query")
            if origin.startswith("http:") and not private:
                raise InvalidInput(f"permissions: {where}.address needs https, except for a model on this computer or its network, which private = true allows")
        command = _command(row["command"], where) if "command" in row else ()
        if kind == "program":
            if row["program"] not in PROGRAMS:
                raise InvalidInput(f"permissions: {where}.program expected one of {', '.join(PROGRAMS)}")
            _text(row, "model", where, r"[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]{0,199}")  # It stands among the options of the program.
            command = (_whole(row["path"], f"{where}.path"),)
        prices = {k: _money(row[k], f"{where}.{k}") for k in ("cost", "price_input", "price_output") if k in row}
        yield Assistance(name, kind, _text(row, "model", where) if "model" in row else kind, _names(row["sources"], f"{where}.sources") if row["sources"] != [] or purposes != ("trial",) else (), purposes, _until(row["until"], where),
                         _count(row, "calls", where, 1, 1_000_000), _count(row, "input_tokens", where, 1, 10**12), _count(row, "output_tokens", where, 1, 10**12), **prices,
                         currency=_text(row, "currency", where, r"[A-Z]{3}") if "currency" in row else "", retention=_text(row, "retention", where) if "retention" in row else "Nothing leaves this computer.",
                         simulated=row.get("simulated", False) or kind == "stub", address=address, command=command, key=_text(row, "key", where, r"[A-Za-z_][A-Za-z0-9_]{0,99}") if "key" in row else "", private=private,
                         words=_names(row["words"], f"{where}.words") if row.get("words", []) != [] else (), seconds=_count(row, "seconds", where, 1, 540, 120), answer=_count(row, "answer", where, 64, 64_000, 4096),
                         effort=row.get("effort", ""), cap=row.get("cap", CAPS[0]), program=row.get("program", ""))


def _command(given: object, where: str) -> tuple[str, ...]:
    if not isinstance(given, list) or not 1 <= len(given) <= 64 or not all(isinstance(x, str) and x and "\0" not in x for x in given) or not Path(given[0]).is_absolute():
        raise InvalidInput(f"permissions: {where}.command expected a list that starts with the whole path of a program")
    return tuple(given)


def _recognition(rows: object) -> Iterable[Recognition]:
    if not isinstance(rows, list) or len(rows) > 64:
        raise InvalidInput("permissions: recognition expected at most 64 tables")
    names: set[str] = set()
    served: set[str] = set()
    for index, row in enumerate(rows):
        where = f"recognition[{index}]"
        _table(row, where, ("name", "command", "sources", "until"), ("seconds", "pictures"))
        name, sources = _text(row, "name", where, r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}"), _names(row["sources"], f"{where}.sources")
        if name in names:
            raise InvalidInput(f"permissions: {where} repeats the name {name}")
        if twice := served.intersection(sources):
            raise InvalidInput(f"permissions: {where}.sources repeats {ascii(min(twice))[1:-1]}, and one program has to be responsible for a source")
        names.add(name)
        served.update(sources)
        yield Recognition(name, _command(row["command"], where), sources, _until(row["until"], where), _count(row, "seconds", where, 1, 540, 60), _count(row, "pictures", where, 1, 100_000, 100))


def _connections(rows: object) -> Iterable[Connection]:
    if not isinstance(rows, list) or len(rows) > 64:
        raise InvalidInput("permissions: connection expected at most 64 tables")
    names: set[str] = set()
    served: set[str] = set()
    for index, row in enumerate(rows):
        where = f"connection[{index}]"
        _table(row, where, ("name", "command", "source", "scopes", "until"), ("keys", "seconds", "requests", "minutes", "rate"))
        name, source = _text(row, "name", where, r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}"), _text(row, "source", where)
        if name in names:
            raise InvalidInput(f"permissions: {where} repeats the name {name}")
        if source in served:
            raise InvalidInput(f"permissions: {where}.source repeats {ascii(source)[1:-1]}, and one program has to be responsible for a source")
        names.add(name)
        served.add(source)
        keys = _names(row["keys"], f"{where}.keys") if row.get("keys", []) != [] else ()
        if any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,99}", x) for x in keys):
            raise InvalidInput(f"permissions: {where}.keys expected names of environment variables, never a key itself")
        yield Connection(name, _command(row["command"], where), source, _names(row["scopes"], f"{where}.scopes"), _until(row["until"], where), keys, _count(row, "seconds", where, 1, 540, 60),
                         _count(row, "requests", where, 1, 1_000_000, 1000), _count(row, "minutes", where, 1, 1440, 30), _count(row, "rate", where, 0, 6000, 0))


def _whole(value: object, where: str) -> str:
    if not isinstance(value, str) or "\0" in value or not Path(value).is_absolute():
        raise InvalidInput(f"permissions: {where} expected the whole path of a program")
    return value


def _execution(rows: object) -> Iterable[Execution]:
    if not isinstance(rows, list) or len(rows) > 64:
        raise InvalidInput("permissions: execution expected at most 64 tables")
    seen: set[str] = set()
    for index, row in enumerate(rows):
        where = f"execution[{index}]"
        kind = row.get("isolation") if isinstance(row, dict) else None
        if kind not in ISOLATIONS:
            raise InvalidInput(f"permissions: {where}.isolation expected one of {', '.join(ISOLATIONS)}")
        _table(row, where, ("name", "isolation", "program", "examples", "sources", "until", *(("image",) if kind == "docker" else ())), ("reviewed", "seconds", "memory", "processes", "disk", "output"))
        name = _text(row, "name", where, r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
        if name in seen:
            raise InvalidInput(f"permissions: {where} repeats the name {name}")
        seen.add(name)
        reviewed = _names(row["reviewed"], f"{where}.reviewed") if "reviewed" in row else ()
        if any(not re.fullmatch(r"[0-9a-f]{64}", x) for x in reviewed):
            raise InvalidInput(f"permissions: {where}.reviewed expected digests as kazproof example show tells them")
        rule = Execution(name, kind, _whole(row["program"], f"{where}.program"), _names(row["examples"], f"{where}.examples"), _names(row["sources"], f"{where}.sources"), _until(row["until"], where),
                         image=_text(row, "image", where, r"[A-Za-z0-9][A-Za-z0-9_./:@-]{0,254}") if kind == "docker" else "", reviewed=reviewed, seconds=_count(row, "seconds", where, 1, 480, 60),
                         memory=_count(row, "memory", where, 16, 65_536, 512), processes=_count(row, "processes", where, 4, 4096, 64), disk=_count(row, "disk", where, 1, 4096, 64), output=_count(row, "output", where, 1, 16_384, 256))
        if rule.disk > rule.memory:
            raise InvalidInput(f"permissions: {where}.disk cannot exceed memory, because the files of an example lie in the memory")
        yield rule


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


def _within(given: Path, path: Path, base: Path) -> bool:
    """Whether a change to the project could change this file."""
    return any(place.is_relative_to(top) for place in (*_steps(given), path) for top in _tops(base.resolve()))


def _named(text: str, base: Path) -> bool:
    """Whether a part of a command names a file of the project, also behind an option such as --file=."""
    part = Path(text)
    if part.is_absolute() and (part.drive.startswith("\\") or _within(part, part.resolve(), base)):  # A name of a network or device leads to the same file and looks like another one.
        return True
    spelled = os.path.normcase(text).replace("\\", "/")
    return any(re.search(re.escape(os.path.normcase(top).replace("\\", "/")) + r"(?:[/\"',;]|\Z)", spelled) for top in {*_tops(base), *_tops(base.resolve())})


def _tops(base: Path) -> list[Path]:
    """The folders whose content a change to the project can bring along."""
    return [base, *(p for p in base.parents if (p / ".git").exists())]


def load_permissions(path: Path, project: str, base: Path) -> Permissions:
    """`base` is the folder of the project file."""
    if path.drive.startswith("\\"):
        raise InvalidInput("expected a permission file on a drive of this computer")
    try:
        real = local.settled(path).resolve(strict=True)
        with real.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
    except (OSError, RuntimeError):
        raise InvalidInput("cannot read the permission file") from None
    apart(path, base)
    return parse_permissions(raw, project, base)


def apart(path: Path, base: Path) -> None:
    """Refuse a place for a permission file that comes along with the project."""
    local.settled(path)
    if _within(path, path.resolve(), base):
        raise InvalidInput("the permission file must lie outside of the project folder and its Git repository, because a change to the project could change it")


def parse_permissions(raw: bytes, project: str, base: Path) -> Permissions:
    """What these bytes allow, wherever they lie."""
    if len(raw) > LIMIT:
        raise InvalidInput("the permission file exceeds 256 KiB")
    try:
        data = tomllib.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise InvalidInput("the permission file is no valid UTF-8 TOML" + (". Write / instead of \\ in paths" if b"\\" in raw else "")) from None
    _table(data, "file", ("schema", "project"), ("network", "sharing", "assistance", "execution", "recognition", "connection", "folder"))
    if type(data["schema"]) is not int or data["schema"] != 1:
        raise InvalidInput("permissions: unsupported schema, expected 1")
    if data["project"] != project:
        raise NotPermitted(f"the permission file belongs to another project, this one is {project}")
    models = tuple(_assistance(data.get("assistance", [])))
    readers = tuple(_recognition(data.get("recognition", [])))
    connections = tuple(_connections(data.get("connection", [])))
    for part, what in ((x, what) for what, rules in (("asks a model", models), ("recognizes text", readers), ("reads another system", connections)) for m in rules for x in m.command):
        if _named(part, base):
            raise InvalidInput(f"a program that {what} must lie on a drive of this computer, outside of the project folder and its Git repository, because a change to the project could change it")
    places = tuple(_execution(data.get("execution", [])))
    if any(_named(x.program, base) for x in places):
        raise InvalidInput("the program that isolates must lie on a drive of this computer, outside of the project folder and its Git repository, because a change to the project could change it")
    return Permissions(project, digest_bytes(raw), tuple(_network(data.get("network", []))), tuple(_sharing(data.get("sharing", []))), models, places, readers, connections, tuple(_folders(data.get("folder", []))))
