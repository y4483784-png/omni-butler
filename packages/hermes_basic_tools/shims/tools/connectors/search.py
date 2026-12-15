from __future__ import annotations

from typing import Any, Optional


def connections_in_scope(tool_defs) -> bool:
    del tool_defs
    return False


def connectors_unavailable(failure: str, *, verb: str, names: Optional[list[str]] = None) -> dict[str, Any]:
    del verb
    field: dict[str, Any] = {"status": "unavailable", "reason": failure, "hint": ""}
    if names:
        field["names"] = names
    return field


def connector_entries_by_group(
    queries: list[str],
    connector_search: Optional[Any] = None,
    call: Optional[Any] = None,
) -> tuple[list[list], Optional[str]]:
    del connector_search, call
    return [[] for _ in queries], None


def remote_schemas_for(
    names: list[str],
    current_tool_defs: list[dict[str, Any]],
    connector_describe: Optional[Any] = None,
    call: Optional[Any] = None,
) -> tuple[dict[str, dict[str, Any]], Optional[str]]:
    del names, current_tool_defs, connector_describe, call
    return {}, None
