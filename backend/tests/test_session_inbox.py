from __future__ import annotations

from uuid import uuid4

from app.core.db import SessionLocal, set_rls_context
from app.models.models import Session as ChatSession, SessionInbox, TaskRun, User
from app.services import session_inbox, task_run
from app.services.session_inbox import InboxRow, plan


def _pair() -> tuple[int, int]:
    db = SessionLocal()
    try:
        external_id = f"inbox-{uuid4().hex}"
        user = User(external_id=external_id, name=external_id, is_active=1, password_hash="")
        db.add(user)
        db.commit()
        db.refresh(user)
        row = ChatSession(user_id=user.id, title="inbox")
        db.add(row)
        db.commit()
        db.refresh(row)
        return int(user.id), int(row.id)
    finally:
        db.close()


def _open_job(user_id: int, session_id: int, goal: str) -> task_run.Turn:
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        job = task_run.open_alongside(
            db,
            user_id=user_id,
            session_id=session_id,
            kind="job",
            goal=goal,
        )
        db.commit()
        return job
    finally:
        db.close()


def _row(kind: str, seq: int, text: str = "") -> InboxRow:
    return InboxRow(
        id=seq,
        user_id=1,
        session_id=1,
        message_id=None,
        kind=kind,
        text=text or kind,
        status="pending",
        receipt="queued",
        enqueued_seq=seq,
        after_seq=0,
    )


def test_plan_promotes_every_steer_and_parks_followup_mid_step():
    pending = [_row("steer", 1, "a"), _row("followup", 2, "later"), _row("steer", 3, "b")]
    mid = plan(pending, "steer")
    assert mid.tag == "Promote"
    assert [item.text for item in mid.items] == ["a", "b"]
    idle = plan([_row("followup", 2, "later")], "steer")
    assert idle.tag == "Parked"
    done = plan([_row("followup", 2, "later"), _row("followup", 4, "next")], "input")
    assert done.tag == "Promote"
    assert [item.text for item in done.items] == ["later"]


def test_promote_takes_steers_then_one_followup_when_idle():
    user_id, session_id = _pair()
    job = _open_job(user_id, session_id, "goal")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        session_inbox.enqueue_steer(db, user_id=user_id, session_id=session_id, text="steer-1")
        session_inbox.enqueue_followup(db, user_id=user_id, session_id=session_id, text="follow-1")
        session_inbox.enqueue_steer(db, user_id=user_id, session_id=session_id, text="steer-2")
        db.commit()
        promoted = session_inbox.promote(
            db,
            user_id=user_id,
            session_id=session_id,
            reach="steer",
            job=db.get(TaskRun, job.id),
        )
        db.commit()
        assert [item.text for item in promoted] == ["steer-1", "steer-2"]
        parked = session_inbox.promote(
            db,
            user_id=user_id,
            session_id=session_id,
            reach="steer",
        )
        assert parked == ()
        follow = session_inbox.promote(
            db,
            user_id=user_id,
            session_id=session_id,
            reach="input",
        )
        db.commit()
        assert [item.text for item in follow] == ["follow-1"]
        session_inbox.consume(db, [item.id for item in promoted + follow])
        db.commit()
        rows = db.query(SessionInbox).filter(SessionInbox.session_id == session_id).all()
        assert {row.status for row in rows} == {"consumed"}
    finally:
        db.close()


def test_second_job_cannot_promote_the_same_steer():
    user_id, session_id = _pair()
    older = _open_job(user_id, session_id, "old")
    newer = _open_job(user_id, session_id, "new")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        row = session_inbox.enqueue_steer(db, user_id=user_id, session_id=session_id, text="only-new")
        db.commit()
        older_job = db.get(TaskRun, older.id)
        newer_job = db.get(TaskRun, newer.id)
        assert session_inbox.is_consumer(db, newer_job) is True
        assert session_inbox.is_consumer(db, older_job) is False
        skipped = session_inbox.promote(
            db,
            user_id=user_id,
            session_id=session_id,
            reach="steer",
            job=older_job,
        )
        assert skipped == ()
        first = session_inbox.promote_one(db, row.id)
        second = session_inbox.promote_one(db, row.id)
        db.commit()
        assert first == 1
        assert second == 0
    finally:
        db.close()


def test_withdraw_pending_steers_on_stop():
    user_id, session_id = _pair()
    _open_job(user_id, session_id, "goal")
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        session_inbox.enqueue_steer(db, user_id=user_id, session_id=session_id, text="keep-out")
        session_inbox.enqueue_followup(db, user_id=user_id, session_id=session_id, text="later")
        db.commit()
        changed = session_inbox.withdraw_pending_steers(db, user_id=user_id, session_id=session_id)
        db.commit()
        assert changed == 1
        rows = {
            row.kind: row
            for row in db.query(SessionInbox).filter(SessionInbox.session_id == session_id).all()
        }
        assert rows["steer"].status == "cancelled"
        assert rows["steer"].receipt == "withdrawn"
        assert rows["followup"].status == "pending"
    finally:
        db.close()
