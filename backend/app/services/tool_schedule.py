# Copyright 2026 Omni-Butler
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# Portions of this file are derived from OpenAI Codex
# commit 8aedba0c4f5e0f52abb8e49388d9cc8b1f84ec1e
# file codex-rs/core/src/tools/parallel.rs
# OpenAI Codex Copyright 2025 OpenAI

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator

_PARALLEL_NAMES = frozenset({"kb", "web", "web_fetch", "read_file", "search_files"})
_CALENDAR_READS = frozenset(
    {
        "list",
        "suggest",
        "prep",
        "followup",
        "calendar.list",
        "calendar.suggest",
        "calendar.prep",
        "calendar.followup",
    }
)
_DESKTOP_WRITES = frozenset({"write_file", "patch", "terminal", "process_manage"})


def _calendar_action(name: str, arguments: dict | None) -> str:
    raw = ""
    if isinstance(arguments, dict):
        raw = str(arguments.get("action") or "").strip()
    if raw:
        return raw
    if name.startswith("calendar."):
        return name
    return ""


def _desktop_write(name: str, arguments: dict | None) -> bool:
    if name in _DESKTOP_WRITES:
        return True
    from app.agents.tools.registry import get_row

    row = get_row(name)
    return row is not None and row.runner == "package" and row.effect == "write"


def supports_parallel(name: str, arguments: dict | None, *, needs_confirm: bool) -> bool:
    if needs_confirm:
        return False
    args = arguments if isinstance(arguments, dict) else {}
    if _desktop_write(name, args):
        return False
    if name in _PARALLEL_NAMES:
        return True
    if name == "calendar" or name.startswith("calendar."):
        action = _calendar_action(name, args)
        return action in _CALENDAR_READS or name in _CALENDAR_READS
    return False


class ParallelLock:
    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._readers = 0
        self._writer = False
        self._waiting_writers = 0

    @contextmanager
    def read(self) -> Iterator[None]:
        with self._cond:
            while self._writer or self._waiting_writers:
                self._cond.wait()
            self._readers += 1
        try:
            yield
        finally:
            with self._cond:
                self._readers -= 1
                if self._readers == 0:
                    self._cond.notify_all()

    @contextmanager
    def write(self) -> Iterator[None]:
        with self._cond:
            self._waiting_writers += 1
            try:
                while self._writer or self._readers:
                    self._cond.wait()
                self._writer = True
            finally:
                self._waiting_writers -= 1
        try:
            yield
        finally:
            with self._cond:
                self._writer = False
                self._cond.notify_all()
