from __future__ import annotations

import threading
import time

from app.agents.tools.registry import needs_confirm
from app.services.tool_schedule import ParallelLock, supports_parallel


def test_calendar_create_and_sandbox_are_not_parallel():
    assert supports_parallel("calendar", {"action": "create"}, needs_confirm=True) is False
    assert supports_parallel("calendar", {"action": "create"}, needs_confirm=False) is False
    assert supports_parallel("sandbox", {}, needs_confirm=False) is False
    assert supports_parallel("kb", {}, needs_confirm=False) is True
    assert supports_parallel("web", {}, needs_confirm=False) is True
    assert supports_parallel("calendar", {"action": "list"}, needs_confirm=False) is True
    assert needs_confirm("calendar", {"action": "create"}) is True
    assert needs_confirm("sandbox", {}) is False


def test_parallel_readers_overlap_and_writer_waits():
    lock = ParallelLock()
    started = []
    finished = []
    release_readers = threading.Event()
    writer_started = threading.Event()

    def reader(name: str) -> None:
        with lock.read():
            started.append(name)
            release_readers.wait(timeout=2)
            finished.append(name)

    def writer() -> None:
        with lock.write():
            writer_started.set()
            finished.append("write")

    threads = [
        threading.Thread(target=reader, args=("a",)),
        threading.Thread(target=reader, args=("b",)),
    ]
    for thread in threads:
        thread.start()
    deadline = time.time() + 2
    while len(started) < 2 and time.time() < deadline:
        time.sleep(0.01)
    assert set(started) == {"a", "b"}
    writer_thread = threading.Thread(target=writer)
    writer_thread.start()
    time.sleep(0.05)
    assert writer_started.is_set() is False
    release_readers.set()
    for thread in threads:
        thread.join(timeout=2)
    writer_thread.join(timeout=2)
    assert writer_started.is_set() is True
    assert finished[-1] == "write"
