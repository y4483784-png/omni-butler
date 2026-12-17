"""Slice 5: terminal and process_manage on the resident worker."""

from __future__ import annotations

import json
import os
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import pytest

REPO = Path(__file__).resolve().parents[2]
VENDOR = REPO / "packages" / "hermes_basic_tools" / "vendor"
SHIMS = REPO / "packages" / "hermes_basic_tools" / "shims"
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from desktop import path_guard
from desktop.tool_worker import execute_claimed, execute_confirmed, parse_confirm


def _env(home: Path) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join((str(VENDOR), str(SHIMS)))
    env["OMNI_DESKTOP_STATE"] = str(home)
    env.pop("PYTHONSAFEPATH", None)
    return env


def _python(code: str) -> str:
    return f"{shlex.quote(sys.executable)} -c {shlex.quote(code)}"


def test_windows_bash_candidates_drops_stubs_and_keeps_git_bash() -> None:
    sys.path.insert(0, str(VENDOR))
    from pm.shell import _staged_bash, windows_bash_candidates

    assert _staged_bash() is None
    env = {"ProgramFiles": r"C:\Program Files"}
    system32 = r"C:\Windows\System32\bash.exe"
    windowsapps = r"C:\Users\me\AppData\Local\Microsoft\WindowsApps\bash.exe"
    git_bash = r"C:\Users\me\AppData\Local\Programs\Git\bin\bash.exe"
    assert system32 not in windows_bash_candidates(system32, env)
    assert windowsapps not in windows_bash_candidates(windowsapps, env)
    assert git_bash in windows_bash_candidates(git_bash, env)


def test_bundled_git_bash_outranks_system_git(monkeypatch: pytest.MonkeyPatch) -> None:
    sys.path.insert(0, str(VENDOR))
    from pm import shell as pm_shell

    bundled = r"C:\app\resources\mingit\usr\bin\bash.exe"
    system = r"C:\Program Files\Git\bin\bash.exe"
    ranked = pm_shell.windows_bash_candidates(
        None,
        {"ProgramFiles": r"C:\Program Files", "HERMES_GIT_BASH_PATH": bundled},
    )
    assert ranked[0] == bundled
    assert system in ranked
    assert ranked.index(bundled) < ranked.index(system)
    plain = pm_shell.windows_bash_candidates(None, {"ProgramFiles": r"C:\Program Files"})
    assert bundled not in plain
    assert system in plain

    monkeypatch.setattr(pm_shell.os, "name", "nt")
    monkeypatch.setenv("ProgramFiles", r"C:\Program Files")
    monkeypatch.setenv("HERMES_GIT_BASH_PATH", bundled)

    def starts(path: str) -> bool:
        return path in {bundled, system}

    monkeypatch.setattr(pm_shell.os.path, "isfile", lambda path: path in {bundled, system})
    monkeypatch.setattr(pm_shell, "_bash_starts", starts)
    assert pm_shell.bash() == bundled

    monkeypatch.delenv("HERMES_GIT_BASH_PATH", raising=False)
    monkeypatch.setattr(pm_shell.os.path, "isfile", lambda path: path == system)
    assert pm_shell.bash() == system

    monkeypatch.setenv("HERMES_GIT_BASH_PATH", bundled)
    monkeypatch.setattr(pm_shell.os.path, "isfile", lambda path: path in {bundled, system})
    monkeypatch.setattr(pm_shell, "_bash_starts", lambda path: path == system)
    assert pm_shell.bash() == system


def test_windows_pipe_spawn_uses_popen_detached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import MagicMock

    sys.path.insert(0, str(VENDOR))
    monkeypatch.setenv("OMNI_DESKTOP_STATE", str(tmp_path))
    from terminal_backends import process_registry as registry_mod
    from terminal_backends.process_registry import process_registry

    captured: dict = {}

    def fake_popen(argv, **kwargs):
        captured["argv"] = argv
        captured["kwargs"] = kwargs
        proc = MagicMock()
        proc.pid = 424242
        return proc

    monkeypatch.setattr(registry_mod, "_IS_WINDOWS", True)
    monkeypatch.setattr(registry_mod, "popen_detached", fake_popen)
    monkeypatch.setattr(process_registry, "_track_started", lambda *args, **kwargs: None)
    monkeypatch.setattr(process_registry, "_safe_host_start_time", lambda pid: 0)
    session = process_registry.spawn_local("printf hi", cwd=str(tmp_path), task_id="pipe", use_pty=False)
    assert session.pid == 424242
    assert "creationflags" not in captured["kwargs"]
    assert "start_new_session" not in captured["kwargs"]
    assert captured["kwargs"]["cwd"] == str(tmp_path)
    assert captured["kwargs"]["stdin"] is subprocess.DEVNULL


def test_windows_detach_flags_include_breakaway(monkeypatch: pytest.MonkeyPatch) -> None:
    sys.path.insert(0, str(VENDOR))
    from hermes_cli import _subprocess_compat as compat

    assert compat.windows_detach_flags() == 0
    monkeypatch.setattr(compat, "IS_WINDOWS", True)
    flags = compat.windows_detach_flags()
    breakaway = compat._CREATE_BREAKAWAY_FROM_JOB
    assert flags & breakaway == breakaway


def test_copied_modules_import_and_the_six_tools_smoke(tmp_path: Path) -> None:
    home = tmp_path / "home"
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "notes.txt").write_text("alpha\n", encoding="utf-8")
    script = r"""
import importlib, json, os
from pathlib import Path

roots = [Path(item) for item in os.environ["PYTHONPATH"].split(os.pathsep) if item]
names = []
for root in roots:
    for path in root.rglob("*.py"):
        if "__pycache__" in path.parts or path.suffix != ".py":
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
from tools.file_tools import patch_tool, read_file_tool, search_tool, write_file_tool
from tools.process_manage_tool import _handle_process
from tools.terminal_tool import terminal_tool
folder = Path(os.environ["SLICE5_DIR"])
read = read_file_tool(str(folder / "notes.txt"), task_id="slice5")
found = search_tool("alpha", path=str(folder), task_id="slice5")
written = write_file_tool(str(folder / "out.txt"), "hello\n", task_id="slice5")
patched = json.loads(patch_tool(path=str(folder / "out.txt"), old_string="hello", new_string="hello!", task_id="slice5"))
ran = json.loads(terminal_tool("printf hi", force=True, task_id="slice5"))
listed = json.loads(_handle_process({"action": "list"}, task_id="slice5"))
floor = json.loads(terminal_tool("rm -rf /", force=True, task_id="slice5"))
assert "alpha" in read and "alpha" in found
assert "bytes_written" in written and patched.get("success") is True
assert ran.get("exit_code") == 0 and "hi" in ran.get("output", "")
assert "processes" in listed
assert floor.get("status") == "blocked" and "hardline" in floor.get("error", "").lower()
print("slice5-smoke-ok")
"""
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=REPO,
        env={**_env(home), "SLICE5_DIR": str(notes)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr + completed.stdout
    assert "slice5-smoke-ok" in completed.stdout


def test_terminal_confirm_runs_and_a_hard_floor_still_blocks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DESKTOP_DEVICE_ID", "4")
    monkeypatch.setenv("OMNI_DESKTOP_STATE", str(tmp_path / "state"))
    state = tmp_path / "state"

    seen: dict[str, str] = {}

    class Transport:
        def post(self, path: str, body: dict) -> dict:
            if path.endswith("/finish"):
                seen["ran"] = body["tool_result"]
            if path.endswith("/commit"):
                return {
                    "kind": "armed",
                    "request_id": "req-t",
                    "device_id": 4,
                    "action": "terminal",
                    "arguments": {"command": "printf confirmed"},
                    "task_run_id": "task-t",
                    "tool_call_id": "call-t",
                }
            return {"kind": "finished"}

    offer = parse_confirm('{"confirm_token":"tok","action":"terminal","fingerprint":"abc"}\n')
    assert offer is not None
    result = execute_confirmed(offer, directory=state, transport=Transport())
    assert result["ok"] is True
    body = json.loads(seen["ran"])
    assert body["exit_code"] == 0 and "confirmed" in body["output"]

    class Floor:
        def post(self, path: str, body: dict) -> dict:
            if path.endswith("/finish"):
                seen["floor"] = body["tool_result"]
            if path.endswith("/commit"):
                return {
                    "kind": "armed",
                    "request_id": "req-f",
                    "device_id": 4,
                    "action": "terminal",
                    "arguments": {"command": "rm -rf /"},
                    "task_run_id": "task-t",
                    "tool_call_id": "call-f",
                }
            return {"kind": "finished"}

    blocked = execute_confirmed(
        {"confirm_token": "tok2", "action": "terminal", "fingerprint": "abd"},
        directory=state,
        transport=Floor(),
    )
    assert blocked["ok"] is True
    assert "hardline" in seen["floor"].lower()


def test_process_reads_skip_the_card_and_kill_waits_for_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DESKTOP_DEVICE_ID", "4")
    home = tmp_path / "state"
    monkeypatch.setenv("OMNI_DESKTOP_STATE", str(home))
    from terminal_backends.process_registry import process_registry
    from tools.terminal_tool import terminal_tool

    process_registry.recover_from_checkpoint()
    started = json.loads(
        terminal_tool(
            _python("import time; print('stay', flush=True); time.sleep(30)"),
            background=True,
            pty=False,
            force=True,
            task_id="task-p",
        )
    )
    session_id = started["session_id"]
    assert "isolated worker" not in json.dumps(started)

    class Read:
        def post(self, path: str, body: dict) -> dict:
            return {"kind": "finished"}

    listed = execute_claimed(
        {
            "request_id": "req-list",
            "device_id": 4,
            "action": "process_manage",
            "arguments": {"action": "list"},
            "task_run_id": "task-p",
            "tool_call_id": "call-list",
        },
        directory=home,
        transport=Read(),
    )
    assert session_id in listed

    submitted = json.loads(
        __import__("tools.process_manage_tool", fromlist=["_handle_process"])._handle_process(
            {"action": "submit", "session_id": session_id, "data": "nope"},
            task_id="task-p",
        )
    )
    text = json.dumps(submitted)
    assert "pty=true" in text
    assert "isolated worker" not in text

    seen: dict[str, str] = {}

    class Kill:
        def post(self, path: str, body: dict) -> dict:
            if path.endswith("/finish"):
                seen["killed"] = body["tool_result"]
            if path.endswith("/commit"):
                return {
                    "kind": "armed",
                    "request_id": "req-k",
                    "device_id": 4,
                    "action": "process_manage",
                    "arguments": {"action": "kill", "session_id": session_id},
                    "task_run_id": "task-p",
                    "tool_call_id": "call-k",
                }
            return {"kind": "finished"}

    killed = execute_confirmed(
        {"confirm_token": "tok-k", "action": "process_manage", "fingerprint": "k"},
        directory=home,
        transport=Kill(),
    )
    assert killed["ok"] is True
    assert "killed" in seen["killed"] or "already_exited" in seen["killed"]


def test_background_output_survives_a_worker_crash(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    marker = tmp_path / "started.json"
    child_py = tmp_path / "child.py"
    child_py.write_text(
        "import sys, time\n"
        "sys.stdout.write('boot\\n')\n"
        "sys.stdout.flush()\n"
        "for i in range(40):\n"
        "    sys.stdout.write('tick %s\\n' % i)\n"
        "    sys.stdout.flush()\n"
        "    time.sleep(0.2)\n",
        encoding="utf-8",
    )
    code = f"{shlex.quote(sys.executable)} {shlex.quote(str(child_py))}"
    child_script = r"""
import json, os, signal, sys
from terminal_backends.process_registry import process_registry
from tools.terminal_tool import terminal_tool
process_registry.recover_from_checkpoint()
body = json.loads(terminal_tool(os.environ["SLICE5_CMD"], background=True, pty=False, force=True, task_id="crash"))
open(os.environ["SLICE5_MARKER"], "w", encoding="utf-8").write(json.dumps(body))
os.kill(os.getpid(), signal.SIGKILL)
"""
    env = _env(home)
    env["SLICE5_CMD"] = code
    env["SLICE5_MARKER"] = str(marker)
    worker = subprocess.Popen(
        [sys.executable, "-c", child_script],
        cwd=REPO,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    deadline = time.time() + 20
    while time.time() < deadline and not marker.exists():
        if worker.poll() is not None and not marker.exists():
            raise AssertionError(worker.stderr.read().decode("utf-8", errors="replace"))
        time.sleep(0.05)
    worker.wait(timeout=10)
    started = json.loads(marker.read_text(encoding="utf-8"))
    pid = int(started["pid"])
    assert os.path.isdir(f"/proc/{pid}")
    log = home / "logs" / "process-output" / f"{started['session_id']}.log"
    deadline = time.time() + 10
    before = ""
    while time.time() < deadline:
        if log.is_file():
            before = log.read_text(encoding="utf-8", errors="replace")
            if "boot" in before:
                break
        time.sleep(0.05)
    assert "boot" in before
    time.sleep(0.6)
    after = log.read_text(encoding="utf-8", errors="replace")
    assert len(after) > len(before)

    adopt = subprocess.run(
        [sys.executable, "-c", r"""
import json, os
from terminal_backends.process_registry import process_registry
from tools.process_manage_tool import _handle_process
process_registry.recover_from_checkpoint()
sid = os.environ["SLICE5_SID"]
listed = _handle_process({"action": "list"}, task_id="crash")
polled = _handle_process({"action": "poll", "session_id": sid}, task_id="crash")
logged = _handle_process({"action": "log", "session_id": sid}, task_id="crash")
waited = _handle_process({"action": "wait", "session_id": sid, "timeout": 1}, task_id="crash")
typed = _handle_process({"action": "submit", "session_id": sid, "data": "x"}, task_id="crash")
killed = _handle_process({"action": "kill", "session_id": sid}, task_id="crash")
print(json.dumps({
    "listed": listed, "polled": polled, "logged": logged,
    "waited": waited, "typed": typed, "killed": killed,
}))
"""],
        cwd=REPO,
        env={**_env(home), "SLICE5_SID": started["session_id"]},
        capture_output=True,
        text=True,
        check=False,
    )
    assert adopt.returncode == 0, adopt.stderr
    body = json.loads(adopt.stdout)
    assert started["session_id"] in body["listed"]
    assert "boot" in body["logged"]
    assert "recovered after a restart" in body["typed"]
    assert "isolated worker" not in body["typed"]
    assert "killed" in body["killed"] or "already_exited" in body["killed"]
    deadline = time.time() + 5
    while time.time() < deadline and os.path.isdir(f"/proc/{pid}"):
        time.sleep(0.05)
    assert not os.path.isdir(f"/proc/{pid}")


def test_a_reused_pid_is_not_signaled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OMNI_DESKTOP_STATE", str(tmp_path / "state"))
    from terminal_backends.process_registry import process_registry
    from tools.process_manage_tool import _handle_process
    from tools.terminal_tool import terminal_tool

    process_registry.recover_from_checkpoint()
    started = json.loads(
        terminal_tool(
            _python("import time; print('hold', flush=True); time.sleep(30)"),
            background=True,
            pty=False,
            force=True,
            task_id="reuse",
        )
    )
    session = process_registry.get(started["session_id"])
    assert session is not None
    session.host_start_time = 1
    result = json.loads(_handle_process({"action": "kill", "session_id": session.id}, task_id="reuse"))
    assert os.path.isdir(f"/proc/{started['pid']}")
    assert "killed" not in json.dumps(result) or result.get("status") != "killed"
    session.host_start_time = process_registry._safe_host_start_time(started["pid"])
    finished = json.loads(_handle_process({"action": "kill", "session_id": session.id}, task_id="reuse"))
    assert finished.get("status") in {"killed", "already_exited"}


def test_large_terminal_output_is_truncated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OMNI_DESKTOP_STATE", str(tmp_path / "state"))
    from tools.terminal_tool import terminal_tool

    code = "print('Z'*80000)"
    body = json.loads(terminal_tool(_python(code), force=True, task_id="big"))
    output = body.get("output") or ""
    assert "TRUNCATED" in output
    assert "Z" * 80000 not in output
    assert body.get("exit_code") == 0


def test_empty_allowlist_allows_an_ordinary_workdir_and_a_set_list_does_not(tmp_path: Path) -> None:
    inside = tmp_path / "work"
    inside.mkdir()
    assert path_guard.refusal("terminal", {"command": "true", "workdir": str(inside)}, [], str(inside)) is None
    assert path_guard.refusal("terminal", {"command": "true", "workdir": "/etc"}, [str(inside)], str(inside)) == (
        "路径不在允许的目录内。"
    )


def test_only_a_live_pty_accepts_submit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("ptyprocess")
    monkeypatch.setenv("OMNI_DESKTOP_STATE", str(tmp_path / "state"))
    from terminal_backends.process_registry import process_registry
    from tools.process_manage_tool import _handle_process
    from tools.terminal_tool import terminal_tool

    process_registry.recover_from_checkpoint()
    started = json.loads(
        terminal_tool(
            "cat",
            background=True,
            pty=True,
            force=True,
            task_id="pty",
        )
    )
    assert started.get("pty_fallback") in (None, "")
    typed = json.loads(
        _handle_process({"action": "submit", "session_id": started["session_id"], "data": "hello"}, task_id="pty")
    )
    assert typed.get("status") != "error"
    time.sleep(0.4)
    logged = json.loads(_handle_process({"action": "log", "session_id": started["session_id"]}, task_id="pty"))
    assert "hello" in json.dumps(logged)
    _handle_process({"action": "kill", "session_id": started["session_id"]}, task_id="pty")


def _server_cards(session_id: int) -> list[dict]:
    from app.core.db import SessionLocal
    from app.models.models import Message

    db = SessionLocal()
    try:
        rows = (
            db.query(Message)
            .filter(Message.session_id == session_id, Message.schedule_card != "")
            .all()
        )
        return [json.loads(row.schedule_card) for row in rows]
    finally:
        db.close()


def _server_pass(name: str, arguments: dict) -> tuple[int, str, str, str, list[dict], int, str]:
    from test_desktop_io import _call, _drive, _enroll, _job, _open_running, _session, _user

    user_id = _user()
    session_id = _session(user_id)
    device_id, token = _enroll(user_id, f"desk-{session_id}")
    task_id, generation = _open_running(user_id, session_id, name, arguments)
    _drive(user_id, task_id, generation)
    state, result = _call(task_id)
    return user_id, _job(task_id).status, state, result or "", _server_cards(session_id), device_id, token


def _commit_card(user_id: int, token: str, device_id: int, card: dict) -> dict:
    from app.agents.harness.desktop_channel import recognize_package
    from app.core.db import SessionLocal, set_rls_context
    from app.services.local_action import commit_package

    proof = recognize_package(token)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        return commit_package(
            db,
            user_id=user_id,
            token=card["confirm_token"],
            action=card["action"],
            fingerprint=card["fingerprint"],
            device_id=device_id,
            proof=proof,
        )
    finally:
        db.close()


def test_the_server_opens_a_card_for_process_writes() -> None:
    from app.agents.tools.registry import ensure_builtin_tools

    ensure_builtin_tools()
    for action in ("write", "submit", "close", "kill"):
        arguments = {"action": action, "session_id": f"s-{action}-{uuid4().hex}"}
        if action in {"write", "submit"}:
            arguments["data"] = "hi"
        user_id, status, state, _result, cards, device_id, token = _server_pass("process_manage", arguments)
        assert status == "waiting_person", action
        assert state == "awaiting_confirm", action
        assert len(cards) == 1, action
        card = cards[0]
        assert card["action"] == "process_manage"
        assert card["mode"] == "desktop"
        assert card["phase"] == "draft"
        assert action in card["summary"]
        body = _commit_card(user_id, token, device_id, card)
        assert body["kind"] == "armed"
        assert body["action"] == "process_manage"
        assert body["device_id"] == device_id
        assert body["arguments"]["action"] == action
        assert body["arguments"]["session_id"] == arguments["session_id"]

    for action, arguments in (
        ("list", {"action": "list"}),
        ("poll", {"action": "poll", "session_id": "s-1"}),
        ("log", {"action": "log", "session_id": "s-1"}),
        ("wait", {"action": "wait", "session_id": "s-1"}),
    ):
        _user_id, status, state, _result, cards, _device_id, _token = _server_pass(
            "process_manage", arguments
        )
        assert status == "waiting_resource", action
        assert state == "awaiting_desktop", action
        assert cards == [], action

    _user_id, _status, state, result, cards, _device_id, _token = _server_pass(
        "process_manage",
        {"action": "handoff", "session_id": "s-1"},
    )
    assert state == "result"
    assert json.loads(result)["error"].startswith("handoff is only available")
    assert cards == []

    for name, arguments in (
        ("write_file", {"path": "notes.txt", "content": "hello"}),
        ("patch", {"path": "notes.txt", "old_string": "a", "new_string": "b"}),
        ("terminal", {"command": "true"}),
    ):
        _user_id, status, state, _result, cards, _device_id, _token = _server_pass(name, arguments)
        assert status == "waiting_person", name
        assert state == "awaiting_confirm", name
        assert len(cards) == 1, name
        assert cards[0]["action"] == name
