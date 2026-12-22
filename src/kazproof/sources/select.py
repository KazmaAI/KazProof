"""Path patterns with explicit segments: `*` stays inside one directory, `**` crosses them."""
from __future__ import annotations

from functools import lru_cache
import re

from ..domain.errors import InvalidInput

# Tool and dependency directories that never hold authored documentation.
DEFAULT_EXCLUDE = (".git/**", ".hg/**", ".svn/**", "node_modules/**", "__pycache__/**", ".venv/**", ".kazproof/**")


def check(pattern: object) -> str:
    if not isinstance(pattern, str) or not pattern or "\\" in pattern or "\0" in pattern:
        raise InvalidInput("path pattern must be text with forward slashes")
    for part in pattern.split("/"):
        if part in ("", ".", "..") or ("**" in part and part != "**"):
            raise InvalidInput(f"path pattern {pattern!r} has an invalid segment")
    return pattern


@lru_cache(maxsize=4096)
def _compile(pattern: str) -> re.Pattern[str]:
    parts = check(pattern).split("/")
    out = ""
    for index, part in enumerate(parts):
        last = index == len(parts) - 1
        if part == "**":
            out += ".+" if last else "(?:[^/]+/)*"
        else:
            out += "".join("[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c) for c in part)
            out += "" if last else "/"
    return re.compile(out, re.S)


def matches(pattern: str, path: str) -> bool:
    return _compile(pattern).fullmatch(path) is not None


def first(patterns: tuple[str, ...], path: str) -> str | None:
    return next((p for p in patterns if matches(p, path)), None)


def ignored(path: str, exclude: tuple[str, ...]) -> str | None:
    """Return the rule that leaves a file out. Default rules also apply to nested directories."""
    for rule in exclude:
        if matches(rule, path):
            return rule
    for rule in DEFAULT_EXCLUDE:
        if matches(rule, path) or matches("**/" + rule, path):
            return rule
    return None


def ignored_directory(path: str, exclude: tuple[str, ...]) -> str | None:
    """Return the rule that covers a whole directory, so that it is not entered."""
    for rule in (*exclude, *DEFAULT_EXCLUDE):
        if rule.endswith("/**") and rule != "**":
            stem = rule.removesuffix("/**")
            if stem != "**" and (matches(stem, path) or rule in DEFAULT_EXCLUDE and matches("**/" + stem, path)):
                return rule
    return None
