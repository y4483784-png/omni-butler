from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text
from unittest.mock import patch

from app.core.db import SessionLocal, set_rls_context
from app.core.generation_stop import current_key
from app.models.models import CalendarEvent, Message, ScheduleConfirmClaim, Session as ChatSession, SessionInbox, TaskRun, User
from app.services import task_run
from app.services.calendar import void_draft_schedule_cards
from app.services.message_format import serialize_message
from app.services.resume import read_snapshot
from app.services.schedule_confirm import arm_remote_claim, issue_schedule_claim


def _user() -> int:
    db = SessionLocal()
    try:
        external_id = f"talk-{uuid4().hex}"
        user = User(external_id=external_id, name=external_id, is_active=1, password_hash="")
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id
    finally:
        db.close()


def _session(user_id: int) -> int:
    db = SessionLocal()
    try:
        row = ChatSession(user_id=user_id, title="talk")
        db.add(row)
        db.commit()
        db.refresh(row)
        return row.id
    finally:
        db.close()


def _pair() -> tuple[int, int]:
    user_id = _user()
    return user_id, _session(user_id)


def _inbox_texts(session_id: int, *, kind: str = "steer") -> list[str]:
    db = SessionLocal()
    try:
        rows = (
            db.query(SessionInbox)
            .filter(SessionInbox.session_id == session_id, SessionInbox.kind == kind)
            .order_by(SessionInbox.enqueued_seq.asc())
            .all()
        )
        return [row.text for row in rows]
    finally:
        db.close()


def _open_job(
    user_id: int,
    session_id: int,
    *,
    goal: str = "alpha",
    web: str = "allow",
) -> task_run.Turn:
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        job = task_run.open_alongside(
            db,
            user_id=user_id,
            session_id=session_id,
            kind="job",
            goal=goal,
            web_constraint=web,
        )
        db.commit()
        return job
    finally:
        db.close()


def test_a_session_cannot_open_a_second_loop():
    user_id, session_id = _pair()
    job = _open_job(user_id, session_id)
    assert job.kind == "job"
    assert job.status == "running"
    assert job.goal == "alpha"
    with pytest.raises(task_run.OpenLoopExists):
        _open_job(user_id, session_id, goal="second")
    kept = task_run.get(user_id=user_id, generation=job.generation)
    assert kept is not None
    assert kept.status == "running"
    assert kept.goal == "alpha"


def test_ensure_session_loop_reuses_the_open_row():
    user_id, session_id = _pair()
    first = _open_job(user_id, session_id, goal="alpha")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        again = task_run.ensure_session_loop(db, user_id=user_id, session_id=session_id, goal="beta")
        db.commit()
    finally:
        db.close()
    assert again.id == first.id
    assert again.goal == "alpha"


def test_continue_job_from_running_completed_or_stopped_rejects():
    user_id, session_id = _pair()
    running = task_run.begin_turn(user_id=user_id, session_id=session_id)
    with pytest.raises(task_run.LateResult) as caught:
        task_run.continue_job(user_id=user_id, generation=running.generation)
    assert caught.value.turn.status == "running"
    assert task_run.get(user_id=user_id, generation=running.generation).status == "running"

    task_run.finish(user_id=user_id, generation=running.generation)
    with pytest.raises(task_run.LateResult) as finished:
        task_run.continue_job(user_id=user_id, generation=running.generation)
    assert finished.value.turn.status == "completed"
    assert task_run.get(user_id=user_id, generation=running.generation).status == "completed"
    stayed = task_run.stop(user_id=user_id, generation=running.generation)
    assert stayed.status == "completed"

    other = task_run.begin_turn(user_id=user_id, session_id=session_id)
    task_run.stop(user_id=user_id, generation=other.generation)
    with pytest.raises(task_run.LateResult) as halted:
        task_run.continue_job(user_id=user_id, generation=other.generation)
    assert halted.value.turn.status == "stopped"
    assert task_run.get(user_id=user_id, generation=other.generation).status == "stopped"


def test_continue_job_from_waiting_returns_to_running():
    user_id, session_id = _pair()
    person = task_run.begin_turn(user_id=user_id, session_id=session_id)
    task_run.wait_for_person(user_id=user_id, generation=person.generation)
    resumed = task_run.continue_job(user_id=user_id, generation=person.generation)
    assert resumed.status == "running"

    resource = task_run.begin_turn(user_id=user_id, session_id=session_id)
    assert task_run.get(user_id=user_id, generation=person.generation).status == "stopped"
    task_run.wait_for_resource(user_id=user_id, generation=resource.generation)
    again = task_run.continue_job(user_id=user_id, generation=resource.generation)
    assert again.status == "running"


def test_event_inbox_open_alongside_still_inserts_a_turn():
    user_id, session_id = _pair()
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        opened = task_run.open_alongside(db, user_id=user_id, session_id=session_id)
        db.commit()
    finally:
        db.close()
    assert opened.kind == "turn"
    assert opened.status == "running"
    job = _open_job(user_id, session_id, goal="kept")
    assert task_run.get(user_id=user_id, generation=opened.generation).status == "running"
    assert task_run.get(user_id=user_id, generation=job.generation).status == "running"


_STAMP = datetime(2020, 1, 2, 3, 4, 5)
_RAW = {
    "title": "talk confirm",
    "start_at": "2026-11-04T10:00:00",
    "end_at": "2026-11-04T11:00:00",
    "participants": [],
    "location": "",
    "description": "",
    "meet": False,
}


def _admin_id() -> int:
    db = SessionLocal()
    try:
        return db.query(User).filter(User.external_id == "admin").one().id
    finally:
        db.close()


def _set_hold(user_id: int, generation: int, token: str, *, epoch: int = 0) -> None:
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        row = (
            db.query(TaskRun)
            .filter(TaskRun.user_id == user_id, TaskRun.generation == generation)
            .one()
        )
        row.exec_token = token
        row.exec_epoch = epoch
        row.last_progress_at = _STAMP
        db.commit()
    finally:
        db.close()


def _claim(token: str) -> ScheduleConfirmClaim:
    db = SessionLocal()
    try:
        row = db.get(ScheduleConfirmClaim, token)
        assert row is not None
        db.expunge(row)
        return row
    finally:
        db.close()


def _issue(user_id: int, session_id: int, task_id: int, *, title: str = "talk confirm") -> str:
    raw = {**_RAW, "title": title}
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        token, _expiry = issue_schedule_claim(
            db,
            user_id=user_id,
            session_id=session_id,
            action="calendar.create",
            raw=raw,
            task_run_ids=[task_id],
            expires_at=None,
        )
        return token
    finally:
        db.close()


def _card(session_id: int, role_token: str, title: str) -> None:
    db = SessionLocal()
    try:
        db.add(
            Message(
                session_id=session_id,
                role="assistant",
                content=title,
                schedule_card=json.dumps(
                    {"phase": "draft", "mode": "create", "title": title, "confirm_token": role_token},
                    ensure_ascii=False,
                ),
            )
        )
        db.commit()
    finally:
        db.close()


def _phase(session_id: int, token: str) -> str | None:
    db = SessionLocal()
    try:
        rows = db.query(Message).filter(Message.session_id == session_id, Message.role == "assistant").all()
    finally:
        db.close()
    for row in rows:
        card = json.loads(row.schedule_card or "{}")
        if isinstance(card, dict) and card.get("confirm_token") == token:
            return card.get("phase")
    return None


def test_supplement_changes_only_that_job_and_its_open_claim():
    user_id, session_id = _pair()
    job = _open_job(user_id, session_id, goal="alpha")
    other = _open_job(user_id, _session(user_id), goal="beta", web="forbid")
    _set_hold(user_id, job.generation, "worker-old")
    armed = _issue(user_id, session_id, job.id, title="armed card")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        assert arm_remote_claim(
            db,
            armed,
            "remote-1",
            exec_token="worker-old",
            exec_epoch=0,
            intent_version=1,
        )
        assert (
            arm_remote_claim(
                db,
                armed,
                "remote-2",
                exec_token="worker-old",
                exec_epoch=0,
                intent_version=1,
            )
            is False
        )
    finally:
        db.close()
    armed_row = _claim(armed)
    assert armed_row.status == "unknown"
    assert armed_row.remote_request_id == "remote-1"
    assert armed_row.intent_version == 1
    _set_hold(user_id, job.generation, "worker-old")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        assert (
            task_run.renew_hold(
                db,
                user_id=user_id,
                generation=job.generation,
                exec_token="worker-old",
                exec_epoch=0,
                intent_version=1,
            )
            == 1
        )
    finally:
        db.close()
    renewed = task_run.get(user_id=user_id, generation=job.generation)
    assert renewed.last_progress_at == _STAMP
    assert renewed.hold_until is not None
    open_token = _issue(user_id, session_id, job.id, title="open card")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        applied = task_run.apply_intent(
            db,
            user_id=user_id,
            generation=job.generation,
            text="more",
            web="allow",
            web_constraint_message_id=9,
        )
        held = task_run.renew_hold(
            db,
            user_id=user_id,
            generation=job.generation,
            exec_token="worker-old",
            exec_epoch=0,
            intent_version=1,
        )
    finally:
        db.close()
    assert applied.applied is True
    assert applied.task_run_id == job.id
    assert held == 1
    current = task_run.get(user_id=user_id, generation=job.generation)
    assert current.status == "running"
    assert current.intent_version == 1
    assert current.exec_token == "worker-old"
    assert current.goal == "alpha"
    assert _inbox_texts(session_id) == ["more"]
    assert current.web_constraint == "allow"
    assert current.web_constraint_message_id == 9
    untouched = task_run.get(user_id=user_id, generation=other.generation)
    assert untouched.status == "running"
    assert untouched.intent_version == 1
    assert untouched.goal == "beta"
    assert untouched.web_constraint == "forbid"
    kept = _claim(armed)
    assert kept.status == "unknown"
    assert kept.remote_request_id == "remote-1"
    assert kept.intent_version == 1
    cancelled = _claim(open_token)
    assert cancelled.status == "cancelled"
    assert cancelled.remote_request_id == ""


def test_redirect_to_forbid_denies_web_execution():
    user_id, session_id = _pair()
    allowed = _open_job(user_id, session_id, goal="look")
    _set_hold(user_id, allowed.generation, "worker-a")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        assert (
            task_run.claim_web_execution(
                db,
                user_id=user_id,
                generation=allowed.generation,
                exec_token="worker-a",
                exec_epoch=0,
                intent_version=1,
                tool="web",
            )
            == 1
        )
        assert (
            task_run.claim_web_execution(
                db,
                user_id=user_id,
                generation=allowed.generation,
                exec_token="worker-a",
                exec_epoch=0,
                intent_version=1,
                tool="calendar",
            )
            == 0
        )
        applied = task_run.apply_intent(
            db,
            user_id=user_id,
            generation=allowed.generation,
            text="stop searching",
            web="forbid",
            web_constraint_message_id=4,
        )
    finally:
        db.close()
    assert applied.applied is True
    current = task_run.get(user_id=user_id, generation=allowed.generation)
    assert current.web_constraint == "forbid"
    assert current.intent_version == 1
    assert current.goal == "look"
    assert _inbox_texts(session_id) == ["stop searching"]
    _set_hold(user_id, allowed.generation, "worker-b", epoch=current.exec_epoch)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        denied = task_run.claim_web_execution(
            db,
            user_id=user_id,
            generation=allowed.generation,
            exec_token="worker-b",
            exec_epoch=current.exec_epoch,
            intent_version=current.intent_version,
            tool="web_fetch",
        )
    finally:
        db.close()
    assert denied == 0
    denied_row = task_run.get(user_id=user_id, generation=allowed.generation)
    assert denied_row.web_constraint == "forbid"
    assert denied_row.last_progress_at == _STAMP


def test_release_hold_clears_the_worker_hold():
    user_id, session_id = _pair()
    job = _open_job(user_id, session_id)
    _set_hold(user_id, job.generation, "worker-c", epoch=3)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        row = (
            db.query(TaskRun)
            .filter(TaskRun.generation == job.generation, TaskRun.user_id == user_id)
            .one()
        )
        row.exec_epoch = 3
        row.dispatch_token = "reserved"
        row.dispatch_until = _STAMP
        db.commit()
        changed = task_run.release_hold(
            db,
            user_id=user_id,
            generation=job.generation,
            exec_token="worker-c",
            exec_epoch=3,
            intent_version=1,
            status="waiting_person",
        )
    finally:
        db.close()
    assert changed == 1
    released = task_run.get(user_id=user_id, generation=job.generation)
    assert released.status == "waiting_person"
    assert released.exec_token is None
    assert released.hold_until is None
    assert released.dispatch_token is None
    assert released.dispatch_until is None
    assert released.exec_epoch == 4


def test_waiting_resource_apply_intent_returns_to_running():
    user_id, session_id = _pair()
    job = _open_job(user_id, session_id, goal="wait")
    _set_hold(user_id, job.generation, "worker-d")
    task_run.wait_for_resource(user_id=user_id, generation=job.generation)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        applied = task_run.apply_intent(
            db,
            user_id=user_id,
            generation=job.generation,
            text="go",
            web="allow",
            web_constraint_message_id=None,
        )
    finally:
        db.close()
    assert applied.applied is True
    current = task_run.get(user_id=user_id, generation=job.generation)
    assert current.status == "running"
    assert current.continuation_due is True
    assert current.intent_version == 1
    assert current.goal == "wait"
    assert _inbox_texts(session_id) == ["go"]


def test_waiting_person_apply_intent_stays_waiting():
    user_id, session_id = _pair()
    job = _open_job(user_id, session_id, goal="ask")
    task_run.wait_for_person(user_id=user_id, generation=job.generation)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        applied = task_run.apply_intent(
            db,
            user_id=user_id,
            generation=job.generation,
            text="thanks",
            web="allow",
            web_constraint_message_id=None,
        )
    finally:
        db.close()
    assert applied.applied is True
    current = task_run.get(user_id=user_id, generation=job.generation)
    assert current.status == "waiting_person"
    assert current.exec_token is None
    assert current.continuation_due is True
    assert current.goal == "ask"
    assert _inbox_texts(session_id) == ["thanks"]


def test_apply_intent_on_a_turn_changes_nothing():
    user_id, session_id = _pair()
    turn = task_run.begin_turn(user_id=user_id, session_id=session_id)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        applied = task_run.apply_intent(
            db,
            user_id=user_id,
            generation=turn.generation,
            text="nope",
            web="forbid",
            web_constraint_message_id=3,
        )
    finally:
        db.close()
    assert applied.applied is False
    current = task_run.get(user_id=user_id, generation=turn.generation)
    assert current.status == "running"
    assert current.kind == "turn"
    assert current.intent_version == 1
    assert current.web_constraint == "allow"
    assert current.goal == ""


def test_a_later_allow_job_leaves_the_forbid_job():
    user_id, session_id = _pair()
    first = _open_job(user_id, session_id, goal="secret", web="forbid")
    second = _open_job(user_id, _session(user_id), goal="public", web="allow")
    assert task_run.get(user_id=user_id, generation=first.generation).web_constraint == "forbid"
    assert task_run.get(user_id=user_id, generation=second.generation).web_constraint == "allow"
    assert task_run.get(user_id=user_id, generation=first.generation).status == "running"
    assert second.status == "running"


def test_job_snapshot_lists_the_open_confirm_token_on_that_job():
    user_id, session_id = _pair()
    waiting = _open_job(user_id, session_id, goal="wait")
    other = _open_job(user_id, _session(user_id), goal="other")
    task_run.wait_for_person(user_id=user_id, generation=waiting.generation)
    token = _issue(user_id, session_id, waiting.id, title="wait card")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        snapshot = read_snapshot(db, user_id=user_id, session_id=session_id)
        db.commit()
    finally:
        db.close()
    by_id = {row["id"]: row for row in snapshot["jobs"]}
    assert by_id[waiting.id]["confirm_tokens"] == [token]
    assert other.id not in by_id
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        claim = db.get(ScheduleConfirmClaim, token)
        claim.status = "cancelled"
        db.commit()
        snapshot = read_snapshot(db, user_id=user_id, session_id=session_id)
        db.commit()
    finally:
        db.close()
    by_id = {row["id"]: row for row in snapshot["jobs"]}
    assert token in by_id[waiting.id]["confirm_tokens"]
    assert all(row["token"] != token for row in snapshot["claims"])
    assert other.id not in by_id


def test_void_keeps_a_waiting_job_card_and_cancels_a_turn_draft():
    user_id, session_id = _pair()
    job = _open_job(user_id, session_id, goal="hold")
    task_run.wait_for_person(user_id=user_id, generation=job.generation)
    turn = task_run.begin_turn(user_id=user_id, session_id=session_id)
    job_token = _issue(user_id, session_id, job.id, title="job card")
    turn_token = _issue(user_id, session_id, turn.id, title="turn card")
    _card(session_id, job_token, "job card")
    _card(session_id, turn_token, "turn card")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        void_draft_schedule_cards(db, session_id)
    finally:
        db.close()
    assert _claim(job_token).status == "open"
    assert _phase(session_id, job_token) == "draft"
    assert _claim(turn_token).status == "cancelled"
    assert _phase(session_id, turn_token) == "cancelled"
    assert task_run.get(user_id=user_id, generation=job.generation).status == "waiting_person"


def test_void_keeps_the_running_job_named_by_a_supplement():
    user_id, session_id = _pair()
    job = _open_job(user_id, session_id, goal="run")
    turn = task_run.begin_turn(user_id=user_id, session_id=session_id)
    job_token = _issue(user_id, session_id, job.id, title="running card")
    turn_token = _issue(user_id, session_id, turn.id, title="draft card")
    _card(session_id, job_token, "running card")
    _card(session_id, turn_token, "draft card")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        applied = task_run.apply_intent(
            db,
            user_id=user_id,
            generation=job.generation,
            text="extra",
            web="allow",
            web_constraint_message_id=None,
        )
        void_draft_schedule_cards(db, session_id, keep_task_run_id=job.id)
    finally:
        db.close()
    assert applied.applied is True
    assert _claim(job_token).status == "cancelled"
    assert _phase(session_id, job_token) == "draft"
    assert _claim(turn_token).status == "cancelled"
    assert _phase(session_id, turn_token) == "cancelled"


def test_confirming_a_cancelled_unarmed_card_does_not_write(plain_client: TestClient):
    user_id = _admin_id()
    session_id = _session(user_id)
    job = _open_job(user_id, session_id, goal="order")
    token = _issue(user_id, session_id, job.id)
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        task_run.apply_intent(
            db,
            user_id=user_id,
            generation=job.generation,
            text="never mind",
            web="allow",
            web_constraint_message_id=None,
        )
    finally:
        db.close()
    assert _claim(token).status == "cancelled"
    saved = plain_client.post(
        "/api/calendar",
        json={**_RAW, "confirm_token": token},
    )
    assert saved.status_code == 409
    db = SessionLocal()
    try:
        assert db.query(CalendarEvent).filter(CalendarEvent.title == "talk confirm").count() == 0
    finally:
        db.close()


def test_talk_revision_upgrades_sqlite(tmp_path):
    database = tmp_path / "talk.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{database}"
    env["DATABASE_MIGRATE_URL"] = ""
    env["REDIS_ENABLED"] = "false"
    backend = Path(__file__).resolve().parents[1]
    upgrade = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert upgrade.returncode == 0, upgrade.stderr
    from sqlalchemy import create_engine

    engine = create_engine(env["DATABASE_URL"])
    inspector = inspect(engine)
    columns = {column["name"] for column in inspector.get_columns("task_runs")}
    assert {
        "kind",
        "goal",
        "web_constraint",
        "web_constraint_message_id",
        "intent_version",
        "last_progress_at",
        "dispatch_token",
        "dispatch_epoch",
        "dispatch_until",
        "exec_token",
        "exec_epoch",
        "hold_until",
        "continuation_due",
    } <= columns
    claim_columns = {column["name"] for column in inspector.get_columns("schedule_confirm_claims")}
    assert "intent_version" in claim_columns
    with engine.connect() as conn:
        ddl = str(conn.execute(text("SELECT sql FROM sqlite_master WHERE name='task_runs'")).scalar())
    assert "turn" in ddl
    assert "job" in ddl
    assert "allow" in ddl
    assert "forbid" in ddl
    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0018_picture"],
        cwd=backend,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert down.returncode == 0, down.stderr
    inspector = inspect(engine)
    remaining = {column["name"] for column in inspector.get_columns("task_runs")}
    assert "kind" not in remaining
    assert "intent_version" not in {
        column["name"] for column in inspector.get_columns("schedule_confirm_claims")
    }
    again = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert again.returncode == 0, again.stderr
    engine.dispose()


def test_one_open_loop_revision_upgrades_sqlite(tmp_path):
    database = tmp_path / "open-loop.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{database}"
    env["DATABASE_MIGRATE_URL"] = ""
    env["REDIS_ENABLED"] = "false"
    backend = Path(__file__).resolve().parents[1]

    def alembic(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=backend,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    before = alembic("upgrade", "0029_session_inbox_doorbell")
    assert before.returncode == 0, before.stderr
    from sqlalchemy import create_engine

    engine = create_engine(env["DATABASE_URL"])
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (external_id, name, password_hash, is_active, is_admin) "
                "VALUES ('legacy-loop', 'legacy', '', 1, 0)"
            )
        )
        user_id = conn.execute(text("SELECT id FROM users WHERE external_id = 'legacy-loop'")).scalar_one()
        conn.execute(
            text("INSERT INTO sessions (user_id, title) VALUES (:user_id, 'legacy')"),
            {"user_id": user_id},
        )
        session_id = conn.execute(text("SELECT id FROM sessions WHERE title = 'legacy'")).scalar_one()
        conn.execute(
            text(
                "INSERT INTO task_runs (user_id, session_id, generation, status, allowed_tools, kind, goal, "
                "web_constraint, intent_version, dispatch_epoch, exec_epoch, continuation_due) "
                "VALUES (:user_id, :session_id, 1, 'running', '[]', 'job', 'older', 'allow', 1, 0, 1, 0)"
            ),
            {"user_id": user_id, "session_id": session_id},
        )
        older_id = conn.execute(text("SELECT id FROM task_runs WHERE generation = 1")).scalar_one()
        conn.execute(
            text(
                "INSERT INTO task_runs (user_id, session_id, generation, status, allowed_tools, kind, goal, "
                "web_constraint, intent_version, dispatch_epoch, exec_epoch, continuation_due) "
                "VALUES (:user_id, :session_id, 2, 'running', '[]', 'job', 'newer', 'allow', 1, 0, 1, 0)"
            ),
            {"user_id": user_id, "session_id": session_id},
        )
        conn.execute(
            text(
                "INSERT INTO task_steps (user_id, task_run_id, seq, phase, content, reasoning_content) "
                "VALUES (:user_id, :task_id, 1, 'awaiting_results', '', '')"
            ),
            {"user_id": user_id, "task_id": older_id},
        )
        step_id = conn.execute(text("SELECT id FROM task_steps WHERE task_run_id = :task_id"), {"task_id": older_id}).scalar_one()
        conn.execute(
            text(
                "INSERT INTO tool_calls (user_id, task_step_id, tool_call_id, position, name, arguments, state, intent_version) "
                "VALUES (:user_id, :step_id, 'legacy-call', 0, 'web', '{}', 'running', 1)"
            ),
            {"user_id": user_id, "step_id": step_id},
        )
    upgrade = alembic("upgrade", "head")
    assert upgrade.returncode == 0, upgrade.stderr
    with engine.connect() as conn:
        index_sql = conn.execute(
            text("SELECT sql FROM sqlite_master WHERE name = 'uq_task_runs_one_open_loop'")
        ).scalar()
        jobs = conn.execute(text("SELECT generation, status FROM task_runs ORDER BY generation")).fetchall()
        call_state = conn.execute(text("SELECT state FROM tool_calls")).scalar()
        notes = conn.execute(
            text("SELECT content FROM messages WHERE session_id = :session_id AND role = 'assistant'"),
            {"session_id": session_id},
        ).fetchall()
    assert index_sql is not None
    assert "uq_task_runs_one_open_loop" in index_sql
    assert jobs == [(1, "stopped"), (2, "running")]
    assert call_state == "cancelled"
    assert [row[0] for row in notes] == ["旧任务已结束，请再发一次"]
    down = alembic("downgrade", "0029_session_inbox_doorbell")
    assert down.returncode == 0, down.stderr
    with engine.connect() as conn:
        gone = conn.execute(
            text("SELECT name FROM sqlite_master WHERE name = 'uq_task_runs_one_open_loop'")
        ).fetchone()
    assert gone is None
    again = alembic("upgrade", "head")
    assert again.returncode == 0, again.stderr
    engine.dispose()


def test_init_db_adds_talk_columns_on_an_existing_sqlite_file(tmp_path):
    database = tmp_path / "old.db"
    conn = sqlite3.connect(database)
    conn.execute(
        "CREATE TABLE task_runs ("
        "id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, session_id INTEGER NOT NULL, "
        "generation INTEGER NOT NULL, status TEXT NOT NULL, allowed_tools TEXT NOT NULL, "
        "created_at DATETIME)"
    )
    conn.execute(
        "INSERT INTO task_runs (id, user_id, session_id, generation, status, allowed_tools, created_at) "
        "VALUES (1, 1, 1, 1, 'running', '[]', '2020-01-01 00:00:00')"
    )
    conn.execute(
        "CREATE TABLE schedule_confirm_claims ("
        "token TEXT PRIMARY KEY, user_id INTEGER, session_id INTEGER, status TEXT, "
        "remote_request_id TEXT NOT NULL DEFAULT '')"
    )
    conn.execute(
        "INSERT INTO schedule_confirm_claims (token, user_id, session_id, status, remote_request_id) "
        "VALUES ('claim-1', 1, 1, 'open', '')"
    )
    conn.commit()
    conn.close()
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{database}"
    env["DATABASE_MIGRATE_URL"] = ""
    env["REDIS_ENABLED"] = "false"
    script = """
from sqlalchemy import inspect, text
from app.core.db import engine, init_db

init_db()
columns = {column["name"] for column in inspect(engine).get_columns("task_runs")}
needed = {
    "kind", "goal", "web_constraint", "web_constraint_message_id", "intent_version",
    "last_progress_at", "dispatch_token", "dispatch_epoch", "dispatch_until",
    "exec_token", "exec_epoch", "hold_until", "continuation_due",
}
missing = needed - columns
assert not missing, missing
with engine.connect() as conn:
    row = conn.execute(text("SELECT kind, last_progress_at, intent_version, goal FROM task_runs WHERE id = 1")).one()
    claim = conn.execute(text("SELECT intent_version FROM schedule_confirm_claims WHERE token = 'claim-1'")).one()
assert row[0] == "turn", row
assert row[1] is None, row
assert row[2] == 1, row
assert row[3] == "", row
assert claim[0] == 1, claim
"""
    backend = Path(__file__).resolve().parents[1]
    ran = subprocess.run(
        [sys.executable, "-c", script],
        cwd=backend,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr


_WF_DONE = "你好"


def _jobs(session_id: int) -> list[TaskRun]:
    db = SessionLocal()
    try:
        rows = (
            db.query(TaskRun)
            .filter(TaskRun.session_id == session_id, TaskRun.kind == "job")
            .order_by(TaskRun.generation.asc())
            .all()
        )
        for row in rows:
            db.expunge(row)
        return rows
    finally:
        db.close()


def _user_messages(session_id: int) -> list[str]:
    db = SessionLocal()
    try:
        return [
            row.content
            for row in db.query(Message)
            .filter(Message.session_id == session_id, Message.role == "user")
            .order_by(Message.id.asc())
            .all()
        ]
    finally:
        db.close()


def _inbox_kinds(session_id: int) -> list[str]:
    db = SessionLocal()
    try:
        rows = (
            db.query(SessionInbox)
            .filter(SessionInbox.session_id == session_id)
            .order_by(SessionInbox.enqueued_seq.asc())
            .all()
        )
        return [row.kind for row in rows]
    finally:
        db.close()


def _post(client: TestClient, session_id: int, message: str) -> str:
    response = client.post("/api/chat", json={"session_id": session_id, "message": message})
    assert response.status_code == 200, response.text
    assert '"type": "done"' in response.text
    return response.text


def test_the_saved_user_line_is_not_sent_to_the_reply_twice(plain_client: TestClient, fake_llm):
    from app.core.llm import AnswerDelta

    user_id = _admin_id()
    session_id = _session(user_id)
    seen: dict = {}

    async def capture(messages, *_args, **_kwargs):
        seen["messages"] = list(messages)
        yield AnswerDelta(_WF_DONE)

    with patch("app.core.llm.stream_chat", side_effect=capture):
        response = plain_client.post(
            "/api/chat",
            json={"session_id": session_id, "message": "start the tea search"},
        )
    assert response.status_code == 200, response.text
    users = [
        item.get("content")
        for item in seen["messages"]
        if item.get("role") == "user" and item.get("content") == "start the tea search"
    ]
    assert users == ["start the tea search"]
    assert _user_messages(session_id) == ["start the tea search"]
    assert _inbox_kinds(session_id) == ["steer"]


def test_run_job_records_a_running_row_and_drops_its_binding():
    from app.services.resume import enqueue_job

    user_id, session_id = _pair()
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        enqueue_job(db, user_id=user_id, session_id=session_id, goal="alpha", web="allow", message_id=None)
    finally:
        db.close()
    rows = _jobs(session_id)
    assert len(rows) == 1
    assert rows[0].status == "running"
    assert rows[0].kind == "job"
    assert rows[0].goal == "alpha"
    assert rows[0].exec_token
    assert rows[0].web_constraint == "allow"
    assert current_key() is None
    db = SessionLocal()
    try:
        notes = db.query(Message).filter(Message.session_id == session_id, Message.role == "assistant").all()
    finally:
        db.close()
    assert [row.content for row in notes] == ["已开始：alpha"]


def test_a_second_message_is_a_steer_on_the_same_loop(plain_client: TestClient):
    user_id = _admin_id()
    session_id = _session(user_id)
    published: list = []

    def delay(*args, **_kwargs):
        published.append(args)
        return None

    with patch("app.tasks.job.run_job.delay", side_effect=delay):
        _post(plain_client, session_id, "start the tea search")
        _post(plain_client, session_id, "add this to the same work")
    rows = _jobs(session_id)
    assert len(rows) == 1
    assert rows[0].status == "running"
    assert rows[0].goal == "start the tea search"
    assert _inbox_texts(session_id) == ["start the tea search", "add this to the same work"]
    assert _inbox_kinds(session_id) == ["steer", "steer"]
    assert _user_messages(session_id) == ["start the tea search", "add this to the same work"]
    assert current_key() is None


def test_idle_and_busy_chat_sends_write_steer(plain_client: TestClient):
    user_id = _admin_id()
    session_id = _session(user_id)
    published: list = []

    def delay(*args, **_kwargs):
        published.append(args)
        return None

    with patch("app.tasks.job.run_job.delay", side_effect=delay):
        _post(plain_client, session_id, "hello from idle")
        _post(plain_client, session_id, "hello while busy")
    assert _inbox_kinds(session_id) == ["steer", "steer"]
    assert "followup" not in _inbox_kinds(session_id)


def test_stop_stops_the_session_loop(plain_client: TestClient):
    user_id = _admin_id()
    session_id = _session(user_id)
    job = _open_job(user_id, session_id, goal="budget")
    response = plain_client.post("/api/chat/stop", json={"session_id": session_id})
    assert response.status_code == 200, response.text
    assert task_run.get(user_id=user_id, generation=job.generation).status == "stopped"


def test_chat_does_not_call_classify_message(plain_client: TestClient, fake_llm):
    user_id = _admin_id()
    session_id = _session(user_id)
    called: list[int] = []

    def boom(*_args, **_kwargs):
        called.append(1)
        raise RuntimeError("classified")

    with patch("app.agents.dispatch.classify_message", boom, create=True):
        _post(plain_client, session_id, "hello from the fake")
    assert called == []
    assert _user_messages(session_id) == ["hello from the fake"]
    assert _jobs(session_id)


def test_second_request_includes_the_previous_assistant_turn(plain_client: TestClient, fake_llm):
    from app.core.llm import AnswerDelta

    user_id = _admin_id()
    session_id = _session(user_id)
    seen: list[list] = []

    async def capture(messages, *_args, **_kwargs):
        seen.append(list(messages))
        yield AnswerDelta("first-answer")

    with patch("app.core.llm.stream_chat", side_effect=capture):
        _post(plain_client, session_id, "remember this")
        _post(plain_client, session_id, "what did you just say")
    assert len(seen) >= 2
    blob = json.dumps(seen[-1], ensure_ascii=False)
    assert "first-answer" in blob
    assert "remember this" in blob


def test_leftover_steer_keeps_the_previous_assistant_reply(plain_client: TestClient, fake_llm):
    from app.core.llm import AnswerDelta
    from app.services.session_doorbell import ring
    from app.services.session_inbox import enqueue_steer

    user_id = _admin_id()
    session_id = _session(user_id)
    seen: list[list] = []
    injected = {"done": False}
    first = "m1-hello"
    steer = "m2-steer"
    answer = "m3-answer"

    async def capture(messages, *_args, **_kwargs):
        seen.append(list(messages))
        if not injected["done"]:
            injected["done"] = True
            db = SessionLocal()
            try:
                set_rls_context(db, user_id)
                row = Message(session_id=session_id, role="user", content=steer)
                db.add(row)
                db.commit()
                db.refresh(row)
                enqueue_steer(
                    db,
                    user_id=user_id,
                    session_id=session_id,
                    text=steer,
                    message_id=row.id,
                )
                ring(db, session_id)
                db.commit()
            finally:
                db.close()
            yield AnswerDelta(answer)
            return
        yield AnswerDelta("loop2-answer")

    with patch("app.core.llm.stream_chat", side_effect=capture):
        _post(plain_client, session_id, first)
    jobs = _jobs(session_id)
    assert len(jobs) == 2
    assert [job.status for job in jobs] == ["completed", "completed"]
    db = SessionLocal()
    try:
        rows = (
            db.query(Message)
            .filter(Message.session_id == session_id)
            .order_by(Message.id.asc())
            .all()
        )
        by_content = {row.content: row for row in rows}
        assert by_content[steer].id < by_content[answer].id
        inbox = (
            db.query(SessionInbox)
            .filter(SessionInbox.session_id == session_id)
            .order_by(SessionInbox.enqueued_seq.asc())
            .all()
        )
        assert [(row.text, row.status, row.task_run_id) for row in inbox] == [
            (first, "consumed", jobs[0].id),
            (steer, "consumed", jobs[1].id),
        ]
    finally:
        db.close()
    assert len(seen) >= 2
    turns = []
    for item in seen[-1]:
        role = item.get("role")
        content = item.get("content")
        if role in {"user", "assistant"} and content in {first, answer, steer}:
            turns.append((role, content))
    assert turns == [("user", first), ("assistant", answer), ("user", steer)]


def test_loop_request_includes_memory_summary_and_working_state(plain_client: TestClient, fake_llm, monkeypatch):
    from app.core.llm import AnswerDelta
    from app.models.models import MemoryItem

    monkeypatch.setattr("app.core.config.settings.memory_enabled", True)
    monkeypatch.setattr("app.services.memory.settings.memory_enabled", True)
    user_id = _admin_id()
    session_id = _session(user_id)
    db = SessionLocal()
    try:
        row = db.get(ChatSession, session_id)
        row.context_summary = "先前约定周五复盘"
        row.working_state = json.dumps({"last_document_ids": [7]})
        db.add(MemoryItem(user_id=user_id, kind="preference", key="style", content="回答尽量短"))
        db.commit()
    finally:
        db.close()
    seen: dict = {}

    async def capture(messages, *_args, **_kwargs):
        seen["messages"] = list(messages)
        yield AnswerDelta("ok")

    with patch("app.core.llm.stream_chat", side_effect=capture):
        _post(plain_client, session_id, "按上次约定继续")
    blob = json.dumps(seen["messages"], ensure_ascii=False)
    assert "【长期记忆】" in blob
    assert "回答尽量短" in blob
    assert "【会话摘要】" in blob
    assert "先前约定周五复盘" in blob
    assert "【当前工作状态】" in blob
    assert "7" in blob


def test_completed_turn_remembers_and_refreshes_context(plain_client: TestClient, fake_llm):
    user_id = _admin_id()
    session_id = _session(user_id)
    remembered: list[tuple] = []
    refreshed: list[int] = []

    def remember(*args, **kwargs):
        remembered.append((args, kwargs))

    def refresh(*args, **kwargs):
        refreshed.append(1)

    with (
        patch("app.api.chat._remember_turn_isolated", side_effect=remember),
        patch("app.api.chat._refresh_context_isolated", side_effect=refresh),
    ):
        _post(plain_client, session_id, "please remember this turn")
    assert remembered
    assert refreshed
    assert _jobs(session_id)[0].status == "completed"


def test_finish_completed_turn_runs_once_for_the_same_job(plain_client: TestClient, fake_llm):
    user_id = _admin_id()
    session_id = _session(user_id)
    remembered: list[int] = []
    refreshed: list[int] = []

    def remember(*_args, **_kwargs):
        remembered.append(1)

    def refresh(*_args, **_kwargs):
        refreshed.append(1)

    with (
        patch("app.api.chat._remember_turn_isolated", side_effect=remember),
        patch("app.api.chat._refresh_context_isolated", side_effect=refresh),
    ):
        _post(plain_client, session_id, "please remember this turn once")
        job = _jobs(session_id)[0]
        from app.tasks.job_body import _finish_completed_turn

        db = SessionLocal()
        try:
            set_rls_context(db, user_id)
            row = db.get(TaskRun, job.id)
            _finish_completed_turn(db, row)
            _finish_completed_turn(db, row)
        finally:
            db.close()
    assert remembered == [1]
    assert refreshed == [1]
    assert job.status == "completed"


def test_stopped_turn_does_not_write_memory(plain_client: TestClient, fake_llm):
    user_id = _admin_id()
    session_id = _session(user_id)
    remembered: list[int] = []

    def remember(*_args, **_kwargs):
        remembered.append(1)

    job = _open_job(user_id, session_id, goal="held")
    task_run.stop(user_id=user_id, generation=job.generation)
    with patch("app.api.chat._remember_turn_isolated", side_effect=remember):
        from app.tasks.job_body import _finish_completed_turn

        db = SessionLocal()
        try:
            set_rls_context(db, user_id)
            row = db.get(TaskRun, job.id)
            _finish_completed_turn(db, row)
        finally:
            db.close()
    assert remembered == []


def test_disconnecting_sse_leaves_the_loop_running(plain_client: TestClient):
    user_id = _admin_id()
    session_id = _session(user_id)
    published: list = []

    def delay(*args, **_kwargs):
        published.append(args)
        return None

    with patch("app.tasks.job.run_job.delay", side_effect=delay):
        with plain_client.stream(
            "POST",
            "/api/chat",
            json={"session_id": session_id, "message": "keep going"},
        ) as response:
            assert response.status_code == 200
    rows = _jobs(session_id)
    assert len(rows) == 1
    assert rows[0].status == "running"


def test_regenerate_does_not_classify_or_open_a_second_loop(plain_client: TestClient, fake_llm):
    user_id = _admin_id()
    session_id = _session(user_id)
    db = SessionLocal()
    try:
        db.add(Message(session_id=session_id, role="user", content="earlier"))
        assistant = Message(session_id=session_id, role="assistant", content="old")
        db.add(assistant)
        db.commit()
        db.refresh(assistant)
        assistant_id = assistant.id
    finally:
        db.close()
    called: list[int] = []

    def boom(*_args, **_kwargs):
        called.append(1)
        raise RuntimeError("classified")

    with patch("app.agents.dispatch.classify_message", boom, create=True):
        response = plain_client.post(
            "/api/chat",
            json={"session_id": session_id, "message": "", "regenerate_message_id": assistant_id},
        )
    assert response.status_code == 200, response.text
    assert called == []
    assert len(_jobs(session_id)) == 1
    assert _inbox_kinds(session_id) == ["steer"]


def test_serialize_message_marks_a_job_card_without_writing_it():
    user_id, session_id = _pair()
    job = _open_job(user_id, session_id, goal="card")
    turn = task_run.begin_turn(user_id=user_id, session_id=session_id)
    job_token = _issue(user_id, session_id, job.id, title="job card")
    turn_token = _issue(user_id, session_id, turn.id, title="turn card")
    _card(session_id, job_token, "job card")
    _card(session_id, turn_token, "turn card")
    db = SessionLocal()
    try:
        rows = db.query(Message).filter(Message.session_id == session_id, Message.role == "assistant").all()
        marked = {json.loads(row.schedule_card)["title"]: serialize_message(row)["scheduleCard"] for row in rows}
        stored = {json.loads(row.schedule_card)["title"]: json.loads(row.schedule_card) for row in rows}
    finally:
        db.close()
    assert marked["job card"]["task_kind"] == "job"
    assert "task_kind" not in stored["job card"]
    assert "task_kind" not in marked["turn card"]

