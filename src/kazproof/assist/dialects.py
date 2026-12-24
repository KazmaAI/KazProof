"""The two web interfaces that services and local servers for models offer. Only texts are built and read here, nothing is sent."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .contract import Reply, Request, tokens

VERSION = "2026-10-21"  # of the messages interface


def _sum(used: Mapping[str, Any], *names: str) -> int | None:
    """A total of several counts. The first one has to be there, and none may be odd, because the total would be too small."""
    found = [tokens(used.get(n)) for n in names if n == names[0] or used.get(n) is not None]
    return None if None in found else sum(found)


def _text(value: Any) -> str:
    return value if isinstance(value, str) else ""


class Messages:
    """One system text and one message. The answer is a list of blocks."""

    def __init__(self, model: str, *, effort: str = ""):
        self.model, self.effort = model, effort

    def headers(self, key: str) -> dict[str, str]:
        return {"anthropic-version": VERSION, **({"x-api-key": key} if key else {})}

    def body(self, request: Request) -> dict[str, Any]:
        return {"model": self.model, "max_tokens": request.answer, "system": request.instructions, "messages": [{"role": "user", "content": request.material}],
                "output_config": {"format": {"type": "json_schema", "schema": request.schema}, **({"effort": self.effort} if self.effort else {})}}

    def read(self, data: Mapping[str, Any]) -> Reply:
        used = data.get("usage") if isinstance(data.get("usage"), Mapping) else {}
        common = dict(model=_text(data.get("model")), input_tokens=_sum(used, "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"), output_tokens=tokens(used.get("output_tokens")))
        blocks = data.get("content") if isinstance(data.get("content"), list) else []
        said = [_text(b.get("text")) for b in blocks if isinstance(b, Mapping) and b.get("type") == "text"]
        why = _text(data.get("stop_reason"))
        if why == "end_turn" and said:
            return Reply("answered", said[-1], **common)
        if why == "refusal":
            about = data.get("stop_details") if isinstance(data.get("stop_details"), Mapping) else {}
            return Reply("refused", detail=_text(about.get("category")) or "the model declined", **common)
        told = {"max_tokens": "the answer was cut off at its longest length", "schema_enforcement_failed": "the answer never had the form that was asked for"}
        return Reply("invalid", detail=told.get(why, f"the answer ended with {why[:60] or 'no reason'}"), **common)


class Chat:
    """A list of messages with roles. The answer is a list of choices."""

    def __init__(self, model: str, *, effort: str = "", cap: str = "max_completion_tokens"):
        self.model, self.effort, self.cap = model, effort, cap

    def headers(self, key: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {key}"} if key else {}

    def body(self, request: Request) -> dict[str, Any]:
        return {"model": self.model, self.cap: request.answer, "messages": [{"role": "system", "content": request.instructions}, {"role": "user", "content": request.material}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "answers", "strict": True, "schema": request.schema}}, **({"reasoning_effort": self.effort} if self.effort else {})}

    def read(self, data: Mapping[str, Any]) -> Reply:
        used = data.get("usage") if isinstance(data.get("usage"), Mapping) else {}
        common = dict(model=_text(data.get("model")), input_tokens=tokens(used.get("prompt_tokens")), output_tokens=tokens(used.get("completion_tokens")))
        choices = data.get("choices") if isinstance(data.get("choices"), list) else []
        choice = choices[0] if choices and isinstance(choices[0], Mapping) else {}
        message = choice.get("message") if isinstance(choice.get("message"), Mapping) else {}
        why = _text(choice.get("finish_reason"))
        if _text(message.get("refusal")) or why == "content_filter":
            return Reply("refused", detail="the model declined", **common)
        if why == "stop" and _text(message.get("content")):
            return Reply("answered", message["content"], **common)
        return Reply("invalid", detail="the answer was cut off at its longest length" if why == "length" else f"the answer ended with {why[:60] or 'no reason'}", **common)
