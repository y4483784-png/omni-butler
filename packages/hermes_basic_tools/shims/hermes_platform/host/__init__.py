from __future__ import annotations

import platform


def machine_name() -> str:
    return platform.machine()
