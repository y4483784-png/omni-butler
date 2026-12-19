from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.agents.harness.desktop_channel import PackageProof
from app.core.db import begin_immediate, set_rls_context
from app.models.models import DesktopWorkItem, TaskRun, TaskStep, ToolCall
from app.services.local_action import LocalClosed, _live_label, _require_proof, bound_tool_result
from app.services.loop_round import (
    CallState,
    Hold,
    IllegalPhase,
    LoopEvent,
    apply,
    _as_step,
    _call_by_id,
    _call_rows,
    _commit_job,
    _leave,
    _lock_holder,
    _store_phase,
)
from app.services.schedule_confirm import CONFIRM_DETAIL, write_parts

LOST_AFTER = timedelta(minutes=20)
UNAVAILABLE = "当前无法执行。"


def _now(moment: datetime | None = None) -> datetime:
    stamp = moment or datetime.now(timezone.utc)
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(timezone.utc).replace(tzinfo=None)
    return stamp.replace(microsecond=0)


def _parts(action: str, arguments: dict) -> dict:
    return write_parts(action, arguments)


def _arguments(payload: str) -> dict:
    try:
        parsed = json.loads(payload or "")
    except json.JSONDecodeError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    arguments = parsed.get("arguments")
    return arguments if isinstance(arguments, dict) else {}


def _presented(db: Session, user_id: int, proof: PackageProof, device_id: int) -> str:
    _require_proof(proof, device_id)
    set_rls_context(db, user_id)
    return _live_label(db, user_id, device_id)


def _item_for_call(db: Session, tool_call_pk: int) -> DesktopWorkItem | None:
    begin_immediate(db)
    return (
        db.query(DesktopWorkItem)
        .filter(DesktopWorkItem.tool_call_pk == int(tool_call_pk))
        .with_for_update()
        .one_or_none()
    )


def _closed(status: int, detail: str) -> LocalClosed:
    return LocalClosed(status, detail)


def park_readonly(db: Session, hold: Hold, row: ToolCall, arguments: dict) -> str:
    begin_immediate(db)
    step_row = db.get(TaskStep, row.task_step_id)
    if step_row is None:
        db.rollback()
        return "leave"
    existing = _item_for_call(db, int(row.id))
    if existing is None:
        parts = _parts(row.name, arguments)
        existing = DesktopWorkItem(
            request_id=uuid4().hex,
            user_id=int(hold.user_id),
            device_id=None,
            task_run_id=int(step_row.task_run_id),
            tool_call_pk=int(row.id),
            tool_call_id=row.tool_call_id,
            action=row.name,
            payload_json=json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            status="queued",
            created_at=_now(),
        )
        db.add(existing)
        db.flush()
    job = _lock_holder(db, hold)
    if job is None or int(job.id) != int(step_row.task_run_id):
        db.rollback()
        return "leave"
    db.refresh(row)
    if row.state != CallState.PENDING.value:
        db.rollback()
        return "again"
    memory = _as_step(step_row, _call_rows(db, step_row.id))
    try:
        step = apply(memory, LoopEvent.PARK_DESKTOP, call_id=row.tool_call_id)
    except IllegalPhase:
        db.rollback()
        return "leave"
    row.state = _call_by_id(step, row.tool_call_id).state.value
    _store_phase(db, step_row, step.phase)
    if not _commit_job(db, job, kind="step", body=row.state):
        return "leave"
    return "again"


def settle_readonly(db: Session, hold: Hold, row: ToolCall) -> str | None:
    item = _item_for_call(db, int(row.id))
    if item is None or item.status not in {"done", "failed", "cancelled"}:
        if item is not None:
            db.rollback()
        return None
    job = _lock_holder(db, hold)
    if job is None:
        db.rollback()
        return "leave"
    step_row = db.get(TaskStep, row.task_step_id)
    if step_row is None:
        db.rollback()
        return "leave"
    db.refresh(row)
    if row.state != CallState.AWAITING_DESKTOP.value:
        db.rollback()
        return None
    event = LoopEvent.CANCEL_CALL if item.status == "cancelled" else LoopEvent.SAVE_RESULT
    memory = _as_step(step_row, _call_rows(db, step_row.id))
    try:
        step = apply(memory, event, call_id=row.tool_call_id)
    except IllegalPhase:
        db.rollback()
        return "leave"
    target = _call_by_id(step, row.tool_call_id)
    row.state = target.state.value
    if event is LoopEvent.SAVE_RESULT:
        row.result = item.result_text if item.result_text is not None else UNAVAILABLE
    _store_phase(db, step_row, step.phase)
    if not _commit_job(db, job, kind="step", body=row.state):
        return "leave"
    return "again"


def leave_for_desktop(db: Session, hold: Hold) -> str:
    job = _lock_holder(db, hold)
    if job is None:
        db.rollback()
        return "leave"
    if _leave(db, hold, status="waiting_resource") != 1:
        db.rollback()
        return "leave"
    if not _commit_job(db, job, kind="status", body="waiting_resource"):
        return "leave"
    return "leave"


def claim_work(db: Session, *, user_id: int, proof: PackageProof, device_id: int) -> dict:
    begin_immediate(db)
    label = _presented(db, user_id, proof, device_id)
    item = (
        db.query(DesktopWorkItem)
        .filter(DesktopWorkItem.user_id == int(user_id), DesktopWorkItem.status == "queued")
        .order_by(DesktopWorkItem.created_at.asc(), DesktopWorkItem.request_id.asc())
        .with_for_update()
        .first()
    )
    if item is None:
        db.rollback()
        return {"kind": "empty"}
    item.status = "claimed"
    item.device_id = int(proof.device_id)
    item.claimed_at = _now()
    request_id = item.request_id
    action = item.action
    arguments = _arguments(item.payload_json)
    task_run_id = int(item.task_run_id)
    tool_call_id = item.tool_call_id
    db.commit()
    return {
        "kind": "claimed",
        "request_id": request_id,
        "device_id": int(proof.device_id),
        "device_label": label,
        "action": action,
        "arguments": arguments,
        "task_run_id": task_run_id,
        "tool_call_id": tool_call_id,
    }


def reconcile_work(
    db: Session,
    *,
    user_id: int,
    proof: PackageProof,
    device_id: int,
    inflight_ids: list[str],
    pending_ids: list[str],
) -> dict:
    begin_immediate(db)
    _presented(db, user_id, proof, device_id)
    keep = {str(item) for item in inflight_ids} | {str(item) for item in pending_ids}
    rows = (
        db.query(DesktopWorkItem)
        .filter(
            DesktopWorkItem.user_id == int(user_id),
            DesktopWorkItem.status == "claimed",
            DesktopWorkItem.device_id == int(proof.device_id),
        )
        .order_by(DesktopWorkItem.request_id.asc())
        .with_for_update()
        .all()
    )
    reset = 0
    for item in rows:
        if item.request_id in keep:
            continue
        item.status = "queued"
        item.device_id = None
        item.claimed_at = None
        reset += 1
    db.commit()
    return {"reset": reset}


def _all_terminal(db: Session, task_run_id: int) -> bool:
    rows: list[ToolCall] = []
    for step_row in db.query(TaskStep).filter(TaskStep.task_run_id == int(task_run_id)).all():
        rows.extend(_call_rows(db, step_row.id))
    return bool(rows) and all(CallState(row.state) in _terminal() for row in rows)


def _terminal():
    from app.services.loop_round import TERMINAL

    return TERMINAL


def _write_call_result(db: Session, item: DesktopWorkItem, text: str, *, cancel: bool) -> None:
    call_row = db.get(ToolCall, item.tool_call_pk)
    if call_row is None or call_row.state != CallState.AWAITING_DESKTOP.value:
        return
    step_row = db.get(TaskStep, call_row.task_step_id)
    if step_row is None:
        return
    event = LoopEvent.CANCEL_CALL if cancel else LoopEvent.SAVE_RESULT
    memory = _as_step(step_row, _call_rows(db, step_row.id))
    step = apply(memory, event, call_id=call_row.tool_call_id)
    call_row.state = _call_by_id(step, call_row.tool_call_id).state.value
    if not cancel:
        call_row.result = text
    _store_phase(db, step_row, step.phase)


def finish_work(
    db: Session,
    *,
    user_id: int,
    proof: PackageProof,
    device_id: int,
    request_id: str,
    tool_result: str | None,
) -> dict:
    begin_immediate(db)
    _presented(db, user_id, proof, device_id)
    marker = str(request_id or "").strip()
    item = (
        db.query(DesktopWorkItem)
        .filter(DesktopWorkItem.request_id == marker)
        .with_for_update()
        .one_or_none()
    )
    if item is None or int(item.user_id) != int(user_id):
        db.rollback()
        raise _closed(409, CONFIRM_DETAIL["closed"])
    if item.status == "done":
        db.rollback()
        return {"kind": "finished", "request_id": marker}
    if item.status != "claimed" or item.device_id != int(device_id) or int(proof.device_id) != int(device_id):
        db.rollback()
        raise _closed(409, CONFIRM_DETAIL["mismatch"])
    item.result_text = bound_tool_result(tool_result)
    item.status = "done"
    job = (
        db.query(TaskRun)
        .filter(TaskRun.id == item.task_run_id, TaskRun.user_id == int(user_id))
        .with_for_update()
        .one_or_none()
    )
    try:
        _write_call_result(db, item, item.result_text, cancel=False)
    except IllegalPhase:
        db.rollback()
        raise _closed(409, CONFIRM_DETAIL["closed"]) from None
    wake = False
    task_id = int(item.task_run_id)
    if job is not None and job.status == "waiting_resource" and _all_terminal(db, task_id):
        job.continuation_due = True
        wake = True
    if wake and job is not None:
        from app.services.resume import ring_session

        ring_session(db, int(job.session_id))
    db.commit()
    if wake:
        from app.services.resume import dispatch_task

        dispatch_task(db, task_id)
    return {"kind": "finished", "request_id": marker}


def lock_task_work(db: Session, task_run_id: int) -> list[DesktopWorkItem]:
    begin_immediate(db)
    return (
        db.query(DesktopWorkItem)
        .filter(DesktopWorkItem.task_run_id == int(task_run_id))
        .order_by(DesktopWorkItem.request_id.asc())
        .with_for_update()
        .all()
    )


def release_cancelled_items(db: Session, items: list[DesktopWorkItem]) -> list[int]:
    """Close parked calls for work that was just cancelled, and return tasks that can resume.

    A cancelled work row leaves the tool call in ``awaiting_desktop`` and the job in
    ``waiting_resource``. Those calls are cancelled here. A job whose calls are all
    terminal is marked ``continuation_due`` so dispatch can leave the wait.
    """
    touched: dict[int, int] = {}
    for item in items:
        call_row = db.get(ToolCall, item.tool_call_pk)
        if call_row is None or call_row.state != CallState.AWAITING_DESKTOP.value:
            continue
        try:
            _write_call_result(db, item, UNAVAILABLE, cancel=True)
        except IllegalPhase:
            db.rollback()
            raise
        if call_row.state == CallState.CANCELLED.value:
            touched[int(item.task_run_id)] = int(item.user_id)
    wake: list[int] = []
    for task_id, user_id in touched.items():
        job = db.get(TaskRun, task_id)
        if job is None or job.kind != "job" or job.status != "waiting_resource":
            continue
        if int(job.user_id) != int(user_id):
            continue
        if not _all_terminal(db, task_id):
            continue
        job.continuation_due = True
        wake.append(task_id)
    return wake


def cancel_task_work(db: Session, task_run_id: int) -> None:
    for item in lock_task_work(db, task_run_id):
        if item.status not in {"queued", "claimed"}:
            continue
        item.status = "cancelled"
        item.result_text = UNAVAILABLE
        try:
            _write_call_result(db, item, UNAVAILABLE, cancel=True)
        except IllegalPhase:
            db.rollback()
            raise


def _stale(stamp: datetime | None, moment: datetime) -> bool:
    if stamp is None:
        return False
    if stamp.tzinfo is not None:
        stamp = stamp.astimezone(timezone.utc).replace(tzinfo=None)
    return moment - stamp >= LOST_AFTER


def repair_desktop_work(db: Session, task_run_id: int, *, now: datetime | None = None) -> int:
    from app.services.desktop_devices import list_devices

    begin_immediate(db)
    job = db.get(TaskRun, int(task_run_id))
    if job is None or job.kind != "job" or job.status != "waiting_resource":
        db.rollback()
        return 0
    items = lock_task_work(db, int(task_run_id))
    moment = _now(now)
    live = {int(row["id"]) for row in list_devices(db, user_id=int(job.user_id))}
    changed = 0
    for item in items:
        if item.status not in {"queued", "claimed"}:
            continue
        revoked = item.device_id is not None and int(item.device_id) not in live
        missing = not live
        late = _stale(item.claimed_at or item.created_at, moment)
        if not (missing or revoked or late):
            continue
        item.status = "failed"
        item.result_text = UNAVAILABLE
        changed += 1
    job = (
        db.query(TaskRun)
        .filter(TaskRun.id == int(task_run_id), TaskRun.user_id == job.user_id)
        .with_for_update()
        .one_or_none()
    )
    if job is None or job.status != "waiting_resource":
        db.rollback()
        return 0
    for item in items:
        if item.status not in {"done", "failed"}:
            continue
        call_row = db.get(ToolCall, item.tool_call_pk)
        if call_row is None or call_row.state != CallState.AWAITING_DESKTOP.value:
            continue
        text = item.result_text if item.result_text is not None else UNAVAILABLE
        try:
            _write_call_result(db, item, text, cancel=False)
        except IllegalPhase:
            db.rollback()
            return 0
        changed += 1
    if _all_terminal(db, int(task_run_id)):
        job.continuation_due = True
    if changed == 0 and not job.continuation_due:
        db.rollback()
        return 0
    db.commit()
    return changed
