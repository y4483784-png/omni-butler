from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

PARENT_LIMIT_S = 5.0
PARENT_INTERVAL_S = 0.5
_PROCESS_TERMINATE = 0x0001
_QUERY = 0x1000
_SYNCHRONIZE = 0x00100000
_WAIT_TIMEOUT = 0x00000102
_ACCESS_DENIED = 5
_ACCESS = _QUERY | _SYNCHRONIZE


def pid_from_env(environ) -> int | None:
    raw = str(environ.get("OMNI_PARENT_PID", "")).strip()
    if not raw.isdigit():
        return None
    pid = int(raw)
    if pid <= 0:
        return None
    return pid


def reduce_watch(missing_since, now, alive, limit):
    if alive:
        return None, "present"
    since = now if missing_since is None else missing_since
    if now - since >= limit:
        return since, "exit"
    return since, "missing"


def windows_process_alive(pid, *, open_process, wait, close, last_error) -> bool:
    handle = open_process(_ACCESS, False, int(pid))
    if not handle:
        return last_error() == _ACCESS_DENIED
    try:
        return wait(handle, 0) == _WAIT_TIMEOUT
    finally:
        close(handle)


def _windows_process_alive(pid: int) -> bool:
    import ctypes

    kernel32 = ctypes.windll.kernel32
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.WaitForSingleObject.restype = ctypes.c_uint
    kernel32.GetLastError.restype = ctypes.c_uint
    return windows_process_alive(
        pid,
        open_process=kernel32.OpenProcess,
        wait=kernel32.WaitForSingleObject,
        close=kernel32.CloseHandle,
        last_error=kernel32.GetLastError,
    )


def posix_process_alive(pid: int) -> bool:
    pid = int(pid)
    if os.path.isdir("/proc"):
        directory = Path("/proc") / str(pid)
        if not directory.is_dir():
            return False
        try:
            raw = (directory / "stat").read_bytes()
        except OSError:
            return False
        tail = raw.rsplit(b")", 1)[-1].split()
        if tail and tail[0] == b"Z":
            return False
        return True
    try:
        completed = subprocess.run(
            ["ps", "-p", str(pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return False
    return completed.returncode == 0


def process_alive(pid: int) -> bool:
    if sys.platform == "win32":
        return _windows_process_alive(pid)
    return posix_process_alive(pid)


def run_parent_watch(
    environ=None,
    probe=None,
    exit_process=None,
    sleep=None,
    clock=None,
    limit=PARENT_LIMIT_S,
    interval=PARENT_INTERVAL_S,
):
    environ = os.environ if environ is None else environ
    pid = pid_from_env(environ)
    if pid is None:
        return "idle"
    if probe is None:
        probe = process_alive
    if exit_process is None:
        exit_process = os._exit
    if sleep is None:
        sleep = time.sleep
    if clock is None:
        clock = time.monotonic
    missing_since = None
    while True:
        missing_since, decision = reduce_watch(missing_since, clock(), probe(pid), limit)
        if decision == "exit":
            exit_process(0)
            return "exit"
        sleep(interval)


def start_parent_watch():
    if pid_from_env(os.environ) is None:
        return None
    thread = threading.Thread(
        target=run_parent_watch,
        name="omni-parent-watch",
        daemon=True,
    )
    thread.start()
    return thread
