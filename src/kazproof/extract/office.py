"""What Word, Excel and PowerPoint files have in common: a ZIP package whose parts point to each other.

Nothing is unpacked to a disk, no address is followed and no macro or embedded object is opened. Every size is counted while it is read.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
import io
import re
import struct
from urllib.parse import unquote
from xml.parsers import expat
import zipfile
import zlib

from .structured import Malformed
from .transcript import Piece, Scribe

PARTS = 50_000  # files in one package
PART = 256 * 1024 * 1024  # bytes of one part, after decompression
TOTAL = 512 * 1024 * 1024  # bytes of all parts that are read
TAGS = 16_000_000  # opening and closing tags of all parts that are read
NODES = 2_000_000  # elements of one tree
DEPTH = 200  # elements inside each other. The readers follow them with calls of functions.
SPREAD = 60_000_000  # the depths of all elements of one tree together. Every place names its whole path, so many deep ones need much memory.
NAMES = 20_000  # different names of elements and attributes in one part
_CHUNK = 1 << 18
_DAMAGE = (zipfile.BadZipFile, zlib.error, struct.error, NotImplementedError, RuntimeError, EOFError, OSError, ValueError, OverflowError, KeyError)
_UNSAFE = re.compile(r"[\\:\x00-\x1f]|^/|//|(?:^|/)\.\.?(?:/|$)")

_OPEN, _STRICT, _MS = "http://schemas.openxmlformats.org/", "http://purl.oclc.org/ooxml/", "http://schemas.microsoft.com/office/"
# The short names of the namespaces that the readers know. Files of the strict kind use other addresses for the same thing.
SPACES = {
    **{f"{_OPEN}{old}": short for short, old in (
        ("w", "wordprocessingml/2006/main"), ("s", "spreadsheetml/2006/main"), ("p", "presentationml/2006/main"), ("a", "drawingml/2006/main"), ("r", "officeDocument/2006/relationships"),
        ("wp", "drawingml/2006/wordprocessingDrawing"), ("xdr", "drawingml/2006/spreadsheetDrawing"), ("pic", "drawingml/2006/picture"), ("c", "drawingml/2006/chart"), ("dgm", "drawingml/2006/diagram"),
        ("m", "officeDocument/2006/math"), ("mc", "markup-compatibility/2006"), ("rel", "package/2006/relationships"), ("ct", "package/2006/content-types"))},
    **{f"{_STRICT}{new}": short for short, new in (
        ("w", "wordprocessingml/main"), ("s", "spreadsheetml/main"), ("p", "presentationml/main"), ("a", "drawingml/main"), ("r", "officeDocument/relationships"),
        ("wp", "drawingml/wordprocessingDrawing"), ("xdr", "drawingml/spreadsheetDrawing"), ("pic", "drawingml/picture"), ("c", "drawingml/chart"), ("dgm", "drawingml/diagram"), ("m", "officeDocument/math"))},
    "urn:schemas-microsoft-com:vml": "v", "urn:schemas-microsoft-com:office:office": "o",
    f"{_MS}word/2010/wordprocessingShape": "wps", f"{_MS}word/2010/wordprocessingGroup": "wpg", f"{_MS}word/2010/wordprocessingCanvas": "wpc", f"{_MS}word/2010/wordml": "w14",
    f"{_MS}drawing/2017/decorative": "adec", f"{_MS}drawing/2008/diagram": "dsp", f"{_MS}drawing/2014/chartex": "cx", f"{_MS}drawing/2010/main": "a14", f"{_MS}powerpoint/2010/main": "p14",
}
FAMILIES = {"wordprocessingml": "Word", "ms-word": "Word", "spreadsheetml": "Excel", "ms-excel": "Excel", "presentationml": "PowerPoint", "ms-powerpoint": "PowerPoint"}
# Elements that can only occur once, so a path names them without a number.
_ONCE = frozenset("body cSld spTree txBody footnotes endnotes sdtContent txbxContent graphic graphicData".split())


class Node:
    """An element with its text and elements in their order. `number` counts the elements of the same name before it, below the same parent."""

    __slots__ = ("tag", "name", "number", "attrs", "items")

    def __init__(self, tag: str, name: str, number: int, attrs: dict[str, str]):
        self.tag, self.name, self.number, self.attrs = tag, name, number, attrs
        self.items: list[str | Node] | tuple[()] = ()

    @property
    def step(self) -> str:
        """How a path names it, as in XPath with local names."""
        return self.name if self.number == 1 and self.name in _ONCE else f"{self.name}[{self.number}]"

    @property
    def nodes(self) -> list[Node]:
        return [x for x in self.items if type(x) is Node]

    @property
    def text(self) -> str:
        return "".join([x for x in self.items if type(x) is str])

    def first(self, *tags: str) -> Node | None:
        """The first element with this tag, or what stands in it if more tags follow."""
        node: Node | None = self
        for tag in tags:
            node = next((x for x in node.items if type(x) is Node and x.tag == tag), None)
            if node is None:
                return None
        return node

    def all(self, tag: str) -> list[Node]:
        return [x for x in self.items if type(x) is Node and x.tag == tag]

    def walk(self) -> Iterator[Node]:
        waiting = [self]
        while waiting:
            node = waiting.pop()
            yield node
            if node.items:
                waiting += [x for x in reversed(node.items) if type(x) is Node]


@dataclass(frozen=True)
class Relation:
    kind: str  # the last word of its type, such as worksheet
    target: str  # the name of a part, or an address if it leads outside
    outside: bool = False


class Names:
    """Short names for elements and attributes, and what a prefix stands for."""

    def __init__(self) -> None:
        self.known: dict[str, tuple[str, str]] = {}
        self.prefixes: dict[str, str] = {}

    def __call__(self, raw: str) -> tuple[str, str]:
        found = self.known.get(raw)
        if found is None:
            if len(self.known) >= NAMES:
                raise Malformed("it uses too many different names")
            space, _, local = raw.rpartition(" ")
            found = self.known[raw] = (f"{SPACES.get(space, '?')}:{local}" if space else local), local
        return found


def whole(value: str | None, default: int = 0, low: int = 0, high: int = 2**31) -> int:
    """A whole number of an attribute. Anything else, and what is out of bounds, counts as not said."""
    if value is None or not re.fullmatch(r"\s*[+-]?[0-9]{1,12}\s*", value):
        return default
    number = int(value)
    return number if low <= number <= high else default


def on(value: str | None, default: bool = False) -> bool:
    return default if value is None else value.strip().casefold() not in ("0", "false", "off", "none", "")


def chosen(node: Node) -> Node | None:
    """The version of `AlternateContent` that a current program shows. The file holds the same thing twice, so only one of them counts."""
    for option in node.all("mc:Choice"):
        needed = option.attrs.get("Requires", "").split()
        if needed and all(x in SPACES or x.startswith("http://schemas.microsoft.com/") for x in needed):
            return option
    return node.first("mc:Fallback")


class Package:
    def __init__(self, data: bytes):
        if data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            locked = "EncryptedPackage".encode("utf-16-le") in data
            raise Malformed("the file is protected by a password" if locked else "the file has the old format of Office, save it in the current one")
        if data.count(b"PK\x01\x02") > PARTS:
            raise Malformed(f"the file has more than {PARTS:,} parts")
        try:
            self._zip = zipfile.ZipFile(io.BytesIO(data))
            members = self._zip.infolist()
        except _DAMAGE:
            raise Malformed("the file is damaged or not a file of Office") from None
        self._parts: dict[str, zipfile.ZipInfo] = {}
        self._left, self._tags = TOTAL, TAGS
        for item in members:
            name = item.orig_filename  # `filename` differs between systems.
            if name.endswith("/") and not item.file_size:
                continue
            if _UNSAFE.search(name) or len(name) > 1000:
                raise Malformed("a part of the file has an unsafe name")
            if name.casefold() in self._parts:
                raise Malformed(f"the file holds the part {_shown(name)} twice")
            if item.flag_bits & 1:
                raise Malformed("the file is protected by a password")
            self._parts[name.casefold()] = item
        if "mimetype" in self._parts and "[content_types].xml" not in self._parts:
            raise Malformed("the file has the format of OpenDocument")
        self._defaults: dict[str, str] = {}
        self._overrides: dict[str, str] = {}
        for node in self.tree("[Content_Types].xml", "ct:Types").nodes:
            kind = node.attrs.get("ContentType", "")
            if node.tag == "ct:Default":
                self._defaults[node.attrs.get("Extension", "").casefold()] = kind
            elif node.tag == "ct:Override":
                self._overrides[node.attrs.get("PartName", "").lstrip("/").casefold()] = kind

    def has(self, name: str) -> bool:
        return name.casefold() in self._parts

    @property
    def names(self) -> list[str]:
        return [x.orig_filename for x in self._parts.values()]

    def declared(self, name: str) -> str:
        """The type of content that the package names for a part."""
        name = name.casefold()
        return self._overrides.get(name) or self._defaults.get(name.rpartition(".")[2], "")

    def main(self, family: str) -> str:
        """The part that a program opens first. It has to belong to `family`: Word, Excel or PowerPoint."""
        found = next((x for x in self.relations("").values() if x.kind == "officeDocument" and not x.outside), None)
        if found is None or not self.has(found.target):
            raise Malformed("the main part of the file is missing")
        kind = self.declared(found.target)
        other = next((shown for word, shown in FAMILIES.items() if word in kind), "")
        if other and other != family:
            raise Malformed(f"it is a file of {other} and not of {family}")
        if other and not kind.endswith("main+xml"):
            raise Malformed("the file has the binary format of Excel, save it as .xlsx" if "binary" in kind else "the main part of the file has the wrong type of content")
        if not other:
            raise Malformed("the main part of the file has the wrong type of content")
        return found.target

    def chunks(self, name: str) -> Iterator[bytes]:
        """The content of a part, piece by piece. What a file says about its own sizes is not believed."""
        item = self._parts.get(name.casefold())
        if item is None:
            raise Malformed(f"the part {_shown(name)} is missing")
        if item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
            raise Malformed(f"the part {_shown(name)} is compressed in an unknown way")
        size = 0
        try:
            with self._zip.open(item) as stream:
                while chunk := stream.read(_CHUNK):
                    size += len(chunk)
                    self._left -= len(chunk)
                    if size > PART or self._left < 0:
                        raise Malformed(f"the part {_shown(name)} is too large")
                    yield chunk
        except Malformed:
            raise
        except _DAMAGE:
            raise Malformed(f"the part {_shown(name)} is damaged") from None

    def parse(self, name: str, start: Callable[[str, dict[str, str]], None], end: Callable[[str], None], characters: Callable[[str], None], names: Names | None = None) -> None:
        """Hand the elements of an XML part to functions. Document types and entities are refused before anything is expanded."""
        parser = expat.ParserCreate(namespace_separator=" ")
        parser.buffer_text = True

        def refuse(*_: object) -> None:
            raise Malformed(f"the part {_shown(name)} declares a document type or entities")
        parser.StartDoctypeDeclHandler = parser.EntityDeclHandler = refuse
        parser.StartElementHandler, parser.EndElementHandler, parser.CharacterDataHandler = start, end, characters
        if names is not None:
            parser.StartNamespaceDeclHandler = lambda prefix, uri: names.prefixes.__setitem__(prefix or "", uri or "") if len(names.prefixes) < NAMES else None
        try:
            for chunk in self.chunks(name):
                self._tags -= chunk.count(b"<")
                if self._tags < 0:
                    raise Malformed(f"the part {_shown(name)} has too many elements")
                parser.Parse(chunk, False)
            parser.Parse(b"", True)
        except expat.ExpatError as error:
            raise Malformed(f"the part {_shown(name)} is damaged: {expat.errors.messages[error.code]}, line {error.lineno}") from None
        except Malformed:
            raise
        except (LookupError, ValueError):  # an encoding that Python does not know
            raise Malformed(f"the part {_shown(name)} has an unknown encoding") from None

    def tree(self, name: str, root: str) -> Node:
        """A whole part. Its first element has to be the expected one."""
        names = Names()
        stack: list[Node] = []
        counts: list[dict[str, int]] = []
        result: list[Node] = []
        nodes = spread = 0

        def start(raw: str, attrs: dict[str, str]) -> None:
            nonlocal nodes, spread
            tag, local = names(raw)
            depth = len(stack)
            nodes += 1
            spread += depth
            if nodes > NODES or depth >= DEPTH or spread > SPREAD:
                raise Malformed(f"the part {_shown(name)} is too large or nested too deeply")
            if attrs:
                attrs = {names(k)[0]: v for k, v in attrs.items()}
                if tag == "mc:Choice" and "Requires" in attrs:
                    attrs["Requires"] = " ".join([names.prefixes.get(x, x) for x in attrs["Requires"].split()])
            if stack:
                counted = counts[-1]
                number = counted[local] = counted.get(local, 0) + 1
                node = Node(tag, local, number, attrs)
                parent = stack[-1]
                if parent.items:
                    parent.items.append(node)
                else:
                    parent.items = [node]
            else:
                node = Node(tag, local, 1, attrs)
                result.append(node)
            stack.append(node)
            counts.append({})

        def end(_: str) -> None:
            stack.pop()
            counts.pop()

        def characters(text: str) -> None:
            if stack and (stack[-1].name in ("t", "v") or not text.isspace()):
                node = stack[-1]
                if node.items:
                    node.items.append(text)
                else:
                    node.items = [text]
        self.parse(name, start, end, characters, names)
        if result[0].tag != root:
            raise Malformed(f"the part {_shown(name)} holds something else")
        return result[0]

    def relations(self, name: str) -> dict[str, Relation]:
        """What a part points to, by the ID that it uses. The empty name stands for the package."""
        folder, _, last = name.rpartition("/")
        source = f"{folder}/_rels/{last}.rels" if folder else f"_rels/{last}.rels"
        if not self.has(source):
            return {}
        found = {}
        for node in self.tree(source, "rel:Relationships").nodes:
            kind, target = node.attrs.get("Type", "").rpartition("/")[2], node.attrs.get("Target", "")
            if node.attrs.get("TargetMode") == "External":
                found[node.attrs.get("Id", "")] = Relation(kind, target, True)
            elif (place := self._inside(folder, target)) is not None:
                found[node.attrs.get("Id", "")] = Relation(kind, place)
        return found

    def _inside(self, folder: str, target: str) -> str | None:
        """The name of a part that is named relative to a folder of the package."""
        target = target.partition("#")[0]
        path = [] if target.startswith("/") else [x for x in folder.split("/") if x]
        for step in target.split("/"):
            if step == "..":
                if not path:
                    return None
                path.pop()
            elif step not in ("", "."):
                path.append(step)
        name = "/".join(path)
        return name if self.has(name) or not self.has(unquote(name)) else unquote(name)


def _shown(name: str) -> str:
    return re.sub(r"[^\w./\[\]() -]", "?", name)[:120]


# Letters ------------------------------------------------------------------------------------

_SYMBOL = {**dict(zip(range(0x21, 0x7F), "!\u2200#\u2203%&\u220b()\u2217+,\u2212./0123456789:;<=>?\u2245\u0391\u0392\u03a7\u0394\u0395\u03a6\u0393\u0397\u0399\u03d1\u039a\u039b\u039c\u039d\u039f\u03a0\u0398\u03a1\u03a3\u03a4\u03a5\u03c2\u03a9\u039e\u03a8\u0396"
                      "[\u2234]\u22a5_\0\u03b1\u03b2\u03c7\u03b4\u03b5\u03c6\u03b3\u03b7\u03b9\u03d5\u03ba\u03bb\u03bc\u03bd\u03bf\u03c0\u03b8\u03c1\u03c3\u03c4\u03c5\u03d6\u03c9\u03be\u03c8\u03b6{|}\u223c")),
           **dict(zip(range(0xA0, 0xE6), "\u20ac\u03d2\u2032\u2264\u2044\u221e\u0192\u2663\u2666\u2665\u2660\u2194\u2190\u2191\u2192\u2193\u00b0\u00b1\u2033\u2265\u00d7\u221d\u2202\u2022\u00f7\u2260\u2261\u2248\u2026\0\0\u21b5\u2135\u2111\u211c\u2118\u2297\u2295\u2205\u2229\u222a"
                      "\u2283\u2287\u2284\u2282\u2286\u2208\u2209\u2220\u2207\u00ae\u00a9\u2122\u220f\u221a\u22c5\u00ac\u2227\u2228\u21d4\u21d0\u21d1\u21d2\u21d3\u25ca\u2329\u00ae\u00a9\u2122\u2211")), 0xF1: "\u232a", 0xF2: "\u222b"}
_WINGDINGS = {0x22: "\u2702", 0x28: "\u260e", 0x29: "\u2706", 0x2A: "\u2709", 0x45: "\u261c", 0x46: "\u261e", 0x47: "\u261d", 0x48: "\u261f", 0x4A: "\u263a", 0x4C: "\u2639", 0x6C: "\u25cf", 0x6E: "\u25a0", 0x6F: "\u25a1", 0x71: "\u2751", 0x72: "\u2752",
              0x75: "\u25c6", 0x76: "\u2756", 0x9F: "\u2022", 0xA7: "\u25aa", 0xA8: "\u25fb", 0xD8: "\u27a2", 0xDF: "\u2190", 0xE0: "\u2192", 0xE1: "\u2191", 0xE2: "\u2193", 0xE8: "\u2794", 0xEF: "\u21e6", 0xF0: "\u21e8", 0xF1: "\u21e7", 0xF2: "\u21e9",
              0xFB: "\u2717", 0xFC: "\u2713", 0xFD: "\u2612", 0xFE: "\u2611", 0x80: "\u24ea", **{0x81 + n: chr(0x2460 + n) for n in range(10)}, 0x8B: "\u24ff", **{0x8C + n: chr(0x2776 + n) for n in range(10)}}
# Fonts whose letters look like something else. What is not listed has no letter that is known for sure.
SIGNS: dict[str, dict[int, str]] = {
    "symbol": _SYMBOL, "wingdings": _WINGDINGS, "wingdings 2": {0x4F: "\u2717", 0x50: "\u2713", 0x51: "\u2612", 0x52: "\u2611", 0x53: "\u2612", 0x54: "\u2612", 0xA3: "\u25a1"}, "wingdings 3": {}, "webdings": {0x61: "\u2714", 0x72: "\u2716"},
    "marlett": {}, "mt extra": {}, "zapfdingbats": {}, "monotype sorts": {}}
_PRIVATE = re.compile("[\ue000-\uf8ff]")
_FIXED = re.compile(r"courier|consolas|menlo\b|monaco\b|lucida console|typewriter|inconsolata|iosevka|fixedsys|(?:cascadia|fira|source) code|mono\b|\bfixed\b", re.I)


def signs(text: str, font: str = "") -> tuple[str, int]:
    """What a person sees of letters in a font of signs, and how many of them have no known letter."""
    table = SIGNS.get(font.casefold()) if font else None
    if table is None:
        if not _PRIVATE.search(text):
            return text, 0
        return _PRIVATE.subn("\ufffd", text)
    shown, lost = [], 0
    for char in text:
        code = ord(char) - 0xF000 if "\uf000" <= char <= "\uf0ff" else ord(char)
        found = char if char.isspace() or code == 0x20 else table.get(code, "\0") if code < 0x100 else char
        lost += found == "\0"
        shown.append("\ufffd" if found == "\0" else " " if code == 0x20 else found)
    return "".join(shown), lost


def fixed(font: str | None) -> bool:
    """Whether every letter of this font has the same width, as programs show code."""
    return bool(font and _FIXED.search(font))


_RAISED = str.maketrans("0123456789+-=()\u2212", "\u2070\u00b9\u00b2\u00b3\u2074\u2075\u2076\u2077\u2078\u2079\u207a\u207b\u207c\u207d\u207e\u207b")
_LOWERED = str.maketrans("0123456789+-=()\u2212", "\u2080\u2081\u2082\u2083\u2084\u2085\u2086\u2087\u2088\u2089\u208a\u208b\u208c\u208d\u208e\u208b")
_POWER = re.compile(r"\s*[0-9+=()\u2212-]*[0-9][0-9+=()\u2212-]*\s*")


def moved(text: str, up: bool) -> str:
    """Digits above or below the line. Without their own letters, ten to the third would read as 103."""
    return text.translate(_RAISED if up else _LOWERED) if _POWER.fullmatch(text) else text


_FLAT = frozenset("oMath oMathPara r t".split())


def linear(formula: Node) -> str | None:
    """The text of a formula that is only one line of characters. None if it has fractions, powers or anything else that needs its shape."""
    parts, waiting = [], [formula]
    while waiting:
        node = waiting.pop()
        if node.name.endswith("Pr"):
            continue
        if node.tag == "m:t":
            parts.append(node.text)
        elif not node.tag.startswith("m:") or node.name not in _FLAT:
            return None
        else:
            waiting += reversed(node.nodes)
    return "".join(parts)


# Lists --------------------------------------------------------------------------------------

def said(pieces: Iterable[Piece]) -> bool:
    return any(not p.text.isspace() and p.text for p in pieces)


@dataclass
class _Open:
    depth: int
    key: str
    ordered: bool
    group: int
    item: int


class Nest:
    """Which entry of a list stands inside of which other one. The files only say how deep each paragraph is."""

    def __init__(self, scribe: Scribe):
        self.scribe, self.open, self.broken = scribe, [], False

    def item(self, pieces: Sequence[Piece], depth: int, key: str, number: int | None = None, label: str | None = None, fresh: bool = False) -> None:
        """`key` names the list in the file, `fresh` says that its numbers start again here."""
        if self.broken and self.open and self.open[-1].key != key:
            self.close()
        while self.open and self.open[-1].depth > depth:
            self.open.pop()
        last = self.open[-1] if self.open else None
        if last and last.depth == depth:
            same = last.key == key and last.ordered == (number is not None) and not fresh and not (self.broken and number is None)
            self.open.pop()
            group = last.group if same else self.scribe.group()
        else:
            group = self.scribe.group()
        within = self.open[-1].item if self.open else None
        at = self.scribe.item(pieces, group=group, depth=len(self.open) + 1, number=number, within=within, label=label)
        self.open.append(_Open(depth, key, number is not None, group, at))
        self.broken = False

    def interrupt(self) -> None:
        """Something else stands between two entries. A list with numbers can go on after it, one without starts again."""
        self.broken = True

    def close(self) -> None:
        self.open.clear()
        self.broken = False
