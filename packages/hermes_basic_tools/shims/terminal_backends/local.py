"""Windows path spellings copied from Hermes ``terminal_backends/local.py``.

File search and shell escaping import these names. The rest of the local
terminal backend belongs to a later slice.
"""

import os
import platform
import re
import signal

_IS_WINDOWS = platform.system() == "Windows"


def _msys_to_windows_path(cwd: str) -> str:
    """``/c/Users/x`` / ``/cygdrive/c/..`` / ``/mnt/c/..`` -> native ``C:\\Users\\x`` so
    ``isdir``/``Popen(cwd=)`` find it. No-op off Windows, for empty input and for
    multi-segment POSIX paths like ``/home/x``; idempotent on native paths."""
    match = _IS_WINDOWS and cwd and re.match(r"^/(?:(?:cygdrive|mnt)/)?([a-zA-Z])(/.*)?$", cwd)
    if not match:
        return cwd
    tail = (match.group(2) or "").replace("/", "\\")
    return f"{match.group(1).upper()}:{tail or chr(92)}"


def _windows_to_msys_path(cwd: str) -> str:
    """Native ``C:\\Users\\x`` -> Git Bash ``/c/Users/x`` so ``builtin cd`` resolves
    it. No-op off Windows / for non-drive paths."""
    match = _IS_WINDOWS and cwd and re.match(r"^([a-zA-Z]):[\\/]*(.*)$", cwd)
    if not match:
        return cwd
    tail = (match.group(2) or "").replace("\\", "/").lstrip("/")
    return f"/{match.group(1).lower()}/{tail}"


def _cwd_usable(path: str) -> bool:
    """True when *path* is a directory this process can actually chdir into
    (``isdir`` alone passes ``/root`` for a non-root user; ``Popen(cwd=)`` then dies)."""
    return os.path.isdir(path) and os.access(path, os.X_OK)


def _make_run_env(env: dict | None) -> dict:
    """Child environment for a host search. The terminal slice replaces this
    with the full provider-secret scrub."""
    run = os.environ.copy()
    if env:
        run.update(env)
    return run


def _kill_process_group_posix(proc) -> None:
    """TERM then KILL the session group started with ``start_new_session``.

    The group is signalled only while the leader's start time still matches the
    value recorded at spawn. A recycled process-group id is left alone.
    This does not use ``os.kill(pid, 0)``.
    """
    pid = getattr(proc, "pid", None)
    if not isinstance(pid, int) or pid <= 0:
        return
    expected = getattr(proc, "_hermes_pgid_start", None)
    if expected is not None:
        from gateway.status import get_process_start_time

        if get_process_start_time(pid) != expected:
            return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(pid, sig)
        except (ProcessLookupError, PermissionError, OSError):
            return
        try:
            proc.wait(timeout=0.2)
            return
        except Exception:
            continue


def _bash_safe_path(path: str) -> str:
    """*path* safe to embed in a Git Bash script: ``C:\\Users\\x`` / ``C:/Users/x``
    become ``/c/Users/x`` (MSYS argument conversion mangles ``C:/`` forms) and
    leftover backslashes are normalized so bash does not eat ``\\U``. No-op off Windows."""
    return _windows_to_msys_path(path).replace("\\", "/") if _IS_WINDOWS and path else path
