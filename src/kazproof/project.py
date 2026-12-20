"""Validate local workspace declarations without acquiring sources."""
from dataclasses import asdict, dataclass
from datetime import datetime
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
import re
import stat
import tomllib


@dataclass(frozen=True)
class Access:
    network: bool = False
    execute_examples: bool = False
    remote_models: bool = False


@dataclass(frozen=True)
class Source:
    id: str
    kind: str
    root: Path
    role: str


@dataclass(frozen=True)
class Rule:
    id: str
    question: str
    within: str
    authority: tuple[str, ...]
    targets: tuple[str, ...]
    require_approval: bool


@dataclass(frozen=True)
class Project:
    schema: int
    project: str
    languages: tuple[str, ...]
    as_of: datetime
    sources: tuple[Source, ...]
    rules: tuple[Rule, ...]
    access: Access
    state: Path
    reports: Path


QUESTIONS = {"behavior", "obligation", "publication", "measurement", "translation"}
LIMIT = 256 * 1024


def _table(value, location, required, optional=()):
    if not isinstance(value, dict):
        raise ValueError(f"{location} expected table")
    for key in value:
        if key not in required and key not in optional:
            raise ValueError(f"unknown key {location}.{ascii(key)[1:-1]}")
    for key in required:
        if key not in value:
            raise ValueError(f"missing {location}.{key}")
    return value


def _name(value, location):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", value):
        raise ValueError(f"{location} expected identifier")
    return value


def _names(values, location, allowed=None):
    if not isinstance(values, list) or not values:
        raise ValueError(f"{location} expected nonempty list")
    names = tuple(_name(v, location) for v in values)
    if len(set(map(str.casefold, names))) != len(names):
        raise ValueError(f"{location} duplicate name")
    if allowed is not None and not set(names) <= allowed:
        raise ValueError(f"{location} unknown source")
    return names


def _records(data, section, fields):
    rows = data[section]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 256:
        raise ValueError(f"{section} expected 1 to 256 tables")
    seen = set()
    for index, row in enumerate(rows):
        loc = f"{section}[{index}]"
        _table(row, loc, fields)
        key = _name(row["id"], loc + ".id").casefold()
        if key in seen:
            raise ValueError(f"{loc}.id duplicate identifier")
        seen.add(key)
        yield loc, row


def _root(base, value, location):
    if not isinstance(value, str) or not value.isprintable():
        raise ValueError(f"{location} expected local path")
    parts = value.split("/")
    if len(parts) > 64:
        raise ValueError(f"{location} too deep")
    for part in parts:
        if (not part or part.endswith((" ", ".")) or re.search(r'[\\:*?"<>|]', part)
                or re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)",
                                part.split(".")[0].rstrip())):
            raise ValueError(f"{location} invalid relative directory")
    return base.joinpath(*parts)


def _directories(base, roots):
    seen = []
    for loc, path in roots:
        parts = tuple(p.casefold() for p in path.parts)
        for other, prior in seen:
            length = min(len(parts), len(prior))
            if parts[:length] == prior[:length]:
                raise ValueError(f"{loc} overlaps {other}")
        seen.append((loc, parts))

    # Check each ancestor before descending, including Windows junctions.
    for loc, path in roots:
        current = base if path.is_relative_to(base) else Path(path.anchor)
        for part in path.relative_to(current).parts:
            current /= part
            try:
                info = current.lstat()
            except FileNotFoundError:
                break
            except OSError:
                raise ValueError(f"{loc} cannot inspect directory") from None
            if (not stat.S_ISDIR(info.st_mode)
                    or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise ValueError(f"{loc} expected directory without links")


def _validate(data, base, state_dir):
    _table(data, "project", ("schema", "project", "languages", "as_of", "sources", "rules"),
           ("access", "state", "reports"))
    if type(data["schema"]) is not int or data["schema"] != 1:
        raise ValueError("unsupported schema, expected 1")
    name = _name(data["project"], "project")
    languages = _names(data["languages"], "languages")
    if any(not re.fullmatch(r"[a-zA-Z]{2,8}(-[a-zA-Z0-9]{1,8})*", lang) for lang in languages):
        raise ValueError("languages expected language tags")
    instant = data["as_of"]
    if not isinstance(instant, str) or not re.fullmatch(r"[0-9]{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", instant):
        raise ValueError("as_of expected UTC timestamp ending in Z")
    try:
        as_of = datetime.fromisoformat(instant)
    except ValueError:
        raise ValueError("as_of invalid UTC date or time") from None
    access = _table(data.get("access", {}), "access", (), asdict(Access()))
    for key, value in access.items():
        if value is not False:
            raise ValueError(f"access.{key} only false is permitted")

    state = _root(base, data.get("state", ".kazproof"), "state")
    if state_dir is not None:
        if not state_dir.is_absolute() or ".." in state_dir.parts or state_dir.drive.startswith("\\"):
            raise ValueError("state override requires an absolute local directory")
        state = state_dir
    reports = _root(base, data.get("reports", "reports"), "reports")
    roots = [("state", state), ("reports", reports)]
    sources = []
    for loc, row in _records(data, "sources", ("id", "kind", "root", "role")):
        if row["kind"] not in ("files", "html"):
            raise ValueError(f"{loc}.kind expected files or html")
        if _name(row["role"], loc + ".role") not in QUESTIONS:
            raise ValueError(f"{loc}.role unsupported role")
        root = _root(base, row["root"], loc + ".root")
        roots.append((loc + ".root", root))
        sources.append(Source(row["id"], row["kind"], root, row["role"]))

    ids = {source.id for source in sources}
    rules = []
    graphs = {}
    edges = 0
    fields = ("id", "question", "within", "authority", "targets", "require_approval")
    for loc, row in _records(data, "rules", fields):
        question = _name(row["question"], loc + ".question")
        if question not in QUESTIONS:
            raise ValueError(f"{loc}.question unsupported question")
        scope = _name(row["within"], loc + ".within")
        authority = _names(row["authority"], loc + ".authority", ids)
        targets = _names(row["targets"], loc + ".targets", ids)
        if type(row["require_approval"]) is not bool:
            raise ValueError(f"{loc}.require_approval expected boolean")
        edges += len(targets) * len(authority)
        if edges > 65536:
            raise ValueError("rules exceed 65536 precedence edges")
        graph = graphs.setdefault((question, scope), TopologicalSorter())
        for target in targets:
            graph.add(target, *authority)
        rules.append(Rule(row["id"], question, scope, authority, targets, row["require_approval"]))
    try:
        for graph in graphs.values():
            graph.prepare()
    except CycleError:
        raise ValueError("rules precedence cycle within question and scope") from None
    _directories(base, roots)
    return Project(1, name, languages, as_of, tuple(sources), tuple(rules), Access(), state, reports)


def load_project(config: Path, *, state_dir: Path | None = None) -> Project:
    if config.drive.startswith("\\"):
        raise ValueError("expected local project file")
    try:
        path = config.resolve(strict=True)
        if not path.is_file():
            raise ValueError("expected a project file")
        with path.open("rb") as stream:
            raw = stream.read(LIMIT + 1)
    except (OSError, RuntimeError):
        raise ValueError("cannot read project file") from None
    if len(raw) > LIMIT:
        raise ValueError("project exceeds 256 KiB")
    try:
        data = tomllib.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise ValueError("invalid UTF-8 TOML project") from None
    return _validate(data, path.parent, state_dir)


def doctor(config: Path, *, state_dir: Path | None = None) -> dict:
    project = load_project(config, state_dir=state_dir)
    return {
        "schema": project.schema, "project": project.project,
        "languages": project.languages, "as_of": project.as_of.isoformat(),
        "sources": [{"id": s.id, "kind": s.kind, "role": s.role} for s in project.sources],
        "rules": [asdict(rule) for rule in project.rules],
        "access": asdict(project.access), "acquired": False,
    }
