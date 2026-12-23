"""A provider that runs here, knows nothing and says so. It shows that the way works, never how good a model is."""
from __future__ import annotations

from .contract import Reply, Request


class Stub:
    def ask(self, request: Request) -> Reply:
        return Reply("answered", request.abstention, "stub", 0, 0, raw=request.abstention.encode("utf-8"))

    def stop(self) -> None:
        pass
