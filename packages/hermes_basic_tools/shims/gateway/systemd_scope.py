"""Desktop worker is not a systemd user service. Scope helpers stay no-ops.

The copied callers keep their Linux and Windows branches. They ask these
functions and then spawn an ordinary process.
"""

import platform
from typing import Optional

_IS_LINUX = platform.system() == "Linux"


def _is_supervised_gateway_process() -> bool:
    return False


def _systemd_run_user_scope_available() -> bool:
    return False


def _build_systemd_scope_argv(shell_argv, unit_suffix, *, prefix="hermes-worker", memory_max=True):
    del unit_suffix, prefix, memory_max
    return list(shell_argv)


def _stop_systemd_unit(unit_name: str, *, no_block: bool = False) -> bool:
    del unit_name, no_block
    return True


def systemd_user_bus_env(base_env: Optional[dict] = None) -> dict:
    return dict(base_env or {})


def list_systemd_user_scope_units(pattern: str) -> list:
    del pattern
    return []


def _warn_scope_degraded_once(detail: str, *, consequence: str) -> None:
    del detail, consequence
