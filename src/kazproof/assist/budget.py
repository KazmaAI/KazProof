"""Limits that are checked before anything is sent. What a request may use at most is taken from them first."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from ..domain.records import Usage
from ..domain.wire import canonical
from ..permissions import Assistance
from .contract import Request

FRAME = 1000  # tokens for what a provider adds around the texts of a request
OWN_WORDS = 8000  # the same for a known program for AI, which tells the model more about itself
MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Amount:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost: Decimal = Decimal(0)

    def plus(self, other: Amount) -> Amount:
        return Amount(self.calls + other.calls, self.input_tokens + other.input_tokens, self.output_tokens + other.output_tokens, self.cost + other.cost)


def priced(rule: Assistance, input_tokens: int, output_tokens: int) -> Decimal:
    return (input_tokens * rule.price_input + output_tokens * rule.price_output) / MILLION


def written(cost: Decimal) -> str:
    """The exact amount without an exponent."""
    text = f"{cost:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def reserve(rule: Assistance, request: Request) -> Amount:
    """The most that a request can use. No tokenizer makes more tokens than the text has bytes."""
    size = len(request.instructions.encode("utf-8")) + len(request.material.encode("utf-8")) + len(canonical(request.schema).encode("utf-8")) + (OWN_WORDS if rule.kind == "program" else FRAME)
    return Amount(1, size, request.answer, priced(rule, size, request.answer))


def spent(name: str, usages: Iterable[Usage]) -> Amount:
    """Everything that was ever used under this name, also by requests that were interrupted."""
    total = Amount()
    for item in usages:
        if item.provider == name:
            total = total.plus(Amount(1, item.input_tokens, item.output_tokens, Decimal(item.cost)))
    return total


def shortage(rule: Assistance, used: Amount, need: Amount) -> str:
    """Which limit a request could break, or an empty text."""
    after = used.plus(need)
    for told, has, limit in (("request", after.calls, rule.calls), ("input token", after.input_tokens, rule.input_tokens), ("output token", after.output_tokens, rule.output_tokens)):
        if has > limit:
            return f"{rule.name} may use {limit:,} {told}{'' if limit == 1 else 's'}, and the next request could bring that to {has:,}"
    if after.cost > rule.cost:
        return f"{rule.name} may cost {written(rule.cost)} {rule.currency}, and the next request could bring that to {written(after.cost)}"
    return ""
