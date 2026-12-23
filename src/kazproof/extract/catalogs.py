"""Read the texts of a program or site in one language from the usual catalog formats.

A catalog names each text with a key. Some formats carry the original next to the translation, some have a form for each
number. Expressions that a program fills in, such as `{count}` or `%s`, are recognized but never evaluated.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
import html
import re

from .structured import PARSERS, Malformed, Node, join, parse, unescape
from .text import Text, squash
from .xml import Xml, parse_xml

CATEGORIES = ("zero", "one", "two", "few", "many", "other")
_SUFFIX = re.compile(r"(.+?)[._#](zero|one|two|few|many|other)")
_BESIDE = {"description", "comment", "context", "hash", "leftdelim", "rightdelim", "meaning", "note"}
# Categories that the Unicode plural rules (version 46) give a language beside `other`. Fractions alone do not count.
_FORMS = {"zero one two few many": "ar ars cy", "one two few many": "br ga mt gv", "one two few": "gd sl dsb hsb", "one few many": "be lt pl ru uk", "one few": "bs cs hr mo ro sh sk sr", "one two": "he iw sat se smj",
          "zero one": "lv prg lag ksh", "": "bo dz id ig ii ja jv ko km lo ms my nqo sah ses sg su th to vi wo yo yue zh"}
_KNOWN = {tag: tuple(x for x in names.split()) + ("other",) for names, tags in _FORMS.items() for tag in tags.split()}


@dataclass(frozen=True)
class Message:
    """One text. `forms` holds its variants by the number they are for, `source` what the file says it was translated from."""

    key: str
    text: str
    line: int
    forms: tuple[tuple[str, str], ...] = ()
    source: tuple[tuple[str, str], ...] = ()
    state: str = ""  # why the file itself calls it unfinished

    @property
    def own(self) -> Message:
        """The message as an original. A template only holds what it is translated from."""
        if self.text.strip() or not self.source:
            return self
        return replace(self, text=self.source[-1][1], forms=self.source if len(self.source) > 1 else ())


@dataclass
class Messages:
    items: dict[str, Message] = field(default_factory=dict)
    language: str = ""  # what the file says about itself
    forms: int = 0  # how many variants the file promises for a counted text
    twice: list[Message] = field(default_factory=list)  # further texts with a key that is taken

    def add(self, message: Message) -> None:
        if message.key in self.items:
            self.twice.append(message)
        else:
            self.items[message.key] = message

    def texts(self) -> Iterator[tuple[str, str]]:
        """Every text that a reader can meet. An untranslated one is shown in the original."""
        for item in (x for m in self.items.values() for x in spread(m.own)):
            yield from ((f"{item.key}.{name}", text) for name, text in item.forms) if item.forms else [(item.key, item.text)]


def categories(tag: str) -> tuple[str, ...]:
    """The forms that a counted text needs in a language."""
    return _KNOWN.get(tag.partition("-")[0].partition("_")[0].casefold(), ("one", "other"))


# Data files ---------------------------------------------------------------------------------------------------

def _data(text: Text, media_type: str, tag: str) -> Messages:
    root = parse(text.text, media_type)
    found, line = Messages(), lambda node: text.line_of(node.start)
    if root.kind != "map":
        raise Malformed("expected texts with keys")
    names = [n for n in root.members if not n.startswith("@")]
    if len(names) == 1 and _same(names[0], tag) and root.members[names[0]].kind == "map":
        found.language, root = names[0], root.members[names[0]]
    for name in ("@@locale", "@locale"):
        if name in root.members and isinstance(root.members[name].value, str):
            found.language = root.members[name].value

    def forms(node: Node) -> tuple[tuple[str, str], ...]:
        plain = {k: v.value for k, v in node.members.items() if k in CATEGORIES and isinstance(v.value, str)}
        return tuple((c, plain[c]) for c in CATEGORIES if c in plain) if "other" in plain and len(plain) + sum(k in _BESIDE for k in node.members) == len(node.members) else ()

    def walk(node: Node, prefix: str) -> None:
        if node.kind == "list":
            for index, child in enumerate(node.items):
                walk(child, f"{prefix}[{index}]")
        elif node.kind == "map":
            inner = node.members.get("message")
            if inner is not None and isinstance(inner.value, str) and set(node.members) <= {"message", "description", "placeholders"}:
                found.add(Message(prefix, inner.value, line(inner)))  # Texts of a browser extension.
            elif variants := forms(node):
                found.add(Message(prefix, dict(variants)["other"], line(node), variants if len(variants) > 1 else ()))
            else:
                _members(node, prefix)
        elif isinstance(node.value, str):
            found.add(Message(prefix, node.value, line(node)))

    def _members(node: Node, prefix: str) -> None:
        groups: dict[str, dict[str, Node]] = {}
        for name, child in node.members.items():
            if (parts := _SUFFIX.fullmatch(name)) and isinstance(child.value, str):
                groups.setdefault(parts[1], {})[parts[2]] = child
        whole = {base for base, variants in groups.items() if "other" in variants and len(variants) > 1}
        for name, child in node.members.items():
            parts = _SUFFIX.fullmatch(name)
            if name.startswith("@") and (name.startswith("@@") or name[1:] in node.members or child.kind == "map"):
                continue  # Remarks for translators.
            if parts and parts[1] in whole and parts[2] in groups[parts[1]]:
                variants = groups[parts[1]]
                if child is next(iter(variants.values())):
                    found.add(Message(join(prefix, parts[1]).replace('"', ""), str(variants["other"].value), line(child), tuple((c, str(variants[c].value)) for c in CATEGORIES if c in variants)))
                continue
            walk(child, join(prefix, name).replace('"', ""))
    walk(root, "")
    return found


def _same(name: str, tag: str) -> bool:
    return name.replace("_", "-").casefold() == tag.replace("_", "-").casefold() or name.casefold() == tag.partition("-")[0].casefold()


# String tables ------------------------------------------------------------------------------------------------

_PO = re.compile(r"\s*(?:(msgctxt|msgid_plural|msgid|msgstr)(?:\[(\d+)\])?\s*)?\"((?:[^\"\\]|\\.)*)\"\s*")


def _gettext(text: Text, _: str) -> Messages:
    """`msgid` is the original. A template has empty translations."""
    found, entry, last, marks, start = Messages(), {}, "", set(), 0

    def close() -> None:
        nonlocal entry, last, marks
        if "msgid" in entry:
            key = f"{entry['msgid']} ({entry['msgctxt']})" if "msgctxt" in entry else entry["msgid"]
            variants = [(int(k[7:-1]), v) for k, v in entry.items() if k.startswith("msgstr[")]
            state = "fuzzy" if "fuzzy" in marks else ""
            if not entry["msgid"] and "msgctxt" not in entry:
                header = dict(x.split(":", 1) for x in entry.get("msgstr", "").split("\n") if ":" in x)
                found.language = header.get("Language", "").strip()
                if number := re.search(r"nplurals\s*=\s*(\d+)", header.get("Plural-Forms", "")):
                    found.forms = int(number[1])
            elif variants:
                forms = tuple((str(n), v) for n, v in sorted(variants))
                found.add(Message(key, next((v for _, v in reversed(forms) if v.strip()), ""), start, forms, (("one", entry["msgid"]), ("other", entry.get("msgid_plural", ""))), state))
            else:
                found.add(Message(key, entry.get("msgstr", ""), start, (), (("other", entry["msgid"]),), state))
        entry, last, marks = {}, "", set()

    for number in range(1, text.line_count + 1):
        line = text.line(number)
        if line.lstrip().startswith("#"):
            if "msgstr" in entry or "msgstr[0]" in entry:
                close()
            if line.lstrip().startswith("#,"):
                marks |= {x.strip() for x in line.lstrip()[2:].split(",")}
            continue
        if not line.strip():
            continue
        parts = _PO.fullmatch(line)
        if parts is None:
            raise Malformed("expected msgid or msgstr with a quoted text", text.starts[number - 1])
        name = f"{parts[1]}[{parts[2]}]" if parts[2] else parts[1]
        if name in ("msgctxt", "msgid") and ("msgstr" in entry or "msgstr[0]" in entry or name in entry):
            close()
        if name:
            if not entry:
                start = number
            entry[name], last = "", name
        elif not last:
            raise Malformed("a text without a name", text.starts[number - 1])
        entry[last] += unescape(parts[3])
    close()
    return found


_PAIR = re.compile(r"\s*(?:/\*.*?\*/|//[^\n]*|(?:\"((?:[^\"\\]|\\.)*)\"|([\w.-]+))\s*=\s*\"((?:[^\"\\]|\\.)*)\"\s*;)", re.S)


def _apple(text: Text, _: str) -> Messages:
    found, at, source = Messages(), 0, text.text
    while at < len(source.rstrip()):
        parts = _PAIR.match(source, at)
        if parts is None:
            raise Malformed("expected \"key\" = \"text\";", at)
        if parts[3] is not None:
            name = unescape(parts[1]) if parts[1] is not None else parts[2]
            found.add(Message(name, unescape(parts[3]), text.line_of(parts.start(3))))
        at = parts.end()
    return found


# XML ----------------------------------------------------------------------------------------------------------

def _inner(node: Xml) -> str:
    """Text with its inline elements as they are written."""
    found = []
    for part in node.content:
        if isinstance(part, str):
            found.append(part)
        else:
            name = part.tag + "".join(f' {k}="{v}"' for k, v in sorted(part.attrs.items()) if k in ("id", "name", "href", "example"))
            found.append(f"<{name}>{_inner(part)}</{part.tag}>" if part.content else f"<{name}/>")
    return "".join(found)


_OPEN = {"new", "initial", "needs-translation", "needs-l10n", "needs-adaptation", "needs-review-translation", "needs-review-l10n", "needs-review-adaptation"}


def _xliff(root: Xml, _: str) -> Messages:
    found = Messages(language=root.attrs.get("trgLang", ""))
    for file in root.all("file"):
        found.language = found.language or file.attrs.get("target-language", "")
        for unit in file.walk():
            if unit.tag not in ("trans-unit", "unit") or unit.attrs.get("translate") == "no":
                continue
            parts = [s for s in unit.children if s.tag == "segment"] or [unit]
            source, target = (" ".join(_inner(x) for s in parts if (x := s.first(name)) is not None) for name in ("source", "target"))
            states = {x.attrs.get("state", "") for s in parts for x in (s, s.first("target")) if x is not None} & _OPEN
            name = unit.attrs.get("resname") or unit.attrs.get("id") or unit.attrs.get("name") or source
            found.add(Message(name, target, unit.line, (), (("other", source),), min(states, default="")))
    return found


def _android(root: Xml, _: str) -> Messages:
    def value(node: Xml) -> str:
        text = squash(_inner(node))
        text = text[1:-1] if len(text) > 1 and text[0] == text[-1] == '"' else text
        return re.sub(r"</?g\b[^>]*>", "", unescape(text))
    found = Messages()
    for node in root.children:
        name = node.attrs.get("name", "")
        if node.attrs.get("translatable") == "false":
            continue
        if node.tag == "string" and not node.text.strip().startswith("@"):
            found.add(Message(name, value(node), node.line))
        elif node.tag == "plurals":
            variants = {x.attrs.get("quantity", "other"): value(x) for x in node.children if x.tag == "item"}
            found.add(Message(name, variants.get("other", ""), node.line, tuple((c, variants[c]) for c in CATEGORIES if c in variants)))
        elif node.tag == "string-array":
            for index, item in enumerate(x for x in node.children if x.tag == "item"):
                found.add(Message(f"{name}[{index}]", value(item), item.line))
    return found


def _resx(root: Xml, _: str) -> Messages:
    found = Messages()
    for node in root.children:
        if node.tag == "data" and not node.attrs.keys() & {"type", "mimetype"} and (inner := node.first("value")) is not None:
            found.add(Message(node.attrs.get("name", ""), inner.text, node.line))
    return found


_ROOTS: dict[str, Callable[[Xml, str], Messages]] = {"xliff": _xliff, "resources": _android, "root": _resx}
_NAMES: dict[str, Callable[[Text, str], Messages]] = {".po": _gettext, ".pot": _gettext, ".strings": _apple}
_TREES = (".xlf", ".xliff", ".resx", ".xml")


def is_catalog(path: str, media_type: str | None) -> bool:
    """Whether a file can hold texts by key. Its content decides whether it does."""
    return media_type in PARSERS or path.casefold().endswith((*_NAMES, *_TREES, ".arb"))


def read_messages(data: bytes, path: str, media_type: str | None, tag: str) -> Messages:
    """`tag` is the language that the file should have. Some formats name it as the first key."""
    name = path.casefold()
    if name.endswith(_TREES):
        root = parse_xml(data)
        if root.tag not in _ROOTS:
            raise Malformed(f"{path} has no known format for texts, its first element is {root.tag}")
        return _ROOTS[root.tag](root, tag)
    text = Text(data)
    reader = next((f for end, f in _NAMES.items() if name.endswith(end)), None)
    if reader is not None:
        return reader(text, tag)
    kind = "application/json" if name.endswith(".arb") else media_type
    if kind not in PARSERS:
        raise Malformed(f"{path} has no known format for texts")
    return _data(text, kind, tag)


# Expressions --------------------------------------------------------------------------------------------------

_FILLED = re.compile(
    r"%(?P<win>\d+)(?:!(?P<winkind>[^!]*)!)?(?![\d$])|%(?P<at>\d+)\$[-+#0]*(?:\d+|\*)?(?:\.\d+)?(?:hh?|ll?|[qLjzt])?(?P<sort>[@bcdeEfFgGiosSuxXpaA])|(?<!\d)%(?P<caps>[A-Z][A-Z0-9_]{2,})%?|(?<!\d)%(?P<wrapped>[A-Za-z][\w-]+)%"
    r"|(?<!\d)%[-+#0]*(?:\d+|\*)?(?:\.\d+)?(?:hh?|ll?|[qLjzt])?(?P<kind>[@bcdeEfFgGiosSuxXpaA])(?![A-Za-z]{3})|%\((?P<py>\w+)\)[-+#0]*(?:\d+)?(?:\.\d+)?[a-zA-Z]|%[{<](?P<ruby>\w+)[}>]"
    r"|\{\{-?\s*(?P<double>[\w.$-]+)[^{}]*\}\}|\$\{(?P<js>[\w.]+)\}|\$t\((?P<nested>[^)]*)\)|\$(?P<chrome>[A-Za-z_]\w*)\$|(?<![\w$])\$(?P<number>\d)(?!\d*[.,]?\d)|@:\(?(?P<vue>[\w.]+)\)?|\{(?P<single>[\w.]*)(?:[:!,][^{}]*)?\}")
_TAG = re.compile(r"<(/?)([A-Za-z][\w-]*|\d+)((?:\s[^<>]*)?)(/?)>")


@dataclass(frozen=True)
class Slot:
    """Something that a program fills in. `kind` says how, if the format tells."""

    name: str
    kind: str = ""
    start: int = 0
    end: int = 0


def slots(text: str) -> list[Slot]:
    """Expressions in their order. Those without a name or number are counted, because the order gives them their value."""
    found, count = [], 0
    for m in _FILLED.finditer(text.replace("%%", "\0\0")):
        if m["win"]:
            name, kind = m["win"], m["winkind"] or ""
        elif m["kind"] or m["sort"]:
            count += m["at"] is None
            kind = m["kind"] or m["sort"]
            name, kind = m["at"] or str(count), {"i": "d", "u": "d", "S": "s"}.get(kind, kind)
        elif m["single"] is not None:
            count += not m["single"]
            name, kind = m["single"] or str(count), ""
        else:
            name, kind = next(m[k] for k in ("py", "ruby", "double", "js", "nested", "chrome", "number", "vue", "caps", "wrapped") if m[k] is not None), ""
        found.append(Slot(name, kind, *m.span()))
    return found


def bare(text: str) -> str:
    """The words of a text. Expressions leave a mark, elements and access keys nothing."""
    for slot in reversed(slots(text)):
        text = f"{text[:slot.start]}\ufffc{text[slot.end:]}"
    text = html.unescape(_TAG.sub(" ", text)).replace("%%", "%")
    return squash(re.sub(r"\(&\w\)|&(?=\w)|(?<!\w)_(?=\w)", "", text))


def markup(text: str) -> list[str]:
    """Elements of a text by name, without their attributes."""
    return [f"{m[1]}{m[2].lower()}" for m in _TAG.finditer(text) if not m[4] or m[2].isdigit()]


def choices(text: str) -> list[tuple[str, str, dict[str, str]]]:
    """Variants inside a text, such as `{count, plural, one {# file} other {# files}}`, as name, kind and texts."""
    found = []
    for m in re.finditer(r"\{\s*([\w.]+)\s*,\s*(plural|selectordinal|select)\s*,", text):
        at, options = m.end(), {}
        while part := re.compile(r"\s*(?:offset:\d+\s*)?(=\d+|[\w-]+)\s*\{").match(text, at):
            depth, at = 1, part.end()
            while at < len(text) and depth:
                depth += {"{": 1, "}": -1}.get(text[at], 0)
                at += 1
            if depth:
                raise Malformed("a variant has no end", m.start())
            options[part[1]] = text[part.end():at - 1]
        end = re.compile(r"\s*\}").match(text, at)
        if not options or end is None:
            raise Malformed("variants without an end", m.start())
        found.append((m[1], m[2], options))
    return found


def spread(message: Message) -> list[Message]:
    """A text with variants inside as one text for each of them. The variants of the first expression are its forms."""
    try:
        inner = choices(message.text)
    except Malformed:
        return [message]
    if not inner:
        return [message]
    name, kind, options = inner[0]
    start = re.search(r"\{\s*" + re.escape(name) + r"\s*,\s*" + kind + r"\s*,", message.text)
    depth, at = 1, start.end()
    while depth:
        depth += {"{": 1, "}": -1}.get(message.text[at], 0)
        at += 1
    before, after = message.text[:start.start()], message.text[at:]
    variants = {k: before + (v.replace("#", f"{{{name}}}") if kind != "select" else v) + after for k, v in options.items()}
    if kind == "select":
        return [x for option, text in variants.items() for x in spread(replace(message, key=f"{message.key}[{option}]", text=text))]
    return [replace(message, text=variants.get("other", next(iter(variants.values()))), forms=tuple(variants.items()))]
