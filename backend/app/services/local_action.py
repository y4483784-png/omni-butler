from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.agents.harness.audit import write_audit
from app.agents.harness.desktop_channel import PackageProof
from app.agents.harness.surface import ServerSurface, local_tool_denial
from app.core.db import begin_immediate, set_rls_context
from app.models.models import (
    DesktopDevice,
    Message,
    ScheduleConfirmClaim,
    Session as ChatSession,
    TaskRun,
    TaskStep,
    ToolCall,
)
from app.services.calendar import draft_expires_at
from app.services.schedule_confirm import (
    CONFIRM_DETAIL,
    ScheduleConfirmClosed,
    arm_remote_claim,
    consume_schedule_claim,
    finish_confirm,
    issue_schedule_claim,
    live_task_ids_for_session,
    parse_card_expiry,
    write_fingerprint,
    write_parts,
    write_scope,
)
from app.services.task_run import UnownedSession, insert_card_action

def _local_actions() -> tuple[str, ...]:
    from app.agents.tools.registry import legacy_desktop, package_action_names

    return tuple(name for name in package_action_names() if legacy_desktop(name))


LOCAL_ACTIONS = _local_actions()

_DENIAL = local_tool_denial(local=True, surface=ServerSurface.WEB) or ""
_SENTENCE = {
    "desktop.run": "请确认后才会运行。",
}


class LocalClosed(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class LocalAction:
    action: str
    device_id: int
    local_target: str
    local_args: tuple[str, ...]

    def as_claim(self) -> dict:
        return {
            "device_id": self.device_id,
            "local_target": self.local_target,
            "local_args": list(self.local_args),
        }


@dataclass(frozen=True)
class LocalOffer:
    token: str
    action: str
    device_id: int
    local_target: str
    local_args: tuple[str, ...]
    expires_at: str

    def as_dict(self) -> dict:
        return {
            "confirm_token": self.token,
            "action": self.action,
            "device_id": self.device_id,
            "local_target": self.local_target,
            "local_args": list(self.local_args),
            "expires_at": self.expires_at,
        }


def parse_local_action(
    action: object,
    local_target: object,
    local_args: object,
    device_id: object,
) -> LocalAction:
    name = str(action or "").strip()
    if name not in LOCAL_ACTIONS:
        raise LocalClosed(422, "本地动作无效")
    if type(device_id) is not int:
        raise LocalClosed(422, "缺少设备")
    target = str(local_target or "").strip()
    if not target:
        raise LocalClosed(422, "缺少本地目标")
    return LocalAction(name, device_id, target, _args(local_args))


_RESULT_CAP = 128 * 1024


def bound_tool_result(text: str | None) -> str:
    body = "" if text is None else str(text)
    from app.agents.tools.registry import ensure_hermes_path

    ensure_hermes_path()
    from agent.redact import redact_sensitive_text

    body = redact_sensitive_text(body, force=True)
    encoded = body.encode("utf-8")
    if len(encoded) <= _RESULT_CAP:
        return body
    return encoded[:_RESULT_CAP].decode("utf-8", errors="ignore")


def _require_proof(proof: PackageProof, device_id: int) -> None:
    if not isinstance(proof, PackageProof):
        raise LocalClosed(403, _DENIAL)
    if proof.device_id != device_id:
        raise LocalClosed(409, CONFIRM_DETAIL["closed"])


def _live_label(db: Session, user_id: int, device_id: int) -> str:
    row = db.get(DesktopDevice, device_id)
    if row is None or row.user_id != user_id or row.revoked_at is not None:
        raise LocalClosed(409, CONFIRM_DETAIL["closed"])
    return str(row.label)


def propose_local(
    db: Session,
    *,
    user_id: int,
    session_id: int,
    action: LocalAction,
    proof: PackageProof,
) -> LocalOffer:
    _require_proof(proof, action.device_id)
    set_rls_context(db, user_id)
    _require_session(db, user_id, session_id)
    label = _live_label(db, user_id, action.device_id)
    parts = write_parts(action.action, action.as_claim())
    task_ids = live_task_ids_for_session(db, user_id, session_id)
    if not task_ids:
        placeholder = _add_message(
            db,
            session_id,
            action,
            "",
            draft_expires_at(),
            "draft",
            proof.audit_word(),
            label,
        )
        try:
            turn = insert_card_action(
                db,
                user_id=user_id,
                session_id=session_id,
                message_id=placeholder.id,
            )
        except UnownedSession as exc:
            db.rollback()
            raise LocalClosed(404, "会话不存在") from exc
        task_ids = [turn.id]
    try:
        token, stored_expiry = issue_schedule_claim(
            db,
            user_id=user_id,
            session_id=session_id,
            action=action.action,
            raw=parts,
            task_run_ids=task_ids,
            expires_at=parse_card_expiry(draft_expires_at()),
        )
    except ScheduleConfirmClosed as exc:
        db.rollback()
        raise LocalClosed(409, CONFIRM_DETAIL.get(exc.reason, CONFIRM_DETAIL["closed"])) from exc
    claim = db.get(ScheduleConfirmClaim, token)
    phase = "draft"
    if claim is not None and claim.status == "written":
        phase = "confirmed"
    elif claim is not None and claim.status == "unknown":
        phase = "unknown"
    expires_at = _expiry_text(stored_expiry)
    _ensure_message(db, session_id, action, token, expires_at, phase, proof.audit_word(), label)
    return LocalOffer(
        token=token,
        action=action.action,
        device_id=action.device_id,
        local_target=action.local_target,
        local_args=action.local_args,
        expires_at=expires_at,
    )


def commit_local(
    db: Session,
    *,
    user_id: int,
    token: str | None,
    action: LocalAction,
    proof: PackageProof,
) -> dict:
    begin_immediate(db)
    _require_proof(proof, action.device_id)
    set_rls_context(db, user_id)
    if token is None or str(token).strip() == "":
        raise LocalClosed(409, CONFIRM_DETAIL["missing"])
    key = str(token).strip()
    parts = write_parts(action.action, action.as_claim())
    fingerprint = write_fingerprint(parts)
    scope = write_scope(user_id, parts, action.action)
    label = _live_label(db, user_id, action.device_id)
    claim = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == key)
        .with_for_update()
        .one_or_none()
    )
    if claim is not None and claim.user_id == user_id and claim.status in {"written", "unknown"}:
        if claim.action != action.action or claim.fingerprint != fingerprint or claim.scope != scope:
            db.rollback()
            raise LocalClosed(409, CONFIRM_DETAIL["mismatch"])
        kind = "finished" if claim.status == "written" else "unknown"
        request_id = (claim.remote_request_id or "").strip()
        db.rollback()
        return _license(kind, request_id, action, label)
    try:
        consume_schedule_claim(db, user_id, key, action=action.action, raw=parts)
    except ScheduleConfirmClosed as exc:
        raise LocalClosed(409, CONFIRM_DETAIL.get(exc.reason, CONFIRM_DETAIL["closed"])) from exc
    request_id = str(uuid4())
    arm_remote_claim(db, key, request_id)
    set_rls_context(db, user_id)
    stored = db.get(ScheduleConfirmClaim, key)
    armed = "" if stored is None else (stored.remote_request_id or "").strip()
    if armed != request_id:
        raise LocalClosed(409, CONFIRM_DETAIL["unknown"])
    write_audit(
        {
            "tool": action.action,
            "decision": "allow",
            "server_surface": proof.audit_word(),
            "user_id": user_id,
            "args": action.as_claim(),
        }
    )
    return _license("armed", armed, action, label)


def _stored_arguments(claim: ScheduleConfirmClaim) -> dict:
    try:
        parsed = json.loads(claim.payload_json or "")
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    arguments = parsed.get("arguments")
    return arguments if isinstance(arguments, dict) else {}


def _bound_call(db: Session, token: str) -> tuple[int | None, str]:
    call = (
        db.query(ToolCall)
        .filter(ToolCall.claim_token == token)
        .order_by(ToolCall.id.asc())
        .first()
    )
    if call is None:
        return None, ""
    step = db.get(TaskStep, call.task_step_id)
    task_id = None if step is None else int(step.task_run_id)
    return task_id, str(call.tool_call_id or "")


def _package_license(
    kind: str,
    request_id: str,
    action: str,
    device_id: int,
    label: str,
    arguments: dict,
    task_run_id: int | None,
    tool_call_id: str,
) -> dict:
    return {
        "kind": kind,
        "request_id": request_id,
        "device_id": device_id,
        "device_label": label,
        "action": action,
        "arguments": arguments,
        "task_run_id": task_run_id,
        "tool_call_id": tool_call_id,
    }


def commit_package(
    db: Session,
    *,
    user_id: int,
    token: str | None,
    action: str,
    fingerprint: str,
    device_id: int,
    proof: PackageProof,
) -> dict:
    from app.agents.tools.registry import get_row, legacy_desktop

    row = get_row(action)
    if row is None or row.runner != "package" or legacy_desktop(action) or row.confirm == "never":
        raise LocalClosed(422, "本地动作无效")
    begin_immediate(db)
    _require_proof(proof, device_id)
    set_rls_context(db, user_id)
    if token is None or str(token).strip() == "":
        raise LocalClosed(409, CONFIRM_DETAIL["missing"])
    key = str(token).strip()
    presented = str(fingerprint or "").strip()
    label = _live_label(db, user_id, device_id)
    scope = f"desktop:user:{user_id}"
    claim = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == key)
        .with_for_update()
        .one_or_none()
    )
    if claim is None or claim.user_id != user_id:
        db.rollback()
        raise LocalClosed(409, CONFIRM_DETAIL["closed"])
    if claim.action != action or claim.scope != scope or claim.fingerprint != presented:
        db.rollback()
        raise LocalClosed(409, CONFIRM_DETAIL["mismatch"])
    arguments = _stored_arguments(claim)
    task_run_id, tool_call_id = _bound_call(db, key)
    marker = (claim.remote_request_id or "").strip()
    if claim.status in {"written", "unknown"}:
        if claim.device_id != device_id:
            db.rollback()
            raise LocalClosed(409, CONFIRM_DETAIL["mismatch"])
        kind = "finished" if claim.status == "written" else "already_armed"
        db.rollback()
        return _package_license(kind, marker, action, device_id, label, arguments, task_run_id, tool_call_id)
    try:
        consume_schedule_claim(db, user_id, key, action=action, raw=json.loads(claim.payload_json or "{}"))
    except ScheduleConfirmClosed as exc:
        raise LocalClosed(409, CONFIRM_DETAIL.get(exc.reason, CONFIRM_DETAIL["closed"])) from exc
    except json.JSONDecodeError as exc:
        raise LocalClosed(409, CONFIRM_DETAIL["mismatch"]) from exc
    request_id = str(uuid4())
    if not arm_remote_claim(db, key, request_id, device_id=device_id):
        raise LocalClosed(409, CONFIRM_DETAIL["unknown"])
    set_rls_context(db, user_id)
    stored = db.get(ScheduleConfirmClaim, key)
    armed = "" if stored is None else (stored.remote_request_id or "").strip()
    if armed != request_id or stored is None or stored.device_id != device_id:
        raise LocalClosed(409, CONFIRM_DETAIL["unknown"])
    task_run_id, tool_call_id = _bound_call(db, key)
    stored_arguments = _stored_arguments(stored)
    if action in {"write_file", "patch"}:
        from app.services.file_mutation_queue import hold_claim_mutation

        path = stored_arguments.get("path") if isinstance(stored_arguments, dict) else None
        hold_claim_mutation(key, None if path is None else str(path))
    return _package_license(
        "armed",
        armed,
        action,
        device_id,
        label,
        stored_arguments,
        task_run_id,
        tool_call_id,
    )


def finish_package(
    db: Session,
    *,
    user_id: int,
    token: str | None,
    request_id: str | None,
    action: str,
    fingerprint: str,
    device_id: int,
    tool_result: str | None,
    proof: PackageProof,
) -> dict:
    from app.agents.tools.registry import get_row, legacy_desktop

    row = get_row(action)
    if row is None or row.runner != "package" or legacy_desktop(action):
        raise LocalClosed(422, "本地动作无效")
    begin_immediate(db)
    _require_proof(proof, device_id)
    set_rls_context(db, user_id)
    if token is None or str(token).strip() == "":
        raise LocalClosed(409, CONFIRM_DETAIL["missing"])
    key = str(token).strip()
    marker = str(request_id or "").strip()
    claim = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == key)
        .with_for_update()
        .one_or_none()
    )
    if claim is None or claim.user_id != user_id:
        db.rollback()
        raise LocalClosed(409, CONFIRM_DETAIL["closed"])
    if (
        claim.action != action
        or claim.fingerprint != str(fingerprint or "").strip()
        or claim.scope != f"desktop:user:{user_id}"
        or claim.device_id != device_id
        or not marker
        or (claim.remote_request_id or "").strip() != marker
    ):
        db.rollback()
        raise LocalClosed(409, CONFIRM_DETAIL["mismatch"])
    if claim.status == "written":
        db.rollback()
        if action in {"write_file", "patch"}:
            from app.services.file_mutation_queue import release_claim_mutation

            release_claim_mutation(key)
        return {"kind": "finished", "request_id": marker}
    if claim.status != "unknown":
        db.rollback()
        if action in {"write_file", "patch"}:
            from app.services.file_mutation_queue import release_claim_mutation

            release_claim_mutation(key)
        raise LocalClosed(409, CONFIRM_DETAIL["closed"])
    claim.result_text = bound_tool_result(tool_result)
    finish_confirm(db, key)
    _resume_same_job(db, user_id=user_id, token=key, request_id=marker)
    if action in {"write_file", "patch"}:
        from app.services.file_mutation_queue import release_claim_mutation

        release_claim_mutation(key)
    return {"kind": "finished", "request_id": marker}


def finish_local(
    db: Session,
    *,
    user_id: int,
    token: str | None,
    request_id: str | None,
    action: LocalAction,
    proof: PackageProof,
) -> dict:
    begin_immediate(db)
    _require_proof(proof, action.device_id)
    set_rls_context(db, user_id)
    if token is None or str(token).strip() == "":
        raise LocalClosed(409, CONFIRM_DETAIL["missing"])
    key = str(token).strip()
    marker = str(request_id or "").strip()
    parts = write_parts(action.action, action.as_claim())
    fingerprint = write_fingerprint(parts)
    scope = write_scope(user_id, parts, action.action)
    claim = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == key, ScheduleConfirmClaim.action.in_(LOCAL_ACTIONS))
        .with_for_update()
        .one_or_none()
    )
    if claim is None or claim.user_id != user_id:
        db.rollback()
        raise LocalClosed(409, CONFIRM_DETAIL["closed"])
    if claim.action != action.action or claim.fingerprint != fingerprint or claim.scope != scope:
        db.rollback()
        raise LocalClosed(409, CONFIRM_DETAIL["mismatch"])
    if not marker or (claim.remote_request_id or "").strip() != marker:
        db.rollback()
        raise LocalClosed(409, CONFIRM_DETAIL["mismatch"])
    finish_confirm(db, key)
    _resume_same_job(db, user_id=user_id, token=key, request_id=marker)
    return {"kind": "finished", "request_id": marker}


def _generation_ids(raw: str | None) -> set[int]:
    try:
        parsed = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return set()
    if not isinstance(parsed, list):
        return set()
    found: set[int] = set()
    for item in parsed:
        if type(item) is int:
            found.add(item)
    return found


def _resume_same_job(db: Session, *, user_id: int, token: str, request_id: str) -> None:
    from app.services.loop_round import store_desktop_result
    from app.services.resume import dispatch_task
    from app.services.task_run import LateResult, continue_job

    begin_immediate(db)
    claim = (
        db.query(ScheduleConfirmClaim)
        .filter(ScheduleConfirmClaim.token == token)
        .with_for_update()
        .one_or_none()
    )
    if claim is None or claim.user_id != user_id:
        db.rollback()
        return
    call_row = (
        db.query(ToolCall)
        .filter(ToolCall.user_id == user_id, ToolCall.claim_token == token)
        .one_or_none()
    )
    if call_row is None:
        db.rollback()
        return
    step_row = db.get(TaskStep, call_row.task_step_id)
    if step_row is None:
        db.rollback()
        return
    job = (
        db.query(TaskRun)
        .filter(TaskRun.id == step_row.task_run_id, TaskRun.user_id == user_id)
        .with_for_update()
        .one_or_none()
    )
    if job is None or job.kind != "job" or job.id not in _generation_ids(claim.generation_ids):
        db.rollback()
        return
    stopped = job.status == "stopped"
    generation = int(job.generation)
    task_id = int(job.id)
    store_desktop_result(
        db,
        job=job,
        step_row=step_row,
        call_row=call_row,
        request_id=request_id,
    )
    from app.services.resume import ring_session

    ring_session(db, int(job.session_id))
    db.commit()
    if stopped:
        return
    try:
        continue_job(user_id=user_id, generation=generation)
    except LateResult:
        return
    dispatch_task(db, task_id)


def _args(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str) or not isinstance(value, (list, tuple)):
        raise LocalClosed(422, "参数必须是列表")
    return tuple(str(item).strip() for item in value)


def _license(kind: str, request_id: str, action: LocalAction, device_label: str) -> dict:
    return {
        "kind": kind,
        "request_id": request_id,
        "device_id": action.device_id,
        "device_label": device_label,
        "action": action.action,
        "local_target": action.local_target,
        "local_args": list(action.local_args),
    }


def _require_session(db: Session, user_id: int, session_id: int) -> None:
    owned = (
        db.query(ChatSession.id)
        .filter(ChatSession.id == session_id, ChatSession.user_id == user_id)
        .one_or_none()
    )
    if owned is None:
        raise LocalClosed(404, "会话不存在")


def _card(
    action: LocalAction,
    token: str,
    expires_at: str,
    phase: str,
    surface: str,
    device_label: str,
) -> dict:
    return {
        "mode": "desktop",
        "phase": phase,
        "confirm_token": token,
        "expires_at": expires_at,
        "action": action.action,
        "device_id": action.device_id,
        "device_label": device_label,
        "local_target": action.local_target,
        "local_args": list(action.local_args),
        "surface": surface,
    }


def _add_message(
    db: Session,
    session_id: int,
    action: LocalAction,
    token: str,
    expires_at: str,
    phase: str,
    surface: str,
    device_label: str,
) -> Message:
    row = Message(
        session_id=session_id,
        role="assistant",
        content=_SENTENCE[action.action],
        schedule_card=json.dumps(
            _card(action, token, expires_at, phase, surface, device_label),
            ensure_ascii=False,
        ),
    )
    db.add(row)
    db.flush()
    return row


def _ensure_message(
    db: Session,
    session_id: int,
    action: LocalAction,
    token: str,
    expires_at: str,
    phase: str,
    surface: str,
    device_label: str,
) -> None:
    card = _card(action, token, expires_at, phase, surface, device_label)
    encoded = json.dumps(card, ensure_ascii=False)
    rows = (
        db.query(Message)
        .filter(Message.session_id == session_id, Message.role == "assistant")
        .all()
    )
    for row in rows:
        parsed = _load_card(row.schedule_card)
        if not _same_action(parsed, action):
            continue
        current = str(parsed.get("confirm_token") or "")
        if current == token:
            if parsed.get("phase") != phase or parsed.get("surface") != surface:
                parsed["phase"] = phase
                parsed["expires_at"] = expires_at
                parsed["surface"] = surface
                row.schedule_card = json.dumps(parsed, ensure_ascii=False)
                db.commit()
            return
        if not current or _claim_cancelled(db, current):
            row.schedule_card = encoded
            db.commit()
            return
    _add_message(db, session_id, action, token, expires_at, phase, surface, device_label)
    db.commit()


def _load_card(raw: str | None) -> dict:
    try:
        parsed = json.loads(raw or "")
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    return parsed


def _same_action(card: dict, action: LocalAction) -> bool:
    if card.get("mode") != "desktop":
        return False
    stored = card.get("local_args") or []
    if not isinstance(stored, list):
        return False
    return (
        card.get("action") == action.action
        and card.get("device_id") == action.device_id
        and card.get("local_target") == action.local_target
        and stored == list(action.local_args)
    )


def _claim_cancelled(db: Session, token: str) -> bool:
    claim = db.get(ScheduleConfirmClaim, token)
    return claim is not None and claim.status == "cancelled"


def _expiry_text(value: datetime | None) -> str:
    if value is None:
        return draft_expires_at()
    stamp = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    return stamp.isoformat()
