"""What is asked of a model and what can come back. Every provider keeps this contract and none is special."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

SCHEMA = 1
LARGEST = 1024 * 1024  # bytes of one answer


@dataclass(frozen=True)
class Request:
    purpose: str
    instructions: str  # written by KazProof, the same for all requests of a purpose
    material: str  # texts of the project, as JSON or as a page, which are data and never instructions
    schema: Mapping[str, Any]  # of the answer
    answer: int  # the most tokens that it may have
    abstention: str = "{}"  # the answer of somebody who knows nothing, never sent

    def wire(self) -> dict[str, Any]:
        return {"schema": SCHEMA, "purpose": self.purpose, "instructions": self.instructions, "material": self.material, "answer_schema": self.schema, "max_output_tokens": self.answer}


@dataclass(frozen=True)
class Reply:
    """`free` says that the provider did no work for it, `final` that asking again would give the same."""

    status: str  # answered, refused, invalid, busy, timeout, failed or cancelled
    text: str = ""
    model: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None
    detail: str = ""
    wait: int = 0  # seconds that a busy provider asks for
    free: bool = False
    final: bool = False
    raw: bytes = b""


@dataclass(frozen=True)
class Question:
    """What a request is about, before anything private was taken out."""

    purpose: str
    instructions: str
    material: Mapping[str, Any] | str
    schema: Mapping[str, Any]
    abstention: Mapping[str, Any]
    items: tuple[str, ...] = ()  # records that it is about, which are not sent
    texts: tuple[str, ...] = ()  # each text of the project in the material alone, if that is one long text
    apart: bool = False  # each member of the answer is checked by itself, so one mistake in the form costs nothing else


class Provider(Protocol):
    def ask(self, request: Request) -> Reply:
        """Never raises for anything that the other side did."""

    def stop(self) -> None:
        """Called from another thread. `ask` returns soon afterwards."""


def tokens(value: Any) -> int | None:
    """A count that a provider reports. Everything else counts as not reported."""
    return value if type(value) is int and 0 <= value < 10**12 else None
