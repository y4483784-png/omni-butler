"""Durable session doorbell: whether a session owes a drain.

The four-state doorbell is ported from OpenCode 6d62256f
(MIT, Copyright (c) 2025 opencode), packages/core/src/session/doorbell.ts.
Pi agent-loop dual-queue rules are from b26feb74
(MIT, Copyright (c) 2026 Earendil Inc.).

```text
  loop_suspended_at  doorbell
  NULL               false      idle
  NULL               true       ringing: owes a drain nobody has claimed yet
  set                false      draining
  set                true       draining, with a coalesced wake for one more drain
```

These are flat statements: callers that read and write (`take`, `claim_and_take`)
run them inside a transaction they own. This repo has no OpenCode revert, so
`peek` does not mute a reverted session. `claim_and_take` only changes
`doorbell` and `loop_suspended_at`. Task-run leases stay in `dispatch_task`.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.db import begin_immediate

_RING = """
UPDATE sessions
SET doorbell = :yes
WHERE id = :id
"""

_PEEK = """
SELECT id FROM sessions
WHERE id = :id
  AND doorbell = :yes
"""

_TAKE = """
UPDATE sessions
SET doorbell = :no
WHERE id = :id
  AND doorbell = :yes
"""

_CLAIM_AND_TAKE = """
UPDATE sessions
SET loop_suspended_at = COALESCE(loop_suspended_at, :now),
    doorbell = :no
WHERE id = :id
  AND doorbell = :yes
"""

_SILENCE = """
UPDATE sessions
SET doorbell = :no
WHERE id = :id
"""

_ABANDON = """
UPDATE sessions
SET loop_suspended_at = NULL,
    doorbell = :no
WHERE id = :id
"""

_RELEASE = """
UPDATE sessions
SET loop_suspended_at = NULL
WHERE id = :id
  AND doorbell = :no
"""

_LIST_RINGING = """
SELECT id FROM sessions
WHERE doorbell = :yes
  AND loop_suspended_at IS NULL
ORDER BY id ASC
"""

_LIST_SUSPENDED = """
SELECT id FROM sessions
WHERE loop_suspended_at IS NOT NULL
ORDER BY id ASC
"""


def _now(now: datetime | None) -> datetime:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc).replace(tzinfo=None)
    return moment.replace(microsecond=0)


def _flag(db: Session, value: bool):
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "sqlite":
        return 1 if value else 0
    return bool(value)


def ring(db: Session, session_id: int) -> None:
    begin_immediate(db)
    db.execute(text(_RING), {"id": int(session_id), "yes": _flag(db, True)})


def peek(db: Session, session_id: int) -> bool:
    begin_immediate(db)
    row = db.execute(
        text(_PEEK),
        {"id": int(session_id), "yes": _flag(db, True)},
    ).first()
    return row is not None


def take(db: Session, session_id: int) -> bool:
    begin_immediate(db)
    result = db.execute(
        text(_TAKE),
        {"id": int(session_id), "yes": _flag(db, True), "no": _flag(db, False)},
    )
    return int(result.rowcount or 0) == 1


def claim_and_take(db: Session, session_id: int, now: datetime | None = None) -> bool:
    begin_immediate(db)
    result = db.execute(
        text(_CLAIM_AND_TAKE),
        {
            "id": int(session_id),
            "now": _now(now),
            "yes": _flag(db, True),
            "no": _flag(db, False),
        },
    )
    return int(result.rowcount or 0) == 1


def silence(db: Session, session_id: int) -> None:
    begin_immediate(db)
    db.execute(text(_SILENCE), {"id": int(session_id), "no": _flag(db, False)})


def abandon(db: Session, session_id: int) -> None:
    begin_immediate(db)
    db.execute(text(_ABANDON), {"id": int(session_id), "no": _flag(db, False)})


def release_if_quiet(db: Session, session_id: int) -> bool:
    """Drop the drain claim when the doorbell is quiet."""
    begin_immediate(db)
    result = db.execute(
        text(_RELEASE),
        {"id": int(session_id), "no": _flag(db, False)},
    )
    return int(result.rowcount or 0) == 1


def list_ringing(db: Session) -> tuple[int, ...]:
    begin_immediate(db)
    rows = db.execute(text(_LIST_RINGING), {"yes": _flag(db, True)}).fetchall()
    return tuple(int(row[0]) for row in rows)


def list_suspended(db: Session) -> tuple[int, ...]:
    begin_immediate(db)
    rows = db.execute(text(_LIST_SUSPENDED)).fetchall()
    return tuple(int(row[0]) for row in rows)
