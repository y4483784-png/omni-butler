# MIT License
#
# Copyright (c) 2026 Earendil Inc.
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#
# Portions of this file are derived from Pi
# commit b26feb748c83e678aecd1945bf9706cde0b2b278
# file packages/coding-agent/src/core/tools/file-mutation-queue.ts

from __future__ import annotations

import errno
import os
import threading
from collections.abc import Callable, Sequence
from typing import TypeVar

T = TypeVar("T")

_MISSING = {errno.ENOENT, errno.ENOTDIR}
_queues: dict[str, "_Slot"] = {}
_registration = threading.Lock()
_claim_holds: dict[str, tuple[Callable[[], None], threading.Timer]] = {}
_claim_lock = threading.Lock()
_CLAIM_HOLD_TTL_SECONDS = 120.0


class _Slot:
    def __init__(self, previous: threading.Event) -> None:
        self.previous = previous
        self.done = threading.Event()


def _comparison_key(path: str) -> str:
    if os.name == "nt":
        return os.path.normcase(path)
    return path


def _is_missing(error: OSError) -> bool:
    return error.errno in _MISSING or isinstance(error, (FileNotFoundError, NotADirectoryError))


def mutation_queue_key(file_path: str) -> str:
    resolved = os.path.abspath(file_path)
    try:
        real = os.path.realpath(resolved, strict=True)
    except OSError as error:
        if _is_missing(error):
            return _comparison_key(resolved)
        raise
    return _comparison_key(real)


def _keys_for(file_paths: Sequence[str]) -> list[str]:
    written, *others = list(file_paths)
    keys: list[str] = []
    seen: set[str] = set()
    first = mutation_queue_key(written)
    keys.append(first)
    seen.add(first)
    for path in others:
        try:
            key = mutation_queue_key(path)
        except OSError:
            key = _comparison_key(os.path.abspath(path))
        if key not in seen:
            keys.append(key)
            seen.add(key)
    return keys


def acquire_file_mutation_queues(file_paths: Sequence[str]) -> Callable[[], None]:
    if not file_paths:
        raise ValueError("filePaths must contain at least one path")
    with _registration:
        keys = _keys_for(file_paths)
        previous = [(_queues.get(key).done if key in _queues else None) for key in keys]
        slot = _Slot(threading.Event())
        slot.previous.set()
        wait_for = [event for event in previous if event is not None]
        for key in keys:
            _queues[key] = slot

    for event in wait_for:
        event.wait()

    released = False

    def release() -> None:
        nonlocal released
        if released:
            return
        released = True
        slot.done.set()
        with _registration:
            for key in keys:
                current = _queues.get(key)
                if current is slot:
                    del _queues[key]

    return release


def with_file_mutation_queue(path: str, fn: Callable[[], T]) -> T:
    return with_file_mutation_queues([path], fn)


def with_file_mutation_queues(paths: Sequence[str], fn: Callable[[], T]) -> T:
    release = acquire_file_mutation_queues(paths)
    try:
        return fn()
    finally:
        release()


def hold_claim_mutation(
    token: str, path: str | None, ttl_seconds: float = _CLAIM_HOLD_TTL_SECONDS
) -> None:
    key = str(token or "").strip()
    target = str(path or "").strip()
    if not key or not target:
        return
    with _claim_lock:
        if key in _claim_holds:
            return
    release = acquire_file_mutation_queues([target])
    timer = threading.Timer(ttl_seconds, release_claim_mutation, args=(key,))
    timer.daemon = True
    with _claim_lock:
        if key in _claim_holds:
            release()
            return
        _claim_holds[key] = (release, timer)
    timer.start()


def release_claim_mutation(token: str) -> None:
    key = str(token or "").strip()
    if not key:
        return
    with _claim_lock:
        held = _claim_holds.pop(key, None)
    if held is None:
        return
    release, timer = held
    timer.cancel()
    release()
