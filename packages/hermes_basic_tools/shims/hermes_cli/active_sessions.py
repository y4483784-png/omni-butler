"""Cross-platform file lock for processes.json. POSIX flock, Windows msvcrt."""

from __future__ import annotations

import errno
import os
from contextlib import suppress
from pathlib import Path
from typing import Optional


def _flock(fh, *, lock: bool, timeout: Optional[float] = None) -> None:
    if lock and timeout is not None:
        # No pm.filesystem. Retry the non-blocking lock until the timeout.
        import time
        deadline = time.monotonic() + timeout
        while True:
            try:
                _flock(fh, lock=True, timeout=None)
                return
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise BlockingIOError(errno.EWOULDBLOCK, f"file lock still held after {timeout}s")
                time.sleep(0.02)
    if os.name == "nt":
        import msvcrt
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK if lock else msvcrt.LK_UNLCK, 1)
        return
    import fcntl
    fcntl.flock(fh.fileno(), fcntl.LOCK_EX if lock else fcntl.LOCK_UN)


class _FileLock:
    def __init__(self, path: Path, *, timeout: Optional[float] = None):
        self.path = path
        self.timeout = timeout
        self._fh = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(self.path, "a+b")
        try:
            _flock(self._fh, lock=True, timeout=self.timeout)
        except Exception as exc:
            self._fh.close()
            self._fh = None
            raise RuntimeError(f"file lock unavailable: {self.path}") from exc
        return self

    def __exit__(self, exc_type, exc, tb):
        fh, self._fh = self._fh, None
        if fh is not None:
            with suppress(Exception):
                _flock(fh, lock=False)
            fh.close()
