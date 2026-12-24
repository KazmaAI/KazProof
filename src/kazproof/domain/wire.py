"""Deterministic JSON and strict typed decoding for versioned records. No I/O."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import MISSING, dataclass, fields, is_dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import hashlib
import json
import re
from types import MappingProxyType, NoneType, UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin, get_type_hints

from .errors import InvalidInput

_ENCODER = json.JSONEncoder(ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
_DIGEST = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class Check:
    """Constraint attached to an annotation. `test` returns True for valid values."""

    label: str
    test: Callable[[Any], bool]


class _Exact(dict):
    """The written form of an exact number. It differs from an object that somebody else wrote like this."""


def plain(value: Any) -> Any:
    """Return JSON primitives only. Floats and ambiguous objects are refused, never rounded. A second call changes nothing."""
    if value is None or type(value) in (bool, int):
        return value
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise InvalidInput("text contains an unpaired surrogate") from None
        return value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise InvalidInput("non-finite number")
        return _Exact(decimal=str(value))
    if isinstance(value, _Exact):
        return value
    if isinstance(value, Mapping):
        if any(not isinstance(k, str) for k in value):
            raise InvalidInput("object keys must be text")
        if set(value) == {"decimal"}:
            raise InvalidInput("the single key decimal is reserved for exact numbers")
        return {plain(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: plain(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, float):
        raise InvalidInput("binary floating point is not exact, use an integer or decimal")
    raise InvalidInput(f"unsupported value type {type(value).__name__}")


def canonical(value: Any) -> str:
    """One text per value: sorted keys, no insignificant space, explicit nulls, exact decimals."""
    return _ENCODER.encode(plain(value))


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(value: Any) -> str:
    return digest_bytes(canonical(value).encode("utf-8"))


def freeze(value: Any) -> Any:
    """Read-only copy of a JSON value."""
    if isinstance(value, _Exact):
        return Decimal(value["decimal"])
    if isinstance(value, Mapping):
        return MappingProxyType({k: freeze(v) for k, v in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(freeze(v) for v in value)
    return value


def _object(pairs: list[tuple[str, Any]]) -> Any:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise InvalidInput("duplicate JSON key")
    if len(result) == 1 and "decimal" in result:
        text = result["decimal"]
        if not isinstance(text, str):
            raise InvalidInput("decimal expects text")
        return _decimal(text)
    return result


def _decimal(text: str) -> Decimal:
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise InvalidInput("invalid decimal") from None
    if not number.is_finite():
        raise InvalidInput("non-finite number")
    return number


def _refuse(_: str) -> None:
    raise InvalidInput("non-finite JSON number")


def loads(text: str, where: str = "JSON") -> Any:
    """Parse strictly: no duplicate keys, no NaN. Fractions stay exact decimals."""
    try:
        return json.loads(text, object_pairs_hook=_object, parse_constant=_refuse, parse_float=_decimal)
    except InvalidInput as error:
        raise InvalidInput(f"{where} {error}") from None
    except (ValueError, RecursionError):
        raise InvalidInput(f"{where} is not valid JSON") from None


def is_time(value: Any) -> bool:
    return isinstance(value, str) and _is_time(value)


@lru_cache(maxsize=4096)  # The records of one run share their time.
def _is_time(value: str) -> bool:
    if not _TIME.fullmatch(value):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def utc_text(moment: datetime) -> str:
    """Whole-second UTC instant. Equal-length text sorts chronologically."""
    if moment.tzinfo is None:
        raise InvalidInput("time needs a zone")
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _text(value: Any, where: str) -> str:
    if type(value) is not str:
        raise InvalidInput(f"{where} expected text")
    if not value.isascii():
        plain(value)
    return value


def _accept(kind: type) -> Callable[[Any, str], Any]:
    if kind is str:
        return _text
    names = {int: "integer", bool: "boolean", Decimal: "decimal"}

    def convert(value: Any, where: str) -> Any:
        if type(value) is not kind:
            raise InvalidInput(f"{where} expected {names[kind]}")
        return value
    return convert


def _json(value: Any, where: str) -> Any:
    if value is None or type(value) in (bool, int):
        return value
    try:
        plain(value)
    except InvalidInput as error:
        raise InvalidInput(f"{where} {error}") from None
    return freeze(value)


@lru_cache(maxsize=None)
def converter(hint: Any) -> Callable[[Any, str], Any]:
    """Build a strict converter for an annotation. Accepts parsed JSON or already typed values."""
    if hint is Any:
        return _json
    if hint in (str, int, bool, Decimal):
        return _accept(hint)
    origin, args = get_origin(hint), get_args(hint)
    if origin is Annotated:
        inner, checks = converter(args[0]), [a for a in args[1:] if isinstance(a, Check)]

        def checked(value: Any, where: str) -> Any:
            value = inner(value, where)
            for check in checks:
                if not check.test(value):
                    raise InvalidInput(f"{where} expected {check.label}")
            return value
        return checked
    if origin in (Union, UnionType):
        options = [a for a in args if a is not NoneType]
        if len(options) != 1 or len(options) == len(args):
            raise TypeError(f"unsupported union {hint}")
        inner_optional = converter(options[0])
        return lambda value, where: None if value is None else inner_optional(value, where)
    if origin is Literal:
        allowed = frozenset(args)

        def choose(value: Any, where: str) -> Any:
            if not isinstance(value, str) or value not in allowed:
                raise InvalidInput(f"{where} expected one of {', '.join(sorted(allowed))}")
            return value
        return choose
    if origin is tuple and len(args) == 2 and args[1] is Ellipsis:
        member = converter(args[0])

        def sequence(value: Any, where: str) -> Any:
            if not isinstance(value, (list, tuple)):
                raise InvalidInput(f"{where} expected a list")
            return tuple([member(v, where and f"{where}[{i}]") for i, v in enumerate(value)]) if value else ()
        return sequence
    if origin is Mapping or origin is dict:
        entry = converter(args[1])

        def mapping(value: Any, where: str) -> Any:
            if not isinstance(value, Mapping) or any(not isinstance(k, str) for k in value):
                raise InvalidInput(f"{where} expected an object")
            return MappingProxyType({k: entry(v, where and f"{where}.{k}") for k, v in value.items()})
        return mapping
    if isinstance(hint, type) and is_dataclass(hint):
        def structure(value: Any, where: str) -> Any:
            return value if type(value) is hint else build(hint, value, where)
        return structure
    raise TypeError(f"unsupported annotation {hint}")


@lru_cache(maxsize=None)
def layout(cls: type) -> tuple[tuple[str, Callable[[Any, str], Any], bool], ...]:
    """Field name, converter and whether the wire form may omit it."""
    hints = get_type_hints(cls, include_extras=True)
    return tuple((f.name, converter(hints[f.name]),
                  f.default is not MISSING or f.default_factory is not MISSING) for f in fields(cls))


def coerce(instance: Any, where: str) -> None:
    """Validate and freeze every field of a frozen dataclass during construction. The full name of a field is only put together if it is needed for an error."""
    for name, convert, _ in layout(type(instance)):
        value = getattr(instance, name)
        try:
            fixed = convert(value, "")
        except InvalidInput:
            fixed = convert(value, f"{where}.{name}")
        if fixed is not value:
            object.__setattr__(instance, name, fixed)


@lru_cache(maxsize=None)
def _names(cls: type) -> tuple[frozenset[str], tuple[str, ...]]:
    """All fields, and those that the wire form cannot omit."""
    return frozenset(name for name, _, _ in layout(cls)), tuple(name for name, _, optional in layout(cls) if not optional)


def build(cls: type, value: Any, where: str) -> Any:
    """Decode an object. Unknown and missing fields are named in the error."""
    if not isinstance(value, Mapping):
        raise InvalidInput(f"{where} expected an object")
    names, needed = _names(cls)
    for key in value:
        if key not in names:
            raise InvalidInput(f"unknown field {where}.{ascii(key)[1:-1]}")
    for name in needed:
        if name not in value:
            raise InvalidInput(f"missing field {where}.{name}")
    return cls(**value)


class Structure:
    """Base for nested immutable values."""

    def __post_init__(self) -> None:
        coerce(self, type(self).__name__.lower())
        self.check()

    def check(self) -> None:
        """Override for rules that involve several fields."""


Text = Annotated[str, Check("non-empty text", lambda v: bool(v.strip()))]
Time = Annotated[str, Check("a UTC time such as 2027-07-01T00:00:00Z", is_time)]
Digest = Annotated[str, Check("a lowercase SHA-256 digest", lambda v: _DIGEST.fullmatch(v) is not None)]
Count = Annotated[int, Check("a non-negative integer", lambda v: v >= 0)]
Positive = Annotated[int, Check("a positive integer", lambda v: v > 0)]
