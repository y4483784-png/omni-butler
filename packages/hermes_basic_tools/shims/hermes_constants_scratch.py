# Source: NousResearch/hermes-agent@b8fc393c2430d8dd4d9faa051d0696919653a320
"""Idle-mtime helpers the local backend uses when it prunes its temp cache.

The process-reaping half of hermes_constants_scratch is not copied.
"""

from __future__ import annotations

import errno
import os
import time
from pathlib import Path

_TOUCHED = "touched"
_SCAN_FAILED = "scan-failed"
_IDLE = "idle"
_CLOCK_SKEW_ALLOWANCE_SECONDS = 86400.0


def written_since(mtime: float, cutoff: float, now: float) -> bool:
    """Whether *mtime* is a write at or after *cutoff* that can have happened by *now*."""
    return cutoff <= mtime <= now + _CLOCK_SKEW_ALLOWANCE_SECONDS


def _permission(exc: BaseException) -> bool:
    return isinstance(exc, OSError) and exc.errno in (errno.EACCES, errno.EPERM)


def subtree_touch_state(path: Path, cutoff: float) -> str:
    return _scan_subtree(path, cutoff)[0]


def _scan_subtree(path: Path, cutoff: float) -> tuple[str, str | None]:
    now = time.time()
    try:
        if written_since(os.lstat(path).st_mtime, cutoff, now):
            return _TOUCHED, None
        if not path.is_dir() or path.is_symlink():
            return _IDLE, None
    except OSError:
        return _SCAN_FAILED, None
    stack = [str(path)]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for child in it:
                    try:
                        st = child.stat(follow_symlinks=False)
                    except OSError as exc:
                        return _SCAN_FAILED, current if _permission(exc) else None
                    if written_since(st.st_mtime, cutoff, now) and not (
                        st.st_nlink > 1 and child.is_file(follow_symlinks=False)
                    ):
                        return _TOUCHED, None
                    if child.is_dir(follow_symlinks=False):
                        stack.append(child.path)
        except OSError as exc:
            return _SCAN_FAILED, current if _permission(exc) else None
    return _IDLE, None


def subtree_touched_since(path: Path, cutoff: float) -> bool:
    """True when *path* or anything beneath it was written at or after *cutoff*, or could not be read."""
    return subtree_touch_state(path, cutoff) != _IDLE
