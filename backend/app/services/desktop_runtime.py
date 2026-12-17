"""Busy probe for the desktop updater.

Hard blockers are work that is actually running. Waiting cards block only
until ``WAIT_CEILING_MS`` after this process first reports them. Passive
``GET /api/sessions/{id}/events`` streams are not a blocker.
"""

from __future__ import annotations

import time

from sqlalchemy.orm import Session

from app.core.chat_activity import active_chat_streams
from app.models.models import DesktopWorkItem, ScheduleConfirmClaim, TaskDelivery, TaskRun
from app.tasks.inproc_runner import active_job_count, maintenance_locked

WAIT_CEILING_MS = 30 * 60 * 1000

_seen: dict[tuple[str, str], float] = {}


def _now() -> float:
    return time.monotonic()


def reset_wait_observations() -> None:
    _seen.clear()


def _first_seen(kind: str, ident: str, now: float) -> float:
    key = (kind, ident)
    if key not in _seen:
        _seen[key] = now
    return _seen[key]


def _waiting_rows(db: Session, now: float) -> list[dict]:
    rows: list[dict] = []
    tasks = (
        db.query(TaskRun.id, TaskRun.status)
        .filter(TaskRun.status.in_(("waiting_person", "waiting_resource")))
        .all()
    )
    for task_id, status in tasks:
        kind = str(status)
        first = _first_seen(kind, str(int(task_id)), now)
        age_ms = (now - first) * 1000
        rows.append(
            {
                "kind": kind,
                "id": int(task_id),
                "age_ms": int(age_ms),
                "blocks": age_ms < WAIT_CEILING_MS,
            }
        )
    claims = (
        db.query(ScheduleConfirmClaim.token)
        .filter(ScheduleConfirmClaim.status == "open")
        .all()
    )
    for (token,) in claims:
        first = _first_seen("open", str(token), now)
        age_ms = (now - first) * 1000
        rows.append(
            {
                "kind": "open",
                "id": str(token),
                "age_ms": int(age_ms),
                "blocks": age_ms < WAIT_CEILING_MS,
            }
        )
    return rows


def _live_running_tasks(db: Session) -> int:
    """Count running tasks that still have a live delivery.

    A crash can leave ``status='running'`` after every delivery has
    ``exited_at`` set. Those rows are not live work and must not keep the
    updater blocked. A running task with no delivery yet is still live.
    """
    running = db.query(TaskRun.id).filter(TaskRun.status == "running").all()
    ids = [int(row[0]) for row in running]
    if not ids:
        return 0
    deliveries = (
        db.query(TaskDelivery.task_run_id, TaskDelivery.exited_at)
        .filter(TaskDelivery.task_run_id.in_(ids))
        .all()
    )
    live_delivery: set[int] = set()
    exited: set[int] = set()
    for task_id, exited_at in deliveries:
        ident = int(task_id)
        if exited_at is None:
            live_delivery.add(ident)
        else:
            exited.add(ident)
    return sum(1 for ident in ids if ident in live_delivery or ident not in exited)


def hard_snapshot(db: Session) -> dict:
    return {
        "chat_streams": active_chat_streams(),
        "running_tasks": _live_running_tasks(db),
        "active_jobs": active_job_count(),
        "maintenance_locked": bool(maintenance_locked()),
        "desktop_work": int(
            db.query(DesktopWorkItem).filter(DesktopWorkItem.status.in_(("queued", "claimed"))).count()
        ),
        "unknown_claims": int(
            db.query(ScheduleConfirmClaim).filter(ScheduleConfirmClaim.status == "unknown").count()
        ),
    }


def hard_blocked(db: Session) -> bool:
    hard = hard_snapshot(db)
    return any(
        (
            hard["chat_streams"] > 0,
            hard["running_tasks"] > 0,
            hard["active_jobs"] > 0,
            hard["maintenance_locked"],
            hard["desktop_work"] > 0,
            hard["unknown_claims"] > 0,
        )
    )


def runtime_busy(db: Session, *, now: float | None = None) -> dict:
    moment = _now() if now is None else now
    hard = hard_snapshot(db)
    waiting = _waiting_rows(db, moment)
    hard_busy = any(
        (
            hard["chat_streams"] > 0,
            hard["running_tasks"] > 0,
            hard["active_jobs"] > 0,
            hard["maintenance_locked"],
            hard["desktop_work"] > 0,
            hard["unknown_claims"] > 0,
        )
    )
    wait_busy = any(item["blocks"] for item in waiting)
    return {
        "busy": bool(hard_busy or wait_busy),
        "hard": hard,
        "waiting": waiting,
        "wait_ceiling_ms": WAIT_CEILING_MS,
    }
