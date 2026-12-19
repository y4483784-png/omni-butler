from __future__ import annotations

import asyncio
import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import begin_immediate
from app.models.models import SESSION_EVENT_KINDS, ScheduleConfirmClaim, SessionEvent, TaskRun, TaskStep, ToolCall

_INSERT_CURSOR_POSTGRES = """
INSERT INTO session_cursors (session_id, user_id, published_seq)
VALUES (:session, :user_id, 0)
ON CONFLICT (session_id) DO NOTHING
"""

_INSERT_CURSOR_SQLITE = """
INSERT OR IGNORE INTO session_cursors (session_id, user_id, published_seq)
VALUES (:session, :user_id, 0)
"""

_LOCK_CURSOR_POSTGRES = """
SELECT published_seq FROM session_cursors WHERE session_id = :session FOR UPDATE
"""

_LOCK_CURSOR_SQLITE = """
UPDATE session_cursors SET published_seq = published_seq WHERE session_id = :session
"""

_READ_CURSOR = """
SELECT published_seq FROM session_cursors WHERE session_id = :session
"""

_BUMP_CURSOR = """
UPDATE session_cursors SET published_seq = published_seq + 1 WHERE session_id = :session
"""

_RESERVE_IDLE = """
UPDATE task_runs
SET dispatch_token = :token,
    dispatch_epoch = dispatch_epoch + 1,
    dispatch_until = :until
WHERE id = :id
  AND kind = 'job'
  AND status = 'running'
  AND exec_token IS NULL
  AND (dispatch_token IS NULL OR dispatch_until < :now)
"""

_RETIRE_HOLDER = """
UPDATE task_runs
SET exec_token = NULL,
    hold_until = NULL,
    dispatch_token = :token,
    dispatch_epoch = dispatch_epoch + 1,
    dispatch_until = :until
WHERE id = :id
  AND kind = 'job'
  AND status = 'running'
  AND exec_token IS NOT NULL
  AND hold_until < :now
"""

_RESERVE_WAITING = """
UPDATE task_runs
SET status = 'running',
    dispatch_token = :token,
    dispatch_epoch = dispatch_epoch + 1,
    dispatch_until = :until
WHERE id = :id
  AND kind = 'job'
  AND status = 'waiting_person'
  AND continuation_due = true
  AND exec_token IS NULL
  AND (dispatch_token IS NULL OR dispatch_until < :now)
"""

_RESERVE_RESOURCE = """
UPDATE task_runs
SET status = 'running',
    dispatch_token = :token,
    dispatch_epoch = dispatch_epoch + 1,
    dispatch_until = :until
WHERE id = :id
  AND kind = 'job'
  AND status = 'waiting_resource'
  AND continuation_due = true
  AND exec_token IS NULL
  AND (dispatch_token IS NULL OR dispatch_until < :now)
  AND EXISTS (
    SELECT 1 FROM desktop_work_items
    WHERE desktop_work_items.task_run_id = task_runs.id
  )
  AND NOT EXISTS (
    SELECT 1 FROM desktop_work_items
    WHERE desktop_work_items.task_run_id = task_runs.id
      AND desktop_work_items.status IN ('queued', 'claimed')
  )
"""

_ADOPT = """
UPDATE task_runs
SET exec_token = :worker,
    exec_epoch = exec_epoch + 1,
    hold_until = :until,
    dispatch_token = NULL,
    dispatch_until = NULL,
    continuation_due = false
WHERE id = :id
  AND kind = 'job'
  AND status = 'running'
  AND dispatch_token = :token
  AND dispatch_epoch = :epoch
  AND intent_version = :intent
  AND dispatch_until >= :now
  AND exec_token IS NULL
"""

_STREAM_WAIT_SECONDS = 0.25
_waiters: dict[int, set[asyncio.Event]] = {}
_waiter_guard = threading.Lock()
_listener_guard = threading.Lock()
_listener_installed = False


def _clock(now: datetime | None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc).replace(tzinfo=None)
    return moment.replace(microsecond=0)


def _window(now: datetime | None) -> tuple[datetime, datetime]:
    moment = _clock(now)
    return moment, moment + timedelta(seconds=float(settings.llm_timeout))


def _dialect(db: Session) -> str:
    bind = db.get_bind()
    return "" if bind is None else bind.dialect.name


def _begin_publication(db: Session) -> None:
    begin_immediate(db)


def _install_listener() -> None:
    global _listener_installed
    with _listener_guard:
        if _listener_installed:
            return

        def _after_commit(session: Session) -> None:
            waiting = session.info.pop("resume_wake", ())
            for session_id in waiting:
                _wake(int(session_id))

        def _after_rollback(session: Session) -> None:
            session.info.pop("resume_wake", None)

        event.listen(Session, "after_commit", _after_commit)
        event.listen(Session, "after_rollback", _after_rollback)
        _listener_installed = True


def _wake(session_id: int) -> None:
    with _waiter_guard:
        waiting = tuple(_waiters.get(int(session_id), ()))
    for waiter in waiting:
        waiter.set()


def register_waiter(session_id: int) -> asyncio.Event:
    _install_listener()
    waiter = asyncio.Event()
    with _waiter_guard:
        _waiters.setdefault(int(session_id), set()).add(waiter)
    return waiter


def discard_waiter(session_id: int, waiter: asyncio.Event) -> None:
    with _waiter_guard:
        waiting = _waiters.get(int(session_id))
        if waiting is None:
            return
        waiting.discard(waiter)
        if not waiting:
            _waiters.pop(int(session_id), None)


def _ensure_cursor(db: Session, *, user_id: int, session_id: int) -> None:
    statement = _INSERT_CURSOR_POSTGRES if _dialect(db) == "postgresql" else _INSERT_CURSOR_SQLITE
    db.execute(text(statement), {"session": int(session_id), "user_id": int(user_id)})


def _locked_seq(db: Session, *, session_id: int) -> int:
    params = {"session": int(session_id)}
    if _dialect(db) == "postgresql":
        return int(db.execute(text(_LOCK_CURSOR_POSTGRES), params).scalar_one())
    db.execute(text(_LOCK_CURSOR_SQLITE), params)
    return int(db.execute(text(_READ_CURSOR), params).scalar_one())


def publish_event(
    db: Session,
    *,
    user_id: int,
    session_id: int,
    kind: str,
    body: str,
) -> int:
    if kind not in SESSION_EVENT_KINDS:
        raise ValueError(kind)
    _begin_publication(db)
    _ensure_cursor(db, user_id=int(user_id), session_id=int(session_id))
    _install_listener()
    db.info.setdefault("resume_wake", set()).add(int(session_id))
    current = _locked_seq(db, session_id=int(session_id))
    seq = current + 1
    db.add(
        SessionEvent(
            user_id=int(user_id),
            session_id=int(session_id),
            seq=seq,
            kind=kind,
            body=body if isinstance(body, str) else "",
        )
    )
    db.execute(text(_BUMP_CURSOR), {"session": int(session_id)})
    db.flush()
    return seq


def _visible_resolution(db: Session, task_run_id: int) -> tuple[str | None, str | None]:
    from app.services.call_policy import UNKNOWN_SENTENCE, unresolved_sentence

    parked = (
        db.query(ToolCall)
        .join(TaskStep, ToolCall.task_step_id == TaskStep.id)
        .filter(
            TaskStep.task_run_id == int(task_run_id),
            ToolCall.state == "running",
            ToolCall.unresolved_at.isnot(None),
        )
        .order_by(ToolCall.id.asc())
        .first()
    )
    if parked is not None:
        return parked.tool_call_id, unresolved_sentence(parked.tool_call_id)
    unknown = (
        db.query(ToolCall)
        .join(TaskStep, ToolCall.task_step_id == TaskStep.id)
        .filter(TaskStep.task_run_id == int(task_run_id), ToolCall.state == "unknown")
        .order_by(ToolCall.id.desc())
        .first()
    )
    if unknown is None:
        return None, None
    return unknown.tool_call_id, unknown.result or UNKNOWN_SENTENCE


def read_snapshot(db: Session, *, user_id: int, session_id: int) -> dict:
    _begin_publication(db)
    _ensure_cursor(db, user_id=int(user_id), session_id=int(session_id))
    published_seq = _locked_seq(db, session_id=int(session_id))
    jobs = (
        db.query(TaskRun)
        .filter(
            TaskRun.user_id == int(user_id),
            TaskRun.session_id == int(session_id),
            TaskRun.kind == "job",
        )
        .order_by(TaskRun.generation.asc())
        .all()
    )
    claims = (
        db.query(ScheduleConfirmClaim)
        .filter(
            ScheduleConfirmClaim.user_id == int(user_id),
            ScheduleConfirmClaim.session_id == int(session_id),
            ScheduleConfirmClaim.status == "open",
        )
        .order_by(ScheduleConfirmClaim.created_at.asc())
        .all()
    )
    from app.services.schedule_confirm import _load_ids

    linked_claims = (
        db.query(ScheduleConfirmClaim)
        .filter(
            ScheduleConfirmClaim.user_id == int(user_id),
            ScheduleConfirmClaim.session_id == int(session_id),
        )
        .order_by(ScheduleConfirmClaim.created_at.asc())
        .all()
    )
    tokens_by_job: dict[int, list[str]] = {}
    for claim in linked_claims:
        for task_id in _load_ids(claim.generation_ids):
            bucket = tokens_by_job.setdefault(int(task_id), [])
            if claim.token not in bucket:
                bucket.append(claim.token)
    job_rows = []
    for row in jobs:
        call_id, sentence = _visible_resolution(db, int(row.id))
        job_rows.append(
            {
                "id": int(row.id),
                "status": row.status,
                "goal": row.goal or "",
                "generation": int(row.generation),
                "kind": row.kind,
                "unresolved_call_id": call_id,
                "unresolved_sentence": sentence,
                "confirm_tokens": tokens_by_job.get(int(row.id), []),
            }
        )
    return {
        "cursor": published_seq,
        "jobs": job_rows,
        "claims": [
            {"token": row.token, "status": row.status, "action": row.action}
            for row in claims
        ],
    }


def events_after(db: Session, *, session_id: int, after: int) -> list[dict]:
    rows = (
        db.query(SessionEvent)
        .filter(SessionEvent.session_id == int(session_id), SessionEvent.seq > int(after))
        .order_by(SessionEvent.seq.asc())
        .all()
    )
    return [
        {
            "session_id": int(row.session_id),
            "seq": int(row.seq),
            "kind": row.kind,
            "body": row.body,
        }
        for row in rows
    ]


def reserve_idle(db: Session, *, task_run_id: int, token: str, now: datetime | None = None) -> int:
    moment, until = _window(now)
    result = db.execute(
        text(_RESERVE_IDLE),
        {"id": int(task_run_id), "token": token, "now": moment, "until": until},
    )
    return int(result.rowcount or 0)


def retire_holder(db: Session, *, task_run_id: int, token: str, now: datetime | None = None) -> int:
    moment, until = _window(now)
    from app.services.call_owner import recover_expired

    begin_immediate(db)
    job = db.query(TaskRun).filter(TaskRun.id == int(task_run_id)).with_for_update().one_or_none()
    if job is not None:
        kind = recover_expired(db, job, now=moment)
        if kind in {"park", "unknown"}:
            return 0
    result = db.execute(
        text(_RETIRE_HOLDER),
        {"id": int(task_run_id), "token": token, "now": moment, "until": until},
    )
    return int(result.rowcount or 0)


def reserve_waiting(db: Session, *, task_run_id: int, token: str, now: datetime | None = None) -> int:
    moment, until = _window(now)
    result = db.execute(
        text(_RESERVE_WAITING),
        {"id": int(task_run_id), "token": token, "now": moment, "until": until},
    )
    return int(result.rowcount or 0)


def reserve_resource(db: Session, *, task_run_id: int, token: str, now: datetime | None = None) -> int:
    moment, until = _window(now)
    result = db.execute(
        text(_RESERVE_RESOURCE),
        {"id": int(task_run_id), "token": token, "now": moment, "until": until},
    )
    return int(result.rowcount or 0)


def adopt(
    db: Session,
    *,
    task_run_id: int,
    token: str,
    epoch: int,
    intent_version: int,
    worker: str,
    now: datetime | None = None,
) -> int:
    moment, until = _window(now)
    result = db.execute(
        text(_ADOPT),
        {
            "id": int(task_run_id),
            "token": token,
            "epoch": int(epoch),
            "intent": int(intent_version),
            "worker": worker,
            "now": moment,
            "until": until,
        },
    )
    return int(result.rowcount or 0)


def dispatch_task(db: Session, task_run_id: int, *, now: datetime | None = None) -> int:
    token = uuid4().hex
    for attempt in (reserve_idle, retire_holder, reserve_waiting, reserve_resource):
        begin_immediate(db)
        matched = attempt(db, task_run_id=int(task_run_id), token=token, now=now)
        if matched != 1:
            db.rollback()
            continue
        if attempt is reserve_waiting or attempt is reserve_resource:
            row = db.get(TaskRun, int(task_run_id))
            if row is not None:
                publish_event(
                    db,
                    user_id=int(row.user_id),
                    session_id=int(row.session_id),
                    kind="status",
                    body="running",
                )
        row = db.get(TaskRun, int(task_run_id))
        if row is not None:
            from app.services.session_doorbell import claim_and_take

            claim_and_take(db, int(row.session_id), now=now)
        db.commit()
        _publish_run(db, int(task_run_id), token)
        return 1
    return 0


def _publish_run(db: Session, task_run_id: int, token: str) -> None:
    row = db.get(TaskRun, int(task_run_id))
    if row is None or row.dispatch_token != token:
        return
    if (settings.task_runner_mode or "").strip().lower() == "inprocess":
        from app.tasks.inproc_runner import submit_run_job

        submit_run_job(
            int(row.id),
            str(row.dispatch_token),
            int(row.dispatch_epoch or 0),
            int(row.intent_version or 1),
        )
        return
    from app.tasks.job import run_job

    run_job.delay(
        int(row.id),
        str(row.dispatch_token),
        int(row.dispatch_epoch or 0),
        int(row.intent_version or 1),
    )


def enqueue_job(
    db: Session,
    *,
    user_id: int,
    session_id: int,
    goal: str,
    web: str = "allow",
    message_id: int | None = None,
    dispatch: bool = True,
) -> int:
    from app.services import task_run

    turn = task_run.open_alongside(
        db,
        user_id=int(user_id),
        session_id=int(session_id),
        kind="job",
        goal=goal or "",
        web_constraint=web or "allow",
        web_constraint_message_id=message_id,
    )
    task_id = int(turn.id)
    from app.services.session_doorbell import ring

    ring(db, int(session_id))
    db.commit()
    if dispatch:
        dispatch_task(db, task_id)
    return task_id


def dispatch_inbox_consumer(db: Session, *, user_id: int, session_id: int) -> int:
    from app.services.session_inbox import max_open_job

    top = max_open_job(db, user_id=int(user_id), session_id=int(session_id))
    if top is None or str(top.status) == "waiting_person":
        return 0
    return dispatch_task(db, int(top.id))


def ring_session(db: Session, session_id: int) -> None:
    from app.services.session_doorbell import ring

    ring(db, int(session_id))


def dispatch_session_jobs(
    db: Session,
    session_id: int,
    *,
    open_ids: set[int] | None = None,
) -> int:
    from app.services.session_doorbell import abandon

    rows = (
        db.query(TaskRun)
        .filter(
            TaskRun.session_id == int(session_id),
            TaskRun.kind == "job",
            TaskRun.status.in_(("running", "waiting_person", "waiting_resource")),
        )
        .order_by(TaskRun.generation.asc())
        .all()
    )
    if not rows:
        begin_immediate(db)
        abandon(db, int(session_id))
        db.commit()
        return 0
    started = 0
    for row in rows:
        if open_ids is not None and int(row.id) not in open_ids:
            continue
        started += dispatch_task(db, int(row.id))
    return started


def ring_then_dispatch(db: Session, task_run_id: int) -> int:
    """Ring in this transaction, commit, then poke. Used after a wake already committed."""
    row = db.get(TaskRun, int(task_run_id))
    if row is None:
        return 0
    begin_immediate(db)
    ring_session(db, int(row.session_id))
    db.commit()
    return dispatch_task(db, int(task_run_id))

