# Host substitute for Hermes tools/registry.py at b8fc393c2430d8dd4d9faa051d0696919653a320.
# The product table lives in backend/app/agents/tools/registry.py. This object only
# satisfies the copied modules' imports.

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

logger = logging.getLogger(__name__)

_MAX_TOOL_ERROR_CHARS = 2048
_TOOL_ERROR_TRUNCATION_MARKER = "… [truncated]"
_MAX_LOGGED_ERROR_CHARS = 8192


def _bound_error_text(text: str) -> str:
    if len(text) <= _MAX_TOOL_ERROR_CHARS:
        return text
    logger.debug(
        "tool error body truncated for context (%d chars): %s",
        len(text),
        text[:_MAX_LOGGED_ERROR_CHARS],
    )
    return text[:_MAX_TOOL_ERROR_CHARS] + _TOOL_ERROR_TRUNCATION_MARKER


def _bound_json_error_result(result: str) -> str:
    if len(result) <= _MAX_TOOL_ERROR_CHARS or '"error"' not in result:
        return result
    try:
        payload = json.loads(result)
    except ValueError:
        return result
    error = payload.get("error") if isinstance(payload, dict) else None
    if not isinstance(error, str) or len(error) <= _MAX_TOOL_ERROR_CHARS:
        return result
    payload["error"] = _bound_error_text(error)
    return json.dumps(payload, ensure_ascii=False)


def tool_error(message, **extra) -> str:
    return json.dumps({"error": _bound_error_text(str(message)), **extra}, ensure_ascii=False)


def builtin_probe(_args: Any = None) -> str:
    """Handler defined in this package so registry.is_builtin accepts a product entry."""
    return ""


@dataclass(eq=False, slots=True)
class ToolEntry:
    name: str
    toolset: str
    schema: dict
    handler: Callable
    check_fn: Optional[Callable] = None
    requires_env: list = field(default_factory=list)
    is_async: bool = False
    description: str = ""
    emoji: str = ""
    max_result_size_chars: int | float | None = None
    dynamic_schema_overrides: Optional[Callable] = None
    execution_timeout: float | None = None
    compat_args: frozenset = field(default_factory=frozenset)
    self_checked_args: frozenset = field(default_factory=frozenset)
    deadline_floor: Optional[Callable] = None
    default_platforms: frozenset = field(default_factory=frozenset)


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolEntry] = {}

    def register(
        self,
        name: str,
        toolset: str,
        schema: dict,
        handler: Callable,
        check_fn: Callable | None = None,
        requires_env: list | None = None,
        is_async: bool = False,
        description: str = "",
        emoji: str = "",
        max_result_size_chars: float | None = None,
        dynamic_schema_overrides: Callable | None = None,
        override: bool = False,
        scope: Optional[str] = None,
        execution_timeout: float | None = None,
        compat_args: Iterable[str] = (),
        self_checked_args: Iterable[str] = (),
        deadline_floor: Callable | None = None,
        default_platforms: Iterable[str] = (),
    ) -> ToolEntry:
        if not isinstance(schema, dict):
            raise ValueError(f"Tool {name!r}: schema must be a dict, got {type(schema).__name__}")
        params = schema.get("parameters")
        if params is not None and not isinstance(params, dict):
            raise ValueError(
                f"Tool {name!r}: schema['parameters'] must be an object (JSON Schema dict), "
                f"got {type(params).__name__}"
            )
        entry = ToolEntry(
            name=name,
            toolset=toolset,
            schema=schema,
            handler=handler,
            check_fn=check_fn,
            requires_env=list(requires_env or []),
            is_async=is_async,
            description=description,
            emoji=emoji,
            max_result_size_chars=max_result_size_chars,
            dynamic_schema_overrides=dynamic_schema_overrides,
            execution_timeout=execution_timeout,
            compat_args=frozenset(compat_args),
            self_checked_args=frozenset(self_checked_args),
            deadline_floor=deadline_floor,
            default_platforms=frozenset(default_platforms),
        )
        del override, scope
        self._tools[name] = entry
        return entry

    def get_entry(self, name: str, *, scope: Optional[str] = None) -> Optional[ToolEntry]:
        del scope
        return self._tools.get(name)

    def get_all_entries(self) -> list[ToolEntry]:
        return list(self._tools.values())

    def get_all_tool_names(self) -> list[str]:
        return sorted(self._tools)

    def get_schema(self, name: str) -> Optional[dict]:
        entry = self._tools.get(name)
        if entry is None:
            return None
        return entry.schema

    def get_definitions(self, tool_names: set[str], quiet: bool = False) -> list[dict]:
        del quiet
        result = []
        for name in sorted(tool_names):
            entry = self._tools.get(name)
            if entry is not None and not entry.check_fn:
                result.append(entry.schema)
        return result

    def get_max_result_size(self, tool_name: str, default: float | None = None) -> float | None:
        entry = self._tools.get(tool_name)
        if entry is None or entry.max_result_size_chars is None:
            return default
        return entry.max_result_size_chars

    def is_builtin(self, entry: ToolEntry) -> bool:
        return (not entry.toolset.startswith("mcp-")
                and self._callable_module(entry.handler).partition(".")[0] == "tools")

    @staticmethod
    def _callable_module(handler: Callable) -> str:
        current = handler
        seen: set[int] = set()
        while id(current) not in seen:
            seen.add(id(current))
            globals_dict = getattr(current, "__globals__", None)
            underlying_func = getattr(current, "__func__", None)
            if underlying_func is not None:
                current = underlying_func
            elif isinstance(globals_dict, dict) and globals_dict.get("__name__", ""):
                return str(globals_dict["__name__"])
            wrapped = getattr(current, "__wrapped__", None)
            if wrapped is not None and underlying_func is None and not (
                isinstance(globals_dict, dict) and globals_dict.get("__name__", "")
            ):
                current = wrapped
                continue
            break
        module_name = getattr(current, "__module__", "")
        return str(module_name or getattr(type(current), "__module__", "") or "")


registry = ToolRegistry()
