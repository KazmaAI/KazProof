"""Find the programs that this one starts. The working folder is never searched, because it can be the project under review."""
from __future__ import annotations

import os
import sys


def find(name: str) -> str | None:
    """The whole path of a program in one of the absolute folders of PATH. Windows alone would look into the working folder first."""
    file = f"{name}.exe" if sys.platform == "win32" else name
    for folder in os.get_exec_path():
        path = os.path.join(folder, file)
        if os.path.isabs(folder) and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def of_windows(name: str) -> str:
    """A program that belongs to Windows itself."""
    return os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", f"{name}.exe")
