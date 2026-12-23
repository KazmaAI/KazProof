"""Follow a correction in a file of claims, so that the file and the pages say the same afterwards. Its layout and comments stay."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
import json
import re
import tomllib
from typing import Any

from .patch import lines
from .rewrite import Unwritable

_TABLE = re.compile(r"\s*\[\[?\s*([\w.-]+)\s*\]?\]\s*(?:#.*)?$")
_FIELD = re.compile(r"\s*(text|quote|value)\s*=\s*")
_STRING = re.compile(r"\"(?!\"\")(?:[^\"\\]|\\.)*\"|'(?!'')[^']*'")
_NUMBER = re.compile(r"[-+]?\d[\d_]*(?:\.\d[\d_]*)?")


@dataclass(frozen=True)
class Restated:
    """New words for each text of a claim, and its new value."""

    words: Mapping[str, str]
    old: Decimal | None = None
    new: Decimal | None = None


def _load(raw: str) -> dict[str, Any]:
    return tomllib.loads(raw, parse_float=Decimal)


def _expected(row: dict[str, Any], change: Restated) -> dict[str, Any]:
    result = {**row, "text": change.words.get(row["text"], row["text"])}
    if change.old is not None and result.get("value") == change.old:
        result["value"] = change.new
    if "occurrences" in row:
        result["occurrences"] = [{**x, "quote": change.words.get(x["quote"], x["quote"])} if "quote" in x else x for x in row["occurrences"]]
    return result


def _line(raw: str, field: re.Match[str], change: Restated) -> str:
    try:
        value = _load(raw.strip())[field[1]]
    except (tomllib.TOMLDecodeError, KeyError):
        return raw
    if field[1] == "value":
        if change.old is None or isinstance(value, (str, bool)) or value != change.old:
            return raw
        return raw[:field.end()] + _NUMBER.sub(str(change.new), raw[field.end():], count=1)
    if value not in change.words or (literal := _STRING.match(raw, field.end())) is None:
        return raw
    return raw[:field.end()] + _string(change.words[value], literal[0], value) + raw[literal.end():]


def _string(new: str, former: str, value: str) -> str:
    """The new text between the same marks, with escapes for other letters only where the file had them."""
    if former[0] == "'" and "'" not in new:
        return f"'{new}'"
    return json.dumps(new, ensure_ascii=former.isascii() and not value.isascii())


def revise(raw: str, name: str, change: Restated) -> str:
    """The file with one claim changed. The result is read again, and whatever is not exactly as wanted is refused."""
    data, rows = _load(raw), lines(raw)
    index = next((n for n, row in enumerate(data.get("claims", ())) if row.get("id") == name), None)
    if index is None:
        raise Unwritable(f"the file has no claim {name}")
    seen, result = -1, []
    inside = False
    for row in rows:
        if found := _TABLE.match(row.rstrip("\r\n")):
            seen += found[1] == "claims"
            inside = seen == index and found[1] in ("claims", "claims.occurrences")
        field = _FIELD.match(row) if inside else None
        result.append(_line(row, field, change) if field else row)
    text = "".join(result)
    data["claims"][index] = _expected(data["claims"][index], change)
    try:
        done = _load(text) == data
    except tomllib.TOMLDecodeError:
        done = False
    if not done:
        raise Unwritable("the file writes this claim in a way that has to be changed by hand")
    return text
