"""The small fields beside a verdict: which page has to change, how grave a mistake is, its cause, and the line of a quotation. However somebody writes them, none of them costs a verdict. What could not be understood is told in a note."""
from __future__ import annotations

from collections.abc import Collection, Mapping
import re
from typing import Any

from ..domain import records as r

File = tuple[str, str]
CAUSE, SHOWN = 300, 60  # characters of a cause that are kept, and of a value that a note repeats
READ = 1000  # characters of a value that are looked at
UNCLEAR = "Medium"  # how grave a mistake is, if nobody said it
WORDS = ("page", "other", "rule", "code", "none")
_NOT = re.compile(r"(?i)\b(?:not|nor|except|without)\s+(?:the\s+)?(?:page\s+|file\s+)?(?!only\b)\w+")
_LETTERS = re.compile(r"(?<!\w)(?:[A-Z]{1,26}|P\d{1,4})(?!\w)")
_HEADED = re.compile(r"(?:-+ ?)?(?:[Pp]age )?[\[(]?([A-Za-z]|[Pp]\d{1,4})[\])]?(?: ?[:=|.–—-] ?| )\(?(.+?)\)?")  # A: guide/returns.md
_ALL = re.compile(r"(?i)\b(?:both|all|each|every)\b")
_MEANT = (("other", r"\bother\b"), ("page", r"\bpages?\b"), ("rule", r"\b(?:rules?|policy)\b"), ("code", r"\b(?:code|settings?|program)\b"), ("none", r"\b(?:none|nobody|nothing|unknown|unclear)\b"))


def told(value: Any) -> str:
    """A value that was not understood, short enough for a sentence. Half of a sign cannot be kept."""
    try:
        said = value if isinstance(value, str) else repr(value)
    except RecursionError:
        said = "a deep list"
    said = " ".join(said[:READ].split()).encode("utf-8", "replace").decode("utf-8")
    return f"'{said if len(said) <= SHOWN else said[:SHOWN - 1] + '…'}'"


def page(name: str, letters: Mapping[str, File]) -> File | None:
    """A page by its letter, by SOURCE/PATH, or as `A: SOURCE/PATH`, if this page has this letter."""
    name = " ".join(name.replace("\\", "/").split())
    if (found := letters.get(name.upper())) is not None:
        return found
    if (found := next((f for f in letters.values() if "/".join(f) == name), None)) is not None:
        return found
    both = _HEADED.fullmatch(name)
    file = letters.get(both[1].upper()) if both else None
    return file if file is not None and both[2].removeprefix("./") in ("/".join(file), file[1]) else None


def pages(value: Any, letters: Mapping[str, File]) -> tuple[frozenset[File], str, bool]:
    """The pages that somebody names with their letters or names, or else one of WORDS. And whether anything was understood."""
    if value is None:
        return frozenset(), "none", True
    if isinstance(value, Mapping):
        value = list(value.values())
    if isinstance(value, (list, tuple)):
        found = [pages(x, letters) if x is None or isinstance(x, str) else (frozenset(), "none", False) for x in value[:50]]
        files = frozenset().union(*(f for f, _, _ in found))
        return files, "" if files else next((w for _, w, _ in found if w != "none"), "none"), bool(files) or all(clear for _, _, clear in found)
    if not isinstance(value, str):
        return frozenset(), "none", False
    text = " ".join(value[:READ].replace("\\", "/").split())
    if (word := text.casefold().strip(" .")) in ("", *WORDS):
        return frozenset(), word or "none", True
    files, text = _named(_NOT.sub(" ", text), letters)
    text = re.sub(r"\bA(?=\s+(?:rule|setting|code)\b)", " ", text.replace("_", " "))  # The article and no letter.
    said = _LETTERS.findall(text)
    if not said and not files and all(x in ("and", "or", "page", "pages", "&") or set(x) <= {k.lower() for k in letters if len(k) == 1} for x in re.findall(r"\w+|&", text)):
        said = [x.upper() for x in re.findall(r"\w+", text) if x not in ("and", "or", "page", "pages")]
    for x in said:
        files |= {letters[x]} if x in letters else {letters[c] for c in x} if len(set(x)) == len(x) and set(x) <= letters.keys() else set()
    if files:
        return frozenset(files), "", True
    if _ALL.search(text):
        return frozenset(letters.values()), "", True
    word = next((w for w, form in _MEANT if re.search(form, text, re.IGNORECASE)), "")
    return frozenset(), word or "none", bool(word)


def _named(text: str, letters: Mapping[str, File]) -> tuple[set[File], str]:
    """Pages by SOURCE/PATH, by their path, or by the bare name if only one page has it. And the text without these names."""
    found: set[File] = set()
    for form in (lambda f: "/".join(f), lambda f: f[1], lambda f: f[1].rpartition("/")[2]):
        by: dict[str, set[File]] = {}
        for f in letters.values():
            by.setdefault(form(f), set()).add(f)
        for name in sorted((n for n, files in by.items() if len(files) == 1), key=len, reverse=True):
            text, times = re.subn(rf"(?<![\w./-]){re.escape(name)}(?![\w/-]|\.\w)", " ", text)
            found |= by[name] if times else set()
    return found, text


def severity(value: Any) -> tuple[str, str]:
    """One of the four, the gravest that is named, and a note if none is."""
    said = " ".join(re.findall(r"\w+", value[:READ])).casefold() if isinstance(value, str) else ""
    if found := next((s for s in r.SEVERITIES if re.search(rf"\b{s.casefold()}\b", said)), None):
        return found, ""
    return UNCLEAR, f"severity was {'left out' if value in (None, '') else told(value)}, so {UNCLEAR} is stored"


def cause(value: Any) -> tuple[str, str]:
    if isinstance(value, (list, tuple)) and all(isinstance(x, str) for x in value):
        value = ", ".join(value)
    if value is None or isinstance(value, str):
        said = " ".join((value or "").split()).encode("utf-8", "replace").decode("utf-8")
        return (said, "") if len(said) <= CAUSE else (said[:CAUSE - 1] + "…", f"cause had more than {CAUSE} characters and was cut")
    return "", f"cause {told(value)} is no text, so none is stored"


def line(value: Any) -> tuple[int | None, str]:
    """The number of a line, also out of `12-14` or `line 12`. 0 is no line."""
    if value is None or type(value) is int and value == 0:
        return None, ""
    if type(value) is int and value > 0:
        return value, ""
    found = re.search(r"(?<![\d.-])\d{1,9}", str(value)[:READ]) if isinstance(value, (str, float)) else None
    if found and int(found[0]) > 0:
        return int(found[0]), ""
    return None, f"line {told(value)} is no line number, so it was left out"


def tidied(row: Mapping[str, Any], wrong: bool) -> tuple[dict[str, Any], list[str]]:
    """An entry in which severity, cause and every line can be stored. If nothing is wrong, nothing is grave and nothing has to change."""
    result, notes = dict(row), []
    if wrong:
        result["severity"], note = severity(row.get("severity"))
        notes.append(note)
    else:
        result.pop("severity", None)
        result.pop("change", None)
    if "cause" in row:
        result["cause"], note = cause(row["cause"])
        notes.append(note)
    if isinstance(row.get("proof"), list):
        result["proof"] = []
        for x in row["proof"]:
            if isinstance(x, Mapping) and "line" in x:
                number, note = line(x["line"])
                notes.append(note)
                x = {**{k: v for k, v in x.items() if k != "line"}, **({"line": number} if number else {})}
            result["proof"].append(x)
    return result, [x for x in dict.fromkeys(notes) if x]


def letters_of(files: Collection[File], letters: Mapping[str, File]) -> str:
    return ", ".join(k for k, f in letters.items() if f in files)
