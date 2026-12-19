"""Slice 3: read_file and search_files are picked up with no confirmation card."""

from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from app.agents.tools.registry import ensure_builtin_tools, needs_confirm
from app.core.db import SessionLocal
from app.models.models import DesktopWorkItem, Message
from app.services.local_action import bound_tool_result
from desktop import path_guard
from desktop.file_state_disk import load as load_file_state
from desktop.file_state_disk import save as save_file_state
from desktop.result_outbox import LOST_RESULT, begin_inflight, recover
from desktop.tool_worker import execute_claimed
from test_desktop_io import (
    _admin,
    _call,
    _drive,
    _enroll,
    _headers,
    _job,
    _open_running,
    _session,
    _user,
    _work,
)


class _Transport:
    def __init__(self, client: TestClient, token: str) -> None:
        self.client = client
        self.token = token

    def post(self, path: str, body: dict) -> dict:
        response = self.client.post(path, json=body, headers=_headers(self.token))
        assert response.status_code == 200, response.text
        return response.json()


def _cards(session_id: int) -> int:
    db = SessionLocal()
    try:
        return (
            db.query(Message)
            .filter(Message.session_id == session_id, Message.schedule_card != "")
            .count()
        )
    finally:
        db.close()


def _work_count(task_id: int) -> int:
    db = SessionLocal()
    try:
        return db.query(DesktopWorkItem).filter(DesktopWorkItem.task_run_id == task_id).count()
    finally:
        db.close()


def test_read_and_search_are_picked_up_without_a_card(plain_client: TestClient, tmp_path, monkeypatch):
    ensure_builtin_tools()
    folder = tmp_path / "notes"
    folder.mkdir()
    (folder / "notes.txt").write_text("alpha\nomega\n", encoding="utf-8")
    (folder / "other.txt").write_text("alpha sits here\n", encoding="utf-8")
    monkeypatch.setenv("OMNI_PATH_ALLOWLIST", "")
    monkeypatch.setenv("OMNI_WORKDIR", str(folder))
    user_id = _admin()
    session_id = _session(user_id)
    _enroll(user_id, "history")
    device_id, token = _enroll(user_id, "running")
    monkeypatch.setenv("DESKTOP_DEVICE_ID", str(device_id))
    read_id, read_generation = _open_running(
        user_id, session_id, "read_file", {"path": str(folder / "notes.txt")}
    )
    assert needs_confirm("read_file", {"path": str(folder / "notes.txt")}) is False
    assert _drive(user_id, read_id, read_generation) == "leave"
    assert _job(read_id).status == "waiting_resource"
    assert _call(read_id)[0] == "awaiting_desktop"
    assert _work(read_id).device_id is None
    assert _cards(session_id) == 0
    claimed = plain_client.post(
        "/api/desktop/work/claim",
        json={"device_id": device_id},
        headers=_headers(token),
    )
    assert claimed.status_code == 200, claimed.text
    body = claimed.json()
    assert body["device_id"] == device_id
    result = execute_claimed(body, directory=tmp_path / "state", transport=_Transport(plain_client, token))
    assert "alpha" in result
    assert _call(read_id) == ("result", result)
    assert _cards(session_id) == 0

    search_session = _session(user_id)
    search_id, search_generation = _open_running(
        user_id,
        search_session,
        "search_files",
        {"pattern": "alpha", "path": str(folder)},
    )
    assert needs_confirm("search_files", {"pattern": "alpha", "path": str(folder)}) is False
    assert _drive(user_id, search_id, search_generation) == "leave"
    assert _call(search_id)[0] == "awaiting_desktop"
    claimed = plain_client.post(
        "/api/desktop/work/claim",
        json={"device_id": device_id},
        headers=_headers(token),
    )
    body = claimed.json()
    found = execute_claimed(body, directory=tmp_path / "state", transport=_Transport(plain_client, token))
    assert "notes.txt" in found
    assert _call(search_id)[1] == found
    assert _cards(search_session) == 0


def test_zero_registrations_refuse_the_read():
    ensure_builtin_tools()
    user_id = _user()
    session_id = _session(user_id)
    task_id, generation = _open_running(user_id, session_id, "read_file", {"path": "/tmp/notes.txt"})
    assert _drive(user_id, task_id, generation) == "model"
    assert _call(task_id) == ("rejected", "当前无法执行。")
    assert _work_count(task_id) == 0
    assert _cards(session_id) == 0


def test_empty_allowlist_leaves_hermes_blocks_in_place(tmp_path, monkeypatch):
    monkeypatch.delenv("OMNI_PATH_ALLOWLIST", raising=False)
    folder = tmp_path / "tree"
    folder.mkdir()
    secret = folder / ".env"
    secret.write_text("TOKEN=1\n", encoding="utf-8")
    ordinary = folder / "notes.txt"
    ordinary.write_text("alpha\n", encoding="utf-8")
    assert path_guard.allowed(str(ordinary), [], str(folder)) is True
    assert path_guard.allowed(str(secret), [], str(folder)) is True
    assert path_guard.refusal("read_file", {"path": str(secret)}, [], str(folder)) is None
    monkeypatch.setenv("DESKTOP_DEVICE_ID", "4")
    result = execute_claimed(
        {
            "kind": "claimed",
            "request_id": "env-read",
            "device_id": 4,
            "action": "read_file",
            "arguments": {"path": str(secret)},
            "task_run_id": 4,
            "tool_call_id": "call-env",
        },
        directory=tmp_path / "state",
        transport=_Memory(),
    )
    assert "TOKEN=1" not in result
    assert "Access denied" in result


def test_nonempty_allowlist_contains_the_path(tmp_path):
    root = tmp_path / "work"
    sibling = tmp_path / "work2"
    root.mkdir()
    sibling.mkdir()
    inside = root / "notes.txt"
    inside.write_text("alpha\n", encoding="utf-8")
    outside = sibling / "notes.txt"
    outside.write_text("secret\n", encoding="utf-8")
    link = root / "escape"
    link.symlink_to(outside)
    nested = root / "sub"
    nested.mkdir()
    (nested / "page.txt").write_text("page\n", encoding="utf-8")
    roots = [str(root)]
    base = str(root)
    assert path_guard.allowed(str(inside), roots, base) is True
    assert path_guard.allowed("notes.txt", roots, base) is True
    assert path_guard.allowed("sub/page.txt", roots, base) is True
    assert path_guard.allowed(str(outside), roots, base) is False
    assert path_guard.allowed(str(sibling), roots, base) is False
    assert path_guard.allowed("../work2/notes.txt", roots, base) is False
    assert path_guard.allowed(str(link), roots, base) is False
    missing = root / "missing" / ".." / ".." / "work2" / "notes.txt"
    assert path_guard.allowed(str(missing), roots, base) is False
    home = Path.home()
    assert path_guard.allowed("~", [str(home)], base) is True
    assert path_guard.allowed("~/../../etc/passwd", [str(home)], base) is False
    assert path_guard.refusal("search_files", {"path": str(sibling)}, roots, base) == "路径不在允许的目录内。"
    assert path_guard.refusal("search_files", {}, roots, base) is None
    assert path_guard.refusal("read_file", {"path": str(outside)}, [], base) is None


def test_windows_shaped_paths_stay_inside_one_root():
    root = r"C:\中文目录"
    roots = [root]
    assert path_guard.allowed(r"C:\中文目录\笔记.txt", roots, root) is True
    assert path_guard.allowed("c:/中文目录/子/笔记.txt", roots, root) is True
    assert path_guard.allowed(r"C:\中文目录\..\Windows\system32", roots, root) is False
    assert path_guard.allowed(r"D:\中文目录\笔记.txt", roots, root) is False
    assert path_guard.allowed(r"C:\中文目录2\笔记.txt", roots, root) is False


def test_windows_file_state_key_is_one_stamp_after_restart(tmp_path):
    from app.agents.tools.registry import ensure_hermes_path

    ensure_hermes_path()
    from tools.file_state import get_registry, known_reads

    get_registry().clear()
    get_registry().record_read("task-win", "C:/中文目录/笔记.txt", mtime=1.0)
    save_file_state(tmp_path, "task-win")
    get_registry().clear()
    assert known_reads("task-win") == []
    load_file_state(tmp_path, "task-win")
    assert known_reads("task-win") == [r"C:\中文目录\笔记.txt"]


def test_stored_results_are_scrubbed():
    token = "ghp_" + ("b" * 36)
    stored = bound_tool_result(f"token {token}")
    assert token not in stored


def test_file_state_survives_a_restart(tmp_path):
    from tools.file_state import get_registry, known_reads, record_read

    target = tmp_path / "notes.txt"
    target.write_text("alpha\n", encoding="utf-8")
    record_read("task-9", str(target))
    save_file_state(tmp_path, "task-9")
    get_registry().clear()
    assert known_reads("task-9") == []
    load_file_state(tmp_path, "task-9")
    assert str(target) in known_reads("task-9")


def test_a_readonly_crash_is_redone_once(tmp_path, monkeypatch):
    monkeypatch.setenv("DESKTOP_DEVICE_ID", "7")
    monkeypatch.setenv("OMNI_PATH_ALLOWLIST", "")
    folder = tmp_path / "notes"
    folder.mkdir()
    target = folder / "notes.txt"
    target.write_text("alpha\n", encoding="utf-8")
    state = tmp_path / "state"
    record = {
        "request_id": "req-1",
        "action": "read_file",
        "arguments": {"path": str(target)},
        "task_run_id": "task-1",
        "tool_call_id": "call-1",
        "device_id": 7,
        "mutating": False,
    }
    begin_inflight(state, record)
    recovered = recover(state)
    assert len(recovered["redo"]) == 1
    assert recovered["redo"][0]["retried"] is True

    result = execute_claimed(
        {**recovered["redo"][0], "device_id": 7},
        directory=state,
        transport=_Memory(),
        retried=True,
    )
    assert "alpha" in result
    begin_inflight(state, {**record, "retried": True})
    again = recover(state)
    assert again["redo"] == []
    assert again["resend"][0]["tool_result"] == LOST_RESULT


def test_desktop_keeps_the_confirm_path_and_resolves_python():
    source = (REPO / "desktop" / "main.js").read_text(encoding="utf-8")
    assert "function pythonExecutable()" in source
    assert "desktop.confirm_local" not in source
    assert 'TOOL_WORKER_MODULE = "desktop.tool_worker"' in source
    assert 'args: ["-m", TOOL_WORKER_MODULE]' in source
    assert "spawnChild" in source
    worker = (REPO / "desktop" / "tool_worker.py").read_text(encoding="utf-8")
    assert "os.kill" not in worker
    assert "recover_from_checkpoint" in worker
    assert not (REPO / "desktop" / "confirm_local.py").exists()


class _Memory:
    def post(self, path: str, body: dict) -> dict:
        return {"kind": "finished"}
