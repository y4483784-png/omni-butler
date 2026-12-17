"""Local mode claims reads, confirms writes once, and recovers a crashed worker."""

from __future__ import annotations

import json
import os
import shlex
import signal
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from app.agents.tools.registry import ensure_builtin_tools
from app.core.db import SessionLocal, set_rls_context
from app.models.models import Message, TaskStep, ToolCall
from desktop.result_outbox import LOST_RESULT, begin_inflight
from desktop.tool_worker import execute_claimed, execute_confirmed, install_gate, recover_local
from desktop.file_state_disk import save as save_file_state
from test_desktop_io import _call, _card, _drive, _job, _open_running, _session, _work
from test_local_auto_device import _enable, _login, _named, _person, _row


class _Transport:
    def __init__(self, client: TestClient, token: str) -> None:
        self.client = client
        self.token = token
        self.posts: list[tuple[str, dict]] = []

    def post(self, path: str, body: dict) -> dict:
        response = self.client.post(path, json=body, headers={"X-Omni-Package": self.token})
        assert response.status_code == 200, response.text
        self.posts.append((path, dict(body)))
        return response.json()


def _posted(transport: _Transport, path: str) -> list[dict]:
    return [body for seen, body in transport.posts if seen == path]


@pytest.fixture
def local_desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    install_gate(None)
    token = f"local-e2e-{os.urandom(8).hex()}"
    name, password = _named("e2e")
    user_id = _person(name, password)
    _enable(monkeypatch, token, "e2e")
    monkeypatch.setenv("OMNI_PATH_ALLOWLIST", "")
    monkeypatch.setenv("OMNI_WORKDIR", str(tmp_path))
    monkeypatch.setenv("OMNI_DESKTOP_STATE", str(tmp_path / "hermes"))
    app = __import__("app.main", fromlist=["app"]).app
    client = TestClient(app)
    _login(client, name, password)
    row = _row(token)
    assert row is not None
    assert row["origin"] == "local_auto"
    assert row["user_id"] == user_id
    monkeypatch.setenv("DESKTOP_DEVICE_ID", str(row["id"]))
    ensure_builtin_tools()
    return SimpleNamespace(
        client=client,
        token=token,
        device_id=int(row["id"]),
        user_id=user_id,
        root=tmp_path,
        state=tmp_path / "state",
        password=password,
        name=name,
    )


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


def _park(user_id: int, name: str, arguments: dict) -> tuple[int, int]:
    session_id = _session(user_id)
    task_id, generation = _open_running(user_id, session_id, name, arguments)
    assert _drive(user_id, task_id, generation) == "leave"
    return session_id, task_id


def _replace_arguments(user_id: int, task_id: int, arguments: dict) -> None:
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        step_ids = [row.id for row in db.query(TaskStep).filter(TaskStep.task_run_id == task_id).all()]
        row = db.query(ToolCall).filter(ToolCall.task_step_id.in_(step_ids)).one()
        row.arguments = json.dumps(arguments)
        db.commit()
    finally:
        db.close()


def _offer(session_id: int) -> dict:
    card = _card(session_id)
    return {
        "confirm_token": card["confirm_token"],
        "action": card["action"],
        "fingerprint": card["fingerprint"],
    }


def _continued(task_id: int) -> None:
    state, result = _call(task_id)
    job = _job(task_id)
    assert state == "result", (state, result, job.status, job.continuation_due)
    assert job.status == "running"
    assert job.continuation_due is True


def test_local_mode_runs_reads_without_a_card_and_confirms_each_write_once(local_desk) -> None:
    folder = local_desk.root / "notes"
    folder.mkdir()
    notes = folder / "notes.txt"
    notes.write_text("alpha\nomega\n", encoding="utf-8")
    (folder / "other.txt").write_text("alpha sits here\n", encoding="utf-8")
    transport = _Transport(local_desk.client, local_desk.token)
    headers = {"X-Omni-Package": local_desk.token}

    with patch("app.tasks.job.run_job.delay"):
        session_id, task_id = _park(local_desk.user_id, "read_file", {"path": str(notes)})
        assert _job(task_id).status == "waiting_resource"
        assert _cards(session_id) == 0
        claimed = local_desk.client.post(
            "/api/desktop/work/claim",
            json={"device_id": local_desk.device_id},
            headers=headers,
        )
        assert claimed.status_code == 200, claimed.text
        result = execute_claimed(claimed.json(), directory=local_desk.state, transport=transport)
        assert "alpha" in result
        assert _call(task_id) == ("result", result)
        assert _cards(session_id) == 0

        session_id, task_id = _park(
            local_desk.user_id,
            "search_files",
            {"pattern": "alpha", "path": str(folder)},
        )
        assert _job(task_id).status == "waiting_resource"
        assert _cards(session_id) == 0
        claimed = local_desk.client.post(
            "/api/desktop/work/claim",
            json={"device_id": local_desk.device_id},
            headers=headers,
        )
        found = execute_claimed(claimed.json(), directory=local_desk.state, transport=transport)
        assert "notes.txt" in found
        assert _call(task_id)[1] == found
        assert _cards(session_id) == 0

        target = local_desk.root / "out.txt"
        session_id, task_id = _park(
            local_desk.user_id,
            "write_file",
            {"path": str(target), "content": "server-bytes"},
        )
        assert _job(task_id).status == "waiting_person"
        assert _cards(session_id) == 1
        offer = _offer(session_id)
        first = execute_confirmed(offer, directory=local_desk.state, transport=transport)
        assert first["ok"] is True
        assert target.read_text(encoding="utf-8") == "server-bytes"
        _continued(task_id)
        target.write_text("tampered", encoding="utf-8")
        second = execute_confirmed(offer, directory=local_desk.state, transport=transport)
        assert second["ok"] is True
        assert second["kind"] == "finished"
        assert target.read_text(encoding="utf-8") == "tampered"
        assert len(_posted(transport, "/api/desktop/finish")) == 1

        page = local_desk.root / "page.txt"
        page.write_text("alpha\n", encoding="utf-8")
        session_id, task_id = _park(
            local_desk.user_id,
            "patch",
            {"path": str(page), "old_string": "alpha", "new_string": "beta"},
        )
        from tools.file_state import get_registry

        get_registry().record_read(str(task_id), str(page), mtime=page.stat().st_mtime)
        save_file_state(local_desk.state, str(task_id))
        assert _cards(session_id) == 1
        offer = _offer(session_id)
        patched = execute_confirmed(offer, directory=local_desk.state, transport=transport)
        assert patched["ok"] is True
        assert page.read_text(encoding="utf-8") == "beta\n"
        _continued(task_id)
        before = page.read_bytes()
        finishes = len(_posted(transport, "/api/desktop/finish"))
        execute_confirmed(offer, directory=local_desk.state, transport=transport)
        assert page.read_bytes() == before
        assert len(_posted(transport, "/api/desktop/finish")) == finishes

        marker = local_desk.root / "ran.txt"
        command = f"printf once >> {shlex.quote(str(marker))}"
        session_id, task_id = _park(local_desk.user_id, "terminal", {"command": command})
        assert _cards(session_id) == 1
        offer = _offer(session_id)
        ran = execute_confirmed(offer, directory=local_desk.state, transport=transport)
        assert ran["ok"] is True
        assert marker.read_text(encoding="utf-8") == "once"
        _continued(task_id)
        execute_confirmed(offer, directory=local_desk.state, transport=transport)
        assert marker.read_text(encoding="utf-8") == "once"

        session_id = _session(local_desk.user_id)
        task_id, generation = _open_running(
            local_desk.user_id,
            session_id,
            "process_manage",
            {"action": "kill", "session_id": "pending"},
        )
        from terminal_backends.process_registry import process_registry
        from tools.terminal_tool import terminal_tool

        process_registry.recover_from_checkpoint()
        code = "import time; print('stay', flush=True); time.sleep(30)"
        started = json.loads(
            terminal_tool(
                f"{shlex.quote(sys.executable)} -c {shlex.quote(code)}",
                background=True,
                pty=False,
                force=True,
                task_id=str(task_id),
            )
        )
        pid = int(started["pid"])
        try:
            _replace_arguments(
                local_desk.user_id,
                task_id,
                {"action": "kill", "session_id": started["session_id"]},
            )
            assert _drive(local_desk.user_id, task_id, generation) == "leave"
            assert _job(task_id).status == "waiting_person"
            assert _cards(session_id) == 1
            offer = _offer(session_id)
            killed = execute_confirmed(offer, directory=local_desk.state, transport=transport)
            assert killed["ok"] is True
            stored = _call(task_id)[1] or ""
            assert "killed" in stored or "already_exited" in stored
            deadline = time.time() + 5
            while time.time() < deadline and os.path.isdir(f"/proc/{pid}"):
                time.sleep(0.05)
            assert not os.path.isdir(f"/proc/{pid}")
            finishes = len(_posted(transport, "/api/desktop/finish"))
            execute_confirmed(offer, directory=local_desk.state, transport=transport)
            assert len(_posted(transport, "/api/desktop/finish")) == finishes
            assert not os.path.isdir(f"/proc/{pid}")
        finally:
            if os.path.isdir(f"/proc/{pid}"):
                os.kill(pid, signal.SIGKILL)


def test_recover_local_keeps_inflight_results_and_reports_a_lost_confirm(local_desk) -> None:
    notes = local_desk.root / "notes.txt"
    notes.write_text("alpha\n", encoding="utf-8")
    transport = _Transport(local_desk.client, local_desk.token)
    headers = {"X-Omni-Package": local_desk.token}

    with patch("app.tasks.job.run_job.delay"):
        _session_id, task_id = _park(local_desk.user_id, "read_file", {"path": str(notes)})
        claimed = local_desk.client.post(
            "/api/desktop/work/claim",
            json={"device_id": local_desk.device_id},
            headers=headers,
        )
        assert claimed.status_code == 200, claimed.text
        body = claimed.json()
        begin_inflight(
            local_desk.state,
            {
                "request_id": body["request_id"],
                "channel": "work",
                "action": "read_file",
                "arguments": body["arguments"],
                "task_run_id": body["task_run_id"],
                "tool_call_id": body["tool_call_id"],
                "device_id": local_desk.device_id,
                "mutating": False,
            },
        )
        recover_local(transport, local_desk.state)
        assert "alpha" in (_call(task_id)[1] or "")
        assert len(_posted(transport, "/api/desktop/work/finish")) == 1
        recover_local(transport, local_desk.state)
        assert len(_posted(transport, "/api/desktop/work/finish")) == 1

        target = local_desk.root / "lost.txt"
        session_id, write_id = _park(
            local_desk.user_id,
            "write_file",
            {"path": str(target), "content": "should-not-land"},
        )
        card = _card(session_id)
        committed = local_desk.client.post(
            "/api/desktop/commit",
            json={
                "action": "write_file",
                "device_id": local_desk.device_id,
                "confirm_token": card["confirm_token"],
                "fingerprint": card["fingerprint"],
            },
            headers=headers,
        )
        assert committed.status_code == 200, committed.text
        license_row = committed.json()
        assert license_row["kind"] == "armed"
        begin_inflight(
            local_desk.state,
            {
                "request_id": license_row["request_id"],
                "channel": "confirm",
                "action": "write_file",
                "arguments": license_row["arguments"],
                "task_run_id": license_row["task_run_id"],
                "tool_call_id": license_row["tool_call_id"],
                "device_id": local_desk.device_id,
                "confirm_token": card["confirm_token"],
                "fingerprint": card["fingerprint"],
                "mutating": True,
            },
        )
        recover_local(transport, local_desk.state)
        assert target.exists() is False
        lost = [
            body
            for body in _posted(transport, "/api/desktop/finish")
            if body.get("request_id") == license_row["request_id"]
        ]
        assert len(lost) == 1
        assert lost[0]["tool_result"] == LOST_RESULT
        assert _call(write_id)[1] == LOST_RESULT

        fresh = local_desk.root / "missing.txt"
        session_id, missing_id = _park(
            local_desk.user_id,
            "write_file",
            {"path": str(fresh), "content": "should-not-land"},
        )
        card = _card(session_id)
        armed = local_desk.client.post(
            "/api/desktop/commit",
            json={
                "action": "write_file",
                "device_id": local_desk.device_id,
                "confirm_token": card["confirm_token"],
                "fingerprint": card["fingerprint"],
            },
            headers=headers,
        )
        assert armed.json()["kind"] == "armed"
        offer = _offer(session_id)
        finished = execute_confirmed(offer, directory=local_desk.state, transport=transport)
        assert finished["kind"] == "finished"
        assert fresh.exists() is False
        early = [
            body
            for body in _posted(transport, "/api/desktop/finish")
            if body.get("request_id") == armed.json()["request_id"]
        ]
        assert len(early) == 1
        assert early[0]["tool_result"] == LOST_RESULT
        assert _call(missing_id)[1] == LOST_RESULT
        execute_confirmed(offer, directory=local_desk.state, transport=transport)
        assert fresh.exists() is False
        assert len(_posted(transport, "/api/desktop/finish")) == len(early) + len(lost)


def test_revoked_local_package_cannot_claim_or_confirm(local_desk) -> None:
    target = local_desk.root / "secret.txt"
    notes = local_desk.root / "notes.txt"
    notes.write_text("alpha\n", encoding="utf-8")
    headers = {"X-Omni-Package": local_desk.token}
    session_id, _task_id = _park(
        local_desk.user_id,
        "write_file",
        {"path": str(target), "content": "nope"},
    )
    card = _card(session_id)
    _read_session, read_id = _park(local_desk.user_id, "read_file", {"path": str(notes)})
    assert _job(read_id).status == "waiting_resource"
    revoked = local_desk.client.post(f"/api/desktop/devices/{local_desk.device_id}/revoke")
    assert revoked.status_code == 200, revoked.text
    denied = local_desk.client.post(
        "/api/desktop/commit",
        json={
            "action": "write_file",
            "device_id": local_desk.device_id,
            "confirm_token": card["confirm_token"],
            "fingerprint": card["fingerprint"],
        },
        headers=headers,
    )
    assert denied.status_code == 403
    assert target.exists() is False

    claimed = local_desk.client.post(
        "/api/desktop/work/claim",
        json={"device_id": local_desk.device_id},
        headers=headers,
    )
    assert claimed.status_code == 403
    assert _work(read_id).status == "queued"
    assert _work(read_id).device_id is None
    assert _call(read_id)[0] == "awaiting_desktop"


def test_browser_cannot_enroll_recreate_or_call_local_tools(local_desk) -> None:
    client = local_desk.client
    enrolled = client.post("/api/desktop/devices", json={"label": "browser"})
    assert enrolled.status_code == 404
    recreated = client.post("/api/desktop/devices/local/recreate")
    assert recreated.status_code == 403
    claimed = client.post("/api/desktop/work/claim", json={"device_id": local_desk.device_id})
    assert claimed.status_code == 403
    committed = client.post(
        "/api/desktop/commit",
        json={
            "action": "write_file",
            "device_id": local_desk.device_id,
            "confirm_token": "tok",
            "fingerprint": "abc",
        },
    )
    assert committed.status_code == 403
    row = _row(local_desk.token)
    assert row is not None
    assert row["id"] == local_desk.device_id
    assert row["revoked_at"] is None
