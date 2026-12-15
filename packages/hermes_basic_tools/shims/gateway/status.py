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
