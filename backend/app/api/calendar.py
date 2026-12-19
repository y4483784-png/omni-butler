from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, SignatureExpired
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.db import begin_immediate, set_rls_context
from app.core.deps import get_db_scoped
from app.models.models import User
from app.services.calendar_secrets import (
    CalendarOAuthError,
    CalendarTokenError,
    CalendarTransientError,
    app_home_url,
    build_authorize_url,
    connect_google_account,
    connection_status,
    disconnect_google,
    load_oauth_state,
    oauth_configuration_error,
    sign_oauth_state,
)
from app.core.ownership import require_owned_event, require_owned_session
from app.services.calendar import (
    REMOTE_READ_ERRORS,
    answer_invitation,
    calendar_now,
    cancel_event,
    check_conflict,
    confirm_titled_change,
    create_event,
    draft_expires_at,
    free_slots_for,
    serialize_event_card,
    update_event,
)
from app.services.schedule_confirm import (
    CONFIRM_DETAIL,
    ScheduleConfirmClosed,
    consume_schedule_claim,
    continue_from_card,
    issue_schedule_claim,
    live_task_ids_for_session,
    parse_card_expiry,
    release_schedule_claim,
)
from app.services.calendar_google import (
    CalendarOverlapError,
    CalendarReconnectRequired,
    CalendarRemoteReadError,
    CalendarRemoteWriteError,
    CalendarTitleUnmatched,
    _LIST_LOCAL_ONLY,
)
from app.services.calendar_factory import (
    account_timezone_name,
    calendar_provider_for,
    calendar_writes_remote,
)
from app.services.calendar_provider import invitee_wire, parse_invitees

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


def _wire_participants(value: object) -> list[dict[str, str]] | None:
    if value is None:
        return None
    return [invitee_wire(item) for item in parse_invitees(value)]


class CalendarWrite(BaseModel):
    title: str | None = None
    start_at: str | None = None
    end_at: str | None = None
    participants: list[dict[str, str]] | None = None
    location: str | None = None
    description: str | None = None
    meet: bool = False
    confirm_token: str | None = None

    @field_validator("participants", mode="before")
    @classmethod
    def _participants(cls, value: object) -> list[dict[str, str]] | None:
        return _wire_participants(value)


def _parse_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).replace(tzinfo=None)


_READ_FAILED = "暂时读不到 Google 日历，未写入。"


def _conflict_payload(rows, slots) -> dict:
    conflicts = []
    for row in rows:
        item = serialize_event_card(row)
        if item.get("id") is None:
            item["readonly"] = True
            item["title"] = "Google 日历上已有安排"
        conflicts.append(item)
    return {
        "conflicts": conflicts,
        "suggested_slots": [
            {"start_at": start.isoformat(), "end_at": end.isoformat()} for start, end in slots
        ],
    }


def _conflict_http(db, user_id, start_at, end_at, conflicts, *, exclude_event_id=None):
    try:
        slots = free_slots_for(
            db, user_id, start_at, end_at, exclude_event_id=exclude_event_id
        )
    except REMOTE_READ_ERRORS:
        raise HTTPException(status_code=502, detail=_READ_FAILED) from None
    raise HTTPException(status_code=409, detail=_conflict_payload(conflicts, slots))


def _local_rows_when_clock_fails(db, user_id: int) -> dict:
    """Saved rows and the existing read-failure sentence. No stand-in clock."""
    provider = calendar_provider_for(db, user_id)
    local = getattr(provider, "_local", provider)
    rows = local.list_events(user_id, datetime(2000, 1, 1), datetime(2100, 1, 1))
    body = [serialize_event_card(row) for row in rows[:20]]
    return {"events": body, "notice": _LIST_LOCAL_ONLY}


def _slots_or_empty(db, user_id, start_at, end_at, *, exclude_event_id=None):
    try:
        return free_slots_for(
            db, user_id, start_at, end_at, exclude_event_id=exclude_event_id
        )
    except REMOTE_READ_ERRORS:
        return []


@router.get("")
def list_calendar_events(
    start: str | None = None,
    end: str | None = None,
    status: str = "active",
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    """Events overlapping [start, end) for the signed-in user. Default is the next 7 days."""
    try:
        parsed_start = _parse_dt(start)
        parsed_end = _parse_dt(end)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="时间格式无效") from exc
    try:
        today = calendar_now(db, current_user.id).replace(hour=0, minute=0, second=0, microsecond=0)
    except CalendarTransientError:
        today = None
    start_at = parsed_start or today
    if parsed_end is not None:
        end_at = parsed_end
    elif today is not None:
        end_at = today + timedelta(days=7)
    elif start_at is not None:
        end_at = start_at + timedelta(days=7)
    else:
        end_at = None
    if start_at is None or end_at is None:
        return _local_rows_when_clock_fails(db, current_user.id)
    if end_at <= start_at:
        raise HTTPException(status_code=400, detail="结束时间需晚于开始时间")
    provider = calendar_provider_for(db, current_user.id)
    rows = provider.list_events(
        current_user.id, start_at, end_at, status=status or "active"
    )
    body = [serialize_event_card(row) for row in rows[:20]]
    notice = str(getattr(provider, "list_notice", "") or "")
    # Unconnected and successful reads stay a JSON array. A Google read
    # problem still returns the local rows, plus the sentence, and is not a 500.
    if notice:
        return {"events": body, "notice": notice}
    return body


@router.post("")
def create_calendar_event(
    body: CalendarWrite,
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    found = _consume_schedule_claim(
        db,
        current_user.id,
        body.confirm_token,
        action="calendar.create",
        raw=_write_raw(body),
        adopt=lambda: _keep_found_create(db, current_user.id, body),
    )
    if found is not None:
        return serialize_event_card(found)
    title = (body.title or "").strip()
    start_at = _parse_dt(body.start_at)
    end_at = _parse_dt(body.end_at)
    if not title or start_at is None:
        raise HTTPException(status_code=400, detail="需要标题和开始时间")
    if end_at is None:
        end_at = start_at + timedelta(hours=1)
    participants = list(body.participants or [])
    location = body.location or ""
    description = body.description or ""
    if calendar_writes_remote(db, current_user.id):
        return _create_connected_event(
            db,
            user_id=current_user.id,
            title=title,
            start_at=start_at,
            end_at=end_at,
            participants=participants,
            location=location,
            description=description,
            meet=body.meet,
        )
    conflicts = check_conflict(db, current_user.id, start_at, end_at)
    if conflicts:
        _release_unsent(db)
        slots = free_slots_for(db, current_user.id, start_at, end_at)
        raise HTTPException(status_code=409, detail=_conflict_payload(conflicts, slots))
    event = create_event(
        db,
        user_id=current_user.id,
        title=title,
        start_at=start_at,
        end_at=end_at,
        participants=participants,
        location=location,
        description=description,
        meet=body.meet,
    )
    _seal_schedule_write(db, body.confirm_token)
    return serialize_event_card(event)


def _create_connected_event(
    db,
    *,
    user_id: int,
    title: str,
    start_at: datetime,
    end_at: datetime,
    participants: list[str],
    location: str,
    description: str,
    meet: bool = False,
):
    """List primary, then insert on Google, then the local row. List failure writes nothing."""
    try:
        event = create_event(
            db,
            user_id=user_id,
            title=title,
            start_at=start_at,
            end_at=end_at,
            participants=participants,
            location=location,
            description=description,
            meet=meet,
        )
    except CalendarOverlapError as exc:
        _conflict_http(db, user_id, start_at, end_at, exc.conflicts)
    except CalendarRemoteReadError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=502, detail=str(exc) or _READ_FAILED) from None
    except CalendarRemoteWriteError as exc:
        _answer_remote_failure(db, exc)
    except CalendarTokenError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=401, detail=str(exc)) from None
    except CalendarTransientError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=502, detail=str(exc)) from None
    record_create_success(db, user_id, db.info.get("confirm_token"), event.id)
    return serialize_event_card(event)


@router.patch("/{event_id}")
def patch_event(
    event_id: int,
    body: CalendarWrite,
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    _consume_schedule_claim(
        db,
        current_user.id,
        body.confirm_token,
        action="calendar.update",
        raw=_write_raw(body, event_id=event_id),
    )
    current = require_owned_event(db, event_id, current_user.id)
    start_at = _parse_dt(body.start_at) if body.start_at is not None else current.start_at
    end_at = _parse_dt(body.end_at) if body.end_at is not None else current.end_at
    changing_time = body.start_at is not None or body.end_at is not None
    if changing_time and (start_at is None or end_at is None):
        raise HTTPException(status_code=400, detail="需要开始和结束时间")
    # Unconnected time changes still use local rows only. A connected change
    # reads the primary calendar inside the provider and must not treat a
    # Google row's stored interval as the busy block.
    if changing_time and not calendar_writes_remote(db, current_user.id):
        conflicts = [
            row
            for row in check_conflict(db, current_user.id, start_at, end_at)
            if row.id != event_id
        ]
        if conflicts:
            _release_unsent(db)
            slots = _slots_or_empty(
                db, current_user.id, start_at, end_at, exclude_event_id=event_id
            )
            raise HTTPException(status_code=409, detail=_conflict_payload(conflicts, slots))
    try:
        event = update_event(
            db,
            event_id,
            user_id=current_user.id,
            title=body.title,
            start_at=_parse_dt(body.start_at),
            end_at=_parse_dt(body.end_at),
            participants=body.participants,
            location=body.location,
            description=body.description,
            meet=body.meet,
        )
    except CalendarReconnectRequired as exc:
        raise HTTPException(status_code=409, detail=exc.message) from None
    except CalendarOverlapError as exc:
        _conflict_http(
            db, current_user.id, start_at, end_at, exc.conflicts, exclude_event_id=event_id
        )
    except CalendarRemoteReadError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=502, detail=str(exc) or _READ_FAILED) from None
    except CalendarRemoteWriteError as exc:
        _answer_remote_failure(db, exc)
    except CalendarTokenError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=401, detail=str(exc)) from None
    except CalendarTransientError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=502, detail=str(exc)) from None
    if not event:
        raise HTTPException(status_code=404, detail="日程不存在")
    _seal_schedule_write(db, body.confirm_token)
    return serialize_event_card(event)


@router.delete("/{event_id}")
def delete_event(
    event_id: int,
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
    confirm_token: str | None = None,
):
    _consume_schedule_claim(
        db,
        current_user.id,
        confirm_token,
        action="calendar.delete",
        raw={"event_id": event_id},
    )
    require_owned_event(db, event_id, current_user.id)
    try:
        event = cancel_event(db, event_id, user_id=current_user.id)
    except CalendarReconnectRequired as exc:
        raise HTTPException(status_code=409, detail=exc.message) from None
    except CalendarRemoteWriteError as exc:
        _answer_remote_failure(db, exc)
    except CalendarRemoteReadError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=502, detail=str(exc) or _READ_FAILED) from None
    except CalendarTokenError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=401, detail=str(exc)) from None
    except CalendarTransientError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=502, detail=str(exc)) from None
    if not event:
        raise HTTPException(status_code=404, detail="日程不存在")
    _seal_schedule_write(db, confirm_token)
    return serialize_event_card(event)


class GoogleRsvp(BaseModel):
    external_id: str
    response: str
    confirm_token: str | None = None


@router.post("/google/rsvp")
def rsvp_google_event(
    body: GoogleRsvp,
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    """The button is the write. Chat does not call this route."""
    external_id = (body.external_id or "").strip()
    status = (body.response or "").strip()
    if not external_id:
        raise HTTPException(status_code=409, detail="需要日程编号，未写入。")
    if status not in {"accepted", "declined", "tentative"}:
        raise HTTPException(status_code=400, detail="需要接受、拒绝或暂定")
    _consume_schedule_claim(
        db,
        current_user.id,
        body.confirm_token,
        action="calendar.rsvp",
        raw={"external_id": external_id, "response": status},
    )
    if not calendar_writes_remote(db, current_user.id):
        raise HTTPException(status_code=400, detail="未连接 Google 日历")
    try:
        result = answer_invitation(
            db, current_user.id, external_id=external_id, status=status
        )
    except CalendarReconnectRequired as exc:
        raise HTTPException(status_code=409, detail=exc.message) from None
    except CalendarRemoteReadError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=502, detail=str(exc) or _READ_FAILED) from None
    except CalendarRemoteWriteError as exc:
        _answer_remote_failure(db, exc)
    except CalendarTokenError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=401, detail=str(exc)) from None
    except CalendarTransientError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=502, detail=str(exc)) from None
    _seal_schedule_write(db, body.confirm_token)
    return result


class ConfirmClaimOpen(BaseModel):
    session_id: int
    action: str
    source_message_id: int | None = None
    title: str | None = None
    start_at: str | None = None
    end_at: str | None = None
    participants: list[dict[str, str]] | None = None
    location: str | None = None
    description: str | None = None
    meet: bool = False
    event_id: int | None = None
    external_id: str | None = None
    response: str | None = None

    @field_validator("participants", mode="before")
    @classmethod
    def _participants(cls, value: object) -> list[dict[str, str]] | None:
        return _wire_participants(value)


def _write_raw(body: CalendarWrite, *, event_id: int | None = None) -> dict:
    return {
        "title": body.title,
        "start_at": body.start_at,
        "end_at": body.end_at,
        "participants": body.participants,
        "location": body.location,
        "description": body.description,
        "meet": body.meet,
        "event_id": event_id,
    }


def _consume_schedule_claim(
    db: Session,
    user_id: int,
    token: str | None,
    *,
    action: str,
    raw: dict,
    adopt=None,
):
    try:
        consume_schedule_claim(db, user_id, token, action=action, raw=raw)
    except ScheduleConfirmClosed as exc:
        saved = adopt() if exc.reason == "unknown" and adopt is not None else None
        if saved is not None:
            return saved
        detail = CONFIRM_DETAIL.get(exc.reason, CONFIRM_DETAIL["closed"])
        raise HTTPException(status_code=409, detail=detail) from None
    return None


def _seal_schedule_write(db: Session, token: str | None) -> None:
    from app.models.models import ScheduleConfirmClaim
    from app.services.loop_round import note_confirmed
    from app.services.schedule_confirm import finish_confirm

    begin_immediate(db)
    key = str(token or "").strip()
    claim = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == key)
        .with_for_update()
        .one_or_none()
        if key
        else None
    )
    user_id = int(claim.user_id) if claim is not None else None
    if claim is not None:
        note_confirmed(db, user_id=user_id, token=key)
    finish_confirm(db, token)
    if user_id is not None:
        from app.services.loop_round import wake_confirmed_job

        wake_confirmed_job(db, user_id=user_id, token=key)


def record_create_success(db: Session, user_id: int, token: str | None, event_row_id: int) -> None:
    from sqlalchemy.exc import IntegrityError

    from app.models.models import CalendarEvent, ScheduleConfirmClaim
    from app.services.event_inbox import _existing, _insert, note_external_success
    from app.services.loop_round import note_confirmed
    from app.services.schedule_confirm import finish_confirm

    key = str(token or "").strip()
    if not key:
        return
    begin_immediate(db)
    claim = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == key)
        .with_for_update()
        .one_or_none()
    )
    if claim is None or claim.user_id != user_id or claim.status not in {"unknown", "written"}:
        return
    row = db.get(CalendarEvent, event_row_id)
    if row is None or row.user_id != user_id:
        return
    event_id = (row.external_id or "").strip()
    armed = (claim.remote_request_id or "").strip()
    if not armed or not event_id:
        return
    note_confirmed(db, user_id=user_id, token=key)
    finish_confirm(db, token, commit=False)
    receipt = _existing(db, user_id, "internal", f"cal:{key}")
    if receipt is None:
        try:
            with db.begin_nested():
                receipt = _insert(
                    db,
                    user_id=user_id,
                    session_id=int(claim.session_id),
                    source="internal",
                    delivery_id=f"cal:{key}",
                    fingerprint="",
                    state="received",
                    route="filed",
                    body=event_id,
                    claim_token=key,
                )
        except IntegrityError:
            receipt = _existing(db, user_id, "internal", f"cal:{key}")
            if receipt is None:
                raise
    if not (receipt.body or "").strip():
        receipt.body = event_id
    note_external_success(
        db,
        user_id=user_id,
        source="internal",
        delivery_id=f"cal:{key}",
        remote_request_id=armed,
        commit=False,
    )
    db.commit()
    from app.services.loop_round import wake_confirmed_job

    wake_confirmed_job(db, user_id=user_id, token=key)


def _release_unsent(db: Session) -> None:
    from app.services.schedule_confirm import reopen_unsent_claim

    reopen_unsent_claim(db, db.info.get("confirm_token"))


def _answer_remote_failure(db: Session, exc: CalendarRemoteWriteError) -> None:
    from app.services.schedule_confirm import reopen_known_rejection

    if exc.closed:
        raise HTTPException(status_code=409, detail=str(exc))
    if not exc.unknown:
        reopen_known_rejection(db, db.info.get("confirm_token"))
        raise HTTPException(status_code=502, detail=str(exc))
    raise HTTPException(status_code=409, detail=CONFIRM_DETAIL["unknown"])


def _keep_found_create(db: Session, user_id: int, body: CalendarWrite):
    """Save a create Google already has. The lookup is a GET, not another insert."""
    from app.models.models import ScheduleConfirmClaim

    token = str(body.confirm_token or "").strip()
    begin_immediate(db)
    claim = db.get(ScheduleConfirmClaim, token) if token else None
    if claim is None or claim.user_id != user_id or claim.status != "unknown":
        return None
    if claim.action != "calendar.create":
        return None
    marker = (claim.remote_request_id or "").strip()
    if not marker or not calendar_writes_remote(db, user_id):
        return None
    provider = calendar_provider_for(db, user_id)
    lookup = getattr(provider, "lookup_inserted_event", None)
    save = getattr(provider, "save_found_event", None)
    if lookup is None or save is None:
        return None
    item = lookup(marker)
    if not isinstance(item, dict):
        return None
    google_id = str(item.get("id") or "").strip()
    start_at = _parse_dt(body.start_at)
    end_at = _parse_dt(body.end_at)
    if not google_id or start_at is None:
        return None
    if end_at is None:
        end_at = start_at + timedelta(hours=1)
    saved = save(
        user_id,
        title=(body.title or "").strip(),
        start_at=start_at,
        end_at=end_at,
        participants=list(body.participants or []),
        location=body.location or "",
        description=body.description or "",
        google_id=google_id,
    )
    record_create_success(db, user_id, token, saved.id)
    return saved


def _expiry_stamp(expires_at: datetime | None) -> str:
    if expires_at is None:
        return draft_expires_at()
    return expires_at.replace(tzinfo=timezone.utc).isoformat()


@router.post("/confirm-claims")
def open_confirm_claim(
    body: ConfirmClaimOpen,
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    require_owned_session(db, body.session_id, current_user.id)
    raw = {
        "title": body.title,
        "start_at": body.start_at,
        "end_at": body.end_at,
        "participants": body.participants,
        "location": body.location,
        "description": body.description,
        "meet": body.meet,
        "event_id": body.event_id,
        "external_id": body.external_id,
        "response": body.response,
    }
    if body.source_message_id is not None:
        try:
            token, stored_expiry = continue_from_card(
                db,
                user_id=current_user.id,
                session_id=body.session_id,
                message_id=body.source_message_id,
                action=body.action,
                raw=raw,
            )
        except ScheduleConfirmClosed as exc:
            detail = CONFIRM_DETAIL.get(exc.reason, CONFIRM_DETAIL["closed"])
            raise HTTPException(status_code=409, detail=detail) from None
        return {"confirm_token": token, "expires_at": _expiry_stamp(stored_expiry)}
    task_ids = live_task_ids_for_session(db, current_user.id, body.session_id)
    expires_at = draft_expires_at()
    try:
        token, stored_expiry = issue_schedule_claim(
            db,
            user_id=current_user.id,
            session_id=body.session_id,
            action=body.action,
            raw=raw,
            task_run_ids=task_ids,
            expires_at=parse_card_expiry(expires_at),
        )
    except ScheduleConfirmClosed as exc:
        detail = CONFIRM_DETAIL.get(exc.reason, CONFIRM_DETAIL["closed"])
        raise HTTPException(status_code=409, detail=detail) from None
    return {"confirm_token": token, "expires_at": _expiry_stamp(stored_expiry)}


@router.post("/confirm-claims/{token}/release")
def release_confirm_claim(
    token: str,
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    try:
        release_schedule_claim(db, current_user.id, token)
    except KeyError:
        raise HTTPException(status_code=404, detail="确认不存在") from None
    except ScheduleConfirmClosed:
        raise HTTPException(status_code=409, detail="这张确认已经写入。") from None
    return {"ok": True}


class GoogleTitleConfirm(BaseModel):
    action: str
    title: str | None = None
    confirm_token: str | None = None
    start_at: str | None = None
    end_at: str | None = None
    participants: list[dict[str, str]] | None = None
    location: str | None = None
    description: str | None = None
    external_id: str | None = None
    meet: bool = False

    @field_validator("participants", mode="before")
    @classmethod
    def _participants(cls, value: object) -> list[dict[str, str]] | None:
        return _wire_participants(value)


# Connected update and cancel go to Google first. List merges a read-only overlay.
@router.post("/google/confirm")
def confirm_google_title_change(
    body: GoogleTitleConfirm,
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    """Write one primary event. The card's Google id is required."""
    action = (body.action or "").strip().lower()
    _consume_schedule_claim(
        db,
        current_user.id,
        body.confirm_token,
        action="calendar.delete" if action == "cancel" else "calendar.update",
        raw={
            "title": body.title,
            "start_at": body.start_at,
            "end_at": body.end_at,
            "participants": body.participants,
            "location": body.location,
            "description": body.description,
            "meet": body.meet,
            "external_id": body.external_id,
        },
    )
    if action not in {"update", "cancel"}:
        raise HTTPException(status_code=400, detail="需要改期或撤销")
    if not calendar_writes_remote(db, current_user.id):
        raise HTTPException(status_code=400, detail="未连接 Google 日历")
    external_id = (body.external_id or "").strip()
    if not external_id:
        raise HTTPException(status_code=409, detail="需要日程编号，未写入。")
    title = (body.title or "").strip()
    start_at = _parse_dt(body.start_at)
    end_at = _parse_dt(body.end_at)
    if action == "update":
        if not title or start_at is None or end_at is None:
            raise HTTPException(status_code=400, detail="需要标题、开始和结束时间")
    try:
        event = confirm_titled_change(
            db,
            current_user.id,
            action=action,
            title=title,
            start_at=start_at,
            end_at=end_at,
            participants=body.participants,
            location=body.location,
            description=body.description,
            external_id=body.external_id,
            meet=body.meet,
        )
    except CalendarTitleUnmatched as exc:
        raise HTTPException(status_code=409, detail=exc.message) from None
    except CalendarOverlapError as exc:
        _conflict_http(
            db, current_user.id, start_at, end_at, exc.conflicts
        )
    except CalendarRemoteReadError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=502, detail=str(exc) or _READ_FAILED) from None
    except CalendarRemoteWriteError as exc:
        _answer_remote_failure(db, exc)
    except CalendarTokenError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=401, detail=str(exc)) from None
    except CalendarTransientError as exc:
        _release_unsent(db)
        raise HTTPException(status_code=502, detail=str(exc)) from None
    _seal_schedule_write(db, body.confirm_token)
    return serialize_event_card(event)


@router.get("/google/status")
def google_calendar_status(
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    status = connection_status(db, current_user.id)
    if not status["connected"]:
        return status
    try:
        zone = account_timezone_name(db, current_user.id)
    except (CalendarTokenError, CalendarTransientError, httpx.HTTPError):
        zone = ""
    if zone:
        status["timezone"] = zone
    return status


@router.get("/google/connect")
def google_calendar_connect(current_user: User = Depends(get_current_user)):
    message = oauth_configuration_error()
    if message:
        raise HTTPException(status_code=400, detail=message)
    return RedirectResponse(build_authorize_url(sign_oauth_state(current_user.id)), status_code=302)


@router.get("/google/callback")
def google_calendar_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    if error:
        raise HTTPException(status_code=400, detail="Google 未同意授权，未保存连接。")
    if not state or not code:
        raise HTTPException(status_code=400, detail="授权回调缺少参数，未保存连接。")
    try:
        state_user_id = load_oauth_state(state)
    except SignatureExpired:
        raise HTTPException(status_code=400, detail="授权状态已过期，未保存连接。")
    except (BadSignature, KeyError, TypeError, ValueError):
        raise HTTPException(status_code=400, detail="授权状态无效，未保存连接。")
    if state_user_id != current_user.id:
        raise HTTPException(status_code=400, detail="授权状态与当前登录用户不一致，未保存连接。")
    set_rls_context(db, state_user_id)
    try:
        connect_google_account(db, user_id=state_user_id, code=code)
    except CalendarOAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None
    return RedirectResponse(app_home_url(), status_code=302)


@router.delete("/google/connection")
def google_calendar_disconnect(
    db: Session = Depends(get_db_scoped),
    current_user: User = Depends(get_current_user),
):
    set_rls_context(db, current_user.id)
    return disconnect_google(db, current_user.id)
