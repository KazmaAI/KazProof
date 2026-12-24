"""The commands that stand in a prompt for an agent, and the files of a release that it could name."""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import re
import shlex

import kazproof
from kazproof.interfaces.cli import parse, parser

SOURCE = Path(kazproof.__file__).parent
PROGRAM = re.compile(r'(?:& )?(?:"\$HOME/kazproof-env/(?:Scripts/kazproof\.exe|bin/kazproof)"|"[^"]*/python[^"/]*" -P -m kazproof) ')


def lines(text: str) -> list[str]:
    """What stands between two fences, which is what a person or an agent copies."""
    found, inside = [], False
    for line in map(str.strip, text.splitlines()):
        if line == "```":
            inside = not inside
        elif inside:
            found.append(line)
    assert not inside, "a fence that nobody closes"
    return found


def commands(text: str) -> list[list[str]]:
    """The words of each command of KazProof, as a shell would hand them over."""
    return [shlex.split(x[found.end():]) for x in lines(text) if (found := PROGRAM.match(x))]


def understood(words: list[str]) -> bool:
    """Whether the program itself takes these words. An unknown command or option ends it with another code."""
    try:
        parse(parser(), words)
    except SystemExit as end:
        return end.code == 0
    return True


def release(folder: Path, *, version: str = kazproof.__version__, whole: bool = False) -> Path:
    """Files like those of `tools/release.py`. `whole` puts this program into the package, so that it can be installed."""
    from release import archive
    info = f"kazproof-{version}.dist-info/"
    held = {f"kazproof/{p.relative_to(SOURCE).as_posix()}": p.read_bytes() for p in SOURCE.rglob("*") if p.is_file() and "__pycache__" not in p.parts} if whole else {"kazproof/__init__.py": b""}
    held |= {info + "METADATA": f"Metadata-Version: 2.1\nName: kazproof\nVersion: {version}\nRequires-Python: >=3.11\n".encode(), info + "WHEEL": b"Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
             info + "entry_points.txt": b"[console_scripts]\nkazproof = kazproof.interfaces.cli:main\n"}
    rows = [f"{n},sha256={base64.urlsafe_b64encode(hashlib.sha256(d).digest()).rstrip(b'=').decode()},{len(d)}" for n, d in held.items()]
    name, data = f"kazproof-{version}-py3-none-any.whl", archive({**held, info + "RECORD": "\n".join([*rows, info + "RECORD,,", ""]).encode()}, 1_800_000_000)
    folder.mkdir(parents=True, exist_ok=True)
    about = json.dumps({"version": version, "files": {name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}}}).encode()
    (folder / name).write_bytes(data)
    (folder / "release.json").write_bytes(about)
    (folder / "SHA256SUMS").write_text(f"{hashlib.sha256(data).hexdigest()}  {name}\n{hashlib.sha256(about).hexdigest()}  release.json\n", encoding="utf-8", newline="\n")
    return folder
