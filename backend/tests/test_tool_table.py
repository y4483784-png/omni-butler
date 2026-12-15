"""Slice 1: one tool table, argument refusal, and no bridge tools while nothing is deferred."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.agents.harness.constitution import load_constitution
from app.agents.harness.types import ToolContext, ToolResult
from app.agents.tools.registry import (
    BASIC_TOOLS,
    ToolRow,
    _REGISTRY,
    always_confirm_names,
    deferred_count,
    dispatch_refusal,
    ensure_builtin_tools,
    get_row,
    get_tool,
    model_rows,
    needs_confirm,
    package_action_names,
    register,
)
from app.core.db import SessionLocal, set_rls_context
from app.core.llm import ModelTurn, ToolCallSpec
from app.models.models import ScheduleConfirmClaim, Session as ChatSession, TaskRun, TaskStep, ToolCall, User
from app.services.local_action import LOCAL_ACTIONS
from app.services.loop_round import job_tools
from app.tasks.job import set_executor

ROOT = Path(__file__).resolve().parents[2]
_ALLOW = (
    "kb",
    "web",
    "web_fetch",
    "calendar",
    "sandbox",
    "mail_send",
    "errand_place",
    "desktop_run",
    "read_file",
    "search_files",
    "write_file",
    "patch",
)
_HANDOFF = '{"error": "handoff is only available to a running subagent with a live parent; you are not one."}'


@pytest.fixture(autouse=True)
def _no_executor():
    set_executor(None)
    yield
    set_executor(None)


def _names(web_constraint: str) -> list[str]:
    return [
        item["function"]["name"]
        for item in job_tools(constitution=load_constitution(), web_constraint=web_constraint)
    ]


def test_one_table_lists_the_same_tools():
    ensure_builtin_tools()
    assert _names("allow") == list(_ALLOW)
    assert _names("forbid") == [name for name in _ALLOW if name not in {"web", "web_fetch"}]
    assert "tool_search" not in _names("allow")
    assert "tool_describe" not in _names("allow")
    assert "tool_call" not in _names("allow")
    assert deferred_count() == 0
    assert always_confirm_names() == ("mail.send", "errand.place", "desktop.run", "write_file", "patch")
    assert package_action_names() == ("desktop.run", "write_file", "patch")
    assert LOCAL_ACTIONS == ("desktop.run",)
    assert get_tool("desktop.run") is None
    assert get_row("desktop.run").runner == "package"
    assert get_row("desktop.run").confirm == "always"
    assert get_row("write_file").confirm == "always"
    assert get_row("patch").confirm == "always"
    assert get_row("write_file").effect == "write"
    assert get_tool("write_file") is None
    assert get_row("mail.send").runner == "server"
    kb = get_tool("kb")
    assert kb is not None and kb.effect == "read" and kb.local is False and kb.confirm == "never"
    assert get_row("calendar").confirm == "conditional"
    assert needs_confirm("calendar", {"action": "create"}) is True
    assert needs_confirm("calendar", {"action": "list"}) is False
    assert needs_confirm("web", {}) is False
    assert tuple(load_constitution()["allowed_tools"]) == ("kb", "web", "web_fetch", "calendar", "sandbox")
    assert [row.name for row in model_rows("allow")] == [
        "kb",
        "web",
        "web_fetch",
        "calendar",
        "sandbox",
        "mail.send",
        "errand.place",
        "desktop.run",
        "read_file",
        "search_files",
        "write_file",
        "patch",
    ]
    for name in BASIC_TOOLS:
        if name in {"read_file", "search_files"}:
            row = get_row(name)
            assert row is not None
            assert row.confirm == "never"
            assert row.effect == "read"
            assert row.runner == "package"
            assert row.device_bound is True
            assert row.visibility == "always"
            continue
        if name in {"write_file", "patch"}:
            row = get_row(name)
            assert row is not None
            assert row.confirm == "always"
            assert row.effect == "write"
            assert row.runner == "package"
            assert row.visibility == "always"
            continue
        assert get_row(name) is None
    by_name = {
        item["function"]["name"]: item["function"]["parameters"]
        for item in job_tools(constitution=load_constitution(), web_constraint="allow")
    }
    assert by_name["kb"] == {"type": "object"}
    assert by_name["web"]["required"] == ["query"]
    assert dispatch_refusal("web", {}) is None


def test_a_deferred_row_turns_the_bridge_on_without_hiding_the_table():
    ensure_builtin_tools()
    register(
        ToolRow(
            name="plugin_probe",
            model_name="plugin_probe",
            description="deferred probe",
            parameters={"type": "object"},
            runner="server",
            effect="read",
            confirm="never",
            visibility="deferred",
            device_bound=False,
            execute=None,
        )
    )
    try:
        assert deferred_count() == 1
        names = _names("allow")
        assert names[: len(_ALLOW)] == list(_ALLOW)
        assert names[-3:] == ["tool_search", "tool_describe", "tool_call"]
        assert "plugin_probe" not in names
        for name in BASIC_TOOLS:
            row = get_row(name)
            assert row is None or row.visibility == "always"
    finally:
        _REGISTRY.pop("plugin_probe", None)


def test_a_basic_tool_cannot_be_deferred():
    with pytest.raises(ValueError, match="read_file stays visible"):
        register(
            ToolRow(
                name="read_file",
                model_name="read_file",
                description="read",
                parameters={"type": "object"},
                runner="package",
                effect="read",
                confirm="never",
                visibility="deferred",
                device_bound=True,
                execute=None,
            )
        )


def _user() -> int:
    db = SessionLocal()
    try:
        external_id = f"tool-table-{uuid4().hex}"
        user = User(external_id=external_id, name=external_id, is_active=1, password_hash="")
        db.add(user)
        db.commit()
        db.refresh(user)
        return int(user.id)
    finally:
        db.close()


def _deliver(user_id: int, session_id: int, goal: str) -> None:
    from app.services.resume import enqueue_job

    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        enqueue_job(db, user_id=user_id, session_id=session_id, goal=goal, web="allow")
    finally:
        db.close()


def _calls(session_id: int) -> list[ToolCall]:
    db = SessionLocal()
    try:
        job = db.query(TaskRun).filter(TaskRun.session_id == session_id, TaskRun.kind == "job").one()
        step = db.query(TaskStep).filter(TaskStep.task_run_id == job.id).order_by(TaskStep.seq.asc()).first()
        return (
            db.query(ToolCall)
            .filter(ToolCall.task_step_id == step.id)
            .order_by(ToolCall.position.asc())
            .all()
        )
    finally:
        db.close()


def _claim_count(session_id: int) -> int:
    db = SessionLocal()
    try:
        return db.query(ScheduleConfirmClaim).filter(ScheduleConfirmClaim.session_id == session_id).count()
    finally:
        db.close()


def test_missing_required_arguments_return_before_a_claim():
    ran: list[str] = []

    def execute(_ctx: ToolContext, _args: dict) -> ToolResult:
        ran.append("ran")
        return ToolResult(ok=True)

    register(
        ToolRow(
            name="needs_path",
            model_name="needs_path",
            description="needs a path",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            runner="server",
            effect="write",
            confirm="always",
            visibility="always",
            device_bound=False,
            execute=execute,
        )
    )
    user_id = _user()
    db = SessionLocal()
    try:
        row = ChatSession(user_id=user_id, title="tool table")
        db.add(row)
        db.commit()
        db.refresh(row)
        session_id = int(row.id)
    finally:
        db.close()
    answers = [
        ModelTurn(content="", reasoning="", tool_calls=(ToolCallSpec("call-a", "needs_path", "{}"),), finish="tool_calls"),
        ModelTurn(content="done", reasoning="", tool_calls=(), finish="stop"),
    ]

    def executor(_messages, _tools):
        return answers.pop(0)

    set_executor(executor)
    try:
        with patch("app.agents.harness.gateway.invoke", side_effect=AssertionError("invoked")):
            _deliver(user_id, session_id, "write it")
        saved = _calls(session_id)[0]
        assert saved.state == "result"
        body = json.loads(saved.result)
        assert "missing required argument" in body["error"]
        assert "needs_path" in body["error"]
        assert _claim_count(session_id) == 0
        assert ran == []
    finally:
        _REGISTRY.pop("needs_path", None)


def test_handoff_refusal_returns_before_a_claim():
    def refuse(arguments: dict) -> str | None:
        if str(arguments.get("action") or "") == "handoff":
            return _HANDOFF
        return None

    register(
        ToolRow(
            name="process_manage",
            model_name="process_manage",
            description="process",
            parameters={
                "type": "object",
                "properties": {"action": {"type": "string"}},
                "required": ["action"],
            },
            runner="package",
            effect="write",
            confirm="conditional",
            visibility="always",
            device_bound=True,
            execute=None,
            confirm_predicate=lambda arguments: str(arguments.get("action") or "") in {"write", "submit", "close", "kill"},
            pre_dispatch_refusal=refuse,
        )
    )
    user_id = _user()
    db = SessionLocal()
    try:
        row = ChatSession(user_id=user_id, title="handoff")
        db.add(row)
        db.commit()
        db.refresh(row)
        session_id = int(row.id)
    finally:
        db.close()
    answers = [
        ModelTurn(
            content="",
            reasoning="",
            tool_calls=(ToolCallSpec("call-a", "process_manage", json.dumps({"action": "handoff"})),),
            finish="tool_calls",
        ),
        ModelTurn(content="done", reasoning="", tool_calls=(), finish="stop"),
    ]

    def executor(_messages, _tools):
        return answers.pop(0)

    set_executor(executor)
    try:
        with patch("app.agents.harness.gateway.invoke", side_effect=AssertionError("invoked")):
            _deliver(user_id, session_id, "hand it off")
        saved = _calls(session_id)[0]
        assert saved.state == "result"
        assert json.loads(saved.result) == json.loads(_HANDOFF)
        assert _claim_count(session_id) == 0
        assert "process_manage" not in _names("allow")
    finally:
        _REGISTRY.pop("process_manage", None)


def test_slice1_modules_import_in_a_clean_process():
    vendor = ROOT / "packages" / "hermes_basic_tools" / "vendor"
    shims = ROOT / "packages" / "hermes_basic_tools" / "shims"
    script = r"""
import importlib
modules = [
    "tools.arg_validation",
    "tools.arg_coercion",
    "tools.deferral",
    "tools.tool_search_catalog",
    "tools.schema_sanitizer",
]
for name in modules:
    importlib.import_module(name)
from tools.arg_validation import check_tool_args
from tools.registry import ToolEntry, builtin_probe
entry = ToolEntry(
    name="needs_path",
    toolset="product",
    schema={"name": "needs_path", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    handler=builtin_probe,
)
refusal, _unknown, _valid = check_tool_args(entry, {})
assert refusal and "missing required argument" in refusal
from tools.arg_coercion import coerce_tool_args
assert coerce_tool_args("missing", {}) == {}
from tools.tool_search_catalog import _tokenize, BRIDGE_TOOL_NAMES
assert _tokenize("Issues")
assert BRIDGE_TOOL_NAMES == {"tool_search", "tool_describe", "tool_call"}
from tools.deferral import is_bridge_tool
assert is_bridge_tool("tool_search") is True
assert is_bridge_tool("read_file") is False
print("smoke-ok")
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join((str(vendor), str(shims)))
    env.pop("PYTHONSAFEPATH", None)
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "smoke-ok" in completed.stdout


def test_slice3_modules_import_in_a_clean_process(tmp_path):
    vendor = ROOT / "packages" / "hermes_basic_tools" / "vendor"
    shims = ROOT / "packages" / "hermes_basic_tools" / "shims"
    folder = tmp_path / "notes"
    folder.mkdir()
    (folder / "notes.txt").write_text("alpha\nomega\n", encoding="utf-8")
    script = r"""
import importlib
import os
from pathlib import Path

roots = [Path(item) for item in os.environ["PYTHONPATH"].split(os.pathsep) if item]
names = []
for root in roots:
    for path in root.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(root).with_suffix("")
        parts = list(rel.parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        if parts:
            names.append(".".join(parts))
failed = []
for name in sorted(set(names)):
    try:
        importlib.import_module(name)
    except Exception as exc:
        failed.append(f"{name}: {type(exc).__name__}: {exc}")
if failed:
    raise SystemExit("\n".join(failed))
from tools.file_tools import read_file_tool, search_tool
folder = os.environ["SLICE3_DIR"]
body = read_file_tool(str(Path(folder) / "notes.txt"), task_id="slice3")
found = search_tool("alpha", path=folder, task_id="slice3")
assert "alpha" in body and "alpha" in found, (body, found)
print("slice3-smoke-ok")
"""
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join((str(vendor), str(shims)))
    env["SLICE3_DIR"] = str(folder)
    env.pop("PYTHONSAFEPATH", None)
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr + completed.stdout
    assert "slice3-smoke-ok" in completed.stdout
