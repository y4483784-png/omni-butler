"""Session inbox: steer and follow-up rows for one session loop.

Inbox plan/reach rules are ported from OpenCode 6d62256f
(MIT, Copyright (c) 2025 opencode), packages/core/src/session/inbox.ts
`plan`, prompt.ts default delivery `steer`, runner/index.ts `reach`, and
runner/llm.ts drain/promote. Pi agent-loop dual-queue is from b26feb74
(MIT, Copyright (c) 2026 Earendil Inc.): the inner loop consumes steering;
follow-up only after the inner loop would stop; steering does not interrupt
a running tool batch.

This repo keeps promoted rows and changes `status` instead of deleting them.
Reach is `steer` or `input`. Ordinary chat writes `steer` only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.core.db import begin_immediate
from app.models.models import SessionInbox, TaskRun, TaskStep

KIND_STEER = "steer"
KIND_FOLLOWUP = "followup"
STATUS_PENDING = "pending"
STATUS_PROMOTED = "promoted"
STATUS_CONSUMED = "consumed"
STATUS_CANCELLED = "cancelled"
STATUS_REFUSED = "refused"
RECEIPT_QUEUED = "queued"
RECEIPT_WITHDRAWN = "withdrawn"
REACH_STEER = "steer"
REACH_INPUT = "input"
_OPEN = ("running", "waiting_person", "waiting_resource")


@dataclass(frozen=True)
class InboxRow:
    id: int
    user_id: int
    session_id: int
    message_id: int | None
    kind: str
    text: str
    status: str
    receipt: str
    enqueued_seq: int
    after_seq: int
    task_run_id: int | None = None


@dataclass(frozen=True)
class Boundary:
    tag: str
    items: tuple[InboxRow, ...]


def _clock() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _row(item: SessionInbox) -> InboxRow:
    return InboxRow(
        id=int(item.id),
        user_id=int(item.user_id),
        session_id=int(item.session_id),
        message_id=None if item.message_id is None else int(item.message_id),
        kind=str(item.kind),
        text=str(item.text or ""),
        status=str(item.status),
        receipt=str(item.receipt or ""),
        enqueued_seq=int(item.enqueued_seq),
        after_seq=int(item.after_seq or 0),
        task_run_id=None if item.task_run_id is None else int(item.task_run_id),
    )


def plan(pending: list[InboxRow] | tuple[InboxRow, ...], reach: str) -> Boundary:
    """OpenCode plan without compaction or move: all steers, else one queue head."""
    ordered = sorted(pending, key=lambda item: item.enqueued_seq)
    steers = tuple(item for item in ordered if item.kind == KIND_STEER)
    if steers:
        return Boundary(tag="Promote", items=steers)
    queued = next((item for item in ordered if item.kind == KIND_FOLLOWUP), None)
    if queued is None:
        return Boundary(tag="Empty", items=())
    if reach == REACH_INPUT:
        return Boundary(tag="Promote", items=(queued,))
    return Boundary(tag="Parked", items=())


def pending_rows(db: Session, session_id: int) -> list[InboxRow]:
    rows = (
        db.query(SessionInbox)
        .filter(
            SessionInbox.session_id == int(session_id),
            SessionInbox.status == STATUS_PENDING,
        )
        .order_by(SessionInbox.enqueued_seq.asc())
        .all()
    )
    return [_row(item) for item in rows]


def delivered_rows(
    db: Session,
    session_id: int,
    *,
    task_run_id: int | None = None,
) -> list[InboxRow]:
    query = db.query(SessionInbox).filter(
        SessionInbox.session_id == int(session_id),
        SessionInbox.status.in_((STATUS_PROMOTED, STATUS_CONSUMED)),
    )
    if task_run_id is not None:
        query = query.filter(SessionInbox.task_run_id == int(task_run_id))
    rows = query.order_by(SessionInbox.enqueued_seq.asc()).all()
    return [_row(item) for item in rows if str(item.text or "")]


def max_open_job(db: Session, *, user_id: int, session_id: int) -> TaskRun | None:
    return (
        db.query(TaskRun)
        .filter(
            TaskRun.user_id == int(user_id),
            TaskRun.session_id == int(session_id),
            TaskRun.kind == "job",
            TaskRun.status.in_(_OPEN),
        )
        .order_by(TaskRun.generation.desc())
        .first()
    )


def is_consumer(db: Session, job: TaskRun) -> bool:
    top = max_open_job(db, user_id=int(job.user_id), session_id=int(job.session_id))
    return top is not None and int(top.id) == int(job.id)


def enqueue(
    db: Session,
    *,
    user_id: int,
    session_id: int,
    text: str,
    kind: str = KIND_STEER,
    message_id: int | None = None,
    receipt: str = RECEIPT_QUEUED,
) -> InboxRow:
    if kind not in {KIND_STEER, KIND_FOLLOWUP}:
        raise ValueError(kind)
    begin_immediate(db)
    current = (
        db.query(func.max(SessionInbox.enqueued_seq))
        .filter(SessionInbox.session_id == int(session_id))
        .scalar()
    )
    now = _clock()
    row = SessionInbox(
        user_id=int(user_id),
        session_id=int(session_id),
        message_id=message_id,
        kind=kind,
        text=text or "",
        status=STATUS_PENDING,
        receipt=receipt,
        enqueued_seq=int(current or 0) + 1,
        after_seq=0,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    return _row(row)


def enqueue_steer(
    db: Session,
    *,
    user_id: int,
    session_id: int,
    text: str,
    message_id: int | None = None,
) -> InboxRow:
    return enqueue(
        db,
        user_id=user_id,
        session_id=session_id,
        text=text,
        kind=KIND_STEER,
        message_id=message_id,
        receipt=RECEIPT_QUEUED,
    )


def enqueue_followup(
    db: Session,
    *,
    user_id: int,
    session_id: int,
    text: str,
    message_id: int | None = None,
) -> InboxRow:
    return enqueue(
        db,
        user_id=user_id,
        session_id=session_id,
        text=text,
        kind=KIND_FOLLOWUP,
        message_id=message_id,
        receipt=RECEIPT_QUEUED,
    )


def _latest_step_seq(db: Session, task_run_id: int) -> int:
    current = db.query(func.max(TaskStep.seq)).filter(TaskStep.task_run_id == int(task_run_id)).scalar()
    return int(current or 0)


def promote_one(
    db: Session,
    inbox_id: int,
    *,
    after_seq: int = 0,
    task_run_id: int | None = None,
) -> int:
    """Conditional promote. A second consumer gets 0 rows."""
    begin_immediate(db)
    values = {
        "status": STATUS_PROMOTED,
        "after_seq": int(after_seq),
        "updated_at": _clock(),
    }
    if task_run_id is not None:
        values["task_run_id"] = int(task_run_id)
    result = db.execute(
        update(SessionInbox)
        .where(SessionInbox.id == int(inbox_id))
        .where(SessionInbox.status == STATUS_PENDING)
        .values(**values)
    )
    return int(result.rowcount or 0)


def promote(
    db: Session,
    *,
    user_id: int,
    session_id: int,
    reach: str,
    job: TaskRun | None = None,
) -> tuple[InboxRow, ...]:
    begin_immediate(db)
    if job is not None and not is_consumer(db, job):
        return ()
    consumer = job
    if consumer is None:
        consumer = max_open_job(db, user_id=int(user_id), session_id=int(session_id))
        if consumer is None:
            return ()
    boundary = plan(pending_rows(db, session_id), reach)
    if boundary.tag != "Promote":
        return ()
    after_seq = _latest_step_seq(db, int(consumer.id))
    promoted: list[InboxRow] = []
    for item in boundary.items:
        if promote_one(db, item.id, after_seq=after_seq, task_run_id=int(consumer.id)) != 1:
            continue
        promoted.append(
            InboxRow(
                id=item.id,
                user_id=item.user_id,
                session_id=item.session_id,
                message_id=item.message_id,
                kind=item.kind,
                text=item.text,
                status=STATUS_PROMOTED,
                receipt=item.receipt,
                enqueued_seq=item.enqueued_seq,
                after_seq=after_seq,
                task_run_id=int(consumer.id),
            )
        )
    return tuple(promoted)


def consume(db: Session, inbox_ids: list[int] | tuple[int, ...]) -> int:
    if not inbox_ids:
        return 0
    begin_immediate(db)
    result = db.execute(
        update(SessionInbox)
        .where(SessionInbox.id.in_([int(item) for item in inbox_ids]))
        .where(SessionInbox.status == STATUS_PROMOTED)
        .values(status=STATUS_CONSUMED, updated_at=_clock())
    )
    return int(result.rowcount or 0)


def consume_promoted(db: Session, session_id: int, *, task_run_id: int) -> int:
    begin_immediate(db)
    result = db.execute(
        update(SessionInbox)
        .where(SessionInbox.session_id == int(session_id))
        .where(SessionInbox.task_run_id == int(task_run_id))
        .where(SessionInbox.status == STATUS_PROMOTED)
        .values(status=STATUS_CONSUMED, updated_at=_clock())
    )
    return int(result.rowcount or 0)


def withdraw_pending_steers(db: Session, *, user_id: int, session_id: int) -> int:
    begin_immediate(db)
    result = db.execute(
        update(SessionInbox)
        .where(SessionInbox.user_id == int(user_id))
        .where(SessionInbox.session_id == int(session_id))
        .where(SessionInbox.kind == KIND_STEER)
        .where(SessionInbox.status.in_((STATUS_PENDING, STATUS_PROMOTED)))
        .values(
            status=STATUS_CANCELLED,
            receipt=RECEIPT_WITHDRAWN,
            updated_at=_clock(),
        )
    )
    return int(result.rowcount or 0)


def has_pending(db: Session, session_id: int, *, kind: str | None = None) -> bool:
    query = db.query(SessionInbox.id).filter(
        SessionInbox.session_id == int(session_id),
        SessionInbox.status == STATUS_PENDING,
    )
    if kind is not None:
        query = query.filter(SessionInbox.kind == kind)
    return query.first() is not None


def has_open_delivery(db: Session, session_id: int, *, kind: str | None = None) -> bool:
    query = db.query(SessionInbox.id).filter(
        SessionInbox.session_id == int(session_id),
        SessionInbox.status.in_((STATUS_PENDING, STATUS_PROMOTED)),
    )
    if kind is not None:
        query = query.filter(SessionInbox.kind == kind)
    return query.first() is not None
