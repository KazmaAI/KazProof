"""Recorded test and measurement results. A test definition never counts as a run."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from ..domain.errors import InvalidInput
from ..domain.records import Receipt
from ..domain.scope import Scope
from ..domain.wire import is_time
from ..extract.structured import Malformed, parse
from ..extract.text import Text
from ..extract.xml import Xml, parse_xml

FORMAT = "kazproof.receipts"
FIELDS = ("name", "method", "outcome", "performed_at", "revision", "environment", "population", "value", "unit", "limitations", "scope")
REQUIRED = ("name", "method", "outcome", "performed_at")


@dataclass(frozen=True)
class Result:
    name: str
    line: int
    facts: dict[str, Any]


def _seconds(text: str | None) -> Any:
    try:
        return Decimal(text) if text else None
    except InvalidOperation:
        return None


def _junit(root: Xml) -> list[Result]:
    results = []

    def visit(node: Xml, suite: Xml | None) -> None:
        if node.tag == "testcase":
            name = ".".join(x for x in (node.attrs.get("classname"), node.attrs.get("name")) if x)
            states = {c.tag for c in node.children}
            outcome = "failed" if "failure" in states else "error" if "error" in states else "skipped" if "skipped" in states else "passed"
            moment = (suite.attrs.get("timestamp") if suite else None) or ""
            moment = moment[:19] + "Z" if is_time(moment[:19] + "Z") and moment[19:] in ("", "Z", "+00:00") else None
            results.append(Result(name, node.line, {
                "name": name, "method": "test", "outcome": outcome, "performed_at": moment,
                "revision": next((p.attrs.get("value") for p in (suite.all("property") if suite else ()) if p.attrs.get("name") == "revision"), None),
                "environment": suite.attrs.get("hostname") and "recorded host" if suite else None, "duration": _seconds(node.attrs.get("time"))}))
        for child in node.children:
            visit(child, node if node.tag == "testsuite" else suite)
    visit(root, None)
    return results


def _native(text: Text) -> list[Result]:
    root = parse(text.text, "application/json")
    data = root.plain()
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise Malformed("this JSON file holds no kazproof.receipts")
    if data.get("schema") != 1:
        raise Malformed("unsupported receipts schema, expected 1")
    rows = root.members.get("receipts")
    if rows is None or rows.kind != "list":
        raise Malformed("receipts expected a list")
    results = []
    for index, node in enumerate(rows.items):
        row = node.plain()
        if not isinstance(row, dict) or set(row) - set(FIELDS):
            raise Malformed(f"receipts[{index}] has unknown fields", node.start)
        if lacking := [n for n in REQUIRED if n not in row]:
            raise Malformed(f"receipts[{index}] needs {', '.join(lacking)}", node.start)
        scope = row.get("scope", {})
        try:  # The record type owns the rules. Nothing is stored here.
            Receipt(id="receipt:check", rev=1, project="check", **{**row, "scope": Scope.of(scope), "limitations": tuple(row.get("limitations", ()))})
        except (InvalidInput, TypeError) as error:
            raise Malformed(f"receipts[{index}] {error}", node.start) from None
        results.append(Result(row["name"], text.line_of(node.start), {**{k: None for k in FIELDS if k not in ("scope", "limitations")},
                                                                      **row, "limitations": list(row.get("limitations", ()))}))
    return results


def read_receipts(data: bytes, media_type: str | None) -> list[Result]:
    if media_type == "application/xml":
        return _junit(parse_xml(data))
    if media_type == "application/json":
        return _native(Text(data))
    raise Malformed(f"{media_type} holds no recorded results")
