"""One tool table. Model names, confirm policy, and argument refusal are read from these rows."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Literal

from app.agents.harness.types import ToolContext, ToolResult

BASIC_TOOLS = (
    "read_file",
    "write_file",
    "patch",
    "search_files",
    "terminal",
    "process_manage",
)
_BASIC = frozenset(BASIC_TOOLS)
_ORDER = (
    "kb",
    "web",
    "web_fetch",
    "calendar",
    "sandbox",
    "mail.send",
    "errand.place",
    "read_file",
    "search_files",
    "write_file",
    "patch",
    "terminal",
    "process_manage",
)
_WEB = frozenset({"web", "web_fetch"})
_CALENDAR_WRITES = frozenset(
    {
        "create",
        "update",
        "cancel",
        "delete",
        "rsvp",
        "choose",
        "calendar.create",
        "calendar.update",
        "calendar.cancel",
        "calendar.delete",
        "calendar.rsvp",
        "calendar.choose",
    }
)
_EMPTY_PARAMETERS = {"type": "object"}
LEGACY_DESKTOP = frozenset()


@dataclass(frozen=True)
class ToolSpec:
    name: str
    risk: str
    execute: Callable[[ToolContext, dict], ToolResult]
    effect: str
    description: str = ""
    local: bool = False
    parameters: dict = field(default_factory=lambda: {"type": "object"})


@dataclass(frozen=True)
class ToolRow:
    name: str
    model_name: str
    description: str
    parameters: dict[str, Any]
    runner: Literal["server", "package"]
    effect: Literal["read", "write"]
    confirm: Literal["never", "always", "conditional"]
    visibility: Literal["always", "deferred"]
    device_bound: bool
    execute: Callable[..., Any] | None
    risk: str = "low"
    confirm_predicate: Callable[[dict[str, Any]], bool] | None = None
    pre_dispatch_refusal: Callable[[dict[str, Any]], str | None] | None = None

    @property
    def local(self) -> bool:
        return self.runner == "package"


_REGISTRY: dict[str, ToolRow] = {}
_READY = False
_LOADING = False


def _row_from_spec(spec: ToolSpec) -> ToolRow:
    effect: Literal["read", "write"] = "write" if spec.effect == "write" else "read"
    return ToolRow(
        name=spec.name,
        model_name=spec.name,
        description=spec.description,
        parameters=spec.parameters or dict(_EMPTY_PARAMETERS),
        runner="package" if spec.local else "server",
        effect=effect,
        confirm="never",
        visibility="always",
        device_bound=bool(spec.local),
        execute=spec.execute,
        risk=spec.risk,
    )


def register(spec: ToolSpec | ToolRow) -> None:
    row = spec if isinstance(spec, ToolRow) else _row_from_spec(spec)
    if row.name in _BASIC and row.visibility != "always":
        raise ValueError(f"{row.name} stays visible")
    _REGISTRY[row.name] = row


def ensure_builtin_tools() -> None:
    """Idempotent import of built-in tool modules, then the confirm rows.

    Tool modules register themselves on import, before this function runs, so a
    non-empty registry is not proof the confirm rows and the calendar seal exist.
    """
    global _READY, _LOADING
    if _READY or _LOADING:
        return
    _LOADING = True
    try:
        from app.agents.tools import calendar_tool as _cal  # noqa: F401
        from app.agents.tools import kb as _kb  # noqa: F401
        from app.agents.tools import sandbox_tool as _sb  # noqa: F401
        from app.agents.tools import web as _web  # noqa: F401

        _install_confirm_rows()
        _install_read_rows()
        _install_write_rows()
        _install_terminal_rows()
        _seal_calendar()
        _READY = True
    finally:
        _LOADING = False


def _install_confirm_rows() -> None:
    specs = (
        ("mail.send", "mail_send", "server", False, "Prepare a mail message. It is not sent until the person confirms."),
        ("errand.place", "errand_place", "server", False, "Prepare an errand order. It is not placed until the person confirms."),
    )
    for name, model_name, runner, device_bound, description in specs:
        register(
            ToolRow(
                name=name,
                model_name=model_name,
                description=description,
                parameters=dict(_EMPTY_PARAMETERS),
                runner=runner,  # type: ignore[arg-type]
                effect="write",
                confirm="always",
                visibility="always",
                device_bound=device_bound,
                execute=None,
            )
        )


def _install_read_rows() -> None:
    ensure_hermes_path()
    from tools.file_tools import READ_FILE_SCHEMA, SEARCH_FILES_SCHEMA

    specs = (
        ("read_file", READ_FILE_SCHEMA),
        ("search_files", SEARCH_FILES_SCHEMA),
    )
    for name, schema in specs:
        register(
            ToolRow(
                name=name,
                model_name=name,
                description=str(schema.get("description") or name),
                parameters=dict(schema.get("parameters") or _EMPTY_PARAMETERS),
                runner="package",
                effect="read",
                confirm="never",
                visibility="always",
                device_bound=True,
                execute=None,
            )
        )


def _calendar_needs_confirm(arguments: dict[str, Any]) -> bool:
    action = str((arguments or {}).get("action") or "").strip()
    return action in _CALENDAR_WRITES


def _seal_calendar() -> None:
    current = _REGISTRY.get("calendar")
    if current is None:
        return
    _REGISTRY["calendar"] = replace(
        current,
        confirm="conditional",
        confirm_predicate=_calendar_needs_confirm,
    )


def _install_write_rows() -> None:
    ensure_hermes_path()
    from tools.file_tools import PATCH_SCHEMA, WRITE_FILE_SCHEMA

    specs = (
        ("write_file", WRITE_FILE_SCHEMA),
        ("patch", PATCH_SCHEMA),
    )
    for name, schema in specs:
        register(
            ToolRow(
                name=name,
                model_name=name,
                description=str(schema.get("description") or name),
                parameters=dict(schema.get("parameters") or _EMPTY_PARAMETERS),
                runner="package",
                effect="write",
                confirm="always",
                visibility="always",
                device_bound=True,
                execute=None,
            )
        )


def get_row(name: str) -> ToolRow | None:
    ensure_builtin_tools()
    return _REGISTRY.get(name)


_PROCESS_CONFIRM = frozenset({"write", "submit", "close", "kill"})
_HANDOFF_REFUSAL = (
    '{"error": "handoff is only available to a running subagent with a live parent; you are not one."}'
)


def _process_needs_confirm(arguments: dict[str, Any]) -> bool:
    action = str((arguments or {}).get("action") or "").strip()
    return action in _PROCESS_CONFIRM


def _process_refusal(arguments: dict[str, Any]) -> str | None:
    action = str((arguments or {}).get("action") or "").strip()
    if action == "handoff":
        return _HANDOFF_REFUSAL
    return None


def _install_terminal_rows() -> None:
    ensure_hermes_path()
    from tools.process_manage_tool import PROCESS_SCHEMA
    from tools.terminal_tool import TERMINAL_SCHEMA

    register(
        ToolRow(
            name="terminal",
            model_name="terminal",
            description=str(TERMINAL_SCHEMA.get("description") or "terminal"),
            parameters=dict(TERMINAL_SCHEMA.get("parameters") or _EMPTY_PARAMETERS),
            runner="package",
            effect="write",
            confirm="always",
            visibility="always",
            device_bound=True,
            execute=None,
        )
    )
    register(
        ToolRow(
            name="process_manage",
            model_name="process_manage",
            description=str(PROCESS_SCHEMA.get("description") or "process_manage"),
            parameters=dict(PROCESS_SCHEMA.get("parameters") or _EMPTY_PARAMETERS),
            runner="package",
            effect="write",
            confirm="conditional",
            visibility="always",
            device_bound=True,
            execute=None,
            confirm_predicate=_process_needs_confirm,
            pre_dispatch_refusal=_process_refusal,
        )
    )


def get_tool(name: str) -> ToolRow | None:
    row = _REGISTRY.get(name)
    if row is None or row.execute is None:
        return None
    return row


def all_tools() -> list[ToolRow]:
    return [row for row in _REGISTRY.values() if row.execute is not None]


def disabled_tool_names() -> frozenset[str]:
    from app.core.config import settings

    hidden: set[str] = set()
    if not settings.kb_enabled:
        hidden.add("kb")
    if not settings.sandbox_enabled:
        hidden.add("sandbox")
    return frozenset(hidden)


def model_rows(web_constraint: str) -> list[ToolRow]:
    ensure_builtin_tools()
    hidden = disabled_tool_names()
    rows: list[ToolRow] = []
    for name in _ORDER:
        row = _REGISTRY.get(name)
        if row is None or row.visibility != "always":
            continue
        if name in hidden:
            continue
        if web_constraint == "forbid" and name in _WEB:
            continue
        rows.append(row)
    return rows


def deferred_count() -> int:
    ensure_builtin_tools()
    return sum(1 for row in _REGISTRY.values() if row.visibility == "deferred")


def always_confirm_names() -> tuple[str, ...]:
    ensure_builtin_tools()
    return tuple(name for name in _ORDER if (row := _REGISTRY.get(name)) is not None and row.confirm == "always")


def _tool_named_conditional(row: ToolRow) -> bool:
    return (
        row.name == "process_manage"
        and row.confirm == "conditional"
        and row.confirm_predicate is not None
    )


def registered_confirm_names() -> tuple[str, ...]:
    ensure_builtin_tools()
    names = list(always_confirm_names())
    seen = set(names)
    for name, row in _REGISTRY.items():
        if name in seen:
            continue
        if row.confirm == "always" or _tool_named_conditional(row):
            names.append(name)
            seen.add(name)
    return tuple(names)


def legacy_desktop(name: str) -> bool:
    return name in LEGACY_DESKTOP


def package_action_names() -> tuple[str, ...]:
    ensure_builtin_tools()
    return tuple(
        name
        for name in _ORDER
        if (row := _REGISTRY.get(name)) is not None
        and row.runner == "package"
        and row.confirm == "always"
    )


def lookup_write_names() -> frozenset[str]:
    ensure_builtin_tools()
    names = {
        row.name
        for row in _REGISTRY.values()
        if row.confirm == "always" or _tool_named_conditional(row)
    }
    calendar = _REGISTRY.get("calendar")
    if calendar is not None and calendar.confirm == "conditional":
        names.add("calendar")
    return frozenset(names)


def is_package_tool(name: str) -> bool:
    row = get_row(name)
    return row is not None and row.runner == "package"


def tool_name_is_action(name: str) -> bool:
    row = get_row(name)
    return row is not None and row.confirm == "always"


def needs_confirm(name: str, arguments: dict | None) -> bool:
    row = get_row(name)
    if row is None:
        return False
    if row.confirm == "always":
        return True
    if row.confirm == "conditional" and row.confirm_predicate is not None:
        return bool(row.confirm_predicate(arguments or {}))
    return False


def model_name_for(name: str) -> str:
    row = get_row(name)
    if row is None:
        return name
    return row.model_name


def internal_name_for(name: str) -> str:
    ensure_builtin_tools()
    for row in _REGISTRY.values():
        if row.model_name == name and row.model_name != row.name:
            return row.name
    return name


def bridge_tool_defs() -> list[dict]:
    if deferred_count() == 0:
        return []
    ensure_hermes_path()
    from tools.tool_search_catalog import TOOL_CALL_NAME, TOOL_DESCRIBE_NAME, TOOL_SEARCH_NAME

    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": name,
                "parameters": dict(_EMPTY_PARAMETERS),
            },
        }
        for name in (TOOL_SEARCH_NAME, TOOL_DESCRIBE_NAME, TOOL_CALL_NAME)
    ]


def resolve_resource_root() -> Path:
    import os

    from app.core.config import settings

    resource = os.environ.get("OMNI_RESOURCE_DIR", "").strip() or (settings.omni_resource_dir or "").strip()
    if resource:
        return Path(resource)
    if getattr(sys, "frozen", False) or getattr(sys, "_MEIPASS", None):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[4]


def ensure_hermes_path() -> None:
    root = resolve_resource_root()
    vendor = root / "packages" / "hermes_basic_tools" / "vendor"
    shims = root / "packages" / "hermes_basic_tools" / "shims"
    for path in (str(shims), str(vendor)):
        if path in sys.path:
            sys.path.remove(path)
        sys.path.insert(0, path)


def dispatch_refusal(name: str, arguments: dict | None) -> str | None:
    """Error JSON to store instead of a claim, or None when the call may proceed."""
    row = get_row(name)
    if row is None:
        return None
    args = arguments if isinstance(arguments, dict) else {}
    if row.runner == "package" and not legacy_desktop(name):
        stored = args.get("arguments")
        if isinstance(stored, dict):
            args = stored
    if row.pre_dispatch_refusal is not None:
        refused = row.pre_dispatch_refusal(args)
        if isinstance(refused, str) and refused:
            return refused
    if row.confirm == "never" and row.runner != "package":
        return None
    return _schema_refusal(row, args)


def _schema_refusal(row: ToolRow, arguments: dict) -> str | None:
    ensure_hermes_path()
    from tools.arg_validation import check_tool_args
    from tools.registry import ToolEntry, builtin_probe

    entry = ToolEntry(
        name=row.name,
        toolset="product",
        schema={"name": row.name, "parameters": row.parameters},
        handler=builtin_probe,
    )
    refusal, _unknown, _valid = check_tool_args(entry, arguments)
    return refusal
