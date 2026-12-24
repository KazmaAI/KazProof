"""Small XML reader with line numbers. Document types and entities are refused before they are expanded."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from xml.parsers import expat

from .structured import Malformed

LIMIT = 2_000_000


@dataclass
class Xml:
    tag: str
    attrs: dict[str, str]
    line: int
    children: list[Xml] = field(default_factory=list)
    parts: list[str] = field(default_factory=list)
    content: list[str | Xml] = field(default_factory=list)  # text and elements in their order

    @property
    def text(self) -> str:
        return "".join(self.parts)

    def walk(self) -> Iterator[Xml]:
        stack = [self]
        while stack:
            node = stack.pop()
            yield node
            stack.extend(reversed(node.children))

    def all(self, tag: str) -> Iterator[Xml]:
        return (n for n in self.walk() if n.tag == tag)

    def first(self, tag: str) -> Xml | None:
        return next((n for n in self.children if n.tag == tag), None)


def _local(name: str) -> str:
    return name.rpartition(" ")[2] if " " in name else name


def parse_xml(data: bytes) -> Xml:
    """Element and attribute names lose their namespace."""
    parser = expat.ParserCreate(namespace_separator=" ")
    parser.buffer_text = True
    stack: list[Xml] = []
    result: list[Xml] = []
    count = 0

    def refuse(*_: object) -> None:
        raise Malformed("document types and entities are not accepted")

    def start(tag: str, attrs: dict[str, str]) -> None:
        nonlocal count
        count += 1
        if count > LIMIT or len(stack) > 500:
            raise Malformed("the XML is too large or nested too deeply")
        node = Xml(_local(tag), {_local(k): v for k, v in attrs.items()}, parser.CurrentLineNumber)
        (stack[-1].children if stack else result).append(node)
        if stack:
            stack[-1].content.append(node)
        stack.append(node)

    def characters(text: str) -> None:
        if stack:
            stack[-1].parts.append(text)
            stack[-1].content.append(text)

    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.StartElementHandler = start
    parser.EndElementHandler = lambda _: stack.pop()
    parser.CharacterDataHandler = characters
    try:
        parser.Parse(data, True)
    except expat.ExpatError as error:
        raise Malformed(f"not well-formed XML: {expat.errors.messages[error.code]}, line {error.lineno}") from None
    except (LookupError, ValueError):  # Python does not know the encoding, or not for XML.
        raise Malformed("the XML has an unknown encoding") from None
    return result[0]
