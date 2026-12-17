"""In-process replacement for Celery worker and beat.

The scheduler and the job pool start only when ``TASK_RUNNER_MODE=inprocess``.
Importing this module does not import Celery.
"""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from app.core.config import settings

_HOLD_TTL_S = 60.0
_SHUTDOWN_WAIT_S = 8.0
_WORKERS = 4

_state = threading.Lock()
_hold: tuple[str, float] | None = None
_runner: "InProcessTaskRunner | None" = None


def hold_for_update(*, now: float | None = None) -> dict | None:
    """Take the single in-memory update hold. It expires after 60 seconds."""
    global _hold
    moment = time.monotonic() if now is None else now
    with _state:
        if _hold is not None and _hold[1] > moment:
            return None
        token = uuid4().hex
        _hold = (token, moment + _HOLD_TTL_S)
        return {"hold_token": token, "ttl_seconds": int(_HOLD_TTL_S)}


def release_update_hold(token: str, *, now: float | None = None) -> bool:
    global _hold
    moment = time.monotonic() if now is None else now
    with _state:
        if _hold is None:
            return False
        current, until = _hold
        if until <= moment:
            _hold = None
            return False
        if current != str(token):
            return False
        _hold = None
        return True


def hold_active(*, now: float | None = None) -> bool:
    global _hold
    moment = time.monotonic() if now is None else now
    with _state:
        if _hold is None:
            return False
        if _hold[1] <= moment:
            _hold = None
            return False
        return True


def reset_update_hold() -> None:
    global _hold
    with _state:
        _hold = None


class InProcessTaskRunner:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._jobs = threading.Lock()
        self._active = 0
        self._maint = 0
        self._pool = ThreadPoolExecutor(max_workers=_WORKERS, thread_name_prefix="omni-job")
        self._thread = threading.Thread(target=self._loop, name="omni-beat", daemon=True)

    def start(self) -> None:
        if not self._thread.is_alive():
            self._thread.start()

    def active_job_count(self) -> int:
        with self._jobs:
            return self._active

    def maintenance_locked(self) -> bool:
        with self._jobs:
            return self._maint > 0

    def submit_run_job(
        self,
        task_run_id: int,
        dispatch_token: str,
        dispatch_epoch: int,
        intent_version: int,
    ) -> bool:
        if hold_active():
            return False
        with self._jobs:
            self._active += 1

        def _wrapped() -> None:
            try:
                self._execute(int(task_run_id), str(dispatch_token), int(dispatch_epoch), int(intent_version))
            finally:
                with self._jobs:
                    self._active -= 1

        self._pool.submit(_wrapped)
        return True

    def run_named(self, name: str) -> None:
        self._run_maint(name)

    def shutdown(self, timeout: float = _SHUTDOWN_WAIT_S) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=1)
        self._pool.shutdown(wait=False, cancel_futures=False)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and self.active_job_count() > 0:
            time.sleep(0.02)

    def _execute(
        self,
        task_run_id: int,
        dispatch_token: str,
        dispatch_epoch: int,
        intent_version: int,
    ) -> None:
        import os

        from app.core.db import SessionLocal
        from app.services.delivery_bind import bind_delivery, insert_delivery, mark_exit, publish_incarnation, reset_delivery
        from app.tasks.job_body import execute_job

        publish_incarnation()
        db = SessionLocal()
        try:
            delivery_id = insert_delivery(
                db,
                request_id=f"inproc-{uuid4().hex}",
                pid=os.getpid(),
                task_run_id=task_run_id,
            )
            db.commit()
        finally:
            db.close()
        bind_delivery(delivery_id)
        code = "ok"
        try:
            execute_job(task_run_id, dispatch_token, dispatch_epoch, intent_version)
        except Exception as exc:
            code = f"error:{type(exc).__name__}"
            raise
        finally:
            exit_db = SessionLocal()
            try:
                mark_exit(exit_db, delivery_id, code)
            finally:
                exit_db.close()
            reset_delivery()

    def _loop(self) -> None:
        now = time.monotonic()
        nxt = {
            "watch-task-runs": now + 60,
            "memory-schedule-pulse": now + _pulse_interval(),
            "sqlite-wal-checkpoint": now + 1800,
            "recover-stale-document-ingests": now + _pulse_interval(),
        }
        while not self._stop.wait(1.0):
            moment = time.monotonic()
            for name, due in list(nxt.items()):
                if moment < due:
                    continue
                if name == "recover-stale-document-ingests" and not settings.kb_enabled:
                    nxt[name] = moment + _pulse_interval()
                    continue
                self._run_maint(name)
                nxt[name] = moment + _interval(name)

    def _run_maint(self, name: str) -> None:
        with self._jobs:
            self._maint += 1
        try:
            _dispatch_beat(name)
        finally:
            with self._jobs:
                self._maint -= 1


def _pulse_interval() -> float:
    return float(max(60, int(settings.celery_stale_check_seconds)))


def _interval(name: str) -> float:
    if name == "watch-task-runs":
        return 60.0
    if name == "sqlite-wal-checkpoint":
        return 1800.0
    return _pulse_interval()


def scheduled_beat_names(*, kb_enabled: bool | None = None) -> tuple[str, ...]:
    enabled = settings.kb_enabled if kb_enabled is None else kb_enabled
    names = ["watch-task-runs", "memory-schedule-pulse", "sqlite-wal-checkpoint"]
    if enabled:
        names.append("recover-stale-document-ingests")
    return tuple(names)


def _dispatch_beat(name: str) -> None:
    if name == "watch-task-runs":
        from app.tasks.watchdog_body import sweep_task

        sweep_task()
        return
    if name == "memory-schedule-pulse":
        from app.tasks.pulse_body import run_pulse

        run_pulse()
        return
    if name == "sqlite-wal-checkpoint":
        from app.core.db import checkpoint_wal

        checkpoint_wal(closing=False)
        return
    if name == "recover-stale-document-ingests":
        if not settings.kb_enabled:
            return
        from app.core.db import maintenance_session
        from app.rag.ingestion import recover_stale_ingests

        db = maintenance_session()
        try:
            recover_stale_ingests(db, stale_after_seconds=settings.celery_stale_after_seconds)
        finally:
            db.close()


def start_runner() -> InProcessTaskRunner:
    global _runner
    with _state:
        if _runner is None:
            _runner = InProcessTaskRunner()
            _runner.start()
        return _runner


def stop_runner() -> None:
    global _runner
    with _state:
        runner = _runner
        _runner = None
    if runner is not None:
        runner.shutdown()


def get_runner() -> InProcessTaskRunner | None:
    return _runner


def submit_run_job(
    task_run_id: int,
    dispatch_token: str,
    dispatch_epoch: int,
    intent_version: int,
) -> bool:
    runner = _runner
    if runner is None:
        runner = start_runner()
    return runner.submit_run_job(task_run_id, dispatch_token, dispatch_epoch, intent_version)


def active_job_count() -> int:
    runner = _runner
    if runner is None:
        return 0
    return runner.active_job_count()


def maintenance_locked() -> bool:
    runner = _runner
    if runner is None:
        return False
    return runner.maintenance_locked()
