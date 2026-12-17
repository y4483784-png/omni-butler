"""In-process jobs keep a live delivery until they finish."""

from __future__ import annotations

import os
import threading
import time

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.db import SessionLocal
from app.models.models import (
    Base,
    DesktopWorkItem,
    ScheduleConfirmClaim,
    Session as ChatSession,
    TaskDelivery,
    TaskRun,
    User,
)
from app.services.call_policy import recovery_decision
from app.services.delivery_bind import reconcile_stale_deliveries
from app.services.desktop_runtime import WAIT_CEILING_MS, reset_wait_observations, runtime_busy
from app.tasks.inproc_runner import (
    InProcessTaskRunner,
    hold_active,
    hold_for_update,
    release_update_hold,
    reset_update_hold,
    scheduled_beat_names,
)


def _private_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'desk.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine, autoflush=False, autocommit=False)()
    db.add(User(id=1, external_id="desk", name="desk"))
    db.add(ChatSession(id=1, user_id=1, title="desk"))
    db.commit()
    return db


def _task(db, *, status: str, generation: int, kind: str = "job") -> TaskRun:
    row = TaskRun(
        user_id=1,
        session_id=1,
        generation=generation,
        status=status,
        allowed_tools="[]",
        kind=kind,
        goal="",
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def test_beat_names_skip_ingest_recovery_when_kb_is_off():
    off = scheduled_beat_names(kb_enabled=False)
    on = scheduled_beat_names(kb_enabled=True)
    assert "watch-task-runs" in off
    assert "memory-schedule-pulse" in off
    assert "sqlite-wal-checkpoint" in off
    assert "recover-stale-document-ingests" not in off
    assert "recover-stale-document-ingests" in on


def test_checkpoint_beat_is_passive(monkeypatch):
    seen = {}

    def _checkpoint(*, closing: bool) -> None:
        seen["closing"] = closing

    monkeypatch.setattr("app.core.db.checkpoint_wal", _checkpoint)
    runner = InProcessTaskRunner()
    try:
        runner.run_named("sqlite-wal-checkpoint")
    finally:
        runner.shutdown(timeout=1)
    assert seen == {"closing": False}


def test_active_job_stays_unexited_through_a_sweep(monkeypatch):
    reset_update_hold()
    started = threading.Event()
    release = threading.Event()

    def _block(*_args):
        started.set()
        assert release.wait(5)

    monkeypatch.setattr("app.tasks.job_body.execute_job", _block)
    monkeypatch.setattr("app.services.resume.dispatch_task", lambda *_a, **_k: 0)
    task = _task(SessionLocal(), status="running", generation=900000 + int.from_bytes(os.urandom(3), "big"))
    runner = InProcessTaskRunner()
    try:
        assert runner.submit_run_job(task.id, "token", 1, 1) is True
        assert started.wait(5)
        db = SessionLocal()
        try:
            delivery = db.query(TaskDelivery).filter(TaskDelivery.task_run_id == task.id).one()
            assert delivery.exited_at is None
            assert delivery.celery_request_id.startswith("inproc-")
            db.rollback()
            monkeypatch.setattr(
                "app.tasks.watchdog_body.load_open_ids",
                lambda _db: (task.id,),
            )
            import app.tasks.watchdog as watchdog

            monkeypatch.setattr(watchdog, "load_open_ids", lambda _db: (task.id,))
            watchdog.run_sweep()
            db.expire_all()
            assert db.get(TaskDelivery, delivery.delivery_id).exited_at is None
            assert recovery_decision(name="web", handed_off=True, exited=False, handed_count=1) == "park"
        finally:
            db.close()
        release.set()
        for _ in range(50):
            if runner.active_job_count() == 0:
                break
            time.sleep(0.05)
        db = SessionLocal()
        try:
            delivery = db.query(TaskDelivery).filter(TaskDelivery.task_run_id == task.id).one()
            assert delivery.exited_at is not None
            assert delivery.exitcode == "ok"
        finally:
            db.close()
    finally:
        release.set()
        runner.shutdown(timeout=2)
        db = SessionLocal()
        try:
            db.query(TaskDelivery).filter(TaskDelivery.task_run_id == task.id).delete()
            db.query(TaskRun).filter(TaskRun.id == task.id).delete()
            db.commit()
        finally:
            db.close()


def test_reconcile_closes_a_previous_incarnation_only(tmp_path):
    db = _private_db(tmp_path)
    try:
        db.add(
            TaskDelivery(
                delivery_id="old",
                worker_incarnation="previous",
                celery_request_id="inproc-old",
                child_pid=1,
            )
        )
        db.add(
            TaskDelivery(
                delivery_id="live",
                worker_incarnation="current",
                celery_request_id="inproc-live",
                child_pid=1,
            )
        )
        db.commit()
        closed = reconcile_stale_deliveries(db, "current")
        assert closed == 1
        db.expire_all()
        old = db.get(TaskDelivery, "old")
        live = db.get(TaskDelivery, "live")
        assert old.exited_at is not None
        assert old.exitcode == "startup_reconcile:incarnation_changed"
        assert live.exited_at is None
        assert recovery_decision(name="web", handed_off=True, exited=True, handed_count=1) == "unknown"
    finally:
        db.close()


def test_hold_blocks_a_new_inprocess_job_and_not_celery(monkeypatch):
    reset_update_hold()
    now = time.monotonic()
    granted = hold_for_update(now=now)
    assert granted["ttl_seconds"] == 60
    assert hold_for_update(now=now + 1) is None
    assert release_update_hold("nope", now=now + 1) is False
    assert hold_active(now=now + 1) is True
    runner = InProcessTaskRunner()
    try:
        assert runner.submit_run_job(1, "t", 1, 1) is False
        assert runner.active_job_count() == 0
    finally:
        runner.shutdown(timeout=1)
    assert release_update_hold(granted["hold_token"], now=now + 1) is True
    assert hold_active(now=now + 70) is False

    monkeypatch.setattr(settings, "task_runner_mode", "celery")
    hold_for_update(now=time.monotonic())
    called = {}

    def _delay(*args):
        called["args"] = args

    monkeypatch.setattr("app.tasks.job.run_job.delay", _delay)
    db = SessionLocal()
    try:
        row = _task(db, status="running", generation=900000 + int.from_bytes(os.urandom(3), "big"))
        row.dispatch_token = "held-token"
        db.commit()
        from app.services.resume import _publish_run

        _publish_run(db, row.id, "held-token")
        assert called["args"][0] == row.id
        db.query(TaskRun).filter(TaskRun.id == row.id).delete()
        db.commit()
    finally:
        db.close()
        reset_update_hold()


def test_waiting_cards_stop_blocking_at_the_ceiling(tmp_path, monkeypatch):
    from app.core.chat_activity import enter_chat_turn, reset_chat_turns

    reset_wait_observations()
    reset_chat_turns()
    db = _private_db(tmp_path)
    try:
        waiting = _task(db, status="waiting_person", generation=1)
        resource = _task(db, status="waiting_resource", generation=2)
        running = _task(db, status="running", generation=3)
        db.add(
            ScheduleConfirmClaim(
                token="open-1",
                user_id=1,
                session_id=1,
                status="open",
                action="calendar.create",
                fingerprint="open-fp",
            )
        )
        db.add(
            ScheduleConfirmClaim(
                token="unknown-1",
                user_id=1,
                session_id=1,
                status="unknown",
                action="calendar.create",
                fingerprint="unknown-fp",
            )
        )
        db.add(
            DesktopWorkItem(
                request_id="work-1",
                user_id=1,
                task_run_id=running.id,
                tool_call_pk=1,
                tool_call_id="call-1",
                action="read_file",
                status="queued",
            )
        )
        db.commit()
        monkeypatch.setattr("app.services.desktop_runtime.active_job_count", lambda: 2)
        monkeypatch.setattr("app.services.desktop_runtime.maintenance_locked", lambda: True)
        enter_chat_turn()
        early = runtime_busy(db, now=1_000)
        assert early["wait_ceiling_ms"] == WAIT_CEILING_MS == 30 * 60 * 1000
        assert early["busy"] is True
        assert early["hard"]["running_tasks"] == 1
        assert early["hard"]["desktop_work"] == 1
        assert early["hard"]["unknown_claims"] == 1
        assert early["hard"]["active_jobs"] == 2
        assert early["hard"]["maintenance_locked"] is True
        assert early["hard"]["chat_streams"] == 1
        kinds = {item["kind"]: item["blocks"] for item in early["waiting"]}
        assert kinds == {"waiting_person": True, "waiting_resource": True, "open": True}
        reset_chat_turns()
        monkeypatch.setattr("app.services.desktop_runtime.active_job_count", lambda: 0)
        monkeypatch.setattr("app.services.desktop_runtime.maintenance_locked", lambda: False)
        db.query(TaskRun).filter(TaskRun.id == running.id).delete()
        db.query(DesktopWorkItem).delete()
        db.query(ScheduleConfirmClaim).filter(ScheduleConfirmClaim.status == "unknown").delete()
        db.commit()
        still = runtime_busy(db, now=1_000 + (WAIT_CEILING_MS / 1000) - 1)
        assert still["busy"] is True
        assert all(item["blocks"] for item in still["waiting"])
        later = runtime_busy(db, now=1_000 + (WAIT_CEILING_MS / 1000))
        assert later["hard"]["running_tasks"] == 0
        assert later["busy"] is False
        assert {item["id"] for item in later["waiting"]} == {waiting.id, resource.id, "open-1"}
        assert all(item["blocks"] is False for item in later["waiting"])
    finally:
        reset_wait_observations()
        reset_chat_turns()
        db.close()
