from __future__ import annotations

from uuid import uuid4

from app.core.db import SessionLocal, begin_immediate, set_rls_context
from app.models.models import Session as ChatSession, User
from app.services import session_doorbell


def _pair() -> tuple[int, int]:
    db = SessionLocal()
    try:
        external_id = f"bell-{uuid4().hex}"
        user = User(external_id=external_id, name=external_id, is_active=1, password_hash="")
        db.add(user)
        db.commit()
        db.refresh(user)
        row = ChatSession(user_id=user.id, title="bell")
        db.add(row)
        db.commit()
        db.refresh(row)
        return int(user.id), int(row.id)
    finally:
        db.close()


def _state(session_id: int) -> tuple[bool, object]:
    db = SessionLocal()
    try:
        row = db.get(ChatSession, session_id)
        assert row is not None
        return bool(row.doorbell), row.loop_suspended_at
    finally:
        db.close()


def test_four_states_and_coalesced_ring():
    user_id, session_id = _pair()
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        assert _state(session_id) == (False, None)
        begin_immediate(db)
        session_doorbell.ring(db, session_id)
        db.commit()
        ringing, suspended = _state(session_id)
        assert ringing is True
        assert suspended is None
        assert session_doorbell.peek(db, session_id) is True
        begin_immediate(db)
        session_doorbell.ring(db, session_id)
        db.commit()
        ringing, suspended = _state(session_id)
        assert ringing is True
        assert suspended is None
        begin_immediate(db)
        assert session_doorbell.claim_and_take(db, session_id) is True
        db.commit()
        ringing, suspended = _state(session_id)
        assert ringing is False
        assert suspended is not None
        begin_immediate(db)
        session_doorbell.ring(db, session_id)
        db.commit()
        ringing, suspended = _state(session_id)
        assert ringing is True
        assert suspended is not None
        begin_immediate(db)
        assert session_doorbell.take(db, session_id) is True
        db.commit()
        ringing, suspended = _state(session_id)
        assert ringing is False
        assert suspended is not None
        begin_immediate(db)
        session_doorbell.abandon(db, session_id)
        db.commit()
        assert _state(session_id) == (False, None)
    finally:
        db.close()


def test_claim_and_take_requires_a_ring():
    user_id, session_id = _pair()
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        begin_immediate(db)
        assert session_doorbell.claim_and_take(db, session_id) is False
        db.commit()
        assert _state(session_id) == (False, None)
    finally:
        db.close()


def test_list_ringing_skips_claimed_sessions():
    user_id, first = _pair()
    _user, second = _pair()
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        begin_immediate(db)
        session_doorbell.ring(db, first)
        session_doorbell.ring(db, second)
        session_doorbell.claim_and_take(db, second)
        db.commit()
        found = session_doorbell.list_ringing(db)
        db.rollback()
        assert first in found
        assert second not in found
        assert second in session_doorbell.list_suspended(db)
    finally:
        db.close()


def test_silence_clears_the_bell_and_keeps_the_claim():
    user_id, session_id = _pair()
    db = SessionLocal()
    try:
        set_rls_context(db, user_id)
        begin_immediate(db)
        session_doorbell.ring(db, session_id)
        session_doorbell.claim_and_take(db, session_id)
        session_doorbell.ring(db, session_id)
        session_doorbell.silence(db, session_id)
        db.commit()
        ringing, suspended = _state(session_id)
        assert ringing is False
        assert suspended is not None
    finally:
        db.close()
