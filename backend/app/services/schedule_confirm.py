from __future__ import annotations

import hashlib
import json
import re
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import and_, exists, or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import SessionLocal, begin_immediate, set_rls_context
from app.models.models import TASK_RUN_STATUSES, Message, ScheduleConfirmClaim, Session as ChatSession, TaskRun
from app.services import task_run
from app.services.calendar import draft_expires_at
from app.services.calendar_provider import invitee_wire, parse_invitees
from app.services.errand_order import ErrandOrder
from app.services.task_run import UnfinishedWriteKey

_CLAIM_MODES = frozenset({"create", "update", "cancel", "choose"})
_OFFSET = re.compile(r"(?:Z|[+-]\d{2}:?\d{2})$", re.IGNORECASE)
_LIVE = frozenset(status for status in TASK_RUN_STATUSES if status not in {"completed", "stopped"})
_ACTIONS = {
    "create": "calendar.create",
    "calendar.create": "calendar.create",
    "update": "calendar.update",
    "calendar.update": "calendar.update",
    "cancel": "calendar.delete",
    "delete": "calendar.delete",
    "calendar.delete": "calendar.delete",
    "rsvp": "calendar.rsvp",
    "calendar.rsvp": "calendar.rsvp",
    "choose": "calendar.choose",
    "calendar.choose": "calendar.choose",
}

CONFIRM_DETAIL = {
    "missing": "缺少确认，未写入。",
    "mismatch": "参数已变，旧确认不能写入。",
    "closed": "这张确认已经失效，未写入。",
    "unknown": "结果未知，未再次写入。请先核对日历。",
    "no-generation": "没有进行中的任务，未签发确认。",
    "source": "这张卡片不能发起这次确认。",
}


class ScheduleConfirmClosed(Exception):
    def __init__(self, reason: str = "closed") -> None:
        self.reason = reason
        super().__init__(reason)


def schedule_card_needs_claim(card: dict) -> bool:
    phase = str(card.get("phase") or "")
    mode = str(card.get("mode") or "")
    return phase in {"", "draft"} and mode in _CLAIM_MODES


def followup_needs_claim(card: dict) -> bool:
    if str(card.get("mode") or "") != "followup":
        return False
    actions = card.get("actions") or []
    return any(isinstance(item, dict) and item.get("start_at") for item in actions)


def _action_map() -> dict[str, str]:
    from app.agents.tools.registry import registered_confirm_names

    mapped = dict(_ACTIONS)
    for name in registered_confirm_names():
        mapped[name] = name
    return mapped


def canonical_action(value: object) -> str:
    action = _action_map().get(str(value or "").strip())
    if action is None:
        raise ScheduleConfirmClosed("closed")
    return action


def parse_card_expiry(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    stamp = value.strip()
    if not stamp:
        return None
    if _OFFSET.search(stamp) is None:
        stamp = f"{stamp}Z"
    try:
        parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0)


def _canonical_arguments(body: dict) -> dict:
    source = body.get("arguments") if isinstance(body.get("arguments"), dict) else body
    if not isinstance(source, dict):
        return {}
    return {
        key: value
        for key, value in source.items()
        if key not in {"device_id", "local_target", "local_args"}
    }


def package_summary(arguments: dict) -> str:
    bits: list[str] = []
    path = arguments.get("path") or arguments.get("workdir") or ""
    if isinstance(path, str) and path.strip():
        bits.append(path.strip())
    command = arguments.get("command")
    if isinstance(command, str) and command.strip():
        bits.append(command.strip()[:200])
    action = arguments.get("action")
    if isinstance(action, str) and action.strip():
        bits.append(action.strip())
    session_id = arguments.get("session_id")
    if isinstance(session_id, str) and session_id.strip():
        bits.append(session_id.strip())
    content = arguments.get("content")
    if isinstance(content, str):
        bits.append(f"{len(content.encode('utf-8'))} bytes")
    return " ".join(bits)[:200]


def write_parts(action: str, raw: dict | None) -> dict:
    from app.agents.tools.registry import is_package_tool, legacy_desktop

    body = raw or {}
    if is_package_tool(action) and not legacy_desktop(action):
        return {"arguments": _canonical_arguments(body)}
    if is_package_tool(action):
        return {
            "device_id": _device_id(body.get("device_id")),
            "local_target": _text(body.get("local_target")),
            "local_args": _local_args(body.get("local_args")),
        }
    if action == "errand.place":
        return ErrandOrder.parse(body).claim_parts()
    if action == "mail.send":
        return {
            "mail_to": _mail_recipients(body.get("mail_to")),
            "subject": _text(body.get("subject")),
            "body": _text(body.get("body")),
        }
    title = _text(body.get("title"))
    start_at = _time(body.get("start_at"))
    end_at = _time(body.get("end_at"))
    participants = _people(body.get("participants"))
    location = _text(body.get("location"))
    description = _text(body.get("description"))
    meet = bool(body.get("meet"))
    event_id = _event_id(body.get("event_id"))
    external_id = _text(body.get("external_id"))
    response = _text(body.get("response"))
    if action == "calendar.rsvp":
        return {"external_id": external_id, "response": response}
    if action == "calendar.delete" and not external_id:
        return {"event_id": event_id}
    if action == "calendar.delete":
        return {
            "title": title,
            "start_at": start_at,
            "end_at": end_at,
            "participants": participants,
            "external_id": external_id,
        }
    if action == "calendar.create":
        return {
            "title": title,
            "start_at": start_at,
            "end_at": end_at,
            "participants": participants,
            "location": location,
            "description": description,
            "meet": meet,
        }
    parts = {
        "title": title,
        "start_at": start_at,
        "end_at": end_at,
        "participants": participants,
        "location": location,
        "description": description,
        "meet": meet,
    }
    if external_id:
        parts["external_id"] = external_id
    if event_id:
        parts["event_id"] = event_id
    return parts


def write_fingerprint(parts: dict) -> str:
    encoded = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _payload(parts: dict) -> str:
    return json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def write_scope(user_id: int, parts: dict, action: str | None = None) -> str:
    from app.agents.tools.registry import is_package_tool

    if action is not None and is_package_tool(action):
        return f"desktop:user:{user_id}"
    if "local_target" in parts:
        return f"desktop:user:{user_id}"
    merchant_key = str(parts.get("merchant_key") or "").strip()
    if merchant_key:
        return f"errand:user:{user_id}:merchant:{merchant_key}"
    if "mail_to" in parts:
        return f"mail:user:{user_id}"
    external_id = parts.get("external_id") or ""
    event_id = parts.get("event_id") or ""
    if external_id:
        return f"calendar:user:{user_id}:external:{external_id}"
    if event_id:
        return f"calendar:user:{user_id}:event:{event_id}"
    return f"calendar:user:{user_id}"


def followup_create_raw(action: dict) -> dict:
    evidence = action.get("evidence")
    evidence_text = "" if evidence is None else str(evidence)
    return {
        "title": f"跟进：{action.get('text') or ''}",
        "start_at": action.get("start_at") or "",
        "end_at": action.get("end_at") or "",
        "participants": [],
        "location": "",
        "description": f"follow_action: {action.get('id') or ''}\n{evidence_text}",
        "meet": False,
    }


def lock_open_claims(
    db: Session,
    user_id: int,
    fingerprints: list[tuple[str, str]] | None = None,
) -> None:
    """Lock the claims this transaction will touch, in token order, before any job lock.

    ``None`` locks every open or unknown claim for the user. A list locks the
    matching action and fingerprint rows. Callers that already hold one of
    these rows re-lock it. Callers must not hold a job row yet.
    """
    query = db.query(ScheduleConfirmClaim).filter(
        ScheduleConfirmClaim.user_id == int(user_id),
        ScheduleConfirmClaim.status.in_(("open", "unknown")),
    )
    if fingerprints is not None:
        if not fingerprints:
            return
        query = query.filter(
            or_(
                *[
                    and_(
                        ScheduleConfirmClaim.action == action,
                        ScheduleConfirmClaim.fingerprint == fingerprint,
                    )
                    for action, fingerprint in fingerprints
                ]
            )
        )
    begin_immediate(db)
    query.order_by(ScheduleConfirmClaim.token.asc()).with_for_update().all()


def _lease_deadline() -> datetime:
    from app.core.config import settings

    return _now() + timedelta(seconds=float(settings.llm_timeout))


def renew_live_confirm(token: str) -> bool:
    """Extend the in-process provider lease and commit it. A dead process stops renewing."""
    from app.core.db import MaintenanceSessionLocal

    key = str(token or "").strip()
    if not key:
        return False
    db = MaintenanceSessionLocal()
    try:
        begin_immediate(db)
        claim = (
            db.query(ScheduleConfirmClaim)
            .filter(ScheduleConfirmClaim.token == key)
            .with_for_update()
            .one_or_none()
        )
        if claim is None or claim.status != "unknown" or not (claim.remote_request_id or "").strip():
            db.rollback()
            return False
        claim.confirm_until = _lease_deadline()
        db.commit()
        return True
    finally:
        db.close()


@contextmanager
def live_provider_call(token: str):
    """Renew a confirm lease while this process is inside the provider call.

    The lease is a separate short transaction. The provider call is not inside it.
    """
    if not renew_live_confirm(token):
        yield
        return
    from app.core.config import settings

    stop = threading.Event()

    def pulse() -> None:
        interval = max(0.05, float(settings.llm_timeout) / 2)
        while not stop.wait(interval):
            try:
                renew_live_confirm(token)
            except Exception:
                continue

    thread = threading.Thread(target=pulse, name="confirm-lease", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=2)


def issue_schedule_claim(
    db: Session,
    *,
    user_id: int,
    session_id: int,
    action: str,
    raw: dict,
    task_run_ids: list[int],
    expires_at: datetime | None,
) -> tuple[str, datetime | None]:
    begin_immediate(db)
    action = canonical_action(action)
    parts = write_parts(action, raw)
    fingerprint = write_fingerprint(parts)
    scope = write_scope(user_id, parts, action)
    lock_open_claims(db, user_id, [(action, fingerprint)])
    ids = _owned_live_ids(db, user_id, task_run_ids)
    if not ids:
        raise ScheduleConfirmClosed("no-generation")
    key = UnfinishedWriteKey(user_id=user_id, action=action, fingerprint=fingerprint)
    for _ in range(2):
        try:
            token, expiry = _bind_open_claim(
                db,
                key=key,
                scope=scope,
                session_id=session_id,
                task_run_ids=ids,
                expires_at=expires_at,
                payload_json=_payload(parts),
            )
            bound = db.get(ScheduleConfirmClaim, token)
            _emit_claim_token(
                db,
                user_id=int(user_id),
                session_id=int(bound.session_id if bound is not None else session_id),
                token=token,
            )
            db.commit()
            return token, expiry
        except IntegrityError:
            db.rollback()
    raise ScheduleConfirmClosed("closed")


def bind_claim(
    db: Session,
    *,
    user_id: int,
    session_id: int,
    action: str,
    raw: dict,
    task_run_ids: list[int],
    expires_at: datetime | None,
) -> tuple[str, datetime | None]:
    begin_immediate(db)
    action_name = canonical_action(action)
    parts = write_parts(action_name, raw)
    fingerprint = write_fingerprint(parts)
    scope = write_scope(user_id, parts, action_name)
    lock_open_claims(db, user_id, [(action_name, fingerprint)])
    ids = _owned_live_ids(db, user_id, task_run_ids)
    if not ids:
        raise ScheduleConfirmClosed("no-generation")
    key = UnfinishedWriteKey(user_id=user_id, action=action_name, fingerprint=fingerprint)
    return _bind_open_claim(
        db,
        key=key,
        scope=scope,
        session_id=session_id,
        task_run_ids=ids,
        expires_at=expires_at,
        payload_json=_payload(parts),
    )


def continue_from_card(
    db: Session,
    *,
    user_id: int,
    session_id: int,
    message_id: int,
    action: str,
    raw: dict,
) -> tuple[str, datetime | None]:
    begin_immediate(db)
    action_name = canonical_action(action)
    message = _source_message(db, user_id, session_id, message_id)
    if message is None:
        raise ScheduleConfirmClosed("source")
    card = _stored_card(message)
    if card is None:
        raise ScheduleConfirmClosed("source")
    if str(card.get("mode") or "") not in {"list", "suggest"}:
        return _reissue_linked(db, user_id, session_id, card, action, raw)
    if not _completed_read(db, user_id, card):
        raise ScheduleConfirmClosed("source")
    offered = _selection_offered(card, action_name, raw)
    edited = (
        action_name == "calendar.create"
        and _waiting_card_action(db, user_id, session_id, message.id) is not None
    )
    if not offered and not edited:
        raise ScheduleConfirmClosed("source")
    parts = write_parts(action_name, raw)
    key = UnfinishedWriteKey(
        user_id=user_id,
        action=action_name,
        fingerprint=write_fingerprint(parts),
    )
    scope = write_scope(user_id, parts, action_name)
    expires_at = parse_card_expiry(draft_expires_at())
    for _ in range(2):
        try:
            lock_open_claims(db, user_id, [(action_name, key.fingerprint)])
            turn = task_run.insert_card_action(
                db,
                user_id=user_id,
                session_id=session_id,
                message_id=message.id,
            )
            token, expiry = _bind_open_claim(
                db,
                key=key,
                scope=scope,
                session_id=session_id,
                task_run_ids=[turn.id],
                expires_at=expires_at,
                payload_json=_payload(parts),
            )
            bound = db.get(ScheduleConfirmClaim, token)
            _emit_claim_token(
                db,
                user_id=user_id,
                session_id=int(bound.session_id if bound is not None else session_id),
                token=token,
            )
            db.commit()
            return token, expiry
        except IntegrityError:
            db.rollback()
    raise ScheduleConfirmClosed("closed")


def publish_schedule_claim(
    user_id: int,
    session_id: int,
    card: dict,
    *,
    task_run_id: int | None = None,
) -> dict:
    if not isinstance(card, dict) or not schedule_card_needs_claim(card):
        return card
    if task_run_id is None:
        raise ScheduleConfirmClosed("no-generation")
    expires = parse_card_expiry(card.get("expires_at")) or parse_card_expiry(draft_expires_at())
    isolated = SessionLocal()
    try:
        set_rls_context(isolated, user_id)
        token, _expiry = issue_schedule_claim(
            isolated,
            user_id=user_id,
            session_id=session_id,
            action=_card_action(card),
            raw=_card_raw(card),
            task_run_ids=[task_run_id],
            expires_at=expires,
        )
    finally:
        isolated.close()
    return {**card, "confirm_token": token}


def publish_followup_claims(
    user_id: int,
    session_id: int,
    card: dict,
    *,
    task_run_id: int,
) -> dict:
    actions = []
    expires = parse_card_expiry(card.get("expires_at")) or parse_card_expiry(draft_expires_at())
    isolated = SessionLocal()
    try:
        set_rls_context(isolated, user_id)
        for item in card.get("actions") or []:
            if not isinstance(item, dict) or not item.get("start_at"):
                actions.append(item)
                continue
            token, _expiry = issue_schedule_claim(
                isolated,
                user_id=user_id,
                session_id=session_id,
                action="calendar.create",
                raw=followup_create_raw(item),
                task_run_ids=[task_run_id],
                expires_at=expires,
            )
            actions.append({**item, "confirm_token": token, "phase": "draft"})
    finally:
        isolated.close()
    return {**card, "actions": actions}


def consume_schedule_claim(
    db: Session,
    user_id: int,
    token: str | None,
    *,
    action: str,
    raw: dict,
) -> None:
    if token is None or str(token).strip() == "":
        raise ScheduleConfirmClosed("missing")
    begin_immediate(db)
    action = canonical_action(action)
    parts = write_parts(action, raw)
    fingerprint = write_fingerprint(parts)
    scope = write_scope(user_id, parts, action)
    key = str(token).strip()
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    claim = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == key)
        .with_for_update()
        .one_or_none()
    )
    if claim is None or claim.user_id != user_id:
        db.rollback()
        raise ScheduleConfirmClosed("closed")
    if claim.status == "unknown":
        db.rollback()
        raise ScheduleConfirmClosed("unknown")
    if claim.status != "open" or _expired(claim.expires_at, now):
        db.rollback()
        raise ScheduleConfirmClosed("closed")
    if claim.action != action or claim.fingerprint != fingerprint or claim.scope != scope:
        db.rollback()
        raise ScheduleConfirmClosed("mismatch")
    associated = _load_ids(claim.generation_ids)
    rows = _locked_runs(db, user_id, associated)
    live_ids = [row.id for row in rows if row.status in _LIVE]
    if not live_ids:
        claim.status = "cancelled"
        _stamp_claim_phase(db, claim.session_id, claim.token, "cancelled")
        _emit_claim(db, claim)
        db.commit()
        raise ScheduleConfirmClosed("closed")
    result = db.execute(
        update(ScheduleConfirmClaim)
        .where(ScheduleConfirmClaim.token == key)
        .where(ScheduleConfirmClaim.user_id == user_id)
        .where(ScheduleConfirmClaim.status == "open")
        .where(ScheduleConfirmClaim.action == action)
        .where(ScheduleConfirmClaim.fingerprint == fingerprint)
        .where(ScheduleConfirmClaim.scope == scope)
        .where(or_(ScheduleConfirmClaim.expires_at.is_(None), ScheduleConfirmClaim.expires_at > now))
        .where(
            exists().where(
                TaskRun.user_id == user_id,
                TaskRun.id.in_(live_ids),
                TaskRun.status.in_(tuple(_LIVE)),
            )
        )
        .where(
            ~exists().where(
                and_(
                    TaskRun.user_id == user_id,
                    TaskRun.id.in_(live_ids),
                    TaskRun.kind == "job",
                    TaskRun.intent_version > int(claim.intent_version or 1),
                )
            )
        )
        .values(status="unknown")
    )
    if result.rowcount != 1:
        db.rollback()
        raise ScheduleConfirmClosed("closed")
    claim.status = "unknown"
    db.info["confirm_token"] = key


def arm_remote_claim(
    db: Session,
    token: str,
    request_id: str,
    *,
    exec_token: str | None = None,
    exec_epoch: int | None = None,
    intent_version: int | None = None,
    device_id: int | None = None,
) -> bool:
    """Remember the external key and commit it before the request is sent.

    A later rollback cannot reopen this claim. An empty key means the remote
    call has not been armed, so a failed refresh can still roll the claim back.
    """
    key = str(token or "").strip()
    marker = str(request_id or "").strip()
    if not key or not marker:
        return False
    begin_immediate(db)
    claim = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == key)
        .with_for_update()
        .one_or_none()
    )
    if claim is None or claim.status not in {"unknown", "open"}:
        return False
    if (claim.remote_request_id or "").strip():
        return False
    ids = _load_ids(claim.generation_ids)
    job_linked = bool(ids) and (
        db.query(TaskRun.id)
        .filter(TaskRun.user_id == claim.user_id, TaskRun.id.in_(ids), TaskRun.kind == "job")
        .first()
        is not None
    )
    if job_linked:
        if exec_token is None and exec_epoch is None:
            holder_match = and_(
                TaskRun.status == "waiting_person",
                TaskRun.exec_token.is_(None),
                TaskRun.intent_version == int(claim.intent_version or 1),
            )
        else:
            holder_match = and_(
                TaskRun.intent_version == intent_version,
                TaskRun.exec_token == exec_token,
                TaskRun.exec_epoch == exec_epoch,
            )
        result = db.execute(
            update(ScheduleConfirmClaim)
            .where(ScheduleConfirmClaim.token == key)
            .where(ScheduleConfirmClaim.remote_request_id == "")
            .where(ScheduleConfirmClaim.status.in_(("open", "unknown")))
            .where(
                exists().where(
                    and_(
                        TaskRun.user_id == claim.user_id,
                        TaskRun.id.in_(ids),
                        TaskRun.kind == "job",
                        holder_match,
                    )
                )
            )
            .values(
                status="unknown",
                remote_request_id=marker,
                armed_at=_now(),
                confirm_until=None,
                **({} if device_id is None else {"device_id": int(device_id)}),
            )
        )
        if int(result.rowcount or 0) != 1:
            db.rollback()
            return False
        db.expire(claim)
        _stamp_claim_phase(db, claim.session_id, claim.token, "unknown")
        _emit_claim(db, claim)
        db.commit()
        return True
    claim.status = "unknown"
    claim.remote_request_id = marker
    claim.armed_at = _now()
    claim.confirm_until = None
    if device_id is not None:
        claim.device_id = int(device_id)
    _stamp_claim_phase(db, claim.session_id, claim.token, "unknown")
    _emit_claim(db, claim)
    db.commit()
    return True


def reopen_unsent_claim(db: Session, token: str) -> None:
    """Return a claim to open when the remote call was never armed."""
    claim = _claim_for_update(db, token)
    if claim is None or claim.status != "unknown":
        return
    if (claim.remote_request_id or "").strip():
        return
    claim.status = "open"
    _stamp_claim_phase(db, claim.session_id, claim.token, "draft")
    _emit_claim(db, claim)
    db.commit()


def reopen_known_rejection(db: Session, token: str) -> None:
    """A definite rejection did not create the event. The same claim may try again."""
    claim = _claim_for_update(db, token)
    if claim is None or claim.status != "unknown":
        return
    claim.status = "open"
    claim.remote_request_id = ""
    claim.armed_at = None
    claim.confirm_until = None
    _stamp_claim_phase(db, claim.session_id, claim.token, "draft")
    _emit_claim(db, claim)
    db.commit()


def finish_confirm(db: Session, token: str | None, *, commit: bool = True) -> None:
    """Mark a successful write. Repeating this leaves the claim written."""
    begin_immediate(db)
    claim = _claim_for_update(db, token)
    if claim is None or claim.status not in {"unknown", "written"}:
        return
    claim.status = "written"
    _stamp_claim_phase(db, claim.session_id, claim.token, "confirmed")
    _emit_claim(db, claim)
    if commit:
        db.commit()


def _claim_for_update(db: Session, token: str | None) -> ScheduleConfirmClaim | None:
    key = str(token or "").strip()
    if not key:
        return None
    begin_immediate(db)
    return (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == key)
        .with_for_update()
        .one_or_none()
    )


def release_schedule_claim(db: Session, user_id: int, token: str) -> None:
    key = str(token).strip()
    begin_immediate(db)
    claim = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == key)
        .with_for_update()
        .one_or_none()
    )
    if claim is None or claim.user_id != user_id:
        db.rollback()
        raise KeyError(key)
    if claim.status == "cancelled":
        db.rollback()
        return
    if claim.status != "open":
        db.rollback()
        raise ScheduleConfirmClosed()
    claim.status = "cancelled"
    _stamp_claim_phase(db, claim.session_id, claim.token, "cancelled")
    _emit_claim(db, claim)
    from app.services.loop_round import CANCELLED_TEXT, LoopEvent, settle_awaiting_confirm, wake_confirmed_job

    settle_awaiting_confirm(
        db,
        user_id=user_id,
        token=key,
        event=LoopEvent.CANCEL_CALL,
        result=CANCELLED_TEXT,
    )
    db.commit()
    wake_confirmed_job(db, user_id=user_id, token=key)


def task_ids_for_tokens(db: Session, tokens: list[str]) -> set[int]:
    if not tokens:
        return set()
    rows = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token.in_(tokens))
        .all()
    )
    found: set[int] = set()
    for claim in rows:
        found.update(_load_ids(claim.generation_ids))
    return found


def cancel_open_schedule_claims(
    db: Session,
    session_id: int,
    *,
    keep_task_run_ids: set[int] | None = None,
) -> int:
    begin_immediate(db)
    keep = set(keep_task_run_ids or ())
    rows = (
        db.query(ScheduleConfirmClaim)
        .filter(
            ScheduleConfirmClaim.session_id == session_id,
            ScheduleConfirmClaim.status == "open",
        )
        .all()
    )
    changed = 0
    for claim in rows:
        if keep and set(_load_ids(claim.generation_ids)).intersection(keep):
            continue
        claim.status = "cancelled"
        _emit_claim(db, claim)
        changed += 1
    return changed


def phase_for_stored_card(db: Session, card: dict | None) -> dict | None:
    if not isinstance(card, dict):
        return card
    token = card.get("confirm_token")
    if not token:
        return card
    begin_immediate(db)
    claim = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == str(token))
        .with_for_update()
        .one_or_none()
    )
    if claim is None:
        return card
    if claim.status == "unknown" and card.get("phase") != "unknown":
        return {**card, "phase": "unknown"}
    if claim.status == "written" and card.get("phase") != "confirmed":
        from app.services.message_format import shown_create_card

        probed = shown_create_card(db, {**card, "phase": "confirmed"})
        if probed.get("phase") == "confirmed":
            return probed
    if claim.status == "cancelled" and card.get("phase") == "draft":
        return {**card, "phase": "cancelled"}
    return card


def live_task_ids_for_session(db: Session, user_id: int, session_id: int) -> list[int]:
    rows = (
        db.query(TaskRun.id)
        .filter(
            TaskRun.user_id == user_id,
            TaskRun.session_id == session_id,
            TaskRun.status.in_(tuple(_LIVE)),
        )
        .all()
    )
    return [row[0] for row in rows]


def _reissue_linked(
    db: Session,
    user_id: int,
    session_id: int,
    card: dict,
    action: str,
    raw: dict,
) -> tuple[str, datetime | None]:
    begin_immediate(db)
    token = str(card.get("confirm_token") or "").strip()
    if not token:
        raise ScheduleConfirmClosed("source")
    claim = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == token)
        .one_or_none()
    )
    if claim is None or claim.user_id != user_id or claim.session_id != session_id or claim.status != "open":
        raise ScheduleConfirmClosed("source")
    lock_open_claims(db, user_id, [(claim.action, claim.fingerprint)])
    db.refresh(claim)
    if claim.user_id != user_id or claim.session_id != session_id or claim.status != "open":
        raise ScheduleConfirmClosed("source")
    ids = _owned_live_ids(db, user_id, _load_ids(claim.generation_ids))
    if not ids:
        raise ScheduleConfirmClosed("source")
    return issue_schedule_claim(
        db,
        user_id=user_id,
        session_id=session_id,
        action=action,
        raw=raw,
        task_run_ids=ids,
        expires_at=parse_card_expiry(draft_expires_at()),
    )


def _source_message(db: Session, user_id: int, session_id: int, message_id: int) -> Message | None:
    return (
        db.query(Message)
        .join(ChatSession, ChatSession.id == Message.session_id)
        .filter(
            Message.id == int(message_id),
            Message.session_id == session_id,
            Message.role == "assistant",
            ChatSession.user_id == user_id,
        )
        .one_or_none()
    )


def _stored_card(message: Message) -> dict | None:
    try:
        card = json.loads(message.schedule_card or "")
    except json.JSONDecodeError:
        return None
    if not isinstance(card, dict):
        return None
    return card


def _completed_read(db: Session, user_id: int, card: dict) -> bool:
    if str(card.get("mode") or "") not in {"list", "suggest"}:
        return False
    expires = parse_card_expiry(card.get("expires_at"))
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    if expires is not None and expires <= now:
        return False
    raw = card.get("task_generation")
    if raw is None or raw == "":
        return True
    try:
        generation = int(raw)
    except (TypeError, ValueError):
        return False
    row = (
        db.query(TaskRun)
        .filter(TaskRun.user_id == user_id, TaskRun.generation == generation)
        .one_or_none()
    )
    return row is not None and row.status == "completed"


def _waiting_card_action(db: Session, user_id: int, session_id: int, message_id: int) -> TaskRun | None:
    return (
        db.query(TaskRun)
        .filter(
            TaskRun.user_id == user_id,
            TaskRun.session_id == session_id,
            TaskRun.allowed_tools == task_run.card_action_marker(message_id),
            TaskRun.status == "waiting_person",
        )
        .one_or_none()
    )


def _selection_offered(card: dict, action: str, raw: dict) -> bool:
    body = raw or {}
    if action == "calendar.create":
        start_at = _time(body.get("start_at"))
        end_at = _time(body.get("end_at"))
        if not start_at or not end_at:
            return False
        for slot in card.get("suggested_slots") or []:
            if not isinstance(slot, dict):
                continue
            if _time(slot.get("start_at")) == start_at and _time(slot.get("end_at")) == end_at:
                return True
        return False
    if action == "calendar.rsvp":
        external_id = _text(body.get("external_id"))
        response = _text(body.get("response"))
        if not external_id or response not in {"accepted", "declined", "tentative"}:
            return False
        if str(card.get("mode") or "") != "list":
            return False
        for item in card.get("items") or []:
            if isinstance(item, dict) and _text(item.get("external_id")) == external_id:
                return True
        return False
    return False


def _card_action(card: dict) -> str:
    mode = str(card.get("mode") or "")
    if mode == "cancel":
        return "calendar.delete"
    if mode == "update":
        return "calendar.update"
    if mode == "choose":
        return "calendar.choose"
    return "calendar.create"


def _card_raw(card: dict) -> dict:
    return {
        "title": card.get("title") or "",
        "start_at": card.get("start_at") or "",
        "end_at": card.get("end_at") or "",
        "participants": card.get("participants") or [],
        "location": card.get("location") or "",
        "description": card.get("description") or "",
        "meet": bool(card.get("meet")),
        "event_id": card.get("event_id"),
        "external_id": card.get("external_id") or "",
        "response": card.get("response") or "",
    }


def _bind_open_claim(
    db: Session,
    *,
    key: UnfinishedWriteKey,
    scope: str,
    session_id: int,
    task_run_ids: list[int],
    expires_at: datetime | None,
    payload_json: str = "",
) -> tuple[str, datetime | None]:
    begin_immediate(db)
    unknown = (
        db.query(ScheduleConfirmClaim)
        .filter(
            ScheduleConfirmClaim.user_id == key.user_id,
            ScheduleConfirmClaim.action == key.action,
            ScheduleConfirmClaim.fingerprint == key.fingerprint,
            ScheduleConfirmClaim.status == "unknown",
        )
        .with_for_update()
        .one_or_none()
    )
    if unknown is not None:
        raise ScheduleConfirmClosed("unknown")
    existing = (
        db.query(ScheduleConfirmClaim)
        .filter(
            ScheduleConfirmClaim.user_id == key.user_id,
            ScheduleConfirmClaim.action == key.action,
            ScheduleConfirmClaim.fingerprint == key.fingerprint,
            ScheduleConfirmClaim.status == "open",
        )
        .with_for_update()
        .one_or_none()
    )
    if existing is not None and _still_authorized(db, key.user_id, existing):
        _attach(existing, task_run_ids)
        if payload_json and not (existing.payload_json or "").strip():
            existing.payload_json = payload_json
        db.flush()
        _stamp_bound_jobs(db, key.user_id, task_run_ids)
        return existing.token, existing.expires_at
    cancelled = None
    if existing is not None:
        existing.status = "cancelled"
        cancelled = existing
        db.flush()
    token = str(uuid4())
    row = ScheduleConfirmClaim(
        token=token,
        user_id=key.user_id,
        session_id=session_id,
        status="open",
        expires_at=expires_at,
        action=key.action,
        fingerprint=key.fingerprint,
        scope=scope,
        generation_ids=_dump_ids(task_run_ids),
        intent_version=_job_intent_version(db, key.user_id, task_run_ids),
        payload_json=payload_json or None,
    )
    db.add(row)
    db.flush()
    _stamp_bound_jobs(db, key.user_id, task_run_ids)
    if cancelled is not None:
        _emit_claim(db, cancelled)
    return token, expires_at


def _stamp_bound_jobs(db: Session, user_id: int, task_run_ids: list[int]) -> None:
    for row in _locked_runs(db, user_id, task_run_ids):
        if row.kind != "job" or row.status not in {"running", "waiting_person", "waiting_resource"}:
            continue
        task_run.touch_progress(db, user_id=user_id, generation=int(row.generation))


def _job_intent_version(db: Session, user_id: int, task_run_ids: list[int]) -> int:
    jobs = [row for row in _locked_runs(db, user_id, task_run_ids) if row.kind == "job"]
    if not jobs:
        return 1
    jobs.sort(key=lambda row: row.id)
    return int(jobs[0].intent_version or 1)


def _still_authorized(db: Session, user_id: int, claim: ScheduleConfirmClaim) -> bool:
    rows = _locked_runs(db, user_id, _load_ids(claim.generation_ids))
    return any(row.status in _LIVE for row in rows)


def _owned_live_ids(db: Session, user_id: int, task_run_ids: list[int]) -> list[int]:
    return [row.id for row in _locked_runs(db, user_id, task_run_ids) if row.status in _LIVE]


def _locked_runs(db: Session, user_id: int, task_run_ids: list[int]) -> list[TaskRun]:
    if not task_run_ids:
        return []
    begin_immediate(db)
    return (
        db.query(TaskRun)
        .filter(TaskRun.user_id == user_id, TaskRun.id.in_(task_run_ids))
        .order_by(TaskRun.id.asc())
        .with_for_update()
        .all()
    )


def _attach(claim: ScheduleConfirmClaim, task_run_ids: list[int]) -> None:
    claim.generation_ids = _dump_ids([*_load_ids(claim.generation_ids), *task_run_ids])


def _load_ids(raw: str | None) -> list[int]:
    try:
        parsed = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    ids: list[int] = []
    for item in parsed:
        try:
            ids.append(int(item))
        except (TypeError, ValueError):
            continue
    return ids


def _dump_ids(ids: list[int]) -> str:
    return json.dumps(sorted(set(ids)), separators=(",", ":"))


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def _expired(expires_at: datetime | None, now: datetime) -> bool:
    return expires_at is not None and expires_at <= now


def _text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _time(value: object) -> str:
    if value is None:
        return ""
    raw = str(value).strip()
    if not raw:
        return ""
    stamp = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        parsed = datetime.fromisoformat(stamp)
    except ValueError:
        return raw
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed.replace(microsecond=0).isoformat(timespec="seconds")


def _event_id(value: object) -> str:
    if value is None or value == "":
        return ""
    try:
        return str(int(value))
    except (TypeError, ValueError):
        return str(value).strip()


def _device_id(value: object) -> int:
    if type(value) is not int:
        raise ValueError("device_id must be an int")
    return value


def _local_args(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise ValueError("local args must be a list")
    return [_text(item) for item in value]


def _mail_recipients(value: object) -> list[str]:
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, (list, tuple)):
        items = list(value)
    else:
        items = []
    found: list[str] = []
    for item in items:
        if isinstance(item, dict):
            text = _text(item.get("email"))
        else:
            text = _text(item)
        if text:
            found.append(text)
    found.sort(key=str.casefold)
    return found


def _people(value: object) -> list[dict[str, str]]:
    rows = [invitee_wire(item) for item in parse_invitees(value)]
    rows.sort(key=lambda item: (item["email"].casefold(), item["name"]))
    return rows


def _emit_claim(db: Session, claim: ScheduleConfirmClaim) -> None:
    _emit_claim_token(
        db,
        user_id=int(claim.user_id),
        session_id=int(claim.session_id),
        token=str(claim.token),
    )


def _emit_claim_token(db: Session, *, user_id: int, session_id: int, token: str) -> None:
    from app.services.resume import publish_event

    publish_event(
        db,
        user_id=int(user_id),
        session_id=int(session_id),
        kind="confirm",
        body=str(token),
    )


def _stamp_claim_phase(db: Session, session_id: int, token: str, phase: str) -> None:
    rows = (
        db.query(Message)
        .filter(Message.session_id == session_id, Message.role == "assistant")
        .all()
    )
    for row in rows:
        raw = row.schedule_card or ""
        if not raw:
            continue
        try:
            card = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(card, dict):
            continue
        changed = False
        if card.get("confirm_token") == token and card.get("phase") != phase:
            card["phase"] = phase
            changed = True
        actions = card.get("actions")
        if isinstance(actions, list):
            for item in actions:
                if (
                    isinstance(item, dict)
                    and item.get("confirm_token") == token
                    and item.get("phase") != phase
                ):
                    item["phase"] = phase
                    changed = True
        if not changed:
            continue
        row.schedule_card = json.dumps(card, ensure_ascii=False)
