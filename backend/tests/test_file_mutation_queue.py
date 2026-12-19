from __future__ import annotations

import threading
import time
from pathlib import Path

from app.services.file_mutation_queue import (
    hold_claim_mutation,
    release_claim_mutation,
    with_file_mutation_queue,
)


def test_same_path_writes_are_serial(tmp_path: Path):
    target = tmp_path / "same.txt"
    target.write_text("x", encoding="utf-8")
    order: list[str] = []
    release = threading.Event()
    entered = threading.Event()

    def first() -> None:
        def body() -> None:
            order.append("first-start")
            entered.set()
            release.wait(timeout=2)
            order.append("first-end")

        with_file_mutation_queue(str(target), body)

    def second() -> None:
        entered.wait(timeout=2)

        def body() -> None:
            order.append("second")

        with_file_mutation_queue(str(target), body)

    one = threading.Thread(target=first)
    two = threading.Thread(target=second)
    one.start()
    two.start()
    entered.wait(timeout=2)
    time.sleep(0.05)
    assert order == ["first-start"]
    release.set()
    one.join(timeout=2)
    two.join(timeout=2)
    assert order == ["first-start", "first-end", "second"]


def test_different_paths_overlap(tmp_path: Path):
    left = tmp_path / "left.txt"
    right = tmp_path / "right.txt"
    left.write_text("l", encoding="utf-8")
    right.write_text("r", encoding="utf-8")
    started = []
    hold = threading.Event()

    def work(path: Path, name: str) -> None:
        def body() -> None:
            started.append(name)
            hold.wait(timeout=2)

        with_file_mutation_queue(str(path), body)

    threads = [
        threading.Thread(target=work, args=(left, "left")),
        threading.Thread(target=work, args=(right, "right")),
    ]
    for thread in threads:
        thread.start()
    deadline = time.time() + 2
    while len(started) < 2 and time.time() < deadline:
        time.sleep(0.01)
    assert set(started) == {"left", "right"}
    hold.set()
    for thread in threads:
        thread.join(timeout=2)


def test_reads_do_not_wait_on_the_queue(tmp_path: Path):
    target = tmp_path / "read.txt"
    target.write_text("payload", encoding="utf-8")
    release = threading.Event()
    entered = threading.Event()
    seen: list[str] = []

    def writer() -> None:
        def body() -> None:
            entered.set()
            release.wait(timeout=2)

        with_file_mutation_queue(str(target), body)

    thread = threading.Thread(target=writer)
    thread.start()
    entered.wait(timeout=2)
    seen.append(target.read_text(encoding="utf-8"))
    release.set()
    thread.join(timeout=2)
    assert seen == ["payload"]


def test_abandoned_hold_auto_releases_so_the_next_writer_proceeds(tmp_path: Path):
    target = tmp_path / "abandoned.txt"
    target.write_text("x", encoding="utf-8")
    hold_claim_mutation("abandoned", str(target), ttl_seconds=0.05)
    proceeded = threading.Event()

    def writer() -> None:
        def body() -> None:
            proceeded.set()

        with_file_mutation_queue(str(target), body)

    thread = threading.Thread(target=writer)
    thread.start()
    assert proceeded.wait(timeout=1)
    thread.join(timeout=1)
    assert not thread.is_alive()


def test_explicit_release_cancels_the_hold_timer(tmp_path: Path):
    target = tmp_path / "released.txt"
    target.write_text("x", encoding="utf-8")
    hold_claim_mutation("held", str(target), ttl_seconds=0.4)
    proceeded = threading.Event()

    def writer() -> None:
        def body() -> None:
            proceeded.set()

        with_file_mutation_queue(str(target), body)

    blocked = threading.Thread(target=writer)
    blocked.start()
    time.sleep(0.05)
    assert not proceeded.is_set()
    release_claim_mutation("held")
    assert proceeded.wait(timeout=0.2)
    blocked.join(timeout=1)

    hold_claim_mutation("held", str(target), ttl_seconds=2)
    later = threading.Event()

    def second() -> None:
        def body() -> None:
            later.set()

        with_file_mutation_queue(str(target), body)

    waiting = threading.Thread(target=second)
    waiting.start()
    time.sleep(0.5)
    assert not later.is_set()
    release_claim_mutation("held")
    assert later.wait(timeout=1)
    waiting.join(timeout=1)
