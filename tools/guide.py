"""Guides are pages with commands and their real output. The tests play all of them, and a release plays the first one with the installed program."""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
import re

BLOCK = re.compile(r"^```(\w+)\n(.*?)^```\n", re.M | re.S)
# What another day or another run changes: dates of captures, baselines and approvals, and digests over them.
DAILY = {r"(?m)(?<=the capture of )[\d-]{10}|(?<= since )[\d-]{10}(?=, 0 days)|(?<=^since )[\d-]{10}|(?<= by )(\w+ on )[\d-]{10}": r"\g<1>2027-07-01", r"(?<= USD until )[\d-]{10}": "2027-08-31", r"(?m)^[\d-]{10}T[\d:]{8}Z(?=  )|(?<=  known until )[\d-]{10}T[\d:]{8}Z|(?<=  listed )[\d-]{10}T[\d:]{8}Z|(?<=  made )[\d-]{10}T[\d:]{8}Z": "2027-07-01T09:00:00Z", r"(?m)^(manifest +)[0-9a-f]{64}": r"\g<1>" + "e0b9" * 16}
FROZEN = ("5a1f386ccfcd045bea6e1dca", "91c07d35be2246f8a03d61b2", "d84b20f6715a9cce3f0e7a18", "2e6f9b1047cd83a5f1b2906c")  # stand for the baselines of a page, in their order


def edit(root: Path, block: str) -> None:
    """For each file apply `--- old`, an optional `+++ new`, and single replaced lines."""
    if len(files := re.split(r"(?m)^(?=--- )", block)) > 2:
        for part in files[1:]:
            edit(root, part)
        return
    lines = block.splitlines()
    path = root / next(x[4:] for x in lines if x.startswith("--- "))
    target = root / next((x[4:] for x in lines if x.startswith("+++ ")), str(path.relative_to(root)))
    old = "\n".join(x[1:] for x in lines if x.startswith("-") and not x.startswith("---"))
    new = "\n".join(x[1:] for x in lines if x.startswith("+") and not x.startswith("+++"))
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, block
    path.unlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


def slashes(shown: str) -> str:
    """The first guide names a folder beside the sample, and Windows writes its path in another way."""
    return shown.replace("..\\", "../").replace("my-check\\", "my-check/")


def daily(shown: str) -> str:
    """Dates of today as those of the page."""
    for pattern, steady in DAILY.items():
        shown = re.sub(pattern, steady, shown)
    return shown


def baselines(shown: str, known: dict[str, str]) -> str:
    """The name of a frozen state depends on the time. The pages show a fixed one for the first, the second and so on."""
    return re.sub(r"(?<=baseline:)[0-9a-f]{24}", lambda m: known.setdefault(m[0], FROZEN[min(len(known), len(FROZEN) - 1)]), shown)


def steps(page: str) -> Iterator[tuple[str, str]]:
    """The blocks that a reader acts on, in their order."""
    for block in BLOCK.finditer(page):
        if block[1] in ("sh", "console", "diff"):
            yield block[1], block[2]
