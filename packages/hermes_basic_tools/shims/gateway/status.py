"""Process start time for the search child's process-group guard.

Linux reads field 22 of ``/proc/<pid>/stat``. Other platforms return None.
Liveness is not probed with ``os.kill(pid, 0)``.
"""

from __future__ import annotations


def get_process_start_time(pid: int) -> int | None:
    try:
        text = open(f"/proc/{int(pid)}/stat", encoding="utf-8").read()
    except (OSError, ValueError):
        return None
    end = text.rfind(")")
    if end < 0:
        return None
    fields = text[end + 2 :].split()
    try:
        return int(fields[19])
    except (IndexError, ValueError):
        return None


def _pid_exists(pid: int) -> bool:
    """Alive check from hermes_cli._subprocess_compat.pid_exists_stdlib.

    That helper does not use os.kill(pid, 0).
    """
    from hermes_cli._subprocess_compat import pid_exists_stdlib

    return pid_exists_stdlib(pid)


def start_time_fingerprints_match(recorded, current, tolerance: int = 200) -> bool:
    return abs(int(current) - int(recorded)) <= tolerance


def terminate_pid(pid: int, *, force: bool = False, expected_start_time=None) -> None:
    """SIGTERM or SIGKILL after a start-time check. Not a liveness probe."""
    import os
    import signal

    if expected_start_time is not None:
        current = get_process_start_time(pid)
        if current is None or not start_time_fingerprints_match(expected_start_time, current):
            raise OSError(f"refusing to signal PID {pid}; process identity changed")
    os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
