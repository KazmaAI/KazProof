"""Take out what must not leave this computer. Equal texts get equal names, so that statements can still be compared."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import replace
import html
import math
import re
from typing import Any

from .contract import Reply

VERSION = 2
_NAME = re.compile(r"\[(?:SECRET|EMAIL|PATH|HOST|WORD)-[0-9]+\]")
# The first group is what is taken out, or the whole match if there is none. What a pattern starts with has a limit, because it is tried at every sign of a long line.
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple((kind, re.compile(pattern)) for kind, pattern in (
    ("SECRET", r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"),
    ("SECRET", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("SECRET", r"\bgh[opsru]_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{22,}\b|\bglpat-[A-Za-z0-9_-]{20,}"),
    ("SECRET", r"\bxox[a-z]-[A-Za-z0-9-]{10,}|\bsk-[A-Za-z0-9_-]{16,}|\bAIza[0-9A-Za-z_-]{30,}"),
    ("SECRET", r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"),
    ("SECRET", r"(?i:\b(?:bearer|basic)\s+)([A-Za-z0-9._~+/-]{16,}=*)"),
    ("SECRET", r"://[^/\s:@]*:([^/\s@]+)@"),
    ("SECRET", r"(?i:(?:password|passwd|passphrase|secret|token|credential|api[ _-]?key|access[ _-]?key|private[ _-]?key|كلمة المرور|كلمة السر)[\w-]{0,60}[\"']?\s*(?:[:=]|=>)\s*[\"']?)((?=[^\s\"',;]*[0-9])(?=[^\s\"',;]*[A-Za-z])[^\s\"',;]{6,})"),
    ("EMAIL", r"[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+"),
    ("PATH", r"(?i:\b[a-z]:[\\/]users[\\/])[^\s\"'<>|]+"),
    ("PATH", r"(?<![\w.])/(?:home|Users|root)/[^\s\"'<>|]+"),
    ("PATH", r"(?<!\S)\\\\[\w.$-]+\\[^\s\"'<>|]+"),
    ("HOST", r"\b(?:10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2})\b"),
    ("HOST", r"(?i)\b[a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63}){0,9}\.(?:local|internal|intranet|corp|lan)\b"),
))
_RANDOM = re.compile(r"[A-Za-z0-9+/_-]{32,}={0,2}")


def _random(text: str) -> bool:
    """Whether a long word looks like a key. A digest in one alphabet of sixteen signs does not."""
    if not all(re.search(p, text) for p in ("[a-z]", "[A-Z]", "[0-9]")):
        return False
    shares = [n / len(text) for n in Counter(text).values()]
    return -sum(p * math.log2(p) for p in shares) > 4.0


class Redactor:
    """One per request. It keeps the private texts here and can put them back into an answer."""

    def __init__(self, words: Iterable[str] = (), taken: Iterable[str] = ()):
        """`words` are named by the operator. `taken` are all texts of the request, so that no name stands for two things."""
        spelled = [r"\s+".join(map(re.escape, w.split())) for w in sorted(set(words), key=lambda w: (-len(w), w)) if w.strip()]  # A name can go on in the next line.
        self.words = re.compile("|".join(spelled), re.IGNORECASE) if spelled else None
        self.taken = {name for text in taken for name in _NAME.findall(text)}
        self.number = 0
        self.names: dict[tuple[str, str], str] = {}
        self.known: dict[str, str] = {}
        self.counts: Counter[str] = Counter()

    def _found(self, text: str) -> Iterator[tuple[int, int, str]]:
        for match in self.words.finditer(text) if self.words else ():
            yield *match.span(), "WORD"
        for kind, pattern in PATTERNS:
            for match in pattern.finditer(text):
                yield *match.span(1 if pattern.groups else 0), kind
        for match in _RANDOM.finditer(text):
            if _random(match[0]):
                yield *match.span(), "SECRET"

    def _name(self, kind: str, value: str) -> str:
        self.number += 1
        while (name := f"[{kind}-{self.number}]") in self.taken:
            self.number += 1
        self.names[kind, value] = name
        return name

    def hide(self, text: str) -> str:
        out, done = [], 0
        for start, end, kind in sorted(set(self._found(text)), key=lambda x: (x[0], x[2] == "EMAIL", -x[1], x[2])):
            if end <= done or kind == "EMAIL" and start < done:  # An address without its name is none.
                continue
            start = max(start, done)
            value = text[start:end]
            name = self.names.get((kind, value)) or self._name(kind, value)
            self.known[name] = value
            self.counts[kind.casefold()] += 1
            out += [text[done:start], name]
            done = end
        return "".join([*out, text[done:]])

    def apply(self, value: Any) -> Any:
        """Every text of a structure. The names of its members are written by KazProof."""
        if isinstance(value, str):
            return self.hide(value)
        if isinstance(value, Mapping):
            return {k: self.apply(v) for k, v in value.items()}
        return [self.apply(v) for v in value] if isinstance(value, (list, tuple)) else value

    def show(self, text: str) -> str:
        return _NAME.sub(lambda m: self.known.get(m[0], m[0]), text)


def _bare(text: str) -> str:
    """Without the ways in which JSON and HTML write a sign differently."""
    return html.unescape(re.sub(r"\\+u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text)).replace("\\", "")


def keyless(key: str, reply: Reply) -> Reply:
    """A provider that repeats the key must not bring it into the records or on the screen, however it writes it. What was used still counts."""
    if len(key) < 8 or _bare(key) not in _bare("\n".join((reply.raw.decode("utf-8", "replace"), reply.text, reply.detail, reply.model))):  # A shorter one is a word for a local server and no secret.
        return reply
    return replace(reply, status="invalid" if reply.status == "answered" else reply.status, text="", model="", detail="the answer repeated the key, so it was thrown away", raw=b"")


def texts(value: Any) -> Iterator[str]:
    """Every text in a structure."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for item in value.values():
            yield from texts(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from texts(item)
