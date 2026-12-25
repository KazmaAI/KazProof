"""Puts an invented program in the place of the AI programs of this computer, so that no test finds or starts a real one."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any
from unittest.mock import patch

from kazproof.assist import installed, known


class Pretending:
    """For a TestCase. `found` names the programs that this computer has."""

    found: tuple[str, ...] = ("claude", "grok")

    def pretend(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.programs = Path(temp.name).resolve()
        for name in known.BY_NAME:
            (self.programs / name).mkdir()
            shutil.copy(Path(__file__).with_name("pretender.py"), self.place(name))
            self.behave(name)
        for target in (patch.object(known.Known, "find", lambda one: str(self.place(one.name)) if one.name in self.found else None), patch.object(installed, "begin", lambda path: [sys.executable, path])):
            target.start()
            self.addCleanup(target.stop)

    def place(self, name: str) -> Path:
        return self.programs / name / "program.py"

    def behave(self, name: str, how: str = "") -> None:
        (self.programs / name / "mode").write_text(f"{name} {how}", encoding="utf-8")

    def starts(self, name: str) -> list[dict[str, Any]]:
        """What it was given each time, the first one first."""
        return sorted((json.loads(x.read_text(encoding="utf-8")) for x in (self.programs / name).glob("seen-*.json")), key=lambda x: x["at"])
