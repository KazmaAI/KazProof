"""Hand-written claims in TOML. The result uses the same records as an imported audit."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
import tomllib
from typing import Any, get_args

from ..domain import records as r
from ..domain.errors import InvalidInput
from ..domain.scope import Scope
from ..extract.quantities import unit_name
from ..project import Project, _name, _table

LIMIT = 16 * 1024 * 1024
SELECTOR = ("form", "key", "lines", "quote", "context", "scope", "dependency", "effective_from", "effective_to", "limit", "at")
CLAIM = ("subject", "operator", "value", "unit", "modality", "polarity", "quantifier", "conditions", "exceptions", "scope",
         "effective_from", "effective_to", "context", "question", "questions", "evidence", "context_evidence", "occurrences",
         "disposition", "severity", "impact")
PLACE = ("id", "path", "quote", "line", "page", "heading", "language", "edition", "state", "translation_of", "copy_of")


@dataclass
class Place:
    """Where an author says a statement appears. Capture data decides whether that is true."""

    record: r.Occurrence
    quote: str
    line: int | None
    page: int | None
    heading: tuple[str, ...]


@dataclass
class Authored:
    name: str
    claims: list[r.Claim] = field(default_factory=list)
    places: list[Place] = field(default_factory=list)
    selectors: list[r.Selector] = field(default_factory=list)
    bindings: list[r.Binding] = field(default_factory=list)


def _rows(data: Mapping[str, Any], section: str) -> Iterator[tuple[str, dict[str, Any]]]:
    rows = data.get(section, [])
    if not isinstance(rows, list):
        raise InvalidInput(f"{section} expected tables")
    seen = set()
    for index, row in enumerate(rows):
        where = f"{section}[{index}]"
        if not isinstance(row, dict) or "id" not in row:
            raise InvalidInput(f"missing {where}.id")
        name = _name(row["id"], f"{where}.id")
        if name.casefold() in seen:
            raise InvalidInput(f"{where}.id duplicate identifier {name}")
        seen.add(name.casefold())
        yield where, row


def _located(where: str, build: Callable[[], Any]) -> Any:
    try:
        return build()
    except InvalidInput as error:
        raise InvalidInput(f"{where} {error}") from None


def _list(value: Any, where: str) -> tuple[Any, ...]:
    if isinstance(value, str):
        return (value,)
    if not isinstance(value, list):
        raise InvalidInput(f"{where} expected text or a list")
    return tuple(value)


def parse(raw: bytes, project: Project, name: str) -> Authored:
    if len(raw) > LIMIT:
        raise InvalidInput("the claims file exceeds 16 MiB")
    try:
        data = tomllib.loads(raw.decode("utf-8-sig"), parse_float=Decimal)
    except (ValueError, RecursionError) as error:
        raise InvalidInput(f"the claims file is not valid UTF-8 TOML: {error}") from None
    _table(data, "claims file", ("schema",), ("project", "selectors", "claims"))
    if type(data["schema"]) is not int or data["schema"] != 1:
        raise InvalidInput("the claims file uses an unsupported schema, expected 1")
    if data.get("project", project.project) != project.project:
        raise InvalidInput(f"the claims file belongs to project {data['project']}, the configuration names {project.project}")
    sources = {s.id: s for s in project.sources}
    common = dict(rev=1, project=project.project)
    result = Authored(name)
    origin = lambda ident: r.Origin(namespace=f"authored:{name}", id=ident)  # noqa: E731

    def source(value: Any, where: str) -> str:
        if value not in sources:
            raise InvalidInput(f"{where} names the unknown source {value}, configured sources are {', '.join(sources)}")
        return r.named_id("source", value)

    selectors = {}
    for where, row in _rows(data, "selectors"):
        _table(row, where, ("id", "source", "path"), SELECTOR)
        form = row.get("form") or ("key" if "key" in row else "lines" if "lines" in row else "quote" if "quote" in row else "file")
        if form == "statement":
            raise InvalidInput(f"{where}: a statement is linked with kazproof compare and review accept, not in a claims file")
        lines = row.get("lines", [])
        if type(lines) is int:
            lines = [lines, lines]
        record = _located(where, lambda: r.Selector(
            id=r.named_id("selector", row["id"]), source=source(row["source"], f"{where}.source"), form=form, path=row["path"],
            key=row.get("key"), lines=_list(lines, f"{where}.lines"), quote=row.get("quote"),
            context=_list(row.get("context", []), f"{where}.context"), scope=Scope.written(row), dependency=row.get("dependency", "value"), limit=row.get("limit"), at=row.get("at"),
            origin=origin(row["id"]), **common))
        selectors[row["id"]] = record
        result.selectors.append(record)

    occurrences: dict[str, str] = {}
    pending: list[tuple[str, dict[str, Any], r.Claim, str]] = []
    for where, row in _rows(data, "claims"):
        _table(row, where, ("id", "text"), ("language", *CLAIM))
        if ("subject" in row) != ("operator" in row):
            raise InvalidInput(f"{where} needs subject and operator together")
        language = row.get("language", project.languages[0])
        if language not in project.languages:
            raise InvalidInput(f"{where}.language {language} is not a project language")
        predicate = None
        if "subject" in row:
            unit = row.get("unit")
            unit = (unit_name(unit, language) if isinstance(unit, str) else None) or unit  # `days` and `day` are one unit
            predicate = _located(where, lambda: r.Predicate(subject=row["subject"], operator=row["operator"],
                                                             value=row.get("value"), unit=unit))
        keep = {k: row[k] for k in ("modality", "polarity", "quantifier", "disposition") if k in row}
        extra = {k: row[k] for k in ("severity", "impact") if k in row}
        if extra.get("severity", "Low") not in get_args(r.Severity) or not isinstance(extra.get("impact", ""), str):
            raise InvalidInput(f"{where}.severity expected {', '.join(get_args(r.Severity))} and impact expected text")
        lists = {k: _list(row[k], f"{where}.{k}") for k in ("conditions", "exceptions", "context") if k in row}
        claim = _located(where, lambda: r.Claim(id=r.named_id("claim", row["id"]), text=row["text"], language=language,
                                                 predicate=predicate, scope=Scope.written(row), origin=origin(row["id"]), extra=extra or None,
                                                 **keep, **lists, **common))
        result.claims.append(claim)
        questions = _list(row.get("questions", row.get("question", "behavior")), f"{where}.question")
        for question in questions:
            if question not in get_args(r.Question):
                raise InvalidInput(f"{where}.question expected one of {', '.join(get_args(r.Question))}")
            for key, role in (("evidence", "decisive"), ("context_evidence", "context")):
                for name_ in _list(row.get(key, []), f"{where}.{key}"):
                    if not isinstance(name_, str) or name_ not in selectors:
                        raise InvalidInput(f"{where}.{key} names the unknown selector {name_}")
                    target = selectors[name_].id
                    result.bindings.append(r.Binding(id=r.make_id("binding", claim.id, target, question), claim=claim.id,
                                                     selector=target, question=question, role=role, **common))
        for index, place in enumerate(row.get("occurrences", [])):
            spot = f"{where}.occurrences[{index}]"
            _table(place, spot, ("source",), PLACE)
            if "path" not in place:
                raise InvalidInput(f"missing {spot}.path")
            ident = _name(place.get("id", f"{row['id']}.{index + 1}"), f"{spot}.id")
            if ident in occurrences:
                raise InvalidInput(f"{spot}.id duplicate identifier {ident}")
            occurrences[ident] = r.named_id("occurrence", ident)
            pending.append((spot, {**place, "id": ident}, claim, language))
    for spot, place, claim, language in pending:
        links = {}
        for key in ("translation_of", "copy_of"):
            if key in place:
                if place[key] not in occurrences or place[key] == place["id"]:
                    raise InvalidInput(f"{spot}.{key} names the unknown occurrence {place[key]}")
                links[key] = occurrences[place[key]]
        heading = _list(place.get("heading", []), f"{spot}.heading")
        line = place.get("line")
        record = _located(spot, lambda: r.Occurrence(
            id=occurrences[place["id"]], claim=claim.ref, source=source(place["source"], f"{spot}.source"), path=place["path"],
            locator=r.Locator(start_line=line, end_line=line, heading=heading, page=place.get("page")), language=place.get("language", language),
            edition=place.get("edition"), state=place.get("state", "current"), method="authored", origin=origin(place["id"]),
            **links, **common))
        result.places.append(Place(record, place.get("quote", claim.text), line, record.locator.page, heading))
    return result
