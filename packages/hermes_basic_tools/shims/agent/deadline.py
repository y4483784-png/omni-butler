"""Run a callable with a wall-clock bound.

The desktop worker uses this for the terminal pre-exec guard. A guard that does
not finish is abandoned and reported as timed out, so the command is not run.
"""

from __future__ import annotations

import contextvars
import threading
from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class BoundedResult:
    timed_out: bool
    value: Any = None


def run_bounded_sync(
    fn: Callable[[], Any],
    timeout: float | None,
    *,
    label: str = "operation",
    on_timeout: Callable[[], None] | None = None,
    backend: object | None = None,
) -> BoundedResult:
    del label, backend
    if timeout is None or timeout <= 0:
        return BoundedResult(False, fn())
    box: dict[str, Any] = {}
    ctx = contextvars.copy_context()

    def _body() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:
            box["error"] = exc

    thread = threading.Thread(target=lambda: ctx.run(_body), daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        if on_timeout is not None:
            try:
                on_timeout()
            except Exception:
                pass
        return BoundedResult(True)
    if "error" in box:
        raise box["error"]
    return BoundedResult(False, box.get("value"))
