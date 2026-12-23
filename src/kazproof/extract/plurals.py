"""Which form a counted noun takes, after the plural rules of the Unicode CLDR for whole numbers. An unknown language has no answer."""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

Rule = Callable[[int], str]


def _one(n: int) -> str:
    return "one" if n == 1 else "other"


def _none(n: int) -> str:
    return "other"


def _french(n: int) -> str:
    return "one" if n < 2 else "other"


def _arabic(n: int) -> str:
    if n < 3:
        return ("zero", "one", "two")[n]
    return "few" if 3 <= n % 100 <= 10 else "many" if n % 100 >= 11 else "other"


def _hebrew(n: int) -> str:
    return "one" if n == 1 else "two" if n == 2 else "other"


def _russian(n: int) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return "one"
    return "few" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "many"


def _polish(n: int) -> str:
    if n == 1:
        return "one"
    return "few" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "many"


def _czech(n: int) -> str:
    return "one" if n == 1 else "few" if 2 <= n <= 4 else "other"


RULES: dict[str, Rule] = {**dict.fromkeys(("en", "de", "nl", "sv", "da", "no", "nb", "nn", "fi", "et", "it", "es", "ca", "el", "hu", "bg", "tr", "ur", "sw"), _one),
                          **dict.fromkeys(("ja", "zh", "ko", "vi", "th", "id", "ms"), _none), "fr": _french, "ar": _arabic, "he": _hebrew,
                          "ru": _russian, "uk": _russian, "pl": _polish, "cs": _czech, "sk": _czech}


def form(tag: str, value: Decimal | int) -> str | None:
    """The name of the form, or nothing if the language or the number has no rule here."""
    rule = RULES.get(tag.partition("-")[0].casefold())
    return rule(int(value)) if rule is not None and value == int(value) and value >= 0 else None
