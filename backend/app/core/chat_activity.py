"""Count POST /api/chat generations that are still streaming.

Passive session-watch streams are not counted here.
"""

from __future__ import annotations

import threading

_lock = threading.Lock()
_active = 0


def enter_chat_turn() -> None:
    global _active
    with _lock:
        _active += 1


def leave_chat_turn() -> None:
    global _active
    with _lock:
        if _active > 0:
            _active -= 1


def active_chat_streams() -> int:
    with _lock:
        return _active


def reset_chat_turns() -> None:
    global _active
    with _lock:
        _active = 0
