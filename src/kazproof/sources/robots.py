"""The rules that a site publishes for programs, as RFC 9309 describes them."""
from __future__ import annotations

from dataclasses import dataclass
import re
from urllib.parse import quote, unquote_to_bytes

NAME = "kazproof"
LIMIT = 500 * 1024


@dataclass(frozen=True)
class Robots:
    rules: tuple[tuple[bool, str], ...] = ()  # whether it allows, and the pattern
    sitemaps: tuple[str, ...] = ()

    def allows(self, path: str) -> bool:
        """The longest pattern decides. If two are equally long, the one that allows does."""
        if path == "/robots.txt":
            return True
        path = _plain(path)
        fitting = [(len(pattern), allow) for allow, pattern in self.rules if pattern and _matches(pattern, path)]
        return max(fitting, default=(0, True))[1]


EVERYTHING = Robots()
NOTHING = Robots(((False, "/"),))


def _plain(path: str) -> str:
    """One spelling for each address. An encoded slash stays encoded, since it separates nothing."""
    parts = re.split("(%2[fF])", path)
    return "".join("%2F" if n % 2 else quote(unquote_to_bytes(x), safe="/!$&'()*+,;=:@~?") for n, x in enumerate(parts))


def _matches(pattern: str, path: str) -> bool:
    """`*` stands for anything and `$` at the end for the end. The parts are found one after the other, so no pattern can take long."""
    end = pattern.endswith("$")
    parts = (pattern[:-1] if end else pattern).split("*")
    if not path.startswith(parts[0]):
        return False
    at = len(parts[0])
    for part in parts[1:-1] if end else parts[1:]:
        if (found := path.find(part, at)) < 0:
            return False
        at = found + len(part)
    if not end:
        return True
    return at == len(path) if len(parts) == 1 else len(path) - len(parts[-1]) >= at and path.endswith(parts[-1])


def parse_robots(data: bytes) -> Robots:
    groups: list[tuple[set[str], list[tuple[bool, str]]]] = []
    sitemaps, open_ = [], False
    for line in re.split(r"\r\n|\r|\n", data[:LIMIT].decode("utf-8-sig", "replace")):
        name, sep, value = line.partition("#")[0].partition(":")
        name, value = name.strip().casefold(), value.strip()
        if not sep:
            continue
        if name == "user-agent":
            if not open_:
                groups.append((set(), []))
            groups[-1][0].add(value.casefold())
            open_ = True
        elif name in ("allow", "disallow"):
            open_ = False
            if groups:
                groups[-1][1].append((name == "allow", _plain(value)))
        elif name == "sitemap" and value:
            sitemaps.append(value)
    mine = [rules for agents, rules in groups if any(re.fullmatch(rf"{NAME}(?:[^a-z_-].*)?", a) for a in agents)]
    chosen = mine or [rules for agents, rules in groups if "*" in agents]
    return Robots(tuple(x for rules in chosen for x in rules), tuple(dict.fromkeys(sitemaps)))
