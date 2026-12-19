from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from datetime import datetime, timezone

from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import begin_immediate, maintenance_session
from app.models.models import DesktopDevice, DesktopWorkItem

_RECREATE_ACTION = "recreate"
_SIGNATURE_WINDOW_SECONDS = 30


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _local_token() -> str:
    return (settings.omni_local_desktop_token or "").strip()


def _local_label() -> str:
    label = (settings.omni_local_device_label or "").strip()
    if label:
        return label
    instance = (settings.omni_desktop_instance_id or "").strip()
    if instance:
        return instance
    return "local"


def _writer(db: Session) -> tuple[Session, bool]:
    """Postgres rows are cross-tenant, so the local binding write uses the owner session."""
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        return maintenance_session(), True
    return db, False


def _reader() -> Session:
    return maintenance_session()


def enroll(db: Session, *, user_id: int, label: str) -> tuple[int, str, str]:
    token = secrets.token_urlsafe(32)
    row = DesktopDevice(
        user_id=user_id,
        token_hash=_digest(token),
        label=label,
        origin="manual",
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise
    return row.id, token, row.label


def list_devices(db: Session, *, user_id: int) -> list[dict]:
    rows = (
        db.query(DesktopDevice)
        .filter(DesktopDevice.user_id == user_id, DesktopDevice.revoked_at.is_(None))
        .order_by(DesktopDevice.id.asc())
        .all()
    )
    return [{"id": row.id, "label": row.label, "created_at": row.created_at} for row in rows]


def _cancel_open_work(
    db: Session,
    *,
    device_id: int | None = None,
    user_id: int | None = None,
    include_unstamped: bool = False,
) -> list[int]:
    clauses = []
    if device_id is not None:
        clauses.append(DesktopWorkItem.device_id == int(device_id))
    if include_unstamped and user_id is not None:
        clauses.append(
            and_(DesktopWorkItem.user_id == int(user_id), DesktopWorkItem.device_id.is_(None))
        )
    if not clauses:
        return []
    rows = (
        db.query(DesktopWorkItem)
        .filter(
            DesktopWorkItem.status.in_(("queued", "claimed")),
            or_(*clauses),
        )
        .all()
    )
    for item in rows:
        item.status = "cancelled"
    if not rows:
        return []
    from app.services.desktop_work import release_cancelled_items

    return release_cancelled_items(db, rows)


def _dispatch_released(db: Session, task_ids: list[int]) -> None:
    if not task_ids:
        return
    from app.models.models import TaskRun
    from app.services.resume import dispatch_task, ring_session

    for task_id in task_ids:
        row = db.get(TaskRun, int(task_id))
        if row is not None:
            begin_immediate(db)
            ring_session(db, int(row.session_id))
            db.commit()
        dispatch_task(db, int(task_id))


def revoke(db: Session, *, user_id: int, device_id: int) -> int | None:
    row = db.get(DesktopDevice, device_id)
    if row is None or row.user_id != user_id:
        return None
    wake: list[int] = []
    if row.revoked_at is None:
        row.revoked_at = _now()
        wake = _cancel_open_work(db, device_id=int(row.id))
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise
        _dispatch_released(db, wake)
    return row.id


def _find_token(db: Session, token: str) -> DesktopDevice | None:
    return (
        db.query(DesktopDevice)
        .filter(DesktopDevice.token_hash == _digest(token))
        .one_or_none()
    )


def ensure_or_rebind_local_auto_device(db: Session, user_id: int) -> str:
    """Create or retarget the single local device after a successful login.

    A missing row is inserted. An active row owned by someone else is rebound
    in the same transaction and that account's open work on this device is
    cancelled. A revoked row stays revoked.
    """
    if not settings.desktop_local_mode:
        return "skipped"
    token = _local_token()
    if not token:
        return "not_configured"
    target, close = _writer(db)
    try:
        return _ensure_on(target, int(user_id), token)
    finally:
        if close:
            target.close()


def _ensure_on(db: Session, user_id: int, token: str) -> str:
    begin_immediate(db)
    row = _find_token(db, token)
    if row is None:
        created = DesktopDevice(
            user_id=int(user_id),
            token_hash=_digest(token),
            label=_local_label(),
            origin="local_auto",
            revoked_at=None,
        )
        db.add(created)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            begin_immediate(db)
            row = _find_token(db, token)
            if row is None:
                raise
        else:
            return "created"
    if row.revoked_at is not None:
        db.rollback()
        return "revoked"
    if int(row.user_id) == int(user_id):
        db.rollback()
        return "unchanged"
    previous = int(row.user_id)
    row.user_id = int(user_id)
    wake = _cancel_open_work(
        db, device_id=int(row.id), user_id=previous, include_unstamped=True
    )
    db.commit()
    _dispatch_released(db, wake)
    return "rebound"


def recreate_local_device(db: Session, *, user_id: int) -> dict:
    token = _local_token()
    if not token:
        raise ValueError("not_configured")
    target, close = _writer(db)
    try:
        return _recreate_on(target, int(user_id), token)
    finally:
        if close:
            target.close()


def _recreate_on(db: Session, user_id: int, token: str) -> dict:
    begin_immediate(db)
    row = _find_token(db, token)
    label = _local_label()
    if row is None:
        row = DesktopDevice(
            user_id=int(user_id),
            token_hash=_digest(token),
            label=label,
            origin="local_auto",
            revoked_at=None,
        )
        db.add(row)
    else:
        row.user_id = int(user_id)
        row.revoked_at = None
        row.label = label
        row.origin = "local_auto"
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise
    db.refresh(row)
    return {"id": int(row.id), "label": row.label, "created_at": row.created_at}


def local_device_view(presented: str | None) -> dict:
    """Resolve the configured local secret to active, revoked, not_enrolled, or invalid."""
    token = _local_token()
    if not isinstance(presented, str) or not presented.strip() or not token:
        return {"state": "invalid"}
    presented_digest = _digest(presented.strip())
    if not hmac.compare_digest(presented_digest, _digest(token)):
        return {"state": "invalid"}
    db = _reader()
    try:
        row = _find_token(db, token)
        if row is None:
            return {"state": "not_enrolled", "label": _local_label()}
        if row.revoked_at is not None:
            return {"state": "revoked", "label": row.label, "device_id": int(row.id)}
        return {
            "state": "active",
            "label": row.label,
            "device_id": int(row.id),
            "user_id": int(row.user_id),
        }
    finally:
        db.close()


def local_status() -> dict:
    token = _local_token()
    if not token:
        return {"state": "not_enrolled", "label": None}
    db = _reader()
    try:
        row = _find_token(db, token)
        if row is None:
            return {"state": "not_enrolled", "label": _local_label()}
        if row.revoked_at is not None:
            return {"state": "revoked", "label": row.label}
        return {"state": "active", "label": row.label}
    finally:
        db.close()


def recreate_signature(secret: str, timestamp: str, action: str = _RECREATE_ACTION) -> str:
    message = f"{timestamp}\n{action}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def desktop_signature_ok(headers, action: str, *, now: int | None = None) -> bool:
    secret = _local_token()
    presented_action = str(headers.get("x-omni-desktop-action") or "")
    timestamp = str(headers.get("x-omni-desktop-timestamp") or "")
    presented = str(headers.get("x-omni-desktop-signature") or "").strip().lower()
    if not secret or presented_action != action or not timestamp or not presented:
        return False
    if not timestamp.isdigit():
        return False
    moment = int(time.time()) if now is None else int(now)
    if abs(moment - int(timestamp)) > _SIGNATURE_WINDOW_SECONDS:
        return False
    expected = recreate_signature(secret, timestamp, presented_action)
    return hmac.compare_digest(expected, presented)


def recreate_signature_ok(headers, *, now: int | None = None) -> bool:
    return desktop_signature_ok(headers, _RECREATE_ACTION, now=now)
