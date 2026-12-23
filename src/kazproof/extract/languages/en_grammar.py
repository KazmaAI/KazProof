"""Agreement in English: counted nouns with their number, and pronouns with the gender of a name. Only certain cases are reported."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
import re

from . import Slip

_NOUNS = """day week month year hour minute second file folder user project page row column member time character dollar pound euro request message seat guest device
    record attempt item step language image report team link invoice customer employee account type word option error server group comment notification result app""".split()
_SINGLE = {f"{n}s": n for n in _NOUNS} | {"copies": "copy", "people": "person", "children": "child"}
_PLURAL = {b: a for a, b in _SINGLE.items()}
_NUMBERED = r"(?:step|version|page|chapter|section|table|figure|tier|level|phase|day|week|month|year|type|no\.|number|part|layer|stage|port|line|room|item|option|case|#|\w*[A-Z]\w*)$"
_COUNT = re.compile(r"(?<![\w.,:/$€£#-])(\d[\d,]*)\s+([a-z]+)(?![\w'\u2019-])")
_BEHIND = re.compile(r"\s*(?:$|[.,;:!?)]|(?:and|or|after|before|until|from|to|in|on|at|if|when|for|per|by|is|are|was|were|has|have|with|without|ago|later|long|old)\b)")
_PRONOUNS = {"feminine": "she", "masculine": "he", "neuter": "it"}
_PEOPLE = re.compile(r"\b(?:administrators?|admins?|owners?|users?|members?|customers?|employees?|managers?|guests?|person|people|who)\b", re.I)


def check(text: str, names: Iterable[tuple[str, str]] = ()) -> Iterator[Slip]:
    """Places in the text with the words that would agree. `names` come with their gender."""
    for found in _COUNT.finditer(text):
        size, noun = int(found[1].replace(",", "")), found[2]
        if re.search(_NUMBERED, text[:found.start()].rstrip()):
            continue
        if size == 1 and noun in _SINGLE and noun != "people":
            yield found.start(), found.end(), f"{found[1]} {_SINGLE[noun]}"
        elif size != 1 and noun in _PLURAL and _BEHIND.match(text, found.end()):  # `a 30 day trial` is common.
            yield found.start(), found.end(), f"{found[1]} {_PLURAL[noun]}"
    for name, gender in names:
        if gender not in _PRONOUNS:
            continue
        for found in re.finditer(rf"(?:^|(?<=[.!?]\s)){re.escape(name)}\b([^.!?]*)[.!?]\s+(She|He|It)\b", text):
            if found[2].lower() != _PRONOUNS[gender] and not _PEOPLE.search(found[1]):
                yield found.start(2), found.end(2), _PRONOUNS[gender].title()
