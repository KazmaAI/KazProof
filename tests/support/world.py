"""An invented system with documents, and a connector for it that can do everything wrong that connectors do."""
from __future__ import annotations

from dataclasses import dataclass, replace
import random

from kazproof.sources.connector import Item, Page, Request


@dataclass(frozen=True)
class Document:
    id: str
    path: str
    text: str
    version: int = 1
    state: str = "present"
    scopes: tuple[str, ...] = ("help",)
    readers: tuple[str, ...] | None = None


class World:
    """`log` holds every state that a document ever had, with the position at which it began."""

    def __init__(self, *, size: int = 3, full_content: bool = True, names_hidden: bool = False, changes: bool = True, stable: bool = True):
        self.size, self.full_content, self.names_hidden, self.changes, self.stable = size, full_content, names_hidden, changes, stable
        self.position = 0
        self.documents: dict[str, Document] = {}
        self.log: list[tuple[int, str, Document]] = []
        self.events: list[tuple[str, str | None, dict[str, object]]] = []  # everything that was put, to do it again elsewhere
        self.denied: set[str] = set()
        self.oldest = 0  # Cursors before this position have expired.
        self.asked: list[Request] = []
        self.between = lambda: None  # what happens after each answer
        self.trouble: list[Page | Exception | None] = []  # what happens instead of the next answers
        self.noise: random.Random | None = None  # repeats and delays

    def put(self, ident: str, text: str | None = None, **more: object) -> None:
        """Create or change a document. Without text only its place or its rights change, and the version stays."""
        self.position += 1
        self.events.append((ident, text, dict(more)))
        old = self.documents.get(ident)
        if old is None:
            new = Document(ident, str(more.pop("path", f"{ident}.md")), text or "", **more)
        else:
            new = replace(old, **more)
            if text is not None and text != old.text:
                new = replace(new, text=text, version=old.version + 1)
        self.documents[ident] = new
        self.log.append((self.position, ident, new))

    def delete(self, ident: str) -> None:
        self.put(ident, state="deleted")

    def hide(self, ident: str) -> None:
        self.put(ident, state="hidden")

    def show(self, ident: str) -> None:
        self.put(ident, state="present")

    def visible(self, *scopes: str) -> dict[str, str]:
        """What the capture has to hold."""
        return {d.path: d.text for d in self.documents.values() if d.state == "present" and any(s in d.scopes and s not in self.denied for s in scopes)}

    def _item(self, document: Document, scope: str, content: bool, position: int | None = None) -> Item:
        state = document.state if scope in document.scopes or document.state == "hidden" else "deleted"
        if state != "present":
            return Item(document.id, document.version, state, position=position)
        return Item(document.id, document.version, path=document.path, text=document.text if content else None, readers=document.readers, position=position)

    def __call__(self, request: Request) -> Page:
        self.asked.append(request)
        if self.trouble and (fault := self.trouble.pop(0)) is not None:
            if isinstance(fault, Exception):
                raise fault
            return replace(fault, scope=request.scope, ask=request.ask, cursor=request.cursor)
        try:
            return self._answer(request)
        finally:
            self.between()

    def _answer(self, request: Request) -> Page:
        scope, ask, cursor, size = request.scope, request.ask, request.cursor, min(self.size, request.limit)
        if scope in self.denied:
            return Page(scope, ask, cursor, error="denied")
        if ask == "content":
            found = [self.documents[i] for i in request.ids if i in self.documents]
            return Page(scope, ask, position=self.position, items=tuple(self._item(d, scope, True) for d in found))
        if ask == "full":
            began, _, after = cursor.partition(":") if cursor else (self.position, "", "")
            listed = [d for d in self.documents.values() if scope in d.scopes and (d.state == "present" or self.names_hidden and d.state == "hidden")]
            if self.stable:  # It goes on after the last ID.
                part = sorted((d for d in listed if d.id > after), key=lambda d: d.id)
                part, more, after = part[:size], len(part) > size, part[:size][-1].id if part else ""
            else:  # It counts places, and these move.
                listed.sort(key=lambda d: d.path)
                at = int(after or 0)
                part, more, after = listed[at:at + size], at + size < len(listed), str(at + size)
            return Page(scope, ask, cursor, self.position, tuple(self._item(d, scope, self.full_content) for d in part), next=f"{began}:{after}" if more else None,
                        resume=None if more or not self.changes else f"c{began}", names_hidden=self.names_hidden, stable=self.stable)
        since = int(cursor[1:]) if cursor[1:].isdecimal() else -1
        if since < self.oldest:
            return Page(scope, ask, cursor, error="expired")
        events = [(p, d) for p, i, d in self.log if p > since and (scope in d.scopes or any(scope in x.scopes for q, j, x in self.log if j == i and q < p))]
        part = events[:size]
        reached = part[-1][0] if len(events) > size else self.position
        items = [self._item(d, scope, True, p) for p, d in part]
        if self.noise is not None:
            old = [(p, d) for p, i, d in self.log if p <= reached and scope in d.scopes]
            items += [self._item(d, scope, True, self.noise.choice((p, p, None)) if d is self.documents[d.id] else p) for p, d in self.noise.sample(old, min(len(old), 2))]
            items += self.noise.sample(items, min(len(items), 1))
            self.noise.shuffle(items)
        return Page(scope, ask, cursor, reached, tuple(items), **({"next": f"c{reached}"} if len(events) > size else {"resume": f"c{reached}"}))
