from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import pytest
from fastapi.testclient import TestClient

from app.agents.harness.desktop_channel import recognize_package
from app.agents.tools.registry import (
    _REGISTRY,
    ToolRow,
    ensure_builtin_tools,
    legacy_desktop,
)
from app.core.db import SessionLocal, set_rls_context
from app.core.llm import ModelTurn, ToolCallSpec
from app.models.models import (
    DesktopWorkItem,
    Message,
    ScheduleConfirmClaim,
    Session as ChatSession,
    TaskRun,
    TaskStep,
    ToolCall,
    User,
)
from app.services import desktop_devices, task_run
from app.services.desktop_work import repair_desktop_work
from app.services.local_action import LocalClosed, commit_package, finish_package
from app.services.loop_round import Hold, reconcile_parked_writes, save_turn
from app.services.resume import dispatch_task
from app.services.schedule_confirm import package_summary, write_fingerprint, write_parts, write_scope
from app.tasks.job import _one_pass, _reject_uninvoked
from desktop.result_outbox import LOST_RESULT, ack, begin_inflight, recover, store_pending

WRITE = "probe.write"
READ = "probe.read"
MARKER = "PAYLOAD" * 4000
UNAVAILABLE = "当前无法执行。"


@pytest.fixture
def probes():
    ensure_builtin_tools()
    register_row = ToolRow
    _REGISTRY[WRITE] = register_row(
        name=WRITE,
        model_name=WRITE,
        description="write probe",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
        },
        runner="package",
        effect="write",
        confirm="always",
        visibility="always",
        device_bound=True,
        execute=None,
    )
    _REGISTRY[READ] = register_row(
        name=READ,
        model_name=READ,
        description="read probe",
        parameters={"type": "object", "properties": {"path": {"type": "string"}}},
        runner="package",
        effect="read",
        confirm="never",
        visibility="always",
        device_bound=True,
        execute=None,
    )
    yield
    _REGISTRY.pop(WRITE, None)
    _REGISTRY.pop(READ, None)


def _user() -> int:
    db = SessionLocal()
    try:
        external_id = f"desktop-io-{uuid4().hex}"
        row = User(external_id=external_id, name=external_id, is_active=1, password_hash="")
        db.add(row)
        db.commit()
        db.refresh(row)
        return int(row.id)
    finally:
        db.close()


def _admin() -> int:
    db = SessionLocal()
    try:
        row = db.query(User).filter(User.external_id == "admin").one()
        return int(row.id)
    finally:
        db.close()


def _session(user_id: int) -> int:
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        row = ChatSession(user_id=user_id, title="desktop-io")
        db.add(row)
        db.commit()
        db.refresh(row)
        return int(row.id)
    finally:
        db.close()


def _enroll(user_id: int, label: str) -> tuple[int, str]:
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        device_id, token, _stored = desktop_devices.enroll(db, user_id=user_id, label=label)
        return int(device_id), token
    finally:
        db.close()


def _hold(user_id: int, generation: int) -> Hold:
    return Hold(
        user_id=user_id,
        generation=generation,
        exec_token="worker",
        exec_epoch=1,
        intent_version=1,
    )


def _open_running(user_id: int, session_id: int, name: str, arguments: dict) -> tuple[int, int]:
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        turn = task_run.open_alongside(
            db,
            user_id=user_id,
            session_id=session_id,
            kind="job",
            goal="desktop io",
        )
        row = db.get(TaskRun, turn.id)
        row.exec_token = "worker"
        row.exec_epoch = 1
        row.hold_until = datetime(2030, 1, 1)
        db.commit()
        save_turn(
            db,
            hold=_hold(user_id, turn.generation),
            turn=ModelTurn(
                "",
                "",
                (ToolCallSpec("call-1", name, json.dumps(arguments)),),
                "tool_calls",
            ),
        )
        return int(turn.id), int(turn.generation)
    finally:
        db.close()


class _Pulse:
    def lost(self) -> bool:
        return False


def _drive(user_id: int, task_id: int, generation: int) -> str:
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        job = db.get(TaskRun, task_id)
        step = db.query(TaskStep).filter(TaskStep.task_run_id == task_id).one()
        action = "again"
        for _ in range(6):
            action = _one_pass(db, _hold(user_id, generation), step.seq, job, {}, _Pulse())
            if action != "again":
                return action
        return action
    finally:
        db.close()


def _job(task_id: int) -> TaskRun:
    db = SessionLocal()
    try:
        row = db.get(TaskRun, task_id)
        db.expunge(row)
        return row
    finally:
        db.close()


def _call(task_id: int) -> tuple[str, str | None]:
    db = SessionLocal()
    try:
        step_ids = [row.id for row in db.query(TaskStep).filter(TaskStep.task_run_id == task_id).all()]
        row = db.query(ToolCall).filter(ToolCall.task_step_id.in_(step_ids)).one()
        return row.state, row.result
    finally:
        db.close()


def _card(session_id: int) -> dict:
    db = SessionLocal()
    try:
        row = (
            db.query(Message)
            .filter(Message.session_id == session_id, Message.schedule_card != "")
            .one()
        )
        return json.loads(row.schedule_card)
    finally:
        db.close()


def _work(task_id: int) -> DesktopWorkItem:
    db = SessionLocal()
    try:
        row = db.query(DesktopWorkItem).filter(DesktopWorkItem.task_run_id == task_id).one()
        db.expunge(row)
        return row
    finally:
        db.close()


def _headers(token: str) -> dict[str, str]:
    return {"X-Omni-Package": token}


def test_legacy_desktop_still_requires_its_device(probes) -> None:
    assert probes is None or probes is not None
    user_id = _user()
    _enroll(user_id, "left")
    right_id, _token = _enroll(user_id, "right")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        missing = SimpleNamespace(name="desktop.open", claim_token="", arguments="{}")
        assert legacy_desktop("desktop.open")
        assert _reject_uninvoked(db, missing, user_id) == "缺少设备，未打开。"
        named = SimpleNamespace(
            name="desktop.run",
            claim_token="",
            arguments=json.dumps({"device_id": right_id, "local_target": "/tmp/fixture.txt", "local_args": ["--ok"]}),
        )
        assert _reject_uninvoked(db, named, user_id) is None
    finally:
        db.close()


def test_new_tools_fail_only_when_no_desktop_is_registered(probes) -> None:
    user_id = _user()
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        bare = SimpleNamespace(name=WRITE, claim_token="", arguments="{}")
        assert _reject_uninvoked(db, bare, user_id) == UNAVAILABLE
    finally:
        db.close()
    session_id = _session(user_id)
    task_id, generation = _open_running(user_id, session_id, WRITE, {"path": "notes.txt", "content": "x"})
    assert _drive(user_id, task_id, generation) != "leave"
    state, result = _call(task_id)
    assert state in {"result", "rejected"}
    assert result == UNAVAILABLE
    left_id, _left = _enroll(user_id, "left")
    right_id, _right = _enroll(user_id, "right")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        row = SimpleNamespace(name=READ, claim_token="", arguments="{}")
        assert _reject_uninvoked(db, row, user_id) is None
        desktop_devices.revoke(db, user_id=user_id, device_id=left_id)
        assert _reject_uninvoked(db, row, user_id) is None
        desktop_devices.revoke(db, user_id=user_id, device_id=right_id)
        assert _reject_uninvoked(db, row, user_id) == UNAVAILABLE
    finally:
        db.close()


def test_fingerprint_ignores_device_and_the_card_omits_the_payload(probes) -> None:
    body = {"path": "notes.txt", "content": MARKER}
    left = write_parts(WRITE, {**body, "device_id": 1, "local_target": "secret"})
    right = write_parts(WRITE, {**body, "device_id": 9})
    assert write_fingerprint(left) == write_fingerprint(right)
    assert "device_id" not in json.dumps(left)
    assert MARKER not in json.dumps({"summary": package_summary(body)})
    assert write_scope(4, left, WRITE) == "desktop:user:4"
    other = write_parts(WRITE, {"path": "notes.txt", "content": "other"})
    assert write_fingerprint(left) != write_fingerprint(other)


def test_confirm_binds_the_presented_registration_and_returns_its_result(probes, plain_client: TestClient) -> None:
    user_id = _admin()
    session_id = _session(user_id)
    _left_id, left_token = _enroll(user_id, f"io-left-{uuid4().hex[:8]}")
    right_id, right_token = _enroll(user_id, f"io-right-{uuid4().hex[:8]}")
    task_id, generation = _open_running(
        user_id,
        session_id,
        WRITE,
        {"path": "notes.txt", "content": MARKER},
    )
    assert _drive(user_id, task_id, generation) == "leave"
    job = _job(task_id)
    assert job.status == "waiting_person"
    card = _card(session_id)
    assert card["mode"] == "desktop"
    assert card["action"] == WRITE
    assert "device_id" not in card
    assert "local_target" not in card
    assert "content" not in card
    assert MARKER not in json.dumps(card)
    assert card["summary"] == package_summary({"path": "notes.txt", "content": MARKER})
    assert card["fingerprint"]
    proof = recognize_package(right_token)
    assert proof is not None
    committed = plain_client.post(
        "/api/desktop/commit",
        json={
            "action": WRITE,
            "device_id": right_id,
            "confirm_token": card["confirm_token"],
            "fingerprint": card["fingerprint"],
        },
        headers=_headers(right_token),
    )
    assert committed.status_code == 200, committed.text
    license_row = committed.json()
    assert license_row["kind"] == "armed"
    assert license_row["device_id"] == right_id
    assert license_row["arguments"]["content"] == MARKER
    repeated = plain_client.post(
        "/api/desktop/commit",
        json={
            "action": WRITE,
            "device_id": right_id,
            "confirm_token": card["confirm_token"],
            "fingerprint": card["fingerprint"],
        },
        headers=_headers(right_token),
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["kind"] == "already_armed"
    assert repeated.json()["request_id"] == license_row["request_id"]
    other = plain_client.post(
        "/api/desktop/commit",
        json={
            "action": WRITE,
            "device_id": recognize_package(left_token).device_id,
            "confirm_token": card["confirm_token"],
            "fingerprint": card["fingerprint"],
        },
        headers=_headers(left_token),
    )
    assert other.status_code == 409
    with patch("app.tasks.job.run_job.delay"):
        finished = plain_client.post(
            "/api/desktop/finish",
            json={
                "action": WRITE,
                "device_id": right_id,
                "confirm_token": card["confirm_token"],
                "fingerprint": card["fingerprint"],
                "request_id": license_row["request_id"],
                "tool_result": "wrote notes.txt",
            },
            headers=_headers(right_token),
        )
    assert finished.status_code == 200, finished.text
    assert finished.json()["kind"] == "finished"
    state, result = _call(task_id)
    assert state == "result"
    assert result == "wrote notes.txt"
    assert "已写入" not in (result or "")
    again = plain_client.post(
        "/api/desktop/finish",
        json={
            "action": WRITE,
            "device_id": right_id,
            "confirm_token": card["confirm_token"],
            "fingerprint": card["fingerprint"],
            "request_id": license_row["request_id"],
            "tool_result": "second write",
        },
        headers=_headers(right_token),
    )
    assert again.status_code == 200, again.text
    assert _call(task_id)[1] == "wrote notes.txt"


def test_a_crash_after_the_claim_is_written_copies_the_stored_result(probes) -> None:
    user_id = _user()
    session_id = _session(user_id)
    _left, _left_token = _enroll(user_id, "left")
    device_id, token = _enroll(user_id, "right")
    task_id, generation = _open_running(user_id, session_id, WRITE, {"path": "notes.txt", "content": "body"})
    assert _drive(user_id, task_id, generation) == "leave"
    card = _card(session_id)
    proof = recognize_package(token)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        license_row = commit_package(
            db,
            user_id=user_id,
            token=card["confirm_token"],
            action=WRITE,
            fingerprint=card["fingerprint"],
            device_id=device_id,
            proof=proof,
        )
    finally:
        db.close()
    assert license_row["kind"] == "armed"
    crashing = SessionLocal()
    try:
        set_rls_context(crashing, user_id)
        with patch("app.services.loop_round.store_desktop_result", side_effect=RuntimeError("window-a")):
            with pytest.raises(RuntimeError, match="window-a"):
                finish_package(
                    crashing,
                    user_id=user_id,
                    token=card["confirm_token"],
                    request_id=license_row["request_id"],
                    action=WRITE,
                    fingerprint=card["fingerprint"],
                    device_id=device_id,
                    tool_result="stored before the crash",
                    proof=proof,
                )
    finally:
        crashing.close()
    assert _call(task_id)[0] == "awaiting_confirm"
    repair = SessionLocal()
    try:
        set_rls_context(repair, user_id)
        assert reconcile_parked_writes(repair, task_id) == 1
    finally:
        repair.close()
    state, result = _call(task_id)
    assert state == "result"
    assert result == "stored before the crash"


def test_readonly_pickup_resets_a_lost_claim_and_wakes_the_job(probes, plain_client: TestClient) -> None:
    user_id = _admin()
    session_id = _session(user_id)
    left_id, left_token = _enroll(user_id, f"read-left-{uuid4().hex[:8]}")
    right_id, right_token = _enroll(user_id, f"read-right-{uuid4().hex[:8]}")
    task_id, generation = _open_running(user_id, session_id, READ, {"path": "notes.txt"})
    assert _drive(user_id, task_id, generation) == "leave"
    assert _job(task_id).status == "waiting_resource"
    parked = _work(task_id)
    assert parked.status == "queued"
    assert parked.device_id is None
    assert _call(task_id)[0] == "awaiting_desktop"
    claimed = plain_client.post(
        "/api/desktop/work/claim",
        json={"device_id": right_id},
        headers=_headers(right_token),
    )
    assert claimed.status_code == 200, claimed.text
    body = claimed.json()
    assert body["kind"] == "claimed"
    assert body["device_id"] == right_id
    assert body["arguments"] == {"path": "notes.txt"}
    stolen = plain_client.post(
        "/api/desktop/work/finish",
        json={"device_id": left_id, "request_id": body["request_id"], "tool_result": "no"},
        headers=_headers(left_token),
    )
    assert stolen.status_code == 409
    reset = plain_client.post(
        "/api/desktop/work/reconcile",
        json={"device_id": right_id, "inflight_ids": [], "pending_ids": []},
        headers=_headers(right_token),
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["reset"] == 1
    assert _work(task_id).status == "queued"
    assert _work(task_id).device_id is None
    claimed = plain_client.post(
        "/api/desktop/work/claim",
        json={"device_id": right_id},
        headers=_headers(right_token),
    )
    request_id = claimed.json()["request_id"]
    kept = plain_client.post(
        "/api/desktop/work/reconcile",
        json={"device_id": right_id, "inflight_ids": [request_id], "pending_ids": []},
        headers=_headers(right_token),
    )
    assert kept.json()["reset"] == 0
    assert _work(task_id).status == "claimed"
    with patch("app.tasks.job.run_job.delay") as delayed:
        finished = plain_client.post(
            "/api/desktop/work/finish",
            json={"device_id": right_id, "request_id": request_id, "tool_result": "file body"},
            headers=_headers(right_token),
        )
        delayed.assert_called()
    assert finished.status_code == 200, finished.text
    assert finished.json()["kind"] == "finished"
    assert _call(task_id) == ("result", "file body")
    assert _job(task_id).status == "running"
    repeat = plain_client.post(
        "/api/desktop/work/finish",
        json={"device_id": right_id, "request_id": request_id, "tool_result": "again"},
        headers=_headers(right_token),
    )
    assert repeat.status_code == 200, repeat.text
    assert _call(task_id)[1] == "file body"


def test_watchdog_copies_a_finished_read_and_refuses_a_stale_one(probes) -> None:
    user_id = _user()
    session_id = _session(user_id)
    _enroll(user_id, "left")
    _enroll(user_id, "right")
    task_id, generation = _open_running(user_id, session_id, READ, {"path": "notes.txt"})
    assert _drive(user_id, task_id, generation) == "leave"
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        assert repair_desktop_work(db, task_id) == 0
    finally:
        db.close()
    assert _work(task_id).status == "queued"
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        item = db.query(DesktopWorkItem).filter(DesktopWorkItem.task_run_id == task_id).one()
        item.status = "done"
        item.result_text = "copied after the crash"
        item.device_id = None
        db.commit()
    finally:
        db.close()
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        assert repair_desktop_work(db, task_id) == 1
    finally:
        db.close()
    assert _call(task_id) == ("result", "copied after the crash")
    assert _job(task_id).continuation_due
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        with patch("app.tasks.job.run_job.delay"):
            assert dispatch_task(db, task_id) == 1
    finally:
        db.close()
    assert _job(task_id).status == "running"

    stale_id, _generation = _open_running(user_id, session_id, READ, {"path": "old.txt"})
    assert _drive(user_id, stale_id, _generation) == "leave"
    moment = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=21)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        item = db.query(DesktopWorkItem).filter(DesktopWorkItem.task_run_id == stale_id).one()
        item.created_at = moment
        db.commit()
        assert repair_desktop_work(db, stale_id, now=datetime.now(timezone.utc)) >= 1
    finally:
        db.close()
    state, result = _call(stale_id)
    assert state == "result"
    assert result == UNAVAILABLE


def test_a_new_message_cancels_unfinished_desktop_work(probes) -> None:
    user_id = _user()
    session_id = _session(user_id)
    _enroll(user_id, "desk")
    task_id, generation = _open_running(user_id, session_id, READ, {"path": "notes.txt"})
    assert _drive(user_id, task_id, generation) == "leave"
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        applied = task_run.apply_intent(
            db,
            user_id=user_id,
            generation=generation,
            text="stop",
            web="allow",
            web_constraint_message_id=None,
        )
        assert applied.applied
        db.commit()
    finally:
        db.close()
    assert _work(task_id).status == "cancelled"
    assert _call(task_id)[0] == "cancelled"


def test_result_outbox_retries_a_read_once_and_does_not_retry_a_write(tmp_path: Path) -> None:
    state = tmp_path / "desktop-state"
    begin_inflight(state, {"request_id": "read-1", "mutating": False, "arguments": {"path": "a"}})
    store_pending(state, "read-1", "contents", {"request_id": "read-1", "mutating": False})
    first = recover(state)
    assert first["redo"] == []
    assert first["resend"][0]["tool_result"] == "contents"
    ack(state, "read-1")
    assert recover(state) == {"resend": [], "redo": []}

    begin_inflight(state, {"request_id": "read-2", "mutating": False})
    crashed = recover(state)
    assert [row["request_id"] for row in crashed["redo"]] == ["read-2"]
    assert crashed["redo"][0]["retried"] is True
    lost = recover(state)
    assert lost["redo"] == []
    assert lost["resend"][0]["tool_result"] == LOST_RESULT
    assert "可能已经执行" in LOST_RESULT

    begin_inflight(state, {"request_id": "write-1", "mutating": True})
    mutating = recover(state)
    assert mutating["redo"] == []
    assert any(row["request_id"] == "write-1" and row["tool_result"] == LOST_RESULT for row in mutating["resend"])


def test_commit_package_rejects_a_legacy_name(probes) -> None:
    user_id = _user()
    device_id, token = _enroll(user_id, "desk")
    proof = recognize_package(token)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        with pytest.raises(LocalClosed) as raised:
            commit_package(
                db,
                user_id=user_id,
                token="tok",
                action="desktop.open",
                fingerprint="abc",
                device_id=device_id,
                proof=proof,
            )
        assert raised.value.status == 422
    finally:
        db.close()
