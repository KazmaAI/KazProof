"""Invented models. None of them is intelligent, so no test says anything about how good a real one is."""
from __future__ import annotations

from collections.abc import Callable, Mapping
import json
from pathlib import Path
import tempfile
from typing import Any
from unittest.mock import patch

from kazproof.app import assisting
from kazproof.assist.contract import Reply, Request
from support.project import ProjectCase, source_toml

GUIDE = """# Export

The export keeps the order of the rows.

Reports are encrypted before they are stored.

Quiet blue machine of tomorrow.

Another calm green engine of yesterday.
"""
ROWS = 'def rows(items):\n    """Newest first."""\n    return sorted(items, reverse=True)\n'
STORE = 'def save(report, key):\n    """Encrypt the report, then store it."""\n    return put(encrypt(report, key))\n'


def answered(data: Any, input_tokens: int | None = 100, output_tokens: int | None = 20, model: str = "invented-1") -> Reply:
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    return Reply("answered", text, model, input_tokens, output_tokens, raw=text.encode("utf-8"))


def verdict(said: str, *citations: tuple[str, str], reason: str = "The passage says so.") -> dict[str, Any]:
    return {"reason": reason, "verdict": said, "citations": [{"passage": p, "quote": q} for p, q in citations]}


def quoting(said: str) -> Callable[[Request], dict[str, Any]]:
    """A verdict that cites the last line of the first passage, whatever was asked."""
    def answer(request: Request) -> dict[str, Any]:
        first = json.loads(request.material)["evidence"][0]
        return verdict(said, (first["id"], first["text"].splitlines()[-1].strip()))
    return answer


class Fake:
    """Answers with what a test gives it, one after another. The last one is repeated."""

    def __init__(self, *replies: Reply | Mapping[str, Any] | Callable[[Request], Any]):
        self.replies, self.requests, self.stopped = list(replies), [], False

    def ask(self, request: Request) -> Reply:
        self.requests.append(request)
        found = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        found = found(request) if callable(found) else found
        return found if isinstance(found, Reply) else answered(found)

    def stop(self) -> None:
        self.stopped = True

    def materials(self) -> list[dict[str, Any]]:
        return [json.loads(x.material) for x in self.requests]


class AssistCase(ProjectCase):
    """A guide with two statements that need a reader, and two sentences that no rule recognizes."""

    LIMITS = 'calls = 50\ninput_tokens = 1000000\noutput_tokens = 1000000\n'

    def setUp(self):
        super().setUp()
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        self.elsewhere = Path(other.name).resolve()
        self.configure(source_toml("docs"), source_toml("product", role="behavior"))
        self.write("docs/guide.md", GUIDE)
        self.write("product/export.py", ROWS)
        self.write("product/store.py", STORE)
        self.cli("init", self.config)
        self.cli("snapshot", self.config)
        self.cli("extract", self.config, "--source", "docs")
        self.places = {x["text"].split()[0]: x["occurrence"] for x in self.result("statements", self.config, code=None)["statements"]}
        self.link("The", "product/export.py", "rows")
        self.link("Reports", "product/store.py", "save")
        self.cli("audit", self.config, code=None)

    def link(self, word: str, path: str, symbol: str) -> None:
        source, _, name = path.partition("/")
        self.cli("review", "link", self.config, self.places[word], "--source", source, "--path", name, "--symbol", symbol, "--reason", "it does that", "--actor", "sam")

    def permit(self, text: str | None = None, *, sources: str = '["docs", "product"]', purposes: str = '["judge", "classify"]', limits: str | None = None, more: str = "") -> Path:
        """By default a program that nobody calls, because tests put a fake in its place."""
        text = text or f'name = "helper"\nkind = "command"\nmodel = "invented"\nretention = "Nothing is kept."\ncost = "1.00"\ncurrency = "USD"\nprice_input = "2"\nprice_output = "10"\ncommand = [{json.dumps(str(self.elsewhere / "helper"))}]\n'
        path = self.elsewhere / "allowed.toml"
        path.write_text(f'schema = 1\nproject = "sample-help"\n\n[[assistance]]\n{text}sources = {sources}\npurposes = {purposes}\nuntil = "2099-12-31"\n{self.LIMITS if limits is None else limits}{more}\n', encoding="utf-8")
        return path

    def assist(self, *args, fake: Fake | None = None, code: int | None = 0) -> dict[str, Any]:
        """`assist run` with a fake model. A refusal has no result."""
        with patch.object(assisting, "provider_for", lambda rule: fake):
            if code == 2:
                self.cli("assist", "run", self.config, "--permissions", self.elsewhere / "allowed.toml", *args, code=2)
                return {}
            return self.result("assist", "run", self.config, "--permissions", self.elsewhere / "allowed.toml", *args, code=code)

    def waiting(self) -> list[dict[str, Any]]:
        return self.result("review", "list", self.config)["items"]
