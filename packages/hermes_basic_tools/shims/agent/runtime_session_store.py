"""The desktop worker is not a Hermes per-turn interpreter.

is_worker_process() stays false so a PTY stays available and background jobs
are not forced onto the worker output-log path that disables PTY.
"""


def is_worker_process() -> bool:
    return False
