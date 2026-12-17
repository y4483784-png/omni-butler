from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from app.agents.tools.registry import ensure_builtin_tools, ensure_hermes_path
from app.core.db import SessionLocal, set_rls_context
from app.tasks.job import _reject_uninvoked
from desktop import path_guard
from desktop.file_state_disk import save as save_file_state
from desktop.result_outbox import LOST_RESULT, begin_inflight
from desktop.tool_worker import execute_confirmed, parse_confirm, recover_local
from test_desktop_io import _admin, _card, _drive, _enroll, _headers, _job, _open_running, _session

ensure_hermes_path()
from tools.file_tools import patch_tool, read_file_tool, write_file_tool


def _fresh(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    stamp = time.time() + 5
    os.utime(path, (stamp, stamp))


def test_skill_locks_come_from_the_usage_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OMNI_DESKTOP_STATE", str(tmp_path))
    from tools.skill_usage import locked_skill_names

    assert locked_skill_names(strict=True) == []
    catalog = tmp_path / "skills"
    catalog.mkdir()
    (catalog / ".usage.json").write_text('{"notes": {"locked": true}}', encoding="utf-8")
    assert locked_skill_names(strict=True) == ["notes"]
    (catalog / ".usage.json").write_text("[", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        locked_skill_names(strict=True)


def test_write_refuses_until_the_task_has_read_the_file(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    _fresh(target, "alpha\n")
    refused = json.loads(write_file_tool(str(target), "beta\n", task_id="read-first"))
    assert refused.get("stale_write_blocked") is True
    assert target.read_text(encoding="utf-8") == "alpha\n"
    assert "alpha" in read_file_tool(str(target), task_id="read-first")
    written = json.loads(write_file_tool(str(target), "beta\n", task_id="read-first"))
    assert "error" not in written
    assert target.read_text(encoding="utf-8") == "beta\n"


def test_an_external_edit_blocks_the_overwrite(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    _fresh(target, "alpha\n")
    read_file_tool(str(target), task_id="stale")
    _fresh(target, "external\n")
    refused = json.loads(write_file_tool(str(target), "beta\n", task_id="stale"))
    assert refused.get("stale_write_blocked") is True
    assert target.read_text(encoding="utf-8") == "external\n"


def test_file_state_survives_a_new_process(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    state = tmp_path / "state"
    _fresh(target, "alpha\n")
    from tools.file_tools_read_tracking import import_tracker
    import_tracker("task-9", {})
    read_file_tool(str(target), task_id="task-9")
    save_file_state(state, "task-9")
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(
        [
            str(REPO / "packages" / "hermes_basic_tools" / "shims"),
            str(REPO / "packages" / "hermes_basic_tools" / "vendor"),
            str(REPO),
        ]
    )
    env["STATE"] = str(state)
    env["TARGET"] = str(target)
    env["HERMES_HOME"] = str(tmp_path / "hermes")
    completed = subprocess.run(
        [sys.executable, "-c", _CHILD],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    written = json.loads(completed.stdout)
    assert written.get("stale_write_blocked") is not True
    assert "error" not in written
    assert target.read_text(encoding="utf-8") == "rewritten\n"


_CHILD = r"""
import json, os
from pathlib import Path
from desktop.file_state_disk import load
from tools.file_tools import write_file_tool
load(Path(os.environ["STATE"]), "task-9")
print(write_file_tool(os.environ["TARGET"], "rewritten\n", task_id="task-9"))
"""


def test_protected_instruction_files_stay_refused(tmp_path: Path) -> None:
    target = tmp_path / "AGENTS.md"
    target.write_text("keep\n", encoding="utf-8")
    refused = write_file_tool(str(target), "changed\n", task_id="protect")
    assert "BLOCKED" in refused
    assert "protected agent-instruction" in refused
    assert target.read_text(encoding="utf-8") == "keep\n"
    patched = patch_tool(path=str(target), old_string="keep", new_string="changed", task_id="protect")
    assert "BLOCKED" in patched
    assert target.read_text(encoding="utf-8") == "keep\n"
    assert path_guard.refusal("write_file", {"path": str(target)}, [], str(tmp_path)) is None


def test_invalid_json_is_not_written(tmp_path: Path) -> None:
    target = tmp_path / "notes.json"
    refused = json.loads(write_file_tool(str(target), "{", task_id="lint"))
    assert "syntax validation" in refused["error"]
    assert target.exists() is False


def test_patch_matches_a_fuzzy_line(tmp_path: Path) -> None:
    target = tmp_path / "notes.txt"
    target.write_text("alpha  beta\n", encoding="utf-8")
    read_file_tool(str(target), task_id="fuzzy")
    result = json.loads(
        patch_tool(path=str(target), old_string="alpha beta", new_string="gamma", task_id="fuzzy")
    )
    assert "error" not in result
    assert target.read_text(encoding="utf-8") == "gamma\n"


def test_v4a_paths_honor_the_allowlist_and_an_empty_list_does_not(tmp_path: Path) -> None:
    inside = tmp_path / "work"
    outside = tmp_path / "other"
    inside.mkdir()
    outside.mkdir()
    kept = outside / "secret.txt"
    kept.write_text("secret\n", encoding="utf-8")
    patch = f"*** Update File: {kept}\n@@\n-secret\n+nope\n"
    assert path_guard.refusal("patch", {"patch": patch}, [str(inside)], str(tmp_path)) == "路径不在允许的目录内。"
    assert kept.read_text(encoding="utf-8") == "secret\n"
    ordinary = inside / "notes.txt"
    assert path_guard.refusal("write_file", {"path": str(ordinary)}, [], str(tmp_path)) is None
    written = json.loads(write_file_tool(str(ordinary), "hello\n", task_id="empty-allow"))
    assert "error" not in written
    assert ordinary.read_text(encoding="utf-8") == "hello\n"
    escaped = "*** Update File: ../outside.txt\n"
    assert path_guard.refusal("patch", {"patch": escaped}, [str(inside)], str(inside)) == "路径不在允许的目录内。"


def test_two_live_registrations_do_not_block_a_write(plain_client: TestClient) -> None:
    assert plain_client is not None
    ensure_builtin_tools()
    user_id = _admin()
    _enroll(user_id, "old-desk")
    right_id, right_token = _enroll(user_id, "current-desk")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        row = SimpleNamespace(
            name="write_file",
            claim_token="",
            arguments=json.dumps({"path": f"notes-{user_id}.txt", "content": "hello"}),
        )
        assert _reject_uninvoked(db, row, user_id) is None
    finally:
        db.close()
    session_id = _session(user_id)
    target_name = f"notes-{uuid4().hex}.txt"
    task_id, generation = _open_running(
        user_id,
        session_id,
        "write_file",
        {"path": target_name, "content": "hello"},
    )
    assert _drive(user_id, task_id, generation) == "leave"
    assert _job(task_id).status == "waiting_person"
    card = _card(session_id)
    assert card["action"] == "write_file"
    assert "device_id" not in card
    assert "hello" not in json.dumps(card)
    committed = plain_client.post(
        "/api/desktop/commit",
        json={
            "action": "write_file",
            "device_id": right_id,
            "confirm_token": card["confirm_token"],
            "fingerprint": card["fingerprint"],
        },
        headers=_headers(right_token),
    )
    assert committed.status_code == 200, committed.text
    body = committed.json()
    assert body["kind"] == "armed"
    assert body["device_id"] == right_id
    assert body["task_run_id"] == task_id
    assert body["arguments"]["content"] == "hello"
    assert body["tool_call_id"]


def test_worker_writes_the_server_bytes_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DESKTOP_DEVICE_ID", "4")
    target = tmp_path / "out.txt"
    state = tmp_path / "state"
    posts: list[tuple[str, dict]] = []

    class Transport:
        def post(self, path: str, body: dict) -> dict:
            posts.append((path, dict(body)))
            if path.endswith("/commit"):
                assert body["device_id"] == 4
                assert "local_target" not in body
                return {
                    "kind": "armed",
                    "request_id": "req-w",
                    "device_id": 4,
                    "device_label": "desk",
                    "action": "write_file",
                    "arguments": {"path": str(target), "content": "server-bytes"},
                    "task_run_id": None,
                    "tool_call_id": "call-w",
                }
            assert path.endswith("/finish")
            assert "server-bytes" in body["tool_result"] or "error" not in body["tool_result"]
            return {"kind": "finished"}

    offer = parse_confirm(
        '{"confirm_token":"tok","action":"write_file","fingerprint":"abc","device_id":99}\n'
    )
    assert offer == {"confirm_token": "tok", "action": "write_file", "fingerprint": "abc"}
    first = execute_confirmed(offer, directory=state, transport=Transport())
    assert first["ok"] is True
    assert target.read_text(encoding="utf-8") == "server-bytes"

    class Repeat:
        def post(self, path: str, body: dict) -> dict:
            posts.append((path, dict(body)))
            assert path.endswith("/commit")
            return {
                "kind": "already_armed",
                "request_id": "req-w",
                "device_id": 4,
                "action": "write_file",
                "arguments": {"path": str(target), "content": "second"},
                "task_run_id": None,
                "tool_call_id": "call-w",
            }

    second = execute_confirmed(offer, directory=state, transport=Repeat())
    assert second["kind"] == "already_armed"
    assert second["ok"] is True
    assert target.read_text(encoding="utf-8") == "server-bytes"
    assert [path for path, _body in posts].count("/api/desktop/finish") == 1


def test_a_crashed_confirm_is_not_written_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DESKTOP_DEVICE_ID", "4")
    state = tmp_path / "state"
    target = tmp_path / "out.txt"
    begin_inflight(
        state,
        {
            "request_id": "req-lost",
            "channel": "confirm",
            "action": "write_file",
            "arguments": {"path": str(target), "content": "should-not-land"},
            "device_id": 4,
            "confirm_token": "tok",
            "fingerprint": "abc",
            "mutating": True,
        },
    )
    posts: list[tuple[str, dict]] = []

    class Transport:
        def post(self, path: str, body: dict) -> dict:
            posts.append((path, dict(body)))
            return {"kind": "finished"}

    recover_local(Transport(), state)
    assert target.exists() is False
    finish = [body for path, body in posts if path.endswith("/finish")]
    assert len(finish) == 1
    assert finish[0]["tool_result"] == LOST_RESULT
    assert not any(path.endswith("/work/finish") for path, _body in posts)


def test_a_confirm_armed_before_inflight_is_reported_lost_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DESKTOP_DEVICE_ID", "4")
    target = tmp_path / "out.txt"
    state = tmp_path / "state"
    posts: list[tuple[str, dict]] = []

    class Transport:
        def post(self, path: str, body: dict) -> dict:
            posts.append((path, dict(body)))
            if path.endswith("/commit"):
                return {
                    "kind": "already_armed",
                    "request_id": "req-before-inflight",
                    "device_id": 4,
                    "action": "write_file",
                    "arguments": {"path": str(target), "content": "should-not-land"},
                    "task_run_id": None,
                    "tool_call_id": "call-lost",
                }
            return {"kind": "finished"}

    offer = parse_confirm(
        '{"confirm_token":"tok","action":"write_file","fingerprint":"abc"}\n'
    )
    assert offer is not None
    first = execute_confirmed(offer, directory=state, transport=Transport())
    assert first["ok"] is True
    assert first["kind"] == "finished"
    assert target.exists() is False
    finish = [body for path, body in posts if path.endswith("/finish")]
    assert len(finish) == 1
    assert finish[0]["tool_result"] == LOST_RESULT

    second = execute_confirmed(offer, directory=state, transport=Transport())
    assert second["kind"] == "already_armed"
    assert second["ok"] is True
    assert target.exists() is False
    assert [path for path, _body in posts].count("/api/desktop/finish") == 1
