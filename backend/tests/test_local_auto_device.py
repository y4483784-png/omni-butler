"""Desktop local mode binds one machine row and lets the worker skip the cookie."""

from __future__ import annotations

import io
import json
import sys
import threading
import time
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core.auth import hash_password
from app.core.bootstrap import clear_bootstrap_password_pending
from app.core.config import settings
from app.core.db import SessionLocal, engine
from app.models.models import (
    Base,
    DesktopDevice,
    DesktopWorkItem,
    Session as ChatSession,
    TaskDelivery,
    TaskRun,
    TaskStep,
    ToolCall,
    User,
)
from app.services.desktop_devices import _digest, recreate_signature
from app.services.desktop_runtime import reset_wait_observations, runtime_busy
from desktop.tool_worker import (
    DeviceGate,
    binding_state,
    confirm_loop,
    install_gate,
    local_pickup_loop,
    parse_worker_command,
    pickup_loop,
    refresh_binding,
)
from tests.conftest import TEST_ADMIN_PASSWORD


_WORK = (
    ("/api/desktop/propose", {"session_id": 1, "action": "read_file", "local_target": "notes.txt"}),
    ("/api/desktop/commit", {"action": "read_file", "confirm_token": "missing", "local_target": "notes.txt"}),
    ("/api/desktop/finish", {"action": "read_file", "confirm_token": "missing", "request_id": "missing", "local_target": "notes.txt"}),
    ("/api/desktop/work/claim", {}),
    ("/api/desktop/work/reconcile", {"inflight_ids": [], "pending_ids": []}),
    ("/api/desktop/work/finish", {"request_id": "missing"}),
)


def _named(prefix: str) -> tuple[str, str]:
    suffix = uuid4().hex[:12]
    return f"{prefix}-{suffix}", f"pw-{suffix}"


def _person(name: str, password: str) -> int:
    db = SessionLocal()
    try:
        row = User(
            external_id=name,
            name=name,
            is_active=1,
            password_hash=hash_password(password),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return int(row.id)
    finally:
        db.close()


def _login(client: TestClient, name: str, password: str) -> None:
    client.cookies.clear()
    response = client.post("/api/auth/login", json={"username": name, "password": password})
    assert response.status_code == 200, response.text


def _enable(monkeypatch, token: str, label: str = "desk") -> None:
    monkeypatch.setattr(settings, "desktop_local_mode", True)
    monkeypatch.setattr(settings, "omni_local_desktop_token", token)
    monkeypatch.setattr(settings, "omni_local_device_label", label)
    monkeypatch.setattr(settings, "omni_desktop_instance_id", "")


def _row(token: str) -> dict | None:
    db = SessionLocal()
    try:
        row = (
            db.query(DesktopDevice)
            .filter(DesktopDevice.token_hash == _digest(token))
            .one_or_none()
        )
        if row is None:
            return None
        return {
            "id": int(row.id),
            "user_id": int(row.user_id),
            "origin": row.origin,
            "revoked_at": row.revoked_at,
        }
    finally:
        db.close()


def _binding(client: TestClient, token: str):
    return client.get("/api/desktop/local/binding", headers={"X-Omni-Package": token})


def _work(client: TestClient, token: str | None, device_id: int):
    headers = {} if token is None else {"X-Omni-Package": token}
    seen = []
    for path, body in _WORK:
        response = client.post(path, json={"device_id": device_id, **body}, headers=headers)
        seen.append((path, response.status_code, response.json() if response.content else {}))
    return seen


def test_origin_column_is_present_for_existing_sqlite() -> None:
    with engine.connect() as conn:
        rows = conn.execute(text("PRAGMA table_info(desktop_devices)")).fetchall()
    assert "origin" in {row[1] for row in rows}


def test_first_login_creates_one_local_auto_row_and_binding_waits_until_then(monkeypatch) -> None:
    token = f"local-secret-first-{uuid4().hex}"
    name, password = _named("local-first")
    _enable(monkeypatch, token, "alpha")
    client = TestClient(__import__("app.main", fromlist=["app"]).app)
    waiting = _binding(client, token)
    assert waiting.status_code == 409
    assert waiting.json()["detail"] == "not_enrolled"
    wrong = f"other-secret-{uuid4().hex}"
    assert _binding(client, wrong).status_code == 403
    assert _binding(client, wrong).json()["detail"] == "forbidden"

    _person(name, password)
    _login(client, name, password)
    bound = _binding(client, token)
    assert bound.status_code == 200, bound.text
    body = bound.json()
    assert body["label"] == "alpha"
    assert "token" not in body
    again = client.post(
        "/api/auth/login",
        json={"username": name, "password": password},
    )
    assert again.status_code == 200
    row = _row(token)
    assert row is not None
    assert row["origin"] == "local_auto"
    assert row["revoked_at"] is None
    assert row["user_id"] == body["user_id"]
    db = SessionLocal()
    try:
        count = db.query(DesktopDevice).filter(DesktopDevice.token_hash == _digest(token)).count()
    finally:
        db.close()
    assert count == 1
    status = client.get("/api/desktop/local/status")
    assert status.status_code == 200
    assert status.json()["state"] == "active"


def test_same_machine_rebinds_the_row_and_cancels_the_previous_accounts_open_work(monkeypatch) -> None:
    token = f"local-secret-rebind-{uuid4().hex}"
    owner_name, owner_password = _named("local-owner")
    other_name, other_password = _named("local-other")
    _enable(monkeypatch, token)
    owner = _person(owner_name, owner_password)
    other = _person(other_name, other_password)
    client = TestClient(__import__("app.main", fromlist=["app"]).app)
    _login(client, owner_name, owner_password)
    first = _row(token)
    assert first is not None
    device_id = first["id"]
    db = SessionLocal()
    try:
        marker = uuid4().hex
        queued_id = f"rebind-queued-{marker}"
        claimed_id = f"rebind-claimed-{marker}"
        other_id = f"rebind-other-{marker}"
        db.add(
            DesktopWorkItem(
                request_id=queued_id,
                user_id=owner,
                device_id=None,
                task_run_id=1,
                tool_call_pk=int(uuid4().int % 1_000_000_000) + 1,
                tool_call_id="queued",
                action="read_file",
                status="queued",
            )
        )
        db.add(
            DesktopWorkItem(
                request_id=claimed_id,
                user_id=owner,
                device_id=device_id,
                task_run_id=1,
                tool_call_pk=int(uuid4().int % 1_000_000_000) + 1,
                tool_call_id="claimed",
                action="read_file",
                status="claimed",
            )
        )
        db.add(
            DesktopWorkItem(
                request_id=other_id,
                user_id=owner,
                device_id=device_id + 1000,
                task_run_id=1,
                tool_call_pk=int(uuid4().int % 1_000_000_000) + 1,
                tool_call_id="other",
                action="read_file",
                status="queued",
            )
        )
        db.commit()
    finally:
        db.close()

    _login(client, other_name, other_password)
    rebound = _row(token)
    assert rebound is not None
    assert rebound["id"] == device_id
    assert rebound["user_id"] == other
    assert rebound["origin"] == "local_auto"
    db = SessionLocal()
    try:
        states = {
            row.request_id: row.status
            for row in db.query(DesktopWorkItem).filter(
                DesktopWorkItem.request_id.in_((queued_id, claimed_id, other_id))
            )
        }
    finally:
        db.close()
    assert states[queued_id] == "cancelled"
    assert states[claimed_id] == "cancelled"
    assert states[other_id] == "queued"
    listed = client.get("/api/desktop/devices")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [device_id]
    claim = client.post(
        "/api/desktop/work/claim",
        json={"device_id": device_id},
        headers={"X-Omni-Package": token},
    )
    assert claim.status_code == 200, claim.text
    assert claim.json()["kind"] == "empty"


def test_rebind_resumes_the_previous_accounts_waiting_task(monkeypatch) -> None:
    token = f"local-secret-wait-{uuid4().hex}"
    owner_name, owner_password = _named("local-wait")
    other_name, other_password = _named("local-next")
    _enable(monkeypatch, token)
    owner = _person(owner_name, owner_password)
    _person(other_name, other_password)
    client = TestClient(__import__("app.main", fromlist=["app"]).app)
    _login(client, owner_name, owner_password)
    device_id = _row(token)["id"]
    marker = uuid4().hex
    db = SessionLocal()
    try:
        chat = ChatSession(user_id=owner, title="parked")
        db.add(chat)
        db.flush()
        job = TaskRun(
            user_id=owner,
            session_id=chat.id,
            generation=1,
            status="waiting_resource",
            kind="job",
            allowed_tools="[]",
            continuation_due=False,
        )
        db.add(job)
        db.flush()
        step = TaskStep(user_id=owner, task_run_id=job.id, seq=1, phase="awaiting_results")
        db.add(step)
        db.flush()
        call = ToolCall(
            user_id=owner,
            task_step_id=step.id,
            tool_call_id=f"call-{marker}",
            position=1,
            name="read_file",
            arguments="{}",
            state="awaiting_desktop",
        )
        db.add(call)
        db.flush()
        db.add(
            DesktopWorkItem(
                request_id=f"wait-{marker}",
                user_id=owner,
                device_id=None,
                task_run_id=job.id,
                tool_call_pk=call.id,
                tool_call_id=call.tool_call_id,
                action="read_file",
                status="queued",
            )
        )
        db.commit()
        task_id = int(job.id)
        call_id = int(call.id)
    finally:
        db.close()

    with patch("app.tasks.job.run_job.delay") as delayed:
        _login(client, other_name, other_password)
    delayed.assert_called()
    db = SessionLocal()
    try:
        job = db.get(TaskRun, task_id)
        call = db.get(ToolCall, call_id)
        item = db.query(DesktopWorkItem).filter(DesktopWorkItem.task_run_id == task_id).one()
        assert item.status == "cancelled"
        assert call.state == "cancelled"
        assert job.status == "running"
    finally:
        db.close()
    assert _row(token)["id"] == device_id


def test_confirm_thread_uses_the_local_gate_without_desktop_device_id(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("DESKTOP_LOCAL_MODE", "1")
    monkeypatch.delenv("DESKTOP_DEVICE_ID", raising=False)
    gate = DeviceGate()
    gate.ready(11)
    install_gate(gate)
    seen: dict[str, int] = {}

    class Transport:
        def post(self, path: str, body: dict) -> dict:
            seen["device_id"] = int(body["device_id"])
            return {"kind": "already_armed", "device_id": body["device_id"]}

    stream = io.StringIO(
        json.dumps(
            {"confirm_token": "tok", "action": "write_file", "fingerprint": "abc"}
        )
        + "\n"
    )
    reply = io.StringIO()
    thread = threading.Thread(
        target=confirm_loop,
        args=(stream, reply, Transport(), tmp_path, threading.Event()),
    )
    try:
        thread.start()
        thread.join(3)
    finally:
        install_gate(None)
    assert not thread.is_alive()
    body = json.loads(reply.getvalue().strip().splitlines()[-1])
    assert body["ok"] is True
    assert body["kind"] == "already_armed"
    assert seen["device_id"] == 11


def test_revoked_binding_stays_revoked_until_hmac_recreate(monkeypatch) -> None:
    token = f"local-secret-revoke-{uuid4().hex}"
    name, password = _named("local-revoke")
    _enable(monkeypatch, token, "gamma")
    _person(name, password)
    client = TestClient(__import__("app.main", fromlist=["app"]).app)
    _login(client, name, password)
    row = _row(token)
    assert row is not None
    revoked = client.post(f"/api/desktop/devices/{row['id']}/revoke")
    assert revoked.status_code == 200, revoked.text
    _login(client, name, password)
    denied = _binding(client, token)
    assert denied.status_code == 403
    assert denied.json()["detail"] == "revoked"
    status = client.get("/api/desktop/local/status")
    assert status.json() == {"state": "revoked", "label": "gamma"}
    assert client.get("/api/desktop/devices").json() == []

    bare = client.post("/api/desktop/devices/local/recreate")
    assert bare.status_code == 403
    stale = str(int(time.time()) - 120)
    stale_headers = {
        "X-Omni-Desktop-Action": "recreate",
        "X-Omni-Desktop-Timestamp": stale,
        "X-Omni-Desktop-Signature": recreate_signature(token, stale),
    }
    assert client.post("/api/desktop/devices/local/recreate", headers=stale_headers).status_code == 403
    stamp = str(int(time.time()))
    signed = {
        "X-Omni-Desktop-Action": "recreate",
        "X-Omni-Desktop-Timestamp": stamp,
        "X-Omni-Desktop-Signature": recreate_signature(token, stamp),
    }
    stranger = TestClient(__import__("app.main", fromlist=["app"]).app)
    assert stranger.post("/api/desktop/devices/local/recreate", headers=signed).status_code == 401
    restored = client.post("/api/desktop/devices/local/recreate", headers=signed)
    assert restored.status_code == 200, restored.text
    assert set(restored.json()) == {"id", "label", "created_at"}
    assert restored.json()["id"] == row["id"]
    assert "token" not in restored.json()
    alive = _binding(client, token)
    assert alive.status_code == 200
    assert alive.json()["device_id"] == row["id"]
    assert _row(token)["revoked_at"] is None
    assert _row(token)["origin"] == "local_auto"


def test_local_mode_closes_plaintext_enroll_and_vm_mode_still_requires_both(monkeypatch) -> None:
    token = f"local-secret-matrix-{uuid4().hex}"
    name, password = _named("local-matrix")
    user = _person(name, password)
    app = __import__("app.main", fromlist=["app"]).app
    vm = TestClient(app)
    _login(vm, name, password)
    enrolled = vm.post("/api/desktop/devices", json={"label": "vm-desk"})
    assert enrolled.status_code == 200, enrolled.text
    package = enrolled.json()["token"]
    device_id = int(enrolled.json()["id"])
    anonymous = TestClient(app)
    for path, status, _body in _work(anonymous, package, device_id):
        assert status == 401, path

    _enable(monkeypatch, token)
    closed = vm.post("/api/desktop/devices", json={"label": "nope"})
    assert closed.status_code == 404
    _login(vm, name, password)
    local_id = int(_binding(vm, token).json()["device_id"])
    for path, status, body in _work(anonymous, token, local_id):
        assert status in {200, 404, 409, 422}, (path, status, body)
    for path, status, _body in _work(anonymous, None, local_id):
        assert status == 403, path
    revoked = vm.post(f"/api/desktop/devices/{local_id}/revoke")
    assert revoked.status_code == 200
    for path, status, _body in _work(anonymous, token, local_id):
        assert status == 403, path

    monkeypatch.setattr(settings, "desktop_local_mode", False)
    hidden = anonymous.get("/api/desktop/local/binding", headers={"X-Omni-Package": package})
    assert hidden.status_code == 404
    other_name, other_password = _named("local-mismatch")
    other = _person(other_name, other_password)
    mismatch = TestClient(app)
    _login(mismatch, other_name, other_password)
    monkeypatch.setattr(settings, "desktop_local_mode", True)
    crossed = mismatch.post(
        "/api/desktop/work/claim",
        json={"device_id": device_id},
        headers={"X-Omni-Package": package},
    )
    assert crossed.status_code == 403
    assert user != other


def test_login_clears_the_bootstrap_password_marker(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "omni_data_dir", str(tmp_path))
    marker = Path(tmp_path) / "bootstrap_password_pending"
    marker.write_text("1", encoding="utf-8")
    client = TestClient(__import__("app.main", fromlist=["app"]).app)
    response = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": TEST_ADMIN_PASSWORD},
    )
    assert response.status_code == 200
    assert not marker.exists()
    clear_bootstrap_password_pending()


def test_orphaned_running_task_with_a_finished_delivery_does_not_block_busy(tmp_path, monkeypatch) -> None:
    reset_wait_observations()
    monkeypatch.setattr("app.services.desktop_runtime.active_job_count", lambda: 0)
    monkeypatch.setattr("app.services.desktop_runtime.maintenance_locked", lambda: False)
    from app.core.chat_activity import reset_chat_turns

    reset_chat_turns()
    local = create_engine(f"sqlite:///{tmp_path / 'busy.db'}")
    Base.metadata.create_all(local)
    db = sessionmaker(bind=local, autoflush=False, autocommit=False)()
    try:
        db.add(User(id=1, external_id="busy", name="busy"))
        db.add(ChatSession(id=1, user_id=1, title="busy"))
        orphan = TaskRun(
            user_id=1,
            session_id=1,
            generation=1,
            status="running",
            allowed_tools="[]",
            kind="job",
            goal="",
        )
        live = TaskRun(
            user_id=1,
            session_id=1,
            generation=2,
            status="running",
            allowed_tools="[]",
            kind="job",
            goal="",
        )
        db.add(orphan)
        db.add(live)
        db.commit()
        db.add(
            TaskDelivery(
                delivery_id="orphan-delivery",
                worker_incarnation="old",
                celery_request_id="req-orphan",
                child_pid=1,
                task_run_id=orphan.id,
                exited_at=datetime.now(timezone.utc),
                exitcode="startup_reconcile:incarnation_changed",
            )
        )
        db.add(
            TaskDelivery(
                delivery_id="live-delivery",
                worker_incarnation="current",
                celery_request_id="req-live",
                child_pid=2,
                task_run_id=live.id,
                exited_at=None,
            )
        )
        db.commit()
        both = runtime_busy(db)
        assert both["hard"]["running_tasks"] == 1
        db.delete(live)
        db.commit()
        quiet = runtime_busy(db)
        assert quiet["hard"]["running_tasks"] == 0
        assert quiet["busy"] is False
    finally:
        reset_wait_observations()
        db.close()


def test_worker_treats_not_enrolled_as_a_wait_and_revoked_as_a_pause() -> None:
    assert binding_state(409, "not_enrolled") == "not_enrolled"
    assert binding_state(403, "revoked") == "revoked"
    assert binding_state(403, "forbidden") == "forbidden"
    assert parse_worker_command('{"cmd": "resume"}\n') == "resume"
    assert parse_worker_command('{"cmd": "rebind"}') == "rebind"
    assert parse_worker_command('{"confirm_token": "t", "cmd": "resume"}') is None

    class Waiting:
        def get(self, path: str) -> dict:
            raise urllib.error.HTTPError(
                "http://127.0.0.1/api/desktop/local/binding",
                409,
                "Conflict",
                {},
                io.BytesIO(b'{"detail":"not_enrolled"}'),
            )

    gate = DeviceGate()
    assert refresh_binding(Waiting(), gate) == "not_enrolled"
    assert gate.snapshot() == (None, False)

    class Revoked:
        def get(self, path: str) -> dict:
            raise urllib.error.HTTPError(
                "http://127.0.0.1/api/desktop/local/binding",
                403,
                "Forbidden",
                {},
                io.BytesIO(b'{"detail":"revoked"}'),
            )

    assert refresh_binding(Revoked(), gate) == "revoked"
    assert gate.snapshot() == (None, True)
    assert gate.pause_reason() == "revoked"
    gate.clear_id()

    class Ready:
        def get(self, path: str) -> dict:
            return {"device_id": 7, "user_id": 3, "label": "desk"}

    assert refresh_binding(Ready(), gate) == "ready"
    assert gate.snapshot() == (7, False)


def test_local_pickup_waits_through_409_and_legacy_403_still_exits(tmp_path, monkeypatch) -> None:
    class Waiting:
        def get(self, path: str) -> dict:
            raise urllib.error.HTTPError(
                "http://127.0.0.1/api/desktop/local/binding",
                409,
                "Conflict",
                {},
                io.BytesIO(json.dumps({"detail": "not_enrolled"}).encode()),
            )

        def post(self, path: str, body: dict) -> dict:
            raise AssertionError(path)

    gate = DeviceGate()
    install_gate(gate)
    stop = threading.Event()
    errors: list[BaseException] = []

    def run() -> None:
        try:
            local_pickup_loop(Waiting(), tmp_path, stop, io.StringIO(), gate)
        except BaseException as exc:  # noqa: BLE001 - the loop must not exit the process
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    time.sleep(0.3)
    stop.set()
    thread.join(3)
    install_gate(None)
    assert errors == []
    assert not thread.is_alive()

    class Denied:
        def post(self, path: str, body: dict) -> dict:
            raise urllib.error.HTTPError(
                "http://127.0.0.1" + path,
                403,
                "Forbidden",
                {},
                io.BytesIO(b'{"detail":"no"}'),
            )

    monkeypatch.setenv("DESKTOP_DEVICE_ID", "4")
    with pytest.raises(SystemExit):
        pickup_loop(Denied(), tmp_path, threading.Event())


def test_local_llm_settings_apply_without_returning_the_key(monkeypatch) -> None:
    from app.services.desktop_devices import recreate_signature

    token = f"local-secret-llm-{uuid4().hex}"
    name, password = _named("local-llm")
    _person(name, password)
    previous_url = settings.llm_base_url
    previous_key = settings.llm_api_key
    secret = f"sk-win7-{uuid4().hex}"
    try:
        _enable(monkeypatch, token, "llm-desk")
        client = TestClient(__import__("app.main", fromlist=["app"]).app)
        _login(client, name, password)
        closed = client.post("/api/desktop/local/llm", json={"baseUrl": "https://llm.example/v1", "apiKey": secret})
        assert closed.status_code == 403
        stamp = str(int(time.time()))
        headers = {
            "X-Omni-Desktop-Action": "llm",
            "X-Omni-Desktop-Timestamp": stamp,
            "X-Omni-Desktop-Signature": recreate_signature(token, stamp, "llm"),
        }
        saved = client.post(
            "/api/desktop/local/llm",
            json={"baseUrl": "https://llm.example/v1", "apiKey": secret},
            headers=headers,
        )
        assert saved.status_code == 200, saved.text
        assert saved.json() == {"llmBaseUrl": "https://llm.example/v1", "apiKeySet": True}
        assert secret not in saved.text
        assert settings.llm_base_url == "https://llm.example/v1"
        assert settings.llm_api_key == secret
        kept = client.post(
            "/api/desktop/local/llm",
            json={"baseUrl": "https://llm.example/v1", "apiKey": ""},
            headers={
                **headers,
                "X-Omni-Desktop-Timestamp": stamp,
                "X-Omni-Desktop-Signature": recreate_signature(token, stamp, "llm"),
            },
        )
        assert kept.status_code == 200, kept.text
        assert kept.json()["apiKeySet"] is True
        assert settings.llm_api_key == secret
        cleared = client.post(
            "/api/desktop/local/llm",
            json={"baseUrl": "  ", "apiKey": ""},
            headers=headers,
        )
        assert cleared.status_code == 200, cleared.text
        assert cleared.json() == {"llmBaseUrl": "", "apiKeySet": True}
        assert secret not in cleared.text
        assert settings.llm_base_url == type(settings).model_fields["llm_base_url"].default
        assert settings.llm_api_key == secret
        monkeypatch.setattr(settings, "desktop_local_mode", False)
        hidden = client.post(
            "/api/desktop/local/llm",
            json={"baseUrl": "https://other.example", "apiKey": "other-key"},
            headers=headers,
        )
        assert hidden.status_code == 404
        assert settings.llm_base_url == type(settings).model_fields["llm_base_url"].default
    finally:
        settings.llm_base_url = previous_url
        settings.llm_api_key = previous_key


def test_update_hold_pauses_new_desktop_work_claims(monkeypatch) -> None:
    from app.tasks.inproc_runner import hold_for_update, release_update_hold, reset_update_hold

    token = f"local-secret-hold-{uuid4().hex}"
    name, password = _named("local-hold")
    _enable(monkeypatch, token)
    owner = _person(name, password)
    client = TestClient(__import__("app.main", fromlist=["app"]).app)
    _login(client, name, password)
    device_id = int(_binding(client, token).json()["device_id"])
    request_id = f"hold-claim-{uuid4().hex}"
    db = SessionLocal()
    try:
        db.add(
            DesktopWorkItem(
                request_id=request_id,
                user_id=owner,
                device_id=None,
                task_run_id=1,
                tool_call_pk=int(uuid4().int % 1_000_000_000) + 1,
                tool_call_id="hold-claim",
                action="read_file",
                status="queued",
            )
        )
        db.commit()
    finally:
        db.close()

    reset_update_hold()
    granted = hold_for_update()
    assert granted is not None
    paused = client.post(
        "/api/desktop/work/claim",
        json={"device_id": device_id},
        headers={"X-Omni-Package": token},
    )
    assert paused.status_code == 200, paused.text
    assert paused.json()["kind"] == "empty"
    db = SessionLocal()
    try:
        held = db.get(DesktopWorkItem, request_id)
        assert held is not None
        assert held.status == "queued"
    finally:
        db.close()

    assert release_update_hold(granted["hold_token"]) is True
    claimed = client.post(
        "/api/desktop/work/claim",
        json={"device_id": device_id},
        headers={"X-Omni-Package": token},
    )
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["kind"] == "claimed"
    assert claimed.json()["request_id"] == request_id
    reset_update_hold()

    monkeypatch.setattr(settings, "desktop_local_mode", False)
    reset_update_hold()
    granted = hold_for_update()
    vm_name, vm_password = _named("vm-hold")
    vm_user = _person(vm_name, vm_password)
    vm = TestClient(__import__("app.main", fromlist=["app"]).app)
    _login(vm, vm_name, vm_password)
    enrolled = vm.post("/api/desktop/devices", json={"label": "vm-hold"})
    assert enrolled.status_code == 200, enrolled.text
    vm_request = f"vm-hold-{uuid4().hex}"
    db = SessionLocal()
    try:
        db.add(
            DesktopWorkItem(
                request_id=vm_request,
                user_id=vm_user,
                device_id=None,
                task_run_id=1,
                tool_call_pk=int(uuid4().int % 1_000_000_000) + 1,
                tool_call_id="vm-hold",
                action="read_file",
                status="queued",
            )
        )
        db.commit()
    finally:
        db.close()
    vm_claim = vm.post(
        "/api/desktop/work/claim",
        json={"device_id": int(enrolled.json()["id"])},
        headers={"X-Omni-Package": enrolled.json()["token"]},
    )
    reset_update_hold()
    assert granted is not None
    assert vm_claim.status_code == 200, vm_claim.text
    assert vm_claim.json()["kind"] == "claimed"
