"""A place that stands for another computer, and counts whoever comes. It is a pipe of this program, so nothing leaves this computer and nobody has to sign in anywhere."""
from __future__ import annotations

import ctypes
import os
import secrets
import threading
import time
import unittest


def links() -> bool:
    """Windows lets only some people make a link to a file."""
    import tempfile
    with tempfile.TemporaryDirectory() as place:
        try:
            os.symlink("x", os.path.join(place, "link"))
        except OSError:
            return False
    return True


class Away:
    def __init__(self, case: unittest.TestCase):
        from ctypes import wintypes
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateNamedPipeW.restype = wintypes.HANDLE
        self.kernel.ConnectNamedPipe.argtypes = [wintypes.HANDLE, wintypes.LPVOID]
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        name = f"kazproof-test-{secrets.token_hex(6)}"
        self.path, self.address = f"\\\\.\\pipe\\{name}", f"//./pipe/{name}"
        self.came, self.over, self.ready = 0, False, threading.Event()
        self.thread = threading.Thread(target=self._listen, daemon=True)
        self.thread.start()
        self.ready.wait(10)
        case.addCleanup(self.end)

    def _listen(self) -> None:
        while not self.over:
            pipe = self.kernel.CreateNamedPipeW(self.path, 3, 0, 255, 512, 512, 0, None)
            self.ready.set()
            self.kernel.ConnectNamedPipe(pipe, None)
            self.came += not self.over
            self.kernel.CloseHandle(pipe)

    def asked(self) -> int:
        """How often somebody came since the last question."""
        time.sleep(0.05)
        came, self.came = self.came, 0
        return came

    def end(self) -> None:
        self.over = True
        try:
            open(self.path, "rb").close()
        except OSError:
            pass
        self.thread.join(5)
