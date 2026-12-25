"""Check an answer against its schema. Only the part of JSON Schema is supported that the requests use."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..domain.errors import InvalidInput
from ..domain.wire import loads

KNOWN = {"type", "properties", "required", "additionalProperties", "items", "enum", "description", "maxLength"}
KINDS = {"object": dict, "array": list, "string": str, "boolean": bool, "integer": int}
LONGEST = 4000  # characters of one text that names no other limit
MOST = 200  # members of one list


def problem(value: Any, schema: Mapping[str, Any], where: str = "answer") -> str:
    """The first thing that does not fit, or an empty text."""
    if unknown := schema.keys() - KNOWN:
        raise InvalidInput(f"unsupported schema keyword {sorted(unknown)[0]}")
    if type(value) is not KINDS[schema["type"]]:
        return f"{where} is no {schema['type']}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{where} is none of {', '.join(schema['enum'])}"
    if isinstance(value, str) and any("\ud800" <= x <= "\udfff" for x in value):
        return f"{where} holds half of a sign"
    if isinstance(value, str) and len(value) > (longest := schema.get("maxLength", LONGEST)):
        return f"{where} is longer than {longest} characters"
    if isinstance(value, list):
        if len(value) > MOST:
            return f"{where} has more than {MOST} members"
        return next((found for n, x in enumerate(value) if (found := problem(x, schema["items"], f"{where}[{n}]"))), "")
    if isinstance(value, dict):
        if missing := next((k for k in schema["required"] if k not in value), None):
            return f"{where} has no {missing}"
        if extra := next((k for k in value if k not in schema["properties"]), None):
            return f"{where} has an unknown member {ascii(extra)[1:-1][:40]}"
        return next((found for k, x in value.items() if (found := problem(x, schema["properties"][k], f"{where}.{k}"))), "")
    return ""


def fitted(value: Any, schema: Mapping[str, Any]) -> Any:
    """Without members that the form does not have. Nothing makes a program keep to a form, and a model likes to add a remark of its own. Whatever is missing or wrong stays so, and the check of the answer refuses it."""
    if isinstance(value, dict) and isinstance(known_ := schema.get("properties"), Mapping):
        closed = schema.get("additionalProperties") is False
        return {k: fitted(v, known_.get(k, {})) for k, v in value.items() if k in known_ or not closed}
    if isinstance(value, list):
        return [fitted(x, schema.get("items", {})) for x in value]
    return value


def read(text: str, schema: Mapping[str, Any], *, apart: bool = False) -> tuple[Any, str]:
    """The answer, or why it is none. A text around the JSON makes it invalid. `apart` if somebody else checks each member of it by itself, so that one mistake does not cost the others."""
    try:
        value = loads(text, "the answer")
    except InvalidInput as error:
        return None, str(error)
    if apart:
        value = fitted(value, schema)
        return (value, "") if isinstance(value, dict) and value else (None, problem(value, schema))
    found = problem(value, schema)
    return (None, found) if found else (value, "")
